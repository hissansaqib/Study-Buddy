from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker

from app.models.curriculum import Concept
from app.models.learning_event import LearningEvent
from app.models.learning_profile import (
    ConceptMasteryRecord,
    DerivedEvidence,
    LearningProfile,
    RecurringMistakeRecord,
    SkillDimensionProfile,
)
from app.models.student import Student
from app.schemas.learning_event import LearningEventCreate
from app.services.learning_event_service import record_learning_event
from app.services.learning_profile_derivation import derive_for_event, recompute_profile


def _alembic_cfg(db_url: str) -> Config:
    backend_dir = Path(__file__).resolve().parents[1]
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


class LearningProfileDerivationTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "test_deriv.db"
        self.db_url = f"sqlite:///{self.db_path}"
        command.upgrade(_alembic_cfg(self.db_url), "head")
        self.engine = create_engine(self.db_url, connect_args={"check_same_thread": False})

        @event.listens_for(self.engine, "connect")
        def _fk_on(dbapi_conn, _conn_record):
            dbapi_conn.execute("PRAGMA foreign_keys=ON")

        self.SessionLocal = sessionmaker(bind=self.engine, autoflush=False, autocommit=False)
        with self.SessionLocal() as db:
            self.student = Student(display_name="Learner")
            self.concept = Concept(slug="loops", title="Loops", description="Looping constructs")
            db.add_all([self.student, self.concept])
            db.commit()
            self.student_id = self.student.id
            self.concept_id = self.concept.id

    def tearDown(self) -> None:
        self.engine.dispose()
        self._tmp.cleanup()

    def _post_event(
        self,
        db,
        *,
        key: str,
        event_type: str = "assessment.mcq.attempted",
        origin: str = "direct_attempt",
        lang: str | None = "python",
        outcome: str = "passed",
        details: dict | None = None,
        occurred_at: datetime | None = None,
    ):
        payload = LearningEventCreate(
            event_type=event_type,
            idempotency_key=key,
            occurred_at=occurred_at or datetime.now(timezone.utc),
            source_module="test",
            evidence_origin=origin,  # type: ignore[arg-type]
            concept_id=self.concept_id,
            language_slug=lang,
            outcome_status=outcome,
            details=details or {"evaluation_method": "deterministic"},
        )
        return record_learning_event(db, payload)

    def test_weights_idempotency_and_traceability(self) -> None:
        with self.SessionLocal() as db:
            ts = datetime.now(timezone.utc)
            # 1.0 deterministic, 0.7 ai, 0.5 approved_chat_signal, 0.0 pending
            _, ev1 = self._post_event(db, key="k1", outcome="passed", details={"evaluation_method": "deterministic"}, occurred_at=ts)
            _, ev2 = self._post_event(
                db, key="k2", event_type="assessment.conceptual.attempted", outcome="passed", details={"evaluation_method": "ai"}
            )
            _, ev3 = self._post_event(
                db,
                key="k3",
                event_type="tutor.temporary_chat.signal_approved",
                origin="approved_chat_signal",
                outcome="passed",
                details={"signal_category": "concept", "approval_status": "approved"},
            )
            _, ev4 = self._post_event(db, key="k4", outcome="pending")

            # Replay k1 should not double-count
            status_rep, _ = self._post_event(db, key="k1", outcome="passed", details={"evaluation_method": "deterministic"}, occurred_at=ts)
            self.assertEqual(status_rep, "replayed")

            evs = db.execute(select(DerivedEvidence)).scalars().all()
            # k4 (pending) produces 0; k1->2 dims, k2->2 dims, k3->1 dim = 5 rows
            self.assertEqual(len(evs), 5)
            weights_by_src = {e.source_event_id: e.weight for e in evs if e.skill_dimension == "conceptual_understanding"}
            self.assertEqual(weights_by_src[ev1.id], 1.0)
            self.assertEqual(weights_by_src[ev2.id], 0.7)
            self.assertEqual(weights_by_src[ev3.id], 0.5)
            self.assertNotIn(ev4.id, weights_by_src)

            # Traceability on ConceptMasteryRecord
            mastery = db.execute(
                select(ConceptMasteryRecord).where(
                    ConceptMasteryRecord.concept_id == self.concept_id,
                    ConceptMasteryRecord.language_slug.is_(None),
                )
            ).scalar_one()
            supporting = json.loads(mastery.supporting_event_ids_json)
            self.assertEqual(set(supporting), {ev1.id, ev2.id, ev3.id})

    def test_language_separation_and_theoretical_practical_split(self) -> None:
        with self.SessionLocal() as db:
            self._post_event(
                db, key="py_exec", event_type="coding.execution.attempted", origin="execution_result", lang="python", outcome="passed"
            )
            self._post_event(
                db, key="cpp_exec", event_type="coding.execution.attempted", origin="execution_result", lang="cpp", outcome="failed",
                details={"error_category": "syntax"}
            )
            py_dim = db.execute(
                select(SkillDimensionProfile).where(
                    SkillDimensionProfile.skill_dimension == "code_execution",
                    SkillDimensionProfile.language_slug == "python",
                )
            ).scalar_one()
            cpp_dim = db.execute(
                select(SkillDimensionProfile).where(
                    SkillDimensionProfile.skill_dimension == "code_execution",
                    SkillDimensionProfile.language_slug == "cpp",
                )
            ).scalar_one()
            self.assertEqual(py_dim.score, 1.0)
            self.assertEqual(cpp_dim.score, 0.0)

            profile = db.execute(select(LearningProfile)).scalar_one()
            self.assertGreater(profile.practical_score, 0.0)
            conceptual = db.execute(
                select(SkillDimensionProfile).where(SkillDimensionProfile.skill_dimension == "conceptual_understanding")
            ).scalar_one_or_none()
            self.assertIsNone(conceptual)

            mistakes = db.execute(select(RecurringMistakeRecord)).scalars().all()
            self.assertEqual(len(mistakes), 1)
            self.assertEqual(mistakes[0].mistake_key, "syntax")

    def test_contradictory_stale_and_hint_revealed(self) -> None:
        with self.SessionLocal() as db:
            old_dt = datetime.now(timezone.utc) - timedelta(days=100)
            self._post_event(db, key="old1", outcome="passed", occurred_at=old_dt)
            self._post_event(db, key="new1", outcome="passed")
            self._post_event(db, key="new2", outcome="failed")
            self._post_event(
                db, key="hint1", event_type="tutor.hint.requested", outcome="completed", details={"solution_revealed": True}
            )
            ind = db.execute(
                select(SkillDimensionProfile).where(SkillDimensionProfile.skill_dimension == "independent_performance")
            ).scalar_one()
            self.assertLessEqual(ind.score, 0.5)

            mastery = db.execute(
                select(ConceptMasteryRecord).where(
                    ConceptMasteryRecord.concept_id == self.concept_id,
                    ConceptMasteryRecord.language_slug.is_(None),
                )
            ).scalar_one()
            self.assertNotEqual(mastery.mastery_state, "mastered")

    def test_failed_derivation_does_not_rollback_event_and_retry_recovers(self) -> None:
        with self.SessionLocal() as db:
            with patch("app.services.learning_profile_derivation._aggregate_records", side_effect=RuntimeError("boom")):
                status, ev = self._post_event(db, key="fail1", outcome="passed")
                self.assertEqual(status, "created")

            # Source event persisted
            persisted = db.execute(select(LearningEvent).where(LearningEvent.id == ev.id)).scalar_one_or_none()
            self.assertIsNotNone(persisted)
            profile = db.execute(select(LearningProfile)).scalar_one()
            self.assertEqual(profile.derivation_status, "failed")
            self.assertIn("boom", profile.derivation_error or "")

            # Retry via recompute_profile recovers cleanly
            recomputed = recompute_profile(db, self.student_id)
            self.assertEqual(recomputed.derivation_status, "completed")
            self.assertIsNone(recomputed.derivation_error)
