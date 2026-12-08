import {
  checkingAiStatusState,
  type AiStatusState,
} from "./aiStatus.ts";
import {
  resolveWorkspaceLocation,
  type AppRoute,
  type WorkspaceMode,
} from "./routes.ts";
import {
  clampCodingDrawerHeight,
  clampLeftWidth,
  clampRightWidth,
  classifyViewport,
  CODING_DRAWER_DEFAULT_HEIGHT,
  DEFAULT_WORKSPACE_LAYOUT,
  LEFT_PANEL_DEFAULT,
  RIGHT_PANEL_DEFAULT,
  RIGHT_PANEL_TABS,
  type PersistedWorkspaceLayout,
  type RightPanelTab,
  type ViewportClass,
} from "./workspaceLayout.ts";

export type WorkspaceLanguage = "python" | "cpp" | "java" | "language-neutral";
export type CodingLanguage = "python" | "cpp" | "java";

export const CODING_STARTER_CODE: Record<CodingLanguage, string> = {
  python: 'def main():\n    print("Hello, Study Buddy!")\n\nif __name__ == "__main__":\n    main()\n',
  cpp: '#include <iostream>\n\nint main() {\n    std::cout << "Hello, Study Buddy!" << std::endl;\n    return 0;\n}\n',
  java: 'public class Main {\n    public static void main(String[] args) {\n        System.out.println("Hello, Study Buddy!");\n    }\n}\n',
};

export interface WorkspaceState {
  pathname: string;
  activeRoute: AppRoute | null;
  activeMode: WorkspaceMode | null;
  isCompatibilityRoute: boolean;
  selectedLanguage: WorkspaceLanguage;
  selectedTopicSlug: string | null;
  selectedCustomTopicTitle: string | null;
  selectedConceptSlug: string | null;
  selectedConversationId: string | null;
  conversationRefreshToken: number;
  leftCollapsed: boolean;
  leftWidth: number;
  rightCollapsed: boolean;
  rightWidth: number;
  activeRightTab: RightPanelTab;
  codingDrawerOpen: boolean;
  codingDrawerHeight: number;
  codingDrawerMaximized: boolean;
  codingLanguage: CodingLanguage;
  codingBuffers: Record<CodingLanguage, string>;
  codingStdin: string;
  codingSaveTitle: string;
  mobileNavOpen: boolean;
  mobileRightOpen: boolean;
  viewport: ViewportClass;
  aiStatus: AiStatusState;
}

export type WorkspaceAction =
  | { type: "NAVIGATE"; pathname: string }
  | { type: "SET_LANGUAGE"; language: WorkspaceLanguage }
  | { type: "SET_TOPIC_SLUG"; topicSlug: string | null }
  | { type: "SET_CUSTOM_TOPIC_TITLE"; title: string | null }
  | { type: "SET_CONCEPT_SLUG"; conceptSlug: string | null }
  | { type: "SET_CONVERSATION_ID"; conversationId: string | null }
  | { type: "BUMP_CONVERSATION_REFRESH" }
  | { type: "TOGGLE_LEFT_PANEL" }
  | { type: "SET_LEFT_COLLAPSED"; collapsed: boolean }
  | { type: "SET_LEFT_WIDTH"; width: number; viewportWidth?: number }
  | { type: "TOGGLE_RIGHT_PANEL" }
  | { type: "SET_RIGHT_COLLAPSED"; collapsed: boolean }
  | { type: "SET_RIGHT_WIDTH"; width: number; viewportWidth?: number }
  | { type: "SET_RIGHT_TAB"; tab: RightPanelTab }
  | { type: "OPEN_RIGHT_PANEL_TAB"; tab: RightPanelTab }
  | { type: "TOGGLE_CODING_DRAWER" }
  | { type: "SET_CODING_DRAWER_OPEN"; open: boolean }
  | { type: "SET_CODING_DRAWER_HEIGHT"; height: number; viewportHeight?: number }
  | { type: "TOGGLE_CODING_DRAWER_MAXIMIZED" }
  | { type: "SET_CODING_DRAWER_MAXIMIZED"; maximized: boolean }
  | { type: "SET_CODING_LANGUAGE"; language: CodingLanguage }
  | { type: "SET_CODING_CODE"; language: CodingLanguage; code: string }
  | { type: "APPLY_CODING_HANDOFF"; language: CodingLanguage; code: string; title: string }
  | { type: "SET_CODING_STDIN"; stdin: string }
  | { type: "SET_CODING_SAVE_TITLE"; title: string }
  | { type: "SET_MOBILE_NAV_OPEN"; open: boolean }
  | { type: "SET_MOBILE_RIGHT_OPEN"; open: boolean }
  | { type: "SET_VIEWPORT"; width: number; height?: number }
  | { type: "SET_AI_STATUS_CHECKING" }
  | { type: "SET_AI_STATUS"; status: AiStatusState };

