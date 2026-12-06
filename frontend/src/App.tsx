import { useEffect, useState } from "react";

interface HealthResponse {
  status: string;
  app: string;
  version: string;
  database_path: string;
  database_configured: boolean;
}

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000";

export default function App() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetch(`${API_BASE}/api/health`)
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json() as Promise<HealthResponse>;
      })
      .then((data) => setHealth(data))
      .catch((err: Error) => setError(err.message));
  }, []);

  return (
    <main className="container">
      <h1>Study Buddy</h1>
      <p>AI-Powered Personalized Programming Learning Companion — Phase 1 Foundation</p>

      <section className="status-card" aria-label="Backend Health Status">
        <h2>System Status</h2>
        {error && <p role="alert">Backend unreachable: {error}</p>}
        {!error && !health && <p>Checking backend health...</p>}
        {health && (
          <ul>
            <li>Status: <strong>{health.status}</strong></li>
            <li>Service: {health.app} ({health.version})</li>
            <li>Database Path: <code>{health.database_path}</code></li>
          </ul>
        )}
      </section>
    </main>
  );
}
