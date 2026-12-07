# Study Buddy — Personalized Revision Architecture & Design

**Document ID:** `docs/PERSONALIZED_REVISION_DESIGN.md`  
**Phase / Task:** `P15-T01` — Design Personalized Revision Architecture  
**Status:** Design Complete (Pending Review before Implementation)  
**Date:** `2026-12-07`  
**Starting Commit:** `106b012` (`P14-T05: Verify quick revision and close phase 14`)

---

## 1. Objective & Scope

Phase 15 — **Personalized Revision** upgrades Study Buddy's revision experience by connecting the existing **Quick Revision** workspace (`Phase 14`) to the persistent **Learning Profile** (`Phase 8`) and **Personalization Engine** (`Phase 9`).

Instead of relying solely on a simple 3-tier catalog sort, Personalized Revision computes a deterministic, explainable, cooldown-aware **Personalized Revision Queue** that:
- Selects revision targets from persisted mastery, confidence, recurring mistakes, conceptual-vs-practical skill gaps, and revision history.
- Keeps **conceptual**, **Python 3.12**, and **C++20** evidence strictly separated.
- Respects curriculum prerequisites and learning progression without blocking free exploration.
- Prevents excessive repetition via deterministic revision cooldowns and progressive refresh intervals.
- Preserves neutral revision activity semantics (passive revision never fabricates or inflates mastery).
- Reuses existing published canonical revision sheets and local-only optional AI explanations with deterministic fallback.

> **ADR Assessment:** No new ADR is required. This design stays strictly within existing accepted ADRs (`ADR-001`–`ADR-009`), adds no new infrastructure or database tables for MVP, and preserves all established module boundaries.

---

## 2. Inspected Infrastructure & Reuse Map

| Existing Component | Files Inspected | How Phase 15 Reuses It |
|---|---|---|
| Quick Revision Service & API | `backend/app/services/revision_service.py`, `backend/app/api/revision.py`, `backend/app/schemas/revision.py` | Reuses `get_revision_sheet()`, `record_revision_activity()`, `list_revision_catalog()`, canonical section loading, and neutral `revision.activity.completed` (`outcome_status="recorded"`). |
| Learning Profile & Derivation | `backend/app/services/learning_profile_derivation.py`, `backend/app/models/learning_profile.py` | Reads `LearningProfile`, `ConceptMasteryRecord`, `SkillDimensionProfile` (`THEORETICAL_DIMENSIONS` vs. `PRACTICAL_DIMENSIONS`), and unresolved `RecurringMistakeRecord` rows. Never mutates them. |
| Personalization Engine | `backend/app/services/recommendation_service.py`, `backend/app/schemas/recommendation.py` | Reuses `STALE_CONCEPT_DAYS = 14`, `DISMISSAL_COOLDOWN_DAYS = 7`, and honors active `dismissed`/`deferred` `Recommendation` rows for `activity_type == "revision"`. |
| Curriculum & Events | `backend/app/models/curriculum.py`, `backend/app/models/learning_event.py` | Reads `Topic`, `Concept`, `TopicConcept`, `TopicPrerequisite`, `TopicCompletion`, published canonical `ContentItem`/`ContentVersion`, and `LearningEvent` timestamps (`revision.activity.completed`, `assessment.*`, `coding.*`). |
| Frontend Revision Workspace | `frontend/src/components/RevisionPage.tsx`, `frontend/src/api/client.ts` | Extends `/revision` with a clearly separated **Personalized Revision Queue** view while preserving the existing Quick Revision catalog and sheet workflows unchanged. |

---

## 3. Service Boundaries & Architecture

To avoid duplicating existing systems or bloating `revision_service.py`, Phase 15 introduces a focused, read-only orchestration service:

- **`backend/app/services/personalized_revision_service.py`** (new in implementation phase):
  - `build_personalized_revision_queue(db, student_id, ...)`: Pure deterministic queue builder reading persisted profile, mistake, curriculum, recommendation-suppression, and `LearningEvent` state.
  - `explain_personalized_revision_item(db, student_id, ...)`: Optional local AI explanation for *why* a queued item is recommended, routed through `ai_admission` + `OllamaProvider` + `build_trusted_provenance()` + `log_ai_event()`, with deterministic fallback.
- **`backend/app/services/revision_service.py`** (unchanged core behavior):
  - Remains the single owner of canonical revision sheets (`get_revision_sheet`), general catalog browsing (`list_revision_catalog`), neutral activity logging (`record_revision_activity`), and sheet-level AI recaps (`generate_revision_ai_summary`).
