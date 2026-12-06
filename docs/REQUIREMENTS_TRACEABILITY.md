# Study Buddy — Requirements Traceability Document

**Project:** Study Buddy — An AI-Powered Personalized Programming Learning Companion  
**Document ID:** `docs/REQUIREMENTS_TRACEABILITY.md`  
**Status:** Baseline Requirements Traceability (Phase 0, Task `P00-T03`)  
**Implementation Status:** Not Started (Planning & Documentation Only)

---

## 1. Document Purpose and Authority

This document establishes complete, auditable requirements traceability for **Study Buddy** across:
- Original product vision and functional requirements (`project-reference/01_Original_Project_Proposal.md`)
- Authoritative 21-phase engineering plan and architectural safeguards (`project-reference/02_Final_Master_Development_Blueprint.md`)
- Target machine and workspace reconnaissance baseline (`project-reference/03_P00-T01_Reconnaissance_Report.md`)
- Source authority rules (`project-reference/SOURCE_INDEX.md`)

### Authority & Precedence
1. **Product Scope Authority:** `01_Original_Project_Proposal.md` defines what Study Buddy must ultimately deliver. No requirement may be silently dropped.
2. **Engineering & Sequencing Authority:** `02_Final_Master_Development_Blueprint.md` defines the authoritative 21-phase roadmap (Phase 0 through Phase 20), architectural boundaries, and derived engineering safeguards.
3. **Environmental Baseline:** `03_P00-T01_Reconnaissance_Report.md` provides the factual machine constraints (Windows 11 Home, 16 GB RAM, Intel Core i7-13620H, integrated Intel UHD Graphics with no discrete VRAM, ~61.63 GiB free on `C:`, ~232.55 GiB free on `D:`, Git/Node/Python/Java/GCC installed, no local LLM runtime or Docker/Podman/WSL installed).

---

## 2. Requirement Classification and ID Convention

Every requirement is assigned a unique, immutable identifier using the format `<PREFIX>-<NNN>`:

| Prefix | Category | Scope |
|---|---|---|
| `FR` | Functional Requirements | User-facing capabilities across the 17 consolidated modules and language support |
| `NFR` | Non-Functional Requirements | Local-first operation, offline capability, portability, reliability, performance |
| `AI` | AI & Local Intelligence Requirements | Local LLM integration, structured outputs, provenance, validation, no-cloud-fallback |
| `DATA` | Data, Privacy & Persistence Requirements | Local storage, schema/migrations, backup/restore, temporary chat privacy |
| `UX` | UI/UX Requirements | Modern GUI, themes, split-window workspace, persistent navigation, responsiveness |
| `SEC` | Security & Code Execution Requirements | Isolated execution boundary, resource limits, least privilege, local binding |
| `INT` | Cross-Module Integration Requirements | Shared learning-event contract, profile evidence pipeline, cross-module feedback loops |

### Classification Labels
- **Source-Stated:** Explicitly requested in `01_Original_Project_Proposal.md`.
- **Derived Engineering:** Introduced by `02_Final_Master_Development_Blueprint.md` (or derived to make a source requirement testable/safe/reliable) without altering original product scope.

### Priority Labels (from Original Proposal)
- **Required:** Explicitly mandatory in the original proposal (including C++ and Python).
- **Preferred:** Explicitly marked as preferred in the original proposal (e.g., Java support).
- **Not Specified:** Not assigned a priority label in the original proposal (typically derived engineering requirements).

---

## 3. Project-Level Requirements

| ID | Category | Requirement Statement | Priority | Source |
|---|---|---|---|---|
| `FR-001` | FR | Support **C++** programming: concept learning, syntax explanations, code writing, execution, and debugging. | Required | Proposal §3.2, §8 |
| `FR-002` | FR | Support **Python** programming: concept learning, syntax explanations, code writing, execution, and debugging. | Required | Proposal §3.2, §8 |
| `FR-003` | FR | Support **Java** programming as an additional language with concept learning, syntax, code writing, execution, debugging, assessments, and cross-language transfer. | Preferred | Proposal §3.2, §8; Blueprint §2, Phase 12 |
| `NFR-001` | NFR | Operate as a locally hosted web application with core data, AI, and execution on the student's machine. | Required | Proposal §1, §5; Blueprint §2 |
| `NFR-002` | NFR | Minimize dependence on external services and remain usable without an internet connection after local components/models are installed. | Required | Proposal §1, §3.1; Blueprint §2 |
| `NFR-003` | NFR | Preserve future online deployment compatibility by avoiding hardwired single-machine business logic, without prematurely building cloud multi-tenancy. | Required | Proposal §1, §5, §8; Blueprint §2, §3.10 |
| `NFR-004` | NFR | Organize the application as a modular monolith with clear backend service boundaries; UI must not call the LLM runtime, database, or compiler directly. | Not Specified | Blueprint §3.1 |

---

## 4. Complete Functional Requirements Register (17 Consolidated Modules)

### Module 1: Dashboard
- `FR-010`: Display overall learning progress with a clearly defined calculation. *(Source-Stated, Proposal §3.14; Blueprint Phase 19)*
- `FR-011`: Display topic-wise mastery levels and skill-dimension detail where useful. *(Source-Stated, Proposal §3.14; Blueprint Phase 19)*
- `FR-012`: Display strong and weak concepts with links to supporting evidence. *(Source-Stated, Proposal §3.14; Blueprint Phase 19)*
- `FR-013`: Display recent quiz/assessment results and coding practice history. *(Source-Stated, Proposal §3.14; Blueprint Phase 19)*
- `FR-014`: Display frequently repeated mistakes, recently studied topics, and pending learning activities. *(Source-Stated, Proposal §3.14; Blueprint Phase 19)*
- `FR-015`: Display recommended next topics and personalized revision suggestions. *(Source-Stated, Proposal §3.14; Blueprint Phase 19)*
- `FR-016`: Display learning progress across C++, Python, and Java separately and in summarized form, with quick navigation to all major modules. *(Source-Stated, Proposal §3.14; Blueprint Phase 19)*

### Module 2: Local AI Engine
- `FR-020`: Integrate a locally running LLM as the primary AI engine across all AI-backed modules rather than as an isolated chatbot. *(Source-Stated, Proposal §3.1)*
*(Additional technical/reliability requirements for the Local AI Engine are captured in Section 6: `AI-001` through `AI-008`.)*

### Module 3: AI Concept Tutor (Systematic Learning Path & Lectures)
- `FR-030`: Organize programming education into a systematic curriculum hierarchy (subjects, topics, subtopics) with beginner-to-advanced levels. *(Source-Stated, Proposal §3.15; Blueprint §3.2, Phase 3)*
- `FR-031`: Track topic completion and maintain prerequisite concept awareness while allowing students to freely explore any topic. *(Source-Stated, Proposal §3.15; Blueprint §3.3, Phase 3)*
- `FR-036`: Validate prerequisite relationships against missing references and accidental cycles. *(Derived Engineering, Blueprint §3.3, Phase 3)*
- `FR-032`: Provide a dedicated learning environment per topic containing an AI-generated personalized lecture, concept explanations, examples/analogies, code demonstrations, syntax explanations, key points, and common mistakes. *(Source-Stated, Proposal §3.5)*
- `FR-033`: Generate and store a concise topic summary independently accessible from the full lecture and conversation. *(Source-Stated, Proposal §3.5; Blueprint Phase 6)*
- `FR-034`: Adapt generated lectures to individual learning preferences and previous performance while keeping canonical topic identity stable. *(Source-Stated, Proposal §3.5; Blueprint §3.4)*
- `FR-035`: Maintain a topic-specific learning history and link each topic to associated quizzes and coding exercises. *(Source-Stated, Proposal §3.5)*

