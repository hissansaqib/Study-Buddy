# Study Buddy — Current Architecture

**Last Updated:** `2026-12-06` (`P01-T03`)

## 1. Currently Implemented Architecture (Phase 1)
- **Frontend (`frontend/`):** React 19 + TypeScript + Vite SPA served on `127.0.0.1:5173`.
  - Uses lightweight History API routing (`src/routes.ts`) for 10 placeholder routes + 404.
  - Uses CSS custom-property design tokens (`src/index.css`) with `localStorage`-persisted Dark/Light theme (`src/theme.ts`).
  - Communicates with the backend via `fetch` to `VITE_API_BASE_URL` (default `http://127.0.0.1:8000`).
- **Backend (`backend/`):** FastAPI modular monolith running in an external CPython `3.12.10` virtual environment (`%LOCALAPPDATA%\StudyBuddy\venv`) on `127.0.0.1:8000`.
  - Exposes `GET /api/health` (`app/api/health.py`) with CORS enabled for local Vite origins.
- **Persistence Foundation (`backend/app/db/`, `backend/alembic/`, `backend/app/storage_paths.py`):**
  - Centralized path resolution (`resolve_storage_paths()`) defaults to `%LOCALAPPDATA%\StudyBuddy` (`data\study_buddy.db`, `generated-content\`, `code\`), with env overrides (`STUDY_BUDDY_DATA_ROOT`, `STUDY_BUDDY_DB_PATH`, `STUDY_BUDDY_GENERATED_CONTENT_DIR`, `STUDY_BUDDY_CODE_DIR`, `STUDY_BUDDY_DATABASE_URL`).
  - Only the DB parent directory is created on initialization; missing `LOCALAPPDATA` or inaccessible paths raise `StoragePathError` without silent fallback. No learning-domain tables exist yet.
- **Backup (`backend/app/services/backup_service.py`, `POST /api/backup`):** Creates `.zip` archives (`study-buddy-backup` v1) with `manifest.json` (SHA-256 checksums, sizes, relative paths), `VACUUM INTO` DB snapshot (`PRAGMA integrity_check`), and existing managed assets (`generated-content/`, `code/`), excluding symlinks and user `workspace_dir`/`backup_dir`. Uses `_backup_lock` + atomic no-clobber `os.link` publication.
- **Restore (`backend/app/services/restore_service.py`):** Validates ZIP structure, `manifest.json` v1, sizes/SHA-256 checksums, path-traversal/duplicate/sidecar safety, SQLite `PRAGMA integrity_check`, `PRAGMA foreign_key_check`, and `alembic_version` in a sibling staging directory before atomic `os.replace` into a **new** destination (never overwriting active DB or auto-activating). Exposed as a service boundary only (no unsafe HTTP upload/arbitrary-path endpoint yet).

## 2. Planned Architecture (Not Yet Implemented)
- **Phase 2:** Database schema, migrations, single student profile, settings persistence, backup/restore.
- **Phases 3–6:** Curriculum/concept map, idempotent learning-event contract, backend-owned Ollama (`qwen2.5-coder:7b`) adapter, AI Concept Tutor & Permanent Topic Chats.
- **Phases 8–11:** Isolated code-execution worker (WSL2 Linux containers), Assessment Center, C++/Python Coding Lab.
- **Phases 15–16, 19–20:** Multidimensional Learning Profile, Personalization Engine, Complete Dashboard, and Post-MVP modules (Phases 7, 10, 12–14, 17–18).
