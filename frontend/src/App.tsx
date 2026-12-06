import { useEffect, useState, type MouseEvent } from "react";
import { APP_ROUTES, matchRoute } from "./routes.ts";
import { getInitialTheme, saveTheme, type Theme } from "./theme.ts";

interface HealthResponse {
  status: string;
  app: string;
  version: string;
  database_path: string;
  database_configured: boolean;
}

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000";

export default function App() {
  const [pathname, setPathname] = useState<string>(() => window.location.pathname);
  const [theme, setTheme] = useState<Theme>(() => getInitialTheme());
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    saveTheme(theme);
  }, [theme]);

  useEffect(() => {
    const onPopState = () => setPathname(window.location.pathname);
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  useEffect(() => {
    fetch(`${API_BASE}/api/health`)
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json() as Promise<HealthResponse>;
      })
      .then((data) => setHealth(data))
      .catch((err: Error) => setHealthError(err.message));
  }, []);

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
          <section className="panel">
            <h2>{activeRoute.label}</h2>
            <p className="muted">{activeRoute.description}</p>
          </section>
        ) : (
          <section className="panel">
            <h2>404 — Page Not Found</h2>
            <p className="muted">No route matches <code>{pathname}</code>.</p>
          </section>
        )}

        <section className="panel" aria-label="Backend Health Status">
          <h3>System Status</h3>
          {healthError && <p role="alert">Backend unreachable: {healthError}</p>}
          {!healthError && !health && <p className="muted">Checking backend health...</p>}
          {health && (
            <p className="muted">
              {health.app} ({health.version}) — Status: <strong>{health.status}</strong>
            </p>
          )}
        </section>
      </main>
    </div>
  );
}
