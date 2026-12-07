from fastapi import APIRouter, Depends
from pydantic import BaseModel
from app.services.ai_admission import AIAdmissionBusyError, ai_admission
from app.services.llm_provider import (
    LLMCancelledError,
    LLMConnectionError,
    LLMMalformedResponseError,
    LLMModelUnavailableError,
    LLMProvider,
    LLMRequest,
    LLMTimeoutError,
    OllamaProvider,
)
from app.services.prompt_templates import prompt_registry

router = APIRouter(prefix="/api/ai", tags=["ai"])

MAX_DIAGNOSTIC_RESPONSE_CHARS = 500


def get_llm_provider() -> LLMProvider:
    return OllamaProvider()


class LLMAvailabilityResponse(BaseModel):
    status_code: str
    runtime_available: bool
    model_available: bool
    message: str


class AIDiagnosticResponse(BaseModel):
    success: bool
    status_code: str
    message: str
    response_text: str | None = None
    model: str | None = None
    provider: str | None = None


@router.get("/status", response_model=LLMAvailabilityResponse)
def get_ai_status(provider: LLMProvider = Depends(get_llm_provider)) -> LLMAvailabilityResponse:
    status = provider.check_status()
    return LLMAvailabilityResponse(
        status_code=status.status_code,
        runtime_available=status.runtime_available,
        model_available=status.model_available,
        message=status.message,
    )


@router.post("/test", response_model=AIDiagnosticResponse)
def run_ai_diagnostic_test(provider: LLMProvider = Depends(get_llm_provider)) -> AIDiagnosticResponse:
    prompt_text = prompt_registry.get("ai_diagnostic", version=1).render()
    req = LLMRequest(prompt=prompt_text, temperature=0.0, max_tokens=32)
    try:
        with ai_admission.admit():
            res = provider.generate(req)
    except AIAdmissionBusyError:
        return AIDiagnosticResponse(
            success=False,
            status_code="busy",
            message="Local AI runtime is busy with another request. Please try again shortly.",
        )
    except LLMCancelledError:
        return AIDiagnosticResponse(
            success=False,
            status_code="cancelled",
            message="Local AI diagnostic request was cancelled.",
        )
    except LLMConnectionError:
        return AIDiagnosticResponse(
            success=False,
            status_code="runtime_unavailable",
            message="Local AI runtime is unreachable.",
        )
    except LLMModelUnavailableError:
        return AIDiagnosticResponse(
            success=False,
            status_code="model_missing",
            message="Configured local model is not installed.",
        )
    except LLMTimeoutError:
        return AIDiagnosticResponse(
            success=False,
            status_code="timeout",
            message="Local AI diagnostic request timed out.",
        )
    except LLMMalformedResponseError:
        return AIDiagnosticResponse(
            success=False,
            status_code="malformed_response",
            message="Local AI runtime returned a malformed response.",
        )
    except Exception:
        return AIDiagnosticResponse(
            success=False,
            status_code="provider_error",
            message="Local AI diagnostic request failed.",
        )

    cleaned = res.text.strip()
    if not cleaned:
        return AIDiagnosticResponse(
            success=False,
            status_code="malformed_response",
            message="Local AI runtime returned an empty response.",
        )

    return AIDiagnosticResponse(
        success=True,
        status_code="ok",
        message="Local AI diagnostic request succeeded.",
        response_text=cleaned[:MAX_DIAGNOSTIC_RESPONSE_CHARS],
        model=res.model,
        provider=res.provider,
    )
