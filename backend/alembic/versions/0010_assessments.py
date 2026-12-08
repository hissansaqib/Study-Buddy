"""Add assessment sessions, items, and attempts tables

Revision ID: 0010_assessments
Revises: 0009_open_topic_workspace
Create Date: 2026-12-08 11:00:00.000000
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0010_assessments"
down_revision: Union[str, None] = "0009_open_topic_workspace"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "assessment_sessions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("student_id", sa.String(length=36), nullable=False),
        sa.Column("assessment_mode", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("topic_id", sa.String(length=36), nullable=True),
        sa.Column("concept_id", sa.String(length=36), nullable=True),
        sa.Column("conversation_id", sa.String(length=36), nullable=True),
        sa.Column("language_slug", sa.String(length=32), nullable=True),
        sa.Column("custom_topic_title", sa.String(length=200), nullable=True),
        sa.Column("difficulty_level", sa.String(length=24), nullable=False),
        sa.Column("total_items", sa.Integer(), nullable=False),
        sa.Column("answered_items", sa.Integer(), nullable=False),
        sa.Column("correct_items", sa.Integer(), nullable=False),
        sa.Column("score_pct", sa.Float(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "assessment_mode IN ('mcq', 'output_prediction', 'practical')",
            name="ck_assessment_sessions_mode",
        ),
        sa.CheckConstraint(
            "status IN ('in_progress', 'completed', 'abandoned', 'expired')",
            name="ck_assessment_sessions_status",
        ),
        sa.CheckConstraint(
            "language_slug IS NULL OR language_slug IN ('python', 'cpp')",
            name="ck_assessment_sessions_language_slug",
        ),
        sa.CheckConstraint(
            "difficulty_level IN ('beginner', 'intermediate', 'advanced')",
            name="ck_assessment_sessions_difficulty",
        ),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["topic_id"], ["topics.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["concept_id"], ["concepts.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["conversation_id"], ["topic_conversations.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_assessment_sessions_student_id", "assessment_sessions", ["student_id"], unique=False)
    op.create_index(
        "ix_assessment_sessions_student_updated",
        "assessment_sessions",
        ["student_id", "updated_at"],
        unique=False,
    )

    op.create_table(
        "assessment_items",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("session_id", sa.String(length=36), nullable=False),
        sa.Column("item_index", sa.Integer(), nullable=False),
        sa.Column("item_type", sa.String(length=32), nullable=False),
        sa.Column("source_type", sa.String(length=24), nullable=False),
        sa.Column("content_item_id", sa.String(length=36), nullable=True),
        sa.Column("content_version_id", sa.String(length=36), nullable=True),
        sa.Column("topic_id", sa.String(length=36), nullable=True),
        sa.Column("concept_id", sa.String(length=36), nullable=True),
        sa.Column("language_slug", sa.String(length=32), nullable=True),
        sa.Column("prompt_text", sa.Text(), nullable=False),
        sa.Column("code_snippet", sa.Text(), nullable=True),
        sa.Column("options_json", sa.Text(), nullable=True),
        sa.Column("expected_answer_json", sa.Text(), nullable=False),
        sa.Column("explanation_text", sa.Text(), nullable=False),
        sa.Column("misconception_note", sa.Text(), nullable=True),
        sa.Column("provenance_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("item_type IN ('mcq', 'output_prediction')", name="ck_assessment_items_type"),
        sa.CheckConstraint("source_type IN ('canonical', 'ai_generated')", name="ck_assessment_items_source_type"),
        sa.CheckConstraint(
            "language_slug IS NULL OR language_slug IN ('python', 'cpp')",
            name="ck_assessment_items_language_slug",
        ),
        sa.ForeignKeyConstraint(["session_id"], ["assessment_sessions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["content_item_id"], ["content_items.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["content_version_id"], ["content_versions.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["topic_id"], ["topics.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["concept_id"], ["concepts.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("session_id", "item_index", name="uq_assessment_items_session_index"),
    )
    op.create_index("ix_assessment_items_session_id", "assessment_items", ["session_id"], unique=False)

    op.create_table(
        "assessment_attempts",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("session_id", sa.String(length=36), nullable=False),
        sa.Column("item_id", sa.String(length=36), nullable=False),
        sa.Column("student_id", sa.String(length=36), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("payload_hash", sa.String(length=64), nullable=False),
        sa.Column("submitted_answer_json", sa.Text(), nullable=False),
        sa.Column("is_correct", sa.Boolean(), nullable=False),
        sa.Column("outcome_status", sa.String(length=24), nullable=False),
        sa.Column("feedback_text", sa.Text(), nullable=False),
        sa.Column("learning_event_id", sa.String(length=36), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("outcome_status IN ('correct', 'incorrect')", name="ck_assessment_attempts_outcome"),
        sa.ForeignKeyConstraint(["session_id"], ["assessment_sessions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["item_id"], ["assessment_items.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["learning_event_id"], ["learning_events.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("student_id", "idempotency_key", name="uq_assessment_attempts_student_idemp"),
        sa.UniqueConstraint("session_id", "item_id", name="uq_assessment_attempts_session_item"),
    )
    op.create_index("ix_assessment_attempts_session_id", "assessment_attempts", ["session_id"], unique=False)
    op.create_index("ix_assessment_attempts_item_id", "assessment_attempts", ["item_id"], unique=False)
    op.create_index("ix_assessment_attempts_student_id", "assessment_attempts", ["student_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_assessment_attempts_student_id", table_name="assessment_attempts")
    op.drop_index("ix_assessment_attempts_item_id", table_name="assessment_attempts")
    op.drop_index("ix_assessment_attempts_session_id", table_name="assessment_attempts")
    op.drop_table("assessment_attempts")

    op.drop_index("ix_assessment_items_session_id", table_name="assessment_items")
    op.drop_table("assessment_items")

    op.drop_index("ix_assessment_sessions_student_updated", table_name="assessment_sessions")
    op.drop_index("ix_assessment_sessions_student_id", table_name="assessment_sessions")
    op.drop_table("assessment_sessions")
