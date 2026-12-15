import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from "react";
import {
  streamTempChatMessage,
  type ProgrammingLanguage,
  type TempChatTurn,
} from "../api/client.ts";
import {
  boundTempChatHistory,
  classifyTutorError,
  shouldSubmitOnEnter,
  validateMessageInput,
} from "../tutorState.ts";
import type { WorkspaceLanguage } from "../workspaceState.ts";
import { BrandLogo } from "./BrandLogo.tsx";
import { ChatMarkdown } from "./ChatMarkdown.tsx";
import { StatusState } from "./StatusState.tsx";

export interface EphemeralMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  model?: string;
  streaming?: boolean;
}

interface TempChatPageProps {
  apiBase: string;
  contextTopicSlug?: string | null;
  contextTopicTitle?: string | null;
  contextLanguage?: WorkspaceLanguage;
  compact?: boolean;
  ephemeralMessages?: EphemeralMessage[];
  onEphemeralMessagesChange?: (
    next: EphemeralMessage[] | ((prev: EphemeralMessage[]) => EphemeralMessage[]),
  ) => void;
}

function toLanguageSlug(lang?: WorkspaceLanguage): ProgrammingLanguage | null {
  if (lang === "python" || lang === "cpp" || lang === "java") {
    return lang;
  }
  return null;
}

