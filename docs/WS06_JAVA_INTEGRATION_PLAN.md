# WS-06-T01 — Java Integration Plan

**Document ID:** `docs/WS06_JAVA_INTEGRATION_PLAN.md`  
**Task:** `WS-06-T01` — Sandbox Infrastructure Assessment and Java Integration Plan  
**Starting Commit:** `2928360`  
**Date:** `2026-12-08`  
**Status:** **Planning Complete — No Code, Migration, or System Changes Implemented**

---

## 1. Executive Summary & Scope

This plan defines how to add **Java 25 LTS** (`eclipse-temurin:25-jdk` container runtime, `ADR-006`) across Study Buddy's execution sandbox, curriculum, practical challenges, learning profile, cross-language comparison, analytics, and frontend workspace **without disrupting existing Python 3.12 and C++20 workflows**.

- **In Scope (Future `WS-06-T04`–`WS-06-T06`):** Java 25 language support across backend models/schemas/services, `ContainerExecutionAdapter`, curated curriculum/challenges, and React/CodeMirror 6 UI.
- **Out of Scope / Deferred:** AI Code Analyzer remains deferred; no implementation, migrations, or package installs are performed in `WS-06-T01`.

---

## 2. Current Language Architecture Audit

Codebase inspection at commit `2928360` shows that `python` and `cpp` are currently enforced via database `CHECK` constraints, Pydantic `Literal` types, service conditionals, and frontend union types:

### 2.1 Backend Database Models
- **Tables with `('python', 'cpp')` `CHECK` Constraints (5 constraints across 4 tables — migration required):**
  1. `code_library_entries` (`backend/app/models/code_library.py`): `ck_code_library_language_slug` (`language_slug IN ('python', 'cpp')`)
  2. `topic_conversations` (`backend/app/models/ai_tutor.py`): `ck_topic_conversations_language_slug` (`language_slug IS NULL OR language_slug IN ('python', 'cpp')`)
  3. `generated_lectures` (`backend/app/models/ai_tutor.py`): `ck_generated_lectures_language_slug` (`language_slug IS NULL OR language_slug IN ('python', 'cpp')`)
  4. `assessment_sessions` (`backend/app/models/assessment.py`): `ck_assessment_sessions_language_slug` (`language_slug IS NULL OR language_slug IN ('python', 'cpp')`)
  5. `assessment_items` (`backend/app/models/assessment.py`): `ck_assessment_items_language_slug` (`language_slug IS NULL OR language_slug IN ('python', 'cpp')`)
- **Tables Already Language-Agnostic (no schema change needed):**
  `programming_languages`, `topics`, `learning_events`, `derived_evidence`, `concept_mastery_records`, `skill_dimension_profiles`, `recurring_mistake_records`, `student_settings` (`preferred_language` is `String(16)` with no `CHECK` constraint).

### 2.2 Backend Schemas, Services & APIs
- **13 Pydantic schema modules** constrain `Literal["python", "cpp"]` (or `"conceptual"`): `ai.py`, `analytics.py`, `assessment.py`, `challenge.py`, `code_library.py`, `coding_lab.py`, `cross_language.py`, `hint.py`, `personalized_revision.py`, `revision.py`, `student.py`, `temp_chat.py`, `tutor.py`.
- **11 backend service/API modules** branch on `"python"` / `"cpp"`: `execution_adapter.py`, `practical_challenge_service.py`, `curriculum_seed.py`, `cross_language_service.py`, `cross_language_transfer.py`, `ai_context.py`, `topic_detection.py`, `analytics_service.py`, `revision_service.py`, `personalized_revision_service.py`, `assessment_service.py`, `tutor_persistence.py`, plus `api/tutor.py` and `api/revision.py`.

### 2.3 Frontend (`frontend/src/`)
- **27 files** reference `"python"` / `"cpp"` unions, labels, or options:
  - Core state/helpers: `workspaceState.ts`, `App.tsx`, `api/client.ts`, `analyticsHelpers.ts`, `openTopicHelpers.ts`, `revisionHelpers.ts`, `todayFocus.ts`, `workspaceLeftHelpers.ts`
  - Components: `CodeMirrorEditor.tsx`, `CodingLabPage.tsx`, `WorkspaceCodingDrawer.tsx`, `WorkspaceTopBar.tsx`, `WorkspaceLeftNav.tsx`, `WorkspaceHomeView.tsx`, `WorkspaceRightPanel.tsx`, `WorkspaceShell.tsx`, `TopicsPage.tsx`, `TutorPage.tsx`, `AssessmentsPage.tsx`, `CodeLibraryPage.tsx`, `CrossLanguagePage.tsx`, `ProfilePage.tsx`, `RevisionPage.tsx`, `SettingsPage.tsx`, `AnalyticsPage.tsx`, `HintPanel.tsx`
  - Dependencies (`frontend/package.json`): Currently bundles `@codemirror/lang-python` and `@codemirror/lang-cpp`; `@codemirror/lang-java` is not yet installed.

