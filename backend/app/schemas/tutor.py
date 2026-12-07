from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field

from app.schemas.ai import AIProvenance, AITaskResponse


class TutorExplainRequest(BaseModel):
    topic_slug: str = Field(min_length=1, max_length=120)
    concept_slug: str | None = Field(default=None, max_length=120)
    question: str = Field(min_length=1, max_length=2000)


class LectureGenerateRequest(BaseModel):
    topic_slug: str = Field(min_length=1, max_length=120)
    difficulty_level: Literal["beginner", "intermediate", "advanced"] = "beginner"


class GeneratedLectureResponse(BaseModel):
    id: str
    topic_id: str
    difficulty_level: str
    content: dict
    provenance: AIProvenance
    created_at: datetime


class ConversationCreateRequest(BaseModel):
    topic_slug: str = Field(min_length=1, max_length=120)
    title: str = Field(min_length=1, max_length=200)


class ConversationResponse(BaseModel):
    id: str
    topic_id: str
    title: str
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
