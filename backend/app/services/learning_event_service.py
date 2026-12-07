import hashlib
import json
from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.session import transaction_scope
from app.models.curriculum import (
    ContentItem,
    ContentVersion,
    LearningObjective,
    ProgrammingLanguage,
    Subtopic,
    Topic,
)
from app.models.learning_event import LearningEvent
from app.repositories.student_repo import get_local_student
from app.services.learning_profile_derivation import derive_for_event
from app.schemas.learning_event import (
    CANONICAL_EVENT_TYPES,
    LearningEventCreate,
    LearningEventResponse,
)

MAX_DETAILS_BYTES = 16384
MAX_METADATA_BYTES = 4096
MIN_OCCURRED_AT = datetime(2024, 1, 1, tzinfo=timezone.utc)
FORBIDDEN_PRIVACY_KEYS = {"transcript", "raw_messages", "messages", "raw_transcript"}


class EventValidationError(ValueError):
    """Raised when an event fails schema, reference, size, or privacy validation."""


class EventConflictError(ValueError):
    """Raised when an idempotency_key is reused with a different canonical payload."""


class StudentNotFoundError(ValueError):
    """Raised when no local student profile exists."""


def _check_privacy_keys(obj: dict, location: str) -> None:
    for k in obj:
        if k.lower() in FORBIDDEN_PRIVACY_KEYS:
            raise EventValidationError(f"Prohibited transcript key '{k}' in {location}.")


