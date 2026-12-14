from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import time
from typing import BinaryIO
import uuid

from fastapi import UploadFile
from pypdf import PdfReader
from sqlalchemy import delete, exists, func, or_, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings
from app.db.session import SessionLocal, transaction_scope
from app.models.ai_tutor import ConversationTag, TopicConversation
from app.models.curriculum import Subtopic, Topic
from app.models.pdf_document import PdfChunk, PdfDocument
from app.models.student import Student, new_uuid, utc_now
from app.services.ai_admission import AIAdmissionBusyError, AdmissionLease, ai_admission
from app.services.llm_provider import (
    LLMCancelledError,
    LLMChatMessage,
    LLMChatRequest,
    LLMConnectionError,
    LLMMalformedResponseError,
    LLMModelUnavailableError,
    LLMProvider,
    LLMProviderError,
    LLMTimeoutError,
    OllamaProvider,
)
from app.services.prompt_templates import prompt_registry
from app.services.topic_detection import detect_curriculum_matches
from app.services.tutor_persistence import delete_conversation_records_in_tx, upsert_conversation_tag
from app.storage_paths import StoragePaths

PDF_CHUNK_READ_BYTES = 65536
PDF_CHUNK_TARGET_CHARS = 1100
PDF_CHUNK_OVERLAP_CHARS = 180
PDF_SUMMARY_SEGMENT_CHARS = 10_000
PDF_SUMMARY_MAX_CHARS = 1800
PDF_EXCERPTS_MAX_CHARS = 3500
PDF_CLASSIFICATION_SAMPLE_CHARS = 2500
_RELPATH_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\.pdf$")
_PAGE_REF_RE = re.compile(r"\b(?:pages?|pg|p\.)\s*(\d{1,4})(?:\s*(?:-|–|to)\s*(\d{1,4}))?", re.IGNORECASE)
_FTS_TOKEN_RE = re.compile(r"[^\W_]{2,}", re.UNICODE)
_STOP_WORDS = frozenset(
    {
        "about",
        "and",
        "are",
        "can",
        "document",
        "explain",
        "for",
        "from",
        "have",
        "how",
        "into",
        "near",
        "not",
        "page",
        "pages",
        "pdf",
        "please",
        "step",
        "steps",
        "summarize",
        "summary",
        "that",
        "the",
        "this",
        "what",
        "when",
        "where",
        "which",
        "why",
        "with",
        "you",
        "your",
    }
)


class PdfNotFoundError(LookupError):
    """Raised when a PDF document is missing or not owned by the active student."""


