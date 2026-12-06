from typing import Literal
from pydantic import BaseModel, Field


DifficultyLevel = Literal["beginner", "intermediate", "advanced"]
ObjectiveKind = Literal["conceptual", "syntax", "coding"]
PrereqStrength = Literal["mandatory", "advisory"]
ContentType = Literal[
    "lecture_section",
    "example",
    "syntax_reference",
    "code_demonstration",
    "summary",
    "common_mistake",
    "question_item",
    "rubric",
    "revision_asset",
]
ContentRole = Literal["canonical", "personalized"]
ContentStatus = Literal["draft", "pending_review", "published", "rejected", "superseded", "archived"]
SourceType = Literal["curated", "ai_generated", "ai_reviewed", "personalized", "imported"]
CreatorType = Literal["human", "ai", "system"]
ReviewDecision = Literal["not_required", "pending", "approved", "rejected"]


class SubjectImport(BaseModel):
    slug: str = Field(min_length=1, max_length=120)
    title: str = Field(min_length=1, max_length=200)
    description: str = ""
    sort_order: int = 1


class LanguageImport(BaseModel):
    slug: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=64)
    sort_order: int = 1


class ConceptImport(BaseModel):
    slug: str = Field(min_length=1, max_length=120)
    title: str = Field(min_length=1, max_length=200)
    description: str = ""


class SubtopicImport(BaseModel):
    slug: str = Field(min_length=1, max_length=120)
    title: str = Field(min_length=1, max_length=200)
    sort_order: int = 1


class ObjectiveImport(BaseModel):
    slug: str = Field(min_length=1, max_length=120)
    title: str = Field(min_length=1, max_length=200)
    description: str = ""
    objective_kind: ObjectiveKind = "conceptual"
    concept_slug: str | None = None
    sort_order: int = 1


class PrerequisiteImport(BaseModel):
    topic_slug: str = Field(min_length=1, max_length=120)
    strength: PrereqStrength = "mandatory"


class TopicImport(BaseModel):
    slug: str = Field(min_length=1, max_length=120)
    subject_slug: str = Field(min_length=1, max_length=120)
    language_slug: str | None = None
    title: str = Field(min_length=1, max_length=200)
    description: str = ""
    difficulty_level: DifficultyLevel = "beginner"
    sort_order: int = 1
    subtopics: list[SubtopicImport] = Field(default_factory=list)
    concept_slugs: list[str] = Field(default_factory=list)
    objectives: list[ObjectiveImport] = Field(default_factory=list)
    prerequisites: list[PrerequisiteImport] = Field(default_factory=list)


class ContentVersionImport(BaseModel):
    version_number: int = Field(ge=1, default=1)
    title: str = Field(min_length=1, max_length=200)
    body: dict
    status: ContentStatus = "published"
    source_type: SourceType = "curated"
    creator_type: CreatorType = "human"
    review_decision: ReviewDecision = "not_required"
    model_identifier: str | None = None


class ContentItemImport(BaseModel):
    slug: str = Field(min_length=1, max_length=120)
    content_type: ContentType
    content_role: ContentRole = "canonical"
    topic_slug: str | None = None
    concept_slug: str | None = None
    learning_objective_slug: str | None = None
    language_slug: str | None = None
    sort_order: int = 1
    version: ContentVersionImport


class CurriculumImportPackage(BaseModel):
    format_version: Literal[1] = 1
    subjects: list[SubjectImport] = Field(default_factory=list)
    languages: list[LanguageImport] = Field(default_factory=list)
    concepts: list[ConceptImport] = Field(default_factory=list)
    topics: list[TopicImport] = Field(default_factory=list)
    content_items: list[ContentItemImport] = Field(default_factory=list)
