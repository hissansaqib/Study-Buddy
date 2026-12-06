# Study Buddy — Architectural Decision Records (ADRs)

**Document ID:** `docs/DECISIONS.md`  
**Phase / Activity:** Phase 0, Activity 9 (`P00-T10`)  
**Status:** **Initial ADR Register — Planning Baseline Only (Implementation Not Started)**  
**Date:** `2026-12-06`

> **Decision-Status Discipline:** Only decisions explicitly approved by the Project Owner or mandated by the authoritative Blueprint carry status **`Accepted`**. Provisional recommendations from Phase 0 evaluations carry status **`Proposed`** and require Project Owner review/validation before becoming `Accepted`.

---

## ADR Summary Matrix

| ADR ID | Decision Area | Status | Date |
|---|---|---|---|
| `ADR-001` | Overall Application Architecture (Modular Monolith) | **Accepted** | `2026-12-06` |
| `ADR-002` | Frontend & Backend Frameworks (React+TS / FastAPI) | **Accepted** | `2026-12-06` |
| `ADR-003` | Database & Persistence Strategy (SQLite WAL + Alembic) | **Accepted** | `2026-12-06` |
| `ADR-004` | Local LLM Runtime & Model Strategy (Ollama + `qwen2.5-coder:7b` `Q4_K_M` Direction) | **Accepted** *(Direction)* | `2026-12-06` |
| `ADR-005` | Code-Execution Isolation Approach (WSL2 Linux Containers: Podman/Docker Direction) | **Accepted** *(Direction)* | `2026-12-06` |
| `ADR-006` | C++, Python & Java Toolchains (CPython `3.12.10` Backend; GCC 14 / Py 3.12 / Temurin 25) | **Accepted** | `2026-12-06` |
| `ADR-007` | Embedded Code Editor (CodeMirror 6 Primary / Monaco Fallback) | **Accepted** | `2026-12-06` |
| `ADR-008` | Data Locations, Workspaces & Coordinated Backup/Restore | **Accepted** | `2026-12-06` |
| `ADR-009` | MVP-First Staged Delivery Strategy (Alternative C) | **Accepted** | `2026-12-06` |

---

## `ADR-001` — Overall Application Architecture (Modular Monolith)
- **Status:** **Accepted** (mandated by `02_Final_Master_Development_Blueprint.md` §3.1)
- **Date:** `2026-12-06`
- **Context:** Study Buddy combines 17 interconnected modules on a single local machine (`15.70 GiB` RAM) while preserving future online deployment compatibility (`NFR-003`).
- **Options Considered:** (1) Microservices per module; (2) Unstructured frontend-direct scripts; (3) Modular monolith with backend-owned service/repository boundaries.
- **Decision:** Adopt a **modular monolith** where the UI communicates exclusively with a local backend API, and domain/service layers own database, AI, and execution-worker adapters.
- **Rationale & Evidence:** Avoids distributed-systems overhead on 16 GB RAM while enforcing clean domain boundaries (`NFR-004`) and replaceable adapters (`NFR-003`).
- **Consequences:** All modules share one backend process; student code execution must still be isolated outside this process (`SEC-001`).
- **Related IDs & Sources:** `NFR-001`, `NFR-003`, `NFR-004`, `SEC-001`; Blueprint §3.1.
- **Reconsideration Trigger:** Multi-user/cloud scaling requirements exceeding single-node deployment.

