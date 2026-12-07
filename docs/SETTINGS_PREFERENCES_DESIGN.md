# Study Buddy — Settings and Preferences Architecture & Design

**Document ID:** `docs/SETTINGS_PREFERENCES_DESIGN.md`  
**Phase / Task:** `P17-T01` — Design Settings and Preferences Architecture  
**Status:** Design Complete (Pending Review before Implementation)  
**Date:** `2026-12-07`  
**Starting Commit:** `62c8b27` (`P16-T05: Verify learning analytics and close phase 16`)

---

## 1. Objective & Scope

Phase 17 — **Settings and Preferences** consolidates Study Buddy's existing student preferences, local AI status/diagnostics, storage & backup controls, and UI/accessibility preferences into a cohesive, secure `/settings` experience—without duplicating configuration sources, weakening sandbox security, or introducing unnecessary database migrations.

> **ADR Assessment:** No new ADR is required. The design preserves `ADR-001`–`ADR-009` (local-first SQLite + FastAPI, no cloud AI fallback, `ADR-008` backup/workspace separation).

---

## 2. Current Infrastructure & Configuration Boundaries

A strict boundary separates **User Preferences** (persisted per active student in SQLite `student_settings` / `students`) from **Runtime / Administrator Settings** (environment-controlled via `STUDY_BUDDY_*` in `backend/app/config.py`):

| Category | Current Source | Owner | Mutability in `/settings` |
|---|---|---|---|
| **Student Identity** | `students` (`display_name`, `is_active`) | Student | `display_name` editable via `PATCH /api/student`. |
| **Learning & UI Preferences** | `student_settings` (`theme`, `preferred_explanation_style`, `preferred_difficulty`, `preferred_language`) | Student | Editable via `GET/PATCH /api/settings`. |
| **Workspace & Backup Paths** | `student_settings` (`workspace_dir`, `backup_dir`) | Student | Editable via `PATCH /api/settings` with safe path validation. |
| **Local AI Runtime** | `backend/app/config.py` (`ollama_base_url`, `ollama_model`, `ollama_timeout_seconds`) + `ai_admission` (`max_active=1`) | Runtime / Env (`STUDY_BUDDY_*`) | **Read-only status + explicit diagnostic test** via `GET /api/ai/status` and `POST /api/ai/test`. |
| **Database & Sandbox Security** | `storage_paths.py` (`STUDY_BUDDY_DATA_DIR`, `db_path`) & `execution_adapter.py` | Runtime / Admin | **Strictly read-only / non-weakening** (users cannot disable sandbox isolation or override `db_path` from UI). |

---

## 3. Detailed Functional & Security Design

### 3.1 Student & Learning Preferences
Reuses `Student` and `StudentSettings` without adding new tables or columns for MVP:
- **Display Name:** `students.display_name` (`1–120` chars, trimmed, non-empty).
- **Preferred Language:** `cpp` | `python` (drives Recommendations, Personalized Revision cold-start, and Tutor defaults).
- **Preferred Difficulty:** `beginner` | `intermediate` | `advanced`.
- **Explanation Style:** `concise` | `balanced` | `detailed` (drives Tutor & Lecture prompts).
- **Learning Module Behavior (Informational + Existing Defaults):**
  - Displays clear, honest summaries of how Revision (`24h` cooldown, neutral activity), Hints (`1→4` progressive disclosure with Level 4 confirmation), and Assessments work—without inventing unbacked toggle columns that would require a schema migration.

### 3.2 Local AI Configuration & Runtime Status
- **Read-Only Runtime Inspection:** Displays current local provider (`Ollama`), active model name (`ollama_model`), bounded timeout (`ollama_timeout_seconds`), concurrency limit (`max_active = 1`), and live availability (`GET /api/ai/status`).
- **Explicit Diagnostic Test:** **"Test Local AI"** button invokes `POST /api/ai/test` on user demand only.
- **Offline & No-Cloud-Fallback Guarantee:** Clearly states *"Local AI only — no cloud AI fallback. Core curriculum, Coding Lab, Quick Revision, and Analytics work 100% offline."*
- **Security:** Never exposes internal environment secrets or allows arbitrary `ollama_base_url` SSRF overrides from the browser.

### 3.3 Application & Accessibility Settings
- **Theme:** `system` | `light` | `dark` (persisted to `student_settings.theme` and synced with `data-theme` attribute).
- **UI & Editor Accessibility:** Documents keyboard navigation, high-contrast Dark/Light tokens, and CodeMirror 6 defaults used in Coding Lab.

### 3.4 Storage, Backup & Privacy Controls
- **Backup Export:** Reuses `POST /api/backup` (`VACUUM INTO` + SHA-256 `manifest.json` `.zip` in `backup_dir` or default local backup folder) with clear feedback (`filename`, `size_bytes`, `asset_count`, `created_at_utc`).
- **Restore Safety:** Explains staged restore verification (manifest, checksums, traversal check, `PRAGMA integrity_check`) and pre-restore safety copy (`restore_service.py` / CLI).
- **Privacy & Data Lifecycle Summary:**
  - **Persistent:** Local student profile, settings, curriculum progress, immutable `LearningEvent`s, derived `LearningProfile`, `CodeLibraryEntry` snippets, and permanent topic chats.
  - **Ephemeral:** Temporary Chat (`/temp-chat`) transcripts are in-memory only and never persisted unless explicitly approved as distilled insights.
  - **Browser Storage:** Only UI theme preference (`THEME_STORAGE_KEY`) is stored locally in browser `localStorage`; zero private code, chat text, or profile records are stored in browser storage.