export function normalizeWorkspaceLanguage(lang?: string | null): WorkspaceLanguage {
  if (lang === "python" || lang === "cpp" || lang === "java") {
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
    viewportHeight?: number;
    layout?: Partial<PersistedWorkspaceLayout>;
  },
): WorkspaceState {
  const resolved = resolveWorkspaceLocation(pathname);
  const viewportWidth = options?.viewportWidth ?? 1280;
  const viewportHeight = options?.viewportHeight;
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
  const selectedLanguage = normalizeWorkspaceLanguage(options?.preferredLanguage ?? "python");
  const codingLanguage: CodingLanguage =
    selectedLanguage === "cpp" || selectedLanguage === "java" ? selectedLanguage : "python";
  return {
    pathname: resolved.normalizedPath,
    activeRoute: resolved.route,
    activeMode: resolved.mode,
    isCompatibilityRoute: resolved.isCompatibilityRoute,
    selectedLanguage,
    selectedTopicSlug: resolved.topicSlug,
    selectedCustomTopicTitle: null,
    selectedConceptSlug: null,
    selectedConversationId: null,
    conversationRefreshToken: 0,
    leftCollapsed,
    leftWidth,
    rightCollapsed,
    rightWidth,
    activeRightTab: options?.layout?.activeRightTab ?? DEFAULT_WORKSPACE_LAYOUT.activeRightTab,
    codingDrawerOpen: options?.layout?.codingDrawerOpen ?? DEFAULT_WORKSPACE_LAYOUT.codingDrawerOpen,
    codingDrawerHeight: clampCodingDrawerHeight(
      options?.layout?.codingDrawerHeight ?? CODING_DRAWER_DEFAULT_HEIGHT,
      viewportHeight,
    ),
    codingDrawerMaximized:
      options?.layout?.codingDrawerMaximized ?? DEFAULT_WORKSPACE_LAYOUT.codingDrawerMaximized,
    codingLanguage,
    codingBuffers: { ...CODING_STARTER_CODE },
    codingStdin: "",
    codingSaveTitle: "",
    mobileNavOpen: false,
    mobileRightOpen: false,
    viewport,
    aiStatus: checkingAiStatusState(),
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
      return {
        ...state,
        selectedLanguage: action.language,
        codingLanguage:
          action.language === "python" || action.language === "cpp" || action.language === "java"
            ? action.language
            : state.codingLanguage,
      };
    case "SET_TOPIC_SLUG":
      return { ...state, selectedTopicSlug: action.topicSlug };
    case "SET_CUSTOM_TOPIC_TITLE":
      return { ...state, selectedCustomTopicTitle: action.title };
    case "SET_CONCEPT_SLUG":
      return { ...state, selectedConceptSlug: action.conceptSlug };
    case "SET_CONVERSATION_ID":
      return { ...state, selectedConversationId: action.conversationId };
    case "BUMP_CONVERSATION_REFRESH":
      return { ...state, conversationRefreshToken: state.conversationRefreshToken + 1 };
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
    case "TOGGLE_CODING_DRAWER":
      return {
        ...state,
        codingDrawerOpen: !state.codingDrawerOpen,
        codingDrawerMaximized: state.codingDrawerOpen ? false : state.codingDrawerMaximized,
      };
    case "SET_CODING_DRAWER_OPEN":
      return {
        ...state,
        codingDrawerOpen: action.open,
        codingDrawerMaximized: action.open ? state.codingDrawerMaximized : false,
      };
    case "SET_CODING_DRAWER_HEIGHT":
      return {
        ...state,
        codingDrawerHeight: clampCodingDrawerHeight(action.height, action.viewportHeight),
      };
    case "TOGGLE_CODING_DRAWER_MAXIMIZED":
      return {
        ...state,
        codingDrawerOpen: true,
        codingDrawerMaximized: !state.codingDrawerMaximized,
      };
    case "SET_CODING_DRAWER_MAXIMIZED":
      return {
        ...state,
        codingDrawerMaximized: action.maximized,
      };
    case "SET_CODING_LANGUAGE":
      return {
        ...state,
        codingLanguage: action.language,
      };
    case "SET_CODING_CODE":
      return {
        ...state,
        codingBuffers: {
          ...state.codingBuffers,
          [action.language]: action.code,
        },
      };
    case "APPLY_CODING_HANDOFF":
      return {
        ...state,
        codingLanguage: action.language,
        codingBuffers: {
          ...state.codingBuffers,
          [action.language]: action.code,
        },
        codingSaveTitle: action.title,
      };
    case "SET_CODING_STDIN":
      return {
        ...state,
        codingStdin: action.stdin,
      };
    case "SET_CODING_SAVE_TITLE":
      return {
        ...state,
        codingSaveTitle: action.title,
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
        codingDrawerHeight: clampCodingDrawerHeight(state.codingDrawerHeight, action.height),
      };
    }
    case "SET_AI_STATUS_CHECKING":
      return {
        ...state,
        aiStatus: checkingAiStatusState(state.aiStatus),
      };
    case "SET_AI_STATUS":
      return {
        ...state,
        aiStatus: action.status,
      };
    default:
      return state;
  }
}
