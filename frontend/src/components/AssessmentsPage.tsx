import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ApiError,
  checkCodingLabSandbox,
  createAssessmentSession,
  createChallengeSession,
  createCodeLibraryEntry,
  fetchAssessmentSession,
  fetchCurriculumFilterOptions,
  fetchRecommendedDifficulty,
  listAssessmentSessions,
  submitAssessmentAnswer,
  submitChallengeSolution,
  type AssessmentSessionDetailResponse,
  type AssessmentSessionSummaryResponse,
  type ChallengeSessionDetailResponse,
  type ChallengeSubmitResponse,
  type DifficultyLevel,
  type DifficultyMode,
  type FilterTopicOption,
} from "../api/client.ts";
import {
  ASSESSMENT_GENERATING_NOTE,
  buildCustomTopicOptionValue,
  canStartAssessmentLauncher,
  canSubmitAnswer,
  countGroupedTopics,
  DEFAULT_GRAND_QUIZ_COUNT,
  extractCustomTopicFromValue,
  formatAdaptiveTierBadge,
  formatAssessmentModeLabel,
  formatAssessmentScore,
  formatCodeSnippetAsMarkdown,
  formatCustomTopicOptionLabel,
  formatDifficultyLabel,
  formatLanguageFullLabel,
  formatLanguagePillLabel,
  formatPartialLogicBanner,
  formatPartialTestCreditBanner,
  formatPastResultsToggleLabel,
  generateAssessmentIdempotencyKey,
  getAssessmentOutcomeBadgeClass,
  getNextUnansweredItemIndex,
  getQuestionSubtype,
  GRAND_QUIZ_LENGTH_OPTIONS,
  groupTopicsByStage,
  isCustomTopicOptionValue,
  isOptionBasedItem,
  resolveAssessmentPrefill,
  shouldRenderSeparateCodeSnippet,
  type AssessmentLauncherMode,
  type GrandQuizQuestionCount,
  type LauncherScope,
  type McqQuestionCount,
} from "../assessmentHelpers.ts";
import { useWorkspace } from "../workspaceContext.tsx";
import type { CodingLanguage } from "../workspaceState.ts";
import { BrandLogo } from "./BrandLogo.tsx";
import { ChatMarkdown } from "./ChatMarkdown.tsx";
import { CodeMirrorEditor } from "./CodeMirrorEditor.tsx";
import { StatusState } from "./StatusState.tsx";

interface AssessmentsPageProps {
  apiBase: string;
  defaultDifficulty?: DifficultyLevel;
}

const LANGUAGES: CodingLanguage[] = ["python", "cpp", "java"];
const DIFFICULTY_OPTIONS: { value: DifficultyMode; label: string }[] = [
  { value: "adaptive", label: "Adaptive (Recommended)" },
  { value: "beginner", label: "Beginner" },
  { value: "intermediate", label: "Intermediate" },
  { value: "advanced", label: "Advanced" },
];

