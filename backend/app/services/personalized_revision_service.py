from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import json
import re
import time

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.curriculum import (
    Concept,
    ProgrammingLanguage,
    Subject,
    Topic,
    TopicCompletion,
    TopicConcept,
    TopicPrerequisite,
)
from app.models.learning_event import LearningEvent
from app.models.learning_profile import (
    ConceptMasteryRecord,
    DerivedEvidence,
    RecurringMistakeRecord,
)
from app.models.recommendation import Recommendation
from app.models.student import StudentSettings, utc_now
from app.schemas.personalized_revision import (
    LanguageScope,
    PersonalizedEvidenceSummary,
    PersonalizedFocusMode,
    PersonalizedPriorityTier,
    PersonalizedRevisionAIOutput,
    PersonalizedRevisionExplainRequest,
    PersonalizedRevisionExplainResponse,
    PersonalizedRevisionItem,
    PersonalizedRevisionQueueResponse,
    SuppressionReason,
)
from app.schemas.revision import RevisionFallbackReason, RevisionTargetType
from app.services.ai_admission import AIAdmissionBusyError, ai_admission
from app.services.ai_diagnostics import log_ai_event
from app.services.ai_response_parser import build_trusted_provenance
from app.services.llm_provider import (
    LLMProvider,
    LLMProviderError,
    LLMRequest,
    LLMTimeoutError,
    OllamaProvider,
)
from app.services.prompt_templates import prompt_registry
from app.services.revision_service import RevisionTargetNotFoundError

RULE_VERSION = "v1"
REVISION_COOLDOWN_HOURS = 24
DISMISSAL_COOLDOWN_DAYS = 7
PROFICIENT_REFRESH_DAYS = 14
MASTERED_REFRESH_DAYS = 30
PROGRESSIVE_INTERVAL_STEP_DAYS = 7
MAX_REFRESH_INTERVAL_DAYS = 30
COLD_START_LIMIT = 3
PREREQUISITE_BOOST = 5.0
MAX_PRIORITY_SCORE = 99.0
SUPPORTED_LANGUAGES: tuple[str, ...] = ("python", "cpp", "java")
_FENCE_RE = re.compile(r"^```(?:json)?\s*\n([\s\S]*?)\n```$", re.IGNORECASE)

_TIER_RANK: dict[PersonalizedPriorityTier, int] = {
    "recurring_mistake": 1,
    "weak_mastery": 2,
    "low_confidence_or_gap": 3,
    "overdue_refresh": 4,
    "cold_start": 5,
}


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _lang_to_scope(language_slug: str | None) -> LanguageScope:
    if language_slug == "python":
        return "python"
    if language_slug == "cpp":
        return "cpp"
    if language_slug == "java":
        return "java"
    return "conceptual"


def _scope_to_lang(scope: LanguageScope) -> str | None:
    return None if scope == "conceptual" else scope


@dataclass
class _QueueCandidate:
    target_type: RevisionTargetType
    target_id: str
    slug: str
    title: str
    subject_slug: str | None
    language_scope: LanguageScope
    focus_mode: PersonalizedFocusMode
    priority_tier: PersonalizedPriorityTier
    priority_score: float
    reason_summary: str
    reason_codes: list[str]
    evidence_summary: PersonalizedEvidenceSummary
    topic_sort_order: int = 0
    prerequisite_depth: int = 0
    prerequisite_hint: str | None = None
    concept_ids: set[str] = field(default_factory=set)
    last_revised_at: datetime | None = None
    next_recommended_after: datetime | None = None
    suppressed_reason: SuppressionReason | None = None


def _compute_prereq_depth(
    topic_id: str,
    mandatory_prereqs: dict[str, set[str]],
    active_topic_ids: set[str],
) -> int:
    """Compute prerequisite depth safely even if the graph contains cycles or missing nodes."""
    depth = 0
    visited: set[str] = {topic_id}
    frontier: set[str] = {
        pid for pid in mandatory_prereqs.get(topic_id, set()) if pid in active_topic_ids and pid not in visited
    }
    while frontier:
        depth += 1
        next_frontier: set[str] = set()
        for pid in frontier:
            visited.add(pid)
            for parent_id in mandatory_prereqs.get(pid, set()):
                if parent_id in active_topic_ids and parent_id not in visited:
                    next_frontier.add(parent_id)
        frontier = next_frontier
    return depth


