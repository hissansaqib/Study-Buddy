from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.repositories.student_repo import get_local_student
from app.schemas.coding_lab import (
    CodingLabExecuteRequest,
    CodingLabExecuteResponse,
    CodingLabStatusResponse,
)
from app.services.coding_lab_service import (
    SandboxUnavailableError,
    execute_coding_lab,
    get_coding_lab_status,
)
from app.services.execution_adapter import ExecutionValidationError
from app.services.learning_event_service import EventConflictError

router = APIRouter(prefix="/api/coding-lab", tags=["coding-lab"])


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


@router.get("/status", response_model=CodingLabStatusResponse)
def get_status(
    refresh: bool = False,
    db: Session = Depends(get_db),
) -> CodingLabStatusResponse:
    _require_student(db)
    return get_coding_lab_status(force_refresh=refresh)


@router.post("/check-sandbox", response_model=CodingLabStatusResponse)
def post_check_sandbox(db: Session = Depends(get_db)) -> CodingLabStatusResponse:
    _require_student(db)
    return get_coding_lab_status(force_refresh=True, attempt_recovery=True)


@router.post("/execute", response_model=CodingLabExecuteResponse)
def post_execute(
    payload: CodingLabExecuteRequest,
    db: Session = Depends(get_db),
) -> CodingLabExecuteResponse:
    student = _require_student(db)
    try:
        return execute_coding_lab(db, student.id, payload)
    except ExecutionValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "EXECUTION_VALIDATION_ERROR",
                "message": str(exc),
                "recoverable": True,
            },
        ) from exc
    except SandboxUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "SANDBOX_UNAVAILABLE",
                "message": str(exc),
                "recoverable": True,
            },
        ) from exc
    except EventConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "EVENT_CONFLICT",
                "message": str(exc),
                "recoverable": True,
            },
        ) from exc
