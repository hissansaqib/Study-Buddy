"""Extend curriculum, assessment, and profile schema for tiered mastery engine

Revision ID: 0014_curriculum_mastery_engine
Revises: 0013_pdf_documents
Create Date: 2026-12-14 17:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0014_curriculum_mastery_engine"
down_revision: Union[str, None] = "0013_pdf_documents"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("topics", recreate="always") as batch_op:
        batch_op.add_column(sa.Column("stage", sa.String(length=32), server_default="core", nullable=False))
        batch_op.add_column(sa.Column("keywords_json", sa.Text(), server_default="[]", nullable=False))
        batch_op.create_check_constraint(
            "ck_topics_stage",
            "stage IN ('foundations', 'core', 'intermediate', 'dsa', 'mastery')",
        )

    with op.batch_alter_table("subtopics", recreate="always") as batch_op:
        batch_op.add_column(sa.Column("concept_id", sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column("mcq_weight", sa.Integer(), server_default="30", nullable=False))
        batch_op.add_column(sa.Column("coding_weight", sa.Integer(), server_default="40", nullable=False))
        batch_op.add_column(sa.Column("keywords_json", sa.Text(), server_default="[]", nullable=False))
        batch_op.create_foreign_key(
            "fk_subtopics_concept_id",
            "concepts",
            ["concept_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_index("ix_subtopics_concept_id", ["concept_id"], unique=False)
        batch_op.create_check_constraint("ck_subtopics_mcq_weight", "mcq_weight >= 0 AND mcq_weight <= 70")
        batch_op.create_check_constraint("ck_subtopics_coding_weight", "coding_weight >= 0 AND coding_weight <= 70")
        batch_op.create_check_constraint("ck_subtopics_weight_sum", "mcq_weight + coding_weight = 70")

    op.create_table(
        "subtopic_mastery_records",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("student_id", sa.String(length=36), nullable=False),
        sa.Column("subtopic_id", sa.String(length=36), nullable=False),
        sa.Column("language_slug", sa.String(length=32), nullable=False),
        sa.Column("theory_score", sa.Float(), server_default="0.0", nullable=False),
        sa.Column("theory_source", sa.String(length=32), server_default="none", nullable=False),
        sa.Column("mcq_beginner_ratio", sa.Float(), server_default="0.0", nullable=False),
        sa.Column("mcq_intermediate_ratio", sa.Float(), server_default="0.0", nullable=False),
        sa.Column("mcq_advanced_ratio", sa.Float(), server_default="0.0", nullable=False),
        sa.Column("coding_beginner_ratio", sa.Float(), server_default="0.0", nullable=False),
        sa.Column("coding_intermediate_ratio", sa.Float(), server_default="0.0", nullable=False),
        sa.Column("coding_advanced_ratio", sa.Float(), server_default="0.0", nullable=False),
        sa.Column("mcq_score", sa.Float(), server_default="0.0", nullable=False),
        sa.Column("coding_score", sa.Float(), server_default="0.0", nullable=False),
        sa.Column("total_percent", sa.Float(), server_default="0.0", nullable=False),
        sa.Column("chat_turns_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("mcq_attempts_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("coding_attempts_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("last_activity_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("language_slug IN ('python', 'cpp', 'java')", name="ck_subtopic_mastery_language"),
        sa.CheckConstraint("theory_score >= 0.0 AND theory_score <= 30.0", name="ck_subtopic_mastery_theory_score"),
        sa.CheckConstraint(
            "theory_source IN ('none', 'self_declared', 'chat_studied', 'chat_and_declared')",
            name="ck_subtopic_mastery_theory_source",
        ),
        sa.CheckConstraint(
            "mcq_beginner_ratio >= 0.0 AND mcq_beginner_ratio <= 1.0", name="ck_subtopic_mastery_mcq_beg"
        ),
        sa.CheckConstraint(
            "mcq_intermediate_ratio >= 0.0 AND mcq_intermediate_ratio <= 1.0", name="ck_subtopic_mastery_mcq_int"
        ),
        sa.CheckConstraint(
            "mcq_advanced_ratio >= 0.0 AND mcq_advanced_ratio <= 1.0", name="ck_subtopic_mastery_mcq_adv"
        ),
        sa.CheckConstraint(
            "coding_beginner_ratio >= 0.0 AND coding_beginner_ratio <= 1.0", name="ck_subtopic_mastery_code_beg"
        ),
        sa.CheckConstraint(
            "coding_intermediate_ratio >= 0.0 AND coding_intermediate_ratio <= 1.0", name="ck_subtopic_mastery_code_int"
        ),
        sa.CheckConstraint(
            "coding_advanced_ratio >= 0.0 AND coding_advanced_ratio <= 1.0", name="ck_subtopic_mastery_code_adv"
        ),
        sa.CheckConstraint("mcq_score >= 0.0 AND mcq_score <= 70.0", name="ck_subtopic_mastery_mcq_score"),
        sa.CheckConstraint("coding_score >= 0.0 AND coding_score <= 70.0", name="ck_subtopic_mastery_coding_score"),
        sa.CheckConstraint("total_percent >= 0.0 AND total_percent <= 100.0", name="ck_subtopic_mastery_total_pct"),
        sa.CheckConstraint("chat_turns_count >= 0", name="ck_subtopic_mastery_chat_turns"),
        sa.CheckConstraint("mcq_attempts_count >= 0", name="ck_subtopic_mastery_mcq_attempts"),
        sa.CheckConstraint("coding_attempts_count >= 0", name="ck_subtopic_mastery_coding_attempts"),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["subtopic_id"], ["subtopics.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("student_id", "subtopic_id", name="uq_subtopic_mastery_student_subtopic"),
    )
    op.create_index("ix_subtopic_mastery_records_student_id", "subtopic_mastery_records", ["student_id"], unique=False)
    op.create_index("ix_subtopic_mastery_records_subtopic_id", "subtopic_mastery_records", ["subtopic_id"], unique=False)

    with op.batch_alter_table("topic_conversations", recreate="always") as batch_op:
        batch_op.add_column(sa.Column("subtopic_id", sa.String(length=36), nullable=True))
        batch_op.add_column(
            sa.Column("resolved_prerequisites_json", sa.Text(), server_default="[]", nullable=False)
        )
        batch_op.create_foreign_key(
            "fk_topic_conversations_subtopic_id",
            "subtopics",
            ["subtopic_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_index("ix_topic_conversations_subtopic_id", ["subtopic_id"], unique=False)

    with op.batch_alter_table("assessment_sessions", recreate="always") as batch_op:
        batch_op.add_column(sa.Column("subtopic_id", sa.String(length=36), nullable=True))
        batch_op.add_column(
            sa.Column("assessment_scope", sa.String(length=32), server_default="topic", nullable=False)
        )
        batch_op.create_foreign_key(
            "fk_assessment_sessions_subtopic_id",
            "subtopics",
            ["subtopic_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_index("ix_assessment_sessions_subtopic_id", ["subtopic_id"], unique=False)
        batch_op.create_check_constraint(
            "ck_assessment_sessions_scope",
            "assessment_scope IN ('subtopic', 'topic', 'language_grand')",
        )

    with op.batch_alter_table("assessment_items", recreate="always") as batch_op:
        batch_op.add_column(sa.Column("subtopic_id", sa.String(length=36), nullable=True))
        batch_op.create_foreign_key(
            "fk_assessment_items_subtopic_id",
            "subtopics",
            ["subtopic_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_index("ix_assessment_items_subtopic_id", ["subtopic_id"], unique=False)


def downgrade() -> None:
    conn = op.get_bind()
    mastery_count = int(conn.execute(sa.text("SELECT COUNT(*) FROM subtopic_mastery_records")).scalar() or 0)
    conv_count = int(
        conn.execute(
            sa.text(
                "SELECT COUNT(*) FROM topic_conversations "
                "WHERE subtopic_id IS NOT NULL OR resolved_prerequisites_json != '[]'"
            )
        ).scalar()
        or 0
    )
    sess_count = int(
        conn.execute(
            sa.text(
                "SELECT COUNT(*) FROM assessment_sessions "
                "WHERE subtopic_id IS NOT NULL OR assessment_scope != 'topic'"
            )
        ).scalar()
        or 0
    )
    item_count = int(
        conn.execute(sa.text("SELECT COUNT(*) FROM assessment_items WHERE subtopic_id IS NOT NULL")).scalar() or 0
    )
    event_count = int(
        conn.execute(
            sa.text(
                "SELECT COUNT(*) FROM learning_events "
                "WHERE event_type IN ('tutor.subtopic.studied', 'curriculum.prerequisite.self_declared')"
            )
        ).scalar()
        or 0
    )
    if any(c > 0 for c in (mastery_count, conv_count, sess_count, item_count, event_count)):
        raise RuntimeError(
            "Cannot downgrade 0014_curriculum_mastery_engine while subtopic mastery, "
            "subtopic/grand-quiz assessment, or subtopic learning event records exist "
            f"(subtopic_mastery_records={mastery_count}, topic_conversations={conv_count}, "
            f"assessment_sessions={sess_count}, assessment_items={item_count}, learning_events={event_count})."
        )

    with op.batch_alter_table("assessment_items", recreate="always") as batch_op:
        batch_op.drop_index("ix_assessment_items_subtopic_id")
        batch_op.drop_constraint("fk_assessment_items_subtopic_id", type_="foreignkey")
        batch_op.drop_column("subtopic_id")

    with op.batch_alter_table("assessment_sessions", recreate="always") as batch_op:
        batch_op.drop_constraint("ck_assessment_sessions_scope", type_="check")
        batch_op.drop_index("ix_assessment_sessions_subtopic_id")
        batch_op.drop_constraint("fk_assessment_sessions_subtopic_id", type_="foreignkey")
        batch_op.drop_column("assessment_scope")
        batch_op.drop_column("subtopic_id")

    with op.batch_alter_table("topic_conversations", recreate="always") as batch_op:
        batch_op.drop_index("ix_topic_conversations_subtopic_id")
        batch_op.drop_constraint("fk_topic_conversations_subtopic_id", type_="foreignkey")
        batch_op.drop_column("resolved_prerequisites_json")
        batch_op.drop_column("subtopic_id")

    op.drop_index("ix_subtopic_mastery_records_subtopic_id", table_name="subtopic_mastery_records")
    op.drop_index("ix_subtopic_mastery_records_student_id", table_name="subtopic_mastery_records")
    op.drop_table("subtopic_mastery_records")

    with op.batch_alter_table("subtopics", recreate="always") as batch_op:
        batch_op.drop_constraint("ck_subtopics_weight_sum", type_="check")
        batch_op.drop_constraint("ck_subtopics_coding_weight", type_="check")
        batch_op.drop_constraint("ck_subtopics_mcq_weight", type_="check")
        batch_op.drop_index("ix_subtopics_concept_id")
        batch_op.drop_constraint("fk_subtopics_concept_id", type_="foreignkey")
        batch_op.drop_column("keywords_json")
        batch_op.drop_column("coding_weight")
        batch_op.drop_column("mcq_weight")
        batch_op.drop_column("concept_id")

    with op.batch_alter_table("topics", recreate="always") as batch_op:
        batch_op.drop_constraint("ck_topics_stage", type_="check")
        batch_op.drop_column("keywords_json")
        batch_op.drop_column("stage")
