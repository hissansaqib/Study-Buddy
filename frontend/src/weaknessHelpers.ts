import type {
  WeaknessAvailableFilters,
  WeaknessEmptyReason,
  WeaknessFilterSubtopicItem,
  WeaknessFilterTopicItem,
  WeaknessGapType,
  WeaknessScope,
  WeakSubtopicItem,
} from "./api/client.ts";
import type { CodingLanguage, WorkspaceLanguage } from "./workspaceState.ts";

export function resolveWeaknessLanguage(lang: WorkspaceLanguage): CodingLanguage {
  if (lang === "python" || lang === "cpp" || lang === "java") {
    return lang;
  }
  return "python";
}

export function formatWeaknessLanguageLabel(lang: CodingLanguage): string {
  if (lang === "cpp") return "C++20";
  if (lang === "java") return "Java 25";
  return "Python 3.12";
}

export function getWeaknessGapBadge(gap: WeaknessGapType): {
  label: string;
  className: string;
} {
  switch (gap) {
    case "coding_gap":
      return { label: "Coding Gap", className: "weakness-gap-pill weakness-gap-coding" };
    case "mcq_gap":
      return { label: "Quiz Misses", className: "weakness-gap-pill weakness-gap-mcq" };
    case "practice_gap":
      return { label: "Needs Practice", className: "weakness-gap-pill weakness-gap-practice" };
    case "theory_gap":
      return { label: "Theory Needed", className: "weakness-gap-pill weakness-gap-theory" };
  }
}

export function formatWeaknessSeverity(score: number): {
  label: string;
  level: "high" | "medium" | "low";
  scoreText: string;
} {
  const clamped = Math.max(0, Math.min(100, Math.round(score)));
  if (clamped >= 70) {
    return { label: "High Priority", level: "high", scoreText: `${clamped}/100` };
  }
  if (clamped >= 40) {
    return { label: "Moderate Priority", level: "medium", scoreText: `${clamped}/100` };
  }
  return { label: "Low Priority", level: "low", scoreText: `${clamped}/100` };
}

export interface ResolvedWeaknessScopeSelection {
  scope: WeaknessScope;
  topicSlug: string | null;
  subtopicSlug: string | null;
  availableTopics: WeaknessFilterTopicItem[];
  availableSubtopics: WeaknessFilterSubtopicItem[];
}

export function resolveWeaknessScopeFilters(
  filters: WeaknessAvailableFilters,
  scope: WeaknessScope,
  topicSlug: string | null,
  subtopicSlug: string | null,
): ResolvedWeaknessScopeSelection {
  const topics = filters.topics ?? [];
  if (scope === "language" || topics.length === 0) {
    return {
      scope,
      topicSlug: null,
      subtopicSlug: null,
      availableTopics: topics,
      availableSubtopics: [],
    };
  }

  const matchedTopic =
    (topicSlug ? topics.find((t) => t.topic_slug === topicSlug) : undefined) ?? topics[0];

  if (scope === "topic") {
    return {
      scope,
      topicSlug: matchedTopic.topic_slug,
      subtopicSlug: null,
      availableTopics: topics,
      availableSubtopics: matchedTopic.subtopics,
    };
  }

  // scope === "subtopic"
  const topicWithSub = subtopicSlug
    ? topics.find((t) => t.subtopics.some((s) => s.subtopic_slug === subtopicSlug))
    : undefined;
  const effectiveTopic = topicWithSub ?? matchedTopic;
  const subList = effectiveTopic.subtopics;
  const matchedSub =
    (subtopicSlug ? subList.find((s) => s.subtopic_slug === subtopicSlug) : undefined) ??
    subList[0] ??
    null;

  return {
    scope,
    topicSlug: effectiveTopic.topic_slug,
    subtopicSlug: matchedSub ? matchedSub.subtopic_slug : null,
    availableTopics: topics,
    availableSubtopics: subList,
  };
}

export function getWeaknessEmptyStateCopy(
  reason: WeaknessEmptyReason | null,
  languageSlug: CodingLanguage,
): { title: string; message: string } {
  const langLabel = formatWeaknessLanguageLabel(languageSlug);
  if (reason === "all_touched_topics_strong") {
    return {
      title: `All touched ${langLabel} topics are strong`,
      message:
        "Every subtopic you have studied or practiced in this scope is at >= 75% mastery with zero unresolved failures. Advance to higher-tier assessments or explore a new topic.",
    };
  }
  return {
    title: `No ${langLabel} learning activity recorded yet`,
    message:
      "Weakness Lab only diagnoses topics you have actually studied, quizzed, or coded in—never untouched 0% curriculum. Start a lesson in AI Tutor or take a quiz in Assessments first.",
  };
}

export function hasCodingApplicableWeakness(weakSubtopics: WeakSubtopicItem[]): boolean {
  return weakSubtopics.some((w) => w.coding_applicable);
}
