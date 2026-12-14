from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict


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
    created_at: datetime
    updated_at: datetime


class PdfListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[PdfDocumentResponse]
    quota: PdfQuotaSummary
