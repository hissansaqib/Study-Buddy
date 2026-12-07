# Study Buddy — Persistent Learning Profile Design

**Document ID:** `docs/LEARNING_PROFILE_DESIGN.md`  
**Task:** `P08-T01` — Inspect and Design the Persistent Learning Profile  
**Status:** **Design Approved for Phase 8 Planning (Not Yet Implemented)**  
**Date:** `2026-12-07`  

---

## 1. Purpose & Architectural Alignment

This document defines the **Persistent Learning Profile** system for Study Buddy. It builds directly on:
- **Student & Settings (`P02-T02`, `P02-T03`):** `Student` and `StudentSettings` (`backend/app/models/student.py`).
- **Curriculum & Concept Map (`P03-T10`–`P03-T12`):** `Subject`, `ProgrammingLanguage`, `Topic`, `Subtopic`, `Concept`, `TopicConcept`, `LearningObjective`, `TopicCompletion` (`backend/app/models/curriculum.py`).
- **Immutable Learning Events (`P04-T01`–`P04-T10`):** `LearningEvent` (`backend/app/models/learning_event.py`), `CANONICAL_EVENT_TYPES`, `EvidenceOrigin`, 8 skill dimensions, and the `DerivedEvidence` / `LearningProfile` separation (`docs/LEARNING_EVENT_CONTRACT.md` §§10–11).
- **Local AI Context (`P05-T05`, `P06-T02`):** `assemble_ai_context()` (`backend/app/services/ai_context.py`).

**Core Invariants:**
1. **Source-Event Immutability:** `learning_events` rows are append-only and never mutated or deleted by profile derivation.
2. **Explainability:** Every profile conclusion (mastery state, strength, weakness, recurring mistake, confidence) must trace back to supporting `DerivedEvidence` records and `source_event_id`s.
3. **No Unsupported Claims:** Insufficient or low-confidence evidence must surface as `insufficient_evidence` rather than fabricated mastery.
4. **Local-Only Privacy:** All derivation runs locally in the backend; no cloud AI, and no raw temporary-chat transcripts.

---

## 2. Existing Evidence Sources

The profile consumes **only** persisted `LearningEvent` records (10 canonical types) and `TopicCompletion` records:

| Source Module / Origin | Canonical Event Types | Primary Evidence Contribution |
|---|---|---|
| Assessment Center (`direct_attempt`) | `assessment.mcq.attempted`, `assessment.conceptual.attempted`, `assessment.output_prediction.attempted`, `assessment.code_tracing.attempted` | High-signal theoretical understanding, syntax knowledge, code tracing |
| Coding Lab (`execution_result`, `direct_attempt`) | `coding.execution.attempted`, `coding.debugging.attempted` | High-signal practical coding ability (`code_construction`, `code_execution`, `debugging_correction`) |
| AI Tutor & Revision (`direct_attempt`, `approved_chat_signal`) | `tutor.hint.requested`, `revision.activity.completed`, `tutor.permanent_chat.signal_approved`, `tutor.temporary_chat.signal_approved` | Hint reliance (`independent_performance`), revision retention, and user-approved conceptual/syntax signals |
| Curriculum (`TopicCompletion`) | `topic_completions` table | Explicit user-marked topic completion (contributes to overall curriculum progress, **not** concept mastery on its own) |

---

## 3. Profile Dimensions & Curriculum Relationships

The persistent profile tracks **8 core dimensions** per student:

1. **Overall Learning Progress:**
   - Curriculum completion (`completed_topics / total_topics` per language) combined with active concept coverage (`concepts_with_evidence / total_concepts`).
2. **Concept Mastery (`concept_mastery_records`):**
   - Tracks mastery state per `(student_id, concept_id)` (and optionally `language_slug` for language-specific views):
     `insufficient_evidence` | `novice` | `developing` | `proficient` | `mastered`.
   - Linked to `Concept` (`concepts.id`), `TopicConcept`, and `LearningObjective`s.
3. **Skill Dimensions (`skill_dimension_profiles`):**
   - Tracks the 8 canonical dimensions from `LEARNING_EVENT_CONTRACT.md` §10.1:
     - **Theoretical Understanding:** `conceptual_understanding` (language-neutral), `syntax_knowledge` (language-specific), `code_tracing` (language-specific).
     - **Practical Coding Ability:** `code_construction`, `code_execution`, `debugging_correction` (all strictly language-specific).
     - **Cross-Cutting:** `problem_solving` (context-dependent), `independent_performance` (hint reliance).
   - **Language Boundary:** Only `conceptual_understanding` and language-neutral `problem_solving` aggregate across C++ and Python for a shared `concept_id`.
