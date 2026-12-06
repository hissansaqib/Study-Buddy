from datetime import datetime
from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base
from app.models.student import new_uuid, utc_now


class LearningEvent(Base):
    __tablename__ = "learning_events"
    __table_args__ = (
        UniqueConstraint("student_id", "idempotency_key", name="uq_learning_events_student_idemp"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    student_id: Mapped[str] = mapped_column(String(36), ForeignKey("students.id", ondelete="RESTRICT"), nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    schema_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    source_module: Mapped[str] = mapped_column(String(64), nullable=False)
    evidence_origin: Mapped[str] = mapped_column(String(32), nullable=False)

    subject_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("subjects.id", ondelete="RESTRICT"), nullable=True)
    topic_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("topics.id", ondelete="RESTRICT"), nullable=True)
    subtopic_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("subtopics.id", ondelete="RESTRICT"), nullable=True)
    concept_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("concepts.id", ondelete="RESTRICT"), nullable=True)
    learning_objective_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("learning_objectives.id", ondelete="RESTRICT"), nullable=True
    )
    language_slug: Mapped[str | None] = mapped_column(String(32), nullable=True)
    content_item_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("content_items.id", ondelete="RESTRICT"), nullable=True)
    content_version_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("content_versions.id", ondelete="RESTRICT"), nullable=True
    )
    session_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    outcome_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    details_json: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_json: Mapped[str | None] = mapped_column(Text, nullable=True)
