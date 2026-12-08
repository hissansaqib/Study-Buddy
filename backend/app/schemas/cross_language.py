from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.ai import AIProvenance, LanguageSlug

MappingStatus = Literal["complete", "partial", "unmapped"]
GenerationSource = Literal["ai", "fallback"]
FallbackReason = Literal[
    "ai_disabled",
    "ai_busy",
    "ai_unavailable",
    "ai_timeout",
    "ai_invalid_output",
]
MasteryScope = Literal["conceptual", "python", "cpp"]
DifficultyLevel = Literal["beginner", "intermediate", "advanced"]
ExplanationStyle = Literal["concise", "step_by_step", "example_first", "analogy_rich"]

CONCEPT_SLUG_PATTERN = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"


class CrossLanguageCompareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    concept_slug: str = Field(min_length=1, max_length=120, pattern=CONCEPT_SLUG_PATTERN)
    source_language: LanguageSlug = "python"
    target_language: LanguageSlug = "cpp"
    use_ai: bool = True
    difficulty: DifficultyLevel | None = None
    explanation_style: ExplanationStyle | None = None

    @model_validator(mode="after")
    def _validate_distinct_languages(self) -> "CrossLanguageCompareRequest":
        if self.source_language == self.target_language:
            raise ValueError("source_language and target_language must be distinct.")
        return self


class MappedTopicSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slug: str = Field(min_length=1, max_length=120)
    title: str = Field(min_length=1, max_length=200)
    difficulty_level: str = Field(min_length=1, max_length=32)


class LanguageMasterySummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mastery_state: str = Field(default="insufficient_evidence", min_length=1, max_length=32)
    mastery_score: float = Field(default=0.0, ge=0.0, le=1.0)
    evidence_count: int = Field(default=0, ge=0)


class ConceptSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=36)
    slug: str = Field(min_length=1, max_length=120)
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=2000)


class ConceptListItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=36)
    slug: str = Field(min_length=1, max_length=120)
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=2000)
    mapping_status: MappingStatus
    mapped_topics: dict[LanguageSlug, MappedTopicSummary | None]
    mastery_by_language: dict[MasteryScope, LanguageMasterySummary]


class CrossLanguageConceptListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    concepts: list[ConceptListItem]


class CommonMistakeItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    mistake: str = Field(min_length=1, max_length=1000)
    correction: str = Field(min_length=1, max_length=1000)


class DifferenceItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    aspect: str = Field(min_length=1, max_length=120)
    python: str = Field(min_length=1, max_length=1000)
    cpp: str = Field(min_length=1, max_length=1000)


class LanguageComparisonPanel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    language_slug: LanguageSlug
    topic_slug: str | None = Field(default=None, max_length=120)
    topic_title: str | None = Field(default=None, max_length=200)
    explanation: str = Field(min_length=1, max_length=4000)
    code_example: str = Field(min_length=1, max_length=4000)
    example_notes: str = Field(min_length=1, max_length=2000)
    common_mistakes: list[CommonMistakeItem] = Field(default_factory=list, max_length=10)


class CrossLanguageAIOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_family: Literal["cross_language_explanation"]
    neutral_overview: str = Field(min_length=1, max_length=4000)
    python_explanation: str = Field(min_length=1, max_length=4000)
    python_code_example: str = Field(min_length=1, max_length=4000)
    python_example_notes: str = Field(min_length=1, max_length=2000)
    python_common_mistakes: list[CommonMistakeItem] = Field(default_factory=list, max_length=10)
    cpp_explanation: str = Field(min_length=1, max_length=4000)
    cpp_code_example: str = Field(min_length=1, max_length=4000)
    cpp_example_notes: str = Field(min_length=1, max_length=2000)
    cpp_common_mistakes: list[CommonMistakeItem] = Field(default_factory=list, max_length=10)
    syntax_differences: list[DifferenceItem] = Field(default_factory=list, max_length=15)
    semantic_differences: list[DifferenceItem] = Field(default_factory=list, max_length=15)


class CrossLanguageTransferItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    concept_slug: str = Field(min_length=1, max_length=120)
    concept_title: str = Field(min_length=1, max_length=200)
    mapping_status: MappingStatus
    transfer_eligible: bool
    source_language: LanguageSlug
    target_language: LanguageSlug
    source_topic_slug: str | None = None
    target_topic_slug: str | None = None
    conceptual_mastery: LanguageMasterySummary
    source_language_mastery: LanguageMasterySummary
    target_language_mastery: LanguageMasterySummary
    already_understood_summary: str
    target_practice_focus: str
    key_differences: list[str] = Field(default_factory=list)


class CrossLanguageTransferResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_language: LanguageSlug
    target_language: LanguageSlug
    topic_slug: str | None = None
    items: list[CrossLanguageTransferItem] = Field(default_factory=list)


class PersonalizationContextSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    anchor_language: LanguageSlug
    mastery_by_language: dict[MasteryScope, LanguageMasterySummary]
    recurring_mistakes_by_language: dict[LanguageSlug, list[str]]
    personalization_note: str = Field(min_length=1, max_length=1000)


class CrossLanguageCompareResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    concept: ConceptSummary
    source_language: LanguageSlug
    target_language: LanguageSlug
    mapping_status: MappingStatus
    mapping_notes: str | None = Field(default=None, max_length=1000)
    generation_source: GenerationSource
    fallback_reason: FallbackReason | None = None
    provenance: AIProvenance | None = None
    personalization: PersonalizationContextSummary
    neutral_overview: str = Field(min_length=1, max_length=4000)
    languages: dict[LanguageSlug, LanguageComparisonPanel]
    syntax_differences: list[DifferenceItem] = Field(default_factory=list, max_length=15)
    semantic_differences: list[DifferenceItem] = Field(default_factory=list, max_length=15)


class CrossLanguageTransferItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    concept_slug: str = Field(min_length=1, max_length=120)
    concept_title: str = Field(min_length=1, max_length=200)
    mapping_status: MappingStatus
    transfer_eligible: bool
    source_language: LanguageSlug
    target_language: LanguageSlug
    source_topic_slug: str | None = None
    target_topic_slug: str | None = None
    conceptual_mastery: LanguageMasterySummary
    source_language_mastery: LanguageMasterySummary
    target_language_mastery: LanguageMasterySummary
    already_understood_summary: str
    target_practice_focus: str
    key_differences: list[str] = Field(default_factory=list)


class CrossLanguageTransferResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_language: LanguageSlug
    target_language: LanguageSlug
    topic_slug: str | None = None
    items: list[CrossLanguageTransferItem] = Field(default_factory=list)
