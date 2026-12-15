import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from "react";
import {
  checkTutorPrerequisites,
  createConversation,
  generateConversationRevision,
  listConversationMessages,
  listConversations,
  renameConversation,
  resolveTutorPrerequisites,
  streamContinueTutorMessage,
  streamTutorMessage,
  type ChatMessageResponse,
  type ConversationResponse,
  type ConversationRevisionResponse,
  type PrerequisiteCheckResponse,
  type PrerequisiteResolveAction,
  type ProgrammingLanguage,
  type StudentSettings,
} from "../api/client.ts";
import { validateConversationRename } from "../openTopicHelpers.ts";
import {
  appendContinuationChunk,
  buildTutorPrefillPrompt,
  canOpenChatRevision,
  classifyTutorError,
  formatTutorMessageWithCode,
  MAX_TUTOR_MESSAGE_CHARS,
  resolveTutorLanguageSlug,
  selectPrerequisiteResolvedMessage,
  shouldCloseRevisionOnKey,
  shouldShowTutorCharCounter,
  shouldSubmitOnEnter,
  sortMessagesChronologically,
  validateMessageInput,
} from "../tutorState.ts";
import type { PendingTutorTopic, WorkspaceLanguage } from "../workspaceState.ts";
import { useSpeechToText } from "../useSpeechToText.ts";
import { BrandLogo } from "./BrandLogo.tsx";
import { ChatMarkdown } from "./ChatMarkdown.tsx";
import { MicDictateButton } from "./MicDictateButton.tsx";
import { PrerequisiteModal } from "./PrerequisiteModal.tsx";
import { StatusState } from "./StatusState.tsx";

interface TutorPageProps {
  apiBase: string;
  settings: StudentSettings | null;
  workspaceLanguage?: WorkspaceLanguage;
  activeConversationId?: string | null;
  pendingTutorTopic?: PendingTutorTopic | null;
  onConsumePendingTutorTopic?: () => void;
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

function toUiMessages(rows: ChatMessageResponse[]): UiChatMessage[] {
  return sortMessagesChronologically(rows).map((row) => ({
    id: row.id,
    role: row.role === "assistant" ? "assistant" : "user",
    content: row.content,
  }));
}

export function TutorPage({
  apiBase,
  settings,
  workspaceLanguage = "python",
  activeConversationId = null,
  pendingTutorTopic = null,
  onConsumePendingTutorTopic,
  onSelectConversation,
  onConversationCreated,
  onConversationUpdated,
}: TutorPageProps) {
  const activeLangSlug = resolveTutorLanguageSlug(workspaceLanguage, settings?.preferred_language);

  const [conversation, setConversation] = useState<ConversationResponse | null>(null);
  const [messages, setMessages] = useState<UiChatMessage[]>([]);
  const [loadingHistory, setLoadingHistory] = useState<boolean>(false);
  const [historyError, setHistoryError] = useState<string | null>(null);

  const [input, setInput] = useState<string>("");
  const [codeDrawerOpen, setCodeDrawerOpen] = useState<boolean>(false);
  const [codeDraft, setCodeDraft] = useState<string>("");
  const [codeLang, setCodeLang] = useState<string>(activeLangSlug ?? "python");
  const [inputError, setInputError] = useState<string | null>(null);
  const [streaming, setStreaming] = useState<boolean>(false);
  const [streamError, setStreamError] = useState<string | null>(null);
  const [truncatedMessageId, setTruncatedMessageId] = useState<string | null>(null);
  const [checkingPrereq, setCheckingPrereq] = useState<boolean>(false);
  const [resolvingPrereq, setResolvingPrereq] = useState<boolean>(false);
  const [pendingPrereqPrompt, setPendingPrereqPrompt] = useState<{
    pendingMessage: string;
    checkResult: PrerequisiteCheckResponse;
  } | null>(null);

  const [renaming, setRenaming] = useState<boolean>(false);
  const [renameDraft, setRenameDraft] = useState<string>("");
  const [renameError, setRenameError] = useState<string | null>(null);

  const [revisionOpen, setRevisionOpen] = useState<boolean>(false);
  const [revisionLoading, setRevisionLoading] = useState<boolean>(false);
  const [revisionError, setRevisionError] = useState<string | null>(null);
  const [revisionData, setRevisionData] = useState<ConversationRevisionResponse | null>(null);

  const abortRef = useRef<AbortController | null>(null);
  const streamEndRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const skipNextLoadIdRef = useRef<string | null>(null);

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

  const handleSttTextChange = useCallback(
    (nextText: string) => {
      setInput(nextText);
      if (inputError) setInputError(null);
      requestAnimationFrame(() => resizeTextarea());
    },
    [inputError, resizeTextarea],
  );

  const stt = useSpeechToText({
    apiBase,
    text: input,
    onTextChange: handleSttTextChange,
    disabled: streaming,
    maxLength: MAX_TUTOR_MESSAGE_CHARS,
  });
  const abortSttRef = useRef(stt.abortListening);
  abortSttRef.current = stt.abortListening;
  const clearSttErrorRef = useRef(stt.clearError);
  clearSttErrorRef.current = stt.clearError;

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
    abortSttRef.current();
    clearSttErrorRef.current();
    setRevisionOpen(false);
    setRevisionError(null);
    setRevisionData(null);
    setTruncatedMessageId(null);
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
    if (!revisionOpen) return;
    const handleKey = (e: globalThis.KeyboardEvent) => {
      if (shouldCloseRevisionOnKey(e.key)) {
        setRevisionOpen(false);
      }
    };
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [revisionOpen]);

