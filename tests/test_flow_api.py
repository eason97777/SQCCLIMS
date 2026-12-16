"""Spec 014. Verify executable instances, stale edits, and physical scope."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import tempfile
import unittest

import app.config as config
from app.db import db_session
from app.errors import ConflictError
from app.features import chips, history, mes, process_records, samples
from app.migrations import init_db, run_migrations


class FlowApiTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.addCleanup(config.configure_paths, config.DATA_DIR)
        config.configure_paths(directory.name)
        init_db()
        run_migrations()
        self.a, self.b = [samples.create_sample(dict(sample_code="JJtest", name="demo", category="Fab",
                                                      batch=b))["id"] for b in ("01", "02")]
        self.actor = dict(sample_id=self.a, operator="tech")
        self.custom = dict(step_name="校准", layer_name="Top", form_kind="custom", instruction="测量",
                           parameters={"时间": {"value": 20, "unit": "s"}})
        self.standard = dict(step_name="检测", layer_name="Top", form_kind="standard")

    def read(self, sid=None):
        return mes.get_sample_flow({"sample_id": [str(sid or self.a)]})

    def edit(self, steps, revision=None):
        return mes.save_sample_flow(dict(self.actor, reason="change", steps=steps,
                                         expected_revision=revision or self.read()["revision"]))

    def request(self, flow):
        step = next(r for r in flow["route"]["steps"] if r["status"] == "active")
        return dict(self.actor, sample_step_id=step["id"], stage=step["step_name"],
                    status="submitted", details={"parameters": step["parameters"]},
                    layer_name=step["layer_name"], flow_revision=flow["revision"],
                    performed_at="2026-01-01T01:00:00+01:00")

    def test_reorder_remove_and_repeat_preserves_frozen_prefix(self):
        template = mes.create_mes_sample_route(self.actor)
        other = mes.create_mes_sample_route({"sample_id": self.b})
        original = self.read()
        process_records.save_process_record(self.request(original))
        first, second, third = template["steps"][:3]
        updated = self.edit([dict(id=third["id"]), self.custom, dict(id=second["id"]), self.custom])
        rows = updated["route"]["steps"]
        self.assertEqual([r["id"] for r in rows[:2]], [first["id"], third["id"]])
        self.assertEqual(rows[0]["record"]["status"], "submitted")
        self.assertEqual(updated["revisions"][0]["snapshot"]["before"][0]["id"], first["id"])
        self.assertEqual(self.read(self.b)["route"]["steps"][0]["id"], other["steps"][0]["id"])
        with self.assertRaises(ConflictError):
            self.edit([dict(id=first["id"])])
        with self.assertRaises(ConflictError):
            self.edit([dict(id=other["steps"][0]["id"])])
        self.assertEqual(self.read(), updated)
        for _ in range(4):
            process_records.save_process_record(self.request(self.read()))
        final = self.read()
        self.assertEqual(final["route"]["status"], "completed")
        self.assertEqual([r["record"]["record_no"] for r in final["route"]["steps"]
                          if r["step_name"] == "校准"], [1, 2])
        reopened = self.edit([self.custom])
        self.assertEqual(reopened["route"]["steps"][:5], final["route"]["steps"])
        self.assertEqual(reopened["route"]["steps"][-1]["status"], "active")

    def test_protect_draft_and_reject_stale_revision(self):
        flow = self.edit([self.custom])
        req = self.request(flow)
        draft = process_records.save_process_record(dict(req, status="draft", details={}))
        step_id = req["sample_step_id"]
        for steps in ([], [self.standard, dict(id=step_id)], [dict(id=step_id), dict(id=step_id)]):
            with self.assertRaises(ConflictError):
                self.edit(steps)
        with self.assertRaises(ConflictError):
            mes.advance_mes_sample_route(flow["route"]["id"], dict(action="skip", expected_sample_step_id=step_id))
        with self.assertRaises(ConflictError):
            process_records.save_process_record(dict(req, id=draft["id"]), update=True)
        newer = self.edit([dict(id=step_id), self.standard])
        final = dict(self.request(newer), id=draft["id"])
        submitted = process_records.save_process_record(final, update=True)
        self.assertEqual(draft["id"], submitted["id"])
        self.assertEqual(self.read()["route"]["steps"][0]["operator"], "tech")
        self.assertEqual(self.read()["route"]["steps"][0]["record"]["details"], final["details"])

    def test_method_version_targets_and_actual_units(self):
        method = history.add_history(dict(self.actor, name="校准", instruction="测量", action="method",
                                          expected_revision=0, parameters=self.custom["parameters"]))
        ids = [chips.create_chip(dict(sample_id=sid, operator="tech", chip_uid=f"C{i}", design="d"))["id"]
               for i, sid in enumerate([self.a, self.a, self.b])]
        for targets in ([ids[0], ids[0]], ids, [False]):
            with self.assertRaises(ValueError):
                self.edit([dict(self.custom, chip_ids=targets)])
        with self.assertRaises(ValueError):
            self.edit([dict(self.custom, method_id=method["id"], step_name="other")])
        self.assertIsNone(self.read()["route"])
        flow = self.edit([dict(self.custom, chip_ids=ids[:2], method_id=method["id"]),
                          dict(self.custom, chip_id=ids[0])])
        self.assertEqual(flow["route"]["steps"][0]["chip_ids"], ids[:2])
        self.assertEqual(flow["route"]["steps"][1]["chip_ids"], [ids[0]])
        req = self.request(flow)
        for param in ({}, {"时间": {"value": "3", "unit": "s"}}, {"时间": {"value": 2, "unit": "K"}}):
            with self.assertRaises(ValueError):
                process_records.save_process_record(dict(req, details={"parameters": param}))
        req["details"] = {"parameters": {"时间": {"value": 0, "unit": "s"}}}
        process_records.save_process_record(req)
        row = self.read()["route"]["steps"][0]
        self.assertEqual(row["parameters"]["时间"]["value"], 20)
        self.assertEqual(row["record"]["details"]["parameters"]["时间"]["value"], 0)

    def test_competing_edits(self):
        old = self.read()
        gate = Barrier(2)
        def write(step):
            gate.wait(timeout=5)
            try:
                self.edit([step], old["revision"])
                return True
            except ConflictError:
                return False
        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(write, [self.custom, self.standard]), [True, False])
        with db_session() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM mes_flow_revisions").fetchone()[0], 1)
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_reordered_outdated_submission_and_skip(self):
        first = self.edit([self.custom, self.standard])
        pending = first["route"]["steps"]
        next_flow = self.edit([{"id": pending[0]["id"]}, self.custom])
        with self.assertRaises(ConflictError):
            process_records.save_process_record(self.request(first))
        self.assertEqual(next_flow, self.read())
        skip = dict(action="skip", expected_sample_step_id=pending[0]["id"], operator="tech", note="skip")
        with self.assertRaises(ConflictError):
            mes.advance_mes_sample_route(first["route"]["id"], dict(skip, flow_revision=first["revision"]))
        route = mes.advance_mes_sample_route(first["route"]["id"], dict(skip, flow_revision=next_flow["revision"]))
        self.assertEqual(route["current_sample_step_id"], next_flow["route"]["steps"][1]["id"])
        self.assertEqual(route["steps"][0]["status"], "skipped")
        self.assertEqual(route["steps"][0]["note"], "skip")
        self.assertFalse(any(r["id"] == pending[1]["id"] for r in route["steps"]))
        with db_session() as conn:
            self.assertEqual(conn.execute("SELECT status FROM mes_sample_steps WHERE id=?",
                                          (pending[1]["id"],)).fetchone()[0], "removed")

    def test_time_and_scope_rejections_do_not_advance(self):
        first = self.edit([self.standard])
        req = self.request(first)
        for time in ("2026-01-01", "bad", False):
            with self.assertRaises(ValueError):
                process_records.save_process_record(dict(req, performed_at=time))
        with self.assertRaises(ConflictError):
            process_records.save_process_record(dict(req, sample_id=self.b))
        with self.assertRaises(ConflictError):
            mes.create_mes_sample_route(self.actor)
        self.assertEqual(first, self.read())
        process_records.save_process_record(req)
        self.assertEqual(self.read()["route"]["steps"][0]["performed_at"], "2026-01-01T00:00:00+00:00")

    def test_time_backfill_requires_missing_time_and_tracks_original(self):
        first = self.edit([self.standard])
        req = dict(self.request(first), performed_at="")
        process_records.save_process_record(req)
        data = dict(self.actor, expected_revision=self.read()["revision"], reason="log",
                    sample_step_id=req["sample_step_id"], action="backfill_time",
                    performed_at="2026-01-02T03:04:05Z")
        saved = mes.save_sample_flow(data)
        snapshot = saved["revisions"][0]["snapshot"]
        self.assertEqual(snapshot["before"][0]["performed_at"], "")
        self.assertEqual(snapshot["after"][0]["performed_at"], "2026-01-02T03:04:05+00:00")
        with self.assertRaises(ConflictError):
            mes.save_sample_flow(dict(data, expected_revision=saved["revision"]))

    def test_legacy_invalid_method_not_blocking_other_operators(self):
        with db_session() as conn:
            bad = conn.execute("""INSERT INTO research_methods(name, instruction, operator, revision,
                parameters_json, created_at) VALUES ('legacy','old','A',1,?,CURRENT_TIMESTAMP)""",
                               ('{"t":{"legacy":3}}',)).lastrowid
        self.assertEqual(self.read()["invalid_method_ids"], [bad])
        self.edit([self.standard])

    def test_new_step_requires_revision(self):
        flow = self.edit([self.standard])
        payload = self.request(flow)
        payload.pop("flow_revision")
        with self.assertRaises(ConflictError):
            process_records.save_process_record(payload)

    def test_version_binding_guards_definition(self):
        method = history.add_history(dict(self.actor, action="method", name="校准", instruction="测量",
                                          parameters=self.custom["parameters"], expected_revision=0))
        with self.assertRaises(ValueError):
            self.edit([dict(self.custom, method_id=method["id"], instruction="不同")])
        with self.assertRaises(ValueError):
            history.add_history(dict(self.actor, action="step", method_id=method["id"], name="校准",
                                     parameters={"时间":{"value":1,"unit":"mm"}}, request_uid="wrong"))
