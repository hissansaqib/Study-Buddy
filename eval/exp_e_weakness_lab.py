"""Experiment E: Weakness Lab Sanity Check — 6 synthetic student profiles."""

from __future__ import annotations

from datetime import timedelta
import json
import time
from typing import Any

from eval.datasets import EXP_E_PROFILES
from eval.env_utils import DisposableEnv
from eval.metrics import pct_with_ci


def run_experiment_e(env: DisposableEnv) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    from sqlalchemy import select

    from app.db.session import transaction_scope
    from app.models.assessment import AssessmentAttempt, AssessmentItem, AssessmentSession
    from app.models.curriculum import Subtopic, Topic
    from app.models.learning_profile import SubtopicMasteryRecord
    from app.models.student import new_uuid, utc_now
    from app.repositories.student_repo import create_local_student
    from app.services.weakness_service import diagnose_weaknesses

    with env.SessionLocal() as db:
        subs = {
            r.slug: r
            for r in db.execute(select(Subtopic).where(Subtopic.is_active.is_(True))).scalars()
        }
        topics = {
            r.id: r
            for r in db.execute(select(Topic).where(Topic.is_active.is_(True))).scalars()
        }

    sub_loops = subs["py-for-loops-range"]
    sub_strings = subs["py-strings-slicing"]
    now = utc_now()

    def _add_coding_attempt(db, student_id: str, sub: Subtopic, *, passed: bool) -> None:
        sid = new_uuid()
        iid = new_uuid()
        db.add(
            AssessmentSession(
                id=sid,
                student_id=student_id,
                assessment_mode="practical",
                assessment_scope="subtopic",
                status="completed" if passed else "in_progress",
                topic_id=sub.topic_id,
                subtopic_id=sub.id,
                language_slug="python",
                difficulty_level="beginner",
                total_items=1,
                answered_items=1,
                correct_items=1 if passed else 0,
                score_pct=100.0 if passed else 0.0,
                started_at=now,
                expires_at=now + timedelta(hours=1),
                updated_at=now,
            )
        )
        db.add(
            AssessmentItem(
                id=iid,
                session_id=sid,
                item_index=0,
                item_type="practical",
                source_type="canonical",
                topic_id=sub.topic_id,
                subtopic_id=sub.id,
                language_slug="python",
                prompt_text="Solve loop challenge",
                expected_answer_json="{}",
                explanation_text="Eval item",
                created_at=now,
            )
        )
        submitted = {
            "visible_passed": 2 if passed else 1,
            "visible_total": 2,
            "hidden_passed": 2 if passed else 0,
            "hidden_total": 2,
            "partial_credit_percent": 100 if passed else 25,
            "visible_results": [] if passed else [{"passed": False, "status": "wrong_answer", "description": "Boundary"}],
        }
        db.add(
            AssessmentAttempt(
                id=new_uuid(),
                session_id=sid,
                item_id=iid,
                student_id=student_id,
                idempotency_key=new_uuid(),
                payload_hash=new_uuid(),
                submitted_answer_json=json.dumps(submitted),
                is_correct=passed,
                outcome_status="passed" if passed else "failed",
                feedback_text="ok" if passed else "failed",
                submitted_at=now,
            )
        )

    def _add_mcq_attempt(db, student_id: str, sub: Subtopic, *, correct: bool) -> None:
        sid = new_uuid()
        iid = new_uuid()
        db.add(
            AssessmentSession(
                id=sid,
                student_id=student_id,
                assessment_mode="mcq",
                assessment_scope="subtopic",
                status="completed",
                topic_id=sub.topic_id,
                subtopic_id=sub.id,
                language_slug="python",
                difficulty_level="beginner",
                total_items=1,
                answered_items=1,
                correct_items=1 if correct else 0,
                score_pct=100.0 if correct else 0.0,
                started_at=now,
                expires_at=now + timedelta(hours=1),
                updated_at=now,
            )
        )
        db.add(
            AssessmentItem(
                id=iid,
                session_id=sid,
                item_index=0,
                item_type="mcq",
                source_type="canonical",
                topic_id=sub.topic_id,
                subtopic_id=sub.id,
                language_slug="python",
                prompt_text="Trace the loop range output",
                expected_answer_json="{}",
                explanation_text="Eval item",
                created_at=now,
            )
        )
        db.add(
            AssessmentAttempt(
                id=new_uuid(),
                session_id=sid,
                item_id=iid,
                student_id=student_id,
                idempotency_key=new_uuid(),
                payload_hash=new_uuid(),
                submitted_answer_json=json.dumps({"selected_option_index": 0}),
                is_correct=correct,
                outcome_status="correct" if correct else "incorrect",
                feedback_text="ok" if correct else "missed",
                submitted_at=now,
            )
        )

    rows: list[dict[str, Any]] = []
    failure_notes: list[str] = []
    passed_count = 0

    for spec in EXP_E_PROFILES:
        pname = spec["profile"]
        with env.SessionLocal() as db:
            st = create_local_student(db, display_name=f"Eval Weakness {pname}")
            with transaction_scope(db):
                if pname == "untouched":
                    expected_touched = set()
                elif pname == "mastered":
                    expected_touched = {sub_loops.slug}
                    db.add(
                        SubtopicMasteryRecord(
                            student_id=st.id,
                            subtopic_id=sub_loops.id,
                            language_slug="python",
                            theory_score=30.0,
                            mcq_score=30.0,
                            coding_score=40.0,
                            total_percent=100.0,
                            chat_turns_count=3,
                            mcq_attempts_count=2,
                            coding_attempts_count=1,
                        )
                    )
                    _add_coding_attempt(db, st.id, sub_loops, passed=True)
                elif pname == "coding_gap":
                    expected_touched = {sub_loops.slug}
                    db.add(
                        SubtopicMasteryRecord(
                            student_id=st.id,
                            subtopic_id=sub_loops.id,
                            language_slug="python",
                            theory_score=20.0,
                            mcq_score=20.0,
                            coding_score=0.0,
                            total_percent=40.0,
                            chat_turns_count=2,
                            mcq_attempts_count=2,
                            coding_attempts_count=1,
                        )
                    )
                    _add_coding_attempt(db, st.id, sub_loops, passed=False)
                elif pname == "mcq_gap":
                    expected_touched = {sub_loops.slug}
                    db.add(
                        SubtopicMasteryRecord(
                            student_id=st.id,
                            subtopic_id=sub_loops.id,
                            language_slug="python",
                            theory_score=20.0,
                            mcq_score=0.0,
                            coding_score=25.0,
                            total_percent=45.0,
                            chat_turns_count=2,
                            mcq_attempts_count=2,
                            coding_attempts_count=1,
                        )
                    )
                    _add_coding_attempt(db, st.id, sub_loops, passed=True)
                    _add_mcq_attempt(db, st.id, sub_loops, correct=False)
                elif pname == "theory_gap":
                    expected_touched = {sub_loops.slug}
                    db.add(
                        SubtopicMasteryRecord(
                            student_id=st.id,
                            subtopic_id=sub_loops.id,
                            language_slug="python",
                            theory_score=0.0,
                            mcq_score=10.0,
                            coding_score=25.0,
                            total_percent=35.0,
                            chat_turns_count=0,
                            mcq_attempts_count=1,
                            coding_attempts_count=1,
                        )
                    )
                    _add_coding_attempt(db, st.id, sub_loops, passed=True)
                    _add_mcq_attempt(db, st.id, sub_loops, correct=True)
                elif pname == "mixed":
                    expected_touched = {sub_loops.slug, sub_strings.slug}
                    db.add(
                        SubtopicMasteryRecord(
                            student_id=st.id,
                            subtopic_id=sub_loops.id,
                            language_slug="python",
                            theory_score=20.0,
                            mcq_score=20.0,
                            coding_score=0.0,
                            total_percent=40.0,
                            chat_turns_count=2,
                            mcq_attempts_count=2,
                            coding_attempts_count=1,
                        )
                    )
                    db.add(
                        SubtopicMasteryRecord(
                            student_id=st.id,
                            subtopic_id=sub_strings.id,
                            language_slug="python",
                            theory_score=20.0,
                            mcq_score=0.0,
                            coding_score=25.0,
                            total_percent=45.0,
                            chat_turns_count=2,
                            mcq_attempts_count=1,
                            coding_attempts_count=1,
                        )
                    )
                    _add_coding_attempt(db, st.id, sub_loops, passed=False)
                    _add_coding_attempt(db, st.id, sub_strings, passed=True)
                    _add_mcq_attempt(db, st.id, sub_strings, correct=False)

            t0 = time.perf_counter()
            diag = diagnose_weaknesses(db, student_id=st.id, language_slug="python", scope="language")
            elapsed = time.perf_counter() - t0

        filter_slugs = {
            s.subtopic_slug
            for t in diag.available_filters.topics
            for s in t.subtopics
        }
        untouched_leaked = filter_slugs - expected_touched
        actual_gaps = sorted({g for w in diag.weak_subtopics for g in w.gap_types})
        severities = [w.severity_score for w in diag.weak_subtopics]
        severity_sorted = severities == sorted(severities, reverse=True)

        ok = (
            diag.has_sufficient_data == spec["expected_has_sufficient_data"]
            and diag.empty_reason == spec["expected_empty_reason"]
            and diag.recommended_practice_mode == spec["expected_practice_mode"]
            and actual_gaps == sorted(spec["expected_gap_types"])
            and len(untouched_leaked) == 0
            and severity_sorted
        )
        if ok:
            passed_count += 1
        else:
            failure_notes.append(
                f"{spec['id']} ({pname}): has_data={diag.has_sufficient_data}, "
                f"empty_reason={diag.empty_reason}, mode={diag.recommended_practice_mode}, "
                f"gaps={actual_gaps}, leaked={sorted(untouched_leaked)}, severities={severities}"
            )

        rows.append(
            {
                "experiment_id": "E",
                "item_id": spec["id"],
                "language": "python",
                "input": pname,
                "baseline_output": "n/a",
                "study_buddy_output": (
                    f"data={diag.has_sufficient_data};empty={diag.empty_reason};"
                    f"mode={diag.recommended_practice_mode};gaps={actual_gaps};"
                    f"severities={severities};filters={sorted(filter_slugs)}"
                ),
                "ground_truth": (
                    f"data={spec['expected_has_sufficient_data']};empty={spec['expected_empty_reason']};"
                    f"mode={spec['expected_practice_mode']};gaps={sorted(spec['expected_gap_types'])}"
                ),
                "baseline_pass": "",
                "study_buddy_pass": ok,
                "latency_s": round(elapsed, 4),
                "notes": f"touched_only_ok={len(untouched_leaked)==0};severity_desc={severity_sorted}",
            }
        )

    summary = {
        "status": "completed",
        "N": len(EXP_E_PROFILES),
        "study_buddy": {
            "profile_match_rate": pct_with_ci(passed_count, len(EXP_E_PROFILES)),
        },
        "failure_notes": failure_notes,
    }
    return summary, rows