def _canonical_hash(payload: LearningEventCreate, occurred_at: datetime) -> str:
    canonical = json.dumps(
        {
            "event_type": payload.event_type,
            "schema_version": payload.schema_version,
            "occurred_at": occurred_at.astimezone(timezone.utc).isoformat(),
            "details": payload.details,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _to_response(row: LearningEvent) -> LearningEventResponse:
    return LearningEventResponse(
        id=row.id,
        student_id=row.student_id,
        event_type=row.event_type,
        schema_version=row.schema_version,
        idempotency_key=row.idempotency_key,
        occurred_at=row.occurred_at,
        recorded_at=row.recorded_at,
        source_module=row.source_module,
        evidence_origin=row.evidence_origin,
        subject_id=row.subject_id,
        topic_id=row.topic_id,
        subtopic_id=row.subtopic_id,
        concept_id=row.concept_id,
        learning_objective_id=row.learning_objective_id,
        language_slug=row.language_slug,
        content_item_id=row.content_item_id,
        content_version_id=row.content_version_id,
        session_id=row.session_id,
        outcome_status=row.outcome_status,
        details=json.loads(row.details_json),
        metadata=json.loads(row.metadata_json) if row.metadata_json else None,
    )


def record_learning_event(db: Session, payload: LearningEventCreate) -> tuple[str, LearningEventResponse]:
    if payload.schema_version != 1:
        raise EventValidationError(f"Unsupported schema_version: {payload.schema_version}")
    if payload.event_type not in CANONICAL_EVENT_TYPES:
        raise EventValidationError(f"Unsupported event_type: {payload.event_type}")

    details_str = json.dumps(payload.details, sort_keys=True)
    if len(details_str.encode("utf-8")) > MAX_DETAILS_BYTES:
        raise EventValidationError("Event details exceed 16 KB limit.")
    _check_privacy_keys(payload.details, "details")

    metadata_str: str | None = None
    if payload.metadata is not None:
        metadata_str = json.dumps(payload.metadata, sort_keys=True)
        if len(metadata_str.encode("utf-8")) > MAX_METADATA_BYTES:
            raise EventValidationError("Event metadata exceeds 4 KB limit.")
        _check_privacy_keys(payload.metadata, "metadata")

    if payload.event_type == "tutor.temporary_chat.signal_approved":
        if payload.details.get("approval_status") != "approved":
            raise EventValidationError("Temporary-chat signal requires approval_status='approved'.")
        if "conversation_id" in payload.details:
            raise EventValidationError("Temporary-chat signal must not include conversation_id.")

    now_utc = datetime.now(timezone.utc)
    occurred_at = payload.occurred_at or now_utc
    if occurred_at.tzinfo is None:
        occurred_at = occurred_at.replace(tzinfo=timezone.utc)
    if occurred_at > now_utc + timedelta(minutes=5) or occurred_at < MIN_OCCURRED_AT:
        raise EventValidationError("occurred_at is outside allowed UTC bounds.")

    student = get_local_student(db)
    if student is None:
        raise StudentNotFoundError("Local student profile not found.")

    # Cross-reference validation
    if payload.topic_id is not None:
        topic = db.execute(select(Topic).where(Topic.id == payload.topic_id)).scalar_one_or_none()
        if topic is None:
            raise EventValidationError("Referenced topic_id not found.")
        if topic.language_id is not None and payload.language_slug is not None:
            lang = db.execute(select(ProgrammingLanguage).where(ProgrammingLanguage.id == topic.language_id)).scalar_one()
            if lang.slug != payload.language_slug:
                raise EventValidationError("Topic language disagrees with language_slug.")
        if payload.subtopic_id is not None:
            sub = db.execute(select(Subtopic).where(Subtopic.id == payload.subtopic_id)).scalar_one_or_none()
            if sub is None or sub.topic_id != topic.id:
                raise EventValidationError("Subtopic does not belong to referenced topic_id.")
        if payload.learning_objective_id is not None:
            obj = db.execute(
                select(LearningObjective).where(LearningObjective.id == payload.learning_objective_id)
            ).scalar_one_or_none()
            if obj is None or obj.topic_id != topic.id:
                raise EventValidationError("LearningObjective does not belong to referenced topic_id.")

    if payload.content_version_id is not None:
        cv = db.execute(select(ContentVersion).where(ContentVersion.id == payload.content_version_id)).scalar_one_or_none()
        if cv is None:
            raise EventValidationError("Referenced content_version_id not found.")
        if payload.content_item_id is not None and cv.content_item_id != payload.content_item_id:
            raise EventValidationError("content_version_id does not belong to content_item_id.")

    p_hash = _canonical_hash(payload, occurred_at)

    existing = db.execute(
        select(LearningEvent).where(
            LearningEvent.student_id == student.id,
            LearningEvent.idempotency_key == payload.idempotency_key,
        )
    ).scalar_one_or_none()
    if existing is not None:
        if existing.payload_hash == p_hash:
            return "replayed", _to_response(existing)
        raise EventConflictError("idempotency_key already used with a different payload.")

    row = LearningEvent(
        student_id=student.id,
        event_type=payload.event_type,
        schema_version=payload.schema_version,
        idempotency_key=payload.idempotency_key,
        payload_hash=p_hash,
        occurred_at=occurred_at,
        source_module=payload.source_module,
        evidence_origin=payload.evidence_origin,
        subject_id=payload.subject_id,
        topic_id=payload.topic_id,
        subtopic_id=payload.subtopic_id,
        concept_id=payload.concept_id,
        learning_objective_id=payload.learning_objective_id,
        language_slug=payload.language_slug,
        content_item_id=payload.content_item_id,
        content_version_id=payload.content_version_id,
        session_id=payload.session_id,
        outcome_status=payload.outcome_status,
        details_json=details_str,
        metadata_json=metadata_str,
    )
    try:
        with transaction_scope(db):
            db.add(row)
            db.flush()
    except IntegrityError:
        db.rollback()
        winner = db.execute(
            select(LearningEvent).where(
                LearningEvent.student_id == student.id,
                LearningEvent.idempotency_key == payload.idempotency_key,
            )
        ).scalar_one_or_none()
        if winner is not None and winner.payload_hash == p_hash:
            return "replayed", _to_response(winner)
        raise EventConflictError("idempotency_key already used with a different payload.")

    response = _to_response(row)
    derive_for_event(db, row.id)
    return "created", response


def list_learning_events(
    db: Session,
    *,
    event_type: str | None = None,
    topic_id: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[LearningEventResponse]:
    student = get_local_student(db)
    if student is None:
        return []
    stmt = select(LearningEvent).where(LearningEvent.student_id == student.id)
    if event_type is not None:
        stmt = stmt.where(LearningEvent.event_type == event_type)
    if topic_id is not None:
        stmt = stmt.where(LearningEvent.topic_id == topic_id)
    stmt = (
        stmt.order_by(LearningEvent.occurred_at.desc(), LearningEvent.recorded_at.desc(), LearningEvent.id.desc())
        .limit(limit)
        .offset(offset)
    )
    rows = db.execute(stmt).scalars().all()
    return [_to_response(r) for r in rows]
