# Study Buddy — Persistent Learning Profile Design

**Document ID:** `docs/LEARNING_PROFILE_DESIGN.md`  
**Task:** `P08-T01` / `P08-T02` — Inspect, Design, and Finalize the Persistent Learning Profile  
**Status:** **Design Finalized (`P08-T02`) — Ready for Implementation (`P08-T03`)**  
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
3. **No Unsupported Claims:** Insufficient or low-confidence evidence must surface as `insufficient_evidence` rather than fabricated mastery. No AI-generated mastery scores without traceable evidence.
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

## 3. Derivation Timing & Transaction Boundaries (Finalized)

1. **Independent Source-Event Commit:** `record_learning_event()` (`backend/app/services/learning_event_service.py`) validates and commits the `LearningEvent` inside its own `transaction_scope(db)` first.
2. **Post-Commit Derivation Trigger:** Immediately after the source-event transaction commits, if `outcome == "created"`, the service triggers `derive_for_event(db, event_id)` in a **separate** `transaction_scope(db)`.
3. **Failure Isolation:** If `derive_for_event()` raises an exception, it is caught, logged (without sensitive payloads), and recorded as `derivation_status = "failed"` (with `derivation_error` summary) on the profile/derivation state—**never** rolling back or invalidating the committed `LearningEvent`.
4. **Duplicate / Replayed Events:** When `record_learning_event()` returns `outcome == "replayed"` (matching `idempotency_key` + `payload_hash`), derivation is **not** re-triggered. Additionally, `derived_evidence` enforces uniqueness on `(source_event_id, rule_version, skill_dimension, classification)` so duplicate submissions never double-count evidence.
5. **Safe Retry & Recomputation:** Any `pending` or `failed` derivations can be retried safely via `POST /api/profile/recompute` or a background/startup catch-up pass.

---

## 4. Profile Dimensions, Mastery vs. Confidence & Ability Separation

### 4.1 Mastery vs. Confidence
- **Mastery (`mastery_state` & `mastery_score`):** Estimates *how well* the student has demonstrated a concept or skill (`insufficient_evidence` | `novice` | `developing` | `proficient` | `mastered`), driven by weighted success/failure outcomes.
- **Confidence (`confidence_score` `0.0`–`1.0` & `confidence_level` `low` | `medium` | `high`):** Estimates *how reliable* that mastery estimate is, driven by evidence count, origin diversity (e.g., deterministic + practical), recency, and agreement/contradiction. A student can have high mastery score on 1 easy MCQ, but `low` confidence keeps `mastery_state` at `insufficient_evidence` or `novice`.

### 4.2 Theoretical Understanding vs. Practical Coding Ability
Theoretical and practical abilities are **separately measured and never blended into a single opaque score**:
- **Theoretical Understanding (`theoretical_score`):** Aggregates `conceptual_understanding` (language-neutral), `syntax_knowledge` (language-specific), and `code_tracing` (language-specific).
- **Practical Coding Ability (`practical_score`):** Aggregates `code_construction`, `code_execution`, and `debugging_correction` (all strictly language-specific).
- **Cross-Cutting:** `problem_solving` (context-dependent) and `independent_performance` (hint reliance).
- **Language Boundary:** Only `conceptual_understanding` and language-neutral `problem_solving` may aggregate across C++ and Python for a shared `concept_id`.

### 4.3 Other Tracked Dimensions
- **Overall Learning Progress:** Curriculum completion (`completed_topics / total_topics` per language) + active concept coverage (`concepts_with_evidence / total_concepts`).
- **Strengths & Weaknesses:** Derived from `concept_mastery_records` and `skill_dimension_profiles` meeting minimum thresholds (`evidence_count >= 3`, `confidence_score >= 0.50`).
- **Recurring Mistakes (`recurring_mistake_records`):** Aggregates repeated failure patterns (`mistake_key`) across coding/assessment events, tracking `occurrence_count`, `first_seen_at`, `last_seen_at`, and `resolved_at` (cleared after consecutive deterministic successes).

---

## 5. Evidence Weighting (Initial Heuristics) & Deterministic Aggregation

> **Note:** The weights and thresholds below are **initial deterministic heuristics**, not validated psychometric probabilities. They are versioned under `rule_version = "v1"` and can be tuned and reprocessed without altering `learning_events`.

| Evidence Origin / Evaluation Method | Initial Heuristic Weight | Rationale |
|---|---|---|
| `execution_result` / `deterministic` (compiler/test pass, MCQ/output match) | `1.0` | Objective, reproducible verification |
| `direct_attempt` with `ai` evaluation (open-ended conceptual answer) | `0.7` | Useful signal, subject to LLM interpretation |
| `approved_chat_signal` (`tutor.permanent_chat.signal_approved`, `tutor.temporary_chat.signal_approved`) | `0.5` | User-approved qualitative signal; cannot alone prove mastery |
| `tutor.hint.requested` (`solution_revealed=True`) | Negative / Cap | Caps `independent_performance` and blocks `mastered` promotion for that attempt |
| `pending` / `unknown` / `unavailable` outcomes | `0.0` | Contributes **no** positive mastery signal |

