"""Single CLI entry point for the Study Buddy reproducible evaluation harness.

Usage:
    python eval/run_all.py
    python eval/run_all.py --only A,B,C
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
import urllib.request

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from eval.env_utils import cleanup_disposable_env, create_disposable_env, hash_active_db
from eval.metrics import (
    collect_metadata,
    generate_limitations_md,
    generate_results_md,
    generate_slide7_md,
    write_per_item_csv,
)

RESULTS_DIR = REPO_ROOT / "eval" / "results"


def _get_git_commit() -> str:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=5.0,
            shell=False,
        )
        if proc.returncode == 0:
            return proc.stdout.strip()
    except Exception:
        pass
    return "unknown"


def _preflight_check(model_name: str = "qwen2.5-coder:3b") -> None:
    # 1. Check Ollama reachable and model present
    with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=5.0) as resp:
        tags = json.loads(resp.read().decode("utf-8"))
    installed = {m.get("name") for m in tags.get("models", [])}
    if model_name not in installed:
        raise RuntimeError(f"Ollama model '{model_name}' not found. Installed: {sorted(installed)}")

    # 2. Check Podman reachable and required images present
    podman_exe = "podman"
    proc = subprocess.run([podman_exe, "info", "--format", "{{.Host.OCIRuntime.Name}}"], capture_output=True, text=True, timeout=10.0)
    if proc.returncode != 0:
        raise RuntimeError(f"Podman info failed: {proc.stderr.strip()}")
    img_proc = subprocess.run([podman_exe, "images", "--format", "{{.Repository}}:{{.Tag}}"], capture_output=True, text=True, timeout=10.0)
    imgs = img_proc.stdout
    for required in ("gcc:14", "python:3.12-slim", "eclipse-temurin:25-jdk"):
        if required not in imgs:
            raise RuntimeError(f"Required Podman image '{required}' not found.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Study Buddy evaluation experiments A-F.")
    parser.add_argument(
        "--only",
        type=str,
        default="A,B,C,D,E,F",
        help="Comma-separated experiment IDs to run (default: A,B,C,D,E,F).",
    )
    args = parser.parse_args()
    selected = [x.strip().upper() for x in args.only.split(",") if x.strip()]

    pre_db = hash_active_db()
    print(f"[preflight] Active DB before run: exists={pre_db['exists']} size={pre_db['size_bytes']} sha256={pre_db['sha256']}", flush=True)

    _preflight_check("qwen2.5-coder:3b")
    print("[preflight] Ollama (qwen2.5-coder:3b) and Podman (gcc:14, python:3.12-slim, eclipse-temurin:25-jdk) verified.", flush=True)

    git_commit = _get_git_commit()
    metadata = collect_metadata(git_commit=git_commit, model_name="qwen2.5-coder:3b")

    env = create_disposable_env()
    print(f"[setup] Disposable env created at {env.temp_dir}", flush=True)

    experiments: dict[str, Any] = {}
    all_rows: list[dict[str, Any]] = []

    try:
        from eval.exp_a_output_correctness import run_experiment_a
        from eval.exp_b_prerequisites import run_experiment_b
        from eval.exp_c_partial_credit import run_experiment_c
        from eval.exp_d_topic_tagging import run_experiment_d
        from eval.exp_e_weakness_lab import run_experiment_e
        from eval.exp_f_latency import run_experiment_f

        runners = {
            "A": run_experiment_a,
            "B": run_experiment_b,
            "C": run_experiment_c,
            "D": run_experiment_d,
            "E": run_experiment_e,
            "F": run_experiment_f,
        }

        for exp_id in ("A", "B", "C", "D", "E", "F"):
            if exp_id not in selected:
                experiments[exp_id] = {"status": "skipped"}
                continue
            print(f"[eval] Running Experiment {exp_id}...", flush=True)
            try:
                summary, rows = runners[exp_id](env)
                experiments[exp_id] = summary
                all_rows.extend(rows)
                print(f"[eval] Experiment {exp_id} completed ({len(rows)} rows).", flush=True)
            except Exception as exc:
                experiments[exp_id] = {"status": "failed", "error": str(exc)}
                print(f"[eval] Experiment {exp_id} FAILED: {exc}", flush=True)
    finally:
        cleanup_disposable_env(env)
        print(f"[cleanup] Removed disposable env {env.temp_dir}", flush=True)

    post_db = hash_active_db()
    db_unchanged = (
        pre_db["exists"] == post_db["exists"]
        and pre_db["sha256"] == post_db["sha256"]
        and pre_db["size_bytes"] == post_db["size_bytes"]
    )
    print(f"[verify] Active DB unchanged: {db_unchanged} (sha256={post_db['sha256']})", flush=True)

    results = {
        "metadata": metadata,
        "active_db_verification": {
            "before": pre_db,
            "after": post_db,
            "unchanged": db_unchanged,
        },
        "experiments": experiments,
    }

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    (RESULTS_DIR / "results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    write_per_item_csv(RESULTS_DIR / "per_item.csv", all_rows)
    (RESULTS_DIR / "results.md").write_text(generate_results_md(results), encoding="utf-8")
    (RESULTS_DIR / "slide7_summary.md").write_text(generate_slide7_md(results), encoding="utf-8")
    (RESULTS_DIR / "limitations.md").write_text(generate_limitations_md(results), encoding="utf-8")

    print(f"[done] Artifacts written to {RESULTS_DIR}")
    return 0 if db_unchanged else 1


if __name__ == "__main__":
    raise SystemExit(main())
