import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from alembic import command
from alembic.config import Config
from fastapi import HTTPException
from sqlalchemy.orm import sessionmaker

from app.api.temp_chat import temp_chat_extract_insights, temp_chat_reply
from app.api.tutor import (
    explain_concept,
    generate_lecture,
    post_conversation,
    post_conversation_message,
    post_conversation_summary,
)
from app.db.session import create_sqlite_engine
from app.repositories.student_repo import create_local_student
from app.schemas.temp_chat import TempChatExtractRequest, TempChatReplyRequest, TempChatTurn
from app.schemas.tutor import (
    ChatMessageCreateRequest,
    ConversationCreateRequest,
    LectureGenerateRequest,
    TutorExplainRequest,
)
from app.services.ai_admission import AIAdmissionBusyError
from app.services.ai_response_parser import AIResponseParseError, parse_ai_model_content
from app.services.curriculum_seed import seed_representative_curriculum
from app.services.llm_provider import (
    LLMAvailabilityStatus,
    LLMConnectionError,
    LLMRequest,
    LLMResponse,
    LLMTimeoutError,
    OllamaProvider,
)
from app.services.prompt_templates import prompt_registry
from app.services.tutor_orchestrator import TutorOrchestrationError, run_tutor_generation


class _ContentOnlyProvider:
    def __init__(self, response_text: str | Exception) -> None:
        self.response_text = response_text
        self.last_request: LLMRequest | None = None

    def is_available(self) -> bool:
        return True

    def check_status(self) -> LLMAvailabilityStatus:
        return LLMAvailabilityStatus("ready", True, True, "ok")

    def generate(self, request: LLMRequest) -> LLMResponse:
        self.last_request = request
        if isinstance(self.response_text, Exception):
            raise self.response_text
        return LLMResponse(
            text=self.response_text,
            model="qwen2.5-coder:7b",
            provider="ollama",
            finish_status="stop",
            duration_ms=18,
        )


