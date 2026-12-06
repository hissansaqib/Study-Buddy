import json
import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy.orm import sessionmaker

from app.db.session import create_sqlite_engine
from app.repositories.student_repo import create_local_student
from app.services.backup_service import create_backup
from app.services.restore_service import RestoreError, restore_backup
from app.storage_paths import resolve_storage_paths


class RestoreServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self.temp_dir.name)
        self.paths = resolve_storage_paths({"LOCALAPPDATA": str(self.root)})
        self.paths.db_path.parent.mkdir(parents=True, exist_ok=True)

        backend_dir = Path(__file__).resolve().parents[1]
        alembic_cfg = Config(str(backend_dir / "alembic.ini"))
        alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
        alembic_cfg.set_main_option("sqlalchemy.url", self.paths.database_url)
        command.upgrade(alembic_cfg, "head")

        self.engine = create_sqlite_engine(self.paths.database_url)
        Session = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)
        with Session() as db:
            create_local_student(db, "Restore Learner")

        self.backup_dir = self.root / "backups"
        res = create_backup(self.paths, destination_dir=self.backup_dir)
        self.valid_zip = self.backup_dir / res.filename

    def tearDown(self) -> None:
        self.engine.dispose()
        self.temp_dir.cleanup()

    def _rewrite_zip(self, new_name: str, transform) -> Path:
        out = self.root / new_name
        with zipfile.ZipFile(self.valid_zip, "r") as zin, zipfile.ZipFile(out, "w") as zout:
            transform(zin, zout)
        return out

    def test_01_successful_database_only_restore_and_integrity(self) -> None:
        dest = self.root / "restored_clean"
        res = restore_backup(self.valid_zip, dest, self.paths)
        self.assertTrue(res.database_path.is_file())
        self.assertEqual(res.asset_count, 0)

        conn = sqlite3.connect(str(res.database_path))
        try:
            self.assertEqual(conn.execute("PRAGMA integrity_check;").fetchone()[0], "ok")
            self.assertEqual(conn.execute("PRAGMA foreign_key_check;").fetchall(), [])
            row = conn.execute("SELECT display_name FROM students;").fetchone()
            self.assertEqual(row[0], "Restore Learner")
        finally:
            conn.close()

    def test_02_managed_assets_restore_within_destination(self) -> None:
        self.paths.code_dir.mkdir(parents=True, exist_ok=True)
        (self.paths.code_dir / "main.py").write_text("print(42)\n", encoding="utf-8")
        b2 = self.root / "backups2"
        res_b = create_backup(self.paths, destination_dir=b2)
        dest = self.root / "restored_assets"
        res_r = restore_backup(b2 / res_b.filename, dest, self.paths)
        self.assertEqual(res_r.asset_count, 1)
        self.assertEqual((dest / "assets/code/main.py").read_text(encoding="utf-8"), "print(42)\n")

    def test_03_reject_existing_destination_and_active_db_location(self) -> None:
        existing = self.root / "already_here"
        existing.mkdir()
        with self.assertRaises(RestoreError):
            restore_backup(self.valid_zip, existing, self.paths)
        with self.assertRaises(RestoreError):
            restore_backup(self.valid_zip, self.paths.data_root, self.paths)

    def test_04_reject_unsupported_version_and_missing_manifest(self) -> None:
        bad_ver = self._rewrite_zip("bad_ver.zip", lambda zin, zout: [
            zout.writestr(i.filename, json.dumps({**json.loads(zin.read(i.filename)), "format_version": 99}) if i.filename == "manifest.json" else zin.read(i.filename))
            for i in zin.infolist()
        ])
        dest = self.root / "dest_bad_ver"
        with self.assertRaises(RestoreError):
            restore_backup(bad_ver, dest, self.paths)
        self.assertFalse(dest.exists())

        no_manifest = self._rewrite_zip("no_manifest.zip", lambda zin, zout: [
            zout.writestr(i.filename, zin.read(i.filename)) for i in zin.infolist() if i.filename != "manifest.json"
        ])
        with self.assertRaises(RestoreError):
            restore_backup(no_manifest, self.root / "dest_no_man", self.paths)

    def test_05_reject_size_and_checksum_mismatch_and_invalid_sqlite(self) -> None:
        bad_hash = self._rewrite_zip("bad_hash.zip", lambda zin, zout: [
            zout.writestr(i.filename, b"not-a-sqlite-db" if i.filename == "database/study_buddy.db" else zin.read(i.filename))
            for i in zin.infolist()
        ])
        dest = self.root / "dest_bad_hash"
        with self.assertRaises(RestoreError):
            restore_backup(bad_hash, dest, self.paths)
        self.assertFalse(dest.exists())

    def test_06_reject_path_traversal_and_duplicate_entries(self) -> None:
        trav = self._rewrite_zip("trav.zip", lambda zin, zout: (
            [zout.writestr(i.filename, zin.read(i.filename)) for i in zin.infolist()],
            zout.writestr("../evil.txt", b"x"),
        ))
        with self.assertRaises(RestoreError):
            restore_backup(trav, self.root / "dest_trav", self.paths)

        dup = self._rewrite_zip("dup.zip", lambda zin, zout: (
            [zout.writestr(i.filename, zin.read(i.filename)) for i in zin.infolist()],
            zout.writestr("manifest.json", b"{}"),
        ))
        with self.assertRaises(RestoreError):
            restore_backup(dup, self.root / "dest_dup", self.paths)

    def test_07_reject_missing_db_payload_size_mismatch_and_cleanup_staging(self) -> None:
        no_db = self._rewrite_zip("no_db.zip", lambda zin, zout: [
            zout.writestr(i.filename, zin.read(i.filename))
            for i in zin.infolist()
            if i.filename != "database/study_buddy.db"
        ])
        dest_no_db = self.root / "dest_no_db"
        with self.assertRaises(RestoreError):
            restore_backup(no_db, dest_no_db, self.paths)
        self.assertFalse(dest_no_db.exists())
        self.assertEqual(list(self.root.glob(".restore_staging_*")), [])

        bad_size = self._rewrite_zip("bad_size.zip", lambda zin, zout: [
            zout.writestr(
                i.filename,
                json.dumps({
                    **json.loads(zin.read(i.filename)),
                    "files": [
                        {**f, "size": 999999} if f["path"] == "database/study_buddy.db" else f
                        for f in json.loads(zin.read(i.filename))["files"]
                    ],
                }) if i.filename == "manifest.json" else zin.read(i.filename),
            )
            for i in zin.infolist()
        ])
        dest_bad_size = self.root / "dest_bad_size"
        with self.assertRaises(RestoreError):
            restore_backup(bad_size, dest_bad_size, self.paths)
        self.assertFalse(dest_bad_size.exists())
        self.assertEqual(list(self.root.glob(".restore_staging_*")), [])


if __name__ == "__main__":
    unittest.main()
