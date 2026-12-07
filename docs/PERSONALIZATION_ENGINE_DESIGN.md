# Study Buddy — Personalization Engine Design

**Document ID:** `docs/PERSONALIZATION_ENGINE_DESIGN.md`  
**Task:** `P09-T01` — Inspect Existing Learning Profile and Design the Personalization Engine  
**Status:** **Design Proposal (Implementation Not Started)**  
**Date:** `2026-12-07`  

---

## 1. Architecture & Responsibilities

The **Personalization Engine** is a backend-owned domain service (`backend/app/services/personalization_engine.py`) that consumes the persistent Learning Profile, Curriculum graph, Student Settings, and recent Learning Events to produce **deterministic, explainable, actionable recommendations** for the local student.

### Core Boundaries
- **Backend-Owned:** The frontend (`Dashboard`, `TopicsPage`, `TutorPage`, etc.) never computes recommendations or mastery scores; it consumes `/api/recommendations/*` and submits explicit user actions (`accept`, `dismiss`, `defer`, `complete`).
- **Read-Only Consumer of Profile & Curriculum:** The engine never mutates `LearningEvent`, `DerivedEvidence`, `ConceptMasteryRecord`, `SkillDimensionProfile`, or `TopicCompletion` directly.
- **Deterministic Core + Optional AI Explanation:** All ranking, prerequisite gating, difficulty selection, and priority ordering are 100% deterministic. Local AI (`OllamaProvider`) may optionally generate natural-language coaching/explanation text *after* the deterministic decision is made, and the engine must operate fully when local AI is unavailable.

---

## 2. Inputs & Outputs

### Inputs
1. **Persistent Learning Profile** (`LearningProfile`, `ConceptMasteryRecord`, `SkillDimensionProfile`, `RecurringMistakeRecord`):
   - `overall_progress_pct`, `theoretical_score`, `practical_score`, `confidence_level` (`low` | `medium` | `high`).
   - Per-concept, per-language (`cpp`, `python`, or `None` for language-neutral) `mastery_state` (`insufficient_evidence`, `novice`, `developing`, `proficient`, `mastered`), `mastery_score`, `confidence_score`, `evidence_count`.
   - Active `RecurringMistakeRecord`s.
2. **Curriculum Graph** (`Subject`, `ProgrammingLanguage`, `Topic`, `Subtopic`, `Concept`, `TopicConcept`, `LearningObjective`, `TopicPrerequisite`, `TopicCompletion`):
   - `mandatory` vs. `advisory` prerequisites.
   - `difficulty_level` (`beginner`, `intermediate`, `advanced`) and `sort_order`.
3. **Student Preferences & Goals** (`StudentSettings`):
   - `preferred_language` (`python` | `cpp`), `preferred_difficulty`, `preferred_explanation_style`.
   - Optional explicit learning goals (if added in future/settings).
4. **Recommendation History** (`RecommendationRecord` — new):
   - Recently `dismissed`, `deferred`, `accepted`, or `completed` recommendations to prevent repetitive surfacing.

### Outputs
A ranked list of `Recommendation` objects, each containing:
- `id`, `category`, `target_type` (`topic` | `concept` | `activity` | `revision`), `target_id` / `target_slug`, `language_slug` (nullable).
- `recommended_difficulty` (`beginner` | `intermediate` | `advanced`), `activity_type` (e.g., `lecture`, `mcq`, `code_tracing`, `coding_lab`, `debugging`, `revision`).
- `priority_score` (deterministic float) & `rule_id` / `rule_version` (e.g., `v1`).
- `reason_summary` (deterministic template) + `evidence_refs` (references to `ConceptMasteryRecord`, `SkillDimensionProfile`, `RecurringMistakeRecord`, or `TopicPrerequisite`).
- `ai_explanation` (optional, nullable, generated only when requested and AI is available).
- `status` (`active` | `accepted` | `dismissed` | `deferred` | `completed` | `expired`).

