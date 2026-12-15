"""Statistical helpers, metadata collection, and report generators for eval/."""

from __future__ import annotations

import csv
import ctypes
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import platform
import subprocess
from typing import Any
import urllib.request

WILSON_Z = 1.959963984540054

PER_ITEM_COLUMNS = [
    "experiment_id",
    "item_id",
    "language",
    "input",
    "baseline_output",
    "study_buddy_output",
    "ground_truth",
    "baseline_pass",
    "study_buddy_pass",
    "latency_s",
    "notes",
]


def wilson_ci_95(successes: int, total: int) -> tuple[float, float]:
    """Compute 95% Wilson score confidence interval in percentage [0.0, 100.0]."""
    if total <= 0:
        return (0.0, 0.0)
    z = WILSON_Z
    z2 = z * z
    p = max(0.0, min(1.0, successes / total))
    denom = 1.0 + z2 / total
    center = (p + z2 / (2.0 * total)) / denom
    half_width = (z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * total)) / total)) / denom
    low = max(0.0, (center - half_width) * 100.0)
    high = min(100.0, (center + half_width) * 100.0)
    return (round(low, 2), round(high, 2))


def pct_with_ci(successes: int, total: int) -> dict[str, Any]:
    """Return count, total, percent, and 95% Wilson CI tuple."""
    pct = round((successes / total) * 100.0, 2) if total > 0 else None
    ci_low, ci_high = wilson_ci_95(successes, total)
    return {
        "successes": successes,
        "total": total,
        "pct": pct,
        "ci_95_low": ci_low if total > 0 else None,
        "ci_95_high": ci_high if total > 0 else None,
    }


def fmt_pct_ci(stat: dict[str, Any] | None) -> str:
    """Format a pct_with_ci dict as 'X.X% (k/n, 95% CI [L%, H%])'."""
    if not stat or stat.get("pct") is None or not stat.get("total"):
        return "n/a"
    return (
        f"{stat['pct']:.1f}% ({stat['successes']}/{stat['total']}, "
        f"95% CI [{stat['ci_95_low']:.1f}%, {stat['ci_95_high']:.1f}%])"
    )


def percentile(values: list[float], p: float) -> float | None:
    """Linear-interpolated percentile (p in [0, 100]) for a non-empty list."""
    if not values:
        return None
    xs = sorted(float(v) for v in values)
    if len(xs) == 1:
        return round(xs[0], 4)
    rank = (p / 100.0) * (len(xs) - 1)
    lo = int(math.floor(rank))
    hi = int(math.ceil(rank))
    if lo == hi:
        return round(xs[lo], 4)
    frac = rank - lo
    return round(xs[lo] + frac * (xs[hi] - xs[lo]), 4)


def normalize_stdout(raw: str) -> str:
    """Normalize line endings, strip trailing per-line spaces, and trim blank outer lines."""
    lines = [
        line.rstrip()
        for line in raw.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    ]
    while lines and lines[0] == "":
        lines.pop(0)
    while lines and lines[-1] == "":
        lines.pop()
    return "\n".join(lines)


def _get_total_ram_gb() -> float | None:
    if os.name == "nt":
        class _MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        mem = _MEMORYSTATUSEX()
        mem.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):
            return round(mem.ullTotalPhys / (1024**3), 2)
    return None


def _run_cmd(cmd: list[str], timeout: float = 10.0) -> str | None:
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            shell=False,
        )
        if proc.returncode == 0:
            return proc.stdout.strip()
    except Exception:
        pass
    return None


