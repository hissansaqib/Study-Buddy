import type {
  AssessmentItemPublicResponse,
  AssessmentMode,
  AssessmentSessionSummaryResponse,
  ChallengeAttemptResponse,
  DifficultyLevel,
  FilterTopicOption,
  LogicReviewResponse,
} from "./api/client.ts";
import type { CodingLanguage, PendingAssessmentPrefill } from "./workspaceState.ts";

export type AssessmentLauncherMode = "mcq" | "practical";
export type LauncherScope = "curriculum" | "language_grand";
export type McqQuestionCount = 5 | 10;
export type GrandQuizQuestionCount = 8 | 12;

export const GRAND_QUIZ_LENGTH_OPTIONS: readonly GrandQuizQuestionCount[] = [8, 12];
export const DEFAULT_GRAND_QUIZ_COUNT: GrandQuizQuestionCount = 8;
export const ASSESSMENT_GENERATING_NOTE =
  "Generating questions with local AI (typically 15–45s)...";

export const CUSTOM_TOPIC_OPTION_PREFIX = "__custom__:";

export function buildCustomTopicOptionValue(query: string): string {
  return `${CUSTOM_TOPIC_OPTION_PREFIX}${query.trim()}`;
}

export function isCustomTopicOptionValue(value: string): boolean {
  return value.startsWith(CUSTOM_TOPIC_OPTION_PREFIX);
}

export function extractCustomTopicFromValue(value: string): string {
  return isCustomTopicOptionValue(value)
    ? value.slice(CUSTOM_TOPIC_OPTION_PREFIX.length).trim()
    : value.trim();
}

export function formatCustomTopicOptionLabel(query: string): string {
  return `Use '${query.trim()}' as custom topic`;
}

export function countGroupedTopics(
  groups: { stage: string; label: string; topics: FilterTopicOption[] }[],
): number {
  return groups.reduce((acc, g) => acc + g.topics.length, 0);
}

export const STAGE_ORDER = ["foundations", "core", "intermediate", "dsa", "mastery"] as const;
export const STAGE_LABELS: Record<string, string> = {
  foundations: "Foundations",
  core: "Core",
  intermediate: "Intermediate",
  dsa: "DSA",
  mastery: "Mastery",
};

export function generateAssessmentIdempotencyKey(sessionId: string, itemId: string): string {
  const rand =
    typeof globalThis.crypto?.randomUUID === "function"
      ? globalThis.crypto.randomUUID()
      : `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
  return `assess-${sessionId.slice(0, 8)}-${itemId.slice(0, 8)}-${rand}`;
}

export function canStartDynamicAssessment(
  topicText: string,
  language: CodingLanguage | null,
  _mode: AssessmentLauncherMode,
  isCreating: boolean,
): boolean {
  if (isCreating) return false;
  if (!topicText.trim()) return false;
  return language === "python" || language === "cpp" || language === "java";
}

export function getQuestionSubtype(item: AssessmentItemPublicResponse): "conceptual" | "output_prediction" {
  if (item.question_subtype === "output_prediction" || item.item_type === "output_prediction") {
    return "output_prediction";
  }
  return "conceptual";
}

export function shouldRenderSeparateCodeSnippet(
  promptText: string,
  codeSnippet: string | null | undefined,
): boolean {
  const trimmed = (codeSnippet ?? "").trim();
  if (!trimmed) return false;
  const normPrompt = promptText.replace(/\s+/g, " ").trim();
  const normSnippet = trimmed.replace(/\s+/g, " ").trim();
  return !normPrompt.includes(normSnippet);
}

export function formatCodeSnippetAsMarkdown(
  codeSnippet: string,
  languageSlug?: string | null,
): string {
  const trimmed = codeSnippet.trim();
  if (/^```[\s\S]*```$/.test(trimmed)) {
    return trimmed;
  }
  const langTag =
    languageSlug === "cpp" || languageSlug === "java" || languageSlug === "python"
      ? languageSlug
      : "";
  return `\`\`\`${langTag}\n${trimmed}\n\`\`\``;
}

export function isOptionBasedItem(item: AssessmentItemPublicResponse | undefined): boolean {
  if (!item) return false;
  return Array.isArray(item.options) && item.options.length === 4;
}

export function formatLanguagePillLabel(lang: CodingLanguage): string {
  if (lang === "cpp") return "C++";
  if (lang === "java") return "Java";
  return "Python";
}

export function formatPastResultsToggleLabel(count: number, expanded: boolean): string {
  return expanded ? `Hide Past Results (${count})` : `Past Results (${count})`;
}

export function formatAssessmentModeLabel(mode: AssessmentMode): string {
  return mode === "mcq" ? "Conceptual MCQ" : "Output Prediction";
}

export function formatAssessmentScore(session: AssessmentSessionSummaryResponse): string {
  if (session.answered_items === 0) {
    return "0 answered";
  }
  const pct = session.score_pct !== null ? `${Math.round(session.score_pct)}%` : "0%";
  return `${session.correct_items}/${session.answered_items} (${pct})`;
}

export function canSubmitAnswer(
  item: AssessmentItemPublicResponse | undefined,
  selectedOptionIndex: number | null,
  predictedOutput: string,
): boolean {
  if (!item || item.answered) return false;
  if (isOptionBasedItem(item) || item.item_type === "mcq") {
    return selectedOptionIndex !== null && selectedOptionIndex >= 0 && selectedOptionIndex <= 3;
  }
  return predictedOutput.trim().length > 0;
}

