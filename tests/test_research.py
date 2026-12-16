"""Synthetic research workflows. No production defaults or workstation data."""
import json
import tempfile
import unittest

import app.config as config
from app.features import samples, test_data, processing
from app.migrations import init_db, run_migrations


class ResearchTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.addCleanup(config.configure_paths, config.DATA_DIR)
        config.configure_paths(root.name)
        init_db()
        run_migrations()
        self.ids = [samples.create_sample(dict(sample_code=p, name="demo", category="lab",
                                               batch="01"))["id"] for p in ("A", "B")]
        self.base = dict(sample_id=self.ids[0], operator="lab")

    def test_history(self):
        from app.features import history
        payload = dict(self.base, action="step", name="repeat", request_uid="abc",
                       instruction="inspect", parameters={"CD": {"value": 0, "unit": "nm"}},
                       performed_at="2026-01-01T00:00:00Z")
        item = history.add_history(payload)
        self.assertEqual(history.add_history(payload)["id"], item["id"])
        self.assertEqual(len(history.get_history({"sample_id": [str(self.ids[0])]})["steps"]), 1)
        self.assertEqual(history.get_history({"sample_id": [str(self.ids[1])]})["steps"], [])

    def test_spatial(self):
        from app.features import spatial
        layout = spatial.add_spatial(dict(self.base, action="map", version="L1", origin="0,0",
                                          orientation="XY", unit="um"))
        site = spatial.add_spatial(dict(self.base, action="site", map_id=layout["id"], layer="L",
                                        name="P1", x=0, y=1))
        result = spatial.get_spatial({"sample_id": [str(self.ids[0])]})
        self.assertEqual(result["sites"][0]["id"], site["id"])
        self.assertEqual(result["observations"], [])

    def test_chip(self):
        from app.features import chips
        row = dict(self.base, chip_uid="C1", design="D1")
        chip = chips.create_chip(row)
        self.assertEqual(chip["id"], chips.create_chip(row)["id"])
        self.assertEqual(chips.get_chips({"sample_id": [str(self.ids[1])]}), [])

    def test_reports(self):
        from app.features import reports
        for sid in self.ids:
            test_data.create_test_data(dict(sample_id=sid, test_name="demo", metric_name="CD",
                                            numeric_value=0, unit="nm"))
        payload = dict(sample_ids=self.ids, operator="lab", question="CD", metric_name="CD", unit="nm")
        first = reports.create_report(payload)
        test_data.create_test_data(dict(sample_id=self.ids[0], test_name="demo", metric_name="CD",
                                        numeric_value=2, unit="nm"))
        second = reports.create_report(dict(payload, previous_id=first["id"]))
        self.assertEqual(len(second["result"]["added"]), 1)
        self.assertEqual(reports.get_report(first["id"]), first)

    def test_unit_isolation(self):
        for unit in ("nm", "um", ""):
            test_data.create_test_data(dict(self.base, test_name="demo", metric_name="CD",
                                            numeric_value=1, unit=unit))
        with self.assertRaises(ValueError):
            processing.run_processing(dict(method="qc", parameters={"metric_name": "CD"}))
        result = processing.run_processing(dict(method="qc", parameters={"metric_name": "CD", "unit": "nm"}))
        self.assertEqual(json.loads(result["result_json"])["source_count"], 1)

    def test_minimal_uploads(self):
        from app.features import raw_data, performance, characterization
        raw = raw_data.create_raw_data(dict(self.base, data_type="generic_file"))
        self.assertEqual(raw["raw_data_name"], raw["raw_data_code"])
        file = dict(filename="samples/demo.csv", content=b"data")
        with self.assertRaises(ValueError):
            performance.create_performance_dataset(self.base, [file])
        perf = performance.create_performance_dataset(dict(self.base, test_type="Q", source_folder_name="samples"), [file])
        self.assertEqual(perf["dataset_name"], "samples")
        self.assertEqual(perf["collected_at"], "")
        collection = characterization.create_characterization_collection(dict(self.base, category="image"))
        with self.assertRaises(ValueError):
            characterization.create_characterization_files(dict(collection_id=collection["id"],
                                                                  sample_id=self.ids[1]), [file])

    def test_changed_delete_impact(self):
        from app import deletion
        from app.features import reports
        from app.errors import ConflictError
        row = test_data.create_test_data(dict(self.base, test_name="demo", metric_name="CD",
                                              numeric_value=1, unit="nm"))
        body = dict(sample_ids=self.ids, operator="lab", question="CD", metric_name="CD", unit="nm")
        first = reports.create_report(body)
        preview = deletion.research_preview("test_data", row["id"])
        self.assertEqual(preview["report_ids"], [first["id"]])
        reports.create_report(body)
        with self.assertRaises(ConflictError):
            test_data.delete_test_data(row["id"], preview["impact_digest"])
        self.assertEqual(reports.get_report(first["id"]), first)
        with self.assertRaises(ConflictError):
            test_data.delete_test_data(row["id"])
        fresh = deletion.research_preview("test_data", row["id"])
        test_data.delete_test_data(row["id"], fresh["impact_digest"])
        self.assertEqual(reports.list_reports(), [])

    def test_unverified_sequence_rejected(self):
        from app.features import spatial
        layout = spatial.add_spatial(dict(self.base, action="map", version="L1", origin="0,0",
                                          orientation="XY", unit="um"))
        with self.assertRaisesRegex(ValueError, "程序"):
            spatial.add_spatial(dict(self.base, action="sequence", map_id=layout["id"], pairs=[]))

    def test_entry_sources_and_empty_archives(self):
        from app.features import raw_data, summary
        value = dict(self.base, test_name="CD", metric_name="CD", numeric_value=0, unit="nm")
        test_data.create_test_data(value)
        test_data.bulk_create_test_data({"records": [value]})
        rows = processing.get_measurements({})["items"]
        self.assertCountEqual([r["entry_source"] for r in rows], ["manual", "bulk"])
        self.assertEqual(summary.get_summary()["measurement_counts"]["total"], 2)
        raw_data.create_raw_data(dict(self.base, data_type="generic_file"))
        status = summary.archive_status(self.ids[0])
        self.assertEqual((status["empty_archives"], status["verified"]), (1, 0))

    def test_original_child_added_after_preview(self):
        from app.deletion import sample_delete_preview
        from app.errors import ConflictError
        from app.features import chips
        sid = self.ids[0]
        chips.create_chip(dict(self.base, chip_uid="D", design="DEMO"))
        preview = sample_delete_preview(sid)
        test_data.create_test_data(dict(self.base, test_name="CD", metric_name="CD", numeric_value=0))
        with self.assertRaises(ConflictError):
            samples.delete_sample(sid, preview["impact_digest"])

    def test_project_fields_survive_partial_sibling_profile(self):
        from app.features import history
        sibling = samples.create_sample(dict(sample_code="A", name="demo", category="lab", batch="02"))
        history.add_history(dict(self.base, action="profile", purpose="CD", owner="Team", expected_revision=0))
        history.add_history(dict(self.base, sample_id=sibling["id"], action="profile", kind="piece", expected_revision=0))
        project = history.get_history({"sample_id": [str(sibling["id"])]})["project"]
        self.assertEqual((project["purpose"], project["owner"]), ("CD", "Team"))

    def test_sequence_and_reparse_retire_old_mapping(self):
        from app.features import spatial, raw_data, parsing, reports
        from app.errors import ConflictError
        sid = self.ids[0]
        raw = raw_data.create_raw_data(dict(self.base, data_type="resistance"))
        csv = "\n".join([",".join(["A1"] + [str(i) for i in range(12)])] +
                        [",".join([f"R{i}"] + ["12.5"] * 12) for i in range(12)])
        raw_data.upload_raw_data_files(raw["id"], [dict(filename="map.csv", content=csv.encode())])
        parsing.parse_raw_data(raw["id"])
        m = processing.get_measurements({"sample_id": [str(sid)]})["items"][0]
        layout = spatial.add_spatial(dict(self.base, action="map", version="v1", origin="0",
                                          orientation="XY", unit="um"))
        site = spatial.add_spatial(dict(self.base, action="site", map_id=layout["id"], layer="L",
                                        name="point", x=0, y=0))
        pair = dict(site_id=site["id"], parsed_record_id=m["source_row_id"], record_index=m["record_index"])
        body = dict(self.base, action="sequence", map_id=layout["id"], pairs=[pair], unit="ohm",
                    unit_ref="equipment", program="demo", program_version="v1", mapping_ref="map")
        with self.assertRaises(ConflictError):
            spatial.add_spatial(dict(body, pairs=[pair, pair]))
        self.assertEqual(spatial.get_spatial({"sample_id": [str(sid)]})["history"], [])
        spatial.add_spatial(body)
        opts = dict(operator="demo", sample_ids=[sid], source="parsed", metric_name=m["metric_name"],
                    unit="ohm", question="verified")
        first = reports.create_report(opts)
        self.assertEqual(first["result"]["counts"]["included"], 1)
        parsing.parse_raw_data(raw["id"])
        old = spatial.get_spatial({"sample_id": [str(sid)]})["observations"][0]
        self.assertEqual(old["state"], "pending")
        from app.features.summary import get_project_handoff
        self.assertEqual(get_project_handoff()[0]["pending_count"], 1)
        self.assertEqual(reports.create_report(opts)["result"]["counts"]["included"], 0)
        with self.assertRaises(ConflictError):
            spatial.add_spatial(body)
        self.assertEqual(reports.get_report(first["id"]), first)

    def test_versioned_site_correction_keeps_other_instances_and_history(self):
        from app.features import spatial
        fields = dict(self.base, action="map", origin="0", orientation="XY", unit="um")
        old = spatial.add_spatial(dict(fields, version="v1"))
        pair = [spatial.add_spatial(dict(self.base, action="site", map_id=old["id"], layer="L1",
                                         name="same", cell="M", x=x, y=1)) for x in (0, 5)]
        updated = spatial.add_spatial(dict(fields, version="v2", template_id=old["id"],
                                            correction=dict(site_id=pair[0]["id"], reason="offset", x=2)))
        sites = spatial.get_spatial({"sample_id": [str(self.ids[0])]})["sites"]
        self.assertEqual([s["x"] for s in sites if s["map_id"] == updated["id"]], [2, 5])
        self.assertEqual([s["x"] for s in sites if s["map_id"] == old["id"]], [0, 5])
        with self.assertRaises(LookupError):
            spatial.add_spatial(dict(fields, version="v3", template_id=updated["id"],
                                     correction=dict(site_id=pair[0]["id"], reason="wrong version", x=3)))


