# Study Buddy — Testing and Quality Checks

**Last Updated:** `2026-12-15` (`26/26` targeted backend tests for curriculum/prerequisites/streaming, `79/79` frontend tests, `tsc -b && vite build` verified; prior full backend baseline `298` tests [`297` passed, `1` skipped])

## Frontend Commands (from `frontend/`)
- **Install dependencies:** `npm install`
- **Development server:** `npm run dev -- --host 127.0.0.1 --port 5173`
- **TypeScript check & production build:** `npm run build` (`tsc -b && vite build`)
- **Automated unit tests:** `npm test` (`node --test src/shell.test.ts`)

## Backend Commands (from `backend/`)
- **Activate venv (PowerShell):** `& "$env:LOCALAPPDATA\StudyBuddy\venv\Scripts\Activate.ps1"`
- **Install dependencies:** `& "$env:LOCALAPPDATA\StudyBuddy\venv\Scripts\python.exe" -m pip install -r requirements.txt`
- **Development server:** `& "$env:LOCALAPPDATA\StudyBuddy\venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload`
- **Health endpoint check:** `Invoke-RestMethod -Uri http://127.0.0.1:8000/api/health`
- **Automated backend tests:** `& "$env:LOCALAPPDATA\StudyBuddy\venv\Scripts\python.exe" -m unittest discover -s tests -v` (runs against temporary directories/SQLite DBs only; covers DB foundation/migrations, Student & Settings API, centralized storage-path resolution/expansion/error handling, transaction boundaries, and backup/export format, integrity, assets, concurrency, and no-clobber safety; never touches `%LOCALAPPDATA%\StudyBuddy\data\study_buddy.db`).

## Manual Browser Smoke Verification Steps
1. Start backend (`127.0.0.1:8000`) and frontend (`127.0.0.1:5173`).
2. Visit all 10 sidebar routes and confirm active-link highlighting updates.
3. Directly open/refresh `http://127.0.0.1:5173/topics` and confirm it renders without 404.
4. Visit `http://127.0.0.1:5173/nonexistent` and confirm the 404 page renders.
5. Toggle Dark/Light theme, refresh the page, and confirm the selected theme persists.
6. Resize browser width below `768px` and confirm sidebar wraps cleanly.
7. Confirm the System Status panel displays `Status: ok`.

### Owner-Verified Manual Browser Checks (`2026-12-06`, `P01-T06`)
Confirmed working by the Project Owner (manual verification, not automated browser testing):
- All 10 routes, sidebar navigation, and active highlighting
- Direct navigation and page refresh
- 404 page and **Return to Dashboard** action
- Dark/light theme persistence across reload
- Responsive layout below `768px`
- Backend online status, offline detection, and recovery/retry

### Database Lifecycle, Migration & Failure Verification (P02-T09)
- **Initialization & Migration**: `create_app()` does not auto-run migrations; initialize or upgrade via `alembic upgrade head` from `backend/`. `test_db_lifecycle.py` verifies fresh initialization, idempotent re-upgrades, baseline record preservation, and WAL/FK enforcement.
- **Missing / Invalid / Corrupt DB Handling**: Missing parent directories, directory-as-DB paths, invalid/non-SQLite files, and corrupt databases raise `SQLAlchemyError` (or `StoragePathError` for invalid config) without silent fallback or replacement; FastAPI's `SQLAlchemyError` handler returns HTTP 500 `{"detail": "Internal database error."}` without exposing paths, SQL, or connection strings.
- **Restore Edge Cases**: `test_restore.py` (`test_07_...`) additionally verifies missing database payload rejection, manifest size mismatch rejection, and `.restore_staging_*` cleanup on failure.

### Phase 2 Exit-Gate Verification (P02-T10)
- **Persistence Across Restarts**: Verified via `test_phase2_exit_gate.py` (`test_persistence_across_backend_process_restarts`) using two separate `uvicorn` processes against the same temporary SQLite database.
- **Sanitized HTTP Error Handling**: Verified via `test_phase2_exit_gate.py` (`test_sanitized_database_error_over_http`) returning HTTP 500 `{"detail": "Internal database error."}` over HTTP without leaking paths or SQL.
- **Full Backend Suite**: `36` tests (`35` passed, `1` skipped — `test_symlink_in_managed_assets_is_rejected` on Windows without elevated/Developer Mode symlink privilege).

### Learning Event Recording & Retrieval (P04-T10 / P04-T10-R1)
- **Event Types & Privacy**: `backend/tests/test_learning_events.py` (`test_all_10_event_types_idempotency_privacy_and_restart`) verifies all 10 canonical event types, `200` idempotent replay, `409` payload conflict, `ThreadPoolExecutor` concurrent duplicate submission, and `422` rejections for unapproved temporary-chat signals, raw transcript keys, and oversized payloads.
- **Restart & Migration**: Verified across two separate `uvicorn` processes sharing a temporary SQLite database, plus `0004_learning_events` downgrade/re-upgrade (`test_02_migration_0004_downgrade_and_reupgrade`).
- **Skipped Tests**: `test_symlink_in_managed_assets_is_rejected` (`test_backup.py`) remains skipped on Windows hosts without elevated/Developer Mode symlink privileges.

### Local LLM Provider Adapter (P05-T01)
- `backend/tests/test_llm_provider.py` (`OllamaProviderTests`): 5 deterministic mocked-HTTP tests covering valid response + metadata normalization, `is_available()`, malformed JSON/missing `response`, connection/timeout/404 model-unavailable errors, configuration overrides, and no prompt leakage in logs or error messages.

### LLM Availability Status (P05-T02)
- `backend/tests/test_llm_provider.py` (`test_status_states_and_tag_matching`, `test_ai_status_endpoint_returns_sanitized_schema`): verifies `ready`, `model_missing`, `runtime_unavailable`, `status_error`, `:latest` tag normalization, and `GET /api/ai/status` response schema without triggering model generation or downloads.

### Local AI Diagnostic Path (P05-T03)
- `backend/tests/test_ai_diagnostic.py` (`AIDiagnosticTests`): verifies `POST /api/ai/test` with mocked `LLMProvider` (success + 500-char limit, `runtime_unavailable`/`model_missing`/`timeout`/`malformed_response`/`provider_error` sanitized handling, no generation during `GET /api/ai/status`, and failure-then-recovery). Diagnostic requests are strictly user-triggered (no warm-up, no persistence, and may temporarily consume significant system memory when run live).

### Centralized Versioned Prompt Templates (P05-T04)
- `backend/tests/test_prompt_templates.py` (`PromptTemplateTests`): verifies `ai_diagnostic` v1 registration, explicit & default version lookup, unknown ID/version errors, missing variable rejection, deterministic rendering, immutable version coexistence, and `POST /api/ai/test` integration.

### Explicit AI Context Assembly (P05-T05)
- `backend/tests/test_ai_context.py` (`AIContextTests`): verifies deterministic context-free `diagnostic` assembly, explicit `topic_slug` curriculum lookup, and safe missing-topic handling without fabricating data, persisting context, rendering prompts, or calling `LLMProvider`.

### Structured AI Task Schemas (P05-T06)
- `backend/tests/test_ai_schemas.py` (`AISchemaTests`): verifies `AITaskRequest`, `AITaskResponse`, and `AIProvenance` across the 11 `AITaskFamily` literals, strict `extra="forbid"`, bounded text/collection lengths, and exact `template_version` provenance.

### Structured AI Response Parsing & Validation (P05-T07)
- `backend/tests/test_ai_response_parser.py` (`AIResponseParserTests`): verifies strict JSON & single-fence parsing, rejection of empty/malformed/truncated/prose-wrapped output, `extra="forbid"` schema checks, `task_family`/`template_id`/`template_version` provenance matching, and sanitized `AIResponseParseError` messages.