---

## 3. Java Language Configuration & Compiler/Runtime Integration

### 3.1 Language Registry & Entry-Point Convention
- **Curriculum Seed:** Add `ProgrammingLanguage(slug="java", name="Java 25", sort_order=3)` in `backend/app/services/curriculum_seed.py`.
- **Single-File Entry Point:** Standardize student Java submissions on `Main.java` containing `public class Main` with `public static void main(String[] args)`. (Keep `Main.java` fixed for Coding Lab and Practical Challenges so `javac` + `java Main` works deterministically without fragile regex class-name extraction.)

### 3.2 `ContainerExecutionAdapter` Integration
- **Validation:** Update `validate_execution_request()` to accept `"java"` alongside `"python"` and `"cpp"`.
- **Image:** `eclipse-temurin:25-jdk` (digest-pinned in `backend/app/config.py`).
- **Two-Stage Execution (Compile Once, Run Bounded):**
  1. **Compile Stage (`compile_timeout = 15.0s`):**
     Write source to `<ephemeral_workspace>/Main.java`. Compile into a temporary build directory (or `/tmp/classes` in a compiled-artifact volume):
     `javac -J-Xmx256m -J-XX:ActiveProcessorCount=1 -J-XX:+UseSerialGC -d /tmp/classes /workspace/Main.java`
     Non-zero exit returns `ExecutionResult(status="compile_error", ...)`.
  2. **Run Stage (`run_timeout = 6.0s`):**
     Execute in a hardened container (`--network=none`, `--read-only`, `--cap-drop=ALL`, `--security-opt=no-new-privileges:true`, `--user=65534:65534`, `--memory=384m`, `--memory-swap=384m`, `--cpus=1.0`, `--pids-limit=128`, `--tmpfs /tmp:rw,noexec,nosuid,size=64m`):
     `java -Xmx192m -Xms32m -XX:ActiveProcessorCount=1 -XX:+UseSerialGC -XX:MaxMetaspaceSize=64m -Djava.io.tmpdir=/tmp -cp /tmp/classes Main`
     Non-zero exit returns `ExecutionResult(status="runtime_error", ...)`.
- **Sandbox Status:** `check_status()` reports `"java"` in `supported_languages` only when the runtime is healthy **and** the pinned `eclipse-temurin:25-jdk` digest is cached locally.

---

## 4. Java Challenge Execution & Grading

### 4.1 Curated Java Curriculum & Challenges
Extend `backend/app/services/curriculum_seed.py` (preserving existing Python/C++ slugs and IDs):
- **Java Topics:** Seed 3–4 foundational Java topics linked to existing shared concepts (`concept-variables-and-data-types`, `concept-control-flow`, `concept-functions-and-decomposition`, `concept-arrays-and-collections`), e.g.:
  - `java-variables-types` (primitive types, `String`, `final`)
  - `java-control-flow` (`if`/`else`, `switch`, `for`/`while`)
  - `java-methods` (static methods, parameter passing, return types)
  - `java-arrays-arraylist` (arrays & `ArrayList`)
- **Curated Questions & Challenges:**
  - Seed curated Java MCQs and Output Prediction items for Assessment Center (`WS-04` parity).
  - Seed **2–3 curated Java Practical Challenges** (`question_kind="practical"`), each with **2 visible + 2 hidden test cases** and `Main.java` starter code using `Scanner(System.in)`.

### 4.2 Grading & Security Preservation
- **Single-Compile Multi-Test Execution:** `practical_challenge_service.py` compiles `Main.java` **once** per submission, then executes each visible and hidden test case in a fresh ephemeral `--network=none` container with bounded `stdin`.
- **Error Classification:** `compile_error` maps to `error_category="syntax"`; `runtime_error` / `timeout` maps to `"runtime"`; stdout mismatch (`_normalize_stdout`) maps to `"logic"`.
- **Fail-Closed & Privacy:** When sandbox is unavailable, `submit_challenge_solution()` records `draft_unexecuted` with zero passing mastery. Hidden test inputs/outputs remain strictly backend-only.

---

## 5. Starter Code & CodeMirror 6 Integration

1. **Offline Package (`frontend/package.json`):** Add `@codemirror/lang-java` (`^6.x`) via `npm install` so Vite bundles all grammar assets locally (`NFR-005`, zero CDN calls).
2. **`CodeMirrorEditor.tsx`:**
   - Widen `language` prop to `"python" | "cpp" | "java"`.
   - Select `java()` from `@codemirror/lang-java` when `language === "java"`.
   - Update `aria-label` to `"Java code editor"` for accessibility (`UX-001`).
