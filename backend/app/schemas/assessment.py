from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


AssessmentMode = Literal["mcq", "output_prediction"]
AssessmentScope = Literal["subtopic", "topic", "language_grand"]
QuestionSubtype = Literal["conceptual", "output_prediction"]
AssessmentStatus = Literal["in_progress", "completed", "abandoned", "expired"]
DifficultyLevel = Literal["beginner", "intermediate", "advanced"]
DifficultyMode = Literal["adaptive", "beginner", "intermediate", "advanced"]
LanguageSlug = Literal["python", "cpp", "java"]
ItemSourceType = Literal["canonical", "ai_generated"]


class AssessmentSessionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: AssessmentMode
    assessment_scope: AssessmentScope | None = None
    topic_text: str | None = Field(default=None, max_length=200)
    topic_slug: str | None = Field(default=None, max_length=120)
    subtopic_slug: str | None = Field(default=None, max_length=120)
    concept_slug: str | None = Field(default=None, max_length=120)
    conversation_id: str | None = Field(default=None, max_length=36)
    language_slug: LanguageSlug | None = None
    custom_topic_title: str | None = Field(default=None, max_length=200)
    difficulty_mode: DifficultyMode = "adaptive"
    difficulty_level: DifficultyLevel | None = None
    question_count: int | None = Field(default=None, ge=1, le=15)
    allow_ai_fallback: bool = True


class AssessmentSubmitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    idempotency_key: str = Field(min_length=1, max_length=128)
    selected_option_index: int | None = Field(default=None, ge=0, le=3)
    predicted_output: str | None = Field(default=None, max_length=2000)


class AssessmentAttemptResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    item_id: str
    submitted_answer: dict[str, Any]
    is_correct: bool
    outcome_status: Literal["correct", "incorrect"]
    feedback_text: str
    learning_event_id: str | None
    submitted_at: datetime


class AssessmentItemPublicResponse(BaseModel):
    """Server-authoritative item view: expected_answer and explanation stay hidden until answered."""

    model_config = ConfigDict(extra="forbid")

    id: str
    item_index: int
    item_type: AssessmentMode
    question_subtype: QuestionSubtype = "conceptual"
    source_type: ItemSourceType
    topic_id: str | None
    subtopic_id: str | None = None
    subtopic_slug: str | None = None
    subtopic_title: str | None = None
    concept_id: str | None
    language_slug: LanguageSlug | None
    difficulty_level: DifficultyLevel | None = None
    prompt_text: str
    code_snippet: str | None
    options: list[str] | None
    provenance: dict[str, Any]
    answered: bool
    expected_answer: dict[str, Any] | None = None
    explanation_text: str | None = None
    misconception_note: str | None = None
    attempt: AssessmentAttemptResponse | None = None


class AssessmentFeedbackMistakeItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    error_category: str
    language_slug: str | None
    occurrence_count: int
    summary_text: str


class AssessmentFeedbackNextStep(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action_label: str
    route_path: str
    description: str


class AssessmentFeedbackResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary_text: str
    recurring_mistakes: list[AssessmentFeedbackMistakeItem]
    next_steps: list[AssessmentFeedbackNextStep]


class AssessmentSessionSummaryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    assessment_mode: AssessmentMode
    assessment_scope: AssessmentScope = "topic"
    status: AssessmentStatus
    topic_id: str | None
    topic_slug: str | None
    topic_title: str | None
    subtopic_id: str | None = None
    subtopic_slug: str | None = None
    subtopic_title: str | None = None
    concept_id: str | None
    concept_slug: str | None
    conversation_id: str | None
    language_slug: LanguageSlug | None
    custom_topic_title: str | None
    difficulty_level: DifficultyLevel
    total_items: int
    answered_items: int
    correct_items: int
    score_pct: float | None
    started_at: datetime
    expires_at: datetime | None
    completed_at: datetime | None
    updated_at: datetime


class AssessmentSessionDetailResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session: AssessmentSessionSummaryResponse
    items: list[AssessmentItemPublicResponse]
    feedback: AssessmentFeedbackResponse | None = None


class AssessmentSessionListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[AssessmentSessionSummaryResponse]


class AssessmentSubmissionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    replayed: bool
    session: AssessmentSessionSummaryResponse
    item: AssessmentItemPublicResponse
    feedback: AssessmentFeedbackResponse | None = None


class RecommendedDifficultyResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    language_slug: LanguageSlug
    mode: Literal["mcq", "output_prediction", "practical"]
    scope: AssessmentScope
    topic_slug: str | None = None
    subtopic_slug: str | None = None
    recommended_difficulty: DifficultyLevel
    reason: str
