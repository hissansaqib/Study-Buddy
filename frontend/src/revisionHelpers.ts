import type {
  PersonalizedFocusMode,
  PersonalizedLanguageScope,
  PersonalizedPriorityTier,
  PersonalizedSuppressionReason,
  RevisionCanonicalItem,
  RevisionFallbackReason,
  RevisionMasterySlot,
  RevisionTargetType,
} from "./api/client.ts";
import type { CodingLabHandoff } from "./components/CodeLibraryPage.tsx";

export function formatRevisionMasteryBadge(slot: RevisionMasterySlot): string {
  if (
    slot.evidence_count === 0 ||
    slot.mastery_state === "insufficient_evidence" ||
    slot.mastery_score === null
  ) {
    return "No evidence yet";
  }
  return `${slot.mastery_state} (${Math.round(slot.mastery_score * 100)}%, ${slot.evidence_count} evidence)`;
}

export function formatRevisionFallbackReason(reason: RevisionFallbackReason | null): string {
  switch (reason) {
    case "ai_disabled":
      return "Local AI disabled for this request";
    case "ai_busy":
      return "Local AI runtime is busy";
    case "ai_timeout":
      return "Local AI request timed out";
    case "ai_unavailable":
      return "Local AI runtime unavailable";
    case "ai_invalid_output":
      return "Local AI returned invalid output";
    default:
      return "Deterministic canonical summary";
  }
}

export function buildRevisionCodingLabHandoff(item: RevisionCanonicalItem): CodingLabHandoff | null {
  if (item.language_slug !== "python" && item.language_slug !== "cpp" && item.language_slug !== "java") {
    return null;
  }
  const code = typeof item.body.code === "string" ? item.body.code : "";
  if (!code.trim()) {
    return null;
  }
  return {
    language_slug: item.language_slug,
    code,
    title: item.title,
  };
}

export function buildRevisionIdempotencyKey(
  targetType: RevisionTargetType,
  slug: string,
  nonce: string
): string {
  return `rev:${targetType}:${slug}:${nonce}`.slice(0, 128);
}


export function formatPersonalizedTierLabel(tier: PersonalizedPriorityTier): string {
  switch (tier) {
    case "recurring_mistake":
      return "Recurring Mistake";
    case "weak_mastery":
      return "Weak Mastery";
    case "low_confidence_or_gap":
      return "Low Confidence / Gap";
    case "overdue_refresh":
      return "Due for Refresh";
    case "cold_start":
      return "Getting Started";
  }
}

export function formatPersonalizedFocusMode(mode: PersonalizedFocusMode): string {
  switch (mode) {
    case "mistake_remediation":
      return "Mistake Remediation";
    case "conceptual_review":
      return "Conceptual Review";
    case "practical_coding":
      return "Practical Coding";
    case "balanced_refresh":
      return "Balanced Refresh";
  }
}

export function formatPersonalizedLanguageScope(scope: PersonalizedLanguageScope): string {
  switch (scope) {
    case "python":
      return "Python 3.12";
    case "cpp":
      return "C++20";
    case "java":
      return "Java 25";
    case "conceptual":
      return "Conceptual";
  }
}

export function formatPersonalizedReasonCode(code: string): string {
  switch (code) {
    case "recurring_mistake":
      return "Unresolved recurring mistake";
    case "weak_mastery_novice":
      return "Novice mastery";
    case "weak_mastery_developing":
      return "Developing mastery";
    case "low_confidence":
      return "Low confidence";
    case "conceptual_practical_gap":
      return "Conceptual vs. practical gap";
    case "overdue_refresh":
      return "Overdue spaced refresh";
    case "prerequisite_first":
      return "Prerequisite prioritized first";
    case "negative_event_override":
      return "New mistake since last revision";
    case "cold_start":
      return "Foundational starting point";
    default:
      return code.replace(/_/g, " ");
  }
}

export function formatPersonalizedSuppressionReason(
  reason: PersonalizedSuppressionReason | null
): string | null {
  switch (reason) {
    case "recently_revised":
      return "In 24h post-revision cooldown";
    case "dismissed":
      return "Dismissed recently";
    case "deferred":
      return "Deferred";
    default:
      return null;
  }
}
