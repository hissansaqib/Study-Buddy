# Study Buddy — Frontend, Backend, and Database Technology Comparison

**Document ID:** `docs/P00-T05_STACK_COMPARISON.md`  
**Phase / Activity:** Phase 0, Activity 4 (`P00-T05`)  
**Status:** **Research & Comparison Only — No Technology Formally Selected**  
**Date:** `2026-12-06`

---

## 1. Executive Summary

This document evaluates candidate **frontend**, **backend**, and **database** technologies for **Study Buddy** against the authoritative requirements in `docs/REQUIREMENTS_TRACEABILITY.md` (v1.1), the approved staged MVP scope in `docs/MVP_AND_FULL_COMPLETION_SCOPE.md` and `docs/BLUEPRINT_AMENDMENT_P00-T04-C.md`, and the target machine baseline in `project-reference/03_P00-T01_Reconnaissance_Report.md` (Windows 11 Home, Intel Core i7-13620H, 16 GB RAM, integrated Intel UHD Graphics with no discrete VRAM, Node.js `v24.20.0`, Python `3.10.0`/`3.12.7`/`3.14.3`, Java `25.0.2`, MSYS2 `gcc`/`g++` `14.2.0`).

- **Frontend Candidates Compared:** React + TypeScript, Vue 3 + TypeScript, Svelte + TypeScript.
- **Backend Candidates Compared:** FastAPI (Python), Node.js + TypeScript (Fastify / NestJS).
- **Database Candidates Compared:** SQLite (WAL mode + JSON/JSONB), PostgreSQL.
- **Provisional Shortlist:** **React + TypeScript (Vite)** + **FastAPI (Python)** + **SQLite (WAL mode, SQLAlchemy + Alembic)**, with **Fastify/Node.js + TypeScript** as the primary backend alternative. This recommendation is **provisional** and **not** an approved architectural decision; final selection awaits Phase 0 local LLM benchmarking, code-execution isolation evaluation, editor selection, and toolchain standardization.

---

## 2. Evaluation Criteria & Project Constraints

| Constraint | Source Authority | Impact on Stack Selection |
|---|---|---|
| Modular monolith with backend-owned boundaries | Blueprint §3.1 (`NFR-004`) | UI must never call DB, LLM, or compiler directly; backend needs clean service/repository layers. |
| Local-first & offline usability | Proposal §1, §5 (`NFR-001`, `NFR-002`, `NFR-005`) | Zero runtime CDN dependencies; local asset bundling; zero-config local DB preferred for MVP. |
| Future online deployment compatibility | Proposal §5 (`NFR-003`) | Domain logic must be decoupled from storage adapters so SQLite → PostgreSQL migration is clean later. |
| Local LLM integration & streaming | Proposal §3.1 (`FR-020`, `AI-001`–`AI-006`) | Backend needs async HTTP/SSE streaming, timeouts, cancellation, and structured schema validation. |
| Isolated code-execution boundary | Blueprint §3.8 (`SEC-001`–`SEC-003`) | Backend must orchestrate a separate isolated worker (not in-process execution). |
| 16 GB RAM / integrated GPU | Recon Report §D, §I (`NFR-007`) | Application stack must have low idle RAM/CPU overhead to leave headroom for local LLM inference. |
| BSCS third-semester maintainability | P00-T05 Scope | Clear documentation, strong typing, straightforward debugging, and cohesive tooling. |

---

## 3. Frontend Candidates Comparison

