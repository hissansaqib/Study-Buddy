from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

from alembic import command
from alembic.config import Config
from fastapi import HTTPException
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker

from app.api.hints import post_hint_request
from app.models.curriculum import Concept, ProgrammingLanguage, Subject, Topic
from app.models.learning_event import LearningEvent
from app.models.student import Student, StudentSettings
from app.schemas.hint import HintRequest
from app.services.ai_admission import ai_admission
from app.services.llm_provider import LLMRequest, LLMResponse


def _alembic_cfg(db_url: str) -> Config:
    backend_dir = Path(__file__).resolve().parents[1]
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


class HintApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "test_hints.db"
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
            s = Student(display_name="Hint Student", is_active=True)
            db.add(s)
            db.flush()
            db.add(StudentSettings(student_id=s.id, preferred_language="python", preferred_difficulty="beginner"))
            db.commit()
            return s.id

    def test_missing_student_returns_404(self) -> None:
        with self.SessionLocal() as db:
            with self.assertRaises(HTTPException) as ctx:
                post_hint_request(HintRequest(category="conceptual", requested_level=1, problem_prompt="What is a loop?"), db=db)
            self.assertEqual(ctx.exception.status_code, 404)

    def test_insufficient_context_returns_clarification_without_event(self) -> None:
        self._create_student()
        with self.SessionLocal() as db:
            res = post_hint_request(HintRequest(category="conceptual", requested_level=1), db=db)
            self.assertEqual(res.source, "deterministic_fallback")
            self.assertIsNone(res.event_id)

    def test_sequential_progression_level4_gate_and_privacy(self) -> None:
        self._create_student()
        with self.SessionLocal() as db:
            # Cannot jump to level 2 without level 1
            with self.assertRaises(HTTPException) as ctx_jump:
                post_hint_request(
                    HintRequest(category="debugging", requested_level=2, language_slug="python", context_key="q1", code_snippet="print(x)"),
                    db=db,
                )
            self.assertEqual(ctx_jump.exception.status_code, 409)
            self.assertEqual(ctx_jump.exception.detail["code"], "INVALID_HINT_PROGRESSION")

            # Level 1..3 with AI mocked matching real synchronous LLMRequest -> LLMResponse contract
            def _fake_hint_generate(self_provider, request: LLMRequest) -> LLMResponse:
                self.assertIsInstance(request, LLMRequest)
                self.assertEqual(self_provider.timeout_seconds, 20.0)
                return LLMResponse(
                    text="AI hint text",
                    model="qwen2.5-coder:7b",
                    provider="ollama",
                    finish_status="stop",
                )

            with patch("app.services.hint_service.OllamaProvider.generate", new=_fake_hint_generate):
                r1 = post_hint_request(
                    HintRequest(category="debugging", requested_level=1, language_slug="python", context_key="q1", code_snippet="secret_code_123", idempotency_key="h1"),
                    db=db,
                )
                self.assertEqual(r1.source, "ai")
                self.assertIsNotNone(r1.event_id)

                r2 = post_hint_request(
                    HintRequest(category="debugging", requested_level=2, language_slug="python", context_key="q1", code_snippet="secret_code_123", personalized=False),
                    db=db,
                )
                self.assertFalse(r2.personalized)

                r3 = post_hint_request(
                    HintRequest(category="debugging", requested_level=3, language_slug="python", context_key="q1", code_snippet="secret_code_123"),
                    db=db,
                )
                self.assertEqual(r3.level, 3)

            # Level 4 without confirmation -> 409
            with self.assertRaises(HTTPException) as ctx_l4:
                post_hint_request(
                    HintRequest(category="debugging", requested_level=4, language_slug="python", context_key="q1", code_snippet="secret_code_123"),
                    db=db,
                )
            self.assertEqual(ctx_l4.exception.status_code, 409)
            self.assertEqual(ctx_l4.exception.detail["code"], "SOLUTION_REVEAL_CONFIRMATION_REQUIRED")

            # Level 4 with confirmation + busy admission -> fallback + event recorded + no raw code stored
            with ai_admission.admit():
                r4 = post_hint_request(
                    HintRequest(category="debugging", requested_level=4, confirm_solution_reveal=True, language_slug="python", context_key="q1", code_snippet="secret_code_123"),
                    db=db,
                )
            self.assertEqual(r4.source, "deterministic_fallback")
            self.assertTrue(r4.solution_revealed)
            self.assertIsNotNone(r4.warning)
            self.assertIsNotNone(r4.event_id)

            ev = db.execute(
                select(LearningEvent).where(LearningEvent.event_type == "tutor.hint.requested")
            ).scalars().all()[-1]
            self.assertIsNotNone(ev)
            self.assertNotIn("secret_code_123", ev.details_json)
            details = json.loads(ev.details_json)
            self.assertEqual(details["hint_level"], 4)
            self.assertTrue(details["solution_revealed"])
