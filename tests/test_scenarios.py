"""Synthetic product scenarios A–I. All files, archives and databases are temporary."""
import json
import os
import tempfile
import unittest
from unittest.mock import patch

import app.config as config
from app import deletion
from app.db import db_session
from app.errors import ConflictError
from app.features import characterization, chips, history, performance, reports, samples, spatial, summary, test_data
from app.migrations import init_db, run_migrations


def query(**fields):
    return {key: [str(value)] for key, value in fields.items()}


class ScenarioTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(config.configure_paths, config.DATA_DIR)
        env = patch.dict(os.environ, LIMS_ARCHIVE_DIR=os.path.join(temp.name, "archive"))
        env.start()
        self.addCleanup(env.stop)
        config.configure_paths(temp.name)
        init_db()
        run_migrations()
        self.a, self.b = [self.sample(code, "01") for code in ("A", "B")]
        self.base = dict(sample_id=self.a, operator="tester")
        self.stage = dict(sample_ids=[self.a, self.b], source="observation", operator="tester",
                          question="Line width by project", metric_name="CD", unit="nm")
        self.final = dict(sample_ids=[self.a, self.b], source="chip", operator="tester",
                          question="Selected devices", design="V1", channel="Q", condition_key="K",
                          metric_name="score", unit="1")

    @staticmethod
    def sample(code, batch):
        return samples.create_sample(dict(sample_code=code, name="same", category="lab", batch=batch))["id"]

    def chip(self, number, selection="selected"):
        return chips.create_chip(dict(self.base, chip_uid=f"C{number}", design="V1", selection=selection,
                                      wafer_uid="A-01", die_code="D", mapping_ref="layout-v1"))

    def upload(self, rows):
        csv = "chip_uid,run_uid,channel,condition_key,tested_at,metric,value,unit,status,invalid_reason\n"
        for number, day, status in rows:
            fields = "0,1,valid," if status == "valid" else f",1,{status},instrument"
            csv += f"C{number},R{day},Q,K,2026-01-{day:02}T00:00:00Z,score,{fields}\n"
        dataset = performance.create_performance_dataset(
            dict(self.base, test_type="demo"), [dict(filename="runs.csv", content=csv.encode())])
        file = performance.get_performance_dataset_files(dataset["id"])[0]
        request = dict(operator="tester", performance_file_id=file["id"], format="chip_csv_v1", conditions={"K": {"mode": "test"}})
        preview = chips.preview_import(request)
        return dict(request, expected_sha256=preview["sha256"]), preview

    def step(self, uid, at, **extra):
        return history.add_history(dict(self.base, action="step", request_uid=uid, name="repeat",
                                        performed_at=at, instruction="inspect", **extra))

    def measure(self, sid):
        return test_data.create_test_data(dict(sample_id=sid, test_name="width", metric_name="CD",
                                               unit="nm", numeric_value=0))["id"]

    def test_a_plan_revisions_do_not_rewrite_sibling_or_method(self):
        sibling = self.sample("A", "02")
        method = dict(self.base, action="method", name="CD", instruction="v1", expected_revision=0)
        original = history.add_history(method)
        item = dict(name="CD", method_id=original["id"])
        plan = dict(self.base, action="plan", steps=[item, item], expected_revision=0)
        a = history.add_history(plan)
        history.add_history(dict(plan, sample_id=sibling))
        changed = dict(plan, sample_id=sibling, expected_revision=1, steps=[item, {"name": "extra"}],
                       reason="skip repeat and add extra")
        history.add_history(changed)
        with self.assertRaises(ConflictError):
            history.add_history(changed)
        history.add_history(dict(method, expected_revision=1, instruction="v2", reason="update"))
        self.assertEqual(history.get_history(query(sample_id=self.a))["plans"], [a])
        sibling_plans = history.get_history(query(sample_id=sibling))["plans"]
        self.assertEqual([r["revision"] for r in sibling_plans], [2, 1])
        self.assertEqual(sibling_plans[0]["steps"][0]["instruction"], "v1")

    def test_bc_image_sites_intersection_and_reassignment(self):
        first = self.step("first", "2026-01-01T00:00:00Z")
        second = self.step("second", "2026-01-02T00:00:00Z")
        layout = dict(action="map", operator="tester", origin="0,0", orientation="xy", unit="um", version="v1")
        other = spatial.add_spatial(dict(layout, sample_id=self.b))
        old = spatial.add_spatial(dict(self.base, sample_id=self.b, map_id=other["id"], action="site",
                                       layer="L", name="D", x=0, y=0))
        image = characterization.create_characterization_files(
            dict(self.base, category="SEM"), [dict(filename="sample.pgm", content=b"P2\n2 1\n1\n0 1")])["ids"][0]
        spatial.add_spatial(dict(layout, sample_id=self.a, template_id=other["id"]))
        site = spatial.get_spatial(query(sample_id=self.a))["sites"][0]
        obs = dict(self.base, action="observation", characterization_file_id=image, mapping_ref="review",
                   kind="inline", state="confirmed", metric="CD", unit="nm", step_id=first["id"], value=0)
        with self.assertRaises(LookupError):
            spatial.add_spatial(dict(obs, site_id=old["id"], locator={"x": 0}))
        points = [spatial.add_spatial(dict(obs, site_id=site["id"], locator={"x": x, "y": 0})) for x in (0, 1)]
        scope = query(sample_id=self.a, site_id=site["id"], step_id=first["id"])
        self.assertEqual(spatial.get_spatial(scope)["independent_count"], 2)
        self.assertEqual(spatial.get_spatial(query(sample_id=self.b))["observations"], [])
        edit = dict(self.base, action="revise", link_uid=points[0]["link_uid"], expected_revision=1,
                    step_id=second["id"], reason="correct step")
        spatial.add_spatial(edit)
        with self.assertRaises(ConflictError):
            spatial.add_spatial(edit)
        self.assertEqual([o["id"] for o in spatial.get_spatial(scope)["observations"]], [points[1]["id"]])
        moved = spatial.get_spatial(query(sample_id=self.a, step_id=second["id"]))["observations"]
        self.assertEqual([(o["revision"], o["characterization_file_id"]) for o in moved], [(2, image)])

    def test_df_retest_isolated_by_time_and_chip(self):
        c1, c2 = self.chip(1)["id"], self.chip(2)["id"]
        common = self.step("common", "2026-01-01T00:00:00Z")
        extra = self.step("extra", "2026-01-03T01:00:00+08:00", chip_id=c1)
        request, preview = self.upload([(1, 2, "valid"), (2, 2, "valid"), (1, 4, "valid")])
        self.assertEqual(preview["ready"], 3)
        ids = chips.commit_import(request)["result_ids"]
        self.assertEqual(chips.commit_import(request)["duplicate"], 3)
        self.assertEqual([r["source_row"] for r in chips.get_chip_results(c1, {})], [2, 4])
        self.assertEqual(chips.get_chip_results(c1, {})[0]["operator"], "tester")
        self.assertEqual(history.get_history(query(sample_id=self.a, step_id=extra["id"]))["runs"][0]["run_uid"], "R4")
        for result_id, expected in ((ids[0], [common]), (ids[2], [common, extra])):
            result = reports.create_report(dict(self.final, selected_results={str(c1): result_id}))["result"]
            rows = {r["chip"]["id"]: r for r in result["rows"]}
            self.assertEqual([s["id"] for s in rows[c1]["steps"]], [s["id"] for s in expected])
            self.assertEqual([s["id"] for s in rows[c2]["steps"]], [common["id"]])
        with self.assertRaises(ConflictError):
            reports.create_report(dict(self.final, selected_results={str(c1): ids[1]}))

    def test_egi_evidence_is_question_specific_and_denominators_are_distinct(self):
        candidates = [self.chip(n, "selected" if n <= 5 else "unable" if n == 6 else "unselected")
                      for n in range(1, 11)]
        for sid in (self.a, self.b):
            source = self.measure(sid)
            targets = candidates[:3] if sid == self.a else [None]
            for chip in targets:
                spatial.add_spatial(dict(action="observation", sample_id=sid, operator="tester",
                                         chip_id=chip["id"] if chip else None, test_data_id=source,
                                         kind="inline", scope="wafer", mapping_ref="direct observation",
                                         observed_at="2026-01-01T00:00:00Z", state="confirmed"))
        stage = reports.create_report(self.stage)
        self.assertEqual([s["stats"]["count"] for s in stage["result"]["samples"]], [1, 1])
        request, _ = self.upload([(i, 2, "valid") for i in range(1, 5)] + [(5, 2, "failed")])
        chips.commit_import(request)
        history.add_history(dict(self.base, action="profile", expected_revision=0, batch_ref="Group-3"))
        handoff = {r["sample_id"]: r for r in summary.get_project_handoff()}
        self.assertEqual(handoff[self.a]["batch_ref"], "Group-3")
        self.assertEqual(handoff[self.a]["chip_count"], 10)
        self.assertEqual(handoff[self.a]["run_count"], 5)
        self.assertEqual(handoff[self.b]["run_count"], 0)
        joint = reports.create_report(dict(self.final, required_kinds=["inline"], scopes=["wafer"], previous_id=stage["id"]))
        counts = joint["result"]["counts"]
        self.assertEqual([counts[k] for k in ("candidates", "selected", "attempted", "valid", "included", "sources")],
                         [10, 6, 5, 4, 3, 1])
        self.assertEqual(reports.create_report(self.final)["result"]["counts"]["included"], 4)
        self.assertIsNone(joint["result"]["samples"][1]["stats"])
        self.assertEqual(reports.get_report(stage["id"]), stage)

    def test_h_cross_sample_witness_revision_audit_and_unrelated_survival(self):
        origin = self.measure(self.b)
        step = self.step("prior", "2026-01-01T00:00:00Z")
        link = dict(self.base, action="observation", test_data_id=origin, state="confirmed",
                    step_id=step["id"], kind="offline", mapping_ref="witness log")
        with self.assertRaises(ValueError):
            spatial.add_spatial(link)
        obs = spatial.add_spatial(dict(link, scope="witness"))
        body = dict(self.stage, sample_ids=[self.a])
        before = reports.create_report(body)
        spatial.add_spatial(dict(self.base, action="revise", link_uid=obs["link_uid"], expected_revision=1,
                                 state="withdrawn", reason="unverified origin"))
        after = reports.create_report(dict(body, previous_id=before["id"]))
        self.assertEqual(len(after["result"]["removed"]), 1)
        self.assertEqual(reports.get_report(before["id"]), before)
        impact = deletion.research_preview("test_data", origin)
        self.assertEqual(impact["report_ids"], [before["id"]])
        self.assertCountEqual(impact["sample_ids"], [self.a, self.b])
        test_data.delete_test_data(origin, impact["impact_digest"])
        self.assertEqual(reports.get_report(after["id"]), after)
        with db_session() as conn:
            audit = conn.execute("SELECT snapshot_json FROM deletion_audit WHERE table_name='research_reports'").fetchone()
            self.assertEqual(json.loads(audit[0])["id"], before["id"])
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM samples").fetchone()[0], 2)
            self.assertFalse(conn.execute("PRAGMA foreign_key_check").fetchall())

    def test_h_correcting_wafer_cannot_silently_reuse_old_die_evidence(self):
        chip = self.chip(1)
        layout = spatial.add_spatial(dict(self.base, action="map", origin="0,0", orientation="xy",
                                          unit="um", version="v1"))
        site = spatial.add_spatial(dict(self.base, action="site", map_id=layout["id"], layer="L1",
                                        x=0, y=0, name="D", die_code="D"))
        spatial.add_spatial(dict(self.base, action="observation", chip_id=chip["id"], site_id=site["id"],
                                 test_data_id=self.measure(self.a), kind="inline", scope="die",
                                 observed_at="2026-01-01T00:00:00Z", state="confirmed", mapping_ref="die D"))
        request, _ = self.upload([(1, 2, "valid")])
        chips.commit_import(request)
        body = dict(self.final, required_kinds=["inline"], scopes=["die"])
        before = reports.create_report(body)
        self.assertEqual(before["result"]["counts"]["included"], 1)
        changed = chips.create_chip(dict(self.base, chip_uid="C1", design="V1", wafer_uid="A-02",
                                         die_code="D2", mapping_ref="v2", expected_revision=0, reason="remapped"))
        self.assertEqual(changed["revisions"][0]["previous"]["wafer_uid"], "A-01")
        self.assertEqual(reports.create_report(body)["result"]["counts"]["included"], 0)
        self.assertEqual(reports.get_report(before["id"]), before)
        pending = spatial.get_spatial(query(sample_id=self.a))["observations"][0]
        self.assertEqual(pending["state"], "pending")
        spatial.add_spatial(dict(self.base, action="revise", link_uid=pending["link_uid"],
                                 expected_revision=pending["revision"], state="withdrawn", reason="remapped"))
        self.assertFalse(spatial.get_spatial(query(sample_id=self.a))["observations"])

    def test_f_conflicting_chip_ownership_aborts_whole_file(self):
        own = self.chip(1)
        chips.create_chip(dict(self.base, sample_id=self.b, chip_uid="C2", design="V1",
                               wafer_uid="B-01", die_code="D", mapping_ref="layout-v1"))
        with self.assertRaises(ConflictError):
            self.chip(2)
        request, preview = self.upload([(1, 2, "valid"), (2, 2, "valid")])
        self.assertEqual([e["row"] for e in preview["errors"]], [3])
        with self.assertRaises(ValueError):
            chips.commit_import(request)
        self.assertEqual(chips.get_chip_results(own["id"], {}), [])
