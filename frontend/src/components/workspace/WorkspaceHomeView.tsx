import { useCallback, useEffect, useRef, useState } from "react";
import type {
  PersonalizedRevisionQueueResponse,
  RecommendationListResponse,
  StudentProfile,
} from "../../api/client.ts";
import type { BackendState } from "../../healthState.ts";
import {
  formatPersonalizedFocusMode,
  formatPersonalizedLanguageScope,
  formatPersonalizedTierLabel,
} from "../../revisionHelpers.ts";
import {
  formatEvidenceSummaryText,
  formatNullableCount,
  formatRecommendationCategory,
  formatRecommendationPriority,
  getBackendUnavailableReason,
  loadingFocusSection,
  loadTodayRecommendations,
  loadTodayRevisionQueue,
  resolveRecommendationNavigation,
  resolveRevisionNavigation,
  TODAY_FOCUS_RECOMMENDATION_LIMIT,
  unavailableFocusSection,
  type TodayFocusNavigationTarget,
  type TodayFocusSectionState,
} from "../../todayFocus.ts";
import { useWorkspace } from "../../workspaceContext.tsx";
import { StatusState } from "../StatusState.tsx";

interface WorkspaceHomeViewProps {
  apiBase: string;
  backend: BackendState;
  student: StudentProfile | null;
  onRetryBackend?: () => void;
}

