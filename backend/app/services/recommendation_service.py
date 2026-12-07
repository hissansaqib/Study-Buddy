from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import transaction_scope
from app.models.curriculum import (
    Concept,
    ProgrammingLanguage,
    Topic,
    TopicCompletion,
    TopicConcept,
    TopicPrerequisite,
)
from app.models.learning_profile import (
    ConceptMasteryRecord,
    LearningProfile,
    RecurringMistakeRecord,
)
from app.models.recommendation import Recommendation
from app.models.student import StudentSettings, utc_now

RULE_VERSION = "v1"
MAX_ACTIVE_RECOMMENDATIONS = 5
DISMISSAL_COOLDOWN_DAYS = 7
STALE_CONCEPT_DAYS = 14
DIFFICULTY_LEVELS = ("beginner", "intermediate", "advanced")


@dataclass(frozen=True)
class _Candidate:
    category: str
    target_type: str
    target_id: str | None
    target_slug: str
    language_slug: str | None
    activity_type: str
    recommended_difficulty: str
    priority_score: float
    tier_rank: int
    topic_sort_order: int
    rule_id: str
    reason_summary: str
    evidence_refs: list[dict[str, Any]]


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _step_difficulty(base_difficulty: str, *, mastery_score: float | None, confidence_score: float | None, evidence_count: int) -> str:
    if base_difficulty not in DIFFICULTY_LEVELS:
        base_difficulty = "beginner"
    idx = DIFFICULTY_LEVELS.index(base_difficulty)
    if mastery_score is not None and confidence_score is not None:
        if mastery_score >= 0.80 and confidence_score >= 0.60 and idx < len(DIFFICULTY_LEVELS) - 1:
            return DIFFICULTY_LEVELS[idx + 1]
        if mastery_score < 0.45 and evidence_count >= 2 and idx > 0:
            return DIFFICULTY_LEVELS[idx - 1]
    return base_difficulty


