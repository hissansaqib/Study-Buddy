import json
import tempfile
import unittest
from pathlib import Path

from alembic import command
from alembic.config import Config
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.db.session import create_sqlite_engine
from app.models.assessment import AssessmentItem, AssessmentSession
from app.models.learning_event import LearningEvent
from app.repositories.student_repo import create_local_student
from app.schemas.assessment import AssessmentSessionCreateRequest, AssessmentSubmitRequest
from app.schemas.challenge import ChallengeSessionCreateRequest, ChallengeSubmitRequest
from app.services.assessment_service import (
    AssessmentUnavailableError,
    GeneratedMCQCandidate,
    GeneratedMixedMCQItem,
    _salvage_mixed_mcq_items,
    create_assessment_session,
    submit_assessment_answer,
)
from app.services.curriculum_seed import seed_representative_curriculum
from app.services.execution_adapter import ExecutionRequest, ExecutionResult, SandboxStatus
from app.services.llm_provider import LLMConnectionError, LLMProvider, LLMRequest, LLMResponse
from app.services.practical_challenge_service import (
    ChallengeUnavailableError,
    create_challenge_session,
    submit_challenge_solution,
)
from app.storage_paths import resolve_storage_paths


class _QueuedLLMProvider(LLMProvider):
    def __init__(self, responses: list[str | Exception]) -> None:
        self._responses = list(responses)
        self.calls = 0

    def is_available(self) -> bool:
        return True

    def generate(self, request: LLMRequest) -> LLMResponse:
        idx = min(self.calls, len(self._responses) - 1)
        self.calls += 1
        item = self._responses[idx]
        if isinstance(item, Exception):
            raise item
        return LLMResponse(
            text=item,
            model="qwen2.5-coder:3b",
            provider="ollama",
            finish_status="stop",
            duration_ms=25,
        )


class _UnavailableSandbox:
    def check_status(self) -> SandboxStatus:
        return SandboxStatus(
            available=False,
            runtime=None,
            reason="Podman VM is stopped.",
            supported_languages=("python", "cpp", "java"),
            limits={"memory": "256m"},
        )

    def execute_batch(self, language_slug: str, code: str, stdins: list[str]) -> list[ExecutionResult]:
        return [
            ExecutionResult(
                status="sandbox_unavailable",
                stdout="",
                stderr="",
                exit_code=None,
                duration_ms=0,
                error_message="Podman VM is stopped.",
            )
            for _ in stdins
        ]


class _PassingBatchSandbox:
    def __init__(self, *, fail_first: bool = False) -> None:
        self.fail_first = fail_first
        self.batch_calls = 0

    def check_status(self) -> SandboxStatus:
        return SandboxStatus(
            available=True,
            runtime="podman",
            reason="Ready",
            supported_languages=("python", "cpp", "java"),
            limits={"memory": "256m"},
        )

    def execute_batch(self, language_slug: str, code: str, stdins: list[str]) -> list[ExecutionResult]:
        self.batch_calls += 1
        if self.fail_first and self.batch_calls == 1:
            return [
                ExecutionResult(status="passed", stdout="WRONG", stderr="", exit_code=0, duration_ms=10)
                for _ in stdins
            ]
        return [
            ExecutionResult(status="passed", stdout="10" if i % 2 == 0 else "20", stderr="", exit_code=0, duration_ms=10)
            for i, _ in enumerate(stdins)
        ]


def _make_mixed_batch(conceptual: int, output_pred: int, prefix: str = "Q") -> str:
    questions = []
    for i in range(conceptual):
        questions.append(
            {
                "question_subtype": "conceptual",
                "stem": f"{prefix} conceptual question {i + 1}?",
                "code_snippet": None,
                "options": [f"Opt A {i}", f"Opt B {i}", f"Opt C {i}", f"Opt D {i}"],
                "correct_index": 0,
                "explanation": "Option A is correct.",
                "misconception_note": None,
            }
        )
    for i in range(output_pred):
        questions.append(
            {
                "question_subtype": "output_prediction",
                "stem": f"{prefix} What will this code output? ({i + 1})",
                "code_snippet": f"x = {i + 1}\nprint(x * 2)",
                "options": [str((i + 1) * 2), "0", "1", "99"],
                "correct_index": 0,
                "explanation": "x * 2 is printed.",
                "misconception_note": None,
            }
        )
    return json.dumps({"questions": questions})


