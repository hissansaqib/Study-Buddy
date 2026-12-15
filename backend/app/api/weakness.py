import json

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.ai import get_llm_provider
from app.config import settings
from app.db.session import get_db
from app.models.student import StudentSettings
from app.repositories.student_repo import get_local_student
from app.schemas.assessment import AssessmentSessionCreateRequest
from app.schemas.challenge import ChallengeSessionCreateRequest, ChallengeSessionDetailResponse
from app.schemas.weakness import (
    LanguageSlug,
    WeaknessDiagnosisResponse,
    WeaknessExplainRequest,
    WeaknessPracticeCodingRequest,
    WeaknessPracticeMCQRequest,
    WeaknessPracticeMCQResponse,
    WeaknessScope,
)
from app.services.ai_admission import AIAdmissionBusyError, AdmissionLease, ai_admission
from app.services.ai_diagnostics import log_ai_event
from app.services.assessment_service import (
    AssessmentNotFoundError,
    AssessmentUnavailableError,
    AssessmentValidationError,
    create_assessment_session,
)
from app.services.curriculum_mastery_service import LANGUAGE_NAMES
from app.services.llm_provider import (
    LLMCancelledError,
    LLMChatMessage,
    LLMChatRequest,
    LLMConnectionError,
    LLMMalformedResponseError,
    LLMModelUnavailableError,
    LLMProvider,
    LLMTimeoutError,
    StreamMetadata,
    StreamOutputGuard,
    iter_chat_stream_with_disconnect,
    resolve_chat_max_output_tokens,
)
from app.services.practical_challenge_service import (
    ChallengeNotFoundError,
    ChallengeUnavailableError,
    ChallengeValidationError,
    create_challenge_session,
)
from app.services.prompt_templates import prompt_registry
from app.services.weakness_service import (
    WeaknessNotFoundError,
    WeaknessValidationError,
    build_weakness_focus_context,
    diagnose_weaknesses,
)

router = APIRouter(prefix="/api/weakness", tags=["weakness"])


def _require_student_id(db: Session) -> str:
    student = get_local_student(db)
    if student is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "STUDENT_NOT_FOUND", "message": "Local student profile not initialized."},
        )
    return student.id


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


def _run_diagnosis_or_http(
    db: Session,
    *,
    student_id: str,
    language_slug: LanguageSlug,
    scope: WeaknessScope,
    topic_slug: str | None,
    subtopic_slug: str | None,
) -> WeaknessDiagnosisResponse:
    try:
        return diagnose_weaknesses(
            db,
            student_id=student_id,
            language_slug=language_slug,
            scope=scope,
            topic_slug=topic_slug,
            subtopic_slug=subtopic_slug,
        )
    except WeaknessNotFoundError as exc:
        raise HTTPException(status_code=404, detail={"code": "WEAKNESS_TARGET_NOT_FOUND", "message": str(exc)}) from exc
    except WeaknessValidationError as exc:
        raise HTTPException(status_code=422, detail={"code": "WEAKNESS_VALIDATION_ERROR", "message": str(exc)}) from exc


@router.get("/diagnosis", response_model=WeaknessDiagnosisResponse)
def get_weakness_diagnosis(
    language_slug: LanguageSlug = Query(...),
    scope: WeaknessScope = Query(default="language"),
    topic_slug: str | None = Query(default=None, max_length=120),
    subtopic_slug: str | None = Query(default=None, max_length=120),
    db: Session = Depends(get_db),
) -> WeaknessDiagnosisResponse:
    student_id = _require_student_id(db)
    return _run_diagnosis_or_http(
        db,
        student_id=student_id,
        language_slug=language_slug,
        scope=scope,
        topic_slug=topic_slug,
        subtopic_slug=subtopic_slug,
    )