class ResearchUpgradeTests(unittest.TestCase):
    def test_009_upgrade_preserves_sources_and_marks_historical_input_unknown(self):
        import shutil
        from pathlib import Path
        from unittest.mock import patch
        from app.db import db_session
        with tempfile.TemporaryDirectory() as tmp:
            original = config.DATA_DIR
            sql = Path(tmp, "baseline")
            sql.mkdir()
            for src in config.MIGRATIONS_DIR.glob("*.sql"):
                if int(src.name.split("_")[0]) <= 9:
                    shutil.copy(src, sql)
            try:
                config.configure_paths(tmp)
                with patch.object(config, "MIGRATIONS_DIR", sql):
                    init_db()
                    run_migrations()
                    sid = samples.create_sample(dict(sample_code="demo", name="chip", category="R", batch="01"))["id"]
                    with db_session() as db:
                        db.execute("""INSERT INTO test_data(sample_id,test_name,metric_name,numeric_value,
                                   unit,measured_at,created_at) VALUES (?,'CD','width',0,'nm','',CURRENT_TIMESTAMP)""",
                                   (sid,))
                for _ in range(2):
                    init_db()
                    run_migrations()
                self.assertEqual(processing.get_measurements({})["items"][0]["entry_source"], "unknown")
                with db_session() as db:
                    self.assertEqual(tuple(db.execute("SELECT sample_id,unit,numeric_value FROM test_data").fetchone()),
                                     (sid, "nm", 0))
                    self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
                    self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            finally:
                config.configure_paths(original)
