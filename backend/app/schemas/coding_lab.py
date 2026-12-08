from typing import Any, Literal

from pydantic import BaseModel, Field


class CodingLabStatusResponse(BaseModel):
    available: bool
    runtime: str | None = None
    reason: str
    status_reason: str = "ready"
    message: str = ""
    supported_languages: list[str]
    missing_languages: list[str] = Field(default_factory=list)
    limits: dict[str, Any]


class CodingLabExecuteRequest(BaseModel):
    language_slug: Literal["python", "cpp", "java"]
    code: str = Field(min_length=1, max_length=32768)
    stdin: str = Field(default="", max_length=4096)
    topic_slug: str | None = Field(default=None, max_length=120)
    concept_slug: str | None = Field(default=None, max_length=120)
    context_key: str | None = Field(default=None, max_length=120)
    idempotency_key: str | None = Field(default=None, max_length=128)


class CodingLabExecuteResponse(BaseModel):
    status: Literal["passed", "compile_error", "runtime_error", "timeout", "sandbox_unavailable"]
    stdout: str
    stderr: str
    exit_code: int | None = None
    duration_ms: int
    error_message: str | None = None
    event_id: str | None = None
