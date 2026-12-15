from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.curriculum import Concept, ProgrammingLanguage, Topic
from app.models.student import new_uuid
from app.schemas.coding_lab import (
    CodingLabExecuteRequest,
    CodingLabExecuteResponse,
    CodingLabStatusResponse,
)
from app.schemas.learning_event import LearningEventCreate
from app.services.execution_adapter import (
    ContainerExecutionAdapter,
    ExecutionAdapter,
    ExecutionRequest,
    validate_execution_request,
)
from app.services.learning_event_service import record_learning_event


class SandboxUnavailableError(RuntimeError):
    """Raised when no hardened execution sandbox is available on the host."""


def get_coding_lab_status(
    adapter: ExecutionAdapter | None = None,
    *,
    force_refresh: bool = False,
    attempt_recovery: bool = False,
) -> CodingLabStatusResponse:
    active_adapter = adapter or ContainerExecutionAdapter()
    if isinstance(active_adapter, ContainerExecutionAdapter):
        s = active_adapter.check_status(
            force_refresh=force_refresh,
            attempt_recovery=attempt_recovery,
        )
    else:
        s = active_adapter.check_status()
    status_reason = getattr(s, "status_reason", "ready" if s.available else "unavailable")
    missing_languages = list(getattr(s, "missing_languages", ()))
    return CodingLabStatusResponse(
        available=s.available,
        runtime=s.runtime,
        reason=s.reason,
        status_reason=status_reason,
        message=s.reason,
        supported_languages=list(s.supported_languages),
        missing_languages=missing_languages,
        limits=s.limits,
    )


def execute_coding_lab(
    db: Session,
    student_id: str,
    req: CodingLabExecuteRequest,
    *,
    adapter: ExecutionAdapter | None = None,
) -> CodingLabExecuteResponse:
    exec_req = ExecutionRequest(
        language_slug=req.language_slug,
        code=req.code,
        stdin=req.stdin,
    )
    validate_execution_request(exec_req)

    active_adapter = adapter or ContainerExecutionAdapter()
    result = active_adapter.execute(exec_req)

    topic_id: str | None = None
    if req.topic_slug:
        topic = db.execute(
            select(Topic).where(Topic.slug == req.topic_slug, Topic.is_active.is_(True))
        ).scalar_one_or_none()
        if topic:
            if topic.language_id is None:
                topic_id = topic.id
            else:
                topic_lang = db.execute(
                    select(ProgrammingLanguage).where(ProgrammingLanguage.id == topic.language_id)
                ).scalar_one_or_none()
                if topic_lang and topic_lang.slug == req.language_slug:
                    topic_id = topic.id

    concept_id: str | None = None
    if req.concept_slug:
        concept = db.execute(
            select(Concept).where(Concept.slug == req.concept_slug, Concept.is_active.is_(True))
        ).scalar_one_or_none()
        if concept:
            concept_id = concept.id

    if result.status == "passed":
        outcome = "passed"
    elif result.status == "sandbox_unavailable":
        outcome = "unavailable"
    else:
        outcome = "failed"

    details: dict[str, object] = {
        "language_slug": req.language_slug,
        "execution_status": result.status,
        "exit_code": result.exit_code,
        "duration_ms": result.duration_ms,
        "code_bytes": len(req.code.encode("utf-8")),
    }
    if req.context_key:
        details["context_key"] = req.context_key

    _, event_resp = record_learning_event(
        db,
        LearningEventCreate(
            event_type="coding.execution.attempted",
            source_module="coding_lab",
            evidence_origin="execution_result",
            topic_id=topic_id,
            concept_id=concept_id,
            language_slug=req.language_slug,
            outcome_status=outcome,
            idempotency_key=req.idempotency_key or new_uuid(),
            details=details,
        ),
    )

    if result.status == "sandbox_unavailable":
        raise SandboxUnavailableError(
            result.error_message or "Coding Lab execution sandbox is unavailable."
        )

    return CodingLabExecuteResponse(
        status=result.status,
        stdout=result.stdout,
        stderr=result.stderr,
        exit_code=result.exit_code,
        duration_ms=result.duration_ms,
        error_message=result.error_message,
        event_id=event_resp.id,
    )
