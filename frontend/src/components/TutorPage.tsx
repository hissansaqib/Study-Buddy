import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  createConversation,
  explainConcept,
  generateLecture,
  listConversationMessages,
  listConversations,
  listCurriculumLanguages,
  listCurriculumTopics,
  listLectures,
  sendConversationMessage,
  type AITaskResponse,
  type ChatMessageResponse,
  type ConversationResponse,
  type DifficultyLevel,
  type GeneratedLectureResponse,
  type LanguageSummary,
  type StudentSettings,
  type TopicSummary,
} from "../api/client.ts";
import {
  classifyTutorError,
  extractLectureSections,
  sortMessagesChronologically,
  validateConversationTitle,
  validateMessageInput,
  validateQuestionInput,
  type ClassifiedTutorError,
} from "../tutorState.ts";
import { StatusState } from "./StatusState.tsx";
import { HintPanel } from "./HintPanel.tsx";

interface TutorPageProps {
  apiBase: string;
  settings: StudentSettings | null;
  onTopicChange?: (slug: string | null) => void;
}

type TutorTab = "explain" | "lecture" | "chat";

function renderErrorBanner(err: ClassifiedTutorError, onRetry?: () => void) {
  const variant = err.kind === "offline" || err.kind === "unavailable" ? "offline" : "error";
  const title =
    err.kind === "busy"
      ? "AI Tutor Busy"
      : err.kind === "unavailable"
        ? "Local AI Runtime Unavailable"
        : err.kind === "validation"
          ? "Invalid Request"
          : err.kind === "offline"
            ? "Backend Offline"
            : "Request Failed";
  return (
    <StatusState
      variant={variant}
      title={title}
      message={err.message}
      actionLabel={onRetry ? "Retry" : undefined}
      onAction={onRetry}
    />
  );
}

