# Phase 7 Design — Temporary AI Chat

**Document ID:** `docs/TEMPORARY_CHAT_DESIGN.md`  
**Task:** `P07-T01`  
**Status:** Design Approved for Phase 7 Implementation (`P07-T02+`)  
**Date:** `2026-12-07`

---

## 1. Objective
Provide an ephemeral, local-only AI chat mode where students can ask ad-hoc programming questions without persisting transcripts to SQLite, logs, backups, or permanent topic chat tables. Optionally, the student may explicitly request educational-insight extraction from the in-memory session and approve recording minimal structured signals via the existing `LearningEvent` contract.

---

## 2. Reuse vs. New Implementation

### Reused Infrastructure (Phase 5 & Phase 6)
- **LLM & Admission:** `LLMProvider` (`OllamaProvider`), `ai_admission` (`max_active=1`), `run_tutor_generation()` in `backend/app/services/tutor_orchestrator.py`.
- **Prompt & Response Validation:** `prompt_registry`, `parse_ai_task_response()`, `build_trusted_provenance()`, `attach_trusted_provenance()`, `AITaskResponse` / `AIProvenance`.
- **Context Assembly:** `assemble_ai_context()` in `backend/app/services/ai_context.py` (`StudentPreferenceContext`, optional `CurriculumContextRef`, `MAX_HISTORY_TURNS = 20`).
- **Diagnostics:** `log_ai_event()` in `backend/app/services/ai_diagnostics.py` (allowlisted operational fields only; never logs message bodies).
- **Learning Events:** `POST /api/learning-events` (`backend/app/api/learning_events.py`) for optional, user-approved signal recording.
- **Frontend:** `apiRequest`, `ApiError`, `StatusState`, `classifyTutorError`, `sortMessagesChronologically`, and `TutorPage` tab/workspace conventions.

### New Components Required (Phase 7)
- **Prompt Templates:** Versioned templates in `prompt_registry`:
  - `temp_chat_reply` (v1) — ephemeral conversational reply.
  - `temp_chat_extract_insights` (v1) — extracts candidate educational insights (topic/concept/skill signal) without returning raw transcript.
- **Stateless Backend Router & Schemas:** `backend/app/api/temp_chat.py` and `backend/app/schemas/temp_chat.py` under `/api/temp-chat/*` (zero DB writes for chat turns).
- **Frontend Ephemeral State & UI:** In-memory React state (cleared on page reload, route reset, or "Clear / End Temporary Chat" action) integrated as a clearly labeled **Temporary Chat** mode in `/tutor`, plus an explicit **Extract & Approve Insights** review modal/panel.

---

## 3. Lifecycle, Context Limits & Error Handling

1. **Session Lifecycle (Client-Owned):**
   - Temporary chat state (`messages: TempChatMessage[]`, optional `topic_slug`) lives **only in React component memory** (no `localStorage`, `sessionStorage`, IndexedDB, or SQLite).
   - Closing/reloading the tab or clicking **End / Clear Temporary Chat** immediately discards the transcript.
2. **Context Limits:**
   - The client sends at most the last `MAX_HISTORY_TURNS` (`20`) turns in the request payload, each bounded to `<= 2000` characters.
   - Backend validates `len(history) <= 20` and `len(message) <= 2000` via Pydantic (`422` on violation).
3. **Error Handling:**
   - Reuses `TutorOrchestrationError` mapping (`503` busy / runtime_unavailable / model_missing, `504` timeout, `409` cancelled, `502` malformed_response/provider_error) and frontend `classifyTutorError()`.
   - Failed turns are not appended to the in-memory thread; user input is preserved for retry.

---

## 4. Strict Non-Persistence Boundaries
- **Database:** Zero writes to `topic_conversations`, `topic_messages`, `topic_conversation_summaries`, `generated_lectures`, or any new table. No Alembic migration is needed for temporary chat transcripts.
- **Logs:** `log_ai_event()` must only record `event`, `status_code`, `template_id`, `template_version`, and `model` — **never** `message`, `history`, `prompt`, or `response` text.
- **Backups:** Because transcripts never enter SQLite or `generated_content_dir`, `backup_service.py` cannot capture them.
- **Browser Storage:** Never write temporary chat messages to `localStorage` or `sessionStorage`.

---

## 5. Optional Educational-Insight Extraction (User-Controlled)
- **Explicit Trigger Only:** Insight extraction runs **only** when the user clicks **Extract Learning Insights** (`POST /api/temp-chat/extract-insights`).
- **No Automatic Profile Updates:** Extracted insights are returned as candidate items for user review; they are **never** automatically written to `LearningEvent` or `LearningProfile`.
- **User Approval Flow:**
  1. Backend runs `temp_chat_extract_insights` v1 and returns structured candidate insights (e.g., `summary_text`, `structured_items`, `topic_slug`, `provenance`).
  2. Frontend displays each candidate insight with an explicit **Approve & Record** / **Dismiss** control.
  3. Only if the user clicks **Approve & Record** does the frontend call `POST /api/learning-events` with `event_type` (e.g., `explanation_requested` or `self_reported_understanding`), `source_module: "temp_chat"`, `topic_id`/`concept_id` (if applicable), and a minimal structured payload — **never** the temporary chat transcript.

---

## 6. API Contracts (`/api/temp-chat/*`)

1. **`POST /api/temp-chat/reply`**
   - **Request (`TempChatReplyRequest`):**
     - `topic_slug: str | None` (optional active topic context)
     - `message: str` (`min_length=1, max_length=2000`)
     - `history: list[TempChatTurn]` (`max_length=20`, each `{ role: "user" | "assistant", content: str (1..2000) }`)
   - **Response (`AITaskResponse`):** `summary_text` (assistant reply), `structured_items`, `provenance` (`AIProvenance`), `validation_status`.

2. **`POST /api/temp-chat/extract-insights`**
   - **Request (`TempChatExtractRequest`):**
     - `topic_slug: str | None`
     - `history: list[TempChatTurn]` (`min_length=1, max_length=20`)
   - **Response (`AITaskResponse`):** candidate insight items in `structured_items` + `summary_text` + `provenance`.

---

## 7. Planned Tests & Acceptance Criteria
- **Backend Tests:**
  - `POST /api/temp-chat/reply` returns valid `AITaskResponse` with trusted provenance and **0 rows** added to `topic_conversations` / `topic_messages` / `learning_events`.
  - `POST /api/temp-chat/extract-insights` returns candidate insights without persisting transcripts or auto-creating `LearningEvent` rows.
  - Diagnostic logs contain no transcript/message text.
  - Validation rejects `history > 20` or empty/oversized messages (`422`).
- **Frontend Tests:**
  - In-memory temporary chat state management, clear/reset behavior, duplicate-submission prevention, and explicit insight approval flow.
- **Acceptance Criteria:**
  - Temporary chat works end-to-end with local AI, leaves zero transcript footprint in SQLite/logs/backups/`localStorage`, and requires explicit user approval before recording any `LearningEvent`.
