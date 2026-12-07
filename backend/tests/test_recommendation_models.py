from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import tempfile
import unittest

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, event, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.models.recommendation import Recommendation
from app.models.student import Student


def _alembic_cfg(db_url: str) -> Config:
    backend_dir = Path(__file__).resolve().parents[1]
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


class RecommendationModelsAndMigrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "test_recommendations.db"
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
        self.assertIn("recommendations", inspector.get_table_names())
        index_names = {idx["name"] for idx in inspector.get_indexes("recommendations")}
        self.assertTrue(
            {
                "ix_recommendations_student_status",
                "ix_recommendations_student_created",
                "ix_recommendations_dedup_lookup",
            }.issubset(index_names)
        )

        command.downgrade(self.cfg, "0006_learning_profile")
        inspector_down = inspect(self.engine)
        self.assertNotIn("recommendations", inspector_down.get_table_names())

        command.upgrade(self.cfg, "head")
        inspector_reup = inspect(self.engine)
        self.assertIn("recommendations", inspector_reup.get_table_names())

    def test_create_recommendation_and_student_fk_restrict(self) -> None:
        with self.SessionLocal() as db:
            student = Student(display_name="Test Student")
            db.add(student)
            db.flush()

            rec = Recommendation(
                student_id=student.id,
                category="cold_start",
                target_type="topic",
                target_slug="python-variables",
                language_slug="python",
                activity_type="lecture",
                recommended_difficulty="beginner",
                priority_score=0.65,
                rule_id="cold_start_v1",
                rule_version="v1",
                reason_summary="Starting point based on preferred language.",
                evidence_refs_json=json.dumps([{"type": "settings", "id": student.id, "label": "python"}]),
                status="deferred",
                deferred_until=datetime.now(timezone.utc) + timedelta(hours=24),
            )
            db.add(rec)
            db.commit()
            db.refresh(rec)

            self.assertIsNotNone(rec.id)
            self.assertEqual(rec.status, "deferred")
            self.assertIsNotNone(rec.deferred_until)

            db.delete(student)
            with self.assertRaises(IntegrityError):
                db.commit()
            db.rollback()

    def test_check_constraints_reject_invalid_enums(self) -> None:
        with self.SessionLocal() as db:
            student = Student(display_name="Constraint Student")
            db.add(student)
            db.flush()

            invalid_status = Recommendation(
                student_id=student.id,
                category="progression",
                target_type="topic",
                target_slug="python-loops",
                activity_type="mcq",
                recommended_difficulty="beginner",
                priority_score=0.55,
                rule_id="next_topic_v1",
                reason_summary="Next topic",
                status="unknown_status",
            )
            db.add(invalid_status)
            with self.assertRaises(IntegrityError):
                db.commit()
            db.rollback()

            invalid_category = Recommendation(
                student_id=student.id,
                category="bad_category",
                target_type="topic",
                target_slug="python-loops",
                activity_type="mcq",
                recommended_difficulty="beginner",
                priority_score=0.55,
                rule_id="next_topic_v1",
                reason_summary="Next topic",
                status="active",
            )
            db.add(invalid_category)
            with self.assertRaises(IntegrityError):
                db.commit()
            db.rollback()
