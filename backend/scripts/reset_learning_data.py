"""Standalone CLI script to safely reset student learning activity while preserving Student, StudentSettings, and curriculum.

NEVER imported or executed automatically during application startup.
Requires explicit ``--confirm`` flag to perform any modification.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import sqlite3
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.backup_service import BackupResult, create_backup  # noqa: E402
from app.storage_paths import StoragePaths, resolve_storage_paths  # noqa: E402

# Ordered in child-before-parent FK order so PRAGMA foreign_keys=ON stays satisfied.
ACTIVITY_TABLES_TO_CLEAR: tuple[str, ...] = (
    "assessment_attempts",
    "assessment_items",
    "assessment_sessions",
    "topic_messages",
    "topic_conversation_summaries",
    "generated_lectures",
    "conversation_tags",
    "topic_conversations",
    "pdf_chunks_fts",
    "pdf_chunks",
    "pdf_documents",
    "derived_evidence",
    "learning_events",
    "subtopic_mastery_records",
    "concept_mastery_records",
    "skill_dimension_profiles",
    "recurring_mistake_records",
    "profile_snapshots",
    "learning_profiles",
    "recommendations",
    "topic_completions",
    "code_library_entries",
)

PRESERVED_TABLES: tuple[str, ...] = (
    "students",
    "student_settings",
    "subjects",
    "programming_languages",
    "topics",
    "subtopics",
    "concepts",
    "content_items",
)


@dataclass(frozen=True)
class ResetResult:
    backup: BackupResult
    backup_path: Path
    deleted_counts: dict[str, int]
    preserved_counts: dict[str, int]
    deleted_pdf_files: int = 0


def _clear_managed_pdf_files(pdfs_dir: Path) -> int:
    if not pdfs_dir.exists() or pdfs_dir.is_symlink() or not pdfs_dir.is_dir():
        return 0
    resolved_root = pdfs_dir.resolve()
    removed = 0
    for item in resolved_root.iterdir():
        if item.is_symlink() or not item.is_file():
            continue
        resolved_item = item.resolve()
        if resolved_item.parent != resolved_root or not resolved_item.is_relative_to(resolved_root):
            continue
        if resolved_item.suffix.lower() == ".pdf" or (
            resolved_item.name.startswith(".upload_") and resolved_item.suffix.lower() == ".tmp"
        ):
            resolved_item.unlink(missing_ok=True)
            removed += 1
    return removed


def reset_learning_data(paths: StoragePaths) -> ResetResult:
    if not paths.db_path.is_file():
        raise FileNotFoundError(f"Database file not found: {paths.db_path}")

    # 1. Always create a verified SHA-256 backup BEFORE any destructive operation.
    backup = create_backup(paths)
    backup_path = paths.data_root / "backups" / backup.filename

    # 2. Clear activity tables inside a single transaction with foreign keys enforced.
    deleted_counts: dict[str, int] = {}
    preserved_counts: dict[str, int] = {}

    conn = sqlite3.connect(str(paths.db_path))
    try:
        conn.execute("PRAGMA foreign_keys=ON;")
        conn.execute("PRAGMA busy_timeout=5000;")

        existing_tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table';"
            ).fetchall()
        }

        with conn:
            for table in ACTIVITY_TABLES_TO_CLEAR:
                if table not in existing_tables:
                    deleted_counts[table] = 0
                    continue
                cur = conn.execute(f"DELETE FROM {table};")
                deleted_counts[table] = cur.rowcount if cur.rowcount is not None else 0

        integrity = conn.execute("PRAGMA integrity_check;").fetchone()
        if not integrity or integrity[0] != "ok":
            raise RuntimeError(f"Database integrity_check failed after reset: {integrity}")

        fk_errors = conn.execute("PRAGMA foreign_key_check;").fetchall()
        if fk_errors:
            raise RuntimeError(f"Database foreign_key_check failed after reset: {fk_errors}")

        for table in PRESERVED_TABLES:
            if table in existing_tables:
                preserved_counts[table] = int(
                    conn.execute(f"SELECT COUNT(*) FROM {table};").fetchone()[0]
                )
    finally:
        conn.close()

    # 3. Only after the verified SHA-256 backup and DB reset succeed, clear managed PDF files on disk.
    deleted_pdf_files = _clear_managed_pdf_files(paths.pdfs_dir)

    return ResetResult(
        backup=backup,
        backup_path=backup_path,
        deleted_counts=deleted_counts,
        preserved_counts=preserved_counts,
        deleted_pdf_files=deleted_pdf_files,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Safely reset Study Buddy student learning activity while preserving Student, StudentSettings, and curriculum."
    )
    parser.add_argument(
        "--confirm",
        action="store_true",
        help="Required confirmation flag to execute backup and reset.",
    )
    parser.add_argument(
        "--data-root",
        default=None,
        help="Optional override for STUDY_BUDDY_DATA_ROOT.",
    )
    parser.add_argument(
        "--db-path",
        default=None,
        help="Optional override for STUDY_BUDDY_DB_PATH.",
    )
    args = parser.parse_args(argv)

    if not args.confirm:
        print(
            "REFUSED: --confirm flag is required to reset learning data.\n"
            "No backup or database changes were performed.\n"
            "Re-run with --confirm to create a SHA-256 backup and clear activity tables."
        )
        return 1

    env_overrides: dict[str, str] = {}
    if args.data_root:
        env_overrides["STUDY_BUDDY_DATA_ROOT"] = args.data_root
    if args.db_path:
        env_overrides["STUDY_BUDDY_DB_PATH"] = args.db_path
    paths = resolve_storage_paths(env_overrides or None)

    result = reset_learning_data(paths)
    print(f"Verified SHA-256 backup created: {result.backup_path} ({result.backup.size_bytes} bytes)")
    total_deleted = sum(result.deleted_counts.values())
    print(f"Cleared {total_deleted} activity rows across {len(result.deleted_counts)} tables.")
    print(f"Removed {result.deleted_pdf_files} managed PDF file(s).")
    for tbl, cnt in result.preserved_counts.items():
        print(f"Preserved {tbl}: {cnt} row(s)")
    print("Database integrity_check=ok, foreign_key_check=[]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
