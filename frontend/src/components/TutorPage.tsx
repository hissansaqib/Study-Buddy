import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from "react";
import {
  createConversation,
  listConversationMessages,
  listConversations,
  renameConversation,
  streamTutorMessage,
  type ChatMessageResponse,
  type ConversationResponse,
  type ProgrammingLanguage,
  type StudentSettings,
} from "../api/client.ts";
import { validateConversationRename } from "../openTopicHelpers.ts";
import {
  classifyTutorError,
  shouldSubmitOnEnter,
  sortMessagesChronologically,
  validateMessageInput,
} from "../tutorState.ts";
import type { WorkspaceLanguage } from "../workspaceState.ts";
import { ChatMarkdown } from "./ChatMarkdown.tsx";
import { StatusState } from "./StatusState.tsx";

interface TutorPageProps {
  apiBase: string;
  settings: StudentSettings | null;
  workspaceLanguage?: WorkspaceLanguage;
  activeConversationId?: string | null;
  onSelectConversation?: (conversationId: string | null) => void;
  onTopicChange?: (slug: string | null) => void;
  onConversationCreated?: (conv: ConversationResponse) => void;
  onConversationUpdated?: (conv: ConversationResponse) => void;
  onCheckUnderstanding?: () => void;
}

interface UiChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  streaming?: boolean;
}

const STARTER_PROMPTS = [
  "Briefly explain loops in Python",
  "Compare pointers and references in C++",
  "Explain classes and objects in Java",
];

function toLangSlug(lang: WorkspaceLanguage): ProgrammingLanguage | undefined {
  if (lang === "python" || lang === "cpp" || lang === "java") {
    return lang;
  }
  return undefined;
}

function toUiMessages(rows: ChatMessageResponse[]): UiChatMessage[] {
  return sortMessagesChronologically(rows).map((row) => ({
    id: row.id,
    role: row.role === "assistant" ? "assistant" : "user",
    content: row.content,
  }));
}

