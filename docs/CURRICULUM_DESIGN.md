# Study Buddy — Curriculum Hierarchy Design (`P03-T01`)

**Status:** Approved Design (Pre-Implementation)  
**Scope:** Foundational `Subject`, `ProgrammingLanguage`, `Topic`, and `Subtopic` hierarchy for Phase 3.  
**Out of Scope for This Document:** Concept map, prerequisite graph, database tables/migrations, APIs, UI pages, and seed data (deferred to subsequent Phase 3 tasks).

---

## 1. Hierarchy & Entity Relationships

```text
Subject (1) ──< Topic (N) ──< Subtopic (M)
                  │
                  └── (0..1) ProgrammingLanguage (cpp, python, ...)
```

1. **Subject** — Broad learning discipline (e.g., `programming_fundamentals`, `data_structures`).
2. **ProgrammingLanguage** — First-class language entity (initially `cpp` and `python`; extensible without schema redesign).
3. **Topic** — Major learning unit belonging to one `Subject`, with an **optional** `language_id`:
   - `language_id IS NULL` → **language-neutral topic** (e.g., *Problem Decomposition*).
   - `language_id = <lang>` → **language-specific topic variant** (e.g., *Variables & Types (C++)*, *Variables & Types (Python)*).
4. **Subtopic** — Smaller learning unit belonging to one parent `Topic`.

---

## 2. Identity, Ordering & Uniqueness Rules

- **Stable Identity:** Every entity carries an immutable internal `id` and a stable `slug` (canonical key). Changing a human-readable `title` / `display_name` never mutates `id` or `slug`.
- **Ordering:** Each level uses an explicit integer `sort_order` scoped to its parent (`Subject` globally, `Topic` within `(subject_id, language_id)`, `Subtopic` within `topic_id`). Ordering is advisory for progression; students may explore freely.
- **Ambiguity & Duplicate Prevention:**
  - `subjects.slug` is unique.
  - `languages.slug` is unique (`cpp`, `python`).
  - `topics.slug` is unique (preventing ambiguous references across language-neutral and language-specific variants).
  - `subtopics` enforce unique `(topic_id, slug)`.

---

## 3. Illustrative Example

**Subject:** `programming_fundamentals` (*Programming Fundamentals*)
- **Topic (language-neutral, `language_id = NULL`):** `problem-decomposition` (*Problem Decomposition*)
  - Subtopic: `breaking-down-problems` (*Breaking Down Problems*)
- **Topic (C++ variant, `language_id = cpp`):** `cpp-variables-and-types` (*Variables & Types (C++)*)
  - Subtopic: `cpp-primitive-types` (*Primitive Types & Sizes*)
  - Subtopic: `cpp-const-and-auto` (*`const` and `auto`*)
- **Topic (Python variant, `language_id = python`):** `python-variables-and-types` (*Variables & Types (Python)*)
  - Subtopic: `python-dynamic-typing` (*Dynamic Typing & References*)
  - Subtopic: `python-type-hints` (*Type Hints*)

In subsequent Phase 3 tasks (`P03-T02`/`P03-T03`), both `cpp-variables-and-types` and `python-variables-and-types` will link to a shared language-neutral `Concept` (*Variables and Data Types*) while remaining distinct implementations.

---

## 4. Architectural Boundaries for Future Phase 3 Tasks

- **Shared Concepts & Cross-Language Mapping:** `Topic` and `Subtopic` are structural units; language-neutral `Concept` entities will map to them via explicit join/mapping tables rather than collapsing C++ and Python topics into one row.
- **Progression & Prerequisites:** `Topic` / `Subtopic` will support `difficulty_level` (beginner → advanced) and future prerequisite edges without locking students into a single linear path.
- **Extensibility:** Adding a new language (e.g., Rust) or subject requires inserting rows, not altering table structure.

---

## 5. Unresolved Design Decisions (Deferred to Implementation Tasks)

1. **Global vs. Parent-Scoped `Topic.slug`:** Whether `topics.slug` should be globally unique (simpler URLs/imports) or unique per `(subject_id, language_id)`.
2. **Multi-Subject Topics:** Whether a `Topic` strictly belongs to one `Subject` (`1:N`) or may appear under multiple subjects (`N:M`).
3. **Difficulty Taxonomy:** Exact enum values for `difficulty_level` (e.g., `beginner`, `intermediate`, `advanced`).
4. **Retirement Semantics:** Whether retired curriculum units use `is_active` / `archived_at` soft-archiving to preserve historical student progress.

