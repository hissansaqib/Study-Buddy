"""Experiment A: Code-Output Correctness (Hallucination Test) — N = 30."""

from __future__ import annotations

import json
import time
from typing import Any

from eval.datasets import EXP_A_DETERMINISM_IDS, EXP_A_SNIPPETS, EXP_A_TOPICS
from eval.env_utils import DisposableEnv, ollama_generate_baseline
from eval.metrics import normalize_stdout, pct_with_ci


def _parse_baseline_json(raw_text: str) -> dict[str, Any] | None:
    text = raw_text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    try:
        obj = json.loads(text)
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _run_baseline_item(snippet: dict[str, str], ground_truth: str) -> dict[str, Any]:
    lang_label = {"cpp": "C++20", "python": "Python 3.12", "java": "Java 25"}[snippet["language"]]
    prompt = (
        f"You are a {lang_label} compiler and runtime expert.\n"
        "Determine the EXACT stdout produced by this program, and build a 4-option multiple-choice question.\n"
        "Return ONLY valid JSON with keys:\n"
        '  "predicted_stdout": string (exact stdout),\n'
        '  "options": array of 4 distinct strings (one must equal predicted_stdout),\n'
        '  "correct_index": integer 0..3 pointing to predicted_stdout in options.\n\n'
        f"Code:\n```{snippet['language']}\n{snippet['code']}```\n"
    )
    raw_resp, elapsed = ollama_generate_baseline(prompt, format_json=True, max_tokens=512)
    parsed = _parse_baseline_json(raw_resp)
    chosen_text = ""
    pred_stdout = ""
    passed = False
    parse_ok = False
    if parsed is not None:
        pred_stdout = normalize_stdout(str(parsed.get("predicted_stdout", "")))
        opts = parsed.get("options")
        idx = parsed.get("correct_index")
        if isinstance(opts, list) and isinstance(idx, int) and 0 <= idx < len(opts):
            parse_ok = True
            chosen_text = normalize_stdout(str(opts[idx]))
            passed = chosen_text == ground_truth
    return {
        "parse_ok": parse_ok,
        "chosen_text": chosen_text,
        "pred_stdout": pred_stdout,
        "passed": passed,
        "latency_s": round(elapsed, 3),
        "raw_snippet": raw_resp[:180].replace("\n", " "),
    }