4. **Strengths & Weaknesses:**
   - Derived from `concept_mastery_records` and `skill_dimension_profiles` where evidence count and confidence meet minimum thresholds (`min_events >= 3`, `confidence >= 0.5`).
5. **Recurring Mistakes (`recurring_mistake_records`):**
   - Aggregates repeated failure patterns (e.g., `misconception_tag`, `error_category`, `syntax_gap`) across `coding.execution.attempted`, `coding.debugging.attempted`, and `assessment.*` events, tracking `occurrence_count`, `last_seen_at`, and `resolved_at` (cleared when subsequent deterministic successes occur).
6. **Confidence & Evidence Reliability:**
   - Each profile node carries `confidence_score` (`0.0`–`1.0`), `confidence_level` (`low` | `medium` | `high`), and `evidence_count`.
7. **Progress Over Time (`profile_snapshots`):**
   - Periodic or milestone snapshots (e.g., daily/weekly or on-demand) storing overall progress, mastered concept count, and skill dimension averages to support trend visualization without mutating historical facts.

---

## 4. Evidence Reliability, Weighting & Conflict Rules

Not all events are equally reliable. Derivation applies explicit **origin & evaluation weights**:

| Evidence Origin / Evaluation Method | Base Weight | Rationale |
|---|---|---|
| `execution_result` / `deterministic` (e.g., compiler/test pass, MCQ/output match) | `1.0` | Objective, reproducible verification |
| `direct_attempt` with `ai` evaluation (e.g., open-ended conceptual answer) | `0.7` | Useful signal, but subject to LLM interpretation |
| `approved_chat_signal` (`tutor.permanent_chat.signal_approved`, `tutor.temporary_chat.signal_approved`) | `0.5` | User-approved qualitative signal; cannot alone prove mastery |
| `tutor.hint.requested` (`solution_revealed=True`) | Negative / Cap | Caps `independent_performance` and prevents `mastered` promotion for that attempt |
| `pending` / `unknown` / `unavailable` outcomes | `0.0` | Contributes **no** positive mastery signal |

### Handling Repeated, Contradictory, Outdated & Low-Confidence Evidence
- **Repeated Evidence:** Diminishing marginal gain for identical repeated tasks; mastery requires **diverse** evidence (e.g., both theoretical and practical/tracing where applicable) rather than repeating one easy MCQ.
- **Contradictory Evidence:** Recent deterministic evidence outweighs older conflicting signals; high contradiction lowers `confidence_score` and holds mastery at `developing` until stabilized.
- **Outdated Evidence (Recency Decay):** Events older than 30/90 days gradually decay in weight so stale mastery does not mask recent regressions, while remaining preserved in `learning_events`.
- **Low-Confidence / Insufficient Evidence:** Fewer than 3 weighted events (or `confidence_score < 0.35`) yields `insufficient_evidence` rather than `novice` or `mastered`.

---

## 5. Explainable Derivation Rules

Every derived conclusion is produced by a deterministic, versioned **Derivation Engine** (`rule_version = "v1"`):
1. **Step 1 — Event-to-Evidence (`DerivedEvidence`):** Each new `LearningEvent` is normalized into `0..N` `DerivedEvidence` rows with `source_event_id`, `skill_dimension`, `classification` (`demonstrated_strength`, `recurring_misconception`, `syntax_gap`, `hint_dependent`, `neutral_practice`), `weight`, `confidence_status`, `rule_version`, and `explanation_text`.
2. **Step 2 — Evidence-to-Profile:** Active (non-superseded) `DerivedEvidence` rows are aggregated into `LearningProfile`, `ConceptMasteryRecord`, `SkillDimensionProfile`, and `RecurringMistakeRecord`.
3. **Traceability:** Every API response for mastery, strengths, weaknesses, or mistakes includes `supporting_evidence_ids` and `source_event_ids` so the UI and student can inspect *why* the system reached that conclusion.
4. **Reprocessing:** Upgrading `rule_version` marks prior `DerivedEvidence` as `superseded_by_evidence_id` and recomputes projections without touching `learning_events`.

---

