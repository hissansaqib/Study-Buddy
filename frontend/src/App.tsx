import { useCallback, useEffect, useState } from "react";
import { getInitialTheme, resolveTheme, saveTheme, type Theme } from "./theme.ts";
import { StatusState } from "./components/StatusState.tsx";
import { SettingsPage } from "./components/SettingsPage.tsx";
import { TopicsPage } from "./components/TopicsPage.tsx";
import { TutorPage } from "./components/TutorPage.tsx";
import { ChatHistoryPage } from "./components/ChatHistoryPage.tsx";
import { TempChatPage } from "./components/TempChatPage.tsx";
import { ProfilePage } from "./components/ProfilePage.tsx";
import { RecommendationsPage } from "./components/RecommendationsPage.tsx";
import { CodingLabPage } from "./components/CodingLabPage.tsx";
import { CodeLibraryPage, type CodingLabHandoff } from "./components/CodeLibraryPage.tsx";
import { CrossLanguagePage } from "./components/CrossLanguagePage.tsx";
import { RevisionPage } from "./components/RevisionPage.tsx";
import { AnalyticsPage } from "./components/AnalyticsPage.tsx";
import { AssessmentsPage } from "./components/AssessmentsPage.tsx";
import { WorkspaceShell } from "./components/workspace/WorkspaceShell.tsx";
import { WorkspaceHomeView } from "./components/workspace/WorkspaceHomeView.tsx";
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
    activeMode,
    selectedTopicSlug,
    selectedConversationId,
    selectedLanguage,
    codingLanguage,
    codingBuffers,
    codingStdin,
    codingSaveTitle,
    setTopicSlug,
    setCustomTopicTitle,
    setConversationId,
    bumpConversationRefresh,
    setCodingDrawerOpen,
    setCodingLanguage,
    setCodingCode,
    applyCodingHandoff,
    setCodingStdin,
    setCodingSaveTitle,
    openRightPanelTab,
    navigate,
  } = useWorkspace();

  const handleOpenInCodingLab = (handoff: CodingLabHandoff) => {
    onOpenInCodingLab(handoff);
    if (activeMode !== "coding-lab") {
      setCodingDrawerOpen(true);
    }
  };

  return (
    <WorkspaceShell
      apiBase={API_BASE}
      theme={theme}
      onToggleTheme={onToggleTheme}
      backend={backend}
      onRetryBackend={onRetryInit}
      handoffCode={pendingLabHandoff}
      onConsumeHandoff={onConsumeHandoff}
      onOpenInCodingLab={handleOpenInCodingLab}
    >
      {activeRoute ? (
        activeRoute.path === "/" ? (
          <WorkspaceHomeView
            apiBase={API_BASE}
            backend={backend}
            student={student}
            onRetryBackend={onRetryInit}
          />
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
        ) : activeRoute.path === "/topics" ? (
          <TopicsPage
            apiBase={API_BASE}
            topicSlug={selectedTopicSlug}
            preferredLanguage={settings?.preferred_language ?? "python"}
            onNavigateTopic={(slug) => {
              const target = slug ? `/topics/${encodeURIComponent(slug)}` : "/topics";
              navigate(target);
            }}
            onCheckUnderstanding={(slug) => {
              setTopicSlug(slug);
              navigate("/assessments");
            }}
            onPracticeChallenge={(slug, lang) => {
              setTopicSlug(slug);
              if (lang === "python" || lang === "cpp" || lang === "java") {
                setCodingLanguage(lang);
              }
              setCodingDrawerOpen(true);
            }}
          />
        ) : activeRoute.path === "/cross-language" ? (
          <CrossLanguagePage
            apiBase={API_BASE}
            onOpenInCodingLab={handleOpenInCodingLab}
          />
        ) : activeRoute.path === "/tutor" ? (
          <TutorPage
            apiBase={API_BASE}
            settings={settings}
            workspaceLanguage={selectedLanguage}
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
            onReviewPrerequisite={(prereqSlug) => {
              setTopicSlug(prereqSlug);
              openRightPanelTab("revision");
            }}
            onOpenCrossLanguage={() => navigate("/cross-language")}
            onCheckUnderstanding={() => navigate("/assessments")}
          />
        ) : activeRoute.path === "/temp-chat" ? (
          <TempChatPage apiBase={API_BASE} />
        ) : activeRoute.path === "/profile" ? (
          <ProfilePage apiBase={API_BASE} />
        ) : activeRoute.path === "/recommendations" ? (
          <RecommendationsPage apiBase={API_BASE} />
        ) : activeRoute.path === "/coding-lab" ? (
          <CodingLabPage
            apiBase={API_BASE}
            topicSlug={selectedTopicSlug}
            conversationId={selectedConversationId}
            handoffCode={pendingLabHandoff}
            onConsumeHandoff={onConsumeHandoff}
            language={codingLanguage}
            onLanguageChange={setCodingLanguage}
            code={codingBuffers[codingLanguage]}
            onCodeChange={(next, lang) => setCodingCode(lang ?? codingLanguage, next)}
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
          />
        ) : activeRoute.path === "/revision" ? (
          <RevisionPage
            apiBase={API_BASE}
            onOpenInCodingLab={handleOpenInCodingLab}
          />
        ) : activeRoute.path === "/chat-history" ? (
          <ChatHistoryPage
            apiBase={API_BASE}
            initialConversationId={selectedConversationId}
            onSelectConversation={setConversationId}
            onConversationUpdated={(conv) => {
              setTopicSlug(conv.topic_slug ?? null);
              setCustomTopicTitle(conv.custom_topic_title ?? null);
              bumpConversationRefresh();
            }}
          />
        ) : activeRoute.path === "/analytics" ? (
          <AnalyticsPage apiBase={API_BASE} />
        ) : activeRoute.path === "/assessments" ? (
          <AssessmentsPage
            apiBase={API_BASE}
            defaultDifficulty={settings?.preferred_difficulty ?? "beginner"}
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
          actionLabel="Return to Workspace Home"
          onAction={() => navigate("/")}
        />
      )}
    </WorkspaceShell>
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
