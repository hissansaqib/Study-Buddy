import { useCallback, useEffect, useRef, useState } from "react";
import {
  compareCrossLanguageConcept,
  fetchCrossLanguageConcepts,
  type CrossLanguageCompareResponse,
  type CrossLanguageConceptItem,
  type CrossLanguageMappingStatus,
  type CrossLanguageSlug,
} from "../api/client.ts";
import type { CodingLabHandoff } from "./CodeLibraryPage.tsx";
import { StatusState } from "./StatusState.tsx";
import {
  buildCodingLabHandoff,
  formatMappingLabel,
  formatMasteryBadge,
} from "../crossLanguageHelpers.ts";

interface CrossLanguagePageProps {
  apiBase: string;
  onOpenInCodingLab?: (handoff: CodingLabHandoff) => void;
}

export function CrossLanguagePage({ apiBase, onOpenInCodingLab }: CrossLanguagePageProps) {
  const [concepts, setConcepts] = useState<CrossLanguageConceptItem[]>([]);
  const [loadingConcepts, setLoadingConcepts] = useState<boolean>(true);
  const [conceptsError, setConceptsError] = useState<string | null>(null);

  const [searchQuery, setSearchQuery] = useState<string>("");
  const [mappingFilter, setMappingFilter] = useState<"" | CrossLanguageMappingStatus>("");
  const [selectedSlug, setSelectedSlug] = useState<string>("");

  const [sourceLang, setSourceLang] = useState<CrossLanguageSlug>("python");
  const [targetLang, setTargetLang] = useState<CrossLanguageSlug>("cpp");
  const [useAi, setUseAi] = useState<boolean>(true);

  const [comparison, setComparison] = useState<CrossLanguageCompareResponse | null>(null);
  const [comparing, setComparing] = useState<boolean>(false);
  const [compareError, setCompareError] = useState<string | null>(null);

  const loadSeqRef = useRef<number>(0);

  const loadConcepts = useCallback(async () => {
    const seq = ++loadSeqRef.current;
    setLoadingConcepts(true);
    setConceptsError(null);
    try {
      const res = await fetchCrossLanguageConcepts(apiBase, {
        q: searchQuery.trim() || undefined,
        mapping_status: mappingFilter || undefined,
      });
      if (seq !== loadSeqRef.current) return;
      setConcepts(res.concepts);
      if (res.concepts.length > 0 && !res.concepts.some((c) => c.slug === selectedSlug)) {
        setSelectedSlug(res.concepts[0].slug);
      }
    } catch (err) {
      if (seq !== loadSeqRef.current) return;
      setConceptsError(err instanceof Error ? err.message : "Failed to load concepts.");
    } finally {
      if (seq === loadSeqRef.current) setLoadingConcepts(false);
    }
  }, [apiBase, searchQuery, mappingFilter, selectedSlug]);

  useEffect(() => {
    void loadConcepts();
  }, [loadConcepts]);

  const handleSourceLangChange = (next: CrossLanguageSlug) => {
    setSourceLang(next);
    if (next === targetLang) {
      setTargetLang(next === "python" ? "cpp" : "python");
    }
  };

  const handleTargetLangChange = (next: CrossLanguageSlug) => {
    setTargetLang(next);
    if (next === sourceLang) {
      setSourceLang(next === "python" ? "cpp" : "python");
    }
  };

  const handleCompare = async () => {
    if (!selectedSlug) {
      setCompareError("Select a concept first.");
      return;
    }
    if (sourceLang === targetLang) {
      setCompareError("Source and target languages must be distinct.");
      return;
    }
    setComparing(true);
    setCompareError(null);
    try {
      const res = await compareCrossLanguageConcept(apiBase, {
        concept_slug: selectedSlug,
        source_language: sourceLang,
        target_language: targetLang,
        use_ai: useAi,
      });
      setComparison(res);
    } catch (err) {
      setCompareError(err instanceof Error ? err.message : "Comparison failed.");
    } finally {
      setComparing(false);
    }
  };

  return (
    <div className="page-container">
      <header className="page-header">
        <h2>Cross-Language Learning</h2>
        <p className="muted">
          Compare language-independent programming concepts across Python 3.12, C++20, and Java 25 while keeping
          per-language mastery separate.
        </p>
      </header>

      <section className="panel" aria-label="Concept Selection and Filters">
        <div style={{ display: "flex", gap: "0.75rem", flexWrap: "wrap", alignItems: "center" }}>
          <input
            type="search"
            aria-label="Search concepts"
            placeholder="Search concepts..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
          />
          <select
            aria-label="Filter by mapping status"
            value={mappingFilter}
            onChange={(e) => setMappingFilter(e.target.value as "" | CrossLanguageMappingStatus)}
          >
            <option value="">All mappings</option>
            <option value="complete">Mapped pair</option>
            <option value="partial">Partial mapping</option>
            <option value="unmapped">Unmapped</option>
          </select>
          <select
            aria-label="Source language"
            value={sourceLang}
            onChange={(e) => handleSourceLangChange(e.target.value as CrossLanguageSlug)}
          >
            <option value="python">From: Python 3.12</option>
            <option value="cpp">From: C++20</option>
            <option value="java">From: Java 25</option>
          </select>
          <select
            aria-label="Target language"
            value={targetLang}
            onChange={(e) => handleTargetLangChange(e.target.value as CrossLanguageSlug)}
          >
            <option value="python">To: Python 3.12</option>
            <option value="cpp">To: C++20</option>
            <option value="java">To: Java 25</option>
          </select>
          <label style={{ display: "inline-flex", alignItems: "center", gap: "0.35rem" }}>
            <input
              type="checkbox"
              checked={useAi}
              onChange={(e) => setUseAi(e.target.checked)}
            />
            AI-Enhanced (local Ollama with fallback)
          </label>
          <button
            type="button"
            className="btn-primary"
            disabled={comparing || !selectedSlug}
            onClick={() => void handleCompare()}
          >
            {comparing ? "Comparing..." : "Compare Concept"}
          </button>
        </div>

        {loadingConcepts && (
          <StatusState variant="loading" title="Loading Concepts" message="Fetching cross-language concepts..." />
        )}
        {!loadingConcepts && conceptsError && (
          <StatusState
            variant="error"
            title="Could Not Load Concepts"
            message={conceptsError}
            actionLabel="Retry"
            onAction={() => void loadConcepts()}
          />
        )}
        {!loadingConcepts && !conceptsError && concepts.length === 0 && (
          <StatusState
            variant="empty"
            title="No Matching Concepts"
            message="Try clearing your search or mapping filter."
          />
        )}
        {!loadingConcepts && !conceptsError && concepts.length > 0 && (
          <ul style={{ listStyle: "none", padding: 0, marginTop: "0.75rem", display: "grid", gap: "0.5rem" }}>
            {concepts.map((c) => {
              const isSelected = c.slug === selectedSlug;
              return (
                <li
                  key={c.id}
                  className="panel"
                  style={{
                    borderColor: isSelected ? "var(--accent, #4f8cff)" : undefined,
                    cursor: "pointer",
                  }}
                  onClick={() => setSelectedSlug(c.slug)}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", gap: "0.5rem", flexWrap: "wrap" }}>
                    <strong>{c.title}</strong>
                    <span className="muted">{formatMappingLabel(c.mapping_status)}</span>
                  </div>
                  <p className="muted" style={{ margin: "0.25rem 0" }}>{c.description}</p>
                  <small className="muted">
                    Conceptual: {formatMasteryBadge(c.mastery_by_language.conceptual)} · Python:{" "}
                    {formatMasteryBadge(c.mastery_by_language.python)} · C++:{" "}
                    {formatMasteryBadge(c.mastery_by_language.cpp)}
                  </small>
                </li>
              );
            })}
          </ul>
        )}
      </section>

      {compareError && (
        <StatusState variant="error" title="Comparison Error" message={compareError} />
      )}

      {comparing && (
        <StatusState variant="loading" title="Generating Comparison" message="Building side-by-side comparison..." />
      )}

      {!comparing && comparison && (
        <section aria-label="Cross-Language Comparison Result" style={{ display: "grid", gap: "1rem", marginTop: "1rem" }}>
          <div className="panel">
            <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: "0.5rem" }}>
              <h3>{comparison.concept.title}</h3>
              <span className="muted">
                {comparison.generation_source === "ai"
                  ? `AI Generated (${comparison.provenance?.model ?? "local"})`
                  : `Deterministic Fallback (${comparison.fallback_reason ?? "offline"})`}
              </span>
            </div>
            <p>{comparison.neutral_overview}</p>
            {comparison.mapping_notes && (
              <p className="muted">
                <strong>Mapping Note ({comparison.mapping_status}):</strong> {comparison.mapping_notes}
              </p>
            )}
            <p className="muted">
              <strong>Personalization:</strong> {comparison.personalization.personalization_note}
            </p>
            <small className="muted">
              Conceptual: {formatMasteryBadge(comparison.personalization.mastery_by_language.conceptual)} · Python:{" "}
              {formatMasteryBadge(comparison.personalization.mastery_by_language.python)} · C++:{" "}
              {formatMasteryBadge(comparison.personalization.mastery_by_language.cpp)} · Java:{" "}
              {formatMasteryBadge(comparison.personalization.mastery_by_language.java)}
            </small>
          </div>

          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(280px, 1fr))", gap: "1rem" }}>
            {([comparison.source_language, comparison.target_language] as CrossLanguageSlug[]).map((lang) => {
              const panel = comparison.languages[lang];
              const langLabel = lang === "python" ? "Python 3.12" : lang === "cpp" ? "C++20" : "Java 25";
              return (
                <article key={lang} className="panel" aria-label={`${langLabel} Comparison`}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.5rem" }}>
                    <h4>{langLabel}</h4>
                    {onOpenInCodingLab && (
                      <button
                        type="button"
                        onClick={() => onOpenInCodingLab(buildCodingLabHandoff(comparison, lang))}
                      >
                        Try in Coding Lab
                      </button>
                    )}
                  </div>
                  <p className="muted">
                    {panel.topic_title ? `Curriculum Topic: ${panel.topic_title}` : "No mapped curriculum topic"}
                  </p>
                  <p>{panel.explanation}</p>
                  <pre style={{ overflowX: "auto", padding: "0.75rem", borderRadius: "6px" }}>
                    <code>{panel.code_example}</code>
                  </pre>
                  <p className="muted">{panel.example_notes}</p>
                  {panel.common_mistakes.length > 0 && (
                    <div>
                      <h5>Common Mistakes</h5>
                      <ul>
                        {panel.common_mistakes.map((m, idx) => (
                          <li key={idx}>
                            <strong>{m.title}:</strong> <code>{m.mistake}</code> → <code>{m.correction}</code>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                </article>
              );
            })}
          </div>

          {comparison.syntax_differences.length > 0 && (
            <div className="panel">
              <h4>Syntax Differences</h4>
              <table style={{ width: "100%", borderCollapse: "collapse" }}>
                <thead>
                  <tr>
                    <th style={{ textAlign: "left" }}>Aspect</th>
                    <th style={{ textAlign: "left" }}>
                      {comparison.source_language === "python"
                        ? "Python 3.12"
                        : comparison.source_language === "cpp"
                          ? "C++20"
                          : "Java 25"}
                    </th>
                    <th style={{ textAlign: "left" }}>
                      {comparison.target_language === "python"
                        ? "Python 3.12"
                        : comparison.target_language === "cpp"
                          ? "C++20"
                          : "Java 25"}
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {comparison.syntax_differences.map((d, i) => (
                    <tr key={i}>
                      <td><strong>{d.aspect}</strong></td>
                      <td>{d[comparison.source_language] ?? "—"}</td>
                      <td>{d[comparison.target_language] ?? "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {comparison.semantic_differences.length > 0 && (
            <div className="panel">
              <h4>Semantic Differences</h4>
              <table style={{ width: "100%", borderCollapse: "collapse" }}>
                <thead>
                  <tr>
                    <th style={{ textAlign: "left" }}>Aspect</th>
                    <th style={{ textAlign: "left" }}>
                      {comparison.source_language === "python"
                        ? "Python 3.12"
                        : comparison.source_language === "cpp"
                          ? "C++20"
                          : "Java 25"}
                    </th>
                    <th style={{ textAlign: "left" }}>
                      {comparison.target_language === "python"
                        ? "Python 3.12"
                        : comparison.target_language === "cpp"
                          ? "C++20"
                          : "Java 25"}
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {comparison.semantic_differences.map((d, i) => (
                    <tr key={i}>
                      <td><strong>{d.aspect}</strong></td>
                      <td>{d[comparison.source_language] ?? "—"}</td>
                      <td>{d[comparison.target_language] ?? "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
