"""Enable practical coding challenges in assessment_items and assessment_attempts

Revision ID: 0011_practical_challenges
Revises: 0010_assessments
Create Date: 2026-12-08 16:00:00.000000
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0011_practical_challenges"
down_revision: Union[str, None] = "0010_assessments"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("assessment_items", recreate="always") as batch_op:
        batch_op.drop_constraint("ck_assessment_items_type", type_="check")
        batch_op.create_check_constraint(
            "ck_assessment_items_type",
            "item_type IN ('mcq', 'output_prediction', 'practical')",
        )

    with op.batch_alter_table("assessment_attempts", recreate="always") as batch_op:
        batch_op.drop_constraint("ck_assessment_attempts_outcome", type_="check")
        batch_op.drop_constraint("uq_assessment_attempts_session_item", type_="unique")
        batch_op.create_check_constraint(
            "ck_assessment_attempts_outcome",
            "outcome_status IN ('correct', 'incorrect', 'passed', 'failed', 'draft_unexecuted')",
        )


def downgrade() -> None:
    conn = op.get_bind()
    practical_items = conn.execute(
        sa.text("SELECT COUNT(*) FROM assessment_items WHERE item_type = 'practical'")
    ).scalar_one()
    practical_attempts = conn.execute(
        sa.text(
            "SELECT COUNT(*) FROM assessment_attempts "
            "WHERE outcome_status IN ('passed', 'failed', 'draft_unexecuted')"
        )
    ).scalar_one()
    dup_attempts = conn.execute(
        sa.text(
            "SELECT COUNT(*) FROM ("
            "  SELECT session_id, item_id FROM assessment_attempts GROUP BY session_id, item_id HAVING COUNT(*) > 1"
            ")"
        )
    ).scalar_one()
    if practical_items > 0 or practical_attempts > 0 or dup_attempts > 0:
        raise RuntimeError(
            "Cannot downgrade 0011_practical_challenges while practical challenge items or attempts exist."
        )

    with op.batch_alter_table("assessment_attempts", recreate="always") as batch_op:
        batch_op.drop_constraint("ck_assessment_attempts_outcome", type_="check")
        batch_op.create_check_constraint(
            "ck_assessment_attempts_outcome",
            "outcome_status IN ('correct', 'incorrect')",
        )
        batch_op.create_unique_constraint(
            "uq_assessment_attempts_session_item",
            ["session_id", "item_id"],
        )

    with op.batch_alter_table("assessment_items", recreate="always") as batch_op:
        batch_op.drop_constraint("ck_assessment_items_type", type_="check")
        batch_op.create_check_constraint(
            "ck_assessment_items_type",
            "item_type IN ('mcq', 'output_prediction')",
        )