### Bounded AI Timeouts, Cancellation & Retry Policy (P05-T08)
- `backend/tests/test_llm_provider.py` (`test_timeout_bounds_no_retry_and_cancellation`) and `backend/tests/test_ai_diagnostic.py`: verify `1.0–120.0s` timeout bounds, `MAX_GENERATION_RETRIES=0` (no automatic retries on timeout, error, or cancellation), `LLMCancelledError` handling (`status_code="cancelled"`), and response cleanup. Synchronous `urllib` enforces per-socket timeouts and cannot abort in-flight server-side Ollama computation once sent.

### Controlled AI Request Concurrency (P05-T09)
- `backend/tests/test_ai_admission.py` (`AIAdmissionTests`): verifies `AIAdmissionController(max_active=1)` immediate-admission policy, `status_code="busy"` on concurrent `POST /api/ai/test`, unblocked `GET /api/ai/status`, `max_seen == 1`, and guaranteed slot release on success, timeout, and cancellation.

### AI Output Provenance (P05-T10)
- `backend/tests/test_ai_provenance.py` (`AIProvenanceTests`): verifies `build_trusted_provenance()` and `attach_trusted_provenance()` stamp authoritative backend `provider`, `model`, `template_id`, `template_version`, `task_family`, and UTC `generated_at`, override model-claimed provenance, survive JSON serialization roundtrips, and do not persist to the database.

### Privacy-Aware AI Diagnostics (P05-T11)
- `backend/tests/test_ai_diagnostics_logging.py` (`AIDiagnosticsLoggingTests`): verifies `log_ai_event()` emits only allowlisted operational fields (`event`, `provider`, `model`, `status_code`, `duration_ms`, `template_id`, `template_version`) without prompts, responses, or transcripts, and that logging failures do not break generation.

### Phase 6 Learning Prompts & Context Assembly (P06-T02)
- `backend/tests/test_prompt_templates.py` & `backend/tests/test_ai_context.py`: verify `tutor_explain`, `lecture_generate`, `chat_reply`, and `chat_summarize` v1 registration/deterministic rendering, `StudentPreferenceContext` (`StudentSettings`), and bounded `ConversationTurn` history (`MAX_HISTORY_TURNS=20`).

### Permanent Tutor Chat & Generated Lecture Persistence (P06-T03)
- `backend/tests/test_tutor_persistence.py` (`TutorPersistenceTests`): verifies `0005_ai_tutor_chats` upgrade/downgrade/re-upgrade, multiple conversations per student/topic, cross-student ownership enforcement, message role/content validation, deterministic `(created_at, id)` ordering, multiple immutable summaries, and multiple immutable `GeneratedLecture` records for the same `(student_id, topic_id, difficulty_level)`.

### AI Tutor, Lecture & Permanent Topic Chat APIs (P06-T04)
- `backend/tests/test_tutor_api.py` (`TutorApiTests`): verifies `POST /api/tutor/explain`, `POST/GET /api/tutor/lectures`, `GET/POST /api/tutor/conversations`, `GET/POST /api/tutor/conversations/{id}/messages`, and `POST /api/tutor/conversations/{id}/summary` with mocked `LLMProvider` (trusted provenance override, atomic chat turns, cross-student 404 isolation, busy/timeout/connection/malformed rejections, and privacy-safe logging).

- `frontend/src/shell.test.ts` (`P06-T05` additions): verifies `/api/tutor/*` typed client calls, structured error parsing (`ai_busy`, `ai_unavailable`, validation, offline), input validation, lecture section extraction, chronological message sorting, and summary history preservation (`12/12` passing).
- `P06-T06` Phase 6 Exit Gate: full backend suite (`84` tests, `1` skipped), frontend suite (`12/12`), and `tsc -b && vite build` passed. Interactive browser smoke testing against a live Ollama runtime was not run in this session.
- `backend/tests/test_temp_chat_api.py` (`TempChatApiTests`): verifies stateless `POST /api/temp-chat/reply`, bounded history/message validation (`<= 20` turns, `<= 2000` chars), `503` unavailable AI error, `POST /api/temp-chat/extract-insights` non-persistence, and `POST /api/temp-chat/approve-insights` recording only minimal `tutor.temporary_chat.signal_approved` `LearningEvent` without transcript text (`3/3` passing).
- `frontend/src/shell.test.ts` (`P07-T03` additions): verifies `boundTempChatHistory` (`MAX_TEMP_CHAT_TURNS = 20`), `toggleInsightSelection`, and stateless `/api/temp-chat/{reply,extract-insights,approve-insights}` client calls (`15/15` passing).
- `P07-T04` Phase 7 Exit Gate: full backend suite (`87` tests, `1` skipped), frontend suite (`15/15`), and `tsc -b && vite build` passed. Interactive browser smoke testing against a live Ollama runtime was not run in this session.

### P08-T03 — Learning Profile Models & Migration (`2026-12-07`)
- `python -m unittest tests.test_learning_profile_models -v`: `2/2` passing (migration `0006_learning_profile` upgrade/downgrade/re-upgrade, model relationships, uniqueness, `RESTRICT` FK on `LearningEvent`).
- `python -m unittest discover -s tests -v`: **89 tests — OK (skipped=1)**.

### P08-T04 — Deterministic Learning Evidence Derivation (`2026-12-07`)
- `python -m unittest tests.test_learning_profile_derivation -v`: `4/4` passing (weights, idempotency, traceability, language separation, theoretical/practical split, contradictory/stale/hint-revealed handling, failed derivation isolation & retry recovery).
- `python -m unittest discover -s tests -v`: **93 tests — OK (skipped=1)**.

### P08-T05 — Learning Profile Aggregation, Recalculation & Snapshots (`2026-12-07`)
- `python -m unittest tests.test_learning_profile_aggregation -v`: `3/3` passing (empty/insufficient evidence, recalculation idempotency, snapshot duplicate prevention & historical preservation, topic completion progress).
- `python -m unittest discover -s tests -v`: **96 tests — OK (skipped=1)**.

### P08-T06 — Persistent Learning Profile APIs (`2026-12-07`)
- `python -m unittest tests.test_learning_profile_api -v`: `2/2` passing (missing student 404, all 6 `/api/profile/*` endpoints, traceability, 404 concept, recompute idempotency).
- `python -m unittest discover -s tests -v`: **98 tests — OK (skipped=1)**.

### P08-T07 — Learning Profile Dashboard Frontend (`2026-12-07`)
- `npm test` (from `frontend/`): **16/16 passing**.
- `npm run build` (from `frontend/`): `tsc -b && vite build` passed (`dist/` built in 2.56s).

### P08-T08 — Phase 8 Final Integration Verification & Exit Gate (`2026-12-07`)
- **Status:** **PASS** — Phase 8 closed.
- Full backend suite (`python -m unittest discover -s tests -v`): **98 tests in 62.771s — OK (skipped=1)**.
- Frontend suite (`npm test`): **16/16 passing**.
- Frontend build (`npm run build`): `tsc -b && vite build` passed (`dist/` built in 2.96s).
- **Limitation:** Interactive browser smoke testing against a live running backend/Ollama instance was not performed in this session.

### P09-T03 — Recommendation Models & Migration
- `python -m unittest tests.test_recommendation_models -v`: `3/3` passing (migration upgrade/downgrade/re-upgrade, `Recommendation` creation & `ON DELETE RESTRICT` FK, enum `CheckConstraint`s).
- Full backend suite: `Ran 101 tests in 61.714s — OK (skipped=1)`.

### P09-T04 — Deterministic Recommendation Generation Engine
- `python -m unittest tests.test_recommendation_service -v`: `5/5` passing (cold-start & prerequisite gating, remediation/balance & C++/Python separation, single-step difficulty bounds, 7-day dismissal cooldown & 24h deferral non-reset, rollback & student isolation).
- Full backend suite: `Ran 106 tests in 67.770s — OK (skipped=1)`.

### P09-T05 — Recommendation API
- `python -m unittest tests.test_recommendation_api -v`: `3/3` passing (404 on missing student, lazy/explicit refresh & idempotency, lifecycle actions, 422 `defer_hours` validation, 409 invalid transition, 404 ownership/not-found).
- Full backend suite: `Ran 109 tests in 60.556s — OK (skipped=1)`.

