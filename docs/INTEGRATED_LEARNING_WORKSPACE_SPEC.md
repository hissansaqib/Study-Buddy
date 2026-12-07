# Integrated Study Buddy Learning Workspace — Product UX & Functional Specification

**Task ID:** `UX-01` / `UX-01-FINALIZE`  
**Baseline Commit:** `e34d0c8` (`P3: Harden runtime health checks and frontend API errors`)  
**Status:** Approved Specification Baseline (Ready for `WS-01` Authorization)  
**Scope:** Documentation & UX/Architecture Specification Only (No Source Code, Schema, or Migration Changes)

---

## 1. Product Vision & Architectural Invariants

### 1.1 Product Vision

Study Buddy must evolve from a collection of 14+ separately navigated module pages into **one unified, IDE-inspired, AI-powered programming learning workspace** centered on a persistent AI tutor and continuous learning conversations.

> **Guiding Principle:**  
> *"One integrated learning workspace, one continuous learning journey, and contextual tools that appear when needed."*

Instead of forcing a student to jump across `/topics`, `/tutor`, `/chat-history`, `/temp-chat`, `/assessments`, `/coding-lab`, `/code-library`, `/cross-language`, `/revision`, `/profile`, and `/recommendations` to complete a single study loop, the learner remains in **one continuous learning workspace**:

1. Starts a learning conversation on **any programming topic** (seeded curriculum or arbitrary/open topic) in their chosen language.
2. Receives a **prerequisite-aware, profile-personalized lecture** and can ask follow-up questions in a persistent conversation.
3. Opens an **ephemeral Temporary AI Assistant** in the right contextual rail for side-questions without polluting the main conversation or profile—unless insights are explicitly approved.
4. Launches **contextual assessments** (MCQs, code-output prediction, or practical coding challenges) directly from the conversation, with progressive 4-level hints and an integrated CodeMirror coding drawer.
5. Receives **targeted feedback and reinforcement** that updates their persistent learning profile, concept mastery, skill dimensions, recurring mistakes, recommendations, and future lectures—all while keeping conceptual mastery and practical coding ability strictly separated.

### 1.2 Non-Negotiable Architectural & Security Invariants

All workspace evolutions must preserve Study Buddy's verified baseline invariants:

| Invariant | Requirement |
|---|---|
| **Local-First Modular Monolith** | React + TypeScript + Vite (`frontend/`) ↔ FastAPI on CPython `3.12.10` (`backend/`) ↔ SQLite WAL + Alembic (`%LOCALAPPDATA%\StudyBuddy\data\study_buddy.db`). |
| **Zero Cloud AI Fallback** | All AI inference runs strictly through the backend-owned `OllamaProvider` (`OLLAMA_BASE_URL`, `OLLAMA_MODEL`). Never fall back to external cloud APIs. |
| **Single-Slot AI Concurrency** | Respect `AIAdmissionController` (`max_active=1`) across all workspace panes so local hardware is never overloaded; surface clear client-tracked busy/source-pane status and deterministic fallbacks where supported. |
| **Temporary Chat Privacy** | Temporary chat transcripts remain strictly ephemeral in memory and stateless `/api/temp-chat/*` calls—never persisted to SQLite, `localStorage`, or logs. Only explicitly user-approved insights (`tutor.temporary_chat.signal_approved`) or legitimate independent assessments may enter the persistent learning record. |
| **Fail-Closed Out-of-Process Execution** | Student code never runs in-process in FastAPI. All execution routes through `ContainerExecutionAdapter` (`/api/coding-lab/execute`). When Podman/Docker via WSL2 is absent, execution remains fail-closed (`sandbox_unavailable`) and never awards `code_execution` mastery. |
| **Mastery & Evidence Separation** | Keep **theoretical/conceptual mastery** (`THEORETICAL_DIMENSIONS`) distinct from **practical coding ability** (`PRACTICAL_DIMENSIONS`), and keep **language-specific mastery** (`python`, `cpp`, future `java`) separated from language-neutral conceptual mastery (`language_slug = NULL`). |
| **Neutral Revision Safeguard** | Quick/Personalized Revision viewing and neutral `revision.activity.completed` (`outcome_status="recorded"`) never inflate mastery scores (`weight = 0.0`). |

---

## 2. Information Architecture (IA)

### 2.1 Primary Destination vs. Secondary Full-View Routes

The root route `/` (previously an empty Dashboard placeholder) becomes the **Integrated Learning Workspace**.

- **Primary Workspace (`/`):** Houses the 3-pane IDE-inspired learning environment. When no conversation is selected, the center canvas displays a compact **"Today's Focus" Landing View** (personalized recommendations slice, due revision queue slice, resume recent conversations, or start an open/curriculum topic).
- **Preserved Full-View Secondary Destinations:** Existing standalone analytical, catalog, and administrative capabilities are preserved—accessible via top-bar quick links, left-panel drawers, or direct deep-link URLs—without removing any existing functionality:
  - `/profile` — Full Learning Profile, 8 skill dimensions, evidence traceability, and manual recompute.
  - `/analytics` — Full read-only Learning Analytics (`7d` / `30d` / `90d` / `all`), trend snapshots, and activity table.
  - `/settings` — Student identity, learning preferences, theme, read-only local AI & sandbox runtime status, AI connectivity test, backup export, and preference reset.
  - `/topics` & `/topics/:slug` — Full Curriculum Explorer & prerequisite graph view (can also launch directly into a workspace conversation on any topic).
  - `/revision` — Full Quick Revision catalog & Personalized Revision "For You" queue.
  - `/code-library` — Full Personal Code Library manager (CRUD, search, tag filter).
  - `/cross-language` — Full Python 3.12 vs. C++20 Cross-Language Comparison explorer.
