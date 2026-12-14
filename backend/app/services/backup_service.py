import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import threading
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from app.config import settings
from app.storage_paths import StoragePaths, normalize_path

BACKUP_FORMAT_ID = "study-buddy-backup"
BACKUP_FORMAT_VERSION = 1

_backup_lock = threading.Lock()


class BackupError(RuntimeError):
    """Raised when a local backup cannot be created safely."""


@dataclass(frozen=True)
class BackupResult:
    filename: str
    created_at_utc: str
    size_bytes: int
    asset_count: int


def _sha256_file(path: Path) -> tuple[int, str]:
    h = hashlib.sha256()
    size = 0
    with path.open("rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
            size += len(chunk)
    return size, h.hexdigest()


def _collect_managed_assets(paths: StoragePaths) -> list[tuple[Path, str]]:
    assets: list[tuple[Path, str]] = []
    roots = [
        ("generated-content", paths.generated_content_dir),
        ("code", paths.code_dir),
        ("pdfs", paths.pdfs_dir),
    ]
    for prefix, root in roots:
        if not root.exists():
            continue
        if root.is_symlink() or not root.is_dir():
            raise BackupError("Managed asset root is invalid.")
        resolved_root = root.resolve()
        for item in sorted(resolved_root.rglob("*")):
            if item.is_symlink():
                raise BackupError("Symlinks are not permitted in managed asset backups.")
            if not item.is_file():
                continue
            resolved_item = item.resolve()
            if not resolved_item.is_relative_to(resolved_root):
                raise BackupError("Asset path escapes managed root.")
            rel = resolved_item.relative_to(resolved_root).as_posix()
            assets.append((resolved_item, f"assets/{prefix}/{rel}"))
    return assets


def create_backup(
    paths: StoragePaths,
    destination_dir: str | Path | None = None,
    configured_backup_dir: str | None = None,
) -> BackupResult:
    if not _backup_lock.acquire(blocking=False):
        raise BackupError("Another backup operation is already in progress.")

    temp_zip: Path | None = None
    try:
        if not paths.db_path.exists():
            raise BackupError("Database file does not exist.")

        if destination_dir is not None:
            dest_root = normalize_path(destination_dir)
        elif configured_backup_dir:
            dest_root = normalize_path(configured_backup_dir)
        else:
            dest_root = paths.data_root / "backups"

        try:
            dest_root.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise BackupError("Backup destination directory is not accessible.") from exc

        now = datetime.now(timezone.utc)
        stamp = now.strftime("%Y%m%dT%H%M%SZ")
        filename = f"study_buddy_backup_{stamp}.zip"
        final_zip = dest_root / filename
        if final_zip.exists():
            raise BackupError("Backup destination file already exists.")

        temp_zip = dest_root / f".{filename}.tmp"

        with tempfile.TemporaryDirectory() as staging_str:
            staging = Path(staging_str)
            db_stage = staging / "study_buddy.db"

            # Consistent SQLite snapshot via VACUUM INTO
            src_conn = sqlite3.connect(str(paths.db_path))
            try:
                escaped = str(db_stage).replace("'", "''")
                src_conn.execute(f"VACUUM INTO '{escaped}';")
            finally:
                src_conn.close()

            # Validate snapshot integrity
            chk_conn = sqlite3.connect(str(db_stage))
            try:
                integrity = chk_conn.execute("PRAGMA integrity_check;").fetchone()
                if not integrity or integrity[0] != "ok":
                    raise BackupError("Database snapshot failed integrity check.")
            finally:
                chk_conn.close()

            managed_assets = _collect_managed_assets(paths)
            manifest_files: list[dict[str, object]] = []

            with zipfile.ZipFile(temp_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                db_arc = "database/study_buddy.db"
                zf.write(db_stage, arcname=db_arc)
                db_size, db_sha = _sha256_file(db_stage)
                manifest_files.append({"path": db_arc, "size": db_size, "sha256": db_sha})

                for src_file, arc_path in managed_assets:
                    zf.write(src_file, arcname=arc_path)
                    f_size, f_sha = _sha256_file(src_file)
                    manifest_files.append({"path": arc_path, "size": f_size, "sha256": f_sha})

                manifest = {
                    "format_id": BACKUP_FORMAT_ID,
                    "format_version": BACKUP_FORMAT_VERSION,
                    "created_at_utc": now.isoformat(),
                    "app_version": settings.app_version,
                    "database_file": db_arc,
                    "assets": [arc for _, arc in managed_assets],
                    "files": manifest_files,
                }
                zf.writestr("manifest.json", json.dumps(manifest, indent=2))

        try:
            os.link(temp_zip, final_zip)
        except FileExistsError as exc:
            raise BackupError("Backup destination file already exists.") from exc
        finally:
            if temp_zip.exists():
                temp_zip.unlink(missing_ok=True)
        temp_zip = None
        return BackupResult(
            filename=filename,
            created_at_utc=now.isoformat(),
            size_bytes=final_zip.stat().st_size,
            asset_count=len(managed_assets),
        )
    except BackupError:
        raise
    except Exception as exc:
        raise BackupError("Backup operation failed.") from exc
    finally:
        if temp_zip is not None and temp_zip.exists():
            temp_zip.unlink(missing_ok=True)
        _backup_lock.release()
