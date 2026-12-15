from contextlib import asynccontextmanager
import logging
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from app.config import settings
from app.api.health import router as health_router
from app.api.student import router as student_router
from app.api.settings import router as settings_router
from app.api.backup import router as backup_router
from app.api.curriculum import router as curriculum_router
from app.api.learning_events import router as learning_events_router
from app.api.learning_profile import router as learning_profile_router
from app.api.recommendations import router as recommendations_router
from app.api.hints import router as hints_router
from app.api.coding_lab import router as coding_lab_router
from app.api.code_library import router as code_library_router
from app.api.cross_language import router as cross_language_router
from app.api.revision import router as revision_router
from app.api.analytics import router as analytics_router
from app.api.ai import router as ai_router
from app.api.tutor import router as tutor_router
from app.api.temp_chat import router as temp_chat_router
from app.api.assessments import router as assessments_router
from app.api.challenges import router as challenges_router
from app.api.pdfs import router as pdfs_router
from app.api.stt import router as stt_router
from app.api.weakness import router as weakness_router
from app.services.curriculum_seed import sync_curriculum_on_startup
from app.services.pdf_service import recover_interrupted_pdf_summaries

logger = logging.getLogger(__name__)


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    recover_interrupted_pdf_summaries()
    sync_curriculum_on_startup()
    yield


def create_app() -> FastAPI:
    app = FastAPI(title=settings.app_name, version=settings.app_version, lifespan=_lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )

    @app.exception_handler(SQLAlchemyError)
    def handle_sqlalchemy_error(_request: Request, exc: SQLAlchemyError) -> JSONResponse:
        logger.exception("Unexpected database error", exc_info=exc)
        return JSONResponse(status_code=500, content={"detail": "Internal database error."})

    app.include_router(health_router)
    app.include_router(student_router)
    app.include_router(settings_router)
    app.include_router(backup_router)
    app.include_router(curriculum_router)
    app.include_router(learning_events_router)
    app.include_router(learning_profile_router)
    app.include_router(recommendations_router)
    app.include_router(hints_router)
    app.include_router(coding_lab_router)
    app.include_router(code_library_router)
    app.include_router(cross_language_router)
    app.include_router(revision_router)
    app.include_router(analytics_router)
    app.include_router(ai_router)
    app.include_router(tutor_router)
    app.include_router(temp_chat_router)
    app.include_router(assessments_router)
    app.include_router(challenges_router)
    app.include_router(pdfs_router)
    app.include_router(stt_router)
    app.include_router(weakness_router)
    return app


app = create_app()