class PdfQuotaExceededError(ValueError):
    """Raised when an upload exceeds per-file size or total student PDF quota."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class PdfValidationError(ValueError):
    """Raised when an uploaded file fails PDF validation or extraction limits."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class PdfConflictError(RuntimeError):
    """Raised when a PDF action conflicts with current processing state."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ChunkDraft:
    chunk_index: int
    page_start: int
    page_end: int
    content: str
    char_count: int


def resolve_pdf_file_path(pdfs_dir: Path, stored_relpath: str) -> Path:
    """Resolve `<pdf_id>.pdf` strictly inside managed `pdfs_dir`, rejecting traversal or symlinks."""
    if not _RELPATH_RE.fullmatch(stored_relpath):
        raise PdfValidationError("INVALID_PDF_PATH", "Invalid managed PDF filename.")
    if pdfs_dir.is_symlink():
        raise PdfValidationError("INVALID_PDF_STORAGE", "Managed PDF storage root cannot be a symlink.")
    resolved_root = pdfs_dir.resolve()
    candidate = (resolved_root / stored_relpath).resolve()
    if candidate.parent != resolved_root or not candidate.is_relative_to(resolved_root):
        raise PdfValidationError("INVALID_PDF_PATH", "Managed PDF path escapes storage directory.")
    if candidate.is_symlink():
        raise PdfValidationError("INVALID_PDF_PATH", "Managed PDF file cannot be a symlink.")
    return candidate


def sanitize_original_filename(raw_filename: str | None) -> str:
    name = Path(raw_filename or "document.pdf").name
    cleaned = re.sub(r"[\x00-\x1f\x7f]+", "", name).strip()
    if not cleaned:
        cleaned = "document.pdf"
    if not cleaned.lower().endswith(".pdf"):
        cleaned = f"{cleaned}.pdf"
    return cleaned[:255]


def sanitize_content_disposition_filename(raw_filename: str) -> str:
    base = Path(raw_filename or "document.pdf").name
    ascii_safe = re.sub(r"[^A-Za-z0-9._ -]", "_", base).strip(" .")
    if not ascii_safe:
        ascii_safe = "document.pdf"
    if not ascii_safe.lower().endswith(".pdf"):
        ascii_safe = f"{ascii_safe}.pdf"
    return ascii_safe[:200]


def derive_pdf_title(title: str | None, original_filename: str) -> str:
    if title is not None:
        cleaned = title.strip()
        if not cleaned:
            raise PdfValidationError("INVALID_PDF_TITLE", "PDF title cannot be blank when provided.")
        if len(cleaned) > 200:
            raise PdfValidationError("INVALID_PDF_TITLE", "PDF title must be 200 characters or fewer.")
        return cleaned
    stem = Path(original_filename).stem.strip()
    derived = re.sub(r"[_-]+", " ", stem).strip() or "Uploaded PDF"
    return derived[:200]


def get_student_pdf_usage_bytes(db: Session, *, student_id: str) -> int:
    total = db.execute(
        select(func.coalesce(func.sum(PdfDocument.file_size_bytes), 0)).where(
            PdfDocument.student_id == student_id
        )
    ).scalar_one()
    return int(total or 0)


class _StreamingTempPdfWriter:
    """Streams incoming upload bytes to a temp file inside `pdfs_dir` while enforcing quotas and SHA-256."""

    def __init__(
        self,
        pdfs_dir: Path,
        *,
        max_file_bytes: int,
        used_bytes: int,
        total_quota_bytes: int,
    ) -> None:
        if pdfs_dir.is_symlink():
            raise PdfValidationError("INVALID_PDF_STORAGE", "Managed PDF storage root cannot be a symlink.")
        pdfs_dir.mkdir(parents=True, exist_ok=True)
        self.pdfs_dir = pdfs_dir.resolve()
        self.max_file_bytes = max_file_bytes
        self.used_bytes = used_bytes
        self.total_quota_bytes = total_quota_bytes
        self.temp_path = self.pdfs_dir / f".upload_{uuid.uuid4().hex}.tmp"
        self._handle = self.temp_path.open("wb")
        self._hasher = hashlib.sha256()
        self.total_bytes = 0
        self._closed = False

    def write_chunk(self, chunk: bytes) -> None:
        if not chunk:
            return
        self.total_bytes += len(chunk)
        if self.total_bytes > self.max_file_bytes:
            raise PdfQuotaExceededError(
                "PDF_FILE_TOO_LARGE",
                f"PDF exceeds the maximum per-file limit of {self.max_file_bytes // (1024 * 1024)} MB.",
            )
        if self.used_bytes + self.total_bytes > self.total_quota_bytes:
            raise PdfQuotaExceededError(
                "PDF_TOTAL_QUOTA_EXCEEDED",
                "Uploading this PDF would exceed your local PDF storage quota.",
            )
        self._hasher.update(chunk)
        self._handle.write(chunk)

    def finalize_handle(self) -> tuple[Path, int, str]:
        if not self._closed:
            self._handle.flush()
            self._handle.close()
            self._closed = True
        return self.temp_path, self.total_bytes, self._hasher.hexdigest()

    def cleanup(self) -> None:
        if not self._closed:
            try:
                self._handle.close()
            except OSError:
                pass
            self._closed = True
        try:
            self.temp_path.unlink(missing_ok=True)
        except OSError:
            pass


def _normalize_page_text(raw: str) -> str:
    text_norm = raw.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text_norm.split("\n")]
    collapsed = "\n".join(lines)
    collapsed = re.sub(r"\n{3,}", "\n\n", collapsed)
    return collapsed.strip()


def build_overlapping_pdf_chunks(
    pages: list[tuple[int, str]],
    *,
    target_chars: int = PDF_CHUNK_TARGET_CHARS,
    overlap_chars: int = PDF_CHUNK_OVERLAP_CHARS,
) -> list[ChunkDraft]:
    """Split normalized page texts into overlapping chunks tracking accurate `page_start` and `page_end`."""
    spans: list[tuple[int, int, int]] = []
    parts: list[str] = []
    cursor = 0
    non_empty_pages = [(pno, ptxt) for pno, ptxt in pages if ptxt]
    for idx, (page_num, page_text) in enumerate(non_empty_pages):
        if idx > 0:
            parts.append("\n\n")
            cursor += 2
        start = cursor
        parts.append(page_text)
        cursor += len(page_text)
        spans.append((start, cursor, page_num))

    full_text = "".join(parts)
    if not full_text:
        return []

    chunks: list[ChunkDraft] = []
    pos = 0
    text_len = len(full_text)
    chunk_idx = 0
    min_snap_floor = max(1, target_chars // 2)

    while pos < text_len:
        end = min(text_len, pos + target_chars)
        if end < text_len:
            # Prefer snapping to a nearby newline or space without shrinking below half target size.
            search_start = pos + min_snap_floor
            snap = full_text.rfind("\n", search_start, end)
            if snap == -1:
                snap = full_text.rfind(" ", search_start, end)
            if snap > pos:
                end = snap

        snippet = full_text[pos:end].strip()
        if snippet:
            overlapping_pages = [pno for s, e, pno in spans if s < end and e > pos]
            page_start = overlapping_pages[0] if overlapping_pages else spans[0][2]
            page_end = overlapping_pages[-1] if overlapping_pages else page_start
            chunks.append(
                ChunkDraft(
                    chunk_index=chunk_idx,
                    page_start=page_start,
                    page_end=page_end,
                    content=snippet,
                    char_count=len(snippet),
                )
            )
            chunk_idx += 1

        if end >= text_len:
            break
        next_pos = end - overlap_chars
        if next_pos <= pos:
            next_pos = end
        else:
            # Advance past leading whitespace so overlap starts cleanly at a word boundary when close.
            ws_adj = full_text.find(" ", next_pos, min(text_len, next_pos + 32))
            if ws_adj != -1 and ws_adj + 1 < end:
                next_pos = ws_adj + 1
        pos = next_pos

    return chunks


def _validate_and_extract_pdf(
    temp_path: Path,
    total_bytes: int,
    *,
    max_pages: int,
    max_extracted_chars: int,
) -> tuple[int, int, list[ChunkDraft]]:
    if total_bytes <= 0:
        raise PdfValidationError("EMPTY_PDF_FILE", "Uploaded PDF file is empty.")

    with temp_path.open("rb") as f:
        magic = f.read(5)
    if magic != b"%PDF-":
        raise PdfValidationError("INVALID_PDF", "File is not a valid PDF (%PDF- header missing).")

    try:
        reader = PdfReader(str(temp_path))
    except Exception as exc:
        raise PdfValidationError("CORRUPT_PDF", "PDF file is corrupt or unreadable.") from exc

    if reader.is_encrypted:
        raise PdfValidationError("ENCRYPTED_PDF", "Encrypted or password-protected PDFs are not supported.")

    try:
        page_count = len(reader.pages)
    except Exception as exc:
        raise PdfValidationError("CORRUPT_PDF", "PDF page structure is corrupt or unreadable.") from exc

    if page_count <= 0:
        raise PdfValidationError("EMPTY_PDF", "PDF contains zero pages.")
    if page_count > max_pages:
        raise PdfValidationError(
            "PDF_TOO_MANY_PAGES",
            f"PDF exceeds the maximum page limit of {max_pages} pages.",
        )

    extracted_pages: list[tuple[int, str]] = []
    total_chars = 0
    for page_num, page in enumerate(reader.pages, start=1):
        try:
            raw_text = page.extract_text() or ""
        except Exception as exc:
            raise PdfValidationError("CORRUPT_PDF", "Failed to extract text from PDF page.") from exc
        normalized = _normalize_page_text(raw_text)
        total_chars += len(normalized)
        if total_chars > max_extracted_chars:
            raise PdfValidationError(
                "PDF_TEXT_TOO_LARGE",
                f"Extracted PDF text exceeds the {max_extracted_chars:,} character limit.",
            )
        extracted_pages.append((page_num, normalized))

    if total_chars == 0:
        raise PdfValidationError(
            "NO_EXTRACTABLE_TEXT",
            "PDF contains no extractable text (scanned image-only PDFs are not supported).",
        )

    chunks = build_overlapping_pdf_chunks(extracted_pages)
    if not chunks:
        raise PdfValidationError("NO_EXTRACTABLE_TEXT", "PDF contains no extractable text chunks.")
    return page_count, total_chars, chunks


def _build_pdf_classification_sample(
    title: str,
    chunks: list[ChunkDraft],
    max_chars: int = PDF_CLASSIFICATION_SAMPLE_CHARS,
) -> str:
    parts: list[str] = []
    if title.strip():
        parts.append(title.strip())
    remaining = max_chars
    for ch in chunks:
        if remaining <= 0:
            break
        snippet = ch.content.strip()
        if not snippet:
            continue
        take = snippet[:remaining]
        parts.append(take)
        remaining -= len(take)
    return "\n".join(parts)[: max_chars + 250]


def _auto_tag_pdf_conversation_in_tx(
    db: Session,
    *,
    conv: TopicConversation,
    title: str,
    chunks: list[ChunkDraft],
) -> None:
    """Deterministically tag a newly uploaded PDF's linked conversation without emitting mastery events."""
    sample = _build_pdf_classification_sample(title, chunks)
    if not sample.strip():
        return
    try:
        detection = detect_curriculum_matches(
            db,
            query=sample,
            language_slug=None,
            preferred_language=None,
        )
    except ValueError:
        return

    if detection.matched_topic_id is not None:
        matched_lang = detection.language_slug if detection.language_slug in ("python", "cpp", "java") else None
        conv.language_slug = matched_lang
        conv.topic_id = detection.matched_topic_id
        conv.subtopic_id = detection.matched_subtopic_id
        conv.general_category = None
        if detection.suggested_concept_slugs:
            conv.detected_concept_slugs_json = json.dumps(list(detection.suggested_concept_slugs[:20]))
        if detection.matched_subtopics:
            for m in detection.matched_subtopics[:3]:
                upsert_conversation_tag(
                    db,
                    conversation_id=conv.id,
                    language_slug=m.language_slug or matched_lang,
                    topic_id=m.topic_id,
                    subtopic_id=m.subtopic_id,
                    concept_id=m.concept_id,
                    confidence=m.confidence_value,
                    source="auto",
                )
        else:
            upsert_conversation_tag(
                db,
                conversation_id=conv.id,
                language_slug=matched_lang,
                topic_id=conv.topic_id,
                subtopic_id=conv.subtopic_id,
                confidence=detection.confidence_score or 1.0,
                source="auto",
            )
    else:
        conv.general_category = detection.general_category
        conv.language_slug = detection.language_slug if detection.language_slug in ("python", "cpp", "java") else None
        if detection.custom_concept_labels:
            conv.custom_concept_labels_json = json.dumps(list(detection.custom_concept_labels[:20]))


