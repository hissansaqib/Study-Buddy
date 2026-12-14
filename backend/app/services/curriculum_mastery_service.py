from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import json
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.assessment import AssessmentItem, AssessmentSession
from app.models.curriculum import (
    Concept,
    ProgrammingLanguage,
    Subtopic,
    Topic,
    TopicPrerequisite,
)
from app.models.learning_event import LearningEvent
from app.models.learning_profile import RecurringMistakeRecord, SubtopicMasteryRecord
from app.schemas.analytics import AnalyticsMistakeItem
from app.schemas.curriculum_mastery import (
    CurriculumRoadmapOverviewResponse,
    DifficultyTier,
    InProgressTopicItem,
    LanguageRoadmapResponse,
    LanguageRoadmapSummary,
    StageRoadmapGroup,
    SubtopicRoadmapItem,
    TierRatios,
    TopicPrerequisiteRef,
    TopicRoadmapItem,
)

BEGINNER_SHARE = 0.25
INTERMEDIATE_SHARE = 0.35
ADVANCED_SHARE = 0.40

STAGE_ORDER = ("foundations", "core", "intermediate", "dsa", "mastery")
LANGUAGE_ORDER = ("python", "cpp", "java")
LANGUAGE_NAMES = {
    "python": "Python 3.12",
    "cpp": "C++20",
    "java": "Java 25",
}

MCQ_EVENT_TYPES = frozenset(
    {
        "assessment.mcq.attempted",
        "assessment.conceptual.attempted",
        "assessment.output_prediction.attempted",
        "assessment.code_tracing.attempted",
    }
)
CODING_EVENT_TYPES = frozenset(
    {
        "coding.execution.attempted",
        "coding.debugging.attempted",
        "challenge.attempted",
    }
)


@dataclass
class _SubtopicAcc:
    subtopic_id: str
    topic_id: str
    language_slug: str
    mcq_weight: int
    coding_weight: int
    chat_turns_count: int = 0
    self_declared: bool = False
    mcq_ratios: dict[str, float] = field(
        default_factory=lambda: {"beginner": 0.0, "intermediate": 0.0, "advanced": 0.0}
    )
    coding_ratios: dict[str, float] = field(
        default_factory=lambda: {"beginner": 0.0, "intermediate": 0.0, "advanced": 0.0}
    )
    mcq_attempts_count: int = 0
    coding_attempts_count: int = 0
    last_activity_at: datetime | None = None
    touched: bool = False


