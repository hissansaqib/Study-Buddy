# Study Buddy — Personalization Engine Design

**Document ID:** `docs/PERSONALIZATION_ENGINE_DESIGN.md`  
**Tasks:** `P09-T01` (Initial Design), `P09-T02` (Finalized Design)  
**Status:** **Finalized Design — Ready for Implementation (`P09-T03+`)**  
**Date:** `2026-12-07`  

---

## 1. Architecture & Responsibilities

The **Personalization Engine** is a backend-owned domain service (`backend/app/services/personalization_engine.py`) that consumes the persistent Learning Profile, Curriculum graph, Student Settings, and recent Learning Events to produce **deterministic, explainable, actionable recommendations** for the local student.

### Core Boundaries
- **Backend-Owned:** The frontend (`Dashboard`, `TopicsPage`, `TutorPage`, etc.) never computes recommendations or mastery scores; it consumes `/api/recommendations/*` and submits explicit user actions (`accept`, `dismiss`, `defer`, `complete`).
- **Read-Only Consumer of Profile & Curriculum:** The engine never mutates `LearningEvent`, `DerivedEvidence`, `ConceptMasteryRecord`, `SkillDimensionProfile`, or `TopicCompletion` directly.
- **Deterministic Core + Optional AI Explanation:** All ranking, prerequisite gating, difficulty selection, and priority ordering are 100% deterministic. Local AI (`OllamaProvider`) may optionally generate natural-language coaching/explanation text *after* the deterministic decision is made, and the engine operates fully when local AI is unavailable.

---

## 2. Resolved Design Decisions (`P09-T02`)

### 2.1 Recommendation Refresh Timing
- **Decision:** **Lazy refresh on `GET /api/recommendations` + explicit `POST /api/recommendations/refresh`** (no synchronous refresh inside `POST /api/learning-events`).
- **Comparison & Rationale:**
  - Synchronous post-commit refresh after every learning event would add unnecessary write/query latency to event recording and could fail independently of event persistence.
  - Lazy refresh checks whether `LearningProfile.last_derived_at` (or `StudentSettings.updated_at` / latest `TopicCompletion.completed_at`) is newer than the latest `Recommendation.created_at` for the active student, or if no active recommendations exist. If stale, `GET /api/recommendations` runs `refresh_recommendations()` within `transaction_scope(db)` before returning.
  - **Failure Recovery:** If a refresh fails, the transaction rolls back cleanly, existing active recommendations (if any) remain intact, and the API returns a sanitized error without corrupting profile or event data.

### 2.2 Default Deferral Window
- **Decision:** **24 hours** default (`defer_hours = 24`, configurable per request in `1..168` hours).
- **Rationale:** 24 hours is long enough to keep a deferred item out of the student's current study session/day without hiding it for too long.
- **Re-eligibility & Non-Reset:**
  - A `deferred` recommendation stores `deferred_until = utc_now() + timedelta(hours=defer_hours)`.
  - During `refresh_recommendations()`, any `deferred` record with `deferred_until > utc_now()` suppresses re-generating the same `(target_type, target_slug, language_slug, activity_type)` key.
  - Once `deferred_until <= utc_now()`, the `deferred` record is marked `expired` and the target becomes eligible again.
  - Repeated refreshes **never** reset or extend `deferred_until` on an existing `deferred` record.

### 2.3 Explicit Learning Goals
- **Decision:** **No new `learning_goal` field in `StudentSettings` for Phase 9 MVP.**
- **Rationale:** `StudentSettings` already provides `preferred_language` (`python` | `cpp`), `preferred_difficulty` (`beginner` | `intermediate` | `advanced`), and `preferred_explanation_style`, and `TopicCompletion` tracks completed topics. Adding a free-text or enum `learning_goal` now would require an unnecessary `student_settings` schema migration. The engine uses `preferred_language`, `preferred_difficulty`, and `TopicCompletion` directly.

---

## 3. Inputs & Outputs

### Inputs
1. **Persistent Learning Profile** (`LearningProfile`, `ConceptMasteryRecord`, `SkillDimensionProfile`, `RecurringMistakeRecord`):
   - `overall_progress_pct`, `theoretical_score`, `practical_score`, `confidence_level` (`low` | `medium` | `high`).
   - Per-concept, per-language (`cpp`, `python`, or `None` for language-neutral) `mastery_state` (`insufficient_evidence`, `novice`, `developing`, `proficient`, `mastered`), `mastery_score`, `confidence_score`, `evidence_count`.
   - Active `RecurringMistakeRecord`s.