export function getNextUnansweredItemIndex(items: AssessmentItemPublicResponse[]): number {
  const idx = items.findIndex((i) => !i.answered);
  return idx >= 0 ? idx : Math.max(0, items.length - 1);
}

export function getAssessmentOutcomeBadgeClass(isCorrect: boolean): string {
  return isCorrect ? "assessment-badge-correct" : "assessment-badge-incorrect";
}

export function formatLanguageFullLabel(lang: CodingLanguage): string {
  if (lang === "cpp") return "C++20";
  if (lang === "java") return "Java 25";
  return "Python 3.12";
}

export function formatDifficultyLabel(diff: DifficultyLevel | null | undefined): string {
  if (diff === "intermediate") return "Intermediate";
  if (diff === "advanced") return "Advanced";
  return "Beginner";
}

export function formatAdaptiveTierBadge(recommended: DifficultyLevel | null | undefined): string {
  return `Next: ${formatDifficultyLabel(recommended)}`;
}

export function groupTopicsByStage(
  topics: FilterTopicOption[],
  language: CodingLanguage,
  searchQuery: string = "",
): { stage: string; label: string; topics: FilterTopicOption[] }[] {
  const q = searchQuery.trim().toLowerCase();
  const filtered = topics.filter((t) => {
    if (t.language_slug !== language) return false;
    if (!q) return true;
    if (t.title.toLowerCase().includes(q) || t.slug.toLowerCase().includes(q)) return true;
    return t.subtopics.some(
      (s) => s.title.toLowerCase().includes(q) || s.slug.toLowerCase().includes(q),
    );
  });

  const groups: { stage: string; label: string; topics: FilterTopicOption[] }[] = [];
  for (const stage of STAGE_ORDER) {
    const stageTopics = filtered.filter((t) => t.stage === stage);
    if (stageTopics.length > 0) {
      groups.push({
        stage,
        label: STAGE_LABELS[stage] ?? stage,
        topics: stageTopics,
      });
    }
  }
  return groups;
}

export function canStartAssessmentLauncher(opts: {
  scope: LauncherScope;
  language: CodingLanguage | null;
  selectedTopicSlug: string;
  topicText: string;
  isCreating: boolean;
}): boolean {
  if (opts.isCreating) return false;
  if (opts.language !== "python" && opts.language !== "cpp" && opts.language !== "java") {
    return false;
  }
  if (opts.scope === "language_grand") {
    return true;
  }
  return opts.selectedTopicSlug.trim().length > 0 || opts.topicText.trim().length > 0;
}

export interface PartialLogicBannerView {
  title: string;
  penaltyLabel: string;
  feedback: string;
  reminder: string;
}

export function formatPartialLogicBanner(review: LogicReviewResponse): PartialLogicBannerView {
  const pct = Math.round(review.partial_credit_percent);
  const penalty = Math.round(review.syntax_deduction_percent);
  const severityLabel =
    review.error_severity === "minor_syntax"
      ? "Minor syntax error"
      : review.error_severity === "major_syntax"
        ? "Major syntax error"
        : "Logic flaw";
  return {
    title: `Partial Logic Credit (${pct}% — Syntax Penalty Applied)`,
    penaltyLabel: `${severityLabel} · -${penalty}% syntax penalty`,
    feedback: review.feedback,
    reminder: "Fix the syntax error and re-run for full credit.",
  };
}

export interface PartialTestCreditBannerView {
  title: string;
  badgeLabel: string;
  message: string;
}

export function formatPartialTestCreditBanner(
  attempt: ChallengeAttemptResponse,
): PartialTestCreditBannerView | null {
  if (attempt.status === "passed" || attempt.is_correct || attempt.logic_review) {
    return null;
  }
  const rawPct = attempt.partial_credit_percent ?? 0;
  if (rawPct <= 0) {
    return null;
  }
  const passedTests = attempt.visible_passed + attempt.hidden_passed;
  const totalTests = attempt.visible_total + attempt.hidden_total;
  const pct = Math.round(rawPct);
  return {
    title: `Partial Test Credit Recorded (${pct}% of this tier)`,
    badgeLabel: `${passedTests}/${totalTests} tests passed`,
    message: `Your compiled code passed ${passedTests}/${totalTests} tests and updated your Coding progress. Fix the remaining edge cases and re-run for full credit.`,
  };
}

export function resolveAssessmentPrefill(prefill: PendingAssessmentPrefill): {
  language: CodingLanguage;
  scope: LauncherScope;
  topicSlug: string;
  subtopicSlug: string;
  topicText: string;
  mode: AssessmentLauncherMode;
} {
  const scope: LauncherScope = prefill.scope === "language_grand" ? "language_grand" : "curriculum";
  const mode: AssessmentLauncherMode =
    scope === "language_grand" ? "mcq" : (prefill.mode ?? "mcq");
  return {
    language: prefill.languageSlug,
    scope,
    topicSlug: scope === "language_grand" ? "" : (prefill.topicSlug ?? ""),
    subtopicSlug: scope === "language_grand" ? "" : (prefill.subtopicSlug ?? ""),
    topicText: scope === "language_grand" ? "" : (prefill.topicText ?? ""),
    mode,
  };
}
