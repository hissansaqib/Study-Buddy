from app.schemas.ai import AITaskFamily, AITaskResponse
from app.services.ai_admission import AIAdmissionBusyError, ai_admission
from app.services.ai_diagnostics import log_ai_event
from app.services.ai_response_parser import (
    AIResponseParseError,
    build_trusted_provenance,
    build_validated_ai_task_response,
    parse_ai_model_content,
)
from app.services.llm_provider import (
    LLMCancelledError,
    LLMConnectionError,
    LLMMalformedResponseError,
    LLMModelUnavailableError,
    LLMProvider,
    LLMRequest,
    LLMTimeoutError,
)
from app.services.prompt_templates import prompt_registry


class TutorOrchestrationError(RuntimeError):
    """Sanitized orchestration error mapped to HTTP status codes by /api/tutor/*."""

    def __init__(self, status_code: int, error_code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.error_code = error_code
        self.message = message


def run_tutor_generation(
    provider: LLMProvider,
    *,
    task_family: AITaskFamily,
    template_id: str,
    template_version: int = 1,
    render_vars: dict[str, object],
    topic_slug: str | None = None,
    concept_slug: str | None = None,
) -> AITaskResponse:
    """Execute one bounded, admission-controlled, validated local AI generation."""
    tmpl = prompt_registry.get(template_id, version=template_version)
    prompt_text = tmpl.render(**render_vars)
    req = LLMRequest(prompt=prompt_text, response_format="json")

    try:
        with ai_admission.admit():
            llm_res = provider.generate(req)
    except AIAdmissionBusyError as exc:
        log_ai_event(event="ai.tutor_failed", status_code="busy", template_id=template_id, template_version=template_version)
        raise TutorOrchestrationError(503, "busy", "Local AI runtime is busy with another request.") from exc
    except LLMCancelledError as exc:
        log_ai_event(event="ai.tutor_failed", status_code="cancelled", template_id=template_id, template_version=template_version)
        raise TutorOrchestrationError(409, "cancelled", "Local AI request was cancelled.") from exc
    except LLMTimeoutError as exc:
        log_ai_event(event="ai.tutor_failed", status_code="timeout", template_id=template_id, template_version=template_version)
        raise TutorOrchestrationError(504, "timeout", "Local AI request timed out.") from exc
    except LLMModelUnavailableError as exc:
        log_ai_event(event="ai.tutor_failed", status_code="model_missing", template_id=template_id, template_version=template_version)
        raise TutorOrchestrationError(503, "model_missing", "Configured local model is not installed.") from exc
    except LLMConnectionError as exc:
        log_ai_event(event="ai.tutor_failed", status_code="runtime_unavailable", template_id=template_id, template_version=template_version)
        raise TutorOrchestrationError(503, "runtime_unavailable", "Local AI runtime is unreachable.") from exc
    except LLMMalformedResponseError as exc:
        log_ai_event(event="ai.tutor_failed", status_code="malformed_response", template_id=template_id, template_version=template_version)
        raise TutorOrchestrationError(502, "malformed_response", "Local AI runtime returned a malformed response.") from exc
    except Exception as exc:
        log_ai_event(event="ai.tutor_failed", status_code="provider_error", template_id=template_id, template_version=template_version)
        raise TutorOrchestrationError(502, "provider_error", "Local AI generation failed.") from exc

    try:
        content = parse_ai_model_content(
            llm_res.text,
            expected_task_family=task_family,
            expected_template_id=tmpl.template_id,
            expected_template_version=tmpl.version,
        )
    except AIResponseParseError as exc:
        log_ai_event(event="ai.tutor_failed", status_code=exc.error_code, template_id=template_id, template_version=template_version)
        raise TutorOrchestrationError(502, exc.error_code, exc.message) from exc

    trusted = build_trusted_provenance(
        task_family=task_family,
        template=tmpl,
        llm_response=llm_res,
        topic_slug=topic_slug,
        concept_slug=concept_slug,
    )
    stamped = build_validated_ai_task_response(
        content=content,
        task_family=task_family,
        trusted_provenance=trusted,
    )
    log_ai_event(
        event="ai.tutor_completed",
        status_code="ok",
        provider=llm_res.provider,
        model=llm_res.model,
        duration_ms=llm_res.duration_ms,
        template_id=tmpl.template_id,
        template_version=tmpl.version,
    )
    return stamped
