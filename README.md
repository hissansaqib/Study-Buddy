# Study Buddy

An AI-powered personalized programming learning companion (local-first modular monolith).

## Phase 1 Foundation Setup

### Prerequisites
- **Node.js:** `v24.20.0` / `npm 11.19.0`
- **Python:** Standard Windows CPython `3.12.10` (`py -3.12`)

### Backend Setup & Startup
Create the virtual environment **outside** the OneDrive workspace (e.g. `%LOCALAPPDATA%\StudyBuddy\venv`):
```powershell
py -3.12 -m venv "$env:LOCALAPPDATA\StudyBuddy\venv"
& "$env:LOCALAPPDATA\StudyBuddy\venv\Scripts\python.exe" -m pip install -r backend\requirements.txt
Push-Location backend
& "$env:LOCALAPPDATA\StudyBuddy\venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```
Health endpoint: `http://127.0.0.1:8000/api/health`

### Frontend Setup & Startup
```powershell
Push-Location frontend
npm install
npm run dev -- --host 127.0.0.1 --port 5173
```
Frontend URL: `http://127.0.0.1:5173`

### One-Click Local Launcher (Windows PowerShell)
Start local Ollama (if not running), Podman sandbox VM (`podman-machine-default`), Alembic migrations, FastAPI backend, and Vite frontend in one command:
```powershell
.\start_study_buddy.ps1
```
Stop the Study Buddy backend/frontend dev servers cleanly:
```powershell
.\stop_study_buddy.ps1
```

### Safe Clean-State Learning Data Reset
To clear student activity (assessments, chats, learning events, profile projections, code library) while **preserving** the `Student` profile, `StudentSettings`, and base curriculum—and automatically creating a SHA-256 verified backup first—run with explicit `--confirm`:
```powershell
& "$env:LOCALAPPDATA\StudyBuddy\venv\Scripts\python.exe" backend\scripts\reset_learning_data.py --confirm
```

### Data & Database Location
By default, active application data and the SQLite database reside in `%LOCALAPPDATA%\StudyBuddy\data\study_buddy.db` (outside OneDrive). Override via `.env` (see `.env.example`).

### Local Voice Input (Speech-to-Text)
Study Buddy's permanent chats (AI Tutor and PDF Split-Screen Chat) support real-time offline voice dictation via `faster-whisper` over WebSocket (`/api/stt/stream`) with no cloud speech APIs:
- **Enable/Disable:** `STUDY_BUDDY_STT_ENABLED=true` (default `true`)
- **Model Size:** `STUDY_BUDDY_STT_MODEL_SIZE=base.en` (default `base.en`; set `"tiny.en"` as a lighter, lower-RAM/CPU fallback)
- **Model Cache Directory:** Defaults to `%LOCALAPPDATA%\StudyBuddy\models\whisper` (outside OneDrive); override via `STUDY_BUDDY_STT_MODELS_DIR` (e.g., `D:\StudyBuddyModels\whisper`). Models load lazily on first dictation and cache locally for offline use.
