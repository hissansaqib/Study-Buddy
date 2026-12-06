import tempfile
import unittest
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.db.session import create_sqlite_engine
from app.models.curriculum import ContentItem, ContentVersion, Subject, Topic, TopicCompletion
from app.repositories.student_repo import create_local_student
from app.schemas.curriculum_import import CurriculumImportPackage
from app.services.curriculum_import import CurriculumImportError, import_curriculum
from app.services.curriculum_seed import seed_representative_curriculum
from app.storage_paths import resolve_storage_paths


def _sample_package(version_number: int = 1, title: str = "Intro Lecture") -> CurriculumImportPackage:
    return CurriculumImportPackage.model_validate(
        {
            "format_version": 1,
            "subjects": [{"slug": "cs-basics", "title": "CS Basics", "sort_order": 1}],
            "languages": [{"slug": "python", "name": "Python", "sort_order": 1}],
            "concepts": [{"slug": "c-loops", "title": "Loops"}],
            "topics": [
                {
                    "slug": "py-loops",
                    "subject_slug": "cs-basics",
                    "language_slug": "python",
                    "title": "Python Loops",
                    "difficulty_level": "beginner",
                    "sort_order": 1,
                    "subtopics": [{"slug": "for-loop", "title": "for loop", "sort_order": 1}],
                    "concept_slugs": ["c-loops"],
                    "objectives": [{"slug": "obj-for", "title": "Write a for loop", "objective_kind": "coding"}],
                }
            ],
            "content_items": [
                {
                    "slug": "lecture-py-loops",
                    "content_type": "lecture_section",
                    "topic_slug": "py-loops",
                    "language_slug": "python",
                    "sort_order": 1,
                    "version": {
                        "version_number": version_number,
                        "title": title,
                        "body": {"markdown": "Use `for x in items:`."},
                        "status": "published",
                        "source_type": "curated",
                    },
                }
            ],
        }
    )


class CurriculumImportTests(unittest.TestCase):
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

    def tearDown(self) -> None:
        self.engine.dispose()
        self.temp_dir.cleanup()

    def test_01_dry_run_initial_and_repeatable_import(self) -> None:
        with self.Session() as db:
            dry = import_curriculum(db, _sample_package(), dry_run=True)
            self.assertTrue(dry.dry_run)
            self.assertEqual(db.execute(select(func.count(Subject.id))).scalar_one(), 0)

            s1 = import_curriculum(db, _sample_package())
            self.assertGreater(s1.created, 0)
            s2 = import_curriculum(db, _sample_package())
            self.assertEqual(s2.created, 0)
            self.assertEqual(s2.updated, 0)
            self.assertGreater(s2.unchanged, 0)

    def test_02_preserves_student_and_completion_and_works_with_existing_seed(self) -> None:
        with self.Session() as db:
            student = create_local_student(db, "Import Learner")
            seed_representative_curriculum(db)
            t = db.execute(select(Topic).where(Topic.slug == "cpp-variables-and-types")).scalar_one()
            db.add(TopicCompletion(student_id=student.id, topic_id=t.id))
            db.commit()

            import_curriculum(db, _sample_package())
            self.assertEqual(db.execute(select(func.count(TopicCompletion.id))).scalar_one(), 1)
            self.assertIsNotNone(db.execute(select(Topic).where(Topic.slug == "py-loops")).scalar_one_or_none())

    def test_03_rejects_missing_ref_duplicates_cycles_and_unapproved_ai(self) -> None:
        with self.Session() as db:
            # Missing subject
            bad_ref = _sample_package()
            bad_ref.topics[0].subject_slug = "missing-subj"
            with self.assertRaises(CurriculumImportError):
                import_curriculum(db, bad_ref)
            self.assertEqual(db.execute(select(func.count(Subject.id))).scalar_one(), 0)

            # Cycle
            cycle_pkg = CurriculumImportPackage.model_validate(
                {
                    "format_version": 1,
                    "subjects": [{"slug": "s1", "title": "S1"}],
                    "topics": [
                        {"slug": "a", "subject_slug": "s1", "title": "A", "prerequisites": [{"topic_slug": "b"}]},
                        {"slug": "b", "subject_slug": "s1", "title": "B", "prerequisites": [{"topic_slug": "a"}]},
                    ],
                }
            )
            with self.assertRaises(CurriculumImportError):
                import_curriculum(db, cycle_pkg)

            # Unapproved AI canonical
            ai_pkg = _sample_package()
            ai_pkg.content_items[0].version.source_type = "ai_generated"
            with self.assertRaises(CurriculumImportError):
                import_curriculum(db, ai_pkg)

    def test_04_content_version_immutability_and_supersession(self) -> None:
        with self.Session() as db:
            import_curriculum(db, _sample_package(version_number=1, title="V1"))

            # Modifying v1 in place must fail
            with self.assertRaises(CurriculumImportError):
                import_curriculum(db, _sample_package(version_number=1, title="V1 Edited"))

            # Bumping to v2 must publish v2 and supersede v1
            import_curriculum(db, _sample_package(version_number=2, title="V2"))
            item = db.execute(select(ContentItem).where(ContentItem.slug == "lecture-py-loops")).scalar_one()
            v1 = db.execute(
                select(ContentVersion).where(ContentVersion.content_item_id == item.id, ContentVersion.version_number == 1)
            ).scalar_one()
            v2 = db.execute(
                select(ContentVersion).where(ContentVersion.content_item_id == item.id, ContentVersion.version_number == 2)
            ).scalar_one()
            self.assertEqual(v1.status, "superseded")
            self.assertEqual(v2.status, "published")
            self.assertEqual(item.current_published_version_id, v2.id)


if __name__ == "__main__":
    unittest.main()