export function WorkspaceHomeView({
  apiBase,
  backend,
  student,
  onRetryBackend,
}: WorkspaceHomeViewProps) {
  const {
    selectedLanguage,
    aiStatus,
    navigate,
    setLanguage,
    setTopicSlug,
    setConceptSlug,
    setCodingLanguage,
    setCodingDrawerOpen,
    openRightPanelTab,
  } = useWorkspace();

  const [recsState, setRecsState] = useState<TodayFocusSectionState<RecommendationListResponse>>(
    () => loadingFocusSection(),
  );
  const [revState, setRevState] = useState<
    TodayFocusSectionState<PersonalizedRevisionQueueResponse>
  >(() => loadingFocusSection());

  const recRequestIdRef = useRef(0);
  const revRequestIdRef = useRef(0);

  const backendUnavailableReason = getBackendUnavailableReason(backend);

  const fetchRecs = useCallback(async () => {
    const reqId = ++recRequestIdRef.current;
    if (backendUnavailableReason) {
      setRecsState(unavailableFocusSection(backendUnavailableReason));
      return;
    }
    setRecsState(loadingFocusSection());
    const next = await loadTodayRecommendations(apiBase);
    if (recRequestIdRef.current === reqId) {
      setRecsState(next);
    }
  }, [apiBase, backendUnavailableReason]);

  const fetchRevision = useCallback(async () => {
    const reqId = ++revRequestIdRef.current;
    if (backendUnavailableReason) {
      setRevState(unavailableFocusSection(backendUnavailableReason));
      return;
    }
    setRevState(loadingFocusSection());
    const next = await loadTodayRevisionQueue(apiBase, selectedLanguage);
    if (revRequestIdRef.current === reqId) {
      setRevState(next);
    }
  }, [apiBase, backendUnavailableReason, selectedLanguage]);

  useEffect(() => {
    if (backend.kind === "loading") {
      setRecsState(loadingFocusSection());
      setRevState(loadingFocusSection());
      return;
    }
    void fetchRecs();
  }, [backend.kind, fetchRecs]);

  useEffect(() => {
    if (backend.kind === "loading") {
      setRevState(loadingFocusSection());
      return;
    }
    void fetchRevision();
  }, [backend.kind, fetchRevision]);

  const executeTarget = (target: TodayFocusNavigationTarget) => {
    if (target.language) {
      setLanguage(target.language);
    }
    if (target.topicSlug !== undefined) {
      setTopicSlug(target.topicSlug);
    }
    if (target.conceptSlug !== undefined) {
      setConceptSlug(target.conceptSlug);
    }
    if (target.kind === "coding-drawer") {
      if (target.codingLanguage) {
        setCodingLanguage(target.codingLanguage);
      }
      setCodingDrawerOpen(true);
      return;
    }
    if (target.kind === "right-tab" && target.rightTab) {
      openRightPanelTab(target.rightTab);
      return;
    }
    if (target.path) {
      navigate(target.path);
    }
  };

  const languageLabel =
    selectedLanguage === "python"
      ? "Python 3.12"
      : selectedLanguage === "cpp"
        ? "C++20"
        : "Language-Neutral";

  const showAiOfflineNote = aiStatus.kind === "unavailable" || aiStatus.kind === "error";
  const visibleRecommendations = recsState.data?.items.slice(0, TODAY_FOCUS_RECOMMENDATION_LIMIT) ?? [];
  const totalRecommendations = recsState.data?.items.length ?? 0;
  const visibleRevisionItems = revState.data?.items ?? [];

  return (
    <section className="workspace-home" aria-label="Today's Focus">
      <div className="panel workspace-home-hero">
        <div className="today-focus-hero-top">
          <div>
            <h2>Today&apos;s Focus</h2>
            <p className="muted today-focus-subtitle">
              {student ? `Welcome back, ${student.display_name}. ` : ""}
              Active language scope: <strong>{languageLabel}</strong>. Personalized next steps and
              due revision items below are computed deterministically from your local learning
              record.
            </p>
          </div>
          <div className="today-focus-hero-actions">
            <button
              type="button"
              className="workspace-mini-btn"
              onClick={() => {
                void fetchRecs();
                void fetchRevision();
              }}
              disabled={
                backend.kind === "loading" ||
                (recsState.status === "loading" && revState.status === "loading")
              }
            >
              Refresh Focus
            </button>
          </div>
        </div>

        {showAiOfflineNote && (
          <div className="today-focus-ai-note" role="note">
            Local AI is currently unavailable. Deterministic recommendations, personalized revision
            queues, and curriculum modules remain fully usable.
          </div>
        )}

        <nav className="today-focus-quick-bar" aria-label="Workspace Quick Actions">
          <button type="button" className="workspace-primary-btn" onClick={() => navigate("/tutor")}>
            AI Tutor
          </button>
          <button type="button" className="workspace-mini-btn" onClick={() => navigate("/topics")}>
            Learning Topics
          </button>
          <button
            type="button"
            className="workspace-mini-btn"
            onClick={() => setCodingDrawerOpen(true)}
          >
            Open Coding Drawer
          </button>
          <button
            type="button"
            className="workspace-mini-btn"
            onClick={() => openRightPanelTab("profile")}
          >
            Profile Panel
          </button>
          <button
            type="button"
            className="workspace-mini-btn"
            onClick={() => openRightPanelTab("hints")}
          >
            Hints Panel
          </button>
          <button
            type="button"
            className="workspace-mini-btn"
            onClick={() => navigate("/cross-language")}
          >
            Cross-Language
          </button>
          <button type="button" className="workspace-mini-btn" onClick={() => navigate("/profile")}>
            Learning Profile
          </button>
          <button
            type="button"
            className="workspace-mini-btn"
            onClick={() => navigate("/analytics")}
          >
            Analytics
          </button>
        </nav>
      </div>

      <div className="today-focus-columns">
        {/* Personalized Recommendations */}
        <section className="panel today-focus-section" aria-labelledby="today-recs-heading">
          <div className="today-focus-section-header">
            <div>
              <h3 id="today-recs-heading">Recommended Next Steps</h3>
              <p className="muted today-focus-meta">
                {recsState.status === "ready" && recsState.data
                  ? `Showing ${visibleRecommendations.length} of ${formatNullableCount(totalRecommendations, "active recommendation", "active recommendations")} (${recsState.data.rule_version})`
                  : "Server-computed next steps respecting prerequisite gates and lifecycle decisions."}
              </p>
            </div>
            <button
              type="button"
              className="workspace-mini-btn"
              onClick={() => navigate("/recommendations")}
            >
              All Recommendations
            </button>
          </div>

          {recsState.status === "loading" && (
            <div className="today-focus-loading" role="status" aria-live="polite">
              <div className="today-focus-skeleton" aria-hidden="true" />
              <div className="today-focus-skeleton" aria-hidden="true" />
              <span className="muted">Loading personalized recommendations...</span>
            </div>
          )}

          {recsState.status === "unavailable" && (
            <StatusState
              variant="offline"
              title="Recommendations Unavailable"
              message={recsState.errorMessage ?? "Local backend is currently unavailable."}
              actionLabel="Retry"
              onAction={() => {
                if (backend.kind === "offline" && onRetryBackend) {
                  onRetryBackend();
                } else {
                  void fetchRecs();
                }
              }}
            />
          )}

          {recsState.status === "error" && (
            <StatusState
              variant="error"
              title="Could Not Load Recommendations"
              message={recsState.errorMessage ?? "Unable to fetch recommendations."}
              actionLabel="Retry"
              onAction={() => void fetchRecs()}
            />
          )}

          {recsState.status === "empty" && (
            <StatusState
              variant="empty"
              title="No Active Recommendations"
              message="There are no active recommendations right now. Explore curriculum topics or refresh recommendations from the full module."
              actionLabel="Browse Learning Topics"
              onAction={() => navigate("/topics")}
            />
          )}

          {recsState.status === "ready" && (
            <ul className="today-focus-list">
              {visibleRecommendations.map((item) => {
                const target = resolveRecommendationNavigation(item);
                return (
                  <li key={item.id} className="today-focus-item">
                    <div className="today-focus-item-badges">
                      <span className="badge">{formatRecommendationCategory(item.category)}</span>
                      <span className="badge">
                        {formatRecommendationPriority(item.priority_score)}
                      </span>
                      {item.language_slug && (
                        <span className="badge">
                          {item.language_slug === "python"
                            ? "Python 3.12"
                            : item.language_slug === "cpp"
                              ? "C++20"
                              : item.language_slug}
                        </span>
                      )}
                      <span className="badge">{item.recommended_difficulty}</span>
                    </div>

                    <div className="today-focus-item-title">
                      <strong>{item.target_slug}</strong>{" "}
                      <span className="muted">({item.target_type})</span>
                    </div>

                    <p className="today-focus-item-reason">{item.reason_summary}</p>

                    <div className="today-focus-item-footer">
                      <span className="muted today-focus-evidence">
                        {formatNullableCount(
                          Array.isArray(item.evidence_refs) ? item.evidence_refs.length : null,
                          "evidence ref",
                          "evidence refs",
                          "Evidence unavailable",
                        )}
                      </span>
                      <div className="today-focus-item-actions">
                        <button
                          type="button"
                          className="workspace-primary-btn"
                          onClick={() => executeTarget(target)}
                        >
                          {target.label}
                        </button>
                      </div>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </section>

        {/* Personalized Revision Queue */}
        <section className="panel today-focus-section" aria-labelledby="today-revision-heading">
          <div className="today-focus-section-header">
            <div>
              <h3 id="today-revision-heading">Personalized Revision Queue</h3>
              <p className="muted today-focus-meta">
                {revState.status === "ready" && revState.data
                  ? `${formatNullableCount(visibleRevisionItems.length, "item", "items")} due · ${formatNullableCount(revState.data.suppressed_count, "item", "items")} in cooldown${revState.data.is_cold_start ? " · Cold-start baseline" : ""}`
                  : `Due revision targets for ${languageLabel}.`}
              </p>
            </div>
            <button
              type="button"
              className="workspace-mini-btn"
              onClick={() => navigate("/revision")}
            >
              Open Full Revision
            </button>
          </div>

          {revState.status === "loading" && (
            <div className="today-focus-loading" role="status" aria-live="polite">
              <div className="today-focus-skeleton" aria-hidden="true" />
              <div className="today-focus-skeleton" aria-hidden="true" />
              <span className="muted">Loading personalized revision queue...</span>
            </div>
          )}

          {revState.status === "unavailable" && (
            <StatusState
              variant="offline"
              title="Revision Queue Unavailable"
              message={revState.errorMessage ?? "Local backend is currently unavailable."}
              actionLabel="Retry"
              onAction={() => {
                if (backend.kind === "offline" && onRetryBackend) {
                  onRetryBackend();
                } else {
                  void fetchRevision();
                }
              }}
            />
          )}

          {revState.status === "error" && (
            <StatusState
              variant="error"
              title="Could Not Load Revision Queue"
              message={revState.errorMessage ?? "Unable to fetch personalized revision items."}
              actionLabel="Retry"
              onAction={() => void fetchRevision()}
            />
          )}

          {revState.status === "empty" && (
            <StatusState
              variant="empty"
              title="No Revision Items Due"
              message={
                revState.data && revState.data.suppressed_count > 0
                  ? `${formatNullableCount(revState.data.suppressed_count, "item is", "items are")} currently in cooldown or deferred. You can still browse the full revision catalog.`
                  : "No personalized revision items are currently queued for this language scope."
              }
              actionLabel="Browse Quick Revision"
              onAction={() => navigate("/revision")}
            />
          )}

          {revState.status === "ready" && (
            <ul className="today-focus-list">
              {visibleRevisionItems.map((item) => {
                const target = resolveRevisionNavigation(item);
                return (
                  <li
                    key={`${item.target_type}:${item.target_id}:${item.language_scope}`}
                    className="today-focus-item"
                  >
                    <div className="today-focus-item-badges">
                      <span className="badge">{formatPersonalizedTierLabel(item.priority_tier)}</span>
                      <span className="badge">
                        {formatPersonalizedLanguageScope(item.language_scope)}
                      </span>
                      <span className="badge">{formatPersonalizedFocusMode(item.focus_mode)}</span>
                    </div>

                    <div className="today-focus-item-title">
                      <strong>{item.title}</strong>{" "}
                      <span className="muted">({item.target_type})</span>
                    </div>

                    <p className="today-focus-item-reason">{item.reason_summary}</p>

                    {item.prerequisite_hint && (
                      <p className="today-focus-prereq-hint">
                        <strong>Prerequisite note:</strong> {item.prerequisite_hint}
                      </p>
                    )}

                    <div className="today-focus-item-footer">
                      <span className="muted today-focus-evidence">
                        {formatEvidenceSummaryText(item.evidence_summary)}
                      </span>
                      <div className="today-focus-item-actions">
                        <button
                          type="button"
                          className="workspace-primary-btn"
                          onClick={() => executeTarget(target)}
                        >
                          {target.label}
                        </button>
                        <button
                          type="button"
                          className="workspace-mini-btn"
                          onClick={() => navigate("/revision")}
                        >
                          Full Sheet
                        </button>
                      </div>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </section>
      </div>
    </section>
  );
}
