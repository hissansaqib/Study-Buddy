from datetime import datetime, timezone
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.api.settings import (
    patch_settings,
    post_reset_settings,
    read_runtime_settings,
    read_settings,
)
from app.db.base import Base
from app.db.session import create_sqlite_engine
from app.main import create_app
from app.models.code_library import CodeLibraryEntry
from app.models.learning_event import LearningEvent
from app.models.learning_profile import LearningProfile
from app.models.student import Student
from app.schemas.student import SettingsUpdate, StudentCreate, StudentUpdate


class SettingsPreferencesBackendTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        db_path = Path(self._tmp.name) / "test_settings_prefs.db"
        self.engine = create_sqlite_engine(f"sqlite:///{db_path}")
        Base.metadata.create_all(self.engine)
        self.SessionLocal = sessionmaker(bind=self.engine, autoflush=False, autocommit=False)
        self.db = self.SessionLocal()

    def tearDown(self) -> None:
        self.db.close()
        self.engine.dispose()
        self._tmp.cleanup()

    def _create_student(self, name: str = "Settings Tester") -> Student:
        student = Student(display_name=name)
        self.db.add(student)
        self.db.commit()
        self.db.refresh(student)
        return student

    def test_routes_registered_and_strict_schema_validation(self) -> None:
        app = create_app()
        paths = {route.path for route in app.routes}
        self.assertIn("/api/settings", paths)
        self.assertIn("/api/settings/runtime", paths)
        self.assertIn("/api/settings/reset", paths)

        # extra="forbid" on StudentCreate, StudentUpdate, SettingsUpdate
        with self.assertRaises(ValidationError):
            StudentCreate.model_validate({"display_name": "Alice", "extra_field": 1})
        with self.assertRaises(ValidationError):
            StudentUpdate.model_validate({"display_name": "   "})
        with self.assertRaises(ValidationError):
            SettingsUpdate.model_validate({"theme": "dark", "sandbox_disabled": True})

        # Safe path validation rejects traversal, null bytes, and control chars
        for bad_path in (
            "../secret",
            "D:\\Work\\..\\escape",
            "C:\\dir\x00evil",
            "C:\\dir\nnewline",
        ):
            with self.assertRaises(ValidationError):
                SettingsUpdate.model_validate({"workspace_dir": bad_path})
            with self.assertRaises(ValidationError):
                SettingsUpdate.model_validate({"backup_dir": bad_path})

        # Valid paths and blank -> None
        ok = SettingsUpdate.model_validate({"workspace_dir": "  D:\\StudyBuddyWorkspaces  ", "backup_dir": "   "})
        self.assertEqual(ok.workspace_dir, "D:\\StudyBuddyWorkspaces")
        self.assertIsNone(ok.backup_dir)

    def test_missing_student_returns_404_on_new_endpoints(self) -> None:
        with self.assertRaises(HTTPException) as ctx1:
            read_runtime_settings(db=self.db)
        self.assertEqual(ctx1.exception.status_code, 404)

        with self.assertRaises(HTTPException) as ctx2:
            post_reset_settings(db=self.db)
        self.assertEqual(ctx2.exception.status_code, 404)

    def test_partial_update_and_reset_preserves_learning_data(self) -> None:
        student = self._create_student()
        now = datetime.now(timezone.utc)

        # Seed learning event, profile, and code library entry
        self.db.add(
            LearningEvent(
                student_id=student.id,
                event_type="coding.execution.attempted",
                schema_version=1,
                idempotency_key="set-ev-1",
                payload_hash="sh1",
                occurred_at=now,
                source_module="coding_lab",
                evidence_origin="execution_result",
                language_slug="python",
                outcome_status="passed",
                details_json="{}",
            )
        )
        self.db.add(LearningProfile(student_id=student.id, overall_progress_pct=42.0))
        self.db.add(
            CodeLibraryEntry(
                student_id=student.id,
                title="Saved Snippet",
                language_slug="python",
                code="print('hi')",
            )
        )
        self.db.commit()

        # Partial update
        updated = patch_settings(
            payload=SettingsUpdate(
                theme="dark",
                preferred_language="cpp",
                workspace_dir="D:\\MyWorkspaces",
            ),
            db=self.db,
        )
        self.assertEqual(updated.theme, "dark")
        self.assertEqual(updated.preferred_language, "cpp")
        self.assertEqual(updated.preferred_difficulty, "beginner")
        self.assertEqual(updated.workspace_dir, "D:\\MyWorkspaces")

        # Reset restores defaults
        reset = post_reset_settings(db=self.db)
        self.assertEqual(reset.theme, "system")
        self.assertEqual(reset.preferred_explanation_style, "balanced")
        self.assertEqual(reset.preferred_difficulty, "beginner")
        self.assertEqual(reset.preferred_language, "python")
        self.assertIsNone(reset.workspace_dir)
        self.assertIsNone(reset.backup_dir)

        # Learning data & code library completely untouched
        self.assertEqual(self.db.execute(select(func.count(LearningEvent.id))).scalar_one(), 1)
        self.assertEqual(self.db.execute(select(func.count(LearningProfile.id))).scalar_one(), 1)
        self.assertEqual(self.db.execute(select(func.count(CodeLibraryEntry.id))).scalar_one(), 1)

    def test_runtime_summary_sanitization_and_read_only(self) -> None:
        self._create_student()
        patch_settings(
            payload=SettingsUpdate(workspace_dir="D:\\PrivateWorkspacePath"),
            db=self.db,
        )

        with patch(
            "app.api.settings.OllamaProvider.check_status",
            return_value=SimpleNamespace(
                status_code="ready",
                runtime_available=True,
                model_available=True,
                message="Local Ollama ready.",
            ),
        ):
            runtime = read_runtime_settings(db=self.db)

        self.assertEqual(runtime.ai_provider, "ollama")
        self.assertEqual(runtime.ai_status_code, "ready")
        self.assertTrue(runtime.ai_runtime_available)
        self.assertTrue(runtime.ai_model_available)
        self.assertFalse(runtime.cloud_ai_fallback_enabled)
        self.assertTrue(runtime.has_custom_workspace_dir)
        self.assertFalse(runtime.has_custom_backup_dir)
        self.assertTrue(runtime.sandbox_isolation_enforced)

        # Must not expose raw custom paths or internal URLs
        serialized = runtime.model_dump_json()
        self.assertNotIn("PrivateWorkspacePath", serialized)
        self.assertNotIn("11434", serialized)
        self.assertEqual(read_settings(db=self.db).workspace_dir, "D:\\PrivateWorkspacePath")


if __name__ == "__main__":
    unittest.main()
