import { useCallback, useEffect, useState } from "react";
import { getInitialTheme, resolveTheme, saveTheme, type Theme } from "./theme.ts";
import { StatusState } from "./components/StatusState.tsx";
import { SettingsPage } from "./components/SettingsPage.tsx";
import { TutorPage } from "./components/TutorPage.tsx";
import { ChatHistoryPage } from "./components/ChatHistoryPage.tsx";
import { PdfWorkspacePage } from "./components/PdfWorkspacePage.tsx";
import { CodingLabPage } from "./components/CodingLabPage.tsx";
import { CodeLibraryPage, type CodingLabHandoff } from "./components/CodeLibraryPage.tsx";
import { AnalyticsPage } from "./components/AnalyticsPage.tsx";
import { AssessmentsPage } from "./components/AssessmentsPage.tsx";
import { WeaknessLabPage } from "./components/WeaknessLabPage.tsx";
import { WorkspaceShell } from "./components/workspace/WorkspaceShell.tsx";
import { TutorStreamProvider } from "./context/TutorStreamContext.tsx";
import { WorkspaceProvider, useWorkspace } from "./workspaceContext.tsx";
import {
  ensureLocalStudentAndSettings,
  patchSettings,
  type SettingsPatch,
  type StudentProfile,
  type StudentSettings,
} from "./api/client.ts";
import {
  loadingBackendState,
  offlineBackendState,
  onlineBackendState,
  type BackendState,
  type HealthResponse,
} from "./healthState.ts";

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000";

interface AppWorkspaceContentProps {
  theme: Theme;
  onToggleTheme: () => void;
  backend: BackendState;
  student: StudentProfile | null;
  settings: StudentSettings | null;
  settingsLoading: boolean;
  settingsError: string | null;
  pendingLabHandoff: CodingLabHandoff | null;
  onConsumeHandoff: () => void;
  onOpenInCodingLab: (handoff: CodingLabHandoff) => void;
  onRetryInit: () => void;
  onSaveSettings: (patch: SettingsPatch) => Promise<void>;
  onStudentUpdated: (updated: StudentProfile) => void;
  onSettingsUpdated: (updated: StudentSettings) => void;
}

function AppWorkspaceContent({
  theme,
  onToggleTheme,
  backend,
  student,
  settings,
  settingsLoading,
  settingsError,
  pendingLabHandoff,
  onConsumeHandoff,
  onOpenInCodingLab,
  onRetryInit,
  onSaveSettings,
  onStudentUpdated,
  onSettingsUpdated,
}: AppWorkspaceContentProps) {
  const {
    pathname,
    activeRoute,
    selectedTopicSlug,
    selectedConversationId,
    pendingPdfOpen,
    pendingTutorTopic,
    selectedLanguage,
    codingLanguage,
    codingBuffers,
    codingMeta,
    codingStdin,
    codingSaveTitle,
    setTopicSlug,
    setCustomTopicTitle,
    setConversationId,
    setPendingPdfOpen,
    setPendingTutorTopic,
    openPdfWorkspace,
    bumpConversationRefresh,
    setCodingLanguage,
    setCodingCode,
    applyCodingHandoff,
    setCodingEntrySaved,
    resetCodingBuffer,
    setCodingStdin,
    setCodingSaveTitle,
    navigate,
  } = useWorkspace();

  const handleOpenInCodingLab = (handoff: CodingLabHandoff) => {
    applyCodingHandoff(handoff);
    navigate("/coding-lab");
  };

  return (
    <TutorStreamProvider
      apiBase={API_BASE}
      onStreamComplete={() => bumpConversationRefresh()}
    >
      <WorkspaceShell
        apiBase={API_BASE}
        theme={theme}
        onToggleTheme={onToggleTheme}
        backend={backend}
        onRetryBackend={onRetryInit}
      >
      {activeRoute ? (
        activeRoute.path === "/" ? (
          <TutorPage
            apiBase={API_BASE}
            settings={settings}
            workspaceLanguage={selectedLanguage}
            activeConversationId={selectedConversationId}
            pendingTutorTopic={pendingTutorTopic}
            onConsumePendingTutorTopic={() => setPendingTutorTopic(null)}
            onSelectConversation={setConversationId}
            onTopicChange={setTopicSlug}
            onConversationCreated={(conv) => {
              setConversationId(conv.id);
              setTopicSlug(conv.topic_slug ?? null);
              setCustomTopicTitle(conv.custom_topic_title ?? null);
              bumpConversationRefresh();
            }}
            onConversationUpdated={(conv) => {
              setTopicSlug(conv.topic_slug ?? null);
              setCustomTopicTitle(conv.custom_topic_title ?? null);
              bumpConversationRefresh();
            }}
            onCheckUnderstanding={() => navigate("/assessments")}
          />
        ) : activeRoute.path === "/chat-history" ? (
          <ChatHistoryPage
            apiBase={API_BASE}
            initialConversationId={selectedConversationId}
            onSelectConversation={setConversationId}
            onOpenConversation={(id) => {
              setConversationId(id);
              navigate("/");
            }}
            onOpenPdfConversation={(pdfId) => openPdfWorkspace(pdfId, "split")}
            onManagePdfs={() => navigate("/pdfs")}
            onConversationUpdated={(conv) => {
              setTopicSlug(conv.topic_slug ?? null);
              setCustomTopicTitle(conv.custom_topic_title ?? null);
              bumpConversationRefresh();
            }}
          />
        ) : activeRoute.path === "/pdfs" ? (
          <PdfWorkspacePage
            apiBase={API_BASE}
            pendingOpen={pendingPdfOpen}
            onConsumePendingOpen={() => setPendingPdfOpen(null)}
            onPdfDeleted={(convId) => {
              if (convId && selectedConversationId === convId) {
                setConversationId(null);
              }
              bumpConversationRefresh();
            }}
          />
        ) : activeRoute.path === "/assessments" ? (
          <AssessmentsPage
            apiBase={API_BASE}
            defaultDifficulty={settings?.preferred_difficulty ?? "beginner"}
          />
        ) : activeRoute.path === "/weakness-lab" ? (
          <WeaknessLabPage
            apiBase={API_BASE}
            theme={theme}
            workspaceLanguage={selectedLanguage}
            onNavigate={navigate}
          />
        ) : activeRoute.path === "/coding-lab" ? (
          <CodingLabPage
            apiBase={API_BASE}
            theme={theme}
            handoffCode={pendingLabHandoff}
            onConsumeHandoff={onConsumeHandoff}
            language={codingLanguage}
            onLanguageChange={setCodingLanguage}
            code={codingBuffers[codingLanguage]}
            onCodeChange={(next, lang) => setCodingCode(lang ?? codingLanguage, next)}
            codingMeta={codingMeta[codingLanguage]}
            onEntrySaved={setCodingEntrySaved}
            onResetBuffer={resetCodingBuffer}
            onApplyHandoff={applyCodingHandoff}
            stdin={codingStdin}
            onStdinChange={setCodingStdin}
            saveTitle={codingSaveTitle}
            onSaveTitleChange={setCodingSaveTitle}
          />
        ) : activeRoute.path === "/code-library" ? (
          <CodeLibraryPage
            apiBase={API_BASE}
            onOpenInCodingLab={handleOpenInCodingLab}
            onOpenCodingLab={() => navigate("/coding-lab")}
          />
        ) : activeRoute.path === "/analytics" ? (
          <AnalyticsPage apiBase={API_BASE} />
        ) : activeRoute.path === "/settings" ? (
          <SettingsPage
            apiBase={API_BASE}
            student={student}
            settings={settings}
            loading={settingsLoading}
            error={settingsError}
            onRetry={onRetryInit}
            onSave={onSaveSettings}
            onStudentUpdated={onStudentUpdated}
            onSettingsUpdated={onSettingsUpdated}
          />
        ) : (
          <StatusState
            variant="empty"
            title={activeRoute.label}
            message={activeRoute.description}
          />
        )
      ) : (
        <StatusState
          variant="not-found"
          title="404 — Page Not Found"
          message={`No route matches "${pathname}".`}
          actionLabel="Return to AI Tutor"
          onAction={() => navigate("/")}
        />
      )}
      </WorkspaceShell>
    </TutorStreamProvider>
  );
}

