from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.ai import AIProvenance, LanguageSlug

RevisionTargetType = Literal["topic", "concept"]
RevisionCatalogFilter = Literal["all", "suggested", "recent"]
RevisionSectionKey = Literal["recap", "syntax", "examples", "common_mistakes"]
RevisionAISource = Literal["ai", "deterministic_fallback"]
RevisionFallbackReason = Literal[
    "ai_disabled",
    "ai_busy",
    "ai_unavailable",
    "ai_timeout",
    "ai_invalid_output",
]


class RevisionMasterySlot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope: Literal["conceptual", "python", "cpp", "java"]
    language_slug: LanguageSlug | None = None
    mastery_state: str = "insufficient_evidence"
    mastery_score: float | None = None
    confidence_score: float | None = None
    evidence_count: int = 0
    updated_at: datetime | None = None


class RevisionRecurringMistake(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mistake_key: str
    description: str
    language_slug: LanguageSlug | None = None
    occurrence_count: int = Field(ge=1)
    last_seen_at: datetime


class RevisionPersonalizationContext(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conceptual_mastery: RevisionMasterySlot
    python_mastery: RevisionMasterySlot
    cpp_mastery: RevisionMasterySlot
    java_mastery: RevisionMasterySlot | None = None
    recurring_mistakes_conceptual: list[RevisionRecurringMistake] = Field(default_factory=list)
    recurring_mistakes_python: list[RevisionRecurringMistake] = Field(default_factory=list)
    recurring_mistakes_cpp: list[RevisionRecurringMistake] = Field(default_factory=list)
    recurring_mistakes_java: list[RevisionRecurringMistake] = Field(default_factory=list)


class RevisionCatalogItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_type: RevisionTargetType
    target_id: str
    slug: str
    title: str
    description: str
    subject_slug: str | None = None
    subject_title: str | None = None
    language_slug: LanguageSlug | None = None
    difficulty_level: str | None = None
    suggested_priority: int = Field(ge=0)
    suggestion_reason: str | None = None
    last_revised_at: datetime | None = None
    conceptual_mastery: RevisionMasterySlot
    python_mastery: RevisionMasterySlot
    cpp_mastery: RevisionMasterySlot
    java_mastery: RevisionMasterySlot | None = None


class RevisionCatalogResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[RevisionCatalogItem] = Field(default_factory=list)
    total: int = Field(ge=0)
    limit: int = Field(ge=1)
    offset: int = Field(ge=0)


class RevisionCanonicalItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content_item_id: str
    content_version_id: str
    slug: str
    content_type: str
    title: str
    language_slug: LanguageSlug | None = None
    body: dict[str, Any]


class RevisionCanonicalSections(BaseModel):
    model_config = ConfigDict(extra="forbid")

    recap: list[RevisionCanonicalItem] = Field(default_factory=list)
    syntax: list[RevisionCanonicalItem] = Field(default_factory=list)
    examples: list[RevisionCanonicalItem] = Field(default_factory=list)
    common_mistakes: list[RevisionCanonicalItem] = Field(default_factory=list)
    empty_sections: list[RevisionSectionKey] = Field(default_factory=list)


class RevisionNavLink(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_type: RevisionTargetType
    slug: str
    title: str
    language_slug: LanguageSlug | None = None
    relation: str


class RevisionNavigation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prerequisites: list[RevisionNavLink] = Field(default_factory=list)
    dependents: list[RevisionNavLink] = Field(default_factory=list)
    related_concepts: list[RevisionNavLink] = Field(default_factory=list)
    related_topics: list[RevisionNavLink] = Field(default_factory=list)


class RevisionHistorySummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    last_revised_at: datetime | None = None
    revision_count: int = Field(ge=0, default=0)
    last_assessed_at: datetime | None = None


class RevisionTargetMeta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_type: RevisionTargetType
    target_id: str
    slug: str
    title: str
    description: str
    subject_slug: str | None = None
    subject_title: str | None = None
    language_slug: LanguageSlug | None = None
    difficulty_level: str | None = None
    subtopics: list[str] = Field(default_factory=list)
    learning_objectives: list[str] = Field(default_factory=list)


class RevisionSheetResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target: RevisionTargetMeta
    canonical_sections: RevisionCanonicalSections
    personalization: RevisionPersonalizationContext
    navigation: RevisionNavigation
    history: RevisionHistorySummary


class RevisionActivityRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_type: RevisionTargetType
    slug: str = Field(min_length=1, max_length=120)
    language_slug: LanguageSlug | None = None
    sections_viewed: list[RevisionSectionKey] = Field(default_factory=list, max_length=10)
    used_ai_summary: bool = False
    duration_seconds: int | None = Field(default=None, ge=0, le=7200)
    idempotency_key: str = Field(min_length=1, max_length=128)
    occurred_at: datetime | None = None


class RevisionActivityResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["created", "replayed"]
    event_id: str
    recorded_at: datetime
    outcome_status: Literal["recorded"] = "recorded"


class RevisionAISummaryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_type: RevisionTargetType
    slug: str = Field(min_length=1, max_length=120)
    language_slug: LanguageSlug | None = None
    focus_on_mistakes: bool = True
    use_ai: bool = True


class RevisionAIOutput(BaseModel):
    """Strict schema expected from the local LLM for quick_revision_summary v1."""

    model_config = ConfigDict(extra="forbid")

    summary_text: str = Field(min_length=1, max_length=2000)
    key_points: list[str] = Field(min_length=1, max_length=8)
    mistake_reminders: list[str] = Field(default_factory=list, max_length=6)


class RevisionAISummaryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_type: RevisionTargetType
    slug: str
    source: RevisionAISource
    is_canonical: Literal[False] = False
    summary_text: str
    key_points: list[str] = Field(default_factory=list)
    mistake_reminders: list[str] = Field(default_factory=list)
    provenance: AIProvenance | None = None
    fallback_reason: RevisionFallbackReason | None = None