### P09-T06 — Optional AI Recommendation Explanations
- `python -m unittest tests.test_recommendation_explain -v`: `3/3` passing (local AI explanation with privacy-safe prompt & unchanged record, deterministic fallback on timeout/busy/empty/oversized output, 404 on missing recommendation).
- Full backend suite: `Ran 112 tests in 63.439s — OK (skipped=1)`.

### P09-T07 — Personalization Engine Frontend
- `npm test` (`frontend/`): `17/17` passing (including `/recommendations` route & typed API client functions).
- `npm run build` (`frontend/`): `tsc -b && vite build` succeeded in `2.60s`.

### P09-T08 — Phase 9 Integration Verification & Exit Gate (PASS)
- Full backend suite: `Ran 112 tests in 73.704s — OK (skipped=1)`.
- Full frontend suite: `npm test` (`17/17` passing) + `npm run build` (`tsc -b && vite build` succeeded in `2.70s`).
- Note: Live Ollama server and interactive browser checks were not executed in this automated gate; AI explanation paths were verified via mocked `OllamaProvider` and `ai_admission` tests.

### P10-T03 — Progressive Hint Backend
- `python -m unittest tests.test_hint_api -v`: `3/3` passing (404 on missing student, insufficient context clarification without event, authoritative sequential progression, Level 4 confirmation gate, AI + busy fallback, privacy-safe `tutor.hint.requested` event recording).
- Full backend suite: `Ran 115 tests in 69.458s — OK (skipped=1)`.

### P10-T04 — Progressive Hint System Frontend
- `npm test` (`frontend/`): `18/18` passing (including `requestHint` Level 1 AI, 409 progression rejection, and Level 4 `confirm_solution_reveal` + deterministic fallback).
- `npm run build` (`frontend/`): `tsc -b && vite build` succeeded in `2.34s`.

### P10-T05 — Hint System Integration & Security Verification
- Full backend suite: `Ran 115 tests in 82.301s — OK (skipped=1)`.
- Full frontend suite: `npm test` (`18/18` passing) + `npm run build` (`tsc -b && vite build` succeeded in `2.87s`).
- Verified: `HintRequest`/`HintResponse` contract alignment, authoritative `LearningEvent` progression, Level 4 `confirm_solution_reveal` gate, C++/Python evidence separation, and absence of raw code/prompts in `LearningEvent.details_json`.

### P10-T06 — Phase 10 Final Verification & Exit Gate (PASS)
- Full backend suite: `Ran 115 tests in 83.940s — OK (skipped=1)`.
- Full frontend suite: `npm test` (`18/18` passing) + `npm run build` (`tsc -b && vite build` succeeded in `3.01s`).
- Limitations: Live Ollama server and interactive browser rendering were not executed in this automated gate; AI hint paths were verified via mocked `OllamaProvider` and `ai_admission` tests.

### P11-T02 — Secure Execution Sandbox & ExecutionAdapter
- `python -m unittest tests.test_execution_adapter -v`: `4/4` passing (fail-closed `sandbox_unavailable`, language/size bounds validation, mocked Podman isolation flags & outcomes, C++ compile error & timeout).
- Full backend suite: `Ran 119 tests in 73.299s — OK (skipped=1)`.
- Blocker noted: WSL2, Podman, and Docker are not installed on the host, so live container execution remains unverified until owner-authorized sandbox installation.

### P11-T03 — Coding Lab Backend API & Learning Events
- `python -m unittest tests.test_execution_adapter tests.test_coding_lab_api -v`: `7/7` passing (bounded `Popen` output reading at `MAX_OUTPUT_CHARS`, 404 on missing student, 503 `SANDBOX_UNAVAILABLE` + `unavailable` event, mocked Python/C++ execution, 409 `EVENT_CONFLICT`, privacy & language separation).
- Full backend suite: `Ran 122 tests in 77.682s — OK (skipped=1)`.

### P11-T04 — Coding Lab Frontend
- `npm test` (`frontend/`): `19/19` passing (including `fetchCodingLabStatus`, `executeCodingLab` Python/C++ with stdin, `compile_error`, and `503 SANDBOX_UNAVAILABLE`).
- `npm run build` (`frontend/`): `tsc -b && vite build` succeeded in `3.46s`.

### P11-T05 — Phase 11 Final Verification & Exit Gate (PASS)
- Full backend suite: `Ran 122 tests in 71.917s — OK (skipped=1)`.
- Full frontend suite: `npm test` (`19/19` passing) + `npm run build` (`tsc -b && vite build` succeeded in `7.26s`).
- Outstanding environment dependency: WSL2 + Podman (or Docker) with `gcc:14` and `python:3.12-slim` images are not yet installed on the host, so live container execution remains unverified (adapter fails closed with `503 SANDBOX_UNAVAILABLE`).

### P12-T02 — Personal Code Library Model & Migration
- `python -m unittest tests.test_code_library_models tests.test_db_lifecycle -v`: `7/7` passing (upgrade/downgrade/re-upgrade `0008_code_library`, `CodeLibraryEntry` creation & `ON DELETE RESTRICT` student FK, language & `32,768`-byte `CheckConstraint`s, DB lifecycle).
- Full backend suite: `Ran 125 tests in 80.428s — OK (skipped=1)` (including backup/restore regression tests).

### P12-T03 — Personal Code Library Backend API
- `python -m unittest tests.test_code_library_api -v`: `3/3` passing (multibyte UTF-8 `32,768`-byte validation, `extra="forbid"`, CRUD, search/filter by `q`/`language_slug`/`topic_id`/`concept_id`/`tag`, 404 `CODE_ENTRY_NOT_FOUND`, 422 invalid curriculum ref, zero fabricated `LearningEvent`s).
- Full backend suite: `Ran 128 tests in 80.781s — OK (skipped=1)`.

### P12-T04 — Personal Code Library Frontend
- `npm test` (`frontend/`): `20/20` passing (including `fetchCodeLibrary`, `createCodeLibraryEntry`, `updateCodeLibraryEntry`, `deleteCodeLibraryEntry`, search/filter query params, and 404 error handling).
- `npm run build` (`frontend/`): `tsc -b && vite build` succeeded in `7.14s`.

### P12-T05 — Phase 12 Final Verification & Exit Gate (PASS; Phase 12 — CLOSED)
- Full backend suite: `Ran 128 tests in 46.210s — OK (skipped=1)` (including `0008_code_library` upgrade/downgrade/re-upgrade and backup/restore regression).
- Full frontend suite: `npm test` (`20/20` passing) + `npm run build` (`tsc -b && vite build` succeeded in `3.84s`).
- Note: Interactive live browser verification was not executed in this automated gate.

### P13-T02 — Cross-Language Comparison Service
- `python -m unittest tests.test_cross_language_service -v`: `6/6` passing (schema rejection of unsupported/identical languages & malformed slugs, complete/partial concept mapping resolution, unknown concept `404` error, strict separation of conceptual/Python/C++ mastery & recurring mistakes, valid AI output with trusted `AIProvenance` and zero fabricated content/events, deterministic fallback on invalid JSON, connection error, timeout, and busy admission).
- Full backend suite: `Ran 134 tests in 88.492s — OK (skipped=1)`.

### P13-T03 — Cross-Language API Endpoints
- `python -m unittest tests.test_cross_language_api -v`: `5/5` passing (route registration in `create_app()`, `/api/cross-language/concepts` listing with `mapping_status`/`q`/`limit`/`offset`, `404 STUDENT_NOT_FOUND` when no local student exists, `404 CONCEPT_NOT_FOUND`, `extra="forbid"` rejection of client-supplied `student_id` & unsupported languages, AI success & disabled/busy/unavailable/timeout/invalid fallback, zero fabricated `LearningEvent`s, and `/api/profile` + `/api/curriculum/topics` regression).
- Full backend suite: `Ran 139 tests in 95.700s — OK (skipped=1)`.

