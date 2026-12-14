from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.api.analytics import get_analytics_language_roadmap, get_analytics_roadmap
from app.api.curriculum import get_curriculum_filter_options
from app.api.tutor import (
    get_conversations,
    post_conversation,
    post_conversation_message_stream,
)
from app.db.session import create_sqlite_engine
from app.models.ai_tutor import TopicConversation
from app.models.curriculum import Subtopic, Topic
from app.models.learning_profile import ConceptMasteryRecord, SubtopicMasteryRecord
from app.repositories.student_repo import create_local_student
from app.schemas.learning_event import LearningEventCreate
from app.schemas.tutor import ChatMessageCreateRequest, ConversationCreateRequest
from app.services.ai_context import build_student_memory_prompt_block
from app.services.curriculum_mastery_service import (
    get_curriculum_roadmap,
    get_language_roadmap,
    resolve_adaptive_difficulty,
)
from app.services.curriculum_seed import seed_representative_curriculum
from app.services.learning_event_service import record_learning_event
from app.services.learning_profile_derivation import recompute_profile
from app.services.llm_provider import LLMChatRequest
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


def _drain_sse(resp) -> list[dict]:
    async def _collect() -> list[dict]:
        out: list[dict] = []
        async for chunk in resp.body_iterator:
            text = chunk.decode("utf-8") if isinstance(chunk, bytes) else str(chunk)
            for line in text.splitlines():
                if line.startswith("data:"):
                    out.append(json.loads(line[5:].strip()))
        return out

    return asyncio.run(_collect())


