from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.assessment import (
    AssessmentFeedbackResponse,
    AssessmentItemPublicResponse,
    AssessmentSessionSummaryResponse,
)

LanguageSlug = Literal["python", "cpp", "java"]
WeaknessScope = Literal["language", "topic", "subtopic"]
WeaknessGapType = Literal["coding_gap", "mcq_gap", "practice_gap", "theory_gap"]
WeaknessPracticeMode = Literal["mcq", "coding"]
WeaknessEmptyReason = Literal["no_activity_yet", "all_touched_topics_strong"]
DifficultyLevel = Literal["beginner", "intermediate", "advanced"]


class WeakSubtopicItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subtopic_id: str
    subtopic_slug: str
    subtopic_title: str
    topic_id: str
    topic_slug: str
    topic_title: str
    overall_mastery: float = Field(ge=0.0, le=100.0)
    theory_score: float = Field(ge=0.0, le=30.0)
    mcq_score: float = Field(ge=0.0, le=70.0)
    coding_score: float = Field(ge=0.0, le=70.0)
    coding_applicable: bool
    gap_types: list[WeaknessGapType]
    severity_score: float = Field(ge=0.0, le=100.0)
    evidence_notes: list[str]
    recommended_difficulty: DifficultyLevel


class WeaknessFilterSubtopicItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subtopic_id: str
    subtopic_slug: str
    subtopic_title: str
    overall_mastery: float = Field(ge=0.0, le=100.0)
    is_weak: bool


class WeaknessFilterTopicItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    topic_id: str
    topic_slug: str
    topic_title: str
    touched_subtopic_count: int = Field(ge=0)
    weak_subtopic_count: int = Field(ge=0)
    subtopics: list[WeaknessFilterSubtopicItem]


class WeaknessAvailableFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    topics: list[WeaknessFilterTopicItem]


class WeaknessDiagnosisResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    language_slug: LanguageSlug
    scope: WeaknessScope
    topic_slug: str | None = None
    subtopic_slug: str | None = None
    has_sufficient_data: bool
    touched_subtopic_count: int = Field(ge=0)
    empty_reason: WeaknessEmptyReason | None = None
    empty_message: str | None = None
    recommended_practice_mode: WeaknessPracticeMode
    weak_subtopics: list[WeakSubtopicItem]
    available_filters: WeaknessAvailableFilters


class WeaknessExplainRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    language_slug: LanguageSlug
    scope: WeaknessScope = "language"
    topic_slug: str | None = Field(default=None, max_length=120)
    subtopic_slug: str | None = Field(default=None, max_length=120)
    focus_subtopic_ids: list[str] | None = Field(default=None, max_length=6)


class WeaknessPracticeMCQRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    language_slug: LanguageSlug
    scope: WeaknessScope = "language"
    topic_slug: str | None = Field(default=None, max_length=120)
    subtopic_slug: str | None = Field(default=None, max_length=120)
    question_count: int = Field(default=4, ge=2, le=6)
    difficulty: DifficultyLevel | None = None


class WeaknessPracticeMCQResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session: AssessmentSessionSummaryResponse
    items: list[AssessmentItemPublicResponse]
    feedback: AssessmentFeedbackResponse | None = None
    targeted_subtopic_titles: list[str]
    weakness_focus_summary: str


class WeaknessPracticeCodingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    language_slug: LanguageSlug
    scope: WeaknessScope = "language"
    topic_slug: str | None = Field(default=None, max_length=120)
    subtopic_slug: str | None = Field(default=None, max_length=120)
    difficulty: DifficultyLevel | None = None