### P13-T04 — Cross-Language Learning Frontend
- `npm test` (`frontend/`): `21/21` passing (including `/cross-language` route matching, `fetchCrossLanguageConcepts` with `q`/`mapping_status` filters, `compareCrossLanguageConcept` distinct-language validation & error handling, mapping/absent-mastery formatting, and in-memory `CodingLabHandoff` language/code preservation).
- `npm run build` (`frontend/`): `tsc -b && vite build` succeeded in `7.55s`.

### P13-T05 — Phase 13 Final Verification & Exit Gate (**P13-T05 — PASS; Phase 13 — CLOSED**)
- Full backend suite: `Ran 139 tests in 60.132s — OK (skipped=1)` (including Phases 6–12 regression, cross-language service & API tests, backup/restore, and migration lifecycle).
- Full frontend suite: `npm test` (`21/21` passing) + `npm run build` (`tsc -b && vite build` succeeded in `6.29s`).
- Privacy, fallback & storage verification: Zero cloud AI fallbacks, zero raw learner data in `ai_diagnostics`, zero new DB migrations or fabricated `LearningEvent`s, and React-memory-only `CodingLabHandoff` (no `localStorage`/`sessionStorage`/`IndexedDB`).
- Note: Interactive live browser rendering and live Ollama runtime inference were not executed in this automated exit gate (covered via mocked `OllamaProvider` and automated unit/API tests).

### P14-T02 — Quick Revision Backend Service
- `python -m unittest tests.test_revision_service -v`: `4/4` passing (catalog & sheet canonical-only filtering excluding drafts/non-canonical items, explicit `empty_sections` for sparse topics, strictly separated conceptual/Python/C++ mastery & recurring mistakes, idempotent `revision.activity.completed` recording with `outcome_status="recorded"`, neutral derivation safeguard proving zero `DerivedEvidence`/mastery inflation while preserving genuine `demonstrated_strength`, and AI `summary_revision` valid output with trusted provenance + `ai_disabled`/`ai_busy`/`ai_timeout`/`ai_unavailable`/`ai_invalid_output` deterministic fallbacks).
- Full backend suite: `Ran 143 tests in 47.135s — OK (skipped=1)`.

### P14-T03 — Quick Revision API
- `python -m unittest tests.test_revision_api -v`: `6/6` passing (route registration in `create_app()`, `404 STUDENT_NOT_FOUND` on all 4 endpoints without an active student, read-only `GET /api/revision/catalog` & `GET /api/revision/sheet` with filters/empty_sections creating zero `LearningEvent`s, `404 REVISION_TARGET_NOT_FOUND` & strict `extra="forbid"` validation, `POST /api/revision/activity` neutral `outcome_status="recorded"` + idempotent replay + `409 IDEMPOTENCY_CONFLICT` + zero mastery inflation, and `POST /api/revision/ai-summary` deterministic fallback & valid non-canonical AI output).
- Full backend suite: `Ran 149 tests in 47.980s — OK (skipped=1)`.

### P14-T04 — Quick Revision Frontend
- `npm test` (`frontend/`): `22/22` passing (including `/revision` route matching, `fetchRevisionCatalog` with `filter`/`language_slug`/`q`, read-only `fetchRevisionSheet` creating zero activity POSTs & `404 REVISION_TARGET_NOT_FOUND` handling, explicit `recordRevisionActivity` (`outcome_status="recorded"`), `requestRevisionAISummary` non-canonical fallback display, mastery/fallback formatting, and in-memory `CodingLabHandoff` construction).
- `npm run build` (`frontend/`): `tsc -b && vite build` succeeded in `4.70s`.

### P14-T05 — Phase 14 Final Verification & Exit Gate (**P14-T05 — PASS; Phase 14 — CLOSED**)
- Full backend suite: `Ran 149 tests in 51.041s — OK (skipped=1)` (including Quick Revision service, derivation neutrality safeguard, API endpoints, and full Phases 2–13 regression).
- Full frontend suite: `npm test` (`22/22` passing) + `npm run build` (`tsc -b && vite build` succeeded in `3.67s`).
- Privacy, neutrality & migration verification: Confirmed zero new DB migrations (`0008_code_library` remains head), zero `localStorage`/`sessionStorage`/`indexedDB` usage in Quick Revision frontend modules, read-only GET endpoints, neutral `revision.activity.completed` (`outcome_status="recorded"`) with zero mastery inflation/dilution, and non-canonical AI/deterministic fallback behavior.
- Note: Interactive live browser rendering and live Ollama runtime inference were not executed in this automated exit gate (covered via mocked `OllamaProvider` and automated unit/API tests).

### Personalized Revision Backend Service (P15-T02)
- `python -m unittest tests.test_personalized_revision_service -v` (`8/8` passing): verifies all 5 deterministic ranking tiers, strict conceptual/Python/C++ separation, conceptual-vs-practical gap detection, 24h post-revision cooldown and negative-event override, progressive refresh intervals (`14d → 21d → 30d`), prerequisite-first boosting and cycle safety, dismissed/deferred recommendation suppression, student isolation, cold-start non-fabrication, read-only guarantee, and local AI explanation provenance + all 5 deterministic fallbacks.
- Full backend suite: `python -m unittest discover -s tests` — `157` tests passing (`1` skipped).

### Personalized Revision API (P15-T03)
- `python -m unittest tests.test_personalized_revision_api -v` (`4/4` passing): verifies route registration and OpenAPI query-parameter bounds (`language_slug` enum, `limit` `1..20`, `include_suppressed` default `false`), `_require_student(db)` `404 STUDENT_NOT_FOUND` enforcement, read-only GET guarantee (zero learning events or DB mutations), suppressed/empty queue behavior, AI explanation trusted provenance (`is_canonical=false`) + all 5 deterministic fallbacks, sanitized `404 REVISION_TARGET_NOT_FOUND`, strict `extra="forbid"` request validation, and zero canonical content writes.
- Full backend suite: `python -m unittest discover -s tests` — `161` tests passing (`1` skipped).

### Personalized Revision Frontend (P15-T04)
- `npm test` (`24/24` passing): verifies personalized revision formatting helpers (priority tiers, focus modes, language scopes, reason codes, suppression labels) and typed `/api/revision/personalized/{queue,explain}` API client (filters, cold-start/suppressed states, read-only queue fetch, deterministic fallback with `is_canonical: false`, and `404 REVISION_TARGET_NOT_FOUND` error handling).
- `npm run build` (`tsc -b && vite build`): succeeded cleanly in `3.75s`.

### Phase 15 Exit Gate Verification (P15-T05)
- **Backend:** `python -m unittest discover -s tests` — `161` passed (`1` skipped, `47.411s`).
- **Frontend:** `npm test` — `24/24` passed (`207.7ms`); `npm run build` (`tsc -b && vite build`) — succeeded (`3.74s`).
- **Audit:** Zero Phase 15 migrations (`0008_code_library` remains head); zero browser storage (`localStorage`/`sessionStorage`/`indexedDB`) in `RevisionPage.tsx` and `revisionHelpers.ts`; **Phase 15 — PASS**.

### Learning Analytics Backend Service (P16-T02)
- `python -m unittest tests.test_analytics_service -v` (`4/4` passing): verifies empty-dataset null ratios and read-only guarantee, all time windows (`7d`, `30d`, `90d`, `all`), distinct `LearningEvent.id` counting (multiple `DerivedEvidence` rows per event), neutral revision/hint exclusion from assessed attempts and mastery, strict conceptual/Python/C++ and theoretical/practical separation, active-student isolation, snapshot trend `insufficient_history` (< 2 snapshots) vs. delta calculations, and contradictory-evidence counting.
- Full backend suite: `python -m unittest discover -s tests` — `165` tests passing (`1` skipped).