## `ADR-002` — Frontend and Backend Frameworks
- **Status:** **Accepted** (`DEC-01`, `2026-12-06`)
- **Date:** `2026-12-06`
- **Context:** Need a desktop-like local web UI (`UX-001`) and an async backend supporting SSE streaming (`AI-006`), structured schema validation (`AI-005`), and worker orchestration.
- **Options Considered:** Frontend: React+TS, Vue 3+TS, Svelte+TS. Backend: FastAPI (Python), Fastify/NestJS (Node.js+TS).
- **Current Recommendation:** **React + TypeScript (Vite)** frontend and **FastAPI (Python)** backend, with **Fastify (Node.js+TS)** as the secondary backend alternative.
- **Rationale & Evidence:** React+TS offers the broadest split-workspace/editor ecosystem; FastAPI provides native Python AI/Pydantic validation and SSE (`EventSourceResponse`).
- **Consequences:** Two-language stack (TS + Python); backend Python Windows distribution remains unresolved (`ADR-006`, `AMB-003`).
- **Related IDs & Sources:** `UX-001`–`UX-005`, `NFR-004`, `NFR-005`, `AI-005`, `AI-006`; `docs/P00-T05_STACK_COMPARISON.md`.
- **Reconsideration Trigger:** Phase 1 dependency check reveals incompatible Python Windows wheels or team preference shifts to single-language TS.

## `ADR-003` — Database and Persistence Strategy
- **Status:** **Accepted** (`DEC-01`, `2026-12-06`)
- **Date:** `2026-12-06`
- **Context:** Must persist relational learning profiles, immutable attempts (`DATA-003`), permanent chats, and settings locally with migrations (`DATA-002`) and low RAM overhead (`NFR-007`).
- **Options Considered:** SQLite (WAL mode + SQLAlchemy/Alembic) vs. PostgreSQL vs. JSON files only.
- **Current Recommendation:** **SQLite in WAL mode** accessed via SQLAlchemy + Alembic repositories, paired with filesystem storage for multi-file code workspaces.
- **Rationale & Evidence:** Zero daemon/config overhead on 16 GB RAM, ACID transactions, SQLite JSON support (including its own `JSONB` format introduced in `3.45.0`, which is distinct from and incompatible with PostgreSQL `JSONB`), and single-file `VACUUM INTO` snapshots. Study Buddy has not yet approved JSON text vs. SQLite `JSONB` or a specific indexing strategy; SQLAlchemy support and query/index behavior must be verified during implementation.
- **Consequences:** Single serialized writer; active DB must stay outside cloud-synced folders (`ADR-008`). Moving to PostgreSQL later requires dialect/JSONB/concurrency testing (not automatic).
- **Related IDs & Sources:** `DATA-001`–`DATA-004`, `NFR-003`, `NFR-007`; `docs/P00-T05_STACK_COMPARISON.md`, `docs/P00-T09_EDITOR_AND_STORAGE_EVALUATION.md`.
- **Reconsideration Trigger:** Future multi-user online deployment requiring concurrent multi-writer MVCC.

## `ADR-004` — Local LLM Runtime and Model Strategy
- **Status:** **Accepted — Architectural Direction** (`DEC-03`, `2026-12-06`; `qwen2.5-coder:7b` `Q4_K_M` remains a provisional target, not proof of integrated resource or educational-quality sufficiency)
- **Date:** `2026-12-06`
- **Context:** Local-first AI (`FR-020`, `AI-002`) on 16 GB RAM CPU/iGPU hardware without discrete VRAM.
- **Options Considered:** Runtimes: Ollama, `llama.cpp` (`llama-server`), LM Studio. Models: `qwen2.5-coder:7b` (`Q4_K_M`), `qwen2.5-coder:3b`, `phi4-mini`, `llama3.2:3b`.
- **Current Recommendation:** **Ollama (`0.40.21`)** storing models on `D:\OllamaModels` with **`qwen2.5-coder:7b` (`Q4_K_M`)** as the preferred target model, routed behind a replaceable `AI-001` adapter.
- **Rationale & Evidence:** Stage 1 (`P00-T06-T08`) verified that 5 consecutive streaming requests completed with no crashes, stalls, or request errors, while peak system RAM reached `14.69 / 15.70 GiB` (`1.01 GiB` free) and warm throughput averaged `~4.45–4.98 tok/s`. That test did not establish full educational answer quality or suitability across all Study Buddy tasks; full educational-quality evaluation remains pending, and observed RAM pressure and throughput remain relevant constraints.
- **Consequences:** Tight RAM headroom when UI, backend, and execution worker run concurrently; Stage 2/3 smaller-model comparisons (`qwen2.5-coder:3b`, `phi4-mini`) remain deferred until integrated evidence.
- **Related IDs & Sources:** `FR-020`, `AI-001`–`AI-010`, `NFR-006`, `NFR-007`; `docs/P00-T06_LOCAL_LLM_BENCHMARK.md`.
- **Reconsideration Trigger:** Integrated RAM exhaustion/swapping or unacceptable latency during Phase 5/6/9 testing.

