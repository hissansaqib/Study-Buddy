import { useEffect, useId, useRef, useState } from "react";
import {
  checkCodingLabSandbox,
  createCodeLibraryEntry,
  executeCodingLab,
  fetchCodingLabStatus,
  updateCodeLibraryEntry,
  type CodingLabExecuteResponse,
  type CodingLabStatusResponse,
} from "../api/client.ts";
import {
  formatSandboxBannerMessage,
  getCodingFileBadgeLabel,
  isCodingBufferDirty,
  resolveSaveMode,
} from "../codingLabHelpers.ts";
import type { Theme } from "../theme.ts";
import {
  CODING_STARTER_CODE,
  type CodingLanguage,
  type CodingLanguageMeta,
} from "../workspaceState.ts";
import type { CodingLabHandoff } from "./CodeLibraryPage.tsx";
import { CodeMirrorEditor } from "./CodeMirrorEditor.tsx";
import { StatusState } from "./StatusState.tsx";

interface CodingLabPageProps {
  apiBase: string;
  theme?: Theme;
  handoffCode?: CodingLabHandoff | null;
  onConsumeHandoff?: () => void;
  compact?: boolean;
  language?: CodingLanguage;
  onLanguageChange?: (language: CodingLanguage) => void;
  code?: string;
  onCodeChange?: (code: string, language?: CodingLanguage) => void;
  codingMeta?: CodingLanguageMeta;
  onEntrySaved?: (
    language: CodingLanguage,
    entryId: string,
    title: string,
    savedCode: string,
  ) => void;
  onResetBuffer?: (language: CodingLanguage) => void;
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

const DEFAULT_META: CodingLanguageMeta = {
  entryId: null,
  title: "",
  savedCode: null,
};

export function CodingLabPage({
  apiBase,
  theme,
  handoffCode = null,
  onConsumeHandoff,
  compact = false,
  language,
  onLanguageChange,
  code: controlledCode,
  onCodeChange,
  codingMeta,
  onEntrySaved,
  onResetBuffer,
  onApplyHandoff,
  stdin: controlledStdin,
  onStdinChange,
  saveTitle: controlledSaveTitle,
  onSaveTitleChange,
}: CodingLabPageProps) {
  const uid = useId();
  const [statusInfo, setStatusInfo] = useState<CodingLabStatusResponse | null>(null);
  const [statusLoading, setStatusLoading] = useState<boolean>(true);
  const [statusChecking, setStatusChecking] = useState<boolean>(false);
  const [statusError, setStatusError] = useState<string | null>(null);

  const [internalLanguage, setInternalLanguage] = useState<CodingLanguage>("python");
  const [internalCode, setInternalCode] = useState<string>(CODING_STARTER_CODE.python);
  const [internalStdin, setInternalStdin] = useState<string>("");
  const [internalSaveTitle, setInternalSaveTitle] = useState<string>("");
  const [internalMeta, setInternalMeta] = useState<CodingLanguageMeta>(DEFAULT_META);

  const languageSlug = language ?? internalLanguage;
  const code = controlledCode ?? internalCode;
  const stdin = controlledStdin ?? internalStdin;
  const saveTitle = controlledSaveTitle ?? internalSaveTitle;
  const activeMeta = codingMeta ?? internalMeta;

  const updateLanguage = (nextLang: CodingLanguage) => {
    if (onLanguageChange) {
      onLanguageChange(nextLang);
    } else {
      setInternalLanguage(nextLang);
      setInternalCode(CODING_STARTER_CODE[nextLang]);
      setInternalMeta(DEFAULT_META);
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
  const [savePopoverOpen, setSavePopoverOpen] = useState<boolean>(false);
  const [savedBadgeVisible, setSavedBadgeVisible] = useState<boolean>(false);
  const [saveError, setSaveError] = useState<string | null>(null);

  const [consoleOpen, setConsoleOpen] = useState<boolean>(true);
  const [consoleTab, setConsoleTab] = useState<"output" | "stdin">("output");
  const [consoleHeight, setConsoleHeight] = useState<number>(200);

  const titleInputRef = useRef<HTMLInputElement | null>(null);
  const savedTimerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (savedTimerRef.current !== null) {
        window.clearTimeout(savedTimerRef.current);
      }
    };
  }, []);

  useEffect(() => {
    if (savePopoverOpen) {
      titleInputRef.current?.focus();
    }
  }, [savePopoverOpen]);