### Learning Analytics API (P16-T03)
- `python -m unittest tests.test_analytics_api -v` (`3/3` passing): verifies `/api/analytics/overview` route registration, OpenAPI query parameter bounds (`window` enum `7d|30d|90d|all` default `30d`, `language_slug` enum `conceptual|python|cpp`, no `student_id`), `_require_student` `404 STUDENT_NOT_FOUND`, student isolation, privacy (no `details_json`/raw code exposure), and read-only execution.
- Full backend suite: `python -m unittest discover -s tests` — `168` tests passing (`1` skipped).

### Learning Analytics Frontend (P16-T04)
- `npm test` (`26/26` passing): verifies analytics formatting helpers (windows, language scopes, null ratios -> `"Insufficient evidence"`, trend deltas -> `"Unavailable"`, evidence trend labels) and typed `fetchLearningAnalyticsOverview` client (query filters, `200`/`404` handling).
- `npm run build` (`tsc -b && vite build`): succeeded cleanly in `3.80s`.

### Phase 16 Exit Gate Verification (P16-T05)
- **Backend:** `python -m unittest discover -s tests` — `168` passed (`1` skipped, `60.571s`).
- **Frontend:** `npm test` — `26/26` passed (`349.6ms`); `npm run build` (`tsc -b && vite build`) — succeeded (`4.67s`).
- **Audit:** Zero Phase 16 migrations (`0008_code_library` remains head); zero browser storage (`localStorage`/`sessionStorage`/`indexedDB`) in `AnalyticsPage.tsx` and `analyticsHelpers.ts`; **Phase 16 — PASS**.

### Settings and Preferences Backend (P17-T02)
- `python -m unittest tests.test_settings_preferences_api -v` (`4/4` passing): verifies `ConfigDict(extra="forbid")` on `StudentCreate`, `StudentUpdate`, and `SettingsUpdate`, safe path validation (rejecting `..` traversal, null bytes, and control characters), `404` when active student is missing, partial updates, `POST /api/settings/reset` preserving learning events/profile/code library, and sanitized `GET /api/settings/runtime` (no raw custom paths or internal URLs, `cloud_ai_fallback_enabled=false`, `sandbox_isolation_enforced=true`).
- Full backend suite: `python -m unittest discover -s tests` — `172` tests passing (`1` skipped).

### Settings and Preferences Frontend (P17-T03)
- `npm test` (`28/28` passing): verifies `settingsHelpers.ts` validation (`validateDisplayName`, `validateSafeDirPreference` rejecting `..` traversal and control characters, `formatBackupSize`) and typed client functions (`patchStudent`, `fetchRuntimeSettings`, `resetStudentSettings`, `runAiDiagnosticTest`, `createLocalBackup`).
- `npm run build` (`tsc -b && vite build`): succeeded cleanly in `3.77s`.

### Phase 17 Exit Gate Verification (P17-T04)
- **Backend:** `python -m unittest discover -s tests` — `172` passed (`1` skipped, `51.608s`).
- **Frontend:** `npm test` — `28/28` passed (`215.8ms`); `npm run build` (`tsc -b && vite build`) — succeeded (`4.39s`).
- **Audit:** Zero Phase 17 migrations (`0008_code_library` remains head); zero unapproved browser storage in `SettingsPage.tsx` and `settingsHelpers.ts`; **Phase 17 — PASS**.

### P1 — Local AI Structured Output Contract Fix
- `python -m unittest tests.test_ai_structured_output_contract tests.test_ai_response_parser tests.test_ai_provenance tests.test_prompt_templates tests.test_temp_chat_api tests.test_tutor_api -v` (`22/22` passing): verifies strict `AIModelContentOutput` (`extra="forbid"`, non-blank `summary_text`), rejection of invented keys (`response`, `extra`), missing fields, invalid JSON, and `task_family_mismatch`, backend-owned `task_family`/`validation_status`/`AIProvenance` construction, `OllamaProvider` JSON mode (`"format": "json"`), all 6 updated prompt templates, Temporary Chat + Tutor endpoints, and `503`/`504` unavailable/busy/timeout mappings.
- Live local Ollama (`qwen2.5-coder:7b`) smoke test for `temp_chat_reply` passed (`validation_status="valid"`, `4` structured items).
- Complete backend suite: `python -m unittest discover -s tests` — `178` tests passing (`1` skipped, `58.133s`).

### P2 — OllamaProvider.generate() Caller Integration Fix
- `python -m unittest tests.test_ollama_caller_integration tests.test_revision_service tests.test_revision_api tests.test_personalized_revision_service tests.test_personalized_revision_api tests.test_hint_api tests.test_recommendation_explain -v` (`29/29` passing, `7.387s`): exercises the real synchronous `OllamaProvider.generate(LLMRequest) -> LLMResponse` interface across all 4 callers (Quick Revision, Personalized Revision, Hints, Recommendation Explain), verifying JSON mode, timeout preservation (`20.0s` hints / `15.0s` recommendations), `.text` extraction, tightened exception handling, and deterministic fallbacks.
- Live local Ollama (`qwen2.5-coder:7b`) verification against an isolated temp DB: all 4 workflows returned `source="ai"` (`Quick Revision`, `Personalized Revision`, `Hints`, `Recommendation Explain`).
- Complete backend suite: `python -m unittest discover -s tests` — `179` tests passing (`1` skipped, `82.514s`).

### P3 — Runtime Health Checks & Unified Frontend API Error Handling
- Backend focused: `python -m unittest tests.test_health_api -v` (`4/4` passing, `0.586s`) — verifies read-only SQLite connectivity, `alembic_version` presence, current vs. expected Alembic head (`0008_code_library`), `degraded` reporting on missing/corrupt/unmigrated/outdated DBs without auto-creating or migrating, and zero path/credential leakage.
- Backend full suite: `python -m unittest discover -s tests` — `183` tests passing (`1` skipped, `61.242s`).
- Frontend full suite: `npm test` — `29/29` passing (`467.6ms`), including unified `parseApiErrorResponse` coverage (plain `detail`, nested `detail.code` + `detail.error_code`, FastAPI 422 arrays, and non-JSON/HTML error bodies).
- Frontend production build: `npm run build` (`tsc -b && vite build`) — succeeded (`3.98s`).

### WS-02-T04 — Open-Topic Workspace Verification Gate (`2026-12-08`)
- **Database & Migration (`0009_open_topic_workspace`)**: Verified Alembic head `0009_open_topic_workspace`, disposable `0008 -> 0009` upgrade preserving legacy rows, clean `0009 -> 0008` downgrade with zero open-topic rows, fail-closed `RuntimeError` downgrade when open-topic rows exist, and `PRAGMA integrity_check == "ok"` / `PRAGMA foreign_key_check == []` (including active runtime DB upgraded from `0008` to `0009`).
- **Backend Suite**: `python -m unittest discover -s tests` — `Ran 193 tests in 64.197s — OK (skipped=1)` (1 skipped test is the Windows symlink privilege check).
- **Live Local Ollama (`qwen2.5-coder:7b`)**: `check_status()` returned `ready`; `detect_topic_and_concepts(..., use_ai=True)` succeeded on disposable DB (`ai_enriched`, cold `20.28s`, warm `7.57s`).
- **Frontend Suite & Build**: `npm test` — `50/50` passing (`747.6ms`); `npm run build` (`tsc -b && vite build`) — succeeded (`10.06s`).
- **Live Chrome Browser Verification**: Verified open-topic & canonical conversation creation, Left Panel `q` + `language_slug` search, inline rename, explicit concept confirmation (`Suggested` -> `Confirmed`), Temporary Chat workspace context inheritance/override/ephemerality, Hint Panel & Coding Lab & Today's Focus usability streamlining, zero horizontal overflow across `1440x900` / `1024x768` / `390x844`, zero Study Buddy console errors, zero form-field advisories, and `localStorage` restricted to theme + layout chrome. Note: `POST /api/tutor/lectures` hit a live Ollama `504` timeout during the browser run (endpoint & linkage verified in automated tests).

