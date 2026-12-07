import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.models.curriculum import Concept, ContentItem, ContentVersion, Topic
from app.models.learning_event import LearningEvent
from app.models.learning_profile import (
    ConceptMasteryRecord,
    DerivedEvidence,
    RecurringMistakeRecord,
)
from app.models.student import Student
from app.schemas.learning_event import LearningEventCreate
from app.schemas.revision import (
    RevisionAISummaryRequest,
    RevisionActivityRequest,
)
from app.services.ai_admission import AIAdmissionBusyError
from app.services.curriculum_seed import seed_representative_curriculum
from app.services.learning_event_service import record_learning_event
from app.services.learning_profile_derivation import recompute_profile
from app.services.llm_provider import (
    LLMProvider,
    LLMProviderError,
    LLMRequest,
    LLMResponse,
    LLMTimeoutError,
)
from app.services.revision_service import (
    RevisionTargetNotFoundError,
    generate_revision_ai_summary,
    get_revision_sheet,
    list_revision_catalog,
    record_revision_activity,
)


class _StubLLMProvider(LLMProvider):
    provider_name = "ollama"
    model = "qwen2.5-coder:7b"

    def __init__(self, *, response_text: str | None = None, exc: Exception | None = None):
        self._response_text = response_text
        self._exc = exc

    async def check_status(self):  # pragma: no cover - unused in unit tests
        raise NotImplementedError

    async def generate(self, request: LLMRequest) -> LLMResponse:
        if self._exc is not None:
            raise self._exc
        return LLMResponse(
            text=self._response_text or "",
            model=self.model,
            provider=self.provider_name,
            duration_ms=12,
            finish_status="stop",
        )


class RevisionServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        db_path = Path(self._tmp.name) / "test_revision.db"
        self.engine = create_engine(f"sqlite:///{db_path}", future=True)
        Base.metadata.create_all(self.engine)
        self.SessionLocal = sessionmaker(bind=self.engine, autoflush=False, autocommit=False)
        self.db = self.SessionLocal()

        self.student = Student(display_name="Revision Tester")
        self.db.add(self.student)
        self.db.commit()
        seed_representative_curriculum(self.db)

    def tearDown(self) -> None:
        self.db.close()
        self.engine.dispose()
        self._tmp.cleanup()

    def test_catalog_and_sheet_canonical_filtering_and_empty_sections(self) -> None:
        # Add an unpublished draft and a non-canonical item to cpp-variables-and-types; both must be excluded
        cpp_topic = self.db.execute(
            select(Topic).where(Topic.slug == "cpp-variables-and-types")
        ).scalar_one()

        draft_item = ContentItem(
            slug="draft-revision-cpp",
            content_type="revision_asset",
            topic_id=cpp_topic.id,
            content_role="canonical",
            is_active=True,
        )
        self.db.add(draft_item)
        self.db.flush()
        draft_v1 = ContentVersion(
            content_item_id=draft_item.id,
            version_number=1,
            title="Draft Unapproved Recap",
            body_json=json.dumps({"summary": "Should not appear"}),
            status="draft",
            source_type="curated",
            creator_type="human",
        )
        self.db.add(draft_v1)
        self.db.flush()
        draft_item.current_published_version_id = draft_v1.id

        non_canon = ContentItem(
            slug="personalized-note-cpp",
            content_type="revision_asset",
            topic_id=cpp_topic.id,
            content_role="personalized",
            is_active=True,
        )
        self.db.add(non_canon)
        self.db.flush()
        nc_v1 = ContentVersion(
            content_item_id=non_canon.id,
            version_number=1,
            title="Personalized Non-Canonical",
            body_json=json.dumps({"summary": "Should not appear"}),
            status="published",
            source_type="ai_generated",
            creator_type="ai",
        )
        self.db.add(nc_v1)
        self.db.flush()
        non_canon.current_published_version_id = nc_v1.id
        self.db.commit()

        catalog = list_revision_catalog(self.db, student_id=self.student.id)
        self.assertGreater(catalog.total, 0)

        sheet = get_revision_sheet(
            self.db,
            student_id=self.student.id,
            target_type="topic",
            slug="cpp-variables-and-types",
        )
        recap_slugs = [i.slug for i in sheet.canonical_sections.recap]
        self.assertIn("revision-cpp-variables", recap_slugs)
        self.assertNotIn("draft-revision-cpp", recap_slugs)
        self.assertNotIn("personalized-note-cpp", recap_slugs)
        self.assertEqual(sheet.canonical_sections.empty_sections, [])
        self.assertTrue(any(n.slug == "problem-decomposition" for n in sheet.navigation.prerequisites))
        self.assertTrue(any(n.slug == "concept-variables-and-data-types" for n in sheet.navigation.related_concepts))

        # Sparse topic must explicitly report empty sections without fabricating content
        sparse = get_revision_sheet(
            self.db,
            student_id=self.student.id,
            target_type="topic",
            slug="python-control-flow",
        )
        self.assertEqual(
            sparse.canonical_sections.empty_sections,
            ["recap", "syntax", "examples", "common_mistakes"],
        )

        with self.assertRaises(RevisionTargetNotFoundError):
            get_revision_sheet(self.db, student_id=self.student.id, target_type="topic", slug="nonexistent-topic")

    def test_separated_mastery_and_recurring_mistakes(self) -> None:
        concept = self.db.execute(
            select(Concept).where(Concept.slug == "concept-variables-and-data-types")
        ).scalar_one()

        self.db.add_all(
            [
                ConceptMasteryRecord(
                    student_id=self.student.id,
                    concept_id=concept.id,
                    language_slug=None,
                    mastery_state="proficient",
                    mastery_score=0.82,
                    confidence_score=0.7,
                    evidence_count=4,
                ),
                ConceptMasteryRecord(
                    student_id=self.student.id,
                    concept_id=concept.id,
                    language_slug="python",
                    mastery_state="developing",
                    mastery_score=0.55,
                    confidence_score=0.5,
                    evidence_count=2,
                ),
                RecurringMistakeRecord(
                    student_id=self.student.id,
                    concept_id=concept.id,
                    language_slug="cpp",
                    mistake_key="uninitialized_var",
                    description="Forgot to initialize int before reading.",
                    occurrence_count=3,
                ),
            ]
        )
        self.db.commit()

        sheet = get_revision_sheet(
            self.db,
            student_id=self.student.id,
            target_type="concept",
            slug="concept-variables-and-data-types",
        )
        p = sheet.personalization
        self.assertEqual(p.conceptual_mastery.mastery_state, "proficient")
        self.assertEqual(p.python_mastery.mastery_state, "developing")
        # C++ mastery was never assessed -> must stay insufficient_evidence
        self.assertEqual(p.cpp_mastery.mastery_state, "insufficient_evidence")
        self.assertIsNone(p.cpp_mastery.mastery_score)
        self.assertEqual(len(p.recurring_mistakes_cpp), 1)
        self.assertEqual(len(p.recurring_mistakes_python), 0)
        self.assertEqual(len(p.recurring_mistakes_conceptual), 0)

        # Suggested catalog filter should prioritize this concept due to unresolved mistake
        suggested = list_revision_catalog(
            self.db,
            student_id=self.student.id,
            target_type="concept",
            filter_mode="suggested",
        )
        self.assertEqual(suggested.items[0].slug, "concept-variables-and-data-types")
        self.assertEqual(suggested.items[0].suggested_priority, 300)

    def test_revision_activity_neutral_derivation_safeguard(self) -> None:
        concept = self.db.execute(
            select(Concept).where(Concept.slug == "concept-variables-and-data-types")
        ).scalar_one()

        # 1. Record revision activity
        from datetime import datetime, timezone
        fixed_ts = datetime(2026, 12, 7, 12, 0, 0, tzinfo=timezone.utc)
        resp = record_revision_activity(
            self.db,
            student_id=self.student.id,
            request=RevisionActivityRequest(
                target_type="topic",
                slug="cpp-variables-and-types",
                sections_viewed=["recap", "syntax"],
                used_ai_summary=False,
                duration_seconds=45,
                idempotency_key="rev-safeguard-1",
                occurred_at=fixed_ts,
            ),
        )
        self.assertEqual(resp.status, "created")
        self.assertEqual(resp.outcome_status, "recorded")

        # Idempotent replay
        replay = record_revision_activity(
            self.db,
            student_id=self.student.id,
            request=RevisionActivityRequest(
                target_type="topic",
                slug="cpp-variables-and-types",
                sections_viewed=["recap", "syntax"],
                used_ai_summary=False,
                duration_seconds=45,
                idempotency_key="rev-safeguard-1",
                occurred_at=fixed_ts,
            ),
        )
        self.assertEqual(replay.status, "replayed")
        self.assertEqual(replay.event_id, resp.event_id)

        # Event is persisted and visible in revision history
        sheet = get_revision_sheet(
            self.db,
            student_id=self.student.id,
            target_type="topic",
            slug="cpp-variables-and-types",
        )
        self.assertEqual(sheet.history.revision_count, 1)
        self.assertIsNotNone(sheet.history.last_revised_at)
        self.assertIsNone(sheet.history.last_assessed_at)

        # CRITICAL SAFEGUARD: zero DerivedEvidence and zero mastery inflation
        derived_count = self.db.execute(
            select(func.count(DerivedEvidence.id)).where(DerivedEvidence.source_event_id == resp.event_id)
        ).scalar_one()
        self.assertEqual(derived_count, 0)

        mastery_rows = self.db.execute(
            select(ConceptMasteryRecord).where(ConceptMasteryRecord.student_id == self.student.id)
        ).scalars().all()
        self.assertEqual(len(mastery_rows), 0)

        # 2. Genuine demonstrated_strength derivation still works normally
        record_learning_event(
            self.db,
            LearningEventCreate(
                event_type="assessment.mcq.attempted",
                schema_version=1,
                idempotency_key="mcq-genuine-1",
                source_module="assessments",
                evidence_origin="direct_attempt",
                concept_id=concept.id,
                language_slug="cpp",
                outcome_status="passed",
                details={"is_correct": True, "evaluation_method": "deterministic"},
            ),
        )
        recompute_profile(self.db, self.student.id)

        conceptual_row = self.db.execute(
            select(ConceptMasteryRecord).where(
                ConceptMasteryRecord.student_id == self.student.id,
                ConceptMasteryRecord.concept_id == concept.id,
                ConceptMasteryRecord.language_slug.is_(None),
            )
        ).scalar_one()
        self.assertGreater(conceptual_row.mastery_score, 0.0)
        self.assertEqual(conceptual_row.evidence_count, 1)

        # Recording another revision activity must not alter genuine mastery score or evidence_count
        score_before = conceptual_row.mastery_score
        record_revision_activity(
            self.db,
            student_id=self.student.id,
            request=RevisionActivityRequest(
                target_type="topic",
                slug="cpp-variables-and-types",
                sections_viewed=["recap"],
                idempotency_key="rev-safeguard-2",
            ),
        )
        recompute_profile(self.db, self.student.id)
        conceptual_after = self.db.execute(
            select(ConceptMasteryRecord).where(
                ConceptMasteryRecord.student_id == self.student.id,
                ConceptMasteryRecord.concept_id == concept.id,
                ConceptMasteryRecord.language_slug.is_(None),
            )
        ).scalar_one()
        self.assertEqual(conceptual_after.mastery_score, score_before)
        self.assertEqual(conceptual_after.evidence_count, 1)

    def test_ai_summary_valid_and_all_fallbacks(self) -> None:
        items_before = self.db.execute(select(func.count(ContentItem.id))).scalar_one()

        # 1. Valid AI output with trusted provenance
        valid_payload = json.dumps(
            {
                "summary_text": "C++ variables require explicit static types and initialization before use.",
                "key_points": ["Declare explicit types like int or double.", "Use const for constants."],
                "mistake_reminders": ["Always initialize local primitives before reading."],
            }
        )
        res = asyncio.run(
            generate_revision_ai_summary(
                self.db,
                student_id=self.student.id,
                request=RevisionAISummaryRequest(target_type="topic", slug="cpp-variables-and-types"),
                provider=_StubLLMProvider(response_text=valid_payload),
            )
        )
        self.assertEqual(res.source, "ai")
        self.assertFalse(res.is_canonical)
        self.assertIsNone(res.fallback_reason)
        self.assertIsNotNone(res.provenance)
        assert res.provenance is not None
        self.assertEqual(res.provenance.task_family, "summary_revision")
        self.assertEqual(res.provenance.template_id, "quick_revision_summary")
        self.assertEqual(res.provenance.template_version, 1)
        self.assertEqual(res.provenance.model, "qwen2.5-coder:7b")

        # Must never publish AI summary as canonical curriculum content
        items_after = self.db.execute(select(func.count(ContentItem.id))).scalar_one()
        self.assertEqual(items_after, items_before)

        # 2. Fallback: ai_disabled
        disabled = asyncio.run(
            generate_revision_ai_summary(
                self.db,
                student_id=self.student.id,
                request=RevisionAISummaryRequest(
                    target_type="topic", slug="cpp-variables-and-types", use_ai=False
                ),
            )
        )
        self.assertEqual(disabled.source, "deterministic_fallback")
        self.assertEqual(disabled.fallback_reason, "ai_disabled")
        self.assertIsNone(disabled.provenance)

        # 3. Fallback: ai_busy
        with patch("app.services.revision_service.ai_admission.admit", side_effect=AIAdmissionBusyError("busy")):
            busy = asyncio.run(
                generate_revision_ai_summary(
                    self.db,
                    student_id=self.student.id,
                    request=RevisionAISummaryRequest(target_type="topic", slug="cpp-variables-and-types"),
                    provider=_StubLLMProvider(response_text=valid_payload),
                )
            )
        self.assertEqual(busy.source, "deterministic_fallback")
        self.assertEqual(busy.fallback_reason, "ai_busy")

        # 4. Fallback: ai_timeout
        timeout = asyncio.run(
            generate_revision_ai_summary(
                self.db,
                student_id=self.student.id,
                request=RevisionAISummaryRequest(target_type="topic", slug="cpp-variables-and-types"),
                provider=_StubLLMProvider(exc=LLMTimeoutError("timed out")),
            )
        )
        self.assertEqual(timeout.source, "deterministic_fallback")
        self.assertEqual(timeout.fallback_reason, "ai_timeout")

        # 5. Fallback: ai_unavailable
        unavail = asyncio.run(
            generate_revision_ai_summary(
                self.db,
                student_id=self.student.id,
                request=RevisionAISummaryRequest(target_type="topic", slug="cpp-variables-and-types"),
                provider=_StubLLMProvider(exc=LLMProviderError("connection refused")),
            )
        )
        self.assertEqual(unavail.source, "deterministic_fallback")
        self.assertEqual(unavail.fallback_reason, "ai_unavailable")

        # 6. Fallback: ai_invalid_output
        invalid = asyncio.run(
            generate_revision_ai_summary(
                self.db,
                student_id=self.student.id,
                request=RevisionAISummaryRequest(target_type="topic", slug="cpp-variables-and-types"),
                provider=_StubLLMProvider(response_text="not valid json"),
            )
        )
        self.assertEqual(invalid.source, "deterministic_fallback")
        self.assertEqual(invalid.fallback_reason, "ai_invalid_output")


if __name__ == "__main__":
    unittest.main()
