import type {
  AnalyticsEvidenceTrendStatus,
  AnalyticsLanguageBreakdown,
  AnalyticsLanguageScope,
  AnalyticsWindow,
  ConceptMasteryItem,
} from "./api/client.ts";

export function formatAnalyticsWindowLabel(window: AnalyticsWindow): string {
  switch (window) {
    case "7d":
      return "Last 7 days";
    case "30d":
      return "Last 30 days";
    case "90d":
      return "Last 90 days";
    case "all":
      return "All time";
  }
}

export function formatAnalyticsLanguageScope(scope: AnalyticsLanguageScope): string {
  switch (scope) {
    case "conceptual":
      return "Conceptual (Language-Neutral)";
    case "python":
      return "Python 3.12";
    case "cpp":
      return "C++20";
    case "java":
      return "Java 25";
  }
}

export function formatAnalyticsPercent(
  ratio: number | null,
  fallback = "Insufficient evidence"
): string {
  if (ratio === null || Number.isNaN(ratio)) {
    return fallback;
  }
  return `${Math.round(ratio * 100)}%`;
}

export function formatAnalyticsDelta(
  delta: number | null,
  suffix = "",
  isRatio = false
): string {
  if (delta === null || Number.isNaN(delta)) {
    return "Unavailable";
  }
  const value = isRatio ? Math.round(delta * 100) : Math.round(delta * 10) / 10;
  const sign = value > 0 ? "+" : "";
  return `${sign}${value}${suffix}`;
}

export function formatEvidenceTrendLabel(status: AnalyticsEvidenceTrendStatus): string {
  switch (status) {
    case "improving":
      return "Improving";
    case "declining":
      return "Declining";
    case "stable":
      return "Stable";
    case "insufficient_evidence":
      return "Insufficient evidence";
  }
}

export function formatMasteryStateLabel(state: string): string {
  switch (state) {
    case "mastered":
      return "Mastered";
    case "proficient":
      return "Proficient";
    case "developing":
      return "Developing";
    case "novice":
      return "Novice";
    case "insufficient_evidence":
    default:
      return "Insufficient evidence";
  }
}

const MASTERY_RANK: Record<string, number> = {
  mastered: 4,
  proficient: 3,
  developing: 2,
  novice: 1,
  insufficient_evidence: 0,
};

export interface GroupedConceptMasteryRow {
  conceptId: string;
  conceptTitle: string;
  primaryState: string;
  languages: string[];
  conceptualState: string | null;
  practicalLanguages: string[];
}

function formatShortLang(slug: string | null): string {
  switch (slug) {
    case "python":
      return "Python";
    case "cpp":
      return "C++";
    case "java":
      return "Java";
    default:
      return "Conceptual";
  }
}

export function groupConceptMasteryRows(items: ConceptMasteryItem[]): GroupedConceptMasteryRow[] {
  const byConcept = new Map<string, ConceptMasteryItem[]>();
  for (const item of items) {
    const list = byConcept.get(item.concept_id) ?? [];
    list.push(item);
    byConcept.set(item.concept_id, list);
  }

  const rows: GroupedConceptMasteryRow[] = [];
  for (const [conceptId, group] of byConcept.entries()) {
    const first = group[0];
    const conceptTitle = first.concept_title || first.concept_slug || conceptId;
    let primaryState = "insufficient_evidence";
    let bestRank = -1;
    const languages = new Set<string>();
    let conceptualState: string | null = null;
    const practicalLanguages: string[] = [];

    for (const item of group) {
      const rank = MASTERY_RANK[item.mastery_state] ?? 0;
      if (rank > bestRank) {
        bestRank = rank;
        primaryState = item.mastery_state;
      }
      const label = formatShortLang(item.language_slug);
      languages.add(label);
      if (item.language_slug === null || item.language_slug === "conceptual") {
        conceptualState = formatMasteryStateLabel(item.mastery_state);
      } else {
        practicalLanguages.push(`${label}: ${formatMasteryStateLabel(item.mastery_state)}`);
      }
    }

    rows.push({
      conceptId,
      conceptTitle,
      primaryState,
      languages: Array.from(languages),
      conceptualState,
      practicalLanguages,
    });
  }
  return rows;
}

export function getActiveLanguages(breakdown: AnalyticsLanguageBreakdown[]): string[] {
  const active: string[] = [];
  for (const item of breakdown) {
    if (item.language_scope === "conceptual") continue;
    if (item.assessed_concepts_count > 0 || item.dimensions.length > 0) {
      active.push(formatShortLang(item.language_scope));
    }
  }
  return active;
}