### WS-03-T02 — Prerequisite Awareness & Cross-Language Transfer Verification Gate (`2026-12-08`)
- **Backend Suite**: `python -m unittest discover -s tests` — `Ran 199 tests in 98.885s — OK (skipped=1)` (1 skipped test is the Windows symlink privilege check).
- **Disposable-DB Verification**: Confirmed `partial` mapping (`transfer_eligible=False`), C++-to-Python and Python-to-C++ direction separation, conceptual vs. practical language-specific evidence separation, zero `OllamaProvider`/external HTTP imports in `prerequisite_readiness.py` and `cross_language_transfer.py`, and read-only `ConceptMasteryRecord` count.
- **Live Chrome Browser Verification**: Verified `PrerequisiteReadinessBanner` across root and dependent topics on `/topics` and `/tutor` (including `"Not Studied"`, `"Limited Evidence"`, `"Details (1)"` / `"Details (2)"`, `"Review Prerequisite"`, `"Study Prerequisite"`, `"Proceed Anyway"` with zero mutations), `/recommendations` and `/revision` alignment, omission of `CrossLanguageTransferCard` when prior mastery is absent (no misleading transfer claims), `/cross-language` side-by-side comparison, `/topics/nonexistent-topic` error state, `F5` context preservation, zero horizontal overflow (`1440x900`, `1024x768`, `390x844`), keyboard `Tab`/`Enter` focus navigation, and zero application console errors or unexpected API failures.
- **Data Integrity**: Pre- and post-browser read-only SQLite snapshots (`study_buddy.db`, Alembic `0009_open_topic_workspace`) matched identically (`students=1`, `concept_mastery_records=0`, `topic_completions=0`, `learning_events=3`, `topic_conversations=4`, `PRAGMA integrity_check=ok`, `PRAGMA foreign_key_check=[]`).
- **Frontend Suite & Build**: `npm test` — `51/51` passing (`772.465ms`); `npm run build` (`tsc -b && vite build`) — succeeded (`8.51s`, `89` modules).

### WS-04-T02 — Assessment Center Verification Gate (`2026-12-08`)
- **Database & Migration (`0010_assessments`)**: Alembic head confirmed `0010_assessments`; disposable `0009 -> 0010 -> 0009 -> 0010` cycle preserved legacy student/event/conversation records and verified all 3 assessment tables, unique/check constraints, indexes, and `PRAGMA integrity_check=ok` / `PRAGMA foreign_key_check=[]`; active local `study_buddy.db` upgraded cleanly (`content_items=22`, `integrity_check=ok`).
- **Backend Suite**: `python -m unittest discover -s tests` — `Ran 204 tests in 157.189s — OK (skipped=1)` (1 skipped Windows symlink privilege check); zero `eval`/`exec`/`subprocess` calls in `assessment_service.py`.
- **Live Chrome Browser Verification**: Verified entry points (`/`, `/topics/python-variables-and-types`, `/tutor` -> `/assessments`) with topic/language inheritance, pre-submission `expected_answer`/`explanation_text` hiding (`null`), correct/incorrect MCQ & normalized output-prediction grading, graceful `503 NO_CURATED_OUTPUT_PREDICTION` fallback on `problem-decomposition`, `"Need a Hint?"` Right Panel integration, completion next steps (`/revision`, `/profile`, `/tutor`), `F5` reload + session review, zero horizontal overflow (`1440x900`, `1024x768`, `390x844`), keyboard navigation (`ArrowDown`/`Tab`/`Enter`), and `localStorage`/`sessionStorage` privacy.
- **Evidence Integrity**: Post-browser read-only SQLite audit confirmed 1:1 attempt-to-`LearningEvent` ratio (5 attempts -> 3 MCQ + 2 output-prediction events, zero events for unanswered items), theoretical/tracing dimensions only (zero `code_execution`/`code_construction`), and Python-only `ConceptMasteryRecord` (`cpp` untouched).
- **Frontend Suite & Build**: `npm test` — `52/52` passing (`319.8401ms`); `npm run build` (`tsc -b && vite build`) — succeeded (`4.56s`, `91` modules).

### WS-05-T02 & WS-05-F1 — Practical Coding Challenges & Regression Verification (`2026-12-08`)
- **Database & Migration (`0011_practical_challenges`)**: Alembic head confirmed `0011_practical_challenges`; disposable `0010 -> 0011 -> 0010 -> 0011` cycle preserved legacy MCQ records and verified fail-closed `RuntimeError` downgrade when practical rows exist; active `study_buddy.db` upgraded cleanly (`content_items=28`, `PRAGMA integrity_check=ok`, `PRAGMA foreign_key_check=[]`).
- **Backend Suite**: `python -m unittest discover -s tests` — `Ran 210 tests in 201.986s — OK (skipped=1)` (1 skipped Windows symlink privilege check); focused `test_ws04_assessments` + `test_ws05_practical_challenges` (`11/11` passing in `16.682s`), including SQL-level `('mcq', 'output_prediction')` filtering before `LIMIT` pagination, `404` isolation on direct assessment lookup of practical sessions, hidden test non-exposure, and fail-closed `sandbox_unavailable` (`draft_unexecuted` with zero mastery impact).
- **Live Chrome Regression**: Verified `/coding-lab` and Coding Lab Drawer practical challenge loading, dirty-buffer confirmation, Non-Executing Draft Mode (`draft_unexecuted`), `"Save to Library"`, Right Panel `Hints`, `/assessments` `GET /api/assessments/sessions?limit=15` (`200 OK` with mixed practical rows in DB), WS-04 canonical topic language resolution (`C++20` top bar + Python topic -> `201` Python MCQ), `"Start Output Prediction"`, `"Practice Coding Challenge"`, zero horizontal overflow (`1440x900`, `1024x768`, `390x844`), keyboard `Tab`/`Enter` focus, `localStorage` chrome-only / `sessionStorage` empty, and zero failed API requests.
- **Frontend Suite & Build**: `npm test` — `53/53` passing (`831.8324ms`); `npm run build` (`tsc -b && vite build`) — succeeded (`8.86s`, `92` modules).


### WS-06-T02 — Sandbox Infrastructure & Security Verification (`2026-12-08`)
- **Environment & Storage:** Verified `WSL 3.0.5.0` (kernel `6.18.58.1-1`), `Podman 5.8.10`, and `podman-machine-default` moved to `D:\Podman\wsldist\podman-machine-default` (`ext4.vhdx` `3.17 GB`, `D:` `224.00 GB` free, `C:` `49.18 GB` free) with `.wslconfig` (`memory=2GB`, `processors=2`, `swap=1GB`) and `podman machine set --rootful` for WSL2 cgroup v2 controller enforcement.
- **Runtime Smoke Tests (Digest-Pinned, Non-Root `65534:65534`, `--network=none`, `--read-only`, `--cap-drop=ALL`, `--security-opt=no-new-privileges:true`):**
  - Python `3.12.16` (`python:3.12-slim` `@sha256:5b5fe805...`): `python-smoke-ok 3.12.16` (`256m`, `pids=64`, exit `0`).
  - C++20 (`gcc:14` `@sha256:6c530332...`, `g++ 14.4.0`): `cpp20-smoke-ok size=3` (`256m`, `pids=64`, exit `0`).
  - Java 25 LTS (`eclipse-temurin:25-jdk` `@sha256:eb239215...`, `javac/java 25.0.5.1`): `java25-smoke-ok 25.0.5.1` (`384m`, `pids=128`, `-Xmx192m`, `-XX:+UseSerialGC`, exit `0`).
- **Security & DrvFs Verification:** Verified `NETWORK_CHECK: BLOCKED` (`Errno 101`), `uid=65534 gid=65534`, `CapEff=0000000000000000`, `NoNewPrivs=1`, cgroup v2 `memory.max=268435456` / `memory.swap.max=0` / `pids.max=64` / `cpu.max=100000 100000`, OOM kill exit `137` on 300 MB allocation, `podman rm -f` orphan cleanup (`[]`), `:ro` DrvFs bind-mount & `--read-only` rootfs blocking writes (`OSError: Read-only file system`), and empty `/mnt` (`[]`).
- **Ollama Coexistence:** Verified `qwen2.5-coder:7b` responded `OK` (`12.48s`, `1.91 / 15.70 GiB` host free) concurrently with a Java 25 container (`exit 0`). Podman VM stopped after verification; application remains fail-closed until `WS-06-T03`.


