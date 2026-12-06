import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy.orm import sessionmaker

from app.db.session import create_sqlite_engine
from app.repositories.student_repo import create_local_student
from app.services.curriculum_seed import seed_representative_curriculum


class TopicCompletionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db_path = Path(self.temp_dir.name) / "completion_test.db"
        self.db_url = f"sqlite:///{self.db_path.as_posix()}"
        self.backend_dir = Path(__file__).resolve().parents[1]

        alembic_cfg = Config(str(self.backend_dir / "alembic.ini"))
        alembic_cfg.set_main_option("script_location", str(self.backend_dir / "alembic"))
        alembic_cfg.set_main_option("sqlalchemy.url", self.db_url)
        command.upgrade(alembic_cfg, "head")

        eng = create_sqlite_engine(self.db_url)
        Session = sessionmaker(autocommit=False, autoflush=False, bind=eng)
        with Session() as db:
            create_local_student(db, "Completion Learner")
            seed_representative_curriculum(db)
        eng.dispose()

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def _start_server(self, port: int) -> subprocess.Popen:
        env = os.environ.copy()
        env["STUDY_BUDDY_DB_PATH"] = str(self.db_path)
        proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
            cwd=str(self.backend_dir),
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for _ in range(30):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1) as r:
                    if r.status == 200:
                        return proc
            except Exception:
                time.sleep(0.2)
        proc.terminate()
        proc.wait(timeout=5)
        raise RuntimeError("Server failed to start")

    def _req(self, port: int, method: str, path: str) -> tuple[int, dict]:
        req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method)
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8"))

    def test_completion_lifecycle_idempotency_and_restart_persistence(self) -> None:
        port = 18769
        proc1 = self._start_server(port)
        try:
            s0, p0 = self._req(port, "GET", "/api/curriculum/progress")
            self.assertEqual(s0, 200)
            self.assertEqual(p0["completed_count"], 0)
            self.assertEqual(p0["completed_topic_slugs"], [])

            # Mark complete twice (idempotent)
            s1, c1 = self._req(port, "POST", "/api/curriculum/topics/cpp-variables-and-types/complete")
            self.assertEqual(s1, 200)
            self.assertTrue(c1["completed"])
            s2, c2 = self._req(port, "POST", "/api/curriculum/topics/cpp-variables-and-types/complete")
            self.assertEqual(s2, 200)
            self.assertTrue(c2["completed"])

            # Unknown topic -> 404
            s_bad, _ = self._req(port, "POST", "/api/curriculum/topics/nonexistent-topic/complete")
            self.assertEqual(s_bad, 404)
        finally:
            proc1.terminate()
            proc1.wait(timeout=5)

        # Restart and verify persistence, then undo
        proc2 = self._start_server(port)
        try:
            s3, p1 = self._req(port, "GET", "/api/curriculum/progress")
            self.assertEqual(s3, 200)
            self.assertEqual(p1["completed_count"], 1)
            self.assertEqual(p1["completed_topic_slugs"], ["cpp-variables-and-types"])

            s4, u1 = self._req(port, "DELETE", "/api/curriculum/topics/cpp-variables-and-types/complete")
            self.assertEqual(s4, 200)
            self.assertFalse(u1["completed"])

            s5, p2 = self._req(port, "GET", "/api/curriculum/progress")
            self.assertEqual(s5, 200)
            self.assertEqual(p2["completed_count"], 0)
        finally:
            proc2.terminate()
            proc2.wait(timeout=5)


if __name__ == "__main__":
    unittest.main()
