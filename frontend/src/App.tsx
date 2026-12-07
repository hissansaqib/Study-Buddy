import { useCallback, useEffect, useState, type MouseEvent } from "react";
import { APP_ROUTES, extractTopicSlug, matchRoute } from "./routes.ts";
import { getInitialTheme, resolveTheme, saveTheme, type Theme } from "./theme.ts";
import { StatusState } from "./components/StatusState.tsx";
import { SettingsPage } from "./components/SettingsPage.tsx";
import { TopicsPage } from "./components/TopicsPage.tsx";
import { TutorPage } from "./components/TutorPage.tsx";
import { ChatHistoryPage } from "./components/ChatHistoryPage.tsx";
import { TempChatPage } from "./components/TempChatPage.tsx";
import { ProfilePage } from "./components/ProfilePage.tsx";
import { RecommendationsPage } from "./components/RecommendationsPage.tsx";
import { CodingLabPage } from "./components/CodingLabPage.tsx";
import { CodeLibraryPage, type CodingLabHandoff } from "./components/CodeLibraryPage.tsx";
import { CrossLanguagePage } from "./components/CrossLanguagePage.tsx";
import { RevisionPage } from "./components/RevisionPage.tsx";
import { AnalyticsPage } from "./components/AnalyticsPage.tsx";
import {
  ensureLocalStudentAndSettings,
  patchSettings,
  type SettingsPatch,
  type StudentProfile,
  type StudentSettings,
} from "./api/client.ts";
import {
  loadingBackendState,
  offlineBackendState,
  onlineBackendState,
  type BackendState,
  type HealthResponse,
} from "./healthState.ts";

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000";

