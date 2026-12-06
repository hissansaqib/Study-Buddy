export type BackendStatusKind = "loading" | "online" | "offline";

export interface HealthResponse {
  status: string;
  app: string;
  version: string;
  database_path: string;
  database_configured: boolean;
}

export interface BackendState {
  kind: BackendStatusKind;
  health: HealthResponse | null;
  errorMessage: string | null;
}

export function loadingBackendState(): BackendState {
  return { kind: "loading", health: null, errorMessage: null };
}

export function onlineBackendState(health: HealthResponse): BackendState {
  return { kind: "online", health, errorMessage: null };
}

export function offlineBackendState(errorMessage: string): BackendState {
  return { kind: "offline", health: null, errorMessage };
}
