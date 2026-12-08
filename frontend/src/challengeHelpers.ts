import type {
  ChallengeAttemptResponse,
  ChallengeSessionDetailResponse,
} from "./api/client.ts";
import type { CodingLabHandoff } from "./components/CodeLibraryPage.tsx";
import { CODING_STARTER_CODE, type CodingLanguage } from "./workspaceState.ts";

export function generateChallengeIdempotencyKey(sessionId: string): string {
  const rand =
    typeof globalThis.crypto?.randomUUID === "function"
      ? globalThis.crypto.randomUUID()
      : `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
  return `chal-${sessionId.slice(0, 8)}-${rand}`;
}

export function buildChallengeStarterHandoff(
  session: ChallengeSessionDetailResponse,
): CodingLabHandoff {
  return {
    title: session.title,
    language_slug: session.language_slug,
    code: session.starter_code,
  };
}

export function isChallengeBufferDirty(code: string, languageSlug: CodingLanguage): boolean {
  const trimmed = code.trim();
  return trimmed.length > 0 && code !== CODING_STARTER_CODE[languageSlug];
}

export function formatChallengeTestSummary(attempt: ChallengeAttemptResponse): string {
  if (attempt.status === "draft_unexecuted") {
    return "Draft saved (sandbox unavailable — not executed)";
  }
  return `Visible: ${attempt.visible_passed}/${attempt.visible_total} · Hidden: ${attempt.hidden_passed}/${attempt.hidden_total}`;
}
