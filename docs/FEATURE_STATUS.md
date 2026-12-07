# Study Buddy — Feature Status

**Current Phase:** Phase 1 — Repository, Application Skeleton and Navigation Shell  
**Last Updated:** `2026-12-06` (`P01-T03`)

## Phase 0 & Phase 1 Task Status

| ID | Description | Status | Notes |
|---|---|---|---|
| `P00-T01`–`P00-T13` | Phase 0 reconnaissance, traceability, Alternative C scope, evaluations, ADRs, NFRs, exit gate | **Verified** | Phase 0 Exit Gate: `PASS` (`docs/P00-T12_PHASE0_EXIT_GATE_REVIEW.md`) |
| `P01-T01` | Initialize Study Buddy application foundation (`b7f438f`) | **Implemented** | Reported passing; independent diff review pending |
| `P01-T02` | Build application navigation shell (`d2999f2`) | **Implemented** | Reported passing; independent diff review pending |
| `P01-T03` | Development standards, documentation, and quality checks (`9c15444`) | **Implemented** | `AGENTS.md` and core `docs/` created |
| `P01-T04` | Shared UI states and shell verification (`79cb5a8`) | **Implemented** | Reusable `StatusState` (`loading`, `empty`, `error`, `not-found`, `offline`) + unit tests |
| `P01-T05` | Final Phase 1 integration verification & exit gate (`04106c9`) | **Verified** | Build, unit tests (`3/3`), and backend `/api/health` passed |
| `P01-T06` | Close Phase 1 after manual verification (`b547e82`) | **PASS** | Owner-verified manual browser checks (`2026-12-06`) + all automated checks passed; Phase 1 closed |
| `P02-T01` | Inspect and design database foundation (`e020889`) | **Verified** | `docs/DATABASE_DESIGN.md` created |
| `P02-T02` | Implement SQLite infrastructure, MVP models & initial migration (`2388c4e`) | **Verified** | WAL/FK/busy_timeout pragmas, `Student` & `StudentSettings`, `0001_initial`, `3/3` temp-DB tests passing |
| `P02-T03` | Implement student identity and settings API (`2440e90`) | **Verified** | `GET/POST/PATCH /api/student` & `GET/PATCH /api/settings`, `6/6` backend tests passing |
| `P02-T04` | Integrate frontend with student identity and persistent settings (`4360842`) | **Verified** | `api/client.ts`, `SettingsPage.tsx`, `6/6` frontend tests & `6/6` backend tests passing |
| `P02-T05` | Centralize configurable local storage paths (`46aab9b`, `ee5df8a`) | **Verified** | `storage_paths.py` + `config.py` + `alembic/env.py`; `14/14` backend tests passing |
| `P02-T06` | Standardize transaction boundaries & DB error handling (`c0eb75a`) | **Verified** | `transaction_scope(db)` + `SQLAlchemyError` handler; `17/17` backend tests passing |
| `P02-T07` | Implement local data backup and export (`b518d4d`, `d81daa0`) | **Verified** | `backup_service.py` (`VACUUM INTO`, `manifest.json` SHA-256, `POST /api/backup`); `22` passed / `1` skipped |
| `P02-T08` | Implement safe local backup restore | **Verified** | `restore_service.py` (full manifest/checksum/traversal/FK/integrity validation + sibling staging); `28` passed / `1` skipped |
| `P02-T09` | Verify fresh initialization, migration upgrade & recovery (`64ecb22`) | **Verified** | `test_db_lifecycle.py` + `test_restore.py`; `33` passed / `1` skipped |
| `P02-T10` | Phase 2 final exit-gate verification (`fc47383`) | **PASS** | `test_phase2_exit_gate.py` (process-restart persistence + HTTP error); `35` passed / `1` skipped |
| `P03-T01` | Define the curriculum hierarchy (`7920042`) | **Verified** | `docs/CURRICULUM_DESIGN.md` created (Subject, Language, Topic, Subtopic hierarchy) |
| `P03-T02` | Define language-neutral concepts (`13ee572`) | **Verified** | `docs/CURRICULUM_DESIGN.md` updated with Concept model, cross-language mapping, and evidence separation |
| `P03-T03` | Link language-specific topics to shared concepts (`4982bdf`) | **Verified** | `docs/CURRICULUM_DESIGN.md` Section 7 (`Topic`-level `N:M` `Concept ↔ Topic` mapping model) |
| `P03-T04` | Define learning objectives and prerequisites (`e1bcce3`) | **Verified** | `docs/CURRICULUM_DESIGN.md` Section 8 (`LearningObjective` + `Topic` prerequisite graph & cycle validation) |
| `P03-T05` | Define learning levels and curriculum sequencing (`5a8e843`) | **Verified** | `docs/CURRICULUM_DESIGN.md` Section 9 (`beginner`/`intermediate`/`advanced` levels, `sort_order`, free exploration) |
| `P03-T06` | Define educational content types (`a896d55`) | **Verified** | `docs/CURRICULUM_DESIGN.md` Section 10 (9 core content types, relationships, ordering, reuse, MVP alignment) |
| `P03-T07` | Define content identity, versioning, status & provenance (`abe9a12`) | **Verified** | `docs/CURRICULUM_DESIGN.md` Section 11 (`ContentItem` vs `ContentVersion`, lifecycle states, provenance) |
| `P03-T08` | Define canonical, curated & personalized/generated content (`d4c574a`) | **Verified** | `docs/CURRICULUM_DESIGN.md` Section 12 (`content_role` vs `source_type`, canonical/personalized rules, fallback) |
| `P03-T09` | Define content generation & validation lifecycle (`fe95872`) | **Verified** | `docs/CURRICULUM_DESIGN.md` Section 13 (stages, structural vs educational validation, approval, auditability) |
| `P03-T10` | Seed representative C++ and Python curriculum (`dc3544f`) | **Verified** | `curriculum.py` + `0002_curriculum` migration + `curriculum_seed.py`; `38` passed / `1` skipped |
| `P03-T11` | Implement curriculum browsing and topic selection (`059c9a7`, `59d96f8`) | **Verified** | Read-only `/api/curriculum/*` endpoints + `/topics` & `/topics/:slug` UI; `42` backend passed (`1` skipped), `6/6` frontend + `vite build` |
| `P03-T12` | Implement topic completion and learning-path navigation (`894c8d1`) | **Verified** | `TopicCompletion` + `0003_topic_completion` + `/api/curriculum/progress` & `complete` + `TopicsPage` nav; `43` backend passed (`1` skipped), `7/7` frontend + `vite build` |
| `P03-T13` | Implement repeatable curriculum seed and import (`7ee3bda`) | **Verified** | `curriculum_import.py` + CLI (`--dry-run`, cycle/ref validation, immutable `ContentVersion`); `47` backend passed (`1` skipped) |
| `P04-T01` | Define common learning event and attempt contract (`ff9383a`) | **Verified** | `docs/LEARNING_EVENT_CONTRACT.md` created (envelope, 10-type taxonomy, idempotency, privacy) |
| `P04-T02` | Define typed event details for each learning activity (`19e0f38`) | **Verified** | `docs/LEARNING_EVENT_CONTRACT.md` Sections 6–7 (10 typed payloads, validation & evaluation semantics) |
| `P04-T03` | Define event identity, idempotency, schema versioning & timestamp rules (`1e4a747`) | **Verified** | `docs/LEARNING_EVENT_CONTRACT.md` Section 8 (backend UUID, SHA-256 idempotency, read-time versioning, UTC ordering) |
| `P04-T04` | Define evidence-to-curriculum references (`b7f8eed`) | **Verified** | `docs/LEARNING_EVENT_CONTRACT.md` Section 9 (reference rules, valid/invalid combinations, attribution boundaries) |
| `P04-T05` | Define skill dimensions and evidence attribution (`1b984b6`) | **Verified** | `docs/LEARNING_EVENT_CONTRACT.md` Section 10 (8 skill dimensions, 10-event attribution, language boundaries) |
| `P04-T06` | Separate immutable source attempts from derived evidence (`2bc4e37`) | **Verified** | `docs/LEARNING_EVENT_CONTRACT.md` Section 11 (immutable events, `DerivedEvidence`, `LearningProfile`, reprocessing) |
| `P04-T07` | Design central learning event recording and query service (`0c9620f`) | **Verified** | `docs/LEARNING_EVENT_CONTRACT.md` Section 12 (service/repo/API boundaries, workflow, queries, errors) |
| `P04-T08` | Define transaction boundaries and retry behavior (`5e1c1e5`) | **Verified** | `docs/LEARNING_EVENT_CONTRACT.md` Section 13 (`transaction_scope`, `IntegrityError` verification, retry & recovery) |
| `P04-T09` | Define privacy and data-minimization rules for learning events (`64d3e58`) | **Verified** | `docs/LEARNING_EVENT_CONTRACT.md` Section 14 (data classification, temp-chat privacy, logs/exports, retention) |
| `P04-T10` | Implement and verify representative learning event recording & retrieval (`8b4aee2`, `4f3b361`) | **PASS** | `LearningEvent` + `0004_learning_events` + `/api/learning-events`; `48` backend passed (`1` skipped), `7/7` frontend + `vite build` |
| `P05-T01` | Implement backend-owned local LLM provider adapter (`40cd107`) | **Verified** | `LLMProvider` + `OllamaProvider` (`llm_provider.py`, `config.py`), no cloud fallback; `5/5` mocked tests passing |
| `P05-T02` | Implement LLM runtime configuration and availability status (`2409b1a`, `7ca4b5c`) | **Verified** | `check_status()` + `GET /api/ai/status`; `56` backend passed (`1` skipped), `7/7` frontend + `vite build` |
| `P05-T03` | Implement minimal local AI test request/response path (`06b1b59`, `76caa78`) | **Verified** | `POST /api/ai/test` (explicit-only, sanitized errors, no warm-up/persistence); `60` backend tests (`1` skipped) |
| `P05-T04` | Centralize prompt templates and assign versions (`9c5c4e7`) | **Verified** | `PromptTemplateRegistry` (`prompt_templates.py`), `ai_diagnostic` v1; `63` backend tests (`1` skipped) |
| `P05-T05` | Implement context assembly through explicit services (`c8212b8`) | **Verified** | `AIRequestContext` + `assemble_ai_context()` (`ai_context.py`); `65` backend tests (`1` skipped) |
| `P05-T06` | Define structured request/response schemas for AI task families (`6934067`) | **Verified** | `AITaskRequest`, `AITaskResponse`, `AIProvenance` (`schemas/ai.py`); `67` backend tests (`1` skipped) |
| `P05-T07` | Implement structured AI response parsing and validation (`0e86f99`) | **Verified** | `parse_ai_task_response()` (`ai_response_parser.py`); `70` backend tests (`1` skipped) |
| `P05-T08` | Implement bounded timeouts, cancellation & retry behavior (`37dca62`) | **Verified** | Timeout bounds (`1.0–120.0s`), `LLMCancelledError`, `MAX_GENERATION_RETRIES=0`; `71` backend tests (`1` skipped) |
| `P05-T09` | Implement controlled AI request concurrency & progress states (`20fcfea`) | **Verified** | `AIAdmissionController` (`max_active=1`, `busy` rejection); `73` backend tests (`1` skipped) |
| `P05-T10` | Add model and prompt provenance to AI outputs (`855729e`) | **Verified** | `build_trusted_provenance()` & `attach_trusted_provenance()`; `75` backend tests (`1` skipped) |
| `P05-T11` | Implement privacy-aware AI diagnostics (`eb9c29d`) | **PASS** | `log_ai_event()` (`ai_diagnostics.py`); Phase 5 Exit Gate: **PASS** (`78` backend tests, `1` skipped) |
| `P06-T02` | Register versioned learning prompts & extend context assembly (`838643d`) | **Verified** | `tutor_explain`, `lecture_generate`, `chat_reply`, `chat_summarize` v1; `78` backend tests (`1` skipped) |
| `P06-T03` | Implement permanent tutor chat & generated lecture persistence (`874b73c`) | **Verified** | `0005_ai_tutor_chats` (`TopicConversation`, `TopicMessage`, `TopicConversationSummary`, `GeneratedLecture`); `81` backend tests |
| `P06-T04` | Implement AI tutor, lecture & permanent topic chat APIs | **Verified** | `/api/tutor/*` (`explain`, `lectures`, `conversations`, `messages`, `summary`) + `tutor_orchestrator.py`; `3/3` focused tests |
| `P06-T05` | Implement AI tutor and chat history frontend | **Verified** | `TutorPage.tsx`, `ChatHistoryPage.tsx`, `tutorState.ts`, `client.ts`; `12/12` frontend tests + `vite build` |
| `P06-T06` | Phase 6 integration verification and exit gate | **PASS** | Full backend (`84` tests, `1` skipped), frontend (`12/12`), `vite build` passed; Phase 6 closed |
| `P07-T01` | Inspect and design temporary AI chat | **Verified** | `docs/TEMPORARY_CHAT_DESIGN.md` created (stateless `/api/temp-chat/*`, non-persistence, explicit insight approval) |
| `P07-T02` | Implement temporary chat backend APIs | **Verified** | `/api/temp-chat/{reply,extract-insights,approve-insights}`, `temp_chat_reply`/`temp_chat_extract_insights` v1; `3/3` focused tests |
| `P07-T03` | Implement temporary chat frontend | **Verified** | `TempChatPage.tsx` (`/temp-chat`), in-memory transcript, bounded history, explicit insight approval; `15/15` frontend tests + `vite build` |
| `P07-T04` | Verify temporary chat integration, privacy & Phase 7 exit gate | **PASS** | Full backend (`87` tests, `1` skipped), frontend (`15/15`), `vite build` passed; Phase 7 closed |
| `P08-T01` | Inspect and design persistent learning profile | **Verified** | `docs/LEARNING_PROFILE_DESIGN.md` created (8 dimensions, evidence weighting, explainability, `/api/profile/*`, `0006_learning_profile`) |
| `P08-T02` | Finalize learning profile evidence and derivation design | **Verified** | Finalized post-commit derivation timing, milestone snapshots, initial heuristic weights, mastery vs. confidence, and `/api/profile/*` contracts |
| `P08-T03` | Implement learning profile database models and migration | **Verified** | `0006_learning_profile` + 6 models (`DerivedEvidence`, `LearningProfile`, `ConceptMasteryRecord`, `SkillDimensionProfile`, `RecurringMistakeRecord`, `ProfileSnapshot`); `89` backend tests (`1` skipped) |
| `P08-T04` | Implement deterministic learning evidence derivation | **Verified** | `learning_profile_derivation.py` + post-commit hook in `learning_event_service.py`; `93` backend tests (`1` skipped) |
| `P08-T05` | Implement learning profile aggregation, recalculation and snapshots | **Verified** | Milestone-triggered `ProfileSnapshot`s, duplicate prevention, historical preservation, `recompute_profile()`; `96` backend tests (`1` skipped) |
| `P08-T06` | Implement persistent learning profile APIs | **Verified** | `/api/profile/*` (6 endpoints), Pydantic schemas, active-student ownership, traceability; `98` backend tests (`1` skipped) |
| `P08-T07` | Implement learning profile dashboard frontend | **Verified** | `ProfilePage.tsx` (`/profile`), typed `/api/profile/*` client, filters/pagination, evidence detail, recompute; `16/16` frontend tests + `vite build` |
| `P08-T08` | Final learning profile integration verification & Phase 8 exit gate | **PASS** | Full backend (`98` tests, `1` skipped), frontend (`16/16`), `vite build` passed; Phase 8 closed |
| `P09-T01` | Inspect existing learning profile and design personalization engine | **Verified** | `docs/PERSONALIZATION_ENGINE_DESIGN.md` created (deterministic rules, cold-start, language separation, `/api/recommendations/*`, `recommendations` table) |
| `P09-T02` | Finalize personalization engine design decisions | **Verified** | Finalized lazy refresh timing, 24h deferral window, no settings schema change, lifecycle transitions, and `/api/recommendations/*` contracts |
| `P09-T03` | Implement recommendation database models and migration | **Verified** | `Recommendation` model + `0007_recommendations` migration + `test_recommendation_models.py`; `101` backend tests (`1` skipped) |
| `P09-T04` | Implement deterministic recommendation generation engine | **Verified** | `recommendation_service.py` (priority tiers, prerequisite gating, cold-start, C++/Python separation, cooldown/deferral) + `test_recommendation_service.py`; `106` backend tests (`1` skipped) |
| `P09-T05` | Implement recommendation API | **Verified** | `/api/recommendations` (`GET`, `/refresh`, `/{id}/action`), `schemas/recommendation.py`, active-student ownership, `test_recommendation_api.py`; `109` backend tests (`1` skipped) |
| `P09-T06` | Implement optional AI recommendation explanations | **Verified** | `POST /api/recommendations/{id}/explain`, `recommendation_explain` v1 prompt, `ai_admission` + deterministic fallback, `test_recommendation_explain.py`; `112` backend tests (`1` skipped) |
| `P09-T07` | Implement personalization engine frontend | **Verified** | `RecommendationsPage.tsx` (`/recommendations`), typed `/api/recommendations/*` client, actions & AI/fallback labeling; `17/17` frontend tests + `vite build` |
| `P09-T08` | Final personalization engine integration verification & Phase 9 exit gate | **PASS** | Full backend (`112` tests, `1` skipped), frontend (`17/17`), `vite build` passed; Phase 9 closed |
| `P10-T01` | Inspect existing architecture and design progressive hint system | **Verified** | `docs/HINT_SYSTEM_DESIGN.md` created (4-level progressive disclosure, `tutor.hint.requested`, `/api/hints/request`, offline fallback) |
| `P10-T02` | Finalize hint system design decisions | **Verified** | Finalized sequential progression (`1→2→3→4`), fallback event recording, inline-only history UI, and `POST /api/hints/request` contract |
| `P10-T03` | Implement hint API schemas and backend service | **Verified** | `POST /api/hints/request`, `hint_service.py` (authoritative `LearningEvent` progression, Level 4 gate, `ai_admission` + fallback), `test_hint_api.py`; `115` backend tests (`1` skipped) |
| `P10-T04` | Implement progressive hint system frontend | **Verified** | `HintPanel.tsx` integrated into `TutorPage.tsx`, `requestHint` client, Level 4 confirmation & inline session history; `18/18` frontend tests + `vite build` |
| `P10-T05` | Verify hint system frontend-backend integration & security | **Verified** | Full backend (`115` tests, `1` skipped), frontend (`18/18`), `vite build` passed; progression, Level 4 gate, and privacy verified |
| `P10-T06` | Final hint system verification & Phase 10 exit gate | **PASS** | Full backend (`115` tests, `1` skipped), frontend (`18/18`), `vite build` passed; Phase 10 closed |
| `P11-T01` | Coding Lab architecture and design | **Verified** | `docs/CODING_LAB_DESIGN.md` created (CodeMirror 6, `ExecutionAdapter`, WSL2/Podman not yet installed, `/api/coding-lab/*`, `coding.execution.attempted`) |
| `P11-T02` | Implement secure execution sandbox and ExecutionAdapter | **Verified** | `execution_adapter.py` (`ContainerExecutionAdapter`, fail-closed `sandbox_unavailable` when WSL2/Podman absent, `test_execution_adapter.py`); `119` backend tests (`1` skipped) |
| `P11-T03` | Implement Coding Lab backend API and Learning Events | **Verified** | `GET /api/coding-lab/status`, `POST /api/coding-lab/execute`, `coding_lab_service.py`, `coding.execution.attempted` events, bounded `Popen` output reader; `122` backend tests (`1` skipped) |
| `P11-T04` | Implement Coding Lab frontend | **Verified** | CodeMirror 6 (`CodeMirrorEditor.tsx`), `CodingLabPage.tsx` (`/coding-lab`), `HintPanel` integration, `/api/coding-lab/*` client; `19/19` frontend tests + `vite build` |
| `P11-T05` | Final Coding Lab verification & Phase 11 exit gate | **PASS** | Full backend (`122` tests, `1` skipped), frontend (`19/19`), `vite build` passed; Phase 11 closed (live sandbox execution pending host WSL2/Podman) |
| `P12-T01` | Personal Code Library architecture and design | **Verified** | `docs/PERSONAL_CODE_LIBRARY_DESIGN.md` created (SQLite-first `code_library_entries`, `0008_code_library`, `/api/code-library/*`, Coding Lab save/load) |
| `P12-T02` | Implement Personal Code Library model and migration | **Verified** | `CodeLibraryEntry` model + `0008_code_library` migration (`32KB` code limit, `python`/`cpp` check) + `test_code_library_models.py`; `125` backend tests (`1` skipped) |
| `P12-T03` | Implement Personal Code Library backend API | **Verified** | `/api/code-library` (`GET`/`POST`, `GET`/`PATCH`/`DELETE /{id}`), search/filters, UTF-8 `32KB` validation, `extra="forbid"`, `test_code_library_api.py`; `128` backend tests (`1` skipped) |
| `P12-T04` | Implement Personal Code Library frontend | **Verified** | `CodeLibraryPage.tsx` (`/code-library`), Coding Lab save/load in-memory handoff with unsaved-code confirmation, `/api/code-library/*` client; `20/20` frontend tests + `vite build` |
| `P12-T05` | Final Personal Code Library verification & Phase 12 exit gate | **PASS** | Full backend (`128` tests, `1` skipped), frontend (`20/20`), `vite build` passed; **Phase 12 — CLOSED** |
| `P13-T01` | Inspect and design Cross-Language Learning | **Verified** | `docs/CROSS_LANGUAGE_LEARNING_DESIGN.md` created (Python 3.12 vs C++20, mapping fallback, separated mastery, `cross_language_explanation` AI + deterministic fallback, `/api/cross-language/*`, `/cross-language` UI) |
| `P13-T02` | Implement Cross-Language comparison service | **Verified** | `cross_language_compare` v1 prompt, `schemas/cross_language.py`, `services/cross_language_service.py`, `test_cross_language_service.py` (`6/6`); `134` backend tests (`1` skipped) |
| `P13-T03` | Implement Cross-Language API endpoints | **Verified** | `/api/cross-language/{concepts,compare}` (`api/cross_language.py`), `_require_student`, filters/pagination, `test_cross_language_api.py` (`5/5`); `139` backend tests (`1` skipped) |
| `P13-T04` | Implement Cross-Language Learning frontend | **Verified** | `CrossLanguagePage.tsx` (`/cross-language`), `crossLanguageHelpers.ts`, typed `/api/cross-language/*` client, in-memory `CodingLabHandoff`; `21/21` frontend tests + `vite build` |
| `P13-T05` | Final Cross-Language Learning verification & Phase 13 exit gate | **PASS** | Full backend (`139` tests, `1` skipped), frontend (`21/21`), `vite build` passed; **P13-T05 — PASS; Phase 13 — CLOSED** |
| `P14-T01` | Inspect and design Quick Revision architecture | **Verified** | `docs/QUICK_REVISION_DESIGN.md` created (canonical-first sheets, separated conceptual/Python/C++ mastery, neutral `revision.activity.completed` safeguard, `summary_revision` AI + deterministic fallback, `/api/revision/*`, `/revision` UI) |
| `P14-T02` | Implement Quick Revision backend service | **Verified** | `schemas/revision.py`, `quick_revision_summary` v1 prompt, `services/revision_service.py`, neutral derivation safeguard in `learning_profile_derivation.py`, `test_revision_service.py` (`4/4`); `143` backend tests (`1` skipped) |
| `P14-T03` | Implement Quick Revision API | **Verified** | `/api/revision/{catalog,sheet,activity,ai-summary}` (`api/revision.py`), `_require_student`, read-only GETs, neutral activity POST & conflict handling, `test_revision_api.py` (`6/6`); `149` backend tests (`1` skipped) |
| `P14-T04` | Implement Quick Revision frontend | **Verified** | `RevisionPage.tsx` (`/revision`), `revisionHelpers.ts`, typed `/api/revision/*` client, in-memory `CodingLabHandoff`, explicit-only activity recording & non-canonical AI/fallback labels; `22/22` frontend tests + `vite build` |
| `P14-T05` | Quick Revision final verification & Phase 14 exit gate | **PASS** | Full backend (`149` tests, `1` skipped), frontend (`22/22`), `vite build` (`3.67s`) passed; **P14-T05 — PASS; Phase 14 — CLOSED** |
| `P15-T01` | Design personalized revision architecture | **Verified** | `docs/PERSONALIZED_REVISION_DESIGN.md` created (deterministic 5-tier queue, conceptual/Python/C++ separation, 24h cooldown + progressive refresh, no new DB migrations, `/api/revision/personalized/*`, `/revision` UI integration) |
| `P15-T02` | Implement personalized revision backend service | **Verified** | `schemas/personalized_revision.py`, `services/personalized_revision_service.py`, `personalized_revision_explain` v1 prompt, `test_personalized_revision_service.py` (`8/8`); `157` backend tests (`1` skipped) |
| `P15-T03` | Implement personalized revision API | **Verified** | `GET /api/revision/personalized/queue` & `POST /api/revision/personalized/explain` in `api/revision.py`, `_require_student`, read-only GET, sanitized errors, `test_personalized_revision_api.py` (`4/4`); `161` backend tests (`1` skipped) |

## Learning Modules (17 Consolidated Modules)
All 17 consolidated learning modules (`Dashboard` through `Settings and Preferences`) are **Not Started** (only placeholder shell routes exist in `frontend/src/routes.ts`).
