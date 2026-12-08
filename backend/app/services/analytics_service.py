from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.curriculum import Concept, Topic, TopicCompletion
from app.models.learning_event import LearningEvent
from app.models.learning_profile import (
    ConceptMasteryRecord,
    DerivedEvidence,
    LearningProfile,
    ProfileSnapshot,
    RecurringMistakeRecord,
    SkillDimensionProfile,
)
from app.models.student import utc_now
from app.schemas.analytics import (
    AnalyticsActivityBucket,
    AnalyticsActivityOverview,
    AnalyticsDimensionMetric,
    AnalyticsInsightItem,
    AnalyticsLanguageBreakdown,
    AnalyticsLanguageScope,
    AnalyticsMasteryDistribution,
    AnalyticsMistakeItem,
    AnalyticsMistakesOverview,
    AnalyticsSnapshotPoint,
    AnalyticsSummary,
    AnalyticsTrendsOverview,
    AnalyticsWindow,
    EvidenceTrendStatus,
    LearningAnalyticsResponse,
)
from app.services.learning_profile_derivation import (
    PRACTICAL_DIMENSIONS,
    THEORETICAL_DIMENSIONS,
)

WINDOW_DAYS: dict[AnalyticsWindow, int | None] = {
    "7d": 7,
    "30d": 30,
    "90d": 90,
    "all": None,
}
MIN_EVIDENCE_FOR_RATIO = 3
MAX_INSIGHTS = 5
MAX_MISTAKES = 10
MAX_SNAPSHOTS = 50
SUPPORTED_SCOPES: tuple[AnalyticsLanguageScope, ...] = ("conceptual", "python", "cpp", "java")

_PASSED_OUTCOMES = frozenset({"passed", "correct", "success", "completed", "resolved"})
_FAILED_OUTCOMES = frozenset({"failed", "incorrect", "error", "compile_error", "runtime_error"})


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _lang_to_scope(language_slug: str | None) -> AnalyticsLanguageScope:
    if language_slug == "python":
        return "python"
    if language_slug == "cpp":
        return "cpp"
    if language_slug == "java":
        return "java"
    return "conceptual"


def _bucket_label(dt: datetime, window: AnalyticsWindow) -> str:
    utc_dt = _ensure_utc(dt)
    if window in ("7d", "30d"):
        return utc_dt.strftime("%Y-%m-%d")
    iso_year, iso_week, _ = utc_dt.isocalendar()
    return f"{iso_year}-W{iso_week:02d}"