3. **`workspaceState.ts`:**
   - Widen `CodingLanguage = "python" | "cpp" | "java"` and `WorkspaceLanguage = "python" | "cpp" | "java" | "language-neutral"`.
   - Add `CODING_STARTER_CODE.java`:
     ```java
     public class Main {
         public static void main(String[] args) {
             System.out.println("Hello, Study Buddy!");
         }
     }
     ```
   - Maintain independent `codingBuffers.java` alongside `python` and `cpp` so switching languages never overwrites unsaved student buffers.
   - Update `normalizeWorkspaceLanguage()` and `SET_LANGUAGE` reducer logic to support `"java"`.

---

## 6. Language-Specific Evidence & Mastery Separation

Study Buddy's derivation engine (`backend/app/services/learning_profile_derivation.py`) already separates mastery by `language_slug`:
- `LANGUAGE_NEUTRAL_DIMENSIONS` (`conceptual_understanding`, `problem_solving`) store `language_slug=None`.
- Language-specific dimensions (`syntax_knowledge`, `code_tracing`, `code_construction`, `code_execution`, `debugging_correction`, `independent_performance`) preserve `event.language_slug` (`"python"`, `"cpp"`, or `"java"`).
- `ConceptMasteryRecord`, `SkillDimensionProfile`, and `RecurringMistakeRecord` all include `language_slug` in their unique keys (`uq_concept_mastery_student_concept_lang`, `uq_skill_dim_student_dim_lang`, `uq_recurring_mistake_student_key_lang`).

**Required Service Updates for Full Separation:**
- `analytics_service.py`: Add `"java"` to `SUPPORTED_SCOPES = ("conceptual", "python", "cpp", "java")` and `_lang_to_scope()`.
- `revision_service.py` & `personalized_revision_service.py`: Support `"java"` catalog/queue scoping and separate Java mastery summaries alongside conceptual, Python, and C++.

---

## 7. Cross-Language Mappings & Pairwise Transfer

Currently, `cross_language_service.py`, `cross_language_transfer.py`, and `ai_context.py` assume a binary toggle (`other_lang = "cpp" if lang == "python" else "python"`).

- **Pairwise 3-Language Support (`python` ↔ `cpp` ↔ `java`):**
  - Keep `GET /api/cross-language/concepts` returning per-language mapping status and mastery for all active languages (`python`, `cpp`, `java`).
  - Extend `POST /api/cross-language/compare` to accept `source_language: LanguageSlug` and `target_language: LanguageSlug` (defaulting to `"python"` and `"cpp"` for backward compatibility; rejecting `source_language == target_language` with `422`).
  - Update `cross_language_transfer.py` (`GET /api/cross-language/transfer?target_language=...`) and `ai_context.py` to evaluate **both** other languages (e.g., for `target_language="java"`, check strong mastery in `python` and `cpp` to surface relevant transfer notes).
  - Add curated Java comparison fallbacks in `_CURATED_FALLBACKS` (`cross_language_service.py`) for shared concepts (`concept-variables-and-data-types`, `concept-control-flow`, `concept-functions-and-decomposition`, `concept-arrays-and-collections`).
- **Topic Detection (`topic_detection.py`):** Add `_JAVA_MARKERS` (`"java"`, `"public class"`, `"system.out"`, `"arraylist"`, `"scanner"`, `"jvm"`, `"javac"`, `"static void main"`) to `infer_language_slug()`.

---

## 8. Required Migrations, APIs, Frontend Changes & Test Plan

### 8.1 Database Migration (`0012_java_language_support.py`)
- Use `op.batch_alter_table(..., recreate="always")` to widen the 5 `CHECK` constraints (`code_library_entries`, `topic_conversations`, `generated_lectures`, `assessment_sessions`, `assessment_items`) from `('python', 'cpp')` to `('python', 'cpp', 'java')`.
- Implement a **fail-closed `downgrade()`** that queries all 5 tables for `language_slug = 'java'` and raises `RuntimeError` with exact row counts if any `'java'` rows exist before restoring the narrower constraints.

### 8.2 API & Schema Updates
- Define a shared `LanguageSlug = Literal["python", "cpp", "java"]` (or centralized constant) and update the 13 schema modules and `api/tutor.py` / `api/revision.py` query filters.
- Preserve strict `extra="forbid"` validation and backward compatibility for existing `"python"` / `"cpp"` requests.