  useEffect(() => {
    if (!pendingTutorTopic) return;
    abortRef.current?.abort();
    abortRef.current = null;
    setStreaming(false);
    setStreamError(null);
    setInputError(null);
    setPendingPrereqPrompt(null);
    setConversation(null);
    setMessages([]);
    setInput(buildTutorPrefillPrompt(pendingTutorTopic));
    onSelectConversation?.(null);
    onConsumePendingTutorTopic?.();
    requestAnimationFrame(() => {
      resizeTextarea();
      textareaRef.current?.focus();
    });
  }, [pendingTutorTopic, onConsumePendingTutorTopic, onSelectConversation, resizeTextarea]);

  useEffect(() => {
    if (!codeDraft.trim() && activeLangSlug) {
      setCodeLang(activeLangSlug);
    }
  }, [activeLangSlug, codeDraft]);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  const handleTextareaChange = (val: string) => {
    setInput(val);
    stt.syncExternalTextEdit(val);
    if (inputError) setInputError(null);
    resizeTextarea();
  };

  const handleNewChat = () => {
    stt.abortListening();
    stt.clearError();
    abortRef.current?.abort();
    abortRef.current = null;
    setStreaming(false);
    setStreamError(null);
    setInputError(null);
    setCodeDraft("");
    setCodeDrawerOpen(false);
    setTruncatedMessageId(null);
    setRenaming(false);
    setRenameError(null);
    setRevisionOpen(false);
    setRevisionError(null);
    setRevisionData(null);
    setTruncatedMessageId(null);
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

  const executeSend = async (
    text: string,
    convOverride: ConversationResponse | null = conversation,
    prerequisiteInstruction: string | null = null,
  ) => {
    setInput("");
    setCodeDraft("");
    setCodeDrawerOpen(false);
    if (textareaRef.current) {
      textareaRef.current.style.height = "auto";
      textareaRef.current.style.overflowY = "hidden";
    }
    setInputError(null);
    setStreamError(null);
    setTruncatedMessageId(null);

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
      let targetConv = convOverride;
      if (!targetConv) {
        const created = await createConversation(
          {
            prompt: text,
            language_slug: activeLangSlug,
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
            const finalId = meta.assistant_message_id ?? meta.message_id ?? asstTempId;
            setMessages((prev) =>
              prev.map((m) =>
                m.id === asstTempId
                  ? { ...m, id: finalId, streaming: false }
                  : m,
              ),
            );
            setTruncatedMessageId(meta.truncated ? finalId : null);
          },
          onError: (err) => {
            setStreamError(err.message);
            setMessages((prev) =>
              prev.filter((m) => !(m.id === asstTempId && m.content.trim() === "")),
            );
          },
        },
        controller.signal,
        fetch,
        prerequisiteInstruction,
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

  const handleContinueGenerating = async (messageId: string) => {
    if (!conversation || streaming || checkingPrereq || resolvingPrereq) return;
    setStreamError(null);
    setTruncatedMessageId(null);
    setStreaming(true);
    setMessages((prev) =>
      prev.map((m) => (m.id === messageId ? { ...m, streaming: true } : m)),
    );

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      await streamContinueTutorMessage(
        apiBase,
        conversation.id,
        messageId,
        {
          onToken: (chunk) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === messageId
                  ? { ...m, content: appendContinuationChunk(m.content, chunk) }
                  : m,
              ),
            );
          },
          onDone: (meta) => {
            const finalId = meta.assistant_message_id ?? meta.message_id ?? messageId;
            setMessages((prev) =>
              prev.map((m) => (m.id === messageId ? { ...m, id: finalId, streaming: false } : m)),
            );
            setTruncatedMessageId(meta.truncated ? finalId : null);
          },
          onError: (err) => {
            setStreamError(err.message);
          },
        },
        controller.signal,
      );
    } catch (err) {
      if ((err as { name?: string })?.name !== "AbortError") {
        setStreamError(classifyTutorError(err).message);
      }
    } finally {
      abortRef.current = null;
      setStreaming(false);
      setMessages((prev) => prev.map((m) => (m.streaming ? { ...m, streaming: false } : m)));
    }
  };

  const sendText = async (rawText: string) => {
    if (streaming || checkingPrereq || resolvingPrereq) return;
    stt.abortListening();
    stt.clearError();
    const validationErr = validateMessageInput(rawText);
    if (validationErr) {
      setInputError(validationErr);
      return;
    }
    const text = rawText.trim();

    setCheckingPrereq(true);
    let checkRes: PrerequisiteCheckResponse | null = null;
    try {
      const timeoutPromise = new Promise<null>((resolve) =>
        window.setTimeout(() => resolve(null), 2500),
      );
      checkRes = await Promise.race([
        checkTutorPrerequisites(
          {
            message: text,
            language_slug: activeLangSlug ?? null,
            conversation_id: conversation?.id ?? null,
          },
          apiBase,
        ),
        timeoutPromise,
      ]);
    } catch {
      // Fail open: proceed directly to normal streaming if prerequisite check fails
      checkRes = null;
    } finally {
      setCheckingPrereq(false);
    }

    if (
      checkRes &&
      checkRes.should_prompt &&
      checkRes.target_topic &&
      checkRes.missing_prerequisites.length > 0
    ) {
      setPendingPrereqPrompt({ pendingMessage: text, checkResult: checkRes });
      return;
    }

    await executeSend(text, conversation, null);
  };

  const handleResolvePrerequisiteAction = async (action: PrerequisiteResolveAction) => {
    if (!pendingPrereqPrompt || resolvingPrereq) return;
    const { pendingMessage, checkResult } = pendingPrereqPrompt;
    if (!checkResult.target_topic) {
      setPendingPrereqPrompt(null);
      await executeSend(pendingMessage, conversation, null);
      return;
    }

    setResolvingPrereq(true);
    let targetConv = conversation;
    let messageToSend = pendingMessage;
    let promptInstruction: string | null = null;
    try {
      if (!targetConv) {
        const created = await createConversation(
          {
            prompt: pendingMessage,
            language_slug: activeLangSlug,
          },
          apiBase,
        );
        targetConv = created;
        skipNextLoadIdRef.current = created.id;
        setConversation(created);
        onSelectConversation?.(created.id);
        onConversationCreated?.(created);
      }

      const resolved = await resolveTutorPrerequisites(
        {
          conversation_id: targetConv.id,
          target_topic_slug: checkResult.target_topic.slug,
          prerequisite_topic_slugs: checkResult.missing_prerequisites.map((p) => p.slug),
          action,
          original_message: pendingMessage,
        },
        apiBase,
      );
      const selected = selectPrerequisiteResolvedMessage(action, pendingMessage, resolved);
      messageToSend = selected.messageToSend;
      promptInstruction = selected.prerequisiteInstruction;
    } catch {
      // Fail open so student can still receive a Tutor response
      messageToSend = pendingMessage;
      promptInstruction = null;
    } finally {
      setResolvingPrereq(false);
      setPendingPrereqPrompt(null);
    }

    await executeSend(messageToSend, targetConv, promptInstruction);
  };

  const handleCancelPrereqModal = () => {
    if (resolvingPrereq) return;
    setPendingPrereqPrompt(null);
    requestAnimationFrame(() => textareaRef.current?.focus());
  };

  const composedMessage = formatTutorMessageWithCode(input, codeDraft, codeLang);
  const composedLength = composedMessage.length;
  const showCharCounter = shouldShowTutorCharCounter(composedLength);
  const isOverCharLimit = composedLength > MAX_TUTOR_MESSAGE_CHARS;

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    void sendText(composedMessage);
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (shouldSubmitOnEnter({ key: e.key, shiftKey: e.shiftKey, isComposing: e.nativeEvent.isComposing })) {
      e.preventDefault();
      void sendText(composedMessage);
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

  const openRevision = async () => {
    if (!conversation || !canOpenChatRevision(conversation.id, messages.length, streaming)) {
      return;
    }
    setRevisionOpen(true);
    setRevisionLoading(true);
    setRevisionError(null);
    try {
      const res = await generateConversationRevision(apiBase, conversation.id);
      setRevisionData(res);
    } catch (err) {
      setRevisionError(classifyTutorError(err).message);
    } finally {
      setRevisionLoading(false);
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
          <div className="tutor-header-revision-slot">
            <button
              type="button"
              className="workspace-mini-btn"
              onClick={() => void openRevision()}
              disabled={!canOpenChatRevision(conversation?.id ?? null, messages.length, streaming)}
              title="Generate a concise revision sheet from this chat"
            >
              Revision
            </button>
          </div>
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
              <div className="tutor-empty-hero-logo">
                <BrandLogo size="xl" />
              </div>
              <h3 className="tutor-empty-heading">What would you like to learn?</h3>
              <p className="tutor-empty-subtitle">
                Local AI programming tutor for Python, C++, and Java.
              </p>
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
                {msg.role === "assistant" && <BrandLogo size="xs" />}
                <span>{msg.role === "user" ? "You" : "Study Buddy"}</span>
              </div>
              <div className="chat-turn-body">
                {msg.role === "assistant" ? (
                  msg.content ? (
                    <>
                      <ChatMarkdown content={msg.content} />
                      {msg.streaming && (
                        <div className="ai-streaming-status" role="status">
                          <BrandLogo size="xs" animated />
                          <span>Generating response...</span>
                        </div>
                      )}
                    </>
                  ) : msg.streaming ? (
                    <span className="ai-thinking-indicator" role="status">
                      <BrandLogo size="sm" animated />
                      <span>Study Buddy is thinking...</span>
                    </span>
                  ) : null
                ) : (
                  <div className="chat-user-text">{msg.content}</div>
                )}
                {msg.role === "assistant" &&
                  !msg.streaming &&
                  !streaming &&
                  truncatedMessageId === msg.id && (
                    <div className="tutor-continue-row">
                      <span className="tutor-continue-caption">
                        Response reached length limit
                      </span>
                      <button
                        type="button"
                        className="workspace-mini-btn tutor-continue-btn"
                        onClick={() => void handleContinueGenerating(msg.id)}
                      >
                        Continue generating
                      </button>
                    </div>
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
        {codeDrawerOpen && (
          <div className="tutor-code-drawer" aria-label="Paste code snippet">
            <div className="tutor-code-drawer-header">
              <div className="tutor-code-drawer-controls">
                <label htmlFor="tutor-code-lang" className="workspace-sr-label">
                  Code language
                </label>
                <select
                  id="tutor-code-lang"
                  className="workspace-select"
                  value={codeLang}
                  onChange={(e) => setCodeLang(e.target.value)}
                  disabled={streaming || checkingPrereq || resolvingPrereq}
                >
                  <option value="python">Python 3.12</option>
                  <option value="cpp">C++20</option>
                  <option value="java">Java 25</option>
                  <option value="">Plain Text</option>
                </select>
                <span className="muted">Attached as a Markdown code block on send</span>
              </div>
              <button
                type="button"
                className="workspace-mini-btn"
                onClick={() => setCodeDrawerOpen(false)}
              >
                Close
              </button>
            </div>
            <label htmlFor="tutor-code-textarea" className="workspace-sr-label">
              Paste code
            </label>
            <textarea
              id="tutor-code-textarea"
              className="tutor-code-textarea"
              value={codeDraft}
              onChange={(e) => {
                setCodeDraft(e.target.value);
                if (inputError) setInputError(null);
              }}
              placeholder="Paste your program or code snippet here (up to 16,000 characters total)..."
              maxLength={MAX_TUTOR_MESSAGE_CHARS}
              disabled={streaming || checkingPrereq || resolvingPrereq}
            />
          </div>
        )}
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
            placeholder="Ask a programming question or paste code... (Enter to send, Shift+Enter for new line)"
            maxLength={MAX_TUTOR_MESSAGE_CHARS}
            disabled={streaming || checkingPrereq || resolvingPrereq}
          />
          <button
            type="button"
            className={`workspace-mini-btn tutor-paste-code-btn${codeDrawerOpen ? " workspace-icon-btn-active" : ""}`}
            aria-expanded={codeDrawerOpen}
            disabled={streaming || checkingPrereq || resolvingPrereq}
            onClick={() => setCodeDrawerOpen((prev) => !prev)}
          >
            + Paste Code
          </button>
          <MicDictateButton
            status={stt.status}
            disabled={streaming || checkingPrereq || resolvingPrereq}
            onToggle={stt.toggleListening}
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
              disabled={!composedMessage || checkingPrereq || resolvingPrereq}
            >
              {checkingPrereq ? "Checking..." : "Send"}
            </button>
          )}
        </div>
        {showCharCounter && (
          <div
            className={`tutor-char-counter${isOverCharLimit ? " tutor-char-counter--over" : ""}`}
            aria-live="polite"
          >
            {composedLength.toLocaleString()} / 16,000
          </div>
        )}
        {inputError && <div className="tutor-composer-error">{inputError}</div>}
        {stt.error && (
          <div className="tutor-composer-error" role="alert">
            {stt.error}
          </div>
        )}
      </form>

      {revisionOpen && (
        <div
          className="tutor-revision-backdrop"
          role="presentation"
          onClick={() => setRevisionOpen(false)}
        >
          <div
            className="tutor-revision-modal"
            role="dialog"
            aria-modal="true"
            aria-label="Chat Revision Sheet"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="tutor-revision-header">
              <div className="tutor-revision-title-group">
                <h3>Chat Revision Sheet</h3>
                {revisionData?.source === "deterministic_fallback" && (
                  <span className="tutor-revision-badge">Offline summary</span>
                )}
              </div>
              <div className="tutor-revision-actions">
                <button
                  type="button"
                  className="workspace-mini-btn"
                  onClick={() => void openRevision()}
                  disabled={revisionLoading}
                >
                  {revisionLoading ? "Refreshing..." : "Refresh"}
                </button>
                <button
                  type="button"
                  className="workspace-mini-btn"
                  onClick={() => setRevisionOpen(false)}
                >
                  Close
                </button>
              </div>
            </div>
            <div className="tutor-revision-body">
              {revisionLoading && !revisionData && (
                <StatusState
                  variant="loading"
                  title="Generating revision sheet..."
                  message="Summarizing key concepts, syntax, and pitfalls from this conversation."
                />
              )}
              {revisionError && (
                <StatusState
                  variant="error"
                  title="Could not generate revision sheet"
                  message={revisionError}
                  actionLabel="Retry"
                  onAction={() => void openRevision()}
                />
              )}
              {!revisionError && revisionData && (
                <ChatMarkdown content={revisionData.markdown} />
              )}
            </div>
          </div>
        </div>
      )}
      {pendingPrereqPrompt && pendingPrereqPrompt.checkResult.target_topic && (
        <PrerequisiteModal
          targetTopic={pendingPrereqPrompt.checkResult.target_topic}
          missingPrerequisites={pendingPrereqPrompt.checkResult.missing_prerequisites}
          resolving={resolvingPrereq}
          onSelectAction={(action) => void handleResolvePrerequisiteAction(action)}
          onCancel={handleCancelPrereqModal}
        />
      )}
    </div>
  );
}
