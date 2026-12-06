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

---

## 6. Typed Event Payloads (`P04-T02`)

Every `details` object is bounded (max 16 KB) and strictly typed by `event_type`:

1. **`assessment.mcq.attempted`**
   - *Required:* `question_item_id`, `content_version_id`, `selected_option_ids` (`list[str]`), `evaluation_status` (`correct` \| `incorrect` \| `unknown`), `attempt_number` (`int >= 1`).
   - *Optional:* `is_correct` (`bool`), `evaluator_type` (`deterministic`).
2. **`assessment.conceptual.attempted`**
   - *Required:* `question_item_id`, `content_version_id`, `answer_summary` (bounded text <= 1000 chars), `evaluation_status` (`correct` \| `incorrect` \| `partial` \| `pending` \| `unknown`), `evaluator_type` (`deterministic` \| `ai` \| `human`).
   - *Optional:* `evaluator_model` (if `ai`), `rubric_version_id`, `confidence` (`float` 0–1).
3. **`assessment.output_prediction.attempted`**
   - *Required:* `content_item_id`, `content_version_id`, `language_slug`, `predicted_output_summary` (<= 512 chars), `evaluation_status` (`correct` \| `incorrect` \| `unknown`), `evaluator_type` (`deterministic`).
4. **`assessment.code_tracing.attempted`**
   - *Required:* `content_item_id`, `content_version_id`, `language_slug`, `checkpoint_results` (`list[{step: int, passed: bool}]`, max 50 items), `evaluation_status` (`passed` \| `partial` \| `failed` \| `unknown`).
5. **`coding.execution.attempted`**
   - *Required:* `language_slug`, `execution_env` (e.g. `sandbox_cpp`, `sandbox_python`), `execution_status` (`compiled_ok` \| `compile_error` \| `runtime_error` \| `timeout` \| `passed_tests` \| `failed_tests`), `exit_code` (`int | null`).
   - *Optional:* `code_asset_id` (reference, not full source), `stdout_summary` (<= 512 chars), `stderr_summary` (<= 512 chars), `tests_passed` (`int`), `tests_total` (`int`).
6. **`coding.debugging.attempted`**
   - *Required:* `original_event_id` (UUID of prior failed/error event), `error_category` (`syntax` \| `logic` \| `runtime` \| `type` \| `memory` \| `other`), `correction_category` (`syntax_fix` \| `logic_fix` \| `bounds_fix` \| `type_fix` \| `other`), `succeeded` (`bool`).
   - *Rule:* Always appends a new event; never overwrites `original_event_id`.
7. **`tutor.hint.requested`**
   - *Required:* `target_event_or_item_id`, `hint_stage` (`int >= 1`), `action` (`requested` \| `revealed`), `solution_revealed` (`bool`).
   - *Privacy:* Do not store full hint prose in `details`.
8. **`revision.activity.completed`**
   - *Required:* `revision_mode` (`flashcard` \| `summary_review` \| `quick_check` \| `mistake_review` \| `mixed`), `topic_ids` (`list[str]`), `concept_ids` (`list[str]`), `completed` (`bool`).
   - *Optional:* `score_summary` (`{correct: int, total: int}`).
9. **`tutor.permanent_chat.signal_approved`**
   - *Required:* `conversation_id`, `approval_status` (`approved`), `signal_category` (`misconception` \| `conceptual_gap` \| `syntax_error` \| `mastery_signal`), `signal_summary` (<= 500 chars).
   - *Optional:* `topic_id`, `concept_id`, `learning_objective_id`. (Never duplicates full transcript.)
10. **`tutor.temporary_chat.signal_approved`**
    - *Required:* `approval_status` (`approved`), `approval_timestamp` (UTC), `signal_category`, `signal_summary` (<= 300 chars, minimized).
    - *Optional:* `topic_id`, `concept_id`, `learning_objective_id`.
    - *Privacy:* **Rejected** if `approval_status != "approved"`; never stores raw messages, `conversation_id`, or recoverable transcript fragments.

---

## 7. Shared Validation & Evaluation Semantics (`P04-T02`)