### WS-06-T03 — Hardened Sandbox Execution & Java 25 Integration (`2026-12-08`)
- **Database & Migration (`0012_java_language_support`):** Alembic head `0012_java_language_support`; `0011 <-> 0012` upgrade & fail-closed `RuntimeError` downgrade verified (`test_ws06_java_integration.py`); active `study_buddy.db` upgraded and seeded (`langs=['cpp', 'python', 'java']`, `topics=10`, `content_items=36`, `PRAGMA integrity_check=ok`, `PRAGMA foreign_key_check=[]`).
- **Backend Suite:** `python -m unittest discover -s tests` — `Ran 216 tests in 243.603s — OK (skipped=1)` (1 skipped Windows symlink privilege check); covers hardened `ContainerExecutionAdapter` (`7/7` in `test_execution_adapter.py`), Java migration/challenges/hidden-test privacy/mastery isolation/pairwise cross-language (`test_ws06_java_integration.py`).
- **Live Podman Execution (`ContainerExecutionAdapter`):**
  - Fail-closed when Podman VM stopped (`available=False`).
  - With VM running (`python@sha256:5b5fe805...`, `gcc@sha256:6c530332...`, `eclipse-temurin@sha256:eb239215...`): Python pass (`750ms`), runtime_error (`1`), timeout (`5375ms`, `rm -f -t 0` -> `0` orphans); C++20 single-compile multi-test batch (`469ms`/`577ms`) + compile_error (`1`); Java 25 single-compile multi-test batch (`577ms`/`594ms`) + compile_error (`1`) + runtime_error (`1`, `0` orphans); Ollama `qwen2.5-coder:7b` coexistence verified (`OK`).
- **Frontend Suite & Build:** `npm test` — `54/54` passing (`770.3ms`); `npm run build` (`tsc -b && vite build`) — succeeded (`9.51s`, `94` modules, `@codemirror/lang-java` offline-bundled).
- **Live Chrome Verification:** Verified top-bar `Active Language` (`Python 3.12`, `C++20`, `Java 25`), independent Java buffer preservation in `/coding-lab`, all 3 Java practical challenges with hidden-test non-exposure, pairwise Cross-Language (`Python 3.12 -> Java 25` & `C++20 -> Java 25`), Java MCQ in `/assessments`, Java filters in `/code-library` & `/analytics`, zero horizontal overflow (`1440x900`, `1024x768`, `390x844`), keyboard `Tab` focus, and zero 4xx/5xx API errors.

### WS-07 — Final Integration, Regression & Release Hardening (`2026-12-08`)
- **Active DB Backup & Disposable Restore:** Verified active `%LOCALAPPDATA%\StudyBuddy\data\study_buddy.db` (`0012_java_language_support`, `PRAGMA integrity_check=ok`, `PRAGMA foreign_key_check=[]`), created verified backup `study_buddy_backup_20261208T133914Z.zip` (`50128` bytes, SHA-256 verified), and restored into a disposable temp directory with identical counts and integrity/FK checks.
- **Backend Suite:** `python -m unittest discover -s tests -v` — `Ran 221 tests in 224.433s — OK (skipped=1)` (1 skipped Windows symlink privilege check). Includes new `test_ws07_final_hardening.py` (`5/5`): full `base -> 0012` + `0012 -> 0008 -> 0012` migration lifecycle, curriculum seeding idempotency, fail-closed `0012` downgrade guard, populated backup/restore + tamper/overwrite rejection, `asyncio.CancelledError`/`KeyboardInterrupt`/`RuntimeError` sandbox cancellation cleanup & semaphore release, Coding Lab `language_slug`/`execution_result` attribution, partial-image practical challenge handling, Temporary Chat zero-persistence/zero-log checks, open-topic & revision mastery non-inflation, and hidden-answer non-exposure.
- **Frontend Suite & Build:** `npm test` — `54/54` passing (`808.21ms`); `npm run build` (`tsc -b && vite build`) — succeeded (`8.38s`, `94` modules).
- **Live Podman & Ollama Verification:** Verified Python 3.12 (`953ms`), C++20 (`766ms`), and Java 25 (`984ms`) passing runs, compile/runtime errors, timeout (`timeout`, `0` remaining labeled containers), `--network=none` (`BLOCKED OSError`), `--read-only` (`READONLY OSError`), single-compile `execute_batch()`, and concurrent Ollama `qwen2.5-coder:7b` (`ready`, `12.76s`).
- **Live Chrome Verification (Populated Disposable DB `ws07_demo.db`):** Verified Today's Focus (`/`), `/topics/python-control-flow` `PrerequisiteReadinessBanner`, `/tutor` open-topic conversation & Right Panel `Temp Chat` (live Ollama reply, empty `sessionStorage`, chrome-only `localStorage`), `/assessments` pre-submission `null` answer hiding & grading, `/coding-lab` live Podman execution across Python (`734ms`), C++ (`782ms`), and Java (`907ms`), `/code-library`, `/cross-language` (with deterministic fallback on AI timeout), `/profile`, `/revision`, `/analytics`, `/settings` (collapsible `"Advanced Storage Directories (Optional)"` + reload-persisted preference), zero horizontal overflow (`1440x900`, `1024x768`, `390x844`), keyboard `Tab` focus visibility, zero app console errors, and `0` unexpected 4xx/5xx API requests across `102` calls.
- **Remaining Limitations:** (1) `test_symlink_in_managed_assets_is_rejected` skips on Windows without Developer Mode/elevated symlink privileges; (2) live code execution requires `podman-machine-default` to be running on the host (otherwise fails closed with `sandbox_unavailable`); (3) local CPU/iGPU Ollama (`qwen2.5-coder:7b`) can occasionally hit request timeouts under load, triggering deterministic fallbacks; (4) AI Code Analyzer remains deferred post-MVP.

### Local Speech-to-Text (`STT-LOCAL`) Verification (`2026-12-14`)
- **Focused Backend (`test_storage_paths` + `test_stt_api`):** `19/19` passing in `3.866s` — verifies `stt_models_dir` resolution & `STUDY_BUDDY_STT_MODELS_DIR` overrides, RMS energy silence vs. speech detection, lazy loading & offline missing-model error messaging, `GET /api/stt/status` (`unloaded` / `ready` / `unavailable` / `busy`), `WS /api/stt/stream` local `Origin` `1008` rejection, `STTAdmissionLock` busy rejection/release & isolation from Ollama `ai_admission`, `partial` + `final` emission on `1.1s` silence / `14s` ceiling / `{"type": "stop"}`, single in-flight Whisper coalescing (`max_active_calls == 1`), oversized frame rejection (`frame_too_large`), zero transcript logging, live `uvicorn` + `websockets` HTTP/WebSocket handshake, and live `base.en` Whisper smoke transcription on a synthetic PCM buffer.
- **Full Backend Suite (`python -m unittest discover -s tests -v`):** `254` tests ran (`252` passed, `1` skipped Windows symlink privilege check, `1` pre-existing `test_tutor_persistence.test_02_conversations_messages_summaries_lectures_and_ownership` Windows sub-millisecond timestamp tiebreaker flake which passed `6/6` when run alongside `test_health_api`).
- **Frontend Suite & Build:** `npm test` — `63/63` passing (`488.12ms`, including `buildSttWebSocketUrl`, `mergeDictatedTranscript`, `downsampleToPcm16`, and `formatMicrophoneError`); `npm run build` (`tsc -b && vite build`) succeeded cleanly (`6.86s`, `335` modules).
- **Remaining Limitation:** Live interactive microphone capture via Chrome `getUserMedia`/`AudioWorkletNode` was not executed in this headless verification session.

