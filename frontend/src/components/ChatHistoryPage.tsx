import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  listConversationMessages,
  listConversations,
  listCurriculumTopics,
  sendConversationMessage,
  summarizeConversation,
  type ChatMessageResponse,
  type ConversationResponse,
  type ConversationSummaryResponse,
  type TopicSummary,
} from "../api/client.ts";
import {
  classifyTutorError,
  prependSummaryPreservingHistory,
  sortMessagesChronologically,
  validateMessageInput,
  type ClassifiedTutorError,
} from "../tutorState.ts";
import { ConversationHeaderExtras } from "./ConversationHeaderExtras.tsx";
import { StatusState } from "./StatusState.tsx";

interface ChatHistoryPageProps {
  apiBase: string;
  initialConversationId?: string | null;
  onSelectConversation?: (conversationId: string | null) => void;
  onConversationUpdated?: (conv: ConversationResponse) => void;
}

export function ChatHistoryPage({
  apiBase,
  initialConversationId = null,
  onSelectConversation,
  onConversationUpdated,
}: ChatHistoryPageProps) {
  const [conversations, setConversations] = useState<ConversationResponse[]>([]);
  const [topicsById, setTopicsById] = useState<Record<string, TopicSummary>>({});
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<ClassifiedTutorError | null>(null);
  const [selectedId, setSelectedId] = useState<string>(initialConversationId ?? "");

  const [messages, setMessages] = useState<ChatMessageResponse[]>([]);
  const [messagesLoading, setMessagesLoading] = useState<boolean>(false);
  const [messagesError, setMessagesError] = useState<ClassifiedTutorError | null>(null);

  const [messageInput, setMessageInput] = useState<string>("");
  const [messageValidation, setMessageValidation] = useState<string | null>(null);
  const [sendPending, setSendPending] = useState<boolean>(false);
  const [sendError, setSendError] = useState<ClassifiedTutorError | null>(null);

  const [summariesByConv, setSummariesByConv] = useState<Record<string, ConversationSummaryResponse[]>>({});
  const [summaryPending, setSummaryPending] = useState<boolean>(false);
  const [summaryError, setSummaryError] = useState<ClassifiedTutorError | null>(null);

  const loadConversations = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [convList, topicList] = await Promise.all([
        listConversations(undefined, apiBase),
        listCurriculumTopics({}, apiBase).catch(() => [] as TopicSummary[]),
      ]);
      const map: Record<string, TopicSummary> = {};
      for (const t of topicList) {
        map[t.id] = t;
      }
      setTopicsById(map);
      setConversations(convList);
      setSelectedId((prev) => {
        if (initialConversationId && convList.some((c) => c.id === initialConversationId)) {
          return initialConversationId;
        }
        if (prev && convList.some((c) => c.id === prev)) return prev;
        return convList[0]?.id ?? "";
      });
    } catch (err) {
      setError(classifyTutorError(err));
    } finally {
      setLoading(false);
    }
  }, [apiBase, initialConversationId]);

  useEffect(() => {
    if (initialConversationId) {
      setSelectedId(initialConversationId);
    }
  }, [initialConversationId]);

  useEffect(() => {
    onSelectConversation?.(selectedId || null);
  }, [selectedId, onSelectConversation]);

  useEffect(() => {
    void loadConversations();
  }, [loadConversations]);

  const loadMessages = useCallback(async () => {
    if (!selectedId) {
      setMessages([]);
      return;
    }
    setMessagesLoading(true);
    setMessagesError(null);
    setSendError(null);
    setSummaryError(null);
    try {
      const rows = await listConversationMessages(selectedId, apiBase);
      setMessages(sortMessagesChronologically(rows));
    } catch (err) {
      setMessagesError(classifyTutorError(err));
    } finally {
      setMessagesLoading(false);
    }
  }, [apiBase, selectedId]);

  useEffect(() => {
    void loadMessages();
  }, [loadMessages]);

  const handleSendFollowUp = async (e: FormEvent) => {
    e.preventDefault();
    if (sendPending || !selectedId) return;
    const validationErr = validateMessageInput(messageInput);
    setMessageValidation(validationErr);
    if (validationErr) return;

    setSendPending(true);
    setSendError(null);
    try {
      const turn = await sendConversationMessage(
        selectedId,
        { content: messageInput.trim() },
        apiBase,
      );
      setMessages((prev) =>
        sortMessagesChronologically([...prev, turn.user_message, turn.assistant_message]),
      );
      setMessageInput("");
    } catch (err) {
      setSendError(classifyTutorError(err));
    } finally {
      setSendPending(false);
    }
  };

  const handleGenerateSummary = async () => {
    if (summaryPending || !selectedId) return;
    setSummaryPending(true);
    setSummaryError(null);
    try {
      const created = await summarizeConversation(selectedId, apiBase);
      setSummariesByConv((prev) => ({
        ...prev,
        [selectedId]: prependSummaryPreservingHistory(prev[selectedId] ?? [], created),
      }));
    } catch (err) {
      setSummaryError(classifyTutorError(err));
    } finally {
      setSummaryPending(false);
    }
  };

  if (loading) {
    return <StatusState variant="loading" title="Loading Chat History" message="Fetching saved conversations..." />;
  }

  if (error) {
    return (
      <StatusState
        variant={error.kind === "offline" ? "offline" : "error"}
        title={error.kind === "offline" ? "Backend Offline" : "Failed to Load Chat History"}
        message={error.message}
        actionLabel="Retry"
        onAction={() => void loadConversations()}
      />
    );
  }

  if (conversations.length === 0) {
    return (
      <StatusState
        variant="empty"
        title="No Saved Conversations"
        message="Start a permanent topic chat in the AI Tutor page to see your conversation history here."
      />
    );
  }

  const activeConversation = conversations.find((c) => c.id === selectedId) ?? null;
  const activeTopic = activeConversation?.topic_id ? topicsById[activeConversation.topic_id] : undefined;
  const activeSummaries = selectedId ? (summariesByConv[selectedId] ?? []) : [];

  return (
    <div className="tutor-chat-layout">
      <aside className="panel tutor-chat-sidebar" aria-label="Saved Conversations">
        <h3>Permanent Conversations ({conversations.length})</h3>
        <ul>
          {conversations.map((conv) => {
            const topic = conv.topic_id ? topicsById[conv.topic_id] : undefined;
            const topicLabel = topic
              ? topic.title
              : conv.custom_topic_title ?? "Open Topic";
            return (
              <li key={conv.id}>
                <button
                  type="button"
                  className={`tutor-list-btn ${conv.id === selectedId ? "active" : ""}`}
                  onClick={() => setSelectedId(conv.id)}
                >
                  <span>{conv.title}</span>
                  <small>{topicLabel} • {new Date(conv.updated_at).toLocaleString()}</small>
                </button>
              </li>
            );
          })}
        </ul>
      </aside>

      <div className="panel tutor-chat-thread">
        {activeConversation && (
          <div className="tutor-history-header">
            <div style={{ flex: "1 1 320px" }}>
              <ConversationHeaderExtras
                apiBase={apiBase}
                conversation={activeConversation}
                onConversationUpdated={(updated) => {
                  setConversations((prev) =>
                    prev.map((c) => (c.id === updated.id ? updated : c)),
                  );
                  onConversationUpdated?.(updated);
                }}
              />
              <p className="muted">
                Source:{" "}
                <strong>
                  {activeTopic
                    ? activeTopic.title
                    : activeConversation.custom_topic_title ?? "Open Topic"}
                </strong>{" "}
                • Created {new Date(activeConversation.created_at).toLocaleString()}
              </p>
            </div>
            <button
              type="button"
              className="workspace-mini-btn"
              onClick={() => void handleGenerateSummary()}
              disabled={summaryPending || messages.length === 0}
            >
              {summaryPending ? "Summarizing..." : "Summarize Conversation"}
            </button>
          </div>
        )}

        {summaryError && (
          <StatusState
            variant={summaryError.kind === "offline" || summaryError.kind === "unavailable" ? "offline" : "error"}
            title="Summary Failed"
            message={summaryError.message}
          />
        )}

        {activeSummaries.length > 0 && (
          <section className="tutor-summaries" aria-label="Conversation Summaries">
            <h4>Conversation Summaries ({activeSummaries.length})</h4>
            {activeSummaries.map((sum) => (
              <div key={sum.id} className="tutor-summary-card">
                <p>{sum.summary_text}</p>
                <small className="muted">
                  Generated by {sum.provenance.model} on {new Date(sum.created_at).toLocaleString()}
                </small>
              </div>
            ))}
          </section>
        )}

        {messagesLoading ? (
          <StatusState variant="loading" title="Loading Messages" message="Fetching conversation messages..." />
        ) : messagesError ? (
          <StatusState
            variant={messagesError.kind === "offline" ? "offline" : "error"}
            title="Failed to Load Messages"
            message={messagesError.message}
            actionLabel="Retry"
            onAction={() => void loadMessages()}
          />
        ) : (
          <>
            <div className="tutor-messages" aria-live="polite">
              {messages.length === 0 ? (
                <p className="muted">No messages in this conversation yet.</p>
              ) : (
                messages.map((msg) => (
                  <div key={msg.id} className={`tutor-message tutor-message-${msg.role}`}>
                    <div className="tutor-message-meta">
                      <strong>{msg.role === "user" ? "You" : "AI Tutor"}</strong>
                      <small>{new Date(msg.created_at).toLocaleString()}</small>
                    </div>
                    <p>{msg.content}</p>
                  </div>
                ))
              )}
            </div>

            {sendError && (
              <StatusState
                variant={sendError.kind === "offline" || sendError.kind === "unavailable" ? "offline" : "error"}
                title="Message Failed"
                message={sendError.message}
              />
            )}

            <form onSubmit={(e) => void handleSendFollowUp(e)} className="tutor-form">
              <label htmlFor="chat-history-followup" className="tutor-field">
                <span>Follow-up Message</span>
                <textarea
                  id="chat-history-followup"
                  name="chat_history_followup"
                  rows={2}
                  value={messageInput}
                  onChange={(e) => {
                    setMessageInput(e.target.value);
                    if (messageValidation) setMessageValidation(null);
                  }}
                  placeholder="Continue this conversation..."
                  disabled={sendPending}
                />
              </label>
              {messageValidation && <p className="field-error" role="alert">{messageValidation}</p>}
              <div>
                <button type="submit" className="btn-primary" disabled={sendPending}>
                  {sendPending ? "Sending..." : "Send Follow-up"}
                </button>
              </div>
            </form>
          </>
        )}
      </div>
    </div>
  );
}