### Module 4: Permanent Topic Chats
- `FR-040`: Provide a persistent AI conversation per topic/language context (e.g., C++ → Loops, Python → Lists, Java → OOP). *(Source-Stated, Proposal §3.5, §3.6)*
- `FR-041`: Store permanent topic-chat histories locally so students can reopen discussions and ask follow-up questions with retained context across restarts. *(Source-Stated, Proposal §3.5, §3.6; Blueprint Phase 6)*
- `FR-042`: Extract meaningful educational evidence (learning-related mistakes and weaknesses) from retained permanent topic conversations to update the cumulative learning profile and personalization system, distinct from Temporary Chat. *(Source-Stated, Proposal §3.6; Blueprint Phase 6, 15)*

### Module 5: Temporary AI Chat
- `FR-050`: Provide a separate, session-based Temporary AI Chat mode for quick questions, experimentation, and general discussions. *(Source-Stated, Proposal §3.6)*
- `FR-051`: Allow students to choose between Permanent and Temporary conversation modes. *(Source-Stated, Proposal §3.6)*
*(Privacy and signal-extraction rules for Temporary AI Chat are captured in `DATA-005` through `DATA-007` and `INT-005`.)*

### Module 6: Learning Profile
- `FR-060`: Maintain a persistent, continuously updated, cumulative learning profile for the student across sessions. *(Source-Stated, Proposal §3.3, §10)*
- `FR-061`: Identify and track strong areas, weak areas, recurring mistakes (syntax, logical, conceptual, output prediction), and learning preferences. *(Source-Stated, Proposal §3.3)*
*(Multidimensional profile requirements are detailed in Section 7.)*

### Module 7: Personalization Engine
- `FR-070`: Recommend what the student should study next using prerequisites, learning-path sequence, and current profile evidence. *(Source-Stated, Proposal §3.4; Blueprint Phase 16)*
- `FR-071`: Adjust assessment difficulty according to validated recent performance. *(Source-Stated, Proposal §3.4; Blueprint Phase 16)*
- `FR-072`: Recommend additional examples/explanations when conceptual understanding is weak, and practical coding exercises when theoretical knowledge is strong but coding ability is weak. *(Source-Stated, Proposal §3.4; Blueprint Phase 16)*
- `FR-073`: Identify concepts requiring revision, recommend targeted practice for recurring mistakes, and avoid unnecessary repetition of mastered material. *(Source-Stated, Proposal §3.4; Blueprint Phase 16)*

### Module 8: Assessment Center
- `FR-080`: **Theoretical MCQs:** Provide multiple-choice questions on programming concepts with automatic evaluation and explanations for correct/incorrect answers. *(Source-Stated, Proposal §3.7; Blueprint Phase 9A; deterministic authority covered by `AI-007`)*
- `FR-081`: **Conceptual Questions:** Provide free-text conceptual questions with AI-assisted evaluation and identification of conceptual misunderstandings. *(Source-Stated, Proposal §3.7; Blueprint Phase 9B)*
- `FR-082`: **Code Output Prediction (C++ and Python):** Provide code snippets in C++ and Python where students predict output, evaluated against validated expected output with explanations of execution behavior. *(Source-Stated, Proposal §3.7; Blueprint Phase 8, 9C)*
- `FR-083`: **Dry-Run and Code-Tracing Exercises (C++ and Python):** Provide structured manual tracing exercises in C++ and Python tracking variable values, state transitions, loops, conditions, and functions against a reference trace. *(Source-Stated, Proposal §3.7; Blueprint Phase 8, 9D)*
- `FR-084`: **Difficulty Levels:** Support Beginner, Intermediate, and Advanced difficulty metadata and selection across assessments. *(Source-Stated, Proposal §3.7; Blueprint Phase 9)*
- `FR-085`: **Personalized Assessments:** Adapt assessment selection/generation to the student's learning profile and recommend practice for question types causing difficulty. *(Source-Stated, Proposal §3.7)*
- `FR-086`: **Code Output Prediction (Java):** Provide Java code-output prediction exercises evaluated against validated expected output with execution explanations. *(Source-Stated, Preferred, Proposal §3.7; Blueprint Phase 8, 12)*
- `FR-087`: **Dry-Run and Code-Tracing Exercises (Java):** Provide Java manual code-tracing exercises checked against a reference trace. *(Source-Stated, Preferred, Proposal §3.7; Blueprint Phase 8, 12)*

### Module 9: Hint System
- `FR-090`: Provide progressive 4-stage hints instead of immediately revealing answers: (1) small clue, (2) specific conceptual/logic explanation, (3) approach/step guidance, (4) final complete explanation with reasoning. *(Source-Stated, Proposal §3.8; Blueprint Phase 10)*
- `FR-091`: Require explicit student action to advance hint stages, prevent low-level hints from leaking the final answer, and record hint frequency/levels as learning evidence. *(Source-Stated, Proposal §3.8; Blueprint Phase 10)*

### Module 10: Coding Lab
- `FR-100`: Provide an integrated code editor with syntax highlighting, code editing, language switching between **C++ and Python**, and multi-file/saved-snippet workspace support. *(Source-Stated, Required, Proposal §3.9; Blueprint Phase 11)*
- `FR-101`: Execute student code via the isolated execution service, displaying stdout/stderr, compile/runtime diagnostics (with line/column info when available), exit status, and timeout/resource-limit outcomes. *(Source-Stated, Proposal §3.9; Blueprint Phase 8, 11–12)*
- `FR-102`: Support stopping/canceling running programs and preserving topic/exercise context when moving between lectures and coding. *(Derived Engineering, Blueprint Phase 11)*
- `FR-103`: Extend the integrated code editor and language-switching workflow to **Java** using the shared editor and workspace contracts. *(Source-Stated, Preferred, Proposal §3.9; Blueprint Phase 12)*

### Module 11: AI Code Analyzer
- `FR-110`: Analyze student-written code to identify syntax errors, logical errors, inefficient/incorrect approaches, code quality issues, and concepts needing revision. *(Source-Stated, Proposal §3.9; Blueprint Phase 13)*
- `FR-111`: Provide AI code assistance to explain submitted code, suggest corrections, fix/improve/rewrite code, and show clear diffs between original and corrected versions. *(Source-Stated, Proposal §3.9; Blueprint Phase 13)*
- `FR-112`: Prioritize teaching why a correction is necessary and require explicit student action to apply a suggested fix; never silently overwrite original student code. *(Source-Stated, Proposal §3.9; Blueprint Phase 13)*

### Module 12: Personal Code Library
- `FR-120`: Allow students to save practice code and multi-file projects locally with title, programming language, and optional topic/concept/exercise associations. *(Source-Stated, Proposal §3.10; Blueprint Phase 14)*
- `FR-121`: Support browsing, searching, filtering, reopening in Coding Lab, and editing saved code while preserving previous/corrected versions. *(Source-Stated, Proposal §3.10; Blueprint Phase 14)*
- `FR-122`: Connect previous coding attempts and saved submissions in the Personal Code Library (with concept, topic, and exercise associations) to learning-profile performance analysis, identification of recurring coding difficulties, and future targeted revision. *(Source-Stated, Proposal §3.10; Blueprint Phase 14–15)*

