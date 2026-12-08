import type {
  AnalyticsEvidenceTrendStatus,
  AnalyticsLanguageScope,
  AnalyticsWindow,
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
