from typing import Literal
from pydantic import BaseModel, Field


class TempChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)


class TempChatReplyRequest(BaseModel):
    topic_slug: str | None = Field(default=None, max_length=120)
    topic_title: str | None = Field(default=None, max_length=200)
    language_slug: Literal["python", "cpp", "java"] | None = None
    message: str = Field(min_length=1, max_length=2000)
    history: list[TempChatTurn] = Field(default_factory=list, max_length=20)


class TempChatExtractRequest(BaseModel):
    topic_slug: str | None = Field(default=None, max_length=120)
    topic_title: str | None = Field(default=None, max_length=200)
    language_slug: Literal["python", "cpp", "java"] | None = None
    history: list[TempChatTurn] = Field(min_length=1, max_length=20)


class TempChatApproveInsightsRequest(BaseModel):
    topic_slug: str | None = Field(default=None, max_length=120)
    topic_title: str | None = Field(default=None, max_length=200)
    language_slug: Literal["python", "cpp", "java"] | None = None
    idempotency_key: str = Field(min_length=1, max_length=128)
    insights: list[str] = Field(min_length=1, max_length=10)
