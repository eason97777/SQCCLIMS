"""Scenario I. Count persisted sources, independently of the detail windows."""
import tempfile
import unittest

import app.config as config
from app.db import db_session
from app.features import samples, summary, test_data
from app.migrations import init_db, run_migrations


class ProjectHandoffTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.addCleanup(config.configure_paths, config.DATA_DIR)
        config.configure_paths(root.name)
        init_db()
        run_migrations()

    def test_same_name_projects_and_empty_sibling(self):
        self.assertEqual(summary.get_project_handoff(), [])
        other, empty, first = [
            samples.create_sample(dict(sample_code=code, name="demo", category="CD", batch=batch))
            for code, batch in (("B", "01"), ("A", "02"), ("A", "01"))
        ]
        for sample in (first, other):
            for value in range(5):
                test_data.create_test_data(dict(sample_id=sample["id"], test_name="CD",
                                                metric_name="CD", numeric_value=value, unit="nm"))
        rows = summary.get_project_handoff()
        self.assertEqual([r["sample_id"] for r in rows], [first["id"], empty["id"], other["id"]])
        self.assertEqual([r["manual_count"] for r in rows], [5, 0, 5])
        self.assertEqual([r["sample_code"] for r in rows], ["A", "A", "B"])
        self.assertEqual([r["batch"] for r in rows], ["01", "02", "01"])
        for field in ("linked_count", "unlinked_count", "draft_count", "raw_count",
                      "raw_file_count", "characterization_count", "performance_count"):
            self.assertEqual(rows[1][field], 0, field)
        self.assertEqual([r["sample_uid"] for r in rows],
                         [first["sample_uid"], empty["sample_uid"], other["sample_uid"]])
        self.assertEqual(len(summary.get_summary()["recent_data"]), 8)
        self.assertEqual(rows, summary.get_project_handoff())

    def test_total_exceeds_detail_limit(self):
        sample = samples.create_sample(dict(sample_code="P", name="demo", category="CD", batch="01"))
        with db_session() as conn:
            conn.executemany(
                """INSERT INTO test_data(sample_id,test_name,metric_name,numeric_value,measured_at,created_at)
                   VALUES (?, 'CD', 'CD', 0, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)""",
                [(sample["id"],)] * 1001,
            )
        self.assertEqual(summary.get_project_handoff()[0]["manual_count"], 1001)
