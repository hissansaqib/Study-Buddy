# Cross-Language Learning — Architecture & Design

**Document ID:** `docs/CROSS_LANGUAGE_LEARNING_DESIGN.md`  
**Phase / Task:** Phase 13, Task 1 (`P13-T01`)  
**Status:** Design Baseline (Implementation Not Started)  
**Date:** `2026-12-07`  
**Starting Commit:** `7824784` (`P12-T05: Verify personal code library and close phase 12`)

---

## 1. Objective & Scope

Cross-Language Learning helps students understand how a single language-independent programming concept is expressed, constrained, and practiced across supported languages—starting with **Python 3.12 (`python`)** and **C++20 (`cpp`)**—while strictly preserving the separation between:

1. **Language-independent programming concepts** (`Concept`, e.g., `concept-variables-and-data-types`, `concept-control-flow`).
2. **Language-specific syntax, semantics, and implementation** (`Topic` with `language_id`, canonical `ContentItem`s, and side-by-side examples).
3. **Language-specific learner mastery and practical coding ability** (`ConceptMasteryRecord`, `SkillDimensionProfile`, and `RecurringMistakeRecord` keyed by `language_slug`).

### 1.1 MVP Scope (Phase 13)
- Concept selector listing active concepts with explicit mapping coverage indicators (`both_mapped`, `partial_mapping`, `unmapped`).
- Side-by-side **Python 3.12** and **C++20** comparison view for a selected concept:
  - Language-neutral concept summary.
  - Side-by-side language explanations and runnable-style code examples.
  - Structured syntax differences and semantic differences (e.g., typing, mutability, division, memory/lifetime).
  - Language-specific common mistakes per language.
  - Read-only learner mastery context badge per language (Python vs. C++ vs. conceptual, never merged).
- Profile-aware personalization using existing `LearningProfile`, `ConceptMasteryRecord`, `RecurringMistakeRecord`, and `StudentSettings`.
- Local AI generation via existing `OllamaProvider` + `ai_admission` (`max_active=1`) using the already-reserved `AITaskFamily = "cross_language_explanation"`, with **deterministic offline fallback** built from canonical curriculum content and curated concept templates when AI is unavailable, busy, or disabled.
- Optional one-click **"Try in Coding Lab"** handoff (reusing the in-memory `CodingLabHandoff` pattern from Phase 12) and entry links from `TopicsPage` and `TutorPage`.
- **No new database migration required for MVP** (stateless comparison endpoint reading existing curriculum, profile, and settings tables; optional read-only `LearningEvent` recording is not fabricated on passive view).

### 1.2 Deferred Enhancements (Post-MVP)
- Additional languages (e.g., Java 25 LTS) once Java curriculum and execution toolchain are added.
- Persisted user-saved comparison notes or bookmarked diffs.
- Interactive side-by-side dual-language live code execution / diff editor (Monaco diff evaluation per `ADR-007`).
- Cross-language translation quizzes / assessment items (belongs in Assessment Center).
- Automatic AI-generated curriculum mapping repairs.

---

## 2. Inspection of Existing Infrastructure & Identified Gaps

### 2.1 Inspected Components
| Area | Inspected Files | Existing Capability |
|---|---|---|
| Curriculum models | `backend/app/models/curriculum.py` | `Concept`, `Topic` (`language_id` nullable), `TopicConcept` (`N:M`), `Subtopic`, `LearningObjective`, `TopicPrerequisite`, `ContentItem`, `ContentVersion`, `TopicCompletion`. |
| Curriculum seed | `backend/app/services/curriculum_seed.py` | Seeds `cpp` and `python`, 7 topics, 3 concepts, `TopicConcept` links, and canonical `ContentItem`s. |
| Curriculum API | `backend/app/api/curriculum.py` | Read-only `/api/curriculum/{subjects,languages,topics,topics/{slug},progress}` + completion endpoint. No concept-list or comparison endpoint. |
| Learning Profile | `backend/app/models/learning_profile.py` | `ConceptMasteryRecord` (`UNIQUE(student_id, concept_id, language_slug)`), `SkillDimensionProfile`, `RecurringMistakeRecord`, `LearningProfile`. |
| AI Schemas & Prompts | `backend/app/schemas/ai.py`, `backend/app/services/prompt_templates.py`, `backend/app/services/ai_context.py` | `AITaskFamily` already includes `"cross_language_explanation"`. `LanguageSlug = Literal["cpp", "python"]`. `PromptTemplateRegistry` has 9 templates (none for cross-language yet). |
| AI Admission & Fallback | `backend/app/services/hint_service.py`, `backend/app/services/ai_admission.py` | `ai_admission` single-slot concurrency guard + `OllamaProvider` + deterministic fallback pattern. |
| Frontend Shell & Handoff | `frontend/src/routes.ts`, `frontend/src/App.tsx`, `backend/app/main.py` | History API routing (`APP_ROUTES`), in-memory `pendingLabHandoff` (`CodingLabHandoff`) to `CodingLabPage`. |

