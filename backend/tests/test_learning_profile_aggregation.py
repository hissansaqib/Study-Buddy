from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker

from app.models.curriculum import Concept, ProgrammingLanguage, Subject, Topic, TopicCompletion
from app.models.learning_profile import (
    ConceptMasteryRecord,
    LearningProfile,
    ProfileSnapshot,
    RecurringMistakeRecord,
    SkillDimensionProfile,
)
from app.models.student import Student
from app.schemas.learning_event import LearningEventCreate
from app.services.learning_event_service import record_learning_event
from app.services.learning_profile_derivation import recompute_profile


def _alembic_cfg(db_url: str) -> Config:
    backend_dir = Path(__file__).resolve().parents[1]
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


class LearningProfileAggregationTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "test_agg.db"
        self.db_url = f"sqlite:///{self.db_path}"
        command.upgrade(_alembic_cfg(self.db_url), "head")
        self.engine = create_engine(self.db_url, connect_args={"check_same_thread": False})

        @event.listens_for(self.engine, "connect")
        def _fk_on(dbapi_conn, _conn_record):
            dbapi_conn.execute("PRAGMA foreign_keys=ON")

        self.SessionLocal = sessionmaker(bind=self.engine, autoflush=False, autocommit=False)
        with self.SessionLocal() as db:
            self.student = Student(display_name="Agg Learner")
            subj = Subject(slug="cs", title="Computer Science", description="CS")
            lang = ProgrammingLanguage(slug="python", name="Python")
            db.add_all([self.student, subj, lang])
            db.flush()
            self.topic = Topic(
                subject_id=subj.id,
                language_id=lang.id,
                slug="py-loops",
                title="Python Loops",
                description="Loops",
                difficulty_level="beginner",
                sort_order=1,
            )
            self.concept = Concept(slug="loops", title="Loops", description="Looping")
            db.add_all([self.topic, self.concept])
            db.commit()
            self.student_id = self.student.id
            self.topic_id = self.topic.id
            self.concept_id = self.concept.id

    def tearDown(self) -> None:
        self.engine.dispose()
        self._tmp.cleanup()

    def _add_event(self, db, key: str, event_type: str = "assessment.mcq.attempted", outcome: str = "passed", lang: str = "python"):
        return record_learning_event(
            db,
            LearningEventCreate(
                event_type=event_type,
                idempotency_key=key,
                occurred_at=datetime.now(timezone.utc),
                source_module="test",
                evidence_origin="direct_attempt",
                concept_id=self.concept_id,
                language_slug=lang,
                outcome_status=outcome,
                details={"evaluation_method": "deterministic"},
            ),
        )

    def test_empty_and_insufficient_evidence(self) -> None:
        with self.SessionLocal() as db:
            p = recompute_profile(db, self.student_id)
            self.assertEqual(p.overall_progress_pct, 0.0)
            self.assertEqual(p.confidence_level, "low")
            self.assertEqual(p.derivation_status, "completed")

            # 1 event -> insufficient_evidence
            self._add_event(db, "k1")
            m = db.execute(
                select(ConceptMasteryRecord).where(ConceptMasteryRecord.language_slug.is_(None))
            ).scalar_one()
            self.assertEqual(m.mastery_state, "insufficient_evidence")

    def test_recalculation_idempotency_and_snapshot_preservation(self) -> None:
        with self.SessionLocal() as db:
            for i in range(4):
                self._add_event(db, f"k{i}")
            snaps_before = db.execute(select(ProfileSnapshot)).scalars().all()
            self.assertGreaterEqual(len(snaps_before), 1)
            first_snap_id = snaps_before[0].id

            # Recompute twice: should not create duplicate snapshots or alter historical snapshot
            recompute_profile(db, self.student_id)
            recompute_profile(db, self.student_id)
            snaps_after = db.execute(select(ProfileSnapshot)).scalars().all()
            self.assertEqual(len(snaps_after), len(snaps_before))
            self.assertEqual(snaps_after[0].id, first_snap_id)

    def test_topic_completion_updates_overall_progress(self) -> None:
        with self.SessionLocal() as db:
            db.add(TopicCompletion(student_id=self.student_id, topic_id=self.topic_id))
            db.commit()
            p = recompute_profile(db, self.student_id)
            self.assertGreater(p.overall_progress_pct, 0.0)
