# Study Buddy — Integrated Workspace Gap Analysis & Implementation Roadmap

**Task ID:** `UX-01` / `UX-01-FINALIZE`  
**Baseline Commit:** `e34d0c8` (`P3: Harden runtime health checks and frontend API errors`)  
**Status:** Approved Audit & Roadmap Baseline (Ready for `WS-01` Authorization)  
**Scope:** Documentation & Gap Analysis Only (No Source Code, Schema, or Migration Changes)

---

## 1. Existing Capability Audit (Verified Ground Truth at `e34d0c8`)

All findings below are grounded directly in the current repository (`backend/`, `frontend/`, `docs/`) and the live P4 end-to-end browser smoke test (16/16 modules inspected in Google Chrome with live Ollama `qwen2.5-coder:7b`).

### 1.1 Backend Reality
- **Framework & Database:** FastAPI (`backend/app/main.py`) + SQLite WAL + Alembic at head `0008_code_library` (26 application tables + `alembic_version`). Automated suite: `183` passing, `1` skipped.
- **Health & Error Handling:** `GET /api/health` (`backend/app/api/health.py`) verifies live read-only SQLite connectivity, `alembic_version` readability, and `schema_ready` against migration head.
- **Local AI Engine:** `OllamaProvider` (`backend/app/services/llm_provider.py`) with JSON mode (`"format": "json"`), `AIAdmissionController(max_active=1)` (note: no backend-wide occupancy endpoint exists yet), `PromptTemplateRegistry`, `AIModelContentOutput` separated from backend-constructed `AITaskResponse` + `AIProvenance` (`backend/app/schemas/ai.py`), and privacy-aware `log_ai_event()`.
- **Curriculum & Tutor Coupling:** `TopicConversation` and `GeneratedLecture` (`backend/app/models/ai_tutor.py`) both have `topic_id: Mapped[str] = mapped_column(..., nullable=False)` FK to `topics.id`. `backend/app/api/tutor.py` enforces `_require_active_topic(db, payload.topic_slug)` on `/explain`, `/lectures`, and `/conversations`.
- **Evidence & Analytics Engine:** `LearningEvent` (`backend/app/models/learning_event.py`) already defines nullable `topic_id` and `concept_id` FKs and supports all 10 canonical event types (`CANONICAL_EVENT_TYPES` in `backend/app/schemas/learning_event.py`), including `assessment.mcq.attempted`, `assessment.conceptual.attempted`, `assessment.output_prediction.attempted`, `assessment.code_tracing.attempted`, `coding.execution.attempted`, `coding.debugging.attempted`. Post-commit deterministic derivation (`learning_profile_derivation.py`) cleanly separates `THEORETICAL_DIMENSIONS` vs. `PRACTICAL_DIMENSIONS` and language slots (`python`, `cpp`, `NULL`), and guards `ConceptMasteryRecord` with `if ev.concept_id is not None:`. `analytics_service.py` counts scalar `LearningEvent` activity regardless of `topic_id` nullability while keeping canonical `topics_total`/`concepts_total` isolated.
- **Observed P4 Runtime Limitations:**
  - Host has no Podman/Docker via WSL2 installed → `ContainerExecutionAdapter` (`backend/app/services/execution_adapter.py`) fails closed with `sandbox_unavailable` (`503`).
  - Cold-start Ollama inference on `POST /api/cross-language/compare` hit `ai_timeout` at ~19s during P4 before falling back cleanly to deterministic output; warm calls succeeded.

### 1.2 Frontend Reality
- **Navigation Shell:** `frontend/src/App.tsx` + `frontend/src/routes.ts` renders a flat static sidebar with **14 standalone routes** (`Dashboard`, `Learning Topics`, `Cross-Language`, `AI Tutor`, `Temporary Chat`, `Assessments`, `Coding Lab`, `Code Library`, `Quick Revision`, `Learning Analytics`, `Learning Profile`, `Recommendations`, `Chat History`, `Settings`).
- **State Management:** Page-local React state; `App.tsx` holds only `pathname`, `theme`, `backend` health, `student`, `settings`, and one-way in-memory `pendingLabHandoff` (`CodingLabHandoff`). Automated suite: `29/29` frontend tests + `tsc -b && vite build` clean.
- **Reusable Components:** `CodeMirrorEditor.tsx`, `HintPanel.tsx`, `StatusState.tsx`, unified `parseApiErrorResponse()` in `frontend/src/api/client.ts`.
- **Observed P4 DOM Advisories:** Minor accessibility advisories on some existing form fields missing `id`/`name` or `<label>` associations.

---

## 2. Complete 17-Module Integration Matrix

### 2.1 Architectural Role Classification
- **Background Services (Not Standalone Destinations):** **#2 Local AI Engine** (plus backend `learning_event_service`, `learning_profile_derivation`, `execution_adapter`).
- **Core Workspace Capabilities (Integrated into 3-Pane `/`):** **#1 Dashboard** (Landing View), **#3 AI Concept Tutor**, **#4 Permanent Topic Chats**, **#5 Temporary AI Chat**, **#8 Assessment Center**, **#9 Hint System**, **#10 Coding Lab** (Coding Drawer), **#11 AI Code Analyzer** (future contextual drawer/action), plus contextual slices of **#6**, **#7**, **#12**, **#13**, **#14**, **#15**.
- **Preserved Full-View Secondary Destinations (Deep-Links & Top-Bar / Drawer Access):** **#6 Learning Profile** (`/profile`), **#7 Personalization Engine** (`/recommendations`), **#12 Personal Code Library** (`/code-library`), **#13 Cross-Language Learning** (`/cross-language`), **#14/#15 Quick & Personalized Revision** (`/revision`), **#16 Learning Analytics** (`/analytics`), **#17 Settings & Preferences** (`/settings`), plus `/topics`.

### 2.2 Full 17-Module Matrix

