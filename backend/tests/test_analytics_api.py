from datetime import datetime, timedelta, timezone
import tempfile
import unittest
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.api.analytics import get_analytics_overview
from app.db.base import Base
from app.db.session import create_sqlite_engine
from app.main import create_app
from app.models.curriculum import Concept, Topic
from app.models.learning_event import LearningEvent
from app.models.learning_profile import LearningProfile, RecurringMistakeRecord
from app.models.student import Student
from app.services.curriculum_seed import seed_representative_curriculum


class AnalyticsAPITests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        db_path = Path(self._tmp.name) / "test_analytics_api.db"
        self.engine = create_sqlite_engine(f"sqlite:///{db_path}")
        Base.metadata.create_all(self.engine)
        self.SessionLocal = sessionmaker(bind=self.engine, autoflush=False, autocommit=False)
        self.db = self.SessionLocal()
        seed_representative_curriculum(self.db)

    def tearDown(self) -> None:
        self.db.close()
        self.engine.dispose()
        self._tmp.cleanup()

    def _create_student(self, name: str = "API Analytics Tester") -> Student:
        student = Student(display_name=name)
        self.db.add(student)
        self.db.commit()
        self.db.refresh(student)
        return student

    def test_route_registered_and_openapi_query_constraints(self) -> None:
        app = create_app()
        paths = {route.path for route in app.routes}
        self.assertIn("/api/analytics/overview", paths)

        openapi = app.openapi()
        params = {
            p["name"]: p["schema"]
            for p in openapi["paths"]["/api/analytics/overview"]["get"]["parameters"]
        }
        self.assertNotIn("student_id", params)
        self.assertEqual(params["window"]["enum"], ["7d", "30d", "90d", "all"])
        self.assertEqual(params["window"]["default"], "30d")
        lang_enums = [s.get("enum") for s in params["language_slug"].get("anyOf", []) if "enum" in s]
        self.assertEqual(lang_enums, [["conceptual", "python", "cpp", "java"]])

    def test_requires_active_student(self) -> None:
        with self.assertRaises(HTTPException) as ctx:
            get_analytics_overview(db=self.db)
        self.assertEqual(ctx.exception.status_code, 404)
        self.assertEqual(ctx.exception.detail["code"], "STUDENT_NOT_FOUND")

    def test_overview_filters_isolation_privacy_and_read_only(self) -> None:
        student = self._create_student()
        c_var = self.db.execute(
            select(Concept).where(Concept.slug == "concept-variables-and-data-types")
        ).scalar_one()
        py_topic = self.db.execute(
            select(Topic).where(Topic.slug == "python-variables-and-types")
        ).scalar_one()
        now = datetime.now(timezone.utc)

        self.db.add(
            LearningEvent(
                student_id=student.id,
                event_type="coding.execution.attempted",
                schema_version=1,
                idempotency_key="api-an-1",
                payload_hash="ha1",
                occurred_at=now - timedelta(days=2),
                source_module="coding_lab",
                evidence_origin="execution_result",
                topic_id=py_topic.id,
                concept_id=c_var.id,
                language_slug="python",
                outcome_status="passed",
                details_json='{"code": "PRIVATE_CODE_SECRET"}',
            )
        )

        other = Student(display_name="Other Student")
        self.db.add(other)
        self.db.flush()
        self.db.add(
            RecurringMistakeRecord(
                student_id=other.id,
                concept_id=c_var.id,
                language_slug="cpp",
                mistake_key="other_leak",
                description="Should not appear",
                occurrence_count=4,
                first_seen_at=now - timedelta(days=2),
                last_seen_at=now - timedelta(days=1),
            )
        )
        self.db.commit()

        before_events = self.db.execute(select(func.count(LearningEvent.id))).scalar_one()
        before_profiles = self.db.execute(select(func.count(LearningProfile.id))).scalar_one()

        res = get_analytics_overview(window="30d", language_slug=None, db=self.db)
        self.assertEqual(res.window, "30d")
        self.assertIsNone(res.language_filter)
        self.assertEqual(res.activity.total_events, 1)
        self.assertEqual(res.mistakes.unresolved_count, 0)
        self.assertNotIn("PRIVATE_CODE_SECRET", res.model_dump_json())

        res_cpp = get_analytics_overview(window="7d", language_slug="cpp", db=self.db)
        self.assertEqual(res_cpp.window, "7d")
        self.assertEqual(res_cpp.language_filter, "cpp")
        self.assertEqual(res_cpp.activity.total_events, 0)

        # Read-only guarantee
        self.assertEqual(
            self.db.execute(select(func.count(LearningEvent.id))).scalar_one(), before_events
        )
        self.assertEqual(
            self.db.execute(select(func.count(LearningProfile.id))).scalar_one(), before_profiles
        )


if __name__ == "__main__":
    unittest.main()