- **Workspace-Subsumed Legacy Compatibility Routes:** `/tutor`, `/chat-history`, `/temp-chat`, `/coding-lab`, and `/assessments` are **preserved as functional compatibility routes** that open the corresponding mode within the unified `/` workspace where appropriate (and remain functional during incremental delivery), ensuring existing bookmarks and deep links never break.

### 2.2 Global AI Status Accuracy (`WS-01` Client-Scoped; Backend-Wide Deferred)

Because `AIAdmissionController` (`max_active=1`) does not currently expose a backend-wide occupancy endpoint and **`WS-01` is strictly frontend-first with zero backend changes and zero polling**:

- **Client-Instance Tracking (`WS-01`):** The Top Bar **Global AI Status Pill** tracks **only AI requests initiated by the current frontend instance**, displaying accurate local request states:
  - `Idle`
  - `Generating in Tutor`
  - `Generating in Temporary Chat`
  - `Generating Hint`
  - `Generating Revision / Comparison`
- **Response-Derived Error States:** Using existing HTTP status codes and parsed error responses (`parseApiErrorResponse()`), the status pill also reflects observed backend responses without polling:
  - `Local AI Busy` (when an API call returns `429` / `503` with `ai_busy` / `busy` error code)
  - `Local AI Timed Out` (on request timeout)
  - `Local AI Offline` (on network failure or `ollama_unavailable` / `/api/health` / `/api/ai/status` failure)
  - `Idle` (cleared immediately on successful response or cancellation)
- **Truthfulness Rule:** The UI **must never claim** to know backend-wide or other-client AI occupancy when the existing API does not expose it, and **must not** introduce background polling loops or unnecessary `/api/ai/status` requests.
- **Deferred Backend-Wide Extension:** Backend-wide AI occupancy reporting (e.g., extending `GET /api/ai/status` with `busy: bool` / `active_requests: int`) is **explicitly deferred** and excluded from `WS-01`.

---

## 3. IDE-Inspired 3-Pane Workspace Layout

```
+---------------------------------------------------------------------------------------------------+
| TOP BAR (48-52px): Study Buddy | Conv Title (editable) | Lang: Python/C++ | Topic Pill | AI/Health |
+-----------------------+-----------------------------------------------+---------------------------+
| LEFT PANEL (240-360px)| CENTER WORKSPACE (1fr, min 420px)             | RIGHT PANEL (280-420px)   |
| [Collapse <<]         |                                               | [Collapse >>]             |
|                       | [Context Strip: Topic | Concepts | Prereqs]   | Tabs (1 active at a time):|
| [+ New Learning Chat] |                                               | [Temp Chat|Progress|      |
|                       | +-------------------------------------------+ |  Hints | Revision]        |
| [Search history...]   | | Chronological Learning Stream:            | |                           |
| - Recent Chats        | | - Personalized Lecture Card               | | Active Tab Content:       |
|   (Auto-titled)       | | - Tutor Q&A Turns (with code & actions)   | | - Ephemeral Temp Chat     |
|                       | | - Embedded Assessment Summary Card        | |   OR Mastery & Prereqs    |
| [Saved Lectures]      | | - Feedback & Reinforcement Card           | |   OR HintPanel (L1-L4)    |
|                       | +-------------------------------------------+ |   OR Revision & Feedback  |
| [Collapsible Drawers] |                                               |                           |
| - Code Library        | [Contextual Coding Drawer / Assessment Modal] |                           |
| - Curriculum Topics   |                                               |                           |
| - Cross-Lang Quick    | [Sticky Composer + Quick Action Chips]        |                           |
+-----------------------+-----------------------------------------------+---------------------------+
```

### 3.1 Slim Top Bar (48–52px)
- **Left Group:** Panel toggle (`Ctrl/Cmd+B`), Study Buddy home/landing trigger, active conversation title (click to rename inline when supported in `WS-02`; read-only label in `WS-01`).
- **Center Context Group:** Active language selector (`Python 3.12`, `C++20`, `Language-Neutral`), active topic badge (`Curriculum Topic` vs. `Open Topic` once `WS-02` lands).
- **Right Utility Group:** Client-scoped Global AI Status Pill, System Health/Schema pill (`/api/health`), quick links to `/profile`, `/analytics`, `/settings`, theme toggle (`system`/`light`/`dark`), and Right Panel toggle (`Ctrl/Cmd+.`).

### 3.2 Left Panel — Memory, Conversations & Library (Collapsible, Resizable `240–360px`, Default `280px`)
- **Primary Action:** `+ New Learning Chat` button at top (in `WS-01`, creates a permanent topic chat using the existing curriculum-topic flow; in `WS-02`, unlocks arbitrary open-topic creation).
- **Permanent Conversation History:** Chronological list of persistent conversations from `GET /api/tutor/conversations`. Client-side filter in `WS-01` over loaded conversations; backend debounced `q` + `language_slug` search + auto-generated titles + inline rename in `WS-02`.
- **Saved Lectures & Materials:** Dedicated collapsible list showing generated lectures for the active topic/conversation (`GET /api/tutor/lectures`), allowing one-click jump/view in the center stream.
- **Resource Drawers (Accordion/Collapsed by default):**
  - **Code Library:** Searchable list of `CodeLibraryEntry` snippets (`GET /api/code-library`) with language badge, quick preview, and `"Load into Editor"` action (opens Center Coding Drawer with dirty-buffer confirmation).
  - **Curriculum Explorer:** Compact tree/list of seeded Subjects → Topics (`GET /api/curriculum/*`) with completion checkmarks and `"Study in Chat"` action.
  - **Cross-Language Quick Access:** Quick launcher for Python ↔ C++ concept comparison.

