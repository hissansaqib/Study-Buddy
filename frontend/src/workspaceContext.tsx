import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useReducer,
  useRef,
  type ReactNode,
} from "react";
import { checkLocalAiStatus, type AiStatusState } from "./aiStatus.ts";
import { resolveLegacyRedirect } from "./routes.ts";
import {
  DEFAULT_WORKSPACE_LAYOUT,
  loadWorkspaceLayout,
  saveWorkspaceLayout,
  type RightPanelTab,
} from "./workspaceLayout.ts";
import {
  createInitialWorkspaceState,
  normalizeWorkspaceLanguage,
  workspaceReducer,
  type CodingLanguage,
  type PendingAssessmentPrefill,
  type PendingPdfOpen,
  type PendingTutorTopic,
  type WorkspaceLanguage,
  type WorkspaceState,
} from "./workspaceState.ts";

export interface WorkspaceContextValue extends WorkspaceState {
  navigate: (path: string) => void;
  setLanguage: (language: WorkspaceLanguage) => void;
  setTopicSlug: (topicSlug: string | null) => void;
  setCustomTopicTitle: (title: string | null) => void;
  setConceptSlug: (conceptSlug: string | null) => void;
  setConversationId: (conversationId: string | null) => void;
  setPendingPdfOpen: (pending: PendingPdfOpen | null) => void;
  openPdfWorkspace: (pdfId: string, mode?: "read" | "split") => void;
  setPendingAssessmentPrefill: (pending: PendingAssessmentPrefill | null) => void;
  openAssessmentPrefill: (prefill: PendingAssessmentPrefill) => void;
  setPendingTutorTopic: (pending: PendingTutorTopic | null) => void;
  openTutorWithTopic: (topic: PendingTutorTopic) => void;
  bumpConversationRefresh: () => void;
  toggleLeftPanel: () => void;
  setLeftCollapsed: (collapsed: boolean) => void;
  setLeftWidth: (width: number) => void;
  toggleRightPanel: () => void;
  setRightCollapsed: (collapsed: boolean) => void;
  setRightWidth: (width: number) => void;
  setRightTab: (tab: RightPanelTab) => void;
  openRightPanelTab: (tab: RightPanelTab) => void;
  setCodingLanguage: (language: CodingLanguage) => void;
  setCodingCode: (language: CodingLanguage, code: string) => void;
  applyCodingHandoff: (handoff: {
    entryId?: string | null;
    language_slug: CodingLanguage;
    code: string;
    title: string;
  }) => void;
  setCodingEntrySaved: (
    language: CodingLanguage,
    entryId: string,
    title: string,
    savedCode: string,
  ) => void;
  resetCodingBuffer: (language: CodingLanguage) => void;
  setCodingStdin: (stdin: string) => void;
  setCodingSaveTitle: (title: string) => void;
  setMobileNavOpen: (open: boolean) => void;
  setMobileRightOpen: (open: boolean) => void;
  refreshAiStatus: () => Promise<void>;
}

const WorkspaceContext = createContext<WorkspaceContextValue | null>(null);

interface WorkspaceProviderProps {
  apiBase?: string;
  preferredLanguage?: string | null;
  children: ReactNode;
}

