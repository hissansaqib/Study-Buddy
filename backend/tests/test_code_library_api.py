from pathlib import Path
import tempfile
import unittest

from alembic import command
from alembic.config import Config
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker

from app.api.code_library import (
    delete_code_library_entry,
    get_code_library,
    get_code_library_entry,
    patch_code_library_entry,
    post_code_library_entry,
)
from app.models.curriculum import Concept, ProgrammingLanguage, Subject, Topic
from app.models.learning_event import LearningEvent
from app.models.student import Student
from app.schemas.code_library import CodeLibraryEntryCreate, CodeLibraryEntryUpdate


def _alembic_cfg(db_url: str) -> Config:
    backend_dir = Path(__file__).resolve().parents[1]
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


class CodeLibraryApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "test_code_lib_api.db"
        self.db_url = f"sqlite:///{self.db_path}"
        command.upgrade(_alembic_cfg(self.db_url), "head")
        self.engine = create_engine(self.db_url, connect_args={"check_same_thread": False})

        @event.listens_for(self.engine, "connect")
        def _fk_on(dbapi_conn, _conn_record):
            dbapi_conn.execute("PRAGMA foreign_keys=ON")

        self.SessionLocal = sessionmaker(bind=self.engine, autoflush=False, autocommit=False)

        with self.SessionLocal() as db:
            subj = Subject(slug="programming", title="Programming", sort_order=1)
            py = ProgrammingLanguage(slug="python", name="Python", sort_order=1)
            concept = Concept(slug="loops", title="Loops")
            db.add_all([subj, py, concept])
            db.flush()
            topic = Topic(subject_id=subj.id, language_id=py.id, slug="py-loops", title="Python Loops", difficulty_level="beginner", sort_order=1)
            db.add(topic)
            db.commit()
            self.topic_id = topic.id
            self.concept_id = concept.id

    def tearDown(self) -> None:
        self.engine.dispose()
        self._tmp.cleanup()

    def _create_active_student(self, name="Active") -> str:
        with self.SessionLocal() as db:
            s = Student(display_name=name, is_active=True)
            db.add(s)
            db.commit()
            return s.id

    def test_validation_utf8_multibyte_and_extra_fields(self) -> None:
        # 4-byte emoji * 8193 = 32772 bytes > 32768
        with self.assertRaises(ValidationError):
            CodeLibraryEntryCreate(title="Big", language_slug="python", code="😀" * 8193)
        with self.assertRaises(ValidationError):
            CodeLibraryEntryCreate(title="   ", language_slug="python", code="print(1)")
        with self.assertRaises(ValidationError):
            CodeLibraryEntryCreate(title="Bad", language_slug="python", code="print(1)", student_id="forged")  # type: ignore[call-arg]

    def test_crud_search_filter_and_no_fabricated_events(self) -> None:
        self._create_active_student()
        with self.SessionLocal() as db:
            created = post_code_library_entry(
                CodeLibraryEntryCreate(
                    title="Loop Demo",
                    description="Prints numbers",
                    language_slug="python",
                    code="for i in range(3): print(i)",
                    tags=["loops", "basics"],
                    topic_id=self.topic_id,
                    concept_id=self.concept_id,
                ),
                db=db,
            )
            self.assertEqual(created.title, "Loop Demo")
            self.assertEqual(created.tags, ["loops", "basics"])

            # Search & filter
            res_q = get_code_library(q="numbers", language_slug="python", topic_id=self.topic_id, concept_id=self.concept_id, tag="LOOPS", db=db)
            self.assertEqual(len(res_q.items), 1)
            res_cpp = get_code_library(q=None, language_slug="cpp", topic_id=None, concept_id=None, tag=None, db=db)
            self.assertEqual(len(res_cpp.items), 0)

            # GET & PATCH
            fetched = get_code_library_entry(created.id, db=db)
            self.assertEqual(fetched.id, created.id)

            updated = patch_code_library_entry(
                created.id,
                CodeLibraryEntryUpdate(title="Loop Demo v2", topic_id=None),
                db=db,
            )
            self.assertEqual(updated.title, "Loop Demo v2")
            self.assertIsNone(updated.topic_id)
            self.assertEqual(updated.concept_id, self.concept_id)

            # DELETE
            del_resp = delete_code_library_entry(created.id, db=db)
            self.assertEqual(del_resp.status_code, 204)

            with self.assertRaises(HTTPException) as ctx_404:
                get_code_library_entry(created.id, db=db)
            self.assertEqual(ctx_404.exception.status_code, 404)
            self.assertEqual(ctx_404.exception.detail["code"], "CODE_ENTRY_NOT_FOUND")

            # No fabricated LearningEvents
            events = db.execute(select(LearningEvent)).scalars().all()
            self.assertEqual(len(events), 0)

    def test_invalid_curriculum_ref_returns_422(self) -> None:
        self._create_active_student()
        with self.SessionLocal() as db:
            with self.assertRaises(HTTPException) as ctx:
                post_code_library_entry(
                    CodeLibraryEntryCreate(
                        title="Bad Ref",
                        language_slug="cpp",
                        code="int main(){return 0;}",
                        topic_id="non-existent-topic",
                    ),
                    db=db,
                )
            self.assertEqual(ctx.exception.status_code, 422)
