# Study Buddy — Code Editor and Local Storage/File Strategy Evaluation

**Document ID:** `docs/P00-T09_EDITOR_AND_STORAGE_EVALUATION.md`  
**Phase / Activity:** Phase 0, Activity 8 (`P00-T09`)  
**Status:** **Research & Evaluation Complete — No Packages Installed or Decisions Formally Approved**  
**Date:** `2026-12-06`

---

## 1. Executive Summary

This document evaluates embeddable code editors (**Monaco Editor** vs. **CodeMirror 6**) and local data/file storage, Windows path placement, and backup/restore strategies for **Study Buddy**.

- **Provisional Editor Recommendation:** **CodeMirror 6** as the primary candidate (modular, tree-shakable architecture and native DOM semantics), with **Monaco Editor** as the fallback if VS Code-style diffing (`FR-111`) and familiarity outweigh its monolithic, web-worker-based architecture. Actual production bundle size and runtime resource use must be measured during implementation and integrated benchmarking.
- **Provisional Storage & Path Recommendation:** Hybrid **SQLite (WAL mode)** for structured relational records + **local filesystem** for user-managed code projects and large assets, with **`%LOCALAPPDATA%\StudyBuddy`** as a **provisional** default for application-managed data (outside OneDrive), configurable paths (`NFR-008`), and a coordinated **`VACUUM INTO`** + workspace-snapshot backup/restore (`DATA-004`).

---

## 2. Requirements and Design Constraints

- **Editor (`FR-100`, `FR-103`, `UX-001`–`UX-003`, `NFR-005`):** Embedded in React + TypeScript, syntax highlighting for C++, Python, and future Java, diagnostics display (`FR-101`), Dark/Light themes (`UX-002`), split-window layout (`UX-003`), and 100% offline asset bundling (`NFR-005`).
- **Storage & Privacy (`DATA-001`–`DATA-008`, `NFR-008`):** Local persistence of profile, attempts, permanent chats, summaries, settings, and code library; ephemeral temporary chats (`DATA-005`); immutable source attempts separate from derived projections (`DATA-003`); verified backup/restore (`DATA-004`).
- **Environment (`P00-T01`, `P00-T05`, `P00-T06`):** Windows 11 Home, 16 GB RAM (tight when `qwen2.5-coder:7b` is loaded), workspace inside `C:\Users\HISSAN\OneDrive\Desktop\Study Buddy AI Project` (OneDrive sync state unverified).

---

## 3. Editor Comparison Table

