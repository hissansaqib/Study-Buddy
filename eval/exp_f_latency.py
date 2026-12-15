"""Experiment F: Latency & Resource Overhead (Tutor Streaming & MCQ Verification)."""

from __future__ import annotations

import json
import socket
import threading
import time
from typing import Any
import urllib.request

from eval.datasets import EXP_F_MCQ_TOPICS, EXP_F_TUTOR_PROMPTS
from eval.env_utils import DisposableEnv, ollama_chat_stream_baseline
from eval.metrics import percentile


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_for_health(base_url: str, timeout_s: float = 20.0) -> None:
    deadline = time.perf_counter() + timeout_s
    while time.perf_counter() < deadline:
        try:
            with urllib.request.urlopen(f"{base_url}/api/health", timeout=2.0) as resp:
                if resp.status == 200:
                    return
        except Exception:
            time.sleep(0.25)
    raise RuntimeError("Eval FastAPI server failed to become healthy.")


def _stream_tutor_sse(base_url: str, conv_id: str, content: str) -> tuple[float, float, int]:
    """Call POST /api/tutor/conversations/{id}/messages/stream and measure (ttft_s, total_s, token_events)."""
    payload = json.dumps({"content": content}).encode("utf-8")
    req = urllib.request.Request(
        f"{base_url}/api/tutor/conversations/{conv_id}/messages/stream",
        data=payload,
        headers={"Content-Type": "application/json", "Accept": "text/event-stream"},
        method="POST",
    )
    t0 = time.perf_counter()
    ttft: float | None = None
    token_events = 0
    current_event = ""
    with urllib.request.urlopen(req, timeout=120.0) as resp:
        for raw_line in resp:
            line = raw_line.decode("utf-8", errors="replace").rstrip("\r\n")
            if line.startswith("event:"):
                current_event = line.split(":", 1)[1].strip()
            elif line.startswith("data:") and current_event == "token":
                if ttft is None:
                    ttft = time.perf_counter() - t0
                token_events += 1
            elif line.startswith("data:") and current_event == "done":
                break
    total = time.perf_counter() - t0
    return (ttft if ttft is not None else total), total, token_events


def _create_conversation(base_url: str, title: str, language_slug: str) -> str:
    payload = json.dumps({"title": title, "language_slug": language_slug}).encode("utf-8")
    req = urllib.request.Request(
        f"{base_url}/api/tutor/conversations",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15.0) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return str(data["id"])


