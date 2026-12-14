from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.repositories.student_repo import get_local_student
from app.schemas.assessment import (
    AssessmentScope,
    AssessmentSessionCreateRequest,
    AssessmentSessionDetailResponse,
    AssessmentSessionListResponse,
    AssessmentSubmissionResponse,
    AssessmentSubmitRequest,
    LanguageSlug,
    RecommendedDifficultyResponse,
)
from app.services.assessment_service import (
    AssessmentConflictError,
    AssessmentNotFoundError,
    AssessmentUnavailableError,
    AssessmentValidationError,
    complete_assessment_session,
    create_assessment_session,
    get_assessment_session_detail,
    get_recommended_difficulty_info,
    list_assessment_sessions,
    submit_assessment_answer,
)

router = APIRouter(prefix="/api/assessments", tags=["assessments"])


def _require_student_id(db: Session) -> str:
    student = get_local_student(db)
    if student is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "STUDENT_NOT_FOUND", "message": "Local student profile not initialized."},
        )
    return student.id


@router.get("/recommended-difficulty", response_model=RecommendedDifficultyResponse)
def get_recommended_difficulty(
    language_slug: LanguageSlug = Query(...),
    mode: Literal["mcq", "output_prediction", "practical"] = Query(default="mcq"),
    topic_slug: str | None = Query(default=None, max_length=120),
    subtopic_slug: str | None = Query(default=None, max_length=120),
    scope: AssessmentScope | None = Query(default=None),
    db: Session = Depends(get_db),
) -> RecommendedDifficultyResponse:
    student_id = _require_student_id(db)
    try:
        return get_recommended_difficulty_info(
            db,
            student_id=student_id,
            language_slug=language_slug,
            mode=mode,
            topic_slug=topic_slug,
            subtopic_slug=subtopic_slug,
            scope=scope,
        )
    except AssessmentNotFoundError as exc:
        raise HTTPException(status_code=404, detail={"code": "ASSESSMENT_TARGET_NOT_FOUND", "message": str(exc)}) from exc
    except AssessmentValidationError as exc:
        raise HTTPException(status_code=422, detail={"code": "ASSESSMENT_VALIDATION_ERROR", "message": str(exc)}) from exc


@router.post("/sessions", response_model=AssessmentSessionDetailResponse, status_code=201)
def post_assessment_session(
    payload: AssessmentSessionCreateRequest,
    db: Session = Depends(get_db),
) -> AssessmentSessionDetailResponse:
    student_id = _require_student_id(db)
    try:
        return create_assessment_session(db, student_id=student_id, req=payload)
    except AssessmentNotFoundError as exc:
        raise HTTPException(status_code=404, detail={"code": "ASSESSMENT_TARGET_NOT_FOUND", "message": str(exc)}) from exc
    except AssessmentValidationError as exc:
        raise HTTPException(status_code=422, detail={"code": "ASSESSMENT_VALIDATION_ERROR", "message": str(exc)}) from exc
    except AssessmentUnavailableError as exc:
        raise HTTPException(status_code=503, detail={"code": exc.code, "message": exc.message}) from exc


@router.get("/sessions", response_model=AssessmentSessionListResponse)
def get_assessment_sessions(
    limit: int = Query(default=20, ge=1, le=50),
    db: Session = Depends(get_db),
) -> AssessmentSessionListResponse:
    student_id = _require_student_id(db)
    return list_assessment_sessions(db, student_id=student_id, limit=limit)


@router.get("/sessions/{session_id}", response_model=AssessmentSessionDetailResponse)
def get_assessment_session(
    session_id: str,
    db: Session = Depends(get_db),
) -> AssessmentSessionDetailResponse:
    student_id = _require_student_id(db)
    try:
        return get_assessment_session_detail(db, student_id=student_id, session_id=session_id)
    except AssessmentNotFoundError as exc:
        raise HTTPException(status_code=404, detail={"code": "ASSESSMENT_SESSION_NOT_FOUND", "message": str(exc)}) from exc


@router.post("/sessions/{session_id}/items/{item_id}/submit", response_model=AssessmentSubmissionResponse)
def post_assessment_item_submit(
    session_id: str,
    item_id: str,
    payload: AssessmentSubmitRequest,
    db: Session = Depends(get_db),
) -> AssessmentSubmissionResponse:
    student_id = _require_student_id(db)
    try:
        return submit_assessment_answer(
            db,
            student_id=student_id,
            session_id=session_id,
            item_id=item_id,
            req=payload,
        )
    except AssessmentNotFoundError as exc:
        raise HTTPException(status_code=404, detail={"code": "ASSESSMENT_NOT_FOUND", "message": str(exc)}) from exc
    except AssessmentValidationError as exc:
        raise HTTPException(status_code=422, detail={"code": "ASSESSMENT_VALIDATION_ERROR", "message": str(exc)}) from exc
    except AssessmentConflictError as exc:
        raise HTTPException(status_code=409, detail={"code": "ASSESSMENT_CONFLICT", "message": str(exc)}) from exc


@router.post("/sessions/{session_id}/complete", response_model=AssessmentSessionDetailResponse)
def post_assessment_session_complete(
    session_id: str,
    db: Session = Depends(get_db),
) -> AssessmentSessionDetailResponse:
    student_id = _require_student_id(db)
    try:
        return complete_assessment_session(db, student_id=student_id, session_id=session_id)
    except AssessmentNotFoundError as exc:
        raise HTTPException(status_code=404, detail={"code": "ASSESSMENT_SESSION_NOT_FOUND", "message": str(exc)}) from exc
    except AssessmentConflictError as exc:
        raise HTTPException(status_code=409, detail={"code": "ASSESSMENT_CONFLICT", "message": str(exc)}) from exc
