"""Add recommendations table

Revision ID: 0007_recommendations
Revises: 0006_learning_profile
Create Date: 2026-12-07 17:00:00.000000
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0007_recommendations"
down_revision: Union[str, None] = "0006_learning_profile"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "recommendations",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("student_id", sa.String(length=36), nullable=False),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("target_type", sa.String(length=32), nullable=False),
        sa.Column("target_id", sa.String(length=36), nullable=True),
        sa.Column("target_slug", sa.String(length=120), nullable=False),
        sa.Column("language_slug", sa.String(length=32), nullable=True),
        sa.Column("activity_type", sa.String(length=32), nullable=False),
        sa.Column("recommended_difficulty", sa.String(length=32), nullable=False),
        sa.Column("priority_score", sa.Float(), nullable=False),
        sa.Column("rule_id", sa.String(length=64), nullable=False),
        sa.Column("rule_version", sa.String(length=32), nullable=False),
        sa.Column("reason_summary", sa.Text(), nullable=False),
        sa.Column("evidence_refs_json", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("deferred_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "category IN ('remediation', 'progression', 'balance', 'revision', 'cold_start')",
            name="ck_recommendations_category",
        ),
        sa.CheckConstraint(
            "target_type IN ('topic', 'concept', 'activity', 'revision')",
            name="ck_recommendations_target_type",
        ),
        sa.CheckConstraint(
            "recommended_difficulty IN ('beginner', 'intermediate', 'advanced')",
            name="ck_recommendations_difficulty",
        ),
        sa.CheckConstraint(
            "status IN ('active', 'accepted', 'dismissed', 'deferred', 'completed', 'expired')",
            name="ck_recommendations_status",
        ),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_recommendations_student_status", "recommendations", ["student_id", "status"], unique=False)
    op.create_index("ix_recommendations_student_created", "recommendations", ["student_id", "created_at"], unique=False)
    op.create_index(
        "ix_recommendations_dedup_lookup",
        "recommendations",
        ["student_id", "target_type", "target_slug", "language_slug", "activity_type"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_recommendations_dedup_lookup", table_name="recommendations")
    op.drop_index("ix_recommendations_student_created", table_name="recommendations")
    op.drop_index("ix_recommendations_student_status", table_name="recommendations")
    op.drop_table("recommendations")
