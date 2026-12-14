from __future__ import annotations

import asyncio
import io
import json
import logging
import subprocess
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest.mock import MagicMock, patch

from alembic import command
from alembic.config import Config
from sqlalchemy import func, select, text
from sqlalchemy.orm import sessionmaker

from app.api.assessments import get_assessment_session, post_assessment_session
from app.api.challenges import post_challenge_session
from app.api.revision import post_revision_activity
from app.api.temp_chat import (
    temp_chat_approve_insights,
    temp_chat_extract_insights,
    temp_chat_reply,
)
from app.api.tutor import post_conversation
from app.db.session import create_sqlite_engine, transaction_scope
from app.models.ai_tutor import TopicConversation, TopicMessage
from app.models.code_library import CodeLibraryEntry
from app.models.curriculum import Concept, ContentItem, ProgrammingLanguage, Topic
from app.models.learning_event import LearningEvent
from app.models.learning_profile import ConceptMasteryRecord, DerivedEvidence, SkillDimensionProfile
from app.repositories.student_repo import create_local_student
from app.schemas.assessment import AssessmentSessionCreateRequest
from app.schemas.challenge import ChallengeSessionCreateRequest, ChallengeSubmitRequest
from app.schemas.coding_lab import CodingLabExecuteRequest
from app.schemas.revision import RevisionActivityRequest
from app.schemas.temp_chat import (
    TempChatApproveInsightsRequest,
    TempChatExtractRequest,
    TempChatReplyRequest,
    TempChatTurn,
)
from app.schemas.tutor import ConversationCreateRequest
from app.services.analytics_service import get_learning_analytics_overview
from app.services.backup_service import create_backup
from app.services.coding_lab_service import execute_coding_lab
from app.services.curriculum_seed import seed_representative_curriculum
from app.services.execution_adapter import (
    ContainerExecutionAdapter,
    ExecutionRequest,
    ExecutionResult,
    SandboxStatus,
)
from app.services.llm_provider import LLMRequest, LLMResponse
from app.services.practical_challenge_service import submit_challenge_solution
from app.services.restore_service import RestoreError, restore_backup
from app.storage_paths import resolve_storage_paths


class _FakeLLMProvider:
    def check_status(self):
        return MagicMock(available=True, runtime_available=True, model_available=True)

    def generate(self, request: LLMRequest) -> LLMResponse:
        return LLMResponse(
            text=json.dumps(
                {
                    "summary_text": "Practice loops and conditionals carefully.",
                    "structured_items": ["Review loop bounds", "Trace edge cases"],
                }
            ),
            provider="ollama",
            model="qwen2.5-coder:7b",
            duration_ms=15,
            finish_status="completed",
        )


class _StubSandboxAdapter:
    def __init__(self, *, supported_languages: tuple[str, ...] = ("python", "cpp", "java"), available: bool = True):
        self._supported = supported_languages
        self._available = available

    def check_status(self) -> SandboxStatus:
        return SandboxStatus(
            available=self._available,
            runtime="podman" if self._available else None,
            reason="Ready" if self._available else "Stopped",
            supported_languages=self._supported,
            limits={"memory": "256m", "network": "none"},
        )

    def execute(self, req: ExecutionRequest) -> ExecutionResult:
        return ExecutionResult(
            status="passed",
            stdout="ok\n",
            stderr="",
            exit_code=0,
            duration_ms=10,
        )


