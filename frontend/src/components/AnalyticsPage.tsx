import { useCallback, useEffect, useState } from "react";
import {
  fetchCurriculumRoadmap,
  fetchLanguageRoadmap,
  fetchLearningAnalyticsOverview,
  type CurriculumRoadmapOverviewResponse,
  type LanguageRoadmapResponse,
  type LearningAnalyticsResponse,
  type RoadmapLanguageSlug,
} from "../api/client.ts";
import {
  buildGrandQuizHandoff,
  buildSubtopicCodeHandoff,
  buildSubtopicQuizHandoff,
  buildSubtopicStudyHandoff,
  buildTopicPercentMap,
  computeOverallSubtopicTotals,
  countStartedSubtopics,
  formatRecurringPatternLabel,
  formatRoadmapStageTitle,
  formatSubtopicTierIndicators,
  formatTheorySourceTag,
  getLanguageAccentColor,
  getSubtopicRingColor,
  isPrerequisiteTopicMet,
  toggleTopicExpansion,
  type AnalyticsViewTab,
} from "../analyticsHelpers.ts";
import { useWorkspace } from "../workspaceContext.tsx";
import { CircularProgressRing } from "./CircularProgressRing.tsx";
import { StatusState } from "./StatusState.tsx";

interface AnalyticsPageProps {
  apiBase: string;
}

const TAB_OPTIONS: Array<{ value: AnalyticsViewTab; label: string }> = [
  { value: "overview", label: "Overview" },
  { value: "python", label: "Python" },
  { value: "cpp", label: "C++" },
  { value: "java", label: "Java" },
];

function formatDifficultyWord(tier: string): string {
  return tier.charAt(0).toUpperCase() + tier.slice(1);
}

