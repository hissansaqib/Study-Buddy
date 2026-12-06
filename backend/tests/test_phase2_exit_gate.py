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


class Phase2ExitGateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self.temp_dir.name)
        self.backend_dir = Path(__file__).resolve().parents[1]

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def _start_server(self, db_path: Path, port: int) -> subprocess.Popen:
        env = os.environ.copy()
        env["STUDY_BUDDY_DB_PATH"] = str(db_path)
        proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
            cwd=str(self.backend_dir),
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        base_url = f"http://127.0.0.1:{port}"
        for _ in range(30):
            try:
                with urllib.request.urlopen(f"{base_url}/api/health", timeout=1) as r:
                    if r.status == 200:
                        return proc
            except Exception:
                time.sleep(0.2)
        proc.terminate()
        proc.wait(timeout=5)
        raise RuntimeError(f"Server on port {port} failed to become healthy")

    def _req(self, base_url: str, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json"} if data is not None else {}
        req = urllib.request.Request(f"{base_url}{path}", data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8"))

    def test_persistence_across_backend_process_restarts(self) -> None:
        db_path = self.root / "restart_persist.db"
        alembic_cfg = Config(str(self.backend_dir / "alembic.ini"))
        alembic_cfg.set_main_option("script_location", str(self.backend_dir / "alembic"))
        alembic_cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")
        command.upgrade(alembic_cfg, "head")

        port = 18766
        base_url = f"http://127.0.0.1:{port}"

        proc1 = self._start_server(db_path, port)
        try:
            s1, student = self._req(base_url, "POST", "/api/student", {"display_name": "Restart Learner"})
            self.assertEqual(s1, 201)
            self.assertEqual(student["display_name"], "Restart Learner")

            s2, settings = self._req(
                base_url,
                "PATCH",
                "/api/settings",
                {
                    "theme": "dark",
                    "preferred_language": "python",
                },
            )
            self.assertEqual(s2, 200)
            self.assertEqual(settings["theme"], "dark")
            self.assertEqual(settings["preferred_language"], "python")
        finally:
            proc1.terminate()
            proc1.wait(timeout=5)

        proc2 = self._start_server(db_path, port)
        try:
            g1, student_after = self._req(base_url, "GET", "/api/student")
            self.assertEqual(g1, 200)
            self.assertEqual(student_after["display_name"], "Restart Learner")

            g2, settings_after = self._req(base_url, "GET", "/api/settings")
            self.assertEqual(g2, 200)
            self.assertEqual(settings_after["theme"], "dark")
            self.assertEqual(settings_after["preferred_language"], "python")
        finally:
            proc2.terminate()
            proc2.wait(timeout=5)

    def test_sanitized_database_error_over_http(self) -> None:
        corrupt_db = self.root / "corrupt_http.db"
        corrupt_db.write_bytes(b"SQLite format 3\x00" + (b"\xff" * 4096))

        port = 18767
        base_url = f"http://127.0.0.1:{port}"
        proc = self._start_server(corrupt_db, port)
        try:
            status, body = self._req(base_url, "GET", "/api/student")
            self.assertEqual(status, 500)
            self.assertEqual(body, {"detail": "Internal database error."})
            self.assertNotIn(str(corrupt_db), json.dumps(body))
        finally:
            proc.terminate()
            proc.wait(timeout=5)


if __name__ == "__main__":
    unittest.main()
