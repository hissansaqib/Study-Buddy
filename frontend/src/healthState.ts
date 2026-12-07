export type BackendStatusKind = "loading" | "online" | "offline";

export interface HealthResponse {
  status: string;
  app: string;
  version: string;
  database_path?: string;
  database_configured: boolean;
  database_connected?: boolean;
  schema_ready?: boolean;
  current_migration_revision?: string | null;
  expected_migration_revision?: string;
  status_detail?: string;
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