export function TutorPage({ apiBase, settings, onTopicChange }: TutorPageProps) {
  const [topics, setTopics] = useState<TopicSummary[]>([]);
  const [languages, setLanguages] = useState<LanguageSummary[]>([]);
  const [languageFilter, setLanguageFilter] = useState<string>("");
  const [selectedSlug, setSelectedSlug] = useState<string>("");
  const [topicsLoading, setTopicsLoading] = useState<boolean>(true);
  const [topicsError, setTopicsError] = useState<ClassifiedTutorError | null>(null);

  const [activeTab, setActiveTab] = useState<TutorTab>("explain");

  // Concept Explanation state
  const [question, setQuestion] = useState<string>("");
  const [explainValidation, setExplainValidation] = useState<string | null>(null);
  const [explainPending, setExplainPending] = useState<boolean>(false);
  const [explainError, setExplainError] = useState<ClassifiedTutorError | null>(null);
  const [explainResult, setExplainResult] = useState<AITaskResponse | null>(null);

  // Lecture Generation state
  const [difficulty, setDifficulty] = useState<DifficultyLevel>(
    settings?.preferred_difficulty ?? "beginner",
  );
  const [lecturePending, setLecturePending] = useState<boolean>(false);
  const [lectureError, setLectureError] = useState<ClassifiedTutorError | null>(null);
  const [lecturesLoading, setLecturesLoading] = useState<boolean>(false);
  const [lectures, setLectures] = useState<GeneratedLectureResponse[]>([]);
  const [selectedLectureId, setSelectedLectureId] = useState<string>("");

  // Permanent Topic Chat state
  const [conversations, setConversations] = useState<ConversationResponse[]>([]);
  const [conversationsLoading, setConversationsLoading] = useState<boolean>(false);
  const [conversationsError, setConversationsError] = useState<ClassifiedTutorError | null>(null);
  const [selectedConversationId, setSelectedConversationId] = useState<string>("");
  const [newChatTitle, setNewChatTitle] = useState<string>("");
  const [chatTitleValidation, setChatTitleValidation] = useState<string | null>(null);
  const [createChatPending, setCreateChatPending] = useState<boolean>(false);

  const [messages, setMessages] = useState<ChatMessageResponse[]>([]);
  const [messagesLoading, setMessagesLoading] = useState<boolean>(false);
  const [messagesError, setMessagesError] = useState<ClassifiedTutorError | null>(null);
  const [messageInput, setMessageInput] = useState<string>("");
  const [messageValidation, setMessageValidation] = useState<string | null>(null);
  const [sendPending, setSendPending] = useState<boolean>(false);
  const [sendError, setSendError] = useState<ClassifiedTutorError | null>(null);

  const loadCurriculum = useCallback(async () => {
    setTopicsLoading(true);
    setTopicsError(null);
    try {
      const [langs, topicList] = await Promise.all([
        listCurriculumLanguages(apiBase),
        listCurriculumTopics({ languageSlug: languageFilter || undefined }, apiBase),
      ]);
      setLanguages(langs);
      setTopics(topicList);
      setSelectedSlug((prev) => {
        if (prev && topicList.some((t) => t.slug === prev)) return prev;
        return topicList[0]?.slug ?? "";
      });
    } catch (err) {
      setTopicsError(classifyTutorError(err));
    } finally {
      setTopicsLoading(false);
    }
  }, [apiBase, languageFilter]);

  useEffect(() => {
    void loadCurriculum();
  }, [loadCurriculum]);

  useEffect(() => {
    onTopicChange?.(selectedSlug || null);
  }, [selectedSlug, onTopicChange]);

  const selectedTopic = topics.find((t) => t.slug === selectedSlug) ?? null;

  const loadTopicLectures = useCallback(async () => {
    if (!selectedSlug) {
      setLectures([]);
      setSelectedLectureId("");
      return;
    }
    setLecturesLoading(true);
    setLectureError(null);
    try {
      const rows = await listLectures(selectedSlug, apiBase);
      setLectures(rows);
      setSelectedLectureId((prev) => (prev && rows.some((l) => l.id === prev) ? prev : rows[0]?.id ?? ""));
    } catch (err) {
      setLectureError(classifyTutorError(err));
    } finally {
      setLecturesLoading(false);
    }
  }, [apiBase, selectedSlug]);

  const loadTopicConversations = useCallback(async () => {
    if (!selectedSlug) {
      setConversations([]);
      setSelectedConversationId("");
      return;
    }
    setConversationsLoading(true);
    setConversationsError(null);
    try {
      const rows = await listConversations(selectedSlug, apiBase);
      setConversations(rows);
      setSelectedConversationId((prev) =>
        prev && rows.some((c) => c.id === prev) ? prev : rows[0]?.id ?? "",
      );
    } catch (err) {
      setConversationsError(classifyTutorError(err));
    } finally {
      setConversationsLoading(false);
    }
  }, [apiBase, selectedSlug]);

  useEffect(() => {
    setExplainResult(null);
    setExplainError(null);
    void loadTopicLectures();
    void loadTopicConversations();
  }, [loadTopicLectures, loadTopicConversations]);

  const loadMessages = useCallback(async () => {
    if (!selectedConversationId) {
      setMessages([]);
      return;
    }
    setMessagesLoading(true);
    setMessagesError(null);
    try {
      const rows = await listConversationMessages(selectedConversationId, apiBase);
      setMessages(sortMessagesChronologically(rows));
    } catch (err) {
      setMessagesError(classifyTutorError(err));
    } finally {
      setMessagesLoading(false);
    }
  }, [apiBase, selectedConversationId]);

  useEffect(() => {
    void loadMessages();
  }, [loadMessages]);

  const handleExplainSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (explainPending || !selectedTopic) return;
    const validationErr = validateQuestionInput(question);
    setExplainValidation(validationErr);
    if (validationErr) return;

    setExplainPending(true);
    setExplainError(null);
    try {
      const res = await explainConcept(
        { topic_slug: selectedTopic.slug, question: question.trim() },
        apiBase,
      );
      setExplainResult(res);
    } catch (err) {
      setExplainError(classifyTutorError(err));
    } finally {
      setExplainPending(false);
    }
  };

  const handleGenerateLecture = async () => {
    if (lecturePending || !selectedTopic) return;
    setLecturePending(true);
    setLectureError(null);
    try {
      const created = await generateLecture(
        { topic_slug: selectedTopic.slug, difficulty_level: difficulty },
        apiBase,
      );
      setLectures((prev) => [created, ...prev]);
      setSelectedLectureId(created.id);
    } catch (err) {
      setLectureError(classifyTutorError(err));
    } finally {
      setLecturePending(false);
    }
  };

  const handleCreateConversation = async (e: FormEvent) => {
    e.preventDefault();
    if (createChatPending || !selectedTopic) return;
    const validationErr = validateConversationTitle(newChatTitle);
    setChatTitleValidation(validationErr);
    if (validationErr) return;

    setCreateChatPending(true);
    setConversationsError(null);
    try {
      const created = await createConversation(
        { topic_slug: selectedTopic.slug, title: newChatTitle.trim() },
        apiBase,
      );
      setConversations((prev) => [created, ...prev]);
      setSelectedConversationId(created.id);
      setNewChatTitle("");
    } catch (err) {
      setConversationsError(classifyTutorError(err));
    } finally {
      setCreateChatPending(false);
    }
  };

  const handleSendMessage = async (e: FormEvent) => {
    e.preventDefault();
    if (sendPending || !selectedConversationId) return;
    const validationErr = validateMessageInput(messageInput);
    setMessageValidation(validationErr);
    if (validationErr) return;

    setSendPending(true);
    setSendError(null);
    try {
      const turn = await sendConversationMessage(
        selectedConversationId,
        { content: messageInput.trim() },
        apiBase,
      );
      setMessages((prev) =>
        sortMessagesChronologically([...prev, turn.user_message, turn.assistant_message]),
      );
      setMessageInput("");
    } catch (err) {
      // Do not display the user message as saved when persistence/AI failed
      setSendError(classifyTutorError(err));
    } finally {
      setSendPending(false);
    }
  };

  if (topicsLoading) {
    return <StatusState variant="loading" title="Loading AI Tutor" message="Fetching curriculum topics..." />;
  }

  if (topicsError) {
    return renderErrorBanner(topicsError, () => void loadCurriculum());
  }

  if (topics.length === 0) {
    return (
      <StatusState
        variant="empty"
        title="No Curriculum Topics Available"
        message="No active topics were found for the selected filter."
      />
    );
  }

  const activeLecture = lectures.find((l) => l.id === selectedLectureId) ?? null;
  const activeLectureSections = activeLecture ? extractLectureSections(activeLecture) : null;

  return (
    <div className="tutor-workspace">
      <section className="panel" aria-label="Topic Selection">
        <div className="tutor-topic-controls">
          <label className="tutor-field">
            <span>Language Filter</span>
            <select
              value={languageFilter}
              onChange={(e) => setLanguageFilter(e.target.value)}
              aria-label="Filter topics by language"
            >
              <option value="">All languages</option>
              {languages.map((lang) => (
                <option key={lang.slug} value={lang.slug}>
                  {lang.name}
                </option>
              ))}
            </select>
          </label>

          <label className="tutor-field tutor-field-grow">
            <span>Curriculum Topic</span>
            <select
              value={selectedSlug}
              onChange={(e) => setSelectedSlug(e.target.value)}
              aria-label="Select curriculum topic"
            >
              {topics.map((topic) => (
                <option key={topic.slug} value={topic.slug}>
                  {topic.title} ({topic.language_slug ?? "language-neutral"} • {topic.difficulty_level})
                </option>
              ))}
            </select>
          </label>
        </div>

        {selectedTopic && (
          <div className="tutor-topic-summary">
            <div className="tutor-badges">
              <span className="badge">{selectedTopic.language_slug ?? "language-neutral"}</span>
              <span className="badge">{selectedTopic.difficulty_level}</span>
            </div>
            <p className="muted">{selectedTopic.description}</p>
          </div>
        )}
      </section>

      <div className="tutor-tabs" role="tablist" aria-label="AI Tutor Modes">
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "explain"}
          className={`tutor-tab ${activeTab === "explain" ? "active" : ""}`}
          onClick={() => setActiveTab("explain")}
        >
          Concept Explanation
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "lecture"}
          className={`tutor-tab ${activeTab === "lecture" ? "active" : ""}`}
          onClick={() => setActiveTab("lecture")}
        >
          AI Lectures
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "chat"}
          className={`tutor-tab ${activeTab === "chat" ? "active" : ""}`}
          onClick={() => setActiveTab("chat")}
        >
          Permanent Topic Chat
        </button>
      </div>

      {activeTab === "explain" && (
        <section className="panel" aria-label="AI Concept Explanation">
          <h3>Ask for a Concept Explanation</h3>
          <form onSubmit={(e) => void handleExplainSubmit(e)} className="tutor-form">
            <label className="tutor-field">
              <span>Your Question about {selectedTopic?.title}</span>
              <textarea
                rows={3}
                value={question}
                onChange={(e) => {
                  setQuestion(e.target.value);
                  if (explainValidation) setExplainValidation(null);
                }}
                placeholder="e.g., Why do we need this concept and how does it work?"
                disabled={explainPending}
              />
            </label>
            {explainValidation && <p className="field-error" role="alert">{explainValidation}</p>}
            <div>
              <button type="submit" className="btn-primary" disabled={explainPending}>
                {explainPending ? "Generating Explanation..." : "Explain Concept"}
              </button>
            </div>
          </form>

          {explainPending && (
            <StatusState variant="loading" title="Thinking..." message="Requesting explanation from local AI..." />
          )}
          {explainError && renderErrorBanner(explainError)}

          {explainResult && !explainPending && (
            <div className="tutor-result-card">
              {explainResult.validation_status !== "valid" && explainResult.error_message && (
                <p className="field-error" role="alert">{explainResult.error_message}</p>
              )}
              {explainResult.summary_text && (
                <div className="tutor-prose">
                  <h4>Explanation</h4>
                  <p>{explainResult.summary_text}</p>
                </div>
              )}
              {explainResult.structured_items.length > 0 && (
                <div className="tutor-prose">
                  <h4>Key Points</h4>
                  <ul>
                    {explainResult.structured_items.map((item, idx) => (
                      <li key={idx}>{item}</li>
                    ))}
                  </ul>
                </div>
              )}
              <p className="muted tutor-provenance">
                Generated by {explainResult.provenance.model} ({explainResult.provenance.template_id} v
                {explainResult.provenance.template_version})
              </p>
            </div>
          )}
        </section>
      )}

      {activeTab === "lecture" && (
        <section className="panel" aria-label="AI Lecture Generation">
          <div className="tutor-lecture-header">
            <div>
              <h3>AI-Generated Lectures</h3>
              <p className="muted">
                AI-generated study aids for <strong>{selectedTopic?.title}</strong>. These are supplemental and not canonical curriculum content.
              </p>
            </div>
            <div className="tutor-lecture-controls">
              <label className="tutor-field">
                <span>Difficulty</span>
                <select
                  value={difficulty}
                  onChange={(e) => setDifficulty(e.target.value as DifficultyLevel)}
                  disabled={lecturePending}
                  aria-label="Lecture difficulty"
                >
                  <option value="beginner">Beginner</option>
                  <option value="intermediate">Intermediate</option>
                  <option value="advanced">Advanced</option>
                </select>
              </label>
              <button
                type="button"
                className="btn-primary"
                onClick={() => void handleGenerateLecture()}
                disabled={lecturePending}
              >
                {lecturePending ? "Generating Lecture..." : "Generate Lecture"}
              </button>
            </div>
          </div>

          {lecturePending && (
            <StatusState variant="loading" title="Generating Lecture" message="Building structured lecture..." />
          )}
          {lectureError && renderErrorBanner(lectureError)}

          {lecturesLoading ? (
            <StatusState variant="loading" title="Loading Lectures" message="Fetching saved lectures..." />
          ) : lectures.length === 0 ? (
            <StatusState
              variant="empty"
              title="No Saved Lectures"
              message="Generate a lecture above to study this topic at your chosen difficulty."
            />
          ) : (
            <div className="tutor-lecture-layout">
              <aside className="tutor-lecture-list" aria-label="Saved Lectures">
                <h4>Saved Lectures ({lectures.length})</h4>
                <ul>
                  {lectures.map((lec) => (
                    <li key={lec.id}>
                      <button
                        type="button"
                        className={`tutor-list-btn ${lec.id === selectedLectureId ? "active" : ""}`}
                        onClick={() => setSelectedLectureId(lec.id)}
                      >
                        <span>{lec.difficulty_level}</span>
                        <small>{new Date(lec.created_at).toLocaleString()}</small>
                      </button>
                    </li>
                  ))}
                </ul>
              </aside>

              {activeLecture && activeLectureSections && (
                <div className="tutor-lecture-content">
                  <div className="tutor-badges">
                    <span className="badge">{selectedTopic?.title}</span>
                    <span className="badge">{activeLecture.difficulty_level}</span>
                    <span className="badge">AI Generated</span>
                  </div>

                  {activeLectureSections.explanation && (
                    <div className="tutor-prose">
                      <h4>Explanation</h4>
                      <p>{activeLectureSections.explanation}</p>
                    </div>
                  )}

                  {activeLectureSections.examples.length > 0 && (
                    <div className="tutor-prose">
                      <h4>Examples</h4>
                      <ul>
                        {activeLectureSections.examples.map((ex, idx) => (
                          <li key={idx}>{ex}</li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {activeLectureSections.commonMistakes.length > 0 && (
                    <div className="tutor-prose">
                      <h4>Common Mistakes</h4>
                      <ul>
                        {activeLectureSections.commonMistakes.map((mistake, idx) => (
                          <li key={idx}>{mistake}</li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {activeLectureSections.summary && (
                    <div className="tutor-prose">
                      <h4>Summary</h4>
                      <p>{activeLectureSections.summary}</p>
                    </div>
                  )}

                  <p className="muted tutor-provenance">
                    Generated by {activeLecture.provenance.model} on{" "}
                    {new Date(activeLecture.created_at).toLocaleString()}
                  </p>
                </div>
              )}
            </div>
          )}
        </section>
      )}

      {activeTab === "chat" && (
        <section className="panel" aria-label="Permanent Topic Chat">
          <div className="tutor-chat-notice">
            <strong>Permanent Topic Chat:</strong> Conversations here are saved to your local history for{" "}
            <em>{selectedTopic?.title}</em>. (Temporary, unpersisted chat is planned for Phase 7.)
          </div>

          <form onSubmit={(e) => void handleCreateConversation(e)} className="tutor-inline-form">
            <label className="tutor-field tutor-field-grow">
              <span>New Conversation Title</span>
              <input
                type="text"
                value={newChatTitle}
                onChange={(e) => {
                  setNewChatTitle(e.target.value);
                  if (chatTitleValidation) setChatTitleValidation(null);
                }}
                placeholder="e.g., Questions on loops and edge cases"
                disabled={createChatPending}
              />
            </label>
            <button type="submit" className="btn-primary" disabled={createChatPending}>
              {createChatPending ? "Creating..." : "New Chat"}
            </button>
          </form>
          {chatTitleValidation && <p className="field-error" role="alert">{chatTitleValidation}</p>}
          {conversationsError && renderErrorBanner(conversationsError, () => void loadTopicConversations())}

          {conversationsLoading ? (
            <StatusState variant="loading" title="Loading Conversations" message="Fetching topic chats..." />
          ) : conversations.length === 0 ? (
            <StatusState
              variant="empty"
              title="No Topic Conversations Yet"
              message="Create a new conversation above to start chatting about this topic."
            />
          ) : (
            <div className="tutor-chat-layout">
              <aside className="tutor-chat-sidebar" aria-label="Topic Conversations">
                <h4>Conversations ({conversations.length})</h4>
                <ul>
                  {conversations.map((conv) => (
                    <li key={conv.id}>
                      <button
                        type="button"
                        className={`tutor-list-btn ${conv.id === selectedConversationId ? "active" : ""}`}
                        onClick={() => setSelectedConversationId(conv.id)}
                      >
                        <span>{conv.title}</span>
                        <small>{new Date(conv.updated_at).toLocaleString()}</small>
                      </button>
                    </li>
                  ))}
                </ul>
              </aside>

              <div className="tutor-chat-thread">
                {messagesLoading ? (
                  <StatusState variant="loading" title="Loading Messages" message="Fetching conversation history..." />
                ) : messagesError ? (
                  renderErrorBanner(messagesError, () => void loadMessages())
                ) : (
                  <>
                    <div className="tutor-messages" aria-live="polite">
                      {messages.length === 0 ? (
                        <p className="muted">No messages yet. Ask your first question below.</p>
                      ) : (
                        messages.map((msg) => (
                          <div key={msg.id} className={`tutor-message tutor-message-${msg.role}`}>
                            <div className="tutor-message-meta">
                              <strong>{msg.role === "user" ? "You" : "AI Tutor"}</strong>
                              <small>{new Date(msg.created_at).toLocaleString()}</small>
                            </div>
                            <p>{msg.content}</p>
                            {msg.provenance && (
                              <small className="muted tutor-provenance">
                                {msg.provenance.model} ({msg.provenance.template_id} v{msg.provenance.template_version})
                              </small>
                            )}
                          </div>
                        ))
                      )}
                    </div>

                    {sendError && renderErrorBanner(sendError)}

                    <form onSubmit={(e) => void handleSendMessage(e)} className="tutor-form">
                      <label className="tutor-field">
                        <span>Message</span>
                        <textarea
                          rows={2}
                          value={messageInput}
                          onChange={(e) => {
                            setMessageInput(e.target.value);
                            if (messageValidation) setMessageValidation(null);
                          }}
                          placeholder="Ask a follow-up question..."
                          disabled={sendPending}
                        />
                      </label>
                      {messageValidation && <p className="field-error" role="alert">{messageValidation}</p>}
                      <div>
                        <button type="submit" className="btn-primary" disabled={sendPending}>
                          {sendPending ? "Sending..." : "Send Message"}
                        </button>
                      </div>
                    </form>
                  </>
                )}
              </div>
            </div>
          )}
        </section>
      )}
      <HintPanel apiBase={apiBase} topicSlug={selectedSlug || null} />
    </div>
  );
}
