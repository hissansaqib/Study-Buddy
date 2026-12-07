"""Add code_library_entries table

Revision ID: 0008_code_library
Revises: 0007_recommendations
Create Date: 2026-12-07 18:05:00.000000
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0008_code_library"
down_revision: Union[str, None] = "0007_recommendations"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "code_library_entries",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("student_id", sa.String(length=36), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("language_slug", sa.String(length=16), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("tags_json", sa.Text(), nullable=False),
        sa.Column("topic_id", sa.String(length=36), nullable=True),
        sa.Column("concept_id", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("language_slug IN ('python', 'cpp')", name="ck_code_library_language_slug"),
        sa.CheckConstraint("length(cast(code as blob)) <= 32768", name="ck_code_library_code_size"),
        sa.ForeignKeyConstraint(["concept_id"], ["concepts.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["topic_id"], ["topics.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_code_library_student_lang", "code_library_entries", ["student_id", "language_slug"], unique=False)
    op.create_index("ix_code_library_student_updated", "code_library_entries", ["student_id", "updated_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_code_library_student_updated", table_name="code_library_entries")
    op.drop_index("ix_code_library_student_lang", table_name="code_library_entries")
    op.drop_table("code_library_entries")
