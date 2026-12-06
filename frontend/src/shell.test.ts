import test from "node:test";
import assert from "node:assert/strict";
import { APP_ROUTES, matchRoute } from "./routes.ts";
import { getInitialTheme, resolveTheme, saveTheme, THEME_STORAGE_KEY } from "./theme.ts";
import {
  ApiError,
  ensureLocalStudentAndSettings,
  patchSettings,
  resetInitLock,
} from "./api/client.ts";
import {
  loadingBackendState,
  offlineBackendState,
  onlineBackendState,
} from "./healthState.ts";

test("all 10 required routes are defined and matchable", () => {
  assert.equal(APP_ROUTES.length, 10);
  for (const r of APP_ROUTES) {
    assert.equal(matchRoute(r.path)?.label, r.label);
  }
  assert.equal(matchRoute("/topics/")?.label, "Learning Topics");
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
