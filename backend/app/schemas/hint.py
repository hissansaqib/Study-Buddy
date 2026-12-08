from typing import Literal

from pydantic import BaseModel, Field


class HintRequest(BaseModel):
    topic_slug: str | None = Field(default=None, max_length=120)
    concept_slug: str | None = Field(default=None, max_length=120)
    language_slug: Literal["python", "cpp", "java"] | None = None
    category: Literal["conceptual", "algorithm", "syntax", "debugging"]
    requested_level: int = Field(ge=1, le=4)
    confirm_solution_reveal: bool = False
    personalized: bool = True
    problem_prompt: str | None = Field(default=None, max_length=1500)
    code_snippet: str | None = Field(default=None, max_length=4000)
    error_output: str | None = Field(default=None, max_length=1500)
    context_key: str | None = Field(default=None, max_length=120)
    idempotency_key: str | None = Field(default=None, max_length=128)


class HintResponse(BaseModel):
    hint_text: str
    level: int = Field(ge=1, le=4)
    category: str
    source: Literal["ai", "deterministic_fallback"]
    personalized: bool
    solution_revealed: bool
    warning: str | None = None
    event_id: str | None = None
