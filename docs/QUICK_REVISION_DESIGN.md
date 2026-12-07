# Study Buddy — Quick Revision Architecture & Design

**Document ID:** `docs/QUICK_REVISION_DESIGN.md`  
**Phase / Task:** `P14-T01` — Inspect and Design Quick Revision Architecture  
**Status:** Design Complete (Implementation starts in `P14-T02`)  
**Date:** `2026-12-07`  
**Starting Commit:** `f624b05` (`P13-T05: Verify cross-language learning and close phase 13`)

---

## 1. Objective & Scope

Quick Revision provides a lightweight, offline-first revision workspace where students can rapidly review concise canonical curriculum material—key definitions, syntax reminders, Python 3.12 and C++20 examples, and common mistakes—prioritized by their separated conceptual/language mastery and recurring mistakes, **without** fabricating mastery or assessment outcomes.

- **No New Database Migrations Required for MVP:** Quick Revision reuses existing curriculum tables (`subjects`, `topics`, `subtopics`, `concepts`, `topic_concepts`, `topic_prerequisites`, `content_items`, `content_versions`), learning profile tables (`concept_mastery_records`, `recurring_mistake_records`), and the append-only `learning_events` table.
- **Local-First & Offline-Safe:** Canonical curriculum content is the primary source of truth. Optional AI revision synthesis reuses the local `OllamaProvider` + `ai_admission` pipeline with deterministic fallback and **zero** cloud AI fallback.

---

## 2. Inspected Infrastructure & Reuse Map

| Area | Inspected Files | Reusable Capabilities |
|---|---|---|
| Curriculum & Canonical Content | `backend/app/models/curriculum.py`, `backend/app/services/curriculum_seed.py` | `Subject`, `ProgrammingLanguage` (`python`, `cpp`), `Topic`, `Subtopic`, `Concept`, `TopicConcept`, `TopicPrerequisite`, `ContentItem`, immutable published `ContentVersion` (`content_role="canonical"`), `TopicCompletion`. |
| Learning Events | `backend/app/models/learning_event.py`, `backend/app/schemas/learning_event.py` | `LearningEvent` table, `CANONICAL_EVENT_TYPES` already includes `"revision.activity.completed"`, idempotency key + `payload_hash` deduplication. |
| Learning Profile & Derivation | `backend/app/models/learning_profile.py`, `backend/app/services/learning_profile_derivation.py` | `ConceptMasteryRecord` and `RecurringMistakeRecord` with strict `language_slug` separation (`None` = conceptual, `"python"`, `"cpp"`). **Note:** Derivation currently maps `outcome_status="completed"` to `demonstrated_strength`; must be safeguarded (see §6). |
| Recommendations | `backend/app/services/recommendation_service.py` | `STALE_CONCEPT_DAYS = 14`, weak/stale mastery & unresolved mistake queries. |
| Local AI Infrastructure | `backend/app/schemas/ai.py`, `backend/app/services/prompt_templates.py` | `AITaskFamily` already includes `"summary_revision"`; `PromptTemplateRegistry`, `ai_admission`, `OllamaProvider`, `build_trusted_provenance`, `log_ai_event`. |
| Frontend Shell & Handoff | `frontend/src/routes.ts`, `frontend/src/App.tsx` | `/revision` route (`"Quick Revision"`) already registered in `APP_ROUTES`; in-memory `pendingLabHandoff` (`CodingLabHandoff`) available for "Try in Coding Lab". |