- **Fact vs. Evaluation vs. AI Interpretation:** Submitted payloads (`selected_option_ids`, `answer_summary`, `predicted_output_summary`) are immutable student facts. `deterministic` evaluations (MCQ, output match, compiler/test exit code) are authoritative for that check. `ai` evaluations must record `evaluator_model` and never overwrite deterministic facts or masquerade as ground truth.
- **Outcome & Uncertainty:** `pending` (awaiting evaluation), `unknown` / `unavailable` (ungradable or evaluator offline) are explicit states—never silently converted to `correct` or `incorrect`.
- **Rejection Rules:** Malformed schemas, missing required fields, oversized `details` (> 16 KB), invalid `content_version_id` / `original_event_id` references, or unapproved temporary-chat signals are rejected before persistence.

---

## 8. Event Identity, Idempotency, Schema Versioning & Timestamp Rules (`P04-T03`)

### 8.1 Event Identity
- **Format & Authority:** `event_id` is a globally unique UUIDv4 (`String(36)`), generated by the **trusted backend** on initial persistence (matching `new_uuid()`).
- **Retry Stability:** On idempotent retry, the backend returns the original `event_id` rather than minting a new one.
- **Correlation:** `session_id` / `attempt_group_id` correlate events within a session; `original_event_id` (in `coding.debugging.attempted`) or `target_event_or_item_id` (in `tutor.hint.requested`) link related events.

### 8.2 Idempotency
- **Scope & Uniqueness:** Enforced by `UniqueConstraint("student_id", "idempotency_key")` across all event types for that student.
- **Canonical Payload Comparison:** Equivalence is computed via a SHA-256 hash of canonical JSON (`json.dumps(..., sort_keys=True)`) over `(event_type, schema_version, occurred_at_utc, details)`, excluding server-assigned `event_id` and `recorded_at`.
- **Replay vs. Conflict:**
  - Identical key + identical payload hash → return existing `event_id` (idempotent no-op, `200`).
  - Identical key + different payload hash → reject with `409 Conflict`.
- **Concurrency:** Concurrent identical requests race on the DB unique constraint; the loser catches `IntegrityError`, rolls back, and re-reads the winning row to return its `event_id` (or `409` if payload hash differs).
- **Retention:** Idempotency keys are stored on the event row itself and retained for the lifetime of the event.

### 8.3 Schema Versioning
- `schema_version` (integer, initially `1`) versions the contract structure (envelope + typed `details`).
- **Backward Compatibility & Immutability:** Stored historical events are **immutable**; additive optional fields do not bump `schema_version`, while breaking changes increment `schema_version` and are handled via read-time adapters rather than mutating historical rows. Unsupported `schema_version` values are rejected at ingestion (`422`).

### 8.4 Timestamp Semantics & Ordering
- **Storage & Authority:** Both `occurred_at` and `recorded_at` are stored as UTC (`DateTime(timezone=True)`). `recorded_at` is always server-assigned; `occurred_at` is caller-supplied (defaulting to `recorded_at` if omitted).
- **Validation & Delayed Events:** `occurred_at` may precede `recorded_at` for delayed/offline retries (so `occurred_at` order may differ from `recorded_at` order). Future `occurred_at` (> 5 minutes ahead of server UTC) or implausibly old timestamps (before `2024-01-01T00:00:00Z`) are rejected (`422`).
- **Tie-Breaking & Display:** Deterministic ordering uses `(occurred_at ASC, recorded_at ASC, event_id ASC)`. The UI converts stored UTC timestamps to the user's local timezone at display time only.

---

## 9. Evidence-to-Curriculum References (`P04-T04`)

### 9.1 Reference Types & Integrity
- **Required:** `student_id` (`students.id`), `source_module`.
- **Conditionally Required:** `content_item_id` + `content_version_id` (required for content-backed assessments, demonstrations, and revision items).
- **Optional:** `subject_id`, `topic_id`, `subtopic_id`, `concept_id`, `learning_objective_id`, `language_slug`, `session_id`, `original_event_id` (all nullable FKs with `ON DELETE RESTRICT` where FK-backed).
- **Historical Immutability:** References on a recorded event are immutable facts. Archiving a `Topic`/`Concept` or superseding a `ContentVersion` never rewrites or deletes historical events.

### 9.2 Valid & Invalid Reference Combinations
- **Valid:**
  - Language-specific `topic_id` + matching `language_slug`.
  - Language-neutral `topic_id` (`language_id IS NULL`) + `language_slug IS NULL` (or explicit `language_slug` when practicing a neutral concept in a chosen language).
  - Language-specific implementation evidence linked to a shared `concept_id` (without transferring mastery to other languages).
  - `topic_id` without `subtopic_id`.
  - Approved chat signal (`tutor.permanent_chat.signal_approved` / `tutor.temporary_chat.signal_approved`) without `content_version_id`.
