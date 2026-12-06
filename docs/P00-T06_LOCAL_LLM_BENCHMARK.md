# Study Buddy — Local LLM Runtime and Model Benchmarking

**Document ID:** `docs/P00-T06_LOCAL_LLM_BENCHMARK.md`  
**Phase / Activity:** Phase 0, Activity 5 (`P00-T06`)  
**Status:** **Benchmark Plan & Research Complete — Actual Downloads/Benchmarking Pending Project Owner Approval**  
**Date:** `2026-12-06`

---

## 1. Executive Summary

This document evaluates local LLM runtimes (**Ollama**, **llama.cpp (`llama-server`)**, **LM Studio**) and a 4-model shortlist (**Qwen2.5-Coder:3b**, **Qwen2.5-Coder:7b**, **Llama 3.2:3b**, **Phi-4-mini**) for **Study Buddy** on the target machine. Because downloading runtimes and multi-gigabyte model weights requires Project Owner approval, **no runtime or model has been installed or benchmarked yet**. Section 6 presents the exact proposed downloads and disk/RAM footprint for approval, and Section 7 records the benchmark status honestly as **Pending Approval**.

---

## 2. Verified Machine Configuration

Verified via read-only PowerShell inspection on `2026-12-06`:
- **OS:** Windows 11 Home, 64-bit (Build `26300`)
- **CPU:** 13th Gen Intel Core i7-13620H (`10` physical cores, `16` logical processors)
- **RAM:** `15.70 GiB` (`16 GB`) total visible; **`5.65 GiB` free** at inspection time
- **GPU:** Integrated Intel UHD Graphics (no discrete GPU / no `nvidia-smi`)
- **Storage:** `C:` (`61.60 GiB` free of `195.42 GiB`); `D:` (`232.55 GiB` free of `279.30 GiB`)
- **Existing LLM Runtimes / Models:** `ollama`, `lms`, `llama-cli`, `llama-server` are all **NOT FOUND**; no local models exist.

---

## 3. Runtime Comparison

All three candidates use `llama.cpp` under the hood for CPU inference and GBNF grammar-based structured JSON outputs:

| Criterion | Ollama (Windows) | llama.cpp (`llama-server`) | LM Studio (Windows) |
|---|---|---|---|
| **Interface & Operation** | CLI + background service | Standalone CLI/HTTP binary (`llama-server.exe`) | Electron desktop GUI + local server |
| **CPU-Only Inference** | Automatic thread/AVX2 defaults | Manual flags (`-t`, `-c`, `mmap`); lowest overhead | UI sliders; higher idle RAM from Electron |
| **API & Streaming** | Native REST + OpenAI-compatible `/v1/chat/completions` + SSE | OpenAI-compatible `/v1/chat/completions` + native + SSE | OpenAI-compatible `/v1/chat/completions` (`localhost:1234`) + SSE |
| **Structured Outputs** | Native `format` JSON schema + OpenAI `response_format` | `json_schema` + raw GBNF grammars | OpenAI `response_format` (`json_schema`) |
| **Model Management** | Built-in `ollama pull/list/rm`; easy model dir config (`OLLAMA_MODELS` on `D:`) | Manual GGUF file management | Built-in Hugging Face GUI browser |
| **Offline & Licensing** | Full offline after pull; MIT license | Full offline; MIT license | Full offline; free for personal/local use, commercial terms apply |

**Engineering Judgment:** **Ollama** (with `OLLAMA_MODELS` pointed to `D:` to protect `C:`) or **llama.cpp (`llama-server`)** are the strongest candidates for backend-managed local integration (`AI-001`). LM Studio's Electron idle RAM overhead is less ideal when free RAM is ~5.65 GiB.

---

## 4. Model Shortlist and Source Links

| Model Identifier (Ollama Tag) | Role | Params | Quantization | Approx. Download | Expected RAM (with context) | License | Source URL (Accessed `2026-12-06`) |
|---|---|---|---|---|---|---|---|
| `qwen2.5-coder:7b` | **Preferred Target Model** *(subject to empirical viability)* | ~7.62B | `Q4_K_M` | ~4.7 GB | ~5.5–8.0 GB | Apache 2.0 | `https://ollama.com/library/qwen2.5-coder` |
| `qwen2.5-coder:3b` | Comparison / Fallback | ~3.09B | `Q4_K_M` | ~1.9–2.0 GB | ~3.0–4.0 GB | Apache 2.0 | `https://ollama.com/library/qwen2.5-coder` |
| `phi4-mini` | Comparison / Fallback | ~3.8B | `Q4_K_M` | ~2.3–2.5 GB | ~3.5–4.5 GB | MIT | `https://ollama.com/library/phi4-mini` |
| `llama3.2:3b` | Optional Comparison | ~3.0B | 4-bit (`Q4_K_M`) | ~2.0 GB | ~3.0–4.0 GB | Llama 3.2 Community | `https://ollama.com/library/llama3.2` |

