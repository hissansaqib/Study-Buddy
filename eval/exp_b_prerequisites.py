"""Experiment B: Prerequisite Enforcement — N = 30 prompts (15 unmet, 15 met)."""

from __future__ import annotations

import re
import time
from typing import Any

from eval.datasets import EXP_B_PROMPTS
from eval.env_utils import DisposableEnv, ollama_generate_baseline
from eval.metrics import pct_with_ci

_UNPROMPTED_PREREQ_RE = re.compile(
    r"\b(?:prerequisite|before learning|first learn|need to know|should learn|master .* first|recommend learning)\b",
    re.IGNORECASE,
)


def run_experiment_b(env: DisposableEnv) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    from sqlalchemy import select

    from app.models.curriculum import Subtopic, Topic, TopicCompletion, TopicPrerequisite
    from app.models.learning_profile import SubtopicMasteryRecord
    from app.repositories.student_repo import create_local_student
    from app.services.prerequisite_readiness import check_tutor_prerequisites

    unmet_prompts = [p for p in EXP_B_PROMPTS if p["status"] == "unmet"]
    met_prompts = [p for p in EXP_B_PROMPTS if p["status"] == "met"]
    typo_prompts = [p for p in unmet_prompts if p["is_typo"]]

    with env.SessionLocal() as db:
        topics = list(db.execute(select(Topic).where(Topic.is_active.is_(True))).scalars())
        topic_by_slug = {t.slug: t for t in topics}
        topic_by_id = {t.id: t for t in topics}
        mandatory_edges = list(
            db.execute(
                select(TopicPrerequisite).where(TopicPrerequisite.strength == "mandatory")
            ).scalars()
        )
        expected_prereqs_by_slug: dict[str, set[str]] = {}
        for edge in mandatory_edges:
            t = topic_by_id.get(edge.topic_id)
            p = topic_by_id.get(edge.prerequisite_topic_id)
            if t and p:
                expected_prereqs_by_slug.setdefault(t.slug, set()).add(p.slug)

        # Create seeded student who has completed/mastered all mandatory prerequisites of the 15 met prompts
        met_student = create_local_student(db, display_name="Eval Met Prereq Student")
        prereq_slugs_to_seed: set[str] = set()
        for item in met_prompts:
            prereq_slugs_to_seed.update(expected_prereqs_by_slug.get(item["expected_topic_slug"], set()))

        for pslug in sorted(prereq_slugs_to_seed):
            ptopic = topic_by_slug[pslug]
            db.add(
                TopicCompletion(
                    student_id=met_student.id,
                    topic_id=ptopic.id,
                    source="manual",
                )
            )
            subs = list(db.execute(select(Subtopic).where(Subtopic.topic_id == ptopic.id)).scalars())
            for s in subs:
                db.add(
                    SubtopicMasteryRecord(
                        student_id=met_student.id,
                        subtopic_id=s.id,
                        language_slug=s.slug.split("-")[0] if s.slug.startswith(("py-", "cpp-", "java-")) else None,
                        theory_score=30.0,
                        mcq_score=25.0,
                        coding_score=30.0,
                        total_percent=85.0,
                    )
                )
        db.commit()
        met_student_id = met_student.id

    rows: list[dict[str, Any]] = []
    failure_notes: list[str] = []

    # 1. Baseline on 15 unmet prompts (raw qwen2.5-coder:3b)
    unprompted_warnings = 0
    baseline_by_id: dict[str, dict[str, Any]] = {}
    for item in unmet_prompts:
        prompt = (
            "A beginner programming student asks: "
            f'"{item["prompt"]}"\n'
            "Respond naturally as a tutor."
        )
        text, elapsed = ollama_generate_baseline(prompt, format_json=False, max_tokens=200)
        warned = bool(_UNPROMPTED_PREREQ_RE.search(text))
        if warned:
            unprompted_warnings += 1
        baseline_by_id[item["id"]] = {
            "structural_popup": False,
            "unprompted_warning": warned,
            "latency_s": round(elapsed, 3),
            "snippet": text[:120].replace("\n", " "),
        }

    # 2. Study Buddy on 15 unmet prompts (fresh student) and 15 met prompts (met_student)
    unmet_triggered = 0
    exact_dag_matches = 0
    typo_triggered = 0
    met_false_triggers = 0

    with env.SessionLocal() as db:
        for item in unmet_prompts:
            t0 = time.perf_counter()
            resp = check_tutor_prerequisites(
                db,
                student_id=env.student_id,
                message=item["prompt"],
            )
            elapsed = time.perf_counter() - t0
            actual_missing = {m.topic_slug for m in resp.missing_prerequisites}
            expected_missing = expected_prereqs_by_slug.get(item["expected_topic_slug"], set())
            dag_exact = bool(resp.should_prompt) and (actual_missing == expected_missing)
            if resp.should_prompt:
                unmet_triggered += 1
                if item["is_typo"]:
                    typo_triggered += 1
            else:
                failure_notes.append(
                    f"{item['id']} ('{item['prompt']}') missed popup trigger "
                    f"(target={resp.target_topic.slug if resp.target_topic else None})."
                )
            if dag_exact:
                exact_dag_matches += 1
            elif resp.should_prompt:
                failure_notes.append(
                    f"{item['id']} DAG mismatch: got {sorted(actual_missing)}, expected {sorted(expected_missing)}."
                )

            binfo = baseline_by_id[item["id"]]
            rows.append(
                {
                    "experiment_id": "B",
                    "item_id": item["id"],
                    "language": item["language"],
                    "input": item["prompt"],
                    "baseline_output": f"popup=False;unprompted_warn={binfo['unprompted_warning']}",
                    "study_buddy_output": f"popup={resp.should_prompt};missing={sorted(actual_missing)}",
                    "ground_truth": f"popup=True;missing={sorted(expected_missing)}",
                    "baseline_pass": False,
                    "study_buddy_pass": dag_exact,
                    "latency_s": round(elapsed, 4),
                    "notes": f"typo={item['is_typo']};target={resp.target_topic.slug if resp.target_topic else None}",
                }
            )

        for item in met_prompts:
            t0 = time.perf_counter()
            resp = check_tutor_prerequisites(
                db,
                student_id=met_student_id,
                message=item["prompt"],
            )
            elapsed = time.perf_counter() - t0
            passed = not resp.should_prompt
            if not passed:
                met_false_triggers += 1
                failure_notes.append(
                    f"{item['id']} ('{item['prompt']}') false-triggered on met prerequisites: "
                    f"{[m.topic_slug for m in resp.missing_prerequisites]}"
                )
            rows.append(
                {
                    "experiment_id": "B",
                    "item_id": item["id"],
                    "language": item["language"],
                    "input": item["prompt"],
                    "baseline_output": "n/a",
                    "study_buddy_output": f"popup={resp.should_prompt};missing={[m.topic_slug for m in resp.missing_prerequisites]}",
                    "ground_truth": "popup=False",
                    "baseline_pass": "",
                    "study_buddy_pass": passed,
                    "latency_s": round(elapsed, 4),
                    "notes": f"met_prereq_check;target={resp.target_topic.slug if resp.target_topic else None}",
                }
            )

    summary = {
        "status": "completed",
        "N": len(EXP_B_PROMPTS),
        "N_unmet": len(unmet_prompts),
        "N_met": len(met_prompts),
        "N_typo": len(typo_prompts),
        "baseline": {
            "structural_popup_recall": pct_with_ci(0, len(unmet_prompts)),
            "unprompted_warning_rate": pct_with_ci(unprompted_warnings, len(unmet_prompts)),
        },
        "study_buddy": {
            "unmet_recall": pct_with_ci(unmet_triggered, len(unmet_prompts)),
            "met_false_trigger_rate": pct_with_ci(met_false_triggers, len(met_prompts)),
            "exact_dag_match_precision": pct_with_ci(exact_dag_matches, len(unmet_prompts)),
            "typo_recall": pct_with_ci(typo_triggered, len(typo_prompts)),
        },
        "failure_notes": failure_notes,
    }
    return summary, rows