| # | Module | Existing Status (Codebase Evidence) | New Workspace Placement | Student Access Mechanism | Consuming Workflows | Required Frontend Changes | Required Backend / API Changes | Dependencies & Blockers |
|---|---|---|---|---|---|---|---|---|
| 1 | **Dashboard** (`/`) | **Not implemented** (placeholder `StatusState` in `App.tsx` / `routes.ts`) | `/` Workspace Landing View ("Today's Focus" when no chat is active) + Top Bar health/progress summary | Default entry route `/` & Home button | Workflows A, G | Replace placeholder with 3-pane workspace shell + "Today's Focus" landing cards using existing APIs | Optional aggregate overview endpoint later (not needed for `WS-01`) | Depends on `WS-01` workspace shell |
| 2 | **Local AI Engine** (`/api/ai/*`) | **Implemented & live-verified** (`OllamaProvider`, `ai_admission` `max_active=1`, `PromptTemplateRegistry`, `AITaskResponse`) | **Background Service** (Client-scoped Global AI Status Pill in Top Bar) | Automatic behind Tutor, Temp Chat, Hints, Assessments, Explain actions; explicit test in `/settings` | All AI workflows (A–G) | Add client-instance AI status pill + response-derived `ai_busy`/offline/timeout handling (`WS-01`, zero polling) | Add strict schemas for MCQ `question_generation` / topic detection (`WS-02`/`WS-04`); backend-wide occupancy deferred | Single-slot `max_active=1` contention; cold-start timeout |
| 3 | **AI Concept Tutor** (`/tutor`) | **Implemented & live-verified** (`TutorPage.tsx`, `/api/tutor/{explain,lectures}`) | **Center Workspace** (Primary Lecture & Concept Explanation stream) | Composer quick actions (`Generate Lecture`), inline Q&A, Curriculum Explorer | Workflows A, B, E, F | Reuse `TutorPage` APIs/logic inside Center Stream + Context Strip in `WS-01`; unlock open-topic input in `WS-02` | Allow open/arbitrary topics (`topic_id` nullable), profile/mistake-aware `ai_context.py`, lecture-to-conversation linking (`0009_*`) | Open-topic tutoring blocked on `0009_open_topic_workspace` |
| 4 | **Permanent Topic Chats** (`/tutor`, `/chat-history`) | **Implemented & live-verified** (`TopicConversation`, `TopicMessage`, `TopicConversationSummary`, `ChatHistoryPage.tsx`) | **Left Panel** (history + search) + **Center Workspace** (active thread) | `+ New Learning Chat`, Left Panel click, `Ctrl/Cmd+K` search | Workflows A, B, C | Integrate `listConversations`, `createConversation`, `listConversationMessages`, `sendConversationMessage`, `summarizeConversation` in `WS-01`; add backend search/auto-title/rename in `WS-02` | Add `q`/`language_slug` search on `GET /api/tutor/conversations`, `PATCH /api/tutor/conversations/{id}` (rename), auto-title, nullable `topic_id` + open-topic descriptor (`0009_*`) | Open-topic & rename blocked on `WS-02` / `0009_*` |
| 5 | **Temporary AI Chat** (`/temp-chat`) | **Implemented & live-verified** (`TempChatPage.tsx`, `/api/temp-chat/{reply,extract-insights,approve-insights}`) | **Right Contextual Panel** (`Temp Chat` tab) | Right Panel tab (`Ctrl/Cmd+.`) or `"Ask Temp Chat"` action on any center message | Workflow C | Embed ephemeral chat in Right Panel with `"Ephemeral — Not Saved"` badge, max 20 turns, & insight approval flow | Allow optional free-form `topic_title`/`language_slug` on `/api/temp-chat/*` in `WS-02` | None (stateless privacy already verified) |
| 6 | **Learning Profile** (`/profile`) | **Implemented & verified** (`ProfilePage.tsx`, `/api/profile/*`, 6 SQLite tables) | **Right Panel (`Progress & Context` tab)** + preserved `/profile` full view | Right Panel tab for mastery & profile summary; Top Bar link for full `/profile` | Workflows A, B, E, F, G | Render `/api/profile` summary & separated conceptual/Python/C++ mastery in Right Panel; preserve `ProfilePage.tsx` | Expose concept-level mastery lookup by `concept_slug[]` + language for `WS-03`; keep `concept_id=NULL` excluded from `ConceptMasteryRecord` | None for `WS-01` |
| 7 | **Personalization Engine** (`/recommendations`) | **Implemented & live-verified** (`RecommendationsPage.tsx`, `/api/recommendations/*`, 5-tier rules) | **Landing View + Right Panel (`Progress & Context` tab)** + preserved `/recommendations` | Contextual next-step cards + Landing View | Workflows A, B, E, G | Render contextual recommendation cards in Landing View & Right Panel with real action triggers | Support launching recommendations directly into workspace actions (lecture, revision, coding challenge) | None |
| 8 | **Assessment Center** (`/assessments`) | **Not implemented** (placeholder route only; `LearningEvent` contract & derivation weights exist) | **Center Workspace** (Contextual Modal / Expanded Drawer + Timeline Result Card) | Composer chips (`MCQ Check`, `Predict Output`, `Coding Challenge`) — disabled/labeled until `WS-04`/`WS-05` | Workflows D, E, G | Build Assessment Modal/Drawer UI for all 3 modes + Feedback Panel (`WS-04`/`WS-05`) | New `assessment_sessions`, `assessment_items`, `assessment_attempts` models (`0010_assessments`), curated-only Output Prediction + canonical-first/schema-validated MCQ, authoritative grading | Depends on `WS-02` & `0010_*`; Practical mode grading blocked on host container runtime |
| 9 | **Hint System** (`/tutor`, `/coding-lab`) | **Implemented & live-verified** (`HintPanel.tsx`, `POST /api/hints/request`, 4 levels + Level 4 gate) | **Right Panel (`Hints` tab)** + contextual binding to Coding/Assessment Drawer | Right Panel tab or `"Need a Hint?"` button | Workflow D | Embed `HintPanel` in Right Panel with auto-bound `problem_prompt`, `code_snippet`, `error_output`, `topic_slug` | Support optional `assessment_item_id` / open-topic descriptor in `HintRequest` (`WS-02`/`WS-04`) | None |
| 10 | **Coding Lab** (`/coding-lab`) | **Implemented (Sandbox Unavailable)** (`CodingLabPage.tsx`, `CodeMirrorEditor.tsx`, `ContainerExecutionAdapter`) | **Center Workspace (Collapsible Coding Drawer / Split Pane)** + preserved `/coding-lab` | `"Open Editor"`, `"Try in Editor"` on code blocks, or Practical Coding Challenge | Workflows D, E | Refactor into collapsible Center Coding Drawer with dirty-buffer guard & fail-closed `sandbox_unavailable` banner | Add challenge test-suite execution mode on top of `ContainerExecutionAdapter` (`WS-05`) | **Host container runtime (Podman/Docker via WSL2) not installed** |
| 11 | **AI Code Analyzer** | **Not implemented** (deferred post-MVP; `AITaskFamily` literals exist in `schemas/ai.py`) | **Center Coding Drawer / Right Panel Feedback** (future contextual tab/action) | `"Analyze Code"` action in Coding Drawer (once implemented) | Workflow E (future) | Add `"Analyze Code"` UI trigger & structured review card (`WS-06`, deferred behind Java) | Implement `code_analysis_service` + `/api/code-analyzer/*` (`WS-06`, deferred behind Java) | Deferred behind Java parity (`Phase 12`) until requirements & execution safety are separately approved |
| 12 | **Personal Code Library** (`/code-library`) | **Implemented & verified** (`CodeLibraryPage.tsx`, `/api/code-library/*`, `code_library_entries`) | **Left Panel (Collapsible `Code Library` drawer)** + preserved `/code-library` | Left Panel drawer (`"Load into Editor"`) & `"Save to Library"` in Coding Drawer | Workflows D | Embed searchable Code Library drawer in Left Panel wired to workspace Coding Drawer (`WS-01`) | Optional `conversation_id` / `topic_title` tag association (non-breaking) | None |
| 13 | **Cross-Language Learning** (`/cross-language`) | **Implemented & verified** (`CrossLanguagePage.tsx`, `/api/cross-language/*`, Python 3.12 vs C++20) | **Center Inline Comparison Card / Right Panel Context** + preserved `/cross-language` | Composer chip (`Compare Python ↔ C++`), language switch prompt, Left Panel quick link | Workflow F | Render inline/contextual comparison cards via `/api/cross-language/compare` & wire `"Try in Editor"` to Coding Drawer | Extend `/api/cross-language/compare` for open-topic/concept descriptors + transfer-aware prompting (`WS-03`) | Cold-start Ollama timeout (~19s) observed in P4 |
| 14 | **Quick Revision** (`/revision`) | **Implemented & verified** (`RevisionPage.tsx`, `/api/revision/{catalog,sheet,activity,ai-summary}`) | **Right Panel (`Revision & Feedback` tab)** + preserved `/revision` | Right Panel contextual sheet or Prerequisite `"Review"` action | Workflows B, E | Embed compact sheet viewer + neutral `"Mark Reviewed"` button (`POST /api/revision/activity`) in Right Panel | Optional lookup by `concept_slug` / `topic_slug` fallback (`WS-03`) | None |
| 15 | **Personalized Revision** (`/revision` "For You") | **Implemented & live-verified** (`personalized_revision_service.py`, `/api/revision/personalized/*`) | **Landing View + Right Panel (`Revision & Feedback` tab)** + preserved `/revision` | Landing View due queue & Right Panel contextual cue | Workflows B, E, G | Render top due items in Landing View & Right Panel (`WS-01`) | None required for MVP integration | None |
| 16 | **Learning Analytics** (`/analytics`) | **Implemented & verified** (`AnalyticsPage.tsx`, `GET /api/analytics/overview`) | **Preserved Full-View Secondary Destination (`/analytics`)** | Top Bar quick link (`/analytics`) | Workflow G (read-only audit) | Preserve `AnalyticsPage.tsx`; add quick link in Top Bar & DOM label hygiene | Already supports `topic_id = NULL` `LearningEvent` activity counts; optional future breakdown by canonical vs. open-topic | None |
| 17 | **Settings & Preferences** (`/settings`) | **Implemented & verified** (`SettingsPage.tsx`, `/api/settings/*`, `/api/student`, `/api/backup`) | **Preserved Full-View Secondary Destination (`/settings`)** | Top Bar gear/link (`/settings`) + language/theme synced to Top Bar | All workflows (defaults) | Sync `StudentSettings` changes immediately with Top Bar language/difficulty/style defaults | None | None |

