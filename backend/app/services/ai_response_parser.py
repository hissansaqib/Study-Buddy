import json
import re
from datetime import datetime, timezone
from pydantic import ValidationError

from app.schemas.ai import AIModelContentOutput, AIProvenance, AITaskFamily, AITaskResponse
from app.services.llm_provider import LLMResponse
from app.services.prompt_templates import PromptTemplate

_FENCE_RE = re.compile(r"^```(?:json)?\s*\n([\s\S]*?)\n```$", re.IGNORECASE)


class AIResponseParseError(ValueError):
    """Sanitized error raised when raw LLM output cannot be parsed or validated."""

    def __init__(self, error_code: str, message: str) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.message = message


def _strip_optional_json_fence(raw_text: str) -> str:
    stripped = raw_text.strip()
    match = _FENCE_RE.match(stripped)
    if match:
        return match.group(1).strip()
    return stripped


def parse_ai_task_response(
    raw_text: str,
    *,
    expected_task_family: AITaskFamily,
    expected_template_id: str,
    expected_template_version: int,
) -> AITaskResponse:
    """Parse and validate raw local LLM output into a typed AITaskResponse."""
    if not isinstance(raw_text, str) or not raw_text.strip():
        raise AIResponseParseError("invalid_output", "Model returned an empty response.")

    candidate = _strip_optional_json_fence(raw_text)
    try:
        data = json.loads(candidate)
    except Exception as exc:
        raise AIResponseParseError("invalid_json", "Model output is not valid JSON.") from exc

    if not isinstance(data, dict):
        raise AIResponseParseError("invalid_json", "Model output must be a JSON object.")

    try:
        resp = AITaskResponse.model_validate(data)
    except ValidationError as exc:
        raise AIResponseParseError("invalid_schema", "Model output failed schema validation.") from exc

    if resp.task_family != expected_task_family:
        raise AIResponseParseError("task_family_mismatch", "Model output task_family does not match request.")

    prov = resp.provenance
    if (
        prov.task_family != expected_task_family
        or prov.template_id != expected_template_id
        or prov.template_version != expected_template_version
    ):
        raise AIResponseParseError(
            "provenance_mismatch",
            "Model output provenance does not match expected template or task family.",
        )

    return resp


def parse_ai_model_content(
    raw_text: str,
    *,
    expected_task_family: AITaskFamily,
    expected_template_id: str,
    expected_template_version: int,
) -> AIModelContentOutput:
    """Parse and validate model-generated content JSON strictly, never trusting model provenance.

    Supports both:
    - The content-only schema (`summary_text`, `structured_items`, optional `error_message`,
      and optional matching `task_family`).
    - Backwards-compatible full `AITaskResponse` JSON envelopes (validated strictly via
      `parse_ai_task_response`, with content extracted and model provenance discarded by caller).
    """
    if not isinstance(raw_text, str) or not raw_text.strip():
        raise AIResponseParseError("invalid_output", "Model returned an empty response.")

    candidate = _strip_optional_json_fence(raw_text)
    try:
        data = json.loads(candidate)
    except Exception as exc:
        raise AIResponseParseError("invalid_json", "Model output is not valid JSON.") from exc

    if not isinstance(data, dict):
        raise AIResponseParseError("invalid_json", "Model output must be a JSON object.")

    # Backwards-compatible strict full-envelope path (e.g. legacy stubs)
    if "provenance" in data or "validation_status" in data:
        full_resp = parse_ai_task_response(
            raw_text,
            expected_task_family=expected_task_family,
            expected_template_id=expected_template_id,
            expected_template_version=expected_template_version,
        )
        try:
            return AIModelContentOutput(
                summary_text=full_resp.summary_text or "",
                structured_items=list(full_resp.structured_items),
                error_message=full_resp.error_message,
            )
        except ValidationError as exc:
            raise AIResponseParseError("invalid_schema", "Model output failed schema validation.") from exc

    # Content-only contract: reject wrong task_family if supplied, then validate strictly with extra="forbid"
    content_data = dict(data)
    if "task_family" in content_data:
        if content_data["task_family"] != expected_task_family:
            raise AIResponseParseError(
                "task_family_mismatch",
                "Model output task_family does not match request.",
            )
        del content_data["task_family"]

    try:
        return AIModelContentOutput.model_validate(content_data)
    except ValidationError as exc:
        raise AIResponseParseError("invalid_schema", "Model output failed schema validation.") from exc


def build_validated_ai_task_response(
    *,
    content: AIModelContentOutput,
    task_family: AITaskFamily,
    trusted_provenance: AIProvenance,
) -> AITaskResponse:
    """Construct an authoritative AITaskResponse from validated model content and backend-owned metadata."""
    return AITaskResponse(
        task_family=task_family,
        validation_status="valid",
        provenance=trusted_provenance,
        summary_text=content.summary_text,
        structured_items=list(content.structured_items),
        error_message=content.error_message,
    )


def build_trusted_provenance(
    *,
    task_family: AITaskFamily,
    template: PromptTemplate,
    llm_response: LLMResponse,
    topic_slug: str | None = None,
    concept_slug: str | None = None,
) -> AIProvenance:
    """Construct authoritative AIProvenance from backend-owned template and provider metadata."""
    return AIProvenance(
        task_family=task_family,
        template_id=template.template_id,
        template_version=template.version,
        model=llm_response.model,
        provider=llm_response.provider,
        generated_at=datetime.now(timezone.utc),
        topic_slug=topic_slug,
        concept_slug=concept_slug,
    )


def attach_trusted_provenance(response: AITaskResponse, trusted: AIProvenance) -> AITaskResponse:
    """Return a copy of AITaskResponse stamped with authoritative backend provenance."""
    return response.model_copy(update={"provenance": trusted})