- **`backend/app/api/revision.py`** (extended with `/api/revision/personalized/*` routes):
  - Keeps all revision endpoints under `/api/revision/*`, guarded by `_require_student(db)`.
- **Strict Dependency Direction:**
  - Frontend (`/revision`) → FastAPI (`/api/revision/personalized/*`) → `personalized_revision_service` → SQLAlchemy models & `revision_service` / `OllamaProvider`.
  - No UI access to SQLite or Ollama; no in-process student code execution; no cloud AI fallback.

---

## 4. Evidence-Driven Selection

### 4.1 Evidence Sources
Every candidate is evaluated strictly from persisted data for the active local student:
1. **`RecurringMistakeRecord`** (`resolved_at IS NULL`): Unresolved recurring mistakes keyed by `(concept_id, language_slug)`.
2. **`ConceptMasteryRecord`**: Per-`(concept_id, language_slug)` `mastery_state`, `mastery_score`, `confidence_score`, `evidence_count`, and `updated_at`.
3. **`SkillDimensionProfile` & `LearningProfile`**: Distinguishes theoretical/conceptual dimensions (`conceptual_understanding`, `syntax_knowledge`, `code_tracing`) from practical coding dimensions (`code_construction`, `code_execution`, `debugging_correction`).
4. **`LearningEvent`**: Read-only lookup of `revision.activity.completed` timestamps (for cooldown/spacing) and latest negative/assessed events (to detect regressions after a revision).
5. **Curriculum Graph (`Topic`, `Concept`, `TopicConcept`, `TopicPrerequisite`, `TopicCompletion`)**: Maps concepts to revisable targets and enforces prerequisite-aware ordering.

### 4.2 Conceptual vs. Practical Coding Distinction
Each queued item is tagged with an explicit `focus_mode`:
- **`mistake_remediation`**: Triggered by unresolved `RecurringMistakeRecord` entries.
- **`conceptual_review`**: Triggered when conceptual mastery (`language_slug IS NULL`) is `novice`/`developing`, or when conceptual mastery lags behind practical coding mastery (`practical - conceptual >= 0.25`).
- **`practical_coding`**: Triggered when language-specific mastery (`python` or `cpp`) is `novice`/`developing`, or when practical coding mastery lags behind conceptual understanding (`conceptual - practical >= 0.25`).
- **`balanced_refresh`**: Triggered by overdue spaced refresh or low confidence across an otherwise proficient concept.

### 4.3 Strict Python vs. C++ Separation
- Every queue entry carries an explicit `language_scope` (`"conceptual"` | `"python"` | `"cpp"`).
- Python mastery/mistakes only generate `"python"` revision items; C++ mastery/mistakes only generate `"cpp"` revision items; language-neutral mastery/mistakes generate `"conceptual"` items.
- Evidence from one language is **never** borrowed, averaged, or substituted into another language.

### 4.4 Curriculum Prerequisites & Progression
- Uses `TopicPrerequisite` (`strength == "mandatory"`) and `TopicCompletion`.
- If a candidate topic (or a topic linked to a weak concept) has an uncompleted mandatory prerequisite topic whose linked concepts are also weak (`novice`/`developing` or unresolved mistakes), the prerequisite receives a deterministic **prerequisite-first boost (`+5.0`)** so it appears ahead of the dependent topic.
- Dependent items include a non-blocking `prerequisite_hint` (e.g., `"Review prerequisite: C++ Variables and Types first"`), preserving Study Buddy's free-exploration principle.

---

## 5. Personalized Revision Queue: Ranking & Scheduling Algorithm

### 5.1 Priority Tiers & Deterministic Scoring
Candidates are generated per `(target_type, target_slug, language_scope)` and assigned a deterministic `priority_score` (`0.0–100.0`) and `tier_rank` (`1–5`):

| Tier | Category | Trigger Condition | Base Score | Deterministic Adjustments |
|---|---|---|---|---|
| **1** | `recurring_mistake` | Unresolved `RecurringMistakeRecord` (`resolved_at IS NULL`) | `90.0` | `+ min(occurrence_count, 5) * 1.5` (max `97.5`) |
| **2** | `weak_mastery` | `ConceptMasteryRecord.mastery_state in {"novice", "developing"}` | `75.0` (`novice`) / `60.0` (`developing`) | `+ (1.0 - mastery_score) * 10.0` |
| **3** | `low_confidence_or_gap` | `confidence_score < 0.45` (`evidence_count >= 1`) OR conceptual/practical gap `>= 0.25` | `50.0` | `+ (0.45 - confidence_score) * 10.0` (if low conf) |
| **4** | `overdue_refresh` | `mastery_state in {"proficient", "mastered"}` and `days_since_last_touch >= interval_days` | `35.0` | `+ min(overdue_days, 30) * 0.3` |
| **5** | `cold_start` | Zero profile evidence (or zero items in Tiers 1–4) | `20.0` | Up to `3` foundational `beginner` topics matching `preferred_language` (or conceptual) ordered by `Topic.sort_order` |

