export type ThemePreference = "system" | "light" | "dark";
export type ExplanationStyle = "concise" | "balanced" | "detailed";
export type DifficultyLevel = "beginner" | "intermediate" | "advanced";
export type ProgrammingLanguage = "cpp" | "python";

export interface StudentProfile {
  id: string;
  display_name: string;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface StudentSettings {
  id: string;
  student_id: string;
  theme: ThemePreference;
  preferred_explanation_style: ExplanationStyle;
  preferred_difficulty: DifficultyLevel;
  preferred_language: ProgrammingLanguage;
  workspace_dir: string | null;
  backup_dir: string | null;
  created_at: string;
  updated_at: string;
}

export interface SettingsPatch {
  theme?: ThemePreference;
  preferred_explanation_style?: ExplanationStyle;
  preferred_difficulty?: DifficultyLevel;
  preferred_language?: ProgrammingLanguage;
  workspace_dir?: string | null;
  backup_dir?: string | null;
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

const DEFAULT_API_BASE = "http://127.0.0.1:8000";

export async function apiRequest<T>(
  path: string,
  options: RequestInit = {},
  baseUrl: string = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch
): Promise<T> {
  const res = await fetchFn(`${baseUrl}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(options.headers ?? {}),
    },
  });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = (await res.json()) as { detail?: string };
      if (body?.detail) detail = String(body.detail);
    } catch {
      // ignore non-JSON error body
    }
    throw new ApiError(res.status, detail);
  }
  return (await res.json()) as T;
}

let inflightInit: Promise<{ student: StudentProfile; settings: StudentSettings }> | null = null;

export function resetInitLock(): void {
  inflightInit = null;
}

export async function ensureLocalStudentAndSettings(
  baseUrl: string = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch
): Promise<{ student: StudentProfile; settings: StudentSettings }> {
  if (inflightInit) return inflightInit;

  inflightInit = (async () => {
    let student: StudentProfile;
    try {
      student = await apiRequest<StudentProfile>("/api/student", { method: "GET" }, baseUrl, fetchFn);
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        try {
          student = await apiRequest<StudentProfile>(
            "/api/student",
            { method: "POST", body: JSON.stringify({ display_name: "Student" }) },
            baseUrl,
            fetchFn
          );
        } catch (postErr) {
          if (postErr instanceof ApiError && postErr.status === 409) {
            student = await apiRequest<StudentProfile>("/api/student", { method: "GET" }, baseUrl, fetchFn);
          } else {
            throw postErr;
          }
        }
      } else {
        throw err;
      }
    }

    const settings = await apiRequest<StudentSettings>("/api/settings", { method: "GET" }, baseUrl, fetchFn);
    return { student, settings };
  })();

  try {
    return await inflightInit;
  } finally {
    inflightInit = null;
  }
}

export function patchSettings(
  patch: SettingsPatch,
  baseUrl: string = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch
): Promise<StudentSettings> {
  return apiRequest<StudentSettings>(
    "/api/settings",
    { method: "PATCH", body: JSON.stringify(patch) },
    baseUrl,
    fetchFn
  );
}
