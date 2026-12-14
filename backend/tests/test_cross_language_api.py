import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.api.cross_language import (
    get_cross_language_concepts,
    post_cross_language_compare,
)
from app.api.curriculum import list_topics
from app.api.learning_profile import get_profile
from app.db.base import Base
from app.db.session import create_sqlite_engine
from app.main import create_app
from app.models.curriculum import Concept
from app.models.learning_event import LearningEvent
from app.models.student import Student, StudentSettings
from app.schemas.cross_language import CrossLanguageCompareRequest
from app.services.ai_admission import ai_admission
from app.services.curriculum_seed import seed_representative_curriculum
from app.services.llm_provider import LLMConnectionError, LLMResponse, LLMTimeoutError


def _valid_ai_json() -> str:
    return json.dumps(
        {
            "task_family": "cross_language_explanation",
            "neutral_overview": "Variables store values under symbolic names.",
            "python_explanation": "Python binds names dynamically to objects.",
            "python_code_example": "x = 5\npi: float = 3.14",
            "python_example_notes": "Type hints are optional.",
            "python_common_mistakes": [
                {
                    "title": "Shadowing built-ins",
                    "mistake": "sum = 0",
                    "correction": "total = 0",
                }
            ],
            "cpp_explanation": "C++ enforces static types at compile time.",
            "cpp_code_example": "int x = 5;\nconst double pi = 3.14;",
            "cpp_example_notes": "Initialize local primitives.",
            "cpp_common_mistakes": [
                {
                    "title": "Uninitialized local variable",
                    "mistake": "int x; std::cout << x;",
                    "correction": "int x = 0; std::cout << x;",
                }
            ],
            "syntax_differences": [
                {"aspect": "Types", "python": "Dynamic", "cpp": "Static"}
            ],
            "semantic_differences": [
                {"aspect": "Division", "python": "5 / 2 == 2.5", "cpp": "5 / 2 == 2"}
            ],
        }
    )