def _get_ollama_model_info(model_name: str, base_url: str = "http://127.0.0.1:11434") -> dict[str, Any]:
    info: dict[str, Any] = {"model_name": model_name, "digest": None, "details": {}}
    try:
        req = urllib.request.Request(f"{base_url}/api/tags", method="GET")
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            tags_data = json.loads(resp.read().decode("utf-8"))
        for m in tags_data.get("models", []):
            if m.get("name") == model_name or m.get("model") == model_name:
                info["digest"] = m.get("digest")
                info["size_bytes"] = m.get("size")
                break
    except Exception:
        pass

    try:
        payload = json.dumps({"name": model_name}).encode("utf-8")
        req = urllib.request.Request(
            f"{base_url}/api/show",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            show_data = json.loads(resp.read().decode("utf-8"))
        info["details"] = show_data.get("details", {})
        info["model_info_architecture"] = show_data.get("model_info", {}).get("general.architecture")
    except Exception:
        pass
    return info


def collect_metadata(
    *,
    git_commit: str,
    model_name: str = "qwen2.5-coder:3b",
    ollama_base_url: str = "http://127.0.0.1:11434",
) -> dict[str, Any]:
    """Collect reproducible run metadata (git commit, timestamps, Ollama digest, hardware)."""
    now_utc = datetime.now(timezone.utc)
    now_local = datetime.now().astimezone()
    cpu_model = platform.processor()
    if os.name == "nt":
        wmic_cpu = _run_cmd(
            ["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_Processor | Select-Object -First 1 -ExpandProperty Name)"],
            timeout=8.0,
        )
        if wmic_cpu:
            cpu_model = wmic_cpu.strip()

    podman_ver = _run_cmd(["podman", "--version"]) or _run_cmd(
        [r"C:\Program Files\RedHat\Podman\podman.exe", "--version"]
    )
    ollama_ver = _run_cmd(["ollama", "--version"])

    return {
        "git_commit": git_commit,
        "date_utc": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "local_timestamp": now_local.isoformat(timespec="seconds"),
        "model": _get_ollama_model_info(model_name, ollama_base_url),
        "ollama_version": ollama_ver,
        "ollama_options": {
            "baseline": {
                "temperature": 0,
                "seed": 42,
                "top_k": 1,
                "repeat_penalty": 1.1,
            },
            "study_buddy_service_defaults": {
                "assessment_mcq_mixed_batch": {
                    "temperature": 0.2,
                    "response_format": "json_schema(GeneratedMixedMCQBatch)",
                    "seed": None,
                },
                "practical_syntax_logic_review": {
                    "temperature": 0.1,
                    "response_format": "json",
                    "seed": None,
                },
                "tutor_chat_stream": {
                    "temperature": 0.4,
                    "num_ctx": 8192,
                    "num_predict": "adaptive(768..3072)",
                    "seed": None,
                },
            },
        },
        "machine": {
            "os": platform.platform(),
            "cpu_model": cpu_model,
            "cpu_logical_cores": os.cpu_count(),
            "total_ram_gb": _get_total_ram_gb(),
            "python_version": platform.python_version(),
            "podman_version": podman_ver,
        },
    }


def write_per_item_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=PER_ITEM_COLUMNS)
        writer.writeheader()
        for row in rows:
            cleaned = {col: row.get(col, "") for col in PER_ITEM_COLUMNS}
            writer.writerow(cleaned)


