import {
  resolveWorkspaceLocation,
  type AppRoute,
  type WorkspaceMode,
} from "./routes.ts";
import {
  clampLeftWidth,
  clampRightWidth,
  classifyViewport,
  DEFAULT_WORKSPACE_LAYOUT,
  LEFT_PANEL_DEFAULT,
  RIGHT_PANEL_DEFAULT,
  RIGHT_PANEL_TABS,
  type PersistedWorkspaceLayout,
  type RightPanelTab,
  type ViewportClass,
} from "./workspaceLayout.ts";

export type WorkspaceLanguage = "python" | "cpp" | "language-neutral";

export interface WorkspaceState {
  pathname: string;
  activeRoute: AppRoute | null;
  activeMode: WorkspaceMode | null;
  isCompatibilityRoute: boolean;
  selectedLanguage: WorkspaceLanguage;
  selectedTopicSlug: string | null;
  selectedConceptSlug: string | null;
  leftCollapsed: boolean;
  leftWidth: number;
  rightCollapsed: boolean;
  rightWidth: number;
  activeRightTab: RightPanelTab;
  mobileNavOpen: boolean;
  mobileRightOpen: boolean;
  viewport: ViewportClass;
}

export type WorkspaceAction =
  | { type: "NAVIGATE"; pathname: string }
  | { type: "SET_LANGUAGE"; language: WorkspaceLanguage }
  | { type: "SET_TOPIC_SLUG"; topicSlug: string | null }
  | { type: "SET_CONCEPT_SLUG"; conceptSlug: string | null }
  | { type: "TOGGLE_LEFT_PANEL" }
  | { type: "SET_LEFT_COLLAPSED"; collapsed: boolean }
  | { type: "SET_LEFT_WIDTH"; width: number; viewportWidth?: number }
  | { type: "TOGGLE_RIGHT_PANEL" }
  | { type: "SET_RIGHT_COLLAPSED"; collapsed: boolean }
  | { type: "SET_RIGHT_WIDTH"; width: number; viewportWidth?: number }
  | { type: "SET_RIGHT_TAB"; tab: RightPanelTab }
  | { type: "OPEN_RIGHT_PANEL_TAB"; tab: RightPanelTab }
  | { type: "SET_MOBILE_NAV_OPEN"; open: boolean }
  | { type: "SET_MOBILE_RIGHT_OPEN"; open: boolean }
  | { type: "SET_VIEWPORT"; width: number };

export function normalizeWorkspaceLanguage(lang?: string | null): WorkspaceLanguage {
  if (lang === "python" || lang === "cpp") {
    return lang;
  }
  return "language-neutral";
}

export function getNextRightTab(current: RightPanelTab, key: string): RightPanelTab | null {
  const ids = RIGHT_PANEL_TABS.map((t) => t.id);
  const idx = ids.indexOf(current);
  if (idx === -1) return null;
  if (key === "ArrowRight") {
    return ids[(idx + 1) % ids.length];
  }
  if (key === "ArrowLeft") {
    return ids[(idx - 1 + ids.length) % ids.length];
  }
  if (key === "Home") {
    return ids[0];
  }
  if (key === "End") {
    return ids[ids.length - 1];
  }
  return null;
}

export function createInitialWorkspaceState(
  pathname: string,
  options?: {
    preferredLanguage?: string | null;
    viewportWidth?: number;
    layout?: Partial<PersistedWorkspaceLayout>;
  },
): WorkspaceState {
  const resolved = resolveWorkspaceLocation(pathname);
  const viewportWidth = options?.viewportWidth ?? 1280;
  const viewport = classifyViewport(viewportWidth);
  const leftCollapsed = options?.layout?.leftCollapsed ?? DEFAULT_WORKSPACE_LAYOUT.leftCollapsed;
  let rightCollapsed = options?.layout?.rightCollapsed ?? DEFAULT_WORKSPACE_LAYOUT.rightCollapsed;
  // On tablet, keep at most 2 panes open (Center + either Left or Right).
  if (viewport === "tablet" && !leftCollapsed && !rightCollapsed) {
    rightCollapsed = true;
  }
  const leftWidth = clampLeftWidth(
    options?.layout?.leftWidth ?? LEFT_PANEL_DEFAULT,
    viewport === "mobile" ? undefined : viewportWidth,
  );
  const rightWidth = clampRightWidth(
    options?.layout?.rightWidth ?? RIGHT_PANEL_DEFAULT,
    viewport === "mobile" ? undefined : viewportWidth,
    leftCollapsed ? 0 : leftWidth,
  );
  return {
    pathname: resolved.normalizedPath,
    activeRoute: resolved.route,
    activeMode: resolved.mode,
    isCompatibilityRoute: resolved.isCompatibilityRoute,
    selectedLanguage: normalizeWorkspaceLanguage(options?.preferredLanguage ?? "python"),
    selectedTopicSlug: resolved.topicSlug,
    selectedConceptSlug: null,
    leftCollapsed,
    leftWidth,
    rightCollapsed,
    rightWidth,
    activeRightTab: options?.layout?.activeRightTab ?? DEFAULT_WORKSPACE_LAYOUT.activeRightTab,
    mobileNavOpen: false,
    mobileRightOpen: false,
    viewport,
  };
}

