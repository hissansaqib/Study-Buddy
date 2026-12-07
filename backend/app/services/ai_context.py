from dataclasses import dataclass
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.curriculum import ProgrammingLanguage, Topic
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


def assemble_ai_context(
    db: Session | None = None,
    *,
    context_type: str,
    topic_slug: str | None = None,
    explicit_facts: dict[str, str] | None = None,
    include_student_preferences: bool = False,
    conversation_history: list[ConversationTurn] | None = None,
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
    preferences_ref: StudentPreferenceContext | None = None
    provenance: list[ContextSourceRef] = []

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

    if include_student_preferences and db is not None:
        student = get_local_student(db)
        if student is not None and student.settings is not None:
            preferences_ref = StudentPreferenceContext(
                preferred_language=student.settings.preferred_language,
                preferred_explanation_style=student.settings.preferred_explanation_style,
                preferred_difficulty=student.settings.preferred_difficulty,
            )
            provenance.append(ContextSourceRef(source_type="student_settings", source_id=student.settings.id))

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
    )
