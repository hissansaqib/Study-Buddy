# Study Buddy — Project-Wide Non-Functional Acceptance Criteria

**Document ID:** `docs/P00-T11_NON_FUNCTIONAL_ACCEPTANCE_CRITERIA.md`  
**Phase / Activity:** Phase 0, Activity 10 (`P00-T11`)  
**Status:** **Defined Baseline — Implementation Not Started (No Criteria Passed Yet)**  
**Date:** `2026-12-06`

---

## 1. Purpose and Authority

This document defines the measurable, testable **Non-Functional Acceptance Criteria (NFRs)** for **Study Buddy**. It translates the quality, security, privacy, reliability, compatibility, and AI-governance obligations from:
- `project-reference/01_Original_Project_Proposal.md` (product vision)
- `project-reference/02_Final_Master_Development_Blueprint.md` (authoritative 21-phase plan & exit gates)
- `docs/REQUIREMENTS_TRACEABILITY.md` (v1.1, 101-requirement register)
- `docs/MVP_AND_FULL_COMPLETION_SCOPE.md` & `docs/BLUEPRINT_AMENDMENT_P00-T04-C.md` (approved Alternative C staged MVP)
- `docs/DECISIONS.md` (`ADR-001`–`ADR-009`) & `docs/DEVELOPMENT_CONVENTIONS.md`

**Important:** This document defines **future acceptance criteria**, not implemented functionality. No application code exists yet, and no criterion has passed.

---

## 2. Acceptance-Criteria Classification

Every criterion (`NFR-AC-01`–`NFR-AC-34`) carries:
- **Classification** (kept distinct from `Status`; a criterion preserves its source requirement IDs even when its primary classification is `Proposed Target` or `TBD`):
  - `Source Requirement`: Directly required by `01_Original_Project_Proposal.md` or `REQUIREMENTS_TRACEABILITY.md`.
  - `Derived Criterion`: Engineering test derived from `02_Final_Master_Development_Blueprint.md` to verify a requirement.
  - `Proposed Target`: Suggested measurable threshold awaiting Project Owner approval.
  - `TBD`: Cannot responsibly be set until implementation or integrated benchmarking provides evidence.
- **Status:** `Defined` (ready for implementation verification), `Proposed` (awaits Project Owner approval), or `TBD` (requires further evidence/decision).

---

## 3. Local Operation and Offline Behavior
- **`NFR-AC-01` (Local Hosting, `NFR-001`, `SEC-004`):** Frontend and backend run locally on `127.0.0.1` without requiring external cloud servers.
- **`NFR-AC-02` (Offline Operation, `NFR-002`, `NFR-005`):** After initial setup of whichever local AI runtime/model, language toolchains, and execution dependencies are eventually approved, core workflows (navigation, lectures, permanent chats, assessments, Coding Lab, profile, recommendations) operate with network disabled.
- **`NFR-AC-03` (No Silent Cloud Fallback, `AI-002`, `NFR-006`):** When local LLM is offline or missing, the app never calls an external AI API; it surfaces a clear unavailable state while keeping non-AI features usable.

## 4. Startup, Responsiveness and Resource Usage
*(Baseline: Windows 11 Home, Intel Core i7-13620H, `15.70 GiB` RAM, integrated Intel UHD Graphics; `qwen2.5-coder:7b` `Q4_K_M` used `~4.22 GiB` RAM delta leaving `1.01 GiB` free in Stage 1.)*
- **`NFR-AC-04` (Startup & Health Check, `NFR-001`):** *Proposed Target:* Local backend + UI start cleanly and pass `/api/v1/health` within `<= 15 s` (excluding cold LLM load).
- **`NFR-AC-05` (UI Navigation Responsiveness, `UX-001`):** *Proposed Target:* Non-AI route transitions and DB reads complete in `<= 500 ms` locally.
- **`NFR-AC-06` (LLM Streaming & Latency, `AI-006`, `NFR-007`):** *TBD:* Token generation speed (`~4.45–4.98 tok/s` observed in Stage 1) and cold-load (`18.27 s`) are **not** guaranteed; SSE streaming, cancellation, and bounded timeouts must be verified during integrated testing.
- **`NFR-AC-07` (Combined Memory Stability, `NFR-007`):** *TBD:* Integrated RAM usage with UI + backend + database + approved local AI runtime/model + execution worker running concurrently must be measured in Phase 5/8/11 without OS crashes or severe swapping.

