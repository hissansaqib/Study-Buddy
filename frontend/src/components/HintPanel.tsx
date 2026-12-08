import { useEffect, useId, useState } from "react";
import {
  requestHint,
  type HintCategory,
  type HintResponse,
} from "../api/client.ts";
import { buildHintContextSummary } from "../openTopicHelpers.ts";

interface HintPanelProps {
  apiBase: string;
  topicSlug?: string | null;
  conceptSlug?: string | null;
  defaultLanguage?: "python" | "cpp" | "java";
  defaultCodeSnippet?: string;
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
  defaultCodeSnippet = "",
}: HintPanelProps) {
  const uid = useId();
  const [category, setCategory] = useState<HintCategory>("conceptual");
  const [languageSlug, setLanguageSlug] = useState<"python" | "cpp" | "java">(defaultLanguage);

  useEffect(() => {
    setLanguageSlug(defaultLanguage);
  }, [defaultLanguage]);

  const [requestedLevel, setRequestedLevel] = useState<1 | 2 | 3 | 4>(1);
  const [confirmSolutionReveal, setConfirmSolutionReveal] = useState<boolean>(false);
  const [personalized, setPersonalized] = useState<boolean>(true);
  const [customizeOpen, setCustomizeOpen] = useState<boolean>(false);
  const [problemPrompt, setProblemPrompt] = useState<string>("");
  const [codeSnippet, setCodeSnippet] = useState<string>("");
  const [errorOutput, setErrorOutput] = useState<string>("");
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [history, setHistory] = useState<HintResponse[]>([]);

  const effectiveCodeSnippet = codeSnippet.trim() || defaultCodeSnippet.trim() || null;
  const customOverridesCount =
    (problemPrompt.trim() ? 1 : 0) +
    (codeSnippet.trim() ? 1 : 0) +
    (errorOutput.trim() ? 1 : 0);

  const contextSummary = buildHintContextSummary({
    language: languageSlug,
    topicSlug,
    hasCodingDrawerCode: Boolean(defaultCodeSnippet.trim()) && !codeSnippet.trim(),
    customOverridesCount,
  });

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
        concept_slug: conceptSlug,
        language_slug: languageSlug,
        category,
        requested_level: requestedLevel,
        confirm_solution_reveal: requestedLevel === 4 ? confirmSolutionReveal : false,
        personalized,
        problem_prompt: problemPrompt.trim() || null,
        code_snippet: effectiveCodeSnippet,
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
    <section aria-label="Progressive Hint System" className="hint-panel">
      <div className="hint-panel-header">
        <h3>Progressive Hints</h3>
        <span className="badge" title="Active hint context">
          {contextSummary}
        </span>
      </div>

      <div className="hint-panel-primary-row">
        <label htmlFor={`hint-level-${uid}`} className="tutor-field tutor-field-grow">
          <span>Hint Level</span>
          <select
            id={`hint-level-${uid}`}
            name="hint_level"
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

        <button
          type="button"
          className="workspace-mini-btn"
          aria-expanded={customizeOpen}
          aria-controls={`hint-customize-${uid}`}
          onClick={() => setCustomizeOpen((prev) => !prev)}
        >
          {customizeOpen ? "Hide Options" : "Customize hint context"}
        </button>
      </div>

      {customizeOpen && (
        <div id={`hint-customize-${uid}`} className="hint-customize-panel">
          <div className="hint-customize-row">
            <label htmlFor={`hint-category-${uid}`} className="tutor-field">
              <span>Category</span>
              <select
                id={`hint-category-${uid}`}
                name="hint_category"
                value={category}
                onChange={(e) => setCategory(e.target.value as HintCategory)}
                disabled={loading}
              >
                <option value="conceptual">Conceptual</option>
                <option value="algorithm">Algorithm / Problem-Solving</option>
                <option value="syntax">Syntax / API</option>
                <option value="debugging">Code-Tracing / Debugging</option>
              </select>
            </label>

            <label htmlFor={`hint-language-${uid}`} className="tutor-field">
              <span>Language</span>
              <select
                id={`hint-language-${uid}`}
                name="hint_language"
                value={languageSlug}
                onChange={(e) => setLanguageSlug(e.target.value as "python" | "cpp" | "java")}
                disabled={loading}
              >
                <option value="python">Python</option>
                <option value="cpp">C++</option>
            <option value="java">Java</option>
              </select>
            </label>

            <label htmlFor={`hint-personalized-${uid}`} className="hint-checkbox-label">
              <input
                id={`hint-personalized-${uid}`}
                name="hint_personalized"
                type="checkbox"
                checked={personalized}
                onChange={(e) => setPersonalized(e.target.checked)}
                disabled={loading}
              />
              <span>Personalized</span>
            </label>
          </div>

          <label htmlFor={`hint-prompt-${uid}`} className="tutor-field">
            <span>Problem Prompt (optional)</span>
            <textarea
              id={`hint-prompt-${uid}`}
              name="hint_problem_prompt"
              placeholder="Problem description (optional)"
              rows={2}
              value={problemPrompt}
              onChange={(e) => setProblemPrompt(e.target.value)}
              disabled={loading}
            />
          </label>

          <label htmlFor={`hint-code-${uid}`} className="tutor-field">
            <span>Code Snippet Override (optional; uses Coding Drawer automatically)</span>
            <textarea
              id={`hint-code-${uid}`}
              name="hint_code_snippet"
              placeholder="Leave blank to use your active Coding Drawer code..."
              rows={3}
              value={codeSnippet}
              onChange={(e) => setCodeSnippet(e.target.value)}
              disabled={loading}
            />
          </label>

          <label htmlFor={`hint-error-${uid}`} className="tutor-field">
            <span>Error Output (optional)</span>
            <textarea
              id={`hint-error-${uid}`}
              name="hint_error_output"
              placeholder="Error or test output (optional)"
              rows={2}
              value={errorOutput}
              onChange={(e) => setErrorOutput(e.target.value)}
              disabled={loading}
            />
          </label>
        </div>
      )}

      {requestedLevel === 4 && (
        <div role="note" className="hint-level4-warning">
          <strong>Warning:</strong> Level 4 reveals the guided solution and reduces your
          independent-performance evidence.
          <div style={{ marginTop: "0.35rem" }}>
            <label htmlFor={`hint-confirm-l4-${uid}`} className="hint-checkbox-label">
              <input
                id={`hint-confirm-l4-${uid}`}
                name="hint_confirm_level4"
                type="checkbox"
                checked={confirmSolutionReveal}
                onChange={(e) => setConfirmSolutionReveal(e.target.checked)}
                disabled={loading}
              />
              <span>I understand and want to reveal the Level 4 guided solution</span>
            </label>
          </div>
        </div>
      )}

      <div className="hint-panel-actions">
        <button
          type="button"
          className="workspace-primary-btn"
          onClick={() => void handleRequest()}
          disabled={loading}
        >
          {loading ? "Requesting Hint..." : "Request Hint"}
        </button>
      </div>

      {error && (
        <div role="alert" style={{ marginTop: "0.75rem", color: "var(--status-error, #b91c1c)" }}>
          {error}
        </div>
      )}

      {history.length > 0 && (
        <div style={{ marginTop: "0.9rem", display: "grid", gap: "0.6rem" }}>
          <div style={{ fontSize: "0.85rem", opacity: 0.8 }}>
            Session Hints ({history.length})
          </div>
          {history.map((item, idx) => (
            <article key={`${item.level}-${idx}`} className="hint-history-card">
              <div style={{ display: "flex", justifyContent: "space-between", fontSize: "0.82rem", opacity: 0.85 }}>
                <strong>
                  Level {item.level} ({item.category})
                </strong>
                <span>{item.source === "ai" ? "Local AI" : "Deterministic Fallback"}</span>
              </div>
              {item.warning && (
                <div style={{ fontSize: "0.82rem", marginTop: "0.25rem", opacity: 0.85 }}>
                  {item.warning}
                </div>
              )}
              <p style={{ margin: "0.35rem 0 0", whiteSpace: "pre-wrap" }}>{item.hint_text}</p>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
