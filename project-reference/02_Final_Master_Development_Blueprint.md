# Study Buddy — Final Master Development Blueprint

**Project:** Study Buddy — An AI-Powered Personalized Programming Learning Companion  
**Document status:** Final planning baseline; implementation has not started under this blueprint.  
**Supersedes:** The earlier *Study Buddy — Master Implementation Roadmap*.  
**Scope authority:** The original Study Buddy Project Proposal, including all 17 consolidated modules and the detailed functional requirements in Sections 1–10.  
**Implementation model:** 21 dependency-ordered phases (Phase 0 through Phase 20), decomposed into small, individually verified tasks.

> **Engineering principle:** One small task at a time. One implementation at a time. One verified result at a time.

This document is the authoritative development plan. It defines intended behavior and dependencies. It does not claim that any feature has already been implemented. The actual repository and verified test results will remain the source of truth for implementation status.

---

# 1. Executive architectural decision

The existing roadmap had the right overall philosophy: establish foundations, build modules incrementally, gather learning evidence, and only then activate advanced personalization. That philosophy is retained.

The previous roadmap is **not** adopted unchanged. This final version makes the following material corrections:

1. **Educational content management is made a first-class foundation.** Curriculum topics, language variants, canonical learning content, generated lectures, question items, content versions, validation state and generation provenance must be represented explicitly.
2. **The learning profile becomes multidimensional.** The system must distinguish concept understanding, question recognition, output prediction, tracing, syntax, code construction, debugging and code comprehension where relevant. Theory-versus-practice alone is not sufficiently expressive.
3. **The learning-event contract is strengthened.** Attempts and interaction evidence need stable identities, timestamps, source/context links, schema versions, provenance and idempotent recording. Durable attempt facts must not be mixed indiscriminately with derived mastery projections.
4. **The code-execution boundary moves ahead of the complete Assessment Center.** The previous order risked requiring code validation and expected-output generation before a safe runner existed. A dedicated execution foundation is now Phase 8; the complete Assessment Center becomes Phase 9; the Coding Lab UI is built later in Phase 11 on the same execution service.
5. **Local AI reliability is specified as an engineering responsibility.** Model selection must be benchmarked on the actual target machine; responses must be validated; requests need timeouts, cancellation, bounded retries, useful failure states and a no-cloud-fallback rule.
6. **Temporary chat privacy becomes testable.** Raw temporary transcripts must not be written to permanent chat storage, logs or analytics. Only minimal, separately structured educational signals may be retained, with transparent user control.
7. **Database integrity and recovery receive stronger requirements.** Migrations, transactions, constraints, backup/restore and corruption handling are explicit acceptance criteria rather than informal implementation details.
8. **Every phase has a more concrete task sequence and exit gate.** A screen or a successful demo is not enough; functionality, persistence, failure behavior and integration must be verified where applicable.

No original proposal feature is removed. The sequence is changed only where it resolves a real dependency or reliability problem.

# 2. Project vision and non-negotiable constraints

Study Buddy is a locally hosted, AI-powered programming learning environment for computer science students. It combines structured concept learning, personalized AI assistance, interactive assessment, code execution and analysis, revision, learning analytics and adaptive recommendations in one application.

Its defining innovation is the **shared personalization ecosystem**: meaningful learning interactions across all modules contribute evidence to a cumulative student profile, and that profile influences later explanations, exercises, assessments, revision and recommendations.

The following constraints apply throughout development:

- **Local-first:** Core application data, permanent chats, learning history, code and preferences reside on the student's computer.
- **Local AI:** A locally running LLM is the primary AI engine. The application must not silently fall back to an external AI API. After installation and required model/tool downloads, supported core workflows should work without an internet connection.
- **Languages:** C++ and Python are required. Java is the preferred third language and remains part of the complete planned application.
- **Concept transfer:** Language-neutral conceptual understanding must be distinguishable from language-specific syntax and implementation ability.
- **Persistent learning profile:** The student profile is cumulative and survives sessions.
- **Two chat modes:** Permanent topic chats retain their history. Temporary chat transcripts do not become permanent records; separately approved educational insights may update the permanent profile.
- **One connected system:** Modules must use shared curriculum, persistence, learning-event and profile services rather than creating isolated copies of student data.
- **Educational integrity:** The LLM may generate explanations and assist with evaluation, but deterministic checks should be used when they are more reliable. The LLM must not be the sole authority for mastery.
- **Safe code execution:** Student code must not run unrestricted inside the main application/backend process. Execution requires an explicitly designed and tested isolation boundary.
- **Full proposal coverage:** Features are staged, not silently dropped to simplify development.
- **Future deployment readiness:** The local-first design should not hardwire business logic to one machine or one storage implementation, but cloud deployment, multi-tenant infrastructure and distributed services are not initial requirements.

# 3. Target architecture and domain boundaries

## 3.1 Recommended architectural shape

Use a **modular monolith** for the primary application initially:

```text
Study Buddy UI
    |
    | Local application API
    v
Application / Backend Layer
    |
    +-- Curriculum & Content Service
    +-- Topic Learning / Lecture Service
    +-- Chat Session Service
    +-- Assessment & Question Bank Service
    +-- Hint Service
    +-- Code Workspace Service
    +-- Code Execution Adapter
    +-- AI Code Analysis Service
    +-- Personal Code Library Service
    +-- Learning Activity / Attempt Service
    +-- Learning Profile / Analytics Service
    +-- Personalization / Recommendation Service
    +-- Revision Service
    +-- Settings / Preferences Service
    |
    +-- Local Database + Local File Storage
    |
    +-- Local LLM Adapter --> Local LLM Runtime
    |
    +-- Isolated Code Worker --> C++ / Python / Java toolchains
```

The service names describe responsibilities, not a requirement to create a separate process or deployable service for every item. Keep boundaries clear without overengineering the local MVP.

The UI must not call the LLM runtime, database or compiler directly. It should use application/backend operations. Domain rules should not be duplicated in page components.

## 3.2 Core domain entities

The eventual data model should account for the following concepts. Exact table names and fields are technical decisions to make and document during Phase 0; this is the required conceptual model, not a prescribed SQL schema.

- **Student Profile:** The single local student's identity/profile and preferences for the local MVP.
- **Programming Language:** C++, Python and Java, with supported toolchain metadata.
- **Subject / Topic / Subtopic:** The navigable curriculum hierarchy.
- **Concept:** A language-neutral programming idea that can have multiple language-specific implementations.
- **Topic-Language Mapping:** The relationship between a curriculum topic and the underlying shared concept.
- **Learning Objective / Prerequisite:** What a student should learn and what concepts are recommended beforehand.
- **Learning Content:** Canonical topic material, examples, syntax references and curated exercise content.
- **Generated Content Version:** An AI-generated lecture, summary, question or revision artifact with topic, language, prompt/model provenance and validation state.
- **Chat Session / Message:** Permanent topic conversation records, kept separate from ephemeral temporary-chat state.
- **Question / Assessment Definition:** Versioned question content, language, concept mapping, difficulty, expected answer or rubric and evaluation strategy.
- **Assessment Attempt / Answer:** The student's actual response and the result of evaluating it.
- **Code Workspace / Code File / Code Run:** Working files, submitted source, execution result and diagnostics, with suitable file/version relationships.
- **Hint Request:** Exercise/attempt-specific progressive assistance and requested level.
- **Learning Event / Evidence Record:** A normalized record of an educational interaction and its provenance.
- **Mistake Pattern:** A classified recurring error supported by one or more attempts.
- **Learning Profile Projection:** Derived concept/language/skill evidence and mastery state; rebuildable from underlying records where practical.
- **Recommendation:** A suggested learning action with a reason, evidence basis and status.
- **Revision Session:** The revision mode, selected targets, generated/selected material and resulting attempts.
- **Application Setting:** Theme, learning preferences, local model configuration and other local preferences.

A single generic JSON blob must not become the entire data model. Use structured fields and relational constraints for core relationships; use flexible metadata only for genuinely variable details.

## 3.3 Conceptual mastery versus language-specific implementation

The data model must separate:

1. **Language-neutral concept understanding:** For example, the purpose and logic of loops.
2. **Language-specific knowledge:** How loops are expressed and behave in C++, Python or Java.
3. **Skill dimensions:** What the student can actually do with the concept.

A student may understand the loop concept but have weak Python syntax knowledge. That should not erase their C++ loop competence or force them to repeat the entire conceptual lecture when switching languages.

Use a shared concept identity with links to each language's topic, syntax, examples, exercises, behavior differences and common mistakes.

