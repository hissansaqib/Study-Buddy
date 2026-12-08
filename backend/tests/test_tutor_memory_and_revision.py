import asyncio
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from alembic import command
from alembic.config import Config
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.api.temp_chat import temp_chat_reply_stream
from app.api.tutor import (
    post_conversation,
    post_conversation_message_stream,
    post_conversation_revision,
)
from app.db.session import create_sqlite_engine
from app.models.ai_tutor import TopicConversation, TopicMessage
from app.models.curriculum import Concept, Topic, TopicConcept
from app.models.learning_event import LearningEvent
from app.models.learning_profile import ConceptMasteryRecord, RecurringMistakeRecord
from app.repositories.student_repo import create_local_student
from app.schemas.temp_chat import TempChatReplyRequest
from app.schemas.tutor import ChatMessageCreateRequest, ConversationCreateRequest
from app.services.ai_admission import ai_admission
from app.services.curriculum_seed import seed_representative_curriculum
from app.services.llm_provider import LLMChatRequest, LLMConnectionError, LLMResponse


class _RecordingChatProvider:
    provider_name = "ollama"
    default_model = "qwen2.5-coder:3b"

    def __init__(self, *, tokens: list[str] | None = None, chat_text: str = "## Key Concepts Covered\n- Loops", fail_chat: bool = False):
        self.tokens = tokens or ["Hello", " world"]
        self.chat_text = chat_text
        self.fail_chat = fail_chat
        self.requests: list[LLMChatRequest] = []

    def chat_stream(self, request: LLMChatRequest):
        self.requests.append(request)
        for tok in self.tokens:
            yield tok

    def chat(self, request: LLMChatRequest) -> LLMResponse:
        self.requests.append(request)
        if self.fail_chat:
            raise LLMConnectionError("Ollama unreachable")
        return LLMResponse(
            text=self.chat_text,
            model=self.default_model,
            provider=self.provider_name,
            finish_status="completed",
        )


def _drain_stream(resp) -> list[dict]:
    async def _collect():
        out: list[dict] = []
        async for chunk in resp.body_iterator:
            text = chunk.decode("utf-8") if isinstance(chunk, bytes) else str(chunk)
            for line in text.splitlines():
                if line.startswith("data:"):
                    out.append(json.loads(line[5:].strip()))
        return out

    return asyncio.run(_collect())


class TutorMemoryAndRevisionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_memory_revision.db"
        self.db_url = f"sqlite:///{self.db_path}"
        cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        cfg.set_main_option("sqlalchemy.url", self.db_url)
        command.upgrade(cfg, "head")
        self.engine = create_sqlite_engine(self.db_url)
        self.Session = sessionmaker(bind=self.engine, autoflush=False, autocommit=False, expire_on_commit=False)
        with self.Session() as db:
            student = create_local_student(db, display_name="Test Student")
            self.student_id = student.id
            seed_representative_curriculum(db)

    def tearDown(self) -> None:
        self.engine.dispose()
        self.temp_dir.cleanup()

    def test_01_silent_background_detection_populates_tags_without_fabricating_mastery(self) -> None:
        provider = _RecordingChatProvider(tokens=["Loops ", "repeat work."])
        with self.Session() as db:
            conv = post_conversation(
                ConversationCreateRequest(custom_topic_title="Quick question", title="Quick question"),
                db=db,
                provider=provider,
            )
            self.assertIsNone(conv.language_slug)

            resp = post_conversation_message_stream(
                conv.id,
                ChatMessageCreateRequest(content="Explain variables and data types in Python"),
                db=db,
                provider=provider,
            )
            events = _drain_stream(resp)
            self.assertTrue(any(e.get("type") == "done" for e in events))

            updated = db.execute(select(TopicConversation).where(TopicConversation.id == conv.id)).scalar_one()
            self.assertEqual(updated.language_slug, "python")
            detected = json.loads(updated.detected_concept_slugs_json)
            self.assertTrue(len(detected) >= 1)

            mastery_count = db.execute(
                select(func.count(ConceptMasteryRecord.id)).where(ConceptMasteryRecord.student_id == self.student_id)
            ).scalar_one()
            self.assertEqual(mastery_count, 0)

    def test_02_cross_language_memory_injection_keeps_languages_separate(self) -> None:
        provider = _RecordingChatProvider(tokens=["In Python, variables are dynamically typed."])
        with self.Session() as db:
            var_concept = db.execute(
                select(Concept).where(Concept.slug == "concept-variables-and-data-types", Concept.is_active.is_(True))
            ).scalar_one()
            db.add(
                ConceptMasteryRecord(
                    student_id=self.student_id,
                    concept_id=var_concept.id,
                    language_slug="cpp",
                    mastery_state="proficient",
                    mastery_score=0.85,
                    confidence_score=0.8,
                    evidence_count=3,
                )
            )
            db.commit()

            conv = post_conversation(
                ConversationCreateRequest(prompt="How do variables and data types work in Python?", language_slug="python"),
                db=db,
                provider=provider,
            )
            resp = post_conversation_message_stream(
                conv.id,
                ChatMessageCreateRequest(content="How do variables and data types work in Python?"),
                db=db,
                provider=provider,
            )
            _drain_stream(resp)

            system_msg = provider.requests[-1].messages[0].content
            self.assertIn("Prior Cross-Language Knowledge:", system_msg)
            self.assertIn("cpp", system_msg.lower())
            self.assertIn("Do NOT assume python mastery", system_msg)

    def test_03_prerequisite_nudge_injected_when_unmet(self) -> None:
        from app.models.curriculum import TopicPrerequisite

        provider = _RecordingChatProvider(tokens=["*Prerequisite note*"])
        with self.Session() as db:
            target_topic = db.execute(
                select(Topic)
                .join(TopicPrerequisite, TopicPrerequisite.topic_id == Topic.id)
                .where(Topic.is_active.is_(True))
                .limit(1)
            ).scalar_one()
            conv = post_conversation(
                ConversationCreateRequest(topic_slug=target_topic.slug, title=target_topic.title),
                db=db,
                provider=provider,
            )
            resp = post_conversation_message_stream(
                conv.id,
                ChatMessageCreateRequest(content=f"Teach me {target_topic.title}"),
                db=db,
                provider=provider,
            )
            _drain_stream(resp)

            system_msg = provider.requests[-1].messages[0].content
            self.assertIn("Prerequisite Check:", system_msg)
            self.assertIn("Would you like to quickly cover", system_msg)

    def test_04_temp_chat_never_receives_permanent_memory(self) -> None:
        provider = _RecordingChatProvider(tokens=["Ephemeral reply."])
        with self.Session() as db:
            secret_conv = post_conversation(
                ConversationCreateRequest(
                    custom_topic_title="Secret Pointers Study",
                    language_slug="cpp",
                    title="Secret Pointers Study",
                ),
                db=db,
                provider=provider,
            )
            db.add(
                TopicMessage(
                    conversation_id=secret_conv.id,
                    role="user",
                    content="SECRET_PERMANENT_TOKEN_XYZ",
                )
            )
            db.commit()

            resp = temp_chat_reply_stream(
                TempChatReplyRequest(message="What is a variable?", history=[], language_slug="python"),
                db=db,
                provider=provider,
            )
            _drain_stream(resp)

            system_msg = provider.requests[-1].messages[0].content
            self.assertNotIn("SECRET_PERMANENT_TOKEN_XYZ", system_msg)
            self.assertNotIn("Prior Cross-Language Knowledge", system_msg)
            self.assertNotIn("Secret Pointers Study", system_msg)

    def test_05_revision_endpoint_validation_ai_and_fallback_without_mastery_writes(self) -> None:
        provider = _RecordingChatProvider(chat_text="## Key Concepts Covered\n- Loops iterate.")
        with self.Session() as db:
            with self.assertRaises(HTTPException) as ctx_404:
                post_conversation_revision("nonexistent-conv", db=db, provider=provider)
            self.assertEqual(ctx_404.exception.status_code, 404)

            conv = post_conversation(
                ConversationCreateRequest(custom_topic_title="Python Loops", language_slug="python"),
                db=db,
                provider=provider,
            )
            with self.assertRaises(HTTPException) as ctx_422:
                post_conversation_revision(conv.id, db=db, provider=provider)
            self.assertEqual(ctx_422.exception.status_code, 422)

            base_ts = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)
            db.add(
                TopicMessage(
                    conversation_id=conv.id,
                    role="user",
                    content="How do for loops work?",
                    created_at=base_ts,
                )
            )
            db.add(
                TopicMessage(
                    conversation_id=conv.id,
                    role="assistant",
                    content="Use `for x in items:`.\n```python\nfor i in range(3):\n    print(i)\n```",
                    created_at=base_ts + timedelta(seconds=1),
                )
            )
            db.add(
                RecurringMistakeRecord(
                    student_id=self.student_id,
                    mistake_key="off_by_one_range",
                    description="Remember range(n) stops at n - 1.",
                    language_slug="python",
                    occurrence_count=2,
                )
            )
            db.commit()

            ai_res = post_conversation_revision(conv.id, db=db, provider=provider)
            self.assertEqual(ai_res.source, "ai")
            self.assertEqual(ai_res.message_count, 2)
            self.assertIn("Key Concepts Covered", ai_res.markdown)

            failing_provider = _RecordingChatProvider(fail_chat=True)
            fallback_res = post_conversation_revision(conv.id, db=db, provider=failing_provider)
            self.assertEqual(fallback_res.source, "deterministic_fallback")
            self.assertIn("Key Concepts Covered", fallback_res.markdown)
            self.assertIn("off_by_one_range", fallback_res.markdown)

            # Busy admission also falls back cleanly and does not leak a lease
            with ai_admission.admit():
                busy_res = post_conversation_revision(conv.id, db=db, provider=provider)
                self.assertEqual(busy_res.source, "deterministic_fallback")

            mastery_count = db.execute(
                select(func.count(ConceptMasteryRecord.id)).where(ConceptMasteryRecord.student_id == self.student_id)
            ).scalar_one()
            event_count = db.execute(
                select(func.count(LearningEvent.id)).where(LearningEvent.student_id == self.student_id)
            ).scalar_one()
            self.assertEqual(mastery_count, 0)
            self.assertEqual(event_count, 0)


if __name__ == "__main__":
    unittest.main()
