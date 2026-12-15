from __future__ import annotations

import hashlib
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import MagicMock, patch

from alembic import command
from alembic.config import Config
from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.orm import sessionmaker

from app.api.coding_lab import get_status, post_check_sandbox
from app.config import settings
from app.db.session import create_sqlite_engine, transaction_scope
from app.models.ai_tutor import TopicConversation, TopicMessage
from app.models.assessment import AssessmentSession
from app.models.code_library import CodeLibraryEntry
from app.models.curriculum import ContentItem, Topic
from app.models.learning_event import LearningEvent
from app.models.student import Student, StudentSettings
from app.repositories.student_repo import create_local_student
from app.schemas.assessment import AssessmentSessionCreateRequest
from app.schemas.coding_lab import CodingLabExecuteRequest
from app.services.assessment_service import create_assessment_session
from app.services.coding_lab_service import execute_coding_lab
from app.services.curriculum_seed import seed_representative_curriculum
from app.services.execution_adapter import (
    ContainerExecutionAdapter,
    ExecutionRequest,
    ExecutionResult,
    SandboxStatus,
    reset_podman_runtime_state,
)
from app.services.tutor_persistence import create_conversation
from app.storage_paths import resolve_storage_paths


class _PassingAdapter:
    def check_status(self) -> SandboxStatus:
        return SandboxStatus(
            available=True,
            runtime="podman",
            reason="ready",
            supported_languages=("python", "cpp", "java"),
            limits={"memory": "256m"},
            status_reason="ready",
            missing_languages=(),
        )

    def execute(self, req: ExecutionRequest) -> ExecutionResult:
        return ExecutionResult(status="passed", stdout="ok\n", stderr="", exit_code=0, duration_ms=5)


