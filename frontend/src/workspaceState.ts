import {
  resolveWorkspaceLocation,
  type AppRoute,
  type WorkspaceMode,
} from "./routes.ts";
import {
  clampLeftWidth,
  classifyViewport,
  LEFT_PANEL_DEFAULT,
  type PersistedWorkspaceLayout,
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
  mobileNavOpen: boolean;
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
  | { type: "SET_MOBILE_NAV_OPEN"; open: boolean }
  | { type: "SET_VIEWPORT"; width: number };

export function normalizeWorkspaceLanguage(lang?: string | null): WorkspaceLanguage {
  if (lang === "python" || lang === "cpp") {
    return lang;
  }
  return "language-neutral";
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
  return {
    pathname: resolved.normalizedPath,
    activeRoute: resolved.route,
    activeMode: resolved.mode,
    isCompatibilityRoute: resolved.isCompatibilityRoute,
    selectedLanguage: normalizeWorkspaceLanguage(options?.preferredLanguage ?? "python"),
    selectedTopicSlug: resolved.topicSlug,
    selectedConceptSlug: null,
    leftCollapsed: options?.layout?.leftCollapsed ?? false,
    leftWidth: clampLeftWidth(
      options?.layout?.leftWidth ?? LEFT_PANEL_DEFAULT,
      viewport === "mobile" ? undefined : viewportWidth,
    ),
    mobileNavOpen: false,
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
      };
    }
    case "SET_LANGUAGE":
      return { ...state, selectedLanguage: action.language };
    case "SET_TOPIC_SLUG":
      return { ...state, selectedTopicSlug: action.topicSlug };
    case "SET_CONCEPT_SLUG":
      return { ...state, selectedConceptSlug: action.conceptSlug };
    case "TOGGLE_LEFT_PANEL":
      if (state.viewport === "mobile") {
        return { ...state, mobileNavOpen: !state.mobileNavOpen };
      }
      return { ...state, leftCollapsed: !state.leftCollapsed };
    case "SET_LEFT_COLLAPSED":
      return { ...state, leftCollapsed: action.collapsed };
    case "SET_LEFT_WIDTH":
      return {
        ...state,
        leftWidth: clampLeftWidth(action.width, action.viewportWidth),
      };
    case "SET_MOBILE_NAV_OPEN":
      return { ...state, mobileNavOpen: action.open };
    case "SET_VIEWPORT": {
      const nextViewport = classifyViewport(action.width);
      return {
        ...state,
        viewport: nextViewport,
        mobileNavOpen: nextViewport === "mobile" ? state.mobileNavOpen : false,
        leftWidth:
          nextViewport === "mobile"
            ? state.leftWidth
            : clampLeftWidth(state.leftWidth, action.width),
      };
    }
    default:
      return state;
  }
}
