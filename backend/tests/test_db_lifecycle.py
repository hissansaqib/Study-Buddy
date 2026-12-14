import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker

from app.db.session import create_sqlite_engine
from app.main import create_app
from app.repositories.student_repo import create_local_student
from app.services.backup_service import create_backup
from app.services.restore_service import restore_backup
from app.storage_paths import StoragePathError, resolve_storage_paths


class DatabaseLifecycleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self.temp_dir.name)
        self.backend_dir = Path(__file__).resolve().parents[1]

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def _alembic_cfg(self, db_url: str) -> Config:
        cfg = Config(str(self.backend_dir / "alembic.ini"))
        cfg.set_main_option("script_location", str(self.backend_dir / "alembic"))
        cfg.set_main_option("sqlalchemy.url", db_url)
        return cfg

    def test_fresh_initialization_and_idempotent_reupgrade(self) -> None:
        paths = resolve_storage_paths({"LOCALAPPDATA": str(self.root / "fresh")})
        paths.db_path.parent.mkdir(parents=True, exist_ok=True)
        cfg = self._alembic_cfg(paths.database_url)

        command.upgrade(cfg, "head")
        self.assertTrue(paths.db_path.is_file())

        eng = create_sqlite_engine(paths.database_url)
        try:
            with eng.connect() as conn:
                tables = {
                    r[0]
                    for r in conn.execute(
                        text("SELECT name FROM sqlite_master WHERE type='table';")
                    ).fetchall()
                }
                self.assertIn("students", tables)
                self.assertIn("student_settings", tables)
                self.assertIn("alembic_version", tables)
                ver = conn.execute(text("SELECT version_num FROM alembic_version;")).fetchone()[0]
                self.assertEqual(ver, "0015_conversation_tags_and_categories")
                self.assertEqual(conn.execute(text("PRAGMA journal_mode;")).fetchone()[0].lower(), "wal")
                self.assertEqual(conn.execute(text("PRAGMA foreign_keys;")).fetchone()[0], 1)

            Session = sessionmaker(autocommit=False, autoflush=False, bind=eng)
            with Session() as db:
                student = create_local_student(db, "Fresh Learner")
                self.assertEqual(student.display_name, "Fresh Learner")

            # Repeating upgrade to head must be idempotent and preserve data.
            command.upgrade(cfg, "head")
            with Session() as db:
                count = db.execute(text("SELECT COUNT(*) FROM students;")).fetchone()[0]
                self.assertEqual(count, 1)
        finally:
            eng.dispose()

    def test_existing_baseline_upgrade_preserves_records(self) -> None:
        paths = resolve_storage_paths({"LOCALAPPDATA": str(self.root / "upgrade")})
        paths.db_path.parent.mkdir(parents=True, exist_ok=True)
        cfg = self._alembic_cfg(paths.database_url)
        command.upgrade(cfg, "0001_initial")

        eng = create_sqlite_engine(paths.database_url)
        try:
            Session = sessionmaker(autocommit=False, autoflush=False, bind=eng)
            with Session() as db:
                create_local_student(db, "Existing Learner")
        finally:
            eng.dispose()

        command.upgrade(cfg, "head")
        command.upgrade(cfg, "head")

        eng2 = create_sqlite_engine(paths.database_url)
        try:
            with eng2.connect() as conn:
                ver = conn.execute(text("SELECT version_num FROM alembic_version;")).fetchone()[0]
                self.assertEqual(ver, "0015_conversation_tags_and_categories")
                name = conn.execute(text("SELECT display_name FROM students;")).fetchone()[0]
                self.assertEqual(name, "Existing Learner")
                self.assertEqual(conn.execute(text("PRAGMA integrity_check;")).fetchone()[0], "ok")
        finally:
            eng2.dispose()

    def test_missing_and_invalid_database_handling_is_sanitized_and_non_destructive(self) -> None:
        # 1. Invalid storage path configuration
        with self.assertRaises(StoragePathError):
            resolve_storage_paths({"LOCALAPPDATA": "", "STUDY_BUDDY_DB_PATH": "   "})

        # 2. Missing parent directory -> SQLAlchemyError, no silent fallback
        missing_db = self.root / "nonexistent_dir" / "study_buddy.db"
        eng_missing = create_sqlite_engine(f"sqlite:///{missing_db.as_posix()}")
        try:
            with self.assertRaises(SQLAlchemyError):
                with eng_missing.connect() as conn:
                    conn.execute(text("SELECT 1;"))
            self.assertFalse(missing_db.exists())
        finally:
            eng_missing.dispose()

        # 3. Database path pointing to a directory -> SQLAlchemyError + sanitized handler
        dir_db = self.root / "db_as_dir"
        dir_db.mkdir()
        eng_dir = create_sqlite_engine(f"sqlite:///{dir_db.as_posix()}")
        app = create_app()
        handler = app.exception_handlers[SQLAlchemyError]
        try:
            with self.assertRaises(SQLAlchemyError) as ctx:
                with eng_dir.connect() as conn:
                    conn.execute(text("SELECT 1;"))
            resp = handler(None, ctx.exception)
            self.assertEqual(resp.status_code, 500)
            self.assertEqual(resp.body, b'{"detail":"Internal database error."}')
            self.assertNotIn(str(dir_db).encode(), resp.body)
        finally:
            eng_dir.dispose()

        # 4. Existing invalid file is preserved, not silently replaced
        invalid_db = self.root / "invalid.db"
        original_bytes = b"NOT_A_VALID_SQLITE_FILE_12345"
        invalid_db.write_bytes(original_bytes)
        eng_inv = create_sqlite_engine(f"sqlite:///{invalid_db.as_posix()}")
        try:
            with self.assertRaises(SQLAlchemyError):
                with eng_inv.connect() as conn:
                    conn.execute(text("SELECT * FROM students;"))
            self.assertEqual(invalid_db.read_bytes(), original_bytes)
        finally:
            eng_inv.dispose()

    def test_corrupt_database_detection_and_clean_recovery(self) -> None:
        # Create a valid backup first
        paths = resolve_storage_paths({"LOCALAPPDATA": str(self.root / "source")})
        paths.db_path.parent.mkdir(parents=True, exist_ok=True)
        command.upgrade(self._alembic_cfg(paths.database_url), "head")
        eng = create_sqlite_engine(paths.database_url)
        try:
            Session = sessionmaker(autocommit=False, autoflush=False, bind=eng)
            with Session() as db:
                create_local_student(db, "Recovered Learner")
        finally:
            eng.dispose()

        backup_res = create_backup(paths, destination_dir=self.root / "backups")
        backup_zip = self.root / "backups" / backup_res.filename

        # Corrupt the database file
        corrupt_bytes = b"SQLite format 3\x00" + (b"\xff" * 4096)
        paths.db_path.write_bytes(corrupt_bytes)

        # Corrupt DB must raise SQLAlchemyError, return sanitized 500, and not recreate the DB
        eng_corrupt = create_sqlite_engine(paths.database_url)
        app = create_app()
        handler = app.exception_handlers[SQLAlchemyError]
        try:
            with self.assertRaises(SQLAlchemyError) as ctx:
                with eng_corrupt.connect() as conn:
                    conn.execute(text("SELECT * FROM students;"))
            resp = handler(None, ctx.exception)
            self.assertEqual(resp.status_code, 500)
            self.assertEqual(resp.body, b'{"detail":"Internal database error."}')
            self.assertNotIn(b"sqlite", resp.body.lower())
            self.assertNotIn(str(paths.db_path).encode(), resp.body)
        finally:
            eng_corrupt.dispose()

        # Corrupt file must remain untouched
        self.assertEqual(paths.db_path.read_bytes(), corrupt_bytes)

        # Restore into a separate clean destination
        clean_dest = self.root / "recovered_clean"
        res = restore_backup(backup_zip, clean_dest, paths)
        self.assertTrue(res.database_path.is_file())
        conn = sqlite3.connect(str(res.database_path))
        try:
            self.assertEqual(conn.execute("PRAGMA integrity_check;").fetchone()[0], "ok")
            row = conn.execute("SELECT display_name FROM students;").fetchone()
            self.assertEqual(row[0], "Recovered Learner")
        finally:
            conn.close()
        self.assertEqual(paths.db_path.read_bytes(), corrupt_bytes)


if __name__ == "__main__":
    unittest.main()
