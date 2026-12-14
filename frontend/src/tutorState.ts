import {
  ApiError,
  type ChatMessageResponse,
  type ConversationSummaryResponse,
  type GeneratedLectureResponse,
} from "./api/client.ts";
import type { PendingTutorTopic } from "./workspaceState.ts";

export type TutorErrorKind = "offline" | "busy" | "unavailable" | "validation" | "error";

export interface ClassifiedTutorError {
  kind: TutorErrorKind;
  message: string;
}

export function classifyTutorError(err: unknown): ClassifiedTutorError {
  if (err instanceof ApiError) {
    if (err.status === 429 || err.errorCode === "ai_busy") {
      return {
        kind: "busy",
        message: err.message || "AI tutor is currently busy with another request. Please try again shortly.",
      };
    }
    if (err.status === 503 || err.errorCode === "ai_unavailable") {
      return {
        kind: "unavailable",
        message: err.message || "Local AI runtime is unavailable. Check that Ollama is running in Settings.",
      };
    }
    if (err.status === 400 || err.status === 422) {
      return {
        kind: "validation",
        message: err.message || "Please check your input and try again.",
      };
    }
    return {
      kind: "error",
      message: err.message || `Request failed (HTTP ${err.status}).`,
    };
  }
  if (err instanceof TypeError) {
    return {
      kind: "offline",
      message: "Local backend is unreachable. Check your connection and retry.",
    };
  }
  return {
    kind: "error",
    message: err instanceof Error ? err.message : "An unexpected error occurred.",
  };
}

export function validateQuestionInput(question: string): string | null {
  const trimmed = question.trim();
  if (!trimmed) return "Please enter a question about the selected topic.";
  if (trimmed.length > 2000) return "Question must be 2000 characters or fewer.";
  return null;
}

export function validateConversationTitle(title: string): string | null {
  const trimmed = title.trim();
  if (!trimmed) return "Please enter a conversation title.";
  if (trimmed.length > 200) return "Title must be 200 characters or fewer.";
  return null;
}

export function validateMessageInput(content: string): string | null {
  const trimmed = content.trim();
  if (!trimmed) return "Please enter a message.";
  if (trimmed.length > 2000) return "Message must be 2000 characters or fewer.";
  return null;
}

export function sortMessagesChronologically(messages: ChatMessageResponse[]): ChatMessageResponse[] {
  return [...messages].sort((a, b) => Date.parse(a.created_at) - Date.parse(b.created_at));
}

export interface LectureSections {
  explanation: string;
  examples: string[];
  commonMistakes: string[];
  summary: string;
}

function toStringArray(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value.map((item) => String(item).trim()).filter(Boolean);
}

export function extractLectureSections(lecture: GeneratedLectureResponse): LectureSections {
  const content = lecture.content ?? {};
  const structuredItems = toStringArray(content.structured_items);

  const explanation =
    typeof content.explanation === "string" && content.explanation.trim()
      ? content.explanation.trim()
      : typeof content.summary_text === "string" && content.summary_text.trim()
        ? content.summary_text.trim()
        : "";

  const examples = toStringArray(content.examples);
  const commonMistakes = toStringArray(content.common_mistakes);

  const summary =
    typeof content.summary === "string" && content.summary.trim()
      ? content.summary.trim()
      : structuredItems.length > 0 && examples.length === 0
        ? structuredItems.join(" • ")
        : "";

  return {
    explanation,
    examples: examples.length > 0 ? examples : structuredItems,
    commonMistakes,
    summary,
  };
}

export function prependSummaryPreservingHistory(
  existing: ConversationSummaryResponse[],
  next: ConversationSummaryResponse,
): ConversationSummaryResponse[] {
  const filtered = existing.filter((item) => item.id !== next.id);
  return [next, ...filtered];
}

export const MAX_TEMP_CHAT_TURNS = 20;

export function boundTempChatHistory<T>(turns: T[], maxTurns: number = MAX_TEMP_CHAT_TURNS): T[] {
  if (turns.length <= maxTurns) return [...turns];
  return turns.slice(turns.length - maxTurns);
}

export function toggleInsightSelection(selected: string[], insight: string): string[] {
  return selected.includes(insight)
    ? selected.filter((item) => item !== insight)
    : [...selected, insight];
}

export function shouldSubmitOnEnter(event: {
  key: string;
  shiftKey: boolean;
  isComposing?: boolean;
}): boolean {
  return event.key === "Enter" && !event.shiftKey && !event.isComposing;
}

export function canOpenChatRevision(
  conversationId: string | null,
  messageCount: number,
  isStreaming = false,
): boolean {
  return Boolean(conversationId) && messageCount >= 2 && !isStreaming;
}

export function shouldCloseRevisionOnKey(key: string): boolean {
  return key === "Escape";
}

export function parseSseChunk(buffer: string): {
  events: Array<Record<string, unknown>>;
  remainder: string;
} {
  const normalized = buffer.replace(/\r\n/g, "\n");
  const blocks = normalized.split("\n\n");
  const remainder = blocks.pop() ?? "";
  const events: Array<Record<string, unknown>> = [];

  for (const block of blocks) {
    const lines = block.split("\n");
    for (const line of lines) {
      const trimmed = line.trim();
      if (!trimmed.startsWith("data:")) continue;
      const jsonText = trimmed.slice(5).trim();
      if (!jsonText) continue;
      try {
        const parsed = JSON.parse(jsonText);
        if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
          events.push(parsed as Record<string, unknown>);
        }
      } catch {
        // Ignore malformed SSE event payloads
      }
    }
  }
  return { events, remainder };
}

export function buildTutorPrefillPrompt(topic: PendingTutorTopic): string {
  const langName =
    topic.languageSlug === "cpp"
      ? "C++20"
      : topic.languageSlug === "java"
        ? "Java 25"
        : "Python 3.12";
  if (topic.subtopicTitle && topic.subtopicTitle.trim()) {
    return `Teach me ${topic.subtopicTitle.trim()} (${topic.topicTitle.trim()}) in ${langName}`;
  }
  return `Teach me ${topic.topicTitle.trim()} in ${langName}`;
}