Prerequisite relationships should be validated so accidental cycles or invalid references are caught. Students may still explore topics outside the recommended sequence; prerequisites guide recommendations, not navigation lockouts.

## 3.4 Educational content management — required architecture

The original proposal calls for lectures, summaries, examples, syntax explanations, quizzes, revision content and code demonstrations. These cannot be treated as disposable strings generated at page-render time.

Study Buddy needs a lightweight, local educational content lifecycle:

- **Curriculum definitions:** Stable topic/concept identities, learning objectives, prerequisites and supported languages.
- **Canonical/curated material:** Seed content and trusted exercise definitions that provide a reliable baseline.
- **Generated personalized material:** Lectures, summaries, questions and revision artifacts generated for a particular topic, language, student context or learning need.
- **Provenance:** Record the relevant topic/concept, language, model/runtime identifier, prompt-template version, generation date and source content versions where relevant.
- **Validation state:** Distinguish draft/generated, validated/usable, rejected and superseded/archived content. A model response is not automatically validated.
- **Versioning:** Preserve the version used for a question attempt or saved lecture. Updating a question must not change the meaning of an old attempt.
- **Validation rules:** Check required structure, required answer/rubric fields, language/topic mapping, supported difficulty, code compilation/execution where applicable and consistency of expected output.
- **Regeneration behavior:** Failed generation should produce a useful error/retry path; it must not silently overwrite a previously valid artifact.
- **Personalization:** Keep the canonical topic identity stable while varying explanation style, examples and emphasis according to preferences/evidence.

This is a local content-management capability, not a requirement to build a full cloud CMS or a complicated administrator interface. A seed/import mechanism and appropriate in-app content state are sufficient initially.

## 3.5 Learning-event and attempt architecture

Every module that produces meaningful learning evidence must use a shared event/attempt contract. Examples include:

- MCQ attempt and selected answer.
- Conceptual explanation and its rubric result.
- Code-output prediction.
- Dry-run/code trace.
- Coding exercise submission and run outcome.
- Debugging attempt and classified error.
- Hint request and hint level.
- Relevant, approved learning signal extracted from a chat.
- Revision activity and result.

The common record should support, where applicable:

- Stable event/attempt ID and idempotency key.
- Event type and source module.
- Student, concept, topic and language references.
- Exercise/question/content version.
- Skill dimension being evaluated.
- Occurrence time and record time.
- Outcome/correctness/score where meaningful.
- Difficulty and evaluation method/version.
- Hint level and structured error category where applicable.
- Provenance and a schema version.
- A safe, typed detail payload for activity-specific information.

**Important design distinction:** Preserve durable source facts (such as a question attempt, code run or hint request) separately from derived conclusions (such as “weak in loop conditions”). Profile/mastery results are projections that can be recalculated as the rules improve. Do not overwrite the original attempt when an evaluation or mastery rule changes.

Use transactions where one user action must save multiple related records consistently. Event recording should be idempotent so retries do not duplicate attempts. Do not store full chat text or arbitrary code inside generic analytics events when a more appropriate permanent record exists.

## 3.6 Multidimensional learning profile

At minimum, the profile design must be capable of representing these independent dimensions when relevant to the concept:

- Concept explanation / theoretical understanding.
- Concept recognition / theoretical question performance.
- Code-output prediction.
- Manual tracing / dry-run skill.
- Syntax knowledge and correct syntax use.
- Code construction / practical implementation.
- Debugging and error correction.
- Code comprehension / ability to explain existing code.

Not every concept needs every dimension. The profile schema should permit applicability to vary by concept and exercise type.

Each derived assessment of ability must account for evidence quality, number of attempts, recency and evaluation confidence. Avoid claiming that one lucky answer proves mastery. Keep explicit learning preferences separate from inferred preferences; for example, a student explicitly choosing concise explanations is different from the system inferring a preference from repeated behavior.

The profile must be explainable: show the student which attempts or recurring patterns caused a concept/dimension to be considered strong or weak. A single headline progress score may be displayed as a summary, but it must not replace the underlying multidimensional profile.

## 3.7 Local AI service architecture and reliability

All AI-backed modules should use one backend-owned AI service layer.

Required responsibilities:

- Provider/runtime adapter so the chosen local model can be replaced without rewriting every module.
- Model/runtime health and availability checks.
- Actual-machine benchmark before final model selection (quality on representative Study Buddy tasks, context capacity, latency, memory footprint and stability).
- Central prompt templates with version identifiers.
- Context assembly from the current topic, relevant saved content, preferences and permitted profile evidence.
- Structured output schemas and parsing/validation for lectures, questions, rubrics, hints, code feedback, extracted signals and recommendations.
- Timeouts, cancellation, bounded retry behavior and clear user-facing failure states.
- Request identifiers and controlled concurrency/queueing where necessary.
- Model/prompt provenance attached to generated artifacts/evaluations.
- Privacy-aware logs: diagnostic metadata may be recorded, but sensitive message bodies, temporary chat transcripts and unnecessary source code must not be copied into logs.
- Graceful operation when the model is unavailable: non-AI navigation, stored material and deterministic assessment should remain usable where possible. Do not fabricate an AI answer or silently send user data to a cloud provider.

The LLM can generate explanations and help evaluate natural-language answers. It must not be the sole authority for MCQ marking, exact output comparison, reference trace checks or concept mastery calculations when deterministic rules are available.

## 3.8 Code-execution safety boundary

Running student-submitted code is a major security boundary even in a local educational application. A timeout alone does not make arbitrary code safe, and launching a compiler/interpreter as a child process is not by itself a security sandbox.

Phase 0 must evaluate feasible isolation approaches for the actual target operating system and hardware. Phase 8 must implement and verify the selected approach before it is reused by assessments or the Coding Lab.

Required design properties, implemented to the degree supported by the selected platform:

- The main web/backend process does not execute submitted code in-process.
- Execution occurs in a dedicated worker/process or stronger isolation boundary selected from a documented threat assessment.
- Work is confined to a disposable per-run workspace; it must not gain broad access to the student's personal files, application secrets or unrelated project directories.
- Network access is disabled by default for student programs.
- Resource controls cover execution time, output volume, memory/process usage and cleanup as supported by the platform.
- Stop/cancel kills the complete associated process tree, not merely the first process handle.
- The runner reports compile errors, runtime errors, exit status, output and timeout/resource-limit outcomes consistently.
- Temporary artifacts are cleaned up safely, including after failures and application restarts where feasible.
- The worker runs with the least privilege practical for the chosen environment.
- The application does not claim a level of isolation that has not actually been demonstrated.

If a sufficiently isolated implementation is not feasible on the selected machine, that is a Phase 0/8 blocker to resolve transparently; do not pretend that simple subprocess execution is secure.

## 3.9 Temporary chat privacy contract

Temporary chat is a session-based interaction, not a second kind of permanent chat.

- Raw temporary messages and transcript history must remain ephemeral and must not be inserted into permanent chat tables.
- Temporary message bodies must not leak through application logs, analytics, crash reporting or debug traces.
- Closing/ending the temporary session clears its transcript from the application's active session state. Restart behavior must be tested against the defined session lifecycle.
- Educational evidence may be extracted separately only when the interaction is clearly learning-related and useful.
- The saved result must be a minimal structured signal, not a hidden copy or paraphrase of the transcript.
- The student must be able to understand that a learning signal is being retained and inspect/remove the resulting profile evidence. The exact interaction (for example, confirmation or a clear setting) is to be designed and documented in Phase 7.
- Permanent profile evidence must retain provenance that it came from an approved temporary-chat signal, without retaining the temporary conversation itself.

## 3.10 Local data integrity, privacy and future deployment

- Use a real migration mechanism with an explicit schema version.
- Define foreign-key, uniqueness, nullability and deletion behavior for core records.
- Use transactions for multi-record operations that represent one logical action.
- Test fresh-database setup and upgrades from an existing schema.
- Define whether records are archived, soft-deleted or physically deleted; do not leave relationships to accidental cascade behavior.
- Provide a backup/export and restore strategy for the local learning history and saved code. Verify restore, not merely export.
- Keep database, generated-content and code-file storage paths configurable and documented.
- Bind the local application service to the local machine by default; do not expose it to the LAN without an explicit future design decision.
- Apply appropriate local request-origin/CORS protections and avoid exposing privileged file or execution operations to arbitrary browser origins.
- Bundle required frontend assets locally so the UI does not depend on remote fonts, scripts or image hosts at runtime.
- Keep configuration and service boundaries replaceable for future deployment, but do not build cloud authentication, multi-tenancy or distributed infrastructure prematurely.

---

# 4. Final 21-phase implementation roadmap

