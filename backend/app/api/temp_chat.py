import json
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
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
from app.services.ai_admission import AIAdmissionBusyError, AdmissionLease, ai_admission
from app.services.ai_context import assemble_ai_context
from app.services.learning_event_service import record_learning_event
from app.services.llm_provider import (
    LLMCancelledError,
    LLMChatMessage,
    LLMChatRequest,
    LLMConnectionError,
    LLMMalformedResponseError,
    LLMModelUnavailableError,
    LLMProvider,
    LLMTimeoutError,
)
from app.services.prompt_templates import prompt_registry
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


def _sse_event(payload: dict[str, object]) -> str:
    return f"data: {json.dumps(payload)}\n\n"


def _map_temp_stream_error(exc: Exception) -> tuple[str, str]:
    if isinstance(exc, LLMCancelledError):
        return "cancelled", "Local AI request was cancelled."
    if isinstance(exc, LLMTimeoutError):
        return "timeout", "Local AI request timed out."
    if isinstance(exc, LLMModelUnavailableError):
        return "model_missing", "Configured local model is not installed."
    if isinstance(exc, LLMConnectionError):
        return "runtime_unavailable", "Local AI runtime is unreachable."
    if isinstance(exc, LLMMalformedResponseError):
        return "malformed_response", "Local AI runtime returned a malformed response."
    return "provider_error", "Local AI generation failed."


@router.post("/reply/stream")
def temp_chat_reply_stream(
    payload: TempChatReplyRequest,
    db: Session = Depends(get_db),
    provider: LLMProvider = Depends(get_llm_provider),
) -> StreamingResponse:
    _require_local_student(db)
    cleaned_msg = payload.message.strip()
    if not cleaned_msg:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Message content cannot be empty.")

    topic = _resolve_optional_topic(db, payload.topic_slug)
    try:
        lease = AdmissionLease(ai_admission)
    except AIAdmissionBusyError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"error_code": "busy", "message": "Local AI runtime is busy with another request."},
        ) from exc

    try:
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
        style = ctx.preferences.preferred_explanation_style if ctx.preferences else "balanced"
        effective_topic_title = _resolve_effective_topic_title(topic, payload.topic_title)

        tmpl = prompt_registry.get("temp_chat_system", version=1)
        system_prompt = tmpl.render(
            topic_title=effective_topic_title,
            language=language,
            difficulty=difficulty,
            explanation_style=style,
        )

        # Bound in-memory history to last 16 turns, then append current user message.
        chat_messages: list[LLMChatMessage] = [LLMChatMessage(role="system", content=system_prompt)]
        for turn in payload.history[-16:]:
            chat_messages.append(LLMChatMessage(role=turn.role, content=turn.content.strip()))
        chat_messages.append(LLMChatMessage(role="user", content=cleaned_msg))
        chat_req = LLMChatRequest(messages=chat_messages)
    except BaseException:
        lease.release()
        raise

    async def event_stream():
        # Zero SQLite persistence and zero diagnostic logging for temporary chat.
        try:
            for token in provider.chat_stream(chat_req):
                yield _sse_event({"type": "token", "text": token})
            yield _sse_event({"type": "done"})
        except Exception as exc:
            err_code, err_msg = _map_temp_stream_error(exc)
            yield _sse_event({"type": "error", "error_code": err_code, "message": err_msg})
        finally:
            lease.release()

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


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


def _sse_event(payload: dict[str, object]) -> str:
    return f"data: {json.dumps(payload)}\n\n"


def _map_temp_stream_error(exc: Exception) -> tuple[str, str]:
    if isinstance(exc, LLMCancelledError):
        return "cancelled", "Local AI request was cancelled."
    if isinstance(exc, LLMTimeoutError):
        return "timeout", "Local AI request timed out."
    if isinstance(exc, LLMModelUnavailableError):
        return "model_missing", "Configured local model is not installed."
    if isinstance(exc, LLMConnectionError):
        return "runtime_unavailable", "Local AI runtime is unreachable."
    if isinstance(exc, LLMMalformedResponseError):
        return "malformed_response", "Local AI runtime returned a malformed response."
    return "provider_error", "Local AI generation failed."


@router.post("/reply/stream")
def temp_chat_reply_stream(
    payload: TempChatReplyRequest,
    db: Session = Depends(get_db),
    provider: LLMProvider = Depends(get_llm_provider),
) -> StreamingResponse:
    _require_local_student(db)
    cleaned_msg = payload.message.strip()
    if not cleaned_msg:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Message content cannot be empty.")

    topic = _resolve_optional_topic(db, payload.topic_slug)
    try:
        lease = AdmissionLease(ai_admission)
    except AIAdmissionBusyError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"error_code": "busy", "message": "Local AI runtime is busy with another request."},
        ) from exc

    try:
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
        style = ctx.preferences.preferred_explanation_style if ctx.preferences else "balanced"
        effective_topic_title = _resolve_effective_topic_title(topic, payload.topic_title)

        tmpl = prompt_registry.get("temp_chat_system", version=1)
        system_prompt = tmpl.render(
            topic_title=effective_topic_title,
            language=language,
            difficulty=difficulty,
            explanation_style=style,
        )

        # Bound in-memory history to last 16 turns, then append current user message.
        chat_messages: list[LLMChatMessage] = [LLMChatMessage(role="system", content=system_prompt)]
        for turn in payload.history[-16:]:
            chat_messages.append(LLMChatMessage(role=turn.role, content=turn.content.strip()))
        chat_messages.append(LLMChatMessage(role="user", content=cleaned_msg))
        chat_req = LLMChatRequest(messages=chat_messages)
    except BaseException:
        lease.release()
        raise

    async def event_stream():
        # Zero SQLite persistence and zero diagnostic logging for temporary chat.
        try:
            for token in provider.chat_stream(chat_req):
                yield _sse_event({"type": "token", "text": token})
            yield _sse_event({"type": "done"})
        except Exception as exc:
            err_code, err_msg = _map_temp_stream_error(exc)
            yield _sse_event({"type": "error", "error_code": err_code, "message": err_msg})
        finally:
            lease.release()

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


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
