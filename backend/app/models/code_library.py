from datetime import datetime
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.student import new_uuid, utc_now


class CodeLibraryEntry(Base):
    __tablename__ = "code_library_entries"
    __table_args__ = (
        CheckConstraint(
            "language_slug IN ('python', 'cpp', 'java')",
            name="ck_code_library_language_slug",
        ),
        CheckConstraint(
            "length(cast(code as blob)) <= 32768",
            name="ck_code_library_code_size",
        ),
        Index("ix_code_library_student_lang", "student_id", "language_slug"),
        Index("ix_code_library_student_updated", "student_id", "updated_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    student_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("students.id", ondelete="RESTRICT"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    language_slug: Mapped[str] = mapped_column(String(16), nullable=False)
    code: Mapped[str] = mapped_column(Text, nullable=False)
    tags_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    topic_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("topics.id", ondelete="SET NULL"), nullable=True
    )
    concept_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("concepts.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    student = relationship("Student", foreign_keys=[student_id])
    topic = relationship("Topic", foreign_keys=[topic_id])
    concept = relationship("Concept", foreign_keys=[concept_id])
