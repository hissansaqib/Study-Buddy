# Study Buddy — Implementation Log

Chronological, append-only record of implementation tasks.

---

## `2026-12-06` — `P01-T01`: Initialize Study Buddy Application Foundation
- **Commit:** `b7f438f`
- **Summary:** Installed standard Windows CPython `3.12.10`; created external `venv` at `%LOCALAPPDATA%\StudyBuddy\venv`; scaffolded `frontend/` (React + TS + Vite) and `backend/` (FastAPI + SQLAlchemy + Alembic targeting `%LOCALAPPDATA%\StudyBuddy\data\study_buddy.db`); added `.gitignore`, `.env.example`, `README.md`.
- **Reported Checks:** `npm run build` passed; `alembic current` connected to SQLite; live `GET /api/health` and `GET http://127.0.0.1:5173` returned HTTP 200. *(Note: Independent review of local diffs has not yet occurred.)*

## `2026-12-06` — `P01-T03`: Establish Development Standards and Documentation
- **Commit:** `9c15444`
- **Summary:** Created `AGENTS.md`, `docs/ARCHITECTURE.md`, `docs/FEATURE_STATUS.md`, `docs/IMPLEMENTATION_LOG.md`, and `docs/TESTING.md`.
- **Checks:** `npm run build` passed; `npm test` (`2/2`) passed; `GET /api/health` returned `ok`.

## `2026-12-06` — `P01-T04`: Complete Shared UI States and Shell Verification
- **Commit:** `79cb5a8`
- **Summary:** Added reusable `StatusState` component (`frontend/src/components/StatusState.tsx`) and `healthState.ts` (`loading`, `empty`, `error`, `not-found`, `offline` with retry action); wired into `App.tsx`; added `healthState` unit test in `shell.test.ts`.
- **Checks:** `npm run build`, `npm test` (`3/3`), and backend `GET /api/health` passed.

## `2026-12-06` — `P01-T05`: Final Phase 1 Integration Verification and Exit Gate
- **Commit:** `04106c9`
- **Verdict:** **CONDITIONAL** (interactive browser verification could not run: Chrome `DevToolsActivePort` not found / remote debugging not enabled).
- **Checks:** `npm run build` (`3.16s`), `npm test` (`3/3` passing), and live backend/frontend startup (`127.0.0.1:8000`, `127.0.0.1:5173`) passed.

## `2026-12-06` — `P01-T06`: Close Phase 1 After Manual Verification
- **Commit:** `b547e82`
- **Verdict:** **PASS** — Phase 1 closed.
- **Verification:** Owner-verified manual browser checks (`2026-12-06`) confirmed all 10 routes, sidebar navigation/active highlighting, direct navigation/refresh, 404 + Dashboard return, Dark/Light theme persistence, `<768px` responsive layout, and backend online/offline/retry states. Automated `npm run build` and `npm test` (`3/3`) remain passing.

## `2026-12-06` — `P02-T02`: Implement SQLite Infrastructure, MVP Models & Initial Migration
- **Commit:** `2388c4e`
- **Summary:** Added SQLite `PRAGMA journal_mode=WAL`, `PRAGMA foreign_keys=ON`, `PRAGMA busy_timeout=5000`, and `get_db()` transaction dependency (`backend/app/db/session.py`); created `Student` and `StudentSettings` models (`backend/app/models/student.py`) and initial Alembic migration `0001_initial` (`backend/alembic/versions/0001_initial.py`).
- **Checks:** `unittest discover -s tests -v` (`3/3` passing on temporary SQLite DB: pragmas, CRUD/FK/unique/`ON DELETE RESTRICT`, and Alembic `upgrade`/`downgrade`/`re-upgrade`). Real user DB untouched.

## `2026-12-06` — `P02-T03`: Implement Student Identity and Settings API
- **Commit:** `2440e90`
- **Summary:** Added Pydantic schemas (`backend/app/schemas/student.py`), repository (`backend/app/repositories/student_repo.py`), and FastAPI routers (`GET/POST/PATCH /api/student`, `GET/PATCH /api/settings`) registered in `backend/app/main.py`.
- **Checks:** `unittest discover -s tests -v` (`6/6` passing on temporary SQLite DB: 404 on missing student, 201 create + 409 duplicate, 200 GET/PATCH, default settings, partial updates, 422 enum rejection). Real user DB untouched.

## `2026-12-06` — `P02-T04`: Integrate Frontend with Student Identity and Persistent Settings
- **Commit:** `4360842`
- **Summary:** Created typed API client (`frontend/src/api/client.ts`) with in-flight deduplication for `ensureLocalStudentAndSettings()`; added `SettingsPage.tsx` and `resolveTheme()` (`frontend/src/theme.ts`); wired startup initialization and settings persistence into `App.tsx`.
- **Checks:** `npm run build` (`2.71s`), `npm test` (`6/6` passing), and backend `unittest discover -s tests -v` (`6/6` passing on temporary SQLite DB). Real user DB untouched.

## `2026-12-06` — `P02-T05`: Centralize Configurable Local Storage Paths
- **Commit:** `46aab9b` (verified `ee5df8a`)
- **Summary:** Created `backend/app/storage_paths.py` (`resolve_storage_paths`, `ensure_db_parent_dir`, `StoragePathError`) resolving `data_root`, `db_path`, `generated_content_dir`, `code_dir`, and `database_url`; wired `backend/app/config.py` and `backend/alembic/env.py`.
- **Checks:** `unittest discover -s tests -v` (`14/14` passing). Real user DB untouched.

## `2026-12-06` — `P02-T06`: Standardize Transaction Boundaries & DB Error Handling
- **Commit:** `c0eb75a`
- **Summary:** Added `transaction_scope(db)` in `backend/app/db/session.py`, standardized `student_repo.py` writes to commit once per logical operation, and added a global `SQLAlchemyError` handler in `backend/app/main.py` returning HTTP 500 without leaking internal SQL/paths.
- **Checks:** `unittest discover -s tests -v` (`17/17` passing: `3` transaction/rollback tests + `8` storage-path + `3` DB foundation + `3` API tests). Real user DB untouched.

## `2026-12-06` — `P02-T07`: Implement Local Data Backup and Export
- **Commit:** `b518d4d` (verified `d81daa0`)
- **Summary:** Created `backend/app/services/backup_service.py` (`VACUUM INTO` snapshot, `PRAGMA integrity_check`, `manifest.json` v1 with SHA-256 checksums, managed-asset collection, concurrency lock, atomic no-clobber `os.link`) and `POST /api/backup` (`backend/app/api/backup.py`).
- **Checks:** `unittest discover -s tests -v` (`22` passed, `1` skipped). Real user DB untouched.

## `2026-12-06` — `P02-T08`: Implement Safe Local Backup Restore
- **Summary:** Created `backend/app/services/restore_service.py` (`restore_backup`) validating ZIP structure, `manifest.json` v1, sizes/SHA-256 checksums, path-traversal/duplicate/sidecar exclusions, `PRAGMA integrity_check`, `PRAGMA foreign_key_check`, and `alembic_version` in a sibling staging directory before atomic `os.replace` into a new destination (never overwriting or auto-activating active DB).
- **Checks:** `unittest discover -s tests -v` (`28` passed, `1` skipped: `6` new restore tests + `22` existing). Real user DB untouched.

### P02-T09 — Verify Fresh Initialization, Migration Upgrade and Recovery
- **Status**: Complete
- **Changes**:
  - Added `backend/tests/test_db_lifecycle.py` covering fresh `alembic upgrade head` initialization, idempotent re-upgrade, baseline upgrade record preservation, missing/invalid/corrupt database handling (non-destructive, sanitized 500 responses), and clean-destination recovery.
  - Extended `backend/tests/test_restore.py` (`test_07_reject_missing_db_payload_size_mismatch_and_cleanup_staging`) for missing DB payload, manifest size mismatch, and staging directory cleanup on failure.
  - Updated `docs/TESTING.md` and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `python -m unittest discover -s tests -v` (from `backend/`): `Ran 34 tests in 3.330s — OK (skipped=1)` (`test_symlink_in_managed_assets_is_rejected` skipped on Windows without elevated/Developer Mode symlink privilege).
  - Real user database (`%LOCALAPPDATA%\StudyBuddy\data\study_buddy.db`) untouched.

### P02-T10 — Phase 2 Final Exit-Gate Verification
- **Status**: Complete (Phase 2 Exit Gate: PASS)
- **Changes**:
  - Added `backend/tests/test_phase2_exit_gate.py` verifying:
    - Student & non-default settings persistence across separate `uvicorn` backend process restarts.
    - Sanitized HTTP 500 `{"detail": "Internal database error."}` response on corrupt database over actual HTTP.
  - Updated `docs/TESTING.md` and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `python -m unittest discover -s tests -v` (from `backend/`): `Ran 36 tests in 7.317s — OK (skipped=1)` (`test_symlink_in_managed_assets_is_rejected` skipped on Windows without elevated/Developer Mode symlink privilege).
  - Real user database (`%LOCALAPPDATA%\StudyBuddy\data\study_buddy.db`) untouched.

### P03-T01 — Define the Curriculum Hierarchy
- **Status**: Complete
- **Changes**:
  - Created `docs/CURRICULUM_DESIGN.md` defining `Subject`, `ProgrammingLanguage` (`cpp`, `python`), `Topic` (with optional `language_id` for language-neutral topics vs. language-specific variants), and `Subtopic`, along with stable `id`/`slug` identity, `sort_order`, uniqueness rules, architectural boundaries, and unresolved decisions.
  - Updated `docs/FEATURE_STATUS.md` and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Design-only task; no database tables, migrations, APIs, or UI pages created.

### P03-T02 — Define Language-Neutral Concepts
- **Status**: Complete
- **Changes**:
  - Updated `docs/CURRICULUM_DESIGN.md` with Section 6 defining the language-neutral `Concept` model, immutable `id`/`slug` identity, `N:M` topic/subtopic mapping, explicit cross-language mapping rules and exceptions, separation of conceptual vs. syntax vs. implementation evidence, and unresolved decisions.
  - Updated `docs/FEATURE_STATUS.md` and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Design-only task; consistent with P03-T01; no database tables, migrations, APIs, or seed data created.

### P03-T03 — Link Language-Specific Topics to Shared Concepts
- **Status**: Complete
- **Changes**:
  - Updated `docs/CURRICULUM_DESIGN.md` with Section 7 defining `Topic`-level `N:M` `Concept ↔ Topic` mapping granularity, cardinality, semantics, 5 representative examples, integrity/lifecycle rules, learning-evidence separation, and resolution of T02 open decision #2.
  - Updated `docs/FEATURE_STATUS.md` and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Design-only task; consistent with P03-T01 and P03-T02; no database models, migrations, APIs, UI, or seed data created.

### P03-T04 — Define Learning Objectives and Prerequisites
- **Status**: Complete
- **Changes**:
  - Updated `docs/CURRICULUM_DESIGN.md` with Section 8 defining `LearningObjective` (`Topic (1) ──< LearningObjective (N)`, `objective_kind`, optional `concept_id`, soft-archival), `Topic → Topic` prerequisites (`mandatory` | `advisory`, cross-language rules, free exploration), validation rules (missing/self/duplicate/archived/cross-language/cycle detection), and representative examples.
  - Updated `docs/FEATURE_STATUS.md` and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Design-only task; consistent with P03-T01 through P03-T03; no database models, migrations, APIs, UI, or seed data created.