export default function App() {
  const [pathname, setPathname] = useState<string>(() => window.location.pathname);
  const [theme, setTheme] = useState<Theme>(() => getInitialTheme());
  const [backend, setBackend] = useState<BackendState>(() => loadingBackendState());
  const [student, setStudent] = useState<StudentProfile | null>(null);
  const [settings, setSettings] = useState<StudentSettings | null>(null);
  const [pendingLabHandoff, setPendingLabHandoff] = useState<CodingLabHandoff | null>(null);
  const [settingsLoading, setSettingsLoading] = useState<boolean>(true);
  const [settingsError, setSettingsError] = useState<string | null>(null);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    saveTheme(theme);
  }, [theme]);

  useEffect(() => {
    const onPopState = () => setPathname(window.location.pathname);
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  const initializeApp = useCallback(async () => {
    setBackend(loadingBackendState());
    setSettingsLoading(true);
    setSettingsError(null);
    try {
      const healthRes = await fetch(`${API_BASE}/api/health`);
      if (!healthRes.ok) throw new Error(`HTTP ${healthRes.status}`);
      const healthData = (await healthRes.json()) as HealthResponse;
      setBackend(onlineBackendState(healthData));

      const { student: loadedStudent, settings: loaded } = await ensureLocalStudentAndSettings(API_BASE);
      setStudent(loadedStudent);
      setSettings(loaded);
      setTheme(resolveTheme(loaded.theme));
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Network error";
      setBackend(offlineBackendState(msg));
      setSettingsError(msg);
    } finally {
      setSettingsLoading(false);
    }
  }, []);

  useEffect(() => {
    void initializeApp();
  }, [initializeApp]);

  const handleSaveSettings = async (patch: SettingsPatch) => {
    const updated = await patchSettings(patch, API_BASE);
    setSettings(updated);
    setTheme(resolveTheme(updated.theme));
  };

  const toggleTheme = async () => {
    const next: Theme = theme === "dark" ? "light" : "dark";
    setTheme(next);
    if (settings) {
      try {
        const updated = await patchSettings({ theme: next }, API_BASE);
        setSettings(updated);
      } catch {
        // Keep local theme if backend is temporarily unreachable
      }
    }
  };

  const navigate = (e: MouseEvent<HTMLAnchorElement>, path: string) => {
    e.preventDefault();
    if (window.location.pathname !== path) {
      window.history.pushState({}, "", path);
      setPathname(path);
    }
  };

  const activeRoute = matchRoute(pathname);

  return (
    <div className="app-shell">
      <aside className="sidebar" aria-label="Primary Navigation">
        <h1 className="brand">Study Buddy</h1>
        <nav>
          <ul className="nav-list">
            {APP_ROUTES.map((route) => {
              const isActive = activeRoute?.path === route.path;
              return (
                <li key={route.path}>
                  <a
                    href={route.path}
                    className="nav-link"
                    aria-current={isActive ? "page" : undefined}
                    onClick={(e) => navigate(e, route.path)}
                  >
                    {route.label}
                  </a>
                </li>
              );
            })}
          </ul>
        </nav>
        <button type="button" className="theme-toggle" onClick={() => void toggleTheme()}>
          Theme: {theme === "dark" ? "Dark" : "Light"} (Switch)
        </button>
      </aside>

      <main className="main-content">
        {activeRoute ? (
          activeRoute.path === "/settings" ? (
            <SettingsPage
              apiBase={API_BASE}
              student={student}
              settings={settings}
              loading={settingsLoading}
              error={settingsError}
              onRetry={() => void initializeApp()}
              onSave={handleSaveSettings}
              onStudentUpdated={(updated) => setStudent(updated)}
              onSettingsUpdated={(updated) => {
                setSettings(updated);
                setTheme(resolveTheme(updated.theme));
              }}
            />
          ) : activeRoute.path === "/topics" ? (
            <TopicsPage
              apiBase={API_BASE}
              topicSlug={extractTopicSlug(pathname)}
              preferredLanguage={settings?.preferred_language ?? "python"}
              onNavigateTopic={(slug) => {
                const target = slug ? `/topics/${encodeURIComponent(slug)}` : "/topics";
                window.history.pushState({}, "", target);
                setPathname(target);
              }}
            />
          ) : activeRoute.path === "/cross-language" ? (
            <CrossLanguagePage
              apiBase={API_BASE}
              onOpenInCodingLab={(handoff) => {
                setPendingLabHandoff(handoff);
                window.history.pushState({}, "", "/coding-lab");
                setPathname("/coding-lab");
              }}
            />
          ) : activeRoute.path === "/tutor" ? (
            <TutorPage apiBase={API_BASE} settings={settings} />
          ) : activeRoute.path === "/temp-chat" ? (
            <TempChatPage apiBase={API_BASE} />
          ) : activeRoute.path === "/profile" ? (
            <ProfilePage apiBase={API_BASE} />
          ) : activeRoute.path === "/recommendations" ? (
            <RecommendationsPage apiBase={API_BASE} />
          ) : activeRoute.path === "/coding-lab" ? (
            <CodingLabPage
              apiBase={API_BASE}
              handoffCode={pendingLabHandoff}
              onConsumeHandoff={() => setPendingLabHandoff(null)}
            />
          ) : activeRoute.path === "/code-library" ? (
            <CodeLibraryPage
              apiBase={API_BASE}
              onOpenInCodingLab={(handoff) => {
                setPendingLabHandoff(handoff);
                window.history.pushState({}, "", "/coding-lab");
                setPathname("/coding-lab");
              }}
            />
          ) : activeRoute.path === "/revision" ? (
            <RevisionPage
              apiBase={API_BASE}
              onOpenInCodingLab={(handoff) => {
                setPendingLabHandoff(handoff);
                window.history.pushState({}, "", "/coding-lab");
                setPathname("/coding-lab");
              }}
            />
          ) : activeRoute.path === "/chat-history" ? (
            <ChatHistoryPage apiBase={API_BASE} />
          ) : activeRoute.path === "/analytics" ? (
            <AnalyticsPage apiBase={API_BASE} />
          ) : (
            <StatusState
              variant="empty"
              title={activeRoute.label}
              message={activeRoute.description}
            />
          )
        ) : (
          <StatusState
            variant="not-found"
            title="404 — Page Not Found"
            message={`No route matches "${pathname}".`}
            actionLabel="Return to Dashboard"
            onAction={() => {
              window.history.pushState({}, "", "/");
              setPathname("/");
            }}
          />
        )}

        <section aria-label="Backend Health Status">
          {backend.kind === "loading" && (
            <StatusState
              variant="loading"
              title="System Status"
              message="Checking local backend health..."
            />
          )}
          {backend.kind === "offline" && (
            <StatusState
              variant="offline"
              title="Backend Unavailable"
              message={`Local backend is unreachable (${backend.errorMessage ?? "network error"}).`}
              actionLabel="Retry Connection"
              onAction={() => void initializeApp()}
            />
          )}
          {backend.kind === "online" && backend.health && (
            <div className="panel">
              <h3>System Status</h3>
              <p className="muted">
                {backend.health.app} ({backend.health.version}) — Status:{" "}
                <strong>{backend.health.status}</strong>
                {backend.health.schema_ready === false && (
                  <> — Database schema not ready ({backend.health.status_detail ?? "migration required"})</>
                )}
              </p>
            </div>
          )}
        </section>
      </main>
    </div>
  );
}
