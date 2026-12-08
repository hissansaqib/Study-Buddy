import tempfile
import unittest
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.api.cross_language import get_cross_language_transfer
from app.api.curriculum import get_topic_readiness
from app.api.recommendations import get_recommendations
from app.api.revision import get_personalized_revision_queue
from app.db.session import create_sqlite_engine
from app.models.curriculum import (
    Concept,
    ProgrammingLanguage,
    Subject,
    Topic,
    TopicCompletion,
    TopicConcept,
    TopicPrerequisite,
)
from app.models.learning_event import LearningEvent
from app.models.learning_profile import ConceptMasteryRecord, LearningProfile
from app.models.student import Student
from app.repositories.student_repo import create_local_student
from app.schemas.learning_event import LearningEventCreate
from app.services.ai_context import assemble_ai_context, format_profile_context_for_prompt
from app.services.curriculum_seed import seed_representative_curriculum
from app.services.learning_event_service import record_learning_event
from app.services.prerequisite_readiness import resolve_topic_readiness
from app.storage_paths import resolve_storage_paths


class WS03ReadinessAndTransferTests(unittest.TestCase):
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

        with self.Session() as db:
            self.student = create_local_student(db, "WS03 Learner")
            seed_representative_curriculum(db)
            self.student_id = self.student.id

    def tearDown(self) -> None:
        self.engine.dispose()
        self.temp_dir.cleanup()

    def test_01_all_four_readiness_states_and_missing_vs_insufficient_explanation(self) -> None:
        with self.Session() as db:
            subj = db.execute(select(Subject).limit(1)).scalar_one()
            py_lang = db.execute(select(ProgrammingLanguage).where(ProgrammingLanguage.slug == "python")).scalar_one()

            c_known = Concept(slug="c-known", title="Known Concept", description="")
            c_dev = Concept(slug="c-dev", title="Developing Concept", description="")
            c_insuff = Concept(slug="c-insuff", title="Insufficient Concept", description="")
            c_unk = Concept(slug="c-unk", title="Unknown Concept", description="")
            db.add_all([c_known, c_dev, c_insuff, c_unk])
            db.flush()

            t_target = Topic(subject_id=subj.id, language_id=py_lang.id, slug="t-target", title="Target Topic", sort_order=99)
            t_known = Topic(subject_id=subj.id, language_id=py_lang.id, slug="t-known", title="Known Prereq", sort_order=91)
            t_dev = Topic(subject_id=subj.id, language_id=py_lang.id, slug="t-dev", title="Developing Prereq", sort_order=92)
            t_insuff = Topic(subject_id=subj.id, language_id=py_lang.id, slug="t-insuff", title="Insufficient Prereq", sort_order=93)
            t_unk = Topic(subject_id=subj.id, language_id=py_lang.id, slug="t-unk", title="Unknown Prereq", sort_order=94)
            db.add_all([t_target, t_known, t_dev, t_insuff, t_unk])
            db.flush()

            db.add_all([
                TopicConcept(topic_id=t_known.id, concept_id=c_known.id),
                TopicConcept(topic_id=t_dev.id, concept_id=c_dev.id),
                TopicConcept(topic_id=t_insuff.id, concept_id=c_insuff.id),
                TopicConcept(topic_id=t_unk.id, concept_id=c_unk.id),
                TopicPrerequisite(topic_id=t_target.id, prerequisite_topic_id=t_known.id, strength="mandatory"),
                TopicPrerequisite(topic_id=t_target.id, prerequisite_topic_id=t_dev.id, strength="mandatory"),
                TopicPrerequisite(topic_id=t_target.id, prerequisite_topic_id=t_insuff.id, strength="recommended"),
                TopicPrerequisite(topic_id=t_target.id, prerequisite_topic_id=t_unk.id, strength="mandatory"),
            ])
            db.add_all([
                ConceptMasteryRecord(
                    student_id=self.student_id,
                    concept_id=c_known.id,
                    language_slug="python",
                    mastery_state="proficient",
                    mastery_score=0.85,
                    confidence_score=0.8,
                    evidence_count=4,
                ),
                ConceptMasteryRecord(
                    student_id=self.student_id,
                    concept_id=c_dev.id,
                    language_slug="python",
                    mastery_state="developing",
                    mastery_score=0.5,
                    confidence_score=0.5,
                    evidence_count=2,
                ),
                ConceptMasteryRecord(
                    student_id=self.student_id,
                    concept_id=c_insuff.id,
                    language_slug="python",
                    mastery_state="insufficient_evidence",
                    mastery_score=0.4,
                    confidence_score=0.2,
                    evidence_count=1,
                ),
            ])
            db.commit()

            res = get_topic_readiness("t-target", db=db)
            by_slug = {p.topic_slug: p for p in res.prerequisites}
            self.assertEqual(by_slug["t-known"].readiness_state, "known")
            self.assertFalse(by_slug["t-known"].is_blocker)

            self.assertEqual(by_slug["t-dev"].readiness_state, "developing")
            self.assertTrue(by_slug["t-dev"].is_blocker)

            self.assertEqual(by_slug["t-insuff"].readiness_state, "insufficient_evidence")
            self.assertIn("missing evidence does not mean lack of understanding", by_slug["t-insuff"].explanation)
            self.assertFalse(by_slug["t-insuff"].is_blocker)  # recommended, not mandatory

            self.assertEqual(by_slug["t-unk"].readiness_state, "unknown")
            self.assertTrue(by_slug["t-unk"].is_blocker)
            self.assertEqual(res.blocker_count, 2)
            self.assertTrue(res.has_blockers)

    def test_02_transitive_chains_and_cycle_safety(self) -> None:
        with self.Session() as db:
            subj = db.execute(select(Subject).limit(1)).scalar_one()
            t_a = Topic(subject_id=subj.id, slug="chain-a", title="Chain A", sort_order=101)
            t_b = Topic(subject_id=subj.id, slug="chain-b", title="Chain B", sort_order=102)
            t_c = Topic(subject_id=subj.id, slug="chain-c", title="Chain C", sort_order=103)
            db.add_all([t_a, t_b, t_c])
            db.flush()

            # A -> B -> C and cycle C -> B
            db.add_all([
                TopicPrerequisite(topic_id=t_a.id, prerequisite_topic_id=t_b.id, strength="mandatory"),
                TopicPrerequisite(topic_id=t_b.id, prerequisite_topic_id=t_c.id, strength="mandatory"),
                TopicPrerequisite(topic_id=t_c.id, prerequisite_topic_id=t_b.id, strength="recommended"),
            ])
            db.commit()

            res = resolve_topic_readiness(db, student_id=self.student_id, topic_slug="chain-a")
            self.assertEqual([(p.topic_slug, p.depth) for p in res.prerequisites], [("chain-b", 1), ("chain-c", 2)])
            self.assertEqual(res.prerequisites[1].via_topic_slug, "chain-b")

    def test_03_language_separation_and_open_topic_unconfirmed_evidence_cannot_satisfy_prereqs(self) -> None:
        with self.Session() as db:
            py_loops = db.execute(select(Topic).where(Topic.slug == "python-control-flow")).scalar_one()
            cpp_loops = db.execute(select(Topic).where(Topic.slug == "cpp-control-flow")).scalar_one()
            cpp_prereq = db.execute(select(Topic).where(Topic.slug == "cpp-variables-and-types")).scalar_one()
            record_learning_event(
                db,
                LearningEventCreate(
                    event_type="assessment.mcq.attempted",
                    idempotency_key="ws03-open-unconfirmed",
                    source_module="tutor",
                    evidence_origin="direct_attempt",
                    language_slug="cpp",
                    topic_id=None,
                    concept_id=None,
                    outcome_status="correct",
                    details={"evaluation_method": "deterministic"},
                ),
            )

            py_var = db.execute(select(Topic).where(Topic.slug == "python-variables-and-types")).scalar_one()
            py_var_concept_ids = list(
                db.execute(select(TopicConcept.concept_id).where(TopicConcept.topic_id == py_var.id)).scalars()
            )
            # Master all concepts mapped to python-variables-and-types in PYTHON only (not C++)
            for cid in py_var_concept_ids:
                db.add(
                    ConceptMasteryRecord(
                        student_id=self.student_id,
                        concept_id=cid,
                        language_slug="python",
                        mastery_state="mastered",
                        mastery_score=0.95,
                        confidence_score=0.9,
                        evidence_count=6,
                    )
                )
            db.commit()

            # C++ prerequisite must remain unknown (Python mastery & unconfirmed open-topic evidence cannot satisfy it)
            res_cpp = resolve_topic_readiness(db, student_id=self.student_id, topic_slug=cpp_loops.slug)
            by_slug = {p.topic_slug: p for p in res_cpp.prerequisites}
            self.assertEqual(by_slug[cpp_prereq.slug].readiness_state, "unknown")
            self.assertTrue(by_slug[cpp_prereq.slug].is_blocker)

            # Meanwhile Python control flow's prerequisite (python-variables-and-types) IS known
            res_py = resolve_topic_readiness(db, student_id=self.student_id, topic_slug=py_loops.slug)
            py_by_slug = {p.topic_slug: p for p in res_py.prerequisites}
            self.assertEqual(py_by_slug["python-variables-and-types"].readiness_state, "known")

    def test_04_cross_language_transfer_valid_vs_unmapped_and_read_only_mastery(self) -> None:
        with self.Session() as db:
            var_concept = db.execute(select(Concept).where(Concept.slug == "concept-variables-and-data-types")).scalar_one()
            # Python mastered + conceptual proficient; C++ has ZERO records
            db.add_all([
                ConceptMasteryRecord(
                    student_id=self.student_id,
                    concept_id=var_concept.id,
                    language_slug="python",
                    mastery_state="mastered",
                    mastery_score=0.92,
                    confidence_score=0.9,
                    evidence_count=5,
                ),
                ConceptMasteryRecord(
                    student_id=self.student_id,
                    concept_id=var_concept.id,
                    language_slug=None,
                    mastery_state="proficient",
                    mastery_score=0.82,
                    confidence_score=0.8,
                    evidence_count=4,
                ),
            ])
            # Unmapped concept with no topic links
            unmapped = Concept(slug="concept-unmapped-ws03", title="Unmapped Concept", description="")
            db.add(unmapped)
            db.commit()

            count_before = db.execute(select(func.count(ConceptMasteryRecord.id))).scalar_one()

            # Valid complete mapping for cpp-variables-and-types
            transfer = get_cross_language_transfer(
                target_language="cpp",
                topic_slug="cpp-variables-and-types",
                concept_slug=None,
                db=db,
            )
            self.assertEqual(transfer.source_language, "python")
            self.assertEqual(transfer.target_language, "cpp")
            self.assertEqual(len(transfer.items), 1)
            item = transfer.items[0]
            self.assertEqual(item.mapping_status, "complete")
            self.assertTrue(item.transfer_eligible)
            self.assertEqual(item.source_language_mastery.mastery_state, "mastered")
            self.assertEqual(item.target_language_mastery.mastery_state, "insufficient_evidence")
            self.assertEqual(item.target_language_mastery.evidence_count, 0)
            self.assertTrue(len(item.key_differences) > 0)

            # Unmapped concept never infers transfer
            unmapped_res = get_cross_language_transfer(
                target_language="cpp",
                topic_slug=None,
                concept_slug="concept-unmapped-ws03",
                db=db,
            )
            self.assertEqual(unmapped_res.items[0].mapping_status, "unmapped")
            self.assertFalse(unmapped_res.items[0].transfer_eligible)

            # Strictly read-only: zero mastery records added or mutated
            self.assertEqual(db.execute(select(func.count(ConceptMasteryRecord.id))).scalar_one(), count_before)

    def test_05_ai_context_transfer_notes_and_recommendation_revision_integration(self) -> None:
        with self.Session() as db:
            var_concept = db.execute(select(Concept).where(Concept.slug == "concept-variables-and-data-types")).scalar_one()
            db.add(
                LearningProfile(
                    student_id=self.student_id,
                    overall_progress_pct=30.0,
                    theoretical_score=0.75,
                    practical_score=0.40,
                    confidence_level="medium",
                )
            )
            db.add(
                ConceptMasteryRecord(
                    student_id=self.student_id,
                    concept_id=var_concept.id,
                    language_slug="python",
                    mastery_state="mastered",
                    mastery_score=0.95,
                    confidence_score=0.9,
                    evidence_count=6,
                )
            )
            db.commit()

            ctx = assemble_ai_context(
                db,
                context_type="lecture_generation",
                topic_slug="cpp-variables-and-types",
                language_slug="cpp",
                include_learning_profile=True,
            )
            self.assertIsNotNone(ctx.profile_summary)
            assert ctx.profile_summary is not None
            # Target-language concept_masteries does NOT contain Python mastery
            self.assertEqual(ctx.profile_summary.concept_masteries, ())
            # Transfer notes surface prior Python familiarity cleanly
            self.assertTrue(any("python" in note.lower() for note in ctx.profile_summary.transfer_notes))
            self.assertIn("CrossLangTransfer:", format_profile_context_for_prompt(ctx))

            # Existing recommendation & personalized revision endpoints remain integrated & healthy
            recs = get_recommendations(category=None, language_slug=None, db=db)
            self.assertGreaterEqual(len(recs.items), 1)
            rev_q = get_personalized_revision_queue(language_slug="cpp", limit=5, include_suppressed=False, db=db)
            self.assertIsInstance(rev_q.items, list)

    def test_06_ownership_and_missing_target_errors(self) -> None:
        with self.Session() as db:
            with self.assertRaises(HTTPException) as exc1:
                get_topic_readiness("nonexistent-topic", db=db)
            self.assertEqual(exc1.exception.status_code, 404)

            with self.assertRaises(HTTPException) as exc2:
                get_cross_language_transfer(target_language="cpp", topic_slug=None, concept_slug=None, db=db)
            self.assertEqual(exc2.exception.status_code, 422)

            with self.assertRaises(HTTPException) as exc3:
                get_cross_language_transfer(target_language="cpp", topic_slug="nonexistent-topic", concept_slug=None, db=db)
            self.assertEqual(exc3.exception.status_code, 404)

            # Student-scoped isolation: another student's completion does NOT satisfy local student's readiness
            other = Student(display_name="Other Student")
            db.add(other)
            db.flush()
            py_var = db.execute(select(Topic).where(Topic.slug == "python-variables-and-types")).scalar_one()
            db.add(TopicCompletion(student_id=other.id, topic_id=py_var.id))
            db.commit()

            local_readiness = get_topic_readiness("python-control-flow", db=db)
            self.assertEqual(local_readiness.prerequisites[0].readiness_state, "unknown")


if __name__ == "__main__":
    unittest.main()
