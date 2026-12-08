from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.curriculum import Concept, ProgrammingLanguage, Topic, TopicConcept
from app.models.learning_profile import ConceptMasteryRecord
from app.schemas.ai import LanguageSlug
from app.schemas.cross_language import (
    CrossLanguageTransferItem,
    CrossLanguageTransferResponse,
    LanguageMasterySummary,
    MappingStatus,
)
from app.services.cross_language_service import _CURATED_FALLBACKS, ConceptNotFoundError

_TRANSFER_QUALIFYING_STATES = frozenset({"developing", "proficient", "mastered"})


def _to_mastery_summary(rec: ConceptMasteryRecord | None) -> LanguageMasterySummary:
    if rec is None:
        return LanguageMasterySummary(
            mastery_state="insufficient_evidence",
            mastery_score=0.0,
            evidence_count=0,
        )
    return LanguageMasterySummary(
        mastery_state=rec.mastery_state,
        mastery_score=round(float(rec.mastery_score), 4),
        evidence_count=int(rec.evidence_count),
    )


def _curated_differences(concept_slug: str, source_lang: LanguageSlug, target_lang: LanguageSlug) -> list[str]:
    entry = _CURATED_FALLBACKS.get(concept_slug)
    if not entry:
        return []
    diffs: list[str] = []
    for item in (entry.get("syntax_differences") or [])[:2] + (entry.get("semantic_differences") or [])[:2]:
        aspect = item.get("aspect", "")
        src_val = item.get(source_lang, "")
        tgt_val = item.get(target_lang, "")
        if aspect and src_val and tgt_val:
            diffs.append(f"{aspect}: {source_lang.upper()} ({src_val}) vs. {target_lang.upper()} ({tgt_val})")
    return diffs


def resolve_cross_language_transfer(
    db: Session,
    *,
    student_id: str,
    target_language: LanguageSlug,
    topic_slug: str | None = None,
    concept_slug: str | None = None,
) -> CrossLanguageTransferResponse:
    """Resolve read-only cross-language transfer insights from active mappings and separated mastery."""
    source_language: LanguageSlug = "python" if target_language in ("cpp", "java") else "cpp"

    concepts: list[Concept] = []
    if topic_slug is not None:
        topic = db.execute(
            select(Topic).where(Topic.slug == topic_slug, Topic.is_active.is_(True))
        ).scalar_one_or_none()
        if topic is None:
            raise ConceptNotFoundError(f"Active topic '{topic_slug}' not found.")
        concepts = list(
            db.execute(
                select(Concept)
                .join(TopicConcept, TopicConcept.concept_id == Concept.id)
                .where(TopicConcept.topic_id == topic.id, Concept.is_active.is_(True))
                .order_by(Concept.slug)
            ).scalars()
        )
    elif concept_slug is not None:
        concept = db.execute(
            select(Concept).where(Concept.slug == concept_slug, Concept.is_active.is_(True))
        ).scalar_one_or_none()
        if concept is None:
            raise ConceptNotFoundError(f"Active concept '{concept_slug}' not found.")
        concepts = [concept]

    if not concepts:
        return CrossLanguageTransferResponse(
            source_language=source_language,
            target_language=target_language,
            topic_slug=topic_slug,
            items=[],
        )

    lang_by_id = {
        row.id: row.slug
        for row in db.execute(select(ProgrammingLanguage).where(ProgrammingLanguage.is_active.is_(True))).scalars()
    }

    concept_ids = [c.id for c in concepts]
    mapping_rows = list(
        db.execute(
            select(TopicConcept.concept_id, Topic)
            .join(Topic, Topic.id == TopicConcept.topic_id)
            .where(
                TopicConcept.concept_id.in_(concept_ids),
                Topic.is_active.is_(True),
            )
            .order_by(Topic.sort_order, Topic.slug)
        ).all()
    )
    topics_by_concept_lang: dict[tuple[str, str], Topic] = {}
    for cid, topic in mapping_rows:
        t_lang = lang_by_id.get(topic.language_id) if topic.language_id else None
        if t_lang in ("python", "cpp", "java") and (cid, t_lang) not in topics_by_concept_lang:
            topics_by_concept_lang[(cid, t_lang)] = topic

    mastery_by_key: dict[tuple[str, str | None], ConceptMasteryRecord] = {}
    for rec in db.execute(
        select(ConceptMasteryRecord).where(
            ConceptMasteryRecord.student_id == student_id,
            ConceptMasteryRecord.concept_id.in_(concept_ids),
        )
    ).scalars():
        mastery_by_key[(rec.concept_id, rec.language_slug)] = rec

    items: list[CrossLanguageTransferItem] = []
    for concept in concepts:
        src_topic = topics_by_concept_lang.get((concept.id, source_language))
        tgt_topic = topics_by_concept_lang.get((concept.id, target_language))

        if src_topic is not None and tgt_topic is not None:
            mapping_status: MappingStatus = "complete"
        elif src_topic is not None or tgt_topic is not None:
            mapping_status = "partial"
        else:
            mapping_status = "unmapped"

        conceptual_summary = _to_mastery_summary(mastery_by_key.get((concept.id, None)))
        src_summary = _to_mastery_summary(mastery_by_key.get((concept.id, source_language)))
        tgt_summary = _to_mastery_summary(mastery_by_key.get((concept.id, target_language)))

        has_prior_understanding = (
            src_summary.mastery_state in _TRANSFER_QUALIFYING_STATES
            or conceptual_summary.mastery_state in _TRANSFER_QUALIFYING_STATES
        )
        transfer_eligible = mapping_status == "complete" and has_prior_understanding

        if mapping_status != "complete":
            already_understood = (
                f"No complete active {source_language.upper()} ↔ {target_language.upper()} mapping exists for {concept.title}."
            )
            practice_focus = (
                f"Cross-language transfer is not inferred without an approved mapping; study {target_language.upper()} directly."
            )
        elif transfer_eligible:
            already_understood = (
                f"You already have {src_summary.mastery_state} familiarity in {source_language.upper()} "
                f"(conceptual: {conceptual_summary.mastery_state}) for {concept.title}."
            )
            practice_focus = (
                f"Your {target_language.upper()} practical mastery is currently {tgt_summary.mastery_state} "
                f"({tgt_summary.evidence_count} evidence); practice {target_language.upper()} syntax and pitfalls directly."
            )
        else:
            already_understood = (
                f"Prior {source_language.upper()} and conceptual mastery for {concept.title} are not yet established "
                f"({src_summary.mastery_state} / {conceptual_summary.mastery_state})."
            )
            practice_focus = (
                f"Build foundational understanding and practice {target_language.upper()} directly."
            )

        items.append(
            CrossLanguageTransferItem(
                concept_slug=concept.slug,
                concept_title=concept.title,
                mapping_status=mapping_status,
                transfer_eligible=transfer_eligible,
                source_language=source_language,
                target_language=target_language,
                source_topic_slug=src_topic.slug if src_topic else None,
                target_topic_slug=tgt_topic.slug if tgt_topic else None,
                conceptual_mastery=conceptual_summary,
                source_language_mastery=src_summary,
                target_language_mastery=tgt_summary,
                already_understood_summary=already_understood,
                target_practice_focus=practice_focus,
                key_differences=_curated_differences(concept.slug, source_language, target_language),
            )
        )

    return CrossLanguageTransferResponse(
        source_language=source_language,
        target_language=target_language,
        topic_slug=topic_slug,
        items=items,
    )