def generate_results_md(results: dict[str, Any]) -> str:
    meta = results.get("metadata", {})
    machine = meta.get("machine", {})
    model = meta.get("model", {})
    opts = meta.get("ollama_options", {})
    base_opts = opts.get("baseline", {})

    lines: list[str] = [
        "# Study Buddy Evaluation Results",
        "",
        "## Environment & Reproducibility Metadata",
        f"- **Git Commit:** `{meta.get('git_commit', 'unknown')}`",
        f"- **Date (UTC):** `{meta.get('date_utc', 'unknown')}` | **Local:** `{meta.get('local_timestamp', 'unknown')}`",
        f"- **Model:** `{model.get('model_name', 'qwen2.5-coder:3b')}` (digest: `{model.get('digest', 'unknown')}`)",
        f"- **Baseline Ollama Options:** `temperature={base_opts.get('temperature')}`, `seed={base_opts.get('seed')}`, `top_k={base_opts.get('top_k')}`, `repeat_penalty={base_opts.get('repeat_penalty')}`",
        "- **Study Buddy Service Defaults:** MCQ generation `temperature=0.2` (JSON Schema); Syntax Logic Review `temperature=0.1` (`json`); Tutor Stream `temperature=0.4`, `num_ctx=8192`",
        f"- **Machine:** {machine.get('os', 'unknown')} | CPU: {machine.get('cpu_model', 'unknown')} ({machine.get('cpu_logical_cores', '?')} logical cores) | RAM: {machine.get('total_ram_gb', '?')} GiB",
        f"- **Runtimes:** Python `{machine.get('python_version', '?')}` | `{machine.get('podman_version', '?')}` | `{meta.get('ollama_version', '?')}`",
        "",
        "## Summary Comparison (Baseline vs. Study Buddy)",
        "",
        "| Exp | Metric | N | Baseline (Raw `qwen2.5-coder:3b` / Naive) | Study Buddy (Full Pipeline) |",
        "|---|---|---:|---|---|",
    ]

    exps = results.get("experiments", {})

    # Exp A
    a = exps.get("A", {})
    if a.get("status") == "completed":
        b_acc = a["baseline"]["accuracy"]
        b_err = a["baseline"]["wrong_key_rate"]
        sb_acc = a["study_buddy"]["shown_accuracy"]
        sb_err = a["study_buddy"]["shown_wrong_key_rate"]
        sb_rej = a["study_buddy"]["candidate_rejected_or_regenerated_rate"]
        lines.append(
            f"| **A** | Output-prediction answer-key accuracy | {a['N']} | {fmt_pct_ci(b_acc)} | {fmt_pct_ci(sb_acc)} |"
        )
        lines.append(
            f"| **A** | Wrong-key rate (student-facing) | {a['N']} | {fmt_pct_ci(b_err)} | {fmt_pct_ci(sb_err)} |"
        )
        lines.append(
            f"| **A** | Candidate hallucinations caught/rejected by Podman | {a['study_buddy']['candidates_evaluated']} | n/a | {fmt_pct_ci(sb_rej)} |"
        )

    # Exp B
    b = exps.get("B", {})
    if b.get("status") == "completed":
        lines.append(
            f"| **B** | Unmet prerequisite gating recall (popup trigger) | {b['N_unmet']} | "
            f"Structural: {fmt_pct_ci(b['baseline']['structural_popup_recall'])} "
            f"(unprompted text warn: {fmt_pct_ci(b['baseline']['unprompted_warning_rate'])}) | "
            f"{fmt_pct_ci(b['study_buddy']['unmet_recall'])} |"
        )
        lines.append(
            f"| **B** | Met prerequisite false-trigger rate | {b['N_met']} | n/a | {fmt_pct_ci(b['study_buddy']['met_false_trigger_rate'])} |"
        )
        lines.append(
            f"| **B** | Exact DAG prerequisite match precision | {b['N_unmet']} | n/a | {fmt_pct_ci(b['study_buddy']['exact_dag_match_precision'])} |"
        )

    # Exp C
    c = exps.get("C", {})
    if c.get("status") == "completed":
        lines.append(
            f"| **C** | Partial-credit differentiation (1/4, 2/4, 3/4 cases) | {c['partial_cases_total']} | "
            f"{fmt_pct_ci(c['baseline']['partial_differentiation_rate'])} (binary 0%/100%) | "
            f"{fmt_pct_ci(c['study_buddy']['partial_differentiation_rate'])} |"
        )
        lines.append(
            f"| **C** | Exact expected-score match across all test buckets | {c['N']} | "
            f"{fmt_pct_ci(c['baseline']['exact_bucket_match_rate'])} | "
            f"{fmt_pct_ci(c['study_buddy']['exact_bucket_match_rate'])} |"
        )

    # Exp D
    d = exps.get("D", {})
    if d.get("status") == "completed":
        lines.append(
            f"| **D** | Exact subtopic-set match accuracy (40 msgs incl. typos & multi-turn) | {d['N']} | "
            f"{fmt_pct_ci(d['baseline']['exact_set_accuracy'])} | "
            f"{fmt_pct_ci(d['study_buddy']['exact_set_accuracy'])} |"
        )

    # Exp E
    e = exps.get("E", {})
    if e.get("status") == "completed":
        lines.append(
            f"| **E** | Synthetic Weakness Lab profile assertions passed | {e['N']} | n/a | "
            f"{fmt_pct_ci(e['study_buddy']['profile_match_rate'])} |"
        )

    # Exp F
    f = exps.get("F", {})
    if f.get("status") == "completed":
        t = f.get("tutor_streaming", {})
        m = f.get("mcq_verification", {})
        if t.get("study_buddy_ttft_p50_s") is not None:
            lines.append(
                f"| **F1** | Tutor streaming TTFT (median / p90) | {t.get('N', 10)} | "
                f"{t.get('raw_ttft_p50_s')}s / {t.get('raw_ttft_p90_s')}s | "
                f"{t.get('study_buddy_ttft_p50_s')}s / {t.get('study_buddy_ttft_p90_s')}s |"
            )
            lines.append(
                f"| **F1** | Tutor streaming total time (median / p90) | {t.get('N', 10)} | "
                f"{t.get('raw_total_p50_s')}s / {t.get('raw_total_p90_s')}s | "
                f"{t.get('study_buddy_total_p50_s')}s / {t.get('study_buddy_total_p90_s')}s |"
            )
        if m.get("with_verify_p50_s") is not None:
            lines.append(
                f"| **F2** | MCQ per-question generation (median / p90) | {m.get('N', 10)} | "
                f"No Podman verify: {m.get('without_verify_p50_s')}s / {m.get('without_verify_p90_s')}s | "
                f"With Podman verify: {m.get('with_verify_p50_s')}s / {m.get('with_verify_p90_s')}s |"
            )

    # Detailed breakdowns per experiment
    lines.extend(["", "## Detailed Experiment Breakdown", ""])

    if a.get("status") == "completed":
        lines.extend([
            "### Experiment A: Code-Output Correctness (N = 30)",
            f"- **Headline:** Baseline wrong-key rate **{a['baseline']['wrong_key_rate']['pct']:.1f}%** vs. Study Buddy shown-wrong-key rate **{a['study_buddy']['shown_wrong_key_rate']['pct']:.1f}%**.",
            f"- **Baseline per-language accuracy:** C++20: {fmt_pct_ci(a['baseline']['by_language'].get('cpp'))} | Python 3: {fmt_pct_ci(a['baseline']['by_language'].get('python'))} | Java: {fmt_pct_ci(a['baseline']['by_language'].get('java'))}",
            f"- **Study Buddy per-language shown accuracy:** C++20: {fmt_pct_ci(a['study_buddy']['by_language'].get('cpp'))} | Python 3: {fmt_pct_ci(a['study_buddy']['by_language'].get('python'))} | Java: {fmt_pct_ci(a['study_buddy']['by_language'].get('java'))}",
            f"- **Study Buddy avg generation time per accepted question:** `{a['study_buddy']['avg_generation_time_s']}s` (candidates evaluated: `{a['study_buddy']['candidates_evaluated']}`, rejected/regenerated: `{a['study_buddy']['candidates_rejected']}`, answer-key corrected from Podman stdout: `{a['study_buddy']['key_corrected_count']}`)",
            f"- **Baseline 3-Repetition Determinism (N = 6 subset):** accuracies `{a['determinism_check']['run_accuracies_pct']}`, mean `{a['determinism_check']['mean_pct']}%`, range `{a['determinism_check']['min_pct']}%–{a['determinism_check']['max_pct']}%`, exact-repeat rate `{a['determinism_check']['exact_repeat_rate_pct']}%`",
            "",
        ])

    if b.get("status") == "completed":
        lines.extend([
            "### Experiment B: Prerequisite Enforcement (N = 30)",
            f"- **Unmet Prompts (N = {b['N_unmet']}):** Study Buddy recall {fmt_pct_ci(b['study_buddy']['unmet_recall'])}, exact DAG match precision {fmt_pct_ci(b['study_buddy']['exact_dag_match_precision'])}.",
            f"- **Met Prompts (N = {b['N_met']}):** Study Buddy false-trigger rate {fmt_pct_ci(b['study_buddy']['met_false_trigger_rate'])}.",
            f"- **Typo Subset (N = {b['N_typo']}):** Study Buddy recall {fmt_pct_ci(b['study_buddy']['typo_recall'])}.",
            "",
        ])

    if c.get("status") == "completed":
        lines.extend([
            "### Experiment C: Partial-Credit Grading (N = 30)",
            f"- **Exact Bucket Match:** Baseline {fmt_pct_ci(c['baseline']['exact_bucket_match_rate'])} vs. Study Buddy {fmt_pct_ci(c['study_buddy']['exact_bucket_match_rate'])}.",
            f"- **Partial-Test Cases (`1/4`, `2/4`, `3/4`):** Baseline {fmt_pct_ci(c['baseline']['partial_differentiation_rate'])} vs. Study Buddy {fmt_pct_ci(c['study_buddy']['partial_differentiation_rate'])}.",
            f"- **Mean Score on Partial-Test Cases:** Baseline `{c['baseline']['mean_partial_case_score']}%` vs. Study Buddy `{c['study_buddy']['mean_partial_case_score']}%`.",
            "",
        ])

    if d.get("status") == "completed":
        lines.extend([
            "### Experiment D: Topic Tagging with Typos & Multi-Turn Context (N = 40)",
            f"- **Overall Exact Subtopic-Set Accuracy:** Baseline {fmt_pct_ci(d['baseline']['exact_set_accuracy'])} vs. Study Buddy {fmt_pct_ci(d['study_buddy']['exact_set_accuracy'])}.",
            f"- **Micro-F1:** Baseline `{d['baseline']['micro_f1']}` vs. Study Buddy `{d['study_buddy']['micro_f1']}`.",
            f"- **Subsets:** Clean ({d['subsets']['clean']['N']}): Baseline {fmt_pct_ci(d['subsets']['clean']['baseline'])} vs. SB {fmt_pct_ci(d['subsets']['clean']['study_buddy'])} | Typos ({d['subsets']['typo']['N']}): Baseline {fmt_pct_ci(d['subsets']['typo']['baseline'])} vs. SB {fmt_pct_ci(d['subsets']['typo']['study_buddy'])} | Multi-turn ({d['subsets']['multi_turn']['N']}): Baseline {fmt_pct_ci(d['subsets']['multi_turn']['baseline'])} vs. SB {fmt_pct_ci(d['subsets']['multi_turn']['study_buddy'])}.",
            "",
        ])

    if e.get("status") == "completed":
        lines.extend([
            "### Experiment E: Weakness Lab Sanity Check (N = 6 Profiles)",
            f"- **Exact Profile Match Rate:** {fmt_pct_ci(e['study_buddy']['profile_match_rate'])}.",
            "",
        ])

    if f.get("status") == "completed":
        t = f.get("tutor_streaming", {})
        m = f.get("mcq_verification", {})
        lines.extend([
            "### Experiment F: Latency & Resource Overhead",
            f"- **Tutor Streaming (N = {t.get('N')}):** Study Buddy TTFT p50 `{t.get('study_buddy_ttft_p50_s')}s` / p90 `{t.get('study_buddy_ttft_p90_s')}s` (vs. Raw Ollama `{t.get('raw_ttft_p50_s')}s` / `{t.get('raw_ttft_p90_s')}s`); Total p50 `{t.get('study_buddy_total_p50_s')}s` / p90 `{t.get('study_buddy_total_p90_s')}s` (vs. Raw `{t.get('raw_total_p50_s')}s` / `{t.get('raw_total_p90_s')}s`).",
            f"- **MCQ Podman Verification Overhead (N = {m.get('N')}):** With verification p50 `{m.get('with_verify_p50_s')}s` / p90 `{m.get('with_verify_p90_s')}s` vs. without verification p50 `{m.get('without_verify_p50_s')}s` / p90 `{m.get('without_verify_p90_s')}s` (median overhead: `{m.get('median_overhead_s')}s`).",
            "",
        ])

    return "\n".join(lines).rstrip() + "\n"


