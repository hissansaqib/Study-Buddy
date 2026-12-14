from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import math
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.session import transaction_scope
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
from app.services.curriculum_mastery_service import recompute_subtopic_mastery_for_student

RULE_VERSION = "v1"

THEORETICAL_DIMENSIONS = frozenset({"conceptual_understanding", "syntax_knowledge", "code_tracing"})
PRACTICAL_DIMENSIONS = frozenset({"code_construction", "code_execution", "debugging_correction"})
LANGUAGE_NEUTRAL_DIMENSIONS = frozenset({"conceptual_understanding", "problem_solving"})

# Event-type -> (primary_dimensions, secondary_dimensions)
EVENT_DIMENSION_MAP: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "assessment.mcq.attempted": (("conceptual_understanding",), ("problem_solving",)),
    "assessment.conceptual.attempted": (("conceptual_understanding",), ("problem_solving",)),
    "assessment.output_prediction.attempted": (("code_tracing",), ("syntax_knowledge", "conceptual_understanding")),
    "assessment.code_tracing.attempted": (("code_tracing",), ("problem_solving",)),
    "coding.execution.attempted": (("code_execution", "code_construction"), ("syntax_knowledge",)),
    "coding.debugging.attempted": (("debugging_correction",), ("code_execution", "problem_solving")),
    "tutor.hint.requested": (("independent_performance",), ()),
    "revision.activity.completed": (("conceptual_understanding",), ("independent_performance",)),
    "tutor.permanent_chat.signal_approved": (("conceptual_understanding",), ()),
    "tutor.temporary_chat.signal_approved": (("conceptual_understanding",), ()),
}


def _parse_details(raw: str) -> dict[str, Any]:
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def _base_weight(event: LearningEvent, details: dict[str, Any]) -> float:
    outcome = (event.outcome_status or details.get("outcome_status") or "").lower()
    if event.event_type == "revision.activity.completed" and outcome in {"recorded", "neutral", ""}:
        return 0.0
    if outcome in {"pending", "unknown", "unavailable"}:
        return 0.0
    if event.evidence_origin == "approved_chat_signal":
        return 0.5
    eval_method = str(details.get("evaluation_method", "")).lower()
    if event.evidence_origin == "execution_result" or eval_method == "deterministic":
        return 1.0
    if eval_method == "ai":
        return 0.7
    if event.evidence_origin == "direct_attempt":
        return 1.0
    return 0.5


def _recency_multiplier(occurred_at: datetime, now: datetime) -> float:
    occ = occurred_at if occurred_at.tzinfo is not None else occurred_at.replace(tzinfo=timezone.utc)
    age = now - occ
    if age > timedelta(days=90):
        return 0.50
    if age > timedelta(days=30):
        return 0.75
    return 1.0


def _is_positive_outcome(event: LearningEvent, details: dict[str, Any]) -> bool | None:
    if event.event_type == "tutor.hint.requested":
        if details.get("solution_revealed") is True:
            return False
        return None
    outcome = (event.outcome_status or details.get("outcome_status") or "").lower()
    if event.event_type == "revision.activity.completed" and outcome in {"recorded", "neutral", ""}:
        return None
    if outcome in {"passed", "correct", "success", "completed", "resolved"}:
        return True
    if outcome in {"failed", "incorrect", "error", "compile_error", "runtime_error"}:
        return False
    if details.get("is_correct") is True or details.get("passed") is True:
        return True
    if details.get("is_correct") is False or details.get("passed") is False:
        return False
    return None


def _classification_for(event: LearningEvent, details: dict[str, Any], positive: bool | None) -> str:
    if event.event_type == "tutor.hint.requested" and details.get("solution_revealed") is True:
        return "hint_dependent"
    if positive is True:
        return "demonstrated_strength"
    if positive is False:
        if event.event_type in {"coding.execution.attempted", "coding.debugging.attempted"}:
            return "syntax_gap" if details.get("error_category") == "syntax" else "recurring_misconception"
        return "recurring_misconception"
    return "neutral_practice"


def _confidence_status(weight: float) -> str:
    if weight >= 0.85:
        return "high"
    if weight >= 0.5:
        return "medium"
    return "low"


def _ensure_profile(db: Session, student_id: str) -> LearningProfile:
    profile = db.execute(select(LearningProfile).where(LearningProfile.student_id == student_id)).scalar_one_or_none()
    if profile is None:
        profile = LearningProfile(student_id=student_id, rule_version=RULE_VERSION)
        db.add(profile)
        db.flush()
    return profile


