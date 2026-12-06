from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session
from app.config import settings
from app.db.session import get_db
from app.repositories.student_repo import get_local_student, get_or_create_settings
from app.services.backup_service import BackupError, create_backup

router = APIRouter(prefix="/api/backup", tags=["backup"])


class BackupResponse(BaseModel):
    filename: str
    created_at_utc: str
    size_bytes: int
    asset_count: int


@router.post("", response_model=BackupResponse, status_code=status.HTTP_201_CREATED)
def trigger_backup(db: Session = Depends(get_db)) -> BackupResponse:
    student = get_local_student(db)
    configured_dir: str | None = None
    if student is not None:
        st = get_or_create_settings(db, student)
        configured_dir = st.backup_dir

    try:
        result = create_backup(
            paths=settings.storage_paths,
            configured_backup_dir=configured_dir,
        )
    except BackupError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return BackupResponse(
        filename=result.filename,
        created_at_utc=result.created_at_utc,
        size_bytes=result.size_bytes,
        asset_count=result.asset_count,
    )
