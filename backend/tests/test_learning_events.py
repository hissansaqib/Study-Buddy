import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.db.session import create_sqlite_engine
from app.models.curriculum import Topic
from app.repositories.student_repo import create_local_student
from app.schemas.learning_event import CANONICAL_EVENT_TYPES
from app.services.curriculum_seed import seed_representative_curriculum


class LearningEventsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db_path = Path(self.temp_dir.name) / "events_test.db"
        self.db_url = f"sqlite:///{self.db_path.as_posix()}"
        self.backend_dir = Path(__file__).resolve().parents[1]

        cfg = Config(str(self.backend_dir / "alembic.ini"))
        cfg.set_main_option("script_location", str(self.backend_dir / "alembic"))
        cfg.set_main_option("sqlalchemy.url", self.db_url)
        command.upgrade(cfg, "head")

        eng = create_sqlite_engine(self.db_url)
        Session = sessionmaker(autocommit=False, autoflush=False, bind=eng)
        with Session() as db:
            create_local_student(db, "Event Learner")
            seed_representative_curriculum(db)
            self.cpp_topic_id = db.execute(select(Topic).where(Topic.slug == "cpp-variables-and-types")).scalar_one().id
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

    def _req(self, port: int, method: str, path: str, body: dict | None = None) -> tuple[int, object]:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json"} if data is not None else {}
        req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8"))

    def test_all_10_event_types_idempotency_privacy_and_restart(self) -> None:
        port = 18770
        proc1 = self._start_server(port)
        first_id = None
        try:
            # 1. Record all 10 canonical event types
            for idx, etype in enumerate(sorted(CANONICAL_EVENT_TYPES)):
                details = {"summary": f"sample {etype}"}
                if etype == "tutor.temporary_chat.signal_approved":
                    details = {"approval_status": "approved", "signal_category": "mastery_signal", "signal_summary": "Understood"}
                payload = {
                    "event_type": etype,
                    "schema_version": 1,
                    "idempotency_key": f"key-{idx}",
                    "occurred_at": "2026-12-06T12:00:00Z",
                    "source_module": "test_suite",
                    "evidence_origin": "direct_attempt",
                    "topic_id": self.cpp_topic_id,
                    "language_slug": "cpp",
                    "details": details,
                }
                s, res = self._req(port, "POST", "/api/learning-events", payload)
                self.assertEqual(s, 201)
                self.assertEqual(res["status"], "created")
                if idx == 0:
                    first_id = res["event"]["id"]

            # 2. Idempotent replay (200) & conflict (409)
            replay_payload = {
                "event_type": sorted(CANONICAL_EVENT_TYPES)[0],
                "schema_version": 1,
                "idempotency_key": "key-0",
                "occurred_at": "2026-12-06T12:00:00Z",
                "source_module": "test_suite",
                "evidence_origin": "direct_attempt",
                "topic_id": self.cpp_topic_id,
                "language_slug": "cpp",
                "details": {"summary": f"sample {sorted(CANONICAL_EVENT_TYPES)[0]}"},
            }
            sr, r_res = self._req(port, "POST", "/api/learning-events", replay_payload)
            self.assertEqual(sr, 200)
            self.assertEqual(r_res["status"], "replayed")
            self.assertEqual(r_res["event"]["id"], first_id)

            conflict_payload = {**replay_payload, "details": {"summary": "mutated"}}
            sc, _ = self._req(port, "POST", "/api/learning-events", conflict_payload)
            self.assertEqual(sc, 409)

            # 3. Concurrent duplicate submission
            conc_payload = {**replay_payload, "idempotency_key": "conc-key"}
            with ThreadPoolExecutor(max_workers=4) as pool:
                results = list(pool.map(lambda _: self._req(port, "POST", "/api/learning-events", conc_payload), range(4)))
            self.assertTrue(all(code in (200, 201) for code, _ in results))
            ids = {body["event"]["id"] for _, body in results}
            self.assertEqual(len(ids), 1)

            # 4. Privacy & size rejections
            unapproved_temp = {
                **replay_payload,
                "idempotency_key": "bad-temp",
                "event_type": "tutor.temporary_chat.signal_approved",
                "details": {"approval_status": "pending"},
            }
            self.assertEqual(self._req(port, "POST", "/api/learning-events", unapproved_temp)[0], 422)

            transcript_leak = {
                **replay_payload,
                "idempotency_key": "bad-leak",
                "details": {"transcript": "raw chat"},
            }
            self.assertEqual(self._req(port, "POST", "/api/learning-events", transcript_leak)[0], 422)

            oversized = {
                **replay_payload,
                "idempotency_key": "bad-size",
                "details": {"blob": "x" * 17000},
            }
            self.assertEqual(self._req(port, "POST", "/api/learning-events", oversized)[0], 422)
        finally:
            proc1.terminate()
            proc1.wait(timeout=5)

        # 5. Restart persistence
        proc2 = self._start_server(port)
        try:
            sg, events = self._req(port, "GET", "/api/learning-events?limit=50")
            self.assertEqual(sg, 200)
            self.assertEqual(len(events), 13)  # 12 canonical + 1 concurrent
        finally:
            proc2.terminate()
            proc2.wait(timeout=5)

    def test_02_migration_0004_downgrade_and_reupgrade(self) -> None:
        cfg = Config(str(self.backend_dir / "alembic.ini"))
        cfg.set_main_option("script_location", str(self.backend_dir / "alembic"))
        cfg.set_main_option("sqlalchemy.url", self.db_url)
        command.downgrade(cfg, "0003_topic_completion")
        command.upgrade(cfg, "head")


if __name__ == "__main__":
    unittest.main()