## 6. Privacy & Student-Ownership Boundaries

- **Local-First & Inspectable:** All profile tables live in local SQLite (`study_buddy.db`) and are included in `backup_service.py` snapshots.
- **Zero Transcript Leakage:** Temporary chat transcripts are never stored; only user-approved `tutor.temporary_chat.signal_approved` events may contribute.
- **Student Control:** The student can view all supporting evidence, trigger a full profile recomputation (`POST /api/profile/recompute`), or reset derived profile projections without deleting raw `learning_events`.

---

## 7. Persistence Strategy, Migration & API Contracts

### 7.1 Proposed SQLite Tables (Migration `0006_learning_profile`)
- `derived_evidence`: `id`, `source_event_id` (FK `learning_events.id` RESTRICT), `student_id` (FK `students.id`), `concept_id` (nullable FK), `topic_id` (nullable FK), `language_slug`, `skill_dimension`, `classification`, `weight`, `confidence_status`, `rule_version`, `superseded_by_evidence_id` (nullable), `explanation_text`, `created_at`.
- `learning_profiles`: `id`, `student_id` (unique FK `students.id`), `overall_progress_pct`, `theoretical_score`, `practical_score`, `confidence_level`, `last_derived_at`, `rule_version`.
- `concept_mastery_records`: `id`, `student_id`, `concept_id` (FK `concepts.id`), `language_slug` (nullable for language-neutral), `mastery_state`, `confidence_score`, `evidence_count`, `supporting_event_ids_json`, `updated_at`.
- `skill_dimension_profiles`: `id`, `student_id`, `skill_dimension`, `language_slug` (nullable), `score`, `confidence_score`, `evidence_count`, `updated_at`.
- `recurring_mistake_records`: `id`, `student_id`, `concept_id` (nullable), `language_slug` (nullable), `mistake_key`, `description`, `occurrence_count`, `first_seen_at`, `last_seen_at`, `resolved_at` (nullable), `supporting_event_ids_json`.
- `profile_snapshots`: `id`, `student_id`, `snapshot_date`, `overall_progress_pct`, `mastered_concepts_count`, `theoretical_score`, `practical_score`, `created_at`.

### 7.2 Proposed API Contracts (`/api/profile/*`)
- `GET /api/profile`: Returns overall `LearningProfile`, top strengths/weaknesses, theoretical vs. practical summary, and skill dimensions.
- `GET /api/profile/concepts`: Paginated/filtered list of `ConceptMasteryRecord`s (filterable by `language_slug`, `mastery_state`).
- `GET /api/profile/concepts/{concept_id}`: Detailed mastery breakdown + `supporting_evidence` and `source_event_ids`.
- `GET /api/profile/mistakes`: Active and resolved `RecurringMistakeRecord`s with supporting events.
- `GET /api/profile/history`: Time-series `ProfileSnapshot`s for progress over time.
- `POST /api/profile/recompute`: Re-runs deterministic derivation from `learning_events` and returns updated summary.

### 7.3 Validation & Test Requirements
- **Unit Tests:** Weighting rules, language-boundary isolation (C++ vs. Python), contradiction/decay handling, `insufficient_evidence` thresholds, and explainability traceability.
- **Integration Tests:** Migration `0006_learning_profile` upgrade/downgrade, `learning_events` → `derived_evidence` → `learning_profiles` pipeline, idempotent recomputation, and `/api/profile/*` endpoints.

---

## 8. Unresolved Decisions & Bounded Phase 8 Sequence

### Unresolved Decisions
1. **Derivation Trigger Mode:** Synchronous post-commit hook on `POST /api/learning-events` vs. lazy/on-demand derivation on `GET /api/profile` (recommend synchronous lightweight derivation for single-user local SQLite, with `POST /api/profile/recompute` fallback).
2. **Snapshot Cadence:** Daily automatic snapshot on first activity of the day vs. explicit snapshot on assessment/coding milestones.

### Bounded Phase 8 Implementation Sequence
- **`P08-T02`:** Implement SQLite models, `0006_learning_profile` migration, and deterministic derivation engine + unit tests.
- **`P08-T03`:** Implement `/api/profile/*` backend endpoints + integration tests.
- **`P08-T04`:** Implement Learning Profile frontend page (`ProfilePage.tsx`) and Dashboard summary integration.
- **`P08-T05`:** Phase 8 integration verification and exit gate.
