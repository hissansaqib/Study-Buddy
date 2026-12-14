from datetime import datetime, timezone
import json
import re
from typing import Annotated, Literal
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.ai import get_llm_provider
from app.config import settings
from app.db.session import SessionLocal, get_db, transaction_scope
from app.models.ai_tutor import (
    ConversationTag,
    GENERAL_CATEGORIES,
    GeneratedLecture,
    TopicConversation,
    TopicConversationSummary,
    TopicMessage,
)
from app.models.curriculum import Concept, ProgrammingLanguage, Subtopic, Topic
from app.models.learning_profile import RecurringMistakeRecord
from app.models.pdf_document import PdfDocument
from app.models.student import Student, StudentSettings, utc_now
from app.repositories.student_repo import get_local_student
from app.schemas.ai import AIProvenance, AITaskResponse
from app.schemas.learning_event import LearningEventCreate
from app.schemas.tutor import (
    ChatMessageContinueRequest,
    ChatMessageCreateRequest,
    ChatMessageResponse,
    ChatTurnResponse,
    ConversationConfirmConceptsRequest,
    ConversationCreateRequest,
    ConversationRenameRequest,
    ConversationResponse,
    ConversationRevisionResponse,
    ConversationSummaryResponse,
    ConversationTagResponse,
    GeneratedLectureResponse,
    LectureGenerateRequest,
    PrerequisiteCheckRequest,
    PrerequisiteCheckResponse,
    PrerequisiteResolveRequest,
    PrerequisiteResolveResponse,
    TopicDetectRequest,
    TopicDetectResponse,
    TutorExplainRequest,
)
from app.services.prerequisite_readiness import (
    PrerequisiteConversationNotFoundError,
    TopicNotFoundError,
    check_tutor_prerequisites,
    resolve_tutor_prerequisites,
)
from app.services.ai_admission import AIAdmissionBusyError, AdmissionLease, ai_admission
from app.services.ai_context import (
    AIRequestContext,
    ConversationTurn,
    MAX_HISTORY_TURNS,
    PDF_MAX_HISTORY_TURNS,
    assemble_ai_context,
    build_student_memory_prompt_block,
    estimate_tokens_conservative,
    format_profile_context_for_prompt,
    trim_chat_history_for_context,
    trim_chat_history_with_summary,
)
from app.services.ai_diagnostics import log_ai_event
from app.services.learning_event_service import record_learning_event
from app.services.llm_provider import (
    LLMCancelledError,
    LLMChatMessage,
    LLMChatRequest,
    LLMConnectionError,
    LLMMalformedResponseError,
    LLMModelUnavailableError,
    LLMProvider,
    LLMProviderError,
    LLMTimeoutError,
    StreamMetadata,
    StreamOutputGuard,
    iter_chat_stream_with_disconnect,
    resolve_chat_max_output_tokens,
)
from app.services.pdf_service import (
    PDF_EXCERPTS_MAX_CHARS,
    PDF_SUMMARY_MAX_CHARS,
    format_pdf_excerpts_for_prompt,
    retrieve_pdf_chunks_for_query,
)
from app.services.prompt_templates import prompt_registry
from app.services.topic_detection import (
    ConversationClassificationContext,
    detect_curriculum_matches,
    detect_topic_and_concepts,
    generate_auto_title,
)
from app.services.tutor_orchestrator import TutorOrchestrationError, run_tutor_generation
from app.services.tutor_persistence import (
    TutorConflictError,
    TutorNotFoundError,
    TutorValidationError,
    add_summary,
    confirm_conversation_concepts,
    create_conversation,
    delete_conversation,
    get_conversation,
    get_latest_message,
    get_latest_summary,
    hydrate_tag_responses,
    list_conversations,
    list_generated_lectures,
    list_messages,
    list_recent_messages,
    list_tags_for_conversations,
    merge_continuation_text,
    rename_conversation,
    save_generated_lecture,
    upsert_conversation_tag,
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


def _parse_json_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [str(item) for item in parsed if isinstance(item, str)]
    except Exception:
        pass
    return []


def _format_history(turns: tuple[ConversationTurn, ...]) -> str:
    if not turns:
        return "(no prior messages)"
    return "\n".join(f"{t.role}: {t.content}" for t in turns)


def _format_question_with_profile(question: str, ctx: AIRequestContext) -> str:
    summary = format_profile_context_for_prompt(ctx)
    if not summary:
        return question
    return f"{question}\n\n[Student Learning Context: {summary}]"


def _to_lecture_response(row: GeneratedLecture) -> GeneratedLectureResponse:
    return GeneratedLectureResponse(
        id=row.id,
        topic_id=row.topic_id,
        conversation_id=row.conversation_id,
        custom_topic_title=row.custom_topic_title,
        language_slug=row.language_slug,
        confirmed_concept_slugs=_parse_json_list(row.detected_concept_slugs_json),
        custom_concept_labels=_parse_json_list(row.custom_concept_labels_json),
        difficulty_level=row.difficulty_level,
        content=json.loads(row.content_json),
        provenance=AIProvenance.model_validate_json(row.provenance_json),
        created_at=row.created_at,
    )


def _to_conversation_response(
    db: Session,
    row: TopicConversation,
    *,
    suggested_concept_slugs: list[str] | None = None,
    preloaded_tags: list[ConversationTag] | None = None,
) -> ConversationResponse:
    topic_slug: str | None = None
    topic_title: str | None = None
    if row.topic_id is not None:
        topic_row = db.execute(select(Topic.slug, Topic.title).where(Topic.id == row.topic_id)).one_or_none()
        if topic_row is not None:
            topic_slug, topic_title = topic_row[0], topic_row[1]
    subtopic_slug: str | None = None
    subtopic_title: str | None = None
    if row.subtopic_id is not None:
        sub_row = db.execute(
            select(Subtopic.slug, Subtopic.title).where(Subtopic.id == row.subtopic_id)
        ).one_or_none()
        if sub_row is not None:
            subtopic_slug, subtopic_title = sub_row[0], sub_row[1]
    raw_tags = preloaded_tags if preloaded_tags is not None else list_tags_for_conversations(db, [row.id]).get(row.id, [])
    return ConversationResponse(
        id=row.id,
        topic_id=row.topic_id,
        topic_slug=topic_slug,
        topic_title=topic_title,
        subtopic_id=row.subtopic_id,
        subtopic_slug=subtopic_slug,
        subtopic_title=subtopic_title,
        pdf_document_id=row.pdf_document_id,
        custom_topic_title=row.custom_topic_title,
        language_slug=row.language_slug,
        general_category=row.general_category,
        title=row.title,
        confirmed_concept_slugs=_parse_json_list(row.detected_concept_slugs_json),
        suggested_concept_slugs=suggested_concept_slugs or [],
        custom_concept_labels=_parse_json_list(row.custom_concept_labels_json),
        tags=hydrate_tag_responses(db, raw_tags),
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


@router.post("/detect-topic", response_model=TopicDetectResponse)
def detect_topic_preview(
    payload: TopicDetectRequest,
    db: Session = Depends(get_db),
    provider: LLMProvider = Depends(get_llm_provider),
) -> TopicDetectResponse:
    _require_local_student(db)
    try:
        res = detect_topic_and_concepts(
            db,
            query=payload.query,
            language_slug=payload.language_slug,
            provider=provider if payload.use_ai else None,
            use_ai=payload.use_ai,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    return TopicDetectResponse(
        matched_topic_id=res.matched_topic_id,
        matched_topic_slug=res.matched_topic_slug,
        matched_topic_title=res.matched_topic_title,
        custom_topic_title=res.custom_topic_title,
        language_slug=res.language_slug,  # type: ignore[arg-type]
        suggested_concept_slugs=list(res.suggested_concept_slugs),
        custom_concept_labels=list(res.custom_concept_labels),
        auto_title=res.auto_title,
        detection_source=res.detection_source,
    )


@router.post("/check-prerequisites", response_model=PrerequisiteCheckResponse)
def post_check_prerequisites(
    payload: PrerequisiteCheckRequest,
    db: Session = Depends(get_db),
) -> PrerequisiteCheckResponse:
    student = _require_local_student(db)
    try:
        return check_tutor_prerequisites(
            db,
            student_id=student.id,
            message=payload.message,
            language_slug=payload.language_slug,
            conversation_id=payload.conversation_id,
        )
    except PrerequisiteConversationNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/resolve-prerequisites", response_model=PrerequisiteResolveResponse)
def post_resolve_prerequisites(
    payload: PrerequisiteResolveRequest,
    db: Session = Depends(get_db),
) -> PrerequisiteResolveResponse:
    student = _require_local_student(db)
    try:
        return resolve_tutor_prerequisites(
            db,
            student_id=student.id,
            conversation_id=payload.conversation_id,
            target_topic_slug=payload.target_topic_slug,
            prerequisite_topic_slugs=payload.prerequisite_topic_slugs,
            action=payload.action,
            original_message=payload.original_message,
        )
    except (PrerequisiteConversationNotFoundError, TopicNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/explain", response_model=AITaskResponse)
def explain_concept(
    payload: TutorExplainRequest,
    db: Session = Depends(get_db),
    provider: LLMProvider = Depends(get_llm_provider),
) -> AITaskResponse:
    _require_local_student(db)
    topic: Topic | None = None
    cleaned_custom = (payload.custom_topic_title or "").strip() or None
    if payload.topic_slug is not None:
        topic = _require_active_topic(db, payload.topic_slug)
    elif cleaned_custom is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Either topic_slug or custom_topic_title is required.",
        )

    if payload.concept_slug is not None:
        concept = db.execute(
            select(Concept).where(Concept.slug == payload.concept_slug, Concept.is_active.is_(True))
        ).scalar_one_or_none()
        if concept is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Active concept not found.")

    ctx = assemble_ai_context(
        db,
        context_type="concept_explanation",
        topic_slug=topic.slug if topic else None,
        custom_topic_title=cleaned_custom,
        language_slug=payload.language_slug,
        confirmed_concept_slugs=[payload.concept_slug] if payload.concept_slug else None,
        include_student_preferences=True,
        include_learning_profile=True,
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
    topic_title = topic.title if topic else (cleaned_custom or "Programming Topic")

    try:
        return run_tutor_generation(
            provider,
            task_family="concept_explanation",
            template_id="tutor_explain",
            template_version=1,
            render_vars={
                "topic_title": topic_title,
                "language": language,
                "difficulty": difficulty,
                "explanation_style": style,
                "question": _format_question_with_profile(payload.question.strip(), ctx),
            },
            topic_slug=topic.slug if topic else None,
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
    conv: TopicConversation | None = None
    if payload.conversation_id is not None:
        try:
            conv = get_conversation(db, student_id=student.id, conversation_id=payload.conversation_id)
        except TutorNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    topic: Topic | None = None
    cleaned_custom = (payload.custom_topic_title or "").strip() or None
    if payload.topic_slug is not None:
        topic = _require_active_topic(db, payload.topic_slug)
    elif conv is not None and conv.topic_id is not None:
        topic = db.execute(select(Topic).where(Topic.id == conv.topic_id)).scalar_one_or_none()
    elif conv is not None and conv.custom_topic_title:
        cleaned_custom = conv.custom_topic_title
    elif cleaned_custom is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Either topic_slug, custom_topic_title, or conversation_id is required.",
        )

    effective_lang = payload.language_slug or (conv.language_slug if conv else None)
    confirmed_concepts = _parse_json_list(conv.detected_concept_slugs_json) if conv else []
    custom_labels = _parse_json_list(conv.custom_concept_labels_json) if conv else []

    ctx = assemble_ai_context(
        db,
        context_type="lecture_generation",
        topic_slug=topic.slug if topic else None,
        custom_topic_title=cleaned_custom,
        language_slug=effective_lang,
        confirmed_concept_slugs=confirmed_concepts,
        custom_concept_labels=custom_labels,
        include_student_preferences=True,
        include_learning_profile=True,
    )
    language = (
        effective_lang
        or (ctx.curriculum.language_slug if ctx.curriculum else None)
        or (ctx.preferences.preferred_language if ctx.preferences else "language-neutral")
    )
    style = ctx.preferences.preferred_explanation_style if ctx.preferences else "balanced"
    topic_title = topic.title if topic else (cleaned_custom or "Programming Topic")
    profile_note = format_profile_context_for_prompt(ctx)
    style_with_profile = f"{style} ({profile_note})" if profile_note else style

    try:
        ai_res = run_tutor_generation(
            provider,
            task_family="lecture_generation",
            template_id="lecture_generate",
            template_version=1,
            render_vars={
                "topic_title": topic_title,
                "language": language,
                "difficulty": payload.difficulty_level,
                "explanation_style": style_with_profile,
            },
            topic_slug=topic.slug if topic else None,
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
        topic_id=topic.id if topic else None,
        conversation_id=conv.id if conv else None,
        custom_topic_title=None if topic else cleaned_custom,
        language_slug=effective_lang if effective_lang in ("python", "cpp", "java") else None,
        confirmed_concept_slugs=confirmed_concepts,
        custom_concept_labels=custom_labels,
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
    topic_slug: Annotated[str | None, Query(min_length=1, max_length=120)] = None,
    conversation_id: Annotated[str | None, Query(min_length=1, max_length=36)] = None,
    difficulty_level: Annotated[str | None, Query()] = None,
    db: Session = Depends(get_db),
) -> list[GeneratedLectureResponse]:
    student = _require_local_student(db)
    topic_id: str | None = None
    if topic_slug is not None:
        topic_id = _require_active_topic(db, topic_slug).id
    if conversation_id is not None:
        try:
            get_conversation(db, student_id=student.id, conversation_id=conversation_id)
        except TutorNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    if difficulty_level is not None and difficulty_level not in ("beginner", "intermediate", "advanced"):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid difficulty_level.")
    rows = list_generated_lectures(
        db,
        student_id=student.id,
        topic_id=topic_id,
        conversation_id=conversation_id,
        difficulty_level=difficulty_level,
    )
    return [_to_lecture_response(r) for r in rows]


@router.get("/conversations", response_model=list[ConversationResponse])
def get_conversations(
    topic_slug: Annotated[str | None, Query()] = None,
    subtopic_slug: Annotated[str | None, Query()] = None,
    concept_slug: Annotated[str | None, Query()] = None,
    general_category: Annotated[str | None, Query()] = None,
    chat_type: Annotated[Literal["all", "tutor", "pdf"], Query()] = "all",
    q: Annotated[str | None, Query(max_length=200)] = None,
    language_slug: Annotated[Literal["python", "cpp", "java"] | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    db: Session = Depends(get_db),
) -> list[ConversationResponse]:
    student = _require_local_student(db)
    topic_id: str | None = None
    if topic_slug is not None:
        topic_id = _require_active_topic(db, topic_slug).id
    subtopic_id: str | None = None
    if subtopic_slug is not None:
        sub_stmt = select(Subtopic.id).where(Subtopic.slug == subtopic_slug, Subtopic.is_active.is_(True))
        if topic_id is not None:
            sub_stmt = sub_stmt.where(Subtopic.topic_id == topic_id)
        subtopic_id = db.execute(sub_stmt.limit(1)).scalar_one_or_none()
        if subtopic_id is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Active subtopic not found.")
    concept_id: str | None = None
    if concept_slug is not None:
        concept_id = db.execute(
            select(Concept.id).where(Concept.slug == concept_slug, Concept.is_active.is_(True))
        ).scalar_one_or_none()
        if concept_id is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Active concept not found.")
    if general_category is not None and general_category not in GENERAL_CATEGORIES:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid general_category.")
    rows = list_conversations(
        db,
        student_id=student.id,
        topic_id=topic_id,
        subtopic_id=subtopic_id,
        language_slug=language_slug,
        concept_id=concept_id,
        general_category=general_category,
        chat_type=chat_type,
        q=q,
        limit=limit,
        offset=offset,
    )
    tags_by_conv = list_tags_for_conversations(db, [r.id for r in rows])
    return [_to_conversation_response(db, r, preloaded_tags=tags_by_conv.get(r.id, [])) for r in rows]


@router.post("/conversations", response_model=ConversationResponse, status_code=status.HTTP_201_CREATED)
def post_conversation(
    payload: ConversationCreateRequest,
    db: Session = Depends(get_db),
    provider: LLMProvider = Depends(get_llm_provider),
) -> ConversationResponse:
    student = _require_local_student(db)
    cleaned_custom = (payload.custom_topic_title or "").strip() or None
    cleaned_prompt = (payload.prompt or "").strip() or None
    cleaned_title = (payload.title or "").strip() or None

    topic_id: str | None = None
    subtopic_id: str | None = None
    effective_lang: str | None = payload.language_slug
    general_category: str | None = None
    suggested_concepts: list[str] = []
    custom_labels: list[str] = list(payload.custom_concept_labels)
    detection = None

    if payload.topic_slug is not None:
        topic = _require_active_topic(db, payload.topic_slug)
        topic_id = topic.id
        if effective_lang is None and topic.language_id is not None:
            effective_lang = db.execute(
                select(ProgrammingLanguage.slug).where(ProgrammingLanguage.id == topic.language_id)
            ).scalar_one_or_none()
        resolved_title = cleaned_title or generate_auto_title(
            topic.title,
            language_slug=effective_lang,
            prompt_text=cleaned_prompt,
        )
    else:
        query_text = cleaned_custom or cleaned_prompt
        if query_text is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Provide topic_slug, custom_topic_title, or prompt to start a conversation.",
            )
        preferred_lang = db.execute(
            select(StudentSettings.preferred_language).where(StudentSettings.student_id == student.id)
        ).scalar_one_or_none()
        detection = detect_topic_and_concepts(
            db,
            query=query_text,
            language_slug=effective_lang,
            preferred_language=preferred_lang if preferred_lang in ("python", "cpp", "java") else None,
            provider=provider if payload.use_ai_detection else None,
            use_ai=payload.use_ai_detection,
        )
        topic_id = detection.matched_topic_id
        subtopic_id = detection.matched_subtopic_id
        cleaned_custom = None if topic_id is not None else (cleaned_custom or detection.custom_topic_title)
        if topic_id is not None:
            effective_lang = detection.language_slug or effective_lang
        else:
            from app.services.topic_detection import infer_language_slug
            inferred_explicit = infer_language_slug(query_text, explicit_language=payload.language_slug)
            effective_lang = inferred_explicit
        general_category = detection.general_category if topic_id is None else None
        suggested_concepts = list(detection.suggested_concept_slugs)
        if not custom_labels:
            custom_labels = list(detection.custom_concept_labels)
        resolved_title = cleaned_title or detection.auto_title

    try:
        effective_confirmed = list(payload.confirmed_concept_slugs)
        if cleaned_prompt is not None and not effective_confirmed and suggested_concepts:
            effective_confirmed = list(suggested_concepts)
        conv = create_conversation(
            db,
            student_id=student.id,
            topic_id=topic_id,
            subtopic_id=subtopic_id,
            title=resolved_title,
            custom_topic_title=cleaned_custom,
            language_slug=effective_lang,
            general_category=general_category,
            confirmed_concept_slugs=effective_confirmed,
            custom_concept_labels=custom_labels,
        )
        if detection is not None and detection.matched_subtopics:
            with transaction_scope(db):
                for m in detection.matched_subtopics:
                    upsert_conversation_tag(
                        db,
                        conversation_id=conv.id,
                        language_slug=m.language_slug or effective_lang,
                        topic_id=m.topic_id,
                        subtopic_id=m.subtopic_id,
                        concept_id=m.concept_id,
                        confidence=m.confidence_value,
                        source="auto",
                    )
        elif topic_id is not None:
            with transaction_scope(db):
                upsert_conversation_tag(
                    db,
                    conversation_id=conv.id,
                    language_slug=effective_lang,
                    topic_id=topic_id,
                    subtopic_id=subtopic_id,
                    confidence=1.0,
                    source="auto",
                )
    except TutorNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except TutorValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    return _to_conversation_response(db, conv, suggested_concept_slugs=suggested_concepts)


@router.patch("/conversations/{conversation_id}", response_model=ConversationResponse)
def patch_conversation_title(
    conversation_id: str,
    payload: ConversationRenameRequest,
    db: Session = Depends(get_db),
) -> ConversationResponse:
    student = _require_local_student(db)
    try:
        conv = rename_conversation(
            db,
            student_id=student.id,
            conversation_id=conversation_id,
            title=payload.title,
        )
    except TutorNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except TutorValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    return _to_conversation_response(db, conv)


@router.delete("/conversations/{conversation_id}")
def remove_conversation(
    conversation_id: str,
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    student = _require_local_student(db)
    try:
        delete_conversation(db, student_id=student.id, conversation_id=conversation_id)
    except TutorNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except TutorConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "PDF_CONVERSATION_MANAGED_BY_PDF",
                "message": str(exc),
            },
        ) from exc
    return {"deleted": True}


@router.post("/conversations/{conversation_id}/confirm-concepts", response_model=ConversationResponse)
def post_confirm_conversation_concepts(
    conversation_id: str,
    payload: ConversationConfirmConceptsRequest,
    db: Session = Depends(get_db),
) -> ConversationResponse:
    student = _require_local_student(db)
    try:
        conv = confirm_conversation_concepts(
            db,
            student_id=student.id,
            conversation_id=conversation_id,
            concept_slugs=payload.concept_slugs,
        )
    except TutorNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except TutorValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    return _to_conversation_response(db, conv)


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


def _build_pdf_grounding_vars(
    db: Session,
    *,
    pdf_document_id: str,
    query_text: str,
    fallback_title: str,
) -> tuple[str, str, str]:
    """Return (pdf_title, bounded_summary_<=1800, bounded_excerpts_<=3500) for a PDF-linked chat."""
    pdf_doc = db.execute(select(PdfDocument).where(PdfDocument.id == pdf_document_id)).scalar_one_or_none()
    pdf_title = pdf_doc.title if pdf_doc is not None else fallback_title
    if pdf_doc is not None and pdf_doc.summary_status == "ready" and pdf_doc.ai_summary:
        raw_summary = pdf_doc.ai_summary.strip()
        if len(raw_summary) > PDF_SUMMARY_MAX_CHARS:
            pdf_summary = raw_summary[: PDF_SUMMARY_MAX_CHARS - 3].rstrip() + "..."
        else:
            pdf_summary = raw_summary
    else:
        pdf_summary = "(Document summary is not ready yet; rely directly on the retrieved PDF excerpts below.)"

    chunks = retrieve_pdf_chunks_for_query(
        db,
        pdf_document_id=pdf_document_id,
        query_text=query_text,
        max_chars=PDF_EXCERPTS_MAX_CHARS,
    )
    pdf_excerpts = format_pdf_excerpts_for_prompt(chunks, max_chars=PDF_EXCERPTS_MAX_CHARS)
    return pdf_title, pdf_summary, pdf_excerpts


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

    topic = (
        db.execute(select(Topic).where(Topic.id == conv.topic_id)).scalar_one_or_none()
        if conv.topic_id is not None
        else None
    )
    history_limit = PDF_MAX_HISTORY_TURNS if conv.pdf_document_id is not None else MAX_HISTORY_TURNS
    prior_rows = list_messages(db, student_id=student.id, conversation_id=conv.id, limit=history_limit)
    turns = [
        ConversationTurn(role=r.role, content=r.content, created_at=r.created_at.isoformat())
        for r in prior_rows
    ]
    # Trim oldest turns if latest message is long (e.g. up to 16k chars) under num_ctx=8192
    msg_budget = max(0, (settings.ollama_num_ctx - 1024) - estimate_tokens_conservative(cleaned_msg) - 400)
    kept_turns: list[ConversationTurn] = []
    used_toks = 0
    for t in reversed(turns):
        cost = estimate_tokens_conservative(t.content) + 8
        if used_toks + cost > msg_budget:
            break
        kept_turns.append(t)
        used_toks += cost
    kept_turns.reverse()
    turns = kept_turns
    confirmed_concepts = _parse_json_list(conv.detected_concept_slugs_json)
    custom_labels = _parse_json_list(conv.custom_concept_labels_json)
    ctx = assemble_ai_context(
        db,
        context_type="conversation_response",
        topic_slug=topic.slug if topic else None,
        custom_topic_title=conv.custom_topic_title,
        language_slug=conv.language_slug,
        confirmed_concept_slugs=confirmed_concepts,
        custom_concept_labels=custom_labels,
        include_student_preferences=True,
        include_learning_profile=True,
        conversation_history=turns,
        max_history_turns=history_limit,
        pdf_document_id=conv.pdf_document_id,
    )
    language = (
        conv.language_slug
        or (ctx.curriculum.language_slug if ctx.curriculum else None)
        or (ctx.preferences.preferred_language if ctx.preferences else "language-neutral")
    )
    difficulty = (
        ctx.preferences.preferred_difficulty
        if ctx.preferences
        else (topic.difficulty_level if topic else "beginner")
    )
    topic_title = topic.title if topic else (conv.custom_topic_title or conv.title)

    try:
        if conv.pdf_document_id is not None:
            pdf_title, pdf_summary, pdf_excerpts = _build_pdf_grounding_vars(
                db,
                pdf_document_id=conv.pdf_document_id,
                query_text=cleaned_msg,
                fallback_title=topic_title,
            )
            ai_res = run_tutor_generation(
                provider,
                task_family="conversation_response",
                template_id="pdf_tutor_chat_reply",
                template_version=1,
                render_vars={
                    "pdf_title": pdf_title,
                    "language": language,
                    "difficulty": difficulty,
                    "pdf_summary": pdf_summary,
                    "pdf_excerpts": pdf_excerpts,
                    "history": _format_history(ctx.conversation_history),
                    "message": _format_question_with_profile(cleaned_msg, ctx),
                },
                topic_slug=topic.slug if topic else None,
            )
        else:
            ai_res = run_tutor_generation(
                provider,
                task_family="conversation_response",
                template_id="chat_reply",
                template_version=1,
                render_vars={
                    "topic_title": topic_title,
                    "language": language,
                    "difficulty": difficulty,
                    "history": _format_history(ctx.conversation_history),
                    "message": _format_question_with_profile(cleaned_msg, ctx),
                },
                topic_slug=topic.slug if topic else None,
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


def _run_silent_background_detection(
    db: Session,
    conv: TopicConversation,
    message_text: str,
    *,
    preferred_language: str | None = None,
    assistant_response: str | None = None,
):
    """Silently detect language, curriculum subtopics, and general_category without fabricating mastery."""
    try:
        detection = detect_curriculum_matches(
            db,
            query=message_text,
            language_slug=conv.language_slug,
            preferred_language=preferred_language,
            conversation_context=ConversationClassificationContext(
                language_slug=conv.language_slug,
                topic_id=conv.topic_id,
                subtopic_id=conv.subtopic_id,
            ),
            assistant_response=assistant_response,
        )
    except ValueError:
        return None

    if conv.pdf_document_id is None:
        if detection.language_slug in ("python", "cpp", "java"):
            if conv.language_slug is None or (
                conv.topic_id is None and detection.matched_topic_id is not None
            ):
                conv.language_slug = detection.language_slug
        if conv.topic_id is None and detection.matched_topic_id is not None:
            conv.topic_id = detection.matched_topic_id
            conv.general_category = None
        if detection.matched_subtopic_id is not None and (
            conv.topic_id is None or conv.topic_id == detection.matched_topic_id
        ):
            conv.subtopic_id = detection.matched_subtopic_id
        if conv.topic_id is None and detection.general_category is not None:
            conv.general_category = detection.general_category

        for m in detection.matched_subtopics:
            upsert_conversation_tag(
                db,
                conversation_id=conv.id,
                language_slug=m.language_slug or conv.language_slug,
                topic_id=m.topic_id,
                subtopic_id=m.subtopic_id,
                concept_id=m.concept_id,
                confidence=m.confidence_value,
                source="auto",
            )
    else:
        # PDF-linked chat: never overwrite custom_topic_title or title; merge matched tags or set general_category if untagged.
        if detection.matched_subtopics:
            if conv.language_slug is None and detection.language_slug in ("python", "cpp", "java"):
                conv.language_slug = detection.language_slug
            if conv.topic_id is None and detection.matched_topic_id is not None:
                conv.topic_id = detection.matched_topic_id
                conv.subtopic_id = detection.matched_subtopic_id
                conv.general_category = None
            for m in detection.matched_subtopics[:2]:
                upsert_conversation_tag(
                    db,
                    conversation_id=conv.id,
                    language_slug=m.language_slug or conv.language_slug,
                    topic_id=m.topic_id,
                    subtopic_id=m.subtopic_id,
                    concept_id=m.concept_id,
                    confidence=m.confidence_value,
                    source="auto",
                )
        elif conv.topic_id is None and conv.general_category is None and detection.general_category is not None:
            has_any_tag = (
                db.execute(
                    select(ConversationTag.id).where(ConversationTag.conversation_id == conv.id).limit(1)
                ).scalar_one_or_none()
                is not None
            )
            if not has_any_tag:
                conv.general_category = detection.general_category

    existing_slugs = _parse_json_list(conv.detected_concept_slugs_json)
    seen_slugs = set(existing_slugs)
    for slug in detection.suggested_concept_slugs:
        if slug not in seen_slugs and len(existing_slugs) < 20:
            seen_slugs.add(slug)
            existing_slugs.append(slug)
    conv.detected_concept_slugs_json = json.dumps(existing_slugs)

    existing_labels = _parse_json_list(conv.custom_concept_labels_json)
    seen_labels = {lbl.lower() for lbl in existing_labels}
    for lbl in detection.custom_concept_labels:
        if lbl.lower() not in seen_labels and len(existing_labels) < 20:
            seen_labels.add(lbl.lower())
            existing_labels.append(lbl)
    conv.custom_concept_labels_json = json.dumps(existing_labels)
    return detection


def _sse_event(payload: dict[str, object]) -> str:
    return f"data: {json.dumps(payload)}\n\n"


def _map_stream_error(exc: Exception) -> tuple[str, str]:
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


def _refresh_rolling_summary_background(
    student_id: str,
    conversation_id: str,
    older_turns: list[tuple[str, str]],
    existing_summary: str | None,
) -> None:
    """Cooperatively refresh TopicConversationSummary in the background without blocking SSE done."""
    if not older_turns:
        return
    try:
        lease = AdmissionLease(ai_admission, wait_seconds=0.0, background=True)
    except AIAdmissionBusyError:
        return

    try:
        transcript_lines = []
        if existing_summary and existing_summary.strip():
            transcript_lines.append(f"Previous summary: {existing_summary.strip()[:400]}")
        for role, content in older_turns[-10:]:
            snippet = re.sub(r"\s+", " ", content).strip()[:300]
            if snippet:
                transcript_lines.append(f"{role}: {snippet}")
        if not transcript_lines:
            return

        from app.services.llm_provider import OllamaProvider

        provider = OllamaProvider()
        resp = provider.chat(
            LLMChatRequest(
                messages=[
                    LLMChatMessage(
                        role="system",
                        content=(
                            "Summarize the earlier programming conversation turns concisely in 3-5 bullet points "
                            "(under 700 characters), preserving key concepts, code symbols, and student questions."
                        ),
                    ),
                    LLMChatMessage(role="user", content="\n".join(transcript_lines)),
                ],
                temperature=0.2,
                max_tokens=256,
                timeout_seconds=25.0,
                cancel_check=lambda: ai_admission.has_interactive_waiters(),
            )
        )
        cleaned_summary = resp.text.strip()[:900]
        if not cleaned_summary:
            return
        prov = AIProvenance(
            task_family="summary_revision",
            template_id="rolling_summary_bg",
            template_version=1,
            model=resp.model,
            provider=resp.provider,
            generated_at=datetime.now(timezone.utc),
        )
        with SessionLocal() as bg_db:
            add_summary(
                bg_db,
                student_id=student_id,
                conversation_id=conversation_id,
                summary_text=cleaned_summary,
                provenance=prov,
            )
    except Exception:
        # Non-fatal: deterministic summary is already persisted if needed.
        return
    finally:
        lease.release()


@router.post("/conversations/{conversation_id}/messages/stream")
def post_conversation_message_stream(
    conversation_id: str,
    payload: ChatMessageCreateRequest,
    request: Request = None,  # type: ignore[assignment]
    background_tasks: BackgroundTasks = None,  # type: ignore[assignment]
    db: Session = Depends(get_db),
    provider: LLMProvider = Depends(get_llm_provider),
) -> StreamingResponse:
    student = _require_local_student(db)
    cleaned_msg = payload.content.strip()
    if not cleaned_msg:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Message content cannot be empty.")

    try:
        conv = get_conversation(db, student_id=student.id, conversation_id=conversation_id)
    except TutorNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    try:
        lease = AdmissionLease(ai_admission, wait_seconds=settings.ai_interactive_wait_seconds)
    except AIAdmissionBusyError as exc:
        log_ai_event(
            event="ai.tutor_stream_failed",
            status_code="busy",
            template_id="tutor_chat_system",
            template_version=1,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"error_code": "busy", "message": "Local AI runtime is busy with another request."},
        ) from exc

    try:
        preferred_lang = db.execute(
            select(StudentSettings.preferred_language).where(StudentSettings.student_id == student.id)
        ).scalar_one_or_none()
        # Persist the user's message first and silently update topic/concept/conversation_tags for non-PDF chats.
        user_msg = TopicMessage(conversation_id=conv.id, role="user", content=cleaned_msg, provenance_json=None)
        bg_detection = None
        with transaction_scope(db):
            db.add(user_msg)
            if conv.pdf_document_id is None:
                bg_detection = _run_silent_background_detection(
                    db,
                    conv,
                    cleaned_msg,
                    preferred_language=preferred_lang if preferred_lang in ("python", "cpp", "java") else None,
                )
            conv.updated_at = utc_now()
            db.flush()

        topic = (
            db.execute(select(Topic).where(Topic.id == conv.topic_id)).scalar_one_or_none()
            if conv.topic_id is not None
            else None
        )

        stream_history_limit = PDF_MAX_HISTORY_TURNS if conv.pdf_document_id is not None else 16
        recent_rows = list_recent_messages(
            db,
            student_id=student.id,
            conversation_id=conv.id,
            limit=stream_history_limit,
        )
        confirmed_concepts = _parse_json_list(conv.detected_concept_slugs_json)
        custom_labels = _parse_json_list(conv.custom_concept_labels_json)
        ctx = assemble_ai_context(
            db,
            context_type="conversation_response",
            topic_slug=topic.slug if topic else None,
            custom_topic_title=conv.custom_topic_title,
            language_slug=conv.language_slug,
            confirmed_concept_slugs=confirmed_concepts,
            custom_concept_labels=custom_labels,
            include_student_preferences=True,
            include_learning_profile=True,
            max_history_turns=stream_history_limit,
            pdf_document_id=conv.pdf_document_id,
        )
        language = (
            conv.language_slug
            or (ctx.curriculum.language_slug if ctx.curriculum else None)
            or (ctx.preferences.preferred_language if ctx.preferences else "language-neutral")
        )
        difficulty = (
            ctx.preferences.preferred_difficulty
            if ctx.preferences
            else (topic.difficulty_level if topic else "beginner")
        )
        style = ctx.preferences.preferred_explanation_style if ctx.preferences else "balanced"
        topic_title = topic.title if topic else (conv.custom_topic_title or conv.title)
        profile_summary = format_profile_context_for_prompt(ctx)
        memory_block = build_student_memory_prompt_block(
            db,
            student_id=student.id,
            current_language=conv.language_slug or (ctx.curriculum.language_slug if ctx.curriculum else None),
            current_topic_text=f"{topic_title}: {cleaned_msg}",
            current_conversation_id=conv.id,
            matched_topic_slug=topic.slug if topic else (bg_detection.matched_topic_slug if bg_detection else None),
            matched_subtopic_id=conv.subtopic_id,
            detected_concept_slugs=confirmed_concepts,
            resolved_prerequisite_slugs=set(_parse_json_list(conv.resolved_prerequisites_json)),
        )
        profile_parts = [
            f"Student Learning Context: {profile_summary}" if profile_summary else "",
            memory_block,
        ]
        profile_block = "\n".join(part for part in profile_parts if part)
        cleaned_prereq_instruction = re.sub(
            r"[\r\n]+", " ", (payload.prerequisite_instruction or "")
        ).strip()[:600]

        if conv.pdf_document_id is not None:
            pdf_title, pdf_summary, pdf_excerpts = _build_pdf_grounding_vars(
                db,
                pdf_document_id=conv.pdf_document_id,
                query_text=cleaned_msg,
                fallback_title=topic_title,
            )
            tmpl = prompt_registry.get("pdf_tutor_chat_system", version=1)
            system_prompt = tmpl.render(
                pdf_title=pdf_title,
                language=language,
                difficulty=difficulty,
                explanation_style=style,
                profile_context=profile_block,
                pdf_summary=pdf_summary,
                pdf_excerpts=pdf_excerpts,
            )
        else:
            tmpl = prompt_registry.get("tutor_chat_system", version=1)
            system_prompt = tmpl.render(
                topic_title=topic_title,
                language=language,
                difficulty=difficulty,
                explanation_style=style,
                profile_context=profile_block,
            )
            if cleaned_prereq_instruction:
                system_prompt = f"{system_prompt}\n\n{cleaned_prereq_instruction}"
        prior_history: list[LLMChatMessage] = []
        for row in recent_rows[:-1]:
            role: Literal["user", "assistant"] = "assistant" if row.role == "assistant" else "user"
            prior_history.append(LLMChatMessage(role=role, content=row.content))
        latest_msg = LLMChatMessage(role="user", content=cleaned_msg)
        effective_max_tokens = resolve_chat_max_output_tokens(
            style,
            cleaned_msg,
            settings.ai_max_output_tokens,
            is_continuation=False,
        )
        latest_summary_row = get_latest_summary(db, student_id=student.id, conversation_id=conv.id)
        existing_summary_text = latest_summary_row.summary_text if latest_summary_row is not None else None
        total_msg_count = int(
            db.execute(
                select(func.count()).select_from(TopicMessage).where(TopicMessage.conversation_id == conv.id)
            ).scalar_one()
        )
        chat_messages, trimmed_older, used_rolling_summary = trim_chat_history_with_summary(
            system_prompt,
            prior_history,
            latest_msg,
            existing_summary=existing_summary_text,
            num_ctx=settings.ollama_num_ctx,
            reserved_output_tokens=min(effective_max_tokens, 2048),
        )
        older_turns_for_bg: list[tuple[str, str]] = [
            (m.role, m.content) for m in trimmed_older
        ]
        should_persist_det_summary = bool(used_rolling_summary and existing_summary_text is None)
        should_refresh_bg_summary = bool(
            background_tasks is not None and (trimmed_older or (total_msg_count >= 8 and existing_summary_text is None))
        )

        chat_req = LLMChatRequest(
            messages=chat_messages,
            num_ctx=settings.ollama_num_ctx,
            max_tokens=effective_max_tokens,
        )
        topic_slug_for_prov = topic.slug if topic else None
        conv_id = conv.id
        student_id_for_bg = student.id
        preferred_lang_for_bg = preferred_lang if preferred_lang in ("python", "cpp", "java") else None
    except BaseException:
        lease.release()
        raise

    async def event_stream():
        chunks: list[str] = []
        guard = StreamOutputGuard(max_chars=max(12_000, effective_max_tokens * 6))
        stream_meta = StreamMetadata()
        guard_stopped = False
        try:
            async for token in iter_chat_stream_with_disconnect(
                provider,
                chat_req,
                request,
                meta=stream_meta,
            ):
                safe_token, should_stop = guard.feed(token)
                if safe_token:
                    chunks.append(safe_token)
                    yield _sse_event({"type": "token", "text": safe_token})
                if should_stop:
                    guard_stopped = True
                    break

            if request is not None and await request.is_disconnected():
                log_ai_event(
                    event="ai.tutor_stream_cancelled",
                    status_code="cancelled",
                    template_id=tmpl.template_id,
                    template_version=tmpl.version,
                )
                return

            full_text = "".join(chunks).strip()
            if not full_text:
                log_ai_event(
                    event="ai.tutor_stream_failed",
                    status_code="invalid_chat_reply",
                    template_id=tmpl.template_id,
                    template_version=tmpl.version,
                )
                yield _sse_event(
                    {
                        "type": "error",
                        "error_code": "invalid_chat_reply",
                        "message": "Model returned an empty reply.",
                    }
                )
                return

            model_name = str(getattr(provider, "default_model", settings.ollama_model))
            provider_name = str(getattr(provider, "provider_name", "ollama"))
            provenance = AIProvenance(
                task_family="conversation_response",
                template_id=tmpl.template_id,
                template_version=tmpl.version,
                model=model_name,
                provider=provider_name,
                generated_at=datetime.now(timezone.utc),
                topic_slug=topic_slug_for_prov,
            )
            asst_msg = TopicMessage(
                conversation_id=conv_id,
                role="assistant",
                content=full_text,
                provenance_json=provenance.model_dump_json(),
            )
            post_detection = None
            is_substantive_turn = len(cleaned_msg) >= 12 and len(full_text) >= 120
            with transaction_scope(db):
                db.add(asst_msg)
                if is_substantive_turn:
                    post_detection = _run_silent_background_detection(
                        db,
                        conv,
                        cleaned_msg,
                        preferred_language=None if conv.pdf_document_id is not None else preferred_lang_for_bg,
                        assistant_response=full_text,
                    )
                conv.updated_at = utc_now()
                db.flush()

            if is_substantive_turn:
                study_targets: list[tuple[str | None, str, str]] = []
                seen_sub_ids: set[str] = set()
                active_det = post_detection or (bg_detection if conv.pdf_document_id is None else None)
                if conv.pdf_document_id is not None:
                    if active_det is not None and active_det.matched_subtopics:
                        for m in active_det.matched_subtopics[:2]:
                            t_lang = m.language_slug or conv.language_slug
                            if m.subtopic_id and t_lang in ("python", "cpp", "java") and m.subtopic_id not in seen_sub_ids:
                                seen_sub_ids.add(m.subtopic_id)
                                study_targets.append((m.topic_id, m.subtopic_id, t_lang))
                else:
                    if active_det is not None and active_det.matched_subtopics:
                        for m in active_det.matched_subtopics:
                            t_lang = m.language_slug or conv.language_slug
                            if m.subtopic_id and t_lang in ("python", "cpp", "java") and m.subtopic_id not in seen_sub_ids:
                                seen_sub_ids.add(m.subtopic_id)
                                study_targets.append((m.topic_id, m.subtopic_id, t_lang))
                    elif conv.subtopic_id is not None and conv.language_slug in ("python", "cpp", "java"):
                        study_targets.append((conv.topic_id, conv.subtopic_id, conv.language_slug))
                    elif conv.topic_id is not None and conv.language_slug in ("python", "cpp", "java"):
                        intro_sub_id = db.execute(
                            select(Subtopic.id)
                            .where(Subtopic.topic_id == conv.topic_id, Subtopic.is_active.is_(True))
                            .order_by(Subtopic.sort_order.asc(), Subtopic.slug.asc())
                            .limit(1)
                        ).scalar_one_or_none()
                        if intro_sub_id is not None:
                            study_targets.append((conv.topic_id, intro_sub_id, conv.language_slug))

                for target_topic_id, target_sub_id, target_lang in study_targets:
                    idemp = (
                        f"tutor-subtopic-studied-{asst_msg.id}"
                        if len(study_targets) == 1
                        else f"tutor-subtopic-studied-{asst_msg.id}-{target_sub_id}"
                    )
                    record_learning_event(
                        db,
                        LearningEventCreate(
                            event_type="tutor.subtopic.studied",
                            idempotency_key=idemp,
                            source_module="tutor",
                            evidence_origin="system_derived",
                            topic_id=target_topic_id,
                            subtopic_id=target_sub_id,
                            language_slug=target_lang,
                            session_id=conv.id,
                            outcome_status="studied",
                            details={
                                "conversation_id": conv.id,
                                "message_id": asst_msg.id,
                                "user_chars": len(cleaned_msg),
                                "assistant_chars": len(full_text),
                            },
                        ),
                    )

            if should_persist_det_summary and used_rolling_summary:
                det_prov = AIProvenance(
                    task_family="summary_revision",
                    template_id="rolling_summary_deterministic",
                    template_version=1,
                    model=model_name,
                    provider=provider_name,
                    generated_at=datetime.now(timezone.utc),
                    topic_slug=topic_slug_for_prov,
                )
                add_summary(
                    db,
                    student_id=student_id_for_bg,
                    conversation_id=conv_id,
                    summary_text=used_rolling_summary,
                    provenance=det_prov,
                )

            if should_refresh_bg_summary and background_tasks is not None:
                bg_turns = older_turns_for_bg or [(m.role, m.content) for m in prior_history[:4]]
                background_tasks.add_task(
                    _refresh_rolling_summary_background,
                    student_id_for_bg,
                    conv_id,
                    bg_turns,
                    existing_summary_text,
                )

            final_done_reason = "guard_limit" if guard_stopped else (stream_meta.done_reason or "stop")
            truncated = final_done_reason == "length"

            log_ai_event(
                event="ai.tutor_stream_completed",
                status_code="ok",
                provider=provider_name,
                model=model_name,
                template_id=tmpl.template_id,
                template_version=tmpl.version,
            )
            yield _sse_event(
                {
                    "type": "done",
                    "message_id": asst_msg.id,
                    "assistant_message_id": asst_msg.id,
                    "conversation_id": conv_id,
                    "done_reason": final_done_reason,
                    "truncated": truncated,
                    "max_output_tokens": effective_max_tokens,
                }
            )
        except Exception as exc:
            err_code, err_msg = _map_stream_error(exc)
            log_ai_event(
                event="ai.tutor_stream_failed",
                status_code=err_code,
                template_id=tmpl.template_id,
                template_version=tmpl.version,
            )
            yield _sse_event({"type": "error", "error_code": err_code, "message": err_msg})
        finally:
            lease.release()

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/conversations/{conversation_id}/messages/continue/stream")
def post_conversation_message_continue_stream(
    conversation_id: str,
    payload: ChatMessageContinueRequest,
    request: Request = None,  # type: ignore[assignment]
    db: Session = Depends(get_db),
    provider: LLMProvider = Depends(get_llm_provider),
) -> StreamingResponse:
    student = _require_local_student(db)
    try:
        conv = get_conversation(db, student_id=student.id, conversation_id=conversation_id)
    except TutorNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    latest_msg = get_latest_message(db, student_id=student.id, conversation_id=conv.id)
    if latest_msg is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target message not found.")
    if latest_msg.id != payload.message_id or latest_msg.role != "assistant":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only the latest assistant message can be continued in place.",
        )

    try:
        lease = AdmissionLease(ai_admission, wait_seconds=settings.ai_interactive_wait_seconds)
    except AIAdmissionBusyError as exc:
        log_ai_event(
            event="ai.tutor_continue_failed",
            status_code="busy",
            template_id="tutor_chat_system",
            template_version=1,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"error_code": "busy", "message": "Local AI runtime is busy with another request."},
        ) from exc

    try:
        topic = (
            db.execute(select(Topic).where(Topic.id == conv.topic_id)).scalar_one_or_none()
            if conv.topic_id is not None
            else None
        )
        stream_history_limit = PDF_MAX_HISTORY_TURNS if conv.pdf_document_id is not None else 16
        recent_rows = list_recent_messages(
            db,
            student_id=student.id,
            conversation_id=conv.id,
            limit=stream_history_limit,
        )
        confirmed_concepts = _parse_json_list(conv.detected_concept_slugs_json)
        custom_labels = _parse_json_list(conv.custom_concept_labels_json)
        ctx = assemble_ai_context(
            db,
            context_type="conversation_response",
            topic_slug=topic.slug if topic else None,
            custom_topic_title=conv.custom_topic_title,
            language_slug=conv.language_slug,
            confirmed_concept_slugs=confirmed_concepts,
            custom_concept_labels=custom_labels,
            include_student_preferences=True,
            include_learning_profile=True,
            max_history_turns=stream_history_limit,
            pdf_document_id=conv.pdf_document_id,
        )
        language = (
            conv.language_slug
            or (ctx.curriculum.language_slug if ctx.curriculum else None)
            or (ctx.preferences.preferred_language if ctx.preferences else "language-neutral")
        )
        difficulty = (
            ctx.preferences.preferred_difficulty
            if ctx.preferences
            else (topic.difficulty_level if topic else "beginner")
        )
        style = ctx.preferences.preferred_explanation_style if ctx.preferences else "balanced"
        topic_title = topic.title if topic else (conv.custom_topic_title or conv.title)
        profile_summary = format_profile_context_for_prompt(ctx)

        prev_user_msg = next((r for r in reversed(recent_rows) if r.role == "user"), None)
        prev_user_text = prev_user_msg.content if prev_user_msg is not None else topic_title

        if conv.pdf_document_id is not None:
            pdf_title, pdf_summary, pdf_excerpts = _build_pdf_grounding_vars(
                db,
                pdf_document_id=conv.pdf_document_id,
                query_text=prev_user_text,
                fallback_title=topic_title,
            )
            tmpl = prompt_registry.get("pdf_tutor_chat_system", version=1)
            system_prompt = tmpl.render(
                pdf_title=pdf_title,
                language=language,
                difficulty=difficulty,
                explanation_style=style,
                profile_context=profile_summary,
                pdf_summary=pdf_summary,
                pdf_excerpts=pdf_excerpts,
            )
        else:
            tmpl = prompt_registry.get("tutor_chat_system", version=1)
            system_prompt = tmpl.render(
                topic_title=topic_title,
                language=language,
                difficulty=difficulty,
                explanation_style=style,
                profile_context=profile_summary,
            )

        seam_anchor = latest_msg.content[-400:]
        continuation_directive = (
            "CONTINUATION TASK: Your previous assistant reply stopped due to output length.\n"
            "Continue seamlessly from the exact ending below WITHOUT repeating prior headings, paragraphs, "
            "or already-written code lines.\n"
            f"Exact ending of your previous reply:\n<<<\n{seam_anchor}\n>>>"
        )
        prior_history: list[LLMChatMessage] = []
        for row in recent_rows:
            role: Literal["user", "assistant"] = "assistant" if row.role == "assistant" else "user"
            prior_history.append(LLMChatMessage(role=role, content=row.content))

        effective_max_tokens = resolve_chat_max_output_tokens(
            style,
            prev_user_text,
            settings.ai_max_output_tokens,
            is_continuation=True,
        )
        latest_summary_row = get_latest_summary(db, student_id=student.id, conversation_id=conv.id)
        existing_summary_text = latest_summary_row.summary_text if latest_summary_row is not None else None
        continue_prompt_msg = LLMChatMessage(role="user", content=continuation_directive)
        chat_messages, _, _ = trim_chat_history_with_summary(
            system_prompt,
            prior_history,
            continue_prompt_msg,
            existing_summary=existing_summary_text,
            num_ctx=settings.ollama_num_ctx,
            reserved_output_tokens=min(effective_max_tokens, 2048),
        )
        chat_req = LLMChatRequest(
            messages=chat_messages,
            num_ctx=settings.ollama_num_ctx,
            max_tokens=effective_max_tokens,
        )
        target_msg_id = latest_msg.id
        conv_id = conv.id
    except BaseException:
        lease.release()
        raise

    async def event_stream():
        chunks: list[str] = []
        guard = StreamOutputGuard(max_chars=max(12_000, effective_max_tokens * 6))
        stream_meta = StreamMetadata()
        guard_stopped = False
        try:
            async for token in iter_chat_stream_with_disconnect(
                provider,
                chat_req,
                request,
                meta=stream_meta,
            ):
                safe_token, should_stop = guard.feed(token)
                if safe_token:
                    chunks.append(safe_token)
                    yield _sse_event({"type": "token", "text": safe_token})
                if should_stop:
                    guard_stopped = True
                    break

            if request is not None and await request.is_disconnected():
                return

            cont_text = "".join(chunks)
            if cont_text.strip():
                with transaction_scope(db):
                    msg_row = db.execute(
                        select(TopicMessage).where(TopicMessage.id == target_msg_id)
                    ).scalar_one_or_none()
                    if msg_row is not None:
                        msg_row.content = merge_continuation_text(msg_row.content, cont_text)
                        conv_row = db.execute(
                            select(TopicConversation).where(TopicConversation.id == conv_id)
                        ).scalar_one_or_none()
                        if conv_row is not None:
                            conv_row.updated_at = utc_now()
                        db.flush()

            final_done_reason = "guard_limit" if guard_stopped else (stream_meta.done_reason or "stop")
            truncated = final_done_reason == "length"

            yield _sse_event(
                {
                    "type": "done",
                    "message_id": target_msg_id,
                    "assistant_message_id": target_msg_id,
                    "conversation_id": conv_id,
                    "done_reason": final_done_reason,
                    "truncated": truncated,
                    "max_output_tokens": effective_max_tokens,
                }
            )
        except Exception as exc:
            err_code, err_msg = _map_stream_error(exc)
            yield _sse_event({"type": "error", "error_code": err_code, "message": err_msg})
        finally:
            lease.release()

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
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

    topic = (
        db.execute(select(Topic).where(Topic.id == conv.topic_id)).scalar_one_or_none()
        if conv.topic_id is not None
        else None
    )
    prior_rows = list_messages(db, student_id=student.id, conversation_id=conv.id, limit=MAX_HISTORY_TURNS)
    turns = [
        ConversationTurn(role=r.role, content=r.content, created_at=r.created_at.isoformat())
        for r in prior_rows
    ]
    summary_budget = max(0, settings.ollama_num_ctx - 1024 - 400)
    kept_summary_turns: list[ConversationTurn] = []
    used_summary_toks = 0
    for t in reversed(turns):
        cost = estimate_tokens_conservative(t.content) + 8
        if used_summary_toks + cost > summary_budget:
            break
        kept_summary_turns.append(t)
        used_summary_toks += cost
    kept_summary_turns.reverse()
    turns = kept_summary_turns
    ctx = assemble_ai_context(
        db,
        context_type="summary_revision",
        topic_slug=topic.slug if topic else None,
        custom_topic_title=conv.custom_topic_title,
        language_slug=conv.language_slug,
        conversation_history=turns,
    )
    topic_title = topic.title if topic else (conv.custom_topic_title or conv.title)

    try:
        ai_res = run_tutor_generation(
            provider,
            task_family="summary_revision",
            template_id="chat_summarize",
            template_version=1,
            render_vars={
                "topic_title": topic_title,
                "history": _format_history(ctx.conversation_history),
            },
            topic_slug=topic.slug if topic else None,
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


_CODE_BLOCK_RE = re.compile(r"```[\w+-]*\n[\s\S]*?```")


def _build_deterministic_chat_revision(
    *,
    topic_title: str,
    language: str,
    rows: list[TopicMessage],
    mistakes: list[RecurringMistakeRecord],
) -> str:
    user_questions = [r.content.strip().splitlines()[0][:140] for r in rows if r.role == "user" and r.content.strip()]
    assistant_points = [
        r.content.strip().splitlines()[0][:140] for r in rows if r.role == "assistant" and r.content.strip()
    ]
    concept_bullets = [f"- **Topic:** {topic_title} ({language})"]
    for q in user_questions[-3:]:
        concept_bullets.append(f"- **Asked:** {q}")
    for a in assistant_points[-2:]:
        concept_bullets.append(f"- **Key takeaway:** {a}")

    code_snippets: list[str] = []
    for r in rows:
        if r.role == "assistant":
            for match in _CODE_BLOCK_RE.findall(r.content):
                code_snippets.append(match.strip())
                if len(code_snippets) >= 2:
                    break
        if len(code_snippets) >= 2:
            break

    syntax_section = (
        "\n\n".join(code_snippets)
        if code_snippets
        else f"- Review the {language} syntax examples discussed above and test a small snippet in Coding Lab."
    )

    if mistakes:
        pitfall_bullets = [
            f"- **{m.mistake_key}** ({m.occurrence_count}x): {m.description[:140]}" for m in mistakes[:3]
        ]
    else:
        pitfall_bullets = [
            "- Watch out for edge cases, off-by-one errors, and language-specific syntax differences.",
        ]

    return (
        "## Key Concepts Covered\n"
        + "\n".join(concept_bullets)
        + "\n\n## Important Syntax & Code Snippets\n"
        + syntax_section
        + "\n\n## Common Pitfalls to Remember\n"
        + "\n".join(pitfall_bullets)
    )


@router.post("/conversations/{conversation_id}/revision", response_model=ConversationRevisionResponse)
def post_conversation_revision(
    conversation_id: str,
    db: Session = Depends(get_db),
    provider: LLMProvider = Depends(get_llm_provider),
) -> ConversationRevisionResponse:
    student = _require_local_student(db)
    try:
        conv = get_conversation(db, student_id=student.id, conversation_id=conversation_id)
    except TutorNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    recent_rows = list_recent_messages(
        db,
        student_id=student.id,
        conversation_id=conv.id,
        limit=16,
    )
    if len(recent_rows) < 2:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="At least 2 messages are required to generate a revision sheet.",
        )

    topic = (
        db.execute(select(Topic).where(Topic.id == conv.topic_id)).scalar_one_or_none()
        if conv.topic_id is not None
        else None
    )
    topic_title = topic.title if topic else (conv.custom_topic_title or conv.title)
    language = conv.language_slug or "language-neutral"

    mistake_stmt = select(RecurringMistakeRecord).where(
        RecurringMistakeRecord.student_id == student.id,
        RecurringMistakeRecord.resolved_at.is_(None),
    )
    if conv.language_slug in ("python", "cpp", "java"):
        mistake_stmt = mistake_stmt.where(
            or_(
                RecurringMistakeRecord.language_slug == conv.language_slug,
                RecurringMistakeRecord.language_slug.is_(None),
            )
        )
    mistakes = list(
        db.execute(
            mistake_stmt.order_by(
                RecurringMistakeRecord.occurrence_count.desc(),
                RecurringMistakeRecord.last_seen_at.desc(),
            ).limit(4)
        ).scalars()
    )

    mistake_context = (
        "\n".join(f"- {m.mistake_key} ({m.occurrence_count}x): {m.description[:120]}" for m in mistakes)
        if mistakes
        else "(none recorded)"
    )
    transcript = "\n".join(f"{r.role}: {r.content.strip()}" for r in recent_rows)

    now = datetime.now(timezone.utc)
    try:
        lease = AdmissionLease(ai_admission)
    except AIAdmissionBusyError:
        return ConversationRevisionResponse(
            conversation_id=conv.id,
            markdown=_build_deterministic_chat_revision(
                topic_title=topic_title,
                language=language,
                rows=recent_rows,
                mistakes=mistakes,
            ),
            generated_at=now,
            source="deterministic_fallback",
            message_count=len(recent_rows),
        )

    try:
        tmpl = prompt_registry.get("tutor_chat_revision", version=1)
        system_prompt = tmpl.render(
            topic_title=topic_title,
            language=language,
            mistake_context=mistake_context,
            transcript=transcript,
        )
        res = provider.chat(
            LLMChatRequest(
                messages=[
                    LLMChatMessage(role="system", content=system_prompt),
                    LLMChatMessage(role="user", content="Generate the concise Markdown revision sheet now."),
                ]
            )
        )
        markdown = res.text.strip()
        if not markdown:
            raise ValueError("Empty revision output")
        return ConversationRevisionResponse(
            conversation_id=conv.id,
            markdown=markdown,
            generated_at=datetime.now(timezone.utc),
            source="ai",
            message_count=len(recent_rows),
        )
    except (LLMProviderError, TimeoutError, ValueError):
        return ConversationRevisionResponse(
            conversation_id=conv.id,
            markdown=_build_deterministic_chat_revision(
                topic_title=topic_title,
                language=language,
                rows=recent_rows,
                mistakes=mistakes,
            ),
            generated_at=datetime.now(timezone.utc),
            source="deterministic_fallback",
            message_count=len(recent_rows),
        )
    finally:
        lease.release()