### 3.5 Validation & Security Safeguards
- **Strict Schemas (`ConfigDict(extra="forbid")`):** Tighten `StudentUpdate` and `SettingsUpdate` in `backend/app/schemas/student.py` to reject unknown fields.
- **Safe Path Validation:** Validate `workspace_dir` and `backup_dir` against null bytes (`\x00`), control characters, and relative traversal segments (`..`) while preserving platform-appropriate absolute paths or `null` (default).
- **Active-Student Ownership:** All endpoints resolve the active local student via `get_local_student(db)`; no arbitrary `student_id` accepted.
- **Sanitized Errors:** Never return raw stack traces, SQL strings, or internal environment variables in HTTP responses.

---

## 4. Persistence & API Architecture

### 4.1 Persistence Decision: Zero New Migrations
**No new database tables or Alembic migrations are needed for Phase 17 MVP** (`0008_code_library` remains head).

### 4.2 API Endpoints (Reuse + Minimal Read-Only Summary)
1. **Reused Existing Endpoints:**
   - `GET /api/student`, `PATCH /api/student`
   - `GET /api/settings`, `PATCH /api/settings`
   - `GET /api/ai/status`, `POST /api/ai/test`
   - `POST /api/backup`
2. **Proposed New Read-Only Runtime Summary Endpoint (`GET /api/settings/runtime`):**
   - Guarded by active-student check (`404 STUDENT_NOT_FOUND` if missing).
   - Returns sanitized, non-secret runtime metadata (`ollama_model`, `ollama_timeout_seconds`, `ai_max_active`, `has_custom_workspace_dir`, `has_custom_backup_dir`, `cloud_ai_fallback_enabled: false`, `sandbox_isolation_enforced: true`) without exposing raw host filesystem internals or secrets.
3. **Optional Reset-to-Defaults (`POST /api/settings/reset`):**
   - Explicitly resets `StudentSettings` preferences (`theme="system"`, `preferred_explanation_style="balanced"`, `preferred_difficulty="beginner"`, `preferred_language="python"`, `workspace_dir=None`, `backup_dir=None`) without touching learning history, profile, or code library.

---

## 5. Frontend Design (`/settings`)

Upgrade `frontend/src/components/SettingsPage.tsx` into a structured, accessible settings workspace organized into clear panels:
1. **Student Identity & Learning Preferences:** `display_name`, `preferred_language`, `preferred_difficulty`, `preferred_explanation_style`, with dirty-state indicator, validation feedback, **Save Settings**, and **Reset to Defaults** (with inline confirmation).
2. **Appearance & Accessibility:** `theme` selector (`system` / `light` / `dark`) synced immediately on save.
3. **Local AI Runtime Status:** Live status badge (`Online`, `Model Unavailable`, `Offline`), active model & timeout display, and explicit **"Test Local AI"** diagnostic button.
4. **Storage, Backup & Privacy:** `workspace_dir` and `backup_dir` preference inputs, **"Create Local Backup"** button calling `POST /api/backup` (with confirmation and result summary), and a clear **Persistent vs. Temporary Data** privacy notice.
5. **States:** Explicit `loading`, `error` + `Retry`, and `offline` states via `StatusState.tsx`.

---

## 6. Testing & Acceptance Criteria

- **Backend & API Tests (`test_student_settings_api.py` + `test_settings_runtime_api.py`):**
  - `extra="forbid"` rejection on `StudentUpdate` and `SettingsUpdate`.
  - Path traversal / null-byte rejection on `workspace_dir` and `backup_dir`.
  - `GET /api/settings/runtime` active-student scoping and non-exposure of secrets/cloud fallback.
  - `POST /api/settings/reset` restores defaults without mutating `LearningEvent` or `LearningProfile`.
  - Existing `POST /api/backup` and `/api/ai/{status,test}` regression.
- **Frontend Tests (`shell.test.ts` + `npm run build`):**
  - Typed `fetchRuntimeSettings`, `resetSettings`, `patchStudent`, `createLocalBackup`, `fetchAiStatus`, and `runAiDiagnosticTest` client tests.
  - Validation helpers for path inputs and display name.
  - Clean `tsc -b && vite build`.

---

## 7. Bounded Phase 17 Task Breakdown

| Task ID | Title | Key Deliverables |
|---|---|---|
| `P17-T01` | Design Settings and Preferences architecture | `docs/SETTINGS_PREFERENCES_DESIGN.md`, `FEATURE_STATUS.md`, `IMPLEMENTATION_LOG.md` |
| `P17-T02` | Harden Settings schemas & runtime/reset backend service | Strict `extra="forbid"`, safe path validation, `settings_service.py`, unit tests |
| `P17-T03` | Implement Settings runtime & reset API endpoints | `GET /api/settings/runtime`, `POST /api/settings/reset`, API tests |
| `P17-T04` | Upgrade Settings & Preferences frontend (`/settings`) | Upgraded `SettingsPage.tsx`, typed client methods, `shell.test.ts`, clean `vite build` |
| `P17-T05` | Final verification & Phase 17 exit gate | Full backend/frontend/build regression, privacy/backup/migration audit, Phase 17 closure |
