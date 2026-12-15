# Study Buddy — Local-First AI Programming Tutor

**Study Buddy** is a privacy-preserving, local-first AI-powered personalized programming learning companion for **Python 3.12**, **C++20**, and **Java 17+/25**. Built as a modular monolith (**React + TypeScript + Vite** frontend, **FastAPI** backend, **SQLite WAL + Alembic** persistence, **Ollama** local LLM inference, and **Podman** container execution), it tracks longitudinal mastery across theory, multiple-choice assessments, and sandbox-verified coding challenges without sending student data or code to external cloud APIs.

- **Demo Video:** [Watch the Study Buddy Demo on YouTube](https://youtu.be/5bsdhIOyKtk)
- **Repository:** [https://github.com/hissansaqib/Study-Buddy](https://github.com/hissansaqib/Study-Buddy)
- **License:** [MIT](LICENSE)

---

## 1. Problem Statement & Target Users

Generic AI chatbots are **stateless**, **curriculum-blind**, and **unverified**:
- They forget what a student already knows or repeatedly misses across sessions.
- They happily explain advanced topics (e.g., pointers, recursion, or file I/O) without checking whether the student has mastered foundational prerequisites.
- They cannot safely compile and test student code against hidden test cases, nor distinguish between a minor syntax typo and a fundamental logic failure.

**Target Users:** Undergraduate Computer Science students and self-learners studying **Python**, **C++**, and **Java** who want an integrated, offline-capable study workspace that adapts to their actual mastery, grounds answers in their own course PDFs, and verifies code in isolated containers.

---

## 2. Key Features & What Makes It Unique

1. **AI Concept Tutor (`/tutor`):**
   - Streaming Server-Sent Events (SSE) with **app-level persistent background streaming** (`TutorStreamProvider`), allowing students to switch tabs while a response finishes generating in the background.
   - Offline **Markdown + KaTeX LaTeX** math rendering, auto-sizing composers, **16,000-character `+ Paste Code` drawer**, in-place **Continue generating** when truncated, and **Quick Revision** sheets.
   - **Offline Voice Typing** via local `faster-whisper` (`base.en` / `tiny.en`) over WebSocket (`/api/stt/stream`) — zero cloud speech APIs.
   - **Temporary AI Chat (`/temp-chat`):** Strictly ephemeral in-memory chat with zero SQLite/log persistence unless the user explicitly approves extracted learning insights.
2. **56-Edge Curriculum Prerequisite DAG & Interactive Prerequisite Popup:**
   - Models **38 topics**, **161 subtopics**, **11 shared cross-language concepts**, and **56 acyclic prerequisite edges** across Python, C++, and Java.
   - Detects missing prerequisites before teaching a topic and presents a 4-option `PrerequisiteModal` (*Teach briefly*, *Teach in detail*, *I already know this* with `15%` self-declared credit, or *Skip*), including cross-language exemption when shared concepts reach `>= 45%` mastery.
3. **Chat History with Automatic Typo-Tolerant Multi-Subtopic Tagging (`/chat-history`):**
   - Automatically tags permanent AI Tutor and PDF conversations with multiple curriculum subtopics (`conversation_tags`) using a deterministic Damerau-Levenshtein (`<= 1`) and assistant-response-aware classifier, plus 6 off-curriculum `General / Labs` categories.
   - Cascading `Language -> Topic -> Subtopic`, `All Chats / AI Tutor / PDF Chats`, and full-text search filters.
4. **PDF Study Workspace (`/pdfs`):**
   - Local `pypdf` text extraction, **SQLite FTS5** (`pdf_chunks_fts`) chunk indexing, cooperative background AI summarization, and a **50/50 split-screen** reader + `[Page N]`-cited grounded RAG chat.
5. **Adaptive Assessments (`/assessments`):**
   - Supports **Subtopic**, **Topic**, and **Grand Language** (`8`/`12` questions) MCQ quizzes generated in 2-question JSON-Schema micro-batches with a **code-snippet verification gate** (rejecting phantom code references) and **Podman output-prediction verification** (`<= 4s`).
   - **Podman-Graded Coding Challenges** with visible + hidden test suites, **deterministic partial test-case credit** (`<= 0.85` when compiled code passes `0 < passed < total`), and **bounded AI syntax-logic partial credit** (`<= 0.65`) when code has minor syntax errors.
6. **Code Library (`/code-library`) & Live Podman Coding Lab (`/coding-lab`):**
   - Embedded **CodeMirror 6** editor supporting Python 3.12, C++20, and Java 25, with persistent snippet storage (`32 KB` limit) and one-click handoffs.
7. **Deterministic Weakness Lab (`/weakness-lab`) & Profile Analytics (`/profile`, `/analytics`):**
   - Touched-only weakness diagnosis separating **Theory (`0–30%`)**, **MCQ**, and **Coding (`0–70%` combined)** mastery across 3 difficulty tiers (`Easy`, `Medium`, `Hard`), paired with streaming grounded coaching and sequential targeted MCQ/coding practice.
   - Circular-ring mastery dashboard and expandable Basic-to-Mastery curriculum roadmap.

---

## 3. AI Techniques & System Architecture

### Core AI & Verification Techniques
- **Local LLM Inference (`OllamaProvider`):** Uses `qwen2.5-coder:3b` via local Ollama (`http://127.0.0.1:11434`) with **zero cloud fallback**, `num_ctx=8192`, versioned prompt templates (`PromptTemplateRegistry`), strict Pydantic schema parsing, and a `Condition`-coordinated `AIAdmissionController` (`max_active=1`, interactive wait queue yielding background jobs).
- **Curriculum Prerequisite DAG:** Topological validation via Kahn's algorithm with 4-state readiness checks and personalized `rewritten_prompt` injection.
- **NLP Topic Tagging:** Deterministic keyword + compound-token + Damerau-Levenshtein (`<= 1`) typo-tolerant multi-label classifier with stop-word hardening and anti-inflation caps.
- **Local PDF RAG:** Page-chunked `pypdf` extraction indexed in SQLite **FTS5**, retrieving bounded page excerpts for `[Page N]`-cited responses.
- **Hardened Container Execution (`ContainerExecutionAdapter`):** Out-of-process Podman execution running `gcc:14`, `python:3.12-slim`, and `eclipse-temurin:25-jdk` with `--rm`, `--network=none`, `--read-only`, `--cap-drop=ALL`, `--security-opt=no-new-privileges:true`, and `--user=65534:65534`.
- **Deterministic Weakness Diagnosis:** Event-sourced `LearningEvent` log deriving `SubtopicMasteryRecord` and `SkillDimensionProfile` projections deterministically, keeping Conceptual, Python, C++, and Java evidence strictly separated.

### System Architecture

```mermaid
flowchart TD
    UI["React 19 + TypeScript + Vite SPA (127.0.0.1:5173)"]
    API["FastAPI Modular Monolith (127.0.0.1:8000)"]
    Services["Domain Services (Tutor, Assessments, Weakness Lab, PDF RAG, Mastery Engine)"]
    DB["SQLite WAL + FTS5 + Alembic (%LOCALAPPDATA%/StudyBuddy/data/study_buddy.db)"]
    Ollama["Local Ollama Runtime (qwen2.5-coder:3b, 127.0.0.1:11434)"]
    Whisper["Local faster-whisper STT (base.en / tiny.en)"]
    Podman["Podman WSL2 Sandbox (gcc:14, python:3.12-slim, eclipse-temurin:25-jdk)"]

    UI -->|"REST / SSE / WebSocket"| API
    API --> Services
    Services --> DB
    Services -->|"No Cloud Fallback"| Ollama
    Services -->|"Offline Dictation"| Whisper
    Services -->|"Out-of-Process, --network=none"| Podman
```

---

## 4. System Requirements & Environment Setup

### Supported Operating Systems
- **Windows 10 / 11 (Recommended):** Supported directly via one-click PowerShell scripts (`start_study_buddy.ps1` / `stop_study_buddy.ps1`) and WSL2 + Podman.
- **macOS / Linux:** Supported via manual backend (`uvicorn`) and frontend (`npm run dev`) startup with native Podman/Ollama.

### Prerequisites & Versions
- **Python:** `3.11+` (developed and verified on **CPython `3.12.10`**)
- **Node.js & npm:** `Node.js 18+ / 20+` (verified on **Node `v24.20.0`** / **npm `11.19.0`**)
- **Ollama:** Local LLM server with `qwen2.5-coder:3b`:
  ```powershell
  ollama pull qwen2.5-coder:3b
  ```
- **Podman & Sandbox Container Images:**
  ```powershell
  podman pull docker.io/library/gcc:14
  podman pull docker.io/library/python:3.12-slim
  podman pull docker.io/library/eclipse-temurin:25-jdk
  ```
  > **Note on Image Digests:** `backend/app/config.py` pins immutable SHA-256 digests for `gcc:14`, `python:3.12-slim`, and `eclipse-temurin:25-jdk` by default. If you pull newer image tags on a fresh machine, override `STUDY_BUDDY_SANDBOX_CPP_IMAGE`, `STUDY_BUDDY_SANDBOX_PYTHON_IMAGE`, and `STUDY_BUDDY_SANDBOX_JAVA_IMAGE` in `.env` (see `.env.example`).

### Windows Podman Setup & Self-Healing Socket Recovery
On Windows, initialize and start the Podman WSL2 machine once:
```powershell
podman machine init
podman machine start
```
Study Buddy includes **self-healing Podman-WSL socket recovery**:
- `start_study_buddy.ps1` probes `podman info` (`<= 10s`) and automatically recovers wedged `gvproxy` / WSL VM state before launching.
- At runtime, `ContainerExecutionAdapter` caches `available=True` briefly (`<= 15s`, never caching `False`) and uses a `threading.Lock` + `60s` cooldown to recover dead sockets and retry container execution once. If Podman is unavailable, execution fails closed (`sandbox_unavailable`) while AI Tutor, PDFs, and MCQs continue working.

### Local Voice Typing (Optional, Enabled by Default)
Offline dictation uses `faster-whisper` (`STUDY_BUDDY_STT_MODEL_SIZE=base.en`, or `"tiny.en"` for lower RAM/CPU usage) and caches model weights lazily in `%LOCALAPPDATA%\StudyBuddy\models\whisper`.

---

## 5. Fresh Installation & Running Study Buddy

### 1. Clone the Repository
```powershell
git clone https://github.com/hissansaqib/Study-Buddy.git
cd Study-Buddy
```

### 2. Backend Virtual Environment & Dependencies
On Windows (recommended outside OneDrive so `start_study_buddy.ps1` finds it automatically):
```powershell
py -3.12 -m venv "$env:LOCALAPPDATA\StudyBuddy\venv"
& "$env:LOCALAPPDATA\StudyBuddy\venv\Scripts\python.exe" -m pip install -r backend\requirements.txt
```
Or cross-platform inside the repo:
```bash
python -m venv .venv
# Windows: .venv\Scripts\activate  |  macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

### 3. Frontend Dependencies
```powershell
cd frontend
npm install
cd ..
```

### 4. Database Initialization
No manual DB setup is required. On startup (or via `alembic upgrade head` inside `backend/`), Alembic automatically creates and migrates `%LOCALAPPDATA%\StudyBuddy\data\study_buddy.db` (outside cloud-synced folders) and seeds the 38-topic curriculum.

### 5. Launch Study Buddy

**Windows One-Click Launcher:**
```powershell
.\start_study_buddy.ps1
```
Stop both servers cleanly:
```powershell
.\stop_study_buddy.ps1
```

**Manual Cross-Platform Startup:**
```bash
# Terminal 1 — Backend (from backend/)
cd backend
uvicorn app.main:app --host 127.0.0.1 --port 8000

# Terminal 2 — Frontend (from frontend/)
cd frontend
npm run dev -- --host 127.0.0.1 --port 5173
```

- **Frontend UI:** `http://127.0.0.1:5173`
- **Backend Health Check:** `http://127.0.0.1:8000/api/health`

**Safe Clean-State Learning Data Reset (Preserves Profile, Settings & Curriculum):**
```powershell
& "$env:LOCALAPPDATA\StudyBuddy\venv\Scripts\python.exe" backend\scripts\reset_learning_data.py --confirm
```

---

## 6. Verification, Testing & Evaluation

### Running Automated Tests & Production Build
```powershell
# Backend unit & integration suite (from backend/)
python -m unittest discover -s tests -v

# Frontend unit tests & TypeScript + Vite production build (from frontend/)
npm test
npm run build
```

**Verified Test Counts (from `docs/IMPLEMENTATION_LOG.md`):**
- **Backend Full Suite (`PODMAN-SELF-HEAL`):** `298` tests run — `297` passed, `1` skipped (Windows symlink privilege check in `test_backup.py`), followed by `26/26` targeted tests (`FILE-PREREQ-STREAM`) and `16/16` targeted tests on the final MCQ code-snippet hard gate (`300` total backend tests).
- **Frontend Suite & Build:** `81/81` tests passing (`node --test src/shell.test.ts`) and `tsc -b && vite build` (`372` modules) passing cleanly.

### Running the Evaluation Harness (`eval/`)
The reproducible evaluation harness runs against a disposable `%TEMP%` database so your active database is never modified:
```powershell
# Run all experiments (requires Ollama with qwen2.5-coder:3b and Podman images)
python eval/run_all.py

# Or run specific experiments (e.g., D and E)
python eval/run_all.py --only D,E
```

### Measured Evaluation Results (`eval/results/results.md`)
In the committed evaluation snapshot (`eval/results/results.md`, commit `30f3be3`, `qwen2.5-coder:3b` on Windows 11 i7-13620H / 15.7 GiB RAM), Experiments **D** and **E** were executed while Experiments **A, B, C, and F** were marked `skipped`:

| Experiment | Metric | N | Baseline | Study Buddy (Full Pipeline) |
|---|---|---:|---|---|
| **Exp D — Topic Tagging** | Exact subtopic-set match (clean + typos + multi-turn) | 40 | `32.5%` (`13/40`, 95% CI `[20.1%, 48.0%]`, micro-F1 `0.466`) | **`67.5%`** (`27/40`, 95% CI `[52.0%, 79.9%]`, micro-F1 `0.7792`) |
| **Exp D Breakdown** | Clean (`20`) / Typos (`10`) / Multi-turn (`10`) | 40 | `50.0%` / `30.0%` / `0.0%` | **`80.0%`** / **`80.0%`** / **`30.0%`** |
| **Exp E — Weakness Lab** | Synthetic student profile diagnosis assertions passed | 6 | n/a | **`100.0%`** (`6/6`, 95% CI `[61.0%, 100.0%]`) |

---

## 7. Analysis, Limitations & Future Work

- **CPU-Only Local 3B Latency vs. Privacy Trade-Off:** Running `qwen2.5-coder:3b` locally on CPU/iGPU hardware (15.7 GiB RAM) guarantees 100% offline privacy and zero API cost, at the trade-off of slower token generation than cloud models and sequential admission (`AIAdmissionController` `max_active=1`).
- **Context Window Budget:** Long tutor conversations and PDF chats are bounded to `num_ctx=8192` using rolling summaries and page-chunked FTS5 retrieval.
- **Multi-Turn Anaphora in Topic Tagging:** As observed in `eval/results/limitations.md`, Exp D achieved `80.0%` on both clean and typo-laden prompts, whereas context-dependent multi-turn follow-ups (`"Why does it pause state between calls?"`) scored `30.0%` without explicit topic names.
- **Single-User Local Scope & Deferred Modules:** SQLite WAL targets single-user local desktop usage; the AI Code Analyzer module remains explicitly deferred post-MVP (`WS-07`).

---

## 8. Project Structure

```text
Study-Buddy/
├── backend/
│   ├── alembic/                 # Versioned SQLite migrations (0001_initial .. 0015)
│   ├── app/
│   │   ├── api/                 # FastAPI routers (tutor, assessments, weakness, pdfs, stt, ...)
│   │   ├── db/                  # SQLAlchemy session, WAL/FK pragmas, transaction_scope
│   │   ├── models/              # ORM models (curriculum, events, profile, chats, pdfs, ...)
│   │   ├── repositories/        # Data access layer
│   │   ├── schemas/             # Strict Pydantic v2 request/response contracts
│   │   ├── services/            # Domain logic, Ollama adapter, Podman sandbox, RAG, STT
│   │   ├── config.py            # Settings & immutable Podman image digest defaults
│   │   └── main.py              # FastAPI app & lifespan startup sync
│   ├── scripts/                 # Curriculum import & safe clean-state reset utilities
│   ├── tests/                   # Backend unit & integration test suite
│   └── requirements.txt         # Pinned Python dependencies
├── frontend/
│   ├── public/                  # Local favicons & app icons
│   ├── src/
│   │   ├── api/                 # Typed REST, SSE, and WebSocket client
│   │   ├── assets/              # Brand logo assets
│   │   ├── components/          # Workspace shell, Tutor, PDFs, Assessments, Weakness Lab, Coding Lab
│   │   ├── context/             # App-level TutorStreamProvider
│   │   ├── shell.test.ts        # Frontend unit tests
│   │   └── App.tsx              # Root routing & workspace state
│   ├── package.json
│   └── package-lock.json
├── eval/                        # Reproducible evaluation harness & measured results
├── docs/                        # Architecture, ADRs, design specs, and implementation log
├── project-reference/           # Read-only project proposal & blueprint archive
├── .env.example                 # Sample environment configuration (no secrets)
├── .gitignore
├── AGENTS.md
├── LICENSE                      # MIT License
├── README.md
├── requirements.txt             # Points to -r backend/requirements.txt
├── start_study_buddy.ps1        # Windows one-click launcher with Podman self-healing
└── stop_study_buddy.ps1         # Clean process-tree shutdown script
```

---

## 9. Team Contributions

| Team Member | Key Modules & Contributions |
|---|---|
| **Muhammad Hissan Saqib** | Weakness Lab, Assessments, Personalization Engine, Learning Profile Building |
| **Muhammad Rayan Zulfiqar** | Coding Lab, Quick Revision, Personal Code Library, Quick Summary Provision, Learning Analytics |
| **Muhammad Ahmad Nawaz** | AI Tutor, Settings & Preferences, Chat History, PDF Study Workspace, Temporary Chat |

---

## 10. Academic Integrity, Credits & License

This project is original work created by **Muhammad Hissan Saqib**, **Muhammad Rayan Zulfiqar**, and **Muhammad Ahmad Nawaz** (2026).

We gratefully acknowledge the open-source tools, frameworks, and models that power Study Buddy locally:
- **Backend & Persistence:** FastAPI, Uvicorn, Pydantic / pydantic-settings, SQLAlchemy, Alembic, SQLite (WAL & FTS5), `pypdf`, `python-multipart`, `faster-whisper`, `numpy`, `websockets`
- **Frontend:** React, TypeScript, Vite, CodeMirror 6, `react-markdown`, `remark-math`, `remark-gfm`, `rehype-katex`, KaTeX
- **Local AI & Execution Sandboxes:** Ollama, Qwen2.5-Coder (`qwen2.5-coder:3b`), Podman, GCC 14 (`gcc:14`), Python 3.12 (`python:3.12-slim`), Eclipse Temurin Java 25 (`eclipse-temurin:25-jdk`)

Released under the [MIT License](LICENSE).
