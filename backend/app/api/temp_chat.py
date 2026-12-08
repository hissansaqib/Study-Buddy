from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.ai import get_llm_provider
from app.db.session import get_db
from app.models.curriculum import Topic
from app.models.student import Student
from app.repositories.student_repo import get_local_student
from app.schemas.ai import AITaskResponse
from app.schemas.learning_event import LearningEventCreate, LearningEventResponse
from app.schemas.temp_chat import (
    TempChatApproveInsightsRequest,
    TempChatExtractRequest,
    TempChatReplyRequest,
    TempChatTurn,
)
from app.services.ai_context import assemble_ai_context
from app.services.learning_event_service import record_learning_event
from app.services.llm_provider import LLMProvider
from app.services.tutor_orchestrator import TutorOrchestrationError, run_tutor_generation

router = APIRouter(prefix="/api/temp-chat", tags=["temp-chat"])


def _require_local_student(db: Session) -> Student:
    student = get_local_student(db)
    if student is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Local student profile not found.")
    return student


def _resolve_optional_topic(db: Session, topic_slug: str | None) -> Topic | None:
    if not topic_slug:
        return None
    topic = db.execute(
        select(Topic).where(Topic.slug == topic_slug, Topic.is_active.is_(True))
    ).scalar_one_or_none()
    if topic is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Active topic not found.")
    return topic


def _resolve_effective_topic_title(topic: Topic | None, topic_title: str | None) -> str:
    if topic is not None:
        return topic.title
    cleaned = (topic_title or "").strip()
    return cleaned if cleaned else "General Programming"


def _format_ephemeral_history(turns: list[TempChatTurn]) -> str:
    if not turns:
        return "(no prior messages)"
    return "\n".join(f"{t.role}: {t.content.strip()}" for t in turns)


@router.post("/reply", response_model=AITaskResponse)
def temp_chat_reply(
    payload: TempChatReplyRequest,
    db: Session = Depends(get_db),
    provider: LLMProvider = Depends(get_llm_provider),
) -> AITaskResponse:
    _require_local_student(db)
    topic = _resolve_optional_topic(db, payload.topic_slug)
    ctx = assemble_ai_context(
        db,
        context_type="conversation_response",
        topic_slug=topic.slug if topic else None,
        custom_topic_title=payload.topic_title if topic is None else None,
        language_slug=payload.language_slug,
        include_student_preferences=True,
    )
    language = (
        payload.language_slug
        or (ctx.curriculum.language_slug if ctx.curriculum else None)
        or (ctx.preferences.preferred_language if ctx.preferences else "language-neutral")
    )
    difficulty = (
        ctx.preferences.preferred_difficulty
        if ctx.preferences
        else (topic.difficulty_level if topic else "beginner")
    )
    effective_topic_title = _resolve_effective_topic_title(topic, payload.topic_title)

    try:
        return run_tutor_generation(
            provider,
            task_family="conversation_response",
            template_id="temp_chat_reply",
            template_version=1,
            render_vars={
                "topic_title": effective_topic_title,
                "language": language,
                "difficulty": difficulty,
                "history": _format_ephemeral_history(payload.history),
                "message": payload.message.strip(),
            },
            topic_slug=topic.slug if topic else None,
        )
    except TutorOrchestrationError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"error_code": exc.error_code, "message": exc.message},
        ) from exc


@router.post("/extract-insights", response_model=AITaskResponse)
def temp_chat_extract_insights(
    payload: TempChatExtractRequest,
    db: Session = Depends(get_db),
    provider: LLMProvider = Depends(get_llm_provider),
) -> AITaskResponse:
    _require_local_student(db)
    topic = _resolve_optional_topic(db, payload.topic_slug)
    effective_topic_title = _resolve_effective_topic_title(topic, payload.topic_title)

    try:
        return run_tutor_generation(
            provider,
            task_family="summary_revision",
            template_id="temp_chat_extract_insights",
            template_version=1,
            render_vars={
                "topic_title": effective_topic_title,
                "history": _format_ephemeral_history(payload.history),
            },
            topic_slug=topic.slug if topic else None,
        )
    except TutorOrchestrationError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"error_code": exc.error_code, "message": exc.message},
        ) from exc


@router.post("/approve-insights", response_model=LearningEventResponse, status_code=status.HTTP_201_CREATED)
def temp_chat_approve_insights(
    payload: TempChatApproveInsightsRequest,
    db: Session = Depends(get_db),
) -> LearningEventResponse:
    _require_local_student(db)
    topic = _resolve_optional_topic(db, payload.topic_slug)
    cleaned = [item.strip() for item in payload.insights if item.strip()]
    if not cleaned:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="At least one non-empty insight is required.",
        )

    details: dict[str, object] = {
        "approval_status": "approved",
        "approved_insights": cleaned,
    }
    cleaned_title = (payload.topic_title or "").strip()
    if topic is None and cleaned_title:
        details["topic_title"] = cleaned_title[:200]

    event_payload = LearningEventCreate(
        event_type="tutor.temporary_chat.signal_approved",
        idempotency_key=payload.idempotency_key,
        source_module="temp_chat",
        evidence_origin="approved_chat_signal",
        topic_id=topic.id if topic else None,
        language_slug=payload.language_slug,
        details=details,
    )
    _status, event = record_learning_event(db, event_payload)
    return LearningEventResponse.model_validate(event, from_attributes=True)
