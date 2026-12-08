from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.repositories.student_repo import get_local_student
from app.schemas.challenge import (
    ChallengeSessionCreateRequest,
    ChallengeSessionDetailResponse,
    ChallengeSubmitRequest,
    ChallengeSubmitResponse,
    LanguageSlug,
    PracticalChallengeListResponse,
)
from app.services.practical_challenge_service import (
    ChallengeConflictError,
    ChallengeNotFoundError,
    ChallengeUnavailableError,
    ChallengeValidationError,
    create_challenge_session,
    get_challenge_session_detail,
    list_practical_challenges,
    submit_challenge_solution,
)

router = APIRouter(prefix="/api/challenges", tags=["challenges"])


def _require_student_id(db: Session) -> str:
    student = get_local_student(db)
    if student is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "STUDENT_NOT_FOUND", "message": "Local student profile not initialized."},
        )
    return student.id


@router.get("", response_model=PracticalChallengeListResponse)
def get_challenges(
    topic_slug: str | None = Query(default=None, max_length=120),
    language_slug: LanguageSlug | None = Query(default=None),
    db: Session = Depends(get_db),
) -> PracticalChallengeListResponse:
    student_id = _require_student_id(db)
    return list_practical_challenges(
        db,
        student_id=student_id,
        topic_slug=topic_slug,
        language_slug=language_slug,
    )


@router.post("/sessions", response_model=ChallengeSessionDetailResponse, status_code=201)
def post_challenge_session(
    payload: ChallengeSessionCreateRequest,
    db: Session = Depends(get_db),
) -> ChallengeSessionDetailResponse:
    student_id = _require_student_id(db)
    try:
        return create_challenge_session(db, student_id=student_id, req=payload)
    except ChallengeNotFoundError as exc:
        raise HTTPException(status_code=404, detail={"code": "CHALLENGE_NOT_FOUND", "message": str(exc)}) from exc
    except ChallengeValidationError as exc:
        raise HTTPException(status_code=422, detail={"code": "CHALLENGE_VALIDATION_ERROR", "message": str(exc)}) from exc
    except ChallengeUnavailableError as exc:
        raise HTTPException(status_code=503, detail={"code": exc.code, "message": exc.message}) from exc


@router.get("/sessions/{session_id}", response_model=ChallengeSessionDetailResponse)
def get_challenge_session(
    session_id: str,
    db: Session = Depends(get_db),
) -> ChallengeSessionDetailResponse:
    student_id = _require_student_id(db)
    try:
        return get_challenge_session_detail(db, student_id=student_id, session_id=session_id)
    except ChallengeNotFoundError as exc:
        raise HTTPException(status_code=404, detail={"code": "CHALLENGE_SESSION_NOT_FOUND", "message": str(exc)}) from exc


@router.post("/sessions/{session_id}/submit", response_model=ChallengeSubmitResponse)
def post_challenge_submit(
    session_id: str,
    payload: ChallengeSubmitRequest,
    db: Session = Depends(get_db),
) -> ChallengeSubmitResponse:
    student_id = _require_student_id(db)
    try:
        return submit_challenge_solution(db, student_id=student_id, session_id=session_id, req=payload)
    except ChallengeNotFoundError as exc:
        raise HTTPException(status_code=404, detail={"code": "CHALLENGE_SESSION_NOT_FOUND", "message": str(exc)}) from exc
    except ChallengeValidationError as exc:
        raise HTTPException(status_code=422, detail={"code": "CHALLENGE_VALIDATION_ERROR", "message": str(exc)}) from exc
    except ChallengeConflictError as exc:
        raise HTTPException(status_code=409, detail={"code": "CHALLENGE_CONFLICT", "message": str(exc)}) from exc
