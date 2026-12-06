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