### Identified Curriculum-Content Gaps
Inspection of `backend/app/services/curriculum_seed.py` reveals sparse canonical revision coverage across seeded topics:
1. Only **1** `revision_asset` (`revision-cpp-variables`), **1** `common_mistake` (`mistake-cpp-uninit-var`), **1** `code_demonstration` (`demo-cpp-int-division`), and **2** `syntax_reference` items (`syntax-cpp-variables`, `syntax-python-variables`) are seeded.
2. Topics such as `python-variables-and-types`, `cpp-control-flow`, `python-control-flow`, `cpp-pointers-and-memory`, `python-list-comprehensions`, and `problem-decomposition` lack dedicated `revision_asset`, `common_mistake`, or `syntax_reference` items.
3. **Mitigation:** Quick Revision **must not** invent canonical content to fill gaps. Instead, it deterministically aggregates all published canonical `ContentVersion` items (`revision_asset`, `lecture_section`, `syntax_reference`, `code_demonstration`, `common_mistake`) for the selected target and explicitly renders a clear "No published canonical item yet for this section" state when a section is empty. Expanding seeded canonical revision assets can be done cleanly via repeatable `curriculum_seed.py` / `curriculum_import.py` updates without changing the Quick Revision contract.

---

## 3. User Workflows & Interface (`/revision`)

1. **Browse & Select Target:**
   - Filter by **Subject**, **Language** (`All`, `Conceptual`, `Python 3.12`, `C++20`), **Target Type** (`Topic` or `Concept`), and search query (`q`).
   - Quick-filter pills: **Suggested for Revision** (low mastery, unresolved recurring mistakes, or stale >14 days), **Recently Revised**, and **All**.