### P03-T05 — Define Learning Levels and Curriculum Sequencing
- **Status**: Complete
- **Changes**:
  - Updated `docs/CURRICULUM_DESIGN.md` with Section 9 defining `difficulty_level` (`beginner`, `intermediate`, `advanced`), `sort_order` recommended presentation sequencing, non-blocking free exploration, maintenance rules, and representative examples (resolving P03-T01 open decision #3).
  - Updated `docs/FEATURE_STATUS.md` and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Design-only task; consistent with P03-T01 through P03-T04; no database models, migrations, APIs, UI, or seed data created.

### P03-T06 — Define Educational Content Types
- **Status**: Complete
- **Changes**:
  - Updated `docs/CURRICULUM_DESIGN.md` with Section 10 defining the 9 core educational content types (lecture sections, examples, syntax references, code demonstrations, summaries, common mistakes, question items, rubrics, revision assets), language-neutral vs. language-specific rules, ordering/reuse, representative examples, MVP alignment, and open decisions.
  - Updated `docs/FEATURE_STATUS.md` and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Design-only task; consistent with P03-T01 through P03-T05; no database models, migrations, APIs, UI, or seed data created.

### P03-T07 — Define Content Identity, Versioning, Status and Provenance
- **Status**: Complete
- **Changes**:
  - Updated `docs/CURRICULUM_DESIGN.md` with Section 11 defining `ContentItem` vs. `ContentVersion`, sequential immutable versioning, lifecycle states (`draft`, `pending_review`, `published`, `rejected`, `superseded`, `archived`), minimal provenance (`source_type`, `creator_type`, `review_decision`, optional `model_identifier` / `derived_from_version_id`), and representative examples.
  - Updated `docs/FEATURE_STATUS.md` and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Design-only task; consistent with P03-T01 through P03-T06; no database models, migrations, APIs, UI, or seed data created.

### P03-T08 — Define Canonical, Curated and Personalized/Generated Content
- **Status**: Complete
- **Changes**:
  - Updated `docs/CURRICULUM_DESIGN.md` with Section 12 separating `content_role` (`canonical` | `personalized`) from `source_type` provenance, defining canonical eligibility, student-scoped personalized derivation/staleness, deterministic selection/fallback order, representative examples, and MVP vs. later scope.
  - Updated `docs/FEATURE_STATUS.md` and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Design-only task; consistent with P03-T01 through P03-T07; no database models, migrations, APIs, UI, or seed data created.

### P03-T09 — Define Content Generation and Validation Lifecycle
- **Status**: Complete
- **Changes**:
  - Updated `docs/CURRICULUM_DESIGN.md` with Section 13 defining lifecycle stages and transitions, structural vs. educational validation, approval rules by origin/role, failure/correction/supersession behavior, auditability, representative examples, and MVP vs. future scope.
  - Updated `docs/FEATURE_STATUS.md` and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Design-only task; consistent with P03-T01 through P03-T08; no database models, migrations, APIs, UI, or seed data created.

### P03-T10 — Seed a Small Representative C++ and Python Curriculum
- **Status**: Complete
- **Changes**:
  - Created `backend/app/models/curriculum.py` (10 tables: `subjects`, `programming_languages`, `topics`, `subtopics`, `concepts`, `topic_concepts`, `learning_objectives`, `topic_prerequisites`, `content_items`, `content_versions`) and registered them in `backend/app/models/__init__.py`.
  - Generated Alembic migration `backend/alembic/versions/0002_curriculum_add_curriculum_schema.py`.
  - Created `backend/app/services/curriculum_seed.py` (`seed_representative_curriculum`) idempotently seeding `programming-fundamentals`, `cpp` & `python`, 7 topics (including language-neutral `problem-decomposition` and unmapped `python-list-comprehensions`), 7 subtopics, 3 concepts (5 mappings), 3 learning objectives, 4 prerequisites, and 7 published canonical curated content items/versions.
  - Added `backend/tests/test_curriculum_seed.py` and updated `backend/tests/test_db_lifecycle.py` for `0002_curriculum` head.
  - Updated `docs/FEATURE_STATUS.md` and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `python -m unittest discover -s tests -v` (from `backend/`): `Ran 39 tests in 9.957s — OK (skipped=1)` (`test_symlink_in_managed_assets_is_rejected` skipped on Windows without elevated/Developer Mode symlink privilege).
  - Real user database (`%LOCALAPPDATA%\StudyBuddy\data\study_buddy.db`) untouched.

### P03-T11 — Implement Curriculum Browsing and Topic Selection
- **Status**: Complete
- **Changes**:
  - Backend: Created `backend/app/schemas/curriculum.py` and `backend/app/api/curriculum.py` (`GET /api/curriculum/subjects`, `GET /api/curriculum/languages`, `GET /api/curriculum/topics`, `GET /api/curriculum/topics/{topic_slug}`), filtering to active records and eligible `published` `canonical` content only; registered in `backend/app/main.py`.
  - Frontend: Added curriculum API helpers in `frontend/src/api/client.ts`, `/topics/:slug` route matching in `frontend/src/routes.ts`, `frontend/src/components/TopicsPage.tsx`, and wired `/topics` in `frontend/src/App.tsx`.
  - Tests: Added `backend/tests/test_curriculum_api.py`.
  - Docs: Updated `docs/FEATURE_STATUS.md` and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Backend: `python -m unittest discover -s tests -v` (from `backend/`): `Ran 43 tests in 26.597s — OK (skipped=1)` (`42` passed, `1` skipped).
  - Frontend: `npm test` (`6/6` passed) and `npm run build` (`tsc -b && vite build` succeeded).

### P03-T12 — Implement Topic Completion and Learning-Path Navigation Foundations
- **Status**: Complete
- **Changes**:
  - Backend: Added `TopicCompletion` (`topic_completions`) in `backend/app/models/curriculum.py`, Alembic migration `0003_topic_completion_add_topic_completions_table.py`, and `GET /api/curriculum/progress`, `POST /api/curriculum/topics/{topic_slug}/complete`, `DELETE /api/curriculum/topics/{topic_slug}/complete` in `backend/app/api/curriculum.py` & `backend/app/schemas/curriculum.py`. Topic completion is student-declared progress only (distinct from evidence-based mastery).
  - Frontend: Added completion API helpers in `frontend/src/api/client.ts`, `getLearningPathContext` in `frontend/src/learningPath.ts`, and completion badges, toggle control, unmet-prerequisite notice, and Previous/Next learning-path navigation in `frontend/src/components/TopicsPage.tsx`.
  - Tests: Added `backend/tests/test_topic_completion.py`, updated `backend/tests/test_db_lifecycle.py` for `0003_topic_completion`, and added learning-path boundary tests in `frontend/src/shell.test.ts`.
  - Docs: Updated `docs/FEATURE_STATUS.md` and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Backend: `python -m unittest discover -s tests -v` (from `backend/`): `Ran 44 tests in 32.534s — OK (skipped=1)` (`43` passed, `1` skipped).
  - Frontend: `npm test` (`7/7` passed) and `npm run build` (`tsc -b && vite build` succeeded in `3.08s`).

### P03-T13 — Implement Repeatable Curriculum Seed and Import Mechanism
- **Status**: Complete
- **Changes**:
  - Created `backend/app/schemas/curriculum_import.py` (`CurriculumImportPackage` JSON schema, `format_version=1`), `backend/app/services/curriculum_import.py` (`validate_curriculum_package`, `import_curriculum` with `--dry-run`, DFS cycle detection, cross-language & unapproved-AI checks, immutable `ContentVersion` protection), and `backend/app/cli/import_curriculum.py`.
  - Added `backend/tests/test_curriculum_import.py`.
  - Updated `docs/FEATURE_STATUS.md` and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Backend: `python -m unittest discover -s tests -v` (from `backend/`): `Ran 48 tests in ... — OK (skipped=1)`.

### P04-T01 — Define the Common Learning Event and Attempt Contract
- **Status**: Complete
- **Changes**:
  - Created `docs/LEARNING_EVENT_CONTRACT.md` defining the common event/attempt envelope, 10-type initial event taxonomy, skill-dimension semantics, `(student_id, idempotency_key)` idempotency & UTC timestamp rules, and temporary-chat privacy boundaries.
  - Updated `docs/FEATURE_STATUS.md` and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Contract/design-only task; no database models, migrations, APIs, or runtime event producers added.

### P04-T02 — Define Typed Event Details for Each Learning Activity
- **Status**: Complete
- **Changes**:
  - Updated `docs/LEARNING_EVENT_CONTRACT.md` with Section 6 (typed `details` schemas for all 10 event types with size/privacy bounds) and Section 7 (shared validation, fact vs. deterministic vs. AI evaluation semantics, and uncertainty representation).
  - Updated `docs/FEATURE_STATUS.md` and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Contract/design-only task; no database models, migrations, APIs, or runtime code added.

### P04-T03 — Define Event Identity, Idempotency, Schema Versioning and Timestamp Rules
- **Status**: Complete
- **Changes**:
  - Updated `docs/LEARNING_EVENT_CONTRACT.md` with Section 8 finalizing backend-generated UUIDv4 `event_id`, `(student_id, idempotency_key)` canonical SHA-256 payload equivalence & concurrency handling, immutable `schema_version` with read-time adapters, and UTC `occurred_at`/`recorded_at` validation & `(occurred_at, recorded_at, event_id)` tie-breaking.
  - Updated `docs/FEATURE_STATUS.md` and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Contract/design-only task; no runtime code, database models, migrations, or APIs added.

### P04-T04 — Define Evidence-to-Curriculum References
- **Status**: Complete
- **Changes**:
  - Updated `docs/LEARNING_EVENT_CONTRACT.md` with Section 9 defining required/conditional/optional curriculum references, `ON DELETE RESTRICT` historical immutability, valid/invalid reference combinations, and explicit evidence-attribution boundaries.
  - Updated `docs/FEATURE_STATUS.md` and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Contract/design-only task; no runtime code, database models, migrations, or APIs added.

### P04-T05 — Define Skill Dimensions and Evidence Attribution
- **Status**: Complete
- **Changes**:
  - Updated `docs/LEARNING_EVENT_CONTRACT.md` with Section 10 defining 8 stable skill dimensions, primary/secondary attribution for all 10 event types, strict cross-language boundaries, and evidence-quality/confidence rules.
  - Updated `docs/FEATURE_STATUS.md` and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Contract/design-only task; no runtime code, database models, migrations, or APIs added.

### P04-T06 — Separate Immutable Source Attempts from Derived Evidence
- **Status**: Complete
- **Changes**:
  - Updated `docs/LEARNING_EVENT_CONTRACT.md` with Section 11 separating immutable source events from `DerivedEvidence` records and `LearningProfile` projections, defining versioned/retry-safe reprocessing, supersession, and atomic source-persistence boundaries.
  - Updated `docs/FEATURE_STATUS.md` and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Contract/design-only task; no runtime code, database models, migrations, or APIs added.

### P04-T07 — Design the Central Learning Event Recording and Query Service
- **Status**: Complete
- **Changes**:
  - Updated `docs/LEARNING_EVENT_CONTRACT.md` with Section 12 defining service/repository/API boundaries, the 7-step recording workflow (`created`/`replayed`/`conflict`/error taxonomy), `transaction_scope(db)` & `IntegrityError` race handling, and student-scoped paginated query interfaces.
  - Updated `docs/FEATURE_STATUS.md` and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Contract/design-only task; no runtime code, database models, migrations, or APIs added.

### P04-T08 — Define Transaction Boundaries and Retry Behavior
- **Status**: Complete
- **Changes**:
  - Updated `docs/LEARNING_EVENT_CONTRACT.md` with Section 13 defining `get_db()`/`transaction_scope(db)` ownership, verified `IntegrityError` race resolution, retryable vs. non-retryable errors, retry-safe derived-evidence states, and crash/restart/backup recovery.
  - Updated `docs/FEATURE_STATUS.md` and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Contract/design-only task; no runtime code, database models, migrations, or APIs added.

### P04-T09 — Define Privacy and Data-Minimization Rules for Learning Events
- **Status**: Complete
- **Changes**:
  - Updated `docs/LEARNING_EVENT_CONTRACT.md` with Section 14 defining permitted vs. prohibited data categories, temporary-chat non-persistence & approval rules, bounded code/output/log/backup rules, and open retention/deletion policy decisions.
  - Updated `docs/FEATURE_STATUS.md` and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Contract/design-only task; no runtime code, database models, migrations, or APIs added.

### P04-T10 — Implement and Verify Representative Learning Event Recording and Retrieval
- **Status**: Complete (Phase 4 Exit Gate: PASS)
- **Changes**:
  - Added `LearningEvent` (`learning_events`) in `backend/app/models/learning_event.py` + Alembic migration `0004_learning_events_add_learning_events_table.py`.
  - Added `backend/app/schemas/learning_event.py`, `backend/app/services/learning_event_service.py`, and `backend/app/api/learning_events.py` (`POST /api/learning-events`, `GET /api/learning-events`), registered in `backend/app/main.py`.
  - Added `backend/tests/test_learning_events.py` covering all 10 canonical event types, idempotent replay (`200`), payload conflict (`409`), concurrent duplicate submissions, temporary-chat privacy & size rejections (`422`), and restart persistence across separate `uvicorn` processes.
  - Updated `backend/tests/test_db_lifecycle.py` for `0004_learning_events` head, `docs/FEATURE_STATUS.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Backend: `python -m unittest discover -s tests -v` (from `backend/`): `Ran 49 tests in ... — OK (skipped=1)`.
  - Frontend: `npm test` (`7/7` passed) and `npm run build` (`tsc -b && vite build` succeeded).

### P05-T01 — Implement the Backend-Owned Local LLM Provider Adapter
- **Status**: Complete
- **Changes**:
  - Added `ollama_base_url` (`http://127.0.0.1:11434`), `ollama_model` (`qwen2.5-coder:7b`), and `ollama_timeout_seconds` (`30.0`) to `backend/app/config.py` (`STUDY_BUDDY_*`).
  - Created `backend/app/services/llm_provider.py` defining `LLMProvider`, `LLMRequest`, `LLMResponse`, sanitized error hierarchy (`LLMConnectionError`, `LLMTimeoutError`, `LLMModelUnavailableError`, `LLMMalformedResponseError`), and `OllamaProvider` (localhost-only, no cloud fallback).
  - Added `backend/tests/test_llm_provider.py` and updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `python -m unittest tests.test_llm_provider -v` (from `backend/`): `Ran 5 tests — OK`.

### P05-T02 — Implement LLM Runtime Configuration and Availability Status
- **Status**: Complete
- **Changes**:
  - Extended `backend/app/services/llm_provider.py` with `LLMAvailabilityStatus`, `_normalize_model_name()` (`:latest` tag handling), and `OllamaProvider.check_status()` (`ready` | `model_missing` | `runtime_unavailable` | `status_error`) using `GET /api/tags` without pulling models or triggering generation.
  - Added read-only `GET /api/ai/status` in `backend/app/api/ai.py` and registered it in `backend/app/main.py`.
  - Extended `backend/tests/test_llm_provider.py` and updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `python -m unittest tests.test_llm_provider -v` (from `backend/`): `Ran 7 tests — OK`.

### P05-T03 — Implement a Minimal Local AI Test Request/Response Path
- **Status**: Complete
- **Changes**:
  - Added `POST /api/ai/test` and `get_llm_provider()` dependency in `backend/app/api/ai.py` using a fixed backend-owned diagnostic prompt (`DIAGNOSTIC_PROMPT`), 500-char response limit, sanitized failure responses, no logging of prompt/response, no DB persistence, and no automatic warm-up.
  - Added `backend/tests/test_ai_diagnostic.py` and updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `python -m unittest tests.test_ai_diagnostic -v` (from `backend/`): `Ran 3 tests — OK`.

### P05-T04 — Centralize Prompt Templates and Assign Versions
- **Status**: Complete
- **Changes**:
  - Created `backend/app/services/prompt_templates.py` (`PromptTemplate`, `PromptTemplateRegistry`, `PromptTemplateNotFoundError`, `PromptRenderError`, and `prompt_registry` with `ai_diagnostic` v1).
  - Updated `backend/app/api/ai.py` (`POST /api/ai/test`) to render `prompt_registry.get("ai_diagnostic", version=1)`.
  - Added `backend/tests/test_prompt_templates.py` and updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `python -m unittest tests.test_prompt_templates tests.test_ai_diagnostic -v` (from `backend/`): `Ran 7 tests — OK`.

### P05-T05 — Implement Context Assembly Through Explicit Services
- **Status**: Complete
- **Changes**:
  - Created `backend/app/services/ai_context.py` (`AIRequestContext`, `CurriculumContextRef`, `ContextSourceRef`, `assemble_ai_context()`) keeping context assembly separate from prompt rendering, DB writes, and LLM provider calls.
  - Added `backend/tests/test_ai_context.py` and updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `python -m unittest tests.test_ai_context -v` (from `backend/`): `Ran 2 tests — OK`.

### P05-T06 — Define Structured Request/Response Schemas for Major AI Task Families
- **Status**: Complete
- **Changes**:
  - Created `backend/app/schemas/ai.py` defining `AITaskFamily` (11 task families), `AIProvenance`, `AITaskRequest`, and `AITaskResponse` with `extra="forbid"` and bounded fields, separate from `LLMRequest`/`LLMResponse` and `POST /api/ai/test`.
  - Added `backend/tests/test_ai_schemas.py` and updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `python -m unittest tests.test_ai_schemas -v` (from `backend/`): `Ran 2 tests — OK`.

### P05-T07 — Implement Structured AI Response Parsing and Validation
- **Status**: Complete
- **Changes**:
  - Created `backend/app/services/ai_response_parser.py` (`parse_ai_task_response`, `AIResponseParseError` with `invalid_output`, `invalid_json`, `invalid_schema`, `task_family_mismatch`, `provenance_mismatch`).
  - Added `backend/tests/test_ai_response_parser.py` and updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `python -m unittest tests.test_ai_response_parser tests.test_ai_schemas -v` (from `backend/`): `Ran 5 tests — OK`.

### P05-T08 — Implement Bounded Timeouts, Cancellation and Retry Behavior
- **Status**: Complete
- **Changes**:
  - Updated `backend/app/services/llm_provider.py` with `MIN_TIMEOUT_SECONDS=1.0`, `MAX_TIMEOUT_SECONDS=120.0`, `MAX_GENERATION_RETRIES=0` (explicit no-retry policy), `LLMCancelledError`, and `LLMRequest.cancel_check`.
  - Updated `backend/app/api/ai.py` (`POST /api/ai/test`) to return sanitized `status_code="cancelled"` on `LLMCancelledError`.
  - Extended `backend/tests/test_llm_provider.py` and `backend/tests/test_ai_diagnostic.py`, and updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `python -m unittest tests.test_llm_provider tests.test_ai_diagnostic -v` (from `backend/`): `Ran 11 tests — OK`.

### P05-T09 — Implement Controlled AI Request Concurrency and Progress States
- **Status**: Complete
- **Changes**:
  - Created `backend/app/services/ai_admission.py` (`AIAdmissionController(max_active=1)`, `AIAdmissionBusyError`, `ai_admission` singleton) with immediate-admission / busy-rejection policy and guaranteed slot release in `finally`.
  - Integrated `ai_admission.admit()` into `POST /api/ai/test` in `backend/app/api/ai.py` returning `status_code="busy"` when occupied; `GET /api/ai/status` remains unblocked.
  - Added `backend/tests/test_ai_admission.py` and updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `python -m unittest tests.test_ai_admission -v` (from `backend/`): `Ran 2 tests — OK`.

### P05-T10 — Add Model and Prompt Provenance to AI Outputs
- **Status**: Complete
- **Changes**:
  - Added `build_trusted_provenance()` and `attach_trusted_provenance()` to `backend/app/services/ai_response_parser.py` using backend-owned `PromptTemplate` + `LLMResponse` metadata (no new DB tables/migrations since no AI educational artifacts are persisted yet).
  - Added `backend/tests/test_ai_provenance.py` and updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `python -m unittest tests.test_ai_provenance tests.test_ai_response_parser -v` (from `backend/`): `Ran 5 tests — OK`.

### P05-T11 — Implement Privacy-Aware AI Diagnostics
- **Status**: Complete
- **Changes**:
  - Created `backend/app/services/ai_diagnostics.py` (`log_ai_event()`) emitting allowlisted operational JSON logs on `study_buddy.ai_diagnostics` with non-fatal error handling.
  - Instrumented `GET /api/ai/status` and `POST /api/ai/test` in `backend/app/api/ai.py`.
  - Added `backend/tests/test_ai_diagnostics_logging.py` and updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `python -m unittest tests.test_ai_diagnostics_logging -v` (from `backend/`): `Ran 2 tests — OK`.

### P06-T02 — Register Versioned AI Learning Prompts and Extend Context Assembly
- **Status**: Complete
- **Changes**:
  - Registered `tutor_explain`, `lecture_generate`, `chat_reply`, and `chat_summarize` (all v1) in `backend/app/services/prompt_templates.py`.
  - Extended `backend/app/services/ai_context.py` with `StudentPreferenceContext`, `ConversationTurn`, and `MAX_HISTORY_TURNS=20` while keeping `diagnostic` context-free.
  - Extended `backend/tests/test_prompt_templates.py` and `backend/tests/test_ai_context.py`; updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Focused: `python -m unittest tests.test_prompt_templates tests.test_ai_context -v`: `Ran 7 tests — OK`.

### P06-T03 — Implement Permanent Tutor Chat and Generated Lecture Persistence
- **Status**: Complete
- **Changes**:
  - Created `backend/app/models/ai_tutor.py` (`TopicConversation`, `TopicMessage`, `TopicConversationSummary`, `GeneratedLecture` preserving multiple immutable generations per student/topic/difficulty) and registered in `backend/app/models/__init__.py`.
  - Generated Alembic migration `backend/alembic/versions/0005_ai_tutor_chats_add_tutor_chat_and_lecture_tables.py`.
  - Created `backend/app/services/tutor_persistence.py` with `transaction_scope(db)` and student-ownership enforcement.
  - Added `backend/tests/test_tutor_persistence.py`, updated `backend/tests/test_db_lifecycle.py` for `0005_ai_tutor_chats` head, and updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Focused: `python -m unittest tests.test_tutor_persistence -v`: `Ran 2 tests — OK`.

### P06-T04 — Implement AI Tutor, Lecture and Permanent Topic Chat APIs
- **Status**: Complete
- **Changes**:
  - Created `backend/app/services/tutor_orchestrator.py` (`run_tutor_generation`), `backend/app/schemas/tutor.py`, and `backend/app/api/tutor.py` (`/api/tutor/explain`, `/api/tutor/lectures`, `/api/tutor/conversations`, `/api/tutor/conversations/{id}/messages`, `/api/tutor/conversations/{id}/summary`), registered in `backend/app/main.py`.
  - Added `backend/tests/test_tutor_api.py` and updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Focused: `python -m unittest tests.test_tutor_api -v`: `Ran 3 tests — OK`.


### P06-T05 — Implement AI Tutor and Chat History Frontend
- **Status**: Complete
- **Changes**:
  - Extended `frontend/src/api/client.ts` with typed `/api/tutor/*` request/response interfaces and structured FastAPI error parsing (`error_code` + `message` + validation arrays).
  - Created `frontend/src/tutorState.ts` with error classification, input validation, chronological message sorting, lecture section extraction, and summary history preservation.
  - Created `frontend/src/components/TutorPage.tsx` (`/tutor`) and `frontend/src/components/ChatHistoryPage.tsx` (`/chat-history`), wired into `frontend/src/App.tsx` and styled in `frontend/src/index.css`.
  - Added focused unit tests in `frontend/src/shell.test.ts` and updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `npm test` (from `frontend/`): `12/12` passing.
  - `npm run build` (from `frontend/`): `tsc -b && vite build` passed.

### P06-T06 — Phase 6 Integration Verification and Exit Gate
- **Status**: **PASS** — Phase 6 closed.
- **Verification**:
  - Full backend suite (`python -m unittest discover -s tests -v`): **84 tests in 24.124s — OK (skipped=1)**.
  - Frontend suite (`npm test`): **12/12 passing**.
  - Frontend build (`npm run build`): `tsc -b && vite build` passed.
  - Confirmed permanent chat persistence, student ownership, multiple lecture/summary retention, error handling (`429` busy, `503` unavailable, `422` validation, offline), and absence of Phase 7 temporary chat.
  - **Limitation:** Interactive browser smoke testing against a live local Ollama runtime was not performed in this session.

### P07-T01 — Inspect and Design Temporary AI Chat
- **Status**: Complete
- **Changes**:
  - Created `docs/TEMPORARY_CHAT_DESIGN.md` defining the stateless `/api/temp-chat/*` architecture, reuse of Phase 5/6 AI infrastructure, strict non-persistence boundaries (no SQLite, logs, backups, or `localStorage`), and explicit user-approved educational-insight extraction via `POST /api/learning-events`.
  - Updated `docs/FEATURE_STATUS.md` and `docs/IMPLEMENTATION_LOG.md`.

### P07-T02 — Implement Temporary Chat Backend APIs
- **Status**: Complete
- **Changes**:
  - Registered `temp_chat_reply` (v1) and `temp_chat_extract_insights` (v1) in `backend/app/services/prompt_templates.py`.
  - Created `backend/app/schemas/temp_chat.py` and `backend/app/api/temp_chat.py` (`/api/temp-chat/reply`, `/api/temp-chat/extract-insights`, `/api/temp-chat/approve-insights`), registered in `backend/app/main.py`.
  - Added `backend/tests/test_temp_chat_api.py` and updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Focused: `python -m unittest tests.test_temp_chat_api -v`: `Ran 3 tests — OK`.

### P07-T03 — Implement Temporary AI Chat Frontend
- **Status**: Complete
- **Changes**:
  - Extended `frontend/src/api/client.ts` with typed `/api/temp-chat/*` functions (`tempChatReply`, `tempChatExtractInsights`, `tempChatApproveInsights`).
  - Added `MAX_TEMP_CHAT_TURNS`, `boundTempChatHistory`, and `toggleInsightSelection` in `frontend/src/tutorState.ts`.
  - Added `/temp-chat` route in `frontend/src/routes.ts` and created `frontend/src/components/TempChatPage.tsx` (in-memory transcript only, clear/reset, optional insight extraction & explicit user approval), wired into `frontend/src/App.tsx`.
  - Added focused unit tests in `frontend/src/shell.test.ts` and updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `npm test` (from `frontend/`): `15/15` passing.
  - `npm run build` (from `frontend/`): `tsc -b && vite build` passed.

### P07-T04 — Verify Temporary Chat Integration, Privacy and Phase 7 Exit Gate
- **Status**: **PASS** — Phase 7 closed.
- **Verification**:
  - Full backend suite (`python -m unittest discover -s tests -v`): **87 tests in 25.601s — OK (skipped=1)**.
  - Frontend suite (`npm test`): **15/15 passing**.
  - Frontend build (`npm run build`): `tsc -b && vite build` passed.
  - Confirmed zero transcript persistence in SQLite, `localStorage`/`sessionStorage`, backups, or logs; explicit user approval required before recording `tutor.temporary_chat.signal_approved` `LearningEvent`; Phase 6 permanent chat unaffected.
  - **Limitation:** Interactive browser smoke testing against a live local Ollama runtime was not performed in this session.

### P08-T01 — Inspect and Design the Persistent Learning Profile
- **Status**: Complete
- **Changes**:
  - Inspected `backend/app/models/learning_event.py`, `backend/app/models/student.py`, `backend/app/models/curriculum.py`, `backend/app/schemas/learning_event.py`, `backend/app/services/learning_event_service.py`, `backend/app/services/ai_context.py`, and `docs/LEARNING_EVENT_CONTRACT.md` (§§10–11).
  - Created `docs/LEARNING_PROFILE_DESIGN.md` defining the 8-dimension persistent learning profile, differential evidence reliability & weighting rules, language-boundary isolation, repeated/contradictory/outdated/low-confidence handling, explainable `DerivedEvidence` traceability, privacy/student-ownership boundaries, `0006_learning_profile` schema, `/api/profile/*` API contracts, unresolved decisions, and the bounded Phase 8 sequence (`P08-T02`–`P08-T05`).
  - Updated `docs/FEATURE_STATUS.md` and `docs/IMPLEMENTATION_LOG.md`.

### P08-T02 — Finalize Learning Profile Evidence and Derivation Design
- **Status**: Complete
- **Changes**:
  - Inspected `backend/app/services/learning_event_service.py` and `backend/app/api/learning_events.py` transaction boundaries.
  - Finalized `docs/LEARNING_PROFILE_DESIGN.md`: post-commit derivation timing with failure isolation and replay deduplication, milestone-triggered snapshot policy, initial heuristic evidence-weighting rules, deterministic aggregation (decay, contradiction, min-evidence), mastery vs. confidence and theoretical vs. practical separation, recomputation idempotency, and `/api/profile/*` API contracts + error handling.
  - Updated `docs/FEATURE_STATUS.md` and `docs/IMPLEMENTATION_LOG.md`.

### P08-T03 — Implement Persistent Learning Profile Models and Migration
- **Status**: Complete
- **Changes**:
  - Created `backend/app/models/learning_profile.py` with `DerivedEvidence`, `LearningProfile`, `ConceptMasteryRecord`, `SkillDimensionProfile`, `RecurringMistakeRecord`, and `ProfileSnapshot`, and exported them in `backend/app/models/__init__.py`.
  - Created `backend/alembic/versions/0006_learning_profile.py` with uniqueness constraints, indexes, check constraints, and `RESTRICT` FKs preserving immutable `learning_events`.
  - Added `backend/tests/test_learning_profile_models.py` and updated `backend/tests/test_db_lifecycle.py` for head `0006_learning_profile`.
  - Updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Focused: `python -m unittest tests.test_learning_profile_models -v`: `2/2` passing.
  - Full backend suite: `python -m unittest discover -s tests -v`: **89 tests in 36.533s — OK (skipped=1)**.

### P08-T04 — Implement Deterministic Learning Evidence Derivation
- **Status**: Complete
- **Changes**:
  - Created `backend/app/services/learning_profile_derivation.py` (`RULE_VERSION = "v1"`) implementing deterministic `DerivedEvidence` conversion, initial heuristic weighting, language-boundary isolation, theoretical vs. practical aggregation, confidence & mastery calculation, recurring-mistake aggregation, milestone-triggered `ProfileSnapshot`s, and idempotent `recompute_profile()`.
  - Wired post-commit `derive_for_event(db, row.id)` in `backend/app/services/learning_event_service.py` (only on `outcome == "created"`, in its own `transaction_scope(db)` with failure isolation).
  - Added `backend/tests/test_learning_profile_derivation.py` and updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Focused: `python -m unittest tests.test_learning_profile_derivation -v`: `4/4` passing.
  - Full backend suite: `python -m unittest discover -s tests -v`: **93 tests in 41.122s — OK (skipped=1)**.

### P08-T05 — Implement Learning Profile Aggregation, Recalculation and Snapshots
- **Status**: Complete
- **Changes**:
  - Refined `backend/app/services/learning_profile_derivation.py` to detect concept mastery-state changes, `>= 5%` overall progress shifts, and `TopicCompletion` updates for milestone-triggered `ProfileSnapshot`s while preventing duplicate snapshots and preserving historical rows.
  - Added `backend/tests/test_learning_profile_aggregation.py` and updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Focused: `python -m unittest tests.test_learning_profile_aggregation -v`: `3/3` passing.
  - Full backend suite: `python -m unittest discover -s tests -v`: **96 tests in 55.369s — OK (skipped=1)**.

### P08-T06 — Implement Persistent Learning Profile APIs
- **Status**: Complete
- **Changes**:
  - Created `backend/app/schemas/learning_profile.py` and `backend/app/api/learning_profile.py` exposing `GET /api/profile`, `GET /api/profile/concepts`, `GET /api/profile/concepts/{concept_id}`, `GET /api/profile/mistakes`, `GET /api/profile/history`, and `POST /api/profile/recompute`, registered in `backend/app/main.py`.
  - Added `backend/tests/test_learning_profile_api.py` and updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Focused: `python -m unittest tests.test_learning_profile_api -v`: `2/2` passing.
  - Full backend suite: `python -m unittest discover -s tests -v`: **98 tests in 62.627s — OK (skipped=1)**.

### P08-T07 — Implement Learning Profile Dashboard Frontend
- **Status**: Complete
- **Changes**:
  - Extended `frontend/src/api/client.ts` with typed `/api/profile/*` interfaces and functions (`getLearningProfile`, `getProfileConcepts`, `getProfileConceptDetail`, `getProfileMistakes`, `getProfileHistory`, `recomputeLearningProfile`).
  - Added `/profile` route in `frontend/src/routes.ts` and created `frontend/src/components/ProfilePage.tsx`, wired into `frontend/src/App.tsx`.
  - Added focused unit tests in `frontend/src/shell.test.ts` and updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `npm test` (from `frontend/`): **16/16 passing**.
  - `npm run build` (from `frontend/`): `tsc -b && vite build` passed.

### P08-T08 — Final Learning Profile Integration Verification and Phase Exit Gate
- **Status**: **PASS** — Phase 8 closed.
- **Verification**:
  - Full backend suite (`python -m unittest discover -s tests -v`): **98 tests in 62.771s — OK (skipped=1)**.
  - Frontend suite (`npm test`): **16/16 passing**.
  - Frontend build (`npm run build`): `tsc -b && vite build` passed (`2.96s`).
  - Confirmed `0006_learning_profile` upgrade/downgrade/re-upgrade, post-commit derivation isolation, idempotent recomputation, milestone snapshot preservation, `/api/profile/*` student ownership, and `ProfilePage.tsx` integration.
  - **Limitation:** Interactive browser smoke testing against a live running backend/Ollama instance was not performed in this session.

### P09-T01 — Inspect Existing Learning Profile and Design the Personalization Engine
- **Status**: Complete
- **Changes**:
  - Inspected `learning_profile.py`, `learning_profile.py` (API), `learning_profile_derivation.py`, `curriculum.py`, `student.py`, `ai_context.py`, and `routes.ts`.
  - Created `docs/PERSONALIZATION_ENGINE_DESIGN.md` defining architecture, inputs/outputs, 6 personalization categories, deterministic priority ordering, cold-start/low-confidence handling, AI safety boundaries, `Recommendation` data model, `/api/recommendations/*` APIs, and open design decisions.
  - Updated `docs/FEATURE_STATUS.md` and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Design-only task; no backend or frontend implementation changes made.

### P09-T02 — Finalize Personalization Engine Design Decisions
- **Status**: Complete
- **Changes**:
  - Finalized `docs/PERSONALIZATION_ENGINE_DESIGN.md`: resolved lazy refresh on `GET /api/recommendations` + explicit `POST /api/recommendations/refresh`, 24-hour default deferral window with non-reset on refresh, and no `StudentSettings` schema change for Phase 9 MVP.
  - Documented deterministic rule ordering/tie-breaking, difficulty step bounds, C++/Python practical separation, lifecycle transitions, `Recommendation` model (`0007_recommendations`), `/api/recommendations/*` contracts, AI fallback, and testing/acceptance criteria.
  - Updated `docs/FEATURE_STATUS.md` and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Design-only task; no backend or frontend implementation changes made.

### P09-T03 — Implement Recommendation Database Models and Migration
- **Status**: Complete
- **Changes**:
  - Created `backend/app/models/recommendation.py` (`Recommendation` SQLAlchemy model with UUID PK, `student_id` FK `ON DELETE RESTRICT`, `category`/`target_type`/`recommended_difficulty`/`status` `CheckConstraint`s, `ix_recommendations_student_status`, `ix_recommendations_student_created`, `ix_recommendations_dedup_lookup`, `deferred_until`, `evidence_refs_json`, `rule_id`, `rule_version`).
  - Registered `Recommendation` in `backend/app/models/__init__.py`.
  - Created Alembic migration `backend/alembic/versions/0007_recommendations.py` (`0006_learning_profile` → `0007_recommendations`).
  - Added `backend/tests/test_recommendation_models.py` (`3/3` passing) and updated `backend/tests/test_db_lifecycle.py` expected head to `0007_recommendations`.
  - Updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `python -m unittest tests.test_recommendation_models -v`: `3/3` passing.
  - `python -m unittest discover -s tests`: `Ran 101 tests in 61.714s — OK (skipped=1)`.

### P09-T04 — Implement Deterministic Recommendation Generation Engine
- **Status**: Complete
- **Changes**:
  - Created `backend/app/services/recommendation_service.py` (`RULE_VERSION = "v1"`, `refresh_recommendations()`, `is_recommendations_stale()`).
  - Implemented deterministic priority tiers (Tier 1 remediation, Tier 2 theory/practice balance, Tier 3 next eligible topic progression, Tier 4 low-confidence diagnostics & stale revision), cold-start path, mandatory prerequisite gating, single-step difficulty bounds, C++/Python practical separation, deduplication, 7-day dismissal cooldown, 24h deferral non-reset, and transactional rollback.
  - Added `backend/tests/test_recommendation_service.py` (`5/5` passing).
  - Updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `python -m unittest tests.test_recommendation_service -v`: `5/5` passing.
  - `python -m unittest discover -s tests`: `Ran 106 tests in 67.770s — OK (skipped=1)`.

### P09-T05 — Implement Recommendation API
- **Status**: Complete
- **Changes**:
  - Created `backend/app/schemas/recommendation.py` (`EvidenceRefResponse`, `RecommendationResponse`, `RecommendationListResponse`, `RecommendationActionRequest`).
  - Added `InvalidRecommendationTransitionError` and `apply_recommendation_action()` to `backend/app/services/recommendation_service.py`.
  - Created `backend/app/api/recommendations.py` (`GET /api/recommendations`, `POST /api/recommendations/refresh`, `POST /api/recommendations/{recommendation_id}/action`) and registered `recommendations_router` in `backend/app/main.py`.
  - Added `backend/tests/test_recommendation_api.py` (`3/3` passing).
  - Updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `python -m unittest tests.test_recommendation_api -v`: `3/3` passing.
  - `python -m unittest discover -s tests`: `Ran 109 tests in 60.556s — OK (skipped=1)`.

### P09-T06 — Implement Optional AI Recommendation Explanations
- **Status**: Complete
- **Changes**:
  - Registered `recommendation_explain` v1 in `backend/app/services/prompt_templates.py`.
  - Added `RecommendationExplainResponse` to `backend/app/schemas/recommendation.py`.
  - Added `POST /api/recommendations/{recommendation_id}/explain` to `backend/app/api/recommendations.py` using `ai_admission.admit()` and `OllamaProvider.generate()`, with immediate deterministic fallback (`source="deterministic_fallback"`) on unavailable/busy/timeout/invalid output.
  - Added `backend/tests/test_recommendation_explain.py` (`3/3` passing).
  - Updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `python -m unittest tests.test_recommendation_explain -v`: `3/3` passing.
  - `python -m unittest discover -s tests`: `Ran 112 tests in 63.439s — OK (skipped=1)`.

### P09-T07 — Implement Personalization Engine Frontend
- **Status**: Complete
- **Changes**:
  - Added `/recommendations` route to `frontend/src/routes.ts` and wired `RecommendationsPage` in `frontend/src/App.tsx`.
  - Added typed `/api/recommendations/*` client functions (`fetchRecommendations`, `refreshRecommendations`, `actOnRecommendation`, `explainRecommendation`) to `frontend/src/api/client.ts`.
  - Created `frontend/src/components/RecommendationsPage.tsx` displaying deterministic backend order, priority labels, category/activity/difficulty/language, `reason_summary`, `evidence_refs`, lifecycle actions (`accept`, `dismiss`, `defer` with `24/48/72`h, `complete`), manual refresh, and optional AI explanation (`Local AI` vs `Deterministic Fallback`).
  - Added frontend test in `frontend/src/shell.test.ts` (`17/17` passing) and verified `tsc -b && vite build`.
  - Updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `npm test`: `17/17` passing.
  - `npm run build`: `tsc -b && vite build` succeeded (`2.60s`).

### P09-T08 — Final Personalization Engine Integration Verification and Phase Exit Gate
- **Status**: Complete (**Phase 9 Exit Gate: PASS**)
- **Verification**:
  - Backend: `python -m unittest discover -s tests` — `Ran 112 tests in 73.704s — OK (skipped=1)`.
  - Frontend: `npm test` — `17/17` passing; `npm run build` (`tsc -b && vite build`) — passed in `2.70s`.
  - Migration `0007_recommendations`: upgrade, downgrade to `0006_learning_profile`, and re-upgrade verified.
  - Privacy & Safety: No raw event payloads or temporary-chat transcripts exposed; AI explanations are optional, bounded, and fall back deterministically.
  - Unverified in this automated run: live Ollama runtime and interactive browser rendering.

### P10-T01 — Inspect Existing Architecture and Design the Hint System
- **Status**: Complete
- **Changes**:
  - Created `docs/HINT_SYSTEM_DESIGN.md` defining the backend-owned Progressive Hint System: 4 ordered hint levels (Level 1 gentle nudge through Level 4 guided solution with `confirm_solution_reveal`), 4 hint categories, C++/Python evidence separation, `personalized` vs. generic mode, `tutor.hint.requested` `LearningEvent` integration, `POST /api/hints/request` contract, privacy/security bounds, deterministic offline fallback, and open design decisions.
  - Updated `docs/FEATURE_STATUS.md` and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Design-only task; no backend or frontend implementation changes made.

### P10-T02 — Finalize Hint System Design Decisions
- **Status**: Complete
- **Changes**:
  - Finalized `docs/HINT_SYSTEM_DESIGN.md`: resolved sequential level progression (`1 → 2 → 3 → 4` via `previous_level_revealed`), deterministic fallback `tutor.hint.requested` event recording (without raw code/prompts), and inline-only hint history UI for Phase 10 MVP.
  - Documented `POST /api/hints/request` (`HintRequest`/`HintResponse`), Level 4 `confirm_solution_reveal` gate (`409`), `hint_generate` v1 prompt, `ai_admission` + offline fallback, and acceptance criteria.
  - Updated `docs/FEATURE_STATUS.md` and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Design-only task; no backend or frontend implementation changes made.

### P10-T03 — Implement Hint API Schemas and Backend Service
- **Status**: Complete
- **Changes**:
  - Registered `hint_generate` v1 in `backend/app/services/prompt_templates.py`.
  - Created `backend/app/schemas/hint.py` (`HintRequest`, `HintResponse`).
  - Created `backend/app/services/hint_service.py` (`request_hint()`) enforcing authoritative progression from persisted `tutor.hint.requested` `LearningEvent`s (never trusting client-supplied progression), Level 4 `confirm_solution_reveal` gate, personalized vs. generic context, `ai_admission` + `OllamaProvider` with deterministic fallback, and privacy-safe `tutor.hint.requested` event recording.
  - Created `backend/app/api/hints.py` (`POST /api/hints/request`) and registered `hints_router` in `backend/app/main.py`.
  - Added `backend/tests/test_hint_api.py` (`3/3` passing).
  - Updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `python -m unittest tests.test_hint_api -v`: `3/3` passing.
  - `python -m unittest discover -s tests`: `Ran 115 tests in 69.458s — OK (skipped=1)`.

### P10-T04 — Implement Progressive Hint System Frontend
- **Status**: Complete
- **Changes**:
  - Added `HintCategory`, `HintRequestPayload`, `HintResponse`, and `requestHint()` to `frontend/src/api/client.ts`.
  - Created `frontend/src/components/HintPanel.tsx` supporting Levels 1–4, 4 categories, `python`/`cpp` selection, `personalized` toggle, Level 4 warning + explicit confirmation checkbox, inline session-only hint history (`Local AI` vs `Deterministic Fallback`), and loading/error states.
  - Integrated `HintPanel` into `frontend/src/components/TutorPage.tsx`.
  - Added `requestHint` test in `frontend/src/shell.test.ts` (`18/18` passing) and verified `tsc -b && vite build`.
  - Updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `npm test`: `18/18` passing.
  - `npm run build`: `tsc -b && vite build` succeeded (`2.34s`).

### P10-T05 — Verify Hint System Frontend-Backend Integration
- **Status**: Complete
- **Verification**:
  - Backend: `python -m unittest discover -s tests` — `Ran 115 tests in 82.301s — OK (skipped=1)`.
  - Frontend: `npm test` — `18/18` passing; `npm run build` (`tsc -b && vite build`) — passed in `2.87s`.
  - Integration & Security: Confirmed `HintPanel` payloads match `HintRequest`, progression is enforced exclusively by persisted `tutor.hint.requested` `LearningEvent`s, Level 4 requires explicit confirmation, C++/Python evidence remains separate, and raw code/prompts/errors are never persisted in `LearningEvent`.

### P10-T06 — Final Hint System Verification and Phase Exit Gate
- **Status**: Complete (**Phase 10 Exit Gate: PASS**)
- **Verification**:
  - Backend: `python -m unittest discover -s tests` — `Ran 115 tests in 83.940s — OK (skipped=1)`.
  - Frontend: `npm test` — `18/18` passing; `npm run build` (`tsc -b && vite build`) — passed in `3.01s`.
  - Requirements & Security Audit: 4 hint levels, 4 categories, personalized/generic modes, C++/Python separation, server-authoritative `LearningEvent` progression, Level 4 confirmation gate, AI + deterministic fallback, and privacy-safe event metadata all verified.
  - Limitations: Live Ollama runtime and interactive browser rendering were not executed in this automated gate.

### P11-T01 — Coding Lab Architecture and Design
- **Status**: Complete
- **Changes**:
  - Inspected Windows host environment: confirmed WSL2, Podman, and Docker are not currently installed.
  - Created `docs/CODING_LAB_DESIGN.md` defining MVP scope (CodeMirror 6, C++20 & Python 3.12, `ExecutionAdapter` fail-closed `503 SANDBOX_UNAVAILABLE` until WSL2/Podman is installed, `/api/coding-lab/*`, `coding.execution.attempted` `LearningEvent`s, `HintPanel` integration), deferred Phase 12–14 scope, security mitigations, and P11-T02–T05 breakdown.
  - Updated `docs/FEATURE_STATUS.md` and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Design-only task; no backend or frontend implementation changes made.

### P11-T02 — Implement Secure Execution Sandbox and ExecutionAdapter
- **Status**: Complete
- **Changes**:
  - Created `backend/app/services/execution_adapter.py` (`ExecutionAdapter` protocol, `ContainerExecutionAdapter`, `ExecutionRequest`, `ExecutionResult`, `SandboxStatus`, `validate_execution_request()`).
  - Configured ADR-005 container hardening (`--network=none`, `--read-only`, `--cap-drop=ALL`, `--memory=256m`, `--cpus=1.0`, `--pids-limit=64`, `--user=65534:65534`, `shell=False`, `10s` compile / `5s` run timeouts, `32KB` code / `4KB` stdin bounds, temporary workspace cleanup) and fail-closed `sandbox_unavailable` when `podman`/`docker` is absent.
  - Added `backend/tests/test_execution_adapter.py` (`4/4` passing).
  - Updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `python -m unittest tests.test_execution_adapter -v`: `4/4` passing.
  - `python -m unittest discover -s tests`: `Ran 119 tests in 73.299s — OK (skipped=1)`.

### P11-T03 — Implement Coding Lab Backend API and Learning Events
- **Status**: Complete
- **Changes**:
  - Updated `backend/app/services/execution_adapter.py` to replace `subprocess.run(capture_output=True)` with `subprocess.Popen` + `_read_bounded_stream()` threads enforcing a true `MAX_OUTPUT_CHARS` memory bound.
  - Created `backend/app/schemas/coding_lab.py`, `backend/app/services/coding_lab_service.py`, and `backend/app/api/coding_lab.py` (`GET /api/coding-lab/status`, `POST /api/coding-lab/execute`), registered in `backend/app/main.py`.
  - Recorded `coding.execution.attempted` `LearningEvent`s with `passed`/`failed`/`unavailable` outcomes and privacy-safe `details_json` (no raw `code` or `stdin`).
  - Updated `backend/tests/test_execution_adapter.py` and added `backend/tests/test_coding_lab_api.py` (`7/7` passing).
  - Updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `python -m unittest tests.test_execution_adapter tests.test_coding_lab_api -v`: `7/7` passing.
  - `python -m unittest discover -s tests`: `Ran 122 tests in 77.682s — OK (skipped=1)`.

### P11-T04 — Implement Coding Lab Frontend
- **Status**: Complete
- **Changes**:
  - Installed `codemirror`, `@codemirror/lang-python`, and `@codemirror/lang-cpp` in `frontend/package.json`.
  - Added `fetchCodingLabStatus` and `executeCodingLab` typed client functions to `frontend/src/api/client.ts`.
  - Created `frontend/src/components/CodeMirrorEditor.tsx` (CodeMirror 6 with Python/C++ syntax highlighting) and `frontend/src/components/CodingLabPage.tsx` (language selector, starter code, stdin, Run/Clear, sandbox-unavailable banner, stdout/stderr/error output, and embedded `HintPanel`).
  - Wired `/coding-lab` in `frontend/src/App.tsx`.
  - Added Coding Lab API tests in `frontend/src/shell.test.ts` (`19/19` passing) and verified `tsc -b && vite build` (`3.46s`).
  - Updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `npm test`: `19/19` passing.
  - `npm run build`: `tsc -b && vite build` succeeded (`3.46s`).

### P11-T05 — Final Coding Lab Verification and Phase Exit Gate
- **Status**: Complete (**Phase 11 Exit Gate: PASS**)
- **Verification**:
  - Backend: `python -m unittest discover -s tests` — `Ran 122 tests in 71.917s — OK (skipped=1)`.
  - Frontend: `npm test` — `19/19` passing; `npm run build` (`tsc -b && vite build`) — passed in `7.26s`.
  - Security & Privacy Audit: Verified no in-process/host execution, fail-closed `503 SANDBOX_UNAVAILABLE` when container runtime is absent, ADR-005 container flags, `Popen` bounded output reader (`MAX_OUTPUT_CHARS`), temporary workspace cleanup, `coding.execution.attempted` event recording with `passed`/`failed`/`unavailable` mapping, C++/Python separation, and no raw `code` or `stdin` persisted in `LearningEvent`.
  - Outstanding Environment Dependency: Host WSL2 + Podman/Docker installation and live container execution remain pending owner authorization.

### P12-T01 — Personal Code Library Architecture and Design
- **Status**: Complete
- **Changes**:
  - Created `docs/PERSONAL_CODE_LIBRARY_DESIGN.md` defining MVP scope (CRUD, search/filter, Python/C++, tags, topic/concept links, Coding Lab save/load), SQLite-first storage (`code_library_entries`, Alembic `0008_code_library`, `<= 32 KB` code, `VACUUM INTO` backup/restore compatibility), `/api/code-library/*` contracts, security/privacy boundaries, and P12-T02–T05 breakdown.
  - Updated `docs/FEATURE_STATUS.md` and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Design-only task; no migrations, backend, or frontend implementation changes made.

### P12-T02 — Implement Personal Code Library Model and Migration
- **Status**: Complete
- **Changes**:
  - Created `backend/app/models/code_library.py` (`CodeLibraryEntry` with UUID PK, `student_id` FK `ON DELETE RESTRICT`, `language_slug` `python`/`cpp` check, `length(cast(code as blob)) <= 32768` check, `tags_json`, nullable `topic_id`/`concept_id` FKs `ON DELETE SET NULL`, `ix_code_library_student_lang`, `ix_code_library_student_updated`) and registered it in `backend/app/models/__init__.py`.
  - Created Alembic migration `backend/alembic/versions/0008_code_library.py` (`0007_recommendations` → `0008_code_library`).
  - Added `backend/tests/test_code_library_models.py` (`3/3` passing) and updated `backend/tests/test_db_lifecycle.py` expected head to `0008_code_library`.
  - Updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `python -m unittest tests.test_code_library_models tests.test_db_lifecycle -v`: `7/7` passing.
  - `python -m unittest discover -s tests`: `Ran 125 tests in 80.428s — OK (skipped=1)`.

### P12-T03 — Implement Personal Code Library Backend API
- **Status**: Complete
- **Changes**:
  - Created `backend/app/schemas/code_library.py` (`CodeLibraryEntryCreate`, `CodeLibraryEntryUpdate`, `CodeLibraryEntryResponse`, `CodeLibraryListResponse` with `extra="forbid"`, UTF-8 `32,768`-byte code limit, bounded tags/description).
  - Created `backend/app/services/code_library_service.py` (student-scoped CRUD, search/filter, curriculum ref validation, `transaction_scope(db)`).
  - Created `backend/app/api/code_library.py` (`GET/POST /api/code-library`, `GET/PATCH/DELETE /api/code-library/{entry_id}`) and registered `code_library_router` in `backend/app/main.py`.
  - Added `backend/tests/test_code_library_api.py` (`3/3` passing).
  - Updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `python -m unittest tests.test_code_library_api -v`: `3/3` passing.
  - `python -m unittest discover -s tests`: `Ran 128 tests in 80.781s — OK (skipped=1)`.

### P12-T04 — Implement Personal Code Library Frontend
- **Status**: Complete
- **Changes**:
  - Added typed `/api/code-library/*` client functions (`fetchCodeLibrary`, `createCodeLibraryEntry`, `updateCodeLibraryEntry`, `deleteCodeLibraryEntry`) to `frontend/src/api/client.ts`.
  - Created `frontend/src/components/CodeLibraryPage.tsx` with search (`q`), language/tag filters, stale-request guard, CodeMirror 6 create/edit form, delete, and "Open in Coding Lab".
  - Updated `frontend/src/components/CodingLabPage.tsx` with "Save to Library" and in-memory handoff loading with explicit confirmation before replacing unsaved editor content.
  - Wired `/code-library` and in-memory `pendingLabHandoff` state in `frontend/src/App.tsx`.
  - Added Code Library API tests in `frontend/src/shell.test.ts` (`20/20` passing) and verified `tsc -b && vite build` (`7.14s`).
  - Updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `npm test`: `20/20` passing.
  - `npm run build`: `tsc -b && vite build` succeeded (`7.14s`).

### P12-T05 — Final Personal Code Library Verification and Phase Exit Gate
- **Status**: Complete (**P12-T05 — PASS; Phase 12 — CLOSED**)
- **Verification**:
  - Backend: `python -m unittest discover -s tests` — `Ran 128 tests in 46.210s — OK (skipped=1)`.
  - Frontend: `npm test` — `20/20` passing; `npm run build` (`tsc -b && vite build`) — passed in `3.84s`.
  - Migration & Privacy: Verified `0008_code_library` upgrade/downgrade/re-upgrade, backup/restore compatibility, active-student scoping (`404 CODE_ENTRY_NOT_FOUND`), `32,768`-byte UTF-8 limit, zero fabricated `LearningEvent`s, and in-memory-only React handoff (no browser storage of private code).
  - Unverified in this automated run: interactive live browser rendering.

### P13-T01 — Inspect and Design Cross-Language Learning
- **Status**: Complete (Design & Inspection Only)
- **Changes**:
  - Inspected curriculum models/seed/API (`backend/app/models/curriculum.py`, `backend/app/services/curriculum_seed.py`, `backend/app/api/curriculum.py`), learning profile models (`backend/app/models/learning_profile.py`), AI schemas/prompts/context/admission (`backend/app/schemas/ai.py`, `backend/app/services/prompt_templates.py`, `backend/app/services/ai_context.py`, `backend/app/services/hint_service.py`), and frontend routing/handoff (`frontend/src/routes.ts`, `frontend/src/App.tsx`).
  - Created `docs/CROSS_LANGUAGE_LEARNING_DESIGN.md` covering MVP scope (Python 3.12 vs. C++20), incomplete mapping fallback, separated language-neutral vs. language-specific mastery personalization, `cross_language_compare` v1 prompt & deterministic fallback, `/api/cross-language/{concepts,compare}` contracts, `/cross-language` UI + Coding Lab handoff, and bounded P13 task breakdown (`P13-T02`–`P13-T05`).
  - Updated `docs/FEATURE_STATUS.md` and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Design-only task; no backend/frontend runtime code modified. Verified Git diff and clean repository state.

### P13-T02 — Implement Cross-Language Comparison Service
- **Status**: Complete
- **Changes**:
  - Registered `cross_language_compare` v1 prompt template in `backend/app/services/prompt_templates.py` using the `cross_language_explanation` task family.
  - Created `backend/app/schemas/cross_language.py` with strict (`extra="forbid"`) request, concept-list, AI output, personalization, and comparison response schemas restricted to `python` and `cpp`.
  - Created `backend/app/services/cross_language_service.py` implementing `list_cross_language_concepts()` and `compare_cross_language_concept()` with complete/partial/unmapped detection, strictly separated conceptual/Python/C++ mastery and recurring mistakes, `ai_admission` + `OllamaProvider` integration, trusted `AIProvenance`, privacy-safe `log_ai_event()` diagnostics, and deterministic fallback without fabricating mappings, mastery, canonical content, or learning events.
  - Added `backend/tests/test_cross_language_service.py` (`6/6` passing).
  - Updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `python -m unittest tests.test_cross_language_service -v`: `6/6` passing.
  - `python -m unittest discover -s tests`: `Ran 134 tests in 88.492s — OK (skipped=1)`.

### P13-T03 — Implement Cross-Language API Endpoints
- **Status**: Complete
- **Changes**:
  - Created `backend/app/api/cross_language.py` exposing `GET /api/cross-language/concepts` (with `mapping_status`, `q`, `limit`, `offset`) and `POST /api/cross-language/compare` guarded by `_require_student(db)` with sanitized structured `404` (`STUDENT_NOT_FOUND`, `CONCEPT_NOT_FOUND`) error responses.
  - Registered `cross_language_router` in `backend/app/main.py`.
  - Added `backend/tests/test_cross_language_api.py` (`5/5` passing).
  - Updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `python -m unittest tests.test_cross_language_api -v`: `5/5` passing.
  - `python -m unittest discover -s tests`: `Ran 139 tests in 95.700s — OK (skipped=1)`.

### P13-T04 — Implement Cross-Language Learning Frontend
- **Status**: Complete
- **Changes**:
  - Added typed `/api/cross-language/{concepts,compare}` client methods and types (`fetchCrossLanguageConcepts`, `compareCrossLanguageConcept`) to `frontend/src/api/client.ts`.
  - Created `frontend/src/crossLanguageHelpers.ts` (`formatMasteryBadge`, `formatMappingLabel`, `buildCodingLabHandoff`) and `frontend/src/components/CrossLanguagePage.tsx` with concept search, mapping-status filter, Python 3.12 ↔ C++20 selector, side-by-side panels, syntax/semantic difference tables, separated conceptual/Python/C++ mastery badges, AI vs. deterministic fallback indicators, and in-memory "Try in Coding Lab" handoff.
  - Registered `/cross-language` in `frontend/src/routes.ts` and wired `CrossLanguagePage` + `pendingLabHandoff` in `frontend/src/App.tsx`.
  - Added frontend tests in `frontend/src/shell.test.ts` (`21/21` passing) and verified `tsc -b && vite build` (`7.55s`).
  - Updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `npm test`: `21/21` passing.
  - `npm run build`: `tsc -b && vite build` succeeded (`7.55s`).

### P13-T05 — Final Cross-Language Learning Verification and Phase Exit Gate
- **Status**: Complete (**P13-T05 — PASS; Phase 13 — CLOSED**)
- **Verification**:
  - Backend: `python -m unittest discover -s tests` — `Ran 139 tests in 60.132s — OK (skipped=1)`.
  - Frontend: `npm test` — `21/21` passing; `npm run build` (`tsc -b && vite build`) — succeeded in `6.29s`.
  - Privacy, Fallback & Scope: Verified complete/partial/unmapped concept handling, strictly separated conceptual/Python/C++ mastery & recurring mistakes, AI disabled/busy/unavailable/timeout/invalid-output fallbacks, trusted `AIProvenance`, zero fabricated mappings/content/events, no cloud AI fallback, no new DB migrations, and React-memory-only `CodingLabHandoff`.
  - Unverified in this automated run: interactive live browser rendering and live Ollama inference.

### P14-T01 — Inspect and Design Quick Revision Architecture
- **Status**: Complete (Design & Inspection Only)
- **Changes**:
  - Inspected curriculum models and seed (`backend/app/models/curriculum.py`, `backend/app/services/curriculum_seed.py`), learning events (`backend/app/models/learning_event.py`, `backend/app/schemas/learning_event.py`), learning profile & derivation (`backend/app/models/learning_profile.py`, `backend/app/services/learning_profile_derivation.py`), recommendations (`backend/app/services/recommendation_service.py`), local AI schemas & prompts (`backend/app/schemas/ai.py`, `backend/app/services/prompt_templates.py`), and frontend shell/navigation (`frontend/src/routes.ts`, `frontend/src/App.tsx`).
  - Created `docs/QUICK_REVISION_DESIGN.md` defining Quick Revision MVP scope, canonical-first content aggregation, identified curriculum-content gaps, separated conceptual/Python/C++ mastery and recurring mistakes, neutral `revision.activity.completed` (`outcome_status="recorded"`) tracking with derivation safeguard against fabricated mastery, optional local AI recap (`summary_revision` / `quick_revision_summary` v1) with deterministic fallback, `/api/revision/{catalog,sheet,activity,ai-summary}` contracts, `/revision` UI + Coding Lab handoff, and bounded P14 task breakdown (`P14-T02`–`P14-T05`).
  - Updated `docs/FEATURE_STATUS.md` and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Design-only task; no backend/frontend runtime code modified. Verified Git diff and clean repository state.

### P14-T02 — Implement Quick Revision Backend Service
- **Status**: Complete
- **Changes**:
  - Created `backend/app/schemas/revision.py` with strict (`extra="forbid"`) schemas for catalog items/responses, canonical revision sheets, separated conceptual/Python/C++ mastery & recurring mistakes, revision activity, and optional AI summaries (`is_canonical=False`).
  - Registered `quick_revision_summary` v1 prompt template in `backend/app/services/prompt_templates.py` for the `summary_revision` task family.
  - Created `backend/app/services/revision_service.py` implementing `list_revision_catalog()`, `get_revision_sheet()`, `record_revision_activity()`, and `generate_revision_ai_summary()` with published-canonical-only filtering, explicit `empty_sections`, `ai_admission` + `OllamaProvider` + `build_trusted_provenance()` + privacy-safe `log_ai_event()`, and deterministic fallback for all failure modes.
  - Updated `backend/app/services/learning_profile_derivation.py` so `revision.activity.completed` with `outcome_status="recorded"` (or neutral/empty) has zero derivation weight (`0.0`) and neutral outcome (`None`), preventing mastery inflation while preserving event history and genuine `demonstrated_strength` derivation.
  - Added `backend/tests/test_revision_service.py` (`4/4` passing).
  - Updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `python -m unittest tests.test_revision_service -v`: `4/4` passing.
  - `python -m unittest discover -s tests`: `Ran 143 tests in 47.135s — OK (skipped=1)`.

### P14-T03 — Implement Quick Revision API
- **Status**: Complete
- **Changes**:
  - Created `backend/app/api/revision.py` exposing `GET /api/revision/catalog`, `GET /api/revision/sheet`, `POST /api/revision/activity`, and `POST /api/revision/ai-summary` guarded by `_require_student(db)` with sanitized structured error responses (`404 STUDENT_NOT_FOUND`, `404 REVISION_TARGET_NOT_FOUND`, `409 IDEMPOTENCY_CONFLICT`, `422 EVENT_VALIDATION_ERROR`).
  - Registered `revision_router` in `backend/app/main.py`.
  - Added `backend/tests/test_revision_api.py` (`6/6` passing).
  - Updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `python -m unittest tests.test_revision_api -v`: `6/6` passing.
  - `python -m unittest discover -s tests`: `Ran 149 tests in 47.980s — OK (skipped=1)`.

### P14-T04 — Implement Quick Revision Frontend
- **Status**: Complete
- **Changes**:
  - Added typed `/api/revision/{catalog,sheet,activity,ai-summary}` client functions and types (`fetchRevisionCatalog`, `fetchRevisionSheet`, `recordRevisionActivity`, `requestRevisionAISummary`) to `frontend/src/api/client.ts`.
  - Created `frontend/src/revisionHelpers.ts` (`formatRevisionMasteryBadge`, `formatRevisionFallbackReason`, `buildRevisionCodingLabHandoff`, `buildRevisionIdempotencyKey`).
  - Created `frontend/src/components/RevisionPage.tsx` with catalog search/filters (`all`/`suggested`/`recent`, language, target type), published canonical sections with explicit empty states, separated conceptual/Python/C++ mastery and recurring mistakes, separate revision vs. assessment history, explicit-only "Mark Revised" button, optional non-canonical local AI recap with deterministic fallback labels, in-memory "Try in Coding Lab" handoff, and `StatusState` loading/empty/error/retry states.
  - Wired `/revision` to `RevisionPage` in `frontend/src/App.tsx` and updated the `/revision` description in `frontend/src/routes.ts`.
  - Added frontend tests in `frontend/src/shell.test.ts` (`22/22` passing) and verified `tsc -b && vite build` (`4.70s`).
  - Updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `npm test`: `22/22` passing.
  - `npm run build`: `tsc -b && vite build` succeeded (`4.70s`).

### P14-T05 — Quick Revision Final Verification and Phase Exit Gate
- **Status**: Complete (**P14-T05 — PASS; Phase 14 — CLOSED**)
- **Verification**:
  - Backend: `python -m unittest discover -s tests` — `Ran 149 tests in 51.041s — OK (skipped=1)`.
  - Frontend: `npm test` — `22/22` passing; `npm run build` (`tsc -b && vite build`) — succeeded in `3.67s`.
  - Privacy, Neutrality & Migrations: Verified published-canonical-only aggregation, explicit `empty_sections`, strictly separated conceptual/Python/C++ mastery & recurring mistakes, read-only GET endpoints, explicit-only `revision.activity.completed` (`outcome_status="recorded"`) with zero mastery inflation/dilution, non-canonical AI recap (`summary_revision` / `quick_revision_summary` v1) + all 5 deterministic fallbacks, zero cloud AI fallback, zero Phase 14 DB migrations (`0008_code_library` remains head), and zero browser storage of revision/profile data.
  - Unverified in this automated run: interactive live browser rendering and live Ollama runtime inference.

### P15-T01 — Design Personalized Revision Architecture
- **Status**: Complete (Design Only — awaiting review before implementation)
- **Changes**:
  - Created `docs/PERSONALIZED_REVISION_DESIGN.md` covering evidence-driven selection, conceptual vs. practical coding distinction, strict Python 3.12 / C++20 separation, prerequisite-first boosting, 5-tier deterministic ranking, 24-hour post-revision cooldown & progressive refresh intervals (`14d -> 21d -> 30d`), cold-start handling, neutral revision activity preservation, local-only optional AI explanations with deterministic fallback, proposed `/api/revision/personalized/{queue,explain}` endpoints/schemas, `/revision` frontend integration, privacy safeguards, testing strategy, and MVP vs. deferred scope.
  - Confirmed no new database tables/migrations and no new ADRs are required for Phase 15 MVP.
  - Updated `docs/FEATURE_STATUS.md` and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Design-only task; no code or database migrations modified.

### P15-T02 — Implement Personalized Revision Backend Service
- **Status**: Complete
- **Changes**:
  - Created `backend/app/schemas/personalized_revision.py` with strict `ConfigDict(extra="forbid")` schemas (`PersonalizedRevisionItem`, `PersonalizedRevisionQueueResponse`, `PersonalizedRevisionExplainRequest`, `PersonalizedRevisionAIOutput`, `PersonalizedRevisionExplainResponse`).
  - Registered immutable `personalized_revision_explain` v1 prompt template in `backend/app/services/prompt_templates.py`.
  - Created `backend/app/services/personalized_revision_service.py` implementing deterministic read-only `build_personalized_revision_queue()` (5 ranking tiers, strict conceptual/Python/C++ separation, conceptual-vs-practical gap detection, prerequisite-first boost & cycle-safe depth, 24h post-revision cooldown with negative-event override, progressive refresh intervals `14d -> 21d -> 30d`, `Recommendation` dismiss/defer suppression, cold-start non-fabrication) and optional local AI `explain_personalized_revision_item()` (`ai_admission.admit()`, `OllamaProvider`, `build_trusted_provenance()`, `log_ai_event()`, deterministic fallback).
  - Created `backend/tests/test_personalized_revision_service.py` (`8/8` passing).
  - Updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `python -m unittest tests.test_personalized_revision_service -v`: `8/8` passing.
  - `python -m unittest discover -s tests`: `Ran 157 tests in 52.480s — OK (skipped=1)`.
  - Zero database migrations added (`0008_code_library` remains head).

### P15-T03 — Implement Personalized Revision API
- **Status**: Complete
- **Changes**:
  - Added `GET /api/revision/personalized/queue` (`language_slug?`, `limit` `1..20`, `include_suppressed` default `false`) and `POST /api/revision/personalized/explain` to `backend/app/api/revision.py`, guarded by `_require_student(db)` with sanitized structured error responses (`404 STUDENT_NOT_FOUND`, `404 REVISION_TARGET_NOT_FOUND`).
  - Preserved all existing Quick Revision endpoints (`/api/revision/{catalog,sheet,activity,ai-summary}`) unchanged.
  - Created `backend/tests/test_personalized_revision_api.py` (`4/4` passing).
  - Updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `python -m unittest tests.test_personalized_revision_api -v`: `4/4` passing.
  - `python -m unittest discover -s tests`: `Ran 161 tests in 46.870s — OK (skipped=1)`.
  - Zero database migrations added (`0008_code_library` remains head).

### P15-T04 — Implement Personalized Revision Frontend
- **Status**: Complete
- **Changes**:
  - Added typed `fetchPersonalizedRevisionQueue` and `requestPersonalizedRevisionExplain` client functions and interfaces to `frontend/src/api/client.ts`.
  - Added pure formatting helpers (`formatPersonalizedTierLabel`, `formatPersonalizedFocusMode`, `formatPersonalizedLanguageScope`, `formatPersonalizedReasonCode`, `formatPersonalizedSuppressionReason`) to `frontend/src/revisionHelpers.ts`.
  - Integrated a clearly separated **For You (Personalized Queue)** tab into `frontend/src/components/RevisionPage.tsx` alongside the preserved **Browse Full Catalog** view: displays ranked items, priority tier/score, conceptual/Python/C++ scope, focus mode, reason summary & readable reason codes, prerequisite hints, cold-start/empty/suppressed states, read-only "Open Revision Sheet" reuse, explicit "Explain Why (Local AI)" with non-canonical AI/deterministic-fallback labeling, and automatic queue refresh after explicit "Mark Revised". Zero browser storage used.
  - Added frontend tests in `frontend/src/shell.test.ts` (`24/24` passing) and verified `tsc -b && vite build` (`3.75s`).
  - Updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `npm test`: `24/24` passing.
  - `npm run build`: `tsc -b && vite build` succeeded (`3.75s`).

### P15-T05 — Personalized Revision Final Verification and Phase 15 Exit Gate
- **Status**: Complete (**P15-T05 — PASS; Phase 15 — CLOSED**)
- **Verification**:
  - Backend: `python -m unittest discover -s tests` — `Ran 161 tests in 47.411s — OK (skipped=1)`.
  - Frontend: `npm test` — `24/24` passing; `npm run build` (`tsc -b && vite build`) — succeeded in `3.74s`.
  - Privacy, Neutrality & Migrations: Verified deterministic 5-tier ranking, strict conceptual/Python/C++ separation, prerequisite boost & cycle safety, 24h cooldown + negative-event override, progressive refresh intervals (`14d -> 21d -> 30d`), Recommendation dismiss/defer suppression, read-only GET queue, active-student isolation, explicit-only neutral `revision.activity.completed` (`outcome_status="recorded"`), non-canonical local AI explanations + all 5 deterministic fallbacks, zero cloud AI fallback, zero Phase 15 DB migrations (`0008_code_library` remains head), and zero browser storage of revision/profile data.
  - Unverified in this automated run: interactive live browser rendering and live Ollama runtime inference.

### P16-T01 — Design Learning Analytics Architecture
- **Status**: Complete (Design Only — awaiting review before implementation)
- **Changes**:
  - Created `docs/LEARNING_ANALYTICS_DESIGN.md` defining analytics scope, authoritative data sources, deterministic metric definitions & double-counting/neutral-activity safeguards, trend analysis rules (`insufficient_history` when `< 2` snapshots), strict active-student isolation & data minimization (zero chat transcripts, raw code, or `details_json` exposure), read-only `analytics_service.py` + `GET /api/analytics/overview` contract, zero DB migrations (`0008_code_library` remains head), `/analytics` UI design, and Phase 16 task breakdown (`P16-T01`–`P16-T05`).
  - Updated `docs/FEATURE_STATUS.md` and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Design-only task; read-only inspections performed on existing routes, profile API, models, and event service.

### P16-T02 — Implement Learning Analytics Backend Service
- **Status**: Complete
- **Changes**:
  - Created `backend/app/schemas/analytics.py` with strict `ConfigDict(extra="forbid")` schemas (`LearningAnalyticsResponse`, `AnalyticsSummary`, `AnalyticsActivityOverview`, `AnalyticsLanguageBreakdown`, `AnalyticsMasteryDistribution`, `AnalyticsInsightItem`, `AnalyticsMistakesOverview`, `AnalyticsTrendsOverview`).
  - Created `backend/app/services/analytics_service.py` implementing strictly read-only `get_learning_analytics_overview()` scoped to `student_id`, selecting only non-sensitive scalar columns from `LearningEvent` (never `details_json` or `metadata_json`), deduplicating by `LearningEvent.id`, excluding neutral revision/hint events from assessed metrics, separating conceptual/Python/C++ and theoretical/practical scores, and enforcing `insufficient_history` / `insufficient_evidence` thresholds.
  - Created `backend/tests/test_analytics_service.py` (`4/4` passing).
  - Updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `python -m unittest tests.test_analytics_service -v`: `4/4` passing (`1.284s`).
  - `python -m unittest discover -s tests`: `Ran 165 tests in 62.751s — OK (skipped=1)`.
  - Zero database migrations added (`0008_code_library` remains head).

### P16-T03 — Implement Learning Analytics API
- **Status**: Complete
- **Changes**:
  - Created `backend/app/api/analytics.py` exposing `GET /api/analytics/overview` (`window` default `"30d"`, optional `language_slug`), guarded by `_require_student(db)` and delegating all calculations to `get_learning_analytics_overview()`.
  - Registered `analytics_router` in `backend/app/main.py`.
  - Created `backend/tests/test_analytics_api.py` (`3/3` passing).
  - Updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `python -m unittest tests.test_analytics_api -v`: `3/3` passing (`0.707s`).
  - `python -m unittest discover -s tests`: `Ran 168 tests in 59.950s — OK (skipped=1)`.
  - Zero database migrations added (`0008_code_library` remains head).

### P16-T04 — Implement Learning Analytics Frontend
- **Status**: Complete
- **Changes**:
  - Added typed `LearningAnalyticsResponse` interfaces and `fetchLearningAnalyticsOverview()` to `frontend/src/api/client.ts`.
  - Created `frontend/src/analyticsHelpers.ts` with pure formatting helpers for windows, language scopes, null/insufficient-evidence ratios, and trend deltas.
  - Created `frontend/src/components/AnalyticsPage.tsx` and wired `/analytics` in `frontend/src/App.tsx` & `frontend/src/routes.ts`: supports `7d`/`30d`/`90d`/`all` and `conceptual`/`python`/`cpp` filters, displays theory-vs-practice overview, accessible activity-over-time table with neutral revision/hint separation, separated Conceptual/Python 3.12/C++20 skill cards, mastery distribution, longitudinal trends, strengths/improvement areas, recurring mistakes, and `StatusState` loading/empty/error/retry states. Zero browser storage used.
  - Added unit tests in `frontend/src/shell.test.ts` (`26/26` passing) and verified `tsc -b && vite build` (`3.80s`).
  - Updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `npm test`: `26/26` passing.
  - `npm run build`: `tsc -b && vite build` succeeded (`3.80s`).

### P16-T05 — Verify Learning Analytics and Close Phase 16
- **Status**: Complete (**P16-T05 — PASS; Phase 16 — CLOSED**)
- **Verification**:
  - Backend: `python -m unittest discover -s tests` — `Ran 168 tests in 60.571s — OK (skipped=1)`.
  - Frontend: `npm test` — `26/26` passing; `npm run build` (`tsc -b && vite build`) — succeeded in `4.67s`.
  - Privacy, Isolation & Migrations: Verified active-student scoping (`_require_student`), zero `details_json`/`metadata_json`/raw code/chat transcript exposure, distinct `LearningEvent.id` counting, neutral revision/hint exclusion from mastery, separated Conceptual/Python/C++ and theoretical/practical metrics, `insufficient_history`/`insufficient_evidence` thresholds, read-only GET behavior, zero Phase 16 DB migrations (`0008_code_library` remains head), and zero browser storage in `AnalyticsPage.tsx` and `analyticsHelpers.ts`.
  - Unverified in this automated run: interactive live browser rendering of `/analytics`.

### P17-T01 — Design Settings and Preferences Architecture
- **Status**: Complete (Design Only — awaiting review before implementation)
- **Changes**:
  - Created `docs/SETTINGS_PREFERENCES_DESIGN.md` defining the boundary between student-editable preferences (`students`, `student_settings`) and environment-controlled runtime/security settings (`config.py`, sandbox isolation), strict `extra="forbid"` + safe path validation, reuse of `/api/student`, `/api/settings`, `/api/ai/{status,test}`, and `/api/backup`, proposed `GET /api/settings/runtime` and `POST /api/settings/reset` endpoints, zero DB migrations (`0008_code_library` remains head), upgraded `/settings` UI, and Phase 17 task breakdown (`P17-T01`–`P17-T05`).
  - Updated `docs/FEATURE_STATUS.md` and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Design-only task; read-only inspections performed on `models/student.py`, `schemas/student.py`, `api/settings.py`, `api/student.py`, `api/ai.py`, `api/backup.py`, `config.py`, and `SettingsPage.tsx`.

### P17-T02 — Implement Settings and Preferences Backend
- **Status**: Complete
- **Changes**:
  - Hardened `backend/app/schemas/student.py` (`ConfigDict(extra="forbid")` on `StudentCreate`, `StudentUpdate`, `SettingsUpdate`; blank `display_name` rejection; safe path validation on `workspace_dir` and `backup_dir` rejecting `..`, null bytes, and control chars; added `RuntimeSettingsSummaryResponse`).
  - Added `reset_settings()` to `backend/app/repositories/student_repo.py`.
  - Added `POST /api/settings/reset` and sanitized read-only `GET /api/settings/runtime` to `backend/app/api/settings.py`.
  - Created `backend/tests/test_settings_preferences_api.py` (`4/4` passing).
  - Updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `python -m unittest tests.test_settings_preferences_api -v`: `4/4` passing (`0.854s`).
  - `python -m unittest discover -s tests`: `Ran 172 tests in 71.685s — OK (skipped=1)`.
  - Zero database migrations added (`0008_code_library` remains head).

### P17-T03 — Implement Settings and Preferences Frontend
- **Status**: Complete
- **Changes**:
  - Added typed `RuntimeSettingsSummary`, `AIDiagnosticResponse`, `LocalBackupResponse` and client functions (`patchStudent`, `fetchRuntimeSettings`, `resetStudentSettings`, `runAiDiagnosticTest`, `createLocalBackup`) to `frontend/src/api/client.ts`.
  - Created `frontend/src/settingsHelpers.ts` (`validateDisplayName`, `validateSafeDirPreference`, `formatBackupSize`).
  - Upgraded `frontend/src/components/SettingsPage.tsx` and wired `student` + reset/update callbacks in `frontend/src/App.tsx` & `frontend/src/routes.ts`: supports `display_name`, theme, explanation style, difficulty, language, safe workspace/backup directory preferences, inline-confirmed **Reset Preferences**, read-only **Local AI & Sandbox Runtime** panel with **Test Local AI**, **Create Local Backup**, and persistent-vs-temporary data privacy notice.
  - Added unit tests in `frontend/src/shell.test.ts` (`28/28` passing) and verified `tsc -b && vite build` (`3.77s`).
  - Updated `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - `npm test`: `28/28` passing.
  - `npm run build`: `tsc -b && vite build` succeeded (`3.77s`).

### P17-T04 — Verify Settings and Close Phase 17
- **Status**: Complete (**P17-T04 — PASS; Phase 17 — CLOSED**)
- **Verification**:
  - Backend: `python -m unittest discover -s tests` — `Ran 172 tests in 51.608s — OK (skipped=1)`.
  - Frontend: `npm test` — `28/28` passing; `npm run build` (`tsc -b && vite build`) — succeeded in `4.39s`.
  - Security, Privacy & Migrations: Verified `ConfigDict(extra="forbid")`, safe `workspace_dir`/`backup_dir` validation (rejecting `..`, null bytes, control chars), read-only sanitized `GET /api/settings/runtime` (no secrets, no raw paths, `cloud_ai_fallback_enabled=false`, `sandbox_isolation_enforced=true`), `POST /api/settings/reset` preserving learning history/profile/code library, zero Phase 17 DB migrations (`0008_code_library` remains head), and zero unapproved browser storage.
  - Updated 17-module MVP audit table in `docs/FEATURE_STATUS.md`.
  - Unverified in this automated run: interactive live browser rendering, live local Ollama runtime inference, and live WSL2/Podman container isolation.

### P1 — Fix Local AI Structured Output Contract
- **Status**: Complete
- **Changes**:
  - Added strict `AIModelContentOutput` (`ConfigDict(extra="forbid")`, non-blank `summary_text`, `structured_items`, optional `error_message`) to `backend/app/schemas/ai.py` to separate model-generated content from backend-owned `AITaskResponse` envelope/provenance.
  - Added `parse_ai_model_content()` and `build_validated_ai_task_response()` to `backend/app/services/ai_response_parser.py` (preserving `parse_ai_task_response()` for backwards-compatible strict full-envelope validation while never trusting model-generated provenance).
  - Added optional `response_format: Literal["json"] | None = None` to `LLMRequest` and `"format": "json"` support to `OllamaProvider.generate()` in `backend/app/services/llm_provider.py`.
  - Updated `run_tutor_generation()` in `backend/app/services/tutor_orchestrator.py` to request JSON mode, parse content via `parse_ai_model_content()`, and construct authoritative `AITaskResponse` with backend-generated `task_family`, `validation_status="valid"`, and `build_trusted_provenance()`.
  - Updated all 6 affected prompt templates (`tutor_explain`, `lecture_generate`, `chat_reply`, `chat_summarize`, `temp_chat_reply`, `temp_chat_extract_insights`) in `backend/app/services/prompt_templates.py` to specify exact JSON keys (`summary_text`, `structured_items`) and forbid extra keys.
  - Added `backend/tests/test_ai_structured_output_contract.py` (`6` tests).
  - Updated `docs/TESTING.md` and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Focused suite: `22/22` passing (`2.313s`).
  - Live local Ollama (`qwen2.5-coder:7b`) `temp_chat_reply` smoke verification: passed (`validation_status="valid"`, `template_id="temp_chat_reply"`).
  - Complete backend suite: `Ran 178 tests in 58.133s — OK (skipped=1)`.

### P2 — Fix OllamaProvider.generate() Caller Integration
- **Status**: Complete
- **Changes**:
  - Removed invalid `await` on synchronous `LLMProvider.generate()` and enabled `response_format="json"` in `backend/app/services/revision_service.py` and `backend/app/services/personalized_revision_service.py`.
  - Fixed `backend/app/services/hint_service.py` (`OllamaProvider(timeout_seconds=20.0).generate(LLMRequest(prompt=prompt))`, reading `.text`, narrowing fallback catch to `(AIAdmissionBusyError, LLMProviderError, TimeoutError)`).
  - Fixed `backend/app/api/recommendations.py` (`OllamaProvider(timeout_seconds=15.0).generate(LLMRequest(prompt=prompt))`, reading `.text`, narrowing fallback catch to `(AIAdmissionBusyError, LLMProviderError, TimeoutError)`).
  - Updated test doubles across `test_revision_service.py`, `test_revision_api.py`, `test_personalized_revision_service.py`, `test_personalized_revision_api.py`, `test_hint_api.py`, and `test_recommendation_explain.py` to match the real synchronous `LLMRequest -> LLMResponse` contract, and added `backend/tests/test_ollama_caller_integration.py` exercising the real `OllamaProvider.generate()` across all 4 callers.
  - Updated `docs/TESTING.md` and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Focused suite: `29/29` passing (`7.387s`).
  - Live local Ollama (`qwen2.5-coder:7b`): all 4 workflows succeeded with `source="ai"`.
  - Complete backend suite: `Ran 179 tests in 82.514s — OK (skipped=1)`.

### P3 — Harden Runtime Health Checks and Frontend API Errors
- **Status**: Complete
- **Changes**:
  - Hardened `GET /api/health` in `backend/app/api/health.py` with strict `HealthResponse` (`ConfigDict(extra="forbid")`), read-only SQLite connectivity check (`mode=ro`), `alembic_version` presence check, and current-vs-expected Alembic migration head comparison (`status="ok"` only when connected and at head; `"degraded"` otherwise). Removed raw filesystem `database_path` exposure and never creates or auto-migrates databases.
  - Added `backend/tests/test_health_api.py` (`4/4` passing).
  - Unified frontend API error extraction via `parseApiErrorResponse()` in `frontend/src/api/client.ts` (shared by `apiRequest` and `recRequestJson`), handling `detail`, `detail.message`, `detail.code`, `detail.error_code`, validation arrays, and non-JSON/HTML errors without dumping raw JSON strings.
  - Updated `HealthResponse` in `frontend/src/healthState.ts` and surfaced schema-not-ready warning in `frontend/src/App.tsx`.
  - Added frontend error-parsing tests in `frontend/src/shell.test.ts` (`29/29` passing).
  - Updated `docs/TESTING.md` and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Backend: `test_health_api` (`4/4`); full suite `Ran 183 tests in 61.242s — OK (skipped=1)`.
  - Frontend: `npm test` (`29/29`); `npm run build` (`tsc -b && vite build`, `3.98s`).
  - Database / Migrations: Untouched (`0008_code_library` head).

### WS-01-T05 — Implement the Global AI Status Indicator
- **Status**: Complete
- **Changes**:
  - Added typed `LLMAvailabilityResponse` and `fetchAiStatus()` (`GET /api/ai/status`) to `frontend/src/api/client.ts`.
  - Created `frontend/src/aiStatus.ts` with pure status interpretation (`checking`, `available`, `degraded`, `unavailable`, `error`), `checkLocalAiStatus()`, and responsive/accessible `getAiStatusPresentation()` scoped strictly to the current frontend instance's local check (no backend-wide occupancy claims).
  - Integrated shared `aiStatus` state into `frontend/src/workspaceState.ts` and `refreshAiStatus()` (single initial check + in-flight deduplication, zero polling, zero `localStorage`/`sessionStorage` persistence) into `frontend/src/workspaceContext.tsx`, passing `apiBase` from `frontend/src/App.tsx`.
  - Created `frontend/src/components/workspace/GlobalAiStatusPill.tsx`, integrated it into `frontend/src/components/workspace/WorkspaceTopBar.tsx`, and added theme-consistent responsive styles in `frontend/src/index.css`.
  - Added 4 automated tests in `frontend/src/shell.test.ts` covering initial checking state, non-blocking navigation, zero storage persistence, API status interpretation (`ready`, `model_missing`, `runtime_unavailable`, `status_error`, malformed), network/HTTP error recovery via manual refresh, accessible labeling, and desktop/tablet/mobile presentation.
- **Verification**:
  - Frontend tests: `npm test` — `42/42` passing (`226.8ms`).
  - Frontend build: `npm run build` (`tsc -b && vite build`) — succeeded (`3.86s`).
  - Backend / DB / Migrations: Untouched (frontend-only).

### WS-01-T06 — Implement the Personalized Today's Focus Landing View
- **Status**: Complete
- **Changes**:
  - Created `frontend/src/todayFocus.ts` with independent section state helpers (`loading`, `ready`, `empty`, `unavailable`, `error`), `loadTodayRecommendations()` (`GET /api/recommendations`), `loadTodayRevisionQueue()` (`GET /api/revision/personalized/queue`), strict missing-vs-zero formatters (`formatNullablePercent`, `formatNullableCount`, `formatRecommendationPriority`, `formatEvidenceSummaryText`), and workspace navigation resolvers (`resolveRecommendationNavigation`, `resolveRevisionNavigation`).
  - Replaced the generic module grid in `frontend/src/components/workspace/WorkspaceHomeView.tsx` with the personalized **Today's Focus** landing view showing server-provided recommendations and personalized revision items, workspace quick actions (including Coding Drawer and Right Panel Profile/Hints tabs), independent loading/empty/unavailable/error states with per-section Retry, and a non-blocking notice when local AI is unavailable.
  - Updated `frontend/src/App.tsx` to pass `apiBase`, `backend`, and `onRetryBackend` to `WorkspaceHomeView`.
  - Added responsive 2-column/1-column layout and theme-consistent styles in `frontend/src/index.css`.
  - Added 4 automated tests in `frontend/src/shell.test.ts` covering recommendations loading/empty/error/503/retry, personalized revision queue loading/language scope/cooldown/retry, missing-vs-zero data formatting, navigation target resolution, and non-blocking behavior when local AI is unavailable.
- **Verification**:
  - Frontend tests: `npm test` — `46/46` passing (`241.4ms`).
  - Frontend build: `npm run build` (`tsc -b && vite build`) — succeeded (`3.96s`).
  - Backend / DB / Migrations: Untouched (frontend-only).

### WS-01-F1 — Minor Workspace Accessibility and Defensive Cleanup
- **Status**: Complete
- **Changes**:
  - Identified the exact two form controls behind Chrome DevTools' `A form field element should have an id or name attribute (count: 2)` advisory on `/` inside `frontend/src/components/TempChatPage.tsx` (mounted in the default `temp-chat` Right Panel tab): the optional topic `<select>` and the message `<textarea>`. Added stable `id` (prefixed by `compact ? "workspace-temp-chat" : "temp-chat"` to avoid duplicate IDs when `/temp-chat` is open simultaneously), `name`, and explicit `<label htmlFor>` associations to both controls (and to the conditional insight selection checkboxes).
  - Hardened `filterCodeLibraryByQuery()` in `frontend/src/workspaceLeftHelpers.ts` with `Array.isArray(entry.tags)` and string guards while preserving the `CodeLibraryEntry` contract and normal search behavior.
  - Added a focused unit test in `frontend/src/shell.test.ts` verifying missing/malformed `tags` handling alongside normal title/tag/language filtering.
- **Verification**:
  - Frontend tests: `npm test` — `47/47` passing (`654.0ms`).
  - Frontend build: `npm run build` (`tsc -b && vite build`) — succeeded (`9.23s`).
  - Backend / DB / Migrations: Untouched.

### WS-02-T01 — Open-Topic Database Foundation and Persistence
- **Status**: Complete
- **Changes**:
  - Updated `TopicConversation` and `GeneratedLecture` in `backend/app/models/ai_tutor.py` with nullable `topic_id` (`FK topics.id`), `custom_topic_title`, `language_slug` (`python`/`cpp` check), `detected_concept_slugs_json`, `custom_concept_labels_json` (server default `'[]'`), topic-or-custom-title check constraints, `GeneratedLecture.conversation_id` (`FK topic_conversations.id`, `ondelete="SET NULL"`), and new indexes (`ix_topic_conversations_student_lang_updated`, `ix_generated_lectures_conversation_created`).
  - Created Alembic migration `backend/alembic/versions/0009_open_topic_workspace.py` using SQLite `batch_alter_table(..., recreate="always")`, safe `'[]'` server defaults, and a **fail-closed `downgrade()`** guard raising `RuntimeError` with exact row counts if any `topic_id IS NULL` records exist in `topic_conversations` or `generated_lectures`.
  - Updated `backend/app/services/tutor_persistence.py` for canonical + open-topic conversations and lectures, lecture-to-conversation linkage, `rename_conversation()`, `confirm_conversation_concepts()` (strictly validating active canonical `Concept.slug`s without creating canonical rows), and `q` + `language_slug` filtering in `list_conversations()`.
  - Updated `backend/tests/test_db_lifecycle.py` expected revision head to `0009_open_topic_workspace` and created `backend/tests/test_open_topic_migration_and_persistence.py` (4 comprehensive tests).
- **Verification**:
  - Focused suite (`test_open_topic_migration_and_persistence`, `test_tutor_persistence`, `test_db_lifecycle`): `10/10` passing (`3.802s`).
  - Full backend suite (`unittest discover -s tests`): `Ran 187 tests in 60.865s — OK (skipped=1)`.

### WS-02-T02 — Topic Detection, Profile-Aware Context & Tutor APIs
- **Status**: Complete
- **Changes**:
  - Created `backend/app/services/topic_detection.py` (`detect_topic_and_concepts()`, `generate_auto_title()`, `infer_language_slug()`): deterministic-first matching against active `topics`/`concepts` without mutating canonical tables, optional non-blocking AI enrichment with clean fallback on unavailable/timeout/malformed responses, and separation of unconfirmed `suggested_concept_slugs` from confirmed concepts and `custom_concept_labels`.
  - Extended `backend/app/services/ai_context.py` (`OpenTopicContextRef`, `ProfileContextSummary`, `format_profile_context_for_prompt()`) with bounded `ConceptMasteryRecord` and unresolved `RecurringMistakeRecord` summaries preserving theoretical vs. practical scores, Python vs. C++ language isolation, student ownership, and Temporary Chat exclusion.
  - Extended `backend/app/schemas/tutor.py` and `backend/app/api/tutor.py` for open-topic conversations (`POST /api/tutor/conversations` with auto-titling and optional prompt/custom topic), `GET /api/tutor/conversations` (`q` + `language_slug` search), `PATCH /api/tutor/conversations/{id}` (rename), `POST /api/tutor/conversations/{id}/confirm-concepts` (explicit confirmation), `POST /api/tutor/detect-topic`, open-topic `/explain` and `/lectures` (with `conversation_id` linkage and `GET /lectures?conversation_id=...`), and open-topic message/summary turns.
  - Extended `backend/app/schemas/temp_chat.py` and `backend/app/api/temp_chat.py` to accept optional `topic_title` and `language_slug` across `/reply`, `/extract-insights`, and `/approve-insights` while preserving zero SQLite transcript persistence and zero transcript logging.
  - Added `backend/tests/test_ws02_open_topic_apis.py` (6 tests).
- **Verification**:
  - Focused suite (`test_ws02_open_topic_apis`, `test_tutor_api`, `test_temp_chat_api`, `test_open_topic_migration_and_persistence`, `test_db_lifecycle`): `20/20` passing (`7.157s`).
  - Full backend suite (`unittest discover -s tests`): `Ran 193 tests in 62.755s — OK (skipped=1)`.

### WS-02-T03 — Integrated Open-Topic Workspace & Usability Improvements
- **Status**: Complete
- **Changes**:
  - Updated `frontend/src/api/client.ts` with open-topic `TutorExplainRequest`, `LectureGenerateRequest`, `GeneratedLectureResponse`, `ConversationCreateRequest`, `ConversationResponse`, `listConversations({ q, language_slug })`, `listLectures({ conversation_id })`, `renameConversation()`, `confirmConversationConcepts()`, and `TempChat*Request` `topic_title`/`language_slug` fields (preserving legacy positional signatures).
  - Created `frontend/src/openTopicHelpers.ts` (`buildOpenTopicConversationPayload`, `validateConversationRename`, `mergeConfirmedConcepts`, `getPendingSuggestedConcepts`, `resolveTempChatInheritedContext`, `buildHintContextSummary`).
  - Extended `frontend/src/workspaceState.ts` and `frontend/src/workspaceContext.tsx` with non-persisted `selectedCustomTopicTitle` and `conversationRefreshToken`.
  - Updated `frontend/src/components/workspace/WorkspaceLeftNav.tsx` with debounced backend `q` + `language_slug` conversation search, `+ New Chat` action, and open-topic/language badges.
  - Created `frontend/src/components/ConversationHeaderExtras.tsx` and integrated it into `frontend/src/components/TutorPage.tsx`, `frontend/src/components/ChatHistoryPage.tsx`, and `frontend/src/App.tsx`: frictionless open-topic + canonical chat creation (auto-titled, no mandatory title), removed obsolete Phase 7 notice and duplicated inner conversation sidebar, inline rename, explicit concept confirmation separating confirmed vs. unconfirmed suggestions, and conversation-linked lectures.
  - Streamlined `TempChatPage.tsx` (automatic workspace topic/language inheritance with toggleable override, zero browser storage), `HintPanel.tsx` (automatic workspace language + Coding Drawer code attachment, `"Customize hint context"` disclosure, preserved Level 4 confirmation), `CodingLabPage.tsx` (Save to Library disclosure), and `WorkspaceHomeView.tsx` (3 primary quick actions), plus responsive styles in `frontend/src/index.css`.
  - Added 3 focused test suites in `frontend/src/shell.test.ts` (`50/50` passing).
- **Verification**:
  - Frontend tests: `npm test` — `50/50` passing (`264.5ms`).
  - Production build: `npm run build` (`tsc -b && vite build`) — succeeded (`3.91s`).
  - Backend / DB / Migrations: Untouched.

### WS-02-T04 — Complete Integration, Regression & Browser Verification
- **Status**: Complete (**WS-02-T04 — PASS; WS-02 — CLOSED**)
- **Verification**:
  - Database & Migrations: Alembic head confirmed `0009_open_topic_workspace`; local runtime DB upgraded cleanly from `0008_code_library` to `0009_open_topic_workspace` (`PRAGMA integrity_check=ok`, `PRAGMA foreign_key_check=[]`); disposable-DB upgrade/downgrade and fail-closed `RuntimeError` guard verified.
  - Full Backend Suite: `Ran 193 tests in 64.197s — OK (skipped=1)`.
  - Live Local Ollama (`qwen2.5-coder:7b`): `check_status()` `ready`; `detect_topic_and_concepts(..., use_ai=True)` returned `ai_enriched` (cold `20.28s`, warm `7.57s`) with zero canonical curriculum writes.
  - Frontend Suite & Build: `npm test` (`50/50` passing); `npm run build` (`tsc -b && vite build` in `10.06s`).
  - Live Chrome Verification: Open-topic & canonical creation, search/filter, inline rename, explicit concept confirmation, Temporary Chat context inheritance/override/ephemerality, Hint/Coding Lab/HomeView usability improvements, responsive layout (`1440x900`, `1024x768`, `390x844`), privacy (`localStorage` theme + layout only, `sessionStorage` empty), and zero Study Buddy console errors or form-field advisories passed. (`POST /api/tutor/lectures` hit a live Ollama `504` timeout during browser check; covered by automated tests.)
  - Documentation updated: `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.

### WS-03-T01 — Prerequisite Awareness & Cross-Language Knowledge Transfer
- **Status**: Complete
- **Changes**:
  - Added `backend/app/schemas/prerequisite.py` (`PrerequisiteReadinessItem`, `TopicReadinessResponse`), `backend/app/services/prerequisite_readiness.py` (`resolve_topic_readiness()`), and `GET /api/curriculum/topics/{topic_slug}/readiness` in `backend/app/api/curriculum.py`: cycle-safe BFS over `TopicPrerequisite`, authoritative 4-state classification (`known`, `developing`, `insufficient_evidence`, `unknown`), missing-vs-insufficient distinction, theoretical vs. language-specific practical separation, strict Python/C++ isolation, and rejection of unconfirmed open-topic evidence.
  - Extended `backend/app/schemas/cross_language.py` (`CrossLanguageTransferItem`, `CrossLanguageTransferResponse`), created `backend/app/services/cross_language_transfer.py` (`resolve_cross_language_transfer()`), and added `GET /api/cross-language/transfer` in `backend/app/api/cross_language.py`: strictly read-only transfer grounded in active complete `TopicConcept` mappings with zero mastery copying.
  - Extended `backend/app/services/ai_context.py` (`ProfileContextSummary.transfer_notes`) to surface read-only cross-language prior familiarity notes without mixing other-language records into `concept_masteries`.
  - Updated `frontend/src/api/client.ts`, created `frontend/src/readinessHelpers.ts`, `frontend/src/components/PrerequisiteReadinessBanner.tsx`, and `frontend/src/components/CrossLanguageTransferCard.tsx`, and integrated both into `TutorPage.tsx`, `TopicsPage.tsx`, `App.tsx`, and `index.css`.
  - Added `backend/tests/test_ws03_readiness_and_transfer.py` (6 tests) and `WS-03-T01` tests in `frontend/src/shell.test.ts` (`51/51` passing).
- **Verification**:
  - Focused backend suite (`test_ws03_readiness_and_transfer`): `6/6` passing (`2.332s`).
  - Full backend suite (`unittest discover -s tests`): `Ran 199 tests in 66.281s — OK (skipped=1)`.
  - Frontend suite (`npm test`): `51/51` passing (`259.9ms`); `npm run build` (`tsc -b && vite build`) — succeeded (`3.98s`).
  - Database / Migrations: Untouched (`0009_open_topic_workspace` remains head).

### WS-03-T02 — Final Integration & Live Browser Verification
- **Status**: Complete (**WS-03-T02 — PASS; WS-03 — CLOSED**)
- **Verification**:
  - Full Backend Suite: `Ran 199 tests in 98.885s — OK (skipped=1)` (1 skipped Windows symlink privilege check).
  - Disposable-DB Verification: Confirmed `partial` mapping (`transfer_eligible=False`), C++-to-Python & Python-to-C++ separated mastery, language-neutral vs. language-specific readiness, zero AI/external HTTP imports in `prerequisite_readiness.py` and `cross_language_transfer.py`, and read-only `ConceptMasteryRecord` count.
  - Live Chrome Verification: Tested `/topics`, `/tutor`, `/recommendations`, `/revision`, and `/cross-language` against the real local backend (`127.0.0.1:8000`). Verified `PrerequisiteReadinessBanner` states (`Not Studied`, `Limited Evidence`), expandable details, `"Review Prerequisite"`, `"Study Prerequisite"`, `"Proceed Anyway"` (0 mutations), omission of `CrossLanguageTransferCard` when prior mastery is 0, `/topics/nonexistent-topic` graceful error state, `F5` context preservation, responsive layout (`1440x900`, `1024x768`, `390x844`, zero overflow), keyboard `Tab`/`Enter` focus navigation, and zero application console errors or unexpected API failures.
  - Data Integrity: Pre- and post-browser read-only snapshots of `study_buddy.db` (`0009_open_topic_workspace`) were identical (`students=1`, `concept_mastery_records=0`, `topic_completions=0`, `learning_events=3`, `topic_conversations=4`, `PRAGMA integrity_check=ok`, `PRAGMA foreign_key_check=[]`).
  - Frontend Suite & Build: `npm test` (`51/51` passing, `772.465ms`); `npm run build` (`tsc -b && vite build` in `8.51s`, `89` modules).
  - Documentation updated: `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.

### WS-04-T01 — Implement the Assessment Center (MCQ & Output Prediction)
- **Status**: Complete
- **Changes**:
  - Added `AssessmentSession`, `AssessmentItem`, and `AssessmentAttempt` in `backend/app/models/assessment.py`, exported in `backend/app/models/__init__.py`, and created Alembic migration `0010_assessments` (`backend/alembic/versions/0010_assessments.py`).
  - Updated `backend/tests/test_db_lifecycle.py` expected head to `0010_assessments` and extended `backend/app/services/curriculum_seed.py` with 15 curated canonical `question_item` records (MCQs and output-prediction items) across seeded topics.
  - Registered `assessment_mcq_generate` v1 in `backend/app/services/prompt_templates.py`, created `backend/app/schemas/assessment.py`, `backend/app/services/assessment_service.py` (canonical-first MCQs, curated-only output prediction, strict Pydantic validation with zero-evidence rejection, authoritative deterministic grading, idempotent `LearningEvent` emission), and `backend/app/api/assessments.py`, registered in `backend/app/main.py`.
  - Updated `frontend/src/api/client.ts`, created `frontend/src/assessmentHelpers.ts` and `frontend/src/components/AssessmentsPage.tsx`, and integrated into `App.tsx`, `TutorPage.tsx`, `TopicsPage.tsx`, `WorkspaceHomeView.tsx`, and `index.css`.
  - Added `backend/tests/test_ws04_assessments.py` (5 tests) and `WS-04-T01` tests in `frontend/src/shell.test.ts` (`52/52` passing).

### WS-04-T02 — Final Assessment Center Integration & Browser Verification
- **Status**: Complete (**WS-04-T02 — PASS; WS-04 — CLOSED**)
- **Verification**:
  - Database & Migration: Alembic head `0010_assessments`; disposable `0009 -> 0010 -> 0009 -> 0010` cycle passed preserving legacy rows; active `study_buddy.db` upgraded cleanly to `0010_assessments` (`content_items=22`, `PRAGMA integrity_check=ok`, `PRAGMA foreign_key_check=[]`).
  - Full Backend Suite: `Ran 204 tests in 157.189s — OK (skipped=1)` (1 skipped Windows symlink privilege check); zero `eval`/`exec`/`subprocess` in `assessment_service.py`.
  - Live Chrome Verification: Verified workspace entry points, pre-submission key hiding (`expected_answer=null`), MCQ & normalized output-prediction grading, graceful `503 NO_CURATED_OUTPUT_PREDICTION` fallback, `"Need a Hint?"`, next-step navigation, `F5` reload & session review, zero horizontal overflow (`1440x900`, `1024x768`, `390x844`), keyboard accessibility, and privacy (`localStorage` chrome-only, `sessionStorage` empty).
  - Evidence Audit: Post-browser SQLite audit confirmed 5 graded attempts matched 5 `LearningEvent`s (zero events for unanswered items), theoretical/tracing skill dimensions only (zero `code_execution`/`code_construction`), and Python-only `ConceptMasteryRecord` separation.
  - Frontend Suite & Build: `npm test` (`52/52` passing, `319.8401ms`); `npm run build` (`tsc -b && vite build` in `4.56s`, `91` modules).
  - Documentation updated: `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.

### WS-05-T01 — Implement Practical Coding Challenges
- **Status**: Complete
- **Changes**:
  - Updated `backend/app/models/assessment.py` (`AssessmentItem` `item_type='practical'`, `AssessmentAttempt` `passed`/`failed`/`draft_unexecuted`, iterative multi-attempt relationship) and created `backend/alembic/versions/0011_practical_challenges.py` with fail-closed `downgrade()`.
  - Updated `backend/tests/test_db_lifecycle.py` (`0011_practical_challenges`), `backend/tests/test_ws04_assessments.py`, and `backend/tests/test_curriculum_seed.py` (`28` seeded `ContentItem`/`ContentVersion` rows), and added 6 curated Python/C++ practical challenges (each with 2 visible + 2 hidden test cases) to `backend/app/services/curriculum_seed.py`.
  - Created `backend/app/schemas/challenge.py`, `backend/app/services/practical_challenge_service.py` (fail-closed `ContainerExecutionAdapter` integration, hidden test non-exposure, `coding.execution.attempted` & `coding.debugging.attempted` emission, idempotency), and `backend/app/api/challenges.py` (`/api/challenges/*`), registered in `backend/app/main.py`.
  - Fixed WS-04 topic/language mismatch in `backend/app/services/assessment_service.py` and `frontend/src/components/AssessmentsPage.tsx`.
  - Updated `frontend/src/api/client.ts`, created `frontend/src/challengeHelpers.ts`, integrated Practical Coding Challenges into `CodingLabPage.tsx` (preserving dirty-buffer guard, Code Library workflow, `HintPanel`, and Non-Executing Draft Mode), `WorkspaceCodingDrawer.tsx`, `TopicsPage.tsx`, `App.tsx`, and `index.css`.
  - Added `backend/tests/test_ws05_practical_challenges.py` (5 tests) and `WS-05-T01` tests in `frontend/src/shell.test.ts` (`53/53` passing).

### WS-05-T02 & WS-05-F1 — Practical Challenge Verification & Assessment Listing Regression Fix
- **Status**: Complete (**WS-05-F1 — PASS; WS-05 — CLOSED**)
- **Root Cause & Fix**:
  - `WS-05-T02` live Chrome verification caught `GET /api/assessments/sessions?limit=15` failing with an unhandled 500 after practical challenge sessions (`assessment_mode='practical'`) were persisted, because `list_assessment_sessions()` queried all `AssessmentSession` rows while `AssessmentSessionSummaryResponse` accepts only `'mcq' | 'output_prediction'`.
  - Updated `backend/app/services/assessment_service.py` (`ASSESSMENT_CENTER_MODES = ("mcq", "output_prediction")`) to filter in SQL before `ORDER BY`/`LIMIT` in `list_assessment_sessions()` and in `_load_owned_session()`.
  - Added `test_06_assessment_listing_filters_out_practical_sessions_with_pagination_and_ownership` to `backend/tests/test_ws05_practical_challenges.py`.
- **Verification**:
  - Focused backend (`test_ws04_assessments`, `test_ws05_practical_challenges`): `11/11` passing (`16.682s`).
  - Full backend suite (`unittest discover -s tests`): `Ran 210 tests in 201.986s — OK (skipped=1)`.
  - Frontend suite & build: `npm test` (`53/53` passing, `831.8324ms`); `npm run build` (`tsc -b && vite build` in `8.86s`, `92` modules).
  - Live Chrome regression: Verified practical challenge loading (`POST /api/challenges/sessions` `201`), `/assessments` (`GET /api/assessments/sessions?limit=15` `200`, MCQ & output-prediction history only), `"Start MCQ Check"` (`201`, WS-04 language fix), `"Start Output Prediction"` (`201`), `"Practice Coding Challenge"` drawer handoff, `/coding-lab` Non-Executing Draft Mode, and zero failed API requests across 34 requests.
  - Documentation updated: `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.


### WS-06-T01 — Sandbox Infrastructure Assessment and Java Integration Plan
- **Status**: Complete (Documentation-Only — Awaiting Owner Approval)
- **Changes**:
  - Created `docs/WS06_INFRASTRUCTURE_ASSESSMENT.md`: recorded read-only host environment inspection (`Windows 11 Home 10.0.26300`, `15.70 GiB` RAM / `5.08 GiB` free, `AMB-001` masked WMI virtualization flags with `HypervisorPresent: True`, WSL2/Podman/Docker not installed, `C:` `49.26 GB` free vs. `D:` `227.17 GB` free, host CPython `3.12.10` venv, MSYS2 GCC `14.2.0`, Oracle JDK `25.0.2`), audited `ContainerExecutionAdapter` and related services/tests/docs (identifying 8 hardening/production gaps for `WS-06-T03`), recommended **WSL2 + Podman (CLI)** on `D:` (`~4.5–5.8 GB` total footprint, `.wslconfig` `2GB` RAM cap) over Docker Desktop, and defined runtime image/safeguard specs for Python 3.12, C++20 (`gcc:14`), and Java 25 LTS (`eclipse-temurin:25-jdk`).
  - Created `docs/WS06_JAVA_INTEGRATION_PLAN.md`: audited all affected backend models (5 `CHECK` constraints across 4 tables), 13 schema modules, 11+ backend services/APIs, and 27 frontend files; specified Alembic `0012_java_language_support.py` (with fail-closed `downgrade()`), `Main.java` two-stage `javac`/`java` execution with JVM container limits, curated Java curriculum/challenges, `@codemirror/lang-java` offline integration, separated Java mastery/analytics/revision, 3-language pairwise cross-language transfer, and a phased `WS-06-T02`–`WS-06-T06` sequence.
  - Updated `docs/FEATURE_STATUS.md` and `docs/IMPLEMENTATION_LOG.md`.
- **Strict Boundaries Respected**: Zero system/WSL2/Podman/Docker/JDK installations, zero Windows/BIOS changes, zero DB migrations, zero source-code edits, and AI Code Analyzer remains deferred.


### WS-06-T02 — Install and Configure WSL2 + Podman Sandbox Infrastructure
- **Status**: Complete (Infrastructure & Security Verified — Application Remains Fail-Closed Until `WS-06-T03`)
- **Changes**:
  - Configured `%USERPROFILE%\.wslconfig` (`memory=2GB`, `processors=2`, `swap=1GB`), initialized `podman-machine-default` (`Podman 5.8.10`, `WSL 3.0.5.0`, kernel `6.18.58.1-1`), and moved WSL2 VM storage to `D:\Podman\wsldist\podman-machine-default` (`ext4.vhdx` `3.17 GB`; `D:` `224.00 GB` free, `C:` `49.18 GB` free).
  - Diagnosed WSL2 `/init` `cgroupfs` rootless limitation (`crun: open 'memory.max' for writing: No such file or directory`) and configured `podman machine set --rootful` inside the isolated VM while enforcing `--user=65534:65534`, `--cap-drop=ALL`, `--security-opt=no-new-privileges:true`, `--network=none`, and `--read-only` on all containers.
  - Pulled and digest-pinned `python:3.12-slim` (`3.12.16`), `gcc:14` (`14.4.0`), and `eclipse-temurin:25-jdk` (`25.0.5.1`) and verified non-root smoke tests, cgroup v2 limits, OOM `137` kill, `--network=none`, `podman rm -f` orphan cleanup, `D:` DrvFs `:ro` bind-mount isolation, and concurrent Ollama `qwen2.5-coder:7b` coexistence (`1.91 / 15.70 GiB` host free).
  - Updated `docs/WS06_INFRASTRUCTURE_ASSESSMENT.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Strict Boundaries Respected**: Zero application code, DB migration, grading, or frontend changes; Podman VM stopped after verification.


### WS-06-T03 — Harden Sandbox Execution and Integrate Java Support
- **Status**: Complete (**WS-06-T03 — PASS; WS-06 — CLOSED**)
- **Changes**:
  - **Hardened `ContainerExecutionAdapter` (`backend/app/config.py`, `backend/app/services/execution_adapter.py`)**: Externalized verified `WS-06-T02` SHA-256 image digests (`python:3.12-slim`, `gcc:14`, `eclipse-temurin:25-jdk`), added live runtime/image probes in `check_status()`, deterministic `--name` + `study_buddy.exec=true` label + `podman rm -f -t 0` immediate cleanup + `cleanup_orphan_containers()`, `--memory-swap=<memory>` + `--security-opt=no-new-privileges:true`, `_EXECUTION_SEMAPHORE = Semaphore(1)`, single-compile multi-test `execute_batch()` for C++20 and Java 25 (`Main.java` / `public class Main`, `-Xmx192m`, `-XX:+UseSerialGC`, `--memory=384m`, `--pids-limit=128`), and direct `g++` compile without `chmod` on DrvFs `/build`.
  - **Database, Schemas & Services (`0012_java_language_support.py`)**: Widened the 5 language `CHECK` constraints (`code_library_entries`, `topic_conversations`, `generated_lectures`, `assessment_sessions`, `assessment_items`) with fail-closed `downgrade()`, updated 13 schema modules and backend services (preserving `python`/`cpp`/`java`/`conceptual` mastery isolation and extending `cross_language_service`/`cross_language_transfer`/`ai_context` to 3-language pairwise support), and seeded Java 25 curriculum (3 topics, 3 MCQs, 2 output-prediction items, 3 practical challenges with 2 visible + 2 hidden tests each).
  - **Frontend (`frontend/`)**: Installed `@codemirror/lang-java` offline, updated `CodeMirrorEditor.tsx`, `workspaceState.ts` (`CODING_STARTER_CODE.java` + independent `codingBuffers.java`), `client.ts`, helpers, workspace shell/drawer/panels, and all language-aware pages including pairwise `CrossLanguagePage.tsx`.
  - **Tests & Docs**: Updated/added `test_execution_adapter.py` (`7/7`), `test_ws06_java_integration.py` (`3/3`), `shell.test.ts` (`54/54`), and updated `FEATURE_STATUS.md`, `TESTING.md`, `IMPLEMENTATION_LOG.md`, `WS06_INFRASTRUCTURE_ASSESSMENT.md`, and `WS06_JAVA_INTEGRATION_PLAN.md`.
- **Verification**:
  - Full backend suite: `Ran 216 tests in 243.603s — OK (skipped=1)`.
  - Frontend suite & build: `54/54` passing; `tsc -b && vite build` (`94` modules, `9.51s`).
  - Live Podman (`ContainerExecutionAdapter`): Python, C++20, and Java 25 pass/compile_error/runtime_error/timeout + `0` orphan cleanup + single-compile batch + Ollama coexistence passed.
  - Live Chrome: Verified unified workspace, independent Java buffer, Java challenges & hidden-test privacy, pairwise Cross-Language, Assessments, Code Library, Analytics, responsive viewports, and keyboard accessibility.

### WS-07 — Final Integration, Regression & Release Hardening
- **Status**: Complete (**WS-07 — PASS; MVP Release Baseline Established**)
- **Changes**:
  - **Sandbox & Backend Hardening**: Updated `ContainerExecutionAdapter._run_subprocess()` (`backend/app/services/execution_adapter.py`) to catch `BaseException` so `asyncio.CancelledError`/`KeyboardInterrupt` trigger `proc.kill()`, `podman rm -f -t 0`, thread joins, and semaphore release. Fixed `execute_coding_lab()` (`backend/app/services/coding_lab_service.py`) to pass `language_slug=req.language_slug`, `evidence_origin="execution_result"`, and a language-safe `topic_id` guard. Updated `submit_challenge_solution()` (`backend/app/services/practical_challenge_service.py`) to fail closed with `draft_unexecuted` when a requested language image is missing from `sandbox.supported_languages`.
  - **Hardening & Regression Tests**: Created `backend/tests/test_ws07_final_hardening.py` (`5/5` passing) covering `base -> 0012` / `0012 -> 0008 -> 0012` migrations, seeding idempotency, fail-closed `0012` guard, populated backup/restore + tamper/overwrite rejection, `BaseException` cancellation & orphan cleanup, Coding Lab language attribution, partial-image challenge handling, Temporary Chat privacy, open-topic/revision mastery non-inflation, and hidden-answer protection.
  - **Frontend Usability & Accessibility**: Updated `CodingLabPage.tsx` subtitle to include Python 3.12, C++20, and Java 25; added `id`/`name`/`htmlFor` associations and collapsible `<details>` for optional storage directories in `SettingsPage.tsx`; removed the redundant per-card `"Full Sheet"` button in `WorkspaceHomeView.tsx`.
  - **Documentation**: Reconciled `docs/FEATURE_STATUS.md`, `docs/ARCHITECTURE.md`, `docs/TESTING.md`, and `docs/IMPLEMENTATION_LOG.md`.
- **Verification**:
  - Active DB (`study_buddy.db`, `0012_java_language_support`) backed up (`study_buddy_backup_20261208T133914Z.zip`, `50128` bytes), SHA-256 verified, restored into disposable dir, and confirmed unmodified post-verification.
  - Full backend suite: `Ran 221 tests in 224.433s — OK (skipped=1)`.
  - Frontend suite & build: `54/54` passing (`808.21ms`); `tsc -b && vite build` (`94` modules, `8.38s`).
  - Live Podman + Ollama: Python (`953ms`), C++ (`766ms`), Java (`984ms`), errors, timeout (`0` orphans), `--network=none`, `--read-only`, `execute_batch()`, and Ollama `qwen2.5-coder:7b` (`ready`, `12.76s`) passed.
  - Live Chrome (populated disposable `ws07_demo.db`): Verified all 16 implemented modules, live Podman execution in all 3 languages, live Ollama temp chat, reload-persisted Settings, responsive viewports (`1440x900`, `1024x768`, `390x844`), keyboard focus, and `0` unexpected 4xx/5xx API requests across `102` calls.

### Post-WS-07 AI Chat Pipeline Overhaul (`/api/chat` + SSE Streaming + `qwen2.5-coder:3b`)
- **Status**: Complete
- **Changes**:
  - **Config & Admission (`backend/app/config.py`, `.env.example`, `backend/app/services/ai_admission.py`)**: Updated default `ollama_model` to `qwen2.5-coder:3b`, `ollama_timeout_seconds` to `120.0`, and added `ollama_num_ctx: int = 8192` (with zero cloud fallback). Added `try_acquire()`, `release()`, and idempotent `AdmissionLease` to `ai_admission.py` for streaming lifetimes.
  - **Provider (`backend/app/services/llm_provider.py`)**: Kept `generate()` intact for structured JSON endpoints; added `LLMChatMessage`, `LLMChatRequest`, `chat()`, and `chat_stream()` calling Ollama `POST /api/chat` with `options: {"num_ctx": ..., "temperature": ...}` (no JSON format lock), bounded timeouts, and `cancel_check` cancellation cleanup.
  - **Prompts & Persistence (`backend/app/services/prompt_templates.py`, `backend/app/services/tutor_persistence.py`)**: Registered adaptive `tutor_chat_system` v1 and `temp_chat_system` v1 prompts for natural Markdown output, depth matching, and non-repetitive follow-ups. Added `list_recent_messages(..., limit=16)` returning the latest 16 messages in chronological order.
  - **SSE Streaming Endpoints (`backend/app/api/tutor.py`, `backend/app/api/temp_chat.py`)**: Added `POST /api/tutor/conversations/{conversation_id}/messages/stream` (persists user message first, streams `token`/`done`/`error` SSE events with last 16 turns + system context, persists assistant message with trusted `AIProvenance`, and always releases `AdmissionLease` in `finally`) and `POST /api/temp-chat/reply/stream` (streams `token`/`done`/`error` SSE events with last 16 in-memory turns and zero SQLite persistence or diagnostic logging).
  - **Tests**: Updated `backend/tests/test_llm_provider.py` and added `backend/tests/test_chat_streaming.py`.
- **Verification**:
  - Focused tests (`test_llm_provider`, `test_chat_streaming`): `12/12` passing.
  - Full backend suite (`unittest discover -s tests -v`): `Ran 225 tests in 129.706s — OK (skipped=1)`.
  - Live Ollama 2-turn streaming smoke test (`qwen2.5-coder:3b`, `num_ctx=8192`, `timeout=120.0`): Turn 1 (`490` chunks, `2087` chars) followed by Turn 2 (`978` chunks, `4195` chars, fenced Python code blocks, contextual follow-up) passed.

### Post-WS-07 Operational Hardening (Sandbox Diagnostics, One-Click Launcher & Safe Reset)
- **Status**: Complete
- **Changes**:
  - **Actionable Sandbox Diagnostics (`backend/app/services/execution_adapter.py`, `backend/app/schemas/coding_lab.py`, `backend/app/services/coding_lab_service.py`, `backend/app/api/coding_lab.py`)**: Extended `SandboxStatus` and `CodingLabStatusResponse` with `status_reason` (`ready` | `cli_missing` | `vm_stopped` | `images_missing` | `partial_images`), `message`, and `missing_languages`; added `refresh: bool = False` on `GET /api/coding-lab/status` and `POST /api/coding-lab/check-sandbox` without weakening container isolation.
  - **One-Click Launchers (`start_study_buddy.ps1`, `stop_study_buddy.ps1`)**: Added PowerShell 5.1 scripts to check/start Ollama (`D:\Ollama\ollama.exe serve` or PATH fallback), verify the configured model (`qwen2.5-coder:3b`), start `podman-machine-default` if stopped, run `alembic upgrade head`, launch FastAPI (`127.0.0.1:8000`) and Vite (`127.0.0.1:5173`), and cleanly stop tracked Study Buddy processes via `%LOCALAPPDATA%\StudyBuddy\runtime_pids.json`.
  - **Safe Clean-State Reset (`backend/scripts/reset_learning_data.py`)**: Added standalone `--confirm`-gated CLI script that creates a verified SHA-256 backup via `backup_service.py` first, clears student activity tables in FK-safe order, and preserves `Student`, `StudentSettings`, and base curriculum tables.
  - **Docs & Tests**: Added `backend/tests/test_sandbox_diagnostics_and_reset.py` (`3/3`) and updated `README.md`.
- **Verification**:
  - Focused tests (`test_sandbox_diagnostics_and_reset`): `3/3` passing.
  - Full backend suite (`unittest discover -s tests -v`): `Ran 228 tests in 127.682s — OK (skipped=1)`.
  - Live Podman: Verified `vm_stopped` diagnostic when stopped, and `ready` (`python`, `cpp`, `java`) + passing live execution (`593ms`, `547ms`, `578ms`) when running.

### Post-WS-07 Frontend Shell Simplification (6-Tab Nav, Temp-Chat Right Panel & Independent Scroll)
- **Status**: Complete
- **Changes**:
  - **Routing & Legacy Redirects (`frontend/src/routes.ts`, `frontend/src/App.tsx`, `frontend/src/workspaceContext.tsx`)**: Made `/` render **AI Tutor** directly; reduced primary navigation to the exact 6 main items (`AI Tutor`, `Chat History`, `Assessments`, `Coding Lab`, `Code Library`, `Profile & Analytics`) plus `Settings` (`/settings`). Redirected legacy routes (`/tutor`, `/topics`, `/topics/*`, `/cross-language`, `/revision`, `/recommendations`, `/temp-chat` → `/`; `/profile` → `/analytics`) cleanly.
  - **Workspace Chrome & Sidebar (`WorkspaceLeftNav.tsx`, `WorkspaceTopBar.tsx`, `WorkspaceRightPanel.tsx`, `WorkspaceShell.tsx`, `AssessmentsPage.tsx`)**: Removed duplicated "Saved Conversations" and "Code Library" sidebar accordions, removed `WorkspaceCodingDrawer.tsx` and `WorkspaceHomeView.tsx`, pinned `Settings` and Dark/Light theme toggle at the bottom of the left sidebar, simplified `WorkspaceRightPanel.tsx` to **Temporary Chat** only, and simplified `WorkspaceTopBar.tsx` to a single `Temp Chat` toggle alongside language selector, AI status pill, and backend status.
  - **Independent Scroll Lock (`frontend/src/index.css`, `frontend/src/components/TempChatPage.tsx`)**: Locked `html, body, #root` and `.workspace-root` to `100vh` with `overflow: hidden`; set `.workspace-center` and `.temp-chat-compact-shell .tutor-messages` as independent `overflow-y: auto; overscroll-behavior: contain` containers so scrolling Temporary Chat never scrolls the center workspace or hides its composer.
  - **Tests (`frontend/src/shell.test.ts`)**: Updated routing, shortcut, and workspace state tests for the 6-tab shell and legacy redirects.
- **Verification**:
  - Frontend unit tests (`npm test`): `54/54` passing (`757.87ms`).
  - TypeScript & production build (`npm run build`): `tsc -b && vite build` succeeded (`7.34s`, `82` modules).
  - Live Chrome (`1440x900`, `1024x768`): Verified `/` renders AI Tutor, 6-tab sidebar + pinned Settings/theme footer, zero accordions/coding drawer, Temporary Chat-only right panel, independent scroll CSS, legacy route redirects (`/topics/python-loops`, `/temp-chat`, `/profile`), and zero horizontal overflow.

### Post-WS-07 ChatGPT-Style AI Tutor, Chat History & Streaming Temporary Chat
- **Status**: Complete
- **Changes**:
  - **Markdown & Code Renderer (`frontend/package.json`, `frontend/src/components/ChatMarkdown.tsx`)**: Installed `react-markdown` and `remark-gfm` offline; created `ChatMarkdown` rendering headings, lists, inline code, tables, and fenced code blocks with language badge and one-click `Copy` (`"Copied"` feedback).
  - **Backend Delete & Prompt Tightening (`backend/app/services/tutor_persistence.py`, `backend/app/api/tutor.py`, `backend/app/services/prompt_templates.py`)**: Added `delete_conversation()` and `DELETE /api/tutor/conversations/{conversation_id}` (ownership check, unlinking lectures/assessments, deleting messages & summaries). Tightened `tutor_chat_system` and `temp_chat_system` brief-explanation depth cap to 3–5 concise sentences.
  - **Streaming Client & Helpers (`frontend/src/api/client.ts`, `frontend/src/tutorState.ts`)**: Added `shouldSubmitOnEnter()`, `parseSseChunk()`, `streamTutorMessage()`, `streamTempChatMessage()` (with `AbortController` support), and `deleteConversation()`.
  - **Rebuilt Chat UIs (`TutorPage.tsx`, `ChatHistoryPage.tsx`, `TempChatPage.tsx`, `App.tsx`, `index.css`)**: Rebuilt `TutorPage` with compact header (inline rename, `+ New Chat`, right-side `tutor-header-revision-slot`), centered `max-width: 820px` stream, 3 starter chips, `ChatMarkdown`, `Enter`-to-send / `Shift+Enter` newline, `Send`/`Stop`, and auto-save on first message; simplified `ChatHistoryPage` (search, language badge, date, rename, delete confirm, click-to-open in AI Tutor); rebuilt `TempChatPage` for minimal streaming in the right panel with independent scroll and zero persistence.
  - **Tests**: Added `test_delete_conversation_ownership_and_cleanup` in `backend/tests/test_chat_streaming.py` and Enter/SSE/Temp-Chat tests in `frontend/src/shell.test.ts`.
- **Verification**:
  - Backend suite (`unittest discover -s tests -v`): `Ran 229 tests in 284.340s — OK (skipped=1)`.
  - Frontend tests & build: `npm test` (`55/55` passing, `703.90ms`); `tsc -b && vite build` (`11.09s`, `330` modules).
  - Live Chrome + Ollama (`qwen2.5-coder:3b`, disposable `ws_chat_demo.db`): Verified Enter-to-send, live SSE token streaming, Markdown + fenced `python` code block with `Copy`, auto-save & reopen from Chat History with full context, streaming Temporary Chat with independent scrolling and empty `sessionStorage` / chrome-only `localStorage`, and `0` unexpected 4xx/5xx API requests across `13` calls.

---

## Prompt 5 — Silent Cross-Language Memory, Prerequisite Nudges & Inline Chat Revision (2026-12-08)

### Summary of Changes
- **Silent Background Detection & Student Memory (`backend/app/services/ai_context.py`, `backend/app/api/tutor.py`)**:
  - Added `build_student_memory_prompt_block()` (~250-token cap) reading language-separated `ConceptMasteryRecord`s, unresolved `RecurringMistakeRecord`s, recent `TopicConversation`s, and `resolve_topic_readiness()` prerequisites across Python, C++, and Java.
  - Added `_run_silent_background_detection()` in `POST /api/tutor/conversations/{conversation_id}/messages/stream` (and conversation creation) to populate `language_slug`, `detected_concept_slugs_json`, and `custom_concept_labels_json` without fabricating mastery scores.
  - Injected the memory block into `tutor_chat_system` while keeping Temporary Chat (`/api/temp-chat/*`) strictly isolated from permanent history and student memory.
- **Inline Chat Revision (`backend/app/services/prompt_templates.py`, `backend/app/schemas/tutor.py`, `backend/app/api/tutor.py`)**:
  - Registered `tutor_chat_revision` v1 and added `POST /api/tutor/conversations/{conversation_id}/revision` using `AdmissionLease` + `OllamaProvider.chat()` with a deterministic Markdown bullet fallback and zero mastery/event writes.
- **Frontend Closable Revision Modal (`frontend/src/api/client.ts`, `frontend/src/tutorState.ts`, `frontend/src/components/TutorPage.tsx`, `frontend/src/index.css`)**:
  - Added `generateConversationRevision()`, `canOpenChatRevision()`, `shouldCloseRevisionOnKey()`, and the `Revision` button in `.tutor-header-revision-slot` opening an ephemeral, closable modal (`Close` button, backdrop click, `Escape` key) with `ChatMarkdown` rendering and `Refresh` support.

### Verification
- Backend: `test_tutor_memory_and_revision.py` (`5/5` passed) alongside full `unittest discover -s tests -v` (`229` existing tests passed, `1` skipped Windows symlink privilege check).
- Frontend: `npm test` (`56/56` passed) and `npm run build` (`tsc -b && vite build`, `330` modules) succeeded.

---

## Prompt 6 — VS Code-Style CodeMirror 6, Streamlined Coding Lab & Minimalist Code Library (2026-12-09)

### Summary of Changes
- **CodeMirror 6 IDE Upgrade (`frontend/package.json`, `frontend/src/codingLabHelpers.ts`, `frontend/src/components/CodeMirrorEditor.tsx`)**:
  - Installed `@codemirror/theme-one-dark@6.1.3` with zero duplicate `@codemirror/state` instances (`6.7.6` deduped).
  - Configured VS Code-style ergonomics for Python 3.12, C++20, and Java 25: `oneDark` in dark mode and custom `VSCODE_LIGHT_THEME` + `VSCODE_LIGHT_HIGHLIGHT_STYLE` in light mode (auto-synced to `data-theme` via `MutationObserver` or `theme` prop), `closeBrackets()`, `bracketMatching()`, `indentOnInput()`, `indentUnit.of("    ")`, `lineNumbers()`, `highlightActiveLine()`, `highlightActiveLineGutter()`, `foldGutter()`, `autocompletion()`, `indentWithTab`, `Mod-Enter` (`onRunShortcut`), and `Mod-s` (`onSaveShortcut`, `preventDefault: true`).
- **Streamlined Coding Lab (`frontend/src/components/CodingLabPage.tsx`, `frontend/src/workspaceState.ts`, `frontend/src/workspaceContext.tsx`, `frontend/src/api/client.ts`)**:
  - Removed `HintPanel`, challenge-picker UI, and verbose paragraphs; added compact IDE toolbar (`Python 3.12`/`C++20`/`Java 25` selector, file badge + dirty dot + `"Saved"` pill, `Run`, `Save`, `Reset`), full-height `CodeMirrorEditor`, and collapsible/resizable bottom console (`Output` and `Input (stdin)` tabs).
  - Wired `GET /api/coding-lab/status` and `POST /api/coding-lab/check-sandbox` (`checkCodingLabSandbox()`): banner hidden when `available === true`, displays backend `message` and `Retry Status` button when unavailable.
  - Added per-language `codingMeta` (`entryId`, `title`, `savedCode`) isolation in `workspaceState.ts` and one-click Save (`Ctrl+S` or `Save`): inline title popover (`Enter` confirm, `Escape` cancel) creating via `POST /api/code-library` for unsaved buffers, and direct `PATCH /api/code-library/{id}` updates for linked files.
- **Minimalist Code Library (`frontend/src/components/CodeLibraryPage.tsx`, `frontend/src/App.tsx`, `frontend/src/index.css`)**:
  - Removed manual create/edit form and verbose descriptions; kept search input, language filter pills (`All`, `Python`, `C++`, `Java`), scannable list with `Preview` toggle, `Open in Coding Lab` (passing `entryId`, `language_slug`, `code`, `title`), `Delete` with inline confirmation, and minimal empty state with `Open Coding Lab` button.

### Verification
- `npm ls @codemirror/state`: single deduped `@codemirror/state@6.7.6`.
- `npm test`: `57/57` passing (`shell.test.ts`).
- `npm run build`: `tsc -b && vite build` succeeded with 0 TypeScript errors.


---

## Prompt 7 — Dynamic 3-Input Assessments, Integrated Output Prediction & Embedded Challenge IDE (2026-12-09)

### Summary of Changes
- **Schema Audit (`backend/app/models/assessment.py`, `backend/alembic/versions/0010_assessments.py`)**: Verified `topic_id`, `content_item_id`, `content_version_id`, and `concept_id` are already nullable and `custom_topic_title` + `('python', 'cpp', 'java')` are already supported; kept Alembic head at `0012_java_language_support` with zero unnecessary migrations.
- **Dynamic Mixed MCQ Quiz (`backend/app/services/prompt_templates.py`, `backend/app/schemas/assessment.py`, `backend/app/services/assessment_service.py`)**:
  - Registered `assessment_mcq_mixed_batch` v1 and added `topic_text` + `question_subtype` (`conceptual` | `output_prediction`).
  - Enforced the ~30% output-prediction split (`3+2` for 5 questions; `7+3` across two 5-question batches for 10 questions) via local Ollama JSON mode (`AdmissionLease` released in `finally`, `settings.ollama_timeout_seconds`, strict Pydantic validation, at most 1 retry, curated fallback when available).
  - Kept `expected_answer` and `explanation_text` hidden until submission, graded deterministically, and emitted `assessment.mcq.attempted` / `assessment.output_prediction.attempted` `LearningEvent`s with accurate `language_slug`.
- **Dynamic Practice Coding Challenge (`backend/app/schemas/challenge.py`, `backend/app/services/practical_challenge_service.py`, `backend/app/api/challenges.py`)**:
  - Registered `assessment_challenge_generate` v1 and added `topic_text` + `difficulty_level` support generating title, instructions/I/O spec, constraints, starter code (enforcing `public class Main` for Java 25), 2 visible tests, and 2 hidden tests.
  - Preserved hidden-test non-exposure, exclusive `ContainerExecutionAdapter.execute_batch()` Podman execution, fail-closed `draft_unexecuted` when Podman is stopped, and `coding.execution.attempted` / `coding.debugging.attempted` event emission.
- **Frontend 3-Input Launcher & Embedded IDE (`frontend/src/components/AssessmentsPage.tsx`, `frontend/src/assessmentHelpers.ts`, `frontend/src/api/client.ts`, `frontend/src/index.css`)**:
  - Replaced the old topic dropdown and separate Output Prediction button with a clean 3-input launcher (`Topic` free-text, `Language` `Python | C++ | Java`, `Mode` `MCQ Quiz (5/10)` or `Practice Coding Challenge`) and a collapsed `Past Results (N)` toggle.
  - Built the active MCQ runner with monospace `code_snippet` rendering for `output_prediction` items and automatic morph into a full-width split-pane Practice Coding Challenge IDE reusing `CodeMirrorEditor` (`Ctrl+Enter` Run & Submit, `Save to Library`, Podman status/retry banner).

### Verification
- Backend: `python -m unittest discover -s tests -v` (`237` tests ran, `236` passed, `1` skipped Windows symlink privilege check), including `test_dynamic_assessments.py` (`3/3`), `test_ws04_assessments.py` (`5/5`), and `test_ws05_practical_challenges.py` (`6/6`).
- Frontend: `npm test` (`58/58` passing in `shell.test.ts`) and `npm run build` (`tsc -b && vite build`, `330` modules) succeeded.


---

## PDF Study & Grounded Tutor Chat — Backend Implementation (2026-12-14)

### Summary of Changes
- **Dependencies & Managed Storage (`backend/requirements.txt`, `backend/app/storage_paths.py`, `backend/app/config.py`, `.env.example`)**:
  - Installed pure-Python `pypdf==7.3.1` and `python-multipart==0.0.34` into `%LOCALAPPDATA%\StudyBuddy\venv` and pinned them in `backend/requirements.txt`.
  - Extended `StoragePaths` with `pdfs_dir` (defaulting to `<data_root>/pdfs`, configurable via `STUDY_BUDDY_PDFS_DIR`) and added `pdf_max_bytes` (20 MB), `pdf_total_quota_bytes` (200 MB), `pdf_max_pages` (400), and `pdf_max_extracted_chars` (1,500,000) settings.
  - Integrated `pdfs_dir` into `backup_service.py` (`assets/pdfs/...` with SHA-256 checksums and symlink/traversal checks), `restore_service.py` (staging-only restore rejecting active `pdfs_dir`), and `backend/scripts/reset_learning_data.py` (clearing `pdf_chunks_fts`, `pdf_chunks`, `pdf_documents` in FK-safe order and deleting managed `.pdf` files only after the verified backup succeeds).
- **Schema & Migration (`backend/app/models/pdf_document.py`, `backend/app/models/ai_tutor.py`, `backend/app/models/__init__.py`, `backend/alembic/versions/0013_pdf_documents.py`)**:
  - Added `PdfDocument` (`pdf_documents`), `PdfChunk` (`pdf_chunks`), SQLite FTS5 virtual table `pdf_chunks_fts` (`unicode61`), and nullable `TopicConversation.pdf_document_id` (`ON DELETE RESTRICT`) with widened topic-presence check constraint and fail-closed `downgrade()` guard.
- **PDF Ingestion, Startup Recovery, Cooperative Summarization & API (`backend/app/services/pdf_service.py`, `backend/app/schemas/pdf.py`, `backend/app/api/pdfs.py`, `backend/app/main.py`)**:
  - Added 64 KB streaming upload to temp files inside `pdfs_dir` with SHA-256 hashing, per-file/total quota `413` enforcement, `%PDF-` magic-byte and `pypdf` validation (`422` for corrupt/encrypted/empty/over-limit PDFs), overlapping chunking (`~1,100` chars target, `~180` overlap) with accurate `page_start`/`page_end`, atomic DB persistence with linked `TopicConversation`, and zero-orphan cleanup on failure.
  - Added `recover_interrupted_pdf_summaries()` in FastAPI `lifespan` (never auto-creating/migrating missing DBs) and cooperative per-segment `run_pdf_summarization()` using short DB transactions (zero locks held during Ollama calls), per-segment `AdmissionLease` yield/retry, and `<= 1,800`-char Markdown synthesis.
  - Registered `/api/pdfs` endpoints (`POST /upload`, `GET ""`, `GET /{pdf_id}`, `GET /{pdf_id}/file` with sanitized `Content-Disposition` & `Cache-Control: private, no-store`, `POST /{pdf_id}/summarize` with `409` guard, and `DELETE /{pdf_id}` atomic cleanup).
- **Grounded PDF Chat & Guardrails (`backend/app/api/tutor.py`, `backend/app/services/tutor_persistence.py`, `backend/app/schemas/tutor.py`, `backend/app/services/ai_context.py`, `backend/app/services/prompt_templates.py`)**:
  - Exposed `pdf_document_id` on `ConversationResponse` and enforced HTTP `409` (`PDF_CONVERSATION_MANAGED_BY_PDF`) on direct `DELETE /api/tutor/conversations/{id}` for PDF-linked chats.
  - Grounded streaming and non-streaming PDF chats using sanitized FTS5 BM25 retrieval + `"page N"` boost + broad-prompt fallback with hard context budgets (`ai_summary <= 1,800`, excerpts `<= 3,500` with `[Page N]` labels, student memory `<= 950`, `12` history turns) and immediate chat availability while `summary_status != "ready"`, isolated from Temporary Chat.

### Verification
- `backend/tests/test_pdf_feature.py` (`6/6` passing), `test_open_topic_migration_and_persistence.py` (`4/4` passing), and full backend suite `python -m unittest discover -s tests -v`: `243` tests ran (`242` passed, `1` skipped Windows symlink privilege check).


---

## PDFs Tab, Blob Reader & 50/50 Split-Screen Study Mode — Frontend Implementation (2026-12-14)

### Summary of Changes
- **Approved 7-Tab Navigation & In-Memory Handoff (`frontend/src/routes.ts`, `frontend/src/workspaceState.ts`, `frontend/src/workspaceContext.tsx`, `frontend/src/components/workspace/WorkspaceShell.tsx`, `frontend/src/App.tsx`)**:
  - Expanded `PRIMARY_NAV_ROUTES` from 6 tabs to the approved 7 primary tabs (`AI Tutor`, `Chat History`, `PDFs` at `/pdfs`, `Assessments`, `Coding Lab`, `Code Library`, `Profile & Analytics`) with `Settings` and the Light/Dark theme toggle pinned at the bottom of `WorkspaceLeftNav`.
  - Added React-memory-only `pendingPdfOpen` (`{ pdfId, mode: "read" | "split" } | null`) and `openPdfWorkspace(pdfId, mode)` in `WorkspaceState` / `WorkspaceContext`, never persisted to browser storage.
  - Updated `WorkspaceShell` to give `/pdfs` full center width and locked height without double scrollbars.
- **Typed PDF Client & Cross-Port Blob Loader (`frontend/src/api/client.ts`)**:
  - Added `pdf_document_id?: string | null` to `ConversationResponse`, typed PDF interfaces (`PdfSummaryStatus`, `PdfQuotaSummary`, `PdfDocumentSummary`, `PdfDocumentDetail`, `PdfListResponse`), and helpers (`uploadPdf`, `fetchPdfs`, `fetchPdfDetail`, `fetchPdfBlobUrl`, `retryPdfSummary`, `deletePdf`).
  - Implemented `fetchPdfBlobUrl()` to fetch `/api/pdfs/{pdfId}/file` and return `URL.createObjectURL(blob)` so cross-port (`5173` -> `8000`) `<iframe>` rendering is never blocked or force-downloaded.
- **PDF Library, Reader Mode & 50/50 Split-Screen Study Mode (`frontend/src/components/PdfWorkspacePage.tsx`, `frontend/src/pdfHelpers.ts`, `frontend/src/index.css`)**:
  - Built **Library Mode** with drag-and-drop/file-picker upload (`accept="application/pdf,.pdf"`, 20 MB client validation), storage quota bar, search, summary status pills (`Summary Ready`, `Summarizing...`, `Interrupted`/`Failed` with inline `Retry`), `Read` / `Open with Chat` / inline `Delete` confirmation, and 4s polling active only while summaries are `pending`/`processing`.
  - Built **Full-Pane Reader Mode** with compact top bar, closable `AI Summary` modal (`ChatMarkdown`), `Open Split Chat`, and Blob-loaded `<iframe />` with strict `URL.revokeObjectURL()` cleanup on switch or unmount.
  - Built **50/50 Split-Screen Study Mode** (`1fr 1fr` desktop grid) pairing the Blob PDF `<iframe />` (left 50%) with the permanent grounded AI chat bound to `pdf.conversation_id` (right 50%: SSE streaming via `streamTutorMessage()`, `Enter` to send, `Stop`, `Revision` modal via `generateConversationRevision()`, independent scrolling, and `.pdf-chat-mic-slot` ready for Prompt 3), plus `ResizeObserver`-driven `PDF` | `Chat` tab fallback when center width `< 900px`.
  - Updated `.tutor-revision-modal` theme variables (`--bg-surface` / `--text-primary`) for crisp Dark & Light mode contrast.
- **Chat History Integration (`frontend/src/components/ChatHistoryPage.tsx`, `frontend/src/pdfHelpers.ts`)**:
  - Added `PDF` badge for conversations with `pdf_document_id`, direct 50/50 Split-Screen handoff to `/pdfs` on click, and `"Manage in PDFs"` in place of direct Delete to match the backend `409` guard.

### Verification
- `frontend/src/shell.test.ts`: `62/62` unit tests passing (including 7-tab nav/route checks, 20 MB client validation & status/narrow-layout helpers, typed PDF client + Blob URL helper, and Chat History PDF badge/handoff/zero-storage checks).
- `npm run build` (`tsc -b && vite build`): succeeded cleanly (`332` modules).
- Live disposable-DB HTTP/SSE verification (`STUDY_BUDDY_DATA_ROOT` in scratch, live `uvicorn`, `vite`, and `ollama serve` `qwen2.5-coder:3b`): verified `/pdfs` SPA route (`200`), PDF upload + page extraction, background summarization settling to `ready`, `/file` PDF byte serving, SSE PDF chat streaming + message persistence, Chat History `pdf_document_id` linkage + `409` delete guard, AI revision sheet generation, summary retry, and PDF deletion.
- Note: Interactive Chrome DevTools browser inspection was blocked in this environment (`DevToolsActivePort` returned HTTP `403` because Chrome remote debugging approval was not active); automated UI DOM/layout verification in Chrome remains pending user approval of Chrome remote debugging or manual browser walkthrough.


---

## Local Speech-to-Text Voice Input (`faster-whisper` WebSocket + `AudioWorkletNode`) (2026-12-14)

### Summary of Changes
- **Backend Dependencies, Config & Storage Paths (`backend/requirements.txt`, `backend/app/config.py`, `backend/app/storage_paths.py`, `backend/tests/test_storage_paths.py`, `.env.example`, `README.md`)**:
  - Verified CPython `3.12.10` in `%LOCALAPPDATA%\StudyBuddy\venv` and installed/pinned `websockets==17.4`, `faster-whisper==1.2.1`, and `numpy==2.5.5`.
  - Added `stt_enabled` (`STUDY_BUDDY_STT_ENABLED=true`), `stt_model_size` (`STUDY_BUDDY_STT_MODEL_SIZE=base.en`, documenting `"tiny.en"` lighter fallback in `README.md`), and `stt_models_dir` (`STUDY_BUDDY_STT_MODELS_DIR`, defaulting to `%LOCALAPPDATA%\StudyBuddy\models\whisper` outside OneDrive).
  - Updated `backend/tests/test_health_api.py` (`_mock_storage_paths`) and `backend/tests/test_storage_paths.py` for `stt_models_dir`.
- **Lazy Whisper Service & Dedicated Lock (`backend/app/services/stt_service.py`)**:
  - Added `STTAdmissionLock(max_active=1)` and `STTAdmissionLease` strictly separate from Ollama's `AIAdmissionController` so background PDF summarization never blocks voice input.
  - Implemented thread-safe lazy-loaded `LocalWhisperSTTService` (`WhisperModel(..., device="cpu", compute_type="int8", download_root=...)` loaded only on first dictation request), clear offline missing-model error messaging, `compute_pcm16_rms()` built-in RMS silence detection (no `onnxruntime`/Silero VAD required), `get_status()`, and `transcribe_pcm16()` (`beam_size=1`, `vad_filter=False`) with zero logging or persistence of audio or transcripts.
- **WebSocket & Status API (`backend/app/api/stt.py`, `backend/app/main.py`)**:
  - Registered `GET /api/stt/status` and `WebSocket /api/stt/stream` once in `create_app()`.
  - Enforced local `Origin` validation (`1008` close on non-local origin), `STTAdmissionLock` `stt_busy` rejection and `finally` cleanup/buffer wipe, `loading`/`ready` lifecycle, `<= 65536`-byte binary PCM frame cap, single in-flight `asyncio.to_thread` transcription with intermediate coalescing, `~1.0s` `partial` emissions, and `final` emission + buffer reset on `~1.1s` silence, `14s` hard utterance ceiling, or `{"type": "stop"}`.
- **Frontend `AudioWorkletNode` Dictation & Permanent Chat Integration (`frontend/src/sttHelpers.ts`, `frontend/src/useSpeechToText.ts`, `frontend/src/components/MicDictateButton.tsx`, `frontend/src/components/TutorPage.tsx`, `frontend/src/components/PdfWorkspacePage.tsx`, `frontend/src/index.css`)**:
  - Added pure helpers `buildSttWebSocketUrl()`, `mergeDictatedTranscript()`, `downsampleToPcm16()`, and `formatMicrophoneError()`.
  - Implemented `useSpeechToText` using `getUserMedia` + offline Blob-bundled `AudioWorkletNode` (with `ScriptProcessorNode` fallback only if `AudioWorklet` is unavailable), streaming `~250ms` `16kHz` mono `Int16Array` frames, maintaining `committedPrefix` + `activePartial` while keeping the textarea editable, and tearing down tracks/`AudioContext`/WebSocket automatically on stop, message send (`Enter`/`Send`), route navigation, PDF switch, or unmount.
  - Integrated `MicDictateButton` into `TutorPage.tsx` and `PdfWorkspacePage.tsx` (`.pdf-chat-mic-slot`) only; kept `TempChatPage.tsx` strictly free of mic dictation.

### Verification
- `backend/tests/test_storage_paths.py` + `backend/tests/test_stt_api.py`: `19/19` passing (`3.866s`, including live `base.en` smoke transcription and real `uvicorn` + `websockets` HTTP/WebSocket handshake).
- Full backend suite (`python -m unittest discover -s tests -v`): `254` tests ran (`252` passed, `1` skipped Windows symlink privilege check, `1` pre-existing `test_tutor_persistence.test_02_conversations_messages_summaries_lectures_and_ownership` Windows sub-millisecond timestamp tiebreaker flake which passed `6/6` alongside `test_health_api`).
- Frontend tests & production build: `npm test` (`63/63` passing in `frontend/src/shell.test.ts`); `npm run build` (`tsc -b && vite build`, `335` modules) succeeded cleanly.
- Note: Interactive browser microphone capture (`getUserMedia` / `AudioWorkletNode`) was not executed in this headless session.


---

## Offline LaTeX Math Rendering, Composer Scrollbar Fix & AI Admission Refinement (2026-12-14)

### Summary of Changes
- **Offline LaTeX Math Rendering (`frontend/package.json`, `frontend/package-lock.json`, `frontend/src/main.tsx`, `frontend/src/markdownHelpers.ts`, `frontend/src/components/ChatMarkdown.tsx`, `frontend/src/index.css`, `backend/app/services/prompt_templates.py`)**:
  - Installed `remark-math`, `rehype-katex`, and `katex` into `frontend/` (offline-bundled with KaTeX `.woff2`/`.woff`/`.ttf` font assets via Vite) and imported `katex/dist/katex.min.css` once in `frontend/src/main.tsx`.
  - Created `frontend/src/markdownHelpers.ts` exporting `normalizeLatexDelimiters()` with a code-aware scanner that leaves fenced code blocks (` ``` ` / ` ~~~ `) and inline code spans untouched while normalizing `\[...\]` -> `$$...$$`, `\(...\)` -> `$...$`, and unambiguous raw `[...]` math containing explicit LaTeX commands (`\times`, `\approx`, `\frac`, `\sqrt`, `\sum`, `\cdot`, `\leq`, `\geq`, `\neq`, `\infty`, `\pm`), without altering Markdown links, images, or array indexing (`arr[i]`).
  - Wired `remarkPlugins={[remarkGfm, remarkMath]}` and `rehypePlugins={[rehypeKatex]}` into `ChatMarkdown.tsx`, styled `.chat-markdown .katex-display` (`overflow-x: auto; overflow-y: hidden; max-width: 100%;`) and `.chat-markdown .katex` in `frontend/src/index.css`, and added `$ ... $` / `$$ ... $$` formatting guidance to `tutor_chat_system` and `temp_chat_system` in `prompt_templates.py`.
- **Chat Composer Scrollbar Fix (`frontend/src/index.css`, `frontend/src/components/TutorPage.tsx`, `frontend/src/components/PdfWorkspacePage.tsx`, `frontend/src/components/TempChatPage.tsx`)**:
  - Added `overflow-y: hidden; box-sizing: border-box;` alongside `resize: none;` on `.tutor-composer-textarea, .temp-chat-textarea`, and standardized auto-resize (`140px` cap, toggling `overflowY` to `"auto"` only when `scrollHeight > 140`, resetting to compact single-line height on send/clear) across AI Tutor, PDF Split Chat, and Temporary Chat while preserving `MicDictateButton` and `Send`/`Stop` alignment.
- **AI Admission Control Refinement (`backend/app/config.py`, `.env.example`, `backend/app/services/ai_admission.py`, `backend/app/services/pdf_service.py`, `backend/app/api/tutor.py`, `backend/app/api/temp_chat.py`)**:
  - Added `ai_max_concurrent: int = 1` (`1..4`, `STUDY_BUDDY_AI_MAX_CONCURRENT`) and `ai_interactive_wait_seconds: float = 4.0` (`0.0..15.0`, `STUDY_BUDDY_AI_INTERACTIVE_WAIT_SECONDS`) to `Settings` and documented them in `.env.example` (keeping safe default `1` and documenting `2` + `OLLAMA_NUM_PARALLEL=2` strictly as an optional override for higher-RAM machines).
  - Updated `AIAdmissionController` with `threading.Condition` support for `background: bool = False` and `wait_seconds: float = 0.0` (interactive requests wait briefly before raising `AIAdmissionBusyError`; background requests acquire only when `active_count == 0` and `interactive_waiters == 0`).
  - Wired `background=True` into `pdf_service.py` summarization and `wait_seconds=settings.ai_interactive_wait_seconds` into `tutor.py` and `temp_chat.py` streaming routes (also removing a duplicate `temp_chat_reply_stream` definition in `temp_chat.py`).

### Verification
- `frontend/src/shell.test.ts`: `64/64` passing (including `normalizeLatexDelimiters` tests for `\[...\]`, `\(...\)`, raw LaTeX-command brackets, untouched fenced/inline code, and untouched links/`arr[i]`).
- `npm run build` (`tsc -b && vite build`): succeeded cleanly (`362` modules, KaTeX font/CSS assets bundled in `dist/assets/`).
- `python -m unittest discover -s tests -v` (from `backend/`): `257` tests ran (`256` passed, `1` skipped Windows symlink privilege check), including `test_ai_admission.py` (`5/5` passing).


---

## Curriculum Mastery Schema (`0014_curriculum_mastery_engine`) & 3-Language Basic-to-Mastery Catalog (2026-12-14)

### Summary of Changes
- **Schema Extensions & Alembic Migration `0014_curriculum_mastery_engine` (`backend/alembic/versions/0014_curriculum_mastery_engine.py`, `backend/app/models/curriculum.py`, `backend/app/models/learning_profile.py`, `backend/app/models/__init__.py`, `backend/app/models/ai_tutor.py`, `backend/app/models/assessment.py`, `backend/app/schemas/learning_event.py`, `backend/scripts/reset_learning_data.py`)**:
  - Extended `Topic` (`stage` in `('foundations', 'core', 'intermediate', 'dsa', 'mastery')`, `keywords_json`) and `Subtopic` (`concept_id` FK `ON DELETE SET NULL`, `mcq_weight`, `coding_weight` with `mcq_weight + coding_weight = 70`, `keywords_json`).
  - Added `SubtopicMasteryRecord` (`subtopic_mastery_records`) supporting 30/70 tiered mastery (`theory_score` 0..30, `theory_source`, `mcq_beginner/intermediate/advanced_ratio`, `coding_beginner/intermediate/advanced_ratio`, `mcq_score`/`coding_score` 0..70, `total_percent` 0..100, activity counters, and unique `(student_id, subtopic_id)`).
  - Extended `TopicConversation` (`subtopic_id`, `resolved_prerequisites_json`), `AssessmentSession` (`subtopic_id`, `assessment_scope` in `('subtopic', 'topic', 'language_grand')`), and `AssessmentItem` (`subtopic_id`), and added `"tutor.subtopic.studied"` and `"curriculum.prerequisite.self_declared"` to `CANONICAL_EVENT_TYPES`.
  - Implemented fail-closed `downgrade()` guards in `0014_curriculum_mastery_engine` and updated `reset_learning_data.py` to clear `subtopic_mastery_records` while preserving `subtopics`.
- **Complete 3-Language Basic-to-Mastery Catalog & Safe Startup Sync (`backend/app/services/curriculum_catalog.py`, `backend/app/services/curriculum_seed.py`, `backend/app/main.py`)**:
  - Created `curriculum_catalog.py` defining 38 topics (`12` Python, `13` C++, `12` Java, plus `1` language-neutral `problem-decomposition`) and `161` subtopics (`53` Python, `54` C++, `53` Java, `1` neutral), `11` shared concepts (`python-list-comprehensions` kept Python-only/unmapped; `concept-manual-memory-management` kept C++-only), `52` prerequisite edges, and `validate_curriculum_catalog()` enforcing 70-point weight sums and Kahn DAG acyclicity.
  - Preserved all existing topic slugs and curated WS-04/WS-05/WS-06 questions and practical challenges, and wired `sync_curriculum_on_startup()` in FastAPI's lifespan (running only when the DB exists and is at Alembic head).

### Verification
- `backend/tests/test_curriculum_catalog.py` (`4/4` passing): verified topic/subtopic counts (`38` topics, `161` subtopics), 70-point weight sums, DAG validation + cycle rejection, shared concepts across Python/C++/Java, idempotent re-seed preserving student/mastery rows, `0014` clean downgrade & fail-closed guards, and `sync_curriculum_on_startup()`.
- Full backend suite (`python -m unittest discover -s tests -v` from `backend/`): `261` tests ran (`259` passed, `1` skipped Windows symlink privilege check, `1` UUID substring flake `-15` in `test_ws05_practical_challenges.py` which then passed `6/6` in isolation).


---

## 30/70 Tiered Curriculum Mastery Engine, Auto-Tagging, Cross-Language Bridging & Roadmap APIs (2026-12-14)

### Summary of Changes
- **Event-Sourced 30/70 Tiered Mastery Engine (`backend/app/services/curriculum_mastery_service.py`, `backend/app/schemas/curriculum_mastery.py`, `backend/app/schemas/learning_event.py`, `backend/app/services/learning_profile_derivation.py`)**:
  - Derived `SubtopicMasteryRecord` deterministically from `LearningEvent`s inside `_aggregate_records()` (post-commit and inside `recompute_profile()`), keeping `ConceptMasteryRecord` untouched by `tutor.subtopic.studied` and `curriculum.prerequisite.self_declared`.
  - Implemented `0..30` theory scale (`10.0 -> 20.0 -> 30.0` cap for substantive chat turns, `15.0` for prerequisite self-declaration without overwriting higher chat credit, `0.0` for neutral revision) and `0..70` 3-tier assessment math (`25%` Beginner, `35%` Intermediate, `40%` Advanced across subtopic `mcq_weight + coding_weight = 70`, with `1.0x` subtopic / `0.5x` topic-only scaling, `0.0` for `draft_unexecuted`, and `<= 0.65` cap for `syntax_partial_logic`).
  - Implemented `resolve_adaptive_difficulty()` (`beginner -> intermediate -> advanced` at `0.75` tier thresholds) and deterministic roll-ups (`get_curriculum_roadmap`, `get_language_roadmap`) strictly scoped to `python`, `cpp`, and `java`.
- **Priority-Scored Auto-Tagging & Substantive Study Events (`backend/app/services/topic_detection.py`, `backend/app/api/tutor.py`, `backend/app/services/tutor_persistence.py`, `backend/app/schemas/tutor.py`)**:
  - Upgraded `detect_topic_and_concepts()` with priority-scored topic/subtopic/keyword matching (`>= 30` threshold, deduplicated topic/subtopic keywords) returning `matched_language_slug`, `matched_topic_id`/`slug`, and `matched_subtopic_id`/`slug`.
  - Auto-assigned `language_slug`, `topic_id`, and `subtopic_id` on permanent AI Tutor chats (preserving user titles) and emitted idempotent `tutor.subtopic.studied` events for substantive turns (`user >= 12` chars, `assistant >= 120` chars).
- **Upgraded Cross-Language AI Tutor Bridging (`backend/app/services/ai_context.py`)**:
  - Upgraded `build_student_memory_prompt_block()` (`<= 1,100` chars) to inject warm `CROSS-LANGUAGE BRIDGE` directives when `SubtopicMasteryRecord` on a shared `Concept` is `>= 30%` in another language, plus concise current-language mastery (`theory` vs `MCQ`/`Coding`) and recurring mistakes, while keeping Temporary Chat isolated.
- **Roadmap & Filter APIs (`backend/app/api/analytics.py`, `backend/app/api/curriculum.py`, `backend/app/schemas/curriculum.py`)**:
  - Added `GET /api/analytics/roadmap`, `GET /api/analytics/roadmap/{language_slug}`, `GET /api/curriculum/filter-options`, and `subtopic_slug` filtering + `topic_title`/`subtopic_slug`/`subtopic_title` fields on `GET /api/tutor/conversations`.

### Verification
- `backend/tests/test_curriculum_mastery_engine.py` (`5/5` passing): verified `10->20->30` chat study credit & trivial-turn filtering, non-inflation of `ConceptMasteryRecord`, self-declared `15%` preservation, 3-tier `47.5% -> 100%` assessment math + `0.65` partial cap, `resolve_adaptive_difficulty()`, cross-language bridging, conversation filters, roadmap/filter-options APIs, and `recompute_profile()` idempotency.
- Full backend suite (`python -m unittest discover -s tests -v` from `backend/`): `266` tests ran (`265` passed, `1` skipped Windows symlink privilege check).


---

## Adaptive Assessments, Grand Language Quiz & Bounded Syntax Partial Logic Credit (2026-12-14)

### Summary of Changes
- **Curriculum-Mapped Adaptive Quizzes & Grand Language Quiz (`backend/app/services/assessment_service.py`, `backend/app/api/assessments.py`, `backend/app/schemas/assessment.py`, `backend/app/services/prompt_templates.py`)**:
  - Added support for 3 `assessment_scope` values (`"subtopic"`, `"topic"`, `"language_grand"`) and `difficulty_mode` (`"adaptive"` default, `"beginner"`, `"intermediate"`, `"advanced"`).
  - Implemented Grand Language Quiz (`10` or `15` questions, `~30%` output-prediction mix) selecting balanced curriculum subtopics across all 5 stages (`foundations` -> `mastery`), generating in 5-question batches (`assessment_grand_quiz_batch` v1, `AdmissionLease` released in `finally`), and attributing each `AssessmentItem` and `LearningEvent` to its exact `topic_id`, `subtopic_id`, `language_slug`, and `difficulty_level`.
  - Registered `assessment_mcq_mixed_batch` v2 with explicit beginner/intermediate/advanced prompt guidance via `resolve_adaptive_difficulty()`, and added read-only `GET /api/assessments/recommended-difficulty`.
- **Adaptive Practical Challenges & Bounded AI Core-Logic Partial Credit (`backend/app/services/practical_challenge_service.py`, `backend/app/schemas/challenge.py`, `backend/app/services/prompt_templates.py`)**:
  - Added `subtopic_slug`, `topic_slug`, `topic_text` auto-mapping, and `difficulty_mode` (`"adaptive"` default) with `assessment_challenge_generate` v2 tuning (preserving Java `public class Main` and Podman-only execution).
  - Implemented `challenge_syntax_logic_review` v1 (using `AdmissionLease` and strict `SyntaxLogicReviewCandidate` Pydantic schema) triggered ONLY when Podman executes a submission and fails with `compile_error` (C++/Java) or Python `SyntaxError`/`IndentationError`/`TabError` (never when `draft_unexecuted`).
  - Computed deterministic partial credit capped at `0.65` (`minor_syntax` with `logic_score_percent >= 50`) or `0.35` (`major_syntax`/`logic_flaw` with `logic_score_percent >= 50`), keeping attempt status `"failed"`, attaching `logic_review` in `ChallengeAttemptResponse`, emitting `evidence_origin="syntax_partial_logic"` in `LearningEvent`, and falling back gracefully to `0%` when Ollama is unavailable/busy/malformed.
- **Upgraded Assessments Frontend & In-Memory Prefill (`frontend/src/components/AssessmentsPage.tsx`, `frontend/src/assessmentHelpers.ts`, `frontend/src/api/client.ts`, `frontend/src/workspaceContext.tsx`, `frontend/src/workspaceState.ts`, `frontend/src/index.css`)**:
  - Upgraded the launcher with `Python 3.12 | C++20 | Java 25` pills, `Topic / Subtopic` (searchable stage-grouped topic dropdown + optional subtopic dropdown + custom-topic fallback) vs `Grand Language Quiz` (`10`/`15` questions), mode selector (`MCQ Quiz` vs `Practice Coding Challenge`), and `Adaptive (Recommended)` with live `Next: <Tier>` badge from `/api/assessments/recommended-difficulty`.
  - Added React-memory-only `pendingAssessmentPrefill` (`openAssessmentPrefill` / `setPendingAssessmentPrefill`) consumed on mount, per-item subtopic pill & difficulty badge in active MCQ Quiz, and a crisp `Partial Logic Credit (X% — Syntax Penalty Applied)` callout in active Practical Coding Challenges.

### Verification
- `backend/tests/test_adaptive_and_grand_assessments.py` (`3/3` passing): verified 15-question Grand Language Quiz per-item `subtopic_id` persistence & multi-subtopic `SubtopicMasteryRecord` updates, adaptive difficulty progression `beginner -> intermediate -> advanced`, and Podman `compile_error` / Python `SyntaxError` bounded partial logic credit (`<= 0.65`, status `"failed"`, graceful `0%` Ollama fallback, and zero partial credit when `draft_unexecuted`).
- Full backend suite (`python -m unittest discover -s tests -v` from `backend/`): `269` tests ran (`267` passed, `1` skipped Windows symlink privilege check, `1` pre-existing random UUID substring flake `"-15"` in `test_ws05_practical_challenges.py` which passed `6/6` in isolation).
- Frontend suite (`npm test` & `npm run build` in `frontend/`): `65/65` tests passing in `frontend/src/shell.test.ts` and `tsc -b && vite build` (`362` modules) succeeded cleanly.


---

## Interactive Prerequisite Check Popup & Curriculum-Filtered Chat History (2026-12-14)

### Summary of Changes
- **Smart Prerequisite Check & Resolution Endpoints (`backend/app/api/tutor.py`, `backend/app/schemas/tutor.py`, `backend/app/services/prerequisite_readiness.py`, `backend/app/services/ai_context.py`, `backend/app/services/tutor_persistence.py`)**:
  - Added `POST /api/tutor/check-prerequisites`: deterministic fast check (`< 20ms`, zero LLM calls) detecting the target curriculum topic while enforcing PDF-chat exclusion (`pdf_document_id IS NOT NULL`), no repeat prompts for `resolved_prerequisites_json` or the active conversation's `target_topic`, `>= 15%` target-language mastery satisfaction, and `>= 45%` cross-language shared `Concept` satisfaction (`satisfied_via_cross_language`).
  - Added `POST /api/tutor/resolve-prerequisites`: records `prerequisite_topic_slugs` into `conversation.resolved_prerequisites_json` and applies `already_know` (idempotent `curriculum.prerequisite.self_declared` `LearningEvent`s granting `15%` `self_declared` theory credit), `teach_brief`, `teach_detailed`, or `skip` (`0%` credit).
  - Extended `POST /api/tutor/conversations/{id}/messages/stream` (`ChatMessageCreateRequest.prerequisite_instruction`, `max_length=600`) to inject sanitized prerequisite teaching guidance into the system prompt on non-PDF chats, and updated `build_student_memory_prompt_block()` to skip prerequisite hints once resolved.
  - Added optional `subtopic_id` persistence when creating permanent conversations via `POST /api/tutor/conversations`.
- **Interactive 4-Option Prerequisite Modal & Tutor Handoff (`frontend/src/components/PrerequisiteModal.tsx`, `frontend/src/components/TutorPage.tsx`, `frontend/src/tutorState.ts`, `frontend/src/workspaceState.ts`, `frontend/src/workspaceContext.tsx`, `frontend/src/App.tsx`, `frontend/src/index.css`)**:
  - Built accessible `PrerequisiteModal.tsx` (`Escape` cancels without losing typed text) with 4 clear choices: *Brief Refresher First*, *Learn Prerequisites in Detail*, *I Already Know These*, and *Skip & Continue Anyway*.
  - Wired fail-open pre-send check in `TutorPage.tsx` (2.5s timeout, skipping Temporary Chat and PDF Split-Screen Chat), auto-creating a conversation when new, calling `resolveTutorPrerequisites()`, and streaming immediately with any returned `prerequisite_instruction`.
  - Added React-memory-only `pendingTutorTopic` (`openTutorWithTopic` / `setPendingTutorTopic`) consumed by `TutorPage.tsx` with language + topic/subtopic starter prompt support.
- **Upgraded Curriculum-Filtered Chat History (`frontend/src/components/ChatHistoryPage.tsx`, `frontend/src/chatHistoryHelpers.ts`, `frontend/src/api/client.ts`, `frontend/src/index.css`)**:
  - Loaded `/api/curriculum/filter-options` for cascading **Language** (`All | Python 3.12 | C++20 | Java 25`) -> **Topic** -> **Subtopic** filters plus search (`q`) and a compact `Clear` button.
  - Added crisp curriculum pills (`Python 3.12` / `C++20` / `Java 25`, topic, subtopic, or `PDF` badge) alongside title, date, inline rename, delete, and `"Manage in PDFs"`.

### Verification
- `backend/tests/test_prerequisite_popup.py` (`3/3` passing): verified unmet prerequisite detection, no repeat prompts once resolved or on matching topic, PDF-linked conversation exclusion, cross-language `>= 45%` exemption, `"already_know"` granting `15%` `self_declared` theory credit, `"skip"` granting `0%`, and `"teach_brief"` / `"teach_detailed"` prompt injection into `/messages/stream`.
- Full backend suite (`python -m unittest discover -s tests -v` from `backend/`): `272` tests ran (`271` passed, `1` skipped Windows symlink privilege check).
- Frontend suite (`npm test` & `npm run build` in `frontend/`): `66/66` tests passing in `frontend/src/shell.test.ts` and `tsc -b && vite build` (`364` modules) succeeded cleanly.


---

## Circular-Ring Profile & Analytics Roadmap & Documentation Reconciliation (2026-12-14)

### Summary of Changes
- **Reusable Circular Progress Ring Component (`frontend/src/components/CircularProgressRing.tsx`, `frontend/src/analyticsHelpers.ts`, `frontend/src/index.css`)**:
  - Built accessible rounded-cap SVG ring (`strokeLinecap="round"`, theme-aware `--ring-track-color` & `--ring-muted`) with bold percentage label (`47.5%` / integer formatting) positioned beside the ring.
  - Implemented distinct language ring accents (`python: #3b82f6`, `cpp: #6366f1`, `java: #f97316`, `overall: #10b981`) and subtopic mastery tint scale (`0%` muted, `1–49%` `#f59e0b`, `50–79%` language accent, `80–100%` `#10b981`).
- **Typed Roadmap Client Helpers (`frontend/src/api/client.ts`)**:
  - Added full TypeScript interfaces matching `GET /api/analytics/roadmap` (`CurriculumRoadmapOverviewResponse`) and `GET /api/analytics/roadmap/{language_slug}` (`LanguageRoadmapResponse`), plus `fetchCurriculumRoadmap()` and `fetchLanguageRoadmap()`.
- **Redesigned Profile & Analytics Overview & Roadmap (`frontend/src/components/AnalyticsPage.tsx`, `frontend/src/analyticsHelpers.ts`, `frontend/src/index.css`)**:
  - Added compact top bar (`Overview` | `Python` | `C++` | `Java` segmented tabs + `Refresh`), Overview view (**Overall Programming Mastery** hero ring card, 3 clickable **Language** cards drilling straight into each language roadmap, conditional **In-Progress Topics** strip, real empty-honest **Theory vs. Practice & Recent Activity**, and **Recurring Mistakes**), and Language Curriculum Roadmap view (**Language Header Card** with **`Grand Quiz`** handoff, 5 staged sections `Foundations` → `Advanced & Mastery`, expandable Topic cards with met/unmet prerequisite pills, and expanded Subtopic rows with `Theory X/30%`, `MCQ`, `Code`, `E`/`M`/`H` tier indicators, mini progress rings, and 1-click React-memory-only `Study` / `Quiz` / `Code` links).
- **Documentation Reconciliation (`docs/ARCHITECTURE.md`, `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, `docs/IMPLEMENTATION_LOG.md`)**:
  - Reconciled docs to accurately reflect offline LaTeX rendering, auto-sizing composers, cooperative admission control, `0014_curriculum_mastery_engine` + 3-language catalog (`38` topics, `161` subtopics), 30/70 3-tier adaptive mastery engine, Grand Language Quizzes, bounded syntax partial logic credit, the 4-option Prerequisite Modal, curriculum-filtered Chat History, and the circular-ring Analytics Roadmap.

### Verification
- Full backend suite (`python -m unittest discover -s tests -v` in `backend/`): `Ran 272 tests in 458.603s — OK (skipped=1)` (`271` passed, `1` skipped Windows symlink privilege check).
- Frontend tests (`npm test` in `frontend/`): `67/67` passing in `frontend/src/shell.test.ts` (including `CircularProgressRing` clamping/colors, roadmap API clients, `E`/`M`/`H` tier badges, prerequisite met checks, and `Study`/`Quiz`/`Code`/`Grand Quiz` handoffs).
- Production build (`npm run build` in `frontend/`): `tsc -b && vite build` passed cleanly (`365` modules, `11.11s`).


---

## Multi-Subtopic Curriculum Classification, `conversation_tags` (`0015`), Analytics Sync, Resilient Micro-Batch Quizzes & 16k Code Paste Trimming (2026-12-14)

### Summary of Changes
- **Schema & Migration `0015_conversation_tags_and_categories` (`backend/app/models/ai_tutor.py`, `backend/app/models/__init__.py`, `backend/alembic/versions/0015_conversation_tags_and_categories.py`, `backend/scripts/reset_learning_data.py`, `backend/app/services/tutor_persistence.py`)**:
  - Added `ConversationTag` (`conversation_tags` table with `ON DELETE CASCADE` on `conversation_id`, `ON DELETE SET NULL` on `topic_id`/`subtopic_id`/`concept_id`, `confidence`, `source`, and `uq_conversation_tags_conv_topic_subtopic`) and `TopicConversation.general_category` constrained to 6 fixed off-curriculum categories (`Lab & Assignment`, `Debugging & Code Review`, `Algorithms & Problem Solving`, `Databases & SQL`, `Systems & CS Fundamentals`, `General Programming`).
  - Added fail-closed `0015` downgrade guard blocking downgrade if `conversation_tags` rows or non-null `general_category` values exist; updated `reset_learning_data.py` FK order and `delete_conversation_records_in_tx()` cleanup.
- **Context-Aware Language & Curriculum Classifier + Anti-Inflation Study Attribution (`backend/app/services/curriculum_catalog.py`, `backend/app/services/topic_detection.py`, `backend/app/services/prerequisite_readiness.py`, `backend/app/api/tutor.py`)**:
  - Enriched natural student keywords across all 38 topics and 161 subtopics (e.g., `"data structures"`/`"dsa"`, `"oop"`, `"for loop"`, `"do-while"`, `"pointers"`, `"stl"`, `"collections"`, `"streams"`, `"recursion"`, `"sorting"`, `"searching"`, `"concurrency"`).
  - Updated `infer_language_slug()` to prioritize explicit language mentions/syntax in the message (`"teach data structures in cpp"` -> `cpp` + `cpp-dsa-core`, clean C++ title, `check-prerequisites` `should_prompt=True`) over workspace selector defaults, and added `detect_curriculum_matches()` with `ConversationClassificationContext`, confidence bands, max-2 subtopics/turn anti-inflation cap, broad-topic intro subtopic fallback, and `classify_general_category()`.
  - Persisted multi-subtopic tags into `conversation_tags` and emitted idempotent `tutor.subtopic.studied` `LearningEvent`s for strongly matched subtopics (or conversation fallback) on substantive permanent tutor turns.
- **Assessment-to-Analytics Sync (`backend/app/services/curriculum_mastery_service.py`, `backend/app/services/assessment_service.py`, `backend/app/services/practical_challenge_service.py`)**:
  - Ensured `submit_assessment_answer()` and `submit_challenge_solution()` emit complete `topic_id`, `subtopic_id`, `language_slug`, and `score_ratio` fields, and updated `recompute_subtopic_mastery_for_student()` to resolve missing `subtopic_id`/`topic_id` from linked `AssessmentItem`/`AssessmentSession` rows and support `challenge.attempted`.
- **Unified Cross-Language & Multi-Tag Chat History Filtering (`backend/app/api/curriculum.py`, `backend/app/schemas/curriculum.py`, `backend/app/api/tutor.py`, `backend/app/schemas/tutor.py`)**:
  - Extended `GET /api/curriculum/filter-options` with `unified_topics` and `general_categories`, and extended `GET /api/tutor/conversations` and `ConversationResponse` with `tags`, `general_category`, and `concept_slug`/`general_category` filtering joining `conversation_tags`.
- **Resilient Micro-Batch MCQ & Grand Quiz Generation (`backend/app/services/llm_provider.py`, `backend/app/services/assessment_service.py`, `backend/app/schemas/assessment.py`)**:
  - Extended `OllamaProvider` to accept JSON Schema dicts in `response_format` (`format` parameter) and per-request `timeout_seconds`.
  - Switched MCQ & Grand Language Quiz generation (`8` default, `12`, `5..15`) to 2-question micro-batches with `GeneratedMixedMCQBatch.model_json_schema()`, forgiving per-item salvage, normalized stem/snippet duplicate rejection, up to 2 shortfall retries, and curated SQLite fallback.
- **16,000-Char Code Paste & Dynamic `num_ctx=8192` History Trimming (`backend/app/schemas/tutor.py`, `backend/app/services/ai_context.py`, `backend/app/api/tutor.py`)**:
  - Raised `ChatMessageCreateRequest.content` and `PrerequisiteCheckRequest.message` limits to `16000` chars and added `trim_chat_history_for_context()` preserving the system prompt and full latest user message while trimming older history turns to fit `num_ctx=8192`.

### Verification
- Added `backend/tests/test_curriculum_classification_and_resilience.py` (`6/6` passing).
- Full backend suite (`python -m unittest discover -s tests -v` in `backend/`): `Ran 278 tests in 249.388s — OK (skipped=1)` (`277` passed, `1` skipped Windows symlink privilege check).

---

## Frontend UI Polish: Dark-Mode Select Contrast, Streamlined Assessments, Unified Chat History, Humanized Mistake Labels, Settings Cleanup & 16k Tutor Code Paste (2026-12-14)

### Summary of Changes
- **Dark-Mode `<select>` / `<option>` Contrast (`frontend/src/index.css`)**:
  - Set `color-scheme: light;` under `:root, [data-theme="light"]` and `color-scheme: dark;` under `[data-theme="dark"]`, plus explicit `select`, `select option`, and `select optgroup` colors (`background-color: var(--bg-surface); color: var(--text-primary);`).
- **Streamlined Assessments Launcher & 240s Timeout (`frontend/src/api/client.ts`, `frontend/src/assessmentHelpers.ts`, `frontend/src/components/AssessmentsPage.tsx`)**:
  - Removed the separate `"Or Custom Topic (auto-maps to curriculum)"` input below Subtopic; added search match count and an inline `"Use '<query>' as custom topic"` `<option>` fallback when a search matches zero curriculum topics.
  - Updated Grand Language Quiz length pills to `8 Questions` (default) and `12 Questions`, raised `createAssessmentSession` / `createChallengeSession` timeout to `240_000` ms (`ASSESSMENT_CREATE_TIMEOUT_MS`), added generating progress note (`ASSESSMENT_GENERATING_NOTE`), and synchronized the top-bar language selector with Assessments language pills and Roadmap deep links.
- **Unified Cross-Language & Multi-Tag Chat History Filters (`frontend/src/api/client.ts`, `frontend/src/chatHistoryHelpers.ts`, `frontend/src/components/ChatHistoryPage.tsx`)**:
  - Extended `CurriculumFilterOptionsResponse` (`unified_topics`, `general_categories`), `ConversationResponse` (`tags`, `general_category`), and `listConversations` (`conceptSlug`, `generalCategory`).
  - When `All Languages` is selected, Topic dropdown shows unified cross-language topics (`concept:<slug>`) and `General / Labs` categories (`general:<category>`); when a specific language is selected, Topic and Subtopic dropdowns scope strictly to that language. Multi-tag `tags` + `general_category` pills render cleanly on each conversation row.
- **Humanized Recurring Mistake Labels & Settings Cleanup (`frontend/src/analyticsHelpers.ts`, `frontend/src/components/AnalyticsPage.tsx`, `frontend/src/components/SettingsPage.tsx`)**:
  - Added `formatRecurringPatternLabel()` to convert raw snake_case codes (e.g., `recurring_misconception`, `syntax_error`) into readable labels in Analytics.
  - Removed the unused `Storage Directories (Optional)` section (`Workspace Directory`, `Backup Directory`) from `SettingsPage.tsx`.
- **16,000-Char Tutor Code Pasting, Language Sync & `+ Paste Code` Helper (`frontend/src/tutorState.ts`, `frontend/src/components/TutorPage.tsx`, `frontend/src/index.css`)**:
  - Raised `MAX_TUTOR_MESSAGE_CHARS` to `16_000`, wired `resolveTutorLanguageSlug(workspaceLanguage, settings?.preferred_language)` into prerequisite checks and conversation creation, added a collapsible `+ Paste Code` monospace drawer wrapping pasted code in fenced Markdown blocks on send, and added a subtle `X / 16,000` counter shown only above `4,000` characters.

### Verification
- Frontend unit tests (`npm test` in `frontend/`): `68/68` passing in `frontend/src/shell.test.ts`.
- Production build (`npm run build` in `frontend/`): `tsc -b && vite build` passed cleanly (`365` modules, `5.59s`).

---

## Residual-File Audit, Live E2E Cross-Tab Verification & Documentation Reconciliation (2026-12-14)

### Summary of Changes
- **Stop-Word Keyword Hardening (`backend/app/services/curriculum_catalog.py`)**:
  - Replaced bare English stop-words (`"with"`, `"and"`, `"or"`, `"not"`) in `py-file-io-with-context` and `py-operators-expressions` with specific multi-word phrases (`"with open"`, `"context manager"`, `"file read"`, `"file write"`, `"logical operator"`, `"boolean operator"`) so out-of-curriculum SQL/lab prompts are not misclassified into Python File I/O.
- **Residual-File Audit**:
  - Audited `backend/app/` (`0` unreferenced files) and `frontend/src/` (`0` completely unreferenced files; `6` legacy page components `ConversationHeaderExtras.tsx`, `CrossLanguagePage.tsx`, `HintPanel.tsx`, `RecommendationsPage.tsx`, `RevisionPage.tsx`, and `TopicsPage.tsx` have 0 runtime imports in `App.tsx` but remain referenced in `docs/` and were preserved intact per safety rules).
- **Documentation Reconciliation (`docs/ARCHITECTURE.md`, `docs/FEATURE_STATUS.md`, `docs/TESTING.md`, `docs/IMPLEMENTATION_LOG.md`)**:
  - Reconciled all docs to reflect `0015_conversation_tags_and_categories`, multi-tag classification, 6 fixed general categories, JSON-Schema micro-batch resilient quizzes (`8`/`12` Grand Quiz), `16,000`-char code paste + `+ Paste Code` drawer, dark-mode `<select>` contrast, humanized Analytics mistake labels, clean Settings, and verified test/E2E results.

### Verification
- **Backend Full Suite (`python -m unittest discover -s tests -v` in `backend/`)**: `Ran 278 tests in 643.044s — OK (skipped=1)` (`277` passed, `1` skipped Windows symlink privilege check).
- **Frontend Suite & Build (`frontend/`)**: `npm test` (`68/68` passing) and `npm run build` (`tsc -b && vite build`, `365` modules, `12.37s`) passed cleanly.
- **Live End-to-End Cross-Tab Verification (`%TEMP%\study_buddy_verify_final`, live FastAPI + Vite + Ollama `qwen2.5-coder:3b`)**:
  - Scenario 1 (Prerequisite Popup + Language Sync): `"teach data structures in cpp"` resolved to `cpp` / `cpp-dsa-core`, `should_prompt=True` (`2` unmet prerequisites), `"already_know"` credited `15.0%`, streaming study credited `10.0%` on `cpp-dsa-core`.
  - Scenario 2 (Multi-Tag & Unified Filtering): Multi-turn C++ loop chat tagged `cpp-for-loops`, `cpp-while-loops`, `cpp-do-while-loops` (`10.0%` each) and matched both `concept_slug=concept-loops-and-iteration` and `language_slug=cpp&subtopic_slug=cpp-for-loops`.
  - Scenario 3 (General Lab Category): SQL `INNER JOIN` / `GROUP BY` lab prompt classified as `Databases & SQL` with `overall_mastery_percent` (`1.1%`) unchanged.
  - Scenario 4 (Long Code Paste): `8,998`-char C++ program accepted without truncation and streamed a `2,693`-char grounded explanation.
  - Scenario 5 (Resilient Quizzes + Analytics Sync): `cpp-for-loops` MCQ quiz (`2` items, zero `AI_INVALID_QUESTION`) raised C++ `assessment_avg` to `0.1% > 0%`; `8`-question C++ Grand Language Quiz generated `6` valid items with zero `AI_INVALID_QUESTION` errors.
  - Scenario 6 (SPA Routes): `/`, `/assessments`, `/chat-history`, `/analytics`, `/settings` all returned HTTP `200` with `<div id="root">`.
- **Active DB Integrity**: `%LOCALAPPDATA%\StudyBuddy\data\study_buddy.db` verified unchanged before and after (`937,984` bytes, SHA-256 `800F6328C8A19DCDAD146B2C0AACA0D47DB567087C9ECB28AA4471F3A7152615`); `%TEMP%\study_buddy_verify_final` deleted.

---

## Streaming Runaway Guard, Output Token Caps & Disconnect Abort (`tutor.py`, `temp_chat.py`, `llm_provider.py`, `client.ts`) (2026-12-14)

### Root Cause
1. `OllamaProvider._build_chat_request()` omitted `num_predict` and `repeat_penalty`, allowing local 3B CPU inference (`qwen2.5-coder:3b`) to run unbounded up to `num_ctx=8192` or enter trailing repetition/whitespace loops.
2. `post_conversation_message_stream()` (`tutor.py`) and `temp_chat_reply_stream()` (`temp_chat.py`) iterated synchronous `provider.chat_stream()` directly inside `async def event_stream()` without `Request.is_disconnected()` polling or upstream socket abort.
3. No runaway-output guardrail existed to cap consecutive blank lines, repeated lines/blocks, or maximum streamed characters.

### Summary of Changes
- **Config (`backend/app/config.py`)**: Added `ai_max_output_tokens` (`1024` default, `128..4096`) and `ollama_stream_read_timeout_seconds` (`45.0s` default, `5.0..120.0`).
- **Provider & Async Disconnect Bridge (`backend/app/services/llm_provider.py`)**:
  - Added `max_tokens`, `repeat_penalty`, `stop`, and `register_abort` to `LLMChatRequest`; streaming calls now send `num_predict=1024`, `repeat_penalty=1.1`, and per-chunk read timeout (`<= 45.0s`), break immediately on `done: true`, and close the underlying `urllib` response in `finally`.
  - Added `StreamOutputGuard` (character ceiling, consecutive blank lines, repeated lines, and `>= 40`-char repeated block detection) and `iter_chat_stream_with_disconnect()` (worker thread + `asyncio.Queue` + `is_disconnected()` polling that aborts the upstream socket immediately on disconnect/Stop).
- **Streaming Endpoints & Frontend Cancel (`backend/app/api/tutor.py`, `backend/app/api/temp_chat.py`, `frontend/src/api/client.ts`)**:
  - Wired `iter_chat_stream_with_disconnect()` + `StreamOutputGuard` into both streaming endpoints with guaranteed `AIAdmissionController` lease release in `finally`.
  - Updated `consumeSseResponse()` (`client.ts`) to cancel the `ReadableStream` reader in `finally` when aborted.

### Verification
- **Backend Full Suite (`python -m unittest discover -s tests -v` in `backend/`)**: `Ran 280 tests in 615.763s — OK (skipped=1)` (`279` passed, `1` skipped Windows symlink privilege check), including new tests in `test_llm_provider.py` and `test_chat_streaming.py`.
- **Frontend Suite & Build (`frontend/`)**: `npm test` (`68/68` passing) and `npm run build` (`tsc -b && vite build`, `365` modules, `12.95s`) passed cleanly.
- **Live Ollama (`qwen2.5-coder:3b`) Check (`%TEMP%\study_buddy_stream_verify`)**: `"explain basics of cpp"` streamed cleanly (`60.12s`, `823` tokens, `3,365` chars), emitted `done`, persisted the assistant message, and Ollama CPU dropped immediately to idle (`OLLAMA_CPU_DELTA_2S=0`).

---

## Adaptive Output Token Budgets, `done_reason` Continuation & Rolling Context Summaries (2026-12-14)

### Summary of Changes
- **Adaptive Output Token Budgets & `done_reason` (`backend/app/services/llm_provider.py`, `backend/app/api/tutor.py`, `backend/app/api/temp_chat.py`)**:
  - Added `resolve_chat_max_output_tokens()` (`"concise"` `768`, `"balanced"` `1536`, `"detailed"` `2560`, brief cues `<= 640`, deep cues / continuation `+768` up to ceiling `3072`–`4096`) and dynamic `StreamOutputGuard` ceilings (`max(12_000, effective_max_tokens * 6)`).
  - Captured Ollama's `done_reason` in `OllamaProvider.chat_stream()` and `iter_chat_stream_with_disconnect()` (`StreamMetadata`), propagating `done_reason`, `truncated` (`done_reason == "length"`), and `max_output_tokens` in SSE `done`.
- **Seamless In-Place Continuation (`backend/app/schemas/tutor.py`, `backend/app/services/tutor_persistence.py`, `backend/app/api/tutor.py`)**:
  - Added `POST /api/tutor/conversations/{conversation_id}/messages/continue/stream` (`ChatMessageContinueRequest`), validating ownership and latest-assistant target (`409` otherwise), resuming from the trailing ~400-char seam anchor, appending via `merge_continuation_text()` onto the existing `TopicMessage.content`, and emitting zero extra `tutor.subtopic.studied` events or Prerequisite Popup checks.
- **Non-Blocking Rolling Context Retention (`backend/app/services/ai_context.py`, `backend/app/api/tutor.py`)**:
  - Added `build_deterministic_rolling_summary()` and `trim_chat_history_with_summary()` injecting `"Earlier Conversation Summary:"` into the system prompt whenever older turns are trimmed inside `num_ctx=8192`, persisting deterministic summaries immediately when absent and scheduling cooperative `background=True` Ollama summary refreshes via `BackgroundTasks`.
- **Frontend "Continue generating" UI (`frontend/src/api/client.ts`, `frontend/src/tutorState.ts`, `frontend/src/components/TutorPage.tsx`, `frontend/src/components/PdfWorkspacePage.tsx`, `frontend/src/index.css`)**:
  - Extended `SseDoneMetadata` (`truncated`, `done_reason`, `assistant_message_id`, `max_output_tokens`), added `streamContinueTutorMessage()` and `appendContinuationChunk()`, and rendered **`Continue generating`** + `"Response reached length limit"` below truncated assistant bubbles in both AI Tutor and PDF Split-Screen Chat.

### Verification
- **Backend Full Suite (`python -m unittest discover -s tests -v` in `backend/`)**: `Ran 281 tests in 538.239s — OK (skipped=1)` (`280` passed, `1` skipped Windows symlink privilege check), including new tests in `test_llm_provider.py` and `test_chat_streaming.py`.
- **Frontend Suite & Build (`frontend/`)**: `npm test` (`69/69` passing in `shell.test.ts`) and `npm run build` (`tsc -b && vite build`, `365` modules, `10.28s`) passed cleanly.

---

## PDF Auto-Tagging, Split-Screen Multi-Tagging, PDF Library Tag Pills & Chat History `chat_type` Filter (2026-12-14)

### Summary of Changes
- **Deterministic Auto-Tagging on PDF Upload (`backend/app/services/pdf_service.py`)**:
  - Added `_build_pdf_classification_sample()` (`pdf.title` + first ~2,500 chars of extracted chunks) and `_auto_tag_pdf_conversation_in_tx()` inside `_persist_validated_pdf()`, running deterministic `detect_curriculum_matches()` with zero LLM calls and **zero** `tutor.subtopic.studied` `LearningEvent`s (no upload mastery inflation), while preserving `title` and `custom_topic_title`.
  - Populates `conversation_tags` (`source="auto"`, up to 3 tags) + primary `language_slug`/`topic_id`/`subtopic_id`, or `general_category` when off-curriculum.
- **PDF Split-Screen Multi-Tagging (`backend/app/api/tutor.py`)**:
  - Updated `_run_silent_background_detection()` and `post_conversation_message_stream()` so substantive PDF chat turns (`>= 12` user chars, `>= 120` assistant chars) merge newly discussed subtopics (max 2/turn) into `conversation_tags` or set `general_category` if still untagged, emit idempotent `tutor.subtopic.studied` events ONLY for strongly matched curriculum subtopics (still subject to `30%` theory cap), never overwrite `custom_topic_title`/`title`, and preserve Prerequisite Popup exclusion (`pdf_document_id IS NOT NULL`).
- **Chat Type Filter & PDF Library Tag Exposure (`backend/app/services/tutor_persistence.py`, `backend/app/api/tutor.py`, `backend/app/schemas/pdf.py`, `backend/app/api/pdfs.py`)**:
  - Extracted shared `hydrate_tag_responses()` in `tutor_persistence.py` and added `chat_type: Literal["all", "tutor", "pdf"] = "all"` to `GET /api/tutor/conversations` composing cleanly with `language_slug`, `topic_slug`, `subtopic_slug`, `concept_slug`, `general_category`, and `q`.
  - Extended `PdfDocumentResponse` (`PdfDocumentSummary` / `PdfDocumentDetail`) and `GET /api/pdfs` / `GET /api/pdfs/{id}` with `language_slug`, `general_category`, and `tags`, and extended `GET /api/pdfs?q=...` to match linked tag titles, `general_category`, and `language_slug`.
- **Frontend UI (`frontend/src/api/client.ts`, `chatHistoryHelpers.ts`, `pdfHelpers.ts`, `ChatHistoryPage.tsx`, `PdfWorkspacePage.tsx`, `index.css`)**:
  - Added `chat_type` query param support to `listConversations()`, `Type` selector (`All Chats` / `AI Tutor` / `PDF Chats`) in `ChatHistoryPage.tsx` (included in `Clear` reset), `buildPdfLibraryTagPills()` in `pdfHelpers.ts`, and compact `.pdf-library-tags` pills on PDF Library cards in `PdfWorkspacePage.tsx`.

### Verification
- **Backend Tests (`backend/`)**:
  - `python -m unittest tests.test_pdf_feature -v`: `8/8` passing (including new `test_07_pdf_upload_auto_tagging_zero_mastery_inflation_and_tag_search` and `test_08_pdf_split_chat_multi_tagging_prereq_exclusion_chat_type_filter_and_delete`).
  - `python -m unittest discover -s tests -v`: `Ran 283 tests in 580.451s` (`281` passed, `1` skipped Windows symlink privilege check, `1` transient same-millisecond UUID tie-breaker flake in `test_tutor_persistence.test_02_conversations_messages_summaries_lectures_and_ownership`, which passed `2/2` on immediate re-run in `9.711s`).
- **Frontend Suite & Build (`frontend/`)**:
  - `npm test`: `70/70` passing in `frontend/src/shell.test.ts`.
  - `npm run build`: `tsc -b && vite build` passed cleanly (`365` modules, `12.00s`).

---

## Backend Accuracy Fixes: MCQ Ground-Truth Verification, Typo-Tolerant Multi-Tagging, Personalized Prerequisite Rewriting & Podman Partial Test Credit (2026-12-14)

### Summary of Changes (Zero DB Migrations)
1. **Ground-Truth MCQ & Output-Prediction Verification (`backend/app/services/assessment_service.py`, `prompt_templates.py`, `execution_adapter.py`)**:
   - Registered `assessment_mcq_mixed_batch` `v3` and `assessment_grand_quiz_batch` `v2` requiring `correct_option_label`, verbatim `correct_option_text`, and `correct_index`.
   - Added `_resolve_correct_option_index()` (prioritizing unique `correct_option_text` and option-text matching before numeric indexing to eliminate off-by-one ambiguity) and `_check_explanation_consistency()`.
   - Added `_wrap_snippet_for_verification()` and `_verify_output_prediction_with_podman()` (`run_timeout_seconds <= 4.0s`) to auto-correct `output_prediction` answer keys to actual Podman `stdout` and reject uncompilable/optionless items.
2. **Typo-Tolerant, Compound-Word & Assistant-Response-Aware Multi-Tagging (`curriculum_catalog.py`, `topic_detection.py`, `tutor.py`)**:
   - Added compound/variant keywords (`datatypes`, `forloop`, `whileloop`, `dowhile`, `ifelse`, `switchcase`, `linkedlist`, `hashmap`, `arraylist`) in `curriculum_catalog.py`.
   - Added O(n) Damerau-Levenshtein distance `<= 1` matching for alphabetical tokens `>= 5` (`_is_damerau_levenshtein_le_1`) and `_extract_assistant_structured_signals()` in `topic_detection.py`, allowing up to 4 subtopics within the same active topic plus heading-taught prerequisite topics without losing earlier `conversation_tags`.
   - Updated `post_conversation_message_stream()` in `tutor.py` to run post-stream classification using both user prompt and assistant response and emit idempotent `tutor.subtopic.studied` events for all genuinely taught subtopics.
3. **Personalized Prerequisite Prompt Rewriting (`schemas/tutor.py`, `prerequisite_readiness.py`, `tutor.py`)**:
   - Extended `PrerequisiteResolveRequest` with `original_message` and `PrerequisiteResolveResponse` with `rewritten_prompt` and `unstudied_prerequisites`.
   - Filtered prerequisites against `SubtopicMasteryRecord` + cross-language mastery (`_classify_prerequisites_for_student`) so `teach_brief` and `teach_detailed` target only unstudied prerequisites (`< 15%`), while `already_know` and `skip` return `rewritten_prompt = None`.
4. **Verified Partial Test-Pass Credit (`schemas/learning_event.py`, `schemas/challenge.py`, `practical_challenge_service.py`, `curriculum_mastery_service.py`)**:
   - Added `"podman_partial_tests"` to `EvidenceOrigin` and `partial_credit_percent` to `ChallengeAttemptResponse`.
   - Awarded deterministic `partial_ratio = round(min(0.85, passed_tests / total_tests), 4)` when `0 < passed_tests < total_tests` (keeping `status="failed"`, `0/4` and `draft_unexecuted` at `0.0`), with `_detect_demonstrated_subtopic_id()` for broad-topic challenges (`1.0x` on demonstrated subtopic, `0.5x` on siblings in `recompute_subtopic_mastery_for_student()`).

### Verification
- **Backend Full Suite (`python -m unittest discover -s tests -v` in `backend/`)**: `Ran 287 tests in 293.457s — OK (skipped=1)` (`286` passed, `1` skipped Windows symlink privilege check), including new tests in `test_adaptive_and_grand_assessments.py`, `test_curriculum_classification_and_resilience.py`, and `test_prerequisite_popup.py`.
- **Migrations / Scope Check**: Zero Alembic migrations added (head remains `0015_conversation_tags_and_categories`); zero frontend, launcher script, or `project-reference/` files modified.

---

## Frontend Accuracy Wiring: Personalized Prerequisite Prompts, Partial Test-Pass Callout & Multi-Topic Chat History Pills (`2026-12-15`)

### Summary of Changes
- **Personalized Prerequisite Popup Flow (`frontend/src/api/client.ts`, `frontend/src/tutorState.ts`, `frontend/src/components/PrerequisiteModal.tsx`, `frontend/src/components/TutorPage.tsx`)**:
  - Extended `PrerequisiteResolveRequest` with `original_message` and `PrerequisiteResolveResponse` with `rewritten_prompt` and `unstudied_prerequisites`.
  - Updated `PrerequisiteModal.tsx` Options 1 and 2 to display the exact unstudied prerequisite list, and added `selectPrerequisiteResolvedMessage()` in `tutorState.ts` so `TutorPage.tsx` sends `resolved.rewritten_prompt || pendingMessage` + `resolved.prompt_instruction` for `teach_brief`/`teach_detailed` and leaves `already_know`/`skip` unchanged (preserving `targetConv` across auto-created and existing chats).
- **Partial Test-Pass Credit Callout (`frontend/src/api/client.ts`, `frontend/src/assessmentHelpers.ts`, `frontend/src/components/AssessmentsPage.tsx`, `frontend/src/index.css`)**:
  - Added `partial_credit_percent` to `ChallengeAttemptResponse`, `formatPartialTestCreditBanner()` in `assessmentHelpers.ts`, and `.assessment-partial-test-callout` in `AssessmentsPage.tsx` / `index.css` using theme CSS variables for Dark/Light contrast.
- **Multi-Topic Chat History Pills (`frontend/src/chatHistoryHelpers.ts`, `frontend/src/components/ChatHistoryPage.tsx`)**:
  - Added `formatChatHistoryPillsDisplay()` (max 6 visible pills + compact `+N more` overflow badge) so multi-topic chats (e.g. `Variables & Types (C++)` + `Loops (C++)` subtopics) render cleanly without dropping earlier topics.

### Verification
- **Frontend Suite & Build (`frontend/`)**: `npm test` (`73/73` passing in `frontend/src/shell.test.ts`) and `npm run build` (`tsc -b && vite build`, `365` modules, `6.73s`) passed cleanly.
- **Disposable Live Verification (`%TEMP%\study_buddy_bugfix_verify`, FastAPI + Vite + Ollama `qwen2.5-coder:3b` + Podman)**:
  - Scenario 1: `"Explain vairables and datatypes in C++."` followed by `"Now explain loops in detail..."` tagged all 5 subtopics across both `Variables & Types` and `Loops` (`cpp-fundamental-types-sizeof`, `cpp-variables-const-constexpr-casting`, `cpp-for-loops`, `cpp-while-loops`, `cpp-do-while-loops`) and updated `/api/analytics/roadmap/cpp` theory progress for both.
  - Scenario 2: `POST /api/tutor/resolve-prerequisites` (`teach_brief`) returned personalized `rewritten_prompt` and `unstudied_prerequisites` and streamed a grounded refresher + target answer.
  - Scenario 3: `C++ Variables & Types` MCQ session generated `3` validated items with clean `expected_answer` and `explanation_text`.
  - Scenario 4: Podman submission on `challenge-cpp-cf-even-sum` passing `1/2` visible (`1/4` total) tests returned `status="failed"`, `partial_credit_percent=25`, and raised `cpp-control-flow` `coding_score` to `2.5 > 0`.
  - Active DB `%LOCALAPPDATA%\StudyBuddy\data\study_buddy.db` verified byte-for-byte unchanged (`983040` bytes, SHA-256 `0419FE18C14EA6706179C0FC043B11F378FD3DF3754090BFE47379B904120150`) and `%TEMP%\study_buddy_bugfix_verify` deleted.

---

## Study Buddy Brand Logo, Favicon & Animated AI Thinking States (`2026-12-15`)

### Summary of Changes
- **Assets & HTML (`frontend/src/assets/study-buddy-logo.webp`, `frontend/public/{favicon.png,apple-touch-icon.png,study-buddy-logo.webp}`, `frontend/index.html`)**:
  - Moved `study-buddy-logo.webp` out of the repository root into `frontend/src/assets/` and `frontend/public/`, generated crisp `64x64` `favicon.png` and `180x180` `apple-touch-icon.png`, and linked them in `frontend/index.html` with `<meta name="theme-color" content="#090D16" />`.
- **Reusable `<BrandLogo />` (`frontend/src/brandLogoHelpers.ts`, `frontend/src/components/BrandLogo.tsx`, `frontend/src/index.css`)**:
  - Added `<BrandLogo />` supporting `size` (`xs`/`sm`/`md`/`lg`/`xl`), `animated` (rotating conic gradient ring `#3B82F6 -> #10B981 -> #F59E0B -> #8B5CF6` + subtle breathing pulse with `@media (prefers-reduced-motion: reduce)` fallback; logo image itself stays upright/unrotated), and `decorative` accessibility defaults, framed inside a `#090D16` rounded squircle (`border-radius: 22%`) with crisp Dark/Light theme borders.
- **UI Integration (`WorkspaceTopBar.tsx`, `TutorPage.tsx`, `PdfWorkspacePage.tsx`, `TempChatPage.tsx`, `AssessmentsPage.tsx`)**:
  - Added `<BrandLogo size="sm" />` to the top-bar brand lockup, `<BrandLogo size="xl" />` with radial glow to the AI Tutor empty-chat hero, `<BrandLogo size="xs" />` beside `"Study Buddy"` assistant message labels, `<BrandLogo size="sm" animated />` / `<BrandLogo size="xs" animated />` for inline thinking/streaming states across AI Tutor, PDF Split Chat, and Temporary Chat, and `<BrandLogo size="md" animated />` in `.ai-wait-card` for Assessments generation and PDF upload/indexing.

### Verification
- **Frontend Suite & Build (`frontend/`)**: `npm test` (`74/74` passing in `frontend/src/shell.test.ts`, including new `BrandLogo` helper tests) and `npm run build` (`tsc -b && vite build`, `366` modules, `6.17s`) passed cleanly.
- **Bundle Check**: Confirmed `frontend/dist/favicon.png`, `frontend/dist/apple-touch-icon.png`, `frontend/dist/study-buddy-logo.webp`, and `frontend/dist/assets/study-buddy-logo-*.webp` exist in `frontend/dist/`.
- **Scope Check**: Zero backend, database, Alembic, launcher script, or `project-reference/` files modified; no stray `.webp` in repo root.


---

## Weakness Lab Backend: Deterministic Diagnosis, Grounded SSE Coaching & Targeted Practice (`2026-12-15`)

### Summary of Changes
- **Weakness Lab Schemas & Diagnosis Service (`backend/app/schemas/weakness.py`, `backend/app/services/weakness_service.py`)**:
  - Added deterministic `diagnose_weaknesses()` and `build_weakness_focus_context()` inspecting `SubtopicMasteryRecord`, `AssessmentSession`/`AssessmentItem`/`AssessmentAttempt`, and `LearningEvent` rows for the active student.
  - Enforced strict touched-only filtering (zero untouched 0% subtopics in `weak_subtopics` or `available_filters`), mastered exclusion (`>= 75.0` with zero unresolved failures unless explicitly targeted with recorded misses), concrete gap classification (`coding_gap`, `mcq_gap`, `practice_gap`, `theory_gap`), evidence note extraction (without leaking internal DB UUIDs), and deterministic `severity_score` ranking.
- **Prompt Template & Non-Breaking Service Hooks (`backend/app/services/prompt_templates.py`, `backend/app/services/assessment_service.py`, `backend/app/services/practical_challenge_service.py`)**:
  - Registered `weakness_coaching_system` (`version=1`).
  - Added optional `focus_context: str | None = None` and `target_subtopic_ids: list[str] | None = None` to `create_assessment_session()` (plus `focus_context` to `_generate_mixed_mcq_quiz()`, `_generate_grand_quiz()`, `_generate_ai_challenge()`, and `create_challenge_session()`) so all existing callers and tests remain unchanged.
- **Weakness Lab API Router (`backend/app/api/weakness.py`, `backend/app/main.py`)**:
  - Registered `/api/weakness` endpoints: `GET /api/weakness/diagnosis`, `POST /api/weakness/explain/stream` (SSE with `AIAdmissionController`, `iter_chat_stream_with_disconnect()`, `resolve_chat_max_output_tokens()`, `repeat_penalty=1.1`, `45s` timeout, `StreamOutputGuard`, and zero `tutor.subtopic.studied` mastery inflation), `POST /api/weakness/practice/mcq` (persists real `AssessmentSession` visible in `GET /api/assessments/sessions` and updating `/api/analytics/roadmap/{lang}`), and `POST /api/weakness/practice/coding` (targets highest-severity coding-applicable weak subtopic or returns `400 NO_CODING_WEAKNESS_IN_SCOPE`).

### Verification
- **Weakness Lab Suite (`tests/test_weakness_lab.py`)**: `Ran 6 tests in 21.310s — OK` (`6/6` passing).
- **Full Backend Suite (`python -m unittest discover -s tests -v` in `backend/`)**: `Ran 293 tests in 495.914s` — `291` passed, `1` skipped (Windows symlink privilege check in `test_backup.py`), `1` pre-existing date-collision failure in `test_ws05_practical_challenges.py` (`test_04_verified_execution_debugging_evidence_idempotency_and_language_separation`: `assertNotIn("-15", ...)` matched today's date `2026-12-15` in `submitted_at`).
- **Migrations / Scope Check**: Zero Alembic migrations added (head remains `0015_conversation_tags_and_categories`); zero frontend, launcher script, or `project-reference/` files modified.


---

## Weakness Lab Frontend, Date-Collision Test Fix & Live Verification (`2026-12-15`)

### Summary of Changes
- **Typed API Client & Pure Helpers (`frontend/src/api/client.ts`, `frontend/src/weaknessHelpers.ts`)**:
  - Added `buildWeaknessDiagnosisPath()`, `fetchWeaknessDiagnosis()`, `streamWeaknessExplanation()` (reusing `consumeSseResponse()` + `AbortController`), `createWeaknessMcqPractice()`, and `createWeaknessCodingPractice()`.
  - Added pure helpers (`resolveWeaknessLanguage`, `formatWeaknessLanguageLabel`, `getWeaknessGapBadge`, `formatWeaknessSeverity`, `resolveWeaknessScopeFilters`, `getWeaknessEmptyStateCopy`, `hasCodingApplicableWeakness`).
- **Route & Sidebar Tab (`frontend/src/routes.ts`, `frontend/src/App.tsx`)**:
  - Added `/weakness-lab` (**Weakness Lab**) right below `/assessments` in `APP_ROUTES` (`9` total routes, `8` primary nav tabs) and wired `<WeaknessLabPage />` synced with `selectedLanguage`.
- **Weakness Lab Workspace (`frontend/src/components/WeaknessLabPage.tsx`, `frontend/src/index.css`)**:
  - Implemented scope switcher (`Entire Language` | `Topic` | `Subtopic`) with touched-only dropdowns from `available_filters`, honest empty states (`no_activity_yet`, `all_touched_topics_strong`), instant weakness evidence cards (`Theory / MCQ / Code`, gap badges, severity, `evidence_notes`), strictly sequential `Explain & Build Quiz` (streams coaching first, then builds 4-question quiz only after `onDone` without abort/error), `Explain Only`, `Targeted Quiz (MCQ)`, `Targeted Coding Fix`, in-tab MCQ runner synced to `/assessments` with live diagnosis refresh, and in-tab `CodeMirrorEditor` + Podman submission runner with partial test-pass credit callout.
- **Test Fix (`backend/tests/test_ws05_practical_challenges.py`)**:
  - Updated `test_04_verified_execution_debugging_evidence_idempotency_and_language_separation` to exclude `attempt.submitted_at` and check quoted/newline hidden-input markers (`'"-15"'`, `"-15\\n"`) so hidden test-input leakage remains verified without colliding with calendar day `-15` or random UUID hex segments.

### Verification
- **Backend Full Suite (`python -m unittest discover -s tests -v` in `backend/`)**: `Ran 293 tests in 586.445s — OK (skipped=1)` (`292` passed, `1` skipped Windows symlink privilege check in `test_backup.py`).
- **Frontend Suite & Build (`frontend/`)**: `npm test` (`75/75` passing in `frontend/src/shell.test.ts`) and `npm run build` (`tsc -b && vite build`, `370` modules, `7.00s`) passed cleanly.
- **Disposable Live Verification (`%TEMP%\study_buddy_weakness_verify`, FastAPI + Ollama `qwen2.5-coder:3b`)**:
  - Untouched C++ returned `has_sufficient_data=False`, `empty_reason="no_activity_yet"`, `topics_count=0`.
  - Missed MCQ on `cpp-for-loops` surfaced `lang_weak=1`, `topic_weak=1`, `sub_weak=1`, `top_gaps=coding_gap,mcq_gap,theory_gap`.
  - `POST /api/weakness/explain/stream` returned HTTP 200 SSE (`has_token=True`, `has_done=True`, `18,109` bytes).
  - `POST /api/weakness/practice/mcq` persisted a real `AssessmentSession` and answering it updated `/api/analytics/roadmap/cpp` (`mcq_attempts=3`, `mcq_score=7.5`).
  - Active DB `%LOCALAPPDATA%\StudyBuddy\data\study_buddy.db` verified byte-for-byte unchanged (`983040` bytes, SHA-256 `E0E284752957D3DC05B35EC7DFD35B66B9DBB8D0BB8B35F3EB159E8E8AC5E9BB`) and `%TEMP%\study_buddy_weakness_verify` deleted.

---

## Self-Healing Windows Podman-WSL Socket Recovery (`2026-12-15`)

### Summary of Changes
- **Launcher Socket Verification & Recovery (`start_study_buddy.ps1`)**:
  - Replaced `podman machine list` status-only checking with bounded `Invoke-BoundedCommand` (`System.Diagnostics.Process`) running `podman info --format "{{.Host.OCIRuntime.Name}}"` (`10s` timeout).
  - On socket failure/timeout, resolves the default machine name, runs `podman machine stop` (`15s` timeout), cleans up wedged `gvproxy` + `wsl --terminate <machine>` if stop fails/times out, runs `podman machine start` (`35s` timeout), and re-verifies `podman info`; continues launching Study Buddy non-fatally if recovery fails.
- **Runtime Non-Sticky Availability & Auto-Recovery (`backend/app/services/execution_adapter.py`)**:
  - Added `WINDOWS_PODMAN_FALLBACK` (`C:\Program Files\RedHat\Podman\podman.exe`) resolution, `<= 15s` `True`-only status caching (`STATUS_CACHE_TTL_SECONDS`, never caching `False`), and thread-safe `recover_podman_machine()` guarded by `threading.Lock` + `60s` cooldown (`PODMAN_RECOVERY_COOLDOWN_SECONDS`).
  - Integrated transparent single-retry recovery into `ContainerExecutionAdapter.execute_batch()` (on dead socket probe or container run failures, never on student compile/runtime errors) and `check_status(attempt_recovery=True)`, returning `PODMAN_SOCKET_UNREACHABLE_MESSAGE` if recovery fails.
- **API & Service Wiring (`backend/app/api/health.py`, `backend/app/api/coding_lab.py`, `backend/app/services/coding_lab_service.py`, `backend/app/services/practical_challenge_service.py`)**:
  - Added `sandbox_available` / `sandbox_status_reason` to `GET /api/health` (synchronous `force_refresh=True` when `refresh=true`, non-blocking cache/background probe on default polls).
  - Wired `GET /api/coding-lab/status?refresh=true`, `POST /api/coding-lab/check-sandbox` (`force_refresh=True, attempt_recovery=True`), and `submit_challenge_attempt()` (`attempt_recovery=True`).

### Verification
- **PowerShell Parse & Focused Tests**: `start_study_buddy.ps1` parsed with 0 errors; `tests.test_execution_adapter`, `tests.test_health_api`, and `tests.test_sandbox_diagnostics_and_reset` passed (`19/19` in `8.250s`).
- **Live Read-Only Podman Check**: `podman info` returned `crun`; trivial C++ `ContainerExecutionAdapter().execute(...)` returned `status="passed"`, `exit_code=0`, `stdout="podman-ok\n"`, with zero stray containers in `podman ps -a`.
- **Full Backend Suite**: `python -m unittest discover -s tests -v` in `backend/` ran `298` tests in `561.146s` — `OK` (`297` passed, `1` skipped Windows symlink privilege check in `test_backup.py`).
- **Active DB & Exclusions**: `%LOCALAPPDATA%\StudyBuddy\data\study_buddy.db` SHA-256 verified unchanged (`E0E284752957D3DC05B35EC7DFD35B66B9DBB8D0BB8B35F3EB159E8E8AC5E9BB`); zero Alembic migrations (`0015_conversation_tags_and_categories`); `stop_study_buddy.ps1` and `project-reference/` untouched.

---

## C++/Python/Java File Handling Prerequisites & Persistent App-Level AI Tutor Stream Manager (`2026-12-15`)

### Summary of Changes
- **Curriculum Catalog Prerequisites & Keywords (`backend/app/services/curriculum_catalog.py`)**:
  - Updated `cpp-templates-exceptions` prerequisites to `("cpp-functions", "cpp-arrays-strings", "cpp-oop-basics")` (`mandatory`, acyclic) and `java-exceptions-io` prerequisites to `("java-methods-and-classes", "java-arrays-strings", "java-oop-basics")` (`mandatory`, acyclic), matching `python-error-handling` (`"python-functions"`, `"python-data-structures"`).
  - Added `"file handling"`, `"file-handling"`, `"filehandling"`, `"reading files"`, `"writing files"`, `"file operations"` (plus `"file streams"` / `"fstream"` for C++ and `"BufferedReader"` / `"FileReader"` / `"FileWriter"` for Java) to both topic and File I/O subtopic keywords across Python, C++, and Java.
- **Persistent App-Level Tutor Stream Manager (`frontend/src/tutorStreamState.ts`, `frontend/src/context/TutorStreamContext.tsx`, `frontend/src/App.tsx`, `frontend/src/components/TutorPage.tsx`)**:
  - Created pure conversation-scoped stream state & reducer (`tutorStreamReducer`, `getStreamForConversation`, `getActiveStreamConversationId`, `mergeMessagesWithStream`) in `frontend/src/tutorStreamState.ts`.
  - Created `TutorStreamProvider` (`frontend/src/context/TutorStreamContext.tsx`) mounted in `App.tsx` above `<WorkspaceShell>` and all route conditionals, keeping `AbortController` and SSE reading alive across sidebar tab switches, handling `event: done` in the background (`onStreamComplete` → `bumpConversationRefresh()`), and aborting cleanly on **Stop** or `beforeunload`.
  - Refactored `TutorPage.tsx` to attach to `useTutorStream()` scoped strictly by `currentConvId`, removing the component-unmount abort effect and preventing token bleed across `+ New Chat` or conversation switches.
- **Tests (`backend/tests/test_curriculum_seed.py`, `backend/tests/test_prerequisite_popup.py`, `frontend/src/shell.test.ts`)**:
  - Updated `test_curriculum_seed.py` expected `TopicPrerequisite` count (`52` → `56`).
  - Added `test_05_file_handling_in_cpp_python_java_detects_missing_prerequisites` in `test_prerequisite_popup.py`.
  - Added 4 `TutorStreamState` unit tests in `frontend/src/shell.test.ts`.

### Verification
- **Targeted Backend Suite**: `python -m unittest tests.test_curriculum_catalog tests.test_curriculum_seed tests.test_prerequisite_popup tests.test_curriculum_classification_and_resilience tests.test_chat_streaming -v` — `Ran 26 tests in 60.280s — OK`.
- **Frontend Suite & Build**: `npm test` (`79/79` passing) and `npm run build` (`tsc -b && vite build`, `372` modules, `6.88s`) passed cleanly.
- **Active DB & Exclusions**: `%LOCALAPPDATA%\StudyBuddy\data\study_buddy.db` SHA-256 verified unchanged (`983,040` bytes, `87774257CE4CB9A2C642111E8F6E8D4BBB84E605C91F8937F65143CE72C1FB1A`); zero Alembic migrations (`0015_conversation_tags_and_categories`); `start_study_buddy.ps1`, `stop_study_buddy.ps1`, and `project-reference/` untouched.

---

## Surgical Fix: MCQ Code-Snippet Hard Gate & Markdown Rendering (`2026-12-15`)

### Root Cause
- `GeneratedMixedMCQItem._validate_subtype_fields` in `backend/app/services/assessment_service.py` wiped `code_snippet = None` whenever `question_subtype == "conceptual"` and never checked whether the question stem referenced a code snippet, while `GeneratedMCQCandidate` lacked `code_snippet` support and persisted `code_snippet=None`.
- Both `frontend/src/components/AssessmentsPage.tsx` and `frontend/src/components/WeaknessLabPage.tsx` rendered `prompt_text` as raw plain text (`<h3>` / `<p>`) rather than `<ChatMarkdown>`, and did not deduplicate `code_snippet` against fenced code already embedded in `prompt_text`.

### Summary of Changes
- **Backend Hard Gate (`backend/app/services/assessment_service.py`)**:
  - Added `stem_references_code`, `has_valid_fenced_code`, `has_non_empty_code`, and `validate_mcq_code_requirement` rejecting any MCQ with `question_type in {"output_prediction", "debugging"}` or code-referencing stems (`following ... code`, `code snippet`, `this code`, `given code`, `below ... code`, `program below`, `following ... program/snippet`, `output of the following`, etc.) that lacks a non-empty `code_snippet` or fenced code block.
  - Updated `GeneratedMCQCandidate`, `GeneratedMixedMCQItem._validate_subtype_fields`, `_salvage_mixed_mcq_items`, `_fetch_canonical_questions`, Grand Quiz canonical top-up, and `_generate_ai_mcq` persistence so valid `code_snippet` values are preserved and phantom code-reference MCQs are rejected immediately.
- **Frontend Rendering (`frontend/src/assessmentHelpers.ts`, `frontend/src/components/AssessmentsPage.tsx`, `frontend/src/components/WeaknessLabPage.tsx`, `frontend/src/index.css`)**:
  - Added `shouldRenderSeparateCodeSnippet` and `formatCodeSnippetAsMarkdown` helpers; updated both `AssessmentsPage.tsx` and `WeaknessLabPage.tsx` to render `prompt_text` via `<ChatMarkdown>` and render non-duplicate `code_snippet` in a language-tagged `<ChatMarkdown>` code block.
- **Tests (`backend/tests/test_dynamic_assessments.py`, `frontend/src/shell.test.ts`)**:
  - Added `test_05_reject_phantom_code_snippet_mcq` and `test_06_output_prediction_mcq_preserves_and_serializes_code_snippet` in `test_dynamic_assessments.py`, plus 2 unit tests in `frontend/src/shell.test.ts`.

### Verification
- **Targeted Backend Suite**: `python -m unittest tests.test_dynamic_assessments tests.test_ws04_assessments tests.test_weakness_lab -v` — `Ran 16 tests in 37.599s — OK`.
- **Frontend Suite & Build**: `npm test` (`81/81` passing) and `npm run build` (`tsc -b && vite build`, `372` modules, `8.76s`) passed cleanly.
- **Active DB & Migrations**: Zero DB migrations added; `%LOCALAPPDATA%\StudyBuddy\data\study_buddy.db` untouched.


---

## Final GitHub Submission Preparation (`2026-12-15`)

### Summary of Changes
- **Repository Hygiene & Root Artifacts**:
  - Hardened `.gitignore` (`node_modules/`, `*.sqlite*`, `.env.*` with `!.env.example`, `data/`, `backups/`, `*.log`, `*.bak`, `.vscode/`, `.idea/`).
  - Added root `requirements.txt` (`-r backend/requirements.txt`) after auditing all third-party imports in `backend/` and `eval/` against `backend/requirements.txt`.
  - Added MIT `LICENSE` (`2026` — Muhammad Hissan Saqib, Muhammad Rayan Zulfiqar, Muhammad Ahmad Nawaz).
  - Replaced `README.md` with complete submission documentation (overview, demo video link, problem statement, 7 core feature pillars, Mermaid system architecture, prerequisites & Podman/Ollama setup, installation/launch instructions, verified test counts & measured `eval/results/results.md` numbers, limitations, project structure, team contributions, and credits).
  - Included reproducible `eval/` harness and `eval/results/` snapshot.
- **Database & Immutability**:
  - `%LOCALAPPDATA%\StudyBuddy\data\study_buddy.db` untouched (`1,351,680` bytes, SHA-256 `8BF342051CC09CC584DB722229FFC8C16AA19F4E4980DEA1D548C1D2D5C01979`); `project-reference/` untouched.
