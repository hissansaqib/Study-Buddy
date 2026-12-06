import tempfile
import unittest
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.db.session import create_sqlite_engine, transaction_scope
from app.models.student import Student, StudentSettings
from app.repositories.student_repo import create_local_student, get_local_student


class TransactionBoundaryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "tx_test.db"
        self.db_url = f"sqlite:///{self.db_path.as_posix()}"
        backend_dir = Path(__file__).resolve().parents[1]

        alembic_cfg = Config(str(backend_dir / "alembic.ini"))
        alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
        alembic_cfg.set_main_option("sqlalchemy.url", self.db_url)
        command.upgrade(alembic_cfg, "head")

        self.engine = create_sqlite_engine(self.db_url)
        self.Session = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)

    def tearDown(self) -> None:
        self.engine.dispose()
        self.temp_dir.cleanup()

    def test_successful_multi_record_commit(self) -> None:
        with self.Session() as db:
            student = create_local_student(db, "Atomic Learner")
            self.assertIsNotNone(student.id)

        with self.Session() as db:
            fetched = get_local_student(db)
            self.assertIsNotNone(fetched)
            self.assertEqual(fetched.display_name, "Atomic Learner")
            settings_count = db.execute(select(func.count()).select_from(StudentSettings)).scalar_one()
            self.assertEqual(settings_count, 1)

    def test_multi_record_rollback_leaves_no_partial_records(self) -> None:
        with self.Session() as db:
            with self.assertRaises(RuntimeError):
                with transaction_scope(db):
                    s = Student(display_name="Partial")
                    db.add(s)
                    db.flush()
                    raise RuntimeError("Simulated mid-transaction failure")

        with self.Session() as db:
            count = db.execute(select(func.count()).select_from(Student)).scalar_one()
            self.assertEqual(count, 0)

    def test_constraint_failure_rolls_back_and_subsequent_session_succeeds(self) -> None:
        with self.Session() as db:
            s = create_local_student(db, "Valid Student")

        # Duplicate settings violates UNIQUE(student_id)
        with self.Session() as db:
            with self.assertRaises(IntegrityError):
                with transaction_scope(db):
                    db.add(StudentSettings(student_id=s.id, theme="dark"))

        # Subsequent independent session works cleanly
        with self.Session() as db:
            fetched = get_local_student(db)
            self.assertIsNotNone(fetched)
            self.assertEqual(fetched.display_name, "Valid Student")


if __name__ == "__main__":
    unittest.main()