def _resolve_target_for_concept(
    concept: Concept,
    scope: LanguageScope,
    topics_by_concept: dict[str, list[Topic]],
    langs_by_id: dict[str, str],
    subjects_by_id: dict[str, Subject],
) -> tuple[RevisionTargetType, str, str, str, str | None, int]:
    """Resolve a concept + language scope to the best active Topic or fallback Concept."""
    linked = topics_by_concept.get(concept.id, [])
    target_lang = _scope_to_lang(scope)
    matching_topics = [
        t
        for t in linked
        if (langs_by_id.get(t.language_id) if t.language_id else None) == target_lang
    ]
    if matching_topics:
        chosen = matching_topics[0]
        subj = subjects_by_id.get(chosen.subject_id)
        return ("topic", chosen.id, chosen.slug, chosen.title, subj.slug if subj else None, chosen.sort_order)
    return ("concept", concept.id, concept.slug, concept.title, None, 0)


def _merge_candidate(
    merged: dict[tuple[RevisionTargetType, str, LanguageScope], _QueueCandidate],
    cand: _QueueCandidate,
) -> None:
    key = (cand.target_type, cand.slug, cand.language_scope)
    existing = merged.get(key)
    if existing is None:
        merged[key] = cand
        return

    existing_rank = _TIER_RANK[existing.priority_tier]
    cand_rank = _TIER_RANK[cand.priority_tier]
    if (cand.priority_score, -cand_rank) > (existing.priority_score, -existing_rank):
        combined_codes = list(dict.fromkeys(cand.reason_codes + existing.reason_codes))
        cand.reason_codes = combined_codes
        cand.concept_ids = existing.concept_ids | cand.concept_ids
        if cand.evidence_summary.unresolved_mistake_count < existing.evidence_summary.unresolved_mistake_count:
            cand.evidence_summary.unresolved_mistake_count = existing.evidence_summary.unresolved_mistake_count
        merged[key] = cand
    else:
        existing.reason_codes = list(dict.fromkeys(existing.reason_codes + cand.reason_codes))
        existing.concept_ids |= cand.concept_ids
        if existing.evidence_summary.unresolved_mistake_count < cand.evidence_summary.unresolved_mistake_count:
            existing.evidence_summary.unresolved_mistake_count = cand.evidence_summary.unresolved_mistake_count


