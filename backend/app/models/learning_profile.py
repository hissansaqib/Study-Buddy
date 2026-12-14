from datetime import datetime
from sqlalchemy import (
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


class DerivedEvidence(Base):
    __tablename__ = "derived_evidence"
    __table_args__ = (
        UniqueConstraint(
            "source_event_id",
            "rule_version",
            "skill_dimension",
            "classification",
            name="uq_derived_evidence_idemp",
        ),
        Index("ix_derived_evidence_student_concept", "student_id", "concept_id"),
        Index("ix_derived_evidence_student_dim", "student_id", "skill_dimension"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    source_event_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("learning_events.id", ondelete="RESTRICT"), nullable=False
    )
    student_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("students.id", ondelete="RESTRICT"), nullable=False
    )
    concept_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("concepts.id", ondelete="RESTRICT"), nullable=True
    )
    topic_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("topics.id", ondelete="RESTRICT"), nullable=True
    )
    language_slug: Mapped[str | None] = mapped_column(String(32), nullable=True)
    skill_dimension: Mapped[str] = mapped_column(String(64), nullable=False)
    classification: Mapped[str] = mapped_column(String(64), nullable=False)
    weight: Mapped[float] = mapped_column(Float, nullable=False)
    confidence_status: Mapped[str] = mapped_column(String(32), nullable=False)
    rule_version: Mapped[str] = mapped_column(String(32), nullable=False, default="v1")
    superseded_by_evidence_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("derived_evidence.id", ondelete="SET NULL"), nullable=True
    )
    explanation_text: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    source_event = relationship("LearningEvent", foreign_keys=[source_event_id])
    student = relationship("Student", foreign_keys=[student_id])