The phase order below is authoritative. Each phase will later be divided into individual task IDs such as `P03-T01`, `P03-T02`, etc. The numbered activities here are the planned task sequence, not prompts to be handed to an IDE agent together.

A phase may span many small tasks. **Never send Antigravity the entire phase as one implementation request.** The phase exit gate is reached only after its constituent tasks have been individually implemented and verified.

## Phase 0 — Requirements baseline, environment reconnaissance and technical decisions

**Purpose:** Establish what the target machine and project constraints actually are before selecting technologies or creating the application.

### Task sequence

1. **Read-only workspace and environment reconnaissance.** Inspect the intended project workspace/repository state and record the target operating system, hardware resources, available development tools, compiler/interpreter installations and relevant version information. Do not modify the project.
2. **Proposal-to-requirement traceability.** Convert every original proposal requirement into a uniquely identifiable item, grouped by module and cross-cutting concern. Mark required versus preferred scope without deleting preferred Java support.
3. **Define MVP and full-completion boundaries.** Clarify what must work in the first usable local release and what can be staged later, while preserving every proposal feature in the full plan.
4. **Compare frontend/backend/database stack candidates.** Decide based on local operation, team familiarity, maintainability, testability, ecosystem and future deployment path.
5. **Evaluate local LLM runtime/model candidates.** Benchmark representative lecture, quiz generation, conceptual evaluation, hint, code-analysis and structured-output tasks on the actual target machine. Record quality, latency, memory and stability; do not select a model based only on popularity.
6. **Evaluate code execution isolation options.** Verify what the target operating system can practically support; identify limitations before designing the Coding Lab.
7. **Choose language toolchains and versions.** Define supported C++ compiler, Python interpreter and intended Java JDK versions, including detection and missing-tool behavior.
8. **Select the code editor and local storage/file strategy.** Decide how code editing, multi-file workspaces, data storage, backups and local paths will work.
9. **Create initial architectural decision records and development conventions.** Record alternatives, trade-offs and reasons. Establish formatting, linting, test and Git checkpoint expectations.
10. **Define project-wide non-functional acceptance criteria.** Specify local/offline behavior, acceptable startup/runtime expectations, privacy, data recovery, accessibility/usability baseline and code-runner constraints.

### Exit gate

The requirement inventory is complete; the target environment is documented; framework, database, local LLM strategy/model, editor, language toolchains and code-isolation approach have justified decisions; known hardware/security limitations are recorded. No major application feature has been implemented as part of this phase.

## Phase 1 — Repository, application skeleton and navigation shell

**Purpose:** Create a reproducible application base that starts reliably before adding domain functionality.

### Task sequence

1. Create the repository/project structure and establish the agreed branch and commit conventions.
2. Add the minimum project documentation skeleton and root `AGENTS.md` rules.
3. Set up the frontend and backend according to the Phase 0 decision.
4. Add reproducible dependency installation and startup scripts/instructions.
5. Implement a minimal backend health/status endpoint and verify frontend-to-backend communication.
6. Establish the main application shell: persistent navigation, page/content area and shared layout.
7. Add placeholder routes for Dashboard, Learning Topics, AI Tutor, Assessments, Coding Lab, Code Library, Quick Revision, Learning Analytics, Chat History and Settings.
8. Establish design tokens, reusable layout primitives and typography conventions.
9. Add initial dark/light theme switching and local persistence for the selected theme.
10. Add shared loading, empty, error, not-found and offline/status presentation patterns.
11. Establish basic automated checks (format/lint/type/build/unit-test commands as appropriate to the chosen stack).

### Exit gate

A clean setup can install dependencies and start the app; frontend/backend connectivity works; navigation reaches every placeholder route; theme selection survives restart; basic automated checks run; the repository and initial instructions are understandable to another developer.

## Phase 2 — Local database, persistence, migrations and student identity

**Purpose:** Establish reliable data storage before saving learning activity.

### Task sequence

1. Set up the chosen local database and migration mechanism.
2. Add the initial schema/version tracking and a clean-database initialization path.
3. Create the single local student/profile identity required for the local MVP; avoid unnecessary multi-user account features.
4. Establish repository/data-access boundaries so UI components do not issue database queries directly.
5. Define core ID, timestamp, uniqueness, nullability, foreign-key and deletion conventions.
6. Implement settings persistence, including theme and explicit learning preferences.
7. Define configurable paths for database files, generated content and saved code assets.
8. Add transactions and consistent error handling for multi-record operations.
9. Implement backup/export for local records and file assets.
10. Implement and test restore into a clean/replacement data location.
11. Test fresh initialization, migration upgrade and recoverable missing/corrupt-data behavior.

### Exit gate

Data and settings survive restarts; migrations work from a clean database and an existing schema; core constraints are enforced; backup and restore are verified; storage paths and failure behavior are documented.

## Phase 3 — Curriculum, concept map and educational content foundation

**Purpose:** Establish the structured learning and content model used by lectures, assessments, coding, revision and cross-language learning.

### Task sequence

1. Define subject, language, topic and subtopic hierarchy.
2. Define language-neutral concepts and stable concept identifiers.
3. Link language-specific topics/implementations to shared concepts.
4. Define learning objectives and prerequisites; validate missing references and cycles.
5. Define levels and sequencing for beginner-to-advanced progression while allowing free exploration.
6. Define the core educational content types: lecture sections, examples, syntax references, code demonstrations, summaries, common mistakes, question items, rubrics and revision assets.
7. Define content identity, versioning, status and provenance requirements.
8. Define canonical/curated seed content versus personalized/generated content.
9. Define generation/validation lifecycle states and how invalid or superseded content is handled.
10. Seed a small representative C++ and Python curriculum that exercises shared concepts and language-specific differences.
11. Add curriculum browsing and topic/subtopic selection.
12. Add topic completion and learning-path navigation foundations.
13. Define a repeatable seed/import mechanism so curriculum can be expanded without schema redesign.

### Exit gate

A topic can be browsed, assigned objectives and prerequisites, linked to a shared language-neutral concept and associated with versioned content. C++ and Python variants of the same concept remain distinct implementations of one shared concept. Curriculum sequence and prerequisite rules are testable.

## Phase 4 — Shared learning activity, attempt and evidence-capture foundation

**Purpose:** Ensure every later module records learning evidence consistently.

### Task sequence

1. Define the common learning event/attempt contract and event taxonomy.
2. Define typed activity details for MCQs, conceptual answers, output prediction, code tracing, code runs, debugging, hints, revision and approved chat-derived signals.
3. Add stable event/attempt IDs, idempotency handling, schema version and timestamps.
4. Link evidence to student, concept, topic, language, source module and content/question version where applicable.
5. Define skill-dimension tags and separate conceptual evidence from language-specific implementation evidence.
6. Separate immutable source attempts from derived classifications and profile projections.
7. Implement the central event recording/query service.
8. Define transaction boundaries and failure/retry behavior so partial writes do not create inconsistent learning history.
9. Define data-minimization and temporary-chat restrictions in the event contract.
10. Add representative test events for every planned activity family and verify retrieval after restart.

### Exit gate

A representative attempt/event from every planned category can be recorded, linked to its concept/language/source and retrieved consistently after restart. Duplicate retries do not create duplicate logical attempts. Derived profile conclusions are not confused with the original attempt facts.

## Phase 5 — Local LLM integration and common AI service layer

**Purpose:** Integrate the local model once so every AI feature uses the same reliable interface.

### Task sequence

1. Implement the backend-owned provider/runtime adapter selected in Phase 0.
2. Add model/runtime configuration, model availability checks and health status.
3. Add a minimal test request/response path and a model warm-up/status strategy if required.
4. Centralize prompt templates and assign prompt-template versions.
5. Implement context assembly through explicit services; do not let each UI page build unrelated model prompts.
6. Add structured request/response schemas for the major AI task families.
7. Parse and validate structured model responses before saving or displaying them.
8. Add bounded timeouts, cancellation and retry behavior.
9. Add controlled concurrency/request queueing and useful progress/error states.
10. Add model/prompt provenance to generated artifacts and AI evaluations.
11. Add privacy-aware diagnostics that exclude temporary transcripts and unnecessary sensitive content.
12. Test missing model, malformed response, timeout, unavailable runtime and recovery behavior.
13. Verify no external AI API is called and test offline operation after the local runtime/model is installed.

### Exit gate

Every AI-backed feature can call one backend AI service; malformed, slow or unavailable model responses are handled safely; generated outputs are validated; model and prompt versions are traceable; the application never silently falls back to a cloud AI service.

## Phase 6 — AI Concept Tutor, personalized lectures, summaries and permanent topic chats