### 2.2 Identified Data & Infrastructure Gaps
1. **Incomplete Concept-to-Topic Mappings in Seeded Curriculum:**
   - `concept-variables-and-data-types` → mapped to **both** `cpp-variables-and-types` and `python-variables-and-types` (complete pair).
   - `concept-control-flow` → mapped to **both** `cpp-control-flow` and `python-control-flow` (complete pair).
   - `concept-manual-memory-management` → mapped **only** to `cpp-pointers-and-memory` (no Python equivalent topic; language-specific concept).
   - `python-list-comprehensions` and `problem-decomposition` have **no `TopicConcept` link**.
2. **Uneven Canonical `ContentItem` Coverage:**
   - `cpp-variables-and-types` has `syntax_reference`, `code_demonstration`, `common_mistake`, `question_item`, and `revision_asset`.
   - `python-variables-and-types` has only `syntax_reference`.
   - Neither `cpp-control-flow` nor `python-control-flow` has seeded canonical `ContentItem`s yet.
3. **No Concept Discovery Endpoint:** `/api/curriculum/*` does not expose a list of concepts with their mapped language topics.
4. **No Registered Cross-Language Prompt Template:** `prompt_registry` needs a versioned `cross_language_compare` (v1) template.
5. **No Frontend Route:** `APP_ROUTES` in `frontend/src/routes.ts` does not yet include `/cross-language`.

---

## 3. Concept & Curriculum Mapping Strategy

### 3.1 Mapping Resolution Rules
Given a `concept_slug` and two distinct target languages (`source_language`, `target_language` ∈ `{"python", "cpp"}`, defaulting to `python` vs `cpp`):
1. Look up active `Concept` by `slug`. Return `404 CONCEPT_NOT_FOUND` if missing or inactive.
2. Query `TopicConcept` joined with active `Topic` and `ProgrammingLanguage` to find mapped topics for `source_language` and `target_language`.
3. Classify `mapping_status`:
   - `complete`: Both languages have at least one mapped active `Topic`.
   - `partial`: Only one language has a mapped active `Topic` (e.g., `concept-manual-memory-management` has C++ only).
   - `unmapped`: Neither language has a mapped active `Topic`.
4. Gather published canonical `ContentItem`s (`content_role='canonical'`, `status='published'`, `source_type IN ('curated', 'imported', 'ai_reviewed')`) for:
   - The `concept_id` itself (language-neutral overview).
   - Each mapped `topic_id` (language-specific `syntax_reference`, `code_demonstration`, `common_mistake`).

### 3.2 Safe Fallback for Missing / Partial Mappings
- **Never fail or fabricate curriculum records** when a mapping is partial or canonical content items are missing.
- Surface `mapping_status` and `mapping_notes` explicitly in the API response and UI (e.g., *"No dedicated Python curriculum topic is mapped for Manual Memory Management; showing how Python handles memory automatically for comparison."*).
- For languages without canonical `ContentItem`s, fall back to:
  1. Topic `title` + `description` + `Subtopic` / `LearningObjective` titles from the DB, plus
  2. Curated deterministic fallback templates keyed by known `concept_slug` (`concept-variables-and-data-types`, `concept-control-flow`, `concept-manual-memory-management`), and
  3. A safe generic structured fallback for any future imported concept not in the curated table.

---

## 4. Profile-Aware Personalization & Mastery Separation

