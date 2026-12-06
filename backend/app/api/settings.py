from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.repositories.student_repo import (
    get_local_student,
    get_or_create_settings,
    update_settings,
)
from app.schemas.student import SettingsResponse, SettingsUpdate

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("", response_model=SettingsResponse)
def read_settings(db: Session = Depends(get_db)) -> SettingsResponse:
    student = get_local_student(db)
    if student is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Local student profile not found.")
    settings = get_or_create_settings(db, student)
    return SettingsResponse.model_validate(settings)


@router.patch("", response_model=SettingsResponse)
def patch_settings(payload: SettingsUpdate, db: Session = Depends(get_db)) -> SettingsResponse:
    student = get_local_student(db)
    if student is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Local student profile not found.")
    settings = get_or_create_settings(db, student)
    updates = payload.model_dump(exclude_unset=True)
    updated = update_settings(db, settings, updates)
    return SettingsResponse.model_validate(updated)
