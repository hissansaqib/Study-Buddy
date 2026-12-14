from __future__ import annotations

from collections import deque
from datetime import timezone
import json
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.session import transaction_scope
from app.models.ai_tutor import TopicConversation
from app.models.curriculum import (
    Concept,
    ProgrammingLanguage,
    Subtopic,
    Topic,
    TopicCompletion,
    TopicConcept,
    TopicPrerequisite,
)
from app.models.learning_event import LearningEvent
from app.models.learning_profile import ConceptMasteryRecord, SubtopicMasteryRecord
from app.models.student import StudentSettings, utc_now
from app.schemas.learning_event import LearningEventCreate
from app.schemas.prerequisite import (
    PrerequisiteReadinessItem,
    PrerequisiteStrength,
    ReadinessState,
    TopicReadinessResponse,
)
from app.schemas.tutor import (
    CrossLanguageSatisfiedPrerequisite,
    MissingPrerequisiteItem,
    PrerequisiteCheckResponse,
    PrerequisiteResolveAction,
    PrerequisiteResolveResponse,
    PrerequisiteTargetTopicInfo,
    PrerequisiteUpdatedMasteryItem,
)
from app.services.learning_event_service import record_learning_event
from app.services.topic_detection import ConversationClassificationContext, detect_topic_and_concepts


class TopicNotFoundError(LookupError):
    """Raised when a requested curriculum topic does not exist or is inactive."""


class PrerequisiteConversationNotFoundError(LookupError):
    """Raised when the referenced conversation does not exist or is not owned by student."""


_KNOWN_STATES = frozenset({"proficient", "mastered"})
_DEVELOPING_STATES = frozenset({"novice", "developing"})
_STATE_RANK: dict[str, int] = {
    "unknown": 0,
    "insufficient_evidence": 1,
    "novice": 2,
    "developing": 3,
    "proficient": 4,
    "mastered": 5,
}


def _best_state(states: list[str]) -> str | None:
    if not states:
        return None
    return max(states, key=lambda s: _STATE_RANK.get(s, -1))


