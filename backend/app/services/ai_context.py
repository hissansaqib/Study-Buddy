from dataclasses import dataclass
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.curriculum import Concept, ProgrammingLanguage, Topic, TopicConcept
from app.models.learning_profile import ConceptMasteryRecord, LearningProfile, RecurringMistakeRecord
from app.repositories.student_repo import get_local_student

MAX_HISTORY_TURNS = 20


@dataclass(frozen=True)
class ContextSourceRef:
    source_type: str
    source_id: str | None = None


@dataclass(frozen=True)
class CurriculumContextRef:
    topic_slug: str
    language_slug: str | None
    difficulty_level: str


@dataclass(frozen=True)
class OpenTopicContextRef:
    custom_topic_title: str
    language_slug: str | None
    confirmed_concept_slugs: tuple[str, ...] = ()
    custom_concept_labels: tuple[str, ...] = ()


@dataclass(frozen=True)
class MasteryContextItem:
    concept_slug: str
    concept_title: str
    language_slug: str | None
    mastery_state: str
    mastery_score: float
    evidence_count: int


@dataclass(frozen=True)
class MistakeContextItem:
    mistake_key: str
    description: str
    language_slug: str | None
    occurrence_count: int


@dataclass(frozen=True)
class ProfileContextSummary:
    theoretical_score: float
    practical_score: float
    confidence_level: str
    concept_masteries: tuple[MasteryContextItem, ...] = ()
    recurring_mistakes: tuple[MistakeContextItem, ...] = ()
    transfer_notes: tuple[str, ...] = ()


@dataclass(frozen=True)
class StudentPreferenceContext:
    preferred_language: str
    preferred_explanation_style: str
    preferred_difficulty: str


@dataclass(frozen=True)
class ConversationTurn:
    role: str
    content: str
    created_at: str


@dataclass(frozen=True)
class AIRequestContext:
    context_type: str
    curriculum: CurriculumContextRef | None
    explicit_facts: tuple[tuple[str, str], ...]
    provenance: tuple[ContextSourceRef, ...]
    preferences: StudentPreferenceContext | None = None
    conversation_history: tuple[ConversationTurn, ...] = ()
    open_topic: OpenTopicContextRef | None = None
    profile_summary: ProfileContextSummary | None = None