---

## 3. Personalization Responsibilities & Categories

| Category | Responsibility | Primary Signals |
|---|---|---|
| **1. Prerequisite & Gap Remediation** | Unblock or repair weak foundational concepts/topics before advancing. | `RecurringMistakeRecord`, `mastery_state in ('novice', 'developing')` on prerequisite topics. |
| **2. Next Topic / Concept Progression** | Recommend the next eligible topic/concept in the student's `preferred_language` (or language-neutral). | Uncompleted `Topic`s with all `mandatory` prerequisites satisfied, ordered by `sort_order` & `preferred_difficulty`. |
| **3. Revision & Practice Priority** | Surface spaced/targeted revision for stale or borderline concepts. | `updated_at` staleness, `confidence_score < 0.50`, or `mastery_state == 'developing'`. |
| **4. Theory vs. Practice Balancing** | Rebalance when `theoretical_score` and `practical_score` diverge significantly (e.g., `|theory - practical| >= 0.25`). | `LearningProfile.theoretical_score` vs. `practical_score`. |
| **5. Difficulty Adjustment** | Step difficulty up (`beginner` → `intermediate` → `advanced`) or down based on recent mastery & confidence. | `ConceptMasteryRecord.mastery_score` + `confidence_score` + `StudentSettings.preferred_difficulty`. |
| **6. Language-Specific Separation** | Never mix `cpp` and `python` practical skill evidence (`code_construction`, `code_execution`, `debugging_correction`, `syntax_knowledge`). | `language_slug` scoping on `SkillDimensionProfile` and `ConceptMasteryRecord`. |

---

## 4. Decision & Safety Rules

### Deterministic Priority Ordering (Rule Set `v1`)
1. **Safety & Prerequisite Gate (Hard Filter):** Never recommend a `Topic` whose `mandatory` `TopicPrerequisite`s are not satisfied (unless the user explicitly browses it in free exploration).
2. **Anti-Repetition Filter:** Exclude items `dismissed` within the cooldown window (e.g., 7 days), `deferred` until their `deferred_until` timestamp, or `completed` unless triggered by a new `RecurringMistakeRecord` or staleness threshold.
3. **Priority Tiers:**
   - **Tier 1 (High):** Active `RecurringMistakeRecord`s or `novice` mastery on a prerequisite of an in-progress topic.
   - **Tier 2 (Medium-High):** Theory/practice imbalance remediation (e.g., high theory + low practical → `coding_lab` / `debugging` activity).
   - **Tier 3 (Medium):** Next eligible `Topic` in `preferred_language` matching `preferred_difficulty` (or adjusted difficulty).
   - **Tier 4 (Low-Medium):** Revision of stale `developing`/`proficient` concepts.

### Cold-Start & Low-Confidence Handling
- **Cold Start (`evidence_count == 0` or `confidence_level == 'low'`):**
  - Do not claim mastery or fabricate weaknesses.
  - Recommend the first `beginner` topic in `StudentSettings.preferred_language` (and/or foundational language-neutral concepts) with `mandatory` prerequisites satisfied.
  - Label reason transparently: *"Starting point based on your preferred language (Python/C++) and beginner difficulty setting."*
- **Insufficient / Stale / Contradictory Evidence:**
  - If `confidence_score < 0.40`, recommend a low-stakes diagnostic activity (`mcq` or `code_tracing`) rather than jumping difficulty.
  - If theoretical and practical scores contradict, explicitly surface the gap and recommend the weaker modality.

### AI Boundaries
- Local AI **must never**: bypass `mandatory` prerequisites, invent or modify `mastery_score` / `confidence_score`, or overwrite `DerivedEvidence` / `LearningEvent`.
- Local AI **may only**: optionally rephrase `reason_summary` into a friendly coaching note when `OllamaProvider` is online. If offline/busy/cancelled, the deterministic `reason_summary` is returned immediately.

