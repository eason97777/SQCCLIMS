"""Business checks for the existing measurement pipeline, using a disposable DB."""
import json
import tempfile
import unittest

import app.config as config
from app.db import db_session
from app.features import processing, raw_data, samples, test_data
from app.migrations import init_db, run_migrations


class MeasurementIdentityTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(config.configure_paths, config.DATA_DIR)
        config.configure_paths(temp.name)
        init_db()
        run_migrations()
        self.sample = samples.create_sample({
            "sample_code": "P", "name": "demo", "category": "x", "batch": "01",
        })
        self.metric = {"test_name": "resistance", "metric_name": "resistance",
                       "numeric_value": 100, "unit": "ohm"}

    def test_invalid_ids_do_not_fall_back_to_project(self):
        for invalid in (True, False, 1.5, "1.0", "1e0", -1, 0, 2**63, "1 OR 1=1"):
            with self.subTest(sample_id=invalid), self.assertRaises(ValueError):
                test_data.create_test_data(dict(self.metric, sample_id=invalid, sample_code="P"))
        self.assertEqual(test_data.get_test_data({}), [])

    def test_explicit_identifiers_must_agree(self):
        sid = self.sample["id"]
        uid = self.sample["sample_uid"]
        for refs in ({"sample_uid": False, "sample_code": "P"},
                     {"sample_uid": "unknown", "sample_code": "P"},
                     {"sample_id": sid, "sample_uid": "wrong"},
                     {"sample_uid": uid, "sample_code": "other"},
                     {"sample_id": sid + 1, "sample_uid": uid}, {}, {"sample_code": "absent"}):
            with self.subTest(refs=refs), self.assertRaises(ValueError):
                test_data.create_test_data({**self.metric, **refs})
        self.assertEqual(test_data.get_test_data({}), [])
        result = test_data.create_test_data(dict(self.metric, sample_id=str(sid),
                                                 sample_uid=uid, sample_code="P"))
        self.assertEqual(result["sample_id"], sid)

    def test_analysis_includes_both_sources_and_separates_unknown_units(self):
        sid = self.sample["id"]
        test_data.create_test_data(dict(self.metric, sample_code="P"))
        raw = raw_data.create_raw_data({"sample_id": sid, "raw_data_name": "demo",
                                        "data_type": "resistance"})
        with db_session() as conn:
            pid = conn.execute(
                """INSERT INTO parsed_data(raw_data_id,sample_id,data_type,created_at,record_count)
                   VALUES (?,?,'resistance',CURRENT_TIMESTAMP,2)""", (raw["id"], sid)
            ).lastrowid
            conn.executemany(
                """INSERT INTO parsed_records(parsed_data_id,raw_data_id,sample_id,data_type,numeric_value)
                   VALUES (?,?,?,'resistance',?)""",
                [(pid, raw["id"], sid, value) for value in (101, 102)],
            )
        report = processing.run_processing({"method": "stats", "sample_id": sid})
        result = json.loads(report["result_json"])
        self.assertEqual(result["source_count"], 3)
        self.assertCountEqual([(g["unit"], g["count"], g["mean"]) for g in result["groups"]],
                              [("ohm", 1, 100), ("", 2, 101.5)])
