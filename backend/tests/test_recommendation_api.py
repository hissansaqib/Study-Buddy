from pathlib import Path
import tempfile
import unittest

from alembic import command
from alembic.config import Config
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.api.recommendations import (
    get_recommendations,
    post_recommendation_action,
    post_refresh_recommendations,
)
from app.models.curriculum import ProgrammingLanguage, Subject, Topic
from app.models.student import Student, StudentSettings
from app.schemas.recommendation import RecommendationActionRequest


def _alembic_cfg(db_url: str) -> Config:
    backend_dir = Path(__file__).resolve().parents[1]
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


class RecommendationApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "test_rec_api.db"
        self.db_url = f"sqlite:///{self.db_path}"
        command.upgrade(_alembic_cfg(self.db_url), "head")
        self.engine = create_engine(self.db_url, connect_args={"check_same_thread": False})

        @event.listens_for(self.engine, "connect")
        def _fk_on(dbapi_conn, _conn_record):
            dbapi_conn.execute("PRAGMA foreign_keys=ON")

        self.SessionLocal = sessionmaker(bind=self.engine, autoflush=False, autocommit=False)

        with self.SessionLocal() as db:
            subj = Subject(slug="programming", title="Programming", sort_order=1)
            py = ProgrammingLanguage(slug="python", name="Python", sort_order=1)
            db.add_all([subj, py])
            db.flush()
            db.add(Topic(subject_id=subj.id, language_id=py.id, slug="py-basics", title="Python Basics", difficulty_level="beginner", sort_order=1))
            db.commit()

    def tearDown(self) -> None:
        self.engine.dispose()
        self._tmp.cleanup()

    def _create_active_student(self, name="Active Student") -> str:
        with self.SessionLocal() as db:
            s = Student(display_name=name, is_active=True)
            db.add(s)
            db.flush()
            db.add(StudentSettings(student_id=s.id, preferred_language="python", preferred_difficulty="beginner"))
            db.commit()
            return s.id

    def test_missing_student_returns_404(self) -> None:
        with self.SessionLocal() as db:
            with self.assertRaises(HTTPException) as ctx:
                get_recommendations(category=None, language_slug=None, db=db)
            self.assertEqual(ctx.exception.status_code, 404)
            self.assertEqual(ctx.exception.detail["code"], "STUDENT_NOT_FOUND")

    def test_lazy_refresh_explicit_refresh_and_idempotency(self) -> None:
        sid = self._create_active_student()
        with self.SessionLocal() as db:
            res1 = get_recommendations(category=None, language_slug=None, db=db)
            self.assertEqual(res1.student_id, sid)
            self.assertEqual(len(res1.items), 1)
            self.assertEqual(res1.items[0].target_slug, "py-basics")
            self.assertFalse(hasattr(res1.items[0], "raw_payload"))

            res2 = post_refresh_recommendations(db=db)
            self.assertEqual(len(res2.items), 1)

    def test_lifecycle_actions_validation_and_student_isolation(self) -> None:
        self._create_active_student()
        with self.assertRaises(ValidationError):
            RecommendationActionRequest(action="defer", defer_hours=0)

        with self.SessionLocal() as db:
            rec_id = get_recommendations(category=None, language_slug=None, db=db).items[0].id

            acc = post_recommendation_action(rec_id, RecommendationActionRequest(action="accept"), db=db)
            self.assertEqual(acc.status, "accepted")

            comp = post_recommendation_action(rec_id, RecommendationActionRequest(action="complete"), db=db)
            self.assertEqual(comp.status, "completed")

            with self.assertRaises(HTTPException) as ctx_409:
                post_recommendation_action(rec_id, RecommendationActionRequest(action="dismiss"), db=db)
            self.assertEqual(ctx_409.exception.status_code, 409)
            self.assertEqual(ctx_409.exception.detail["code"], "INVALID_RECOMMENDATION_TRANSITION")

            with self.assertRaises(HTTPException) as ctx_404:
                post_recommendation_action("non-existent-id", RecommendationActionRequest(action="dismiss"), db=db)
            self.assertEqual(ctx_404.exception.status_code, 404)
            self.assertEqual(ctx_404.exception.detail["code"], "RECOMMENDATION_NOT_FOUND")
