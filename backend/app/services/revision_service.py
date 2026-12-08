from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import re
import time
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.curriculum import (
    Concept,
    ContentItem,
    ContentVersion,
    LearningObjective,
    ProgrammingLanguage,
    Subject,
    Subtopic,
    Topic,
    TopicConcept,
    TopicPrerequisite,
)
from app.models.learning_event import LearningEvent
from app.models.learning_profile import ConceptMasteryRecord, RecurringMistakeRecord
from app.models.student import utc_now
from app.schemas.ai import LanguageSlug
from app.schemas.learning_event import LearningEventCreate
from app.schemas.revision import (
    RevisionAIOutput,
    RevisionAISummaryRequest,
    RevisionAISummaryResponse,
    RevisionActivityRequest,
    RevisionActivityResponse,
    RevisionCanonicalItem,
    RevisionCanonicalSections,
    RevisionCatalogFilter,
    RevisionCatalogItem,
    RevisionCatalogResponse,
    RevisionFallbackReason,
    RevisionHistorySummary,
    RevisionMasterySlot,
    RevisionNavLink,
    RevisionNavigation,
    RevisionPersonalizationContext,
    RevisionRecurringMistake,
    RevisionSectionKey,
    RevisionSheetResponse,
    RevisionTargetMeta,
    RevisionTargetType,
)
from app.services.ai_admission import AIAdmissionBusyError, ai_admission
from app.services.ai_diagnostics import log_ai_event
from app.services.ai_response_parser import build_trusted_provenance
from app.services.learning_event_service import record_learning_event
from app.services.llm_provider import (
    LLMProvider,
    LLMProviderError,
    LLMRequest,
    LLMTimeoutError,
    OllamaProvider,
)
from app.services.prompt_templates import prompt_registry

STALE_CONCEPT_DAYS = 14
SUPPORTED_LANGUAGES: tuple[LanguageSlug, ...] = ("python", "cpp", "java")
_FENCE_RE = re.compile(r"^```(?:json)?\s*\n([\s\S]*?)\n```$", re.IGNORECASE)
_SECTION_BY_CONTENT_TYPE: dict[str, RevisionSectionKey] = {
    "revision_asset": "recap",
    "lecture_section": "recap",
    "syntax_reference": "syntax",
    "code_demonstration": "examples",
    "common_mistake": "common_mistakes",
}


class RevisionTargetNotFoundError(LookupError):
    """Raised when a requested revision topic or concept does not exist or is inactive."""


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _as_supported_lang(slug: str | None) -> LanguageSlug | None:
    if slug in SUPPORTED_LANGUAGES:
        return slug  # type: ignore[return-value]
    return None


def _empty_mastery_slot(scope: str) -> RevisionMasterySlot:
    lang: LanguageSlug | None = None if scope == "conceptual" else scope  # type: ignore[assignment]
    return RevisionMasterySlot(
        scope=scope,  # type: ignore[arg-type]
        language_slug=lang,
        mastery_state="insufficient_evidence",
        mastery_score=None,
        confidence_score=None,
        evidence_count=0,
        updated_at=None,
    )


def _mastery_slot_from_records(
    records: list[ConceptMasteryRecord],
    scope: str,
) -> RevisionMasterySlot:
    lang: LanguageSlug | None = None if scope == "conceptual" else scope  # type: ignore[assignment]
    matching = [r for r in records if r.language_slug == lang]
    if not matching:
        return _empty_mastery_slot(scope)
    # Pick the lowest mastery score (most in need of revision) if multiple concepts are linked to a topic.
    matching.sort(key=lambda r: (r.mastery_score, r.evidence_count, r.concept_id))
    chosen = matching[0]
    return RevisionMasterySlot(
        scope=scope,  # type: ignore[arg-type]
        language_slug=lang,
        mastery_state=chosen.mastery_state,
        mastery_score=chosen.mastery_score,
        confidence_score=chosen.confidence_score,
        evidence_count=chosen.evidence_count,
        updated_at=chosen.updated_at,
    )