def is_recommendations_stale(db: Session, student_id: str, *, now: datetime | None = None) -> bool:
    current_time = _ensure_utc(now or utc_now())
    active_recs = db.execute(
        select(Recommendation).where(
            Recommendation.student_id == student_id,
            Recommendation.status == "active",
        )
    ).scalars().all()
    if not active_recs:
        return True

    latest_rec_at = max(_ensure_utc(r.created_at) for r in active_recs)

    profile = db.execute(
        select(LearningProfile).where(LearningProfile.student_id == student_id)
    ).scalar_one_or_none()
    if profile and profile.last_derived_at and _ensure_utc(profile.last_derived_at) > latest_rec_at:
        return True

    settings = db.execute(
        select(StudentSettings).where(StudentSettings.student_id == student_id)
    ).scalar_one_or_none()
    if settings and settings.updated_at and _ensure_utc(settings.updated_at) > latest_rec_at:
        return True

    latest_completion = db.execute(
        select(TopicCompletion.completed_at)
        .where(TopicCompletion.student_id == student_id)
        .order_by(TopicCompletion.completed_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    if latest_completion and _ensure_utc(latest_completion) > latest_rec_at:
        return True

    deferred_expired = db.execute(
        select(Recommendation.id)
        .where(
            Recommendation.student_id == student_id,
            Recommendation.status == "deferred",
            Recommendation.deferred_until <= current_time,
        )
        .limit(1)
    ).scalar_one_or_none()
    return deferred_expired is not None


def refresh_recommendations(
    db: Session,
    student_id: str,
    *,
    now: datetime | None = None,
) -> list[Recommendation]:
    """Deterministically compute and persist active recommendations for a student."""
    current_time = _ensure_utc(now or utc_now())
    cooldown_cutoff = current_time - timedelta(days=DISMISSAL_COOLDOWN_DAYS)

    with transaction_scope(db):
        # 1. Expire deferred recommendations whose window has elapsed (never reset active windows)
        expired_deferred = db.execute(
            select(Recommendation).where(
                Recommendation.student_id == student_id,
                Recommendation.status == "deferred",
                Recommendation.deferred_until <= current_time,
            )
        ).scalars().all()
        for rec in expired_deferred:
            rec.status = "expired"
            rec.updated_at = current_time

        # 2. Expire previous active recommendations
        prev_active = db.execute(
            select(Recommendation).where(
                Recommendation.student_id == student_id,
                Recommendation.status == "active",
            )
        ).scalars().all()
        for rec in prev_active:
            rec.status = "expired"
            rec.updated_at = current_time

        # 3. Build suppression set from recent dismissals & active deferrals
        suppressed_keys: set[tuple[str, str, str | None, str]] = set()
        recent_dismissed = db.execute(
            select(Recommendation).where(
                Recommendation.student_id == student_id,
                Recommendation.status == "dismissed",
                Recommendation.updated_at >= cooldown_cutoff,
            )
        ).scalars().all()
        for rec in recent_dismissed:
            suppressed_keys.add((rec.target_type, rec.target_slug, rec.language_slug, rec.activity_type))

        active_deferred = db.execute(
            select(Recommendation).where(
                Recommendation.student_id == student_id,
                Recommendation.status == "deferred",
                Recommendation.deferred_until > current_time,
            )
        ).scalars().all()
        for rec in active_deferred:
            suppressed_keys.add((rec.target_type, rec.target_slug, rec.language_slug, rec.activity_type))

        # 4. Load student settings, profile, curriculum, and completions
        settings = db.execute(
            select(StudentSettings).where(StudentSettings.student_id == student_id)
        ).scalar_one_or_none()
        pref_lang = settings.preferred_language if settings else "python"
        pref_diff = settings.preferred_difficulty if settings else "beginner"

        profile = db.execute(
            select(LearningProfile).where(LearningProfile.student_id == student_id)
        ).scalar_one_or_none()

        languages = {
            lang.id: lang.slug
            for lang in db.execute(select(ProgrammingLanguage).where(ProgrammingLanguage.is_active.is_(True))).scalars().all()
        }
        topics = db.execute(
            select(Topic).where(Topic.is_active.is_(True)).order_by(Topic.sort_order.asc(), Topic.slug.asc())
        ).scalars().all()
        completed_topic_ids = set(
            db.execute(
                select(TopicCompletion.topic_id).where(TopicCompletion.student_id == student_id)
            ).scalars().all()
        )
        mandatory_prereqs: dict[str, set[str]] = {}
        for prereq in db.execute(
            select(TopicPrerequisite).where(TopicPrerequisite.strength == "mandatory")
        ).scalars().all():
            mandatory_prereqs.setdefault(prereq.topic_id, set()).add(prereq.prerequisite_topic_id)

        eligible_topics: list[Topic] = [
            t
            for t in topics
            if mandatory_prereqs.get(t.id, set()).issubset(completed_topic_ids)
        ]

        mastery_records = db.execute(
            select(ConceptMasteryRecord).where(ConceptMasteryRecord.student_id == student_id)
        ).scalars().all()
        concepts_by_id = {
            c.id: c
            for c in db.execute(select(Concept).where(Concept.is_active.is_(True))).scalars().all()
        }
        total_evidence = sum(m.evidence_count for m in mastery_records)

        candidates: list[_Candidate] = []

        # Cold-start path
        if total_evidence == 0:
            lang_topics = [
                t
                for t in eligible_topics
                if t.id not in completed_topic_ids
                and (languages.get(t.language_id) == pref_lang or t.language_id is None)
            ]
            beginner_topics = [t for t in lang_topics if t.difficulty_level == "beginner"] or lang_topics
            if beginner_topics:
                first_topic = beginner_topics[0]
                t_lang = languages.get(first_topic.language_id) if first_topic.language_id else None
                candidates.append(
                    _Candidate(
                        category="cold_start",
                        target_type="topic",
                        target_id=first_topic.id,
                        target_slug=first_topic.slug,
                        language_slug=t_lang,
                        activity_type="lecture",
                        recommended_difficulty="beginner",
                        priority_score=0.65,
                        tier_rank=3,
                        topic_sort_order=first_topic.sort_order,
                        rule_id="cold_start_v1",
                        reason_summary=f"Starting point based on your preferred language ({pref_lang}) and beginner difficulty setting.",
                        evidence_refs=[{"type": "settings", "id": student_id, "label": f"preferred_language={pref_lang}"}],
                    )
                )
        else:
            # Tier 1: Active recurring mistakes & novice concepts
            mistakes = db.execute(
                select(RecurringMistakeRecord).where(
                    RecurringMistakeRecord.student_id == student_id,
                    RecurringMistakeRecord.resolved_at.is_(None),
                )
            ).scalars().all()
            for m in mistakes:
                if m.language_slug is not None and m.language_slug != pref_lang:
                    continue
                concept = concepts_by_id.get(m.concept_id) if m.concept_id else None
                slug = concept.slug if concept else f"mistake-{m.mistake_key}"
                candidates.append(
                    _Candidate(
                        category="remediation",
                        target_type="concept" if concept else "activity",
                        target_id=concept.id if concept else None,
                        target_slug=slug,
                        language_slug=m.language_slug,
                        activity_type="debugging",
                        recommended_difficulty=_step_difficulty(pref_diff, mastery_score=0.30, confidence_score=0.70, evidence_count=m.occurrence_count),
                        priority_score=0.95,
                        tier_rank=1,
                        topic_sort_order=0,
                        rule_id="recurring_mistake_v1",
                        reason_summary=f"Targeted debugging practice for recurring mistake: {m.mistake_key}.",
                        evidence_refs=[{"type": "recurring_mistake", "id": m.id, "label": m.mistake_key}],
                    )
                )

            for rec in mastery_records:
                if rec.language_slug is not None and rec.language_slug != pref_lang:
                    continue
                if rec.mastery_state == "novice" and rec.evidence_count >= 2:
                    concept = concepts_by_id.get(rec.concept_id)
                    if concept:
                        candidates.append(
                            _Candidate(
                                category="remediation",
                                target_type="concept",
                                target_id=concept.id,
                                target_slug=concept.slug,
                                language_slug=rec.language_slug,
                                activity_type="revision",
                                recommended_difficulty=_step_difficulty(pref_diff, mastery_score=rec.mastery_score, confidence_score=rec.confidence_score, evidence_count=rec.evidence_count),
                                priority_score=0.90,
                                tier_rank=1,
                                topic_sort_order=0,
                                rule_id="novice_concept_remediation_v1",
                                reason_summary=f"Reinforce '{concept.title}' where current mastery is novice ({rec.mastery_score:.2f}).",
                                evidence_refs=[{"type": "concept_mastery", "id": rec.id, "label": f"{concept.slug}:novice"}],
                            )
                        )

            # Tier 2: Theory/practice imbalance
            if profile and profile.confidence_level != "low":
                diff = profile.theoretical_score - profile.practical_score
                if abs(diff) >= 0.25:
                    next_uncompleted = [
                        t
                        for t in eligible_topics
                        if t.id not in completed_topic_ids
                        and (languages.get(t.language_id) == pref_lang or t.language_id is None)
                    ]
                    if next_uncompleted:
                        t = next_uncompleted[0]
                        t_lang = languages.get(t.language_id) if t.language_id else pref_lang
                        if diff > 0:
                            act = "coding_lab"
                            msg = f"Practice '{t.title}' in Coding Lab to balance strong theory ({profile.theoretical_score:.2f}) with practical coding ({profile.practical_score:.2f})."
                        else:
                            act = "mcq"
                            msg = f"Review '{t.title}' concepts to balance practical coding ({profile.practical_score:.2f}) with theoretical understanding ({profile.theoretical_score:.2f})."
                        candidates.append(
                            _Candidate(
                                category="balance",
                                target_type="topic",
                                target_id=t.id,
                                target_slug=t.slug,
                                language_slug=t_lang,
                                activity_type=act,
                                recommended_difficulty=pref_diff,
                                priority_score=0.80,
                                tier_rank=2,
                                topic_sort_order=t.sort_order,
                                rule_id="theory_practice_balance_v1",
                                reason_summary=msg,
                                evidence_refs=[{"type": "learning_profile", "id": profile.id, "label": f"theory={profile.theoretical_score:.2f},practical={profile.practical_score:.2f}"}],
                            )
                        )

            # Tier 3: Next eligible topic progression
            avg_mastery = (
                sum(m.mastery_score for m in mastery_records) / len(mastery_records)
                if mastery_records
                else None
            )
            avg_conf = (
                sum(m.confidence_score for m in mastery_records) / len(mastery_records)
                if mastery_records
                else None
            )
            adj_diff = _step_difficulty(
                pref_diff,
                mastery_score=avg_mastery,
                confidence_score=avg_conf,
                evidence_count=total_evidence,
            )
            for t in eligible_topics:
                if t.id in completed_topic_ids:
                    continue
                t_lang = languages.get(t.language_id) if t.language_id else None
                if t_lang is not None and t_lang != pref_lang:
                    continue
                candidates.append(
                    _Candidate(
                        category="progression",
                        target_type="topic",
                        target_id=t.id,
                        target_slug=t.slug,
                        language_slug=t_lang,
                        activity_type="lecture",
                        recommended_difficulty=adj_diff,
                        priority_score=0.60,
                        tier_rank=3,
                        topic_sort_order=t.sort_order,
                        rule_id="next_eligible_topic_v1",
                        reason_summary=f"Next eligible topic in {t_lang or 'core curriculum'} at {adj_diff} difficulty.",
                        evidence_refs=[{"type": "curriculum_topic", "id": t.id, "label": t.slug}],
                    )
                )

            # Tier 4: Low-confidence diagnostics & stale concept revision
            stale_cutoff = current_time - timedelta(days=STALE_CONCEPT_DAYS)
            for rec in mastery_records:
                if rec.language_slug is not None and rec.language_slug != pref_lang:
                    continue
                concept = concepts_by_id.get(rec.concept_id)
                if not concept:
                    continue
                if rec.confidence_score < 0.40:
                    candidates.append(
                        _Candidate(
                            category="revision",
                            target_type="concept",
                            target_id=concept.id,
                            target_slug=concept.slug,
                            language_slug=rec.language_slug,
                            activity_type="mcq",
                            recommended_difficulty=pref_diff,
                            priority_score=0.45,
                            tier_rank=4,
                            topic_sort_order=0,
                            rule_id="low_confidence_diagnostic_v1",
                            reason_summary=f"Quick diagnostic for '{concept.title}' due to low confidence ({rec.confidence_score:.2f}).",
                            evidence_refs=[{"type": "concept_mastery", "id": rec.id, "label": f"{concept.slug}:low_conf"}],
                        )
                    )
                elif rec.updated_at and _ensure_utc(rec.updated_at) <= stale_cutoff and rec.mastery_state in ("developing", "proficient"):
                    candidates.append(
                        _Candidate(
                            category="revision",
                            target_type="concept",
                            target_id=concept.id,
                            target_slug=concept.slug,
                            language_slug=rec.language_slug,
                            activity_type="revision",
                            recommended_difficulty=pref_diff,
                            priority_score=0.40,
                            tier_rank=4,
                            topic_sort_order=0,
                            rule_id="stale_concept_revision_v1",
                            reason_summary=f"Spaced revision for '{concept.title}' (last practiced over {STALE_CONCEPT_DAYS} days ago).",
                            evidence_refs=[{"type": "concept_mastery", "id": rec.id, "label": f"{concept.slug}:stale"}],
                        )
                    )

        # 5. Deduplicate & filter suppressed
        deduped: dict[tuple[str, str, str | None, str], _Candidate] = {}
        for c in candidates:
            key = (c.target_type, c.target_slug, c.language_slug, c.activity_type)
            if key in suppressed_keys:
                continue
            existing = deduped.get(key)
            if existing is None or c.priority_score > existing.priority_score:
                deduped[key] = c

        # 6. Deterministic sort & cap
        ordered = sorted(
            deduped.values(),
            key=lambda c: (-c.priority_score, c.tier_rank, c.topic_sort_order, c.target_slug, c.activity_type),
        )[:MAX_ACTIVE_RECOMMENDATIONS]

        created: list[Recommendation] = []
        for c in ordered:
            rec = Recommendation(
                student_id=student_id,
                category=c.category,
                target_type=c.target_type,
                target_id=c.target_id,
                target_slug=c.target_slug,
                language_slug=c.language_slug,
                activity_type=c.activity_type,
                recommended_difficulty=c.recommended_difficulty,
                priority_score=c.priority_score,
                rule_id=c.rule_id,
                rule_version=RULE_VERSION,
                reason_summary=c.reason_summary,
                evidence_refs_json=json.dumps(c.evidence_refs),
                status="active",
                created_at=current_time,
                updated_at=current_time,
            )
            db.add(rec)
            created.append(rec)

    for rec in created:
        db.refresh(rec)
    return created


class InvalidRecommendationTransitionError(ValueError):
    pass


_ACTION_TO_STATUS = {
    "accept": "accepted",
    "dismiss": "dismissed",
    "defer": "deferred",
    "complete": "completed",
}

_ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "active": {"accepted", "dismissed", "deferred", "completed"},
    "accepted": {"completed", "dismissed"},
}


def apply_recommendation_action(
    db: Session,
    student_id: str,
    recommendation_id: str,
    action: str,
    *,
    defer_hours: int = 24,
    now: datetime | None = None,
) -> Recommendation | None:
    """Apply a lifecycle action to a student's recommendation."""
    target_status = _ACTION_TO_STATUS.get(action)
    if target_status is None:
        raise InvalidRecommendationTransitionError(f"Unsupported action: {action}")

    current_time = _ensure_utc(now or utc_now())
    with transaction_scope(db):
        rec = db.execute(
            select(Recommendation).where(
                Recommendation.id == recommendation_id,
                Recommendation.student_id == student_id,
            )
        ).scalar_one_or_none()
        if rec is None:
            return None

        allowed = _ALLOWED_TRANSITIONS.get(rec.status, set())
        if target_status not in allowed:
            raise InvalidRecommendationTransitionError(
                f"Cannot transition recommendation from '{rec.status}' to '{target_status}'."
            )

        rec.status = target_status
        if target_status == "deferred":
            rec.deferred_until = current_time + timedelta(hours=defer_hours)
        rec.updated_at = current_time

    db.refresh(rec)
    return rec
