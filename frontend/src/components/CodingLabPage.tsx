import { useEffect, useId, useState } from "react";
import {
  createChallengeSession,
  createCodeLibraryEntry,
  executeCodingLab,
  fetchCodingLabStatus,
  listPracticalChallenges,
  submitChallengeSolution,
  type ChallengeSessionDetailResponse,
  type ChallengeSubmitResponse,
  type CodingLabExecuteResponse,
  type CodingLabStatusResponse,
  type PracticalChallengeSummaryResponse,
} from "../api/client.ts";
import {
  buildChallengeStarterHandoff,
  formatChallengeTestSummary,
  generateChallengeIdempotencyKey,
  isChallengeBufferDirty,
} from "../challengeHelpers.ts";
import { CODING_STARTER_CODE, type CodingLanguage } from "../workspaceState.ts";
import { type CodingLabHandoff } from "./CodeLibraryPage.tsx";
import { CodeMirrorEditor } from "./CodeMirrorEditor.tsx";
import { HintPanel } from "./HintPanel.tsx";
import { StatusState } from "./StatusState.tsx";

interface CodingLabPageProps {
  apiBase: string;
  topicSlug?: string | null;
  conversationId?: string | null;
  handoffCode?: CodingLabHandoff | null;
  onConsumeHandoff?: () => void;
  compact?: boolean;
  showHints?: boolean;
  language?: CodingLanguage;
  onLanguageChange?: (language: CodingLanguage) => void;
  code?: string;
  onCodeChange?: (code: string, language?: CodingLanguage) => void;
  onApplyHandoff?: (handoff: CodingLabHandoff) => void;
  stdin?: string;
  onStdinChange?: (stdin: string) => void;
  saveTitle?: string;
  onSaveTitleChange?: (title: string) => void;
}

function generateIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `exec-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

export function CodingLabPage({
  apiBase,
  topicSlug = null,
  conversationId = null,
  handoffCode = null,
  onConsumeHandoff,
  compact = false,
  showHints = true,
  language,
  onLanguageChange,
  code: controlledCode,
  onCodeChange,
  onApplyHandoff,
  stdin: controlledStdin,
  onStdinChange,
  saveTitle: controlledSaveTitle,
  onSaveTitleChange,
}: CodingLabPageProps) {
  const uid = useId();
  const [statusInfo, setStatusInfo] = useState<CodingLabStatusResponse | null>(null);
  const [statusLoading, setStatusLoading] = useState<boolean>(true);
  const [statusError, setStatusError] = useState<string | null>(null);

  const [internalLanguage, setInternalLanguage] = useState<CodingLanguage>("python");
  const [internalCode, setInternalCode] = useState<string>(CODING_STARTER_CODE.python);
  const [internalStdin, setInternalStdin] = useState<string>("");
  const [internalSaveTitle, setInternalSaveTitle] = useState<string>("");

  const languageSlug = language ?? internalLanguage;
  const code = controlledCode ?? internalCode;
  const stdin = controlledStdin ?? internalStdin;
  const saveTitle = controlledSaveTitle ?? internalSaveTitle;

  const updateLanguage = (nextLang: CodingLanguage) => {
    if (onLanguageChange) {
      onLanguageChange(nextLang);
    } else {
      setInternalLanguage(nextLang);
      setInternalCode(CODING_STARTER_CODE[nextLang]);
    }
  };

  const updateCode = (nextCode: string, targetLang: CodingLanguage = languageSlug) => {
    if (onCodeChange) {
      onCodeChange(nextCode, targetLang);
    } else {
      setInternalCode(nextCode);
    }
  };

  const updateStdin = (nextStdin: string) => {
    if (onStdinChange) {
      onStdinChange(nextStdin);
    } else {
      setInternalStdin(nextStdin);
    }
  };

  const updateSaveTitle = (nextTitle: string) => {
    if (onSaveTitleChange) {
      onSaveTitleChange(nextTitle);
    } else {
      setInternalSaveTitle(nextTitle);
    }
  };

  const [running, setRunning] = useState<boolean>(false);
  const [execError, setExecError] = useState<string | null>(null);
  const [result, setResult] = useState<CodingLabExecuteResponse | null>(null);
  const [pendingConfirmHandoff, setPendingConfirmHandoff] = useState<CodingLabHandoff | null>(null);
  const [savingToLib, setSavingToLib] = useState<boolean>(false);
  const [saveMessage, setSaveMessage] = useState<string | null>(null);
  const [saveFormOpen, setSaveFormOpen] = useState<boolean>(false);

  // WS-05: Practical Coding Challenges
  const [challenges, setChallenges] = useState<PracticalChallengeSummaryResponse[]>([]);
  const [selectedChallengeSlug, setSelectedChallengeSlug] = useState<string>("");
  const [activeChallenge, setActiveChallenge] = useState<ChallengeSessionDetailResponse | null>(null);
  const [challengeLoading, setChallengeLoading] = useState<boolean>(false);
  const [challengeSubmitting, setChallengeSubmitting] = useState<boolean>(false);
  const [challengeFeedback, setChallengeFeedback] = useState<ChallengeSubmitResponse | null>(null);
  const [challengeError, setChallengeError] = useState<string | null>(null);
  const [showChallengeDetails, setShowChallengeDetails] = useState<boolean>(false);

  const applyHandoffTarget = (handoff: CodingLabHandoff) => {
    if (onApplyHandoff) {
      onApplyHandoff(handoff);
    } else {
      if (onLanguageChange) {
        onLanguageChange(handoff.language_slug);
      } else {
        setInternalLanguage(handoff.language_slug);
      }
      updateCode(handoff.code, handoff.language_slug);
      updateSaveTitle(handoff.title);
    }
    setResult(null);
    setExecError(null);
  };

  useEffect(() => {
    if (!handoffCode) return;
    const isDirty = code.trim().length > 0 && code !== CODING_STARTER_CODE[languageSlug];
    if (isDirty) {
      setPendingConfirmHandoff(handoffCode);
    } else {
      applyHandoffTarget(handoffCode);
      onConsumeHandoff?.();
    }
  }, [handoffCode]);

  const confirmReplaceWithHandoff = () => {
    if (!pendingConfirmHandoff) return;
    applyHandoffTarget(pendingConfirmHandoff);
    setPendingConfirmHandoff(null);
    onConsumeHandoff?.();
  };

  const cancelHandoff = () => {
    setPendingConfirmHandoff(null);
    onConsumeHandoff?.();
  };

  const handleSaveToLibrary = async () => {
    if (savingToLib) return;
    const titleToUse =
      saveTitle.trim() ||
      `${languageSlug === "cpp" ? "C++" : languageSlug === "java" ? "Java" : "Python"} Snippet`;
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
      setSaveFormOpen(false);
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

  useEffect(() => {
    let cancelled = false;
    const loadChallenges = async () => {
      try {
        const res = await listPracticalChallenges(
          { topicSlug: topicSlug || undefined, languageSlug },
          apiBase,
        );
        if (cancelled) return;
        let items = res.items;
        if (items.length === 0 && topicSlug) {
          const fallbackRes = await listPracticalChallenges({ languageSlug }, apiBase);
          if (cancelled) return;
          items = fallbackRes.items;
        }
        setChallenges(items);
        setSelectedChallengeSlug((prev) =>
          prev && items.some((c) => c.slug === prev) ? prev : (items[0]?.slug ?? ""),
        );
      } catch {
        if (!cancelled) setChallenges([]);
      }
    };
    void loadChallenges();
    return () => {
      cancelled = true;
    };
  }, [apiBase, topicSlug, languageSlug]);

  const handleLoadChallenge = async () => {
    if (!selectedChallengeSlug || challengeLoading) return;
    setChallengeLoading(true);
    setChallengeError(null);
    setChallengeFeedback(null);
    try {
      const detail = await createChallengeSession(
        {
          challenge_slug: selectedChallengeSlug,
          conversation_id: conversationId ?? null,
        },
        apiBase,
      );
      setActiveChallenge(detail);
      const handoff = buildChallengeStarterHandoff(detail);
      if (isChallengeBufferDirty(code, languageSlug)) {
        setPendingConfirmHandoff(handoff);
      } else {
        applyHandoffTarget(handoff);
      }
    } catch (err) {
      setChallengeError(err instanceof Error ? err.message : "Failed to load practical challenge.");
    } finally {
      setChallengeLoading(false);
    }
  };

  const handleSubmitChallenge = async () => {
    if (!activeChallenge || challengeSubmitting) return;
    if (!code.trim()) {
      setChallengeError("Source code must not be empty.");
      return;
    }
    setChallengeSubmitting(true);
    setChallengeError(null);
    try {
      const res = await submitChallengeSolution(
        activeChallenge.session_id,
        {
          idempotency_key: generateChallengeIdempotencyKey(activeChallenge.session_id),
          code,
        },
        apiBase,
      );
      setChallengeFeedback(res);
      setActiveChallenge((prev) =>
        prev
          ? {
              ...prev,
              status: res.session_status,
              attempts: [...prev.attempts, res.attempt],
            }
          : prev,
      );
    } catch (err) {
      setChallengeError(err instanceof Error ? err.message : "Failed to submit challenge.");
    } finally {
      setChallengeSubmitting(false);
    }
  };

  const handleLanguageChange = (nextLang: CodingLanguage) => {
    updateLanguage(nextLang);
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

  const langSelectId = `coding-lab-language-${uid}`;
  const titleInputId = `coding-lab-title-${uid}`;
  const stdinId = `coding-lab-stdin-${uid}`;

  return (
    <section
      className={`page-section${compact ? " workspace-compact coding-drawer-inner" : ""}`}
      aria-label="Coding Lab"
    >
      <div className="coding-lab-toolbar">
        {!compact && (
          <div>
            <h2 style={{ margin: 0 }}>Coding Lab</h2>
            <p style={{ margin: "0.25rem 0 0", opacity: 0.8 }}>
              Isolated Python 3.12, C++20, and Java 25 practice workspace.
            </p>
          </div>
        )}
        <div className="coding-lab-actions">
          <label htmlFor={langSelectId} className="coding-lab-inline-label">
            <span>Language:</span>
            <select
              id={langSelectId}
              name="coding_language"
              className="workspace-select"
              value={languageSlug}
              onChange={(e) => handleLanguageChange(e.target.value as CodingLanguage)}
              disabled={running}
            >
              <option value="python">Python 3.12</option>
              <option value="cpp">C++20</option>
              <option value="java">Java 25</option>
            </select>
          </label>
          <button type="button" className="workspace-icon-btn" onClick={() => updateCode("")} disabled={running}>
            Clear
          </button>
          <button
            type="button"
            className="workspace-icon-btn"
            aria-expanded={saveFormOpen}
            onClick={() => setSaveFormOpen((prev) => !prev)}
            disabled={running || savingToLib}
          >
            {saveFormOpen ? "Cancel Save" : "Save to Library"}
          </button>
          <button
            type="button"
            className="workspace-primary-btn"
            onClick={() => void handleRun()}
            disabled={running || !statusInfo?.available}
          >
            {running ? "Running..." : "Run Code"}
          </button>
        </div>
      </div>

      {pendingConfirmHandoff && (
        <div role="alert" style={{ padding: "0.75rem", marginBottom: "0.75rem", border: "1px solid currentColor", borderRadius: "6px" }}>
          <strong>Replace unsaved code?</strong> Loading &ldquo;{pendingConfirmHandoff.title}&rdquo; ({pendingConfirmHandoff.language_slug}) will replace your current editor buffer.
          <div style={{ display: "flex", gap: "0.5rem", marginTop: "0.5rem" }}>
            <button type="button" className="workspace-primary-btn" onClick={confirmReplaceWithHandoff}>Confirm Replace</button>
            <button type="button" className="workspace-icon-btn" onClick={cancelHandoff}>Cancel</button>
          </div>
        </div>
      )}

      {saveMessage && (
        <div role="status" style={{ padding: "0.65rem", marginBottom: "0.75rem", border: "1px solid currentColor", borderRadius: "6px" }}>
          {saveMessage}
        </div>
      )}

      {saveFormOpen && (
        <div className="coding-lab-save-row">
          <label htmlFor={titleInputId} className="workspace-sr-label">
            Library entry title
          </label>
          <input
            id={titleInputId}
            name="coding_library_title"
            type="text"
            placeholder="Title to save in library..."
            value={saveTitle}
            onChange={(e) => updateSaveTitle(e.target.value)}
            disabled={savingToLib}
          />
          <button
            type="button"
            className="workspace-primary-btn"
            onClick={() => void handleSaveToLibrary()}
            disabled={savingToLib}
          >
            {savingToLib ? "Saving..." : "Confirm Save"}
          </button>
        </div>
      )}

      {statusInfo && !statusInfo.available && (
        <div role="status" className="coding-lab-sandbox-banner">
          <strong>Non-Executing Draft Mode (Sandbox Unavailable):</strong> {statusInfo.reason} You
          can still load challenges, edit starter code, save to Code Library, or request hints;
          live test execution requires a local container runtime.
        </div>
      )}

      {challenges.length > 0 && (
        <div className="coding-challenge-panel" aria-label="Practical Coding Challenge">
          <div className="coding-challenge-bar">
            <label htmlFor={`challenge-select-${uid}`} className="coding-lab-inline-label">
              <span>Challenge:</span>
              <select
                id={`challenge-select-${uid}`}
                name="practical_challenge"
                className="workspace-select"
                value={selectedChallengeSlug}
                onChange={(e) => setSelectedChallengeSlug(e.target.value)}
                disabled={challengeLoading}
              >
                {challenges.map((ch) => (
                  <option key={ch.slug} value={ch.slug}>
                    {ch.title} ({ch.difficulty_level})
                  </option>
                ))}
              </select>
            </label>
            <button
              type="button"
              className="workspace-mini-btn"
              onClick={() => void handleLoadChallenge()}
              disabled={!selectedChallengeSlug || challengeLoading}
            >
              {challengeLoading ? "Loading..." : activeChallenge ? "Reload Challenge" : "Load Challenge"}
            </button>
            {activeChallenge && (
              <>
                <button
                  type="button"
                  className="workspace-mini-btn"
                  aria-expanded={showChallengeDetails}
                  onClick={() => setShowChallengeDetails((prev) => !prev)}
                >
                  {showChallengeDetails ? "Hide Details" : "Challenge Details"}
                </button>
                <button
                  type="button"
                  className="workspace-primary-btn"
                  onClick={() => void handleSubmitChallenge()}
                  disabled={challengeSubmitting}
                >
                  {challengeSubmitting
                    ? "Checking..."
                    : statusInfo?.available
                      ? "Submit Solution"
                      : "Save Draft Attempt"}
                </button>
              </>
            )}
          </div>

          {challengeError && (
            <div role="alert" className="coding-challenge-error">
              {challengeError}
            </div>
          )}

          {activeChallenge && (
            <div className="coding-challenge-body">
              <div className="coding-challenge-meta">
                <strong>{activeChallenge.title}</strong>
                <span className="badge">{activeChallenge.status}</span>
                <span className="badge">{activeChallenge.visible_tests.length} visible</span>
                <span className="badge">{activeChallenge.hidden_test_count} hidden tests</span>
              </div>
              <p className="coding-challenge-instructions">{activeChallenge.instructions}</p>

              {showChallengeDetails && (
                <div className="coding-challenge-details">
                  <p className="muted">
                    <strong>Constraints:</strong> {activeChallenge.constraints}
                  </p>
                  <div className="coding-challenge-tests">
                    <strong>Visible Test Cases</strong>
                    <ul>
                      {activeChallenge.visible_tests.map((tc) => (
                        <li key={tc.id}>
                          <code>{tc.description}</code> — stdin: <code>{JSON.stringify(tc.stdin)}</code> → expected:{" "}
                          <code>{JSON.stringify(tc.expected_stdout)}</code>
                        </li>
                      ))}
                    </ul>
                  </div>
                </div>
              )}

              {challengeFeedback && (
                <div className="coding-challenge-feedback" role="status">
                  <div>
                    <strong>{challengeFeedback.attempt.status}</strong> —{" "}
                    {formatChallengeTestSummary(challengeFeedback.attempt)}
                  </div>
                  <p>{challengeFeedback.attempt.feedback_text}</p>
                  {challengeFeedback.attempt.visible_results.length > 0 && (
                    <ul className="coding-challenge-results">
                      {challengeFeedback.attempt.visible_results.map((r) => (
                        <li key={r.test_id}>
                          <strong>{r.test_id}:</strong> {r.passed ? "Passed" : `Failed (${r.status})`} — expected{" "}
                          <code>{r.expected_stdout}</code>, got <code>{r.actual_stdout || "(empty)"}</code>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      )}

      <CodeMirrorEditor
        value={code}
        language={languageSlug}
        onChange={(next) => updateCode(next)}
        disabled={running}
      />

      <div style={{ marginTop: "0.65rem" }}>
        <label htmlFor={stdinId} style={{ display: "block", marginBottom: "0.25rem", fontSize: "0.85rem" }}>
          Standard Input (stdin):
        </label>
        <textarea
          id={stdinId}
          name="coding_stdin"
          rows={2}
          style={{ width: "100%" }}
          value={stdin}
          onChange={(e) => updateStdin(e.target.value)}
          disabled={running}
          placeholder="Optional stdin..."
        />
      </div>

      {execError && (
        <div role="alert" style={{ marginTop: "0.65rem", padding: "0.65rem", border: "1px solid currentColor", borderRadius: "6px" }}>
          {execError}
        </div>
      )}

      {result && (
        <div
          aria-label="Execution Output"
          style={{
            marginTop: "0.75rem",
            padding: "0.65rem",
            border: "1px solid var(--border-color, #ccc)",
            borderRadius: "6px",
          }}
        >
          <div style={{ marginBottom: "0.4rem" }}>
            <strong>Status:</strong> {result.status}
            {result.exit_code !== null ? ` (exit code ${result.exit_code})` : ""}
            {` · ${result.duration_ms} ms`}
          </div>
          {result.error_message && (
            <div style={{ marginBottom: "0.4rem" }}>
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

      {showHints && (
        <HintPanel
          apiBase={apiBase}
          topicSlug={activeChallenge?.topic_slug ?? topicSlug}
          conceptSlug={activeChallenge?.concept_slug ?? null}
          defaultLanguage={languageSlug}
          defaultCodeSnippet={code}
        />
      )}
    </section>
  );
}
