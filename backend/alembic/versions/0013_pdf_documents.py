"""Add pdf_documents, pdf_chunks, pdf_chunks_fts, and topic_conversations.pdf_document_id

Revision ID: 0013_pdf_documents
Revises: 0012_java_language_support
Create Date: 2026-12-14 13:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0013_pdf_documents"
down_revision: Union[str, None] = "0012_java_language_support"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "pdf_documents",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("student_id", sa.String(length=36), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("stored_relpath", sa.String(length=255), nullable=False),
        sa.Column("content_type", sa.String(length=64), server_default="application/pdf", nullable=False),
        sa.Column("file_size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256_hex", sa.String(length=64), nullable=False),
        sa.Column("page_count", sa.Integer(), nullable=False),
        sa.Column("extracted_text_chars", sa.Integer(), nullable=False),
        sa.Column("ai_summary", sa.Text(), nullable=True),
        sa.Column("summary_status", sa.String(length=32), server_default="pending", nullable=False),
        sa.Column("summary_error", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("file_size_bytes > 0", name="ck_pdf_documents_file_size_positive"),
        sa.CheckConstraint("page_count > 0", name="ck_pdf_documents_page_count_positive"),
        sa.CheckConstraint("extracted_text_chars >= 0", name="ck_pdf_documents_chars_nonneg"),
        sa.CheckConstraint(
            "summary_status IN ('pending', 'processing', 'ready', 'failed', 'interrupted')",
            name="ck_pdf_documents_summary_status",
        ),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("stored_relpath"),
    )
    op.create_index("ix_pdf_documents_student_id", "pdf_documents", ["student_id"], unique=False)
    op.create_index("ix_pdf_documents_student_created", "pdf_documents", ["student_id", "created_at"], unique=False)

    op.create_table(
        "pdf_chunks",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("pdf_document_id", sa.String(length=36), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("page_start", sa.Integer(), nullable=False),
        sa.Column("page_end", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("char_count", sa.Integer(), nullable=False),
        sa.CheckConstraint("chunk_index >= 0", name="ck_pdf_chunks_index_nonneg"),
        sa.CheckConstraint("page_start >= 1", name="ck_pdf_chunks_page_start_pos"),
        sa.CheckConstraint("page_end >= page_start", name="ck_pdf_chunks_page_end_ge_start"),
        sa.CheckConstraint("char_count >= 0", name="ck_pdf_chunks_char_count_nonneg"),
        sa.ForeignKeyConstraint(["pdf_document_id"], ["pdf_documents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("pdf_document_id", "chunk_index", name="uq_pdf_chunks_doc_index"),
    )
    op.create_index("ix_pdf_chunks_pdf_document_id", "pdf_chunks", ["pdf_document_id"], unique=False)

    op.execute(
        sa.text(
            "CREATE VIRTUAL TABLE pdf_chunks_fts USING fts5("
            "chunk_id UNINDEXED, "
            "pdf_document_id UNINDEXED, "
            "content, "
            "tokenize='unicode61'"
            ");"
        )
    )

    with op.batch_alter_table("topic_conversations", recreate="always") as batch_op:
        batch_op.add_column(sa.Column("pdf_document_id", sa.String(length=36), nullable=True))
        batch_op.create_foreign_key(
            "fk_topic_conversations_pdf_document_id",
            "pdf_documents",
            ["pdf_document_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch_op.create_index(
            "ix_topic_conversations_pdf_document_id",
            ["pdf_document_id"],
            unique=False,
        )
        batch_op.drop_constraint("ck_topic_conversations_topic_or_custom", type_="check")
        batch_op.create_check_constraint(
            "ck_topic_conversations_topic_or_custom",
            "topic_id IS NOT NULL OR (custom_topic_title IS NOT NULL AND length(trim(custom_topic_title)) > 0) OR pdf_document_id IS NOT NULL",
        )


def downgrade() -> None:
    conn = op.get_bind()
    pdf_count = int(conn.execute(sa.text("SELECT COUNT(*) FROM pdf_documents")).scalar() or 0)
    linked_conv_count = int(
        conn.execute(sa.text("SELECT COUNT(*) FROM topic_conversations WHERE pdf_document_id IS NOT NULL")).scalar()
        or 0
    )
    if pdf_count > 0 or linked_conv_count > 0:
        raise RuntimeError(
            "Cannot downgrade 0013_pdf_documents while PDF documents or PDF-linked conversations exist "
            f"(pdf_documents={pdf_count}, topic_conversations={linked_conv_count})."
        )

    with op.batch_alter_table("topic_conversations", recreate="always") as batch_op:
        batch_op.drop_constraint("ck_topic_conversations_topic_or_custom", type_="check")
        batch_op.create_check_constraint(
            "ck_topic_conversations_topic_or_custom",
            "topic_id IS NOT NULL OR (custom_topic_title IS NOT NULL AND length(trim(custom_topic_title)) > 0)",
        )
        batch_op.drop_index("ix_topic_conversations_pdf_document_id")
        batch_op.drop_constraint("fk_topic_conversations_pdf_document_id", type_="foreignkey")
        batch_op.drop_column("pdf_document_id")

    op.execute(sa.text("DROP TABLE IF EXISTS pdf_chunks_fts;"))
    op.drop_index("ix_pdf_chunks_pdf_document_id", table_name="pdf_chunks")
    op.drop_table("pdf_chunks")
    op.drop_index("ix_pdf_documents_student_created", table_name="pdf_documents")
    op.drop_index("ix_pdf_documents_student_id", table_name="pdf_documents")
    op.drop_table("pdf_documents")
