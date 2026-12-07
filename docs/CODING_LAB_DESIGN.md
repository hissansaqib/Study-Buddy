# Study Buddy — Coding Lab Architecture & Design

**Document ID:** `docs/CODING_LAB_DESIGN.md`  
**Task:** `P11-T01` — Coding Lab Architecture and Design  
**Status:** **Design Proposal (Implementation Not Started)**  
**Date:** `2026-12-07`  

---

## 1. Environment Findings & Execution Isolation Recommendation

### Actual Windows Environment Check (`2026-12-07`)
- **WSL2:** Not installed (`wsl --status` reports Windows Subsystem for Linux is not installed).
- **Podman / Docker:** Neither `podman` nor `docker` is installed on the host.
- **Implication:** Per `ADR-005` and `AGENTS.md`, student code **must never** run in-process inside the FastAPI backend. Until WSL2 + Podman (or Docker) is installed and security-validated, the Coding Lab execution worker must sit behind a replaceable `ExecutionAdapter` interface (`backend/app/services/execution_adapter.py`) that fails closed with `503 SANDBOX_UNAVAILABLE` when no hardened container runtime is present.

### Approved Isolation Architecture
- **Out-of-Process Containerized Execution:** WSL2-backed Linux container (Podman preferred, Docker alternative) with:
  - `--network=none`
  - `--read-only` root filesystem + bounded writable `/tmp` (`tmpfs`)
  - `--cap-drop=ALL`, non-root user
  - `--memory=256m`, `--cpus=1.0`, `--pids-limit=64`
  - Hard wall-clock timeout (`10s` compile, `5s` run) and 1-execution-at-a-time MVP queue.
- **Toolchains (`ADR-006`):** `gcc:14` (`g++ -std=c++20`) for C++20 and `python:3.12-slim` for Python 3.12.

---

## 2. MVP Scope vs. Deferred Functionality

### Phase 11 MVP Scope
- **CodeMirror 6 Editor (`ADR-007`):** Syntax highlighting for C++ and Python, Dark/Light theme sync, and inline diagnostics display.
- **Workspace & File Management:** Single-file or bounded multi-file scratchpad under `storage_paths.code_dir` with strict path-traversal validation.
- **Execution & Output:** Compile/run C++20 and Python 3.12 via `ExecutionAdapter`, returning `stdout`, `stderr`, `exit_code`, `status` (`passed` | `compile_error` | `runtime_error` | `timeout` | `sandbox_unavailable`), and `duration_ms`.
- **Learning Events & Profile:** Emit `coding.execution.attempted` (and `coding.debugging.attempted` on error-fix runs) to feed `code_execution`, `code_construction`, `syntax_knowledge`, and `debugging_correction` (with `cpp` and `python` strictly separated).
- **Hint Integration:** Embed `HintPanel` (`POST /api/hints/request`) with `category="debugging"` / `"syntax"`, `language_slug`, `code_snippet`, and `error_output`.

### Deferred (Post-MVP)
- **Java Toolchain:** Deferred to Phase 12.
- **AI Code Analyzer & Diffing:** Deferred to Phase 13.
- **Full Code Library & Version History:** Deferred to Phase 14.

---

## 3. Data Model & API Contracts

### Workspace & Execution Models
- No new heavy database tables required for MVP if workspaces are managed under `storage_paths.code_dir/{student_id}/{workspace_slug}/` with a lightweight `CodingWorkspace` metadata table (or JSON manifest) if needed; all execution attempts are persisted as `LearningEvent`s (`coding.execution.attempted`).

### Proposed API (`/api/coding-lab`)
- `GET /api/coding-lab/status` — Reports sandbox availability (`available` | `unavailable`), supported languages (`python`, `cpp`), and active limits.
- `POST /api/coding-lab/execute` — Body: `{ language_slug: "python"|"cpp", code: str (max 32KB), stdin?: str (max 4KB), topic_slug?: str, context_key?: str }`. Returns `{ status, stdout, stderr, exit_code, duration_ms, event_id }`. Returns `503 SANDBOX_UNAVAILABLE` if container runtime is not installed.

---

## 4. Security Risks & Mitigations
- **In-Process Execution Risk:** Mitigated by `ExecutionAdapter` boundary; FastAPI never `exec()`s or `subprocess.run()`s untrusted student code directly on the host.
- **Path Traversal:** Mitigated by `Path.resolve()` + `is_relative_to(code_dir)` checks.
- **Resource Exhaustion / Fork Bombs:** Mitigated by `--pids-limit=64`, `--memory=256m`, `--cpus=1.0`, and hard wall-clock timeouts.
- **No Cloud Fallback:** All execution and AI hints remain 100% local.

---

## 5. Implementation Task Breakdown
1. **P11-T02:** Install & validate WSL2 + Podman sandbox images (`gcc:14`, `python:3.12-slim`) and `ExecutionAdapter` backend service.
2. **P11-T03:** Implement `/api/coding-lab/status` and `/api/coding-lab/execute` with `LearningEvent` recording.
3. **P11-T04:** Implement CodeMirror 6 editor and `CodingLabPage.tsx` with `HintPanel` integration.
4. **P11-T05:** Integration verification, security tests, and Phase 11 Exit Gate.