2. **Curriculum Graph** (`Subject`, `ProgrammingLanguage`, `Topic`, `Subtopic`, `Concept`, `TopicConcept`, `LearningObjective`, `TopicPrerequisite`, `TopicCompletion`):
   - `mandatory` vs. `advisory` prerequisites.
   - `difficulty_level` (`beginner`, `intermediate`, `advanced`) and `sort_order`.
3. **Student Preferences** (`StudentSettings`):
   - `preferred_language` (`python` | `cpp`), `preferred_difficulty`, `preferred_explanation_style`.
4. **Recommendation History** (`Recommendation`):
   - `dismissed` (7-day cooldown), `deferred` (until `deferred_until`), `accepted`, `completed`.

### Outputs
A ranked list of `Recommendation` objects (default cap: top `5` active recommendations) with:
- `id`, `category`, `target_type` (`topic` | `concept` | `activity` | `revision`), `target_id` (nullable), `target_slug`, `language_slug` (nullable).
- `recommended_difficulty` (`beginner` | `intermediate` | `advanced`), `activity_type` (`lecture` | `mcq` | `code_tracing` | `coding_lab` | `debugging` | `revision`).
- `priority_score` (float), `rule_id`, `rule_version` (`"v1"`).
- `reason_summary` (deterministic), `evidence_refs_json` (JSON list of `{type, id, label}`).
- `status` (`active` | `accepted` | `dismissed` | `deferred` | `completed` | `expired`), `deferred_until`, `created_at`, `updated_at`.

---

## 4. Finalized Recommendation Rules (`v1`)

### 4.1 Deterministic Rule Ordering & Tie-Breaking
1. **Prerequisite Gate (Hard Filter):** Exclude any `Topic` with an uncompleted `mandatory` `TopicPrerequisite`.
2. **Deduplication & Cooldown Filter:**
   - Deduplicate candidates by `(target_type, target_slug, language_slug, activity_type)` keeping the highest `priority_score`.
   - Exclude candidates matching an existing `dismissed` record created within the last **7 days**, or a `deferred` record with `deferred_until > utc_now()`.
3. **Priority Tiers:**
   - **Tier 1 (`0.90–1.00`):** Active `RecurringMistakeRecord`s (`debugging` / `revision`) or `novice` mastery on a prerequisite concept.
   - **Tier 2 (`0.70–0.89`):** Theory/practice imbalance (`|theoretical_score - practical_score| >= 0.25` with `confidence_level != 'low'`). If `theoretical_score > practical_score`, recommend `coding_lab` or `debugging`; if `practical_score > theoretical_score`, recommend `lecture` or `mcq`.
   - **Tier 3 (`0.50–0.69`):** Next eligible `Topic` in `preferred_language` (or language-neutral) matching `preferred_difficulty` (or adjusted difficulty).
   - **Tier 4 (`0.30–0.49`):** Revision of stale (`updated_at` > 14 days) `developing`/`proficient` concepts or low-confidence (`confidence_score < 0.40`) diagnostics (`mcq` / `code_tracing`).
4. **Deterministic Tie-Breaking:** Sort by `(-priority_score, tier_rank, topic_sort_order, target_slug, activity_type)`.

### 4.2 Difficulty Adjustment Boundaries
- **Step Up:** Only if `mastery_score >= 0.80` AND `confidence_score >= 0.60` on the relevant concept/topic, step up one level (`beginner` → `intermediate` → `advanced`).
- **Step Down:** If `mastery_score < 0.45` AND `evidence_count >= 2`, step down one level (`advanced` → `intermediate` → `beginner`).
- **Default / Low Confidence:** Use `StudentSettings.preferred_difficulty`. Never jump more than one level per recommendation.

### 4.3 Language-Specific Separation
- Practical skill dimensions (`code_construction`, `code_execution`, `debugging_correction`, `syntax_knowledge`) and language-scoped `ConceptMasteryRecord`s are strictly filtered by `language_slug` (`cpp` vs. `python`). C++ practical evidence never influences Python practical recommendations and vice versa.

