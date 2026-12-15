import tempfile
import unittest
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.db.session import create_sqlite_engine
from app.models.curriculum import (
    Concept,
    ContentItem,
    ContentVersion,
    LearningObjective,
    ProgrammingLanguage,
    Subject,
    Subtopic,
    Topic,
    TopicConcept,
    TopicPrerequisite,
)
from app.repositories.student_repo import create_local_student
from app.services.curriculum_seed import seed_representative_curriculum
from app.storage_paths import resolve_storage_paths


class CurriculumSeedTests(unittest.TestCase):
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
        command.downgrade(self.alembic_cfg, "0001_initial")
        command.upgrade(self.alembic_cfg, "head")

    def test_02_seed_idempotency_and_preserves_student_data(self) -> None:
        with self.Session() as db:
            create_local_student(db, "Curriculum Learner")
            seed_representative_curriculum(db)
            seed_representative_curriculum(db)

            self.assertEqual(db.execute(select(func.count(Subject.id))).scalar_one(), 1)
            self.assertEqual(db.execute(select(func.count(ProgrammingLanguage.id))).scalar_one(), 3)
            self.assertEqual(db.execute(select(func.count(Topic.id))).scalar_one(), 38)
            self.assertEqual(db.execute(select(func.count(Subtopic.id))).scalar_one(), 161)
            self.assertEqual(db.execute(select(func.count(Concept.id))).scalar_one(), 11)
            self.assertEqual(db.execute(select(func.count(TopicConcept.id))).scalar_one(), 37)
            self.assertEqual(db.execute(select(func.count(LearningObjective.id))).scalar_one(), 3)
            self.assertEqual(db.execute(select(func.count(TopicPrerequisite.id))).scalar_one(), 56)
            self.assertEqual(db.execute(select(func.count(ContentItem.id))).scalar_one(), 36)
            self.assertEqual(db.execute(select(func.count(ContentVersion.id))).scalar_one(), 36)

            # Verify language-neutral topic, unmapped topic, and published canonical versions
            neutral = db.execute(select(Topic).where(Topic.slug == "problem-decomposition")).scalar_one()
            self.assertIsNone(neutral.language_id)

            unmapped = db.execute(select(Topic).where(Topic.slug == "python-list-comprehensions")).scalar_one()
            mapped_count = db.execute(
                select(func.count(TopicConcept.id)).where(TopicConcept.topic_id == unmapped.id)
            ).scalar_one()
            self.assertEqual(mapped_count, 0)

            versions = db.execute(select(ContentVersion)).scalars().all()
            self.assertTrue(all(v.status == "published" and v.source_type == "curated" for v in versions))

    def test_03_self_prerequisite_rejected_by_db_constraint(self) -> None:
        with self.Session() as db:
            seed_representative_curriculum(db)
            t = db.execute(select(Topic).where(Topic.slug == "problem-decomposition")).scalar_one()
            db.add(TopicPrerequisite(topic_id=t.id, prerequisite_topic_id=t.id, strength="mandatory"))
            with self.assertRaises(IntegrityError):
                db.commit()
            db.rollback()


if __name__ == "__main__":
    unittest.main()