- **Prerequisite-First Boost:** `+5.0` (capped at `99.0`) if the item is an uncompleted mandatory prerequisite of another queued item.
- **Deterministic Tie-Breaking:**
  `(-priority_score, tier_rank, prerequisite_depth, topic_sort_order, target_slug, language_scope)`

### 5.2 Revision Scheduling, Cooldowns & Repetition Prevention
All scheduling is computed deterministically from persisted timestamps (`now` injectable for unit tests):

1. **24-Hour Post-Revision Cooldown (`REVISION_COOLDOWN_HOURS = 24`):**
   - If a `revision.activity.completed` event exists for `(target, language_scope)` within the last `24` hours, the item is **suppressed** from the active queue—**unless** a new negative learning event (`recurring_misconception` / `syntax_gap`) occurred *after* `last_revised_at`.
2. **Progressive Refresh Intervals (Tier 4 Overdue):**
   - Base interval: `14` days for `proficient`, `30` days for `mastered` (aligned with `STALE_CONCEPT_DAYS = 14`).
   - `last_touch_at = max(mastery.updated_at, last_revised_at)`.
   - Each neutral revision completed since `mastery.updated_at` extends the next refresh interval deterministically (`14d → 21d → 30d`, capped at `30d`), preventing repetitive nagging while still reminding the student that mastery only changes through assessment or coding practice.
3. **Recommendation Engine Suppression Alignment:**
   - Honors active `Recommendation` rows where `activity_type == "revision"` and either `status == "dismissed"` (within `DISMISSAL_COOLDOWN_DAYS = 7`) or `status == "deferred"` (`deferred_until > now`).

### 5.3 Deduplication, Staleness & Cold-Start Handling
- **Deduplication:** Candidates are deduplicated by `(target_type, target_slug, language_scope)`. When multiple triggers apply (e.g., both `recurring_mistake` and `weak_mastery`), the highest-scoring tier wins and all contributing trigger codes are preserved in `reason_codes[]`.
- **Zero Staleness:** The queue is computed on demand from live persisted state; there is no separate cached queue table that can drift out of sync with `LearningProfile` or `LearningEvent`.
- **Cold-Start Honesty:** When `total_evidence == 0`, the response sets `is_cold_start = True` and returns foundational curriculum topics with explicit reason `"No assessment evidence yet — start with foundational curriculum material."` It never fabricates mastery scores or fake mistakes.

---

## 6. Data Flow & Event Behavior

1. **Queue Load (`GET /api/revision/personalized/queue`):** Strictly **read-only**. Records no `LearningEvent`, triggers no AI call, and mutates no profile or recommendation rows.
2. **Open Sheet (`GET /api/revision/sheet`):** Reuses Phase 14 read-only sheet endpoint to display published canonical content, separated mastery slots, and recurring mistakes.
3. **Mark Revised (`POST /api/revision/activity`):** Reuses Phase 14 neutral `revision.activity.completed` (`outcome_status="recorded"`, `source_module="quick_revision"`).
   - `learning_profile_derivation.py` continues to assign `weight = 0.0` / `positive = None` (`neutral_practice`), guaranteeing zero mastery inflation.
   - Subsequent `GET /api/revision/personalized/queue` immediately observes the new `revision.activity.completed` timestamp and applies the 24-hour cooldown.
4. **Optional AI Explain (`POST /api/revision/personalized/explain`):** Explicit user action only; never auto-invoked on page load.

---

## 7. Persistence & API Design (Proposed — Not Yet Implemented)

### 7.1 Persistence Decision: No New Migrations for MVP
**No new database tables or Alembic migrations are needed for Phase 15 MVP.**
- All required state already exists in `concept_mastery_records`, `skill_dimension_profiles`, `learning_profiles`, `recurring_mistake_records`, `learning_events`, `recommendations`, and curriculum tables (`0008_code_library` remains Alembic head).
- Reusing `LearningEvent` (`revision.activity.completed`) for cooldowns and `Recommendation` for dismiss/defer suppression avoids duplicate state and schema drift.

