# Study Buddy Evaluation Results

## Environment & Reproducibility Metadata
- **Git Commit:** `30f3be3a15e205bb8cf2242359bcec83de59a199`
- **Date (UTC):** `2026-12-15T12:38:54Z` | **Local:** `2026-12-15T17:38:54+05:00`
- **Model:** `qwen2.5-coder:3b` (digest: `f72c60cabf6237b07f6e632b2c48d533cef25eda2efbd34bed21c5e9c01e6225`)
- **Baseline Ollama Options:** `temperature=0`, `seed=42`, `top_k=1`, `repeat_penalty=1.1`
- **Study Buddy Service Defaults:** MCQ generation `temperature=0.2` (JSON Schema); Syntax Logic Review `temperature=0.1` (`json`); Tutor Stream `temperature=0.4`, `num_ctx=8192`
- **Machine:** Windows-11-10.0.26300-SP0 | CPU: 13th Gen Intel(R) Core(TM) i7-13620H (16 logical cores) | RAM: 15.7 GiB
- **Runtimes:** Python `3.12.10` | `podman version 5.8.10` | `ollama version is 0.40.22`

## Summary Comparison (Baseline vs. Study Buddy)

| Exp | Metric | N | Baseline (Raw `qwen2.5-coder:3b` / Naive) | Study Buddy (Full Pipeline) |
|---|---|---:|---|---|
| **D** | Exact subtopic-set match accuracy (40 msgs incl. typos & multi-turn) | 40 | 32.5% (13/40, 95% CI [20.1%, 48.0%]) | 67.5% (27/40, 95% CI [52.0%, 79.9%]) |
| **E** | Synthetic Weakness Lab profile assertions passed | 6 | n/a | 100.0% (6/6, 95% CI [61.0%, 100.0%]) |

## Detailed Experiment Breakdown

### Experiment D: Topic Tagging with Typos & Multi-Turn Context (N = 40)
- **Overall Exact Subtopic-Set Accuracy:** Baseline 32.5% (13/40, 95% CI [20.1%, 48.0%]) vs. Study Buddy 67.5% (27/40, 95% CI [52.0%, 79.9%]).
- **Micro-F1:** Baseline `0.466` vs. Study Buddy `0.7792`.
- **Subsets:** Clean (20): Baseline 50.0% (10/20, 95% CI [29.9%, 70.1%]) vs. SB 80.0% (16/20, 95% CI [58.4%, 91.9%]) | Typos (10): Baseline 30.0% (3/10, 95% CI [10.8%, 60.3%]) vs. SB 80.0% (8/10, 95% CI [49.0%, 94.3%]) | Multi-turn (10): Baseline 0.0% (0/10, 95% CI [0.0%, 27.8%]) vs. SB 30.0% (3/10, 95% CI [10.8%, 60.3%]).

### Experiment E: Weakness Lab Sanity Check (N = 6 Profiles)
- **Exact Profile Match Rate:** 100.0% (6/6, 95% CI [61.0%, 100.0%]).