### Module 13: Cross-Language Learning
- `FR-130`: Enable students to switch a learned concept to another language (C++, Python, Java) without repeating language-neutral conceptual lectures when mastery is already evidenced. *(Source-Stated, Proposal §3.2, §3.11; Blueprint Phase 17)*
- `FR-131`: Provide side-by-side syntax comparisons, equivalent code examples, language behavior differences, language-specific common mistakes, and targeted difference-focused practice exercises. *(Source-Stated, Proposal §3.11; Blueprint Phase 17)*

### Module 14: Quick Revision
- `FR-140`: Provide a Quick Revision Center accessible from lecture, assessment, and coding areas with concise topic summaries, key concepts/rules, syntax references, code examples, and common mistakes. *(Source-Stated, Proposal §3.12; Blueprint Phase 18)*

### Module 15: Personalized Revision
- `FR-150`: **Complete Topic Revision:** Revise an entire topic via summarized lecture, key examples, and assessment. *(Source-Stated, Proposal §3.13; Blueprint Phase 18)*
- `FR-151`: **Weak Areas Revision:** Target only concepts/dimensions identified as weak by the learning profile. *(Source-Stated, Proposal §3.13; Blueprint Phase 18)*
- `FR-152`: **Mistakes-Only Revision:** Target previous incorrect answers, coding errors, and recurring misunderstandings. *(Source-Stated, Proposal §3.13; Blueprint Phase 18)*
- `FR-153`: **Syntax-Only Revision:** Quickly review language-specific syntax, structures, and code patterns. *(Source-Stated, Proposal §3.13; Blueprint Phase 18)*
- `FR-154`: **Conceptual Revision:** Revise concepts that are theoretically misunderstood or difficult to explain. *(Source-Stated, Proposal §3.13; Blueprint Phase 18)*
- `FR-155`: **Previous Learning Revision:** Revisit previously studied topics and older learning sessions using saved history. *(Source-Stated, Proposal §3.13; Blueprint Phase 18)*

### Module 16: Learning Analytics
- `FR-160`: Aggregate and expose historical performance views: recent quiz results, coding practice history, frequently repeated mistakes, recently studied topics, and explainable evidence trails. *(Source-Stated, Proposal §3.14, §7; Blueprint Phase 15, 19)*

### Module 17: Settings and Preferences
- `FR-170`: Provide configuration and persistence for dark/light theme, explicit learning preferences (explanation style, difficulty, examples/analogies), local LLM configuration, and storage paths. *(Source-Stated, Proposal §4.2, §5, §7; Blueprint Phase 1–2, 20)*

---

## 5. Non-Functional Requirements

| ID | Requirement Statement | Priority | Source |
|---|---|---|---|
| `NFR-005` | Bundle all required frontend assets (fonts, scripts, icons) locally so the UI has zero runtime dependency on external CDNs. | Not Specified | Blueprint §3.10 |
| `NFR-006` | Provide graceful degraded operation when the local LLM is unavailable: non-AI navigation, stored lectures/summaries, code library, and deterministic assessments must remain usable. | Not Specified | Blueprint §3.7 |
| `NFR-007` | Target machine resource constraint: local AI model selection, compilation, and execution must operate reliably within 16 GB system RAM and CPU/integrated-GPU limits (no discrete VRAM). | Not Specified | Recon Report §D, §I; Blueprint §3.7 |
| `NFR-008` | Support configurable storage paths for database, generated content, and saved code so large assets can be placed on `D:` (~232.55 GiB free) if `C:` (~61.63 GiB free) is constrained. | Not Specified | Recon Report §E, §I; Blueprint §3.10, Phase 2 |

---

## 6. AI and Local Intelligence Requirements

| ID | Requirement Statement | Priority | Source |
|---|---|---|---|
| `AI-001` | Route all AI-backed features through one backend-owned AI service layer with a replaceable provider/runtime adapter. | Not Specified | Blueprint §3.7, Phase 5 |
| `AI-002` | Never silently fall back to an external/cloud AI API when the local model is unavailable or fails. | Required | Proposal §1, §3.1; Blueprint §2, §3.7 |
| `AI-003` | Benchmark candidate local LLM runtimes/models on the actual target machine for quality, latency, memory footprint, and stability before final selection. | Not Specified | Blueprint §3.7, Phase 0 |
| `AI-004` | Use centralized, versioned prompt templates and attach model/runtime/prompt provenance to all generated artifacts and AI evaluations. | Not Specified | Blueprint §3.4, §3.7 |
| `AI-005` | Enforce structured output schemas and validate/parse AI responses before displaying or saving; failed generation must not overwrite previously valid artifacts. | Not Specified | Blueprint §3.4, §3.7 |
| `AI-006` | Implement bounded timeouts, cancellation, controlled concurrency/queueing, and clear user-facing error/retry states for all AI requests. | Not Specified | Blueprint §3.7 |
| `AI-007` | Ensure deterministic checks (MCQ marking, exact output comparison, reference trace checks, mastery rules) remain authoritative over LLM outputs where applicable. | Not Specified | Blueprint §2, §3.7 |
| `AI-008` | Maintain a lightweight local educational content lifecycle distinguishing `draft/generated`, `validated/usable`, `rejected`, and `superseded/archived` states, preserving versions used in historical attempts. | Not Specified | Blueprint §3.4, Phase 3, 9 |
| `AI-009` | Handle uncertainty transparently in AI-assisted conceptual evaluation so AI scoring/feedback is not presented as infallible. | Not Specified | Blueprint Phase 9 (9B) |
| `AI-010` | Clearly distinguish confirmed compiler/runtime diagnostics from AI-suspected issues during code analysis. | Not Specified | Blueprint Phase 13 |

---

## 7. Learning Profile and Personalization Requirements

| ID | Requirement Statement | Priority | Source |
|---|---|---|---|
| `INT-001` | Represent a **multidimensional learning profile** rather than reducing student ability to a single overall percentage, tracking applicable dimensions: theoretical understanding/explanation, concept recognition, code-output prediction, manual tracing/dry-run, syntax knowledge, code construction, debugging, and code comprehension. | Not Specified | Blueprint §1, §3.6, Phase 15 |
| `INT-002` | Separate **language-neutral concept understanding** from **language-specific implementation competence** (C++, Python, Java) via shared concept IDs. | Required | Proposal §3.2; Blueprint §3.3, Phase 3, 15, 17 |
| `INT-003` | Account for evidence quality, sample count, recency, and confidence in profile projections; a single attempt must not automatically claim mastery. | Not Specified | Blueprint §3.6, Phase 15 |
| `INT-004` | Keep **explicit learning preferences** (student-selected) separate from **inferred preferences** (system-observed), and make all profile conclusions and recommendations explainable with supporting evidence links. | Not Specified | Blueprint §3.6, §3.10, Phase 15–16 |

---

## 8. Data, Privacy and Persistence Requirements

