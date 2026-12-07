import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.db.session import create_sqlite_engine
from app.models.curriculum import Concept, ContentItem, ContentVersion
from app.models.learning_event import LearningEvent
from app.models.learning_profile import ConceptMasteryRecord, RecurringMistakeRecord
from app.models.student import Student, StudentSettings
from app.schemas.cross_language import CrossLanguageCompareRequest
from app.services.ai_admission import ai_admission
from app.services.cross_language_service import (
    ConceptNotFoundError,
    compare_cross_language_concept,
    list_cross_language_concepts,
)
from app.services.curriculum_seed import seed_representative_curriculum
from app.services.llm_provider import (
    LLMAvailabilityStatus,
    LLMConnectionError,
    LLMRequest,
    LLMResponse,
    LLMTimeoutError,
)


class _StubProvider:
    def __init__(self, response_text: str | None = None, error: Exception | None = None) -> None:
        self._response_text = response_text
        self._error = error

    def generate(self, request: LLMRequest) -> LLMResponse:
        if self._error is not None:
            raise self._error
        return LLMResponse(
            text=self._response_text or "",
            model="qwen2.5-coder:7b",
            provider="ollama",
            finish_status="stop",
            duration_ms=42,
        )

    def is_available(self) -> bool:
        return self._error is None

    def check_status(self) -> LLMAvailabilityStatus:
        return LLMAvailabilityStatus("ready", True, True, "ok")


def _valid_ai_payload() -> str:
    return json.dumps(
        {
            "task_family": "cross_language_explanation",
            "neutral_overview": "Variables associate names with values.",
            "python_explanation": "Python binds names dynamically to typed objects.",
            "python_code_example": "x = 10\ny: float = 2.5",
            "python_example_notes": "Type hints are optional.",
            "python_common_mistakes": [
                {
                    "title": "Rebinding built-in names",
                    "mistake": "list = [1, 2]",
                    "correction": "items = [1, 2]",
                }
            ],
            "cpp_explanation": "C++ requires static types determined at compile time.",
            "cpp_code_example": "int x = 10;\ndouble y = 2.5;",
            "cpp_example_notes": "Always initialize local variables.",
            "cpp_common_mistakes": [
                {
                    "title": "Uninitialized local int",
                    "mistake": "int x; std::cout << x;",
                    "correction": "int x = 0; std::cout << x;",
                }
            ],
            "syntax_differences": [
                {
                    "aspect": "Declaration",
                    "python": "x = 10",
                    "cpp": "int x = 10;",
                }
            ],
            "semantic_differences": [
                {
                    "aspect": "Typing",
                    "python": "Dynamic at runtime",
                    "cpp": "Static at compile time",
                }
            ],
        }
    )


