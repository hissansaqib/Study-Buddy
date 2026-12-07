# Study Buddy — Learning Analytics Architecture & Design

**Document ID:** `docs/LEARNING_ANALYTICS_DESIGN.md`  
**Phase / Task:** `P16-T01` — Design Learning Analytics Architecture  
**Status:** Design Complete (Pending Review before Implementation)  
**Date:** `2026-12-07`  
**Starting Commit:** `94dfd3a` (`P15-T05: Verify personalized revision and close phase 15`)

---

## 1. Objective & Scope

Phase 16 — **Learning Analytics** provides a dedicated, read-only, privacy-aware `/analytics` workspace that turns the student's persisted learning events, derived evidence, mastery records, and curriculum progress into clear, honest, actionable insights.

Unlike `/profile` (which exposes raw `LearningProfile`, paginated `ConceptMasteryRecord` rows, `SkillDimensionProfile` scores, and manual recomputation), `/analytics` focuses on **time-windowed activity patterns, longitudinal trends, conceptual-vs-practical balance, separated Python/C++ skill evidence, topic/concept coverage, and recurring mistake hotspots**—without ever fabricating mastery or mutating state.

> **ADR Assessment:** No new ADR is required. This design operates strictly within `ADR-001`–`ADR-009`, introduces **zero database migrations** for MVP, and adds only read-only backend analytics endpoints.

---

## 2. Analytics Scope & Data Sources

Every metric is grounded in existing persisted models. Where data is missing or sparse, the UI explicitly reports `"Insufficient evidence"` or `"No data in window"` rather than estimating or interpolating.

| Analytics Area | Authoritative Data Sources | Measured vs. Derived vs. Unavailable |
|---|---|---|
| **Learning Activity Over Time** | `LearningEvent` (`occurred_at`, `event_type`, `source_module`, `language_slug`, `outcome_status`) | **Measured:** Event counts per day/bucket, grouped into **Assessed / Practice** vs. **Neutral Revision / Hint** activity. Never equates activity volume to mastery. |
| **Topic & Concept Progress** | `Topic`, `TopicCompletion`, `Concept`, `TopicConcept`, `ConceptMasteryRecord` | **Measured:** Completed topics (`TopicCompletion`) / total active topics. **Derived:** Concept mastery distribution (`mastered`, `proficient`, `developing`, `novice`, `insufficient_evidence`). **Unavailable:** Unassessed concepts explicitly count as `unassessed` (not `0%`). |
| **Strengths & Areas Needing Improvement** | `SkillDimensionProfile`, `ConceptMasteryRecord`, `RecurringMistakeRecord` | **Derived:** Top strengths (`evidence_count >= 3`, `confidence_score >= 0.50`, `score >= 0.70`) and improvement targets (`novice`/`developing` concepts or unresolved `RecurringMistakeRecord`). |
| **Recurring Mistakes** | `RecurringMistakeRecord` (`mistake_key`, `concept_id`, `language_slug`, `occurrence_count`, `first_seen_at`, `last_seen_at`, `resolved_at`) | **Measured/Derived:** Active (unresolved) vs. resolved recurring mistake counts, top recurring patterns, and language breakdown (`conceptual`, `python`, `cpp`). |
| **Theoretical vs. Practical Performance** | `LearningProfile` (`theoretical_score`, `practical_score`, `confidence_level`), `SkillDimensionProfile` (`THEORETICAL_DIMENSIONS` vs. `PRACTICAL_DIMENSIONS`), `ProfileSnapshot` | **Derived:** Theoretical (`conceptual_understanding`, `syntax_knowledge`, `code_tracing`) vs. practical (`code_construction`, `code_execution`, `debugging_correction`) scores and gap (`theoretical - practical`). Shows `"Low confidence"` caveat when `confidence_level == "low"`. |
| **Separate Python & C++ Skill Evidence** | `SkillDimensionProfile` (`language_slug IN ("python", "cpp", None)`), `ConceptMasteryRecord` (`language_slug`), `RecurringMistakeRecord` (`language_slug`) | **Derived (Strictly Separated):** Independent Python 3.12, C++20, and Conceptual cards/breakdowns. Zero cross-language averaging or borrowing. |
| **Longitudinal Trends** | `ProfileSnapshot` (`snapshot_date`, `overall_progress_pct`, `mastered_concepts_count`, `theoretical_score`, `practical_score`) + windowed `DerivedEvidence` | **Derived:** Milestone snapshot deltas over time + windowed positive vs. negative evidence ratio. Explicitly suppresses "improved/declined" claims when `< 2` snapshots or `< 3` evidence items exist in the window. |