def _persist_validated_pdf(
    db: Session,
    *,
    student_id: str,
    temp_path: Path,
    pdfs_dir: Path,
    title: str,
    original_filename: str,
    content_type: str,
    file_size_bytes: int,
    sha256_hex: str,
    page_count: int,
    extracted_text_chars: int,
    chunks: list[ChunkDraft],
) -> tuple[PdfDocument, TopicConversation]:
    pdf_id = new_uuid()
    stored_relpath = f"{pdf_id}.pdf"
    final_path = resolve_pdf_file_path(pdfs_dir, stored_relpath)
    os.replace(temp_path, final_path)

    try:
        pdf_doc = PdfDocument(
            id=pdf_id,
            student_id=student_id,
            title=title,
            original_filename=original_filename,
            stored_relpath=stored_relpath,
            content_type=content_type,
            file_size_bytes=file_size_bytes,
            sha256_hex=sha256_hex,
            page_count=page_count,
            extracted_text_chars=extracted_text_chars,
            summary_status="pending",
        )
        conv = TopicConversation(
            student_id=student_id,
            topic_id=None,
            pdf_document_id=pdf_id,
            title=title,
            custom_topic_title=title,
            language_slug=None,
            detected_concept_slugs_json="[]",
            custom_concept_labels_json="[]",
        )
        with transaction_scope(db):
            db.add(pdf_doc)
            db.flush()

            chunk_rows = [
                PdfChunk(
                    id=new_uuid(),
                    pdf_document_id=pdf_doc.id,
                    chunk_index=ch.chunk_index,
                    page_start=ch.page_start,
                    page_end=ch.page_end,
                    content=ch.content,
                    char_count=ch.char_count,
                )
                for ch in chunks
            ]
            db.add_all(chunk_rows)
            db.flush()

            for ch_row in chunk_rows:
                db.execute(
                    text(
                        "INSERT INTO pdf_chunks_fts (chunk_id, pdf_document_id, content) "
                        "VALUES (:chunk_id, :pdf_document_id, :content)"
                    ),
                    {
                        "chunk_id": ch_row.id,
                        "pdf_document_id": pdf_doc.id,
                        "content": ch_row.content,
                    },
                )

            db.add(conv)
            db.flush()
            _auto_tag_pdf_conversation_in_tx(db, conv=conv, title=title, chunks=chunks)
            db.flush()
        return pdf_doc, conv
    except Exception:
        final_path.unlink(missing_ok=True)
        raise