class DynamicAssessmentsTests(unittest.TestCase):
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
            self.student = create_local_student(db, "Dynamic Learner")
            seed_representative_curriculum(db)
            self.student_id = self.student.id

    def tearDown(self) -> None:
        self.engine.dispose()
        self.temp_dir.cleanup()

    def test_01_mixed_mcq_5_and_10_splits_key_hiding_and_events(self) -> None:
        with self.Session() as db:
            # 5-question quiz: 3 conceptual + 2 output_prediction across 2-question micro-batches
            provider5 = _QueuedLLMProvider([
                _make_mixed_batch(1, 1, "B1"),
                _make_mixed_batch(1, 1, "B2"),
                _make_mixed_batch(1, 0, "B3"),
            ])
            detail5 = create_assessment_session(
                db,
                student_id=self.student_id,
                req=AssessmentSessionCreateRequest(
                    mode="mcq",
                    topic_text="Python Loops",
                    language_slug="python",
                    question_count=5,
                ),
                llm_provider=provider5,
                execution_adapter=_UnavailableSandbox(),
            )
            self.assertEqual(len(detail5.items), 5)
            subtypes5 = [it.question_subtype for it in detail5.items]
            self.assertEqual(subtypes5.count("conceptual"), 3)
            self.assertEqual(subtypes5.count("output_prediction"), 2)
            for it in detail5.items:
                self.assertIsNone(it.expected_answer)
                self.assertIsNone(it.explanation_text)
                if it.question_subtype == "output_prediction":
                    self.assertTrue(bool(it.code_snippet))

            # Submit one conceptual and one output_prediction -> verify LearningEvent types & language_slug
            c_item = next(it for it in detail5.items if it.question_subtype == "conceptual")
            o_item = next(it for it in detail5.items if it.question_subtype == "output_prediction")
            submit_assessment_answer(
                db,
                student_id=self.student_id,
                session_id=detail5.session.id,
                item_id=c_item.id,
                req=AssessmentSubmitRequest(idempotency_key="dyn-c1", selected_option_index=0),
            )
            submit_assessment_answer(
                db,
                student_id=self.student_id,
                session_id=detail5.session.id,
                item_id=o_item.id,
                req=AssessmentSubmitRequest(idempotency_key="dyn-o1", selected_option_index=0),
            )
            events = list(db.execute(select(LearningEvent).order_by(LearningEvent.recorded_at)).scalars())
            self.assertEqual(
                [e.event_type for e in events],
                ["assessment.mcq.attempted", "assessment.output_prediction.attempted"],
            )
            self.assertTrue(all(e.language_slug == "python" for e in events))

            # 10-question quiz: 7 conceptual + 3 output_prediction across 5 micro-batches
            provider10 = _QueuedLLMProvider([
                _make_mixed_batch(1, 1, "Batch1"),
                _make_mixed_batch(1, 1, "Batch2"),
                _make_mixed_batch(1, 1, "Batch3"),
                _make_mixed_batch(2, 0, "Batch4"),
                _make_mixed_batch(2, 0, "Batch5"),
            ])
            detail10 = create_assessment_session(
                db,
                student_id=self.student_id,
                req=AssessmentSessionCreateRequest(
                    mode="mcq",
                    topic_text="Java Recursion",
                    language_slug="java",
                    question_count=10,
                ),
                llm_provider=provider10,
                execution_adapter=_UnavailableSandbox(),
            )
            self.assertEqual(provider10.calls, 5)
            self.assertEqual(len(detail10.items), 10)
            subtypes10 = [it.question_subtype for it in detail10.items]
            self.assertEqual(subtypes10.count("conceptual"), 7)
            self.assertEqual(subtypes10.count("output_prediction"), 3)

    def test_02_mixed_mcq_retry_once_and_zero_writes_on_failure(self) -> None:
        with self.Session() as db:
            # Malformed JSON on first try, valid micro-batches afterwards
            retry_provider = _QueuedLLMProvider([
                "not json",
                _make_mixed_batch(1, 1, "Retry1"),
                _make_mixed_batch(1, 1, "Retry2"),
                _make_mixed_batch(1, 0, "Retry3"),
            ])
            detail = create_assessment_session(
                db,
                student_id=self.student_id,
                req=AssessmentSessionCreateRequest(
                    mode="mcq",
                    topic_text="C++ Pointers",
                    language_slug="cpp",
                    question_count=5,
                ),
                llm_provider=retry_provider,
                execution_adapter=_UnavailableSandbox(),
            )
            self.assertEqual(retry_provider.calls, 4)
            self.assertEqual(len(detail.items), 5)

            # Unmatched topic + offline Ollama -> clean AssessmentUnavailableError with zero new DB rows
            before_sessions = db.execute(select(func.count(AssessmentSession.id))).scalar_one()
            offline_provider = _QueuedLLMProvider([LLMConnectionError("offline")])
            with self.assertRaises(AssessmentUnavailableError):
                create_assessment_session(
                    db,
                    student_id=self.student_id,
                    req=AssessmentSessionCreateRequest(
                        mode="mcq",
                        topic_text="Quantum Coroutines",
                        language_slug="python",
                        question_count=5,
                    ),
                    llm_provider=offline_provider,
                )
            self.assertEqual(db.execute(select(func.count(AssessmentSession.id))).scalar_one(), before_sessions)

    def test_03_dynamic_challenge_java_main_hidden_tests_and_podman_execution(self) -> None:
        bad_java = json.dumps(
            {
                "title": "Sum Two Numbers",
                "instructions": "Read two integers and print their sum.",
                "constraints": "1 <= a, b <= 100",
                "starter_code": "class Solution { public static void main(String[] args) {} }",
                "visible_tests": [
                    {"stdin": "5 5", "expected_stdout": "10", "description": "v1"},
                    {"stdin": "10 10", "expected_stdout": "20", "description": "v2"},
                ],
                "hidden_tests": [
                    {"stdin": "SECRET_H1", "expected_stdout": "10", "description": "h1"},
                    {"stdin": "SECRET_H2", "expected_stdout": "20", "description": "h2"},
                ],
            }
        )
        good_java = json.dumps(
            {
                "title": "Sum Two Numbers",
                "instructions": "Read two integers and print their sum.",
                "constraints": "1 <= a, b <= 100",
                "starter_code": "import java.util.*;\npublic class Main {\n  public static void main(String[] args) {}\n}",
                "visible_tests": [
                    {"stdin": "5 5", "expected_stdout": "10", "description": "v1"},
                    {"stdin": "10 10", "expected_stdout": "20", "description": "v2"},
                ],
                "hidden_tests": [
                    {"stdin": "SECRET_H1", "expected_stdout": "10", "description": "h1"},
                    {"stdin": "SECRET_H2", "expected_stdout": "20", "description": "h2"},
                ],
            }
        )

        with self.Session() as db:
            provider = _QueuedLLMProvider([bad_java, good_java])
            detail = create_challenge_session(
                db,
                student_id=self.student_id,
                req=ChallengeSessionCreateRequest(
                    topic_text="Java Basics",
                    language_slug="java",
                ),
                adapter=_PassingBatchSandbox(),
                llm_provider=provider,
            )
            self.assertEqual(provider.calls, 2)
            self.assertEqual(detail.language_slug, "java")
            self.assertIn("public class Main", detail.starter_code)
            self.assertEqual(detail.hidden_test_count, 2)
            self.assertNotIn("SECRET_H1", detail.model_dump_json())
            self.assertNotIn("SECRET_H2", detail.model_dump_json())

            # Fail-closed when Podman is stopped
            unavail = submit_challenge_solution(
                db,
                student_id=self.student_id,
                session_id=detail.session_id,
                req=ChallengeSubmitRequest(idempotency_key="j-unavail", code=detail.starter_code),
                adapter=_UnavailableSandbox(),
            )
            self.assertTrue(unavail.sandbox_unavailable)
            self.assertEqual(unavail.attempt.status, "draft_unexecuted")

            # Fail once then pass -> emits coding.execution.attempted + coding.debugging.attempted
            sandbox = _PassingBatchSandbox(fail_first=True)
            fail_res = submit_challenge_solution(
                db,
                student_id=self.student_id,
                session_id=detail.session_id,
                req=ChallengeSubmitRequest(idempotency_key="j-fail", code=detail.starter_code),
                adapter=sandbox,
            )
            self.assertEqual(fail_res.attempt.status, "failed")
            self.assertNotIn("SECRET_H1", fail_res.model_dump_json())

            pass_res = submit_challenge_solution(
                db,
                student_id=self.student_id,
                session_id=detail.session_id,
                req=ChallengeSubmitRequest(idempotency_key="j-pass", code=detail.starter_code),
                adapter=sandbox,
            )
            self.assertEqual(pass_res.attempt.status, "passed")
            self.assertEqual(pass_res.attempt.hidden_passed, 2)
            self.assertEqual(sandbox.batch_calls, 2)

            events = list(db.execute(select(LearningEvent).order_by(LearningEvent.recorded_at)).scalars())
            self.assertIn("coding.debugging.attempted", [e.event_type for e in events])
            self.assertTrue(all(e.language_slug == "java" for e in events))

            # Offline Ollama with unmatched topic -> ChallengeUnavailableError
            with self.assertRaises(ChallengeUnavailableError):
                create_challenge_session(
                    db,
                    student_id=self.student_id,
                    req=ChallengeSessionCreateRequest(
                        topic_text="Quantum Graphs",
                        language_slug="java",
                    ),
                    adapter=_PassingBatchSandbox(),
                    llm_provider=_QueuedLLMProvider([LLMConnectionError("offline")]),
                )

    def test_05_reject_phantom_code_snippet_mcq(self) -> None:
        phantom_stem = "What is the output of the following C++ code snippet?"
        options = ["10", "20", "30", "40"]

        # 1) GeneratedMixedMCQItem rejects phantom code-reference stem with empty/None code_snippet
        for subtype in ("conceptual", "output_prediction"):
            with self.assertRaises(ValidationError):
                GeneratedMixedMCQItem(
                    question_subtype=subtype,
                    stem=phantom_stem,
                    code_snippet=None,
                    options=options,
                    correct_index=1,
                    correct_option_label="B",
                    correct_option_text="20",
                    explanation="Option B is 20.",
                )

        # 2) GeneratedMCQCandidate rejects phantom code-reference stem with no code_snippet / fenced code
        with self.assertRaises(ValidationError):
            GeneratedMCQCandidate(
                stem=phantom_stem,
                code_snippet="",
                options=options,
                correct_option_index=0,
                explanation="Option A is 10.",
            )

        # 3) _salvage_mixed_mcq_items discards phantom item (even if labeled debugging/conceptual) and keeps valid item
        raw_payload = json.dumps(
            {
                "questions": [
                    {
                        "question_subtype": "debugging",
                        "stem": phantom_stem,
                        "code_snippet": "   ",
                        "options": options,
                        "correct_index": 0,
                        "explanation": "Outputs 10.",
                    },
                    {
                        "question_subtype": "conceptual",
                        "stem": "Which C++ keyword defines a constant expression evaluated at compile time?",
                        "code_snippet": None,
                        "options": ["constexpr", "mutable", "volatile", "extern"],
                        "correct_index": 0,
                        "explanation": "constexpr evaluates at compile time.",
                    },
                ]
            }
        )
        salvaged = _salvage_mixed_mcq_items(raw_payload)
        self.assertEqual(len(salvaged), 1)
        self.assertEqual(salvaged[0].question_subtype, "conceptual")
        self.assertNotIn("following C++ code snippet", salvaged[0].stem)

    def test_06_output_prediction_mcq_preserves_and_serializes_code_snippet(self) -> None:
        cpp_snippet = "int x = 10;\nstd::cout << x * 2;"
        llm_payload = json.dumps(
            {
                "questions": [
                    {
                        "question_subtype": "output_prediction",
                        "stem": "What is the output of the following C++ code snippet?",
                        "code_snippet": cpp_snippet,
                        "options": ["10", "20", "30", "40"],
                        "correct_index": 1,
                        "correct_option_label": "B",
                        "correct_option_text": "20",
                        "explanation": "10 * 2 outputs 20.",
                    }
                ]
            }
        )
        with self.Session() as db:
            detail = create_assessment_session(
                db,
                student_id=self.student_id,
                req=AssessmentSessionCreateRequest(
                    mode="mcq",
                    topic_text="C++ Operators",
                    language_slug="cpp",
                    question_count=5,
                ),
                llm_provider=_QueuedLLMProvider([llm_payload]),
                execution_adapter=_UnavailableSandbox(),
            )
            self.assertGreaterEqual(len(detail.items), 1)
            serialized = detail.model_dump(mode="json")
            first = serialized["items"][0]
            self.assertEqual(first["question_subtype"], "output_prediction")
            self.assertEqual(first["code_snippet"], cpp_snippet)


if __name__ == "__main__":
    unittest.main()
