from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from alembic import command
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.db.session import create_sqlite_engine
from app.models.code_library import CodeLibraryEntry
from app.models.curriculum import Concept
from app.models.learning_profile import ConceptMasteryRecord, SkillDimensionProfile
from app.repositories.student_repo import create_local_student
from app.schemas.challenge import ChallengeSessionCreateRequest, ChallengeSubmitRequest
from app.schemas.coding_lab import CodingLabExecuteRequest
from app.schemas.cross_language import CrossLanguageCompareRequest
from app.services.analytics_service import get_learning_analytics_overview
from app.services.coding_lab_service import SandboxUnavailableError, execute_coding_lab
from app.services.cross_language_service import compare_cross_language_concept
from app.services.cross_language_transfer import resolve_cross_language_transfer
from app.services.curriculum_seed import seed_representative_curriculum
from app.services.execution_adapter import ExecutionRequest, ExecutionResult, SandboxStatus
from app.services.practical_challenge_service import (
    ChallengeNotFoundError,
    create_challenge_session,
    get_challenge_session_detail,
    list_practical_challenges,
    submit_challenge_solution,
)
from app.storage_paths import resolve_storage_paths


class _FakeJavaAdapter:
    def __init__(self, *, available: bool = True, outputs: dict[str, ExecutionResult] | None = None) -> None:
        self._available = available
        self._outputs = outputs or {}
        self.batch_calls: list[tuple[str, str, list[str]]] = []

    def check_status(self) -> SandboxStatus:
        return SandboxStatus(
            available=self._available,
            runtime="podman" if self._available else None,
            reason="ok" if self._available else "unavailable",
            supported_languages=("python", "cpp", "java") if self._available else (),
            limits={"memory": "384m"},
        )

    def execute(self, req: ExecutionRequest) -> ExecutionResult:
        if not self._available:
            return ExecutionResult("sandbox_unavailable", "", "", None, 0, "unavailable")
        return self._outputs.get(
            req.stdin,
            ExecutionResult("passed", "8\n", "", 0, 12),
        )

    def execute_batch(self, language_slug: str, code: str, stdins: list[str]) -> list[ExecutionResult]:
        self.batch_calls.append((language_slug, code, list(stdins)))
        return [
            self.execute(ExecutionRequest(language_slug=language_slug, code=code, stdin=s))
            for s in stdins
        ]


