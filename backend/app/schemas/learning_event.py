from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field


CANONICAL_EVENT_TYPES = {
    "assessment.mcq.attempted",
    "assessment.conceptual.attempted",
    "assessment.output_prediction.attempted",
    "assessment.code_tracing.attempted",
    "coding.execution.attempted",
    "coding.debugging.attempted",
    "tutor.hint.requested",
    "revision.activity.completed",
    "tutor.permanent_chat.signal_approved",
    "tutor.temporary_chat.signal_approved",
    "tutor.subtopic.studied",
    "curriculum.prerequisite.self_declared",
}

EvidenceOrigin = Literal[
    "direct_attempt",
    "execution_result",
    "approved_chat_signal",
    "system_derived",
    "syntax_partial_logic",
    "podman_partial_tests",
]


class LearningEventCreate(BaseModel):
    event_type: str = Field(min_length=1, max_length=64)
    schema_version: int = 1
    idempotency_key: str = Field(min_length=1, max_length=128)
    occurred_at: datetime | None = None
    source_module: str = Field(min_length=1, max_length=64)
    evidence_origin: EvidenceOrigin = "direct_attempt"
    subject_id: str | None = None
    topic_id: str | None = None
    subtopic_id: str | None = None
    concept_id: str | None = None
    learning_objective_id: str | None = None
    language_slug: str | None = None
    content_item_id: str | None = None
    content_version_id: str | None = None
    session_id: str | None = None
    outcome_status: str | None = None
    details: dict
    metadata: dict | None = None


class LearningEventResponse(BaseModel):
    id: str
    student_id: str
    event_type: str
    schema_version: int
    idempotency_key: str
    occurred_at: datetime
    recorded_at: datetime
    source_module: str
    evidence_origin: str
    subject_id: str | None
    topic_id: str | None
    subtopic_id: str | None
    concept_id: str | None
    learning_objective_id: str | None
    language_slug: str | None
    content_item_id: str | None
    content_version_id: str | None
    session_id: str | None
    outcome_status: str | None
    details: dict
    metadata: dict | None


class LearningEventRecordResponse(BaseModel):
    status: Literal["created", "replayed"]
    event: LearningEventResponse
