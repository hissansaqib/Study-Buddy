"""Add conversation_tags join table and general_category on topic_conversations

Revision ID: 0015_conversation_tags_and_categories
Revises: 0014_curriculum_mastery_engine
Create Date: 2026-12-14 20:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0015_conversation_tags_and_categories"
down_revision: Union[str, None] = "0014_curriculum_mastery_engine"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "conversation_tags",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("conversation_id", sa.String(length=36), nullable=False),
        sa.Column("language_slug", sa.String(length=32), nullable=True),
        sa.Column("topic_id", sa.String(length=36), nullable=True),
        sa.Column("subtopic_id", sa.String(length=36), nullable=True),
        sa.Column("concept_id", sa.String(length=36), nullable=True),
        sa.Column("confidence", sa.Float(), server_default="1.0", nullable=False),
        sa.Column("source", sa.String(length=32), server_default="auto", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "language_slug IS NULL OR language_slug IN ('python', 'cpp', 'java')",
            name="ck_conversation_tags_language_slug",
        ),
        sa.CheckConstraint(
            "confidence >= 0.0 AND confidence <= 1.0",
            name="ck_conversation_tags_confidence",
        ),
        sa.CheckConstraint(
            "source IN ('auto', 'manual', 'prerequisite')",
            name="ck_conversation_tags_source",
        ),
        sa.ForeignKeyConstraint(["conversation_id"], ["topic_conversations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["topic_id"], ["topics.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["subtopic_id"], ["subtopics.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["concept_id"], ["concepts.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "conversation_id",
            "topic_id",
            "subtopic_id",
            name="uq_conversation_tags_conv_topic_subtopic",
        ),
    )
    op.create_index("ix_conversation_tags_conversation_id", "conversation_tags", ["conversation_id"], unique=False)
    op.create_index("ix_conversation_tags_language_slug", "conversation_tags", ["language_slug"], unique=False)
    op.create_index("ix_conversation_tags_topic_id", "conversation_tags", ["topic_id"], unique=False)
    op.create_index("ix_conversation_tags_subtopic_id", "conversation_tags", ["subtopic_id"], unique=False)
    op.create_index("ix_conversation_tags_concept_id", "conversation_tags", ["concept_id"], unique=False)

    with op.batch_alter_table("topic_conversations", recreate="always") as batch_op:
        batch_op.add_column(sa.Column("general_category", sa.String(length=64), nullable=True))
        batch_op.create_index("ix_topic_conversations_general_category", ["general_category"], unique=False)
        batch_op.create_check_constraint(
            "ck_topic_conversations_general_category",
            "general_category IS NULL OR general_category IN ("
            "'Lab & Assignment', 'Debugging & Code Review', 'Algorithms & Problem Solving', "
            "'Databases & SQL', 'Systems & CS Fundamentals', 'General Programming')",
        )


def downgrade() -> None:
    conn = op.get_bind()
    tag_count = int(conn.execute(sa.text("SELECT COUNT(*) FROM conversation_tags")).scalar() or 0)
    cat_count = int(
        conn.execute(
            sa.text("SELECT COUNT(*) FROM topic_conversations WHERE general_category IS NOT NULL")
        ).scalar()
        or 0
    )
    if tag_count > 0 or cat_count > 0:
        raise RuntimeError(
            "Cannot downgrade 0015_conversation_tags_and_categories while conversation_tags rows or "
            "non-null general_category values exist "
            f"(conversation_tags={tag_count}, topic_conversations.general_category={cat_count})."
        )

    with op.batch_alter_table("topic_conversations", recreate="always") as batch_op:
        batch_op.drop_constraint("ck_topic_conversations_general_category", type_="check")
        batch_op.drop_index("ix_topic_conversations_general_category")
        batch_op.drop_column("general_category")

    op.drop_index("ix_conversation_tags_concept_id", table_name="conversation_tags")
    op.drop_index("ix_conversation_tags_subtopic_id", table_name="conversation_tags")
    op.drop_index("ix_conversation_tags_topic_id", table_name="conversation_tags")
    op.drop_index("ix_conversation_tags_language_slug", table_name="conversation_tags")
    op.drop_index("ix_conversation_tags_conversation_id", table_name="conversation_tags")
    op.drop_table("conversation_tags")
