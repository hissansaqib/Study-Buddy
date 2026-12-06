import { useCallback, useEffect, useState, type MouseEvent } from "react";
import { APP_ROUTES, matchRoute } from "./routes.ts";
import { getInitialTheme, saveTheme, type Theme } from "./theme.ts";
import { StatusState } from "./components/StatusState.tsx";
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

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    saveTheme(theme);
  }, [theme]);

  useEffect(() => {
    const onPopState = () => setPathname(window.location.pathname);
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  const checkHealth = useCallback(() => {
    setBackend(loadingBackendState());
    fetch(`${API_BASE}/api/health`)
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json() as Promise<HealthResponse>;
      })
      .then((data) => setBackend(onlineBackendState(data)))
      .catch((err: Error) => setBackend(offlineBackendState(err.message)));
  }, []);

  useEffect(() => {
    checkHealth();
  }, [checkHealth]);

  const navigate = (e: MouseEvent<HTMLAnchorElement>, path: string) => {
    e.preventDefault();
    if (window.location.pathname !== path) {
      window.history.pushState({}, "", path);
      setPathname(path);
    }
  };

  const toggleTheme = () => setTheme((prev) => (prev === "dark" ? "light" : "dark"));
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
        <button type="button" className="theme-toggle" onClick={toggleTheme}>
          Theme: {theme === "dark" ? "Dark" : "Light"} (Switch)
        </button>
      </aside>

      <main className="main-content">
        {activeRoute ? (
          <StatusState
            variant="empty"
            title={activeRoute.label}
            message={activeRoute.description}
          />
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
              onAction={checkHealth}
            />
          )}
          {backend.kind === "online" && backend.health && (
            <div className="panel">
              <h3>System Status</h3>
              <p className="muted">
                {backend.health.app} ({backend.health.version}) — Status:{" "}
                <strong>{backend.health.status}</strong>
              </p>
            </div>
          )}
        </section>
      </main>
    </div>
  );
}