### 3.3 Central Workspace — Primary Learning Canvas (Flexible `1fr`, Min `420px`)
- **Context Strip (Sticky below Top Bar):**
  - Displays active language, topic title, mapped/detected concept pills, difficulty (`beginner`/`intermediate`/`advanced`), and explanation style (`concise`/`balanced`/`detailed`) initialized from `StudentSettings`.
  - **Non-blocking Prerequisite Readiness Banner (`WS-03`):** Appears when unmet or unverified prerequisites are detected, offering `"Review Prerequisite"`, `"Start Prerequisite Chat"`, or `"Proceed Anyway"`.
- **Chronological Session Stream:**
  - **Lecture Cards:** Structured sections (Overview, Core Explanation, Annotated Code Examples with `"Try in Editor"` button, Common Mistakes, Key Takeaways, and trusted `AIProvenance` badge).
  - **Tutor Q&A Turns:** User prompts and assistant markdown/code responses with inline contextual actions on assistant turns: `"Try Code in Editor"`, `"Ask Temp Chat"`, plus `"Check Understanding (MCQ)"` / `"Practice Coding"` (explicitly disabled with `"Available in WS-04/WS-05"` until implemented).
  - **Assessment Result & Reinforcement Cards (`WS-04`/`WS-05`):** Compact summaries of completed in-context assessments, score/outcome, and clickable `"View Feedback & Reinforcement"` trigger.
- **Contextual Drawers & Modals (Only Shown When Invoked):**
  - **Integrated Coding Drawer (Bottom or Right-Split of Center):** Reuses `CodeMirrorEditor.tsx`, stdin input, Run button (`/api/coding-lab/execute`), output/stderr viewer, `"Save to Code Library"` inline form, and explicit fail-closed `sandbox_unavailable` status banner when Podman/Docker is missing.
  - **Contextual Assessment Modal / Expanded Drawer (`WS-04`/`WS-05`):** Dedicated focused surface for MCQ, Code-Output Prediction, or Practical Coding Challenges (see Section 4.D).
- **Sticky Composer Bar:**
  - Multi-line auto-growing prompt input (`Enter` to send, `Shift+Enter` for newline).
  - Quick action chips above/beside input: `Generate Lecture`, `Compare Python ↔ C++`, `Summarize Chat` (active in `WS-01`); `MCQ Check`, `Predict Output`, `Coding Challenge` (explicitly disabled/labeled `"Coming in WS-04/WS-05"` until implemented—never dead/no-op buttons).

### 3.4 Right Contextual Panel — Assistant & Intelligence Rail (Collapsible, Resizable `280–420px`, Default `320px`)
Uses a **single-active-tab** design so unrelated tools never crowd the screen simultaneously:

1. **Temp Chat Tab (Temporary AI Assistant):**
   - Prominent `"Ephemeral — Not Saved"` banner.
   - Optional toggle: `"Aware of active topic/language"` (passes read-only topic/language context without mutating the permanent conversation).
   - Bounded in-memory message list (max 20 turns, matching `MAX_HISTORY_TURNS`), `"Clear Temp Chat"` button, and `"Extract & Review Insights"` flow calling `/api/temp-chat/extract-insights` and `/api/temp-chat/approve-insights`.
2. **Progress & Context Tab:**
   - Displays persistent Learning Profile summary (`/api/profile`), separated **Conceptual / Python / C++** mastery and **Theoretical vs. Practical** scores, plus contextual active Recommendations (`/api/recommendations`). (4-state prerequisite checklist added in `WS-03`.)
3. **Hints Tab:**
   - Embeds `HintPanel` (`1 → 2 → 3 → 4` sequential disclosure with mandatory Level 4 solution-reveal confirmation gate).
   - Automatically binds `topic_slug`, `language_slug`, `problem_prompt`, `code_snippet`, and `error_output` when the Coding Drawer (or future Assessment Modal) is active.
4. **Revision & Feedback Tab:**
   - Contextual Quick Revision sheet (`/api/revision/sheet`) with explicit `"Mark Reviewed"` neutral logging (`POST /api/revision/activity`) and Personalized Revision cues (`/api/revision/personalized/queue`).
   - Post-assessment **Feedback & Reinforcement** view added in `WS-04`.

### 3.5 Panel Behavior, State Persistence, Responsive Rules & Accessibility

- **UI Chrome Persistence:** Panel collapsed states, pixel widths (clamped to Left `240–360px`, Right `280–420px`, Center `>= 420px`), and last active Right Rail tab are persisted solely in a non-sensitive UI-layout `localStorage` key (alongside `THEME_STORAGE_KEY`). No conversation transcripts, code snippets, or learning evidence are ever stored in `localStorage` or `sessionStorage`.
- **Keyboard-Accessible Resize Handles:**
  - Vertical splitters use `role="separator"`, `aria-orientation="vertical"`, `tabIndex={0}`, `aria-label` (e.g., `"Resize conversations panel"`), `aria-valuenow`, `aria-valuemin`, and `aria-valuemax`.
  - Keyboard resizing: `ArrowLeft` / `ArrowRight` adjusts width by `16px`; `Shift + ArrowLeft` / `ArrowRight` adjusts by `48px`; `Home` sets minimum width; `End` sets maximum width—always clamped so Center maintains `>= 420px`.
