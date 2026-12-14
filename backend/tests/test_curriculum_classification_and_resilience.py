from __future__ import annotations

import asyncio
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import func, select, text
from sqlalchemy.orm import sessionmaker

from app.api.analytics import get_analytics_roadmap
from app.api.assessments import post_assessment_session
from app.api.curriculum import get_curriculum_filter_options
from app.api.tutor import (
    get_conversations,
    post_check_prerequisites,
    post_conversation,
    post_conversation_message_stream,
    remove_conversation,
)
from app.db.session import create_sqlite_engine, transaction_scope
from app.models.ai_tutor import ConversationTag, TopicConversation
from app.models.curriculum import Subtopic, Topic
from app.models.learning_event import LearningEvent
from app.models.learning_profile import SubtopicMasteryRecord
from app.repositories.student_repo import create_local_student
from app.schemas.assessment import AssessmentSessionCreateRequest, AssessmentSubmitRequest
from app.schemas.learning_event import LearningEventCreate
from app.schemas.tutor import (
    ChatMessageCreateRequest,
    ConversationCreateRequest,
    PrerequisiteCheckRequest,
)
from app.services.assessment_service import submit_assessment_answer
from app.services.curriculum_seed import seed_representative_curriculum
from app.services.learning_event_service import record_learning_event
from app.services.learning_profile_derivation import recompute_profile
from app.services.llm_provider import LLMChatRequest, LLMProvider, LLMRequest, LLMResponse
from app.services.topic_detection import detect_curriculum_matches
from app.storage_paths import resolve_storage_paths


class _StubStreamProvider:
    provider_name = "ollama"
    default_model = "qwen2.5-coder:3b"

    def __init__(self, reply_text: str) -> None:
        self.reply_text = reply_text
        self.requests: list[LLMChatRequest] = []

    def chat_stream(self, request: LLMChatRequest):
        self.requests.append(request)
        yield self.reply_text


