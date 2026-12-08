from datetime import datetime
from pydantic import BaseModel


class SkillDimensionResponse(BaseModel):
    skill_dimension: str
    language_slug: str | None
    score: float
    confidence_score: float
    evidence_count: int
    rule_version: str
    updated_at: datetime


class LearningProfileResponse(BaseModel):
    student_id: str
    overall_progress_pct: float
    theoretical_score: float
    practical_score: float
    confidence_level: str
    derivation_status: str
    derivation_error: str | None
    rule_version: str
    last_derived_at: datetime | None
    strengths: list[str]
    weaknesses: list[str]
    skill_dimensions: list[SkillDimensionResponse]


class ConceptMasteryResponse(BaseModel):
    concept_id: str
    concept_slug: str | None = None
    concept_title: str | None = None
    language_slug: str | None
    mastery_state: str
    mastery_score: float
    confidence_score: float
    evidence_count: int
    supporting_event_ids: list[str]
    rule_version: str
    updated_at: datetime


class DerivedEvidenceSummaryResponse(BaseModel):
    id: str
    source_event_id: str
    skill_dimension: str
    classification: str
    weight: float
    confidence_status: str
    rule_version: str
    explanation_text: str
    created_at: datetime


class ConceptMasteryDetailResponse(BaseModel):
    concept_id: str
    records: list[ConceptMasteryResponse]
    supporting_evidence: list[DerivedEvidenceSummaryResponse]


class RecurringMistakeResponse(BaseModel):
    id: str
    concept_id: str | None
    language_slug: str | None
    mistake_key: str
    description: str
    occurrence_count: int
    first_seen_at: datetime
    last_seen_at: datetime
    resolved_at: datetime | None
    supporting_event_ids: list[str]
    rule_version: str


class ProfileSnapshotResponse(BaseModel):
    id: str
    snapshot_date: datetime
    milestone_reason: str
    overall_progress_pct: float
    mastered_concepts_count: int
    theoretical_score: float
    practical_score: float
    rule_version: str
    created_at: datetime
