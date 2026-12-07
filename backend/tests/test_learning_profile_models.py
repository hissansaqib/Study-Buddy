from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, event, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from app.models.curriculum import Concept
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


def _alembic_cfg(db_url: str) -> Config:
    backend_dir = Path(__file__).resolve().parents[1]
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


class LearningProfileModelsAndMigrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "test_profile.db"
        self.db_url = f"sqlite:///{self.db_path}"
        self.cfg = _alembic_cfg(self.db_url)
        command.upgrade(self.cfg, "head")
        self.engine = create_engine(self.db_url, connect_args={"check_same_thread": False})
        @event.listens_for(self.engine, "connect")
        def _fk_on(dbapi_conn, _conn_record):
            dbapi_conn.execute("PRAGMA foreign_keys=ON")
        self.SessionLocal = sessionmaker(bind=self.engine, autoflush=False, autocommit=False)

    def tearDown(self) -> None:
        self.engine.dispose()
        self._tmp.cleanup()

    def test_migration_upgrade_downgrade_reupgrade(self) -> None:
        inspector = inspect(self.engine)
        expected_tables = {
            "derived_evidence",
            "learning_profiles",
            "concept_mastery_records",
            "skill_dimension_profiles",
            "recurring_mistake_records",
            "profile_snapshots",
        }
        self.assertTrue(expected_tables.issubset(set(inspector.get_table_names())))

        command.downgrade(self.cfg, "0005_ai_tutor_chats")
        eng_down = create_engine(self.db_url)
        inspector_down = inspect(eng_down)
        for tbl in expected_tables:
            self.assertNotIn(tbl, inspector_down.get_table_names())
        eng_down.dispose()

        command.upgrade(self.cfg, "head")
        eng_reup = create_engine(self.db_url)
        inspector_reup = inspect(eng_reup)
        self.assertTrue(expected_tables.issubset(set(inspector_reup.get_table_names())))
        eng_reup.dispose()

    def test_models_relationships_uniqueness_and_restrict_fk(self) -> None:
        with self.SessionLocal() as db:
            student = Student(display_name="Test Student")
            concept = Concept(slug="variables", title="Variables", description="Var concept")
            db.add_all([student, concept])
            db.flush()

            event = LearningEvent(
                student_id=student.id,
                event_type="assessment.mcq.attempted",
                schema_version=1,
                idempotency_key="k1",
                payload_hash="h1",
                occurred_at=datetime.now(timezone.utc),
                source_module="assessment",
                evidence_origin="direct_attempt",
                concept_id=concept.id,
                details_json="{}",
            )
            db.add(event)
            db.flush()

            ev = DerivedEvidence(
                source_event_id=event.id,
                student_id=student.id,
                concept_id=concept.id,
                language_slug="python",
                skill_dimension="conceptual_understanding",
                classification="demonstrated_strength",
                weight=1.0,
                confidence_status="high",
                rule_version="v1",
                explanation_text="Correct MCQ on variables.",
            )
            profile = LearningProfile(student_id=student.id)
            mastery = ConceptMasteryRecord(
                student_id=student.id,
                concept_id=concept.id,
                language_slug="python",
                mastery_state="developing",
                mastery_score=0.6,
                confidence_score=0.5,
                evidence_count=1,
            )
            skill = SkillDimensionProfile(
                student_id=student.id,
                skill_dimension="conceptual_understanding",
                language_slug="python",
                score=0.6,
                confidence_score=0.5,
                evidence_count=1,
            )
            mistake = RecurringMistakeRecord(
                student_id=student.id,
                concept_id=concept.id,
                language_slug="python",
                mistake_key="type_mismatch",
                description="Assigned str to int",
            )
            snap1 = ProfileSnapshot(
                student_id=student.id,
                milestone_reason="first_assessment",
                overall_progress_pct=10.0,
                mastered_concepts_count=0,
                theoretical_score=0.6,
                practical_score=0.0,
            )
            snap2 = ProfileSnapshot(
                student_id=student.id,
                milestone_reason="second_assessment",
                overall_progress_pct=20.0,
                mastered_concepts_count=1,
                theoretical_score=0.8,
                practical_score=0.5,
            )
            db.add_all([ev, profile, mastery, skill, mistake, snap1, snap2])
            db.commit()

            # Verify relationships
            self.assertEqual(ev.source_event.id, event.id)
            self.assertEqual(profile.student.id, student.id)
            self.assertEqual(mastery.concept.slug, "variables")

            # Verify uniqueness on DerivedEvidence
            dup_ev = DerivedEvidence(
                source_event_id=event.id,
                student_id=student.id,
                skill_dimension="conceptual_understanding",
                classification="demonstrated_strength",
                weight=1.0,
                confidence_status="high",
                rule_version="v1",
                explanation_text="Duplicate",
            )
            db.add(dup_ev)
            with self.assertRaises(IntegrityError):
                db.commit()
            db.rollback()

            # Verify FK RESTRICT prevents deleting immutable source LearningEvent
            db.delete(event)
            with self.assertRaises(IntegrityError):
                db.commit()
            db.rollback()
