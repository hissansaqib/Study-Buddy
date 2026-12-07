from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class EvidenceRefResponse(BaseModel):
    type: str
    id: str | None = None
    label: str


class RecommendationResponse(BaseModel):
    id: str
    student_id: str
    category: str
    target_type: str
    target_id: str | None = None
    target_slug: str
    language_slug: str | None = None
    activity_type: str
    recommended_difficulty: str
    priority_score: float
    rule_id: str
    rule_version: str
    reason_summary: str
    evidence_refs: list[EvidenceRefResponse]
    status: str
    deferred_until: datetime | None = None
    created_at: datetime
    updated_at: datetime


class RecommendationListResponse(BaseModel):
    student_id: str
    rule_version: str
    refreshed_at: datetime | None = None
    items: list[RecommendationResponse]


class RecommendationActionRequest(BaseModel):
    action: Literal["accept", "dismiss", "defer", "complete"]
    defer_hours: int = Field(default=24, ge=1, le=168)


class RecommendationExplainResponse(BaseModel):
    id: str
    explanation: str
    source: Literal["ai", "deterministic_fallback"]