def assemble_ai_context(
    db: Session | None = None,
    *,
    context_type: str,
    topic_slug: str | None = None,
    explicit_facts: dict[str, str] | None = None,
    include_student_preferences: bool = False,
    conversation_history: list[ConversationTurn] | None = None,
    custom_topic_title: str | None = None,
    language_slug: str | None = None,
    confirmed_concept_slugs: list[str] | None = None,
    custom_concept_labels: list[str] | None = None,
    include_learning_profile: bool = False,
    max_mastery_items: int = 5,
    max_mistake_items: int = 5,
) -> AIRequestContext:
    """Assemble deterministic, minimized AI context from explicitly requested sources."""
    facts = tuple(sorted((str(k), str(v)) for k, v in (explicit_facts or {}).items()))

    if context_type == "diagnostic":
        return AIRequestContext(
            context_type="diagnostic",
            curriculum=None,
            explicit_facts=facts,
            provenance=(ContextSourceRef(source_type="diagnostic", source_id="context_free"),),
        )

    curriculum_ref: CurriculumContextRef | None = None
    open_topic_ref: OpenTopicContextRef | None = None
    preferences_ref: StudentPreferenceContext | None = None
    profile_summary: ProfileContextSummary | None = None
    provenance: list[ContextSourceRef] = []
    topic_concept_ids: set[str] = set()

    if topic_slug is not None and db is not None:
        topic = db.execute(
            select(Topic).where(Topic.slug == topic_slug, Topic.is_active.is_(True))
        ).scalar_one_or_none()
        if topic is not None:
            lang_slug: str | None = None
            if topic.language_id is not None:
                lang = db.execute(
                    select(ProgrammingLanguage).where(ProgrammingLanguage.id == topic.language_id)
                ).scalar_one_or_none()
                lang_slug = lang.slug if lang else None
            curriculum_ref = CurriculumContextRef(
                topic_slug=topic.slug,
                language_slug=lang_slug,
                difficulty_level=topic.difficulty_level,
            )
            provenance.append(ContextSourceRef(source_type="curriculum_topic", source_id=topic.id))
            topic_concept_ids = set(
                db.execute(select(TopicConcept.concept_id).where(TopicConcept.topic_id == topic.id)).scalars()
            )

    cleaned_custom_title = (custom_topic_title or "").strip()
    confirmed_tuple = tuple(s.strip() for s in (confirmed_concept_slugs or []) if s.strip())
    custom_labels_tuple = tuple(lbl.strip() for lbl in (custom_concept_labels or []) if lbl.strip())
    if curriculum_ref is None and cleaned_custom_title:
        open_topic_ref = OpenTopicContextRef(
            custom_topic_title=cleaned_custom_title,
            language_slug=language_slug,
            confirmed_concept_slugs=confirmed_tuple,
            custom_concept_labels=custom_labels_tuple,
        )
        provenance.append(ContextSourceRef(source_type="open_topic", source_id=None))

    student = get_local_student(db) if (db is not None and (include_student_preferences or include_learning_profile)) else None

    if include_student_preferences and student is not None and student.settings is not None:
        preferences_ref = StudentPreferenceContext(
            preferred_language=student.settings.preferred_language,
            preferred_explanation_style=student.settings.preferred_explanation_style,
            preferred_difficulty=student.settings.preferred_difficulty,
        )
        provenance.append(ContextSourceRef(source_type="student_settings", source_id=student.settings.id))

    if include_learning_profile and db is not None and student is not None:
        profile = db.execute(
            select(LearningProfile).where(LearningProfile.student_id == student.id)
        ).scalar_one_or_none()
        if profile is not None:
            effective_lang = language_slug or (curriculum_ref.language_slug if curriculum_ref else None)

            mastery_stmt = (
                select(ConceptMasteryRecord, Concept)
                .join(Concept, Concept.id == ConceptMasteryRecord.concept_id)
                .where(
                    ConceptMasteryRecord.student_id == student.id,
                    Concept.is_active.is_(True),
                )
            )
            if effective_lang in ("python", "cpp", "java"):
                mastery_stmt = mastery_stmt.where(
                    or_(
                        ConceptMasteryRecord.language_slug == effective_lang,
                        ConceptMasteryRecord.language_slug.is_(None),
                    )
                )
            mastery_rows = list(db.execute(mastery_stmt).all())

            confirmed_set = set(confirmed_tuple)
            mastery_rows.sort(
                key=lambda pair: (
                    0
                    if (pair[1].slug in confirmed_set or pair[1].id in topic_concept_ids)
                    else 1,
                    0 if pair[0].language_slug == effective_lang else 1,
                    -pair[0].evidence_count,
                    pair[1].slug,
                )
            )
            mastery_items = tuple(
                MasteryContextItem(
                    concept_slug=concept.slug,
                    concept_title=concept.title,
                    language_slug=record.language_slug,
                    mastery_state=record.mastery_state,
                    mastery_score=round(float(record.mastery_score), 3),
                    evidence_count=int(record.evidence_count),
                )
                for record, concept in mastery_rows[: max(0, max_mastery_items)]
            )

            mistake_stmt = select(RecurringMistakeRecord).where(
                RecurringMistakeRecord.student_id == student.id,
                RecurringMistakeRecord.resolved_at.is_(None),
            )
            if effective_lang in ("python", "cpp", "java"):
                mistake_stmt = mistake_stmt.where(
                    or_(
                        RecurringMistakeRecord.language_slug == effective_lang,
                        RecurringMistakeRecord.language_slug.is_(None),
                    )
                )
            mistake_stmt = mistake_stmt.order_by(
                RecurringMistakeRecord.occurrence_count.desc(),
                RecurringMistakeRecord.last_seen_at.desc(),
            ).limit(max(0, max_mistake_items))
            mistake_items = tuple(
                MistakeContextItem(
                    mistake_key=m.mistake_key,
                    description=m.description[:160],
                    language_slug=m.language_slug,
                    occurrence_count=int(m.occurrence_count),
                )
                for m in db.execute(mistake_stmt).scalars()
            )

            transfer_notes_list: list[str] = []
            if effective_lang in ("python", "cpp", "java") and topic_concept_ids:
                other_langs = [l for l in ("python", "cpp", "java") if l != effective_lang]
                other_rows = list(
                    db.execute(
                        select(ConceptMasteryRecord, Concept)
                        .join(Concept, Concept.id == ConceptMasteryRecord.concept_id)
                        .where(
                            ConceptMasteryRecord.student_id == student.id,
                            ConceptMasteryRecord.concept_id.in_(topic_concept_ids),
                            ConceptMasteryRecord.language_slug.in_(other_langs),
                            ConceptMasteryRecord.mastery_state.in_(("proficient", "mastered")),
                            Concept.is_active.is_(True),
                        )
                        .order_by(Concept.slug, ConceptMasteryRecord.language_slug)
                        .limit(4)
                    ).all()
                )
                for rec, concept in other_rows:
                    other_lang = rec.language_slug
                    transfer_notes_list.append(
                        f"Prior {other_lang} familiarity on {concept.slug} ({rec.mastery_state}); "
                        f"focus on {effective_lang} syntax/practical differences without assuming {effective_lang} proficiency"
                    )

            profile_summary = ProfileContextSummary(
                theoretical_score=round(float(profile.theoretical_score), 3),
                practical_score=round(float(profile.practical_score), 3),
                confidence_level=profile.confidence_level,
                concept_masteries=mastery_items,
                recurring_mistakes=mistake_items,
                transfer_notes=tuple(transfer_notes_list),
            )
            provenance.append(ContextSourceRef(source_type="learning_profile", source_id=profile.id))

    bounded_history: tuple[ConversationTurn, ...] = ()
    if conversation_history:
        bounded_history = tuple(conversation_history[-MAX_HISTORY_TURNS:])
        provenance.append(ContextSourceRef(source_type="permanent_conversation", source_id=None))

    if facts:
        provenance.append(ContextSourceRef(source_type="explicit_facts", source_id=None))

    return AIRequestContext(
        context_type=context_type,
        curriculum=curriculum_ref,
        explicit_facts=facts,
        provenance=tuple(provenance),
        preferences=preferences_ref,
        conversation_history=bounded_history,
        open_topic=open_topic_ref,
        profile_summary=profile_summary,
    )


def format_profile_context_for_prompt(ctx: AIRequestContext) -> str:
    """Render a compact, privacy-safe profile summary without leaking unrelated or temp-chat data."""
    if ctx.profile_summary is None:
        return ""
    ps = ctx.profile_summary
    parts = [
        f"Profile(theoretical={ps.theoretical_score:.2f}, practical={ps.practical_score:.2f}, confidence={ps.confidence_level})"
    ]
    if ps.concept_masteries:
        mastery_str = "; ".join(
            f"{m.concept_slug}[{m.language_slug or 'conceptual'}]={m.mastery_state}"
            for m in ps.concept_masteries
        )
        parts.append(f"Mastery: {mastery_str}")
    if ps.recurring_mistakes:
        mistake_str = "; ".join(
            f"{mk.mistake_key}({mk.occurrence_count}x)"
            for mk in ps.recurring_mistakes
        )
        parts.append(f"UnresolvedMistakes: {mistake_str}")
    if ps.transfer_notes:
        parts.append(f"CrossLangTransfer: {'; '.join(ps.transfer_notes)}")
    return " | ".join(parts)
