from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.repositories.student_repo import get_local_student
from app.schemas.hint import HintRequest, HintResponse
from app.services.hint_service import (
    InvalidHintProgressionError,
    SolutionRevealConfirmationError,
    request_hint,
)

router = APIRouter(prefix="/api/hints", tags=["hints"])


def _require_student(db: Session):
    student = get_local_student(db)
    if student is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "STUDENT_NOT_FOUND",
                "message": "No active local student profile found.",
                "recoverable": True,
            },
        )
    return student


@router.post("/request", response_model=HintResponse)
def post_hint_request(
    payload: HintRequest,
    db: Session = Depends(get_db),
) -> HintResponse:
    student = _require_student(db)
    try:
        return request_hint(db, student.id, payload)
    except InvalidHintProgressionError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "INVALID_HINT_PROGRESSION",
                "message": str(exc),
                "recoverable": True,
            },
        ) from exc
    except SolutionRevealConfirmationError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "SOLUTION_REVEAL_CONFIRMATION_REQUIRED",
                "message": str(exc),
                "recoverable": True,
            },
        ) from exc