### 7.2 Proposed API Endpoints
All endpoints live under `/api/revision/personalized/*`, resolve the active local student via `_require_student(db)` (no arbitrary `student_id` parameter), and enforce `ConfigDict(extra="forbid")`:

| Method & Path | Purpose | Query / Request Schema | Response Schema |
|---|---|---|---|
| `GET /api/revision/personalized/queue` | Compute deterministic personalized revision queue | `language_slug?` (`conceptual`\|`python`\|`cpp`), `limit` (`1..20`, default `5`), `include_suppressed` (`bool`, default `false`) | `PersonalizedRevisionQueueResponse` |
| `POST /api/revision/personalized/explain` | Optional local AI explanation of why a queued item is prioritized | `PersonalizedRevisionExplainRequest` (`target_type`, `slug`, `language_scope`, `use_ai: bool = True`) | `PersonalizedRevisionExplainResponse` |

### 7.3 Proposed Schemas (Summary)
- **`PersonalizedRevisionItem`**:
  - `target_type: Literal["topic", "concept"]`
  - `target_id: str`
  - `slug: str`
  - `title: str`
  - `subject_slug: str | None`
  - `language_scope: Literal["conceptual", "python", "cpp"]`
  - `focus_mode: Literal["mistake_remediation", "conceptual_review", "practical_coding", "balanced_refresh"]`
  - `priority_tier: Literal["recurring_mistake", "weak_mastery", "low_confidence_or_gap", "overdue_refresh", "cold_start"]`
  - `priority_score: float` (`0.0..100.0`)
  - `reason_summary: str`
  - `reason_codes: list[str]`
  - `evidence_summary: { mastery_state, mastery_score, confidence_score, evidence_count, unresolved_mistake_count }`
  - `prerequisite_hint: str | None`
  - `last_revised_at: datetime | None`
  - `next_recommended_after: datetime | None`
  - `suppressed_reason: Literal["recently_revised", "dismissed", "deferred"] | None`
- **`PersonalizedRevisionQueueResponse`**:
  - `generated_at: datetime`
  - `rule_version: str` (`"v1"`)
  - `is_cold_start: bool`
  - `cooldown_hours: int` (`24`)
  - `items: list[PersonalizedRevisionItem]`
  - `suppressed_count: int`
- **`PersonalizedRevisionExplainResponse`**:
  - `target_type`, `slug`, `language_scope`
  - `source: Literal["ai", "deterministic_fallback"]`
  - `is_canonical: Literal[False]`
  - `explanation_text: str`
  - `suggested_steps: list[str]`
  - `provenance: AIProvenance | None`
  - `fallback_reason: RevisionFallbackReason | None`

### 7.4 Ownership, Validation, Idempotency & Privacy
- **Student Ownership:** `_require_student(db)` scopes all queries strictly to the active local student.
- **Validation:** Strict Pydantic v2 (`extra="forbid"`), bounded `limit` (`1..20`), allowlisted `language_scope` and `target_type`, slug regex validation.
- **Idempotency:** `GET /queue` is pure/idempotent; activity recording reuses `POST /api/revision/activity` with `idempotency_key` + `payload_hash` conflict detection (`409 IDEMPOTENCY_CONFLICT`).
- **Privacy Safeguards:**
  - Never reads or exposes temporary chat transcripts (`temp_chat`), unapproved chat signals, or `code_library_entries`.
  - AI diagnostics via `log_ai_event()` log only metadata (template, model, status, latency), never student code or raw prompt content.

---

## 8. AI Boundaries & Failure / Fallback Behavior

- **Deterministic Authority:** Selection, ranking, prerequisite ordering, and cooldown scheduling are 100% deterministic Python rules—AI never chooses or reorders the queue.
- **Optional Local AI Explanation:**
  - Uses a versioned prompt template (`personalized_revision_explain` v1) under existing `AITaskFamily = "summary_revision"`.
  - Runs through `ai_admission` (`max_active=1`), `OllamaProvider` (bounded timeout, `MAX_GENERATION_RETRIES=0`), strict Pydantic output validation, and `build_trusted_provenance()`.
- **Failure & Fallback Behavior:**
  - If `use_ai=False`, Ollama is offline/unreachable, `ai_admission` is busy, timeout occurs, or output fails schema validation, the endpoint returns a deterministic explanation assembled strictly from the item's `reason_summary`, `evidence_summary`, and `focus_mode`, with `source="deterministic_fallback"` and explicit `fallback_reason`.
  - **No Cloud Fallback:** Never calls external/cloud AI APIs.
  - **No Fabrication:** AI outputs are always tagged `is_canonical=False` and never written to `content_items`, `content_versions`, or `concept_mastery_records`.