export function AssessmentsPage({ apiBase, defaultDifficulty = "beginner" }: AssessmentsPageProps) {
  const {
    selectedLanguage,
    setLanguage: setWorkspaceLanguage,
    pendingAssessmentPrefill,
    setPendingAssessmentPrefill,
  } = useWorkspace();

  const [language, setLanguage] = useState<CodingLanguage>(
    selectedLanguage === "cpp" || selectedLanguage === "java" ? selectedLanguage : "python",
  );
  const [scope, setScope] = useState<LauncherScope>("curriculum");
  const [topicSearch, setTopicSearch] = useState<string>("");
  const [selectedTopicSlug, setSelectedTopicSlug] = useState<string>("");
  const [selectedSubtopicSlug, setSelectedSubtopicSlug] = useState<string>("");
  const [topicText, setTopicText] = useState<string>("");
  const [mode, setMode] = useState<AssessmentLauncherMode>("mcq");
  const [questionCount, setQuestionCount] = useState<McqQuestionCount>(5);
  const [grandCount, setGrandCount] = useState<GrandQuizQuestionCount>(DEFAULT_GRAND_QUIZ_COUNT);
  const [difficultyMode, setDifficultyMode] = useState<DifficultyMode>("adaptive");
  const [recommendedDifficulty, setRecommendedDifficulty] = useState<DifficultyLevel>(defaultDifficulty);
  const [recommendedReason, setRecommendedReason] = useState<string>("");

  const [curriculumTopics, setCurriculumTopics] = useState<FilterTopicOption[]>([]);
  const [topicsLoading, setTopicsLoading] = useState<boolean>(true);

  const [sessions, setSessions] = useState<AssessmentSessionSummaryResponse[]>([]);
  const [showPastResults, setShowPastResults] = useState<boolean>(false);
  const [historyLoading, setHistoryLoading] = useState<boolean>(true);

  const [activeMcq, setActiveMcq] = useState<AssessmentSessionDetailResponse | null>(null);
  const [currentItemIndex, setCurrentItemIndex] = useState<number>(0);
  const [selectedOption, setSelectedOption] = useState<number | null>(null);
  const [predictedOutput, setPredictedOutput] = useState<string>("");
  const [pendingKey, setPendingKey] = useState<string | null>(null);

  const [activeChallenge, setActiveChallenge] = useState<ChallengeSessionDetailResponse | null>(null);
  const [challengeCode, setChallengeCode] = useState<string>("");
  const [challengeResult, setChallengeResult] = useState<ChallengeSubmitResponse | null>(null);
  const [challengeSubmitting, setChallengeSubmitting] = useState<boolean>(false);
  const [sandboxChecking, setSandboxChecking] = useState<boolean>(false);
  const [savedToLibrary, setSavedToLibrary] = useState<boolean>(false);
  const [savingToLibrary, setSavingToLibrary] = useState<boolean>(false);

  const [creating, setCreating] = useState<boolean>(false);
  const [submitting, setSubmitting] = useState<boolean>(false);
  const [actionError, setActionError] = useState<string | null>(null);

  // Consume React-memory-only prefill from Analytics Roadmap or other views
  useEffect(() => {
    if (!pendingAssessmentPrefill) return;
    const resolved = resolveAssessmentPrefill(pendingAssessmentPrefill);
    setLanguage(resolved.language);
    setWorkspaceLanguage(resolved.language);
    setScope(resolved.scope);
    setSelectedTopicSlug(resolved.topicSlug);
    setSelectedSubtopicSlug(resolved.subtopicSlug);
    setTopicText(resolved.topicText);
    setTopicSearch("");
    setMode(resolved.mode);
    setActiveMcq(null);
    setActiveChallenge(null);
    setChallengeResult(null);
    setActionError(null);
    setPendingAssessmentPrefill(null);
  }, [pendingAssessmentPrefill, setPendingAssessmentPrefill, setWorkspaceLanguage]);

  // Keep Assessments language synchronized when the top-bar language selector changes
  useEffect(() => {
    if (pendingAssessmentPrefill || activeMcq || activeChallenge) return;
    if (selectedLanguage !== "python" && selectedLanguage !== "cpp" && selectedLanguage !== "java") {
      return;
    }
    if (selectedLanguage !== language) {
      setLanguage(selectedLanguage);
      setSelectedTopicSlug("");
      setSelectedSubtopicSlug("");
      setTopicSearch("");
      setTopicText("");
    }
  }, [selectedLanguage, pendingAssessmentPrefill, activeMcq, activeChallenge, language]);

  const loadCurriculumOptions = useCallback(async () => {
    setTopicsLoading(true);
    try {
      const data = await fetchCurriculumFilterOptions(apiBase);
      setCurriculumTopics(data.topics);
    } catch {
      // Non-blocking: custom topic text remains usable if filter options fail
    } finally {
      setTopicsLoading(false);
    }
  }, [apiBase]);

  const loadHistory = useCallback(async () => {
    setHistoryLoading(true);
    try {
      const list = await listAssessmentSessions(15, apiBase);
      setSessions(list.items);
    } catch {
      // Non-blocking: launcher remains usable even if history fails to load
    } finally {
      setHistoryLoading(false);
    }
  }, [apiBase]);

  useEffect(() => {
    void loadCurriculumOptions();
    void loadHistory();
  }, [loadCurriculumOptions, loadHistory]);

  const groupedTopics = useMemo(
    () => groupTopicsByStage(curriculumTopics, language, topicSearch),
    [curriculumTopics, language, topicSearch],
  );

  const matchedTopicCount = useMemo(
    () => countGroupedTopics(groupedTopics),
    [groupedTopics],
  );

  const trimmedSearch = topicSearch.trim();
  const inlineCustomLabel =
    trimmedSearch && matchedTopicCount === 0
      ? trimmedSearch
      : !selectedTopicSlug && topicText.trim()
        ? topicText.trim()
        : "";

  const selectedTopic = useMemo(
    () => curriculumTopics.find((t) => t.slug === selectedTopicSlug && t.language_slug === language) ?? null,
    [curriculumTopics, selectedTopicSlug, language],
  );

  // Fetch read-only adaptive difficulty recommendation when target changes
  useEffect(() => {
    let cancelled = false;
    const effectiveScope =
      scope === "language_grand"
        ? "language_grand"
        : selectedSubtopicSlug
          ? "subtopic"
          : "topic";
    const effectiveMode = scope === "language_grand" ? "mcq" : mode;
    void fetchRecommendedDifficulty(
      {
        language_slug: language,
        mode: effectiveMode,
        scope: effectiveScope,
        topic_slug: scope === "curriculum" && selectedTopicSlug ? selectedTopicSlug : null,
        subtopic_slug: scope === "curriculum" && selectedSubtopicSlug ? selectedSubtopicSlug : null,
      },
      apiBase,
    )
      .then((res) => {
        if (!cancelled) {
          setRecommendedDifficulty(res.recommended_difficulty);
          setRecommendedReason(res.reason);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setRecommendedDifficulty(defaultDifficulty);
          setRecommendedReason("");
        }
      });
    return () => {
      cancelled = true;
    };
  }, [apiBase, language, scope, selectedTopicSlug, selectedSubtopicSlug, mode, defaultDifficulty]);

  const handleLanguageChange = (nextLang: CodingLanguage) => {
    if (nextLang === language) return;
    setLanguage(nextLang);
    setWorkspaceLanguage(nextLang);
    setSelectedTopicSlug("");
    setSelectedSubtopicSlug("");
    setTopicSearch("");
    setTopicText("");
  };

  const handleScopeChange = (nextScope: LauncherScope) => {
    setScope(nextScope);
    if (nextScope === "language_grand") {
      setMode("mcq");
    }
    setActionError(null);
  };

  const canStart = canStartAssessmentLauncher({
    scope,
    language,
    selectedTopicSlug,
    topicText,
    isCreating: creating,
  });

  const handleStartAssessment = async () => {
    if (!canStart) return;
    setCreating(true);
    setActionError(null);
    try {
      if (scope === "language_grand") {
        const detail = await createAssessmentSession(
          {
            mode: "mcq",
            assessment_scope: "language_grand",
            language_slug: language,
            difficulty_mode: difficultyMode,
            question_count: grandCount,
            allow_ai_fallback: true,
          },
          apiBase,
        );
        setActiveMcq(detail);
        setActiveChallenge(null);
        setCurrentItemIndex(0);
        setSelectedOption(null);
        setPredictedOutput("");
        setPendingKey(null);
        setSessions((prev) => [detail.session, ...prev.filter((s) => s.id !== detail.session.id)]);
        return;
      }

      const trimmedCustom = topicText.trim();
      const useCurriculumSlug = selectedTopicSlug.trim().length > 0;
      const targetScope = selectedSubtopicSlug ? "subtopic" : "topic";

      if (mode === "mcq") {
        const detail = await createAssessmentSession(
          {
            mode: "mcq",
            assessment_scope: targetScope,
            topic_slug: useCurriculumSlug ? selectedTopicSlug : null,
            subtopic_slug: useCurriculumSlug && selectedSubtopicSlug ? selectedSubtopicSlug : null,
            topic_text: !useCurriculumSlug && trimmedCustom ? trimmedCustom : null,
            language_slug: language,
            difficulty_mode: difficultyMode,
            question_count: questionCount,
            allow_ai_fallback: true,
          },
          apiBase,
        );
        setActiveMcq(detail);
        setActiveChallenge(null);
        setCurrentItemIndex(0);
        setSelectedOption(null);
        setPredictedOutput("");
        setPendingKey(null);
        setSessions((prev) => [detail.session, ...prev.filter((s) => s.id !== detail.session.id)]);
      } else {
        const challenge = await createChallengeSession(
          {
            topic_slug: useCurriculumSlug ? selectedTopicSlug : null,
            subtopic_slug: useCurriculumSlug && selectedSubtopicSlug ? selectedSubtopicSlug : null,
            topic_text: !useCurriculumSlug && trimmedCustom ? trimmedCustom : null,
            language_slug: language,
            difficulty_mode: difficultyMode,
          },
          apiBase,
        );
        setActiveChallenge(challenge);
        setActiveMcq(null);
        setChallengeCode(challenge.starter_code);
        setChallengeResult(null);
        setSavedToLibrary(false);
      }
    } catch (err) {
      if (err instanceof ApiError) {
        setActionError(err.message);
      } else {
        setActionError(err instanceof Error ? err.message : "Unable to generate assessment.");
      }
    } finally {
      setCreating(false);
    }
  };

  const handleOpenPastSession = async (sessionId: string) => {
    setActionError(null);
    try {
      const detail = await fetchAssessmentSession(sessionId, apiBase);
      setActiveMcq(detail);
      setActiveChallenge(null);
      setCurrentItemIndex(getNextUnansweredItemIndex(detail.items));
      setSelectedOption(null);
      setPredictedOutput("");
      setPendingKey(null);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Unable to open session.");
    }
  };

  const currentItem = activeMcq?.items[currentItemIndex];

  const handleSubmitMcq = async () => {
    if (!activeMcq || !currentItem || submitting) return;
    if (!canSubmitAnswer(currentItem, selectedOption, predictedOutput)) return;

    const idempKey = pendingKey ?? generateAssessmentIdempotencyKey(activeMcq.session.id, currentItem.id);
    if (!pendingKey) setPendingKey(idempKey);

    setSubmitting(true);
    setActionError(null);
    try {
      const optionBased = isOptionBasedItem(currentItem) || currentItem.item_type === "mcq";
      const res = await submitAssessmentAnswer(
        activeMcq.session.id,
        currentItem.id,
        optionBased
          ? { idempotency_key: idempKey, selected_option_index: selectedOption }
          : { idempotency_key: idempKey, predicted_output: predictedOutput },
        apiBase,
      );
      setActiveMcq((prev) =>
        prev
          ? {
              session: res.session,
              items: prev.items.map((it) => (it.id === res.item.id ? res.item : it)),
              feedback: res.feedback,
            }
          : prev,
      );
      setSessions((prev) => prev.map((s) => (s.id === res.session.id ? res.session : s)));
      setPendingKey(null);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to submit answer.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleRunChallenge = useCallback(async () => {
    if (!activeChallenge || challengeSubmitting || !challengeCode.trim()) return;
    setChallengeSubmitting(true);
    setActionError(null);
    try {
      const idempKey = `chal-${activeChallenge.session_id.slice(0, 8)}-${Date.now()}`;
      const res = await submitChallengeSolution(
        activeChallenge.session_id,
        { idempotency_key: idempKey, code: challengeCode },
        apiBase,
      );
      setChallengeResult(res);
      setActiveChallenge((prev) =>
        prev
          ? {
              ...prev,
              status: res.session_status,
              sandbox_available: !res.sandbox_unavailable,
            }
          : prev,
      );
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to run challenge.");
    } finally {
      setChallengeSubmitting(false);
    }
  }, [activeChallenge, challengeSubmitting, challengeCode, apiBase]);

  const handleRetrySandbox = async () => {
    if (sandboxChecking) return;
    setSandboxChecking(true);
    try {
      const status = await checkCodingLabSandbox(apiBase);
      setActiveChallenge((prev) =>
        prev
          ? {
              ...prev,
              sandbox_available: status.available,
              sandbox_reason: status.reason,
              sandbox_message: status.message ?? status.reason,
            }
          : prev,
      );
    } catch {
      // Keep existing notice
    } finally {
      setSandboxChecking(false);
    }
  };

  const handleSaveChallengeToLibrary = async () => {
    if (!activeChallenge || savingToLibrary || !challengeCode.trim()) return;
    setSavingToLibrary(true);
    setActionError(null);
    try {
      await createCodeLibraryEntry(apiBase, {
        title: activeChallenge.title,
        description: `Practice challenge: ${activeChallenge.custom_topic_title ?? activeChallenge.title}`,
        language_slug: activeChallenge.language_slug,
        code: challengeCode,
        tags: ["challenge"],
      });
      setSavedToLibrary(true);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to save to Code Library.");
    } finally {
      setSavingToLibrary(false);
    }
  };

  const resetToLauncher = () => {
    setActiveMcq(null);
    setActiveChallenge(null);
    setChallengeResult(null);
    setActionError(null);
  };

  // --- ACTIVE PRACTICE CODING CHALLENGE (EMBEDDED IDE MORPH) ---
  if (activeChallenge) {
    const sandboxDown = !activeChallenge.sandbox_available || challengeResult?.sandbox_unavailable;
    const logicReview = challengeResult?.attempt.logic_review ?? null;
    const partialBanner = logicReview ? formatPartialLogicBanner(logicReview) : null;
    const partialTestBanner =
      challengeResult && !partialBanner
        ? formatPartialTestCreditBanner(challengeResult.attempt)
        : null;

    return (
      <div className="assessments-page assessments-page--ide">
        <div className="assessment-challenge-split">
          <section className="panel assessment-challenge-left" aria-label="Challenge Specification">
            <div className="assessment-runner-top">
              <div className="assessment-badges">
                <span className="badge">{formatLanguagePillLabel(activeChallenge.language_slug)}</span>
                <span className="badge badge--tier">
                  {formatDifficultyLabel(activeChallenge.difficulty_level as DifficultyLevel)}
                </span>
                {activeChallenge.subtopic_title && (
                  <span className="badge badge--subtopic">{activeChallenge.subtopic_title}</span>
                )}
                {!activeChallenge.subtopic_title && (activeChallenge.topic_title || activeChallenge.custom_topic_title) && (
                  <span className="badge">
                    {activeChallenge.topic_title ?? activeChallenge.custom_topic_title}
                  </span>
                )}
              </div>
              <button type="button" className="workspace-mini-btn" onClick={resetToLauncher}>
                Exit Challenge
              </button>
            </div>

            <h2>{activeChallenge.title}</h2>
            <p className="assessment-challenge-instructions">{activeChallenge.instructions}</p>

            {activeChallenge.constraints && (
              <div className="assessment-challenge-constraints">
                <strong>Constraints</strong>
                <p className="muted">{activeChallenge.constraints}</p>
              </div>
            )}

            <div className="assessment-visible-tests">
              <strong>Visible Test Cases</strong>
              {activeChallenge.visible_tests.map((tc, idx) => (
                <div key={tc.id} className="assessment-test-card">
                  <div className="muted">
                    Case {idx + 1}: {tc.description}
                  </div>
                  <div className="assessment-test-io">
                    <div>
                      <span className="muted">stdin</span>
                      <pre>{tc.stdin || "(empty)"}</pre>
                    </div>
                    <div>
                      <span className="muted">expected stdout</span>
                      <pre>{tc.expected_stdout}</pre>
                    </div>
                  </div>
                </div>
              ))}
            </div>

            {challengeResult && (
              <div
                className={`assessment-feedback-box ${getAssessmentOutcomeBadgeClass(
                  challengeResult.attempt.is_correct,
                )}`}
                role="status"
              >
                <div className="assessment-feedback-head">
                  <strong>
                    {challengeResult.attempt.status === "passed"
                      ? "All Tests Passed"
                      : challengeResult.attempt.status === "draft_unexecuted"
                        ? "Sandbox Unavailable"
                        : "Tests Failed"}
                  </strong>
                  <span className="muted">
                    Visible: {challengeResult.attempt.visible_passed}/{challengeResult.attempt.visible_total} ·
                    Hidden: {challengeResult.attempt.hidden_passed}/{challengeResult.attempt.hidden_total}
                  </span>
                </div>
                <p>{challengeResult.attempt.feedback_text}</p>

                {partialBanner && (
                  <div className="assessment-logic-review-callout" role="note" aria-label="Partial Logic Credit">
                    <div className="assessment-logic-review-head">
                      <strong>{partialBanner.title}</strong>
                      <span className="badge">{partialBanner.penaltyLabel}</span>
                    </div>
                    <p>{partialBanner.feedback}</p>
                    <p className="muted">{partialBanner.reminder}</p>
                  </div>
                )}

                {partialTestBanner && (
                  <div className="assessment-partial-test-callout" role="note" aria-label="Partial Test Credit">
                    <div className="assessment-partial-test-head">
                      <strong>{partialTestBanner.title}</strong>
                      <span className="badge">{partialTestBanner.badgeLabel}</span>
                    </div>
                    <p>{partialTestBanner.message}</p>
                  </div>
                )}

                {challengeResult.attempt.visible_results.map((vr, idx) => (
                  <div key={vr.test_id} className="assessment-test-result-row">
                    <span>
                      Case {idx + 1}: <strong>{vr.passed ? "PASS" : vr.status.toUpperCase()}</strong>
                    </span>
                    {!vr.passed && (
                      <pre className="assessment-test-stderr">
                        {vr.stderr || `Expected: ${vr.expected_stdout}\nActual: ${vr.actual_stdout}`}
                      </pre>
                    )}
                  </div>
                ))}
              </div>
            )}
          </section>

          <section className="panel assessment-challenge-right" aria-label="Challenge Editor">
            <div className="assessment-ide-toolbar">
              <div className="assessment-badges">
                <span className="badge">{formatLanguagePillLabel(activeChallenge.language_slug)}</span>
                <span className="muted">Ctrl+Enter to Run</span>
              </div>
              <div className="assessment-runner-actions">
                <button
                  type="button"
                  className="workspace-mini-btn"
                  disabled={savingToLibrary || !challengeCode.trim()}
                  onClick={() => void handleSaveChallengeToLibrary()}
                >
                  {savedToLibrary ? "Saved" : savingToLibrary ? "Saving..." : "Save to Library"}
                </button>
                <button
                  type="button"
                  className="workspace-primary-btn"
                  disabled={challengeSubmitting || !challengeCode.trim()}
                  onClick={() => void handleRunChallenge()}
                >
                  {challengeSubmitting ? "Running..." : "Run & Submit"}
                </button>
              </div>
            </div>

            {sandboxDown && (
              <div className="assessment-sandbox-banner" role="alert">
                <span>
                  {activeChallenge.sandbox_message ||
                    "Podman sandbox is stopped. Start Podman to execute and grade your solution."}
                </span>
                <button
                  type="button"
                  className="workspace-mini-btn"
                  disabled={sandboxChecking}
                  onClick={() => void handleRetrySandbox()}
                >
                  {sandboxChecking ? "Checking..." : "Retry Sandbox"}
                </button>
              </div>
            )}

            {actionError && (
              <StatusState
                variant="error"
                title="Challenge Notice"
                message={actionError}
                actionLabel="Dismiss"
                onAction={() => setActionError(null)}
              />
            )}

            <div className="assessment-ide-editor-wrap">
              <CodeMirrorEditor
                value={challengeCode}
                language={activeChallenge.language_slug}
                onChange={(next) => {
                  setChallengeCode(next);
                  setSavedToLibrary(false);
                }}
                onRunShortcut={() => void handleRunChallenge()}
                fullHeight
              />
            </div>
          </section>
        </div>
      </div>
    );
  }

  // --- ACTIVE MCQ QUIZ VIEW ---
  if (activeMcq && currentItem) {
    const subtype = getQuestionSubtype(currentItem);
    const optionBased = isOptionBasedItem(currentItem) || currentItem.item_type === "mcq";
    const topicLabel =
      activeMcq.session.custom_topic_title ?? activeMcq.session.topic_title ?? "Assessment";
    const itemDifficulty = currentItem.difficulty_level ?? activeMcq.session.difficulty_level;

    return (
      <div className="assessments-page">
        <section className="panel assessment-runner" aria-label="Active MCQ Quiz">
          <div className="assessment-runner-top">
            <div className="assessment-badges">
              <span className="badge">
                Question {currentItemIndex + 1} of {activeMcq.items.length}
              </span>
              <span className="badge">{topicLabel}</span>
              {currentItem.subtopic_title && (
                <span className="badge badge--subtopic">{currentItem.subtopic_title}</span>
              )}
              {activeMcq.session.language_slug && (
                <span className="badge">{formatLanguagePillLabel(activeMcq.session.language_slug)}</span>
              )}
              <span className="badge badge--tier">{formatDifficultyLabel(itemDifficulty)}</span>
              {subtype === "output_prediction" && <span className="badge">Code Output</span>}
            </div>
            <button type="button" className="workspace-mini-btn" onClick={resetToLauncher}>
              Exit
            </button>
          </div>

          <div className="assessment-step-pills" role="tablist" aria-label="Quiz Questions">
            {activeMcq.items.map((item, idx) => (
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
                onClick={() => {
                  setCurrentItemIndex(idx);
                  setSelectedOption(null);
                  setPredictedOutput("");
                  setPendingKey(null);
                  setActionError(null);
                }}
              >
                Q{idx + 1}
              </button>
            ))}
          </div>

          <div className="assessment-question-body">
            <div className="assessment-question-stem">
              <ChatMarkdown content={currentItem.prompt_text} />
            </div>

            {shouldRenderSeparateCodeSnippet(currentItem.prompt_text, currentItem.code_snippet) && (
              <div className="assessment-code-block-wrap">
                <ChatMarkdown
                  content={formatCodeSnippetAsMarkdown(
                    currentItem.code_snippet!,
                    currentItem.language_slug ?? activeMcq.session.language_slug,
                  )}
                />
              </div>
            )}

            {optionBased && currentItem.options && (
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

            {!optionBased && (
              <label className="assessment-output-label">
                <span>Your predicted output</span>
                <textarea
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

            {actionError && (
              <StatusState
                variant="error"
                title="Submission Error"
                message={actionError}
                actionLabel="Dismiss"
                onAction={() => setActionError(null)}
              />
            )}

            {!currentItem.answered && activeMcq.session.status === "in_progress" && (
              <div className="assessment-submit-row">
                <button
                  type="button"
                  className="workspace-primary-btn"
                  disabled={!canSubmitAnswer(currentItem, selectedOption, predictedOutput) || submitting}
                  onClick={() => void handleSubmitMcq()}
                >
                  {submitting ? "Grading..." : "Submit Answer"}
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
                  {currentItemIndex + 1 < activeMcq.items.length && (
                    <button
                      type="button"
                      className="workspace-mini-btn"
                      onClick={() => {
                        setCurrentItemIndex(currentItemIndex + 1);
                        setSelectedOption(null);
                        setPredictedOutput("");
                        setPendingKey(null);
                      }}
                    >
                      Next Question
                    </button>
                  )}
                </div>
                <p>{currentItem.explanation_text}</p>
              </div>
            )}
          </div>

          {activeMcq.session.status === "completed" && (
            <section className="assessment-completion-card" aria-label="Quiz Summary">
              <h3>Quiz Complete — {formatAssessmentScore(activeMcq.session)}</h3>
              {activeMcq.feedback && <p>{activeMcq.feedback.summary_text}</p>}
              <button type="button" className="workspace-primary-btn" onClick={resetToLauncher}>
                New Assessment
              </button>
            </section>
          )}
        </section>
      </div>
    );
  }

  // --- CURRICULUM-MAPPED & GRAND QUIZ LAUNCHER VIEW ---
  return (
    <div className="assessments-page">
      <section className="panel assessment-launcher-card" aria-label="Assessment Launcher">
        <h2>New Assessment</h2>

        {/* 1. Language */}
        <div className="assessment-field">
          <span>Language</span>
          <div className="assessment-segmented" role="group" aria-label="Programming Language">
            {LANGUAGES.map((lang) => (
              <button
                key={lang}
                type="button"
                className={`assessment-seg-btn ${language === lang ? "active" : ""}`}
                aria-pressed={language === lang}
                disabled={creating}
                onClick={() => handleLanguageChange(lang)}
              >
                {formatLanguageFullLabel(lang)}
              </button>
            ))}
          </div>
        </div>

        {/* 2. Scope */}
        <div className="assessment-field">
          <span>Scope</span>
          <div className="assessment-segmented" role="group" aria-label="Assessment Scope">
            <button
              type="button"
              className={`assessment-seg-btn ${scope === "curriculum" ? "active" : ""}`}
              aria-pressed={scope === "curriculum"}
              disabled={creating}
              onClick={() => handleScopeChange("curriculum")}
            >
              Topic / Subtopic
            </button>
            <button
              type="button"
              className={`assessment-seg-btn ${scope === "language_grand" ? "active" : ""}`}
              aria-pressed={scope === "language_grand"}
              disabled={creating}
              onClick={() => handleScopeChange("language_grand")}
            >
              Grand Language Quiz
            </button>
          </div>
        </div>

        {scope === "curriculum" ? (
          <div className="assessment-curriculum-picker">
            <div className="assessment-field">
              <div className="assessment-topic-head">
                <label htmlFor="assessment-topic-search">Topic</label>
                {trimmedSearch.length > 0 && (
                  <span className="muted assessment-match-count">
                    {matchedTopicCount} {matchedTopicCount === 1 ? "match" : "matches"}
                  </span>
                )}
              </div>
              <input
                id="assessment-topic-search"
                type="text"
                value={topicSearch}
                onChange={(e) => {
                  const val = e.target.value;
                  setTopicSearch(val);
                  if (!val.trim() && !selectedTopicSlug) {
                    setTopicText("");
                  }
                }}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && trimmedSearch && matchedTopicCount === 0) {
                    setSelectedTopicSlug("");
                    setSelectedSubtopicSlug("");
                    setTopicText(trimmedSearch);
                  }
                }}
                placeholder="Search curriculum topics or type a custom topic..."
                disabled={creating || topicsLoading}
              />
              <select
                id="assessment-topic-select"
                aria-label="Curriculum Topic"
                value={
                  selectedTopicSlug ||
                  (topicText.trim() ? buildCustomTopicOptionValue(topicText.trim()) : "")
                }
                disabled={creating || topicsLoading}
                onChange={(e) => {
                  const nextVal = e.target.value;
                  if (isCustomTopicOptionValue(nextVal)) {
                    setSelectedTopicSlug("");
                    setSelectedSubtopicSlug("");
                    setTopicText(extractCustomTopicFromValue(nextVal));
                  } else {
                    setSelectedTopicSlug(nextVal);
                    setSelectedSubtopicSlug("");
                    if (nextVal) setTopicText("");
                  }
                }}
              >
                <option value="">
                  {topicsLoading ? "Loading curriculum topics..." : "-- Select a curriculum topic --"}
                </option>
                {groupedTopics.map((group) => (
                  <optgroup key={group.stage} label={group.label}>
                    {group.topics.map((t) => (
                      <option key={t.slug} value={t.slug}>
                        {t.title}
                      </option>
                    ))}
                  </optgroup>
                ))}
                {inlineCustomLabel && (
                  <option value={buildCustomTopicOptionValue(inlineCustomLabel)}>
                    {formatCustomTopicOptionLabel(inlineCustomLabel)}
                  </option>
                )}
              </select>
            </div>

            {selectedTopic && selectedTopic.subtopics.length > 0 && (
              <div className="assessment-field">
                <label htmlFor="assessment-subtopic-select">Subtopic (Optional)</label>
                <select
                  id="assessment-subtopic-select"
                  value={selectedSubtopicSlug}
                  disabled={creating}
                  onChange={(e) => setSelectedSubtopicSlug(e.target.value)}
                >
                  <option value="">Entire Topic (all subtopics)</option>
                  {selectedTopic.subtopics.map((s) => (
                    <option key={s.slug} value={s.slug}>
                      {s.title}
                    </option>
                  ))}
                </select>
              </div>
            )}
          </div>
        ) : (
          <div className="assessment-field">
            <span>Grand Quiz Length</span>
            <div className="assessment-mode-meta">
              <div
                className="assessment-segmented assessment-segmented--compact"
                role="group"
                aria-label="Grand Quiz Question Count"
              >
                {GRAND_QUIZ_LENGTH_OPTIONS.map((cnt) => (
                  <button
                    key={cnt}
                    type="button"
                    className={`assessment-seg-btn ${grandCount === cnt ? "active" : ""}`}
                    aria-pressed={grandCount === cnt}
                    disabled={creating}
                    onClick={() => setGrandCount(cnt)}
                  >
                    {cnt} Questions
                  </button>
                ))}
              </div>
              <span className="muted">MCQ + ~30% Output Prediction across all stages</span>
            </div>
          </div>
        )}

        {/* 3. Mode */}
        <div className="assessment-field">
          <span>Mode</span>
          <div className="assessment-segmented" role="group" aria-label="Assessment Mode">
            <button
              type="button"
              className={`assessment-seg-btn ${mode === "mcq" ? "active" : ""}`}
              aria-pressed={mode === "mcq"}
              disabled={creating}
              onClick={() => setMode("mcq")}
            >
              MCQ Quiz
            </button>
            {scope === "curriculum" && (
              <button
                type="button"
                className={`assessment-seg-btn ${mode === "practical" ? "active" : ""}`}
                aria-pressed={mode === "practical"}
                disabled={creating}
                onClick={() => setMode("practical")}
              >
                Practice Coding Challenge
              </button>
            )}
          </div>

          {scope === "curriculum" && mode === "mcq" && (
            <div className="assessment-mode-meta">
              <div
                className="assessment-segmented assessment-segmented--compact"
                role="group"
                aria-label="Question Count"
              >
                {([5, 10] as const).map((cnt) => (
                  <button
                    key={cnt}
                    type="button"
                    className={`assessment-seg-btn ${questionCount === cnt ? "active" : ""}`}
                    aria-pressed={questionCount === cnt}
                    disabled={creating}
                    onClick={() => setQuestionCount(cnt)}
                  >
                    {cnt} Questions
                  </button>
                ))}
              </div>
              <span className="muted">Includes ~30% code output questions</span>
            </div>
          )}
        </div>

        {/* 4. Difficulty */}
        <div className="assessment-field">
          <div className="assessment-difficulty-head">
            <span>Difficulty</span>
            <span className="badge badge--tier" title={recommendedReason || undefined}>
              {formatAdaptiveTierBadge(recommendedDifficulty)}
            </span>
          </div>
          <div className="assessment-segmented" role="group" aria-label="Assessment Difficulty">
            {DIFFICULTY_OPTIONS.map((opt) => (
              <button
                key={opt.value}
                type="button"
                className={`assessment-seg-btn ${difficultyMode === opt.value ? "active" : ""}`}
                aria-pressed={difficultyMode === opt.value}
                disabled={creating}
                onClick={() => setDifficultyMode(opt.value)}
              >
                {opt.label}
              </button>
            ))}
          </div>
        </div>

        {actionError && (
          <StatusState
            variant="error"
            title="Unable to Start Assessment"
            message={actionError}
            actionLabel="Dismiss"
            onAction={() => setActionError(null)}
          />
        )}

        <div className="assessment-start-row">
          <button
            type="button"
            className="workspace-primary-btn"
            disabled={!canStart}
            onClick={() => void handleStartAssessment()}
          >
            {creating
              ? scope === "language_grand"
                ? "Generating Grand Quiz..."
                : mode === "mcq"
                  ? "Generating Quiz..."
                  : "Generating Challenge..."
              : scope === "language_grand"
                ? "Start Grand Language Quiz"
                : "Start Assessment"}
          </button>
          {creating && (
            <div className="ai-wait-card" role="status">
              <BrandLogo size="md" animated />
              <div className="ai-wait-card-text">
                <strong>
                  {scope === "language_grand"
                    ? "Generating verified Grand Quiz..."
                    : mode === "mcq"
                      ? "Generating verified quiz questions..."
                      : "Building your coding challenge..."}
                </strong>
                <span>{ASSESSMENT_GENERATING_NOTE}</span>
              </div>
            </div>
          )}
        </div>
      </section>

      {!historyLoading && sessions.length > 0 && (
        <div className="assessment-past-results">
          <button
            type="button"
            className="workspace-mini-btn assessment-past-toggle"
            aria-expanded={showPastResults}
            onClick={() => setShowPastResults((prev) => !prev)}
          >
            {formatPastResultsToggleLabel(sessions.length, showPastResults)}
          </button>

          {showPastResults && (
            <section className="panel assessment-history-panel" aria-label="Past Results">
              <ul className="assessment-session-list">
                {sessions.map((s) => (
                  <li key={s.id} className="assessment-session-row">
                    <div>
                      <strong>
                        {s.custom_topic_title ??
                          (s.subtopic_title ? `${s.topic_title ?? "Topic"} — ${s.subtopic_title}` : s.topic_title) ??
                          "Topic Assessment"}
                      </strong>
                      <p className="muted">
                        {formatAssessmentModeLabel(s.assessment_mode)}
                        {s.language_slug ? ` · ${formatLanguagePillLabel(s.language_slug)}` : ""} ·{" "}
                        {formatDifficultyLabel(s.difficulty_level)} · {s.status} · {formatAssessmentScore(s)}
                      </p>
                    </div>
                    <button
                      type="button"
                      className="workspace-mini-btn"
                      onClick={() => void handleOpenPastSession(s.id)}
                    >
                      {s.status === "in_progress" ? "Resume" : "Review"}
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>
      )}
    </div>
  );
}
