# AGENTS.md — Study Buddy Coding Agent Rules

**Project:** Study Buddy — An AI-Powered Personalized Programming Learning Companion (Local-first modular monolith).

## 1. Mandatory Startup Reading
Before editing any code, read:
- `README.md`
- `docs/FEATURE_STATUS.md`
- `docs/ARCHITECTURE.md`
- `docs/DECISIONS.md`
- `docs/DEVELOPMENT_CONVENTIONS.md`
- Latest entries in `docs/IMPLEMENTATION_LOG.md`
Inspect the actual repository tree and `git status` before making changes.

## 2. Immutable Reference Rules
- `project-reference/` is **strictly read-only**. Never modify files inside `project-reference/`.
- Do not silently drop requirements or alter the approved Alternative C MVP scope (`docs/BLUEPRINT_AMENDMENT_P00-T04-C.md`).

## 3. Approved Architecture & Boundaries
- **Modular Monolith:** React + TypeScript + Vite (`frontend/`) ↔ FastAPI on CPython `3.12.10` (`backend/`) ↔ SQLite WAL + Alembic (`%LOCALAPPDATA%\StudyBuddy\data\study_buddy.db`).
- **Strict Dependency Direction:** UI must never call SQLite, Ollama, or compilers directly.
- **Out-of-Process Execution:** Student code must never run in-process in the FastAPI backend.
- **No Cloud Fallback:** Local AI only; never silently fall back to external AI APIs.

## 4. Scope, Testing & Reporting Discipline
- **One Task at a Time:** Implement only the assigned task; no unrelated refactoring or silent stack changes.
- **Verification Required:** A task is complete only after running relevant build/typecheck/unit/integration checks and observing them pass. Never claim a test passed if it was not run.
- **Documentation & Git:** Update `docs/IMPLEMENTATION_LOG.md` (and affected `docs/` files) after each verified task, then create a clean Git checkpoint.
