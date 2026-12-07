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
  errorCode?: string;
  constructor(status: number, message: string, errorCode?: string) {
    super(message);
    this.status = status;
    this.errorCode = errorCode;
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
    let errorCode: string | undefined;
    try {
      const body = (await res.json()) as {
        detail?: string | { error_code?: string; message?: string } | Array<{ msg?: string }>;
      };
      if (typeof body?.detail === "string") {
        detail = body.detail;
      } else if (Array.isArray(body?.detail) && body.detail.length > 0) {
        detail = body.detail.map((item) => item.msg ?? "Validation error").join("; ");
      } else if (body?.detail && typeof body.detail === "object" && !Array.isArray(body.detail)) {
        if (body.detail.message) detail = String(body.detail.message);
        if (body.detail.error_code) errorCode = String(body.detail.error_code);
      }
    } catch {
      // ignore non-JSON error body
    }
    throw new ApiError(res.status, detail, errorCode);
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

// --- Phase 6: AI Tutor, Lectures & Permanent Topic Chats ---

export interface AIProvenance {
  task_family: string;
  template_id: string;
  template_version: number;
  model: string;
  provider: string;
  generated_at: string;
  topic_slug: string | null;
  concept_slug: string | null;
}

export interface AITaskResponse {
  task_family: string;
  validation_status: "valid" | "invalid" | "error";
  provenance: AIProvenance;
  summary_text: string | null;
  structured_items: string[];
  error_message: string | null;
}

export interface TutorExplainRequest {
  topic_slug: string;
  concept_slug?: string | null;
  question: string;
}

export interface LectureGenerateRequest {
  topic_slug: string;
  difficulty_level: DifficultyLevel;
}

export interface GeneratedLectureResponse {
  id: string;
  topic_id: string;
  difficulty_level: string;
  content: Record<string, unknown>;
  provenance: AIProvenance;
  created_at: string;
}

export interface ConversationCreateRequest {
  topic_slug: string;
  title: string;
}

export interface ConversationResponse {
  id: string;
  topic_id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface ChatMessageCreateRequest {
  content: string;
}

export interface ChatMessageResponse {
  id: string;
  conversation_id: string;
  role: string;
  content: string;
  provenance: AIProvenance | null;
  created_at: string;
}

export interface ChatTurnResponse {
  user_message: ChatMessageResponse;
  assistant_message: ChatMessageResponse;
}

export interface ConversationSummaryResponse {
  id: string;
  conversation_id: string;
  summary_text: string;
  provenance: AIProvenance;
  created_at: string;
}

export async function explainConcept(
  payload: TutorExplainRequest,
  apiBase = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch,
): Promise<AITaskResponse> {
  return apiRequest<AITaskResponse>(
    "/api/tutor/explain",
    { method: "POST", body: JSON.stringify(payload) },
    apiBase,
    fetchFn,
  );
}

export async function generateLecture(
  payload: LectureGenerateRequest,
  apiBase = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch,
): Promise<GeneratedLectureResponse> {
  return apiRequest<GeneratedLectureResponse>(
    "/api/tutor/lectures",
    { method: "POST", body: JSON.stringify(payload) },
    apiBase,
    fetchFn,
  );
}

export async function listLectures(
  topicSlug?: string,
  apiBase = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch,
): Promise<GeneratedLectureResponse[]> {
  const query = topicSlug ? `?topic_slug=${encodeURIComponent(topicSlug)}` : "";
  return apiRequest<GeneratedLectureResponse[]>(`/api/tutor/lectures${query}`, {}, apiBase, fetchFn);
}

export async function listConversations(
  topicSlug?: string,
  apiBase = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch,
): Promise<ConversationResponse[]> {
  const query = topicSlug ? `?topic_slug=${encodeURIComponent(topicSlug)}` : "";
  return apiRequest<ConversationResponse[]>(`/api/tutor/conversations${query}`, {}, apiBase, fetchFn);
}

export async function createConversation(
  payload: ConversationCreateRequest,
  apiBase = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch,
): Promise<ConversationResponse> {
  return apiRequest<ConversationResponse>(
    "/api/tutor/conversations",
    { method: "POST", body: JSON.stringify(payload) },
    apiBase,
    fetchFn,
  );
}

export async function listConversationMessages(
  conversationId: string,
  apiBase = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch,
): Promise<ChatMessageResponse[]> {
  return apiRequest<ChatMessageResponse[]>(
    `/api/tutor/conversations/${encodeURIComponent(conversationId)}/messages`,
    {},
    apiBase,
    fetchFn,
  );
}

export async function sendConversationMessage(
  conversationId: string,
  payload: ChatMessageCreateRequest,
  apiBase = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch,
): Promise<ChatTurnResponse> {
  return apiRequest<ChatTurnResponse>(
    `/api/tutor/conversations/${encodeURIComponent(conversationId)}/messages`,
    { method: "POST", body: JSON.stringify(payload) },
    apiBase,
    fetchFn,
  );
}

export async function summarizeConversation(
  conversationId: string,
  apiBase = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch,
): Promise<ConversationSummaryResponse> {
  return apiRequest<ConversationSummaryResponse>(
    `/api/tutor/conversations/${encodeURIComponent(conversationId)}/summary`,
    { method: "POST" },
    apiBase,
    fetchFn,
  );
}

// --- Phase 7: Temporary AI Chat (Stateless / Ephemeral) ---

export interface TempChatTurn {
  role: "user" | "assistant";
  content: string;
}

export interface TempChatReplyRequest {
  topic_slug?: string | null;
  message: string;
  history: TempChatTurn[];
}

export interface TempChatExtractRequest {
  topic_slug?: string | null;
  history: TempChatTurn[];
}

export interface TempChatApproveInsightsRequest {
  topic_slug?: string | null;
  idempotency_key: string;
  insights: string[];
}

export interface TempChatApprovedEventResponse {
  id: string;
  event_type: string;
  source_module: string;
  evidence_origin: string;
  recorded_at: string;
  details: Record<string, unknown>;
}

export async function tempChatReply(
  payload: TempChatReplyRequest,
  apiBase = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch,
): Promise<AITaskResponse> {
  return apiRequest<AITaskResponse>(
    "/api/temp-chat/reply",
    { method: "POST", body: JSON.stringify(payload) },
    apiBase,
    fetchFn,
  );
}

export async function tempChatExtractInsights(
  payload: TempChatExtractRequest,
  apiBase = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch,
): Promise<AITaskResponse> {
  return apiRequest<AITaskResponse>(
    "/api/temp-chat/extract-insights",
    { method: "POST", body: JSON.stringify(payload) },
    apiBase,
    fetchFn,
  );
}

export async function tempChatApproveInsights(
  payload: TempChatApproveInsightsRequest,
  apiBase = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch,
): Promise<TempChatApprovedEventResponse> {
  return apiRequest<TempChatApprovedEventResponse>(
    "/api/temp-chat/approve-insights",
    { method: "POST", body: JSON.stringify(payload) },
    apiBase,
    fetchFn,
  );
}