2. **Inspect Concise Revision Sheet:**
   - Header: Target title, subject, difficulty/level, language badge(s), "Last revised" timestamp, and separated mastery badges (**Conceptual** | **Python** | **C++**).
   - Structured canonical sections:
     - **Quick Recap & Key Definitions** (`revision_asset`, `lecture_section` excerpts, concept/topic description).
     - **Syntax Reminders** (`syntax_reference` items, grouped by Python / C++ when viewing a concept).
     - **Code Examples** (`code_demonstration` items with optional one-click **"Try in Coding Lab"** in-memory handoff).
     - **Common Mistakes & Your Recurring Pitfalls** (canonical `common_mistake` items + student's own unresolved `RecurringMistakeRecord` entries for that concept/language).
     - **Prerequisites & Related Concepts** (clickable chips to jump directly to prerequisite topics, dependent topics, or linked concepts/sibling-language topics).
3. **Optional Local AI Study Recap:**
   - Explicit **"Generate Local AI Recap"** button (never auto-invoked on page load).
   - Displays a concise, personalized recap grounded in the target's canonical items and the student's recurring mistakes, clearly labeled as **AI-Generated (Non-Canonical)** with model/template provenance, or **Deterministic Fallback** when Ollama is offline/busy/disabled.
4. **Log Revision Activity:**
   - Explicit **"Mark Revised"** action records a neutral `revision.activity.completed` event (see §6) and updates the "Last revised" indicator without altering mastery scores.

---

## 4. Content Selection & Organization

- **Topic Mode (`target_type="topic"`):**
  - Loads the `Topic`, its `Subject`, `ProgrammingLanguage` (if language-specific), `Subtopic` titles, `LearningObjective` titles, linked `Concept`s (via `TopicConcept`), and prerequisite/dependent `Topic`s (via `TopicPrerequisite`).
  - Collects published canonical `ContentItem`s (`content_role="canonical"`, `is_active=True`, `current_published_version_id IS NOT NULL`) attached to `topic_id` or its linked `concept_id` (language-neutral items only for concept-level fallback).
- **Concept Mode (`target_type="concept"`):**
  - Loads the `Concept` and all linked `Topic`s (`TopicConcept`) across `python`, `cpp`, and language-neutral topics.
  - Collects published canonical `ContentItem`s attached directly to `concept_id` plus language-specific `syntax_reference`, `code_demonstration`, `common_mistake`, and `revision_asset` items from linked Python and C++ topics, clearly grouped by `language_slug` (`None`, `"python"`, `"cpp"`).
- **Strict Canonical Boundary:** Only `ContentVersion` rows with `status="published"` and `ContentItem.content_role="canonical"` are included in canonical sections.

---

## 5. Personalization & Data Integrity

Quick Revision reads—but **never mutates**—existing mastery and mistake records:

1. **Strict Evidence Separation:**
   - Conceptual mastery (`ConceptMasteryRecord` where `language_slug IS NULL`), Python mastery (`language_slug == "python"`), and C++ mastery (`language_slug == "cpp"`) are always returned and displayed as **three distinct slots**.
   - Unassessed slots explicitly show `insufficient_evidence` (`0` events) rather than `0%` or borrowing scores from another language.
2. **Recurring Mistakes:**
   - Unresolved `RecurringMistakeRecord` rows (`resolved_at IS NULL`) matching the target's `concept_id`(s) are partitioned into `conceptual`, `python`, and `cpp` buckets and shown alongside canonical `common_mistake` items.
3. **Deterministic Revision Priority Queue ("Suggested for Revision"):**
   - Ranked deterministically using existing profile data:
     1. Has unresolved `RecurringMistakeRecord` (highest priority).
     2. Has `ConceptMasteryRecord` in `novice` or `developing` state.
     3. Has `ConceptMasteryRecord` with `updated_at` older than `14` days (`STALE_CONCEPT_DAYS`) and no `revision.activity.completed` event since.
     4. Cold-start / no profile evidence: falls back to curriculum `sort_order` (`beginner` topics first) with reason `"Start with foundational curriculum material"`.
4. **Learning History Context:**
   - Queries `learning_events` for the active student to display `last_revised_at` (latest `revision.activity.completed`) and `last_assessed_at` (latest `assessment.*` or `coding.*` event) for the target—never fabricating assessment results.

---

## 6. Revision Activity Tracking & Event Semantics

- **Opening a revision sheet (`GET /api/revision/sheet`) is read-only** and records **no** `LearningEvent`.
- **Explicitly marking a revision session (`POST /api/revision/activity`)** records a `LearningEvent` using the existing canonical event type `"revision.activity.completed"`:
  - `source_module = "quick_revision"`
  - `evidence_origin = "direct_attempt"`
  - `outcome_status = "recorded"` *(explicitly neutral — never `"completed"`, `"passed"`, or `"correct"`)*
  - `subject_id`, `topic_id`, `concept_id`, `language_slug` populated from the validated target.
  - `details`: `{ "target_type": "topic" | "concept", "target_slug": "...", "sections_viewed": [...], "used_ai_summary": bool, "duration_seconds": int | null }`
  - `idempotency_key`: deterministic client- or server-generated key (e.g., `rev:{target_type}:{target_slug}:{session_nonce}`) to prevent accidental double-logging.
- **Mandatory Derivation Safeguard (`backend/app/services/learning_profile_derivation.py`):**
  - Passive revision review **must not** fabricate mastery.
  - Because `learning_profile_derivation.py` currently maps `outcome_status="completed"` to `positive=True` (`demonstrated_strength`), `P14-T02` will explicitly ensure that `revision.activity.completed` events with `outcome_status="recorded"` (or `source_module="quick_revision"` without an assessed score) produce `positive = None` → `classification = "neutral_practice"` (and do **not** increment `mastery_score` or promote `mastery_state`).

---

## 7. AI & Offline Behavior

- **Canonical-First:** The entire Quick Revision catalog, sheet, personalization badges, and activity logging work 100% offline without Ollama.
- **Optional Local AI Recap (`POST /api/revision/ai-summary`):**
  - Reuses `AITaskFamily = "summary_revision"` (already defined in `backend/app/schemas/ai.py`).
  - Registers immutable `quick_revision_summary` v1 in `backend/app/services/prompt_templates.py`.
  - Runs through `ai_admission` (`max_active=1`), `OllamaProvider` (bounded timeout, `MAX_GENERATION_RETRIES=0`), strict Pydantic response validation, `build_trusted_provenance()`, and privacy-safe `log_ai_event()`.
  - **Deterministic Fallback:** If AI is disabled, Ollama is unreachable/busy/timed out, or output fails schema validation, returns a deterministic summary assembled strictly from the target's published canonical items and separated mastery/mistake signals, with `source = "deterministic_fallback"` and `fallback_reason`.
  - **Prohibitions:** Never falls back to any external/cloud AI API; never writes AI-generated text into `content_items` or `content_versions`.

---

## 8. API Endpoints & Schemas

All endpoints are local-only under `/api/revision/*`, scoped to the active local student via `_require_student(db)`, and use strict Pydantic v2 models (`ConfigDict(extra="forbid")`):

| Method & Path | Purpose | Key Request / Query | Key Response Fields |
|---|---|---|---|
| `GET /api/revision/catalog` | List revisable topics & concepts with personalization priority | `subject_slug?`, `language_slug?`, `target_type?`, `filter?` (`all`\|`suggested`\|`recent`), `q?`, `limit`, `offset` | `items[]` (`target_type`, `slug`, `title`, `subject_slug`, `language_slug`, `difficulty_level`, `suggested_priority`, `suggestion_reason`, `last_revised_at`, `mastery_summary`), `total` |
| `GET /api/revision/sheet` | Fetch structured canonical revision sheet + separated mastery/mistakes + navigation | `target_type` (`topic`\|`concept`), `slug` | `target`, `canonical_sections` (`recap[]`, `syntax[]`, `examples[]`, `common_mistakes[]`), `personalization` (`conceptual_mastery`, `python_mastery`, `cpp_mastery`, `recurring_mistakes`), `navigation` (`prerequisites[]`, `dependents[]`, `related_concepts[]`, `related_topics[]`), `history` (`last_revised_at`, `last_assessed_at`) |
| `POST /api/revision/activity` | Record explicit neutral revision activity event | `target_type`, `slug`, `language_slug?`, `sections_viewed[]`, `used_ai_summary`, `duration_seconds?`, `idempotency_key` | `status` (`created`\|`replayed`), `event_id`, `recorded_at`, `outcome_status` (`"recorded"`) |
| `POST /api/revision/ai-summary` | Optional local AI recap with deterministic fallback | `target_type`, `slug`, `language_slug?`, `focus_on_mistakes` (bool) | `source` (`ai`\|`deterministic_fallback`), `is_canonical` (`false`), `summary_text`, `key_points[]`, `mistake_reminders[]`, `provenance?`, `fallback_reason?` |

Error responses follow existing structured JSON error conventions (`404 STUDENT_NOT_FOUND`, `404 REVISION_TARGET_NOT_FOUND`, `422` validation errors).

---

## 9. Frontend Integration

- **Route:** Reuse existing `/revision` route in `frontend/src/routes.ts` (update description to reflect MVP Quick Revision).
- **Components & Modules:**
  - `frontend/src/components/RevisionPage.tsx`: Split-pane layout (filterable catalog sidebar + structured revision sheet main pane).
  - `frontend/src/revisionHelpers.ts`: Pure formatting helpers for mastery badges, suggestion reasons, empty-section labels, and `CodingLabHandoff` construction.
  - `frontend/src/api/client.ts`: Typed `fetchRevisionCatalog`, `fetchRevisionSheet`, `recordRevisionActivity`, `requestRevisionAISummary`.
  - `frontend/src/App.tsx`: Wire `/revision` to `RevisionPage` with `onOpenInCodingLab` reusing `pendingLabHandoff` (in-memory only; zero browser storage of private code/profile data) and `onNavigate` for prerequisite/related-topic links.
- **UI States:** Explicit `loading`, `empty`, `error`, and `offline` states via existing `StatusState.tsx`; accessible keyboard navigation and Dark/Light token compliance.

---

## 10. Privacy, Security & Validation

- **Active-Student Ownership:** Every endpoint resolves the active local student via `_require_student(db)`; no arbitrary `student_id` query/body parameter is accepted.
- **Strict Input Validation:** All request schemas use `extra="forbid"`, bounded string lengths, and allowlisted `language_slug` (`"python"` | `"cpp"`).
- **Privacy-Safe Diagnostics:** AI diagnostics via `log_ai_event()` log only metadata (template, model, status, latency)—never student code, chat text, or raw prompts.
- **No Unbounded Payloads:** `sections_viewed` bounded to known section keys; `duration_seconds` bounded (`0..7200`).

---

## 11. MVP vs. Deferred Enhancements

| Included in Phase 14 MVP | Deferred to Post-MVP |
|---|---|
| Subject / Topic / Concept selector with search & language filter | Six specialized timed revision modes (Flashcards, Rapid-Fire Quiz, Spaced-Repetition Scheduler, etc.) |
| Concise canonical revision sheet (definitions, syntax, Python/C++ examples, common mistakes) | Interactive inline flashcards / self-graded recall quizzes inside Quick Revision |
| Separated conceptual, Python, and C++ mastery + unresolved recurring mistakes | Exportable PDF/Markdown cheat-sheet generation |
| Prerequisite & related-concept navigation + Coding Lab in-memory handoff | Java 25 revision examples (pending Phase 12/Java curriculum) |
| Neutral `revision.activity.completed` tracking (no fabricated mastery) | Multi-session revision analytics charts (Phase 15 Analytics) |
| Optional local AI recap (`summary_revision`) with deterministic fallback | Persistent saved AI revision notes |

---

## 12. Testing & Acceptance Criteria

- **Backend Service Tests:** Catalog filtering/priority ranking, Topic & Concept canonical aggregation, sparse-content graceful handling, strict conceptual/Python/C++ mastery & mistake separation, neutral `revision.activity.completed` recording + verification that `recompute_profile()` does **not** inflate mastery, AI recap + deterministic fallback (disabled/busy/offline/invalid-JSON).
- **Backend API Tests:** `200`/`404`/`422` contracts on all 4 `/api/revision/*` endpoints, idempotent activity replay, active-student scoping, `extra="forbid"` rejection.
- **Frontend Tests & Build:** Unit tests for `revisionHelpers.ts` and `/revision` route matching in `frontend/src/shell.test.ts`, plus `tsc -b && vite build` clean pass.
- **Regression:** Full backend (`unittest discover`) and frontend (`npm test` + `npm run build`) suites pass with zero regressions.

---

## 13. Bounded Phase 14 Task Breakdown

| Task ID | Title | Depends On | Key Deliverables & Acceptance Criteria |
|---|---|---|---|
| `P14-T01` | Inspect and design Quick Revision architecture | `P13-T05` | `docs/QUICK_REVISION_DESIGN.md`, `FEATURE_STATUS.md`, `IMPLEMENTATION_LOG.md`. Design & inspection only. |
| `P14-T02` | Implement Quick Revision backend service & derivation safeguard | `P14-T01` | `schemas/revision.py`, `services/revision_service.py`, `quick_revision_summary` v1 prompt in `prompt_templates.py`, neutral-evidence safeguard in `learning_profile_derivation.py`, unit tests (`test_revision_service.py`) verifying canonical aggregation, separated mastery, neutral event derivation, and AI fallback. |
| `P14-T03` | Implement Quick Revision API endpoints | `P14-T02` | `api/revision.py` (`/api/revision/{catalog,sheet,activity,ai-summary}`), router registration in `main.py`, API tests (`test_revision_api.py`) verifying status codes, idempotency, active-student scoping, and strict schema validation. |
| `P14-T04` | Implement Quick Revision frontend | `P14-T03` | `RevisionPage.tsx`, `revisionHelpers.ts`, typed `client.ts` methods, `/revision` wiring in `App.tsx` & `routes.ts`, Coding Lab in-memory handoff, frontend unit tests in `shell.test.ts`, clean `npm run build`. |
| `P14-T05` | Final Quick Revision verification & Phase 14 exit gate | `P14-T04` | Full backend test suite, full frontend test suite + build, end-to-end verification of offline fallback, separated mastery, non-fabrication of mastery/canonical content, and Phase 14 closure in docs. |
