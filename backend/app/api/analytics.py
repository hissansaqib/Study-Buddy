from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.repositories.student_repo import get_local_student
from app.schemas.analytics import (
    AnalyticsLanguageScope,
    AnalyticsWindow,
    LearningAnalyticsResponse,
)
from app.schemas.curriculum_mastery import (
    CurriculumRoadmapOverviewResponse,
    LanguageRoadmapResponse,
)
from app.services.analytics_service import get_learning_analytics_overview
from app.services.curriculum_mastery_service import (
    get_curriculum_roadmap,
    get_language_roadmap,
)

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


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


@router.get("/overview", response_model=LearningAnalyticsResponse)
def get_analytics_overview(
    window: AnalyticsWindow = Query(default="30d"),
    language_slug: AnalyticsLanguageScope | None = Query(default=None),
    db: Session = Depends(get_db),
) -> LearningAnalyticsResponse:
    student = _require_student(db)
    return get_learning_analytics_overview(
        db,
        student_id=student.id,
        window=window,
        language_slug=language_slug,
    )


@router.get("/roadmap", response_model=CurriculumRoadmapOverviewResponse)
def get_analytics_roadmap(db: Session = Depends(get_db)) -> CurriculumRoadmapOverviewResponse:
    student = _require_student(db)
    return get_curriculum_roadmap(db, student_id=student.id)


@router.get("/roadmap/{language_slug}", response_model=LanguageRoadmapResponse)
def get_analytics_language_roadmap(
    language_slug: Literal["python", "cpp", "java"],
    db: Session = Depends(get_db),
) -> LanguageRoadmapResponse:
    student = _require_student(db)
    return get_language_roadmap(db, student_id=student.id, language_slug=language_slug)