---

## 6. Language-Neutral Concept Model (`P03-T02`)

### 6.1 Concept Definition & Identity
A **Concept** represents a stable, language-neutral programming idea or learning unit (e.g., *Variables and Data Types*, *Conditional Branching*, *Iteration / Loops*, *Pointers and Memory Addresses*).
- **Immutable Identity:** Each `Concept` has an immutable internal `id` and a stable, language-neutral `slug` (e.g., `concept-variables-and-data-types`).
- **Rename Independence:** Updating a `Concept`'s human-readable `title` or `description` never alters its `id` or `slug`.
- **Lifecycle & Archival:** Retired concepts use soft-archival (`is_active` / `archived_at`) rather than hard deletion so historical learning evidence and cross-language links remain intact.
- **Duplicate Prevention:** `concepts.slug` is globally unique; new concepts must be checked against existing canonical slugs and descriptions before creation rather than inferred from topic titles.

### 6.2 Concept-to-Hierarchy Relationships
- A `Concept` is **not** owned by a `ProgrammingLanguage`. It may optionally be grouped under a broad `Subject` for browsing, or remain cross-subject.
- **Many-to-Many (`N:M`) Mapping:** One `Concept` can link to multiple language-specific `Topic` or `Subtopic` implementations (e.g., one C++ topic and one Python topic), and a broader `Concept` may be supported by multiple topics/subtopics within the same language.

### 6.3 Cross-Language Mapping Rules & Exceptions
- **Explicit Mapping Only:** Similarly named topics in C++ and Python are **never** assumed equivalent automatically; links must be declared explicitly.
- **Shared Concept Example (`concept-variables-and-data-types`):**
  - Links to `cpp-variables-and-types` (static typing, explicit primitive sizes, `const`, `auto`) **and** `python-variables-and-types` (dynamic typing, object references, type hints).
  - Both implementations remain distinct `Topic` rows with their own subtopics and content.
- **Language-Specific Exceptions:**
  - *Single-language concept:* A concept such as `concept-manual-memory-management` may exist only in C++ (`cpp-pointers-and-memory`) with no Python implementation.
  - *Unmapped topic:* A language-specific topic (e.g., `python-list-comprehensions`) may exist without a shared cross-language concept until/unless a broader concept is defined.

### 6.4 Separation of Learning Evidence
Learning evidence is strictly separated across three dimensions:
1. **Language-neutral conceptual understanding** (e.g., understanding what a variable or scope is).
2. **Language-specific syntax knowledge** (e.g., C++ `int x = 5;` vs. Python `x = 5`).
3. **Language-specific code construction and debugging ability** (e.g., writing and debugging valid C++ or Python programs).

Mastery of a concept in Python **never** automatically grants mastery of its C++ syntax or implementation.

### 6.5 Unresolved Decisions (Deferred to Implementation)
1. **Concept-to-Subject Cardinality:** Whether `Concept` has an optional primary `subject_id` or relies purely on `Topic` links for subject grouping.
2. **Granularity:** Whether `Concept` links primarily at the `Topic` level, `Subtopic` level, or both.
3. **Concept-to-Concept Hierarchy:** Whether concepts themselves need parent/child grouping (e.g., *Control Flow* → *Loops*) in addition to prerequisites (`P03-T04`).

---

## 7. Concept-to-Curriculum Mapping Model (`P03-T03`)

### 7.1 Mapping Granularity (Resolves T02 Open Decision #2)
Concepts map **at the `Topic` level only** (`Concept ↔ Topic`).
- **Reasoning:** Mapping at both `Topic` and `Subtopic` levels introduces redundant or conflicting links without MVP benefit. `Subtopic` units inherit conceptual context from their parent `Topic`; if a subtopic requires its own independent concept mapping, it can be modeled as a `Topic`.

