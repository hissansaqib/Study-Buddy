from typing import Annotated
from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings
from app.db.session import get_db, transaction_scope
from app.models.ai_tutor import ConversationTag, TopicConversation
from app.models.pdf_document import PdfDocument
from app.models.student import Student, utc_now
from app.repositories.student_repo import get_local_student
from app.schemas.pdf import PdfDocumentResponse, PdfListResponse, PdfQuotaSummary
from app.services.pdf_service import (
    PdfConflictError,
    PdfNotFoundError,
    PdfQuotaExceededError,
    PdfValidationError,
    delete_pdf_document,
    get_owned_pdf_document,
    get_pdf_linked_conversation,
    get_student_pdf_usage_bytes,
    ingest_pdf_upload_file,
    list_owned_pdf_documents,
    resolve_pdf_file_path,
    run_pdf_summarization,
    sanitize_content_disposition_filename,
)
from app.services.tutor_persistence import hydrate_tag_responses, list_tags_for_conversations

router = APIRouter(prefix="/api/pdfs", tags=["pdfs"])


def _require_local_student(db: Session) -> Student:
    student = get_local_student(db)
    if student is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Local student profile not found.",
        )
    return student


def _to_pdf_response(
    db: Session,
    doc: PdfDocument,
    conv: TopicConversation | None,
    *,
    preloaded_tags: list[ConversationTag] | None = None,
) -> PdfDocumentResponse:
    raw_tags = (
        preloaded_tags
        if preloaded_tags is not None
        else (list_tags_for_conversations(db, [conv.id]).get(conv.id, []) if conv is not None else [])
    )
    return PdfDocumentResponse(
        id=doc.id,
        title=doc.title,
        original_filename=doc.original_filename,
        content_type=doc.content_type,
        file_size_bytes=doc.file_size_bytes,
        sha256_hex=doc.sha256_hex,
        page_count=doc.page_count,
        extracted_text_chars=doc.extracted_text_chars,
        ai_summary=doc.ai_summary,
        summary_status=doc.summary_status,  # type: ignore[arg-type]
        summary_error=doc.summary_error,
        conversation_id=conv.id if conv is not None else None,
        language_slug=conv.language_slug if conv is not None else None,
        general_category=conv.general_category if conv is not None else None,
        tags=hydrate_tag_responses(db, raw_tags),
        created_at=doc.created_at,
        updated_at=doc.updated_at,
    )


def _session_factory_from_db(db: Session) -> sessionmaker:
    return sessionmaker(autocommit=False, autoflush=False, bind=db.get_bind())


@router.post("/upload", response_model=PdfDocumentResponse, status_code=status.HTTP_201_CREATED)
async def upload_pdf_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    title: Annotated[str | None, Form(max_length=200)] = None,
    db: Session = Depends(get_db),
) -> PdfDocumentResponse:
    student = _require_local_student(db)
    try:
        pdf_doc, conv = await ingest_pdf_upload_file(
            db,
            student_id=student.id,
            upload_file=file,
            title=title,
            paths=settings.storage_paths,
        )
    except PdfQuotaExceededError as exc:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail={"code": exc.code, "message": str(exc)},
        ) from exc
    except PdfValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": exc.code, "message": str(exc)},
        ) from exc
    except PdfNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    background_tasks.add_task(
        run_pdf_summarization,
        pdf_doc.id,
        session_factory=_session_factory_from_db(db),
    )
    return _to_pdf_response(db, pdf_doc, conv)


@router.get("", response_model=PdfListResponse)
def list_pdf_documents(
    q: Annotated[str | None, Query(max_length=200)] = None,
    db: Session = Depends(get_db),
) -> PdfListResponse:
    student = _require_local_student(db)
    pairs = list_owned_pdf_documents(db, student_id=student.id, q=q)
    conv_ids = [conv.id for _, conv in pairs if conv is not None]
    tags_by_conv = list_tags_for_conversations(db, conv_ids)
    used_bytes = get_student_pdf_usage_bytes(db, student_id=student.id)
    return PdfListResponse(
        items=[
            _to_pdf_response(
                db,
                doc,
                conv,
                preloaded_tags=tags_by_conv.get(conv.id, []) if conv is not None else [],
            )
            for doc, conv in pairs
        ],
        quota=PdfQuotaSummary(
            used_bytes=used_bytes,
            quota_bytes=settings.pdf_total_quota_bytes,
            max_file_bytes=settings.pdf_max_bytes,
        ),
    )


@router.get("/{pdf_id}", response_model=PdfDocumentResponse)
def get_pdf_document(
    pdf_id: str,
    db: Session = Depends(get_db),
) -> PdfDocumentResponse:
    student = _require_local_student(db)
    try:
        doc = get_owned_pdf_document(db, student_id=student.id, pdf_id=pdf_id)
    except PdfNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    conv = get_pdf_linked_conversation(db, student_id=student.id, pdf_id=doc.id)
    return _to_pdf_response(db, doc, conv)


@router.get("/{pdf_id}/file")
def download_pdf_file(
    pdf_id: str,
    db: Session = Depends(get_db),
) -> FileResponse:
    student = _require_local_student(db)
    try:
        doc = get_owned_pdf_document(db, student_id=student.id, pdf_id=pdf_id)
        file_path = resolve_pdf_file_path(settings.storage_paths.pdfs_dir, doc.stored_relpath)
    except PdfNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PdfValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Managed PDF file could not be resolved safely.",
        ) from exc

    if not file_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Managed PDF file is missing on disk.",
        )

    safe_name = sanitize_content_disposition_filename(doc.original_filename)
    return FileResponse(
        path=str(file_path),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="{safe_name}"',
            "Cache-Control": "private, no-store",
        },
    )


@router.post("/{pdf_id}/summarize", response_model=PdfDocumentResponse)
def summarize_pdf_document(
    pdf_id: str,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> PdfDocumentResponse:
    student = _require_local_student(db)
    try:
        doc = get_owned_pdf_document(db, student_id=student.id, pdf_id=pdf_id)
    except PdfNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    if doc.summary_status == "processing":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "PDF_SUMMARY_IN_PROGRESS",
                "message": "PDF summarization is already in progress.",
            },
        )

    with transaction_scope(db):
        doc.summary_status = "pending"
        doc.summary_error = None
        doc.updated_at = utc_now()
        db.flush()

    background_tasks.add_task(
        run_pdf_summarization,
        doc.id,
        session_factory=_session_factory_from_db(db),
    )
    conv = get_pdf_linked_conversation(db, student_id=student.id, pdf_id=doc.id)
    return _to_pdf_response(db, doc, conv)


@router.delete("/{pdf_id}")
def remove_pdf_document(
    pdf_id: str,
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    student = _require_local_student(db)
    try:
        delete_pdf_document(
            db,
            student_id=student.id,
            pdf_id=pdf_id,
            pdfs_dir=settings.storage_paths.pdfs_dir,
        )
    except PdfNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PdfConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": exc.code, "message": str(exc)},
        ) from exc
    return {"deleted": True}
