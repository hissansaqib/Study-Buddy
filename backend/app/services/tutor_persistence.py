import json
from sqlalchemy import and_, delete, exists, or_, select, update
from sqlalchemy.orm import Session

from app.db.session import transaction_scope
from app.models.ai_tutor import (
    ConversationTag,
    GENERAL_CATEGORIES,
    GeneratedLecture,
    TopicConversation,
    TopicConversationSummary,
    TopicMessage,
)
from app.models.assessment import AssessmentSession
from app.models.curriculum import Concept, Subtopic, Topic, TopicConcept
from app.models.student import Student, utc_now
from app.schemas.ai import AIProvenance
from app.schemas.tutor import ConversationTagResponse

VALID_LANGUAGE_SLUGS = ("python", "cpp", "java")
MAX_TITLE_LENGTH = 200
MAX_CUSTOM_CONCEPT_LABELS = 20
MAX_CUSTOM_CONCEPT_LABEL_LENGTH = 80


class TutorNotFoundError(LookupError):
    """Raised when a student, topic, concept, or conversation is not found or not owned by the student."""


class TutorValidationError(ValueError):
    """Raised when conversation, message, concept, or lecture inputs are invalid."""


class TutorConflictError(RuntimeError):
    """Raised when a conversation lifecycle operation conflicts with owning resource rules."""


def _require_student(db: Session, student_id: str) -> None:
    if db.execute(select(Student.id).where(Student.id == student_id)).scalar_one_or_none() is None:
        raise TutorNotFoundError("Student not found.")


def _require_active_topic_id(db: Session, topic_id: str) -> None:
    if (
        db.execute(select(Topic.id).where(Topic.id == topic_id, Topic.is_active.is_(True))).scalar_one_or_none()
        is None
    ):
        raise TutorNotFoundError("Active topic not found.")


def _normalize_title(title: str, *, field_name: str = "Conversation title") -> str:
    cleaned = title.strip()
    if not cleaned:
        raise TutorValidationError(f"{field_name} cannot be empty.")
    if len(cleaned) > MAX_TITLE_LENGTH:
        raise TutorValidationError(f"{field_name} must be {MAX_TITLE_LENGTH} characters or fewer.")
    return cleaned


def _normalize_custom_topic_title(custom_topic_title: str | None) -> str | None:
    if custom_topic_title is None:
        return None
    cleaned = custom_topic_title.strip()
    if not cleaned:
        return None
    if len(cleaned) > MAX_TITLE_LENGTH:
        raise TutorValidationError(f"Custom topic title must be {MAX_TITLE_LENGTH} characters or fewer.")
    return cleaned


def _normalize_language_slug(language_slug: str | None) -> str | None:
    if language_slug is None:
        return None
    if language_slug not in VALID_LANGUAGE_SLUGS:
        raise TutorValidationError("language_slug must be 'python', 'cpp', or 'java'.")
    return language_slug


def _validate_and_serialize_confirmed_concepts(db: Session, concept_slugs: list[str] | None) -> str:
    if not concept_slugs:
        return "[]"
    deduped: list[str] = []
    seen: set[str] = set()
    for raw in concept_slugs:
        slug = raw.strip()
        if not slug:
            raise TutorValidationError("Confirmed concept slug cannot be blank.")
        if slug not in seen:
            seen.add(slug)
            deduped.append(slug)

    active_slugs = set(
        db.execute(
            select(Concept.slug).where(Concept.slug.in_(deduped), Concept.is_active.is_(True))
        ).scalars()
    )
    missing = [slug for slug in deduped if slug not in active_slugs]
    if missing:
        raise TutorNotFoundError(f"Active canonical concept(s) not found: {', '.join(missing)}")
    return json.dumps(deduped)