class LearningProfile(Base):
    __tablename__ = "learning_profiles"
    __table_args__ = (
        CheckConstraint(
            "confidence_level IN ('low', 'medium', 'high')",
            name="ck_learning_profiles_confidence_level",
        ),
        CheckConstraint(
            "derivation_status IN ('idle', 'pending', 'completed', 'failed')",
            name="ck_learning_profiles_derivation_status",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    student_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("students.id", ondelete="RESTRICT"), nullable=False, unique=True
    )
    overall_progress_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    theoretical_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    practical_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    confidence_level: Mapped[str] = mapped_column(String(16), nullable=False, default="low")
    derivation_status: Mapped[str] = mapped_column(String(16), nullable=False, default="idle")
    derivation_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    rule_version: Mapped[str] = mapped_column(String(32), nullable=False, default="v1")
    last_derived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    student = relationship("Student", foreign_keys=[student_id])


class ConceptMasteryRecord(Base):
    __tablename__ = "concept_mastery_records"
    __table_args__ = (
        UniqueConstraint("student_id", "concept_id", "language_slug", name="uq_concept_mastery_student_concept_lang"),
        Index("ix_concept_mastery_student_state", "student_id", "mastery_state"),
        CheckConstraint(
            "mastery_state IN ('insufficient_evidence', 'novice', 'developing', 'proficient', 'mastered')",
            name="ck_concept_mastery_state",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    student_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("students.id", ondelete="RESTRICT"), nullable=False
    )
    concept_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("concepts.id", ondelete="RESTRICT"), nullable=False
    )
    language_slug: Mapped[str | None] = mapped_column(String(32), nullable=True)
    mastery_state: Mapped[str] = mapped_column(String(32), nullable=False, default="insufficient_evidence")
    mastery_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    confidence_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    evidence_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    supporting_event_ids_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    rule_version: Mapped[str] = mapped_column(String(32), nullable=False, default="v1")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    student = relationship("Student", foreign_keys=[student_id])
    concept = relationship("Concept", foreign_keys=[concept_id])


class SkillDimensionProfile(Base):
    __tablename__ = "skill_dimension_profiles"
    __table_args__ = (
        UniqueConstraint("student_id", "skill_dimension", "language_slug", name="uq_skill_dim_student_dim_lang"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    student_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("students.id", ondelete="RESTRICT"), nullable=False
    )
    skill_dimension: Mapped[str] = mapped_column(String(64), nullable=False)
    language_slug: Mapped[str | None] = mapped_column(String(32), nullable=True)
    score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    confidence_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    evidence_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rule_version: Mapped[str] = mapped_column(String(32), nullable=False, default="v1")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    student = relationship("Student", foreign_keys=[student_id])


class RecurringMistakeRecord(Base):
    __tablename__ = "recurring_mistake_records"
    __table_args__ = (
        UniqueConstraint("student_id", "mistake_key", "language_slug", name="uq_recurring_mistake_student_key_lang"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    student_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("students.id", ondelete="RESTRICT"), nullable=False
    )
    concept_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("concepts.id", ondelete="RESTRICT"), nullable=True
    )
    language_slug: Mapped[str | None] = mapped_column(String(32), nullable=True)
    mistake_key: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    occurrence_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    supporting_event_ids_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    rule_version: Mapped[str] = mapped_column(String(32), nullable=False, default="v1")

    student = relationship("Student", foreign_keys=[student_id])
    concept = relationship("Concept", foreign_keys=[concept_id])


class ProfileSnapshot(Base):
    __tablename__ = "profile_snapshots"
    __table_args__ = (
        Index("ix_profile_snapshots_student_date", "student_id", "snapshot_date"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    student_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("students.id", ondelete="RESTRICT"), nullable=False
    )
    snapshot_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    milestone_reason: Mapped[str] = mapped_column(String(128), nullable=False)
    overall_progress_pct: Mapped[float] = mapped_column(Float, nullable=False)
    mastered_concepts_count: Mapped[int] = mapped_column(Integer, nullable=False)
    theoretical_score: Mapped[float] = mapped_column(Float, nullable=False)
    practical_score: Mapped[float] = mapped_column(Float, nullable=False)
    rule_version: Mapped[str] = mapped_column(String(32), nullable=False, default="v1")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    student = relationship("Student", foreign_keys=[student_id])


class SubtopicMasteryRecord(Base):
    __tablename__ = "subtopic_mastery_records"
    __table_args__ = (
        UniqueConstraint("student_id", "subtopic_id", name="uq_subtopic_mastery_student_subtopic"),
        CheckConstraint("language_slug IN ('python', 'cpp', 'java')", name="ck_subtopic_mastery_language"),
        CheckConstraint("theory_score >= 0.0 AND theory_score <= 30.0", name="ck_subtopic_mastery_theory_score"),
        CheckConstraint(
            "theory_source IN ('none', 'self_declared', 'chat_studied', 'chat_and_declared')",
            name="ck_subtopic_mastery_theory_source",
        ),
        CheckConstraint(
            "mcq_beginner_ratio >= 0.0 AND mcq_beginner_ratio <= 1.0",
            name="ck_subtopic_mastery_mcq_beg",
        ),
        CheckConstraint(
            "mcq_intermediate_ratio >= 0.0 AND mcq_intermediate_ratio <= 1.0",
            name="ck_subtopic_mastery_mcq_int",
        ),
        CheckConstraint(
            "mcq_advanced_ratio >= 0.0 AND mcq_advanced_ratio <= 1.0",
            name="ck_subtopic_mastery_mcq_adv",
        ),
        CheckConstraint(
            "coding_beginner_ratio >= 0.0 AND coding_beginner_ratio <= 1.0",
            name="ck_subtopic_mastery_code_beg",
        ),
        CheckConstraint(
            "coding_intermediate_ratio >= 0.0 AND coding_intermediate_ratio <= 1.0",
            name="ck_subtopic_mastery_code_int",
        ),
        CheckConstraint(
            "coding_advanced_ratio >= 0.0 AND coding_advanced_ratio <= 1.0",
            name="ck_subtopic_mastery_code_adv",
        ),
        CheckConstraint("mcq_score >= 0.0 AND mcq_score <= 70.0", name="ck_subtopic_mastery_mcq_score"),
        CheckConstraint("coding_score >= 0.0 AND coding_score <= 70.0", name="ck_subtopic_mastery_coding_score"),
        CheckConstraint("total_percent >= 0.0 AND total_percent <= 100.0", name="ck_subtopic_mastery_total_pct"),
        CheckConstraint("chat_turns_count >= 0", name="ck_subtopic_mastery_chat_turns"),
        CheckConstraint("mcq_attempts_count >= 0", name="ck_subtopic_mastery_mcq_attempts"),
        CheckConstraint("coding_attempts_count >= 0", name="ck_subtopic_mastery_coding_attempts"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    student_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("students.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    subtopic_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("subtopics.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    language_slug: Mapped[str] = mapped_column(String(32), nullable=False)
    theory_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0, server_default="0.0")
    theory_source: Mapped[str] = mapped_column(String(32), nullable=False, default="none", server_default="none")
    mcq_beginner_ratio: Mapped[float] = mapped_column(Float, nullable=False, default=0.0, server_default="0.0")
    mcq_intermediate_ratio: Mapped[float] = mapped_column(Float, nullable=False, default=0.0, server_default="0.0")
    mcq_advanced_ratio: Mapped[float] = mapped_column(Float, nullable=False, default=0.0, server_default="0.0")
    coding_beginner_ratio: Mapped[float] = mapped_column(Float, nullable=False, default=0.0, server_default="0.0")
    coding_intermediate_ratio: Mapped[float] = mapped_column(Float, nullable=False, default=0.0, server_default="0.0")
    coding_advanced_ratio: Mapped[float] = mapped_column(Float, nullable=False, default=0.0, server_default="0.0")
    mcq_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0, server_default="0.0")
    coding_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0, server_default="0.0")
    total_percent: Mapped[float] = mapped_column(Float, nullable=False, default=0.0, server_default="0.0")
    chat_turns_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    mcq_attempts_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    coding_attempts_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    last_activity_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    student = relationship("Student", foreign_keys=[student_id])
    subtopic = relationship("Subtopic", foreign_keys=[subtopic_id])