## 5. Reliability and Error Handling
- **`NFR-AC-08` (AI Failure & Recovery, `AI-005`, `AI-006`):** Missing model, timeout, cancellation, and malformed JSON outputs produce structured recoverable errors without crashing or overwriting prior valid artifacts.
- **`NFR-AC-09` (Idempotent Learning Events, `INT-005`, `DATA-003`):** Retrying an identical submission/attempt (`idempotency_key`) does not create duplicate learning events.
- **`NFR-AC-10` (Missing Toolchain & Worker Failure, `FR-101`, `SEC-001`):** Missing compilers/interpreters or worker crashes return structured diagnostics rather than unhandled 500s. *(MVP verification covers C++ and Python; Java-specific verification applies in Phase 12.)*

## 6. Privacy and Data Protection
- **`NFR-AC-11` (Temporary Chat Non-Persistence, `DATA-005`, `DATA-006`):** Temporary chat transcripts never appear in the approved persistent storage/database system, permanent chat tables, diagnostic logs, analytics, or backups, and clear on session end/restart.
- **`NFR-AC-12` (Approved Temp-Chat Signals Only, `DATA-007`, `DATA-008`):** Only minimal, user-approved structured learning signals (with provenance) may persist from temporary chats.
- **`NFR-AC-13` (Secret & Config Hygiene, Blueprint §3.8, §7.10):** No `.env`, credentials, or user DB files are committed to Git or printed in logs.

## 7. Code Execution Security and Resource Constraints
*(Virtualization prerequisite `AMB-001` remains unresolved; Podman/Docker WSL2 is provisional and not yet installed.)*
- **`NFR-AC-14` (Out-of-Process Execution, `SEC-001`):** Student code never executes in-process in the main backend. *(MVP verification covers C++ and Python; Java applies in Phase 12.)*
- **`NFR-AC-15` (Network & Filesystem Isolation, `SEC-002`):** Execution worker runs with network disabled by default, least privilege, and access confined to a disposable per-run workspace (no host secrets/DB paths). *(MVP: C++/Python; Phase 12: Java.)*
- **`NFR-AC-16` (Limits, Process-Tree Kill & Cleanup, `SEC-003`):** Enforces compile/run timeouts, memory/CPU/PID limits, output byte caps, full process-tree kill on cancel/timeout, and temp artifact cleanup. *(MVP: C++/Python; Phase 12: Java.)*
- **`NFR-AC-17` (Threat-Model Honesty, Blueprint §3.8, `P00-T07`):** Documentation and tests accurately state what the selected boundary mitigates and do not claim absolute sandbox immunity.

## 8. Database Integrity, Backup and Recovery
- **`NFR-AC-18` (Migrations & Constraints, `DATA-002`):** Fresh DB init and schema upgrades pass via versioned migrations; foreign keys, `NOT NULL`, `UNIQUE`, and transactions are enforced.
- **`NFR-AC-19` (Coordinated Backup, `DATA-004`):** Backup pauses DB+workspace mutations, captures a consistent, recoverable database snapshot (using a mechanism appropriate to the approved database, e.g., `VACUUM INTO` if SQLite is approved) + workspace files + `manifest.json` (SHA-256 checksums, schema version), and validates the archive.
- **`NFR-AC-20` (Validated Restore & Rollback, `DATA-004`):** Restore extracts to staging, rejects path traversal (`..`/absolute paths), verifies checksums, performs database integrity and schema-compatibility validation for the approved persistence technology (e.g., `PRAGMA integrity_check` if SQLite is approved), verifies referenced files, and preserves a pre-restore safety copy on failure.

## 9. Accessibility and Usability
- **`NFR-AC-21` (Keyboard & Focus Baseline, `UX-001`):** Core navigation, forms, and buttons are keyboard-operable with visible focus indicators.
- **`NFR-AC-22` (Themes & States, `UX-002`, `UX-005`):** Dark and Light modes persist across restarts with readable contrast; loading, empty, error, offline, and no-model states render cleanly.
- **`NFR-AC-23` (Split-Workspace & Tabs, `UX-003`):** Split-window layouts and context-preserving tabs work without losing active work (Full Completion).