---

## 9. Frontend Design (`/revision`)

Personalized Revision integrates into the existing `frontend/src/components/RevisionPage.tsx` without disrupting ordinary Quick Revision browsing:

1. **Clear Visual Separation (Two Distinct Sections/Tabs):**
   - **Personalized Queue ("For You"):** Displays the ranked queue from `GET /api/revision/personalized/queue` with:
     - Priority tier badge (`Recurring Mistake`, `Weak Mastery`, `Low Confidence`, `Due for Refresh`, or `Getting Started`),
     - Explicit language scope badge (`Conceptual` | `Python 3.12` | `C++20`),
     - Focus mode badge (`Mistake Remediation` | `Conceptual Review` | `Practical Coding` | `Balanced Refresh`),
     - Deterministic `reason_summary` + evidence counts,
     - Optional prerequisite hint chip,
     - One-click **"Open Sheet"** (loads `GET /api/revision/sheet` in the existing right-hand sheet pane) and optional **"Why This? (Local AI)"** button.
     - Cold-start banner when `is_cold_start === true`.
     - Optional toggle to inspect suppressed/recently-revised items (`include_suppressed=true`).
   - **Browse Full Catalog:** Preserves the existing Quick Revision catalog sidebar (`all` / `suggested` / `recent`, language filter, target type filter, search query) completely intact.
2. **After "Mark Revised":**
   - Recording a neutral revision activity refreshes both the active sheet history and the Personalized Queue so the revised item immediately moves into its 24-hour cooldown.
3. **UI States & Storage:**
   - Uses `StatusState` for `loading`, `empty`, `error`, and `offline` states.
   - Zero browser storage (`localStorage`/`sessionStorage`) of profile or revision data.

---

## 10. Testing Strategy

- **Backend Service Unit Tests (`test_personalized_revision_service.py`):**
  - Priority ordering across all 5 tiers (recurring mistakes > weak mastery > low confidence/gap > overdue refresh > cold start).
  - Strict conceptual vs. Python vs. C++ separation (Python failures never trigger C++ items).
  - Conceptual-vs-practical skill gap detection and `focus_mode` assignment.
  - Prerequisite-first boost and non-blocking `prerequisite_hint`.
  - 24-hour post-revision cooldown suppression + regression override when a new mistake occurs after revision.
  - Progressive refresh interval scaling (`14d → 21d → 30d`).
  - Alignment with `Recommendation` `dismissed` (7d) and `deferred` (`deferred_until > now`) suppression.
  - Deduplication and cold-start non-fabrication.
  - Optional AI explanation + all deterministic fallback paths (`ai_disabled`, `ai_busy`, `ai_unavailable`, `ai_timeout`, `ai_invalid_output`).
- **Backend API Tests (`test_personalized_revision_api.py`):**
  - `200`/`404`/`422` contracts on `GET /api/revision/personalized/queue` and `POST /api/revision/personalized/explain`.
  - Active-student scoping (`404 STUDENT_NOT_FOUND`), `extra="forbid"` rejection, read-only GET guarantee (no `LearningEvent` created).
- **Frontend Unit Tests & Build (`shell.test.ts` + `npm run build`):**
  - Pure formatting helpers for priority tiers, focus modes, language scopes, and cold-start labels.
  - Clean `tsc -b && vite build`.

---

## 11. MVP Scope vs. Deferred Enhancements

| Included in Phase 15 MVP | Deferred to Post-MVP |
|---|---|
| Deterministic, explainable Personalized Revision Queue (`/api/revision/personalized/queue`) | Full SM-2 / FSRS per-card spaced-repetition database table |
| Strict conceptual, Python 3.12, and C++20 separation + conceptual/practical `focus_mode` | Interactive flashcard decks or timed spaced-repetition drills |
| 24-hour post-revision cooldown + progressive refresh intervals (`14d → 21d → 30d`) | Per-student configurable cooldown/interval settings |
| Prerequisite-first boosting & non-blocking prerequisite hints | Multi-week revision calendar / streak visualizations |
| Cold-start foundational curriculum fallback without fabricating mastery | Cross-device sync or cloud scheduling |
| Optional local AI explanation (`POST /api/revision/personalized/explain`) with deterministic fallback | Persistent saved AI study plans |
| Integrated "For You" queue + preserved full catalog in `/revision` | Java 25 personalized revision support |