class AIStructuredOutputContractTests(unittest.TestCase):
    def test_parse_ai_model_content_valid_and_fenced(self) -> None:
        raw = json.dumps({
            "summary_text": "A variable binds a name to a value.",
            "structured_items": ["Dynamic typing in Python", "Explicit types in C++"],
        })
        c1 = parse_ai_model_content(
            raw,
            expected_task_family="conversation_response",
            expected_template_id="temp_chat_reply",
            expected_template_version=1,
        )
        self.assertEqual(c1.summary_text, "A variable binds a name to a value.")
        self.assertEqual(len(c1.structured_items), 2)

        fenced = f"```json\n{raw}\n```"
        c2 = parse_ai_model_content(
            fenced,
            expected_task_family="conversation_response",
            expected_template_id="temp_chat_reply",
            expected_template_version=1,
        )
        self.assertEqual(c2, c1)

        with_matching_family = json.dumps({
            "task_family": "conversation_response",
            "summary_text": "Matches task family.",
            "structured_items": [],
        })
        c3 = parse_ai_model_content(
            with_matching_family,
            expected_task_family="conversation_response",
            expected_template_id="temp_chat_reply",
            expected_template_version=1,
        )
        self.assertEqual(c3.summary_text, "Matches task family.")

    def test_parse_ai_model_content_rejects_invalid_missing_unexpected_and_mismatch(self) -> None:
        cases = [
            ("", "invalid_output"),
            ("   ", "invalid_output"),
            ("not json", "invalid_json"),
            ("[]", "invalid_json"),
            (json.dumps({}), "invalid_schema"),
            (json.dumps({"summary_text": "   "}), "invalid_schema"),
            (json.dumps({"response": "Wrong key"}), "invalid_schema"),
            (json.dumps({"summary_text": "ok", "extra": 123}), "invalid_schema"),
            (
                json.dumps({"task_family": "hint_generation", "summary_text": "Wrong family"}),
                "task_family_mismatch",
            ),
        ]
        for raw, expected_code in cases:
            with self.assertRaises(AIResponseParseError) as ctx:
                parse_ai_model_content(
                    raw,
                    expected_task_family="conversation_response",
                    expected_template_id="temp_chat_reply",
                    expected_template_version=1,
                )
            self.assertEqual(ctx.exception.error_code, expected_code, f"Failed for input: {raw!r}")

    def test_all_six_prompt_templates_specify_exact_json_keys(self) -> None:
        samples = [
            ("tutor_explain", dict(topic_title="Vars", language="python", difficulty="beginner", explanation_style="balanced", question="What?")),
            ("lecture_generate", dict(topic_title="Vars", language="cpp", difficulty="beginner", explanation_style="balanced")),
            ("chat_reply", dict(topic_title="Vars", language="python", difficulty="beginner", history="u: hi", message="why?")),
            ("chat_summarize", dict(topic_title="Vars", history="u: hi")),
            ("temp_chat_reply", dict(topic_title="Vars", language="python", difficulty="beginner", history="(none)", message="What is a var?")),
            ("temp_chat_extract_insights", dict(topic_title="Vars", history="u: var question")),
        ]
        for tid, kwargs in samples:
            rendered = prompt_registry.get(tid, version=1).render(**kwargs)
            self.assertIn("summary_text", rendered, f"{tid} missing summary_text")
            self.assertIn("structured_items", rendered, f"{tid} missing structured_items")
            self.assertNotIn("matching AITaskResponse", rendered, f"{tid} still asks for AITaskResponse")

    def test_ollama_provider_passes_format_json_only_when_requested(self) -> None:
        captured: list[dict] = []

        class _FakeResp:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self) -> bytes:
                return json.dumps({"response": "{}", "model": "qwen2.5-coder:7b", "done": True}).encode("utf-8")

        def _fake_urlopen(req, timeout=None):
            captured.append(json.loads(req.data.decode("utf-8")))
            return _FakeResp()

        prov = OllamaProvider(urlopen_fn=_fake_urlopen)
        prov.generate(LLMRequest(prompt="plain"))
        prov.generate(LLMRequest(prompt="structured", response_format="json"))

        self.assertNotIn("format", captured[0])
        self.assertEqual(captured[1].get("format"), "json")

    def test_orchestrator_constructs_backend_provenance_and_handles_failures(self) -> None:
        prov = _ContentOnlyProvider(
            json.dumps({"summary_text": "Direct answer.", "structured_items": ["Key point"]})
        )
        res = run_tutor_generation(
            prov,
            task_family="conversation_response",
            template_id="temp_chat_reply",
            template_version=1,
            render_vars=dict(
                topic_title="General",
                language="python",
                difficulty="beginner",
                history="(no prior messages)",
                message="Hello",
            ),
        )
        self.assertEqual(prov.last_request.response_format, "json")
        self.assertEqual(res.task_family, "conversation_response")
        self.assertEqual(res.validation_status, "valid")
        self.assertEqual(res.provenance.provider, "ollama")
        self.assertEqual(res.provenance.model, "qwen2.5-coder:7b")
        self.assertEqual(res.provenance.template_id, "temp_chat_reply")
        self.assertEqual(res.provenance.template_version, 1)

        # Unavailable / timeout / busy mappings
        for exc, expected_status, expected_code in [
            (LLMConnectionError("offline"), 503, "runtime_unavailable"),
            (LLMTimeoutError("slow"), 504, "timeout"),
        ]:
            with self.assertRaises(TutorOrchestrationError) as ctx:
                run_tutor_generation(
                    _ContentOnlyProvider(exc),
                    task_family="conversation_response",
                    template_id="temp_chat_reply",
                    template_version=1,
                    render_vars=dict(
                        topic_title="General",
                        language="python",
                        difficulty="beginner",
                        history="(no prior messages)",
                        message="Hello",
                    ),
                )
            self.assertEqual(ctx.exception.status_code, expected_status)
            self.assertEqual(ctx.exception.error_code, expected_code)

        with patch("app.services.tutor_orchestrator.ai_admission.admit", side_effect=AIAdmissionBusyError("busy")):
            with self.assertRaises(TutorOrchestrationError) as ctx_busy:
                run_tutor_generation(
                    prov,
                    task_family="conversation_response",
                    template_id="temp_chat_reply",
                    template_version=1,
                    render_vars=dict(
                        topic_title="General",
                        language="python",
                        difficulty="beginner",
                        history="(no prior messages)",
                        message="Hello",
                    ),
                )
            self.assertEqual(ctx_busy.exception.status_code, 503)
            self.assertEqual(ctx_busy.exception.error_code, "busy")

    def test_temp_chat_and_tutor_endpoints_succeed_with_content_only_model_json(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            db_path = Path(tmp) / "p1_contract.db"
            db_url = f"sqlite:///{db_path.as_posix()}"
            backend_dir = Path(__file__).resolve().parents[1]
            cfg = Config(str(backend_dir / "alembic.ini"))
            cfg.set_main_option("script_location", str(backend_dir / "alembic"))
            cfg.set_main_option("sqlalchemy.url", db_url)
            command.upgrade(cfg, "head")

            engine = create_sqlite_engine(db_url)
            Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
            try:
                with Session() as db:
                    create_local_student(db, "Contract Tester")
                    seed_representative_curriculum(db)

                content_prov = _ContentOnlyProvider(
                    json.dumps({
                        "summary_text": "Structured explanation text.",
                        "structured_items": ["Point A", "Point B"],
                    })
                )

                lecture_prov = _ContentOnlyProvider(
                    json.dumps({
                        "summary_text": "Structured lecture summary.",
                        "structured_items": [
                            "Explanation: Variables store typed values.",
                            "Examples: int count = 0;",
                            "Common Mistakes: Leaving primitives uninitialized.",
                            "Summary: Always declare explicit types and initialize.",
                        ],
                    })
                )
                with Session() as db:
                    # Temporary Chat reply + extract-insights
                    tc_reply = temp_chat_reply(
                        TempChatReplyRequest(message="What is a variable?", history=[]),
                        db=db,
                        provider=content_prov,
                    )
                    self.assertEqual(tc_reply.validation_status, "valid")
                    self.assertEqual(tc_reply.provenance.template_id, "temp_chat_reply")

                    tc_ext = temp_chat_extract_insights(
                        TempChatExtractRequest(history=[TempChatTurn(role="user", content="Vars?")]),
                        db=db,
                        provider=content_prov,
                    )
                    self.assertEqual(tc_ext.task_family, "summary_revision")
                    self.assertEqual(tc_ext.structured_items, ["Point A", "Point B"])

                    # Tutor explain + lecture + permanent chat + summarize
                    exp = explain_concept(
                        TutorExplainRequest(topic_slug="cpp-variables-and-types", question="Explain int"),
                        db=db,
                        provider=content_prov,
                    )
                    self.assertEqual(exp.task_family, "concept_explanation")

                    lec = generate_lecture(
                        LectureGenerateRequest(topic_slug="cpp-variables-and-types"),
                        db=db,
                        provider=lecture_prov,
                    )
                    self.assertEqual(lec.provenance.template_id, "lecture_generate")
                    self.assertEqual(lec.provenance.model, "qwen2.5-coder:7b")

                    conv = post_conversation(
                        ConversationCreateRequest(topic_slug="cpp-variables-and-types", title="Vars Chat"),
                        db=db,
                    )
                    turn = post_conversation_message(
                        conv.id,
                        ChatMessageCreateRequest(content="Why initialize?"),
                        db=db,
                        provider=content_prov,
                    )
                    self.assertEqual(turn.assistant_message.content, "Structured explanation text.")

                    summ = post_conversation_summary(conv.id, db=db, provider=content_prov)
                    self.assertIn("Structured explanation text.", summ.summary_text)

                    # Unexpected key ("response") must still be rejected with 502 invalid_schema
                    bad_prov = _ContentOnlyProvider(json.dumps({"response": "Wrong schema"}))
                    with self.assertRaises(HTTPException) as ctx_bad:
                        temp_chat_reply(
                            TempChatReplyRequest(message="Test bad", history=[]),
                            db=db,
                            provider=bad_prov,
                        )
                    self.assertEqual(ctx_bad.exception.status_code, 502)
                    self.assertEqual(ctx_bad.exception.detail["error_code"], "invalid_schema")
            finally:
                engine.dispose()


if __name__ == "__main__":
    unittest.main()