export function workspaceReducer(state: WorkspaceState, action: WorkspaceAction): WorkspaceState {
  switch (action.type) {
    case "NAVIGATE": {
      const resolved = resolveWorkspaceLocation(action.pathname);
      return {
        ...state,
        pathname: resolved.normalizedPath,
        activeRoute: resolved.route,
        activeMode: resolved.mode,
        isCompatibilityRoute: resolved.isCompatibilityRoute,
        selectedTopicSlug: resolved.topicSlug ?? (resolved.mode === "topics" ? null : state.selectedTopicSlug),
        mobileNavOpen: false,
        mobileRightOpen: false,
      };
    }
    case "SET_LANGUAGE":
      return { ...state, selectedLanguage: action.language };
    case "SET_TOPIC_SLUG":
      return { ...state, selectedTopicSlug: action.topicSlug };
    case "SET_CONCEPT_SLUG":
      return { ...state, selectedConceptSlug: action.conceptSlug };
    case "TOGGLE_LEFT_PANEL": {
      if (state.viewport === "mobile") {
        const nextOpen = !state.mobileNavOpen;
        return {
          ...state,
          mobileNavOpen: nextOpen,
          mobileRightOpen: nextOpen ? false : state.mobileRightOpen,
        };
      }
      const nextCollapsed = !state.leftCollapsed;
      return {
        ...state,
        leftCollapsed: nextCollapsed,
        rightCollapsed: state.viewport === "tablet" && !nextCollapsed ? true : state.rightCollapsed,
      };
    }
    case "SET_LEFT_COLLAPSED":
      return {
        ...state,
        leftCollapsed: action.collapsed,
        rightCollapsed: state.viewport === "tablet" && !action.collapsed ? true : state.rightCollapsed,
      };
    case "SET_LEFT_WIDTH":
      return {
        ...state,
        leftWidth: clampLeftWidth(
          action.width,
          action.viewportWidth,
          state.rightCollapsed || state.viewport !== "desktop" ? 0 : state.rightWidth,
        ),
      };
    case "TOGGLE_RIGHT_PANEL": {
      if (state.viewport === "mobile") {
        const nextOpen = !state.mobileRightOpen;
        return {
          ...state,
          mobileRightOpen: nextOpen,
          mobileNavOpen: nextOpen ? false : state.mobileNavOpen,
        };
      }
      const nextCollapsed = !state.rightCollapsed;
      return {
        ...state,
        rightCollapsed: nextCollapsed,
        leftCollapsed: state.viewport === "tablet" && !nextCollapsed ? true : state.leftCollapsed,
      };
    }
    case "SET_RIGHT_COLLAPSED":
      return {
        ...state,
        rightCollapsed: action.collapsed,
        leftCollapsed: state.viewport === "tablet" && !action.collapsed ? true : state.leftCollapsed,
      };
    case "SET_RIGHT_WIDTH":
      return {
        ...state,
        rightWidth: clampRightWidth(
          action.width,
          action.viewportWidth,
          state.leftCollapsed || state.viewport !== "desktop" ? 0 : state.leftWidth,
        ),
      };
    case "SET_RIGHT_TAB":
      return {
        ...state,
        activeRightTab: action.tab,
      };
    case "OPEN_RIGHT_PANEL_TAB":
      if (state.viewport === "mobile") {
        return {
          ...state,
          activeRightTab: action.tab,
          mobileRightOpen: true,
          mobileNavOpen: false,
        };
      }
      return {
        ...state,
        activeRightTab: action.tab,
        rightCollapsed: false,
        leftCollapsed: state.viewport === "tablet" ? true : state.leftCollapsed,
      };
    case "SET_MOBILE_NAV_OPEN":
      return {
        ...state,
        mobileNavOpen: action.open,
        mobileRightOpen: action.open ? false : state.mobileRightOpen,
      };
    case "SET_MOBILE_RIGHT_OPEN":
      return {
        ...state,
        mobileRightOpen: action.open,
        mobileNavOpen: action.open ? false : state.mobileNavOpen,
      };
    case "SET_VIEWPORT": {
      const nextViewport = classifyViewport(action.width);
      const nextRightCollapsed =
        nextViewport === "tablet" && !state.leftCollapsed ? true : state.rightCollapsed;
      return {
        ...state,
        viewport: nextViewport,
        rightCollapsed: nextRightCollapsed,
        mobileNavOpen: nextViewport === "mobile" ? state.mobileNavOpen : false,
        mobileRightOpen: nextViewport === "mobile" ? state.mobileRightOpen : false,
        leftWidth:
          nextViewport === "mobile"
            ? state.leftWidth
            : clampLeftWidth(state.leftWidth, action.width, nextRightCollapsed ? 0 : state.rightWidth),
        rightWidth:
          nextViewport === "mobile"
            ? state.rightWidth
            : clampRightWidth(state.rightWidth, action.width, state.leftCollapsed ? 0 : state.leftWidth),
      };
    }
    default:
      return state;
  }
}
