import json
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.ai import get_llm_provider
from app.db.session import get_db, transaction_scope
from app.models.ai_tutor import GeneratedLecture, TopicConversation, TopicConversationSummary, TopicMessage
from app.models.curriculum import Concept, Topic
from app.models.student import Student, utc_now
from app.repositories.student_repo import get_local_student
from app.schemas.ai import AIProvenance, AITaskResponse
from app.schemas.tutor import (
    ChatMessageCreateRequest,
    ChatMessageResponse,
    ChatTurnResponse,
    ConversationCreateRequest,
    ConversationResponse,
    ConversationSummaryResponse,
    GeneratedLectureResponse,
    LectureGenerateRequest,
    TutorExplainRequest,
)
from app.services.ai_context import ConversationTurn, MAX_HISTORY_TURNS, assemble_ai_context
from app.services.llm_provider import LLMProvider
from app.services.tutor_orchestrator import TutorOrchestrationError, run_tutor_generation
from app.services.tutor_persistence import (
    TutorNotFoundError,
    TutorValidationError,
    add_summary,
    create_conversation,
    get_conversation,
    list_conversations,
    list_generated_lectures,
    list_messages,
    save_generated_lecture,
)

router = APIRouter(prefix="/api/tutor", tags=["tutor"])


def _require_local_student(db: Session) -> Student:
    student = get_local_student(db)
    if student is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Local student profile not found.")
    return student


def _require_active_topic(db: Session, topic_slug: str) -> Topic:
    topic = db.execute(
        select(Topic).where(Topic.slug == topic_slug, Topic.is_active.is_(True))
    ).scalar_one_or_none()
    if topic is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Active topic not found.")
    return topic


def _format_history(turns: tuple[ConversationTurn, ...]) -> str:
    if not turns:
        return "(no prior messages)"
    return "\n".join(f"{t.role}: {t.content}" for t in turns)


def _to_lecture_response(row: GeneratedLecture) -> GeneratedLectureResponse:
    return GeneratedLectureResponse(
        id=row.id,
        topic_id=row.topic_id,
        difficulty_level=row.difficulty_level,
        content=json.loads(row.content_json),
        provenance=AIProvenance.model_validate_json(row.provenance_json),
        created_at=row.created_at,
    )


def _to_conversation_response(row: TopicConversation) -> ConversationResponse:
    return ConversationResponse(
        id=row.id,
        topic_id=row.topic_id,
        title=row.title,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _to_message_response(row: TopicMessage) -> ChatMessageResponse:
    return ChatMessageResponse(
        id=row.id,
        conversation_id=row.conversation_id,
        role=row.role,
        content=row.content,
        provenance=AIProvenance.model_validate_json(row.provenance_json) if row.provenance_json else None,
        created_at=row.created_at,
    )


def _to_summary_response(row: TopicConversationSummary) -> ConversationSummaryResponse:
    return ConversationSummaryResponse(
        id=row.id,
        conversation_id=row.conversation_id,
        summary_text=row.summary_text,
        provenance=AIProvenance.model_validate_json(row.provenance_json),
        created_at=row.created_at,
    )


@router.post("/explain", response_model=AITaskResponse)
def explain_concept(
    payload: TutorExplainRequest,
    db: Session = Depends(get_db),
    provider: LLMProvider = Depends(get_llm_provider),
) -> AITaskResponse:
    _require_local_student(db)
    topic = _require_active_topic(db, payload.topic_slug)
    if payload.concept_slug is not None:
        concept = db.execute(
            select(Concept).where(Concept.slug == payload.concept_slug, Concept.is_active.is_(True))
        ).scalar_one_or_none()
        if concept is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Active concept not found.")

    ctx = assemble_ai_context(
        db,
        context_type="concept_explanation",
        topic_slug=topic.slug,
        include_student_preferences=True,
    )
    language = (ctx.curriculum.language_slug if ctx.curriculum else None) or (
        ctx.preferences.preferred_language if ctx.preferences else "language-neutral"
    )
    difficulty = ctx.preferences.preferred_difficulty if ctx.preferences else topic.difficulty_level
    style = ctx.preferences.preferred_explanation_style if ctx.preferences else "balanced"

    try:
        return run_tutor_generation(
            provider,
            task_family="concept_explanation",
            template_id="tutor_explain",
            template_version=1,
            render_vars={
                "topic_title": topic.title,
                "language": language,
                "difficulty": difficulty,
                "explanation_style": style,
                "question": payload.question.strip(),
            },
            topic_slug=topic.slug,
            concept_slug=payload.concept_slug,
        )
    except TutorOrchestrationError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"error_code": exc.error_code, "message": exc.message}) from exc


