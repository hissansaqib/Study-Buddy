import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.db.session import create_sqlite_engine
from app.models.curriculum import Topic
from app.models.student import Student
from app.repositories.student_repo import create_local_student
from app.schemas.ai import AIProvenance
from app.services.curriculum_seed import seed_representative_curriculum
from app.services.tutor_persistence import (
    TutorNotFoundError,
    TutorValidationError,
    add_message,
    add_summary,
    create_conversation,
    get_conversation,
    list_conversations,
    list_generated_lectures,
    list_messages,
    list_summaries,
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


class TutorPersistenceTests(unittest.TestCase):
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

    def tearDown(self) -> None:
        self.engine.dispose()
        self.temp_dir.cleanup()

    def test_01_migration_downgrade_and_reupgrade(self) -> None:
        command.downgrade(self.alembic_cfg, "0004_learning_events")
        command.upgrade(self.alembic_cfg, "head")

    def test_02_conversations_messages_summaries_lectures_and_ownership(self) -> None:
        with self.Session() as db:
            s1 = create_local_student(db, "Tutor Learner")
            s2 = Student(display_name="Other Learner")
            db.add(s2)
            db.commit()
            seed_representative_curriculum(db)
            topic = db.execute(select(Topic).where(Topic.slug == "cpp-variables-and-types")).scalar_one()

            # Multiple conversations for one student/topic
            c1 = create_conversation(db, student_id=s1.id, topic_id=topic.id, title="Chat 1")
            c2 = create_conversation(db, student_id=s1.id, topic_id=topic.id, title="Chat 2")
            self.assertEqual(len(list_conversations(db, student_id=s1.id, topic_id=topic.id)), 2)

            # Cross-student ownership enforcement
            with self.assertRaises(TutorNotFoundError):
                get_conversation(db, student_id=s2.id, conversation_id=c1.id)

            # Message validation & deterministic ordering
            with self.assertRaises(TutorValidationError):
                add_message(db, student_id=s1.id, conversation_id=c1.id, role="system", content="bad")
            with self.assertRaises(TutorValidationError):
                add_message(db, student_id=s1.id, conversation_id=c1.id, role="user", content="   ")

            add_message(db, student_id=s1.id, conversation_id=c1.id, role="user", content="Q1")
            add_message(
                db,
                student_id=s1.id,
                conversation_id=c1.id,
                role="assistant",
                content="A1",
                provenance=_prov("conversation_response", "chat_reply"),
            )
            msgs = list_messages(db, student_id=s1.id, conversation_id=c1.id, limit=10)
            self.assertEqual([m.content for m in msgs], ["Q1", "A1"])

            # Multiple immutable summaries
            add_summary(db, student_id=s1.id, conversation_id=c1.id, summary_text="S1", provenance=_prov("summary_revision", "chat_summarize"))
            add_summary(db, student_id=s1.id, conversation_id=c1.id, summary_text="S2", provenance=_prov("summary_revision", "chat_summarize"))
            self.assertEqual(len(list_summaries(db, student_id=s1.id, conversation_id=c1.id)), 2)

            # Multiple immutable lectures for same student/topic/difficulty
            save_generated_lecture(
                db,
                student_id=s1.id,
                topic_id=topic.id,
                difficulty_level="beginner",
                content={"summary_text": "L1"},
                provenance=_prov("lecture_generation", "lecture_generate"),
            )
            save_generated_lecture(
                db,
                student_id=s1.id,
                topic_id=topic.id,
                difficulty_level="beginner",
                content={"summary_text": "L2"},
                provenance=_prov("lecture_generation", "lecture_generate"),
            )
            lectures = list_generated_lectures(db, student_id=s1.id, topic_id=topic.id, difficulty_level="beginner")
            self.assertEqual(len(lectures), 2)
            self.assertEqual(c2.title, "Chat 2")


if __name__ == "__main__":
    unittest.main()