### 4.1 Strict Evidence & Mastery Separation Rules
- **Never merge Python and C++ mastery** into a single language-specific mastery score.
- **Never fabricate mastery** when a student has no evidence for a language (`mastery_state = "insufficient_evidence"`, `evidence_count = 0`).
- Read three distinct slices from `learning_profile` tables for the active student and selected `concept_id`:
  - `conceptual`: `ConceptMasteryRecord` where `language_slug IS NULL` (if present).
  - `python`: `ConceptMasteryRecord` where `language_slug == "python"` + active `RecurringMistakeRecord`s for `python` (limit 3).
  - `cpp`: `ConceptMasteryRecord` where `language_slug == "cpp"` + active `RecurringMistakeRecord`s for `cpp` (limit 3).
- Read `StudentSettings` (`preferred_language`, `preferred_explanation_style`, `preferred_difficulty`).

### 4.2 Personalization Behavior
- **Anchor Language Selection:** If the student has higher mastery/evidence in one language (e.g., `proficient` in `python`, `insufficient_evidence` in `cpp`), the comparison frames explanations by bridging from the stronger/familiar language to the target language, while still displaying both languages side by side.
- **Mistake-Aware Callouts:** If the student has unresolved `RecurringMistakeRecord`s for the concept in Python or C++, surface a targeted reminder in that language's common-mistakes section (bounded to concise mistake descriptions; no raw code/chat transcripts).
- **Explanation Style & Difficulty:** Honor `preferred_explanation_style` and `preferred_difficulty` from `StudentSettings` (overridable per request).
- **Cold-Start Safety:** When no profile or evidence exists, default cleanly to `StudentSettings.preferred_language` (or `python` vs `cpp`) with neutral beginner framing and explicit `"No evidence yet"` badges.

---

## 5. AI Generation, Prompt Schema, Validation & Fallback

### 5.1 Execution Flow
1. **Default / Fast Path (`use_ai: false`)** or **AI Path (`use_ai: true`)**:
   - Always assemble deterministic curriculum + profile context first.
   - If `use_ai: true`:
     - Acquire `ai_admission` slot (`max_active=1`). If busy (`AIAdmissionBusyError`), immediately fall back to deterministic output with `fallback_reason = "ai_busy"` (HTTP `200`, never crash).
     - Render `cross_language_compare` v1 prompt from `prompt_registry`.
     - Call `OllamaProvider` with bounded timeout (`settings.ai_timeout_seconds`, no cloud fallback, `MAX_GENERATION_RETRIES=0`).
     - Parse and strictly validate JSON output against `CrossLanguageAIOutput` Pydantic schema (`extra="forbid"`).
     - On timeout, Ollama offline, or validation failure: fall back to deterministic comparison with `source = "fallback"` and sanitized `fallback_reason` (`"ai_unavailable"`, `"ai_timeout"`, `"ai_invalid_output"`).
     - Attach trusted `AIProvenance` (`task_family="cross_language_explanation"`, `template_id="cross_language_compare"`, `template_version=1`, `model`, `provider="ollama"`, `generated_at`, `concept_slug`).
     - Log privacy-safe metadata via `log_ai_event()` (no raw student code or chat text).

### 5.2 Prompt Template (`cross_language_compare` v1)
- **Registry ID:** `cross_language_compare`, `version=1`.
- **Task Family:** `cross_language_explanation` (already in `schemas/ai.py`).
- **Variables:** `concept_title`, `concept_description`, `source_language`, `target_language`, `mapping_status`, `canonical_context`, `profile_context`, `difficulty`, `explanation_style`.
- **Guardrails:** Instructs the model to distinguish language-neutral concept vs. language-specific syntax/semantics, avoid inventing curriculum topics or mastery scores, and return strict JSON matching `CrossLanguageAIOutput`.

---

## 6. API Endpoints & Contracts

Router prefix: `/api/cross-language` (registered in `backend/app/main.py`).

### 6.1 `GET /api/cross-language/concepts`
Lists active concepts available for cross-language comparison, with mapping coverage and separated per-language mastery summaries for the active student.

