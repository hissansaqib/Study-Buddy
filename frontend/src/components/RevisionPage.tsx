import { useCallback, useEffect, useState } from "react";
import {
  fetchPersonalizedRevisionQueue,
  fetchRevisionCatalog,
  fetchRevisionSheet,
  recordRevisionActivity,
  requestPersonalizedRevisionExplain,
  requestRevisionAISummary,
  type PersonalizedLanguageScope,
  type PersonalizedRevisionExplainResponse,
  type PersonalizedRevisionItem,
  type PersonalizedRevisionQueueResponse,
  type RevisionAISummaryResponse,
  type RevisionCatalogFilter,
  type RevisionCatalogItem,
  type RevisionLanguageFilter,
  type RevisionSectionKey,
  type RevisionSheetResponse,
  type RevisionTargetType,
} from "../api/client.ts";
import {
  buildRevisionCodingLabHandoff,
  buildRevisionIdempotencyKey,
  formatPersonalizedFocusMode,
  formatPersonalizedLanguageScope,
  formatPersonalizedReasonCode,
  formatPersonalizedSuppressionReason,
  formatPersonalizedTierLabel,
  formatRevisionFallbackReason,
  formatRevisionMasteryBadge,
} from "../revisionHelpers.ts";
import type { CodingLabHandoff } from "./CodeLibraryPage.tsx";
import { StatusState } from "./StatusState.tsx";

interface RevisionPageProps {
  apiBase: string;
  onOpenInCodingLab?: (handoff: CodingLabHandoff) => void;
  contextTopicSlug?: string | null;
  contextLanguage?: "python" | "cpp" | "java" | "language-neutral";
  compact?: boolean;
}