## `ADR-005` — Code-Execution Isolation Approach
- **Status:** **Accepted — Architectural Direction Only** (`DEC-03`, `2026-12-06`; no sandbox is installed or security-validated yet)
- **Date:** `2026-12-06`
- **Context:** Must isolate untrusted student C++, Python, and future Java code (`SEC-001`–`SEC-003`) on Windows 11 Home.
- **Options Considered:** Podman (WSL2), Docker Desktop (WSL2), Windows Sandbox (unsupported on Home), WSL2-only worker (insufficient), Native Windows (`AppContainer` + Restricted Token + Job Objects), Dedicated VM.
- **Current Recommendation:** **WSL2-backed Linux containers**, with **Podman** as the preferred candidate and **Docker Desktop** as an alternative, behind a **provisional 1-execution-at-a-time MVP queue**. Native Windows is **not** an approved fallback and would require a separate prototype/security review.
- **Rationale & Evidence:** Proposed container hardening controls (`--network=none`, `--read-only`, `--cap-drop=ALL`, `--memory`, `--cpus`, `--pids-limit`, non-root) are intended to reduce host/network/resource risks compared to unprototyped Windows ACLs, but are not proof of a validated sandbox. WSL2 containers still share a virtualized Linux kernel, and neither Podman nor Docker has been installed or approved.
- **Consequences:** Blocked on `AMB-001` (inconclusive WMI virtualization flags; WSL2 not yet installed).
- **Related IDs & Sources:** `SEC-001`–`SEC-003`, `FR-101`, `NFR-007`; `docs/P00-T07_CODE_EXECUTION_ISOLATION_EVALUATION.md`.
- **Reconsideration Trigger:** UEFI/BIOS VT-x or WSL2 cannot be enabled on target hardware, or combined RAM with `qwen2.5-coder:7b` proves unworkable.

## `ADR-006` — C++, Python, and Java Toolchains
- **Status:** **Accepted** (`DEC-02` & `DEC-03`, `2026-12-06`)
- **Date:** `2026-12-06`
- **Context:** MVP requires C++ and Python; Phase 12 adds Preferred Java. Multiple host Pythons (`3.10.0`, `3.12.7` MSYS2, `3.14.3`) exist (`AMB-003`).
- **Decision:**
  - **C++ Student Execution (MVP):** **GCC 14 (`g++` 14.x, `-std=c++20`)** in Phase 8 Linux container (`gcc:14` family, digest-pinned at implementation).
  - **Python Student Execution (MVP):** **Python 3.12** (`python:3.12-slim` family, digest-pinned in Phase 8).
  - **Python Backend (MVP):** Preserve **Python 3.12** as the compatibility target; select **standard Windows CPython `3.12.10`** for the initial Phase 1 backend virtual environment (`DEC-02`). Later 3.12 security releases are source-only and may require a different update/installation approach later.
  - **Java Student Execution (Phase 12 Preferred):** **Eclipse Temurin / OpenJDK 25 LTS** (`eclipse-temurin:25-jdk` family, distinct from host Oracle JDK `25.0.2`; Java implementation deferred to Phase 12).
