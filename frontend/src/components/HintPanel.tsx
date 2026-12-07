import { useEffect, useState } from "react";
import {
  requestHint,
  type HintCategory,
  type HintResponse,
} from "../api/client.ts";

interface HintPanelProps {
  apiBase: string;
  topicSlug?: string | null;
  conceptSlug?: string | null;
  defaultLanguage?: "python" | "cpp";
}

const LEVEL_LABELS: Record<1 | 2 | 3 | 4, string> = {
  1: "Level 1: Gentle Nudge",
  2: "Level 2: Structural / Strategy Hint",
  3: "Level 3: Targeted Diagnostic / Syntax Hint",
  4: "Level 4: Explicit Guided Solution",
};

export function HintPanel({
  apiBase,
  topicSlug = null,
  conceptSlug = null,
  defaultLanguage = "python",
}: HintPanelProps) {
  const [category, setCategory] = useState<HintCategory>("conceptual");
  const [languageSlug, setLanguageSlug] = useState<"python" | "cpp">(defaultLanguage);

  useEffect(() => {
    setLanguageSlug(defaultLanguage);
  }, [defaultLanguage]);
  const [requestedLevel, setRequestedLevel] = useState<1 | 2 | 3 | 4>(1);
  const [confirmSolutionReveal, setConfirmSolutionReveal] = useState<boolean>(false);
  const [personalized, setPersonalized] = useState<boolean>(true);
  const [problemPrompt, setProblemPrompt] = useState<string>("");
  const [codeSnippet, setCodeSnippet] = useState<string>("");
  const [errorOutput, setErrorOutput] = useState<string>("");
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [history, setHistory] = useState<HintResponse[]>([]);

  const handleRequest = async () => {
    if (loading) return;
    if (requestedLevel === 4 && !confirmSolutionReveal) {
      setError("Please confirm solution reveal before requesting Level 4.");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await requestHint(apiBase, {
        topic_slug: topicSlug,
        language_slug: languageSlug,
        category,
        requested_level: requestedLevel,
        confirm_solution_reveal: requestedLevel === 4 ? confirmSolutionReveal : false,
        personalized,
        problem_prompt: problemPrompt.trim() || null,
        code_snippet: codeSnippet.trim() || null,
        error_output: errorOutput.trim() || null,
      });
      setHistory((prev) => [...prev, res]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to request hint.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <section
      aria-label="Progressive Hint System"
      style={{
        border: "1px solid var(--border-color, #ccc)",
        borderRadius: "8px",
        padding: "1rem",
        marginTop: "1rem",
      }}
    >
      <h3 style={{ marginTop: 0 }}>Progressive Hints</h3>
      {(topicSlug || conceptSlug) && (
        <div className="tutor-badges" style={{ marginBottom: "0.65rem" }}>
          {topicSlug && <span className="badge">Topic: {topicSlug}</span>}
          {conceptSlug && <span className="badge">Concept: {conceptSlug}</span>}
        </div>
      )}
      <div style={{ display: "flex", gap: "0.75rem", flexWrap: "wrap", marginBottom: "0.75rem" }}>
        <label>
          Category:{" "}
          <select value={category} onChange={(e) => setCategory(e.target.value as HintCategory)} disabled={loading}>
            <option value="conceptual">Conceptual</option>
            <option value="algorithm">Algorithm / Problem-Solving</option>
            <option value="syntax">Syntax / API</option>
            <option value="debugging">Code-Tracing / Debugging</option>
          </select>
        </label>
        <label>
          Language:{" "}
          <select value={languageSlug} onChange={(e) => setLanguageSlug(e.target.value as "python" | "cpp")} disabled={loading}>
            <option value="python">Python</option>
            <option value="cpp">C++</option>
          </select>
        </label>
        <label>
          Hint Level:{" "}
          <select
            value={requestedLevel}
            onChange={(e) => {
              const lvl = Number(e.target.value) as 1 | 2 | 3 | 4;
              setRequestedLevel(lvl);
              if (lvl !== 4) setConfirmSolutionReveal(false);
            }}
            disabled={loading}
          >
            {([1, 2, 3, 4] as const).map((lvl) => (
              <option key={lvl} value={lvl}>
                {LEVEL_LABELS[lvl]}
              </option>
            ))}
          </select>
        </label>
        <label style={{ display: "inline-flex", alignItems: "center", gap: "0.35rem" }}>
          <input
            type="checkbox"
            checked={personalized}
            onChange={(e) => setPersonalized(e.target.checked)}
            disabled={loading}
          />
          Personalized
        </label>
      </div>

      <div style={{ display: "grid", gap: "0.5rem", marginBottom: "0.75rem" }}>
        <textarea
          aria-label="Problem prompt"
          placeholder="Problem description (optional)"
          rows={2}
          value={problemPrompt}
          onChange={(e) => setProblemPrompt(e.target.value)}
          disabled={loading}
        />
        <textarea
          aria-label="Code snippet"
          placeholder="Code snippet (optional)"
          rows={3}
          value={codeSnippet}
          onChange={(e) => setCodeSnippet(e.target.value)}
          disabled={loading}
        />
        <textarea
          aria-label="Error output"
          placeholder="Error or test output (optional)"
          rows={2}
          value={errorOutput}
          onChange={(e) => setErrorOutput(e.target.value)}
          disabled={loading}
        />
      </div>

      {requestedLevel === 4 && (
        <div
          role="note"
          style={{
            padding: "0.6rem",
            marginBottom: "0.75rem",
            border: "1px solid currentColor",
            borderRadius: "6px",
            fontSize: "0.9rem",
          }}
        >
          <strong>Warning:</strong> Level 4 reveals the guided solution and reduces your independent-performance evidence.
          <div style={{ marginTop: "0.35rem" }}>
            <label style={{ display: "inline-flex", alignItems: "center", gap: "0.35rem" }}>
              <input
                type="checkbox"
                checked={confirmSolutionReveal}
                onChange={(e) => setConfirmSolutionReveal(e.target.checked)}
                disabled={loading}
              />
              I understand and want to reveal the Level 4 guided solution
            </label>
          </div>
        </div>
      )}

      <button type="button" onClick={() => void handleRequest()} disabled={loading}>
        {loading ? "Requesting Hint..." : "Request Hint"}
      </button>

      {error && (
        <div role="alert" style={{ marginTop: "0.75rem", padding: "0.6rem", border: "1px solid currentColor", borderRadius: "6px" }}>
          {error}
        </div>
      )}

      {history.length > 0 && (
        <div style={{ marginTop: "1rem", display: "grid", gap: "0.5rem" }}>
          <h4 style={{ margin: 0 }}>Session Hints</h4>
          {history.map((h, idx) => (
            <article
              key={`${h.event_id ?? "hint"}-${idx}`}
              style={{
                padding: "0.65rem",
                borderRadius: "6px",
                border: "1px dashed var(--border-color, #999)",
              }}
            >
              <div style={{ fontSize: "0.85rem", opacity: 0.85, marginBottom: "0.25rem" }}>
                <strong>{LEVEL_LABELS[h.level]}</strong> · {h.category} ·{" "}
                {h.source === "ai" ? "Local AI" : "Deterministic Fallback"} ·{" "}
                {h.personalized ? "Personalized" : "Generic"}
              </div>
              {h.warning && (
                <div style={{ fontSize: "0.85rem", marginBottom: "0.25rem" }}>
                  <strong>Note:</strong> {h.warning}
                </div>
              )}
              <p style={{ margin: 0 }}>{h.hint_text}</p>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
