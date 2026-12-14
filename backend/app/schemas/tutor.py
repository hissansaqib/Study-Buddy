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
    title: str
    confirmed_concept_slugs: list[str] = Field(default_factory=list)
    suggested_concept_slugs: list[str] = Field(default_factory=list)
    custom_concept_labels: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class ChatMessageCreateRequest(BaseModel):
    content: str = Field(min_length=1, max_length=2000)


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
