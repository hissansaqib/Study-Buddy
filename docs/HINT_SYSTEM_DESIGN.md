# Study Buddy — Progressive Hint System Design

**Document ID:** `docs/HINT_SYSTEM_DESIGN.md`  
**Task:** `P10-T01` — Inspect Existing Architecture and Design the Hint System  
**Status:** **Design Proposal (Implementation Not Started)**  
**Date:** `2026-12-07`  

---

## 1. Architecture & Responsibilities

The **Progressive Hint System** is a backend-owned service (`backend/app/services/hint_service.py`) that delivers context-aware, step-by-step hints across Assessments, Coding Lab, and Topic study without prematurely revealing full solutions.

### Core Boundaries
- **Backend-Owned:** Hint level validation, context minimization, prompt rendering, AI admission control, and `LearningEvent` recording happen exclusively in the backend.
- **Reuses Existing Infrastructure:** Uses `OllamaProvider`, `AIAdmissionController` (`ai_admission`), `PromptTemplateRegistry` (`prompt_registry`), `assemble_ai_context()`, `LearningProfile`, and `record_learning_event()`.
- **No Direct Profile Mutation:** Hints never directly modify `LearningProfile`, `ConceptMasteryRecord`, or `SkillDimensionProfile`. Instead, hint requests emit `tutor.hint.requested` `LearningEvent`s, which feed `independent_performance` through the existing post-commit derivation pipeline.

---

## 2. Hint Categories & Progressive Disclosure

### Supported Hint Categories
1. **Conceptual Guidance:** Clarifies underlying CS/programming principles.
2. **Algorithm & Problem-Solving:** Suggests decomposition, invariants, or next logical steps.
3. **Syntax & API Guidance:** Language-specific (`cpp` vs. `python`) syntax/library reminders.
4. **Code-Tracing & Debugging:** Helps locate logic bugs, off-by-one errors, or runtime/compiler/test failures.

### Ordered Hint Levels (1–4)
| Level | Name | Disclosure Scope |
|---|---|---|
| **Level 1** | Gentle Nudge | High-level conceptual or problem-framing question; zero code. |
| **Level 2** | Structural / Strategy Hint | Identifies the relevant concept, data structure, or algorithm step. |
| **Level 3** | Targeted Diagnostic / Syntax Hint | Pinpoints the likely bug/gap or language-specific syntax pattern; small illustrative snippet only if needed. |
| **Level 4** | Explicit Guided Solution / Walkthrough | Step-by-step walkthrough or near-complete solution; **requires explicit student confirmation** (`confirm_solution_reveal=true`) and displays a warning that revealing the solution impacts `independent_performance`. |

### Escalation & Context Rules
- **Student-Controlled Progression:** Students start at Level 1 and explicitly request the next level (`requested_level = 1..4`).
- **Ambiguous / Insufficient Context:** If neither `topic_slug` nor `code_snippet` / `problem_prompt` / `error_output` is provided, return a deterministic clarifying prompt asking for the specific problem or error without wasting an AI slot.

---

## 3. Personalization & Learning Evidence

- **Profile-Aware Hints (Default):** When `personalized=true`, the backend reads `LearningProfile` (`theoretical_score`, `practical_score`, `confidence_level`), `ConceptMasteryRecord`, and active `RecurringMistakeRecord`s (scoped by `language_slug` so C++ and Python practical evidence never mix) to tailor the hint's depth and terminology.
- **Generic Hints Option:** Students can pass `personalized=false` to receive a standard, non-personalized hint based solely on the problem/code context.
- **Learning Event Integration:** Every delivered hint records a `tutor.hint.requested` `LearningEvent` with `hint_level`, `hint_category`, `personalized`, and `solution_revealed` (`requested_level == 4`). Higher hint levels and solution reveals carry stronger negative weight on `independent_performance` in `learning_profile_derivation.py`.

---

## 4. Prompt, Schema & API Proposal

### Prompt & Structured Output
- Register `hint_generate` v1 in `prompt_registry`.
- Bounded input context: truncated `code_snippet` (e.g., max 4,000 chars), `error_output` (max 1,500 chars), `problem_prompt` (max 1,500 chars), `language_slug` (`python` | `cpp`), `requested_level` (`1..4`), and optional sanitized profile summary.
- Untrusted model output is validated for non-empty text and bounded length; never executed or trusted for mastery scoring.

### Proposed API Contracts (`/api/hints`)
- `POST /api/hints/request`
  - **Request:** `{ topic_slug?, concept_slug?, language_slug?: "python"|"cpp", category, requested_level: 1..4, confirm_solution_reveal?: bool, personalized?: bool (default true), problem_prompt?, code_snippet?, error_output? }`
  - **Response:** `{ hint_text, level, category, source: "ai" | "deterministic_fallback", personalized, solution_revealed, event_id? }`
- **Persistence:** No separate `hints` table is required for MVP; hint usage is persisted via `LearningEvent` (`tutor.hint.requested`).

---

## 5. Privacy, Security & Offline Fallback

- **Privacy & Security:** No raw temporary-chat transcripts; `code_snippet` and `error_output` are bounded and never executed by the hint service. No cloud fallback.
- **Offline / Busy Fallback:** If `OllamaProvider` is unavailable, `ai_admission` is busy, or generation times out/fails, return a deterministic, level-appropriate fallback hint (`source="deterministic_fallback"`) based on `category`, `language_slug`, and `requested_level`.

---

## 6. Testing & Acceptance Criteria (`P10-T02+`)
- Unit tests for Level 1–4 progression, Level 4 `confirm_solution_reveal` gate, C++/Python separation, `personalized=false` mode, and deterministic offline fallback.
- Integration tests for `POST /api/hints/request`, `tutor.hint.requested` event recording, and `ai_admission` busy handling.

---

## 7. Open Design Decisions
1. **Level Skipping:** Should students be allowed to jump directly to Level 3/4, or must they step sequentially (`1 → 2 → 3 → 4`) per problem/session?
2. **Event Recording on Fallback:** Should a `tutor.hint.requested` `LearningEvent` be recorded when `source == "deterministic_fallback"`, or only when a substantive hint is delivered?
3. **Hint History UI:** Whether Phase 10 needs a dedicated `/hints` history view or if hints are surfaced inline inside Assessments and Coding Lab.
