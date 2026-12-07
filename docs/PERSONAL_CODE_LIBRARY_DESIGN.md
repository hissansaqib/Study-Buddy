# Study Buddy — Personal Code Library Architecture & Design

**Document ID:** `docs/PERSONAL_CODE_LIBRARY_DESIGN.md`  
**Task:** `P12-T01` — Personal Code Library Architecture and Design  
**Status:** **Design Proposal (Implementation Not Started)**  
**Date:** `2026-12-07`  

---

## 1. MVP Scope vs. Deferred Features

### Phase 12 MVP Scope
- **CRUD for Saved Code:** Save, view, edit/update, and safely delete Python 3.12 and C++20 code snippets and complete programs.
- **Organization:** Associate entries with `language_slug` (`python` | `cpp`), optional `topic_id`, optional `concept_id`, `title`, `description`, and `tags` (bounded list of short strings).
- **Search & Filter:** Filter by `language_slug`, `topic_id`, `concept_id`, `tag`, and case-insensitive substring search across `title`, `description`, and `tags`.
- **Coding Lab Integration:**
  - Save current editor code directly from `CodingLabPage` to the Personal Code Library.
  - Load any saved entry from `CodeLibraryPage` into `CodingLabPage` (pre-populating language and editor buffer).

### Deferred (Post-MVP)
- Multi-file project trees and folder hierarchies.
- Full revision/version history and side-by-side diffing.
- Java language support and AI Code Analyzer integration.

---

## 2. Data & Storage Architecture

### Storage Decision: SQLite-First (`code_library_entries` table)
- **Decision:** Store both metadata and bounded source code (`<= 32,768` bytes, matching Coding Lab's `MAX_CODE_BYTES`) in SQLite (`code_library_entries`, Alembic migration `0008_code_library`) rather than loose host files.
- **Rationale:**
  - Eliminates filesystem path-traversal, filename-sanitization, and orphaned-file risks on Windows.
  - Guarantees atomic create/update/delete via `transaction_scope(db)`.
  - Automatically included in `VACUUM INTO` backups and staged restores (`ADR-008`) with zero extra manifest complexity.

### Proposed Model: `CodeLibraryEntry` (`code_library_entries`)
- `id`: `String(36)` PK (UUID)
- `student_id`: `String(36)` FK → `students.id` (`ON DELETE RESTRICT`), indexed
- `title`: `String(160)` not null
- `description`: `Text` default `""`
- `language_slug`: `String(16)` not null (`CheckConstraint("language_slug IN ('python', 'cpp')")`)
- `code`: `Text` not null (validated `1..32768` UTF-8 bytes)
- `tags_json`: `Text` not null default `"[]"` (validated max 10 tags, each `<= 32` chars)
- `topic_id`: `String(36)` nullable FK → `topics.id` (`ON DELETE SET NULL`)
- `concept_id`: `String(36)` nullable FK → `concepts.id` (`ON DELETE SET NULL`)
- `created_at`, `updated_at`: `DateTime(timezone=True)`
- **Indexes:** `(student_id, language_slug)`, `(student_id, updated_at)`.

---

## 3. API Contracts (`/api/code-library`)

All endpoints enforce active-student ownership (`_require_student(db)` → `404 STUDENT_NOT_FOUND`). Accessing or mutating another student's entry returns `404 CODE_ENTRY_NOT_FOUND`.

- `GET /api/code-library?q=&language_slug=&topic_id=&concept_id=&tag=`
  - Returns `{ student_id, items: CodeLibraryEntryResponse[] }` ordered by `updated_at DESC`.
- `POST /api/code-library`
  - Body: `{ title, description?, language_slug, code, tags?, topic_id?, concept_id? }`.
  - Returns `201 Created` with `CodeLibraryEntryResponse`.
- `GET /api/code-library/{entry_id}`
  - Returns `CodeLibraryEntryResponse`.
- `PATCH /api/code-library/{entry_id}`
  - Partial update of `title`, `description`, `language_slug`, `code`, `tags`, `topic_id`, `concept_id`.
- `DELETE /api/code-library/{entry_id}`
  - Deletes the entry atomically inside `transaction_scope(db)` and returns `204 No Content`.

---

## 4. Integration & Learning Profile Boundaries
- **Coding Lab:** `CodingLabPage` adds a "Save to Library" action; `CodeLibraryPage` provides an "Open in Coding Lab" action passing the selected entry's `language_slug` and `code` via in-memory React state (no browser `localStorage` persistence of private code).
- **Learning Profile:** Saving or editing code in the Personal Code Library is **not** proof of mastery and does **not** emit `coding.execution.attempted` or alter `ConceptMasteryRecord` / `SkillDimensionProfile`.

---

## 5. Security & Privacy Boundaries
- Strict active-student ownership on all CRUD endpoints.
- UTF-8 byte-size validation (`<= 32,768` bytes) for `code` and bounded tag lists (`<= 10` tags).
- No host filesystem paths or filenames constructed from user input.
- Local-only SQLite storage; no external network calls or exposure in diagnostic logs.

---

## 6. Frontend Component Design & Implementation Breakdown
- **Frontend (`CodeLibraryPage.tsx` on `/code-library`):** Search/filter bar, entry list, CodeMirror 6 viewer/editor modal/panel, create/edit/delete forms, and "Open in Coding Lab" handoff.
- **Implementation Breakdown:**
  1. `P12-T02`: `CodeLibraryEntry` model + Alembic migration `0008_code_library` + model/migration tests.
  2. `P12-T03`: `/api/code-library` schemas, service, router + API tests.
  3. `P12-T04`: `CodeLibraryPage.tsx` + Coding Lab save/load integration + frontend tests.
  4. `P12-T05`: Final verification & Phase 12 Exit Gate.
