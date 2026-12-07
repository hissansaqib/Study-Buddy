from pathlib import Path
import json
import tempfile
import unittest

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, event, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.models.code_library import CodeLibraryEntry
from app.models.curriculum import Concept, ProgrammingLanguage, Subject, Topic
from app.models.student import Student


def _alembic_cfg(db_url: str) -> Config:
    backend_dir = Path(__file__).resolve().parents[1]
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


class CodeLibraryModelsAndMigrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "test_code_library.db"
        self.db_url = f"sqlite:///{self.db_path}"
        self.cfg = _alembic_cfg(self.db_url)
        command.upgrade(self.cfg, "head")
        self.engine = create_engine(self.db_url, connect_args={"check_same_thread": False})

        @event.listens_for(self.engine, "connect")
        def _fk_on(dbapi_conn, _conn_record):
            dbapi_conn.execute("PRAGMA foreign_keys=ON")

        self.SessionLocal = sessionmaker(bind=self.engine, autoflush=False, autocommit=False)

    def tearDown(self) -> None:
        self.engine.dispose()
        self._tmp.cleanup()

    def test_migration_upgrade_downgrade_reupgrade(self) -> None:
        inspector = inspect(self.engine)
        self.assertIn("code_library_entries", inspector.get_table_names())
        index_names = {idx["name"] for idx in inspector.get_indexes("code_library_entries")}
        self.assertTrue({"ix_code_library_student_lang", "ix_code_library_student_updated"}.issubset(index_names))

        command.downgrade(self.cfg, "0007_recommendations")
        self.assertNotIn("code_library_entries", inspect(self.engine).get_table_names())

        command.upgrade(self.cfg, "head")
        self.assertIn("code_library_entries", inspect(self.engine).get_table_names())

    def test_create_retrieve_curriculum_refs_and_student_fk_restrict(self) -> None:
        with self.SessionLocal() as db:
            student = Student(display_name="Code Student")
            subj = Subject(slug="programming", title="Programming", sort_order=1)
            py = ProgrammingLanguage(slug="python", name="Python", sort_order=1)
            concept = Concept(slug="loops", title="Loops")
            db.add_all([student, subj, py, concept])
            db.flush()
            topic = Topic(subject_id=subj.id, language_id=py.id, slug="py-loops", title="Python Loops", difficulty_level="beginner", sort_order=1)
            db.add(topic)
            db.flush()

            entry = CodeLibraryEntry(
                student_id=student.id,
                title="For Loop Example",
                description="Basic loop",
                language_slug="python",
                code="for i in range(5):\n    print(i)\n",
                tags_json=json.dumps(["loops", "beginner"]),
                topic_id=topic.id,
                concept_id=concept.id,
            )
            db.add(entry)
            db.commit()
            db.refresh(entry)

            self.assertIsNotNone(entry.id)
            self.assertEqual(entry.language_slug, "python")
            self.assertEqual(entry.topic_id, topic.id)
            self.assertEqual(entry.concept_id, concept.id)

            db.delete(student)
            with self.assertRaises(IntegrityError):
                db.commit()
            db.rollback()

    def test_constraints_reject_invalid_language_and_oversized_code(self) -> None:
        with self.SessionLocal() as db:
            student = Student(display_name="Constraint Student")
            db.add(student)
            db.flush()

            bad_lang = CodeLibraryEntry(
                student_id=student.id,
                title="Java",
                language_slug="java",
                code="class A {}",
            )
            db.add(bad_lang)
            with self.assertRaises(IntegrityError):
                db.commit()
            db.rollback()

            oversized = CodeLibraryEntry(
                student_id=student.id,
                title="Too Big",
                language_slug="python",
                code="a" * 32769,
            )
            db.add(oversized)
            with self.assertRaises(IntegrityError):
                db.commit()
            db.rollback()
