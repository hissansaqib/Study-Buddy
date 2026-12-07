import json
import logging

logger = logging.getLogger("study_buddy.ai_diagnostics")


def log_ai_event(
    *,
    event: str,
    status_code: str,
    provider: str = "ollama",
    model: str | None = None,
    duration_ms: int | None = None,
    template_id: str | None = None,
    template_version: int | None = None,
) -> None:
    """Emit a privacy-safe, allowlisted operational AI event without prompts or responses."""
    try:
        record: dict[str, object] = {
            "event": event,
            "provider": provider,
            "status_code": status_code,
        }
        if model is not None:
            record["model"] = model
        if duration_ms is not None:
            record["duration_ms"] = duration_ms
        if template_id is not None:
            record["template_id"] = template_id
        if template_version is not None:
            record["template_version"] = template_version
        logger.info(json.dumps(record, sort_keys=True))
    except Exception:
        # Logging failures must never break AI operations.
        pass
