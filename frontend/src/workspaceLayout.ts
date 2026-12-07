export const WORKSPACE_LAYOUT_STORAGE_KEY = "study-buddy-workspace-layout";

export const LEFT_PANEL_MIN = 220;
export const LEFT_PANEL_MAX = 360;
export const LEFT_PANEL_DEFAULT = 264;

export const RIGHT_PANEL_MIN = 280;
export const RIGHT_PANEL_MAX = 420;
export const RIGHT_PANEL_DEFAULT = 320;

export const CENTER_PANEL_MIN = 420;

export const BREAKPOINT_DESKTOP = 1280;
export const BREAKPOINT_TABLET = 900;

export type ViewportClass = "desktop" | "tablet" | "mobile";
export type RightPanelTab = "temp-chat" | "profile" | "hints" | "revision";

export const RIGHT_PANEL_TABS: ReadonlyArray<{ id: RightPanelTab; label: string; shortLabel: string }> = [
  { id: "temp-chat", label: "Temporary Chat", shortLabel: "Temp Chat" },
  { id: "profile", label: "Learning Profile", shortLabel: "Profile" },
  { id: "hints", label: "Hints", shortLabel: "Hints" },
  { id: "revision", label: "Quick Revision", shortLabel: "Revision" },
];

export function isRightPanelTab(value: unknown): value is RightPanelTab {
  return value === "temp-chat" || value === "profile" || value === "hints" || value === "revision";
}

export interface PersistedWorkspaceLayout {
  leftCollapsed: boolean;
  leftWidth: number;
  rightCollapsed: boolean;
  rightWidth: number;
  activeRightTab: RightPanelTab;
}

export const DEFAULT_WORKSPACE_LAYOUT: PersistedWorkspaceLayout = {
  leftCollapsed: false,
  leftWidth: LEFT_PANEL_DEFAULT,
  rightCollapsed: true,
  rightWidth: RIGHT_PANEL_DEFAULT,
  activeRightTab: "temp-chat",
};

export function classifyViewport(width: number): ViewportClass {
  if (!Number.isFinite(width) || width < BREAKPOINT_TABLET) {
    return "mobile";
  }
  if (width < BREAKPOINT_DESKTOP) {
    return "tablet";
  }
  return "desktop";
}

export function clampLeftWidth(
  width: number,
  viewportWidth?: number,
  rightOccupiedWidth: number = 0,
): number {
  const safeWidth = Number.isFinite(width) ? Math.round(width) : LEFT_PANEL_DEFAULT;
  let maxAllowed = LEFT_PANEL_MAX;
  if (typeof viewportWidth === "number" && Number.isFinite(viewportWidth)) {
    const budget = viewportWidth - CENTER_PANEL_MIN - Math.max(0, rightOccupiedWidth);
    maxAllowed = Math.max(LEFT_PANEL_MIN, Math.min(LEFT_PANEL_MAX, Math.floor(budget)));
  }
  return Math.max(LEFT_PANEL_MIN, Math.min(maxAllowed, safeWidth));
}

export function clampRightWidth(
  width: number,
  viewportWidth?: number,
  leftOccupiedWidth: number = 0,
): number {
  const safeWidth = Number.isFinite(width) ? Math.round(width) : RIGHT_PANEL_DEFAULT;
  let maxAllowed = RIGHT_PANEL_MAX;
  if (typeof viewportWidth === "number" && Number.isFinite(viewportWidth)) {
    const budget = viewportWidth - CENTER_PANEL_MIN - Math.max(0, leftOccupiedWidth);
    maxAllowed = Math.max(RIGHT_PANEL_MIN, Math.min(RIGHT_PANEL_MAX, Math.floor(budget)));
  }
  return Math.max(RIGHT_PANEL_MIN, Math.min(maxAllowed, safeWidth));
}

