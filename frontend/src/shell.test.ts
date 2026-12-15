import test from "node:test";
import assert from "node:assert/strict";
import { APP_ROUTES, matchRoute } from "./routes.ts";
import { getInitialTheme, resolveTheme, saveTheme, THEME_STORAGE_KEY } from "./theme.ts";
import {
  ApiError,
  createLocalBackup,
  createAssessmentSession,
  submitAssessmentAnswer,
  completeAssessmentSession,
  listPracticalChallenges,
  createChallengeSession,
  submitChallengeSolution,
  ensureLocalStudentAndSettings,
  fetchLearningAnalyticsOverview,
  fetchPersonalizedRevisionQueue,
  fetchRevisionCatalog,
  fetchRevisionSheet,
  fetchRuntimeSettings,
  parseApiErrorResponse,
  patchSettings,
  patchStudent,
  recordRevisionActivity,
  requestPersonalizedRevisionExplain,
  requestRevisionAISummary,
  resetInitLock,
  resetStudentSettings,
  runAiDiagnosticTest,
} from "./api/client.ts";
import {
  buildRevisionCodingLabHandoff,
  buildRevisionIdempotencyKey,
  formatPersonalizedFocusMode,
  formatPersonalizedLanguageScope,
  formatPersonalizedReasonCode,
  formatPersonalizedSuppressionReason,
  formatPersonalizedTierLabel,
  formatRevisionFallbackReason,
  formatRevisionMasteryBadge,
} from "./revisionHelpers.ts";
import {
  formatAnalyticsDelta,
  formatAnalyticsLanguageScope,
  formatAnalyticsPercent,
  formatAnalyticsWindowLabel,
  formatEvidenceTrendLabel,
} from "./analyticsHelpers.ts";
import {
  formatBackupSize,
  validateDisplayName,
  validateSafeDirPreference,
} from "./settingsHelpers.ts";
import {
  loadingBackendState,
  offlineBackendState,
  onlineBackendState,
} from "./healthState.ts";

test("7-tab primary nav + settings routes are defined and legacy routes redirect cleanly", async () => {
  const { PRIMARY_NAV_ROUTES, resolveLegacyRedirect } = await import("./routes.ts");
  assert.equal(APP_ROUTES.length, 9);
  assert.equal(PRIMARY_NAV_ROUTES.length, 8);
  assert.deepEqual(
    PRIMARY_NAV_ROUTES.map((r) => [r.path, r.label]),
    [
      ["/", "AI Tutor"],
      ["/chat-history", "Chat History"],
      ["/pdfs", "PDFs"],
      ["/assessments", "Assessments"],
      ["/weakness-lab", "Weakness Lab"],
      ["/coding-lab", "Coding Lab"],
      ["/code-library", "Code Library"],
      ["/analytics", "Profile & Analytics"],
    ],
  );
  for (const r of APP_ROUTES) {
    assert.equal(matchRoute(r.path)?.label, r.label);
  }
  assert.equal(matchRoute("/pdfs")?.mode, "pdfs");
  assert.equal(resolveLegacyRedirect("/tutor"), "/");
  assert.equal(resolveLegacyRedirect("/topics/python-loops"), "/");
  assert.equal(resolveLegacyRedirect("/profile"), "/analytics");
  assert.equal(matchRoute("/topics/")?.label, "AI Tutor");
  assert.equal(matchRoute("/unknown-route"), null);
});

test("theme persistence respects saved choice and falls back to system preference", () => {
  const store = new Map<string, string>();
  const mockStorage = {
    getItem: (k: string) => store.get(k) ?? null,
    setItem: (k: string, v: string) => { store.set(k, v); },
  };

  assert.equal(getInitialTheme(mockStorage, false), "light");
  assert.equal(getInitialTheme(mockStorage, true), "dark");

  saveTheme("dark", mockStorage);
  assert.equal(store.get(THEME_STORAGE_KEY), "dark");
  assert.equal(getInitialTheme(mockStorage, false), "dark");
});

test("backend health state transitions handle loading, online, and offline", () => {
  const loading = loadingBackendState();
  assert.equal(loading.kind, "loading");
  assert.equal(loading.health, null);

  const offline = offlineBackendState("Failed to fetch");
  assert.equal(offline.kind, "offline");
  assert.equal(offline.errorMessage, "Failed to fetch");

  const online = onlineBackendState({
    status: "ok",
    app: "Study Buddy API",
    version: "0.1.0",
    database_path: "C:\\Users\\HISSAN\\AppData\\Local\\StudyBuddy\\data\\study_buddy.db",
    database_configured: true,
  });
  assert.equal(online.kind, "online");
  assert.equal(online.health?.status, "ok");
});

test("resolveTheme handles system, light, and dark preferences", () => {
  assert.equal(resolveTheme("system", true), "dark");
  assert.equal(resolveTheme("system", false), "light");
  assert.equal(resolveTheme("dark", false), "dark");
  assert.equal(resolveTheme("light", true), "light");
});

test("ensureLocalStudentAndSettings creates student on 404 and deduplicates concurrent calls", async () => {
  resetInitLock();
  let postCount = 0;
  const mockFetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    if (url.endsWith("/api/student") && method === "GET") {
      return new Response(JSON.stringify({ detail: "Not found" }), { status: 404 });
    }
    if (url.endsWith("/api/student") && method === "POST") {
      postCount += 1;
      return new Response(
        JSON.stringify({ id: "s1", display_name: "Student", is_active: true, created_at: "2026-12-06T00:00:00Z", updated_at: "2026-12-06T00:00:00Z" }),
        { status: 201 }
      );
    }
    if (url.endsWith("/api/settings") && method === "GET") {
      return new Response(
        JSON.stringify({
          id: "set1",
          student_id: "s1",
          theme: "light",
          preferred_explanation_style: "balanced",
          preferred_difficulty: "beginner",
          preferred_language: "python",
          workspace_dir: null,
          backup_dir: null,
          created_at: "2026-12-06T00:00:00Z",
          updated_at: "2026-12-06T00:00:00Z",
        }),
        { status: 200 }
      );
    }
    throw new Error(`Unexpected call: ${method} ${url}`);
  }) as typeof fetch;

  const [a, b] = await Promise.all([
    ensureLocalStudentAndSettings("http://127.0.0.1:8000", mockFetch),
    ensureLocalStudentAndSettings("http://127.0.0.1:8000", mockFetch),
  ]);
  assert.equal(postCount, 1);
  assert.equal(a.student.id, "s1");
  assert.equal(b.settings.theme, "light");
});

test("patchSettings throws ApiError on failed save", async () => {
  const failingFetch = (async () =>
    new Response(JSON.stringify({ detail: "Validation error" }), { status: 422 })) as typeof fetch;

  await assert.rejects(
    () => patchSettings({ theme: "dark" }, "http://127.0.0.1:8000", failingFetch),
    (err: unknown) => err instanceof ApiError && err.status === 422
  );
});

import { getLearningPathContext } from "./learningPath.ts";

test("getLearningPathContext handles first, middle, and last topic boundaries", () => {
  const topics = [
    { id: "1", slug: "t1", title: "T1", description: "", difficulty_level: "beginner" as const, sort_order: 1, language_slug: null, subtopic_count: 1, prerequisite_count: 0 },
    { id: "2", slug: "t2", title: "T2", description: "", difficulty_level: "beginner" as const, sort_order: 2, language_slug: "python", subtopic_count: 1, prerequisite_count: 1 },
    { id: "3", slug: "t3", title: "T3", description: "", difficulty_level: "intermediate" as const, sort_order: 3, language_slug: "python", subtopic_count: 0, prerequisite_count: 1 },
  ];
  const first = getLearningPathContext(topics, "t1");
  assert.equal(first?.index, 0);
  assert.equal(first?.previous, null);
  assert.equal(first?.next?.slug, "t2");

  const mid = getLearningPathContext(topics, "t2");
  assert.equal(mid?.previous?.slug, "t1");
  assert.equal(mid?.next?.slug, "t3");

  const last = getLearningPathContext(topics, "t3");
  assert.equal(last?.previous?.slug, "t2");
  assert.equal(last?.next, null);
});

import {
  createConversation,
  explainConcept,
  generateLecture,
  listConversationMessages,
  listConversations,
  listLectures,
  sendConversationMessage,
  summarizeConversation,
  type ChatMessageResponse,
  type ConversationSummaryResponse,
  type GeneratedLectureResponse,
} from "./api/client.ts";
import {
  classifyTutorError,
  extractLectureSections,
  prependSummaryPreservingHistory,
  sortMessagesChronologically,
  validateConversationTitle,
  validateMessageInput,
  validateQuestionInput,
} from "./tutorState.ts";

test("tutor validation helpers reject empty and oversized inputs", () => {
  assert.ok(validateQuestionInput("   ") !== null);
  assert.equal(validateQuestionInput("What is a pointer?"), null);
  assert.ok(validateConversationTitle("") !== null);
  assert.equal(validateConversationTitle("Pointers Q&A"), null);
  assert.ok(validateMessageInput("  ") !== null);
  assert.equal(validateMessageInput("Can you give an example?"), null);
});

test("classifyTutorError maps busy, unavailable, validation, and offline errors", () => {
  assert.equal(classifyTutorError(new ApiError(429, "Busy", "ai_busy")).kind, "busy");
  assert.equal(classifyTutorError(new ApiError(503, "Offline", "ai_unavailable")).kind, "unavailable");
  assert.equal(classifyTutorError(new ApiError(422, "Invalid")).kind, "validation");
  assert.equal(classifyTutorError(new TypeError("Failed to fetch")).kind, "offline");
});

test("explainConcept sends POST /api/tutor/explain and parses structured error detail", async () => {
  const mockFetch = (async (url: string, init?: RequestInit) => {
    assert.equal(url, "http://127.0.0.1:8000/api/tutor/explain");
    assert.equal(init?.method, "POST");
    return new Response(
      JSON.stringify({
        task_family: "concept_explanation",
        validation_status: "valid",
        provenance: {
          task_family: "concept_explanation",
          template_id: "tutor_explain",
          template_version: 1,
          model: "qwen2.5-coder:7b",
          provider: "ollama",
          generated_at: "2026-12-07T10:00:00Z",
          topic_slug: "python-variables",
          concept_slug: null,
        },
        summary_text: "Variables bind names to objects.",
        structured_items: ["Use descriptive names"],
        error_message: null,
      }),
      { status: 200, headers: { "Content-Type": "application/json" } },
    );
  }) as typeof fetch;

  const res = await explainConcept(
    { topic_slug: "python-variables", question: "What is a variable?" },
    "http://127.0.0.1:8000",
    mockFetch,
  );
  assert.equal(res.summary_text, "Variables bind names to objects.");

  const errorFetch = (async () =>
    new Response(
      JSON.stringify({ detail: { error_code: "ai_busy", message: "Another AI request is in progress." } }),
      { status: 429, headers: { "Content-Type": "application/json" } },
    )) as typeof fetch;

  await assert.rejects(
    () =>
      explainConcept(
        { topic_slug: "python-variables", question: "What is a variable?" },
        "http://127.0.0.1:8000",
        errorFetch,
      ),
    (err: unknown) => err instanceof ApiError && err.status === 429 && err.errorCode === "ai_busy",
  );
});

test("lecture generation, retrieval, and section extraction work together", async () => {
  const lecture: GeneratedLectureResponse = {
    id: "lec-1",
    topic_id: "top-1",
    difficulty_level: "beginner",
    content: {
      explanation: "Loops repeat work.",
      examples: ["for i in range(3): print(i)"],
      common_mistakes: ["Off-by-one bounds"],
      summary: "Use for-loops for known ranges.",
    },
    provenance: {
      task_family: "lecture_generation",
      template_id: "lecture_generate",
      template_version: 1,
      model: "qwen2.5-coder:7b",
      provider: "ollama",
      generated_at: "2026-12-07T10:00:00Z",
      topic_slug: "python-loops",
      concept_slug: null,
    },
    created_at: "2026-12-07T10:00:00Z",
  };

  const mockFetch = (async (url: string, init?: RequestInit) => {
    if (init?.method === "POST") {
      return new Response(JSON.stringify(lecture), { status: 201 });
    }
    assert.ok(url.includes("topic_slug=python-loops"));
    return new Response(JSON.stringify([lecture]), { status: 200 });
  }) as typeof fetch;

  const created = await generateLecture(
    { topic_slug: "python-loops", difficulty_level: "beginner" },
    "http://127.0.0.1:8000",
    mockFetch,
  );
  assert.equal(created.id, "lec-1");

  const list = await listLectures("python-loops", "http://127.0.0.1:8000", mockFetch);
  assert.equal(list.length, 1);

  const sections = extractLectureSections(list[0]);
  assert.equal(sections.explanation, "Loops repeat work.");
  assert.deepEqual(sections.examples, ["for i in range(3): print(i)"]);
  assert.deepEqual(sections.commonMistakes, ["Off-by-one bounds"]);
  assert.equal(sections.summary, "Use for-loops for known ranges.");
});

test("permanent topic chat ordering, turns, and summary history preservation", async () => {
  const msgs: ChatMessageResponse[] = [
    {
      id: "m2",
      conversation_id: "c1",
      role: "assistant",
      content: "Second",
      provenance: null,
      created_at: "2026-12-07T10:01:00Z",
    },
    {
      id: "m1",
      conversation_id: "c1",
      role: "user",
      content: "First",
      provenance: null,
      created_at: "2026-12-07T10:00:00Z",
    },
  ];
  const sorted = sortMessagesChronologically(msgs);
  assert.deepEqual(
    sorted.map((m) => m.id),
    ["m1", "m2"],
  );

  const s1: ConversationSummaryResponse = {
    id: "s1",
    conversation_id: "c1",
    summary_text: "First summary",
    provenance: {
      task_family: "summary_revision",
      template_id: "chat_summarize",
      template_version: 1,
      model: "qwen2.5-coder:7b",
      provider: "ollama",
      generated_at: "2026-12-07T10:02:00Z",
      topic_slug: null,
      concept_slug: null,
    },
    created_at: "2026-12-07T10:02:00Z",
  };
  const s2: ConversationSummaryResponse = { ...s1, id: "s2", summary_text: "Second summary" };
  const combined = prependSummaryPreservingHistory([s1], s2);
  assert.deepEqual(
    combined.map((s) => s.id),
    ["s2", "s1"],
  );

  const mockFetch = (async (url: string, init?: RequestInit) => {
    if (url.endsWith("/conversations") && init?.method === "POST") {
      return new Response(
        JSON.stringify({
          id: "c1",
          topic_id: "t1",
          title: "Loops Chat",
          created_at: "2026-12-07T10:00:00Z",
          updated_at: "2026-12-07T10:00:00Z",
        }),
        { status: 201 },
      );
    }
    if (url.endsWith("/conversations")) {
      return new Response(JSON.stringify([]), { status: 200 });
    }
    if (url.endsWith("/messages") && init?.method === "POST") {
      return new Response(
        JSON.stringify({ user_message: msgs[1], assistant_message: msgs[0] }),
        { status: 201 },
      );
    }
    if (url.endsWith("/messages")) {
      return new Response(JSON.stringify(msgs), { status: 200 });
    }
    if (url.endsWith("/summary")) {
      return new Response(JSON.stringify(s1), { status: 201 });
    }
    return new Response("Not found", { status: 404 });
  }) as typeof fetch;

  const conv = await createConversation(
    { topic_slug: "python-loops", title: "Loops Chat" },
    "http://127.0.0.1:8000",
    mockFetch,
  );
  assert.equal(conv.id, "c1");
  assert.deepEqual(await listConversations(undefined, "http://127.0.0.1:8000", mockFetch), []);
  assert.equal((await listConversationMessages("c1", "http://127.0.0.1:8000", mockFetch)).length, 2);
  const turn = await sendConversationMessage("c1", { content: "First" }, "http://127.0.0.1:8000", mockFetch);
  assert.equal(turn.assistant_message.id, "m2");
  const summary = await summarizeConversation("c1", "http://127.0.0.1:8000", mockFetch);
  assert.equal(summary.summary_text, "First summary");
});

import {
  tempChatApproveInsights,
  tempChatExtractInsights,
  tempChatReply,
} from "./api/client.ts";
import {
  MAX_TEMP_CHAT_TURNS,
  boundTempChatHistory,
  toggleInsightSelection,
} from "./tutorState.ts";

test("boundTempChatHistory caps ephemeral turns at MAX_TEMP_CHAT_TURNS", () => {
  const turns = Array.from({ length: 25 }, (_, i) => ({ role: "user" as const, content: `msg-${i}` }));
  const bounded = boundTempChatHistory(turns);
  assert.equal(bounded.length, MAX_TEMP_CHAT_TURNS);
  assert.equal(bounded[0].content, "msg-5");
  assert.equal(bounded[bounded.length - 1].content, "msg-24");
});

test("toggleInsightSelection adds and removes individual insights", () => {
  let selected: string[] = [];
  selected = toggleInsightSelection(selected, "Understands loops");
  assert.deepEqual(selected, ["Understands loops"]);
  selected = toggleInsightSelection(selected, "Needs off-by-one practice");
  assert.deepEqual(selected, ["Understands loops", "Needs off-by-one practice"]);
  selected = toggleInsightSelection(selected, "Understands loops");
  assert.deepEqual(selected, ["Needs off-by-one practice"]);
});

test("tempChatReply, tempChatExtractInsights, and tempChatApproveInsights call stateless endpoints", async () => {
  const mockFetch = (async (url: string, init?: RequestInit) => {
    assert.equal(init?.method, "POST");
    if (url.endsWith("/api/temp-chat/reply")) {
      return new Response(
        JSON.stringify({
          task_family: "conversation_response",
          validation_status: "valid",
          provenance: {
            task_family: "conversation_response",
            template_id: "temp_chat_reply",
            template_version: 1,
            model: "qwen2.5-coder:7b",
            provider: "ollama",
            generated_at: "2026-12-07T10:00:00Z",
            topic_slug: null,
            concept_slug: null,
          },
          summary_text: "Ephemeral answer.",
          structured_items: [],
          error_message: null,
        }),
        { status: 200 },
      );
    }
    if (url.endsWith("/api/temp-chat/extract-insights")) {
      return new Response(
        JSON.stringify({
          task_family: "summary_revision",
          validation_status: "valid",
          provenance: {
            task_family: "summary_revision",
            template_id: "temp_chat_extract_insights",
            template_version: 1,
            model: "qwen2.5-coder:7b",
            provider: "ollama",
            generated_at: "2026-12-07T10:00:00Z",
            topic_slug: null,
            concept_slug: null,
          },
          summary_text: "Insights",
          structured_items: ["Understands loops"],
          error_message: null,
        }),
        { status: 200 },
      );
    }
    if (url.endsWith("/api/temp-chat/approve-insights")) {
      return new Response(
        JSON.stringify({
          id: "ev-1",
          event_type: "tutor.temporary_chat.signal_approved",
          source_module: "temp_chat",
          evidence_origin: "approved_chat_signal",
          recorded_at: "2026-12-07T10:01:00Z",
          details: { approval_status: "approved", approved_insights: ["Understands loops"] },
        }),
        { status: 201 },
      );
    }
    return new Response("Not found", { status: 404 });
  }) as typeof fetch;

  const reply = await tempChatReply({ message: "Hi", history: [] }, "http://127.0.0.1:8000", mockFetch);
  assert.equal(reply.summary_text, "Ephemeral answer.");

  const extracted = await tempChatExtractInsights(
    { history: [{ role: "user", content: "Hi" }] },
    "http://127.0.0.1:8000",
    mockFetch,
  );
  assert.deepEqual(extracted.structured_items, ["Understands loops"]);

  const approved = await tempChatApproveInsights(
    { idempotency_key: "k1", insights: ["Understands loops"] },
    "http://127.0.0.1:8000",
    mockFetch,
  );
  assert.equal(approved.event_type, "tutor.temporary_chat.signal_approved");
});

test("learning profile API client functions handle responses, filters, and errors", async () => {
  const {
    getLearningProfile,
    getProfileConcepts,
    getProfileConceptDetail,
    getProfileMistakes,
    getProfileHistory,
    recomputeLearningProfile,
  } = await import("./api/client.ts");

  const mockFetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (url.endsWith("/api/profile") && init?.method === "GET") {
      return new Response(
        JSON.stringify({
          student_id: "s1",
          overall_progress_pct: 40.0,
          theoretical_score: 0.8,
          practical_score: 0.6,
          confidence_level: "medium",
          derivation_status: "completed",
          derivation_error: null,
          rule_version: "v1",
          last_derived_at: null,
          strengths: ["conceptual_understanding"],
          weaknesses: [],
          skill_dimensions: [],
        }),
        { status: 200 },
      );
    }
    if (url.includes("/api/profile/concepts?")) {
      assert.ok(url.includes("language_slug=python"));
      assert.ok(url.includes("mastery_state=developing"));
      return new Response(JSON.stringify([]), { status: 200 });
    }
    if (url.endsWith("/api/profile/concepts/c1")) {
      return new Response(JSON.stringify({ concept_id: "c1", records: [], supporting_evidence: [] }), { status: 200 });
    }
    if (url.includes("/api/profile/mistakes")) {
      return new Response(JSON.stringify([]), { status: 200 });
    }
    if (url.includes("/api/profile/history")) {
      return new Response(JSON.stringify([]), { status: 200 });
    }
    if (url.endsWith("/api/profile/recompute") && init?.method === "POST") {
      return new Response(
        JSON.stringify({
          student_id: "s1",
          overall_progress_pct: 40.0,
          theoretical_score: 0.8,
          practical_score: 0.6,
          confidence_level: "medium",
          derivation_status: "completed",
          derivation_error: null,
          rule_version: "v1",
          last_derived_at: null,
          strengths: [],
          weaknesses: [],
          skill_dimensions: [],
        }),
        { status: 200 },
      );
    }
    return new Response(JSON.stringify({ detail: "Not found" }), { status: 404 });
  }) as typeof fetch;

  const prof = await getLearningProfile("http://127.0.0.1:8000", mockFetch);
  assert.equal(prof.overall_progress_pct, 40.0);

  const concepts = await getProfileConcepts(
    { language_slug: "python", mastery_state: "developing", limit: 10, offset: 0 },
    "http://127.0.0.1:8000",
    mockFetch,
  );
  assert.deepEqual(concepts, []);

  const detail = await getProfileConceptDetail("c1", "http://127.0.0.1:8000", mockFetch);
  assert.equal(detail.concept_id, "c1");

  assert.deepEqual(await getProfileMistakes(20, 0, "http://127.0.0.1:8000", mockFetch), []);
  assert.deepEqual(await getProfileHistory(20, 0, "http://127.0.0.1:8000", mockFetch), []);

  const recomp = await recomputeLearningProfile("http://127.0.0.1:8000", mockFetch);
  assert.equal(recomp.derivation_status, "completed");

  await assert.rejects(() => getProfileConceptDetail("missing", "http://127.0.0.1:8000", mockFetch));
});

