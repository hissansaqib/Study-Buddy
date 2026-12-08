import { useCallback, useEffect, useState } from "react";
import {
  fetchLearningAnalyticsOverview,
  getProfileConcepts,
  getProfileMistakes,
  type AnalyticsLanguageScope,
  type AnalyticsWindow,
  type ConceptMasteryItem,
  type LearningAnalyticsResponse,
  type RecurringMistakeItem,
} from "../api/client.ts";
import {
  formatAnalyticsLanguageScope,
  formatAnalyticsPercent,
  formatMasteryStateLabel,
  getActiveLanguages,
  groupConceptMasteryRows,
} from "../analyticsHelpers.ts";
import { StatusState } from "./StatusState.tsx";

interface AnalyticsPageProps {
  apiBase: string;
}

const WINDOW_OPTIONS: Array<{ value: AnalyticsWindow; label: string }> = [
  { value: "7d", label: "7d" },
  { value: "30d", label: "30d" },
  { value: "all", label: "All" },
];

const LANGUAGE_OPTIONS: Array<{ value: AnalyticsLanguageScope | ""; label: string }> = [
  { value: "", label: "All" },
  { value: "python", label: "Python" },
  { value: "cpp", label: "C++" },
  { value: "java", label: "Java" },
];

export function AnalyticsPage({ apiBase }: AnalyticsPageProps) {
  const [windowFilter, setWindowFilter] = useState<AnalyticsWindow>("30d");
  const [languageFilter, setLanguageFilter] = useState<AnalyticsLanguageScope | "">("");
  const [data, setData] = useState<LearningAnalyticsResponse | null>(null);
  const [concepts, setConcepts] = useState<ConceptMasteryItem[]>([]);
  const [mistakes, setMistakes] = useState<RecurringMistakeItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [analyticsRes, conceptRows, mistakeRows] = await Promise.all([
        fetchLearningAnalyticsOverview(apiBase, {
          window: windowFilter,
          language_slug: languageFilter || undefined,
        }),
        getProfileConcepts(
          {
            language_slug: languageFilter || undefined,
            limit: 100,
          },
          apiBase,
        ),
        getProfileMistakes(50, 0, apiBase),
      ]);
      setData(analyticsRes);
      setConcepts(conceptRows);
      setMistakes(mistakeRows);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Profile & Analytics.");
    } finally {
      setLoading(false);
    }
  }, [apiBase, windowFilter, languageFilter]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const groupedConcepts = groupConceptMasteryRows(concepts);
  const activeLanguages = data ? getActiveLanguages(data.language_breakdown) : [];
  const visibleLanguageCards = data
    ? data.language_breakdown.filter((item) =>
        languageFilter
          ? item.language_scope === languageFilter
          : item.language_scope === "python" ||
            item.language_scope === "cpp" ||
            item.language_scope === "java",
      )
    : [];
  const visibleMistakes = mistakes.filter((m) =>
    languageFilter ? m.language_slug === languageFilter : !m.resolved_at,
  );

  return (
    <section className="analytics-page" aria-label="Profile & Analytics">
      <header className="analytics-topbar">
        <h1 className="workspace-page-title">Profile &amp; Analytics</h1>

        <div className="analytics-filters">
          <div className="code-library-pills" role="group" aria-label="Time window">
            {WINDOW_OPTIONS.map((opt) => {
              const active = windowFilter === opt.value;
              return (
                <button
                  key={opt.value}
                  type="button"
                  className={`code-library-pill${active ? " is-active" : ""}`}
                  aria-pressed={active}
                  onClick={() => setWindowFilter(opt.value)}
                >
                  {opt.label}
                </button>
              );
            })}
          </div>

          <div className="code-library-pills" role="group" aria-label="Language filter">
            {LANGUAGE_OPTIONS.map((opt) => {
              const active = languageFilter === opt.value;
              return (
                <button
                  key={opt.value || "all"}
                  type="button"
                  className={`code-library-pill${active ? " is-active" : ""}`}
                  aria-pressed={active}
                  onClick={() => setLanguageFilter(opt.value)}
                >
                  {opt.label}
                </button>
              );
            })}
          </div>

          <button
            type="button"
            className="workspace-mini-btn"
            onClick={() => void loadAll()}
            disabled={loading}
          >
            {loading ? "Refreshing..." : "Refresh"}
          </button>
        </div>
      </header>

      {loading && !data ? (
        <StatusState
          variant="loading"
          title="Loading Profile & Analytics"
          message="Fetching mastery records and activity metrics..."
        />
      ) : error ? (
        <StatusState
          variant="error"
          title="Could not load Profile & Analytics"
          message={error}
          actionLabel="Retry"
          onAction={() => void loadAll()}
        />
      ) : data ? (
        <>
          <div className="analytics-summary-grid">
            <div className="panel analytics-metric-card">
              <div className="muted analytics-metric-label">Concepts Tracked</div>
              <strong className="analytics-metric-value">
                {groupedConcepts.length > 0 ? groupedConcepts.length : "No data yet"}
              </strong>
              <div className="muted analytics-metric-sub">
                {groupedConcepts.length > 0
                  ? `${data.summary.concepts_mastered} mastered`
                  : "Complete an assessment or run"}
              </div>
            </div>

            <div className="panel analytics-metric-card">
              <div className="muted analytics-metric-label">Assessments &amp; Runs</div>
              <strong className="analytics-metric-value">
                {data.activity.assessed_attempts > 0
                  ? data.activity.assessed_attempts
                  : "No data yet"}
              </strong>
              <div className="muted analytics-metric-sub">
                {data.activity.assessed_attempts > 0
                  ? `${data.activity.assessed_passed} passed · ${data.activity.assessed_failed} failed`
                  : "No attempts in this window"}
              </div>
            </div>

            <div className="panel analytics-metric-card">
              <div className="muted analytics-metric-label">Theory vs. Practice</div>
              {data.summary.theoretical_score === null &&
              data.summary.practical_score === null ? (
                <>
                  <strong className="analytics-metric-value">No data yet</strong>
                  <div className="muted analytics-metric-sub">Insufficient evidence</div>
                </>
              ) : (
                <div className="analytics-tvp-values">
                  <div>
                    <span className="muted">Theory:</span>{" "}
                    <strong>{formatAnalyticsPercent(data.summary.theoretical_score)}</strong>
                  </div>
                  <div>
                    <span className="muted">Practice:</span>{" "}
                    <strong>{formatAnalyticsPercent(data.summary.practical_score)}</strong>
                  </div>
                </div>
              )}
            </div>

            <div className="panel analytics-metric-card">
              <div className="muted analytics-metric-label">Active Languages</div>
              <strong className="analytics-metric-value">
                {activeLanguages.length > 0 ? activeLanguages.join(", ") : "No data yet"}
              </strong>
              <div className="muted analytics-metric-sub">
                {activeLanguages.length > 0
                  ? `${activeLanguages.length} language${activeLanguages.length === 1 ? "" : "s"} practiced`
                  : "Python, C++, Java tracked separately"}
              </div>
            </div>
          </div>

          <section className="panel" aria-label="Language Breakdown">
            <h2 className="analytics-section-title">Language Breakdown</h2>
            <div className="analytics-lang-grid">
              {visibleLanguageCards.map((lang) => (
                <div key={lang.language_scope} className="analytics-lang-card">
                  <div className="analytics-lang-card-head">
                    <strong>{formatAnalyticsLanguageScope(lang.language_scope)}</strong>
                    <span className="badge">{lang.mastered_count} mastered</span>
                  </div>
                  <div className="muted analytics-lang-meta">
                    {lang.assessed_concepts_count} assessed · {lang.unresolved_mistakes_count}{" "}
                    mistakes
                  </div>
                  {lang.dimensions.length === 0 ? (
                    <p className="muted analytics-empty-note">Insufficient evidence</p>
                  ) : (
                    <ul className="analytics-dim-list">
                      {lang.dimensions.map((d) => (
                        <li key={d.skill_dimension}>
                          <span>{d.skill_dimension.replace(/_/g, " ")}</span>
                          <strong>{Math.round(d.score * 100)}%</strong>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              ))}
            </div>
          </section>

          <div className="analytics-detail-grid">
            <section className="panel" aria-label="Concept Mastery">
              <h2 className="analytics-section-title">Concept Mastery</h2>
              {groupedConcepts.length === 0 ? (
                <p className="muted analytics-empty-note">No concepts tracked yet.</p>
              ) : (
                <ul className="analytics-concept-list">
                  {groupedConcepts.map((row) => (
                    <li key={row.conceptId} className="analytics-concept-row">
                      <div className="analytics-concept-main">
                        <strong>{row.conceptTitle}</strong>
                        <span className={`badge analytics-status-pill status-${row.primaryState}`}>
                          {formatMasteryStateLabel(row.primaryState)}
                        </span>
                      </div>
                      <div className="analytics-concept-meta">
                        <span className="analytics-lang-tags">
                          {row.languages.map((lang) => (
                            <span key={lang} className="badge">
                              {lang}
                            </span>
                          ))}
                        </span>
                        <span className="muted analytics-tvp-inline">
                          {row.conceptualState ? `Theory: ${row.conceptualState}` : ""}
                          {row.conceptualState && row.practicalLanguages.length > 0 ? " · " : ""}
                          {row.practicalLanguages.join(" · ")}
                        </span>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section className="panel" aria-label="Recurring Mistakes">
              <h2 className="analytics-section-title">Recurring Mistakes</h2>
              {visibleMistakes.length === 0 ? (
                <p className="muted analytics-empty-note">No recurring mistakes recorded.</p>
              ) : (
                <ul className="analytics-mistake-list">
                  {visibleMistakes.map((m) => (
                    <li key={m.id} className="analytics-mistake-row">
                      <div className="analytics-mistake-head">
                        <strong>{m.description}</strong>
                        <span className="badge">
                          {m.language_slug ?? "conceptual"} · {m.occurrence_count}x
                        </span>
                      </div>
                      {m.mistake_key && (
                        <div className="muted analytics-mistake-key">{m.mistake_key}</div>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>
        </>
      ) : null}
    </section>
  );
}
