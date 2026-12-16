"""FR-09.3, FR-12.3, FR-13 and FR-14.2. Synthetic versioned report inputs."""
import json
import tempfile
import unittest

from app import config
from app.db import db_session
from app.features import chips, history, reports, samples, spatial, test_data
from app.migrations import init_db, run_migrations


class ReportLinkTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(config.configure_paths, config.DATA_DIR)
        config.configure_paths(temp.name)
        init_db()
        run_migrations()
        self.a, self.b = [samples.create_sample(dict(sample_code=p, name="demo", category="CD",
                                                     batch="01"))["id"] for p in ("A", "B")]
        self.chip = chips.create_chip(dict(sample_id=self.a, chip_uid="one", design="V",
                                           operator="demo", selection="selected"))["id"]
        self.metric = dict(sample_id=self.a, test_name="test", numeric_value=0)
        self.source = self.reading("score", "1")
        self.criteria = dict(question="demo", sample_ids=[self.a], metric_name="score", unit="1",
                             source="chip", design="V", channel="Q", condition_key="K", operator="demo")
        with db_session() as conn:
            run = conn.execute("""INSERT INTO chip_runs (chip_id,run_uid,condition_key,tested_at,status,created_at)
                               VALUES (?,'one','K','2026-03-01T00:00:00Z','valid',CURRENT_TIMESTAMP)""",
                               (self.chip,)).lastrowid
            conn.execute("""INSERT INTO chip_results (run_id,channel,metric,unit,value,test_data_id,source_row,
                         created_at) VALUES (?,'Q','score','1',0,?,1,CURRENT_TIMESTAMP)""", (run, self.source))

    def reading(self, name, unit):
        return test_data.create_test_data(dict(self.metric, metric_name=name, unit=unit))["id"]

    def evidence(self, kind, source, scope="chip"):
        return spatial.add_spatial(dict(sample_id=self.a, chip_id=self.chip, operator="demo",
                                       action="observation", test_data_id=source, state="confirmed",
                                       scope=scope, kind=kind, mapping_ref="demo",
                                       observed_at="2026-02-01T00:00:00Z"))

    def compare(self, **values):
        return reports.create_report(dict(self.criteria, **values))

    def test_shared_scope_and_independent_evidence_filters(self):
        self.evidence("inline", self.reading("width", "nm"), scope="wafer")
        self.evidence("offline", self.reading("R", "ohm"))
        criteria = dict(required_kinds=["inline", "offline"], inline_metric="width", inline_unit="nm",
                        offline_metric="R", offline_unit="ohm")
        self.assertEqual(self.compare(**criteria)["result"]["counts"]["included"], 0)
        accepted = self.compare(**criteria, scopes=["wafer", "chip"])
        self.assertEqual(accepted["result"]["counts"]["sources"], 2)
        criteria["offline_unit"] = "V"
        self.assertEqual(self.compare(**criteria, scopes=["wafer", "chip"])["result"]["counts"]["included"], 0)

    def test_cannot_explain_outcome_with_itself(self):
        self.evidence("offline", self.source)
        row = self.compare(required_kinds=["offline"])["result"]["rows"][0]
        self.assertFalse(row["included"])
        self.assertIn("offline_self", row["reasons"])

    def test_position_and_audited_scope_delta(self):
        previous = self.compare()
        current = self.compare(require_position=True, sample_ids=[self.a, self.b],
                               previous_id=previous["id"], revision_reason="location study")
        self.assertEqual(current["result"]["counts"]["included"], 0)
        self.assertEqual(current["result"]["sample_changes"]["added"], [self.b])
        self.assertEqual(current["request"]["revision_reason"], "location study")
        self.assertEqual(reports.get_report(previous["id"]), previous)

    def test_same_parameter_name_does_not_establish_comparability(self):
        history.add_history(dict(sample_id=self.a, action="step", name="demo", instruction="demo",
                                 operator="tester", performed_at="2026-02-02T00:00:00Z",
                                 parameters={"dose": {"value": 0, "unit": "1"}}, request_uid="Q"))
        row = self.compare(fab_parameter="dose", sample_ids=[self.a, self.b])["result"]["rows"][0]
        self.assertFalse(row["included"])
        self.assertIn("fab_unverified", row["reasons"])

    def test_mes_occurrence_target_and_method(self):
        mid = history.add_history(dict(sample_id=self.a, action="method", name="demo", instruction="inspect",
                                      operator="tester", expected_revision=0))["id"]
        other = chips.create_chip(dict(sample_id=self.a, operator="tester", chip_uid="two", design="V"))["id"]
        with db_session() as conn:
            route = conn.execute("""INSERT INTO mes_sample_routes(sample_id,route_template_id,route_version,
                                  created_at,updated_at) SELECT ?,id,'v',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP
                                  FROM mes_route_templates LIMIT 1""", (self.a,)).lastrowid
            for i, (when, targets) in enumerate((("2026-02-01", [self.chip, other]), ("2026-02-01", [other]),
                                                  ("2026-04-01", []), ("", [])), 1):
                step = conn.execute("""INSERT INTO mes_sample_steps(sample_route_id,sample_id,layer_name,
                    step_name,layer_sequence_no,step_sequence_no,status,performed_at,chip_ids_json,method_id,
                    completed_at,created_at,updated_at) VALUES(?,?,'L','demo',1,?,'completed',?,?,?,
                    '2026-01-01T00:00:00Z',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)""",
                    (route, self.a, i, when + "T00:00:00Z" if when else "", json.dumps(targets), mid)).lastrowid
                record = conn.execute("""INSERT INTO process_records(sample_id,stage,record_no,status,details_json,
                    created_at,updated_at) VALUES (?,'demo',?,'submitted',?,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)""",
                    (self.a, i, json.dumps({"parameters": {"dose": {"value": 0, "unit": "1"}}}))).lastrowid
                conn.execute("""INSERT INTO mes_record_links(process_record_id,sample_step_id,linked_at,completion,
                                submission_sha256) VALUES (?,?,CURRENT_TIMESTAMP,1,'demo')""", (record, step))
        row = self.compare(fab_parameter="dose", fab_unit="1", fab_method_id=str(mid),
                           sample_ids=[self.a, self.b])["result"]["rows"][0]
        self.assertTrue(row["included"])
        self.assertEqual(len(row["steps"]), 1)
        self.assertEqual(len(row["uncertain_steps"]), 1)
        self.assertEqual(row["steps"][0]["method_id"], mid)

    def test_reparse_retires_chip_source_without_mutating_history(self):
        from app.features import raw_data, parsing, processing
        raw = raw_data.create_raw_data(dict(sample_id=self.a, data_type="resistance"))
        data = "\n".join([",".join(["A1"] + [str(i) for i in range(12)])] +
                         [",".join([f"R{i}"] + ["12.5"] * 12) for i in range(12)])
        raw_data.upload_raw_data_files(raw["id"], [dict(filename="matrix.csv", content=data.encode())])
        parsing.parse_raw_data(raw["id"])
        items = processing.get_measurements({"sample_id": [str(self.a)], "source": ["parsed"]})["items"]
        with db_session() as conn:
            conn.execute("""UPDATE chip_results SET test_data_id=NULL,parsed_record_id=?,
                         metric='resistance',unit='ohm',value=12.5 WHERE test_data_id=?""",
                         (items[0]["source_row_id"], self.source))
        query = dict(metric_name="resistance", unit="ohm")
        first = self.compare(**query)
        self.assertEqual(first["result"]["counts"]["included"], 1)
        parsing.parse_raw_data(raw["id"])
        result = self.compare(**query)["result"]
        self.assertEqual(result["counts"]["included"], 0)
        self.assertEqual(result["rows"][0]["candidates"][0]["exclusion"], "stale")
        self.assertEqual(reports.get_report(first["id"]), first)

    def test_failure_and_uncovered_not_measurements(self):
        for state in ("failed", "uncovered"):
            spatial.add_spatial(dict(sample_id=self.a, operator="demo", action="observation",
                                     test_data_id=self.reading("CD", "nm"), state="confirmed",
                                     defect_state=state, mapping_ref="manual", kind="inline"))
        report = reports.create_report(dict(sample_ids=[self.a], metric_name="CD", unit="nm",
                                            source="observation", operator="demo", question="demo"))
        self.assertEqual(report["result"]["counts"]["included"], 0)

    def test_same_run_rebind_and_deletion(self):
        from app.features import raw_data, parsing, processing
        from app import deletion
        from app.errors import ConflictError
        raw = raw_data.create_raw_data(dict(sample_id=self.a, data_type="resistance"))
        data = "\n".join([",".join(["A1"] + [str(i) for i in range(12)])] +
                         [",".join([f"R{i}"] + ["0"] * 12) for i in range(12)])
        raw_data.upload_raw_data_files(raw["id"], [dict(filename="matrix.csv", content=data.encode())])
        def parse():
            parsing.parse_raw_data(raw["id"])
            return processing.get_measurements({"sample_id":[str(self.a)],"source":["parsed"]})["items"]
        old = parse()[0]
        body = dict(sample_id=self.a, operator="test", source="parsed", unit="ohm", unit_ref="v1",
                    run_uid="R2", channel="Q", condition_key="K2", conditions={"K2":{"temp":"demo"}},
                    status="valid", tested_at="2026-04-01T00:00:00Z")
        saved = chips.link_result(self.chip, dict(body, source_row_id=old["source_row_id"]))
        criteria = dict(metric_name="resistance", unit="ohm", condition_key="K2")
        before = self.compare(**criteria)
        current = parse()
        correction = dict(body, expected_parsed_record_id=old["source_row_id"], reason="new parser")
        with self.assertRaises(ConflictError):
            chips.link_result(self.chip,dict(correction, source_row_id=current[1]["source_row_id"]))
        new = chips.link_result(self.chip,dict(correction, source_row_id=current[0]["source_row_id"]))
        self.assertEqual(saved["id"],new["id"])
        self.assertEqual(reports.get_report(before["id"]),before)
        self.assertEqual(self.compare(**criteria)["result"]["counts"]["included"],1)
        preview = deletion.raw_data_delete_preview(raw["id"])
        self.assertEqual(preview["affected_counts"]["chip_result_revisions"],1)
        raw_data.delete_raw_data(raw["id"],preview["impact_digest"])
        self.assertEqual(len(chips.get_chip_results(self.chip,{})),1)
        self.assertFalse(reports.list_reports())
