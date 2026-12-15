import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from alembic import command
from alembic.config import Config

from app.api.health import (
    get_expected_migration_head,
    get_health,
    inspect_database_health,
)
from app.services.execution_adapter import reset_podman_runtime_state
from app.storage_paths import StoragePaths


class HealthApiTests(unittest.TestCase):
    def setUp(self) -> None:
        reset_podman_runtime_state()
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self._tmp.name)
        self.expected_head = get_expected_migration_head()

    def tearDown(self) -> None:
        reset_podman_runtime_state()
        self._tmp.cleanup()

    def _alembic_cfg(self, db_path: Path) -> Config:
        backend_dir = Path(__file__).resolve().parents[1]
        cfg = Config(str(backend_dir / "alembic.ini"))
        cfg.set_main_option("script_location", str(backend_dir / "alembic"))
        cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")
        return cfg

    def _mock_storage_paths(self, db_path: Path) -> StoragePaths:
        return StoragePaths(
            data_root=self.root,
            db_path=db_path,
            generated_content_dir=self.root / "gen",
            code_dir=self.root / "code",
            database_url=f"sqlite:///{db_path.as_posix()}",
            pdfs_dir=self.root / "pdfs",
            stt_models_dir=self.root / "models" / "whisper",
        )

    def test_database_available_and_schema_current_reports_ok_and_sanitized(self) -> None:
        db_path = self.root / "secret_user_folder" / "ready.db"
        db_path.parent.mkdir(parents=True, exist_ok=True)
        command.upgrade(self._alembic_cfg(db_path), "head")

        with patch("app.config.Settings.storage_paths", new_callable=lambda: property(lambda _s: self._mock_storage_paths(db_path))):
            res = get_health()

        self.assertEqual(res.status, "ok")
        self.assertTrue(res.database_configured)
        self.assertTrue(res.database_connected)
        self.assertTrue(res.schema_ready)
        self.assertEqual(res.current_migration_revision, self.expected_head)
        self.assertEqual(res.expected_migration_revision, self.expected_head)
        self.assertEqual(self.expected_head, "0015_conversation_tags_and_categories")

        # Sanitization: no raw filesystem path exposed
        raw_json = res.model_dump_json()
        self.assertNotIn("secret_user_folder", raw_json)
        self.assertNotIn("ready.db", raw_json)

    def test_database_unavailable_missing_or_corrupt_reports_degraded_without_creating_file(self) -> None:
        missing_path = self.root / "does_not_exist.db"
        with patch("app.config.Settings.storage_paths", new_callable=lambda: property(lambda _s: self._mock_storage_paths(missing_path))):
            res = get_health()

        self.assertEqual(res.status, "degraded")
        self.assertFalse(res.database_connected)
        self.assertFalse(res.schema_ready)
        self.assertIsNone(res.current_migration_revision)
        self.assertFalse(missing_path.exists())  # Never auto-creates DB

        # Corrupt non-SQLite file
        corrupt_path = self.root / "corrupt.db"
        corrupt_path.write_text("not a sqlite database", encoding="utf-8")
        connected, schema_ready, rev, _detail = inspect_database_health(corrupt_path)
        self.assertFalse(connected)
        self.assertFalse(schema_ready)
        self.assertIsNone(rev)

    def test_missing_alembic_version_table_reports_degraded_and_does_not_migrate(self) -> None:
        empty_db = self.root / "empty.db"
        conn = sqlite3.connect(str(empty_db))
        conn.execute("CREATE TABLE dummy (id INTEGER PRIMARY KEY)")
        conn.commit()
        conn.close()

        with patch("app.config.Settings.storage_paths", new_callable=lambda: property(lambda _s: self._mock_storage_paths(empty_db))):
            res = get_health()

        self.assertEqual(res.status, "degraded")
        self.assertTrue(res.database_connected)
        self.assertFalse(res.schema_ready)
        self.assertIsNone(res.current_migration_revision)

        # Confirm health endpoint did NOT run migrations
        check_conn = sqlite3.connect(str(empty_db))
        tables = [r[0] for r in check_conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
        check_conn.close()
        self.assertEqual(tables, ["dummy"])

    def test_outdated_migration_revision_reports_degraded(self) -> None:
        old_db = self.root / "old_0001.db"
        command.upgrade(self._alembic_cfg(old_db), "0001_initial")

        with patch("app.config.Settings.storage_paths", new_callable=lambda: property(lambda _s: self._mock_storage_paths(old_db))):
            res = get_health()

        self.assertEqual(res.status, "degraded")
        self.assertTrue(res.database_connected)
        self.assertFalse(res.schema_ready)
        self.assertEqual(res.current_migration_revision, "0001_initial")
        self.assertEqual(res.expected_migration_revision, self.expected_head)

    def test_health_refresh_reflects_recovered_podman_readiness(self) -> None:
        db_path = self.root / "health_podman.db"
        command.upgrade(self._alembic_cfg(db_path), "head")

        def _podman_ready(cmd, **kwargs):
            if cmd[1] == "info":
                return MagicMock(returncode=0, stdout="crun\n", stderr="")
            return MagicMock(returncode=0, stdout="", stderr="")

        with (
            patch("app.config.Settings.storage_paths", new_callable=lambda: property(lambda _s: self._mock_storage_paths(db_path))),
            patch("app.services.execution_adapter.shutil.which", return_value="podman"),
            patch("app.services.execution_adapter.subprocess.run", side_effect=_podman_ready),
        ):
            res = get_health(refresh=True)

        self.assertEqual(res.status, "ok")
        self.assertTrue(res.sandbox_available)
        self.assertEqual(res.sandbox_status_reason, "ready")


if __name__ == "__main__":
    unittest.main()
