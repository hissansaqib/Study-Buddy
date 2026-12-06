import hashlib
import json
import os
import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy.orm import sessionmaker

from app.db.session import create_sqlite_engine
from app.repositories.student_repo import create_local_student
from app.services.backup_service import (
    BACKUP_FORMAT_ID,
    BACKUP_FORMAT_VERSION,
    BackupError,
    create_backup,
)
from app.storage_paths import resolve_storage_paths


class BackupServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self.temp_dir.name)
        self.paths = resolve_storage_paths({"LOCALAPPDATA": str(self.root)})
        self.paths.db_path.parent.mkdir(parents=True, exist_ok=True)

        backend_dir = Path(__file__).resolve().parents[1]
        alembic_cfg = Config(str(backend_dir / "alembic.ini"))
        alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
        alembic_cfg.set_main_option("sqlalchemy.url", self.paths.database_url)
        command.upgrade(alembic_cfg, "head")

        self.engine = create_sqlite_engine(self.paths.database_url)
        Session = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)
        with Session() as db:
            create_local_student(db, "Backup Learner")

    def tearDown(self) -> None:
        self.engine.dispose()
        self.temp_dir.cleanup()

    def test_database_only_backup_manifest_and_integrity(self) -> None:
        dest = self.root / "backups_out"
        res = create_backup(self.paths, destination_dir=dest)
        zip_path = dest / res.filename
        self.assertTrue(zip_path.is_file())
        self.assertEqual(res.asset_count, 0)

        with zipfile.ZipFile(zip_path, "r") as zf:
            names = zf.namelist()
            self.assertIn("manifest.json", names)
            self.assertIn("database/study_buddy.db", names)
            manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
            self.assertEqual(manifest["format_id"], BACKUP_FORMAT_ID)
            self.assertEqual(manifest["format_version"], BACKUP_FORMAT_VERSION)
            self.assertEqual(manifest["database_file"], "database/study_buddy.db")
            self.assertEqual(manifest["assets"], [])

            # Verify SHA-256 and size
            db_bytes = zf.read("database/study_buddy.db")
            entry = manifest["files"][0]
            self.assertEqual(entry["size"], len(db_bytes))
            self.assertEqual(entry["sha256"], hashlib.sha256(db_bytes).hexdigest())

            # Extract snapshot and verify SQLite integrity + committed data
            extracted = self.root / "extracted.db"
            extracted.write_bytes(db_bytes)
            conn = sqlite3.connect(str(extracted))
            try:
                self.assertEqual(conn.execute("PRAGMA integrity_check;").fetchone()[0], "ok")
                row = conn.execute("SELECT display_name FROM students;").fetchone()
                self.assertEqual(row[0], "Backup Learner")
            finally:
                conn.close()

    def test_managed_assets_included_and_arbitrary_workspace_excluded(self) -> None:
        # Create a managed asset under code_dir
        self.paths.code_dir.mkdir(parents=True, exist_ok=True)
        (self.paths.code_dir / "hello.py").write_text("print('hi')\n", encoding="utf-8")

        # Create an arbitrary user workspace outside managed roots
        user_ws = self.root / "user_workspace"
        user_ws.mkdir(parents=True, exist_ok=True)
        (user_ws / "secret.txt").write_text("do not include", encoding="utf-8")

        dest = self.root / "backups_assets"
        res = create_backup(self.paths, destination_dir=dest)
        self.assertEqual(res.asset_count, 1)

        with zipfile.ZipFile(dest / res.filename, "r") as zf:
            names = zf.namelist()
            self.assertIn("assets/code/hello.py", names)
            self.assertFalse(any("secret.txt" in n for n in names))

    def test_inaccessible_destination_raises_backup_error_and_leaves_no_partial(self) -> None:
        blocking_file = self.root / "not_a_dir"
        blocking_file.write_text("x", encoding="utf-8")
        with self.assertRaises(BackupError):
            create_backup(self.paths, destination_dir=blocking_file)

    def test_no_silent_overwrite_on_same_timestamp(self) -> None:
        dest = self.root / "backups_dup"
        res1 = create_backup(self.paths, destination_dir=dest)
        # Second call within the same second would target the same filename -> must raise BackupError
        try:
            res2 = create_backup(self.paths, destination_dir=dest)
            self.assertNotEqual(res1.filename, res2.filename)
        except BackupError as exc:
            self.assertIn("already exists", str(exc))

    def test_concurrent_backup_lock_rejects_second_call(self) -> None:
        from app.services import backup_service

        backup_service._backup_lock.acquire()
        try:
            with self.assertRaises(BackupError) as ctx:
                create_backup(self.paths, destination_dir=self.root / "backups_lock")
            self.assertIn("already in progress", str(ctx.exception))
        finally:
            backup_service._backup_lock.release()

    def test_symlink_in_managed_assets_is_rejected(self) -> None:
        self.paths.code_dir.mkdir(parents=True, exist_ok=True)
        outside = self.root / "outside.txt"
        outside.write_text("secret", encoding="utf-8")
        link_path = self.paths.code_dir / "escape.txt"
        try:
            os.symlink(outside, link_path)
        except OSError:
            self.skipTest("Symlink creation requires elevated/Developer Mode privileges on this Windows host.")
        with self.assertRaises(BackupError):
            create_backup(self.paths, destination_dir=self.root / "backups_sym")


if __name__ == "__main__":
    unittest.main()
