from datetime import datetime
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.student import new_uuid, utc_now


class Recommendation(Base):
    __tablename__ = "recommendations"
    __table_args__ = (
        CheckConstraint(
            "category IN ('remediation', 'progression', 'balance', 'revision', 'cold_start')",
            name="ck_recommendations_category",
        ),
        CheckConstraint(
            "target_type IN ('topic', 'concept', 'activity', 'revision')",
            name="ck_recommendations_target_type",
        ),
        CheckConstraint(
            "recommended_difficulty IN ('beginner', 'intermediate', 'advanced')",
            name="ck_recommendations_difficulty",
        ),
        CheckConstraint(
            "status IN ('active', 'accepted', 'dismissed', 'deferred', 'completed', 'expired')",
            name="ck_recommendations_status",
        ),
        Index("ix_recommendations_student_status", "student_id", "status"),
        Index("ix_recommendations_student_created", "student_id", "created_at"),
        Index(
            "ix_recommendations_dedup_lookup",
            "student_id",
            "target_type",
            "target_slug",
            "language_slug",
            "activity_type",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    student_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("students.id", ondelete="RESTRICT"), nullable=False
    )
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    target_type: Mapped[str] = mapped_column(String(32), nullable=False)
    target_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    target_slug: Mapped[str] = mapped_column(String(120), nullable=False)
    language_slug: Mapped[str | None] = mapped_column(String(32), nullable=True)
    activity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    recommended_difficulty: Mapped[str] = mapped_column(String(32), nullable=False, default="beginner")
    priority_score: Mapped[float] = mapped_column(Float, nullable=False)
    rule_id: Mapped[str] = mapped_column(String(64), nullable=False)
    rule_version: Mapped[str] = mapped_column(String(32), nullable=False, default="v1")
    reason_summary: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_refs_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    deferred_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    student = relationship("Student", foreign_keys=[student_id])
