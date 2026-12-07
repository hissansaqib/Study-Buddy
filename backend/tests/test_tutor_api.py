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

from app.api.tutor import (
    explain_concept,
    generate_lecture,
    get_conversation_messages,
    get_conversations,
    get_saved_lectures,
    post_conversation,
    post_conversation_message,
    post_conversation_summary,
)
from app.db.session import create_sqlite_engine
from app.models.ai_tutor import GeneratedLecture, TopicConversationSummary, TopicMessage
from app.models.curriculum import Topic
from app.models.student import Student
from app.repositories.student_repo import create_local_student
from app.schemas.tutor import (
    ChatMessageCreateRequest,
    ConversationCreateRequest,
    LectureGenerateRequest,
    TutorExplainRequest,
)
from app.services.ai_admission import ai_admission
from app.services.curriculum_seed import seed_representative_curriculum
from app.services.llm_provider import (
    LLMAvailabilityStatus,
    LLMConnectionError,
    LLMRequest,
    LLMResponse,
    LLMTimeoutError,
)
from app.services.tutor_persistence import create_conversation, list_summaries
from app.storage_paths import resolve_storage_paths


class _MockTutorProvider:
    def __init__(self, outcome) -> None:
        self.outcome = outcome

    def is_available(self) -> bool:
        return True

    def check_status(self) -> LLMAvailabilityStatus:
        return LLMAvailabilityStatus("ready", True, True, "ok")

    def generate(self, request: LLMRequest) -> LLMResponse:
        if isinstance(self.outcome, Exception):
            raise self.outcome
        text = self.outcome(request) if callable(self.outcome) else self.outcome
        return LLMResponse(
            text=text,
            model="qwen2.5-coder:7b",
            provider="ollama",
            finish_status="stop",
            duration_ms=25,
        )


def _ai_json(task_family: str, template_id: str, summary_text: str, items: list[str] | None = None) -> str:
    return json.dumps({
        "task_family": task_family,
        "validation_status": "valid",
        "provenance": {
            "task_family": task_family,
            "template_id": template_id,
            "template_version": 1,
            "model": "fake-cloud-model",
            "provider": "fake-cloud",
            "generated_at": "2020-01-01T00:00:00Z",
        },
        "summary_text": summary_text,
        "structured_items": items or [],
    })


class TutorApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self.temp_dir.name)
        self.paths = resolve_storage_paths({"LOCALAPPDATA": str(self.root)})
        self.paths.db_path.parent.mkdir(parents=True, exist_ok=True)

        backend_dir = Path(__file__).resolve().parents[1]
        cfg = Config(str(backend_dir / "alembic.ini"))
        cfg.set_main_option("script_location", str(backend_dir / "alembic"))
        cfg.set_main_option("sqlalchemy.url", self.paths.database_url)
        command.upgrade(cfg, "head")

        self.engine = create_sqlite_engine(self.paths.database_url)
        self.Session = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)
        with self.Session() as db:
            self.student_id = create_local_student(db, "Tutor API Learner").id
            seed_representative_curriculum(db)

    def tearDown(self) -> None:
        self.engine.dispose()
        self.temp_dir.cleanup()

    def test_01_explain_concept_provenance_privacy_and_missing_refs(self) -> None:
        logging.getLogger("study_buddy.ai_diagnostics").disabled = False
        secret_q = "SECRET_QUESTION_TEXT"
        secret_a = "SECRET_ANSWER_TEXT"
        provider = _MockTutorProvider(_ai_json("concept_explanation", "tutor_explain", secret_a, ["Point 1"]))

        with self.Session() as db:
            with self.assertLogs("study_buddy.ai_diagnostics", level=logging.INFO) as cm:
                res = explain_concept(
                    TutorExplainRequest(
                        topic_slug="cpp-variables-and-types",
                        concept_slug="concept-variables-and-data-types",
                        question=secret_q,
                    ),
                    db=db,
                    provider=provider,
                )
            self.assertEqual(res.summary_text, secret_a)
            self.assertEqual(res.provenance.provider, "ollama")
            self.assertEqual(res.provenance.model, "qwen2.5-coder:7b")
            self.assertEqual(res.provenance.template_version, 1)
            self.assertEqual(db.execute(select(func.count(TopicMessage.id))).scalar_one(), 0)

            joined = "\n".join(cm.output)
            self.assertNotIn(secret_q, joined)
            self.assertNotIn(secret_a, joined)

            with self.assertRaises(HTTPException) as ctx1:
                explain_concept(
                    TutorExplainRequest(topic_slug="missing-topic", question="hi"),
                    db=db,
                    provider=provider,
                )
            self.assertEqual(ctx1.exception.status_code, 404)

            with self.assertRaises(HTTPException) as ctx2:
                explain_concept(
                    TutorExplainRequest(
                        topic_slug="cpp-variables-and-types",
                        concept_slug="missing-concept",
                        question="hi",
                    ),
                    db=db,
                    provider=provider,
                )
            self.assertEqual(ctx2.exception.status_code, 404)

    def test_02_lectures_persistence_multiple_versions_and_invalid_rejection(self) -> None:
        valid_p = _MockTutorProvider(
            _ai_json(
                "lecture_generation",
                "lecture_generate",
                "Variables lecture summary.",
                ["Explanation", "Examples", "Common mistakes", "Summary"],
            )
        )
        invalid_p = _MockTutorProvider(
            _ai_json("lecture_generation", "lecture_generate", "Incomplete", ["Only one"])
        )

        with self.Session() as db:
            l1 = generate_lecture(
                LectureGenerateRequest(topic_slug="cpp-variables-and-types", difficulty_level="beginner"),
                db=db,
                provider=valid_p,
            )
            l2 = generate_lecture(
                LectureGenerateRequest(topic_slug="cpp-variables-and-types", difficulty_level="beginner"),
                db=db,
                provider=valid_p,
            )
            self.assertNotEqual(l1.id, l2.id)
            self.assertEqual(l1.provenance.provider, "ollama")

            saved = get_saved_lectures(topic_slug="cpp-variables-and-types", difficulty_level="beginner", db=db)
            self.assertEqual(len(saved), 2)

            with self.assertRaises(HTTPException) as ctx:
                generate_lecture(
                    LectureGenerateRequest(topic_slug="cpp-variables-and-types", difficulty_level="beginner"),
                    db=db,
                    provider=invalid_p,
                )
            self.assertEqual(ctx.exception.status_code, 502)
            self.assertEqual(db.execute(select(func.count(GeneratedLecture.id))).scalar_one(), 2)

    def test_03_conversations_atomic_turns_cross_student_and_summaries(self) -> None:
        chat_p = _MockTutorProvider(_ai_json("conversation_response", "chat_reply", "Assistant reply"))
        sum_p = _MockTutorProvider(_ai_json("summary_revision", "chat_summarize", "Concise summary"))

        with self.Session() as db:
            conv = post_conversation(
                ConversationCreateRequest(topic_slug="python-variables-and-types", title="Python Vars Chat"),
                db=db,
            )
            convs = get_conversations(topic_slug="python-variables-and-types", limit=50, offset=0, db=db)
            self.assertEqual(len(convs), 1)

            turn = post_conversation_message(
                conv.id,
                ChatMessageCreateRequest(content="What is dynamic typing?"),
                db=db,
                provider=chat_p,
            )
            self.assertEqual(turn.user_message.role, "user")
            self.assertEqual(turn.assistant_message.role, "assistant")
            self.assertEqual(turn.assistant_message.provenance.provider, "ollama")

            # Failed generation must leave no partial user message
            for err, expected_status in [
                (LLMTimeoutError("t"), 504),
                (LLMConnectionError("c"), 503),
                ("not-json", 502),
            ]:
                with self.assertRaises(HTTPException) as ctx:
                    post_conversation_message(
                        conv.id,
                        ChatMessageCreateRequest(content="Will fail"),
                        db=db,
                        provider=_MockTutorProvider(err),
                    )
                self.assertEqual(ctx.exception.status_code, expected_status)

            msgs = get_conversation_messages(conv.id, limit=50, offset=0, db=db)
            self.assertEqual(len(msgs), 2)

            # Summaries: multiple preserved, invalid rejected
            s1 = post_conversation_summary(conv.id, db=db, provider=sum_p)
            s2 = post_conversation_summary(conv.id, db=db, provider=sum_p)
            self.assertNotEqual(s1.id, s2.id)
            self.assertEqual(len(list_summaries(db, student_id=self.student_id, conversation_id=conv.id)), 2)

            with self.assertRaises(HTTPException) as bad_sum:
                post_conversation_summary(conv.id, db=db, provider=_MockTutorProvider("bad"))
            self.assertEqual(bad_sum.exception.status_code, 502)
            self.assertEqual(db.execute(select(func.count(TopicConversationSummary.id))).scalar_one(), 2)
            self.assertEqual(len(get_conversation_messages(conv.id, limit=50, offset=0, db=db)), 2)

            # Cross-student isolation
            other = Student(display_name="Other Student")
            db.add(other)
            db.commit()
            topic = db.execute(select(Topic).where(Topic.slug == "python-variables-and-types")).scalar_one()
            other_conv = create_conversation(db, student_id=other.id, topic_id=topic.id, title="Other Chat")
            with self.assertRaises(HTTPException) as iso1:
                get_conversation_messages(other_conv.id, limit=50, offset=0, db=db)
            self.assertEqual(iso1.exception.status_code, 404)

            # Admission busy (503)
            with ai_admission.admit():
                with self.assertRaises(HTTPException) as busy:
                    explain_concept(
                        TutorExplainRequest(topic_slug="python-variables-and-types", question="hi"),
                        db=db,
                        provider=chat_p,
                    )
                self.assertEqual(busy.exception.status_code, 503)
                self.assertEqual(busy.exception.detail["error_code"], "busy")


if __name__ == "__main__":
    unittest.main()
