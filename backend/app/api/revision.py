from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.repositories.student_repo import get_local_student
from app.schemas.personalized_revision import (
    LanguageScope,
    PersonalizedRevisionExplainRequest,
    PersonalizedRevisionExplainResponse,
    PersonalizedRevisionQueueResponse,
)
from app.schemas.revision import (
    RevisionAISummaryRequest,
    RevisionAISummaryResponse,
    RevisionActivityRequest,
    RevisionActivityResponse,
    RevisionCatalogFilter,
    RevisionCatalogResponse,
    RevisionSheetResponse,
    RevisionTargetType,
)
from app.services.learning_event_service import EventConflictError, EventValidationError
from app.services.personalized_revision_service import (
    build_personalized_revision_queue,
    explain_personalized_revision_item,
)
from app.services.revision_service import (
    RevisionTargetNotFoundError,
    generate_revision_ai_summary,
    get_revision_sheet,
    list_revision_catalog,
    record_revision_activity,
)

router = APIRouter(prefix="/api/revision", tags=["revision"])

CatalogLanguageFilter = Literal["conceptual", "python", "cpp", "java"]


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


@router.get("/catalog", response_model=RevisionCatalogResponse)
def get_revision_catalog(
    subject_slug: str | None = Query(default=None, min_length=1, max_length=120),
    language_slug: CatalogLanguageFilter | None = Query(default=None),
    target_type: RevisionTargetType | None = Query(default=None),
    filter: RevisionCatalogFilter = Query(default="all"),
    q: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> RevisionCatalogResponse:
    student = _require_student(db)
    return list_revision_catalog(
        db,
        student_id=student.id,
        subject_slug=subject_slug,
        language_slug=language_slug,
        target_type=target_type,
        filter_mode=filter,
        q=q,
        limit=limit,
        offset=offset,
    )


@router.get("/sheet", response_model=RevisionSheetResponse)
def get_revision_sheet_endpoint(
    target_type: RevisionTargetType = Query(...),
    slug: str = Query(..., min_length=1, max_length=120, pattern=r"^[a-z0-9][a-z0-9\-]*$"),
    db: Session = Depends(get_db),
) -> RevisionSheetResponse:
    student = _require_student(db)
    try:
        return get_revision_sheet(
            db,
            student_id=student.id,
            target_type=target_type,
            slug=slug,
        )
    except RevisionTargetNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "REVISION_TARGET_NOT_FOUND",
                "message": "Requested revision target was not found.",
                "recoverable": True,
            },
        ) from exc


@router.post("/activity", response_model=RevisionActivityResponse)
def post_revision_activity(
    payload: RevisionActivityRequest,
    db: Session = Depends(get_db),
) -> RevisionActivityResponse:
    student = _require_student(db)
    try:
        return record_revision_activity(db, student_id=student.id, request=payload)
    except RevisionTargetNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "REVISION_TARGET_NOT_FOUND",
                "message": "Requested revision target was not found.",
                "recoverable": True,
            },
        ) from exc
    except EventConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "IDEMPOTENCY_CONFLICT",
                "message": "idempotency_key was already used with a different payload.",
                "recoverable": True,
            },
        ) from exc
    except EventValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "EVENT_VALIDATION_ERROR",
                "message": "Revision activity payload failed validation.",
                "recoverable": True,
            },
        ) from exc


@router.post("/ai-summary", response_model=RevisionAISummaryResponse)
async def post_revision_ai_summary(
    payload: RevisionAISummaryRequest,
    db: Session = Depends(get_db),
) -> RevisionAISummaryResponse:
    student = _require_student(db)
    try:
        return await generate_revision_ai_summary(db, student_id=student.id, request=payload)
    except RevisionTargetNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "REVISION_TARGET_NOT_FOUND",
                "message": "Requested revision target was not found.",
                "recoverable": True,
            },
        ) from exc


@router.get("/personalized/queue", response_model=PersonalizedRevisionQueueResponse)
def get_personalized_revision_queue(
    language_slug: LanguageScope | None = Query(default=None),
    limit: int = Query(default=5, ge=1, le=20),
    include_suppressed: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> PersonalizedRevisionQueueResponse:
    student = _require_student(db)
    return build_personalized_revision_queue(
        db,
        student_id=student.id,
        language_slug=language_slug,
        limit=limit,
        include_suppressed=include_suppressed,
    )


@router.post("/personalized/explain", response_model=PersonalizedRevisionExplainResponse)
async def post_personalized_revision_explain(
    payload: PersonalizedRevisionExplainRequest,
    db: Session = Depends(get_db),
) -> PersonalizedRevisionExplainResponse:
    student = _require_student(db)
    try:
        return await explain_personalized_revision_item(
            db,
            student_id=student.id,
            request=payload,
        )
    except RevisionTargetNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "REVISION_TARGET_NOT_FOUND",
                "message": "Requested revision target was not found.",
                "recoverable": True,
            },
        ) from exc
