import type {
  ConversationCreateRequest,
  ProgrammingLanguage,
} from "./api/client.ts";
import type { WorkspaceLanguage } from "./workspaceState.ts";

export function toApiLanguageSlug(language: WorkspaceLanguage): ProgrammingLanguage | undefined {
  if (language === "python" || language === "cpp" || language === "java") {
    return language;
  }
  return undefined;
}

export function buildOpenTopicConversationPayload(input: {
  topicSlug?: string | null;
  promptOrTopic: string;
  language: WorkspaceLanguage;
}): ConversationCreateRequest | null {
  const cleanedTopicSlug = (input.topicSlug ?? "").trim();
  const cleanedPromptOrTopic = input.promptOrTopic.trim();
  const lang = toApiLanguageSlug(input.language);

  if (cleanedTopicSlug) {
    return {
      topic_slug: cleanedTopicSlug,
      ...(cleanedPromptOrTopic ? { prompt: cleanedPromptOrTopic } : {}),
      ...(lang ? { language_slug: lang } : {}),
    };
  }

  if (!cleanedPromptOrTopic) {
    return null;
  }

  return {
    prompt: cleanedPromptOrTopic,
    ...(lang ? { language_slug: lang } : {}),
  };
}

export function validateConversationRename(title: string): string | null {
  const cleaned = title.trim();
  if (!cleaned) {
    return "Conversation title cannot be empty.";
  }
  if (cleaned.length > 200) {
    return "Conversation title must be 200 characters or fewer.";
  }
  return null;
}

export function mergeConfirmedConcepts(existingConfirmed: string[], slugToConfirm: string): string[] {
  const cleaned = slugToConfirm.trim();
  if (!cleaned) return [...existingConfirmed];
  if (existingConfirmed.includes(cleaned)) return [...existingConfirmed];
  return [...existingConfirmed, cleaned];
}

export function getPendingSuggestedConcepts(suggested: string[], confirmed: string[]): string[] {
  const confirmedSet = new Set(confirmed);
  return suggested.filter((slug) => Boolean(slug.trim()) && !confirmedSet.has(slug));
}

export interface TempChatInheritedContext {
  topic_slug: string | null;
  topic_title: string | null;
  language_slug: ProgrammingLanguage | null;
  summaryLabel: string;
}

export function resolveTempChatInheritedContext(params: {
  useWorkspaceContext: boolean;
  overrideTopicSlug: string;
  workspaceTopicSlug: string | null;
  workspaceTopicTitle: string | null;
  workspaceLanguage: WorkspaceLanguage;
}): TempChatInheritedContext {
  const lang = toApiLanguageSlug(params.workspaceLanguage) ?? null;
  const langLabel =
    lang === "python"
      ? "Python 3.12"
      : lang === "cpp"
        ? "C++20"
        : lang === "java"
          ? "Java 25"
          : "Language-Neutral";

  if (!params.useWorkspaceContext) {
    const manualSlug = params.overrideTopicSlug.trim() || null;
    return {
      topic_slug: manualSlug,
      topic_title: null,
      language_slug: lang,
      summaryLabel: manualSlug
        ? `${langLabel} · ${manualSlug}`
        : `${langLabel} · General Programming`,
    };
  }

  const wsSlug = params.workspaceTopicSlug?.trim() || null;
  const wsTitle = params.workspaceTopicTitle?.trim() || null;
  const topicLabel = wsTitle || wsSlug || "General Programming";
  return {
    topic_slug: wsSlug,
    topic_title: wsSlug ? null : wsTitle,
    language_slug: lang,
    summaryLabel: `${langLabel} · ${topicLabel}`,
  };
}

export function buildHintContextSummary(params: {
  language: ProgrammingLanguage;
  topicSlug: string | null;
  hasCodingDrawerCode: boolean;
  customOverridesCount: number;
}): string {
  const parts: string[] = [
    params.language === "cpp" ? "C++20" : params.language === "java" ? "Java 25" : "Python 3.12",
  ];
  if (params.topicSlug) {
    parts.push(`Topic: ${params.topicSlug}`);
  }
  if (params.hasCodingDrawerCode) {
    parts.push("Coding Drawer code attached");
  }
  if (params.customOverridesCount > 0) {
    parts.push(`${params.customOverridesCount} custom field${params.customOverridesCount === 1 ? "" : "s"}`);
  }
  return parts.join(" · ");
}