---

## 3. Metric Definitions & Safeguards

### 3.1 Time Windows & Timestamp Boundaries
- Supported query windows (`window`): `"7d"` (`7` days), `"30d"` (`30` days, default), `"90d"` (`90` days), `"all"` (all recorded history).
- Cutoff calculation: `cutoff = now_utc - timedelta(days=N)` where `occurred_at >= cutoff` (inclusive lower bound in UTC).
- Bucketing: Daily buckets (`YYYY-MM-DD` UTC) for `7d`/`30d`; weekly buckets (`YYYY-Www` UTC) for `90d`/`all` to keep payload sizes bounded.

### 3.2 Safeguards Against Double-Counting & Activity-as-Mastery
1. **Deduplicated Event Counting:** Activity series count distinct `LearningEvent.id` rows (already deduplicated at ingestion by `(student_id, idempotency_key)`). They do **not** sum `DerivedEvidence` rows (since one `LearningEvent` can produce `1–3` `DerivedEvidence` rows across primary/secondary skill dimensions).
2. **Activity vs. Mastery Separation:**
   - `revision.activity.completed` (with `outcome_status="recorded"`) and `tutor.hint.requested` are counted in `neutral_activity_count`, **never** in `assessed_positive_count` or mastery percentages.
   - `assessed_attempt_count` counts events with `outcome_status` in `{"passed", "correct", "success", "completed", "resolved", "failed", "incorrect", "error", "compile_error", "runtime_error"}` excluding `revision.activity.completed` and `tutor.hint.requested`.
3. **Zero-Division & Empty Denominators:**
   - Every ratio (`pass_rate`, `topic_completion_pct`, `theoretical_practical_gap`) returns `null` when its denominator is `0` or below minimum evidence threshold (`< 3` assessed events), never `0.0` or `NaN`.

### 3.3 Conceptual vs. Practical & Language Separation
- **Theoretical Dimensions:** `conceptual_understanding`, `syntax_knowledge`, `code_tracing`.
- **Practical Dimensions:** `code_construction`, `code_execution`, `debugging_correction`.
- **Language Scopes:** `"conceptual"` (`language_slug IS NULL`), `"python"` (`language_slug == "python"`), `"cpp"` (`language_slug == "cpp"`).
- Language-scoped metrics filter strictly by `language_slug == scope`. Global `overall_progress_pct` is shown only as an explicitly labeled curriculum-wide summary alongside separated Python and C++ panels.

---

## 4. Trend Analysis Rules

To avoid misleading learners with noisy or sparse data:
1. **Milestone Snapshot Series (`ProfileSnapshot`):**
   - Ordered ascending by `(snapshot_date, created_at)`.
   - `delta_overall_pct`, `delta_mastered_count`, `delta_theoretical`, `delta_practical` are computed only between the earliest and latest snapshot within the selected window **when `len(snapshots) >= 2`**.
   - If `len(snapshots) < 2`, `trend_status = "insufficient_history"` and all deltas are `null` with explanation `"At least two milestone snapshots are needed to compute a progress trend."`
2. **Windowed Evidence Trend:**
   - Compares active `DerivedEvidence` (`superseded_by_evidence_id IS NULL`) positive (`demonstrated_strength`) vs. negative (`recurring_misconception`, `syntax_gap`, `hint_dependent`) counts in the current window vs. the immediately preceding window of equal length (`[now - 2W, now - W)`).
   - If either window has `< 3` evidence items, `evidence_trend = "insufficient_evidence"`.
   - Contradictory evidence (both positive and negative signals in the same concept/window) is surfaced via `contradiction_count` and never collapsed into a fake "mastered" badge.

---

## 5. Student Isolation & Privacy Safeguards

