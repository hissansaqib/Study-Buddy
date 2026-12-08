"""Add open-topic descriptors and conversation linkage to tutor tables

Revision ID: 0009_open_topic_workspace
Revises: 0008_code_library
Create Date: 2026-12-08 10:00:00.000000
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0009_open_topic_workspace"
down_revision: Union[str, None] = "0008_code_library"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("topic_conversations", recreate="always") as batch_op:
        batch_op.alter_column("topic_id", existing_type=sa.String(length=36), nullable=True)
        batch_op.add_column(sa.Column("custom_topic_title", sa.String(length=200), nullable=True))
        batch_op.add_column(sa.Column("language_slug", sa.String(length=32), nullable=True))
        batch_op.add_column(
            sa.Column("detected_concept_slugs_json", sa.Text(), nullable=False, server_default="[]")
        )
        batch_op.add_column(
            sa.Column("custom_concept_labels_json", sa.Text(), nullable=False, server_default="[]")
        )
        batch_op.create_check_constraint(
            "ck_topic_conversations_language_slug",
            "language_slug IS NULL OR language_slug IN ('python', 'cpp')",
        )
        batch_op.create_check_constraint(
            "ck_topic_conversations_topic_or_custom",
            "topic_id IS NOT NULL OR (custom_topic_title IS NOT NULL AND length(trim(custom_topic_title)) > 0)",
        )
        batch_op.create_index(
            "ix_topic_conversations_student_lang_updated",
            ["student_id", "language_slug", "updated_at"],
            unique=False,
        )

    with op.batch_alter_table("generated_lectures", recreate="always") as batch_op:
        batch_op.alter_column("topic_id", existing_type=sa.String(length=36), nullable=True)
        batch_op.add_column(sa.Column("conversation_id", sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column("custom_topic_title", sa.String(length=200), nullable=True))
        batch_op.add_column(sa.Column("language_slug", sa.String(length=32), nullable=True))
        batch_op.add_column(
            sa.Column("detected_concept_slugs_json", sa.Text(), nullable=False, server_default="[]")
        )
        batch_op.add_column(
            sa.Column("custom_concept_labels_json", sa.Text(), nullable=False, server_default="[]")
        )
        batch_op.create_foreign_key(
            "fk_generated_lectures_conversation_id",
            "topic_conversations",
            ["conversation_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_check_constraint(
            "ck_generated_lectures_language_slug",
            "language_slug IS NULL OR language_slug IN ('python', 'cpp')",
        )
        batch_op.create_check_constraint(
            "ck_generated_lectures_topic_or_custom",
            "topic_id IS NOT NULL OR (custom_topic_title IS NOT NULL AND length(trim(custom_topic_title)) > 0)",
        )
        batch_op.create_index(
            "ix_generated_lectures_conversation_created",
            ["conversation_id", "created_at"],
            unique=False,
        )


def downgrade() -> None:
    conn = op.get_bind()
    open_conv_count = int(
        conn.execute(
            sa.text("SELECT COUNT(*) FROM topic_conversations WHERE topic_id IS NULL")
        ).scalar()
        or 0
    )
    open_lecture_count = int(
        conn.execute(
            sa.text("SELECT COUNT(*) FROM generated_lectures WHERE topic_id IS NULL")
        ).scalar()
        or 0
    )
    if open_conv_count > 0 or open_lecture_count > 0:
        raise RuntimeError(
            "Cannot downgrade 0009_open_topic_workspace: found open-topic records with topic_id IS NULL "
            f"(topic_conversations={open_conv_count}, generated_lectures={open_lecture_count}). "
            "Export or archive open-topic records through an approved procedure before downgrading."
        )

    with op.batch_alter_table("generated_lectures", recreate="always") as batch_op:
        batch_op.drop_index("ix_generated_lectures_conversation_created")
        batch_op.drop_constraint("ck_generated_lectures_topic_or_custom", type_="check")
        batch_op.drop_constraint("ck_generated_lectures_language_slug", type_="check")
        batch_op.drop_constraint("fk_generated_lectures_conversation_id", type_="foreignkey")
        batch_op.drop_column("custom_concept_labels_json")
        batch_op.drop_column("detected_concept_slugs_json")
        batch_op.drop_column("language_slug")
        batch_op.drop_column("custom_topic_title")
        batch_op.drop_column("conversation_id")
        batch_op.alter_column("topic_id", existing_type=sa.String(length=36), nullable=False)

    with op.batch_alter_table("topic_conversations", recreate="always") as batch_op:
        batch_op.drop_index("ix_topic_conversations_student_lang_updated")
        batch_op.drop_constraint("ck_topic_conversations_topic_or_custom", type_="check")
        batch_op.drop_constraint("ck_topic_conversations_language_slug", type_="check")
        batch_op.drop_column("custom_concept_labels_json")
        batch_op.drop_column("detected_concept_slugs_json")
        batch_op.drop_column("language_slug")
        batch_op.drop_column("custom_topic_title")
        batch_op.alter_column("topic_id", existing_type=sa.String(length=36), nullable=False)
