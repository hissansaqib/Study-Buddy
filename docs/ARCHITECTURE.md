# Study Buddy — Current Architecture

**Last Updated:** `2026-12-06` (`P01-T03`)

## 1. Currently Implemented Architecture (Phase 1)
- **Frontend (`frontend/`):** React 19 + TypeScript + Vite SPA served on `127.0.0.1:5173`.
  - Uses lightweight History API routing (`src/routes.ts`) for 10 placeholder routes + 404.
  - Uses CSS custom-property design tokens (`src/index.css`) with `localStorage`-persisted Dark/Light theme (`src/theme.ts`).
  - Communicates with the backend via `fetch` to `VITE_API_BASE_URL` (default `http://127.0.0.1:8000`).
- **Backend (`backend/`):** FastAPI modular monolith running in an external CPython `3.12.10` virtual environment (`%LOCALAPPDATA%\StudyBuddy\venv`) on `127.0.0.1:8000`.
  - Exposes `GET /api/health` (`app/api/health.py`) with CORS enabled for local Vite origins.
- **Persistence Foundation (`backend/app/db/`, `backend/alembic/`):**
  - SQLAlchemy + Alembic configured to target `%LOCALAPPDATA%\StudyBuddy\data\study_buddy.db` (outside OneDrive). No domain tables exist yet.

## 2. Planned Architecture (Not Yet Implemented)
- **Phase 2:** Database schema, migrations, single student profile, settings persistence, backup/restore.
- **Phases 3–6:** Curriculum/concept map, idempotent learning-event contract, backend-owned Ollama (`qwen2.5-coder:7b`) adapter, AI Concept Tutor & Permanent Topic Chats.
- **Phases 8–11:** Isolated code-execution worker (WSL2 Linux containers), Assessment Center, C++/Python Coding Lab.
- **Phases 15–16, 19–20:** Multidimensional Learning Profile, Personalization Engine, Complete Dashboard, and Post-MVP modules (Phases 7, 10, 12–14, 17–18).