## 10. Compatibility and Portability
- **`NFR-AC-24` (Windows 11 & Local Browsers, `NFR-001`, `P00-T01`):** Runs on Windows 11 Home 64-bit and modern Chromium/Firefox/Edge browsers locally.
- **`NFR-AC-25` (Local Persistence, Configurable Paths & OneDrive Avoidance, `DATA-001`, `NFR-008`, `AMB-004`):** Permanent learning history, permanent topic conversations, and saved code/metadata are stored locally, survive normal application restarts, and are included in the coordinated backup/restore contract where applicable (while temporary chat transcripts remain excluded under `DATA-005`/`DATA-006`). Active DB defaults outside OneDrive (`%LOCALAPPDATA%\StudyBuddy` provisional); DB, workspace, and backup paths are configurable.
- **`NFR-AC-26` (Reproducible Dependencies & Pinned Digests, Blueprint §4 Phase 1 & `P00-T08`):** Lockfiles pin frontend/backend packages; Phase 8/12 container images pin immutable digests.

## 11. Maintainability, Testability and Observability
- **`NFR-AC-27` (Modular Boundaries, `NFR-004`):** UI never calls DB, LLM, or compiler directly; domain logic is decoupled from storage adapters (`NFR-003`).
- **`NFR-AC-28` (Automated Quality Gates, Blueprint §8):** Type-checking, linting, formatting, unit tests, integration tests, and regression suites run and pass before marking any task `Verified`.
- **`NFR-AC-29` (Privacy-Safe Logs, `DATA-005`, Blueprint §3.7, §3.9):** Diagnostic logs capture structured errors/timings without leaking temporary chat text or student secrets.

## 12. AI and Educational Quality
- **`NFR-AC-30` (Structured Validation & Versioning, `AI-004`, `AI-005`, `AI-008`):** AI outputs validate against schemas before saving/display; prompt/model provenance and content versions are recorded.
- **`NFR-AC-31` (Deterministic Authority, `AI-007`):** MCQs, exact output comparison, reference trace checks, and mastery rules use deterministic logic rather than LLM-only judgment.
- **`NFR-AC-32` (Uncertainty & Confirmed Diagnostics, `AI-009`, `AI-010`):** Conceptual evaluations communicate uncertainty; code analysis separates confirmed compiler/runtime diagnostics from AI-suspected issues.
- **`NFR-AC-33` (Explainable Multidimensional Profile, `INT-001`, `INT-003`, `INT-004`):** Profile tracks multiple skill dimensions (not one % score), accounts for sample count/recency, and links recommendations to evidence.
- **`NFR-AC-34` (Full Educational Quality Evaluation, `AI-003`, `ADR-004`):** *TBD:* 10-task educational quality evaluation (Stage 3 of `P00-T06`—a model-validation activity, not an implemented application feature) must be completed and reviewed before finalizing model selection.

## 13. Cross-Stage Summary
- **MVP (`NFR-AC-01`–`NFR-AC-10`, `NFR-AC-13`–`NFR-AC-22`, `NFR-AC-24`–`NFR-AC-31`, `NFR-AC-33`–`NFR-AC-34`):** Required for MVP safety, privacy, reliability, and core personalization loop.
- **Post-MVP (`NFR-AC-11`, `NFR-AC-12` in Phase 7; `NFR-AC-32` `AI-010` in Phase 13):** Activated with their owning Post-MVP phases.
- **Full Completion (`NFR-AC-23` in Phase 20):** Split-workspace integration and final release audit.

---

## 14. Verification Matrix

