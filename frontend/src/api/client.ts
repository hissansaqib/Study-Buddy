import { parseSseChunk } from "../tutorState.ts";

export type ThemePreference = "system" | "light" | "dark";
export type ExplanationStyle = "concise" | "balanced" | "detailed";
export type DifficultyLevel = "beginner" | "intermediate" | "advanced";
export type ProgrammingLanguage = "cpp" | "python" | "java";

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

export async function parseApiErrorResponse(res: Response): Promise<ApiError> {
  let detail = `HTTP ${res.status}`;
  let errorCode: string | undefined;
  let rawText = "";
  try {
    rawText = await res.text();
  } catch {
    return new ApiError(res.status, detail);
  }

  const trimmed = rawText.trim();
  if (!trimmed) {
    return new ApiError(res.status, detail);
  }

  try {
    const body = JSON.parse(trimmed) as {
      detail?:
        | string
        | { code?: string; error_code?: string; message?: string }
        | Array<{ msg?: string }>;
      message?: string;
    };
    if (typeof body?.detail === "string" && body.detail.trim()) {
      detail = body.detail.trim();
    } else if (Array.isArray(body?.detail) && body.detail.length > 0) {
      detail = body.detail.map((item) => item.msg ?? "Validation error").join("; ");
    } else if (body?.detail && typeof body.detail === "object" && !Array.isArray(body.detail)) {
      const code = body.detail.code ? String(body.detail.code) : undefined;
      const errCode = body.detail.error_code ? String(body.detail.error_code) : undefined;
      errorCode = code ?? errCode;
      if (body.detail.message && String(body.detail.message).trim()) {
        const msg = String(body.detail.message).trim();
        detail = code && !msg.includes(code) ? `${msg} (${code})` : msg;
      } else if (errorCode) {
        detail = errorCode;
      }
    } else if (typeof body?.message === "string" && body.message.trim()) {
      detail = body.message.trim();
    }
  } catch {
    if (!trimmed.startsWith("{") && !trimmed.startsWith("[") && !trimmed.startsWith("<")) {
      detail = trimmed.slice(0, 200);
    }
  }
  return new ApiError(res.status, detail, errorCode);
}

export const ASSESSMENT_CREATE_TIMEOUT_MS = 240_000;