def build_personalized_revision_queue(
    db: Session,
    *,
    student_id: str,
    language_slug: LanguageScope | None = None,
    limit: int = 5,
    include_suppressed: bool = False,
    now: datetime | None = None,
) -> PersonalizedRevisionQueueResponse:
    """Deterministically build a read-only Personalized Revision Queue for the active student."""
    current_time = _ensure_utc(now or utc_now())
    cooldown_delta = timedelta(hours=REVISION_COOLDOWN_HOURS)
    dismissal_cutoff = current_time - timedelta(days=DISMISSAL_COOLDOWN_DAYS)

    # 1. Load active curriculum metadata (read-only)
    subjects_by_id = {
        s.id: s for s in db.execute(select(Subject).where(Subject.is_active.is_(True))).scalars().all()
    }
    langs_by_id = {
        l.id: l.slug
        for l in db.execute(select(ProgrammingLanguage).where(ProgrammingLanguage.is_active.is_(True))).scalars().all()
    }
    active_topics = list(
        db.execute(
            select(Topic).where(Topic.is_active.is_(True)).order_by(Topic.sort_order.asc(), Topic.slug.asc())
        ).scalars().all()
    )
    topics_by_id = {t.id: t for t in active_topics}
    active_topic_ids = set(topics_by_id.keys())

    active_concepts = {
        c.id: c for c in db.execute(select(Concept).where(Concept.is_active.is_(True))).scalars().all()
    }

    topics_by_concept: dict[str, list[Topic]] = {}
    concepts_by_topic: dict[str, set[str]] = {}
    for tid, cid in db.execute(select(TopicConcept.topic_id, TopicConcept.concept_id)).all():
        if tid in topics_by_id and cid in active_concepts:
            topics_by_concept.setdefault(cid, []).append(topics_by_id[tid])
            concepts_by_topic.setdefault(tid, set()).add(cid)
    for cid in topics_by_concept:
        topics_by_concept[cid].sort(key=lambda t: (t.sort_order, t.slug))

    mandatory_prereqs: dict[str, set[str]] = {}
    for prereq in db.execute(
        select(TopicPrerequisite).where(TopicPrerequisite.strength == "mandatory")
    ).scalars().all():
        if prereq.topic_id in active_topic_ids and prereq.prerequisite_topic_id in active_topic_ids:
            mandatory_prereqs.setdefault(prereq.topic_id, set()).add(prereq.prerequisite_topic_id)

    completed_topic_ids = set(
        db.execute(select(TopicCompletion.topic_id).where(TopicCompletion.student_id == student_id)).scalars().all()
    )

    # 2. Load student-scoped profile, mastery, mistakes, events, and recommendation suppressions
    settings = db.execute(
        select(StudentSettings).where(StudentSettings.student_id == student_id)
    ).scalar_one_or_none()
    pref_lang = settings.preferred_language if settings and settings.preferred_language in SUPPORTED_LANGUAGES else "python"

    mastery_rows = list(
        db.execute(select(ConceptMasteryRecord).where(ConceptMasteryRecord.student_id == student_id)).scalars().all()
    )
    mastery_by_key: dict[tuple[str, LanguageScope], ConceptMasteryRecord] = {}
    for rec in mastery_rows:
        if rec.concept_id not in active_concepts:
            continue
        scope = _lang_to_scope(rec.language_slug)
        if rec.language_slug is not None and rec.language_slug not in SUPPORTED_LANGUAGES:
            continue
        mastery_by_key[(rec.concept_id, scope)] = rec

    mistake_rows = list(
        db.execute(
            select(RecurringMistakeRecord).where(
                RecurringMistakeRecord.student_id == student_id,
                RecurringMistakeRecord.resolved_at.is_(None),
            )
        ).scalars().all()
    )
    mistakes_by_key: dict[tuple[str, LanguageScope], list[RecurringMistakeRecord]] = {}
    for m in mistake_rows:
        if not m.concept_id or m.concept_id not in active_concepts:
            continue
        if m.language_slug is not None and m.language_slug not in SUPPORTED_LANGUAGES:
            continue
        scope = _lang_to_scope(m.language_slug)
        mistakes_by_key.setdefault((m.concept_id, scope), []).append(m)

    # Index revision.activity.completed timestamps by (topic_id, scope) and (concept_id, scope)
    rev_events = db.execute(
        select(
            LearningEvent.topic_id,
            LearningEvent.concept_id,
            LearningEvent.language_slug,
            LearningEvent.occurred_at,
        )
        .where(
            LearningEvent.student_id == student_id,
            LearningEvent.event_type == "revision.activity.completed",
        )
        .order_by(LearningEvent.occurred_at.desc())
    ).all()
    rev_times_by_topic_scope: dict[tuple[str, LanguageScope], list[datetime]] = {}
    rev_times_by_concept_scope: dict[tuple[str, LanguageScope], list[datetime]] = {}
    for tid, cid, l_slug, occ in rev_events:
        occ_utc = _ensure_utc(occ)
        sc = _lang_to_scope(l_slug)
        if tid:
            rev_times_by_topic_scope.setdefault((tid, sc), []).append(occ_utc)
        if cid:
            rev_times_by_concept_scope.setdefault((cid, sc), []).append(occ_utc)

    # Index latest negative DerivedEvidence timestamps by (concept_id, scope) for cooldown override
    neg_rows = db.execute(
        select(DerivedEvidence.concept_id, DerivedEvidence.language_slug, LearningEvent.occurred_at)
        .join(LearningEvent, DerivedEvidence.source_event_id == LearningEvent.id)
        .where(
            DerivedEvidence.student_id == student_id,
            DerivedEvidence.superseded_by_evidence_id.is_(None),
            DerivedEvidence.classification.in_(("recurring_misconception", "syntax_gap")),
        )
        .order_by(LearningEvent.occurred_at.desc())
    ).all()
    latest_neg_by_concept_scope: dict[tuple[str, LanguageScope], datetime] = {}
    for cid, l_slug, occ in neg_rows:
        if not cid:
            continue
        sc = _lang_to_scope(l_slug)
        occ_utc = _ensure_utc(occ)
        prev = latest_neg_by_concept_scope.get((cid, sc))
        if prev is None or occ_utc > prev:
            latest_neg_by_concept_scope[(cid, sc)] = occ_utc

    # Index active Recommendation suppressions for activity_type == "revision"
    suppressed_recs: dict[tuple[str, str, LanguageScope], tuple[SuppressionReason, datetime]] = {}
    rec_rows = db.execute(
        select(Recommendation).where(
            Recommendation.student_id == student_id,
            Recommendation.activity_type == "revision",
            Recommendation.status.in_(("dismissed", "deferred")),
        )
    ).scalars().all()
    for r in rec_rows:
        sc = _lang_to_scope(r.language_slug)
        key = (r.target_type, r.target_slug, sc)
        if r.status == "dismissed" and r.updated_at and _ensure_utc(r.updated_at) >= dismissal_cutoff:
            until = _ensure_utc(r.updated_at) + timedelta(days=DISMISSAL_COOLDOWN_DAYS)
            suppressed_recs[key] = ("dismissed", until)
        elif r.status == "deferred" and r.deferred_until and _ensure_utc(r.deferred_until) > current_time:
            suppressed_recs[key] = ("deferred", _ensure_utc(r.deferred_until))

    # 3. Generate candidates across Tiers 1-4
    merged: dict[tuple[RevisionTargetType, str, LanguageScope], _QueueCandidate] = {}

    def _evidence_summary_for(cid: str, scope: LanguageScope) -> PersonalizedEvidenceSummary:
        m_rec = mastery_by_key.get((cid, scope))
        m_list = mistakes_by_key.get((cid, scope), [])
        return PersonalizedEvidenceSummary(
            mastery_state=m_rec.mastery_state if m_rec else "insufficient_evidence",
            mastery_score=m_rec.mastery_score if m_rec else None,
            confidence_score=m_rec.confidence_score if m_rec else None,
            evidence_count=m_rec.evidence_count if m_rec else 0,
            unresolved_mistake_count=len(m_list),
        )

    # Tier 1: Recurring mistakes
    for (cid, scope), m_list in mistakes_by_key.items():
        if language_slug is not None and scope != language_slug:
            continue
        concept = active_concepts[cid]
        t_type, t_id, t_slug, t_title, subj_slug, sort_ord = _resolve_target_for_concept(
            concept, scope, topics_by_concept, langs_by_id, subjects_by_id
        )
        total_occ = sum(m.occurrence_count for m in m_list)
        score = min(97.5, round(90.0 + min(total_occ, 5) * 1.5, 2))
        keys_label = ", ".join(sorted({m.mistake_key for m in m_list})[:2])
        _merge_candidate(
            merged,
            _QueueCandidate(
                target_type=t_type,
                target_id=t_id,
                slug=t_slug,
                title=t_title,
                subject_slug=subj_slug,
                language_scope=scope,
                focus_mode="mistake_remediation",
                priority_tier="recurring_mistake",
                priority_score=score,
                reason_summary=f"Unresolved recurring mistake(s) in {scope}: {keys_label} ({total_occ} occurrence(s)).",
                reason_codes=["recurring_mistake"],
                evidence_summary=_evidence_summary_for(cid, scope),
                topic_sort_order=sort_ord,
                concept_ids={cid},
            ),
        )

    # Tiers 2, 3, and 4 from ConceptMasteryRecord
    for (cid, scope), m_rec in mastery_by_key.items():
        if language_slug is not None and scope != language_slug:
            continue
        concept = active_concepts[cid]
        t_type, t_id, t_slug, t_title, subj_slug, sort_ord = _resolve_target_for_concept(
            concept, scope, topics_by_concept, langs_by_id, subjects_by_id
        )
        ev_summary = _evidence_summary_for(cid, scope)

        # Tier 2: Weak mastery (novice / developing)
        if m_rec.mastery_state in {"novice", "developing"}:
            base = 75.0 if m_rec.mastery_state == "novice" else 60.0
            score = round(base + (1.0 - max(0.0, min(1.0, m_rec.mastery_score))) * 10.0, 2)
            focus: PersonalizedFocusMode = "conceptual_review" if scope == "conceptual" else "practical_coding"
            _merge_candidate(
                merged,
                _QueueCandidate(
                    target_type=t_type,
                    target_id=t_id,
                    slug=t_slug,
                    title=t_title,
                    subject_slug=subj_slug,
                    language_scope=scope,
                    focus_mode=focus,
                    priority_tier="weak_mastery",
                    priority_score=score,
                    reason_summary=(
                        f"{m_rec.mastery_state.capitalize()} {scope} mastery ({m_rec.mastery_score:.2f} "
                        f"across {m_rec.evidence_count} event(s)) — reinforce before advancing."
                    ),
                    reason_codes=[f"weak_mastery_{m_rec.mastery_state}"],
                    evidence_summary=ev_summary,
                    topic_sort_order=sort_ord,
                    concept_ids={cid},
                ),
            )

        # Tier 3a: Low confidence
        elif m_rec.evidence_count >= 1 and m_rec.confidence_score < 0.45:
            score = round(50.0 + (0.45 - max(0.0, m_rec.confidence_score)) * 10.0, 2)
            _merge_candidate(
                merged,
                _QueueCandidate(
                    target_type=t_type,
                    target_id=t_id,
                    slug=t_slug,
                    title=t_title,
                    subject_slug=subj_slug,
                    language_scope=scope,
                    focus_mode="balanced_refresh",
                    priority_tier="low_confidence_or_gap",
                    priority_score=score,
                    reason_summary=(
                        f"Low confidence ({m_rec.confidence_score:.2f}) in {scope} mastery — "
                        "review canonical material to stabilize understanding."
                    ),
                    reason_codes=["low_confidence"],
                    evidence_summary=ev_summary,
                    topic_sort_order=sort_ord,
                    concept_ids={cid},
                ),
            )

        # Tier 4: Overdue refresh (proficient / mastered) with progressive interval
        elif m_rec.mastery_state in {"proficient", "mastered"} and m_rec.updated_at is not None:
            updated_utc = _ensure_utc(m_rec.updated_at)
            base_days = PROFICIENT_REFRESH_DAYS if m_rec.mastery_state == "proficient" else MASTERED_REFRESH_DAYS
            rev_list = (
                rev_times_by_topic_scope.get((t_id, scope), [])
                if t_type == "topic"
                else rev_times_by_concept_scope.get((cid, scope), [])
            )
            revisions_since_assessed = sum(1 for rt in rev_list if rt > updated_utc)
            interval_days = min(
                MAX_REFRESH_INTERVAL_DAYS,
                base_days + revisions_since_assessed * PROGRESSIVE_INTERVAL_STEP_DAYS,
            )
            last_touch = max([updated_utc] + rev_list) if rev_list else updated_utc
            elapsed_days = (current_time - last_touch).total_seconds() / 86400.0
            overdue_days = elapsed_days - interval_days
            if overdue_days >= 0.0:
                score = round(35.0 + min(overdue_days, 30.0) * 0.3, 2)
                _merge_candidate(
                    merged,
                    _QueueCandidate(
                        target_type=t_type,
                        target_id=t_id,
                        slug=t_slug,
                        title=t_title,
                        subject_slug=subj_slug,
                        language_scope=scope,
                        focus_mode="balanced_refresh",
                        priority_tier="overdue_refresh",
                        priority_score=score,
                        reason_summary=(
                            f"Due for spaced refresh in {scope} ({int(elapsed_days)}d since last activity; "
                            f"interval {interval_days}d)."
                        ),
                        reason_codes=["overdue_refresh"],
                        evidence_summary=ev_summary,
                        topic_sort_order=sort_ord,
                        concept_ids={cid},
                    ),
                )

    # Tier 3b: Conceptual vs. Practical Coding Gap (>= 0.25)
    for cid, concept in active_concepts.items():
        conc_rec = mastery_by_key.get((cid, "conceptual"))
        if conc_rec is None or conc_rec.evidence_count < 1:
            continue
        for lang in SUPPORTED_LANGUAGES:
            lang_scope = _lang_to_scope(lang)
            lang_rec = mastery_by_key.get((cid, lang_scope))
            if lang_rec is None or lang_rec.evidence_count < 1:
                continue
            gap = conc_rec.mastery_score - lang_rec.mastery_score
            if gap >= 0.25 and (language_slug is None or language_slug == lang_scope):
                t_type, t_id, t_slug, t_title, subj_slug, sort_ord = _resolve_target_for_concept(
                    concept, lang_scope, topics_by_concept, langs_by_id, subjects_by_id
                )
                _merge_candidate(
                    merged,
                    _QueueCandidate(
                        target_type=t_type,
                        target_id=t_id,
                        slug=t_slug,
                        title=t_title,
                        subject_slug=subj_slug,
                        language_scope=lang_scope,
                        focus_mode="practical_coding",
                        priority_tier="low_confidence_or_gap",
                        priority_score=50.0,
                        reason_summary=(
                            f"Practical {lang_scope} mastery ({lang_rec.mastery_score:.2f}) trails "
                            f"conceptual mastery ({conc_rec.mastery_score:.2f}) — focus on syntax and coding examples."
                        ),
                        reason_codes=["conceptual_practical_gap"],
                        evidence_summary=_evidence_summary_for(cid, lang_scope),
                        topic_sort_order=sort_ord,
                        concept_ids={cid},
                    ),
                )
            elif gap <= -0.25 and (language_slug is None or language_slug == "conceptual"):
                t_type, t_id, t_slug, t_title, subj_slug, sort_ord = _resolve_target_for_concept(
                    concept, "conceptual", topics_by_concept, langs_by_id, subjects_by_id
                )
                _merge_candidate(
                    merged,
                    _QueueCandidate(
                        target_type=t_type,
                        target_id=t_id,
                        slug=t_slug,
                        title=t_title,
                        subject_slug=subj_slug,
                        language_scope="conceptual",
                        focus_mode="conceptual_review",
                        priority_tier="low_confidence_or_gap",
                        priority_score=50.0,
                        reason_summary=(
                            f"Conceptual mastery ({conc_rec.mastery_score:.2f}) trails practical {lang_scope} "
                            f"mastery ({lang_rec.mastery_score:.2f}) — review underlying definitions."
                        ),
                        reason_codes=["conceptual_practical_gap"],
                        evidence_summary=_evidence_summary_for(cid, "conceptual"),
                        topic_sort_order=sort_ord,
                        concept_ids={cid},
                    ),
                )

    # 4. Tier 5: Cold-start fallback when no evidence or no candidates in Tiers 1-4
    total_evidence = sum(r.evidence_count for r in mastery_by_key.values()) + len(mistakes_by_key)
    is_cold_start = total_evidence == 0
    if not merged:
        eligible_topics = []
        for t in active_topics:
            if t.id in completed_topic_ids:
                continue
            t_lang = langs_by_id.get(t.language_id) if t.language_id else None
            if t_lang is not None and t_lang not in SUPPORTED_LANGUAGES:
                continue
            t_scope = _lang_to_scope(t_lang)
            if language_slug is not None:
                if t_scope != language_slug:
                    continue
            else:
                if t_lang is not None and t_lang != pref_lang:
                    continue
            eligible_topics.append((t, t_scope))

        beginner = [pair for pair in eligible_topics if pair[0].difficulty_level == "beginner"] or eligible_topics
        for t, t_scope in beginner[:COLD_START_LIMIT]:
            subj = subjects_by_id.get(t.subject_id)
            _merge_candidate(
                merged,
                _QueueCandidate(
                    target_type="topic",
                    target_id=t.id,
                    slug=t.slug,
                    title=t.title,
                    subject_slug=subj.slug if subj else None,
                    language_scope=t_scope,
                    focus_mode="conceptual_review" if t_scope == "conceptual" else "balanced_refresh",
                    priority_tier="cold_start",
                    priority_score=20.0,
                    reason_summary="No assessment evidence yet — start with foundational curriculum material.",
                    reason_codes=["cold_start"],
                    evidence_summary=PersonalizedEvidenceSummary(),
                    topic_sort_order=t.sort_order,
                    concept_ids=set(concepts_by_topic.get(t.id, set())),
                ),
            )

    # 5. Prerequisite depth, prerequisite-first boost, and non-blocking hints
    topic_candidates_by_id: dict[str, list[_QueueCandidate]] = {}
    for cand in merged.values():
        if cand.target_type == "topic":
            cand.prerequisite_depth = _compute_prereq_depth(cand.target_id, mandatory_prereqs, active_topic_ids)
            topic_candidates_by_id.setdefault(cand.target_id, []).append(cand)

    boosted_keys: set[tuple[RevisionTargetType, str, LanguageScope]] = set()
    for cand in list(merged.values()):
        if cand.target_type != "topic":
            continue
        uncompleted_prereqs = [
            topics_by_id[pid]
            for pid in sorted(mandatory_prereqs.get(cand.target_id, set()))
            if pid in topics_by_id and pid not in completed_topic_ids
        ]
        if not uncompleted_prereqs:
            continue
        uncompleted_prereqs.sort(key=lambda t: (t.sort_order, t.slug))
        primary_prereq = uncompleted_prereqs[0]
        cand.prerequisite_hint = f"Review prerequisite: {primary_prereq.title} first"

        for p_topic in uncompleted_prereqs:
            for p_cand in topic_candidates_by_id.get(p_topic.id, []):
                if p_cand.language_scope in {cand.language_scope, "conceptual"}:
                    p_key = (p_cand.target_type, p_cand.slug, p_cand.language_scope)
                    if p_key not in boosted_keys:
                        p_cand.priority_score = min(MAX_PRIORITY_SCORE, round(p_cand.priority_score + PREREQUISITE_BOOST, 2))
                        if "prerequisite_first" not in p_cand.reason_codes:
                            p_cand.reason_codes.append("prerequisite_first")
                        boosted_keys.add(p_key)

    # 6. Apply 24h post-revision cooldown (with negative-event override) and recommendation suppressions
    active_items: list[_QueueCandidate] = []
    suppressed_items: list[_QueueCandidate] = []

    for cand in merged.values():
        # Lookup latest revision timestamp for this target + scope
        rev_times: list[datetime] = []
        if cand.target_type == "topic":
            rev_times.extend(rev_times_by_topic_scope.get((cand.target_id, cand.language_scope), []))
        else:
            rev_times.extend(rev_times_by_concept_scope.get((cand.target_id, cand.language_scope), []))
        cand.last_revised_at = max(rev_times) if rev_times else None

        # Check Recommendation dismiss/defer suppression first
        rec_sup = suppressed_recs.get((cand.target_type, cand.slug, cand.language_scope))
        if rec_sup is not None:
            cand.suppressed_reason, cand.next_recommended_after = rec_sup
            suppressed_items.append(cand)
            continue

        # Check 24-hour post-revision cooldown
        if cand.last_revised_at is not None and (current_time - cand.last_revised_at) < cooldown_delta:
            has_newer_negative = any(
                (latest_neg_by_concept_scope.get((cid, cand.language_scope)) is not None)
                and latest_neg_by_concept_scope[(cid, cand.language_scope)] > cand.last_revised_at
                for cid in cand.concept_ids
            )
            if has_newer_negative:
                if "negative_event_override" not in cand.reason_codes:
                    cand.reason_codes.append("negative_event_override")
            else:
                cand.suppressed_reason = "recently_revised"
                cand.next_recommended_after = cand.last_revised_at + cooldown_delta
                suppressed_items.append(cand)
                continue

        active_items.append(cand)

    def _sort_key(c: _QueueCandidate):
        return (
            0 if c.suppressed_reason is None else 1,
            -round(c.priority_score, 4),
            _TIER_RANK[c.priority_tier],
            c.prerequisite_depth,
            c.topic_sort_order,
            c.slug,
            c.language_scope,
        )

    combined = active_items + (suppressed_items if include_suppressed else [])
    combined.sort(key=_sort_key)
    selected = combined[:limit]

    return PersonalizedRevisionQueueResponse(
        generated_at=current_time,
        rule_version=RULE_VERSION,
        is_cold_start=is_cold_start,
        cooldown_hours=REVISION_COOLDOWN_HOURS,
        items=[
            PersonalizedRevisionItem(
                target_type=c.target_type,
                target_id=c.target_id,
                slug=c.slug,
                title=c.title,
                subject_slug=c.subject_slug,
                language_scope=c.language_scope,
                focus_mode=c.focus_mode,
                priority_tier=c.priority_tier,
                priority_score=c.priority_score,
                reason_summary=c.reason_summary,
                reason_codes=c.reason_codes,
                evidence_summary=c.evidence_summary,
                prerequisite_hint=c.prerequisite_hint,
                last_revised_at=c.last_revised_at,
                next_recommended_after=c.next_recommended_after,
                suppressed_reason=c.suppressed_reason,
            )
            for c in selected
        ],
        suppressed_count=len(suppressed_items),
    )