| Criterion ID | Quality Area | Classification | Acceptance Criterion (Summary) | Verification Method | Expected Evidence | Scope | Status |
|---|---|---|---|---|---|---|---|
| `NFR-AC-01` | Local/Offline | Source Requirement | Localhost-only app operation (`NFR-001`, `SEC-004`) | Startup + netstat/bind check | Server bound to `127.0.0.1` | MVP | Defined |
| `NFR-AC-02` | Local/Offline | Source Requirement | Offline core workflows after setup (`NFR-002`, `NFR-005`) | Network-disabled E2E test | Core flows pass offline | MVP | Defined |
| `NFR-AC-03` | Local/Offline | Source Requirement | No silent cloud AI fallback (`AI-002`, `NFR-006`) | Offline/stopped-approved-local-runtime test | Local error shown; 0 external calls | MVP | Defined |
| `NFR-AC-04` | Startup/Perf | Proposed Target | App startup + health `<= 15 s` (`NFR-001`) | Timed clean startup script | Health endpoint 200 in `<= 15 s` | MVP | Proposed |
| `NFR-AC-05` | Startup/Perf | Proposed Target | Non-AI UI/DB response `<= 500 ms` (`UX-001`) | Automated API/UI timing | p95 `<= 500 ms` locally | MVP | Proposed |
| `NFR-AC-06` | Startup/Perf | TBD | LLM streaming, timeout, cancel (`AI-006`, `NFR-007`) | Integration test vs. approved LLM | Clean SSE stream & cancel | MVP | TBD |
| `NFR-AC-07` | Startup/Perf | TBD | Combined RAM stability (`15.70 GiB`, `NFR-007`) | Integrated load/RAM monitor | No crash/OOM under workload | MVP | TBD |
| `NFR-AC-08` | Reliability | Derived Criterion | AI error/malformed JSON handling (`AI-005`, `AI-006`) | Fault-injection tests | Valid prior state preserved | MVP | Defined |
| `NFR-AC-09` | Reliability | Derived Criterion | Idempotent event recording (`INT-005`, `DATA-003`) | Duplicate-retry API test | Single DB record per key | MVP | Defined |
| `NFR-AC-10` | Reliability | Derived Criterion | Missing toolchain/worker failure (`FR-101`, `SEC-001`) | Negative integration test | Structured error returned | MVP (C++/Py); Phase 12 (Java) | Defined |
| `NFR-AC-11` | Privacy | Source Requirement | Temp chat non-persistence (`DATA-005`, `DATA-006`) | DB/log/restart inspection | 0 temp messages retained | Post-MVP | Defined |
| `NFR-AC-12` | Privacy | Source Requirement | Approved temp-chat signals only (`DATA-007`, `DATA-008`) | Confirmation flow + DB test | Minimal signal + provenance | Post-MVP | Defined |
| `NFR-AC-13` | Privacy | Derived Criterion | Secret & `.gitignore` hygiene (Blueprint §3.8, §7.10) | Repo & log scan | 0 secrets committed/logged | All Stages | Defined |
| `NFR-AC-14` | Security | Derived Criterion | Out-of-process code execution (`SEC-001`) | Architecture + process test | Worker boundary enforced | MVP (C++/Py); Phase 12 (Java) | Defined |
| `NFR-AC-15` | Security | Derived Criterion | No network + disposable workspace (`SEC-002`) | Host-access & net test | Access/network denied | MVP (C++/Py); Phase 12 (Java) | Defined |
| `NFR-AC-16` | Security | Derived Criterion | Timeouts, limits, tree kill, cleanup (`SEC-003`) | Infinite-loop/fork/OOM tests | Process killed; temp cleaned | MVP (C++/Py); Phase 12 (Java) | Defined |
| `NFR-AC-17` | Security | Derived Criterion | Honest threat-model documentation (Blueprint §3.8) | Doc & test review | Limitations documented | MVP | Defined |
| `NFR-AC-18` | Data/Recovery | Derived Criterion | Migrations, FKs, transactions (`DATA-002`) | Clean + upgrade + rollback tests | All constraints enforced | MVP | Defined |
| `NFR-AC-19` | Data/Recovery | Derived Criterion | Coordinated backup + manifest (`DATA-004`) | Live backup + archive inspect | Consistent DB snapshot + SHA-256 | MVP | Defined |
| `NFR-AC-20` | Data/Recovery | Derived Criterion | Validated restore + safety copy (`DATA-004`) | Corrupt/traversal/clean restore | Bad archives rejected; clean restore | MVP | Defined |
| `NFR-AC-21` | Accessibility | Derived Criterion | Keyboard nav & visible focus (`UX-001`) | Manual keyboard walkthrough | All core flows keyboard-usable | MVP | Defined |
| `NFR-AC-22` | Accessibility | Source Requirement | Dark/Light themes & UI states (`UX-002`, `UX-005`) | Restart + fault UI checks | Theme persists; states render | MVP | Defined |
| `NFR-AC-23` | Accessibility | Source Requirement | Split-workspace & context tabs (`UX-003`) | Phase 20 UI integration test | Context preserved across tabs | Full Completion | Defined |
| `NFR-AC-24` | Compatibility | Source Requirement | Win 11 Home & modern browsers (`NFR-001`) | Cross-browser smoke test | App works on Win 11 browsers | MVP | Defined |
| `NFR-AC-25` | Compatibility | Source Requirement | Local persistence (`DATA-001`), configurable paths outside OneDrive (`NFR-008`) | Path config + restart test | Permanent data survives; temp excluded | MVP | Defined |
| `NFR-AC-26` | Compatibility | Derived Criterion | Lockfiles & pinned image digests (Blueprint §4) | Build & containerfile audit | Lockfiles + digests present | All Stages | Defined |
| `NFR-AC-27` | Maintainability | Derived Criterion | Modular boundaries & `NFR-003` (`NFR-004`) | Code/import boundary review | UI decoupled from DB/LLM | All Stages | Defined |
| `NFR-AC-28` | Maintainability | Derived Criterion | Lint, typecheck, unit/int/E2E (Blueprint §8) | CI/local test runner output | All applicable checks pass | All Stages | Defined |
| `NFR-AC-29` | Maintainability | Derived Criterion | Privacy-safe diagnostic logs (`DATA-005`, Blueprint §3.7) | Log inspection after runs | No temp text/secrets logged | All Stages | Defined |
| `NFR-AC-30` | AI Quality | Derived Criterion | Schema validation & provenance (`AI-004`, `AI-005`, `AI-008`) | Malformed AI + DB check | Model/prompt version stored | MVP | Defined |
| `NFR-AC-31` | AI Quality | Derived Criterion | Deterministic marking/mastery (`AI-007`) | Unit tests on scorer/engine | Deterministic rules govern | MVP | Defined |
| `NFR-AC-32` | AI Quality | Derived Criterion | Uncertainty (`AI-009` MVP) & diagnostics (`AI-010` Post-MVP) | Assessment + analyzer tests | Diagnostics separated | MVP / Post-MVP | Defined |
| `NFR-AC-33` | AI Quality | Derived Criterion | Multidimensional explainable profile (`INT-001`, `INT-003`–`004`) | Profile projection unit tests | Dimensions + evidence cited | MVP | Defined |
| `NFR-AC-34` | AI Quality | TBD | 10-task educational quality eval (`AI-003`, `ADR-004`) | Stage 3 model-validation review | Quality report recorded | MVP | TBD |