  const showSavedFeedback = () => {
    setSavedBadgeVisible(true);
    if (savedTimerRef.current !== null) {
      window.clearTimeout(savedTimerRef.current);
    }
    savedTimerRef.current = window.setTimeout(() => {
      setSavedBadgeVisible(false);
      savedTimerRef.current = null;
    }, 2500);
  };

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
      setInternalMeta({
        entryId: handoff.entryId ?? null,
        title: handoff.title,
        savedCode: handoff.entryId ? handoff.code : null,
      });
    }
    setResult(null);
    setExecError(null);
    setSavePopoverOpen(false);
    setSaveError(null);
  };

  useEffect(() => {
    if (!handoffCode) return;
    if (isCodingBufferDirty(code, languageSlug, activeMeta)) {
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

  const handleRetrySandbox = async () => {
    if (statusChecking) return;
    setStatusChecking(true);
    setStatusError(null);
    try {
      const s = await checkCodingLabSandbox(apiBase);
      setStatusInfo(s);
    } catch (err) {
      setStatusError(err instanceof Error ? err.message : "Failed to check sandbox status.");
    } finally {
      setStatusChecking(false);
    }
  };

  useEffect(() => {
    void loadStatus();
  }, [apiBase]);

  const handleLanguageChange = (nextLang: CodingLanguage) => {
    updateLanguage(nextLang);
    setResult(null);
    setExecError(null);
    setSavePopoverOpen(false);
    setSaveError(null);
    setSavedBadgeVisible(false);
  };

  const handleReset = () => {
    if (running) return;
    if (onResetBuffer) {
      onResetBuffer(languageSlug);
    } else {
      setInternalCode(CODING_STARTER_CODE[languageSlug]);
      setInternalMeta(DEFAULT_META);
      setInternalSaveTitle("");
    }
    setResult(null);
    setExecError(null);
    setSavePopoverOpen(false);
    setSaveError(null);
    setSavedBadgeVisible(false);
  };

  const performCreateSave = async () => {
    if (savingToLib) return;
    if (!code.trim()) {
      setSaveError("Cannot save empty code.");
      return;
    }
    const titleToUse =
      saveTitle.trim() ||
      `${languageSlug === "cpp" ? "C++" : languageSlug === "java" ? "Java" : "Python"} Snippet`;
    setSavingToLib(true);
    setSaveError(null);
    try {
      const created = await createCodeLibraryEntry(apiBase, {
        title: titleToUse,
        language_slug: languageSlug,
        code,
      });
      if (onEntrySaved) {
        onEntrySaved(languageSlug, created.id, created.title, code);
      } else {
        setInternalMeta({ entryId: created.id, title: created.title, savedCode: code });
        setInternalSaveTitle(created.title);
      }
      setSavePopoverOpen(false);
      showSavedFeedback();
    } catch (err) {
      setSaveError(err instanceof Error ? err.message : "Failed to save file.");
    } finally {
      setSavingToLib(false);
    }
  };

  const performDirectUpdate = async () => {
    if (savingToLib || !activeMeta.entryId) return;
    if (!code.trim()) {
      setSaveError("Cannot save empty code.");
      return;
    }
    setSavingToLib(true);
    setSaveError(null);
    try {
      const updated = await updateCodeLibraryEntry(apiBase, activeMeta.entryId, {
        title: activeMeta.title || saveTitle.trim() || "Untitled",
        language_slug: languageSlug,
        code,
      });
      if (onEntrySaved) {
        onEntrySaved(languageSlug, updated.id, updated.title, code);
      } else {
        setInternalMeta({ entryId: updated.id, title: updated.title, savedCode: code });
      }
      showSavedFeedback();
    } catch (err) {
      setSaveError(err instanceof Error ? err.message : "Failed to update file.");
    } finally {
      setSavingToLib(false);
    }
  };

  const handleSaveTrigger = () => {
    if (running || savingToLib) return;
    setSaveError(null);
    if (resolveSaveMode(activeMeta) === "update") {
      void performDirectUpdate();
    } else {
      setSavePopoverOpen((prev) => !prev);
    }
  };

  const handleRun = async () => {
    if (running || !statusInfo?.available) return;
    if (!code.trim()) {
      setExecError("Source code must not be empty.");
      setConsoleOpen(true);
      setConsoleTab("output");
      return;
    }
    setRunning(true);
    setExecError(null);
    setResult(null);
    setConsoleOpen(true);
    setConsoleTab("output");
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

  const startResizeConsole = (e: React.MouseEvent<HTMLDivElement>) => {
    e.preventDefault();
    const startY = e.clientY;
    const startHeight = consoleHeight;
    const onMove = (moveEvent: MouseEvent) => {
      const delta = startY - moveEvent.clientY;
      setConsoleHeight(Math.max(120, Math.min(420, startHeight + delta)));
    };
    const onUp = () => {
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
  };

  if (statusLoading) {
    return (
      <StatusState
        variant="loading"
        title="Loading Coding Lab"
        message="Checking execution sandbox status..."
      />
    );
  }

  if (statusError && !statusInfo) {
    return (
      <StatusState
        variant="error"
        title="Coding Lab unavailable"
        message={statusError}
        actionLabel="Retry"
        onAction={() => void loadStatus()}
      />
    );
  }

  const langSelectId = `coding-lab-language-${uid}`;
  const titleInputId = `coding-lab-title-${uid}`;
  const stdinId = `coding-lab-stdin-${uid}`;
  const bannerMessage = formatSandboxBannerMessage(statusInfo);
  const fileLabel = getCodingFileBadgeLabel(activeMeta);
  const isDirty = isCodingBufferDirty(code, languageSlug, activeMeta);

  return (
    <section
      className={`coding-lab-ide${compact ? " workspace-compact" : ""}`}
      aria-label="Coding Lab"
    >
      <div className="coding-lab-ide-toolbar">
        <div className="coding-lab-ide-left">
          <label htmlFor={langSelectId} className="workspace-sr-label">
            Programming language
          </label>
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

          <span className="coding-lab-file-badge" title={activeMeta.entryId ? "Linked to Code Library" : "Unsaved buffer"}>
            <span>{fileLabel}</span>
            {isDirty && (
              <span className="coding-lab-dirty-dot" aria-label="Unsaved changes" title="Unsaved changes" />
            )}
          </span>

          {savedBadgeVisible && (
            <span className="coding-lab-saved-pill" role="status">
              Saved
            </span>
          )}
        </div>

        <div className="coding-lab-actions">
          <button
            type="button"
            className="workspace-primary-btn"
            onClick={() => void handleRun()}
            disabled={running || !statusInfo?.available}
            title="Run (Ctrl+Enter)"
          >
            {running ? "Running..." : "Run"}
          </button>
          <button
            type="button"
            className="workspace-icon-btn"
            onClick={handleSaveTrigger}
            disabled={running || savingToLib}
            aria-expanded={activeMeta.entryId ? undefined : savePopoverOpen}
            title="Save (Ctrl+S)"
          >
            {savingToLib ? "Saving..." : "Save"}
          </button>
          <button
            type="button"
            className="workspace-icon-btn"
            onClick={handleReset}
            disabled={running}
          >
            Reset
          </button>
        </div>
      </div>

      {savePopoverOpen && !activeMeta.entryId && (
        <div className="coding-lab-save-popover" role="dialog" aria-label="Save file to Code Library">
          <label htmlFor={titleInputId} className="workspace-sr-label">
            File title
          </label>
          <input
            ref={titleInputRef}
            id={titleInputId}
            name="coding_library_title"
            type="text"
            placeholder="File title..."
            value={saveTitle}
            onChange={(e) => updateSaveTitle(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                void performCreateSave();
              } else if (e.key === "Escape") {
                e.preventDefault();
                setSavePopoverOpen(false);
                setSaveError(null);
              }
            }}
            disabled={savingToLib}
          />
          <button
            type="button"
            className="workspace-primary-btn"
            onClick={() => void performCreateSave()}
            disabled={savingToLib}
          >
            {savingToLib ? "Saving..." : "Save"}
          </button>
          <button
            type="button"
            className="workspace-icon-btn"
            onClick={() => {
              setSavePopoverOpen(false);
              setSaveError(null);
            }}
            disabled={savingToLib}
          >
            Cancel
          </button>
        </div>
      )}

      {saveError && (
        <div role="alert" className="coding-lab-inline-alert">
          {saveError}
        </div>
      )}

      {pendingConfirmHandoff && (
        <div role="alert" className="coding-lab-inline-alert">
          <span>
            Replace current buffer with &ldquo;{pendingConfirmHandoff.title}&rdquo;?
          </span>
          <div className="coding-lab-actions">
            <button type="button" className="workspace-primary-btn" onClick={confirmReplaceWithHandoff}>
              Replace
            </button>
            <button type="button" className="workspace-icon-btn" onClick={cancelHandoff}>
              Cancel
            </button>
          </div>
        </div>
      )}

      {bannerMessage && (
        <div role="status" className="coding-lab-sandbox-banner">
          <span className="coding-lab-sandbox-msg">{bannerMessage}</span>
          <button
            type="button"
            className="workspace-mini-btn"
            onClick={() => void handleRetrySandbox()}
            disabled={statusChecking}
          >
            {statusChecking ? "Checking..." : "Retry Status"}
          </button>
        </div>
      )}

      <div className="coding-lab-editor-pane">
        <CodeMirrorEditor
          value={code}
          language={languageSlug}
          theme={theme}
          fullHeight
          onChange={(next) => updateCode(next)}
          disabled={running}
          onRunShortcut={() => void handleRun()}
          onSaveShortcut={handleSaveTrigger}
        />
      </div>

      <div
        className="coding-lab-console"
        style={consoleOpen ? { height: `${consoleHeight}px` } : undefined}
        aria-label="Coding Lab Console"
      >
        {consoleOpen && (
          <div
            className="coding-lab-console-resize"
            onMouseDown={startResizeConsole}
            role="separator"
            aria-orientation="horizontal"
            aria-label="Resize console"
          />
        )}
        <div className="coding-lab-console-header">
          <div className="coding-lab-console-tabs" role="tablist">
            <button
              type="button"
              role="tab"
              aria-selected={consoleOpen && consoleTab === "output"}
              className={`coding-lab-console-tab${consoleOpen && consoleTab === "output" ? " is-active" : ""}`}
              onClick={() => {
                setConsoleTab("output");
                setConsoleOpen(true);
              }}
            >
              Output
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={consoleOpen && consoleTab === "stdin"}
              className={`coding-lab-console-tab${consoleOpen && consoleTab === "stdin" ? " is-active" : ""}`}
              onClick={() => {
                setConsoleTab("stdin");
                setConsoleOpen(true);
              }}
            >
              Input (stdin)
            </button>
          </div>

          <div className="coding-lab-console-meta">
            {result && (
              <span className="coding-lab-exec-summary">
                {result.status}
                {result.exit_code !== null ? ` · exit ${result.exit_code}` : ""}
                {` · ${result.duration_ms} ms`}
              </span>
            )}
            <button
              type="button"
              className="workspace-mini-btn"
              onClick={() => setConsoleOpen((prev) => !prev)}
              aria-expanded={consoleOpen}
            >
              {consoleOpen ? "Collapse" : "Expand"}
            </button>
          </div>
        </div>

        {consoleOpen && (
          <div className="coding-lab-console-body">
            {consoleTab === "output" ? (
              <div className="coding-lab-output-pane" aria-label="Execution Output">
                {execError && (
                  <div role="alert" className="coding-lab-stderr-pre">
                    {execError}
                  </div>
                )}
                {!execError && !result && (
                  <div className="coding-lab-empty-output">
                    {running ? "Running code..." : "Run your code (Ctrl+Enter) to see output."}
                  </div>
                )}
                {result && (
                  <>
                    {result.error_message && (
                      <pre className="coding-lab-stderr-pre">{result.error_message}</pre>
                    )}
                    {result.stdout && (
                      <pre className="coding-lab-output-pre">{result.stdout}</pre>
                    )}
                    {result.stderr && (
                      <pre className="coding-lab-stderr-pre">{result.stderr}</pre>
                    )}
                    {!result.error_message && !result.stdout && !result.stderr && (
                      <div className="coding-lab-empty-output">
                        Process finished with no output.
                      </div>
                    )}
                  </>
                )}
              </div>
            ) : (
              <div className="coding-lab-stdin-pane">
                <label htmlFor={stdinId} className="workspace-sr-label">
                  Standard Input (stdin)
                </label>
                <textarea
                  id={stdinId}
                  name="coding_stdin"
                  className="coding-lab-stdin-input"
                  value={stdin}
                  onChange={(e) => updateStdin(e.target.value)}
                  disabled={running}
                  placeholder="Optional standard input passed to your program..."
                />
              </div>
            )}
          </div>
        )}
      </div>
    </section>
  );
}
