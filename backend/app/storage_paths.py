import os
from dataclasses import dataclass
from pathlib import Path


class StoragePathError(RuntimeError):
    """Raised when a required storage root or path cannot be resolved safely."""


def normalize_path(raw: str | Path) -> Path:
    expanded = os.path.expandvars(os.path.expanduser(str(raw).strip()))
    if not expanded:
        raise StoragePathError("Configured storage path is empty.")
    return Path(expanded).resolve()


@dataclass(frozen=True)
class StoragePaths:
    data_root: Path
    db_path: Path
    generated_content_dir: Path
    code_dir: Path
    database_url: str
    pdfs_dir: Path
    stt_models_dir: Path


def resolve_storage_paths(env: dict[str, str] | None = None) -> StoragePaths:
    src = env if env is not None else os.environ

    raw_root = src.get("STUDY_BUDDY_DATA_ROOT", "").strip()
    if raw_root:
        data_root = normalize_path(raw_root)
    else:
        local_app_data = src.get("LOCALAPPDATA", "").strip()
        if not local_app_data:
            raise StoragePathError(
                "LOCALAPPDATA is not set and STUDY_BUDDY_DATA_ROOT is not configured."
            )
        data_root = normalize_path(Path(local_app_data) / "StudyBuddy")

    raw_db = src.get("STUDY_BUDDY_DB_PATH", "").strip()
    db_path = normalize_path(raw_db) if raw_db else (data_root / "data" / "study_buddy.db")

    raw_gen = src.get("STUDY_BUDDY_GENERATED_CONTENT_DIR", "").strip()
    generated_content_dir = (
        normalize_path(raw_gen) if raw_gen else (data_root / "generated-content")
    )

    raw_code = src.get("STUDY_BUDDY_CODE_DIR", "").strip()
    code_dir = normalize_path(raw_code) if raw_code else (data_root / "code")

    raw_pdfs = src.get("STUDY_BUDDY_PDFS_DIR", "").strip()
    pdfs_dir = normalize_path(raw_pdfs) if raw_pdfs else (data_root / "pdfs")

    raw_stt_models = src.get("STUDY_BUDDY_STT_MODELS_DIR", "").strip()
    stt_models_dir = (
        normalize_path(raw_stt_models)
        if raw_stt_models
        else (data_root / "models" / "whisper")
    )

    raw_url = src.get("STUDY_BUDDY_DATABASE_URL", "").strip()
    database_url = raw_url if raw_url else f"sqlite:///{db_path.as_posix()}"

    return StoragePaths(
        data_root=data_root,
        db_path=db_path,
        generated_content_dir=generated_content_dir,
        code_dir=code_dir,
        database_url=database_url,
        pdfs_dir=pdfs_dir,
        stt_models_dir=stt_models_dir,
    )


def ensure_db_parent_dir(db_path: Path) -> None:
    try:
        db_path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise StoragePathError(
            f"Cannot create database directory '{db_path.parent}': {exc}"
        ) from exc
