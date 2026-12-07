import json
import logging
import tempfile
import unittest
from pathlib import Path

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from alembic import command
from alembic.config import Config
from app.api.temp_chat import (
    temp_chat_approve_insights,
    temp_chat_extract_insights,
    temp_chat_reply,
)
from app.models.ai_tutor import TopicConversation, TopicMessage
from app.models.learning_event import LearningEvent
from app.models.student import Student
from app.schemas.temp_chat import (
    TempChatApproveInsightsRequest,
    TempChatExtractRequest,
    TempChatReplyRequest,
    TempChatTurn,
)
from app.services.llm_provider import LLMConnectionError, LLMRequest, LLMResponse


class _StubTempChatProvider:
    def __init__(self, *, fail_connection: bool = False) -> None:
        self.fail_connection = fail_connection

    def check_status(self):
        raise NotImplementedError

    def generate(self, request: LLMRequest) -> LLMResponse:
        if self.fail_connection:
            raise LLMConnectionError("Ollama unreachable")
        if "extract concise, structured educational insights" in request.prompt:
            payload = {
                "task_family": "summary_revision",
                "validation_status": "valid",
                "provenance": {
                    "task_family": "summary_revision",
                    "template_id": "temp_chat_extract_insights",
                    "template_version": 1,
                    "model": "forged",
                    "provider": "forged",
                    "generated_at": "2026-01-01T00:00:00Z",
                },
                "summary_text": "Reviewed loop termination conditions.",
                "structured_items": ["Understands for-loop bounds", "Needs practice with off-by-one"],
                "error_message": None,
            }
        else:
            payload = {
                "task_family": "conversation_response",
                "validation_status": "valid",
                "provenance": {
                    "task_family": "conversation_response",
                    "template_id": "temp_chat_reply",
                    "template_version": 1,
                    "model": "forged",
                    "provider": "forged",
                    "generated_at": "2026-01-01T00:00:00Z",
                },
                "summary_text": "A loop repeats a block while a condition holds.",
                "structured_items": [],
                "error_message": None,
            }
        return LLMResponse(
            text=json.dumps(payload),
            model="qwen2.5-coder:7b",
            provider="ollama",
            finish_status="stop",
            duration_ms=12,
        )


class TempChatApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "temp_chat_test.db"
        cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        cfg.set_main_option("sqlalchemy.url", f"sqlite:///{self.db_path}")
        command.upgrade(cfg, "head")

        self.engine = create_engine(f"sqlite:///{self.db_path}")
        self.session_factory = sessionmaker(bind=self.engine, autoflush=False, autocommit=False)
        with self.session_factory() as db:
            db.add(Student(display_name="TempChat Student", is_active=True))
            db.commit()

    def tearDown(self) -> None:
        self.engine.dispose()
        self._tmp.cleanup()

    def test_01_reply_is_stateless_and_logs_no_transcript(self) -> None:
        secret_phrase = "SECRET_TEMP_TRANSCRIPT_991"
        req = TempChatReplyRequest(
            message=f"Explain loops ({secret_phrase})",
            history=[
                TempChatTurn(role="user", content="Hi"),
                TempChatTurn(role="assistant", content="Hello"),
            ],
        )
        with self.session_factory() as db:
            res = temp_chat_reply(req, db=db, provider=_StubTempChatProvider())

        self.assertEqual(res.provenance.template_id, "temp_chat_reply")
        self.assertEqual(res.provenance.model, "qwen2.5-coder:7b")

        with self.session_factory() as db:
            self.assertEqual(db.execute(select(func.count(TopicConversation.id))).scalar_one(), 0)
            self.assertEqual(db.execute(select(func.count(TopicMessage.id))).scalar_one(), 0)
            self.assertEqual(db.execute(select(func.count(LearningEvent.id))).scalar_one(), 0)

    def test_02_validation_and_unavailable_ai_errors(self) -> None:
        too_many_turns = [TempChatTurn(role="user", content="turn") for _ in range(21)]
        with self.assertRaises(ValidationError):
            TempChatReplyRequest(message="Hello", history=too_many_turns)

        with self.assertRaises(ValidationError):
            TempChatReplyRequest(message="", history=[])

        with self.session_factory() as db:
            with self.assertRaises(HTTPException) as ctx:
                temp_chat_reply(
                    TempChatReplyRequest(message="Hello", history=[]),
                    db=db,
                    provider=_StubTempChatProvider(fail_connection=True),
                )
            self.assertEqual(ctx.exception.status_code, 503)
            self.assertEqual(ctx.exception.detail["error_code"], "runtime_unavailable")

    def test_03_extract_insights_does_not_record_and_approve_records_minimal_event(self) -> None:
        transcript_secret = "RAW_TRANSCRIPT_SHOULD_NOT_PERSIST"
        with self.session_factory() as db:
            extract_res = temp_chat_extract_insights(
                TempChatExtractRequest(history=[TempChatTurn(role="user", content=transcript_secret)]),
                db=db,
                provider=_StubTempChatProvider(),
            )
        insights = extract_res.structured_items
        self.assertEqual(len(insights), 2)

        with self.session_factory() as db:
            self.assertEqual(db.execute(select(func.count(LearningEvent.id))).scalar_one(), 0)
            ev = temp_chat_approve_insights(
                TempChatApproveInsightsRequest(
                    idempotency_key="temp-chat-approve-1",
                    insights=[insights[0]],
                ),
                db=db,
            )

        self.assertEqual(ev.event_type, "tutor.temporary_chat.signal_approved")
        self.assertEqual(ev.evidence_origin, "approved_chat_signal")
        self.assertEqual(ev.source_module, "temp_chat")
        self.assertEqual(ev.details, {"approval_status": "approved", "approved_insights": [insights[0]]})
        self.assertNotIn(transcript_secret, json.dumps(ev.details))