| ID | Requirement Statement | Priority | Source |
|---|---|---|---|
| `DATA-001` | Persist student profile, preferences, permanent topic chats, learning summaries, assessment results, coding history, saved code, mistakes, recommendations, and revision history locally. | Required | Proposal §5; Blueprint §3.2 |
| `DATA-002` | Use a real schema migration mechanism with explicit schema versions, relational constraints (foreign keys, uniqueness, nullability), and transactions for multi-record operations. | Not Specified | Blueprint §3.10, Phase 2 |
| `DATA-003` | Separate immutable source attempt/event facts from derived profile projections so projections can be recomputed without altering historical attempts. | Not Specified | Blueprint §3.5, Phase 4, 15 |
| `DATA-004` | Provide a verified backup/export and restore strategy for local learning history, database records, and saved code. | Not Specified | Blueprint §3.10, Phase 2 |
| `DATA-005` | **Temporary Chat Privacy:** Keep raw temporary chat messages and transcripts strictly ephemeral; never write them to permanent chat tables, logs, analytics, or crash traces. | Required | Proposal §3.6, §5, §10; Blueprint §3.9, Phase 7 |
| `DATA-006` | Clear temporary chat transcripts from active session state upon session end/close/restart according to the defined session lifecycle. | Not Specified | Blueprint §3.9, Phase 7 |
| `DATA-007` | Allow minimal, structured educational insights to be extracted from temporary chats to update the permanent learning profile without retaining the temporary transcript. | Required | Proposal §3.6, §5; Blueprint §3.9, Phase 7 |
| `DATA-008` | Require a transparent user control/confirmation contract before retaining extracted temporary-chat learning signals, with provenance and no hidden transcript paraphrase. | Not Specified | Blueprint §3.9, Phase 7 |

---

## 9. UI/UX Requirements

| ID | Requirement Statement | Priority | Source |
|---|---|---|---|
| `UX-001` | Deliver a polished, modern desktop-like web GUI with clean typography, consistent visual hierarchy, cards/panels, smooth transitions, and responsive layouts. | Required | Proposal §4.1; Blueprint Phase 1, 20 |
| `UX-002` | Support Dark and Light modes with local persistence across sessions. | Required | Proposal §4.2; Blueprint Phase 1, 20 |
| `UX-003` | Provide a split-window / integrated workspace supporting side-by-side workflows (lecture + code, AI tutor + topic, coding + syntax notes, assessment + material/hints, code + AI feedback) and tabs that preserve context. | Required | Proposal §4.3; Blueprint Phase 20 |
| `UX-004` | Provide persistent navigation with quick access to Dashboard, Learning Topics, AI Tutor, Assessments, Coding Lab, Personal Code Library, Quick Revision, Learning Analytics, Chat History, and Settings. | Required | Proposal §4.4; Blueprint Phase 1, 20 |
| `UX-005` | Provide consistent loading, empty, error, not-found, offline, and model-unavailable presentation states across all modules. | Not Specified | Blueprint Phase 1, 20 |

---

## 10. Security and Code Execution Requirements

| ID | Requirement Statement | Priority | Source |
|---|---|---|---|
| `SEC-001` | Execute student-submitted code (C++, Python, Java) in a dedicated, isolated worker/boundary rather than in-process in the main backend; simple subprocess execution alone is insufficient. | Not Specified | Blueprint §2, §3.8, Phase 8 |
| `SEC-002` | Confine each code run to a disposable per-run workspace with least privilege, disabled network access by default, and no access to unrelated student/application files or secrets. | Not Specified | Blueprint §3.8, Phase 8 |
| `SEC-003` | Enforce execution timeouts, output volume limits, memory/process limits (as supported by Windows), complete process-tree termination on cancel/timeout, and reliable cleanup of temporary artifacts. | Not Specified | Blueprint §3.8, Phase 8 |
| `SEC-004` | Bind the local application server to localhost by default and apply local request-origin/CORS protections. | Not Specified | Blueprint §3.10 |

---

## 11. Cross-Module Integration Requirements

| ID | Requirement Statement | Priority | Source |
|---|---|---|---|
| `INT-005` | Implement a shared, idempotent learning-event/attempt contract (with stable IDs, timestamps, concept/topic/language/version links, skill-dimension tags, and schema version) used by all learning modules. | Not Specified | Blueprint §3.5, Phase 4 |
| `INT-006` | Connect all learning modules (Lectures, Permanent Chats, Approved Temporary Chat Signals, Assessments, Hints, Coding Lab, AI Code Analyzer, Code Library, Revision) to the central Personalization Engine and Learning Profile. | Required | Proposal §3.4, §6; Blueprint §2, §3.5 |

---

## 12. Roadmap Traceability Matrix