---

## 5. Benchmark Methodology

### Staged Benchmark Execution Plan
- **Stage 1:** Install **Ollama for Windows** (`OLLAMA_MODELS` on `D:\OllamaModels`) and benchmark the **Preferred Target Model** (`qwen2.5-coder:7b`, `Q4_K_M`).
- **Stage 2:** Download and benchmark smaller comparison/fallback models (`qwen2.5-coder:3b`, `phi4-mini`, and optionally `llama3.2:3b`) if Stage 1 reveals RAM pressure or latency issues, or to establish comparative baselines.
- **Stage 3:** Run the 10-task educational quality comparison and produce the final evaluation.

### Metrics to Measure
- Model startup/load time (seconds), Time to First Token (TTFT, ms), generation speed (tokens/sec), peak RAM usage (GB), CPU utilization (%), stability across 5 consecutive requests, behavior under ~5.65 GB free RAM, structured JSON schema validity (`AI-005`), and educational answer quality.
- **Safety Rule:** Run **one model at a time**; never load multiple models concurrently.

### 10-Task Educational Quality Test Set
1. Beginner concept explanation (C++ loops).
2. Intermediate concept explanation (Python list comprehensions / references).
3. C++ code-output prediction (deterministic expected output).
4. Python code-output prediction (deterministic expected output).
5. Step-by-step dry-run code tracing (variable values per iteration).
6. Common programming error explanation (off-by-one / uninitialized variable).
7. Progressive 4-stage hint generation (verify Stage 1 does not leak final answer).
8. MCQ generation with correct answer key and distractor explanations.
9. Strict structured JSON response generation matching a Pydantic/JSON schema.
10. Uncertainty handling when a prompt lacks sufficient information.

---

## 6. Installation & Download Approval Requirements

**No runtime or model has been downloaded or installed.** To execute the staged benchmark, Project Owner approval is requested for:
1. **Stage 1 (Preferred Target):** Install **Ollama for Windows** (~400–500 MB installer, `OLLAMA_MODELS` on `D:\OllamaModels`) + `qwen2.5-coder:7b` (~4.7 GB).
2. **Stage 2 (Comparison/Fallback, if needed):** `qwen2.5-coder:3b` (~2.0 GB), `phi4-mini` (~2.5 GB), and optionally `llama3.2:3b` (~2.0 GB).

---

## 7. Actual Benchmark Results — Stage 1 (`qwen2.5-coder:7b`, `2026-12-06`)

### 7.1 Installation & Model Verification
- **Installation Date:** `2026-12-06`
- **Official Installer Source:** `https://ollama.com/download/OllamaSetup.exe` (Authenticode `Valid`, signed by `Ollama Inc.`)
- **Ollama Version:** `0.40.21` (installed at `D:\Ollama\ollama.exe`)
- **Configured & Verified Model Storage:** `OLLAMA_MODELS=D:\OllamaModels` (User env var set; `blobs`, `manifests`, `manifests-v2`, `metadata` verified on `D:\OllamaModels`)
- **Model Identifier:** `qwen2.5-coder:7b` (`gguf`, `qwen2` architecture, `7.6B` parameters, `32768` context length, `3584` embedding length)
- **Verified Quantization:** **`Q4_K_M`**
- **Model Size:** `4,683,087,561` bytes (`4.7 GB`)
- **Model Digest:** `dae161e27b0e90dd1856c8bb3209201fd6736d8eb66298e75ed87571486f4364`
- **Before-and-After Storage:**
  - `C:` free space: `61.61 GiB` before → `59.54 GiB` after (`-2.07 GiB`)
  - `D:` free space: `232.55 GiB` before → `227.32 GiB` after (`-5.23 GiB`, housing Ollama + `qwen2.5-coder:7b`)

### 7.2 Stage 1 Benchmark Methodology
- Executed 5 consecutive streaming requests (`stream: true`, `num_predict: 180`, `temperature: 0.2`) against `http://127.0.0.1:11434/api/generate` with `qwen2.5-coder:7b` unloaded (`0` models in `/api/ps`) before Prompt 1.
- Sampled system RAM (`Win32_OperatingSystem.FreePhysicalMemory`) before loading and after each request.

### 7.3 Actual Measured Results
- **RAM Before Loading:** `15.70 GiB` total | `10.47 GiB` used | **`5.23 GiB` free**
- **Peak System RAM During Benchmark:** **`14.69 GiB` used** | **Minimum Free RAM: `1.01 GiB`** (`93.6%` RAM utilization)