export function TempChatPage({
  apiBase,
  contextTopicSlug = null,
  contextTopicTitle = null,
  contextLanguage = "language-neutral",
  compact = true,
  ephemeralMessages,
  onEphemeralMessagesChange,
}: TempChatPageProps) {
  const [localMessages, setLocalMessages] = useState<EphemeralMessage[]>([]);
  const messages = ephemeralMessages ?? localMessages;
  const setMessages = onEphemeralMessagesChange ?? setLocalMessages;

  const [input, setInput] = useState<string>("");
  const [inputError, setInputError] = useState<string | null>(null);
  const [streaming, setStreaming] = useState<boolean>(false);
  const [streamError, setStreamError] = useState<string | null>(null);

  const abortRef = useRef<AbortController | null>(null);
  const messagesEndRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  const resizeTextarea = useCallback(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    const next = Math.min(el.scrollHeight, 140);
    el.style.height = `${next}px`;
    el.style.overflowY = el.scrollHeight > 140 ? "auto" : "hidden";
  }, []);

  useEffect(() => {
    resizeTextarea();
  }, [input, resizeTextarea]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages.length, streaming]);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  const handleClear = () => {
    abortRef.current?.abort();
    abortRef.current = null;
    setStreaming(false);
    setMessages([]);
    setInput("");
    if (textareaRef.current) {
      textareaRef.current.style.height = "auto";
      textareaRef.current.style.overflowY = "hidden";
    }
    setStreamError(null);
    setInputError(null);
  };

  const handleStop = () => {
    abortRef.current?.abort();
    abortRef.current = null;
    setStreaming(false);
    setMessages((prev) => prev.map((m) => (m.streaming ? { ...m, streaming: false } : m)));
  };

  const sendMessage = async () => {
    if (streaming) return;
    const validationErr = validateMessageInput(input);
    if (validationErr) {
      setInputError(validationErr);
      return;
    }

    const text = input.trim();
    const boundedHistory: TempChatTurn[] = boundTempChatHistory(
      messages
        .filter((m) => !m.streaming && m.content.trim().length > 0)
        .map((m) => ({ role: m.role, content: m.content })),
      16,
    );

    const userMsgId = `tmp-u-${Date.now()}`;
    const asstMsgId = `tmp-a-${Date.now()}`;
    setInput("");
    if (textareaRef.current) {
      textareaRef.current.style.height = "auto";
      textareaRef.current.style.overflowY = "hidden";
    }
    setInputError(null);
    setStreamError(null);
    setMessages((prev) => [
      ...prev,
      { id: userMsgId, role: "user", content: text },
      { id: asstMsgId, role: "assistant", content: "", streaming: true },
    ]);
    setStreaming(true);

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      await streamTempChatMessage(
        apiBase,
        {
          topic_slug: contextTopicSlug,
          topic_title: contextTopicTitle,
          language_slug: toLanguageSlug(contextLanguage),
          message: text,
          history: boundedHistory,
        },
        {
          onToken: (chunk) => {
            setMessages((prev) =>
              prev.map((m) => (m.id === asstMsgId ? { ...m, content: m.content + chunk } : m)),
            );
          },
          onDone: () => {
            setMessages((prev) =>
              prev.map((m) => (m.id === asstMsgId ? { ...m, streaming: false } : m)),
            );
          },
          onError: (err) => {
            setStreamError(err.message);
            setMessages((prev) =>
              prev.filter((m) => !(m.id === asstMsgId && m.content.trim() === "")),
            );
          },
        },
        controller.signal,
      );
    } catch (err) {
      if ((err as { name?: string })?.name !== "AbortError") {
        setStreamError(classifyTutorError(err).message);
        setMessages((prev) =>
          prev.filter((m) => !(m.id === asstMsgId && m.content.trim() === "")),
        );
      }
    } finally {
      abortRef.current = null;
      setStreaming(false);
      setMessages((prev) => prev.map((m) => (m.streaming ? { ...m, streaming: false } : m)));
    }
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    void sendMessage();
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (shouldSubmitOnEnter({ key: e.key, shiftKey: e.shiftKey, isComposing: e.nativeEvent.isComposing })) {
      e.preventDefault();
      void sendMessage();
    }
  };

  return (
    <div className={`tutor-workspace${compact ? " workspace-compact temp-chat-compact-shell" : ""}`}>
      <div className="temp-chat-bar">
        <span className="muted temp-chat-bar-label">
          {compact ? "In-memory only" : "Not saved · In-memory only"}
        </span>
        <button
          type="button"
          className="workspace-mini-btn"
          onClick={handleClear}
          disabled={messages.length === 0 && !streaming}
        >
          Clear
        </button>
      </div>

      <section className="panel temp-chat-messages-panel" aria-label="Temporary Chat Messages">
        <div className="tutor-messages" aria-live="polite">
          {messages.length === 0 ? (
            <p className="muted temp-chat-empty-hint">
              Ask a quick side question. Messages stay in memory only.
            </p>
          ) : (
            messages.map((msg) => (
              <div key={msg.id} className={`tutor-message tutor-message-${msg.role}`}>
                <div className="tutor-message-meta">
                  {msg.role === "assistant" && <BrandLogo size="xs" />}
                  <strong>{msg.role === "user" ? "You" : "Study Buddy"}</strong>
                </div>
                {msg.role === "assistant" ? (
                  msg.content ? (
                    <ChatMarkdown content={msg.content} />
                  ) : msg.streaming ? (
                    <span className="ai-thinking-indicator" role="status">
                      <BrandLogo size="sm" animated />
                      <span>Study Buddy is thinking...</span>
                    </span>
                  ) : null
                ) : (
                  <div className="chat-user-text">{msg.content}</div>
                )}
              </div>
            ))
          )}
          <div ref={messagesEndRef} />
        </div>

        {streamError && (
          <StatusState variant="error" title="Temporary Chat Error" message={streamError} />
        )}

        <form onSubmit={handleSubmit} className="tutor-form">
          <label htmlFor="workspace-temp-chat-message" className="workspace-sr-label">
            Temporary Chat Message
          </label>
          <textarea
            ref={textareaRef}
            id="workspace-temp-chat-message"
            name="temp_chat_message"
            className="temp-chat-textarea"
            rows={1}
            value={input}
            onChange={(e) => {
              setInput(e.target.value);
              if (inputError) setInputError(null);
              resizeTextarea();
            }}
            onKeyDown={handleKeyDown}
            placeholder="Ask a quick question... (Enter to send)"
            maxLength={2000}
            disabled={streaming}
          />
          {inputError && <div className="tutor-composer-error">{inputError}</div>}
          <div className="temp-chat-form-actions">
            {streaming ? (
              <button type="button" className="workspace-icon-btn" onClick={handleStop}>
                Stop
              </button>
            ) : (
              <button type="submit" className="workspace-primary-btn" disabled={!input.trim()}>
                Send
              </button>
            )}
          </div>
        </form>
      </section>
    </div>
  );
}