def resolve_topic_readiness(
    db: Session,
    *,
    student_id: str,
    topic_slug: str,
) -> TopicReadinessResponse:
    """Resolve 4-state prerequisite readiness from authoritative persisted evidence only."""
    target = db.execute(
        select(Topic).where(Topic.slug == topic_slug, Topic.is_active.is_(True))
    ).scalar_one_or_none()
    if target is None:
        raise TopicNotFoundError(f"Active topic '{topic_slug}' not found.")

    lang_by_id = {
        row.id: row.slug
        for row in db.execute(select(ProgrammingLanguage).where(ProgrammingLanguage.is_active.is_(True))).scalars()
    }
    target_lang = lang_by_id.get(target.language_id) if target.language_id else None

    # Cycle-safe BFS across TopicPrerequisite graph
    visited: set[str] = {target.id}
    queue: deque[tuple[Topic, int, str | None]] = deque([(target, 0, None)])
    discovered: list[tuple[Topic, PrerequisiteStrength, int, str | None]] = []

    while queue:
        current, depth, _via = queue.popleft()
        edges = list(
            db.execute(
                select(TopicPrerequisite, Topic)
                .join(Topic, Topic.id == TopicPrerequisite.prerequisite_topic_id)
                .where(
                    TopicPrerequisite.topic_id == current.id,
                    Topic.is_active.is_(True),
                )
                .order_by(Topic.sort_order, Topic.slug)
            ).all()
        )
        for edge, prereq_topic in edges:
            if prereq_topic.id in visited:
                continue
            visited.add(prereq_topic.id)
            strength: PrerequisiteStrength = (
                "recommended" if edge.strength == "recommended" else "mandatory"
            )
            next_depth = depth + 1
            via_slug = None if next_depth == 1 else current.slug
            discovered.append((prereq_topic, strength, next_depth, via_slug))
            queue.append((prereq_topic, next_depth, prereq_topic.slug))

    if not discovered:
        return TopicReadinessResponse(
            topic_slug=target.slug,
            topic_title=target.title,
            language_slug=target_lang,
            overall_readiness="known",
            has_blockers=False,
            blocker_count=0,
            prerequisites=[],
            summary_message=f"No prerequisites are required for {target.title}.",
        )

    prereq_ids = [p.id for p, _, _, _ in discovered]
    completed_ids = set(
        db.execute(
            select(TopicCompletion.topic_id).where(
                TopicCompletion.student_id == student_id,
                TopicCompletion.topic_id.in_(prereq_ids),
            )
        ).scalars()
    )

    topic_concepts_rows = list(
        db.execute(
            select(TopicConcept.topic_id, Concept)
            .join(Concept, Concept.id == TopicConcept.concept_id)
            .where(
                TopicConcept.topic_id.in_(prereq_ids),
                Concept.is_active.is_(True),
            )
            .order_by(Concept.slug)
        ).all()
    )
    concepts_by_topic: dict[str, list[Concept]] = {}
    all_concept_ids: set[str] = set()
    for tid, concept in topic_concepts_rows:
        concepts_by_topic.setdefault(tid, []).append(concept)
        all_concept_ids.add(concept.id)

    # Load mastery records strictly for this student & mapped canonical concepts
    mastery_by_key: dict[tuple[str, str | None], ConceptMasteryRecord] = {}
    if all_concept_ids:
        for rec in db.execute(
            select(ConceptMasteryRecord).where(
                ConceptMasteryRecord.student_id == student_id,
                ConceptMasteryRecord.concept_id.in_(all_concept_ids),
            )
        ).scalars():
            mastery_by_key[(rec.concept_id, rec.language_slug)] = rec

    event_counts_by_topic = dict(
        db.execute(
            select(LearningEvent.topic_id, func.count(LearningEvent.id))
            .where(
                LearningEvent.student_id == student_id,
                LearningEvent.topic_id.in_(prereq_ids),
            )
            .group_by(LearningEvent.topic_id)
        ).all()
    )

    items: list[PrerequisiteReadinessItem] = []
    for prereq, strength, depth, via_slug in discovered:
        prereq_lang = lang_by_id.get(prereq.language_id) if prereq.language_id else None
        mapped_concepts = concepts_by_topic.get(prereq.id, [])
        concept_slugs = [c.slug for c in mapped_concepts]
        is_completed = prereq.id in completed_ids
        topic_event_count = int(event_counts_by_topic.get(prereq.id, 0))

        # Conceptual (language-neutral) vs language-specific mastery — never cross-language!
        theoretical_states: list[str] = []
        practical_states: list[str] = []
        scoped_evidence_total = topic_event_count

        for concept in mapped_concepts:
            neutral_rec = mastery_by_key.get((concept.id, None))
            if neutral_rec is not None:
                theoretical_states.append(neutral_rec.mastery_state)
                scoped_evidence_total += int(neutral_rec.evidence_count)

            if prereq_lang is not None:
                lang_rec = mastery_by_key.get((concept.id, prereq_lang))
                if lang_rec is not None:
                    practical_states.append(lang_rec.mastery_state)
                    scoped_evidence_total += int(lang_rec.evidence_count)

        relevant_states = practical_states if prereq_lang is not None else theoretical_states
        theoretical_summary = _best_state(theoretical_states)
        practical_summary = _best_state(practical_states) if prereq_lang is not None else None

        if is_completed or (
            mapped_concepts
            and len(relevant_states) == len(mapped_concepts)
            and all(s in _KNOWN_STATES for s in relevant_states)
        ):
            readiness_state: ReadinessState = "known"
            explanation = (
                f"{prereq.title} is completed."
                if is_completed
                else f"Proficient/mastered evidence recorded for {prereq.title}."
            )
        elif any(s in _DEVELOPING_STATES for s in relevant_states) or (
            prereq_lang is not None and any(s in _DEVELOPING_STATES for s in theoretical_states)
        ):
            readiness_state = "developing"
            explanation = (
                f"Early or developing progress in {prereq.title}; reviewing or practicing it will strengthen readiness."
            )
        elif scoped_evidence_total > 0 or any(
            s == "insufficient_evidence" for s in (relevant_states + theoretical_states)
        ):
            readiness_state = "insufficient_evidence"
            explanation = (
                f"Limited evidence for {prereq.title} — not enough attempts yet to confirm readiness "
                "(missing evidence does not mean lack of understanding)."
            )
        else:
            readiness_state = "unknown"
            explanation = (
                f"No learning evidence recorded yet for {prereq.title}."
            )

        is_blocker = strength == "mandatory" and readiness_state != "known"
        items.append(
            PrerequisiteReadinessItem(
                topic_id=prereq.id,
                topic_slug=prereq.slug,
                topic_title=prereq.title,
                language_slug=prereq_lang,
                strength=strength,
                depth=depth,
                via_topic_slug=via_slug,
                readiness_state=readiness_state,
                is_blocker=is_blocker,
                concept_slugs=concept_slugs,
                completed=is_completed,
                evidence_count=scoped_evidence_total,
                theoretical_mastery_state=theoretical_summary,
                practical_language_mastery_state=practical_summary,
                explanation=explanation,
            )
        )

    blocker_items = [it for it in items if it.is_blocker]
    unmet_items = [it for it in items if it.readiness_state != "known"]

    if not unmet_items:
        overall: ReadinessState = "known"
        summary_message = f"All prerequisites for {target.title} are satisfied."
    else:
        prioritized = blocker_items or unmet_items
        states = {it.readiness_state for it in prioritized}
        if "developing" in states:
            overall = "developing"
        elif "insufficient_evidence" in states:
            overall = "insufficient_evidence"
        else:
            overall = "unknown"

        if blocker_items:
            names = ", ".join(it.topic_title for it in blocker_items[:3])
            summary_message = (
                f"{len(blocker_items)} mandatory prerequisite(s) need attention before {target.title}: {names}."
            )
        else:
            summary_message = (
                f"{len(unmet_items)} recommended prerequisite(s) have limited or no evidence yet for {target.title}."
            )

    return TopicReadinessResponse(
        topic_slug=target.slug,
        topic_title=target.title,
        language_slug=target_lang,
        overall_readiness=overall,
        has_blockers=len(blocker_items) > 0,
        blocker_count=len(blocker_items),
        prerequisites=items,
        summary_message=summary_message,
    )


