import {
  ApiError,
  fetchPersonalizedRevisionQueue,
  fetchRecommendations,
  type PersonalizedEvidenceSummary,
  type PersonalizedLanguageScope,
  type PersonalizedRevisionItem,
  type PersonalizedRevisionQueueResponse,
  type RecommendationItem,
  type RecommendationListResponse,
} from "./api/client.ts";
import type { BackendState } from "./healthState.ts";
import type { RightPanelTab } from "./workspaceLayout.ts";
import type { CodingLanguage, WorkspaceLanguage } from "./workspaceState.ts";

export type TodayFocusSectionStatus = "loading" | "ready" | "empty" | "unavailable" | "error";

export interface TodayFocusSectionState<T> {
  status: TodayFocusSectionStatus;
  data: T | null;
  errorMessage: string | null;
}

export interface TodayFocusNavigationTarget {
  kind: "route" | "coding-drawer" | "right-tab";
  label: string;
  path?: string;
  rightTab?: RightPanelTab;
  language?: WorkspaceLanguage;
  codingLanguage?: CodingLanguage;
  topicSlug?: string | null;
  conceptSlug?: string | null;
}

export const TODAY_FOCUS_RECOMMENDATION_LIMIT = 4;
export const TODAY_FOCUS_REVISION_LIMIT = 4;

export function loadingFocusSection<T>(): TodayFocusSectionState<T> {
  return { status: "loading", data: null, errorMessage: null };
}

export function unavailableFocusSection<T>(message: string): TodayFocusSectionState<T> {
  return { status: "unavailable", data: null, errorMessage: message };
}

export function errorFocusSection<T>(message: string): TodayFocusSectionState<T> {
  return { status: "error", data: null, errorMessage: message };
}

export function getBackendUnavailableReason(backend: BackendState): string | null {
  if (backend.kind === "offline") {
    return backend.errorMessage
      ? `Backend is offline (${backend.errorMessage}). Retry when the local server is running.`
      : "Backend is offline. Retry when the local server is running.";
  }
  if (backend.kind === "online" && backend.health?.schema_ready === false) {
    return (
      backend.health.status_detail ??
      "Database schema is not ready. Run migrations before loading personalized focus items."
    );
  }
  return null;
}

export function mapWorkspaceLanguageToRevisionScope(
  language: WorkspaceLanguage,
): PersonalizedLanguageScope | undefined {
  if (language === "python" || language === "cpp" || language === "java") {
    return language;
  }
  return undefined;
}

export async function loadTodayRecommendations(
  apiBase: string,
  fetcher: (base: string) => Promise<RecommendationListResponse> = fetchRecommendations,
): Promise<TodayFocusSectionState<RecommendationListResponse>> {
  try {
    const response = await fetcher(apiBase);
    const items = Array.isArray(response?.items) ? response.items : [];
    const normalized: RecommendationListResponse = {
      student_id: response.student_id,
      rule_version: response.rule_version,
      refreshed_at: response.refreshed_at ?? null,
      items,
    };
    if (items.length === 0) {
      return { status: "empty", data: normalized, errorMessage: null };
    }
    return { status: "ready", data: normalized, errorMessage: null };
  } catch (err) {
    if (err instanceof ApiError && err.status === 503) {
      return unavailableFocusSection(err.message);
    }
    const msg =
      err instanceof Error && err.message.trim()
        ? err.message.trim()
        : "Failed to load personalized recommendations.";
    return errorFocusSection(msg);
  }
}

export async function loadTodayRevisionQueue(
  apiBase: string,
  language: WorkspaceLanguage,
  fetcher: typeof fetchPersonalizedRevisionQueue = fetchPersonalizedRevisionQueue,
): Promise<TodayFocusSectionState<PersonalizedRevisionQueueResponse>> {
  try {
    const scope = mapWorkspaceLanguageToRevisionScope(language);
    const response = await fetcher(apiBase, {
      language_slug: scope,
      limit: TODAY_FOCUS_REVISION_LIMIT,
    });
    const items = Array.isArray(response?.items) ? response.items : [];
    const normalized: PersonalizedRevisionQueueResponse = {
      generated_at: response.generated_at,
      rule_version: response.rule_version,
      is_cold_start: Boolean(response.is_cold_start),
      cooldown_hours: typeof response.cooldown_hours === "number" ? response.cooldown_hours : 24,
      items,
      suppressed_count:
        typeof response.suppressed_count === "number" ? response.suppressed_count : 0,
    };
    if (items.length === 0) {
      return { status: "empty", data: normalized, errorMessage: null };
    }
    return { status: "ready", data: normalized, errorMessage: null };
  } catch (err) {
    if (err instanceof ApiError && err.status === 503) {
      return unavailableFocusSection(err.message);
    }
    const msg =
      err instanceof Error && err.message.trim()
        ? err.message.trim()
        : "Failed to load personalized revision queue.";
    return errorFocusSection(msg);
  }
}

/**
 * Formats a [0, 1] ratio while strictly distinguishing missing/null data from genuine 0.
 */
export function formatNullablePercent(
  value: number | null | undefined,
  missingLabel: string = "Not measured",
): string {
  if (typeof value !== "number" || !Number.isFinite(value)) {
    return missingLabel;
  }
  return `${Math.round(value * 100)}%`;
}

/**
 * Formats an integer count while strictly distinguishing missing/null data from genuine 0.
 */
