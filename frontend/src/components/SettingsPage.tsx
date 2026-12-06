import { useEffect, useState, type FormEvent } from "react";
import type {
  DifficultyLevel,
  ExplanationStyle,
  ProgrammingLanguage,
  SettingsPatch,
  StudentSettings,
  ThemePreference,
} from "../api/client.ts";
import { StatusState } from "./StatusState.tsx";

interface SettingsPageProps {
  settings: StudentSettings | null;
  loading: boolean;
  error: string | null;
  onRetry: () => void;
  onSave: (patch: SettingsPatch) => Promise<void>;
}

export function SettingsPage({ settings, loading, error, onRetry, onSave }: SettingsPageProps) {
  const [theme, setTheme] = useState<ThemePreference>("system");
  const [style, setStyle] = useState<ExplanationStyle>("balanced");
  const [difficulty, setDifficulty] = useState<DifficultyLevel>("beginner");
  const [language, setLanguage] = useState<ProgrammingLanguage>("python");
  const [workspaceDir, setWorkspaceDir] = useState<string>("");
  const [backupDir, setBackupDir] = useState<string>("");

  const [saving, setSaving] = useState(false);
  const [saveMessage, setSaveMessage] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);

  useEffect(() => {
    if (!settings) return;
    setTheme(settings.theme);
    setStyle(settings.preferred_explanation_style);
    setDifficulty(settings.preferred_difficulty);
    setLanguage(settings.preferred_language);
    setWorkspaceDir(settings.workspace_dir ?? "");
    setBackupDir(settings.backup_dir ?? "");
  }, [settings]);

  if (loading && !settings) {
    return <StatusState variant="loading" title="Settings" message="Loading student settings..." />;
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
    setSaving(true);
    setSaveMessage(null);
    setSaveError(null);
    try {
      await onSave({
        theme,
        preferred_explanation_style: style,
        preferred_difficulty: difficulty,
        preferred_language: language,
        workspace_dir: workspaceDir.trim() === "" ? null : workspaceDir.trim(),
        backup_dir: backupDir.trim() === "" ? null : backupDir.trim(),
      });
      setSaveMessage("Settings saved.");
    } catch (err) {
      setSaveError(err instanceof Error ? err.message : "Failed to save settings.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <section className="panel" aria-label="Student Settings">
      <h2>Settings</h2>
      <p className="muted">Configure your local Study Buddy preferences.</p>

      <form onSubmit={handleSubmit} style={{ display: "grid", gap: "1rem", marginTop: "1rem" }}>
        <label>
          Theme
          <select value={theme} onChange={(e) => setTheme(e.target.value as ThemePreference)} style={{ display: "block", marginTop: "0.25rem", width: "100%", padding: "0.4rem" }}>
            <option value="system">System</option>
            <option value="light">Light</option>
            <option value="dark">Dark</option>
          </select>
        </label>

        <label>
          Explanation Style
          <select value={style} onChange={(e) => setStyle(e.target.value as ExplanationStyle)} style={{ display: "block", marginTop: "0.25rem", width: "100%", padding: "0.4rem" }}>
            <option value="concise">Concise</option>
            <option value="balanced">Balanced</option>
            <option value="detailed">Detailed</option>
          </select>
        </label>

        <label>
          Preferred Difficulty
          <select value={difficulty} onChange={(e) => setDifficulty(e.target.value as DifficultyLevel)} style={{ display: "block", marginTop: "0.25rem", width: "100%", padding: "0.4rem" }}>
            <option value="beginner">Beginner</option>
            <option value="intermediate">Intermediate</option>
            <option value="advanced">Advanced</option>
          </select>
        </label>

        <label>
          Preferred Language
          <select value={language} onChange={(e) => setLanguage(e.target.value as ProgrammingLanguage)} style={{ display: "block", marginTop: "0.25rem", width: "100%", padding: "0.4rem" }}>
            <option value="python">Python</option>
            <option value="cpp">C++</option>
          </select>
        </label>

        <label>
          Workspace Directory (Preference Only)
          <input
            type="text"
            value={workspaceDir}
            onChange={(e) => setWorkspaceDir(e.target.value)}
            placeholder="e.g. D:\StudyBuddyWorkspaces"
            style={{ display: "block", marginTop: "0.25rem", width: "100%", padding: "0.4rem" }}
          />
        </label>

        <label>
          Backup Directory (Preference Only)
          <input
            type="text"
            value={backupDir}
            onChange={(e) => setBackupDir(e.target.value)}
            placeholder="e.g. D:\StudyBuddyBackups"
            style={{ display: "block", marginTop: "0.25rem", width: "100%", padding: "0.4rem" }}
          />
        </label>

        <div>
          <button type="submit" className="theme-toggle" disabled={saving}>
            {saving ? "Saving..." : "Save Settings"}
          </button>
        </div>

        {saveMessage && <p role="status">{saveMessage}</p>}
        {saveError && <p role="alert">Error saving settings: {saveError}</p>}
      </form>
    </section>
  );
}