### 7.2 Mapping Cardinality
- **Many-to-Many (`N:M`)** between `Concept` and `Topic`:
  - One `Concept` may map to multiple `Topic` implementations (e.g., C++ and Python variants, or multiple narrower topics).
  - One `Topic` may map to multiple `Concept` records.
  - A `Topic` may remain **unmapped** (`0` concepts).
  - A `Concept` may exist **before** any `Topic` implementation is linked (`0` topics).

### 7.3 Mapping Semantics
- A mapping declares an **intentional educational relationship**, never automatic equivalence based on matching topic names.
- Different implementations may emphasize different aspects of a shared concept.
- A mapping **never** implies identical syntax, runtime behavior, or transferable language-specific skills.
- Unrelated topics must not be forced into a shared concept solely to create cross-language links.

### 7.4 Representative Examples
1. **Shared concept across C++ and Python:** `concept-variables-and-data-types` ↔ `cpp-variables-and-types` and `python-variables-and-types`.
2. **C++-only concept:** `concept-manual-memory-management` ↔ `cpp-pointers-and-memory` (no Python topic).
3. **Python-only unmapped topic:** `python-list-comprehensions` (0 concept mappings).
4. **Broader concept across multiple narrower topics:** `concept-control-flow` ↔ `cpp-conditionals`, `cpp-loops`, `python-conditionals`, `python-loops`.
5. **Topic covering multiple concepts:** `cpp-functions-and-scope` ↔ `concept-functions` and `concept-variable-scope`.

### 7.5 Integrity & Lifecycle Rules
- **No Duplicates:** `(concept_id, topic_id)` pairs must be unique.
- **Valid References:** Mappings may only reference existing `Concept` and `Topic` identities.
- **Archival & Deletion:** Archiving a `Concept` or retiring a `Topic` preserves existing mappings for historical auditability; concepts with historical educational significance must not be hard-deleted.
- **Reviewability:** Mappings are explicit, auditable records reviewed when topic scope or curriculum content changes.

### 7.6 Learning Evidence Implications
- Conceptual understanding is attributed to the shared `Concept`.
- Syntax knowledge and code construction/debugging ability remain attributed to the specific `ProgrammingLanguage` and `Topic`.
- A mapping alone **never** transfers mastery or assessment results from one language to another.