- **Rejected (`422`):**
  - `topic_id` whose `language_id` disagrees with `language_slug`.
  - `subtopic_id` belonging to a different `topic_id`.
  - `learning_objective_id` belonging to a different `topic_id`.
  - `content_version_id` belonging to a different `content_item_id`.
  - Cross-language references implying mastery transfer.

### 9.3 Evidence Attribution Boundaries
- Direct source (`source_module`), curriculum context (`topic_id`, `concept_id`, `learning_objective_id`), and downstream profile projections remain distinct.
- An event provides evidence only for the explicitly referenced `concept_id` / `learning_objective_id`—never automatically fan-out-attributed to every concept mapped to a topic.

---

## 10. Skill Dimensions & Evidence Attribution (`P04-T05`)

### 10.1 Skill-Dimension Taxonomy
| Stable ID | Dimension | Scope | Measures | Does Not Measure |
|---|---|---|---|---|
| `conceptual_understanding` | Conceptual Understanding | Language-neutral | Grasp of programming ideas/models | Language syntax or compiler details |
| `syntax_knowledge` | Syntax Knowledge | Language-specific | Valid language constructs & rules | Problem-solving or runtime debugging |
| `code_construction` | Code Construction | Language-specific | Writing working code from requirements | Pure recall without coding |
| `code_tracing` | Code Tracing | Language-specific | Predicting state/output step-by-step | Writing new programs from scratch |
| `code_execution` | Code Execution | Language-specific | Compiling/running & interpreting runtime behavior | Conceptual transfer across languages |
| `debugging_correction` | Debugging & Correction | Language-specific | Diagnosing & fixing errors in code | Initial greenfield design |
| `problem_solving` | Problem Solving & Reasoning | Context-dependent | Decomposition, logic, edge-case reasoning | Language-specific syntax |
| `independent_performance` | Independent Performance & Hint Reliance | Context-dependent | Solving without hints/solution reveal | Domain correctness alone |

### 10.2 Event-to-Dimension Attribution (All 10 Event Types)
- `assessment.mcq.attempted` → Primary: `conceptual_understanding` or `syntax_knowledge` (per objective); Secondary: `problem_solving`.
- `assessment.conceptual.attempted` → Primary: `conceptual_understanding`; Secondary: `problem_solving`.
- `assessment.output_prediction.attempted` → Primary: `code_tracing`; Secondary: `syntax_knowledge`, `conceptual_understanding`.
- `assessment.code_tracing.attempted` → Primary: `code_tracing`; Secondary: `problem_solving`.
- `coding.execution.attempted` → Primary: `code_execution`, `code_construction`; Secondary: `syntax_knowledge`.
- `coding.debugging.attempted` → Primary: `debugging_correction`; Secondary: `code_execution`, `problem_solving`.
- `tutor.hint.requested` → Primary: `independent_performance` (negative/reliance signal when `solution_revealed=True` or high `hint_stage`).
- `revision.activity.completed` → Primary: `conceptual_understanding` or `syntax_knowledge` (per scope); Secondary: `independent_performance`.
- `tutor.permanent_chat.signal_approved` → Primary: `conceptual_understanding` or `syntax_knowledge` (per `signal_category`).
- `tutor.temporary_chat.signal_approved` → Primary: `conceptual_understanding` or `syntax_knowledge` (per `signal_category`, minimized).

### 10.3 Language-Boundary Rules
- Only `conceptual_understanding` (and language-neutral `problem_solving`) may aggregate across C++ and Python events for a shared `concept_id`.
- `syntax_knowledge`, `code_construction`, `code_tracing`, `code_execution`, and `debugging_correction` are **strictly language-specific**; automatic cross-language mastery transfer is prohibited.
- Unmapped language-specific topics contribute to their `topic_id` + `language_slug` without fabricating a shared `concept_id`.

### 10.4 Evidence Quality & Confidence Boundaries
- **Evaluation Method:** `deterministic` results carry higher confidence than `ai` interpretations; `pending` / `unknown` / `unavailable` outcomes contribute **no** positive mastery signal.
- **Hint & Attempt Context:** Solution reveal (`solution_revealed=True`) or repeated failed attempts cap positive attribution for `independent_performance`.
- **No Mastery Formulas:** One successful attempt never proves mastery; raw events remain immutable facts separate from downstream profile projections.

