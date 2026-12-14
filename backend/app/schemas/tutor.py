from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

from app.schemas.ai import AIProvenance


class TopicDetectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=2000)
    language_slug: Literal["python", "cpp", "java"] | None = None
    use_ai: bool = False


class TopicDetectResponse(BaseModel):
    matched_topic_id: str | None = None
    matched_topic_slug: str | None = None
    matched_topic_title: str | None = None
    custom_topic_title: str | None = None
    language_slug: Literal["python", "cpp", "java"] | None = None
    suggested_concept_slugs: list[str] = Field(default_factory=list)
    custom_concept_labels: list[str] = Field(default_factory=list)
    auto_title: str
    detection_source: Literal["deterministic", "ai_enriched"]


class TutorExplainRequest(BaseModel):
    topic_slug: str | None = Field(default=None, max_length=120)
    custom_topic_title: str | None = Field(default=None, max_length=200)
    language_slug: Literal["python", "cpp", "java"] | None = None
    concept_slug: str | None = Field(default=None, max_length=120)
    question: str = Field(min_length=1, max_length=2000)


class LectureGenerateRequest(BaseModel):
    topic_slug: str | None = Field(default=None, max_length=120)
    custom_topic_title: str | None = Field(default=None, max_length=200)
    conversation_id: str | None = Field(default=None, max_length=36)
    language_slug: Literal["python", "cpp", "java"] | None = None
    difficulty_level: Literal["beginner", "intermediate", "advanced"] = "beginner"


class GeneratedLectureResponse(BaseModel):
    id: str
    topic_id: str | None = None
    conversation_id: str | None = None
    custom_topic_title: str | None = None
    language_slug: str | None = None
    confirmed_concept_slugs: list[str] = Field(default_factory=list)
    custom_concept_labels: list[str] = Field(default_factory=list)
    difficulty_level: str
    content: dict
    provenance: AIProvenance
    created_at: datetime


class ConversationCreateRequest(BaseModel):
    topic_slug: str | None = Field(default=None, max_length=120)
    custom_topic_title: str | None = Field(default=None, max_length=200)
    prompt: str | None = Field(default=None, max_length=2000)
    title: str | None = Field(default=None, max_length=200)
    language_slug: Literal["python", "cpp", "java"] | None = None
    confirmed_concept_slugs: list[str] = Field(default_factory=list, max_length=20)
    custom_concept_labels: list[str] = Field(default_factory=list, max_length=20)
    use_ai_detection: bool = False


class ConversationRenameRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)


class ConversationConfirmConceptsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    concept_slugs: list[str] = Field(max_length=20)


class ConversationTagResponse(BaseModel):
    id: str
    language_slug: str | None = None
    topic_id: str | None = None
    topic_slug: str | None = None
    topic_title: str | None = None
    subtopic_id: str | None = None
    subtopic_slug: str | None = None
    subtopic_title: str | None = None
    concept_id: str | None = None
    concept_slug: str | None = None
    confidence: float = 1.0
    source: str = "auto"


class ConversationResponse(BaseModel):
    id: str
    topic_id: str | None = None
    topic_slug: str | None = None
    topic_title: str | None = None
    subtopic_id: str | None = None
    subtopic_slug: str | None = None
    subtopic_title: str | None = None
    pdf_document_id: str | None = None
    custom_topic_title: str | None = None
    language_slug: str | None = None
    general_category: str | None = None
    title: str
    confirmed_concept_slugs: list[str] = Field(default_factory=list)
    suggested_concept_slugs: list[str] = Field(default_factory=list)
    custom_concept_labels: list[str] = Field(default_factory=list)
    tags: list[ConversationTagResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class ChatMessageCreateRequest(BaseModel):
    content: str = Field(min_length=1, max_length=16000)
    prerequisite_instruction: str | None = Field(default=None, max_length=600)


class ChatMessageContinueRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message_id: str = Field(min_length=1, max_length=36)


PrerequisiteResolveAction = Literal["teach_brief", "teach_detailed", "already_know", "skip"]


class PrerequisiteCheckRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=16000)
    language_slug: Literal["python", "cpp", "java"] | None = None
    conversation_id: str | None = Field(default=None, max_length=36)


class PrerequisiteTargetTopicInfo(BaseModel):
    slug: str
    title: str
    language_slug: str | None = None
    stage: str


class MissingPrerequisiteItem(BaseModel):
    slug: str
    title: str
    mastery_percent: float
    required_type: str


class CrossLanguageSatisfiedPrerequisite(BaseModel):
    slug: str
    title: str
    source_language: str
    source_percent: float


class PrerequisiteCheckResponse(BaseModel):
    should_prompt: bool
    target_topic: PrerequisiteTargetTopicInfo | None = None
    missing_prerequisites: list[MissingPrerequisiteItem] = Field(default_factory=list)
    satisfied_via_cross_language: list[CrossLanguageSatisfiedPrerequisite] = Field(default_factory=list)


class PrerequisiteResolveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation_id: str = Field(min_length=1, max_length=36)
    target_topic_slug: str = Field(min_length=1, max_length=120)
    prerequisite_topic_slugs: list[str] = Field(default_factory=list, max_length=20)
    action: PrerequisiteResolveAction
    original_message: str | None = Field(default=None, max_length=16000)


class PrerequisiteUpdatedMasteryItem(BaseModel):
    topic_slug: str
    topic_title: str
    mastery_percent: float


class PrerequisiteResolveResponse(BaseModel):
    conversation_id: str
    target_topic_slug: str
    action: PrerequisiteResolveAction
    resolved_prerequisites: list[str] = Field(default_factory=list)
    updated_topic_mastery: list[PrerequisiteUpdatedMasteryItem] = Field(default_factory=list)
    prompt_instruction: str | None = None
    rewritten_prompt: str | None = None
    unstudied_prerequisites: list[str] = Field(default_factory=list)


class ChatMessageResponse(BaseModel):
    id: str
    conversation_id: str
    role: str
    content: str
    provenance: AIProvenance | None = None
    created_at: datetime


class ChatTurnResponse(BaseModel):
    user_message: ChatMessageResponse
    assistant_message: ChatMessageResponse


class ConversationSummaryResponse(BaseModel):
    id: str
    conversation_id: str
    summary_text: str
    provenance: AIProvenance
    created_at: datetime


class ConversationRevisionResponse(BaseModel):
    conversation_id: str
    markdown: str
    generated_at: datetime
    source: Literal["ai", "deterministic_fallback"]
    message_count: int
