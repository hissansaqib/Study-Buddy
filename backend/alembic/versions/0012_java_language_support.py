"""Extend language CHECK constraints to support Java

Revision ID: 0012_java_language_support
Revises: 0011_practical_challenges
Create Date: 2026-12-08 18:15:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0012_java_language_support"
down_revision: Union[str, None] = "0011_practical_challenges"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_CONSTRAINTS: tuple[tuple[str, str, str, str], ...] = (
    (
        "code_library_entries",
        "ck_code_library_language_slug",
        "language_slug IN ('python', 'cpp', 'java')",
        "language_slug IN ('python', 'cpp')",
    ),
    (
        "topic_conversations",
        "ck_topic_conversations_language_slug",
        "language_slug IS NULL OR language_slug IN ('python', 'cpp', 'java')",
        "language_slug IS NULL OR language_slug IN ('python', 'cpp')",
    ),
    (
        "generated_lectures",
        "ck_generated_lectures_language_slug",
        "language_slug IS NULL OR language_slug IN ('python', 'cpp', 'java')",
        "language_slug IS NULL OR language_slug IN ('python', 'cpp')",
    ),
    (
        "assessment_sessions",
        "ck_assessment_sessions_language_slug",
        "language_slug IS NULL OR language_slug IN ('python', 'cpp', 'java')",
        "language_slug IS NULL OR language_slug IN ('python', 'cpp')",
    ),
    (
        "assessment_items",
        "ck_assessment_items_language_slug",
        "language_slug IS NULL OR language_slug IN ('python', 'cpp', 'java')",
        "language_slug IS NULL OR language_slug IN ('python', 'cpp')",
    ),
)


def upgrade() -> None:
    for table_name, constraint_name, new_expr, _ in _CONSTRAINTS:
        with op.batch_alter_table(table_name, recreate="always") as batch_op:
            batch_op.drop_constraint(constraint_name, type_="check")
            batch_op.create_check_constraint(constraint_name, new_expr)


def downgrade() -> None:
    conn = op.get_bind()
    counts: dict[str, int] = {}
    for table_name, _, _, _ in _CONSTRAINTS:
        cnt = conn.execute(
            sa.text(f"SELECT COUNT(*) FROM {table_name} WHERE language_slug = 'java'")
        ).scalar_one()
        if cnt:
            counts[table_name] = int(cnt)

    settings_java = conn.execute(
        sa.text("SELECT COUNT(*) FROM student_settings WHERE preferred_language = 'java'")
    ).scalar_one()
    if settings_java:
        counts["student_settings"] = int(settings_java)

    events_java = conn.execute(
        sa.text("SELECT COUNT(*) FROM learning_events WHERE language_slug = 'java'")
    ).scalar_one()
    if events_java:
        counts["learning_events"] = int(events_java)

    if counts:
        details = ", ".join(f"{tbl}={n}" for tbl, n in sorted(counts.items()))
        raise RuntimeError(
            f"Cannot downgrade 0012_java_language_support while Java records exist ({details})."
        )

    for table_name, constraint_name, _, old_expr in _CONSTRAINTS:
        with op.batch_alter_table(table_name, recreate="always") as batch_op:
            batch_op.drop_constraint(constraint_name, type_="check")
            batch_op.create_check_constraint(constraint_name, old_expr)