class WS07FinalHardeningTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self.temp_dir.name)
        self.paths = resolve_storage_paths({"LOCALAPPDATA": str(self.root)})
        self.paths.db_path.parent.mkdir(parents=True, exist_ok=True)

        backend_dir = Path(__file__).resolve().parents[1]
        self.alembic_cfg = Config(str(backend_dir / "alembic.ini"))
        self.alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
        self.alembic_cfg.set_main_option("sqlalchemy.url", self.paths.database_url)
        command.upgrade(self.alembic_cfg, "head")

        self.engine = create_sqlite_engine(self.paths.database_url)
        self.Session = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)

    def tearDown(self) -> None:
        self.engine.dispose()
        self.temp_dir.cleanup()

    def test_01_migration_lifecycle_seeding_idempotency_and_fail_closed_guards(self) -> None:
        # 1. Verify head revision, integrity, and seeding idempotency across Python, C++, Java
        with self.Session() as db:
            ver = db.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            self.assertEqual(ver, "0015_conversation_tags_and_categories")
            self.assertEqual(db.execute(text("PRAGMA integrity_check")).scalar_one(), "ok")
            self.assertEqual(db.execute(text("PRAGMA foreign_key_check")).fetchall(), [])

            seed_representative_curriculum(db)
            counts_1 = (
                db.execute(select(func.count()).select_from(ProgrammingLanguage)).scalar_one(),
                db.execute(select(func.count()).select_from(Topic)).scalar_one(),
                db.execute(select(func.count()).select_from(Concept)).scalar_one(),
                db.execute(select(func.count()).select_from(ContentItem)).scalar_one(),
            )
            seed_representative_curriculum(db)
            counts_2 = (
                db.execute(select(func.count()).select_from(ProgrammingLanguage)).scalar_one(),
                db.execute(select(func.count()).select_from(Topic)).scalar_one(),
                db.execute(select(func.count()).select_from(Concept)).scalar_one(),
                db.execute(select(func.count()).select_from(ContentItem)).scalar_one(),
            )
            self.assertEqual(counts_1, counts_2)
            self.assertGreaterEqual(counts_1[0], 3)  # python, cpp, java

        # 2. Clean downgrade/re-upgrade cycle 0015 -> 0008 -> 0015 when no guarded rows exist
        self.engine.dispose()
        for rev in (
            "0014_curriculum_mastery_engine",
            "0013_pdf_documents",
            "0012_java_language_support",
            "0011_practical_challenges",
            "0010_assessments",
            "0009_open_topic_workspace",
            "0008_code_library",
        ):
            command.downgrade(self.alembic_cfg, rev)
        command.upgrade(self.alembic_cfg, "head")
        self.engine = create_sqlite_engine(self.paths.database_url)

        # 3. Fail-closed downgrade guard for 0012 when Java data exists
        with self.Session() as db:
            student = create_local_student(db, "Guard Learner")
            with transaction_scope(db):
                db.add(
                    CodeLibraryEntry(
                        student_id=student.id,
                        title="Hello Java",
                        language_slug="java",
                        code="public class Main { public static void main(String[] a) {} }",
                        tags_json="[]",
                    )
                )
        self.engine.dispose()
        with self.assertRaises(RuntimeError):
            command.downgrade(self.alembic_cfg, "0011_practical_challenges")
        self.engine = create_sqlite_engine(self.paths.database_url)

    def test_02_backup_restore_populated_integrity_and_failure_handling(self) -> None:
        with self.Session() as db:
            student = create_local_student(db, "Backup Learner")
            seed_representative_curriculum(db)
            execute_coding_lab(
                db,
                student.id,
                CodingLabExecuteRequest(language_slug="java", code="public class Main {}"),
                adapter=_StubSandboxAdapter(),
            )
            with transaction_scope(db):
                db.add(
                    CodeLibraryEntry(
                        student_id=student.id,
                        title="Java Entry",
                        language_slug="java",
                        code="class Main {}",
                        tags_json="[]",
                    )
                )

        backup = create_backup(self.paths)
        archive_path = self.paths.data_root / "backups" / backup.filename
        self.assertTrue(archive_path.is_file())

        # Valid restore to separate disposable destination
        dest_dir = self.root / "restored_env"
        restored = restore_backup(archive_path, dest_dir, self.paths)
        self.assertTrue(restored.database_path.is_file())

        r_engine = create_sqlite_engine(f"sqlite:///{restored.database_path}")
        try:
            with r_engine.connect() as conn:
                self.assertEqual(conn.execute(text("PRAGMA integrity_check")).scalar_one(), "ok")
                self.assertEqual(conn.execute(text("PRAGMA foreign_key_check")).fetchall(), [])
                self.assertEqual(
                    conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one(),
                    "0015_conversation_tags_and_categories",
                )
                self.assertEqual(conn.execute(text("SELECT COUNT(*) FROM code_library_entries")).scalar_one(), 1)
                self.assertEqual(conn.execute(text("SELECT COUNT(*) FROM learning_events")).scalar_one(), 1)
        finally:
            r_engine.dispose()

        # Refuse overwriting existing destination or active DB location
        with self.assertRaises(RestoreError):
            restore_backup(archive_path, dest_dir, self.paths)
        with self.assertRaises(RestoreError):
            restore_backup(archive_path, self.paths.data_root, self.paths)

        # Reject tampered checksum
        tampered_zip = self.root / "tampered.zip"
        with zipfile.ZipFile(archive_path, "r") as src_z, zipfile.ZipFile(tampered_zip, "w") as dst_z:
            for item in src_z.infolist():
                data = src_z.read(item.filename)
                if item.filename == "manifest.json":
                    m = json.loads(data.decode("utf-8"))
                    m["files"][0]["sha256"] = "0" * 64
                    data = json.dumps(m).encode("utf-8")
                dst_z.writestr(item, data)
        with self.assertRaises(RestoreError):
            restore_backup(tampered_zip, self.root / "tampered_out", self.paths)

    def test_03_sandbox_cancellation_cleanup_and_semaphore_release(self) -> None:
        sem = threading.Semaphore(1)
        adapter = ContainerExecutionAdapter(runtime_override="podman", semaphore=sem)

        for exc_cls in (asyncio.CancelledError, KeyboardInterrupt, RuntimeError):
            rm_calls: list[list[str]] = []
            proc = MagicMock()
            proc.stdin = io.BytesIO()
            proc.stdout = io.BytesIO(b"")
            proc.stderr = io.BytesIO(b"")
            proc.wait.side_effect = [exc_cls("aborted"), 0]

            def _run_side_effect(cmd, **kwargs):
                if len(cmd) >= 3 and cmd[1:3] == ["rm", "-f"]:
                    rm_calls.append(cmd)
                return MagicMock(returncode=0, stdout="crun\n", stderr="")

            with (
                patch("app.services.execution_adapter.subprocess.run", side_effect=_run_side_effect),
                patch("app.services.execution_adapter.subprocess.Popen", return_value=proc),
            ):
                with self.assertRaises(exc_cls):
                    adapter.execute(ExecutionRequest(language_slug="python", code="print(1)"))

            proc.kill.assert_called_once()
            self.assertEqual(len(rm_calls), 1)
            self.assertTrue(rm_calls[0][-1].startswith("sb_exec_"))

        # Semaphore must be released after all BaseException/Exception aborts
        acquired = sem.acquire(blocking=False)
        self.assertTrue(acquired, "Semaphore leaked after exception/cancellation")
        sem.release()

        # Orphan container cleanup removes labeled containers and handles errors safely
        rm_orphans: list[list[str]] = []

        def _orphan_run(cmd, **kwargs):
            if cmd[1] == "ps":
                return MagicMock(returncode=0, stdout="sb_exec_abc\nsb_exec_def\n", stderr="")
            if len(cmd) >= 3 and cmd[1:3] == ["rm", "-f"]:
                rm_orphans.append(cmd)
                return MagicMock(returncode=0, stdout="", stderr="")
            return MagicMock(returncode=0)

        with patch("app.services.execution_adapter.subprocess.run", side_effect=_orphan_run):
            removed = adapter.cleanup_orphan_containers()
        self.assertEqual(removed, 2)
        self.assertEqual(len(rm_orphans), 2)

    def test_04_coding_lab_language_attribution_and_partial_image_challenge(self) -> None:
        with self.Session() as db:
            student = create_local_student(db, "Attr Learner")
            seed_representative_curriculum(db)

            # Execute Python, C++, Java; pass a mismatched topic_slug to verify safe guard
            for lang in ("python", "cpp", "java"):
                res = execute_coding_lab(
                    db,
                    student.id,
                    CodingLabExecuteRequest(
                        language_slug=lang,
                        code="print(1)" if lang == "python" else "int main(){return 0;}",
                        topic_slug="python-variables-and-types",
                    ),
                    adapter=_StubSandboxAdapter(),
                )
                self.assertEqual(res.status, "passed")

            events = db.execute(select(LearningEvent).order_by(LearningEvent.recorded_at.asc())).scalars().all()
            self.assertEqual(len(events), 3)
            self.assertEqual({e.language_slug for e in events}, {"python", "cpp", "java"})
            self.assertTrue(all(e.evidence_origin == "execution_result" for e in events))

            ev_langs = {
                e.language_slug
                for e in db.execute(select(DerivedEvidence)).scalars().all()
                if e.language_slug is not None
            }
            self.assertEqual(ev_langs, {"python", "cpp", "java"})

            # Partial-image availability: python/cpp present, java missing -> draft_unexecuted
            sess = post_challenge_session(
                ChallengeSessionCreateRequest(challenge_slug="challenge-java-vars-sum"),
                db=db,
            )
            submit_res = submit_challenge_solution(
                db,
                student_id=student.id,
                session_id=sess.session_id,
                req=ChallengeSubmitRequest(idempotency_key="partial-java-1", code="public class Main {}"),
                adapter=_StubSandboxAdapter(supported_languages=("python", "cpp"), available=True),
            )
            self.assertTrue(submit_res.sandbox_unavailable)
            self.assertEqual(submit_res.attempt.status, "draft_unexecuted")
            self.assertFalse(submit_res.attempt.is_correct)

            java_mastery = db.execute(
                select(ConceptMasteryRecord).where(
                    ConceptMasteryRecord.student_id == student.id,
                    ConceptMasteryRecord.language_slug == "java",
                )
            ).scalars().all()
            for rec in java_mastery:
                self.assertLess(rec.mastery_score, 0.5)

    def test_05_privacy_temp_chat_open_topic_revision_and_hidden_tests(self) -> None:
        with self.Session() as db:
            student = create_local_student(db, "Privacy Learner")
            seed_representative_curriculum(db)
            provider = _FakeLLMProvider()

            # 1. Temporary chat reply + extract-insights must not persist transcripts or log bodies
            secret_text = "SECRET_TEMP_BODY_99182"
            captured_logs: list[str] = []

            class _CaptureHandler(logging.Handler):
                def emit(self, record: logging.LogRecord) -> None:
                    captured_logs.append(self.format(record))

            handler = _CaptureHandler()
            root_logger = logging.getLogger()
            root_logger.addHandler(handler)
            try:
                temp_chat_reply(
                    TempChatReplyRequest(
                        message=secret_text,
                        history=[TempChatTurn(role="user", content="prior secret")],
                        language_slug="python",
                    ),
                    db=db,
                    provider=provider,  # type: ignore[arg-type]
                )
                temp_chat_extract_insights(
                    TempChatExtractRequest(
                        history=[TempChatTurn(role="user", content=secret_text)],
                        language_slug="python",
                    ),
                    db=db,
                    provider=provider,  # type: ignore[arg-type]
                )
            finally:
                root_logger.removeHandler(handler)

            self.assertFalse(any(secret_text in line for line in captured_logs))
            self.assertEqual(db.execute(select(func.count()).select_from(TopicConversation)).scalar_one(), 0)
            self.assertEqual(db.execute(select(func.count()).select_from(TopicMessage)).scalar_one(), 0)
            self.assertEqual(db.execute(select(func.count()).select_from(LearningEvent)).scalar_one(), 0)

            # 2. Only explicit approval persists a minimal signal without transcript
            approved = temp_chat_approve_insights(
                TempChatApproveInsightsRequest(
                    insights=["Understood loop termination"],
                    idempotency_key="temp-approve-1",
                    language_slug="python",
                ),
                db=db,
            )
            self.assertEqual(approved.event_type, "tutor.temporary_chat.signal_approved")
            self.assertNotIn("SECRET_TEMP_BODY", json.dumps(approved.details))

            # 3. Open-topic conversation without confirmed concepts creates zero ConceptMasteryRecord
            conv = post_conversation(
                ConversationCreateRequest(custom_topic_title="Custom Recursion Exploration", language_slug="cpp"),
                db=db,
            )
            self.assertIsNone(conv.topic_id)
            self.assertEqual(db.execute(select(func.count()).select_from(ConceptMasteryRecord)).scalar_one(), 0)

            # 4. Quick revision activity does not create mastery records or inflate analytics
            rev = post_revision_activity(
                RevisionActivityRequest(
                    target_type="topic",
                    slug="python-variables-and-types",
                    idempotency_key="rev-neutral-1",
                ),
                db=db,
            )
            self.assertEqual(rev.outcome_status, "recorded")
            self.assertEqual(db.execute(select(func.count()).select_from(ConceptMasteryRecord)).scalar_one(), 0)
            analytics = get_learning_analytics_overview(db, student_id=student.id)
            self.assertEqual(analytics.activity.neutral_revisions, 1)
            self.assertEqual(analytics.activity.assessed_attempts, 0)

            # 5. Unsubmitted MCQ/output prediction hides expected_answer & explanation_text
            mcq_sess = post_assessment_session(
                AssessmentSessionCreateRequest(
                    mode="mcq",
                    topic_slug="python-variables-and-types",
                    question_count=2,
                ),
                db=db,
            )
            fetched = get_assessment_session(mcq_sess.session.id, db=db)
            for item in fetched.items:
                self.assertIsNone(item.expected_answer)
                self.assertIsNone(item.explanation_text)

            # 6. Skill dimension separation (theory vs practical) & language separation
            execute_coding_lab(
                db,
                student.id,
                CodingLabExecuteRequest(language_slug="python", code="print(42)"),
                adapter=_StubSandboxAdapter(),
            )
            dims = db.execute(select(SkillDimensionProfile)).scalars().all()
            self.assertTrue(any(d.skill_dimension == "code_execution" and d.language_slug == "python" for d in dims))
            self.assertFalse(any(d.skill_dimension == "conceptual_understanding" and d.language_slug == "java" for d in dims))


if __name__ == "__main__":
    unittest.main()