class SandboxDiagnosticsAndResetTests(unittest.TestCase):
    def setUp(self) -> None:
        reset_podman_runtime_state()
        self.temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self.temp_dir.name)
        self.paths = resolve_storage_paths({"STUDY_BUDDY_DATA_ROOT": str(self.root)})
        self.paths.db_path.parent.mkdir(parents=True, exist_ok=True)

        backend_dir = Path(__file__).resolve().parents[1]
        alembic_cfg = Config(str(backend_dir / "alembic.ini"))
        alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
        alembic_cfg.set_main_option("sqlalchemy.url", self.paths.database_url)
        command.upgrade(alembic_cfg, "head")

        self.engine = create_sqlite_engine(self.paths.database_url)
        self.Session = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)

    def tearDown(self) -> None:
        reset_podman_runtime_state()
        self.engine.dispose()
        self.temp_dir.cleanup()

    def test_01_sandbox_diagnostics_cli_missing_vm_stopped_and_missing_images(self) -> None:
        # 1. Missing Podman CLI
        st_cli = ContainerExecutionAdapter(runtime_override="").check_status()
        self.assertFalse(st_cli.available)
        self.assertEqual(st_cli.status_reason, "cli_missing")
        self.assertEqual(st_cli.reason, "Podman CLI not found on PATH.")
        self.assertEqual(st_cli.missing_languages, ("python", "cpp", "java"))

        # 2. Stopped Podman VM
        stopped = MagicMock(returncode=1, stdout="", stderr="cannot connect")
        with patch("app.services.execution_adapter.subprocess.run", return_value=stopped):
            st_vm = ContainerExecutionAdapter(runtime_override="podman").check_status()
        self.assertFalse(st_vm.available)
        self.assertEqual(st_vm.status_reason, "vm_stopped")
        self.assertIn("Podman VM is stopped.", st_vm.reason)
        self.assertIn("podman machine start", st_vm.reason)
        self.assertIn("start_study_buddy.ps1", st_vm.reason)

        # 3. Missing all images
        def _no_images(cmd, **kwargs):
            if cmd[1] == "info":
                return MagicMock(returncode=0, stdout="crun\n", stderr="")
            return MagicMock(returncode=1, stdout="", stderr="")

        with patch("app.services.execution_adapter.subprocess.run", side_effect=_no_images):
            st_none = ContainerExecutionAdapter(runtime_override="podman").check_status()
        self.assertFalse(st_none.available)
        self.assertEqual(st_none.status_reason, "images_missing")
        self.assertEqual(st_none.missing_languages, ("python", "cpp", "java"))
        self.assertIn("python, cpp, java", st_none.reason)

        # 4. Partial images (only python present -> cpp & java missing)
        def _only_python(cmd, **kwargs):
            if cmd[1] == "info":
                return MagicMock(returncode=0, stdout="crun\n", stderr="")
            if cmd[1:3] == ["image", "exists"]:
                return MagicMock(returncode=0 if cmd[3] == settings.sandbox_python_image else 1)
            return MagicMock(returncode=0)

        with patch("app.services.execution_adapter.subprocess.run", side_effect=_only_python):
            st_part = ContainerExecutionAdapter(runtime_override="podman").check_status()
        self.assertTrue(st_part.available)
        self.assertEqual(st_part.status_reason, "partial_images")
        self.assertEqual(st_part.supported_languages, ("python",))
        self.assertEqual(st_part.missing_languages, ("cpp", "java"))
        self.assertIn("cpp, java", st_part.reason)

    def test_02_check_sandbox_endpoint_requires_student_and_returns_fresh_status(self) -> None:
        with self.Session() as db:
            with self.assertRaises(HTTPException) as ctx:
                post_check_sandbox(db=db)
            self.assertEqual(ctx.exception.status_code, 404)

            create_local_student(db, "Sandbox Check Learner")
            stopped = MagicMock(returncode=1, stdout="", stderr="stopped")
            with patch("app.services.execution_adapter.subprocess.run", return_value=stopped):
                res = post_check_sandbox(db=db)
            self.assertFalse(res.available)
            self.assertEqual(res.status_reason, "vm_stopped")
            self.assertIn("podman machine start", res.message)

            def _all_ok(cmd, **kwargs):
                if cmd[1] == "info":
                    return MagicMock(returncode=0, stdout="crun\n", stderr="")
                return MagicMock(returncode=0, stdout="", stderr="")

            with patch("app.services.execution_adapter.subprocess.run", side_effect=_all_ok):
                refreshed = get_status(refresh=True, db=db)
                checked = post_check_sandbox(db=db)
            self.assertTrue(refreshed.available)
            self.assertTrue(checked.available)
            self.assertEqual(checked.status_reason, "ready")
            self.assertEqual(checked.missing_languages, [])

    def test_03_reset_learning_data_cli_requires_confirm_backs_up_and_preserves_student_and_curriculum(self) -> None:
        with self.Session() as db:
            student = create_local_student(db, "Reset Demo Learner")
            seed_representative_curriculum(db)

            # Populate activity across assessments, tutor chat, coding lab, and code library
            create_assessment_session(
                db,
                student_id=student.id,
                req=AssessmentSessionCreateRequest(mode="mcq", topic_slug="python-variables-and-types", question_count=1),
            )
            conv = create_conversation(db, student_id=student.id, custom_topic_title="Temp Demo", language_slug="python", title="Demo")
            with transaction_scope(db):
                db.add(TopicMessage(conversation_id=conv.id, role="user", content="hello"))
                db.add(CodeLibraryEntry(student_id=student.id, title="Snippet", language_slug="python", code="print(1)", tags_json="[]"))
            execute_coding_lab(
                db,
                student.id,
                CodingLabExecuteRequest(language_slug="python", code="print(1)"),
                adapter=_PassingAdapter(),
            )
            topic_count_before = db.execute(select(func.count()).select_from(Topic)).scalar_one()
            content_count_before = db.execute(select(func.count()).select_from(ContentItem)).scalar_one()

        self.engine.dispose()

        script_path = Path(__file__).resolve().parents[1] / "scripts" / "reset_learning_data.py"

        # 1. Without --confirm: refuses and leaves activity intact
        no_confirm = subprocess.run(
            [sys.executable, str(script_path), "--data-root", str(self.root)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(no_confirm.returncode, 0)
        self.assertIn("--confirm", no_confirm.stdout)

        # 2. With --confirm: creates SHA-256 backup, clears activity, preserves student/settings/curriculum
        confirmed = subprocess.run(
            [sys.executable, str(script_path), "--confirm", "--data-root", str(self.root)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(confirmed.returncode, 0, msg=confirmed.stdout + "\n" + confirmed.stderr)
        self.assertIn("Verified SHA-256 backup created:", confirmed.stdout)

        backups = list((self.root / "backups").glob("study_buddy_backup_*.zip"))
        self.assertEqual(len(backups), 1)
        with zipfile.ZipFile(backups[0], "r") as zf:
            manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
            for f in manifest["files"]:
                raw = zf.read(f["path"])
                self.assertEqual(hashlib.sha256(raw).hexdigest(), f["sha256"])

        conn = sqlite3.connect(str(self.paths.db_path))
        try:
            self.assertEqual(conn.execute("PRAGMA integrity_check;").fetchone()[0], "ok")
            self.assertEqual(conn.execute("PRAGMA foreign_key_check;").fetchall(), [])
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM students").fetchone()[0], 1)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM student_settings").fetchone()[0], 1)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM topics").fetchone()[0], topic_count_before)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM content_items").fetchone()[0], content_count_before)
            for tbl in (
                "assessment_sessions",
                "assessment_items",
                "assessment_attempts",
                "topic_conversations",
                "topic_messages",
                "learning_events",
                "code_library_entries",
            ):
                self.assertEqual(conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0], 0, msg=f"{tbl} not cleared")
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