**Purpose:** Deliver the first complete topic-based learning experience.

### Task sequence

1. Build the topic learning environment using the Phase 3 curriculum model.
2. Define the lecture structure and required sections for a topic.
3. Generate a lecture using the topic's learning objectives, language, canonical content and currently available explicit preferences/evidence.
4. Validate and store the lecture as a versioned generated-content artifact.
5. Display explanations, analogies/examples, code demonstrations, syntax, key points and common mistakes.
6. Generate and save a concise topic summary independently from the full lecture.
7. Add a persistent conversation associated with the exact topic/language context.
8. Store permanent topic-chat history and restore the correct conversation after application restart.
9. Assemble relevant topic/content/chat context for follow-up questions without mixing unrelated topic histories.
10. Add topic-specific learning history and completion state.
11. Record appropriate learning evidence from educational interactions without treating every question as proof of a weakness.
12. Add links/placeholders to related assessments and coding practice, then connect them as those modules become available.
13. Test lecture generation failure, regeneration, version preservation and chat isolation.

### Exit gate

A student can open a topic, generate and revisit a validated lecture, view its separate summary, continue the correct permanent topic chat after restart and retain topic-specific learning history. Existing valid material is not silently lost when regeneration fails.

**Dependency note:** Advanced adaptive mastery is not yet complete. This phase uses explicit preferences and whatever validated evidence exists; Phase 16 later supplies full adaptive context through the established interface.

## Phase 7 — Temporary AI chat and privacy-preserving learning signals

**Purpose:** Deliver temporary general assistance without persisting its transcript.

### Task sequence

1. Add a temporary chat session distinct from permanent topic conversations.
2. Keep raw temporary transcript state ephemeral and exclude it from permanent chat repositories.
3. Define new-session, end-session, close and restart semantics.
4. Add transparent handling for educational-signal extraction from clearly learning-related exchanges.
5. Define the minimal structured signal schema: concept/topic where known, possible misconception/need, signal type, confidence/provenance and time.
6. Add user-visible control/confirmation or an equally explicit setting for retaining extracted learning signals.
7. Validate the signal before forwarding it to the learning-event service.
8. Ensure no raw transcript, hidden transcript copy or unnecessary paraphrase is saved.
9. Redact temporary text from logs, diagnostics and analytics.
10. Add persistence/log/restart tests to prove the transcript disappears while approved structured signals may remain.

### Exit gate

Temporary transcripts do not appear in permanent storage or logs and are cleared according to the defined session lifecycle. Only minimal, transparent, approved educational signals may update the permanent profile, with traceable provenance and user control.

## Phase 8 — Isolated code-execution infrastructure

**Purpose:** Establish and verify the shared execution boundary before code questions and the Coding Lab depend on it.

### Task sequence

1. Translate the Phase 0 threat assessment into an explicit execution contract and platform-specific constraints.
2. Implement the backend execution adapter interface independently of any Coding Lab UI.
3. Implement disposable per-run workspace creation and safe cleanup.
4. Integrate the selected isolation mechanism/worker boundary; do not treat an ordinary unrestricted child process as a sandbox.
5. Add language toolchain detection and normalized execution request/result contracts.
6. Add execution timeout, output limits, resource limits and supported cancellation/process-tree cleanup.
7. Restrict file access and network capability according to the selected isolation design.
8. Normalize compile errors, runtime errors, exit codes, stdout/stderr and timeout/resource-limit results.
9. Test normal programs, compile failures, runtime failures, timeouts, excessive output, cancellation and cleanup.
10. Test that the worker cannot access unrelated application/student data or privileged secrets within the intended threat model.
11. Document exactly what the isolation does and does not protect against.

### Exit gate

The execution adapter can run a benign test program, return structured results and reliably clean up. Resource limits and isolation behavior are demonstrated, not merely asserted. If the target platform cannot meet the approved minimum isolation standard, Phase 8 remains blocked until a safer feasible approach is selected.

## Phase 9 — Assessment Center and validated question bank

**Purpose:** Build one common assessment lifecycle and all four requested assessment types.

### Common assessment foundation

1. Define assessment sessions, question definitions, versioned question items, attempts and answer records.
2. Define topic/concept/language/difficulty mapping and question-generation context.
3. Define item lifecycle: generated/authored, validated, available, rejected or superseded.
4. Implement question selection and generation using the local AI service and curated seed items.
5. Validate question structure, answer keys, rubrics, language and concept links before presenting generated items.
6. Save the exact question/content version used by an attempt so historical results remain reproducible.
7. Implement the shared attempt, feedback and history workflow.

### Assessment types — implement as individual tasks

**9A. Theoretical MCQs**
- Single-answer and, where explicitly supported by the question definition, multiple-answer questions.
- Deterministic answer marking.
- Explanation of the correct answer and why distractors are incorrect.

**9B. Conceptual questions**
- Free-text student explanations.
- Structured evaluation against a topic-specific rubric/expected ideas.
- Feedback covering correct reasoning, missing concepts and misconceptions.
- Clear uncertainty handling; AI evaluation is not presented as infallible.

**9C. Code-output prediction**
- Versioned code snippets for C++ and Python initially.
- Expected output validated using the Phase 8 execution service or a trusted validated reference where appropriate.
- Defined whitespace/newline normalization that does not conceal meaningful output differences.
- Explanation of actual execution behavior and the student's incorrect assumption.

**9D. Dry-run / code-tracing exercises**
- Structured trace tasks for variable values, state transitions and relevant execution steps.
- Versioned reference trace and deterministic comparison where possible.
- Code snippets validated for the selected language; trace answers checked against the correct reference state.

### Difficulty, feedback and history

8. Add beginner, intermediate and advanced difficulty metadata and selection.
9. Store assessment history and topic/language results.
10. Emit the appropriate learning events with skill-dimension tags.
11. Test correct, incorrect, malformed and partially completed answers; test that old question attempts retain their original question version.

### Exit gate

All four assessment types work end-to-end, generated items are validated before use, evaluation matches the defined deterministic or rubric-based method, attempts are reproducible and all results produce correctly linked learning events. Java parity is completed in Phase 12 when Java support is added.

## Phase 10 — Progressive hint and guided assistance system

**Purpose:** Help students solve problems progressively without revealing complete answers immediately.

### Task sequence

1. Define a reusable hint contract tied to a specific question/exercise version and active attempt.
2. Implement the four stages: small clue; more specific conceptual guidance; approach/step guidance; final complete explanation.
3. Generate hints through the AI service using the exact exercise and current attempt context.
4. Validate stage behavior and prevent a low-level hint from simply returning the final answer.
5. Require an explicit student action before revealing the next stage.
6. Record hint level, count and context as learning events.
7. Make the same hint service reusable by future coding exercises.
8. Test repeated requests, wrong question context, missing model and hint-generation failures.

### Exit gate

Hints progress in the correct order, are bound to the correct exercise/attempt, do not accidentally reveal the complete answer early, and record enough information for later learning-profile analysis.

## Phase 11 — Integrated Coding Lab for C++ and Python

**Purpose:** Build the interactive programming workspace on top of the verified execution infrastructure.

### Task sequence

1. Integrate the selected editor with syntax highlighting.
2. Add language selection and C++/Python workspace configuration.
3. Add code editing, run, stop/cancel and output display.
4. Display compile/runtime diagnostics with useful line/column information when available.
5. Support saved practice snippets and a defined multi-file project/workspace workflow where required by the selected languages and proposal scope.
6. Connect editor submissions to the Phase 8 execution adapter; do not add a separate unsafe execution path.
7. Preserve topic/exercise context when moving between lectures and coding.
8. Display execution status and limit/timeout outcomes clearly.
9. Record code submissions/runs and relevant structured errors through the learning-event service.
10. Add appropriate empty, loading, failure and missing-tool states.

### Exit gate

Students can write, edit, run, stop and rerun C++ and Python programs, inspect outputs/errors and revisit practice work. Execution uses the same verified isolation boundary, and coding activity is linked to the correct topic/concept where relevant.

## Phase 12 — Java language extension and language parity

**Purpose:** Add the preferred third language through the existing common architecture.

### Task sequence

1. Add Java as a language adapter/configuration using the same editor, workspace and execution contracts.
2. Detect the Java toolchain/JDK and report missing or unsupported installations clearly.
3. Support Java compile/run behavior, errors and appropriate multi-file project structure.
4. Add Java topic variants and examples linked to shared concept identities.
5. Add validated Java output-prediction and code-tracing question items.
6. Add Java coding exercises and learning-event mappings.
7. Verify Java can be selected throughout the shared Learning/Coding/Assessment flows without creating a separate hard-coded subsystem.

