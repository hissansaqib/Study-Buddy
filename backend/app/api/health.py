from functools import lru_cache
from pathlib import Path
import sqlite3
from typing import Literal

from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from app.config import settings
from app.services.execution_adapter import (
    ContainerExecutionAdapter,
    get_cached_sandbox_status,
    trigger_background_sandbox_probe,
)

router = APIRouter(prefix="/api", tags=["health"])


class HealthResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["ok", "degraded"]
    app: str
    version: str
    database_configured: bool
    database_connected: bool
    schema_ready: bool
    current_migration_revision: str | None
    expected_migration_revision: str
    status_detail: str
    sandbox_available: bool | None = None
    sandbox_status_reason: str | None = None


@lru_cache(maxsize=1)
def get_expected_migration_head() -> str:
    backend_dir = Path(__file__).resolve().parents[2]
    alembic_ini = backend_dir / "alembic.ini"
    cfg = Config(str(alembic_ini))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    heads = ScriptDirectory.from_config(cfg).get_heads()
    return heads[0] if heads else "unknown"


def inspect_database_health(
    db_path: Path | None = None,
    *,
    expected_revision: str | None = None,
) -> tuple[bool, bool, str | None, str]:
    """Read-only SQLite connectivity and Alembic schema-readiness check.

    Never creates databases, never runs migrations, and never exposes paths or student data.
    Returns (database_connected, schema_ready, current_revision, status_detail).
    """
    target_path = db_path if db_path is not None else settings.resolved_db_path
    expected = expected_revision if expected_revision is not None else get_expected_migration_head()

    if not target_path.is_file():
        return False, False, None, "Database file is unavailable."

    uri = f"file:{target_path.as_posix()}?mode=ro"
    conn: sqlite3.Connection | None = None
    try:
        conn = sqlite3.connect(uri, uri=True, timeout=2.0)
        cur = conn.cursor()
        cur.execute("SELECT 1").fetchone()

        table_row = cur.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='alembic_version'"
        ).fetchone()
        if table_row is None:
            return True, False, None, "Database migrations have not been initialized."

        rev_rows = cur.execute("SELECT version_num FROM alembic_version").fetchall()
        if not rev_rows:
            return True, False, None, "Database migration revision is missing."

        current_rev = str(rev_rows[0][0])
        if len(rev_rows) == 1 and current_rev == expected:
            return True, True, current_rev, "Database connected and schema is up to date."

        return True, False, current_rev, "Database schema migration is outdated."
    except (sqlite3.Error, OSError):
        return False, False, None, "Database connection check failed."
    finally:
        if conn is not None:
            conn.close()


@router.get("/health", response_model=HealthResponse)
def get_health(refresh: bool = False) -> HealthResponse:
    configured = bool(settings.sqlalchemy_database_url)
    expected_rev = get_expected_migration_head()

    sandbox_available: bool | None = None
    sandbox_status_reason: str | None = None
    if refresh:
        sb = ContainerExecutionAdapter().check_status(force_refresh=True, attempt_recovery=False)
        sandbox_available = sb.available
        sandbox_status_reason = sb.status_reason
    else:
        cached_sb = get_cached_sandbox_status()
        if cached_sb is not None:
            sandbox_available = cached_sb.available
            sandbox_status_reason = cached_sb.status_reason
        else:
            trigger_background_sandbox_probe()
            sandbox_status_reason = "probing"

    if not configured:
        return HealthResponse(
            status="degraded",
            app=settings.app_name,
            version=settings.app_version,
            database_configured=False,
            database_connected=False,
            schema_ready=False,
            current_migration_revision=None,
            expected_migration_revision=expected_rev,
            status_detail="Database is not configured.",
            sandbox_available=sandbox_available,
            sandbox_status_reason=sandbox_status_reason,
        )

    connected, schema_ready, current_rev, detail = inspect_database_health(
        expected_revision=expected_rev
    )
    overall: Literal["ok", "degraded"] = "ok" if (connected and schema_ready) else "degraded"
    return HealthResponse(
        status=overall,
        app=settings.app_name,
        version=settings.app_version,
        database_configured=True,
        database_connected=connected,
        schema_ready=schema_ready,
        current_migration_revision=current_rev,
        expected_migration_revision=expected_rev,
        status_detail=detail,
        sandbox_available=sandbox_available,
        sandbox_status_reason=sandbox_status_reason,
    )