- **Responsive Breakpoints:**
  - **Desktop Wide (`>= 1280px`):** 3-pane layout with drag- and keyboard-resizable splitters.
  - **Compact / Tablet (`900px – 1279px`):** Maximum 2 panes visible simultaneously (Center + either Left or Right; opening one collapses the other or opens it as an overlay drawer).
  - **Narrow / Mobile (`< 900px`):** Single-pane Center workspace; Left and Right panels behave as slide-over drawers (`role="dialog"`, `aria-modal="true"`). Opening a mobile drawer moves focus inside the drawer, traps `Tab` focus within it, supports backdrop click and `Escape` dismissal, and **restores focus to the triggering button** on close. Assessments open as full-screen modals.
- **Input-Safe Keyboard Shortcuts & `Escape` Guards:**
  - `Ctrl/Cmd + B`: Toggle Left Panel. Ignored when focus is inside `<input>`, `<textarea>`, CodeMirror `.cm-content`, or `[contenteditable="true"]` if conflicting, or bound only to non-text-editing chord.
  - `Ctrl/Cmd + .`: Toggle Right Panel. Ignored when focus is inside text inputs, textareas, CodeMirror `.cm-content`, or `[contenteditable="true"]`.
  - `Ctrl/Cmd + K`: Focus conversation/topic quick search (preserves any unsaved draft in composer/editor).
  - `Escape`: Closes active slide-over drawer or modal. **Critical Guard:** Never silently discards unsaved assessment answers or dirty Coding Drawer buffers; displays an explicit confirmation prompt before closing.
- **Accessible Controls & Form-Label Hygiene:**
  - Every interactive control (buttons, tabs, toggles, icon-only controls) must have an explicit accessible name (`aria-label` or visible label) and accurate ARIA roles/states (`aria-expanded`, `aria-selected`, `aria-controls`).
  - All `<input>`, `<select>`, and `<textarea>` elements across the workspace and preserved pages must have explicit `<label htmlFor>`, matching `id`, and `name` attributes—resolving all existing P4 Chrome DevTools DOM advisories.
- **WCAG 2.1 AA Verification Rule:**
  - Automated tests (unit/DOM/axe checks) **do not by themselves establish WCAG 2.1 AA compliance**. Manual verification is mandatory for: (1) full keyboard-only traversal across all 3 panes and drawers, (2) screen-reader announcement of drawer open/close, tabs, and live AI/error status regions, (3) 200% browser zoom reflow without overlapping text, (4) light/dark contrast verification, and (5) Chrome DevTools Issues panel showing zero form-label advisories.
- **Empty, Loading, Error, Busy, Offline, Schema-Not-Ready & Sandbox-Unavailable States:**
  - All panes use `StatusState` (`loading`, `empty`, `error`, `not-found`, `offline`) consistently.
  - Unmigrated DB (`schema_ready === false` from `/api/health`) displays a prominent non-destructive warning banner blocking write actions cleanly.
  - `sandbox_unavailable` disables live execution in the Coding Drawer and Practical Coding Challenge runner without breaking theoretical learning or non-executing code drafting.

---

## 4. Complete Student Journeys (Workflows A–G)

### A. Starting a Learning Conversation (Open & Arbitrary Topics)

1. **Initiate:** Student clicks `+ New Learning Chat` in the Left Panel (or selects a starter prompt on the `/` Landing View).
2. **Language Selection:** Student selects `Python 3.12`, `C++20`, or `Language-Neutral` (defaults to `StudentSettings.preferred_language`).
3. **Topic Request:** Student enters any programming topic or question (e.g., *"Python asyncio event loops"*, *"C++ RAII and smart pointers"*, or a seeded topic like *"Loops & Iteration"*). **Students are never restricted to seeded curriculum topics.**
4. **Topic & Concept Detection:**
   - **Step 1 (Deterministic Match):** Backend/resolver matches normalized query against seeded `topics` and `concepts` (`slug`, `title`, aliases).
   - **Step 2 (Open-Topic Descriptor):** If no canonical curriculum topic matches, the system stores an **Open-Topic Descriptor** directly on the conversation without inserting unverified rows into canonical `topics` or `concepts`:
     - `topic_id = NULL` (nullable FK to `topics.id`)
     - `custom_topic_title`: Normalized display title (e.g., `"Asyncio Event Loops"`)
     - `language_slug`: `"python"` | `"cpp"` | `NULL`
     - `detected_concept_slugs_json`: JSON array of canonical `concepts.slug` values **only after explicit student confirmation** (unconfirmed detected candidates remain non-binding UI suggestions and are never linked automatically to learning evidence).
     - `custom_concept_labels_json`: JSON array of non-canonical AI/prompt-extracted concept tags for display and prompt context only (never written to `concepts`).
5. **Evidence & Prerequisite Inspection:** System checks `LearningProfile`, `ConceptMasteryRecord` (filtered by `language_slug` + `NULL`), `RecurringMistakeRecord`, and `TopicPrerequisite` (if canonical) or AI-suggested prerequisites (if open topic).
6. **Auto-Generated Title & Personalized Lecture:**
   - Conversation is persisted with an auto-generated concise title (e.g., `"Python: Asyncio Event Loops"`), editable inline at any time (`PATCH /api/tutor/conversations/{id}`).
   - AI generates a structured lecture tailored to `preferred_difficulty`, `preferred_explanation_style`, language, mastery gaps, and recent recurring mistakes.
   - Lecture (`GeneratedLecture` with nullable `topic_id`, `conversation_id` FK `SET NULL`, and open-topic descriptor fields) and initial `TopicMessage`s are persisted in SQLite.
