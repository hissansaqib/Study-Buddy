import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useReducer,
  type ReactNode,
} from "react";
import {
  loadWorkspaceLayout,
  RIGHT_PANEL_DEFAULT,
  saveWorkspaceLayout,
} from "./workspaceLayout.ts";
import {
  createInitialWorkspaceState,
  normalizeWorkspaceLanguage,
  workspaceReducer,
  type WorkspaceLanguage,
  type WorkspaceState,
} from "./workspaceState.ts";

export interface WorkspaceContextValue extends WorkspaceState {
  navigate: (path: string) => void;
  setLanguage: (language: WorkspaceLanguage) => void;
  setTopicSlug: (topicSlug: string | null) => void;
  setConceptSlug: (conceptSlug: string | null) => void;
  toggleLeftPanel: () => void;
  setLeftCollapsed: (collapsed: boolean) => void;
  setLeftWidth: (width: number) => void;
  setMobileNavOpen: (open: boolean) => void;
}

const WorkspaceContext = createContext<WorkspaceContextValue | null>(null);

interface WorkspaceProviderProps {
  preferredLanguage?: string | null;
  children: ReactNode;
}

export function WorkspaceProvider({ preferredLanguage, children }: WorkspaceProviderProps) {
  const [state, dispatch] = useReducer(
    workspaceReducer,
    undefined,
    () =>
      createInitialWorkspaceState(
        typeof window !== "undefined" ? window.location.pathname : "/",
        {
          preferredLanguage: preferredLanguage ?? "python",
          viewportWidth: typeof window !== "undefined" ? window.innerWidth : 1280,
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
    const onPopState = () => {
      dispatch({ type: "NAVIGATE", pathname: window.location.pathname });
    };
    const onResize = () => {
      dispatch({ type: "SET_VIEWPORT", width: window.innerWidth });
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
      rightCollapsed: true,
      rightWidth: RIGHT_PANEL_DEFAULT,
    });
  }, [state.leftCollapsed, state.leftWidth]);

  const navigate = useCallback((path: string) => {
    if (typeof window !== "undefined" && window.location.pathname !== path) {
      window.history.pushState({}, "", path);
    }
    dispatch({ type: "NAVIGATE", pathname: path });
  }, []);

  const setLanguage = useCallback((language: WorkspaceLanguage) => {
    dispatch({ type: "SET_LANGUAGE", language });
  }, []);

  const setTopicSlug = useCallback((topicSlug: string | null) => {
    dispatch({ type: "SET_TOPIC_SLUG", topicSlug });
  }, []);

  const setConceptSlug = useCallback((conceptSlug: string | null) => {
    dispatch({ type: "SET_CONCEPT_SLUG", conceptSlug });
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

  const setMobileNavOpen = useCallback((open: boolean) => {
    dispatch({ type: "SET_MOBILE_NAV_OPEN", open });
  }, []);

  const value = useMemo<WorkspaceContextValue>(
    () => ({
      ...state,
      navigate,
      setLanguage,
      setTopicSlug,
      setConceptSlug,
      toggleLeftPanel,
      setLeftCollapsed,
      setLeftWidth,
      setMobileNavOpen,
    }),
    [
      state,
      navigate,
      setLanguage,
      setTopicSlug,
      setConceptSlug,
      toggleLeftPanel,
      setLeftCollapsed,
      setLeftWidth,
      setMobileNavOpen,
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