export function WorkspaceProvider({
  apiBase = "http://127.0.0.1:8000",
  preferredLanguage,
  children,
}: WorkspaceProviderProps) {
  const [state, dispatch] = useReducer(
    workspaceReducer,
    undefined,
    () =>
      createInitialWorkspaceState(
        typeof window !== "undefined" ? window.location.pathname : "/",
        {
          preferredLanguage: preferredLanguage ?? "python",
          viewportWidth: typeof window !== "undefined" ? window.innerWidth : 1280,
          viewportHeight: typeof window !== "undefined" ? window.innerHeight : 900,
          layout: loadWorkspaceLayout(),
        },
      ),
  );

  useEffect(() => {
    if (preferredLanguage) {
      dispatch({ type: "SET_LANGUAGE", language: normalizeWorkspaceLanguage(preferredLanguage) });
    }
  }, [preferredLanguage]);

  useEffect(() => {
    if (typeof window !== "undefined") {
      const redirect = resolveLegacyRedirect(window.location.pathname);
      if (redirect && window.location.pathname !== redirect) {
        window.history.replaceState({}, "", redirect);
      }
    }
    const onPopState = () => {
      const redirect = resolveLegacyRedirect(window.location.pathname);
      if (redirect && window.location.pathname !== redirect) {
        window.history.replaceState({}, "", redirect);
      }
      dispatch({ type: "NAVIGATE", pathname: window.location.pathname });
    };
    const onResize = () => {
      dispatch({ type: "SET_VIEWPORT", width: window.innerWidth, height: window.innerHeight });
    };
    window.addEventListener("popstate", onPopState);
    window.addEventListener("resize", onResize);
    return () => {
      window.removeEventListener("popstate", onPopState);
      window.removeEventListener("resize", onResize);
    };
  }, []);

  useEffect(() => {
    saveWorkspaceLayout({
      leftCollapsed: state.leftCollapsed,
      leftWidth: state.leftWidth,
      rightCollapsed: state.rightCollapsed,
      rightWidth: state.rightWidth,
      activeRightTab: state.activeRightTab,
      codingDrawerOpen: DEFAULT_WORKSPACE_LAYOUT.codingDrawerOpen,
      codingDrawerHeight: DEFAULT_WORKSPACE_LAYOUT.codingDrawerHeight,
      codingDrawerMaximized: DEFAULT_WORKSPACE_LAYOUT.codingDrawerMaximized,
    });
  }, [
    state.leftCollapsed,
    state.leftWidth,
    state.rightCollapsed,
    state.rightWidth,
    state.activeRightTab,
  ]);

  const navigate = useCallback((path: string) => {
    const target = resolveLegacyRedirect(path) ?? path;
    if (typeof window !== "undefined" && window.location.pathname !== target) {
      window.history.pushState({}, "", target);
    }
    dispatch({ type: "NAVIGATE", pathname: target });
  }, []);

  const setLanguage = useCallback((language: WorkspaceLanguage) => {
    dispatch({ type: "SET_LANGUAGE", language });
  }, []);

  const setTopicSlug = useCallback((topicSlug: string | null) => {
    dispatch({ type: "SET_TOPIC_SLUG", topicSlug });
  }, []);

  const setCustomTopicTitle = useCallback((title: string | null) => {
    dispatch({ type: "SET_CUSTOM_TOPIC_TITLE", title });
  }, []);

  const setConceptSlug = useCallback((conceptSlug: string | null) => {
    dispatch({ type: "SET_CONCEPT_SLUG", conceptSlug });
  }, []);

  const setConversationId = useCallback((conversationId: string | null) => {
    dispatch({ type: "SET_CONVERSATION_ID", conversationId });
  }, []);

  const setPendingPdfOpen = useCallback((pending: PendingPdfOpen | null) => {
    dispatch({ type: "SET_PENDING_PDF_OPEN", pending });
  }, []);

  const openPdfWorkspace = useCallback((pdfId: string, mode: "read" | "split" = "split") => {
    if (typeof window !== "undefined" && window.location.pathname !== "/pdfs") {
      window.history.pushState({}, "", "/pdfs");
    }
    dispatch({ type: "OPEN_PDF_WORKSPACE", pdfId, mode });
  }, []);

  const setPendingAssessmentPrefill = useCallback((pending: PendingAssessmentPrefill | null) => {
    dispatch({ type: "SET_PENDING_ASSESSMENT_PREFILL", pending });
  }, []);

  const openAssessmentPrefill = useCallback((prefill: PendingAssessmentPrefill) => {
    if (typeof window !== "undefined" && window.location.pathname !== "/assessments") {
      window.history.pushState({}, "", "/assessments");
    }
    dispatch({ type: "OPEN_ASSESSMENT_PREFILL", prefill });
  }, []);

  const setPendingTutorTopic = useCallback((pending: PendingTutorTopic | null) => {
    dispatch({ type: "SET_PENDING_TUTOR_TOPIC", pending });
  }, []);

  const openTutorWithTopic = useCallback((topic: PendingTutorTopic) => {
    if (typeof window !== "undefined" && window.location.pathname !== "/") {
      window.history.pushState({}, "", "/");
    }
    dispatch({ type: "OPEN_TUTOR_TOPIC", topic });
  }, []);

  const bumpConversationRefresh = useCallback(() => {
    dispatch({ type: "BUMP_CONVERSATION_REFRESH" });
  }, []);

  const toggleLeftPanel = useCallback(() => {
    dispatch({ type: "TOGGLE_LEFT_PANEL" });
  }, []);

  const setLeftCollapsed = useCallback((collapsed: boolean) => {
    dispatch({ type: "SET_LEFT_COLLAPSED", collapsed });
  }, []);

  const setLeftWidth = useCallback((width: number) => {
    dispatch({
      type: "SET_LEFT_WIDTH",
      width,
      viewportWidth: typeof window !== "undefined" ? window.innerWidth : undefined,
    });
  }, []);

  const toggleRightPanel = useCallback(() => {
    dispatch({ type: "TOGGLE_RIGHT_PANEL" });
  }, []);

  const setRightCollapsed = useCallback((collapsed: boolean) => {
    dispatch({ type: "SET_RIGHT_COLLAPSED", collapsed });
  }, []);

  const setRightWidth = useCallback((width: number) => {
    dispatch({
      type: "SET_RIGHT_WIDTH",
      width,
      viewportWidth: typeof window !== "undefined" ? window.innerWidth : undefined,
    });
  }, []);

  const setRightTab = useCallback((tab: RightPanelTab) => {
    dispatch({ type: "SET_RIGHT_TAB", tab });
  }, []);

  const openRightPanelTab = useCallback((tab: RightPanelTab) => {
    dispatch({ type: "OPEN_RIGHT_PANEL_TAB", tab });
  }, []);

  const setCodingLanguage = useCallback((language: CodingLanguage) => {
    dispatch({ type: "SET_CODING_LANGUAGE", language });
  }, []);

  const setCodingCode = useCallback((language: CodingLanguage, code: string) => {
    dispatch({ type: "SET_CODING_CODE", language, code });
  }, []);

  const applyCodingHandoff = useCallback(
    (handoff: {
      entryId?: string | null;
      language_slug: CodingLanguage;
      code: string;
      title: string;
    }) => {
      dispatch({
        type: "APPLY_CODING_HANDOFF",
        language: handoff.language_slug,
        code: handoff.code,
        title: handoff.title,
        entryId: handoff.entryId ?? null,
      });
    },
    [],
  );

  const setCodingEntrySaved = useCallback(
    (language: CodingLanguage, entryId: string, title: string, savedCode: string) => {
      dispatch({
        type: "SET_CODING_ENTRY_SAVED",
        language,
        entryId,
        title,
        savedCode,
      });
    },
    [],
  );

  const resetCodingBuffer = useCallback((language: CodingLanguage) => {
    dispatch({ type: "RESET_CODING_BUFFER", language });
  }, []);

  const setCodingStdin = useCallback((stdin: string) => {
    dispatch({ type: "SET_CODING_STDIN", stdin });
  }, []);

  const setCodingSaveTitle = useCallback((title: string) => {
    dispatch({ type: "SET_CODING_SAVE_TITLE", title });
  }, []);

  const setMobileNavOpen = useCallback((open: boolean) => {
    dispatch({ type: "SET_MOBILE_NAV_OPEN", open });
  }, []);

  const setMobileRightOpen = useCallback((open: boolean) => {
    dispatch({ type: "SET_MOBILE_RIGHT_OPEN", open });
  }, []);

  const aiCheckPromiseRef = useRef<Promise<AiStatusState> | null>(null);
  const isMountedRef = useRef<boolean>(true);

  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
    };
  }, []);

  const refreshAiStatus = useCallback(async () => {
    if (aiCheckPromiseRef.current) {
      return;
    }
    dispatch({ type: "SET_AI_STATUS_CHECKING" });
    const pending = checkLocalAiStatus(apiBase);
    aiCheckPromiseRef.current = pending;
    const resolved = await pending;
    aiCheckPromiseRef.current = null;
    if (isMountedRef.current) {
      dispatch({ type: "SET_AI_STATUS", status: resolved });
    }
  }, [apiBase]);

  useEffect(() => {
    void refreshAiStatus();
  }, [refreshAiStatus]);

  const value = useMemo<WorkspaceContextValue>(
    () => ({
      ...state,
      navigate,
      setLanguage,
      setTopicSlug,
      setCustomTopicTitle,
      setConceptSlug,
      setConversationId,
      setPendingPdfOpen,
      openPdfWorkspace,
      setPendingAssessmentPrefill,
      openAssessmentPrefill,
      setPendingTutorTopic,
      openTutorWithTopic,
      bumpConversationRefresh,
      toggleLeftPanel,
      setLeftCollapsed,
      setLeftWidth,
      toggleRightPanel,
      setRightCollapsed,
      setRightWidth,
      setRightTab,
      openRightPanelTab,
      setCodingLanguage,
      setCodingCode,
      applyCodingHandoff,
      setCodingEntrySaved,
      resetCodingBuffer,
      setCodingStdin,
      setCodingSaveTitle,
      setMobileNavOpen,
      setMobileRightOpen,
      refreshAiStatus,
    }),
    [
      state,
      navigate,
      setLanguage,
      setTopicSlug,
      setCustomTopicTitle,
      setConceptSlug,
      setConversationId,
      setPendingPdfOpen,
      openPdfWorkspace,
      setPendingAssessmentPrefill,
      openAssessmentPrefill,
      setPendingTutorTopic,
      openTutorWithTopic,
      bumpConversationRefresh,
      toggleLeftPanel,
      setLeftCollapsed,
      setLeftWidth,
      toggleRightPanel,
      setRightCollapsed,
      setRightWidth,
      setRightTab,
      openRightPanelTab,
      setCodingLanguage,
      setCodingCode,
      applyCodingHandoff,
      setCodingEntrySaved,
      resetCodingBuffer,
      setCodingStdin,
      setCodingSaveTitle,
      setMobileNavOpen,
      setMobileRightOpen,
      refreshAiStatus,
    ],
  );

  return <WorkspaceContext.Provider value={value}>{children}</WorkspaceContext.Provider>;
}

export function useWorkspace(): WorkspaceContextValue {
  const ctx = useContext(WorkspaceContext);
  if (!ctx) {
    throw new Error("useWorkspace must be used within a WorkspaceProvider.");
  }
  return ctx;
}