7. **Resumption:** Student can leave and resume the exact conversation and its saved lectures later from the searchable Left Panel.

### B. Prerequisite Awareness & Learner Autonomy

1. **Detection:**
   - For **canonical topics**, prerequisites come deterministically from `TopicPrerequisite` (`mandatory` vs. `recommended`).
   - For **open topics**, the AI identifies 1–3 prerequisite concepts/topics, explicitly badged as `AI-Suggested Prerequisite`.
2. **4-State Readiness Classification:**
   - `known`: `TopicCompletion` exists OR `ConceptMasteryRecord.mastery_state` is `proficient` / `mastered` in the target language.
   - `developing`: `mastery_state` is `novice` or `developing`.
   - `insufficient_evidence`: `mastery_state == "insufficient_evidence"` or `< 2` weighted evidence records.
   - `unknown`: Zero `LearningEvent` / `DerivedEvidence` records for that prerequisite.
3. **Refresher Offer & Autonomy:**
   - If any prerequisite is `unknown`, `insufficient_evidence`, or `developing`, a **non-blocking Prerequisite Readiness Banner** appears above the lecture/chat.
   - Student chooses one of three actions:
     1. **Review Prerequisite:** Opens quick refresher summary / canonical Quick Revision sheet in the Right Panel.
     2. **Start Prerequisite Chat:** Opens a new permanent conversation focused on that prerequisite.
     3. **Proceed Anyway:** Dismisses the banner and continues the current topic unobstructed.
   - **Decision Recording:** The learner's choice (`reviewed`, `started_prereq_chat`, `proceeded_anyway`) is logged as lightweight conversation metadata/UI telemetry so the tutor does not nag repeatedly in the same session, **without** penalizing or inflating mastery scores.

### C. Permanent vs. Temporary Conversations & Strict Privacy Boundaries

| Aspect | Permanent Learning Conversation (Center) | Temporary AI Assistant (Right Rail) |
|---|---|---|
| **Storage** | Persisted in SQLite (`topic_conversations`, `topic_messages`, `topic_conversation_summaries`, `generated_lectures`) | **Ephemeral React state only** (max 20 turns). Zero SQLite, zero `localStorage`, zero log persistence. |
| **Title & Search** | Auto-generated title + inline rename + searchable in Left Panel | No title, not searchable, cleared on `"Clear"` or session reset. |
| **Main Chat Impact** | Direct continuation of primary learning timeline | **Never** inserts messages into or alters the permanent conversation. |
| **Profile / Evidence** | Eligible for approved insight signals & integrated assessments | Transcripts never feed profile directly. Only **explicitly user-approved insights** via `POST /api/temp-chat/approve-insights` (`tutor.temporary_chat.signal_approved`, `weight = 0.5`, **no transcript and no `conversation_id`**) or **independent legitimate assessments** persist. |

```
[Temp Chat Transcript (RAM only, max 20 turns)]
   |-- (Close / Clear / Reload) --> [Discarded Completely]
   |-- (User clicks "Extract Insights") --> POST /api/temp-chat/extract-insights (stateless)
   |        --> User reviews & checks specific insight items
   |        --> User clicks "Approve Selected"
   |        --> POST /api/temp-chat/approve-insights
   |        --> Persists ONLY sanitized LearningEvent(tutor.temporary_chat.signal_approved, weight=0.5)
   |            (NO transcript, NO conversation_id)
   '-- (NEVER allowed) --> Direct write to topic_messages / learning_events / logs
```

### D. Integrated Assessment Experience (All 3 Modes)

All three assessment modes launch **contextually inside the workspace** (via an Assessment Modal or Expanded Drawer) without navigating away from the active conversation.

#### Assessment Reliability, Validation & Safe Fallback Rules
1. **Canonical Content First:** Whenever a suitable curated question exists in `content_items`/`content_versions` (`question_item`) for the mapped topic/concept and difficulty, the backend **must prefer canonical content** over AI generation.
2. **Code-Output Prediction — Curated Canonical Content Only (MVP):**
   - **Static linting does not establish the correctness of an AI-generated program's expected output.**
   - Therefore, for MVP (`WS-04`), **Code-Output Prediction questions MUST come strictly from curated canonical content (`content_items`/`content_versions`) with trusted expected answers**.
   - **Do not present AI-generated Code-Output Prediction questions** unless a trustworthy validation method is separately established and approved. When no curated canonical Output-Prediction item exists for an open topic, the workspace displays a clear `StatusState` explaining that curated tracing items are available for canonical topics and offers an MCQ Check or canonical practice instead.
3. **Strict Schema Validation for AI-Generated MCQs:** AI-generated MCQs may proceed when no suitable canonical MCQ exists, provided every generated item passes strict Pydantic (`extra="forbid"`) structural and semantic validation on the backend before reaching the student:
   - Exactly 4 distinct, non-empty options; exactly one `correct_option_index` (`0..3`); non-empty question stem; and non-empty explanation aligned with the correct option.
4. **No Unsafe Code Execution for Question Validation:** The backend **must never** execute arbitrary AI-generated code in-process or on the host to validate assessment questions.
5. **Rejection & Zero-Evidence Rule:** Any generated item that fails schema validation is **rejected and discarded** before presentation and **never** creates `assessment_items`, `LearningEvent`, or `DerivedEvidence` records.
6. **Safe Fallback:** If local AI is unavailable, busy (`max_active=1`), times out, or produces invalid output, the backend falls back to canonical question items if available; otherwise it returns a sanitized, recoverable error rendered via `StatusState` without corrupting session state.
7. **Authoritative Backend Grading & Evidence Separation:** Correct answers/keys are **never** sent to the client prior to submission. Grading is strictly backend-authoritative, submissions are idempotent (`idempotency_key`), and theoretical vs. practical & language-specific evidence boundaries remain enforced.