| Req ID | Cat | Requirement (Summary) | Orig Priority | Source | Module | Roadmap Phase | Dependencies | Verification Criteria | Classification |
|---|---|---|---|---|---|---|---|---|---|
| `FR-001` | FR | C++ learning, syntax, coding, execution, debugging | Required | Proposal §3.2 | Coding Lab, Tutor, Assessment | Phase 3, 8–9, 11, 13–18 | `SEC-001`, `FR-030` | C++ topics, code runs, assessments, and analysis pass end-to-end | Source-Stated |
| `FR-002` | FR | Python learning, syntax, coding, execution, debugging | Required | Proposal §3.2 | Coding Lab, Tutor, Assessment | Phase 3, 8–9, 11, 13–18 | `SEC-001`, `FR-030` | Python topics, code runs, assessments, and analysis pass end-to-end | Source-Stated |
| `FR-003` | FR | Java learning, syntax, coding, execution, debugging, transfer | Preferred | Proposal §3.2 | Coding Lab, Tutor, Assessment, Cross-Lang | Phase 3 (curriculum), Phase 8 (exec infra), Phase 12 (Java parity), Phase 13–18 (consumers) | `FR-001`, `FR-002`, `SEC-001` | Java adapter runs compile/exec, assessments, and transfer via shared contracts | Source-Stated |
| `FR-010` | FR | Dashboard overall learning progress | Required | Proposal §3.14 | Dashboard | Phase 19 | `INT-001`, `FR-160` | Progress matches persisted records with defined formula | Source-Stated |
| `FR-011` | FR | Dashboard topic-wise mastery & skill dimensions | Required | Proposal §3.14 | Dashboard | Phase 19 | `INT-001` | Topic/dimension values match profile projections | Source-Stated |
| `FR-012` | FR | Dashboard strong & weak concepts with evidence links | Required | Proposal §3.14 | Dashboard | Phase 19 | `INT-001`, `INT-004` | Clicking concept links to underlying attempts/evidence | Source-Stated |
| `FR-013` | FR | Dashboard recent quiz & coding history | Required | Proposal §3.14 | Dashboard | Phase 19 | `FR-080`–`FR-083`, `FR-101` | Recent attempts appear accurately after completion | Source-Stated |
| `FR-014` | FR | Dashboard recurring mistakes, recent topics, pending items | Required | Proposal §3.14 | Dashboard | Phase 19 | `FR-061`, `FR-031` | Displays real recurring patterns and active topics | Source-Stated |
| `FR-015` | FR | Dashboard recommended next topics & revision suggestions | Required | Proposal §3.14 | Dashboard | Phase 19 | `FR-070`, `FR-073` | Displays live recommendations from Personalization Engine | Source-Stated |
| `FR-016` | FR | Dashboard progress for C++/Python (Required) & Java (Preferred) + nav | Required (C++/Py); Preferred (Java) | Proposal §3.14 | Dashboard | Phase 19–20 | `FR-001`–`FR-003`, `UX-004` | C++/Python/Java progress shown; quick links navigate cleanly | Source-Stated |
| `FR-020` | FR | Local LLM integrated across all AI modules | Required | Proposal §3.1 | Local AI Engine | Phase 0 (benchmark), Phase 5 (AI infra), Phase 6–7, 9–10, 13, 16, 18 (consumers) | `AI-001` | All AI modules call backend AI service; no isolated chatbot-only silo | Source-Stated |
| `FR-030` | FR | Systematic curriculum hierarchy & difficulty levels | Required | Proposal §3.15 | AI Concept Tutor | Phase 3 | `DATA-002` | Subjects/topics/subtopics browseable with Beginner–Advanced levels | Source-Stated |
| `FR-031` | FR | Topic completion & prerequisite awareness (no lockout) | Required | Proposal §3.15 | AI Concept Tutor | Phase 3 | `FR-030` | Prerequisites tracked; students can still open any topic freely | Source-Stated |
| `FR-036` | FR | Validate prerequisites against cycles & missing refs | Not Specified | Blueprint §3.3 | AI Concept Tutor | Phase 3 | `FR-031` | Cycles and missing prerequisite references are rejected | Derived Engineering |
| `FR-032` | FR | Topic environment with personalized lecture & demos | Required | Proposal §3.5 | AI Concept Tutor | Phase 6 | `FR-030`, `AI-001`, `AI-008` | Lecture renders explanations, analogies, code, syntax, mistakes | Source-Stated |
| `FR-033` | FR | Independent concise topic summary | Required | Proposal §3.5 | AI Concept Tutor | Phase 6 | `FR-032` | Summary saved and viewable separately from full lecture/chat | Source-Stated |
| `FR-034` | FR | Adapt lectures to preferences & performance | Required | Proposal §3.5 | AI Concept Tutor | Phase 6, 16 | `FR-032`, `FR-170`, `INT-001` | Lecture style/examples reflect explicit prefs & profile evidence | Source-Stated |
| `FR-035` | FR | Topic-specific history & linked quizzes/exercises | Required | Proposal §3.5 | AI Concept Tutor | Phase 6, 9, 11 | `FR-032`, `INT-005` | Topic view shows history and navigates to linked assessments/coding | Source-Stated |
| `FR-040` | FR | Persistent AI conversation per topic/language | Required | Proposal §3.5, §3.6 | Permanent Topic Chats | Phase 6 | `FR-030`, `AI-001` | Each topic/language has isolated persistent chat thread | Source-Stated |
| `FR-041` | FR | Local storage & context retention across restarts | Required | Proposal §3.5, §3.6 | Permanent Topic Chats | Phase 6 | `FR-040`, `DATA-001` | Reopening topic after restart restores exact chat history | Source-Stated |
| `FR-042` | FR | Extract educational evidence from permanent topic chats | Required | Proposal §3.6 | Permanent Topic Chats, Profile | Phase 6, 15 | `FR-040`, `INT-005` | Learning-related mistakes/weaknesses update profile without mixing with Temp Chat | Source-Stated |
| `FR-050` | FR | Session-based Temporary AI Chat mode | Required | Proposal §3.6 | Temporary AI Chat | Phase 7 | `AI-001` | Separate temporary chat UI/session available | Source-Stated |
| `FR-051` | FR | Student choice between Permanent & Temporary chat | Required | Proposal §3.6 | Temporary/Permanent Chat | Phase 7 | `FR-040`, `FR-050` | UI allows explicit mode selection | Source-Stated |
| `FR-060` | FR | Cumulative persistent student learning profile | Required | Proposal §3.3 | Learning Profile | Phase 4, 15 | `DATA-001`, `INT-005` | Profile survives restarts and accumulates evidence across sessions | Source-Stated |
| `FR-061` | FR | Track strong/weak areas, recurring mistakes, preferences | Required | Proposal §3.3 | Learning Profile | Phase 15 | `FR-060`, `INT-001` | Profile surfaces classified strengths, weaknesses, and mistake patterns | Source-Stated |
| `FR-070` | FR | Recommend next topic via prerequisites & evidence | Required | Proposal §3.4 | Personalization Engine | Phase 16 | `FR-031`, `FR-061` | Recommendations cite prerequisite & evidence basis | Source-Stated |
| `FR-071` | FR | Adjust assessment difficulty from recent performance | Required | Proposal §3.4 | Personalization Engine | Phase 16 | `FR-084`, `FR-061` | Difficulty shifts based on validated recent attempts | Source-Stated |
| `FR-072` | FR | Distinguish theory vs. practice gaps in recommendations | Required | Proposal §3.4 | Personalization Engine | Phase 16 | `INT-001`, `FR-061` | Strong theory + weak coding triggers coding practice, not theory repeat | Source-Stated |
| `FR-073` | FR | Target recurring mistakes & avoid redundant repetition | Required | Proposal §3.4 | Personalization Engine | Phase 16 | `FR-061` | Mastered topics not pushed unnecessarily; mistake practice prioritized | Source-Stated |
| `FR-080` | FR | Theoretical MCQs with automatic marking & explanations | Required | Proposal §3.7 | Assessment Center | Phase 9 (9A) | `AI-007`, `AI-008`, `INT-005` | MCQs marked automatically with distractor explanations | Source-Stated |
| `FR-081` | FR | Conceptual questions with AI-assisted evaluation | Required | Proposal §3.7 | Assessment Center | Phase 9 (9B) | `AI-005`, `INT-005` | Free-text evaluated against rubric; misconceptions identified | Source-Stated |
| `FR-082` | FR | Code output prediction (C++ and Python) | Required | Proposal §3.7 | Assessment Center | Phase 8 (exec infra), Phase 9 (9C delivery) | `SEC-001`, `INT-005` | Expected output validated by runner; whitespace rules applied | Source-Stated |
| `FR-083` | FR | Dry-run & code-tracing exercises (C++ and Python) | Required | Proposal §3.7 | Assessment Center | Phase 8 (exec/validation infra), Phase 9 (9D delivery) | `SEC-001`, `INT-005` | Variable/state traces checked against versioned reference trace | Source-Stated |
| `FR-084` | FR | Beginner, Intermediate, Advanced difficulty levels | Required | Proposal §3.7 | Assessment Center | Phase 9 | `FR-030` | Items tagged and filterable/selectable by difficulty | Source-Stated |
| `FR-085` | FR | Personalized assessments & weak-type recommendations | Required | Proposal §3.7 | Assessment Center | Phase 9, 16 | `FR-061`, `FR-071` | Assessment selection adapts to profile & weak question types | Source-Stated |
| `FR-086` | FR | Code output prediction (Java) | Preferred | Proposal §3.7 | Assessment Center | Phase 8 (exec infra), Phase 12 (Java parity) | `FR-003`, `FR-082`, `SEC-001` | Java output-prediction items validated by runner and marked | Source-Stated |
| `FR-087` | FR | Dry-run & code-tracing exercises (Java) | Preferred | Proposal §3.7 | Assessment Center | Phase 8 (exec infra), Phase 12 (Java parity) | `FR-003`, `FR-083`, `SEC-001` | Java trace answers checked against versioned reference trace | Source-Stated |
| `FR-090` | FR | Progressive 4-stage hint system | Required | Proposal §3.8 | Hint System | Phase 10 | `AI-001`, `FR-080`–`FR-083` | 4 ordered stages work across assessments and coding | Source-Stated |
| `FR-091` | FR | Explicit stage advance, no early answer leak, hint tracking | Required | Proposal §3.8 | Hint System | Phase 10 | `FR-090`, `INT-005` | Low-level hints do not reveal answer; hint events recorded | Source-Stated |
| `FR-100` | FR | Integrated code editor, highlighting, multi-file, C++/Python switch | Required | Proposal §3.9 | Coding Lab | Phase 11 | `FR-001`, `FR-002` | Editor supports syntax highlighting, multi-file, C++/Python | Source-Stated |
| `FR-101` | FR | Isolated code execution, output & diagnostics display | Required | Proposal §3.9 | Coding Lab | Phase 8 (exec infra), Phase 11–12 | `SEC-001`–`SEC-003` | Runs via Phase 8 worker; displays stdout/stderr/line-col errors | Source-Stated |
| `FR-102` | FR | Stop/cancel execution & preserve topic context | Not Specified | Blueprint Phase 11 | Coding Lab | Phase 11 | `SEC-003`, `FR-101` | Cancel kills process tree; lecture/coding context preserved | Derived Engineering |
| `FR-103` | FR | Java code editor & language-switching support | Preferred | Proposal §3.9 | Coding Lab | Phase 12 | `FR-003`, `FR-100` | Java selectable in shared editor/workspace without separate subsystem | Source-Stated |
| `FR-110` | FR | AI code analysis (syntax, logic, quality, revision) | Required | Proposal §3.9 | AI Code Analyzer | Phase 13 | `AI-001`, `FR-101` | Identifies syntax/logic/quality issues and concepts needing revision | Source-Stated |
| `FR-111` | FR | AI code assistance (explain, fix, rewrite, diff) | Required | Proposal §3.9 | AI Code Analyzer | Phase 13 | `FR-110` | Shows clear diff between original and suggested code | Source-Stated |
| `FR-112` | FR | Teaching-first feedback; never silently overwrite code | Required | Proposal §3.9 | AI Code Analyzer | Phase 13 | `FR-111` | Original code preserved unless student explicitly applies fix | Source-Stated |
| `FR-120` | FR | Save code/projects locally with language & topic links | Required | Proposal §3.10 | Personal Code Library | Phase 14 | `DATA-001`, `FR-100` | Saved items persist with metadata and topic/exercise links | Source-Stated |
| `FR-121` | FR | Browse, search, filter, reopen, edit with version history | Required | Proposal §3.10 | Personal Code Library | Phase 14 | `FR-120` | Reopening loads in Coding Lab; edits preserve prior versions | Source-Stated |
| `FR-122` | FR | Connect saved code/attempts to profile analysis & revision | Required | Proposal §3.10 | Personal Code Library, Profile, Revision | Phase 14–15 | `FR-120`, `INT-005` | Saved submissions/attempts feed performance analysis & targeted revision | Source-Stated |
| `FR-130` | FR | Cross-language concept switching without repeating theory | Required | Proposal §3.2, §3.11 | Cross-Language Learning | Phase 17 | `INT-002`, `FR-001`–`FR-003` | Switching language reuses concept mastery, skips redundant lecture | Source-Stated |
| `FR-131` | FR | Side-by-side syntax, behavior diffs, mistakes, practice | Required | Proposal §3.11 | Cross-Language Learning | Phase 17 | `FR-130` | Displays comparisons and generates difference-focused exercises | Source-Stated |
| `FR-140` | FR | Quick Revision Center (summaries, syntax, examples, mistakes) | Required | Proposal §3.12 | Quick Revision | Phase 3, 18 | `FR-030` | Accessible from lecture, assessment, and coding views | Source-Stated |
| `FR-150` | FR | Complete Topic Revision mode | Required | Proposal §3.13 | Personalized Revision | Phase 18 | `FR-032`, `FR-080`–`FR-083` | Delivers summarized lecture, examples, and assessment | Source-Stated |
| `FR-151` | FR | Weak Areas Revision mode | Required | Proposal §3.13 | Personalized Revision | Phase 18 | `FR-061` | Targets weak concepts/dimensions from profile | Source-Stated |
| `FR-152` | FR | Mistakes-Only Revision mode | Required | Proposal §3.13 | Personalized Revision | Phase 18 | `FR-061`, `INT-005` | Targets prior incorrect answers and coding errors | Source-Stated |
| `FR-153` | FR | Syntax-Only Revision mode | Required | Proposal §3.13 | Personalized Revision | Phase 18 | `FR-030` | Focuses on language-specific syntax and patterns | Source-Stated |
| `FR-154` | FR | Conceptual Revision mode | Required | Proposal §3.13 | Personalized Revision | Phase 18 | `INT-001` | Targets theoretically misunderstood concepts | Source-Stated |
| `FR-155` | FR | Previous Learning Revision mode | Required | Proposal §3.13 | Personalized Revision | Phase 18 | `DATA-001`, `INT-005` | Revisits older studied topics and sessions | Source-Stated |
| `FR-160` | FR | Learning Analytics historical views & evidence trails | Required | Proposal §3.14, §7 | Learning Analytics | Phase 15, 19 | `INT-005`, `FR-061` | Views match persisted events and explain conclusions | Source-Stated |
| `FR-170` | FR | Settings & Preferences (theme, learning prefs, AI, paths) | Required | Proposal §4.2, §5 | Settings & Preferences | Phase 1–2, 20 | `DATA-001` | Settings persist across restarts and apply immediately | Source-Stated |
| `NFR-001` | NFR | Locally hosted web application | Required | Proposal §1, §5 | All | Phase 1–2, 20 | — | App runs locally on student machine | Source-Stated |
| `NFR-002` | NFR | Offline usability after local setup | Required | Proposal §1, §3.1 | All | Phase 0, 2, 5, 8, 20 | `NFR-005`, `AI-001` | Core workflows succeed with network disabled | Source-Stated |
| `NFR-003` | NFR | Future online deployment compatibility | Required | Proposal §1, §5, §8 | Architecture | Phase 0–2, All | `NFR-004` | Business logic not hardwired to single-machine assumptions | Source-Stated |
| `NFR-004` | NFR | Modular monolith with backend-owned service boundaries | Not Specified | Blueprint §3.1 | Architecture | Phase 1 | — | UI never calls DB, LLM, or compiler directly | Derived Engineering |
| `NFR-005` | NFR | Local bundling of all frontend assets | Not Specified | Blueprint §3.10 | UI / Build | Phase 1, 20 | — | Zero external CDN requests at runtime | Derived Engineering |
| `NFR-006` | NFR | Graceful degradation when local LLM is unavailable | Not Specified | Blueprint §3.7 | Local AI Engine | Phase 5, 20 | `AI-001` | Non-AI features and stored content remain usable | Derived Engineering |
| `NFR-007` | NFR | Operate within 16 GB RAM and CPU/iGPU constraints | Not Specified | Recon Report §D, §I | Local AI, Execution | Phase 0, 5, 8 | — | Benchmarked model/runner stays stable within 16 GB RAM | Derived Engineering |
| `NFR-008` | NFR | Configurable storage paths (supporting `D:` offloading) | Not Specified | Recon Report §E; Blueprint §3.10 | Settings, Storage | Phase 2 | `DATA-001` | DB, generated content, and code paths configurable | Derived Engineering |
| `AI-001` | AI | Single backend-owned AI service layer & adapter | Not Specified | Blueprint §3.7 | Local AI Engine | Phase 5 | `NFR-004` | All AI modules route through one adapter interface | Derived Engineering |
| `AI-002` | AI | No silent fallback to external/cloud AI APIs | Required | Proposal §3.1; Blueprint §3.7 | Local AI Engine | Phase 5, 20 | `AI-001` | Disconnected/missing model returns local error, never cloud call | Source-Stated |
| `AI-003` | AI | Actual-machine benchmarking before model selection | Not Specified | Blueprint §3.7 | Local AI Engine | Phase 0 | — | Benchmark record documents quality, latency, RAM, stability | Derived Engineering |
| `AI-004` | AI | Versioned prompt templates & artifact provenance | Not Specified | Blueprint §3.4, §3.7 | Local AI Engine | Phase 5 | `AI-001` | Generated items store model ID and prompt version | Derived Engineering |
| `AI-005` | AI | Structured output schemas, validation, safe regeneration | Not Specified | Blueprint §3.4, §3.7 | Local AI Engine | Phase 5, 6, 9 | `AI-001` | Malformed AI output rejected; prior valid item preserved | Derived Engineering |
| `AI-006` | AI | Timeouts, cancellation, queueing, failure states | Not Specified | Blueprint §3.7 | Local AI Engine | Phase 5 | `AI-001` | Slow/hung requests cancel cleanly with user-facing error | Derived Engineering |
| `AI-007` | AI | Deterministic authority over LLM for marking/mastery | Not Specified | Blueprint §2, §3.7 | Assessment, Profile | Phase 9, 15–16 | — | MCQs, exact output, traces, mastery use deterministic rules | Derived Engineering |
| `AI-008` | AI | Educational content lifecycle & version preservation | Not Specified | Blueprint §3.4 | Content Foundation | Phase 3, 6, 9 | `DATA-002` | States (`draft`, `validated`, `rejected`, `superseded`) enforced | Derived Engineering |
| `AI-009` | AI | Transparent uncertainty handling in AI conceptual evaluation | Not Specified | Blueprint Phase 9 (9B) | Assessment Center | Phase 9 (9B) | `FR-081` | AI conceptual feedback communicates uncertainty; not presented as infallible | Derived Engineering |
| `AI-010` | AI | Distinguish confirmed diagnostics from AI-suspected issues | Not Specified | Blueprint Phase 13 | AI Code Analyzer | Phase 13 | `FR-110` | UI/output separates compiler/runtime errors from AI-suspected logic issues | Derived Engineering |
| `INT-001` | INT | Multidimensional learning profile (8+ skill dimensions) | Not Specified | Blueprint §3.6 | Learning Profile | Phase 15 | `INT-005` | Profile tracks dimensions independently; not one % score | Derived Engineering |
| `INT-002` | INT | Separate concept mastery from language implementation | Required | Proposal §3.2; Blueprint §3.3 | Profile, Cross-Lang | Phase 3, 15, 17 | `FR-030` | Shared concept IDs link independent language mastery | Source-Stated |
| `INT-003` | INT | Evidence quality, sample count, recency, confidence | Not Specified | Blueprint §3.6 | Learning Profile | Phase 15 | `INT-005` | Single attempt does not claim mastery; sparse data flagged | Derived Engineering |
| `INT-004` | INT | Separate explicit vs. inferred prefs; explainable conclusions | Not Specified | Blueprint §3.6 | Profile, Personalization | Phase 15–16 | `INT-001` | UI distinguishes explicit/inferred prefs and cites evidence | Derived Engineering |
| `INT-005` | INT | Shared idempotent learning-event/attempt contract | Not Specified | Blueprint §3.5 | Learning Events | Phase 4 | `DATA-002`, `DATA-003` | Retries do not duplicate events; all modules emit valid events | Derived Engineering |
| `INT-006` | INT | Cross-module personalization feedback loop | Required | Proposal §6; Blueprint §2 | All Learning Modules | Phase 4–19 | `INT-005`, `FR-070` | Activity in any module updates profile and future recommendations | Source-Stated |
| `DATA-001` | DATA | Local persistence of all core student/app records | Required | Proposal §5 | Persistence | Phase 2 | — | All core entities survive application restart | Source-Stated |
| `DATA-002` | DATA | Schema migrations, constraints, transactions | Not Specified | Blueprint §3.10 | Persistence | Phase 2 | `DATA-001` | Clean init & upgrade migrations pass; FKs/transactions enforced | Derived Engineering |
| `DATA-003` | DATA | Immutable source attempts separate from derived projections | Not Specified | Blueprint §3.5 | Persistence, Profile | Phase 4, 15 | `DATA-002` | Projections recomputable without mutating source attempts | Derived Engineering |
| `DATA-004` | DATA | Verified backup/export and restore | Not Specified | Blueprint §3.10 | Persistence | Phase 2, 14, 20 | `DATA-001` | Exported data restores cleanly into a fresh location | Derived Engineering |
| `DATA-005` | DATA | Ephemeral temporary chat transcripts (no DB/log leak) | Required | Proposal §3.6; Blueprint §3.9 | Temporary AI Chat | Phase 7, 20 | `FR-050` | Persistence/log/restart tests prove zero transcript retention | Source-Stated |
| `DATA-006` | DATA | Clear temporary chat state on session end/restart | Not Specified | Blueprint §3.9 | Temporary AI Chat | Phase 7 | `DATA-005` | Closing/restarting clears active temporary transcript | Derived Engineering |
| `DATA-007` | DATA | Minimal structured insights from temp chat without transcript | Required | Proposal §3.6, §5 | Temporary Chat, Profile | Phase 7 | `DATA-005`, `INT-005` | Minimal educational insight updates profile; no transcript retained | Source-Stated |
| `DATA-008` | DATA | User control/confirmation contract for temp-chat signals | Not Specified | Blueprint §3.9 | Temporary Chat, Profile | Phase 7 | `DATA-007` | Explicit user control/confirmation governs signal retention with provenance | Derived Engineering |
| `UX-001` | UX | Polished modern desktop-like web GUI | Required | Proposal §4.1 | UI Shell | Phase 1, 20 | — | Consistent design tokens, typography, responsive layouts | Source-Stated |
| `UX-002` | UX | Dark and Light mode switching with persistence | Required | Proposal §4.2 | UI Shell, Settings | Phase 1, 2, 20 | `FR-170` | Theme toggle updates UI and persists across restarts | Source-Stated |
| `UX-003` | UX | Split-window workspace & context-preserving tabs | Required | Proposal §4.3 | Unified Workspace | Phase 20 | `UX-001` | Split views and tabs work without losing active context | Source-Stated |
| `UX-004` | UX | Persistent navigation & quick access to all modules | Required | Proposal §4.4 | UI Shell | Phase 1, 20 | `UX-001` | All 10+ main destinations reachable from persistent nav | Source-Stated |
| `UX-005` | UX | Consistent loading, empty, error, offline, no-model states | Not Specified | Blueprint Phase 1, 20 | UI Shell | Phase 1, 20 | `UX-001` | Every module handles empty/error/offline/no-model cleanly | Derived Engineering |
| `SEC-001` | SEC | Isolated code-execution worker boundary | Not Specified | Blueprint §3.8 | Code Execution | Phase 8 | `NFR-004` | Code runs in isolated worker, never in-process in backend | Derived Engineering |
| `SEC-002` | SEC | Disposable workspace, least privilege, no network | Not Specified | Blueprint §3.8 | Code Execution | Phase 8 | `SEC-001` | Worker cannot read unrelated files/secrets or access network | Derived Engineering |
| `SEC-003` | SEC | Timeouts, output/resource limits, process-tree kill, cleanup | Not Specified | Blueprint §3.8 | Code Execution | Phase 8 | `SEC-001` | Infinite loops/excess output killed cleanly; temp files removed | Derived Engineering |
| `SEC-004` | SEC | Localhost-only binding & local CORS/origin protection | Not Specified | Blueprint §3.10 | Backend Security | Phase 1–2 | `NFR-001` | Server binds to localhost; arbitrary origins blocked | Derived Engineering |

