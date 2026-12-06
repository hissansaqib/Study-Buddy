# Study Buddy — Common Learning Event & Attempt Contract (`P04-T01`)

**Status:** Approved Contract (Pre-Implementation)  
**Scope:** Common event/attempt envelope, initial event taxonomy, skill-dimension semantics, idempotency, timestamps, and privacy boundaries for Phase 4+.

---

## 1. Common Event & Attempt Envelope

### 1.1 Required Fields
| Field | Type | Description |
|---|---|---|
| `event_id` | UUID (`String(36)`) | Immutable primary identifier generated at creation |
| `student_id` | UUID (`String(36)`) | Local student identity (`students.id`) |
| `event_type` | `String(64)` | Stable taxonomy identifier (Section 2) |
| `schema_version` | `Integer` | Contract schema version (initially `1`) |
| `idempotency_key` | `String(128)` | Caller-supplied key unique per `(student_id, idempotency_key)` |
| `occurred_at` | UTC ISO-8601 | When the learning activity actually occurred |
| `recorded_at` | UTC ISO-8601 | Server-assigned UTC timestamp when persisted |
| `source_module` | `String(64)` | Originating module (e.g., `assessments`, `coding_lab`, `tutor`, `revision`) |
| `evidence_origin` | `String(32)` | `direct_attempt` \| `execution_result` \| `approved_chat_signal` \| `system_derived` |

### 1.2 Optional & Conditionally Required Fields
- **Curriculum References:** `subject_id`, `topic_id`, `subtopic_id`, `concept_id`, `learning_objective_id`, `language_slug` (`cpp` \| `python` \| `null`).
- **Content Traceability:** `content_item_id`, `content_version_id` (required whenever the event is tied to a specific question, demonstration, or lecture version).
- **Correlation & Outcome:** `session_id` / `attempt_group_id`, `outcome_status` (`submitted` \| `passed` \| `failed` \| `partial` \| `skipped` \| `revealed` \| `unknown`).
- **Typed Payload:** `details` (bounded JSON object specific to `event_type`).
- **Metadata:** `metadata` (bounded small JSON object; max 4 KB, no raw transcripts or secrets).

### 1.3 Immutable Facts vs. Derived Interpretations
- **Immutable Attempt Facts:** `event_id`, `student_id`, `event_type`, `occurred_at`, `content_version_id`, `outcome_status`, and submitted `details` are immutable once recorded.
- **Derived Interpretations:** Mastery estimates, skill-dimension scores, and recurring-mistake classifications are computed *from* events in downstream analytics and never mutate the raw event record.

---

## 2. Initial Event Taxonomy

1. `assessment.mcq.attempted` — Theoretical MCQ submission and selected option(s).
2. `assessment.conceptual.attempted` — Conceptual question response.
3. `assessment.output_prediction.attempted` — Predicted program output vs. expected output.
4. `assessment.code_tracing.attempted` — Step-by-step dry-run / trace submission.
5. `coding.execution.attempted` — Out-of-process code compile/run outcome (exit status, test pass/fail summary).
6. `coding.debugging.attempted` — Code correction or debugging attempt.
7. `tutor.hint.requested` — Progressive hint requested/revealed (tracks hint level and independence).
8. `revision.activity.completed` — Revision card, summary review, or quick-check activity.
9. `tutor.permanent_chat.signal_approved` — Approved educational signal extracted from a permanent topic conversation.
10. `tutor.temporary_chat.signal_approved` — Approved, minimized educational signal extracted from temporary chat (never stores raw messages).

---

## 3. Evidence & Skill-Dimension Semantics

- Events may reference `concept_id` (language-neutral), `topic_id` + `language_slug` (language-specific), `learning_objective_id`, and `content_version_id` independently.
- **Preserved Distinctions:** Conceptual understanding, language-specific syntax knowledge, code construction, code tracing, code execution/debugging, problem-solving/reasoning, and hint reliance/independence remain separate dimensions.
- **No Single Mastery Score:** One successful attempt never proves mastery; missing, uncertain, or conflicting evidence is represented explicitly (`outcome_status = unknown` or conflicting events) rather than collapsed.

---

## 4. Identity, Idempotency & Time Rules

- **Idempotency:** Unique constraint on `(student_id, idempotency_key)`.
  - Re-submitting the exact same payload with the same key returns the existing `event_id` (idempotent no-op).
  - Re-using the same `idempotency_key` with a different payload/hash is rejected with a conflict error (`409`).
- **Timestamps:** All timestamps are UTC (`timezone=True`). `occurred_at` (client/module) may differ from `recorded_at` (server) for delayed or retried submissions; ordering by `occurred_at` is preserved.
- **Schema Versioning:** `schema_version = 1`; additive optional fields remain backward-compatible, while breaking changes increment `schema_version`.

---

## 5. Privacy & Data-Minimization Boundaries

- **Temporary Chat:** Never persist temporary-chat transcripts or raw messages; only explicitly approved, minimized educational signals (`tutor.temporary_chat.signal_approved`) may be recorded.
- **No Secrets or Bloat:** Never store credentials, API keys, or unrelated personal data. Reference existing code/content records by ID rather than copying full source files or large stdout/stderr blobs into `metadata`.