### Exit gate

Java has a working editor/run/error workflow, language-specific curriculum mappings and code-based assessments. C++, Python and Java use common service contracts and data structures while retaining their language-specific behavior.

## Phase 13 — AI Code Analysis and teaching-oriented code assistance

**Purpose:** Add context-aware feedback to student-written code without taking control away from the student.

### Task sequence

1. Define the code-analysis request/result contract and supported languages.
2. Pass code, language, topic/exercise requirements and available compiler/runtime diagnostics through the backend service.
3. Explain submitted code in understandable steps.
4. Explain syntax/compiler/interpreter errors using actual diagnostics where available.
5. Analyze likely logical errors and clearly distinguish confirmed diagnostics from AI-suspected issues.
6. Suggest improvements and code-quality changes.
7. Explain inefficient or incorrect approaches when evidence supports the claim.
8. Generate optional correction/fixed-code proposals.
9. Present original-versus-suggested differences clearly.
10. Require explicit student action to apply a correction; never silently overwrite original code.
11. Map recurring, sufficiently supported mistake categories to concepts and learning events.
12. Test all three languages, malformed AI responses, code preservation and analysis without a model.

### Exit gate

AI analysis supports C++, Python and Java, uses task/diagnostic context, communicates uncertainty, preserves original student work and records appropriately classified evidence without treating every suggestion as a confirmed weakness.

## Phase 14 — Personal Code Library

**Purpose:** Provide a permanent, organized place for student-owned programming work.

### Task sequence

1. Save code from the Coding Lab with title, language and optional topic/concept association.
2. Support saved snippets and relevant multi-file project structures.
3. Browse, search and filter by language, topic and other useful metadata.
4. Reopen saved code in the Coding Lab.
5. Edit saved work without silently discarding the previous version.
6. Preserve corrected versions/history where appropriate.
7. Associate saved code with exercise definitions and attempts when available.
8. Link library items to learning analytics without treating raw file storage as a substitute for attempt records.
9. Include saved code/assets in backup and restore verification.

### Exit gate

Saved code survives restart, can be found and reopened, retains language/topic associations and version history as defined, and remains connected to the appropriate learning history without conflating files with attempts.

## Phase 15 — Learning Profile and Learning Analytics

**Purpose:** Convert recorded learning evidence into a transparent, multidimensional view of the student's programming abilities.

### Task sequence

1. Define the profile projection model and supported skill dimensions.
2. Aggregate evidence by concept, topic, language and skill dimension.
3. Distinguish language-neutral conceptual understanding from language-specific implementation competence.
4. Track theory, recognition, output prediction, tracing, syntax, code construction, debugging and code comprehension where applicable.
5. Define evidence quality, sample count, recency and confidence handling.
6. Track strong and weak areas with supporting attempts and recurring-mistake patterns.
7. Track explicit preferences separately from inferred preferences.
8. Track topics needing revision and topics with sufficient evidence of strong performance.
9. Build recent quiz results, coding history, frequently repeated mistakes and recently studied topic views.
10. Provide a detail/explanation view showing why a profile conclusion was reached.
11. Ensure profile projections can be refreshed/recomputed from source attempts when rules change.
12. Add tests for sparse, contradictory, stale and mixed theory/practical evidence.

### Exit gate

Profile and analytics come from actual persisted evidence, distinguish multiple skill dimensions and language-specific competence, show evidence/confidence transparently and survive restart. A single attempt cannot automatically create a definitive mastery claim.

## Phase 16 — Personalization Engine and adaptive recommendations

**Purpose:** Make Study Buddy adapt its future learning experiences based on the trustworthy profile established in Phase 15.

### Task sequence

1. Define explainable mastery/weakness rules per applicable skill dimension.
2. Account for sample size, evidence quality, recency and contradictory results.
3. Keep concept-level and language-specific knowledge separate.
4. Identify theory/practice gaps such as “understands loops but struggles to implement loop conditions.”
5. Recommend the next topic using prerequisites, learning-path sequence and current evidence.
6. Recommend extra examples/explanations when conceptual understanding is weak.
7. Recommend practical coding when theory is strong but implementation is weak.
8. Recommend targeted exercises for recurring syntax, logic, tracing or debugging mistakes.
9. Adjust assessment difficulty using validated recent evidence.
10. Avoid unnecessary repetition when mastery evidence is sufficiently strong while preserving student freedom to revise or revisit.
11. Generate recommendation explanations and learning summaries with AI wording where useful, but keep the underlying decision grounded in rules/evidence.
12. Store recommendation reason, evidence basis, status and outcome.
13. Refresh recommendations after new evidence and test predictable learner histories.

### Exit gate

Known test histories produce sensible, explainable profile changes, difficulty adjustments and recommendations. Decisions distinguish theoretical weakness from practical weakness and cite their evidence basis. The LLM does not independently declare mastery.

## Phase 17 — Cross-language learning and concept switching

**Purpose:** Allow students to transfer conceptual understanding between C++, Python and Java without repeating material unnecessarily.

### Task sequence

1. Add a “learn this concept in another language” flow from a shared concept/topic.
2. Read shared concept mastery separately from target-language implementation evidence.
3. Show side-by-side syntax and equivalent code examples for supported language pairs.
4. Explain language-specific implementation and behavior differences.
5. Highlight target-language mistakes and common pitfalls.
6. Generate practice focused on syntax, behavior and implementation differences.
7. Avoid repeating a complete language-neutral lecture when existing evidence shows it is understood.
8. Update the profile for the target language without overwriting mastery in the source language.
9. Test C++↔Python, C++↔Java and Python↔Java paths for representative shared concepts.

### Exit gate

Concept switching reuses the shared concept model, retains independent language-specific ability, provides accurate comparisons and produces targeted target-language practice.

## Phase 18 — Quick Revision Center and Personalized Revision System

**Purpose:** Provide both fast reference material and targeted revision driven by actual learning history.

### Quick Revision tasks

1. Build concise topic summaries and important concept/definition references.
2. Add language-specific syntax references and short code examples.
3. Add common mistakes, frequently used constructs and quick explanations.
4. Make revision material accessible from topic, assessment and coding areas.
5. Associate revision assets with topic/language/content versions.

### Personalized Revision tasks

Implement each of the six modes as a distinct, testable learning flow:

1. **Complete Topic Revision:** summarized lecture, important examples and appropriate assessment.
2. **Weak Areas Revision:** focus on concepts/dimensions identified as weak by the profile.
3. **Mistakes-Only Revision:** previous incorrect answers, coding errors and recurring misunderstandings.
4. **Syntax-Only Revision:** language-specific syntax, structures and code patterns.
5. **Conceptual Revision:** concepts that are theoretically misunderstood or difficult to explain.
6. **Previous Learning Revision:** revisit previously studied topics and older learning sessions.

Then:

7. Record each revision session, its target and resulting performance.
8. Use the profile/history to select material rather than generating unrelated generic revision.
9. Update learning evidence and recommendations after revision where appropriate.
10. Test all six modes, including cases where the student has little/no history yet.

### Exit gate

The Quick Revision Center and all six personalized modes work, use the correct source material/profile evidence, support relevant languages and record resulting learning activity.

## Phase 19 — Complete Learning Dashboard

**Purpose:** Present a reliable overview of the student's learning journey using real application data.

### Task sequence

1. Show overall learning progress with a clearly defined calculation.
2. Show topic-wise mastery and skill-dimension detail where useful.
3. Show strong and weak concepts with links to evidence.
4. Show recent quiz/assessment results.
5. Show coding practice history.
6. Show frequently repeated mistakes.
7. Show recently studied topics and pending learning activities.
8. Show recommended next topics and personalized revision suggestions.
9. Show progress across C++, Python and Java separately and in an appropriately summarized form.
10. Add quick navigation to all major modules.
11. Ensure every displayed number/status comes from current persisted records, not hard-coded sample values.
12. Test dashboard consistency after assessment, coding, revision and profile updates.

### Exit gate

Dashboard figures agree with underlying records, update after relevant activities and link to the correct topic, attempt, code, recommendation or revision detail. No fake progress statistics remain.

## Phase 20 — Unified workspace, full UI/UX integration, system testing and release readiness

**Purpose:** Integrate all completed modules into the polished desktop-like learning environment described in the proposal and prove the complete application works together.

### Unified workspace and UI tasks

