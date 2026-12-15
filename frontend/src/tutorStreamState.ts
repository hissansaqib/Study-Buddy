import { appendContinuationChunk } from "./tutorState.ts";

export interface UiChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  streaming?: boolean;
}

export interface TutorStreamEntry {
  conversationId: string;
  mode: "send" | "continue";
  pendingUserMessage: { id: string; content: string } | null;
  assistantMessageId: string;
  streamingContent: string;
  isStreaming: boolean;
  stopped: boolean;
  streamError: string | null;
  truncatedMessageId: string | null;
  completedAt: number | null;
}

export type TutorStreamMap = Record<string, TutorStreamEntry>;

export type TutorStreamAction =
  | {
      type: "STREAM_START";
      conversationId: string;
      mode: "send" | "continue";
      pendingUserMessage: { id: string; content: string } | null;
      assistantMessageId: string;
      initialContent?: string;
    }
  | {
      type: "STREAM_TOKEN";
      conversationId: string;
      chunk: string;
      isContinuation?: boolean;
    }
  | {
      type: "STREAM_DONE";
      conversationId: string;
      finalMessageId: string;
      truncated: boolean;
      completedAt: number;
    }
  | {
      type: "STREAM_ERROR";
      conversationId: string;
      message: string;
    }
  | {
      type: "STREAM_STOP";
      conversationId: string;
    }
  | {
      type: "CLEAR_STREAM";
      conversationId: string;
    }
  | {
      type: "CLEAR_STREAM_ERROR";
      conversationId: string;
    };

export function createInitialTutorStreamMap(): TutorStreamMap {
  return {};
}

export function tutorStreamReducer(
  state: TutorStreamMap,
  action: TutorStreamAction,
): TutorStreamMap {
  switch (action.type) {
    case "STREAM_START": {
      const nextEntry: TutorStreamEntry = {
        conversationId: action.conversationId,
        mode: action.mode,
        pendingUserMessage: action.pendingUserMessage,
        assistantMessageId: action.assistantMessageId,
        streamingContent: action.initialContent ?? "",
        isStreaming: true,
        stopped: false,
        streamError: null,
        truncatedMessageId: null,
        completedAt: null,
      };
      return {
        ...state,
        [action.conversationId]: nextEntry,
      };
    }
    case "STREAM_TOKEN": {
      const existing = state[action.conversationId];
      if (!existing) return state;
      const nextContent = action.isContinuation
        ? appendContinuationChunk(existing.streamingContent, action.chunk)
        : existing.streamingContent + action.chunk;
      return {
        ...state,
        [action.conversationId]: {
          ...existing,
          streamingContent: nextContent,
        },
      };
    }
    case "STREAM_DONE": {
      const existing = state[action.conversationId];
      if (!existing) return state;
      return {
        ...state,
        [action.conversationId]: {
          ...existing,
          assistantMessageId: action.finalMessageId,
          isStreaming: false,
          stopped: false,
          truncatedMessageId: action.truncated ? action.finalMessageId : null,
          completedAt: action.completedAt,
        },
      };
    }
    case "STREAM_ERROR": {
      const existing = state[action.conversationId];
      if (!existing) return state;
      return {
        ...state,
        [action.conversationId]: {
          ...existing,
          isStreaming: false,
          streamError: action.message,
        },
      };
    }
    case "STREAM_STOP": {
      const existing = state[action.conversationId];
      if (!existing) return state;
      return {
        ...state,
        [action.conversationId]: {
          ...existing,
          isStreaming: false,
          stopped: true,
        },
      };
    }
    case "CLEAR_STREAM": {
      if (!(action.conversationId in state)) return state;
      const next = { ...state };
      delete next[action.conversationId];
      return next;
    }
    case "CLEAR_STREAM_ERROR": {
      const existing = state[action.conversationId];
      if (!existing) return state;
      if (!existing.isStreaming && !existing.streamingContent.trim()) {
        const next = { ...state };
        delete next[action.conversationId];
        return next;
      }
      return {
        ...state,
        [action.conversationId]: {
          ...existing,
          streamError: null,
        },
      };
    }
    default:
      return state;
  }
}

export function getStreamForConversation(
  state: TutorStreamMap,
  conversationId: string | null | undefined,
): TutorStreamEntry | null {
  if (!conversationId) return null;
  return state[conversationId] ?? null;
}

export function getActiveStreamConversationId(state: TutorStreamMap): string | null {
  for (const entry of Object.values(state)) {
    if (entry.isStreaming) {
      return entry.conversationId;
    }
  }
  return null;
}

export function mergeMessagesWithStream(
  persistedMessages: UiChatMessage[],
  stream: TutorStreamEntry | null,
): UiChatMessage[] {
  if (!stream) return persistedMessages;

  if (stream.mode === "send") {
    if (persistedMessages.some((m) => m.id === stream.assistantMessageId)) {
      return persistedMessages;
    }

    const result: UiChatMessage[] = [...persistedMessages];
    if (stream.pendingUserMessage) {
      const last = result[result.length - 1];
      const alreadyPersisted =
        last &&
        last.role === "user" &&
        last.content.trim() === stream.pendingUserMessage.content.trim();
      if (!alreadyPersisted) {
        result.push({
          id: stream.pendingUserMessage.id,
          role: "user",
          content: stream.pendingUserMessage.content,
        });
      }
    }

    const suppressEmptyError =
      !stream.isStreaming && Boolean(stream.streamError) && !stream.streamingContent.trim();
    if (!suppressEmptyError) {
      result.push({
        id: stream.assistantMessageId,
        role: "assistant",
        content: stream.streamingContent,
        streaming: stream.isStreaming,
      });
    }
    return result;
  }

  // mode === "continue"
  if (!stream.isStreaming && stream.completedAt !== null) {
    const existing = persistedMessages.find((m) => m.id === stream.assistantMessageId);
    if (existing && existing.content.length >= stream.streamingContent.length) {
      return persistedMessages;
    }
  }

  return persistedMessages.map((m) =>
    m.id === stream.assistantMessageId
      ? { ...m, content: stream.streamingContent, streaming: stream.isStreaming }
      : m,
  );
}
