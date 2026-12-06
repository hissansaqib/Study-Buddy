# Study Buddy — Development Conventions

**Document ID:** `docs/DEVELOPMENT_CONVENTIONS.md`  
**Phase / Activity:** Phase 0, Activity 9 (`P00-T10`)  
**Status:** **Baseline Conventions — Implementation Not Started**  
**Date:** `2026-12-06`

---

## 1. Repository & Folder Organization Principles
- **Top-Level Structure (Phase 1+):** Separate `frontend/`, `backend/`, `worker/` (isolated execution adapter/images), `docs/`, and immutable `project-reference/`.
- **Backend Modularity (`NFR-004`):** Organize backend by domain module (e.g., `curriculum/`, `tutor/`, `chat/`, `assessments/`, `coding/`, `events/`, `profile/`, `personalization/`, `ai/`, `storage/`) with explicit `router` → `service` → `repository` layers.

## 2. Naming Conventions
- **Files & Directories:** `snake_case` for Python modules/files; `PascalCase` for React components (`.tsx`), `camelCase` for TS utilities/hooks (`.ts`); `kebab-case` for URL routes and CSS/asset files.
- **Identifiers:** `PascalCase` for classes/types/interfaces; `camelCase` for TS variables/functions; `snake_case` for Python variables/functions/DB tables/columns; `UPPER_SNAKE_CASE` for constants and env vars.
- **Stable IDs:** Use UUIDv4/ULIDs or stable canonical slugs for curriculum/concept IDs (`INT-002`), learning events (`INT-005`), and content versions (`AI-008`).

## 3. Language Coding Expectations
- **TypeScript (Frontend):** Strict mode (`strict: true`), no `any` without justification, explicit API response types, React functional components with hooks, local asset imports only (`NFR-005`).
- **Python (Backend):** Type hints on all public functions/schemas, Pydantic v2 models for API and LLM structured outputs (`AI-005`), `async`/`await` for I/O-bound AI/worker calls, explicit error handling.
- **Java (Phase 12+):** Standard `javac`/`java` package conventions behind the shared `CodeExecutionAdapter` contract (`FR-003`).

## 4. Backend / Domain Boundaries & Dependency Direction
- **Strict Dependency Direction:** `UI → Backend API → Domain Services → Repositories / Adapters (DB, Local LLM, Execution Worker)`.
- **Prohibitions:** UI components must never query SQLite, invoke Ollama, or spawn compilers directly (`NFR-004`). Domain services must not hardcode single-machine storage paths (`NFR-003`).

## 5. API Contracts, Validation & Structured Error Handling
- Versioned local REST/SSE endpoints under `/api/v1/...` bound to `127.0.0.1` (`SEC-004`).
- Validate all inputs and LLM outputs with strict schemas (`AI-005`).
- Return structured JSON errors (`code`, `message`, `details`, `recoverable`)—never raw stack traces to the UI.
- Enforce bounded timeouts, cancellation, and no-cloud-fallback errors (`AI-002`, `AI-006`, `NFR-006`).

## 6. Database Migrations & Transactions
- All schema changes must use versioned migrations (`DATA-002`); never rely on `create_all` in production/upgrades.
- Enforce foreign keys, `NOT NULL`, and `UNIQUE` constraints explicitly; avoid accidental cascade deletes.
- Wrap multi-record logical actions in explicit database transactions (`DATA-002`).

## 7. Learning-Event Identity, Provenance & Schema Versioning
- Every learning event/attempt (`INT-005`) must include: `event_id`, `idempotency_key`, `schema_version`, `event_type`, `source_module`, `student_id`, `concept_id`, `topic_id`, `language`, `content_version_id`, `skill_dimension`, `occurred_at`, and `recorded_at`.
- **Immutability (`DATA-003`):** Source attempts are append-only/immutable; profile projections are derived and recomputable.

## 8. Logging, Privacy & Temporary-Chat Restrictions
- **Zero Transcript Leakage (`DATA-005`):** Never log temporary chat message bodies, raw prompts containing temporary chat text, or sensitive student code in diagnostic logs or crash traces.
- **Signal Extraction (`DATA-007`, `DATA-008`):** Only minimal, user-approved structured learning signals may persist from temporary chats, with explicit provenance.

## 9. Configuration & Secret Handling
- All configurable paths (DB, workspaces, backups, `OLLAMA_MODELS`) must be externalized (`NFR-008`).
- Never commit `.env` files, credentials, or local user data to Git. Localhost-only binding and strict local CORS (`SEC-004`).

## 10. Testing Levels & Verification Evidence
Per Blueprint §8, a task is **Verified** only when applicable tests are run and observed passing:
- **Unit:** Domain rules, validators, parsers, mastery/recommendation logic.
- **Integration:** Repositories, migrations, backup/restore, `AI-001` adapter, `SEC-001` execution worker.
- **UI / Manual Smoke:** Real user flow, loading/empty/error/offline/no-model states (`UX-005`), restart persistence.
- **Regression:** Re-run affected existing suites after changes.

## 11. Documentation Update Expectations
- Follow Blueprint §7.10: append to `docs/IMPLEMENTATION_LOG.md` after every verified task; update `FEATURE_STATUS.md`, `ARCHITECTURE.md`, `DATA_MODEL.md`, `TESTING.md`, `DECISIONS.md`, or `README.md` only when their owned facts change. Never edit `project-reference/`.

## 12. Git Checkpoints & Commits (Once Initialized in Phase 1)
- Small, task-scoped commits referencing task IDs (e.g., `P01-T01: ...`).
- Never commit `node_modules/`, `.venv/`, build outputs, active `.db`/`.db-wal`/`.db-shm` files, or model weights.

## 13. Dependency & Version-Pinning Expectations
- Pin exact dependency versions via lockfiles (`package-lock.json`, `requirements.lock` / `uv.lock` / `poetry.lock`).
- Pin container base images by **immutable digest** in Phase 8/12 (`P00-T08`), updating deliberately via documented changes.

## 14. Accessibility & Offline-First Expectations
- **Offline-First (`NFR-002`, `NFR-005`):** Bundle all fonts, icons, scripts, and styles locally; zero runtime CDN calls.
- **Accessibility (`UX-001`, `UX-002`):** Keyboard-navigable controls, semantic landmarks, sufficient contrast in both Dark and Light modes, and screen-reader-friendly labels.