@router.post("/lectures", response_model=GeneratedLectureResponse, status_code=status.HTTP_201_CREATED)
def generate_lecture(
    payload: LectureGenerateRequest,
    db: Session = Depends(get_db),
    provider: LLMProvider = Depends(get_llm_provider),
) -> GeneratedLectureResponse:
    student = _require_local_student(db)
    topic = _require_active_topic(db, payload.topic_slug)

    ctx = assemble_ai_context(
        db,
        context_type="lecture_generation",
        topic_slug=topic.slug,
        include_student_preferences=True,
    )
    language = (ctx.curriculum.language_slug if ctx.curriculum else None) or (
        ctx.preferences.preferred_language if ctx.preferences else "language-neutral"
    )
    style = ctx.preferences.preferred_explanation_style if ctx.preferences else "balanced"

    try:
        ai_res = run_tutor_generation(
            provider,
            task_family="lecture_generation",
            template_id="lecture_generate",
            template_version=1,
            render_vars={
                "topic_title": topic.title,
                "language": language,
                "difficulty": payload.difficulty_level,
                "explanation_style": style,
            },
            topic_slug=topic.slug,
        )
    except TutorOrchestrationError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"error_code": exc.error_code, "message": exc.message}) from exc

    if (
        ai_res.validation_status != "valid"
        or not ai_res.summary_text
        or not ai_res.summary_text.strip()
        or len(ai_res.structured_items) < 4
    ):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={
                "error_code": "invalid_lecture_structure",
                "message": "Generated lecture must include explanation, examples, common mistakes, and summary.",
            },
        )

    lecture = save_generated_lecture(
        db,
        student_id=student.id,
        topic_id=topic.id,
        difficulty_level=payload.difficulty_level,
        content={
            "summary_text": ai_res.summary_text,
            "structured_items": ai_res.structured_items,
        },
        provenance=ai_res.provenance,
    )
    return _to_lecture_response(lecture)


