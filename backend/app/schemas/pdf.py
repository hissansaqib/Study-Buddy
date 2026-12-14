from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

from app.schemas.tutor import ConversationTagResponse


SummaryStatus = Literal["pending", "processing", "ready", "failed", "interrupted"]


class PdfQuotaSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    used_bytes: int
    quota_bytes: int
    max_file_bytes: int


class PdfDocumentResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    title: str
    original_filename: str
    content_type: str
    file_size_bytes: int
    sha256_hex: str
    page_count: int
    extracted_text_chars: int
    ai_summary: str | None = None
    summary_status: SummaryStatus
    summary_error: str | None = None
    conversation_id: str | None = None
    language_slug: str | None = None
    general_category: str | None = None
    tags: list[ConversationTagResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


PdfDocumentSummary = PdfDocumentResponse
PdfDocumentDetail = PdfDocumentResponse


class PdfListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[PdfDocumentResponse]
    quota: PdfQuotaSummary
