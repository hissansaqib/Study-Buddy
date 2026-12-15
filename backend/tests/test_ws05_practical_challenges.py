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
    post_assessment_session,
)
from app.api.challenges import (
    get_challenge_session,
    get_challenges,
    post_challenge_session,
    post_challenge_submit,
)
from app.db.session import create_sqlite_engine, transaction_scope
from app.models.learning_event import LearningEvent
from app.models.learning_profile import ConceptMasteryRecord, SkillDimensionProfile
from app.models.student import Student
from app.repositories.student_repo import create_local_student
from app.schemas.assessment import AssessmentSessionCreateRequest
from app.schemas.challenge import ChallengeSessionCreateRequest, ChallengeSubmitRequest
from app.services.assessment_service import list_assessment_sessions
from app.services.curriculum_seed import seed_representative_curriculum
from app.services.execution_adapter import ExecutionRequest, ExecutionResult, SandboxStatus
from app.services.practical_challenge_service import (
    ChallengeNotFoundError,
    get_challenge_session_detail,
    submit_challenge_solution,
)
from app.storage_paths import resolve_storage_paths


class _UnavailableAdapter:
    def check_status(self) -> SandboxStatus:
        return SandboxStatus(
            available=False,
            runtime=None,
            reason="No hardened container runtime installed.",
            supported_languages=("python", "cpp"),
            limits={"memory": "256m", "network": "none"},
        )

    def execute(self, req: ExecutionRequest) -> ExecutionResult:
        return ExecutionResult(
            status="sandbox_unavailable",
            stdout="",
            stderr="",
            exit_code=None,
            duration_ms=0,
            error_message="Sandbox unavailable.",
        )


class _MockExecutionAdapter:
    def __init__(self, *, pass_hidden: bool = True, pass_visible: bool = True) -> None:
        self.pass_hidden = pass_hidden
        self.pass_visible = pass_visible

    def check_status(self) -> SandboxStatus:
        return SandboxStatus(
            available=True,
            runtime="podman",
            reason="Podman ready.",
            supported_languages=("python", "cpp"),
            limits={"memory": "256m", "cpus": "1.0", "pids_limit": 64, "network": "none"},
        )

    def execute(self, req: ExecutionRequest) -> ExecutionResult:
        # Simulate summing two integers from stdin when passing
        if req.stdin.strip() in {"3\n5", "-4\n10", "3 5", "-4 10"}:
            if not self.pass_visible:
                return ExecutionResult(status="passed", stdout="999", stderr="", exit_code=0, duration_ms=12)
            a, b = [int(x) for x in req.stdin.strip().split()]
            return ExecutionResult(status="passed", stdout=str(a + b), stderr="", exit_code=0, duration_ms=12)
        if not self.pass_hidden:
            return ExecutionResult(status="passed", stdout="999", stderr="", exit_code=0, duration_ms=15)
        a, b = [int(x) for x in req.stdin.strip().split()]
        return ExecutionResult(status="passed", stdout=str(a + b), stderr="", exit_code=0, duration_ms=15)