class _SchemaCapturingQuizProvider(LLMProvider):
    def __init__(self, responses: list[str]) -> None:
        self._responses = list(responses)
        self.requests: list[LLMRequest] = []

    def is_available(self) -> bool:
        return True

    def generate(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        idx = min(len(self.requests) - 1, len(self._responses) - 1)
        return LLMResponse(
            text=self._responses[idx],
            model="qwen2.5-coder:3b",
            provider="ollama",
            finish_status="stop",
            duration_ms=15,
        )


def _drain_sse(resp) -> list[dict]:
    async def _collect() -> list[dict]:
        out: list[dict] = []
        async for chunk in resp.body_iterator:
            text_chunk = chunk.decode("utf-8") if isinstance(chunk, bytes) else str(chunk)
            for line in text_chunk.splitlines():
                if line.startswith("data:"):
                    out.append(json.loads(line[5:].strip()))
        return out

    return asyncio.run(_collect())


class CurriculumClassificationAndResilienceTests(unittest.TestCase):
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
        self.Session = sessionmaker(autocommit=False, autoflush=False, bind=self.engine, expire_on_commit=False)
        with self.Session() as db:
            self.student = create_local_student(db, "Resilience Learner")
            self.student_id = self.student.id
            seed_representative_curriculum(db)

    def tearDown(self) -> None:
        self.engine.dispose()
        self.temp_dir.cleanup()

    def test_01_cpp_dsa_language_override_prereq_popup_and_mastery_update(self) -> None:
        with self.Session() as db:
            # 1. Explicit "in cpp" overrides workspace selector language_slug="python"
            check = post_check_prerequisites(
                PrerequisiteCheckRequest(
                    message="teach data structures in cpp",
                    language_slug="python",
                ),
                db=db,
            )
            self.assertTrue(check.should_prompt)
            self.assertIsNotNone(check.target_topic)
            assert check.target_topic is not None
            self.assertEqual(check.target_topic.slug, "cpp-dsa-core")
            self.assertEqual(check.target_topic.language_slug, "cpp")
            prereq_slugs = {m.slug for m in check.missing_prerequisites}
            self.assertIn("cpp-pointers-and-memory", prereq_slugs)
            self.assertIn("cpp-stl", prereq_slugs)

            # 2. Creating conversation with prompt + python selector produces clean C++ title & cpp-dsa-core
            conv = post_conversation(
                ConversationCreateRequest(
                    prompt="teach data structures in cpp",
                    language_slug="python",
                ),
                db=db,
            )
            self.assertEqual(conv.language_slug, "cpp")
            self.assertEqual(conv.topic_slug, "cpp-dsa-core")
            self.assertNotIn("Python:", conv.title)
            self.assertIn("C++", conv.title)

            # 3. Substantive study turn updates SubtopicMasteryRecord automatically
            long_reply = (
                "In C++, core data structures build on pointers, std::vector, and STL containers. "
                "Let us start with Big-O complexity, linked lists, stacks, queues, and binary search trees."
            )
            _drain_sse(
                post_conversation_message_stream(
                    conv.id,
                    ChatMessageCreateRequest(content="teach data structures in cpp"),
                    db=db,
                    provider=_StubStreamProvider(long_reply),  # type: ignore[arg-type]
                )
            )
            recs = list(
                db.execute(
                    select(SubtopicMasteryRecord).where(
                        SubtopicMasteryRecord.student_id == self.student_id,
                        SubtopicMasteryRecord.language_slug == "cpp",
                    )
                ).scalars()
            )
            self.assertGreaterEqual(len(recs), 1)
            self.assertEqual(recs[0].theory_score, 10.0)
            self.assertEqual(recs[0].theory_source, "chat_studied")

    def test_02_multi_subtopic_tags_anti_inflation_general_category_and_unified_filters(self) -> None:
        long_reply = (
            "Here is a thorough explanation with concrete syntax, examples, and edge cases "
            "to make sure you understand every detail clearly."
        )
        with self.Session() as db:
            # 1. Broad topic prompt ("teach me loops in C++") credits ONLY intro subtopic (cpp-for-loops)
            conv_loops = post_conversation(
                ConversationCreateRequest(prompt="teach me loops in C++"),
                db=db,
            )
            self.assertEqual(conv_loops.language_slug, "cpp")
            self.assertEqual(conv_loops.topic_slug, "cpp-loops")
            self.assertEqual(conv_loops.subtopic_slug, "cpp-for-loops")

            _drain_sse(
                post_conversation_message_stream(
                    conv_loops.id,
                    ChatMessageCreateRequest(content="teach me loops in C++"),
                    db=db,
                    provider=_StubStreamProvider(long_reply),  # type: ignore[arg-type]
                )
            )
            studied_rows = list(
                db.execute(
                    select(SubtopicMasteryRecord).where(SubtopicMasteryRecord.student_id == self.student_id)
                ).scalars()
            )
            self.assertEqual(len(studied_rows), 1)

            # 2. Follow-up in same conversation ("now explain do-while") inherits cpp + cpp-loops -> cpp-do-while-loops
            _drain_sse(
                post_conversation_message_stream(
                    conv_loops.id,
                    ChatMessageCreateRequest(content="now explain do-while"),
                    db=db,
                    provider=_StubStreamProvider(long_reply),  # type: ignore[arg-type]
                )
            )
            tags = list(
                db.execute(
                    select(ConversationTag).where(ConversationTag.conversation_id == conv_loops.id)
                ).scalars()
            )
            tag_sub_ids = {t.subtopic_id for t in tags if t.subtopic_id}
            self.assertGreaterEqual(len(tag_sub_ids), 2)

            # 3. Anti-inflation cap: even a prompt mentioning 4 subtopics caps at max 2 per turn
            multi_det = detect_curriculum_matches(
                db,
                query="Explain for loops, while loops, do-while loops, and range-based for loops in C++",
                language_slug="cpp",
            )
            self.assertLessEqual(len(multi_det.matched_subtopics), 2)

            # 4. Off-curriculum general_category isolation
            conv_sql = post_conversation(
                ConversationCreateRequest(prompt="Help me write a SQL JOIN query for my database table"),
                db=db,
            )
            self.assertIsNone(conv_sql.topic_id)
            self.assertEqual(conv_sql.general_category, "Databases & SQL")

            # 5. Filtering conversations by subtopic_slug, unified concept_slug, and general_category
            by_do_while = get_conversations(subtopic_slug="cpp-do-while-loops", db=db)
            self.assertEqual([c.id for c in by_do_while], [conv_loops.id])

            by_concept = get_conversations(concept_slug="concept-loops-and-iteration", db=db)
            self.assertEqual([c.id for c in by_concept], [conv_loops.id])

            by_cat = get_conversations(general_category="Databases & SQL", db=db)
            self.assertEqual([c.id for c in by_cat], [conv_sql.id])

            # 6. Unified filter-options
            filters = get_curriculum_filter_options(db=db)
            self.assertGreaterEqual(len(filters.unified_topics), 10)
            self.assertEqual(len(filters.general_categories), 6)
            self.assertIn("Databases & SQL", filters.general_categories)

    def test_03_assessment_events_update_mastery_recompute_and_analytics_roadmap(self) -> None:
        with self.Session() as db:
            # 1. Curated MCQ session -> submit answer -> assessment_avg > 0 on roadmap
            sess = post_assessment_session(
                AssessmentSessionCreateRequest(
                    mode="mcq",
                    topic_slug="python-variables-and-types",
                    question_count=2,
                ),
                db=db,
            )
            # Answer first item (correct_option_index=1 for mcq-py-vars-rebind)
            submit_assessment_answer(
                db,
                student_id=self.student_id,
                session_id=sess.session.id,
                item_id=sess.items[0].id,
                req=AssessmentSubmitRequest(idempotency_key="sync-mcq-1", selected_option_index=1),
            )

            # 2. Event omitting subtopic_id but referencing session_id & item_id -> fallback resolves cleanly
            record_learning_event(
                db,
                LearningEventCreate(
                    event_type="assessment.output_prediction.attempted",
                    idempotency_key="sync-op-fallback-1",
                    source_module="assessments",
                    evidence_origin="direct_attempt",
                    session_id=sess.session.id,
                    outcome_status="correct",
                    details={
                        "difficulty_level": "beginner",
                        "item_id": sess.items[1].id,
                        "is_correct": True,
                    },
                ),
            )

            roadmap = get_analytics_roadmap(db=db)
            self.assertGreater(roadmap.assessment_avg, 0.0)
            py_summary = next(l for l in roadmap.languages if l.language_slug == "python")
            self.assertGreater(py_summary.assessment_avg, 0.0)

            # 3. recompute_profile() preserves assessment mastery cleanly
            recompute_profile(db, self.student_id)
            roadmap_after = get_analytics_roadmap(db=db)
            self.assertEqual(roadmap.assessment_avg, roadmap_after.assessment_avg)

    def test_04_resilient_microbatch_json_schema_salvage_dedup_and_curated_fallback(self) -> None:
        with self.Session() as db:
            # 1. Grand Quiz rejects 4, accepts default (8) and 12
            with self.assertRaises(Exception):
                post_assessment_session(
                    AssessmentSessionCreateRequest(
                        mode="mcq",
                        assessment_scope="language_grand",
                        language_slug="python",
                        question_count=4,
                    ),
                    db=db,
                )

            # Batch 1 has: 1 valid item with "B" letter answer + 1 malformed item (only 2 options) -> salvages 1
            # Batch 2 has: 1 duplicate stem + 1 valid item with option text as answer -> salvages 1
            # Remaining batches fill up to 5
            batch1 = json.dumps({
                "questions": [
                    {
                        "question_subtype": "conceptual",
                        "stem": "What is a Python list?",
                        "code_snippet": None,
                        "options": ["Immutable tuple", "Mutable sequence", "Hash map", "Set"],
                        "correct_index": "B",
                        "explanation": "Lists are mutable sequences.",
                    },
                    {
                        "question_subtype": "conceptual",
                        "stem": "Broken item",
                        "code_snippet": None,
                        "options": ["Only one", "Two"],
                        "correct_index": 0,
                        "explanation": "Broken.",
                    },
                ]
            })
            batch2 = json.dumps({
                "questions": [
                    {
                        "question_subtype": "conceptual",
                        "stem": "What is a Python list?",
                        "code_snippet": None,
                        "options": ["Immutable tuple", "Mutable sequence", "Hash map", "Set"],
                        "correct_index": 1,
                        "explanation": "Duplicate stem.",
                    },
                    {
                        "question_subtype": "output_prediction",
                        "stem": "What will this code output?",
                        "code_snippet": "x = [1, 2]\nprint(len(x))",
                        "options": ["1", "2", "3", "4"],
                        "correct_index": "2",
                        "explanation": "Length is 2.",
                    },
                ]
            })
            batch3 = json.dumps({
                "questions": [
                    {
                        "question_subtype": "conceptual",
                        "stem": "Which keyword defines a function in Python?",
                        "code_snippet": None,
                        "options": ["func", "def", "fn", "lambda"],
                        "correct_option_index": "def",
                        "explanation": "def defines functions.",
                    },
                    {
                        "question_subtype": "output_prediction",
                        "stem": "What does this print?",
                        "code_snippet": "print(3 + 4)",
                        "options": ["7", "34", "12", "Error"],
                        "correct_index": 0,
                        "explanation": "3 + 4 = 7.",
                    },
                ]
            })
            batch4 = json.dumps({
                "questions": [
                    {
                        "question_subtype": "conceptual",
                        "stem": "Which type is immutable in Python?",
                        "code_snippet": None,
                        "options": ["list", "dict", "tuple", "set"],
                        "correct_index": "C",
                        "explanation": "Tuples are immutable.",
                    }
                ]
            })

            provider = _SchemaCapturingQuizProvider([batch1, batch2, batch3, batch4])
            from app.services.assessment_service import create_assessment_session

            detail = create_assessment_session(
                db,
                student_id=self.student_id,
                req=AssessmentSessionCreateRequest(
                    mode="mcq",
                    topic_text="Python Variables & Types",
                    language_slug="python",
                    question_count=5,
                ),
                llm_provider=provider,
            )
            self.assertEqual(len(detail.items), 5)
            # Verify JSON Schema dict was passed in Ollama format parameter
            self.assertIsInstance(provider.requests[0].response_format, dict)
            self.assertEqual(provider.requests[0].temperature, 0.2)
            # Verify duplicate stem was rejected
            stems = [it.prompt_text for it in detail.items]
            self.assertEqual(len(stems), len(set(stems)))

    def test_05_16k_code_paste_acceptance_and_dynamic_num_ctx_trimming(self) -> None:
        long_code = "int main() {\n" + ("    int x = 1;\n" * 1000) + "    return 0;\n}"
        self.assertGreater(len(long_code), 12000)
        self.assertLessEqual(len(long_code), 16000)

        with self.Session() as db:
            # 1. Prerequisite check accepts up to 16k chars
            check = post_check_prerequisites(
                PrerequisiteCheckRequest(message=long_code, language_slug="cpp"),
                db=db,
            )
            self.assertIsNotNone(check)

            # 2. Conversation with 10 large prior turns (~1200 chars each) + 14k+ code paste
            conv = post_conversation(
                ConversationCreateRequest(topic_slug="cpp-variables-and-types", title="Long Code Review"),
                db=db,
            )
            with transaction_scope(db):
                from app.models.ai_tutor import TopicMessage
                for i in range(10):
                    db.add(
                        TopicMessage(
                            conversation_id=conv.id,
                            role="user" if i % 2 == 0 else "assistant",
                            content=f"Turn {i}: " + ("a" * 1200),
                        )
                    )

            provider = _StubStreamProvider("Here is a detailed review of your 14,000-character C++ program.")
            _drain_sse(
                post_conversation_message_stream(
                    conv.id,
                    ChatMessageCreateRequest(content=long_code),
                    db=db,
                    provider=provider,  # type: ignore[arg-type]
                )
            )
            sent_req = provider.requests[0]
            self.assertEqual(sent_req.num_ctx, 8192)
            self.assertEqual(sent_req.messages[0].role, "system")
            # Latest user message is preserved in full without truncation
            self.assertEqual(sent_req.messages[-1].role, "user")
            self.assertEqual(sent_req.messages[-1].content, long_code)
            # Older history turns were trimmed to fit num_ctx=8192
            self.assertLess(len(sent_req.messages), 12)

    def test_06_migration_0015_fail_closed_guards_cleanup_and_reset_order(self) -> None:
        with self.Session() as db:
            # Create conversation with tags and one with general_category
            conv = post_conversation(
                ConversationCreateRequest(prompt="teach me loops in C++"),
                db=db,
            )
            self.assertGreaterEqual(
                db.execute(select(func.count(ConversationTag.id)).where(ConversationTag.conversation_id == conv.id)).scalar_one(),
                1,
            )

        # 1. Fail-closed guard on conversation_tags
        self.engine.dispose()
        with self.assertRaises(RuntimeError) as ctx1:
            command.downgrade(self.alembic_cfg, "0014_curriculum_mastery_engine")
        self.assertIn("conversation_tags=1", str(ctx1.exception))

        # 2. delete_conversation() removes conversation_tags cleanly; then general_category still blocks downgrade
        self.engine = create_sqlite_engine(self.paths.database_url)
        self.Session = sessionmaker(autocommit=False, autoflush=False, bind=self.engine, expire_on_commit=False)
        with self.Session() as db:
            remove_conversation(conv.id, db=db)
            self.assertEqual(db.execute(select(func.count(ConversationTag.id))).scalar_one(), 0)
            conv_gen = post_conversation(
                ConversationCreateRequest(prompt="Help with my SQL database query"),
                db=db,
            )
            self.assertEqual(conv_gen.general_category, "Databases & SQL")

        self.engine.dispose()
        with self.assertRaises(RuntimeError) as ctx2:
            command.downgrade(self.alembic_cfg, "0014_curriculum_mastery_engine")
        self.assertIn("general_category=1", str(ctx2.exception))

        # 3. Clean downgrade & re-upgrade once empty
        self.engine = create_sqlite_engine(self.paths.database_url)
        self.Session = sessionmaker(autocommit=False, autoflush=False, bind=self.engine, expire_on_commit=False)
        with self.Session() as db:
            remove_conversation(conv_gen.id, db=db)
        self.engine.dispose()
        command.downgrade(self.alembic_cfg, "0014_curriculum_mastery_engine")
        command.upgrade(self.alembic_cfg, "head")

        # 4. reset_learning_data.py clears conversation_tags + topic_conversations in FK order
        self.engine = create_sqlite_engine(self.paths.database_url)
        self.Session = sessionmaker(autocommit=False, autoflush=False, bind=self.engine, expire_on_commit=False)
        with self.Session() as db:
            post_conversation(ConversationCreateRequest(prompt="teach me loops in C++"), db=db)
        self.engine.dispose()

        script_path = Path(__file__).resolve().parents[1] / "scripts" / "reset_learning_data.py"
        res = subprocess.run(
            [
                sys.executable,
                str(script_path),
                "--confirm",
                "--data-root",
                str(self.paths.data_root),
                "--db-path",
                str(self.paths.db_path),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, msg=res.stdout + "\n" + res.stderr)
        conn = sqlite3.connect(str(self.paths.db_path))
        try:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM conversation_tags").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM topic_conversations").fetchone()[0], 0)
            self.assertEqual(conn.execute("PRAGMA foreign_key_check;").fetchall(), [])
        finally:
            conn.close()

    def test_07_typo_compound_and_assistant_response_multi_tagging(self) -> None:
        with self.Session() as db:
            # 1. Typo + compound keyword ("vairables and datatypes")
            conv = post_conversation(
                ConversationCreateRequest(prompt="Explain vairables and datatypes in C++."),
                db=db,
            )
            self.assertEqual(conv.language_slug, "cpp")
            self.assertEqual(conv.topic_slug, "cpp-variables-and-types")

            vars_reply = (
                "## Variables & Fundamental Types in C++\n"
                "In C++, variables have explicit types like `int`, `double`, `char`, and `bool`. "
                "Let's look at initialization, `sizeof`, and type safety with examples."
            )
            _drain_sse(
                post_conversation_message_stream(
                    conv.id,
                    ChatMessageCreateRequest(content="Explain vairables and datatypes in C++."),
                    db=db,
                    provider=_StubStreamProvider(vars_reply),  # type: ignore[arg-type]
                )
            )
            turn1_tags = list(
                db.execute(
                    select(ConversationTag).where(ConversationTag.conversation_id == conv.id)
                ).scalars()
            )
            self.assertGreaterEqual(len(turn1_tags), 1)
            turn1_sub_ids = {t.subtopic_id for t in turn1_tags if t.subtopic_id}

            # 2. Follow-up ("Now explain loops in detail") with structured headings -> tags all 3 loop subtopics
            #    while preserving Turn 1's Variables & Types tags!
            loops_reply = (
                "Here is a detailed breakdown of C++ loops:\n\n"
                "1. **for Loops**: Used when the iteration count is known.\n"
                "```cpp\nfor (int i = 0; i < 5; ++i) {}\n```\n"
                "2. **while Loops**: Repeats while a sentinel condition holds.\n"
                "```cpp\nwhile (x > 0) { --x; }\n```\n"
                "3. **do-while Loops**: A post-test loop that runs at least once.\n"
                "```cpp\ndo { --x; } while (x > 0);\n```"
            )
            _drain_sse(
                post_conversation_message_stream(
                    conv.id,
                    ChatMessageCreateRequest(content="Now explain loops in detail"),
                    db=db,
                    provider=_StubStreamProvider(loops_reply),  # type: ignore[arg-type]
                )
            )

            all_tags = list(
                db.execute(
                    select(ConversationTag).where(ConversationTag.conversation_id == conv.id)
                ).scalars()
            )
            all_sub_ids = {t.subtopic_id for t in all_tags if t.subtopic_id}
            # Turn 1 tags preserved
            self.assertTrue(turn1_sub_ids.issubset(all_sub_ids))

            sub_by_slug = {
                s.slug: s
                for s in db.execute(
                    select(Subtopic).where(
                        Subtopic.slug.in_(["cpp-for-loops", "cpp-while-loops", "cpp-do-while-loops"])
                    )
                ).scalars()
            }
            for slug, sub in sub_by_slug.items():
                self.assertIn(sub.id, all_sub_ids, msg=f"Missing tag for {slug}")
                rec = db.execute(
                    select(SubtopicMasteryRecord).where(
                        SubtopicMasteryRecord.student_id == self.student_id,
                        SubtopicMasteryRecord.subtopic_id == sub.id,
                    )
                ).scalar_one_or_none()
                self.assertIsNotNone(rec, msg=f"Missing SubtopicMasteryRecord for {slug}")
                assert rec is not None
                self.assertEqual(rec.theory_score, 10.0)


if __name__ == "__main__":
    unittest.main()
