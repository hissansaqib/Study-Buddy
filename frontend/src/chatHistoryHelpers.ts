import type {
  ChatTypeFilter,
  ConversationResponse,
  FilterSubtopicOption,
  FilterTopicOption,
} from "./api/client.ts";

export interface ChatHistoryFilterState {
  q: string;
  chatType?: ChatTypeFilter;
  languageSlug: string;
  topicSlug: string;
  subtopicSlug: string;
  conceptSlug?: string;
  generalCategory?: string;
}

export const ALL_LANGUAGES_CONCEPT_PREFIX = "concept:";
export const ALL_LANGUAGES_GENERAL_PREFIX = "general:";

export function parseChatHistoryTopicSelection(
  languageSlug: string,
  selection: string,
): {
  topicSlug?: string;
  conceptSlug?: string;
  generalCategory?: string;
} {
  if (!selection) return {};
  if (!languageSlug) {
    if (selection.startsWith(ALL_LANGUAGES_CONCEPT_PREFIX)) {
      const val = selection.slice(ALL_LANGUAGES_CONCEPT_PREFIX.length);
      return val ? { conceptSlug: val } : {};
    }
    if (selection.startsWith(ALL_LANGUAGES_GENERAL_PREFIX)) {
      const val = selection.slice(ALL_LANGUAGES_GENERAL_PREFIX.length);
      return val ? { generalCategory: val } : {};
    }
    return {};
  }
  return { topicSlug: selection };
}

export function formatHistoryLanguageLabel(slug: string | null | undefined): string | null {
  if (slug === "python") return "Python 3.12";
  if (slug === "cpp") return "C++20";
  if (slug === "java") return "Java 25";
  return null;
}

export function filterTopicsForLanguage(
  topics: FilterTopicOption[],
  languageSlug: string,
): FilterTopicOption[] {
  if (!languageSlug) return topics;
  return topics.filter((t) => t.language_slug === languageSlug);
}

export function filterSubtopicsForTopic(
  topics: FilterTopicOption[],
  topicSlug: string,
): FilterSubtopicOption[] {
  if (!topicSlug) return [];
  const found = topics.find((t) => t.slug === topicSlug);
  return found ? found.subtopics : [];
}

export function hasActiveChatHistoryFilters(filters: ChatHistoryFilterState): boolean {
  return Boolean(
    filters.q.trim() ||
      (filters.chatType && filters.chatType !== "all") ||
      filters.languageSlug ||
      filters.topicSlug ||
      filters.subtopicSlug ||
      filters.conceptSlug ||
      filters.generalCategory,
  );
}

export function buildConversationCurriculumPills(conv: ConversationResponse): string[] {
  const pills: string[] = [];
  const seen = new Set<string>();
  const addPill = (label: string | null | undefined) => {
    const trimmed = label?.trim();
    if (!trimmed) return;
    const key = trimmed.toLowerCase();
    if (!seen.has(key)) {
      seen.add(key);
      pills.push(trimmed);
    }
  };

  addPill(formatHistoryLanguageLabel(conv.language_slug ?? null));
  addPill(conv.topic_title);
  addPill(conv.subtopic_title);

  if (Array.isArray(conv.tags)) {
    for (const tag of conv.tags) {
      addPill(formatHistoryLanguageLabel(tag.language_slug ?? null));
      addPill(tag.topic_title);
      addPill(tag.subtopic_title);
    }
  }

  addPill(conv.general_category);
  return pills;
}

export function formatChatHistoryPillsDisplay(
  pills: string[],
  maxVisible: number = 6,
): { visible: string[]; overflowCount: number; hidden: string[] } {
  const limit = Math.max(1, maxVisible);
  if (pills.length <= limit) {
    return { visible: pills, overflowCount: 0, hidden: [] };
  }
  return {
    visible: pills.slice(0, limit),
    overflowCount: pills.length - limit,
    hidden: pills.slice(limit),
  };
}