#### Mode 1: MCQ Assessments
1. **Entry Point:** Quick action chip `"MCQ Check"`, inline `"Check Understanding"` button on a lecture/tutor turn, or contextual recommendation trigger.
2. **Question Generation:** Canonical `question_item` first; validated local AI fallback (`question_generation` task family) with backend `AIProvenance`.
3. **Question Presentation:** Focused modal/drawer displaying 1–5 questions with progress indicator, keyboard-accessible radio group (`1–4` / arrow keys), and language/concept badge.
4. **Answer Submission:** Explicit `"Submit Answer"` action sending `assessment_session_id`, `item_id`, `selected_option_index`, and client `idempotency_key`.
5. **Hint Access:** Right-rail `Hints` tab (or inline `"Need a Hint?"` drawer) pre-bound to the active question stem; sequential levels `1 → 4` with Level 4 confirmation gate.
6. **Evaluation:** Deterministic exact-match comparison against the stored answer key on the backend.
7. **Feedback:** Immediate per-question and end-of-set explanation of why the chosen option is right/wrong, distractor misconception note, and link to relevant lecture section.
8. **Completion State:** `completed` summary card posted into the Center conversation timeline (`score`, `passed/needs_review`, `"Review Feedback"`).
9. **Persistence:** `assessment_sessions`, `assessment_items`, `assessment_attempts` in SQLite.
10. **Learning-Event Generation:** `assessment.mcq.attempted` (`evidence_origin="direct_attempt"`, `evaluation_method="deterministic"`, `outcome_status="correct"|"incorrect"`).
11. **Evidence Derivation:** Updates `DerivedEvidence` (`weight=1.0`), `ConceptMasteryRecord` (only when mapped to a valid canonical `concept_id`, in target `language_slug`), and `SkillDimensionProfile` (`conceptual_understanding` primary, `problem_solving` secondary)—**strictly theoretical, never inflating practical coding dimensions**.

#### Mode 2: Code-Output Prediction
1. **Entry Point:** Quick action chip `"Predict Output"` or inline `"Trace Output"` button beneath a canonical topic/concept or curated code example.
2. **Question Generation:** **Curated canonical tracing items (`content_items`/`content_versions`) with trusted expected answers only** for MVP (`WS-04`). AI-generated output-prediction questions are not presented unless a trustworthy validation method is separately established and approved.
3. **Question Presentation:** Modal/drawer with read-only syntax-highlighted `CodeMirrorEditor` snippet, optional line-numbers, and exact-output input box (or structured multi-choice output variants for beginner difficulty).
4. **Answer Submission:** Explicit `"Check Prediction"` with `idempotency_key`.
5. **Hint Access:** `HintPanel` pre-populated with `category="debugging"`, `code_snippet`, and `problem_prompt`; sequential `1 → 4` with Level 4 confirmation gate.
6. **Evaluation:** Deterministic backend comparison of normalized predicted output against expected output (zero arbitrary code execution required).
7. **Feedback:** Side-by-side `Your Prediction` vs. `Expected Output`, step-by-step execution trace, and highlighted misconception (e.g., off-by-one loop bound, integer division, C++ pass-by-value vs. reference).
8. **Completion State:** `completed` summary card in the conversation timeline.
9. **Persistence:** `assessment_sessions`, `assessment_items`, `assessment_attempts`.
10. **Learning-Event Generation:** `assessment.output_prediction.attempted` (`evidence_origin="direct_attempt"`, `evaluation_method="deterministic"`).
11. **Evidence Derivation:** Updates `code_tracing` (primary) and `syntax_knowledge`, `conceptual_understanding` (secondary) in `SkillDimensionProfile`, plus `ConceptMasteryRecord` (if mapped to canonical `concept_id`) and `RecurringMistakeRecord` on failure.

#### Mode 3: Practical Coding Challenges
1. **Entry Point:** Quick action chip `"Coding Challenge"`, inline `"Practice Coding"` button on a lecture/tutor turn, or `"Open in Coding Drawer"` from a recommendation.
2. **Question Generation:** Canonical coding prompt + test cases if available, or validated local AI (`question_generation`) generating problem statement, starter code, constraints, and deterministic test cases (`stdin` + `expected_stdout`).
3. **Question Presentation:** Expanded split-pane inside the workspace: problem specification + test cases on the left/top, `CodeMirrorEditor` + `stdin` + Run/Submit controls on the right/bottom.
4. **Answer Submission:**
   - `"Run Sample"` executes current code with custom or sample `stdin` via `POST /api/coding-lab/execute`.
   - `"Submit Solution"` runs the challenge test suite out-of-process through `ContainerExecutionAdapter` with `idempotency_key`.
5. **Hint Access:** `HintPanel` automatically receives `code_snippet`, `problem_prompt`, and latest `stderr`/`error_output` from execution.
6. **Evaluation & Fail-Closed Sandbox Behavior:**
   - **When sandbox is available (Podman/Docker via WSL2):** Deterministic pass/fail per test case based on exit status, stdout match, timeout, and compile/runtime errors.
   - **When sandbox is unavailable (`sandbox_unavailable`):** **Fail closed.** The UI clearly displays `"Execution Sandbox Unavailable — Host container runtime (Podman/Docker) is not installed. Code cannot be executed or graded automatically."` Student may still draft code, save to Code Library, or request AI/Hint review in **Non-Executing Draft Mode**, which **never** claims execution succeeded and **never** emits passing `coding.execution.attempted` mastery evidence.