@router.get("/lectures", response_model=list[GeneratedLectureResponse])
def get_saved_lectures(
    topic_slug: str = Query(min_length=1, max_length=120),
    difficulty_level: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[GeneratedLectureResponse]:
    student = _require_local_student(db)
    topic = _require_active_topic(db, topic_slug)
    if difficulty_level is not None and difficulty_level not in ("beginner", "intermediate", "advanced"):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid difficulty_level.")
    rows = list_generated_lectures(
        db,
        student_id=student.id,
        topic_id=topic.id,
        difficulty_level=difficulty_level,
    )
    return [_to_lecture_response(r) for r in rows]


@router.get("/conversations", response_model=list[ConversationResponse])
def get_conversations(
    topic_slug: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[ConversationResponse]:
    student = _require_local_student(db)
    topic_id: str | None = None
    if topic_slug is not None:
        topic_id = _require_active_topic(db, topic_slug).id
    rows = list_conversations(db, student_id=student.id, topic_id=topic_id, limit=limit, offset=offset)
    return [_to_conversation_response(r) for r in rows]


@router.post("/conversations", response_model=ConversationResponse, status_code=status.HTTP_201_CREATED)
def post_conversation(
    payload: ConversationCreateRequest,
    db: Session = Depends(get_db),
) -> ConversationResponse:
    student = _require_local_student(db)
    topic = _require_active_topic(db, payload.topic_slug)
    try:
        conv = create_conversation(db, student_id=student.id, topic_id=topic.id, title=payload.title)
    except TutorValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    return _to_conversation_response(conv)


@router.get("/conversations/{conversation_id}/messages", response_model=list[ChatMessageResponse])
def get_conversation_messages(
    conversation_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[ChatMessageResponse]:
    student = _require_local_student(db)
    try:
        rows = list_messages(db, student_id=student.id, conversation_id=conversation_id, limit=limit, offset=offset)
    except TutorNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return [_to_message_response(r) for r in rows]


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=ChatTurnResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_conversation_message(
    conversation_id: str,
    payload: ChatMessageCreateRequest,
    db: Session = Depends(get_db),
    provider: LLMProvider = Depends(get_llm_provider),
) -> ChatTurnResponse:
    student = _require_local_student(db)
    cleaned_msg = payload.content.strip()
    if not cleaned_msg:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Message content cannot be empty.")

    try:
        conv = get_conversation(db, student_id=student.id, conversation_id=conversation_id)
    except TutorNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    topic = db.execute(select(Topic).where(Topic.id == conv.topic_id)).scalar_one()
    prior_rows = list_messages(db, student_id=student.id, conversation_id=conv.id, limit=MAX_HISTORY_TURNS)
    turns = [
        ConversationTurn(role=r.role, content=r.content, created_at=r.created_at.isoformat())
        for r in prior_rows
    ]
    ctx = assemble_ai_context(
        db,
        context_type="conversation_response",
        topic_slug=topic.slug,
        include_student_preferences=True,
        conversation_history=turns,
    )
    language = (ctx.curriculum.language_slug if ctx.curriculum else None) or (
        ctx.preferences.preferred_language if ctx.preferences else "language-neutral"
    )
    difficulty = ctx.preferences.preferred_difficulty if ctx.preferences else topic.difficulty_level

    try:
        ai_res = run_tutor_generation(
            provider,
            task_family="conversation_response",
            template_id="chat_reply",
            template_version=1,
            render_vars={
                "topic_title": topic.title,
                "language": language,
                "difficulty": difficulty,
                "history": _format_history(ctx.conversation_history),
                "message": cleaned_msg,
            },
            topic_slug=topic.slug,
        )
    except TutorOrchestrationError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"error_code": exc.error_code, "message": exc.message}) from exc

    if ai_res.validation_status != "valid" or not ai_res.summary_text or not ai_res.summary_text.strip():
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"error_code": "invalid_chat_reply", "message": "Model returned an empty or invalid reply."},
        )

    # Atomically persist both user message and validated assistant reply.
    user_msg = TopicMessage(conversation_id=conv.id, role="user", content=cleaned_msg, provenance_json=None)
    asst_msg = TopicMessage(
        conversation_id=conv.id,
        role="assistant",
        content=ai_res.summary_text.strip(),
        provenance_json=ai_res.provenance.model_dump_json(),
    )
    with transaction_scope(db):
        db.add(user_msg)
        db.flush()
        db.add(asst_msg)
        conv.updated_at = utc_now()
        db.flush()

    return ChatTurnResponse(
        user_message=_to_message_response(user_msg),
        assistant_message=_to_message_response(asst_msg),
    )


@router.post(
    "/conversations/{conversation_id}/summary",
    response_model=ConversationSummaryResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_conversation_summary(
    conversation_id: str,
    db: Session = Depends(get_db),
    provider: LLMProvider = Depends(get_llm_provider),
) -> ConversationSummaryResponse:
    student = _require_local_student(db)
    try:
        conv = get_conversation(db, student_id=student.id, conversation_id=conversation_id)
    except TutorNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    topic = db.execute(select(Topic).where(Topic.id == conv.topic_id)).scalar_one()
    prior_rows = list_messages(db, student_id=student.id, conversation_id=conv.id, limit=MAX_HISTORY_TURNS)
    turns = [
        ConversationTurn(role=r.role, content=r.content, created_at=r.created_at.isoformat())
        for r in prior_rows
    ]
    ctx = assemble_ai_context(
        db,
        context_type="summary_revision",
        topic_slug=topic.slug,
        conversation_history=turns,
    )

    try:
        ai_res = run_tutor_generation(
            provider,
            task_family="summary_revision",
            template_id="chat_summarize",
            template_version=1,
            render_vars={
                "topic_title": topic.title,
                "history": _format_history(ctx.conversation_history),
            },
            topic_slug=topic.slug,
        )
    except TutorOrchestrationError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"error_code": exc.error_code, "message": exc.message}) from exc

    if ai_res.validation_status != "valid" or not ai_res.summary_text or not ai_res.summary_text.strip():
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"error_code": "invalid_summary", "message": "Model returned an empty or invalid summary."},
        )

    summary = add_summary(
        db,
        student_id=student.id,
        conversation_id=conv.id,
        summary_text=ai_res.summary_text.strip(),
        provenance=ai_res.provenance,
    )
    return _to_summary_response(summary)
