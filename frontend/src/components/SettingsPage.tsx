import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  createLocalBackup,
  fetchRuntimeSettings,
  patchStudent,
  resetStudentSettings,
  runAiDiagnosticTest,
  type AIDiagnosticResponse,
  type DifficultyLevel,
  type ExplanationStyle,
  type LocalBackupResponse,
  type ProgrammingLanguage,
  type RuntimeSettingsSummary,
  type SettingsPatch,
  type StudentProfile,
  type StudentSettings,
  type ThemePreference,
} from "../api/client.ts";
import {
  formatBackupSize,
  validateDisplayName,
  validateSafeDirPreference,
} from "../settingsHelpers.ts";
import { StatusState } from "./StatusState.tsx";

interface SettingsPageProps {
  apiBase?: string;
  student: StudentProfile | null;
  settings: StudentSettings | null;
  loading: boolean;
  error: string | null;
  onRetry: () => void;
  onSave: (patch: SettingsPatch) => Promise<void>;
  onStudentUpdated?: (student: StudentProfile) => void;
  onSettingsUpdated?: (settings: StudentSettings) => void;
}

export function SettingsPage({
  apiBase,
  student,
  settings,
  loading,
  error,
  onRetry,
  onSave,
  onStudentUpdated,
  onSettingsUpdated,
}: SettingsPageProps) {
  const [displayName, setDisplayName] = useState<string>(student?.display_name ?? "");
  const [theme, setTheme] = useState<ThemePreference>("system");
  const [style, setStyle] = useState<ExplanationStyle>("balanced");
  const [difficulty, setDifficulty] = useState<DifficultyLevel>("beginner");
  const [language, setLanguage] = useState<ProgrammingLanguage>("python");
  const [workspaceDir, setWorkspaceDir] = useState<string>("");
  const [backupDir, setBackupDir] = useState<string>("");

  const [saving, setSaving] = useState(false);
  const [saveMessage, setSaveMessage] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);

  const [confirmReset, setConfirmReset] = useState(false);
  const [resetting, setResetting] = useState(false);

  const [runtime, setRuntime] = useState<RuntimeSettingsSummary | null>(null);
  const [runtimeLoading, setRuntimeLoading] = useState(false);
  const [runtimeError, setRuntimeError] = useState<string | null>(null);

  const [aiTestRunning, setAiTestRunning] = useState(false);
  const [aiTestResult, setAiTestResult] = useState<AIDiagnosticResponse | null>(null);
  const [aiTestError, setAiTestError] = useState<string | null>(null);

  const [backupRunning, setBackupRunning] = useState(false);
  const [backupResult, setBackupResult] = useState<LocalBackupResponse | null>(null);
  const [backupError, setBackupError] = useState<string | null>(null);

  useEffect(() => {
    if (student) {
      setDisplayName(student.display_name);
    }
  }, [student]);

  useEffect(() => {
    if (!settings) return;
    setTheme(settings.theme);
    setStyle(settings.preferred_explanation_style);
    setDifficulty(settings.preferred_difficulty);
    setLanguage(settings.preferred_language);
    setWorkspaceDir(settings.workspace_dir ?? "");
    setBackupDir(settings.backup_dir ?? "");
  }, [settings]);

  const loadRuntime = useCallback(async () => {
    setRuntimeLoading(true);
    setRuntimeError(null);
    try {
      const summary = await fetchRuntimeSettings(apiBase);
      setRuntime(summary);
    } catch (err) {
      setRuntimeError(err instanceof Error ? err.message : "Failed to load runtime status.");
    } finally {
      setRuntimeLoading(false);
    }
  }, [apiBase]);

  useEffect(() => {
    if (settings) {
      void loadRuntime();
    }
  }, [settings, loadRuntime]);

  if (loading && !settings) {
    return (
      <StatusState variant="loading" title="Settings" message="Loading student settings..." />
    );
  }

  if (error && !settings) {
    return (
      <StatusState
        variant="offline"
        title="Settings Unavailable"
        message={`Could not load settings (${error}).`}
        actionLabel="Retry"
        onAction={onRetry}
      />
    );
  }

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (saving) return;
    setSaveMessage(null);
    setSaveError(null);

    if (student) {
      const nameErr = validateDisplayName(displayName);
      if (nameErr) {
        setSaveError(nameErr);
        return;
      }
    }
    const wsErr = validateSafeDirPreference(workspaceDir);
    if (wsErr) {
      setSaveError(wsErr);
      return;
    }
    const bkErr = validateSafeDirPreference(backupDir);
    if (bkErr) {
      setSaveError(bkErr);
      return;
    }

    setSaving(true);
    try {
      if (student && displayName.trim() !== student.display_name) {
        const updatedStudent = await patchStudent({ display_name: displayName.trim() }, apiBase);
        onStudentUpdated?.(updatedStudent);
      }
      await onSave({
        theme,
        preferred_explanation_style: style,
        preferred_difficulty: difficulty,
        preferred_language: language,
        workspace_dir: workspaceDir.trim() === "" ? null : workspaceDir.trim(),
        backup_dir: backupDir.trim() === "" ? null : backupDir.trim(),
      });
      setSaveMessage("Settings saved.");
      void loadRuntime();
    } catch (err) {
      setSaveError(err instanceof Error ? err.message : "Failed to save settings.");
    } finally {
      setSaving(false);
    }
  };

  const handleReset = async () => {
    if (resetting) return;
    setResetting(true);
    setSaveMessage(null);
    setSaveError(null);
    try {
      const reset = await resetStudentSettings(apiBase);
      onSettingsUpdated?.(reset);
      setConfirmReset(false);
      setSaveMessage(
        "Preferences reset to defaults. Learning history, profile, and code library are unchanged."
      );
      void loadRuntime();
    } catch (err) {
      setSaveError(err instanceof Error ? err.message : "Failed to reset preferences.");
    } finally {
      setResetting(false);
    }
  };

  const handleRunAiTest = async () => {
    if (aiTestRunning) return;
    setAiTestRunning(true);
    setAiTestResult(null);
    setAiTestError(null);
    try {
      const res = await runAiDiagnosticTest(apiBase);
      setAiTestResult(res);
      void loadRuntime();
    } catch (err) {
      setAiTestError(err instanceof Error ? err.message : "AI diagnostic test failed.");
    } finally {
      setAiTestRunning(false);
    }
  };

  const handleCreateBackup = async () => {
    if (backupRunning) return;
    setBackupRunning(true);
    setBackupResult(null);
    setBackupError(null);
    try {
      const res = await createLocalBackup(apiBase);
      setBackupResult(res);
    } catch (err) {
      setBackupError(err instanceof Error ? err.message : "Failed to create local backup.");
    } finally {
      setBackupRunning(false);
    }
  };

  return (
    <section aria-label="Settings and Preferences" style={{ display: "grid", gap: "1rem" }}>
      <div className="panel">
        <h2>Settings &amp; Preferences</h2>
        <p className="muted">
          Configure your local student identity, learning preferences, appearance, storage paths,
          and inspect read-only local AI &amp; sandbox runtime status.
        </p>

        <form onSubmit={handleSubmit} style={{ display: "grid", gap: "1rem", marginTop: "1rem" }}>
          {student && (
            <label htmlFor="settings-display-name">
              Display Name
              <input
                id="settings-display-name"
                name="display_name"
                type="text"
                aria-label="Display Name"
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                maxLength={120}
                style={{ display: "block", marginTop: "0.25rem", width: "100%", padding: "0.4rem" }}
              />
            </label>
          )}

          <div
            style={{
              display: "grid",
              gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))",
              gap: "0.75rem",
            }}
          >
            <label htmlFor="settings-theme">
              Theme
              <select
                id="settings-theme"
                name="theme"
                aria-label="Theme"
                value={theme}
                onChange={(e) => setTheme(e.target.value as ThemePreference)}
                style={{ display: "block", marginTop: "0.25rem", width: "100%", padding: "0.4rem" }}
              >
                <option value="system">System</option>
                <option value="light">Light</option>
                <option value="dark">Dark</option>
              </select>
            </label>

            <label htmlFor="settings-style">
              Explanation Style
              <select
                id="settings-style"
                name="preferred_explanation_style"
                aria-label="Explanation Style"
                value={style}
                onChange={(e) => setStyle(e.target.value as ExplanationStyle)}
                style={{ display: "block", marginTop: "0.25rem", width: "100%", padding: "0.4rem" }}
              >
                <option value="concise">Concise</option>
                <option value="balanced">Balanced</option>
                <option value="detailed">Detailed</option>
              </select>
            </label>

            <label htmlFor="settings-difficulty">
              Preferred Difficulty
              <select
                id="settings-difficulty"
                name="preferred_difficulty"
                aria-label="Preferred Difficulty"
                value={difficulty}
                onChange={(e) => setDifficulty(e.target.value as DifficultyLevel)}
                style={{ display: "block", marginTop: "0.25rem", width: "100%", padding: "0.4rem" }}
              >
                <option value="beginner">Beginner</option>
                <option value="intermediate">Intermediate</option>
                <option value="advanced">Advanced</option>
              </select>
            </label>

            <label htmlFor="settings-language">
              Preferred Language
              <select
                id="settings-language"
                name="preferred_language"
                aria-label="Preferred Language"
                value={language}
                onChange={(e) => setLanguage(e.target.value as ProgrammingLanguage)}
                style={{ display: "block", marginTop: "0.25rem", width: "100%", padding: "0.4rem" }}
              >
                <option value="python">Python 3.12</option>
                <option value="cpp">C++20</option>
                <option value="java">Java 25</option>
              </select>
            </label>
          </div>

          <details open={Boolean(workspaceDir || backupDir)}>
            <summary style={{ cursor: "pointer", fontWeight: 500 }}>
              Advanced Storage Directories (Optional)
            </summary>
            <div style={{ display: "grid", gap: "0.75rem", marginTop: "0.75rem" }}>
              <label htmlFor="settings-workspace-dir">
                Workspace Directory (Preference Only)
                <input
                  id="settings-workspace-dir"
                  name="workspace_dir"
                  type="text"
                  aria-label="Workspace Directory"
                  value={workspaceDir}
                  onChange={(e) => setWorkspaceDir(e.target.value)}
                  placeholder="Default local workspace directory"
                  style={{ display: "block", marginTop: "0.25rem", width: "100%", padding: "0.4rem" }}
                />
              </label>

              <label htmlFor="settings-backup-dir">
                Backup Directory (Preference Only)
                <input
                  id="settings-backup-dir"
                  name="backup_dir"
                  type="text"
                  aria-label="Backup Directory"
                  value={backupDir}
                  onChange={(e) => setBackupDir(e.target.value)}
                  placeholder="Default local backup directory"
                  style={{ display: "block", marginTop: "0.25rem", width: "100%", padding: "0.4rem" }}
                />
              </label>
            </div>
          </details>

          <div style={{ display: "flex", flexWrap: "wrap", gap: "0.75rem", alignItems: "center" }}>
            <button type="submit" className="theme-toggle" disabled={saving}>
              {saving ? "Saving..." : "Save Settings"}
            </button>

            {!confirmReset ? (
              <button
                type="button"
                onClick={() => setConfirmReset(true)}
                disabled={resetting}
              >
                Reset Preferences
              </button>
            ) : (
              <span style={{ display: "inline-flex", gap: "0.5rem", alignItems: "center" }}>
                <span className="muted">
                  Reset preferences to defaults? (Learning history &amp; code library stay intact.)
                </span>
                <button type="button" onClick={() => void handleReset()} disabled={resetting}>
                  {resetting ? "Resetting..." : "Confirm Reset"}
                </button>
                <button type="button" onClick={() => setConfirmReset(false)} disabled={resetting}>
                  Cancel
                </button>
              </span>
            )}
          </div>

          {saveMessage && <p role="status">{saveMessage}</p>}
          {saveError && (
            <p role="alert" style={{ color: "var(--error, #e05252)" }}>
              {saveError}
            </p>
          )}
        </form>
      </div>

      {/* Local AI Runtime & Sandbox Status (Read-Only) */}
      <div className="panel">
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            flexWrap: "wrap",
            gap: "0.5rem",
          }}
        >
          <h3>Local AI &amp; Sandbox Runtime (Read-Only)</h3>
          <div style={{ display: "flex", gap: "0.5rem" }}>
            <button type="button" onClick={() => void loadRuntime()} disabled={runtimeLoading}>
              {runtimeLoading ? "Refreshing..." : "Refresh Status"}
            </button>
            <button type="button" onClick={() => void handleRunAiTest()} disabled={aiTestRunning}>
              {aiTestRunning ? "Testing..." : "Test Local AI"}
            </button>
          </div>
        </div>
        <p className="muted" style={{ fontSize: "0.9rem" }}>
          Environment-controlled via <code>STUDY_BUDDY_*</code>. Local AI only — zero cloud AI
          fallback. Core learning modules work 100% offline.
        </p>

        {runtimeLoading && !runtime ? (
          <StatusState
            variant="loading"
            title="Loading Runtime Status"
            message="Checking local AI and sandbox availability..."
          />
        ) : runtimeError ? (
          <StatusState
            variant="error"
            title="Runtime Status Unavailable"
            message={runtimeError}
            actionLabel="Retry"
            onAction={() => void loadRuntime()}
          />
        ) : runtime ? (
          <ul style={{ margin: "0.5rem 0 0", paddingLeft: "1.2rem" }}>
            <li>
              <strong>Local AI Provider:</strong> {runtime.ai_provider} (Status:{" "}
              <code>{runtime.ai_status_code}</code>)
            </li>
            <li>
              <strong>Model (Read-Only):</strong> {runtime.ai_model} (Runtime:{" "}
              {runtime.ai_runtime_available ? "Available" : "Offline"}, Model:{" "}
              {runtime.ai_model_available ? "Ready" : "Unavailable"})
            </li>
            <li>
              <strong>Timeout &amp; Concurrency (Read-Only):</strong> {runtime.ai_timeout_seconds}s
              timeout, max {runtime.ai_max_active} active request
            </li>
            <li>
              <strong>Cloud Fallback:</strong> Disabled (local-only enforced)
            </li>
            <li>
              <strong>Execution Sandbox (Read-Only):</strong>{" "}
              {runtime.sandbox_available
                ? `Available (${runtime.sandbox_runtime ?? "container"})`
                : "Unavailable (fail-closed)"}
              {" — "}Isolation enforced
            </li>
          </ul>
        ) : null}

        {aiTestResult && (
          <p role="status" style={{ marginTop: "0.5rem" }}>
            AI Diagnostic ({aiTestResult.status_code}): {aiTestResult.message}
          </p>
        )}
        {aiTestError && (
          <p role="alert" style={{ marginTop: "0.5rem" }}>
            AI Diagnostic Error: {aiTestError}
          </p>
        )}
      </div>

      {/* Storage, Backup & Privacy */}
      <div className="panel">
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            flexWrap: "wrap",
            gap: "0.5rem",
          }}
        >
          <h3>Storage, Local Backup &amp; Privacy</h3>
          <button type="button" onClick={() => void handleCreateBackup()} disabled={backupRunning}>
            {backupRunning ? "Creating Backup..." : "Create Local Backup"}
          </button>
        </div>

        {runtime && (
          <p className="muted" style={{ marginTop: "0.4rem" }}>
            Workspace Path: {runtime.has_custom_workspace_dir ? "Custom directory configured" : "Default local directory"} |
            Backup Path: {runtime.has_custom_backup_dir ? "Custom directory configured" : "Default local directory"}
          </p>
        )}

        {backupResult && (
          <p role="status" style={{ marginTop: "0.5rem" }}>
            Backup created: <strong>{backupResult.filename}</strong> (
            {formatBackupSize(backupResult.size_bytes)}, {backupResult.asset_count} asset(s)).
          </p>
        )}
        {backupError && (
          <p role="alert" style={{ marginTop: "0.5rem" }}>
            Backup Error: {backupError}
          </p>
        )}

        <div style={{ marginTop: "0.75rem", fontSize: "0.9rem" }}>
          <strong>Persistent vs. Temporary Data:</strong>
          <ul style={{ margin: "0.35rem 0 0", paddingLeft: "1.2rem" }}>
            <li>
              <strong>Persisted Locally (SQLite):</strong> Student profile, preferences, curriculum
              progress, learning events, learning profile, code library snippets, and permanent topic
              chats.
            </li>
            <li>
              <strong>Temporary / In-Memory Only:</strong> Temporary Chat transcripts are never
              persisted unless you explicitly approve distilled learning insights.
            </li>
            <li>
              <strong>Browser Storage:</strong> Only your UI theme choice is stored in{" "}
              <code>localStorage</code>; no private code, chat text, or profile data is stored in
              browser storage.
            </li>
          </ul>
        </div>
      </div>
    </section>
  );
}