class CurriculumMasteryEngineTests(unittest.TestCase):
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
        self.Session = sessionmaker(autocommit=False, autoflush=False, bind=self.engine, expire_on_commit=False)
        with self.Session() as db:
            self.student = create_local_student(db, "Mastery Learner")
            self.student_id = self.student.id
            seed_representative_curriculum(db)

    def tearDown(self) -> None:
        self.engine.dispose()
        self.temp_dir.cleanup()

    def test_01_chat_study_credit_10_20_30_cap_ignores_trivial_and_no_concept_inflation(self) -> None:
        long_reply = (
            "In Python, a for loop iterates over sequences such as range(n) or lists. "
            "Each iteration binds the loop variable to the next element cleanly."
        )
        short_reply = "Yes."

        with self.Session() as db:
            conv = post_conversation(
                ConversationCreateRequest(custom_topic_title="Quick chat", title="Quick chat"),
                db=db,
            )

            # 1. Trivial short user message (< 12 chars) -> no study event
            _drain_sse(
                post_conversation_message_stream(
                    conv.id,
                    ChatMessageCreateRequest(content="for loop?"),
                    db=db,
                    provider=_StubStreamProvider(long_reply),  # type: ignore[arg-type]
                )
            )
            self.assertEqual(db.execute(select(func.count(SubtopicMasteryRecord.id))).scalar_one(), 0)

            # 2. Trivial short assistant reply (< 120 chars) -> no study event
            _drain_sse(
                post_conversation_message_stream(
                    conv.id,
                    ChatMessageCreateRequest(content="Explain for loops and range() in Python"),
                    db=db,
                    provider=_StubStreamProvider(short_reply),  # type: ignore[arg-type]
                )
            )
            self.assertEqual(db.execute(select(func.count(SubtopicMasteryRecord.id))).scalar_one(), 0)

            # Verify auto-tagging assigned language, topic, and subtopic
            refreshed = db.execute(select(TopicConversation).where(TopicConversation.id == conv.id)).scalar_one()
            self.assertEqual(refreshed.language_slug, "python")
            self.assertIsNotNone(refreshed.topic_id)
            self.assertIsNotNone(refreshed.subtopic_id)

            # 3. Four substantive turns -> 10.0 -> 20.0 -> 30.0 -> 30.0 (capped)
            expected_scores = [10.0, 20.0, 30.0, 30.0]
            for idx, exp in enumerate(expected_scores, start=1):
                _drain_sse(
                    post_conversation_message_stream(
                        conv.id,
                        ChatMessageCreateRequest(content=f"Turn {idx}: Explain for loops and range() in Python"),
                        db=db,
                        provider=_StubStreamProvider(long_reply),  # type: ignore[arg-type]
                    )
                )
                rec = db.execute(
                    select(SubtopicMasteryRecord).where(
                        SubtopicMasteryRecord.student_id == self.student_id,
                        SubtopicMasteryRecord.subtopic_id == refreshed.subtopic_id,
                    )
                ).scalar_one()
                self.assertEqual(rec.theory_score, exp)
                self.assertEqual(rec.theory_source, "chat_studied")
                self.assertEqual(rec.chat_turns_count, idx)

            # ConceptMasteryRecord must remain untouched (0 rows)
            self.assertEqual(
                db.execute(select(func.count(ConceptMasteryRecord.id))).scalar_one(),
                0,
            )

    def test_02_self_declared_15_never_overwrites_higher_chat_theory_credit(self) -> None:
        with self.Session() as db:
            sub = db.execute(select(Subtopic).where(Subtopic.slug == "py-for-loops-range")).scalar_one()
            for i in range(2):
                record_learning_event(
                    db,
                    LearningEventCreate(
                        event_type="tutor.subtopic.studied",
                        idempotency_key=f"chat-study-{i}",
                        source_module="tutor",
                        evidence_origin="system_derived",
                        topic_id=sub.topic_id,
                        subtopic_id=sub.id,
                        language_slug="python",
                        outcome_status="studied",
                        details={},
                    ),
                )
            record_learning_event(
                db,
                LearningEventCreate(
                    event_type="curriculum.prerequisite.self_declared",
                    idempotency_key="self-decl-1",
                    source_module="curriculum",
                    evidence_origin="system_derived",
                    topic_id=sub.topic_id,
                    subtopic_id=sub.id,
                    language_slug="python",
                    outcome_status="declared",
                    details={},
                ),
            )
            rec = db.execute(
                select(SubtopicMasteryRecord).where(SubtopicMasteryRecord.subtopic_id == sub.id)
            ).scalar_one()
            self.assertEqual(rec.theory_score, 20.0)
            self.assertEqual(rec.theory_source, "chat_and_declared")

            # Subtopic with only self-declaration gets 15.0
            sub2 = db.execute(select(Subtopic).where(Subtopic.slug == "py-while-loops-sentinel")).scalar_one()
            record_learning_event(
                db,
                LearningEventCreate(
                    event_type="curriculum.prerequisite.self_declared",
                    idempotency_key="self-decl-2",
                    source_module="curriculum",
                    evidence_origin="system_derived",
                    topic_id=sub2.topic_id,
                    subtopic_id=sub2.id,
                    language_slug="python",
                    outcome_status="declared",
                    details={},
                ),
            )
            rec2 = db.execute(
                select(SubtopicMasteryRecord).where(SubtopicMasteryRecord.subtopic_id == sub2.id)
            ).scalar_one()
            self.assertEqual(rec2.theory_score, 15.0)
            self.assertEqual(rec2.theory_source, "self_declared")

    def test_03_three_tier_assessment_math_and_adaptive_difficulty(self) -> None:
        with self.Session() as db:
            # py-for-loops-range has mcq_weight=30, coding_weight=40
            sub = db.execute(select(Subtopic).where(Subtopic.slug == "py-for-loops-range")).scalar_one()
            self.assertEqual(
                resolve_adaptive_difficulty(db, self.student_id, "mcq", "python", subtopic_id=sub.id),
                "beginner",
            )

            # Full theory (3 turns = 30.0)
            for i in range(3):
                record_learning_event(
                    db,
                    LearningEventCreate(
                        event_type="tutor.subtopic.studied",
                        idempotency_key=f"tier-theory-{i}",
                        source_module="tutor",
                        evidence_origin="system_derived",
                        topic_id=sub.topic_id,
                        subtopic_id=sub.id,
                        language_slug="python",
                        outcome_status="studied",
                        details={},
                    ),
                )

            # Unexecuted draft -> 0.0
            record_learning_event(
                db,
                LearningEventCreate(
                    event_type="coding.execution.attempted",
                    idempotency_key="tier-draft",
                    source_module="coding_lab",
                    evidence_origin="direct_attempt",
                    topic_id=sub.topic_id,
                    subtopic_id=sub.id,
                    language_slug="python",
                    outcome_status="draft_unexecuted",
                    details={"difficulty_level": "beginner"},
                ),
            )

            # Pass Beginner MCQ (100% of 0.25 * 30 = 7.5) & Beginner Coding (100% of 0.25 * 40 = 10.0)
            record_learning_event(
                db,
                LearningEventCreate(
                    event_type="assessment.mcq.attempted",
                    idempotency_key="tier-mcq-beg",
                    source_module="assessments",
                    evidence_origin="direct_attempt",
                    topic_id=sub.topic_id,
                    subtopic_id=sub.id,
                    language_slug="python",
                    outcome_status="correct",
                    details={"difficulty_level": "beginner", "score_ratio": 1.0},
                ),
            )
            record_learning_event(
                db,
                LearningEventCreate(
                    event_type="coding.execution.attempted",
                    idempotency_key="tier-code-beg",
                    source_module="coding_lab",
                    evidence_origin="execution_result",
                    topic_id=sub.topic_id,
                    subtopic_id=sub.id,
                    language_slug="python",
                    outcome_status="passed",
                    details={"difficulty_level": "beginner", "score_ratio": 1.0},
                ),
            )

            rec = db.execute(
                select(SubtopicMasteryRecord).where(SubtopicMasteryRecord.subtopic_id == sub.id)
            ).scalar_one()
            # 30.0 + 7.5 + 10.0 = 47.5% (NOT 100%)
            self.assertEqual(rec.theory_score, 30.0)
            self.assertEqual(rec.mcq_score, 7.5)
            self.assertEqual(rec.coding_score, 10.0)
            self.assertEqual(rec.total_percent, 47.5)
            self.assertEqual(
                resolve_adaptive_difficulty(db, self.student_id, "mcq", "python", subtopic_id=sub.id),
                "intermediate",
            )
            self.assertEqual(
                resolve_adaptive_difficulty(db, self.student_id, "practical", "python", subtopic_id=sub.id),
                "intermediate",
            )

            # Syntax partial logic capped <= 0.65 -> does NOT advance intermediate to advanced
            record_learning_event(
                db,
                LearningEventCreate(
                    event_type="coding.execution.attempted",
                    idempotency_key="tier-code-int-partial",
                    source_module="coding_lab",
                    evidence_origin="syntax_partial_logic",
                    topic_id=sub.topic_id,
                    subtopic_id=sub.id,
                    language_slug="python",
                    outcome_status="failed",
                    details={"difficulty_level": "intermediate", "partial_ratio": 0.90},
                ),
            )
            rec_partial = db.execute(
                select(SubtopicMasteryRecord).where(SubtopicMasteryRecord.subtopic_id == sub.id)
            ).scalar_one()
            self.assertEqual(rec_partial.coding_intermediate_ratio, 0.65)
            self.assertEqual(
                resolve_adaptive_difficulty(db, self.student_id, "practical", "python", subtopic_id=sub.id),
                "intermediate",
            )

            # Pass Intermediate & Advanced for both MCQ and Coding -> reaches 100.0%
            for tier in ("intermediate", "advanced"):
                record_learning_event(
                    db,
                    LearningEventCreate(
                        event_type="assessment.mcq.attempted",
                        idempotency_key=f"tier-mcq-{tier}",
                        source_module="assessments",
                        evidence_origin="direct_attempt",
                        topic_id=sub.topic_id,
                        subtopic_id=sub.id,
                        language_slug="python",
                        outcome_status="correct",
                        details={"difficulty_level": tier, "score_ratio": 1.0},
                    ),
                )
                record_learning_event(
                    db,
                    LearningEventCreate(
                        event_type="coding.execution.attempted",
                        idempotency_key=f"tier-code-{tier}",
                        source_module="coding_lab",
                        evidence_origin="execution_result",
                        topic_id=sub.topic_id,
                        subtopic_id=sub.id,
                        language_slug="python",
                        outcome_status="passed",
                        details={"difficulty_level": tier, "score_ratio": 1.0},
                    ),
                )

            rec_full = db.execute(
                select(SubtopicMasteryRecord).where(SubtopicMasteryRecord.subtopic_id == sub.id)
            ).scalar_one()
            self.assertEqual(rec_full.mcq_score, 30.0)
            self.assertEqual(rec_full.coding_score, 40.0)
            self.assertEqual(rec_full.total_percent, 100.0)
            self.assertEqual(
                resolve_adaptive_difficulty(db, self.student_id, "mcq", "python", subtopic_id=sub.id),
                "advanced",
            )

    def test_04_cross_language_bridge_uses_cpp_mastery_while_keeping_python_separate(self) -> None:
        with self.Session() as db:
            cpp_for = db.execute(select(Subtopic).where(Subtopic.slug == "cpp-for-loops")).scalar_one()
            py_for = db.execute(select(Subtopic).where(Subtopic.slug == "py-for-loops-range")).scalar_one()

            # Build >= 70% mastery on cpp-for-loops
            for i in range(3):
                record_learning_event(
                    db,
                    LearningEventCreate(
                        event_type="tutor.subtopic.studied",
                        idempotency_key=f"cpp-bridge-th-{i}",
                        source_module="tutor",
                        evidence_origin="system_derived",
                        topic_id=cpp_for.topic_id,
                        subtopic_id=cpp_for.id,
                        language_slug="cpp",
                        outcome_status="studied",
                        details={},
                    ),
                )
            for tier in ("beginner", "intermediate"):
                record_learning_event(
                    db,
                    LearningEventCreate(
                        event_type="assessment.mcq.attempted",
                        idempotency_key=f"cpp-bridge-mcq-{tier}",
                        source_module="assessments",
                        evidence_origin="direct_attempt",
                        topic_id=cpp_for.topic_id,
                        subtopic_id=cpp_for.id,
                        language_slug="cpp",
                        outcome_status="correct",
                        details={"difficulty_level": tier, "score_ratio": 1.0},
                    ),
                )
                record_learning_event(
                    db,
                    LearningEventCreate(
                        event_type="coding.execution.attempted",
                        idempotency_key=f"cpp-bridge-code-{tier}",
                        source_module="coding_lab",
                        evidence_origin="execution_result",
                        topic_id=cpp_for.topic_id,
                        subtopic_id=cpp_for.id,
                        language_slug="cpp",
                        outcome_status="passed",
                        details={"difficulty_level": tier, "score_ratio": 1.0},
                    ),
                )

            prompt_block = build_student_memory_prompt_block(
                db,
                student_id=self.student_id,
                current_language="python",
                current_topic_text="Explain for loops and range() in Python",
                matched_topic_slug="python-loops",
                matched_subtopic_id=py_for.id,
            )
            self.assertIn("CROSS-LANGUAGE BRIDGE:", prompt_block)
            self.assertIn("C++", prompt_block)
            self.assertIn("Loops and Iteration", prompt_block)
            self.assertLessEqual(len(prompt_block), 1100)

            # Python mastery remains 0.0% (strict language separation)
            py_rec = db.execute(
                select(SubtopicMasteryRecord).where(
                    SubtopicMasteryRecord.student_id == self.student_id,
                    SubtopicMasteryRecord.subtopic_id == py_for.id,
                )
            ).scalar_one_or_none()
            self.assertIsNone(py_rec)

    def test_05_conversation_filters_roadmap_filter_options_and_recompute_idempotency(self) -> None:
        long_reply = (
            "In Python, range(start, stop, step) generates numbers lazily without building a list in memory. "
            "Use it in for loops to iterate cleanly."
        )
        with self.Session() as db:
            conv1 = post_conversation(
                ConversationCreateRequest(custom_topic_title="Loop Question", title="Loop Question"),
                db=db,
            )
            _drain_sse(
                post_conversation_message_stream(
                    conv1.id,
                    ChatMessageCreateRequest(content="Explain for loops and range() in Python"),
                    db=db,
                    provider=_StubStreamProvider(long_reply),  # type: ignore[arg-type]
                )
            )
            conv2 = post_conversation(
                ConversationCreateRequest(topic_slug="cpp-pointers-and-memory", title="C++ Pointers"),
                db=db,
            )

            # Filter by language_slug, topic_slug, subtopic_slug, and q
            by_sub = get_conversations(
                language_slug="python",
                topic_slug="python-loops",
                subtopic_slug="py-for-loops-range",
                q="Loop",
                db=db,
            )
            self.assertEqual([c.id for c in by_sub], [conv1.id])
            self.assertEqual(by_sub[0].topic_slug, "python-loops")
            self.assertEqual(by_sub[0].subtopic_slug, "py-for-loops-range")
            self.assertIsNotNone(by_sub[0].topic_title)
            self.assertIsNotNone(by_sub[0].subtopic_title)

            by_cpp = get_conversations(language_slug="cpp", db=db)
            self.assertEqual([c.id for c in by_cpp], [conv2.id])

            # Roadmap & filter-options endpoints
            overview = get_analytics_roadmap(db=db)
            self.assertEqual([l.language_slug for l in overview.languages], ["python", "cpp", "java"])
            self.assertGreater(overview.overall_mastery_percent, 0.0)
            self.assertTrue(any(t.topic_slug == "python-loops" for t in overview.in_progress_topics))

            py_roadmap = get_analytics_language_roadmap("python", db=db)
            self.assertEqual(py_roadmap.subtopics_total, 53)
            self.assertGreater(py_roadmap.mastery_percent, 0.0)

            filters = get_curriculum_filter_options(db=db)
            self.assertEqual([l.slug for l in filters.languages], ["cpp", "python", "java"])
            self.assertEqual(len(filters.topics), 37)

            # recompute_profile() is idempotent
            before = db.execute(
                select(SubtopicMasteryRecord).where(SubtopicMasteryRecord.student_id == self.student_id)
            ).scalars().all()
            before_snap = [(r.subtopic_id, r.theory_score, r.mcq_score, r.coding_score, r.total_percent) for r in before]
            recompute_profile(db, self.student_id)
            after = db.execute(
                select(SubtopicMasteryRecord).where(SubtopicMasteryRecord.student_id == self.student_id)
            ).scalars().all()
            after_snap = [(r.subtopic_id, r.theory_score, r.mcq_score, r.coding_score, r.total_percent) for r in after]
            self.assertEqual(before_snap, after_snap)


if __name__ == "__main__":
    unittest.main()