**Response (`200 OK`):**
```json
{
  "concepts": [
    {
      "id": "uuid",
      "slug": "concept-variables-and-data-types",
      "title": "Variables and Data Types",
      "description": "Named storage and value representations.",
      "mapping_status": "complete",
      "mapped_topics": {
        "python": { "slug": "python-variables-and-types", "title": "Variables & Types (Python)" },
        "cpp": { "slug": "cpp-variables-and-types", "title": "Variables & Types (C++)" }
      },
      "mastery_by_language": {
        "conceptual": { "mastery_state": "insufficient_evidence", "evidence_count": 0 },
        "python": { "mastery_state": "developing", "evidence_count": 3 },
        "cpp": { "mastery_state": "insufficient_evidence", "evidence_count": 0 }
      }
    }
  ]
}
```

### 6.2 `POST /api/cross-language/compare`
Generates a structured side-by-side comparison for a concept across two supported languages.

**Request (`CrossLanguageCompareRequest`, `extra="forbid"`):**
```json
{
  "concept_slug": "concept-variables-and-data-types",
  "source_language": "python",
  "target_language": "cpp",
  "use_ai": true,
  "difficulty": null,
  "explanation_style": null
}
```
Validation rules:
- `source_language` and `target_language` ∈ `{"python", "cpp"}` and `source_language != target_language` (otherwise `422`).
- `concept_slug` must match an active `Concept` (otherwise `404 CONCEPT_NOT_FOUND`).

**Response (`CrossLanguageCompareResponse`, `200 OK`):**
```json
{
  "concept": { "slug": "concept-variables-and-data-types", "title": "Variables and Data Types", "description": "..." },
  "source_language": "python",
  "target_language": "cpp",
  "mapping_status": "complete",
  "mapping_notes": null,
  "generation_source": "ai",
  "fallback_reason": null,
  "provenance": { "task_family": "cross_language_explanation", "template_id": "cross_language_compare", "template_version": 1, "model": "qwen2.5-coder:7b", "provider": "ollama", "generated_at": "..." },
  "personalization": {
    "anchor_language": "python",
    "mastery_by_language": {
      "conceptual": { "mastery_state": "insufficient_evidence", "mastery_score": 0.0, "evidence_count": 0 },
      "python": { "mastery_state": "developing", "mastery_score": 0.55, "evidence_count": 3 },
      "cpp": { "mastery_state": "insufficient_evidence", "mastery_score": 0.0, "evidence_count": 0 }
    },
    "personalization_note": "Tailored using your Python familiarity to introduce C++ static typing."
  },
  "neutral_overview": "A variable binds a name to a value...",
  "languages": {
    "python": {
      "language_slug": "python",
      "topic_slug": "python-variables-and-types",
      "topic_title": "Variables & Types (Python)",
      "explanation": "...",
      "code_example": "x = 5\npi: float = 3.14",
      "example_notes": "...",
      "common_mistakes": [{ "title": "...", "mistake": "...", "correction": "..." }]
    },
    "cpp": {
      "language_slug": "cpp",
      "topic_slug": "cpp-variables-and-types",
      "topic_title": "Variables & Types (C++)",
      "explanation": "...",
      "code_example": "int x = 5;\nconst double pi = 3.14;",
      "example_notes": "...",
      "common_mistakes": [{ "title": "Reading Uninitialized Local Variables", "mistake": "int x; std::cout << x;", "correction": "int x = 0;" }]
    }
  },
  "syntax_differences": [{ "aspect": "Type Declaration", "python": "Dynamic (optional type hints)", "cpp": "Explicit static type or auto" }],
  "semantic_differences": [{ "aspect": "Integer Division", "python": "5 / 2 yields 2.5 (float); use // for floor division", "cpp": "5 / 2 yields 2 (int truncation)" }]
}
```

---

## 7. Frontend Integration & User Workflows

1. **Navigation Route:** Add `/cross-language` ("Cross-Language") to `APP_ROUTES` in `frontend/src/routes.ts` and render `CrossLanguagePage.tsx` in `frontend/src/App.tsx`.
2. **Primary Workflow:**
   - User opens `/cross-language` → fetches `GET /api/cross-language/concepts`.
   - Selects a concept (with mapping status badge: `Python + C++` or `Partial mapping`), chooses comparison direction (`Python → C++` or `C++ → Python`), and toggles **Instant (Curriculum)** vs. **AI-Enhanced** comparison.
   - Views:
     - **Concept Overview** (language-neutral) + **Personalization Banner** showing separate Python and C++ mastery badges.
     - **Side-by-Side Language Cards** (Python 3.12 left, C++20 right): explanation, syntax-highlighted/monospace code example, example notes, common mistakes, and a **"Try in Coding Lab"** button.
     - **Syntax Differences** and **Semantic Differences** comparison tables.
     - Clear **AI / Deterministic Fallback** provenance badge.