def _load_personalization_for_concepts(
    db: Session,
    student_id: str,
    concept_ids: list[str],
) -> RevisionPersonalizationContext:
    if not concept_ids:
        return RevisionPersonalizationContext(
            conceptual_mastery=_empty_mastery_slot("conceptual"),
            python_mastery=_empty_mastery_slot("python"),
            cpp_mastery=_empty_mastery_slot("cpp"),
            java_mastery=_empty_mastery_slot("java"),
        )

    mastery_rows = list(
        db.execute(
            select(ConceptMasteryRecord).where(
                ConceptMasteryRecord.student_id == student_id,
                ConceptMasteryRecord.concept_id.in_(concept_ids),
            )
        ).scalars().all()
    )
    mistake_rows = list(
        db.execute(
            select(RecurringMistakeRecord)
            .where(
                RecurringMistakeRecord.student_id == student_id,
                RecurringMistakeRecord.concept_id.in_(concept_ids),
                RecurringMistakeRecord.resolved_at.is_(None),
            )
            .order_by(RecurringMistakeRecord.occurrence_count.desc(), RecurringMistakeRecord.last_seen_at.desc())
        ).scalars().all()
    )

    m_conceptual: list[RevisionRecurringMistake] = []
    m_python: list[RevisionRecurringMistake] = []
    m_cpp: list[RevisionRecurringMistake] = []
    m_java: list[RevisionRecurringMistake] = []
    for row in mistake_rows:
        item = RevisionRecurringMistake(
            mistake_key=row.mistake_key,
            description=row.description,
            language_slug=_as_supported_lang(row.language_slug),
            occurrence_count=row.occurrence_count,
            last_seen_at=row.last_seen_at,
        )
        if row.language_slug == "python":
            m_python.append(item)
        elif row.language_slug == "cpp":
            m_cpp.append(item)
        elif row.language_slug == "java":
            m_java.append(item)
        else:
            m_conceptual.append(item)

    return RevisionPersonalizationContext(
        conceptual_mastery=_mastery_slot_from_records(mastery_rows, "conceptual"),
        python_mastery=_mastery_slot_from_records(mastery_rows, "python"),
        cpp_mastery=_mastery_slot_from_records(mastery_rows, "cpp"),
        java_mastery=_mastery_slot_from_records(mastery_rows, "java"),
        recurring_mistakes_conceptual=m_conceptual,
        recurring_mistakes_python=m_python,
        recurring_mistakes_cpp=m_cpp,
        recurring_mistakes_java=m_java,
    )


def _compute_priority(
    personalization: RevisionPersonalizationContext,
    last_revised_at: datetime | None,
    now: datetime,
) -> tuple[int, str | None]:
    has_mistakes = bool(
        personalization.recurring_mistakes_conceptual
        or personalization.recurring_mistakes_python
        or personalization.recurring_mistakes_cpp
    )
    if has_mistakes:
        return 300, "Unresolved recurring mistakes recorded for this area."

    slots = (
        personalization.conceptual_mastery,
        personalization.python_mastery,
        personalization.cpp_mastery,
    )
    if any(s.mastery_state in {"novice", "developing"} for s in slots):
        return 200, "Developing or novice mastery — recommended for reinforcement."

    stale_cutoff = now - timedelta(days=STALE_CONCEPT_DAYS)
    for s in slots:
        if s.updated_at is not None and _ensure_utc(s.updated_at) < stale_cutoff:
            if last_revised_at is None or _ensure_utc(last_revised_at) < _ensure_utc(s.updated_at):
                return 100, "Not reviewed recently — refresh to retain mastery."

    return 0, None


