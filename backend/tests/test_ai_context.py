import tempfile
import unittest
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy.orm import sessionmaker

from app.db.session import create_sqlite_engine
from app.repositories.student_repo import create_local_student
from app.services.ai_context import (
    ContextSourceRef,
    ConversationTurn,
    MAX_HISTORY_TURNS,
    assemble_ai_context,
)
from app.services.curriculum_seed import seed_representative_curriculum
from app.storage_paths import resolve_storage_paths


class AIContextTests(unittest.TestCase):
    def test_diagnostic_context_is_context_free_and_deterministic(self) -> None:
        c1 = assemble_ai_context(context_type="diagnostic", explicit_facts={"b": "2", "a": "1"})
        c2 = assemble_ai_context(context_type="diagnostic", explicit_facts={"a": "1", "b": "2"})
        self.assertEqual(c1, c2)
        self.assertIsNone(c1.curriculum)
        self.assertEqual(c1.explicit_facts, (("a", "1"), ("b", "2")))
        self.assertEqual(c1.provenance, (ContextSourceRef("diagnostic", "context_free"),))

    def test_explicit_curriculum_topic_and_missing_topic_handling(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            paths = resolve_storage_paths({"LOCALAPPDATA": tmp})
            paths.db_path.parent.mkdir(parents=True, exist_ok=True)
            backend_dir = Path(__file__).resolve().parents[1]
            cfg = Config(str(backend_dir / "alembic.ini"))
            cfg.set_main_option("script_location", str(backend_dir / "alembic"))
            cfg.set_main_option("sqlalchemy.url", paths.database_url)
            command.upgrade(cfg, "head")

            eng = create_sqlite_engine(paths.database_url)
            try:
                Session = sessionmaker(autocommit=False, autoflush=False, bind=eng)
                with Session() as db:
                    seed_representative_curriculum(db)

                    ctx = assemble_ai_context(db, context_type="topic_preview", topic_slug="cpp-variables-and-types")
                    self.assertIsNotNone(ctx.curriculum)
                    self.assertEqual(ctx.curriculum.topic_slug, "cpp-variables-and-types")
                    self.assertEqual(ctx.curriculum.language_slug, "cpp")
                    self.assertEqual(ctx.provenance[0].source_type, "curriculum_topic")

                    missing = assemble_ai_context(db, context_type="topic_preview", topic_slug="nonexistent")
                    self.assertIsNone(missing.curriculum)
                    self.assertEqual(missing.provenance, ())

                    # Student preferences + bounded permanent conversation history
                    create_local_student(db, "Context Learner")
                    turns = [
                        ConversationTurn(role="student", content=f"msg {i}", created_at="2026-12-07T00:00:00Z")
                        for i in range(MAX_HISTORY_TURNS + 5)
                    ]
                    full_ctx = assemble_ai_context(
                        db,
                        context_type="tutor_chat",
                        topic_slug="cpp-variables-and-types",
                        include_student_preferences=True,
                        conversation_history=turns,
                    )
                    self.assertIsNotNone(full_ctx.preferences)
                    self.assertEqual(full_ctx.preferences.preferred_language, "python")
                    self.assertEqual(len(full_ctx.conversation_history), MAX_HISTORY_TURNS)
                    self.assertEqual(full_ctx.conversation_history[0].content, "msg 5")
            finally:
                eng.dispose()


if __name__ == "__main__":
    unittest.main()
