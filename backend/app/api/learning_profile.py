import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.curriculum import Concept
from app.models.learning_profile import (
    ConceptMasteryRecord,
    DerivedEvidence,
    LearningProfile,
    ProfileSnapshot,
    RecurringMistakeRecord,
    SkillDimensionProfile,
)
from app.repositories.student_repo import get_local_student
from app.schemas.learning_profile import (
    ConceptMasteryDetailResponse,
    ConceptMasteryResponse,
    DerivedEvidenceSummaryResponse,
    LearningProfileResponse,
    ProfileSnapshotResponse,
    RecurringMistakeResponse,
    SkillDimensionResponse,
)
from app.services.learning_profile_derivation import RULE_VERSION, recompute_profile

router = APIRouter(prefix="/api/profile", tags=["learning-profile"])


def _require_student(db: Session):
    student = get_local_student(db)
    if student is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "STUDENT_NOT_FOUND", "message": "No active local student profile found.", "recoverable": True},
        )
    return student


def _parse_ids(raw: str) -> list[str]:
    try:
        parsed = json.loads(raw)
        return [str(x) for x in parsed] if isinstance(parsed, list) else []
    except Exception:
        return []


def _build_profile_response(db: Session, student_id: str) -> LearningProfileResponse:
    profile = db.execute(select(LearningProfile).where(LearningProfile.student_id == student_id)).scalar_one_or_none()
    dims = db.execute(
        select(SkillDimensionProfile)
        .where(SkillDimensionProfile.student_id == student_id)
        .order_by(SkillDimensionProfile.skill_dimension.asc(), SkillDimensionProfile.language_slug.asc())
    ).scalars().all()

    strengths = [
        f"{d.skill_dimension}" + (f" ({d.language_slug})" if d.language_slug else "")
        for d in dims
        if d.evidence_count >= 3 and d.confidence_score >= 0.50 and d.score >= 0.70
    ]
    weaknesses = [
        f"{d.skill_dimension}" + (f" ({d.language_slug})" if d.language_slug else "")
        for d in dims
        if d.evidence_count >= 3 and d.confidence_score >= 0.50 and d.score < 0.50
    ]

    return LearningProfileResponse(
        student_id=student_id,
        overall_progress_pct=profile.overall_progress_pct if profile else 0.0,
        theoretical_score=profile.theoretical_score if profile else 0.0,
        practical_score=profile.practical_score if profile else 0.0,
        confidence_level=profile.confidence_level if profile else "low",
        derivation_status=profile.derivation_status if profile else "idle",
        derivation_error=profile.derivation_error if profile else None,
        rule_version=profile.rule_version if profile else RULE_VERSION,
        last_derived_at=profile.last_derived_at if profile else None,
        strengths=strengths,
        weaknesses=weaknesses,
        skill_dimensions=[
            SkillDimensionResponse(
                skill_dimension=d.skill_dimension,
                language_slug=d.language_slug,
                score=d.score,
                confidence_score=d.confidence_score,
                evidence_count=d.evidence_count,
                rule_version=d.rule_version,
                updated_at=d.updated_at,
            )
            for d in dims
        ],
    )


@router.get("", response_model=LearningProfileResponse)
def get_profile(db: Session = Depends(get_db)) -> LearningProfileResponse:
    student = _require_student(db)
    return _build_profile_response(db, student.id)


