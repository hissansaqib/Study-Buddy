from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker

from app.models.curriculum import (
    Concept,
    ProgrammingLanguage,
    Subject,
    Topic,
    TopicCompletion,
    TopicPrerequisite,
)
from app.models.learning_profile import (
    ConceptMasteryRecord,
    LearningProfile,
    RecurringMistakeRecord,
)
from app.models.recommendation import Recommendation
from app.models.student import Student, StudentSettings
from app.services.recommendation_service import refresh_recommendations


def _alembic_cfg(db_url: str) -> Config:
    backend_dir = Path(__file__).resolve().parents[1]
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


class RecommendationServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "test_rec_service.db"
        self.db_url = f"sqlite:///{self.db_path}"
        command.upgrade(_alembic_cfg(self.db_url), "head")
        self.engine = create_engine(self.db_url, connect_args={"check_same_thread": False})

        @event.listens_for(self.engine, "connect")
        def _fk_on(dbapi_conn, _conn_record):
            dbapi_conn.execute("PRAGMA foreign_keys=ON")

        self.SessionLocal = sessionmaker(bind=self.engine, autoflush=False, autocommit=False)
        self._seed_curriculum()

    def tearDown(self) -> None:
        self.engine.dispose()
        self._tmp.cleanup()

    def _seed_curriculum(self) -> None:
        with self.SessionLocal() as db:
            subj = Subject(slug="programming", title="Programming", sort_order=1)
            py = ProgrammingLanguage(slug="python", name="Python", sort_order=1)
            cpp = ProgrammingLanguage(slug="cpp", name="C++", sort_order=2)
            db.add_all([subj, py, cpp])
            db.flush()

            t1 = Topic(subject_id=subj.id, language_id=py.id, slug="py-basics", title="Python Basics", difficulty_level="beginner", sort_order=1)
            t2 = Topic(subject_id=subj.id, language_id=py.id, slug="py-loops", title="Python Loops", difficulty_level="beginner", sort_order=2)
            t3 = Topic(subject_id=subj.id, language_id=cpp.id, slug="cpp-basics", title="C++ Basics", difficulty_level="beginner", sort_order=1)
            db.add_all([t1, t2, t3])
            db.flush()

            db.add(TopicPrerequisite(topic_id=t2.id, prerequisite_topic_id=t1.id, strength="mandatory"))
            db.add_all([
                Concept(slug="variables", title="Variables"),
                Concept(slug="loops", title="Loops"),
            ])
            db.commit()
            self.py_basics_id = t1.id
            self.py_loops_id = t2.id
            self.cpp_basics_id = t3.id

    def _create_student(self, db, name="Alice", lang="python", diff="beginner") -> Student:
        s = Student(display_name=name)
        db.add(s)
        db.flush()
        db.add(StudentSettings(student_id=s.id, preferred_language=lang, preferred_difficulty=diff))
        db.commit()
        return s

    def test_cold_start_and_prerequisite_gating(self) -> None:
        with self.SessionLocal() as db:
            s = self._create_student(db, lang="python", diff="beginner")
            recs = refresh_recommendations(db, s.id)
            self.assertEqual(len(recs), 1)
            self.assertEqual(recs[0].category, "cold_start")
            self.assertEqual(recs[0].target_slug, "py-basics")
            self.assertEqual(recs[0].rule_id, "cold_start_v1")

    def test_remediation_balance_and_cpp_python_separation(self) -> None:
        with self.SessionLocal() as db:
            s = self._create_student(db, lang="python", diff="beginner")
            c_vars = db.execute(select(Concept).where(Concept.slug == "variables")).scalar_one()
            c_loops = db.execute(select(Concept).where(Concept.slug == "loops")).scalar_one()

            db.add(LearningProfile(student_id=s.id, theoretical_score=0.85, practical_score=0.35, confidence_level="medium"))
            db.add(RecurringMistakeRecord(student_id=s.id, concept_id=c_vars.id, language_slug="python", mistake_key="off_by_one", description="Off by one", occurrence_count=3))
            db.add(RecurringMistakeRecord(student_id=s.id, concept_id=c_loops.id, language_slug="cpp", mistake_key="segfault", description="Segfault", occurrence_count=5))
            db.add(ConceptMasteryRecord(student_id=s.id, concept_id=c_vars.id, language_slug="python", mastery_state="novice", mastery_score=0.30, confidence_score=0.70, evidence_count=3))
            db.commit()

            recs = refresh_recommendations(db, s.id)
            slugs = [r.target_slug for r in recs]
            self.assertNotIn("loops", slugs)  # cpp mistake must not leak into python recommendations
            self.assertEqual(recs[0].category, "remediation")
            self.assertEqual(recs[0].activity_type, "debugging")
            self.assertTrue(any(r.category == "balance" and r.activity_type == "coding_lab" for r in recs))

    def test_difficulty_step_up_bounded_to_one_level(self) -> None:
        with self.SessionLocal() as db:
            s = self._create_student(db, lang="python", diff="beginner")
            c_vars = db.execute(select(Concept).where(Concept.slug == "variables")).scalar_one()
            db.add(LearningProfile(student_id=s.id, theoretical_score=0.90, practical_score=0.90, confidence_level="high"))
            db.add(ConceptMasteryRecord(student_id=s.id, concept_id=c_vars.id, language_slug="python", mastery_state="mastered", mastery_score=0.95, confidence_score=0.90, evidence_count=5))
            db.commit()

            recs = refresh_recommendations(db, s.id)
            prog = [r for r in recs if r.category == "progression"]
            self.assertTrue(prog)
            self.assertEqual(prog[0].recommended_difficulty, "intermediate")

    def test_dismissal_cooldown_deferral_non_reset_and_history_preservation(self) -> None:
        now = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)
        with self.SessionLocal() as db:
            s = self._create_student(db, lang="python", diff="beginner")
            recs = refresh_recommendations(db, s.id, now=now)
            rec = recs[0]
            rec.status = "deferred"
            rec.deferred_until = now + timedelta(hours=24)
            rec.updated_at = now
            db.commit()

            # Refresh 2 hours later: deferred item suppressed, deferred_until unchanged
            recs2 = refresh_recommendations(db, s.id, now=now + timedelta(hours=2))
            self.assertEqual(len(recs2), 0)
            db.refresh(rec)
            self.assertEqual(rec.status, "deferred")

            # Refresh 25 hours later: deferred item expired and re-eligible
            recs3 = refresh_recommendations(db, s.id, now=now + timedelta(hours=25))
            self.assertEqual(len(recs3), 1)
            db.refresh(rec)
            self.assertEqual(rec.status, "expired")

            # Dismiss new rec: suppressed for 7 days
            recs3[0].status = "dismissed"
            recs3[0].updated_at = now + timedelta(hours=25)
            db.commit()
            recs4 = refresh_recommendations(db, s.id, now=now + timedelta(days=3))
            self.assertEqual(len(recs4), 0)

    def test_rollback_and_student_isolation(self) -> None:
        with self.SessionLocal() as db:
            s1 = self._create_student(db, name="S1", lang="python")
            s2 = self._create_student(db, name="S2", lang="cpp")
            r1 = refresh_recommendations(db, s1.id)
            r2 = refresh_recommendations(db, s2.id)
            self.assertEqual(r1[0].language_slug, "python")
            self.assertEqual(r2[0].language_slug, "cpp")

            with patch("app.services.recommendation_service.json.dumps", side_effect=RuntimeError("boom")):
                with self.assertRaises(RuntimeError):
                    refresh_recommendations(db, s1.id)
            # Previous active recommendation for s1 remains intact after rollback
            active_s1 = db.execute(
                select(Recommendation).where(Recommendation.student_id == s1.id, Recommendation.status == "active")
            ).scalars().all()
            self.assertEqual(len(active_s1), 1)