def run_experiment_f(env: DisposableEnv) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    import uvicorn

    from app.main import create_app
    from app.services import assessment_service
    from app.services.execution_adapter import ContainerExecutionAdapter
    from app.services.llm_provider import OllamaProvider

    rows: list[dict[str, Any]] = []
    failure_notes: list[str] = []

    # ------------------------------------------------------------------
    # F1: Tutor Streaming Latency (N = 10 prompts, Raw Ollama vs Study Buddy SSE)
    # ------------------------------------------------------------------
    raw_ttfts: list[float] = []
    raw_totals: list[float] = []
    sb_ttfts: list[float] = []
    sb_totals: list[float] = []

    # 1a. Raw Ollama sequential baseline
    raw_by_id: dict[str, tuple[float, float]] = {}
    for idx, item in enumerate(EXP_F_TUTOR_PROMPTS, 1):
        _txt, ttft, total = ollama_chat_stream_baseline(item["prompt"])
        raw_ttfts.append(ttft)
        raw_totals.append(total)
        raw_by_id[item["id"]] = (ttft, total)
        print(f"  [Exp F1] Raw Ollama {idx}/{len(EXP_F_TUTOR_PROMPTS)}: ttft={ttft:.2f}s total={total:.2f}s", flush=True)

    # 1b. Study Buddy real FastAPI SSE endpoint on ephemeral port
    port = _find_free_port()
    base_url = f"http://127.0.0.1:{port}"
    app = create_app()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True, name="eval-uvicorn")
    thread.start()
    try:
        _wait_for_health(base_url, timeout_s=20.0)
        for item in EXP_F_TUTOR_PROMPTS:
            conv_id = _create_conversation(base_url, f"Eval {item['id']}", item["language"])
            ttft, total, tok_n = _stream_tutor_sse(base_url, conv_id, item["prompt"])
            sb_ttfts.append(ttft)
            sb_totals.append(total)
            print(f"  [Exp F1] Study Buddy SSE {item['id']}: ttft={ttft:.2f}s total={total:.2f}s tokens={tok_n}", flush=True)
            r_ttft, r_total = raw_by_id[item["id"]]
            rows.append(
                {
                    "experiment_id": "F1",
                    "item_id": item["id"],
                    "language": item["language"],
                    "input": item["prompt"],
                    "baseline_output": f"ttft={r_ttft:.3f}s;total={r_total:.3f}s",
                    "study_buddy_output": f"ttft={ttft:.3f}s;total={total:.3f}s;tokens={tok_n}",
                    "ground_truth": "stream_ok",
                    "baseline_pass": True,
                    "study_buddy_pass": tok_n > 0,
                    "latency_s": round(total, 3),
                    "notes": "tutor_sse_vs_raw_ollama",
                }
            )
    finally:
        server.should_exit = True
        thread.join(timeout=10.0)

    # ------------------------------------------------------------------
    # F2: MCQ Verification Overhead (N = 10 topics: With vs Without Podman)
    # ------------------------------------------------------------------
    adapter = ContainerExecutionAdapter()
    provider = OllamaProvider(default_model="qwen2.5-coder:3b", timeout_seconds=90.0)

    with_verify_times: list[float] = []
    without_verify_times: list[float] = []

    for item in EXP_F_MCQ_TOPICS:
        t0 = time.perf_counter()
        _q_with = assessment_service._generate_mixed_mcq_quiz(
            topic_title=item["topic_title"],
            language_slug=item["language"],
            difficulty_level="intermediate",
            question_count=2,
            llm_provider=provider,
            execution_adapter=adapter,
        )
        t_with = time.perf_counter() - t0
        with_verify_times.append(t_with)
        print(f"  [Exp F2] With Podman ({item['id']}): {t_with:.2f}s", flush=True)

    orig_probe = assessment_service._probe_sandbox_for_language
    assessment_service._probe_sandbox_for_language = lambda _ad, _lang: (None, False)
    try:
        for idx, item in enumerate(EXP_F_MCQ_TOPICS):
            t0 = time.perf_counter()
            _q_without = assessment_service._generate_mixed_mcq_quiz(
                topic_title=item["topic_title"],
                language_slug=item["language"],
                difficulty_level="intermediate",
                question_count=2,
                llm_provider=provider,
                execution_adapter=None,
            )
            t_without = time.perf_counter() - t0
            without_verify_times.append(t_without)
            print(f"  [Exp F2] Without Podman ({item['id']}): {t_without:.2f}s", flush=True)
            rows.append(
                {
                    "experiment_id": "F2",
                    "item_id": item["id"],
                    "language": item["language"],
                    "input": item["topic_title"],
                    "baseline_output": f"no_verify={t_without:.3f}s",
                    "study_buddy_output": f"with_verify={with_verify_times[idx]:.3f}s",
                    "ground_truth": "measured_s",
                    "baseline_pass": True,
                    "study_buddy_pass": True,
                    "latency_s": round(with_verify_times[idx], 3),
                    "notes": f"delta={with_verify_times[idx] - t_without:+.3f}s",
                }
            )
    finally:
        assessment_service._probe_sandbox_for_language = orig_probe

    with_p50 = percentile(with_verify_times, 50)
    without_p50 = percentile(without_verify_times, 50)
    median_overhead = (
        round(with_p50 - without_p50, 4)
        if with_p50 is not None and without_p50 is not None
        else None
    )

    summary = {
        "status": "completed",
        "N": len(EXP_F_TUTOR_PROMPTS) + len(EXP_F_MCQ_TOPICS),
        "tutor_streaming": {
            "N": len(EXP_F_TUTOR_PROMPTS),
            "raw_ttft_p50_s": percentile(raw_ttfts, 50),
            "raw_ttft_p90_s": percentile(raw_ttfts, 90),
            "raw_total_p50_s": percentile(raw_totals, 50),
            "raw_total_p90_s": percentile(raw_totals, 90),
            "study_buddy_ttft_p50_s": percentile(sb_ttfts, 50),
            "study_buddy_ttft_p90_s": percentile(sb_ttfts, 90),
            "study_buddy_total_p50_s": percentile(sb_totals, 50),
            "study_buddy_total_p90_s": percentile(sb_totals, 90),
        },
        "mcq_verification": {
            "N": len(EXP_F_MCQ_TOPICS),
            "with_verify_p50_s": with_p50,
            "with_verify_p90_s": percentile(with_verify_times, 90),
            "without_verify_p50_s": without_p50,
            "without_verify_p90_s": percentile(without_verify_times, 90),
            "median_overhead_s": median_overhead,
        },
        "failure_notes": failure_notes,
    }
    return summary, rows
