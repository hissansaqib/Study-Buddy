import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ApiError,
  completeAssessmentSession,
  createWeaknessCodingPractice,
  createWeaknessMcqPractice,
  fetchWeaknessDiagnosis,
  streamWeaknessExplanation,
  submitAssessmentAnswer,
  submitChallengeSolution,
  type AssessmentItemPublicResponse,
  type AssessmentSessionSummaryResponse,
  type ChallengeSessionDetailResponse,
  type ChallengeSubmitResponse,
  type WeaknessDiagnosisResponse,
  type WeaknessPracticeMCQResponse,
  type WeaknessScope,
} from "../api/client.ts";
import {
  formatCodeSnippetAsMarkdown,
  formatPartialTestCreditBanner,
  generateAssessmentIdempotencyKey,
  shouldRenderSeparateCodeSnippet,
} from "../assessmentHelpers.ts";
import type { Theme } from "../theme.ts";
import {
  formatWeaknessLanguageLabel,
  formatWeaknessSeverity,
  getWeaknessEmptyStateCopy,
  getWeaknessGapBadge,
  hasCodingApplicableWeakness,
  resolveWeaknessLanguage,
  resolveWeaknessScopeFilters,
} from "../weaknessHelpers.ts";
import type { WorkspaceLanguage } from "../workspaceState.ts";
import { BrandLogo } from "./BrandLogo.tsx";
import { ChatMarkdown } from "./ChatMarkdown.tsx";
import { CodeMirrorEditor } from "./CodeMirrorEditor.tsx";
import { StatusState } from "./StatusState.tsx";

interface WeaknessLabPageProps {
  apiBase: string;
  theme: Theme;
  workspaceLanguage: WorkspaceLanguage;
  onNavigate: (pathname: string) => void;
}