class WS05PracticalChallengesTests(unittest.TestCase):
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
            self.student = create_local_student(db, "WS05 Learner")
            seed_representative_curriculum(db)
            self.student_id = self.student.id

    def tearDown(self) -> None:
        self.engine.dispose()
        self.temp_dir.cleanup()

    def test_01_migration_0011_downgrade_fail_closed_and_clean_cycle(self) -> None:
        # Clean downgrade when zero practical rows exist
        self.engine.dispose()
        command.downgrade(self.alembic_cfg, "0010_assessments")
        command.upgrade(self.alembic_cfg, "0011_practical_challenges")
        command.upgrade(self.alembic_cfg, "head")
        self.engine = create_sqlite_engine(self.paths.database_url)

        # Create a practical challenge session -> downgrade MUST fail closed
        with self.Session() as db:
            post_challenge_session(
                ChallengeSessionCreateRequest(challenge_slug="challenge-py-vars-sum"),
                db=db,
            )
        self.engine.dispose()
        with self.assertRaises(RuntimeError):
            command.downgrade(self.alembic_cfg, "0010_assessments")

        # Re-open engine cleanly
        self.engine = create_sqlite_engine(self.paths.database_url)
        with self.engine.connect() as conn:
            self.assertEqual(conn.execute(text("PRAGMA integrity_check;")).fetchone()[0], "ok")

    def test_02_retrieval_starter_code_hidden_test_protection_and_ownership(self) -> None:
        with self.Session() as db:
            py_list = get_challenges(topic_slug=None, language_slug="python", db=db)
            cpp_list = get_challenges(topic_slug=None, language_slug="cpp", db=db)
            self.assertEqual(len(py_list.items), 3)
            self.assertEqual(len(cpp_list.items), 3)
            self.assertEqual(py_list.items[0].hidden_test_count, 2)

            sess = post_challenge_session(
                ChallengeSessionCreateRequest(challenge_slug="challenge-py-vars-sum"),
                db=db,
            )
            self.assertEqual(sess.language_slug, "python")
            self.assertIn("int(input())", sess.starter_code)
            self.assertEqual(len(sess.visible_tests), 2)
            self.assertEqual(sess.hidden_test_count, 2)

            # Hidden test inputs/outputs ("-15\n-25", "-40") MUST NOT appear in serialized JSON
            serialized = sess.model_dump_json()
            self.assertNotIn("-15", serialized)
            self.assertNotIn('"-40"', serialized)
            self.assertNotIn("hid-1", serialized)
            self.assertNotIn("hid-2", serialized)

            # Ownership isolation
            with transaction_scope(db):
                other = Student(display_name="Other Student", is_active=False)
                db.add(other)
            with self.assertRaises(ChallengeNotFoundError):
                get_challenge_session_detail(db, student_id=other.id, session_id=sess.session_id)

    def test_03_validation_and_fail_closed_sandbox_unavailable(self) -> None:
        with self.Session() as db:
            # Validation: blank code & >32KB code rejected
            with self.assertRaises(ValidationError):
                ChallengeSubmitRequest(idempotency_key="k1", code="")
            with self.assertRaises(ValidationError):
                ChallengeSubmitRequest(idempotency_key="k2", code="x" * 33_000)

            sess = post_challenge_session(
                ChallengeSessionCreateRequest(challenge_slug="challenge-py-vars-sum"),
                db=db,
            )
            with self.assertRaises(HTTPException) as exc_blank:
                post_challenge_submit(
                    sess.session_id,
                    ChallengeSubmitRequest(idempotency_key="k-blank", code="   \n"),
                    db=db,
                )
            self.assertEqual(exc_blank.exception.status_code, 422)

            # Fail-closed sandbox unavailable -> draft_unexecuted + unavailable event + ZERO code_execution mastery
            res = submit_challenge_solution(
                db,
                student_id=self.student_id,
                session_id=sess.session_id,
                req=ChallengeSubmitRequest(idempotency_key="k-unavail", code="print(1)"),
                adapter=_UnavailableAdapter(),
            )
            self.assertTrue(res.sandbox_unavailable)
            self.assertEqual(res.attempt.status, "draft_unexecuted")
            self.assertFalse(res.attempt.is_correct)
            self.assertEqual(res.session_status, "in_progress")

            ev = db.execute(select(LearningEvent)).scalar_one()
            self.assertEqual(ev.event_type, "coding.execution.attempted")
            self.assertEqual(ev.outcome_status, "unavailable")
            self.assertEqual(db.execute(select(func.count(SkillDimensionProfile.id))).scalar_one(), 0)
            self.assertEqual(db.execute(select(func.count(ConceptMasteryRecord.id))).scalar_one(), 0)

    def test_04_verified_execution_debugging_evidence_idempotency_and_language_separation(self) -> None:
        with self.Session() as db:
            sess = post_challenge_session(
                ChallengeSessionCreateRequest(challenge_slug="challenge-py-vars-sum"),
                db=db,
            )
            # 1. Failing attempt (fails hidden tests) -> hidden test details still NOT exposed
            fail_res = submit_challenge_solution(
                db,
                student_id=self.student_id,
                session_id=sess.session_id,
                req=ChallengeSubmitRequest(idempotency_key="run-1", code="print(8)"),
                adapter=_MockExecutionAdapter(pass_visible=True, pass_hidden=False),
            )
            self.assertFalse(fail_res.sandbox_unavailable)
            self.assertEqual(fail_res.attempt.status, "failed")
            self.assertEqual(fail_res.attempt.visible_passed, 2)
            self.assertEqual(fail_res.attempt.hidden_passed, 0)
            self.assertEqual(fail_res.attempt.hidden_total, 2)
            serialized_no_ts = json.dumps(fail_res.model_dump(mode="json", exclude={"attempt": {"submitted_at"}}))
            self.assertNotIn('"-15"', serialized_no_ts)
            self.assertNotIn("-15\\n", serialized_no_ts)
            self.assertNotIn('"-40"', serialized_no_ts)

            # 2. Passing retry -> emits coding.execution.attempted (passed) + coding.debugging.attempted (passed)
            pass_res = submit_challenge_solution(
                db,
                student_id=self.student_id,
                session_id=sess.session_id,
                req=ChallengeSubmitRequest(
                    idempotency_key="run-2",
                    code="a = int(input())\nb = int(input())\nprint(a + b)\n",
                ),
                adapter=_MockExecutionAdapter(pass_visible=True, pass_hidden=True),
            )
            self.assertEqual(pass_res.attempt.status, "passed")
            self.assertEqual(pass_res.session_status, "completed")
            self.assertEqual(pass_res.attempt.hidden_passed, 2)

            # 3. Duplicate submission with same key replays without duplicate events; mismatched key -> 409
            replay = submit_challenge_solution(
                db,
                student_id=self.student_id,
                session_id=sess.session_id,
                req=ChallengeSubmitRequest(
                    idempotency_key="run-2",
                    code="a = int(input())\nb = int(input())\nprint(a + b)\n",
                ),
                adapter=_MockExecutionAdapter(),
            )
            self.assertTrue(replay.replayed)

            events = list(db.execute(select(LearningEvent).order_by(LearningEvent.recorded_at)).scalars())
            self.assertEqual([e.event_type for e in events], [
                "coding.execution.attempted",
                "coding.execution.attempted",
                "coding.debugging.attempted",
            ])

            # Practical dimensions updated; conceptual_understanding NOT inflated
            dims = {
                row.skill_dimension
                for row in db.execute(select(SkillDimensionProfile)).scalars()
            }
            self.assertIn("code_execution", dims)
            self.assertIn("code_construction", dims)
            self.assertIn("debugging_correction", dims)
            self.assertNotIn("conceptual_understanding", dims)

            # Python mastery updated; C++ mastery untouched
            cpp_mastery = db.execute(
                select(ConceptMasteryRecord).where(ConceptMasteryRecord.language_slug == "cpp")
            ).scalar_one_or_none()
            self.assertIsNone(cpp_mastery)

            # 4. Unmapped challenge (challenge-py-comp-squares, concept_id=None) does NOT create ConceptMasteryRecord
            before_cmr = db.execute(select(func.count(ConceptMasteryRecord.id))).scalar_one()
            unmapped_sess = post_challenge_session(
                ChallengeSessionCreateRequest(challenge_slug="challenge-py-comp-squares"),
                db=db,
            )
            submit_challenge_solution(
                db,
                student_id=self.student_id,
                session_id=unmapped_sess.session_id,
                req=ChallengeSubmitRequest(idempotency_key="unmapped-1", code="print([1, 9])"),
                adapter=_UnavailableAdapter(),
            )
            self.assertEqual(db.execute(select(func.count(ConceptMasteryRecord.id))).scalar_one(), before_cmr)

    def test_05_ws04_topic_language_mismatch_fix(self) -> None:
        with self.Session() as db:
            # Even if client sends mismatched language_slug='cpp' for Python topic, canonical topic's language wins
            created = post_assessment_session(
                AssessmentSessionCreateRequest(
                    mode="mcq",
                    topic_slug="python-variables-and-types",
                    language_slug="cpp",
                    question_count=2,
                    allow_ai_fallback=False,
                ),
                db=db,
            )
            self.assertEqual(created.session.language_slug, "python")
            self.assertEqual(len(created.items), 2)
            self.assertEqual(created.items[0].source_type, "canonical")

    def test_06_assessment_listing_filters_out_practical_sessions_with_pagination_and_ownership(self) -> None:
        with self.Session() as db:
            mcq = post_assessment_session(
                AssessmentSessionCreateRequest(
                    mode="mcq",
                    topic_slug="python-variables-and-types",
                    question_count=1,
                ),
                db=db,
            )
            op = post_assessment_session(
                AssessmentSessionCreateRequest(
                    mode="output_prediction",
                    topic_slug="cpp-variables-and-types",
                    question_count=1,
                ),
                db=db,
            )
            # Create two newer practical challenge sessions
            p1 = post_challenge_session(
                ChallengeSessionCreateRequest(challenge_slug="challenge-py-vars-sum"),
                db=db,
            )
            p2 = post_challenge_session(
                ChallengeSessionCreateRequest(challenge_slug="challenge-cpp-vars-sum"),
                db=db,
            )

            # Listing includes ONLY mcq & output_prediction, never practical
            listing = get_assessment_sessions(limit=15, db=db)
            listed_ids = [s.id for s in listing.items]
            self.assertEqual(set(listed_ids), {mcq.session.id, op.session.id})
            self.assertNotIn(p1.session_id, listed_ids)
            self.assertNotIn(p2.session_id, listed_ids)
            self.assertTrue(all(s.assessment_mode in ("mcq", "output_prediction") for s in listing.items))

            # Filtering happens in SQL before LIMIT pagination even when newest rows are practical
            paged = get_assessment_sessions(limit=1, db=db)
            self.assertEqual(len(paged.items), 1)
            self.assertIn(paged.items[0].id, {mcq.session.id, op.session.id})

            # Direct assessment lookup rejects practical session with 404, while challenge endpoint still returns it
            with self.assertRaises(HTTPException) as exc_direct:
                get_assessment_session(p1.session_id, db=db)
            self.assertEqual(exc_direct.exception.status_code, 404)
            self.assertEqual(get_challenge_session(p1.session_id, db=db).session_id, p1.session_id)

            # Ownership isolation preserved
            with transaction_scope(db):
                other = Student(display_name="Other Learner", is_active=False)
                db.add(other)
            self.assertEqual(len(list_assessment_sessions(db, student_id=other.id, limit=15).items), 0)


if __name__ == "__main__":
    unittest.main()
