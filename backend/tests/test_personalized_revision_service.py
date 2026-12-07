import asyncio
from datetime import datetime, timedelta, timezone
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.models.curriculum import Concept, Topic, TopicPrerequisite
from app.models.learning_event import LearningEvent
from app.models.learning_profile import (
    ConceptMasteryRecord,
    DerivedEvidence,
    RecurringMistakeRecord,
)
from app.models.recommendation import Recommendation
from app.models.student import Student, StudentSettings
from app.schemas.personalized_revision import PersonalizedRevisionExplainRequest
from app.services.ai_admission import AIAdmissionBusyError
from app.services.curriculum_seed import seed_representative_curriculum
from app.services.llm_provider import (
    LLMProvider,
    LLMProviderError,
    LLMRequest,
    LLMResponse,
    LLMTimeoutError,
)
from app.services.personalized_revision_service import (
    build_personalized_revision_queue,
    explain_personalized_revision_item,
)
from app.services.revision_service import RevisionTargetNotFoundError


class _StubLLMProvider(LLMProvider):
    provider_name = "ollama"
    model = "qwen2.5-coder:7b"

    def __init__(self, *, response_text: str | None = None, exc: Exception | None = None):
        self._response_text = response_text
        self._exc = exc

    async def check_status(self):  # pragma: no cover
        raise NotImplementedError

    async def generate(self, request: LLMRequest) -> LLMResponse:
        if self._exc is not None:
            raise self._exc
        return LLMResponse(
            text=self._response_text or "",
            model=self.model,
            provider=self.provider_name,
            duration_ms=15,
            finish_status="stop",
        )


class PersonalizedRevisionServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        db_path = Path(self._tmp.name) / "test_personalized_revision.db"
        self.engine = create_engine(f"sqlite:///{db_path}", future=True)
        Base.metadata.create_all(self.engine)
        self.SessionLocal = sessionmaker(bind=self.engine, autoflush=False, autocommit=False)
        self.db = self.SessionLocal()

        self.student = Student(display_name="Personalization Tester")
        self.db.add(self.student)
        self.db.flush()
        self.db.add(StudentSettings(student_id=self.student.id, preferred_language="python"))
        self.db.commit()
        seed_representative_curriculum(self.db)

        self.now = datetime(2026, 12, 7, 12, 0, 0, tzinfo=timezone.utc)
        self.concepts = {
            c.slug: c for c in self.db.execute(select(Concept)).scalars().all()
        }
        self.topics = {
            t.slug: t for t in self.db.execute(select(Topic)).scalars().all()
        }

    def tearDown(self) -> None:
        self.db.close()
        self.engine.dispose()
        self._tmp.cleanup()

    def test_cold_start_and_read_only_guarantee(self) -> None:
        before_events = self.db.execute(select(func.count(LearningEvent.id))).scalar_one()
        before_mastery = self.db.execute(select(func.count(ConceptMasteryRecord.id))).scalar_one()

        queue = build_personalized_revision_queue(
            self.db, student_id=self.student.id, now=self.now
        )
        self.assertTrue(queue.is_cold_start)
        self.assertGreaterEqual(len(queue.items), 1)
        self.assertLessEqual(len(queue.items), 3)
        for item in queue.items:
            self.assertEqual(item.priority_tier, "cold_start")
            self.assertEqual(item.evidence_summary.mastery_state, "insufficient_evidence")
            self.assertIsNone(item.evidence_summary.mastery_score)
            self.assertEqual(item.evidence_summary.evidence_count, 0)
            self.assertIn(item.language_scope, ("python", "conceptual"))

        # Strictly read-only
        self.assertEqual(
            self.db.execute(select(func.count(LearningEvent.id))).scalar_one(), before_events
        )
        self.assertEqual(
            self.db.execute(select(func.count(ConceptMasteryRecord.id))).scalar_one(), before_mastery
        )

    def test_five_tiers_ordering_dedup_and_language_separation(self) -> None:
        c_var = self.concepts["concept-variables-and-data-types"]
        c_ctrl = self.concepts["concept-control-flow"]
        c_decomp = self.concepts["concept-manual-memory-management"]

        # Tier 1 + Tier 2 on same (c_var, python) -> must deduplicate & keep recurring_mistake
        self.db.add(
            RecurringMistakeRecord(
                student_id=self.student.id,
                concept_id=c_var.id,
                language_slug="python",
                mistake_key="type_mismatch",
                description="Type mismatch in Python",
                occurrence_count=3,
                first_seen_at=self.now - timedelta(days=2),
                last_seen_at=self.now - timedelta(hours=3),
            )
        )
        self.db.add(
            ConceptMasteryRecord(
                student_id=self.student.id,
                concept_id=c_var.id,
                language_slug="python",
                mastery_state="novice",
                mastery_score=0.30,
                confidence_score=0.60,
                evidence_count=4,
                updated_at=self.now - timedelta(hours=3),
            )
        )
        # Tier 2 on (c_ctrl, cpp)
        self.db.add(
            ConceptMasteryRecord(
                student_id=self.student.id,
                concept_id=c_ctrl.id,
                language_slug="cpp",
                mastery_state="developing",
                mastery_score=0.50,
                confidence_score=0.60,
                evidence_count=3,
                updated_at=self.now - timedelta(days=1),
            )
        )
        # Tier 3 (low confidence) on (c_decomp, conceptual)
        self.db.add(
            ConceptMasteryRecord(
                student_id=self.student.id,
                concept_id=c_decomp.id,
                language_slug=None,
                mastery_state="insufficient_evidence",
                mastery_score=0.60,
                confidence_score=0.25,
                evidence_count=2,
                updated_at=self.now - timedelta(days=1),
            )
        )
        # Tier 4 (overdue refresh) on (c_var, conceptual) - 20 days old proficient
        self.db.add(
            ConceptMasteryRecord(
                student_id=self.student.id,
                concept_id=c_var.id,
                language_slug=None,
                mastery_state="proficient",
                mastery_score=0.80,
                confidence_score=0.75,
                evidence_count=5,
                updated_at=self.now - timedelta(days=20),
            )
        )
        self.db.commit()

        queue = build_personalized_revision_queue(
            self.db, student_id=self.student.id, limit=10, now=self.now
        )
        self.assertFalse(queue.is_cold_start)
        tiers = [it.priority_tier for it in queue.items]
        self.assertEqual(
            tiers,
            ["recurring_mistake", "weak_mastery", "low_confidence_or_gap", "overdue_refresh"],
        )
        # Deduplication check: python-variables-and-types appears once with merged reason_codes
        py_items = [it for it in queue.items if it.language_scope == "python"]
        self.assertEqual(len(py_items), 1)
        self.assertEqual(py_items[0].focus_mode, "mistake_remediation")
        self.assertIn("recurring_mistake", py_items[0].reason_codes)
        self.assertIn("weak_mastery_novice", py_items[0].reason_codes)

        # Strict language separation: filtering by cpp returns only cpp item, never python
        cpp_queue = build_personalized_revision_queue(
            self.db, student_id=self.student.id, language_slug="cpp", now=self.now
        )
        self.assertEqual(len(cpp_queue.items), 1)
        self.assertEqual(cpp_queue.items[0].language_scope, "cpp")
        self.assertEqual(cpp_queue.items[0].focus_mode, "practical_coding")

    def test_conceptual_vs_practical_gap_detection(self) -> None:
        c_var = self.concepts["concept-variables-and-data-types"]
        # High conceptual mastery, lower Python practical mastery (gap = 0.30 >= 0.25)
        self.db.add(
            ConceptMasteryRecord(
                student_id=self.student.id,
                concept_id=c_var.id,
                language_slug=None,
                mastery_state="mastered",
                mastery_score=0.95,
                confidence_score=0.85,
                evidence_count=6,
                updated_at=self.now - timedelta(days=1),
            )
        )
        self.db.add(
            ConceptMasteryRecord(
                student_id=self.student.id,
                concept_id=c_var.id,
                language_slug="python",
                mastery_state="proficient",
                mastery_score=0.65,
                confidence_score=0.70,
                evidence_count=4,
                updated_at=self.now - timedelta(days=1),
            )
        )
        self.db.commit()

        queue = build_personalized_revision_queue(
            self.db, student_id=self.student.id, now=self.now
        )
        self.assertEqual(len(queue.items), 1)
        self.assertEqual(queue.items[0].language_scope, "python")
        self.assertEqual(queue.items[0].priority_tier, "low_confidence_or_gap")
        self.assertEqual(queue.items[0].focus_mode, "practical_coding")
        self.assertIn("conceptual_practical_gap", queue.items[0].reason_codes)

    def test_cooldown_and_negative_event_override(self) -> None:
        c_var = self.concepts["concept-variables-and-data-types"]
        py_topic = self.topics["python-variables-and-types"]
        self.db.add(
            ConceptMasteryRecord(
                student_id=self.student.id,
                concept_id=c_var.id,
                language_slug="python",
                mastery_state="novice",
                mastery_score=0.35,
                confidence_score=0.60,
                evidence_count=3,
                updated_at=self.now - timedelta(days=2),
            )
        )
        # Neutral revision completed 6 hours ago -> within 24h cooldown
        rev_time = self.now - timedelta(hours=6)
        self.db.add(
            LearningEvent(
                student_id=self.student.id,
                event_type="revision.activity.completed",
                schema_version=1,
                idempotency_key="rev-cooldown-1",
                payload_hash="h1",
                occurred_at=rev_time,
                source_module="quick_revision",
                evidence_origin="direct_attempt",
                topic_id=py_topic.id,
                concept_id=c_var.id,
                language_slug="python",
                outcome_status="recorded",
                details_json="{}",
            )
        )
        self.db.commit()

        q_suppressed = build_personalized_revision_queue(
            self.db, student_id=self.student.id, now=self.now
        )
        self.assertEqual(len(q_suppressed.items), 0)
        self.assertEqual(q_suppressed.suppressed_count, 1)

        q_with_sup = build_personalized_revision_queue(
            self.db, student_id=self.student.id, include_suppressed=True, now=self.now
        )
        self.assertEqual(len(q_with_sup.items), 1)
        self.assertEqual(q_with_sup.items[0].suppressed_reason, "recently_revised")

        # Now add a negative event AFTER rev_time -> must override cooldown
        neg_event = LearningEvent(
            student_id=self.student.id,
            event_type="coding.execution.attempted",
            schema_version=1,
            idempotency_key="neg-after-rev-1",
            payload_hash="h2",
            occurred_at=self.now - timedelta(hours=1),
            source_module="coding_lab",
            evidence_origin="execution_result",
            topic_id=py_topic.id,
            concept_id=c_var.id,
            language_slug="python",
            outcome_status="failed",
            details_json="{}",
        )
        self.db.add(neg_event)
        self.db.flush()
        self.db.add(
            DerivedEvidence(
                source_event_id=neg_event.id,
                student_id=self.student.id,
                concept_id=c_var.id,
                topic_id=py_topic.id,
                language_slug="python",
                skill_dimension="code_execution",
                classification="syntax_gap",
                weight=1.0,
                confidence_status="high",
                rule_version="v1",
                explanation_text="Syntax error after revision",
            )
        )
        self.db.commit()

        q_override = build_personalized_revision_queue(
            self.db, student_id=self.student.id, now=self.now
        )
        self.assertEqual(len(q_override.items), 1)
        self.assertIsNone(q_override.items[0].suppressed_reason)
        self.assertIn("negative_event_override", q_override.items[0].reason_codes)

    def test_progressive_refresh_intervals(self) -> None:
        c_var = self.concepts["concept-variables-and-data-types"]
        py_topic = self.topics["python-variables-and-types"]
        # Proficient mastery updated 35 days ago; revised 15 days ago -> 1 revision since assessed => interval = 14 + 7 = 21d
        # Since last touch was 15d ago (< 21d), should NOT be overdue yet.
        self.db.add(
            ConceptMasteryRecord(
                student_id=self.student.id,
                concept_id=c_var.id,
                language_slug="python",
                mastery_state="proficient",
                mastery_score=0.80,
                confidence_score=0.80,
                evidence_count=5,
                updated_at=self.now - timedelta(days=35),
            )
        )
        self.db.add(
            LearningEvent(
                student_id=self.student.id,
                event_type="revision.activity.completed",
                schema_version=1,
                idempotency_key="rev-prog-1",
                payload_hash="hp1",
                occurred_at=self.now - timedelta(days=15),
                source_module="quick_revision",
                evidence_origin="direct_attempt",
                topic_id=py_topic.id,
                concept_id=c_var.id,
                language_slug="python",
                outcome_status="recorded",
                details_json="{}",
            )
        )
        self.db.commit()

        q_not_due = build_personalized_revision_queue(
            self.db, student_id=self.student.id, language_slug="python", now=self.now
        )
        # Falls back to cold_start/catalog since no overdue item is due yet
        self.assertFalse(any(it.priority_tier == "overdue_refresh" for it in q_not_due.items))

        # 7 days later (22d since last touch >= 21d interval) -> now overdue_refresh
        q_due = build_personalized_revision_queue(
            self.db, student_id=self.student.id, language_slug="python", now=self.now + timedelta(days=7)
        )
        self.assertEqual(len(q_due.items), 1)
        self.assertEqual(q_due.items[0].priority_tier, "overdue_refresh")

    def test_prerequisite_boost_hints_and_cycle_safety(self) -> None:
        c_var = self.concepts["concept-variables-and-data-types"]
        c_ctrl = self.concepts["concept-control-flow"]
        t_cpp_var = self.topics["cpp-variables-and-types"]
        t_cpp_ctrl = self.topics["cpp-control-flow"]

        # Both developing with same score; t_cpp_var is mandatory prereq of t_cpp_ctrl
        self.db.add(
            ConceptMasteryRecord(
                student_id=self.student.id,
                concept_id=c_var.id,
                language_slug="cpp",
                mastery_state="developing",
                mastery_score=0.50,
                confidence_score=0.60,
                evidence_count=3,
                updated_at=self.now - timedelta(days=1),
            )
        )
        self.db.add(
            ConceptMasteryRecord(
                student_id=self.student.id,
                concept_id=c_ctrl.id,
                language_slug="cpp",
                mastery_state="developing",
                mastery_score=0.50,
                confidence_score=0.60,
                evidence_count=3,
                updated_at=self.now - timedelta(days=1),
            )
        )
        # Also inject a synthetic cycle (t_cpp_var -> t_cpp_ctrl) to verify cycle safety
        self.db.add(
            TopicPrerequisite(
                topic_id=t_cpp_var.id,
                prerequisite_topic_id=t_cpp_ctrl.id,
                strength="mandatory",
            )
        )
        self.db.commit()

        queue = build_personalized_revision_queue(
            self.db, student_id=self.student.id, language_slug="cpp", now=self.now
        )
        self.assertEqual(len(queue.items), 2)
        by_slug = {it.slug: it for it in queue.items}
        self.assertIn("prerequisite_first", by_slug["cpp-variables-and-types"].reason_codes)
        self.assertIsNotNone(by_slug["cpp-control-flow"].prerequisite_hint)

    def test_recommendation_dismissed_deferred_and_student_isolation(self) -> None:
        c_var = self.concepts["concept-variables-and-data-types"]
        other_student = Student(display_name="Other Student")
        self.db.add(other_student)
        self.db.flush()

        # Other student has a recurring mistake -> must NOT appear for self.student
        self.db.add(
            RecurringMistakeRecord(
                student_id=other_student.id,
                concept_id=c_var.id,
                language_slug="cpp",
                mistake_key="other_student_bug",
                description="Should never leak",
                occurrence_count=5,
                first_seen_at=self.now - timedelta(days=1),
                last_seen_at=self.now - timedelta(hours=1),
            )
        )

        # self.student has weak python mastery, but dismissed the revision recommendation 2 days ago
        self.db.add(
            ConceptMasteryRecord(
                student_id=self.student.id,
                concept_id=c_var.id,
                language_slug="python",
                mastery_state="novice",
                mastery_score=0.25,
                confidence_score=0.60,
                evidence_count=4,
                updated_at=self.now - timedelta(days=1),
            )
        )
        self.db.add(
            Recommendation(
                student_id=self.student.id,
                category="revision",
                target_type="topic",
                target_slug="python-variables-and-types",
                language_slug="python",
                activity_type="revision",
                recommended_difficulty="beginner",
                priority_score=0.80,
                rule_id="test_rule",
                rule_version="v1",
                reason_summary="Dismissed by student",
                evidence_refs_json="[]",
                status="dismissed",
                created_at=self.now - timedelta(days=3),
                updated_at=self.now - timedelta(days=2),
            )
        )
        self.db.commit()

        q = build_personalized_revision_queue(
            self.db, student_id=self.student.id, include_suppressed=True, now=self.now
        )
        # No C++ leak from other_student
        self.assertFalse(any(it.language_scope == "cpp" for it in q.items))
        self.assertEqual(q.suppressed_count, 1)
        self.assertEqual(q.items[0].suppressed_reason, "dismissed")

    def test_ai_explanation_provenance_and_fallbacks(self) -> None:
        req = PersonalizedRevisionExplainRequest(
            target_type="topic",
            slug="python-variables-and-types",
            language_scope="python",
            use_ai=True,
        )

        # 1. Valid local AI response
        valid_json = json.dumps(
            {
                "explanation_text": "Prioritized to reinforce Python variable typing.",
                "suggested_steps": ["Review syntax reminders", "Try an example in Coding Lab"],
            }
        )
        resp = asyncio.run(
            explain_personalized_revision_item(
                self.db,
                student_id=self.student.id,
                request=req,
                provider=_StubLLMProvider(response_text=valid_json),
                now=self.now,
            )
        )
        self.assertEqual(resp.source, "ai")
        self.assertFalse(resp.is_canonical)
        self.assertIsNotNone(resp.provenance)
        self.assertEqual(resp.provenance.template_id, "personalized_revision_explain")
        self.assertIsNone(resp.fallback_reason)

        # 2. AI disabled
        resp_disabled = asyncio.run(
            explain_personalized_revision_item(
                self.db,
                student_id=self.student.id,
                request=PersonalizedRevisionExplainRequest(
                    target_type="topic",
                    slug="python-variables-and-types",
                    language_scope="python",
                    use_ai=False,
                ),
                now=self.now,
            )
        )
        self.assertEqual(resp_disabled.source, "deterministic_fallback")
        self.assertEqual(resp_disabled.fallback_reason, "ai_disabled")

        # 3. Timeout, unavailable, invalid output, busy
        for exc, expected_reason in [
            (LLMTimeoutError("timeout"), "ai_timeout"),
            (LLMProviderError("offline"), "ai_unavailable"),
        ]:
            r = asyncio.run(
                explain_personalized_revision_item(
                    self.db,
                    student_id=self.student.id,
                    request=req,
                    provider=_StubLLMProvider(exc=exc),
                    now=self.now,
                )
            )
            self.assertEqual(r.source, "deterministic_fallback")
            self.assertEqual(r.fallback_reason, expected_reason)

        r_invalid = asyncio.run(
            explain_personalized_revision_item(
                self.db,
                student_id=self.student.id,
                request=req,
                provider=_StubLLMProvider(response_text="not valid json"),
                now=self.now,
            )
        )
        self.assertEqual(r_invalid.fallback_reason, "ai_invalid_output")

        with patch(
            "app.services.personalized_revision_service.ai_admission.admit",
            side_effect=AIAdmissionBusyError("busy"),
        ):
            r_busy = asyncio.run(
                explain_personalized_revision_item(
                    self.db,
                    student_id=self.student.id,
                    request=req,
                    provider=_StubLLMProvider(response_text=valid_json),
                    now=self.now,
                )
            )
            self.assertEqual(r_busy.fallback_reason, "ai_busy")

        # 4. Missing target raises RevisionTargetNotFoundError
        with self.assertRaises(RevisionTargetNotFoundError):
            asyncio.run(
                explain_personalized_revision_item(
                    self.db,
                    student_id=self.student.id,
                    request=PersonalizedRevisionExplainRequest(
                        target_type="topic",
                        slug="nonexistent-topic-xyz",
                        language_scope="python",
                        use_ai=False,
                    ),
                    now=self.now,
                )
            )


if __name__ == "__main__":
    unittest.main()