1. **Active-Student Scoping:** Every analytics query filters explicitly by `student_id == student.id` resolved via `_require_student(db)`. No `student_id` query parameter is accepted.
2. **Strict Data Minimization (No Sensitive Payloads):**
   - Analytics **never** queries or returns `TopicMessage` text, `temp_chat` transcripts, `CodeLibraryEntry.code`, `LearningEvent.details_json` raw code/prompts, or `LearningEvent.metadata_json`.
   - Only aggregate counts, curriculum slugs/titles, `SkillDimensionProfile` / `ConceptMasteryRecord` scores, `ProfileSnapshot` metrics, and sanitized `RecurringMistakeRecord` (`mistake_key`, `description`, counts) are returned.
3. **Read-Only Guarantee:** Analytics endpoints never write to `LearningEvent`, `LearningProfile`, `ConceptMasteryRecord`, `Recommendation`, `ContentItem`, or `ContentVersion`.
4. **Zero Browser Storage:** `/analytics` holds fetched analytics data in React component state only (never `localStorage`, `sessionStorage`, or `IndexedDB`).

---

## 6. Architecture & API Design

### 6.1 Persistence Decision: Zero New Migrations
**No new database tables or Alembic migrations are required for Phase 16 MVP** (`0008_code_library` remains Alembic head). All required data already exists in `learning_events`, `derived_evidence`, `learning_profiles`, `concept_mastery_records`, `skill_dimension_profiles`, `recurring_mistake_records`, `profile_snapshots`, and curriculum tables.

### 6.2 Service & Router Boundaries
Existing `/api/profile/*` and `/api/learning-events` endpoints are insufficient on their own because `/api/learning-events` does not scope by active student or return aggregated time-series, and `/api/profile/*` does not join curriculum topic/concept titles, language-separated skill summaries, or windowed activity/trend deltas.

- **New Read-Only Service:** `backend/app/services/analytics_service.py`
  - `get_learning_analytics_overview(db, *, student_id, window="30d", language_slug=None, now=None) -> LearningAnalyticsResponse`
- **New Strict Schemas:** `backend/app/schemas/analytics.py` (`ConfigDict(extra="forbid")`)
- **New Read-Only Router:** `backend/app/api/analytics.py` registered in `backend/app/main.py`:
  - `GET /api/analytics/overview`
    - Query params: `window: Literal["7d", "30d", "90d", "all"] = "30d"`, `language_slug: Literal["conceptual", "python", "cpp"] | None = None`
    - Auth/Scope: `_require_student(db)` (`404 STUDENT_NOT_FOUND` if missing).
    - Returns `LearningAnalyticsResponse`:
      - `generated_at`, `window`, `language_filter`
      - `summary`: `overall_progress_pct`, `topics_completed`, `topics_total`, `concepts_mastered`, `concepts_total`, `confidence_level`, `theoretical_score`, `practical_score`, `theoretical_practical_gap`
      - `activity`: `total_events`, `assessed_attempts`, `neutral_revisions`, `hints_requested`, `series[]` (`bucket_label`, `assessed_passed`, `assessed_failed`, `neutral_revision`, `hints`)
      - `language_breakdown`: separated `conceptual`, `python`, `cpp` blocks (`assessed_concepts_count`, `mastered_count`, `developing_or_novice_count`, `unresolved_mistakes_count`, `dimensions[]`)
      - `mastery_distribution`: counts for `mastered`, `proficient`, `developing`, `novice`, `insufficient_evidence`, `unassessed`
      - `strengths[]` and `improvement_areas[]` (bounded to top `5` each, with concept/dimension title, language scope, score, and evidence count)
      - `mistakes`: `unresolved_count`, `resolved_count`, `top_unresolved[]` (bounded to `10`)
      - `trends`: `trend_status` (`"available" | "insufficient_history"`), `snapshot_count`, `delta_overall_pct`, `delta_mastered_count`, `delta_theoretical`, `delta_practical`, `snapshots[]` (bounded to `50`)

### 6.3 AI Boundaries
- **Deterministic Only for MVP:** All metrics, trends, and labels in Phase 16 MVP are 100% deterministic. No AI call is required to view `/analytics`.
- **Optional Future AI Interpretation:** If added later, it must be an explicit user-triggered action (`is_canonical=false`, local `OllamaProvider` only, deterministic fallback, zero cloud fallback) and must never alter calculated metrics.

---

## 7. Frontend Design (`/analytics`)

Replace the placeholder shell for `/analytics` in `frontend/src/App.tsx` with `frontend/src/components/AnalyticsPage.tsx` and `frontend/src/analyticsHelpers.ts`:

1. **Controls & Filters:**
   - Time window selector (`7 days`, `30 days`, `90 days`, `All time`).
   - Language scope filter (`All Scopes`, `Conceptual`, `Python 3.12`, `C++20`).
   - Explicit **Refresh** button (read-only fetch).
2. **Structured Sections (with Clear Explanations):**
   - **Overview & Theory-vs-Practice Card:** Overall curriculum topic completion, mastered concepts, theoretical vs. practical comparison bar with explicit `confidence_level` caveat.
   - **Separated Language Skill Panels:** Side-by-side **Conceptual**, **Python 3.12**, and **C++20** cards showing per-language skill dimensions, concept counts, and unresolved mistakes—never merged.
   - **Activity Over Time (Accessible Table/Bar Visualization):** Semantic HTML table + CSS-width horizontal/stacked bars with `aria-label`s distinguishing *Assessed Attempts* from *Neutral Revisions & Hints*.
   - **Mastery Distribution & Trends:** Breakdown across mastery states + longitudinal `ProfileSnapshot` table/deltas (explicitly displaying `"Insufficient history"` when `< 2` snapshots exist).
   - **Strengths, Improvement Areas & Recurring Mistakes:** Actionable lists with direct navigation links to `/revision` or `/topics` where helpful.
3. **States:** Uses `StatusState` for `loading`, `empty` (cold-start student with zero events), `error` + `Retry`, and `offline` states.

---

## 8. Performance, Correctness & Testing Strategy

### 8.1 Performance & Bounded Queries
- Aggregate `LearningEvent` activity in Python over bounded window queries selecting only needed columns (`id`, `event_type`, `outcome_status`, `language_slug`, `occurred_at`)—never loading `details_json` or `metadata_json`.
- Cap returned lists (`snapshots <= 50`, `strengths <= 5`, `improvement_areas <= 5`, `top_unresolved <= 10`).

### 8.2 Testing & Acceptance Criteria
- **Backend Service Tests (`test_analytics_service.py`):**
  - Cold-start / zero-event empty state (null ratios, zero fabricated mastery).
  - Double-counting prevention (1 `LearningEvent` with multiple `DerivedEvidence` rows counts as 1 activity event).
  - Activity-as-mastery safeguard (`revision.activity.completed` increments `neutral_revisions`, never `assessed_attempts` or mastery).
  - Strict conceptual / Python / C++ separation and theoretical-vs-practical split.
  - Window boundaries (`7d`, `30d`, `90d`, `all`) with injected `now`.
  - Trend suppression (`insufficient_history` when `< 2` snapshots) vs. valid delta calculation.
  - Contradictory/sparse evidence handling and active-student isolation.
  - Read-only guarantee (zero `LearningEvent` or `LearningProfile` writes).
- **Backend API Tests (`test_analytics_api.py`):**
  - `GET /api/analytics/overview` `200`/`404`/`422` contracts, `_require_student` check, invalid `window`/`language_slug` rejection, sanitized errors, and privacy audit (no raw code/chat text in response).
- **Frontend Tests (`shell.test.ts` + `npm run build`):**
  - Pure formatting helpers for windows, trends, theory/practice gaps, and empty/insufficient-evidence labels; typed `fetchLearningAnalyticsOverview` client tests; clean `tsc -b && vite build`.

---

## 9. Bounded Phase 16 Task Breakdown

| Task ID | Title | Key Deliverables |
|---|---|---|
| `P16-T01` | Design Learning Analytics architecture | `docs/LEARNING_ANALYTICS_DESIGN.md`, `FEATURE_STATUS.md`, `IMPLEMENTATION_LOG.md` |
| `P16-T02` | Implement Learning Analytics backend service | `schemas/analytics.py`, `services/analytics_service.py`, `test_analytics_service.py` |
| `P16-T03` | Implement Learning Analytics API | `api/analytics.py`, router registration in `main.py`, `test_analytics_api.py` |
| `P16-T04` | Implement Learning Analytics frontend | `AnalyticsPage.tsx`, `analyticsHelpers.ts`, `client.ts`, `/analytics` wiring in `App.tsx` & `routes.ts`, `shell.test.ts` |
| `P16-T05` | Final verification & Phase 16 exit gate | Full backend/frontend/build regression, privacy & migration audit, Phase 16 closure |
