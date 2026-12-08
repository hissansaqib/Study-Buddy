from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.ai import AIProvenance
from app.schemas.revision import RevisionAISource, RevisionFallbackReason, RevisionTargetType

LanguageScope = Literal["conceptual", "python", "cpp", "java"]
PersonalizedFocusMode = Literal[
    "mistake_remediation",
    "conceptual_review",
    "practical_coding",
    "balanced_refresh",
]
PersonalizedPriorityTier = Literal[
    "recurring_mistake",
    "weak_mastery",
    "low_confidence_or_gap",
    "overdue_refresh",
    "cold_start",
]
SuppressionReason = Literal["recently_revised", "dismissed", "deferred"]


class PersonalizedEvidenceSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mastery_state: str = "insufficient_evidence"
    mastery_score: float | None = None
    confidence_score: float | None = None
    evidence_count: int = Field(default=0, ge=0)
    unresolved_mistake_count: int = Field(default=0, ge=0)


class PersonalizedRevisionItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_type: RevisionTargetType
    target_id: str
    slug: str
    title: str
    subject_slug: str | None = None
    language_scope: LanguageScope
    focus_mode: PersonalizedFocusMode
    priority_tier: PersonalizedPriorityTier
    priority_score: float = Field(ge=0.0, le=100.0)
    reason_summary: str
    reason_codes: list[str] = Field(default_factory=list)
    evidence_summary: PersonalizedEvidenceSummary
    prerequisite_hint: str | None = None
    last_revised_at: datetime | None = None
    next_recommended_after: datetime | None = None
    suppressed_reason: SuppressionReason | None = None


class PersonalizedRevisionQueueResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    generated_at: datetime
    rule_version: str = "v1"
    is_cold_start: bool = False
    cooldown_hours: int = Field(default=24, ge=1)
    items: list[PersonalizedRevisionItem] = Field(default_factory=list)
    suppressed_count: int = Field(default=0, ge=0)


class PersonalizedRevisionExplainRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_type: RevisionTargetType
    slug: str = Field(min_length=1, max_length=120, pattern=r"^[a-z0-9][a-z0-9\-]*$")
    language_scope: LanguageScope = "conceptual"
    use_ai: bool = True


class PersonalizedRevisionAIOutput(BaseModel):
    """Strict schema expected from the local LLM for personalized_revision_explain v1."""

    model_config = ConfigDict(extra="forbid")

    explanation_text: str = Field(min_length=1, max_length=1500)
    suggested_steps: list[str] = Field(min_length=1, max_length=5)


class PersonalizedRevisionExplainResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_type: RevisionTargetType
    slug: str
    language_scope: LanguageScope
    source: RevisionAISource
    is_canonical: Literal[False] = False
    explanation_text: str
    suggested_steps: list[str] = Field(default_factory=list)
    provenance: AIProvenance | None = None
    fallback_reason: RevisionFallbackReason | None = None
