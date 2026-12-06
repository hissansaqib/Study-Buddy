# Study Buddy — MVP and Full-Completion Scope Definition

**Project:** Study Buddy — An AI-Powered Personalized Programming Learning Companion  
**Document ID:** `docs/MVP_AND_FULL_COMPLETION_SCOPE.md`  
**Phase / Task:** Phase 0, `P00-T04` (**Approved — Alternative C**, `2026-12-06`)  
**Authorizing Amendment:** [`docs/BLUEPRINT_AMENDMENT_P00-T04-C.md`](file:///C:/Users/HISSAN/OneDrive/Desktop/Study%20Buddy%20AI%20Project/docs/BLUEPRINT_AMENDMENT_P00-T04-C.md)  
**Implementation Status:** **Not Started** — This document defines approved scope, delivery boundaries, and acceptance gates only. It does **not** indicate that any feature, UI, or backend component has been implemented.

---

## 1. Purpose and Scope Definitions

This document establishes the formal delivery boundaries for **Study Buddy** based on:
- [`project-reference/01_Original_Project_Proposal.md`](file:///C:/Users/HISSAN/OneDrive/Desktop/Study%20Buddy%20AI%20Project/project-reference/01_Original_Project_Proposal.md) (authoritative product vision and full scope)
- [`project-reference/02_Final_Master_Development_Blueprint.md`](file:///C:/Users/HISSAN/OneDrive/Desktop/Study%20Buddy%20AI%20Project/project-reference/02_Final_Master_Development_Blueprint.md) (authoritative 21-phase engineering sequence and constraints)
- [`project-reference/03_P00-T01_Reconnaissance_Report.md`](file:///C:/Users/HISSAN/OneDrive/Desktop/Study%20Buddy%20AI%20Project/project-reference/03_P00-T01_Reconnaissance_Report.md) (dated target-machine environment snapshot)
- [`docs/REQUIREMENTS_TRACEABILITY.md`](file:///C:/Users/HISSAN/OneDrive/Desktop/Study%20Buddy%20AI%20Project/docs/REQUIREMENTS_TRACEABILITY.md) (v1.1, authoritative 101-requirement register)

### Delivery Classifications (Mutually Exclusive)
1. **MVP (Minimum Viable Product):** The smallest genuinely usable, locally hosted Study Buddy release that demonstrates the project's central learning and personalization feedback cycle end-to-end across C++ and Python, built on the target modular-monolith architecture.
2. **Post-MVP:** Planned for later blueprint phases; not required for the first usable release, but **required** for full project completion.
3. **Full-Completion Refinement:** Cross-cutting polish, complete workspace/dashboard integration, and final release-readiness capabilities required before Study Buddy is declared complete.

---

## 2. Full-Completion Boundary

Study Buddy reaches **Full Completion** only when all **101** requirements in `docs/REQUIREMENTS_TRACEABILITY.md` are accounted for under the Phase 20 completion gate, all **17** consolidated modules are operational and interconnected, and all Blueprint §4 Phase 20 exit criteria are met.

In accordance with Blueprint §4 (Phase 20) and §11, every requirement at Full Completion must be in one of two explicit states:
1. **Fully Complete and Verified:** Implemented and passing all objective verification criteria.
2. **Released with an Explicitly Accepted Limitation:** Any requirement or sub-capability with a known gap or platform constraint that is explicitly documented and approved by the project owner. An accepted limitation does **not** silently count as `Verified`.

1. **Dashboard** (overall progress, topic/dimension mastery, evidence links, quiz/coding history, recurring mistakes, pending items, recommendations, C++/Python/Java progress, quick navigation)
2. **Local AI Engine** (local LLM integration, no cloud fallback, offline operation after setup, structured validation, provenance, graceful degradation)
3. **AI Concept Tutor** (systematic curriculum hierarchy, prerequisites without lockout, personalized lectures, independent summaries, topic history)
4. **Permanent Topic Chats** (persistent per-topic/language conversations, educational evidence extraction)
5. **Temporary AI Chat** (session-based ephemeral chat, zero transcript persistence/logging, optional user-approved structured learning signals)
6. **Learning Profile** (cumulative multidimensional profile, strong/weak areas, recurring mistakes, explicit vs. inferred preferences)
7. **Personalization Engine** (explainable next-topic recommendations, difficulty adjustment, theory-vs-practice targeting, mistake-driven practice)
8. **Assessment Center** (Theoretical MCQs, Conceptual Questions, Code Output Prediction, Dry-Run/Code Tracing, Beginner–Advanced difficulty, personalized selection)
9. **Hint System** (4-stage progressive hints, explicit advancement, no early answer leak, hint-dependence tracking)
10. **Coding Lab** (integrated editor, C++ and Python required, Java preferred, isolated execution, diagnostics, cancellation, context preservation)
11. **AI Code Analyzer** (syntax/logic/quality analysis, confirmed diagnostics vs. AI-suspected issues, explanations, diffs, explicit apply)
12. **Personal Code Library** (local save/browse/search/reopen/versioning, connected to learning profile and targeted revision)
13. **Cross-Language Learning** (concept transfer across C++, Python, Java without repeating mastered theory; side-by-side comparisons)
14. **Quick Revision** (concise summaries, syntax references, examples, common mistakes accessible across modules)
15. **Personalized Revision** (all 6 modes: Complete Topic, Weak Areas, Mistakes-Only, Syntax-Only, Conceptual, Previous Learning)
16. **Learning Analytics** (historical performance views, mistake patterns, explainable evidence trails)
17. **Settings and Preferences** (Dark/Light themes, explicit learning preferences, local AI config, configurable storage paths)

---

## 3. Recommended MVP Scope and Rationale

### Recommended MVP Scope
The MVP delivers the **end-to-end core learning and personalization cycle** for **C++ and Python** (`Required` languages) on the modular-monolith foundation:
- **Foundation & Shell (Phases 1–2):** Local web app skeleton, persistent navigation, Dark/Light theme, single local student profile, SQLite/local DB with migrations, configurable storage paths, backup/restore, localhost binding.
- **Curriculum & Evidence Contracts (Phases 3–4):** Systematic topic/subtopic hierarchy with shared language-neutral concept IDs (`INT-002`) and C++/Python variants, prerequisite awareness + cycle validation, idempotent learning-event/attempt contract (`INT-005`).
- **Local AI Service (Phase 5):** Single backend-owned AI adapter, prompt versioning, structured output validation, timeouts/cancellation, no-cloud-fallback (`AI-002`), graceful degradation (`NFR-006`).
- **Concept Learning & Permanent Topic Chats (Phase 6):** Personalized lectures, independent summaries, persistent per-topic/language chats, educational evidence extraction (`FR-042`).
- **Isolated Execution, Assessments & Coding Lab (Phases 8, 9, 11):** Verified isolated code runner (`SEC-001`–`SEC-003`), all 4 assessment types for C++ and Python (`FR-080`–`FR-085`), and integrated Coding Lab for C++ and Python (`FR-100`–`FR-102`).
- **Multidimensional Profile, Personalization & Core Dashboard (Phases 15–16, core Phase 19):** Explainable multidimensional profile (`INT-001`), theory-vs-practice gap detection (`FR-072`), explainable recommendations (`FR-070`–`FR-073`), and core Dashboard views (`FR-010`–`FR-012`, `FR-015`, `FR-016`) backed by real persisted records.

### Phase-Order and Capability-Slice Alignment (Per Amendment `P00-T04-C`)
Under the approved [`docs/BLUEPRINT_AMENDMENT_P00-T04-C.md`](file:///C:/Users/HISSAN/OneDrive/Desktop/Study%20Buddy%20AI%20Project/docs/BLUEPRINT_AMENDMENT_P00-T04-C.md), Study Buddy adopts **controlled staged MVP delivery** rather than strict linear execution of Phases 0–19 before first release:
- **Authorized Early MVP Capability Slices:** After **Phases 0–6, 8–9, and 11** pass their exit gates, the MVP delivers **early, limited capability slices** of Phase 15 (multidimensional profile & MVP analytics over C++/Python/Phase 6/9/11 events), Phase 16 (rule-based recommendations), and Phase 19 (core Dashboard overview) to close the end-to-end learning cycle.
- **Full Exit Gates Preserved:** Early MVP slices do **not** close the full Blueprint exit gates for Phases 15, 16, or 19. Those full exit gates remain open until Post-MVP Phases **7, 10, 12, 13, 14, 17, and 18** are completed in their authoritative relative order and integrated, followed by **Phase 20** final release readiness.

### Rationale
1. **Demonstrates the defining innovation:** A student can study a concept (lecture + permanent chat), complete theoretical and practical activities (assessments + Coding Lab), generate multidimensional evidence, update their profile, receive an explainable recommendation (e.g., practical coding vs. conceptual review), and act on it.
2. **Minimizes architectural rework:** Including shared concept IDs (`INT-002`), immutable attempt/event contracts (`INT-005`, `DATA-003`), and the isolated execution boundary (`SEC-001`) in the MVP is intended to minimize architectural rework; these contracts must still be validated as deferred Post-MVP modules are integrated.
3. **Respects P00-T01 hardware constraints:** Focusing MVP on C++ and Python with one validated local LLM reduces initial model/toolchain complexity on a 16 GB RAM, CPU/iGPU machine.

---

## 4. Complete 101-Requirement Delivery Classification

Every unique requirement ID from `docs/REQUIREMENTS_TRACEABILITY.md` is assigned to **exactly one** primary delivery classification below.

| Req ID | Description (Concise) | Source Class | Lang Priority | Delivery Class | Rationale | Key Dependencies |
|---|---|---|---|---|---|---|
| `FR-001` | C++ learning, syntax, coding, execution, debugging | Source-Stated | Required | **MVP** | Core required language for MVP learning cycle | `SEC-001`, `FR-030` |
| `FR-002` | Python learning, syntax, coding, execution, debugging | Source-Stated | Required | **MVP** | Core required language for MVP learning cycle | `SEC-001`, `FR-030` |
| `FR-003` | Java learning, syntax, coding, execution, debugging, transfer | Source-Stated | Preferred | **Post-MVP** | Preferred third language; Phase 12 parity via shared adapters | `FR-001`, `FR-002`, `SEC-001` |
| `FR-010` | Dashboard overall learning progress | Source-Stated | — | **MVP** | Core overview metric backed by real persisted data | `INT-001`, `FR-160` |
| `FR-011` | Dashboard topic-wise mastery & skill dimensions | Source-Stated | — | **MVP** | Surfaces multidimensional profile on Dashboard | `INT-001` |
| `FR-012` | Dashboard strong & weak concepts with evidence links | Source-Stated | — | **MVP** | Makes profile conclusions transparent in MVP | `INT-001`, `INT-004` |
| `FR-013` | Dashboard recent quiz & coding history | Source-Stated | — | **Full-Completion Refinement** | Detailed history feed refined in Phase 19 after all modules | `FR-080`–`FR-083`, `FR-101` |
| `FR-014` | Dashboard recurring mistakes, recent topics, pending items | Source-Stated | — | **Full-Completion Refinement** | Full mistake/pending aggregation completed in Phase 19 | `FR-061`, `FR-031` |
| `FR-015` | Dashboard recommended next topics & revision suggestions | Source-Stated | — | **MVP** | Closes the MVP recommendation feedback loop | `FR-070`, `FR-073` |
| `FR-016` | Dashboard per-language progress & quick module nav | Source-Stated | Required (C++/Py); Preferred (Java) | **MVP** | C++/Python progress & nav in MVP; Java added in Phase 12 | `FR-001`–`FR-003`, `UX-004` |
| `FR-020` | Local LLM integrated across all AI modules | Source-Stated | — | **MVP** | Core AI engine required for MVP lectures, chats, and eval | `AI-001` |
| `FR-030` | Systematic curriculum hierarchy & difficulty levels | Source-Stated | — | **MVP** | Foundational topic/subtopic structure for all learning | `DATA-002` |
| `FR-031` | Topic completion & prerequisite awareness (no lockout) | Source-Stated | — | **MVP** | Required for systematic learning path and recommendations | `FR-030` |
| `FR-032` | Topic environment with personalized lecture & demos | Source-Stated | — | **MVP** | Primary concept-learning entry point in MVP cycle | `FR-030`, `AI-001`, `AI-008` |
| `FR-033` | Independent concise topic summary | Source-Stated | — | **MVP** | Core Phase 6 deliverable; supports quick review | `FR-032` |
| `FR-034` | Adapt lectures to preferences & performance | Source-Stated | — | **MVP** | Uses explicit prefs in Phase 6 and profile in Phase 16 | `FR-032`, `FR-170`, `INT-001` |
| `FR-035` | Topic-specific history & linked quizzes/exercises | Source-Stated | — | **MVP** | Connects topic view directly to MVP assessments & coding | `FR-032`, `INT-005` |
| `FR-036` | Validate prerequisites against cycles & missing refs | Derived Engineering | — | **MVP** | Prevents broken curriculum graphs from Phase 3 onward | `FR-031` |
| `FR-040` | Persistent AI conversation per topic/language | Source-Stated | — | **MVP** | Core AI Concept Tutor interaction in Phase 6 | `FR-030`, `AI-001` |
| `FR-041` | Local storage & context retention across restarts | Source-Stated | — | **MVP** | Essential for continuity across learning sessions | `FR-040`, `DATA-001` |
| `FR-042` | Extract educational evidence from permanent topic chats | Source-Stated | — | **MVP** | Connects permanent chat insights to MVP learning profile | `FR-040`, `INT-005` |
| `FR-050` | Session-based Temporary AI Chat mode | Source-Stated | — | **Post-MVP** | Phase 7; not required to prove core learning cycle | `AI-001` |
| `FR-051` | Student choice between Permanent & Temporary chat | Source-Stated | — | **Post-MVP** | Delivered with Temporary AI Chat in Phase 7 | `FR-040`, `FR-050` |
| `FR-060` | Cumulative persistent student learning profile | Source-Stated | — | **MVP** | Defining core innovation of Study Buddy | `DATA-001`, `INT-005` |
| `FR-061` | Track strong/weak areas, recurring mistakes, preferences | Source-Stated | — | **MVP** | Required for MVP personalization and recommendations | `FR-060`, `INT-001` |
| `FR-070` | Recommend next topic via prerequisites & evidence | Source-Stated | — | **MVP** | Required to close MVP adaptive learning loop | `FR-031`, `FR-061` |
| `FR-071` | Adjust assessment difficulty from recent performance | Source-Stated | — | **MVP** | Core adaptive behavior in Phase 16 | `FR-084`, `FR-061` |
| `FR-072` | Distinguish theory vs. practice gaps in recommendations | Source-Stated | — | **MVP** | Core differentiator justifying both assessments & Coding Lab | `INT-001`, `FR-061` |
| `FR-073` | Target recurring mistakes & avoid redundant repetition | Source-Stated | — | **MVP** | Core adaptive recommendation rule in Phase 16 | `FR-061` |
| `FR-080` | Theoretical MCQs with automatic marking & explanations | Source-Stated | — | **MVP** | Primary theoretical assessment type in Phase 9 | `AI-007`, `AI-008`, `INT-005` |
| `FR-081` | Conceptual questions with AI-assisted evaluation | Source-Stated | — | **MVP** | Evaluates conceptual explanation ability in Phase 9 | `AI-005`, `INT-005` |
| `FR-082` | Code output prediction (C++ and Python) | Source-Stated | Required | **MVP** | Evaluates execution mental model in Phase 9 | `SEC-001`, `INT-005` |
| `FR-083` | Dry-run & code-tracing exercises (C++ and Python) | Source-Stated | Required | **MVP** | Evaluates manual tracing skill in Phase 9 | `SEC-001`, `INT-005` |
| `FR-084` | Beginner, Intermediate, Advanced difficulty levels | Source-Stated | — | **MVP** | Required for difficulty metadata and adaptation | `FR-030` |
| `FR-085` | Personalized assessments & weak-type recommendations | Source-Stated | — | **MVP** | Connects assessment selection to MVP profile | `FR-061`, `FR-071` |
| `FR-086` | Code output prediction (Java) | Source-Stated | Preferred | **Post-MVP** | Deferred to Phase 12 Java language parity | `FR-003`, `FR-082`, `SEC-001` |
| `FR-087` | Dry-run & code-tracing exercises (Java) | Source-Stated | Preferred | **Post-MVP** | Deferred to Phase 12 Java language parity | `FR-003`, `FR-083`, `SEC-001` |
| `FR-090` | Progressive 4-stage hint system | Source-Stated | — | **Post-MVP** | Phase 10; enhances scaffolding without blocking core cycle | `AI-001`, `FR-080`–`FR-083` |
| `FR-091` | Explicit stage advance, no early answer leak, hint tracking | Source-Stated | — | **Post-MVP** | Delivered with Hint System in Phase 10 | `FR-090`, `INT-005` |
| `FR-100` | Integrated code editor, highlighting, multi-file, C++/Python | Source-Stated | Required | **MVP** | Required for practical coding evidence in MVP | `FR-001`, `FR-002` |
| `FR-101` | Isolated code execution, output & diagnostics display | Source-Stated | — | **MVP** | Required to run and verify C++/Python practice code | `SEC-001`–`SEC-003` |
| `FR-102` | Stop/cancel execution & preserve topic context | Derived Engineering | — | **MVP** | Essential usability & safety for Coding Lab runs | `SEC-003`, `FR-101` |
| `FR-103` | Java code editor & language-switching support | Source-Stated | Preferred | **Post-MVP** | Deferred to Phase 12 Java parity | `FR-003`, `FR-100` |
| `FR-110` | AI code analysis (syntax, logic, quality, revision) | Source-Stated | — | **Post-MVP** | Phase 13; MVP uses compiler/runtime diagnostics first | `AI-001`, `FR-101` |
| `FR-111` | AI code assistance (explain, fix, rewrite, diff) | Source-Stated | — | **Post-MVP** | Delivered with AI Code Analyzer in Phase 13 | `FR-110` |
| `FR-112` | Teaching-first feedback; never silently overwrite code | Source-Stated | — | **Post-MVP** | Delivered with AI Code Analyzer in Phase 13 | `FR-111` |
| `FR-120` | Save code/projects locally with language & topic links | Source-Stated | — | **Post-MVP** | Phase 14; full library follows Coding Lab | `DATA-001`, `FR-100` |
| `FR-121` | Browse, search, filter, reopen, edit with version history | Source-Stated | — | **Post-MVP** | Delivered with Personal Code Library in Phase 14 | `FR-120` |
| `FR-122` | Connect saved code/attempts to profile analysis & revision | Source-Stated | — | **Post-MVP** | Delivered with Personal Code Library in Phase 14–15 | `FR-120`, `INT-005` |
| `FR-130` | Cross-language concept switching without repeating theory | Source-Stated | — | **Post-MVP** | Phase 17; builds on MVP shared concept IDs (`INT-002`) | `INT-002`, `FR-001`–`FR-003` |
| `FR-131` | Side-by-side syntax, behavior diffs, mistakes, practice | Source-Stated | — | **Post-MVP** | Delivered with Cross-Language Learning in Phase 17 | `FR-130` |
| `FR-140` | Quick Revision Center (summaries, syntax, examples, mistakes) | Source-Stated | — | **Post-MVP** | Phase 18; MVP uses topic summaries directly | `FR-030` |
| `FR-150` | Complete Topic Revision mode | Source-Stated | — | **Post-MVP** | Phase 18 personalized revision mode | `FR-032`, `FR-080`–`FR-083` |
| `FR-151` | Weak Areas Revision mode | Source-Stated | — | **Post-MVP** | Phase 18 personalized revision mode | `FR-061` |
| `FR-152` | Mistakes-Only Revision mode | Source-Stated | — | **Post-MVP** | Phase 18 personalized revision mode | `FR-061`, `INT-005` |
| `FR-153` | Syntax-Only Revision mode | Source-Stated | — | **Post-MVP** | Phase 18 personalized revision mode | `FR-030` |
| `FR-154` | Conceptual Revision mode | Source-Stated | — | **Post-MVP** | Phase 18 personalized revision mode | `INT-001` |
| `FR-155` | Previous Learning Revision mode | Source-Stated | — | **Post-MVP** | Phase 18 personalized revision mode | `DATA-001`, `INT-005` |
| `FR-160` | Learning Analytics historical views & evidence trails | Source-Stated | — | **MVP** | Required in Phase 15 to explain profile conclusions | `INT-005`, `FR-061` |
| `FR-170` | Settings & Preferences (theme, learning prefs, AI, paths) | Source-Stated | — | **MVP** | Core configuration established in Phases 1–2 | `DATA-001` |
| `NFR-001` | Locally hosted web application | Source-Stated | — | **MVP** | Fundamental deployment model from Phase 1 | — |
| `NFR-002` | Offline usability after local setup | Source-Stated | — | **MVP** | Core local-first constraint verified in MVP | `NFR-005`, `AI-001` |
| `NFR-003` | Future online deployment compatibility | Source-Stated | — | **MVP** | Architectural constraint governing service/storage boundaries from Phase 0–2; final audit in Phase 20 | `NFR-004` |
| `NFR-004` | Modular monolith with backend-owned service boundaries | Derived Engineering | — | **MVP** | Foundational architecture from Phase 1 | — |
| `NFR-005` | Local bundling of all frontend assets | Derived Engineering | — | **MVP** | Required for offline UI from Phase 1 | — |
| `NFR-006` | Graceful degradation when local LLM is unavailable | Derived Engineering | — | **MVP** | Required for reliability from Phase 5 | `AI-001` |
| `NFR-007` | Operate within 16 GB RAM and CPU/iGPU constraints | Derived Engineering | — | **MVP** | Required by P00-T01 machine constraints | — |
| `NFR-008` | Configurable storage paths (supporting `D:` offloading) | Derived Engineering | — | **MVP** | Prevents `C:` disk exhaustion from Phase 2 | `DATA-001` |
| `AI-001` | Single backend-owned AI service layer & adapter | Derived Engineering | — | **MVP** | Core Phase 5 AI infrastructure | `NFR-004` |
| `AI-002` | No silent fallback to external/cloud AI APIs | Source-Stated | — | **MVP** | Non-negotiable local-AI privacy/cost rule | `AI-001` |
| `AI-003` | Actual-machine benchmarking before model selection | Derived Engineering | — | **MVP** | Required Phase 0 prerequisite before Phase 5 | — |
| `AI-004` | Versioned prompt templates & artifact provenance | Derived Engineering | — | **MVP** | Required for reproducible generated content | `AI-001` |
| `AI-005` | Structured output schemas, validation, safe regeneration | Derived Engineering | — | **MVP** | Prevents malformed AI output from breaking UI/DB | `AI-001` |
| `AI-006` | Timeouts, cancellation, queueing, failure states | Derived Engineering | — | **MVP** | Essential UX/stability for CPU/iGPU inference | `AI-001` |
| `AI-007` | Deterministic authority over LLM for marking/mastery | Derived Engineering | — | **MVP** | Ensures trustworthy MCQ/output/trace/mastery scoring | — |
| `AI-008` | Educational content lifecycle & version preservation | Derived Engineering | — | **MVP** | Prevents historical attempt drift from Phase 3/6/9 | `DATA-002` |
| `AI-009` | Transparent uncertainty handling in AI conceptual evaluation | Derived Engineering | — | **MVP** | Required for Phase 9B conceptual questions | `FR-081` |
| `AI-010` | Distinguish confirmed diagnostics from AI-suspected issues | Derived Engineering | — | **Post-MVP** | Delivered with AI Code Analyzer in Phase 13 | `FR-110` |
| `DATA-001` | Local persistence of all core student/app records | Source-Stated | — | **MVP** | Core Phase 2 persistence requirement | — |
| `DATA-002` | Schema migrations, constraints, transactions | Derived Engineering | — | **MVP** | Core Phase 2 data integrity requirement | `DATA-001` |
| `DATA-003` | Immutable source attempts separate from derived projections | Derived Engineering | — | **MVP** | Core Phase 4 event-contract requirement | `DATA-002` |
| `DATA-004` | Verified backup/export and restore | Derived Engineering | — | **MVP** | Core Phase 2 data-recovery requirement | `DATA-001` |
| `DATA-005` | Ephemeral temporary chat transcripts (no DB/log leak) | Source-Stated | — | **Post-MVP** | Delivered with Temporary AI Chat in Phase 7 | `FR-050` |
| `DATA-006` | Clear temporary chat state on session end/restart | Derived Engineering | — | **Post-MVP** | Delivered with Temporary AI Chat in Phase 7 | `DATA-005` |
| `DATA-007` | Minimal structured insights from temp chat without transcript | Source-Stated | — | **Post-MVP** | Delivered with Temporary AI Chat in Phase 7 | `DATA-005`, `INT-005` |
| `DATA-008` | User control/confirmation contract for temp-chat signals | Derived Engineering | — | **Post-MVP** | Delivered with Temporary AI Chat in Phase 7 | `DATA-007` |
| `INT-001` | Multidimensional learning profile (8+ skill dimensions) | Derived Engineering | — | **MVP** | Core Phase 15 profile model; avoids single % score | `INT-005` |
| `INT-002` | Separate concept mastery from language implementation | Source-Stated | — | **MVP** | Data/concept foundation in Phase 3 & 15; UI transfer in Phase 17 | `FR-030` |
| `INT-003` | Evidence quality, sample count, recency, confidence | Derived Engineering | — | **MVP** | Prevents single-attempt false mastery in Phase 15 | `INT-005` |
| `INT-004` | Separate explicit vs. inferred prefs; explainable conclusions | Derived Engineering | — | **MVP** | Core Phase 15–16 explainability rule | `INT-001` |
| `INT-005` | Shared idempotent learning-event/attempt contract | Derived Engineering | — | **MVP** | Core Phase 4 foundation for all evidence-producing modules | `DATA-002`, `DATA-003` |
| `INT-006` | Cross-module personalization feedback loop | Source-Stated | — | **MVP** | Core Study Buddy cycle; expands as Post-MVP modules arrive | `INT-005`, `FR-070` |
| `UX-001` | Polished modern desktop-like web GUI | Source-Stated | — | **MVP** | Baseline design system established in Phase 1 | — |
| `UX-002` | Dark and Light mode switching with persistence | Source-Stated | — | **MVP** | Established in Phases 1–2 | `FR-170` |
| `UX-003` | Split-window workspace & context-preserving tabs | Source-Stated | — | **Full-Completion Refinement** | Full multi-module split layouts completed in Phase 20 | `UX-001` |
| `UX-004` | Persistent navigation & quick access to all modules | Source-Stated | — | **MVP** | Shell navigation established in Phase 1 | `UX-001` |
| `UX-005` | Consistent loading, empty, error, offline, no-model states | Derived Engineering | — | **MVP** | Baseline state patterns established in Phase 1 | `UX-001` |
| `SEC-001` | Isolated code-execution worker boundary | Derived Engineering | — | **MVP** | Required before Phase 9 output prediction & Phase 11 Coding Lab | `NFR-004` |
| `SEC-002` | Disposable workspace, least privilege, no network | Derived Engineering | — | **MVP** | Core Phase 8 execution-safety requirement | `SEC-001` |
| `SEC-003` | Timeouts, output/resource limits, process-tree kill, cleanup | Derived Engineering | — | **MVP** | Core Phase 8 execution-safety requirement | `SEC-001` |
| `SEC-004` | Localhost-only binding & local CORS/origin protection | Derived Engineering | — | **MVP** | Baseline Phase 1–2 backend security | `NFR-001` |

---

## 5. MVP Functional Acceptance Criteria

1. **Curriculum & Concept Navigation (`FR-030`, `FR-031`, `FR-036`):**
   - *Precondition:* Seeded C++ and Python curriculum with shared concept IDs (`INT-002`) and prerequisite links.
   - *Action:* Student browses subjects/topics, opens any topic (including one with unmet prerequisites).
   - *Expected:* Prerequisite guidance is shown without locking out exploration; cycle/invalid-ref checks pass at seed/validation time.
2. **Personalized Lecture, Summary & Permanent Topic Chat (`FR-032`–`FR-035`, `FR-040`–`FR-042`):**
   - *Action:* Student generates a lecture for a topic (e.g., C++ Loops), views the separate summary, and asks a follow-up question in the topic's permanent chat.
   - *Expected:* Validated lecture and summary persist independently; chat history and context survive application restart; educational insights emit idempotent events (`INT-005`) to the profile.
   - *Failure:* If AI generation fails, prior valid lecture/summary is preserved and an actionable error is shown.
3. **Assessments for C++ & Python (`FR-080`–`FR-085`, `AI-007`, `AI-009`):**
   - *Action:* Student completes an MCQ, a conceptual explanation, a C++/Python output-prediction item, and a dry-run/tracing item.
   - *Expected:* MCQs, output prediction, and trace checks are marked deterministically; conceptual answers use rubric evaluation with transparent uncertainty; all attempts save exact question versions and emit learning events.
4. **Isolated Coding Lab for C++ & Python (`FR-100`–`FR-102`, `SEC-001`–`SEC-003`):**
   - *Action:* Student writes, runs, and cancels C++ and Python programs in the Coding Lab.
   - *Expected:* Code runs in the Phase 8 isolated worker (not in-process), returns stdout/stderr/diagnostics, enforces timeouts/output limits, cleans up temp artifacts, and records run events.
5. **Multidimensional Profile & Explainable Recommendations (`INT-001`–`INT-004`, `FR-060`–`FR-061`, `FR-070`–`FR-073`):**
   - *Action:* Student completes theoretical assessments well but fails C++ loop coding exercises.
   - *Expected:* Profile reflects strong conceptual/MCQ dimensions and weak code-construction dimension (not a single averaged %); Personalization Engine recommends practical coding practice and cites the supporting attempts.
6. **Core Dashboard & MVP Learning Analytics (`FR-010`–`FR-012`, `FR-015`, `FR-016`, `FR-160`):**
   - *Action:* Student opens Dashboard and MVP Learning Analytics after completing C++/Python activities.
   - *Expected:* All displayed mastery levels, progress, and recommendations match persisted database records (zero hard-coded sample stats). MVP Learning Analytics (`FR-160`) exposes only views backed by MVP event sources: recent C++/Python assessment results, C++/Python Coding Lab run history, recurring mistakes from MVP modules, recently studied topics, and explainable evidence trails. Deferred full Dashboard panels (`FR-013`, `FR-014`) and analytics from deferred modules (`FR-122` Personal Code Library, `FR-090`–`FR-091` Hints, `FR-003` Java) are not claimed as MVP deliverables.
7. **Staged Local AI Integration (`FR-020`):**
   - *MVP Acceptance:* Every AI-backed workflow included in the MVP (lectures, summaries, permanent topic chats, conceptual evaluation, personalized recommendations) routes through the single backend-owned local AI service (`AI-001`).
   - *Full-Completion Acceptance:* Every AI-backed module in the final product (including Temporary Chat, Hints, AI Code Analyzer, Cross-Language Learning, and Personalized Revision) routes through that same service. Full-completion `FR-020` verification is not claimed during MVP.

---

## 6. MVP Operational and Quality Acceptance Criteria

1. **Local Setup & Startup (`NFR-001`, `NFR-004`):** Clean installation starts frontend and backend on `localhost` (`SEC-004`) with verified health check.
2. **Persistence, Migrations & Recovery (`DATA-001`–`DATA-004`, `NFR-008`):** Data survives restarts; clean init and schema migrations pass; backup/export restores cleanly into a fresh location; storage paths are configurable (allowing `D:` offloading).
3. **Local AI Reliability & Offline Operation (`AI-001`–`AI-006`, `NFR-002`, `NFR-005`, `NFR-006`, `NFR-007`):** With network disabled after setup, core workflows operate; missing/slow/malformed LLM responses trigger timeouts/errors without crashing or calling any external cloud API; stored content and deterministic MCQs remain usable when the LLM is offline.
4. **Essential UI/UX (`UX-001`, `UX-002`, `UX-004`, `UX-005`):** Persistent navigation reaches all routes; Dark/Light theme persists across restarts; loading/empty/error/offline/no-model states render cleanly.
5. **Future Deployment Architectural Compatibility (`NFR-003`):**
   - *Verification:* Inspect backend service boundaries, repository interfaces, and configuration: (a) domain/business logic is not inseparably coupled to one local storage implementation; (b) backend service boundaries permit a future alternative deployment/storage adapter without rewriting core domain behavior; (c) localhost-only binding (`SEC-004`) remains the default for the local MVP; (d) no premature cloud authentication, multi-tenancy, or distributed infrastructure is introduced; and (e) architecture and service boundaries are documented.
   - *Distinction:* This verifies MVP architectural readiness only; it does **not** claim that online deployment is implemented, and remains distinct from the final Phase 20 future-deployment readiness audit.

---

## 7. Post-MVP and Full-Completion Staged Scope

| Stage / Phase Group | Deferred Capabilities | Requirement IDs |
|---|---|---|
| **Phase 7 — Temporary AI Chat** | Ephemeral session chat, zero transcript persistence/logging, optional user-approved structured signals | `FR-050`, `FR-051`, `DATA-005`–`DATA-008` |
| **Phase 10 — Hint System** | 4-stage progressive hints, explicit advancement, no early answer leak, hint-use events | `FR-090`, `FR-091` |
| **Phase 12 — Java Language Parity** | Java adapter in Coding Lab, Java output-prediction & tracing assessments | `FR-003`, `FR-086`, `FR-087`, `FR-103` |
| **Phase 13 — AI Code Analyzer** | Code explanation, logic/quality analysis, confirmed vs. AI-suspected diagnostics, diffs, explicit apply | `FR-110`–`FR-112`, `AI-010` |
| **Phase 14 — Personal Code Library** | Save/browse/search/reopen/version student code, linked to profile & revision | `FR-120`–`FR-122` |
| **Phase 17 — Cross-Language Learning** | Concept-switching UI, side-by-side syntax/behavior diffs, targeted transfer practice | `FR-130`, `FR-131` |
| **Phase 18 — Revision Systems** | Quick Revision Center + all 6 Personalized Revision modes | `FR-140`, `FR-150`–`FR-155` |
| **Phases 19–20 — Full-Completion Refinement** | Full Dashboard history/mistakes/pending panels, split-window workspace & tabs (plus Phase 20 future-deployment audit for `NFR-003`) | `FR-013`, `FR-014`, `UX-003` |

---

## 8. Dependencies and Deferral Risks

- **Why Deferral Is Safe:** All Post-MVP modules consume the MVP's shared contracts (`INT-002` concept IDs, `INT-005` event contract, `AI-001` AI adapter, `SEC-001` execution worker, `DATA-002` migrations). While the original Blueprint remains immutable, [`docs/BLUEPRINT_AMENDMENT_P00-T04-C.md`](file:///C:/Users/HISSAN/OneDrive/Desktop/Study%20Buddy%20AI%20Project/docs/BLUEPRINT_AMENDMENT_P00-T04-C.md) authorizes an explicit sequencing exception for early, limited capability slices of Phases 15, 16, and 19—not completion or removal of those phases. Deferred phases (`7, 10, 12, 13, 14, 17, 18`) must still be completed in their approved relative order, and the full exit gates for Phases 15, 16, and 19 remain mandatory.
- **Deferral Risks & Mitigations:**
  - *Deferring Java (Phase 12):* Risk of hard-coding C++/Python assumptions. **Mitigation:** Enforce language-adapter interfaces in Phases 3, 8, 9, and 11.
  - *Deferring Temporary Chat (Phase 7):* Risk of logging chat payloads globally. **Mitigation:** Enforce privacy-aware logging (`AI-004`/Phase 5) and event-contract data minimization (`INT-005`/Phase 4) from the start.
  - *Deferring Split-Window Workspace (Phase 20):* Risk of tightly coupled page layouts. **Mitigation:** Keep domain logic in backend services (`NFR-004`) and use modular UI components from Phase 1.

---

## 9. MVP Completion Gate

The release may be called a usable **MVP** only when **all** of the following pass:
- [ ] All `70` MVP-classified requirements (including early MVP slices of Phases 15, 16, and 19 per `P00-T04-C`) are implemented and verified; full Phase 15, 16, and 19 exit gates remain open until Post-MVP integration.
- [ ] Clean local setup, startup, and shutdown succeed with localhost binding.
- [ ] Database migrations, transactions, and backup/restore are verified.
- [ ] Local LLM benchmarks, structured output validation, no-cloud-fallback, and graceful degradation are verified.
- [ ] Isolated code execution (Phase 8) is verified for C++ and Python (timeouts, resource limits, cleanup).
- [ ] End-to-end learning cycle works: Lecture → Permanent Chat → Assessments (MCQ, Conceptual, Output, Tracing) → Coding Lab → Multidimensional Profile Update → Explainable Recommendation → Dashboard Consistency.
- [ ] Zero hard-coded/fake progress metrics on the Dashboard.

---

## 10. Full-Project Completion Gate

Study Buddy is **Complete** only when **all** of the following pass (aligned with Blueprint §4 Phase 20):
- [ ] All `101` requirements (`70` MVP + `28` Post-MVP + `3` Full-Completion Refinement) are accounted for as either `Verified` or `Released with an Explicitly Accepted Limitation` (with accepted limitations not counted as `Verified`).
- [ ] All `17` consolidated modules are integrated and verified.
- [ ] C++, Python, and Java work through shared curriculum, execution, assessment, and cross-language transfer contracts.
- [ ] Temporary chat transcript non-persistence (DB, logs, restart) is verified.
- [ ] All 6 personalized revision modes and Quick Revision Center are verified against real history.
- [ ] Split-window workspace, context-preserving tabs, Dark/Light themes, and offline operation are verified.
- [ ] Repository documentation accurately reflects the verified application.

---

## 11. Open Questions and Unresolved Technical Dependencies

1. **Code-Execution Isolation on Windows 11 Home (`AMB-001`):** Available virtualization indicators are inconclusive (`VirtualizationFirmwareEnabled: False` vs. `HypervisorPresent: True`; WSL/Docker/Podman absent). **Blocks Phase 0, activity 6 and Phase 8** until verified.
2. **Local LLM Runtime & Model Selection (`AMB-002`):** Must be benchmarked on the target 16 GB RAM / integrated-GPU machine. **Blocks Phase 0, activity 5 and Phase 5**.
3. **Stack, Database, Editor & Python Standardization (`AMB-003`, `AMB-004`):** Frontend/backend/DB stack, code editor, explicit Python interpreter (`3.10.0` vs. `3.12.7` vs. `3.14.3`), and OneDrive sync handling remain open for Phase 0 activities 4, 7, and 8.

---

## 12. Audit Summary (Calculated Counts — Approved Alternative C)

- **Total Requirements Classified:** `101` (`100%` of `docs/REQUIREMENTS_TRACEABILITY.md` v1.1; `0` duplicates, `0` missing)
  - **MVP:** `70` (includes `FR-085` and `NFR-003`)
  - **Post-MVP:** `28`
  - **Full-Completion Refinement:** `3` (`FR-013`, `FR-014`, `UX-003`)

---

## MVP Boundary and Blueprint Sequence — Decision Record (Approved: Alternative C)

### 1. Decision Summary
On **`2026-12-06`**, the Project Owner explicitly selected **Alternative C** and approved [`docs/BLUEPRINT_AMENDMENT_P00-T04-C.md`](file:///C:/Users/HISSAN/OneDrive/Desktop/Study%20Buddy%20AI%20Project/docs/BLUEPRINT_AMENDMENT_P00-T04-C.md). **Alternative A** and **Alternative B** are retained below as historical decision context (**Not Selected**).

### 2. Relevant Blueprint Phase Order and Exit-Gate Requirements
- **Blueprint §4 (Phases 7, 10, 12–14):** Preceding phases in the authoritative 0–20 sequence.
- **Blueprint §4 (Phase 15):** Converts recorded learning evidence into a multidimensional profile; its exit gate requires profile/analytics to survive restart and reflect persisted evidence.
- **Blueprint §4 (Phase 16):** Explicitly depends on Phase 15's trustworthy profile; its exit gate requires explainable profile changes, difficulty adjustments, and recommendations.
- **Blueprint §6.5 & §8.2:** A phase is complete only when its exit criteria are met and no unresolved blocker invalidates downstream dependencies.

### 3. Alternatives and Consequences

| Alternative | Description | Consequences & Revised Counts |
|---|---|---|
| **Alternative A — Preserve Blueprint Sequence & Current MVP Feature Boundary *(Not Selected)*** | Execute **Phases 0–19** strictly in Blueprint order before releasing the MVP, because retaining the Phase 19 Dashboard in the first release requires completing Phases 7, 10, 12, 13, 14, 17, and 18 beforehand. | All `28` currently `Post-MVP` requirements (Phases 7, 10, 12, 13, 14, 17, 18) plus `FR-013` and `FR-014` (Phase 19) move into **MVP**, changing `70 / 28 / 3` to **`100 MVP / 0 Post-MVP / 1 Full-Completion Refinement`** (`UX-003` in Phase 20). The first release becomes nearly the entire application. |
| **Alternative B — Preserve Blueprint Sequence (Release After Phase 11, No Profile/Dashboard) *(Not Selected)*** | Execute **Phases 0–11** strictly in Blueprint order and release before Phase 12, deferring Phase 15–16 Profile/Personalization and Phase 19 Dashboard. | Phase 7 (`FR-050`–`FR-051`, `DATA-005`–`DATA-008`) and Phase 10 (`FR-090`–`FR-091`) move into **MVP** (`+8`), while Phase 15–16 & 19 capabilities (`FR-010`–`FR-012`, `FR-015`–`FR-016`, `FR-060`–`FR-061`, `FR-070`–`FR-073`, `FR-085`, `FR-160`, `INT-001`, `INT-003`–`INT-004`, `INT-006`) move to **Post-MVP** (`-17`), changing `70 / 28 / 3` to **`61 MVP / 37 Post-MVP / 3 Full-Completion Refinement`** (`FR-034` and `FR-042` operate on explicit prefs/event emission only until Phase 15–16). Fails Proposal §6 / Blueprint §2's defining personalization cycle in the first release. |
| **Alternative C — Explicit Blueprint Amendment (Staged MVP) *(Selected & Approved)*** | Approved formal Blueprint amendment (`P00-T04-C`) allowing Phases 0–6, 8–9, 11 + MVP slices of Phases 15, 16, and 19 ahead of Phases 7, 10, 12–14, 17, and 18. | Preserves **`70 MVP / 28 Post-MVP / 3 Full-Completion Refinement`** and delivers the core personalization cycle in a lean MVP under explicit Project Owner approval. |

#### Alternative C — Approved Amendment Specification
Under the approved **Alternative C** (`docs/BLUEPRINT_AMENDMENT_P00-T04-C.md`), the amendment authorizes:
1. **Permitted Early Capabilities:** Phase 15 MVP profile projection (`FR-060`–`FR-061`, `FR-160`, `INT-001`, `INT-003`–`INT-004`, `INT-006`), Phase 16 MVP recommendations & personalized assessment selection (`FR-070`–`FR-073`, `FR-085`), and Phase 19 core Dashboard (`FR-010`–`FR-012`, `FR-015`–`FR-016`) operating over C++/Python/Phase 6/9/11 events.
2. **Open Full Exit Gates:** Full Phase 15, Phase 16, and Phase 19 Blueprint exit gates remain **open (not closed)** during MVP.
3. **Satisfied Dependencies for Early Capabilities:** Phases 0–6, 8–9, and 11 must be verified before the early Phase 15/16/19 slices are accepted.
4. **Deferred Phases Required Later:** Phases 7, 10, 12, 13, 14, 17, and 18 must be completed in Post-MVP.
5. **When Full Exit Gates Must Be Verified:** The early Phase 19 MVP capability slice is **not** completion of Phase 19. Under Alternative C, the post-MVP sequence is explicitly: (1) complete the authorized early capability slices after their approved prerequisites (Phases 0–6, 8–9, 11); (2) complete the deferred phases in their authoritative relative order (`7, 10, 12, 13, 14, 17, 18`); (3) integrate their evidence and functionality; (4) verify the complete **Phase 15, Phase 16, and Phase 19** exit gates; and (5) proceed to **Phase 20** release-readiness work.
6. **Preservation of Full Scope:** All 101 requirements, security/privacy/data-integrity rules, and the Phase 20 completion gate remain intact.

#### Decision Comparison Table

| Dimension | Alternative A | Alternative B | Alternative C |
|---|---|---|---|
| **Delivery Sequence** | Phases 0–19 linear | Phases 0–11 linear | Phases 0–6, 8–9, 11 + MVP slices (15, 16, 19); then 7, 10, 12–14, 17, 18; then full 15/16/19 exit gates; then 20 |
| **First-Release Capabilities** | All 17 modules except Phase 20 split-workspace | Core learning, Temp Chat, Hints, Assessments, Coding Lab (no Profile/Personalization/Dashboard) | Core learning, Assessments, Coding Lab, Profile, Personalization, Core Dashboard |
| **Deferred Capabilities** | Phase 20 (`UX-003`) | Phases 12–20 | Phases 7, 10, 12–14, 17–18, full 19–20 (`FR-013`, `FR-014`, `UX-003`) |
| **Revised Counts (MVP / Post-MVP / Full-Ref)** | `100 / 0 / 1` | `61 / 37 / 3` | `70 / 28 / 3` |
| **Blueprint Amendment Required?** | No | No | **Yes** (Project Owner approval required) |
| **Main Benefits** | Zero sequence deviation; full feature set | Zero sequence deviation; smaller than A | Lean MVP with Study Buddy's defining personalization cycle |
| **Main Costs & Risks** | Very large first release; delays feedback | First release lacks defining personalization innovation | Requires formal Blueprint amendment and disciplined exit-gate tracking |

### 4. Decision Recorded
The Project Owner selected **Alternative C** on **`2026-12-06`**, formally recorded in [`docs/BLUEPRINT_AMENDMENT_P00-T04-C.md`](file:///C:/Users/HISSAN/OneDrive/Desktop/Study%20Buddy%20AI%20Project/docs/BLUEPRINT_AMENDMENT_P00-T04-C.md). **Alternative A** and **Alternative B** were **Not Selected**.