### 4.4 Cold-Start & Insufficient-Confidence Behavior
- **Cold Start (`evidence_count == 0`):** Recommend the first `beginner` topic in `StudentSettings.preferred_language` (with all `mandatory` prerequisites satisfied) as a `lecture` or `mcq` activity, with `reason_summary`: *"Starting point based on your preferred language and beginner difficulty setting."*
- **Low Confidence (`confidence_score < 0.40`):** Recommend low-stakes diagnostic activities (`mcq` or `code_tracing`) rather than advancing difficulty.

### 4.5 Lifecycle Transitions
- `active` → `accepted` | `dismissed` | `deferred` | `completed` | `expired`
- `deferred` → `expired` (automatically on refresh once `deferred_until <= utc_now()`)
- `active` → `expired` (when superseded by a refresh)
- `accepted` → `completed` | `dismissed` | `expired`
- `dismissed`, `completed`, `expired` are terminal for that record instance.

---

## 5. Finalized Data Model & API Contracts

### 5.1 `Recommendation` Model (`recommendations` table, Alembic `0007_recommendations`)
- `id`: `String(36)` PK (UUID)
- `student_id`: `String(36)` FK → `students.id` (`ON DELETE RESTRICT`), indexed
- `category`: `String(32)` (`remediation` | `progression` | `balance` | `revision` | `cold_start`)
- `target_type`: `String(32)` (`topic` | `concept` | `activity` | `revision`)
- `target_id`: `String(36)` nullable
- `target_slug`: `String(120)`
- `language_slug`: `String(32)` nullable
- `activity_type`: `String(32)`
- `recommended_difficulty`: `String(32)`
- `priority_score`: `Float`
- `rule_id`: `String(64)`
- `rule_version`: `String(32)` default `"v1"`
- `reason_summary`: `Text`
- `evidence_refs_json`: `Text` default `"[]"`
- `status`: `String(16)` default `"active"` (`CheckConstraint` on allowed statuses)
- `deferred_until`: `DateTime(timezone=True)` nullable
- `created_at`, `updated_at`: `DateTime(timezone=True)`

### 5.2 API Contracts (`/api/recommendations`)
All endpoints require an active local student (`_require_student(db)` → 404 `STUDENT_NOT_FOUND` if missing).
- `GET /api/recommendations?category=&language_slug=` → Returns `{ student_id, rule_version, refreshed_at, items: RecommendationResponse[] }`. Performs lazy refresh if stale.
- `POST /api/recommendations/refresh` → Forces deterministic recomputation in `transaction_scope(db)` and returns the same response shape.
- `POST /api/recommendations/{id}/action` → Body `{ action: "accept" | "dismiss" | "defer" | "complete", defer_hours?: int (1..168, default 24) }`. Returns updated `RecommendationResponse`. Returns 404 if not found or owned by another student; 409 if invalid state transition.
- `POST /api/recommendations/{id}/explain` → Optional AI coaching note. Returns `{ id, explanation, source: "ai" | "deterministic_fallback" }`.

### 5.3 Concurrency, Privacy & AI Boundary
- **Concurrency:** Single-writer SQLite `transaction_scope(db)` for refresh and action updates.
- **Privacy:** Local-only; `evidence_refs_json` stores only IDs and non-sensitive labels.
- **AI Boundary:** `explain` never alters `priority_score`, `mastery_score`, or `status`, and falls back immediately to `reason_summary` when `OllamaProvider` is offline/busy/cancelled.

---

## 6. Testing & Acceptance Criteria (`P09-T03+`)
- **Unit Tests:** Cold-start, mandatory prerequisite gating, C++/Python practical separation, theory/practice imbalance, difficulty step-up/step-down bounds, 7-day dismissal cooldown, 24h deferral non-reset, deterministic tie-breaking.
- **Integration Tests:** `GET /api/recommendations` lazy refresh, `POST /api/recommendations/refresh`, `POST /api/recommendations/{id}/action` lifecycle & 409 invalid transitions, `POST /api/recommendations/{id}/explain` with mocked AI online and offline fallback.

## 7. Remaining Risks
- **Curriculum Depth:** If seeded topics lack `mandatory` prerequisites or `Concept` links, progression relies primarily on `Topic.sort_order` and `difficulty_level`.
- **AI Latency:** `/explain` shares the single-slot `AIAdmissionController`; UI must treat it as optional and non-blocking.