export function RevisionPage({
  apiBase,
  onOpenInCodingLab,
  contextTopicSlug = null,
  contextLanguage,
  compact = false,
}: RevisionPageProps) {
  const [activeTab, setActiveTab] = useState<"personalized" | "catalog">("personalized");

  const [queueData, setQueueData] = useState<PersonalizedRevisionQueueResponse | null>(null);
  const [queueLoading, setQueueLoading] = useState(true);
  const [queueError, setQueueError] = useState<string | null>(null);
  const [queueLangFilter, setQueueLangFilter] = useState<PersonalizedLanguageScope | "">(
    contextLanguage === "python" || contextLanguage === "cpp" || contextLanguage === "java" ? contextLanguage : "",
  );
  const [includeSuppressed, setIncludeSuppressed] = useState(false);

  const [explanations, setExplanations] = useState<Record<string, PersonalizedRevisionExplainResponse>>({});
  const [explainLoadingKey, setExplainLoadingKey] = useState<string | null>(null);
  const [explainErrors, setExplainErrors] = useState<Record<string, string>>({});

  const [catalog, setCatalog] = useState<RevisionCatalogItem[]>([]);
  const [catalogTotal, setCatalogTotal] = useState(0);
  const [catalogLoading, setCatalogLoading] = useState(true);
  const [catalogError, setCatalogError] = useState<string | null>(null);

  const [filterMode, setFilterMode] = useState<RevisionCatalogFilter>("all");
  const [languageFilter, setLanguageFilter] = useState<RevisionLanguageFilter | "">(
    contextLanguage === "python" || contextLanguage === "cpp" || contextLanguage === "java" ? contextLanguage : "",
  );
  const [targetTypeFilter, setTargetTypeFilter] = useState<RevisionTargetType | "">("");
  const [searchQuery, setSearchQuery] = useState("");

  const [selectedTarget, setSelectedTarget] = useState<{
    targetType: RevisionTargetType;
    slug: string;
  } | null>(null);
  const [sheet, setSheet] = useState<RevisionSheetResponse | null>(null);
  const [sheetLoading, setSheetLoading] = useState(false);
  const [sheetError, setSheetError] = useState<string | null>(null);

  const [aiSummary, setAiSummary] = useState<RevisionAISummaryResponse | null>(null);
  const [aiLoading, setAiLoading] = useState(false);
  const [aiError, setAiError] = useState<string | null>(null);

  const [activitySaving, setActivitySaving] = useState(false);
  const [activityNotice, setActivityNotice] = useState<string | null>(null);
  const [activityError, setActivityError] = useState<string | null>(null);

  const loadPersonalizedQueue = useCallback(async () => {
    setQueueLoading(true);
    setQueueError(null);
    try {
      const res = await fetchPersonalizedRevisionQueue(apiBase, {
        language_slug: queueLangFilter || undefined,
        limit: 10,
        include_suppressed: includeSuppressed,
      });
      setQueueData(res);
    } catch (err) {
      setQueueError(
        err instanceof Error ? err.message : "Failed to load personalized revision queue."
      );
    } finally {
      setQueueLoading(false);
    }
  }, [apiBase, queueLangFilter, includeSuppressed]);

  useEffect(() => {
    void loadPersonalizedQueue();
  }, [loadPersonalizedQueue]);

  const handleExplainItem = async (item: PersonalizedRevisionItem) => {
    const key = `${item.target_type}:${item.slug}:${item.language_scope}`;
    setExplainLoadingKey(key);
    setExplainErrors((prev) => {
      const next = { ...prev };
      delete next[key];
      return next;
    });
    try {
      const res = await requestPersonalizedRevisionExplain(
        {
          target_type: item.target_type,
          slug: item.slug,
          language_scope: item.language_scope,
          use_ai: true,
        },
        apiBase
      );
      setExplanations((prev) => ({ ...prev, [key]: res }));
    } catch (err) {
      setExplainErrors((prev) => ({
        ...prev,
        [key]: err instanceof Error ? err.message : "Failed to explain priority.",
      }));
    } finally {
      setExplainLoadingKey(null);
    }
  };

  const loadCatalog = useCallback(async () => {
    setCatalogLoading(true);
    setCatalogError(null);
    try {
      const res = await fetchRevisionCatalog(apiBase, {
        filter: filterMode,
        language_slug: languageFilter || undefined,
        target_type: targetTypeFilter || undefined,
        q: searchQuery || undefined,
        limit: 50,
      });
      setCatalog(res.items);
      setCatalogTotal(res.total);
    } catch (err) {
      setCatalogError(err instanceof Error ? err.message : "Failed to load revision catalog.");
    } finally {
      setCatalogLoading(false);
    }
  }, [apiBase, filterMode, languageFilter, targetTypeFilter, searchQuery]);

  useEffect(() => {
    void loadCatalog();
  }, [loadCatalog]);

  const loadSheet = useCallback(
    async (targetType: RevisionTargetType, slug: string) => {
      setSelectedTarget({ targetType, slug });
      setSheetLoading(true);
      setSheetError(null);
      setAiSummary(null);
      setAiError(null);
      setActivityNotice(null);
      setActivityError(null);
      try {
        const res = await fetchRevisionSheet(targetType, slug, apiBase);
        setSheet(res);
      } catch (err) {
        setSheet(null);
        setSheetError(err instanceof Error ? err.message : "Failed to load revision sheet.");
      } finally {
        setSheetLoading(false);
      }
    },
    [apiBase]
  );

  useEffect(() => {
    if (contextLanguage === undefined) return;
    const mapped = contextLanguage === "python" || contextLanguage === "cpp" || contextLanguage === "java" ? contextLanguage : "";
    setQueueLangFilter(mapped);
    setLanguageFilter(mapped);
  }, [contextLanguage]);

  useEffect(() => {
    if (contextTopicSlug) {
      void loadSheet("topic", contextTopicSlug);
    }
  }, [contextTopicSlug, loadSheet]);

  const handleGenerateAISummary = async () => {
    if (!sheet) return;
    setAiLoading(true);
    setAiError(null);
    try {
      const res = await requestRevisionAISummary(
        {
          target_type: sheet.target.target_type,
          slug: sheet.target.slug,
          language_slug: sheet.target.language_slug,
          focus_on_mistakes: true,
          use_ai: true,
        },
        apiBase
      );
      setAiSummary(res);
    } catch (err) {
      setAiError(err instanceof Error ? err.message : "Failed to generate recap.");
    } finally {
      setAiLoading(false);
    }
  };

  const handleRecordActivity = async () => {
    if (!sheet) return;
    setActivitySaving(true);
    setActivityNotice(null);
    setActivityError(null);
    try {
      const sectionsViewed: RevisionSectionKey[] = [];
      if (sheet.canonical_sections.recap.length > 0) sectionsViewed.push("recap");
      if (sheet.canonical_sections.syntax.length > 0) sectionsViewed.push("syntax");
      if (sheet.canonical_sections.examples.length > 0) sectionsViewed.push("examples");
      if (sheet.canonical_sections.common_mistakes.length > 0) sectionsViewed.push("common_mistakes");

      const nonce = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
      const res = await recordRevisionActivity(
        {
          target_type: sheet.target.target_type,
          slug: sheet.target.slug,
          language_slug: sheet.target.language_slug,
          sections_viewed: sectionsViewed,
          used_ai_summary: aiSummary !== null,
          idempotency_key: buildRevisionIdempotencyKey(
            sheet.target.target_type,
            sheet.target.slug,
            nonce
          ),
        },
        apiBase
      );
      setActivityNotice(
        `Revision activity recorded (${res.outcome_status}). Mastery scores are unchanged until assessed.`
      );
      // Refresh sheet history and catalog timestamps without triggering another write
      const refreshed = await fetchRevisionSheet(
        sheet.target.target_type,
        sheet.target.slug,
        apiBase
      );
      setSheet(refreshed);
      void loadCatalog();
      void loadPersonalizedQueue();
    } catch (err) {
      setActivityError(err instanceof Error ? err.message : "Failed to record revision activity.");
    } finally {
      setActivitySaving(false);
    }
  };

  return (
    <section aria-label="Quick Revision" className={compact ? "workspace-compact" : undefined}>
      <div className="panel">
        <h2>Quick &amp; Personalized Revision</h2>
        <p className="muted">
          Review personalized revision priorities grounded in your learning profile, or browse
          published canonical definitions, syntax reminders, Python 3.12 / C++20 examples, and
          common mistakes. Viewing a sheet never alters mastery or assessment records.
        </p>

        <div
          role="tablist"
          aria-label="Revision workspace mode"
          style={{ display: "flex", gap: "0.5rem", marginTop: "0.75rem", flexWrap: "wrap" }}
        >
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "personalized"}
            onClick={() => setActiveTab("personalized")}
            style={{
              fontWeight: activeTab === "personalized" ? 700 : 400,
              borderWidth: activeTab === "personalized" ? "2px" : "1px",
            }}
          >
            For You (Personalized Queue)
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "catalog"}
            onClick={() => setActiveTab("catalog")}
            style={{
              fontWeight: activeTab === "catalog" ? 700 : 400,
              borderWidth: activeTab === "catalog" ? "2px" : "1px",
            }}
          >
            Browse Full Catalog
          </button>
        </div>

        {activeTab === "personalized" ? (
          <div style={{ marginTop: "0.75rem" }}>
            <div style={{ display: "flex", flexWrap: "wrap", gap: "0.75rem", alignItems: "center" }}>
              <label>
                Language Scope{" "}
                <select
                  aria-label="Personalized language filter"
                  value={queueLangFilter}
                  onChange={(e) =>
                    setQueueLangFilter(e.target.value as PersonalizedLanguageScope | "")
                  }
                >
                  <option value="">All Scopes</option>
                  <option value="conceptual">Conceptual</option>
                  <option value="python">Python 3.12</option>
                  <option value="cpp">C++20</option>
                  <option value="java">Java 25</option>
                </select>
              </label>

              <label style={{ display: "inline-flex", alignItems: "center", gap: "0.35rem" }}>
                <input
                  type="checkbox"
                  checked={includeSuppressed}
                  onChange={(e) => setIncludeSuppressed(e.target.checked)}
                />
                Show recently revised / suppressed
              </label>

              <button type="button" onClick={() => void loadPersonalizedQueue()}>
                Refresh Queue
              </button>
            </div>

            {queueLoading ? (
              <StatusState
                variant="loading"
                title="Loading Personalized Queue"
                message="Fetching personalized revision priorities..."
              />
            ) : queueError ? (
              <StatusState
                variant="error"
                title="Could not load personalized queue"
                message={queueError}
                actionLabel="Retry"
                onAction={() => void loadPersonalizedQueue()}
              />
            ) : queueData ? (
              <div style={{ marginTop: "0.75rem" }}>
                {queueData.is_cold_start && (
                  <p
                    className="muted"
                    style={{
                      padding: "0.5rem 0.75rem",
                      border: "1px dashed var(--border, #666)",
                      borderRadius: "6px",
                      marginBottom: "0.75rem",
                    }}
                  >
                    <strong>Getting Started:</strong> No assessment evidence recorded yet — showing
                    foundational curriculum topics without fabricating mastery.
                  </p>
                )}

                {queueData.items.length === 0 ? (
                  <StatusState
                    variant="empty"
                    title="No active personalized revision items"
                    message={
                      queueData.suppressed_count > 0
                        ? `${queueData.suppressed_count} item(s) are currently in cooldown or suppressed. Toggle "Show recently revised / suppressed" or browse the full catalog.`
                        : "You are all caught up! Switch to Browse Full Catalog to review any topic or concept."
                    }
                  />
                ) : (
                  <ul style={{ listStyle: "none", padding: 0, display: "grid", gap: "0.75rem" }}>
                    {queueData.items.map((item) => {
                      const key = `${item.target_type}:${item.slug}:${item.language_scope}`;
                      const explanation = explanations[key];
                      const explainErr = explainErrors[key];
                      const isExplaining = explainLoadingKey === key;
                      const supLabel = formatPersonalizedSuppressionReason(item.suppressed_reason);
                      return (
                        <li
                          key={key}
                          style={{
                            border: "1px solid var(--border, #444)",
                            borderRadius: "8px",
                            padding: "0.75rem",
                          }}
                        >
                          <div
                            style={{
                              display: "flex",
                              justifyContent: "space-between",
                              alignItems: "center",
                              flexWrap: "wrap",
                              gap: "0.5rem",
                            }}
                          >
                            <strong>
                              {item.title}{" "}
                              <span className="muted" style={{ fontWeight: 400 }}>
                                ({item.target_type})
                              </span>
                            </strong>
                            <div style={{ display: "flex", gap: "0.4rem", flexWrap: "wrap" }}>
                              <span>[{formatPersonalizedTierLabel(item.priority_tier)}]</span>
                              <span>[{formatPersonalizedLanguageScope(item.language_scope)}]</span>
                              <span>[{formatPersonalizedFocusMode(item.focus_mode)}]</span>
                              <span className="muted">Score: {Math.round(item.priority_score)}</span>
                            </div>
                          </div>

                          <p style={{ margin: "0.4rem 0" }}>{item.reason_summary}</p>

                          <div
                            className="muted"
                            style={{
                              display: "flex",
                              flexWrap: "wrap",
                              gap: "0.5rem",
                              fontSize: "0.85rem",
                            }}
                          >
                            {item.reason_codes.map((code) => (
                              <span key={code}>• {formatPersonalizedReasonCode(code)}</span>
                            ))}
                            <span>
                              • Mastery: {item.evidence_summary.mastery_state} (
                              {item.evidence_summary.evidence_count} evidence,{" "}
                              {item.evidence_summary.unresolved_mistake_count} unresolved mistakes)
                            </span>
                          </div>

                          {item.prerequisite_hint && (
                            <p className="muted" style={{ margin: "0.35rem 0 0", fontSize: "0.85rem" }}>
                              <strong>Prerequisite Hint:</strong> {item.prerequisite_hint}
                            </p>
                          )}

                          {supLabel && (
                            <p className="muted" style={{ margin: "0.35rem 0 0", fontSize: "0.85rem" }}>
                              <strong>Suppressed:</strong> {supLabel}
                            </p>
                          )}

                          <div
                            style={{
                              display: "flex",
                              gap: "0.5rem",
                              marginTop: "0.6rem",
                              flexWrap: "wrap",
                            }}
                          >
                            <button
                              type="button"
                              onClick={() => void loadSheet(item.target_type, item.slug)}
                            >
                              Open Revision Sheet
                            </button>
                            <button
                              type="button"
                              disabled={isExplaining}
                              onClick={() => void handleExplainItem(item)}
                            >
                              {isExplaining ? "Explaining..." : "Explain Why (Local AI)"}
                            </button>
                          </div>

                          {explainErr && (
                            <p className="muted" role="alert" style={{ marginTop: "0.4rem" }}>
                              {explainErr}
                            </p>
                          )}

                          {explanation && (
                            <div
                              style={{
                                marginTop: "0.6rem",
                                padding: "0.6rem",
                                border: "1px dashed var(--border, #666)",
                                borderRadius: "6px",
                              }}
                            >
                              <div className="muted" style={{ fontSize: "0.85rem" }}>
                                {explanation.source === "ai" ? (
                                  <>
                                    <strong>AI-Generated (Non-Canonical)</strong>
                                    {explanation.provenance && (
                                      <>
                                        {" "}
                                        — {explanation.provenance.model} (
                                        {explanation.provenance.template_id} v
                                        {explanation.provenance.template_version})
                                      </>
                                    )}
                                  </>
                                ) : (
                                  <>
                                    <strong>Deterministic Fallback (Non-Canonical)</strong> —{" "}
                                    {formatRevisionFallbackReason(explanation.fallback_reason)}
                                  </>
                                )}
                              </div>
                              <p style={{ margin: "0.35rem 0" }}>{explanation.explanation_text}</p>
                              {explanation.suggested_steps.length > 0 && (
                                <ul style={{ margin: "0.25rem 0 0", paddingLeft: "1.2rem" }}>
                                  {explanation.suggested_steps.map((step, idx) => (
                                    <li key={idx}>{step}</li>
                                  ))}
                                </ul>
                              )}
                            </div>
                          )}
                        </li>
                      );
                    })}
                  </ul>
                )}
              </div>
            ) : null}
          </div>
        ) : (
          <div style={{ display: "flex", flexWrap: "wrap", gap: "0.75rem", marginTop: "0.75rem" }}>
          <input
            type="search"
            aria-label="Search revision targets"
            placeholder="Search topics or concepts..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
          />
          <select
            aria-label="Revision queue filter"
            value={filterMode}
            onChange={(e) => setFilterMode(e.target.value as RevisionCatalogFilter)}
          >
            <option value="all">All</option>
            <option value="suggested">Suggested for Revision</option>
            <option value="recent">Recently Revised</option>
          </select>
          <select
            aria-label="Language filter"
            value={languageFilter}
            onChange={(e) => setLanguageFilter(e.target.value as RevisionLanguageFilter | "")}
          >
            <option value="">All Languages</option>
            <option value="conceptual">Conceptual</option>
            <option value="python">Python 3.12</option>
            <option value="cpp">C++20</option>
                  <option value="java">Java 25</option>
          </select>
          <select
            aria-label="Target type filter"
            value={targetTypeFilter}
            onChange={(e) => setTargetTypeFilter(e.target.value as RevisionTargetType | "")}
          >
            <option value="">Topics &amp; Concepts</option>
            <option value="topic">Topics Only</option>
            <option value="concept">Concepts Only</option>
          </select>
        </div>
        )}
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "minmax(260px, 1fr) 2fr", gap: "1rem", marginTop: "1rem" }}>
        <aside className="panel" aria-label="Revision Catalog">
          <h3>Catalog ({catalogTotal})</h3>
          {catalogLoading && (
            <StatusState variant="loading" title="Loading Catalog" message="Fetching revision targets..." />
          )}
          {!catalogLoading && catalogError && (
            <StatusState
              variant="error"
              title="Catalog Error"
              message={catalogError}
              actionLabel="Retry"
              onAction={() => void loadCatalog()}
            />
          )}
          {!catalogLoading && !catalogError && catalog.length === 0 && (
            <StatusState
              variant="empty"
              title="No Matching Targets"
              message="Try clearing filters or switching to All."
            />
          )}
          {!catalogLoading && !catalogError && catalog.length > 0 && (
            <ul style={{ listStyle: "none", padding: 0, margin: 0, display: "grid", gap: "0.5rem" }}>
              {catalog.map((item) => {
                const isSelected =
                  selectedTarget?.targetType === item.target_type &&
                  selectedTarget?.slug === item.slug;
                return (
                  <li key={`${item.target_type}:${item.slug}`}>
                    <button
                      type="button"
                      onClick={() => void loadSheet(item.target_type, item.slug)}
                      aria-pressed={isSelected}
                      style={{
                        width: "100%",
                        textAlign: "left",
                        padding: "0.6rem",
                        border: isSelected ? "2px solid var(--accent)" : "1px solid var(--border)",
                        borderRadius: "6px",
                        background: "transparent",
                        cursor: "pointer",
                      }}
                    >
                      <strong>{item.title}</strong>
                      <div className="muted" style={{ fontSize: "0.85rem" }}>
                        {item.target_type}
                        {item.language_slug ? ` · ${item.language_slug}` : " · conceptual"}
                        {item.suggested_priority > 0 ? " · Suggested" : ""}
                      </div>
                      {item.suggestion_reason && (
                        <div className="muted" style={{ fontSize: "0.8rem" }}>
                          {item.suggestion_reason}
                        </div>
                      )}
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </aside>

        <div className="panel" aria-label="Revision Sheet">
          {!selectedTarget && (
            <StatusState
              variant="empty"
              title="Select a Topic or Concept"
              message="Choose an item from the catalog to open its canonical revision sheet."
            />
          )}
          {selectedTarget && sheetLoading && (
            <StatusState variant="loading" title="Loading Sheet" message="Loading published canonical content..." />
          )}
          {selectedTarget && !sheetLoading && sheetError && (
            <StatusState
              variant="error"
              title="Sheet Error"
              message={sheetError}
              actionLabel="Retry"
              onAction={() => void loadSheet(selectedTarget.targetType, selectedTarget.slug)}
            />
          )}
          {!sheetLoading && !sheetError && sheet && (
            <div style={{ display: "grid", gap: "1rem" }}>
              <header>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: "0.75rem", flexWrap: "wrap" }}>
                  <div>
                    <h3 style={{ margin: 0 }}>{sheet.target.title}</h3>
                    <p className="muted" style={{ margin: "0.25rem 0 0" }}>
                      {sheet.target.description || "Canonical curriculum revision target."}
                    </p>
                  </div>
                  <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
                    <button
                      type="button"
                      onClick={() => void handleRecordActivity()}
                      disabled={activitySaving}
                    >
                      {activitySaving ? "Recording..." : "Mark Revised"}
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleGenerateAISummary()}
                      disabled={aiLoading}
                    >
                      {aiLoading ? "Generating..." : "Generate Local AI Recap"}
                    </button>
                  </div>
                </div>

                {activityNotice && <p role="status" style={{ marginTop: "0.5rem" }}>{activityNotice}</p>}
                {activityError && <p role="alert" style={{ marginTop: "0.5rem" }}>{activityError}</p>}
              </header>

              {/* Separated Mastery & History */}
              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: "0.5rem" }}>
                <div className="panel">
                  <strong>Conceptual Mastery</strong>
                  <div className="muted">{formatRevisionMasteryBadge(sheet.personalization.conceptual_mastery)}</div>
                </div>
                <div className="panel">
                  <strong>Python 3.12 Mastery</strong>
                  <div className="muted">{formatRevisionMasteryBadge(sheet.personalization.python_mastery)}</div>
                </div>
                <div className="panel">
                  <strong>C++20 Mastery</strong>
                  <div className="muted">{formatRevisionMasteryBadge(sheet.personalization.cpp_mastery)}</div>
                </div>
                <div className="panel">
                  <strong>Revision vs. Assessment History</strong>
                  <div className="muted">
                    Revised: {sheet.history.revision_count}×
                    {sheet.history.last_revised_at ? ` (${new Date(sheet.history.last_revised_at).toLocaleString()})` : " (never)"}
                  </div>
                  <div className="muted">
                    Last Assessed: {sheet.history.last_assessed_at ? new Date(sheet.history.last_assessed_at).toLocaleString() : "Not assessed yet"}
                  </div>
                </div>
              </div>

              {/* Optional Non-Canonical AI Recap */}
              {aiError && <p role="alert">{aiError}</p>}
              {aiSummary && (
                <section className="panel" aria-label="Optional Revision Recap">
                  <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: "0.5rem" }}>
                    <strong>
                      {aiSummary.source === "ai"
                        ? "AI-Generated Recap (Non-Canonical)"
                        : "Deterministic Fallback Recap (Non-Canonical)"}
                    </strong>
                    <span className="muted" style={{ fontSize: "0.85rem" }}>
                      {aiSummary.source === "ai" && aiSummary.provenance
                        ? `${aiSummary.provenance.model} · ${aiSummary.provenance.template_id} v${aiSummary.provenance.template_version}`
                        : formatRevisionFallbackReason(aiSummary.fallback_reason)}
                    </span>
                  </div>
                  <p>{aiSummary.summary_text}</p>
                  {aiSummary.key_points.length > 0 && (
                    <ul>
                      {aiSummary.key_points.map((pt, idx) => (
                        <li key={idx}>{pt}</li>
                      ))}
                    </ul>
                  )}
                  {aiSummary.mistake_reminders.length > 0 && (
                    <div>
                      <strong>Mistake Reminders</strong>
                      <ul>
                        {aiSummary.mistake_reminders.map((m, idx) => (
                          <li key={idx}>{m}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                </section>
              )}

              {/* Canonical Sections */}
              <section aria-label="Canonical Quick Recap">
                <h4>Quick Recap &amp; Key Definitions (Canonical)</h4>
                {sheet.canonical_sections.recap.length === 0 ? (
                  <p className="muted">No published canonical recap item yet for this target.</p>
                ) : (
                  sheet.canonical_sections.recap.map((item) => (
                    <article key={item.content_item_id} className="panel">
                      <strong>{item.title}</strong>
                      <p>{String(item.body.summary ?? item.body.markdown ?? "")}</p>
                    </article>
                  ))
                )}
              </section>

              <section aria-label="Canonical Syntax Reminders">
                <h4>Syntax Reminders (Canonical)</h4>
                {sheet.canonical_sections.syntax.length === 0 ? (
                  <p className="muted">No published canonical syntax reminder yet for this target.</p>
                ) : (
                  sheet.canonical_sections.syntax.map((item) => {
                    const handoff = buildRevisionCodingLabHandoff(item);
                    return (
                      <article key={item.content_item_id} className="panel">
                        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                          <strong>
                            {item.title} {item.language_slug ? `(${item.language_slug})` : ""}
                          </strong>
                          {handoff && onOpenInCodingLab && (
                            <button type="button" onClick={() => onOpenInCodingLab(handoff)}>
                              Try in Coding Lab
                            </button>
                          )}
                        </div>
                        {typeof item.body.code === "string" && <pre><code>{item.body.code}</code></pre>}
                      </article>
                    );
                  })
                )}
              </section>

              <section aria-label="Canonical Code Examples">
                <h4>Code Examples (Canonical)</h4>
                {sheet.canonical_sections.examples.length === 0 ? (
                  <p className="muted">No published canonical code example yet for this target.</p>
                ) : (
                  sheet.canonical_sections.examples.map((item) => {
                    const handoff = buildRevisionCodingLabHandoff(item);
                    return (
                      <article key={item.content_item_id} className="panel">
                        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                          <strong>
                            {item.title} {item.language_slug ? `(${item.language_slug})` : ""}
                          </strong>
                          {handoff && onOpenInCodingLab && (
                            <button type="button" onClick={() => onOpenInCodingLab(handoff)}>
                              Try in Coding Lab
                            </button>
                          )}
                        </div>
                        {typeof item.body.code === "string" && <pre><code>{item.body.code}</code></pre>}
                        {typeof item.body.expected_output === "string" && (
                          <div className="muted">Expected output: <code>{item.body.expected_output}</code></div>
                        )}
                      </article>
                    );
                  })
                )}
              </section>

              <section aria-label="Common Mistakes and Recurring Pitfalls">
                <h4>Common Mistakes (Canonical) &amp; Your Recurring Mistakes</h4>
                {sheet.canonical_sections.common_mistakes.length === 0 ? (
                  <p className="muted">No published canonical common mistake yet for this target.</p>
                ) : (
                  sheet.canonical_sections.common_mistakes.map((item) => (
                    <article key={item.content_item_id} className="panel">
                      <strong>{item.title}</strong>
                      {typeof item.body.mistake === "string" && (
                        <div>Mistake: <code>{item.body.mistake}</code></div>
                      )}
                      {typeof item.body.correction === "string" && (
                        <div>Correction: <code>{item.body.correction}</code></div>
                      )}
                    </article>
                  ))
                )}

                <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: "0.5rem", marginTop: "0.5rem" }}>
                  <div className="panel">
                    <strong>Conceptual Pitfalls</strong>
                    {sheet.personalization.recurring_mistakes_conceptual.length === 0 ? (
                      <p className="muted">None recorded.</p>
                    ) : (
                      <ul>
                        {sheet.personalization.recurring_mistakes_conceptual.map((m) => (
                          <li key={m.mistake_key}>{m.description} ({m.occurrence_count}×)</li>
                        ))}
                      </ul>
                    )}
                  </div>
                  <div className="panel">
                    <strong>Python 3.12 Pitfalls</strong>
                    {sheet.personalization.recurring_mistakes_python.length === 0 ? (
                      <p className="muted">None recorded.</p>
                    ) : (
                      <ul>
                        {sheet.personalization.recurring_mistakes_python.map((m) => (
                          <li key={m.mistake_key}>{m.description} ({m.occurrence_count}×)</li>
                        ))}
                      </ul>
                    )}
                  </div>
                  <div className="panel">
                    <strong>C++20 Pitfalls</strong>
                    {sheet.personalization.recurring_mistakes_cpp.length === 0 ? (
                      <p className="muted">None recorded.</p>
                    ) : (
                      <ul>
                        {sheet.personalization.recurring_mistakes_cpp.map((m) => (
                          <li key={m.mistake_key}>{m.description} ({m.occurrence_count}×)</li>
                        ))}
                      </ul>
                    )}
                  </div>
                </div>
              </section>

              {/* Navigation: Prerequisites & Related */}
              <section aria-label="Prerequisites and Related Navigation">
                <h4>Prerequisites &amp; Related Concepts</h4>
                <div style={{ display: "flex", flexWrap: "wrap", gap: "0.5rem" }}>
                  {[
                    ...sheet.navigation.prerequisites,
                    ...sheet.navigation.dependents,
                    ...sheet.navigation.related_concepts,
                    ...sheet.navigation.related_topics,
                  ].map((link) => (
                    <button
                      key={`${link.relation}:${link.target_type}:${link.slug}`}
                      type="button"
                      onClick={() => void loadSheet(link.target_type, link.slug)}
                    >
                      {link.title} ({link.relation.replace(/_/g, " ")})
                    </button>
                  ))}
                  {sheet.navigation.prerequisites.length === 0 &&
                    sheet.navigation.dependents.length === 0 &&
                    sheet.navigation.related_concepts.length === 0 &&
                    sheet.navigation.related_topics.length === 0 && (
                      <span className="muted">No linked prerequisites or related concepts.</span>
                    )}
                </div>
              </section>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