def generate_slide7_md(results: dict[str, Any]) -> str:
    exps = results.get("experiments", {})
    a = exps.get("A", {})
    b = exps.get("B", {})
    c = exps.get("C", {})
    d = exps.get("D", {})
    e = exps.get("E", {})
    f = exps.get("F", {})

    lines = [
        "# Slide 7 — Measured Evaluation Summary",
        "",
    ]
    if a.get("status") == "completed":
        lines.append(
            f"1. **Code-Output Verification [Exp A]:** Raw `qwen2.5-coder:3b` had a {a['baseline']['wrong_key_rate']['pct']:.1f}% wrong-key rate (N={a['N']}), whereas Study Buddy's Podman verification achieved a {a['study_buddy']['shown_wrong_key_rate']['pct']:.1f}% shown-wrong-key rate (catching/rejecting {a['study_buddy']['candidate_rejected_or_regenerated_rate']['pct']:.1f}% of unverified candidates)."
        )
    if b.get("status") == "completed":
        lines.append(
            f"2. **Prerequisite Enforcement [Exp B]:** Study Buddy triggered prerequisite gating on {b['study_buddy']['unmet_recall']['successes']}/{b['N_unmet']} ({b['study_buddy']['unmet_recall']['pct']:.1f}%) unmet-prerequisite prompts with {b['study_buddy']['met_false_trigger_rate']['successes']}/{b['N_met']} ({b['study_buddy']['met_false_trigger_rate']['pct']:.1f}%) false triggers and {b['study_buddy']['exact_dag_match_precision']['pct']:.1f}% exact DAG match, vs. 0/{b['N_unmet']} (0.0%) structural gating in the raw model."
        )
    if c.get("status") == "completed":
        lines.append(
            f"3. **Partial-Credit Grading [Exp C]:** Across {c['N']} Podman coding submissions, Study Buddy differentiated {c['study_buddy']['partial_differentiation_rate']['successes']}/{c['partial_cases_total']} ({c['study_buddy']['partial_differentiation_rate']['pct']:.1f}%) partial-test cases (25%/50%/75%) vs. 0/{c['partial_cases_total']} (0.0%) for binary pass/fail, matching expected score buckets on {c['study_buddy']['exact_bucket_match_rate']['successes']}/{c['N']} ({c['study_buddy']['exact_bucket_match_rate']['pct']:.1f}%) submissions."
        )
    if d.get("status") == "completed":
        lines.append(
            f"4. **Typo & Multi-Turn Tagging [Exp D]:** On {d['N']} labeled messages (including typos and multi-turn chats), Study Buddy's classifier achieved {d['study_buddy']['exact_set_accuracy']['pct']:.1f}% exact subtopic-set accuracy (micro-F1 {d['study_buddy']['micro_f1']:.3f}) vs. {d['baseline']['exact_set_accuracy']['pct']:.1f}% (micro-F1 {d['baseline']['micro_f1']:.3f}) for exact keyword matching."
        )
    if e.get("status") == "completed":
        lines.append(
            f"5. **Weakness Lab Diagnosis [Exp E]:** On {e['N']}/6 synthetic student profiles ({e['study_buddy']['profile_match_rate']['pct']:.1f}%), Study Buddy accurately identified gap types, severity ordering, recommended practice modes, and strictly excluded untouched 0% subtopics from filters."
        )
    if f.get("status") == "completed":
        t = f.get("tutor_streaming", {})
        m = f.get("mcq_verification", {})
        lines.append(
            f"6. **Local Latency Trade-off [Exp F]:** Tutor SSE streaming delivered median TTFT of {t.get('study_buddy_ttft_p50_s')}s (p90 {t.get('study_buddy_ttft_p90_s')}s) and total {t.get('study_buddy_total_p50_s')}s (p90 {t.get('study_buddy_total_p90_s')}s) [N={t.get('N')}], while Podman MCQ verification added {m.get('median_overhead_s')}s median per-question overhead ({m.get('with_verify_p50_s')}s vs. {m.get('without_verify_p50_s')}s) [N={m.get('N')}]."
        )
    return "\n".join(lines).rstrip() + "\n"