export function WeaknessLabPage({
  apiBase,
  theme,
  workspaceLanguage,
  onNavigate,
}: WeaknessLabPageProps) {
  const activeLanguage = resolveWeaknessLanguage(workspaceLanguage);
  const languageLabel = formatWeaknessLanguageLabel(activeLanguage);

  const [scope, setScope] = useState<WeaknessScope>("language");
  const [topicSlug, setTopicSlug] = useState<string | null>(null);
  const [subtopicSlug, setSubtopicSlug] = useState<string | null>(null);

  const [diagnosis, setDiagnosis] = useState<WeaknessDiagnosisResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  // Coaching stream state
  const [coachingText, setCoachingText] = useState<string>("");
  const [isStreamingExplain, setIsStreamingExplain] = useState<boolean>(false);
  const [coachingError, setCoachingError] = useState<string | null>(null);
  const [coachingTargetsLabel, setCoachingTargetsLabel] = useState<string | null>(null);
  const explainAbortRef = useRef<AbortController | null>(null);

  // Targeted MCQ runner state
  const [isBuildingQuiz, setIsBuildingQuiz] = useState<boolean>(false);
  const [mcqError, setMcqError] = useState<string | null>(null);
  const [mcqSession, setMcqSession] = useState<AssessmentSessionSummaryResponse | null>(null);
  const [mcqItems, setMcqItems] = useState<AssessmentItemPublicResponse[]>([]);
  const [mcqFocusSummary, setMcqFocusSummary] = useState<string | null>(null);
  const [selectedOptions, setSelectedOptions] = useState<Record<string, number>>({});
  const [submittingItemId, setSubmittingItemId] = useState<string | null>(null);

  // Targeted Coding runner state
  const [isBuildingCoding, setIsBuildingCoding] = useState<boolean>(false);
  const [codingError, setCodingError] = useState<string | null>(null);
  const [codingSession, setCodingSession] = useState<ChallengeSessionDetailResponse | null>(null);
  const [codingCode, setCodingCode] = useState<string>("");
  const [isSubmittingCode, setIsSubmittingCode] = useState<boolean>(false);
  const [codingSubmitResult, setCodingSubmitResult] = useState<ChallengeSubmitResponse | null>(null);

  const loadDiagnosis = useCallback(
    async (
      targetScope: WeaknessScope,
      targetTopic: string | null,
      targetSubtopic: string | null,
    ) => {
      setLoading(true);
      setLoadError(null);
      try {
        const res = await fetchWeaknessDiagnosis(apiBase, {
          language_slug: activeLanguage,
          scope: targetScope,
          topic_slug: targetScope === "topic" ? targetTopic : undefined,
          subtopic_slug: targetScope === "subtopic" ? targetSubtopic : undefined,
        });
        setDiagnosis(res);
      } catch (err) {
        const msg =
          err instanceof ApiError
            ? err.message
            : "Unable to load Weakness Lab diagnosis.";
        setLoadError(msg);
      } finally {
        setLoading(false);
      }
    },
    [apiBase, activeLanguage],
  );

  // Reset scope & panels when global language changes
  useEffect(() => {
    explainAbortRef.current?.abort();
    explainAbortRef.current = null;
    setIsStreamingExplain(false);
    setScope("language");
    setTopicSlug(null);
    setSubtopicSlug(null);
    setCoachingText("");
    setCoachingError(null);
    setCoachingTargetsLabel(null);
    setMcqSession(null);
    setMcqItems([]);
    setMcqFocusSummary(null);
    setMcqError(null);
    setSelectedOptions({});
    setCodingSession(null);
    setCodingCode("");
    setCodingError(null);
    setCodingSubmitResult(null);
    void loadDiagnosis("language", null, null);
  }, [activeLanguage, loadDiagnosis]);

  useEffect(() => {
    return () => {
      explainAbortRef.current?.abort();
    };
  }, []);

  const resolvedFilters = useMemo(() => {
    if (!diagnosis) {
      return resolveWeaknessScopeFilters({ topics: [] }, scope, topicSlug, subtopicSlug);
    }
    return resolveWeaknessScopeFilters(
      diagnosis.available_filters,
      scope,
      topicSlug,
      subtopicSlug,
    );
  }, [diagnosis, scope, topicSlug, subtopicSlug]);

  const handleScopeChange = (nextScope: WeaknessScope) => {
    if (!diagnosis) {
      setScope(nextScope);
      return;
    }
    const next = resolveWeaknessScopeFilters(
      diagnosis.available_filters,
      nextScope,
      topicSlug,
      subtopicSlug,
    );
    setScope(nextScope);
    setTopicSlug(next.topicSlug);
    setSubtopicSlug(next.subtopicSlug);
    void loadDiagnosis(nextScope, next.topicSlug, next.subtopicSlug);
  };

  const handleTopicChange = (nextTopicSlug: string) => {
    setTopicSlug(nextTopicSlug);
    if (scope === "subtopic" && diagnosis) {
      const next = resolveWeaknessScopeFilters(
        diagnosis.available_filters,
        "subtopic",
        nextTopicSlug,
        null,
      );
      setSubtopicSlug(next.subtopicSlug);
      void loadDiagnosis("subtopic", nextTopicSlug, next.subtopicSlug);
    } else {
      setSubtopicSlug(null);
      void loadDiagnosis("topic", nextTopicSlug, null);
    }
  };

  const handleSubtopicChange = (nextSubSlug: string) => {
    setSubtopicSlug(nextSubSlug);
    void loadDiagnosis("subtopic", topicSlug, nextSubSlug);
  };

  const handleStopCoaching = () => {
    explainAbortRef.current?.abort();
    explainAbortRef.current = null;
    setIsStreamingExplain(false);
  };

  const runBuildMcqQuiz = useCallback(async () => {
    setIsBuildingQuiz(true);
    setMcqError(null);
    try {
      const res: WeaknessPracticeMCQResponse = await createWeaknessMcqPractice(apiBase, {
        language_slug: activeLanguage,
        scope,
        topic_slug: scope === "topic" ? resolvedFilters.topicSlug : undefined,
        subtopic_slug: scope === "subtopic" ? resolvedFilters.subtopicSlug : undefined,
        question_count: 4,
      });
      setMcqSession(res.session);
      setMcqItems(res.items);
      setMcqFocusSummary(
        `${res.weakness_focus_summary} (${res.targeted_subtopic_titles.join(", ")})`,
      );
      setSelectedOptions({});
    } catch (err) {
      const msg =
        err instanceof ApiError
          ? err.message
          : "Unable to generate targeted MCQ quiz.";
      setMcqError(msg);
    } finally {
      setIsBuildingQuiz(false);
    }
  }, [apiBase, activeLanguage, scope, resolvedFilters.topicSlug, resolvedFilters.subtopicSlug]);

  const runExplainStream = useCallback(
    async (chainQuizAfterDone: boolean) => {
      explainAbortRef.current?.abort();
      const ctrl = new AbortController();
      explainAbortRef.current = ctrl;

      setIsStreamingExplain(true);
      setCoachingError(null);
      setCoachingText("");
      if (diagnosis && diagnosis.weak_subtopics.length > 0) {
        const names = diagnosis.weak_subtopics
          .slice(0, 4)
          .map((w) => w.subtopic_title)
          .join(", ");
        setCoachingTargetsLabel(names);
      }

      let streamErrored = false;
      try {
        await streamWeaknessExplanation(
          apiBase,
          {
            language_slug: activeLanguage,
            scope,
            topic_slug: scope === "topic" ? resolvedFilters.topicSlug : undefined,
            subtopic_slug: scope === "subtopic" ? resolvedFilters.subtopicSlug : undefined,
          },
          {
            onToken: (tok) => {
              setCoachingText((prev) => prev + tok);
            },
            onError: (err) => {
              streamErrored = true;
              setCoachingError(err.message);
            },
            onDone: () => {
              setIsStreamingExplain(false);
            },
          },
          ctrl.signal,
        );
      } catch (err) {
        if (!ctrl.signal.aborted) {
          streamErrored = true;
          setCoachingError(
            err instanceof Error ? err.message : "Streaming weakness coaching failed.",
          );
        }
      } finally {
        setIsStreamingExplain(false);
        if (explainAbortRef.current === ctrl) {
          explainAbortRef.current = null;
        }
      }

      if (chainQuizAfterDone && !ctrl.signal.aborted && !streamErrored) {
        await runBuildMcqQuiz();
      }
    },
    [
      apiBase,
      activeLanguage,
      scope,
      resolvedFilters.topicSlug,
      resolvedFilters.subtopicSlug,
      diagnosis,
      runBuildMcqQuiz,
    ],
  );

  const handleBuildCodingFix = async () => {
    setIsBuildingCoding(true);
    setCodingError(null);
    setCodingSubmitResult(null);
    try {
      const res = await createWeaknessCodingPractice(apiBase, {
        language_slug: activeLanguage,
        scope,
        topic_slug: scope === "topic" ? resolvedFilters.topicSlug : undefined,
        subtopic_slug: scope === "subtopic" ? resolvedFilters.subtopicSlug : undefined,
      });
      setCodingSession(res);
      setCodingCode(res.starter_code);
    } catch (err) {
      const msg =
        err instanceof ApiError
          ? err.message
          : "Unable to create targeted coding challenge.";
      setCodingError(msg);
    } finally {
      setIsBuildingCoding(false);
    }
  };

  const handleSubmitMcqItem = async (item: AssessmentItemPublicResponse) => {
    if (!mcqSession) return;
    const selectedIdx = selectedOptions[item.id];
    if (selectedIdx === undefined) return;
    setSubmittingItemId(item.id);
    setMcqError(null);
    try {
      const res = await submitAssessmentAnswer(
        mcqSession.id,
        item.id,
        {
          idempotency_key: generateAssessmentIdempotencyKey(mcqSession.id, item.id),
          selected_option_index: selectedIdx,
        },
        apiBase,
      );
      let nextSession = res.session;
      setMcqItems((prev) => prev.map((it) => (it.id === item.id ? res.item : it)));
      if (
        res.session.answered_items >= res.session.total_items &&
        res.session.status !== "completed"
      ) {
        const completed = await completeAssessmentSession(mcqSession.id, apiBase);
        nextSession = completed.session;
        setMcqItems(completed.items);
      }
      setMcqSession(nextSession);
      if (nextSession.status === "completed") {
        void loadDiagnosis(scope, resolvedFilters.topicSlug, resolvedFilters.subtopicSlug);
      }
    } catch (err) {
      setMcqError(err instanceof ApiError ? err.message : "Failed to submit answer.");
    } finally {
      setSubmittingItemId(null);
    }
  };

  const handleSubmitCodingSolution = async () => {
    if (!codingSession || !codingCode.trim()) return;
    setIsSubmittingCode(true);
    setCodingError(null);
    try {
      const res = await submitChallengeSolution(
        codingSession.session_id,
        {
          idempotency_key: `weak-code-${codingSession.session_id.slice(0, 8)}-${Date.now()}`,
          code: codingCode,
        },
        apiBase,
      );
      setCodingSubmitResult(res);
      void loadDiagnosis(scope, resolvedFilters.topicSlug, resolvedFilters.subtopicSlug);
    } catch (err) {
      setCodingError(err instanceof ApiError ? err.message : "Failed to run coding challenge.");
    } finally {
      setIsSubmittingCode(false);
    }
  };

  const isAnyAiBusy = isStreamingExplain || isBuildingQuiz || isBuildingCoding;
  const canRunCoding =
    Boolean(diagnosis?.has_sufficient_data) &&
    hasCodingApplicableWeakness(diagnosis?.weak_subtopics ?? []);
  const touchedTopics = diagnosis?.available_filters.topics ?? [];
  const partialCreditBanner = codingSubmitResult
    ? formatPartialTestCreditBanner(codingSubmitResult.attempt)
    : null;

  return (
    <div className="weakness-page">
      <header className="weakness-header">
        <div>
          <h1 className="weakness-title">Weakness Lab — {languageLabel}</h1>
          <p className="weakness-subtitle">
            Deterministic diagnosis of your studied &amp; practiced {languageLabel} gaps—excluding
            untouched 0% topics—paired with grounded coaching and Assessments-synced practice.
          </p>
        </div>

        <div className="weakness-scope-bar" role="group" aria-label="Weakness Diagnosis Scope">
          {(["language", "topic", "subtopic"] as const).map((mode) => (
            <button
              key={mode}
              type="button"
              className={`weakness-scope-btn${scope === mode ? " weakness-scope-btn-active" : ""}`}
              disabled={mode !== "language" && touchedTopics.length === 0}
              onClick={() => handleScopeChange(mode)}
            >
              {mode === "language"
                ? "Entire Language"
                : mode === "topic"
                  ? "Topic"
                  : "Subtopic"}
            </button>
          ))}
        </div>
      </header>

      {(scope === "topic" || scope === "subtopic") && touchedTopics.length > 0 && (
        <div className="weakness-filter-row">
          <label className="weakness-filter-field">
            <span>Touched Topic</span>
            <select
              className="workspace-select"
              value={resolvedFilters.topicSlug ?? ""}
              onChange={(e) => handleTopicChange(e.target.value)}
            >
              {resolvedFilters.availableTopics.map((t) => (
                <option key={t.topic_id} value={t.topic_slug}>
                  {t.topic_title} ({t.weak_subtopic_count} weak / {t.touched_subtopic_count} touched)
                </option>
              ))}
            </select>
          </label>

          {scope === "subtopic" && (
            <label className="weakness-filter-field">
              <span>Touched Subtopic</span>
              <select
                className="workspace-select"
                value={resolvedFilters.subtopicSlug ?? ""}
                onChange={(e) => handleSubtopicChange(e.target.value)}
              >
                {resolvedFilters.availableSubtopics.map((s) => (
                  <option key={s.subtopic_id} value={s.subtopic_slug}>
                    {s.subtopic_title} ({s.overall_mastery.toFixed(0)}%
                    {s.is_weak ? " • weak" : " • strong"})
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>
      )}

      {loading && (
        <StatusState
          variant="loading"
          title="Analyzing recorded evidence"
          message={`Checking touched ${languageLabel} mastery, quizzes, and Podman attempts...`}
        />
      )}

      {!loading && loadError && (
        <StatusState
          variant="error"
          title="Could not load Weakness Lab"
          message={loadError}
          actionLabel="Retry"
          onAction={() =>
            void loadDiagnosis(scope, resolvedFilters.topicSlug, resolvedFilters.subtopicSlug)
          }
        />
      )}

      {!loading && !loadError && diagnosis && !diagnosis.has_sufficient_data && (
        <section className="weakness-empty-card" aria-label="Weakness Lab Empty State">
          <BrandLogo size={diagnosis.empty_reason === "no_activity_yet" ? "lg" : "md"} />
          <h2>
            {getWeaknessEmptyStateCopy(diagnosis.empty_reason, activeLanguage).title}
          </h2>
          <p>{getWeaknessEmptyStateCopy(diagnosis.empty_reason, activeLanguage).message}</p>
          <div className="weakness-empty-actions">
            {diagnosis.empty_reason === "no_activity_yet" && (
              <button
                type="button"
                className="primary-btn"
                onClick={() => onNavigate("/")}
              >
                Start in AI Tutor
              </button>
            )}
            <button
              type="button"
              className={diagnosis.empty_reason === "no_activity_yet" ? "secondary-btn" : "primary-btn"}
              onClick={() => onNavigate("/assessments")}
            >
              Open Assessments
            </button>
          </div>
        </section>
      )}

      {!loading && !loadError && diagnosis && diagnosis.has_sufficient_data && (
        <>
          <section className="weakness-action-bar" aria-label="Remediation Actions">
            <button
              type="button"
              className="primary-btn"
              disabled={isAnyAiBusy}
              onClick={() => void runExplainStream(true)}
            >
              Explain &amp; Build Quiz
            </button>
            <button
              type="button"
              className="secondary-btn"
              disabled={isAnyAiBusy}
              onClick={() => void runExplainStream(false)}
            >
              Explain Only
            </button>
            <button
              type="button"
              className="secondary-btn"
              disabled={isAnyAiBusy}
              onClick={() => void runBuildMcqQuiz()}
            >
              Targeted Quiz (MCQ)
            </button>
            <button
              type="button"
              className="secondary-btn"
              disabled={isAnyAiBusy || !canRunCoding}
              title={
                canRunCoding
                  ? "Generate a targeted Podman coding challenge for your top coding weakness"
                  : "No coding-applicable weak subtopic in this scope"
              }
              onClick={() => void handleBuildCodingFix()}
            >
              Targeted Coding Fix
            </button>
            {isStreamingExplain && (
              <button
                type="button"
                className="danger-btn"
                onClick={handleStopCoaching}
              >
                Stop
              </button>
            )}
          </section>

          <section className="weakness-cards-grid" aria-label="Diagnosed Weak Subtopics">
            {diagnosis.weak_subtopics.map((item) => {
              const sev = formatWeaknessSeverity(item.severity_score);
              return (
                <article key={item.subtopic_id} className="weakness-card">
                  <div className="weakness-card-header">
                    <div>
                      <span className="weakness-card-topic">{item.topic_title}</span>
                      <h2 className="weakness-card-title">{item.subtopic_title}</h2>
                    </div>
                    <span className={`weakness-severity weakness-severity-${sev.level}`}>
                      {sev.label} ({sev.scoreText})
                    </span>
                  </div>

                  <div className="weakness-mastery-row">
                    <span>Overall: {item.overall_mastery.toFixed(0)}%</span>
                    <span>Theory: {item.theory_score.toFixed(0)}/30</span>
                    <span>MCQ: {item.mcq_score.toFixed(0)}</span>
                    <span>Code: {item.coding_applicable ? item.coding_score.toFixed(0) : "N/A"}</span>
                  </div>

                  <div className="weakness-gap-pills">
                    {item.gap_types.map((g) => {
                      const badge = getWeaknessGapBadge(g);
                      return (
                        <span key={g} className={badge.className}>
                          {badge.label}
                        </span>
                      );
                    })}
                  </div>

                  {item.evidence_notes.length > 0 && (
                    <ul className="weakness-evidence-list">
                      {item.evidence_notes.map((note, idx) => (
                        <li key={idx}>{note}</li>
                      ))}
                    </ul>
                  )}
                </article>
              );
            })}
          </section>

          {(isStreamingExplain || coachingText || coachingError) && (
            <section className="weakness-panel" aria-label="Targeted AI Coaching">
              <div className="weakness-panel-header">
                <div className="weakness-panel-title-row">
                  <BrandLogo size="sm" animated={isStreamingExplain} />
                  <div>
                    <h2>Targeted AI Coaching</h2>
                    {coachingTargetsLabel && (
                      <p className="weakness-panel-meta">
                        Addressing: {coachingTargetsLabel}
                      </p>
                    )}
                  </div>
                </div>
                {isStreamingExplain && (
                  <button type="button" className="danger-btn" onClick={handleStopCoaching}>
                    Stop
                  </button>
                )}
              </div>

              {coachingError && (
                <p className="weakness-error-banner" role="alert">
                  {coachingError}
                </p>
              )}

              {coachingText ? (
                <ChatMarkdown content={coachingText} />
              ) : (
                isStreamingExplain && (
                  <div className="ai-wait-card">
                    <BrandLogo size="md" animated />
                    <div className="ai-wait-card-text">
                      <strong>Diagnosing your recorded misses...</strong>
                      <span>Streaming grounded coaching from local Ollama</span>
                    </div>
                  </div>
                )
              )}
            </section>
          )}

          {(isBuildingQuiz || mcqSession || mcqError) && (
            <section className="weakness-panel" aria-label="Targeted MCQ Practice">
              <div className="weakness-panel-header">
                <div>
                  <h2>Targeted MCQ Practice</h2>
                  {mcqFocusSummary && (
                    <p className="weakness-panel-meta">{mcqFocusSummary}</p>
                  )}
                </div>
                {mcqSession && (
                  <button
                    type="button"
                    className="secondary-btn"
                    onClick={() => onNavigate("/assessments")}
                  >
                    Synced to Assessments → Open in Assessments
                  </button>
                )}
              </div>

              {mcqError && (
                <p className="weakness-error-banner" role="alert">
                  {mcqError}
                </p>
              )}

              {isBuildingQuiz && (
                <div className="ai-wait-card">
                  <BrandLogo size="md" animated />
                  <div className="ai-wait-card-text">
                    <strong>Building targeted 4-question MCQ quiz...</strong>
                    <span>Verifying code-output items via Podman sandbox</span>
                  </div>
                </div>
              )}

              {mcqSession && mcqItems.length > 0 && (
                <div className="weakness-quiz-list">
                  {mcqSession.status === "completed" && (
                    <div className="weakness-quiz-score-banner">
                      <strong>
                        Quiz Completed: {mcqSession.correct_items}/{mcqSession.total_items} correct (
                        {mcqSession.score_pct?.toFixed(0) ?? 0}%)
                      </strong>
                      <span>Mastery and diagnosis updated automatically.</span>
                    </div>
                  )}

                  {mcqItems.map((item, idx) => (
                    <div key={item.id} className="weakness-quiz-item">
                      <div className="weakness-quiz-item-head">
                        <span>
                          Question {idx + 1} of {mcqItems.length}
                        </span>
                        {item.subtopic_title && (
                          <span className="badge">{item.subtopic_title}</span>
                        )}
                      </div>
                      <div className="weakness-quiz-stem">
                        <ChatMarkdown content={item.prompt_text} />
                      </div>
                      {shouldRenderSeparateCodeSnippet(item.prompt_text, item.code_snippet) && (
                        <div className="weakness-code-snippet-wrap">
                          <ChatMarkdown
                            content={formatCodeSnippetAsMarkdown(
                              item.code_snippet!,
                              item.language_slug ?? activeLanguage,
                            )}
                          />
                        </div>
                      )}
                      {item.options && (
                        <div className="weakness-options-list">
                          {item.options.map((opt, optIdx) => {
                            const isSelected = selectedOptions[item.id] === optIdx;
                            const chosenByAttempt =
                              item.attempt?.submitted_answer?.selected_option_index === optIdx;
                            const isCorrectOpt =
                              item.answered &&
                              item.expected_answer?.correct_option_index === optIdx;
                            return (
                              <label
                                key={optIdx}
                                className={`weakness-option-row${
                                  isCorrectOpt
                                    ? " weakness-option-correct"
                                    : item.answered && chosenByAttempt && !item.attempt?.is_correct
                                      ? " weakness-option-wrong"
                                      : ""
                                }`}
                              >
                                <input
                                  type="radio"
                                  name={`weak-q-${item.id}`}
                                  disabled={item.answered || submittingItemId === item.id}
                                  checked={item.answered ? chosenByAttempt : isSelected}
                                  onChange={() =>
                                    setSelectedOptions((prev) => ({
                                      ...prev,
                                      [item.id]: optIdx,
                                    }))
                                  }
                                />
                                <span>{opt}</span>
                              </label>
                            );
                          })}
                        </div>
                      )}

                      {!item.answered ? (
                        <button
                          type="button"
                          className="primary-btn"
                          disabled={
                            selectedOptions[item.id] === undefined || submittingItemId === item.id
                          }
                          onClick={() => void handleSubmitMcqItem(item)}
                        >
                          {submittingItemId === item.id ? "Checking..." : "Submit Answer"}
                        </button>
                      ) : (
                        <div
                          className={`weakness-answer-feedback ${
                            item.attempt?.is_correct
                              ? "weakness-feedback-ok"
                              : "weakness-feedback-err"
                          }`}
                        >
                          <strong>
                            {item.attempt?.is_correct ? "Correct" : "Incorrect"}
                          </strong>
                          <p>{item.explanation_text ?? item.attempt?.feedback_text}</p>
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </section>
          )}

          {(isBuildingCoding || codingSession || codingError) && (
            <section className="weakness-panel" aria-label="Targeted Coding Fix">
              <div className="weakness-panel-header">
                <div>
                  <h2>
                    Targeted Coding Fix
                    {codingSession ? `: ${codingSession.title}` : ""}
                  </h2>
                  {codingSession?.subtopic_title && (
                    <p className="weakness-panel-meta">
                      Subtopic: {codingSession.subtopic_title} ({codingSession.difficulty_level})
                    </p>
                  )}
                </div>
                {codingSession && (
                  <button
                    type="button"
                    className="secondary-btn"
                    onClick={() => onNavigate("/assessments")}
                  >
                    Open in Assessments
                  </button>
                )}
              </div>

              {codingError && (
                <p className="weakness-error-banner" role="alert">
                  {codingError}
                </p>
              )}

              {isBuildingCoding && (
                <div className="ai-wait-card">
                  <BrandLogo size="md" animated />
                  <div className="ai-wait-card-text">
                    <strong>Generating targeted coding challenge...</strong>
                    <span>Anchored to your diagnosed coding gap</span>
                  </div>
                </div>
              )}

              {codingSession && (
                <div className="weakness-coding-body">
                  <p className="weakness-coding-instructions">{codingSession.instructions}</p>
                  {codingSession.constraints && (
                    <p className="weakness-panel-meta">
                      Constraints: {codingSession.constraints}
                    </p>
                  )}

                  <div className="weakness-editor-wrap">
                    <CodeMirrorEditor
                      value={codingCode}
                      language={codingSession.language_slug}
                      onChange={setCodingCode}
                      theme={theme}
                      disabled={isSubmittingCode}
                    />
                  </div>

                  <div className="weakness-coding-actions">
                    <button
                      type="button"
                      className="primary-btn"
                      disabled={isSubmittingCode || !codingCode.trim()}
                      onClick={() => void handleSubmitCodingSolution()}
                    >
                      {isSubmittingCode ? "Running in Podman..." : "Run & Submit in Podman"}
                    </button>
                  </div>

                  {partialCreditBanner && (
                    <div className="assessment-partial-test-callout" role="status">
                      <strong>{partialCreditBanner.title}</strong>
                      <p>{partialCreditBanner.message}</p>
                    </div>
                  )}

                  {codingSubmitResult && (
                    <div
                      className={`weakness-answer-feedback ${
                        codingSubmitResult.attempt.is_correct
                          ? "weakness-feedback-ok"
                          : "weakness-feedback-err"
                      }`}
                    >
                      <strong>
                        {codingSubmitResult.attempt.is_correct
                          ? "All Tests Passed!"
                          : `Status: ${codingSubmitResult.attempt.status}`}
                      </strong>
                      <p>{codingSubmitResult.attempt.feedback_text}</p>
                    </div>
                  )}
                </div>
              )}
            </section>
          )}
        </>
      )}
    </div>
  );
}
