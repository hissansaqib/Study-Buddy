from datetime import datetime
from pathlib import PurePath
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator

ThemeOption = Literal["system", "light", "dark"]
ExplanationStyleOption = Literal["concise", "balanced", "detailed"]
DifficultyOption = Literal["beginner", "intermediate", "advanced"]
LanguageOption = Literal["cpp", "python", "java"]


def _validate_safe_dir_preference(value: str | None) -> str | None:
    if value is None:
        return None
    if "\x00" in value or any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise ValueError("Directory preference must not contain null bytes or control characters.")
    trimmed = value.strip()
    if trimmed == "":
        return None
    normalized = trimmed.replace("\\", "/")
    parts = [p for p in PurePath(normalized).parts if p not in ("", "/")]
    if ".." in parts:
        raise ValueError("Directory preference must not contain '..' traversal segments.")
    return trimmed


class StudentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str = Field(default="Local Student", min_length=1, max_length=120)

    @field_validator("display_name")
    @classmethod
    def _strip_display_name(cls, v: str) -> str:
        trimmed = v.strip()
        if not trimmed:
            raise ValueError("display_name must not be blank.")
        return trimmed


class StudentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    is_active: bool | None = None

    @field_validator("display_name")
    @classmethod
    def _strip_display_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        trimmed = v.strip()
        if not trimmed:
            raise ValueError("display_name must not be blank.")
        return trimmed


class StudentResponse(BaseModel):
    id: str
    display_name: str
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class SettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    theme: ThemeOption | None = None
    preferred_explanation_style: ExplanationStyleOption | None = None
    preferred_difficulty: DifficultyOption | None = None
    preferred_language: LanguageOption | None = None
    workspace_dir: str | None = Field(default=None, max_length=512)
    backup_dir: str | None = Field(default=None, max_length=512)

    @field_validator("workspace_dir", "backup_dir")
    @classmethod
    def _validate_dirs(cls, v: str | None) -> str | None:
        return _validate_safe_dir_preference(v)


class SettingsResponse(BaseModel):
    id: str
    student_id: str
    theme: ThemeOption
    preferred_explanation_style: ExplanationStyleOption
    preferred_difficulty: DifficultyOption
    preferred_language: LanguageOption
    workspace_dir: str | None
    backup_dir: str | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class RuntimeSettingsSummaryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ai_provider: str
    ai_status_code: str
    ai_runtime_available: bool
    ai_model_available: bool
    ai_model: str
    ai_timeout_seconds: float
    ai_max_active: int
    cloud_ai_fallback_enabled: Literal[False] = False
    has_custom_workspace_dir: bool
    has_custom_backup_dir: bool
    sandbox_available: bool
    sandbox_runtime: str | None
    sandbox_isolation_enforced: Literal[True] = True