def _strip_json_fences(raw: str) -> str:
    trimmed = raw.strip()
    match = _FENCE_RE.match(trimmed)
    return match.group(1).strip() if match else trimmed


def _build_deterministic_explanation(
    item: PersonalizedRevisionItem,
    *,
    fallback_reason: RevisionFallbackReason,
) -> PersonalizedRevisionExplainResponse:
    steps: list[str] = [
        f"Open the canonical revision sheet for '{item.title}' ({item.language_scope}).",
    ]
    if item.focus_mode == "mistake_remediation":
        steps.append("Review the Common Mistakes section and your unresolved recurring mistakes first.")
    elif item.focus_mode == "practical_coding":
        steps.append("Inspect the Syntax Reminders and Code Examples, then practice in the Coding Lab.")
    elif item.focus_mode == "conceptual_review":
        steps.append("Focus on the Quick Recap & Key Definitions to strengthen conceptual understanding.")
    else:
        steps.append("Skim the key definitions and syntax reminders to refresh retention.")

    if item.prerequisite_hint:
        steps.append(item.prerequisite_hint + ".")

    return PersonalizedRevisionExplainResponse(
        target_type=item.target_type,
        slug=item.slug,
        language_scope=item.language_scope,
        source="deterministic_fallback",
        is_canonical=False,
        explanation_text=f"Deterministic explanation: {item.reason_summary}",
        suggested_steps=steps[:5],
        provenance=None,
        fallback_reason=fallback_reason,
    )


