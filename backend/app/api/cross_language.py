from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.repositories.student_repo import get_local_student
from app.schemas.ai import LanguageSlug
from app.schemas.cross_language import (
    CrossLanguageCompareRequest,
    CrossLanguageCompareResponse,
    CrossLanguageConceptListResponse,
    CrossLanguageTransferResponse,
    MappingStatus,
)
from app.services.cross_language_service import (
    ConceptNotFoundError,
    compare_cross_language_concept,
    list_cross_language_concepts,
)
from app.services.cross_language_transfer import resolve_cross_language_transfer

router = APIRouter(prefix="/api/cross-language", tags=["cross-language"])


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


@router.get("/concepts", response_model=CrossLanguageConceptListResponse)
def get_cross_language_concepts(
    mapping_status: MappingStatus | None = Query(default=None),
    q: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> CrossLanguageConceptListResponse:
    _require_student(db)
    res = list_cross_language_concepts(db)
    concepts = res.concepts

    if mapping_status is not None:
        concepts = [c for c in concepts if c.mapping_status == mapping_status]

    if q is not None and q.strip():
        needle = q.strip().lower()
        concepts = [
            c
            for c in concepts
            if needle in c.slug.lower()
            or needle in c.title.lower()
            or needle in c.description.lower()
        ]

    return CrossLanguageConceptListResponse(concepts=concepts[offset : offset + limit])


@router.post("/compare", response_model=CrossLanguageCompareResponse)
def post_cross_language_compare(
    payload: CrossLanguageCompareRequest,
    db: Session = Depends(get_db),
) -> CrossLanguageCompareResponse:
    _require_student(db)
    try:
        return compare_cross_language_concept(db, payload)
    except ConceptNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "CONCEPT_NOT_FOUND",
                "message": "Requested concept was not found.",
                "recoverable": True,
            },
        ) from exc


@router.get("/transfer", response_model=CrossLanguageTransferResponse)
def get_cross_language_transfer(
    target_language: Annotated[LanguageSlug, Query()],
    topic_slug: Annotated[str | None, Query(min_length=1, max_length=120)] = None,
    concept_slug: Annotated[str | None, Query(min_length=1, max_length=120)] = None,
    db: Session = Depends(get_db),
) -> CrossLanguageTransferResponse:
    student = _require_student(db)
    if topic_slug is None and concept_slug is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "MISSING_TARGET",
                "message": "Provide topic_slug or concept_slug.",
                "recoverable": True,
            },
        )
    try:
        return resolve_cross_language_transfer(
            db,
            student_id=student.id,
            target_language=target_language,
            topic_slug=topic_slug,
            concept_slug=concept_slug,
        )
    except ConceptNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "CONCEPT_NOT_FOUND",
                "message": "Requested topic or concept was not found.",
                "recoverable": True,
            },
        ) from exc
