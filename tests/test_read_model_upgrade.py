"""004 upgrade checks. Never run migrations against a working lab database."""
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import config, migrations
from app.db import db_session
from app.features import raw_data, samples, test_data


class ReadModelUpgradeTests(unittest.TestCase):
    def test_migration_prefixes_are_unique(self):
        versions = [int(migrations.migration_version(p.name))
                    for p in config.MIGRATIONS_DIR.glob("*.sql")]
        self.assertEqual(len(versions), len(set(versions)), "Duplicate migration number")

    def test_007_008_keep_original_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            original_dir = config.DATA_DIR
            sql = Path(tmp) / "migrations"
            sql.mkdir()
            files = {int(migrations.migration_version(p.name)): p
                     for p in config.MIGRATIONS_DIR.glob("*.sql")}
            for version in range(1, 7):
                shutil.copy(files[version], sql)
            try:
                config.configure_paths(tmp)
                with patch.object(config, "MIGRATIONS_DIR", sql):
                    migrations.init_db()
                    migrations.run_migrations()
                    self.seed_sources()
                    before = self.snapshot()
                    for version in (7, 8):
                        shutil.copy(files[version], sql)
                        migrations.run_migrations()
                        self.assertEqual(self.snapshot(), before)
                        with db_session() as conn:
                            row = conn.execute(
                                "SELECT checksum FROM schema_migrations WHERE version = ?",
                                (f"{version:03d}",),
                            ).fetchone()
                            self.assertEqual(row["checksum"], migrations.migration_checksum(files[version]))
                            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
                    migrations.run_migrations()
                    self.assertEqual(self.snapshot(), before)
            finally:
                config.configure_paths(original_dir)

    def seed_sources(self):
        sample = samples.create_sample(dict(sample_code="upgrade", name="demo",
                                            category="test", batch="01"))
        sid = sample["id"]
        test_data.create_test_data(dict(sample_id=sid, test_name="R", metric_name="Rs",
                                        numeric_value=12, unit="ohm"))
        raw = raw_data.create_raw_data(dict(sample_id=sid, raw_data_name="map",
                                           data_type="resistance"))
        with db_session() as conn:
            pid = conn.execute(
                """INSERT INTO parsed_data(raw_data_id,sample_id,data_type,created_at,record_count)
                   VALUES (?,?,'resistance',CURRENT_TIMESTAMP,1)""", (raw["id"], sid)
            ).lastrowid
            conn.execute(
                """INSERT INTO parsed_records(parsed_data_id,raw_data_id,sample_id,data_type,numeric_value)
                   VALUES (?,?,?,'resistance',25)""", (pid, raw["id"], sid)
            )
            conn.execute(
                """INSERT INTO raw_data_files(raw_data_id,original_filename,stored_filename,file_path,created_at)
                   VALUES (?,'a.csv','a.csv','a.csv',CURRENT_TIMESTAMP)""", (raw["id"],)
            )
            dataset = conn.execute(
                """INSERT INTO performance_datasets(sample_id,dataset_name,created_at)
                   VALUES (?,'demo',CURRENT_TIMESTAMP)""", (sid,)
            ).lastrowid
            conn.execute(
                """INSERT INTO performance_dataset_files(dataset_id,relative_path,original_filename,
                   stored_filename,storage_path,created_at)
                   VALUES (?,'b.csv','b.csv','b.csv','b.csv',CURRENT_TIMESTAMP)""", (dataset,)
            )

    def snapshot(self):
        tables = ("samples", "test_data", "parsed_data", "parsed_records", "raw_data",
                  "raw_data_files", "performance_datasets", "performance_dataset_files")
        with db_session() as conn:
            return {name: conn.execute(f"SELECT * FROM {name} ORDER BY id").fetchall()
                    for name in tables}