---

## 5. Data Model & API Proposal

### Persistence Strategy
Persist recommendations in a dedicated `recommendations` table so they are auditable, reproducible (`rule_version`), and support user lifecycle actions (`accepted`, `dismissed`, `deferred`, `completed`, `expired`) without duplicating profile or curriculum data.

#### Proposed `Recommendation` Table (`recommendations`)
- `id` (UUID PK)
- `student_id` (FK → `students.id`, `ON DELETE RESTRICT`)
- `category` (String(32))
- `target_type` (String(32): `topic` | `concept` | `activity` | `revision`)
- `target_id` (String(36), nullable)
- `target_slug` (String(120))
- `language_slug` (String(32), nullable)
- `activity_type` (String(32))
- `recommended_difficulty` (String(32))
- `priority_score` (Float)
- `rule_id` (String(64))
- `rule_version` (String(32), default `"v1"`)
- `reason_summary` (Text)
- `evidence_refs_json` (Text, JSON array of `{type, id, label}`)
- `status` (String(16): `active` | `accepted` | `dismissed` | `deferred` | `completed` | `expired`)
- `deferred_until` (DateTime(timezone=True), nullable)
- `created_at`, `updated_at` (DateTime(timezone=True))

### Lifecycle & Refresh
- **Refresh Triggers:** On-demand via `POST /api/recommendations/refresh`, or automatically when `LearningProfile` is recomputed after new `LearningEvent`s / `TopicCompletion`s.
- **Expiration:** Superseded `active` recommendations are marked `expired` when a refresh produces a new set, while `accepted`/`dismissed`/`deferred`/`completed` records are preserved for auditability and anti-repetition.

### Proposed API Contracts (`/api/recommendations`)
- `GET /api/recommendations` — List `active` recommendations for the active student (ordered by `priority_score` desc, with optional `category` / `language_slug` filters).
- `POST /api/recommendations/refresh` — Re-evaluate rules against current `LearningProfile`, `StudentSettings`, and Curriculum; persist and return updated active recommendations.
- `POST /api/recommendations/{id}/action` — Body: `{ "action": "accept" | "dismiss" | "defer" | "complete", "defer_hours"?: int }`. Updates status and `deferred_until`.
- `POST /api/recommendations/{id}/explain` — Optional endpoint to request an AI-generated coaching explanation for a specific recommendation (falls back gracefully if AI is unavailable).

---

## 6. Privacy, Explainability & Testing Strategy

- **Privacy:** Recommendations are stored locally in SQLite; no external network calls. `evidence_refs_json` stores only IDs and non-sensitive labels.
- **Explainability:** Every recommendation includes `rule_id`, `rule_version`, `reason_summary`, and `evidence_refs` so the UI can show *"Why this was recommended"*.
- **Testing Strategy (for `P09-T02+`):**
  - Unit tests for cold-start, prerequisite gating, C++/Python separation, theory/practice imbalance, anti-repetition cooldowns, and deterministic ordering.
  - Integration tests for `/api/recommendations/*` lifecycle (`refresh` → `accept`/`dismiss`/`defer`/`complete`) and AI-offline fallback.

---

## 7. Open Design Decisions
1. **Automatic vs. Explicit Refresh:** Should `POST /api/learning-events` trigger recommendation refresh synchronously post-commit, or should `/api/recommendations` lazily refresh when `LearningProfile.last_derived_at > latest_recommendation.created_at`? *(Leaning: lazy refresh on `GET /api/recommendations` + explicit `POST /api/recommendations/refresh` to keep event recording fast.)*
2. **Deferral Default Window:** Default `defer_hours` when a student defers a recommendation (e.g., `24` hours vs. `72` hours).
3. **Explicit Learning Goals:** Whether `StudentSettings` needs an optional `learning_goal` field in Phase 9 or if `preferred_language` + `preferred_difficulty` + `TopicCompletion` suffice for MVP.
