import json
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import transaction_scope
from app.models.ai_tutor import (
    GeneratedLecture,
    TopicConversation,
    TopicConversationSummary,
    TopicMessage,
)
from app.models.curriculum import Topic
from app.models.student import Student, utc_now
from app.schemas.ai import AIProvenance


class TutorNotFoundError(LookupError):
    """Raised when a student, topic, or conversation is not found or not owned by the student."""


class TutorValidationError(ValueError):
    """Raised when message role, content, or difficulty_level is invalid."""


def _require_student_and_topic(db: Session, student_id: str, topic_id: str) -> None:
    if db.execute(select(Student.id).where(Student.id == student_id)).scalar_one_or_none() is None:
        raise TutorNotFoundError("Student not found.")
    if db.execute(select(Topic.id).where(Topic.id == topic_id, Topic.is_active.is_(True))).scalar_one_or_none() is None:
        raise TutorNotFoundError("Active topic not found.")


def create_conversation(db: Session, *, student_id: str, topic_id: str, title: str) -> TopicConversation:
    cleaned_title = title.strip()
    if not cleaned_title:
        raise TutorValidationError("Conversation title cannot be empty.")
    _require_student_and_topic(db, student_id, topic_id)
    conv = TopicConversation(student_id=student_id, topic_id=topic_id, title=cleaned_title)
    with transaction_scope(db):
        db.add(conv)
        db.flush()
    return conv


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


def list_conversations(
    db: Session,
    *,
    student_id: str,
    topic_id: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[TopicConversation]:
    stmt = select(TopicConversation).where(TopicConversation.student_id == student_id)
    if topic_id is not None:
        stmt = stmt.where(TopicConversation.topic_id == topic_id)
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
    topic_id: str,
    difficulty_level: str,
    content: dict,
    provenance: AIProvenance,
) -> GeneratedLecture:
    if difficulty_level not in ("beginner", "intermediate", "advanced"):
        raise TutorValidationError("Invalid difficulty_level.")
    _require_student_and_topic(db, student_id, topic_id)
    lecture = GeneratedLecture(
        student_id=student_id,
        topic_id=topic_id,
        difficulty_level=difficulty_level,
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
    topic_id: str,
    difficulty_level: str | None = None,
) -> list[GeneratedLecture]:
    stmt = select(GeneratedLecture).where(
        GeneratedLecture.student_id == student_id,
        GeneratedLecture.topic_id == topic_id,
    )
    if difficulty_level is not None:
        stmt = stmt.where(GeneratedLecture.difficulty_level == difficulty_level)
    stmt = stmt.order_by(GeneratedLecture.created_at.desc(), GeneratedLecture.id.desc())
    return list(db.execute(stmt).scalars().all())
