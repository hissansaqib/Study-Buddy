from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field

ThemeOption = Literal["system", "light", "dark"]
ExplanationStyleOption = Literal["concise", "balanced", "detailed"]
DifficultyOption = Literal["beginner", "intermediate", "advanced"]
LanguageOption = Literal["cpp", "python"]


class StudentCreate(BaseModel):
    display_name: str = Field(default="Local Student", min_length=1, max_length=120)


class StudentUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    is_active: bool | None = None


class StudentResponse(BaseModel):
    id: str
    display_name: str
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class SettingsUpdate(BaseModel):
    theme: ThemeOption | None = None
    preferred_explanation_style: ExplanationStyleOption | None = None
    preferred_difficulty: DifficultyOption | None = None
    preferred_language: LanguageOption | None = None
    workspace_dir: str | None = Field(default=None, max_length=512)
    backup_dir: str | None = Field(default=None, max_length=512)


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