3. **Cross-Module Entry Points:**
   - **Try in Coding Lab:** Reuses `App.tsx`'s in-memory `pendingLabHandoff` (`CodingLabHandoff`) to pre-load the Python or C++ example into `CodingLabPage.tsx` (with unsaved-code confirmation, zero `localStorage`/`sessionStorage` persistence).
   - **From Topics / Tutor:** When viewing a topic linked to a `Concept`, show a lightweight `"Compare Python vs C++"` link that navigates to `/cross-language` with that concept pre-selected.

---

## 8. Privacy, Validation & Error Handling

- **No Cloud Fallback:** All AI generation runs strictly through local `OllamaProvider`.
- **Strict Input/Output Validation:** `ConfigDict(extra="forbid")` on all request and AI output schemas; reject identical `source_language == target_language` (`422`); reject unknown concepts (`404`).
- **Active-Student Scoping:** Profile context is always scoped to `get_local_student(db)`; never leaks another student's mastery or mistakes.
- **No Sensitive Logging:** `log_ai_event()` records only template ID, version, model, duration, and status—never raw prompts or student data.
- **Graceful Degradation:** Backend offline → `StatusState` error with retry; Ollama offline/busy/invalid JSON → HTTP `200` deterministic fallback with clear UI badge.

---

## 9. Testing & Acceptance Criteria

- **Backend Unit & API Tests:**
  - `GET /api/cross-language/concepts` returns all active concepts with accurate `mapping_status` (`complete`, `partial`, `unmapped`) and separated `python`/`cpp`/`conceptual` mastery (never merged, never fabricated).
  - `POST /api/cross-language/compare` validates `source_language != target_language`, returns `404` for unknown concepts, handles partial mappings safely without crashing, produces deterministic fallback when `use_ai=false` or when mocked `OllamaProvider` fails/times out/returns invalid JSON or when `ai_admission` is busy, and returns validated AI output with trusted `AIProvenance` when mocked `OllamaProvider` succeeds.
- **Frontend Unit & Build Tests:**
  - Typed client tests for `fetchCrossLanguageConcepts` and `compareCrossLanguageConcept` in `frontend/src/shell.test.ts`.
  - Route matching for `/cross-language`.
  - `npm test` and `npm run build` (`tsc -b && vite build`) pass cleanly.

---

## 10. Phase 13 Task Breakdown

| Task ID | Title | Dependencies | Acceptance Criteria |
|---|---|---|---|
| `P13-T01` | Inspect and design Cross-Language Learning | `P12-T05` | `docs/CROSS_LANGUAGE_LEARNING_DESIGN.md` created; `FEATURE_STATUS.md` and `IMPLEMENTATION_LOG.md` updated. *(Current task)* |
| `P13-T02` | Register `cross_language_compare` prompt & implement comparison service | `P13-T01` | `cross_language_compare` v1 registered in `prompt_templates.py`; `schemas/cross_language.py` and `services/cross_language_service.py` implemented with mapping resolution, separated profile context, `ai_admission` + `OllamaProvider`, and deterministic fallback; focused unit tests pass. |
| `P13-T03` | Implement Cross-Language Learning backend API | `P13-T02` | `backend/app/api/cross_language.py` (`GET /api/cross-language/concepts`, `POST /api/cross-language/compare`) registered in `main.py`; API integration tests covering complete/partial mappings, mastery separation, AI success, and fallback pass. |
| `P13-T04` | Implement Cross-Language Learning frontend & Coding Lab handoff | `P13-T03` | `/cross-language` route, `CrossLanguagePage.tsx` (side-by-side Python/C++ view, syntax/semantic tables, mastery badges, AI/fallback indicator, "Try in Coding Lab" handoff), typed client functions, and `shell.test.ts` tests + `vite build` pass. |
| `P13-T05` | Final Cross-Language Learning verification & Phase 13 exit gate | `P13-T04` | Full backend test suite, frontend unit tests, and production build pass; privacy, mastery separation, and fallback behavior verified; Phase 13 closed. |
