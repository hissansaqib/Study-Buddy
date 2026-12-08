import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  createConversation,
  explainConcept,
  generateLecture,
  listConversationMessages,
  listConversations,
  listCurriculumTopics,
  listLectures,
  sendConversationMessage,
  type AITaskResponse,
  type ChatMessageResponse,
  type ConversationResponse,
  type DifficultyLevel,
  type GeneratedLectureResponse,
  type StudentSettings,
  type TopicSummary,
} from "../api/client.ts";
import { buildOpenTopicConversationPayload } from "../openTopicHelpers.ts";
import {
  classifyTutorError,
  extractLectureSections,
  sortMessagesChronologically,
  validateMessageInput,
  validateQuestionInput,
  type ClassifiedTutorError,
} from "../tutorState.ts";
import type { WorkspaceLanguage } from "../workspaceState.ts";
import { ConversationHeaderExtras } from "./ConversationHeaderExtras.tsx";
import { CrossLanguageTransferCard } from "./CrossLanguageTransferCard.tsx";
import { PrerequisiteReadinessBanner } from "./PrerequisiteReadinessBanner.tsx";
import { StatusState } from "./StatusState.tsx";

interface TutorPageProps {
  apiBase: string;
  settings: StudentSettings | null;
  workspaceLanguage?: WorkspaceLanguage;
  onTopicChange?: (slug: string | null) => void;
  onConversationCreated?: (conv: ConversationResponse) => void;
  onConversationUpdated?: (conv: ConversationResponse) => void;
  onReviewPrerequisite?: (topicSlug: string) => void;
  onOpenCrossLanguage?: () => void;
  onCheckUnderstanding?: () => void;
}

type TutorTab = "chat" | "explain" | "lecture";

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