1. Standardize page layouts and shared components across every module.
2. Complete dark/light theme coverage and verify persistence throughout the application.
3. Implement split-window/workspace combinations: lecture with code examples; AI tutor beside a topic; coding with syntax notes; assessment with learning material/hints; code with AI feedback.
4. Add tabs or equivalent workspace navigation that preserves current topic/exercise context and prevents accidental loss of work.
5. Complete persistent navigation and quick access to all major destinations.
6. Refine responsive behavior, typography, visual hierarchy, transitions and consistent interaction states.
7. Complete keyboard and basic accessibility/usability checks.
8. Review first-use, empty, loading, error, offline and model-unavailable states across modules.
9. Complete settings/preferences and local application/model configuration presentation.

### Integration and release testing tasks

10. Test clean setup, startup and shutdown from the documented instructions.
11. Test database creation, migration, backup and restore.
12. Test local AI unavailable, slow, malformed-output and recovery scenarios.
13. Test offline operation after required local components are installed.
14. Test C++, Python and Java execution success/failure, resource limits, cancellation and cleanup.
15. Test permanent topic-chat persistence and topic isolation.
16. Test temporary-chat transcript non-persistence, including logs and restart/session-end behavior.
17. Test all four assessment types and progressive hint stages.
18. Test code analysis, code preservation, code library and version/history behavior.
19. Test event recording, multidimensional profile changes and explainable recommendations.
20. Test cross-language concept transfer and all six revision modes.
21. Test dashboard accuracy and split-workspace context preservation.
22. Run regression tests for previously verified modules after integration changes.
23. Complete the end-to-end demonstration path described below.
24. Audit the feature traceability matrix and record verified, unverified, blocked and explicitly accepted limitations honestly.

### Required end-to-end demonstration

A student studies a concept (for example, loops in C++), reads a generated lecture and separate summary, asks a question in its permanent topic chat, attempts an MCQ, predicts code output, completes a dry run, requests progressive hints, writes and runs a C++ program, receives code feedback, saves the code, sees the relevant multidimensional profile evidence update, receives an explainable recommendation, learns the same concept in Python or Java, and completes a targeted revision session. The dashboard must reflect the resulting activity. A separate temporary-chat test proves that the transcript does not persist while an approved educational signal can be retained.

### Exit gate

The end-to-end path works from a clean local setup; all proposal features have an honest status; critical integration/security/data-loss issues are resolved; offline behavior is verified; documentation matches the actual application; and another AI agent can continue from the repository documentation without relying on this conversation.

---

# 5. Requirement coverage matrix

This matrix ensures every original proposal module and cross-cutting requirement has a deliberate implementation location.

## 5.1 Canonical coverage of all 17 consolidated modules

The original proposal's consolidated module names are retained below so there is no ambiguity about scope:

| No. | Original module name | Final phase(s) |
|---:|---|---:|
| 1 | Dashboard | 19–20 |
| 2 | Local AI Engine | 0, 5 |
| 3 | AI Concept Tutor | 5–6, 16 |
| 4 | Permanent Topic Chats | 6 |
| 5 | Temporary AI Chat | 7 |
| 6 | Learning Profile | 4, 15 |
| 7 | Personalization Engine | 15–16 |
| 8 | Assessment Center | 8–9, 12 |
| 9 | Hint System | 10 |
| 10 | Coding Lab | 8, 11–12 |
| 11 | AI Code Analyzer | 13 |
| 12 | Personal Code Library | 14 |
| 13 | Cross-Language Learning | 3, 12, 17 |
| 14 | Quick Revision | 3, 18 |
| 15 | Personalized Revision | 15, 18 |
| 16 | Learning Analytics | 15, 19 |
| 17 | Settings and Preferences | 1–2, 20 |

| Original proposal requirement / module | Final phase(s) | Coverage notes |
|---|---:|---|
| Local LLM as primary AI engine | 0, 5, 6–7, 9–10, 13, 16, 18 | Runtime/model selection, adapter, lectures, chats, assessments, hints, code analysis, recommendations and revision |
| Explain concepts and answer questions | 5–7 | Topic-based tutor and both chat modes |
| Generate lectures and summaries | 3, 5–6 | Versioned content lifecycle and persistent summaries |
| Generate quizzes and conceptual assessments | 3, 5, 9 | Validated question bank and rubric-based evaluation |
| Evaluate student answers | 9 | Deterministic or structured AI evaluation by question type |
| Progressive hints | 10 | Four-stage assistance and hint-use tracking |
| Analyze code / identify recurring mistakes | 4, 13, 15–16 | Structured diagnostics, classified learning evidence and pattern aggregation |
| Recommend targeted learning activities | 15–16 | Explainable recommendation engine |
| Maintain continuity through saved student information | 2, 4, 6, 15–16 | Local records and profile context |
| C++ support | 3, 8–9, 11, 13–18 | Curriculum, runner, assessments, Coding Lab, analysis, library, profile, transfer and revision |
| Python support | 3, 8–9, 11, 13–18 | Same shared path as C++ |
| Java support | 3, 9, 12–18 | Java parity added through the same adapters and common services |
| Separate concept knowledge from language implementation | 3, 4, 15–17 | Shared concept IDs and language-specific mastery |
| Profile captures quizzes and conceptual answers | 4, 9, 15 | Attempt/evidence pipeline |
| Profile captures output prediction and dry runs | 4, 8–9, 15 | Validated code items and structured assessment events |
| Profile captures coding attempts and errors | 4, 8, 11–15 | Shared execution/evidence pipeline |
| Profile captures questions, hint use and preferences | 2, 4, 6–7, 10, 15 | Permanent/temporary chat rules, hints and explicit/inferred preferences |
| Strong and weak areas | 15–16 | Evidence-backed profile and recommendations |
| Recurring syntax, logical and conceptual mistakes | 4, 13, 15–16 | Structured mistake categories and aggregation |
| Adapt difficulty and choose next topic | 3, 15–16 | Prerequisite-aware rule-based adaptation |
| Distinguish theory strength from practical weakness | 4, 9, 11, 15–16 | Separate evidence dimensions and targeted practice |
| Personalized topic lectures and topic environments | 3, 6, 16 | Topic model, generated content and later adaptive context |
| Topic code demonstrations, syntax, common mistakes, summaries | 3, 6, 18 | Content schema, generated lecture and revision material |
| Permanent topic-based chats | 6 | One persistent conversation per topic/language context as designed |
| Temporary general-purpose chat | 7 | Ephemeral transcript, separately approved structured signals |
| MCQs | 9 | Deterministic marking and explanations |
| Conceptual questions | 9 | Rubric-based structured AI evaluation |
| Code-output prediction | 8–9, 12 | Runner-validated question material; Java parity later |
| Dry-run/code tracing | 8–9, 12 | Reference traces and deterministic checking; Java parity later |
| Beginner/intermediate/advanced levels | 3, 9, 16 | Curriculum and item metadata; later adaptive selection |
| Progressive hints and hint tracking | 10, 15–16 | Hint service, events and profile interpretation |
| Integrated editor and syntax highlighting | 11–12 | C++/Python, then Java |
| Code execution, output and errors | 8, 11–12 | Shared isolated runner and UI |
| Multiple files/saved practice snippets | 11–14 | Coding workspaces and persistent library |
| AI code explanations and corrections | 13 | Teaching-oriented analysis and optional fixes |
| Original-versus-corrected code comparison | 13 | Diff/presentation and explicit apply action |
| Personal code library and history | 14 | Search, organization, edit, versioning and topic links |
| Cross-language transfer and side-by-side comparisons | 3, 12, 17 | Concept map, language parity and transfer experience |
| Quick revision summaries, syntax, examples and mistakes | 3, 18 | Versioned content and Quick Revision Center |
| Complete Topic Revision | 18 | Dedicated mode |
| Weak Areas Revision | 18 | Profile-targeted mode |
| Mistakes-Only Revision | 18 | Error/attempt-targeted mode |
| Syntax-Only Revision | 18 | Language-specific syntax mode |
| Conceptual Revision | 18 | Theory-focused mode |
| Previous Learning Revision | 18 | Historical topic/session mode |
| Dashboard progress and mastery | 15, 19 | Profile metrics and dashboard presentation |
| Quiz and coding history | 15, 19 | Analytics records and dashboard views |
| Recommendations and pending activities | 16, 19 | Recommendation engine and overview |
| Systematic learning path and prerequisites | 3, 16, 19 | Curriculum progression, adaptation and dashboard entry points |
| Modern polished GUI | 1, 20 | Shell first; full refinement after module integration |
| Dark/light themes | 1, 2, 20 | Initial persistence and complete final coverage |
| Split-window integrated workspace | 20 | Lecture/code, tutor/topic, assessment/hints and code/feedback layouts |
| Persistent navigation and quick access | 1, 20 | Placeholder shell and complete final integration |
| Local storage of profile, chats, history, code, preferences | 2 and throughout | Local persistence and module records |
| Temporary transcript excluded from permanent storage | 7, 20 | Privacy rules and integrated tests |
| Local-first/offline use after setup | 0, 2, 5, 8, 20 | Local dependencies, model and toolchain, offline verification |
| Future online deployment possibility | 0–2 and architecture throughout | Replaceable boundaries without premature cloud architecture |
| Cross-module personalization feedback loop | 4–19 | Shared events, profile projections and adaptive consumption |