async def explain_personalized_revision_item(
    db: Session,
    *,
    student_id: str,
    request: PersonalizedRevisionExplainRequest,
    provider: LLMProvider | None = None,
    now: datetime | None = None,
) -> PersonalizedRevisionExplainResponse:
    """Optionally explain why a personalized revision target is prioritized using local AI with deterministic fallback."""
    queue = build_personalized_revision_queue(
        db,
        student_id=student_id,
        language_slug=request.language_scope,
        limit=100,
        include_suppressed=True,
        now=now,
    )
    matched = next(
        (
            it
            for it in queue.items
            if it.target_type == request.target_type
            and it.slug == request.slug
            and it.language_scope == request.language_scope
        ),
        None,
    )
    if matched is None:
        # Verify whether the target exists in curriculum at all; if not, raise RevisionTargetNotFoundError
        if request.target_type == "topic":
            topic = db.execute(
                select(Topic).where(Topic.slug == request.slug, Topic.is_active.is_(True))
            ).scalar_one_or_none()
            if topic is None:
                raise RevisionTargetNotFoundError(f"Revision topic '{request.slug}' not found.")
            matched = PersonalizedRevisionItem(
                target_type="topic",
                target_id=topic.id,
                slug=topic.slug,
                title=topic.title,
                language_scope=request.language_scope,
                focus_mode="balanced_refresh",
                priority_tier="cold_start",
                priority_score=0.0,
                reason_summary="Available for optional review in the Quick Revision catalog.",
                reason_codes=["catalog_browse"],
                evidence_summary=PersonalizedEvidenceSummary(),
            )
        else:
            concept = db.execute(
                select(Concept).where(Concept.slug == request.slug, Concept.is_active.is_(True))
            ).scalar_one_or_none()
            if concept is None:
                raise RevisionTargetNotFoundError(f"Revision concept '{request.slug}' not found.")
            matched = PersonalizedRevisionItem(
                target_type="concept",
                target_id=concept.id,
                slug=concept.slug,
                title=concept.title,
                language_scope=request.language_scope,
                focus_mode="balanced_refresh",
                priority_tier="cold_start",
                priority_score=0.0,
                reason_summary="Available for optional review in the Quick Revision catalog.",
                reason_codes=["catalog_browse"],
                evidence_summary=PersonalizedEvidenceSummary(),
            )

    if not request.use_ai:
        return _build_deterministic_explanation(matched, fallback_reason="ai_disabled")

    tmpl = prompt_registry.get("personalized_revision_explain", 1)
    prompt = tmpl.render(
        target_title=matched.title,
        target_type=matched.target_type,
        language_scope=matched.language_scope,
        focus_mode=matched.focus_mode,
        priority_tier=matched.priority_tier,
        reason_summary=matched.reason_summary,
        evidence_summary=matched.evidence_summary.model_dump_json(),
    )

    active_provider = provider or OllamaProvider()
    start = time.monotonic()
    try:
        with ai_admission.admit():
            llm_resp = active_provider.generate(LLMRequest(prompt=prompt, response_format="json"))
    except AIAdmissionBusyError:
        log_ai_event(
            event="summary_revision",
            status_code="ai_busy",
            provider=getattr(active_provider, "provider_name", "ollama"),
            model=getattr(active_provider, "default_model", getattr(active_provider, "model", None)),
            duration_ms=int((time.monotonic() - start) * 1000),
            template_id=tmpl.template_id,
            template_version=tmpl.version,
        )
        return _build_deterministic_explanation(matched, fallback_reason="ai_busy")
    except LLMTimeoutError:
        log_ai_event(
            event="summary_revision",
            status_code="ai_timeout",
            provider=getattr(active_provider, "provider_name", "ollama"),
            model=getattr(active_provider, "default_model", getattr(active_provider, "model", None)),
            duration_ms=int((time.monotonic() - start) * 1000),
            template_id=tmpl.template_id,
            template_version=tmpl.version,
        )
        return _build_deterministic_explanation(matched, fallback_reason="ai_timeout")
    except LLMProviderError:
        log_ai_event(
            event="summary_revision",
            status_code="ai_unavailable",
            provider=getattr(active_provider, "provider_name", "ollama"),
            model=getattr(active_provider, "default_model", getattr(active_provider, "model", None)),
            duration_ms=int((time.monotonic() - start) * 1000),
            template_id=tmpl.template_id,
            template_version=tmpl.version,
        )
        return _build_deterministic_explanation(matched, fallback_reason="ai_unavailable")

    try:
        parsed_raw = json.loads(_strip_json_fences(llm_resp.text))
        ai_out = PersonalizedRevisionAIOutput.model_validate(parsed_raw)
    except (json.JSONDecodeError, ValidationError, TypeError):
        log_ai_event(
            event="summary_revision",
            status_code="ai_invalid_output",
            provider=llm_resp.provider,
            model=llm_resp.model,
            duration_ms=int((time.monotonic() - start) * 1000),
            template_id=tmpl.template_id,
            template_version=tmpl.version,
        )
        return _build_deterministic_explanation(matched, fallback_reason="ai_invalid_output")

    provenance = build_trusted_provenance(
        task_family="summary_revision",
        template=tmpl,
        llm_response=llm_resp,
        topic_slug=matched.slug if matched.target_type == "topic" else None,
        concept_slug=matched.slug if matched.target_type == "concept" else None,
    )
    log_ai_event(
        event="summary_revision",
        status_code="ok",
        provider=llm_resp.provider,
        model=llm_resp.model,
        duration_ms=int((time.monotonic() - start) * 1000),
        template_id=tmpl.template_id,
        template_version=tmpl.version,
    )
    return PersonalizedRevisionExplainResponse(
        target_type=matched.target_type,
        slug=matched.slug,
        language_scope=matched.language_scope,
        source="ai",
        is_canonical=False,
        explanation_text=ai_out.explanation_text,
        suggested_steps=ai_out.suggested_steps,
        provenance=provenance,
        fallback_reason=None,
    )
