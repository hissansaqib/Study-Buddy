from fastapi import APIRouter
from app.config import settings

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health")
def get_health() -> dict:
    return {
        "status": "ok",
        "app": settings.app_name,
        "version": settings.app_version,
        "database_path": str(settings.resolved_db_path),
        "database_configured": bool(settings.sqlalchemy_database_url),
    }
