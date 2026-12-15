export type WorkspaceNavGroup = "main" | "system";
export type WorkspaceMode =
  | "tutor"
  | "chat-history"
  | "pdfs"
  | "assessments"
  | "weakness-lab"
  | "coding-lab"
  | "code-library"
  | "analytics"
  | "settings";

export interface AppRoute {
  path: string;
  label: string;
  navLabel?: string;
  description: string;
  group: WorkspaceNavGroup;
  mode: WorkspaceMode;
}

export const APP_ROUTES: AppRoute[] = [
  {
    path: "/",
    label: "AI Tutor",
    description: "Personalized AI programming tutor and topic conversations.",
    group: "main",
    mode: "tutor",
  },
  {
    path: "/chat-history",
    label: "Chat History",
    description: "Saved permanent topic conversations and summaries.",
    group: "main",
    mode: "chat-history",
  },
  {
    path: "/pdfs",
    label: "PDFs",
    description: "Upload PDFs, read documents, and study with grounded AI chat.",
    group: "main",
    mode: "pdfs",
  },
  {
    path: "/assessments",
    label: "Assessments",
    description: "MCQs, code-output prediction, and practical coding challenges.",
    group: "main",
    mode: "assessments",
  },
  {
    path: "/weakness-lab",
    label: "Weakness Lab",
    description: "Diagnose touched weak areas, stream grounded coaching, and run targeted practice.",
    group: "main",
    mode: "weakness-lab",
  },
  {
    path: "/coding-lab",
    label: "Coding Lab",
    description: "Isolated Python 3.12, C++20, and Java 25 coding workspace.",
    group: "main",
    mode: "coding-lab",
  },
  {
    path: "/code-library",
    label: "Code Library",
    description: "Locally saved student code snippets and Coding Lab handoff.",
    group: "main",
    mode: "code-library",
  },
  {
    path: "/analytics",
    label: "Profile & Analytics",
    description: "Learning profile, separated language mastery, and progress analytics.",
    group: "main",
    mode: "analytics",
  },
  {
    path: "/settings",
    label: "Settings",
    description: "Student preferences, theme, local AI status, and backups.",
    group: "system",
    mode: "settings",
  },
];

export const PRIMARY_NAV_ROUTES: readonly AppRoute[] = APP_ROUTES.filter(
  (r) => r.group === "main",
);

const LEGACY_REDIRECT_MAP: Record<string, string> = {
  "/tutor": "/",
  "/topics": "/",
  "/cross-language": "/",
  "/revision": "/",
  "/recommendations": "/",
  "/temp-chat": "/",
  "/profile": "/analytics",
};

export function normalizePathname(pathname: string): string {
  const trimmed = pathname.trim();
  if (!trimmed || trimmed === "/") return "/";
  return trimmed.replace(/\/+$/, "") || "/";
}

export function resolveLegacyRedirect(pathname: string): string | null {
  const normalized = normalizePathname(pathname);
  if (normalized.startsWith("/topics/")) {
    return "/";
  }
  return LEGACY_REDIRECT_MAP[normalized] ?? null;
}

export function matchRoute(pathname: string): AppRoute | null {
  const normalized = normalizePathname(pathname);
  const target = resolveLegacyRedirect(normalized) ?? normalized;
  return APP_ROUTES.find((r) => r.path === target) ?? null;
}

export function extractTopicSlug(pathname: string): string | null {
  const normalized = normalizePathname(pathname);
  if (!normalized.startsWith("/topics/")) return null;
  const slug = normalized.slice("/topics/".length).trim();
  return slug ? decodeURIComponent(slug) : null;
}

export interface ResolvedWorkspaceLocation {
  normalizedPath: string;
  redirectTo: string | null;
  route: AppRoute | null;
  mode: WorkspaceMode | null;
  topicSlug: string | null;
}

export function resolveWorkspaceLocation(pathname: string): ResolvedWorkspaceLocation {
  const normalized = normalizePathname(pathname);
  const redirectTo = resolveLegacyRedirect(normalized);
  const effectivePath = redirectTo ?? normalized;
  const route = APP_ROUTES.find((r) => r.path === effectivePath) ?? null;
  const topicSlug = extractTopicSlug(normalized);
  return {
    normalizedPath: effectivePath,
    redirectTo,
    route,
    mode: route?.mode ?? null,
    topicSlug,
  };
}
