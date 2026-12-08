from __future__ import annotations

from collections import deque
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.curriculum import (
    Concept,
    ProgrammingLanguage,
    Topic,
    TopicCompletion,
    TopicConcept,
    TopicPrerequisite,
)
from app.models.learning_event import LearningEvent
from app.models.learning_profile import ConceptMasteryRecord
from app.schemas.prerequisite import (
    PrerequisiteReadinessItem,
    PrerequisiteStrength,
    ReadinessState,
    TopicReadinessResponse,
)


class TopicNotFoundError(LookupError):
    """Raised when a requested curriculum topic does not exist or is inactive."""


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
