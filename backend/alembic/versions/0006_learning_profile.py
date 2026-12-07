"""Add persistent learning profile tables

Revision ID: 0006_learning_profile
Revises: 0005_ai_tutor_chats
Create Date: 2026-12-07 16:30:00.000000
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0006_learning_profile"
down_revision: Union[str, None] = "0005_ai_tutor_chats"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "derived_evidence",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("source_event_id", sa.String(length=36), nullable=False),
        sa.Column("student_id", sa.String(length=36), nullable=False),
        sa.Column("concept_id", sa.String(length=36), nullable=True),
        sa.Column("topic_id", sa.String(length=36), nullable=True),
        sa.Column("language_slug", sa.String(length=32), nullable=True),
        sa.Column("skill_dimension", sa.String(length=64), nullable=False),
        sa.Column("classification", sa.String(length=64), nullable=False),
        sa.Column("weight", sa.Float(), nullable=False),
        sa.Column("confidence_status", sa.String(length=32), nullable=False),
        sa.Column("rule_version", sa.String(length=32), nullable=False),
        sa.Column("superseded_by_evidence_id", sa.String(length=36), nullable=True),
        sa.Column("explanation_text", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["concept_id"], ["concepts.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["source_event_id"], ["learning_events.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["superseded_by_evidence_id"], ["derived_evidence.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["topic_id"], ["topics.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "source_event_id",
            "rule_version",
            "skill_dimension",
            "classification",
            name="uq_derived_evidence_idemp",
        ),
    )
    op.create_index("ix_derived_evidence_student_concept", "derived_evidence", ["student_id", "concept_id"])
    op.create_index("ix_derived_evidence_student_dim", "derived_evidence", ["student_id", "skill_dimension"])

    op.create_table(
        "learning_profiles",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("student_id", sa.String(length=36), nullable=False),
        sa.Column("overall_progress_pct", sa.Float(), nullable=False),
        sa.Column("theoretical_score", sa.Float(), nullable=False),
        sa.Column("practical_score", sa.Float(), nullable=False),
        sa.Column("confidence_level", sa.String(length=16), nullable=False),
        sa.Column("derivation_status", sa.String(length=16), nullable=False),
        sa.Column("derivation_error", sa.Text(), nullable=True),
        sa.Column("rule_version", sa.String(length=32), nullable=False),
        sa.Column("last_derived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "confidence_level IN ('low', 'medium', 'high')",
            name="ck_learning_profiles_confidence_level",
        ),
        sa.CheckConstraint(
            "derivation_status IN ('idle', 'pending', 'completed', 'failed')",
            name="ck_learning_profiles_derivation_status",
        ),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("student_id"),
    )

    op.create_table(
        "concept_mastery_records",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("student_id", sa.String(length=36), nullable=False),
        sa.Column("concept_id", sa.String(length=36), nullable=False),
        sa.Column("language_slug", sa.String(length=32), nullable=True),
        sa.Column("mastery_state", sa.String(length=32), nullable=False),
        sa.Column("mastery_score", sa.Float(), nullable=False),
        sa.Column("confidence_score", sa.Float(), nullable=False),
        sa.Column("evidence_count", sa.Integer(), nullable=False),
        sa.Column("supporting_event_ids_json", sa.Text(), nullable=False),
        sa.Column("rule_version", sa.String(length=32), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "mastery_state IN ('insufficient_evidence', 'novice', 'developing', 'proficient', 'mastered')",
            name="ck_concept_mastery_state",
        ),
        sa.ForeignKeyConstraint(["concept_id"], ["concepts.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "student_id", "concept_id", "language_slug", name="uq_concept_mastery_student_concept_lang"
        ),
    )
    op.create_index("ix_concept_mastery_student_state", "concept_mastery_records", ["student_id", "mastery_state"])

    op.create_table(
        "skill_dimension_profiles",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("student_id", sa.String(length=36), nullable=False),
        sa.Column("skill_dimension", sa.String(length=64), nullable=False),
        sa.Column("language_slug", sa.String(length=32), nullable=True),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("confidence_score", sa.Float(), nullable=False),
        sa.Column("evidence_count", sa.Integer(), nullable=False),
        sa.Column("rule_version", sa.String(length=32), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "student_id", "skill_dimension", "language_slug", name="uq_skill_dim_student_dim_lang"
        ),
    )

    op.create_table(
        "recurring_mistake_records",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("student_id", sa.String(length=36), nullable=False),
        sa.Column("concept_id", sa.String(length=36), nullable=True),
        sa.Column("language_slug", sa.String(length=32), nullable=True),
        sa.Column("mistake_key", sa.String(length=128), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("occurrence_count", sa.Integer(), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("supporting_event_ids_json", sa.Text(), nullable=False),
        sa.Column("rule_version", sa.String(length=32), nullable=False),
        sa.ForeignKeyConstraint(["concept_id"], ["concepts.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "student_id", "mistake_key", "language_slug", name="uq_recurring_mistake_student_key_lang"
        ),
    )

    op.create_table(
        "profile_snapshots",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("student_id", sa.String(length=36), nullable=False),
        sa.Column("snapshot_date", sa.DateTime(timezone=True), nullable=False),
        sa.Column("milestone_reason", sa.String(length=128), nullable=False),
        sa.Column("overall_progress_pct", sa.Float(), nullable=False),
        sa.Column("mastered_concepts_count", sa.Integer(), nullable=False),
        sa.Column("theoretical_score", sa.Float(), nullable=False),
        sa.Column("practical_score", sa.Float(), nullable=False),
        sa.Column("rule_version", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_profile_snapshots_student_date", "profile_snapshots", ["student_id", "snapshot_date"])


def downgrade() -> None:
    op.drop_index("ix_profile_snapshots_student_date", table_name="profile_snapshots")
    op.drop_table("profile_snapshots")
    op.drop_table("recurring_mistake_records")
    op.drop_table("skill_dimension_profiles")
    op.drop_index("ix_concept_mastery_student_state", table_name="concept_mastery_records")
    op.drop_table("concept_mastery_records")
    op.drop_table("learning_profiles")
    op.drop_index("ix_derived_evidence_student_dim", table_name="derived_evidence")
    op.drop_index("ix_derived_evidence_student_concept", table_name="derived_evidence")
    op.drop_table("derived_evidence")
