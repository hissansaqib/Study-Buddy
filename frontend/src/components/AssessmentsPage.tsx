import { useCallback, useEffect, useState } from "react";
import {
  ApiError,
  completeAssessmentSession,
  createAssessmentSession,
  fetchAssessmentSession,
  listAssessmentSessions,
  listCurriculumTopics,
  submitAssessmentAnswer,
  type AssessmentMode,
  type AssessmentSessionDetailResponse,
  type AssessmentSessionSummaryResponse,
  type DifficultyLevel,
  type TopicSummary,
} from "../api/client.ts";
import {
  canSubmitAnswer,
  formatAssessmentModeLabel,
  formatAssessmentScore,
  generateAssessmentIdempotencyKey,
  getAssessmentOutcomeBadgeClass,
  getNextUnansweredItemIndex,
} from "../assessmentHelpers.ts";
import { useWorkspace } from "../workspaceContext.tsx";
import { CodeMirrorEditor } from "./CodeMirrorEditor.tsx";
import { StatusState } from "./StatusState.tsx";

interface AssessmentsPageProps {
  apiBase: string;
  defaultDifficulty?: DifficultyLevel;
}

export function AssessmentsPage({ apiBase, defaultDifficulty = "beginner" }: AssessmentsPageProps) {
  const {
    selectedTopicSlug,
    selectedCustomTopicTitle,
    selectedLanguage,
    selectedConversationId,
    setTopicSlug,
    setCodingLanguage,
    setCodingDrawerOpen,
    openRightPanelTab,
    navigate,
  } = useWorkspace();

  const [topics, setTopics] = useState<TopicSummary[]>([]);
  const [targetTopicSlug, setTargetTopicSlug] = useState<string>(selectedTopicSlug ?? "");
  const [sessions, setSessions] = useState<AssessmentSessionSummaryResponse[]>([]);
  const [historyLoading, setHistoryLoading] = useState<boolean>(true);
  const [historyError, setHistoryError] = useState<string | null>(null);

  const [activeSession, setActiveSession] = useState<AssessmentSessionDetailResponse | null>(null);
  const [currentItemIndex, setCurrentItemIndex] = useState<number>(0);
  const [selectedOption, setSelectedOption] = useState<number | null>(null);
  const [predictedOutput, setPredictedOutput] = useState<string>("");
  const [pendingKey, setPendingKey] = useState<string | null>(null);

  const [creatingMode, setCreatingMode] = useState<AssessmentMode | null>(null);
  const [submitting, setSubmitting] = useState<boolean>(false);
  const [completing, setCompleting] = useState<boolean>(false);
  const [actionError, setActionError] = useState<{ code: string | null; message: string } | null>(null);

  useEffect(() => {
    if (selectedTopicSlug) {
      setTargetTopicSlug(selectedTopicSlug);
    }
  }, [selectedTopicSlug]);

  const loadInitial = useCallback(async () => {
    setHistoryLoading(true);
    setHistoryError(null);
    try {
      const [topicList, sessionList] = await Promise.all([
        listCurriculumTopics({}, apiBase),
        listAssessmentSessions(15, apiBase),
      ]);
      setTopics(topicList);
      setSessions(sessionList.items);
      if (!selectedTopicSlug && !selectedCustomTopicTitle && topicList.length > 0) {
        setTargetTopicSlug((prev) => prev || topicList[0].slug);
      }
    } catch (err) {
      setHistoryError(err instanceof Error ? err.message : "Failed to load Assessment Center.");
    } finally {
      setHistoryLoading(false);
    }
  }, [apiBase, selectedTopicSlug, selectedCustomTopicTitle]);

  useEffect(() => {
    void loadInitial();
  }, [loadInitial]);

  const handleStart = async (mode: AssessmentMode) => {
    if (creatingMode) return;
    setCreatingMode(mode);
    setActionError(null);
    try {
      const resolvedSlug = targetTopicSlug || null;
      const useOpenTopic = !resolvedSlug && Boolean(selectedCustomTopicTitle);
      const selectedTopicObj = resolvedSlug ? topics.find((t) => t.slug === resolvedSlug) : undefined;
      const effectiveLanguage =
        selectedTopicObj?.language_slug === "python" ||
        selectedTopicObj?.language_slug === "cpp" ||
        selectedTopicObj?.language_slug === "java"
          ? selectedTopicObj.language_slug
          : selectedLanguage === "python" ||
              selectedLanguage === "cpp" ||
              selectedLanguage === "java"
            ? selectedLanguage
            : null;
      const detail = await createAssessmentSession(
        {
          mode,
          topic_slug: resolvedSlug,
          custom_topic_title: useOpenTopic ? selectedCustomTopicTitle : null,
          conversation_id: selectedConversationId,
          language_slug: effectiveLanguage,
          difficulty_level: defaultDifficulty,
          question_count: 3,
          allow_ai_fallback: true,
        },
        apiBase,
      );
      setActiveSession(detail);
      setCurrentItemIndex(0);
      setSelectedOption(null);
      setPredictedOutput("");
      setPendingKey(null);
      setSessions((prev) => [detail.session, ...prev.filter((s) => s.id !== detail.session.id)]);
    } catch (err) {
      if (err instanceof ApiError) {
        setActionError({ code: err.errorCode ?? null, message: err.message });
      } else {
        setActionError({
          code: null,
          message: err instanceof Error ? err.message : "Unable to start assessment.",
        });
      }
    } finally {
      setCreatingMode(null);
    }
  };

  const handleOpenSession = async (sessionId: string) => {
    setActionError(null);
    try {
      const detail = await fetchAssessmentSession(sessionId, apiBase);
      setActiveSession(detail);
      setCurrentItemIndex(getNextUnansweredItemIndex(detail.items));
      setSelectedOption(null);
      setPredictedOutput("");
      setPendingKey(null);
    } catch (err) {
      setActionError({
        code: null,
        message: err instanceof Error ? err.message : "Unable to open assessment session.",
      });
    }
  };

  const currentItem = activeSession?.items[currentItemIndex];

  const handleSubmit = async () => {
    if (!activeSession || !currentItem || submitting) return;
    if (!canSubmitAnswer(currentItem, selectedOption, predictedOutput)) return;

    const idempKey = pendingKey ?? generateAssessmentIdempotencyKey(activeSession.session.id, currentItem.id);
    if (!pendingKey) setPendingKey(idempKey);

    setSubmitting(true);
    setActionError(null);
    try {
      const res = await submitAssessmentAnswer(
        activeSession.session.id,
        currentItem.id,
        currentItem.item_type === "mcq"
          ? { idempotency_key: idempKey, selected_option_index: selectedOption }
          : { idempotency_key: idempKey, predicted_output: predictedOutput },
        apiBase,
      );
      setActiveSession((prev) => {
        if (!prev) return prev;
        return {
          session: res.session,
          items: prev.items.map((it) => (it.id === res.item.id ? res.item : it)),
          feedback: res.feedback,
        };
      });
      setSessions((prev) => prev.map((s) => (s.id === res.session.id ? res.session : s)));
      setPendingKey(null);
    } catch (err) {
      setActionError({
        code: err instanceof ApiError ? (err.errorCode ?? null) : null,
        message: err instanceof Error ? err.message : "Failed to submit answer.",
      });
    } finally {
      setSubmitting(false);
    }
  };

  const handleCompleteEarly = async () => {
    if (!activeSession || completing) return;
    setCompleting(true);
    setActionError(null);
    try {
      const detail = await completeAssessmentSession(activeSession.session.id, apiBase);
      setActiveSession(detail);
      setSessions((prev) => prev.map((s) => (s.id === detail.session.id ? detail.session : s)));
    } catch (err) {
      setActionError({
        code: null,
        message: err instanceof Error ? err.message : "Failed to complete session.",
      });
    } finally {
      setCompleting(false);
    }
  };

  const handleSelectItem = (idx: number) => {
    setCurrentItemIndex(idx);
    setSelectedOption(null);
    setPredictedOutput("");
    setPendingKey(null);
    setActionError(null);
  };

  if (historyLoading) {
    return (
      <StatusState
        variant="loading"
        title="Loading Assessment Center"
        message="Preparing curated questions and recent assessment sessions..."
      />
    );
  }

  if (historyError) {
    return (
      <StatusState
        variant="error"
        title="Assessment Center Unavailable"
        message={historyError}
        actionLabel="Retry"
        onAction={() => void loadInitial()}
      />
    );
  }

  return (
    <div className="assessments-page">
      <section className="panel assessment-launcher">
        <div className="assessment-header-row">
          <div>
            <h2>Assessment Center</h2>
            <p className="muted">
              Check conceptual understanding with MCQs and trace execution with curated code-output prediction.
            </p>
          </div>
          {activeSession && (
            <button
              type="button"
              className="workspace-mini-btn"
              onClick={() => {
                setActiveSession(null);
                setActionError(null);
              }}
            >
              All Sessions
            </button>
          )}
        </div>

        <div className="assessment-controls">
          <label className="assessment-topic-label">
            <span>Topic</span>
            <select
              id="assessment-topic-select"
              value={targetTopicSlug}
              onChange={(e) => {
                const next = e.target.value;
                setTargetTopicSlug(next);
                setTopicSlug(next || null);
              }}
            >
              {selectedCustomTopicTitle && !targetTopicSlug && (
                <option value="">Open Topic: {selectedCustomTopicTitle}</option>
              )}
              {topics.map((t) => (
                <option key={t.slug} value={t.slug}>
                  {t.title} ({t.language_slug ?? "language-neutral"})
                </option>
              ))}
            </select>
          </label>

          <div className="assessment-launch-buttons">
            <button
              type="button"
              className="workspace-primary-btn"
              disabled={creatingMode !== null}
              onClick={() => void handleStart("mcq")}
            >
              {creatingMode === "mcq" ? "Starting MCQ..." : "Start MCQ Check"}
            </button>
            <button
              type="button"
              className="workspace-mini-btn"
              disabled={creatingMode !== null}
              onClick={() => void handleStart("output_prediction")}
            >
              {creatingMode === "output_prediction" ? "Starting Trace..." : "Start Output Prediction"}
            </button>
            <button
              type="button"
              className="workspace-mini-btn"
              onClick={() => {
                const selectedTopicObj = targetTopicSlug
                  ? topics.find((t) => t.slug === targetTopicSlug)
                  : undefined;
                if (
                  selectedTopicObj?.language_slug === "python" ||
                  selectedTopicObj?.language_slug === "cpp" ||
                  selectedTopicObj?.language_slug === "java"
                ) {
                  setCodingLanguage(selectedTopicObj.language_slug);
                }
                setCodingDrawerOpen(true);
              }}
            >
              Practice Coding Challenge
            </button>
          </div>
        </div>

        {actionError && (
          <StatusState
            variant="error"
            title={
              actionError.code === "NO_CURATED_OUTPUT_PREDICTION"
                ? "Curated Output Prediction Unavailable for This Topic"
                : "Assessment Notice"
            }
            message={actionError.message}
            actionLabel={
              actionError.code === "NO_CURATED_OUTPUT_PREDICTION" ? "Try MCQ Check Instead" : "Dismiss"
            }
            onAction={() => {
              if (actionError.code === "NO_CURATED_OUTPUT_PREDICTION") {
                void handleStart("mcq");
              } else {
                setActionError(null);
              }
            }}
          />
        )}
      </section>

      {activeSession && currentItem ? (
        <section className="panel assessment-runner" aria-label="Active Assessment">
          <div className="assessment-runner-top">
            <div className="assessment-badges">
              <span className="badge">{formatAssessmentModeLabel(activeSession.session.assessment_mode)}</span>
              <span className="badge">
                {currentItem.source_type === "canonical" ? "Curated Canonical" : "AI Generated"}
              </span>
              {currentItem.language_slug && <span className="badge">{currentItem.language_slug}</span>}
              <span className="badge">
                Question {currentItemIndex + 1} of {activeSession.items.length}
              </span>
            </div>

            <div className="assessment-runner-actions">
              <button
                type="button"
                className="workspace-mini-btn"
                onClick={() => openRightPanelTab("hints")}
              >
                Need a Hint?
              </button>
              {activeSession.session.status === "in_progress" && (
                <button
                  type="button"
                  className="workspace-mini-btn"
                  disabled={completing}
                  onClick={() => void handleCompleteEarly()}
                >
                  {completing ? "Finishing..." : "Finish Session"}
                </button>
              )}
            </div>
          </div>

          <div className="assessment-step-pills" role="tablist" aria-label="Assessment Questions">
            {activeSession.items.map((item, idx) => (
              <button
                key={item.id}
                type="button"
                role="tab"
                aria-selected={idx === currentItemIndex}
                className={`assessment-step-pill ${idx === currentItemIndex ? "active" : ""} ${
                  item.attempt
                    ? item.attempt.is_correct
                      ? "pill-correct"
                      : "pill-incorrect"
                    : ""
                }`}
                onClick={() => handleSelectItem(idx)}
              >
                Q{idx + 1}
              </button>
            ))}
          </div>

          <div className="assessment-question-body">
            <h3>{currentItem.prompt_text}</h3>

            {currentItem.code_snippet && (
              <div className="assessment-code-wrap">
                <CodeMirrorEditor
                  value={currentItem.code_snippet}
                  language={
                    currentItem.language_slug === "cpp"
                      ? "cpp"
                      : currentItem.language_slug === "java"
                        ? "java"
                        : "python"
                  }
                  onChange={() => {}}
                  disabled
                />
              </div>
            )}

            {currentItem.item_type === "mcq" && currentItem.options && (
              <fieldset className="assessment-options" disabled={currentItem.answered || submitting}>
                <legend className="sr-only">Choose one answer</legend>
                {currentItem.options.map((option, idx) => {
                  const chosen = currentItem.attempt
                    ? Number(currentItem.attempt.submitted_answer.selected_option_index) === idx
                    : selectedOption === idx;
                  const correctIdx =
                    currentItem.expected_answer &&
                    typeof currentItem.expected_answer.correct_option_index === "number"
                      ? currentItem.expected_answer.correct_option_index
                      : null;
                  const isCorrectOpt = currentItem.answered && correctIdx === idx;
                  const isWrongChosen = currentItem.answered && chosen && correctIdx !== idx;

                  return (
                    <label
                      key={idx}
                      className={`assessment-option-row ${chosen ? "selected" : ""} ${
                        isCorrectOpt ? "opt-correct" : ""
                      } ${isWrongChosen ? "opt-incorrect" : ""}`}
                    >
                      <input
                        type="radio"
                        name={`mcq-${currentItem.id}`}
                        checked={chosen}
                        onChange={() => setSelectedOption(idx)}
                      />
                      <span>{option}</span>
                    </label>
                  );
                })}
              </fieldset>
            )}

            {currentItem.item_type === "output_prediction" && (
              <label className="assessment-output-label">
                <span>Your predicted output</span>
                <textarea
                  id={`output-prediction-${currentItem.id}`}
                  rows={3}
                  disabled={currentItem.answered || submitting}
                  value={
                    currentItem.attempt
                      ? String(currentItem.attempt.submitted_answer.predicted_output ?? "")
                      : predictedOutput
                  }
                  onChange={(e) => setPredictedOutput(e.target.value)}
                  placeholder="Type the exact stdout output..."
                />
              </label>
            )}

            {!currentItem.answered && activeSession.session.status === "in_progress" && (
              <div className="assessment-submit-row">
                <button
                  type="button"
                  className="workspace-primary-btn"
                  disabled={!canSubmitAnswer(currentItem, selectedOption, predictedOutput) || submitting}
                  onClick={() => void handleSubmit()}
                >
                  {submitting
                    ? "Grading..."
                    : currentItem.item_type === "mcq"
                      ? "Submit Answer"
                      : "Check Prediction"}
                </button>
              </div>
            )}

            {currentItem.answered && currentItem.attempt && (
              <div
                className={`assessment-feedback-box ${getAssessmentOutcomeBadgeClass(
                  currentItem.attempt.is_correct,
                )}`}
                role="status"
              >
                <div className="assessment-feedback-head">
                  <strong>{currentItem.attempt.is_correct ? "Correct" : "Incorrect"}</strong>
                  {currentItemIndex + 1 < activeSession.items.length && (
                    <button
                      type="button"
                      className="workspace-mini-btn"
                      onClick={() => handleSelectItem(currentItemIndex + 1)}
                    >
                      Next Question
                    </button>
                  )}
                </div>

                {currentItem.item_type === "output_prediction" && currentItem.expected_answer && (
                  <div className="assessment-output-compare">
                    <div>
                      <span className="muted">Your Prediction:</span>
                      <pre>{String(currentItem.attempt.submitted_answer.predicted_output ?? "")}</pre>
                    </div>
                    <div>
                      <span className="muted">Expected Output:</span>
                      <pre>{String(currentItem.expected_answer.expected_output ?? "")}</pre>
                    </div>
                  </div>
                )}

                <p>{currentItem.explanation_text}</p>
                {currentItem.misconception_note && (
                  <p className="muted">
                    <strong>Common misconception:</strong> {currentItem.misconception_note}
                  </p>
                )}
              </div>
            )}
          </div>

          {activeSession.session.status === "completed" && activeSession.feedback && (
            <section className="assessment-completion-card" aria-label="Assessment Results">
              <h3>
                Session Complete — {formatAssessmentScore(activeSession.session)}
              </h3>
              <p>{activeSession.feedback.summary_text}</p>

              {activeSession.feedback.recurring_mistakes.length > 0 && (
                <div className="assessment-mistakes-box">
                  <strong>Active Recurring Patterns</strong>
                  <ul>
                    {activeSession.feedback.recurring_mistakes.map((m, idx) => (
                      <li key={idx}>
                        [{m.error_category}] {m.summary_text} ({m.occurrence_count}x)
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              <div className="assessment-next-steps">
                {activeSession.feedback.next_steps.map((step) => (
                  <button
                    key={step.action_label}
                    type="button"
                    className="workspace-mini-btn"
                    title={step.description}
                    onClick={() => navigate(step.route_path)}
                  >
                    {step.action_label}
                  </button>
                ))}
              </div>
            </section>
          )}
        </section>
      ) : (
        <section className="panel assessment-history-panel" aria-label="Recent Assessments">
          <h3>Recent Assessment Sessions</h3>
          {sessions.length === 0 ? (
            <StatusState
              variant="empty"
              title="No Assessments Yet"
              message="Choose a topic above and click Start MCQ Check or Start Output Prediction to begin."
            />
          ) : (
            <ul className="assessment-session-list">
              {sessions.map((s) => (
                <li key={s.id} className="assessment-session-row">
                  <div>
                    <strong>{s.topic_title ?? s.custom_topic_title ?? "Topic Assessment"}</strong>
                    <p className="muted">
                      {formatAssessmentModeLabel(s.assessment_mode)} · {s.status} ·{" "}
                      {formatAssessmentScore(s)}
                    </p>
                  </div>
                  <button
                    type="button"
                    className="workspace-mini-btn"
                    onClick={() => void handleOpenSession(s.id)}
                  >
                    {s.status === "in_progress" ? "Resume" : "Review"}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
    </div>
  );
}