test("recommendations route and typed API client functions", async () => {
  const recRoute = matchRoute("/recommendations");
  assert.ok(recRoute);
  assert.equal(recRoute.path, "/");
  assert.equal(recRoute.label, "AI Tutor");

  const {
    fetchRecommendations,
    refreshRecommendations,
    actOnRecommendation,
    explainRecommendation,
  } = await import("./api/client.ts");

  const originalFetch = globalThis.fetch;
  try {
    const mockItem = {
      id: "rec-1",
      student_id: "stu-1",
      category: "cold_start",
      target_type: "topic",
      target_id: "top-1",
      target_slug: "py-basics",
      language_slug: "python",
      activity_type: "lecture",
      recommended_difficulty: "beginner",
      priority_score: 0.65,
      rule_id: "cold_start_v1",
      rule_version: "v1",
      reason_summary: "Starting point.",
      evidence_refs: [],
      status: "active",
      deferred_until: null,
      created_at: "2026-12-07T00:00:00Z",
      updated_at: "2026-12-07T00:00:00Z",
    };

    globalThis.fetch = (async (url: string | URL | Request, init?: RequestInit) => {
      const u = String(url);
      if (u.endsWith("/api/recommendations") && (!init || init.method === undefined)) {
        return new Response(JSON.stringify({ student_id: "stu-1", rule_version: "v1", refreshed_at: null, items: [mockItem] }), { status: 200 });
      }
      if (u.endsWith("/api/recommendations/refresh")) {
        return new Response(JSON.stringify({ student_id: "stu-1", rule_version: "v1", refreshed_at: null, items: [mockItem] }), { status: 200 });
      }
      if (u.endsWith("/api/recommendations/rec-1/action")) {
        const body = JSON.parse(String(init?.body ?? "{}"));
        assert.equal(body.action, "defer");
        assert.equal(body.defer_hours, 48);
        return new Response(JSON.stringify({ ...mockItem, status: "deferred" }), { status: 200 });
      }
      if (u.endsWith("/api/recommendations/rec-1/explain")) {
        return new Response(JSON.stringify({ id: "rec-1", explanation: "Fallback text", source: "deterministic_fallback" }), { status: 200 });
      }
      return new Response("Not Found", { status: 404 });
    }) as typeof fetch;

    const listRes = await fetchRecommendations("http://127.0.0.1:8000");
    assert.equal(listRes.items.length, 1);
    assert.equal(listRes.items[0].target_slug, "py-basics");

    const refRes = await refreshRecommendations("http://127.0.0.1:8000");
    assert.equal(refRes.items.length, 1);

    const actRes = await actOnRecommendation("http://127.0.0.1:8000", "rec-1", "defer", 48);
    assert.equal(actRes.status, "deferred");

    const expRes = await explainRecommendation("http://127.0.0.1:8000", "rec-1");
    assert.equal(expRes.source, "deterministic_fallback");
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("requestHint sends POST /api/hints/request and handles fallback, Level 4, and 409 errors", async () => {
  const { requestHint } = await import("./api/client.ts");
  const originalFetch = globalThis.fetch;
  try {
    globalThis.fetch = (async (_url: string | URL | Request, init?: RequestInit) => {
      const body = JSON.parse(String(init?.body ?? "{}"));
      if (body.requested_level === 2 && !body.confirm_solution_reveal) {
        return new Response(
          JSON.stringify({ detail: { code: "INVALID_HINT_PROGRESSION", message: "Cannot jump to hint level 2." } }),
          { status: 409 }
        );
      }
      if (body.requested_level === 4 && body.confirm_solution_reveal) {
        return new Response(
          JSON.stringify({
            hint_text: "Step-by-step guided solution",
            level: 4,
            category: body.category,
            source: "deterministic_fallback",
            personalized: body.personalized,
            solution_revealed: true,
            warning: "Solution revealed.",
            event_id: "ev-4",
          }),
          { status: 200 }
        );
      }
      return new Response(
        JSON.stringify({
          hint_text: "Gentle nudge",
          level: 1,
          category: body.category,
          source: "ai",
          personalized: body.personalized,
          solution_revealed: false,
          warning: null,
          event_id: "ev-1",
        }),
        { status: 200 }
      );
    }) as typeof fetch;

    const r1 = await requestHint("http://127.0.0.1:8000", {
      category: "conceptual",
      requested_level: 1,
      personalized: true,
      problem_prompt: "What is a variable?",
    });
    assert.equal(r1.source, "ai");
    assert.equal(r1.level, 1);

    await assert.rejects(
      () =>
        requestHint("http://127.0.0.1:8000", {
          category: "conceptual",
          requested_level: 2,
          personalized: false,
          problem_prompt: "What is a variable?",
        }),
      /INVALID_HINT_PROGRESSION/
    );

    const r4 = await requestHint("http://127.0.0.1:8000", {
      category: "debugging",
      requested_level: 4,
      confirm_solution_reveal: true,
      personalized: true,
      code_snippet: "print(x)",
    });
    assert.equal(r4.source, "deterministic_fallback");
    assert.equal(r4.solution_revealed, true);
    assert.ok(r4.warning);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("fetchCodingLabStatus and executeCodingLab handle Python, C++, stdin, errors, and 503 unavailable", async () => {
  const { fetchCodingLabStatus, executeCodingLab } = await import("./api/client.ts");
  const originalFetch = globalThis.fetch;
  try {
    globalThis.fetch = (async (url: string | URL | Request, init?: RequestInit) => {
      const u = String(url);
      if (u.endsWith("/api/coding-lab/status")) {
        return new Response(
          JSON.stringify({
            available: false,
            runtime: null,
            reason: "No hardened container runtime installed.",
            supported_languages: ["python", "cpp"],
            limits: { max_code_bytes: 32768 },
          }),
          { status: 200 }
        );
      }
      if (u.endsWith("/api/coding-lab/execute")) {
        const body = JSON.parse(String(init?.body ?? "{}"));
        if (body.language_slug === "python" && body.stdin === "42") {
          return new Response(
            JSON.stringify({
              status: "passed",
              stdout: "42\n",
              stderr: "",
              exit_code: 0,
              duration_ms: 15,
              error_message: null,
              event_id: "ev-py",
            }),
            { status: 200 }
          );
        }
        if (body.language_slug === "cpp") {
          return new Response(
            JSON.stringify({
              status: "compile_error",
              stdout: "",
              stderr: "error: expected ';'",
              exit_code: 1,
              duration_ms: 12,
              error_message: "Compilation failed.",
              event_id: "ev-cpp",
            }),
            { status: 200 }
          );
        }
        return new Response(
          JSON.stringify({ detail: { code: "SANDBOX_UNAVAILABLE", message: "Sandbox unavailable." } }),
          { status: 503 }
        );
      }
      return new Response("Not Found", { status: 404 });
    }) as typeof fetch;

    const st = await fetchCodingLabStatus("http://127.0.0.1:8000");
    assert.equal(st.available, false);
    assert.deepEqual(st.supported_languages, ["python", "cpp"]);

    const pyRes = await executeCodingLab("http://127.0.0.1:8000", {
      language_slug: "python",
      code: "print(input())",
      stdin: "42",
      idempotency_key: "k1",
    });
    assert.equal(pyRes.status, "passed");
    assert.equal(pyRes.stdout, "42\n");

    const cppRes = await executeCodingLab("http://127.0.0.1:8000", {
      language_slug: "cpp",
      code: "int main(){",
      idempotency_key: "k2",
    });
    assert.equal(cppRes.status, "compile_error");

    await assert.rejects(
      () =>
        executeCodingLab("http://127.0.0.1:8000", {
          language_slug: "python",
          code: "print(1)",
          stdin: "",
          idempotency_key: "k3",
        }),
      /SANDBOX_UNAVAILABLE/
    );
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("code library API client supports CRUD, search/filter query params, and error handling", async () => {
  const {
    fetchCodeLibrary,
    createCodeLibraryEntry,
    updateCodeLibraryEntry,
    deleteCodeLibraryEntry,
  } = await import("./api/client.ts");

  const originalFetch = globalThis.fetch;
  try {
    const sample = {
      id: "entry-1",
      student_id: "stu-1",
      title: "Loop Demo",
      description: "Basic loop",
      language_slug: "python",
      code: "for i in range(3): print(i)",
      tags: ["loops"],
      topic_id: null,
      concept_id: null,
      created_at: "2026-12-07T00:00:00Z",
      updated_at: "2026-12-07T00:00:00Z",
    };

    globalThis.fetch = (async (url: string | URL | Request, init?: RequestInit) => {
      const u = String(url);
      if (u.includes("/api/code-library?") && (!init || init.method === undefined)) {
        assert.ok(u.includes("q=loop"));
        assert.ok(u.includes("language_slug=python"));
        return new Response(JSON.stringify({ student_id: "stu-1", items: [sample] }), { status: 200 });
      }
      if (u.endsWith("/api/code-library") && init?.method === "POST") {
        const body = JSON.parse(String(init.body ?? "{}"));
        assert.equal(body.language_slug, "cpp");
        return new Response(JSON.stringify({ ...sample, id: "entry-2", language_slug: "cpp", title: body.title }), { status: 201 });
      }
      if (u.endsWith("/api/code-library/entry-1") && init?.method === "PATCH") {
        return new Response(JSON.stringify({ ...sample, title: "Updated" }), { status: 200 });
      }
      if (u.endsWith("/api/code-library/entry-1") && init?.method === "DELETE") {
        return new Response(null, { status: 204 });
      }
      return new Response(JSON.stringify({ detail: { code: "CODE_ENTRY_NOT_FOUND" } }), { status: 404 });
    }) as typeof fetch;

    const listRes = await fetchCodeLibrary("http://127.0.0.1:8000", { q: "loop", language_slug: "python" });
    assert.equal(listRes.items.length, 1);

    const created = await createCodeLibraryEntry("http://127.0.0.1:8000", {
      title: "C++ Main",
      language_slug: "cpp",
      code: "int main(){return 0;}",
    });
    assert.equal(created.language_slug, "cpp");

    const updated = await updateCodeLibraryEntry("http://127.0.0.1:8000", "entry-1", { title: "Updated" });
    assert.equal(updated.title, "Updated");

    await deleteCodeLibraryEntry("http://127.0.0.1:8000", "entry-1");

    await assert.rejects(
      () => deleteCodeLibraryEntry("http://127.0.0.1:8000", "missing"),
      /CODE_ENTRY_NOT_FOUND/
    );
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("cross-language route, API client, mapping/mastery formatting, and Coding Lab handoff", async () => {
  const { matchRoute } = await import("./routes.ts");
  assert.equal(matchRoute("/cross-language")?.path, "/");

  const {
    fetchCrossLanguageConcepts,
    compareCrossLanguageConcept,
  } = await import("./api/client.ts");
  const {
    formatMasteryBadge,
    formatMappingLabel,
    buildCodingLabHandoff,
  } = await import("./crossLanguageHelpers.ts");

  // Mapping status and absent mastery formatting (never fabricated)
  assert.equal(formatMappingLabel("complete"), "Python + C++ mapped");
  assert.equal(formatMappingLabel("partial"), "Partial mapping");
  assert.equal(formatMappingLabel("unmapped"), "Unmapped concept");
  assert.equal(
    formatMasteryBadge({ mastery_state: "insufficient_evidence", mastery_score: 0, evidence_count: 0 }),
    "No evidence yet"
  );
  assert.equal(
    formatMasteryBadge({ mastery_state: "proficient", mastery_score: 0.85, evidence_count: 4 }),
    "proficient (85%, 4 evidence)"
  );

  // Client-side distinct language validation
  await assert.rejects(
    () =>
      compareCrossLanguageConcept("http://127.0.0.1:8000", {
        concept_slug: "concept-variables-and-data-types",
        source_language: "python",
        target_language: "python",
      }),
    /distinct/
  );

  const sampleComparison = {
    concept: { id: "c1", slug: "concept-variables-and-data-types", title: "Variables and Data Types", description: "Named storage." },
    source_language: "python" as const,
    target_language: "cpp" as const,
    mapping_status: "complete" as const,
    mapping_notes: null,
    generation_source: "fallback" as const,
    fallback_reason: "ai_unavailable" as const,
    provenance: null,
    personalization: {
      anchor_language: "python" as const,
      mastery_by_language: {
        conceptual: { mastery_state: "insufficient_evidence", mastery_score: 0, evidence_count: 0 },
        python: { mastery_state: "proficient", mastery_score: 0.85, evidence_count: 4 },
        cpp: { mastery_state: "insufficient_evidence", mastery_score: 0, evidence_count: 0 },
      },
      recurring_mistakes_by_language: { python: [], cpp: [] },
      personalization_note: "Bridging from Python to C++.",
    },
    neutral_overview: "Variables bind names to values.",
    languages: {
      python: {
        language_slug: "python" as const,
        topic_slug: "python-variables-and-types",
        topic_title: "Variables & Types (Python)",
        explanation: "Dynamic typing.",
        code_example: "x = 5\npi: float = 3.14",
        example_notes: "Optional hints.",
        common_mistakes: [],
      },
      cpp: {
        language_slug: "cpp" as const,
        topic_slug: "cpp-variables-and-types",
        topic_title: "Variables & Types (C++)",
        explanation: "Static typing.",
        code_example: "int x = 5;\nconst double pi = 3.14;",
        example_notes: "Initialize before use.",
        common_mistakes: [],
      },
    },
    syntax_differences: [{ aspect: "Types", python: "Dynamic", cpp: "Static" }],
    semantic_differences: [{ aspect: "Division", python: "2.5", cpp: "2" }],
  };

  // Coding Lab handoff preserves language and code
  const cppHandoff = buildCodingLabHandoff(sampleComparison, "cpp");
  assert.equal(cppHandoff.language_slug, "cpp");
  assert.equal(cppHandoff.code, "int x = 5;\nconst double pi = 3.14;");
  assert.ok(cppHandoff.title.includes("C++20"));

  const originalFetch = globalThis.fetch;
  try {
    globalThis.fetch = (async (url: string | URL | Request, init?: RequestInit) => {
      const u = String(url);
      if (u.includes("/api/cross-language/concepts")) {
        assert.ok(u.includes("q=var"));
        assert.ok(u.includes("mapping_status=complete"));
        return new Response(
          JSON.stringify({
            concepts: [
              {
                id: "c1",
                slug: "concept-variables-and-data-types",
                title: "Variables and Data Types",
                description: "Named storage.",
                mapping_status: "complete",
                mapped_topics: { python: null, cpp: null },
                mastery_by_language: sampleComparison.personalization.mastery_by_language,
              },
            ],
          }),
          { status: 200 }
        );
      }
      if (u.endsWith("/api/cross-language/compare") && init?.method === "POST") {
        const body = JSON.parse(String(init.body ?? "{}"));
        if (body.concept_slug === "missing") {
          return new Response(JSON.stringify({ detail: { code: "CONCEPT_NOT_FOUND" } }), { status: 404 });
        }
        return new Response(JSON.stringify(sampleComparison), { status: 200 });
      }
      return new Response("not found", { status: 404 });
    }) as typeof fetch;

    const listRes = await fetchCrossLanguageConcepts("http://127.0.0.1:8000", {
      q: "var",
      mapping_status: "complete",
    });
    assert.equal(listRes.concepts.length, 1);

    const cmpRes = await compareCrossLanguageConcept("http://127.0.0.1:8000", {
      concept_slug: "concept-variables-and-data-types",
      source_language: "python",
      target_language: "cpp",
      use_ai: true,
    });
    assert.equal(cmpRes.generation_source, "fallback");
    assert.equal(cmpRes.fallback_reason, "ai_unavailable");

    await assert.rejects(
      () =>
        compareCrossLanguageConcept("http://127.0.0.1:8000", {
          concept_slug: "missing",
          source_language: "python",
          target_language: "cpp",
        }),
      /CONCEPT_NOT_FOUND/
    );
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("quick revision helpers, route, read-only sheet, explicit activity, and AI fallback", async () => {
  assert.equal(matchRoute("/revision")?.label, "AI Tutor");

  assert.equal(
    formatRevisionMasteryBadge({
      scope: "cpp",
      language_slug: "cpp",
      mastery_state: "insufficient_evidence",
      mastery_score: null,
      confidence_score: null,
      evidence_count: 0,
      updated_at: null,
    }),
    "No evidence yet"
  );
  assert.equal(
    formatRevisionMasteryBadge({
      scope: "python",
      language_slug: "python",
      mastery_state: "developing",
      mastery_score: 0.65,
      confidence_score: 0.5,
      evidence_count: 3,
      updated_at: "2026-12-07T10:00:00Z",
    }),
    "developing (65%, 3 evidence)"
  );
  assert.equal(formatRevisionFallbackReason("ai_unavailable"), "Local AI runtime unavailable");
  assert.equal(
    buildRevisionIdempotencyKey("topic", "cpp-variables-and-types", "abc123"),
    "rev:topic:cpp-variables-and-types:abc123"
  );

  const handoff = buildRevisionCodingLabHandoff({
    content_item_id: "ci-1",
    content_version_id: "cv-1",
    slug: "syntax-cpp-variables",
    content_type: "syntax_reference",
    title: "C++ Variable Declarations",
    language_slug: "cpp",
    body: { code: "int x = 5;" },
  });
  assert.deepEqual(handoff, {
    language_slug: "cpp",
    code: "int x = 5;",
    title: "C++ Variable Declarations",
  });
  assert.equal(
    buildRevisionCodingLabHandoff({
      content_item_id: "ci-2",
      content_version_id: "cv-2",
      slug: "lecture-neutral",
      content_type: "lecture_section",
      title: "What Is a Variable?",
      language_slug: null,
      body: { markdown: "A variable binds a name to a value." },
    }),
    null
  );

  const originalFetch = globalThis.fetch;
  let activityPostCount = 0;
  try {
    globalThis.fetch = (async (url: string | URL | Request, init?: RequestInit) => {
      const u = String(url);
      if (u.includes("/api/revision/catalog")) {
        assert.ok(u.includes("filter=suggested"));
        assert.ok(u.includes("language_slug=cpp"));
        assert.ok(u.includes("q=var"));
        return new Response(
          JSON.stringify({ items: [], total: 0, limit: 50, offset: 0 }),
          { status: 200 }
        );
      }
      if (u.includes("/api/revision/sheet")) {
        if (u.includes("slug=missing")) {
          return new Response(
            JSON.stringify({ detail: { code: "REVISION_TARGET_NOT_FOUND" } }),
            { status: 404 }
          );
        }
        return new Response(
          JSON.stringify({
            target: {
              target_type: "topic",
              target_id: "t-1",
              slug: "cpp-variables-and-types",
              title: "Variables & Types (C++)",
              description: "Static types in C++.",
              subject_slug: "programming-fundamentals",
              subject_title: "Programming Fundamentals",
              language_slug: "cpp",
              difficulty_level: "beginner",
              subtopics: [],
              learning_objectives: [],
            },
            canonical_sections: {
              recap: [],
              syntax: [],
              examples: [],
              common_mistakes: [],
              empty_sections: ["recap", "syntax", "examples", "common_mistakes"],
            },
            personalization: {
              conceptual_mastery: {
                scope: "conceptual",
                language_slug: null,
                mastery_state: "insufficient_evidence",
                mastery_score: null,
                confidence_score: null,
                evidence_count: 0,
                updated_at: null,
              },
              python_mastery: {
                scope: "python",
                language_slug: "python",
                mastery_state: "insufficient_evidence",
                mastery_score: null,
                confidence_score: null,
                evidence_count: 0,
                updated_at: null,
              },
              cpp_mastery: {
                scope: "cpp",
                language_slug: "cpp",
                mastery_state: "insufficient_evidence",
                mastery_score: null,
                confidence_score: null,
                evidence_count: 0,
                updated_at: null,
              },
              recurring_mistakes_conceptual: [],
              recurring_mistakes_python: [],
              recurring_mistakes_cpp: [],
            },
            navigation: {
              prerequisites: [],
              dependents: [],
              related_concepts: [],
              related_topics: [],
            },
            history: {
              last_revised_at: null,
              revision_count: 0,
              last_assessed_at: null,
            },
          }),
          { status: 200 }
        );
      }
      if (u.endsWith("/api/revision/activity") && init?.method === "POST") {
        activityPostCount += 1;
        return new Response(
          JSON.stringify({
            status: "created",
            event_id: "ev-1",
            recorded_at: "2026-12-07T12:00:00Z",
            outcome_status: "recorded",
          }),
          { status: 200 }
        );
      }
      if (u.endsWith("/api/revision/ai-summary") && init?.method === "POST") {
        return new Response(
          JSON.stringify({
            target_type: "topic",
            slug: "cpp-variables-and-types",
            source: "deterministic_fallback",
            is_canonical: false,
            summary_text: "Deterministic quick recap.",
            key_points: ["Review published canonical sections."],
            mistake_reminders: [],
            provenance: null,
            fallback_reason: "ai_unavailable",
          }),
          { status: 200 }
        );
      }
      return new Response("not found", { status: 404 });
    }) as typeof fetch;

    const cat = await fetchRevisionCatalog("http://127.0.0.1:8000", {
      filter: "suggested",
      language_slug: "cpp",
      q: "var",
    });
    assert.equal(cat.total, 0);

    const sheet = await fetchRevisionSheet("topic", "cpp-variables-and-types", "http://127.0.0.1:8000");
    assert.equal(sheet.target.slug, "cpp-variables-and-types");
    assert.equal(activityPostCount, 0);

    await assert.rejects(
      () => fetchRevisionSheet("topic", "missing", "http://127.0.0.1:8000"),
      /REVISION_TARGET_NOT_FOUND/
    );

    const act = await recordRevisionActivity(
      {
        target_type: "topic",
        slug: "cpp-variables-and-types",
        idempotency_key: "rev:topic:cpp-variables-and-types:1",
      },
      "http://127.0.0.1:8000"
    );
    assert.equal(act.outcome_status, "recorded");
    assert.equal(activityPostCount, 1);

    const ai = await requestRevisionAISummary(
      { target_type: "topic", slug: "cpp-variables-and-types", use_ai: true },
      "http://127.0.0.1:8000"
    );
    assert.equal(ai.source, "deterministic_fallback");
    assert.equal(ai.is_canonical, false);
    assert.equal(ai.fallback_reason, "ai_unavailable");
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("personalized revision formatting helpers render readable labels", () => {
  assert.equal(formatPersonalizedTierLabel("recurring_mistake"), "Recurring Mistake");
  assert.equal(formatPersonalizedTierLabel("weak_mastery"), "Weak Mastery");
  assert.equal(formatPersonalizedTierLabel("low_confidence_or_gap"), "Low Confidence / Gap");
  assert.equal(formatPersonalizedTierLabel("overdue_refresh"), "Due for Refresh");
  assert.equal(formatPersonalizedTierLabel("cold_start"), "Getting Started");

  assert.equal(formatPersonalizedFocusMode("mistake_remediation"), "Mistake Remediation");
  assert.equal(formatPersonalizedFocusMode("conceptual_review"), "Conceptual Review");
  assert.equal(formatPersonalizedFocusMode("practical_coding"), "Practical Coding");
  assert.equal(formatPersonalizedFocusMode("balanced_refresh"), "Balanced Refresh");

  assert.equal(formatPersonalizedLanguageScope("conceptual"), "Conceptual");
  assert.equal(formatPersonalizedLanguageScope("python"), "Python 3.12");
  assert.equal(formatPersonalizedLanguageScope("cpp"), "C++20");

  assert.equal(formatPersonalizedReasonCode("prerequisite_first"), "Prerequisite prioritized first");
  assert.equal(formatPersonalizedReasonCode("negative_event_override"), "New mistake since last revision");
  assert.equal(formatPersonalizedSuppressionReason("recently_revised"), "In 24h post-revision cooldown");
  assert.equal(formatPersonalizedSuppressionReason(null), null);
});

test("personalized revision API client supports queue filters, explain fallback, and read-only queue fetch", async () => {
  const originalFetch = globalThis.fetch;
  let activityPostCount = 0;
  let queueFetchCount = 0;

  try {
    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.includes("/api/revision/personalized/queue")) {
        queueFetchCount += 1;
        if (url.includes("language_slug=cpp")) {
          return new Response(
            JSON.stringify({
              generated_at: "2026-12-07T12:00:00Z",
              rule_version: "v1",
              is_cold_start: false,
              cooldown_hours: 24,
              items: [
                {
                  target_type: "topic",
                  target_id: "t-cpp-1",
                  slug: "cpp-variables-and-types",
                  title: "Variables and Types (C++)",
                  subject_slug: "cpp-fundamentals",
                  language_scope: "cpp",
                  focus_mode: "mistake_remediation",
                  priority_tier: "recurring_mistake",
                  priority_score: 94.5,
                  reason_summary: "Unresolved recurring mistake(s) in cpp.",
                  reason_codes: ["recurring_mistake", "prerequisite_first"],
                  evidence_summary: {
                    mastery_state: "novice",
                    mastery_score: 0.35,
                    confidence_score: 0.6,
                    evidence_count: 4,
                    unresolved_mistake_count: 2,
                  },
                  prerequisite_hint: null,
                  last_revised_at: null,
                  next_recommended_after: null,
                  suppressed_reason: null,
                },
              ],
              suppressed_count: 0,
            }),
            { status: 200 }
          );
        }
        return new Response(
          JSON.stringify({
            generated_at: "2026-12-07T12:00:00Z",
            rule_version: "v1",
            is_cold_start: true,
            cooldown_hours: 24,
            items: [],
            suppressed_count: 1,
          }),
          { status: 200 }
        );
      }
      if (url.endsWith("/api/revision/personalized/explain") && init?.method === "POST") {
        const body = JSON.parse(String(init.body ?? "{}"));
        if (body.slug === "missing") {
          return new Response(
            JSON.stringify({ detail: { code: "REVISION_TARGET_NOT_FOUND", message: "Not found" } }),
            { status: 404 }
          );
        }
        return new Response(
          JSON.stringify({
            target_type: body.target_type,
            slug: body.slug,
            language_scope: body.language_scope,
            source: "deterministic_fallback",
            is_canonical: false,
            explanation_text: "Deterministic explanation: Unresolved recurring mistake(s) in cpp.",
            suggested_steps: ["Review Common Mistakes section first."],
            provenance: null,
            fallback_reason: "ai_unavailable",
          }),
          { status: 200 }
        );
      }
      if (url.endsWith("/api/revision/activity") && init?.method === "POST") {
        activityPostCount += 1;
        return new Response(
          JSON.stringify({
            status: "created",
            event_id: "ev-pers-1",
            recorded_at: "2026-12-07T12:05:00Z",
            outcome_status: "recorded",
          }),
          { status: 200 }
        );
      }
      return new Response("not found", { status: 404 });
    }) as typeof fetch;

    const cppQueue = await fetchPersonalizedRevisionQueue("http://127.0.0.1:8000", {
      language_slug: "cpp",
      limit: 5,
      include_suppressed: false,
    });
    assert.equal(cppQueue.is_cold_start, false);
    assert.equal(cppQueue.items.length, 1);
    assert.equal(cppQueue.items[0].language_scope, "cpp");
    assert.equal(cppQueue.items[0].priority_tier, "recurring_mistake");
    assert.equal(activityPostCount, 0);

    const coldQueue = await fetchPersonalizedRevisionQueue("http://127.0.0.1:8000");
    assert.equal(coldQueue.is_cold_start, true);
    assert.equal(coldQueue.suppressed_count, 1);
    assert.equal(queueFetchCount, 2);

    const explain = await requestPersonalizedRevisionExplain(
      {
        target_type: "topic",
        slug: "cpp-variables-and-types",
        language_scope: "cpp",
        use_ai: true,
      },
      "http://127.0.0.1:8000"
    );
    assert.equal(explain.source, "deterministic_fallback");
    assert.equal(explain.is_canonical, false);
    assert.equal(explain.fallback_reason, "ai_unavailable");

    await assert.rejects(
      () =>
        requestPersonalizedRevisionExplain(
          {
            target_type: "topic",
            slug: "missing",
            language_scope: "cpp",
            use_ai: false,
          },
          "http://127.0.0.1:8000"
        ),
      /REVISION_TARGET_NOT_FOUND/
    );
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("analytics formatting helpers handle windows, scopes, null ratios, and trends", () => {
  assert.equal(formatAnalyticsWindowLabel("7d"), "Last 7 days");
  assert.equal(formatAnalyticsWindowLabel("30d"), "Last 30 days");
  assert.equal(formatAnalyticsWindowLabel("90d"), "Last 90 days");
  assert.equal(formatAnalyticsWindowLabel("all"), "All time");

  assert.equal(formatAnalyticsLanguageScope("conceptual"), "Conceptual (Language-Neutral)");
  assert.equal(formatAnalyticsLanguageScope("python"), "Python 3.12");
  assert.equal(formatAnalyticsLanguageScope("cpp"), "C++20");

  assert.equal(formatAnalyticsPercent(null), "Insufficient evidence");
  assert.equal(formatAnalyticsPercent(0.754), "75%");
  assert.equal(formatAnalyticsDelta(null), "Unavailable");
  assert.equal(formatAnalyticsDelta(0.25, "%", true), "+25%");
  assert.equal(formatAnalyticsDelta(-10.5, "%"), "-10.5%");

  assert.equal(formatEvidenceTrendLabel("improving"), "Improving");
  assert.equal(formatEvidenceTrendLabel("insufficient_evidence"), "Insufficient evidence");
});

test("fetchLearningAnalyticsOverview sends window/language filters and handles 404/200", async () => {
  const originalFetch = globalThis.fetch;
  try {
    globalThis.fetch = (async (input: RequestInfo | URL) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.includes("/api/analytics/overview")) {
        if (url.includes("language_slug=cpp")) {
          return new Response(
            JSON.stringify({ detail: { code: "STUDENT_NOT_FOUND", message: "No student" } }),
            { status: 404 }
          );
        }
        return new Response(
          JSON.stringify({
            generated_at: "2026-12-07T12:00:00Z",
            window: "7d",
            language_filter: "python",
            summary: {
              overall_progress_pct: 20,
              topics_completed: 1,
              topics_total: 7,
              topic_completion_pct: 14.29,
              concepts_mastered: 0,
              concepts_total: 3,
              confidence_level: "medium",
              theoretical_score: 0.8,
              practical_score: 0.6,
              theoretical_practical_gap: 0.2,
            },
            activity: {
              total_events: 4,
              assessed_attempts: 3,
              assessed_passed: 2,
              assessed_failed: 1,
              pass_rate: 0.6667,
              neutral_revisions: 1,
              hints_requested: 0,
              series: [],
            },
            language_breakdown: [],
            mastery_distribution: {
              mastered: 0,
              proficient: 1,
              developing: 0,
              novice: 0,
              insufficient_evidence: 0,
              unassessed: 2,
            },
            strengths: [],
            improvement_areas: [],
            mistakes: { unresolved_count: 0, resolved_count: 0, top_unresolved: [] },
            trends: {
              trend_status: "insufficient_history",
              snapshot_count: 1,
              delta_overall_pct: null,
              delta_mastered_count: null,
              delta_theoretical: null,
              delta_practical: null,
              evidence_trend: "insufficient_evidence",
              contradiction_count: 0,
              status_message: "At least two milestone snapshots are needed.",
              snapshots: [],
            },
          }),
          { status: 200 }
        );
      }
      return new Response("not found", { status: 404 });
    }) as typeof fetch;

    const res = await fetchLearningAnalyticsOverview("http://127.0.0.1:8000", {
      window: "7d",
      language_slug: "python",
    });
    assert.equal(res.window, "7d");
    assert.equal(res.language_filter, "python");
    assert.equal(res.activity.neutral_revisions, 1);
    assert.equal(res.trends.trend_status, "insufficient_history");

    await assert.rejects(
      () =>
        fetchLearningAnalyticsOverview("http://127.0.0.1:8000", {
          window: "30d",
          language_slug: "cpp",
        }),
      /STUDENT_NOT_FOUND/
    );
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("settings validation helpers reject blank names, traversal, and control characters", () => {
  assert.equal(validateDisplayName("   "), "Display name cannot be empty.");
  assert.equal(validateDisplayName("x".repeat(121)), "Display name must be 120 characters or fewer.");
  assert.equal(validateDisplayName("Hissan"), null);

  assert.equal(validateSafeDirPreference(""), null);
  assert.equal(validateSafeDirPreference("D:\\StudyBuddyWorkspaces"), null);
  assert.equal(
    validateSafeDirPreference("../escape"),
    "Directory path must not contain '..' traversal segments."
  );
  assert.equal(
    validateSafeDirPreference("C:\\dir\x00bad"),
    "Directory path must not contain control characters."
  );
  assert.equal(formatBackupSize(512), "512 B");
  assert.equal(formatBackupSize(2048), "2.0 KB");
});

test("settings runtime, student patch, reset, AI test, and backup API clients work cleanly", async () => {
  const originalFetch = globalThis.fetch;
  try {
    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/student") && init?.method === "PATCH") {
        const body = JSON.parse(String(init.body ?? "{}"));
        return new Response(
          JSON.stringify({
            id: "s-1",
            display_name: body.display_name,
            is_active: true,
            created_at: "2026-12-07T00:00:00Z",
            updated_at: "2026-12-07T01:00:00Z",
          }),
          { status: 200 }
        );
      }
      if (url.endsWith("/api/settings/runtime")) {
        return new Response(
          JSON.stringify({
            ai_provider: "ollama",
            ai_status_code: "ready",
            ai_runtime_available: true,
            ai_model_available: true,
            ai_model: "qwen2.5-coder:7b",
            ai_timeout_seconds: 30,
            ai_max_active: 1,
            cloud_ai_fallback_enabled: false,
            has_custom_workspace_dir: true,
            has_custom_backup_dir: false,
            sandbox_available: false,
            sandbox_runtime: null,
            sandbox_isolation_enforced: true,
          }),
          { status: 200 }
        );
      }
      if (url.endsWith("/api/settings/reset") && init?.method === "POST") {
        return new Response(
          JSON.stringify({
            id: "set-1",
            student_id: "s-1",
            theme: "system",
            preferred_explanation_style: "balanced",
            preferred_difficulty: "beginner",
            preferred_language: "python",
            workspace_dir: null,
            backup_dir: null,
            created_at: "2026-12-07T00:00:00Z",
            updated_at: "2026-12-07T02:00:00Z",
          }),
          { status: 200 }
        );
      }
      if (url.endsWith("/api/ai/test") && init?.method === "POST") {
        return new Response(
          JSON.stringify({
            success: false,
            status_code: "ollama_unreachable",
            message: "Ollama is offline.",
            response_text: null,
            model: "qwen2.5-coder:7b",
            provider: "ollama",
          }),
          { status: 200 }
        );
      }
      if (url.endsWith("/api/backup") && init?.method === "POST") {
        return new Response(
          JSON.stringify({
            filename: "study_buddy_backup_20261207.zip",
            created_at_utc: "2026-12-07T02:00:00Z",
            size_bytes: 4096,
            asset_count: 2,
          }),
          { status: 201 }
        );
      }
      return new Response("not found", { status: 404 });
    }) as typeof fetch;

    const student = await patchStudent({ display_name: "Updated Name" }, "http://127.0.0.1:8000");
    assert.equal(student.display_name, "Updated Name");

    const runtime = await fetchRuntimeSettings("http://127.0.0.1:8000");
    assert.equal(runtime.cloud_ai_fallback_enabled, false);
    assert.equal(runtime.sandbox_isolation_enforced, true);
    assert.equal(runtime.ai_model, "qwen2.5-coder:7b");

    const reset = await resetStudentSettings("http://127.0.0.1:8000");
    assert.equal(reset.theme, "system");
    assert.equal(reset.workspace_dir, null);

    const aiTest = await runAiDiagnosticTest("http://127.0.0.1:8000");
    assert.equal(aiTest.success, false);
    assert.equal(aiTest.status_code, "ollama_unreachable");

    const backup = await createLocalBackup("http://127.0.0.1:8000");
    assert.equal(backup.filename, "study_buddy_backup_20261207.zip");
    assert.equal(backup.asset_count, 2);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("parseApiErrorResponse unifies plain detail, nested code/error_code, validation arrays, and non-JSON errors", async () => {
  // 1. Plain string detail (no raw JSON braces)
  const e1 = await parseApiErrorResponse(
    new Response(JSON.stringify({ detail: "Internal database error." }), { status: 500 })
  );
  assert.ok(e1 instanceof ApiError);
  assert.equal(e1.status, 500);
  assert.equal(e1.message, "Internal database error.");
  assert.ok(!e1.message.includes("{"));

  // 2. Nested detail.code + detail.message
  const e2 = await parseApiErrorResponse(
    new Response(
      JSON.stringify({ detail: { code: "STUDENT_NOT_FOUND", message: "No active student." } }),
      { status: 404 }
    )
  );
  assert.equal(e2.status, 404);
  assert.equal(e2.errorCode, "STUDENT_NOT_FOUND");
  assert.equal(e2.message, "No active student. (STUDENT_NOT_FOUND)");

  // 3. Nested detail.error_code + detail.message
  const e3 = await parseApiErrorResponse(
    new Response(
      JSON.stringify({ detail: { error_code: "invalid_schema", message: "Model output failed schema validation." } }),
      { status: 502 }
    )
  );
  assert.equal(e3.status, 502);
  assert.equal(e3.errorCode, "invalid_schema");
  assert.equal(e3.message, "Model output failed schema validation.");

  // 4. FastAPI validation array
  const e4 = await parseApiErrorResponse(
    new Response(JSON.stringify({ detail: [{ msg: "Field required" }] }), { status: 422 })
  );
  assert.equal(e4.status, 422);
  assert.equal(e4.message, "Field required");

  // 5. Invalid/non-JSON & HTML error body never dumps raw markup or broken JSON
  const e5 = await parseApiErrorResponse(new Response("<html><body>Bad Gateway</body></html>", { status: 502 }));
  assert.equal(e5.status, 502);
  assert.equal(e5.message, "HTTP 502");

  const e6 = await parseApiErrorResponse(new Response("{broken json", { status: 500 }));
  assert.equal(e6.status, 500);
  assert.equal(e6.message, "HTTP 500");
});

test("resolveWorkspaceLocation resolves AI Tutor home, legacy redirects, and topic slugs", async () => {
  const { resolveWorkspaceLocation } = await import("./routes.ts");

  const home = resolveWorkspaceLocation("/");
  assert.equal(home.mode, "tutor");
  assert.equal(home.redirectTo, null);
  assert.equal(home.topicSlug, null);

  const tutorCompat = resolveWorkspaceLocation("/tutor/");
  assert.equal(tutorCompat.mode, "tutor");
  assert.equal(tutorCompat.redirectTo, "/");
  assert.equal(tutorCompat.normalizedPath, "/");

  const topicDeep = resolveWorkspaceLocation("/topics/python-loops");
  assert.equal(topicDeep.mode, "tutor");
  assert.equal(topicDeep.redirectTo, "/");
  assert.equal(topicDeep.topicSlug, "python-loops");

  const profile = resolveWorkspaceLocation("/profile");
  assert.equal(profile.mode, "analytics");
  assert.equal(profile.redirectTo, "/analytics");

  for (const legacyHome of ["/cross-language", "/revision", "/recommendations", "/temp-chat"]) {
    const res = resolveWorkspaceLocation(legacyHome);
    assert.equal(res.mode, "tutor");
    assert.equal(res.redirectTo, "/");
  }

  const unknown = resolveWorkspaceLocation("/does-not-exist");
  assert.equal(unknown.route, null);
  assert.equal(unknown.mode, null);
});

test("workspaceLayout classifies viewports, clamps widths, handles keyboard resize, and protects text inputs", async () => {
  const {
    classifyViewport,
    clampLeftWidth,
    clampRightWidth,
    isTextInputTarget,
    LEFT_PANEL_MAX,
    LEFT_PANEL_MIN,
    loadWorkspaceLayout,
    resizeByKeyboard,
    RIGHT_PANEL_MAX,
    RIGHT_PANEL_MIN,
    saveWorkspaceLayout,
    WORKSPACE_LAYOUT_STORAGE_KEY,
  } = await import("./workspaceLayout.ts");

  assert.equal(classifyViewport(1440), "desktop");
  assert.equal(classifyViewport(1280), "desktop");
  assert.equal(classifyViewport(1024), "tablet");
  assert.equal(classifyViewport(900), "tablet");
  assert.equal(classifyViewport(640), "mobile");

  assert.equal(clampLeftWidth(100), LEFT_PANEL_MIN);
  assert.equal(clampLeftWidth(500), LEFT_PANEL_MAX);
  assert.equal(clampLeftWidth(340, 700), 280);
  assert.equal(clampRightWidth(100), RIGHT_PANEL_MIN);
  assert.equal(clampRightWidth(500), RIGHT_PANEL_MAX);

  assert.equal(resizeByKeyboard(264, "ArrowRight", false, LEFT_PANEL_MIN, LEFT_PANEL_MAX), 280);
  assert.equal(resizeByKeyboard(264, "ArrowLeft", true, LEFT_PANEL_MIN, LEFT_PANEL_MAX), LEFT_PANEL_MIN);
  assert.equal(resizeByKeyboard(264, "Home", false, LEFT_PANEL_MIN, LEFT_PANEL_MAX), LEFT_PANEL_MIN);
  assert.equal(resizeByKeyboard(264, "End", false, LEFT_PANEL_MIN, LEFT_PANEL_MAX), LEFT_PANEL_MAX);
  assert.equal(resizeByKeyboard(264, "Enter", false, LEFT_PANEL_MIN, LEFT_PANEL_MAX), null);

  assert.equal(isTextInputTarget({ tagName: "INPUT" }), true);
  assert.equal(isTextInputTarget({ tagName: "TEXTAREA" }), true);
  assert.equal(isTextInputTarget({ tagName: "DIV", isContentEditable: true }), true);
  assert.equal(isTextInputTarget({ tagName: "DIV", closest: (s) => (s.includes(".cm-content") ? {} : null) }), true);
  assert.equal(isTextInputTarget({ tagName: "BUTTON" }), false);

  const store = new Map<string, string>();
  const mockStorage = {
    getItem: (k: string) => store.get(k) ?? null,
    setItem: (k: string, v: string) => { store.set(k, v); },
  };
  saveWorkspaceLayout(
    {
      leftCollapsed: true,
      leftWidth: 999,
      rightCollapsed: true,
      rightWidth: 100,
      activeRightTab: "temp-chat",
      codingDrawerOpen: false,
      codingDrawerHeight: 320,
      codingDrawerMaximized: false,
    },
    mockStorage,
  );
  assert.ok(store.has(WORKSPACE_LAYOUT_STORAGE_KEY));
  const loaded = loadWorkspaceLayout(mockStorage);
  assert.equal(loaded.leftCollapsed, true);
  assert.equal(loaded.leftWidth, LEFT_PANEL_MAX);
  assert.equal(loaded.rightWidth, RIGHT_PANEL_MIN);
  assert.equal(loaded.activeRightTab, "temp-chat");
});

test("workspaceState initializes from direct URL and handles navigation, language, and responsive transitions", async () => {
  const { createInitialWorkspaceState, workspaceReducer } = await import("./workspaceState.ts");

  const init = createInitialWorkspaceState("/topics/python-loops", {
    preferredLanguage: "cpp",
    viewportWidth: 1366,
    layout: { leftCollapsed: false, leftWidth: 280 },
  });
  assert.equal(init.activeMode, "tutor");
  assert.equal(init.pathname, "/");
  assert.equal(init.selectedTopicSlug, "python-loops");
  assert.equal(init.selectedLanguage, "cpp");
  assert.equal(init.viewport, "desktop");
  assert.equal(init.leftWidth, 280);

  let state = workspaceReducer(init, { type: "NAVIGATE", pathname: "/tutor" });
  assert.equal(state.activeMode, "tutor");
  assert.equal(state.pathname, "/");

  state = workspaceReducer(state, { type: "TOGGLE_LEFT_PANEL" });
  assert.equal(state.leftCollapsed, true);

  state = workspaceReducer(state, { type: "SET_CONCEPT_SLUG", conceptSlug: "loops" });
  assert.equal(state.selectedConceptSlug, "loops");

  state = workspaceReducer(state, { type: "SET_VIEWPORT", width: 640 });
  assert.equal(state.viewport, "mobile");

  state = workspaceReducer(state, { type: "TOGGLE_LEFT_PANEL" });
  assert.equal(state.mobileNavOpen, true);

  state = workspaceReducer(state, { type: "NAVIGATE", pathname: "/profile" });
  assert.equal(state.activeMode, "analytics");
  assert.equal(state.pathname, "/analytics");
  assert.equal(state.mobileNavOpen, false);
});

test("right Temporary Chat panel open/close, keyboard resize, and central state preservation", async () => {
  const { createInitialWorkspaceState, workspaceReducer } = await import("./workspaceState.ts");
  const {
    resizeRightByKeyboard,
    RIGHT_PANEL_MAX,
    RIGHT_PANEL_MIN,
    RIGHT_PANEL_TABS,
  } = await import("./workspaceLayout.ts");

  assert.deepEqual(RIGHT_PANEL_TABS.map((t) => t.id), ["temp-chat"]);

  let state = createInitialWorkspaceState("/", {
    preferredLanguage: "python",
    viewportWidth: 1440,
    layout: { leftCollapsed: false, rightCollapsed: true, activeRightTab: "temp-chat" },
  });
  assert.equal(state.rightCollapsed, true);
  assert.equal(state.activeRightTab, "temp-chat");

  // Open right panel without losing central route or language context
  state = workspaceReducer(state, { type: "TOGGLE_RIGHT_PANEL" });
  assert.equal(state.rightCollapsed, false);
  assert.equal(state.leftCollapsed, false); // Desktop allows 3 panes simultaneously
  assert.equal(state.pathname, "/");

  // Keyboard resize for right panel: ArrowLeft widens, ArrowRight narrows
  assert.equal(resizeRightByKeyboard(320, "ArrowLeft", false, RIGHT_PANEL_MIN, RIGHT_PANEL_MAX), 336);
  assert.equal(resizeRightByKeyboard(320, "ArrowRight", false, RIGHT_PANEL_MIN, RIGHT_PANEL_MAX), 304);
  assert.equal(resizeRightByKeyboard(320, "ArrowLeft", true, RIGHT_PANEL_MIN, RIGHT_PANEL_MAX), 368);
  assert.equal(resizeRightByKeyboard(320, "Home", false, RIGHT_PANEL_MIN, RIGHT_PANEL_MAX), RIGHT_PANEL_MIN);
  assert.equal(resizeRightByKeyboard(320, "End", false, RIGHT_PANEL_MIN, RIGHT_PANEL_MAX), RIGHT_PANEL_MAX);

  state = workspaceReducer(state, { type: "SET_RIGHT_WIDTH", width: 380, viewportWidth: 1440 });
  assert.equal(state.rightWidth, 380);
});

test("responsive right panel enforces tablet 2-pane ceiling, mobile drawer mutual exclusion, and privacy-safe chrome persistence", async () => {
  const { createInitialWorkspaceState, workspaceReducer } = await import("./workspaceState.ts");
  const {
    loadWorkspaceLayout,
    saveWorkspaceLayout,
    WORKSPACE_LAYOUT_STORAGE_KEY,
  } = await import("./workspaceLayout.ts");

  // Tablet (1024px): opening right panel collapses left; opening left collapses right
  let state = createInitialWorkspaceState("/tutor", {
    viewportWidth: 1024,
    layout: { leftCollapsed: false, rightCollapsed: false },
  });
  assert.equal(state.viewport, "tablet");
  assert.equal(state.leftCollapsed, false);
  assert.equal(state.rightCollapsed, true);

  state = workspaceReducer(state, { type: "TOGGLE_RIGHT_PANEL" });
  assert.equal(state.rightCollapsed, false);
  assert.equal(state.leftCollapsed, true);

  state = workspaceReducer(state, { type: "TOGGLE_LEFT_PANEL" });
  assert.equal(state.leftCollapsed, false);
  assert.equal(state.rightCollapsed, true);

  // Mobile (390px): mobile drawers are mutually exclusive and close on navigation or viewport resize
  state = workspaceReducer(state, { type: "SET_VIEWPORT", width: 390 });
  assert.equal(state.viewport, "mobile");

  state = workspaceReducer(state, { type: "TOGGLE_RIGHT_PANEL" });
  assert.equal(state.mobileRightOpen, true);
  assert.equal(state.mobileNavOpen, false);

  state = workspaceReducer(state, { type: "TOGGLE_LEFT_PANEL" });
  assert.equal(state.mobileNavOpen, true);
  assert.equal(state.mobileRightOpen, false);

  state = workspaceReducer(state, { type: "OPEN_RIGHT_PANEL_TAB", tab: "profile" });
  assert.equal(state.mobileRightOpen, true);
  assert.equal(state.mobileNavOpen, false);
  assert.equal(state.activeRightTab, "profile");

  state = workspaceReducer(state, { type: "SET_VIEWPORT", width: 1280 });
  assert.equal(state.mobileRightOpen, false);
  assert.equal(state.mobileNavOpen, false);

  // Privacy invariant: layout persistence strips any non-chrome keys (e.g., temporary transcripts)
  const store = new Map<string, string>();
  const mockStorage = {
    getItem: (k: string) => store.get(k) ?? null,
    setItem: (k: string, v: string) => { store.set(k, v); },
  };
  saveWorkspaceLayout(
    {
      leftCollapsed: false,
      leftWidth: 264,
      rightCollapsed: false,
      rightWidth: 320,
      activeRightTab: "temp-chat",
      codingDrawerOpen: false,
      codingDrawerHeight: 320,
      codingDrawerMaximized: false,
      ...({ tempChatTranscript: "SECRET_EPHEMERAL_MSG", codingBuffer: "SECRET_CODE" } as Record<string, unknown>),
    },
    mockStorage,
  );
  const rawStored = store.get(WORKSPACE_LAYOUT_STORAGE_KEY) ?? "";
  assert.equal(rawStored.includes("SECRET_EPHEMERAL_MSG"), false);
  assert.equal(rawStored.includes("SECRET_CODE"), false);
  assert.deepEqual(Object.keys(JSON.parse(rawStored)).sort(), [
    "activeRightTab",
    "codingDrawerHeight",
    "codingDrawerMaximized",
    "codingDrawerOpen",
    "leftCollapsed",
    "leftWidth",
    "rightCollapsed",
    "rightWidth",
  ]);
  assert.equal(loadWorkspaceLayout(mockStorage).activeRightTab, "temp-chat");
});

test("coding language sync and buffer preservation across navigation", async () => {
  const { CODING_STARTER_CODE, createInitialWorkspaceState, workspaceReducer } = await import("./workspaceState.ts");

  let state = createInitialWorkspaceState("/coding-lab", {
    preferredLanguage: "python",
    viewportWidth: 1440,
    viewportHeight: 900,
  });
  assert.equal(state.codingLanguage, "python");
  assert.equal(state.codingBuffers.python, CODING_STARTER_CODE.python);

  // Edit Python code buffer
  state = workspaceReducer(state, { type: "SET_CODING_CODE", language: "python", code: "print(42)\n" });
  state = workspaceReducer(state, { type: "SET_CODING_STDIN", stdin: "10 20" });
  state = workspaceReducer(state, { type: "SET_CODING_SAVE_TITLE", title: "My Python Test" });

  // Switch workspace language to C++ -> syncs codingLanguage while preserving Python buffer
  state = workspaceReducer(state, { type: "SET_LANGUAGE", language: "cpp" });
  assert.equal(state.codingLanguage, "cpp");
  assert.equal(state.codingBuffers.python, "print(42)\n");
  state = workspaceReducer(state, { type: "SET_CODING_CODE", language: "cpp", code: "int main(){return 0;}\n" });

  // Navigate routes -> coding buffers survive without a bottom coding drawer
  state = workspaceReducer(state, { type: "NAVIGATE", pathname: "/" });
  assert.equal(state.activeMode, "tutor");
  assert.equal(state.codingBuffers.python, "print(42)\n");
  assert.equal(state.codingBuffers.cpp, "int main(){return 0;}\n");
  assert.equal(state.codingStdin, "10 20");
  assert.equal(state.codingSaveTitle, "My Python Test");
});

test("cross-language and same-language coding handoffs update only the target language buffer and preserve cancellation", async () => {
  const { createInitialWorkspaceState, workspaceReducer } = await import("./workspaceState.ts");

  const initialPython = "# dirty python buffer\nprint('py')\n";
  const initialCpp = "// dirty cpp buffer\nint main() { return 1; }\n";
  const incomingCpp = "// handoff cpp\n#include <iostream>\nint main() { return 0; }\n";
  const incomingPython = "# handoff python\nfor i in range(3):\n    print(i)\n";
  const sameLangPython = "# updated python\nprint('same')\n";

  // Seed state with Python active and both buffers dirty
  let state = createInitialWorkspaceState("/cross-language", {
    preferredLanguage: "python",
    viewportWidth: 1440,
    viewportHeight: 900,
  });
  state = workspaceReducer(state, { type: "SET_CODING_CODE", language: "python", code: initialPython });
  state = workspaceReducer(state, { type: "SET_CODING_CODE", language: "cpp", code: initialCpp });
  state = workspaceReducer(state, { type: "SET_CODING_SAVE_TITLE", title: "Original Title" });

  // 1. Cross-language handoff cancellation leaves active language, both buffers, and title unchanged
  const beforeCancel = state;
  assert.equal(beforeCancel.codingLanguage, "python");
  assert.equal(beforeCancel.codingBuffers.python, initialPython);
  assert.equal(beforeCancel.codingBuffers.cpp, initialCpp);
  assert.equal(beforeCancel.codingSaveTitle, "Original Title");

  // 2. Python active -> confirmed C++ handoff updates ONLY cpp buffer and preserves python buffer
  state = workspaceReducer(state, {
    type: "APPLY_CODING_HANDOFF",
    language: "cpp",
    code: incomingCpp,
    title: "Control Flow (C++)",
  });
  assert.equal(state.codingLanguage, "cpp");
  assert.equal(state.codingBuffers.cpp, incomingCpp);
  assert.equal(state.codingBuffers.python, initialPython);
  assert.equal(state.codingSaveTitle, "Control Flow (C++)");

  // 3. C++ active -> confirmed Python handoff updates ONLY python buffer and preserves cpp buffer
  state = workspaceReducer(state, {
    type: "APPLY_CODING_HANDOFF",
    language: "python",
    code: incomingPython,
    title: "Control Flow (Python)",
  });
  assert.equal(state.codingLanguage, "python");
  assert.equal(state.codingBuffers.python, incomingPython);
  assert.equal(state.codingBuffers.cpp, incomingCpp);
  assert.equal(state.codingSaveTitle, "Control Flow (Python)");

  // 4. Same-language confirmed handoff (Python -> Python) updates python buffer and preserves cpp buffer
  state = workspaceReducer(state, {
    type: "APPLY_CODING_HANDOFF",
    language: "python",
    code: sameLangPython,
    title: "Library Snippet (Python)",
  });
  assert.equal(state.codingLanguage, "python");
  assert.equal(state.codingBuffers.python, sameLangPython);
  assert.equal(state.codingBuffers.cpp, incomingCpp);
  assert.equal(state.codingSaveTitle, "Library Snippet (Python)");
});

test("left panel resource helpers filter conversations and code library and build valid Coding Lab handoffs", async () => {
  const {
    buildCodeLibraryHandoff,
    filterCodeLibraryByQuery,
    filterConversationsByQuery,
  } = await import("./workspaceLeftHelpers.ts");
  const { createInitialWorkspaceState, workspaceReducer } = await import("./workspaceState.ts");

  const convs = [
    { id: "c1", topic_id: "t1", title: "Python Loops Deep Dive", created_at: "2026-12-07T00:00:00Z", updated_at: "2026-12-07T01:00:00Z" },
    { id: "c2", topic_id: "t2", title: "C++ Pointers Practice", created_at: "2026-12-07T00:00:00Z", updated_at: "2026-12-07T02:00:00Z" },
  ];
  assert.equal(filterConversationsByQuery(convs, "").length, 2);
  assert.deepEqual(filterConversationsByQuery(convs, "  loops ").map((c) => c.id), ["c1"]);
  assert.deepEqual(filterConversationsByQuery(convs, "POINTERS").map((c) => c.id), ["c2"]);
  assert.equal(filterConversationsByQuery(convs, "nonexistent").length, 0);

  const entries = [
    {
      id: "e1",
      student_id: "s1",
      title: "Fibonacci Generator",
      description: "Iterative sequence in Python",
      language_slug: "python" as const,
      code: "def fib(n): return n\n",
      tags: ["loops", "math"],
      created_at: "2026-12-07T00:00:00Z",
      updated_at: "2026-12-07T00:00:00Z",
    },
    {
      id: "e2",
      student_id: "s1",
      title: "Vector Sum",
      description: "Range-based loop",
      language_slug: "cpp" as const,
      code: "#include <vector>\nint main(){return 0;}\n",
      tags: ["stl", "loops"],
      created_at: "2026-12-07T00:00:00Z",
      updated_at: "2026-12-07T00:00:00Z",
    },
  ];
  assert.equal(filterCodeLibraryByQuery(entries, "loops").length, 2);
  assert.deepEqual(filterCodeLibraryByQuery(entries, "loops", "cpp").map((e) => e.id), ["e2"]);
  assert.deepEqual(filterCodeLibraryByQuery(entries, "fibonacci").map((e) => e.id), ["e1"]);
  assert.deepEqual(filterCodeLibraryByQuery(entries, "stl").map((e) => e.id), ["e2"]);

  const handoff = buildCodeLibraryHandoff(entries[1]);
  assert.deepEqual(handoff, {
    language_slug: "cpp",
    code: "#include <vector>\nint main(){return 0;}\n",
    title: "Vector Sum",
  });

  // Selecting a saved conversation in Left Panel preserves coding buffers and drawer state
  let state = createInitialWorkspaceState("/tutor", { preferredLanguage: "python" });
  state = workspaceReducer(state, { type: "SET_CODING_CODE", language: "python", code: "x = 1\n" });
  state = workspaceReducer(state, { type: "SET_CONVERSATION_ID", conversationId: "c1" });
  state = workspaceReducer(state, { type: "NAVIGATE", pathname: "/chat-history" });
  assert.equal(state.selectedConversationId, "c1");
  assert.equal(state.activeMode, "chat-history");
  assert.equal(state.codingBuffers.python, "x = 1\n");
});

test("resolveWorkspaceShortcut handles Ctrl+B and Ctrl+. and ignores editable controls", async () => {
  const { resolveWorkspaceShortcut } = await import("./workspaceLayout.ts");

  const bodyTarget = { tagName: "BODY" };
  const inputTarget = { tagName: "INPUT" };
  const textareaTarget = { tagName: "TEXTAREA" };
  const selectTarget = { tagName: "SELECT" };
  const contentEditableTarget = { tagName: "DIV", isContentEditable: true };
  const codeMirrorTarget = {
    tagName: "DIV",
    closest: (s: string) => (s.includes(".cm-content") ? {} : null),
  };
  const roleTextboxTarget = {
    tagName: "DIV",
    closest: (s: string) => (s.includes("[role='textbox']") ? {} : null),
  };

  assert.equal(
    resolveWorkspaceShortcut({ key: "b", ctrlKey: true, metaKey: false, altKey: false, target: bodyTarget }),
    "toggle-left",
  );
  assert.equal(
    resolveWorkspaceShortcut({ key: ".", ctrlKey: true, metaKey: false, altKey: false, target: bodyTarget }),
    "toggle-right",
  );

  assert.equal(
    resolveWorkspaceShortcut({ key: "b", ctrlKey: true, metaKey: false, altKey: true, target: bodyTarget }),
    null,
  );
  assert.equal(
    resolveWorkspaceShortcut({ key: "b", ctrlKey: false, metaKey: false, altKey: false, target: bodyTarget }),
    null,
  );

  for (const editable of [
    inputTarget,
    textareaTarget,
    selectTarget,
    contentEditableTarget,
    codeMirrorTarget,
    roleTextboxTarget,
  ]) {
    for (const key of ["b", "."]) {
      assert.equal(
        resolveWorkspaceShortcut({ key, ctrlKey: true, metaKey: false, altKey: false, target: editable }),
        null,
      );
    }
  }
});

test("WS-01-T05: initial checking state, non-blocking navigation, and zero storage persistence", async () => {
  const { createInitialWorkspaceState, workspaceReducer } = await import("./workspaceState.ts");
  const { saveWorkspaceLayout, WORKSPACE_LAYOUT_STORAGE_KEY } = await import("./workspaceLayout.ts");
  const { getAiStatusPresentation } = await import("./aiStatus.ts");

  let state = createInitialWorkspaceState("/", { viewportWidth: 1400 });
  assert.equal(state.aiStatus.kind, "checking");
  assert.equal(state.aiStatus.runtimeAvailable, null);
  assert.equal(state.aiStatus.modelAvailable, null);

  const checkingPres = getAiStatusPresentation(state.aiStatus, "desktop");
  assert.equal(checkingPres.label, "Local AI: Checking...");
  assert.equal(checkingPres.actionDisabled, true);
  assert.match(checkingPres.ariaLabel, /Checking/i);

  // Navigation and panel toggles are never blocked while AI status is checking
  state = workspaceReducer(state, { type: "NAVIGATE", pathname: "/tutor" });
  state = workspaceReducer(state, { type: "TOGGLE_RIGHT_PANEL" });
  assert.equal(state.pathname, "/");
  assert.equal(state.aiStatus.kind, "checking");

  // Layout persistence must never include runtime AI status
  const store = new Map<string, string>();
  const mockStorage = {
    getItem: (k: string) => store.get(k) ?? null,
    setItem: (k: string, v: string) => {
      store.set(k, v);
    },
  };
  saveWorkspaceLayout(
    {
      leftCollapsed: state.leftCollapsed,
      leftWidth: state.leftWidth,
      rightCollapsed: state.rightCollapsed,
      rightWidth: state.rightWidth,
      activeRightTab: state.activeRightTab,
      codingDrawerOpen: false,
      codingDrawerHeight: 320,
      codingDrawerMaximized: false,
    },
    mockStorage,
  );
  const rawSaved = store.get(WORKSPACE_LAYOUT_STORAGE_KEY) ?? "";
  assert.ok(!rawSaved.includes("aiStatus"));
  assert.ok(!rawSaved.includes("runtimeAvailable"));
});

test("WS-01-T05: interprets available, degraded, unavailable, and status_error responses accurately", async () => {
  const { interpretAiAvailabilityResponse, getAiStatusPresentation } = await import("./aiStatus.ts");

  const available = interpretAiAvailabilityResponse(
    {
      status_code: "ready",
      runtime_available: true,
      model_available: true,
      message: "Local AI runtime and configured model are available.",
    },
    "2026-12-08T09:00:00Z",
  );
  assert.equal(available.kind, "available");
  assert.equal(available.runtimeAvailable, true);
  assert.equal(available.modelAvailable, true);
  const availPres = getAiStatusPresentation(available, "desktop");
  assert.equal(availPres.label, "Local AI: Available");
  assert.equal(availPres.badgeClass, "badge badge-ok");
  assert.equal(availPres.actionLabel, "Refresh");
  assert.equal(availPres.actionDisabled, false);
  // Must not claim backend-wide idle or global availability
  assert.ok(!/globally idle|globally available/i.test(availPres.label));
  assert.ok(!/globally idle|globally available/i.test(availPres.tooltip));
  assert.match(availPres.tooltip, /local status check only/i);

  const degraded = interpretAiAvailabilityResponse({
    status_code: "model_missing",
    runtime_available: true,
    model_available: false,
    message: "Local AI runtime is reachable, but the configured model is not installed.",
  });
  assert.equal(degraded.kind, "degraded");
  assert.equal(degraded.statusCode, "model_missing");
  const degradedPres = getAiStatusPresentation(degraded, "desktop");
  assert.equal(degradedPres.label, "Local AI: Model Missing");
  assert.equal(degradedPres.badgeClass, "badge badge-warn");
  assert.equal(degradedPres.actionLabel, "Retry");

  const unavailable = interpretAiAvailabilityResponse({
    status_code: "runtime_unavailable",
    runtime_available: false,
    model_available: false,
    message: "Local AI runtime is unreachable.",
  });
  assert.equal(unavailable.kind, "unavailable");
  assert.equal(unavailable.runtimeAvailable, false);
  const unavailPres = getAiStatusPresentation(unavailable, "desktop");
  assert.equal(unavailPres.label, "Local AI: Unavailable");
  assert.equal(unavailPres.badgeClass, "badge badge-danger");
  assert.equal(unavailPres.actionLabel, "Retry");

  const statusErr = interpretAiAvailabilityResponse({
    status_code: "status_error",
    runtime_available: true,
    model_available: false,
    message: "Local AI runtime returned an unexpected status response.",
  });
  assert.equal(statusErr.kind, "error");
  assert.equal(statusErr.statusCode, "status_error");

  const malformed = interpretAiAvailabilityResponse({} as never);
  assert.equal(malformed.kind, "error");
  assert.equal(malformed.statusCode, "request_failed");
});

test("WS-01-T05: checkLocalAiStatus handles API/network errors and manual refresh recovery", async () => {
  const { checkLocalAiStatus } = await import("./aiStatus.ts");
  const { createInitialWorkspaceState, workspaceReducer } = await import("./workspaceState.ts");

  let callCount = 0;
  const flakyFetch = (async (input: RequestInfo | URL) => {
    const url = String(input);
    assert.ok(url.endsWith("/api/ai/status"));
    callCount += 1;
    if (callCount === 1) {
      throw new TypeError("Failed to fetch");
    }
    if (callCount === 2) {
      return new Response(
        JSON.stringify({ detail: { code: "ai_status_failed", message: "Backend temporarily unavailable" } }),
        { status: 503 },
      );
    }
    return new Response(
      JSON.stringify({
        status_code: "ready",
        runtime_available: true,
        model_available: true,
        message: "Local AI runtime and configured model are available.",
      }),
      { status: 200 },
    );
  }) as typeof fetch;

  let state = createInitialWorkspaceState("/");
  assert.equal(state.aiStatus.kind, "checking");

  // 1) Transient network failure -> error state
  const netErr = await checkLocalAiStatus("http://127.0.0.1:8000", flakyFetch);
  state = workspaceReducer(state, { type: "SET_AI_STATUS", status: netErr });
  assert.equal(state.aiStatus.kind, "error");
  assert.match(state.aiStatus.message, /Failed to fetch/);

  // 2) Manual refresh -> HTTP 503 error state
  state = workspaceReducer(state, { type: "SET_AI_STATUS_CHECKING" });
  assert.equal(state.aiStatus.kind, "checking");
  const httpErr = await checkLocalAiStatus("http://127.0.0.1:8000", flakyFetch);
  state = workspaceReducer(state, { type: "SET_AI_STATUS", status: httpErr });
  assert.equal(state.aiStatus.kind, "error");
  assert.match(state.aiStatus.message, /Backend temporarily unavailable/);

  // 3) Manual refresh -> recovers to available
  state = workspaceReducer(state, { type: "SET_AI_STATUS_CHECKING" });
  assert.equal(state.aiStatus.kind, "checking");
  const recovered = await checkLocalAiStatus("http://127.0.0.1:8000", flakyFetch);
  state = workspaceReducer(state, { type: "SET_AI_STATUS", status: recovered });
  assert.equal(state.aiStatus.kind, "available");
  assert.equal(callCount, 3);
});

test("WS-01-T05: accessible labeling and responsive presentation across desktop, tablet, and mobile", async () => {
  const {
    checkingAiStatusState,
    errorAiStatusState,
    getAiStatusPresentation,
    interpretAiAvailabilityResponse,
  } = await import("./aiStatus.ts");

  const states = [
    checkingAiStatusState(),
    interpretAiAvailabilityResponse({
      status_code: "ready",
      runtime_available: true,
      model_available: true,
      message: "Local AI runtime and configured model are available.",
    }),
    interpretAiAvailabilityResponse({
      status_code: "model_missing",
      runtime_available: true,
      model_available: false,
      message: "Configured model missing.",
    }),
    interpretAiAvailabilityResponse({
      status_code: "runtime_unavailable",
      runtime_available: false,
      model_available: false,
      message: "Local AI runtime is unreachable.",
    }),
    errorAiStatusState("Network timeout"),
  ];

  for (const st of states) {
    const desktop = getAiStatusPresentation(st, "desktop");
    const tablet = getAiStatusPresentation(st, "tablet");
    const mobile = getAiStatusPresentation(st, "mobile");

    assert.equal(desktop.compact, false);
    assert.equal(tablet.compact, true);
    assert.equal(mobile.compact, true);

    assert.ok(desktop.label.startsWith("Local AI:"));
    assert.ok(tablet.label.startsWith("AI:"));
    assert.ok(mobile.label.startsWith("AI:"));

    // Accessible labels and tooltips remain complete even in compact viewports
    for (const pres of [desktop, tablet, mobile]) {
      assert.ok(pres.ariaLabel.length > 15);
      assert.ok(pres.tooltip.length > 15);
      assert.ok(pres.actionAriaLabel.length > 10);
      assert.equal(pres.actionDisabled, st.kind === "checking");
    }
  }
});

test("WS-01-T06: loads recommendations and handles empty, error, 503 unavailable, and retry recovery", async () => {
  const { loadTodayRecommendations } = await import("./todayFocus.ts");

  // 1) Ready state preserving server-provided order and fields
  let attempt = 0;
  const mockFetcher = async () => {
    attempt += 1;
    if (attempt === 1) {
      throw new TypeError("Network error");
    }
    if (attempt === 2) {
      throw new ApiError(503, "Database temporarily unavailable");
    }
    if (attempt === 3) {
      return {
        student_id: "s1",
        rule_version: "v1",
        refreshed_at: null,
        items: [],
      };
    }
    return {
      student_id: "s1",
      rule_version: "v1",
      refreshed_at: "2026-12-08T09:00:00Z",
      items: [
        {
          id: "rec-1",
          student_id: "s1",
          category: "mistake_remediation",
          target_type: "topic",
          target_id: "t1",
          target_slug: "python-loops",
          language_slug: "python",
          activity_type: "coding_practice",
          recommended_difficulty: "beginner",
          priority_score: 0.92,
          rule_id: "R1",
          rule_version: "v1",
          reason_summary: "Fix recurring off-by-one loop boundary mistake.",
          evidence_refs: [{ type: "mistake", id: "m1", label: "off_by_one" }],
          status: "active",
          deferred_until: null,
          created_at: "2026-12-08T09:00:00Z",
          updated_at: "2026-12-08T09:00:00Z",
        },
      ],
    };
  };

  const errState = await loadTodayRecommendations("http://127.0.0.1:8000", mockFetcher);
  assert.equal(errState.status, "error");
  assert.match(errState.errorMessage ?? "", /Network error/);

  const unavailState = await loadTodayRecommendations("http://127.0.0.1:8000", mockFetcher);
  assert.equal(unavailState.status, "unavailable");
  assert.match(unavailState.errorMessage ?? "", /temporarily unavailable/);

  const emptyState = await loadTodayRecommendations("http://127.0.0.1:8000", mockFetcher);
  assert.equal(emptyState.status, "empty");
  assert.equal(emptyState.data?.items.length, 0);

  // Retry succeeds and recovers
  const readyState = await loadTodayRecommendations("http://127.0.0.1:8000", mockFetcher);
  assert.equal(readyState.status, "ready");
  assert.equal(readyState.data?.items.length, 1);
  assert.equal(readyState.data?.items[0].target_slug, "python-loops");
});

test("WS-01-T06: loads personalized revision queue with language scope, empty/cooldown, and error recovery", async () => {
  const { loadTodayRevisionQueue, mapWorkspaceLanguageToRevisionScope } = await import(
    "./todayFocus.ts"
  );

  assert.equal(mapWorkspaceLanguageToRevisionScope("python"), "python");
  assert.equal(mapWorkspaceLanguageToRevisionScope("cpp"), "cpp");
  assert.equal(mapWorkspaceLanguageToRevisionScope("language-neutral"), undefined);

  const seenScopes: Array<string | undefined> = [];
  let call = 0;
  const mockRevFetcher = (async (
    _apiBase?: string,
    params?: { language_slug?: "conceptual" | "python" | "cpp"; limit?: number },
  ) => {
    seenScopes.push(params?.language_slug);
    call += 1;
    if (call === 1) {
      throw new ApiError(500, "Revision service failed");
    }
    if (call === 2) {
      return {
        generated_at: "2026-12-08T09:00:00Z",
        rule_version: "v1",
        is_cold_start: false,
        cooldown_hours: 24,
        items: [],
        suppressed_count: 3,
      };
    }
    return {
      generated_at: "2026-12-08T09:00:00Z",
      rule_version: "v1",
      is_cold_start: true,
      cooldown_hours: 24,
      suppressed_count: 0,
      items: [
        {
          target_type: "concept" as const,
          target_id: "c1",
          slug: "loops",
          title: "Loops & Iteration",
          subject_slug: "programming-fundamentals",
          language_scope: "python" as const,
          focus_mode: "conceptual_review" as const,
          priority_tier: "cold_start" as const,
          priority_score: 0.5,
          reason_summary: "Start with foundational iteration concepts.",
          reason_codes: ["cold_start"],
          evidence_summary: {
            mastery_state: "insufficient_evidence",
            mastery_score: null,
            confidence_score: null,
            evidence_count: 0,
            unresolved_mistake_count: 0,
          },
          prerequisite_hint: "Variables & Types recommended first.",
          last_revised_at: null,
          next_recommended_after: null,
          suppressed_reason: null,
        },
      ],
    };
  }) as typeof fetchPersonalizedRevisionQueue;

  const errState = await loadTodayRevisionQueue("http://127.0.0.1:8000", "python", mockRevFetcher);
  assert.equal(errState.status, "error");
  assert.match(errState.errorMessage ?? "", /Revision service failed/);

  const emptyCooldown = await loadTodayRevisionQueue(
    "http://127.0.0.1:8000",
    "language-neutral",
    mockRevFetcher,
  );
  assert.equal(emptyCooldown.status, "empty");
  assert.equal(emptyCooldown.data?.suppressed_count, 3);

  const readyState = await loadTodayRevisionQueue("http://127.0.0.1:8000", "cpp", mockRevFetcher);
  assert.equal(readyState.status, "ready");
  assert.equal(readyState.data?.items[0].slug, "loops");
  assert.equal(readyState.data?.is_cold_start, true);
  assert.deepEqual(seenScopes, ["python", undefined, "cpp"]);
});

test("WS-01-T06: distinguishes missing/null data from genuine zero values", async () => {
  const {
    formatEvidenceSummaryText,
    formatNullableCount,
    formatNullablePercent,
    formatRecommendationPriority,
  } = await import("./todayFocus.ts");

  // Missing vs genuine 0 for percentages
  assert.equal(formatNullablePercent(null, "Not assessed"), "Not assessed");
  assert.equal(formatNullablePercent(undefined, "Not assessed"), "Not assessed");
  assert.equal(formatNullablePercent(0, "Not assessed"), "0%");
  assert.equal(formatNullablePercent(0.75, "Not assessed"), "75%");

  // Missing vs genuine 0 for counts
  assert.equal(formatNullableCount(null, "item", "items", "Unavailable"), "Unavailable");
  assert.equal(formatNullableCount(0, "item", "items", "Unavailable"), "0 items");
  assert.equal(formatNullableCount(1, "item", "items", "Unavailable"), "1 item");

  // Missing vs genuine 0 for recommendation priority
  assert.equal(formatRecommendationPriority(null), "Priority: Unscored");
  assert.equal(formatRecommendationPriority(0), "Low-Medium (0%)");

  // Evidence summary with null mastery vs genuine 0 mastery
  const nullMastery = formatEvidenceSummaryText({
    mastery_state: "insufficient_evidence",
    mastery_score: null,
    confidence_score: null,
    evidence_count: 0,
    unresolved_mistake_count: 0,
  });
  assert.match(nullMastery, /Mastery: Not assessed/);
  assert.match(nullMastery, /0 evidence records/);
  assert.match(nullMastery, /0 unresolved mistakes/);

  const zeroMastery = formatEvidenceSummaryText({
    mastery_state: "novice",
    mastery_score: 0,
    confidence_score: 0,
    evidence_count: 2,
    unresolved_mistake_count: 1,
  });
  assert.match(zeroMastery, /Mastery: 0% \(novice\)/);
  assert.match(zeroMastery, /2 evidence records/);
  assert.match(zeroMastery, /1 unresolved mistake/);
});

test("WS-01-T06: resolves direct navigation actions and remains non-blocking when local AI is unavailable", async () => {
  const {
    getBackendUnavailableReason,
    loadTodayRecommendations,
    loadTodayRevisionQueue,
    resolveRecommendationNavigation,
    resolveRevisionNavigation,
  } = await import("./todayFocus.ts");
  const { createInitialWorkspaceState, workspaceReducer } = await import("./workspaceState.ts");
  const { interpretAiAvailabilityResponse } = await import("./aiStatus.ts");

  // Navigation mapping for recommendations
  const baseRec = {
    id: "r1",
    student_id: "s1",
    category: "weak_concept",
    target_type: "topic",
    target_id: "t1",
    target_slug: "cpp-pointers",
    language_slug: "cpp",
    activity_type: "coding_practice",
    recommended_difficulty: "intermediate",
    priority_score: 0.88,
    rule_id: "R2",
    rule_version: "v1",
    reason_summary: "Practice pointer syntax.",
    evidence_refs: [],
    status: "active",
    deferred_until: null,
    created_at: "2026-12-08T09:00:00Z",
    updated_at: "2026-12-08T09:00:00Z",
  };
  const codingTarget = resolveRecommendationNavigation(baseRec);
  assert.equal(codingTarget.kind, "coding-drawer");
  assert.equal(codingTarget.codingLanguage, "cpp");
  assert.equal(codingTarget.topicSlug, "cpp-pointers");

  const tutorTarget = resolveRecommendationNavigation({
    ...baseRec,
    activity_type: "concept_explanation",
  });
  assert.equal(tutorTarget.kind, "route");
  assert.equal(tutorTarget.path, "/tutor");

  const revTabTarget = resolveRecommendationNavigation({
    ...baseRec,
    activity_type: "revision",
  });
  assert.equal(revTabTarget.kind, "right-tab");
  assert.equal(revTabTarget.rightTab, "revision");

  const topicTarget = resolveRecommendationNavigation({
    ...baseRec,
    activity_type: "topic_study",
  });
  assert.equal(topicTarget.kind, "route");
  assert.equal(topicTarget.path, "/topics/cpp-pointers");

  // Navigation mapping for personalized revision items
  const revPractical = resolveRevisionNavigation({
    target_type: "concept",
    target_id: "c1",
    slug: "functions",
    title: "Functions",
    subject_slug: null,
    language_scope: "python",
    focus_mode: "practical_coding",
    priority_tier: "weak_mastery",
    priority_score: 0.75,
    reason_summary: "Practice coding functions.",
    reason_codes: ["weak_mastery_novice"],
    evidence_summary: {
      mastery_state: "novice",
      mastery_score: 0.3,
      confidence_score: 0.4,
      evidence_count: 3,
      unresolved_mistake_count: 1,
    },
    prerequisite_hint: null,
    last_revised_at: null,
    next_recommended_after: null,
    suppressed_reason: null,
  });
  assert.equal(revPractical.kind, "coding-drawer");
  assert.equal(revPractical.codingLanguage, "python");
  assert.equal(revPractical.conceptSlug, "functions");

  const revConceptual = resolveRevisionNavigation({
    ...{
      target_type: "concept" as const,
      target_id: "c1",
      slug: "functions",
      title: "Functions",
      subject_slug: null,
      language_scope: "conceptual" as const,
      focus_mode: "conceptual_review" as const,
      priority_tier: "overdue_refresh" as const,
      priority_score: 0.55,
      reason_summary: "Refresh conceptual understanding.",
      reason_codes: ["overdue_refresh"],
      evidence_summary: {
        mastery_state: "developing",
        mastery_score: 0.6,
        confidence_score: 0.5,
        evidence_count: 2,
        unresolved_mistake_count: 0,
      },
      prerequisite_hint: null,
      last_revised_at: null,
      next_recommended_after: null,
      suppressed_reason: null,
    },
  });
  assert.equal(revConceptual.kind, "right-tab");
  assert.equal(revConceptual.rightTab, "revision");

  // Backend unavailable vs online checks
  assert.match(
    getBackendUnavailableReason(offlineBackendState("Connection refused")) ?? "",
    /Backend is offline/,
  );
  assert.match(
    getBackendUnavailableReason(
      onlineBackendState({
        status: "degraded",
        app: "Study Buddy API",
        version: "0.1.0",
        database_configured: true,
        schema_ready: false,
        status_detail: "Migration required",
      }),
    ) ?? "",
    /Migration required/,
  );
  assert.equal(
    getBackendUnavailableReason(
      onlineBackendState({
        status: "ok",
        app: "Study Buddy API",
        version: "0.1.0",
        database_configured: true,
        schema_ready: true,
      }),
    ),
    null,
  );

  // Local AI unavailable does NOT block Today's Focus data loading or navigation
  let ws = createInitialWorkspaceState("/");
  ws = workspaceReducer(ws, {
    type: "SET_AI_STATUS",
    status: interpretAiAvailabilityResponse({
      status_code: "runtime_unavailable",
      runtime_available: false,
      model_available: false,
      message: "Local AI runtime is unreachable.",
    }),
  });
  assert.equal(ws.aiStatus.kind, "unavailable");

  const recLoaded = await loadTodayRecommendations("http://127.0.0.1:8000", async () => ({
    student_id: "s1",
    rule_version: "v1",
    refreshed_at: null,
    items: [baseRec],
  }));
  const revLoaded = await loadTodayRevisionQueue(
    "http://127.0.0.1:8000",
    "python",
    (async () => ({
      generated_at: "2026-12-08T09:00:00Z",
      rule_version: "v1",
      is_cold_start: true,
      cooldown_hours: 24,
      items: [],
      suppressed_count: 0,
    })) as typeof fetchPersonalizedRevisionQueue,
  );
  assert.equal(recLoaded.status, "ready");
  assert.equal(revLoaded.status, "empty");
});

test("WS-01-F1: filterCodeLibraryByQuery safely handles missing or malformed tags while preserving valid search", async () => {
  const { filterCodeLibraryByQuery } = await import("./workspaceLeftHelpers.ts");

  const entries = [
    {
      id: "e-valid",
      student_id: "s1",
      title: "Binary Search",
      description: "Logarithmic lookup",
      language_slug: "python" as const,
      code: "def bs(): pass",
      tags: ["algorithms", "search"],
      topic_id: null,
      concept_id: null,
      created_at: "2026-12-08T00:00:00Z",
      updated_at: "2026-12-08T00:00:00Z",
    },
    {
      id: "e-missing-tags",
      student_id: "s1",
      title: "Pointer Basics",
      description: "Raw pointer demo",
      language_slug: "cpp" as const,
      code: "int main(){return 0;}",
      tags: undefined as unknown as string[],
      topic_id: null,
      concept_id: null,
      created_at: "2026-12-08T00:00:00Z",
      updated_at: "2026-12-08T00:00:00Z",
    },
    {
      id: "e-malformed-tags",
      student_id: "s1",
      title: "Recursion Demo",
      description: "",
      language_slug: "python" as const,
      code: "def f(n): return n",
      tags: [null, 42, "recursion"] as unknown as string[],
      topic_id: null,
      concept_id: null,
      created_at: "2026-12-08T00:00:00Z",
      updated_at: "2026-12-08T00:00:00Z",
    },
  ];

  // Missing/malformed tags must not throw when searching non-matching or matching queries
  assert.deepEqual(
    filterCodeLibraryByQuery(entries, "nonexistent").map((e) => e.id),
    [],
  );
  assert.deepEqual(
    filterCodeLibraryByQuery(entries, "algorithms").map((e) => e.id),
    ["e-valid"],
  );
  assert.deepEqual(
    filterCodeLibraryByQuery(entries, "recursion").map((e) => e.id),
    ["e-malformed-tags"],
  );
  assert.deepEqual(
    filterCodeLibraryByQuery(entries, "pointer", "cpp").map((e) => e.id),
    ["e-missing-tags"],
  );
});

test("WS-02-T03: open-topic & canonical conversation creation payloads, auto-title display, and search/language filters", async () => {
  const {
    buildOpenTopicConversationPayload,
    toApiLanguageSlug,
  } = await import("./openTopicHelpers.ts");
  const {
    createConversation,
    listConversations,
  } = await import("./api/client.ts");

  assert.equal(toApiLanguageSlug("python"), "python");
  assert.equal(toApiLanguageSlug("cpp"), "cpp");
  assert.equal(toApiLanguageSlug("language-neutral"), undefined);

  // Blank input without curriculum topic returns null
  assert.equal(
    buildOpenTopicConversationPayload({ promptOrTopic: "   ", language: "python" }),
    null,
  );

  // Open-topic payload requires no manual title and inherits workspace language
  const openPayload = buildOpenTopicConversationPayload({
    promptOrTopic: "How do Python decorators work?",
    language: "python",
  });
  assert.deepEqual(openPayload, {
    prompt: "How do Python decorators work?",
    language_slug: "python",
  });

  // Canonical-topic payload preserves topic_slug without requiring manual title
  const canonPayload = buildOpenTopicConversationPayload({
    topicSlug: "cpp-variables-and-types",
    promptOrTopic: "",
    language: "cpp",
  });
  assert.deepEqual(canonPayload, {
    topic_slug: "cpp-variables-and-types",
    language_slug: "cpp",
  });

  const seenUrls: string[] = [];
  const mockFetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input.toString();
    seenUrls.push(`${init?.method ?? "GET"} ${url}`);
    if (url.endsWith("/api/tutor/conversations") && init?.method === "POST") {
      return new Response(
        JSON.stringify({
          id: "conv-open-1",
          topic_id: null,
          topic_slug: null,
          custom_topic_title: "Python decorators",
          language_slug: "python",
          title: "Python: Decorators",
          confirmed_concept_slugs: [],
          suggested_concept_slugs: ["functions"],
          custom_concept_labels: ["decorators"],
          created_at: "2026-12-08T10:00:00Z",
          updated_at: "2026-12-08T10:00:00Z",
        }),
        { status: 201 },
      );
    }
    if (url.includes("/api/tutor/conversations")) {
      return new Response(JSON.stringify([]), { status: 200 });
    }
    return new Response("not found", { status: 404 });
  }) as typeof fetch;

  const created = await createConversation(openPayload!, "http://127.0.0.1:8000", mockFetch);
  assert.equal(created.title, "Python: Decorators");
  assert.equal(created.topic_id, null);
  assert.deepEqual(created.confirmed_concept_slugs, []);
  assert.deepEqual(created.suggested_concept_slugs, ["functions"]);

  await listConversations({ q: "asyncio", language_slug: "python", limit: 30 }, "http://127.0.0.1:8000", mockFetch);
  assert.ok(seenUrls.some((u) => u.includes("q=asyncio") && u.includes("language_slug=python")));
});

test("WS-02-T03: inline rename, explicit concept confirmation, and lecture-to-conversation linkage", async () => {
  const {
    getPendingSuggestedConcepts,
    mergeConfirmedConcepts,
    validateConversationRename,
  } = await import("./openTopicHelpers.ts");
  const {
    confirmConversationConcepts,
    generateLecture,
    listLectures,
    renameConversation,
  } = await import("./api/client.ts");

  assert.equal(validateConversationRename("   "), "Conversation title cannot be empty.");
  assert.equal(validateConversationRename("x".repeat(201)), "Conversation title must be 200 characters or fewer.");
  assert.equal(validateConversationRename("Asyncio Event Loops"), null);

  assert.deepEqual(mergeConfirmedConcepts(["loops"], "functions"), ["loops", "functions"]);
  assert.deepEqual(mergeConfirmedConcepts(["loops"], "loops"), ["loops"]);
  assert.deepEqual(getPendingSuggestedConcepts(["loops", "functions"], ["loops"]), ["functions"]);

  const seenCalls: Array<{ url: string; method: string; body?: string }> = [];
  const mockFetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input.toString();
    const method = init?.method ?? "GET";
    seenCalls.push({ url, method, body: init?.body ? String(init.body) : undefined });

    if (url.endsWith("/api/tutor/conversations/c1") && method === "PATCH") {
      return new Response(
        JSON.stringify({
          id: "c1",
          topic_id: null,
          custom_topic_title: "Asyncio",
          language_slug: "python",
          title: "Renamed Asyncio Chat",
          confirmed_concept_slugs: [],
          suggested_concept_slugs: [],
          custom_concept_labels: [],
          created_at: "2026-12-08T10:00:00Z",
          updated_at: "2026-12-08T10:05:00Z",
        }),
        { status: 200 },
      );
    }
    if (url.endsWith("/api/tutor/conversations/c1/confirm-concepts") && method === "POST") {
      return new Response(
        JSON.stringify({
          id: "c1",
          topic_id: null,
          custom_topic_title: "Asyncio",
          language_slug: "python",
          title: "Renamed Asyncio Chat",
          confirmed_concept_slugs: ["functions"],
          suggested_concept_slugs: [],
          custom_concept_labels: [],
          created_at: "2026-12-08T10:00:00Z",
          updated_at: "2026-12-08T10:06:00Z",
        }),
        { status: 200 },
      );
    }
    if (url.endsWith("/api/tutor/lectures") && method === "POST") {
      return new Response(
        JSON.stringify({
          id: "lec-1",
          topic_id: null,
          conversation_id: "c1",
          custom_topic_title: "Asyncio",
          language_slug: "python",
          confirmed_concept_slugs: ["functions"],
          custom_concept_labels: [],
          difficulty_level: "intermediate",
          content: { summary_text: "Overview", structured_items: ["Explanation: A", "Examples: B", "Common Mistakes: C", "Summary: D"] },
          provenance: {
            task_family: "lecture_generation",
            template_id: "lecture_generate",
            template_version: 1,
            model: "qwen2.5-coder:7b",
            provider: "ollama",
            generated_at: "2026-12-08T10:07:00Z",
          },
          created_at: "2026-12-08T10:07:00Z",
        }),
        { status: 201 },
      );
    }
    if (url.includes("/api/tutor/lectures?conversation_id=c1")) {
      return new Response(JSON.stringify([]), { status: 200 });
    }
    return new Response("not found", { status: 404 });
  }) as typeof fetch;

  const renamed = await renameConversation("c1", "Renamed Asyncio Chat", "http://127.0.0.1:8000", mockFetch);
  assert.equal(renamed.title, "Renamed Asyncio Chat");

  const confirmed = await confirmConversationConcepts("c1", ["functions"], "http://127.0.0.1:8000", mockFetch);
  assert.deepEqual(confirmed.confirmed_concept_slugs, ["functions"]);

  const lec = await generateLecture({ conversation_id: "c1", difficulty_level: "intermediate" }, "http://127.0.0.1:8000", mockFetch);
  assert.equal(lec.conversation_id, "c1");

  await listLectures({ conversation_id: "c1" }, "http://127.0.0.1:8000", mockFetch);
  assert.ok(seenCalls.some((c) => c.url.includes("conversation_id=c1") && c.method === "GET"));
});

test("WS-02-T03: Temporary Chat workspace context inheritance, Hint summary, and privacy-safe state", async () => {
  const {
    buildHintContextSummary,
    resolveTempChatInheritedContext,
  } = await import("./openTopicHelpers.ts");
  const { createInitialWorkspaceState, workspaceReducer } = await import("./workspaceState.ts");
  const { saveWorkspaceLayout, WORKSPACE_LAYOUT_STORAGE_KEY } = await import("./workspaceLayout.ts");
  const { matchRoute } = await import("./routes.ts");

  // Inherited open-topic context
  const inheritedOpen = resolveTempChatInheritedContext({
    useWorkspaceContext: true,
    overrideTopicSlug: "",
    workspaceTopicSlug: null,
    workspaceTopicTitle: "Asyncio Event Loops",
    workspaceLanguage: "python",
  });
  assert.equal(inheritedOpen.topic_slug, null);
  assert.equal(inheritedOpen.topic_title, "Asyncio Event Loops");
  assert.equal(inheritedOpen.language_slug, "python");
  assert.equal(inheritedOpen.summaryLabel, "Python 3.12 · Asyncio Event Loops");

  // Disabled workspace inheritance falls back to manual topic override
  const manualOverride = resolveTempChatInheritedContext({
    useWorkspaceContext: false,
    overrideTopicSlug: "cpp-variables-and-types",
    workspaceTopicSlug: null,
    workspaceTopicTitle: "Asyncio Event Loops",
    workspaceLanguage: "cpp",
  });
  assert.equal(manualOverride.topic_slug, "cpp-variables-and-types");
  assert.equal(manualOverride.topic_title, null);
  assert.equal(manualOverride.language_slug, "cpp");

  // Hint context summary reflects Coding Drawer attachment and custom overrides
  assert.equal(
    buildHintContextSummary({
      language: "python",
      topicSlug: "python-loops",
      hasCodingDrawerCode: true,
      customOverridesCount: 2,
    }),
    "Python 3.12 · Topic: python-loops · Coding Drawer code attached · 2 custom fields",
  );

  // WorkspaceState non-persisted open-topic & refresh fields never enter localStorage
  let state = createInitialWorkspaceState("/tutor", { preferredLanguage: "python" });
  state = workspaceReducer(state, { type: "SET_CUSTOM_TOPIC_TITLE", title: "Asyncio Event Loops" });
  state = workspaceReducer(state, { type: "BUMP_CONVERSATION_REFRESH" });
  assert.equal(state.selectedCustomTopicTitle, "Asyncio Event Loops");
  assert.equal(state.conversationRefreshToken, 1);

  const store = new Map<string, string>();
  saveWorkspaceLayout(
    {
      leftCollapsed: state.leftCollapsed,
      leftWidth: state.leftWidth,
      rightCollapsed: state.rightCollapsed,
      rightWidth: state.rightWidth,
      activeRightTab: state.activeRightTab,
      codingDrawerOpen: false,
      codingDrawerHeight: 320,
      codingDrawerMaximized: false,
    },
    {
      getItem: (k: string) => store.get(k) ?? null,
      setItem: (k: string, v: string) => {
        store.set(k, v);
      },
    },
  );
  const rawSaved = store.get(WORKSPACE_LAYOUT_STORAGE_KEY) ?? "";
  assert.ok(!rawSaved.includes("Asyncio"));
  assert.ok(!rawSaved.includes("conversationRefreshToken"));

  // Compatibility routes remain intact
  for (const path of ["/tutor", "/chat-history", "/temp-chat", "/coding-lab"]) {
    assert.ok(matchRoute(path) !== null);
  }
});

test("WS-03-T01: readiness helpers, cross-language transfer helpers, and typed API clients", async () => {
  const {
    formatReadinessStateLabel,
    getEligibleTransferItems,
    getReadinessBadgeClass,
    getUnmetPrerequisites,
  } = await import("./readinessHelpers.ts");
  const {
    fetchCrossLanguageTransfer,
    fetchTopicReadiness,
  } = await import("./api/client.ts");

  assert.equal(formatReadinessStateLabel("known"), "Satisfied");
  assert.equal(formatReadinessStateLabel("developing"), "Developing");
  assert.equal(formatReadinessStateLabel("insufficient_evidence"), "Limited Evidence");
  assert.equal(formatReadinessStateLabel("unknown"), "Not Studied");

  assert.equal(getReadinessBadgeClass("known"), "badge badge-ok");
  assert.equal(getReadinessBadgeClass("developing"), "badge badge-warn");
  assert.equal(getReadinessBadgeClass("insufficient_evidence"), "badge");
  assert.equal(getReadinessBadgeClass("unknown"), "badge badge-danger");

  const mockFetch = (async (input: RequestInfo | URL) => {
    const url = typeof input === "string" ? input : input.toString();
    if (url.includes("/api/curriculum/topics/cpp-control-flow/readiness")) {
      return new Response(
        JSON.stringify({
          topic_slug: "cpp-control-flow",
          topic_title: "Control Flow (C++)",
          language_slug: "cpp",
          overall_readiness: "unknown",
          has_blockers: true,
          blocker_count: 1,
          summary_message: "1 mandatory prerequisite(s) need attention.",
          prerequisites: [
            {
              topic_id: "t1",
              topic_slug: "cpp-variables-and-types",
              topic_title: "Variables & Types (C++)",
              language_slug: "cpp",
              strength: "mandatory",
              depth: 1,
              via_topic_slug: null,
              readiness_state: "unknown",
              is_blocker: true,
              concept_slugs: ["concept-variables-and-data-types"],
              completed: false,
              evidence_count: 0,
              theoretical_mastery_state: null,
              practical_language_mastery_state: null,
              explanation: "No learning evidence recorded yet.",
            },
          ],
        }),
        { status: 200 },
      );
    }
    if (url.includes("/api/cross-language/transfer")) {
      return new Response(
        JSON.stringify({
          source_language: "python",
          target_language: "cpp",
          topic_slug: "cpp-control-flow",
          items: [
            {
              concept_slug: "concept-control-flow",
              concept_title: "Control Flow",
              mapping_status: "complete",
              transfer_eligible: true,
              source_language: "python",
              target_language: "cpp",
              source_topic_slug: "python-control-flow",
              target_topic_slug: "cpp-control-flow",
              conceptual_mastery: { mastery_state: "proficient", mastery_score: 0.8, evidence_count: 3 },
              source_language_mastery: { mastery_state: "mastered", mastery_score: 0.9, evidence_count: 4 },
              target_language_mastery: { mastery_state: "insufficient_evidence", mastery_score: 0.0, evidence_count: 0 },
              already_understood_summary: "You already have mastered familiarity in PYTHON.",
              target_practice_focus: "Practice CPP syntax directly.",
              key_differences: ["Blocks: PYTHON (Indentation) vs. CPP (Braces)"],
            },
            {
              concept_slug: "concept-unmapped",
              concept_title: "Unmapped",
              mapping_status: "unmapped",
              transfer_eligible: false,
              source_language: "python",
              target_language: "cpp",
              source_topic_slug: null,
              target_topic_slug: null,
              conceptual_mastery: { mastery_state: "insufficient_evidence", mastery_score: 0.0, evidence_count: 0 },
              source_language_mastery: { mastery_state: "insufficient_evidence", mastery_score: 0.0, evidence_count: 0 },
              target_language_mastery: { mastery_state: "insufficient_evidence", mastery_score: 0.0, evidence_count: 0 },
              already_understood_summary: "No complete mapping.",
              target_practice_focus: "Study directly.",
              key_differences: [],
            },
          ],
        }),
        { status: 200 },
      );
    }
    return new Response("not found", { status: 404 });
  }) as typeof fetch;

  const readiness = await fetchTopicReadiness("cpp-control-flow", "http://127.0.0.1:8000", mockFetch);
  assert.equal(readiness.has_blockers, true);
  assert.equal(getUnmetPrerequisites(readiness).length, 1);

  const transfer = await fetchCrossLanguageTransfer(
    { target_language: "cpp", topic_slug: "cpp-control-flow" },
    "http://127.0.0.1:8000",
    mockFetch,
  );
  const eligible = getEligibleTransferItems(transfer);
  assert.equal(eligible.length, 1);
  assert.equal(eligible[0].concept_slug, "concept-control-flow");
  assert.equal(eligible[0].target_language_mastery.evidence_count, 0);
});

test("WS-04-T01: assessment helpers, /assessments route, and typed assessment client", async () => {
  const {
    canSubmitAnswer,
    formatAssessmentModeLabel,
    formatAssessmentScore,
    generateAssessmentIdempotencyKey,
    getAssessmentOutcomeBadgeClass,
    getNextUnansweredItemIndex,
  } = await import("./assessmentHelpers.ts");

  assert.equal(matchRoute("/assessments")?.label, "Assessments");
  assert.equal(formatAssessmentModeLabel("mcq"), "Conceptual MCQ");
  assert.equal(formatAssessmentModeLabel("output_prediction"), "Output Prediction");
  assert.equal(getAssessmentOutcomeBadgeClass(true), "assessment-badge-correct");
  assert.equal(getAssessmentOutcomeBadgeClass(false), "assessment-badge-incorrect");

  const k1 = generateAssessmentIdempotencyKey("sess-1234", "item-5678");
  const k2 = generateAssessmentIdempotencyKey("sess-1234", "item-5678");
  assert.ok(k1.startsWith("assess-sess-123-item-567-"));
  assert.notEqual(k1, k2);

  assert.equal(
    formatAssessmentScore({
      id: "s1",
      assessment_mode: "mcq",
      status: "completed",
      topic_id: null,
      topic_slug: null,
      topic_title: null,
      concept_id: null,
      concept_slug: null,
      conversation_id: null,
      language_slug: "python",
      custom_topic_title: null,
      difficulty_level: "beginner",
      total_items: 2,
      answered_items: 2,
      correct_items: 1,
      score_pct: 50,
      started_at: "2026-12-08T10:00:00Z",
      expires_at: null,
      completed_at: "2026-12-08T10:05:00Z",
      updated_at: "2026-12-08T10:05:00Z",
    }),
    "1/2 (50%)",
  );

  const mcqItem = {
    id: "i1",
    item_index: 0,
    item_type: "mcq" as const,
    source_type: "canonical" as const,
    topic_id: null,
    concept_id: null,
    language_slug: "python" as const,
    prompt_text: "Question?",
    code_snippet: null,
    options: ["A", "B", "C", "D"],
    provenance: {},
    answered: false,
    expected_answer: null,
    explanation_text: null,
    misconception_note: null,
    attempt: null,
  };
  assert.equal(canSubmitAnswer(mcqItem, null, ""), false);
  assert.equal(canSubmitAnswer(mcqItem, 2, ""), true);
  assert.equal(getNextUnansweredItemIndex([{ ...mcqItem, answered: true }, { ...mcqItem, id: "i2" }]), 1);

  const mockFetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input.toString();
    if (url.endsWith("/api/assessments/sessions") && init?.method === "POST") {
      return new Response(
        JSON.stringify({
          session: {
            id: "sess-1",
            assessment_mode: "mcq",
            status: "in_progress",
            topic_id: "t1",
            topic_slug: "python-variables-and-types",
            topic_title: "Variables & Types (Python)",
            concept_id: "c1",
            concept_slug: "concept-variables-and-data-types",
            conversation_id: null,
            language_slug: "python",
            custom_topic_title: null,
            difficulty_level: "beginner",
            total_items: 1,
            answered_items: 0,
            correct_items: 0,
            score_pct: null,
            started_at: "2026-12-08T10:00:00Z",
            expires_at: null,
            completed_at: null,
            updated_at: "2026-12-08T10:00:00Z",
          },
          items: [mcqItem],
          feedback: null,
        }),
        { status: 201 },
      );
    }
    if (url.endsWith("/api/assessments/sessions/sess-1/items/i1/submit") && init?.method === "POST") {
      return new Response(
        JSON.stringify({
          replayed: false,
          session: {
            id: "sess-1",
            assessment_mode: "mcq",
            status: "completed",
            topic_id: "t1",
            topic_slug: "python-variables-and-types",
            topic_title: "Variables & Types (Python)",
            concept_id: "c1",
            concept_slug: "concept-variables-and-data-types",
            conversation_id: null,
            language_slug: "python",
            custom_topic_title: null,
            difficulty_level: "beginner",
            total_items: 1,
            answered_items: 1,
            correct_items: 1,
            score_pct: 100,
            started_at: "2026-12-08T10:00:00Z",
            expires_at: null,
            completed_at: "2026-12-08T10:01:00Z",
            updated_at: "2026-12-08T10:01:00Z",
          },
          item: {
            ...mcqItem,
            answered: true,
            expected_answer: { correct_option_index: 1 },
            explanation_text: "Because B.",
          },
          feedback: {
            summary_text: "Strong work.",
            recurring_mistakes: [],
            next_steps: [],
          },
        }),
        { status: 200 },
      );
    }
    if (url.endsWith("/api/assessments/sessions/sess-1/complete") && init?.method === "POST") {
      return new Response(
        JSON.stringify({
          session: {
            id: "sess-1",
            assessment_mode: "mcq",
            status: "completed",
            topic_id: "t1",
            topic_slug: "python-variables-and-types",
            topic_title: "Variables & Types (Python)",
            concept_id: "c1",
            concept_slug: "concept-variables-and-data-types",
            conversation_id: null,
            language_slug: "python",
            custom_topic_title: null,
            difficulty_level: "beginner",
            total_items: 1,
            answered_items: 1,
            correct_items: 1,
            score_pct: 100,
            started_at: "2026-12-08T10:00:00Z",
            expires_at: null,
            completed_at: "2026-12-08T10:01:00Z",
            updated_at: "2026-12-08T10:01:00Z",
          },
          items: [],
          feedback: null,
        }),
        { status: 200 },
      );
    }
    return new Response("not found", { status: 404 });
  }) as typeof fetch;

  const created = await createAssessmentSession(
    { mode: "mcq", topic_slug: "python-variables-and-types", language_slug: "python" },
    "http://127.0.0.1:8000",
    mockFetch,
  );
  assert.equal(created.items[0].expected_answer, null);

  const submitted = await submitAssessmentAnswer(
    "sess-1",
    "i1",
    { idempotency_key: "k1", selected_option_index: 1 },
    "http://127.0.0.1:8000",
    mockFetch,
  );
  assert.equal(submitted.session.status, "completed");
  assert.equal(submitted.item.explanation_text, "Because B.");

  const completed = await completeAssessmentSession("sess-1", "http://127.0.0.1:8000", mockFetch);
  assert.equal(completed.session.status, "completed");
});

test("WS-05-T01: challenge helpers, dirty-buffer guard, and typed challenge client", async () => {
  const {
    buildChallengeStarterHandoff,
    formatChallengeTestSummary,
    generateChallengeIdempotencyKey,
    isChallengeBufferDirty,
  } = await import("./challengeHelpers.ts");
  const { CODING_STARTER_CODE } = await import("./workspaceState.ts");

  assert.equal(isChallengeBufferDirty("", "python"), false);
  assert.equal(isChallengeBufferDirty(CODING_STARTER_CODE.python, "python"), false);
  assert.equal(isChallengeBufferDirty("print(42)", "python"), true);

  const k1 = generateChallengeIdempotencyKey("sess-abcd");
  const k2 = generateChallengeIdempotencyKey("sess-abcd");
  assert.ok(k1.startsWith("chal-sess-abc-"));
  assert.notEqual(k1, k2);

  assert.equal(
    formatChallengeTestSummary({
      id: "a1",
      status: "draft_unexecuted",
      is_correct: false,
      visible_results: [],
      visible_passed: 0,
      visible_total: 2,
      hidden_passed: 0,
      hidden_total: 2,
      feedback_text: "Unavailable",
      learning_event_id: null,
      submitted_at: "2026-12-08T10:00:00Z",
    }),
    "Draft saved (sandbox unavailable — not executed)",
  );

  const mockFetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input.toString();
    if (url.includes("/api/challenges?") && (!init?.method || init.method === "GET")) {
      return new Response(
        JSON.stringify({
          sandbox_available: false,
          sandbox_reason: "No podman",
          sandbox_limits: { network: "none" },
          items: [
            {
              slug: "challenge-py-vars-sum",
              title: "Challenge: Sum Two Integers (Python)",
              topic_slug: "python-variables-and-types",
              topic_title: "Variables & Types (Python)",
              concept_slug: "concept-variables-and-data-types",
              language_slug: "python",
              difficulty_level: "beginner",
              visible_test_count: 2,
              hidden_test_count: 2,
              latest_status: null,
            },
          ],
        }),
        { status: 200 },
      );
    }
    if (url.endsWith("/api/challenges/sessions") && init?.method === "POST") {
      return new Response(
        JSON.stringify({
          session_id: "cs-1",
          status: "in_progress",
          challenge_slug: "challenge-py-vars-sum",
          title: "Challenge: Sum Two Integers (Python)",
          instructions: "Sum two ints.",
          constraints: "int(input())",
          starter_code: "a = int(input())\n",
          language_slug: "python",
          topic_slug: "python-variables-and-types",
          concept_slug: "concept-variables-and-data-types",
          difficulty_level: "beginner",
          visible_tests: [],
          hidden_test_count: 2,
          sandbox_available: false,
          sandbox_reason: "No podman",
          sandbox_limits: { network: "none" },
          attempts: [],
        }),
        { status: 201 },
      );
    }
    if (url.endsWith("/api/challenges/sessions/cs-1/submit") && init?.method === "POST") {
      return new Response(
        JSON.stringify({
          replayed: false,
          session_status: "in_progress",
          sandbox_unavailable: true,
          attempt: {
            id: "att-1",
            status: "draft_unexecuted",
            is_correct: false,
            visible_results: [],
            visible_passed: 0,
            visible_total: 2,
            hidden_passed: 0,
            hidden_total: 2,
            feedback_text: "Sandbox unavailable.",
            learning_event_id: "ev-1",
            submitted_at: "2026-12-08T10:01:00Z",
          },
        }),
        { status: 200 },
      );
    }
    return new Response("not found", { status: 404 });
  }) as typeof fetch;

  const listRes = await listPracticalChallenges({ languageSlug: "python" }, "http://127.0.0.1:8000", mockFetch);
  assert.equal(listRes.items.length, 1);

  const sessRes = await createChallengeSession(
    { challenge_slug: "challenge-py-vars-sum" },
    "http://127.0.0.1:8000",
    mockFetch,
  );
  const handoff = buildChallengeStarterHandoff(sessRes);
  assert.equal(handoff.language_slug, "python");
  assert.equal(handoff.code, "a = int(input())\n");

  const subRes = await submitChallengeSolution(
    "cs-1",
    { idempotency_key: "k1", code: "print(1)" },
    "http://127.0.0.1:8000",
    mockFetch,
  );
  assert.equal(subRes.sandbox_unavailable, true);
  assert.equal(subRes.attempt.status, "draft_unexecuted");
});


test("WS-06 Java workspace state maintains independent Java buffer, starter code, and helpers", async () => {
  const {
    CODING_STARTER_CODE,
    createInitialWorkspaceState,
    normalizeWorkspaceLanguage,
    workspaceReducer,
  } = await import("./workspaceState.ts");
  const { formatAnalyticsLanguageScope } = await import("./analyticsHelpers.ts");
  const { formatPersonalizedLanguageScope } = await import("./revisionHelpers.ts");
  const { toApiLanguageSlug } = await import("./openTopicHelpers.ts");

  assert.equal(normalizeWorkspaceLanguage("java"), "java");
  assert.equal(toApiLanguageSlug("java"), "java");
  assert.equal(formatAnalyticsLanguageScope("java"), "Java 25");
  assert.equal(formatPersonalizedLanguageScope("java"), "Java 25");
  assert.ok(CODING_STARTER_CODE.java.includes("public class Main"));

  let state = createInitialWorkspaceState("/coding-lab", { preferredLanguage: "java" });
  assert.equal(state.selectedLanguage, "java");
  assert.equal(state.codingLanguage, "java");
  assert.equal(state.codingBuffers.java, CODING_STARTER_CODE.java);

  state = workspaceReducer(state, {
    type: "SET_CODING_CODE",
    language: "java",
    code: "public class Main { public static void main(String[] a) { System.out.println(99); } }",
  });
  state = workspaceReducer(state, { type: "SET_LANGUAGE", language: "python" });
  assert.equal(state.codingLanguage, "python");
  assert.equal(state.codingBuffers.python, CODING_STARTER_CODE.python);
  assert.ok(state.codingBuffers.java.includes("System.out.println(99)"));
});

test("Enter-to-send, SSE chunk parsing, streaming accumulation, deleteConversation, and Temp Chat zero storage", async () => {
  const { parseSseChunk, shouldSubmitOnEnter } = await import("./tutorState.ts");
  const { deleteConversation, streamTempChatMessage, streamTutorMessage } = await import("./api/client.ts");

  // Enter-to-send behavior
  assert.equal(shouldSubmitOnEnter({ key: "Enter", shiftKey: false }), true);
  assert.equal(shouldSubmitOnEnter({ key: "Enter", shiftKey: true }), false);
  assert.equal(shouldSubmitOnEnter({ key: "Enter", shiftKey: false, isComposing: true }), false);
  assert.equal(shouldSubmitOnEnter({ key: "a", shiftKey: false }), false);

  // Split SSE chunk parsing
  const p1 = parseSseChunk('data: {"type":"token","text":"Hel"}\n\ndata: {"type":"tok');
  assert.equal(p1.events.length, 1);
  assert.equal(p1.events[0].text, "Hel");
  const p2 = parseSseChunk(`${p1.remainder}en","text":"lo"}\n\ndata: {"type":"done","message_id":"m1"}\n\n`);
  assert.equal(p2.events.length, 2);
  assert.equal(p2.events[0].text, "lo");
  assert.equal(p2.events[1].type, "done");

  // Streaming helper accumulation + done callback
  const encoder = new TextEncoder();
  const makeStreamFetch = (chunks: string[]): typeof fetch =>
    (async () =>
      new Response(
        new ReadableStream({
          start(controller) {
            for (const c of chunks) {
              controller.enqueue(encoder.encode(c));
            }
            controller.close();
          },
        }),
        { status: 200, headers: { "Content-Type": "text/event-stream" } },
      )) as typeof fetch;

  let acc = "";
  let doneMeta: { message_id?: string; conversation_id?: string } | null = null;
  await streamTutorMessage(
    "http://127.0.0.1:8000",
    "conv-1",
    "explain loops",
    {
      onToken: (t) => {
        acc += t;
      },
      onDone: (meta) => {
        doneMeta = meta;
      },
      onError: (e) => {
        assert.fail(`Unexpected error: ${e.message}`);
      },
    },
    undefined,
    makeStreamFetch([
      'data: {"type":"token","text":"Loops "}\n\n',
      'data: {"type":"token","text":"repeat."}\n\n',
      'data: {"type":"done","message_id":"msg-9","conversation_id":"conv-1"}\n\n',
    ]),
  );
  assert.equal(acc, "Loops repeat.");
  assert.deepEqual(doneMeta, { message_id: "msg-9", conversation_id: "conv-1" });

  // Temp chat streaming + zero browser storage
  let tempAcc = "";
  let tempDone = false;
  await streamTempChatMessage(
    "http://127.0.0.1:8000",
    { message: "quick question", history: [], language_slug: "python" },
    {
      onToken: (t) => {
        tempAcc += t;
      },
      onDone: () => {
        tempDone = true;
      },
      onError: (e) => {
        assert.fail(`Unexpected error: ${e.message}`);
      },
    },
    undefined,
    makeStreamFetch(['data: {"type":"token","text":"Quick answer."}\n\ndata: {"type":"done"}\n\n']),
  );
  assert.equal(tempAcc, "Quick answer.");
  assert.equal(tempDone, true);

  // deleteConversation calls DELETE /api/tutor/conversations/{id}
  let deleteMethod = "";
  let deleteUrl = "";
  const delRes = await deleteConversation("http://127.0.0.1:8000", "conv-1", (async (url, init) => {
    deleteUrl = String(url);
    deleteMethod = init?.method ?? "";
    return new Response(JSON.stringify({ deleted: true }), { status: 200 });
  }) as typeof fetch);
  assert.equal(deleteMethod, "DELETE");
  assert.equal(deleteUrl, "http://127.0.0.1:8000/api/tutor/conversations/conv-1");
  assert.deepEqual(delRes, { deleted: true });
});

test("Chat Revision helpers enablement, Escape close, and generateConversationRevision API call", async () => {
  const { canOpenChatRevision, shouldCloseRevisionOnKey } = await import("./tutorState.ts");
  const { generateConversationRevision } = await import("./api/client.ts");

  assert.equal(canOpenChatRevision(null, 4, false), false);
  assert.equal(canOpenChatRevision("conv-1", 1, false), false);
  assert.equal(canOpenChatRevision("conv-1", 2, true), false);
  assert.equal(canOpenChatRevision("conv-1", 2, false), true);

  assert.equal(shouldCloseRevisionOnKey("Escape"), true);
  assert.equal(shouldCloseRevisionOnKey("Enter"), false);

  let calledUrl = "";
  let calledMethod = "";
  const rev = await generateConversationRevision("http://127.0.0.1:8000", "conv-1", (async (url, init) => {
    calledUrl = String(url);
    calledMethod = init?.method ?? "";
    return new Response(
      JSON.stringify({
        conversation_id: "conv-1",
        markdown: "## Key Concepts Covered\n- Loops",
        generated_at: "2026-12-08T12:00:00Z",
        source: "ai",
        message_count: 2,
      }),
      { status: 200 },
    );
  }) as typeof fetch);

  assert.equal(calledMethod, "POST");
  assert.equal(calledUrl, "http://127.0.0.1:8000/api/tutor/conversations/conv-1/revision");
  assert.equal(rev.source, "ai");
  assert.equal(rev.message_count, 2);
});

test("CodeMirror IDE extensions, per-language Coding Lab isolation, sandbox check, and Code Library helpers", async () => {
  const { EditorState } = await import("@codemirror/state");
  const {
    buildCodeLibraryOpenHandoff,
    buildCodeMirrorIdeExtensions,
    formatLibraryLanguageLabel,
    formatSandboxBannerMessage,
    getCodingFileBadgeLabel,
    isCodingBufferDirty,
    removeLibraryEntryById,
    resolveSaveMode,
  } = await import("./codingLabHelpers.ts");
  const {
    CODING_STARTER_CODE,
    createInitialWorkspaceState,
    workspaceReducer,
  } = await import("./workspaceState.ts");
  const { checkCodingLabSandbox } = await import("./api/client.ts");

  // 1. CodeMirror IDE extensions instantiate cleanly for Python, C++, Java in both themes
  for (const language of ["python", "cpp", "java"] as const) {
    for (const theme of ["light", "dark"] as const) {
      const state = EditorState.create({
        doc: CODING_STARTER_CODE[language],
        extensions: buildCodeMirrorIdeExtensions({
          language,
          theme,
          onRunShortcut: () => {},
          onSaveShortcut: () => {},
        }),
      });
      assert.equal(state.doc.toString(), CODING_STARTER_CODE[language]);
    }
  }

  // 2. Per-language independent buffers + Code Library metadata isolation
  let ws = createInitialWorkspaceState("/coding-lab", { preferredLanguage: "python" });
  assert.equal(getCodingFileBadgeLabel(ws.codingMeta.python), "Unsaved");
  assert.equal(resolveSaveMode(ws.codingMeta.python), "create");
  assert.equal(isCodingBufferDirty(ws.codingBuffers.python, "python", ws.codingMeta.python), false);

  // Open a Python file from Code Library
  const pyHandoff = buildCodeLibraryOpenHandoff({
    id: "lib-py-1",
    language_slug: "python",
    code: "print(123)\n",
    title: "Print 123",
  });
  ws = workspaceReducer(ws, {
    type: "APPLY_CODING_HANDOFF",
    language: pyHandoff.language_slug,
    code: pyHandoff.code,
    title: pyHandoff.title,
    entryId: pyHandoff.entryId,
  });
  assert.equal(ws.codingMeta.python.entryId, "lib-py-1");
  assert.equal(getCodingFileBadgeLabel(ws.codingMeta.python), "Print 123");
  assert.equal(resolveSaveMode(ws.codingMeta.python), "update");
  assert.equal(isCodingBufferDirty("print(123)\n", "python", ws.codingMeta.python), false);
  assert.equal(isCodingBufferDirty("print(456)\n", "python", ws.codingMeta.python), true);

  // Switch to C++: Python metadata and buffer remain isolated
  ws = workspaceReducer(ws, { type: "SET_CODING_LANGUAGE", language: "cpp" });
  assert.equal(ws.codingLanguage, "cpp");
  assert.equal(ws.codingMeta.cpp.entryId, null);
  assert.equal(getCodingFileBadgeLabel(ws.codingMeta.cpp), "Unsaved");
  assert.equal(ws.codingMeta.python.entryId, "lib-py-1");
  assert.equal(ws.codingBuffers.python, "print(123)\n");

  // Save C++ entry, then reset C++ without affecting Python
  ws = workspaceReducer(ws, {
    type: "SET_CODING_ENTRY_SAVED",
    language: "cpp",
    entryId: "lib-cpp-1",
    title: "Hello C++",
    savedCode: "int main() { return 0; }",
  });
  assert.equal(ws.codingMeta.cpp.entryId, "lib-cpp-1");
  ws = workspaceReducer(ws, { type: "RESET_CODING_BUFFER", language: "cpp" });
  assert.equal(ws.codingMeta.cpp.entryId, null);
  assert.equal(ws.codingBuffers.cpp, CODING_STARTER_CODE.cpp);
  assert.equal(ws.codingMeta.python.entryId, "lib-py-1");

  // 3. Sandbox status banner & checkCodingLabSandbox
  assert.equal(
    formatSandboxBannerMessage({
      available: true,
      runtime: "podman",
      reason: "ok",
      message: "Ready",
      supported_languages: ["python", "cpp", "java"],
      limits: {},
    }),
    null,
  );
  assert.equal(
    formatSandboxBannerMessage({
      available: false,
      runtime: "podman",
      reason: "vm_stopped",
      message: "Start Podman VM with: podman machine start",
      supported_languages: [],
      limits: {},
    }),
    "Start Podman VM with: podman machine start",
  );

  let sandboxUrl = "";
  let sandboxMethod = "";
  const sandboxRes = await checkCodingLabSandbox("http://127.0.0.1:8000", (async (url, init) => {
    sandboxUrl = String(url);
    sandboxMethod = init?.method ?? "";
    return new Response(
      JSON.stringify({
        available: true,
        runtime: "podman",
        reason: "ok",
        message: "Sandbox ready",
        supported_languages: ["python", "cpp", "java"],
        limits: {},
      }),
      { status: 200 },
    );
  }) as typeof fetch);
  assert.equal(sandboxMethod, "POST");
  assert.equal(sandboxUrl, "http://127.0.0.1:8000/api/coding-lab/check-sandbox");
  assert.equal(sandboxRes.available, true);

  // 4. Code Library helpers
  assert.equal(formatLibraryLanguageLabel("cpp"), "C++");
  assert.equal(formatLibraryLanguageLabel("java"), "Java");
  assert.deepEqual(
    removeLibraryEntryById([{ id: "a" }, { id: "b" }], "a"),
    [{ id: "b" }],
  );
});

test("Dynamic Assessments 3-input launcher, mixed MCQ + output_prediction helpers, and challenge API", async () => {
  const {
    canStartDynamicAssessment,
    canSubmitAnswer,
    formatPastResultsToggleLabel,
    getQuestionSubtype,
    isOptionBasedItem,
  } = await import("./assessmentHelpers.ts");
  const { createAssessmentSession, createChallengeSession } = await import("./api/client.ts");

  assert.equal(canStartDynamicAssessment("", "python", "mcq", false), false);
  assert.equal(canStartDynamicAssessment("   ", "cpp", "practical", false), false);
  assert.equal(canStartDynamicAssessment("Loops", "python", "mcq", true), false);
  assert.equal(canStartDynamicAssessment("Loops", "java", "practical", false), true);
  assert.equal(formatPastResultsToggleLabel(3, false), "Past Results (3)");
  assert.equal(formatPastResultsToggleLabel(3, true), "Hide Past Results (3)");

  const mixedOutputItem = {
    id: "item-1",
    item_index: 0,
    item_type: "output_prediction" as const,
    question_subtype: "output_prediction" as const,
    source_type: "ai_generated" as const,
    topic_id: null,
    concept_id: null,
    language_slug: "python" as const,
    prompt_text: "What will this code output?",
    code_snippet: "print(2 + 3)",
    options: ["5", "23", "6", "Error"],
    provenance: {},
    answered: false,
    expected_answer: null,
    explanation_text: null,
    misconception_note: null,
    attempt: null,
  };
  assert.equal(getQuestionSubtype(mixedOutputItem), "output_prediction");
  assert.equal(isOptionBasedItem(mixedOutputItem), true);
  assert.equal(canSubmitAnswer(mixedOutputItem, null, ""), false);
  assert.equal(canSubmitAnswer(mixedOutputItem, 0, ""), true);

  let lastUrl = "";
  let lastBody: Record<string, unknown> = {};
  const mockFetch = (async (url: string | URL | Request, init?: RequestInit) => {
    lastUrl = String(url);
    lastBody = JSON.parse(String(init?.body ?? "{}"));
    return new Response(
      JSON.stringify({
        session: {
          id: "s1",
          assessment_mode: "mcq",
          status: "in_progress",
          topic_id: null,
          topic_slug: null,
          topic_title: null,
          concept_id: null,
          concept_slug: null,
          conversation_id: null,
          language_slug: "python",
          custom_topic_title: "Loops",
          difficulty_level: "beginner",
          total_items: 5,
          answered_items: 0,
          correct_items: 0,
          score_pct: null,
          started_at: "2026-12-09T00:00:00Z",
          expires_at: null,
          completed_at: null,
          updated_at: "2026-12-09T00:00:00Z",
        },
        items: [],
        feedback: null,
      }),
      { status: 201 },
    );
  }) as typeof fetch;

  await createAssessmentSession(
    { mode: "mcq", topic_text: "Loops", language_slug: "python", question_count: 5 },
    "http://127.0.0.1:8000",
    mockFetch,
  );
  assert.equal(lastUrl, "http://127.0.0.1:8000/api/assessments/sessions");
  assert.equal(lastBody.topic_text, "Loops");
  assert.equal(lastBody.question_count, 5);

  await createChallengeSession(
    { topic_text: "Recursion", language_slug: "java" },
    "http://127.0.0.1:8000",
    mockFetch,
  );
  assert.equal(lastUrl, "http://127.0.0.1:8000/api/challenges/sessions");
  assert.equal(lastBody.topic_text, "Recursion");
  assert.equal(lastBody.language_slug, "java");
});


test("merged Profile & Analytics helpers group concepts, separate theory/practice, and detect active languages", async () => {
  const { formatMasteryStateLabel, getActiveLanguages, groupConceptMasteryRows } = await import(
    "./analyticsHelpers.ts"
  );

  assert.equal(formatMasteryStateLabel("mastered"), "Mastered");
  assert.equal(formatMasteryStateLabel("insufficient_evidence"), "Insufficient evidence");

  const grouped = groupConceptMasteryRows([
    {
      concept_id: "c-loops",
      concept_slug: "loops",
      concept_title: "Loops",
      language_slug: null,
      mastery_state: "developing",
      mastery_score: 0.6,
      confidence_score: 0.5,
      evidence_count: 3,
      supporting_event_ids: ["e1"],
      rule_version: "v1",
      updated_at: "2026-12-09T00:00:00Z",
    },
    {
      concept_id: "c-loops",
      concept_slug: "loops",
      concept_title: "Loops",
      language_slug: "python",
      mastery_state: "proficient",
      mastery_score: 0.8,
      confidence_score: 0.7,
      evidence_count: 4,
      supporting_event_ids: ["e2"],
      rule_version: "v1",
      updated_at: "2026-12-09T00:00:00Z",
    },
  ]);

  assert.equal(grouped.length, 1);
  assert.equal(grouped[0].conceptTitle, "Loops");
  assert.equal(grouped[0].primaryState, "proficient");
  assert.deepEqual(grouped[0].languages, ["Conceptual", "Python"]);
  assert.equal(grouped[0].conceptualState, "Developing");
  assert.deepEqual(grouped[0].practicalLanguages, ["Python: Proficient"]);

  const active = getActiveLanguages([
    {
      language_scope: "conceptual",
      assessed_concepts_count: 1,
      mastered_count: 0,
      developing_or_novice_count: 1,
      unresolved_mistakes_count: 0,
      dimensions: [],
    },
    {
      language_scope: "python",
      assessed_concepts_count: 2,
      mastered_count: 1,
      developing_or_novice_count: 1,
      unresolved_mistakes_count: 0,
      dimensions: [],
    },
    {
      language_scope: "cpp",
      assessed_concepts_count: 0,
      mastered_count: 0,
      developing_or_novice_count: 0,
      unresolved_mistakes_count: 0,
      dimensions: [],
    },
    {
      language_scope: "java",
      assessed_concepts_count: 1,
      mastered_count: 0,
      developing_or_novice_count: 1,
      unresolved_mistakes_count: 0,
      dimensions: [],
    },
  ]);
  assert.deepEqual(active, ["Python", "Java"]);
});

test("PDF upload 20 MB client validation, status badges, polling, and narrow-width split fallback helpers", async () => {
  const {
    computePdfQuotaPercent,
    DEFAULT_PDF_MAX_FILE_BYTES,
    formatPdfBytes,
    getPdfSummaryStatusBadge,
    hasActivePdfSummarization,
    NARROW_PDF_SPLIT_BREAKPOINT,
    resolvePdfSplitPaneLayout,
    shouldUseStackedPdfSplit,
    validatePdfUploadFile,
  } = await import("./pdfHelpers.ts");

  assert.equal(DEFAULT_PDF_MAX_FILE_BYTES, 20 * 1024 * 1024);
  assert.equal(formatPdfBytes(0), "0 B");
  assert.equal(formatPdfBytes(1536), "1.5 KB");
  assert.equal(formatPdfBytes(5 * 1024 * 1024), "5.0 MB");

  // Client-side 20 MB + PDF type validation
  assert.equal(
    validatePdfUploadFile({ name: "notes.pdf", type: "application/pdf", size: 1024 }),
    null,
  );
  assert.equal(
    validatePdfUploadFile({ name: "NOTES.PDF", type: "", size: 2048 }),
    null,
  );
  assert.ok(
    validatePdfUploadFile({ name: "image.png", type: "image/png", size: 1024 })?.includes("Only PDF"),
  );
  assert.ok(
    validatePdfUploadFile({ name: "empty.pdf", type: "application/pdf", size: 0 })?.includes("empty"),
  );
  assert.ok(
    validatePdfUploadFile({
      name: "huge.pdf",
      type: "application/pdf",
      size: DEFAULT_PDF_MAX_FILE_BYTES + 1,
    })?.includes("20.0 MB"),
  );

  // Status badges & polling detection
  assert.equal(getPdfSummaryStatusBadge("ready").label, "Summary Ready");
  assert.equal(getPdfSummaryStatusBadge("pending").isInFlight, true);
  assert.equal(getPdfSummaryStatusBadge("processing").label, "Summarizing...");
  assert.equal(getPdfSummaryStatusBadge("interrupted").canRetry, true);
  assert.equal(getPdfSummaryStatusBadge("failed").canRetry, true);

  assert.equal(hasActivePdfSummarization([{ summary_status: "ready" }, { summary_status: "failed" }]), false);
  assert.equal(hasActivePdfSummarization([{ summary_status: "ready" }, { summary_status: "processing" }]), true);
  assert.equal(computePdfQuotaPercent(50, 200), 25);

  // Reader vs. 50/50 split & narrow-width tab fallback
  assert.equal(shouldUseStackedPdfSplit(NARROW_PDF_SPLIT_BREAKPOINT), false);
  assert.equal(shouldUseStackedPdfSplit(NARROW_PDF_SPLIT_BREAKPOINT - 1), true);
  assert.deepEqual(resolvePdfSplitPaneLayout(1100, "pdf"), {
    isNarrow: false,
    showPdfPane: true,
    showChatPane: true,
  });
  assert.deepEqual(resolvePdfSplitPaneLayout(700, "pdf"), {
    isNarrow: true,
    showPdfPane: true,
    showChatPane: false,
  });
  assert.deepEqual(resolvePdfSplitPaneLayout(700, "chat"), {
    isNarrow: true,
    showPdfPane: false,
    showChatPane: true,
  });
});

test("PDF API client methods and cross-port-safe Blob URL loader", async () => {
  const {
    ApiError,
    deletePdf,
    fetchPdfBlobUrl,
    fetchPdfDetail,
    fetchPdfs,
    retryPdfSummary,
    uploadPdf,
  } = await import("./api/client.ts");

  const sampleDoc = {
    id: "pdf-1",
    title: "Algorithms Notes",
    original_filename: "algo.pdf",
    content_type: "application/pdf",
    file_size_bytes: 4096,
    sha256_hex: "abc123",
    page_count: 3,
    extracted_text_chars: 1200,
    ai_summary: "## Summary\n- Recursion",
    summary_status: "ready" as const,
    summary_error: null,
    conversation_id: "conv-pdf-1",
    created_at: "2026-12-14T10:00:00Z",
    updated_at: "2026-12-14T10:01:00Z",
  };

  let uploadedTitle = "";
  let fetchedQuery = "";
  const mockFetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    if (url.endsWith("/api/pdfs/upload") && method === "POST") {
      const body = init?.body as FormData;
      uploadedTitle = String(body.get("title") ?? "");
      return new Response(JSON.stringify({ ...sampleDoc, summary_status: "pending", ai_summary: null }), {
        status: 201,
      });
    }
    if (url.includes("/api/pdfs?") || url.endsWith("/api/pdfs")) {
      fetchedQuery = url;
      return new Response(
        JSON.stringify({
          items: [sampleDoc],
          quota: { used_bytes: 4096, quota_bytes: 524288000, max_file_bytes: 20971520 },
        }),
        { status: 200 },
      );
    }
    if (url.endsWith("/api/pdfs/pdf-1") && method === "GET") {
      return new Response(JSON.stringify(sampleDoc), { status: 200 });
    }
    if (url.endsWith("/api/pdfs/pdf-1/file") && method === "GET") {
      return new Response(new Blob(["%PDF-1.4\n"], { type: "application/pdf" }), { status: 200 });
    }
    if (url.endsWith("/api/pdfs/missing/file") && method === "GET") {
      return new Response(JSON.stringify({ detail: "PDF document not found." }), { status: 404 });
    }
    if (url.endsWith("/api/pdfs/pdf-1/summarize") && method === "POST") {
      return new Response(JSON.stringify({ ...sampleDoc, summary_status: "pending" }), { status: 200 });
    }
    if (url.endsWith("/api/pdfs/pdf-1") && method === "DELETE") {
      return new Response(JSON.stringify({ deleted: true }), { status: 200 });
    }
    return new Response("not found", { status: 404 });
  }) as typeof fetch;

  const pdfFile = new File(["%PDF-1.4\n"], "algo.pdf", { type: "application/pdf" });
  const uploaded = await uploadPdf("http://127.0.0.1:8000", pdfFile, "Algorithms Notes", mockFetch);
  assert.equal(uploaded.id, "pdf-1");
  assert.equal(uploadedTitle, "Algorithms Notes");

  const list = await fetchPdfs("http://127.0.0.1:8000", "algo", mockFetch);
  assert.ok(fetchedQuery.includes("q=algo"));
  assert.equal(list.items.length, 1);
  assert.equal(list.quota.used_bytes, 4096);

  const detail = await fetchPdfDetail("http://127.0.0.1:8000", "pdf-1", mockFetch);
  assert.equal(detail.conversation_id, "conv-pdf-1");

  const blobUrl = await fetchPdfBlobUrl("http://127.0.0.1:8000", "pdf-1", undefined, mockFetch);
  assert.ok(blobUrl.startsWith("blob:"));
  URL.revokeObjectURL(blobUrl);

  await assert.rejects(
    () => fetchPdfBlobUrl("http://127.0.0.1:8000", "missing", undefined, mockFetch),
    (err: unknown) => err instanceof ApiError && err.status === 404,
  );

  const retried = await retryPdfSummary("http://127.0.0.1:8000", "pdf-1", mockFetch);
  assert.equal(retried.summary_status, "pending");

  const deleted = await deletePdf("http://127.0.0.1:8000", "pdf-1", mockFetch);
  assert.deepEqual(deleted, { deleted: true });
});

test("Chat History PDF badge, split-screen handoff routing, and zero browser storage", async () => {
  const { getConversationOpenTarget, isPdfLinkedConversation } = await import("./pdfHelpers.ts");
  const { createInitialWorkspaceState, workspaceReducer } = await import("./workspaceState.ts");
  const { saveWorkspaceLayout, WORKSPACE_LAYOUT_STORAGE_KEY } = await import("./workspaceLayout.ts");

  const pdfConv = { id: "c-pdf", pdf_document_id: "pdf-99" };
  const tutorConv = { id: "c-tutor", pdf_document_id: null };

  assert.equal(isPdfLinkedConversation(pdfConv), true);
  assert.equal(isPdfLinkedConversation(tutorConv), false);
  assert.deepEqual(getConversationOpenTarget(pdfConv), {
    kind: "pdf",
    pdfId: "pdf-99",
    mode: "split",
  });
  assert.deepEqual(getConversationOpenTarget(tutorConv), {
    kind: "tutor",
    conversationId: "c-tutor",
  });

  // In-memory handoff state routes to /pdfs with pendingPdfOpen in split mode
  let state = createInitialWorkspaceState("/chat-history", { viewportWidth: 1440 });
  assert.equal(state.pendingPdfOpen, null);
  state = workspaceReducer(state, { type: "OPEN_PDF_WORKSPACE", pdfId: "pdf-99", mode: "split" });
  assert.equal(state.pathname, "/pdfs");
  assert.equal(state.activeMode, "pdfs");
  assert.deepEqual(state.pendingPdfOpen, { pdfId: "pdf-99", mode: "split" });

  state = workspaceReducer(state, { type: "SET_PENDING_PDF_OPEN", pending: null });
  assert.equal(state.pendingPdfOpen, null);

  // Confirm pendingPdfOpen is never written to workspace layout localStorage
  const store = new Map<string, string>();
  saveWorkspaceLayout(
    {
      leftCollapsed: false,
      leftWidth: 264,
      rightCollapsed: true,
      rightWidth: 320,
      activeRightTab: "temp-chat",
      codingDrawerOpen: false,
      codingDrawerHeight: 320,
      codingDrawerMaximized: false,
    },
    { setItem: (k, v) => { store.set(k, v); } },
  );
  const raw = store.get(WORKSPACE_LAYOUT_STORAGE_KEY) ?? "";
  assert.equal(raw.includes("pendingPdfOpen"), false);
  assert.equal(raw.includes("pdf-99"), false);
});

test("STT helpers build WebSocket URL, merge editable transcripts, downsample PCM16, and format mic errors", async () => {
  const {
    buildSttWebSocketUrl,
    downsampleToPcm16,
    formatMicrophoneError,
    mergeDictatedTranscript,
  } = await import("./sttHelpers.ts");

  // 1. WebSocket URL mapping
  assert.equal(buildSttWebSocketUrl("http://127.0.0.1:8000"), "ws://127.0.0.1:8000/api/stt/stream");
  assert.equal(buildSttWebSocketUrl("http://localhost:8000/"), "ws://localhost:8000/api/stt/stream");
  assert.equal(buildSttWebSocketUrl("https://study.local:8443/"), "wss://study.local:8443/api/stt/stream");
  assert.equal(buildSttWebSocketUrl("ws://127.0.0.1:8000"), "ws://127.0.0.1:8000/api/stt/stream");

  // 2. Transcript merge preserving prefix, whitespace, newlines, and partials
  assert.equal(mergeDictatedTranscript("", ""), "");
  assert.equal(mergeDictatedTranscript("Explain loops", ""), "Explain loops");
  assert.equal(mergeDictatedTranscript("", "  how do pointers work  "), "how do pointers work");
  assert.equal(mergeDictatedTranscript("Explain", "recursion"), "Explain recursion");
  assert.equal(mergeDictatedTranscript("Explain ", "recursion"), "Explain recursion");
  assert.equal(mergeDictatedTranscript("Line 1\n", "Line 2"), "Line 1\nLine 2");
  assert.equal(mergeDictatedTranscript("First sentence.", "   "), "First sentence.");

  // 3. Downsample Float32 -> 16kHz Int16 PCM
  assert.deepEqual(downsampleToPcm16(new Float32Array(0), 48000), new Int16Array(0));

  const passthrough = downsampleToPcm16(new Float32Array([0, 0.5, -0.5, 1.5, -1.5]), 16000, 16000);
  assert.equal(passthrough.length, 5);
  assert.equal(passthrough[0], 0);
  assert.equal(passthrough[3], 32767);
  assert.equal(passthrough[4], -32768);

  // 48kHz -> 16kHz (3:1 downsampling: 480 samples -> 160 samples)
  const input48k = new Float32Array(480);
  for (let i = 0; i < input48k.length; i++) {
    input48k[i] = 0.25;
  }
  const down48k = downsampleToPcm16(input48k, 48000, 16000);
  assert.equal(down48k.length, 160);
  assert.ok(Math.abs(down48k[0] - Math.round(0.25 * 32767)) <= 1);

  // 44.1kHz -> 16kHz
  const input44k = new Float32Array(441);
  input44k.fill(-0.5);
  const down44k = downsampleToPcm16(input44k, 44100, 16000);
  assert.equal(down44k.length, 160);
  assert.ok(Math.abs(down44k[0] - Math.round(-0.5 * 32768)) <= 1);

  // 4. Mic error formatting
  assert.ok(formatMicrophoneError({ name: "NotAllowedError" }).includes("permission denied"));
  assert.ok(formatMicrophoneError({ name: "NotFoundError" }).includes("No microphone"));
  assert.ok(formatMicrophoneError({ name: "NotReadableError" }).includes("in use"));
});

test("normalizeLatexDelimiters converts math delimiters while preserving code, links, and indexing", async () => {
  const { normalizeLatexDelimiters } = await import("./markdownHelpers.ts");

  // 1. Escaped display \[ ... \] (single-line and multi-line) -> $$ ... $$
  assert.equal(normalizeLatexDelimiters(String.raw`\[x^2 + y^2 = z^2\]`), "$$x^2 + y^2 = z^2$$");
  assert.equal(
    normalizeLatexDelimiters("\\[\na = \\frac{1}{2} \\\\\nb = 2\n\\]"),
    "$$\na = \\frac{1}{2} \\\\\nb = 2\n$$",
  );

  // 2. Escaped inline \( ... \) -> $ ... $
  assert.equal(
    normalizeLatexDelimiters(String.raw`The value is \(a \times b\) here.`),
    "The value is $a \\times b$ here.",
  );

  // 3. Raw bracketed LaTeX math with explicit LaTeX commands
  assert.equal(
    normalizeLatexDelimiters(String.raw`[a \times b \approx \frac{c}{d}]`),
    "$$a \\times b \\approx \\frac{c}{d}$$",
  );
  assert.equal(
    normalizeLatexDelimiters(String.raw`Compute [\sqrt{x} + \sum_{i=1}^n i \cdot 2 \leq \infty \pm 1] inline.`),
    "Compute $\\sqrt{x} + \\sum_{i=1}^n i \\cdot 2 \\leq \\infty \\pm 1$ inline.",
  );
  assert.equal(
    normalizeLatexDelimiters(String.raw`Check [a \geq b \neq c] now.`),
    "Check $a \\geq b \\neq c$ now.",
  );

  // 4. Untouched fenced code blocks (``` and ~~~) and inline code
  const fenced = [
    "```python",
    String.raw`expr = "\[a \times b\] and \(c + d\) and [x \frac{1}{2}]"`,
    "arr[i] = grid[r][c]",
    "```",
    "~~~cpp",
    String.raw`// \[keep me\] \(keep me\)`,
    "~~~",
    "Inline `\\[x \\times y\\]` and ``\\(a + b\\)`` stay literal.",
  ].join("\n");
  assert.equal(normalizeLatexDelimiters(fenced), fenced);

  // 5. Untouched Markdown links, reference links, images, and array indexing
  const untouched = [
    "[Click here](https://example.com/a\\timesb)",
    "[Ref link][ref-id]",
    "![Alt text](image.png)",
    "Use arr[i] and matrix[row][col] and items[0].",
    "Plain brackets [note without math] stay unchanged.",
  ].join("\n");
  assert.equal(normalizeLatexDelimiters(untouched), untouched);
});

test("Upgraded Assessments helpers, Grand Quiz / adaptive difficulty client, partial logic banner, and pendingAssessmentPrefill", async () => {
  const {
    canStartAssessmentLauncher,
    formatAdaptiveTierBadge,
    formatDifficultyLabel,
    formatLanguageFullLabel,
    formatPartialLogicBanner,
    groupTopicsByStage,
    resolveAssessmentPrefill,
  } = await import("./assessmentHelpers.ts");
  const { fetchCurriculumFilterOptions, fetchRecommendedDifficulty } = await import("./api/client.ts");
  const { createInitialWorkspaceState, workspaceReducer } = await import("./workspaceState.ts");

  assert.equal(formatLanguageFullLabel("python"), "Python 3.12");
  assert.equal(formatLanguageFullLabel("cpp"), "C++20");
  assert.equal(formatLanguageFullLabel("java"), "Java 25");

  assert.equal(formatDifficultyLabel("beginner"), "Beginner");
  assert.equal(formatDifficultyLabel("intermediate"), "Intermediate");
  assert.equal(formatDifficultyLabel("advanced"), "Advanced");
  assert.equal(formatAdaptiveTierBadge("intermediate"), "Next: Intermediate");

  // Launcher start gating across Topic/Subtopic vs Grand Language Quiz
  assert.equal(
    canStartAssessmentLauncher({
      scope: "curriculum",
      language: "python",
      selectedTopicSlug: "",
      topicText: "",
      isCreating: false,
    }),
    false,
  );
  assert.equal(
    canStartAssessmentLauncher({
      scope: "curriculum",
      language: "python",
      selectedTopicSlug: "python-loops",
      topicText: "",
      isCreating: false,
    }),
    true,
  );
  assert.equal(
    canStartAssessmentLauncher({
      scope: "language_grand",
      language: "java",
      selectedTopicSlug: "",
      topicText: "",
      isCreating: false,
    }),
    true,
  );
  assert.equal(
    canStartAssessmentLauncher({
      scope: "language_grand",
      language: "java",
      selectedTopicSlug: "",
      topicText: "",
      isCreating: true,
    }),
    false,
  );

  // Stage grouping & search across topic and subtopic titles
  const grouped = groupTopicsByStage(
    [
      {
        slug: "python-variables-and-types",
        title: "Variables and Types",
        language_slug: "python",
        stage: "foundations",
        subtopics: [{ slug: "python-primitives", title: "Primitive Types", mcq_weight: 30, coding_weight: 40 }],
      },
      {
        slug: "python-graphs",
        title: "Graphs & Traversal",
        language_slug: "python",
        stage: "dsa",
        subtopics: [{ slug: "python-bfs", title: "Breadth-First Search", mcq_weight: 30, coding_weight: 40 }],
      },
      {
        slug: "cpp-pointers",
        title: "Pointers",
        language_slug: "cpp",
        stage: "core",
        subtopics: [],
      },
    ],
    "python",
    "breadth-first",
  );
  assert.equal(grouped.length, 1);
  assert.equal(grouped[0].stage, "dsa");
  assert.equal(grouped[0].topics[0].slug, "python-graphs");

  // Partial logic credit callout formatter
  const banner = formatPartialLogicBanner({
    partial_credit_percent: 65,
    syntax_deduction_percent: 20,
    logic_score_percent: 90,
    error_severity: "minor_syntax",
    feedback: "Loop logic is correct; add the missing semicolon on line 5.",
  });
  assert.equal(banner.title, "Partial Logic Credit (65% — Syntax Penalty Applied)");
  assert.equal(banner.penaltyLabel, "Minor syntax error · -20% syntax penalty");
  assert.match(banner.reminder, /re-run for full credit/i);

  // React-memory-only pendingAssessmentPrefill state transitions & consumption helper
  const initState = createInitialWorkspaceState("/");
  assert.equal(initState.pendingAssessmentPrefill, null);
  const openedState = workspaceReducer(initState, {
    type: "OPEN_ASSESSMENT_PREFILL",
    prefill: {
      languageSlug: "cpp",
      topicSlug: "cpp-pointers",
      subtopicSlug: "cpp-pointer-basics",
      mode: "practical",
      scope: "subtopic",
    },
  });
  assert.equal(openedState.pathname, "/assessments");
  assert.deepEqual(openedState.pendingAssessmentPrefill, {
    languageSlug: "cpp",
    topicSlug: "cpp-pointers",
    subtopicSlug: "cpp-pointer-basics",
    mode: "practical",
    scope: "subtopic",
  });
  const prefillView = resolveAssessmentPrefill(openedState.pendingAssessmentPrefill!);
  assert.equal(prefillView.language, "cpp");
  assert.equal(prefillView.scope, "curriculum");
  assert.equal(prefillView.topicSlug, "cpp-pointers");
  assert.equal(prefillView.subtopicSlug, "cpp-pointer-basics");
  assert.equal(prefillView.mode, "practical");

  const grandPrefillView = resolveAssessmentPrefill({
    languageSlug: "java",
    scope: "language_grand",
    mode: "practical",
  });
  assert.equal(grandPrefillView.scope, "language_grand");
  assert.equal(grandPrefillView.mode, "mcq");

  const clearedState = workspaceReducer(openedState, {
    type: "SET_PENDING_ASSESSMENT_PREFILL",
    pending: null,
  });
  assert.equal(clearedState.pendingAssessmentPrefill, null);

  // Client fetchers for recommended difficulty and curriculum filter options
  let calledUrl = "";
  const mockFetch = (async (url: string | URL | Request) => {
    calledUrl = String(url);
    if (calledUrl.includes("/api/assessments/recommended-difficulty")) {
      return new Response(
        JSON.stringify({
          language_slug: "python",
          mode: "mcq",
          scope: "subtopic",
          topic_slug: "python-loops",
          subtopic_slug: "python-for-loops",
          recommended_difficulty: "intermediate",
          reason: "Adaptive intermediate tier recommended.",
        }),
        { status: 200 },
      );
    }
    return new Response(
      JSON.stringify({
        languages: [{ slug: "python", name: "Python 3.12" }],
        topics: [],
      }),
      { status: 200 },
    );
  }) as typeof fetch;

  const rec = await fetchRecommendedDifficulty(
    {
      language_slug: "python",
      mode: "mcq",
      scope: "subtopic",
      topic_slug: "python-loops",
      subtopic_slug: "python-for-loops",
    },
    "http://127.0.0.1:8000",
    mockFetch,
  );
  assert.match(calledUrl, /\/api\/assessments\/recommended-difficulty\?/);
  assert.match(calledUrl, /subtopic_slug=python-for-loops/);
  assert.equal(rec.recommended_difficulty, "intermediate");

  const opts = await fetchCurriculumFilterOptions("http://127.0.0.1:8000", mockFetch);
  assert.equal(calledUrl, "http://127.0.0.1:8000/api/curriculum/filter-options");
  assert.equal(opts.languages[0].slug, "python");
});

test("Prerequisite check/resolve clients, Chat History cascading filters, curriculum pills, and pendingTutorTopic", async () => {
  const {
    checkTutorPrerequisites,
    listConversations,
    resolveTutorPrerequisites,
    streamTutorMessage,
  } = await import("./api/client.ts");
  const {
    buildConversationCurriculumPills,
    filterSubtopicsForTopic,
    filterTopicsForLanguage,
    hasActiveChatHistoryFilters,
  } = await import("./chatHistoryHelpers.ts");
  const { buildTutorPrefillPrompt } = await import("./tutorState.ts");
  const { createInitialWorkspaceState, workspaceReducer } = await import("./workspaceState.ts");

  // 1. Cascading Language -> Topic -> Subtopic filters & curriculum pills
  const sampleTopics = [
    {
      slug: "python-loops",
      title: "Loops & Iteration (Python)",
      language_slug: "python" as const,
      stage: "foundations",
      subtopics: [
        { slug: "py-for-loops-range", title: "for Loops & range()", mcq_weight: 30, coding_weight: 40 },
      ],
    },
    {
      slug: "cpp-pointers",
      title: "Pointers & References (C++)",
      language_slug: "cpp" as const,
      stage: "core",
      subtopics: [
        { slug: "cpp-raw-pointers", title: "Raw Pointers", mcq_weight: 30, coding_weight: 40 },
      ],
    },
  ];
  assert.equal(filterTopicsForLanguage(sampleTopics, "").length, 2);
  assert.equal(filterTopicsForLanguage(sampleTopics, "python").length, 1);
  assert.equal(filterSubtopicsForTopic(sampleTopics, "python-loops").length, 1);
  assert.equal(filterSubtopicsForTopic(sampleTopics, "").length, 0);

  assert.equal(
    hasActiveChatHistoryFilters({ q: "", languageSlug: "", topicSlug: "", subtopicSlug: "" }),
    false,
  );
  assert.equal(
    hasActiveChatHistoryFilters({ q: "", languageSlug: "python", topicSlug: "", subtopicSlug: "" }),
    true,
  );

  const pills = buildConversationCurriculumPills({
    id: "c1",
    topic_id: "t1",
    topic_slug: "python-loops",
    topic_title: "Loops & Iteration (Python)",
    subtopic_id: "s1",
    subtopic_slug: "py-for-loops-range",
    subtopic_title: "for Loops & range()",
    language_slug: "python",
    title: "Python Loops Chat",
    created_at: "2026-12-14T00:00:00Z",
    updated_at: "2026-12-14T00:00:00Z",
  });
  assert.deepEqual(pills, ["Python 3.12", "Loops & Iteration (Python)", "for Loops & range()"]);

  // 2. React-memory-only pendingTutorTopic handoff
  const initState = createInitialWorkspaceState("/analytics");
  assert.equal(initState.pendingTutorTopic, null);
  const openedTutor = workspaceReducer(initState, {
    type: "OPEN_TUTOR_TOPIC",
    topic: {
      languageSlug: "java",
      topicTitle: "OOP & Inheritance (Java)",
      subtopicTitle: "Interfaces & Abstract Classes",
    },
  });
  assert.equal(openedTutor.pathname, "/");
  assert.equal(openedTutor.selectedLanguage, "java");
  assert.equal(openedTutor.selectedConversationId, null);
  assert.equal(
    buildTutorPrefillPrompt(openedTutor.pendingTutorTopic!),
    "Teach me Interfaces & Abstract Classes (OOP & Inheritance (Java)) in Java 25",
  );
  const clearedTutor = workspaceReducer(openedTutor, {
    type: "SET_PENDING_TUTOR_TOPIC",
    pending: null,
  });
  assert.equal(clearedTutor.pendingTutorTopic, null);

  // 3. Prerequisite API client functions, subtopic_slug listConversations, and streamTutorMessage instruction
  const calls: { url: string; body: Record<string, unknown> | null }[] = [];
  const mockFetch = (async (url: string | URL | Request, init?: RequestInit) => {
    const u = String(url);
    const body = init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : null;
    calls.push({ url: u, body });

    if (u.endsWith("/api/tutor/check-prerequisites")) {
      return new Response(
        JSON.stringify({
          should_prompt: true,
          target_topic: {
            slug: "python-functions",
            title: "Functions & Recursion (Python)",
            language_slug: "python",
            stage: "core",
          },
          missing_prerequisites: [
            { slug: "python-loops", title: "Loops & Iteration (Python)", mastery_percent: 0, required_type: "mandatory" },
          ],
          satisfied_via_cross_language: [],
        }),
        { status: 200 },
      );
    }
    if (u.endsWith("/api/tutor/resolve-prerequisites")) {
      return new Response(
        JSON.stringify({
          conversation_id: "conv-1",
          target_topic_slug: "python-functions",
          action: "teach_brief",
          resolved_prerequisites: ["python-loops"],
          updated_topic_mastery: [],
          prompt_instruction: "Give a brief refresher on Loops first.",
        }),
        { status: 200 },
      );
    }
    if (u.includes("/api/tutor/conversations?")) {
      return new Response(JSON.stringify([]), { status: 200 });
    }
    const stream = new ReadableStream({
      start(controller) {
        controller.enqueue(new TextEncoder().encode('data: {"type":"done","message_id":"m1"}\n\n'));
        controller.close();
      },
    });
    return new Response(stream, { status: 200, headers: { "Content-Type": "text/event-stream" } });
  }) as typeof fetch;

  const checkRes = await checkTutorPrerequisites(
    { message: "Teach me Python recursion", language_slug: "python" },
    "http://127.0.0.1:8000",
    mockFetch,
  );
  assert.equal(checkRes.should_prompt, true);
  assert.equal(checkRes.missing_prerequisites[0].slug, "python-loops");

  const resolveRes = await resolveTutorPrerequisites(
    {
      conversation_id: "conv-1",
      target_topic_slug: "python-functions",
      prerequisite_topic_slugs: ["python-loops"],
      action: "teach_brief",
    },
    "http://127.0.0.1:8000",
    mockFetch,
  );
  assert.equal(resolveRes.prompt_instruction, "Give a brief refresher on Loops first.");

  await listConversations(
    { language_slug: "python", topic_slug: "python-loops", subtopic_slug: "py-for-loops-range" },
    "http://127.0.0.1:8000",
    mockFetch,
  );
  assert.match(calls[2].url, /subtopic_slug=py-for-loops-range/);

  await streamTutorMessage(
    "http://127.0.0.1:8000",
    "conv-1",
    "Teach me Python recursion",
    { onToken: () => {}, onDone: () => {}, onError: () => {} },
    undefined,
    mockFetch,
    resolveRes.prompt_instruction,
  );
  assert.equal(calls[3].body?.prerequisite_instruction, "Give a brief refresher on Loops first.");
});

test("CircularProgressRing helpers, roadmap clients, tier indicators, and Analytics handoffs", async () => {
  const {
    buildGrandQuizHandoff,
    buildSubtopicCodeHandoff,
    buildSubtopicQuizHandoff,
    buildSubtopicStudyHandoff,
    buildTopicPercentMap,
    clampRingPercent,
    computeOverallSubtopicTotals,
    countStartedSubtopics,
    formatRingPercentLabel,
    formatRoadmapStageTitle,
    formatSubtopicTierIndicators,
    formatTheorySourceTag,
    getLanguageAccentColor,
    getSubtopicRingColor,
    isPrerequisiteTopicMet,
    toggleTopicExpansion,
  } = await import("./analyticsHelpers.ts");
  const { fetchCurriculumRoadmap, fetchLanguageRoadmap } = await import("./api/client.ts");
  const { createInitialWorkspaceState, workspaceReducer } = await import("./workspaceState.ts");

  // 1. Clamping & color helpers
  assert.equal(clampRingPercent(-12), 0);
  assert.equal(clampRingPercent(47.5), 47.5);
  assert.equal(clampRingPercent(145), 100);
  assert.equal(clampRingPercent(Number.NaN), 0);

  assert.equal(formatRingPercentLabel(0), "0%");
  assert.equal(formatRingPercentLabel(47.5), "47.5%");
  assert.equal(formatRingPercentLabel(100), "100%");

  assert.equal(getLanguageAccentColor("python"), "#3b82f6");
  assert.equal(getLanguageAccentColor("cpp"), "#6366f1");
  assert.equal(getLanguageAccentColor("java"), "#f97316");
  assert.equal(getLanguageAccentColor("overall"), "#10b981");

  assert.match(getSubtopicRingColor(0, "python"), /var\(--ring-muted/);
  assert.equal(getSubtopicRingColor(24, "python"), "#f59e0b");
  assert.equal(getSubtopicRingColor(65, "java"), "#f97316");
  assert.equal(getSubtopicRingColor(80, "cpp"), "#10b981");

  // 2. Stage titles, theory tags, E/M/H tier indicators, and topic expansion/prereqs
  assert.equal(formatRoadmapStageTitle("foundations"), "Foundations");
  assert.equal(formatRoadmapStageTitle("dsa"), "Data Structures & Algorithms");
  assert.equal(formatTheorySourceTag("self_declared"), "self-declared");
  assert.equal(formatTheorySourceTag("chat_studied"), null);

  const subWithCode = {
    id: "s1",
    slug: "py-for-loops-range",
    title: "for Loops & range()",
    mcq_weight: 30,
    coding_weight: 40,
    total_percent: 47.5,
    theory_score: 30,
    theory_max: 30,
    theory_source: "chat_studied" as const,
    mcq_score: 7.5,
    coding_score: 10,
    mcq_ratios: { beginner: 1.0, intermediate: 0.4, advanced: 0.0 },
    coding_ratios: { beginner: 1.0, intermediate: 0.0, advanced: 0.0 },
    next_mcq_difficulty: "intermediate" as const,
    next_coding_difficulty: "intermediate" as const,
    chat_turns_count: 3,
    mcq_attempts_count: 2,
    coding_attempts_count: 1,
    last_activity_at: null,
  };
  const tiers = formatSubtopicTierIndicators(subWithCode);
  assert.deepEqual(
    tiers.map((t) => [t.key, t.done, t.partial]),
    [
      ["E", true, false],
      ["M", false, true],
      ["H", false, false],
    ],
  );
  assert.equal(countStartedSubtopics([subWithCode, { ...subWithCode, id: "s2", total_percent: 0, chat_turns_count: 0, mcq_attempts_count: 0, coding_attempts_count: 0 }]), 1);

  let expanded: Record<string, boolean> = {};
  expanded = toggleTopicExpansion(expanded, "python-loops");
  assert.equal(expanded["python-loops"], true);
  expanded = toggleTopicExpansion(expanded, "python-loops");
  assert.equal(expanded["python-loops"], false);

  // 3. Roadmap API clients & handoff builders
  const urls: string[] = [];
  const mockFetch = (async (url: string | URL | Request) => {
    const u = String(url);
    urls.push(u);
    if (u.endsWith("/api/analytics/roadmap")) {
      return new Response(
        JSON.stringify({
          overall_mastery_percent: 12.5,
          theory_avg: 5.0,
          assessment_avg: 7.5,
          languages: [
            {
              language_slug: "python",
              language_name: "Python 3.12",
              mastery_percent: 25.0,
              topics_total: 12,
              subtopics_total: 53,
              subtopics_mastered: 3,
              subtopics_in_progress: 4,
              theory_avg: 10.0,
              assessment_avg: 15.0,
            },
          ],
          in_progress_topics: [],
          unresolved_mistakes: [],
        }),
        { status: 200 },
      );
    }
    return new Response(
      JSON.stringify({
        language_slug: "python",
        language_name: "Python 3.12",
        mastery_percent: 25.0,
        subtopics_mastered: 3,
        subtopics_total: 53,
        theory_avg: 10.0,
        assessment_avg: 15.0,
        next_mcq_difficulty: "intermediate",
        next_coding_difficulty: "beginner",
        stages: [
          {
            stage: "foundations",
            topics: [
              {
                id: "t1",
                slug: "python-variables-and-types",
                title: "Variables & Data Types (Python)",
                stage: "foundations",
                difficulty_level: "beginner",
                topic_percent: 30,
                subtopics_mastered: 1,
                subtopics_total: 2,
                next_mcq_difficulty: "beginner",
                next_coding_difficulty: "beginner",
                prerequisites: [],
                subtopics: [],
              },
            ],
          },
        ],
      }),
      { status: 200 },
    );
  }) as typeof fetch;

  const roadmap = await fetchCurriculumRoadmap("http://127.0.0.1:8000", mockFetch);
  assert.equal(urls[0], "http://127.0.0.1:8000/api/analytics/roadmap");
  assert.deepEqual(computeOverallSubtopicTotals(roadmap), { mastered: 3, total: 53, started: 7 });

  const langRoadmap = await fetchLanguageRoadmap("http://127.0.0.1:8000", "python", mockFetch);
  assert.equal(urls[1], "http://127.0.0.1:8000/api/analytics/roadmap/python");
  const topicMap = buildTopicPercentMap(langRoadmap);
  assert.equal(isPrerequisiteTopicMet("python-variables-and-types", topicMap), true);
  assert.equal(isPrerequisiteTopicMet("python-loops", topicMap), false);

  // 4. Study / Quiz / Code / Grand Quiz in-memory handoffs
  const study = buildSubtopicStudyHandoff("python", "Loops", "for Loops");
  const quiz = buildSubtopicQuizHandoff("python", "python-loops", "py-for-loops-range", "for Loops");
  const code = buildSubtopicCodeHandoff("cpp", "cpp-loops", "cpp-for-loops", "for Loops (C++)");
  const grand = buildGrandQuizHandoff("java");

  let ws = createInitialWorkspaceState("/analytics");
  ws = workspaceReducer(ws, { type: "OPEN_TUTOR_TOPIC", topic: study });
  assert.equal(ws.pathname, "/");
  assert.equal(ws.pendingTutorTopic?.subtopicTitle, "for Loops");

  ws = workspaceReducer(ws, { type: "OPEN_ASSESSMENT_PREFILL", prefill: quiz });
  assert.equal(ws.pathname, "/assessments");
  assert.equal(ws.pendingAssessmentPrefill?.scope, "subtopic");
  assert.equal(ws.pendingAssessmentPrefill?.mode, "mcq");

  ws = workspaceReducer(ws, { type: "OPEN_ASSESSMENT_PREFILL", prefill: code });
  assert.equal(ws.pendingAssessmentPrefill?.mode, "practical");
  assert.equal(ws.pendingAssessmentPrefill?.languageSlug, "cpp");

  ws = workspaceReducer(ws, { type: "OPEN_ASSESSMENT_PREFILL", prefill: grand });
  assert.equal(ws.pendingAssessmentPrefill?.scope, "language_grand");
  assert.equal(ws.pendingAssessmentPrefill?.languageSlug, "java");
});

test("Prompt 2: Unified Chat History filters, multi-tag pills, Assessments launcher, Analytics labels, and 16k Tutor code paste", async () => {
  const {
    ASSESSMENT_CREATE_TIMEOUT_MS,
    ApiError,
    createAssessmentSession,
    listConversations,
  } = await import("./api/client.ts");
  const {
    buildCustomTopicOptionValue,
    countGroupedTopics,
    DEFAULT_GRAND_QUIZ_COUNT,
    extractCustomTopicFromValue,
    formatCustomTopicOptionLabel,
    GRAND_QUIZ_LENGTH_OPTIONS,
    groupTopicsByStage,
    isCustomTopicOptionValue,
  } = await import("./assessmentHelpers.ts");
  const {
    ALL_LANGUAGES_CONCEPT_PREFIX,
    ALL_LANGUAGES_GENERAL_PREFIX,
    buildConversationCurriculumPills,
    hasActiveChatHistoryFilters,
    parseChatHistoryTopicSelection,
  } = await import("./chatHistoryHelpers.ts");
  const { formatRecurringPatternLabel } = await import("./analyticsHelpers.ts");
  const {
    formatTutorMessageWithCode,
    MAX_TUTOR_MESSAGE_CHARS,
    resolveTutorLanguageSlug,
    shouldShowTutorCharCounter,
    validateMessageInput,
  } = await import("./tutorState.ts");

  // 1. Unified cross-language Chat History filters & multi-tag pills
  assert.deepEqual(
    parseChatHistoryTopicSelection("", `${ALL_LANGUAGES_CONCEPT_PREFIX}loops`),
    { conceptSlug: "loops" },
  );
  assert.deepEqual(
    parseChatHistoryTopicSelection("", `${ALL_LANGUAGES_GENERAL_PREFIX}Lab & Assignment`),
    { generalCategory: "Lab & Assignment" },
  );
  assert.deepEqual(parseChatHistoryTopicSelection("cpp", "cpp-loops"), {
    topicSlug: "cpp-loops",
  });
  assert.equal(
    hasActiveChatHistoryFilters({
      q: "",
      languageSlug: "",
      topicSlug: "",
      subtopicSlug: "",
      conceptSlug: "loops",
    }),
    true,
  );
  assert.equal(
    hasActiveChatHistoryFilters({
      q: "",
      languageSlug: "",
      topicSlug: "",
      subtopicSlug: "",
      generalCategory: "Debugging & Code Review",
    }),
    true,
  );

  const multiTagPills = buildConversationCurriculumPills({
    id: "conv-multi",
    topic_id: "t-cpp-dsa",
    topic_slug: "cpp-dsa-core",
    topic_title: "Data Structures Core",
    subtopic_id: "s-linked-lists",
    subtopic_slug: "cpp-linked-lists",
    subtopic_title: "Linked Lists",
    language_slug: "cpp",
    general_category: "Lab & Assignment",
    tags: [
      {
        id: "tag-1",
        language_slug: "cpp",
        topic_id: "t-cpp-dsa",
        topic_slug: "cpp-dsa-core",
        topic_title: "Data Structures Core",
        subtopic_id: "s-stacks",
        subtopic_slug: "cpp-stacks",
        subtopic_title: "Stacks",
        concept_id: null,
        concept_slug: "dsa-core",
        confidence: 0.95,
        source: "auto",
      },
    ],
    title: "Data structures in C++",
    created_at: "2026-12-14T00:00:00Z",
    updated_at: "2026-12-14T00:00:00Z",
  });
  assert.deepEqual(multiTagPills, [
    "C++20",
    "Data Structures Core",
    "Linked Lists",
    "Stacks",
    "Lab & Assignment",
  ]);

  let requestedUrl = "";
  const mockConvFetch = (async (url: string | URL | Request) => {
    requestedUrl = String(url);
    return new Response(JSON.stringify([]), { status: 200 });
  }) as typeof fetch;

  await listConversations(
    { conceptSlug: "loops", limit: 100 },
    "http://127.0.0.1:8000",
    mockConvFetch,
  );
  assert.equal(
    requestedUrl,
    "http://127.0.0.1:8000/api/tutor/conversations?concept_slug=loops&limit=100",
  );

  await listConversations(
    { generalCategory: "Lab & Assignment", limit: 100 },
    "http://127.0.0.1:8000",
    mockConvFetch,
  );
  assert.equal(
    requestedUrl,
    "http://127.0.0.1:8000/api/tutor/conversations?general_category=Lab+%26+Assignment&limit=100",
  );

  // 2. Streamlined Assessments launcher helpers, Grand Quiz 8/12, and 240s timeout
  assert.deepEqual(GRAND_QUIZ_LENGTH_OPTIONS, [8, 12]);
  assert.equal(DEFAULT_GRAND_QUIZ_COUNT, 8);
  assert.equal(ASSESSMENT_CREATE_TIMEOUT_MS, 240_000);

  const customVal = buildCustomTopicOptionValue("  Dynamic Memory  ");
  assert.equal(isCustomTopicOptionValue(customVal), true);
  assert.equal(extractCustomTopicFromValue(customVal), "Dynamic Memory");
  assert.equal(formatCustomTopicOptionLabel("  Dynamic Memory  "), "Use 'Dynamic Memory' as custom topic");

  const groups = groupTopicsByStage(
    [
      {
        slug: "cpp-loops",
        title: "Loops & Iteration",
        language_slug: "cpp",
        stage: "foundations",
        subtopics: [],
      },
      {
        slug: "cpp-pointers",
        title: "Pointers & References",
        language_slug: "cpp",
        stage: "core",
        subtopics: [],
      },
    ],
    "cpp",
    "",
  );
  assert.equal(countGroupedTopics(groups), 2);

  // Verify createAssessmentSession aborts with request_timeout ApiError when timeoutMs is exceeded
  const slowFetch = ((_url: string | URL | Request, init?: RequestInit) =>
    new Promise<Response>((_resolve, reject) => {
      init?.signal?.addEventListener("abort", () => {
        reject(new DOMException("Aborted", "AbortError"));
      });
    })) as typeof fetch;

  await assert.rejects(
    () =>
      createAssessmentSession(
        {
          mode: "mcq",
          assessment_scope: "language_grand",
          language_slug: "cpp",
          difficulty_mode: "adaptive",
          question_count: 8,
          allow_ai_fallback: true,
        },
        "http://127.0.0.1:8000",
        slowFetch,
        15,
      ),
    (err: unknown) => err instanceof ApiError && err.status === 408 && err.errorCode === "request_timeout",
  );

  // 3. Analytics humanizer for recurring mistake labels
  assert.equal(formatRecurringPatternLabel("recurring_misconception"), "Recurring conceptual misconception");
  assert.equal(formatRecurringPatternLabel("syntax_error"), "Recurring syntax issue");
  assert.equal(formatRecurringPatternLabel("custom_boundary_check"), "Custom boundary check");
  assert.equal(
    formatRecurringPatternLabel("Forgetting semicolon after struct definition"),
    "Forgetting semicolon after struct definition",
  );

  // 4. 16,000-char Tutor validation, language sync, and + Paste Code formatting
  assert.equal(MAX_TUTOR_MESSAGE_CHARS, 16_000);
  assert.equal(validateMessageInput("a".repeat(16_000)), null);
  assert.ok(validateMessageInput("a".repeat(16_001)) !== null);
  assert.equal(shouldShowTutorCharCounter(4_000), false);
  assert.equal(shouldShowTutorCharCounter(4_001), true);
  assert.equal(resolveTutorLanguageSlug("cpp", "python"), "cpp");
  assert.equal(resolveTutorLanguageSlug("all", "java"), "java");
  assert.equal(
    formatTutorMessageWithCode("Why does this segfault?", "int* p = nullptr;\n*p = 5;", "cpp"),
    "Why does this segfault?\n\n```cpp\nint* p = nullptr;\n*p = 5;\n```",
  );
  assert.equal(
    formatTutorMessageWithCode("", "print('hi')", "python"),
    "```python\nprint('hi')\n```",
  );
});

test("Continue generating: SSE done_reason/truncated parsing, streamContinueTutorMessage, and in-place append", async () => {
  const { streamContinueTutorMessage, streamTutorMessage } = await import("./api/client.ts");
  const { appendContinuationChunk } = await import("./tutorState.ts");

  assert.equal(
    appendContinuationChunk("Loops repeat code", "in C++ cleanly."),
    "Loops repeat code in C++ cleanly.",
  );
  assert.equal(appendContinuationChunk("Hello", ", world!"), "Hello, world!");
  assert.equal(appendContinuationChunk("```cpp\nint x = 0;", "\nreturn 0;\n```"), "```cpp\nint x = 0;\nreturn 0;\n```");

  const encoder = new TextEncoder();
  let capturedUrl = "";
  let capturedBody = "";
  const mockSseFetch = (async (url: string | URL | Request, init?: RequestInit) => {
    capturedUrl = String(url);
    capturedBody = String(init?.body ?? "");
    const payload =
      'data: {"type":"token","text":"Part 1"}\n\n' +
      'data: {"type":"done","message_id":"m1","assistant_message_id":"m1","conversation_id":"c1","done_reason":"length","truncated":true,"max_output_tokens":1536}\n\n';
    return new Response(
      new ReadableStream({
        start(controller) {
          controller.enqueue(encoder.encode(payload));
          controller.close();
        },
      }),
      { status: 200, headers: { "Content-Type": "text/event-stream" } },
    );
  }) as typeof fetch;

  let doneMeta: Record<string, unknown> | null = null;
  await streamTutorMessage(
    "http://127.0.0.1:8000",
    "c1",
    "Explain pointers in detail",
    {
      onToken: () => {},
      onDone: (meta) => {
        doneMeta = meta as Record<string, unknown>;
      },
      onError: () => {},
    },
    undefined,
    mockSseFetch,
  );
  assert.equal(doneMeta?.done_reason, "length");
  assert.equal(doneMeta?.truncated, true);
  assert.equal(doneMeta?.assistant_message_id, "m1");

  let contText = "Part 1";
  let contMeta: Record<string, unknown> | null = null;
  const mockContFetch = (async (url: string | URL | Request, init?: RequestInit) => {
    capturedUrl = String(url);
    capturedBody = String(init?.body ?? "");
    const payload =
      'data: {"type":"token","text":"and Part 2."}\n\n' +
      'data: {"type":"done","message_id":"m1","assistant_message_id":"m1","conversation_id":"c1","done_reason":"stop","truncated":false,"max_output_tokens":2304}\n\n';
    return new Response(
      new ReadableStream({
        start(controller) {
          controller.enqueue(encoder.encode(payload));
          controller.close();
        },
      }),
      { status: 200, headers: { "Content-Type": "text/event-stream" } },
    );
  }) as typeof fetch;

  await streamContinueTutorMessage(
    "http://127.0.0.1:8000",
    "c1",
    "m1",
    {
      onToken: (t) => {
        contText = appendContinuationChunk(contText, t);
      },
      onDone: (meta) => {
        contMeta = meta as Record<string, unknown>;
      },
      onError: () => {},
    },
    undefined,
    mockContFetch,
  );
  assert.equal(capturedUrl, "http://127.0.0.1:8000/api/tutor/conversations/c1/messages/continue/stream");
  assert.equal(capturedBody, JSON.stringify({ message_id: "m1" }));
  assert.equal(contText, "Part 1 and Part 2.");
  assert.equal(contMeta?.truncated, false);
  assert.equal(contMeta?.done_reason, "stop");
});

test("Chat History chat_type filter, PDF+tag pills, and PDF library tag pills", async () => {
  const { listConversations } = await import("./api/client.ts");
  const { buildConversationCurriculumPills, hasActiveChatHistoryFilters } = await import(
    "./chatHistoryHelpers.ts"
  );
  const { buildPdfLibraryTagPills } = await import("./pdfHelpers.ts");

  assert.equal(
    hasActiveChatHistoryFilters({
      q: "",
      chatType: "all",
      languageSlug: "",
      topicSlug: "",
      subtopicSlug: "",
    }),
    false,
  );
  assert.equal(
    hasActiveChatHistoryFilters({
      q: "",
      chatType: "pdf",
      languageSlug: "",
      topicSlug: "",
      subtopicSlug: "",
    }),
    true,
  );

  let requestedUrl = "";
  const mockFetch = (async (url: string | URL | Request) => {
    requestedUrl = String(url);
    return new Response(JSON.stringify([]), { status: 200 });
  }) as typeof fetch;

  await listConversations(
    { chat_type: "pdf", language_slug: "cpp", conceptSlug: "concept-loops-and-iteration", limit: 100 },
    "http://127.0.0.1:8000",
    mockFetch,
  );
  assert.equal(
    requestedUrl,
    "http://127.0.0.1:8000/api/tutor/conversations?concept_slug=concept-loops-and-iteration&chat_type=pdf&language_slug=cpp&limit=100",
  );

  await listConversations({ chat_type: "all", limit: 50 }, "http://127.0.0.1:8000", mockFetch);
  assert.equal(requestedUrl, "http://127.0.0.1:8000/api/tutor/conversations?limit=50");

  const pdfConvPills = buildConversationCurriculumPills({
    id: "conv-pdf-1",
    topic_id: "t-cpp-loops",
    topic_slug: "cpp-loops",
    topic_title: "Loops & Iteration (C++)",
    subtopic_id: "s-for",
    subtopic_slug: "cpp-for-loops",
    subtopic_title: "For Loops",
    pdf_document_id: "pdf-1",
    language_slug: "cpp",
    tags: [
      {
        id: "tag-pdf-1",
        language_slug: "cpp",
        topic_id: "t-cpp-loops",
        topic_slug: "cpp-loops",
        topic_title: "Loops & Iteration (C++)",
        subtopic_id: "s-do-while",
        subtopic_slug: "cpp-do-while-loops",
        subtopic_title: "Do-While Loops",
        concept_id: null,
        concept_slug: "concept-loops-and-iteration",
        confidence: 0.9,
        source: "auto",
      },
    ],
    title: "C++ Loops Guide",
    created_at: "2026-12-14T00:00:00Z",
    updated_at: "2026-12-14T00:00:00Z",
  });
  assert.deepEqual(pdfConvPills, ["C++20", "Loops & Iteration (C++)", "For Loops", "Do-While Loops"]);

  const pdfCardPills = buildPdfLibraryTagPills({
    language_slug: "cpp",
    general_category: null,
    tags: [
      {
        id: "t1",
        language_slug: "cpp",
        topic_id: "t-cpp-loops",
        topic_slug: "cpp-loops",
        topic_title: "Loops & Iteration (C++)",
        subtopic_id: "s-for",
        subtopic_slug: "cpp-for-loops",
        subtopic_title: "For Loops",
        concept_id: null,
        concept_slug: null,
        confidence: 0.95,
        source: "auto",
      },
      {
        id: "t2",
        language_slug: "cpp",
        topic_id: "t-cpp-loops",
        topic_slug: "cpp-loops",
        topic_title: "Loops & Iteration (C++)",
        subtopic_id: "s-for",
        subtopic_slug: "cpp-for-loops",
        subtopic_title: "For Loops",
        concept_id: null,
        concept_slug: null,
        confidence: 0.85,
        source: "auto",
      },
      {
        id: "t3",
        language_slug: "cpp",
        topic_id: "t-cpp-loops",
        topic_slug: "cpp-loops",
        topic_title: "Loops & Iteration (C++)",
        subtopic_id: "s-while",
        subtopic_slug: "cpp-while-loops",
        subtopic_title: "While Loops",
        concept_id: null,
        concept_slug: null,
        confidence: 0.8,
        source: "auto",
      },
    ],
  });
  assert.deepEqual(pdfCardPills, [
    { label: "C++20", kind: "language" },
    { label: "For Loops", kind: "subtopic" },
    { label: "While Loops", kind: "subtopic" },
  ]);

  const offCurriculumPills = buildPdfLibraryTagPills({
    language_slug: null,
    general_category: "Databases & SQL",
    tags: [],
  });
  assert.deepEqual(offCurriculumPills, [{ label: "Databases & SQL", kind: "category" }]);
});

test("resolveTutorPrerequisites sends original_message and selects rewritten_prompt for teach actions only", async () => {
  const { resolveTutorPrerequisites } = await import("./api/client.ts");
  const { selectPrerequisiteResolvedMessage } = await import("./tutorState.ts");

  let capturedBody: Record<string, unknown> | null = null;
  const mockFetch = (async (_url: RequestInfo | URL, init?: RequestInit) => {
    capturedBody = JSON.parse(String(init?.body ?? "{}")) as Record<string, unknown>;
    return new Response(
      JSON.stringify({
        conversation_id: "conv-1",
        target_topic_slug: "cpp-dsa-core",
        action: capturedBody.action,
        resolved_prerequisites: ["cpp-stl"],
        updated_topic_mastery: [],
        prompt_instruction: "Teach STL first.",
        rewritten_prompt:
          "Before explaining Algorithms & Data Structures (C++), give me a brief crash refresher on Standard Template Library (C++ STL).",
        unstudied_prerequisites: ["Standard Template Library (C++ STL)"],
      }),
      { status: 200, headers: { "Content-Type": "application/json" } },
    );
  }) as typeof fetch;

  const briefResp = await resolveTutorPrerequisites(
    {
      conversation_id: "conv-1",
      target_topic_slug: "cpp-dsa-core",
      prerequisite_topic_slugs: ["cpp-stl"],
      action: "teach_brief",
      original_message: "Teach me data structures in C++",
    },
    "http://127.0.0.1:8000",
    mockFetch,
  );
  assert.equal(capturedBody?.original_message, "Teach me data structures in C++");
  assert.deepEqual(briefResp.unstudied_prerequisites, ["Standard Template Library (C++ STL)"]);

  const briefSel = selectPrerequisiteResolvedMessage(
    "teach_brief",
    "Teach me data structures in C++",
    briefResp,
  );
  assert.equal(briefSel.messageToSend, briefResp.rewritten_prompt);
  assert.equal(briefSel.prerequisiteInstruction, "Teach STL first.");

  const detailedSel = selectPrerequisiteResolvedMessage(
    "teach_detailed",
    "Teach me data structures in C++",
    {
      rewritten_prompt: "Teach STL in detail step-by-step with C++ code examples.",
      prompt_instruction: "Step-by-step STL plan.",
    },
  );
  assert.equal(
    detailedSel.messageToSend,
    "Teach STL in detail step-by-step with C++ code examples.",
  );
  assert.equal(detailedSel.prerequisiteInstruction, "Step-by-step STL plan.");

  const knowSel = selectPrerequisiteResolvedMessage(
    "already_know",
    "Teach me data structures in C++",
    { rewritten_prompt: "should-be-ignored", prompt_instruction: "should-be-ignored" },
  );
  assert.equal(knowSel.messageToSend, "Teach me data structures in C++");
  assert.equal(knowSel.prerequisiteInstruction, null);

  const skipSel = selectPrerequisiteResolvedMessage(
    "skip",
    "Teach me data structures in C++",
    { rewritten_prompt: null, prompt_instruction: null },
  );
  assert.equal(skipSel.messageToSend, "Teach me data structures in C++");
  assert.equal(skipSel.prerequisiteInstruction, null);
});

test("formatPartialTestCreditBanner renders only for compiled partial test passes without logic_review", async () => {
  const { formatPartialTestCreditBanner } = await import("./assessmentHelpers.ts");

  const partialBanner = formatPartialTestCreditBanner({
    id: "att-1",
    status: "failed",
    is_correct: false,
    visible_results: [],
    visible_passed: 1,
    visible_total: 2,
    hidden_passed: 1,
    hidden_total: 2,
    feedback_text: "Passed 1/2 visible and 1/2 hidden tests.",
    partial_credit_percent: 50,
    logic_review: null,
    learning_event_id: "ev-1",
    submitted_at: "2026-12-15T00:00:00Z",
  });
  assert.ok(partialBanner);
  assert.equal(partialBanner.title, "Partial Test Credit Recorded (50% of this tier)");
  assert.equal(partialBanner.badgeLabel, "2/4 tests passed");
  assert.match(partialBanner.message, /2\/4 tests/);

  // Suppressed when passed, 0%, or logic_review present
  assert.equal(
    formatPartialTestCreditBanner({
      id: "att-2",
      status: "passed",
      is_correct: true,
      visible_results: [],
      visible_passed: 2,
      visible_total: 2,
      hidden_passed: 2,
      hidden_total: 2,
      feedback_text: "All passed.",
      partial_credit_percent: 0,
      logic_review: null,
      learning_event_id: "ev-2",
      submitted_at: "2026-12-15T00:00:00Z",
    }),
    null,
  );
  assert.equal(
    formatPartialTestCreditBanner({
      id: "att-3",
      status: "failed",
      is_correct: false,
      visible_results: [],
      visible_passed: 1,
      visible_total: 2,
      hidden_passed: 0,
      hidden_total: 2,
      feedback_text: "Syntax error.",
      partial_credit_percent: 30,
      logic_review: {
        partial_credit_percent: 30,
        syntax_deduction_percent: 15,
        logic_score_percent: 45,
        error_severity: "minor_syntax",
        feedback: "Missing semicolon.",
      },
      learning_event_id: "ev-3",
      submitted_at: "2026-12-15T00:00:00Z",
    }),
    null,
  );
});

test("Chat History pills preserve multi-topic Turn 1 and Turn 2 tags with compact overflow badge", async () => {
  const { buildConversationCurriculumPills, formatChatHistoryPillsDisplay } = await import(
    "./chatHistoryHelpers.ts"
  );

  const pills = buildConversationCurriculumPills({
    id: "conv-multi-1",
    topic_id: "t-vars",
    topic_slug: "cpp-variables-and-types",
    topic_title: "Variables & Types (C++)",
    subtopic_id: "s-types",
    subtopic_slug: "cpp-fundamental-types-sizeof",
    subtopic_title: "Fundamental Types & sizeof",
    custom_topic_title: null,
    language_slug: "cpp",
    general_category: null,
    title: "C++: Variables & Types",
    confirmed_concept_slugs: [],
    suggested_concept_slugs: [],
    custom_concept_labels: [],
    tags: [
      {
        id: "tag-1",
        language_slug: "cpp",
        topic_id: "t-vars",
        topic_slug: "cpp-variables-and-types",
        topic_title: "Variables & Types (C++)",
        subtopic_id: "s-types",
        subtopic_slug: "cpp-fundamental-types-sizeof",
        subtopic_title: "Fundamental Types & sizeof",
        concept_id: null,
        concept_slug: null,
        confidence: 0.9,
        source: "auto",
      },
      {
        id: "tag-2",
        language_slug: "cpp",
        topic_id: "t-loops",
        topic_slug: "cpp-loops",
        topic_title: "Loops (C++)",
        subtopic_id: "s-for",
        subtopic_slug: "cpp-for-loops",
        subtopic_title: "for Loops",
        concept_id: null,
        concept_slug: null,
        confidence: 0.9,
        source: "auto",
      },
      {
        id: "tag-3",
        language_slug: "cpp",
        topic_id: "t-loops",
        topic_slug: "cpp-loops",
        topic_title: "Loops (C++)",
        subtopic_id: "s-while",
        subtopic_slug: "cpp-while-loops",
        subtopic_title: "while Loops",
        concept_id: null,
        concept_slug: null,
        confidence: 0.9,
        source: "auto",
      },
      {
        id: "tag-4",
        language_slug: "cpp",
        topic_id: "t-loops",
        topic_slug: "cpp-loops",
        topic_title: "Loops (C++)",
        subtopic_id: "s-dowhile",
        subtopic_slug: "cpp-do-while-loops",
        subtopic_title: "do-while Loops",
        concept_id: null,
        concept_slug: null,
        confidence: 0.9,
        source: "auto",
      },
    ],
    created_at: "2026-12-15T00:00:00Z",
    updated_at: "2026-12-15T00:00:00Z",
  });

  assert.deepEqual(pills, [
    "C++20",
    "Variables & Types (C++)",
    "Fundamental Types & sizeof",
    "Loops (C++)",
    "for Loops",
    "while Loops",
    "do-while Loops",
  ]);

  const display = formatChatHistoryPillsDisplay(pills, 6);
  assert.equal(display.visible.length, 6);
  assert.equal(display.overflowCount, 1);
  assert.deepEqual(display.hidden, ["do-while Loops"]);
});

test("BrandLogo helpers resolve sizes, animation classes, and decorative accessibility defaults", async () => {
  const { BRAND_LOGO_SIZE_PX, getBrandLogoA11yProps, getBrandLogoClasses } = await import(
    "./brandLogoHelpers.ts"
  );

  assert.deepEqual(BRAND_LOGO_SIZE_PX, {
    xs: 20,
    sm: 28,
    md: 40,
    lg: 56,
    xl: 72,
  });

  assert.equal(getBrandLogoClasses(), "brand-logo brand-logo--sm");
  assert.equal(
    getBrandLogoClasses({ size: "xl", animated: true, className: "hero-logo" }),
    "brand-logo brand-logo--xl brand-logo--animated hero-logo",
  );
  assert.equal(
    getBrandLogoClasses({ size: "md", animated: false }),
    "brand-logo brand-logo--md",
  );

  assert.deepEqual(getBrandLogoA11yProps(), { alt: "", "aria-hidden": "true" });
  assert.deepEqual(getBrandLogoA11yProps(true), { alt: "", "aria-hidden": "true" });
  assert.deepEqual(getBrandLogoA11yProps(false), { alt: "Study Buddy logo" });
});



test("Weakness Lab route, pure helpers, and typed client builders", async () => {
  const {
    resolveWeaknessLanguage,
    getWeaknessGapBadge,
    formatWeaknessSeverity,
    resolveWeaknessScopeFilters,
    getWeaknessEmptyStateCopy,
    hasCodingApplicableWeakness,
  } = await import("./weaknessHelpers.ts");
  const {
    buildWeaknessDiagnosisPath,
    fetchWeaknessDiagnosis,
    streamWeaknessExplanation,
    createWeaknessMcqPractice,
    createWeaknessCodingPractice,
  } = await import("./api/client.ts");

  assert.equal(matchRoute("/weakness-lab")?.mode, "weakness-lab");
  assert.equal(resolveWeaknessLanguage("cpp"), "cpp");
  assert.equal(resolveWeaknessLanguage("language-neutral"), "python");

  assert.equal(getWeaknessGapBadge("coding_gap").label, "Coding Gap");
  assert.equal(getWeaknessGapBadge("mcq_gap").label, "Quiz Misses");
  assert.equal(getWeaknessGapBadge("practice_gap").label, "Needs Practice");
  assert.equal(getWeaknessGapBadge("theory_gap").label, "Theory Needed");

  assert.equal(formatWeaknessSeverity(82.4).level, "high");
  assert.equal(formatWeaknessSeverity(55).level, "medium");
  assert.equal(formatWeaknessSeverity(20).level, "low");

  const emptyNoActivity = getWeaknessEmptyStateCopy("no_activity_yet", "cpp");
  assert.match(emptyNoActivity.title, /C\+\+20/);
  const emptyStrong = getWeaknessEmptyStateCopy("all_touched_topics_strong", "python");
  assert.match(emptyStrong.title, /Python 3\.12/);

  const sampleFilters = {
    topics: [
      {
        topic_id: "t1",
        topic_slug: "cpp-loops",
        topic_title: "Loops (C++)",
        touched_subtopic_count: 2,
        weak_subtopic_count: 1,
        subtopics: [
          {
            subtopic_id: "s1",
            subtopic_slug: "cpp-while-loops",
            subtopic_title: "while Loops",
            overall_mastery: 25,
            is_weak: true,
          },
          {
            subtopic_id: "s2",
            subtopic_slug: "cpp-for-loops",
            subtopic_title: "for Loops",
            overall_mastery: 85,
            is_weak: false,
          },
        ],
      },
    ],
  };

  const topicSel = resolveWeaknessScopeFilters(sampleFilters, "topic", null, null);
  assert.equal(topicSel.topicSlug, "cpp-loops");
  assert.equal(topicSel.subtopicSlug, null);

  const subSel = resolveWeaknessScopeFilters(sampleFilters, "subtopic", null, "cpp-for-loops");
  assert.equal(subSel.topicSlug, "cpp-loops");
  assert.equal(subSel.subtopicSlug, "cpp-for-loops");

  assert.equal(
    hasCodingApplicableWeakness([
      {
        subtopic_id: "s1",
        subtopic_slug: "x",
        subtopic_title: "X",
        topic_id: "t1",
        topic_slug: "t",
        topic_title: "T",
        overall_mastery: 20,
        theory_score: 10,
        mcq_score: 0,
        coding_score: 0,
        coding_applicable: true,
        gap_types: ["coding_gap"],
        severity_score: 80,
        evidence_notes: [],
        recommended_difficulty: "beginner",
      },
    ]),
    true,
  );
  assert.equal(hasCodingApplicableWeakness([]), false);

  assert.equal(
    buildWeaknessDiagnosisPath({
      language_slug: "cpp",
      scope: "subtopic",
      subtopic_slug: "cpp-while-loops",
    }),
    "/api/weakness/diagnosis?language_slug=cpp&scope=subtopic&subtopic_slug=cpp-while-loops",
  );

  const calls: Array<{ url: string; method: string; body?: string }> = [];
  const mockFetch = (async (input: string | URL | Request, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
    calls.push({
      url,
      method: init?.method ?? "GET",
      body: typeof init?.body === "string" ? init.body : undefined,
    });
    if (url.includes("/api/weakness/diagnosis")) {
      return new Response(
        JSON.stringify({
          language_slug: "cpp",
          scope: "language",
          topic_slug: null,
          subtopic_slug: null,
          has_sufficient_data: false,
          touched_subtopic_count: 0,
          empty_reason: "no_activity_yet",
          empty_message: "None yet",
          recommended_practice_mode: "mcq",
          weak_subtopics: [],
          available_filters: { topics: [] },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }
    if (url.includes("/api/weakness/explain/stream")) {
      const stream = new ReadableStream({
        start(controller) {
          controller.enqueue(new TextEncoder().encode('data: {"type":"token","text":"Fix boundary"}\n\n'));
          controller.enqueue(new TextEncoder().encode('data: {"type":"done","done_reason":"stop"}\n\n'));
          controller.close();
        },
      });
      return new Response(stream, { status: 200, headers: { "Content-Type": "text/event-stream" } });
    }
    return new Response(JSON.stringify({ ok: true }), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  }) as typeof fetch;

  const diag = await fetchWeaknessDiagnosis("http://127.0.0.1:8000", { language_slug: "cpp" }, mockFetch);
  assert.equal(diag.has_sufficient_data, false);

  let streamed = "";
  let doneCalled = false;
  await streamWeaknessExplanation(
    "http://127.0.0.1:8000",
    { language_slug: "cpp", scope: "language" },
    {
      onToken: (t) => {
        streamed += t;
      },
      onDone: () => {
        doneCalled = true;
      },
      onError: () => {},
    },
    undefined,
    mockFetch,
  );
  assert.equal(streamed, "Fix boundary");
  assert.equal(doneCalled, true);

  await createWeaknessMcqPractice(
    "http://127.0.0.1:8000",
    { language_slug: "cpp", scope: "language", question_count: 4 },
    mockFetch,
  );
  await createWeaknessCodingPractice(
    "http://127.0.0.1:8000",
    { language_slug: "cpp", scope: "topic", topic_slug: "cpp-loops" },
    mockFetch,
  );
  assert.equal(calls.length, 4);
  assert.ok(calls[2].url.endsWith("/api/weakness/practice/mcq"));
  assert.ok(calls[3].url.endsWith("/api/weakness/practice/coding"));
});

test("TutorStreamState preserves active stream tokens across simulated tab switch unmount/remount", async () => {
  const {
    createInitialTutorStreamMap,
    getActiveStreamConversationId,
    getStreamForConversation,
    mergeMessagesWithStream,
    tutorStreamReducer,
  } = await import("./tutorStreamState.ts");

  let streamMap = createInitialTutorStreamMap();
  streamMap = tutorStreamReducer(streamMap, {
    type: "STREAM_START",
    conversationId: "conv-a",
    mode: "send",
    pendingUserMessage: { id: "u-temp-1", content: "file handling in cpp" },
    assistantMessageId: "a-temp-1",
    initialContent: "",
  });
  streamMap = tutorStreamReducer(streamMap, {
    type: "STREAM_TOKEN",
    conversationId: "conv-a",
    chunk: "Hello ",
  });
  streamMap = tutorStreamReducer(streamMap, {
    type: "STREAM_TOKEN",
    conversationId: "conv-a",
    chunk: "world",
  });

  // Simulate TutorPage unmounting (navigating to /chat-history or /analytics) and remounting on /
  // Backend has persisted the user message at stream start, but not yet the assistant message.
  const persistedOnRemount = [
    { id: "db-u-1", role: "user" as const, content: "file handling in cpp" },
  ];
  const streamForA = getStreamForConversation(streamMap, "conv-a");
  assert.ok(streamForA !== null);
  assert.equal(streamForA.isStreaming, true);
  assert.equal(streamForA.streamingContent, "Hello world");
  assert.equal(getActiveStreamConversationId(streamMap), "conv-a");

  const mergedWhileStreaming = mergeMessagesWithStream(persistedOnRemount, streamForA);
  assert.equal(mergedWhileStreaming.length, 2);
  assert.equal(mergedWhileStreaming[0].id, "db-u-1");
  assert.equal(mergedWhileStreaming[1].id, "a-temp-1");
  assert.equal(mergedWhileStreaming[1].content, "Hello world");
  assert.equal(mergedWhileStreaming[1].streaming, true);
});

test("TutorStreamState handles background completion while on another tab and avoids duplicates on remount", async () => {
  const {
    createInitialTutorStreamMap,
    getActiveStreamConversationId,
    getStreamForConversation,
    mergeMessagesWithStream,
    tutorStreamReducer,
  } = await import("./tutorStreamState.ts");

  let streamMap = createInitialTutorStreamMap();
  streamMap = tutorStreamReducer(streamMap, {
    type: "STREAM_START",
    conversationId: "conv-a",
    mode: "send",
    pendingUserMessage: { id: "u-temp-1", content: "Explain fstream" },
    assistantMessageId: "a-temp-1",
  });
  streamMap = tutorStreamReducer(streamMap, {
    type: "STREAM_TOKEN",
    conversationId: "conv-a",
    chunk: "Use std::ifstream and std::ofstream.",
  });
  streamMap = tutorStreamReducer(streamMap, {
    type: "STREAM_DONE",
    conversationId: "conv-a",
    finalMessageId: "asst-real-1",
    truncated: true,
    completedAt: 1700000000000,
  });

  assert.equal(getActiveStreamConversationId(streamMap), null);
  const doneEntry = getStreamForConversation(streamMap, "conv-a");
  assert.ok(doneEntry !== null);
  assert.equal(doneEntry.isStreaming, false);
  assert.equal(doneEntry.truncatedMessageId, "asst-real-1");

  // Simulate remounting TutorPage after DB load already includes asst-real-1
  const persistedAfterDone = [
    { id: "db-u-1", role: "user" as const, content: "Explain fstream" },
    { id: "asst-real-1", role: "assistant" as const, content: "Use std::ifstream and std::ofstream." },
  ];
  const merged = mergeMessagesWithStream(persistedAfterDone, doneEntry);
  assert.equal(merged.length, 2);
  assert.equal(merged[1].id, "asst-real-1");
  assert.equal(merged[1].streaming, undefined);
});

test("TutorStreamState strictly isolates streams by conversationId and prevents token bleed", async () => {
  const {
    createInitialTutorStreamMap,
    getStreamForConversation,
    mergeMessagesWithStream,
    tutorStreamReducer,
  } = await import("./tutorStreamState.ts");

  let streamMap = createInitialTutorStreamMap();
  streamMap = tutorStreamReducer(streamMap, {
    type: "STREAM_START",
    conversationId: "conv-a",
    mode: "send",
    pendingUserMessage: { id: "u-temp-1", content: "Question A" },
    assistantMessageId: "a-temp-1",
  });
  streamMap = tutorStreamReducer(streamMap, {
    type: "STREAM_TOKEN",
    conversationId: "conv-a",
    chunk: "Secret tokens for A",
  });

  assert.equal(getStreamForConversation(streamMap, "conv-b"), null);
  assert.equal(getStreamForConversation(streamMap, null), null);
  assert.equal(getStreamForConversation(streamMap, undefined), null);

  const convBMessages = [{ id: "b-1", role: "user" as const, content: "Question B" }];
  const mergedB = mergeMessagesWithStream(convBMessages, getStreamForConversation(streamMap, "conv-b"));
  assert.deepEqual(mergedB, convBMessages);
});

test("TutorStreamState preserves partial tokens when manually stopped", async () => {
  const {
    createInitialTutorStreamMap,
    getActiveStreamConversationId,
    getStreamForConversation,
    mergeMessagesWithStream,
    tutorStreamReducer,
  } = await import("./tutorStreamState.ts");

  let streamMap = createInitialTutorStreamMap();
  streamMap = tutorStreamReducer(streamMap, {
    type: "STREAM_START",
    conversationId: "conv-a",
    mode: "send",
    pendingUserMessage: { id: "u-temp-1", content: "Explain RAII" },
    assistantMessageId: "a-temp-1",
  });
  streamMap = tutorStreamReducer(streamMap, {
    type: "STREAM_TOKEN",
    conversationId: "conv-a",
    chunk: "RAII ties resource lifetime",
  });
  streamMap = tutorStreamReducer(streamMap, {
    type: "STREAM_STOP",
    conversationId: "conv-a",
  });

  assert.equal(getActiveStreamConversationId(streamMap), null);
  const stoppedEntry = getStreamForConversation(streamMap, "conv-a");
  assert.ok(stoppedEntry !== null);
  assert.equal(stoppedEntry.isStreaming, false);
  assert.equal(stoppedEntry.stopped, true);

  const merged = mergeMessagesWithStream([], stoppedEntry);
  assert.equal(merged.length, 2);
  assert.equal(merged[1].content, "RAII ties resource lifetime");
  assert.equal(merged[1].streaming, false);
});

test("shouldRenderSeparateCodeSnippet avoids blanks and duplicates embedded in prompt", async () => {
  const { shouldRenderSeparateCodeSnippet } = await import("./assessmentHelpers.ts");
  assert.equal(shouldRenderSeparateCodeSnippet("What is the output?", null), false);
  assert.equal(shouldRenderSeparateCodeSnippet("What is the output?", "   "), false);
  assert.equal(
    shouldRenderSeparateCodeSnippet("What is the output of the following C++ code snippet?", "int x = 10;\ncout << x;"),
    true,
  );
  assert.equal(
    shouldRenderSeparateCodeSnippet(
      "What is the output?\n```cpp\nint x = 10;\ncout << x;\n```",
      "int x = 10;\ncout << x;",
    ),
    false,
  );
});

test("formatCodeSnippetAsMarkdown fences raw snippets with language tag without double-fencing", async () => {
  const { formatCodeSnippetAsMarkdown } = await import("./assessmentHelpers.ts");
  assert.equal(
    formatCodeSnippetAsMarkdown("int x = 10;\ncout << x;", "cpp"),
    "```cpp\nint x = 10;\ncout << x;\n```",
  );
  assert.equal(
    formatCodeSnippetAsMarkdown("```cpp\nint x = 10;\n```", "cpp"),
    "```cpp\nint x = 10;\n```",
  );
  assert.equal(
    formatCodeSnippetAsMarkdown("print(42)", null),
    "```\nprint(42)\n```",
  );
});
