import hashlib
import json
import os
import shutil
import sqlite3
import threading
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from app.services.backup_service import BACKUP_FORMAT_ID, BACKUP_FORMAT_VERSION
from app.storage_paths import StoragePaths, normalize_path

_restore_lock = threading.Lock()


class RestoreError(RuntimeError):
    """Raised when a backup archive fails validation or cannot be restored safely."""


@dataclass(frozen=True)
class RestoreResult:
    restored_dir: Path
    database_path: Path
    asset_count: int
    format_version: int


def _validate_safe_arc_path(raw: str) -> PurePosixPath:
    if not raw or raw.startswith("/") or raw.startswith("\\") or ":" in raw or "\\" in raw:
        raise RestoreError(f"Unsafe archive path: {raw!r}")
    p = PurePosixPath(raw)
    if p.is_absolute() or ".." in p.parts:
        raise RestoreError(f"Path traversal detected in archive: {raw!r}")
    return p


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def restore_backup(
    archive_path: str | Path,
    destination_dir: str | Path,
    active_paths: StoragePaths,
) -> RestoreResult:
    if not _restore_lock.acquire(blocking=False):
        raise RestoreError("Another restore operation is already in progress.")

    staging_dir: Path | None = None
    try:
        src_zip = normalize_path(archive_path)
        if not src_zip.is_file():
            raise RestoreError("Backup archive does not exist.")

        dest_dir = normalize_path(destination_dir)
        if dest_dir.exists():
            raise RestoreError("Restore destination already exists; refusing to overwrite.")
        if (
            dest_dir == active_paths.data_root
            or dest_dir == active_paths.db_path.parent
            or dest_dir == active_paths.pdfs_dir
            or dest_dir.is_relative_to(active_paths.pdfs_dir)
        ):
            raise RestoreError("Cannot restore directly over the active database or managed asset location.")

        dest_dir.parent.mkdir(parents=True, exist_ok=True)
        staging_dir = dest_dir.parent / f".restore_stage_{uuid.uuid4().hex}"
        staging_dir.mkdir(parents=True, exist_ok=False)

        try:
            zf = zipfile.ZipFile(src_zip, "r")
        except zipfile.BadZipFile as exc:
            raise RestoreError("Invalid or corrupted ZIP archive.") from exc

        with zf:
            names = zf.namelist()
            if len(names) != len(set(names)):
                raise RestoreError("Duplicate entries detected in backup archive.")

            for name in names:
                _validate_safe_arc_path(name)
                lower = name.lower()
                if lower.endswith("-wal") or lower.endswith("-shm") or lower.endswith("-journal"):
                    raise RestoreError(f"Unexpected SQLite sidecar file in archive: {name}")

            if "manifest.json" not in names:
                raise RestoreError("Missing manifest.json in backup archive.")

            try:
                manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
            except Exception as exc:
                raise RestoreError("Malformed manifest.json.") from exc

            if not isinstance(manifest, dict):
                raise RestoreError("Invalid manifest structure.")
            if manifest.get("format_id") != BACKUP_FORMAT_ID:
                raise RestoreError("Unsupported backup format identifier.")
            if manifest.get("format_version") != BACKUP_FORMAT_VERSION:
                raise RestoreError("Unsupported backup format version.")

            db_arc = manifest.get("database_file")
            if db_arc != "database/study_buddy.db" or db_arc not in names:
                raise RestoreError("Missing required database payload.")

            files_list = manifest.get("files")
            if not isinstance(files_list, list) or not files_list:
                raise RestoreError("Manifest files list is missing or empty.")

            declared_paths: set[str] = set()
            for entry in files_list:
                if not isinstance(entry, dict):
                    raise RestoreError("Invalid manifest file entry.")
                rel = entry.get("path")
                expected_size = entry.get("size")
                expected_sha = entry.get("sha256")
                if not isinstance(rel, str) or not isinstance(expected_size, int) or not isinstance(expected_sha, str):
                    raise RestoreError("Incomplete manifest file metadata.")
                _validate_safe_arc_path(rel)
                if rel in declared_paths:
                    raise RestoreError(f"Duplicate manifest entry: {rel}")
                declared_paths.add(rel)
                if rel not in names:
                    raise RestoreError(f"Declared payload missing from archive: {rel}")

                payload = zf.read(rel)
                if len(payload) != expected_size:
                    raise RestoreError(f"Size mismatch for {rel}.")
                if _sha256_bytes(payload) != expected_sha:
                    raise RestoreError(f"Checksum mismatch for {rel}.")

                out_file = (staging_dir / rel).resolve()
                if not out_file.is_relative_to(staging_dir.resolve()):
                    raise RestoreError(f"Extraction path escapes staging directory: {rel}")
                out_file.parent.mkdir(parents=True, exist_ok=True)
                out_file.write_bytes(payload)

            # Validate SQLite database integrity, foreign keys, and schema readability
            staged_db = staging_dir / db_arc
            try:
                conn = sqlite3.connect(str(staged_db))
                try:
                    integrity = conn.execute("PRAGMA integrity_check;").fetchone()
                    if not integrity or integrity[0] != "ok":
                        raise RestoreError("Restored database failed PRAGMA integrity_check.")
                    fk_errors = conn.execute("PRAGMA foreign_key_check;").fetchall()
                    if fk_errors:
                        raise RestoreError("Restored database failed PRAGMA foreign_key_check.")
                    ver = conn.execute("SELECT version_num FROM alembic_version;").fetchone()
                    if not ver:
                        raise RestoreError("Restored database has no alembic_version record.")
                finally:
                    conn.close()
            except sqlite3.DatabaseError as exc:
                raise RestoreError("Restored database is not a valid SQLite database.") from exc

            assets = manifest.get("assets", [])
            asset_count = len(assets) if isinstance(assets, list) else 0

        if dest_dir.exists():
            raise RestoreError("Restore destination already exists; refusing to overwrite.")
        os.replace(staging_dir, dest_dir)
        staging_dir = None

        return RestoreResult(
            restored_dir=dest_dir,
            database_path=dest_dir / "database" / "study_buddy.db",
            asset_count=asset_count,
            format_version=BACKUP_FORMAT_VERSION,
        )
    except RestoreError:
        raise
    except Exception as exc:
        raise RestoreError("Restore operation failed.") from exc
    finally:
        if staging_dir is not None and staging_dir.exists():
            shutil.rmtree(staging_dir, ignore_errors=True)
        _restore_lock.release()