7. **Feedback:** Test-case diff (expected vs. actual stdout), compiler/runtime error diagnosis, and targeted debugging reinforcement.
8. **Completion State:** `passed`, `needs_work`, or `draft_unexecuted` (when sandbox unavailable) posted to the conversation timeline.
9. **Persistence:** `assessment_sessions`, `assessment_items`, `assessment_attempts`, plus optional `"Save to Personal Code Library"`.
10. **Learning-Event Generation:** `coding.execution.attempted` (`evidence_origin="execution_result"`, `evaluation_method="deterministic"`) and `coding.debugging.attempted` when fixing failed runs. (`unavailable` outcomes carry `weight = 0.0`.)
11. **Evidence Derivation:** Updates **practical dimensions only** (`code_execution`, `code_construction`, `debugging_correction` primary; `syntax_knowledge`, `problem_solving` secondary), `ConceptMasteryRecord` (if mapped to canonical `concept_id`, for target `language_slug`), and `RecurringMistakeRecord` (`error_category="syntax"|"runtime"|"logic"`).

### E. Assessment Feedback & Reinforcement

After any assessment submission:
1. **Immediate Evaluation & Diagnosis:** Shows exact outcome, strengths demonstrated, and specific errors made.
2. **Misconception & Recurring Pattern Detection:** Cross-references `RecurringMistakeRecord` (`active` mistakes) to flag repeated patterns (e.g., *"3rd occurrence of off-by-one loop boundary in Python"*).
3. **Targeted Reinforcement Actions:** Offers 1-click contextual next steps:
   - `"Explain This Mistake in Tutor"` (injects sanitized assessment item + student answer into Center Tutor)
   - `"Open Revision Sheet"` (switches Right Panel to `Revision & Feedback` tab)
   - `"Try Similar Challenge"` (generates a targeted follow-up item at adjusted difficulty)
   - `"Practice in Coding Drawer"` (pre-loads broken or starter snippet)
4. **Mastery Separation Enforcement:** Conceptual/MCQ/Output-Prediction results update theoretical/tracing dimensions only; practical coding ability (`code_construction`, `code_execution`, `debugging_correction`) updates **only** from verified out-of-process execution results.

### F. Cross-Language Learning & Knowledge Transfer

When a student switches or studies a concept in a new language (e.g., moving from **Python** to **C++**):
1. **Context Inspection:** Context assembly inspects `ConceptMasteryRecord` for shared `concept_id` across `language_slug = NULL` (conceptual), `"python"`, and `"cpp"`.
2. **Transfer-Aware Tutoring:** If the student has `proficient`/`mastered` status in Python `loops` (`concept_slug="loops"`), the C++ lecture/tutor:
   - Acknowledges prior conceptual/Python familiarity (avoids re-explaining what iteration is from scratch).
   - Explicitly focuses on **C++20 language-specific differences and pitfalls** (e.g., `for (int i = 0; i < n; ++i)` vs. `range()`, static typing, braces, undefined behavior).
   - Surfaces a contextual **Cross-Language Comparison Card** (powered by `/api/cross-language/compare`) in the Center stream or Right Panel.
3. **Strict Non-Inflation Rule:** Competence in Python (`language_slug="python"`) **never** automatically marks C++ (`language_slug="cpp"`) as `proficient` or `mastered`. C++ mastery starts at `insufficient_evidence` until C++-specific assessment or execution evidence is recorded.

### G. Continuous Personalization & Evidence Integrity Flow

```
+-------------------------------------------------------------------+
| Meaningful Learning Activities                                    |
| - MCQ / Output Prediction / Practical Coding Assessments          |
| - Coding Lab Executions & Debugging                               |
| - Hint Requests (Level 4 reveal penalizes independent_perf)       |
| - Approved Permanent / Temp Chat Signals (explicitly approved)    |
| - Neutral Quick Revision (logged as weight = 0.0)                 |
+-------------------------------------------------------------------+
                                  |
                                  v
+-------------------------------------------------------------------+
| Idempotent LearningEvent Ledger (learning_events)                 |
| - Unique (student_id, idempotency_key) + SHA-256 payload_hash     |
| - Distinct event.id counting; replays return existing row         |
+-------------------------------------------------------------------+
                                  | (post-commit deterministic hook)
                                  v
+-------------------------------------------------------------------+
| Deterministic Derivation (learning_profile_derivation.py, v1)     |
| - Unique DerivedEvidence (event_id, rule_ver, dim, class)         |
| - Weights: 1.0 deterministic/exec, 0.7 AI, 0.5 approved signal,   |
|            0.0 neutral revision or sandbox_unavailable            |
| - Recency: 1.0 (<=30d), 0.75 (31-90d), 0.50 (>90d)                |
| - Updates: LearningProfile, ConceptMasteryRecord (if concept_id), |
|            SkillDimensionProfile, RecurringMistakeRecord,         |
|            ProfileSnapshot                                        |
+-------------------------------------------------------------------+
                                  |
         +------------------------+------------------------+
         v                        v                        v
+-----------------+     +------------------+     +------------------+
| Recommendations |     | Personalized     |     | Future Lecture & |
| (5-tier rules)  |     | Revision Queue   |     | Tutor Context    |
+-----------------+     +------------------+     +------------------+
```

