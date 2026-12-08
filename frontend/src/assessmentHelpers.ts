import type {
  AssessmentItemPublicResponse,
  AssessmentMode,
  AssessmentSessionSummaryResponse,
} from "./api/client.ts";

export function generateAssessmentIdempotencyKey(sessionId: string, itemId: string): string {
  const rand =
    typeof globalThis.crypto?.randomUUID === "function"
      ? globalThis.crypto.randomUUID()
      : `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
  return `assess-${sessionId.slice(0, 8)}-${itemId.slice(0, 8)}-${rand}`;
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
  if (item.item_type === "mcq") {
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