def _serialize_custom_concept_labels(labels: list[str] | None) -> str:
    if not labels:
        return "[]"
    deduped: list[str] = []
    seen: set[str] = set()
    for raw in labels:
        cleaned = raw.strip()
        if not cleaned:
            continue
        if len(cleaned) > MAX_CUSTOM_CONCEPT_LABEL_LENGTH:
            raise TutorValidationError(
                f"Custom concept label must be {MAX_CUSTOM_CONCEPT_LABEL_LENGTH} characters or fewer."
            )
        key = cleaned.lower()
        if key not in seen:
            seen.add(key)
            deduped.append(cleaned)
    if len(deduped) > MAX_CUSTOM_CONCEPT_LABELS:
        raise TutorValidationError(f"At most {MAX_CUSTOM_CONCEPT_LABELS} custom concept labels are allowed.")
    return json.dumps(deduped)


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def create_conversation(
    db: Session,
    *,
    student_id: str,
    title: str,
    topic_id: str | None = None,
    subtopic_id: str | None = None,
    custom_topic_title: str | None = None,
    language_slug: str | None = None,
    general_category: str | None = None,
    confirmed_concept_slugs: list[str] | None = None,
    custom_concept_labels: list[str] | None = None,
) -> TopicConversation:
    cleaned_title = _normalize_title(title)
    cleaned_custom_topic = _normalize_custom_topic_title(custom_topic_title)
    if topic_id is None and cleaned_custom_topic is None:
        raise TutorValidationError("Either topic_id or a non-empty custom_topic_title is required.")
    normalized_lang = _normalize_language_slug(language_slug)
    if general_category is not None and general_category not in GENERAL_CATEGORIES:
        raise TutorValidationError("Invalid general_category.")

    _require_student(db, student_id)
    if topic_id is not None:
        _require_active_topic_id(db, topic_id)

    concepts_json = _validate_and_serialize_confirmed_concepts(db, confirmed_concept_slugs)
    custom_labels_json = _serialize_custom_concept_labels(custom_concept_labels)

    conv = TopicConversation(
        student_id=student_id,
        topic_id=topic_id,
        subtopic_id=subtopic_id,
        title=cleaned_title,
        custom_topic_title=cleaned_custom_topic,
        language_slug=normalized_lang,
        general_category=general_category,
        detected_concept_slugs_json=concepts_json,
        custom_concept_labels_json=custom_labels_json,
    )
    with transaction_scope(db):
        db.add(conv)
        db.flush()
    return conv


def upsert_conversation_tag(
    db: Session,
    *,
    conversation_id: str,
    language_slug: str | None = None,
    topic_id: str | None = None,
    subtopic_id: str | None = None,
    concept_id: str | None = None,
    confidence: float = 1.0,
    source: str = "auto",
) -> ConversationTag:
    """Insert or update a ConversationTag row inside caller's transaction, handling SQLite NULLs cleanly."""
    normalized_lang = _normalize_language_slug(language_slug)
    clamped_conf = max(0.0, min(1.0, float(confidence)))
    if source not in ("auto", "manual", "prerequisite"):
        source = "auto"

    existing = db.execute(
        select(ConversationTag).where(
            ConversationTag.conversation_id == conversation_id,
            ConversationTag.topic_id == topic_id if topic_id is not None else ConversationTag.topic_id.is_(None),
            ConversationTag.subtopic_id == subtopic_id
            if subtopic_id is not None
            else ConversationTag.subtopic_id.is_(None),
        )
    ).scalar_one_or_none()

    if existing is not None:
        if normalized_lang is not None:
            existing.language_slug = normalized_lang
        if concept_id is not None:
            existing.concept_id = concept_id
        if clamped_conf > existing.confidence:
            existing.confidence = clamped_conf
        if source != "auto":
            existing.source = source
        db.flush()
        return existing

    tag = ConversationTag(
        conversation_id=conversation_id,
        language_slug=normalized_lang,
        topic_id=topic_id,
        subtopic_id=subtopic_id,
        concept_id=concept_id,
        confidence=clamped_conf,
        source=source,
    )
    db.add(tag)
    db.flush()
    return tag


def list_tags_for_conversations(db: Session, conversation_ids: list[str]) -> dict[str, list[ConversationTag]]:
    if not conversation_ids:
        return {}
    rows = list(
        db.execute(
            select(ConversationTag)
            .where(ConversationTag.conversation_id.in_(conversation_ids))
            .order_by(ConversationTag.confidence.desc(), ConversationTag.created_at.asc())
        ).scalars()
    )
    grouped: dict[str, list[ConversationTag]] = {}
    for r in rows:
        grouped.setdefault(r.conversation_id, []).append(r)
    return grouped


