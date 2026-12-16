"""Exercise recoverability on disposable data only."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from app import config
from app.db import db_session
from app.deletion import raw_data_delete_preview
from app.errors import ConflictError
from app.features import characterization, mes, performance, raw_data, samples
from app.migrations import init_db, run_migrations
from app.storage import resolve_data_path


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(config.configure_paths, config.DATA_DIR)
        env = patch.dict(os.environ, {"LIMS_ARCHIVE_DIR": str(Path(tmp.name) / "archive")})
        env.start()
        self.addCleanup(env.stop)
        config.configure_paths(tmp.name)
        init_db()
        run_migrations()
        self.sid = samples.create_sample(dict(sample_code="LAB", name="demo", category="R", batch="A"))["id"]
        self.file = {"filename": "source.csv", "content": b"R,123"}
        self.digest = hashlib.sha256(self.file["content"]).hexdigest()

    def upload(self):
        rid = raw_data.create_raw_data(dict(sample_id=self.sid, data_type="resistance",
                                            raw_data_name="example"))["id"]
        raw_data.upload_raw_data_files(rid, [self.file])
        return rid, raw_data.get_raw_data_detail(rid)["files"][0]

    def test_bad_archive_preserves_all_rows_and_live_files(self):
        rid, row = self.upload()
        orig = resolve_data_path(row["file_path"])
        blob = config.ARCHIVE_DIR / self.digest[:2] / (self.digest + ".csv")
        blob.write_bytes(b"damaged")
        for delete, key in ((raw_data.delete_raw_data_file, row["id"]),
                            (raw_data.delete_raw_data, rid), (samples.delete_sample, self.sid)):
            with self.assertRaises(ConflictError):
                delete(key)
        self.assertEqual(orig.read_bytes(), self.file["content"])
        with db_session() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM deletion_audit").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM raw_data_files").fetchone()[0], 1)

    def test_missing_archive_blocks_each_attachment_owner(self):
        dataset = performance.create_performance_dataset(
            {"sample_id": self.sid, "dataset_name": "demo", "test_type": "demo"}, [self.file])
        char = characterization.create_characterization_files({"sample_id": self.sid, "category": "image"}, [self.file])
        (config.ARCHIVE_DIR / "manifest.jsonl").rename(config.ARCHIVE_DIR / "offline")
        for delete, key in ((performance.delete_performance_dataset, dataset["id"]),
                            (characterization.delete_characterization_file, char["ids"][0]),
                            (samples.delete_sample, self.sid)):
            with self.assertRaises(ConflictError):
                delete(key)
        self.assertEqual(len(performance.get_performance_dataset_files(dataset["id"])), 1)
        self.assertEqual(characterization.get_characterization_file(char["ids"][0])["sample_id"], self.sid)

    def test_no_db_backup_no_delete(self):
        with db_session() as db:
            step = db.execute("SELECT id FROM mes_route_steps LIMIT 1").fetchone()[0]
        with patch("app.deletion.backup_database", return_value=None):
            for delete, key in ((samples.delete_sample, self.sid), (mes.delete_mes_route_step, step)):
                with self.assertRaises(ConflictError):
                    delete(key)
        with db_session() as db:
            self.assertIsNotNone(db.execute("SELECT id FROM mes_route_steps WHERE id=?", (step,)).fetchone())
            self.assertIsNotNone(db.execute("SELECT id FROM samples WHERE id=?", (self.sid,)).fetchone())

    def test_recover_database_and_file_after_delete(self):
        rid, row = self.upload()
        live = resolve_data_path(row["file_path"])
        other = live.parent / "unregistered.txt"
        other.write_text("keep")
        raw_data.delete_raw_data(rid, raw_data_delete_preview(rid)["impact_digest"])
        self.assertFalse(live.exists())
        self.assertTrue(other.is_file())
        with db_session() as db:
            audit = db.execute("SELECT snapshot_json FROM deletion_audit WHERE table_name='raw_data'").fetchone()
            self.assertEqual(json.loads(audit[0])["id"], rid)
        dest = config.DATA_DIR / "recovered.csv"
        for tool, args in (("restore_file.py", ["--sha", self.digest, "--out", str(dest)]),
                           ("restore_db.py", ["--latest", "--yes"])):
            subprocess.run([sys.executable, str(config.ROOT / "scripts" / tool), "--data-dir",
                            str(config.DATA_DIR), *args], capture_output=True, check=True)
        self.assertEqual(dest.read_bytes(), self.file["content"])
        with db_session() as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(db.execute("SELECT sha256 FROM raw_data_files").fetchone()[0], self.digest)