---

## 3. Architectural Gap Analysis (6 Required Classifications)

### 3.1 Already Implemented and Reusable
- **Local AI Provider, Admission Control & Provenance:** `OllamaProvider`, `AIAdmissionController(max_active=1)`, `PromptTemplateRegistry`, `AIModelContentOutput`, `AITaskResponse`, `AIProvenance` (`backend/app/services/llm_provider.py`, `backend/app/schemas/ai.py`).
- **Immutable Event Ledger, Deterministic Derivation & Analytics:** `LearningEvent` (`topic_id`/`concept_id` nullable) + `CANONICAL_EVENT_TYPES` (`backend/app/models/learning_event.py`, `backend/app/schemas/learning_event.py`), `learning_profile_derivation.py` (theoretical vs. practical split, language separation, `0.0`-weight neutral revision, Level 4 `hint_dependent` penalty, and `if ev.concept_id is not None:` mastery guard), and `analytics_service.py`.
- **Stateless Temporary Chat Privacy Engine:** `/api/temp-chat/{reply,extract-insights,approve-insights}` (`backend/app/api/temp_chat.py`).
- **Progressive 4-Level Hint Backend & Component:** `POST /api/hints/request` (`backend/app/api/hints.py`, `hint_service.py`) and `HintPanel.tsx`.
- **Fail-Closed Execution Adapter & CodeMirror Editor:** `ContainerExecutionAdapter` (`backend/app/services/execution_adapter.py`) and `CodeMirrorEditor.tsx`.
- **Personal Code Library, Revision, Recommendations, Analytics & Settings APIs:** All CRUD, queue, overview, runtime, and backup endpoints verified in P4.

