from __future__ import annotations

import json
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import transaction_scope
from app.models.code_library import CodeLibraryEntry
from app.models.curriculum import Concept, Topic
from app.models.student import utc_now
from app.schemas.code_library import (
    MAX_CODE_BYTES,
    CodeLibraryEntryCreate,
    CodeLibraryEntryResponse,
    CodeLibraryEntryUpdate,
)


class CodeLibraryValidationError(ValueError):
    """Raised when a code library operation violates domain or reference rules."""


def _parse_tags(raw: str) -> list[str]:
    try:
        parsed = json.loads(raw)
        return [str(x) for x in parsed] if isinstance(parsed, list) else []
    except Exception:
        return []


def _to_response(entry: CodeLibraryEntry) -> CodeLibraryEntryResponse:
    return CodeLibraryEntryResponse(
        id=entry.id,
        student_id=entry.student_id,
        title=entry.title,
        description=entry.description,
        language_slug=entry.language_slug,  # type: ignore[arg-type]
        code=entry.code,
        tags=_parse_tags(entry.tags_json),
        topic_id=entry.topic_id,
        concept_id=entry.concept_id,
        created_at=entry.created_at,
        updated_at=entry.updated_at,
    )


def _validate_refs(db: Session, *, topic_id: str | None, concept_id: str | None) -> None:
    if topic_id is not None:
        topic = db.execute(select(Topic.id).where(Topic.id == topic_id)).scalar_one_or_none()
        if topic is None:
            raise CodeLibraryValidationError("Referenced topic_id does not exist.")
    if concept_id is not None:
        concept = db.execute(select(Concept.id).where(Concept.id == concept_id)).scalar_one_or_none()
        if concept is None:
            raise CodeLibraryValidationError("Referenced concept_id does not exist.")


def list_entries(
    db: Session,
    student_id: str,
    *,
    q: str | None = None,
    language_slug: str | None = None,
    topic_id: str | None = None,
    concept_id: str | None = None,
    tag: str | None = None,
) -> list[CodeLibraryEntryResponse]:
    stmt = (
        select(CodeLibraryEntry)
        .where(CodeLibraryEntry.student_id == student_id)
        .order_by(CodeLibraryEntry.updated_at.desc(), CodeLibraryEntry.title.asc())
    )
    if language_slug is not None:
        stmt = stmt.where(CodeLibraryEntry.language_slug == language_slug)
    if topic_id is not None:
        stmt = stmt.where(CodeLibraryEntry.topic_id == topic_id)
    if concept_id is not None:
        stmt = stmt.where(CodeLibraryEntry.concept_id == concept_id)

    rows = db.execute(stmt).scalars().all()
    q_norm = q.strip().lower() if q and q.strip() else None
    tag_norm = tag.strip().lower() if tag and tag.strip() else None

    results: list[CodeLibraryEntryResponse] = []
    for r in rows:
        tags = _parse_tags(r.tags_json)
        if tag_norm is not None and not any(t.lower() == tag_norm for t in tags):
            continue
        if q_norm is not None:
            haystack = f"{r.title} {r.description} {' '.join(tags)}".lower()
            if q_norm not in haystack:
                continue
        results.append(_to_response(r))
    return results


def create_entry(
    db: Session,
    student_id: str,
    payload: CodeLibraryEntryCreate,
) -> CodeLibraryEntryResponse:
    if len(payload.code.encode("utf-8")) > MAX_CODE_BYTES:
        raise CodeLibraryValidationError(f"Source code exceeds {MAX_CODE_BYTES} UTF-8 bytes.")
    _validate_refs(db, topic_id=payload.topic_id, concept_id=payload.concept_id)

    now = utc_now()
    with transaction_scope(db):
        entry = CodeLibraryEntry(
            student_id=student_id,
            title=payload.title,
            description=payload.description,
            language_slug=payload.language_slug,
            code=payload.code,
            tags_json=json.dumps(payload.tags),
            topic_id=payload.topic_id,
            concept_id=payload.concept_id,
            created_at=now,
            updated_at=now,
        )
        db.add(entry)
    db.refresh(entry)
    return _to_response(entry)


def get_entry(
    db: Session,
    student_id: str,
    entry_id: str,
) -> CodeLibraryEntryResponse | None:
    entry = db.execute(
        select(CodeLibraryEntry).where(
            CodeLibraryEntry.id == entry_id,
            CodeLibraryEntry.student_id == student_id,
        )
    ).scalar_one_or_none()
    return _to_response(entry) if entry else None


def update_entry(
    db: Session,
    student_id: str,
    entry_id: str,
    payload: CodeLibraryEntryUpdate,
) -> CodeLibraryEntryResponse | None:
    fields = payload.model_fields_set
    if "code" in fields and payload.code is not None:
        if len(payload.code.encode("utf-8")) > MAX_CODE_BYTES:
            raise CodeLibraryValidationError(f"Source code exceeds {MAX_CODE_BYTES} UTF-8 bytes.")
    _validate_refs(
        db,
        topic_id=payload.topic_id if "topic_id" in fields else None,
        concept_id=payload.concept_id if "concept_id" in fields else None,
    )

    with transaction_scope(db):
        entry = db.execute(
            select(CodeLibraryEntry).where(
                CodeLibraryEntry.id == entry_id,
                CodeLibraryEntry.student_id == student_id,
            )
        ).scalar_one_or_none()
        if entry is None:
            return None

        if "title" in fields and payload.title is not None:
            entry.title = payload.title
        if "description" in fields and payload.description is not None:
            entry.description = payload.description
        if "language_slug" in fields and payload.language_slug is not None:
            entry.language_slug = payload.language_slug
        if "code" in fields and payload.code is not None:
            entry.code = payload.code
        if "tags" in fields and payload.tags is not None:
            entry.tags_json = json.dumps(payload.tags)
        if "topic_id" in fields:
            entry.topic_id = payload.topic_id
        if "concept_id" in fields:
            entry.concept_id = payload.concept_id
        entry.updated_at = utc_now()

    db.refresh(entry)
    return _to_response(entry)


def delete_entry(db: Session, student_id: str, entry_id: str) -> bool:
    with transaction_scope(db):
        entry = db.execute(
            select(CodeLibraryEntry).where(
                CodeLibraryEntry.id == entry_id,
                CodeLibraryEntry.student_id == student_id,
            )
        ).scalar_one_or_none()
        if entry is None:
            return False
        db.delete(entry)
    return True