### 7.7 Status of T02 Open Decisions
- **Resolved:** *Granularity* — resolved to `Topic`-level (`Concept ↔ Topic`).
- **Still Open:** *Concept-to-Subject cardinality* (T02 #1) and *Concept-to-Concept hierarchy* (T02 #3), deferred to schema/prerequisite design.

---

## 8. Learning Objectives & Prerequisites (`P03-T04`)

### 8.1 Learning Objectives
A **LearningObjective** defines a specific, assessable outcome that a student should achieve after studying a `Topic` (distinct from structural `Topic`/`Subtopic` units, language-neutral `Concept` records, or `ContentItem` artifacts).
- **Ownership & Identity:** Each `LearningObjective` belongs to **one `Topic`** (`Topic (1) ──< LearningObjective (N)`) and has an immutable `id`, stable `slug` (e.g., `obj-cpp-declare-primitive-vars`), `title`/`description`, and `sort_order`.
- **Concept & Evidence Separation:** Each objective carries an `objective_kind` (`conceptual` | `syntax` | `coding`) and an optional `concept_id` (matching one of the parent topic's mapped concepts) so conceptual understanding, syntax knowledge, and practical coding/debugging skills can be assessed independently via future MCQs, output prediction, code tracing, and coding tasks.
- **Lifecycle:** Objectives use soft-archival (`is_active` / `archived_at`) so revising or retiring an objective never destroys historical assessment evidence.

### 8.2 Prerequisite Model
Prerequisites connect **`Topic` → `Topic`** (`topic_id` depends on `prerequisite_topic_id`), matching the `Topic`-level granularity established in `P03-T03`.
- **Mandatory vs. Advisory (`strength`):**
  - `mandatory`: part of the formal recommended sequence.
  - `advisory`: helpful background that does not block progression.
- **Cardinality & Cross-Language Rules:** A `Topic` may have `0`, `1`, or `N` prerequisites. Language-specific topics **cannot** require topics from another programming language, **except** a language-specific topic may depend on a **language-neutral** topic (`language_id IS NULL`).
- **Free Exploration:** Students may always browse and study any topic regardless of `mandatory` prerequisites; the learning path surfaces warnings/recommendations rather than hard-locking exploration.

### 8.3 Validation Rules & Cycle Detection
Curriculum validation must reject:
1. Missing/nonexistent `topic_id` or `prerequisite_topic_id`.
2. Self-referencing prerequisites (`topic_id == prerequisite_topic_id`).
3. Duplicate `(topic_id, prerequisite_topic_id)` pairs.
4. References to archived/retired topics.
5. Invalid cross-language edges (e.g., Python topic requiring a C++ topic).
6. Direct (`A → B → A`) or indirect (`A → B → C → A`) cycles, detected via directed-graph traversal (DFS 3-color cycle check or Kahn's topological sort).

Invalid prerequisite data **blocks publication/import**; draft curriculum items may exist only if explicitly marked `draft` and excluded from active browsing.

### 8.4 Representative Examples
- **No prerequisites:** `problem-decomposition` (0 prerequisites).
- **One mandatory prerequisite:** `cpp-conditionals` → `cpp-variables-and-types` (`mandatory`).
- **Multiple prerequisites:** `cpp-functions-and-scope` → `cpp-variables-and-types` (`mandatory`) and `cpp-conditionals` (`mandatory`).
- **Language-specific depending on language-neutral (advisory):** `cpp-variables-and-types` → `problem-decomposition` (`advisory`).
- **Rejected:** `cpp-loops → cpp-loops` (self-reference), `cpp-loops → cpp-conditionals → cpp-loops` (cycle), `cpp-loops → missing-topic` (missing reference).

---

## 9. Learning Levels & Curriculum Sequencing (`P03-T05`)

### 9.1 Progression Levels (Resolves P03-T01 Open Decision #3)
Topics use a three-level complexity taxonomy (`difficulty_level`):
- `beginner` — Foundational concepts and basic syntax requiring no prior language-specific experience.
- `intermediate` — Multi-concept synthesis, memory/data-structure reasoning, and structured problem solving.
- `advanced` — Complex abstractions, performance/memory trade-offs, and advanced language features.

**Rules:**
- Levels represent **expected curriculum complexity**, never student mastery.
- Level assignment is independent of programming language; language-neutral topics use the same three levels.
- Language-specific variants of a shared concept may have different levels when justified by language complexity.

### 9.2 Topic Sequencing
- `sort_order` (`P03-T01`) defines the **recommended presentation order** within `(subject_id, language_id)`. Ties are broken deterministically by `slug`; missing values sort last.
- `sort_order` is advisory presentation metadata and **never** duplicates or replaces `P03-T04` prerequisite edges. Recommended learning-path views order topics by topological prerequisite order first and `sort_order` second.

### 9.3 Free Exploration
- Students can open any topic outside `sort_order` or `difficulty_level`.
- Topics with unmet `advisory` prerequisites open without friction.
- Topics with unmet `mandatory` prerequisites remain accessible (no hard lock) but surface a clear indicator of unmet prerequisites and a direct path back to the recommended sequence.

### 9.4 Maintenance Over Time
Maintainers may reassign `difficulty_level`, update `sort_order`, or insert new topics between existing ones without changing `id`/`slug` or silently altering `P03-T04` prerequisite relationships.

### 9.5 Representative Examples
- **Beginner → Intermediate → Advanced:** `cpp-variables-and-types` (`beginner`) → `cpp-pointers-and-memory` (`intermediate`) → `cpp-templates-and-generics` (`advanced`).
- **C++ & Python variants:** `cpp-variables-and-types` (`beginner`) and `python-variables-and-types` (`beginner`).
- **Language-neutral foundation:** `problem-decomposition` (`beginner`, `language_id = NULL`).
- **Early exploration with advisory prerequisite:** `cpp-variables-and-types` can be explored immediately despite its `advisory` link to `problem-decomposition`.
- **Mandatory prerequisite on recommended path:** `cpp-functions-and-scope` (`intermediate`) appears after `cpp-variables-and-types` and `cpp-conditionals` (`mandatory` prerequisites) in the recommended path.

---

## 10. Educational Content Types (`P03-T06`)

### 10.1 Core Content Types
| Content Type | Purpose | Language Scope | Primary Curriculum Link | Payload Shape |
|---|---|---|---|---|
| **1. Lecture sections** | Structured explanations in a learning sequence | Language-neutral or language-specific | `Topic` / `Subtopic` + `LearningObjective` | Structured markdown/text |
| **2. Examples** | Illustrative examples explaining an idea | Language-neutral or language-specific | `Topic` / `Concept` / `LectureSection` | Text + optional code |
| **3. Syntax references** | Language-specific syntax rules & quick reference | Language-specific (`cpp` / `python`) | `Topic` (+ `Concept` via mapping) | Structured text + code |
| **4. Code demonstrations** | Executable/traceable code with expected output/behavior | Language-specific (`cpp` / `python`) | `Topic` / `LearningObjective` | Code + expected output + trace notes |
| **5. Summaries** | Concise recaps of key ideas | Language-neutral or language-specific | `Topic` / `Concept` | Concise markdown/bullet text |
| **6. Common mistakes** | Recurring misconceptions, errors, and corrections | Language-neutral or language-specific | `Topic` / `Concept` | Mistake + explanation + correction |
| **7. Question items** | Prompts for MCQs, conceptual, output prediction, tracing, coding | Language-neutral or language-specific | `LearningObjective` (+ `Topic` / `Concept`) | Structured prompt + answer/test spec |
| **8. Rubrics** | Evaluation criteria for open responses or coding work | Language-neutral or language-specific | `QuestionItem` | Structured criteria/weights |
| **9. Revision assets** | Reusable flashcards, cheat-sheets, and quick-review prompts | Language-neutral or language-specific | `Topic` / `Concept` / `LearningObjective` | Structured review cards/text |

### 10.2 Relationships, Ordering & Reuse
- **Hierarchy & Objective Links:** Content items attach to a `Topic` (and optionally `Subtopic`) or `Concept`, and may link to one or more `LearningObjective` records (`N:M`) so assessments and revision target measurable outcomes.
- **Cross-Language Rule:** Language-neutral content (`language_id IS NULL`) attaches to a `Concept` or language-neutral `Topic`; language-specific content (`cpp` / `python`) attaches to a language-specific `Topic` and inherits conceptual context via `Concept ↔ Topic` (`P03-T03`).
- **Ordering:** Lecture sections, examples, and demonstrations use explicit integer `sort_order` scoped to their parent `Topic` (or parent `LectureSection`).
- **Reuse:** Content items have independent `id`/`slug` identities and can be referenced across multiple topics without duplicating their identity.

### 10.3 Representative Examples
- **Language-neutral explanation:** Lecture section on `concept-variables-and-data-types` explaining named storage and value types without language syntax.
- **Syntax references:** `cpp-variables-and-types` (`int x = 5; const double pi = 3.14;`) vs. `python-variables-and-types` (`x = 5; pi: float = 3.14`).
- **Code demonstration:** C++ snippet demonstrating integer division (`5 / 2`) with expected output `2` and trace note.
- **Common mistake:** C++ uninitialized local variable (`int x;`) vs. Python `NameError` before assignment.
- **Question item:** Output-prediction question linked to `obj-cpp-declare-primitive-vars`.
- **Revision asset:** Concise summary card for `cpp-variables-and-types` covering primitive types, `const`, and `auto`.

### 10.4 MVP Alignment
All nine content types support the approved MVP modules: structured lectures & AI-assisted tutoring (lecture sections, examples, syntax references, summaries, common mistakes), coding practice & tracing (code demonstrations, rubrics), assessments (question items, rubrics), and revision (summaries, revision assets).

### 10.5 Unresolved Decisions (Deferred to `P03-T07`–`T09` / Implementation)
1. **Storage Format:** Whether content payloads are stored as normalized JSON/markdown columns in SQLite or hybrid file-backed assets under `generated_content/`.
2. **Versioning & Provenance:** Exact schema for content versioning, curated vs. AI-generated provenance, and validation states (addressed in `P03-T07`–`P03-T09`).

---

## 11. Content Identity, Versioning, Status & Provenance (`P03-T07`)

### 11.1 Content Identity
- **`ContentItem` vs. `ContentVersion`:** A `ContentItem` holds the stable logical identity (`id`, `slug`, `content_type` from the 9 types in `P03-T06`, `is_active`), while `ContentVersion` holds an immutable snapshot of the content payload.
- **Immutable Type & Slug:** `content_type` and `slug` do not change after creation; title/body edits create new versions without altering `ContentItem` identity.
- **Curriculum Links & Archival:** `Topic`, `Concept`, and `LearningObjective` associations attach to `ContentItem` so links survive version updates. Retired items use soft-archival (`is_active` / `archived_at`) so historical references remain intact.

### 11.2 Versioning
- **Sequential Versioning:** `version_number` increments sequentially (`1, 2, 3, ...`) per `ContentItem` (no branching).
- **Immutability:** Once `published`, a `ContentVersion` is immutable. Corrections or updates create a new `ContentVersion`.
- **Historical Traceability:** Assessments and learning-evidence records reference the exact `content_version_id` encountered by the student, preserving historical accuracy even after a newer version supersedes an older one.

### 11.3 Lifecycle Status
Each `ContentVersion` has one lifecycle state:
- `draft` — Work-in-progress; not eligible for canonical delivery.
- `pending_review` — Awaiting validation/review; not eligible for canonical delivery.
- `published` — Approved and eligible for canonical learning, assessment, and revision flows.
- `rejected` — Failed validation or review; never eligible for delivery.
- `superseded` — Previously `published`, replaced by a newer `published` version; retained for historical traceability only.
- `archived` — Retired from active use; retained for historical traceability only.

`ContentItem` separately tracks `is_active` and `current_published_version_id`. Unapproved (`draft`, `pending_review`, `rejected`) content never enters canonical published experiences.

### 11.4 Provenance
Every `ContentVersion` records minimal provenance:
- `source_type`: `curated` | `ai_generated` | `ai_reviewed` | `personalized` | `imported`
- `creator_type`: `human` | `ai` | `system`
- `created_at`
- `review_decision`: `not_required` | `pending` | `approved` | `rejected` (plus `reviewed_at` when reviewed)
- **Optional AI / Derivation Fields** (omitted for manual content): `model_identifier`, `derived_from_version_id`. Sensitive prompt transcripts and temporary-chat logs are **not** stored as provenance.

### 11.5 Representative Lifecycle Examples
1. **Curated update:** A lecture section is published as `v1` (`curated`); a typo fix creates `v2` (`published`), marking `v1` as `superseded`.
2. **Unapproved AI content:** An AI-generated explanation in `pending_review` (`ai_generated`) cannot be served as canonical published content.
3. **Reviewed AI content:** After human approval, that version transitions to `published` with `source_type = ai_reviewed` and `review_decision = approved`.
4. **Personalized variant:** A personalized explanation records `source_type = personalized` and `derived_from_version_id` pointing to canonical `v1`.
5. **Historical assessment:** A student attempt linked to `question_item` `v1` remains traceable to `v1` after `v2` becomes `current_published_version_id`.

---

## 12. Canonical, Curated & Personalized/Generated Content (`P03-T08`)

### 12.1 Content Role vs. Provenance
Study Buddy separates **content role** from **content provenance** (`source_type` in `P03-T07`):
- **Content Role (`content_role`):**
  - `canonical` — Approved baseline curriculum resource shared across the application.
  - `personalized` — Student-specific adaptation derived from an approved source version.
- **Content Provenance (`source_type`):** `curated`, `ai_generated`, `ai_reviewed`, `personalized`, `imported`.

### 12.2 Canonical Content Rules
- **Eligibility:** Only `published`, validated versions with `source_type` in `{curated, imported, ai_reviewed}` may serve as `canonical` content. Unreviewed `ai_generated` content is never canonical.
- **Immutability & History:** Canonical updates create a new immutable `ContentVersion`; historical learning/assessment records remain bound to their exact `content_version_id`.
- **Missing Canonical Content:** If no `published` canonical version exists for a topic, the system reports an explicit empty/unavailable state and never silently substitutes unreviewed AI-generated material.

### 12.3 Personalized Content Rules
- **Derivation:** Personalized variants must reference their source `ContentItem` and exact `derived_from_version_id`.
- **Isolation & Ownership:** In the MVP, personalized variants are scoped to a single `student_id` (not reused across other students) and never overwrite or auto-promote to `canonical`.
- **Source Staleness:** When `derived_from_version_id` is `superseded`, the personalized variant is marked stale for review/regeneration.
- **Privacy:** Temporary-chat interactions are never persisted as curriculum or personalized content.

### 12.4 Selection & Fallback Behavior
1. If personalization applies and a valid, non-stale `personalized` variant exists for the student, serve it.
2. Otherwise, fall back to the `current_published_version_id` (`canonical`, `published`).
3. Otherwise, return an explicit unavailable/empty state (never unapproved `ai_generated` drafts).

### 12.5 Representative Examples
1. **Curated canonical lecture:** `content_role = canonical`, `source_type = curated`, `status = published`.
2. **AI-generated draft:** `source_type = ai_generated`, `status = pending_review` (excluded from canonical delivery).
3. **Approved AI explanation:** `content_role = canonical`, `source_type = ai_reviewed`, `status = published`.
4. **Personalized explanation:** `content_role = personalized`, `source_type = personalized`, `derived_from_version_id = <canonical v1>`.
5. **Superseded source:** Canonical `v1` becomes `superseded` by `v2`; the personalized variant referencing `v1` is flagged stale and falls back to canonical `v2` until refreshed.
6. **No canonical content:** Topic renders an explicit empty state rather than unreviewed AI output.

### 12.6 MVP vs. Later Scope
- **MVP:** Canonical baseline delivery, safe fallback, and student-scoped personalized explanations/revision.
- **Later Scope:** Cross-student adaptive sharing, automated regeneration pipelines, and advanced recommendation ranking.

---

## 13. Content Generation & Validation Lifecycle (`P03-T09`)

### 13.1 Lifecycle Stages & Transitions
1. **Creation / Import** → `draft`
2. **Structural Validation** (automated, deterministic) → passes to `pending_review` (or `rejected` on failure)
3. **Educational Validation & Review** → `published` (approved) or `rejected` (failed)
4. **Correction** → creates a new immutable `ContentVersion` (`draft` → … → `published`)
5. **Supersession / Archival** → prior `published` version transitions to `superseded` (when replaced) or `archived` (when retired)

### 13.2 Structural vs. Educational Validation
- **Structural Validation (Deterministic / Automated):** Verifies required fields, supported `content_type`, valid `Topic`/`Concept`/`LearningObjective` references, language metadata, code/output payload structure, provenance/`derived_from_version_id` integrity, and sequential `version_number`.
- **Educational Validation (Human / Heuristic):** Verifies objective alignment, clarity, correctness, `difficulty_level` suitability, language-specific accuracy, question-key/rubric coherence, and safe code demonstration outputs.

### 13.3 Approval Rules by Origin & Role
- **Curated / Imported Canonical:** Requires structural validation + maintainer publication (`published`, `canonical`).
- **AI-Generated Canonical:** Requires structural validation + **mandatory human review** (`source_type = ai_reviewed`, `published`, `canonical`). Unreviewed `ai_generated` content never becomes `canonical`.
- **Personalized Content:** Requires structural validation and automated sanity checks; may be delivered **only** to the target `student_id` as `personalized` (never `canonical`).

### 13.4 Failure, Correction & Auditability
- **Validation / Review Failure:** Transitions to `rejected`; never delivered to students.
- **Generation Timeout / Incomplete Output:** Discarded or marked `rejected`; system falls back to `canonical` `published` content (`P03-T08`).
- **Post-Publication Error:** Fixed via a new `ContentVersion`; the old version becomes `superseded` while historical attempts remain bound to its `content_version_id`.
- **Auditability:** Records `source_type`, `creator_type`, validation outcome, `review_decision`/`reviewed_at`, `derived_from_version_id`, and delivered `content_version_id` — without storing temporary-chat transcripts.

### 13.5 Representative Examples & MVP Scope
- **Examples:** Curated lecture passes structural check → `published`; imported item with missing `topic_id` → `rejected`; AI-generated lecture stays `pending_review` until human approval (`ai_reviewed` → `published`) or rejection (`rejected`); published question `v1` corrected via `v2` (`v1` → `superseded`); personalized variant referencing `v1` flagged stale when `v2` publishes.
- **MVP vs. Future:** MVP enforces deterministic structural validation, human review for canonical AI content, safe fallback, and version traceability; automated LLM-judge scoring and batch review queues are future enhancements.
