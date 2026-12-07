import { useEffect, useState } from "react";
import {
  executeCodingLab,
  fetchCodingLabStatus,
  type CodingLabExecuteResponse,
  type CodingLabStatusResponse,
} from "../api/client.ts";
import { CodeMirrorEditor } from "./CodeMirrorEditor.tsx";
import { HintPanel } from "./HintPanel.tsx";
import { StatusState } from "./StatusState.tsx";

interface CodingLabPageProps {
  apiBase: string;
}

const STARTER_CODE: Record<"python" | "cpp", string> = {
  python: 'def main():\n    print("Hello, Study Buddy!")\n\nif __name__ == "__main__":\n    main()\n',
  cpp: '#include <iostream>\n\nint main() {\n    std::cout << "Hello, Study Buddy!" << std::endl;\n    return 0;\n}\n',
};

function generateIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `exec-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

export function CodingLabPage({ apiBase }: CodingLabPageProps) {
  const [statusInfo, setStatusInfo] = useState<CodingLabStatusResponse | null>(null);
  const [statusLoading, setStatusLoading] = useState<boolean>(true);
  const [statusError, setStatusError] = useState<string | null>(null);

  const [languageSlug, setLanguageSlug] = useState<"python" | "cpp">("python");
  const [code, setCode] = useState<string>(STARTER_CODE.python);
  const [stdin, setStdin] = useState<string>("");
  const [running, setRunning] = useState<boolean>(false);
  const [execError, setExecError] = useState<string | null>(null);
  const [result, setResult] = useState<CodingLabExecuteResponse | null>(null);

  const loadStatus = async () => {
    setStatusLoading(true);
    setStatusError(null);
    try {
      const s = await fetchCodingLabStatus(apiBase);
      setStatusInfo(s);
    } catch (err) {
      setStatusError(err instanceof Error ? err.message : "Failed to load Coding Lab status.");
    } finally {
      setStatusLoading(false);
    }
  };

  useEffect(() => {
    void loadStatus();
  }, [apiBase]);

  const handleLanguageChange = (nextLang: "python" | "cpp") => {
    setLanguageSlug(nextLang);
    setCode(STARTER_CODE[nextLang]);
    setResult(null);
    setExecError(null);
  };

  const handleRun = async () => {
    if (running) return;
    if (!code.trim()) {
      setExecError("Source code must not be empty.");
      return;
    }
    setRunning(true);
    setExecError(null);
    setResult(null);
    try {
      const res = await executeCodingLab(apiBase, {
        language_slug: languageSlug,
        code,
        stdin,
        idempotency_key: generateIdempotencyKey(),
      });
      setResult(res);
    } catch (err) {
      setExecError(err instanceof Error ? err.message : "Execution request failed.");
    } finally {
      setRunning(false);
    }
  };

  if (statusLoading) {
    return <StatusState variant="loading" title="Loading Coding Lab" message="Checking execution sandbox status..." />;
  }

  if (statusError && !statusInfo) {
    return <StatusState variant="error" title="Coding Lab unavailable" message={statusError} actionLabel="Retry" onAction={() => void loadStatus()} />;
  }

  return (
    <section className="page-section" aria-label="Coding Lab">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "1rem", flexWrap: "wrap", marginBottom: "1rem" }}>
        <div>
          <h2 style={{ margin: 0 }}>Coding Lab</h2>
          <p style={{ margin: "0.25rem 0 0", opacity: 0.8 }}>
            Isolated C++20 and Python 3.12 practice workspace.
          </p>
        </div>
        <div style={{ display: "flex", gap: "0.5rem", alignItems: "center", flexWrap: "wrap" }}>
          <label>
            Language:{" "}
            <select
              aria-label="Select programming language"
              value={languageSlug}
              onChange={(e) => handleLanguageChange(e.target.value as "python" | "cpp")}
              disabled={running}
            >
              <option value="python">Python 3.12</option>
              <option value="cpp">C++20</option>
            </select>
          </label>
          <button type="button" onClick={() => setCode("")} disabled={running}>
            Clear
          </button>
          <button type="button" onClick={() => void handleRun()} disabled={running || !statusInfo?.available}>
            {running ? "Running..." : "Run Code"}
          </button>
        </div>
      </div>

      {statusInfo && !statusInfo.available && (
        <div role="status" style={{ padding: "0.75rem", marginBottom: "1rem", border: "1px solid currentColor", borderRadius: "6px" }}>
          <strong>Execution Sandbox Unavailable:</strong> {statusInfo.reason}
        </div>
      )}

      <CodeMirrorEditor
        value={code}
        language={languageSlug}
        onChange={setCode}
        disabled={running}
      />

      <div style={{ marginTop: "0.75rem" }}>
        <label style={{ display: "block", marginBottom: "0.25rem" }}>
          Standard Input (stdin):
        </label>
        <textarea
          aria-label="Standard input"
          rows={2}
          style={{ width: "100%" }}
          value={stdin}
          onChange={(e) => setStdin(e.target.value)}
          disabled={running}
          placeholder="Optional stdin..."
        />
      </div>

      {execError && (
        <div role="alert" style={{ marginTop: "0.75rem", padding: "0.75rem", border: "1px solid currentColor", borderRadius: "6px" }}>
          {execError}
        </div>
      )}

      {result && (
        <div
          aria-label="Execution Output"
          style={{
            marginTop: "1rem",
            padding: "0.75rem",
            border: "1px solid var(--border-color, #ccc)",
            borderRadius: "6px",
          }}
        >
          <div style={{ marginBottom: "0.5rem" }}>
            <strong>Status:</strong> {result.status}
            {result.exit_code !== null ? ` (exit code ${result.exit_code})` : ""}
            {` · ${result.duration_ms} ms`}
          </div>
          {result.error_message && (
            <div style={{ marginBottom: "0.5rem" }}>
              <strong>Error:</strong> {result.error_message}
            </div>
          )}
          {result.stdout && (
            <div>
              <strong>stdout:</strong>
              <pre style={{ margin: "0.25rem 0", whiteSpace: "pre-wrap" }}>{result.stdout}</pre>
            </div>
          )}
          {result.stderr && (
            <div>
              <strong>stderr:</strong>
              <pre style={{ margin: "0.25rem 0", whiteSpace: "pre-wrap" }}>{result.stderr}</pre>
            </div>
          )}
        </div>
      )}

      <HintPanel apiBase={apiBase} defaultLanguage={languageSlug} />
    </section>
  );
}
