import { useCallback, useEffect, useState } from "react";
import {
  fetchLearningAnalyticsOverview,
  type AnalyticsLanguageScope,
  type AnalyticsWindow,
  type LearningAnalyticsResponse,
} from "../api/client.ts";
import {
  formatAnalyticsDelta,
  formatAnalyticsLanguageScope,
  formatAnalyticsPercent,
  formatAnalyticsWindowLabel,
  formatEvidenceTrendLabel,
} from "../analyticsHelpers.ts";
import { StatusState } from "./StatusState.tsx";

interface AnalyticsPageProps {
  apiBase: string;
}

export function AnalyticsPage({ apiBase }: AnalyticsPageProps) {
  const [windowFilter, setWindowFilter] = useState<AnalyticsWindow>("30d");
  const [languageFilter, setLanguageFilter] = useState<AnalyticsLanguageScope | "">("");
  const [data, setData] = useState<LearningAnalyticsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadAnalytics = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetchLearningAnalyticsOverview(apiBase, {
        window: windowFilter,
        language_slug: languageFilter || undefined,
      });
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load learning analytics.");
    } finally {
      setLoading(false);
    }
  }, [apiBase, windowFilter, languageFilter]);

  useEffect(() => {
    void loadAnalytics();
  }, [loadAnalytics]);

  const maxBucketTotal =
    data?.activity.series.reduce(
      (max, b) =>
        Math.max(max, b.assessed_passed + b.assessed_failed + b.neutral_revision + b.hints),
      0
    ) ?? 0;

  return (
    <section aria-label="Learning Analytics">
      <div className="panel">
        <h2>Learning Analytics</h2>
        <p className="muted">
          Evidence-grounded view of your learning activity, curriculum progress, separated
          Conceptual / Python 3.12 / C++20 skills, theoretical vs. practical balance, and
          longitudinal trends. Viewing analytics never creates events or alters mastery.
        </p>

        <div
          style={{
            display: "flex",
            flexWrap: "wrap",
            gap: "0.75rem",
            alignItems: "center",
            marginTop: "0.75rem",
          }}
        >
          <label>
            Time Window{" "}
            <select
              aria-label="Analytics time window"
              value={windowFilter}
              onChange={(e) => setWindowFilter(e.target.value as AnalyticsWindow)}
            >
              <option value="7d">Last 7 days</option>
              <option value="30d">Last 30 days</option>
              <option value="90d">Last 90 days</option>
              <option value="all">All time</option>
            </select>
          </label>

          <label>
            Language Scope{" "}
            <select
              aria-label="Analytics language scope"
              value={languageFilter}
              onChange={(e) => setLanguageFilter(e.target.value as AnalyticsLanguageScope | "")}
            >
              <option value="">All Scopes</option>
              <option value="conceptual">Conceptual</option>
              <option value="python">Python 3.12</option>
              <option value="cpp">C++20</option>
              <option value="java">Java 25</option>
            </select>
          </label>

          <button type="button" onClick={() => void loadAnalytics()}>
            Refresh
          </button>
        </div>
      </div>

      {loading && !data ? (
        <StatusState
          variant="loading"
          title="Loading Learning Analytics"
          message="Aggregating your learning activity and skill evidence..."
        />
      ) : error ? (
        <StatusState
          variant="error"
          title="Could not load Learning Analytics"
          message={error}
          actionLabel="Retry"
          onAction={() => void loadAnalytics()}
        />
      ) : data ? (
        <div style={{ display: "grid", gap: "1rem", marginTop: "1rem" }}>
          {data.activity.total_events === 0 &&
            data.summary.topics_completed === 0 &&
            data.trends.snapshot_count === 0 && (
              <StatusState
                variant="empty"
                title="No learning activity in this window yet"
                message={`No events recorded for ${formatAnalyticsWindowLabel(data.window)}. Complete a topic, assessment, or Coding Lab exercise to build evidence.`}
              />
            )}

          {/* Overview & Theory vs Practice */}
          <div className="panel">
            <h3>Overview &amp; Theory vs. Practice</h3>
            <div
              style={{
                display: "grid",
                gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))",
                gap: "0.75rem",
                marginTop: "0.5rem",
              }}
            >
              <div>
                <div className="muted">Curriculum Topics</div>
                <strong>
                  {data.summary.topics_completed} / {data.summary.topics_total} completed
                </strong>
                <div className="muted" style={{ fontSize: "0.85rem" }}>
                  {data.summary.topic_completion_pct !== null
                    ? `${data.summary.topic_completion_pct}%`
                    : "No active topics"}
                </div>
              </div>

              <div>
                <div className="muted">Concepts Mastered</div>
                <strong>
                  {data.summary.concepts_mastered} / {data.summary.concepts_total}
                </strong>
                <div className="muted" style={{ fontSize: "0.85rem" }}>
                  Confidence: {data.summary.confidence_level}
                </div>
              </div>

              <div>
                <div className="muted">Theoretical Score</div>
                <strong>{formatAnalyticsPercent(data.summary.theoretical_score)}</strong>
                <div className="muted" style={{ fontSize: "0.85rem" }}>
                  Concepts, syntax, tracing
                </div>
              </div>

              <div>
                <div className="muted">Practical Coding Score</div>
                <strong>{formatAnalyticsPercent(data.summary.practical_score)}</strong>
                <div className="muted" style={{ fontSize: "0.85rem" }}>
                  Construction, execution, debugging
                </div>
              </div>

              <div>
                <div className="muted">Theory–Practice Gap</div>
                <strong>
                  {formatAnalyticsDelta(data.summary.theoretical_practical_gap, "%", true)}
                </strong>
                <div className="muted" style={{ fontSize: "0.85rem" }}>
                  Theoretical minus practical
                </div>
              </div>
            </div>
          </div>

          {/* Activity Over Time */}
          <div className="panel">
            <h3>Activity Over Time ({formatAnalyticsWindowLabel(data.window)})</h3>
            <p className="muted">
              Total events: <strong>{data.activity.total_events}</strong> — Assessed attempts:{" "}
              <strong>{data.activity.assessed_attempts}</strong> (Passed:{" "}
              {data.activity.assessed_passed}, Failed: {data.activity.assessed_failed}, Pass rate:{" "}
              <strong>{formatAnalyticsPercent(data.activity.pass_rate)}</strong>) | Neutral
              revisions: <strong>{data.activity.neutral_revisions}</strong> | Hints requested:{" "}
              <strong>{data.activity.hints_requested}</strong>.
            </p>
            <p className="muted" style={{ fontSize: "0.85rem" }}>
              Note: Neutral revision sessions and hint requests are tracked separately and never
              count as mastery evidence.
            </p>

            {data.activity.series.length === 0 ? (
              <p className="muted">No activity buckets in this window.</p>
            ) : (
              <div style={{ overflowX: "auto", marginTop: "0.5rem" }}>
                <table style={{ width: "100%", borderCollapse: "collapse" }}>
                  <thead>
                    <tr>
                      <th align="left">Period</th>
                      <th align="right">Passed</th>
                      <th align="right">Failed</th>
                      <th align="right">Neutral Revision</th>
                      <th align="right">Hints</th>
                      <th align="left" style={{ paddingLeft: "0.75rem" }}>
                        Volume
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.activity.series.map((b) => {
                      const total =
                        b.assessed_passed + b.assessed_failed + b.neutral_revision + b.hints;
                      const pct =
                        maxBucketTotal > 0 ? Math.round((total / maxBucketTotal) * 100) : 0;
                      return (
                        <tr key={b.bucket_label}>
                          <td>{b.bucket_label}</td>
                          <td align="right">{b.assessed_passed}</td>
                          <td align="right">{b.assessed_failed}</td>
                          <td align="right">{b.neutral_revision}</td>
                          <td align="right">{b.hints}</td>
                          <td style={{ paddingLeft: "0.75rem", minWidth: "120px" }}>
                            <div
                              role="img"
                              aria-label={`${b.bucket_label}: ${b.assessed_passed} passed, ${b.assessed_failed} failed, ${b.neutral_revision} neutral revisions, ${b.hints} hints`}
                              style={{
                                height: "10px",
                                width: `${pct}%`,
                                minWidth: total > 0 ? "6px" : "0px",
                                backgroundColor: "var(--accent, #4f8cff)",
                                borderRadius: "4px",
                              }}
                            />
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* Separated Language Breakdown */}
          <div className="panel">
            <h3>Separated Skill Evidence (Conceptual, Python 3.12, C++20)</h3>
            <div
              style={{
                display: "grid",
                gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))",
                gap: "0.75rem",
                marginTop: "0.5rem",
              }}
            >
              {data.language_breakdown.map((lang) => (
                <div
                  key={lang.language_scope}
                  style={{
                    border: "1px solid var(--border, #444)",
                    borderRadius: "8px",
                    padding: "0.75rem",
                  }}
                >
                  <strong>{formatAnalyticsLanguageScope(lang.language_scope)}</strong>
                  <div className="muted" style={{ fontSize: "0.85rem", marginTop: "0.25rem" }}>
                    Assessed concepts: {lang.assessed_concepts_count} | Mastered:{" "}
                    {lang.mastered_count} | Developing/Novice: {lang.developing_or_novice_count} |
                    Unresolved mistakes: {lang.unresolved_mistakes_count}
                  </div>
                  {lang.dimensions.length === 0 ? (
                    <p className="muted" style={{ marginTop: "0.5rem", fontSize: "0.85rem" }}>
                      Insufficient evidence for this scope.
                    </p>
                  ) : (
                    <ul style={{ margin: "0.5rem 0 0", paddingLeft: "1.1rem", fontSize: "0.9rem" }}>
                      {lang.dimensions.map((d) => (
                        <li key={d.skill_dimension}>
                          {d.skill_dimension.replace(/_/g, " ")}: {Math.round(d.score * 100)}% (
                          {d.evidence_count} evidence)
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              ))}
            </div>
          </div>

          {/* Mastery Distribution & Trends */}
          <div
            style={{
              display: "grid",
              gridTemplateColumns: "repeat(auto-fit, minmax(280px, 1fr))",
              gap: "1rem",
            }}
          >
            <div className="panel">
              <h3>Mastery Distribution</h3>
              <ul style={{ margin: "0.5rem 0 0", paddingLeft: "1.2rem" }}>
                <li>Mastered: {data.mastery_distribution.mastered}</li>
                <li>Proficient: {data.mastery_distribution.proficient}</li>
                <li>Developing: {data.mastery_distribution.developing}</li>
                <li>Novice: {data.mastery_distribution.novice}</li>
                <li>Insufficient evidence: {data.mastery_distribution.insufficient_evidence}</li>
                <li>Unassessed concepts: {data.mastery_distribution.unassessed}</li>
              </ul>
            </div>

            <div className="panel">
              <h3>Progress Trends</h3>
              <p className="muted" style={{ marginTop: "0.25rem" }}>
                {data.trends.status_message}
              </p>
              <div style={{ display: "grid", gap: "0.25rem", fontSize: "0.9rem" }}>
                <div>
                  Overall Progress Delta:{" "}
                  <strong>{formatAnalyticsDelta(data.trends.delta_overall_pct, "%")}</strong>
                </div>
                <div>
                  Mastered Concepts Delta:{" "}
                  <strong>{formatAnalyticsDelta(data.trends.delta_mastered_count)}</strong>
                </div>
                <div>
                  Theoretical Delta:{" "}
                  <strong>{formatAnalyticsDelta(data.trends.delta_theoretical, "%", true)}</strong>
                </div>
                <div>
                  Practical Delta:{" "}
                  <strong>{formatAnalyticsDelta(data.trends.delta_practical, "%", true)}</strong>
                </div>
                <div>
                  Windowed Evidence Trend:{" "}
                  <strong>{formatEvidenceTrendLabel(data.trends.evidence_trend)}</strong>{" "}
                  (Contradictory signals: {data.trends.contradiction_count})
                </div>
              </div>
            </div>
          </div>

          {/* Strengths, Improvement Areas, and Recurring Mistakes */}
          <div
            style={{
              display: "grid",
              gridTemplateColumns: "repeat(auto-fit, minmax(280px, 1fr))",
              gap: "1rem",
            }}
          >
            <div className="panel">
              <h3>Top Strengths</h3>
              {data.strengths.length === 0 ? (
                <p className="muted">Insufficient high-confidence evidence yet.</p>
              ) : (
                <ul style={{ margin: "0.5rem 0 0", paddingLeft: "1.2rem" }}>
                  {data.strengths.map((s) => (
                    <li key={`${s.kind}:${s.slug_or_key}:${s.language_scope}`}>
                      <strong>{s.title}</strong> ({s.language_scope}) — {s.detail}
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div className="panel">
              <h3>Areas Needing Improvement</h3>
              {data.improvement_areas.length === 0 ? (
                <p className="muted">No weak concepts or unresolved mistakes detected.</p>
              ) : (
                <ul style={{ margin: "0.5rem 0 0", paddingLeft: "1.2rem" }}>
                  {data.improvement_areas.map((a) => (
                    <li key={`${a.kind}:${a.slug_or_key}:${a.language_scope}`}>
                      <strong>{a.title}</strong> ({a.language_scope}) — {a.detail}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>

          <div className="panel">
            <h3>
              Recurring Mistakes (Unresolved: {data.mistakes.unresolved_count} | Resolved:{" "}
              {data.mistakes.resolved_count})
            </h3>
            {data.mistakes.top_unresolved.length === 0 ? (
              <p className="muted">No unresolved recurring mistakes recorded.</p>
            ) : (
              <ul style={{ margin: "0.5rem 0 0", paddingLeft: "1.2rem" }}>
                {data.mistakes.top_unresolved.map((m) => (
                  <li key={`${m.mistake_key}:${m.language_scope}`}>
                    <strong>{m.description}</strong> ({m.language_scope}) — {m.occurrence_count}{" "}
                    occurrence(s)
                    {m.concept_title ? ` in ${m.concept_title}` : ""}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      ) : null}
    </section>
  );
}