def _require_student_row(db: Session, student_id: str) -> None:
    if db.execute(select(Student.id).where(Student.id == student_id)).scalar_one_or_none() is None:
        raise PdfNotFoundError("Student not found.")


def ingest_pdf_stream(
    db: Session,
    *,
    student_id: str,
    file_stream: BinaryIO,
    original_filename: str | None,
    content_type: str | None = None,
    title: str | None = None,
    paths: StoragePaths | None = None,
) -> tuple[PdfDocument, TopicConversation]:
    """Stream, validate, chunk, index in FTS5, and atomically persist a PDF upload."""
    _require_student_row(db, student_id)
    resolved_paths = paths if paths is not None else settings.storage_paths
    safe_filename = sanitize_original_filename(original_filename)
    resolved_title = derive_pdf_title(title, safe_filename)
    used_bytes = get_student_pdf_usage_bytes(db, student_id=student_id)

    writer = _StreamingTempPdfWriter(
        resolved_paths.pdfs_dir,
        max_file_bytes=settings.pdf_max_bytes,
        used_bytes=used_bytes,
        total_quota_bytes=settings.pdf_total_quota_bytes,
    )
    try:
        while True:
            chunk = file_stream.read(PDF_CHUNK_READ_BYTES)
            if not chunk:
                break
            writer.write_chunk(chunk)
        temp_path, total_bytes, sha256_hex = writer.finalize_handle()
        page_count, total_chars, chunks = _validate_and_extract_pdf(
            temp_path,
            total_bytes,
            max_pages=settings.pdf_max_pages,
            max_extracted_chars=settings.pdf_max_extracted_chars,
        )
        return _persist_validated_pdf(
            db,
            student_id=student_id,
            temp_path=temp_path,
            pdfs_dir=resolved_paths.pdfs_dir,
            title=resolved_title,
            original_filename=safe_filename,
            content_type=(content_type or "application/pdf")[:64],
            file_size_bytes=total_bytes,
            sha256_hex=sha256_hex,
            page_count=page_count,
            extracted_text_chars=total_chars,
            chunks=chunks,
        )
    except BaseException:
        writer.cleanup()
        raise