export function resizeByKeyboard(
  currentWidth: number,
  key: string,
  shiftKey: boolean,
  min: number,
  max: number,
): number | null {
  const step = shiftKey ? 48 : 16;
  if (key === "ArrowRight") {
    return Math.min(max, Math.max(min, currentWidth + step));
  }
  if (key === "ArrowLeft") {
    return Math.min(max, Math.max(min, currentWidth - step));
  }
  if (key === "Home") {
    return min;
  }
  if (key === "End") {
    return max;
  }
  return null;
}

export function resizeRightByKeyboard(
  currentWidth: number,
  key: string,
  shiftKey: boolean,
  min: number,
  max: number,
): number | null {
  const step = shiftKey ? 48 : 16;
  if (key === "ArrowLeft") {
    return Math.min(max, Math.max(min, currentWidth + step));
  }
  if (key === "ArrowRight") {
    return Math.min(max, Math.max(min, currentWidth - step));
  }
  if (key === "Home") {
    return min;
  }
  if (key === "End") {
    return max;
  }
  return null;
}

export interface InputTargetLike {
  tagName?: string;
  isContentEditable?: boolean;
  closest?: (selector: string) => unknown;
}

export function isTextInputTarget(target: InputTargetLike | null): boolean {
  if (!target) return false;
  const tag = (target.tagName ?? "").toUpperCase();
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") {
    return true;
  }
  if (target.isContentEditable) {
    return true;
  }
  if (typeof target.closest === "function" && target.closest(".cm-content, [contenteditable='true']")) {
    return true;
  }
  return false;
}

export function loadWorkspaceLayout(
  storage: Pick<Storage, "getItem"> | undefined = typeof window !== "undefined" ? window.localStorage : undefined,
): PersistedWorkspaceLayout {
  if (!storage) {
    return { ...DEFAULT_WORKSPACE_LAYOUT };
  }
  try {
    const raw = storage.getItem(WORKSPACE_LAYOUT_STORAGE_KEY);
    if (!raw) return { ...DEFAULT_WORKSPACE_LAYOUT };
    const parsed = JSON.parse(raw) as Partial<PersistedWorkspaceLayout>;
    return {
      leftCollapsed: typeof parsed.leftCollapsed === "boolean" ? parsed.leftCollapsed : DEFAULT_WORKSPACE_LAYOUT.leftCollapsed,
      leftWidth: clampLeftWidth(typeof parsed.leftWidth === "number" ? parsed.leftWidth : LEFT_PANEL_DEFAULT),
      rightCollapsed: typeof parsed.rightCollapsed === "boolean" ? parsed.rightCollapsed : DEFAULT_WORKSPACE_LAYOUT.rightCollapsed,
      rightWidth: clampRightWidth(typeof parsed.rightWidth === "number" ? parsed.rightWidth : RIGHT_PANEL_DEFAULT),
      activeRightTab: isRightPanelTab(parsed.activeRightTab) ? parsed.activeRightTab : DEFAULT_WORKSPACE_LAYOUT.activeRightTab,
    };
  } catch {
    return { ...DEFAULT_WORKSPACE_LAYOUT };
  }
}

export function saveWorkspaceLayout(
  layout: PersistedWorkspaceLayout,
  storage: Pick<Storage, "setItem"> | undefined = typeof window !== "undefined" ? window.localStorage : undefined,
): void {
  if (!storage) return;
  try {
    // Persist non-sensitive UI chrome only — never transcripts, code, or student evidence.
    const sanitized: PersistedWorkspaceLayout = {
      leftCollapsed: Boolean(layout.leftCollapsed),
      leftWidth: clampLeftWidth(layout.leftWidth),
      rightCollapsed: Boolean(layout.rightCollapsed),
      rightWidth: clampRightWidth(layout.rightWidth),
      activeRightTab: isRightPanelTab(layout.activeRightTab) ? layout.activeRightTab : DEFAULT_WORKSPACE_LAYOUT.activeRightTab,
    };
    storage.setItem(WORKSPACE_LAYOUT_STORAGE_KEY, JSON.stringify(sanitized));
  } catch {
    // Ignore storage quota or private browsing errors for non-critical UI layout chrome
  }
}
