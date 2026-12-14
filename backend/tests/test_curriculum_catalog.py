from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import func, select, text
from sqlalchemy.orm import sessionmaker

from app.db.session import create_sqlite_engine, transaction_scope
from app.models.ai_tutor import TopicConversation
from app.models.assessment import AssessmentItem, AssessmentSession
from app.models.curriculum import (
    Concept,
    ProgrammingLanguage,
    Subtopic,
    Topic,
    TopicCompletion,
    TopicConcept,
    TopicPrerequisite,
)
from app.models.learning_event import LearningEvent
from app.models.learning_profile import SubtopicMasteryRecord
from app.models.student import utc_now
from app.repositories.student_repo import create_local_student
from app.schemas.learning_event import CANONICAL_EVENT_TYPES
from app.services.curriculum_catalog import (
    CONCEPT_CATALOG,
    CURRICULUM_TOPICS,
    PrerequisiteSpec,
    SubtopicSpec,
    TopicSpec,
    validate_curriculum_catalog,
)
from app.services.curriculum_seed import seed_representative_curriculum, sync_curriculum_on_startup
from app.storage_paths import resolve_storage_paths


class CurriculumCatalogAndMigration0014Tests(unittest.TestCase):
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

    def test_01_catalog_counts_weights_shared_concepts_and_dag_validation(self) -> None:
        validate_curriculum_catalog()

        with self.Session() as db:
            seed_representative_curriculum(db)

            py_id = db.execute(select(ProgrammingLanguage.id).where(ProgrammingLanguage.slug == "python")).scalar_one()
            cpp_id = db.execute(select(ProgrammingLanguage.id).where(ProgrammingLanguage.slug == "cpp")).scalar_one()
            java_id = db.execute(select(ProgrammingLanguage.id).where(ProgrammingLanguage.slug == "java")).scalar_one()

            py_topics = db.execute(select(Topic).where(Topic.language_id == py_id)).scalars().all()
            cpp_topics = db.execute(select(Topic).where(Topic.language_id == cpp_id)).scalars().all()
            java_topics = db.execute(select(Topic).where(Topic.language_id == java_id)).scalars().all()
            neutral_topics = db.execute(select(Topic).where(Topic.language_id.is_(None))).scalars().all()

            self.assertEqual(len(py_topics), 12)
            self.assertEqual(len(cpp_topics), 13)
            self.assertEqual(len(java_topics), 12)
            self.assertEqual(len(neutral_topics), 1)
            self.assertEqual(len(py_topics) + len(cpp_topics) + len(java_topics) + len(neutral_topics), 38)

            all_subtopics = db.execute(select(Subtopic)).scalars().all()
            self.assertEqual(len(all_subtopics), 161)
            for sub in all_subtopics:
                self.assertGreaterEqual(sub.mcq_weight, 0)
                self.assertLessEqual(sub.mcq_weight, 70)
                self.assertGreaterEqual(sub.coding_weight, 0)
                self.assertLessEqual(sub.coding_weight, 70)
                self.assertEqual(sub.mcq_weight + sub.coding_weight, 70)

            # python-list-comprehensions remains Python-only / unmapped
            py_comp = db.execute(select(Topic).where(Topic.slug == "python-list-comprehensions")).scalar_one()
            self.assertEqual(
                db.execute(select(func.count(TopicConcept.id)).where(TopicConcept.topic_id == py_comp.id)).scalar_one(),
                0,
            )

            # Shared concepts link across Python, C++, and Java
            c_vars = db.execute(select(Concept).where(Concept.slug == "concept-variables-and-data-types")).scalar_one()
            mapped_langs = {
                db.execute(select(ProgrammingLanguage.slug).where(ProgrammingLanguage.id == t.language_id)).scalar_one()
                for t in db.execute(
                    select(Topic).join(TopicConcept, TopicConcept.topic_id == Topic.id).where(
                        TopicConcept.concept_id == c_vars.id
                    )
                ).scalars()
            }
            self.assertEqual(mapped_langs, {"python", "cpp", "java"})

        # Synthetic cycle in prerequisite graph must be rejected
        cyclic_topics = (
            TopicSpec(
                slug="a",
                title="A",
                description="",
                language_slug="python",
                difficulty_level="beginner",
                stage="foundations",
                sort_order=1,
                subtopics=(SubtopicSpec("a1", "A1", 30, 40),),
                prerequisites=(PrerequisiteSpec("b"),),
            ),
            TopicSpec(
                slug="b",
                title="B",
                description="",
                language_slug="python",
                difficulty_level="beginner",
                stage="foundations",
                sort_order=2,
                subtopics=(SubtopicSpec("b1", "B1", 30, 40),),
                prerequisites=(PrerequisiteSpec("a"),),
            ),
        )
        with self.assertRaises(ValueError):
            validate_curriculum_catalog(topics=cyclic_topics, concepts=CONCEPT_CATALOG)

    def test_02_idempotent_reseed_preserves_student_and_mastery_rows(self) -> None:
        with self.Session() as db:
            student = create_local_student(db, "Catalog Learner")
            seed_representative_curriculum(db)

            py_vars = db.execute(select(Topic).where(Topic.slug == "python-variables-and-types")).scalar_one()
            sub = db.execute(select(Subtopic).where(Subtopic.topic_id == py_vars.id).limit(1)).scalar_one()
            with transaction_scope(db):
                db.add(TopicCompletion(student_id=student.id, topic_id=py_vars.id))
                db.add(
                    SubtopicMasteryRecord(
                        student_id=student.id,
                        subtopic_id=sub.id,
                        language_slug="python",
                        theory_score=20.0,
                        theory_source="chat_studied",
                        mcq_score=25.0,
                        coding_score=30.0,
                        total_percent=75.0,
                    )
                )

            # Re-seed twice and verify student activity rows are preserved untouched
            seed_representative_curriculum(db)
            seed_representative_curriculum(db)

            self.assertEqual(db.execute(select(func.count(TopicCompletion.id))).scalar_one(), 1)
            mastery = db.execute(select(SubtopicMasteryRecord)).scalar_one()
            self.assertEqual(mastery.total_percent, 75.0)
            self.assertEqual(mastery.theory_source, "chat_studied")

    def test_03_migration_0014_clean_downgrade_and_fail_closed_guards(self) -> None:
        self.assertIn("tutor.subtopic.studied", CANONICAL_EVENT_TYPES)
        self.assertIn("curriculum.prerequisite.self_declared", CANONICAL_EVENT_TYPES)

        # Clean downgrade when no 0014 activity rows exist
        self.engine.dispose()
        command.downgrade(self.alembic_cfg, "0013_pdf_documents")
        command.upgrade(self.alembic_cfg, "0014_curriculum_mastery_engine")
        self.engine = create_sqlite_engine(self.paths.database_url)
        self.Session = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)

        # Guard 1: SubtopicMasteryRecord blocks downgrade
        with self.Session() as db:
            student = create_local_student(db, "Guard 0014")
            seed_representative_curriculum(db)
            sub = db.execute(select(Subtopic).limit(1)).scalar_one()
            with transaction_scope(db):
                db.add(
                    SubtopicMasteryRecord(
                        student_id=student.id,
                        subtopic_id=sub.id,
                        language_slug="python",
                    )
                )
        self.engine.dispose()
        with self.assertRaises(RuntimeError) as ctx:
            command.downgrade(self.alembic_cfg, "0013_pdf_documents")
        self.assertIn("subtopic_mastery_records=1", str(ctx.exception))

        # Clear mastery record, then verify TopicConversation.subtopic_id blocks downgrade
        self.engine = create_sqlite_engine(self.paths.database_url)
        self.Session = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)
        with self.Session() as db:
            sub = db.execute(select(Subtopic).limit(1)).scalar_one()
            student_id = db.execute(text("SELECT id FROM students LIMIT 1")).scalar_one()
            with transaction_scope(db):
                db.execute(text("DELETE FROM subtopic_mastery_records"))
                db.execute(
                    text(
                        "INSERT INTO topic_conversations "
                        "(id, student_id, subtopic_id, title, custom_topic_title, language_slug, "
                        "detected_concept_slugs_json, custom_concept_labels_json, resolved_prerequisites_json, "
                        "created_at, updated_at) "
                        "VALUES (:id, :sid, :sub_id, 'Subtopic chat', 'Subtopic', 'python', '[]', '[]', '[]', "
                        "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                    ),
                    {"id": "0014-guard-conv", "sid": student_id, "sub_id": sub.id},
                )
        self.engine.dispose()
        with self.assertRaises(RuntimeError) as ctx2:
            command.downgrade(self.alembic_cfg, "0013_pdf_documents")
        self.assertIn("topic_conversations=1", str(ctx2.exception))

        # Clear conversation, then verify AssessmentSession(assessment_scope='language_grand') + AssessmentItem.subtopic_id block
        self.engine = create_sqlite_engine(self.paths.database_url)
        self.Session = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)
        with self.Session() as db:
            sub = db.execute(select(Subtopic).limit(1)).scalar_one()
            student_id = db.execute(text("SELECT id FROM students LIMIT 1")).scalar_one()
            with transaction_scope(db):
                db.execute(text("DELETE FROM topic_conversations"))
                sess = AssessmentSession(
                    student_id=student_id,
                    assessment_mode="mcq",
                    assessment_scope="language_grand",
                    language_slug="python",
                )
                db.add(sess)
                db.flush()
                db.add(
                    AssessmentItem(
                        session_id=sess.id,
                        item_index=0,
                        item_type="mcq",
                        source_type="canonical",
                        subtopic_id=sub.id,
                        prompt_text="Q?",
                        expected_answer_json="0",
                        explanation_text="Exp",
                    )
                )
        self.engine.dispose()
        with self.assertRaises(RuntimeError) as ctx3:
            command.downgrade(self.alembic_cfg, "0013_pdf_documents")
        self.assertIn("assessment_sessions=1", str(ctx3.exception))
        self.assertIn("assessment_items=1", str(ctx3.exception))

        # Clear assessment rows, then verify new LearningEvent.event_type blocks downgrade
        self.engine = create_sqlite_engine(self.paths.database_url)
        self.Session = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)
        with self.Session() as db:
            student_id = db.execute(text("SELECT id FROM students LIMIT 1")).scalar_one()
            with transaction_scope(db):
                db.execute(text("DELETE FROM assessment_items"))
                db.execute(text("DELETE FROM assessment_sessions"))
                db.add(
                    LearningEvent(
                        student_id=student_id,
                        event_type="tutor.subtopic.studied",
                        schema_version=1,
                        idempotency_key="sub-studied-1",
                        payload_hash="a" * 64,
                        occurred_at=utc_now(),
                        source_module="tutor",
                        evidence_origin="system_derived",
                        details_json="{}",
                    )
                )
        self.engine.dispose()
        with self.assertRaises(RuntimeError) as ctx4:
            command.downgrade(self.alembic_cfg, "0013_pdf_documents")
        self.assertIn("learning_events=1", str(ctx4.exception))

    def test_04_startup_curriculum_sync_skips_missing_or_outdated_db_and_syncs_head(self) -> None:
        # 1. Missing DB is never created
        missing_db = self.root / "missing" / "study_buddy.db"
        self.assertFalse(sync_curriculum_on_startup(missing_db))
        self.assertFalse(missing_db.exists())

        # 2. Outdated DB is skipped without modifying schema
        old_db = self.root / "old.db"
        old_cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        old_cfg.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
        old_cfg.set_main_option("sqlalchemy.url", f"sqlite:///{old_db.as_posix()}")
        command.upgrade(old_cfg, "0013_pdf_documents")
        self.assertFalse(sync_curriculum_on_startup(old_db))

        # 3. DB at Alembic head is synced idempotently
        self.assertTrue(sync_curriculum_on_startup(self.paths.db_path))
        with self.Session() as db:
            self.assertEqual(db.execute(select(func.count(Topic.id))).scalar_one(), 38)
            self.assertEqual(db.execute(select(func.count(Subtopic.id))).scalar_one(), 161)


if __name__ == "__main__":
    unittest.main()