| Criterion | Monaco Editor | CodeMirror 6 |
|---|---|---|
| **Official Docs & License** | [Monaco Site](https://microsoft.github.io/monaco-editor/), MIT | [CodeMirror 6 Site](https://codemirror.net/), MIT |
| **React / TS Integration** | Good (`@monaco-editor/react` or direct) | Good (`@uiw/react-codemirror` or direct `@codemirror/view`) |
| **C++ / Python / Java Highlighting** | Built-in Monarch tokenizers | Modular Lezer parsers (`@codemirror/lang-cpp`, `lang-python`, `lang-java`) |
| **Language Services / Diagnostics** | Built-in TS/JS only; C++/Python/Java require external LSP or backend compiler diagnostics | No built-in LSP; displays backend compiler/AI diagnostics cleanly via `@codemirror/lint` |
| **Architecture** | Monolithic, VS Code-derived architecture with built-in web workers | **Modular, tree-shakable** extension packages |
| **Accessibility & Keyboard** | Browser-based DOM line rendering + hidden textarea; dedicated `F1` screen-reader mode | Native browser DOM semantics; predictable standard focus/selection |
| **Theming & Offline Bundling** | Dark/Light themes; requires bundling web workers locally | Native CSS/extension Dark/Light themes; standard Vite bundling |

*Note: Neither editor includes a C++, Python, or Java compiler, debugger, or full IntelliSense out of the box; syntax highlighting alone does not provide semantic analysis. Compiler diagnostics (Phase 8) and AI diagnostics (Phase 13) must be integrated by Study Buddy.*

---

## 4. Editor Recommendation

- **Primary Candidate:** **CodeMirror 6** — modular, tree-shakable architecture suited to offline Vite bundling (`NFR-005`) and clean `@codemirror/lint` integration for compiler/AI diagnostics. Actual production bundle size and runtime RAM/CPU behavior alongside `qwen2.5-coder:7b` must be measured during implementation and integrated benchmarking.
- **Fallback Candidate:** **Monaco Editor** — viable if Phase 13 side-by-side diffing (`FR-111`) or VS Code keybinding parity is prioritized over its monolithic web-worker architecture.

---

## 5. Storage Architecture Comparison

| Approach | Strengths | Weaknesses | Fit for Study Buddy |
|---|---|---|---|
| **SQLite + File-Backed Content (Recommended)** | Relational integrity, ACID transactions, fast queries for analytics, clean separation of large source files | Requires keeping DB metadata and file paths synchronized | **Best fit** for structured records + multi-file code workspaces |
| **SQLite Only (Blobs in DB)** | Single-file portability | Bloats DB file, complicates external compiler/container mounts | Suitable only for small snippets, not multi-file projects |
| **JSON Files Only** | Zero schema setup | No ACID transactions across records, poor analytics querying, high corruption risk | **Rejected** (violates Blueprint §3.2 & `DATA-002`) |

---

## 6. Proposed Data / File Ownership Model

1. **Authoritative Persisted Records (SQLite WAL):** Student profile, explicit/inferred preferences, curriculum/content versions, permanent topic chats, immutable learning events/attempts (`DATA-003`), assessment definitions/results, code-library metadata, and revision sessions.
2. **Derived / Recomputable Data (SQLite Projections):** Multidimensional mastery scores, recurring-mistake aggregations, and recommendation caches (rebuildable from immutable attempts).
3. **User-Managed Files (Local Filesystem):** Coding Lab workspaces, Personal Code Library multi-file projects (`FR-120`), and future imported learning resources, referenced by relative path + checksum in SQLite.
4. **Temporary Runtime Files (OS Temp / Disposable Run Dirs):** Ephemeral per-run execution workspaces (`SEC-002`) and in-memory-only Temporary Chat state (`DATA-005`: transcripts never persisted to DB or disk). Minimal structured educational insights may be extracted (`DATA-007`) only under explicit user control/confirmation (`DATA-008`), without retaining the temporary transcript.

---

## 7. Windows Path and OneDrive Considerations

- **Application-Managed Data (Provisional Default):** `%LOCALAPPDATA%\StudyBuddy\data\` (outside `OneDrive\Desktop\`) is recommended as a **provisional** default for the active SQLite WAL database and internal config. SQLite WAL mode uses `-wal` and `-shm` companion files and local filesystem locking ([SQLite WAL](https://www.sqlite.org/wal.html), accessed `2026-12-06`); placing an active DB in a cloud-synced folder risks sync conflicts or corruption. *(OneDrive's actual sync status remains unverified.)*
- **User-Managed Code Workspaces:** User-managed Coding Lab projects and Personal Code Library files (`FR-120`) may deserve a separate, user-configurable directory (e.g., `Documents\StudyBuddy` or `D:\StudyBuddyWorkspaces` via `FR-170`, `NFR-008`) rather than being placed automatically inside application-managed `%LOCALAPPDATA%`.
- **Backup/Export Destinations:** Explicit user-selected folder (including OneDrive or external drives if desired).
- **Path & Failure Handling:** Validate path writability and free disk space before writes; handle missing referenced files or disk-full errors gracefully without corrupting SQLite transactions.

---

## 8. Backup and Restore Strategy

- **Database Snapshot Trade-Off:** `VACUUM INTO` ([SQLite VACUUM](https://www.sqlite.org/lang_vacuum.html), accessed `2026-12-06`) creates a compact, transactionally consistent DB snapshot; the Online Backup API ([SQLite Backup](https://www.sqlite.org/backup.html)) supports incremental live copying. **Neither mechanism independently snapshots external workspace files.**
- **Coordinated Backup Procedure (`DATA-004`):** To ensure DB metadata and external workspace files correspond to the exact same logical state:
  1. Acquire an application-level backup lock that temporarily pauses **both** database mutations affecting workspace metadata/file references **and** workspace-file mutations for the entire snapshot-and-copy window (practical for a single-user local MVP; immutable/versioned snapshots are an alternative if non-blocking backups are ever needed).
  2. Capture the SQLite snapshot via `VACUUM INTO` into a temporary staging directory.
  3. Copy the corresponding workspace files into staging.
  4. Build `manifest.json` recording: backup format/version, application version, DB schema version, backup timestamp, DB snapshot filename/size/SHA-256 checksum, and workspace files with safe relative paths, sizes, and SHA-256 checksums. Missing DB-referenced files or unexpected/orphaned files are flagged before finalizing.
  5. Package into `.zip` and validate archive integrity before declaring success; release the backup lock.
  6. Clean up temporary snapshot files safely after success or failure.
- **Validated Restore Procedure:**
  1. Verify `.zip` archive integrity and reject unsafe extraction paths (absolute paths or `..` path traversal).
  2. Extract into a staging directory; validate `manifest.json`, DB snapshot SHA-256 checksum, `PRAGMA integrity_check`, and schema compatibility.
  3. Verify all workspace-file SHA-256 checksums and confirm every DB-referenced workspace file exists.
  4. Preserve the previous installation until all staged validations pass; if any check fails, abort and clean up staging without touching the active data. Multi-file + DB replacement is **not** assumed to be automatically atomic—keep a pre-restore safety copy so a failed switch can be rolled back cleanly.

---

## 9. Risks and Unresolved Decisions

1. **OneDrive Sync State (`AMB-004`):** Unverified whether OneDrive is actively syncing the project workspace.
2. **CodeMirror 6 vs. Monaco Final Choice:** Deferred to Phase 0 Activity 9 ADR.
3. **Disk-Full & Partial-Restore Edge Cases:** Must be covered by Phase 2 backup/restore tests (`DATA-004`).

---

## 10. Official Documentation References

*(All accessed `2026-12-06`)*
1. Monaco Editor Official Site: `https://microsoft.github.io/monaco-editor/`
2. CodeMirror 6 Official Site: `https://codemirror.net/`
3. SQLite Write-Ahead Logging (WAL): `https://www.sqlite.org/wal.html`
4. SQLite `VACUUM` & `VACUUM INTO`: `https://www.sqlite.org/lang_vacuum.html`
5. SQLite Online Backup API: `https://www.sqlite.org/backup.html`

---

## 11. Recommended Next Steps

1. Proceed to **Phase 0, Activity 9** (Create initial Architectural Decision Records in `docs/DECISIONS.md`) once `P00-T09` is reviewed.
2. Complete **Phase 0, Activity 10** (Project-wide non-functional acceptance criteria).
