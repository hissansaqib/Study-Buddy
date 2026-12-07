from datetime import datetime, timedelta, timezone
import tempfile
import unittest
from pathlib import Path

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.models.curriculum import Concept, Topic, TopicCompletion
from app.models.learning_event import LearningEvent
from app.models.learning_profile import (
    ConceptMasteryRecord,
    DerivedEvidence,
    LearningProfile,
    ProfileSnapshot,
    RecurringMistakeRecord,
    SkillDimensionProfile,
)
from app.models.student import Student
from app.services.analytics_service import get_learning_analytics_overview
from app.services.curriculum_seed import seed_representative_curriculum


class AnalyticsServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        db_path = Path(self._tmp.name) / "test_analytics.db"
        self.engine = create_engine(f"sqlite:///{db_path}", future=True)
        Base.metadata.create_all(self.engine)
        self.SessionLocal = sessionmaker(bind=self.engine, autoflush=False, autocommit=False)
        self.db = self.SessionLocal()

        self.student = Student(display_name="Analytics Tester")
        self.db.add(self.student)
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

    def test_empty_dataset_and_read_only_guarantee(self) -> None:
        before_events = self.db.execute(select(func.count(LearningEvent.id))).scalar_one()
        before_profiles = self.db.execute(select(func.count(LearningProfile.id))).scalar_one()

        res = get_learning_analytics_overview(
            self.db, student_id=self.student.id, window="30d", now=self.now
        )
        self.assertEqual(res.summary.topics_completed, 0)
        self.assertGreater(res.summary.topics_total, 0)
        self.assertIsNone(res.summary.theoretical_score)
        self.assertIsNone(res.summary.practical_score)
        self.assertIsNone(res.summary.theoretical_practical_gap)
        self.assertEqual(res.activity.total_events, 0)
        self.assertIsNone(res.activity.pass_rate)
        self.assertEqual(res.mastery_distribution.unassessed, res.summary.concepts_total)
        self.assertEqual(res.trends.trend_status, "insufficient_history")
        self.assertEqual(res.trends.evidence_trend, "insufficient_evidence")
        self.assertEqual(len(res.language_breakdown), 3)

        # Strictly read-only
        self.assertEqual(
            self.db.execute(select(func.count(LearningEvent.id))).scalar_one(), before_events
        )
        self.assertEqual(
            self.db.execute(select(func.count(LearningProfile.id))).scalar_one(), before_profiles
        )

    def test_windows_distinct_event_counting_and_neutral_exclusions(self) -> None:
        c_var = self.concepts["concept-variables-and-data-types"]
        py_topic = self.topics["python-variables-and-types"]

        # 1 event at 5d ago with 2 DerivedEvidence rows -> must count as 1 event, not 2
        ev1 = LearningEvent(
            student_id=self.student.id,
            event_type="coding.execution.attempted",
            schema_version=1,
            idempotency_key="an-ev-1",
            payload_hash="ah1",
            occurred_at=self.now - timedelta(days=5),
            source_module="coding_lab",
            evidence_origin="execution_result",
            topic_id=py_topic.id,
            concept_id=c_var.id,
            language_slug="python",
            outcome_status="passed",
            details_json='{"code": "SECRET_RAW_CODE"}',
        )
        self.db.add(ev1)
        self.db.flush()
        for dim in ("code_execution", "code_construction"):
            self.db.add(
                DerivedEvidence(
                    source_event_id=ev1.id,
                    student_id=self.student.id,
                    concept_id=c_var.id,
                    topic_id=py_topic.id,
                    language_slug="python",
                    skill_dimension=dim,
                    classification="demonstrated_strength",
                    weight=1.0,
                    confidence_status="high",
                    rule_version="v1",
                    explanation_text="Passed",
                )
            )

        # 2 more assessed events (within 7d) so pass_rate denominator >= 3
        for idx, outcome in enumerate(("passed", "failed"), start=2):
            self.db.add(
                LearningEvent(
                    student_id=self.student.id,
                    event_type="assessment.mcq.attempted",
                    schema_version=1,
                    idempotency_key=f"an-ev-{idx}",
                    payload_hash=f"ah{idx}",
                    occurred_at=self.now - timedelta(days=2),
                    source_module="assessments",
                    evidence_origin="direct_attempt",
                    topic_id=py_topic.id,
                    concept_id=c_var.id,
                    language_slug="python",
                    outcome_status=outcome,
                    details_json="{}",
                )
            )

        # Neutral revision & hint events -> must NOT count as assessed_attempts
        self.db.add(
            LearningEvent(
                student_id=self.student.id,
                event_type="revision.activity.completed",
                schema_version=1,
                idempotency_key="an-rev-1",
                payload_hash="ahr1",
                occurred_at=self.now - timedelta(days=1),
                source_module="quick_revision",
                evidence_origin="direct_attempt",
                topic_id=py_topic.id,
                concept_id=c_var.id,
                language_slug="python",
                outcome_status="recorded",
                details_json="{}",
            )
        )
        self.db.add(
            LearningEvent(
                student_id=self.student.id,
                event_type="tutor.hint.requested",
                schema_version=1,
                idempotency_key="an-hint-1",
                payload_hash="ahh1",
                occurred_at=self.now - timedelta(days=1),
                source_module="ai_tutor",
                evidence_origin="direct_attempt",
                topic_id=py_topic.id,
                concept_id=c_var.id,
                language_slug="python",
                outcome_status="recorded",
                details_json="{}",
            )
        )

        # Older event at 20 days ago (excluded in 7d, included in 30d) and 60 days ago (included in 90d/all)
        self.db.add(
            LearningEvent(
                student_id=self.student.id,
                event_type="coding.execution.attempted",
                schema_version=1,
                idempotency_key="an-ev-20d",
                payload_hash="ah20",
                occurred_at=self.now - timedelta(days=20),
                source_module="coding_lab",
                evidence_origin="execution_result",
                topic_id=py_topic.id,
                concept_id=c_var.id,
                language_slug="python",
                outcome_status="passed",
                details_json="{}",
            )
        )
        self.db.add(
            LearningEvent(
                student_id=self.student.id,
                event_type="coding.execution.attempted",
                schema_version=1,
                idempotency_key="an-ev-60d",
                payload_hash="ah60",
                occurred_at=self.now - timedelta(days=60),
                source_module="coding_lab",
                evidence_origin="execution_result",
                topic_id=py_topic.id,
                concept_id=c_var.id,
                language_slug="python",
                outcome_status="passed",
                details_json="{}",
            )
        )
        self.db.commit()

        r7 = get_learning_analytics_overview(
            self.db, student_id=self.student.id, window="7d", now=self.now
        )
        self.assertEqual(r7.activity.total_events, 5)
        self.assertEqual(r7.activity.assessed_attempts, 3)
        self.assertEqual(r7.activity.assessed_passed, 2)
        self.assertEqual(r7.activity.assessed_failed, 1)
        self.assertEqual(r7.activity.neutral_revisions, 1)
        self.assertEqual(r7.activity.hints_requested, 1)
        self.assertAlmostEqual(r7.activity.pass_rate or 0.0, 0.6667, places=4)

        r30 = get_learning_analytics_overview(
            self.db, student_id=self.student.id, window="30d", now=self.now
        )
        self.assertEqual(r30.activity.total_events, 6)

        r90 = get_learning_analytics_overview(
            self.db, student_id=self.student.id, window="90d", now=self.now
        )
        self.assertEqual(r90.activity.total_events, 7)

        r_all = get_learning_analytics_overview(
            self.db, student_id=self.student.id, window="all", now=self.now
        )
        self.assertEqual(r_all.activity.total_events, 7)

    def test_language_separation_theory_practice_and_student_isolation(self) -> None:
        c_var = self.concepts["concept-variables-and-data-types"]
        py_topic = self.topics["python-variables-and-types"]

        self.db.add(TopicCompletion(student_id=self.student.id, topic_id=py_topic.id))
        self.db.add(
            LearningProfile(
                student_id=self.student.id,
                overall_progress_pct=25.0,
                theoretical_score=0.85,
                practical_score=0.55,
                confidence_level="medium",
                derivation_status="completed",
            )
        )
        self.db.add(
            SkillDimensionProfile(
                student_id=self.student.id,
                skill_dimension="conceptual_understanding",
                language_slug=None,
                score=0.85,
                confidence_score=0.80,
                evidence_count=5,
            )
        )
        self.db.add(
            SkillDimensionProfile(
                student_id=self.student.id,
                skill_dimension="code_execution",
                language_slug="python",
                score=0.55,
                confidence_score=0.60,
                evidence_count=4,
            )
        )
        self.db.add(
            ConceptMasteryRecord(
                student_id=self.student.id,
                concept_id=c_var.id,
                language_slug="python",
                mastery_state="developing",
                mastery_score=0.55,
                confidence_score=0.60,
                evidence_count=4,
            )
        )
        self.db.add(
            RecurringMistakeRecord(
                student_id=self.student.id,
                concept_id=c_var.id,
                language_slug="python",
                mistake_key="py_shadowing",
                description="Variable shadowing in Python",
                occurrence_count=3,
                first_seen_at=self.now - timedelta(days=3),
                last_seen_at=self.now - timedelta(days=1),
            )
        )

        # Other student's C++ mistake -> must NOT leak
        other = Student(display_name="Other Analytics Student")
        self.db.add(other)
        self.db.flush()
        self.db.add(
            RecurringMistakeRecord(
                student_id=other.id,
                concept_id=c_var.id,
                language_slug="cpp",
                mistake_key="other_cpp_leak",
                description="Should not leak",
                occurrence_count=9,
                first_seen_at=self.now - timedelta(days=2),
                last_seen_at=self.now - timedelta(days=1),
            )
        )
        self.db.commit()

        res = get_learning_analytics_overview(
            self.db, student_id=self.student.id, window="30d", now=self.now
        )
        self.assertEqual(res.summary.topics_completed, 1)
        self.assertEqual(res.summary.theoretical_score, 0.85)
        self.assertEqual(res.summary.practical_score, 0.55)
        self.assertAlmostEqual(res.summary.theoretical_practical_gap or 0.0, 0.30, places=4)

        by_scope = {b.language_scope: b for b in res.language_breakdown}
        self.assertEqual(by_scope["python"].assessed_concepts_count, 1)
        self.assertEqual(by_scope["python"].developing_or_novice_count, 1)
        self.assertEqual(by_scope["python"].unresolved_mistakes_count, 1)
        # C++ has zero evidence and zero leaked mistakes
        self.assertEqual(by_scope["cpp"].assessed_concepts_count, 0)
        self.assertEqual(by_scope["cpp"].unresolved_mistakes_count, 0)

        self.assertEqual(len(res.strengths), 1)
        self.assertEqual(res.strengths[0].slug_or_key, "conceptual_understanding")
        self.assertEqual(res.mistakes.unresolved_count, 1)

        # Filtering by cpp returns only cpp breakdown
        res_cpp = get_learning_analytics_overview(
            self.db, student_id=self.student.id, window="30d", language_slug="cpp", now=self.now
        )
        self.assertEqual(len(res_cpp.language_breakdown), 1)
        self.assertEqual(res_cpp.language_breakdown[0].language_scope, "cpp")
        self.assertEqual(res_cpp.mistakes.unresolved_count, 0)

    def test_snapshot_trends_and_contradictory_evidence(self) -> None:
        c_var = self.concepts["concept-variables-and-data-types"]
        py_topic = self.topics["python-variables-and-types"]

        # 1 snapshot -> insufficient_history
        self.db.add(
            ProfileSnapshot(
                student_id=self.student.id,
                snapshot_date=self.now - timedelta(days=10),
                milestone_reason="milestone_progress_update",
                overall_progress_pct=15.0,
                mastered_concepts_count=0,
                theoretical_score=0.50,
                practical_score=0.40,
            )
        )
        self.db.commit()
        r1 = get_learning_analytics_overview(
            self.db, student_id=self.student.id, window="30d", now=self.now
        )
        self.assertEqual(r1.trends.trend_status, "insufficient_history")
        self.assertIsNone(r1.trends.delta_overall_pct)

        # 2nd snapshot -> available with exact deltas
        self.db.add(
            ProfileSnapshot(
                student_id=self.student.id,
                snapshot_date=self.now - timedelta(days=1),
                milestone_reason="milestone_progress_update",
                overall_progress_pct=35.0,
                mastered_concepts_count=1,
                theoretical_score=0.75,
                practical_score=0.65,
            )
        )
        # Contradictory evidence (both positive & negative in current window for same concept/scope)
        for idx, (outcome, cls) in enumerate(
            (("passed", "demonstrated_strength"), ("failed", "syntax_gap")), start=1
        ):
            ev = LearningEvent(
                student_id=self.student.id,
                event_type="coding.execution.attempted",
                schema_version=1,
                idempotency_key=f"contra-{idx}",
                payload_hash=f"hc{idx}",
                occurred_at=self.now - timedelta(hours=idx),
                source_module="coding_lab",
                evidence_origin="execution_result",
                topic_id=py_topic.id,
                concept_id=c_var.id,
                language_slug="python",
                outcome_status=outcome,
                details_json="{}",
            )
            self.db.add(ev)
            self.db.flush()
            self.db.add(
                DerivedEvidence(
                    source_event_id=ev.id,
                    student_id=self.student.id,
                    concept_id=c_var.id,
                    topic_id=py_topic.id,
                    language_slug="python",
                    skill_dimension="code_execution",
                    classification=cls,
                    weight=1.0,
                    confidence_status="high",
                    rule_version="v1",
                    explanation_text="Contradictory",
                )
            )
        self.db.commit()

        r2 = get_learning_analytics_overview(
            self.db, student_id=self.student.id, window="30d", now=self.now
        )
        self.assertEqual(r2.trends.trend_status, "available")
        self.assertEqual(r2.trends.snapshot_count, 2)
        self.assertAlmostEqual(r2.trends.delta_overall_pct or 0.0, 20.0, places=2)
        self.assertEqual(r2.trends.delta_mastered_count, 1)
        self.assertAlmostEqual(r2.trends.delta_theoretical or 0.0, 0.25, places=4)
        self.assertAlmostEqual(r2.trends.delta_practical or 0.0, 0.25, places=4)
        self.assertEqual(r2.trends.contradiction_count, 1)


if __name__ == "__main__":
    unittest.main()
