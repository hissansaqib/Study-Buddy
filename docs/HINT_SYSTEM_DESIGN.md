# Study Buddy — Progressive Hint System Design

**Document ID:** `docs/HINT_SYSTEM_DESIGN.md`  
**Tasks:** `P10-T01` (Initial Design), `P10-T02` (Finalized Design)  
**Status:** **Finalized Design — Ready for Implementation (`P10-T03+`)**  
**Date:** `2026-12-07`  

---

## 1. Architecture & Responsibilities

The **Progressive Hint System** is a backend-owned service (`backend/app/services/hint_service.py`) that delivers context-aware, step-by-step hints across Assessments, Coding Lab, and Topic study without prematurely revealing full solutions.

### Core Boundaries
- **Backend-Owned:** Level validation, context minimization, prompt rendering, AI admission control, and `LearningEvent` recording happen exclusively in the backend.
- **Reuses Existing Infrastructure:** Uses `OllamaProvider`, `AIAdmissionController` (`ai_admission`), `PromptTemplateRegistry` (`prompt_registry`), `LearningProfile`, and `record_learning_event()`.
- **No Direct Profile Mutation:** Hints never directly modify `LearningProfile`, `ConceptMasteryRecord`, or `SkillDimensionProfile`. Hint requests emit `tutor.hint.requested` `LearningEvent`s, which feed `independent_performance` through the existing post-commit derivation pipeline.

---

## 2. Resolved Design Decisions (`P10-T02`)

### 2.1 Level Skipping
- **Decision:** **Sequential progression (`1 → 2 → 3 → 4`) per `context_key` (or explicit `previous_level_revealed`), with Level 4 requiring `confirm_solution_reveal=true`.**
- **Rationale:** Enforcing sequential progression (`requested_level <= previous_level_revealed + 1`, starting at `1` when `previous_level_revealed` is `0` or omitted) protects the learning loop from immediate solution-jumping while keeping the backend stateless (no new `hints` table). Invalid jumps return HTTP `422` / `409` with a clear message.

### 2.2 Fallback Event Recording
- **Decision:** **Deterministic fallback hints DO emit `tutor.hint.requested`**, with `details_json` recording `{ hint_level, hint_category, personalized, solution_revealed, hint_source: "ai" | "deterministic_fallback" }` and **no raw `code_snippet`, `error_output`, or `problem_prompt`**.
- **Rationale:** Even when offline, the student requested and received guidance; recording `tutor.hint.requested` preserves accurate `independent_performance` tracking without storing private code or prompt text.

### 2.3 Hint History UI
- **Decision:** **Inline hint history only for Phase 10 MVP** (no dedicated `/hints` page).
- **Rationale:** Hints are contextual to the active problem in Assessments, Coding Lab, or Topic study. Keeping hint history inline avoids unnecessary navigation clutter and database tables.

---

## 3. Finalized Progressive Disclosure Rules

| Level | Name | Disclosure Scope |
|---|---|---|
| **1** | Gentle Nudge | High-level conceptual or problem-framing question; zero code. |
| **2** | Structural / Strategy Hint | Identifies the relevant concept, data structure, or algorithm step. |
| **3** | Targeted Diagnostic / Syntax Hint | Pinpoints the likely bug/gap or language-specific syntax pattern; small illustrative snippet only if needed. |
| **4** | Explicit Guided Solution | Step-by-step walkthrough or near-complete solution; **requires `confirm_solution_reveal=true`** and warns that revealing the solution reduces `independent_performance`. |

### Escalation, Duplicates & Insufficient Context
- **Sequential Gate:** `requested_level` must be `1..4` and `<= previous_level_revealed + 1`.
- **Level 4 Gate:** If `requested_level == 4` and `confirm_solution_reveal` is `false`, reject with HTTP `409` (`SOLUTION_REVEAL_CONFIRMATION_REQUIRED`).
- **Insufficient Context:** If `topic_slug`, `problem_prompt`, `code_snippet`, and `error_output` are all empty/omitted, return a deterministic clarifying prompt (`source="deterministic_fallback"`) without invoking AI or recording an event.
- **Duplicate Requests:** Clients may pass an optional `idempotency_key` (forwarded to `record_learning_event()`) so repeated clicks do not double-penalize `independent_performance`.
- **Generic vs. Personalized:** `personalized=true` (default) injects sanitized `LearningProfile` / `ConceptMasteryRecord` / `RecurringMistakeRecord` summaries scoped to `language_slug`; `personalized=false` omits profile context.

---

## 4. Finalized Technical Contracts

### 4.1 API Contract: `POST /api/hints/request`
Requires active local student (`_require_student(db)` → `404 STUDENT_NOT_FOUND`).

- **Request (`HintRequest`):**
  - `topic_slug`: `str | None`
  - `concept_slug`: `str | None`
  - `language_slug`: `Literal["python", "cpp"] | None`
  - `category`: `Literal["conceptual", "algorithm", "syntax", "debugging"]`
  - `requested_level`: `int` (`1..4`)
  - `previous_level_revealed`: `int` (`0..4`, default `0`)
  - `confirm_solution_reveal`: `bool` (default `false`)
  - `personalized`: `bool` (default `true`)
  - `problem_prompt`: `str | None` (max `1500` chars)
  - `code_snippet`: `str | None` (max `4000` chars)
  - `error_output`: `str | None` (max `1500` chars)
  - `idempotency_key`: `str | None`

- **Response (`HintResponse`):**
  - `hint_text`: `str`
  - `level`: `int` (`1..4`)
  - `category`: `str`
  - `source`: `Literal["ai", "deterministic_fallback"]`
  - `personalized`: `bool`
  - `solution_revealed`: `bool`
  - `warning`: `str | None` (populated for Level 4)
  - `event_id`: `str | None`

### 4.2 Prompt, AI Safety & Offline Fallback
- **Prompt Template:** `hint_generate` v1 in `prompt_registry`.
- **AI Admission & Timeout:** Uses `ai_admission.admit()` and `OllamaProvider.generate(timeout_seconds=20.0)`.
- **Validation:** Model output must be non-empty and `<= 2000` chars; otherwise falls back to deterministic hint.
- **Offline / Busy Fallback:** Returns a deterministic, level- and language-appropriate hint (`source="deterministic_fallback"`) immediately on `AIAdmissionBusyError`, timeout, cancellation, or provider error.

### 4.3 Learning Event & `independent_performance`
- Emits `tutor.hint.requested` via `record_learning_event()` with `topic_id`/`concept_id` (resolved from slugs if provided), `language_slug`, and `details_json` containing `{ hint_level, hint_category, personalized, solution_revealed, hint_source }`.

---

## 5. Acceptance Criteria (`P10-T03+`)
- Level 1–4 sequential enforcement and Level 4 `confirm_solution_reveal` gate.
- `personalized=true` vs. `personalized=false` and `cpp`/`python` practical separation.
- Deterministic fallback on offline, busy, timeout, cancellation, and invalid model output.
- `tutor.hint.requested` event recording with privacy-safe `details_json` (no raw code/prompts).

## 6. Remaining Risks
- **Client-Supplied `previous_level_revealed`:** Since MVP is stateless without a `hints` table, sequential enforcement relies on the client passing `previous_level_revealed`.
- **AI Latency:** Shares the single-slot `AIAdmissionController`; fallback ensures non-blocking UX.