def derive_evidence_for_event(db: Session, event: LearningEvent) -> list[DerivedEvidence]:
    """Deterministically convert a single LearningEvent into 0..N DerivedEvidence rows."""
    details = _parse_details(event.details_json)
    weight = _base_weight(event, details)
    if weight <= 0.0:
        return []

    dims = EVENT_DIMENSION_MAP.get(event.event_type)
    if not dims:
        return []

    primary_dims, secondary_dims = dims
    positive = _is_positive_outcome(event, details)
    classification = _classification_for(event, details, positive)
    conf_status = _confidence_status(weight)

    created: list[DerivedEvidence] = []
    for dim, scale in [(d, 1.0) for d in primary_dims] + [(d, 0.5) for d in secondary_dims]:
        lang = None if dim in LANGUAGE_NEUTRAL_DIMENSIONS else event.language_slug
        ev_weight = round(weight * scale, 4)
        explanation = (
            f"Derived from {event.event_type} ({event.evidence_origin}) "
            f"for {dim} as {classification} with weight {ev_weight}."
        )
        existing = db.execute(
            select(DerivedEvidence).where(
                DerivedEvidence.source_event_id == event.id,
                DerivedEvidence.rule_version == RULE_VERSION,
                DerivedEvidence.skill_dimension == dim,
                DerivedEvidence.classification == classification,
            )
        ).scalar_one_or_none()
        if existing is not None:
            created.append(existing)
            continue

        row = DerivedEvidence(
            source_event_id=event.id,
            student_id=event.student_id,
            concept_id=event.concept_id,
            topic_id=event.topic_id,
            language_slug=lang,
            skill_dimension=dim,
            classification=classification,
            weight=ev_weight,
            confidence_status=conf_status,
            rule_version=RULE_VERSION,
            explanation_text=explanation,
        )
        try:
            with db.begin_nested():
                db.add(row)
                db.flush()
            created.append(row)
        except IntegrityError:
            existing_after = db.execute(
                select(DerivedEvidence).where(
                    DerivedEvidence.source_event_id == event.id,
                    DerivedEvidence.rule_version == RULE_VERSION,
                    DerivedEvidence.skill_dimension == dim,
                    DerivedEvidence.classification == classification,
                )
            ).scalar_one_or_none()
            if existing_after is not None:
                created.append(existing_after)
    return created


