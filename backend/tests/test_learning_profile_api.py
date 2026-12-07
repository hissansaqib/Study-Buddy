from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest

from alembic import command
from alembic.config import Config
from fastapi import HTTPException
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.api.learning_profile import (
    get_profile,
    get_profile_concept_detail,
    get_profile_concepts,
    get_profile_history,
    get_profile_mistakes,
    post_profile_recompute,
)
from app.models.curriculum import Concept
from app.models.student import Student
from app.schemas.learning_event import LearningEventCreate
from app.services.learning_event_service import record_learning_event


def _alembic_cfg(db_url: str) -> Config:
    backend_dir = Path(__file__).resolve().parents[1]
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


class LearningProfileApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "test_profile_api.db"
        self.db_url = f"sqlite:///{self.db_path}"
        command.upgrade(_alembic_cfg(self.db_url), "head")
        self.engine = create_engine(self.db_url, connect_args={"check_same_thread": False})

        @event.listens_for(self.engine, "connect")
        def _fk_on(dbapi_conn, _conn_record):
            dbapi_conn.execute("PRAGMA foreign_keys=ON")

        self.SessionLocal = sessionmaker(bind=self.engine, autoflush=False, autocommit=False)

    def tearDown(self) -> None:
        self.engine.dispose()
        self._tmp.cleanup()

    def test_missing_student_returns_404_structured_error(self) -> None:
        with self.SessionLocal() as db:
            with self.assertRaises(HTTPException) as ctx:
                get_profile(db=db)
            self.assertEqual(ctx.exception.status_code, 404)
            self.assertEqual(ctx.exception.detail["code"], "STUDENT_NOT_FOUND")

    def test_all_endpoints_traceability_isolation_and_recompute(self) -> None:
        with self.SessionLocal() as db:
            s1 = Student(display_name="Active", is_active=True)
            s2 = Student(display_name="Other", is_active=False)
            c1 = Concept(slug="loops", title="Loops", description="Looping")
            db.add_all([s1, s2, c1])
            db.commit()
            s1_id, c1_id = s1.id, c1.id

            for i in range(3):
                record_learning_event(
                    db,
                    LearningEventCreate(
                        event_type="assessment.mcq.attempted",
                        idempotency_key=f"k{i}",
                        occurred_at=datetime.now(timezone.utc),
                        source_module="test",
                        evidence_origin="direct_attempt",
                        concept_id=c1_id,
                        language_slug="python",
                        outcome_status="passed",
                        details={"evaluation_method": "deterministic"},
                    ),
                )
            record_learning_event(
                db,
                LearningEventCreate(
                    event_type="coding.execution.attempted",
                    idempotency_key="err1",
                    occurred_at=datetime.now(timezone.utc),
                    source_module="test",
                    evidence_origin="execution_result",
                    concept_id=c1_id,
                    language_slug="python",
                    outcome_status="failed",
                    details={"error_category": "syntax"},
                ),
            )

            # 1. GET /api/profile
            prof = get_profile(db=db)
            self.assertEqual(prof.student_id, s1_id)
            self.assertGreater(len(prof.skill_dimensions), 0)

            # 2. GET /api/profile/concepts
            concepts = get_profile_concepts(language_slug=None, mastery_state=None, limit=10, offset=0, db=db)
            self.assertGreaterEqual(len(concepts), 1)

            # 3. GET /api/profile/concepts/{concept_id}
            detail = get_profile_concept_detail(concept_id=c1_id, db=db)
            self.assertGreaterEqual(len(detail.supporting_evidence), 1)
            with self.assertRaises(HTTPException) as ctx404:
                get_profile_concept_detail(concept_id="nonexistent", db=db)
            self.assertEqual(ctx404.exception.status_code, 404)

            # 4. GET /api/profile/mistakes
            mistakes = get_profile_mistakes(limit=50, offset=0, db=db)
            self.assertEqual(len(mistakes), 1)
            self.assertEqual(mistakes[0].mistake_key, "syntax")

            # 5. GET /api/profile/history
            hist = get_profile_history(limit=50, offset=0, db=db)
            hist_count = len(hist)
            self.assertGreaterEqual(hist_count, 1)

            # 6. POST /api/profile/recompute (idempotent, preserves snapshots)
            recomp = post_profile_recompute(db=db)
            self.assertEqual(recomp.derivation_status, "completed")
            self.assertEqual(len(get_profile_history(limit=50, offset=0, db=db)), hist_count)