class TestCrossLanguageService(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        db_path = Path(self._tmpdir.name) / "test_cross_lang.db"
        self.engine = create_sqlite_engine(f"sqlite:///{db_path.as_posix()}")
        Base.metadata.create_all(self.engine)
        self.SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)
        with self.SessionLocal() as db:
            seed_representative_curriculum(db)
            student = Student(display_name="Local Learner")
            db.add(student)
            db.flush()
            db.add(StudentSettings(student_id=student.id))
            db.commit()
            self.student_id = student.id

    def tearDown(self) -> None:
        self.engine.dispose()
        self._tmpdir.cleanup()

    def test_schema_rejects_unsupported_languages_and_malformed_slugs(self) -> None:
        with self.assertRaises(ValidationError):
            CrossLanguageCompareRequest(
                concept_slug="concept-variables-and-data-types",
                source_language="java",  # type: ignore[arg-type]
                target_language="cpp",
            )
        with self.assertRaises(ValidationError):
            CrossLanguageCompareRequest(
                concept_slug="concept-variables-and-data-types",
                source_language="python",
                target_language="python",
            )
        with self.assertRaises(ValidationError):
            CrossLanguageCompareRequest(
                concept_slug="INVALID SLUG!!",
                source_language="python",
                target_language="cpp",
            )

    def test_list_concepts_complete_and_partial_mappings_and_missing_mastery(self) -> None:
        with self.SessionLocal() as db:
            res = list_cross_language_concepts(db)
            by_slug = {c.slug: c for c in res.concepts}

            self.assertIn("concept-variables-and-data-types", by_slug)
            self.assertEqual(by_slug["concept-variables-and-data-types"].mapping_status, "complete")
            self.assertIsNotNone(by_slug["concept-variables-and-data-types"].mapped_topics["python"])
            self.assertIsNotNone(by_slug["concept-variables-and-data-types"].mapped_topics["cpp"])

            self.assertIn("concept-manual-memory-management", by_slug)
            self.assertEqual(by_slug["concept-manual-memory-management"].mapping_status, "partial")
            self.assertIsNone(by_slug["concept-manual-memory-management"].mapped_topics["python"])
            self.assertIsNotNone(by_slug["concept-manual-memory-management"].mapped_topics["cpp"])

            # Missing mastery must never be fabricated
            m = by_slug["concept-variables-and-data-types"].mastery_by_language
            for scope in ("conceptual", "python", "cpp"):
                self.assertEqual(m[scope].mastery_state, "insufficient_evidence")
                self.assertEqual(m[scope].mastery_score, 0.0)
                self.assertEqual(m[scope].evidence_count, 0)

    def test_unknown_concept_raises_not_found(self) -> None:
        with self.SessionLocal() as db:
            req = CrossLanguageCompareRequest(concept_slug="concept-does-not-exist", use_ai=False)
            with self.assertRaises(ConceptNotFoundError):
                compare_cross_language_concept(db, req)

    def test_mastery_and_recurring_mistakes_remain_strictly_separated_by_language(self) -> None:
        with self.SessionLocal() as db:
            concept = db.execute(
                select(Concept).where(Concept.slug == "concept-variables-and-data-types")
            ).scalar_one()
            db.add_all(
                [
                    ConceptMasteryRecord(
                        student_id=self.student_id,
                        concept_id=concept.id,
                        language_slug=None,
                        mastery_state="developing",
                        mastery_score=0.5,
                        confidence_score=0.4,
                        evidence_count=2,
                    ),
                    ConceptMasteryRecord(
                        student_id=self.student_id,
                        concept_id=concept.id,
                        language_slug="python",
                        mastery_state="proficient",
                        mastery_score=0.85,
                        confidence_score=0.8,
                        evidence_count=5,
                    ),
                    RecurringMistakeRecord(
                        student_id=self.student_id,
                        concept_id=concept.id,
                        language_slug="python",
                        mistake_key="py_shadow_builtin",
                        description="Shadowed built-in list name in Python",
                        occurrence_count=2,
                    ),
                    RecurringMistakeRecord(
                        student_id=self.student_id,
                        concept_id=concept.id,
                        language_slug="cpp",
                        mistake_key="cpp_int_div",
                        description="Unexpected integer division truncation in C++",
                        occurrence_count=3,
                    ),
                ]
            )
            db.commit()

            req = CrossLanguageCompareRequest(
                concept_slug="concept-variables-and-data-types",
                use_ai=False,
            )
            resp = compare_cross_language_concept(db, req)

            m = resp.personalization.mastery_by_language
            self.assertEqual(m["conceptual"].mastery_state, "developing")
            self.assertEqual(m["python"].mastery_state, "proficient")
            self.assertEqual(m["python"].mastery_score, 0.85)
            self.assertEqual(m["cpp"].mastery_state, "insufficient_evidence")
            self.assertEqual(m["cpp"].evidence_count, 0)
            self.assertEqual(resp.personalization.anchor_language, "python")

            self.assertEqual(
                resp.personalization.recurring_mistakes_by_language["python"],
                ["Shadowed built-in list name in Python"],
            )
            self.assertEqual(
                resp.personalization.recurring_mistakes_by_language["cpp"],
                ["Unexpected integer division truncation in C++"],
            )

    def test_valid_ai_output_returns_trusted_provenance_and_no_side_effects(self) -> None:
        with self.SessionLocal() as db:
            before_items = db.execute(select(func.count(ContentItem.id))).scalar_one()
            before_versions = db.execute(select(func.count(ContentVersion.id))).scalar_one()
            before_events = db.execute(select(func.count(LearningEvent.id))).scalar_one()

            req = CrossLanguageCompareRequest(
                concept_slug="concept-variables-and-data-types",
                use_ai=True,
            )
            resp = compare_cross_language_concept(db, req, provider=_StubProvider(_valid_ai_payload()))

            self.assertEqual(resp.generation_source, "ai")
            self.assertIsNone(resp.fallback_reason)
            self.assertIsNotNone(resp.provenance)
            assert resp.provenance is not None
            self.assertEqual(resp.provenance.task_family, "cross_language_explanation")
            self.assertEqual(resp.provenance.template_id, "cross_language_compare")
            self.assertEqual(resp.provenance.template_version, 1)
            self.assertEqual(resp.provenance.model, "qwen2.5-coder:7b")
            self.assertEqual(resp.provenance.provider, "ollama")
            self.assertEqual(resp.provenance.concept_slug, "concept-variables-and-data-types")

            # No fabricated canonical content or learning events
            self.assertEqual(db.execute(select(func.count(ContentItem.id))).scalar_one(), before_items)
            self.assertEqual(db.execute(select(func.count(ContentVersion.id))).scalar_one(), before_versions)
            self.assertEqual(db.execute(select(func.count(LearningEvent.id))).scalar_one(), before_events)

    def test_ai_fallback_on_invalid_output_unavailable_timeout_and_busy(self) -> None:
        with self.SessionLocal() as db:
            req = CrossLanguageCompareRequest(
                concept_slug="concept-manual-memory-management",
                use_ai=True,
            )

            # Invalid JSON
            r_invalid = compare_cross_language_concept(db, req, provider=_StubProvider("not json"))
            self.assertEqual(r_invalid.generation_source, "fallback")
            self.assertEqual(r_invalid.fallback_reason, "ai_invalid_output")
            self.assertIsNone(r_invalid.provenance)
            self.assertEqual(r_invalid.mapping_status, "partial")
            self.assertIsNone(r_invalid.languages["python"].topic_slug)
            self.assertEqual(r_invalid.languages["cpp"].topic_slug, "cpp-pointers-and-memory")

            # Connection error
            r_unavail = compare_cross_language_concept(
                db, req, provider=_StubProvider(error=LLMConnectionError("offline"))
            )
            self.assertEqual(r_unavail.generation_source, "fallback")
            self.assertEqual(r_unavail.fallback_reason, "ai_unavailable")

            # Timeout
            r_timeout = compare_cross_language_concept(
                db, req, provider=_StubProvider(error=LLMTimeoutError("timed out"))
            )
            self.assertEqual(r_timeout.generation_source, "fallback")
            self.assertEqual(r_timeout.fallback_reason, "ai_timeout")

            # Admission busy
            with ai_admission.admit():
                r_busy = compare_cross_language_concept(
                    db, req, provider=_StubProvider(_valid_ai_payload())
                )
            self.assertEqual(r_busy.generation_source, "fallback")
            self.assertEqual(r_busy.fallback_reason, "ai_busy")


if __name__ == "__main__":
    unittest.main()
