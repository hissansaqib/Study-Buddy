from datetime import datetime
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base
from app.models.student import new_uuid, utc_now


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
    detected_concept_slugs_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]", server_default="[]")
    custom_concept_labels_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]", server_default="[]")
    resolved_prerequisites_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]", server_default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)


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
