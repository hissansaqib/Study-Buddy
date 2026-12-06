import os
import tempfile
import unittest
import uuid
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.db.session import create_sqlite_engine
from app.models.student import Student, StudentSettings


class DatabaseFoundationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_study_buddy.db"
        self.db_url = f"sqlite:///{self.db_path.as_posix()}"
        self.backend_dir = Path(__file__).resolve().parents[1]

        self.alembic_cfg = Config(str(self.backend_dir / "alembic.ini"))
        self.alembic_cfg.set_main_option("script_location", str(self.backend_dir / "alembic"))
        self.alembic_cfg.set_main_option("sqlalchemy.url", self.db_url)
        command.upgrade(self.alembic_cfg, "head")

        self.engine = create_sqlite_engine(self.db_url)
        self.Session = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)

    def tearDown(self) -> None:
        self.engine.dispose()
        os.environ.pop("STUDY_BUDDY_DB_PATH", None)
        self.temp_dir.cleanup()

    def test_pragmas_wal_fk_and_busy_timeout(self) -> None:
        with self.engine.connect() as conn:
            journal = conn.execute(text("PRAGMA journal_mode;")).scalar()
            fk = conn.execute(text("PRAGMA foreign_keys;")).scalar()
            timeout = conn.execute(text("PRAGMA busy_timeout;")).scalar()
        self.assertEqual(str(journal).lower(), "wal")
        self.assertEqual(fk, 1)
        self.assertEqual(timeout, 5000)

    def test_student_and_settings_crud_and_constraints(self) -> None:
        with self.Session() as db:
            student = Student(display_name="Test Learner")
            db.add(student)
            db.commit()
            db.refresh(student)

            # UUID & timestamp round-trip
            parsed_uuid = uuid.UUID(student.id)
            self.assertEqual(str(parsed_uuid), student.id)
            self.assertIsNotNone(student.created_at)

            settings = StudentSettings(student_id=student.id, theme="dark")
            db.add(settings)
            db.commit()

            # Duplicate settings for same student rejected
            dup = StudentSettings(student_id=student.id, theme="light")
            db.add(dup)
            with self.assertRaises(IntegrityError):
                db.commit()
            db.rollback()

            # Invalid FK rejected
            bad = StudentSettings(student_id=str(uuid.uuid4()), theme="light")
            db.add(bad)
            with self.assertRaises(IntegrityError):
                db.commit()
            db.rollback()

            # ON DELETE RESTRICT blocks deleting student with settings
            db.delete(student)
            with self.assertRaises(IntegrityError):
                db.commit()
            db.rollback()

    def test_migration_downgrade_and_reupgrade(self) -> None:
        command.downgrade(self.alembic_cfg, "base")
        insp = inspect(self.engine)
        self.assertNotIn("students", insp.get_table_names())
        self.assertNotIn("student_settings", insp.get_table_names())

        command.upgrade(self.alembic_cfg, "head")
        insp = inspect(self.engine)
        self.assertIn("students", insp.get_table_names())
        self.assertIn("student_settings", insp.get_table_names())


if __name__ == "__main__":
    unittest.main()