export function TutorPage({
  apiBase,
  settings,
  workspaceLanguage = "python",
  onTopicChange,
  onConversationCreated,
  onConversationUpdated,
  onReviewPrerequisite,
  onOpenCrossLanguage,
  onCheckUnderstanding,
}: TutorPageProps) {
  const [topics, setTopics] = useState<TopicSummary[]>([]);
  const [showCurriculumPicker, setShowCurriculumPicker] = useState<boolean>(false);
  const [selectedSlug, setSelectedSlug] = useState<string>("");
  const [openTopicInput, setOpenTopicInput] = useState<string>("");
  const [startValidation, setStartValidation] = useState<string | null>(null);

  const [activeTab, setActiveTab] = useState<TutorTab>("chat");

  // Active conversation state (canonical or open-topic)
  const [activeConversation, setActiveConversation] = useState<ConversationResponse | null>(null);
  const [createChatPending, setCreateChatPending] = useState<boolean>(false);
  const [createChatError, setCreateChatError] = useState<ClassifiedTutorError | null>(null);

  const [messages, setMessages] = useState<ChatMessageResponse[]>([]);
  const [messagesLoading, setMessagesLoading] = useState<boolean>(false);
  const [messagesError, setMessagesError] = useState<ClassifiedTutorError | null>(null);
  const [messageInput, setMessageInput] = useState<string>("");
  const [messageValidation, setMessageValidation] = useState<string | null>(null);
  const [sendPending, setSendPending] = useState<boolean>(false);
  const [sendError, setSendError] = useState<ClassifiedTutorError | null>(null);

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

  const loadCurriculum = useCallback(async () => {
    try {
      const langParam =
        workspaceLanguage === "python" || workspaceLanguage === "cpp" || workspaceLanguage === "java"
          ? workspaceLanguage
          : undefined;
      const topicList = await listCurriculumTopics({ languageSlug: langParam }, apiBase);
      setTopics(topicList);
      setSelectedSlug((prev) => {
        if (prev && topicList.some((t) => t.slug === prev)) return prev;
        return topicList[0]?.slug ?? "";
      });
    } catch {
      setTopics([]);
    }
  }, [apiBase, workspaceLanguage]);

  useEffect(() => {
    void loadCurriculum();
  }, [loadCurriculum]);

  useEffect(() => {
    if (activeConversation) {
      onTopicChange?.(activeConversation.topic_slug ?? null);
    } else if (showCurriculumPicker && selectedSlug) {
      onTopicChange?.(selectedSlug);
    }
  }, [activeConversation, showCurriculumPicker, selectedSlug, onTopicChange]);

  const selectedTopic = topics.find((t) => t.slug === selectedSlug) ?? null;

  const loadMessages = useCallback(async () => {
    if (!activeConversation) {
      setMessages([]);
      return;
    }
    setMessagesLoading(true);
    setMessagesError(null);
    try {
      const rows = await listConversationMessages(activeConversation.id, apiBase);
      setMessages(sortMessagesChronologically(rows));
    } catch (err) {
      setMessagesError(classifyTutorError(err));
    } finally {
      setMessagesLoading(false);
    }
  }, [apiBase, activeConversation]);

  useEffect(() => {
    void loadMessages();
  }, [loadMessages]);

  const loadTopicLectures = useCallback(async () => {
    if (!activeConversation && !selectedSlug) {
      setLectures([]);
      setSelectedLectureId("");
      return;
    }
    setLecturesLoading(true);
    setLectureError(null);
    try {
      const rows = activeConversation
        ? await listLectures({ conversation_id: activeConversation.id }, apiBase)
        : await listLectures(selectedSlug, apiBase);
      setLectures(rows);
      setSelectedLectureId((prev) =>
        prev && rows.some((l) => l.id === prev) ? prev : rows[0]?.id ?? "",
      );
    } catch (err) {
      setLectureError(classifyTutorError(err));
    } finally {
      setLecturesLoading(false);
    }
  }, [apiBase, activeConversation, selectedSlug]);

  useEffect(() => {
    if (activeTab === "lecture") {
      void loadTopicLectures();
    }
  }, [activeTab, loadTopicLectures]);

  const handleStartConversation = async (e: FormEvent) => {
    e.preventDefault();
    if (createChatPending) return;
    const payload = buildOpenTopicConversationPayload({
      topicSlug: showCurriculumPicker ? selectedSlug : null,
      promptOrTopic: openTopicInput,
      language: workspaceLanguage,
    });
    if (!payload) {
      setStartValidation("Enter any programming topic or question to start.");
      return;
    }

    setStartValidation(null);
    setCreateChatPending(true);
    setCreateChatError(null);
    try {
      const created = await createConversation(payload, apiBase);
      setActiveConversation(created);
      onConversationCreated?.(created);
      if (openTopicInput.trim() && !showCurriculumPicker) {
        setMessageInput(openTopicInput.trim());
      }
      setOpenTopicInput("");
    } catch (err) {
      setCreateChatError(classifyTutorError(err));
    } finally {
      setCreateChatPending(false);
    }
  };

  const handleResumeLatest = async () => {
    if (createChatPending) return;
    setCreateChatPending(true);
    setCreateChatError(null);
    try {
      const rows = await listConversations({ limit: 1 }, apiBase);
      if (rows.length > 0) {
        setActiveConversation(rows[0]);
      } else {
        setStartValidation("No saved conversations found yet. Enter a topic above to begin.");
      }
    } catch (err) {
      setCreateChatError(classifyTutorError(err));
    } finally {
      setCreateChatPending(false);
    }
  };

  const handleSendMessage = async (e: FormEvent) => {
    e.preventDefault();
    if (sendPending || !activeConversation) return;
    const validationErr = validateMessageInput(messageInput);
    setMessageValidation(validationErr);
    if (validationErr) return;

    setSendPending(true);
    setSendError(null);
    try {
      const turn = await sendConversationMessage(
        activeConversation.id,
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

  const handleExplainSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (explainPending) return;
    const validationErr = validateQuestionInput(question);
    setExplainValidation(validationErr);
    if (validationErr) return;

    const customTopic =
      activeConversation?.custom_topic_title ??
      (openTopicInput.trim() || null);
    const topicSlug =
      activeConversation?.topic_slug ??
      (showCurriculumPicker && selectedSlug ? selectedSlug : null);

    if (!topicSlug && !customTopic) {
      setExplainValidation("Enter an open topic above or select a curriculum topic.");
      return;
    }

    setExplainPending(true);
    setExplainError(null);
    try {
      const res = await explainConcept(
        {
          ...(topicSlug ? { topic_slug: topicSlug } : { custom_topic_title: customTopic }),
          ...(workspaceLanguage === "python" || workspaceLanguage === "cpp" || workspaceLanguage === "java"
            ? { language_slug: workspaceLanguage }
            : {}),
          question: question.trim(),
        },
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
    if (lecturePending) return;
    const customTopic =
      activeConversation?.custom_topic_title ??
      (openTopicInput.trim() || null);
    const topicSlug =
      activeConversation?.topic_slug ??
      (showCurriculumPicker && selectedSlug ? selectedSlug : null);

    if (!activeConversation && !topicSlug && !customTopic) {
      setLectureError({
        kind: "validation",
        message: "Start a conversation or select a topic before generating a lecture.",
      });
      return;
    }

    setLecturePending(true);
    setLectureError(null);
    try {
      const created = await generateLecture(
        {
          ...(activeConversation ? { conversation_id: activeConversation.id } : {}),
          ...(topicSlug ? { topic_slug: topicSlug } : customTopic ? { custom_topic_title: customTopic } : {}),
          ...(workspaceLanguage === "python" || workspaceLanguage === "cpp" || workspaceLanguage === "java"
            ? { language_slug: workspaceLanguage }
            : {}),
          difficulty_level: difficulty,
        },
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

  const activeLecture = lectures.find((l) => l.id === selectedLectureId) ?? null;
  const activeLectureSections = activeLecture ? extractLectureSections(activeLecture) : null;
  const contextualCanonicalSlug =
    activeConversation?.topic_slug ??
    (showCurriculumPicker && selectedSlug ? selectedSlug : null);
  const transferTargetLang =
    workspaceLanguage === "python" || workspaceLanguage === "cpp" || workspaceLanguage === "java"
      ? workspaceLanguage
      : null;

  return (
    <div className="tutor-workspace">
      <section className="panel" aria-label="Start or Switch Learning Topic">
        <form onSubmit={(e) => void handleStartConversation(e)} className="tutor-form">
          <div className="tutor-start-row">
            <label htmlFor="tutor-open-topic-input" className="tutor-field tutor-field-grow">
              <span>Study Any Topic or Question</span>
              <input
                id="tutor-open-topic-input"
                name="tutor_open_topic"
                type="text"
                value={openTopicInput}
                onChange={(e) => {
                  setOpenTopicInput(e.target.value);
                  if (startValidation) setStartValidation(null);
                }}
                placeholder="e.g., Python asyncio event loops, C++ RAII smart pointers, or loops..."
                disabled={createChatPending}
              />
            </label>
            <div className="tutor-start-actions">
              <button type="submit" className="workspace-primary-btn" disabled={createChatPending}>
                {createChatPending ? "Starting..." : "Start Learning Chat"}
              </button>
              <button
                type="button"
                className="workspace-mini-btn"
                aria-expanded={showCurriculumPicker}
                onClick={() => setShowCurriculumPicker((prev) => !prev)}
              >
                {showCurriculumPicker ? "Hide Curriculum Topic" : "Pick Curriculum Topic"}
              </button>
              {!activeConversation && (
                <button
                  type="button"
                  className="workspace-mini-btn"
                  onClick={() => void handleResumeLatest()}
                  disabled={createChatPending}
                >
                  Resume Latest
                </button>
              )}
            </div>
          </div>

          {showCurriculumPicker && (
            <div className="tutor-topic-controls">
              <label htmlFor="tutor-curriculum-select" className="tutor-field tutor-field-grow">
                <span>Curriculum Topic</span>
                <select
                  id="tutor-curriculum-select"
                  name="tutor_curriculum_topic"
                  value={selectedSlug}
                  onChange={(e) => setSelectedSlug(e.target.value)}
                >
                  {topics.map((topic) => (
                    <option key={topic.slug} value={topic.slug}>
                      {topic.title} ({topic.language_slug ?? "language-neutral"} •{" "}
                      {topic.difficulty_level})
                    </option>
                  ))}
                </select>
              </label>
            </div>
          )}
        </form>

        {startValidation && (
          <p className="field-error" role="alert">
            {startValidation}
          </p>
        )}
        {createChatError && renderErrorBanner(createChatError)}
      </section>

      <PrerequisiteReadinessBanner
        apiBase={apiBase}
        topicSlug={contextualCanonicalSlug}
        onReviewPrerequisite={onReviewPrerequisite}
        onStartPrerequisiteChat={(prereqSlug) => {
          setShowCurriculumPicker(true);
          setSelectedSlug(prereqSlug);
          setOpenTopicInput("");
        }}
      />

      <CrossLanguageTransferCard
        apiBase={apiBase}
        targetLanguage={transferTargetLang}
        topicSlug={contextualCanonicalSlug}
        onOpenCrossLanguage={onOpenCrossLanguage}
      />

      <div className="tutor-tabs" role="tablist" aria-label="AI Tutor Modes">
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "chat"}
          className={`tutor-tab ${activeTab === "chat" ? "active" : ""}`}
          onClick={() => setActiveTab("chat")}
        >
          Learning Chat
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "explain"}
          className={`tutor-tab ${activeTab === "explain" ? "active" : ""}`}
          onClick={() => setActiveTab("explain")}
        >
          Quick Explain
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "lecture"}
          className={`tutor-tab ${activeTab === "lecture" ? "active" : ""}`}
          onClick={() => setActiveTab("lecture")}
        >
          Saved Lectures
        </button>
        {onCheckUnderstanding && (
          <button
            type="button"
            className="workspace-mini-btn"
            onClick={onCheckUnderstanding}
          >
            Check Understanding
          </button>
        )}
      </div>

      {activeTab === "chat" && (
        <section className="panel" aria-label="Learning Conversation">
          {!activeConversation ? (
            <StatusState
              variant="empty"
              title="Ready to Learn"
              message="Enter any programming topic above to start an auto-titled conversation, or select a saved chat from the Left Panel."
            />
          ) : (
            <>
              <ConversationHeaderExtras
                apiBase={apiBase}
                conversation={activeConversation}
                difficultyLevel={settings?.preferred_difficulty ?? "beginner"}
                onConversationUpdated={(updated) => {
                  setActiveConversation(updated);
                  onConversationUpdated?.(updated);
                }}
              />

              {messagesLoading ? (
                <StatusState
                  variant="loading"
                  title="Loading Messages"
                  message="Fetching conversation history..."
                />
              ) : messagesError ? (
                renderErrorBanner(messagesError, () => void loadMessages())
              ) : (
                <>
                  <div className="tutor-messages" aria-live="polite">
                    {messages.length === 0 ? (
                      <p className="muted">
                        No messages yet. Ask your first question below.
                      </p>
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
                              {msg.provenance.model} ({msg.provenance.template_id} v
                              {msg.provenance.template_version})
                            </small>
                          )}
                        </div>
                      ))
                    )}
                  </div>

                  {sendError && renderErrorBanner(sendError)}

                  <form onSubmit={(e) => void handleSendMessage(e)} className="tutor-form">
                    <label htmlFor="tutor-chat-message" className="tutor-field">
                      <span>Message</span>
                      <textarea
                        id="tutor-chat-message"
                        name="tutor_chat_message"
                        rows={2}
                        value={messageInput}
                        onChange={(e) => {
                          setMessageInput(e.target.value);
                          if (messageValidation) setMessageValidation(null);
                        }}
                        placeholder="Ask a question or follow up..."
                        disabled={sendPending}
                      />
                    </label>
                    {messageValidation && (
                      <p className="field-error" role="alert">
                        {messageValidation}
                      </p>
                    )}
                    <div>
                      <button type="submit" className="workspace-primary-btn" disabled={sendPending}>
                        {sendPending ? "Sending..." : "Send Message"}
                      </button>
                    </div>
                  </form>
                </>
              )}
            </>
          )}
        </section>
      )}

      {activeTab === "explain" && (
        <section className="panel" aria-label="AI Concept Explanation">
          <h3>Quick Concept Explanation</h3>
          <form onSubmit={(e) => void handleExplainSubmit(e)} className="tutor-form">
            <label htmlFor="tutor-explain-question" className="tutor-field">
              <span>
                Your Question
                {activeConversation?.custom_topic_title
                  ? ` (${activeConversation.custom_topic_title})`
                  : selectedTopic
                    ? ` (${selectedTopic.title})`
                    : ""}
              </span>
              <textarea
                id="tutor-explain-question"
                name="tutor_explain_question"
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
            {explainValidation && (
              <p className="field-error" role="alert">
                {explainValidation}
              </p>
            )}
            <div>
              <button type="submit" className="workspace-primary-btn" disabled={explainPending}>
                {explainPending ? "Generating Explanation..." : "Explain Concept"}
              </button>
            </div>
          </form>

          {explainPending && (
            <StatusState
              variant="loading"
              title="Thinking..."
              message="Requesting explanation from local AI..."
            />
          )}
          {explainError && renderErrorBanner(explainError)}

          {explainResult && !explainPending && (
            <div className="tutor-result-card">
              {explainResult.validation_status !== "valid" && explainResult.error_message && (
                <p className="field-error" role="alert">
                  {explainResult.error_message}
                </p>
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
                Generated by {explainResult.provenance.model} ({explainResult.provenance.template_id}{" "}
                v{explainResult.provenance.template_version})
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
                Supplemental study aids linked to your active conversation or selected topic.
              </p>
            </div>
            <div className="tutor-lecture-controls">
              <label htmlFor="tutor-lecture-difficulty" className="tutor-field">
                <span>Difficulty</span>
                <select
                  id="tutor-lecture-difficulty"
                  name="tutor_lecture_difficulty"
                  value={difficulty}
                  onChange={(e) => setDifficulty(e.target.value as DifficultyLevel)}
                  disabled={lecturePending}
                >
                  <option value="beginner">Beginner</option>
                  <option value="intermediate">Intermediate</option>
                  <option value="advanced">Advanced</option>
                </select>
              </label>
              <button
                type="button"
                className="workspace-primary-btn"
                onClick={() => void handleGenerateLecture()}
                disabled={lecturePending}
              >
                {lecturePending ? "Generating Lecture..." : "Generate Lecture"}
              </button>
            </div>
          </div>

          {lecturePending && (
            <StatusState
              variant="loading"
              title="Generating Lecture"
              message="Building structured lecture..."
            />
          )}
          {lectureError && renderErrorBanner(lectureError)}

          {lecturesLoading ? (
            <StatusState
              variant="loading"
              title="Loading Lectures"
              message="Fetching saved lectures..."
            />
          ) : lectures.length === 0 ? (
            <StatusState
              variant="empty"
              title="No Saved Lectures Yet"
              message="Click Generate Lecture to create a structured study aid."
            />
          ) : (
            <div className="tutor-lecture-layout">
              <div className="tutor-lecture-list">
                <h4>Saved Lectures ({lectures.length})</h4>
                <ul>
                  {lectures.map((lec) => (
                    <li key={lec.id}>
                      <button
                        type="button"
                        className={`tutor-list-btn ${lec.id === selectedLectureId ? "active" : ""}`}
                        onClick={() => setSelectedLectureId(lec.id)}
                      >
                        <span>
                          {lec.difficulty_level.toUpperCase()} —{" "}
                          {lec.custom_topic_title ?? "Topic Lecture"}
                        </span>
                        <small>{new Date(lec.created_at).toLocaleString()}</small>
                      </button>
                    </li>
                  ))}
                </ul>
              </div>

              {activeLecture && activeLectureSections && (
                <div className="tutor-result-card">
                  <div className="tutor-badges">
                    <span className="badge">{activeLecture.difficulty_level}</span>
                    <span className="badge">{activeLecture.provenance.model}</span>
                  </div>
                  {activeLectureSections.explanation && (
                    <div className="tutor-prose">
                      <h4>Explanation</h4>
                      <p>{activeLectureSections.explanation}</p>
                    </div>
                  )}
                  {activeLectureSections.examples && (
                    <div className="tutor-prose">
                      <h4>Examples</h4>
                      <p>{activeLectureSections.examples}</p>
                    </div>
                  )}
                  {activeLectureSections.commonMistakes && (
                    <div className="tutor-prose">
                      <h4>Common Mistakes</h4>
                      <p>{activeLectureSections.commonMistakes}</p>
                    </div>
                  )}
                  {activeLectureSections.summary && (
                    <div className="tutor-prose">
                      <h4>Summary</h4>
                      <p>{activeLectureSections.summary}</p>
                    </div>
                  )}
                </div>
              )}
            </div>
          )}
        </section>
      )}
    </div>
  );
}
