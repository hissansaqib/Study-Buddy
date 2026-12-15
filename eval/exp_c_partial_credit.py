"""Experiment C: Partial-Credit Grading — N = 30 coding submissions (10 per language)."""

from __future__ import annotations

import json
import time
from typing import Any

from eval.datasets import EXP_C_CHALLENGES, EXP_C_SUBMISSIONS
from eval.env_utils import DisposableEnv
from eval.metrics import pct_with_ci


def run_experiment_c(env: DisposableEnv) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    from datetime import timedelta
    from sqlalchemy import select

    from app.db.session import transaction_scope
    from app.models.assessment import AssessmentItem, AssessmentSession
    from app.models.curriculum import ProgrammingLanguage, Subtopic, Topic
    from app.models.student import new_uuid, utc_now
    from app.schemas.challenge import ChallengeSubmitRequest
    from app.services.execution_adapter import ContainerExecutionAdapter
    from app.services.llm_provider import OllamaProvider
    from app.services.practical_challenge_service import submit_challenge_solution

    adapter = ContainerExecutionAdapter()
    status = adapter.check_status(force_refresh=True, attempt_recovery=True)
    if not status.available:
        raise RuntimeError(f"Podman sandbox unavailable for Exp C: {status.reason}")

    provider = OllamaProvider(default_model="qwen2.5-coder:3b", timeout_seconds=90.0)

    with env.SessionLocal() as db:
        langs = {
            r.slug: r
            for r in db.execute(select(ProgrammingLanguage)).scalars()
        }
        topics = {
            r.slug: r
            for r in db.execute(select(Topic)).scalars()
        }
        subs = {
            r.slug: r
            for r in db.execute(select(Subtopic)).scalars()
        }

    rows: list[dict[str, Any]] = []
    failure_notes: list[str] = []

    b_exact = 0
    sb_exact = 0
    partial_total = 0
    b_partial_diff = 0
    sb_partial_diff = 0
    b_partial_scores: list[float] = []
    sb_partial_scores: list[float] = []

    for sub in EXP_C_SUBMISSIONS:
        lang = sub["language"]
        chal = EXP_C_CHALLENGES[lang]
        now = utc_now()
        session_id = new_uuid()
        item_id = new_uuid()

        with env.SessionLocal() as db:
            topic = topics[chal["topic_slug"]]
            subtopic = subs[chal["subtopic_slug"]]
            expected_payload = {
                "starter_code": chal["starter_code"],
                "constraints": "Single integer input.",
                "visible_tests": chal["visible_tests"],
                "hidden_tests": chal["hidden_tests"],
                "subtopic_slug": subtopic.slug,
            }
            prov_payload = {
                "title": chal["title"],
                "challenge_slug": chal["slug"],
                "source_type": "canonical",
            }
            with transaction_scope(db):
                db.add(
                    AssessmentSession(
                        id=session_id,
                        student_id=env.student_id,
                        assessment_mode="practical",
                        assessment_scope="subtopic",
                        status="in_progress",
                        topic_id=topic.id,
                        subtopic_id=subtopic.id,
                        language_slug=lang,
                        difficulty_level="beginner",
                        total_items=1,
                        answered_items=0,
                        correct_items=0,
                        score_pct=None,
                        started_at=now,
                        expires_at=now + timedelta(minutes=120),
                        updated_at=now,
                    )
                )
                db.add(
                    AssessmentItem(
                        id=item_id,
                        session_id=session_id,
                        item_index=0,
                        item_type="practical",
                        source_type="canonical",
                        topic_id=topic.id,
                        subtopic_id=subtopic.id,
                        language_slug=lang,
                        prompt_text=chal["instructions"],
                        code_snippet=chal["starter_code"],
                        options_json=None,
                        expected_answer_json=json.dumps(expected_payload),
                        explanation_text="Eval practical challenge",
                        provenance_json=json.dumps(prov_payload),
                        created_at=now,
                    )
                )

            t0 = time.perf_counter()
            resp = submit_challenge_solution(
                db,
                student_id=env.student_id,
                session_id=session_id,
                req=ChallengeSubmitRequest(
                    idempotency_key=f"eval-{sub['id']}",
                    code=sub["code"],
                ),
                execution_adapter=adapter,
                llm_provider=provider,
            )
            elapsed = time.perf_counter() - t0

        att = resp.attempt
        passed_tests = att.visible_passed + att.hidden_passed
        total_tests = att.visible_total + att.hidden_total
        baseline_score = 100 if att.outcome_status == "passed" else 0
        sb_score = 100 if att.outcome_status == "passed" else int(att.partial_credit_percent)
        expected_pct = int(sub["expected_pct"])

        b_ok = baseline_score == expected_pct
        sb_ok = sb_score == expected_pct
        if b_ok:
            b_exact += 1
        if sb_ok:
            sb_exact += 1
        else:
            failure_notes.append(
                f"{sub['id']} ({sub['case_type']}): expected {expected_pct}%, "
                f"got {sb_score}% (tests={passed_tests}/{total_tests}, "
                f"logic_review={att.logic_review.partial_credit_percent if att.logic_review else None})"
            )

        if sub["is_partial"]:
            partial_total += 1
            b_partial_scores.append(float(baseline_score))
            sb_partial_scores.append(float(sb_score))
            if baseline_score > 0:
                b_partial_diff += 1
            if 0 < sb_score < 100 and sb_score == expected_pct:
                sb_partial_diff += 1

        lr_note = (
            f"logic_review={att.logic_review.partial_credit_percent}%"
            if att.logic_review is not None
            else "logic_review=none"
        )
        rows.append(
            {
                "experiment_id": "C",
                "item_id": sub["id"],
                "language": lang,
                "input": sub["case_type"],
                "baseline_output": f"{baseline_score}% ({passed_tests}/{total_tests})",
                "study_buddy_output": f"{sb_score}% ({passed_tests}/{total_tests}, {att.outcome_status})",
                "ground_truth": f"{expected_pct}%",
                "baseline_pass": b_ok,
                "study_buddy_pass": sb_ok,
                "latency_s": round(elapsed, 3),
                "notes": lr_note,
            }
        )

    summary = {
        "status": "completed",
        "N": len(EXP_C_SUBMISSIONS),
        "partial_cases_total": partial_total,
        "baseline": {
            "exact_bucket_match_rate": pct_with_ci(b_exact, len(EXP_C_SUBMISSIONS)),
            "partial_differentiation_rate": pct_with_ci(b_partial_diff, partial_total),
            "mean_partial_case_score": round(sum(b_partial_scores) / len(b_partial_scores), 2) if b_partial_scores else 0.0,
        },
        "study_buddy": {
            "exact_bucket_match_rate": pct_with_ci(sb_exact, len(EXP_C_SUBMISSIONS)),
            "partial_differentiation_rate": pct_with_ci(sb_partial_diff, partial_total),
            "mean_partial_case_score": round(sum(sb_partial_scores) / len(sb_partial_scores), 2) if sb_partial_scores else 0.0,
        },
        "failure_notes": failure_notes,
    }
    return summary, rows
