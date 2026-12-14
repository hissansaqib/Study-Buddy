from datetime import datetime
from sqlalchemy import CheckConstraint, DateTime, Float, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base
from app.models.student import new_uuid, utc_now

GENERAL_CATEGORIES: tuple[str, ...] = (
    "Lab & Assignment",
    "Debugging & Code Review",
    "Algorithms & Problem Solving",
    "Databases & SQL",
    "Systems & CS Fundamentals",
    "General Programming",
)


class TopicConversation(Base):
    __tablename__ = "topic_conversations"
    __table_args__ = (
        CheckConstraint(
            "language_slug IS NULL OR language_slug IN ('python', 'cpp', 'java')",
            name="ck_topic_conversations_language_slug",
        ),
        CheckConstraint(
            "topic_id IS NOT NULL OR (custom_topic_title IS NOT NULL AND length(trim(custom_topic_title)) > 0) OR pdf_document_id IS NOT NULL",
            name="ck_topic_conversations_topic_or_custom",
        ),
        CheckConstraint(
            "general_category IS NULL OR general_category IN ("
            "'Lab & Assignment', 'Debugging & Code Review', 'Algorithms & Problem Solving', "
            "'Databases & SQL', 'Systems & CS Fundamentals', 'General Programming')",
            name="ck_topic_conversations_general_category",
        ),
        Index("ix_topic_conversations_student_topic_updated", "student_id", "topic_id", "updated_at"),
        Index("ix_topic_conversations_student_lang_updated", "student_id", "language_slug", "updated_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    student_id: Mapped[str] = mapped_column(String(36), ForeignKey("students.id", ondelete="RESTRICT"), nullable=False)
    topic_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("topics.id", ondelete="RESTRICT"), nullable=True
    )
    subtopic_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("subtopics.id", ondelete="SET NULL"), nullable=True, index=True
    )
    pdf_document_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("pdf_documents.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    custom_topic_title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    language_slug: Mapped[str | None] = mapped_column(String(32), nullable=True)
    general_category: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    detected_concept_slugs_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]", server_default="[]")
    custom_concept_labels_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]", server_default="[]")
    resolved_prerequisites_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]", server_default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)


class ConversationTag(Base):
    __tablename__ = "conversation_tags"
    __table_args__ = (
        CheckConstraint(
            "language_slug IS NULL OR language_slug IN ('python', 'cpp', 'java')",
            name="ck_conversation_tags_language_slug",
        ),
        CheckConstraint(
            "confidence >= 0.0 AND confidence <= 1.0",
            name="ck_conversation_tags_confidence",
        ),
        CheckConstraint(
            "source IN ('auto', 'manual', 'prerequisite')",
            name="ck_conversation_tags_source",
        ),
        UniqueConstraint(
            "conversation_id",
            "topic_id",
            "subtopic_id",
            name="uq_conversation_tags_conv_topic_subtopic",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    conversation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("topic_conversations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    language_slug: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    topic_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("topics.id", ondelete="SET NULL"), nullable=True, index=True
    )
    subtopic_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("subtopics.id", ondelete="SET NULL"), nullable=True, index=True
    )
    concept_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("concepts.id", ondelete="SET NULL"), nullable=True, index=True
    )
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=1.0, server_default="1.0")
    source: Mapped[str] = mapped_column(String(32), nullable=False, default="auto", server_default="auto")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


class TopicMessage(Base):
    __tablename__ = "topic_messages"
    __table_args__ = (
        CheckConstraint("role IN ('user', 'assistant')", name="ck_topic_messages_role"),
        Index("ix_topic_messages_conv_created_id", "conversation_id", "created_at", "id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    conversation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("topic_conversations.id", ondelete="RESTRICT"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    provenance_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


class TopicConversationSummary(Base):
    __tablename__ = "topic_conversation_summaries"
    __table_args__ = (
        Index("ix_topic_conv_summaries_conv_created_id", "conversation_id", "created_at", "id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    conversation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("topic_conversations.id", ondelete="RESTRICT"), nullable=False
    )
    summary_text: Mapped[str] = mapped_column(Text, nullable=False)
    provenance_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


class GeneratedLecture(Base):
    __tablename__ = "generated_lectures"
    __table_args__ = (
        CheckConstraint(
            "difficulty_level IN ('beginner', 'intermediate', 'advanced')",
            name="ck_generated_lectures_difficulty",
        ),
        CheckConstraint(
            "language_slug IS NULL OR language_slug IN ('python', 'cpp', 'java')",
            name="ck_generated_lectures_language_slug",
        ),
        CheckConstraint(
            "topic_id IS NOT NULL OR (custom_topic_title IS NOT NULL AND length(trim(custom_topic_title)) > 0)",
            name="ck_generated_lectures_topic_or_custom",
        ),
        Index(
            "ix_generated_lectures_student_topic_diff_created",
            "student_id",
            "topic_id",
            "difficulty_level",
            "created_at",
        ),
        Index("ix_generated_lectures_conversation_created", "conversation_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    student_id: Mapped[str] = mapped_column(String(36), ForeignKey("students.id", ondelete="RESTRICT"), nullable=False)
    topic_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("topics.id", ondelete="RESTRICT"), nullable=True
    )
    conversation_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("topic_conversations.id", ondelete="SET NULL"), nullable=True
    )
    difficulty_level: Mapped[str] = mapped_column(String(32), nullable=False)
    custom_topic_title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    language_slug: Mapped[str | None] = mapped_column(String(32), nullable=True)
    detected_concept_slugs_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]", server_default="[]")
    custom_concept_labels_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]", server_default="[]")
    content_json: Mapped[str] = mapped_column(Text, nullable=False)
    provenance_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