def hydrate_tag_responses(db: Session, tags: list[ConversationTag]) -> list[ConversationTagResponse]:
    if not tags:
        return []
    t_ids = {t.topic_id for t in tags if t.topic_id}
    s_ids = {t.subtopic_id for t in tags if t.subtopic_id}
    c_ids = {t.concept_id for t in tags if t.concept_id}
    topic_map = (
        {r.id: r for r in db.execute(select(Topic).where(Topic.id.in_(list(t_ids)))).scalars()}
        if t_ids
        else {}
    )
    sub_map = (
        {r.id: r for r in db.execute(select(Subtopic).where(Subtopic.id.in_(list(s_ids)))).scalars()}
        if s_ids
        else {}
    )
    concept_map = (
        {r.id: r for r in db.execute(select(Concept).where(Concept.id.in_(list(c_ids)))).scalars()}
        if c_ids
        else {}
    )
    out: list[ConversationTagResponse] = []
    for tag in tags:
        t_row = topic_map.get(tag.topic_id) if tag.topic_id else None
        s_row = sub_map.get(tag.subtopic_id) if tag.subtopic_id else None
        c_row = concept_map.get(tag.concept_id) if tag.concept_id else None
        out.append(
            ConversationTagResponse(
                id=tag.id,
                language_slug=tag.language_slug,
                topic_id=tag.topic_id,
                topic_slug=t_row.slug if t_row else None,
                topic_title=t_row.title if t_row else None,
                subtopic_id=tag.subtopic_id,
                subtopic_slug=s_row.slug if s_row else None,
                subtopic_title=s_row.title if s_row else None,
                concept_id=tag.concept_id,
                concept_slug=c_row.slug if c_row else None,
                confidence=float(tag.confidence),
                source=tag.source,
            )
        )
    return out


def get_conversation(db: Session, *, student_id: str, conversation_id: str) -> TopicConversation:
    conv = db.execute(
        select(TopicConversation).where(
            TopicConversation.id == conversation_id,
            TopicConversation.student_id == student_id,
        )
    ).scalar_one_or_none()
    if conv is None:
        raise TutorNotFoundError("Conversation not found.")
    return conv


def rename_conversation(
    db: Session,
    *,
    student_id: str,
    conversation_id: str,
    title: str,
) -> TopicConversation:
    cleaned_title = _normalize_title(title)
    conv = get_conversation(db, student_id=student_id, conversation_id=conversation_id)
    with transaction_scope(db):
        conv.title = cleaned_title
        conv.updated_at = utc_now()
        db.flush()
    return conv


def confirm_conversation_concepts(
    db: Session,
    *,
    student_id: str,
    conversation_id: str,
    concept_slugs: list[str],
) -> TopicConversation:
    conv = get_conversation(db, student_id=student_id, conversation_id=conversation_id)
    concepts_json = _validate_and_serialize_confirmed_concepts(db, concept_slugs)
    with transaction_scope(db):
        conv.detected_concept_slugs_json = concepts_json
        conv.updated_at = utc_now()
        db.flush()
    return conv


