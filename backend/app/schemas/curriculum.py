from pydantic import BaseModel, ConfigDict, Field


class SubjectSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    slug: str
    title: str
    description: str
    sort_order: int


class LanguageSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    slug: str
    name: str
    sort_order: int


class TopicSummary(BaseModel):
    id: str
    slug: str
    title: str
    description: str
    difficulty_level: str
    sort_order: int
    language_slug: str | None
    subtopic_count: int
    prerequisite_count: int


class SubtopicDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    slug: str
    title: str
    sort_order: int


class ConceptDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    slug: str
    title: str
    description: str


class LearningObjectiveDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    slug: str
    title: str
    description: str
    objective_kind: str
    concept_id: str | None
    sort_order: int


class PrerequisiteDetail(BaseModel):
    topic_slug: str
    topic_title: str
    strength: str


class PublishedContentDetail(BaseModel):
    id: str
    slug: str
    content_type: str
    language_slug: str | None
    sort_order: int
    version_id: str
    version_number: int
    title: str
    body: dict
    source_type: str


class TopicDetailResponse(BaseModel):
    id: str
    slug: str
    title: str
    description: str
    difficulty_level: str
    sort_order: int
    subject_slug: str
    language_slug: str | None
    subtopics: list[SubtopicDetail]
    concepts: list[ConceptDetail]
    learning_objectives: list[LearningObjectiveDetail]
    prerequisites: list[PrerequisiteDetail]
    content_items: list[PublishedContentDetail]


class TopicCompletionStatus(BaseModel):
    topic_slug: str
    completed: bool
    completed_at: str | None = None


class CurriculumProgressSummary(BaseModel):
    total_topics: int
    completed_count: int
    completed_topic_slugs: list[str]


class FilterSubtopicOption(BaseModel):
    slug: str
    title: str
    mcq_weight: int
    coding_weight: int


class FilterTopicOption(BaseModel):
    slug: str
    title: str
    language_slug: str
    stage: str
    subtopics: list[FilterSubtopicOption]


class FilterLanguageOption(BaseModel):
    slug: str
    name: str


class UnifiedSubtopicOption(BaseModel):
    slug: str
    title: str
    language_subtopic_slugs: dict[str, str] = Field(default_factory=dict)


class UnifiedTopicOption(BaseModel):
    concept_slug: str | None = None
    slug: str
    title: str
    stage: str
    language_topic_slugs: dict[str, str] = Field(default_factory=dict)
    subtopics: list[UnifiedSubtopicOption] = Field(default_factory=list)


class CurriculumFilterOptionsResponse(BaseModel):
    languages: list[FilterLanguageOption]
    topics: list[FilterTopicOption]
    unified_topics: list[UnifiedTopicOption] = Field(default_factory=list)
    general_categories: list[str] = Field(default_factory=list)