---

# 6. Strict AI-assisted development methodology

The roadmap phases are milestones, not single coding-agent assignments. Each phase must be decomposed into bounded tasks with explicit prerequisites and acceptance criteria.

## 6.1 Task sizing rules

A good task:

- Has one primary objective and a clear observable result.
- Uses already established interfaces/services where possible.
- Names the specific behavior and the explicit out-of-scope work.
- Can be tested independently without requiring future modules to exist.
- Does not combine unrelated features simply because they are in the same phase.
- May touch UI, backend and persistence together when that is required for one complete vertical slice.

Do not define task size solely by the number of files. A coherent vertical slice may touch several layers; the boundary is the behavior and acceptance criteria, not an arbitrary file count.

## 6.2 Before every Antigravity task

The planning/review process must:

1. Inspect the actual repository tree, current Git status and relevant existing code.
2. Read the current `AGENTS.md`, `README.md`, feature status, architecture/data model and recent implementation log entries.
3. Identify the current phase/task and its verified dependencies.
4. Check whether the requested capability already exists in some form.
5. Identify the exact files, interfaces, schema and tests likely to be affected.
6. Define one objective, scope boundaries, exclusions, acceptance criteria and failure cases.
7. Identify documentation changes required after completion.
8. Produce an Antigravity prompt based on the actual repository—not an assumed or idealized codebase.

## 6.3 During implementation

The agent must:

- Implement only the assigned task.
- Follow established architecture, names, patterns and dependency versions.
- Reuse existing services rather than create duplicate implementations.
- Avoid unrelated refactoring, redesign or dependency additions.
- Preserve existing working behavior and data compatibility.
- Add appropriate loading, empty, validation and error states where relevant.
- Add/adjust tests with the implementation.
- Stop and report if it discovers a necessary out-of-scope change or an architectural contradiction; it must not silently expand the task.

## 6.4 After implementation — verification is mandatory

The agent must report:

- Files created, modified and deleted.
- The actual behavior implemented.
- API/service/interface/schema changes.
- Migrations/configuration/setup changes.
- Exact test/build/lint commands actually run.
- Actual results, including failures.
- Manual smoke tests actually performed.
- Known defects, limitations and unverified cases.
- Whether the acceptance criteria passed, failed or remain partial.

The reviewer must inspect the diff and independently verify the actual result where practical. A completion claim from Antigravity is not evidence that the feature works.

A task is complete only after its acceptance criteria pass, relevant tests are run, the application/user flow is inspected where appropriate, documentation is updated and a Git checkpoint is created.

## 6.5 Do not advance on a broken dependency

- A failed task is fixed within the current task or split into a clearly defined corrective task.
- A blocked task is recorded as blocked; downstream work depending on it does not proceed.
- A later discovery may justify changing the roadmap, but the reason, impact, alternatives and approval must be recorded.
- No agent may silently change the technology stack, data model architecture or phase order.

---

# 7. Permanent repository documentation contract

The repository will maintain the following documentation set:

```text
StudyBuddy/
├── AGENTS.md
├── README.md
└── docs/
    ├── PROJECT_MASTER_PLAN.md
    ├── FEATURE_STATUS.md
    ├── IMPLEMENTATION_LOG.md
    ├── ARCHITECTURE.md
    ├── DATA_MODEL.md
    ├── DECISIONS.md
    └── TESTING.md
```

These files are not interchangeable. Each has one primary responsibility.

## 7.1 `AGENTS.md` — mandatory instructions for coding agents

Must contain:

- Project identity and a short description.
- Instruction to read the project documentation before editing code.
- Instruction to inspect the actual codebase and Git status.
- Current phase/task reference or pointer to `FEATURE_STATUS.md`.
- Architectural boundaries and important non-negotiable rules.
- Scope-control rules: one assigned task only; no unrelated refactors or stack changes.
- Testing and honest reporting requirements.
- Documentation-update requirements.
- Rule that an implementation is not complete until verified.

Keep this file concise enough that agents reliably follow it. Put detailed project context in the other documents.

## 7.2 `README.md` — human-facing project setup and usage

Must contain:

- Project purpose and current maturity/status.
- Prerequisites and supported environment.
- Installation/setup instructions.
- Local model/runtime setup where relevant.
- Compiler/interpreter/JDK setup.
- Configuration and data-storage locations.
- Start/stop instructions.
- Basic usage and troubleshooting.
- Links to the architecture, roadmap and testing instructions.

Update it whenever setup, dependencies, configuration or user-facing startup behavior changes.

## 7.3 `docs/PROJECT_MASTER_PLAN.md` — authoritative scope and phase plan

Must contain:

- Complete original proposal scope in traceable requirement form.
- Final 21-phase roadmap and dependency logic.
- Phase exit gates.
- Cross-module integration expectations.
- Approved roadmap changes and their rationale.

Only update it when the approved plan, requirement interpretation or phase sequence changes. Do not rewrite it after every small code task.

## 7.4 `docs/FEATURE_STATUS.md` — current implementation truth

Must contain one row/status for every proposal requirement and meaningful subfeature:

- Requirement/feature ID and description.
- Owning phase and planned task.
- Status: `Not Started`, `In Progress`, `Implemented`, `Verified`, `Blocked` or `Accepted Limitation`.
- Dependencies.
- Relevant implementation-log entry/test reference.
- Known gap or blocker.

`Implemented` and `Verified` are different statuses. A UI placeholder is not a verified feature. Update this file after every task that changes feature status.

## 7.5 `docs/IMPLEMENTATION_LOG.md` — chronological, append-only work history

Every completed task must add a dated entry containing:

- Task ID and title.
- Phase and requirement IDs/features affected.
- Objective and agreed scope.
- Behavior implemented.
- Files created, modified or deleted.
- Routes, UI components, services, APIs, interfaces or database entities changed.
- Important technical decisions and compatibility effects.
- Migrations/configuration/setup changes.
- Exact automated commands/tests run and actual results.
- Manual verification actually performed.
- Acceptance criteria results.
- Known bugs, limitations, skipped tests and unverified behavior.
- Git commit/checkpoint reference when available.
- Next task and its dependencies.

The log is chronological and append-only. Correct an earlier entry with a dated clarification rather than silently erasing history. Never say a test passed if it was not run.

## 7.6 `docs/ARCHITECTURE.md` — current architecture, not an aspirational diagram

Must contain:

- Current application structure and runtime processes.
- Layer/service responsibilities and dependency direction.
- API boundaries and key request/data flows.
- Local AI integration and context flow.
- Code-execution boundary and limitations.
- Module integration points.
- Local storage/file boundaries.
- Current deployment/startup model.

Update it whenever an architectural boundary, service responsibility, data flow or runtime arrangement changes. Clearly distinguish implemented architecture from planned architecture.

## 7.7 `docs/DATA_MODEL.md` — current schema and data contracts

Must contain:

- Current entities, important fields and relationships.
- Database constraints and deletion/retention rules.
- Migration history/schema version.
- Learning-event taxonomy and event contract.
- Content/question versioning and provenance model.
- Profile projection versus source-attempt distinction.
- Data retention/privacy rules that affect storage.

Update it whenever a schema, migration, persisted contract or learning-event contract changes.

## 7.8 `docs/DECISIONS.md` — durable technical decision records

Each significant decision should include:

- Decision ID and date.
- Context/problem.
- Options considered.
- Decision made.
- Reasons/trade-offs.
- Consequences and constraints.
- Whether/when the decision may be revisited.

Use it for stack, database, LLM runtime/model, compiler/editor, code-isolation, data-retention and other architecture-impacting choices. Do not silently reverse an earlier decision.

## 7.9 `docs/TESTING.md` — reproducible quality checks

Must contain:

- Required test tools and setup.
- Commands for unit, integration, UI/end-to-end, lint, type/build and regression checks as applicable.
- Test-data/fixture guidance.
- Manual smoke-test procedures.
- Local AI test procedure and known model-dependent variability.
- Code-runner isolation/resource-limit test procedure.
- Offline verification procedure.
- Current test coverage gaps and known flaky tests.

