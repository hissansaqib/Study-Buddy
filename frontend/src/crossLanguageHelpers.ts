import type {
  CrossLanguageCompareResponse,
  CrossLanguageMappingStatus,
  CrossLanguageSlug,
  LanguageMasterySummary,
} from "./api/client.ts";
import type { CodingLabHandoff } from "./components/CodeLibraryPage.tsx";

export function formatMasteryBadge(m: LanguageMasterySummary): string {
  if (m.evidence_count === 0 || m.mastery_state === "insufficient_evidence") {
    return "No evidence yet";
  }
  return `${m.mastery_state} (${Math.round(m.mastery_score * 100)}%, ${m.evidence_count} evidence)`;
}

export function formatMappingLabel(status: CrossLanguageMappingStatus): string {
  if (status === "complete") return "Python + C++ mapped";
  if (status === "partial") return "Partial mapping";
  return "Unmapped concept";
}

export function buildCodingLabHandoff(
  comparison: CrossLanguageCompareResponse,
  lang: CrossLanguageSlug
): CodingLabHandoff {
  const panel = comparison.languages[lang];
  const langLabel = lang === "python" ? "Python 3.12" : "C++20";
  return {
    language_slug: lang,
    code: panel.code_example,
    title: `${comparison.concept.title} (${langLabel})`,
  };
}