def _parse_details(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def _extract_difficulty(details: dict[str, Any]) -> DifficultyTier:
    raw = str(details.get("difficulty_level") or details.get("difficulty") or "beginner").strip().lower()
    if raw in ("beginner", "intermediate", "advanced"):
        return raw  # type: ignore[return-value]
    return "beginner"


def _extract_verified_ratio(ev: LearningEvent, details: dict[str, Any]) -> float | None:
    outcome = str(ev.outcome_status or details.get("outcome_status") or "").strip().lower()
    if outcome in {"draft_unexecuted", "unavailable"}:
        return None
    if ev.evidence_origin == "syntax_partial_logic":
        raw_partial = details.get("partial_ratio", details.get("score_ratio", 0.0))
        try:
            val = float(raw_partial)
        except (TypeError, ValueError):
            val = 0.0
        return max(0.0, min(0.65, val))
    if ev.evidence_origin == "podman_partial_tests":
        raw_partial = details.get("score_ratio", details.get("partial_ratio", 0.0))
        try:
            val = float(raw_partial)
        except (TypeError, ValueError):
            val = 0.0
        return max(0.0, min(0.85, val))

    if "score_ratio" in details and details["score_ratio"] is not None:
        try:
            return max(0.0, min(1.0, float(details["score_ratio"])))
        except (TypeError, ValueError):
            pass

    if "passed_tests" in details and "total_tests" in details:
        try:
            total = int(details["total_tests"])
            passed = int(details["passed_tests"])
            if total > 0:
                return max(0.0, min(1.0, passed / total))
        except (TypeError, ValueError):
            pass

    if outcome in {"correct", "passed"}:
        return 1.0
    if outcome in {"incorrect", "failed"}:
        return 0.0
    if details.get("is_correct") is True or details.get("passed") is True:
        return 1.0
    if details.get("is_correct") is False or details.get("passed") is False:
        return 0.0
    return 0.0


def _compute_next_difficulty(beginner_ratio: float, intermediate_ratio: float) -> DifficultyTier:
    if beginner_ratio < 0.75:
        return "beginner"
    if intermediate_ratio < 0.75:
        return "intermediate"
    return "advanced"


def recompute_subtopic_mastery_for_student(db: Session, student_id: str) -> list[SubtopicMasteryRecord]:
    """Deterministically derive and persist SubtopicMasteryRecord rows from LearningEvents inside caller tx."""
    lang_by_id = {
        row.id: row.slug
        for row in db.execute(select(ProgrammingLanguage).where(ProgrammingLanguage.is_active.is_(True))).scalars()
    }
    topics = list(db.execute(select(Topic).where(Topic.is_active.is_(True))).scalars())
    topic_lang_by_id: dict[str, str] = {}
    for t in topics:
        l_slug = lang_by_id.get(t.language_id) if t.language_id else None
        if l_slug in LANGUAGE_ORDER:
            topic_lang_by_id[t.id] = l_slug

    subtopics = list(db.execute(select(Subtopic).where(Subtopic.is_active.is_(True))).scalars())
    acc_by_sub_id: dict[str, _SubtopicAcc] = {}
    subs_by_topic_id: dict[str, list[str]] = {}
    for s in subtopics:
        l_slug = topic_lang_by_id.get(s.topic_id)
        if l_slug is None:
            continue
        acc_by_sub_id[s.id] = _SubtopicAcc(
            subtopic_id=s.id,
            topic_id=s.topic_id,
            language_slug=l_slug,
            mcq_weight=int(s.mcq_weight),
            coding_weight=int(s.coding_weight),
        )
        subs_by_topic_id.setdefault(s.topic_id, []).append(s.id)

    events = list(
        db.execute(
            select(LearningEvent)
            .where(LearningEvent.student_id == student_id)
            .order_by(LearningEvent.occurred_at.asc(), LearningEvent.recorded_at.asc(), LearningEvent.id.asc())
        ).scalars()
    )

    session_by_id = {
        s.id: s
        for s in db.execute(
            select(AssessmentSession).where(AssessmentSession.student_id == student_id)
        ).scalars()
    }
    item_by_id = {
        it.id: it
        for it in db.execute(
            select(AssessmentItem)
            .join(AssessmentSession, AssessmentSession.id == AssessmentItem.session_id)
            .where(AssessmentSession.student_id == student_id)
        ).scalars()
    }

    for ev in events:
        if ev.event_type == "revision.activity.completed":
            continue

        details = _parse_details(ev.details_json)

        resolved_sub_id = ev.subtopic_id
        resolved_topic_id = ev.topic_id
        resolved_lang = ev.language_slug

        if resolved_sub_id is None or resolved_topic_id is None or resolved_lang not in LANGUAGE_ORDER:
            item_id = details.get("item_id")
            linked_item = item_by_id.get(item_id) if isinstance(item_id, str) else None
            linked_sess = session_by_id.get(ev.session_id) if ev.session_id else None
            if linked_item is not None:
                resolved_sub_id = resolved_sub_id or linked_item.subtopic_id
                resolved_topic_id = resolved_topic_id or linked_item.topic_id
                if resolved_lang not in LANGUAGE_ORDER:
                    resolved_lang = linked_item.language_slug
            if linked_sess is not None:
                resolved_sub_id = resolved_sub_id or linked_sess.subtopic_id
                resolved_topic_id = resolved_topic_id or linked_sess.topic_id
                if resolved_lang not in LANGUAGE_ORDER:
                    resolved_lang = linked_sess.language_slug

        target_sub_ids: list[str] = []
        scale = 1.0
        if resolved_sub_id and resolved_sub_id in acc_by_sub_id:
            target_sub_ids = [resolved_sub_id]
            scale = 1.0
            if resolved_lang not in LANGUAGE_ORDER:
                resolved_lang = acc_by_sub_id[resolved_sub_id].language_slug
        elif resolved_topic_id and resolved_topic_id in subs_by_topic_id:
            target_sub_ids = subs_by_topic_id[resolved_topic_id]
            scale = 0.5
        else:
            continue

        if resolved_lang in LANGUAGE_ORDER:
            target_sub_ids = [
                sid for sid in target_sub_ids if acc_by_sub_id[sid].language_slug == resolved_lang
            ]
        if not target_sub_ids:
            continue

        if ev.event_type == "tutor.subtopic.studied":
            if resolved_sub_id is None:
                continue
            acc = acc_by_sub_id[target_sub_ids[0]]
            acc.chat_turns_count += 1
            acc.touched = True
            acc.last_activity_at = ev.occurred_at
            continue

        if ev.event_type == "curriculum.prerequisite.self_declared":
            for sid in target_sub_ids:
                acc = acc_by_sub_id[sid]
                acc.self_declared = True
                acc.touched = True
                acc.last_activity_at = ev.occurred_at
            continue

        if ev.event_type in MCQ_EVENT_TYPES:
            ratio = _extract_verified_ratio(ev, details)
            if ratio is None:
                continue
            tier = _extract_difficulty(details)
            scaled_ratio = max(0.0, min(1.0, ratio * scale))
            for sid in target_sub_ids:
                acc = acc_by_sub_id[sid]
                acc.mcq_attempts_count += 1
                if scaled_ratio > acc.mcq_ratios[tier]:
                    acc.mcq_ratios[tier] = scaled_ratio
                acc.touched = True
                acc.last_activity_at = ev.occurred_at
            continue

        if ev.event_type in CODING_EVENT_TYPES:
            ratio = _extract_verified_ratio(ev, details)
            if ratio is None:
                continue
            tier = _extract_difficulty(details)
            demonstrated_sub_id = details.get("demonstrated_subtopic_id") if resolved_sub_id is None else None
            for sid in target_sub_ids:
                effective_scale = 1.0 if (isinstance(demonstrated_sub_id, str) and sid == demonstrated_sub_id) else scale
                scaled_ratio = max(0.0, min(1.0, ratio * effective_scale))
                acc = acc_by_sub_id[sid]
                acc.coding_attempts_count += 1
                if scaled_ratio > acc.coding_ratios[tier]:
                    acc.coding_ratios[tier] = scaled_ratio
                acc.touched = True
                acc.last_activity_at = ev.occurred_at

    db.execute(delete(SubtopicMasteryRecord).where(SubtopicMasteryRecord.student_id == student_id))

    created: list[SubtopicMasteryRecord] = []
    for acc in acc_by_sub_id.values():
        if not acc.touched:
            continue
        chat_theory = min(30.0, float(acc.chat_turns_count) * 10.0)
        declared_theory = 15.0 if acc.self_declared else 0.0
        theory_score = min(30.0, max(chat_theory, declared_theory))
        if acc.chat_turns_count > 0 and acc.self_declared:
            theory_source = "chat_and_declared"
        elif acc.chat_turns_count > 0:
            theory_source = "chat_studied"
        elif acc.self_declared:
            theory_source = "self_declared"
        else:
            theory_source = "none"

        mcq_weighted = (
            BEGINNER_SHARE * acc.mcq_ratios["beginner"]
            + INTERMEDIATE_SHARE * acc.mcq_ratios["intermediate"]
            + ADVANCED_SHARE * acc.mcq_ratios["advanced"]
        )
        coding_weighted = (
            BEGINNER_SHARE * acc.coding_ratios["beginner"]
            + INTERMEDIATE_SHARE * acc.coding_ratios["intermediate"]
            + ADVANCED_SHARE * acc.coding_ratios["advanced"]
        )

        mcq_score = min(float(acc.mcq_weight), round(acc.mcq_weight * mcq_weighted, 1))
        coding_score = min(float(acc.coding_weight), round(acc.coding_weight * coding_weighted, 1))
        total_percent = min(100.0, round(min(30.0, theory_score) + mcq_score + coding_score, 1))

        rec = SubtopicMasteryRecord(
            student_id=student_id,
            subtopic_id=acc.subtopic_id,
            language_slug=acc.language_slug,
            theory_score=round(theory_score, 1),
            theory_source=theory_source,
            mcq_beginner_ratio=round(acc.mcq_ratios["beginner"], 4),
            mcq_intermediate_ratio=round(acc.mcq_ratios["intermediate"], 4),
            mcq_advanced_ratio=round(acc.mcq_ratios["advanced"], 4),
            coding_beginner_ratio=round(acc.coding_ratios["beginner"], 4),
            coding_intermediate_ratio=round(acc.coding_ratios["intermediate"], 4),
            coding_advanced_ratio=round(acc.coding_ratios["advanced"], 4),
            mcq_score=mcq_score,
            coding_score=coding_score,
            total_percent=total_percent,
            chat_turns_count=acc.chat_turns_count,
            mcq_attempts_count=acc.mcq_attempts_count,
            coding_attempts_count=acc.coding_attempts_count,
            last_activity_at=acc.last_activity_at,
        )
        db.add(rec)
        created.append(rec)

    db.flush()
    return created


def resolve_adaptive_difficulty(
    db: Session,
    student_id: str,
    mode: str,
    language_slug: str,
    topic_id: str | None = None,
    subtopic_id: str | None = None,
) -> DifficultyTier:
    """Resolve beginner -> intermediate -> advanced based on 0.75 tier thresholds."""
    use_coding = mode in ("practical", "coding")

    if subtopic_id is not None:
        rec = db.execute(
            select(SubtopicMasteryRecord).where(
                SubtopicMasteryRecord.student_id == student_id,
                SubtopicMasteryRecord.subtopic_id == subtopic_id,
            )
        ).scalar_one_or_none()
        if rec is None:
            return "beginner"
        beg = rec.coding_beginner_ratio if use_coding else rec.mcq_beginner_ratio
        mid = rec.coding_intermediate_ratio if use_coding else rec.mcq_intermediate_ratio
        return _compute_next_difficulty(beg, mid)

    if topic_id is not None:
        sub_ids = list(
            db.execute(
                select(Subtopic.id).where(Subtopic.topic_id == topic_id, Subtopic.is_active.is_(True))
            ).scalars()
        )
    else:
        lang = db.execute(
            select(ProgrammingLanguage).where(ProgrammingLanguage.slug == language_slug)
        ).scalar_one_or_none()
        if lang is None:
            return "beginner"
        sub_ids = list(
            db.execute(
                select(Subtopic.id)
                .join(Topic, Topic.id == Subtopic.topic_id)
                .where(Topic.language_id == lang.id, Topic.is_active.is_(True), Subtopic.is_active.is_(True))
            ).scalars()
        )

    if not sub_ids:
        return "beginner"

    recs = {
        r.subtopic_id: r
        for r in db.execute(
            select(SubtopicMasteryRecord).where(
                SubtopicMasteryRecord.student_id == student_id,
                SubtopicMasteryRecord.subtopic_id.in_(sub_ids),
            )
        ).scalars()
    }
    beg_sum = 0.0
    mid_sum = 0.0
    for sid in sub_ids:
        r = recs.get(sid)
        if r is not None:
            beg_sum += r.coding_beginner_ratio if use_coding else r.mcq_beginner_ratio
            mid_sum += r.coding_intermediate_ratio if use_coding else r.mcq_intermediate_ratio
    beg_avg = beg_sum / len(sub_ids)
    mid_avg = mid_sum / len(sub_ids)
    return _compute_next_difficulty(beg_avg, mid_avg)


def _build_language_topic_items(
    db: Session,
    student_id: str,
    language_slug: str,
) -> tuple[list[TopicRoadmapItem], float, float, float, int, int, int]:
    lang = db.execute(
        select(ProgrammingLanguage).where(ProgrammingLanguage.slug == language_slug, ProgrammingLanguage.is_active.is_(True))
    ).scalar_one_or_none()
    if lang is None:
        return [], 0.0, 0.0, 0.0, 0, 0, 0

    topics = list(
        db.execute(
            select(Topic)
            .where(Topic.language_id == lang.id, Topic.is_active.is_(True))
            .order_by(Topic.sort_order.asc(), Topic.slug.asc())
        ).scalars()
    )
    if not topics:
        return [], 0.0, 0.0, 0.0, 0, 0, 0

    topic_ids = [t.id for t in topics]
    all_subs = list(
        db.execute(
            select(Subtopic)
            .where(Subtopic.topic_id.in_(topic_ids), Subtopic.is_active.is_(True))
            .order_by(Subtopic.sort_order.asc(), Subtopic.slug.asc())
        ).scalars()
    )
    subs_by_topic: dict[str, list[Subtopic]] = {}
    for s in all_subs:
        subs_by_topic.setdefault(s.topic_id, []).append(s)

    mastery_by_sub_id = {
        r.subtopic_id: r
        for r in db.execute(
            select(SubtopicMasteryRecord).where(
                SubtopicMasteryRecord.student_id == student_id,
                SubtopicMasteryRecord.language_slug == language_slug,
            )
        ).scalars()
    }

    prereq_rows = db.execute(
        select(TopicPrerequisite.topic_id, Topic.slug, Topic.title, TopicPrerequisite.strength)
        .join(Topic, Topic.id == TopicPrerequisite.prerequisite_topic_id)
        .where(TopicPrerequisite.topic_id.in_(topic_ids), Topic.is_active.is_(True))
        .order_by(Topic.sort_order.asc(), Topic.slug.asc())
    ).all()
    prereqs_by_topic: dict[str, list[TopicPrerequisiteRef]] = {}
    for tid, p_slug, p_title, strength in prereq_rows:
        prereqs_by_topic.setdefault(tid, []).append(
            TopicPrerequisiteRef(topic_slug=p_slug, topic_title=p_title, strength=strength)
        )

    topic_items: list[TopicRoadmapItem] = []
    all_totals: list[float] = []
    all_theories: list[float] = []
    all_assessments: list[float] = []
    mastered_subs_total = 0
    in_progress_subs_total = 0

    for t in topics:
        t_subs = subs_by_topic.get(t.id, [])
        sub_items: list[SubtopicRoadmapItem] = []
        t_totals: list[float] = []
        t_mcq_beg = 0.0
        t_mcq_mid = 0.0
        t_cod_beg = 0.0
        t_cod_mid = 0.0
        t_mastered = 0

        for s in t_subs:
            rec = mastery_by_sub_id.get(s.id)
            theory_s = float(rec.theory_score) if rec else 0.0
            theory_src = rec.theory_source if rec else "none"
            mcq_s = float(rec.mcq_score) if rec else 0.0
            cod_s = float(rec.coding_score) if rec else 0.0
            tot_p = float(rec.total_percent) if rec else 0.0
            m_beg = float(rec.mcq_beginner_ratio) if rec else 0.0
            m_mid = float(rec.mcq_intermediate_ratio) if rec else 0.0
            m_adv = float(rec.mcq_advanced_ratio) if rec else 0.0
            c_beg = float(rec.coding_beginner_ratio) if rec else 0.0
            c_mid = float(rec.coding_intermediate_ratio) if rec else 0.0
            c_adv = float(rec.coding_advanced_ratio) if rec else 0.0

            if tot_p >= 80.0:
                t_mastered += 1
                mastered_subs_total += 1
            elif tot_p > 0.0 or (rec is not None and (rec.chat_turns_count > 0 or rec.mcq_attempts_count > 0 or rec.coding_attempts_count > 0)):
                in_progress_subs_total += 1

            t_totals.append(tot_p)
            all_totals.append(tot_p)
            all_theories.append(theory_s)
            all_assessments.append(mcq_s + cod_s)
            t_mcq_beg += m_beg
            t_mcq_mid += m_mid
            t_cod_beg += c_beg
            t_cod_mid += c_mid

            sub_items.append(
                SubtopicRoadmapItem(
                    id=s.id,
                    slug=s.slug,
                    title=s.title,
                    mcq_weight=int(s.mcq_weight),
                    coding_weight=int(s.coding_weight),
                    total_percent=round(tot_p, 1),
                    theory_score=round(theory_s, 1),
                    theory_source=theory_src,  # type: ignore[arg-type]
                    mcq_score=round(mcq_s, 1),
                    coding_score=round(cod_s, 1),
                    mcq_ratios=TierRatios(beginner=m_beg, intermediate=m_mid, advanced=m_adv),
                    coding_ratios=TierRatios(beginner=c_beg, intermediate=c_mid, advanced=c_adv),
                    next_mcq_difficulty=_compute_next_difficulty(m_beg, m_mid),
                    next_coding_difficulty=_compute_next_difficulty(c_beg, c_mid),
                    chat_turns_count=int(rec.chat_turns_count) if rec else 0,
                    mcq_attempts_count=int(rec.mcq_attempts_count) if rec else 0,
                    coding_attempts_count=int(rec.coding_attempts_count) if rec else 0,
                    last_activity_at=rec.last_activity_at if rec else None,
                )
            )

        n_subs = len(t_subs)
        topic_pct = round(sum(t_totals) / n_subs, 1) if n_subs > 0 else 0.0
        next_mcq = _compute_next_difficulty(t_mcq_beg / n_subs, t_mcq_mid / n_subs) if n_subs > 0 else "beginner"
        next_cod = _compute_next_difficulty(t_cod_beg / n_subs, t_cod_mid / n_subs) if n_subs > 0 else "beginner"

        topic_items.append(
            TopicRoadmapItem(
                id=t.id,
                slug=t.slug,
                title=t.title,
                stage=t.stage,
                difficulty_level=t.difficulty_level,
                topic_percent=topic_pct,
                subtopics_mastered=t_mastered,
                subtopics_total=n_subs,
                next_mcq_difficulty=next_mcq,
                next_coding_difficulty=next_cod,
                prerequisites=prereqs_by_topic.get(t.id, []),
                subtopics=sub_items,
            )
        )

    n_all = len(all_totals)
    lang_pct = round(sum(all_totals) / n_all, 1) if n_all > 0 else 0.0
    theory_avg = round(sum(all_theories) / n_all, 1) if n_all > 0 else 0.0
    assessment_avg = round(sum(all_assessments) / n_all, 1) if n_all > 0 else 0.0
    return topic_items, lang_pct, theory_avg, assessment_avg, len(all_subs), mastered_subs_total, in_progress_subs_total


def get_language_roadmap(db: Session, student_id: str, language_slug: str) -> LanguageRoadmapResponse:
    (
        topic_items,
        lang_pct,
        theory_avg,
        assessment_avg,
        subs_total,
        subs_mastered,
        _in_prog,
    ) = _build_language_topic_items(db, student_id, language_slug)

    by_stage: dict[str, list[TopicRoadmapItem]] = {s: [] for s in STAGE_ORDER}
    for item in topic_items:
        by_stage.setdefault(item.stage, []).append(item)

    stages = [StageRoadmapGroup(stage=s, topics=by_stage[s]) for s in STAGE_ORDER if by_stage.get(s)]
    return LanguageRoadmapResponse(
        language_slug=language_slug,  # type: ignore[arg-type]
        language_name=LANGUAGE_NAMES.get(language_slug, language_slug),
        mastery_percent=lang_pct,
        subtopics_mastered=subs_mastered,
        subtopics_total=subs_total,
        theory_avg=theory_avg,
        assessment_avg=assessment_avg,
        next_mcq_difficulty=resolve_adaptive_difficulty(db, student_id, "mcq", language_slug),
        next_coding_difficulty=resolve_adaptive_difficulty(db, student_id, "practical", language_slug),
        stages=stages,
    )


def get_curriculum_roadmap(db: Session, student_id: str) -> CurriculumRoadmapOverviewResponse:
    summaries: list[LanguageRoadmapSummary] = []
    in_progress: list[InProgressTopicItem] = []
    lang_pcts: list[float] = []
    theory_avgs: list[float] = []
    assessment_avgs: list[float] = []

    for l_slug in LANGUAGE_ORDER:
        (
            topic_items,
            lang_pct,
            theory_avg,
            assessment_avg,
            subs_total,
            subs_mastered,
            subs_in_prog,
        ) = _build_language_topic_items(db, student_id, l_slug)
        lang_pcts.append(lang_pct)
        theory_avgs.append(theory_avg)
        assessment_avgs.append(assessment_avg)

        summaries.append(
            LanguageRoadmapSummary(
                language_slug=l_slug,  # type: ignore[arg-type]
                language_name=LANGUAGE_NAMES[l_slug],
                mastery_percent=lang_pct,
                topics_total=len(topic_items),
                subtopics_total=subs_total,
                subtopics_mastered=subs_mastered,
                subtopics_in_progress=subs_in_prog,
                theory_avg=theory_avg,
                assessment_avg=assessment_avg,
            )
        )

        for t_item in topic_items:
            if 0.0 < t_item.topic_percent < 100.0:
                last_act_candidates = [s.last_activity_at for s in t_item.subtopics if s.last_activity_at is not None]
                last_act = max(last_act_candidates) if last_act_candidates else None
                in_progress.append(
                    InProgressTopicItem(
                        language_slug=l_slug,  # type: ignore[arg-type]
                        topic_slug=t_item.slug,
                        topic_title=t_item.title,
                        stage=t_item.stage,
                        topic_percent=t_item.topic_percent,
                        next_mcq_difficulty=t_item.next_mcq_difficulty,
                        next_coding_difficulty=t_item.next_coding_difficulty,
                        last_activity_at=last_act,
                    )
                )

    in_progress.sort(
        key=lambda item: (
            -(item.last_activity_at.timestamp() if item.last_activity_at else 0.0),
            -item.topic_percent,
            item.topic_slug,
        )
    )

    concept_map = {
        c.id: c
        for c in db.execute(select(Concept).where(Concept.is_active.is_(True))).scalars()
    }
    mistakes = list(
        db.execute(
            select(RecurringMistakeRecord)
            .where(
                RecurringMistakeRecord.student_id == student_id,
                RecurringMistakeRecord.resolved_at.is_(None),
            )
            .order_by(RecurringMistakeRecord.occurrence_count.desc(), RecurringMistakeRecord.last_seen_at.desc())
            .limit(8)
        ).scalars()
    )
    unresolved_mistakes: list[AnalyticsMistakeItem] = []
    for m in mistakes:
        c = concept_map.get(m.concept_id) if m.concept_id else None
        scope = m.language_slug if m.language_slug in LANGUAGE_ORDER else "conceptual"
        unresolved_mistakes.append(
            AnalyticsMistakeItem(
                mistake_key=m.mistake_key,
                description=m.description,
                concept_slug=c.slug if c else None,
                concept_title=c.title if c else None,
                language_scope=scope,  # type: ignore[arg-type]
                occurrence_count=int(m.occurrence_count),
                last_seen_at=m.last_seen_at,
            )
        )

    overall_pct = round(sum(lang_pcts) / len(lang_pcts), 1) if lang_pcts else 0.0
    overall_theory = round(sum(theory_avgs) / len(theory_avgs), 1) if theory_avgs else 0.0
    overall_assessment = round(sum(assessment_avgs) / len(assessment_avgs), 1) if assessment_avgs else 0.0

    return CurriculumRoadmapOverviewResponse(
        overall_mastery_percent=overall_pct,
        theory_avg=overall_theory,
        assessment_avg=overall_assessment,
        languages=summaries,
        in_progress_topics=in_progress[:8],
        unresolved_mistakes=unresolved_mistakes,
    )