---

## 11. Immutable Source Events vs. Derived Evidence & Profile Projections (`P04-T06`)

### 11.1 Immutable Source-Event Boundaries
- **Permanent Immutable Facts:** `event_id`, `student_id`, `event_type`, `schema_version`, `idempotency_key`, `occurred_at`, `recorded_at`, `source_module`, `evidence_origin`, curriculum/content-version references, submitted `details`, and original evaluation/provenance fields are **never** overwritten after persistence.
- **Correction Policy:** Corrections or reevaluations create a new linked record referencing the original `event_id` rather than mutating the original row.

### 11.2 Derived Evidence Records
- One source event may produce `0`, `1`, or `N` **DerivedEvidence** records (distinct from raw source events).
- Conceptual fields: `evidence_id`, `source_event_id`, `student_id`, curriculum references, `skill_dimension`, `classification` (e.g., `demonstrated_strength`, `recurring_misconception`, `syntax_gap`, `hint_dependent`), `confidence_status`, `derivation_method`, `rule_or_model_version`, `created_at`, `superseded_by_evidence_id` (nullable), and `explanation_provenance`.

### 11.3 Student Profile Projections
- **LearningProfile** projections aggregate active (non-superseded) `DerivedEvidence` into explainable views of strengths, areas needing improvement, conceptual vs. language-specific abilities, recurring mistakes, hint reliance, and insufficient-evidence states—without defining numerical mastery formulas.
- Every projection conclusion must trace back to its supporting `DerivedEvidence` and `source_event_id`s.

### 11.4 Reprocessing, Correction & Consistency Boundaries
- **Atomicity & Separation:** Source-event persistence commits atomically first; derivation runs subsequently/asynchronously. A derivation failure never rolls back or destroys a recorded source event.
- **Idempotency & Versioning:** Reprocessing a source event under a new `rule_or_model_version` creates new `DerivedEvidence` records and marks prior records as superseded (`superseded_by_evidence_id`) without duplicating source events or destroying historical auditability.
- **Pending / Failed States:** Consumers distinguish recorded source events from `pending` or `failed` derivation states.

---

## 12. Central Learning Event Recording & Query Service (`P04-T07`)

### 12.1 Service vs. Repository vs. API Boundaries
- **Central Event Service (`learning_event_service`):** Orchestrates envelope validation, `schema_version` check, typed `details` + size/privacy validation, student/curriculum/content reference validation, canonical SHA-256 payload hashing, idempotency resolution, and transaction coordination (`transaction_scope(db)`).
- **Repository (`learning_event_repo`):** Persistence-only SQLAlchemy queries (insert, lookup by `(student_id, idempotency_key)` or `event_id`, filtered/paginated reads).
- **API Layer:** Maps service results/errors to HTTP status codes without exposing raw SQL, stack traces, or private chat content.

### 12.2 Recording Workflow
1. Validate envelope & `schema_version` (`unsupported_schema` → `422`).
2. Validate typed `details`, size bounds (`<= 16 KB`), and temporary-chat approval (`invalid_payload` → `422`).
3. Validate `student_id` (`unauthorized_student` / `404`) and curriculum/content references (`invalid_reference` → `422`).
4. Compute canonical SHA-256 payload hash.
5. Inside `transaction_scope(db)`, check `(student_id, idempotency_key)`:
   - Not found → insert immutable row → return `created` (`201`).
   - Found + matching hash → return existing `event_id` → `replayed` (`200`).
   - Found + mismatched hash → raise `conflict` (`409`).
   - Concurrent `IntegrityError` → rollback, re-read winning row, return `replayed` (`200`) or `conflict` (`409`).
6. Unexpected DB error → rollback and raise sanitized `persistence_failure` (`500`).
7. Derived-evidence processing runs **after** source-event commit, never coupled to source persistence.