@router.get("/concepts", response_model=list[ConceptMasteryResponse])
def get_profile_concepts(
    language_slug: str | None = Query(default=None, max_length=32),
    mastery_state: Literal["insufficient_evidence", "novice", "developing", "proficient", "mastered"] | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[ConceptMasteryResponse]:
    student = _require_student(db)
    stmt = select(ConceptMasteryRecord).where(ConceptMasteryRecord.student_id == student.id)
    if language_slug is not None:
        stmt = stmt.where(ConceptMasteryRecord.language_slug == language_slug)
    if mastery_state is not None:
        stmt = stmt.where(ConceptMasteryRecord.mastery_state == mastery_state)
    rows = db.execute(stmt.order_by(ConceptMasteryRecord.updated_at.desc()).limit(limit).offset(offset)).scalars().all()
    concept_ids = {r.concept_id for r in rows}
    concept_map: dict[str, Concept] = {}
    if concept_ids:
        concepts = db.execute(select(Concept).where(Concept.id.in_(concept_ids))).scalars().all()
        concept_map = {c.id: c for c in concepts}
    return [
        ConceptMasteryResponse(
            concept_id=r.concept_id,
            concept_slug=concept_map[r.concept_id].slug if r.concept_id in concept_map else None,
            concept_title=concept_map[r.concept_id].title if r.concept_id in concept_map else None,
            language_slug=r.language_slug,
            mastery_state=r.mastery_state,
            mastery_score=r.mastery_score,
            confidence_score=r.confidence_score,
            evidence_count=r.evidence_count,
            supporting_event_ids=_parse_ids(r.supporting_event_ids_json),
            rule_version=r.rule_version,
            updated_at=r.updated_at,
        )
        for r in rows
    ]


@router.get("/concepts/{concept_id}", response_model=ConceptMasteryDetailResponse)
def get_profile_concept_detail(concept_id: str, db: Session = Depends(get_db)) -> ConceptMasteryDetailResponse:
    student = _require_student(db)
    concept = db.execute(select(Concept).where(Concept.id == concept_id)).scalar_one_or_none()
    if concept is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "CONCEPT_NOT_FOUND", "message": "Concept not found.", "recoverable": True},
        )
    records = db.execute(
        select(ConceptMasteryRecord).where(
            ConceptMasteryRecord.student_id == student.id,
            ConceptMasteryRecord.concept_id == concept_id,
        )
    ).scalars().all()
    evidence = db.execute(
        select(DerivedEvidence)
        .where(
            DerivedEvidence.student_id == student.id,
            DerivedEvidence.concept_id == concept_id,
            DerivedEvidence.superseded_by_evidence_id.is_(None),
        )
        .order_by(DerivedEvidence.created_at.desc())
        .limit(100)
    ).scalars().all()

    return ConceptMasteryDetailResponse(
        concept_id=concept_id,
        records=[
            ConceptMasteryResponse(
                concept_id=r.concept_id,
                concept_slug=concept.slug,
                concept_title=concept.title,
                language_slug=r.language_slug,
                mastery_state=r.mastery_state,
                mastery_score=r.mastery_score,
                confidence_score=r.confidence_score,
                evidence_count=r.evidence_count,
                supporting_event_ids=_parse_ids(r.supporting_event_ids_json),
                rule_version=r.rule_version,
                updated_at=r.updated_at,
            )
            for r in records
        ],
        supporting_evidence=[
            DerivedEvidenceSummaryResponse(
                id=e.id,
                source_event_id=e.source_event_id,
                skill_dimension=e.skill_dimension,
                classification=e.classification,
                weight=e.weight,
                confidence_status=e.confidence_status,
                rule_version=e.rule_version,
                explanation_text=e.explanation_text,
                created_at=e.created_at,
            )
            for e in evidence
        ],
    )


@router.get("/mistakes", response_model=list[RecurringMistakeResponse])
def get_profile_mistakes(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[RecurringMistakeResponse]:
    student = _require_student(db)
    rows = db.execute(
        select(RecurringMistakeRecord)
        .where(RecurringMistakeRecord.student_id == student.id)
        .order_by(RecurringMistakeRecord.last_seen_at.desc())
        .limit(limit)
        .offset(offset)
    ).scalars().all()
    return [
        RecurringMistakeResponse(
            id=r.id,
            concept_id=r.concept_id,
            language_slug=r.language_slug,
            mistake_key=r.mistake_key,
            description=r.description,
            occurrence_count=r.occurrence_count,
            first_seen_at=r.first_seen_at,
            last_seen_at=r.last_seen_at,
            resolved_at=r.resolved_at,
            supporting_event_ids=_parse_ids(r.supporting_event_ids_json),
            rule_version=r.rule_version,
        )
        for r in rows
    ]


@router.get("/history", response_model=list[ProfileSnapshotResponse])
def get_profile_history(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[ProfileSnapshotResponse]:
    student = _require_student(db)
    rows = db.execute(
        select(ProfileSnapshot)
        .where(ProfileSnapshot.student_id == student.id)
        .order_by(ProfileSnapshot.snapshot_date.asc(), ProfileSnapshot.created_at.asc())
        .limit(limit)
        .offset(offset)
    ).scalars().all()
    return [
        ProfileSnapshotResponse(
            id=r.id,
            snapshot_date=r.snapshot_date,
            milestone_reason=r.milestone_reason,
            overall_progress_pct=r.overall_progress_pct,
            mastered_concepts_count=r.mastered_concepts_count,
            theoretical_score=r.theoretical_score,
            practical_score=r.practical_score,
            rule_version=r.rule_version,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.post("/recompute", response_model=LearningProfileResponse)
def post_profile_recompute(db: Session = Depends(get_db)) -> LearningProfileResponse:
    student = _require_student(db)
    recompute_profile(db, student.id)
    return _build_profile_response(db, student.id)
