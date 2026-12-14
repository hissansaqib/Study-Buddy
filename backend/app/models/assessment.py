from datetime import datetime
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.student import new_uuid, utc_now


class AssessmentSession(Base):
    __tablename__ = "assessment_sessions"
    __table_args__ = (
        CheckConstraint(
            "assessment_mode IN ('mcq', 'output_prediction', 'practical')",
            name="ck_assessment_sessions_mode",
        ),
        CheckConstraint(
            "status IN ('in_progress', 'completed', 'abandoned', 'expired')",
            name="ck_assessment_sessions_status",
        ),
        CheckConstraint(
            "language_slug IS NULL OR language_slug IN ('python', 'cpp', 'java')",
            name="ck_assessment_sessions_language_slug",
        ),
        CheckConstraint(
            "difficulty_level IN ('beginner', 'intermediate', 'advanced')",
            name="ck_assessment_sessions_difficulty",
        ),
        CheckConstraint(
            "assessment_scope IN ('subtopic', 'topic', 'language_grand')",
            name="ck_assessment_sessions_scope",
        ),
        Index("ix_assessment_sessions_student_updated", "student_id", "updated_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    student_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("students.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    assessment_mode: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="in_progress")
    topic_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("topics.id", ondelete="RESTRICT"),
        nullable=True,
    )
    subtopic_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("subtopics.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    assessment_scope: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="topic",
        server_default="topic",
    )
    concept_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("concepts.id", ondelete="RESTRICT"),
        nullable=True,
    )
    conversation_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("topic_conversations.id", ondelete="SET NULL"),
        nullable=True,
    )
    language_slug: Mapped[str | None] = mapped_column(String(32), nullable=True)
    custom_topic_title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    difficulty_level: Mapped[str] = mapped_column(String(24), nullable=False, default="beginner")
    total_items: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    answered_items: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    correct_items: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    score_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    items: Mapped[list["AssessmentItem"]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="AssessmentItem.item_index",
    )
    attempts: Mapped[list["AssessmentAttempt"]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
    )


class AssessmentItem(Base):
    __tablename__ = "assessment_items"
    __table_args__ = (
        CheckConstraint(
            "item_type IN ('mcq', 'output_prediction', 'practical')",
            name="ck_assessment_items_type",
        ),
        CheckConstraint(
            "source_type IN ('canonical', 'ai_generated')",
            name="ck_assessment_items_source_type",
        ),
        CheckConstraint(
            "language_slug IS NULL OR language_slug IN ('python', 'cpp', 'java')",
            name="ck_assessment_items_language_slug",
        ),
        UniqueConstraint("session_id", "item_index", name="uq_assessment_items_session_index"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    session_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("assessment_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    item_index: Mapped[int] = mapped_column(Integer, nullable=False)
    item_type: Mapped[str] = mapped_column(String(32), nullable=False)
    source_type: Mapped[str] = mapped_column(String(24), nullable=False)
    content_item_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("content_items.id", ondelete="RESTRICT"),
        nullable=True,
    )
    content_version_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("content_versions.id", ondelete="RESTRICT"),
        nullable=True,
    )
    topic_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("topics.id", ondelete="RESTRICT"),
        nullable=True,
    )
    subtopic_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("subtopics.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    concept_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("concepts.id", ondelete="RESTRICT"),
        nullable=True,
    )
    language_slug: Mapped[str | None] = mapped_column(String(32), nullable=True)
    prompt_text: Mapped[str] = mapped_column(Text, nullable=False)
    code_snippet: Mapped[str | None] = mapped_column(Text, nullable=True)
    options_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    expected_answer_json: Mapped[str] = mapped_column(Text, nullable=False)
    explanation_text: Mapped[str] = mapped_column(Text, nullable=False)
    misconception_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    provenance_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    session: Mapped["AssessmentSession"] = relationship(back_populates="items")
    attempts: Mapped[list["AssessmentAttempt"]] = relationship(
        back_populates="item",
        cascade="all, delete-orphan",
        order_by="AssessmentAttempt.submitted_at",
    )

    @property
    def attempt(self) -> "AssessmentAttempt | None":
        return self.attempts[-1] if self.attempts else None


class AssessmentAttempt(Base):
    __tablename__ = "assessment_attempts"
    __table_args__ = (
        CheckConstraint(
            "outcome_status IN ('correct', 'incorrect', 'passed', 'failed', 'draft_unexecuted')",
            name="ck_assessment_attempts_outcome",
        ),
        UniqueConstraint("student_id", "idempotency_key", name="uq_assessment_attempts_student_idemp"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    session_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("assessment_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    item_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("assessment_items.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    student_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("students.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    submitted_answer_json: Mapped[str] = mapped_column(Text, nullable=False)
    is_correct: Mapped[bool] = mapped_column(Boolean, nullable=False)
    outcome_status: Mapped[str] = mapped_column(String(24), nullable=False)
    feedback_text: Mapped[str] = mapped_column(Text, nullable=False)
    learning_event_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("learning_events.id", ondelete="SET NULL"),
        nullable=True,
    )
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    session: Mapped["AssessmentSession"] = relationship(back_populates="attempts")
    item: Mapped["AssessmentItem"] = relationship(back_populates="attempts")
