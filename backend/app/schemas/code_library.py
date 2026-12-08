from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

MAX_CODE_BYTES = 32_768
MAX_TAGS = 10
MAX_TAG_LEN = 32


def _validate_tags(tags: list[str]) -> list[str]:
    if len(tags) > MAX_TAGS:
        raise ValueError(f"At most {MAX_TAGS} tags are allowed.")
    cleaned: list[str] = []
    for t in tags:
        s = t.strip()
        if not s:
            continue
        if len(s) > MAX_TAG_LEN:
            raise ValueError(f"Each tag must be at most {MAX_TAG_LEN} characters.")
        if s not in cleaned:
            cleaned.append(s)
    return cleaned


def _validate_code_bytes(code: str) -> str:
    if not code or not code.strip():
        raise ValueError("Source code must not be empty.")
    if len(code.encode("utf-8")) > MAX_CODE_BYTES:
        raise ValueError(f"Source code exceeds {MAX_CODE_BYTES} UTF-8 bytes.")
    return code


class CodeLibraryEntryCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=2000)
    language_slug: Literal["python", "cpp", "java"]
    code: str = Field(min_length=1)
    tags: list[str] = Field(default_factory=list)
    topic_id: str | None = Field(default=None, max_length=36)
    concept_id: str | None = Field(default=None, max_length=36)

    @field_validator("title")
    @classmethod
    def _v_title(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("Title must not be empty.")
        return s

    @field_validator("code")
    @classmethod
    def _v_code(cls, v: str) -> str:
        return _validate_code_bytes(v)

    @field_validator("tags")
    @classmethod
    def _v_tags(cls, v: list[str]) -> list[str]:
        return _validate_tags(v)


class CodeLibraryEntryUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=2000)
    language_slug: Literal["python", "cpp", "java"] | None = None
    code: str | None = Field(default=None, min_length=1)
    tags: list[str] | None = None
    topic_id: str | None = Field(default=None, max_length=36)
    concept_id: str | None = Field(default=None, max_length=36)

    @field_validator("title")
    @classmethod
    def _v_title(cls, v: str | None) -> str | None:
        if v is None:
            return None
        s = v.strip()
        if not s:
            raise ValueError("Title must not be empty.")
        return s

    @field_validator("code")
    @classmethod
    def _v_code(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _validate_code_bytes(v)

    @field_validator("tags")
    @classmethod
    def _v_tags(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return None
        return _validate_tags(v)


class CodeLibraryEntryResponse(BaseModel):
    id: str
    student_id: str
    title: str
    description: str
    language_slug: Literal["python", "cpp", "java"]
    code: str
    tags: list[str]
    topic_id: str | None = None
    concept_id: str | None = None
    created_at: datetime
    updated_at: datetime


class CodeLibraryListResponse(BaseModel):
    student_id: str
    items: list[CodeLibraryEntryResponse]
