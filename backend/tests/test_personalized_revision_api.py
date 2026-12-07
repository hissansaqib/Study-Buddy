import asyncio
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.api.revision import (
    get_personalized_revision_queue,
    post_personalized_revision_explain,
)
from app.db.base import Base
from app.db.session import create_sqlite_engine
from app.main import create_app
from app.models.curriculum import Concept, ContentItem, ContentVersion, Topic
from app.models.learning_event import LearningEvent
from app.models.learning_profile import ConceptMasteryRecord
from app.models.student import Student
from app.schemas.personalized_revision import PersonalizedRevisionExplainRequest
from app.services.ai_admission import AIAdmissionBusyError
from app.services.curriculum_seed import seed_representative_curriculum
from app.services.llm_provider import LLMProviderError, LLMResponse, LLMTimeoutError


class PersonalizedRevisionAPITests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        db_path = Path(self._tmp.name) / "test_personalized_revision_api.db"
        self.engine = create_sqlite_engine(f"sqlite:///{db_path}")
        Base.metadata.create_all(self.engine)
        self.SessionLocal = sessionmaker(bind=self.engine, autoflush=False, autocommit=False)
        self.db = self.SessionLocal()
        seed_representative_curriculum(self.db)

    def tearDown(self) -> None:
        self.db.close()
        self.engine.dispose()
        self._tmp.cleanup()

    def _create_student(self, name: str = "API Personalized Tester") -> Student:
        student = Student(display_name=name)
        self.db.add(student)
        self.db.commit()
        self.db.refresh(student)
        return student

    def test_routes_registered_and_query_param_constraints_in_openapi(self) -> None:
        app = create_app()
        paths = {route.path for route in app.routes}
        self.assertIn("/api/revision/personalized/queue", paths)
        self.assertIn("/api/revision/personalized/explain", paths)
        # Existing Quick Revision routes preserved
        self.assertIn("/api/revision/catalog", paths)
        self.assertIn("/api/revision/sheet", paths)
        self.assertIn("/api/revision/activity", paths)
        self.assertIn("/api/revision/ai-summary", paths)

        openapi = app.openapi()
        queue_params = {
            p["name"]: p["schema"]
            for p in openapi["paths"]["/api/revision/personalized/queue"]["get"]["parameters"]
        }
        self.assertEqual(queue_params["limit"]["minimum"], 1)
        self.assertEqual(queue_params["limit"]["maximum"], 20)
        self.assertEqual(queue_params["include_suppressed"]["default"], False)
        lang_schema = queue_params["language_slug"]
        any_of_enums = [s.get("enum") for s in lang_schema.get("anyOf", []) if "enum" in s]
        self.assertEqual(any_of_enums, [["conceptual", "python", "cpp"]])

    def test_requires_active_student_on_both_endpoints(self) -> None:
        with self.assertRaises(HTTPException) as ctx1:
            get_personalized_revision_queue(db=self.db)
        self.assertEqual(ctx1.exception.status_code, 404)
        self.assertEqual(ctx1.exception.detail["code"], "STUDENT_NOT_FOUND")

        with self.assertRaises(HTTPException) as ctx2:
            asyncio.run(
                post_personalized_revision_explain(
                    payload=PersonalizedRevisionExplainRequest(
                        target_type="topic",
                        slug="python-variables-and-types",
                        language_scope="python",
                        use_ai=False,
                    ),
                    db=self.db,
                )
            )
        self.assertEqual(ctx2.exception.status_code, 404)
        self.assertEqual(ctx2.exception.detail["code"], "STUDENT_NOT_FOUND")

    def test_queue_filters_read_only_and_empty_suppressed(self) -> None:
        student = self._create_student()
        c_var = self.db.execute(
            select(Concept).where(Concept.slug == "concept-variables-and-data-types")
        ).scalar_one()
        py_topic = self.db.execute(
            select(Topic).where(Topic.slug == "python-variables-and-types")
        ).scalar_one()

        now = datetime.now(timezone.utc)
        self.db.add(
            ConceptMasteryRecord(
                student_id=student.id,
                concept_id=c_var.id,
                language_slug="python",
                mastery_state="novice",
                mastery_score=0.30,
                confidence_score=0.60,
                evidence_count=4,
                updated_at=now - timedelta(days=1),
            )
        )
        self.db.commit()

        before_events = self.db.execute(select(func.count(LearningEvent.id))).scalar_one()
        before_mastery = self.db.execute(select(func.count(ConceptMasteryRecord.id))).scalar_one()

        res = get_personalized_revision_queue(
            language_slug="python", limit=5, include_suppressed=False, db=self.db
        )
        self.assertFalse(res.is_cold_start)
        self.assertEqual(len(res.items), 1)
        self.assertEqual(res.items[0].language_scope, "python")
        self.assertEqual(res.items[0].priority_tier, "weak_mastery")
        self.assertEqual(res.items[0].focus_mode, "practical_coding")

        # Read-only guarantee: zero new learning events or mastery mutations
        self.assertEqual(
            self.db.execute(select(func.count(LearningEvent.id))).scalar_one(), before_events
        )
        self.assertEqual(
            self.db.execute(select(func.count(ConceptMasteryRecord.id))).scalar_one(), before_mastery
        )

        # Suppress via recent neutral revision -> empty active queue, visible when include_suppressed=True
        self.db.add(
            LearningEvent(
                student_id=student.id,
                event_type="revision.activity.completed",
                schema_version=1,
                idempotency_key="api-rev-sup-1",
                payload_hash="hs1",
                occurred_at=now - timedelta(hours=1),
                source_module="quick_revision",
                evidence_origin="direct_attempt",
                topic_id=py_topic.id,
                concept_id=c_var.id,
                language_slug="python",
                outcome_status="recorded",
                details_json="{}",
            )
        )
        self.db.commit()

        r_empty = get_personalized_revision_queue(
            language_slug="python", limit=5, include_suppressed=False, db=self.db
        )
        self.assertEqual(r_empty.items, [])
        self.assertEqual(r_empty.suppressed_count, 1)

        r_inc = get_personalized_revision_queue(
            language_slug="python", limit=5, include_suppressed=True, db=self.db
        )
        self.assertEqual(len(r_inc.items), 1)
        self.assertEqual(r_inc.items[0].suppressed_reason, "recently_revised")

    def test_explain_ai_provenance_fallbacks_validation_and_non_canonical(self) -> None:
        self._create_student()
        before_items = self.db.execute(select(func.count(ContentItem.id))).scalar_one()
        before_versions = self.db.execute(select(func.count(ContentVersion.id))).scalar_one()

        req = PersonalizedRevisionExplainRequest(
            target_type="topic",
            slug="python-variables-and-types",
            language_scope="python",
            use_ai=True,
        )
        ai_json = json.dumps(
            {
                "explanation_text": "Focus on Python dynamic typing and variable binding.",
                "suggested_steps": ["Review syntax reminders", "Try an example in Coding Lab"],
            }
        )

        # 1. AI success with trusted provenance
        async def _fake_generate(self_prov, request):
            return LLMResponse(
                text=ai_json,
                model="qwen2.5-coder:7b",
                provider="ollama",
                duration_ms=20,
                finish_status="stop",
            )

        with patch("app.services.llm_provider.OllamaProvider.generate", new=_fake_generate):
            r_ai = asyncio.run(post_personalized_revision_explain(payload=req, db=self.db))
        self.assertEqual(r_ai.source, "ai")
        self.assertFalse(r_ai.is_canonical)
        self.assertIsNotNone(r_ai.provenance)
        self.assertEqual(r_ai.provenance.template_id, "personalized_revision_explain")
        self.assertIsNone(r_ai.fallback_reason)

        # 2. All 5 deterministic fallback paths
        r_dis = asyncio.run(
            post_personalized_revision_explain(
                payload=PersonalizedRevisionExplainRequest(
                    target_type="topic",
                    slug="python-variables-and-types",
                    language_scope="python",
                    use_ai=False,
                ),
                db=self.db,
            )
        )
        self.assertEqual(r_dis.fallback_reason, "ai_disabled")

        with patch(
            "app.services.personalized_revision_service.ai_admission.admit",
            side_effect=AIAdmissionBusyError("busy"),
        ):
            r_busy = asyncio.run(post_personalized_revision_explain(payload=req, db=self.db))
            self.assertEqual(r_busy.fallback_reason, "ai_busy")

        async def _raise_timeout(self_prov, request):
            raise LLMTimeoutError("timeout")

        with patch("app.services.llm_provider.OllamaProvider.generate", new=_raise_timeout):
            r_to = asyncio.run(post_personalized_revision_explain(payload=req, db=self.db))
            self.assertEqual(r_to.fallback_reason, "ai_timeout")

        async def _raise_unavail(self_prov, request):
            raise LLMProviderError("offline")

        with patch("app.services.llm_provider.OllamaProvider.generate", new=_raise_unavail):
            r_un = asyncio.run(post_personalized_revision_explain(payload=req, db=self.db))
            self.assertEqual(r_un.fallback_reason, "ai_unavailable")

        async def _bad_json(self_prov, request):
            return LLMResponse(
                text="not-json",
                model="qwen2.5-coder:7b",
                provider="ollama",
                duration_ms=10,
                finish_status="stop",
            )

        with patch("app.services.llm_provider.OllamaProvider.generate", new=_bad_json):
            r_inv = asyncio.run(post_personalized_revision_explain(payload=req, db=self.db))
            self.assertEqual(r_inv.fallback_reason, "ai_invalid_output")

        # 3. Unknown target returns sanitized 404
        with self.assertRaises(HTTPException) as ctx404:
            asyncio.run(
                post_personalized_revision_explain(
                    payload=PersonalizedRevisionExplainRequest(
                        target_type="topic",
                        slug="unknown-topic-slug",
                        language_scope="python",
                        use_ai=False,
                    ),
                    db=self.db,
                )
            )
        self.assertEqual(ctx404.exception.status_code, 404)
        self.assertEqual(ctx404.exception.detail["code"], "REVISION_TARGET_NOT_FOUND")

        # 4. Strict request schema validation (extra="forbid", malformed slug, unsupported scope)
        with self.assertRaises(ValidationError):
            PersonalizedRevisionExplainRequest.model_validate(
                {
                    "target_type": "topic",
                    "slug": "python-variables-and-types",
                    "language_scope": "python",
                    "unexpected_field": 123,
                }
            )
        with self.assertRaises(ValidationError):
            PersonalizedRevisionExplainRequest.model_validate(
                {
                    "target_type": "topic",
                    "slug": "INVALID SLUG!",
                    "language_scope": "python",
                }
            )
        with self.assertRaises(ValidationError):
            PersonalizedRevisionExplainRequest.model_validate(
                {
                    "target_type": "topic",
                    "slug": "python-variables-and-types",
                    "language_scope": "java",
                }
            )

        # 5. Zero canonical content writes
        self.assertEqual(
            self.db.execute(select(func.count(ContentItem.id))).scalar_one(), before_items
        )
        self.assertEqual(
            self.db.execute(select(func.count(ContentVersion.id))).scalar_one(), before_versions
        )


if __name__ == "__main__":
    unittest.main()