- **Related IDs & Sources:** `FR-001`–`FR-003`, `AMB-001`, `AMB-003`; `docs/P00-T08_LANGUAGE_TOOLCHAINS.md`.
- **Reconsideration Trigger:** Phase 1 package wheel checks or Phase 8 isolation changes.

## `ADR-007` — Embedded Code Editor
- **Status:** **Accepted** (`DEC-01`, `2026-12-06`; CodeMirror 6 primary, Monaco fallback)
- **Date:** `2026-12-06`
- **Context:** Coding Lab (`FR-100`, `FR-103`) requires syntax highlighting, diagnostics display, Dark/Light themes (`UX-002`), accessibility, and offline bundling (`NFR-005`).
- **Options Considered:** CodeMirror 6 vs. Monaco Editor.
- **Current Recommendation:** **CodeMirror 6** as provisional primary candidate; **Monaco Editor** as fallback.
- **Rationale & Evidence:** CodeMirror 6's modular, tree-shakable extensions and native DOM semantics align with offline Vite bundling and `@codemirror/lint` diagnostic integration. Actual bundle size and RAM/CPU use must be measured during implementation.
- **Related IDs & Sources:** `FR-100`, `FR-101`, `FR-103`, `FR-111`, `NFR-005`, `UX-002`; `docs/P00-T09_EDITOR_AND_STORAGE_EVALUATION.md`.
- **Reconsideration Trigger:** Phase 13 diffing UX (`FR-111`) strongly favors Monaco's built-in diff editor and integrated benchmarks show acceptable overhead.

## `ADR-008` — Application Data, User Workspaces, and Backup Strategy
- **Status:** **Accepted** (`DEC-01`, `2026-12-06`)
- **Date:** `2026-12-06`
- **Context:** Project workspace is under `OneDrive\Desktop\`; active SQLite WAL files (`-wal`/`-shm`) risk sync conflicts in cloud-synced folders (`AMB-004`).
- **Current Recommendation:**
  - **Application-Managed DB/Config:** Provisional default `%LOCALAPPDATA%\StudyBuddy\data\` (outside OneDrive), configurable (`NFR-008`).
  - **User-Managed Code Workspaces:** Separate configurable directory (e.g., `Documents\StudyBuddy` or `D:\StudyBuddyWorkspaces`).
  - **Backup/Restore (`DATA-004`):** Application-level backup lock pausing DB+workspace mutations → `VACUUM INTO` snapshot → workspace file copy → `manifest.json` (format/app/schema versions, timestamp, relative paths, sizes, SHA-256 checksums) → validated `.zip` → staged restore verifying ZIP, traversal safety, checksums, and `PRAGMA integrity_check` while retaining a pre-restore safety copy.
- **Related IDs & Sources:** `DATA-001`–`DATA-004`, `NFR-008`, `FR-170`, `AMB-004`; `docs/P00-T09_EDITOR_AND_STORAGE_EVALUATION.md`.
- **Reconsideration Trigger:** Multi-user remote deployment (`NFR-003`).

## `ADR-009` — MVP-First Staged Delivery Strategy (Alternative C)
- **Status:** **Accepted** (approved by Project Owner on `2026-12-06` via `docs/BLUEPRINT_AMENDMENT_P00-T04-C.md`)
- **Date:** `2026-12-06`
- **Context:** Delivering Study Buddy's defining personalization loop in a lean MVP without building Phases 7, 10, and 12–14 first.
- **Decision:** Execute Phases `0–6, 8–9, 11` plus authorized early MVP capability slices of Phases `15, 16, 19` (`70 MVP / 28 Post-MVP / 3 Full-Completion Refinement`), keeping full Phase 15/16/19 exit gates open until Post-MVP Phases `7, 10, 12, 13, 14, 17, 18` are completed in order and Phase 20 finalizes release readiness.
- **Related IDs & Sources:** All `101` requirements; `docs/MVP_AND_FULL_COMPLETION_SCOPE.md`, `docs/BLUEPRINT_AMENDMENT_P00-T04-C.md`.