def _parse_resolved_prereqs(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        loaded = json.loads(raw)
        if isinstance(loaded, list):
            return [str(x) for x in loaded if isinstance(x, str)]
    except Exception:
        pass
    return []


def _compute_topic_mastery_percent(
    db: Session,
    *,
    student_id: str,
    topic_id: str,
) -> float:
    sub_ids = list(
        db.execute(
            select(Subtopic.id).where(Subtopic.topic_id == topic_id, Subtopic.is_active.is_(True))
        ).scalars()
    )
    if not sub_ids:
        return 0.0
    recs = {
        r.subtopic_id: float(r.total_percent)
        for r in db.execute(
            select(SubtopicMasteryRecord).where(
                SubtopicMasteryRecord.student_id == student_id,
                SubtopicMasteryRecord.subtopic_id.in_(sub_ids),
            )
        ).scalars()
    }
    return round(sum(recs.get(sid, 0.0) for sid in sub_ids) / len(sub_ids), 1)


def _classify_prerequisites_for_student(
    db: Session,
    *,
    student_id: str,
    prereq_topics: list[Topic],
    lang_by_id: dict[str, str],
    target_lang: str | None,
) -> tuple[list[MissingPrerequisiteItem], list[CrossLanguageSatisfiedPrerequisite]]:
    if not prereq_topics:
        return [], []

    prereq_ids = [p.id for p in prereq_topics]
    prereq_subs = list(
        db.execute(
            select(Subtopic).where(Subtopic.topic_id.in_(prereq_ids), Subtopic.is_active.is_(True))
        ).scalars()
    )
    subs_by_topic: dict[str, list[Subtopic]] = {}
    concepts_by_prereq: dict[str, set[str]] = {pid: set() for pid in prereq_ids}
    for s in prereq_subs:
        subs_by_topic.setdefault(s.topic_id, []).append(s)
        if s.concept_id:
            concepts_by_prereq.setdefault(s.topic_id, set()).add(s.concept_id)

    for tid, cid in db.execute(
        select(TopicConcept.topic_id, TopicConcept.concept_id).where(TopicConcept.topic_id.in_(prereq_ids))
    ).all():
        concepts_by_prereq.setdefault(tid, set()).add(cid)

    all_sub_mastery = list(
        db.execute(
            select(SubtopicMasteryRecord, Subtopic)
            .join(Subtopic, Subtopic.id == SubtopicMasteryRecord.subtopic_id)
            .where(SubtopicMasteryRecord.student_id == student_id, Subtopic.is_active.is_(True))
        ).all()
    )
    sub_pct_by_id = {rec.subtopic_id: float(rec.total_percent) for rec, _ in all_sub_mastery}

    all_student_sub_topic_ids = {sub.topic_id for _, sub in all_sub_mastery}
    other_topic_concepts: dict[str, set[str]] = {}
    if all_student_sub_topic_ids:
        for tid, cid in db.execute(
            select(TopicConcept.topic_id, TopicConcept.concept_id).where(
                TopicConcept.topic_id.in_(list(all_student_sub_topic_ids))
            )
        ).all():
            other_topic_concepts.setdefault(tid, set()).add(cid)

    all_concept_ids = {cid for cids in concepts_by_prereq.values() for cid in cids}
    concept_mastery_rows = (
        list(
            db.execute(
                select(ConceptMasteryRecord).where(
                    ConceptMasteryRecord.student_id == student_id,
                    ConceptMasteryRecord.concept_id.in_(list(all_concept_ids)),
                )
            ).scalars()
        )
        if all_concept_ids
        else []
    )

    missing_items: list[MissingPrerequisiteItem] = []
    cross_lang_items: list[CrossLanguageSatisfiedPrerequisite] = []

    for prereq in prereq_topics:
        prereq_lang = lang_by_id.get(prereq.language_id) if prereq.language_id else target_lang
        t_subs = subs_by_topic.get(prereq.id, [])
        topic_pct = (
            round(sum(sub_pct_by_id.get(s.id, 0.0) for s in t_subs) / len(t_subs), 1)
            if t_subs
            else 0.0
        )
        if topic_pct >= 15.0:
            continue

        # Check cross-language transfer (>= 45% on a shared Concept in another language)
        shared_cids = concepts_by_prereq.get(prereq.id, set())
        best_other_lang: str | None = None
        best_other_pct = 0.0

        if shared_cids:
            pcts_by_lang_concept: dict[tuple[str, str], list[float]] = {}
            for rec, sub in all_sub_mastery:
                if rec.language_slug not in ("python", "cpp", "java"):
                    continue
                if prereq_lang and rec.language_slug == prereq_lang:
                    continue
                matched_cids: set[str] = set()
                if sub.concept_id and sub.concept_id in shared_cids:
                    matched_cids.add(sub.concept_id)
                matched_cids.update(other_topic_concepts.get(sub.topic_id, set()) & shared_cids)
                for cid in matched_cids:
                    pcts_by_lang_concept.setdefault((rec.language_slug, cid), []).append(float(rec.total_percent))

            for (other_lang, _cid), vals in pcts_by_lang_concept.items():
                avg_val = sum(vals) / len(vals)
                if avg_val > best_other_pct:
                    best_other_pct = avg_val
                    best_other_lang = other_lang

            for cmr in concept_mastery_rows:
                if cmr.concept_id not in shared_cids:
                    continue
                if cmr.language_slug not in ("python", "cpp", "java"):
                    continue
                if prereq_lang and cmr.language_slug == prereq_lang:
                    continue
                if cmr.evidence_count > 0:
                    cmr_pct = float(cmr.mastery_score) * 100.0
                    if cmr_pct > best_other_pct:
                        best_other_pct = cmr_pct
                        best_other_lang = cmr.language_slug

        if best_other_lang is not None and best_other_pct >= 45.0:
            cross_lang_items.append(
                CrossLanguageSatisfiedPrerequisite(
                    slug=prereq.slug,
                    title=prereq.title,
                    source_language=best_other_lang,
                    source_percent=round(best_other_pct, 1),
                )
            )
        else:
            missing_items.append(
                MissingPrerequisiteItem(
                    slug=prereq.slug,
                    title=prereq.title,
                    mastery_percent=topic_pct,
                    required_type="mandatory",
                )
            )

    return missing_items, cross_lang_items


def check_tutor_prerequisites(
    db: Session,
    *,
    student_id: str,
    message: str,
    language_slug: str | None = None,
    conversation_id: str | None = None,
) -> PrerequisiteCheckResponse:
    """Fast deterministic check (<20ms, zero LLM calls) for unmet mandatory prerequisites."""
    conv: TopicConversation | None = None
    effective_lang = language_slug
    conv_ctx: ConversationClassificationContext | None = None
    if conversation_id is not None:
        conv = db.execute(
            select(TopicConversation).where(
                TopicConversation.id == conversation_id,
                TopicConversation.student_id == student_id,
            )
        ).scalar_one_or_none()
        if conv is None:
            raise PrerequisiteConversationNotFoundError("Conversation not found.")
        if conv.pdf_document_id is not None:
            return PrerequisiteCheckResponse(should_prompt=False)
        if effective_lang is None and conv.language_slug in ("python", "cpp", "java"):
            effective_lang = conv.language_slug
        conv_ctx = ConversationClassificationContext(
            language_slug=conv.language_slug,
            topic_id=conv.topic_id,
            subtopic_id=conv.subtopic_id,
        )

    preferred_lang = db.execute(
        select(StudentSettings.preferred_language).where(StudentSettings.student_id == student_id)
    ).scalar_one_or_none()

    try:
        detection = detect_topic_and_concepts(
            db,
            query=message,
            language_slug=effective_lang,
            preferred_language=preferred_lang if preferred_lang in ("python", "cpp", "java") else None,
            conversation_context=conv_ctx,
            use_ai=False,
        )
    except ValueError:
        return PrerequisiteCheckResponse(should_prompt=False)

    if detection.matched_topic_id is None:
        return PrerequisiteCheckResponse(should_prompt=False)

    target_topic = db.execute(
        select(Topic).where(Topic.id == detection.matched_topic_id, Topic.is_active.is_(True))
    ).scalar_one_or_none()
    if target_topic is None:
        return PrerequisiteCheckResponse(should_prompt=False)

    lang_by_id = {
        row.id: row.slug
        for row in db.execute(select(ProgrammingLanguage).where(ProgrammingLanguage.is_active.is_(True))).scalars()
    }
    target_lang = lang_by_id.get(target_topic.language_id) if target_topic.language_id else effective_lang
    target_info = PrerequisiteTargetTopicInfo(
        slug=target_topic.slug,
        title=target_topic.title,
        language_slug=target_lang,
        stage=target_topic.stage,
    )

    if conv is not None and conv.topic_id == target_topic.id:
        return PrerequisiteCheckResponse(should_prompt=False, target_topic=target_info)

    resolved_slugs = set(_parse_resolved_prereqs(conv.resolved_prerequisites_json)) if conv is not None else set()

    prereq_topics = list(
        db.execute(
            select(Topic)
            .join(TopicPrerequisite, TopicPrerequisite.prerequisite_topic_id == Topic.id)
            .where(
                TopicPrerequisite.topic_id == target_topic.id,
                TopicPrerequisite.strength == "mandatory",
                Topic.is_active.is_(True),
            )
            .order_by(Topic.sort_order.asc(), Topic.slug.asc())
        ).scalars()
    )
    prereq_topics = [p for p in prereq_topics if p.slug not in resolved_slugs]
    if not prereq_topics:
        return PrerequisiteCheckResponse(should_prompt=False, target_topic=target_info)

    missing_items, cross_lang_items = _classify_prerequisites_for_student(
        db,
        student_id=student_id,
        prereq_topics=prereq_topics,
        lang_by_id=lang_by_id,
        target_lang=target_lang,
    )

    return PrerequisiteCheckResponse(
        should_prompt=len(missing_items) > 0,
        target_topic=target_info,
        missing_prerequisites=missing_items,
        satisfied_via_cross_language=cross_lang_items,
    )


def resolve_tutor_prerequisites(
    db: Session,
    *,
    student_id: str,
    conversation_id: str,
    target_topic_slug: str,
    prerequisite_topic_slugs: list[str],
    action: PrerequisiteResolveAction,
    original_message: str | None = None,
) -> PrerequisiteResolveResponse:
    """Persist resolved prerequisite choices, optionally grant 15% theory credit, and build AI instruction."""
    conv = db.execute(
        select(TopicConversation).where(
            TopicConversation.id == conversation_id,
            TopicConversation.student_id == student_id,
        )
    ).scalar_one_or_none()
    if conv is None:
        raise PrerequisiteConversationNotFoundError("Conversation not found.")

    target_topic = db.execute(
        select(Topic).where(Topic.slug == target_topic_slug, Topic.is_active.is_(True))
    ).scalar_one_or_none()
    if target_topic is None:
        raise TopicNotFoundError(f"Active topic '{target_topic_slug}' not found.")

    cleaned_slugs: list[str] = []
    seen_req: set[str] = set()
    for raw in prerequisite_topic_slugs:
        s = raw.strip()
        if s and s not in seen_req:
            seen_req.add(s)
            cleaned_slugs.append(s)

    prereq_topics: list[Topic] = []
    if cleaned_slugs:
        found_map = {
            t.slug: t
            for t in db.execute(
                select(Topic).where(Topic.slug.in_(cleaned_slugs), Topic.is_active.is_(True))
            ).scalars()
        }
        missing = [s for s in cleaned_slugs if s not in found_map]
        if missing:
            raise TopicNotFoundError(f"Active prerequisite topic(s) not found: {', '.join(missing)}")
        prereq_topics = [found_map[s] for s in cleaned_slugs]

    lang_by_id = {
        row.id: row.slug
        for row in db.execute(select(ProgrammingLanguage).where(ProgrammingLanguage.is_active.is_(True))).scalars()
    }
    target_lang = lang_by_id.get(target_topic.language_id) if target_topic.language_id else conv.language_slug
    unstudied_missing, _ = _classify_prerequisites_for_student(
        db,
        student_id=student_id,
        prereq_topics=prereq_topics,
        lang_by_id=lang_by_id,
        target_lang=target_lang,
    )
    unstudied_titles = [m.title for m in unstudied_missing]

    existing_resolved = _parse_resolved_prereqs(conv.resolved_prerequisites_json)
    merged_resolved = list(existing_resolved)
    for s in cleaned_slugs:
        if s not in merged_resolved:
            merged_resolved.append(s)

    with transaction_scope(db):
        conv.resolved_prerequisites_json = json.dumps(merged_resolved)
        conv.updated_at = utc_now()
        db.flush()

    updated_mastery: list[PrerequisiteUpdatedMasteryItem] = []
    prompt_instruction: str | None = None
    rewritten_prompt: str | None = None
    cleaned_original = (original_message or "").strip()

    if action == "already_know" and prereq_topics:
        conv_created_utc = (
            conv.created_at.replace(tzinfo=timezone.utc)
            if conv.created_at.tzinfo is None
            else conv.created_at
        )
        for prereq in prereq_topics:
            already_declared = db.execute(
                select(LearningEvent.id).where(
                    LearningEvent.student_id == student_id,
                    LearningEvent.event_type == "curriculum.prerequisite.self_declared",
                    LearningEvent.topic_id == prereq.id,
                ).limit(1)
            ).scalar_one_or_none()
            if already_declared is None:
                p_lang = lang_by_id.get(prereq.language_id) if prereq.language_id else None
                record_learning_event(
                    db,
                    LearningEventCreate(
                        event_type="curriculum.prerequisite.self_declared",
                        idempotency_key=f"prereq-self-declared:{conv.id}:{prereq.id}",
                        occurred_at=conv_created_utc,
                        source_module="tutor",
                        evidence_origin="direct_attempt",
                        topic_id=prereq.id,
                        language_slug=p_lang if p_lang in ("python", "cpp", "java") else None,
                        session_id=conv.id,
                        outcome_status="self_declared",
                        details={
                            "action": "already_know",
                            "target_topic_slug": target_topic.slug,
                            "prerequisite_topic_slug": prereq.slug,
                        },
                    ),
                )
            pct = _compute_topic_mastery_percent(db, student_id=student_id, topic_id=prereq.id)
            updated_mastery.append(
                PrerequisiteUpdatedMasteryItem(
                    topic_slug=prereq.slug,
                    topic_title=prereq.title,
                    mastery_percent=pct,
                )
            )
    elif action == "teach_brief":
        unstudied_list = ", ".join(unstudied_titles)
        if unstudied_titles:
            if cleaned_original:
                rewritten_prompt = (
                    f"Before explaining {target_topic.title}, give me a brief crash refresher on the "
                    f"prerequisite topic(s) I haven't studied yet ({unstudied_list}), and then answer "
                    f"my question: {cleaned_original}"
                )
            else:
                rewritten_prompt = (
                    f"Before explaining {target_topic.title}, give me a brief crash refresher on the "
                    f"prerequisite topic(s) I haven't studied yet ({unstudied_list}), and then explain "
                    f"{target_topic.title}."
                )
            prompt_instruction = (
                f"Prerequisite Refresher Plan: Structure your reply into two clear Markdown sections: "
                f"'## 1. Quick Refresher: {unstudied_list}' (concise 1-2 minute crash refresher) followed by "
                f"'## 2. {target_topic.title}'."
            )[:600]
        else:
            rewritten_prompt = cleaned_original or f"Explain {target_topic.title} concisely."
            prompt_instruction = (
                f"Prerequisite Refresher Plan: Give a brief 1-sentence recap of prerequisites and "
                f"explain {target_topic.title} clearly."
            )[:600]
    elif action == "teach_detailed":
        lang_label = {"python": "Python", "cpp": "C++", "java": "Java"}.get(
            target_lang or "", "programming"
        )
        prereq_list = ", ".join(unstudied_titles) or (
            ", ".join(p.title for p in prereq_topics[:4]) or target_topic.title
        )
        rewritten_prompt = (
            f"Before moving on to {target_topic.title}, teach me the missing prerequisite topic(s) "
            f"in detail step-by-step with {lang_label} code examples: {prereq_list}."
        )
        prompt_instruction = (
            f"Prerequisite Teaching Plan: Teach each missing prerequisite ({prereq_list}) thoroughly "
            f"step-by-step using clear Markdown headings and {lang_label} code examples, and check "
            f"understanding before moving on to {target_topic.title}."
        )[:600]

    return PrerequisiteResolveResponse(
        conversation_id=conv.id,
        target_topic_slug=target_topic.slug,
        action=action,
        resolved_prerequisites=merged_resolved,
        updated_topic_mastery=updated_mastery,
        prompt_instruction=prompt_instruction,
        rewritten_prompt=rewritten_prompt,
        unstudied_prerequisites=unstudied_titles,
    )