def _load_published_canonical_sections(
    db: Session,
    *,
    topic_ids: list[str],
    concept_ids: list[str],
    lang_by_id: dict[str, str],
) -> RevisionCanonicalSections:
    items_by_id: dict[str, tuple[ContentItem, ContentVersion]] = {}

    if topic_ids:
        topic_rows = db.execute(
            select(ContentItem, ContentVersion)
            .join(ContentVersion, ContentItem.current_published_version_id == ContentVersion.id)
            .where(
                ContentItem.topic_id.in_(topic_ids),
                ContentItem.content_role == "canonical",
                ContentItem.is_active.is_(True),
                ContentVersion.status == "published",
            )
            .order_by(ContentItem.sort_order.asc(), ContentItem.slug.asc())
        ).all()
        for ci, cv in topic_rows:
            items_by_id[ci.id] = (ci, cv)

    if concept_ids:
        concept_rows = db.execute(
            select(ContentItem, ContentVersion)
            .join(ContentVersion, ContentItem.current_published_version_id == ContentVersion.id)
            .where(
                ContentItem.concept_id.in_(concept_ids),
                ContentItem.content_role == "canonical",
                ContentItem.is_active.is_(True),
                ContentVersion.status == "published",
            )
            .order_by(ContentItem.sort_order.asc(), ContentItem.slug.asc())
        ).all()
        for ci, cv in concept_rows:
            items_by_id.setdefault(ci.id, (ci, cv))

    recap: list[RevisionCanonicalItem] = []
    syntax: list[RevisionCanonicalItem] = []
    examples: list[RevisionCanonicalItem] = []
    common_mistakes: list[RevisionCanonicalItem] = []

    for ci, cv in items_by_id.values():
        section = _SECTION_BY_CONTENT_TYPE.get(ci.content_type)
        if section is None:
            continue
        try:
            parsed_body = json.loads(cv.body_json)
            if not isinstance(parsed_body, dict):
                parsed_body = {"text": str(parsed_body)}
        except Exception:
            parsed_body = {}
        lang_slug = _as_supported_lang(lang_by_id.get(ci.language_id) if ci.language_id else None)
        entry = RevisionCanonicalItem(
            content_item_id=ci.id,
            content_version_id=cv.id,
            slug=ci.slug,
            content_type=ci.content_type,
            title=cv.title,
            language_slug=lang_slug,
            body=parsed_body,
        )
        if section == "recap":
            recap.append(entry)
        elif section == "syntax":
            syntax.append(entry)
        elif section == "examples":
            examples.append(entry)
        elif section == "common_mistakes":
            common_mistakes.append(entry)

    empty_sections: list[RevisionSectionKey] = []
    if not recap:
        empty_sections.append("recap")
    if not syntax:
        empty_sections.append("syntax")
    if not examples:
        empty_sections.append("examples")
    if not common_mistakes:
        empty_sections.append("common_mistakes")

    return RevisionCanonicalSections(
        recap=recap,
        syntax=syntax,
        examples=examples,
        common_mistakes=common_mistakes,
        empty_sections=empty_sections,
    )


def _load_history_for_target(
    db: Session,
    *,
    student_id: str,
    topic_id: str | None,
    concept_id: str | None,
) -> RevisionHistorySummary:
    rev_q = select(LearningEvent.occurred_at).where(
        LearningEvent.student_id == student_id,
        LearningEvent.event_type == "revision.activity.completed",
    )
    assess_q = select(LearningEvent.occurred_at).where(
        LearningEvent.student_id == student_id,
        LearningEvent.event_type != "revision.activity.completed",
        LearningEvent.event_type != "tutor.hint.requested",
    )
    if topic_id is not None:
        rev_q = rev_q.where(LearningEvent.topic_id == topic_id)
        assess_q = assess_q.where(LearningEvent.topic_id == topic_id)
    elif concept_id is not None:
        rev_q = rev_q.where(LearningEvent.concept_id == concept_id)
        assess_q = assess_q.where(LearningEvent.concept_id == concept_id)

    rev_times = list(db.execute(rev_q.order_by(LearningEvent.occurred_at.desc())).scalars().all())
    last_assessed = db.execute(assess_q.order_by(LearningEvent.occurred_at.desc()).limit(1)).scalar_one_or_none()
    return RevisionHistorySummary(
        last_revised_at=rev_times[0] if rev_times else None,
        revision_count=len(rev_times),
        last_assessed_at=last_assessed,
    )


