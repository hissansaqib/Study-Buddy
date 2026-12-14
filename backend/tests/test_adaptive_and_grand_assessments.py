import json
import re
import tempfile
import unittest
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.api.assessments import get_recommended_difficulty, post_assessment_session
from app.db.session import create_sqlite_engine
from app.models.assessment import AssessmentItem, AssessmentSession
from app.models.curriculum import Subtopic, Topic
from app.models.learning_event import LearningEvent
from app.models.learning_profile import SubtopicMasteryRecord
from app.repositories.student_repo import create_local_student
from app.schemas.assessment import AssessmentSessionCreateRequest, AssessmentSubmitRequest
from app.schemas.challenge import ChallengeSessionCreateRequest, ChallengeSubmitRequest
from app.services.assessment_service import (
    AssessmentValidationError,
    create_assessment_session,
    submit_assessment_answer,
)
from app.services.curriculum_seed import seed_representative_curriculum
from app.services.execution_adapter import ExecutionResult, SandboxStatus
from app.services.llm_provider import LLMConnectionError, LLMProvider, LLMRequest, LLMResponse
from app.services.practical_challenge_service import (
    create_challenge_session,
    submit_challenge_solution,
)
from app.storage_paths import resolve_storage_paths


class _PromptAwareGrandQuizProvider(LLMProvider):
    """Generates valid 5-question mixed batches echoing the planned subtopic_slugs & subtypes from the prompt."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def is_available(self) -> bool:
        return True

    def generate(self, request: LLMRequest) -> LLMResponse:
        self.calls.append(request.prompt)
        slots = re.findall(
            r'subtopic_slug="([^"]+)"\s*\|\s*topic="([^"]+)"\s*\|\s*subtopic="([^"]+)"\s*\|\s*stage="([^"]+)"\s*\|\s*question_subtype="([^"]+)"',
            request.prompt,
        )
        questions = []
        if slots:
            for idx, (sub_slug, topic_title, sub_title, stage, subtype) in enumerate(slots):
                if subtype == "output_prediction":
                    questions.append(
                        {
                            "subtopic_slug": sub_slug,
                            "question_subtype": "output_prediction",
                            "stem": f"What will this {sub_title} snippet output? ({len(self.calls)}-{idx})",
                            "code_snippet": f"val = {idx + 10}\nprint(val + 1)",
                            "options": [str(idx + 11), "0", "99", "Error"],
                            "correct_index": 0,
                            "explanation": f"Prints {idx + 11} for {sub_title}.",
                            "misconception_note": None,
                        }
                    )
                else:
                    questions.append(
                        {
                            "subtopic_slug": sub_slug,
                            "question_subtype": "conceptual",
                            "stem": f"[{stage}] Which statement is accurate for {sub_title} ({topic_title})? ({len(self.calls)}-{idx})",
                            "code_snippet": None,
                            "options": [
                                f"Correct rule for {sub_slug}",
                                "Incorrect option B",
                                "Incorrect option C",
                                "Incorrect option D",
                            ],
                            "correct_index": 0,
                            "explanation": f"Concept explanation for {sub_title}.",
                            "misconception_note": None,
                        }
                    )
        else:
            # Generic 5-question or 10-question fallback
            c_match = re.search(r"-\s*(\d+)\s+items\s+with\s+\"question_subtype\":\s*\"conceptual\"", request.prompt)
            o_match = re.search(r"-\s*(\d+)\s+items\s+with\s+\"question_subtype\":\s*\"output_prediction\"", request.prompt)
            c_cnt = int(c_match.group(1)) if c_match else 3
            o_cnt = int(o_match.group(1)) if o_match else 2
            for i in range(c_cnt):
                questions.append(
                    {
                        "question_subtype": "conceptual",
                        "stem": f"Batch {len(self.calls)} conceptual {i + 1}?",
                        "code_snippet": None,
                        "options": ["Correct", "Wrong 1", "Wrong 2", "Wrong 3"],
                        "correct_index": 0,
                        "explanation": "Correct option.",
                        "misconception_note": None,
                    }
                )
            for i in range(o_cnt):
                questions.append(
                    {
                        "question_subtype": "output_prediction",
                        "stem": f"Batch {len(self.calls)} What will this code output? ({i + 1})",
                        "code_snippet": f"x = {i + 3}\nprint(x * 2)",
                        "options": [str((i + 3) * 2), "0", "1", "99"],
                        "correct_index": 0,
                        "explanation": "x * 2.",
                        "misconception_note": None,
                    }
                )
        return LLMResponse(
            text=json.dumps({"questions": questions}),
            model="qwen2.5-coder:3b",
            provider="ollama",
            finish_status="stop",
            duration_ms=20,
        )


class _QueuedProvider(LLMProvider):
    def __init__(self, responses: list[str | Exception]) -> None:
        self._responses = list(responses)
        self.calls: list[str] = []

    def is_available(self) -> bool:
        return True

    def generate(self, request: LLMRequest) -> LLMResponse:
        idx = min(len(self.calls), len(self._responses) - 1)
        self.calls.append(request.prompt)
        item = self._responses[idx]
        if isinstance(item, Exception):
            raise item
        return LLMResponse(
            text=item,
            model="qwen2.5-coder:3b",
            provider="ollama",
            finish_status="stop",
            duration_ms=18,
        )


class _CompileErrorSandbox:
    def __init__(self, *, status: str = "compile_error", stderr: str = "main.cpp:4:5: error: expected ';' before 'return'") -> None:
        self.status = status
        self.stderr = stderr
        self.calls = 0

    def check_status(self) -> SandboxStatus:
        return SandboxStatus(
            available=True,
            runtime="podman",
            reason="Podman ready.",
            supported_languages=("python", "cpp", "java"),
            limits={"memory": "256m"},
        )

    def execute_batch(self, language_slug: str, code: str, stdins: list[str]) -> list[ExecutionResult]:
        self.calls += 1
        return [
            ExecutionResult(
                status=self.status,  # type: ignore[arg-type]
                stdout="",
                stderr=self.stderr,
                exit_code=1,
                duration_ms=14,
                error_message="Compilation failed.",
            )
            for _ in stdins
        ]


class _StoppedSandbox:
    def check_status(self) -> SandboxStatus:
        return SandboxStatus(
            available=False,
            runtime=None,
            reason="Podman VM is stopped.",
            supported_languages=("python", "cpp", "java"),
            limits={"memory": "256m"},
        )

    def execute_batch(self, language_slug: str, code: str, stdins: list[str]) -> list[ExecutionResult]:
        raise AssertionError("execute_batch must never be called when Podman is stopped.")


def _valid_challenge_json(language_slug: str, title: str = "Adaptive Task") -> str:
    starter = {
        "python": "n = int(input())\nprint(n)\n",
        "cpp": "#include <iostream>\nint main(){ int n; std::cin >> n; std::cout << n; return 0; }\n",
        "java": "import java.util.*;\npublic class Main { public static void main(String[] args) { Scanner sc = new Scanner(System.in); System.out.println(sc.nextInt()); } }\n",
    }[language_slug]
    return json.dumps(
        {
            "title": title,
            "instructions": "Read integer n and print result.",
            "constraints": "1 <= n <= 1000",
            "starter_code": starter,
            "visible_tests": [
                {"stdin": "2", "expected_stdout": "2", "description": "v1"},
                {"stdin": "5", "expected_stdout": "5", "description": "v2"},
            ],
            "hidden_tests": [
                {"stdin": "10", "expected_stdout": "10", "description": "h1"},
                {"stdin": "99", "expected_stdout": "99", "description": "h2"},
            ],
        }
    )


class AdaptiveAndGrandAssessmentsTests(unittest.TestCase):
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
            self.student = create_local_student(db, "Adaptive Learner")
            seed_representative_curriculum(db)
            self.student_id = self.student.id

    def tearDown(self) -> None:
        self.engine.dispose()
        self.temp_dir.cleanup()

    def test_01_grand_language_quiz_per_question_subtopic_attribution_and_mastery_updates(self) -> None:
        with self.Session() as db:
            # Invalid question count (e.g., 4) rejected for language_grand
            with self.assertRaises(AssessmentValidationError):
                create_assessment_session(
                    db,
                    student_id=self.student_id,
                    req=AssessmentSessionCreateRequest(
                        mode="mcq",
                        assessment_scope="language_grand",
                        language_slug="python",
                        question_count=4,
                    ),
                    llm_provider=_PromptAwareGrandQuizProvider(),
                )

            provider = _PromptAwareGrandQuizProvider()
            detail = create_assessment_session(
                db,
                student_id=self.student_id,
                req=AssessmentSessionCreateRequest(
                    mode="mcq",
                    assessment_scope="language_grand",
                    language_slug="python",
                    question_count=15,
                    difficulty_mode="adaptive",
                ),
                llm_provider=provider,
            )
            self.assertEqual(len(provider.calls), 8)  # 7x2 + 1x1 micro-batches for 15 Qs
            self.assertEqual(detail.session.assessment_scope, "language_grand")
            self.assertEqual(detail.session.language_slug, "python")
            self.assertEqual(detail.session.difficulty_level, "beginner")
            self.assertEqual(len(detail.items), 15)

            subtypes = [it.question_subtype for it in detail.items]
            self.assertEqual(subtypes.count("conceptual"), 10)
            self.assertEqual(subtypes.count("output_prediction"), 5)

            # Verify every item has distinct subtopic_id & topic_id spanning all 5 stages
            item_sub_ids = {it.subtopic_id for it in detail.items if it.subtopic_id}
            item_topic_ids = {it.topic_id for it in detail.items if it.topic_id}
            self.assertEqual(len(item_sub_ids), 15)
            self.assertGreaterEqual(len(item_topic_ids), 5)

            stages_covered = set(
                db.execute(select(Topic.stage).where(Topic.id.in_(list(item_topic_ids)))).scalars()
            )
            self.assertEqual(stages_covered, {"foundations", "core", "intermediate", "dsa", "mastery"})

            # Pre-submission key hiding
            for it in detail.items:
                self.assertIsNone(it.expected_answer)
                self.assertIsNotNone(it.subtopic_title)

            # Submit 4 items spanning distinct subtopics -> each LearningEvent updates its own SubtopicMasteryRecord
            for idx in range(4):
                it = detail.items[idx]
                submit_assessment_answer(
                    db,
                    student_id=self.student_id,
                    session_id=detail.session.id,
                    item_id=it.id,
                    req=AssessmentSubmitRequest(idempotency_key=f"grand-{idx}", selected_option_index=0),
                )

            events = list(
                db.execute(select(LearningEvent).where(LearningEvent.session_id == detail.session.id)).scalars()
            )
            self.assertEqual(len(events), 4)
            event_sub_ids = {ev.subtopic_id for ev in events}
            self.assertEqual(len(event_sub_ids), 4)
            for ev in events:
                details_obj = json.loads(ev.details_json)
                self.assertEqual(details_obj["difficulty_level"], "beginner")
                self.assertEqual(ev.language_slug, "python")

            mastery_rows = list(
                db.execute(
                    select(SubtopicMasteryRecord).where(
                        SubtopicMasteryRecord.student_id == self.student_id,
                        SubtopicMasteryRecord.subtopic_id.in_(list(event_sub_ids)),
                    )
                ).scalars()
            )
            self.assertEqual(len(mastery_rows), 4)
            self.assertTrue(all(r.mcq_beginner_ratio == 1.0 and r.mcq_attempts_count == 1 for r in mastery_rows))

    def test_02_adaptive_difficulty_progresses_beginner_to_intermediate_to_advanced(self) -> None:
        with self.Session() as db:
            # Find a specific subtopic under python-loops
            sub = db.execute(select(Subtopic).where(Subtopic.slug == "py-for-loops-range")).scalar_one()

            # 1. Initial recommended difficulty -> beginner
            rec1 = get_recommended_difficulty(
                language_slug="python",
                mode="mcq",
                subtopic_slug=sub.slug,
                scope="subtopic",
                db=db,
            )
            self.assertEqual(rec1.recommended_difficulty, "beginner")

            provider = _PromptAwareGrandQuizProvider()
            sess1 = create_assessment_session(
                db,
                student_id=self.student_id,
                req=AssessmentSessionCreateRequest(
                    mode="mcq",
                    assessment_scope="subtopic",
                    subtopic_slug=sub.slug,
                    language_slug="python",
                    difficulty_mode="adaptive",
                    question_count=5,
                ),
                llm_provider=provider,
            )
            self.assertEqual(sess1.session.difficulty_level, "beginner")
            self.assertEqual(sess1.session.subtopic_slug, sub.slug)
            self.assertIn("Beginner tier", provider.calls[-1])

            # Answer 1st item correctly -> beginner ratio hits 1.0 (>= 0.75)
            submit_assessment_answer(
                db,
                student_id=self.student_id,
                session_id=sess1.session.id,
                item_id=sess1.items[0].id,
                req=AssessmentSubmitRequest(idempotency_key="adapt-beg-1", selected_option_index=0),
            )

            # 2. Recommended difficulty now automatically scales to intermediate!
            rec2 = get_recommended_difficulty(
                language_slug="python",
                mode="mcq",
                subtopic_slug=sub.slug,
                scope="subtopic",
                db=db,
            )
            self.assertEqual(rec2.recommended_difficulty, "intermediate")

            sess2 = create_assessment_session(
                db,
                student_id=self.student_id,
                req=AssessmentSessionCreateRequest(
                    mode="mcq",
                    assessment_scope="subtopic",
                    subtopic_slug=sub.slug,
                    language_slug="python",
                    difficulty_mode="adaptive",
                    question_count=5,
                ),
                llm_provider=provider,
            )
            self.assertEqual(sess2.session.difficulty_level, "intermediate")
            self.assertIn("Intermediate tier", provider.calls[-1])

            # Answer 1st intermediate item correctly -> intermediate ratio hits 1.0 (>= 0.75)
            submit_assessment_answer(
                db,
                student_id=self.student_id,
                session_id=sess2.session.id,
                item_id=sess2.items[0].id,
                req=AssessmentSubmitRequest(idempotency_key="adapt-int-1", selected_option_index=0),
            )

            # 3. Recommended difficulty now scales to advanced!
            rec3 = get_recommended_difficulty(
                language_slug="python",
                mode="mcq",
                subtopic_slug=sub.slug,
                scope="subtopic",
                db=db,
            )
            self.assertEqual(rec3.recommended_difficulty, "advanced")

            sess3 = create_assessment_session(
                db,
                student_id=self.student_id,
                req=AssessmentSessionCreateRequest(
                    mode="mcq",
                    assessment_scope="subtopic",
                    subtopic_slug=sub.slug,
                    language_slug="python",
                    difficulty_mode="adaptive",
                    question_count=5,
                ),
                llm_provider=provider,
            )
            self.assertEqual(sess3.session.difficulty_level, "advanced")
            self.assertIn("Advanced tier", provider.calls[-1])

            # Practical challenge adaptive tier also starts at beginner and respects subtopic_slug
            chal_provider = _QueuedProvider([_valid_challenge_json("python", "For Loop Sum")])
            chal = create_challenge_session(
                db,
                student_id=self.student_id,
                req=ChallengeSessionCreateRequest(
                    subtopic_slug=sub.slug,
                    language_slug="python",
                    difficulty_mode="adaptive",
                ),
                adapter=_CompileErrorSandbox(),
                llm_provider=chal_provider,
            )
            self.assertEqual(chal.difficulty_level, "beginner")
            self.assertEqual(chal.subtopic_slug, sub.slug)

    def test_03_compile_error_partial_logic_credit_bounded_graceful_fallback_and_draft_zero(self) -> None:
        with self.Session() as db:
            sub = db.execute(select(Subtopic).where(Subtopic.slug == "cpp-for-loops")).scalar_one()
            chal = create_challenge_session(
                db,
                student_id=self.student_id,
                req=ChallengeSessionCreateRequest(
                    subtopic_slug=sub.slug,
                    language_slug="cpp",
                    difficulty_mode="adaptive",
                ),
                adapter=_CompileErrorSandbox(),
                llm_provider=_QueuedProvider([_valid_challenge_json("cpp", "C++ Loop Sum")]),
            )

            # 1. Podman compile_error + minor_syntax with 90% logic - 20% penalty => 70% clamped to 65% cap!
            minor_review_json = json.dumps(
                {
                    "logic_score_percent": 90,
                    "error_severity": "minor_syntax",
                    "syntax_deduction_percent": 20,
                    "feedback": "Your loop accumulates the sum accurately. Add the missing semicolon before 'return 0;'.",
                }
            )
            res_minor = submit_challenge_solution(
                db,
                student_id=self.student_id,
                session_id=chal.session_id,
                req=ChallengeSubmitRequest(idempotency_key="cpp-minor-1", code="int main(){ return 0 }"),
                adapter=_CompileErrorSandbox(status="compile_error"),
                llm_provider=_QueuedProvider([minor_review_json]),
            )
            self.assertFalse(res_minor.sandbox_unavailable)
            self.assertEqual(res_minor.attempt.status, "failed")
            self.assertFalse(res_minor.attempt.is_correct)
            self.assertEqual(res_minor.session_status, "in_progress")
            self.assertIsNotNone(res_minor.attempt.logic_review)
            assert res_minor.attempt.logic_review is not None
            self.assertEqual(res_minor.attempt.logic_review.partial_credit_percent, 65.0)
            self.assertEqual(res_minor.attempt.logic_review.error_severity, "minor_syntax")

            ev1 = db.execute(
                select(LearningEvent).where(LearningEvent.id == res_minor.attempt.learning_event_id)
            ).scalar_one()
            self.assertEqual(ev1.evidence_origin, "syntax_partial_logic")
            self.assertEqual(ev1.subtopic_id, sub.id)
            self.assertEqual(json.loads(ev1.details_json)["partial_ratio"], 0.65)

            rec_after_minor = db.execute(
                select(SubtopicMasteryRecord).where(
                    SubtopicMasteryRecord.student_id == self.student_id,
                    SubtopicMasteryRecord.subtopic_id == sub.id,
                )
            ).scalar_one()
            self.assertEqual(rec_after_minor.coding_beginner_ratio, 0.65)
            self.assertLess(rec_after_minor.total_percent, 100.0)

            # 2. Python SyntaxError also triggers bounded review; major_syntax capped at 0.35
            py_sub = db.execute(select(Subtopic).where(Subtopic.slug == "py-for-loops-range")).scalar_one()
            py_chal = create_challenge_session(
                db,
                student_id=self.student_id,
                req=ChallengeSessionCreateRequest(
                    subtopic_slug=py_sub.slug,
                    language_slug="python",
                    difficulty_mode="adaptive",
                ),
                adapter=_CompileErrorSandbox(),
                llm_provider=_QueuedProvider([_valid_challenge_json("python", "Py Loop")]),
            )
            major_review_json = json.dumps(
                {
                    "logic_score_percent": 85,
                    "error_severity": "major_syntax",
                    "syntax_deduction_percent": 25,
                    "feedback": "Core loop logic is present, but the colon and indentation block are broken.",
                }
            )
            res_py_major = submit_challenge_solution(
                db,
                student_id=self.student_id,
                session_id=py_chal.session_id,
                req=ChallengeSubmitRequest(idempotency_key="py-major-1", code="for i in range(5)\nprint(i)"),
                adapter=_CompileErrorSandbox(status="runtime_error", stderr="SyntaxError: expected ':'"),
                llm_provider=_QueuedProvider([major_review_json]),
            )
            self.assertIsNotNone(res_py_major.attempt.logic_review)
            assert res_py_major.attempt.logic_review is not None
            self.assertEqual(res_py_major.attempt.logic_review.partial_credit_percent, 35.0)

            # 3. Ollama unavailable -> graceful 0% fallback with raw compiler diagnostics (never crashes)
            res_offline = submit_challenge_solution(
                db,
                student_id=self.student_id,
                session_id=py_chal.session_id,
                req=ChallengeSubmitRequest(idempotency_key="py-offline-1", code="for i in range(5)\nprint(i)"),
                adapter=_CompileErrorSandbox(status="runtime_error", stderr="SyntaxError: expected ':'"),
                llm_provider=_QueuedProvider([LLMConnectionError("Ollama down")]),
            )
            self.assertEqual(res_offline.attempt.status, "failed")
            self.assertIsNone(res_offline.attempt.logic_review)
            ev_off = db.execute(
                select(LearningEvent).where(LearningEvent.id == res_offline.attempt.learning_event_id)
            ).scalar_one()
            self.assertEqual(ev_off.evidence_origin, "execution_result")

            # 4. Podman stopped (draft_unexecuted) -> ZERO partial credit & AI review NEVER invoked
            never_called_provider = _QueuedProvider([minor_review_json])
            res_draft = submit_challenge_solution(
                db,
                student_id=self.student_id,
                session_id=chal.session_id,
                req=ChallengeSubmitRequest(idempotency_key="cpp-draft-1", code="int main(){ return 0 }"),
                adapter=_StoppedSandbox(),
                llm_provider=never_called_provider,
            )
            self.assertTrue(res_draft.sandbox_unavailable)
            self.assertEqual(res_draft.attempt.status, "draft_unexecuted")
            self.assertIsNone(res_draft.attempt.logic_review)
            self.assertEqual(len(never_called_provider.calls), 0)
            ev_draft = db.execute(
                select(LearningEvent).where(LearningEvent.id == res_draft.attempt.learning_event_id)
            ).scalar_one()
            self.assertEqual(ev_draft.outcome_status, "unavailable")
            self.assertEqual(ev_draft.evidence_origin, "execution_result")

    def test_04_output_prediction_podman_and_consistency_verification(self) -> None:
        class _SnippetVerifySandbox:
            def __init__(self) -> None:
                self.executed_codes: list[str] = []

            def check_status(self) -> SandboxStatus:
                return SandboxStatus(
                    available=True,
                    runtime="podman",
                    reason="Podman ready.",
                    supported_languages=("python", "cpp", "java"),
                    limits={"memory": "256m"},
                )

            def execute(self, req, *, run_timeout_seconds=None) -> ExecutionResult:
                self.executed_codes.append(req.code)
                if "bad_syntax" in req.code:
                    return ExecutionResult(
                        status="compile_error",
                        stdout="",
                        stderr="error: 'bad_syntax' was not declared",
                        exit_code=1,
                        duration_ms=10,
                    )
                if "999" in req.code:
                    return ExecutionResult(
                        status="passed",
                        stdout="999\n",
                        stderr="",
                        exit_code=0,
                        duration_ms=10,
                    )
                return ExecutionResult(
                    status="passed",
                    stdout="20\n",
                    stderr="",
                    exit_code=0,
                    duration_ms=10,
                )

        batch1 = json.dumps(
            {
                "questions": [
                    {
                        "question_subtype": "output_prediction",
                        "stem": "What will this C++ code output?",
                        "code_snippet": "int x = 10;\nx += 10;\nstd::cout << x;",
                        "options": ["10", "20", "30", "0"],
                        "correct_option_label": "A",
                        "correct_option_text": "10",
                        "correct_index": 0,
                        "explanation": "x starts at 10 so it prints 10.",
                    },
                    {
                        "question_subtype": "conceptual",
                        "stem": "Which C++ keyword defines a compile-time constant?",
                        "code_snippet": None,
                        "options": ["var", "constexpr", "let", "mut"],
                        "correct_option_label": "A",
                        "correct_option_text": "constexpr",
                        "correct_index": 0,
                        "explanation": "The correct answer is constexpr.",
                    },
                ]
            }
        )
        # Batch 2 has 1 uncompilable + 1 optionless stdout (both rejected)
        batch2 = json.dumps(
            {
                "questions": [
                    {
                        "question_subtype": "output_prediction",
                        "stem": "Broken snippet?",
                        "code_snippet": "bad_syntax;",
                        "options": ["1", "2", "3", "4"],
                        "correct_option_label": "A",
                        "correct_option_text": "1",
                        "correct_index": 0,
                        "explanation": "Prints 1.",
                    },
                    {
                        "question_subtype": "output_prediction",
                        "stem": "Optionless stdout?",
                        "code_snippet": "std::cout << 999;",
                        "options": ["1", "2", "3", "4"],
                        "correct_option_label": "A",
                        "correct_option_text": "1",
                        "correct_index": 0,
                        "explanation": "Prints 1.",
                    },
                ]
            }
        )
        # Batch 3 has conceptual explanation contradicting label A -> auto-corrected to C
        batch3 = json.dumps(
            {
                "questions": [
                    {
                        "question_subtype": "conceptual",
                        "stem": "What is the size of bool typically in C++?",
                        "code_snippet": None,
                        "options": ["8 bytes", "4 bytes", "1 byte", "16 bytes"],
                        "correct_option_label": "A",
                        "correct_option_text": "8 bytes",
                        "correct_index": 0,
                        "explanation": "The result is 1 byte on standard platforms.",
                    },
                    {
                        "question_subtype": "conceptual",
                        "stem": "Which header provides std::cout?",
                        "code_snippet": None,
                        "options": ["<stdio.h>", "<iostream>", "<string>", "<vector>"],
                        "correct_option_label": "B",
                        "correct_option_text": "<iostream>",
                        "correct_index": 1,
                        "explanation": "std::cout is declared in <iostream>.",
                    },
                ]
            }
        )
        batch4 = json.dumps(
            {
                "questions": [
                    {
                        "question_subtype": "conceptual",
                        "stem": "Which operator reads from std::cin?",
                        "code_snippet": None,
                        "options": ["<<", ">>", "->", "::"],
                        "correct_option_label": "B",
                        "correct_option_text": ">>",
                        "correct_index": 1,
                        "explanation": ">> is the extraction operator.",
                    }
                ]
            }
        )

        sandbox = _SnippetVerifySandbox()
        provider = _QueuedProvider([batch1, batch2, batch3, batch4])
        with self.Session() as db:
            sess = create_assessment_session(
                db,
                student_id=self.student_id,
                req=AssessmentSessionCreateRequest(
                    mode="mcq",
                    topic_text="C++ Variables & Types",
                    language_slug="cpp",
                    question_count=5,
                ),
                llm_provider=provider,
                execution_adapter=sandbox,  # type: ignore[arg-type]
            )
            self.assertEqual(len(sess.items), 5)
            # Verify snippet was wrapped with int main() for Podman verification
            self.assertTrue(any("int main()" in c for c in sandbox.executed_codes))

            # Item 0: wrong LLM label "A" ("10") was auto-corrected to "B" ("20")
            db_item0 = db.execute(
                select(AssessmentItem).where(AssessmentItem.id == sess.items[0].id)
            ).scalar_one()
            self.assertEqual(json.loads(db_item0.expected_answer_json)["correct_option_index"], 1)

            # Item 1: correct_option_text ("constexpr") overrode wrong label "A"
            db_item1 = db.execute(
                select(AssessmentItem).where(AssessmentItem.id == sess.items[1].id)
            ).scalar_one()
            self.assertEqual(json.loads(db_item1.expected_answer_json)["correct_option_index"], 1)

            # Item 2: explanation ("1 byte") overrode wrong label "A" -> index 2
            db_item2 = db.execute(
                select(AssessmentItem).where(AssessmentItem.id == sess.items[2].id)
            ).scalar_one()
            self.assertEqual(json.loads(db_item2.expected_answer_json)["correct_option_index"], 2)

            # Uncompilable & optionless items were rejected
            stems = [it.prompt_text for it in sess.items]
            self.assertNotIn("Broken snippet?", stems)
            self.assertNotIn("Optionless stdout?", stems)

    def test_05_podman_partial_test_pass_credit_and_broad_topic_attribution(self) -> None:
        class _PartialPassSandbox:
            def __init__(self, pass_count: int) -> None:
                self.pass_count = pass_count

            def check_status(self) -> SandboxStatus:
                return SandboxStatus(
                    available=True,
                    runtime="podman",
                    reason="Podman ready.",
                    supported_languages=("python", "cpp", "java"),
                    limits={"memory": "256m"},
                )

            def execute_batch(self, language_slug: str, code: str, stdins: list[str]) -> list[ExecutionResult]:
                expected_map = {"2": "2", "5": "5", "10": "10", "99": "99"}
                out: list[ExecutionResult] = []
                for idx, st in enumerate(stdins):
                    if idx < self.pass_count:
                        out.append(
                            ExecutionResult(
                                status="passed",
                                stdout=expected_map.get(st, st) + "\n",
                                stderr="",
                                exit_code=0,
                                duration_ms=12,
                            )
                        )
                    else:
                        out.append(
                            ExecutionResult(
                                status="passed",
                                stdout="WRONG\n",
                                stderr="",
                                exit_code=0,
                                duration_ms=12,
                            )
                        )
                return out

        with self.Session() as db:
            chal = create_challenge_session(
                db,
                student_id=self.student_id,
                req=ChallengeSessionCreateRequest(
                    topic_slug="cpp-loops",
                    language_slug="cpp",
                    difficulty_mode="beginner",
                ),
                adapter=_PartialPassSandbox(2),  # type: ignore[arg-type]
                llm_provider=_QueuedProvider([_valid_challenge_json("cpp", "Loop Partial")]),
            )
            # 1. 0/4 passing tests -> 0% partial credit
            res_zero = submit_challenge_solution(
                db,
                student_id=self.student_id,
                session_id=chal.session_id,
                req=ChallengeSubmitRequest(
                    idempotency_key="partial-0-4",
                    code="#include <iostream>\nint main(){ while(false){} return 0; }",
                ),
                adapter=_PartialPassSandbox(0),  # type: ignore[arg-type]
            )
            self.assertEqual(res_zero.attempt.status, "failed")
            self.assertEqual(res_zero.attempt.partial_credit_percent, 0)

            # 2. 2/4 passing tests with while-loop -> 50% partial credit & cpp-while-loops 1.0x
            res_half = submit_challenge_solution(
                db,
                student_id=self.student_id,
                session_id=chal.session_id,
                req=ChallengeSubmitRequest(
                    idempotency_key="partial-2-4",
                    code="#include <iostream>\nint main(){ int i=0; while(i<1){ i++; } return 0; }",
                ),
                adapter=_PartialPassSandbox(2),  # type: ignore[arg-type]
            )
            self.assertEqual(res_half.attempt.status, "failed")
            self.assertFalse(res_half.attempt.is_correct)
            self.assertEqual(res_half.attempt.partial_credit_percent, 50)
            ev = db.execute(
                select(LearningEvent).where(LearningEvent.id == res_half.attempt.learning_event_id)
            ).scalar_one()
            self.assertEqual(ev.evidence_origin, "podman_partial_tests")

            while_sub = db.execute(select(Subtopic).where(Subtopic.slug == "cpp-while-loops")).scalar_one()
            for_sub = db.execute(select(Subtopic).where(Subtopic.slug == "cpp-for-loops")).scalar_one()
            while_rec = db.execute(
                select(SubtopicMasteryRecord).where(
                    SubtopicMasteryRecord.student_id == self.student_id,
                    SubtopicMasteryRecord.subtopic_id == while_sub.id,
                )
            ).scalar_one()
            for_rec = db.execute(
                select(SubtopicMasteryRecord).where(
                    SubtopicMasteryRecord.student_id == self.student_id,
                    SubtopicMasteryRecord.subtopic_id == for_sub.id,
                )
            ).scalar_one()
            self.assertEqual(while_rec.coding_beginner_ratio, 0.5)
            self.assertGreater(while_rec.coding_score, 0.0)
            self.assertEqual(for_rec.coding_beginner_ratio, 0.25)


if __name__ == "__main__":
    unittest.main()
