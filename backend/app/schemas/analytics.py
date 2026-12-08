from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

AnalyticsWindow = Literal["7d", "30d", "90d", "all"]
AnalyticsLanguageScope = Literal["conceptual", "python", "cpp", "java"]
TrendStatus = Literal["available", "insufficient_history"]
EvidenceTrendStatus = Literal["improving", "declining", "stable", "insufficient_evidence"]


class AnalyticsSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    overall_progress_pct: float = Field(ge=0.0, le=100.0)
    topics_completed: int = Field(ge=0)
    topics_total: int = Field(ge=0)
    topic_completion_pct: float | None = None
    concepts_mastered: int = Field(ge=0)
    concepts_total: int = Field(ge=0)
    confidence_level: str
    theoretical_score: float | None = None
    practical_score: float | None = None
    theoretical_practical_gap: float | None = None


class AnalyticsActivityBucket(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bucket_label: str
    assessed_passed: int = Field(ge=0)
    assessed_failed: int = Field(ge=0)
    neutral_revision: int = Field(ge=0)
    hints: int = Field(ge=0)


class AnalyticsActivityOverview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total_events: int = Field(ge=0)
    assessed_attempts: int = Field(ge=0)
    assessed_passed: int = Field(ge=0)
    assessed_failed: int = Field(ge=0)
    pass_rate: float | None = None
    neutral_revisions: int = Field(ge=0)
    hints_requested: int = Field(ge=0)
    series: list[AnalyticsActivityBucket] = Field(default_factory=list)


class AnalyticsDimensionMetric(BaseModel):
    model_config = ConfigDict(extra="forbid")

    skill_dimension: str
    score: float
    confidence_score: float
    evidence_count: int = Field(ge=0)


class AnalyticsLanguageBreakdown(BaseModel):
    model_config = ConfigDict(extra="forbid")

    language_scope: AnalyticsLanguageScope
    assessed_concepts_count: int = Field(ge=0)
    mastered_count: int = Field(ge=0)
    developing_or_novice_count: int = Field(ge=0)
    unresolved_mistakes_count: int = Field(ge=0)
    dimensions: list[AnalyticsDimensionMetric] = Field(default_factory=list)


class AnalyticsMasteryDistribution(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mastered: int = Field(ge=0)
    proficient: int = Field(ge=0)
    developing: int = Field(ge=0)
    novice: int = Field(ge=0)
    insufficient_evidence: int = Field(ge=0)
    unassessed: int = Field(ge=0)


class AnalyticsInsightItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["skill_dimension", "concept", "recurring_mistake"]
    slug_or_key: str
    title: str
    language_scope: AnalyticsLanguageScope
    score: float | None = None
    evidence_count: int = Field(ge=0)
    detail: str


class AnalyticsMistakeItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mistake_key: str
    description: str
    concept_slug: str | None = None
    concept_title: str | None = None
    language_scope: AnalyticsLanguageScope
    occurrence_count: int = Field(ge=1)
    last_seen_at: datetime


class AnalyticsMistakesOverview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    unresolved_count: int = Field(ge=0)
    resolved_count: int = Field(ge=0)
    top_unresolved: list[AnalyticsMistakeItem] = Field(default_factory=list)


class AnalyticsSnapshotPoint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    snapshot_date: datetime
    milestone_reason: str
    overall_progress_pct: float
    mastered_concepts_count: int = Field(ge=0)
    theoretical_score: float
    practical_score: float


class AnalyticsTrendsOverview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trend_status: TrendStatus
    snapshot_count: int = Field(ge=0)
    delta_overall_pct: float | None = None
    delta_mastered_count: int | None = None
    delta_theoretical: float | None = None
    delta_practical: float | None = None
    evidence_trend: EvidenceTrendStatus
    contradiction_count: int = Field(ge=0)
    status_message: str
    snapshots: list[AnalyticsSnapshotPoint] = Field(default_factory=list)


class LearningAnalyticsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    generated_at: datetime
    window: AnalyticsWindow
    language_filter: AnalyticsLanguageScope | None = None
    summary: AnalyticsSummary
    activity: AnalyticsActivityOverview
    language_breakdown: list[AnalyticsLanguageBreakdown] = Field(default_factory=list)
    mastery_distribution: AnalyticsMasteryDistribution
    strengths: list[AnalyticsInsightItem] = Field(default_factory=list)
    improvement_areas: list[AnalyticsInsightItem] = Field(default_factory=list)
    mistakes: AnalyticsMistakesOverview
    trends: AnalyticsTrendsOverview
