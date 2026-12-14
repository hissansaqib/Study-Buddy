import asyncio
from datetime import datetime, timedelta, timezone
import json
import logging
import tempfile
import unittest
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.api.temp_chat import temp_chat_reply_stream
from app.api.tutor import (
    post_conversation,
    post_conversation_message_continue_stream,
    post_conversation_message_stream,
    remove_conversation,
)
from app.db.session import create_sqlite_engine, transaction_scope
from app.models.ai_tutor import TopicConversation, TopicConversationSummary, TopicMessage
from app.models.learning_event import LearningEvent
from app.models.student import Student
from app.repositories.student_repo import create_local_student
from app.schemas.temp_chat import TempChatReplyRequest, TempChatTurn
from app.schemas.tutor import (
    ChatMessageContinueRequest,
    ChatMessageCreateRequest,
    ConversationCreateRequest,
)
from app.services.ai_admission import ai_admission
from app.services.curriculum_seed import seed_representative_curriculum
from app.services.llm_provider import (
    LLMChatRequest,
    LLMConnectionError,
    LLMRequest,
    LLMResponse,
    LLMAvailabilityStatus,
)
from app.storage_paths import resolve_storage_paths


class _MockStreamingProvider:
    provider_name = "ollama"
    default_model = "qwen2.5-coder:3b"

    def __init__(self, *, chunks: list[str] | None = None, fail_after: int | None = None) -> None:
        self.chunks = chunks if chunks is not None else ["Loops ", "repeat ", "work."]
        self.fail_after = fail_after
        self.requests: list[LLMChatRequest] = []

    def check_status(self) -> LLMAvailabilityStatus:
        return LLMAvailabilityStatus("ready", True, True, "ready")

    def is_available(self) -> bool:
        return True

    def generate(self, request: LLMRequest) -> LLMResponse:
        return LLMResponse("{}", self.default_model, self.provider_name, "stop")

    def chat(self, request: LLMChatRequest) -> LLMResponse:
        self.requests.append(request)
        return LLMResponse("".join(self.chunks), self.default_model, self.provider_name, "stop")

    def chat_stream(self, request: LLMChatRequest):
        self.requests.append(request)
        for idx, chunk in enumerate(self.chunks):
            if self.fail_after is not None and idx >= self.fail_after:
                raise LLMConnectionError("Local LLM runtime is unreachable.")
            yield chunk


def _collect_sse_events(streaming_response) -> list[dict]:
    async def _drain() -> list[str]:
        parts: list[str] = []
        async for item in streaming_response.body_iterator:
            parts.append(item.decode("utf-8") if isinstance(item, (bytes, bytearray)) else str(item))
        return parts

    raw_chunks = asyncio.run(_drain())
    events: list[dict] = []
    for raw in "".join(raw_chunks).split("\n\n"):
        line = raw.strip()
        if line.startswith("data: "):
            events.append(json.loads(line[len("data: "):]))
    return events


class ChatStreamingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self.temp_dir.name)
        self.paths = resolve_storage_paths({"LOCALAPPDATA": str(self.root)})
        self.paths.db_path.parent.mkdir(parents=True, exist_ok=True)

        backend_dir = Path(__file__).resolve().parents[1]
        alembic_cfg = Config(str(backend_dir / "alembic.ini"))
        alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
        alembic_cfg.set_main_option("sqlalchemy.url", self.paths.database_url)
        command.upgrade(alembic_cfg, "head")

        self.engine = create_sqlite_engine(self.paths.database_url)
        self.Session = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)
        with self.Session() as db:
            self.student = create_local_student(db, "Stream Learner")
            seed_representative_curriculum(db)

    def tearDown(self) -> None:
        self.engine.dispose()
        self.temp_dir.cleanup()

    def test_tutor_stream_persists_user_passes_last_16_turns_and_persists_assistant(self) -> None:
        provider = _MockStreamingProvider(chunks=["First ", "second ", "token."])
        with self.Session() as db:
            conv = post_conversation(
                ConversationCreateRequest(topic_slug="python-variables-and-types", title="Loop Practice"),
                db=db,
                provider=provider,  # type: ignore[arg-type]
            )
            # Seed 18 prior messages with distinct timestamps (last 15 + new user message = 16 turns)
            base_ts = datetime(2026, 12, 1, tzinfo=timezone.utc)
            with transaction_scope(db):
                for i in range(18):
                    role = "user" if i % 2 == 0 else "assistant"
                    db.add(
                        TopicMessage(
                            conversation_id=conv.id,
                            role=role,
                            content=f"prior-{i}",
                            created_at=base_ts + timedelta(seconds=i),
                        )
                    )

            resp = post_conversation_message_stream(
                conv.id,
                ChatMessageCreateRequest(content="now explain in detail"),
                db=db,
                provider=provider,  # type: ignore[arg-type]
            )
            events = _collect_sse_events(resp)

            self.assertEqual([e["type"] for e in events], ["token", "token", "token", "done"])
            self.assertEqual("".join(e["text"] for e in events if e["type"] == "token"), "First second token.")
            self.assertEqual(events[-1]["conversation_id"], conv.id)
            self.assertEqual(ai_admission.active_count, 0)

            # Verify 1 system prompt + 16 most recent messages (prior-3..prior-17 + new user message)
            sent_msgs = provider.requests[0].messages
            self.assertEqual(len(sent_msgs), 17)
            self.assertEqual(sent_msgs[0].role, "system")
            self.assertEqual(sent_msgs[1].content, "prior-3")
            self.assertEqual(sent_msgs[-1].role, "user")
            self.assertEqual(sent_msgs[-1].content, "now explain in detail")

            # Verify both user and assistant messages are persisted in SQLite
            saved = db.execute(
                select(TopicMessage)
                .where(TopicMessage.conversation_id == conv.id)
                .order_by(TopicMessage.created_at.asc(), TopicMessage.id.asc())
            ).scalars().all()
            self.assertEqual(len(saved), 20)
            self.assertEqual(saved[-2].role, "user")
            self.assertEqual(saved[-2].content, "now explain in detail")
            self.assertEqual(saved[-1].role, "assistant")
            self.assertEqual(saved[-1].content, "First second token.")
            self.assertIsNotNone(saved[-1].provenance_json)

    def test_tutor_stream_error_and_abort_release_admission_slot(self) -> None:
        # 1. Provider error mid-stream emits error event and releases slot
        failing_provider = _MockStreamingProvider(chunks=["partial ", "ignored"], fail_after=1)
        with self.Session() as db:
            conv = post_conversation(
                ConversationCreateRequest(custom_topic_title="Recursion", language_slug="python"),
                db=db,
                provider=failing_provider,  # type: ignore[arg-type]
            )
            resp = post_conversation_message_stream(
                conv.id,
                ChatMessageCreateRequest(content="explain base case"),
                db=db,
                provider=failing_provider,  # type: ignore[arg-type]
            )
            events = _collect_sse_events(resp)
            self.assertEqual([e["type"] for e in events], ["token", "error"])
            self.assertEqual(events[1]["error_code"], "runtime_unavailable")
            self.assertEqual(ai_admission.active_count, 0)

        # 2. Early consumer abort (GeneratorExit) releases slot
        ok_provider = _MockStreamingProvider(chunks=["tok1", "tok2", "tok3"])
        with self.Session() as db:
            resp = post_conversation_message_stream(
                conv.id,
                ChatMessageCreateRequest(content="second question"),
                db=db,
                provider=ok_provider,  # type: ignore[arg-type]
            )
            self.assertEqual(ai_admission.active_count, 1)

            async def _read_one_and_abort() -> None:
                agen = resp.body_iterator.__aiter__()
                first = await agen.__anext__()
                self.assertIn("tok1", first.decode("utf-8") if isinstance(first, bytes) else first)
                await resp.body_iterator.aclose()

            asyncio.run(_read_one_and_abort())
            self.assertEqual(ai_admission.active_count, 0)

        # 3. Busy admission returns HTTP 503 before streaming
        with ai_admission.admit():
            with self.Session() as db:
                with self.assertRaises(HTTPException) as ctx:
                    post_conversation_message_stream(
                        conv.id,
                        ChatMessageCreateRequest(content="blocked"),
                        db=db,
                        provider=ok_provider,  # type: ignore[arg-type]
                    )
                self.assertEqual(ctx.exception.status_code, 503)
        self.assertEqual(ai_admission.active_count, 0)

    def test_temp_chat_stream_zero_persistence_zero_logs_and_slot_release(self) -> None:
        provider = _MockStreamingProvider(chunks=["Ephemeral ", "reply."])
        secret = "TEMP_SECRET_NEVER_LOG_7731"
        captured_logs: list[str] = []

        class _CaptureHandler(logging.Handler):
            def emit(self, record: logging.LogRecord) -> None:
                captured_logs.append(self.format(record))

        handler = _CaptureHandler()
        root_logger = logging.getLogger()
        root_logger.addHandler(handler)
        try:
            with self.Session() as db:
                history = [
                    TempChatTurn(role="user" if i % 2 == 0 else "assistant", content=f"turn-{i}")
                    for i in range(18)
                ]
                resp = temp_chat_reply_stream(
                    TempChatReplyRequest(
                        message=secret,
                        history=history,
                        language_slug="python",
                    ),
                    db=db,
                    provider=provider,  # type: ignore[arg-type]
                )
                events = _collect_sse_events(resp)
                self.assertEqual([e["type"] for e in events], ["token", "token", "done"])
                self.assertEqual(ai_admission.active_count, 0)

                # System prompt + last 16 history turns (turn-2..turn-17) + current user message = 18
                sent_msgs = provider.requests[0].messages
                self.assertEqual(len(sent_msgs), 18)
                self.assertEqual(sent_msgs[0].role, "system")
                self.assertEqual(sent_msgs[1].content, "turn-2")
                self.assertEqual(sent_msgs[-1].content, secret)

                # Zero SQLite persistence
                self.assertEqual(db.execute(select(func.count()).select_from(TopicConversation)).scalar_one(), 0)
                self.assertEqual(db.execute(select(func.count()).select_from(TopicMessage)).scalar_one(), 0)
                self.assertEqual(db.execute(select(func.count()).select_from(LearningEvent)).scalar_one(), 0)
        finally:
            root_logger.removeHandler(handler)

        self.assertFalse(any(secret in line for line in captured_logs))
        self.assertFalse(any("ai.temp_chat" in line for line in captured_logs))

    def test_delete_conversation_ownership_and_cleanup(self) -> None:
        provider = _MockStreamingProvider(chunks=["Reply"])
        with self.Session() as db:
            conv = post_conversation(
                ConversationCreateRequest(custom_topic_title="Pointers", language_slug="cpp"),
                db=db,
                provider=provider,  # type: ignore[arg-type]
            )
            with transaction_scope(db):
                db.add(TopicMessage(conversation_id=conv.id, role="user", content="explain pointers"))
                db.add(
                    TopicConversationSummary(
                        conversation_id=conv.id,
                        summary_text="Summary",
                        provenance_json="{}",
                    )
                )

            # Deleting non-existent conversation returns 404
            with self.assertRaises(HTTPException) as missing_ctx:
                remove_conversation("non-existent-id", db=db)
            self.assertEqual(missing_ctx.exception.status_code, 404)

            # Deleting owned conversation removes conversation, messages, and summaries cleanly
            res = remove_conversation(conv.id, db=db)
            self.assertEqual(res, {"deleted": True})
            self.assertEqual(db.execute(select(func.count()).select_from(TopicConversation)).scalar_one(), 0)
            self.assertEqual(db.execute(select(func.count()).select_from(TopicMessage)).scalar_one(), 0)
            self.assertEqual(db.execute(select(func.count()).select_from(TopicConversationSummary)).scalar_one(), 0)

            # Second delete returns 404
            with self.assertRaises(HTTPException) as deleted_ctx:
                remove_conversation(conv.id, db=db)
            self.assertEqual(deleted_ctx.exception.status_code, 404)

            # Another student's conversation cannot be deleted by active student
            with transaction_scope(db):
                other = Student(display_name="Other", is_active=False)
                db.add(other)
                db.flush()
                other_conv = TopicConversation(
                    student_id=other.id,
                    title="Other chat",
                    custom_topic_title="Other",
                    language_slug="python",
                )
                db.add(other_conv)
                db.flush()
                other_id = other_conv.id

            with self.assertRaises(HTTPException) as other_ctx:
                remove_conversation(other_id, db=db)
            self.assertEqual(other_ctx.exception.status_code, 404)

    def test_stream_client_disconnect_aborts_upstream_and_releases_admission(self) -> None:
        import time

        aborted = [False]

        class _SlowAbortableProvider:
            provider_name = "ollama"
            default_model = "qwen2.5-coder:3b"

            def chat_stream(self, request: LLMChatRequest):
                def _abort() -> None:
                    aborted[0] = True

                if request.register_abort is not None:
                    request.register_abort(_abort)
                yield "First "
                for _ in range(40):
                    if aborted[0] or (request.cancel_check and request.cancel_check()):
                        return
                    time.sleep(0.05)
                yield "Should never reach"

        class _DisconnectingRequest:
            def __init__(self) -> None:
                self.calls = 0

            async def is_disconnected(self) -> bool:
                self.calls += 1
                return self.calls >= 3

        provider = _SlowAbortableProvider()
        with self.Session() as db:
            conv = post_conversation(
                ConversationCreateRequest(custom_topic_title="Disconnect Test", language_slug="cpp"),
                db=db,
                provider=provider,  # type: ignore[arg-type]
            )
            req_obj = _DisconnectingRequest()
            resp = post_conversation_message_stream(
                conv.id,
                ChatMessageCreateRequest(content="explain cpp"),
                request=req_obj,  # type: ignore[arg-type]
                db=db,
                provider=provider,  # type: ignore[arg-type]
            )
            events = _collect_sse_events(resp)
            self.assertTrue(aborted[0])
            self.assertEqual(ai_admission.active_count, 0)
            self.assertEqual([e["type"] for e in events], ["token"])

    def test_stream_runaway_output_guard_stops_cleanly_and_emits_done(self) -> None:
        block = "This sentence repeats endlessly without stopping in local 3b inference. "
        provider = _MockStreamingProvider(chunks=[block, block, block, block, block])
        with self.Session() as db:
            conv = post_conversation(
                ConversationCreateRequest(custom_topic_title="Loop Guard Test", language_slug="cpp"),
                db=db,
                provider=provider,  # type: ignore[arg-type]
            )
            resp = post_conversation_message_stream(
                conv.id,
                ChatMessageCreateRequest(content="explain basics of cpp"),
                db=db,
                provider=provider,  # type: ignore[arg-type]
            )
            events = _collect_sse_events(resp)
            types = [e["type"] for e in events]
            self.assertEqual(types[-1], "done")
            # Stopped at 3rd repeated block instead of streaming all 5
            token_events = [e for e in events if e["type"] == "token"]
            self.assertEqual(len(token_events), 3)
            self.assertEqual(ai_admission.active_count, 0)

    def test_done_reason_length_continue_endpoint_and_rolling_summary_retention(self) -> None:
        class _ReasonProvider:
            provider_name = "ollama"
            default_model = "qwen2.5-coder:3b"

            def __init__(self, chunks: list[str], reason: str) -> None:
                self.chunks = chunks
                self.reason = reason
                self.requests: list[LLMChatRequest] = []

            def chat_stream(self, request: LLMChatRequest):
                self.requests.append(request)
                for c in self.chunks:
                    yield c
                if request.on_done_reason is not None:
                    request.on_done_reason(self.reason)

        with self.Session() as db:
            # 1. done_reason="length" -> truncated=True in SSE done
            long_prov = _ReasonProvider(chunks=["First part of C++ explanation."], reason="length")
            conv = post_conversation(
                ConversationCreateRequest(custom_topic_title="C++ Loops", language_slug="cpp"),
                db=db,
                provider=long_prov,  # type: ignore[arg-type]
            )
            resp1 = post_conversation_message_stream(
                conv.id,
                ChatMessageCreateRequest(content="Explain C++ loops in detail"),
                db=db,
                provider=long_prov,  # type: ignore[arg-type]
            )
            events1 = _collect_sse_events(resp1)
            done1 = events1[-1]
            self.assertEqual(done1["type"], "done")
            self.assertEqual(done1["done_reason"], "length")
            self.assertTrue(done1["truncated"])
            msg_id = done1["assistant_message_id"]

            events_before_cont = db.execute(select(func.count()).select_from(LearningEvent)).scalar_one()

            # 2. In-place continuation appends cleanly, sets truncated=False, emits 0 extra study events
            cont_prov = _ReasonProvider(chunks=["Second part completing the explanation."], reason="stop")
            resp_cont = post_conversation_message_continue_stream(
                conv.id,
                ChatMessageContinueRequest(message_id=msg_id),
                db=db,
                provider=cont_prov,  # type: ignore[arg-type]
            )
            events_cont = _collect_sse_events(resp_cont)
            done_cont = events_cont[-1]
            self.assertEqual(done_cont["type"], "done")
            self.assertEqual(done_cont["done_reason"], "stop")
            self.assertFalse(done_cont["truncated"])
            self.assertEqual(done_cont["assistant_message_id"], msg_id)

            msgs = list(
                db.execute(
                    select(TopicMessage)
                    .where(TopicMessage.conversation_id == conv.id)
                    .order_by(TopicMessage.created_at.asc(), TopicMessage.id.asc())
                ).scalars()
            )
            self.assertEqual(len(msgs), 2)
            self.assertIn("First part of C++ explanation.", msgs[1].content)
            self.assertIn("Second part completing the explanation.", msgs[1].content)

            events_after_cont = db.execute(select(func.count()).select_from(LearningEvent)).scalar_one()
            self.assertEqual(events_after_cont, events_before_cont)

            # 3. Ownership / non-latest message rejected with 409
            with self.assertRaises(HTTPException) as conflict_ctx:
                post_conversation_message_continue_stream(
                    conv.id,
                    ChatMessageContinueRequest(message_id=msgs[0].id),  # user message, not latest assistant
                    db=db,
                    provider=cont_prov,  # type: ignore[arg-type]
                )
            self.assertEqual(conflict_ctx.exception.status_code, 409)

            # 4. Long-chat trimming injects deterministic rolling summary without blocking event: done
            with transaction_scope(db):
                for i in range(10):
                    db.add(
                        TopicMessage(
                            conversation_id=conv.id,
                            role="user" if i % 2 == 0 else "assistant",
                            content=f"Earlier turn {i}: " + ("detail " * 700),
                        )
                    )
            trim_prov = _ReasonProvider(chunks=["Final answer using earlier summary."], reason="stop")
            resp_trim = post_conversation_message_stream(
                conv.id,
                ChatMessageCreateRequest(content="Summarize what we covered earlier"),
                db=db,
                provider=trim_prov,  # type: ignore[arg-type]
            )
            events_trim = _collect_sse_events(resp_trim)
            self.assertEqual(events_trim[-1]["type"], "done")
            self.assertFalse(events_trim[-1]["truncated"])
            sent_system = trim_prov.requests[0].messages[0].content
            self.assertIn("Earlier Conversation Summary:", sent_system)
            summaries_count = db.execute(
                select(func.count()).select_from(TopicConversationSummary).where(TopicConversationSummary.conversation_id == conv.id)
            ).scalar_one()
            self.assertGreaterEqual(summaries_count, 1)


if __name__ == "__main__":
    unittest.main()