### Deterministic Aggregation Rules
1. **Minimum-Evidence Requirement:** Fewer than `3` weighted events (or `confidence_score < 0.35`) yields `insufficient_evidence`.
2. **Evidence Decay / Staleness:** Events older than `30` days decay to `0.75x` weight; events older than `90` days decay to `0.50x` weight, so stale mastery does not mask recent regressions.
3. **Contradictory Evidence:** Recent deterministic failures reduce `confidence_score` and hold `mastery_state` at `developing` until consecutive deterministic successes stabilize the signal.
4. **Repeated Identical Tasks:** Diminishing marginal weight (`1 / sqrt(repeat_count)`) for identical `content_item_id` attempts; `mastered` requires diverse evidence across theoretical and/or practical dimensions where applicable.

---

## 6. Snapshot Policy (Finalized)

- **Milestone-Triggered Snapshots:** `profile_snapshots` are created **only** when meaningful profile changes occur (e.g., a concept's `mastery_state` changes, a `TopicCompletion` is recorded, or `overall_progress_pct` shifts by `>= 5%` since the last snapshot).
- **No Duplicate Snapshots:** If the computed snapshot metrics match the most recent `profile_snapshots` row for the student, no new row is inserted.
- **Historical Preservation:** Existing `profile_snapshots` rows are preserved across normal derivations; recomputation only appends if a new milestone state is reached.

---

## 7. Recomputation Idempotency & Consistency

- `POST /api/profile/recompute` runs inside a single `transaction_scope(db)` (or batched per-student transaction):
  1. Marks active `DerivedEvidence` for old `rule_version`s as `superseded_by_evidence_id` (or updates projections deterministically for the same `rule_version`).
  2. Re-evaluates all `learning_events` for the student ordered by `(occurred_at ASC, recorded_at ASC, id ASC)`.
  3. Rebuilds `learning_profiles`, `concept_mastery_records`, `skill_dimension_profiles`, and `recurring_mistake_records` deterministically.
- Running `recompute` multiple times on unchanged `learning_events` produces **identical** profile scores, states, and evidence counts.

---

## 8. Privacy, Ownership & API Contracts (Finalized)

### 8.1 Privacy & Ownership
- All profile tables reside in local SQLite (`study_buddy.db`) and are included in `backup_service.py` snapshots.
- Every endpoint scopes queries to the active local `Student` (`get_local_student(db)`); if no student exists, returns `404 Not Found` (`STUDENT_NOT_FOUND`).
- Zero raw temporary-chat transcripts are ever stored or surfaced.

### 8.2 API Contracts (`/api/profile/*`)
- `GET /api/profile`: Returns `LearningProfileResponse` (`overall_progress_pct`, `theoretical_score`, `practical_score`, `confidence_level`, `derivation_status`, `rule_version`, `last_derived_at`, `strengths`, `weaknesses`, `skill_dimensions`).
- `GET /api/profile/concepts`: Query params `language_slug`, `mastery_state`, `limit`, `offset`. Returns list of `ConceptMasteryResponse` with `supporting_event_ids`.
- `GET /api/profile/concepts/{concept_id}`: Returns `ConceptMasteryDetailResponse` including `supporting_evidence` (`DerivedEvidenceResponse[]`) and `source_event_ids`. Returns `404` if `concept_id` does not exist.
- `GET /api/profile/mistakes`: Returns active and resolved `RecurringMistakeResponse[]` with `supporting_event_ids`.
- `GET /api/profile/history`: Returns `ProfileSnapshotResponse[]` ordered chronologically.
- `POST /api/profile/recompute`: Triggers idempotent recomputation and returns updated `LearningProfileResponse`.

### 8.3 Error Handling
- Structured JSON errors (`code`, `message`, `details`, `recoverable`) matching `DEVELOPMENT_CONVENTIONS.md` §5: `404` for missing student/concept, `422` for invalid filter params, `500` sanitized internal error without raw stack traces.

---

## 9. Bounded Phase 8 Implementation Sequence

- **`P08-T03`:** Implement SQLite models, `0006_learning_profile` migration, deterministic derivation engine, post-commit hook in `learning_event_service.py`, and unit tests.
- **`P08-T04`:** Implement `/api/profile/*` backend endpoints + integration tests.
- **`P08-T05`:** Implement Learning Profile frontend page (`ProfilePage.tsx`), Dashboard summary integration, and Phase 8 exit gate verification.
