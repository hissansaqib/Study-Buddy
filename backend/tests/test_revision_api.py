import asyncio
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.api.revision import (
    get_revision_catalog,
    get_revision_sheet_endpoint,
    post_revision_activity,
    post_revision_ai_summary,
)
from app.db.base import Base
from app.db.session import create_sqlite_engine
from app.main import create_app
from app.models.curriculum import ContentItem
from app.models.learning_event import LearningEvent
from app.models.learning_profile import ConceptMasteryRecord
from app.models.student import Student
from app.schemas.revision import RevisionAISummaryRequest, RevisionActivityRequest
from app.services.curriculum_seed import seed_representative_curriculum
from app.services.llm_provider import LLMResponse


class RevisionAPITests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        db_path = Path(self._tmp.name) / "test_revision_api.db"
        self.engine = create_sqlite_engine(f"sqlite:///{db_path}")
        Base.metadata.create_all(self.engine)
        self.SessionLocal = sessionmaker(bind=self.engine, autoflush=False, autocommit=False)
        self.db = self.SessionLocal()
        seed_representative_curriculum(self.db)

    def tearDown(self) -> None:
        self.db.close()
        self.engine.dispose()
        self._tmp.cleanup()

    def _create_student(self) -> Student:
        student = Student(display_name="API Revision Tester")
        self.db.add(student)
        self.db.commit()
        self.db.refresh(student)
        return student

    def test_routes_registered_in_app(self) -> None:
        app = create_app()
        paths = {route.path for route in app.routes}
        self.assertIn("/api/revision/catalog", paths)
        self.assertIn("/api/revision/sheet", paths)
        self.assertIn("/api/revision/activity", paths)
        self.assertIn("/api/revision/ai-summary", paths)

    def test_requires_active_student_on_all_endpoints(self) -> None:
        with self.assertRaises(HTTPException) as ctx1:
            get_revision_catalog(db=self.db)
        self.assertEqual(ctx1.exception.status_code, 404)
        self.assertEqual(ctx1.exception.detail["code"], "STUDENT_NOT_FOUND")

        with self.assertRaises(HTTPException) as ctx2:
            get_revision_sheet_endpoint(target_type="topic", slug="cpp-variables-and-types", db=self.db)
        self.assertEqual(ctx2.exception.status_code, 404)
        self.assertEqual(ctx2.exception.detail["code"], "STUDENT_NOT_FOUND")

        with self.assertRaises(HTTPException) as ctx3:
            post_revision_activity(
                payload=RevisionActivityRequest(
                    target_type="topic",
                    slug="cpp-variables-and-types",
                    idempotency_key="no-student-1",
                ),
                db=self.db,
            )
        self.assertEqual(ctx3.exception.status_code, 404)
        self.assertEqual(ctx3.exception.detail["code"], "STUDENT_NOT_FOUND")

        with self.assertRaises(HTTPException) as ctx4:
            asyncio.run(
                post_revision_ai_summary(
                    payload=RevisionAISummaryRequest(
                        target_type="topic",
                        slug="cpp-variables-and-types",
                        use_ai=False,
                    ),
                    db=self.db,
                )
            )
        self.assertEqual(ctx4.exception.status_code, 404)
        self.assertEqual(ctx4.exception.detail["code"], "STUDENT_NOT_FOUND")

    def test_catalog_and_sheet_are_read_only_and_support_filters(self) -> None:
        self._create_student()

        cat = get_revision_catalog(
            subject_slug=None,
            language_slug="cpp",
            target_type=None,
            filter="all",
            q="variables",
            limit=50,
            offset=0,
            db=self.db,
        )
        self.assertGreaterEqual(cat.total, 1)
        self.assertTrue(all(item.language_slug == "cpp" for item in cat.items))

        sheet = get_revision_sheet_endpoint(
            target_type="topic",
            slug="cpp-variables-and-types",
            db=self.db,
        )
        self.assertEqual(sheet.target.slug, "cpp-variables-and-types")
        self.assertEqual(sheet.canonical_sections.empty_sections, [])

        sparse = get_revision_sheet_endpoint(
            target_type="topic",
            slug="python-control-flow",
            db=self.db,
        )
        self.assertEqual(
            sparse.canonical_sections.empty_sections,
            ["recap", "syntax", "examples", "common_mistakes"],
        )

        # GET endpoints must never create LearningEvent rows
        event_count = self.db.execute(select(func.count(LearningEvent.id))).scalar_one()
        self.assertEqual(event_count, 0)

    def test_validation_and_sanitized_not_found_errors(self) -> None:
        self._create_student()

        with self.assertRaises(HTTPException) as ctx:
            get_revision_sheet_endpoint(target_type="topic", slug="does-not-exist", db=self.db)
        self.assertEqual(ctx.exception.status_code, 404)
        self.assertEqual(ctx.exception.detail["code"], "REVISION_TARGET_NOT_FOUND")

        # Strict extra="forbid" rejects client-supplied student_id and unsupported languages
        with self.assertRaises(ValidationError):
            RevisionActivityRequest.model_validate(
                {
                    "target_type": "topic",
                    "slug": "cpp-variables-and-types",
                    "idempotency_key": "extra-1",
                    "student_id": "forged-student-id",
                }
            )
        with self.assertRaises(ValidationError):
            RevisionAISummaryRequest.model_validate(
                {
                    "target_type": "topic",
                    "slug": "cpp-variables-and-types",
                    "language_slug": "ruby",
                }
            )

    def test_activity_post_records_neutral_event_and_handles_conflict(self) -> None:
        self._create_student()
        ts = datetime(2026, 12, 7, 12, 0, 0, tzinfo=timezone.utc)

        res = post_revision_activity(
            payload=RevisionActivityRequest(
                target_type="topic",
                slug="cpp-variables-and-types",
                sections_viewed=["recap", "syntax"],
                used_ai_summary=False,
                duration_seconds=30,
                idempotency_key="api-rev-1",
                occurred_at=ts,
            ),
            db=self.db,
        )
        self.assertEqual(res.status, "created")
        self.assertEqual(res.outcome_status, "recorded")

        # Replay with identical payload
        replay = post_revision_activity(
            payload=RevisionActivityRequest(
                target_type="topic",
                slug="cpp-variables-and-types",
                sections_viewed=["recap", "syntax"],
                used_ai_summary=False,
                duration_seconds=30,
                idempotency_key="api-rev-1",
                occurred_at=ts,
            ),
            db=self.db,
        )
        self.assertEqual(replay.status, "replayed")
        self.assertEqual(replay.event_id, res.event_id)

        # Conflict with different payload for same idempotency_key
        with self.assertRaises(HTTPException) as ctx:
            post_revision_activity(
                payload=RevisionActivityRequest(
                    target_type="topic",
                    slug="cpp-variables-and-types",
                    sections_viewed=["recap"],
                    used_ai_summary=True,
                    duration_seconds=60,
                    idempotency_key="api-rev-1",
                    occurred_at=ts,
                ),
                db=self.db,
            )
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertEqual(ctx.exception.detail["code"], "IDEMPOTENCY_CONFLICT")

        # Confirm zero mastery inflation
        mastery_count = self.db.execute(select(func.count(ConceptMasteryRecord.id))).scalar_one()
        self.assertEqual(mastery_count, 0)

    def test_ai_summary_fallback_and_valid_ai_response(self) -> None:
        self._create_student()
        items_before = self.db.execute(select(func.count(ContentItem.id))).scalar_one()

        fb = asyncio.run(
            post_revision_ai_summary(
                payload=RevisionAISummaryRequest(
                    target_type="topic",
                    slug="cpp-variables-and-types",
                    use_ai=False,
                ),
                db=self.db,
            )
        )
        self.assertEqual(fb.source, "deterministic_fallback")
        self.assertFalse(fb.is_canonical)
        self.assertEqual(fb.fallback_reason, "ai_disabled")
        self.assertIsNone(fb.provenance)

        valid_json = json.dumps(
            {
                "summary_text": "Initialize C++ variables and prefer const for immutable values.",
                "key_points": ["Static types are checked at compile time."],
                "mistake_reminders": ["Avoid reading uninitialized locals."],
            }
        )

        async def _fake_generate(self_provider, request):
            return LLMResponse(
                text=valid_json,
                model="qwen2.5-coder:7b",
                provider="ollama",
                duration_ms=15,
                finish_status="stop",
            )

        with patch("app.services.llm_provider.OllamaProvider.generate", new=_fake_generate):
            ok = asyncio.run(
                post_revision_ai_summary(
                    payload=RevisionAISummaryRequest(
                        target_type="topic",
                        slug="cpp-variables-and-types",
                        use_ai=True,
                    ),
                    db=self.db,
                )
            )
        self.assertEqual(ok.source, "ai")
        self.assertFalse(ok.is_canonical)
        self.assertIsNotNone(ok.provenance)
        assert ok.provenance is not None
        self.assertEqual(ok.provenance.task_family, "summary_revision")
        self.assertEqual(ok.provenance.template_id, "quick_revision_summary")

        items_after = self.db.execute(select(func.count(ContentItem.id))).scalar_one()
        self.assertEqual(items_after, items_before)


if __name__ == "__main__":
    unittest.main()
