import asyncio
import json
import re
import tempfile
import unittest
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.api.analytics import get_analytics_language_roadmap
from app.api.assessments import get_assessment_sessions, post_assessment_item_submit
from app.api.weakness import (
    get_weakness_diagnosis,
    post_weakness_explain_stream,
    post_weakness_practice_coding,
    post_weakness_practice_mcq,
)
from app.db.session import create_sqlite_engine, transaction_scope
from app.main import create_app
from app.models.assessment import AssessmentAttempt, AssessmentItem, AssessmentSession
from app.models.curriculum import ProgrammingLanguage, Subtopic, Topic
from app.models.learning_event import LearningEvent
from app.models.learning_profile import SubtopicMasteryRecord
from app.models.student import new_uuid, utc_now
from app.repositories.student_repo import create_local_student
from app.schemas.assessment import AssessmentSubmitRequest
from app.schemas.weakness import (
    WeaknessExplainRequest,
    WeaknessPracticeCodingRequest,
    WeaknessPracticeMCQRequest,
)
from app.services.ai_admission import AdmissionLease, ai_admission
from app.services.curriculum_seed import seed_representative_curriculum
from app.services.llm_provider import LLMChatRequest, LLMProvider, LLMRequest, LLMResponse
from app.storage_paths import ensure_db_parent_dir, resolve_storage_paths


class _FakeWeaknessLLMProvider(LLMProvider):
    provider_name = "ollama"
    default_model = "qwen2.5-coder:7b"

    def __init__(self) -> None:
        self.chat_requests: list[LLMChatRequest] = []
        self.generate_prompts: list[str] = []

    def is_available(self) -> bool:
        return True

    def chat_stream(self, request: LLMChatRequest):
        self.chat_requests.append(request)
        if request.on_done_reason is not None:
            request.on_done_reason("stop")
        yield "Here is why your loop boundary failed:\n\n"
        yield "```python\nwhile x >= 0:\n    x -= 1\n```\n"
        yield "Next: run a targeted coding check."

    def generate(self, request: LLMRequest) -> LLMResponse:
        self.generate_prompts.append(request.prompt)
        # Coding challenge prompt
        if "visible_tests" in request.prompt and "hidden_tests" in request.prompt:
            payload = {
                "title": "Fix Negative Edge Case Loop",
                "instructions": "Read n from stdin and sum positive integers up to n; print 0 if n <= 0.",
                "constraints": "Handle n <= 0 cleanly.",
                "starter_code": "n = int(input())\nprint(0)\n",
                "visible_tests": [
                    {"stdin": "4\n", "expected_stdout": "10", "description": "Positive input"},
                    {"stdin": "0\n", "expected_stdout": "0", "description": "Zero boundary"},
                ],
                "hidden_tests": [
                    {"stdin": "-3\n", "expected_stdout": "0", "description": "Negative input edge case"},
                    {"stdin": "5\n", "expected_stdout": "15", "description": "Larger positive"},
                ],
            }
            return LLMResponse(
                text=json.dumps(payload),
                model=self.default_model,
                provider=self.provider_name,
                finish_status="stop",
            )

        # MCQ / Grand quiz prompt
        slots = re.findall(
            r'subtopic_slug="([^"]+)"\s*\|\s*topic="([^"]+)"\s*\|\s*subtopic="([^"]+)"\s*\|\s*stage="([^"]+)"\s*\|\s*question_subtype="([^"]+)"',
            request.prompt,
        )
        questions = []
        if slots:
            for idx, (sub_slug, topic_title, sub_title, _stage, subtype) in enumerate(slots):
                if subtype == "output_prediction":
                    questions.append(
                        {
                            "subtopic_slug": sub_slug,
                            "question_subtype": "output_prediction",
                            "stem": f"Trace this {sub_title} snippet ({len(self.generate_prompts)}-{idx}):",
                            "code_snippet": f"x = {idx + 2}\nprint(x * 2)",
                            "options": [str((idx + 2) * 2), "0", "99", "Error"],
                            "correct_index": 0,
                            "correct_option_label": "A",
                            "correct_option_text": str((idx + 2) * 2),
                            "explanation": f"Prints {(idx + 2) * 2}.",
                            "misconception_note": None,
                        }
                    )
                else:
                    questions.append(
                        {
                            "subtopic_slug": sub_slug,
                            "question_subtype": "conceptual",
                            "stem": f"Which rule fixes the {sub_title} pitfall ({len(self.generate_prompts)}-{idx})?",
                            "code_snippet": None,
                            "options": [
                                f"Correct guard for {sub_slug}",
                                "Incorrect option B",
                                "Incorrect option C",
                                "Incorrect option D",
                            ],
                            "correct_index": 0,
                            "correct_option_label": "A",
                            "correct_option_text": f"Correct guard for {sub_slug}",
                            "explanation": f"Explains {sub_title} in {topic_title}.",
                            "misconception_note": None,
                        }
                    )
        else:
            c_match = re.search(r"-\s*(\d+)\s+items\s+with\s+\"question_subtype\":\s*\"conceptual\"", request.prompt)
            o_match = re.search(r"-\s*(\d+)\s+items\s+with\s+\"question_subtype\":\s*\"output_prediction\"", request.prompt)
            c_cnt = int(c_match.group(1)) if c_match else 1
            o_cnt = int(o_match.group(1)) if o_match else 1
            for i in range(c_cnt):
                questions.append(
                    {
                        "subtopic_slug": None,
                        "question_subtype": "conceptual",
                        "stem": f"Targeted conceptual check #{len(self.generate_prompts)}-{i}",
                        "code_snippet": None,
                        "options": ["Correct concept", "Wrong B", "Wrong C", "Wrong D"],
                        "correct_index": 0,
                        "correct_option_label": "A",
                        "correct_option_text": "Correct concept",
                        "explanation": "Correct concept explanation.",
                        "misconception_note": None,
                    }
                )
            for i in range(o_cnt):
                questions.append(
                    {
                        "subtopic_slug": None,
                        "question_subtype": "output_prediction",
                        "stem": f"Targeted output check #{len(self.generate_prompts)}-{i}",
                        "code_snippet": f"n = {i + 3}\nprint(n + 1)",
                        "options": [str(i + 4), "0", "99", "Error"],
                        "correct_index": 0,
                        "correct_option_label": "A",
                        "correct_option_text": str(i + 4),
                        "explanation": f"Prints {i + 4}.",
                        "misconception_note": None,
                    }
                )

        return LLMResponse(
            text=json.dumps({"questions": questions}),
            model=self.default_model,
            provider=self.provider_name,
            finish_status="stop",
        )


