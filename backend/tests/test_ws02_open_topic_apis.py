import json
import tempfile
import unittest
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.api.temp_chat import (
    temp_chat_approve_insights,
    temp_chat_extract_insights,
    temp_chat_reply,
)
from app.api.tutor import (
    detect_topic_preview,
    explain_concept,
    generate_lecture,
    get_conversations,
    get_saved_lectures,
    patch_conversation_title,
    post_confirm_conversation_concepts,
    post_conversation,
    post_conversation_message,
    post_conversation_summary,
)
from app.db.session import create_sqlite_engine
from app.models.ai_tutor import TopicConversation, TopicMessage
from app.models.curriculum import Concept, Topic
from app.models.learning_event import LearningEvent
from app.models.learning_profile import ConceptMasteryRecord, LearningProfile, RecurringMistakeRecord
from app.repositories.student_repo import create_local_student
from app.schemas.learning_event import LearningEventCreate
from app.schemas.temp_chat import (
    TempChatApproveInsightsRequest,
    TempChatExtractRequest,
    TempChatReplyRequest,
    TempChatTurn,
)
from app.schemas.tutor import (
    ChatMessageCreateRequest,
    ConversationConfirmConceptsRequest,
    ConversationCreateRequest,
    ConversationRenameRequest,
    LectureGenerateRequest,
    TopicDetectRequest,
    TutorExplainRequest,
)
from app.services.ai_context import assemble_ai_context, format_profile_context_for_prompt
from app.services.curriculum_seed import seed_representative_curriculum
from app.services.learning_event_service import record_learning_event
from app.services.llm_provider import (
    LLMAvailabilityStatus,
    LLMConnectionError,
    LLMRequest,
    LLMResponse,
    LLMTimeoutError,
)
from app.services.topic_detection import detect_topic_and_concepts, generate_auto_title
from app.storage_paths import resolve_storage_paths