export function formatNullableCount(
  value: number | null | undefined,
  singular: string,
  plural: string,
  missingLabel: string = "Unavailable",
): string {
  if (typeof value !== "number" || !Number.isFinite(value)) {
    return missingLabel;
  }
  return `${value} ${value === 1 ? singular : plural}`;
}

export function formatRecommendationPriority(score: number | null | undefined): string {
  if (typeof score !== "number" || !Number.isFinite(score)) {
    return "Priority: Unscored";
  }
  if (score >= 0.85) return `High Priority (${Math.round(score * 100)}%)`;
  if (score >= 0.65) return `Medium-High (${Math.round(score * 100)}%)`;
  if (score >= 0.45) return `Medium (${Math.round(score * 100)}%)`;
  return `Low-Medium (${Math.round(score * 100)}%)`;
}

export function formatRecommendationCategory(category: string): string {
  switch (category) {
    case "mistake_remediation":
      return "Mistake Remediation";
    case "weak_concept":
      return "Weak Concept";
    case "prerequisite_gap":
      return "Prerequisite First";
    case "next_topic":
      return "Next Topic";
    case "practice_gap":
      return "Practical Practice";
    case "cold_start":
      return "Getting Started";
    default:
      return category.replace(/_/g, " ");
  }
}

export function formatEvidenceSummaryText(
  summary: PersonalizedEvidenceSummary | null | undefined,
): string {
  if (!summary) {
    return "Evidence summary unavailable";
  }
  const mastery =
    summary.mastery_score === null || summary.mastery_score === undefined
      ? "Mastery: Not assessed"
      : `Mastery: ${formatNullablePercent(summary.mastery_score, "Not assessed")} (${summary.mastery_state})`;
  const evidence = formatNullableCount(
    summary.evidence_count,
    "evidence record",
    "evidence records",
    "Evidence count unavailable",
  );
  const mistakes = formatNullableCount(
    summary.unresolved_mistake_count,
    "unresolved mistake",
    "unresolved mistakes",
    "Mistake count unavailable",
  );
  return `${mastery} · ${evidence} · ${mistakes}`;
}

export function resolveRecommendationNavigation(
  item: RecommendationItem,
): TodayFocusNavigationTarget {
  const lang: WorkspaceLanguage | undefined =
    item.language_slug === "python" || item.language_slug === "cpp" || item.language_slug === "java"
      ? item.language_slug
      : undefined;
  const codingLang: CodingLanguage | undefined =
    item.language_slug === "python" || item.language_slug === "cpp" || item.language_slug === "java"
      ? item.language_slug
      : undefined;
  const topicSlug = item.target_type === "topic" ? item.target_slug : null;
  const conceptSlug = item.target_type === "concept" ? item.target_slug : null;

  const activity = item.activity_type.toLowerCase();
  if (
    activity === "coding_practice" ||
    activity === "coding" ||
    activity === "practical_coding" ||
    activity === "coding_lab"
  ) {
    return {
      kind: "coding-drawer",
      label: "Practice in Coding Drawer",
      language: lang,
      codingLanguage: codingLang,
      topicSlug,
      conceptSlug,
    };
  }
  if (activity === "revision" || activity === "quick_revision") {
    return {
      kind: "right-tab",
      label: "Open Revision Panel",
      rightTab: "revision",
      language: lang,
      topicSlug,
      conceptSlug,
    };
  }
  if (activity === "cross_language" || activity === "comparison") {
    return {
      kind: "route",
      label: "Compare Languages",
      path: "/cross-language",
      language: lang,
      topicSlug,
      conceptSlug,
    };
  }
  if (
    activity === "tutor" ||
    activity === "concept_explanation" ||
    activity === "lecture" ||
    activity === "explanation"
  ) {
    return {
      kind: "route",
      label: "Study in AI Tutor",
      path: "/tutor",
      language: lang,
      topicSlug,
      conceptSlug,
    };
  }
  if (item.target_type === "topic" && item.target_slug) {
    return {
      kind: "route",
      label: "Open Topic",
      path: `/topics/${encodeURIComponent(item.target_slug)}`,
      language: lang,
      topicSlug,
      conceptSlug,
    };
  }
  return {
    kind: "route",
    label: "View in Recommendations",
    path: "/recommendations",
    language: lang,
    topicSlug,
    conceptSlug,
  };
}

export function resolveRevisionNavigation(
  item: PersonalizedRevisionItem,
): TodayFocusNavigationTarget {
  const lang: WorkspaceLanguage | undefined =
    item.language_scope === "python" || item.language_scope === "cpp" || item.language_scope === "java"
      ? item.language_scope
      : undefined;
  const codingLang: CodingLanguage | undefined =
    item.language_scope === "python" || item.language_scope === "cpp" || item.language_scope === "java"
      ? item.language_scope
      : undefined;
  const topicSlug = item.target_type === "topic" ? item.slug : null;
  const conceptSlug = item.target_type === "concept" ? item.slug : null;

  if (item.focus_mode === "practical_coding") {
    return {
      kind: "coding-drawer",
      label: "Practice in Coding Drawer",
      language: lang,
      codingLanguage: codingLang,
      topicSlug,
      conceptSlug,
    };
  }

  return {
    kind: "right-tab",
    label: "Review in Side Panel",
    rightTab: "revision",
    language: lang,
    topicSlug,
    conceptSlug,
  };
}
