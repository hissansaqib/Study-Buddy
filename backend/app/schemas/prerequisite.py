from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

ReadinessState = Literal["known", "developing", "insufficient_evidence", "unknown"]
PrerequisiteStrength = Literal["mandatory", "recommended"]


class PrerequisiteReadinessItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    topic_id: str
    topic_slug: str
    topic_title: str
    language_slug: str | None = None
    strength: PrerequisiteStrength
    depth: int = Field(ge=1)
    via_topic_slug: str | None = None
    readiness_state: ReadinessState
    is_blocker: bool
    concept_slugs: list[str] = Field(default_factory=list)
    completed: bool
    evidence_count: int = Field(ge=0)
    theoretical_mastery_state: str | None = None
    practical_language_mastery_state: str | None = None
    explanation: str


class TopicReadinessResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    topic_slug: str
    topic_title: str
    language_slug: str | None = None
    overall_readiness: ReadinessState
    has_blockers: bool
    blocker_count: int = Field(ge=0)
    prerequisites: list[PrerequisiteReadinessItem] = Field(default_factory=list)
    summary_message: str
