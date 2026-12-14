import asyncio
import json
import tempfile
import unittest
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.api.tutor import (
    post_check_prerequisites,
    post_conversation,
    post_conversation_message_stream,
    post_resolve_prerequisites,
)
from app.db.session import create_sqlite_engine, transaction_scope
from app.models.ai_tutor import TopicConversation
from app.models.curriculum import Subtopic, Topic
from app.models.learning_event import LearningEvent
from app.models.learning_profile import SubtopicMasteryRecord
from app.models.pdf_document import PdfDocument
from app.repositories.student_repo import create_local_student
from app.schemas.learning_event import LearningEventCreate
from app.schemas.tutor import (
    ChatMessageCreateRequest,
    ConversationCreateRequest,
    PrerequisiteCheckRequest,
    PrerequisiteResolveRequest,
)
from app.services.curriculum_seed import seed_representative_curriculum
from app.services.learning_event_service import record_learning_event
from app.services.llm_provider import LLMChatRequest, LLMProvider, LLMRequest, LLMResponse
from app.storage_paths import resolve_storage_paths


class _CapturingStreamProvider(LLMProvider):
    def __init__(self) -> None:
        self.last_system_prompt: str = ""

    def is_available(self) -> bool:
        return True

    def generate(self, request: LLMRequest) -> LLMResponse:
        return LLMResponse(
            text="{}",
            model="qwen2.5-coder:3b",
            provider="ollama",
            finish_status="stop",
            duration_ms=10,
        )

    def chat_stream(self, request: LLMChatRequest):
        for msg in request.messages:
            if msg.role == "system":
                self.last_system_prompt = msg.content
                break
        yield "Here is your tailored explanation."


async def _drain_stream(resp) -> str:
    parts: list[str] = []
    async for chunk in resp.body_iterator:
        parts.append(chunk.decode("utf-8") if isinstance(chunk, bytes) else chunk)
    return "".join(parts)


class PrerequisitePopupTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self.temp_dir.name)
        self.paths = resolve_storage_paths({"LOCALAPPDATA": str(self.root)})
        self.paths.db_path.parent.mkdir(parents=True, exist_ok=True)

        backend_dir = Path(__file__).resolve().parents[1]
        self.alembic_cfg = Config(str(backend_dir / "alembic.ini"))
        self.alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
        self.alembic_cfg.set_main_option("sqlalchemy.url", self.paths.database_url)
        command.upgrade(self.alembic_cfg, "head")

        self.engine = create_sqlite_engine(self.paths.database_url)
        self.Session = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)

        with self.Session() as db:
            self.student = create_local_student(db, "Prereq Learner")
            seed_representative_curriculum(db)
            self.student_id = self.student.id

    def tearDown(self) -> None:
        self.engine.dispose()
        self.temp_dir.cleanup()

    def test_01_unmet_detection_no_repeat_after_resolve_and_pdf_exclusion(self) -> None:
        with self.Session() as db:
            # 1. New message about Python recursion/functions -> python-loops unmet
            check1 = post_check_prerequisites(
                PrerequisiteCheckRequest(
                    message="Teach me Python recursion and closures",
                    language_slug="python",
                ),
                db=db,
            )
            self.assertTrue(check1.should_prompt)
            self.assertIsNotNone(check1.target_topic)
            assert check1.target_topic is not None
            self.assertEqual(check1.target_topic.slug, "python-functions")
            self.assertEqual([m.slug for m in check1.missing_prerequisites], ["python-loops"])

            # 2. Conversation already studying a different topic (python-variables-and-types), resolve prereqs -> no repeat prompt
            conv = post_conversation(
                ConversationCreateRequest(
                    topic_slug="python-variables-and-types",
                    language_slug="python",
                    title="Variables",
                ),
                db=db,
            )
            resolved = post_resolve_prerequisites(
                PrerequisiteResolveRequest(
                    conversation_id=conv.id,
                    target_topic_slug="python-functions",
                    prerequisite_topic_slugs=["python-loops"],
                    action="skip",
                ),
                db=db,
            )
            self.assertEqual(resolved.resolved_prerequisites, ["python-loops"])
            self.assertIsNone(resolved.prompt_instruction)
            # "skip" grants zero mastery credit
            self.assertEqual(db.execute(select(func.count(LearningEvent.id))).scalar_one(), 0)
            self.assertEqual(db.execute(select(func.count(SubtopicMasteryRecord.id))).scalar_one(), 0)

            # Subsequent check on same conversation must NOT re-prompt
            check2 = post_check_prerequisites(
                PrerequisiteCheckRequest(
                    message="Teach me Python recursion",
                    language_slug="python",
                    conversation_id=conv.id,
                ),
                db=db,
            )
            self.assertFalse(check2.should_prompt)

            # 3. Conversation already actively studying python-functions must NOT prompt
            same_conv = post_conversation(
                ConversationCreateRequest(
                    topic_slug="python-functions",
                    language_slug="python",
                    title="Python Functions",
                ),
                db=db,
            )
            check_same = post_check_prerequisites(
                PrerequisiteCheckRequest(
                    message="Explain Python recursion",
                    language_slug="python",
                    conversation_id=same_conv.id,
                ),
                db=db,
            )
            self.assertFalse(check_same.should_prompt)

            # 4. PDF-linked conversation is ALWAYS excluded from prerequisite popup
            with transaction_scope(db):
                pdf_doc = PdfDocument(
                    student_id=self.student_id,
                    title="Algorithms Notes",
                    original_filename="algo.pdf",
                    stored_relpath="pdfs/algo.pdf",
                    file_size_bytes=1024,
                    sha256_hex="a" * 64,
                    page_count=2,
                    extracted_text_chars=500,
                    summary_status="ready",
                )
                db.add(pdf_doc)
                db.flush()
                pdf_conv = TopicConversation(
                    student_id=self.student_id,
                    topic_id=None,
                    pdf_document_id=pdf_doc.id,
                    title="PDF: Algorithms Notes",
                    custom_topic_title="Algorithms Notes",
                    language_slug="python",
                )
                db.add(pdf_conv)
                db.flush()

            check_pdf = post_check_prerequisites(
                PrerequisiteCheckRequest(
                    message="Explain Python recursion",
                    language_slug="python",
                    conversation_id=pdf_conv.id,
                ),
                db=db,
            )
            self.assertFalse(check_pdf.should_prompt)

    def test_02_cross_language_45_percent_exemption_suppresses_popup(self) -> None:
        with self.Session() as db:
            py_loops = db.execute(select(Topic).where(Topic.slug == "python-loops")).scalar_one()
            py_for = db.execute(select(Subtopic).where(Subtopic.slug == "py-for-loops-range")).scalar_one()

            # Build 48% mastery on py-for-loops-range (30 theory + 7.5 beginner MCQ + 10.5 intermediate MCQ = 48.0%)
            for i in range(3):
                record_learning_event(
                    db,
                    LearningEventCreate(
                        event_type="tutor.subtopic.studied",
                        idempotency_key=f"cl-study-{i}",
                        source_module="tutor",
                        evidence_origin="system_derived",
                        topic_id=py_loops.id,
                        subtopic_id=py_for.id,
                        language_slug="python",
                        outcome_status="studied",
                        details={"turn": i},
                    ),
                )
            for idx, tier in enumerate(["beginner", "intermediate"]):
                record_learning_event(
                    db,
                    LearningEventCreate(
                        event_type="assessment.mcq.attempted",
                        idempotency_key=f"cl-mcq-{idx}",
                        source_module="assessments",
                        evidence_origin="direct_attempt",
                        topic_id=py_loops.id,
                        subtopic_id=py_for.id,
                        language_slug="python",
                        outcome_status="correct",
                        details={"difficulty_level": tier, "is_correct": True},
                    ),
                )

            # Now ask about C++ functions (mandatory prereq cpp-loops shares concept-loops-and-iteration!)
            check_cpp = post_check_prerequisites(
                PrerequisiteCheckRequest(
                    message="Teach me C++ functions and pass by reference",
                    language_slug="cpp",
                ),
                db=db,
            )
            self.assertFalse(check_cpp.should_prompt)
            self.assertEqual(check_cpp.missing_prerequisites, [])
            self.assertEqual(len(check_cpp.satisfied_via_cross_language), 1)
            sat = check_cpp.satisfied_via_cross_language[0]
            self.assertEqual(sat.slug, "cpp-loops")
            self.assertEqual(sat.source_language, "python")
            self.assertGreaterEqual(sat.source_percent, 45.0)

    def test_03_already_know_grants_15_percent_and_teach_actions_inject_stream_prompt(self) -> None:
        with self.Session() as db:
            conv = post_conversation(
                ConversationCreateRequest(
                    topic_slug="python-variables-and-types",
                    language_slug="python",
                    title="Getting Started",
                ),
                db=db,
            )

            # 1. "already_know" grants 15% self_declared theory credit on python-loops
            res_know = post_resolve_prerequisites(
                PrerequisiteResolveRequest(
                    conversation_id=conv.id,
                    target_topic_slug="python-functions",
                    prerequisite_topic_slugs=["python-loops"],
                    action="already_know",
                ),
                db=db,
            )
            self.assertIsNone(res_know.prompt_instruction)
            self.assertEqual(len(res_know.updated_topic_mastery), 1)
            self.assertEqual(res_know.updated_topic_mastery[0].topic_slug, "python-loops")
            self.assertEqual(res_know.updated_topic_mastery[0].mastery_percent, 15.0)

            py_loops = db.execute(select(Topic).where(Topic.slug == "python-loops")).scalar_one()
            loop_subs = list(
                db.execute(select(Subtopic).where(Subtopic.topic_id == py_loops.id)).scalars()
            )
            mastery_recs = list(
                db.execute(
                    select(SubtopicMasteryRecord).where(
                        SubtopicMasteryRecord.student_id == self.student_id,
                        SubtopicMasteryRecord.subtopic_id.in_([s.id for s in loop_subs]),
                    )
                ).scalars()
            )
            self.assertEqual(len(mastery_recs), len(loop_subs))
            self.assertTrue(all(r.theory_score == 15.0 and r.theory_source == "self_declared" for r in mastery_recs))

            # Because python-loops is now >= 15%, even a fresh conversation no longer prompts for it
            check_after = post_check_prerequisites(
                PrerequisiteCheckRequest(
                    message="Teach me Python recursion",
                    language_slug="python",
                ),
                db=db,
            )
            self.assertFalse(check_after.should_prompt)

            # 2. "teach_brief" and "teach_detailed" return instructions and stream injects into system prompt
            conv2 = post_conversation(
                ConversationCreateRequest(
                    topic_slug="cpp-variables-and-types",
                    language_slug="cpp",
                    title="C++ Study",
                ),
                db=db,
            )
            res_brief = post_resolve_prerequisites(
                PrerequisiteResolveRequest(
                    conversation_id=conv2.id,
                    target_topic_slug="cpp-functions",
                    prerequisite_topic_slugs=["cpp-loops"],
                    action="teach_brief",
                ),
                db=db,
            )
            self.assertIsNotNone(res_brief.prompt_instruction)
            assert res_brief.prompt_instruction is not None
            self.assertIn("refresher", res_brief.prompt_instruction.lower())

            res_detailed = post_resolve_prerequisites(
                PrerequisiteResolveRequest(
                    conversation_id=conv2.id,
                    target_topic_slug="cpp-functions",
                    prerequisite_topic_slugs=["cpp-loops"],
                    action="teach_detailed",
                ),
                db=db,
            )
            self.assertIsNotNone(res_detailed.prompt_instruction)
            assert res_detailed.prompt_instruction is not None
            self.assertIn("step-by-step", res_detailed.prompt_instruction.lower())

            provider = _CapturingStreamProvider()
            stream_resp = post_conversation_message_stream(
                conv2.id,
                ChatMessageCreateRequest(
                    content="Explain C++ pass by reference",
                    prerequisite_instruction=res_brief.prompt_instruction,
                ),
                db=db,
                provider=provider,
            )
            sse_text = asyncio.run(_drain_stream(stream_resp))
            self.assertIn("Here is your tailored explanation.", sse_text)
            self.assertIn(res_brief.prompt_instruction, provider.last_system_prompt)


if __name__ == "__main__":
    unittest.main()