@router.post("/explain/stream")
def post_weakness_explain_stream(
    payload: WeaknessExplainRequest,
    request: Request = None,  # type: ignore[assignment]
    db: Session = Depends(get_db),
    provider: LLMProvider = Depends(get_llm_provider),
) -> StreamingResponse:
    student_id = _require_student_id(db)
    diagnosis = _run_diagnosis_or_http(
        db,
        student_id=student_id,
        language_slug=payload.language_slug,
        scope=payload.scope,
        topic_slug=payload.topic_slug,
        subtopic_slug=payload.subtopic_slug,
    )
    if not diagnosis.has_sufficient_data:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "NO_WEAKNESS_DATA",
                "message": diagnosis.empty_message or "No diagnosed weaknesses found in this scope.",
            },
        )

    selected = diagnosis.weak_subtopics[:4]
    if payload.focus_subtopic_ids:
        focus_set = set(payload.focus_subtopic_ids)
        filtered = [w for w in diagnosis.weak_subtopics if w.subtopic_id in focus_set]
        if not filtered:
            raise HTTPException(
                status_code=400,
                detail={
                    "code": "NO_WEAKNESS_DATA",
                    "message": "None of the requested focus_subtopic_ids matched a diagnosed weakness in this scope.",
                },
            )
        selected = filtered[:4]

    try:
        lease = AdmissionLease(ai_admission, wait_seconds=settings.ai_interactive_wait_seconds)
    except AIAdmissionBusyError as exc:
        log_ai_event(
            event="ai.weakness_explain_failed",
            status_code="busy",
            template_id="weakness_coaching_system",
            template_version=1,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"error_code": "busy", "message": "Local AI runtime is busy with another request."},
        ) from exc

    try:
        student_settings = db.execute(
            select(StudentSettings).where(StudentSettings.student_id == student_id)
        ).scalar_one_or_none()
        style = student_settings.preferred_explanation_style if student_settings else "balanced"
        lang_label = LANGUAGE_NAMES.get(payload.language_slug, payload.language_slug)
        scope_label = (
            selected[0].subtopic_title
            if payload.scope == "subtopic"
            else (selected[0].topic_title if payload.scope == "topic" else f"All touched {lang_label} topics")
        )
        focus_block, _ = build_weakness_focus_context(selected)
        tmpl = prompt_registry.get("weakness_coaching_system", version=1)
        system_prompt = tmpl.render(
            language=lang_label,
            explanation_style=style,
            scope_label=scope_label,
            weakness_evidence_block=focus_block,
        )
        user_prompt = (
            f"Explain why I struggled in {scope_label} ({lang_label}) based on my recorded misses and failures, "
            "show a concise corrected example, and tell me what to practice next."
        )
        effective_max_tokens = resolve_chat_max_output_tokens(
            style,
            user_prompt,
            settings.ai_max_output_tokens,
            is_continuation=False,
        )
        chat_req = LLMChatRequest(
            messages=[
                LLMChatMessage(role="system", content=system_prompt),
                LLMChatMessage(role="user", content=user_prompt),
            ],
            num_ctx=settings.ollama_num_ctx,
            max_tokens=effective_max_tokens,
            repeat_penalty=1.1,
            timeout_seconds=45.0,
        )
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
                    event="ai.weakness_explain_cancelled",
                    status_code="cancelled",
                    template_id=tmpl.template_id,
                    template_version=tmpl.version,
                )
                return

            full_text = "".join(chunks).strip()
            if not full_text:
                log_ai_event(
                    event="ai.weakness_explain_failed",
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
            final_done_reason = "guard_limit" if guard_stopped else (stream_meta.done_reason or "stop")
            log_ai_event(
                event="ai.weakness_explain_completed",
                status_code="ok",
                provider=provider_name,
                model=model_name,
                template_id=tmpl.template_id,
                template_version=tmpl.version,
            )
            yield _sse_event(
                {
                    "type": "done",
                    "done_reason": final_done_reason,
                    "truncated": final_done_reason == "length",
                    "max_output_tokens": effective_max_tokens,
                    "targeted_subtopics": [w.subtopic_slug for w in selected],
                }
            )
        except Exception as exc:
            err_code, err_msg = _map_stream_error(exc)
            log_ai_event(
                event="ai.weakness_explain_failed",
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


@router.post("/practice/mcq", response_model=WeaknessPracticeMCQResponse, status_code=201)
def post_weakness_practice_mcq(
    payload: WeaknessPracticeMCQRequest,
    db: Session = Depends(get_db),
    provider: LLMProvider = Depends(get_llm_provider),
) -> WeaknessPracticeMCQResponse:
    student_id = _require_student_id(db)
    diagnosis = _run_diagnosis_or_http(
        db,
        student_id=student_id,
        language_slug=payload.language_slug,
        scope=payload.scope,
        topic_slug=payload.topic_slug,
        subtopic_slug=payload.subtopic_slug,
    )
    if not diagnosis.has_sufficient_data:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "NO_WEAKNESS_DATA",
                "message": diagnosis.empty_message or "No diagnosed weaknesses found in this scope.",
            },
        )

    max_targets = 1 if payload.scope == "subtopic" else min(payload.question_count, 4)
    selected = diagnosis.weak_subtopics[:max_targets]
    focus_context, summary = build_weakness_focus_context(selected)
    difficulty = payload.difficulty or selected[0].recommended_difficulty

    req = AssessmentSessionCreateRequest(
        mode="mcq",
        language_slug=payload.language_slug,
        difficulty_mode=difficulty,
        difficulty_level=difficulty,
        question_count=payload.question_count,
        custom_topic_title=f"Weakness Lab — {selected[0].topic_title}" if len(selected) == 1 else None,
        allow_ai_fallback=True,
    )
    try:
        detail = create_assessment_session(
            db,
            student_id=student_id,
            req=req,
            llm_provider=provider,
            focus_context=focus_context,
            target_subtopic_ids=[w.subtopic_id for w in selected],
        )
    except AssessmentNotFoundError as exc:
        raise HTTPException(status_code=404, detail={"code": "ASSESSMENT_TARGET_NOT_FOUND", "message": str(exc)}) from exc
    except AssessmentValidationError as exc:
        raise HTTPException(status_code=422, detail={"code": "ASSESSMENT_VALIDATION_ERROR", "message": str(exc)}) from exc
    except AssessmentUnavailableError as exc:
        raise HTTPException(status_code=503, detail={"code": exc.code, "message": exc.message}) from exc

    return WeaknessPracticeMCQResponse(
        session=detail.session,
        items=detail.items,
        feedback=detail.feedback,
        targeted_subtopic_titles=[w.subtopic_title for w in selected],
        weakness_focus_summary=summary,
    )


