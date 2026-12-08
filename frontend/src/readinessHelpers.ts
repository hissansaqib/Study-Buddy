import type {
  CrossLanguageTransferItem,
  CrossLanguageTransferResponse,
  PrerequisiteReadinessItem,
  ReadinessState,
  TopicReadinessResponse,
} from "./api/client.ts";

export function formatReadinessStateLabel(state: ReadinessState): string {
  switch (state) {
    case "known":
      return "Satisfied";
    case "developing":
      return "Developing";
    case "insufficient_evidence":
      return "Limited Evidence";
    case "unknown":
      return "Not Studied";
  }
}

export function getReadinessBadgeClass(state: ReadinessState): string {
  switch (state) {
    case "known":
      return "badge badge-ok";
    case "developing":
      return "badge badge-warn";
    case "insufficient_evidence":
      return "badge";
    case "unknown":
      return "badge badge-danger";
  }
}

export function getUnmetPrerequisites(
  readiness: TopicReadinessResponse | null | undefined,
): PrerequisiteReadinessItem[] {
  if (!readiness || !Array.isArray(readiness.prerequisites)) return [];
  return readiness.prerequisites.filter((item) => item.readiness_state !== "known");
}

export function getEligibleTransferItems(
  transfer: CrossLanguageTransferResponse | null | undefined,
): CrossLanguageTransferItem[] {
  if (!transfer || !Array.isArray(transfer.items)) return [];
  return transfer.items.filter(
    (item) => item.mapping_status === "complete" && item.transfer_eligible,
  );
}