class _FakeProvider:
    def __init__(self, responses: list[str] | None = None, exc: Exception | None = None) -> None:
        self.responses = list(responses or [])
        self.exc = exc
        self.requests: list[LLMRequest] = []

    def generate(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        if self.exc is not None:
            raise self.exc
        text = self.responses.pop(0) if self.responses else json.dumps(
            {
                "summary_text": "Here is a clear explanation.",
                "structured_items": [
                    "Explanation: Core idea",
                    "Examples: def f(): pass",
                    "Common Mistakes: Off-by-one",
                    "Summary: Key takeaway",
                ],
            }
        )
        return LLMResponse(
            text=text,
            model="qwen2.5-coder:7b",
            provider="ollama",
            finish_status="stop",
            duration_ms=10,
            eval_count=20,
        )

    def is_available(self) -> bool:
        return self.exc is None

    def check_status(self) -> LLMAvailabilityStatus:
        return LLMAvailabilityStatus(
            status_code="ready" if self.exc is None else "runtime_unavailable",
            runtime_available=self.exc is None,
            model_available=self.exc is None,
            message="ok",
        )


class WS02OpenTopicAPITests(unittest.TestCase):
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
            self.student = create_local_student(db, "WS02 Learner")
            seed_representative_curriculum(db)
            self.student_id = self.student.id

        self.provider = _FakeProvider()

    def tearDown(self) -> None:
        self.engine.dispose()
        self.temp_dir.cleanup()

    def test_01_topic_detection_canonical_and_open_topic_never_mutates_curriculum(self) -> None:
        with self.Session() as db:
            topics_before = db.execute(select(func.count(Topic.id))).scalar_one()
            concepts_before = db.execute(select(func.count(Concept.id))).scalar_one()

            canon = detect_topic_and_concepts(
                db,
                query="Python Variables & Types",
                language_slug="python",
            )
            self.assertIsNotNone(canon.matched_topic_id)
            self.assertEqual(canon.matched_topic_slug, "python-variables-and-types")
            self.assertIsNone(canon.custom_topic_title)
            self.assertEqual(canon.language_slug, "python")
            self.assertEqual(canon.detection_source, "deterministic")

            custom = detect_topic_and_concepts(
                db,
                query="Python asyncio event loops and coroutines",
            )
            self.assertIsNone(custom.matched_topic_id)
            self.assertIsNone(custom.matched_topic_slug)
            self.assertEqual(custom.custom_topic_title, "Python asyncio event loops and coroutines")
            self.assertEqual(custom.language_slug, "python")
            self.assertTrue(len(custom.custom_concept_labels) > 0)
            self.assertEqual(custom.auto_title, "Python asyncio event loops and coroutines")

            self.assertEqual(db.execute(select(func.count(Topic.id))).scalar_one(), topics_before)
            self.assertEqual(db.execute(select(func.count(Concept.id))).scalar_one(), concepts_before)

    def test_02_auto_titles_and_ai_fallback_on_unavailable_or_malformed(self) -> None:
        self.assertEqual(
            generate_auto_title(None, language_slug="cpp", prompt_text="Can you explain RAII smart pointers?"),
            "C++: RAII smart pointers",
        )
        self.assertEqual(generate_auto_title(None), "General Programming Chat")
        long_title = generate_auto_title("x" * 250)
        self.assertLessEqual(len(long_title), 200)

        with self.Session() as db:
            down_provider = _FakeProvider(exc=LLMConnectionError("Ollama down"))
            res_down = detect_topic_and_concepts(
                db,
                query="C++ unique_ptr ownership",
                provider=down_provider,
                use_ai=True,
            )
            self.assertEqual(res_down.detection_source, "deterministic")
            self.assertEqual(res_down.language_slug, "cpp")

            timeout_provider = _FakeProvider(exc=LLMTimeoutError("Timed out"))
            res_to = detect_topic_and_concepts(
                db,
                query="Python generators",
                provider=timeout_provider,
                use_ai=True,
            )
            self.assertEqual(res_to.detection_source, "deterministic")

            bad_json_provider = _FakeProvider(responses=["not-json"])
            res_bad = detect_topic_and_concepts(
                db,
                query="Python decorators",
                provider=bad_json_provider,
                use_ai=True,
            )
            self.assertEqual(res_bad.detection_source, "deterministic")

    def test_03_unconfirmed_suggestions_cannot_inflate_concept_mastery(self) -> None:
        with self.Session() as db:
            concept = db.execute(select(Concept).where(Concept.is_active.is_(True)).limit(1)).scalar_one()
            concept_slug = concept.slug
            concept_title = concept.title

            conv = post_conversation(
                ConversationCreateRequest(
                    custom_topic_title=f"Deep Dive into {concept_title}",
                    language_slug="python",
                ),
                db=db,
                provider=self.provider,
            )
            # Suggestion is returned separately, NOT confirmed
            self.assertEqual(conv.confirmed_concept_slugs, [])
            self.assertIn(concept_slug, conv.suggested_concept_slugs)

            # Event linked to open-topic conversation WITHOUT confirming concept_id
            status_ev, _ev = record_learning_event(
                db,
                LearningEventCreate(
                    event_type="assessment.mcq.attempted",
                    idempotency_key="ws02-unconfirmed-1",
                    source_module="tutor",
                    evidence_origin="direct_attempt",
                    language_slug="python",
                    topic_id=None,
                    concept_id=None,
                    outcome_status="correct",
                    details={"evaluation_method": "deterministic", "conversation_id": conv.id},
                ),
            )
            self.assertEqual(status_ev, "created")
            mastery_count = db.execute(
                select(func.count(ConceptMasteryRecord.id)).where(
                    ConceptMasteryRecord.student_id == self.student_id,
                    ConceptMasteryRecord.concept_id == concept.id,
                )
            ).scalar_one()
            self.assertEqual(mastery_count, 0)

            # Explicit confirmation succeeds
            confirmed = post_confirm_conversation_concepts(
                conv.id,
                ConversationConfirmConceptsRequest(concept_slugs=[concept_slug]),
                db=db,
            )
            self.assertEqual(confirmed.confirmed_concept_slugs, [concept_slug])

            # Unknown concept slug rejected with 404 without creating canonical concepts
            with self.assertRaises(HTTPException) as exc_ctx:
                post_confirm_conversation_concepts(
                    conv.id,
                    ConversationConfirmConceptsRequest(concept_slugs=["made-up-concept"]),
                    db=db,
                )
            self.assertEqual(exc_ctx.exception.status_code, 404)

    def test_04_open_topic_and_canonical_tutor_apis_search_rename_and_lectures(self) -> None:
        with self.Session() as db:
            # 1) Create open-topic conversation without user-supplied title (auto-title)
            open_conv = post_conversation(
                ConversationCreateRequest(prompt="How does Python asyncio work?", language_slug="python"),
                db=db,
                provider=self.provider,
            )
            self.assertIsNone(open_conv.topic_id)
            self.assertIn("Python", open_conv.title)

            # 2) Create canonical conversation (backwards-compatible payload)
            canon_conv = post_conversation(
                ConversationCreateRequest(topic_slug="cpp-variables-and-types", title="My C++ Types Chat"),
                db=db,
                provider=self.provider,
            )
            self.assertEqual(canon_conv.topic_slug, "cpp-variables-and-types")
            self.assertEqual(canon_conv.language_slug, "cpp")

            # 3) Search by q and language_slug
            found = get_conversations(topic_slug=None, q="asyncio", language_slug="python", limit=50, offset=0, db=db)
            self.assertEqual([c.id for c in found], [open_conv.id])

            # 4) Rename conversation
            renamed = patch_conversation_title(
                open_conv.id,
                ConversationRenameRequest(title="Asyncio Event Loop Notes"),
                db=db,
            )
            self.assertEqual(renamed.title, "Asyncio Event Loop Notes")

            # 5) Send message and summarize open-topic conversation
            self.provider.responses = [
                json.dumps({"summary_text": "Asyncio uses an event loop.", "structured_items": []}),
                json.dumps({"summary_text": "Summary: Event loop fundamentals.", "structured_items": ["asyncio"]}),
            ]
            turn = post_conversation_message(
                open_conv.id,
                ChatMessageCreateRequest(content="What is an event loop?"),
                db=db,
                provider=self.provider,
            )
            self.assertEqual(turn.assistant_message.content, "Asyncio uses an event loop.")

            summary = post_conversation_summary(open_conv.id, db=db, provider=self.provider)
            self.assertEqual(summary.summary_text, "Summary: Event loop fundamentals.")

            # 6) Generate lecture linked to open-topic conversation & retrieve by conversation_id
            self.provider.responses = [
                json.dumps(
                    {
                        "summary_text": "Asyncio lecture overview.",
                        "structured_items": [
                            "Explanation: Cooperative multitasking",
                            "Examples: async def main(): pass",
                            "Common Mistakes: Blocking calls",
                            "Summary: Use await for I/O",
                        ],
                    }
                )
            ]
            lec = generate_lecture(
                LectureGenerateRequest(conversation_id=open_conv.id, difficulty_level="intermediate"),
                db=db,
                provider=self.provider,
            )
            self.assertEqual(lec.conversation_id, open_conv.id)
            self.assertIsNone(lec.topic_id)

            lecs = get_saved_lectures(topic_slug=None, conversation_id=open_conv.id, difficulty_level=None, db=db)
            self.assertEqual([l.id for l in lecs], [lec.id])

            # 7) Open-topic /explain & /detect-topic preview
            self.provider.responses = [
                json.dumps({"summary_text": "Coroutines yield control.", "structured_items": ["async/await"]})
            ]
            exp = explain_concept(
                TutorExplainRequest(
                    custom_topic_title="Asyncio",
                    language_slug="python",
                    question="What is a coroutine?",
                ),
                db=db,
                provider=self.provider,
            )
            self.assertEqual(exp.summary_text, "Coroutines yield control.")

            det = detect_topic_preview(
                TopicDetectRequest(query="Python list comprehensions", language_slug="python"),
                db=db,
                provider=self.provider,
            )
            self.assertEqual(det.language_slug, "python")

    def test_05_profile_aware_context_preserves_theory_practice_and_language_separation(self) -> None:
        with self.Session() as db:
            concepts = list(
                db.execute(select(Concept).where(Concept.is_active.is_(True)).order_by(Concept.slug).limit(2)).scalars()
            )
            c_py, c_cpp = concepts[0], concepts[1]

            db.add(
                LearningProfile(
                    student_id=self.student_id,
                    overall_progress_pct=42.0,
                    theoretical_score=0.80,
                    practical_score=0.35,
                    confidence_level="medium",
                )
            )
            db.add(
                ConceptMasteryRecord(
                    student_id=self.student_id,
                    concept_id=c_py.id,
                    language_slug="python",
                    mastery_state="developing",
                    mastery_score=0.55,
                    confidence_score=0.6,
                    evidence_count=3,
                )
            )
            db.add(
                ConceptMasteryRecord(
                    student_id=self.student_id,
                    concept_id=c_cpp.id,
                    language_slug="cpp",
                    mastery_state="mastered",
                    mastery_score=0.95,
                    confidence_score=0.9,
                    evidence_count=8,
                )
            )
            db.add(
                RecurringMistakeRecord(
                    student_id=self.student_id,
                    concept_id=c_py.id,
                    language_slug="python",
                    mistake_key="py_off_by_one",
                    description="Range upper bound off by one",
                    occurrence_count=3,
                )
            )
            db.add(
                RecurringMistakeRecord(
                    student_id=self.student_id,
                    concept_id=c_cpp.id,
                    language_slug="cpp",
                    mistake_key="cpp_dangling_ref",
                    description="Returning reference to local",
                    occurrence_count=2,
                )
            )
            db.commit()

            ctx = assemble_ai_context(
                db,
                context_type="conversation_response",
                custom_topic_title="Python Loops Practice",
                language_slug="python",
                confirmed_concept_slugs=[c_py.slug],
                include_learning_profile=True,
            )
            self.assertIsNotNone(ctx.profile_summary)
            assert ctx.profile_summary is not None
            self.assertEqual(ctx.profile_summary.theoretical_score, 0.8)
            self.assertEqual(ctx.profile_summary.practical_score, 0.35)
            # Language separation: C++ mastery & C++ mistakes are excluded from Python scope
            self.assertEqual([m.concept_slug for m in ctx.profile_summary.concept_masteries], [c_py.slug])
            self.assertEqual([mk.mistake_key for mk in ctx.profile_summary.recurring_mistakes], ["py_off_by_one"])

            rendered = format_profile_context_for_prompt(ctx)
            self.assertIn("theoretical=0.80", rendered)
            self.assertIn("practical=0.35", rendered)
            self.assertIn("py_off_by_one", rendered)
            self.assertNotIn("cpp_dangling_ref", rendered)

    def test_06_temp_chat_accepts_topic_title_and_language_without_persisting_transcript(self) -> None:
        secret_text = "TEMP_CHAT_SECRET_TRANSCRIPT_SHOULD_NOT_PERSIST"
        self.provider.responses = [
            json.dumps({"summary_text": "Stateless reply about generators.", "structured_items": []}),
            json.dumps({"summary_text": "1 insight", "structured_items": ["Needs practice with yield"]}),
        ]

        with self.Session() as db:
            r_reply = temp_chat_reply(
                TempChatReplyRequest(
                    topic_title="Python Generators",
                    language_slug="python",
                    message=secret_text,
                    history=[],
                ),
                db=db,
                provider=self.provider,
            )
            self.assertEqual(r_reply.summary_text, "Stateless reply about generators.")
            self.assertIn("Python Generators", self.provider.requests[0].prompt)
            self.assertIn("python", self.provider.requests[0].prompt)

            r_ext = temp_chat_extract_insights(
                TempChatExtractRequest(
                    topic_title="Python Generators",
                    language_slug="python",
                    history=[TempChatTurn(role="user", content=secret_text)],
                ),
                db=db,
                provider=self.provider,
            )
            self.assertEqual(r_ext.structured_items, ["Needs practice with yield"])

            # Verify ZERO conversations, messages, or learning events persisted from reply/extract
            self.assertEqual(db.execute(select(func.count(TopicConversation.id))).scalar_one(), 0)
            self.assertEqual(db.execute(select(func.count(TopicMessage.id))).scalar_one(), 0)
            self.assertEqual(db.execute(select(func.count(LearningEvent.id))).scalar_one(), 0)

            # Explicit approval persists ONLY sanitized approved signal (no transcript, concept_id=None)
            ev = temp_chat_approve_insights(
                TempChatApproveInsightsRequest(
                    topic_title="Python Generators",
                    language_slug="python",
                    idempotency_key="ws02-temp-approve-1",
                    insights=["Needs practice with yield"],
                ),
                db=db,
            )
            self.assertEqual(ev.event_type, "tutor.temporary_chat.signal_approved")
            self.assertIsNone(ev.concept_id)
            self.assertEqual(ev.language_slug, "python")
            self.assertNotIn(secret_text, ev.model_dump_json())


if __name__ == "__main__":
    unittest.main()