async def ingest_pdf_upload_file(
    db: Session,
    *,
    student_id: str,
    upload_file: UploadFile,
    title: str | None = None,
    paths: StoragePaths | None = None,
) -> tuple[PdfDocument, TopicConversation]:
    """Async streaming variant for FastAPI UploadFile in 64 KB chunks."""
    _require_student_row(db, student_id)
    resolved_paths = paths if paths is not None else settings.storage_paths
    safe_filename = sanitize_original_filename(upload_file.filename)
    resolved_title = derive_pdf_title(title, safe_filename)
    used_bytes = get_student_pdf_usage_bytes(db, student_id=student_id)

    writer = _StreamingTempPdfWriter(
        resolved_paths.pdfs_dir,
        max_file_bytes=settings.pdf_max_bytes,
        used_bytes=used_bytes,
        total_quota_bytes=settings.pdf_total_quota_bytes,
    )
    try:
        while True:
            chunk = await upload_file.read(PDF_CHUNK_READ_BYTES)
            if not chunk:
                break
            writer.write_chunk(chunk)
        temp_path, total_bytes, sha256_hex = writer.finalize_handle()
        page_count, total_chars, chunks = _validate_and_extract_pdf(
            temp_path,
            total_bytes,
            max_pages=settings.pdf_max_pages,
            max_extracted_chars=settings.pdf_max_extracted_chars,
        )
        return _persist_validated_pdf(
            db,
            student_id=student_id,
            temp_path=temp_path,
            pdfs_dir=resolved_paths.pdfs_dir,
            title=resolved_title,
            original_filename=safe_filename,
            content_type=(upload_file.content_type or "application/pdf")[:64],
            file_size_bytes=total_bytes,
            sha256_hex=sha256_hex,
            page_count=page_count,
            extracted_text_chars=total_chars,
            chunks=chunks,
        )
    except BaseException:
        writer.cleanup()
        raise


def get_owned_pdf_document(db: Session, *, student_id: str, pdf_id: str) -> PdfDocument:
    pdf_doc = db.execute(
        select(PdfDocument).where(PdfDocument.id == pdf_id, PdfDocument.student_id == student_id)
    ).scalar_one_or_none()
    if pdf_doc is None:
        raise PdfNotFoundError("PDF document not found.")
    return pdf_doc


