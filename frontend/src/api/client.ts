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

export interface SubjectSummary {
  id: string;
  slug: string;
  title: string;
  description: string;
  sort_order: number;
}

export interface LanguageSummary {
  id: string;
  slug: string;
  name: string;
  sort_order: number;
}

export interface TopicSummary {
  id: string;
  slug: string;
  title: string;
  description: string;
  difficulty_level: DifficultyLevel;
  sort_order: number;
  language_slug: string | null;
  subtopic_count: number;
  prerequisite_count: number;
}

export interface TopicDetail {
  id: string;
  slug: string;
  title: string;
  description: string;
  difficulty_level: DifficultyLevel;
  sort_order: number;
  subject_slug: string;
  language_slug: string | null;
  subtopics: { id: string; slug: string; title: string; sort_order: number }[];
  concepts: { id: string; slug: string; title: string; description: string }[];
  learning_objectives: {
    id: string;
    slug: string;
    title: string;
    description: string;
    objective_kind: string;
    concept_id: string | null;
    sort_order: number;
  }[];
  prerequisites: { topic_slug: string; topic_title: string; strength: string }[];
  content_items: {
    id: string;
    slug: string;
    content_type: string;
    language_slug: string | null;
    sort_order: number;
    version_id: string;
    version_number: number;
    title: string;
    body: Record<string, unknown>;
    source_type: string;
  }[];
}

export async function listCurriculumSubjects(apiBase = DEFAULT_API_BASE): Promise<SubjectSummary[]> {
  return apiRequest<SubjectSummary[]>("/api/curriculum/subjects", {}, apiBase);
}

export async function listCurriculumLanguages(apiBase = DEFAULT_API_BASE): Promise<LanguageSummary[]> {
  return apiRequest<LanguageSummary[]>("/api/curriculum/languages", {}, apiBase);
}

export async function listCurriculumTopics(
  params: { subjectSlug?: string; languageSlug?: string },
  apiBase = DEFAULT_API_BASE,
): Promise<TopicSummary[]> {
  const qs = new URLSearchParams();
  if (params.subjectSlug) qs.set("subject_slug", params.subjectSlug);
  if (params.languageSlug) qs.set("language_slug", params.languageSlug);
  const query = qs.toString() ? `?${qs.toString()}` : "";
  return apiRequest<TopicSummary[]>(`/api/curriculum/topics${query}`, {}, apiBase);
}

export async function getCurriculumTopicDetail(
  topicSlug: string,
  apiBase = DEFAULT_API_BASE,
): Promise<TopicDetail> {
  return apiRequest<TopicDetail>(`/api/curriculum/topics/${encodeURIComponent(topicSlug)}`, {}, apiBase);
}

export interface CurriculumProgressSummary {
  total_topics: number;
  completed_count: number;
  completed_topic_slugs: string[];
}

export interface TopicCompletionStatus {
  topic_slug: string;
  completed: boolean;
  completed_at: string | null;
}

export async function getCurriculumProgress(apiBase = DEFAULT_API_BASE): Promise<CurriculumProgressSummary> {
  return apiRequest<CurriculumProgressSummary>("/api/curriculum/progress", {}, apiBase);
}

export async function markTopicComplete(
  topicSlug: string,
  apiBase = DEFAULT_API_BASE,
): Promise<TopicCompletionStatus> {
  return apiRequest<TopicCompletionStatus>(
    `/api/curriculum/topics/${encodeURIComponent(topicSlug)}/complete`,
    { method: "POST" },
    apiBase,
  );
}

export async function undoTopicComplete(
  topicSlug: string,
  apiBase = DEFAULT_API_BASE,
): Promise<TopicCompletionStatus> {
  return apiRequest<TopicCompletionStatus>(
    `/api/curriculum/topics/${encodeURIComponent(topicSlug)}/complete`,
    { method: "DELETE" },
    apiBase,
  );
}
