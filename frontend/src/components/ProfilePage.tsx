import { useCallback, useEffect, useState } from "react";
import {
  ConceptMasteryDetailData,
  ConceptMasteryItem,
  LearningProfileData,
  ProfileSnapshotItem,
  RecurringMistakeItem,
  getProfileConceptDetail,
  getProfileConcepts,
  getProfileHistory,
  getProfileMistakes,
  getLearningProfile,
  recomputeLearningProfile,
} from "../api/client.ts";
import { StatusState } from "./StatusState.tsx";

const PAGE_SIZE = 10;

interface ProfilePageProps {
  apiBase?: string;
  contextLanguage?: "python" | "cpp" | "java" | "language-neutral";
  compact?: boolean;
}

export function ProfilePage({ apiBase, contextLanguage, compact = false }: ProfilePageProps) {
  const [profile, setProfile] = useState<LearningProfileData | null>(null);
  const [concepts, setConcepts] = useState<ConceptMasteryItem[]>([]);
  const [mistakes, setMistakes] = useState<RecurringMistakeItem[]>([]);
  const [history, setHistory] = useState<ProfileSnapshotItem[]>([]);
  const [selectedDetail, setSelectedDetail] = useState<ConceptMasteryDetailData | null>(null);

  const [languageFilter, setLanguageFilter] = useState<string>(
    contextLanguage === "python" || contextLanguage === "cpp" || contextLanguage === "java"
      ? contextLanguage
      : "",
  );
  const [stateFilter, setStateFilter] = useState<string>("");
  const [offset, setOffset] = useState<number>(0);

  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [recomputing, setRecomputing] = useState<boolean>(false);
  const [confirmRecompute, setConfirmRecompute] = useState<boolean>(false);
  const [recomputeNotice, setRecomputeNotice] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [p, c, m, h] = await Promise.all([
        getLearningProfile(apiBase),
        getProfileConcepts(
          {
            language_slug: languageFilter || undefined,
            mastery_state: stateFilter || undefined,
            limit: PAGE_SIZE,
            offset,
          },
          apiBase,
        ),
        getProfileMistakes(20, 0, apiBase),
        getProfileHistory(20, 0, apiBase),
      ]);
      setProfile(p);
      setConcepts(c);
      setMistakes(m);
      setHistory(h);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load learning profile.");
    } finally {
      setLoading(false);
    }
  }, [apiBase, languageFilter, stateFilter, offset]);

  useEffect(() => {
    if (contextLanguage === undefined) return;
    setOffset(0);
    setLanguageFilter(
      contextLanguage === "python" || contextLanguage === "cpp" || contextLanguage === "java"
        ? contextLanguage
        : "",
    );
  }, [contextLanguage]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  async function handleSelectConcept(conceptId: string) {
    try {
      const detail = await getProfileConceptDetail(conceptId, apiBase);
      setSelectedDetail(detail);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load concept evidence.");
    }
  }

  async function handleRecompute() {
    setRecomputing(true);
    setRecomputeNotice(null);
    setError(null);
    try {
      const updated = await recomputeLearningProfile(apiBase);
      setProfile(updated);
      setConfirmRecompute(false);
      setRecomputeNotice("Profile recomputed deterministically from immutable learning events.");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Recomputation failed.");
    } finally {
      setRecomputing(false);
    }
  }

  if (loading && !profile) {
    return <StatusState variant="loading" title="Loading Learning Profile" message="Fetching derived mastery and skill evidence..." />;
  }

  if (error && !profile) {
    return (
      <StatusState
        variant="error"
        title="Unable to Load Learning Profile"
        message={error}
        actionLabel="Retry"
        onAction={() => void loadAll()}
      />
    );
  }

  if (!profile) {
    return (
      <StatusState
        variant="empty"
        title="No Learning Profile Yet"
        message="Complete assessments or coding exercises to build your persistent learning profile."
      />
    );
  }

  return (
    <div className={`panel${compact ? " workspace-compact" : ""}`} style={{ display: "grid", gap: "1.25rem" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "0.75rem" }}>
        <div>
          <h2 style={{ margin: 0 }}>Learning Profile</h2>
          <p className="muted" style={{ margin: "0.25rem 0 0" }}>
            Rule version: {profile.rule_version} · Status: {profile.derivation_status} · Confidence: {profile.confidence_level}
          </p>
        </div>
        <div style={{ display: "flex", gap: "0.5rem", alignItems: "center" }}>
          {!confirmRecompute ? (
            <button type="button" className="btn" onClick={() => setConfirmRecompute(true)} disabled={recomputing}>
              Recompute Profile
            </button>
          ) : (
            <>
              <button type="button" className="btn" onClick={() => void handleRecompute()} disabled={recomputing}>
                {recomputing ? "Recomputing..." : "Confirm Recompute"}
              </button>
              <button type="button" className="btn" onClick={() => setConfirmRecompute(false)} disabled={recomputing}>
                Cancel
              </button>
            </>
          )}
        </div>
      </div>

      {recomputeNotice && <div role="status" className="panel">{recomputeNotice}</div>}
      {error && <div role="alert" className="panel">{error}</div>}

      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: "0.75rem" }}>
        <div className="panel">
          <div className="muted">Overall Progress</div>
          <strong>{profile.overall_progress_pct.toFixed(1)}%</strong>
        </div>
        <div className="panel">
          <div className="muted">Theoretical Understanding</div>
          <strong>{(profile.theoretical_score * 100).toFixed(0)}%</strong>
        </div>
        <div className="panel">
          <div className="muted">Practical Coding Ability</div>
          <strong>{(profile.practical_score * 100).toFixed(0)}%</strong>
        </div>
        <div className="panel">
          <div className="muted">Evidence Reliability</div>
          <strong>{profile.confidence_level}</strong>
        </div>
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))", gap: "0.75rem" }}>
        <div className="panel">
          <h3 style={{ marginTop: 0 }}>Strengths</h3>
          {profile.strengths.length === 0 ? (
            <p className="muted">Insufficient evidence for confirmed strengths yet.</p>
          ) : (
            <ul>{profile.strengths.map((s) => <li key={s}>{s}</li>)}</ul>
          )}
        </div>
        <div className="panel">
          <h3 style={{ marginTop: 0 }}>Areas Needing Improvement</h3>
          {profile.weaknesses.length === 0 ? (
            <p className="muted">No confirmed weaknesses (insufficient evidence is not treated as weakness).</p>
          ) : (
            <ul>{profile.weaknesses.map((w) => <li key={w}>{w}</li>)}</ul>
          )}
        </div>
      </div>

      <div className="panel">
        <h3 style={{ marginTop: 0 }}>Eight Skill Dimensions</h3>
        {profile.skill_dimensions.length === 0 ? (
          <p className="muted">No skill evidence recorded yet.</p>
        ) : (
          <div style={{ display: "grid", gap: "0.5rem" }}>
            {profile.skill_dimensions.map((d) => (
              <div key={`${d.skill_dimension}-${d.language_slug ?? "neutral"}`} style={{ display: "flex", justifyContent: "space-between", gap: "1rem" }}>
                <span>{d.skill_dimension} {d.language_slug ? `(${d.language_slug})` : "(language-neutral)"}</span>
                <span>
                  Score: {(d.score * 100).toFixed(0)}% · Confidence: {(d.confidence_score * 100).toFixed(0)}% ({d.evidence_count} events)
                </span>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="panel">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "0.5rem" }}>
          <h3 style={{ margin: 0 }}>Concept Mastery</h3>
          <div style={{ display: "flex", gap: "0.5rem" }}>
            <select
              aria-label="Filter by language"
              value={languageFilter}
              onChange={(e) => {
                setOffset(0);
                setLanguageFilter(e.target.value);
              }}
            >
              <option value="">All languages</option>
              <option value="python">Python</option>
              <option value="cpp">C++</option>
              <option value="java">Java</option>
            </select>
            <select
              aria-label="Filter by mastery state"
              value={stateFilter}
              onChange={(e) => {
                setOffset(0);
                setStateFilter(e.target.value);
              }}
            >
              <option value="">All states</option>
              <option value="insufficient_evidence">Insufficient Evidence</option>
              <option value="novice">Novice</option>
              <option value="developing">Developing</option>
              <option value="proficient">Proficient</option>
              <option value="mastered">Mastered</option>
            </select>
          </div>
        </div>

        {concepts.length === 0 ? (
          <p className="muted">No concept mastery records match the current filters.</p>
        ) : (
          <div style={{ display: "grid", gap: "0.5rem", marginTop: "0.75rem" }}>
            {concepts.map((c) => (
              <div key={`${c.concept_id}-${c.language_slug ?? "neutral"}`} style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.75rem" }}>
                <span>
                  <strong>{c.concept_id}</strong> ({c.language_slug ?? "language-neutral"}) — {c.mastery_state}
                </span>
                <button type="button" className="btn" onClick={() => void handleSelectConcept(c.concept_id)}>
                  Inspect Evidence ({c.evidence_count})
                </button>
              </div>
            ))}
          </div>
        )}

        <div style={{ display: "flex", gap: "0.5rem", marginTop: "0.75rem" }}>
          <button type="button" className="btn" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>
            Previous
          </button>
          <button type="button" className="btn" disabled={concepts.length < PAGE_SIZE} onClick={() => setOffset(offset + PAGE_SIZE)}>
            Next
          </button>
        </div>
      </div>

      {selectedDetail && (
        <div className="panel">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <h3 style={{ margin: 0 }}>Concept Evidence: {selectedDetail.concept_id}</h3>
            <button type="button" className="btn" onClick={() => setSelectedDetail(null)}>Close</button>
          </div>
          <ul>
            {selectedDetail.supporting_evidence.map((ev) => (
              <li key={ev.id}>
                [{ev.rule_version}] {ev.skill_dimension} · {ev.classification} (weight {ev.weight}) — {ev.explanation_text}
              </li>
            ))}
          </ul>
        </div>
      )}

      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))", gap: "0.75rem" }}>
        <div className="panel">
          <h3 style={{ marginTop: 0 }}>Recurring Mistakes</h3>
          {mistakes.length === 0 ? (
            <p className="muted">No recurring mistakes recorded.</p>
          ) : (
            <ul>
              {mistakes.map((m) => (
                <li key={m.id}>
                  <strong>{m.mistake_key}</strong> ({m.occurrence_count}x) — {m.description}
                </li>
              ))}
            </ul>
          )}
        </div>
        <div className="panel">
          <h3 style={{ marginTop: 0 }}>Progress Snapshots</h3>
          {history.length === 0 ? (
            <p className="muted">No milestone snapshots recorded yet.</p>
          ) : (
            <ul>
              {history.map((s) => (
                <li key={s.id}>
                  {new Date(s.snapshot_date).toLocaleDateString()} — {s.overall_progress_pct.toFixed(1)}% ({s.mastered_concepts_count} mastered)
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
}