Update it when the testing framework, commands, test environment or coverage responsibilities change.

## 7.10 Documentation update rule after each task

After a verified task:

- Always append to `IMPLEMENTATION_LOG.md`.
- Update `FEATURE_STATUS.md` if implementation status changed.
- Update `ARCHITECTURE.md` if architecture/interfaces/data flow changed.
- Update `DATA_MODEL.md` if persisted schema/contracts changed.
- Update `TESTING.md` if test commands/coverage changed.
- Update `README.md` if installation/configuration/startup/usage changed.
- Update `DECISIONS.md` if a durable technical decision was made or changed.
- Update `PROJECT_MASTER_PLAN.md` only for an approved change to the plan/scope.
- Keep `AGENTS.md` stable; update it only when operating rules materially change.

Do not create documentation churn by editing every file on every task. Update exactly the documents affected, but never omit the implementation log.

## 7.11 Cross-agent handoff rule

At the start of every new AI-agent session, the agent must read `AGENTS.md`, `README.md`, `FEATURE_STATUS.md`, `ARCHITECTURE.md`, `DATA_MODEL.md`, the relevant section of `PROJECT_MASTER_PLAN.md`, and the latest relevant entries of `IMPLEMENTATION_LOG.md`. It must inspect the actual code and Git status before making changes.

If documentation conflicts with code, the agent must report the discrepancy and use verified code/test behavior as the implementation truth. It must not invent missing context or assume that a planned feature already exists.

---

# 8. Quality gates and testing strategy

Testing is not postponed to Phase 20. Every task and phase must be verified as it is built. Phase 20 adds integrated regression and end-to-end proof; it is not the first time testing occurs.

## 8.1 Task-level quality gate

For every task, verify the applicable layers:

- **Unit:** Domain rules, validators, parsers, calculations and utility logic.
- **Integration:** Database repositories, migrations, service interactions, AI adapter contracts and execution adapter contracts.
- **UI/manual:** The actual user journey, loading/empty/error behavior and persistence after restart where relevant.
- **Regression:** Previously working behavior touched by the change.
- **Documentation:** The repository's description matches the implementation.

## 8.2 Phase-level quality gate

A phase is complete only when:

- Its exit criteria are met.
- All tasks within it are individually verified or explicitly marked as approved exceptions.
- Its data/interface contracts are documented.
- Relevant tests are repeatable.
- No unresolved blocker invalidates downstream dependencies.
- A stable Git checkpoint exists.

## 8.3 System-level scenarios

The final test suite must cover at least:

- Clean installation, startup and shutdown.
- Fresh database initialization, migration and backup/restore.
- Local model absent, unavailable, slow, malformed and recovered.
- Offline operation after all required local dependencies/models are installed.
- All four assessment types and all hint stages.
- C++, Python and Java toolchain present/missing/error paths.
- Code runner timeout, excessive output, cancellation and cleanup.
- Permanent chat persistence and topic separation.
- Temporary chat transcript non-persistence across the agreed lifecycle and no logging leak.
- Code analysis preserving original submissions.
- Code library save/reopen/version and backup/restore.
- Event idempotency and profile evidence consistency.
- Sparse/contradictory profile evidence and explainable mastery.
- Recommendation changes after new evidence.
- Cross-language concept transfer.
- All six personalized revision modes.
- Dashboard accuracy against stored data.
- Workspace context preservation, themes and settings persistence.

---

# 9. High-risk areas and mandatory controls

| Risk | Why it matters | Required control / decision point |
|---|---|---|
| Local model too slow or too weak | AI features may be unreliable or unusable on the target machine | Benchmark actual models/tasks during Phase 0; choose realistic model and graceful degraded behavior |
| Malformed/hallucinated AI output | Incorrect lectures, questions, answer keys or code examples harm learning | Structured schemas, validation, versioning, curated seeds and execution checks for code items |
| AI assessment overconfidence | A subjective model score may misrepresent a student's ability | Rubrics, uncertainty, deterministic checks and human-readable evidence |
| Oversimplified mastery | One score hides different programming weaknesses | Multidimensional profile with evidence quality, recency, sample count and explanation |
| Duplicate/inconsistent learning events | Retries or partial database writes can distort profile | Stable IDs, idempotency, transactions and immutable attempt facts |
| Content drift | Regeneration can change lecture/questions or invalidate old attempts | Content versions, provenance and preservation of referenced versions |
| Unsafe code execution | Student programs can hang, access files or misuse the host process | Separate execution boundary, least privilege, isolation, resource limits, no default network and cleanup |
| Temporary transcript leakage | A temporary chat would cease to be temporary | Ephemeral raw state, explicit signal extraction, log redaction and persistence tests |
| Cross-language mastery collision | Understanding one language could incorrectly imply syntax mastery in another | Shared concept IDs plus independent language-specific dimensions |
| AI coding-agent scope creep | Broad prompts cause unrelated rewrites and fragile integrations | One bounded task, explicit exclusions, diff review and task acceptance gate |
| Documentation drift | Future agents may build against imagined functionality | Append-only log, status distinctions and repository inspection at each session |
| Local data loss | Student progress/code is long-lived personal work | Tested backup/restore, migration tests and clear storage locations |

---

# 10. Exact first development task — not started

The first task when development is explicitly authorized will be:

## `P00-T01 — Read-only workspace and environment reconnaissance`

**Objective:** Establish facts about the intended development workspace and target machine so later technology decisions are based on evidence rather than guesses.

**Scope:**

- Identify the intended Study Buddy project directory and whether it already contains code, documentation or Git history.
- Inspect repository status and current top-level structure if a repository exists.
- Record operating system/version and relevant hardware resources (especially RAM and available GPU/VRAM, where applicable).
- Record installed development runtimes/tool versions relevant to candidate frontend/backend stacks.
- Record available C++ compiler, Python interpreter and Java/JDK installations without changing them.
- Record the current local-model/runtime situation, if any, without assuming a model has been selected.
- Record practical constraints such as available disk space and whether an isolation approach needs additional components.
- Produce a factual environment/workspace baseline for the Phase 0 decisions.

**Explicit exclusions:**

- Do not create application code.
- Do not install, upgrade or uninstall packages/tools.
- Do not change environment variables or machine settings.
- Do not choose the final technology stack or LLM model yet.
- Do not modify existing project files or overwrite an existing repository.

**Acceptance criteria:**

1. The project workspace/repository state is accurately described.
2. Relevant OS, hardware and toolchain facts are recorded with versions where available.
3. Unknown or inaccessible facts are explicitly marked unknown rather than guessed.
4. No existing files, settings or tool installations have been modified.
5. The findings are sufficient to proceed to the requirement traceability and technology-comparison tasks in Phase 0.

**Expected output:** A short factual reconnaissance record, to be added to the project documentation once the repository/documentation structure is established. This task does not implement any Study Buddy feature.

This is the correct first task because local LLM selection, compiler support, code isolation, framework choice and local data strategy all depend on the actual development environment. Starting with a large application scaffold before knowing these constraints would create avoidable rework.

---

# 11. Operating agreement for the continuing project

The central engineering workflow will be:

```text
Inspect actual project state
        |
        v
Identify the next dependency-ready task
        |
        v
Define one objective, boundaries and acceptance criteria
        |
        v
Prepare one repository-specific Antigravity prompt
        |
        v
Implement only that task
        |
        v
Inspect the diff and run the required tests
        |
        v
Manually verify the real behavior where applicable
        |
        v
Update the relevant documentation
        |
        v
Create a stable Git checkpoint
        |
        v
Mark the task Verified and select the next task
```

The assistant's role is to act as the central technical planner and reviewer: preserve the proposal, maintain the dependency plan, inspect current project evidence before producing prompts, prevent unnecessary rewrites, challenge technically weak implementations, require test evidence and update the plan when a genuine constraint justifies a change.

This does **not** mean assuming permanent knowledge of code that has not been shown or inspected. In every new development conversation, the repository and its current documentation must be examined before an implementation prompt is written.

## Final definition of project completion

Study Buddy is complete only when every original proposal requirement has an honest `Verified` status or a limitation explicitly accepted by the project owner; C++, Python and Java work through the intended shared architecture; the local LLM and code-execution workflows meet their documented constraints; permanent and temporary chat behavior is correct; every learning module contributes appropriate evidence; the profile distinguishes conceptual and practical skill dimensions; recommendations and all revision modes use real history; the dashboard reflects actual data; the unified workspace and themes work; local/offline operation and data recovery are verified; and repository documentation accurately describes the working application.

**The amount of code generated is not a measure of progress. Verified, integrated functionality is.**
