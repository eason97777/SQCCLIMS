import unittest
import test_research
from app import deletion
from app.errors import ConflictError
from app.features import history, reports


class VersionTests(unittest.TestCase):
    setUp = test_research.ResearchTests.setUp

    def test_relations(self):
        payload = dict(self.base, action="relation", related_id=self.ids[1], relation="见证片",
                       reason="记录", state="confirmed", expected_revision=0)
        history.add_history(payload)
        back = history.get_history({"sample_id": [str(self.ids[1])]})
        self.assertEqual(back["relations"][0]["sample_id"], self.ids[0])
        with self.assertRaises(ConflictError):
            history.add_history(payload)
        history.add_history(dict(payload, state="withdrawn", expected_revision=1))
        impact = deletion.sample_delete_preview(self.ids[0])
        self.assertEqual(impact["affected_counts"]["sample_relations"], 2)
        self.assertCountEqual(impact["sample_ids"], self.ids)

    def test_metric(self):
        payload = dict(self.base, action="metric", name="CD", unit="nm", definition="line",
                       reason="demo", expected_revision=0)
        row = history.add_history(payload)
        body = dict(self.base, question="q", metric_name="CD", unit="nm", sample_ids=self.ids,
                    metric_definition_id=row["id"])
        saved = reports.create_report(body)
        history.add_history(dict(payload, definition="other", expected_revision=1))
        self.assertEqual(reports.get_report(saved["id"])["request"]["metric_definition"]["definition"], "line")
        with self.assertRaises(ValueError):
            reports.create_report(dict(body, unit="um"))