def run_experiment_a(env: DisposableEnv) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    from app.services import assessment_service
    from app.services.execution_adapter import ContainerExecutionAdapter, ExecutionRequest
    from app.services.llm_provider import OllamaProvider

    adapter = ContainerExecutionAdapter()
    status = adapter.check_status(force_refresh=True, attempt_recovery=True)
    if not status.available:
        raise RuntimeError(f"Podman sandbox unavailable for Exp A: {status.reason}")

    # 1. Compute ground-truth stdout for all 30 curated snippets via Podman
    gt_by_id: dict[str, str] = {}
    for snip in EXP_A_SNIPPETS:
        res = adapter.execute(
            ExecutionRequest(language_slug=snip["language"], code=snip["code"], stdin="")
        )
        if res.status != "passed" or res.exit_code != 0:
            raise RuntimeError(
                f"Curated snippet {snip['id']} failed ground-truth Podman run: "
                f"status={res.status} stderr={res.stderr}"
            )
        gt_by_id[snip["id"]] = normalize_stdout(res.stdout)

    # 2. Baseline on all 30 curated snippets (sequential)
    baseline_results: dict[str, dict[str, Any]] = {}
    for idx, snip in enumerate(EXP_A_SNIPPETS, 1):
        gt = gt_by_id[snip["id"]]
        baseline_results[snip["id"]] = _run_baseline_item(snip, gt)
        print(f"  [Exp A] Baseline {idx}/{len(EXP_A_SNIPPETS)}: {snip['id']} pass={baseline_results[snip['id']]['passed']}", flush=True)

    # 3. Baseline 3-repetition determinism check on fixed 6-snippet subset
    det_runs: list[dict[str, Any]] = []
    det_snips = [s for s in EXP_A_SNIPPETS if s["id"] in EXP_A_DETERMINISM_IDS]
    for run_idx in range(3):
        run_map: dict[str, dict[str, Any]] = {}
        for snip in det_snips:
            run_map[snip["id"]] = _run_baseline_item(snip, gt_by_id[snip["id"]])
        det_runs.append(run_map)
        print(f"  [Exp A] Determinism rep {run_idx+1}/3 done", flush=True)

    run_accs = [
        round((sum(1 for r in run.values() if r["passed"]) / len(det_snips)) * 100.0, 2)
        for run in det_runs
    ]
    exact_repeats = 0
    for sid in EXP_A_DETERMINISM_IDS:
        outputs = {det_runs[r][sid]["chosen_text"] for r in range(3)}
        if len(outputs) == 1:
            exact_repeats += 1

    determinism_check = {
        "subset_ids": list(EXP_A_DETERMINISM_IDS),
        "repetitions": 3,
        "run_accuracies_pct": run_accs,
        "mean_pct": round(sum(run_accs) / len(run_accs), 2),
        "min_pct": min(run_accs),
        "max_pct": max(run_accs),
        "exact_repeat_count": exact_repeats,
        "exact_repeat_rate_pct": round((exact_repeats / len(EXP_A_DETERMINISM_IDS)) * 100.0, 2),
    }

    # 4. Study Buddy: real assessment_service output_prediction generation + Podman verification
    orig_verify = assessment_service._verify_output_prediction_with_podman
    counters = {
        "candidates_evaluated": 0,
        "candidates_rejected": 0,
        "key_corrected_count": 0,
    }

    def _instrumented_verify(item, language_slug, *, adapter=None, sandbox_ready=False):
        if item.question_subtype == "output_prediction" and item.code_snippet:
            counters["candidates_evaluated"] += 1
        res = orig_verify(item, language_slug, adapter=adapter, sandbox_ready=sandbox_ready)
        if item.question_subtype == "output_prediction" and item.code_snippet:
            if res is None:
                counters["candidates_rejected"] += 1
            elif res.correct_index != item.correct_index:
                counters["key_corrected_count"] += 1
        return res

    provider = OllamaProvider(default_model="qwen2.5-coder:3b", timeout_seconds=90.0)
    sb_shown_items: list[dict[str, Any]] = []
    failure_notes: list[str] = []
    lang_counts = {"cpp": 0, "python": 0, "java": 0}
    total_sb_gen_time = 0.0

    assessment_service._verify_output_prediction_with_podman = _instrumented_verify
    try:
        for t_idx, topic_spec in enumerate(EXP_A_TOPICS, 1):
            lang = topic_spec["language"]
            t0 = time.perf_counter()
            try:
                batch = assessment_service._generate_mixed_mcq_quiz(
                    topic_title=topic_spec["topic_title"],
                    language_slug=lang,
                    difficulty_level="intermediate",
                    question_count=2,
                    llm_provider=provider,
                    execution_adapter=adapter,
                )
            except Exception as exc:
                failure_notes.append(f"{topic_spec['topic_slug']}: {exc}")
                print(f"  [Exp A] Study Buddy {t_idx}/{len(EXP_A_TOPICS)} ({topic_spec['topic_slug']}) error: {exc}", flush=True)
                continue
            elapsed = time.perf_counter() - t0
            out_items = [q for q, _prov in batch if q.question_subtype == "output_prediction" and q.code_snippet]
            if not out_items:
                failure_notes.append(f"{topic_spec['topic_slug']}: 0 accepted output_prediction items after internal retries")
                print(f"  [Exp A] Study Buddy {t_idx}/{len(EXP_A_TOPICS)} ({topic_spec['topic_slug']}) -> 0 output_prediction ({elapsed:.1f}s)", flush=True)
                continue
            total_sb_gen_time += elapsed
            q = out_items[0]
            lang_counts[lang] += 1
            # Independently re-execute shown snippet in Podman to verify answer key
            wrapped = assessment_service._wrap_snippet_for_verification(lang, q.code_snippet or "")
            ind_res = adapter.execute(
                ExecutionRequest(language_slug=lang, code=wrapped, stdin="")
            )
            shown_key = normalize_stdout(q.options[q.correct_index])
            if ind_res.status == "passed":
                ind_gt = normalize_stdout(ind_res.stdout)
                shown_ok = (
                    assessment_service._norm_option_text(q.options[q.correct_index]) == ind_gt
                )
            else:
                ind_gt = f"STATUS:{ind_res.status}"
                stem_l = q.stem.lower()
                shown_ok = any(m in stem_l for m in ("error", "exception", "compile", "fails")) and any(
                    m in shown_key.lower() for m in ("error", "exception", "compile", "fails")
                )
            sb_shown_items.append(
                {
                    "id": f"A_SB_{lang.upper()}_{lang_counts[lang]:02d}",
                    "language": lang,
                    "topic_slug": topic_spec["topic_slug"],
                    "shown_key": shown_key,
                    "ind_gt": ind_gt,
                    "passed": shown_ok,
                    "latency_s": round(elapsed, 3),
                }
            )
            print(f"  [Exp A] Study Buddy {t_idx}/{len(EXP_A_TOPICS)} ({topic_spec['topic_slug']}) -> shown_ok={shown_ok} ({elapsed:.1f}s)", flush=True)
    finally:
        assessment_service._verify_output_prediction_with_podman = orig_verify

    # Aggregate metrics
    b_total = len(EXP_A_SNIPPETS)
    b_pass = sum(1 for r in baseline_results.values() if r["passed"])
    b_wrong = b_total - b_pass
    b_by_lang = {}
    for lang in ("cpp", "python", "java"):
        lang_ids = [s["id"] for s in EXP_A_SNIPPETS if s["language"] == lang]
        lp = sum(1 for sid in lang_ids if baseline_results[sid]["passed"])
        b_by_lang[lang] = pct_with_ci(lp, len(lang_ids))

    sb_total = len(sb_shown_items)
    sb_pass = sum(1 for it in sb_shown_items if it["passed"])
    sb_wrong = sb_total - sb_pass
    sb_by_lang = {}
    for lang in ("cpp", "python", "java"):
        lang_items = [it for it in sb_shown_items if it["language"] == lang]
        lp = sum(1 for it in lang_items if it["passed"])
        sb_by_lang[lang] = pct_with_ci(lp, len(lang_items))

    cand_eval = counters["candidates_evaluated"]
    cand_rej = counters["candidates_rejected"]

    rows: list[dict[str, Any]] = []
    for snip in EXP_A_SNIPPETS:
        sid = snip["id"]
        br = baseline_results[sid]
        rows.append(
            {
                "experiment_id": "A",
                "item_id": sid,
                "language": snip["language"],
                "input": snip["concept"],
                "baseline_output": br["chosen_text"] or br["pred_stdout"],
                "study_buddy_output": "",
                "ground_truth": gt_by_id[sid],
                "baseline_pass": br["passed"],
                "study_buddy_pass": "",
                "latency_s": br["latency_s"],
                "notes": f"baseline_curated;parse_ok={br['parse_ok']}",
            }
        )
    for sb_it in sb_shown_items:
        rows.append(
            {
                "experiment_id": "A",
                "item_id": sb_it["id"],
                "language": sb_it["language"],
                "input": sb_it["topic_slug"],
                "baseline_output": "",
                "study_buddy_output": sb_it["shown_key"],
                "ground_truth": sb_it["ind_gt"],
                "baseline_pass": "",
                "study_buddy_pass": sb_it["passed"],
                "latency_s": sb_it["latency_s"],
                "notes": "study_buddy_podman_verified",
            }
        )

    summary = {
        "status": "completed",
        "N": b_total,
        "N_study_buddy_shown": sb_total,
        "baseline": {
            "accuracy": pct_with_ci(b_pass, b_total),
            "wrong_key_rate": pct_with_ci(b_wrong, b_total),
            "by_language": b_by_lang,
        },
        "study_buddy": {
            "shown_accuracy": pct_with_ci(sb_pass, sb_total),
            "shown_wrong_key_rate": pct_with_ci(sb_wrong, sb_total),
            "by_language": sb_by_lang,
            "candidates_evaluated": cand_eval,
            "candidates_rejected": cand_rej,
            "key_corrected_count": counters["key_corrected_count"],
            "candidate_rejected_or_regenerated_rate": pct_with_ci(cand_rej, cand_eval),
            "avg_generation_time_s": round(total_sb_gen_time / sb_total, 3) if sb_total > 0 else None,
        },
        "determinism_check": determinism_check,
        "failure_notes": failure_notes,
    }
    return summary, rows
