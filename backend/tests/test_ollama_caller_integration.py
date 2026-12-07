import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from alembic import command
from alembic.config import Config
from sqlalchemy.orm import sessionmaker

from app.api.recommendations import get_recommendations, post_recommendation_explain
from app.db.session import create_sqlite_engine
from app.repositories.student_repo import create_local_student
from app.schemas.hint import HintRequest
from app.schemas.personalized_revision import PersonalizedRevisionExplainRequest
from app.schemas.revision import RevisionAISummaryRequest
from app.services.curriculum_seed import seed_representative_curriculum
from app.services.hint_service import request_hint
from app.services.llm_provider import OllamaProvider
from app.services.personalized_revision_service import explain_personalized_revision_item
from app.services.revision_service import generate_revision_ai_summary


class _FakeHttpResponse:
    def __init__(self, body: dict) -> None:
        self._raw = json.dumps(body).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self) -> bytes:
        return self._raw


class OllamaCallerIntegrationTests(unittest.TestCase):
    """Exercise the REAL OllamaProvider.generate() method (mocking only urllib urlopen) across all 4 callers."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db_path = Path(self._tmp.name) / "p2_callers.db"
        self.db_url = f"sqlite:///{self.db_path.as_posix()}"
        backend_dir = Path(__file__).resolve().parents[1]
        cfg = Config(str(backend_dir / "alembic.ini"))
        cfg.set_main_option("script_location", str(backend_dir / "alembic"))
        cfg.set_main_option("sqlalchemy.url", self.db_url)
        command.upgrade(cfg, "head")

        self.engine = create_sqlite_engine(self.db_url)
        self.Session = sessionmaker(bind=self.engine, autoflush=False, autocommit=False)
        with self.Session() as db:
            self.student_id = create_local_student(db, "P2 Integration Tester").id
            seed_representative_curriculum(db)

    def tearDown(self) -> None:
        self.engine.dispose()
        self._tmp.cleanup()

    def test_all_four_callers_succeed_through_real_ollama_provider_generate(self) -> None:
        seen_payloads: list[tuple[dict, float]] = []

        def _fake_urlopen(req, timeout=None):
            payload = json.loads(req.data.decode("utf-8"))
            seen_payloads.append((payload, timeout))
            prompt = payload["prompt"]
            if "mistake_reminders" in prompt:
                text = json.dumps({
                    "summary_text": "Concise canonical recap of C++ variables.",
                    "key_points": ["Declare explicit types", "Initialize before reading"],
                    "mistake_reminders": ["Avoid uninitialized local ints"],
                })
            elif "suggested_steps" in prompt:
                text = json.dumps({
                    "explanation_text": "Prioritized to reinforce Python variable fundamentals.",
                    "suggested_steps": ["Review syntax reminders", "Practice in Coding Lab"],
                })
            elif "hint" in prompt.lower():
                text = "Check that your variable is initialized before using it in the loop."
            else:
                text = "Start with this foundational topic to build steady momentum."
            return _FakeHttpResponse({
                "response": text,
                "model": "qwen2.5-coder:7b",
                "done": True,
                "total_duration": 15_000_000,
            })

        orig_init = OllamaProvider.__init__

        def _patched_init(self_prov, *args, **kwargs):
            kwargs["urlopen_fn"] = _fake_urlopen
            orig_init(self_prov, *args, **kwargs)

        with patch.object(OllamaProvider, "__init__", new=_patched_init):
            with self.Session() as db:
                # 1. Quick Revision AI summary (real OllamaProvider, no await bug)
                rev_res = asyncio.run(
                    generate_revision_ai_summary(
                        db,
                        student_id=self.student_id,
                        request=RevisionAISummaryRequest(
                            target_type="topic",
                            slug="cpp-variables-and-types",
                            use_ai=True,
                        ),
                    )
                )
                self.assertEqual(rev_res.source, "ai")
                self.assertFalse(rev_res.is_canonical)
                self.assertIsNotNone(rev_res.provenance)

                # 2. Personalized Revision AI explain (real OllamaProvider, no await bug)
                pers_res = asyncio.run(
                    explain_personalized_revision_item(
                        db,
                        student_id=self.student_id,
                        request=PersonalizedRevisionExplainRequest(
                            target_type="topic",
                            slug="python-variables-and-types",
                            language_scope="python",
                            use_ai=True,
                        ),
                    )
                )
                self.assertEqual(pers_res.source, "ai")
                self.assertFalse(pers_res.is_canonical)
                self.assertIsNotNone(pers_res.provenance)

                # 3. Hint service (real OllamaProvider, timeout=20.0, reads .text)
                hint_res = request_hint(
                    db,
                    student_id=self.student_id,
                    req=HintRequest(
                        category="conceptual",
                        requested_level=1,
                        problem_prompt="Why does my counter start at garbage?",
                        language_slug="cpp",
                    ),
                )
                self.assertEqual(hint_res.source, "ai")
                self.assertIn("initialized", hint_res.hint_text)
                self.assertNotIn("LLMResponse(", hint_res.hint_text)

                # 4. Recommendation explain (real OllamaProvider, timeout=15.0, reads .text)
                recs = get_recommendations(category=None, language_slug=None, db=db)
                self.assertGreaterEqual(len(recs.items), 1)
                rec_exp = post_recommendation_explain(recs.items[0].id, db=db)
                self.assertEqual(rec_exp.source, "ai")
                self.assertIn("foundational", rec_exp.explanation)
                self.assertNotIn("LLMResponse(", rec_exp.explanation)

        # Verify request construction across all 4 calls
        self.assertEqual(len(seen_payloads), 4)
        self.assertEqual(seen_payloads[0][0].get("format"), "json")  # quick revision
        self.assertEqual(seen_payloads[1][0].get("format"), "json")  # personalized revision
        self.assertEqual(seen_payloads[2][1], 20.0)                  # hint timeout
        self.assertEqual(seen_payloads[3][1], 15.0)                  # recommendation timeout


if __name__ == "__main__":
    unittest.main()
