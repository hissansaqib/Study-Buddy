import { useEffect, useState, type FormEvent } from "react";
import {
  listCurriculumTopics,
  tempChatApproveInsights,
  tempChatExtractInsights,
  tempChatReply,
  type TempChatApprovedEventResponse,
  type TempChatTurn,
  type TopicSummary,
} from "../api/client.ts";
import { resolveTempChatInheritedContext } from "../openTopicHelpers.ts";
import {
  boundTempChatHistory,
  classifyTutorError,
  toggleInsightSelection,
  validateMessageInput,
  type ClassifiedTutorError,
} from "../tutorState.ts";
import type { WorkspaceLanguage } from "../workspaceState.ts";
import { StatusState } from "./StatusState.tsx";

interface TempChatPageProps {
  apiBase: string;
  contextTopicSlug?: string | null;
  contextTopicTitle?: string | null;
  contextLanguage?: WorkspaceLanguage;
  compact?: boolean;
  ephemeralMessages?: EphemeralMessage[];
  onEphemeralMessagesChange?: (messages: EphemeralMessage[]) => void;
}

export interface EphemeralMessage extends TempChatTurn {
  id: string;
  createdAt: string;
  model?: string;
}

export function TempChatPage({
  apiBase,
  contextTopicSlug = null,
  contextTopicTitle = null,
  contextLanguage = "python",
  compact = false,
  ephemeralMessages,
  onEphemeralMessagesChange,
}: TempChatPageProps) {
  const [topics, setTopics] = useState<TopicSummary[]>([]);
  const [useWorkspaceContext, setUseWorkspaceContext] = useState<boolean>(true);
  const [customizeContextOpen, setCustomizeContextOpen] = useState<boolean>(false);
  const [selectedTopicSlug, setSelectedTopicSlug] = useState<string>(contextTopicSlug ?? "");

  const [internalMessages, setInternalMessages] = useState<EphemeralMessage[]>([]);
  const messages = ephemeralMessages ?? internalMessages;
  const setMessages = (updater: EphemeralMessage[] | ((prev: EphemeralMessage[]) => EphemeralMessage[])) => {
    const next = typeof updater === "function" ? updater(messages) : updater;
    if (onEphemeralMessagesChange) {
      onEphemeralMessagesChange(next);
    } else {
      setInternalMessages(next);
    }
  };
  const [messageInput, setMessageInput] = useState<string>("");
  const [messageValidation, setMessageValidation] = useState<string | null>(null);
  const [sendPending, setSendPending] = useState<boolean>(false);
  const [sendError, setSendError] = useState<ClassifiedTutorError | null>(null);

  const [extractPending, setExtractPending] = useState<boolean>(false);
  const [extractError, setExtractError] = useState<ClassifiedTutorError | null>(null);
  const [candidateInsights, setCandidateInsights] = useState<string[]>([]);
  const [selectedInsights, setSelectedInsights] = useState<string[]>([]);

  const [approvePending, setApprovePending] = useState<boolean>(false);
  const [approveError, setApproveError] = useState<ClassifiedTutorError | null>(null);
  const [approvedEvent, setApprovedEvent] = useState<TempChatApprovedEventResponse | null>(null);

  useEffect(() => {
    if (!customizeContextOpen || topics.length > 0) return;
    void listCurriculumTopics({}, apiBase)
      .then((list) => setTopics(list))
      .catch(() => setTopics([]));
  }, [apiBase, customizeContextOpen, topics.length]);

  useEffect(() => {
    if (contextTopicSlug !== null && contextTopicSlug !== undefined) {
      setSelectedTopicSlug(contextTopicSlug);
    }
  }, [contextTopicSlug]);

  const inheritedContext = resolveTempChatInheritedContext({
    useWorkspaceContext,
    overrideTopicSlug: selectedTopicSlug,
    workspaceTopicSlug: contextTopicSlug,
    workspaceTopicTitle: contextTopicTitle,
    workspaceLanguage: contextLanguage,
  });

  const handleResetChat = () => {
    setMessages([]);
    setMessageInput("");
    setMessageValidation(null);
    setSendError(null);
    setExtractError(null);
    setCandidateInsights([]);
    setSelectedInsights([]);
    setApproveError(null);
    setApprovedEvent(null);
  };

  const handleSend = async (e: FormEvent) => {
    e.preventDefault();
    if (sendPending) return;
    const validationErr = validateMessageInput(messageInput);
    setMessageValidation(validationErr);
    if (validationErr) return;

    const trimmed = messageInput.trim();
    const boundedHistory: TempChatTurn[] = boundTempChatHistory(
      messages.map((m) => ({ role: m.role, content: m.content })),
    );

    setSendPending(true);
    setSendError(null);
    try {
      const res = await tempChatReply(
        {
          topic_slug: inheritedContext.topic_slug,
          topic_title: inheritedContext.topic_title,
          language_slug: inheritedContext.language_slug,
          message: trimmed,
          history: boundedHistory,
        },
        apiBase,
      );
      const now = new Date().toISOString();
      const userMsg: EphemeralMessage = {
        id: `u-${Date.now()}`,
        role: "user",
        content: trimmed,
        createdAt: now,
      };
      const assistantMsg: EphemeralMessage = {
        id: `a-${Date.now() + 1}`,
        role: "assistant",
        content: res.summary_text ?? res.error_message ?? "(No response)",
        createdAt: now,
        model: res.provenance.model,
      };
      setMessages((prev) => [...prev, userMsg, assistantMsg]);
      setMessageInput("");
    } catch (err) {
      setSendError(classifyTutorError(err));
    } finally {
      setSendPending(false);
    }
  };

  const handleExtractInsights = async () => {
    if (extractPending || messages.length === 0) return;
    setExtractPending(true);
    setExtractError(null);
    setApprovedEvent(null);
    try {
      const boundedHistory: TempChatTurn[] = boundTempChatHistory(
        messages.map((m) => ({ role: m.role, content: m.content })),
      );
      const res = await tempChatExtractInsights(
        {
          topic_slug: inheritedContext.topic_slug,
          topic_title: inheritedContext.topic_title,
          language_slug: inheritedContext.language_slug,
          history: boundedHistory,
        },
        apiBase,
      );
      setCandidateInsights(res.structured_items);
      setSelectedInsights([]);
    } catch (err) {
      setExtractError(classifyTutorError(err));
    } finally {
      setExtractPending(false);
    }
  };

  const handleApproveSelected = async () => {
    if (approvePending || selectedInsights.length === 0) return;
    setApprovePending(true);
    setApproveError(null);
    try {
      const idempotencyKey = `temp-chat-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
      const ev = await tempChatApproveInsights(
        {
          topic_slug: inheritedContext.topic_slug,
          topic_title: inheritedContext.topic_title,
          language_slug: inheritedContext.language_slug,
          idempotency_key: idempotencyKey,
          insights: selectedInsights,
        },
        apiBase,
      );
      setApprovedEvent(ev);
    } catch (err) {
      setApproveError(classifyTutorError(err));
    } finally {
      setApprovePending(false);
    }
  };

  const idPrefix = compact ? "workspace-temp-chat" : "temp-chat";

  return (
    <div className={`tutor-workspace${compact ? " workspace-compact temp-chat-compact-shell" : ""}`}>
      <section className="panel" aria-label="Temporary Chat Privacy Notice">
        <div className="tutor-chat-notice">
          <strong>Temporary AI Chat (Not Saved):</strong> Messages here exist only in memory for this session.
          They are never saved to your database, chat history, logs, or browser storage.
        </div>

        <div className="temp-chat-context-bar">
          <span className="badge" title="Active Temporary Chat context">
            Context: {inheritedContext.summaryLabel}
          </span>
          <div className="temp-chat-actions">
            <button
              type="button"
              className="workspace-mini-btn"
              aria-expanded={customizeContextOpen}
              onClick={() => setCustomizeContextOpen((prev) => !prev)}
            >
              {customizeContextOpen ? "Hide Context" : "Change Context"}
            </button>
            <button
              type="button"
              className="workspace-mini-btn"
              onClick={handleResetChat}
              disabled={messages.length === 0 && candidateInsights.length === 0}
            >
              Clear
            </button>
            <button
              type="button"
              className="workspace-mini-btn"
              onClick={() => void handleExtractInsights()}
              disabled={extractPending || messages.length === 0}
            >
              {extractPending ? "Extracting..." : "Extract Insights"}
            </button>
          </div>
        </div>

        {customizeContextOpen && (
          <div className="tutor-topic-controls temp-chat-override-panel">
            <label htmlFor={`${idPrefix}-inherit`} className="temp-chat-inherit-toggle">
              <input
                id={`${idPrefix}-inherit`}
                name="temp_chat_inherit_workspace"
                type="checkbox"
                checked={useWorkspaceContext}
                onChange={(e) => setUseWorkspaceContext(e.target.checked)}
              />
              <span>Inherit active workspace topic &amp; language</span>
            </label>
            {!useWorkspaceContext && (
              <label htmlFor={`${idPrefix}-topic`} className="tutor-field tutor-field-grow">
                <span>Override Topic Context</span>
                <select
                  id={`${idPrefix}-topic`}
                  name="temp_chat_topic"
                  value={selectedTopicSlug}
                  onChange={(e) => setSelectedTopicSlug(e.target.value)}
                  aria-label="Override topic context"
                >
                  <option value="">General Programming (no topic)</option>
                  {topics.map((t) => (
                    <option key={t.slug} value={t.slug}>
                      {t.title} ({t.language_slug ?? "language-neutral"})
                    </option>
                  ))}
                </select>
              </label>
            )}
          </div>
        )}
      </section>

      <section className="panel temp-chat-messages-panel" aria-label="Temporary Chat Messages">
        <div className="tutor-messages" aria-live="polite">
          {messages.length === 0 ? (
            <StatusState
              variant="empty"
              title="Ephemeral Session Ready"
              message="Ask a quick question below. Nothing in this thread is persisted."
            />
          ) : (
            messages.map((msg) => (
              <div key={msg.id} className={`tutor-message tutor-message-${msg.role}`}>
                <div className="tutor-message-meta">
                  <strong>{msg.role === "user" ? "You" : "AI Tutor (Temporary)"}</strong>
                  <small>{new Date(msg.createdAt).toLocaleTimeString()}</small>
                </div>
                <p>{msg.content}</p>
                {msg.model && <small className="muted tutor-provenance">{msg.model}</small>}
              </div>
            ))
          )}
        </div>

        {sendPending && (
          <StatusState variant="loading" title="Thinking..." message="Requesting stateless reply..." />
        )}
        {sendError && (
          <StatusState
            variant={sendError.kind === "offline" || sendError.kind === "unavailable" ? "offline" : "error"}
            title="Temporary Chat Error"
            message={sendError.message}
          />
        )}

        <form onSubmit={(e) => void handleSend(e)} className="tutor-form">
          <label htmlFor={`${idPrefix}-message`} className="tutor-field">
            <span>Message</span>
            <textarea
              id={`${idPrefix}-message`}
              name="temp_chat_message"
              rows={2}
              value={messageInput}
              onChange={(e) => {
                setMessageInput(e.target.value);
                if (messageValidation) setMessageValidation(null);
              }}
              placeholder="Ask anything without saving to chat history..."
              disabled={sendPending}
            />
          </label>
          {messageValidation && <p className="field-error" role="alert">{messageValidation}</p>}
          <div>
            <button type="submit" className="btn-primary" disabled={sendPending}>
              {sendPending ? "Sending..." : "Send"}
            </button>
          </div>
        </form>
      </section>

      {(extractError || candidateInsights.length > 0 || approvedEvent) && (
        <section className="panel" aria-label="Optional Insight Extraction">
          <h3>Optional Learning Insights</h3>
          <p className="muted">
            Select only the insights you want to record. Your temporary chat transcript is never stored.
          </p>

          {extractError && (
            <StatusState
              variant={extractError.kind === "offline" || extractError.kind === "unavailable" ? "offline" : "error"}
              title="Extraction Failed"
              message={extractError.message}
            />
          )}

          {candidateInsights.length > 0 && (
            <div className="tutor-form">
              {candidateInsights.map((insight, idx) => (
                <label
                  key={idx}
                  htmlFor={`${idPrefix}-insight-${idx}`}
                  style={{ display: "flex", gap: "0.5rem", alignItems: "center" }}
                >
                  <input
                    id={`${idPrefix}-insight-${idx}`}
                    name={`temp_chat_insight_${idx}`}
                    type="checkbox"
                    checked={selectedInsights.includes(insight)}
                    onChange={() => setSelectedInsights((prev) => toggleInsightSelection(prev, insight))}
                    disabled={approvePending}
                  />
                  <span>{insight}</span>
                </label>
              ))}
              <div>
                <button
                  type="button"
                  className="btn-primary"
                  onClick={() => void handleApproveSelected()}
                  disabled={approvePending || selectedInsights.length === 0}
                >
                  {approvePending ? "Recording..." : "Approve & Record Selected"}
                </button>
              </div>
            </div>
          )}

          {approveError && (
            <StatusState variant="error" title="Approval Failed" message={approveError.message} />
          )}

          {approvedEvent && (
            <div className="tutor-result-card" role="status">
              <strong>Insights Recorded:</strong> Saved {selectedInsights.length} approved signal(s) as{" "}
              <code>{approvedEvent.event_type}</code>.
            </div>
          )}
        </section>
      )}
    </div>
  );
}