#### Open-Topic Learning Evidence & Analytics Policy
1. **Canonical Curriculum Isolation:** Open-topic conversations (`topic_id = NULL`) never create rows in canonical `topics`, `subtopics`, or `concepts`. AI-generated `custom_concept_labels` are display/context metadata only.
2. **Conversation Linkage & Explicit Concept Confirmation:** Open-topic `LearningEvent`s carry `topic_id = NULL`, `language_slug` (`"python"`, `"cpp"`, or `NULL`), and link back to their originating conversation via `session_id` / `details_json.conversation_id`. `concept_id` is populated **only after explicit student confirmation** of a detected canonical `Concept`; unconfirmed suggestions remain display-only candidates and keep `concept_id = NULL`.
3. **Analytics Contribution (`analytics_service.py`):** Events with `topic_id = NULL` and `concept_id = NULL` **already** contribute to overall and language-scoped (`conceptual` / `python` / `cpp`) activity counts and buckets in `analytics_service.py` (`LearningEvent` queries do not require `topic_id IS NOT NULL`), while canonical `topics_completed` / `concepts_total` denominators remain strictly unpolluted.
4. **Mastery Non-Inflation (`learning_profile_derivation.py`):** Events with `concept_id = NULL` contribute to `SkillDimensionProfile` (separated by `language_slug` and `THEORETICAL_DIMENSIONS` vs. `PRACTICAL_DIMENSIONS`), while `learning_profile_derivation.py`'s `if ev.concept_id is not None:` guard guarantees that events without a valid canonical concept association **cannot create or inflate `ConceptMasteryRecord`**.

#### Duplicate & Unreliable Evidence Safeguards
- **Idempotency:** Every client submission generates a unique `idempotency_key`; duplicate retries with identical `payload_hash` replay without double-counting, while mismatched hashes return `409 Conflict`.
- **Derivation Deduplication:** `DerivedEvidence` enforces `uq_derived_evidence_idemp` (`source_event_id`, `rule_version`, `skill_dimension`, `classification`).
- **Neutral Revision Guard:** `revision.activity.completed` with `outcome_status="recorded"` receives `weight = 0.0` and `neutral_practice`.
- **Unavailable Execution Guard:** Failed sandbox checks (`sandbox_unavailable`) receive `weight = 0.0` and never alter mastery.
- **Hint Dependency Guard:** Revealing a Level 4 solution (`solution_revealed=True`) emits `hint_dependent` on `independent_performance` (`positive=False`), preventing inflated mastery from solution-copying.
- **Analytics Distinctness:** Analytics counts distinct `LearningEvent.id` values across separated Conceptual / Python / C++ buckets.

---

## 5. Consolidated Privacy, Security & Quality Requirements

1. **No Browser Storage of Private Learning Data:** Only UI theme (`THEME_STORAGE_KEY`) and non-sensitive panel chrome state (collapsed booleans, widths, active right-rail tab) may use `localStorage`.
2. **Zero Unsanctioned Persistence from Temp Chat:** Ephemeral turns live only in React memory and stateless HTTP payloads.
3. **Trusted Backend Provenance:** Every AI-generated lecture, tutor message, assessment item, and feedback card carries backend-constructed `AIProvenance` (`model`, `provider`, `template_id`, `template_version`, `generated_at`).
4. **Sanitized Error Surfaces:** All API errors flow through `parseApiErrorResponse()` without leaking internal paths, stack traces, or raw runtime config.
5. **Fail-Closed Execution:** Practical coding challenges and Coding Drawer executions never bypass `ContainerExecutionAdapter` or fall back to host `eval`/`exec`.

---

## 6. Amendment / Change Log (`UX-01-REFINE`)

| Area | Refinement Applied |
|---|---|
| **Global AI Status (`§2.2`)** | Scoped `WS-01` status pill strictly to client-instance-initiated requests + existing API error responses (`ai_busy`, offline, timeout); prohibited polling or claiming backend-wide occupancy; documented optional future backend-wide endpoint separately. |
| **Accessibility & Responsive (`§3.5`)** | Added keyboard-accessible `role="separator"` resize handles with min/max clamping, input-safe shortcut guards, `Escape` dirty-buffer confirmation, mobile drawer focus-trap + focus-restoration rules, explicit `<label>`/`id`/`name` hygiene, and mandatory manual WCAG 2.1 AA verification items. |
| **Open-Topic Descriptor (`§4.A`)** | Aligned fields with `0009_open_topic_workspace` (`topic_id=NULL`, `custom_topic_title`, `language_slug`, `detected_concept_slugs_json`, `custom_concept_labels_json`, `generated_lectures.conversation_id`). |
| **Assessment Reliability (`§4.D`)** | Added canonical-first preference, strict Pydantic validation (`extra="forbid"`), zero arbitrary code execution for question validation, rejection/zero-evidence rule, safe fallback, and authoritative backend grading (Output-Prediction subsequently restricted to curated canonical content only in `UX-01-FINALIZE`). |
| **Open-Topic Evidence (`§4.G`)** | Documented exact contribution of `topic_id=NULL, concept_id=NULL` events to `analytics_service.py` and `SkillDimensionProfile` while guaranteeing `ConceptMasteryRecord` non-inflation and canonical curriculum isolation. |
| **Final Decisions (`UX-01-FINALIZE`)** | Recorded Product-Owner decisions: (1) preserve legacy routes as functional compatibility routes opening workspace modes where appropriate; (2) defer backend-wide AI occupancy (`WS-01` client-scoped only); (3) require explicit student confirmation for open-topic canonical concept attribution; (4) Java parity precedes deferred AI Code Analyzer in `WS-06`; (5) Code-Output Prediction uses curated canonical content with trusted answers only for MVP (`WS-04`), while AI-generated MCQs use strict Pydantic validation. |