def list_conversations(
    db: Session,
    *,
    student_id: str,
    topic_id: str | None = None,
    subtopic_id: str | None = None,
    language_slug: str | None = None,
    concept_id: str | None = None,
    general_category: str | None = None,
    chat_type: str = "all",
    q: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[TopicConversation]:
    if chat_type not in ("all", "tutor", "pdf"):
        raise TutorValidationError("chat_type must be 'all', 'tutor', or 'pdf'.")
    stmt = select(TopicConversation).where(TopicConversation.student_id == student_id)
    if chat_type == "pdf":
        stmt = stmt.where(TopicConversation.pdf_document_id.is_not(None))
    elif chat_type == "tutor":
        stmt = stmt.where(TopicConversation.pdf_document_id.is_(None))
    if topic_id is not None:
        stmt = stmt.where(
            or_(
                TopicConversation.topic_id == topic_id,
                exists(
                    select(1).where(
                        ConversationTag.conversation_id == TopicConversation.id,
                        ConversationTag.topic_id == topic_id,
                    )
                ),
            )
        )
    if subtopic_id is not None:
        stmt = stmt.where(
            or_(
                TopicConversation.subtopic_id == subtopic_id,
                exists(
                    select(1).where(
                        ConversationTag.conversation_id == TopicConversation.id,
                        ConversationTag.subtopic_id == subtopic_id,
                    )
                ),
            )
        )
    if language_slug is not None:
        normalized_lang = _normalize_language_slug(language_slug)
        stmt = stmt.where(
            or_(
                TopicConversation.language_slug == normalized_lang,
                exists(
                    select(1).where(
                        ConversationTag.conversation_id == TopicConversation.id,
                        ConversationTag.language_slug == normalized_lang,
                    )
                ),
            )
        )
    if concept_id is not None:
        concept_topic_ids = select(TopicConcept.topic_id).where(TopicConcept.concept_id == concept_id)
        concept_sub_ids = select(Subtopic.id).where(Subtopic.concept_id == concept_id)
        stmt = stmt.where(
            or_(
                TopicConversation.topic_id.in_(concept_topic_ids),
                TopicConversation.subtopic_id.in_(concept_sub_ids),
                exists(
                    select(1).where(
                        ConversationTag.conversation_id == TopicConversation.id,
                        or_(
                            ConversationTag.concept_id == concept_id,
                            ConversationTag.topic_id.in_(concept_topic_ids),
                            ConversationTag.subtopic_id.in_(concept_sub_ids),
                        ),
                    )
                ),
            )
        )
    if general_category is not None:
        if general_category not in GENERAL_CATEGORIES:
            raise TutorValidationError("Invalid general_category.")
        stmt = stmt.where(TopicConversation.general_category == general_category)
    if q is not None and q.strip():
        pattern = f"%{_escape_like(q.strip())}%"
        stmt = stmt.where(
            or_(
                TopicConversation.title.ilike(pattern, escape="\\"),
                TopicConversation.custom_topic_title.ilike(pattern, escape="\\"),
            )
        )
    stmt = stmt.order_by(TopicConversation.updated_at.desc(), TopicConversation.id.desc()).limit(limit).offset(offset)
    return list(db.execute(stmt).scalars().all())


def add_message(
    db: Session,
    *,
    student_id: str,
    conversation_id: str,
    role: str,
    content: str,
    provenance: AIProvenance | None = None,
) -> TopicMessage:
    if role not in ("user", "assistant"):
        raise TutorValidationError("Message role must be 'user' or 'assistant'.")
    if not content or not content.strip():
        raise TutorValidationError("Message content cannot be empty.")
    conv = get_conversation(db, student_id=student_id, conversation_id=conversation_id)
    msg = TopicMessage(
        conversation_id=conv.id,
        role=role,
        content=content,
        provenance_json=provenance.model_dump_json() if provenance is not None else None,
    )
    with transaction_scope(db):
        db.add(msg)
        conv.updated_at = utc_now()
        db.flush()
    return msg


def list_messages(
    db: Session,
    *,
    student_id: str,
    conversation_id: str,
    limit: int = 50,
    offset: int = 0,
) -> list[TopicMessage]:
    conv = get_conversation(db, student_id=student_id, conversation_id=conversation_id)
    stmt = (
        select(TopicMessage)
        .where(TopicMessage.conversation_id == conv.id)
        .order_by(TopicMessage.created_at.asc(), TopicMessage.id.asc())
        .limit(limit)
        .offset(offset)
    )
    return list(db.execute(stmt).scalars().all())


def list_recent_messages(
    db: Session,
    *,
    student_id: str,
    conversation_id: str,
    limit: int = 16,
) -> list[TopicMessage]:
    conv = get_conversation(db, student_id=student_id, conversation_id=conversation_id)
    stmt = (
        select(TopicMessage)
        .where(TopicMessage.conversation_id == conv.id)
        .order_by(TopicMessage.created_at.desc(), TopicMessage.id.desc())
        .limit(limit)
    )
    rows = list(db.execute(stmt).scalars().all())
    rows.reverse()
    return rows


def get_latest_message(
    db: Session,
    *,
    student_id: str,
    conversation_id: str,
) -> TopicMessage | None:
    conv = get_conversation(db, student_id=student_id, conversation_id=conversation_id)
    return db.execute(
        select(TopicMessage)
        .where(TopicMessage.conversation_id == conv.id)
        .order_by(TopicMessage.created_at.desc(), TopicMessage.id.desc())
        .limit(1)
    ).scalar_one_or_none()


def get_latest_summary(
    db: Session,
    *,
    student_id: str,
    conversation_id: str,
) -> TopicConversationSummary | None:
    conv = get_conversation(db, student_id=student_id, conversation_id=conversation_id)
    return db.execute(
        select(TopicConversationSummary)
        .where(TopicConversationSummary.conversation_id == conv.id)
        .order_by(TopicConversationSummary.created_at.desc(), TopicConversationSummary.id.desc())
        .limit(1)
    ).scalar_one_or_none()


def merge_continuation_text(existing: str, continuation: str) -> str:
    """Append continuation text onto an existing assistant message cleanly."""
    base = existing.rstrip()
    add = continuation.lstrip("\r\n")
    if not add:
        return existing
    if not base:
        return add
    if base.endswith((" ", "\t", "`")) or add.startswith((".", ",", ";", ":", ")", "]", "}", "\n")):
        return f"{base}{add}"
    if existing.endswith("\n"):
        return f"{base}\n{add}"
    return f"{base}\n\n{add}" if base.endswith((".", "!", "?", "```")) else f"{base} {add}"


def delete_conversation_records_in_tx(db: Session, conv: TopicConversation) -> None:
    """Unlink dependent lectures/assessments and delete messages, summaries, and the conversation row inside an open tx."""
    db.execute(
        update(GeneratedLecture)
        .where(GeneratedLecture.conversation_id == conv.id)
        .values(conversation_id=None)
    )
    db.execute(
        update(AssessmentSession)
        .where(AssessmentSession.conversation_id == conv.id)
        .values(conversation_id=None)
    )
    db.execute(delete(ConversationTag).where(ConversationTag.conversation_id == conv.id))
    db.execute(delete(TopicMessage).where(TopicMessage.conversation_id == conv.id))
    db.execute(delete(TopicConversationSummary).where(TopicConversationSummary.conversation_id == conv.id))
    db.delete(conv)


def delete_conversation(
    db: Session,
    *,
    student_id: str,
    conversation_id: str,
) -> None:
    conv = get_conversation(db, student_id=student_id, conversation_id=conversation_id)
    if conv.pdf_document_id is not None:
        raise TutorConflictError("Delete this chat by deleting its PDF from the PDFs tab.")
    with transaction_scope(db):
        delete_conversation_records_in_tx(db, conv)


def add_summary(
    db: Session,
    *,
    student_id: str,
    conversation_id: str,
    summary_text: str,
    provenance: AIProvenance,
) -> TopicConversationSummary:
    if not summary_text or not summary_text.strip():
        raise TutorValidationError("Summary text cannot be empty.")
    conv = get_conversation(db, student_id=student_id, conversation_id=conversation_id)
    summary = TopicConversationSummary(
        conversation_id=conv.id,
        summary_text=summary_text,
        provenance_json=provenance.model_dump_json(),
    )
    with transaction_scope(db):
        db.add(summary)
        db.flush()
    return summary


def list_summaries(
    db: Session,
    *,
    student_id: str,
    conversation_id: str,
) -> list[TopicConversationSummary]:
    conv = get_conversation(db, student_id=student_id, conversation_id=conversation_id)
    stmt = (
        select(TopicConversationSummary)
        .where(TopicConversationSummary.conversation_id == conv.id)
        .order_by(TopicConversationSummary.created_at.asc(), TopicConversationSummary.id.asc())
    )
    return list(db.execute(stmt).scalars().all())


def save_generated_lecture(
    db: Session,
    *,
    student_id: str,
    difficulty_level: str,
    content: dict,
    provenance: AIProvenance,
    topic_id: str | None = None,
    conversation_id: str | None = None,
    custom_topic_title: str | None = None,
    language_slug: str | None = None,
    confirmed_concept_slugs: list[str] | None = None,
    custom_concept_labels: list[str] | None = None,
) -> GeneratedLecture:
    if difficulty_level not in ("beginner", "intermediate", "advanced"):
        raise TutorValidationError("Invalid difficulty_level.")
    cleaned_custom_topic = _normalize_custom_topic_title(custom_topic_title)
    if topic_id is None and cleaned_custom_topic is None:
        raise TutorValidationError("Either topic_id or a non-empty custom_topic_title is required.")
    normalized_lang = _normalize_language_slug(language_slug)

    _require_student(db, student_id)
    if topic_id is not None:
        _require_active_topic_id(db, topic_id)
    if conversation_id is not None:
        get_conversation(db, student_id=student_id, conversation_id=conversation_id)

    concepts_json = _validate_and_serialize_confirmed_concepts(db, confirmed_concept_slugs)
    custom_labels_json = _serialize_custom_concept_labels(custom_concept_labels)

    lecture = GeneratedLecture(
        student_id=student_id,
        topic_id=topic_id,
        conversation_id=conversation_id,
        difficulty_level=difficulty_level,
        custom_topic_title=cleaned_custom_topic,
        language_slug=normalized_lang,
        detected_concept_slugs_json=concepts_json,
        custom_concept_labels_json=custom_labels_json,
        content_json=json.dumps(content, sort_keys=True),
        provenance_json=provenance.model_dump_json(),
    )
    with transaction_scope(db):
        db.add(lecture)
        db.flush()
    return lecture


def list_generated_lectures(
    db: Session,
    *,
    student_id: str,
    topic_id: str | None = None,
    conversation_id: str | None = None,
    difficulty_level: str | None = None,
) -> list[GeneratedLecture]:
    stmt = select(GeneratedLecture).where(GeneratedLecture.student_id == student_id)
    if topic_id is not None:
        stmt = stmt.where(GeneratedLecture.topic_id == topic_id)
    if conversation_id is not None:
        stmt = stmt.where(GeneratedLecture.conversation_id == conversation_id)
    if difficulty_level is not None:
        stmt = stmt.where(GeneratedLecture.difficulty_level == difficulty_level)
    stmt = stmt.order_by(GeneratedLecture.created_at.desc(), GeneratedLecture.id.desc())
    return list(db.execute(stmt).scalars().all())
