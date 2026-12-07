from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

from alembic import command
from alembic.config import Config
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker

from app.api.coding_lab import get_status, post_execute
from app.models.curriculum import Concept, ProgrammingLanguage, Subject, Topic
from app.models.learning_event import LearningEvent
from app.models.student import Student, StudentSettings
from app.schemas.coding_lab import CodingLabExecuteRequest
from app.services.execution_adapter import ExecutionResult


def _alembic_cfg(db_url: str) -> Config:
    backend_dir = Path(__file__).resolve().parents[1]
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


class CodingLabApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "test_coding_lab.db"
        self.db_url = f"sqlite:///{self.db_path}"
        command.upgrade(_alembic_cfg(self.db_url), "head")
        self.engine = create_engine(self.db_url, connect_args={"check_same_thread": False})

        @event.listens_for(self.engine, "connect")
        def _fk_on(dbapi_conn, _conn_record):
            dbapi_conn.execute("PRAGMA foreign_keys=ON")

        self.SessionLocal = sessionmaker(bind=self.engine, autoflush=False, autocommit=False)

        with self.SessionLocal() as db:
            subj = Subject(slug="programming", title="Programming", sort_order=1)
            py = ProgrammingLanguage(slug="python", name="Python", sort_order=1)
            cpp = ProgrammingLanguage(slug="cpp", name="C++", sort_order=2)
            db.add_all([subj, py, cpp])
            db.flush()
            db.add(Topic(subject_id=subj.id, language_id=py.id, slug="py-basics", title="Python Basics", difficulty_level="beginner", sort_order=1))
            db.add(Concept(slug="variables", title="Variables"))
            db.commit()

    def tearDown(self) -> None:
        self.engine.dispose()
        self._tmp.cleanup()

    def _create_student(self) -> str:
        with self.SessionLocal() as db:
            s = Student(display_name="Lab Student", is_active=True)
            db.add(s)
            db.flush()
            db.add(StudentSettings(student_id=s.id, preferred_language="python", preferred_difficulty="beginner"))
            db.commit()
            return s.id

    def test_missing_student_returns_404(self) -> None:
        with self.SessionLocal() as db:
            with self.assertRaises(HTTPException) as ctx:
                get_status(db=db)
            self.assertEqual(ctx.exception.status_code, 404)

    def test_status_and_sandbox_unavailable_returns_503_and_records_unavailable_event(self) -> None:
        self._create_student()
        with self.SessionLocal() as db:
            with patch("app.services.execution_adapter.ContainerExecutionAdapter._detect_runtime", return_value=None):
                st = get_status(db=db)
                self.assertFalse(st.available)

                with self.assertRaises(HTTPException) as ctx_503:
                    post_execute(
                        CodingLabExecuteRequest(
                            language_slug="python",
                            code="SECRET_CODE = 123",
                            stdin="SECRET_STDIN",
                            topic_slug="py-basics",
                        ),
                        db=db,
                    )
                self.assertEqual(ctx_503.exception.status_code, 503)
                self.assertEqual(ctx_503.exception.detail["code"], "SANDBOX_UNAVAILABLE")

            events = db.execute(select(LearningEvent).where(LearningEvent.event_type == "coding.execution.attempted")).scalars().all()
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0].outcome_status, "unavailable")
            self.assertNotIn("SECRET_CODE", events[0].details_json)
            self.assertNotIn("SECRET_STDIN", events[0].details_json)

    def test_validation_mocked_execution_idempotency_and_language_separation(self) -> None:
        self._create_student()
        with self.assertRaises(ValidationError):
            CodingLabExecuteRequest(language_slug="java", code="class X {}")  # type: ignore[arg-type]

        with self.SessionLocal() as db:
            with patch(
                "app.services.execution_adapter.ContainerExecutionAdapter.execute",
                return_value=ExecutionResult(status="passed", stdout="42\n", stderr="", exit_code=0, duration_ms=12),
            ):
                r1 = post_execute(
                    CodingLabExecuteRequest(
                        language_slug="python",
                        code="print(42)",
                        topic_slug="py-basics",
                        concept_slug="variables",
                        idempotency_key="exec-1",
                    ),
                    db=db,
                )
                self.assertEqual(r1.status, "passed")
                self.assertEqual(r1.stdout, "42\n")
                self.assertIsNotNone(r1.event_id)

                # Reusing idempotency_key with a new execution attempt returns 409 conflict
                with self.assertRaises(HTTPException) as ctx_409:
                    post_execute(
                        CodingLabExecuteRequest(
                            language_slug="python",
                            code="print(42)",
                            topic_slug="py-basics",
                            concept_slug="variables",
                            idempotency_key="exec-1",
                        ),
                        db=db,
                    )
                self.assertEqual(ctx_409.exception.status_code, 409)

            with patch(
                "app.services.execution_adapter.ContainerExecutionAdapter.execute",
                return_value=ExecutionResult(status="compile_error", stdout="", stderr="err", exit_code=1, duration_ms=15, error_message="Compile failed"),
            ):
                r_cpp = post_execute(
                    CodingLabExecuteRequest(
                        language_slug="cpp",
                        code="int main(){",
                        idempotency_key="exec-cpp-1",
                    ),
                    db=db,
                )
                self.assertEqual(r_cpp.status, "compile_error")

            events = db.execute(select(LearningEvent).where(LearningEvent.event_type == "coding.execution.attempted")).scalars().all()
            self.assertEqual(len(events), 2)
            langs = {json.loads(e.details_json)["language_slug"] for e in events}
            self.assertEqual(langs, {"python", "cpp"})
