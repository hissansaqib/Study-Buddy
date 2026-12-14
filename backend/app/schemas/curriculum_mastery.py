from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.analytics import AnalyticsMistakeItem

DifficultyTier = Literal["beginner", "intermediate", "advanced"]
TheorySource = Literal["none", "self_declared", "chat_studied", "chat_and_declared"]


class TierRatios(BaseModel):
    model_config = ConfigDict(extra="forbid")

    beginner: float = Field(ge=0.0, le=1.0)
    intermediate: float = Field(ge=0.0, le=1.0)
    advanced: float = Field(ge=0.0, le=1.0)


class SubtopicRoadmapItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    slug: str
    title: str
    mcq_weight: int = Field(ge=0, le=70)
    coding_weight: int = Field(ge=0, le=70)
    total_percent: float = Field(ge=0.0, le=100.0)
    theory_score: float = Field(ge=0.0, le=30.0)
    theory_max: float = 30.0
    theory_source: TheorySource
    mcq_score: float = Field(ge=0.0, le=70.0)
    coding_score: float = Field(ge=0.0, le=70.0)
    mcq_ratios: TierRatios
    coding_ratios: TierRatios
    next_mcq_difficulty: DifficultyTier
    next_coding_difficulty: DifficultyTier
    chat_turns_count: int = Field(ge=0)
    mcq_attempts_count: int = Field(ge=0)
    coding_attempts_count: int = Field(ge=0)
    last_activity_at: datetime | None = None


class TopicPrerequisiteRef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    topic_slug: str
    topic_title: str
    strength: str


class TopicRoadmapItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    slug: str
    title: str
    stage: str
    difficulty_level: str
    topic_percent: float = Field(ge=0.0, le=100.0)
    subtopics_mastered: int = Field(ge=0)
    subtopics_total: int = Field(ge=0)
    next_mcq_difficulty: DifficultyTier
    next_coding_difficulty: DifficultyTier
    prerequisites: list[TopicPrerequisiteRef] = Field(default_factory=list)
    subtopics: list[SubtopicRoadmapItem] = Field(default_factory=list)


class StageRoadmapGroup(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stage: str
    topics: list[TopicRoadmapItem] = Field(default_factory=list)


class LanguageRoadmapSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    language_slug: Literal["python", "cpp", "java"]
    language_name: str
    mastery_percent: float = Field(ge=0.0, le=100.0)
    topics_total: int = Field(ge=0)
    subtopics_total: int = Field(ge=0)
    subtopics_mastered: int = Field(ge=0)
    subtopics_in_progress: int = Field(ge=0)
    theory_avg: float = Field(ge=0.0, le=30.0)
    assessment_avg: float = Field(ge=0.0, le=70.0)


class InProgressTopicItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    language_slug: Literal["python", "cpp", "java"]
    topic_slug: str
    topic_title: str
    stage: str
    topic_percent: float = Field(ge=0.0, le=100.0)
    next_mcq_difficulty: DifficultyTier
    next_coding_difficulty: DifficultyTier
    last_activity_at: datetime | None = None


class CurriculumRoadmapOverviewResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    overall_mastery_percent: float = Field(ge=0.0, le=100.0)
    theory_avg: float = Field(ge=0.0, le=30.0)
    assessment_avg: float = Field(ge=0.0, le=70.0)
    languages: list[LanguageRoadmapSummary] = Field(default_factory=list)
    in_progress_topics: list[InProgressTopicItem] = Field(default_factory=list)
    unresolved_mistakes: list[AnalyticsMistakeItem] = Field(default_factory=list)


class LanguageRoadmapResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    language_slug: Literal["python", "cpp", "java"]
    language_name: str
    mastery_percent: float = Field(ge=0.0, le=100.0)
    subtopics_mastered: int = Field(ge=0)
    subtopics_total: int = Field(ge=0)
    theory_avg: float = Field(ge=0.0, le=30.0)
    assessment_avg: float = Field(ge=0.0, le=70.0)
    next_mcq_difficulty: DifficultyTier
    next_coding_difficulty: DifficultyTier
    stages: list[StageRoadmapGroup] = Field(default_factory=list)