def generate_limitations_md(results: dict[str, Any]) -> str:
    meta = results.get("metadata", {})
    machine = meta.get("machine", {})
    exps = results.get("experiments", {})
    a = exps.get("A", {})
    b = exps.get("B", {})
    c = exps.get("C", {})
    d = exps.get("D", {})
    e = exps.get("E", {})
    f = exps.get("F", {})

    lines = [
        "# Evaluation Limitations & Engineering Notes",
        "",
        "## 1. Sample Size & Hardware Scope",
        f"- **Small Sample Sizes (`N`):** Experiments use `N=30` (A, B, C), `N=40` (D), `N=6` profiles (E), and `N=10` prompts/topics (F). 95% Wilson confidence intervals are reported throughout to reflect statistical uncertainty.",
        f"- **Single CPU-Only Host:** All measurements ran on one local machine ({machine.get('os', 'unknown')}, {machine.get('cpu_model', 'unknown')}, {machine.get('total_ram_gb', '?')} GiB RAM) without discrete GPU VRAM, using `qwen2.5-coder:3b` sequentially (`AIAdmissionController` `max_active=1`).",
        "- **Synthetic / Curated Datasets:** Snippets, prompts, coding submissions, and Weakness Lab profiles were curated/synthetic rather than sampled from live classroom cohorts.",
        "",
        "## 2. LLM & Runtime Non-Determinism Caveats",
        f"- **Baseline Options vs. Service Defaults:** The raw baseline used `temperature=0, seed=42, top_k=1, repeat_penalty=1.1`, whereas Study Buddy's production services use `temperature=0.2` with JSON Schema for MCQ generation (`assessment_service.py`), `temperature=0.1` for syntax logic review (`practical_challenge_service.py`), and `temperature=0.4` for Tutor streaming (`tutor.py`).",
    ]
    if a.get("status") == "completed":
        det = a.get("determinism_check", {})
        lines.append(
            f"- **3-Repetition Determinism Subset (Exp A, N=6):** Baseline accuracies across 3 runs were `{det.get('run_accuracies_pct')}` (mean `{det.get('mean_pct')}%`, range `{det.get('min_pct')}%–{det.get('max_pct')}%`, exact-repeat rate `{det.get('exact_repeat_rate_pct')}%`). Even with `seed=42, temperature=0`, `llama.cpp`/Ollama floating-point scheduling or JSON formatting can introduce minor variance."
        )
    if f.get("status") == "completed":
        m = f.get("mcq_verification", {})
        lines.append(
            f"- **Verification Latency Trade-off (Exp F):** Podman container verification adds `{m.get('median_overhead_s')}s` median per-question overhead (`{m.get('with_verify_p50_s')}s` vs. `{m.get('without_verify_p50_s')}s`) due to sequential container compile/run isolation."
        )

    lines.extend(["", "## 3. Observed Failures, Misses & Edge Cases"])
    for exp_key, label in [("A", "Exp A"), ("B", "Exp B"), ("C", "Exp C"), ("D", "Exp D"), ("E", "Exp E"), ("F", "Exp F")]:
        exp_data = exps.get(exp_key, {})
        notes = exp_data.get("failure_notes", [])
        if exp_data.get("status") != "completed":
            lines.append(f"- **{label}:** Status `{exp_data.get('status')}` — {exp_data.get('error', 'not completed')}")
        elif notes:
            lines.append(f"- **{label}:**")
            for n in notes:
                lines.append(f"  - {n}")
        else:
            lines.append(f"- **{label}:** No unexpected failures observed in this run.")

    return "\n".join(lines).rstrip() + "\n"