@router.post("/practice/coding", response_model=ChallengeSessionDetailResponse, status_code=201)
def post_weakness_practice_coding(
    payload: WeaknessPracticeCodingRequest,
    db: Session = Depends(get_db),
    provider: LLMProvider = Depends(get_llm_provider),
) -> ChallengeSessionDetailResponse:
    student_id = _require_student_id(db)
    diagnosis = _run_diagnosis_or_http(
        db,
        student_id=student_id,
        language_slug=payload.language_slug,
        scope=payload.scope,
        topic_slug=payload.topic_slug,
        subtopic_slug=payload.subtopic_slug,
    )
    if not diagnosis.has_sufficient_data:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "NO_WEAKNESS_DATA",
                "message": diagnosis.empty_message or "No diagnosed weaknesses found in this scope.",
            },
        )

    coding_candidates = [w for w in diagnosis.weak_subtopics if w.coding_applicable]
    if not coding_candidates:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "NO_CODING_WEAKNESS_IN_SCOPE",
                "message": "No coding-applicable weak subtopic exists in the selected scope. Try targeted MCQ practice instead.",
            },
        )

    chosen = next((w for w in coding_candidates if "coding_gap" in w.gap_types), coding_candidates[0])
    focus_context, _ = build_weakness_focus_context([chosen])
    difficulty = payload.difficulty or chosen.recommended_difficulty

    req = ChallengeSessionCreateRequest(
        language_slug=payload.language_slug,
        subtopic_slug=chosen.subtopic_slug,
        difficulty_mode=difficulty,
        difficulty_level=difficulty,
    )
    try:
        return create_challenge_session(
            db,
            student_id=student_id,
            req=req,
            llm_provider=provider,
            focus_context=focus_context,
        )
    except ChallengeNotFoundError as exc:
        raise HTTPException(status_code=404, detail={"code": "CHALLENGE_NOT_FOUND", "message": str(exc)}) from exc
    except ChallengeValidationError as exc:
        raise HTTPException(status_code=422, detail={"code": "CHALLENGE_VALIDATION_ERROR", "message": str(exc)}) from exc
    except ChallengeUnavailableError as exc:
        raise HTTPException(status_code=503, detail={"code": exc.code, "message": exc.message}) from exc