def _aggregate_records(
    db: Session,
    student_id: str,
    now: datetime,
) -> tuple[LearningProfile, bool]:
    """Rebuild profile projections deterministically from active DerivedEvidence."""
    profile = _ensure_profile(db, student_id)
    prev_progress = profile.overall_progress_pct

    active_evidence = db.execute(
        select(DerivedEvidence, LearningEvent)
        .join(LearningEvent, DerivedEvidence.source_event_id == LearningEvent.id)
        .where(
            DerivedEvidence.student_id == student_id,
            DerivedEvidence.superseded_by_evidence_id.is_(None),
            DerivedEvidence.rule_version == RULE_VERSION,
        )
        .order_by(LearningEvent.occurred_at.asc(), LearningEvent.recorded_at.asc(), LearningEvent.id.asc())
    ).all()

    # Capture previous concept mastery states before deterministic rebuild
    prev_states = {
        (r.concept_id, r.language_slug): r.mastery_state
        for r in db.execute(
            select(ConceptMasteryRecord).where(ConceptMasteryRecord.student_id == student_id)
        ).scalars().all()
    }

    # Clear existing projections for deterministic rebuild
    db.query(ConceptMasteryRecord).filter(ConceptMasteryRecord.student_id == student_id).delete()
    db.query(SkillDimensionProfile).filter(SkillDimensionProfile.student_id == student_id).delete()
    db.query(RecurringMistakeRecord).filter(RecurringMistakeRecord.student_id == student_id).delete()
    db.flush()

    # Group by skill dimension + language
    dim_buckets: dict[tuple[str, str | None], list[tuple[DerivedEvidence, LearningEvent]]] = {}
    concept_buckets: dict[tuple[str, str | None], list[tuple[DerivedEvidence, LearningEvent]]] = {}
    mistake_buckets: dict[tuple[str, str | None], list[tuple[DerivedEvidence, LearningEvent]]] = {}

    for ev, src in active_evidence:
        dim_buckets.setdefault((ev.skill_dimension, ev.language_slug), []).append((ev, src))
        if ev.concept_id is not None:
            c_lang = None if ev.skill_dimension in LANGUAGE_NEUTRAL_DIMENSIONS else ev.language_slug
            concept_buckets.setdefault((ev.concept_id, c_lang), []).append((ev, src))
        if ev.classification in {"recurring_misconception", "syntax_gap"}:
            details = _parse_details(src.details_json)
            m_key = str(details.get("mistake_key") or details.get("error_category") or ev.classification)
            mistake_buckets.setdefault((m_key, ev.language_slug), []).append((ev, src))

    # Skill dimension profiles
    theo_scores: list[float] = []
    prac_scores: list[float] = []
    for (dim, lang), items in dim_buckets.items():
        pos_w = 0.0
        tot_w = 0.0
        origins: set[str] = set()
        hint_capped = False
        seen_items: dict[str, int] = {}
        for ev, src in items:
            origins.add(src.evidence_origin)
            repeat_key = src.content_item_id or src.id
            seen_items[repeat_key] = seen_items.get(repeat_key, 0) + 1
            repeat_factor = 1.0 / math.sqrt(seen_items[repeat_key])
            w = ev.weight * _recency_multiplier(src.occurred_at, now) * repeat_factor
            tot_w += w
            if ev.classification == "demonstrated_strength":
                pos_w += w
            elif ev.classification == "hint_dependent":
                hint_capped = True

        score = (pos_w / tot_w) if tot_w > 0 else 0.0
        if dim == "independent_performance" and hint_capped:
            score = min(score, 0.5)
        conf = min(1.0, (len(items) / 5.0) * 0.6 + (len(origins) / 2.0) * 0.4)
        db.add(
            SkillDimensionProfile(
                student_id=student_id,
                skill_dimension=dim,
                language_slug=lang,
                score=round(score, 4),
                confidence_score=round(conf, 4),
                evidence_count=len(items),
                rule_version=RULE_VERSION,
            )
        )
        if dim in THEORETICAL_DIMENSIONS:
            theo_scores.append(score)
        elif dim in PRACTICAL_DIMENSIONS:
            prac_scores.append(score)

    # Concept mastery records
    mastered_count = 0
    for (concept_id, lang), items in concept_buckets.items():
        pos_w = 0.0
        neg_w = 0.0
        tot_w = 0.0
        origins: set[str] = set()
        event_ids: list[str] = []
        hint_blocked = False
        for ev, src in items:
            origins.add(src.evidence_origin)
            if src.id not in event_ids:
                event_ids.append(src.id)
            w = ev.weight * _recency_multiplier(src.occurred_at, now)
            tot_w += w
            if ev.classification == "demonstrated_strength":
                pos_w += w
            elif ev.classification in {"recurring_misconception", "syntax_gap"}:
                neg_w += w
            elif ev.classification == "hint_dependent":
                hint_blocked = True

        m_score = (pos_w / tot_w) if tot_w > 0 else 0.0
        contradiction = min(pos_w, neg_w) / tot_w if tot_w > 0 else 0.0
        conf = max(
            0.0,
            min(1.0, (len(event_ids) / 5.0) * 0.6 + (len(origins) / 2.0) * 0.4 - contradiction * 0.3),
        )

        if len(event_ids) < 3 or conf < 0.35:
            state = "insufficient_evidence"
        elif m_score >= 0.85 and not hint_blocked and contradiction < 0.15:
            state = "mastered"
            mastered_count += 1
        elif m_score >= 0.70:
            state = "proficient"
        elif m_score >= 0.45:
            state = "developing"
        else:
            state = "novice"

        db.add(
            ConceptMasteryRecord(
                student_id=student_id,
                concept_id=concept_id,
                language_slug=lang,
                mastery_state=state,
                mastery_score=round(m_score, 4),
                confidence_score=round(conf, 4),
                evidence_count=len(event_ids),
                supporting_event_ids_json=json.dumps(event_ids),
                rule_version=RULE_VERSION,
            )
        )

    # Recurring mistakes
    for (m_key, lang), items in mistake_buckets.items():
        event_ids = []
        first_seen = items[0][1].occurred_at
        last_seen = items[-1][1].occurred_at
        concept_id = items[-1][0].concept_id
        for _, src in items:
            if src.id not in event_ids:
                event_ids.append(src.id)
        db.add(
            RecurringMistakeRecord(
                student_id=student_id,
                concept_id=concept_id,
                language_slug=lang,
                mistake_key=m_key,
                description=f"Recurring pattern: {m_key}",
                occurrence_count=len(event_ids),
                first_seen_at=first_seen,
                last_seen_at=last_seen,
                supporting_event_ids_json=json.dumps(event_ids),
                rule_version=RULE_VERSION,
            )
        )

    # Overall progress
    total_topics = db.execute(select(func.count(Topic.id))).scalar_one() or 0
    completed_topics = (
        db.execute(select(func.count(TopicCompletion.id)).where(TopicCompletion.student_id == student_id)).scalar_one()
        or 0
    )
    total_concepts = db.execute(select(func.count(Concept.id))).scalar_one() or 0
    covered_concepts = len({cid for cid, _ in concept_buckets.keys()})

    topic_pct = (completed_topics / total_topics * 100.0) if total_topics > 0 else 0.0
    concept_pct = (covered_concepts / total_concepts * 100.0) if total_concepts > 0 else 0.0
    overall_pct = round((topic_pct + concept_pct) / 2.0, 2)

    profile.overall_progress_pct = overall_pct
    profile.theoretical_score = round(sum(theo_scores) / len(theo_scores), 4) if theo_scores else 0.0
    profile.practical_score = round(sum(prac_scores) / len(prac_scores), 4) if prac_scores else 0.0
    profile.confidence_level = "high" if len(active_evidence) >= 10 else ("medium" if len(active_evidence) >= 3 else "low")
    profile.derivation_status = "completed"
    profile.derivation_error = None
    profile.last_derived_at = now
    db.flush()

    new_states = {
        (r.concept_id, r.language_slug): r.mastery_state
        for r in db.execute(
            select(ConceptMasteryRecord).where(ConceptMasteryRecord.student_id == student_id)
        ).scalars().all()
    }
    state_changed = bool(prev_states) and new_states != prev_states

    # Recompute event-sourced 30/70 tiered subtopic mastery inside the same transaction
    recompute_subtopic_mastery_for_student(db, student_id)

    # Milestone snapshot check (never rewrite historical snapshots)
    last_snap = db.execute(
        select(ProfileSnapshot)
        .where(ProfileSnapshot.student_id == student_id)
        .order_by(ProfileSnapshot.snapshot_date.desc(), ProfileSnapshot.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()

    unchanged_from_last = (
        last_snap is not None
        and last_snap.overall_progress_pct == overall_pct
        and last_snap.mastered_concepts_count == mastered_count
        and last_snap.theoretical_score == profile.theoretical_score
        and last_snap.practical_score == profile.practical_score
    )
    meaningful_change = not unchanged_from_last and (
        last_snap is None
        or abs(overall_pct - last_snap.overall_progress_pct) >= 5.0
        or mastered_count != last_snap.mastered_concepts_count
        or state_changed
    )
    if meaningful_change:
        db.add(
            ProfileSnapshot(
                student_id=student_id,
                snapshot_date=now,
                milestone_reason="milestone_progress_update",
                overall_progress_pct=overall_pct,
                mastered_concepts_count=mastered_count,
                theoretical_score=profile.theoretical_score,
                practical_score=profile.practical_score,
                rule_version=RULE_VERSION,
            )
        )
    return profile, meaningful_change


def derive_for_event(db: Session, event_id: str) -> None:
    """Post-commit derivation entrypoint. Never raises to caller; records failed status on error."""
    event = db.execute(select(LearningEvent).where(LearningEvent.id == event_id)).scalar_one_or_none()
    if event is None:
        return
    try:
        with transaction_scope(db):
            derive_evidence_for_event(db, event)
            _aggregate_records(db, event.student_id, utc_now())
    except Exception as exc:
        try:
            with transaction_scope(db):
                profile = _ensure_profile(db, event.student_id)
                profile.derivation_status = "failed"
                profile.derivation_error = str(exc)[:500]
        except Exception:
            pass


def recompute_profile(db: Session, student_id: str) -> LearningProfile:
    """Idempotently recompute all DerivedEvidence and profile projections for a student."""
    with transaction_scope(db):
        events = db.execute(
            select(LearningEvent)
            .where(LearningEvent.student_id == student_id)
            .order_by(LearningEvent.occurred_at.asc(), LearningEvent.recorded_at.asc(), LearningEvent.id.asc())
        ).scalars().all()
        for ev in events:
            derive_evidence_for_event(db, ev)
        profile, _ = _aggregate_records(db, student_id, utc_now())
        return profile
