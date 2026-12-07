import { useEffect, useState } from "react";
import {
  createCodeLibraryEntry,
  executeCodingLab,
  fetchCodingLabStatus,
  type CodingLabExecuteResponse,
  type CodingLabStatusResponse,
} from "../api/client.ts";
import { type CodingLabHandoff } from "./CodeLibraryPage.tsx";
import { CodeMirrorEditor } from "./CodeMirrorEditor.tsx";
import { HintPanel } from "./HintPanel.tsx";
import { StatusState } from "./StatusState.tsx";

interface CodingLabPageProps {
  apiBase: string;
  handoffCode?: CodingLabHandoff | null;
  onConsumeHandoff?: () => void;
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

export function CodingLabPage({ apiBase, handoffCode = null, onConsumeHandoff }: CodingLabPageProps) {
  const [statusInfo, setStatusInfo] = useState<CodingLabStatusResponse | null>(null);
  const [statusLoading, setStatusLoading] = useState<boolean>(true);
  const [statusError, setStatusError] = useState<string | null>(null);

  const [languageSlug, setLanguageSlug] = useState<"python" | "cpp">("python");
  const [code, setCode] = useState<string>(STARTER_CODE.python);
  const [stdin, setStdin] = useState<string>("");
  const [running, setRunning] = useState<boolean>(false);
  const [execError, setExecError] = useState<string | null>(null);
  const [result, setResult] = useState<CodingLabExecuteResponse | null>(null);
  const [pendingConfirmHandoff, setPendingConfirmHandoff] = useState<CodingLabHandoff | null>(null);
  const [saveTitle, setSaveTitle] = useState<string>("");
  const [savingToLib, setSavingToLib] = useState<boolean>(false);
  const [saveMessage, setSaveMessage] = useState<string | null>(null);

  useEffect(() => {
    if (!handoffCode) return;
    const isDirty = code.trim().length > 0 && code !== STARTER_CODE[languageSlug];
    if (isDirty) {
      setPendingConfirmHandoff(handoffCode);
    } else {
      setLanguageSlug(handoffCode.language_slug);
      setCode(handoffCode.code);
      setSaveTitle(handoffCode.title);
      setResult(null);
      setExecError(null);
      onConsumeHandoff?.();
    }
  }, [handoffCode]);

  const confirmReplaceWithHandoff = () => {
    if (!pendingConfirmHandoff) return;
    setLanguageSlug(pendingConfirmHandoff.language_slug);
    setCode(pendingConfirmHandoff.code);
    setSaveTitle(pendingConfirmHandoff.title);
    setResult(null);
    setExecError(null);
    setPendingConfirmHandoff(null);
    onConsumeHandoff?.();
  };

  const cancelHandoff = () => {
    setPendingConfirmHandoff(null);
    onConsumeHandoff?.();
  };

  const handleSaveToLibrary = async () => {
    if (savingToLib) return;
    const titleToUse = saveTitle.trim() || `${languageSlug === "cpp" ? "C++" : "Python"} Snippet`;
    if (!code.trim()) {
      setExecError("Cannot save empty code to library.");
      return;
    }
    setSavingToLib(true);
    setSaveMessage(null);
    setExecError(null);
    try {
      await createCodeLibraryEntry(apiBase, {
        title: titleToUse,
        language_slug: languageSlug,
        code,
      });
      setSaveMessage(`Saved "${titleToUse}" to Personal Code Library.`);
    } catch (err) {
      setExecError(err instanceof Error ? err.message : "Failed to save to library.");
    } finally {
      setSavingToLib(false);
    }
  };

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

      {pendingConfirmHandoff && (
        <div role="alert" style={{ padding: "0.75rem", marginBottom: "1rem", border: "1px solid currentColor", borderRadius: "6px" }}>
          <strong>Replace unsaved code?</strong> Loading &ldquo;{pendingConfirmHandoff.title}&rdquo; ({pendingConfirmHandoff.language_slug}) will replace your current editor buffer.
          <div style={{ display: "flex", gap: "0.5rem", marginTop: "0.5rem" }}>
            <button type="button" onClick={confirmReplaceWithHandoff}>Confirm Replace</button>
            <button type="button" onClick={cancelHandoff}>Cancel</button>
          </div>
        </div>
      )}

      {saveMessage && (
        <div role="status" style={{ padding: "0.75rem", marginBottom: "1rem", border: "1px solid currentColor", borderRadius: "6px" }}>
          {saveMessage}
        </div>
      )}

      <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap", marginBottom: "0.75rem" }}>
        <input
          type="text"
          aria-label="Library entry title"
          placeholder="Title to save in library..."
          value={saveTitle}
          onChange={(e) => setSaveTitle(e.target.value)}
          disabled={savingToLib}
        />
        <button type="button" onClick={() => void handleSaveToLibrary()} disabled={savingToLib}>
          {savingToLib ? "Saving..." : "Save to Library"}
        </button>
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
