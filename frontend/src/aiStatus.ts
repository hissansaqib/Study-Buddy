import { fetchAiStatus, type LLMAvailabilityResponse } from "./api/client.ts";
import type { ViewportClass } from "./workspaceLayout.ts";

export type AiStatusKind = "checking" | "available" | "degraded" | "unavailable" | "error";

export interface AiStatusState {
  kind: AiStatusKind;
  statusCode: string | null;
  runtimeAvailable: boolean | null;
  modelAvailable: boolean | null;
  message: string;
  checkedAt: string | null;
}

export interface AiStatusPresentation {
  label: string;
  fullLabel: string;
  tooltip: string;
  ariaLabel: string;
  badgeClass: string;
  actionLabel: string;
  actionAriaLabel: string;
  actionDisabled: boolean;
  compact: boolean;
}

const LOCAL_SCOPE_NOTE =
  "Reflects this workspace's local status check only; does not track other clients or backend-wide activity.";

export function checkingAiStatusState(previous?: AiStatusState): AiStatusState {
  return {
    kind: "checking",
    statusCode: previous?.statusCode ?? null,
    runtimeAvailable: previous?.runtimeAvailable ?? null,
    modelAvailable: previous?.modelAvailable ?? null,
    message: "Checking local AI availability for this workspace...",
    checkedAt: previous?.checkedAt ?? null,
  };
}

export function interpretAiAvailabilityResponse(
  response: LLMAvailabilityResponse,
  checkedAt: string = new Date().toISOString(),
): AiStatusState {
  if (
    !response ||
    typeof response.status_code !== "string" ||
    typeof response.runtime_available !== "boolean" ||
    typeof response.model_available !== "boolean"
  ) {
    return errorAiStatusState("Local AI status endpoint returned an unexpected payload.", checkedAt);
  }

  const code = response.status_code.trim();
  const message =
    typeof response.message === "string" && response.message.trim()
      ? response.message.trim()
      : "";

  if (code === "status_error") {
    return {
      kind: "error",
      statusCode: code,
      runtimeAvailable: response.runtime_available,
      modelAvailable: response.model_available,
      message: message || "Local AI runtime returned an unexpected status response.",
      checkedAt,
    };
  }

  if (code === "ready" && response.runtime_available && response.model_available) {
    return {
      kind: "available",
      statusCode: code,
      runtimeAvailable: true,
      modelAvailable: true,
      message: message || "Local AI runtime and configured model are available.",
      checkedAt,
    };
  }

  if (code === "model_missing" || (response.runtime_available && !response.model_available)) {
    return {
      kind: "degraded",
      statusCode: code || "model_missing",
      runtimeAvailable: true,
      modelAvailable: false,
      message:
        message || "Local AI runtime is reachable, but the configured model is not installed.",
      checkedAt,
    };
  }

  if (code === "runtime_unavailable" || !response.runtime_available) {
    return {
      kind: "unavailable",
      statusCode: code || "runtime_unavailable",
      runtimeAvailable: false,
      modelAvailable: false,
      message: message || "Local AI runtime is unreachable.",
      checkedAt,
    };
  }

  return {
    kind: "error",
    statusCode: code || "unknown_status",
    runtimeAvailable: response.runtime_available,
    modelAvailable: response.model_available,
    message: message || `Unexpected local AI status (${code || "unknown"}).`,
    checkedAt,
  };
}

export function errorAiStatusState(
  errorMessage: string,
  checkedAt: string = new Date().toISOString(),
): AiStatusState {
  const cleaned = errorMessage.trim();
  return {
    kind: "error",
    statusCode: "request_failed",
    runtimeAvailable: null,
    modelAvailable: null,
    message: cleaned || "Unable to reach local AI status endpoint.",
    checkedAt,
  };
}

export async function checkLocalAiStatus(
  baseUrl?: string,
  fetchFn?: typeof fetch,
): Promise<AiStatusState> {
  try {
    const response = await fetchAiStatus(baseUrl, fetchFn);
    return interpretAiAvailabilityResponse(response);
  } catch (err) {
    const message =
      err instanceof Error && err.message.trim()
        ? err.message.trim()
        : "Unable to reach local AI status endpoint.";
    return errorAiStatusState(message);
  }
}

export function getAiStatusPresentation(
  state: AiStatusState,
  viewport: ViewportClass = "desktop",
): AiStatusPresentation {
  const compact = viewport !== "desktop";

  switch (state.kind) {
    case "checking": {
      const fullLabel = "Local AI: Checking...";
      return {
        label: compact ? "AI: Checking" : fullLabel,
        fullLabel,
        tooltip: `${state.message} ${LOCAL_SCOPE_NOTE}`,
        ariaLabel: `Local AI status: Checking. ${state.message}`,
        badgeClass: "badge",
        actionLabel: "Refresh",
        actionAriaLabel: "Refresh local AI status",
        actionDisabled: true,
        compact,
      };
    }
    case "available": {
      const fullLabel = "Local AI: Available";
      return {
        label: compact ? "AI: Available" : fullLabel,
        fullLabel,
        tooltip: `${state.message} ${LOCAL_SCOPE_NOTE}`,
        ariaLabel: `Local AI status: Available. ${state.message} ${LOCAL_SCOPE_NOTE}`,
        badgeClass: "badge badge-ok",
        actionLabel: "Refresh",
        actionAriaLabel: "Refresh local AI status",
        actionDisabled: false,
        compact,
      };
    }
    case "degraded": {
      const isModelMissing = state.statusCode === "model_missing";
      const fullLabel = isModelMissing ? "Local AI: Model Missing" : "Local AI: Degraded";
      const compactLabel = isModelMissing ? "AI: No Model" : "AI: Degraded";
      return {
        label: compact ? compactLabel : fullLabel,
        fullLabel,
        tooltip: `${state.message} ${LOCAL_SCOPE_NOTE}`,
        ariaLabel: `Local AI status: Degraded. ${state.message} ${LOCAL_SCOPE_NOTE}`,
        badgeClass: "badge badge-warn",
        actionLabel: "Retry",
        actionAriaLabel: "Retry local AI status check",
        actionDisabled: false,
        compact,
      };
    }
    case "unavailable": {
      const fullLabel = "Local AI: Unavailable";
      return {
        label: compact ? "AI: Unavailable" : fullLabel,
        fullLabel,
        tooltip: `${state.message} Start the local Ollama runtime and retry. ${LOCAL_SCOPE_NOTE}`,
        ariaLabel: `Local AI status: Unavailable. ${state.message} ${LOCAL_SCOPE_NOTE}`,
        badgeClass: "badge badge-danger",
        actionLabel: "Retry",
        actionAriaLabel: "Retry local AI status check",
        actionDisabled: false,
        compact,
      };
    }
    case "error":
    default: {
      const fullLabel = "Local AI: Error";
      return {
        label: compact ? "AI: Error" : fullLabel,
        fullLabel,
        tooltip: `${state.message} Click Retry to check local AI status again. ${LOCAL_SCOPE_NOTE}`,
        ariaLabel: `Local AI status: Error. ${state.message} ${LOCAL_SCOPE_NOTE}`,
        badgeClass: "badge badge-danger",
        actionLabel: "Retry",
        actionAriaLabel: "Retry local AI status check",
        actionDisabled: false,
        compact,
      };
    }
  }
}
