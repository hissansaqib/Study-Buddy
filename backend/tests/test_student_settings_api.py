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


class StudentSettingsApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.db_path = Path(cls.temp_dir.name) / "api_test.db"
        cls.db_url = f"sqlite:///{cls.db_path.as_posix()}"
        cls.backend_dir = Path(__file__).resolve().parents[1]

        alembic_cfg = Config(str(cls.backend_dir / "alembic.ini"))
        alembic_cfg.set_main_option("script_location", str(cls.backend_dir / "alembic"))
        alembic_cfg.set_main_option("sqlalchemy.url", cls.db_url)
        command.upgrade(alembic_cfg, "head")

        env = os.environ.copy()
        env["STUDY_BUDDY_DB_PATH"] = str(cls.db_path)
        cls.base_url = "http://127.0.0.1:18765"
        cls.proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "18765"],
            cwd=str(cls.backend_dir),
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for _ in range(30):
            try:
                with urllib.request.urlopen(f"{cls.base_url}/api/health", timeout=1) as r:
                    if r.status == 200:
                        break
            except Exception:
                time.sleep(0.2)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.proc.terminate()
        cls.proc.wait(timeout=5)
        cls.temp_dir.cleanup()

    def _req(self, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json"} if data is not None else {}
        req = urllib.request.Request(f"{self.base_url}{path}", data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8"))

    def test_01_missing_student_returns_404(self) -> None:
        self.assertEqual(self._req("GET", "/api/student")[0], 404)
        self.assertEqual(self._req("PATCH", "/api/student", {"display_name": "X"})[0], 404)
        self.assertEqual(self._req("GET", "/api/settings")[0], 404)

    def test_02_student_lifecycle_and_duplicate_rejection(self) -> None:
        code, data = self._req("POST", "/api/student", {"display_name": "Hissan"})
        self.assertEqual(code, 201)
        self.assertEqual(data["display_name"], "Hissan")
        self.assertTrue(data["is_active"])

        # Duplicate creation rejected
        dup_code, _ = self._req("POST", "/api/student", {"display_name": "Another"})
        self.assertEqual(dup_code, 409)

        # Retrieval & persistence across requests
        get_code, get_data = self._req("GET", "/api/student")
        self.assertEqual(get_code, 200)
        self.assertEqual(get_data["id"], data["id"])

        # Update
        p_code, p_data = self._req("PATCH", "/api/student", {"display_name": "Hissan K.", "is_active": False})
        self.assertEqual(p_code, 200)
        self.assertEqual(p_data["display_name"], "Hissan K.")
        self.assertFalse(p_data["is_active"])

    def test_03_settings_defaults_partial_update_and_validation(self) -> None:
        # Default settings created automatically
        g_code, s = self._req("GET", "/api/settings")
        self.assertEqual(g_code, 200)
        self.assertEqual(s["theme"], "light")
        self.assertEqual(s["preferred_explanation_style"], "balanced")
        self.assertEqual(s["preferred_difficulty"], "beginner")
        self.assertEqual(s["preferred_language"], "python")

        # Partial update preserves unspecified fields
        p_code, updated = self._req("PATCH", "/api/settings", {"theme": "dark", "preferred_language": "cpp"})
        self.assertEqual(p_code, 200)
        self.assertEqual(updated["theme"], "dark")
        self.assertEqual(updated["preferred_language"], "cpp")
        self.assertEqual(updated["preferred_explanation_style"], "balanced")
        self.assertEqual(updated["preferred_difficulty"], "beginner")

        # Invalid enum rejected with 422 and does not alter DB
        b_code, _ = self._req("PATCH", "/api/settings", {"theme": "neon-pink"})
        self.assertEqual(b_code, 422)
        self.assertEqual(self._req("GET", "/api/settings")[1]["theme"], "dark")


if __name__ == "__main__":
    unittest.main()