export default function App() {
  const [theme, setTheme] = useState<Theme>(() => getInitialTheme());
  const [backend, setBackend] = useState<BackendState>(() => loadingBackendState());
  const [student, setStudent] = useState<StudentProfile | null>(null);
  const [settings, setSettings] = useState<StudentSettings | null>(null);
  const [pendingLabHandoff, setPendingLabHandoff] = useState<CodingLabHandoff | null>(null);
  const [settingsLoading, setSettingsLoading] = useState<boolean>(true);
  const [settingsError, setSettingsError] = useState<string | null>(null);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    saveTheme(theme);
  }, [theme]);

  const initializeApp = useCallback(async () => {
    setBackend(loadingBackendState());
    setSettingsLoading(true);
    setSettingsError(null);
    try {
      const healthRes = await fetch(`${API_BASE}/api/health`);
      if (!healthRes.ok) throw new Error(`HTTP ${healthRes.status}`);
      const healthData = (await healthRes.json()) as HealthResponse;
      setBackend(onlineBackendState(healthData));

      const { student: loadedStudent, settings: loaded } = await ensureLocalStudentAndSettings(API_BASE);
      setStudent(loadedStudent);
      setSettings(loaded);
      setTheme(resolveTheme(loaded.theme));
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Network error";
      setBackend(offlineBackendState(msg));
      setSettingsError(msg);
    } finally {
      setSettingsLoading(false);
    }
  }, []);

  useEffect(() => {
    void initializeApp();
  }, [initializeApp]);

  const handleSaveSettings = async (patch: SettingsPatch) => {
    const updated = await patchSettings(patch, API_BASE);
    setSettings(updated);
    setTheme(resolveTheme(updated.theme));
  };

  const toggleTheme = async () => {
    const next: Theme = theme === "dark" ? "light" : "dark";
    setTheme(next);
    if (settings) {
      try {
        const updated = await patchSettings({ theme: next }, API_BASE);
        setSettings(updated);
      } catch {
        // Keep local theme if backend is temporarily unreachable
      }
    }
  };

  return (
    <WorkspaceProvider apiBase={API_BASE} preferredLanguage={settings?.preferred_language}>
      <AppWorkspaceContent
        theme={theme}
        onToggleTheme={() => void toggleTheme()}
        backend={backend}
        student={student}
        settings={settings}
        settingsLoading={settingsLoading}
        settingsError={settingsError}
        pendingLabHandoff={pendingLabHandoff}
        onConsumeHandoff={() => setPendingLabHandoff(null)}
        onOpenInCodingLab={(handoff) => setPendingLabHandoff(handoff)}
        onRetryInit={() => void initializeApp()}
        onSaveSettings={handleSaveSettings}
        onStudentUpdated={(updated) => setStudent(updated)}
        onSettingsUpdated={(updated) => {
          setSettings(updated);
          setTheme(resolveTheme(updated.theme));
        }}
      />
    </WorkspaceProvider>
  );
}
