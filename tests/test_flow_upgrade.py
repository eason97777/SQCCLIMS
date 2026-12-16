import tempfile
import unittest
import shutil
from pathlib import Path
from unittest.mock import patch
from app import config, migrations
from app.db import db_session
from app.features import samples


class FlowUpgrade(unittest.TestCase):
    def test_014_preserve_live_rows_and_retired_ids(self):
        with tempfile.TemporaryDirectory() as root:
            self.addCleanup(config.configure_paths, config.DATA_DIR)
            config.configure_paths(root)
            sql = Path(root, "migrations")
            sql.mkdir()
            for path in config.MIGRATIONS_DIR.glob("*.sql"):
                if int(path.name.split("_")[0]) <= 14:
                    shutil.copy(path, sql)
            with patch.object(config, "MIGRATIONS_DIR", sql):
                migrations.init_db()
                migrations.run_migrations()
                sid = samples.create_sample(dict(sample_code="A",name="D",category="fab",batch="01"))["id"]
                with db_session() as db:
                    db.execute("INSERT INTO chips(sample_id,chip_uid,operator,created_at) VALUES (?,'AA','demo','t')",(sid,))
                    db.execute("INSERT INTO chip_runs(chip_id,run_uid,tested_at,created_at) VALUES (1,'r','t','t')")
                    db.execute("INSERT INTO performance_datasets(sample_id,dataset_name,created_at) VALUES (?,'P','t')",(sid,))
                    db.execute("""INSERT INTO performance_dataset_files
                        (dataset_id,relative_path,original_filename,stored_filename,storage_path,created_at)
                        VALUES (1,'p','p','p','p','t')""")
                    db.execute("""INSERT INTO chip_results(run_id,performance_file_id,source_row,created_at,value,operator)
                        VALUES(1,1,1,'t',0,'demo')""")
                    db.execute("UPDATE sqlite_sequence SET seq=17 WHERE name='chip_results'")
            for _ in range(2):
                migrations.run_migrations()
            with db_session() as db:
                self.assertEqual(tuple(db.execute("SELECT id,value,operator FROM chip_results").fetchone()),(1,0,"demo"))
                self.assertEqual(db.execute("SELECT seq FROM sqlite_sequence WHERE name='chip_results'").fetchone()[0],17)
                self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())