def list_revision_catalog(
    db: Session,
    *,
    student_id: str,
    subject_slug: str | None = None,
    language_slug: str | None = None,
    target_type: RevisionTargetType | None = None,
    filter_mode: RevisionCatalogFilter = "all",
    q: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> RevisionCatalogResponse:
    now = _ensure_utc(utc_now())
    subjects = {
        s.id: s for s in db.execute(select(Subject).where(Subject.is_active.is_(True))).scalars().all()
    }
    langs = {
        l.id: l.slug
        for l in db.execute(select(ProgrammingLanguage).where(ProgrammingLanguage.is_active.is_(True))).scalars().all()
    }

    topic_concept_rows = db.execute(select(TopicConcept.topic_id, TopicConcept.concept_id)).all()
    concepts_by_topic: dict[str, list[str]] = {}
    for tid, cid in topic_concept_rows:
        concepts_by_topic.setdefault(tid, []).append(cid)

    # Pre-index latest revision event timestamps by topic_id and concept_id
    rev_events = db.execute(
        select(LearningEvent.topic_id, LearningEvent.concept_id, LearningEvent.occurred_at)
        .where(
            LearningEvent.student_id == student_id,
            LearningEvent.event_type == "revision.activity.completed",
        )
        .order_by(LearningEvent.occurred_at.desc())
    ).all()
    last_rev_by_topic: dict[str, datetime] = {}
    last_rev_by_concept: dict[str, datetime] = {}
    for tid, cid, occ in rev_events:
        if tid and tid not in last_rev_by_topic:
            last_rev_by_topic[tid] = occ
        if cid and cid not in last_rev_by_concept:
            last_rev_by_concept[cid] = occ

    query_lower = q.strip().lower() if q else None
    catalog: list[RevisionCatalogItem] = []

    if target_type in (None, "topic"):
        topics = list(
            db.execute(
                select(Topic)
                .where(Topic.is_active.is_(True))
                .order_by(Topic.sort_order.asc(), Topic.slug.asc())
            ).scalars().all()
        )
        for topic in topics:
            subj = subjects.get(topic.subject_id)
            t_lang = _as_supported_lang(langs.get(topic.language_id) if topic.language_id else None)
            if subject_slug and (subj is None or subj.slug != subject_slug):
                continue
            if language_slug == "conceptual" and t_lang is not None:
                continue
            if language_slug in SUPPORTED_LANGUAGES and t_lang != language_slug:
                continue
            if query_lower and query_lower not in topic.title.lower() and query_lower not in topic.description.lower() and query_lower not in topic.slug.lower():
                continue

            pers = _load_personalization_for_concepts(db, student_id, concepts_by_topic.get(topic.id, []))
            last_rev = last_rev_by_topic.get(topic.id)
            priority, reason = _compute_priority(pers, last_rev, now)
            catalog.append(
                RevisionCatalogItem(
                    target_type="topic",
                    target_id=topic.id,
                    slug=topic.slug,
                    title=topic.title,
                    description=topic.description,
                    subject_slug=subj.slug if subj else None,
                    subject_title=subj.title if subj else None,
                    language_slug=t_lang,
                    difficulty_level=topic.difficulty_level,
                    suggested_priority=priority,
                    suggestion_reason=reason,
                    last_revised_at=last_rev,
                    conceptual_mastery=pers.conceptual_mastery,
                    python_mastery=pers.python_mastery,
                    cpp_mastery=pers.cpp_mastery,
                )
            )

    if target_type in (None, "concept") and not subject_slug and language_slug not in SUPPORTED_LANGUAGES:
        concepts = list(
            db.execute(
                select(Concept).where(Concept.is_active.is_(True)).order_by(Concept.slug.asc())
            ).scalars().all()
        )
        for concept in concepts:
            if query_lower and query_lower not in concept.title.lower() and query_lower not in concept.description.lower() and query_lower not in concept.slug.lower():
                continue
            pers = _load_personalization_for_concepts(db, student_id, [concept.id])
            last_rev = last_rev_by_concept.get(concept.id)
            priority, reason = _compute_priority(pers, last_rev, now)
            catalog.append(
                RevisionCatalogItem(
                    target_type="concept",
                    target_id=concept.id,
                    slug=concept.slug,
                    title=concept.title,
                    description=concept.description,
                    subject_slug=None,
                    subject_title=None,
                    language_slug=None,
                    difficulty_level=None,
                    suggested_priority=priority,
                    suggestion_reason=reason,
                    last_revised_at=last_rev,
                    conceptual_mastery=pers.conceptual_mastery,
                    python_mastery=pers.python_mastery,
                    cpp_mastery=pers.cpp_mastery,
                )
            )

    if filter_mode == "suggested":
        catalog = [c for c in catalog if c.suggested_priority > 0]
        catalog.sort(key=lambda c: (-c.suggested_priority, c.slug))
    elif filter_mode == "recent":
        catalog = [c for c in catalog if c.last_revised_at is not None]
        catalog.sort(key=lambda c: _ensure_utc(c.last_revised_at), reverse=True)  # type: ignore[arg-type]
    else:
        catalog.sort(key=lambda c: (-c.suggested_priority, c.target_type, c.slug))

    total = len(catalog)
    paged = catalog[offset : offset + limit]
    return RevisionCatalogResponse(items=paged, total=total, limit=limit, offset=offset)


def get_revision_sheet(
    db: Session,
    *,
    student_id: str,
    target_type: RevisionTargetType,
    slug: str,
) -> RevisionSheetResponse:
    langs = {
        l.id: l.slug
        for l in db.execute(select(ProgrammingLanguage).where(ProgrammingLanguage.is_active.is_(True))).scalars().all()
    }

    if target_type == "topic":
        topic = db.execute(
            select(Topic).where(Topic.slug == slug, Topic.is_active.is_(True))
        ).scalar_one_or_none()
        if topic is None:
            raise RevisionTargetNotFoundError(f"Revision topic '{slug}' not found.")

        subj = db.execute(select(Subject).where(Subject.id == topic.subject_id)).scalar_one_or_none()
        subtopics = list(
            db.execute(
                select(Subtopic.title)
                .where(Subtopic.topic_id == topic.id, Subtopic.is_active.is_(True))
                .order_by(Subtopic.sort_order.asc())
            ).scalars().all()
        )
        objectives = list(
            db.execute(
                select(LearningObjective.title)
                .where(LearningObjective.topic_id == topic.id, LearningObjective.is_active.is_(True))
                .order_by(LearningObjective.sort_order.asc())
            ).scalars().all()
        )
        linked_concepts = list(
            db.execute(
                select(Concept)
                .join(TopicConcept, TopicConcept.concept_id == Concept.id)
                .where(TopicConcept.topic_id == topic.id, Concept.is_active.is_(True))
                .order_by(Concept.slug.asc())
            ).scalars().all()
        )
        concept_ids = [c.id for c in linked_concepts]

        prereq_rows = db.execute(
            select(Topic, TopicPrerequisite.strength)
            .join(TopicPrerequisite, TopicPrerequisite.prerequisite_topic_id == Topic.id)
            .where(TopicPrerequisite.topic_id == topic.id, Topic.is_active.is_(True))
            .order_by(Topic.sort_order.asc(), Topic.slug.asc())
        ).all()
        dependent_rows = db.execute(
            select(Topic, TopicPrerequisite.strength)
            .join(TopicPrerequisite, TopicPrerequisite.topic_id == Topic.id)
            .where(TopicPrerequisite.prerequisite_topic_id == topic.id, Topic.is_active.is_(True))
            .order_by(Topic.sort_order.asc(), Topic.slug.asc())
        ).all()

        # Sibling topics sharing a linked concept
        related_topics: list[RevisionNavLink] = []
        if concept_ids:
            sibling_topics = list(
                db.execute(
                    select(Topic)
                    .join(TopicConcept, TopicConcept.topic_id == Topic.id)
                    .where(
                        TopicConcept.concept_id.in_(concept_ids),
                        Topic.id != topic.id,
                        Topic.is_active.is_(True),
                    )
                    .order_by(Topic.sort_order.asc(), Topic.slug.asc())
                ).scalars().all()
            )
            seen_rel: set[str] = set()
            for st in sibling_topics:
                if st.id in seen_rel:
                    continue
                seen_rel.add(st.id)
                related_topics.append(
                    RevisionNavLink(
                        target_type="topic",
                        slug=st.slug,
                        title=st.title,
                        language_slug=_as_supported_lang(langs.get(st.language_id) if st.language_id else None),
                        relation="shared_concept",
                    )
                )

        sections = _load_published_canonical_sections(
            db,
            topic_ids=[topic.id],
            concept_ids=concept_ids,
            lang_by_id=langs,
        )
        personalization = _load_personalization_for_concepts(db, student_id, concept_ids)
        history = _load_history_for_target(db, student_id=student_id, topic_id=topic.id, concept_id=None)

        return RevisionSheetResponse(
            target=RevisionTargetMeta(
                target_type="topic",
                target_id=topic.id,
                slug=topic.slug,
                title=topic.title,
                description=topic.description,
                subject_slug=subj.slug if subj else None,
                subject_title=subj.title if subj else None,
                language_slug=_as_supported_lang(langs.get(topic.language_id) if topic.language_id else None),
                difficulty_level=topic.difficulty_level,
                subtopics=subtopics,
                learning_objectives=objectives,
            ),
            canonical_sections=sections,
            personalization=personalization,
            navigation=RevisionNavigation(
                prerequisites=[
                    RevisionNavLink(
                        target_type="topic",
                        slug=pt.slug,
                        title=pt.title,
                        language_slug=_as_supported_lang(langs.get(pt.language_id) if pt.language_id else None),
                        relation=f"prerequisite_{strength}",
                    )
                    for pt, strength in prereq_rows
                ],
                dependents=[
                    RevisionNavLink(
                        target_type="topic",
                        slug=dt.slug,
                        title=dt.title,
                        language_slug=_as_supported_lang(langs.get(dt.language_id) if dt.language_id else None),
                        relation=f"dependent_{strength}",
                    )
                    for dt, strength in dependent_rows
                ],
                related_concepts=[
                    RevisionNavLink(
                        target_type="concept",
                        slug=c.slug,
                        title=c.title,
                        language_slug=None,
                        relation="concept",
                    )
                    for c in linked_concepts
                ],
                related_topics=related_topics,
            ),
            history=history,
        )

    # Concept mode
    concept = db.execute(
        select(Concept).where(Concept.slug == slug, Concept.is_active.is_(True))
    ).scalar_one_or_none()
    if concept is None:
        raise RevisionTargetNotFoundError(f"Revision concept '{slug}' not found.")

    linked_topics = list(
        db.execute(
            select(Topic)
            .join(TopicConcept, TopicConcept.topic_id == Topic.id)
            .where(TopicConcept.concept_id == concept.id, Topic.is_active.is_(True))
            .order_by(Topic.sort_order.asc(), Topic.slug.asc())
        ).scalars().all()
    )
    linked_topic_ids = [t.id for t in linked_topics]
    sections = _load_published_canonical_sections(
        db,
        topic_ids=linked_topic_ids,
        concept_ids=[concept.id],
        lang_by_id=langs,
    )
    personalization = _load_personalization_for_concepts(db, student_id, [concept.id])
    history = _load_history_for_target(db, student_id=student_id, topic_id=None, concept_id=concept.id)

    return RevisionSheetResponse(
        target=RevisionTargetMeta(
            target_type="concept",
            target_id=concept.id,
            slug=concept.slug,
            title=concept.title,
            description=concept.description,
        ),
        canonical_sections=sections,
        personalization=personalization,
        navigation=RevisionNavigation(
            related_topics=[
                RevisionNavLink(
                    target_type="topic",
                    slug=t.slug,
                    title=t.title,
                    language_slug=_as_supported_lang(langs.get(t.language_id) if t.language_id else None),
                    relation="implements_concept",
                )
                for t in linked_topics
            ],
        ),
        history=history,
    )


def record_revision_activity(
    db: Session,
    *,
    student_id: str,
    request: RevisionActivityRequest,
) -> RevisionActivityResponse:
    sheet = get_revision_sheet(
        db,
        student_id=student_id,
        target_type=request.target_type,
        slug=request.slug,
    )
    topic_id: str | None = sheet.target.target_id if request.target_type == "topic" else None
    concept_id: str | None = sheet.target.target_id if request.target_type == "concept" else None
    subject_id: str | None = None
    if topic_id is not None:
        topic_row = db.execute(select(Topic).where(Topic.id == topic_id)).scalar_one_or_none()
        if topic_row is not None:
            subject_id = topic_row.subject_id
        # Attach primary linked concept if present
        first_concept = db.execute(
            select(TopicConcept.concept_id).where(TopicConcept.topic_id == topic_id).limit(1)
        ).scalar_one_or_none()
        concept_id = first_concept

    effective_lang = request.language_slug or sheet.target.language_slug
    payload = LearningEventCreate(
        event_type="revision.activity.completed",
        schema_version=1,
        idempotency_key=request.idempotency_key,
        occurred_at=request.occurred_at,
        source_module="quick_revision",
        evidence_origin="direct_attempt",
        subject_id=subject_id,
        topic_id=topic_id,
        concept_id=concept_id,
        language_slug=effective_lang,
        outcome_status="recorded",
        details={
            "target_type": request.target_type,
            "target_slug": request.slug,
            "sections_viewed": list(dict.fromkeys(request.sections_viewed)),
            "used_ai_summary": request.used_ai_summary,
            "duration_seconds": request.duration_seconds,
        },
    )
    status, event = record_learning_event(db, payload)
    return RevisionActivityResponse(
        status=status,  # type: ignore[arg-type]
        event_id=event.id,
        recorded_at=event.recorded_at,
        outcome_status="recorded",
    )


def _build_deterministic_summary(
    sheet: RevisionSheetResponse,
    *,
    fallback_reason: RevisionFallbackReason,
) -> RevisionAISummaryResponse:
    key_points: list[str] = []
    for item in sheet.canonical_sections.recap[:4]:
        text = str(item.body.get("summary") or item.body.get("markdown") or item.title).strip()
        if text:
            key_points.append(f"{item.title}: {text}")
    for item in sheet.canonical_sections.syntax[:3]:
        key_points.append(f"Syntax — {item.title}")
    if not key_points:
        key_points.append(f"{sheet.target.title}: {sheet.target.description or 'Review canonical curriculum material.'}")

    mistake_reminders: list[str] = []
    for item in sheet.canonical_sections.common_mistakes[:3]:
        mistake_reminders.append(f"Common pitfall — {item.title}")
    for m in (
        sheet.personalization.recurring_mistakes_conceptual
        + sheet.personalization.recurring_mistakes_python
        + sheet.personalization.recurring_mistakes_cpp
    )[:3]:
        scope = m.language_slug or "conceptual"
        mistake_reminders.append(f"Your recurring mistake ({scope}): {m.description}")

    summary_text = (
        f"Deterministic quick recap for {sheet.target.title}: "
        f"{sheet.target.description or 'Review the published canonical sections below.'}"
    )
    return RevisionAISummaryResponse(
        target_type=sheet.target.target_type,
        slug=sheet.target.slug,
        source="deterministic_fallback",
        is_canonical=False,
        summary_text=summary_text,
        key_points=key_points[:8],
        mistake_reminders=mistake_reminders[:6],
        provenance=None,
        fallback_reason=fallback_reason,
    )


def _strip_json_fences(raw: str) -> str:
    trimmed = raw.strip()
    match = _FENCE_RE.match(trimmed)
    return match.group(1).strip() if match else trimmed


async def generate_revision_ai_summary(
    db: Session,
    *,
    student_id: str,
    request: RevisionAISummaryRequest,
    provider: LLMProvider | None = None,
) -> RevisionAISummaryResponse:
    sheet = get_revision_sheet(
        db,
        student_id=student_id,
        target_type=request.target_type,
        slug=request.slug,
    )
    if not request.use_ai:
        return _build_deterministic_summary(sheet, fallback_reason="ai_disabled")

    tmpl = prompt_registry.get("quick_revision_summary", 1)
    canonical_lines: list[str] = []
    for item in (
        sheet.canonical_sections.recap
        + sheet.canonical_sections.syntax
        + sheet.canonical_sections.examples
        + sheet.canonical_sections.common_mistakes
    )[:8]:
        canonical_lines.append(f"- [{item.content_type}] {item.title}: {json.dumps(item.body, sort_keys=True)[:240]}")
    canonical_context = "\n".join(canonical_lines) if canonical_lines else "No published canonical items yet."

    p = sheet.personalization
    pers_lines = [
        f"Conceptual mastery: {p.conceptual_mastery.mastery_state}",
        f"Python mastery: {p.python_mastery.mastery_state}",
        f"C++ mastery: {p.cpp_mastery.mastery_state}",
    ]
    if request.focus_on_mistakes:
        for m in (
            p.recurring_mistakes_conceptual
            + p.recurring_mistakes_python
            + p.recurring_mistakes_cpp
        )[:5]:
            pers_lines.append(f"Recurring mistake ({m.language_slug or 'conceptual'}): {m.mistake_key}")
    personalization_context = "; ".join(pers_lines)

    prompt = tmpl.render(
        target_title=sheet.target.title,
        target_type=sheet.target.target_type,
        language=request.language_slug or sheet.target.language_slug or "conceptual",
        canonical_context=canonical_context,
        personalization_context=personalization_context,
    )

    llm = provider or OllamaProvider()
    start = time.monotonic()
    try:
        with ai_admission.admit():
            llm_resp = llm.generate(LLMRequest(prompt=prompt, response_format="json"))
    except AIAdmissionBusyError:
        log_ai_event(
            event="summary_revision",
            status_code="ai_busy",
            provider=getattr(llm, "provider_name", "ollama"),
            model=getattr(llm, "default_model", getattr(llm, "model", None)),
            duration_ms=int((time.monotonic() - start) * 1000),
            template_id=tmpl.template_id,
            template_version=tmpl.version,
        )
        return _build_deterministic_summary(sheet, fallback_reason="ai_busy")
    except LLMTimeoutError:
        log_ai_event(
            event="summary_revision",
            status_code="ai_timeout",
            provider=getattr(llm, "provider_name", "ollama"),
            model=getattr(llm, "default_model", getattr(llm, "model", None)),
            duration_ms=int((time.monotonic() - start) * 1000),
            template_id=tmpl.template_id,
            template_version=tmpl.version,
        )
        return _build_deterministic_summary(sheet, fallback_reason="ai_timeout")
    except LLMProviderError:
        log_ai_event(
            event="summary_revision",
            status_code="ai_unavailable",
            provider=getattr(llm, "provider_name", "ollama"),
            model=getattr(llm, "default_model", getattr(llm, "model", None)),
            duration_ms=int((time.monotonic() - start) * 1000),
            template_id=tmpl.template_id,
            template_version=tmpl.version,
        )
        return _build_deterministic_summary(sheet, fallback_reason="ai_unavailable")

    try:
        raw_json = json.loads(_strip_json_fences(llm_resp.text))
        parsed = RevisionAIOutput.model_validate(raw_json)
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
        return _build_deterministic_summary(sheet, fallback_reason="ai_invalid_output")

    provenance = build_trusted_provenance(
        task_family="summary_revision",
        template=tmpl,
        llm_response=llm_resp,
        topic_slug=sheet.target.slug if sheet.target.target_type == "topic" else None,
        concept_slug=sheet.target.slug if sheet.target.target_type == "concept" else None,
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
    return RevisionAISummaryResponse(
        target_type=sheet.target.target_type,
        slug=sheet.target.slug,
        source="ai",
        is_canonical=False,
        summary_text=parsed.summary_text,
        key_points=parsed.key_points,
        mistake_reminders=parsed.mistake_reminders,
        provenance=provenance,
        fallback_reason=None,
    )
