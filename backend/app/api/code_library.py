from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.repositories.student_repo import get_local_student
from app.schemas.code_library import (
    CodeLibraryEntryCreate,
    CodeLibraryEntryResponse,
    CodeLibraryEntryUpdate,
    CodeLibraryListResponse,
)
from app.services.code_library_service import (
    CodeLibraryValidationError,
    create_entry,
    delete_entry,
    get_entry,
    list_entries,
    update_entry,
)

router = APIRouter(prefix="/api/code-library", tags=["code-library"])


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


@router.get("", response_model=CodeLibraryListResponse)
def get_code_library(
    q: str | None = Query(default=None),
    language_slug: str | None = Query(default=None),
    topic_id: str | None = Query(default=None),
    concept_id: str | None = Query(default=None),
    tag: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> CodeLibraryListResponse:
    student = _require_student(db)
    items = list_entries(
        db,
        student.id,
        q=q,
        language_slug=language_slug,
        topic_id=topic_id,
        concept_id=concept_id,
        tag=tag,
    )
    return CodeLibraryListResponse(student_id=student.id, items=items)


@router.post("", response_model=CodeLibraryEntryResponse, status_code=status.HTTP_201_CREATED)
def post_code_library_entry(
    payload: CodeLibraryEntryCreate,
    db: Session = Depends(get_db),
) -> CodeLibraryEntryResponse:
    student = _require_student(db)
    try:
        return create_entry(db, student.id, payload)
    except CodeLibraryValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "CODE_LIBRARY_VALIDATION_ERROR",
                "message": str(exc),
                "recoverable": True,
            },
        ) from exc


@router.get("/{entry_id}", response_model=CodeLibraryEntryResponse)
def get_code_library_entry(
    entry_id: str,
    db: Session = Depends(get_db),
) -> CodeLibraryEntryResponse:
    student = _require_student(db)
    entry = get_entry(db, student.id, entry_id)
    if entry is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "CODE_ENTRY_NOT_FOUND",
                "message": "Code library entry not found for active student.",
                "recoverable": True,
            },
        )
    return entry


@router.patch("/{entry_id}", response_model=CodeLibraryEntryResponse)
def patch_code_library_entry(
    entry_id: str,
    payload: CodeLibraryEntryUpdate,
    db: Session = Depends(get_db),
) -> CodeLibraryEntryResponse:
    student = _require_student(db)
    try:
        entry = update_entry(db, student.id, entry_id, payload)
    except CodeLibraryValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "CODE_LIBRARY_VALIDATION_ERROR",
                "message": str(exc),
                "recoverable": True,
            },
        ) from exc
    if entry is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "CODE_ENTRY_NOT_FOUND",
                "message": "Code library entry not found for active student.",
                "recoverable": True,
            },
        )
    return entry


@router.delete("/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_code_library_entry(
    entry_id: str,
    db: Session = Depends(get_db),
) -> Response:
    student = _require_student(db)
    deleted = delete_entry(db, student.id, entry_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "CODE_ENTRY_NOT_FOUND",
                "message": "Code library entry not found for active student.",
                "recoverable": True,
            },
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