class TestCrossLanguageAPI(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        db_path = Path(self._tmpdir.name) / "test_cross_lang_api.db"
        self.engine = create_sqlite_engine(f"sqlite:///{db_path.as_posix()}")
        Base.metadata.create_all(self.engine)
        self.SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)

        with self.SessionLocal() as db:
            seed_representative_curriculum(db)
            db.add(
                Concept(
                    slug="concept-unmapped-demo",
                    title="Unmapped Demo Concept",
                    description="Concept with no Python or C++ topic mapped.",
                )
            )
            student = Student(display_name="Local Learner")
            db.add(student)
            db.flush()
            db.add(StudentSettings(student_id=student.id))
            db.commit()

    def tearDown(self) -> None:
        self.engine.dispose()
        self._tmpdir.cleanup()

    def test_routes_registered_in_app(self) -> None:
        app = create_app()
        paths = {route.path for route in app.routes}
        self.assertIn("/api/cross-language/concepts", paths)
        self.assertIn("/api/cross-language/compare", paths)

    def test_concepts_listing_filters_and_pagination(self) -> None:
        with self.SessionLocal() as db:
            r_all = get_cross_language_concepts(mapping_status=None, q=None, limit=50, offset=0, db=db)
            self.assertEqual(len(r_all.concepts), 12)

            r_complete = get_cross_language_concepts(mapping_status="complete", q=None, limit=50, offset=0, db=db)
            self.assertEqual(len(r_complete.concepts), 10)

            r_partial = get_cross_language_concepts(mapping_status="partial", q=None, limit=50, offset=0, db=db)
            self.assertEqual(len(r_partial.concepts), 1)
            self.assertEqual(r_partial.concepts[0].slug, "concept-manual-memory-management")

            r_unmapped = get_cross_language_concepts(mapping_status="unmapped", q=None, limit=50, offset=0, db=db)
            self.assertEqual(len(r_unmapped.concepts), 1)
            self.assertEqual(r_unmapped.concepts[0].slug, "concept-unmapped-demo")

            r_q = get_cross_language_concepts(mapping_status=None, q="control", limit=50, offset=0, db=db)
            self.assertEqual([c.slug for c in r_q.concepts], ["concept-control-flow", "concept-loops-and-iteration"])

            r_page = get_cross_language_concepts(mapping_status=None, q=None, limit=2, offset=1, db=db)
            self.assertEqual(len(r_page.concepts), 2)

    def test_missing_student_returns_404(self) -> None:
        with self.SessionLocal() as db:
            db.query(StudentSettings).delete()
            db.query(Student).delete()
            db.commit()

            with self.assertRaises(HTTPException) as ctx1:
                get_cross_language_concepts(mapping_status=None, q=None, limit=50, offset=0, db=db)
            self.assertEqual(ctx1.exception.status_code, 404)
            self.assertEqual(ctx1.exception.detail["code"], "STUDENT_NOT_FOUND")

            with self.assertRaises(HTTPException) as ctx2:
                post_cross_language_compare(
                    CrossLanguageCompareRequest(concept_slug="concept-variables-and-data-types", use_ai=False),
                    db=db,
                )
            self.assertEqual(ctx2.exception.status_code, 404)
            self.assertEqual(ctx2.exception.detail["code"], "STUDENT_NOT_FOUND")

    def test_compare_validation_and_unknown_concept(self) -> None:
        with self.SessionLocal() as db:
            with self.assertRaises(HTTPException) as ctx:
                post_cross_language_compare(
                    CrossLanguageCompareRequest(concept_slug="concept-nonexistent", use_ai=False),
                    db=db,
                )
            self.assertEqual(ctx.exception.status_code, 404)
            self.assertEqual(ctx.exception.detail["code"], "CONCEPT_NOT_FOUND")

        # Client-supplied student_id rejected by extra="forbid"
        with self.assertRaises(ValidationError):
            CrossLanguageCompareRequest.model_validate(
                {
                    "concept_slug": "concept-variables-and-data-types",
                    "student_id": "forged-id",
                }
            )

        # Unsupported language rejected
        with self.assertRaises(ValidationError):
            CrossLanguageCompareRequest.model_validate(
                {
                    "concept_slug": "concept-variables-and-data-types",
                    "source_language": "ruby",
                    "target_language": "cpp",
                }
            )

    def test_compare_ai_success_fallbacks_and_no_learning_events(self) -> None:
        with self.SessionLocal() as db:
            before_events = db.execute(select(func.count(LearningEvent.id))).scalar_one()

            # AI disabled
            r_disabled = post_cross_language_compare(
                CrossLanguageCompareRequest(concept_slug="concept-variables-and-data-types", use_ai=False),
                db=db,
            )
            self.assertEqual(r_disabled.generation_source, "fallback")
            self.assertEqual(r_disabled.fallback_reason, "ai_disabled")

            # AI success
            ok_resp = LLMResponse(
                text=_valid_ai_json(),
                model="qwen2.5-coder:7b",
                provider="ollama",
                finish_status="stop",
                duration_ms=25,
            )
            with patch("app.services.cross_language_service.OllamaProvider.generate", return_value=ok_resp):
                r_ai = post_cross_language_compare(
                    CrossLanguageCompareRequest(concept_slug="concept-variables-and-data-types", use_ai=True),
                    db=db,
                )
            self.assertEqual(r_ai.generation_source, "ai")
            assert r_ai.provenance is not None
            self.assertEqual(r_ai.provenance.template_id, "cross_language_compare")
            self.assertEqual(r_ai.provenance.task_family, "cross_language_explanation")

            # AI unavailable / timeout / invalid / busy
            with patch(
                "app.services.cross_language_service.OllamaProvider.generate",
                side_effect=LLMConnectionError("offline"),
            ):
                r_unavail = post_cross_language_compare(
                    CrossLanguageCompareRequest(concept_slug="concept-control-flow", use_ai=True),
                    db=db,
                )
            self.assertEqual(r_unavail.fallback_reason, "ai_unavailable")

            with patch(
                "app.services.cross_language_service.OllamaProvider.generate",
                side_effect=LLMTimeoutError("timeout"),
            ):
                r_timeout = post_cross_language_compare(
                    CrossLanguageCompareRequest(concept_slug="concept-control-flow", use_ai=True),
                    db=db,
                )
            self.assertEqual(r_timeout.fallback_reason, "ai_timeout")

            bad_resp = LLMResponse(
                text="not-json",
                model="qwen2.5-coder:7b",
                provider="ollama",
                finish_status="stop",
            )
            with patch("app.services.cross_language_service.OllamaProvider.generate", return_value=bad_resp):
                r_invalid = post_cross_language_compare(
                    CrossLanguageCompareRequest(concept_slug="concept-control-flow", use_ai=True),
                    db=db,
                )
            self.assertEqual(r_invalid.fallback_reason, "ai_invalid_output")

            with ai_admission.admit():
                r_busy = post_cross_language_compare(
                    CrossLanguageCompareRequest(concept_slug="concept-control-flow", use_ai=True),
                    db=db,
                )
            self.assertEqual(r_busy.fallback_reason, "ai_busy")

            # Zero fabricated learning events
            after_events = db.execute(select(func.count(LearningEvent.id))).scalar_one()
            self.assertEqual(after_events, before_events)

            # Regression smoke check on existing profile & curriculum endpoints
            self.assertIsNotNone(get_profile(db=db))
            self.assertGreater(len(list_topics(subject_slug=None, language_slug=None, db=db)), 0)


if __name__ == "__main__":
    unittest.main()