---

## 13. Cross-Module Dependency Analysis

1. **Shared Learning-Event Pipeline (`INT-005` → `FR-060`, `FR-160`):** Lectures, Permanent Topic Chats (`FR-042`), Approved Temporary Chat Signals (`DATA-007`, `DATA-008`), Assessments (all 4 types), Hint Requests, Coding Lab runs, AI Code Analysis, Personal Code Library submissions (`FR-122`), and Revision sessions all emit normalized, idempotent events into the central attempt/event store.
2. **Evidence-to-Profile-to-Personalization Loop (`INT-005` → `INT-001` → `FR-070`–`FR-073`):** The Learning Profile projects multidimensional competence from immutable attempt facts. The Personalization Engine consumes those projections to drive next-topic recommendations, difficulty scaling, theory-vs-practice targeting, and revision selection.
3. **Temporary Chat Privacy Boundary (`FR-050` → `DATA-005`–`DATA-007` → `INT-005`):** Temporary Chat is decoupled from permanent chat storage and logs, yet can optionally emit a minimal, user-approved structured learning signal into the shared event contract.
4. **Execution Boundary Reuse (`SEC-001`–`SEC-003` → `FR-082`, `FR-083`, `FR-101`, `FR-003`):** Phase 8 establishes one isolated execution adapter consumed by Assessment Center (output prediction/trace validation), Coding Lab (C++/Python), and Phase 12 (Java parity).
5. **Cross-Language Concept Transfer (`INT-002` → `FR-130`–`FR-131`):** Shared concept IDs allow the profile to preserve language-neutral conceptual mastery while tracking C++, Python, and Java implementation skills independently.
6. **Dashboard & Analytics Aggregation (`FR-160` → `FR-010`–`FR-016`):** Dashboard visualizations read directly from persisted analytics, profile projections, and recommendation records rather than maintaining separate or hard-coded state.

