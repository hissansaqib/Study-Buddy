import type {
  ConversationResponse,
  FilterSubtopicOption,
  FilterTopicOption,
} from "./api/client.ts";

export interface ChatHistoryFilterState {
  q: string;
  languageSlug: string;
  topicSlug: string;
  subtopicSlug: string;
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
    filters.q.trim() || filters.languageSlug || filters.topicSlug || filters.subtopicSlug,
  );
}

export function buildConversationCurriculumPills(conv: ConversationResponse): string[] {
  const pills: string[] = [];
  const langLabel = formatHistoryLanguageLabel(conv.language_slug ?? null);
  if (langLabel) pills.push(langLabel);
  if (conv.topic_title) pills.push(conv.topic_title);
  if (conv.subtopic_title) pills.push(conv.subtopic_title);
  return pills;
}