def _drain_sse_events(streaming_response) -> list[dict]:
    async def _drain() -> str:
        parts: list[str] = []
        async for chunk in streaming_response.body_iterator:
            parts.append(chunk.decode("utf-8") if isinstance(chunk, (bytes, bytearray)) else str(chunk))
        return "".join(parts)

    raw_text = asyncio.run(_drain())
    events: list[dict] = []
    for line in raw_text.splitlines():
        if line.startswith("data: "):
            events.append(json.loads(line[6:]))
    return events


class WeaknessLabTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._paths = resolve_storage_paths({"STUDY_BUDDY_DATA_ROOT": self._tmp.name})
        ensure_db_parent_dir(self._paths.db_path)
        cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        cfg.set_main_option("sqlalchemy.url", self._paths.database_url)
        command.upgrade(cfg, "head")

        self.engine = create_sqlite_engine(self._paths.database_url)
        self.SessionLocal = sessionmaker(bind=self.engine, autoflush=False, autocommit=False)
        self.db = self.SessionLocal()
        seed_representative_curriculum(self.db)
        self.student = create_local_student(self.db, display_name="Weakness Tester")
        self.fake_llm = _FakeWeaknessLLMProvider()

    def tearDown(self) -> None:
        self.db.close()
        self.engine.dispose()
        self._tmp.cleanup()

    def _get_subtopic(self, slug: str) -> tuple[Subtopic, Topic]:
        sub = self.db.execute(select(Subtopic).where(Subtopic.slug == slug)).scalar_one()
        topic = self.db.execute(select(Topic).where(Topic.id == sub.topic_id)).scalar_one()
        return sub, topic

    def test_00_router_registered_in_app(self) -> None:
        app = create_app()
        paths = {r.path for r in app.routes}
        self.assertIn("/api/weakness/diagnosis", paths)
        self.assertIn("/api/weakness/explain/stream", paths)
        self.assertIn("/api/weakness/practice/mcq", paths)
        self.assertIn("/api/weakness/practice/coding", paths)

    def test_01_untouched_language_returns_no_activity_and_400_on_actions(self) -> None:
        diag = get_weakness_diagnosis(
            language_slug="python",
            scope="language",
            topic_slug=None,
            subtopic_slug=None,
            db=self.db,
        )
        self.assertFalse(diag.has_sufficient_data)
        self.assertEqual(diag.touched_subtopic_count, 0)
        self.assertEqual(diag.empty_reason, "no_activity_yet")
        self.assertEqual(diag.weak_subtopics, [])
        self.assertEqual(diag.available_filters.topics, [])

        with self.assertRaises(HTTPException) as ctx1:
            post_weakness_explain_stream(
                WeaknessExplainRequest(language_slug="python", scope="language"),
                db=self.db,
                provider=self.fake_llm,
            )
        self.assertEqual(ctx1.exception.status_code, 400)
        self.assertEqual(ctx1.exception.detail["code"], "NO_WEAKNESS_DATA")

        with self.assertRaises(HTTPException) as ctx2:
            post_weakness_practice_mcq(
                WeaknessPracticeMCQRequest(language_slug="python", scope="language", question_count=4),
                db=self.db,
                provider=self.fake_llm,
            )
        self.assertEqual(ctx2.exception.status_code, 400)
        self.assertEqual(ctx2.exception.detail["code"], "NO_WEAKNESS_DATA")

        with self.assertRaises(HTTPException) as ctx3:
            post_weakness_practice_coding(
                WeaknessPracticeCodingRequest(language_slug="python", scope="language"),
                db=self.db,
                provider=self.fake_llm,
            )
        self.assertEqual(ctx3.exception.status_code, 400)
        self.assertEqual(ctx3.exception.detail["code"], "NO_WEAKNESS_DATA")

    def test_02_touched_only_gap_classification_scopes_and_mastered_exclusion(self) -> None:
        sub_while, topic_loops = self._get_subtopic("py-while-loops-sentinel")
        sub_for, _ = self._get_subtopic("py-for-loops-range")
        sub_vars, topic_vars = self._get_subtopic("py-variables-dynamic-typing")
        sub_if, _ = self._get_subtopic("py-if-elif-else-truthiness")
        sub_noncoding, topic_noncoding, nc_lang_row = self.db.execute(
            select(Subtopic, Topic, ProgrammingLanguage)
            .join(Topic, Topic.id == Subtopic.topic_id)
            .join(ProgrammingLanguage, ProgrammingLanguage.id == Topic.language_id)
            .where(Subtopic.coding_weight == 0, Topic.is_active.is_(True))
            .limit(1)
        ).one()

        now = utc_now()
        c_sess = AssessmentSession(
            id=new_uuid(),
            student_id=self.student.id,
            assessment_mode="practical",
            assessment_scope="subtopic",
            status="in_progress",
            topic_id=topic_loops.id,
            subtopic_id=sub_while.id,
            language_slug="python",
            difficulty_level="beginner",
            total_items=1,
            answered_items=1,
            correct_items=0,
            score_pct=0.0,
            started_at=now,
            updated_at=now,
        )
        c_item = AssessmentItem(
            id=new_uuid(),
            session_id=c_sess.id,
            item_index=0,
            item_type="practical",
            source_type="ai_generated",
            topic_id=topic_loops.id,
            subtopic_id=sub_while.id,
            language_slug="python",
            prompt_text="Write a while loop handling negative inputs.",
            code_snippet="n = int(input())",
            expected_answer_json=json.dumps({"test_cases": []}),
            explanation_text="",
            provenance_json="{}",
        )
        c_attempt = AssessmentAttempt(
            id=new_uuid(),
            session_id=c_sess.id,
            item_id=c_item.id,
            student_id=self.student.id,
            idempotency_key="weak-coding-1",
            payload_hash="hash-c1",
            submitted_answer_json=json.dumps(
                {
                    "visible_passed": 2,
                    "visible_total": 2,
                    "hidden_passed": 0,
                    "hidden_total": 2,
                    "partial_credit_percent": 50,
                    "visible_results": [
                        {"test_id": "v1", "passed": True, "status": "passed", "description": "Positive"},
                        {"test_id": "v2", "passed": True, "status": "passed", "description": "Zero"},
                    ],
                }
            ),
            is_correct=False,
            outcome_status="failed",
            feedback_text="Passed 2/2 visible tests and 0/2 hidden tests.",
            submitted_at=now,
        )

        m_sess = AssessmentSession(
            id=new_uuid(),
            student_id=self.student.id,
            assessment_mode="mcq",
            assessment_scope="subtopic",
            status="completed",
            topic_id=topic_loops.id,
            subtopic_id=sub_for.id,
            language_slug="python",
            difficulty_level="beginner",
            total_items=1,
            answered_items=1,
            correct_items=0,
            score_pct=0.0,
            started_at=now,
            completed_at=now,
            updated_at=now,
        )
        m_item = AssessmentItem(
            id=new_uuid(),
            session_id=m_sess.id,
            item_index=0,
            item_type="output_prediction",
            source_type="ai_generated",
            topic_id=topic_loops.id,
            subtopic_id=sub_for.id,
            language_slug="python",
            prompt_text="What does range(1, 5, 2) print in this loop?",
            code_snippet="for i in range(1, 5, 2): print(i)",
            options_json=json.dumps(["1 3", "1 3 5", "1 2 3 4", "2 4"]),
            expected_answer_json=json.dumps({"correct_option_index": 0}),
            explanation_text="range(1, 5, 2) stops before 5.",
            provenance_json="{}",
        )
        m_attempt = AssessmentAttempt(
            id=new_uuid(),
            session_id=m_sess.id,
            item_id=m_item.id,
            student_id=self.student.id,
            idempotency_key="weak-mcq-1",
            payload_hash="hash-m1",
            submitted_answer_json=json.dumps({"selected_option_index": 1}),
            is_correct=False,
            outcome_status="incorrect",
            feedback_text="Not quite.",
            submitted_at=now,
        )

        with transaction_scope(self.db):
            self.db.add_all([c_sess, c_item, c_attempt, m_sess, m_item, m_attempt])
            self.db.add_all(
                [
                    SubtopicMasteryRecord(
                        student_id=self.student.id,
                        subtopic_id=sub_while.id,
                        language_slug="python",
                        theory_score=20.0,
                        theory_source="chat_studied",
                        coding_beginner_ratio=0.5,
                        mcq_score=0.0,
                        coding_score=5.0,
                        total_percent=25.0,
                        chat_turns_count=2,
                        coding_attempts_count=1,
                    ),
                    SubtopicMasteryRecord(
                        student_id=self.student.id,
                        subtopic_id=sub_for.id,
                        language_slug="python",
                        theory_score=20.0,
                        theory_source="chat_studied",
                        mcq_score=0.0,
                        coding_score=0.0,
                        total_percent=20.0,
                        chat_turns_count=2,
                        mcq_attempts_count=1,
                    ),
                    SubtopicMasteryRecord(
                        student_id=self.student.id,
                        subtopic_id=sub_vars.id,
                        language_slug="python",
                        theory_score=20.0,
                        theory_source="chat_studied",
                        mcq_score=0.0,
                        coding_score=0.0,
                        total_percent=20.0,
                        chat_turns_count=2,
                    ),
                    SubtopicMasteryRecord(
                        student_id=self.student.id,
                        subtopic_id=sub_if.id,
                        language_slug="python",
                        theory_score=30.0,
                        theory_source="chat_studied",
                        mcq_beginner_ratio=1.0,
                        mcq_intermediate_ratio=1.0,
                        coding_beginner_ratio=1.0,
                        coding_intermediate_ratio=1.0,
                        mcq_score=25.0,
                        coding_score=30.0,
                        total_percent=85.0,
                        chat_turns_count=3,
                        mcq_attempts_count=4,
                        coding_attempts_count=2,
                    ),
                ]
            )

        diag = get_weakness_diagnosis(
            language_slug="python",
            scope="language",
            topic_slug=None,
            subtopic_slug=None,
            db=self.db,
        )
        self.assertTrue(diag.has_sufficient_data)
        self.assertEqual(diag.touched_subtopic_count, 4)
        self.assertEqual(diag.recommended_practice_mode, "coding")

        weak_slugs = [w.subtopic_slug for w in diag.weak_subtopics]
        self.assertEqual(set(weak_slugs), {"py-while-loops-sentinel", "py-for-loops-range", "py-variables-dynamic-typing"})
        self.assertNotIn("py-if-elif-else-truthiness", weak_slugs)
        self.assertEqual(weak_slugs[0], "py-while-loops-sentinel")

        while_item = diag.weak_subtopics[0]
        self.assertIn("coding_gap", while_item.gap_types)
        self.assertTrue(any("2/4" in note for note in while_item.evidence_notes))

        for_item = next(w for w in diag.weak_subtopics if w.subtopic_slug == "py-for-loops-range")
        self.assertIn("mcq_gap", for_item.gap_types)
        self.assertTrue(any("output_prediction" in note for note in for_item.evidence_notes))

        vars_item = next(w for w in diag.weak_subtopics if w.subtopic_slug == "py-variables-dynamic-typing")
        self.assertIn("practice_gap", vars_item.gap_types)

        filter_topic_slugs = {t.topic_slug for t in diag.available_filters.topics}
        self.assertNotIn("py-functions", filter_topic_slugs)

        t_diag = get_weakness_diagnosis(
            language_slug="python",
            scope="topic",
            topic_slug=topic_vars.slug,
            subtopic_slug=None,
            db=self.db,
        )
        self.assertEqual([w.subtopic_slug for w in t_diag.weak_subtopics], ["py-variables-dynamic-typing"])

        s_mastered = get_weakness_diagnosis(
            language_slug="python",
            scope="subtopic",
            topic_slug=None,
            subtopic_slug=sub_if.slug,
            db=self.db,
        )
        self.assertFalse(s_mastered.has_sufficient_data)
        self.assertEqual(s_mastered.empty_reason, "all_touched_topics_strong")

        nc_lang = nc_lang_row.slug
        with transaction_scope(self.db):
            self.db.add(
                SubtopicMasteryRecord(
                    student_id=self.student.id,
                    subtopic_id=sub_noncoding.id,
                    language_slug=nc_lang,
                    theory_score=10.0,
                    theory_source="chat_studied",
                    total_percent=10.0,
                    chat_turns_count=1,
                )
            )
        with self.assertRaises(HTTPException) as nc_ctx:
            post_weakness_practice_coding(
                WeaknessPracticeCodingRequest(
                    language_slug=nc_lang,  # type: ignore[arg-type]
                    scope="subtopic",
                    subtopic_slug=sub_noncoding.slug,
                ),
                db=self.db,
                provider=self.fake_llm,
            )
        self.assertEqual(nc_ctx.exception.status_code, 400)
        self.assertEqual(nc_ctx.exception.detail["code"], "NO_CODING_WEAKNESS_IN_SCOPE")

    def test_03_explain_stream_grounded_sse_admission_and_zero_mastery_inflation(self) -> None:
        sub_while, _ = self._get_subtopic("py-while-loops-sentinel")
        with transaction_scope(self.db):
            self.db.add(
                SubtopicMasteryRecord(
                    student_id=self.student.id,
                    subtopic_id=sub_while.id,
                    language_slug="python",
                    theory_score=10.0,
                    theory_source="chat_studied",
                    total_percent=10.0,
                    chat_turns_count=1,
                )
            )

        events_before = int(
            self.db.execute(
                select(func.count()).select_from(LearningEvent).where(LearningEvent.student_id == self.student.id)
            ).scalar_one()
        )

        # Busy admission controller returns 503
        lease = AdmissionLease(ai_admission, wait_seconds=0.0)
        try:
            with self.assertRaises(HTTPException) as busy_ctx:
                post_weakness_explain_stream(
                    WeaknessExplainRequest(language_slug="python", scope="language"),
                    db=self.db,
                    provider=self.fake_llm,
                )
            self.assertEqual(busy_ctx.exception.status_code, 503)
        finally:
            lease.release()

        # Normal SSE stream
        resp = post_weakness_explain_stream(
            WeaknessExplainRequest(language_slug="python", scope="language"),
            db=self.db,
            provider=self.fake_llm,
        )
        sse_events = _drain_sse_events(resp)
        self.assertEqual(ai_admission.active_count, 0)

        token_text = "".join(e["text"] for e in sse_events if e["type"] == "token")
        done_events = [e for e in sse_events if e["type"] == "done"]
        self.assertIn("loop boundary", token_text)
        self.assertEqual(len(done_events), 1)
        self.assertEqual(done_events[0]["targeted_subtopics"], ["py-while-loops-sentinel"])

        self.assertEqual(len(self.fake_llm.chat_requests), 1)
        req = self.fake_llm.chat_requests[0]
        self.assertEqual(req.repeat_penalty, 1.1)
        self.assertEqual(req.timeout_seconds, 45.0)
        self.assertIn("while Loops", req.messages[0].content)
        self.assertNotIn("Recursion", req.messages[0].content)

        events_after = int(
            self.db.execute(
                select(func.count()).select_from(LearningEvent).where(LearningEvent.student_id == self.student.id)
            ).scalar_one()
        )
        self.assertEqual(events_after, events_before)

    def test_04_practice_mcq_persists_session_appears_in_assessments_and_updates_roadmap(self) -> None:
        sub_for, _ = self._get_subtopic("py-for-loops-range")
        with transaction_scope(self.db):
            self.db.add(
                SubtopicMasteryRecord(
                    student_id=self.student.id,
                    subtopic_id=sub_for.id,
                    language_slug="python",
                    theory_score=10.0,
                    theory_source="chat_studied",
                    total_percent=10.0,
                    chat_turns_count=1,
                )
            )

        mcq_resp = post_weakness_practice_mcq(
            WeaknessPracticeMCQRequest(
                language_slug="python",
                scope="subtopic",
                subtopic_slug=sub_for.slug,
                question_count=3,
            ),
            db=self.db,
            provider=self.fake_llm,
        )
        session_id = mcq_resp.session.id
        self.assertEqual(len(mcq_resp.items), 3)
        self.assertEqual(mcq_resp.targeted_subtopic_titles, [sub_for.title])

        # Appears in GET /api/assessments/sessions
        sess_list = get_assessment_sessions(limit=20, db=self.db)
        self.assertIn(session_id, [s.id for s in sess_list.items])

        # Submit all answers -> updates /api/analytics/roadmap/python
        for idx, item in enumerate(mcq_resp.items):
            post_assessment_item_submit(
                session_id=session_id,
                item_id=item.id,
                payload=AssessmentSubmitRequest(idempotency_key=f"w-mcq-{idx}", selected_option_index=0),
                db=self.db,
            )

        roadmap = get_analytics_language_roadmap(language_slug="python", db=self.db)
        all_subs = [s for st in roadmap.stages for t in st.topics for s in t.subtopics]
        for_sub = next(s for s in all_subs if s.slug == sub_for.slug)
        self.assertGreater(for_sub.mcq_score, 0.0)

    def test_05_practice_coding_targets_highest_severity_coding_weakness(self) -> None:
        sub_while, _ = self._get_subtopic("py-while-loops-sentinel")
        sub_vars, _ = self._get_subtopic("py-variables-dynamic-typing")
        with transaction_scope(self.db):
            self.db.add_all(
                [
                    SubtopicMasteryRecord(
                        student_id=self.student.id,
                        subtopic_id=sub_while.id,
                        language_slug="python",
                        theory_score=20.0,
                        theory_source="chat_studied",
                        mcq_score=10.0,
                        coding_score=0.0,
                        total_percent=30.0,
                        chat_turns_count=2,
                        mcq_attempts_count=1,
                    ),
                    SubtopicMasteryRecord(
                        student_id=self.student.id,
                        subtopic_id=sub_vars.id,
                        language_slug="python",
                        theory_score=20.0,
                        theory_source="chat_studied",
                        total_percent=20.0,
                        chat_turns_count=2,
                    ),
                ]
            )

        ch = post_weakness_practice_coding(
            WeaknessPracticeCodingRequest(language_slug="python", scope="language"),
            db=self.db,
            provider=self.fake_llm,
        )
        self.assertEqual(ch.subtopic_slug, sub_while.slug)
        self.assertEqual(ch.language_slug, "python")
        self.assertEqual(len(ch.visible_tests), 2)
        self.assertEqual(ch.hidden_test_count, 2)
        self.assertTrue(any("TARGETED WEAKNESS FOCUS" in p for p in self.fake_llm.generate_prompts))


if __name__ == "__main__":
    unittest.main()
