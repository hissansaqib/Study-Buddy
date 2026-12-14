import type {
  AnalyticsEvidenceTrendStatus,
  AnalyticsLanguageBreakdown,
  AnalyticsLanguageScope,
  AnalyticsWindow,
  ConceptMasteryItem,
  LanguageRoadmapResponse,
  RoadmapLanguageSlug,
  SubtopicRoadmapItem,
  TheorySource,
  TopicRoadmapItem,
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

// --- Circular Ring & Curriculum Roadmap Helpers ---

import type { CurriculumRoadmapOverviewResponse } from "./api/client.ts";
import type { PendingAssessmentPrefill, PendingTutorTopic } from "./workspaceState.ts";

export type AnalyticsViewTab = "overview" | RoadmapLanguageSlug;

export const LANGUAGE_RING_COLORS: Record<RoadmapLanguageSlug | "overall", string> = {
  python: "#3b82f6",
  cpp: "#6366f1",
  java: "#f97316",
  overall: "#10b981",
};

export function clampRingPercent(percent: number): number {
  if (!Number.isFinite(percent)) return 0;
  return Math.max(0, Math.min(100, percent));
}

export function formatRingPercentLabel(percent: number): string {
  const clamped = clampRingPercent(percent);
  const rounded = Number(clamped.toFixed(1));
  return `${rounded}%`;
}

export function getLanguageAccentColor(languageSlug: RoadmapLanguageSlug | "overall"): string {
  return LANGUAGE_RING_COLORS[languageSlug] ?? LANGUAGE_RING_COLORS.overall;
}

export function getSubtopicRingColor(percent: number, languageSlug: RoadmapLanguageSlug): string {
  const clamped = clampRingPercent(percent);
  if (clamped <= 0) return "var(--ring-muted, #64748b)";
  if (clamped < 50) return "#f59e0b";
  if (clamped < 80) return getLanguageAccentColor(languageSlug);
  return "#10b981";
}

export function formatRoadmapStageTitle(stage: string): string {
  switch (stage) {
    case "foundations":
      return "Foundations";
    case "core":
      return "Core Programming";
    case "intermediate":
      return "Intermediate & OOP";
    case "dsa":
      return "Data Structures & Algorithms";
    case "mastery":
      return "Advanced & Mastery";
    default:
      return stage;
  }
}

export function formatTheorySourceTag(source: TheorySource): string | null {
  switch (source) {
    case "self_declared":
      return "self-declared";
    case "chat_and_declared":
      return "chat + declared";
    case "chat_studied":
    case "none":
    default:
      return null;
  }
}

export interface TierStatusBadge {
  key: "E" | "M" | "H";
  tier: "beginner" | "intermediate" | "advanced";
  label: string;
  done: boolean;
  partial: boolean;
  detail: string;
}

export function formatSubtopicTierIndicators(subtopic: SubtopicRoadmapItem): TierStatusBadge[] {
  const defs: Array<{ key: "E" | "M" | "H"; tier: "beginner" | "intermediate" | "advanced"; label: string }> = [
    { key: "E", tier: "beginner", label: "Beginner" },
    { key: "M", tier: "intermediate", label: "Intermediate" },
    { key: "H", tier: "advanced", label: "Advanced" },
  ];
  return defs.map(({ key, tier, label }) => {
    const mcqRatio = subtopic.mcq_ratios[tier] ?? 0;
    const codingRatio = subtopic.coding_ratios[tier] ?? 0;
    if (subtopic.coding_weight > 0) {
      const done = mcqRatio >= 0.75 && codingRatio >= 0.75;
      const partial = !done && (mcqRatio > 0 || codingRatio > 0);
      return {
        key,
        tier,
        label,
        done,
        partial,
        detail: `${label}: MCQ ${Math.round(mcqRatio * 100)}% · Code ${Math.round(codingRatio * 100)}%`,
      };
    }
    const done = mcqRatio >= 0.75;
    const partial = !done && mcqRatio > 0;
    return {
      key,
      tier,
      label,
      done,
      partial,
      detail: `${label}: MCQ ${Math.round(mcqRatio * 100)}%`,
    };
  });
}

export function countStartedSubtopics(subtopics: SubtopicRoadmapItem[]): number {
  let count = 0;
  for (const s of subtopics) {
    if (s.total_percent > 0 || s.chat_turns_count > 0 || s.mcq_attempts_count > 0 || s.coding_attempts_count > 0) {
      count += 1;
    }
  }
  return count;
}

export function buildTopicPercentMap(roadmap: LanguageRoadmapResponse): Map<string, number> {
  const map = new Map<string, number>();
  for (const stage of roadmap.stages) {
    for (const topic of stage.topics) {
      map.set(topic.slug, topic.topic_percent);
    }
  }
  return map;
}

export function isPrerequisiteTopicMet(topicSlug: string, topicPercentMap: Map<string, number>): boolean {
  return (topicPercentMap.get(topicSlug) ?? 0) >= 15;
}

export function computeOverallSubtopicTotals(roadmap: CurriculumRoadmapOverviewResponse): {
  mastered: number;
  total: number;
  started: number;
} {
  let mastered = 0;
  let total = 0;
  let started = 0;
  for (const lang of roadmap.languages) {
    mastered += lang.subtopics_mastered;
    total += lang.subtopics_total;
    started += Math.min(lang.subtopics_total, lang.subtopics_mastered + lang.subtopics_in_progress);
  }
  return { mastered, total, started };
}

export function toggleTopicExpansion(
  expanded: Record<string, boolean>,
  topicSlug: string,
): Record<string, boolean> {
  return {
    ...expanded,
    [topicSlug]: !expanded[topicSlug],
  };
}

export function buildSubtopicStudyHandoff(
  languageSlug: RoadmapLanguageSlug,
  topicTitle: string,
  subtopicTitle: string,
): PendingTutorTopic {
  return {
    languageSlug,
    topicTitle,
    subtopicTitle,
  };
}

export function buildSubtopicQuizHandoff(
  languageSlug: RoadmapLanguageSlug,
  topicSlug: string,
  subtopicSlug: string,
  subtopicTitle: string,
): PendingAssessmentPrefill {
  return {
    languageSlug,
    topicSlug,
    subtopicSlug,
    topicText: subtopicTitle,
    mode: "mcq",
    scope: "subtopic",
  };
}

export function buildSubtopicCodeHandoff(
  languageSlug: RoadmapLanguageSlug,
  topicSlug: string,
  subtopicSlug: string,
  subtopicTitle: string,
): PendingAssessmentPrefill {
  return {
    languageSlug,
    topicSlug,
    subtopicSlug,
    topicText: subtopicTitle,
    mode: "practical",
    scope: "subtopic",
  };
}

export function buildGrandQuizHandoff(languageSlug: RoadmapLanguageSlug): PendingAssessmentPrefill {
  return {
    languageSlug,
    mode: "mcq",
    scope: "language_grand",
  };
}

const RECURRING_PATTERN_LABELS: Record<string, string> = {
  recurring_misconception: "Recurring conceptual misconception",
  syntax_error: "Recurring syntax issue",
  logic_error: "Recurring logic error",
  runtime_error: "Recurring runtime error",
  off_by_one: "Off-by-one boundary error",
  edge_case_miss: "Missed edge case",
  type_error: "Type mismatch issue",
  type_mismatch: "Type mismatch issue",
  null_pointer: "Null / uninitialized reference",
  null_reference: "Null / uninitialized reference",
  memory_error: "Memory management issue",
  memory_leak: "Memory management issue",
  infinite_loop: "Infinite loop / termination error",
  scope_error: "Variable scope issue",
  output_mismatch: "Output formatting / value mismatch",
  recursion_base_case: "Missing or incorrect recursion base case",
  time_limit_exceeded: "Performance / time limit issue",
};

export function formatRecurringPatternLabel(code: string): string {
  const trimmed = code.trim();
  if (!trimmed) return "Recurring issue";

  const normalized = trimmed.toLowerCase();
  if (RECURRING_PATTERN_LABELS[normalized]) {
    return RECURRING_PATTERN_LABELS[normalized];
  }

  if (/^[a-z][a-z0-9_]*$/.test(normalized) && normalized.includes("_")) {
    const spaced = normalized.replace(/_/g, " ");
    return spaced.charAt(0).toUpperCase() + spaced.slice(1);
  }

  let formatted = trimmed;
  for (const [key, label] of Object.entries(RECURRING_PATTERN_LABELS)) {
    const pattern = new RegExp(`\\b${key}\\b`, "gi");
    formatted = formatted.replace(pattern, label);
  }
  return formatted;
}

// Keep unused TopicRoadmapItem import avoided cleanly if only used for typing extensions elsewhere
export type { TopicRoadmapItem };


