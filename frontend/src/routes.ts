export type WorkspaceNavGroup = "workspace" | "practice" | "insights" | "system";
export type WorkspaceRouteKind = "primary" | "compatibility" | "full-view";
export type WorkspaceMode =
  | "home"
  | "topics"
  | "tutor"
  | "chat-history"
  | "temp-chat"
  | "assessments"
  | "coding-lab"
  | "code-library"
  | "cross-language"
  | "revision"
  | "profile"
  | "recommendations"
  | "analytics"
  | "settings";

export interface AppRoute {
  path: string;
  label: string;
  navLabel?: string;
  description: string;
  group: WorkspaceNavGroup;
  routeKind: WorkspaceRouteKind;
  mode: WorkspaceMode;
}

export const WORKSPACE_NAV_GROUPS: ReadonlyArray<{ id: WorkspaceNavGroup; label: string }> = [
  { id: "workspace", label: "Workspace & Tutor" },
  { id: "practice", label: "Practice & Tools" },
  { id: "insights", label: "Progress & Analytics" },
  { id: "system", label: "System" },
];

export const APP_ROUTES: AppRoute[] = [
  {
    path: "/",
    label: "Dashboard",
    navLabel: "Workspace Home",
    description: "Unified Study Buddy learning workspace, active focus, and quick module launch.",
    group: "workspace",
    routeKind: "primary",
    mode: "home",
  },
  {
    path: "/topics",
    label: "Learning Topics",
    description: "Systematic curriculum, concept map, and prerequisite-aware topic browser.",
    group: "workspace",
    routeKind: "full-view",
    mode: "topics",
  },
  {
    path: "/cross-language",
    label: "Cross-Language",
    description: "Side-by-side Python 3.12 and C++20 concept comparison with separated mastery and Coding Lab handoff.",
    group: "practice",
    routeKind: "full-view",
    mode: "cross-language",
  },
  {
    path: "/tutor",
    label: "AI Tutor",
    description: "Personalized lectures, concept explanations, and permanent topic chats.",
    group: "workspace",
    routeKind: "compatibility",
    mode: "tutor",
  },
  {
    path: "/temp-chat",
    label: "Temporary Chat",
    description: "Ephemeral, unpersisted AI chat with optional user-approved insight extraction.",
    group: "workspace",
    routeKind: "compatibility",
    mode: "temp-chat",
  },
  {
    path: "/assessments",
    label: "Assessments",
    description: "Contextual MCQs, code-output prediction, and practical coding challenges (planned for WS-04/WS-05).",
    group: "practice",
    routeKind: "compatibility",
    mode: "assessments",
  },
  {
    path: "/coding-lab",
    label: "Coding Lab",
    description: "Integrated C++ and Python coding environment with fail-closed out-of-process execution.",
    group: "practice",
    routeKind: "compatibility",
    mode: "coding-lab",
  },
  {
    path: "/code-library",
    label: "Code Library",
    description: "Locally saved student code snippets, tags, and Coding Lab handoff.",
    group: "practice",
    routeKind: "full-view",
    mode: "code-library",
  },
  {
    path: "/revision",
    label: "Quick Revision",
    description: "Canonical quick revision sheets, personalized For You queue, and neutral activity logging.",
    group: "practice",
    routeKind: "full-view",
    mode: "revision",
  },
  {
    path: "/analytics",
    label: "Learning Analytics",
    description: "Read-only learning activity, separated Python/C++ skill evidence, theory vs. practice, and progress trends.",
    group: "insights",
    routeKind: "full-view",
    mode: "analytics",
  },
  {
    path: "/profile",
    label: "Learning Profile",
    description: "Persistent learning profile, concept mastery, skill dimensions, and evidence traceability.",
    group: "insights",
    routeKind: "full-view",
    mode: "profile",
  },
  {
    path: "/recommendations",
    label: "Recommendations",
    description: "Personalized next topics, practice activities, and revision priorities.",
    group: "insights",
    routeKind: "full-view",
    mode: "recommendations",
  },
  {
    path: "/chat-history",
    label: "Chat History",
    description: "Saved permanent topic-based AI conversations and summaries.",
    group: "workspace",
    routeKind: "compatibility",
    mode: "chat-history",
  },
  {
    path: "/settings",
    label: "Settings",
    description: "Student identity, learning preferences, theme, local AI runtime status, and backup controls.",
    group: "system",
    routeKind: "full-view",
    mode: "settings",
  },
];

export function normalizePathname(pathname: string): string {
  const trimmed = pathname.trim();
  if (!trimmed || trimmed === "/") return "/";
  return trimmed.replace(/\/+$/, "") || "/";
}

export function matchRoute(pathname: string): AppRoute | null {
  const normalized = normalizePathname(pathname);
  if (normalized.startsWith("/topics/")) {
    return APP_ROUTES.find((r) => r.path === "/topics") ?? null;
  }
  return APP_ROUTES.find((r) => r.path === normalized) ?? null;
}

export function extractTopicSlug(pathname: string): string | null {
  const normalized = normalizePathname(pathname);
  if (!normalized.startsWith("/topics/")) return null;
  const slug = normalized.slice("/topics/".length).trim();
  return slug ? decodeURIComponent(slug) : null;
}

export interface ResolvedWorkspaceLocation {
  normalizedPath: string;
  route: AppRoute | null;
  mode: WorkspaceMode | null;
  topicSlug: string | null;
  isCompatibilityRoute: boolean;
}

export function resolveWorkspaceLocation(pathname: string): ResolvedWorkspaceLocation {
  const normalizedPath = normalizePathname(pathname);
  const route = matchRoute(normalizedPath);
  const topicSlug = extractTopicSlug(normalizedPath);
  return {
    normalizedPath,
    route,
    mode: route?.mode ?? null,
    topicSlug,
    isCompatibilityRoute: route?.routeKind === "compatibility",
  };
}