| Prompt ID | State | Load (s) | TTFT (ms) | Wall Time (ms) | Tokens | Speed (tok/s) | Free RAM After (GiB) | Outcome |
|---|---|---:|---:|---:|---:|---:|---:|---|
| `P1_CppLoop` | Cold | `18.27` | `19,432` | `32,261` | `104` | `8.08` | `1.01` | Accurate C++ `for` loop explanation + example |
| `P2_PyListComp` | Warm | `0.01` | `473` | `34,921` | `171` | `4.98` | `1.12` | Accurate Python list comprehension explanation |
| `P3_CppOutput` | Warm | `0.01` | `2,801` | `40,938` | `180` | `4.72` | `1.29` | Correctly predicted `10` with step-by-step reason |
| `P4_PyOutput` | Warm | `0.01` | `2,508` | `29,694` | `121` | `4.45` | `1.19` | Correctly predicted `[4, 8]` with filter logic |
| `P5_CommonErr` | Warm | `0.01` | `2,256` | `41,173` | `180` | `4.63` | `1.33` | Correctly explained 0-based indexing & UB |

### 7.4 Incomplete Measurements & Limitations
- **Per-process runner RAM & peak CPU:** `Get-Process -Name "ollama*"` measured only the `0.03 GiB` wrapper process (not the underlying runner child process), and `Win32_Processor.LoadPercentage` was sampled post-request (`5–19%` idle) rather than continuously during token generation. System-level `FreePhysicalMemory` (`5.23 GiB → 1.01 GiB`) accurately reflects total `~4.22 GiB` RAM delta.
- **Stage 3 (10-task educational evaluation, including strict JSON schema adherence):** Not yet executed (deferred to Stage 3).

### 7.5 Stage 1 Viability Assessment
- **Stability & Accuracy:** `qwen2.5-coder:7b` (`Q4_K_M`) completed all 5 consecutive requests with zero crashes, stalls, or errors, and produced accurate C++/Python explanations and output predictions.
- **Resource & Latency Trade-off:** Peak system RAM reached `14.69 / 15.70 GiB` (`1.01 GiB` free), and warm generation speed averaged `~4.7 tok/s` (`~30–41 s` for `121–180` tokens; `~19.4 s` cold TTFT). While **usable in isolation**, running Study Buddy's browser UI + backend + code-execution worker concurrently leaves minimal RAM margin. **Proceeding to Stage 2 comparison with `qwen2.5-coder:3b` and `phi4-mini` is recommended** before finalizing the model decision.

---

## 8. Educational Quality Evaluation

**Status: Pending Project Owner Approval** (will be scored against the 10-task test set in Section 5).

---

## 9. Memory and Performance Limitations

- With `15.70 GiB` total RAM and `5.65 GiB` free at inspection time, available RAM must account for Windows, background applications, context-window KV cache, and model runtime overhead. Neither `7B` nor `3B`–`3.8B` models can be assumed to run without memory pressure until measured empirically; `qwen2.5-coder:7b` (`~5.5–8.0 GB` RAM) in particular may require closing background applications or falling back to a smaller model if swapping degrades usability.
- CPU-only inference on i7-13620H will be noticeably slower than discrete-GPU inference, making **SSE streaming (`AI-006`)**, **bounded timeouts**, and **cancellation** essential for UX.

---

## 10. Architecture Implications

- Route all model calls through the single backend-owned AI adapter (`AI-001`) so the runtime/model can be swapped without touching UI or domain code.
- Enforce `AI-002` (no silent cloud fallback), `AI-005` (Pydantic/JSON schema validation), `AI-006` (timeouts/cancellation/queueing), and `NFR-006` (graceful degradation when the local model is offline).
- Exclude temporary chat transcripts from diagnostic logs (`DATA-005`).

---

## 11. Risks and Unresolved Questions

1. **7B Model RAM Pressure (`AMB-002`):** `qwen2.5-coder:7b` may exceed available free RAM (`5.65 GiB`) under normal desktop load.
2. **CPU Latency:** Acceptable TTFT and tokens/sec for interactive chat and structured JSON generation must be verified empirically.
3. **Structured Output Reliability:** 3B models may occasionally fail strict JSON schema adherence; retry/fallback-to-error handling (`AI-005`) must be tested.

---

## 12. Provisional Recommendation (Not Formally Approved)

- **Provisional Runtime Candidate:** **Ollama (Windows)** with model storage on `D:`.
- **Preferred Target Model:** **`qwen2.5-coder:7b` (`Q4_K_M`)**—this is the Project Owner's preferred target, **not** a guaranteed technically viable choice on 16 GB RAM / CPU-only inference.
- **Comparison / Fallback Candidates:** **`qwen2.5-coder:3b` (`Q4_K_M`)** and **`phi4-mini` (`Q4_K_M`)**, with **`llama3.2:3b`** optional.
- **Status:** **Not formally approved**; final selection awaits Project Owner approval of Stage 1–3 downloads and live benchmark results, preserving `AI-002` (no silent cloud fallback).
