import type { CodeLibraryEntry, ConversationResponse } from "./api/client.ts";
import type { CodingLabHandoff } from "./components/CodeLibraryPage.tsx";

export function filterConversationsByQuery(
  conversations: ConversationResponse[],
  query: string,
): ConversationResponse[] {
  const normalized = query.trim().toLowerCase();
  if (!normalized) return conversations;
  return conversations.filter((conv) =>
    conv.title.toLowerCase().includes(normalized),
  );
}

export function filterCodeLibraryByQuery(
  entries: CodeLibraryEntry[],
  query: string,
  languageFilter: "" | "python" | "cpp" | "java" = "",
): CodeLibraryEntry[] {
  const normalized = query.trim().toLowerCase();
  return entries.filter((entry) => {
    if (languageFilter && entry.language_slug !== languageFilter) {
      return false;
    }
    if (!normalized) return true;
    if (typeof entry.title === "string" && entry.title.toLowerCase().includes(normalized)) {
      return true;
    }
    if (
      typeof entry.description === "string" &&
      entry.description.toLowerCase().includes(normalized)
    ) {
      return true;
    }
    if (
      Array.isArray(entry.tags) &&
      entry.tags.some((t) => typeof t === "string" && t.toLowerCase().includes(normalized))
    ) {
      return true;
    }
    return false;
  });
}

export function buildCodeLibraryHandoff(entry: CodeLibraryEntry): CodingLabHandoff {
  return {
    language_slug: entry.language_slug,
    code: entry.code,
    title: entry.title,
  };
}