def get_pdf_linked_conversation(db: Session, *, student_id: str, pdf_id: str) -> TopicConversation | None:
    return db.execute(
        select(TopicConversation)
        .where(
            TopicConversation.student_id == student_id,
            TopicConversation.pdf_document_id == pdf_id,
        )
        .order_by(TopicConversation.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()


def get_pdf_linked_conversation_id(db: Session, *, student_id: str, pdf_id: str) -> str | None:
    conv = get_pdf_linked_conversation(db, student_id=student_id, pdf_id=pdf_id)
    return conv.id if conv is not None else None


def list_owned_pdf_documents(
    db: Session,
    *,
    student_id: str,
    q: str | None = None,
) -> list[tuple[PdfDocument, TopicConversation | None]]:
    stmt = select(PdfDocument).where(PdfDocument.student_id == student_id)
    if q is not None and q.strip():
        escaped = q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        linked_conv_match = exists(
            select(1).where(
                TopicConversation.student_id == student_id,
                TopicConversation.pdf_document_id == PdfDocument.id,
                or_(
                    TopicConversation.general_category.ilike(pattern, escape="\\"),
                    TopicConversation.language_slug.ilike(pattern, escape="\\"),
                    exists(
                        select(1).where(
                            ConversationTag.conversation_id == TopicConversation.id,
                            or_(
                                exists(
                                    select(1).where(
                                        Topic.id == ConversationTag.topic_id,
                                        Topic.title.ilike(pattern, escape="\\"),
                                    )
                                ),
                                exists(
                                    select(1).where(
                                        Subtopic.id == ConversationTag.subtopic_id,
                                        Subtopic.title.ilike(pattern, escape="\\"),
                                    )
                                ),
                            ),
                        )
                    ),
                ),
            )
        )
        stmt = stmt.where(
            or_(
                PdfDocument.title.ilike(pattern, escape="\\"),
                PdfDocument.original_filename.ilike(pattern, escape="\\"),
                linked_conv_match,
            )
        )
    stmt = stmt.order_by(PdfDocument.created_at.desc(), PdfDocument.id.desc())
    docs = list(db.execute(stmt).scalars().all())
    if not docs:
        return []

    doc_ids = [d.id for d in docs]
    conv_rows = list(
        db.execute(
            select(TopicConversation)
            .where(
                TopicConversation.student_id == student_id,
                TopicConversation.pdf_document_id.in_(doc_ids),
            )
            .order_by(TopicConversation.created_at.desc())
        ).scalars()
    )
    conv_by_pdf: dict[str, TopicConversation] = {}
    for conv in conv_rows:
        if conv.pdf_document_id and conv.pdf_document_id not in conv_by_pdf:
            conv_by_pdf[conv.pdf_document_id] = conv

    return [(doc, conv_by_pdf.get(doc.id)) for doc in docs]


def delete_pdf_document(
    db: Session,
    *,
    student_id: str,
    pdf_id: str,
    pdfs_dir: Path | None = None,
) -> None:
    """Atomically delete linked conversations, FTS5 rows, chunks, and PdfDocument, then remove disk file."""
    pdf_doc = get_owned_pdf_document(db, student_id=student_id, pdf_id=pdf_id)
    stored_relpath = pdf_doc.stored_relpath
    resolved_dir = pdfs_dir if pdfs_dir is not None else settings.storage_paths.pdfs_dir

    with transaction_scope(db):
        linked_convs = list(
            db.execute(
                select(TopicConversation).where(
                    TopicConversation.student_id == student_id,
                    TopicConversation.pdf_document_id == pdf_doc.id,
                )
            ).scalars()
        )
        for conv in linked_convs:
            delete_conversation_records_in_tx(db, conv)

        db.execute(
            text("DELETE FROM pdf_chunks_fts WHERE pdf_document_id = :pid"),
            {"pid": pdf_doc.id},
        )
        db.execute(delete(PdfChunk).where(PdfChunk.pdf_document_id == pdf_doc.id))
        db.delete(pdf_doc)

    # Remove managed disk file only after DB commit succeeds.
    try:
        file_path = resolve_pdf_file_path(resolved_dir, stored_relpath)
        file_path.unlink(missing_ok=True)
    except OSError:
        pass


def sanitize_fts5_query(query_text: str) -> str | None:
    """Convert arbitrary user text (including C++/punctuation) into a safe quoted FTS5 OR query."""
    raw_tokens = _FTS_TOKEN_RE.findall(query_text)
    tokens: list[str] = []
    seen: set[str] = set()
    for raw in raw_tokens:
        lower = raw.lower()
        if lower in _STOP_WORDS or lower in seen:
            continue
        seen.add(lower)
        escaped = raw.replace('"', '""')
        tokens.append(f'"{escaped}"')
        if len(tokens) >= 12:
            break
    return " OR ".join(tokens) if tokens else None


def _extract_requested_pages(query_text: str) -> list[int]:
    pages: list[int] = []
    seen: set[int] = set()
    for start_s, end_s in _PAGE_REF_RE.findall(query_text):
        start_p = int(start_s)
        end_p = int(end_s) if end_s else start_p
        if end_p < start_p:
            start_p, end_p = end_p, start_p
        for p in range(max(1, start_p), min(start_p + 5, end_p + 1)):
            if p not in seen:
                seen.add(p)
                pages.append(p)
            if len(pages) >= 6:
                return pages
    return pages


def retrieve_pdf_chunks_for_query(
    db: Session,
    *,
    pdf_document_id: str,
    query_text: str,
    max_chars: int = PDF_EXCERPTS_MAX_CHARS,
) -> list[PdfChunk]:
    """Retrieve relevant PDF chunks via explicit page boost + SQLite FTS5 BM25, falling back to earliest chunks."""
    selected: list[PdfChunk] = []
    seen_ids: set[str] = set()

    def _add_chunk(chunk: PdfChunk) -> None:
        if chunk.id not in seen_ids:
            seen_ids.add(chunk.id)
            selected.append(chunk)

    # 1. Explicit page-reference boost
    requested_pages = _extract_requested_pages(query_text)
    if requested_pages:
        page_candidates = list(
            db.execute(
                select(PdfChunk)
                .where(PdfChunk.pdf_document_id == pdf_document_id)
                .order_by(PdfChunk.chunk_index.asc())
            ).scalars()
        )
        for ch in page_candidates:
            if any(ch.page_start <= p <= ch.page_end for p in requested_pages):
                _add_chunk(ch)
                if len(selected) >= 4:
                    break

    # 2. Sanitized FTS5 BM25 query
    fts_query = sanitize_fts5_query(query_text)
    if fts_query:
        rows = db.execute(
            text(
                "SELECT c.id FROM pdf_chunks_fts "
                "JOIN pdf_chunks c ON c.id = pdf_chunks_fts.chunk_id "
                "WHERE pdf_chunks_fts.pdf_document_id = :pid "
                "AND pdf_chunks_fts MATCH :fts_query "
                "ORDER BY bm25(pdf_chunks_fts) ASC, c.chunk_index ASC "
                "LIMIT 8"
            ),
            {"pid": pdf_document_id, "fts_query": fts_query},
        ).fetchall()
        matched_ids = [r[0] for r in rows]
        if matched_ids:
            chunk_map = {
                ch.id: ch
                for ch in db.execute(select(PdfChunk).where(PdfChunk.id.in_(matched_ids))).scalars()
            }
            for cid in matched_ids:
                if cid in chunk_map:
                    _add_chunk(chunk_map[cid])

    # 3. Broad prompt fallback (earliest chunks)
    if not selected:
        earliest = list(
            db.execute(
                select(PdfChunk)
                .where(PdfChunk.pdf_document_id == pdf_document_id)
                .order_by(PdfChunk.chunk_index.asc())
                .limit(6)
            ).scalars()
        )
        for ch in earliest:
            _add_chunk(ch)

    # Fit within hard character budget
    bounded: list[PdfChunk] = []
    used = 0
    for ch in selected:
        header = (
            f"[Page {ch.page_start}]\n"
            if ch.page_start == ch.page_end
            else f"[Pages {ch.page_start}-{ch.page_end}]\n"
        )
        entry_len = len(header) + len(ch.content) + (2 if bounded else 0)
        if not bounded or used + entry_len <= max_chars:
            bounded.append(ch)
            used += entry_len
            if used >= max_chars:
                break
        else:
            break
    return bounded


def format_pdf_excerpts_for_prompt(chunks: list[PdfChunk], *, max_chars: int = PDF_EXCERPTS_MAX_CHARS) -> str:
    if not chunks:
        return "(no PDF excerpts available)"
    parts: list[str] = []
    used = 0
    for ch in chunks:
        label = f"[Page {ch.page_start}]" if ch.page_start == ch.page_end else f"[Pages {ch.page_start}-{ch.page_end}]"
        block = f"{label}\n{ch.content.strip()}"
        sep = "\n\n" if parts else ""
        if not parts and len(block) > max_chars:
            return block[: max(0, max_chars - 3)].rstrip() + "..."
        if used + len(sep) + len(block) > max_chars:
            break
        parts.append(sep + block)
        used += len(sep) + len(block)
    return "".join(parts)


def recover_interrupted_pdf_summaries(db_path: Path | None = None) -> int:
    """On startup, mark leftover pending/processing PDF summaries as interrupted without creating/migrating DB."""
    target_path = db_path if db_path is not None else settings.resolved_db_path
    if not target_path.is_file():
        return 0

    conn: sqlite3.Connection | None = None
    try:
        conn = sqlite3.connect(str(target_path), timeout=2.0)
        conn.execute("PRAGMA busy_timeout=2000;")
        has_table = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='pdf_documents'"
        ).fetchone()
        if has_table is None:
            return 0
        now_iso = utc_now().isoformat()
        with conn:
            cur = conn.execute(
                "UPDATE pdf_documents "
                "SET summary_status = 'interrupted', "
                "    summary_error = 'Summarization was interrupted by restart. Click Retry to resume.', "
                "    updated_at = ? "
                "WHERE summary_status IN ('pending', 'processing')",
                (now_iso,),
            )
            return int(cur.rowcount or 0)
    except (sqlite3.Error, OSError):
        return 0
    finally:
        if conn is not None:
            conn.close()


def _group_chunks_into_segments(
    chunks: list[ChunkDraft],
    *,
    max_segment_chars: int = PDF_SUMMARY_SEGMENT_CHARS,
) -> list[str]:
    segments: list[str] = []
    current_parts: list[str] = []
    current_len = 0
    for ch in chunks:
        label = f"[Page {ch.page_start}]" if ch.page_start == ch.page_end else f"[Pages {ch.page_start}-{ch.page_end}]"
        piece = f"{label}\n{ch.content.strip()}"
        if current_parts and current_len + 2 + len(piece) > max_segment_chars:
            segments.append("\n\n".join(current_parts))
            current_parts = [piece]
            current_len = len(piece)
        else:
            current_parts.append(piece)
            current_len += len(piece) + (2 if len(current_parts) > 1 else 0)
    if current_parts:
        segments.append("\n\n".join(current_parts))
    return segments


def _acquire_admission_lease_with_yield(retry_delay_seconds: float) -> AdmissionLease | None:
    """Acquire background AdmissionLease with up to 2 short yields so interactive chat is never starved."""
    for attempt in range(3):
        try:
            return AdmissionLease(ai_admission, background=True)
        except AIAdmissionBusyError:
            if attempt < 2 and retry_delay_seconds > 0:
                time.sleep(retry_delay_seconds)
    return None


def _map_summary_llm_error(exc: LLMProviderError) -> tuple[str, str]:
    if isinstance(exc, LLMCancelledError):
        return "interrupted", "Summarization was cancelled. Click Retry Summary to resume."
    if isinstance(exc, LLMTimeoutError):
        return "failed", "Local AI timed out while summarizing this PDF."
    if isinstance(exc, LLMModelUnavailableError):
        return "failed", "Configured local model is not installed."
    if isinstance(exc, LLMConnectionError):
        return "failed", "Local AI runtime is unreachable."
    if isinstance(exc, LLMMalformedResponseError):
        return "failed", "Local AI returned an invalid summary response."
    return "failed", "Local AI summarization failed."


def _cap_summary_markdown(raw_text: str, max_chars: int = PDF_SUMMARY_MAX_CHARS) -> str:
    cleaned = raw_text.strip()
    if len(cleaned) <= max_chars:
        return cleaned
    trimmed = cleaned[: max_chars - 3]
    last_nl = trimmed.rfind("\n")
    if last_nl > max_chars // 2:
        trimmed = trimmed[:last_nl]
    return trimmed.rstrip() + "..."


def run_pdf_summarization(
    pdf_id: str,
    *,
    session_factory: sessionmaker | None = None,
    provider: LLMProvider | None = None,
    retry_delay_seconds: float = 0.75,
) -> str:
    """Cooperative per-segment background summarization with short DB transactions and per-step admission."""
    factory = session_factory if session_factory is not None else SessionLocal
    llm = provider if provider is not None else OllamaProvider()

    # Phase 1: Short transaction to load chunks (as plain dataclasses) and mark status="processing"
    with factory() as db:
        pdf_doc = db.execute(select(PdfDocument).where(PdfDocument.id == pdf_id)).scalar_one_or_none()
        if pdf_doc is None:
            return "missing"
        pdf_title = pdf_doc.title
        chunk_rows = list(
            db.execute(
                select(PdfChunk)
                .where(PdfChunk.pdf_document_id == pdf_id)
                .order_by(PdfChunk.chunk_index.asc())
            ).scalars()
        )
        chunks = [
            ChunkDraft(
                chunk_index=ch.chunk_index,
                page_start=ch.page_start,
                page_end=ch.page_end,
                content=ch.content,
                char_count=ch.char_count,
            )
            for ch in chunk_rows
        ]
        with transaction_scope(db):
            pdf_doc.summary_status = "processing"
            pdf_doc.summary_error = None
            pdf_doc.updated_at = utc_now()

    final_status = "failed"
    final_summary: str | None = None
    final_error: str | None = None

    if not chunks:
        final_error = "PDF contains no extractable text chunks."
    else:
        segments = _group_chunks_into_segments(chunks)
        seg_tmpl = prompt_registry.get("pdf_summary_segment", version=1)
        synth_tmpl = prompt_registry.get("pdf_summary_synthesize", version=1)

        try:
            if len(segments) == 1:
                lease = _acquire_admission_lease_with_yield(retry_delay_seconds)
                if lease is None:
                    final_status = "interrupted"
                    final_error = "Local AI was busy; click Retry Summary when idle."
                else:
                    try:
                        prompt_text = synth_tmpl.render(title=pdf_title, notes_text=segments[0])
                        res = llm.chat(
                            LLMChatRequest(
                                messages=[
                                    LLMChatMessage(
                                        role="system",
                                        content="You write concise, accurate Markdown study summaries.",
                                    ),
                                    LLMChatMessage(role="user", content=prompt_text),
                                ],
                                temperature=0.2,
                            )
                        )
                    finally:
                        lease.release()
                    if res.text.strip():
                        final_status = "ready"
                        final_summary = _cap_summary_markdown(res.text)
                    else:
                        final_status = "failed"
                        final_error = "Local AI returned an empty summary."
            else:
                segment_notes: list[str] = []
                total_parts = len(segments)
                interrupted_busy = False
                for idx, seg_text in enumerate(segments, start=1):
                    lease = _acquire_admission_lease_with_yield(retry_delay_seconds)
                    if lease is None:
                        interrupted_busy = True
                        break
                    try:
                        seg_prompt = seg_tmpl.render(
                            title=pdf_title,
                            part_number=idx,
                            total_parts=total_parts,
                            segment_text=seg_text,
                        )
                        seg_res = llm.chat(
                            LLMChatRequest(
                                messages=[
                                    LLMChatMessage(
                                        role="system",
                                        content="Extract concise, grounded bullet notes from the excerpt.",
                                    ),
                                    LLMChatMessage(role="user", content=seg_prompt),
                                ],
                                temperature=0.2,
                            )
                        )
                    finally:
                        lease.release()

                    note = seg_res.text.strip()
                    if note:
                        segment_notes.append(f"Part {idx}:\n{note[:900]}")

                if interrupted_busy:
                    final_status = "interrupted"
                    final_error = "Local AI was busy; click Retry Summary when idle."
                elif not segment_notes:
                    final_status = "failed"
                    final_error = "Local AI returned empty segment notes."
                else:
                    combined_notes = "\n\n".join(segment_notes)[:PDF_SUMMARY_SEGMENT_CHARS]
                    lease = _acquire_admission_lease_with_yield(retry_delay_seconds)
                    if lease is None:
                        final_status = "interrupted"
                        final_error = "Local AI was busy; click Retry Summary when idle."
                    else:
                        try:
                            synth_prompt = synth_tmpl.render(title=pdf_title, notes_text=combined_notes)
                            synth_res = llm.chat(
                                LLMChatRequest(
                                    messages=[
                                        LLMChatMessage(
                                            role="system",
                                            content="You write concise, accurate Markdown study summaries.",
                                        ),
                                        LLMChatMessage(role="user", content=synth_prompt),
                                    ],
                                    temperature=0.2,
                                )
                            )
                        finally:
                            lease.release()
                        if synth_res.text.strip():
                            final_status = "ready"
                            final_summary = _cap_summary_markdown(synth_res.text)
                        else:
                            final_status = "failed"
                            final_error = "Local AI returned an empty summary."
        except LLMProviderError as exc:
            final_status, final_error = _map_summary_llm_error(exc)
        except Exception:
            final_status = "failed"
            final_error = "Unexpected error during PDF summarization."

    # Phase 3: Short transaction to persist final summary/error
    with factory() as db:
        pdf_doc = db.execute(select(PdfDocument).where(PdfDocument.id == pdf_id)).scalar_one_or_none()
        if pdf_doc is None:
            return "missing"
        with transaction_scope(db):
            if final_status == "ready" and final_summary:
                pdf_doc.ai_summary = final_summary
                pdf_doc.summary_status = "ready"
                pdf_doc.summary_error = None
            else:
                pdf_doc.summary_status = final_status
                pdf_doc.summary_error = (final_error or "PDF summarization failed.")[:255]
            pdf_doc.updated_at = utc_now()
    return final_status
