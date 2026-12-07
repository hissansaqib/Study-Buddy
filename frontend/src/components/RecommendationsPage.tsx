import { useEffect, useState } from "react";
import {
  actOnRecommendation,
  explainRecommendation,
  fetchRecommendations,
  refreshRecommendations,
  type RecommendationExplainResponse,
  type RecommendationItem,
} from "../api/client.ts";
import { StatusState } from "./StatusState.tsx";

interface RecommendationsPageProps {
  apiBase: string;
}

function formatPriorityLabel(score: number): string {
  if (score >= 0.85) return "High Priority";
  if (score >= 0.65) return "Medium-High Priority";
  if (score >= 0.45) return "Medium Priority";
  return "Low-Medium Priority";
}

export function RecommendationsPage({ apiBase }: RecommendationsPageProps) {
  const [items, setItems] = useState<RecommendationItem[]>([]);
  const [ruleVersion, setRuleVersion] = useState<string>("v1");
  const [loading, setLoading] = useState<boolean>(true);
  const [refreshing, setRefreshing] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [deferHoursMap, setDeferHoursMap] = useState<Record<string, number>>({});
  const [explanations, setExplanations] = useState<Record<string, RecommendationExplainResponse>>({});
  const [actionMessage, setActionMessage] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetchRecommendations(apiBase);
      setItems(res.items);
      setRuleVersion(res.rule_version);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load recommendations.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, [apiBase]);

  const handleRefresh = async () => {
    setRefreshing(true);
    setError(null);
    setActionMessage(null);
    try {
      const res = await refreshRecommendations(apiBase);
      setItems(res.items);
      setRuleVersion(res.rule_version);
      setActionMessage("Recommendations refreshed.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to refresh recommendations.");
    } finally {
      setRefreshing(false);
    }
  };

  const handleAction = async (
    id: string,
    action: "accept" | "dismiss" | "defer" | "complete"
  ) => {
    if (busyId) return;
    setBusyId(id);
    setError(null);
    setActionMessage(null);
    try {
      const deferHours = deferHoursMap[id] ?? 24;
      const updated = await actOnRecommendation(apiBase, id, action, deferHours);
      if (action === "accept") {
        setItems((prev) => prev.map((r) => (r.id === id ? updated : r)));
        setActionMessage("Recommendation accepted.");
      } else {
        setItems((prev) => prev.filter((r) => r.id !== id));
        setActionMessage(`Recommendation ${updated.status}.`);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : `Failed to ${action} recommendation.`);
    } finally {
      setBusyId(null);
    }
  };

  const handleExplain = async (id: string) => {
    if (busyId) return;
    setBusyId(id);
    setError(null);
    try {
      const res = await explainRecommendation(apiBase, id);
      setExplanations((prev) => ({ ...prev, [id]: res }));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to explain recommendation.");
    } finally {
      setBusyId(null);
    }
  };

  if (loading) {
    return <StatusState variant="loading" title="Loading recommendations" message="Fetching your personalized study plan..." />;
  }

  if (error && items.length === 0) {
    return <StatusState variant="error" title="Could not load recommendations" message={error} actionLabel="Retry" onAction={() => void load()} />;
  }

  return (
    <section className="page-section" aria-label="Personalized Recommendations">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "1rem", flexWrap: "wrap", marginBottom: "1rem" }}>
        <div>
          <h2 style={{ margin: 0 }}>Recommendations</h2>
          <p style={{ margin: "0.25rem 0 0", opacity: 0.8 }}>
            Deterministic study priorities (Rule set {ruleVersion}).
          </p>
        </div>
        <button type="button" onClick={() => void handleRefresh()} disabled={refreshing || busyId !== null}>
          {refreshing ? "Refreshing..." : "Refresh Recommendations"}
        </button>
      </div>

      {error && (
        <div role="alert" style={{ padding: "0.75rem", marginBottom: "1rem", border: "1px solid currentColor", borderRadius: "6px" }}>
          {error}
        </div>
      )}

      {actionMessage && (
        <div role="status" style={{ padding: "0.75rem", marginBottom: "1rem", border: "1px solid currentColor", borderRadius: "6px" }}>
          {actionMessage}
        </div>
      )}

      {items.length === 0 ? (
        <StatusState
          variant="empty"
          title="No active recommendations"
          message="You have no pending recommendations right now. Complete a learning activity or click Refresh Recommendations."
          actionLabel="Refresh"
          onAction={() => void handleRefresh()}
        />
      ) : (
        <div style={{ display: "grid", gap: "1rem" }}>
          {items.map((rec) => {
            const isBusy = busyId === rec.id;
            const explain = explanations[rec.id];
            const deferHours = deferHoursMap[rec.id] ?? 24;
            return (
              <article
                key={rec.id}
                style={{
                  border: "1px solid var(--border-color, #ccc)",
                  borderRadius: "8px",
                  padding: "1rem",
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", gap: "0.5rem", flexWrap: "wrap" }}>
                  <strong>{rec.target_slug}</strong>
                  <span>{formatPriorityLabel(rec.priority_score)}</span>
                </div>
                <div style={{ fontSize: "0.9rem", opacity: 0.85, margin: "0.35rem 0" }}>
                  <span>Category: {rec.category}</span>
                  {" · "}
                  <span>Activity: {rec.activity_type}</span>
                  {" · "}
                  <span>Difficulty: {rec.recommended_difficulty}</span>
                  {rec.language_slug ? ` · Language: ${rec.language_slug}` : ""}
                  {" · "}
                  <span>Status: {rec.status}</span>
                </div>
                <p style={{ margin: "0.5rem 0" }}>{rec.reason_summary}</p>
                {rec.evidence_refs.length > 0 && (
                  <div style={{ fontSize: "0.85rem", opacity: 0.8, marginBottom: "0.5rem" }}>
                    Evidence: {rec.evidence_refs.map((e) => `${e.type}: ${e.label}`).join(", ")}
                  </div>
                )}
                {explain && (
                  <div
                    style={{
                      margin: "0.5rem 0",
                      padding: "0.6rem",
                      borderRadius: "6px",
                      border: "1px dashed var(--border-color, #999)",
                      fontSize: "0.9rem",
                    }}
                  >
                    <strong>
                      {explain.source === "ai" ? "Local AI Explanation:" : "Deterministic Explanation (AI unavailable):"}
                    </strong>{" "}
                    {explain.explanation}
                  </div>
                )}
                <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap", alignItems: "center", marginTop: "0.75rem" }}>
                  {rec.status === "active" && (
                    <button type="button" onClick={() => void handleAction(rec.id, "accept")} disabled={isBusy}>
                      Accept
                    </button>
                  )}
                  <button type="button" onClick={() => void handleAction(rec.id, "complete")} disabled={isBusy}>
                    Complete
                  </button>
                  <label style={{ display: "inline-flex", alignItems: "center", gap: "0.25rem", fontSize: "0.85rem" }}>
                    Defer (hrs):
                    <select
                      aria-label={`Defer hours for ${rec.target_slug}`}
                      value={deferHours}
                      disabled={isBusy}
                      onChange={(e) =>
                        setDeferHoursMap((prev) => ({ ...prev, [rec.id]: Number(e.target.value) }))
                      }
                    >
                      <option value={24}>24</option>
                      <option value={48}>48</option>
                      <option value={72}>72</option>
                    </select>
                  </label>
                  {rec.status === "active" && (
                    <button type="button" onClick={() => void handleAction(rec.id, "defer")} disabled={isBusy}>
                      Defer
                    </button>
                  )}
                  <button type="button" onClick={() => void handleAction(rec.id, "dismiss")} disabled={isBusy}>
                    Dismiss
                  </button>
                  <button type="button" onClick={() => void handleExplain(rec.id)} disabled={isBusy}>
                    Why? (Explain)
                  </button>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}
