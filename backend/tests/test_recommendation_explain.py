from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from alembic import command
from alembic.config import Config
from fastapi import HTTPException
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.api.recommendations import get_recommendations, post_recommendation_explain
from app.models.curriculum import ProgrammingLanguage, Subject, Topic
from app.models.recommendation import Recommendation
from app.models.student import Student, StudentSettings
from app.services.ai_admission import ai_admission
from app.services.llm_provider import LLMRequest, LLMResponse


def _alembic_cfg(db_url: str) -> Config:
    backend_dir = Path(__file__).resolve().parents[1]
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


class RecommendationExplainTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "test_rec_explain.db"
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
            db.add_all([subj, py])
            db.flush()
            db.add(Topic(subject_id=subj.id, language_id=py.id, slug="py-basics", title="Python Basics", difficulty_level="beginner", sort_order=1))
            s = Student(display_name="Explain Student", is_active=True)
            db.add(s)
            db.flush()
            db.add(StudentSettings(student_id=s.id, preferred_language="python", preferred_difficulty="beginner"))
            db.commit()

    def tearDown(self) -> None:
        self.engine.dispose()
        self._tmp.cleanup()

    def test_successful_ai_explanation_preserves_record_and_privacy(self) -> None:
        with self.SessionLocal() as db:
            rec = get_recommendations(category=None, language_slug=None, db=db).items[0]
            captured_prompts: list[str] = []

            def _fake_generate(self_provider, request: LLMRequest) -> LLMResponse:
                self.assertIsInstance(request, LLMRequest)
                self.assertEqual(self_provider.timeout_seconds, 15.0)
                captured_prompts.append(request.prompt)
                return LLMResponse(
                    text="Great place to start! Python Basics will build your foundation.",
                    model="qwen2.5-coder:7b",
                    provider="ollama",
                    finish_status="stop",
                )

            with patch("app.api.recommendations.OllamaProvider.generate", new=_fake_generate):
                res = post_recommendation_explain(rec.id, db=db)

            self.assertEqual(res.source, "ai")
            self.assertIn("Python Basics", res.explanation)
            self.assertEqual(len(captured_prompts), 1)
            self.assertNotIn("raw_payload", captured_prompts[0])
            self.assertNotIn("transcript", captured_prompts[0])

            db_rec = db.get(Recommendation, rec.id)
            self.assertIsNotNone(db_rec)
            self.assertEqual(db_rec.status, "active")
            self.assertEqual(db_rec.reason_summary, rec.reason_summary)

    def test_fallback_on_unavailable_busy_timeout_and_malformed_output(self) -> None:
        with self.SessionLocal() as db:
            rec = get_recommendations(category=None, language_slug=None, db=db).items[0]

            # 1. Unavailable / Timeout
            with patch("app.api.recommendations.OllamaProvider.generate", side_effect=TimeoutError("timed out")):
                res1 = post_recommendation_explain(rec.id, db=db)
            self.assertEqual(res1.source, "deterministic_fallback")
            self.assertEqual(res1.explanation, rec.reason_summary)

            # 2. Busy admission controller
            with ai_admission.admit():
                res2 = post_recommendation_explain(rec.id, db=db)
            self.assertEqual(res2.source, "deterministic_fallback")
            self.assertEqual(res2.explanation, rec.reason_summary)

            # 3. Empty or oversized output
            with patch(
                "app.api.recommendations.OllamaProvider.generate",
                return_value=LLMResponse(text="   ", model="qwen2.5-coder:7b", provider="ollama", finish_status="stop"),
            ):
                res3 = post_recommendation_explain(rec.id, db=db)
            self.assertEqual(res3.source, "deterministic_fallback")

            with patch(
                "app.api.recommendations.OllamaProvider.generate",
                return_value=LLMResponse(text="x" * 1001, model="qwen2.5-coder:7b", provider="ollama", finish_status="stop"),
            ):
                res4 = post_recommendation_explain(rec.id, db=db)
            self.assertEqual(res4.source, "deterministic_fallback")

    def test_missing_recommendation_returns_404(self) -> None:
        with self.SessionLocal() as db:
            with self.assertRaises(HTTPException) as ctx:
                post_recommendation_explain("missing-id", db=db)
            self.assertEqual(ctx.exception.status_code, 404)
            self.assertEqual(ctx.exception.detail["code"], "RECOMMENDATION_NOT_FOUND")
