import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.db.session import create_sqlite_engine
from app.models.ai_tutor import GeneratedLecture, TopicConversation
from app.models.curriculum import Concept, Topic
from app.models.student import Student
from app.repositories.student_repo import create_local_student
from app.schemas.ai import AIProvenance
from app.services.curriculum_seed import seed_representative_curriculum
from app.services.tutor_persistence import (
    TutorNotFoundError,
    TutorValidationError,
    add_message,
    add_summary,
    confirm_conversation_concepts,
    create_conversation,
    get_conversation,
    list_conversations,
    list_generated_lectures,
    list_messages,
    rename_conversation,
    save_generated_lecture,
)
from app.storage_paths import resolve_storage_paths


def _prov(task_family: str, template_id: str) -> AIProvenance:
    return AIProvenance(
        task_family=task_family,  # type: ignore[arg-type]
        template_id=template_id,
        template_version=1,
        model="qwen2.5-coder:7b",
        provider="ollama",
        generated_at=datetime.now(timezone.utc),
    )


class OpenTopicMigrationAndPersistenceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self.temp_dir.name)
        self.paths = resolve_storage_paths({"LOCALAPPDATA": str(self.root)})
        self.paths.db_path.parent.mkdir(parents=True, exist_ok=True)

        backend_dir = Path(__file__).resolve().parents[1]
        self.alembic_cfg = Config(str(backend_dir / "alembic.ini"))
        self.alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
        self.alembic_cfg.set_main_option("sqlalchemy.url", self.paths.database_url)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def _assert_sqlite_integrity(self, engine) -> None:
        with engine.connect() as conn:
            self.assertEqual(conn.execute(text("PRAGMA integrity_check;")).fetchone()[0], "ok")
            fk_issues = conn.execute(text("PRAGMA foreign_key_check;")).fetchall()
            self.assertEqual(fk_issues, [])

    def test_01_upgrade_from_0008_preserves_legacy_rows_and_clean_downgrade_succeeds(self) -> None:
        command.upgrade(self.alembic_cfg, "0008_code_library")
        eng_pre = create_sqlite_engine(self.paths.database_url)
        try:
            SessionPre = sessionmaker(autocommit=False, autoflush=False, bind=eng_pre)
            with SessionPre() as db:
                student = create_local_student(db, "Legacy Learner")
                topic_id = "topic-legacy-py-vars"
                student_id = student.id
                db.execute(
                    text(
                        "INSERT INTO subjects (id, slug, title, description, sort_order, is_active, created_at, updated_at) "
                        "VALUES ('subj-legacy-1', 'programming-fundamentals', 'Programming Fundamentals', '', 1, 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                    )
                )
                db.execute(
                    text(
                        "INSERT INTO programming_languages (id, slug, name, sort_order, is_active, created_at) "
                        "VALUES ('lang-legacy-py', 'python', 'Python', 1, 1, CURRENT_TIMESTAMP)"
                    )
                )
                db.execute(
                    text(
                        "INSERT INTO topics (id, subject_id, language_id, slug, title, description, difficulty_level, sort_order, is_active, created_at, updated_at) "
                        "VALUES (:tid, 'subj-legacy-1', 'lang-legacy-py', 'python-variables-and-types', 'Variables & Types (Python)', '', 'beginner', 1, 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                    ),
                    {"tid": topic_id},
                )

                conv_id = "conv-legacy-1"

                db.execute(
                    text(
                        "INSERT INTO topic_conversations (id, student_id, topic_id, title, created_at, updated_at) "
                        "VALUES (:id, :sid, :tid, 'Legacy Seeded Chat', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                    ),
                    {"id": conv_id, "sid": student_id, "tid": topic_id},
                )

                db.execute(
                    text(
                        "INSERT INTO topic_messages (id, conversation_id, role, content, provenance_json, created_at) "
                        "VALUES (:id, :cid, 'user', 'Legacy Q', NULL, CURRENT_TIMESTAMP)"
                    ),
                    {"id": "msg-legacy-1", "cid": conv_id},
                )
                db.execute(
                    text(
                        "INSERT INTO topic_conversation_summaries (id, conversation_id, summary_text, provenance_json, created_at) "
                        "VALUES (:id, :cid, 'Legacy summary', :prov, CURRENT_TIMESTAMP)"
                    ),
                    {
                        "id": "sum-legacy-1",
                        "cid": conv_id,
                        "prov": _prov("conversation_response", "chat_summarize").model_dump_json(),
                    },
                )
                db.execute(
                    text(
                        "INSERT INTO generated_lectures "
                        "(id, student_id, topic_id, difficulty_level, content_json, provenance_json, created_at) "
                        "VALUES (:id, :sid, :tid, 'beginner', '{\"overview\":\"ok\"}', :prov, CURRENT_TIMESTAMP)"
                    ),
                    {
                        "id": "lec-legacy-1",
                        "sid": student_id,
                        "tid": topic_id,
                        "prov": _prov("lecture_generation", "lecture_generate").model_dump_json(),
                    },
                )
                db.commit()
        finally:
            eng_pre.dispose()

        # Upgrade to 0009_open_topic_workspace
        command.upgrade(self.alembic_cfg, "0009_open_topic_workspace")
        eng_post = create_sqlite_engine(self.paths.database_url)
        try:
            self._assert_sqlite_integrity(eng_post)
            SessionPost = sessionmaker(autocommit=False, autoflush=False, bind=eng_post)
            with SessionPost() as db:
                ver = db.execute(text("SELECT version_num FROM alembic_version;")).scalar_one()
                self.assertEqual(ver, "0009_open_topic_workspace")

                conv_row = db.execute(
                    text(
                        "SELECT topic_id, title, custom_topic_title, language_slug, "
                        "detected_concept_slugs_json, custom_concept_labels_json "
                        "FROM topic_conversations WHERE id = :id"
                    ),
                    {"id": conv_id},
                ).mappings().one()
                self.assertEqual(conv_row["topic_id"], topic_id)
                self.assertEqual(conv_row["title"], "Legacy Seeded Chat")
                self.assertIsNone(conv_row["custom_topic_title"])
                self.assertIsNone(conv_row["language_slug"])
                self.assertEqual(conv_row["detected_concept_slugs_json"], "[]")
                self.assertEqual(conv_row["custom_concept_labels_json"], "[]")

                lec = db.execute(select(GeneratedLecture).where(GeneratedLecture.id == "lec-legacy-1")).scalar_one()
                self.assertEqual(lec.topic_id, topic_id)
                self.assertIsNone(lec.conversation_id)
                self.assertEqual(lec.detected_concept_slugs_json, "[]")
                self.assertEqual(lec.custom_concept_labels_json, "[]")
        finally:
            eng_post.dispose()

        # Clean downgrade when zero open-topic rows exist
        command.downgrade(self.alembic_cfg, "0008_code_library")
        eng_down = create_sqlite_engine(self.paths.database_url)
        try:
            self._assert_sqlite_integrity(eng_down)
            with eng_down.connect() as conn:
                ver = conn.execute(text("SELECT version_num FROM alembic_version;")).fetchone()[0]
                self.assertEqual(ver, "0008_code_library")
                title = conn.execute(
                    text("SELECT title FROM topic_conversations WHERE id = :id"), {"id": conv_id}
                ).fetchone()[0]
                self.assertEqual(title, "Legacy Seeded Chat")
        finally:
            eng_down.dispose()

    def test_02_fail_closed_downgrade_rejects_open_topic_rows_without_data_loss(self) -> None:
        command.upgrade(self.alembic_cfg, "head")
        eng = create_sqlite_engine(self.paths.database_url)
        try:
            Session = sessionmaker(autocommit=False, autoflush=False, bind=eng)
            with Session() as db:
                student = create_local_student(db, "Open Topic Learner")
                seed_representative_curriculum(db)
                topic = db.execute(select(Topic).where(Topic.slug == "python-variables-and-types")).scalar_one()

                # Case A: open-topic conversation only
                open_conv = create_conversation(
                    db,
                    student_id=student.id,
                    title="Python: Asyncio Event Loops",
                    custom_topic_title="Asyncio Event Loops",
                    language_slug="python",
                )
                open_conv_id = open_conv.id
                student_id = student.id
                topic_id = topic.id
        finally:
            eng.dispose()

        with self.assertRaises(RuntimeError) as ctx_conv:
            command.downgrade(self.alembic_cfg, "0008_code_library")
        self.assertIn("topic_conversations=1", str(ctx_conv.exception))
        self.assertIn("generated_lectures=0", str(ctx_conv.exception))

        # Verify open-topic row was NOT deleted and migration version remains 0009
        eng2 = create_sqlite_engine(self.paths.database_url)
        try:
            Session = sessionmaker(autocommit=False, autoflush=False, bind=eng2)
            with Session() as db:
                ver = db.execute(text("SELECT version_num FROM alembic_version;")).scalar_one()
                self.assertEqual(ver, "0009_open_topic_workspace")
                kept = db.execute(
                    text("SELECT custom_topic_title FROM topic_conversations WHERE id = :id"),
                    {"id": open_conv_id},
                ).mappings().one()
                self.assertEqual(kept["custom_topic_title"], "Asyncio Event Loops")

                # Remove the open-topic conversation and test Case B: open-topic lecture only
                db.execute(text("DELETE FROM topic_conversations WHERE id = :id"), {"id": open_conv_id})
                db.commit()

                open_lec = save_generated_lecture(
                    db,
                    student_id=student_id,
                    difficulty_level="intermediate",
                    content={"overview": "Asyncio"},
                    provenance=_prov("lecture_generation", "lecture_generate"),
                    custom_topic_title="Asyncio Event Loops",
                    language_slug="python",
                )
                open_lec_id = open_lec.id
                # Also ensure canonical topic_id still exists
                self.assertIsNotNone(topic_id)
        finally:
            eng2.dispose()

        with self.assertRaises(RuntimeError) as ctx_lec:
            command.downgrade(self.alembic_cfg, "0008_code_library")
        self.assertIn("topic_conversations=0", str(ctx_lec.exception))
        self.assertIn("generated_lectures=1", str(ctx_lec.exception))

        eng3 = create_sqlite_engine(self.paths.database_url)
        try:
            with eng3.connect() as conn:
                cnt = conn.execute(
                    text("SELECT COUNT(*) FROM generated_lectures WHERE id = :id"), {"id": open_lec_id}
                ).fetchone()[0]
                self.assertEqual(cnt, 1)
        finally:
            eng3.dispose()

    def test_03_db_constraints_and_on_delete_set_null_linkage(self) -> None:
        command.upgrade(self.alembic_cfg, "head")
        eng = create_sqlite_engine(self.paths.database_url)
        try:
            Session = sessionmaker(autocommit=False, autoflush=False, bind=eng)
            with Session() as db:
                student = create_local_student(db, "Constraint Learner")
                seed_representative_curriculum(db)

                # Invalid language_slug rejected by DB check constraint
                bad_lang = TopicConversation(
                    student_id=student.id,
                    topic_id=None,
                    title="Rust Ownership",
                    custom_topic_title="Ownership",
                    language_slug="rust",
                )
                db.add(bad_lang)
                with self.assertRaises(IntegrityError):
                    db.commit()
                db.rollback()

                # Null topic_id with blank custom_topic_title rejected by DB check constraint
                bad_topic = TopicConversation(
                    student_id=student.id,
                    topic_id=None,
                    title="Missing Topic",
                    custom_topic_title="   ",
                    language_slug="python",
                )
                db.add(bad_topic)
                with self.assertRaises(IntegrityError):
                    db.commit()
                db.rollback()

                # Lecture linked to conversation preserves lecture with conversation_id=NULL when conversation is deleted
                conv = create_conversation(
                    db,
                    student_id=student.id,
                    title="C++ Smart Pointers",
                    custom_topic_title="Smart Pointers",
                    language_slug="cpp",
                )
                lec = save_generated_lecture(
                    db,
                    student_id=student.id,
                    conversation_id=conv.id,
                    difficulty_level="advanced",
                    content={"overview": "unique_ptr"},
                    provenance=_prov("lecture_generation", "lecture_generate"),
                    custom_topic_title="Smart Pointers",
                    language_slug="cpp",
                )
                lec_id = lec.id
                self.assertEqual(lec.conversation_id, conv.id)

                db.delete(conv)
                db.commit()
                db.expire_all()

                kept_lec = db.execute(select(GeneratedLecture).where(GeneratedLecture.id == lec_id)).scalar_one()
                self.assertIsNone(kept_lec.conversation_id)
                self.assertEqual(kept_lec.custom_topic_title, "Smart Pointers")
            self._assert_sqlite_integrity(eng)
        finally:
            eng.dispose()

    def test_04_persistence_open_topic_rename_search_linkage_and_confirmed_concepts(self) -> None:
        command.upgrade(self.alembic_cfg, "head")
        eng = create_sqlite_engine(self.paths.database_url)
        try:
            Session = sessionmaker(autocommit=False, autoflush=False, bind=eng)
            with Session() as db:
                s1 = create_local_student(db, "Primary Learner")
                s2 = Student(display_name="Secondary Learner")
                db.add(s2)
                db.commit()
                seed_representative_curriculum(db)

                topics_before = db.execute(select(func.count(Topic.id))).scalar_one()
                concepts_before = db.execute(select(func.count(Concept.id))).scalar_one()
                topic = db.execute(select(Topic).where(Topic.slug == "cpp-variables-and-types")).scalar_one()

                # Canonical conversation still works seamlessly
                c_canon = create_conversation(
                    db,
                    student_id=s1.id,
                    topic_id=topic.id,
                    title="Canonical C++ Chat",
                    language_slug="cpp",
                )
                self.assertEqual(c_canon.topic_id, topic.id)

                # Open-topic conversation with custom labels & no canonical concepts confirmed yet
                c_open = create_conversation(
                    db,
                    student_id=s1.id,
                    title="Python Decorators Deep Dive",
                    custom_topic_title="Python Decorators",
                    language_slug="python",
                    custom_concept_labels=["closures", "higher-order functions", "Closures"],
                )
                self.assertIsNone(c_open.topic_id)
                self.assertEqual(c_open.custom_topic_title, "Python Decorators")
                self.assertEqual(c_open.language_slug, "python")
                self.assertEqual(json.loads(c_open.detected_concept_slugs_json), [])
                self.assertEqual(
                    json.loads(c_open.custom_concept_labels_json),
                    ["closures", "higher-order functions"],
                )

                # Canonical curriculum tables untouched
                self.assertEqual(db.execute(select(func.count(Topic.id))).scalar_one(), topics_before)
                self.assertEqual(db.execute(select(func.count(Concept.id))).scalar_one(), concepts_before)

                # Validation errors
                with self.assertRaises(TutorValidationError):
                    create_conversation(db, student_id=s1.id, title="No target")
                with self.assertRaises(TutorValidationError):
                    create_conversation(
                        db,
                        student_id=s1.id,
                        title="Bad lang",
                        custom_topic_title="Ruby Blocks",
                        language_slug="ruby",
                    )

                # Messages & summaries on open-topic conversation
                add_message(db, student_id=s1.id, conversation_id=c_open.id, role="user", content="How do @wraps work?")
                self.assertEqual(len(list_messages(db, student_id=s1.id, conversation_id=c_open.id)), 1)
                add_summary(
                    db,
                    student_id=s1.id,
                    conversation_id=c_open.id,
                    summary_text="Discussed @wraps metadata preservation.",
                    provenance=_prov("conversation_response", "chat_summarize"),
                )

                # Rename conversation & ownership check
                renamed = rename_conversation(
                    db,
                    student_id=s1.id,
                    conversation_id=c_open.id,
                    title="Decorators & Closures",
                )
                self.assertEqual(renamed.title, "Decorators & Closures")
                with self.assertRaises(TutorValidationError):
                    rename_conversation(db, student_id=s1.id, conversation_id=c_open.id, title="   ")
                with self.assertRaises(TutorNotFoundError):
                    rename_conversation(db, student_id=s2.id, conversation_id=c_open.id, title="Hijack")

                # Explicit confirmed concepts persistence (rejects nonexistent canonical slug)
                seeded_concept_slugs = list(
                    db.execute(
                        select(Concept.slug).where(Concept.is_active.is_(True)).order_by(Concept.slug).limit(2)
                    ).scalars()
                )
                self.assertEqual(len(seeded_concept_slugs), 2)

                with self.assertRaises(TutorNotFoundError):
                    confirm_conversation_concepts(
                        db,
                        student_id=s1.id,
                        conversation_id=c_open.id,
                        concept_slugs=["nonexistent-concept-slug"],
                    )
                self.assertEqual(db.execute(select(func.count(Concept.id))).scalar_one(), concepts_before)

                confirmed = confirm_conversation_concepts(
                    db,
                    student_id=s1.id,
                    conversation_id=c_open.id,
                    concept_slugs=[seeded_concept_slugs[0], seeded_concept_slugs[1], seeded_concept_slugs[0]],
                )
                self.assertEqual(
                    json.loads(confirmed.detected_concept_slugs_json),
                    seeded_concept_slugs,
                )

                # Search by query (matches title or custom_topic_title) & language_slug
                py_matches = list_conversations(db, student_id=s1.id, language_slug="python")
                self.assertEqual([c.id for c in py_matches], [c_open.id])
                q_custom_matches = list_conversations(db, student_id=s1.id, q="decorators")
                self.assertEqual([c.id for c in q_custom_matches], [c_open.id])
                q_title_matches = list_conversations(db, student_id=s1.id, q="canonical", language_slug="cpp")
                self.assertEqual([c.id for c in q_title_matches], [c_canon.id])

                # Lecture-to-conversation linkage
                linked_lec = save_generated_lecture(
                    db,
                    student_id=s1.id,
                    conversation_id=c_open.id,
                    difficulty_level="intermediate",
                    content={"overview": "Decorators wrap callables."},
                    provenance=_prov("lecture_generation", "lecture_generate"),
                    custom_topic_title="Python Decorators",
                    language_slug="python",
                    confirmed_concept_slugs=[seeded_concept_slugs[1]],
                )
                self.assertEqual(
                    [l.id for l in list_generated_lectures(db, student_id=s1.id, conversation_id=c_open.id)],
                    [linked_lec.id],
                )
                # Cross-student lecture linkage rejected
                with self.assertRaises(TutorNotFoundError):
                    save_generated_lecture(
                        db,
                        student_id=s2.id,
                        conversation_id=c_open.id,
                        difficulty_level="beginner",
                        content={"overview": "Forbidden"},
                        provenance=_prov("lecture_generation", "lecture_generate"),
                        custom_topic_title="Python Decorators",
                    )
                # Verify get_conversation remains scoped
                self.assertEqual(get_conversation(db, student_id=s1.id, conversation_id=c_open.id).id, c_open.id)
        finally:
            eng.dispose()


if __name__ == "__main__":
    unittest.main()