export async function apiRequest<T>(
  path: string,
  options: RequestInit = {},
  baseUrl: string = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch,
  timeoutMs?: number
): Promise<T> {
  const controller = typeof timeoutMs === "number" && timeoutMs > 0 ? new AbortController() : null;
  const externalSignal = options.signal;
  let timedOut = false;

  if (controller && externalSignal) {
    if (externalSignal.aborted) {
      controller.abort();
    } else {
      externalSignal.addEventListener("abort", () => controller.abort(), { once: true });
    }
  }

  const timerId =
    controller && typeof timeoutMs === "number"
      ? setTimeout(() => {
          timedOut = true;
          controller.abort();
        }, timeoutMs)
      : null;

  try {
    const res = await fetchFn(`${baseUrl}${path}`, {
      ...options,
      signal: controller ? controller.signal : options.signal,
      headers: {
        "Content-Type": "application/json",
        ...(options.headers ?? {}),
      },
    });
    if (!res.ok) {
      throw await parseApiErrorResponse(res);
    }
    return (await res.json()) as T;
  } catch (err) {
    if (timedOut) {
      throw new ApiError(
        408,
        "Assessment generation timed out. Local AI took too long—please try again or choose fewer questions.",
        "request_timeout",
      );
    }
    throw err;
  } finally {
    if (timerId !== null) {
      clearTimeout(timerId);
    }
  }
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

export interface FilterSubtopicOption {
  slug: string;
  title: string;
  mcq_weight: number;
  coding_weight: number;
}

export interface FilterTopicOption {
  slug: string;
  title: string;
  language_slug: "python" | "cpp" | "java";
  stage: string;
  subtopics: FilterSubtopicOption[];
}

export interface FilterLanguageOption {
  slug: "python" | "cpp" | "java";
  name: string;
}

export interface UnifiedSubtopicOption {
  slug: string;
  title: string;
  language_subtopic_slugs: Record<string, string>;
}

export interface UnifiedTopicOption {
  concept_slug: string;
  slug: string;
  title: string;
  stage: string;
  language_topic_slugs: Record<string, string>;
  subtopics: UnifiedSubtopicOption[];
}

export interface CurriculumFilterOptionsResponse {
  languages: FilterLanguageOption[];
  topics: FilterTopicOption[];
  unified_topics?: UnifiedTopicOption[];
  general_categories?: string[];
}

export async function fetchCurriculumFilterOptions(
  apiBase = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch,
): Promise<CurriculumFilterOptionsResponse> {
  return apiRequest<CurriculumFilterOptionsResponse>(
    "/api/curriculum/filter-options",
    { method: "GET" },
    apiBase,
    fetchFn,
  );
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
  topic_slug?: string | null;
  custom_topic_title?: string | null;
  language_slug?: ProgrammingLanguage | null;
  concept_slug?: string | null;
  question: string;
}

export interface LectureGenerateRequest {
  topic_slug?: string | null;
  custom_topic_title?: string | null;
  conversation_id?: string | null;
  language_slug?: ProgrammingLanguage | null;
  difficulty_level: DifficultyLevel;
}

export interface GeneratedLectureResponse {
  id: string;
  topic_id: string | null;
  conversation_id?: string | null;
  custom_topic_title?: string | null;
  language_slug?: string | null;
  confirmed_concept_slugs?: string[];
  custom_concept_labels?: string[];
  difficulty_level: string;
  content: Record<string, unknown>;
  provenance: AIProvenance;
  created_at: string;
}

export interface ConversationCreateRequest {
  topic_slug?: string | null;
  custom_topic_title?: string | null;
  prompt?: string | null;
  title?: string | null;
  language_slug?: ProgrammingLanguage | null;
  confirmed_concept_slugs?: string[];
  custom_concept_labels?: string[];
}

export interface ConversationTagResponse {
  id: string;
  language_slug: string | null;
  topic_id: string | null;
  topic_slug: string | null;
  topic_title: string | null;
  subtopic_id: string | null;
  subtopic_slug: string | null;
  subtopic_title: string | null;
  concept_id: string | null;
  concept_slug: string | null;
  confidence: number;
  source: string;
}

export interface ConversationResponse {
  id: string;
  topic_id: string | null;
  topic_slug?: string | null;
  topic_title?: string | null;
  subtopic_id?: string | null;
  subtopic_slug?: string | null;
  subtopic_title?: string | null;
  pdf_document_id?: string | null;
  custom_topic_title?: string | null;
  language_slug?: string | null;
  general_category?: string | null;
  tags?: ConversationTagResponse[];
  title: string;
  confirmed_concept_slugs?: string[];
  suggested_concept_slugs?: string[];
  custom_concept_labels?: string[];
  created_at: string;
  updated_at: string;
}

export interface ChatMessageCreateRequest {
  content: string;
  prerequisite_instruction?: string | null;
}

export type PrerequisiteResolveAction = "teach_brief" | "teach_detailed" | "already_know" | "skip";

export interface PrerequisiteCheckRequest {
  message: string;
  language_slug?: ProgrammingLanguage | null;
  conversation_id?: string | null;
}

export interface PrerequisiteTargetTopicInfo {
  slug: string;
  title: string;
  language_slug?: string | null;
  stage: string;
}

export interface MissingPrerequisiteItem {
  slug: string;
  title: string;
  mastery_percent: number;
  required_type: string;
}

export interface CrossLanguageSatisfiedPrerequisite {
  slug: string;
  title: string;
  source_language: string;
  source_percent: number;
}

export interface PrerequisiteCheckResponse {
  should_prompt: boolean;
  target_topic: PrerequisiteTargetTopicInfo | null;
  missing_prerequisites: MissingPrerequisiteItem[];
  satisfied_via_cross_language: CrossLanguageSatisfiedPrerequisite[];
}

export interface PrerequisiteResolveRequest {
  conversation_id: string;
  target_topic_slug: string;
  prerequisite_topic_slugs: string[];
  action: PrerequisiteResolveAction;
  original_message?: string | null;
}

export interface PrerequisiteUpdatedMasteryItem {
  topic_slug: string;
  topic_title: string;
  mastery_percent: number;
}

export interface PrerequisiteResolveResponse {
  conversation_id: string;
  target_topic_slug: string;
  action: PrerequisiteResolveAction;
  resolved_prerequisites: string[];
  updated_topic_mastery: PrerequisiteUpdatedMasteryItem[];
  prompt_instruction: string | null;
  rewritten_prompt?: string | null;
  unstudied_prerequisites?: string[];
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

export interface LectureListOptions {
  topic_slug?: string;
  conversation_id?: string;
  difficulty_level?: DifficultyLevel;
}

export async function listLectures(
  optionsOrTopicSlug?: string | LectureListOptions,
  apiBase = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch,
): Promise<GeneratedLectureResponse[]> {
  const qs = new URLSearchParams();
  if (typeof optionsOrTopicSlug === "string" && optionsOrTopicSlug) {
    qs.set("topic_slug", optionsOrTopicSlug);
  } else if (optionsOrTopicSlug && typeof optionsOrTopicSlug === "object") {
    if (optionsOrTopicSlug.topic_slug) qs.set("topic_slug", optionsOrTopicSlug.topic_slug);
    if (optionsOrTopicSlug.conversation_id) qs.set("conversation_id", optionsOrTopicSlug.conversation_id);
    if (optionsOrTopicSlug.difficulty_level) qs.set("difficulty_level", optionsOrTopicSlug.difficulty_level);
  }
  const query = qs.toString();
  return apiRequest<GeneratedLectureResponse[]>(
    `/api/tutor/lectures${query ? `?${query}` : ""}`,
    {},
    apiBase,
    fetchFn,
  );
}

export type ChatTypeFilter = "all" | "tutor" | "pdf";

export interface ConversationListOptions {
  topic_slug?: string;
  subtopic_slug?: string;
  concept_slug?: string | null;
  general_category?: string | null;
  conceptSlug?: string | null;
  generalCategory?: string | null;
  chat_type?: ChatTypeFilter;
  chatType?: ChatTypeFilter;
  q?: string;
  language_slug?: ProgrammingLanguage;
  limit?: number;
  offset?: number;
}

export async function listConversations(
  optionsOrTopicSlug?: string | ConversationListOptions,
  apiBase = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch,
): Promise<ConversationResponse[]> {
  const qs = new URLSearchParams();
  if (typeof optionsOrTopicSlug === "string" && optionsOrTopicSlug) {
    qs.set("topic_slug", optionsOrTopicSlug);
  } else if (optionsOrTopicSlug && typeof optionsOrTopicSlug === "object") {
    if (optionsOrTopicSlug.topic_slug) qs.set("topic_slug", optionsOrTopicSlug.topic_slug);
    if (optionsOrTopicSlug.subtopic_slug) qs.set("subtopic_slug", optionsOrTopicSlug.subtopic_slug);
    const conceptSlug = optionsOrTopicSlug.conceptSlug ?? optionsOrTopicSlug.concept_slug;
    if (conceptSlug && conceptSlug.trim()) qs.set("concept_slug", conceptSlug.trim());
    const generalCategory = optionsOrTopicSlug.generalCategory ?? optionsOrTopicSlug.general_category;
    if (generalCategory && generalCategory.trim()) qs.set("general_category", generalCategory.trim());
    const chatType = optionsOrTopicSlug.chatType ?? optionsOrTopicSlug.chat_type;
    if (chatType && chatType !== "all") qs.set("chat_type", chatType);
    if (optionsOrTopicSlug.q && optionsOrTopicSlug.q.trim()) qs.set("q", optionsOrTopicSlug.q.trim());
    if (optionsOrTopicSlug.language_slug) qs.set("language_slug", optionsOrTopicSlug.language_slug);
    if (typeof optionsOrTopicSlug.limit === "number") qs.set("limit", String(optionsOrTopicSlug.limit));
    if (typeof optionsOrTopicSlug.offset === "number") qs.set("offset", String(optionsOrTopicSlug.offset));
  }
  const query = qs.toString();
  return apiRequest<ConversationResponse[]>(
    `/api/tutor/conversations${query ? `?${query}` : ""}`,
    {},
    apiBase,
    fetchFn,
  );
}

export async function checkTutorPrerequisites(
  payload: PrerequisiteCheckRequest,
  apiBase = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch,
): Promise<PrerequisiteCheckResponse> {
  return apiRequest<PrerequisiteCheckResponse>(
    "/api/tutor/check-prerequisites",
    { method: "POST", body: JSON.stringify(payload) },
    apiBase,
    fetchFn,
  );
}

export async function resolveTutorPrerequisites(
  payload: PrerequisiteResolveRequest,
  apiBase = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch,
): Promise<PrerequisiteResolveResponse> {
  return apiRequest<PrerequisiteResolveResponse>(
    "/api/tutor/resolve-prerequisites",
    { method: "POST", body: JSON.stringify(payload) },
    apiBase,
    fetchFn,
  );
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

export async function renameConversation(
  conversationId: string,
  title: string,
  apiBase = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch,
): Promise<ConversationResponse> {
  return apiRequest<ConversationResponse>(
    `/api/tutor/conversations/${encodeURIComponent(conversationId)}`,
    { method: "PATCH", body: JSON.stringify({ title }) },
    apiBase,
    fetchFn,
  );
}

export async function confirmConversationConcepts(
  conversationId: string,
  conceptSlugs: string[],
  apiBase = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch,
): Promise<ConversationResponse> {
  return apiRequest<ConversationResponse>(
    `/api/tutor/conversations/${encodeURIComponent(conversationId)}/confirm-concepts`,
    { method: "POST", body: JSON.stringify({ concept_slugs: conceptSlugs }) },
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
  topic_title?: string | null;
  language_slug?: ProgrammingLanguage | null;
  message: string;
  history: TempChatTurn[];
}

export interface TempChatExtractRequest {
  topic_slug?: string | null;
  topic_title?: string | null;
  language_slug?: ProgrammingLanguage | null;
  history: TempChatTurn[];
}

export interface TempChatApproveInsightsRequest {
  topic_slug?: string | null;
  topic_title?: string | null;
  language_slug?: ProgrammingLanguage | null;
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

export async function deleteConversation(
  apiBase: string,
  conversationId: string,
  fetchFn: typeof fetch = fetch,
): Promise<{ deleted: boolean }> {
  return apiRequest<{ deleted: boolean }>(
    `/api/tutor/conversations/${encodeURIComponent(conversationId)}`,
    { method: "DELETE" },
    apiBase,
    fetchFn,
  );
}

export interface SseDoneMetadata {
  message_id?: string;
  assistant_message_id?: string;
  conversation_id?: string;
  done_reason?: string;
  truncated?: boolean;
  max_output_tokens?: number;
}

export interface SseStreamCallbacks {
  onToken: (text: string) => void;
  onDone: (meta: SseDoneMetadata) => void;
  onError: (err: { error_code?: string; message: string }) => void;
}

async function consumeSseResponse(
  path: string,
  body: unknown,
  callbacks: SseStreamCallbacks,
  apiBase = DEFAULT_API_BASE,
  signal?: AbortSignal,
  fetchFn: typeof fetch = fetch,
): Promise<void> {
  const res = await fetchFn(`${apiBase}${path}`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
    },
    body: JSON.stringify(body),
    signal,
  });

  if (!res.ok) {
    const parsed = await parseApiErrorResponse(res);
    callbacks.onError({
      error_code: parsed.errorCode ?? undefined,
      message: parsed.message,
    });
    return;
  }

  if (!res.body) {
    callbacks.onError({ error_code: "stream_unavailable", message: "Streaming response body missing." });
    return;
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let doneCalled = false;

  const dispatchEvent = (evt: Record<string, unknown>) => {
    const type = evt.type;
    if (type === "token" && typeof evt.text === "string") {
      callbacks.onToken(evt.text);
    } else if (type === "done") {
      doneCalled = true;
      const doneMeta: SseDoneMetadata = {
        message_id: typeof evt.message_id === "string" ? evt.message_id : undefined,
        conversation_id: typeof evt.conversation_id === "string" ? evt.conversation_id : undefined,
      };
      if (typeof evt.assistant_message_id === "string") {
        doneMeta.assistant_message_id = evt.assistant_message_id;
      }
      if (typeof evt.done_reason === "string") {
        doneMeta.done_reason = evt.done_reason;
      }
      if (typeof evt.truncated === "boolean") {
        doneMeta.truncated = evt.truncated;
      }
      if (typeof evt.max_output_tokens === "number") {
        doneMeta.max_output_tokens = evt.max_output_tokens;
      }
      callbacks.onDone(doneMeta);
    } else if (type === "error") {
      doneCalled = true;
      callbacks.onError({
        error_code: typeof evt.error_code === "string" ? evt.error_code : undefined,
        message: typeof evt.message === "string" ? evt.message : "Local AI stream failed.",
      });
    }
  };

  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const parsed = parseSseChunk(buffer);
      buffer = parsed.remainder;
      for (const evt of parsed.events) {
        dispatchEvent(evt);
      }
    }
    buffer += decoder.decode();
    if (buffer.trim()) {
      const trailing = parseSseChunk(`${buffer}\n\n`);
      for (const evt of trailing.events) {
        dispatchEvent(evt);
      }
    }
    if (!doneCalled) {
      callbacks.onDone({});
    }
  } finally {
    if (signal?.aborted) {
      await reader.cancel().catch(() => {});
    }
    reader.releaseLock();
  }
}

export async function streamTutorMessage(
  apiBase: string,
  conversationId: string,
  message: string,
  callbacks: SseStreamCallbacks,
  signal?: AbortSignal,
  fetchFn: typeof fetch = fetch,
  prerequisiteInstruction?: string | null,
): Promise<void> {
  const payload: ChatMessageCreateRequest = {
    content: message,
    ...(prerequisiteInstruction && prerequisiteInstruction.trim()
      ? { prerequisite_instruction: prerequisiteInstruction.trim() }
      : {}),
  };
  return consumeSseResponse(
    `/api/tutor/conversations/${encodeURIComponent(conversationId)}/messages/stream`,
    payload,
    callbacks,
    apiBase,
    signal,
    fetchFn,
  );
}

export async function streamContinueTutorMessage(
  apiBase: string,
  conversationId: string,
  messageId: string,
  callbacks: SseStreamCallbacks,
  signal?: AbortSignal,
  fetchFn: typeof fetch = fetch,
): Promise<void> {
  return consumeSseResponse(
    `/api/tutor/conversations/${encodeURIComponent(conversationId)}/messages/continue/stream`,
    { message_id: messageId },
    callbacks,
    apiBase,
    signal,
    fetchFn,
  );
}

export async function streamTempChatMessage(
  apiBase: string,
  payload: TempChatReplyRequest,
  callbacks: SseStreamCallbacks,
  signal?: AbortSignal,
  fetchFn: typeof fetch = fetch,
): Promise<void> {
  return consumeSseResponse(
    "/api/temp-chat/reply/stream",
    payload,
    callbacks,
    apiBase,
    signal,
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

export interface SkillDimensionProfileItem {
  skill_dimension: string;
  language_slug: string | null;
  score: number;
  confidence_score: number;
  evidence_count: number;
  rule_version: string;
  updated_at: string;
}

export interface LearningProfileData {
  student_id: string;
  overall_progress_pct: number;
  theoretical_score: number;
  practical_score: number;
  confidence_level: string;
  derivation_status: string;
  derivation_error: string | null;
  rule_version: string;
  last_derived_at: string | null;
  strengths: string[];
  weaknesses: string[];
  skill_dimensions: SkillDimensionProfileItem[];
}

export interface ConceptMasteryItem {
  concept_id: string;
  concept_slug?: string | null;
  concept_title?: string | null;
  language_slug: string | null;
  mastery_state: string;
  mastery_score: number;
  confidence_score: number;
  evidence_count: number;
  supporting_event_ids: string[];
  rule_version: string;
  updated_at: string;
}

export interface DerivedEvidenceSummaryItem {
  id: string;
  source_event_id: string;
  skill_dimension: string;
  classification: string;
  weight: number;
  confidence_status: string;
  rule_version: string;
  explanation_text: string;
  created_at: string;
}

export interface ConceptMasteryDetailData {
  concept_id: string;
  records: ConceptMasteryItem[];
  supporting_evidence: DerivedEvidenceSummaryItem[];
}

export interface RecurringMistakeItem {
  id: string;
  concept_id: string | null;
  language_slug: string | null;
  mistake_key: string;
  description: string;
  occurrence_count: number;
  first_seen_at: string;
  last_seen_at: string;
  resolved_at: string | null;
  supporting_event_ids: string[];
  rule_version: string;
}

export interface ProfileSnapshotItem {
  id: string;
  snapshot_date: string;
  milestone_reason: string;
  overall_progress_pct: number;
  mastered_concepts_count: number;
  theoretical_score: number;
  practical_score: number;
  rule_version: string;
  created_at: string;
}

export async function getLearningProfile(
  apiBase = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch,
): Promise<LearningProfileData> {
  return apiRequest<LearningProfileData>("/api/profile", { method: "GET" }, apiBase, fetchFn);
}

export async function getProfileConcepts(
  params: { language_slug?: string; mastery_state?: string; limit?: number; offset?: number } = {},
  apiBase = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch,
): Promise<ConceptMasteryItem[]> {
  const qs = new URLSearchParams();
  if (params.language_slug) qs.set("language_slug", params.language_slug);
  if (params.mastery_state) qs.set("mastery_state", params.mastery_state);
  if (params.limit !== undefined) qs.set("limit", String(params.limit));
  if (params.offset !== undefined) qs.set("offset", String(params.offset));
  const query = qs.toString();
  return apiRequest<ConceptMasteryItem[]>(
    `/api/profile/concepts${query ? `?${query}` : ""}`,
    { method: "GET" },
    apiBase,
    fetchFn,
  );
}

export async function getProfileConceptDetail(
  conceptId: string,
  apiBase = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch,
): Promise<ConceptMasteryDetailData> {
  return apiRequest<ConceptMasteryDetailData>(
    `/api/profile/concepts/${encodeURIComponent(conceptId)}`,
    { method: "GET" },
    apiBase,
    fetchFn,
  );
}

export async function getProfileMistakes(
  limit = 50,
  offset = 0,
  apiBase = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch,
): Promise<RecurringMistakeItem[]> {
  return apiRequest<RecurringMistakeItem[]>(
    `/api/profile/mistakes?limit=${limit}&offset=${offset}`,
    { method: "GET" },
    apiBase,
    fetchFn,
  );
}

export async function getProfileHistory(
  limit = 50,
  offset = 0,
  apiBase = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch,
): Promise<ProfileSnapshotItem[]> {
  return apiRequest<ProfileSnapshotItem[]>(
    `/api/profile/history?limit=${limit}&offset=${offset}`,
    { method: "GET" },
    apiBase,
    fetchFn,
  );
}

export async function recomputeLearningProfile(
  apiBase = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch,
): Promise<LearningProfileData> {
  return apiRequest<LearningProfileData>("/api/profile/recompute", { method: "POST" }, apiBase, fetchFn);
}


export interface EvidenceRef {
  type: string;
  id: string | null;
  label: string;
}

export interface RecommendationItem {
  id: string;
  student_id: string;
  category: string;
  target_type: string;
  target_id: string | null;
  target_slug: string;
  language_slug: string | null;
  activity_type: string;
  recommended_difficulty: string;
  priority_score: number;
  rule_id: string;
  rule_version: string;
  reason_summary: string;
  evidence_refs: EvidenceRef[];
  status: string;
  deferred_until: string | null;
  created_at: string;
  updated_at: string;
}

export interface RecommendationListResponse {
  student_id: string;
  rule_version: string;
  refreshed_at: string | null;
  items: RecommendationItem[];
}

export interface RecommendationExplainResponse {
  id: string;
  explanation: string;
  source: "ai" | "deterministic_fallback";
}

async function recRequestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
  });
  if (!res.ok) {
    throw await parseApiErrorResponse(res);
  }
  return (await res.json()) as T;
}

export async function fetchRecommendations(apiBase: string): Promise<RecommendationListResponse> {
  return recRequestJson<RecommendationListResponse>(`${apiBase}/api/recommendations`);
}

export async function refreshRecommendations(apiBase: string): Promise<RecommendationListResponse> {
  return recRequestJson<RecommendationListResponse>(`${apiBase}/api/recommendations/refresh`, {
    method: "POST",
  });
}

export async function actOnRecommendation(
  apiBase: string,
  recommendationId: string,
  action: "accept" | "dismiss" | "defer" | "complete",
  deferHours = 24
): Promise<RecommendationItem> {
  return recRequestJson<RecommendationItem>(`${apiBase}/api/recommendations/${encodeURIComponent(recommendationId)}/action`, {
    method: "POST",
    body: JSON.stringify({ action, defer_hours: deferHours }),
  });
}

export async function explainRecommendation(
  apiBase: string,
  recommendationId: string
): Promise<RecommendationExplainResponse> {
  return recRequestJson<RecommendationExplainResponse>(`${apiBase}/api/recommendations/${encodeURIComponent(recommendationId)}/explain`, {
    method: "POST",
  });
}


export type HintCategory = "conceptual" | "algorithm" | "syntax" | "debugging";

export interface HintRequestPayload {
  topic_slug?: string | null;
  concept_slug?: string | null;
  language_slug?: "python" | "cpp" | "java" | null;
  category: HintCategory;
  requested_level: 1 | 2 | 3 | 4;
  confirm_solution_reveal?: boolean;
  personalized?: boolean;
  problem_prompt?: string | null;
  code_snippet?: string | null;
  error_output?: string | null;
  context_key?: string | null;
  idempotency_key?: string | null;
}

export interface HintResponse {
  hint_text: string;
  level: 1 | 2 | 3 | 4;
  category: HintCategory;
  source: "ai" | "deterministic_fallback";
  personalized: boolean;
  solution_revealed: boolean;
  warning: string | null;
  event_id: string | null;
}

export async function requestHint(
  apiBase: string,
  payload: HintRequestPayload
): Promise<HintResponse> {
  return recRequestJson<HintResponse>(`${apiBase}/api/hints/request`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}


export interface CodingLabStatusResponse {
  available: boolean;
  runtime: string | null;
  reason: string;
  status_reason?: string;
  message?: string;
  supported_languages: string[];
  missing_languages?: string[];
  limits: Record<string, unknown>;
}

export interface CodingLabExecuteRequest {
  language_slug: "python" | "cpp" | "java";
  code: string;
  stdin?: string;
  topic_slug?: string | null;
  concept_slug?: string | null;
  context_key?: string | null;
  idempotency_key?: string | null;
}

export interface CodingLabExecuteResponse {
  status: "passed" | "compile_error" | "runtime_error" | "timeout" | "sandbox_unavailable";
  stdout: string;
  stderr: string;
  exit_code: number | null;
  duration_ms: number;
  error_message: string | null;
  event_id: string | null;
}

export async function fetchCodingLabStatus(apiBase: string): Promise<CodingLabStatusResponse> {
  return recRequestJson<CodingLabStatusResponse>(`${apiBase}/api/coding-lab/status`);
}

export async function checkCodingLabSandbox(
  apiBase: string,
  fetchImpl: typeof fetch = fetch,
): Promise<CodingLabStatusResponse> {
  const res = await fetchImpl(`${apiBase}/api/coding-lab/check-sandbox`, {
    method: "POST",
  });
  if (!res.ok) {
    throw await parseApiErrorResponse(res);
  }
  return (await res.json()) as CodingLabStatusResponse;
}

export async function executeCodingLab(
  apiBase: string,
  payload: CodingLabExecuteRequest
): Promise<CodingLabExecuteResponse> {
  return recRequestJson<CodingLabExecuteResponse>(`${apiBase}/api/coding-lab/execute`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}


export interface CodeLibraryEntry {
  id: string;
  student_id: string;
  title: string;
  description: string;
  language_slug: "python" | "cpp" | "java";
  code: string;
  tags: string[];
  topic_id: string | null;
  concept_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface CodeLibraryListResponse {
  student_id: string;
  items: CodeLibraryEntry[];
}

export interface CodeLibraryEntryCreatePayload {
  title: string;
  description?: string;
  language_slug: "python" | "cpp" | "java";
  code: string;
  tags?: string[];
  topic_id?: string | null;
  concept_id?: string | null;
}

export interface CodeLibraryEntryUpdatePayload {
  title?: string;
  description?: string;
  language_slug?: "python" | "cpp" | "java";
  code?: string;
  tags?: string[];
  topic_id?: string | null;
  concept_id?: string | null;
}

export async function fetchCodeLibrary(
  apiBase: string,
  filters?: { q?: string; language_slug?: string; tag?: string; topic_id?: string; concept_id?: string }
): Promise<CodeLibraryListResponse> {
  const params = new URLSearchParams();
  if (filters?.q) params.set("q", filters.q);
  if (filters?.language_slug) params.set("language_slug", filters.language_slug);
  if (filters?.tag) params.set("tag", filters.tag);
  if (filters?.topic_id) params.set("topic_id", filters.topic_id);
  if (filters?.concept_id) params.set("concept_id", filters.concept_id);
  const qs = params.toString();
  return recRequestJson<CodeLibraryListResponse>(`${apiBase}/api/code-library${qs ? `?${qs}` : ""}`);
}

export async function createCodeLibraryEntry(
  apiBase: string,
  payload: CodeLibraryEntryCreatePayload
): Promise<CodeLibraryEntry> {
  return recRequestJson<CodeLibraryEntry>(`${apiBase}/api/code-library`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function updateCodeLibraryEntry(
  apiBase: string,
  entryId: string,
  payload: CodeLibraryEntryUpdatePayload
): Promise<CodeLibraryEntry> {
  return recRequestJson<CodeLibraryEntry>(`${apiBase}/api/code-library/${encodeURIComponent(entryId)}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export async function deleteCodeLibraryEntry(
  apiBase: string,
  entryId: string
): Promise<void> {
  const res = await fetch(`${apiBase}/api/code-library/${encodeURIComponent(entryId)}`, {
    method: "DELETE",
  });
  if (!res.ok && res.status !== 204) {
    const text = await res.text();
    throw new Error(text || `Delete failed with status ${res.status}`);
  }
}

// --- Cross-Language Learning (P13) ---

export type CrossLanguageSlug = "python" | "cpp" | "java";
export type CrossLanguageMappingStatus = "complete" | "partial" | "unmapped";
export type CrossLanguageFallbackReason =
  | "ai_disabled"
  | "ai_busy"
  | "ai_unavailable"
  | "ai_timeout"
  | "ai_invalid_output";

export interface MappedTopicSummary {
  slug: string;
  title: string;
  difficulty_level: string;
}

export interface LanguageMasterySummary {
  mastery_state: string;
  mastery_score: number;
  evidence_count: number;
}

export interface CrossLanguageConceptItem {
  id: string;
  slug: string;
  title: string;
  description: string;
  mapping_status: CrossLanguageMappingStatus;
  mapped_topics: Record<CrossLanguageSlug, MappedTopicSummary | null>;
  mastery_by_language: Record<"conceptual" | "python" | "cpp" | "java", LanguageMasterySummary>;
}

export interface CrossLanguageConceptListResponse {
  concepts: CrossLanguageConceptItem[];
}

export interface CrossLanguageComparePayload {
  concept_slug: string;
  source_language: CrossLanguageSlug;
  target_language: CrossLanguageSlug;
  use_ai?: boolean;
  difficulty?: "beginner" | "intermediate" | "advanced" | null;
  explanation_style?: "concise" | "step_by_step" | "example_first" | "analogy_rich" | null;
}

export interface CrossLanguageCommonMistake {
  title: string;
  mistake: string;
  correction: string;
}

export interface CrossLanguageDifferenceItem {
  aspect: string;
  python: string;
  cpp: string;
  java?: string;
}

export interface CrossLanguagePanel {
  language_slug: CrossLanguageSlug;
  topic_slug: string | null;
  topic_title: string | null;
  explanation: string;
  code_example: string;
  example_notes: string;
  common_mistakes: CrossLanguageCommonMistake[];
}

export interface CrossLanguageAIProvenance {
  task_family: string;
  template_id: string;
  template_version: number;
  model: string;
  provider: string;
  generated_at: string;
  topic_slug: string | null;
  concept_slug: string | null;
}

export interface CrossLanguagePersonalization {
  anchor_language: CrossLanguageSlug;
  mastery_by_language: Record<"conceptual" | "python" | "cpp" | "java", LanguageMasterySummary>;
  recurring_mistakes_by_language: Record<CrossLanguageSlug, string[]>;
  personalization_note: string;
}

export interface CrossLanguageCompareResponse {
  concept: { id: string; slug: string; title: string; description: string };
  source_language: CrossLanguageSlug;
  target_language: CrossLanguageSlug;
  mapping_status: CrossLanguageMappingStatus;
  mapping_notes: string | null;
  generation_source: "ai" | "fallback";
  fallback_reason: CrossLanguageFallbackReason | null;
  provenance: CrossLanguageAIProvenance | null;
  personalization: CrossLanguagePersonalization;
  neutral_overview: string;
  languages: Record<CrossLanguageSlug, CrossLanguagePanel>;
  syntax_differences: CrossLanguageDifferenceItem[];
  semantic_differences: CrossLanguageDifferenceItem[];
}

export async function fetchCrossLanguageConcepts(
  apiBase: string,
  filters?: { mapping_status?: CrossLanguageMappingStatus; q?: string; limit?: number; offset?: number }
): Promise<CrossLanguageConceptListResponse> {
  const params = new URLSearchParams();
  if (filters?.mapping_status) params.set("mapping_status", filters.mapping_status);
  if (filters?.q) params.set("q", filters.q);
  if (filters?.limit !== undefined) params.set("limit", String(filters.limit));
  if (filters?.offset !== undefined) params.set("offset", String(filters.offset));
  const qs = params.toString();
  return recRequestJson<CrossLanguageConceptListResponse>(
    `${apiBase}/api/cross-language/concepts${qs ? `?${qs}` : ""}`
  );
}

export async function compareCrossLanguageConcept(
  apiBase: string,
  payload: CrossLanguageComparePayload
): Promise<CrossLanguageCompareResponse> {
  if (payload.source_language === payload.target_language) {
    throw new Error("Source and target languages must be distinct (Python vs C++).");
  }
  return recRequestJson<CrossLanguageCompareResponse>(`${apiBase}/api/cross-language/compare`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

// --- WS-03: Prerequisite Readiness & Cross-Language Transfer ---

export type ReadinessState = "known" | "developing" | "insufficient_evidence" | "unknown";

export interface PrerequisiteReadinessItem {
  topic_id: string;
  topic_slug: string;
  topic_title: string;
  language_slug: string | null;
  strength: "mandatory" | "recommended";
  depth: number;
  via_topic_slug: string | null;
  readiness_state: ReadinessState;
  is_blocker: boolean;
  concept_slugs: string[];
  completed: boolean;
  evidence_count: number;
  theoretical_mastery_state: string | null;
  practical_language_mastery_state: string | null;
  explanation: string;
}

export interface TopicReadinessResponse {
  topic_slug: string;
  topic_title: string;
  language_slug: string | null;
  overall_readiness: ReadinessState;
  has_blockers: boolean;
  blocker_count: number;
  prerequisites: PrerequisiteReadinessItem[];
  summary_message: string;
}

export interface CrossLanguageTransferItem {
  concept_slug: string;
  concept_title: string;
  mapping_status: CrossLanguageMappingStatus;
  transfer_eligible: boolean;
  source_language: CrossLanguageSlug;
  target_language: CrossLanguageSlug;
  source_topic_slug: string | null;
  target_topic_slug: string | null;
  conceptual_mastery: LanguageMasterySummary;
  source_language_mastery: LanguageMasterySummary;
  target_language_mastery: LanguageMasterySummary;
  already_understood_summary: string;
  target_practice_focus: string;
  key_differences: string[];
}

export interface CrossLanguageTransferResponse {
  source_language: CrossLanguageSlug;
  target_language: CrossLanguageSlug;
  topic_slug: string | null;
  items: CrossLanguageTransferItem[];
}

export async function fetchTopicReadiness(
  topicSlug: string,
  apiBase = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch,
): Promise<TopicReadinessResponse> {
  return apiRequest<TopicReadinessResponse>(
    `/api/curriculum/topics/${encodeURIComponent(topicSlug)}/readiness`,
    {},
    apiBase,
    fetchFn,
  );
}

export async function fetchCrossLanguageTransfer(
  params: {
    target_language: CrossLanguageSlug;
    topic_slug?: string;
    concept_slug?: string;
  },
  apiBase = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch,
): Promise<CrossLanguageTransferResponse> {
  const qs = new URLSearchParams({ target_language: params.target_language });
  if (params.topic_slug) qs.set("topic_slug", params.topic_slug);
  if (params.concept_slug) qs.set("concept_slug", params.concept_slug);
  return apiRequest<CrossLanguageTransferResponse>(
    `/api/cross-language/transfer?${qs.toString()}`,
    {},
    apiBase,
    fetchFn,
  );
}

// --- Phase 14: Quick Revision ---

export type RevisionTargetType = "topic" | "concept";
export type RevisionCatalogFilter = "all" | "suggested" | "recent";
export type RevisionLanguageFilter = "conceptual" | "python" | "cpp" | "java";
export type RevisionSectionKey = "recap" | "syntax" | "examples" | "common_mistakes";
export type RevisionAISource = "ai" | "deterministic_fallback";
export type RevisionFallbackReason =
  | "ai_disabled"
  | "ai_busy"
  | "ai_unavailable"
  | "ai_timeout"
  | "ai_invalid_output";

export interface RevisionMasterySlot {
  scope: "conceptual" | "python" | "cpp" | "java";
  language_slug: "python" | "cpp" | "java" | null;
  mastery_state: string;
  mastery_score: number | null;
  confidence_score: number | null;
  evidence_count: number;
  updated_at: string | null;
}

export interface RevisionRecurringMistake {
  mistake_key: string;
  description: string;
  language_slug: "python" | "cpp" | "java" | null;
  occurrence_count: number;
  last_seen_at: string;
}

export interface RevisionPersonalizationContext {
  conceptual_mastery: RevisionMasterySlot;
  python_mastery: RevisionMasterySlot;
  cpp_mastery: RevisionMasterySlot;
  java_mastery?: RevisionMasterySlot | null;
  recurring_mistakes_conceptual: RevisionRecurringMistake[];
  recurring_mistakes_python: RevisionRecurringMistake[];
  recurring_mistakes_cpp: RevisionRecurringMistake[];
  recurring_mistakes_java?: RevisionRecurringMistake[];
}

export interface RevisionCatalogItem {
  target_type: RevisionTargetType;
  target_id: string;
  slug: string;
  title: string;
  description: string;
  subject_slug: string | null;
  subject_title: string | null;
  language_slug: "python" | "cpp" | "java" | null;
  difficulty_level: string | null;
  suggested_priority: number;
  suggestion_reason: string | null;
  last_revised_at: string | null;
  conceptual_mastery: RevisionMasterySlot;
  python_mastery: RevisionMasterySlot;
  cpp_mastery: RevisionMasterySlot;
  java_mastery?: RevisionMasterySlot | null;
}

export interface RevisionCatalogResponse {
  items: RevisionCatalogItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface RevisionCanonicalItem {
  content_item_id: string;
  content_version_id: string;
  slug: string;
  content_type: string;
  title: string;
  language_slug: "python" | "cpp" | "java" | null;
  body: Record<string, unknown>;
}

export interface RevisionCanonicalSections {
  recap: RevisionCanonicalItem[];
  syntax: RevisionCanonicalItem[];
  examples: RevisionCanonicalItem[];
  common_mistakes: RevisionCanonicalItem[];
  empty_sections: RevisionSectionKey[];
}

export interface RevisionNavLink {
  target_type: RevisionTargetType;
  slug: string;
  title: string;
  language_slug: "python" | "cpp" | "java" | null;
  relation: string;
}

export interface RevisionNavigation {
  prerequisites: RevisionNavLink[];
  dependents: RevisionNavLink[];
  related_concepts: RevisionNavLink[];
  related_topics: RevisionNavLink[];
}

export interface RevisionHistorySummary {
  last_revised_at: string | null;
  revision_count: number;
  last_assessed_at: string | null;
}

export interface RevisionTargetMeta {
  target_type: RevisionTargetType;
  target_id: string;
  slug: string;
  title: string;
  description: string;
  subject_slug: string | null;
  subject_title: string | null;
  language_slug: "python" | "cpp" | "java" | null;
  difficulty_level: string | null;
  subtopics: string[];
  learning_objectives: string[];
}

export interface RevisionSheetResponse {
  target: RevisionTargetMeta;
  canonical_sections: RevisionCanonicalSections;
  personalization: RevisionPersonalizationContext;
  navigation: RevisionNavigation;
  history: RevisionHistorySummary;
}

export interface RevisionActivityRequest {
  target_type: RevisionTargetType;
  slug: string;
  language_slug?: "python" | "cpp" | "java" | null;
  sections_viewed?: RevisionSectionKey[];
  used_ai_summary?: boolean;
  duration_seconds?: number | null;
  idempotency_key: string;
}

export interface RevisionActivityResponse {
  status: "created" | "replayed";
  event_id: string;
  recorded_at: string;
  outcome_status: "recorded";
}

export interface RevisionAISummaryRequest {
  target_type: RevisionTargetType;
  slug: string;
  language_slug?: "python" | "cpp" | "java" | null;
  focus_on_mistakes?: boolean;
  use_ai?: boolean;
}

export interface RevisionAISummaryResponse {
  target_type: RevisionTargetType;
  slug: string;
  source: RevisionAISource;
  is_canonical: false;
  summary_text: string;
  key_points: string[];
  mistake_reminders: string[];
  provenance: {
    task_family: string;
    template_id: string;
    template_version: number;
    model: string;
    provider: string;
    generated_at: string;
    topic_slug: string | null;
    concept_slug: string | null;
  } | null;
  fallback_reason: RevisionFallbackReason | null;
}

export async function fetchRevisionCatalog(
  apiBase = DEFAULT_API_BASE,
  params?: {
    subject_slug?: string;
    language_slug?: RevisionLanguageFilter;
    target_type?: RevisionTargetType;
    filter?: RevisionCatalogFilter;
    q?: string;
    limit?: number;
    offset?: number;
  }
): Promise<RevisionCatalogResponse> {
  const qs = new URLSearchParams();
  if (params?.subject_slug) qs.set("subject_slug", params.subject_slug);
  if (params?.language_slug) qs.set("language_slug", params.language_slug);
  if (params?.target_type) qs.set("target_type", params.target_type);
  if (params?.filter) qs.set("filter", params.filter);
  if (params?.q && params.q.trim()) qs.set("q", params.q.trim());
  if (typeof params?.limit === "number") qs.set("limit", String(params.limit));
  if (typeof params?.offset === "number") qs.set("offset", String(params.offset));
  const query = qs.toString();
  return recRequestJson<RevisionCatalogResponse>(
    `${apiBase}/api/revision/catalog${query ? `?${query}` : ""}`
  );
}

export async function fetchRevisionSheet(
  targetType: RevisionTargetType,
  slug: string,
  apiBase = DEFAULT_API_BASE
): Promise<RevisionSheetResponse> {
  const qs = new URLSearchParams({ target_type: targetType, slug });
  return recRequestJson<RevisionSheetResponse>(`${apiBase}/api/revision/sheet?${qs.toString()}`);
}

export async function recordRevisionActivity(
  payload: RevisionActivityRequest,
  apiBase = DEFAULT_API_BASE
): Promise<RevisionActivityResponse> {
  return recRequestJson<RevisionActivityResponse>(`${apiBase}/api/revision/activity`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function requestRevisionAISummary(
  payload: RevisionAISummaryRequest,
  apiBase = DEFAULT_API_BASE
): Promise<RevisionAISummaryResponse> {
  return recRequestJson<RevisionAISummaryResponse>(`${apiBase}/api/revision/ai-summary`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

// --- Phase 15: Personalized Revision ---

export type PersonalizedLanguageScope = "conceptual" | "python" | "cpp" | "java";
export type PersonalizedFocusMode =
  | "mistake_remediation"
  | "conceptual_review"
  | "practical_coding"
  | "balanced_refresh";
export type PersonalizedPriorityTier =
  | "recurring_mistake"
  | "weak_mastery"
  | "low_confidence_or_gap"
  | "overdue_refresh"
  | "cold_start";
export type PersonalizedSuppressionReason = "recently_revised" | "dismissed" | "deferred";

export interface PersonalizedEvidenceSummary {
  mastery_state: string;
  mastery_score: number | null;
  confidence_score: number | null;
  evidence_count: number;
  unresolved_mistake_count: number;
}

export interface PersonalizedRevisionItem {
  target_type: RevisionTargetType;
  target_id: string;
  slug: string;
  title: string;
  subject_slug: string | null;
  language_scope: PersonalizedLanguageScope;
  focus_mode: PersonalizedFocusMode;
  priority_tier: PersonalizedPriorityTier;
  priority_score: number;
  reason_summary: string;
  reason_codes: string[];
  evidence_summary: PersonalizedEvidenceSummary;
  prerequisite_hint: string | null;
  last_revised_at: string | null;
  next_recommended_after: string | null;
  suppressed_reason: PersonalizedSuppressionReason | null;
}

export interface PersonalizedRevisionQueueResponse {
  generated_at: string;
  rule_version: string;
  is_cold_start: boolean;
  cooldown_hours: number;
  items: PersonalizedRevisionItem[];
  suppressed_count: number;
}

export interface PersonalizedRevisionExplainRequest {
  target_type: RevisionTargetType;
  slug: string;
  language_scope: PersonalizedLanguageScope;
  use_ai?: boolean;
}

export interface PersonalizedRevisionExplainResponse {
  target_type: RevisionTargetType;
  slug: string;
  language_scope: PersonalizedLanguageScope;
  source: RevisionAISource;
  is_canonical: false;
  explanation_text: string;
  suggested_steps: string[];
  provenance: AIProvenance | null;
  fallback_reason: RevisionFallbackReason | null;
}

export async function fetchPersonalizedRevisionQueue(
  apiBase = DEFAULT_API_BASE,
  params?: {
    language_slug?: PersonalizedLanguageScope;
    limit?: number;
    include_suppressed?: boolean;
  }
): Promise<PersonalizedRevisionQueueResponse> {
  const qs = new URLSearchParams();
  if (params?.language_slug) qs.set("language_slug", params.language_slug);
  if (typeof params?.limit === "number") qs.set("limit", String(params.limit));
  if (typeof params?.include_suppressed === "boolean") {
    qs.set("include_suppressed", String(params.include_suppressed));
  }
  const query = qs.toString();
  return recRequestJson<PersonalizedRevisionQueueResponse>(
    `${apiBase}/api/revision/personalized/queue${query ? `?${query}` : ""}`
  );
}

export async function requestPersonalizedRevisionExplain(
  payload: PersonalizedRevisionExplainRequest,
  apiBase = DEFAULT_API_BASE
): Promise<PersonalizedRevisionExplainResponse> {
  return recRequestJson<PersonalizedRevisionExplainResponse>(
    `${apiBase}/api/revision/personalized/explain`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    }
  );
}

// --- Phase 16: Learning Analytics ---

export type AnalyticsWindow = "7d" | "30d" | "90d" | "all";
export type AnalyticsLanguageScope = "conceptual" | "python" | "cpp" | "java";
export type AnalyticsTrendStatus = "available" | "insufficient_history";
export type AnalyticsEvidenceTrendStatus =
  | "improving"
  | "declining"
  | "stable"
  | "insufficient_evidence";

export interface AnalyticsSummary {
  overall_progress_pct: number;
  topics_completed: number;
  topics_total: number;
  topic_completion_pct: number | null;
  concepts_mastered: number;
  concepts_total: number;
  confidence_level: string;
  theoretical_score: number | null;
  practical_score: number | null;
  theoretical_practical_gap: number | null;
}

export interface AnalyticsActivityBucket {
  bucket_label: string;
  assessed_passed: number;
  assessed_failed: number;
  neutral_revision: number;
  hints: number;
}

export interface AnalyticsActivityOverview {
  total_events: number;
  assessed_attempts: number;
  assessed_passed: number;
  assessed_failed: number;
  pass_rate: number | null;
  neutral_revisions: number;
  hints_requested: number;
  series: AnalyticsActivityBucket[];
}

export interface AnalyticsDimensionMetric {
  skill_dimension: string;
  score: number;
  confidence_score: number;
  evidence_count: number;
}

export interface AnalyticsLanguageBreakdown {
  language_scope: AnalyticsLanguageScope;
  assessed_concepts_count: number;
  mastered_count: number;
  developing_or_novice_count: number;
  unresolved_mistakes_count: number;
  dimensions: AnalyticsDimensionMetric[];
}

export interface AnalyticsMasteryDistribution {
  mastered: number;
  proficient: number;
  developing: number;
  novice: number;
  insufficient_evidence: number;
  unassessed: number;
}

export interface AnalyticsInsightItem {
  kind: "skill_dimension" | "concept" | "recurring_mistake";
  slug_or_key: string;
  title: string;
  language_scope: AnalyticsLanguageScope;
  score: number | null;
  evidence_count: number;
  detail: string;
}

export interface AnalyticsMistakeItem {
  mistake_key: string;
  description: string;
  concept_slug: string | null;
  concept_title: string | null;
  language_scope: AnalyticsLanguageScope;
  occurrence_count: number;
  last_seen_at: string;
}

export interface AnalyticsMistakesOverview {
  unresolved_count: number;
  resolved_count: number;
  top_unresolved: AnalyticsMistakeItem[];
}

export interface AnalyticsSnapshotPoint {
  snapshot_date: string;
  milestone_reason: string;
  overall_progress_pct: number;
  mastered_concepts_count: number;
  theoretical_score: number;
  practical_score: number;
}

export interface AnalyticsTrendsOverview {
  trend_status: AnalyticsTrendStatus;
  snapshot_count: number;
  delta_overall_pct: number | null;
  delta_mastered_count: number | null;
  delta_theoretical: number | null;
  delta_practical: number | null;
  evidence_trend: AnalyticsEvidenceTrendStatus;
  contradiction_count: number;
  status_message: string;
  snapshots: AnalyticsSnapshotPoint[];
}

export interface LearningAnalyticsResponse {
  generated_at: string;
  window: AnalyticsWindow;
  language_filter: AnalyticsLanguageScope | null;
  summary: AnalyticsSummary;
  activity: AnalyticsActivityOverview;
  language_breakdown: AnalyticsLanguageBreakdown[];
  mastery_distribution: AnalyticsMasteryDistribution;
  strengths: AnalyticsInsightItem[];
  improvement_areas: AnalyticsInsightItem[];
  mistakes: AnalyticsMistakesOverview;
  trends: AnalyticsTrendsOverview;
}

export async function fetchLearningAnalyticsOverview(
  apiBase = DEFAULT_API_BASE,
  params?: {
    window?: AnalyticsWindow;
    language_slug?: AnalyticsLanguageScope;
  }
): Promise<LearningAnalyticsResponse> {
  const qs = new URLSearchParams();
  if (params?.window) qs.set("window", params.window);
  if (params?.language_slug) qs.set("language_slug", params.language_slug);
  const query = qs.toString();
  return recRequestJson<LearningAnalyticsResponse>(
    `${apiBase}/api/analytics/overview${query ? `?${query}` : ""}`
  );
}

// --- Curriculum Mastery Roadmap (0014) ---

export type RoadmapLanguageSlug = "python" | "cpp" | "java";
export type DifficultyTier = "beginner" | "intermediate" | "advanced";
export type TheorySource = "none" | "self_declared" | "chat_studied" | "chat_and_declared";

export interface TierRatios {
  beginner: number;
  intermediate: number;
  advanced: number;
}

export interface SubtopicRoadmapItem {
  id: string;
  slug: string;
  title: string;
  mcq_weight: number;
  coding_weight: number;
  total_percent: number;
  theory_score: number;
  theory_max: number;
  theory_source: TheorySource;
  mcq_score: number;
  coding_score: number;
  mcq_ratios: TierRatios;
  coding_ratios: TierRatios;
  next_mcq_difficulty: DifficultyTier;
  next_coding_difficulty: DifficultyTier;
  chat_turns_count: number;
  mcq_attempts_count: number;
  coding_attempts_count: number;
  last_activity_at: string | null;
}

export interface TopicPrerequisiteRef {
  topic_slug: string;
  topic_title: string;
  strength: string;
}

export interface TopicRoadmapItem {
  id: string;
  slug: string;
  title: string;
  stage: string;
  difficulty_level: string;
  topic_percent: number;
  subtopics_mastered: number;
  subtopics_total: number;
  next_mcq_difficulty: DifficultyTier;
  next_coding_difficulty: DifficultyTier;
  prerequisites: TopicPrerequisiteRef[];
  subtopics: SubtopicRoadmapItem[];
}

export interface StageRoadmapGroup {
  stage: string;
  topics: TopicRoadmapItem[];
}

export interface LanguageRoadmapSummary {
  language_slug: RoadmapLanguageSlug;
  language_name: string;
  mastery_percent: number;
  topics_total: number;
  subtopics_total: number;
  subtopics_mastered: number;
  subtopics_in_progress: number;
  theory_avg: number;
  assessment_avg: number;
}

export interface InProgressTopicItem {
  language_slug: RoadmapLanguageSlug;
  topic_slug: string;
  topic_title: string;
  stage: string;
  topic_percent: number;
  next_mcq_difficulty: DifficultyTier;
  next_coding_difficulty: DifficultyTier;
  last_activity_at: string | null;
}

export interface CurriculumRoadmapOverviewResponse {
  overall_mastery_percent: number;
  theory_avg: number;
  assessment_avg: number;
  languages: LanguageRoadmapSummary[];
  in_progress_topics: InProgressTopicItem[];
  unresolved_mistakes: AnalyticsMistakeItem[];
}

export interface LanguageRoadmapResponse {
  language_slug: RoadmapLanguageSlug;
  language_name: string;
  mastery_percent: number;
  subtopics_mastered: number;
  subtopics_total: number;
  theory_avg: number;
  assessment_avg: number;
  next_mcq_difficulty: DifficultyTier;
  next_coding_difficulty: DifficultyTier;
  stages: StageRoadmapGroup[];
}

export async function fetchCurriculumRoadmap(
  apiBase = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch,
): Promise<CurriculumRoadmapOverviewResponse> {
  return apiRequest<CurriculumRoadmapOverviewResponse>(
    "/api/analytics/roadmap",
    {},
    apiBase,
    fetchFn,
  );
}

export async function fetchLanguageRoadmap(
  apiBase = DEFAULT_API_BASE,
  languageSlug: RoadmapLanguageSlug,
  fetchFn: typeof fetch = fetch,
): Promise<LanguageRoadmapResponse> {
  return apiRequest<LanguageRoadmapResponse>(
    `/api/analytics/roadmap/${encodeURIComponent(languageSlug)}`,
    {},
    apiBase,
    fetchFn,
  );
}

// --- Phase 17: Settings and Preferences ---

export interface RuntimeSettingsSummary {
  ai_provider: string;
  ai_status_code: string;
  ai_runtime_available: boolean;
  ai_model_available: boolean;
  ai_model: string;
  ai_timeout_seconds: number;
  ai_max_active: number;
  cloud_ai_fallback_enabled: false;
  has_custom_workspace_dir: boolean;
  has_custom_backup_dir: boolean;
  sandbox_available: boolean;
  sandbox_runtime: string | null;
  sandbox_isolation_enforced: true;
}

export interface LLMAvailabilityResponse {
  status_code: string;
  runtime_available: boolean;
  model_available: boolean;
  message: string;
}

export interface AIDiagnosticResponse {
  success: boolean;
  status_code: string;
  message: string;
  response_text: string | null;
  model: string | null;
  provider: string | null;
}

export interface LocalBackupResponse {
  filename: string;
  created_at_utc: string;
  size_bytes: number;
  asset_count: number;
}

export async function patchStudent(
  payload: { display_name?: string },
  baseUrl: string = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch
): Promise<StudentProfile> {
  return apiRequest<StudentProfile>(
    "/api/student",
    { method: "PATCH", body: JSON.stringify(payload) },
    baseUrl,
    fetchFn
  );
}

export async function fetchRuntimeSettings(
  baseUrl: string = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch
): Promise<RuntimeSettingsSummary> {
  return apiRequest<RuntimeSettingsSummary>("/api/settings/runtime", { method: "GET" }, baseUrl, fetchFn);
}

export async function resetStudentSettings(
  baseUrl: string = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch
): Promise<StudentSettings> {
  return apiRequest<StudentSettings>("/api/settings/reset", { method: "POST" }, baseUrl, fetchFn);
}

export async function fetchAiStatus(
  baseUrl: string = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch
): Promise<LLMAvailabilityResponse> {
  return apiRequest<LLMAvailabilityResponse>("/api/ai/status", { method: "GET" }, baseUrl, fetchFn);
}

export async function runAiDiagnosticTest(
  baseUrl: string = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch
): Promise<AIDiagnosticResponse> {
  return apiRequest<AIDiagnosticResponse>("/api/ai/test", { method: "POST" }, baseUrl, fetchFn);
}

export async function createLocalBackup(
  baseUrl: string = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch
): Promise<LocalBackupResponse> {
  return apiRequest<LocalBackupResponse>("/api/backup", { method: "POST" }, baseUrl, fetchFn);
}

// --- WS-04: Assessment Center (MCQ & Output Prediction) ---

export type AssessmentMode = "mcq" | "output_prediction";
export type AssessmentScope = "subtopic" | "topic" | "language_grand";
export type DifficultyMode = "adaptive" | "beginner" | "intermediate" | "advanced";
export type AssessmentStatus = "in_progress" | "completed" | "abandoned" | "expired";
export type AssessmentItemSourceType = "canonical" | "ai_generated";

export interface AssessmentSessionCreateRequest {
  mode: AssessmentMode;
  assessment_scope?: AssessmentScope | null;
  topic_text?: string | null;
  topic_slug?: string | null;
  subtopic_slug?: string | null;
  concept_slug?: string | null;
  conversation_id?: string | null;
  language_slug?: "python" | "cpp" | "java" | null;
  custom_topic_title?: string | null;
  difficulty_mode?: DifficultyMode;
  difficulty_level?: DifficultyLevel;
  question_count?: number;
  allow_ai_fallback?: boolean;
}

export interface RecommendedDifficultyResponse {
  language_slug: "python" | "cpp" | "java";
  mode: "mcq" | "output_prediction" | "practical";
  scope: AssessmentScope;
  topic_slug: string | null;
  subtopic_slug: string | null;
  recommended_difficulty: DifficultyLevel;
  reason: string;
}

export async function fetchRecommendedDifficulty(
  params: {
    language_slug: "python" | "cpp" | "java";
    mode?: "mcq" | "output_prediction" | "practical";
    topic_slug?: string | null;
    subtopic_slug?: string | null;
    scope?: AssessmentScope | null;
  },
  baseUrl: string = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch,
): Promise<RecommendedDifficultyResponse> {
  const qs = new URLSearchParams();
  qs.set("language_slug", params.language_slug);
  if (params.mode) qs.set("mode", params.mode);
  if (params.topic_slug) qs.set("topic_slug", params.topic_slug);
  if (params.subtopic_slug) qs.set("subtopic_slug", params.subtopic_slug);
  if (params.scope) qs.set("scope", params.scope);
  return apiRequest<RecommendedDifficultyResponse>(
    `/api/assessments/recommended-difficulty?${qs.toString()}`,
    { method: "GET" },
    baseUrl,
    fetchFn,
  );
}

export interface AssessmentSubmitRequest {
  idempotency_key: string;
  selected_option_index?: number | null;
  predicted_output?: string | null;
}

export interface AssessmentAttemptResponse {
  id: string;
  item_id: string;
  submitted_answer: Record<string, unknown>;
  is_correct: boolean;
  outcome_status: "correct" | "incorrect";
  feedback_text: string;
  learning_event_id: string | null;
  submitted_at: string;
}

export interface AssessmentItemPublicResponse {
  id: string;
  item_index: number;
  item_type: AssessmentMode;
  question_subtype?: "conceptual" | "output_prediction";
  source_type: AssessmentItemSourceType;
  topic_id: string | null;
  subtopic_id?: string | null;
  subtopic_slug?: string | null;
  subtopic_title?: string | null;
  concept_id: string | null;
  language_slug: "python" | "cpp" | "java" | null;
  difficulty_level?: DifficultyLevel | null;
  prompt_text: string;
  code_snippet: string | null;
  options: string[] | null;
  provenance: Record<string, unknown>;
  answered: boolean;
  expected_answer: Record<string, unknown> | null;
  explanation_text: string | null;
  misconception_note: string | null;
  attempt: AssessmentAttemptResponse | null;
}

export interface AssessmentFeedbackMistakeItem {
  error_category: string;
  language_slug: string | null;
  occurrence_count: number;
  summary_text: string;
}

export interface AssessmentFeedbackNextStep {
  action_label: string;
  route_path: string;
  description: string;
}

export interface AssessmentFeedbackResponse {
  summary_text: string;
  recurring_mistakes: AssessmentFeedbackMistakeItem[];
  next_steps: AssessmentFeedbackNextStep[];
}

export interface AssessmentSessionSummaryResponse {
  id: string;
  assessment_mode: AssessmentMode;
  assessment_scope?: AssessmentScope;
  status: AssessmentStatus;
  topic_id: string | null;
  topic_slug: string | null;
  topic_title: string | null;
  subtopic_id?: string | null;
  subtopic_slug?: string | null;
  subtopic_title?: string | null;
  concept_id: string | null;
  concept_slug: string | null;
  conversation_id: string | null;
  language_slug: "python" | "cpp" | "java" | null;
  custom_topic_title: string | null;
  difficulty_level: DifficultyLevel;
  total_items: number;
  answered_items: number;
  correct_items: number;
  score_pct: number | null;
  started_at: string;
  expires_at: string | null;
  completed_at: string | null;
  updated_at: string;
}

export interface AssessmentSessionDetailResponse {
  session: AssessmentSessionSummaryResponse;
  items: AssessmentItemPublicResponse[];
  feedback: AssessmentFeedbackResponse | null;
}

export interface AssessmentSessionListResponse {
  items: AssessmentSessionSummaryResponse[];
}

export interface AssessmentSubmissionResponse {
  replayed: boolean;
  session: AssessmentSessionSummaryResponse;
  item: AssessmentItemPublicResponse;
  feedback: AssessmentFeedbackResponse | null;
}

export async function createAssessmentSession(
  payload: AssessmentSessionCreateRequest,
  baseUrl: string = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch,
  timeoutMs: number = ASSESSMENT_CREATE_TIMEOUT_MS,
): Promise<AssessmentSessionDetailResponse> {
  return apiRequest<AssessmentSessionDetailResponse>(
    "/api/assessments/sessions",
    { method: "POST", body: JSON.stringify(payload) },
    baseUrl,
    fetchFn,
    timeoutMs,
  );
}

export async function listAssessmentSessions(
  limit: number = 20,
  baseUrl: string = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch,
): Promise<AssessmentSessionListResponse> {
  return apiRequest<AssessmentSessionListResponse>(
    `/api/assessments/sessions?limit=${encodeURIComponent(String(limit))}`,
    { method: "GET" },
    baseUrl,
    fetchFn,
  );
}

export async function fetchAssessmentSession(
  sessionId: string,
  baseUrl: string = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch,
): Promise<AssessmentSessionDetailResponse> {
  return apiRequest<AssessmentSessionDetailResponse>(
    `/api/assessments/sessions/${encodeURIComponent(sessionId)}`,
    { method: "GET" },
    baseUrl,
    fetchFn,
  );
}

export async function submitAssessmentAnswer(
  sessionId: string,
  itemId: string,
  payload: AssessmentSubmitRequest,
  baseUrl: string = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch,
): Promise<AssessmentSubmissionResponse> {
  return apiRequest<AssessmentSubmissionResponse>(
    `/api/assessments/sessions/${encodeURIComponent(sessionId)}/items/${encodeURIComponent(itemId)}/submit`,
    { method: "POST", body: JSON.stringify(payload) },
    baseUrl,
    fetchFn,
  );
}

export async function completeAssessmentSession(
  sessionId: string,
  baseUrl: string = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch,
): Promise<AssessmentSessionDetailResponse> {
  return apiRequest<AssessmentSessionDetailResponse>(
    `/api/assessments/sessions/${encodeURIComponent(sessionId)}/complete`,
    { method: "POST" },
    baseUrl,
    fetchFn,
  );
}

// --- WS-05: Practical Coding Challenges ---

export interface VisibleTestCaseResponse {
  id: string;
  stdin: string;
  expected_stdout: string;
  description: string;
}

export interface PracticalChallengeSummaryResponse {
  slug: string;
  title: string;
  topic_slug: string | null;
  topic_title: string | null;
  concept_slug: string | null;
  language_slug: "python" | "cpp" | "java";
  difficulty_level: string;
  visible_test_count: number;
  hidden_test_count: number;
  latest_status: string | null;
}

export interface PracticalChallengeListResponse {
  sandbox_available: boolean;
  sandbox_reason: string;
  sandbox_limits: Record<string, unknown>;
  items: PracticalChallengeSummaryResponse[];
}

export interface LogicReviewResponse {
  partial_credit_percent: number;
  syntax_deduction_percent: number;
  logic_score_percent: number;
  error_severity: "minor_syntax" | "major_syntax" | "logic_flaw";
  feedback: string;
}

export interface ChallengeSessionCreateRequest {
  topic_text?: string | null;
  challenge_slug?: string | null;
  topic_slug?: string | null;
  subtopic_slug?: string | null;
  language_slug?: "python" | "cpp" | "java" | null;
  difficulty_mode?: DifficultyMode;
  difficulty_level?: DifficultyLevel;
  conversation_id?: string | null;
}

export interface ChallengeSubmitRequest {
  idempotency_key: string;
  code: string;
}

export interface VisibleTestResultResponse {
  test_id: string;
  passed: boolean;
  stdin: string;
  expected_stdout: string;
  actual_stdout: string;
  stderr: string;
  status: string;
  duration_ms: number;
}

export interface ChallengeAttemptResponse {
  id: string;
  status: "passed" | "failed" | "draft_unexecuted";
  is_correct: boolean;
  visible_results: VisibleTestResultResponse[];
  visible_passed: number;
  visible_total: number;
  hidden_passed: number;
  hidden_total: number;
  feedback_text: string;
  partial_credit_percent?: number | null;
  logic_review?: LogicReviewResponse | null;
  learning_event_id: string | null;
  submitted_at: string;
}

export interface ChallengeSessionDetailResponse {
  session_id: string;
  status: AssessmentStatus;
  source_type?: AssessmentItemSourceType;
  challenge_slug: string;
  title: string;
  custom_topic_title?: string | null;
  instructions: string;
  constraints: string;
  starter_code: string;
  language_slug: "python" | "cpp" | "java";
  topic_slug: string | null;
  topic_title?: string | null;
  subtopic_slug?: string | null;
  subtopic_title?: string | null;
  concept_slug: string | null;
  difficulty_level: string;
  visible_tests: VisibleTestCaseResponse[];
  hidden_test_count: number;
  sandbox_available: boolean;
  sandbox_reason: string;
  sandbox_message?: string | null;
  sandbox_limits: Record<string, unknown>;
  attempts: ChallengeAttemptResponse[];
}

export interface ChallengeSubmitResponse {
  replayed: boolean;
  session_status: AssessmentStatus;
  sandbox_unavailable: boolean;
  attempt: ChallengeAttemptResponse;
}

export async function listPracticalChallenges(
  params: { topicSlug?: string | null; languageSlug?: "python" | "cpp" | "java" | null } = {},
  baseUrl: string = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch,
): Promise<PracticalChallengeListResponse> {
  const qs = new URLSearchParams();
  if (params.topicSlug) qs.set("topic_slug", params.topicSlug);
  if (params.languageSlug) qs.set("language_slug", params.languageSlug);
  const query = qs.toString();
  return apiRequest<PracticalChallengeListResponse>(
    `/api/challenges${query ? `?${query}` : ""}`,
    { method: "GET" },
    baseUrl,
    fetchFn,
  );
}

export async function createChallengeSession(
  payload: ChallengeSessionCreateRequest,
  baseUrl: string = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch,
  timeoutMs: number = ASSESSMENT_CREATE_TIMEOUT_MS,
): Promise<ChallengeSessionDetailResponse> {
  return apiRequest<ChallengeSessionDetailResponse>(
    "/api/challenges/sessions",
    { method: "POST", body: JSON.stringify(payload) },
    baseUrl,
    fetchFn,
    timeoutMs,
  );
}

export async function fetchChallengeSession(
  sessionId: string,
  baseUrl: string = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch,
): Promise<ChallengeSessionDetailResponse> {
  return apiRequest<ChallengeSessionDetailResponse>(
    `/api/challenges/sessions/${encodeURIComponent(sessionId)}`,
    { method: "GET" },
    baseUrl,
    fetchFn,
  );
}

export async function submitChallengeSolution(
  sessionId: string,
  payload: ChallengeSubmitRequest,
  baseUrl: string = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch,
): Promise<ChallengeSubmitResponse> {
  return apiRequest<ChallengeSubmitResponse>(
    `/api/challenges/sessions/${encodeURIComponent(sessionId)}/submit`,
    { method: "POST", body: JSON.stringify(payload) },
    baseUrl,
    fetchFn,
  );
}

export interface ConversationRevisionResponse {
  conversation_id: string;
  markdown: string;
  generated_at: string;
  source: "ai" | "deterministic_fallback";
  message_count: number;
}

export async function generateConversationRevision(
  baseUrl: string = DEFAULT_API_BASE,
  conversationId: string,
  fetchFn: typeof fetch = fetch,
): Promise<ConversationRevisionResponse> {
  return apiRequest<ConversationRevisionResponse>(
    `/api/tutor/conversations/${encodeURIComponent(conversationId)}/revision`,
    { method: "POST" },
    baseUrl,
    fetchFn,
  );
}

// --- PDF Study Workspace ---

export type PdfSummaryStatus = "pending" | "processing" | "ready" | "failed" | "interrupted";

export interface PdfQuotaSummary {
  used_bytes: number;
  quota_bytes: number;
  max_file_bytes: number;
}

export interface PdfDocumentSummary {
  id: string;
  title: string;
  original_filename: string;
  content_type: string;
  file_size_bytes: number;
  sha256_hex: string;
  page_count: number;
  extracted_text_chars: number;
  ai_summary: string | null;
  summary_status: PdfSummaryStatus;
  summary_error: string | null;
  conversation_id: string | null;
  language_slug?: string | null;
  general_category?: string | null;
  tags?: ConversationTagResponse[];
  created_at: string;
  updated_at: string;
}

export type PdfDocumentDetail = PdfDocumentSummary;

export interface PdfListResponse {
  items: PdfDocumentSummary[];
  quota: PdfQuotaSummary;
}

export async function uploadPdf(
  apiBase: string = DEFAULT_API_BASE,
  file: File | Blob,
  title?: string,
  fetchFn: typeof fetch = fetch,
): Promise<PdfDocumentDetail> {
  const formData = new FormData();
  formData.append("file", file);
  if (title && title.trim()) {
    formData.append("title", title.trim());
  }
  const res = await fetchFn(`${apiBase}/api/pdfs/upload`, {
    method: "POST",
    body: formData,
  });
  if (!res.ok) {
    throw await parseApiErrorResponse(res);
  }
  return (await res.json()) as PdfDocumentDetail;
}

export async function fetchPdfs(
  apiBase: string = DEFAULT_API_BASE,
  q?: string,
  fetchFn: typeof fetch = fetch,
): Promise<PdfListResponse> {
  const qs = new URLSearchParams();
  if (q && q.trim()) {
    qs.set("q", q.trim());
  }
  const query = qs.toString();
  return apiRequest<PdfListResponse>(
    `/api/pdfs${query ? `?${query}` : ""}`,
    { method: "GET" },
    apiBase,
    fetchFn,
  );
}

export async function fetchPdfDetail(
  apiBase: string = DEFAULT_API_BASE,
  pdfId: string,
  fetchFn: typeof fetch = fetch,
): Promise<PdfDocumentDetail> {
  return apiRequest<PdfDocumentDetail>(
    `/api/pdfs/${encodeURIComponent(pdfId)}`,
    { method: "GET" },
    apiBase,
    fetchFn,
  );
}

export async function fetchPdfBlobUrl(
  apiBase: string = DEFAULT_API_BASE,
  pdfId: string,
  signal?: AbortSignal,
  fetchFn: typeof fetch = fetch,
): Promise<string> {
  const res = await fetchFn(`${apiBase}/api/pdfs/${encodeURIComponent(pdfId)}/file`, {
    method: "GET",
    signal,
  });
  if (!res.ok) {
    throw await parseApiErrorResponse(res);
  }
  const blob = await res.blob();
  return URL.createObjectURL(blob);
}

export async function retryPdfSummary(
  apiBase: string = DEFAULT_API_BASE,
  pdfId: string,
  fetchFn: typeof fetch = fetch,
): Promise<PdfDocumentDetail> {
  return apiRequest<PdfDocumentDetail>(
    `/api/pdfs/${encodeURIComponent(pdfId)}/summarize`,
    { method: "POST" },
    apiBase,
    fetchFn,
  );
}

export async function deletePdf(
  apiBase: string = DEFAULT_API_BASE,
  pdfId: string,
  fetchFn: typeof fetch = fetch,
): Promise<{ deleted: boolean }> {
  return apiRequest<{ deleted: boolean }>(
    `/api/pdfs/${encodeURIComponent(pdfId)}`,
    { method: "DELETE" },
    apiBase,
    fetchFn,
  );
}


// --- Weakness Lab ---

export type WeaknessLanguageSlug = "python" | "cpp" | "java";
export type WeaknessScope = "language" | "topic" | "subtopic";
export type WeaknessGapType = "coding_gap" | "mcq_gap" | "practice_gap" | "theory_gap";
export type WeaknessPracticeMode = "mcq" | "coding";
export type WeaknessEmptyReason = "no_activity_yet" | "all_touched_topics_strong";

export interface WeakSubtopicItem {
  subtopic_id: string;
  subtopic_slug: string;
  subtopic_title: string;
  topic_id: string;
  topic_slug: string;
  topic_title: string;
  overall_mastery: number;
  theory_score: number;
  mcq_score: number;
  coding_score: number;
  coding_applicable: boolean;
  gap_types: WeaknessGapType[];
  severity_score: number;
  evidence_notes: string[];
  recommended_difficulty: DifficultyLevel;
}

export interface WeaknessFilterSubtopicItem {
  subtopic_id: string;
  subtopic_slug: string;
  subtopic_title: string;
  overall_mastery: number;
  is_weak: boolean;
}

export interface WeaknessFilterTopicItem {
  topic_id: string;
  topic_slug: string;
  topic_title: string;
  touched_subtopic_count: number;
  weak_subtopic_count: number;
  subtopics: WeaknessFilterSubtopicItem[];
}

export interface WeaknessAvailableFilters {
  topics: WeaknessFilterTopicItem[];
}

export interface WeaknessDiagnosisResponse {
  language_slug: WeaknessLanguageSlug;
  scope: WeaknessScope;
  topic_slug: string | null;
  subtopic_slug: string | null;
  has_sufficient_data: boolean;
  touched_subtopic_count: number;
  empty_reason: WeaknessEmptyReason | null;
  empty_message: string | null;
  recommended_practice_mode: WeaknessPracticeMode;
  weak_subtopics: WeakSubtopicItem[];
  available_filters: WeaknessAvailableFilters;
}

export interface WeaknessExplainRequest {
  language_slug: WeaknessLanguageSlug;
  scope?: WeaknessScope;
  topic_slug?: string | null;
  subtopic_slug?: string | null;
  focus_subtopic_ids?: string[] | null;
}

export interface WeaknessPracticeMCQRequest {
  language_slug: WeaknessLanguageSlug;
  scope?: WeaknessScope;
  topic_slug?: string | null;
  subtopic_slug?: string | null;
  question_count?: number;
  difficulty?: DifficultyLevel | null;
}

export interface WeaknessPracticeMCQResponse {
  session: AssessmentSessionSummaryResponse;
  items: AssessmentItemPublicResponse[];
  feedback: AssessmentFeedbackResponse | null;
  targeted_subtopic_titles: string[];
  weakness_focus_summary: string;
}

export interface WeaknessPracticeCodingRequest {
  language_slug: WeaknessLanguageSlug;
  scope?: WeaknessScope;
  topic_slug?: string | null;
  subtopic_slug?: string | null;
  difficulty?: DifficultyLevel | null;
}

export function buildWeaknessDiagnosisPath(params: {
  language_slug: WeaknessLanguageSlug;
  scope?: WeaknessScope;
  topic_slug?: string | null;
  subtopic_slug?: string | null;
}): string {
  const sp = new URLSearchParams();
  sp.set("language_slug", params.language_slug);
  sp.set("scope", params.scope ?? "language");
  if (params.topic_slug) {
    sp.set("topic_slug", params.topic_slug);
  }
  if (params.subtopic_slug) {
    sp.set("subtopic_slug", params.subtopic_slug);
  }
  return `/api/weakness/diagnosis?${sp.toString()}`;
}

export async function fetchWeaknessDiagnosis(
  apiBase: string = DEFAULT_API_BASE,
  params: {
    language_slug: WeaknessLanguageSlug;
    scope?: WeaknessScope;
    topic_slug?: string | null;
    subtopic_slug?: string | null;
  },
  fetchFn: typeof fetch = fetch,
): Promise<WeaknessDiagnosisResponse> {
  return apiRequest<WeaknessDiagnosisResponse>(
    buildWeaknessDiagnosisPath(params),
    { method: "GET" },
    apiBase,
    fetchFn,
  );
}

export async function streamWeaknessExplanation(
  apiBase: string = DEFAULT_API_BASE,
  payload: WeaknessExplainRequest,
  callbacks: SseStreamCallbacks,
  signal?: AbortSignal,
  fetchFn: typeof fetch = fetch,
): Promise<void> {
  return consumeSseResponse(
    "/api/weakness/explain/stream",
    payload,
    callbacks,
    apiBase,
    signal,
    fetchFn,
  );
}

export async function createWeaknessMcqPractice(
  apiBase: string = DEFAULT_API_BASE,
  payload: WeaknessPracticeMCQRequest,
  fetchFn: typeof fetch = fetch,
  timeoutMs: number = ASSESSMENT_CREATE_TIMEOUT_MS,
): Promise<WeaknessPracticeMCQResponse> {
  return apiRequest<WeaknessPracticeMCQResponse>(
    "/api/weakness/practice/mcq",
    { method: "POST", body: JSON.stringify(payload) },
    apiBase,
    fetchFn,
    timeoutMs,
  );
}

export async function createWeaknessCodingPractice(
  apiBase: string = DEFAULT_API_BASE,
  payload: WeaknessPracticeCodingRequest,
  fetchFn: typeof fetch = fetch,
  timeoutMs: number = ASSESSMENT_CREATE_TIMEOUT_MS,
): Promise<ChallengeSessionDetailResponse> {
  return apiRequest<ChallengeSessionDetailResponse>(
    "/api/weakness/practice/coding",
    { method: "POST", body: JSON.stringify(payload) },
    apiBase,
    fetchFn,
    timeoutMs,
  );
}