def get_learning_analytics_overview(
    db: Session,
    *,
    student_id: str,
    window: AnalyticsWindow = "30d",
    language_slug: AnalyticsLanguageScope | None = None,
    now: datetime | None = None,
) -> LearningAnalyticsResponse:
    """Compute a strictly read-only, active-student-scoped Learning Analytics overview."""
    current_time = _ensure_utc(now or utc_now())
    days = WINDOW_DAYS[window]
    cutoff = current_time - timedelta(days=days) if days is not None else None

    # 1. Curriculum totals (read-only)
    active_topics = list(
        db.execute(select(Topic.id).where(Topic.is_active.is_(True))).scalars().all()
    )
    active_topic_ids = set(active_topics)
    completed_topic_ids = set(
        db.execute(
            select(TopicCompletion.topic_id).where(TopicCompletion.student_id == student_id)
        ).scalars().all()
    )
    topics_total = len(active_topic_ids)
    topics_completed = len(active_topic_ids & completed_topic_ids)
    topic_completion_pct = (
        round((topics_completed / topics_total) * 100.0, 2) if topics_total > 0 else None
    )

    active_concepts = {
        c.id: c
        for c in db.execute(select(Concept).where(Concept.is_active.is_(True))).scalars().all()
    }
    concepts_total = len(active_concepts)

    # 2. Load student profile, skill dimensions, mastery records, and mistakes (read-only)
    profile = db.execute(
        select(LearningProfile).where(LearningProfile.student_id == student_id)
    ).scalar_one_or_none()

    dim_rows = list(
        db.execute(
            select(SkillDimensionProfile)
            .where(SkillDimensionProfile.student_id == student_id)
            .order_by(SkillDimensionProfile.skill_dimension.asc(), SkillDimensionProfile.language_slug.asc())
        ).scalars().all()
    )

    mastery_rows = list(
        db.execute(
            select(ConceptMasteryRecord).where(ConceptMasteryRecord.student_id == student_id)
        ).scalars().all()
    )

    mistake_rows = list(
        db.execute(
            select(RecurringMistakeRecord)
            .where(RecurringMistakeRecord.student_id == student_id)
            .order_by(RecurringMistakeRecord.occurrence_count.desc(), RecurringMistakeRecord.last_seen_at.desc())
        ).scalars().all()
    )

    # 3. Theoretical vs Practical scores (only report when dimension evidence exists)
    theo_ev_count = sum(d.evidence_count for d in dim_rows if d.skill_dimension in THEORETICAL_DIMENSIONS)
    prac_ev_count = sum(d.evidence_count for d in dim_rows if d.skill_dimension in PRACTICAL_DIMENSIONS)
    theoretical_score = profile.theoretical_score if (profile and theo_ev_count > 0) else None
    practical_score = profile.practical_score if (profile and prac_ev_count > 0) else None
    theoretical_practical_gap = (
        round(theoretical_score - practical_score, 4)
        if (theoretical_score is not None and practical_score is not None)
        else None
    )

    # 4. Activity over time: select only non-sensitive scalar columns from LearningEvent
    ev_stmt = select(
        LearningEvent.id,
        LearningEvent.event_type,
        LearningEvent.outcome_status,
        LearningEvent.language_slug,
        LearningEvent.occurred_at,
    ).where(LearningEvent.student_id == student_id)
    if cutoff is not None:
        ev_stmt = ev_stmt.where(LearningEvent.occurred_at >= cutoff)
    ev_rows = db.execute(ev_stmt.order_by(LearningEvent.occurred_at.asc())).all()

    seen_event_ids: set[str] = set()
    buckets: dict[str, dict[str, int]] = {}
    total_events = 0
    assessed_passed = 0
    assessed_failed = 0
    neutral_revisions = 0
    hints_requested = 0

    for ev_id, ev_type, outcome_raw, ev_lang, occ_at in ev_rows:
        if ev_id in seen_event_ids:
            continue
        ev_scope = _lang_to_scope(ev_lang)
        if language_slug is not None and ev_scope != language_slug:
            continue
        seen_event_ids.add(ev_id)
        total_events += 1

        label = _bucket_label(occ_at, window)
        bucket = buckets.setdefault(
            label,
            {"assessed_passed": 0, "assessed_failed": 0, "neutral_revision": 0, "hints": 0},
        )
        outcome = (outcome_raw or "").lower()

        if ev_type == "tutor.hint.requested":
            hints_requested += 1
            bucket["hints"] += 1
        elif ev_type == "revision.activity.completed" and outcome in {"recorded", "neutral", ""}:
            neutral_revisions += 1
            bucket["neutral_revision"] += 1
        elif outcome in _PASSED_OUTCOMES:
            assessed_passed += 1
            bucket["assessed_passed"] += 1
        elif outcome in _FAILED_OUTCOMES:
            assessed_failed += 1
            bucket["assessed_failed"] += 1

    assessed_attempts = assessed_passed + assessed_failed
    pass_rate = (
        round(assessed_passed / assessed_attempts, 4)
        if assessed_attempts >= MIN_EVIDENCE_FOR_RATIO
        else None
    )
    series = [
        AnalyticsActivityBucket(
            bucket_label=lbl,
            assessed_passed=vals["assessed_passed"],
            assessed_failed=vals["assessed_failed"],
            neutral_revision=vals["neutral_revision"],
            hints=vals["hints"],
        )
        for lbl, vals in sorted(buckets.items())
    ]

    # 5. Separated Language Breakdown (Conceptual, Python, C++)
    scopes_to_render = (language_slug,) if language_slug is not None else SUPPORTED_SCOPES
    language_breakdown: list[AnalyticsLanguageBreakdown] = []

    for scope in scopes_to_render:
        scope_mastery = [
            r for r in mastery_rows
            if r.concept_id in active_concepts and _lang_to_scope(r.language_slug) == scope
        ]
        scope_dims = [
            AnalyticsDimensionMetric(
                skill_dimension=d.skill_dimension,
                score=d.score,
                confidence_score=d.confidence_score,
                evidence_count=d.evidence_count,
            )
            for d in dim_rows
            if _lang_to_scope(d.language_slug) == scope
        ]
        scope_unresolved_mistakes = sum(
            1 for m in mistake_rows if m.resolved_at is None and _lang_to_scope(m.language_slug) == scope
        )
        language_breakdown.append(
            AnalyticsLanguageBreakdown(
                language_scope=scope,
                assessed_concepts_count=sum(1 for r in scope_mastery if r.evidence_count > 0),
                mastered_count=sum(1 for r in scope_mastery if r.mastery_state == "mastered"),
                developing_or_novice_count=sum(
                    1 for r in scope_mastery if r.mastery_state in {"developing", "novice"}
                ),
                unresolved_mistakes_count=scope_unresolved_mistakes,
                dimensions=scope_dims,
            )
        )

    # 6. Mastery Distribution (scoped if language_slug filter is active)
    filtered_mastery = [
        r for r in mastery_rows
        if r.concept_id in active_concepts
        and (language_slug is None or _lang_to_scope(r.language_slug) == language_slug)
    ]
    dist_counts = {
        "mastered": 0,
        "proficient": 0,
        "developing": 0,
        "novice": 0,
        "insufficient_evidence": 0,
    }
    covered_concept_ids: set[str] = set()
    for r in filtered_mastery:
        if r.mastery_state in dist_counts:
            dist_counts[r.mastery_state] += 1
        if r.evidence_count > 0:
            covered_concept_ids.add(r.concept_id)
    unassessed_concepts = max(0, concepts_total - len(covered_concept_ids))
    concepts_mastered = len(
        {r.concept_id for r in mastery_rows if r.concept_id in active_concepts and r.mastery_state == "mastered"}
    )

    # 7. Strengths & Improvement Areas (bounded to MAX_INSIGHTS)
    strengths: list[AnalyticsInsightItem] = []
    for d in dim_rows:
        sc = _lang_to_scope(d.language_slug)
        if language_slug is not None and sc != language_slug:
            continue
        if d.evidence_count >= MIN_EVIDENCE_FOR_RATIO and d.confidence_score >= 0.50 and d.score >= 0.70:
            strengths.append(
                AnalyticsInsightItem(
                    kind="skill_dimension",
                    slug_or_key=d.skill_dimension,
                    title=d.skill_dimension.replace("_", " ").title(),
                    language_scope=sc,
                    score=d.score,
                    evidence_count=d.evidence_count,
                    detail=f"Score {round(d.score * 100)}% with {d.evidence_count} evidence items.",
                )
            )
    strengths.sort(key=lambda x: (-(x.score or 0.0), -x.evidence_count, x.slug_or_key))
    strengths = strengths[:MAX_INSIGHTS]

    improvement_areas: list[AnalyticsInsightItem] = []
    for r in filtered_mastery:
        if r.mastery_state in {"novice", "developing"}:
            concept = active_concepts[r.concept_id]
            improvement_areas.append(
                AnalyticsInsightItem(
                    kind="concept",
                    slug_or_key=concept.slug,
                    title=concept.title,
                    language_scope=_lang_to_scope(r.language_slug),
                    score=r.mastery_score,
                    evidence_count=r.evidence_count,
                    detail=f"{r.mastery_state.capitalize()} mastery ({round(r.mastery_score * 100)}%).",
                )
            )
    for m in mistake_rows:
        if m.resolved_at is not None:
            continue
        sc = _lang_to_scope(m.language_slug)
        if language_slug is not None and sc != language_slug:
            continue
        improvement_areas.append(
            AnalyticsInsightItem(
                kind="recurring_mistake",
                slug_or_key=m.mistake_key,
                title=m.description,
                language_scope=sc,
                score=None,
                evidence_count=m.occurrence_count,
                detail=f"Unresolved recurring mistake ({m.occurrence_count} occurrence(s)).",
            )
        )
    improvement_areas.sort(
        key=lambda x: (
            0 if x.kind == "recurring_mistake" else 1,
            x.score if x.score is not None else 0.0,
            -x.evidence_count,
            x.slug_or_key,
        )
    )
    improvement_areas = improvement_areas[:MAX_INSIGHTS]

    # 8. Recurring Mistakes Overview
    filtered_mistakes = [
        m for m in mistake_rows
        if language_slug is None or _lang_to_scope(m.language_slug) == language_slug
    ]
    unresolved_mistakes = [m for m in filtered_mistakes if m.resolved_at is None]
    resolved_count = sum(1 for m in filtered_mistakes if m.resolved_at is not None)
    top_unresolved = [
        AnalyticsMistakeItem(
            mistake_key=m.mistake_key,
            description=m.description,
            concept_slug=active_concepts[m.concept_id].slug if m.concept_id in active_concepts else None,
            concept_title=active_concepts[m.concept_id].title if m.concept_id in active_concepts else None,
            language_scope=_lang_to_scope(m.language_slug),
            occurrence_count=m.occurrence_count,
            last_seen_at=m.last_seen_at,
        )
        for m in unresolved_mistakes[:MAX_MISTAKES]
    ]

    # 9. Longitudinal Trends (ProfileSnapshot + Windowed DerivedEvidence)
    snap_stmt = select(ProfileSnapshot).where(ProfileSnapshot.student_id == student_id)
    if cutoff is not None:
        snap_stmt = snap_stmt.where(ProfileSnapshot.snapshot_date >= cutoff)
    snaps = list(
        db.execute(
            snap_stmt.order_by(ProfileSnapshot.snapshot_date.asc(), ProfileSnapshot.created_at.asc())
        ).scalars().all()
    )[:MAX_SNAPSHOTS]

    if len(snaps) >= 2:
        first_s, last_s = snaps[0], snaps[-1]
        trend_status = "available"
        delta_overall_pct = round(last_s.overall_progress_pct - first_s.overall_progress_pct, 2)
        delta_mastered_count = last_s.mastered_concepts_count - first_s.mastered_concepts_count
        delta_theoretical = round(last_s.theoretical_score - first_s.theoretical_score, 4)
        delta_practical = round(last_s.practical_score - first_s.practical_score, 4)
        status_message = f"Comparing {len(snaps)} milestone snapshots in the selected window."
    else:
        trend_status = "insufficient_history"
        delta_overall_pct = None
        delta_mastered_count = None
        delta_theoretical = None
        delta_practical = None
        status_message = "At least two milestone snapshots are needed to compute a progress trend."

    # Windowed evidence trend & contradiction count
    ev_derived_stmt = (
        select(DerivedEvidence.classification, DerivedEvidence.concept_id, DerivedEvidence.language_slug, LearningEvent.occurred_at)
        .join(LearningEvent, DerivedEvidence.source_event_id == LearningEvent.id)
        .where(
            DerivedEvidence.student_id == student_id,
            DerivedEvidence.superseded_by_evidence_id.is_(None),
        )
    )
    if days is not None:
        prev_cutoff = current_time - timedelta(days=days * 2)
        ev_derived_stmt = ev_derived_stmt.where(LearningEvent.occurred_at >= prev_cutoff)
    derived_rows = db.execute(ev_derived_stmt).all()

    curr_pos = curr_neg = prev_pos = prev_neg = 0
    concept_signals: dict[tuple[str | None, AnalyticsLanguageScope], set[str]] = {}
    for cls, cid, d_lang, occ_at in derived_rows:
        sc = _lang_to_scope(d_lang)
        if language_slug is not None and sc != language_slug:
            continue
        occ_utc = _ensure_utc(occ_at)
        in_current = cutoff is None or occ_utc >= cutoff
        is_pos = cls == "demonstrated_strength"
        is_neg = cls in {"recurring_misconception", "syntax_gap", "hint_dependent"}
        if in_current:
            if is_pos:
                curr_pos += 1
                concept_signals.setdefault((cid, sc), set()).add("pos")
            elif is_neg:
                curr_neg += 1
                concept_signals.setdefault((cid, sc), set()).add("neg")
        else:
            if is_pos:
                prev_pos += 1
            elif is_neg:
                prev_neg += 1

    contradiction_count = sum(1 for sigs in concept_signals.values() if {"pos", "neg"}.issubset(sigs))

    evidence_trend: EvidenceTrendStatus = "insufficient_evidence"
    if cutoff is not None and (curr_pos + curr_neg) >= MIN_EVIDENCE_FOR_RATIO and (prev_pos + prev_neg) >= MIN_EVIDENCE_FOR_RATIO:
        curr_ratio = curr_pos / (curr_pos + curr_neg)
        prev_ratio = prev_pos / (prev_pos + prev_neg)
        diff = curr_ratio - prev_ratio
        if diff >= 0.10:
            evidence_trend = "improving"
        elif diff <= -0.10:
            evidence_trend = "declining"
        else:
            evidence_trend = "stable"

    return LearningAnalyticsResponse(
        generated_at=current_time,
        window=window,
        language_filter=language_slug,
        summary=AnalyticsSummary(
            overall_progress_pct=profile.overall_progress_pct if profile else 0.0,
            topics_completed=topics_completed,
            topics_total=topics_total,
            topic_completion_pct=topic_completion_pct,
            concepts_mastered=concepts_mastered,
            concepts_total=concepts_total,
            confidence_level=profile.confidence_level if profile else "low",
            theoretical_score=theoretical_score,
            practical_score=practical_score,
            theoretical_practical_gap=theoretical_practical_gap,
        ),
        activity=AnalyticsActivityOverview(
            total_events=total_events,
            assessed_attempts=assessed_attempts,
            assessed_passed=assessed_passed,
            assessed_failed=assessed_failed,
            pass_rate=pass_rate,
            neutral_revisions=neutral_revisions,
            hints_requested=hints_requested,
            series=series,
        ),
        language_breakdown=language_breakdown,
        mastery_distribution=AnalyticsMasteryDistribution(
            mastered=dist_counts["mastered"],
            proficient=dist_counts["proficient"],
            developing=dist_counts["developing"],
            novice=dist_counts["novice"],
            insufficient_evidence=dist_counts["insufficient_evidence"],
            unassessed=unassessed_concepts,
        ),
        strengths=strengths,
        improvement_areas=improvement_areas,
        mistakes=AnalyticsMistakesOverview(
            unresolved_count=len(unresolved_mistakes),
            resolved_count=resolved_count,
            top_unresolved=top_unresolved,
        ),
        trends=AnalyticsTrendsOverview(
            trend_status=trend_status,
            snapshot_count=len(snaps),
            delta_overall_pct=delta_overall_pct,
            delta_mastered_count=delta_mastered_count,
            delta_theoretical=delta_theoretical,
            delta_practical=delta_practical,
            evidence_trend=evidence_trend,
            contradiction_count=contradiction_count,
            status_message=status_message,
            snapshots=[
                AnalyticsSnapshotPoint(
                    snapshot_date=s.snapshot_date,
                    milestone_reason=s.milestone_reason,
                    overall_progress_pct=s.overall_progress_pct,
                    mastered_concepts_count=s.mastered_concepts_count,
                    theoretical_score=s.theoretical_score,
                    practical_score=s.practical_score,
                )
                for s in snaps
            ],
        ),
    )