### 3.2 Implemented but Requires Integration
- **Separate Page Components into Workspace Panes:** `TutorPage.tsx`, `ChatHistoryPage.tsx`, `TempChatPage.tsx`, `CodingLabPage.tsx`, `CodeLibraryPage.tsx`, `CrossLanguagePage.tsx`, `RevisionPage.tsx` each manage isolated local state in `App.tsx` instead of sharing `WorkspaceContext`.
- **In-Memory `CodingLabHandoff`:** Currently only bridges `/code-library`, `/cross-language`, `/revision` → `/coding-lab` via full route navigation (`App.tsx` lines 40, 170–206). Needs to open the contextual Center Coding Drawer directly without leaving the conversation.
- **Health & Client-Scoped AI Status:** `App.tsx` renders `/api/health` in a static bottom box rather than a Top Bar status pill coordinated with client-initiated AI requests and API error responses.

### 3.3 Partially Implemented
- **AI Context Assembly (`backend/app/services/ai_context.py`):** Loads `curriculum` (seeded `Topic` only), `StudentPreferenceContext`, and bounded `conversation_history` (20 turns). **Missing:** active `ConceptMasteryRecord` summary, `RecurringMistakeRecord` summary, prerequisite readiness, and open-topic descriptors.
- **Assessment Event & Derivation Contract:** `CANONICAL_EVENT_TYPES` and `EVENT_DIMENSION_MAP` exist, **but** no assessment persistence, canonical-first + schema/static-lint validated generator, or authoritative grading API exists.
- **Cross-Language Knowledge Transfer:** `/api/cross-language/concepts` and `/compare` compare Python 3.12 and C++20 and read separated mastery, **but** are not wired into workspace lecture generation or automatic transfer-aware prompting when switching languages.
- **Prerequisite Awareness:** `TopicPrerequisite` exists for seeded curriculum topics (`TopicsPage.tsx` checks `unmetMandatory`), **but** is not integrated into Tutor conversations, does not classify 4-state concept readiness, and has no open-topic prerequisite detection.