export function AnalyticsPage({ apiBase }: AnalyticsPageProps) {
  const { openAssessmentPrefill, openTutorWithTopic } = useWorkspace();

  const [activeTab, setActiveTab] = useState<AnalyticsViewTab>("overview");
  const [overview, setOverview] = useState<CurriculumRoadmapOverviewResponse | null>(null);
  const [analyticsData, setAnalyticsData] = useState<LearningAnalyticsResponse | null>(null);
  const [languageRoadmaps, setLanguageRoadmaps] = useState<
    Partial<Record<RoadmapLanguageSlug, LanguageRoadmapResponse>>
  >({});
  const [expandedTopics, setExpandedTopics] = useState<Record<string, boolean>>({});
  const [loading, setLoading] = useState<boolean>(true);
  const [langLoading, setLangLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const loadOverview = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [roadmapRes, analyticsRes] = await Promise.all([
        fetchCurriculumRoadmap(apiBase),
        fetchLearningAnalyticsOverview(apiBase, { window: "30d" }),
      ]);
      setOverview(roadmapRes);
      setAnalyticsData(analyticsRes);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Profile & Analytics.");
    } finally {
      setLoading(false);
    }
  }, [apiBase]);

  const loadLanguage = useCallback(
    async (slug: RoadmapLanguageSlug) => {
      setLangLoading(true);
      setError(null);
      try {
        const res = await fetchLanguageRoadmap(apiBase, slug);
        setLanguageRoadmaps((prev) => ({ ...prev, [slug]: res }));
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load language roadmap.");
      } finally {
        setLangLoading(false);
      }
    },
    [apiBase],
  );

  useEffect(() => {
    void loadOverview();
  }, [loadOverview]);

  useEffect(() => {
    if (activeTab !== "overview" && !languageRoadmaps[activeTab]) {
      void loadLanguage(activeTab);
    }
  }, [activeTab, languageRoadmaps, loadLanguage]);

  const handleRefresh = () => {
    if (activeTab === "overview") {
      setLanguageRoadmaps({});
      void loadOverview();
    } else {
      void Promise.all([loadOverview(), loadLanguage(activeTab)]);
    }
  };

  const handleSelectLanguageTab = (slug: RoadmapLanguageSlug, expandTopicSlug?: string) => {
    if (expandTopicSlug) {
      setExpandedTopics((prev) => ({ ...prev, [expandTopicSlug]: true }));
    }
    setActiveTab(slug);
  };

  const activeLanguageRoadmap = activeTab !== "overview" ? languageRoadmaps[activeTab] ?? null : null;
  const subtopicTotals = overview ? computeOverallSubtopicTotals(overview) : { mastered: 0, total: 0, started: 0 };
  const topicPercentMap = activeLanguageRoadmap ? buildTopicPercentMap(activeLanguageRoadmap) : new Map<string, number>();

  return (
    <section className="analytics-page" aria-label="Profile & Analytics">
      <header className="analytics-topbar">
        <h1 className="workspace-page-title">Profile &amp; Analytics</h1>

        <div className="analytics-filters">
          <div className="code-library-pills" role="tablist" aria-label="Mastery view">
            {TAB_OPTIONS.map((opt) => {
              const active = activeTab === opt.value;
              return (
                <button
                  key={opt.value}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  className={`code-library-pill${active ? " is-active" : ""}`}
                  onClick={() => setActiveTab(opt.value)}
                >
                  {opt.label}
                </button>
              );
            })}
          </div>

          <button
            type="button"
            className="workspace-mini-btn"
            onClick={handleRefresh}
            disabled={loading || langLoading}
          >
            {loading || langLoading ? "Refreshing..." : "Refresh"}
          </button>
        </div>
      </header>

      {error ? (
        <StatusState
          variant="error"
          title="Could not load Profile & Analytics"
          message={error}
          actionLabel="Retry"
          onAction={handleRefresh}
        />
      ) : activeTab === "overview" ? (
        loading && !overview ? (
          <StatusState
            variant="loading"
            title="Loading Profile & Analytics"
            message="Fetching curriculum mastery rings and recent learning activity..."
          />
        ) : overview ? (
          <>
            <section className="panel analytics-hero-card" aria-label="Overall Programming Mastery">
              <div className="analytics-hero-copy">
                <h2 className="analytics-hero-title">Overall Programming Mastery</h2>
                <p className="muted analytics-hero-subtitle">
                  {subtopicTotals.mastered} of {subtopicTotals.total} subtopics mastered across Python, C++, and Java
                </p>
                <div className="analytics-hero-breakdown">
                  <span className="analytics-chip">
                    Theory avg: <strong>{overview.theory_avg}%</strong> / 30%
                  </span>
                  <span className="analytics-chip">
                    Assessment avg: <strong>{overview.assessment_avg}%</strong> / 70%
                  </span>
                </div>
              </div>
              <div className="analytics-hero-ring">
                <CircularProgressRing
                  percent={overview.overall_mastery_percent}
                  size={60}
                  strokeWidth={6}
                  color={getLanguageAccentColor("overall")}
                  ariaLabel={`Overall programming mastery ${overview.overall_mastery_percent}%`}
                />
              </div>
            </section>

            <section className="analytics-lang-cards-grid" aria-label="Languages">
              {overview.languages.map((lang) => {
                const startedSubs = Math.min(
                  lang.subtopics_total,
                  lang.subtopics_mastered + lang.subtopics_in_progress,
                );
                return (
                  <button
                    key={lang.language_slug}
                    type="button"
                    className="panel analytics-lang-ring-card"
                    onClick={() => handleSelectLanguageTab(lang.language_slug)}
                  >
                    <div className="analytics-lang-ring-copy">
                      <strong className="analytics-lang-ring-title">{lang.language_name}</strong>
                      <span className="muted analytics-lang-ring-meta">
                        {startedSubs}/{lang.subtopics_total} subtopics started
                      </span>
                      <span className="muted analytics-lang-ring-meta">
                        Theory {lang.theory_avg}% · Assessment {lang.assessment_avg}%
                      </span>
                    </div>
                    <CircularProgressRing
                      percent={lang.mastery_percent}
                      size={44}
                      color={getLanguageAccentColor(lang.language_slug)}
                      ariaLabel={`${lang.language_name} mastery ${lang.mastery_percent}%`}
                    />
                  </button>
                );
              })}
            </section>

            {overview.in_progress_topics.length > 0 && (
              <section className="panel" aria-label="In-Progress Topics">
                <h2 className="analytics-section-title">In-Progress Topics</h2>
                <div className="analytics-inprogress-grid">
                  {overview.in_progress_topics.map((item) => (
                    <button
                      key={`${item.language_slug}:${item.topic_slug}`}
                      type="button"
                      className="analytics-inprogress-card"
                      onClick={() => handleSelectLanguageTab(item.language_slug, item.topic_slug)}
                    >
                      <div className="analytics-inprogress-copy">
                        <div className="analytics-inprogress-badges">
                          <span className="badge">{item.language_slug.toUpperCase()}</span>
                          <span className="muted analytics-inprogress-stage">
                            {formatRoadmapStageTitle(item.stage)}
                          </span>
                        </div>
                        <strong>{item.topic_title}</strong>
                        <span className="muted analytics-inprogress-next">
                          Next Quiz: {formatDifficultyWord(item.next_mcq_difficulty)}
                        </span>
                      </div>
                      <CircularProgressRing
                        percent={item.topic_percent}
                        size={32}
                        color={getLanguageAccentColor(item.language_slug)}
                        ariaLabel={`${item.topic_title} ${item.topic_percent}%`}
                      />
                    </button>
                  ))}
                </div>
              </section>
            )}

            <div className="analytics-detail-grid">
              <section className="panel" aria-label="Theory vs Practice Summary">
                <h2 className="analytics-section-title">Theory vs. Practice &amp; Recent Activity</h2>
                {analyticsData &&
                analyticsData.activity.assessed_attempts === 0 &&
                subtopicTotals.started === 0 ? (
                  <p className="muted analytics-empty-note">No activity yet</p>
                ) : (
                  <div className="analytics-insights-summary">
                    <div className="analytics-tvp-values">
                      <div>
                        <span className="muted">Curriculum Theory avg:</span>{" "}
                        <strong>{overview.theory_avg}% / 30%</strong>
                      </div>
                      <div>
                        <span className="muted">Curriculum Assessment avg:</span>{" "}
                        <strong>{overview.assessment_avg}% / 70%</strong>
                      </div>
                      <div>
                        <span className="muted">Recent window ({analyticsData?.window ?? "30d"}):</span>{" "}
                        <strong>
                          {analyticsData && analyticsData.activity.assessed_attempts > 0
                            ? `${analyticsData.activity.assessed_attempts} assessed (${analyticsData.activity.assessed_passed} passed · ${analyticsData.activity.assessed_failed} failed)`
                            : "No assessed attempts in last 30 days"}
                        </strong>
                      </div>
                    </div>
                  </div>
                )}
              </section>

              <section className="panel" aria-label="Recurring Mistakes">
                <h2 className="analytics-section-title">Recurring Mistakes</h2>
                {overview.unresolved_mistakes.length === 0 ? (
                  <p className="muted analytics-empty-note">No recurring mistakes recorded.</p>
                ) : (
                  <ul className="analytics-mistake-list">
                    {overview.unresolved_mistakes.map((m) => (
                      <li key={m.mistake_key} className="analytics-mistake-row">
                        <div className="analytics-mistake-head">
                          <strong>{formatRecurringPatternLabel(m.description || m.mistake_key)}</strong>
                          <span className="badge">
                            {m.language_scope} · {m.occurrence_count}x
                          </span>
                        </div>
                        {m.concept_title && (
                          <div className="muted analytics-mistake-key">{m.concept_title}</div>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </div>
          </>
        ) : null
      ) : langLoading && !activeLanguageRoadmap ? (
        <StatusState
          variant="loading"
          title="Loading Language Roadmap"
          message="Loading Basic-to-Mastery stages, topics, and subtopic mastery..."
        />
      ) : activeLanguageRoadmap ? (
        <>
          <section className="panel analytics-lang-header-card" aria-label={`${activeLanguageRoadmap.language_name} Roadmap Header`}>
            <div className="analytics-lang-header-left">
              <button
                type="button"
                className="workspace-mini-btn"
                onClick={() => setActiveTab("overview")}
              >
                ← Overview
              </button>
              <div>
                <h2 className="analytics-hero-title">{activeLanguageRoadmap.language_name}</h2>
                <p className="muted analytics-hero-subtitle">
                  {activeLanguageRoadmap.subtopics_mastered} of {activeLanguageRoadmap.subtopics_total} subtopics mastered ·{" "}
                  Theory {activeLanguageRoadmap.theory_avg}% · Assessment {activeLanguageRoadmap.assessment_avg}%
                </p>
              </div>
            </div>

            <div className="analytics-lang-header-right">
              <button
                type="button"
                className="primary-btn"
                onClick={() =>
                  openAssessmentPrefill(buildGrandQuizHandoff(activeLanguageRoadmap.language_slug))
                }
              >
                Grand Quiz
              </button>
              <CircularProgressRing
                percent={activeLanguageRoadmap.mastery_percent}
                size={60}
                strokeWidth={6}
                color={getLanguageAccentColor(activeLanguageRoadmap.language_slug)}
                ariaLabel={`${activeLanguageRoadmap.language_name} overall ${activeLanguageRoadmap.mastery_percent}%`}
              />
            </div>
          </section>

          <div className="analytics-roadmap-stages">
            {activeLanguageRoadmap.stages.map((group) => {
              const stageSubTotal = group.topics.reduce((acc, t) => acc + t.subtopics_total, 0);
              const stageSubMastered = group.topics.reduce((acc, t) => acc + t.subtopics_mastered, 0);

              return (
                <section key={group.stage} className="analytics-stage-section">
                  <header className="analytics-stage-header">
                    <h3 className="analytics-stage-title">{formatRoadmapStageTitle(group.stage)}</h3>
                    <span className="muted analytics-stage-count">
                      {stageSubMastered}/{stageSubTotal} subtopics mastered · {group.topics.length} topic{group.topics.length === 1 ? "" : "s"}
                    </span>
                  </header>

                  <div className="analytics-topic-list">
                    {group.topics.map((topic) => {
                      const isExpanded = Boolean(expandedTopics[topic.slug]);
                      const startedCount = countStartedSubtopics(topic.subtopics);

                      return (
                        <article key={topic.id} className="panel analytics-topic-card">
                          <button
                            type="button"
                            className="analytics-topic-summary"
                            aria-expanded={isExpanded}
                            onClick={() =>
                              setExpandedTopics((prev) => toggleTopicExpansion(prev, topic.slug))
                            }
                          >
                            <div className="analytics-topic-main">
                              <div className="analytics-topic-title-row">
                                <span className="analytics-topic-chevron" aria-hidden="true">
                                  {isExpanded ? "▾" : "▸"}
                                </span>
                                <strong className="analytics-topic-title">{topic.title}</strong>
                                <span className="muted analytics-topic-subcount">
                                  {startedCount}/{topic.subtopics_total} started
                                </span>
                              </div>

                              {topic.prerequisites.length > 0 && (
                                <div className="analytics-prereq-row">
                                  {topic.prerequisites.map((pr) => {
                                    const met = isPrerequisiteTopicMet(pr.topic_slug, topicPercentMap);
                                    return (
                                      <span
                                        key={pr.topic_slug}
                                        className={`analytics-prereq-pill${met ? " is-met" : " is-unmet"}`}
                                      >
                                        {met ? "✓ " : "Prereq: "}
                                        {pr.topic_title}
                                      </span>
                                    );
                                  })}
                                </div>
                              )}
                            </div>

                            <CircularProgressRing
                              percent={topic.topic_percent}
                              size={44}
                              color={getLanguageAccentColor(activeLanguageRoadmap.language_slug)}
                              ariaLabel={`${topic.title} mastery ${topic.topic_percent}%`}
                            />
                          </button>

                          {isExpanded && (
                            <ul className="analytics-subtopic-list">
                              {topic.subtopics.map((sub) => {
                                const theoryTag = formatTheorySourceTag(sub.theory_source);
                                const tiers = formatSubtopicTierIndicators(sub);

                                return (
                                  <li key={sub.id} className="analytics-subtopic-row">
                                    <div className="analytics-subtopic-info">
                                      <div className="analytics-subtopic-title">{sub.title}</div>
                                      <div className="analytics-subtopic-badges">
                                        <span className="analytics-sub-badge">
                                          Theory {sub.theory_score}/30%
                                          {theoryTag ? (
                                            <span className="analytics-theory-tag"> ({theoryTag})</span>
                                          ) : null}
                                        </span>
                                        <span className="analytics-sub-badge">
                                          MCQ {sub.mcq_score}/{sub.mcq_weight}%
                                        </span>
                                        {sub.coding_weight > 0 && (
                                          <span className="analytics-sub-badge">
                                            Code {sub.coding_score}/{sub.coding_weight}%
                                          </span>
                                        )}
                                        <span className="analytics-tier-strip" aria-label="Difficulty tiers">
                                          {tiers.map((tier) => (
                                            <span
                                              key={tier.key}
                                              title={tier.detail}
                                              className={`analytics-tier-chip${
                                                tier.done ? " is-done" : tier.partial ? " is-partial" : ""
                                              }`}
                                            >
                                              {tier.key}
                                            </span>
                                          ))}
                                          <span className="muted analytics-next-tier">
                                            Next: {formatDifficultyWord(sub.next_mcq_difficulty)}
                                          </span>
                                        </span>
                                      </div>
                                    </div>

                                    <div className="analytics-subtopic-actions-wrap">
                                      <CircularProgressRing
                                        percent={sub.total_percent}
                                        size={32}
                                        color={getSubtopicRingColor(
                                          sub.total_percent,
                                          activeLanguageRoadmap.language_slug,
                                        )}
                                        ariaLabel={`${sub.title} mastery ${sub.total_percent}%`}
                                      />
                                      <div className="analytics-subtopic-actions">
                                        <button
                                          type="button"
                                          className="workspace-mini-btn"
                                          onClick={() =>
                                            openTutorWithTopic(
                                              buildSubtopicStudyHandoff(
                                                activeLanguageRoadmap.language_slug,
                                                topic.title,
                                                sub.title,
                                              ),
                                            )
                                          }
                                        >
                                          Study
                                        </button>
                                        <button
                                          type="button"
                                          className="workspace-mini-btn"
                                          onClick={() =>
                                            openAssessmentPrefill(
                                              buildSubtopicQuizHandoff(
                                                activeLanguageRoadmap.language_slug,
                                                topic.slug,
                                                sub.slug,
                                                sub.title,
                                              ),
                                            )
                                          }
                                        >
                                          Quiz
                                        </button>
                                        {sub.coding_weight > 0 && (
                                          <button
                                            type="button"
                                            className="workspace-mini-btn"
                                            onClick={() =>
                                              openAssessmentPrefill(
                                                buildSubtopicCodeHandoff(
                                                  activeLanguageRoadmap.language_slug,
                                                  topic.slug,
                                                  sub.slug,
                                                  sub.title,
                                                ),
                                              )
                                            }
                                          >
                                            Code
                                          </button>
                                        )}
                                      </div>
                                    </div>
                                  </li>
                                );
                              })}
                            </ul>
                          )}
                        </article>
                      );
                    })}
                  </div>
                </section>
              );
            })}
          </div>
        </>
      ) : null}
    </section>
  );
}
