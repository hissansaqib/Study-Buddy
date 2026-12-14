from datetime import datetime
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base
from app.models.student import new_uuid, utc_now


class PdfDocument(Base):
    __tablename__ = "pdf_documents"
    __table_args__ = (
        CheckConstraint("file_size_bytes > 0", name="ck_pdf_documents_file_size_positive"),
        CheckConstraint("page_count > 0", name="ck_pdf_documents_page_count_positive"),
        CheckConstraint("extracted_text_chars >= 0", name="ck_pdf_documents_chars_nonneg"),
        CheckConstraint(
            "summary_status IN ('pending', 'processing', 'ready', 'failed', 'interrupted')",
            name="ck_pdf_documents_summary_status",
        ),
        Index("ix_pdf_documents_student_created", "student_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    student_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("students.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_relpath: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    content_type: Mapped[str] = mapped_column(
        String(64), nullable=False, default="application/pdf", server_default="application/pdf"
    )
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256_hex: Mapped[str] = mapped_column(String(64), nullable=False)
    page_count: Mapped[int] = mapped_column(Integer, nullable=False)
    extracted_text_chars: Mapped[int] = mapped_column(Integer, nullable=False)
    ai_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    summary_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="pending", server_default="pending"
    )
    summary_error: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )


class PdfChunk(Base):
    __tablename__ = "pdf_chunks"
    __table_args__ = (
        UniqueConstraint("pdf_document_id", "chunk_index", name="uq_pdf_chunks_doc_index"),
        CheckConstraint("chunk_index >= 0", name="ck_pdf_chunks_index_nonneg"),
        CheckConstraint("page_start >= 1", name="ck_pdf_chunks_page_start_pos"),
        CheckConstraint("page_end >= page_start", name="ck_pdf_chunks_page_end_ge_start"),
        CheckConstraint("char_count >= 0", name="ck_pdf_chunks_char_count_nonneg"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    pdf_document_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("pdf_documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    page_start: Mapped[int] = mapped_column(Integer, nullable=False)
    page_end: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    char_count: Mapped[int] = mapped_column(Integer, nullable=False)
