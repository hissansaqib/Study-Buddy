from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.config import settings as app_settings
from app.db.session import get_db
from app.repositories.student_repo import (
    get_local_student,
    get_or_create_settings,
    reset_settings,
    update_settings,
)
from app.schemas.student import (
    RuntimeSettingsSummaryResponse,
    SettingsResponse,
    SettingsUpdate,
)
from app.services.ai_admission import ai_admission
from app.services.coding_lab_service import get_coding_lab_status
from app.services.llm_provider import OllamaProvider

router = APIRouter(prefix="/api/settings", tags=["settings"])


def _require_student(db: Session):
    student = get_local_student(db)
    if student is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Local student profile not found.",
        )
    return student


@router.get("", response_model=SettingsResponse)
def read_settings(db: Session = Depends(get_db)) -> SettingsResponse:
    student = _require_student(db)
    settings = get_or_create_settings(db, student)
    return SettingsResponse.model_validate(settings)


@router.patch("", response_model=SettingsResponse)
def patch_settings(payload: SettingsUpdate, db: Session = Depends(get_db)) -> SettingsResponse:
    student = _require_student(db)
    settings = get_or_create_settings(db, student)
    updates = payload.model_dump(exclude_unset=True)
    updated = update_settings(db, settings, updates)
    return SettingsResponse.model_validate(updated)


@router.post("/reset", response_model=SettingsResponse)
def post_reset_settings(db: Session = Depends(get_db)) -> SettingsResponse:
    student = _require_student(db)
    settings = get_or_create_settings(db, student)
    updated = reset_settings(db, settings)
    return SettingsResponse.model_validate(updated)


@router.get("/runtime", response_model=RuntimeSettingsSummaryResponse)
def read_runtime_settings(db: Session = Depends(get_db)) -> RuntimeSettingsSummaryResponse:
    student = _require_student(db)
    student_settings = get_or_create_settings(db, student)

    ai_status = OllamaProvider().check_status()
    sandbox = get_coding_lab_status()

    return RuntimeSettingsSummaryResponse(
        ai_provider="ollama",
        ai_status_code=ai_status.status_code,
        ai_runtime_available=ai_status.runtime_available,
        ai_model_available=ai_status.model_available,
        ai_model=app_settings.ollama_model,
        ai_timeout_seconds=app_settings.ollama_timeout_seconds,
        ai_max_active=ai_admission.max_active,
        cloud_ai_fallback_enabled=False,
        has_custom_workspace_dir=bool(student_settings.workspace_dir),
        has_custom_backup_dir=bool(student_settings.backup_dir),
        sandbox_available=sandbox.available,
        sandbox_runtime=sandbox.runtime,
        sandbox_isolation_enforced=True,
    )