---

## 14. Gaps and Ambiguity Register

| Issue ID | Description | Relevant Source | Why Clarification Is Necessary | Blocks Architecture? |
|---|---|---|---|---|
| `AMB-001` | **Code-execution isolation mechanism on Windows 11 Home:** Available virtualization indicators are inconclusive (`VirtualizationFirmwareEnabled: False` vs. `HypervisorPresent: True` in WMI), and WSL, Docker, and Podman are not installed. | Recon Report §H, §I; Blueprint §3.8 | Phase 8 requires an isolated execution boundary beyond a bare child process; BIOS/UEFI virtualization capability and Windows virtualization features must be verified before selecting an isolation mechanism. | **Yes** (Blocks Phase 0, activity 6 & Phase 8) |
| `AMB-002` | **Local LLM runtime & model selection within 16 GB RAM / no discrete VRAM:** No local runtime is installed yet; `C:` has ~61.63 GiB free. | Recon Report §D, §E, §G; Blueprint §3.7 | Model size, quantization, context window, and latency must be benchmarked on the actual machine to ensure acceptable UX without exhausting 16 GB RAM. | **Yes** (Blocks Phase 0, activity 5 & Phase 5) |
| `AMB-003` | **Python interpreter standardization:** Three Python versions (`3.10.0`, `3.12.7` MSYS2, `3.14.3`) coexist on the machine. | Recon Report §F, §I | Backend/runner must target an explicit Python interpreter rather than relying on ambiguous `PATH` resolution. | **No** (Resolve in Phase 0, activity 7) |
| `AMB-004` | **OneDrive Desktop workspace sync:** Workspace is inside `OneDrive\Desktop\`. | Recon Report §A, §I | Active OneDrive sync can lock SQLite files, `node_modules`, or build artifacts. | **No** (Resolve in Phase 0, activity 8) |
| `AMB-005` | **Overall progress calculation formula:** Proposal §3.14 requests "Overall learning progress" on the Dashboard, while Blueprint §3.6 forbids reducing ability to one simplistic score. | Proposal §3.14; Blueprint §3.6, Phase 19 | Need an explicit, documented formula for the summary progress indicator that complements (without replacing) the multidimensional profile. | **No** (Resolve in Phase 15/19) |
| `AMB-006` | **Temporary chat signal confirmation UX:** Blueprint §3.9 defers the exact user-control interaction (explicit confirmation vs. setting) to Phase 7. | Blueprint §3.9, Phase 7 | Needs a concrete UX decision before Phase 7 implementation. | **No** (Resolve in Phase 7) |

---

## 15. Coverage Audit and Requirement Counts

### Verification Checklist
1. Every original proposal section (§1–§10) examined: **Yes**
2. All 17 consolidated modules represented: **Yes** (Modules 1–17)
3. All assessment types covered (MCQs, Conceptual, Output Prediction, Dry-Run/Tracing, Difficulty, Personalized): **Yes** (`FR-080`–`FR-085`)
4. All 6 personalized revision modes covered: **Yes** (`FR-150`–`FR-155`)
5. C++ (Required), Python (Required), Java (Preferred) distinctions preserved: **Yes** (`FR-001`–`FR-003`)
6. UI/UX, Local-first, Privacy/Temporary Chat, Multidimensional Profile, and Cross-Module Integration covered: **Yes**
7. Every requirement mapped to justified Blueprint phase(s): **Yes** (0 unresolved mappings)

### Requirement Counts (Calculated from Matrix)
- **Total Requirements:** `101`
  - **Functional (`FR`):** `60` (`FR-001`–`FR-003`, `FR-010`–`FR-016`, `FR-020`, `FR-030`–`FR-036`, `FR-040`–`FR-042`, `FR-050`–`FR-051`, `FR-060`–`FR-061`, `FR-070`–`FR-073`, `FR-080`–`FR-087`, `FR-090`–`FR-091`, `FR-100`–`FR-103`, `FR-110`–`FR-112`, `FR-120`–`FR-122`, `FR-130`–`FR-131`, `FR-140`, `FR-150`–`FR-155`, `FR-160`, `FR-170`)
  - **Non-Functional (`NFR`):** `8` (`NFR-001`–`NFR-008`)
  - **AI & Local Intelligence (`AI`):** `10` (`AI-001`–`AI-010`)
  - **Data, Privacy & Persistence (`DATA`):** `8` (`DATA-001`–`DATA-008`)
  - **Cross-Module Integration (`INT`):** `6` (`INT-001`–`INT-006`)
  - **UI/UX (`UX`):** `5` (`UX-001`–`UX-005`)
  - **Security & Code Execution (`SEC`):** `4` (`SEC-001`–`SEC-004`)
- **Source-Stated Requirements:** `71`
- **Derived Engineering Requirements:** `30`
- **Fully Mapped Requirements:** `101` (`100%`, `0` unresolved)

---

## 16. Document Revision History

| Version | Date | Task ID | Author / Agent | Summary of Changes |
|---|---|---|---|---|
| `1.0` | `2026-12-06` | `P00-T03` | Antigravity | Initial complete requirements traceability analysis from authoritative Phase 0 reference pack. |
| `1.1` | `2026-12-06` | `P00-T03 revision` | Antigravity | Corrections to language priorities, requirement classification, missing learning-evidence traceability, roadmap mappings, ambiguity wording, and audit counts. |
