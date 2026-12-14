import os
import tempfile
import unittest
from pathlib import Path

from alembic.config import Config

from app.storage_paths import (
    StoragePathError,
    ensure_db_parent_dir,
    normalize_path,
    resolve_storage_paths,
)


class StoragePathsTests(unittest.TestCase):
    def test_default_resolution_from_localappdata(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            paths = resolve_storage_paths({"LOCALAPPDATA": tmp})
            expected_root = Path(tmp).resolve() / "StudyBuddy"
            self.assertEqual(paths.data_root, expected_root)
            self.assertEqual(paths.db_path, expected_root / "data" / "study_buddy.db")
            self.assertEqual(paths.generated_content_dir, expected_root / "generated-content")
            self.assertEqual(paths.code_dir, expected_root / "code")
            self.assertEqual(paths.pdfs_dir, expected_root / "pdfs")
            self.assertEqual(paths.stt_models_dir, expected_root / "models" / "whisper")
            self.assertEqual(
                paths.database_url,
                f"sqlite:///{(expected_root / 'data' / 'study_buddy.db').as_posix()}",
            )

    def test_env_overrides_and_database_url_compatibility(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            custom_root = str(Path(tmp) / "CustomRoot")
            custom_db = str(Path(tmp) / "custom_db" / "sb.db")
            custom_gen = str(Path(tmp) / "gen")
            custom_code = str(Path(tmp) / "code")
            custom_pdfs = str(Path(tmp) / "pdfs")
            custom_stt_models = str(Path(tmp) / "models" / "whisper-d")
            paths = resolve_storage_paths(
                {
                    "STUDY_BUDDY_DATA_ROOT": custom_root,
                    "STUDY_BUDDY_DB_PATH": custom_db,
                    "STUDY_BUDDY_GENERATED_CONTENT_DIR": custom_gen,
                    "STUDY_BUDDY_CODE_DIR": custom_code,
                    "STUDY_BUDDY_PDFS_DIR": custom_pdfs,
                    "STUDY_BUDDY_STT_MODELS_DIR": custom_stt_models,
                    "STUDY_BUDDY_DATABASE_URL": "sqlite:///D:/override/test.db",
                }
            )
            self.assertEqual(paths.data_root, Path(custom_root).resolve())
            self.assertEqual(paths.db_path, Path(custom_db).resolve())
            self.assertEqual(paths.generated_content_dir, Path(custom_gen).resolve())
            self.assertEqual(paths.code_dir, Path(custom_code).resolve())
            self.assertEqual(paths.pdfs_dir, Path(custom_pdfs).resolve())
            self.assertEqual(paths.stt_models_dir, Path(custom_stt_models).resolve())
            self.assertEqual(paths.database_url, "sqlite:///D:/override/test.db")

    def test_missing_localappdata_raises_explicit_error(self) -> None:
        with self.assertRaises(StoragePathError):
            resolve_storage_paths({})

    def test_empty_path_raises_error(self) -> None:
        with self.assertRaises(StoragePathError):
            normalize_path("   ")

    def test_ensure_db_parent_dir_only_creates_db_parent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            paths = resolve_storage_paths({"LOCALAPPDATA": tmp})
            ensure_db_parent_dir(paths.db_path)
            self.assertTrue(paths.db_path.parent.is_dir())
            self.assertFalse(paths.generated_content_dir.exists())
            self.assertFalse(paths.code_dir.exists())
            self.assertFalse(paths.pdfs_dir.exists())
            self.assertFalse(paths.stt_models_dir.exists())

    def test_alembic_and_app_use_same_default_url(self) -> None:
        from app.config import settings

        backend_dir = Path(__file__).resolve().parents[1]
        cfg = Config(str(backend_dir / "alembic.ini"))
        self.assertEqual(cfg.get_main_option("sqlalchemy.url"), None)
        self.assertIn("StudyBuddy/data/study_buddy.db", settings.sqlalchemy_database_url)

    def test_path_normalization_and_env_home_expansion(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["SB_TEST_TMP"] = tmp
            try:
                raw = "%SB_TEST_TMP%\\sub\\..\\normalized"
                self.assertEqual(normalize_path(raw), Path(tmp).resolve() / "normalized")
            finally:
                os.environ.pop("SB_TEST_TMP", None)

            home_expanded = normalize_path("~/StudyBuddyTest")
            self.assertEqual(home_expanded, (Path.home() / "StudyBuddyTest").resolve())

    def test_inaccessible_db_parent_raises_storage_path_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            blocking_file = Path(tmp) / "not_a_dir"
            blocking_file.write_text("x", encoding="utf-8")
            bad_db_path = blocking_file / "study_buddy.db"
            with self.assertRaises(StoragePathError):
                ensure_db_parent_dir(bad_db_path)


if __name__ == "__main__":
    unittest.main()
