"""Disposable environment, Ollama baseline caller, and active-DB safety helpers."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
from typing import Any
import urllib.error
import urllib.request
import uuid

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"

BASELINE_OLLAMA_OPTIONS: dict[str, Any] = {
    "temperature": 0,
    "seed": 42,
    "top_k": 1,
    "repeat_penalty": 1.1,
}


def get_active_db_path() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA", "")
    return Path(local_app_data) / "StudyBuddy" / "data" / "study_buddy.db"


def hash_active_db() -> dict[str, Any]:
    db_path = get_active_db_path()
    if not db_path.exists():
        return {"exists": False, "path": str(db_path), "sha256": None, "size_bytes": 0}
    h = hashlib.sha256()
    with db_path.open("rb") as fh:
        while chunk := fh.read(65536):
            h.update(chunk)
    return {
        "exists": True,
        "path": str(db_path),
        "sha256": h.hexdigest().upper(),
        "size_bytes": db_path.stat().st_size,
    }


def ollama_generate_baseline(
    prompt: str,
    *,
    model: str = "qwen2.5-coder:3b",
    base_url: str = "http://127.0.0.1:11434",
    format_json: bool = True,
    max_tokens: int = 512,
    timeout_s: float = 120.0,
) -> tuple[str, float]:
    """Sequential raw Ollama /api/generate call with deterministic baseline options."""
    options = dict(BASELINE_OLLAMA_OPTIONS)
    options["num_predict"] = max_tokens
    payload: dict[str, Any] = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "options": options,
    }
    if format_json:
        payload["format"] = "json"

    req = urllib.request.Request(
        f"{base_url.rstrip('/')}/api/generate",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    elapsed = time.perf_counter() - t0
    return str(data.get("response", "")), elapsed


def ollama_chat_stream_baseline(
    prompt: str,
    *,
    model: str = "qwen2.5-coder:3b",
    base_url: str = "http://127.0.0.1:11434",
    num_ctx: int = 8192,
    max_tokens: int = 1024,
    timeout_s: float = 120.0,
) -> tuple[str, float, float]:
    """Sequential raw Ollama /api/chat streaming call returning (text, ttft_s, total_s)."""
    options = dict(BASELINE_OLLAMA_OPTIONS)
    options["num_ctx"] = num_ctx
    options["num_predict"] = max_tokens
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "stream": True,
        "options": options,
    }
    req = urllib.request.Request(
        f"{base_url.rstrip('/')}/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    t0 = time.perf_counter()
    ttft: float | None = None
    chunks: list[str] = []
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        for raw_line in resp:
            line = raw_line.decode("utf-8").strip()
            if not line:
                continue
            obj = json.loads(line)
            msg = obj.get("message") or {}
            tok = msg.get("content") or ""
            if tok:
                if ttft is None:
                    ttft = time.perf_counter() - t0
                chunks.append(tok)
            if obj.get("done") is True:
                break
    total = time.perf_counter() - t0
    return "".join(chunks), (ttft if ttft is not None else total), total


@dataclass
class DisposableEnv:
    temp_dir: Path
    db_path: Path
    engine: Any
    SessionLocal: Any
    student_id: str


def create_disposable_env(run_id: str | None = None) -> DisposableEnv:
    """Create an isolated %TEMP% data root + migrated SQLite DB before importing backend app."""
    rid = run_id or uuid.uuid4().hex[:10]
    temp_dir = Path(tempfile.gettempdir()) / f"study_buddy_eval_{rid}"
    temp_dir.mkdir(parents=True, exist_ok=True)
    db_path = temp_dir / "data" / "study_buddy.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)

    # Set env vars BEFORE importing app.*
    os.environ["STUDY_BUDDY_DATA_ROOT"] = str(temp_dir)
    os.environ["STUDY_BUDDY_DB_PATH"] = str(db_path)
    os.environ["STUDY_BUDDY_OLLAMA_MODEL"] = "qwen2.5-coder:3b"
    os.environ.pop("STUDY_BUDDY_DATABASE_URL", None)

    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))

    from alembic import command
    from alembic.config import Config
    from sqlalchemy.orm import sessionmaker

    from app.db.session import create_sqlite_engine, engine as default_engine
    from app.repositories.student_repo import create_local_student
    from app.services.curriculum_seed import seed_representative_curriculum

    # Dispose any prior default engine if already imported in-process
    try:
        default_engine.dispose()
    except Exception:
        pass

    alembic_cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")
    command.upgrade(alembic_cfg, "head")

    eval_engine = create_sqlite_engine(f"sqlite:///{db_path.as_posix()}")
    EvalSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=eval_engine)

    with EvalSessionLocal() as db:
        seed_representative_curriculum(db)
        student = create_local_student(db, display_name="Eval Student")
        student_id = student.id

    return DisposableEnv(
        temp_dir=temp_dir,
        db_path=db_path,
        engine=eval_engine,
        SessionLocal=EvalSessionLocal,
        student_id=student_id,
    )


def cleanup_disposable_env(env: DisposableEnv) -> None:
    try:
        env.engine.dispose()
    except Exception:
        pass
    if env.temp_dir.exists():
        shutil.rmtree(env.temp_dir, ignore_errors=True)
