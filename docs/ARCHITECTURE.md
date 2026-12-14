# Study Buddy — Current Architecture

**Last Updated:** `2026-12-14` (Local Speech-to-Text Voice Input + PDF Study Workspace)

## 1. Implemented Architecture (Modular Monolith)
- **Frontend (`frontend/`):** React 19 + TypeScript + Vite SPA served on `127.0.0.1:5173`.
  - Unified 3-pane responsive workspace (`WorkspaceShell`, `WorkspaceTopBar`, `WorkspaceLeftNav`, `WorkspaceRightPanel`, `WorkspaceCodingDrawer`) with History API routing (`src/routes.ts`) and Today's Focus landing view (`WorkspaceHomeView`).
  - Uses CSS custom-property design tokens (`src/index.css`) with `localStorage`-persisted theme and layout chrome only (`src/theme.ts`, `src/workspaceLayout.ts`); zero learning transcripts or profile data are stored in browser storage.
  - Embeds CodeMirror 6 (`CodeMirrorEditor.tsx`) with offline-bundled Python 3.12, C++20, and Java 25 (`@codemirror/lang-java`) support.
  - Communicates exclusively with the FastAPI backend via typed `fetch` clients (`src/api/client.ts`) and unified error parsing (`parseApiErrorResponse`).
- **Backend (`backend/`):** FastAPI modular monolith running in an external CPython `3.12.10` virtual environment (`%LOCALAPPDATA%\StudyBuddy\venv`) on `127.0.0.1:8000`.
  - Strict dependency direction: `UI → Backend API → Domain Services → Repositories / Adapters (SQLite, Local Ollama, Podman Container Sandbox)`.
  - Exposes `GET /api/health` (`app/api/health.py`) with read-only SQLite + Alembic head (`0013_pdf_documents`) verification.
  - Domain modules: `curriculum`, `learning_events`, `learning_profile`, `recommendations`, `assessments`, `challenges`, `coding_lab`, `code_library`, `cross_language`, `revision`, `analytics`, `tutor`, `temp_chat`, `hints`, `pdfs`, `stt`, `student`, `settings`, `backup`, and `ai`.
- **Persistence & Migrations (`backend/app/db/`, `backend/alembic/`, `backend/app/storage_paths.py`):**
  - SQLite in WAL mode (`PRAGMA foreign_keys=ON`) managed via SQLAlchemy 2 + Alembic (`0001_initial` through `0013_pdf_documents`), defaulting to `%LOCALAPPDATA%\StudyBuddy\data\study_buddy.db` (outside OneDrive), with managed local PDF asset storage defaulting to `<data_root>/pdfs` (`STUDY_BUDDY_PDFS_DIR`).
  - Append-only `LearningEvent` source log (`learning_event_service.py`) with deterministic `DerivedEvidence` and recomputable `LearningProfile` projections keeping Conceptual, Python, C++, and Java evidence and theoretical vs. practical dimensions strictly separated.
  - Fail-closed Alembic downgrades protect open-topic (`0009`), practical-challenge (`0011`), Java (`0012`), and PDF document (`0013`) records.
  - Managed PDF indexing & study chat (`pdf_service.py`, `api/pdfs.py`, `api/tutor.py`): streaming 64 KB upload with size/quota/magic-byte/`pypdf` validation, overlapping page-tracked chunks (`~1,100` chars, `~180` overlap) indexed in SQLite FTS5 (`pdf_chunks_fts`), startup lifespan recovery for stuck summaries, cooperative per-segment background summarization (`qwen2.5-coder:3b`, short DB transactions + per-segment `AdmissionLease`), explicit transactional deletion, and bounded `[Page N]`-cited PDF chat (`ai_summary <= 1,800`, excerpts `<= 3,500`, `12` history turns) isolated from Temporary Chat.
- **Local AI Engine (`backend/app/services/llm_provider.py`, `ai_admission.py`, `tutor_orchestrator.py`):**
  - Local-only Ollama adapter (`http://127.0.0.1:11434`, `qwen2.5-coder:7b`) with zero cloud fallback, `AIAdmissionController(max_active=1)`, versioned prompt templates (`prompt_templates.py`), strict Pydantic/JSON output validation (`ai_response_parser.py`), backend-owned `AIProvenance`, and privacy-safe `ai_diagnostics.py` (never logging prompts, responses, or temp-chat bodies).
  - Deterministic fallbacks keep Recommendations, Hints, Cross-Language, Quick Revision, and Personalized Revision functional when Ollama is unavailable or busy.
- **Local Speech-to-Text (`backend/app/services/stt_service.py`, `backend/app/api/stt.py`, `frontend/src/useSpeechToText.ts`):**
  - Offline-only `faster-whisper` (`base.en` default, `"tiny.en"` lighter fallback) cached under `%LOCALAPPDATA%\StudyBuddy\models\whisper` (`STUDY_BUDDY_STT_MODELS_DIR`), lazy-loaded on first dictation request so FastAPI startup RAM stays unaffected.
  - Protected by a dedicated `STTAdmissionLock(max_active=1)` strictly isolated from Ollama's `AIAdmissionController`, local `Origin` validation (`1008` rejection), built-in RMS energy silence detection (no `onnxruntime`/Silero VAD dependency), single in-flight `asyncio.to_thread` transcription with coalescing, and bounded utterance windows (`~1.0s` partials, `~1.1s` silence finalize, `14s` hard ceiling, or `{"type": "stop"}`) with zero audio or transcript persistence/logging.
  - Frontend captures mono microphone audio via an offline-bundled `AudioWorkletNode`, downsamples to `16kHz` PCM16 (`~250ms` binary frames), merges live partials into editable composer text in permanent chats only (`TutorPage.tsx` and `PdfWorkspacePage.tsx`, excluded from `TempChatPage.tsx`), and tears down `MediaStream`/`AudioContext`/WebSocket automatically on stop, send, navigation, PDF switch, or unmount.
- **Out-of-Process Execution Sandbox (`backend/app/services/execution_adapter.py`):**
  - Hardened WSL2 + Podman container execution (`podman-machine-default` on `D:`, rootful VM with `.wslconfig` `2GB`/`2 CPU`) behind `threading.Semaphore(1)`.
  - Runs digest-pinned images (`python:3.12-slim`, `gcc:14`, `eclipse-temurin:25-jdk`) with `--rm`, `--network=none`, `--read-only`, `--cap-drop=ALL`, `--security-opt=no-new-privileges:true`, `--user=65534:65534`, memory/CPU/PID limits, bounded output capture, `BaseException` cancellation cleanup (`proc.kill()` + `podman rm -f -t 0`), and fail-closed `sandbox_unavailable` when Podman or a language image is absent.
- **Backup & Restore (`backup_service.py`, `restore_service.py`):**
  - Creates SHA-256-verified `.zip` archives via `VACUUM INTO` (`POST /api/backup`) including managed asset directories (`generated-content`, `code`, and `pdfs`) and validates/restores into a separate staging directory with integrity, FK, traversal, and checksum checks without overwriting the active DB or active asset directories.

## 2. Explicitly Deferred (Post-MVP)
- **AI Code Analyzer:** Explicitly deferred post-MVP (`WS-07` scope).
