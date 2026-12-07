export interface AppRoute {
  path: string;
  label: string;
  description: string;
}

export const APP_ROUTES: AppRoute[] = [
  { path: "/", label: "Dashboard", description: "Overall learning progress, mastery overview, and personalized recommendations (planned for Phase 19)." },
  { path: "/topics", label: "Learning Topics", description: "Systematic curriculum, concept map, and prerequisite-aware topic browser (planned for Phase 3 & 6)." },
  { path: "/cross-language", label: "Cross-Language", description: "Side-by-side Python 3.12 and C++20 concept comparison with separated mastery and Coding Lab handoff." },
  { path: "/tutor", label: "AI Tutor", description: "Personalized lectures, independent summaries, and permanent/temporary AI chats (planned for Phase 6 & 7)." },
  { path: "/temp-chat", label: "Temporary Chat", description: "Ephemeral, unpersisted AI chat with optional user-approved insight extraction." },
  { path: "/assessments", label: "Assessments", description: "Theoretical MCQs, conceptual questions, output prediction, and dry-run tracing (planned for Phase 9)." },
  { path: "/coding-lab", label: "Coding Lab", description: "Integrated C++, Python, and future Java coding workspace with isolated execution (planned for Phase 11 & 12)." },
  { path: "/code-library", label: "Code Library", description: "Locally saved student code, version history, and topic associations (planned for Phase 14)." },
  { path: "/revision", label: "Quick Revision", description: "Canonical quick revision sheets, separated mastery, optional local AI recap, and explicit activity logging." },
  { path: "/analytics", label: "Learning Analytics", description: "Read-only learning activity, separated Python/C++ skill evidence, theory vs. practice, and progress trends." },
  { path: "/profile", label: "Learning Profile", description: "Persistent learning profile, concept mastery, skill dimensions, and evidence traceability." },
  { path: "/recommendations", label: "Recommendations", description: "Personalized next topics, practice activities, and revision priorities." },
  { path: "/chat-history", label: "Chat History", description: "Saved permanent topic-based AI conversations (planned for Phase 6)." },
  { path: "/settings", label: "Settings", description: "Theme, explicit learning preferences, local AI configuration, and storage paths (planned for Phase 2 & 20)." },
];

export function matchRoute(pathname: string): AppRoute | null {
  const normalized = pathname === "/" ? "/" : pathname.replace(/\/+$/, "");
  if (normalized.startsWith("/topics/")) {
    return APP_ROUTES.find((r) => r.path === "/topics") ?? null;
  }
  return APP_ROUTES.find((r) => r.path === normalized) ?? null;
}

export function extractTopicSlug(pathname: string): string | null {
  const normalized = pathname === "/" ? "/" : pathname.replace(/\/+$/, "");
  if (!normalized.startsWith("/topics/")) return null;
  const slug = normalized.slice("/topics/".length).trim();
  return slug ? decodeURIComponent(slug) : null;
}
