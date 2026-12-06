from fastapi import APIRouter
from pydantic import BaseModel
from app.services.llm_provider import OllamaProvider

router = APIRouter(prefix="/api/ai", tags=["ai"])


class LLMAvailabilityResponse(BaseModel):
    status_code: str
    runtime_available: bool
    model_available: bool
    message: str


@router.get("/status", response_model=LLMAvailabilityResponse)
def get_ai_status() -> LLMAvailabilityResponse:
    status = OllamaProvider().check_status()
    return LLMAvailabilityResponse(
        status_code=status.status_code,
        runtime_available=status.runtime_available,
        model_available=status.model_available,
        message=status.message,
    )