export function TutorPage({
  apiBase,
  workspaceLanguage = "python",
  activeConversationId = null,
  onSelectConversation,
  onConversationCreated,
  onConversationUpdated,
}: TutorPageProps) {
  const [conversation, setConversation] = useState<ConversationResponse | null>(null);
  const [messages, setMessages] = useState<UiChatMessage[]>([]);
  const [loadingHistory, setLoadingHistory] = useState<boolean>(false);
  const [historyError, setHistoryError] = useState<string | null>(null);

  const [input, setInput] = useState<string>("");
  const [inputError, setInputError] = useState<string | null>(null);
  const [streaming, setStreaming] = useState<boolean>(false);
  const [streamError, setStreamError] = useState<string | null>(null);

  const [renaming, setRenaming] = useState<boolean>(false);
  const [renameDraft, setRenameDraft] = useState<string>("");
  const [renameError, setRenameError] = useState<string | null>(null);

  const abortRef = useRef<AbortController | null>(null);
  const streamEndRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const skipNextLoadIdRef = useRef<string | null>(null);

  const loadConversation = useCallback(
    async (convId: string) => {
      setLoadingHistory(true);
      setHistoryError(null);
      try {
        const [allConvs, msgs] = await Promise.all([
          listConversations({ limit: 100 }, apiBase),
          listConversationMessages(convId, apiBase),
        ]);
        const found = allConvs.find((c) => c.id === convId) ?? null;
        setConversation(found);
        setMessages(toUiMessages(msgs));
      } catch (err) {
        setHistoryError(classifyTutorError(err).message);
      } finally {
        setLoadingHistory(false);
      }
    },
    [apiBase],
  );

  useEffect(() => {
    if (!activeConversationId) {
      setConversation(null);
      setMessages([]);
      setHistoryError(null);
      return;
    }
    if (skipNextLoadIdRef.current === activeConversationId) {
      skipNextLoadIdRef.current = null;
      return;
    }
    void loadConversation(activeConversationId);
  }, [activeConversationId, loadConversation]);

  useEffect(() => {
    streamEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages.length, streaming]);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  const handleTextareaChange = (val: string) => {
    setInput(val);
    if (inputError) setInputError(null);
    const el = textareaRef.current;
    if (el) {
      el.style.height = "auto";
      el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
    }
  };

  const handleNewChat = () => {
    abortRef.current?.abort();
    abortRef.current = null;
    setStreaming(false);
    setStreamError(null);
    setInputError(null);
    setRenaming(false);
    setRenameError(null);
    setConversation(null);
    setMessages([]);
    onSelectConversation?.(null);
    textareaRef.current?.focus();
  };

  const handleStop = () => {
    abortRef.current?.abort();
    abortRef.current = null;
    setStreaming(false);
    setMessages((prev) =>
      prev.map((m) => (m.streaming ? { ...m, streaming: false } : m)),
    );
  };

  const sendText = async (rawText: string) => {
    if (streaming) return;
    const validationErr = validateMessageInput(rawText);
    if (validationErr) {
      setInputError(validationErr);
      return;
    }
    const text = rawText.trim();
    setInput("");
    if (textareaRef.current) {
      textareaRef.current.style.height = "auto";
    }
    setInputError(null);
    setStreamError(null);

    const userTempId = `u-${Date.now()}`;
    const asstTempId = `a-${Date.now()}`;
    setMessages((prev) => [
      ...prev,
      { id: userTempId, role: "user", content: text },
      { id: asstTempId, role: "assistant", content: "", streaming: true },
    ]);
    setStreaming(true);

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      let targetConv = conversation;
      if (!targetConv) {
        const created = await createConversation(
          {
            prompt: text,
            language_slug: toLangSlug(workspaceLanguage),
          },
          apiBase,
        );
        targetConv = created;
        skipNextLoadIdRef.current = created.id;
        setConversation(created);
        onSelectConversation?.(created.id);
        onConversationCreated?.(created);
      }

      await streamTutorMessage(
        apiBase,
        targetConv.id,
        text,
        {
          onToken: (chunk) => {
            setMessages((prev) =>
              prev.map((m) => (m.id === asstTempId ? { ...m, content: m.content + chunk } : m)),
            );
          },
          onDone: (meta) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === asstTempId
                  ? { ...m, id: meta.message_id ?? m.id, streaming: false }
                  : m,
              ),
            );
          },
          onError: (err) => {
            setStreamError(err.message);
            setMessages((prev) =>
              prev.filter((m) => !(m.id === asstTempId && m.content.trim() === "")),
            );
          },
        },
        controller.signal,
      );
    } catch (err) {
      if ((err as { name?: string })?.name !== "AbortError") {
        setStreamError(classifyTutorError(err).message);
        setMessages((prev) =>
          prev.filter((m) => !(m.id === asstTempId && m.content.trim() === "")),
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
    void sendText(input);
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (shouldSubmitOnEnter({ key: e.key, shiftKey: e.shiftKey, isComposing: e.nativeEvent.isComposing })) {
      e.preventDefault();
      void sendText(input);
    }
  };

  const startRename = () => {
    if (!conversation) return;
    setRenameDraft(conversation.title);
    setRenameError(null);
    setRenaming(true);
  };

  const submitRename = async (e: FormEvent) => {
    e.preventDefault();
    if (!conversation) return;
    const err = validateConversationRename(renameDraft);
    if (err) {
      setRenameError(err);
      return;
    }
    try {
      const updated = await renameConversation(conversation.id, renameDraft.trim(), apiBase);
      setConversation(updated);
      setRenaming(false);
      onConversationUpdated?.(updated);
    } catch (apiErr) {
      setRenameError(classifyTutorError(apiErr).message);
    }
  };

  return (
    <div className="tutor-chat-shell" aria-label="AI Tutor Chat">
      <header className="tutor-chat-header">
        <div className="tutor-chat-header-left">
          {renaming && conversation ? (
            <form onSubmit={(e) => void submitRename(e)} className="tutor-rename-form">
              <label htmlFor="tutor-rename-input" className="workspace-sr-label">
                Rename conversation
              </label>
              <input
                id="tutor-rename-input"
                name="conversation_title"
                type="text"
                className="workspace-select tutor-rename-input"
                value={renameDraft}
                onChange={(e) => setRenameDraft(e.target.value)}
                maxLength={200}
                autoFocus
              />
              <button type="submit" className="workspace-mini-btn">
                Save
              </button>
              <button
                type="button"
                className="workspace-mini-btn"
                onClick={() => setRenaming(false)}
              >
                Cancel
              </button>
              {renameError && <span className="tutor-inline-error">{renameError}</span>}
            </form>
          ) : (
            <div className="tutor-chat-title-row">
              <h2 className="tutor-chat-title">{conversation ? conversation.title : "New Chat"}</h2>
              {conversation && (
                <button
                  type="button"
                  className="workspace-mini-btn"
                  onClick={startRename}
                  aria-label="Rename conversation"
                >
                  Rename
                </button>
              )}
            </div>
          )}
        </div>

        <div className="tutor-chat-header-right">
          <div className="tutor-header-revision-slot" />
          <button
            type="button"
            className="workspace-mini-btn"
            onClick={handleNewChat}
          >
            + New Chat
          </button>
        </div>
      </header>

      <div className="tutor-chat-stream" aria-live="polite">
        <div className="tutor-chat-stream-inner">
          {loadingHistory && (
            <StatusState variant="loading" title="Loading conversation..." message="Fetching saved messages." />
          )}

          {historyError && (
            <StatusState
              variant="error"
              title="Could not load conversation"
              message={historyError}
              actionLabel="Retry"
              onAction={() => activeConversationId && void loadConversation(activeConversationId)}
            />
          )}

          {!loadingHistory && !historyError && messages.length === 0 && (
            <div className="tutor-empty-state">
              <h3 className="tutor-empty-heading">What would you like to learn?</h3>
              <div className="tutor-starter-chips">
                {STARTER_PROMPTS.map((prompt) => (
                  <button
                    key={prompt}
                    type="button"
                    className="tutor-starter-chip"
                    onClick={() => void sendText(prompt)}
                  >
                    {prompt}
                  </button>
                ))}
              </div>
            </div>
          )}

          {messages.map((msg) => (
            <article
              key={msg.id}
              className={`chat-turn chat-turn-${msg.role}`}
              aria-label={msg.role === "user" ? "Your message" : "AI Tutor reply"}
            >
              <div className="chat-turn-role">
                {msg.role === "user" ? "You" : "Study Buddy"}
              </div>
              <div className="chat-turn-body">
                {msg.role === "assistant" ? (
                  msg.content ? (
                    <ChatMarkdown content={msg.content} />
                  ) : msg.streaming ? (
                    <span className="muted">Thinking...</span>
                  ) : null
                ) : (
                  <div className="chat-user-text">{msg.content}</div>
                )}
              </div>
            </article>
          ))}

          {streamError && (
            <StatusState variant="error" title="AI Tutor Error" message={streamError} />
          )}
          <div ref={streamEndRef} />
        </div>
      </div>

      <form onSubmit={handleSubmit} className="tutor-composer">
        <div className="tutor-composer-inner">
          <label htmlFor="tutor-chat-input" className="workspace-sr-label">
            Message AI Tutor
          </label>
          <textarea
            ref={textareaRef}
            id="tutor-chat-input"
            name="tutor_message"
            className="tutor-composer-textarea"
            rows={1}
            value={input}
            onChange={(e) => handleTextareaChange(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Ask a programming question... (Enter to send, Shift+Enter for new line)"
            maxLength={2000}
            disabled={streaming}
          />
          {streaming ? (
            <button
              type="button"
              className="workspace-icon-btn tutor-stop-btn"
              onClick={handleStop}
            >
              Stop
            </button>
          ) : (
            <button
              type="submit"
              className="workspace-primary-btn"
              disabled={!input.trim()}
            >
              Send
            </button>
          )}
        </div>
        {inputError && <div className="tutor-composer-error">{inputError}</div>}
      </form>
    </div>
  );
}