### 12.3 Query & Retrieval Interfaces
- **Student Isolation:** Every query is scoped to `student_id` (single local student identity).
- **Filters:** `event_type`, `source_module`, `topic_id`, `subtopic_id`, `concept_id`, `language_slug`, `learning_objective_id`, `content_item_id`, `content_version_id`, `session_id`, `occurred_from`/`occurred_to`. Archived curriculum references remain queryable.
- **Ordering & Pagination:** Deterministic `(occurred_at DESC, recorded_at DESC, event_id DESC)` with bounded `limit` (default `50`, max `200`) and cursor/offset pagination.

---

## 13. Transaction Boundaries, Concurrency & Retry Semantics (`P04-T08`)

### 13.1 Source-Event Transaction Boundaries
- **Ownership:** `get_db()` manages session lifecycle (yield, rollback on unhandled exception, close); `transaction_scope(db)` owns the atomic commit/rollback boundary for each logical write.
- **Atomicity:** Validation runs before persistence; the immutable event row is inserted and committed once. Partial source events are never allowed, and results are returned only after commit succeeds.

### 13.2 Concurrent Submission & `IntegrityError` Resolution
- **Race Handling:** On `IntegrityError`, roll back the failed transaction and perform a fresh lookup by `(student_id, idempotency_key)` (or `event_id`):
  - Stored row exists with **matching** canonical SHA-256 payload hash → return `replayed` (`200`).
  - Stored row exists with **different** payload hash → return `conflict` (`409`).
  - Never blindly treat `IntegrityError` as a replay without verifying the stored payload hash.
- **SQLite Contention:** `PRAGMA busy_timeout=5000` handles short lock contention; persistent `OperationalError` / lock timeouts roll back and surface `persistence_failure` (`500`).

### 13.3 Retry Semantics
- **Retryable:** Transient DB lock/busy (`500`/`503`) and network timeouts — callers **must** reuse the exact same `idempotency_key` (and payload) with bounded exponential backoff (e.g., max 3 retries).
- **Non-Retryable:** `invalid_payload`, `invalid_reference`, `unsupported_schema` (`422`), `conflict` (`409`), `unauthorized_student` (`404`) — require caller correction.

### 13.4 Derived-Evidence Consistency & Recovery
- **Independent States:** Derivation begins only after source-event commit and tracks `pending` → `processing` → `completed` | `failed`.
- **Retry-Safe (Not Exactly-Once):** Derived writes use unique constraints on `(source_event_id, skill_dimension, rule_or_model_version)` so retries or restarts with `pending`/`failed` work never duplicate derived records.
- **Crash & Backup Recovery:** Process crash before commit leaves no source event; crash after commit leaves the source event intact for idempotent retry or pending-derivation pickup on restart. Backup/restore preserves both source events and derived records via `VACUUM INTO` snapshot consistency.

---

## 14. Privacy, Data Classification, Minimization & Retention (`P04-T09`)

### 14.1 Data Classification
- **Permitted:** Operational IDs (`event_id`, `student_id`, `idempotency_key`), curriculum/content-version references, bounded attempt facts (`details` <= 16 KB), evaluation provenance, derived interpretations, and bounded allowlisted `metadata` (<= 4 KB).
- **Prohibited:** Raw temporary-chat transcripts/messages, credentials/API keys/tokens, unrelated personal info, and unrestricted source-code or stdout/stderr dumps.

### 14.2 Temporary-Chat Privacy
- Temporary-chat transcripts and raw messages are **never** persisted in events, `metadata`, logs, or backups.
- Only explicitly approved, minimized signals (`tutor.temporary_chat.signal_approved` with `approval_status == "approved"` and `approval_timestamp`) may be recorded, without `conversation_id` or recoverable transcript fragments.

### 14.3 Code, Output, Logs & Exports
- **Code & Execution:** Reference `code_asset_id` rather than duplicating full source files; `stdout_summary` / `stderr_summary` are bounded to 512 chars and stripped of host paths/secrets where feasible (noting automated secret detection is best-effort, not exhaustive).
- **Logs & Diagnostics:** Logs may include `event_id`, `event_type`, `outcome_status`, and sanitized error codes—never `details` prose, `metadata`, or raw SQL/stack traces.
- **Backups:** `VACUUM INTO` backups include source events and derived evidence (preserving references/provenance) while excluding temporary-chat data.

### 14.4 Retention & Deletion (Open Policy Decisions)
- Historical events and idempotency keys are retained by default to preserve learning-history integrity; any student-requested deletion policy (and its cascade/recalculation of derived evidence and interaction with offline backups) requires explicit owner approval before implementation.