| Criterion | React + TypeScript (Vite) | Vue 3 + TypeScript (Vite) | Svelte + TypeScript (Vite/SvelteKit) |
|---|---|---|---|
| **TypeScript Support** | Mature via `@types/react` & `.tsx` ([React TS Docs](https://react.dev/learn/typescript), accessed `2026-12-06`). | First-class, written in TS; official packages bundle types ([Vue TS Docs](https://vuejs.org/guide/typescript/overview.html), accessed `2026-12-06`). | Built-in via `<script lang="ts">` & `svelte-check` ([Svelte TS Docs](https://svelte.dev/docs/svelte/typescript), accessed `2026-12-06`). |
| **Workspace & Editor Integration** | Largest ecosystem of split-pane, tab, and code-editor wrappers (e.g., Monaco/CodeMirror). | Strong Vite/editor wrappers; slightly smaller third-party split-workspace ecosystem than React. | Cleanest component syntax, but fewer ready-made complex IDE/split-pane libraries. |
| **State & Complexity** | Explicit state/hooks; rich ecosystem (Zustand/TanStack Query) for multi-module sync. | Built-in reactivity + Pinia; very approachable for medium complexity. | Compiler-driven reactivity; low boilerplate, smaller enterprise/academic ecosystem. |
| **Offline / Local Bundling** | Vite bundles all JS/CSS/fonts locally (`NFR-005`). | Vite bundles all assets locally (`NFR-005`). | Vite bundles all assets locally (`NFR-005`). |
| **Testing Ecosystem** | Vitest + React Testing Library + Playwright (industry standard). | Vitest + Vue Test Utils + Playwright. | Vitest + Svelte Testing Library + Playwright. |
| **Learning Curve & BSCS Fit** | Moderate; ubiquitous documentation and AI-agent familiarity. | Low-to-moderate; gentle learning curve. | Low; less familiar to many teams/reviewers. |

**Engineering Judgment:** **React + TypeScript** offers the strongest ecosystem for Study Buddy's desktop-like split-window workspace (`UX-003`) and code-editor integration (`FR-100`), with **Vue 3 + TypeScript** as a strong, ergonomic runner-up.

---

## 4. Backend Candidates Comparison

*Note: The backend application is distinct from the isolated code-execution worker (`SEC-001`), which runs as a separate worker/process.*

| Criterion | FastAPI (Python) | Node.js + TypeScript (Fastify / NestJS) |
|---|---|---|
| **Modular Monolith & Typing** | Strong via Pydantic v2 models, APIRouter modules, and dependency injection. | Strong via TypeScript interfaces, Fastify plugins, or NestJS modules. |
| **Local LLM & Python AI Ecosystem** | **Native:** Direct access to Python AI/ML libraries, Pydantic structured-output validation (`AI-005`), and async HTTP clients. | Requires HTTP bridge to local LLM runtime; lacks native Python AI/ML ecosystem. |
| **Streaming & Cancellation** | Native SSE via `EventSourceResponse` and async generators ([FastAPI SSE Docs](https://fastapi.tiangolo.com/tutorial/server-sent-events/), accessed `2026-12-06`). | Native Node streams / SSE; strong async I/O. |
| **Database & Migrations** | Mature via SQLAlchemy ([SQLAlchemy Docs](https://docs.sqlalchemy.org/), accessed `2026-12-06`) + Alembic ([Alembic Docs](https://alembic.sqlalchemy.org/), accessed `2026-12-06`). | Mature via Prisma, Drizzle, or TypeORM. |
| **Worker Process Orchestration** | `asyncio.subprocess` / `multiprocessing` / job queues for isolated worker invocation. | `child_process` / worker threads for isolated worker invocation. |
| **Environment Fit (Recon)** | Python `3.10.0`, `3.12.7`, `3.14.3` installed; **must pin one interpreter** (`AMB-003`). | Node.js `v24.20.0` & `npm 11.19.0` already installed and clean on `PATH`. |
| **Future Deployment** | Standard ASGI (`uvicorn`/`gunicorn`) containerization. | Standard Node.js containerization. |

**Engineering Judgment:** **FastAPI (Python)** is the strongest fit for Study Buddy's AI-heavy orchestration, structured output validation (`AI-005`), and SSE streaming, provided the project pins a single Python interpreter (`AMB-003`). **Node.js + TypeScript** is a viable alternative if full-stack TypeScript uniformity is prioritized over Python AI ecosystem alignment.

---

## 5. Database Candidates Comparison

| Criterion | SQLite (WAL Mode + JSON/JSONB) | PostgreSQL |
|---|---|---|
| **Local-First & Zero Config** | **Embedded single-file DB; zero daemon/service overhead**—ideal for local MVP. | Requires installing, configuring, and running a background database server. |
| **Concurrency** | WAL mode (`PRAGMA journal_mode=WAL`) enables concurrent reads + 1 serialized writer on local FS ([SQLite WAL Docs](https://www.sqlite.org/wal.html), accessed `2026-12-06`). | Full MVCC with multiple concurrent readers and writers ([PostgreSQL WAL Docs](https://www.postgresql.org/docs/current/wal-intro.html), accessed `2026-12-06`). |
| **JSON & Analytics** | Supports text JSON and binary `JSONB` (introduced in SQLite `3.45.0`) + expression indexes ([SQLite JSONB Docs](https://www.sqlite.org/jsonb.html), accessed `2026-12-06`). | Full ISO SQL/JSON `jsonb` with GIN indexing ([PostgreSQL JSON Docs](https://www.postgresql.org/docs/current/datatype-json.html), accessed `2026-12-06`). |
| **Backup & Portability** | Single-file backup/export and trivial restore (`DATA-004`). | Requires `pg_dump`/`pg_restore` tooling. |
| **Future Online Deployment** | Single-node only; not suited for multi-user cloud concurrency. | **Candidate** for future multi-user online deployment if justified (`NFR-003`). |
| **Hardware Overhead** | Negligible RAM/CPU footprint (leaves RAM for local LLM). | Persistent background service memory overhead. |

**Engineering Judgment & Migration Qualification:** **SQLite (WAL mode)** is ideal for the local-first MVP (`NFR-001`, `NFR-007`, `DATA-004`). While SQLAlchemy and Alembic help manage database access and schema migrations, they do **not** guarantee an effortless migration to PostgreSQL: SQLite `JSONB` and PostgreSQL `jsonb` use mutually incompatible binary layouts, and differences remain in data types/constraints, SQL expressions, concurrency/transaction behavior, and indexing/performance. Any future move to PostgreSQL (a candidate, not mandatory) must be tested against an actual PostgreSQL instance before claiming migration readiness.

---

## 6. Coherent Full-Stack Combinations

| Combination | Architecture & Communication | Local LLM & Code Execution Fit | Main Advantages | Main Disadvantages / Risks |
|---|---|---|---|---|
| **Combo 1 (Provisional Favorite): React + TS \| FastAPI (Python) \| SQLite (WAL)** | Vite-bundled React SPA communicates via REST + SSE with local FastAPI modular monolith; SQLAlchemy + Alembic repositories. | FastAPI calls local LLM runtime via HTTP/SSE with Pydantic validation; spawns isolated code worker via adapter. | Best AI/validation fit; zero-config local DB; minimal RAM overhead; strong split-UI ecosystem. | Two languages (TS + Python); requires pinning one Python interpreter (`AMB-003`). |
| **Combo 2: React + TS \| Fastify/NestJS (Node.js + TS) \| SQLite (WAL)** | Single-language TypeScript stack; React SPA + Fastify/NestJS API + Drizzle/Prisma over SQLite. | Node backend calls local LLM runtime via HTTP/SSE; spawns isolated code worker. | Unified TypeScript types end-to-end; Node `v24.20.0` already clean on `PATH`. | Weaker native Python AI/ML ecosystem; Zod/TS validation instead of Pydantic. |
| **Combo 3: Vue 3 + TS \| FastAPI (Python) \| PostgreSQL** | Vue SPA + FastAPI modular monolith + local PostgreSQL server. | Same as Combo 1 for LLM and worker. | First-class Vue TS ergonomics; production-grade DB from day one. | Unnecessary PostgreSQL server setup/RAM overhead for single-user local MVP. |

---

## 7. Provisional Recommendation & Postponed Decisions

### Provisional Shortlist
- **Provisional Primary Stack:** **React + TypeScript (Vite)** + **FastAPI (Python)** + **SQLite (WAL mode)** via SQLAlchemy + Alembic.
- **Provisional Secondary Alternative:** **React + TypeScript (Vite)** + **Fastify (Node.js + TypeScript)** + **SQLite (WAL mode)**.
- **Why Provisional:** This is **not** an approved architecture decision. Final selection depends on:
  1. **Phase 0, Activity 5:** Local LLM runtime and model benchmarking on the 16 GB RAM / integrated-GPU machine (`AMB-002`).
  2. **Phase 0, Activity 6:** Code-execution isolation evaluation on Windows 11 Home (`AMB-001`).
  3. **Phase 0, Activity 7:** Explicit Python interpreter standardization (`3.10.0` vs. `3.12.7` vs. `3.14.3`, `AMB-003`) and C++/Java toolchain rules.
  4. **Phase 0, Activity 8:** Code editor component selection (e.g., Monaco vs. CodeMirror) and OneDrive/storage path strategy (`AMB-004`).
---

## 8. Risks and Open Questions

1. **OneDrive & Active SQLite Database Placement (`AMB-004`):** The project workspace resides under `C:\Users\HISSAN\OneDrive\Desktop\Study Buddy AI Project`. SQLite in WAL mode relies on companion `-wal` and `-shm` files and local filesystem locking; placing an active database inside a cloud-synchronized folder risks sync conflicts, locked files, or inconsistent copies. *(Note: OneDrive's actual sync state on this machine remains unverified.)* **Provisional mitigation:** Store the active database in a local application-data directory outside OneDrive, and use OneDrive or another user-selected folder only for controlled backup/export (`DATA-004`).
2. **Python Interpreter Standardization (`AMB-003`):** Three Python installations (`3.10.0`, `3.12.7` MSYS2, `3.14.3`) coexist; Phase 0, Activity 7 must pin one explicit interpreter.
3. **SQLite Concurrency & Future Multi-User Needs:** SQLite WAL supports concurrent reads with one serialized writer; future multi-user deployment would require evaluating PostgreSQL or another client-server DB.
4. **PostgreSQL Migration Assumptions:** ORM/migration tooling does not eliminate dialect, JSONB, constraint, or concurrency differences; actual PostgreSQL testing is required before any future migration.
5. **Local LLM Resource Requirements (`AMB-002`):** Pending **Phase 0, Activity 5** benchmarking on the 16 GB RAM / integrated-GPU machine.
6. **Code-Execution Isolation (`AMB-001`):** Pending **Phase 0, Activity 6** evaluation on Windows 11 Home.
7. **Editor & Storage Strategy:** Pending **Phase 0, Activity 8** (and formal ADRs in **Phase 0, Activity 9**).

---

## 9. Sources Consulted

| Source Title | URL | Access Date |
|---|---|---|
| React Docs — Using TypeScript | `https://react.dev/learn/typescript` | `2026-12-06` |
| Vue.js Docs — Using Vue with TypeScript | `https://vuejs.org/guide/typescript/overview.html` | `2026-12-06` |
| Svelte Docs — TypeScript | `https://svelte.dev/docs/svelte/typescript` | `2026-12-06` |
| FastAPI Docs — Server-Sent Events (SSE) | `https://fastapi.tiangolo.com/tutorial/server-sent-events/` | `2026-12-06` |
| SQLAlchemy Official Documentation | `https://docs.sqlalchemy.org/` | `2026-12-06` |
| Alembic Official Documentation | `https://alembic.sqlalchemy.org/` | `2026-12-06` |
| SQLite Docs — Write-Ahead Logging (WAL) | `https://www.sqlite.org/wal.html` | `2026-12-06` |
| SQLite Docs — The JSONB Format | `https://www.sqlite.org/jsonb.html` | `2026-12-06` |
| PostgreSQL Docs — Write-Ahead Logging (WAL) | `https://www.postgresql.org/docs/current/wal-intro.html` | `2026-12-06` |
| PostgreSQL Docs — JSON Types | `https://www.postgresql.org/docs/current/datatype-json.html` | `2026-12-06` |