### LaTeX Rendering, Curriculum Mastery Engine (`0014`), Adaptive Assessments, Prerequisite Modal & Circular-Ring Roadmap (`2026-12-14`)
- **LaTeX, Composers & Cooperative Admission (`90dfde6`):** `frontend/src/shell.test.ts` (`64/64` passing, including `normalizeLatexDelimiters`), `npm run build` (`362` modules with bundled KaTeX assets), and `test_ai_admission.py` (`5/5` passing covering `wait_seconds` queuing & `background=True` yield); full backend `257` tests (`256` passed, `1` skipped).
- **Curriculum Catalog & Migration `0014` (`70fc080`):** `test_curriculum_catalog.py` (`4/4` passing: `38` topics, `161` subtopics, `52` prerequisite edges, `70`-point weight sums, DAG cycle rejection, `0014` fail-closed downgrade, startup sync); full backend `261` tests (`259` passed, `1` skipped, `1` random UUID `"-15"` flake in `test_ws05_practical_challenges.py` passing `6/6` in isolation).
- **30/70 Tiered Mastery Engine & Bridging (`4be18a8`):** `test_curriculum_mastery_engine.py` (`5/5` passing: `10/20/30` chat credit, trivial-turn filtering, `15%` self-declared preservation, `47.5% -> 100%` 3-tier E/M/H math, `<= 0.65` partial cap, `resolve_adaptive_difficulty()`, cross-language `>= 30%` bridging, roadmap & filter-options endpoints); full backend `266` tests (`265` passed, `1` skipped).
- **Adaptive Assessments, Grand Language Quiz & Partial Logic Credit (`194abfc`):** `test_adaptive_and_grand_assessments.py` (`3/3` passing: 15-question Grand Quiz per-item subtopic attribution, adaptive `beginner→intermediate→advanced` progression, Podman `compile_error`/Python `SyntaxError` bounded `<= 0.65` partial logic credit + `0%` Ollama fallback + `0%` on `draft_unexecuted`); `65/65` frontend tests + `tsc -b && vite build`.
- **Prerequisite Check Modal & Cascading Chat History (`46c141b`):** `test_prerequisite_popup.py` (`3/3` passing: unmet detection, resolved/same-topic/PDF exclusion, `>= 45%` cross-language exemption, `"already_know"` `15%` credit, `"skip"` `0%`, `"teach_brief"`/`"teach_detailed"` stream prompt injection); `272` backend tests (`271` passed, `1` skipped); `66/66` frontend tests + `tsc -b && vite build`.
- **Circular-Ring Analytics Roadmap & Final Docs Reconciliation:** Full backend suite (`python -m unittest discover -s tests -v` in `backend/`): `Ran 272 tests in 458.603s — OK (skipped=1)` (`271` passed, `1` skipped Windows symlink privilege check); frontend `npm test` (`67/67` passing in `frontend/src/shell.test.ts`, verifying `CircularProgressRing` clamping/colors, `fetchCurriculumRoadmap`/`fetchLanguageRoadmap`, `E`/`M`/`H` tier indicators, prerequisite met/unmet threshold, and `Study`/`Quiz`/`Code`/`Grand Quiz` handoffs) and `npm run build` (`tsc -b && vite build`, `365` modules, `11.11s`) passed.

### `0015` Multi-Tag Classifier, Frontend Polish & Live E2E Verification Gate (`2026-12-14`)
- **Residual-File Audit:** Static reference scan across `backend/app/`, `frontend/src/`, `tests/`, and `docs/` found `0` unreferenced backend files and `6` legacy frontend components (`ConversationHeaderExtras.tsx`, `CrossLanguagePage.tsx`, `HintPanel.tsx`, `RecommendationsPage.tsx`, `RevisionPage.tsx`, `TopicsPage.tsx`) with 0 runtime imports in `App.tsx` but active references in `docs/` (preserved intact per safety gate).
- **Frontend Suite & Build:** `npm test` (`68/68` passing in `frontend/src/shell.test.ts`, covering unified Chat History `concept_slug`/`general_category` filters, multi-tag pills, streamlined Assessments `8`/`12` & `240s` timeout, `formatRecurringPatternLabel()`, and `16,000`-char `+ Paste Code` formatting) and `npm run build` (`tsc -b && vite build`, `365` modules, `12.37s`) passed cleanly.
- **Backend Suite:** `python -m unittest discover -s tests -v` (in `backend/`): `Ran 278 tests in 643.044s — OK (skipped=1)` (`277` passed, `1` skipped Windows symlink privilege check).
- **Live End-to-End Verification (`%TEMP%\study_buddy_verify_final`, live FastAPI + Vite + Ollama `qwen2.5-coder:3b`):**
  1. **Prerequisite Popup + Language Sync:** `"teach data structures in cpp"` (with workspace `python`) resolved to `cpp` / `cpp-dsa-core`, `check-prerequisites` returned `should_prompt=True` (`2` unmet prerequisites), `"already_know"` credited `15.0%` prerequisite theory, and streaming study credited `10.0%` on `cpp-dsa-core`.
  2. **Multi-Tag & Unified Filtering:** Multi-turn C++ loop chat tagged `cpp-for-loops`, `cpp-while-loops`, and `cpp-do-while-loops` (`10.0%` each in `/api/analytics/roadmap/cpp`) and matched both `concept_slug=concept-loops-and-iteration` and `language_slug=cpp&subtopic_slug=cpp-for-loops`.
  3. **General Lab Category:** Out-of-curriculum SQL `INNER JOIN`/`GROUP BY` lab prompt classified as `Databases & SQL` with `overall_mastery_percent` (`1.1%`) unchanged.
  4. **Long Code Paste:** `8,998`-char (~140-line) C++ program accepted without truncation and streamed a `2,693`-char grounded explanation.
  5. **Resilient Quizzes + Analytics Sync:** Generated and completed a `cpp-for-loops` MCQ quiz (`2` valid items, zero `AI_INVALID_QUESTION` failures, raising `cpp` `assessment_avg` to `0.1% > 0%`) and an `8`-question `cpp` Grand Language Quiz (`6` valid items, zero `AI_INVALID_QUESTION` failures).
  6. **SPA Route Smoke Check:** `/`, `/assessments`, `/chat-history`, `/analytics`, and `/settings` all returned HTTP `200` with `<div id="root">`.
- **Active DB Integrity:** Pre- and post-verification read-only snapshot of `%LOCALAPPDATA%\StudyBuddy\data\study_buddy.db` confirmed byte-for-byte unchanged (`937,984` bytes, SHA-256 `800F6328C8A19DCDAD146B2C0AACA0D47DB567087C9ECB28AA4471F3A7152615`).

### File Handling Prerequisites & Persistent Tutor Stream Manager (`2026-12-15`)
- **Targeted Backend Suite (`tests.test_curriculum_catalog`, `tests.test_curriculum_seed`, `tests.test_prerequisite_popup`, `tests.test_curriculum_classification_and_resilience`, `tests.test_chat_streaming`):** `Ran 26 tests in 60.280s — OK` (`26/26` passing). Verifies `56` acyclic prerequisite edges (`cpp-templates-exceptions` → `cpp-functions`, `cpp-arrays-strings`, `cpp-oop-basics`; `java-exceptions-io` → `java-methods-and-classes`, `java-arrays-strings`, `java-oop-basics`), `"file handling in cpp"` / `"file handling in python"` / `"file handling in java"` prerequisite popup detection, and `teach_brief` prompt rewriting.
- **Frontend Suite & Build:** `npm test` (`79/79` passing in `frontend/src/shell.test.ts`, including 4 new `TutorStreamState` tests for tab-switch stream preservation, background `done` completion without duplicates, strict `conversationId` isolation, and manual stop) and `npm run build` (`tsc -b && vite build`, `372` modules, `6.88s`) passed cleanly.
- **Active DB Integrity:** `%LOCALAPPDATA%\StudyBuddy\data\study_buddy.db` verified byte-for-byte unchanged (`983,040` bytes, SHA-256 `87774257CE4CB9A2C642111E8F6E8D4BBB84E605C91F8937F65143CE72C1FB1A`).
