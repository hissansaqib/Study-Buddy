from datetime import timedelta
import json
import tempfile
import unittest
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import func, select, text
from sqlalchemy.orm import sessionmaker

from app.api.assessments import (
    get_assessment_session,
    get_assessment_sessions,
    post_assessment_item_submit,
    post_assessment_session,
    post_assessment_session_complete,
)
from app.db.session import create_sqlite_engine, transaction_scope
from app.models.assessment import AssessmentAttempt, AssessmentItem, AssessmentSession
from app.models.learning_event import LearningEvent
from app.models.learning_profile import ConceptMasteryRecord, DerivedEvidence, SkillDimensionProfile
from app.models.student import Student, utc_now
from app.repositories.student_repo import create_local_student
from app.schemas.assessment import AssessmentSessionCreateRequest, AssessmentSubmitRequest
from app.services.assessment_service import (
    AssessmentNotFoundError,
    AssessmentUnavailableError,
    create_assessment_session,
    get_assessment_session_detail,
    list_assessment_sessions,
)
from app.services.curriculum_seed import seed_representative_curriculum
from app.services.llm_provider import LLMProvider, LLMRequest, LLMResponse
from app.storage_paths import resolve_storage_paths


class _StubLLMProvider(LLMProvider):
    def __init__(self, payload_text: str) -> None:
        self._payload_text = payload_text

    def is_available(self) -> bool:
        return True

    def generate(self, request: LLMRequest) -> LLMResponse:
        return LLMResponse(
            text=self._payload_text,
            model="qwen2.5-coder:7b",
            provider="ollama",
            finish_status="stop",
            duration_ms=42,
        )


