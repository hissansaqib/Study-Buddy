from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


LanguageSlug = Literal["python", "cpp", "java"]
ChallengeSessionStatus = Literal["in_progress", "completed", "abandoned", "expired"]
ChallengeAttemptStatus = Literal["passed", "failed", "draft_unexecuted"]


class VisibleTestCaseResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    stdin: str
    expected_stdout: str
    description: str


class PracticalChallengeSummaryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slug: str
    title: str
    topic_slug: str | None
    topic_title: str | None
    concept_slug: str | None
    language_slug: LanguageSlug
    difficulty_level: str
    visible_test_count: int
    hidden_test_count: int
    latest_status: str | None = None


class PracticalChallengeListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sandbox_available: bool
    sandbox_reason: str
    sandbox_limits: dict[str, object]
    items: list[PracticalChallengeSummaryResponse]


class ChallengeSessionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    challenge_slug: str | None = Field(default=None, max_length=120)
    topic_slug: str | None = Field(default=None, max_length=120)
    language_slug: LanguageSlug | None = None
    conversation_id: str | None = Field(default=None, max_length=36)


class ChallengeSubmitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    idempotency_key: str = Field(min_length=1, max_length=128)
    code: str = Field(min_length=1, max_length=32_768)


class VisibleTestResultResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    test_id: str
    passed: bool
    stdin: str
    expected_stdout: str
    actual_stdout: str
    stderr: str
    status: str
    duration_ms: int


class ChallengeAttemptResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    status: ChallengeAttemptStatus
    is_correct: bool
    visible_results: list[VisibleTestResultResponse]
    visible_passed: int
    visible_total: int
    hidden_passed: int
    hidden_total: int
    feedback_text: str
    learning_event_id: str | None
    submitted_at: datetime


class ChallengeSessionDetailResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str
    status: ChallengeSessionStatus
    challenge_slug: str
    title: str
    instructions: str
    constraints: str
    starter_code: str
    language_slug: LanguageSlug
    topic_slug: str | None
    concept_slug: str | None
    difficulty_level: str
    visible_tests: list[VisibleTestCaseResponse]
    hidden_test_count: int
    sandbox_available: bool
    sandbox_reason: str
    sandbox_limits: dict[str, object]
    attempts: list[ChallengeAttemptResponse]


class ChallengeSubmitResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    replayed: bool
    session_status: ChallengeSessionStatus
    sandbox_unavailable: bool
    attempt: ChallengeAttemptResponse
