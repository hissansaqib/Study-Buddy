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
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.db.session import create_sqlite_engine
from app.models.curriculum import ContentItem, ContentVersion, Topic
from app.services.curriculum_seed import seed_representative_curriculum


class CurriculumApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.db_path = Path(cls.temp_dir.name) / "curriculum_api_test.db"
        cls.db_url = f"sqlite:///{cls.db_path.as_posix()}"
        cls.backend_dir = Path(__file__).resolve().parents[1]

        alembic_cfg = Config(str(cls.backend_dir / "alembic.ini"))
        alembic_cfg.set_main_option("script_location", str(cls.backend_dir / "alembic"))
        alembic_cfg.set_main_option("sqlalchemy.url", cls.db_url)
        command.upgrade(alembic_cfg, "head")

        eng = create_sqlite_engine(cls.db_url)
        Session = sessionmaker(autocommit=False, autoflush=False, bind=eng)
        with Session() as db:
            seed_representative_curriculum(db)
            # Add an unapproved AI draft content item that must NEVER be exposed.
            t = db.execute(select(Topic).where(Topic.slug == "cpp-variables-and-types")).scalar_one()
            draft_item = ContentItem(
                slug="unapproved-ai-draft",
                content_type="lecture_section",
                topic_id=t.id,
                content_role="canonical",
                sort_order=99,
            )
            db.add(draft_item)
            db.flush()
            draft_ver = ContentVersion(
                content_item_id=draft_item.id,
                version_number=1,
                title="Unapproved AI Draft",
                body_json=json.dumps({"markdown": "Should not appear"}),
                status="pending_review",
                source_type="ai_generated",
                creator_type="ai",
                review_decision="pending",
            )
            db.add(draft_ver)
            db.flush()
            draft_item.current_published_version_id = draft_ver.id
            db.commit()
        eng.dispose()

        env = os.environ.copy()
        env["STUDY_BUDDY_DB_PATH"] = str(cls.db_path)
        cls.base_url = "http://127.0.0.1:18768"
        cls.proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "18768"],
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

    def _get(self, path: str) -> tuple[int, object]:
        req = urllib.request.Request(f"{self.base_url}{path}", method="GET")
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8"))

    def test_01_subjects_and_languages(self) -> None:
        s1, subs = self._get("/api/curriculum/subjects")
        self.assertEqual(s1, 200)
        self.assertEqual([s["slug"] for s in subs], ["programming-fundamentals"])

        s2, langs = self._get("/api/curriculum/languages")
        self.assertEqual(s2, 200)
        self.assertEqual([l["slug"] for l in langs], ["cpp", "python", "java"])

    def test_02_topics_filter_includes_language_neutral_and_excludes_other_lang(self) -> None:
        s, topics = self._get("/api/curriculum/topics?subject_slug=programming-fundamentals&language_slug=cpp")
        self.assertEqual(s, 200)
        slugs = [t["slug"] for t in topics]
        self.assertIn("problem-decomposition", slugs)
        self.assertIn("cpp-variables-and-types", slugs)
        self.assertNotIn("python-variables-and-types", slugs)

    def test_03_topic_detail_excludes_unapproved_ai_draft(self) -> None:
        s, detail = self._get("/api/curriculum/topics/cpp-variables-and-types")
        self.assertEqual(s, 200)
        self.assertEqual(detail["slug"], "cpp-variables-and-types")
        self.assertEqual([c["slug"] for c in detail["concepts"]], ["concept-variables-and-data-types"])
        self.assertTrue(len(detail["subtopics"]) >= 2)
        self.assertTrue(len(detail["learning_objectives"]) >= 2)
        self.assertEqual(detail["prerequisites"][0]["strength"], "advisory")
        content_slugs = [c["slug"] for c in detail["content_items"]]
        self.assertIn("syntax-cpp-variables", content_slugs)
        self.assertNotIn("unapproved-ai-draft", content_slugs)

    def test_04_unknown_identifiers_return_404(self) -> None:
        self.assertEqual(self._get("/api/curriculum/topics?subject_slug=nope")[0], 404)
        self.assertEqual(self._get("/api/curriculum/topics?language_slug=rust")[0], 404)
        self.assertEqual(self._get("/api/curriculum/topics/missing-topic")[0], 404)


if __name__ == "__main__":
    unittest.main()
