import type {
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
  if (item.language_slug !== "python" && item.language_slug !== "cpp") {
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
