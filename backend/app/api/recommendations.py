import json
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.recommendation import Recommendation
from app.repositories.student_repo import get_local_student
from app.schemas.recommendation import (
    EvidenceRefResponse,
    RecommendationActionRequest,
    RecommendationExplainResponse,
    RecommendationListResponse,
    RecommendationResponse,
)
from app.services.ai_admission import AIAdmissionBusyError, ai_admission
from app.services.llm_provider import LLMProviderError, LLMRequest, OllamaProvider
from app.services.prompt_templates import prompt_registry
from app.services.recommendation_service import (
    RULE_VERSION,
    InvalidRecommendationTransitionError,
    apply_recommendation_action,
    is_recommendations_stale,
    refresh_recommendations,
)

router = APIRouter(prefix="/api/recommendations", tags=["recommendations"])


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


def _parse_evidence_refs(raw: str) -> list[EvidenceRefResponse]:
    try:
        parsed = json.loads(raw)
        if not isinstance(parsed, list):
            return []
        return [
            EvidenceRefResponse(
                type=str(item.get("type", "unknown")),
                id=str(item["id"]) if item.get("id") is not None else None,
                label=str(item.get("label", "")),
            )
            for item in parsed
            if isinstance(item, dict)
        ]
    except Exception:
        return []


def _to_response(rec: Recommendation) -> RecommendationResponse:
    return RecommendationResponse(
        id=rec.id,
        student_id=rec.student_id,
        category=rec.category,
        target_type=rec.target_type,
        target_id=rec.target_id,
        target_slug=rec.target_slug,
        language_slug=rec.language_slug,
        activity_type=rec.activity_type,
        recommended_difficulty=rec.recommended_difficulty,
        priority_score=rec.priority_score,
        rule_id=rec.rule_id,
        rule_version=rec.rule_version,
        reason_summary=rec.reason_summary,
        evidence_refs=_parse_evidence_refs(rec.evidence_refs_json),
        status=rec.status,
        deferred_until=rec.deferred_until,
        created_at=rec.created_at,
        updated_at=rec.updated_at,
    )


def _list_active(
    db: Session,
    student_id: str,
    *,
    category: str | None = None,
    language_slug: str | None = None,
) -> RecommendationListResponse:
    stmt = (
        select(Recommendation)
        .where(Recommendation.student_id == student_id, Recommendation.status == "active")
        .order_by(Recommendation.priority_score.desc(), Recommendation.target_slug.asc())
    )
    if category is not None:
        stmt = stmt.where(Recommendation.category == category)
    if language_slug is not None:
        stmt = stmt.where(Recommendation.language_slug == language_slug)
    items = db.execute(stmt).scalars().all()
    refreshed_at = max((r.created_at for r in items), default=None)
    return RecommendationListResponse(
        student_id=student_id,
        rule_version=RULE_VERSION,
        refreshed_at=refreshed_at,
        items=[_to_response(r) for r in items],
    )


@router.get("", response_model=RecommendationListResponse)
def get_recommendations(
    category: str | None = Query(default=None),
    language_slug: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> RecommendationListResponse:
    student = _require_student(db)
    if is_recommendations_stale(db, student.id):
        refresh_recommendations(db, student.id)
    return _list_active(db, student.id, category=category, language_slug=language_slug)


@router.post("/refresh", response_model=RecommendationListResponse)
def post_refresh_recommendations(
    db: Session = Depends(get_db),
) -> RecommendationListResponse:
    student = _require_student(db)
    refresh_recommendations(db, student.id)
    return _list_active(db, student.id)


@router.post("/{recommendation_id}/action", response_model=RecommendationResponse)
def post_recommendation_action(
    recommendation_id: str,
    payload: RecommendationActionRequest,
    db: Session = Depends(get_db),
) -> RecommendationResponse:
    student = _require_student(db)
    try:
        rec = apply_recommendation_action(
            db,
            student.id,
            recommendation_id,
            payload.action,
            defer_hours=payload.defer_hours,
        )
    except InvalidRecommendationTransitionError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "INVALID_RECOMMENDATION_TRANSITION",
                "message": str(exc),
                "recoverable": True,
            },
        ) from exc

    if rec is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "RECOMMENDATION_NOT_FOUND",
                "message": "Recommendation not found for active student.",
                "recoverable": True,
            },
        )
    return _to_response(rec)


@router.post("/{recommendation_id}/explain", response_model=RecommendationExplainResponse)
def post_recommendation_explain(
    recommendation_id: str,
    db: Session = Depends(get_db),
) -> RecommendationExplainResponse:
    student = _require_student(db)
    rec = db.execute(
        select(Recommendation).where(
            Recommendation.id == recommendation_id,
            Recommendation.student_id == student.id,
        )
    ).scalar_one_or_none()
    if rec is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "RECOMMENDATION_NOT_FOUND",
                "message": "Recommendation not found for active student.",
                "recoverable": True,
            },
        )

    try:
        prompt = prompt_registry.get("recommendation_explain", 1).render(
            target_slug=rec.target_slug,
            activity_type=rec.activity_type,
            recommended_difficulty=rec.recommended_difficulty,
            reason_summary=rec.reason_summary,
        )
        with ai_admission.admit():
            provider = OllamaProvider(timeout_seconds=15.0)
            llm_res = provider.generate(LLMRequest(prompt=prompt))
        text = llm_res.text.strip() if isinstance(llm_res.text, str) else ""
        if not text or len(text) > 1000:
            return RecommendationExplainResponse(
                id=rec.id,
                explanation=rec.reason_summary,
                source="deterministic_fallback",
            )
        return RecommendationExplainResponse(
            id=rec.id,
            explanation=text,
            source="ai",
        )
    except (AIAdmissionBusyError, LLMProviderError, TimeoutError):
        return RecommendationExplainResponse(
            id=rec.id,
            explanation=rec.reason_summary,
            source="deterministic_fallback",
        )