### 8.3 Frontend Updates
- Update `api/client.ts` types (`LanguageSlug`, `CodingLanguage`, `WorkspaceLanguage`, `MasteryScope`).
- Add `Java 25` option to language selectors in `WorkspaceTopBar.tsx`, `WorkspaceLeftNav.tsx`, `CodingLabPage.tsx`, `WorkspaceCodingDrawer.tsx`, `AssessmentsPage.tsx`, `CodeLibraryPage.tsx`, `CrossLanguagePage.tsx`, `ProfilePage.tsx`, `RevisionPage.tsx`, `AnalyticsPage.tsx`, and `SettingsPage.tsx`.
- Update helper formatters (`analyticsHelpers.ts`, `revisionHelpers.ts`, `openTopicHelpers.ts`, `todayFocus.ts`, `workspaceLeftHelpers.ts`, `TopicsPage.tsx`, `TutorPage.tsx`, `WorkspaceHomeView.tsx`, `WorkspaceRightPanel.tsx`).

### 8.4 Verification & Test Plan
1. **Migration Tests (`test_db_lifecycle.py`):** Verify `0011 -> 0012` upgrade, `0012 -> 0011` downgrade when clean, and fail-closed `RuntimeError` when `'java'` rows exist.
2. **Execution Adapter Tests (`test_execution_adapter.py` + live Podman smoke):** Mocked + live container tests for Java `compile_error`, `runtime_error`, `timeout`, `passed`, `--network=none`, `--read-only`, `--cap-drop=ALL`, non-root `65534:65534`, and `rm -f` cleanup.
3. **Challenge & Mastery Tests:** Verify Java practical challenges (visible + hidden non-exposure, single-compile multi-test, `draft_unexecuted` fail-closed), and verify Java `ConceptMasteryRecord` / `SkillDimensionProfile` isolation from Python/C++.
4. **Cross-Language & Analytics Tests:** Verify pairwise Python↔Java and C++↔Java comparison/transfer and 4-scope (`conceptual`, `python`, `cpp`, `java`) analytics/revision filtering.
5. **Frontend Tests & Browser E2E:** Expand `frontend/src/shell.test.ts`, run `tsc -b && vite build` (confirming zero external CDN calls), and run live Chrome verification across `/coding-lab`, `/assessments`, `/cross-language`, `/analytics`, `/code-library`, and `/settings`.

---

## 9. Recommended Implementation Sequence, Scope, Blockers & Risks

| Task | Scope | Estimated Effort | Dependencies & Blockers |
|---|---|---|---|
| `WS-06-T02` | Install WSL2 + `.wslconfig` + Podman on `D:`, pull & digest-pin Python/GCC/Temurin images, smoke test flags. | Small–Medium | **Requires owner approval**; blocked on `AMB-001` VT-x verification. |
| `WS-06-T03` | Harden `ContainerExecutionAdapter` (8 gaps), externalize config, verify live Python & C++20 execution + RAM with Ollama. | Medium | Depends on `WS-06-T02`. |
| `WS-06-T04` | Migration `0012`, Java execution adapter, Java seed/challenges, 3-language schemas/services/tests. | Medium–Large | Depends on `WS-06-T03`. |
| `WS-06-T05` | `@codemirror/lang-java`, `CodeMirrorEditor`, `workspaceState`, and 27-file frontend Java parity + unit tests. | Medium | Can parallel `WS-06-T04` API contracts. |
| `WS-06-T06` | Full regression, live Podman execution (Py/C++/Java), live Chrome E2E, privacy & DB audit, WS-06 Exit Gate. | Medium | Depends on `WS-06-T04` + `WS-06-T05`. |

**Key Risks:**
- **JVM Memory Overhead inside Container:** Mitigated by `-Xmx192m`, `-XX:+UseSerialGC`, `--pids-limit=128`, `--memory=384m`, and sequential `Semaphore(1)` execution.
- **Pairwise Cross-Language Regression:** Mitigated by keeping `"python"` ↔ `"cpp"` defaults intact and testing all 3 pairs.
- **Unrelated Scope Creep:** AI Code Analyzer remains explicitly deferred until post-`WS-06`.


---

## 10. Implementation Status (`WS-06-T03` Complete — `2026-12-08`)
- **Status:** Implemented & Verified (`0012_java_language_support`, `ContainerExecutionAdapter`, Java 25 curriculum/challenges, 3-language pairwise cross-language/analytics/revision/profile isolation, `@codemirror/lang-java`, and unified workspace UI).
- **Verified Checks:** `216` backend tests (`1` skipped), `54/54` frontend tests, `tsc -b && vite build` (`94` modules), live Podman execution across Python/C++20/Java 25, and live Chrome E2E verification. AI Code Analyzer remains deferred.
