# Study Buddy — Current Architecture

**Last Updated:** `2026-12-08` (`WS-07` MVP Release Baseline)

## 1. Implemented Architecture (Modular Monolith)
- **Frontend (`frontend/`):** React 19 + TypeScript + Vite SPA served on `127.0.0.1:5173`.
  - Unified 3-pane responsive workspace (`WorkspaceShell`, `WorkspaceTopBar`, `WorkspaceLeftNav`, `WorkspaceRightPanel`, `WorkspaceCodingDrawer`) with History API routing (`src/routes.ts`) and Today's Focus landing view (`WorkspaceHomeView`).
  - Uses CSS custom-property design tokens (`src/index.css`) with `localStorage`-persisted theme and layout chrome only (`src/theme.ts`, `src/workspaceLayout.ts`); zero learning transcripts or profile data are stored in browser storage.
  - Embeds CodeMirror 6 (`CodeMirrorEditor.tsx`) with offline-bundled Python 3.12, C++20, and Java 25 (`@codemirror/lang-java`) support.
  - Communicates exclusively with the FastAPI backend via typed `fetch` clients (`src/api/client.ts`) and unified error parsing (`parseApiErrorResponse`).
- **Backend (`backend/`):** FastAPI modular monolith running in an external CPython `3.12.10` virtual environment (`%LOCALAPPDATA%\StudyBuddy\venv`) on `127.0.0.1:8000`.
  - Strict dependency direction: `UI → Backend API → Domain Services → Repositories / Adapters (SQLite, Local Ollama, Podman Container Sandbox)`.
  - Exposes `GET /api/health` (`app/api/health.py`) with read-only SQLite + Alembic head (`0012_java_language_support`) verification.
  - Domain modules: `curriculum`, `learning_events`, `learning_profile`, `recommendations`, `assessments`, `challenges`, `coding_lab`, `code_library`, `cross_language`, `revision`, `analytics`, `tutor`, `temp_chat`, `hints`, `student`, `settings`, `backup`, and `ai`.
- **Persistence & Migrations (`backend/app/db/`, `backend/alembic/`, `backend/app/storage_paths.py`):**
  - SQLite in WAL mode (`PRAGMA foreign_keys=ON`) managed via SQLAlchemy 2 + Alembic (`0001_initial` through `0012_java_language_support`), defaulting to `%LOCALAPPDATA%\StudyBuddy\data\study_buddy.db` (outside OneDrive).
  - Append-only `LearningEvent` source log (`learning_event_service.py`) with deterministic `DerivedEvidence` and recomputable `LearningProfile` projections keeping Conceptual, Python, C++, and Java evidence and theoretical vs. practical dimensions strictly separated.
  - Fail-closed Alembic downgrades protect open-topic (`0009`), practical-challenge (`0011`), and Java (`0012`) records.
- **Local AI Engine (`backend/app/services/llm_provider.py`, `ai_admission.py`, `tutor_orchestrator.py`):**
  - Local-only Ollama adapter (`http://127.0.0.1:11434`, `qwen2.5-coder:7b`) with zero cloud fallback, `AIAdmissionController(max_active=1)`, versioned prompt templates (`prompt_templates.py`), strict Pydantic/JSON output validation (`ai_response_parser.py`), backend-owned `AIProvenance`, and privacy-safe `ai_diagnostics.py` (never logging prompts, responses, or temp-chat bodies).
  - Deterministic fallbacks keep Recommendations, Hints, Cross-Language, Quick Revision, and Personalized Revision functional when Ollama is unavailable or busy.
- **Out-of-Process Execution Sandbox (`backend/app/services/execution_adapter.py`):**
  - Hardened WSL2 + Podman container execution (`podman-machine-default` on `D:`, rootful VM with `.wslconfig` `2GB`/`2 CPU`) behind `threading.Semaphore(1)`.
  - Runs digest-pinned images (`python:3.12-slim`, `gcc:14`, `eclipse-temurin:25-jdk`) with `--rm`, `--network=none`, `--read-only`, `--cap-drop=ALL`, `--security-opt=no-new-privileges:true`, `--user=65534:65534`, memory/CPU/PID limits, bounded output capture, `BaseException` cancellation cleanup (`proc.kill()` + `podman rm -f -t 0`), and fail-closed `sandbox_unavailable` when Podman or a language image is absent.
- **Backup & Restore (`backup_service.py`, `restore_service.py`):**
  - Creates SHA-256-verified `.zip` archives via `VACUUM INTO` (`POST /api/backup`) and validates/restores into a separate staging directory with integrity, FK, traversal, and checksum checks without overwriting the active DB.

## 2. Explicitly Deferred (Post-MVP)
- **AI Code Analyzer:** Explicitly deferred post-MVP (`WS-07` scope).