### Summary Totals (34 Unique Criteria)
- **By Classification:** `Source Requirement`: `9` | `Derived Criterion`: `20` | `Proposed Target`: `2` | `TBD`: `3` (**Total = `34`**)
- **By Status:** `Defined`: `29` | `Proposed`: `2` | `TBD`: `3` (**Total = `34`**)

---

## 15. Open Questions and Approval Decisions

1. **Proposed Thresholds Awaiting Approval:** `NFR-AC-04` (`<= 15 s` startup) and `NFR-AC-05` (`<= 500 ms` UI/DB response).
2. **Criteria Requiring Real Benchmarks:** `NFR-AC-06` (LLM streaming/latency), `NFR-AC-07` (combined `15.70 GiB` RAM stability), and `NFR-AC-34` (10-task educational quality evaluation).
3. **Criteria Dependent on Pending Decisions:** `ADR-002`–`ADR-008` formal approval, `AMB-001` (Phase 8 virtualization/isolation), and `AMB-003` (Phase 1 backend Python distribution).

---

## 16. Phase 0 Exit-Gate Contribution

This document completes **Phase 0, Activity 10** by establishing testable, project-wide non-functional acceptance criteria aligned with `docs/DECISIONS.md` and `docs/MVP_AND_FULL_COMPLETION_SCOPE.md`. **Phase 0 is not declared complete automatically**; the Project Owner and architect must review the complete Phase 0 evidence and resolve open `Proposed` / `TBD` items before authorizing Phase 1.
