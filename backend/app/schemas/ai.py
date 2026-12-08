from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator


AITaskFamily = Literal[
    "concept_explanation",
    "lecture_generation",
    "conversation_response",
    "question_generation",
    "answer_evaluation",
    "hint_generation",
    "code_analysis",
    "code_explanation",
    "error_debugging",
    "summary_revision",
    "cross_language_explanation",
]

ValidationStatus = Literal["valid", "invalid", "error"]
LanguageSlug = Literal["python", "cpp", "java"]
MasteryScope = Literal["conceptual", "python", "cpp", "java"]
SUPPORTED_LANGUAGES: tuple[str, ...] = ("python", "cpp", "java")


class AIProvenance(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_family: AITaskFamily
    template_id: str = Field(min_length=1, max_length=120)
    template_version: int = Field(ge=1)
    model: str = Field(min_length=1, max_length=120)
    provider: str = Field(min_length=1, max_length=64)
    generated_at: datetime
    topic_slug: str | None = Field(default=None, max_length=120)
    concept_slug: str | None = Field(default=None, max_length=120)


class AITaskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_family: AITaskFamily
    template_id: str = Field(min_length=1, max_length=120)
    template_version: int = Field(ge=1)
    language_slug: LanguageSlug | None = None
    topic_slug: str | None = Field(default=None, max_length=120)
    concept_slug: str | None = Field(default=None, max_length=120)
    input_text: str = Field(min_length=1, max_length=4000)
    parameters: dict[str, str] = Field(default_factory=dict, max_length=20)


class AIModelContentOutput(BaseModel):
    """Strict content-only JSON schema produced by the local LLM (excludes backend-owned envelope/provenance)."""

    model_config = ConfigDict(extra="forbid")

    summary_text: str = Field(min_length=1, max_length=8000)
    structured_items: list[str] = Field(default_factory=list, max_length=20)
    error_message: str | None = Field(default=None, max_length=500)

    @field_validator("summary_text")
    @classmethod
    def _non_blank_summary(cls, value: str) -> str:
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("summary_text must not be blank.")
        return trimmed


class AITaskResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_family: AITaskFamily
    validation_status: ValidationStatus
    provenance: AIProvenance
    summary_text: str | None = Field(default=None, max_length=8000)
    structured_items: list[str] = Field(default_factory=list, max_length=20)
    error_message: str | None = Field(default=None, max_length=500)