### 3.4 Not Implemented
- **Unified 3-Pane Workspace Shell & "Today's Focus" Landing View** (replacing placeholder `/` Dashboard).
- **Arbitrary / Open-Topic Learning Conversations & Lectures:** Allowing students to study topics outside the seeded `topics` table.
- **Topic & Concept Detection Service:** Mapping free-form prompts to canonical `topics`/`concepts` or structured open-topic descriptors.
- **Conversation Search, Auto-Generated Titles & Inline Rename:** `GET /api/tutor/conversations` lacks text search (`q`) and language filters; `POST /api/tutor/conversations` requires an explicit user-supplied `title` and `topic_slug`.
- **Assessment Orchestration, Persistence & Grading (All 3 Modes):** `assessment_sessions`, `assessment_items`, `assessment_attempts` tables, `/api/assessments/*` endpoints, MCQ/Output-Prediction/Practical-Coding modal & drawer UIs, and Post-Assessment Feedback & Reinforcement panel.
- **AI Code Analyzer (Module #11)** and **Java Language Parity (Blueprint Phase 12)**.

### 3.5 Requires Architectural Changes
- **Decoupling `TopicConversation` & `GeneratedLecture` from Mandatory Curriculum FKs:** In `backend/app/models/ai_tutor.py`, `TopicConversation.topic_id` (line 16) and `GeneratedLecture.topic_id` (line 72) are `nullable=False` foreign keys to `topics.id`, and `backend/app/api/tutor.py` (`_require_active_topic`) rejects any non-seeded topic with `404`. Supporting arbitrary-topic learning requires Alembic SQLite batch migration `0009_open_topic_workspace` (see Section 5.2).
- **Frontend State Architecture:** Moving from isolated per-route `useState` in `App.tsx` to a lightweight `WorkspaceContext` provider managing active conversation, coding drawer buffer, client-scoped AI request status, and cross-pane refresh triggers.

### 3.6 Blocked by Infrastructure or Security Requirements
- **Live Practical Coding Challenge Execution & Automated Grading:** `ContainerExecutionAdapter` (`backend/app/services/execution_adapter.py`) is intentionally fail-closed (`sandbox_unavailable`) because the host lacks a hardened WSL2 + Podman/Docker container runtime. Until installed and verified, Practical Coding Challenges must operate in **Non-Executing Draft Mode** without awarding `code_execution` mastery.

---

## 4. Dependencies, Risks & Limitations

| Risk / Limitation | Impact | Mitigation in Roadmap |
|---|---|---|
| **SQLite `ALTER TABLE` & Downgrade Risk** | Making `topic_id` nullable on `topic_conversations` and `generated_lectures` requires SQLite table recreation, and old schemas cannot represent `topic_id = NULL` open-topic rows. | Use Alembic `batch_alter_table(..., recreate="always")`, enforce **fail-closed `downgrade()`** (raises `RuntimeError` if `topic_id IS NULL` rows exist unless explicitly exported/cleaned), and test upgrade/downgrade on a disposable DB copy. |
| **AI-Generated Question Ambiguity / Unsafe Validation** | Static linting does not establish the correctness of an AI-generated program's expected output; executing AI code to check answers violates sandbox security. | Restrict MVP Code-Output Prediction (`WS-04`) strictly to **curated canonical content with trusted expected answers**; allow AI-generated MCQs only under strict Pydantic (`extra="forbid"`) validation with zero-evidence rejection on failure. |
| **Single-Slot Local AI (`max_active=1`)** | Concurrent requests across panes return `429`/`503` `ai_busy`; `WS-01` has no backend-wide occupancy endpoint. | Track client-instance active AI state + API error responses in Top Bar without polling; disable conflicting client buttons cleanly; preserve deterministic fallbacks. |
| **Cold-Start Ollama Timeouts (~19s in P4)** | First inference after idle/unload may exceed short timeouts. | Keep bounded timeouts (`1.0–120.0s`), surface clear retry UI without duplicating messages, and avoid silent retries (`MAX_GENERATION_RETRIES=0`). |
| **Canonical Curriculum Pollution** | Auto-inserting arbitrary AI-detected topics into `topics`/`concepts` would corrupt canonical curriculum & analytics denominators. | Store open topics solely on conversation/lecture descriptors (`topic_id = NULL`, `custom_concept_labels_json`); `learning_profile_derivation.py` excludes `concept_id = NULL` from `ConceptMasteryRecord`. |
| **Host Sandbox Absence** | Students cannot execute Python/C++ code in-app on hosts without Podman/Docker. | Preserve fail-closed `ContainerExecutionAdapter`; ship MCQ and Output-Prediction assessments first (`WS-04`) so assessment value is unblocked by host container setup. |

---

## 5. Ordered, Dependency-Aware Implementation Roadmap

This roadmap **preserves all completed backend functionality**, avoids unnecessary rewrites, **prioritizes the unified frontend workspace first**, and delivers backend extensions incrementally.

### `WS-01` — Unified 3-Pane Workspace Shell, Real Integration & Accessibility Hygiene (Frontend-First)
- **Depends On:** `e34d0c8` baseline only (**zero backend changes, zero polling**).
- **Scope:**
  - Implement `/` 3-pane collapsible/resizable/responsive workspace shell (`WorkspaceLayout`, `TopBar`, `LeftPanel`, `CenterWorkspace`, `RightPanel`), "Today's Focus" Landing View, `WorkspaceContext`, and client-scoped Global AI Status Pill (tracking client-initiated requests + existing API `ai_busy`/offline/timeout responses).
  - **Genuine Integration Contract (Existing Functional Modules in `WS-01`):** Every visible control must invoke real existing APIs/components—never static mockups or dead buttons:
    - *Permanent Conversations:* `listConversations`, `createConversation` (with curriculum topic selector until `WS-02`), `listConversationMessages`, `sendConversationMessage`, `summarizeConversation`; client-side search filter in Left Panel.
    - *Temporary Chat:* Embedded in Right Rail `Temp Chat` tab wired to `/api/temp-chat/{reply,extract-insights,approve-insights}` with max-20-turn memory & `"Ephemeral — Not Saved"` banner.
    - *Code Library & Coding Drawer:* Left Panel searchable `CodeLibrary` drawer (`/api/code-library`) loads snippets directly into collapsible Center Coding Drawer (`CodeMirrorEditor.tsx`, `/api/coding-lab/status`, `/api/coding-lab/execute`, `"Save to Library"`, fail-closed `sandbox_unavailable` banner, dirty-buffer confirmation).
    - *Hints:* Right Rail `Hints` tab embeds `HintPanel.tsx` (`POST /api/hints/request`, 4 levels + Level 4 confirmation gate), auto-bound to active Coding Drawer context.
    - *Cross-Language & Quick/Personalized Revision:* Inline/contextual comparison card (`/api/cross-language/compare`) and Right Rail `Revision & Feedback` tab (`/api/revision/sheet`, `/api/revision/activity`, `/api/revision/personalized/queue`).
    - *Learning Profile & Recommendations:* Right Rail `Progress & Context` tab & Landing View populated from `/api/profile` and `/api/recommendations`.
    - *Preserved Compatibility & Full-View Routes:* `/profile`, `/analytics`, `/settings`, `/topics`, `/revision`, `/code-library`, `/cross-language` remain fully functional; legacy routes (`/tutor`, `/chat-history`, `/temp-chat`, `/coding-lab`, `/assessments`) are preserved as functional compatibility routes opening the corresponding workspace mode where appropriate without breaking bookmarks or deep links.
    - *Deferred Backend-Wide AI Occupancy:* Backend-wide AI occupancy is explicitly deferred; `WS-01` tracks only client-instance requests and API error responses with zero backend changes and zero polling.
    - *Future-Gated Controls:* Controls requiring `WS-02`–`WS-05` (arbitrary open-topic creation, inline title rename, `MCQ Check`, `Predict Output`, `Coding Challenge`) are **explicitly disabled/badged** as unavailable until their respective `WS` phase lands.
  - **Accessibility & Responsive Implementation:** Keyboard-accessible `role="separator"` resize handles (`ArrowLeft`/`ArrowRight` ±16px, `Shift+Arrow` ±48px, `Home`/`End`, clamped to Left `240–360px`, Right `280–420px`, Center `>=420px`), input-safe shortcut guards (`Ctrl/Cmd+B`, `Ctrl/Cmd+.`, `Ctrl/Cmd+K`), `Escape` dirty-buffer confirmation, mobile (`<900px`) slide-over drawer focus-trap + focus-restoration + backdrop dismissal, explicit `<label htmlFor>` + `id` + `name` on all form controls (resolving P4 DevTools advisories).
- **Acceptance Criteria:**
  - **Real Interaction Tests:** Automated tests exercise actual user flows (creating/sending permanent chat, temp chat extract/approve, loading Code Library snippet into Coding Drawer with dirty-buffer guard, requesting Hint levels, triggering Revision/Recommendations) against mocked/typed API clients—not just page-render assertions.
  - **Responsive & Keyboard Tests:** Automated tests verify desktop (`>=1280px`), tablet (`900–1279px` max 2 panes), and mobile (`<900px` drawer focus trap & focus restoration), keyboard resize clamping, input-safe shortcut suppression inside `<input>`/`<textarea>`/`.cm-content`, and `Escape` unsaved-work guard.
  - **Manual WCAG 2.1 AA Verification (Required Beyond Automated Tests):** Manual checklist verified in live Chrome for keyboard-only full traversal, screen-reader landmark/drawer/status announcements, 200% zoom reflow, light/dark contrast, and Chrome DevTools Issues panel showing zero form-label advisories.
  - All existing `29+` frontend tests + new workspace tests pass; `tsc -b && vite build` clean.

### `WS-02` — Open-Topic Conversations, Topic/Concept Detection, Auto-Titling & Profile-Aware Context
- **Depends On:** `WS-01`.
- **Backend Migration `0009_open_topic_workspace` Specification:**
  - **Preservation of Legacy Data:** Existing seeded-topic rows in `topic_conversations` and `generated_lectures` retain their original `topic_id` values untouched.
  - **`topic_conversations` Changes (via `op.batch_alter_table(..., recreate="always")`):**
    - `topic_id`: `String(36)`, FK `topics.id` (`ondelete="RESTRICT"`), changed from `nullable=False` to `nullable=True`.
    - `custom_topic_title`: `String(200)`, `nullable=True`.
    - `language_slug`: `String(32)`, `nullable=True` (`CheckConstraint("language_slug IS NULL OR language_slug IN ('python', 'cpp')")`).
    - `detected_concept_slugs_json`: `Text`, `nullable=False`, server default `'[]'`.
    - `custom_concept_labels_json`: `Text`, `nullable=False`, server default `'[]'`.
    - `CheckConstraint("topic_id IS NOT NULL OR (custom_topic_title IS NOT NULL AND length(trim(custom_topic_title)) > 0)", name="ck_topic_conversations_topic_or_custom")`.
    - Indexes: preserve `ix_topic_conversations_student_topic_updated`; add `ix_topic_conversations_student_lang_updated` (`student_id`, `language_slug`, `updated_at`).
  - **`generated_lectures` Changes (via `op.batch_alter_table(..., recreate="always")`):**
    - `topic_id`: `String(36)`, FK `topics.id` (`ondelete="RESTRICT"`), changed from `nullable=False` to `nullable=True`.
    - `conversation_id`: `String(36)`, FK `topic_conversations.id` (`ondelete="SET NULL"`), `nullable=True` (preserves saved lectures even if a conversation reference is cleared).
    - `custom_topic_title`, `language_slug`, `detected_concept_slugs_json`, `custom_concept_labels_json` (matching `topic_conversations` constraints).
    - Index: add `ix_generated_lectures_conversation_created` (`conversation_id`, `created_at`).
  - **Critical Fail-Closed Downgrade Rule:** Because pre-`0009` schema requires `topic_id NOT NULL`, `downgrade()` **must never silently delete or discard open-topic conversations or lectures**. Before altering tables back to `nullable=False`, `downgrade()` must query `COUNT(*)` where `topic_id IS NULL` on both `topic_conversations` and `generated_lectures`. If either count `> 0`, `downgrade()` **must raise `RuntimeError`** reporting the exact row counts and instructing the operator to run a separately approved JSON export/archive procedure before downgrading. Zero-data-loss downgrade is only achievable when no open-topic rows (`topic_id IS NULL`) exist.
- **Additional `WS-02` Scope:**
  - Deterministic + AI-assisted Topic/Concept Detection service (never inserts into canonical `topics`/`concepts`).
  - Auto-generated conversation titles, `PATCH /api/tutor/conversations/{id}` (rename), `q` + `language_slug` search on `GET /api/tutor/conversations`.
  - Extend `ai_context.py` with active `ConceptMasteryRecord` + `RecurringMistakeRecord` summaries and open-topic descriptors; extend `/api/temp-chat/*` to accept optional `topic_title`/`language_slug`.
  - **Explicit Student Confirmation for Concept Attribution:** Detected canonical concepts are presented as candidate suggestions and stored in `detected_concept_slugs_json` / `LearningEvent.concept_id` **only after explicit student confirmation**. Unconfirmed candidates keep `concept_id = NULL` so unverified concepts never affect `ConceptMasteryRecord`.
  - Open-topic `LearningEvent` policy enforced: `topic_id=NULL, concept_id=NULL` events flow to `analytics_service.py` activity counts and `SkillDimensionProfile`, while `ConceptMasteryRecord` remains strictly guarded by `if ev.concept_id is not None:`.
- **Acceptance Criteria:**
  - Migration upgrade & downgrade tested on a **disposable copy** of a representative legacy DB (verifying legacy `topic_id` preservation, `PRAGMA foreign_key_check`, `PRAGMA integrity_check`, clean downgrade when no open-topic rows exist, and **fail-closed `RuntimeError`** when open-topic rows exist).
  - Student can create, auto-title, rename, search, and resume an open-topic conversation & lecture without touching canonical `topics`/`concepts`.
  - Unconfirmed concept suggestions keep `LearningEvent.concept_id = NULL` and never create or inflate `ConceptMasteryRecord`.

### `WS-03` — Prerequisite Awareness & Cross-Language Knowledge Transfer
- **Depends On:** `WS-02`.
- **Scope:**
  - Backend 4-state prerequisite readiness resolver (`known`, `developing`, `insufficient_evidence`, `unknown`) using `TopicPrerequisite` (canonical) or AI-suggested prerequisites (open topic) + `ConceptMasteryRecord`/`TopicCompletion`.
  - Extend `/api/cross-language/compare` and `ai_context.py` to inject source-language mastery context while isolating target-language mastery.
  - Frontend non-blocking Prerequisite Readiness Banner (`Review Prerequisite`, `Start Prerequisite Chat`, `Proceed Anyway`) + contextual Cross-Language Comparison Cards.
- **Acceptance Criteria:**
  - All 4 readiness states render accurately; `"Proceed Anyway"` is never blocked.
  - Python mastery informs C++ transfer explanations without inflating C++ `ConceptMasteryRecord`.

### `WS-04` — Integrated Assessment Engine (MCQ & Code-Output Prediction) + Feedback & Reinforcement
- **Depends On:** `WS-02` (and `WS-03` for concept/prerequisite-aware targeting).
- **Scope:**
  - Backend Alembic migration `0010_assessments`: `assessment_sessions`, `assessment_items`, `assessment_attempts` (with `conversation_id` nullable FK `SET NULL`, `topic_id`/`concept_id` nullable FKs `RESTRICT`, `idempotency_key` unique constraints).
  - **Canonical-First + Assessment Reliability Rules:**
    - **Code-Output Prediction (MVP):** Curated canonical content (`content_items`/`content_versions`) with trusted expected answers **only**. AI-generated output-prediction questions are **not** presented unless a trustworthy validation method is separately established and approved (static linting does not prove expected-output correctness).
    - **MCQs:** Prefer curated canonical `question_item`s first; AI-generated MCQs (`question_generation`) must pass strict Pydantic (`extra="forbid"`) validation (4 distinct non-empty options, single `0..3` key, aligned explanation).
    - **Zero Unsafe Execution & Zero Invalid Evidence:** Never execute arbitrary AI-generated code to validate questions; rejected/invalid items are discarded before presentation and never create `LearningEvent` or `DerivedEvidence`; safe fallback to canonical items or recoverable `StatusState` on AI unavailable/busy/timeout/invalid.
  - Authoritative backend grading, idempotent `LearningEvent` emission (`assessment.mcq.attempted`, `assessment.output_prediction.attempted`), post-commit profile/mistake derivation, and Frontend Assessment Modal + `HintPanel` binding + Right Panel `Feedback & Reinforcement` view.
- **Acceptance Criteria:**
  - Code-Output Prediction serves curated canonical items with trusted expected answers only (and renders a clear `StatusState` when none exist for an open topic).
  - Curated MCQs are preferred when available; invalid AI-generated MCQs are rejected in unit tests with zero DB/evidence writes.
  - Answer keys are absent from pre-submission client payloads; duplicate submissions with the same `idempotency_key` replay without double-counting.
  - MCQ/Output Prediction update theoretical/tracing dimensions only (`code_execution` unchanged).

### `WS-05` — Integrated Coding Drawer Challenges (Practical Coding Mode)
- **Depends On:** `WS-01` (Coding Drawer) and `WS-04` (`0010_assessments`).
- **Scope:**
  - Extend `assessment_service.py` and `/api/assessments/*` for Practical Coding Challenges backed by `ContainerExecutionAdapter` test-suite verification (`coding.execution.attempted`, `coding.debugging.attempted`).
  - Frontend split-pane Practical Coding Challenge modal/drawer reusing `CodeMirrorEditor.tsx`, `HintPanel`, `"Save to Code Library"`, and explicit **Non-Executing Draft Mode** when `sandbox_unavailable`.
- **Acceptance Criteria:**
  - With mocked/available sandbox: test cases execute out-of-process, emit `coding.execution.attempted`, and update practical dimensions (`code_execution`, `code_construction`, `debugging_correction`) separately from theoretical mastery.
  - Without container runtime (`sandbox_unavailable`): fail-closed banner displayed, execution blocked, and zero passing `code_execution` evidence recorded.

### `WS-06` — Host Sandbox Runtime Enablement, Java Parity & Deferred Analyzer
- **Depends On:** `WS-05` (for live Practical Coding verification).
- **Scope (Ordered by Approved Priority):**
  1. **Infrastructure:** Install & configure WSL2 + Podman/Docker hardened images for live Python 3.12 / C++20 sandbox verification.
  2. **Blueprint Phase 12 (Java Language Parity):** Precedes AI Code Analyzer.
  3. **Blueprint Phase 13 (AI Code Analyzer — Deferred):** Remains deferred until its requirements and execution safety are separately approved.
- **Acceptance Criteria:** Live end-to-end Practical Coding Challenge execution passes in browser against real Podman/Docker sandbox; Java parity passes its Blueprint gate; AI Code Analyzer proceeds only after separate approval.

### `WS-07` — Migration, Backup/Restore, Full Regression & Release Hardening (Phase 20 Gate)
- **Depends On:** `WS-01` through `WS-05` (and `WS-06` items in scope).
- **Scope:** Full `alembic upgrade head` (`0008` → `0009` → `0010`) verification on disposable copy of representative runtime DB, `backup_service`/`restore_service` compatibility with new tables, full backend/frontend test suites, manual WCAG 2.1 AA sign-off, and live Chrome + Ollama E2E smoke test of all journeys `A–G`.

---

## 6. Alignment with Original 20-Phase Blueprint (`docs/BLUEPRINT_AMENDMENT_P00-T04-C.md`)

This specification is a **formal product-direction refinement**, not a silent replacement of `docs/BLUEPRINT_AMENDMENT_P00-T04-C.md` or `docs/REQUIREMENTS_TRACEABILITY.md`. All 17 modules and all 101 requirements remain preserved.

| Original Blueprint Item | Reconciliation / Refinement |
|---|---|
| **Executed Task Numbering (`P01–P17`) vs. Blueprint Phases** | Prior execution delivered `P07` (Temp Chat), `P10` (Hints), `P12` (Code Library), `P13` (Cross-Language), `P14–P15` (Quick/Personalized Revision), `P16` (Analytics), and `P17` (Settings) ahead of Blueprint Phase 9 (Assessment Center), Phase 12 (Java), Phase 13 (AI Code Analyzer), and Phase 19 (Dashboard). `WS-01`–`WS-07` reconciles the remaining work cleanly from `e34d0c8`. |
| **Phase 20 (`UX-003` Unified Workspace)** | Pulled forward to `WS-01` (frontend shell first) so Assessment Center (Phase 9) and Dashboard (Phase 19) are built **directly inside** the unified 3-pane workspace rather than as isolated standalone pages. |
| **Phase 19 (Dashboard)** | Evolves from a standalone overview page into the `/` Workspace Landing View ("Today's Focus") + Top Bar status & contextual Right Panel progress. |
| **Phase 9 (Assessment Center)** | Delivered contextually inside the workspace across `WS-04` (MCQ & Output Prediction) and `WS-05` (Practical Coding Challenges), unblocking theoretical assessment value from host container installation. |
| **Phase 12 (Java) & Phase 13 (AI Code Analyzer)** | Explicitly preserved in `WS-06` with **Java Language Parity (`Phase 12`) preceding AI Code Analyzer (`Phase 13`)**, which remains deferred until its requirements and execution safety are separately approved. |

---

## 7. Final Dependency Summary

```
[Baseline e34d0c8 (Alembic: 0008_code_library)]
   |
   v
[WS-01] 3-Pane Workspace Shell & Existing Module Integration (Frontend-only, 0 DB changes)
   |
   v
[WS-02] Open-Topic Conversations, Detection, Search & Context (Alembic: 0009_open_topic_workspace)
   |
   +---------------------------+
   v                           v
[WS-03] Prerequisite &       [WS-04] Integrated Assessments: MCQ & Output Prediction
        Cross-Lang Transfer          (Alembic: 0010_assessments)
   |                           |
   +-------------+-------------+
                 v
              [WS-05] Practical Coding Challenges in Coding Drawer
                 |
                 v
              [WS-06] Host Sandbox Runtime (WSL2+Podman/Docker) + Java Parity (Phase 12) [AI Code Analyzer Deferred]
                 |
                 v
              [WS-07] Migration, Backup/Restore, Full Regression & Phase 20 Release Gate
```

---

## 8. Approved Product-Owner Decisions & Sign-Off Record

All outstanding architectural and product decisions have been finalized by the Product Owner under `UX-01-FINALIZE`:

- [x] **Product Direction:** 3-pane IDE-inspired unified workspace at `/` with preserved full-view secondary destinations (`/profile`, `/analytics`, `/settings`, `/topics`, `/revision`, `/code-library`, `/cross-language`).
- [x] **Legacy Route Policy (Decision #1):** Preserve existing standalone routes (`/tutor`, `/chat-history`, `/temp-chat`, `/coding-lab`, `/assessments`) as functional compatibility routes that open the corresponding mode within the unified workspace where appropriate without breaking bookmarks or deep links.
- [x] **Backend-Wide AI Occupancy (Decision #2):** Deferred. `WS-01` reports only activity and errors observable by the current frontend instance, with zero backend changes and zero polling.
- [x] **`0009_open_topic_workspace` Migration & Downgrade Policy:** Approved nullable `topic_id` + open-topic descriptor schema and the **fail-closed `downgrade()` rule** (raising `RuntimeError` if `topic_id IS NULL` rows exist without prior approved export).
- [x] **Open-Topic Concept Attribution (Decision #3):** Require **explicit student confirmation** before associating detected canonical concepts with an open-topic conversation or its learning evidence (`LearningEvent.concept_id`); unconfirmed candidates keep `concept_id = NULL` and `custom_concept_labels` never enter canonical `concepts`.
- [x] **Assessment Reliability & Phasing (Decision #5):** Curated canonical content with trusted expected answers **only** for MVP Code-Output Prediction (`WS-04`); no AI-generated output-prediction questions unless a trustworthy validation method is separately approved; AI-generated MCQs allowed under canonical-first + strict Pydantic validation; Practical Coding (`WS-05`) remains fail-closed in Draft Mode until WSL2/Podman is provisioned.
- [x] **`WS-06` Priority (Decision #4):** Java Language Parity (`Phase 12`) precedes AI Code Analyzer (`Phase 13`), which remains deferred until its requirements and execution safety are separately approved.

---

## 9. Amendment / Change Log (`UX-01-REFINE`)

| # | Issue Resolved | Summary of Update |
|---|---|---|
| 1 | **Open-topic migration safety** | Added full `0009_open_topic_workspace` schema (`topic_id` nullable, `custom_topic_title`, `custom_concept_labels_json`, `detected_concept_slugs_json`, `language_slug`, `generated_lectures.conversation_id` `SET NULL`), SQLite `batch_alter_table`, disposable-DB upgrade/downgrade tests, and **fail-closed downgrade rule** (`RuntimeError` when open-topic rows exist). |
| 2 | **Assessment reliability & validation** | Added canonical-first preference, strict Pydantic `extra="forbid"` schemas, zero arbitrary code execution, rejection/zero-evidence rule for invalid items, safe fallback, and authoritative backend grading (Output-Prediction subsequently restricted to curated canonical content only in `UX-01-FINALIZE` row 7). |
| 3 | **Open-topic evidence & analytics** | Aligned spec & gap analysis with `analytics_service.py` and `learning_profile_derivation.py`: `topic_id=NULL, concept_id=NULL` events count in activity analytics and `SkillDimensionProfile`, never pollute canonical `topics`/`concepts`, and cannot inflate `ConceptMasteryRecord`. |
| 4 | **Global AI status accuracy** | Scoped `WS-01` AI status strictly to client-instance requests + API error responses, removed any implication of backend-wide awareness or polling, and documented optional future backend endpoint separately. |
| 5 | **Genuine integration & dependencies** | Added explicit `WS-01` integration contract across all 11 existing module areas, prohibited static mockups/dead buttons, gated `WS-02`–`WS-05` controls, and required real interaction tests. |
| 6 | **Accessibility, keyboard & responsive** | Specified keyboard-accessible `role="separator"` resize handles, min/max clamping, input-safe shortcut suppression, `Escape` dirty-buffer guard, mobile drawer focus-trap/restoration, P4 DevTools form-label resolution, and mandatory manual WCAG 2.1 AA verification. |
| 7 | **Final PO decisions (`UX-01-FINALIZE`)** | Applied all 5 delegated Product-Owner decisions: legacy routes preserved as functional compatibility routes; backend-wide AI occupancy deferred (`WS-01` client-scoped only); explicit student confirmation required for open-topic concept attribution; Java parity (`Phase 12`) precedes deferred AI Code Analyzer (`Phase 13`) in `WS-06`; MVP Code-Output Prediction restricted strictly to curated canonical content with trusted expected answers (AI-generated MCQs allowed under strict Pydantic validation). |