class WS06JavaIntegrationTests(unittest.TestCase):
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

    def test_01_migration_0012_upgrade_and_fail_closed_downgrade(self) -> None:
        # Clean downgrade succeeds when no java rows exist
        command.downgrade(self.alembic_cfg, "0011_practical_challenges")
        command.upgrade(self.alembic_cfg, "0012_java_language_support")

        with self.Session() as db:
            student = create_local_student(db, "Java Migrator")
            db.add(
                CodeLibraryEntry(
                    student_id=student.id,
                    title="Hello Java",
                    language_slug="java",
                    code="public class Main { public static void main(String[] a) {} }",
                )
            )
            db.commit()

        with self.assertRaises(RuntimeError) as ctx:
            command.downgrade(self.alembic_cfg, "0011_practical_challenges")
        self.assertIn("code_library_entries=1", str(ctx.exception))

    def test_02_java_practical_challenge_single_compile_hidden_privacy_and_isolation(self) -> None:
        with self.Session() as db:
            student = create_local_student(db, "Java Student")
            seed_representative_curriculum(db)

            # Unavailable sandbox fails closed and awards zero mastery
            unavail = _FakeJavaAdapter(available=False)
            with self.assertRaises(SandboxUnavailableError):
                execute_coding_lab(
                    db,
                    student.id,
                    CodingLabExecuteRequest(language_slug="java", code="public class Main {}"),
                    adapter=unavail,
                )
            self.assertEqual(
                db.execute(select(ConceptMasteryRecord).where(ConceptMasteryRecord.student_id == student.id)).scalars().all(),
                [],
            )

            listed = list_practical_challenges(db, student_id=student.id, language_slug="java", adapter=unavail)
            self.assertEqual(len(listed.items), 3)
            self.assertTrue(all(i.language_slug == "java" for i in listed.items))

            sess = create_challenge_session(
                db,
                student_id=student.id,
                req=ChallengeSessionCreateRequest(challenge_slug="challenge-java-vars-sum"),
                adapter=unavail,
            )
            self.assertEqual(sess.language_slug, "java")
            self.assertEqual(len(sess.visible_tests), 2)
            self.assertEqual(sess.hidden_test_count, 2)
            # Hidden test stdin/expected_stdout never appear in serialized response
            serialized = json.dumps(sess.model_dump(mode="json"))
            self.assertNotIn("-15 -25", serialized)
            self.assertNotIn("-40", serialized)

            # Draft submission when sandbox unavailable -> draft_unexecuted, no mastery
            draft = submit_challenge_solution(
                db,
                student_id=student.id,
                session_id=sess.session_id,
                req=ChallengeSubmitRequest(idempotency_key="java-draft-1", code=sess.starter_code),
                adapter=unavail,
            )
            self.assertTrue(draft.sandbox_unavailable)
            self.assertEqual(draft.attempt.status, "draft_unexecuted")
            self.assertFalse(draft.attempt.is_correct)

            # Passing submission via single batch compile/run
            passing_adapter = _FakeJavaAdapter(
                available=True,
                outputs={
                    "3 5\n": ExecutionResult("passed", "8\n", "", 0, 10),
                    "-4 10\n": ExecutionResult("passed", "6\n", "", 0, 10),
                    "0 0\n": ExecutionResult("passed", "0\n", "", 0, 10),
                    "-15 -25\n": ExecutionResult("passed", "-40\n", "", 0, 10),
                },
            )
            passed = submit_challenge_solution(
                db,
                student_id=student.id,
                session_id=sess.session_id,
                req=ChallengeSubmitRequest(
                    idempotency_key="java-pass-1",
                    code="public class Main { public static void main(String[] a) {} }",
                ),
                adapter=passing_adapter,
            )
            self.assertFalse(passed.sandbox_unavailable)
            self.assertEqual(passed.attempt.status, "passed")
            self.assertEqual(passed.attempt.visible_passed, 2)
            self.assertEqual(passed.attempt.hidden_passed, 2)
            self.assertEqual(len(passing_adapter.batch_calls), 1)
            self.assertEqual(len(passing_adapter.batch_calls[0][2]), 4)

            # Student ownership isolation
            with self.assertRaises(ChallengeNotFoundError):
                get_challenge_session_detail(db, student_id="other-student-id", session_id=sess.session_id, adapter=passing_adapter)

            # Mastery isolation: Java mastery created, Python & C++ remain untouched
            c_vars = db.execute(select(Concept).where(Concept.slug == "concept-variables-and-data-types")).scalar_one()
            java_rec = db.execute(
                select(ConceptMasteryRecord).where(
                    ConceptMasteryRecord.student_id == student.id,
                    ConceptMasteryRecord.concept_id == c_vars.id,
                    ConceptMasteryRecord.language_slug == "java",
                )
            ).scalar_one_or_none()
            self.assertIsNotNone(java_rec)
            py_rec = db.execute(
                select(ConceptMasteryRecord).where(
                    ConceptMasteryRecord.student_id == student.id,
                    ConceptMasteryRecord.concept_id == c_vars.id,
                    ConceptMasteryRecord.language_slug == "python",
                )
            ).scalar_one_or_none()
            cpp_rec = db.execute(
                select(ConceptMasteryRecord).where(
                    ConceptMasteryRecord.student_id == student.id,
                    ConceptMasteryRecord.concept_id == c_vars.id,
                    ConceptMasteryRecord.language_slug == "cpp",
                )
            ).scalar_one_or_none()
            self.assertIsNone(py_rec)
            self.assertIsNone(cpp_rec)

            skills = db.execute(
                select(SkillDimensionProfile).where(
                    SkillDimensionProfile.student_id == student.id,
                    SkillDimensionProfile.language_slug == "java",
                )
            ).scalars().all()
            self.assertTrue(len(skills) > 0)

            analytics_java = get_learning_analytics_overview(db, student_id=student.id, window="30d", language_slug="java")
            self.assertEqual(analytics_java.summary.concepts_total, 11)

    def test_03_pairwise_cross_language_comparison_and_transfer_for_java(self) -> None:
        with self.Session() as db:
            create_local_student(db, "Cross Lang Student")
            seed_representative_curriculum(db)

            py_java = compare_cross_language_concept(
                db,
                CrossLanguageCompareRequest(
                    concept_slug="concept-variables-and-data-types",
                    source_language="python",
                    target_language="java",
                    use_ai=False,
                ),
            )
            self.assertEqual(py_java.mapping_status, "complete")
            self.assertEqual(py_java.source_language, "python")
            self.assertEqual(py_java.target_language, "java")
            self.assertIn("java", py_java.languages)
            self.assertEqual(py_java.languages["java"].topic_slug, "java-variables-and-types")

            cpp_java = compare_cross_language_concept(
                db,
                CrossLanguageCompareRequest(
                    concept_slug="concept-control-flow",
                    source_language="cpp",
                    target_language="java",
                    use_ai=False,
                ),
            )
            self.assertEqual(cpp_java.mapping_status, "complete")
            self.assertEqual(cpp_java.languages["java"].topic_slug, "java-control-flow")

            transfer = resolve_cross_language_transfer(
                db,
                student_id="nonexistent",
                target_language="java",
                topic_slug="java-variables-and-types",
            )
            self.assertEqual(transfer.target_language, "java")
            self.assertEqual(len(transfer.items), 1)
            self.assertEqual(transfer.items[0].mapping_status, "complete")
