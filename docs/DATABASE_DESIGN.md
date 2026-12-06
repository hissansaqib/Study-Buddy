# Study Buddy — Phase 2 Database Persistence Design

**Document ID:** `docs/DATABASE_DESIGN.md`  
**Phase / Task:** Phase 2, `P02-T01`  
**Status:** **Design Baseline — Schema Not Yet Implemented**  
**Date:** `2026-12-06`

---

## 1. Existing Database Infrastructure & Canonical Storage Layout
- **Centralized Path Resolution (`backend/app/storage_paths.py`, `backend/app/config.py`):**
  - `data_root`: `STUDY_BUDDY_DATA_ROOT` → `%LOCALAPPDATA%\StudyBuddy` (raises `StoragePathError` if neither is set).
  - **Database:** `STUDY_BUDDY_DB_PATH` → `<data_root>\data\study_buddy.db` (or `STUDY_BUDDY_DATABASE_URL` override).
  - **Generated Content:** `STUDY_BUDDY_GENERATED_CONTENT_DIR` → `<data_root>\generated-content` (created only when needed, not on startup).
  - **Saved Code:** `STUDY_BUDDY_CODE_DIR` → `<data_root>\code` (created only when needed, not on startup).
  - **User Preferences vs. App Storage:** `workspace_dir` and `backup_dir` in `student_settings` remain user-selected preferences, distinct from application-managed storage roots.
- **SQLAlchemy (`backend/app/db/session.py`):** Engine uses `check_same_thread=False`, **but** does not yet enable SQLite `PRAGMA journal_mode=WAL`, `PRAGMA foreign_keys=ON`, or `PRAGMA busy_timeout=5000` on connection, and has no FastAPI `get_db()` transaction dependency.
- **Alembic (`backend/alembic/env.py`):** Wired to `Base.metadata` and `settings.sqlalchemy_database_url`; `alembic/versions/` has no migrations yet.

---

## 2. Minimal Phase 2 Entities (MVP Foundation)

Phase 2 implements **only** local student identity and settings/preferences persistence. Curriculum/topics (Phase 3), learning events (Phase 4), permanent chats (Phase 6), and assessments (Phase 9) are deferred to their owning phases. Temporary chat transcripts are **never** persisted (`DATA-005`).

### `students`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `TEXT` (UUID) | `PRIMARY KEY` | Stable local student ID |
| `display_name` | `TEXT` | `NOT NULL` | Default `"Local Student"` |
| `is_active` | `BOOLEAN` | `NOT NULL DEFAULT 1` | Single active local profile for MVP |
| `created_at` | `DATETIME` (UTC) | `NOT NULL` | UTC timestamp |
| `updated_at` | `DATETIME` (UTC) | `NOT NULL` | UTC timestamp |

### `student_settings`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `TEXT` (UUID) | `PRIMARY KEY` | Stable settings ID |
| `student_id` | `TEXT` | `NOT NULL UNIQUE`, `FK -> students.id (ON DELETE RESTRICT)` | 1:1 with local student |
| `theme` | `TEXT` | `NOT NULL DEFAULT 'light'` | `'light' \| 'dark' \| 'system'` |
| `preferred_explanation_style` | `TEXT` | `NOT NULL DEFAULT 'balanced'` | Explicit learning preference |
| `preferred_difficulty` | `TEXT` | `NOT NULL DEFAULT 'beginner'` | `'beginner' \| 'intermediate' \| 'advanced'` |
| `preferred_language` | `TEXT` | `NOT NULL DEFAULT 'python'` | `'cpp' \| 'python'` (MVP) |
| `workspace_dir` | `TEXT` | `NULLABLE` | Configurable code workspace path (`NFR-008`) |
| `backup_dir` | `TEXT` | `NULLABLE` | Configurable backup destination |
| `created_at` | `DATETIME` (UTC) | `NOT NULL` | UTC timestamp |
| `updated_at` | `DATETIME` (UTC) | `NOT NULL` | UTC timestamp |

- **Schema Versioning:** Managed by Alembic (`alembic_version` table).

---

## 3. SQLite Engine, Transactions & Backup Integrity
- **Connection Pragmas:** Register a SQLAlchemy `connect` listener to execute `PRAGMA journal_mode=WAL;`, `PRAGMA foreign_keys=ON;`, and `PRAGMA busy_timeout=5000;`.
- **Transaction Boundaries:** `get_db()` owns session lifecycle (always closes in `finally`, rolls back on exception). Write operations use `transaction_scope(db)` (`backend/app/db/session.py`) to commit **exactly once** at the logical boundary and roll back on any exception; read-only queries never commit. Unexpected `SQLAlchemyError`s are caught by a FastAPI exception handler (`backend/app/main.py`) returning HTTP `500` without leaking SQL/paths.
- **Backup (`P02-T07`, `ADR-008`, `DATA-004`):** `backend/app/services/backup_service.py` + `POST /api/backup` creates a `.zip` archive (`format_id: "study-buddy-backup"`, `format_version: 1`) containing `manifest.json` (UTC timestamp, SHA-256 checksums, sizes, relative paths only), `database/study_buddy.db` (consistent `VACUUM INTO` snapshot verified with `PRAGMA integrity_check`), and existing managed assets under `generated-content/` and `code/` (rejecting symlinks/escapes, excluding user `workspace_dir`/`backup_dir`). Uses a concurrency lock, temp-file + atomic `os.replace`, and never overwrites existing backups. **Restore is not implemented yet (`P02-T08`).**

---

## 4. Phase 2 Implementation Sequence
1. **`P02-T02`:** Add SQLite WAL/FK pragmas, `get_db()` transaction dependency, `Student` & `StudentSettings` models, and initial Alembic migration (`upgrade`/`downgrade` tested).
2. **`P02-T03`:** Implement repository/API endpoints for local student profile & settings persistence; wire frontend Settings/Theme to backend.
3. **`P02-T04`:** Implement coordinated backup/export & validated restore + Phase 2 exit-gate tests.