class WS04AssessmentsTests(unittest.TestCase):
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
            self.student = create_local_student(db, "WS04 Learner")
            seed_representative_curriculum(db)
            self.student_id = self.student.id

    def tearDown(self) -> None:
        self.engine.dispose()
        self.temp_dir.cleanup()

    def test_01_migration_0010_downgrade_and_reupgrade(self) -> None:
        self.engine.dispose()
        command.downgrade(self.alembic_cfg, "0009_open_topic_workspace")
        eng_down = create_sqlite_engine(self.paths.database_url)
        try:
            with eng_down.connect() as conn:
                tables = {
                    r[0]
                    for r in conn.execute(
                        text("SELECT name FROM sqlite_master WHERE type='table';")
                    ).fetchall()
                }
                self.assertNotIn("assessment_sessions", tables)
                self.assertNotIn("assessment_items", tables)
                self.assertNotIn("assessment_attempts", tables)
        finally:
            eng_down.dispose()

        command.upgrade(self.alembic_cfg, "0010_assessments")
        eng_up = create_sqlite_engine(self.paths.database_url)
        try:
            with eng_up.connect() as conn:
                ver = conn.execute(text("SELECT version_num FROM alembic_version;")).fetchone()[0]
                self.assertEqual(ver, "0010_assessments")
                self.assertEqual(conn.execute(text("PRAGMA integrity_check;")).fetchone()[0], "ok")
        finally:
            eng_up.dispose()
        command.upgrade(self.alembic_cfg, "head")
        self.engine = create_sqlite_engine(self.paths.database_url)

    def test_02_mcq_canonical_grading_key_hiding_and_theoretical_evidence(self) -> None:
        with self.Session() as db:
            created = post_assessment_session(
                AssessmentSessionCreateRequest(
                    mode="mcq",
                    topic_slug="python-variables-and-types",
                    language_slug="python",
                    question_count=2,
                ),
                db=db,
            )
            self.assertEqual(created.session.status, "in_progress")
            self.assertEqual(len(created.items), 2)

            # Pre-submission payload MUST NOT leak expected_answer or explanation
            for item in created.items:
                self.assertEqual(item.source_type, "canonical")
                self.assertFalse(item.answered)
                self.assertIsNone(item.expected_answer)
                self.assertIsNone(item.explanation_text)

            # Look up authoritative keys from DB for test assertions only
            db_item0 = db.execute(select(AssessmentItem).where(AssessmentItem.id == created.items[0].id)).scalar_one()
            db_item1 = db.execute(select(AssessmentItem).where(AssessmentItem.id == created.items[1].id)).scalar_one()
            key0 = json.loads(db_item0.expected_answer_json)["correct_option_index"]
            key1 = json.loads(db_item1.expected_answer_json)["correct_option_index"]
            wrong1 = (key1 + 1) % 4

            # Submit Q1 correctly
            sub0 = post_assessment_item_submit(
                created.session.id,
                created.items[0].id,
                AssessmentSubmitRequest(idempotency_key="ws04-mcq-1", selected_option_index=key0),
                db=db,
            )
            self.assertFalse(sub0.replayed)
            self.assertTrue(sub0.item.answered)
            self.assertTrue(sub0.item.attempt.is_correct)
            self.assertIsNotNone(sub0.item.explanation_text)
            self.assertEqual(sub0.session.status, "in_progress")

            # Submit Q2 incorrectly -> auto-completes session
            sub1 = post_assessment_item_submit(
                created.session.id,
                created.items[1].id,
                AssessmentSubmitRequest(idempotency_key="ws04-mcq-2", selected_option_index=wrong1),
                db=db,
            )
            self.assertFalse(sub1.item.attempt.is_correct)
            self.assertEqual(sub1.session.status, "completed")
            self.assertEqual(sub1.session.score_pct, 50.0)
            self.assertIsNotNone(sub1.feedback)

            # Verify LearningEvents & theoretical-only SkillDimensions (zero code_execution)
            events = list(db.execute(select(LearningEvent).where(LearningEvent.student_id == self.student_id)).scalars())
            self.assertEqual(len(events), 2)
            self.assertTrue(all(e.event_type == "assessment.mcq.attempted" for e in events))

            dims = {
                row.skill_dimension
                for row in db.execute(
                    select(SkillDimensionProfile).where(SkillDimensionProfile.student_id == self.student_id)
                ).scalars()
            }
            self.assertIn("conceptual_understanding", dims)
            self.assertNotIn("code_execution", dims)
            self.assertNotIn("code_construction", dims)

            # Language separation: Python mastery created, C++ mastery untouched
            cpp_mastery = db.execute(
                select(ConceptMasteryRecord).where(
                    ConceptMasteryRecord.student_id == self.student_id,
                    ConceptMasteryRecord.language_slug == "cpp",
                )
            ).scalar_one_or_none()
            self.assertIsNone(cpp_mastery)

    def test_03_output_prediction_curated_only_normalized_grading_and_tracing_evidence(self) -> None:
        with self.Session() as db:
            # Open topic without curated output-prediction items MUST fail cleanly with 503
            with self.assertRaises(HTTPException) as exc:
                post_assessment_session(
                    AssessmentSessionCreateRequest(
                        mode="output_prediction",
                        custom_topic_title="Async Generators in Python",
                        language_slug="python",
                    ),
                    db=db,
                )
            self.assertEqual(exc.exception.status_code, 503)

            # Canonical C++ topic has curated output-prediction items
            created = post_assessment_session(
                AssessmentSessionCreateRequest(
                    mode="output_prediction",
                    topic_slug="cpp-variables-and-types",
                    language_slug="cpp",
                    question_count=1,
                ),
                db=db,
            )
            self.assertEqual(len(created.items), 1)
            item = created.items[0]
            self.assertEqual(item.source_type, "canonical")
            self.assertIsNotNone(item.code_snippet)
            self.assertIsNone(item.expected_answer)

            db_item = db.execute(select(AssessmentItem).where(AssessmentItem.id == item.id)).scalar_one()
            expected_out = json.loads(db_item.expected_answer_json)["expected_output"]

            # Submit with trailing whitespace and newline normalization
            sub = post_assessment_item_submit(
                created.session.id,
                item.id,
                AssessmentSubmitRequest(
                    idempotency_key="ws04-op-1",
                    predicted_output=f"\n{expected_out}   \r\n",
                ),
                db=db,
            )
            self.assertTrue(sub.item.attempt.is_correct)
            self.assertEqual(sub.session.status, "completed")

            ev = db.execute(
                select(LearningEvent).where(LearningEvent.id == sub.item.attempt.learning_event_id)
            ).scalar_one()
            self.assertEqual(ev.event_type, "assessment.output_prediction.attempted")

            dims = {
                row.skill_dimension
                for row in db.execute(
                    select(SkillDimensionProfile).where(SkillDimensionProfile.student_id == self.student_id)
                ).scalars()
            }
            self.assertIn("code_tracing", dims)
            self.assertNotIn("code_execution", dims)

    def test_04_ai_mcq_validation_rejection_vs_success_and_open_topic_safeguard(self) -> None:
        with self.Session() as db:
            # 1. Invalid AI candidate (duplicate options) is rejected with ZERO DB writes
            bad_provider = _StubLLMProvider(
                json.dumps(
                    {
                        "stem": "What is a closure?",
                        "options": ["Same", "Same", "Other", "Another"],
                        "correct_option_index": 0,
                        "explanation": "Bad duplicate options.",
                    }
                )
            )
            with self.assertRaises(AssessmentUnavailableError) as exc:
                create_assessment_session(
                    db,
                    student_id=self.student_id,
                    req=AssessmentSessionCreateRequest(
                        mode="mcq",
                        custom_topic_title="Python Closures",
                        language_slug="python",
                    ),
                    llm_provider=bad_provider,
                )
            self.assertEqual(exc.exception.code, "AI_INVALID_QUESTION")
            self.assertEqual(db.execute(select(func.count(AssessmentSession.id))).scalar_one(), 0)
            self.assertEqual(db.execute(select(func.count(AssessmentItem.id))).scalar_one(), 0)
            self.assertEqual(db.execute(select(func.count(LearningEvent.id))).scalar_one(), 0)

            # 2. Valid AI candidate succeeds for open topic, and does NOT create ConceptMasteryRecord
            good_provider = _StubLLMProvider(
                json.dumps(
                    {
                        "stem": "What does a Python closure capture from its enclosing scope?",
                        "options": [
                            "Variables referenced by the inner function",
                            "Only global constants",
                            "Compiled C++ pointers",
                            "Nothing at all",
                        ],
                        "correct_option_index": 0,
                        "explanation": "Closures retain bindings to free variables from enclosing scopes.",
                        "misconception_note": "Closures capture variable bindings, not just global constants.",
                    }
                )
            )
            created = create_assessment_session(
                db,
                student_id=self.student_id,
                req=AssessmentSessionCreateRequest(
                    mode="mcq",
                    custom_topic_title="Python Closures",
                    language_slug="python",
                ),
                llm_provider=good_provider,
            )
            self.assertEqual(created.items[0].source_type, "ai_generated")
            self.assertIsNone(created.items[0].concept_id)

            post_assessment_item_submit(
                created.session.id,
                created.items[0].id,
                AssessmentSubmitRequest(idempotency_key="ws04-open-1", selected_option_index=0),
                db=db,
            )
            # Unconfirmed open-topic session must NOT create ConceptMasteryRecord
            self.assertEqual(db.execute(select(func.count(ConceptMasteryRecord.id))).scalar_one(), 0)
            # But SkillDimensionProfile still receives theoretical evidence
            self.assertGreaterEqual(db.execute(select(func.count(DerivedEvidence.id))).scalar_one(), 1)

    def test_05_idempotency_duplicates_malformed_expiry_ownership_and_early_complete(self) -> None:
        with self.Session() as db:
            # Malformed request rejected by Pydantic
            with self.assertRaises(ValidationError):
                AssessmentSubmitRequest(idempotency_key="k1", selected_option_index=9)

            created = post_assessment_session(
                AssessmentSessionCreateRequest(
                    mode="mcq",
                    topic_slug="python-variables-and-types",
                    language_slug="python",
                    question_count=2,
                ),
                db=db,
            )

            # Wrong mode payload rejected (predicted_output on MCQ)
            with self.assertRaises(HTTPException) as exc_mode:
                post_assessment_item_submit(
                    created.session.id,
                    created.items[0].id,
                    AssessmentSubmitRequest(idempotency_key="bad-mode", predicted_output="42"),
                    db=db,
                )
            self.assertEqual(exc_mode.exception.status_code, 422)

            # Submit Q1
            first = post_assessment_item_submit(
                created.session.id,
                created.items[0].id,
                AssessmentSubmitRequest(idempotency_key="idem-q1", selected_option_index=1),
                db=db,
            )
            self.assertFalse(first.replayed)

            # Exact idempotent replay returns replayed=True without duplicate LearningEvent
            replay = post_assessment_item_submit(
                created.session.id,
                created.items[0].id,
                AssessmentSubmitRequest(idempotency_key="idem-q1", selected_option_index=1),
                db=db,
            )
            self.assertTrue(replay.replayed)
            self.assertEqual(db.execute(select(func.count(LearningEvent.id))).scalar_one(), 1)

            # Same idempotency key with different payload -> 409 Conflict
            with self.assertRaises(HTTPException) as exc_conflict:
                post_assessment_item_submit(
                    created.session.id,
                    created.items[0].id,
                    AssessmentSubmitRequest(idempotency_key="idem-q1", selected_option_index=0),
                    db=db,
                )
            self.assertEqual(exc_conflict.exception.status_code, 409)

            # Different key for already-answered item -> 409 Conflict
            with self.assertRaises(HTTPException) as exc_dup:
                post_assessment_item_submit(
                    created.session.id,
                    created.items[0].id,
                    AssessmentSubmitRequest(idempotency_key="idem-q1-dup", selected_option_index=1),
                    db=db,
                )
            self.assertEqual(exc_dup.exception.status_code, 409)

            # Early complete does NOT emit evidence for unanswered Q2
            completed = post_assessment_session_complete(created.session.id, db=db)
            self.assertEqual(completed.session.status, "completed")
            self.assertEqual(completed.session.answered_items, 1)
            self.assertEqual(db.execute(select(func.count(LearningEvent.id))).scalar_one(), 1)

            # Expired session rejects submission with 409
            created2 = post_assessment_session(
                AssessmentSessionCreateRequest(
                    mode="mcq",
                    topic_slug="python-control-flow",
                    language_slug="python",
                    question_count=1,
                ),
                db=db,
            )
            with transaction_scope(db):
                row2 = db.execute(select(AssessmentSession).where(AssessmentSession.id == created2.session.id)).scalar_one()
                row2.expires_at = utc_now() - timedelta(minutes=5)
            with self.assertRaises(HTTPException) as exc_exp:
                post_assessment_item_submit(
                    created2.session.id,
                    created2.items[0].id,
                    AssessmentSubmitRequest(idempotency_key="idem-exp", selected_option_index=0),
                    db=db,
                )
            self.assertEqual(exc_exp.exception.status_code, 409)

            # Student ownership isolation: another student cannot read or list prior student's session
            with transaction_scope(db):
                other = Student(display_name="Other Student", is_active=False)
                db.add(other)
            with self.assertRaises(AssessmentNotFoundError):
                get_assessment_session_detail(db, student_id=other.id, session_id=created.session.id)
            self.assertEqual(len(list_assessment_sessions(db, student_id=other.id).items), 0)


if __name__ == "__main__":
    unittest.main()
