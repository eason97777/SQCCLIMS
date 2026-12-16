"""Sample-specific executable flows."""
import test_research
import unittest
from app.features import mes, process_records
from app.errors import ConflictError


class FlowTests(unittest.TestCase):
    setUp = test_research.ResearchTests.setUp

    def test_flow(self):
        query = {"sample_id": [str(self.ids[0])]}
        before = mes.get_sample_flow(query)
        step = dict(step_name="自定义", instruction="说明", form_kind="custom", layer_name="L",
                    parameters={"温度": {"value": 2, "unit":"K"}})
        payload = dict(self.base, expected_revision=before["revision"], reason="新增", steps=[step,step])
        saved = mes.save_sample_flow(payload)
        with self.assertRaises(ConflictError):
            mes.save_sample_flow(payload)
        a,b = saved["route"]["steps"]
        submit = dict(self.base, stage="自定义", layer_name="L", sample_step_id=a["id"],
                      details={"parameters": step["parameters"]}, flow_revision=saved["revision"],
                      status="submitted", performed_at="2026-01-01T00:00:00Z")
        r = process_records.save_process_record(submit)
        self.assertEqual(r, process_records.save_process_record(submit))
        self.assertEqual(mes.get_sample_flow(query)["route"]["current_sample_step_id"], b["id"])

    def test_no_false_execution_time_or_implicit_chip(self):
        from app.features import chips, history
        targets = [chips.create_chip(dict(self.base, design="v1", chip_uid=name))["id"] for name in ("X","Y","Z")]
        q = {"sample_id": [str(self.ids[0])]}
        flow = mes.save_sample_flow(dict(self.base, expected_revision=mes.get_sample_flow(q)["revision"],
            reason="split", steps=[dict(step_name="检测", form_kind="standard", layer_name="A", chip_ids=targets[:2])]))
        step = flow["route"]["current_sample_step_id"]
        process_records.save_process_record(dict(self.base, stage="检测", sample_step_id=step,
            flow_revision=flow["revision"], layer_name="A", status="submitted", details={}))
        self.assertFalse(history.get_history(dict(q, chip_id=[str(targets[2])]))["mes_steps"])
        self.assertEqual(len(history.get_history(dict(q,sample_step_id=[str(step)]))["chips"]), 2)
        self.assertFalse(history.get_history(dict(q,at=["2030-01-01T00:00:00Z"]))["mes_steps"])

    def test_measurement_source_and_delete(self):
        from app.features import chips, test_data
        from app import deletion
        chip = chips.create_chip(dict(self.base, chip_uid="X", design="V"))
        reading = test_data.create_test_data(dict(self.base, test_name="Q", metric_name="T1", unit="us", numeric_value=0))
        body = dict(self.base, source="manual", source_row_id=reading["id"], run_uid="R", channel="Q0",
                    device_id="Qubit1", condition_key="K", conditions={"K": {"setup": 1}},
                    tested_at="2026-02-01T00:00:00Z", status="valid")
        with self.assertRaises(ValueError):
            chips.link_result(chip["id"], body)
        linked = chips.link_result(chip["id"], dict(body, channel_ref="wiring-v1"))
        self.assertEqual(linked["value"], 0)
        self.assertEqual(chips.get_chip_results(chip["id"], {})[0]["id"], linked["id"])
        impact = deletion.research_preview("test_data", reading["id"])
        self.assertEqual(impact["affected_counts"]["chip_results"], 1)
        test_data.delete_test_data(reading["id"], impact["impact_digest"])
        self.assertEqual(chips.get_chip_results(chip["id"], {}), [])

    def test_processing_delete_scope(self):
        from app import deletion
        from app.features import processing, test_data
        item = test_data.create_test_data(dict(self.base, test_name="CD", metric_name="CD", numeric_value=0, unit="nm"))
        processing.run_processing(dict(method="stats", sample_id=self.ids[0]))
        preview = deletion.research_preview("test_data", item["id"])
        self.assertEqual(preview["affected_counts"]["processing_results"], 1)
        test_data.delete_test_data(item["id"], preview["impact_digest"])
        self.assertEqual(processing.get_processing_results(), [])

    def test_reject_lossy_ids(self):
        from app.features import raw_data, processing, test_data, characterization
        test_data.create_test_data(dict(self.base, test_name="CD",metric_name="CD",numeric_value=1))
        for bad in (True, 1.9, 2**64, 0):
            for write in (raw_data.create_raw_data, processing.run_processing,
                          characterization.create_characterization_collection, mes.create_mes_sample_route):
                with self.subTest(write=write, bad=bad), self.assertRaises(ValueError):
                    write(dict(sample_id=bad, category="image", data_type="generic_file"))
