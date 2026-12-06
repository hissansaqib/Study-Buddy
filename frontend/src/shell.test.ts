import test from "node:test";
import assert from "node:assert/strict";
import { APP_ROUTES, matchRoute } from "./routes.ts";
import { getInitialTheme, saveTheme, THEME_STORAGE_KEY } from "./theme.ts";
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
