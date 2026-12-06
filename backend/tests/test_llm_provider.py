import io
import json
import logging
import unittest
import urllib.error
from contextlib import nullcontext

from app.config import Settings
from app.services.llm_provider import (
    LLMConnectionError,
    LLMMalformedResponseError,
    LLMModelUnavailableError,
    LLMRequest,
    LLMTimeoutError,
    OllamaProvider,
)


class _FakeResponse:
    def __init__(self, body: bytes, status: int = 200) -> None:
        self._body = body
        self.status = status

    def read(self) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *_args) -> None:
        return None


class OllamaProviderTests(unittest.TestCase):
    def test_valid_response_and_metadata_normalization(self) -> None:
        def fake_urlopen(req, timeout=None):
            payload = json.loads(req.data.decode("utf-8"))
            self.assertEqual(payload["model"], "qwen2.5-coder:7b")
            self.assertEqual(payload["stream"], False)
            return _FakeResponse(
                json.dumps({
                    "model": "qwen2.5-coder:7b",
                    "response": "int x = 5;",
                    "done": True,
                    "done_reason": "stop",
                    "total_duration": 250_000_000,
                    "eval_count": 12,
                }).encode("utf-8")
            )

        provider = OllamaProvider(urlopen_fn=fake_urlopen)
        res = provider.generate(LLMRequest(prompt="Declare an int", temperature=0.2, max_tokens=64))
        self.assertEqual(res.text, "int x = 5;")
        self.assertEqual(res.model, "qwen2.5-coder:7b")
        self.assertEqual(res.provider, "ollama")
        self.assertEqual(res.finish_status, "stop")
        self.assertEqual(res.duration_ms, 250)
        self.assertEqual(res.eval_count, 12)

    def test_availability_check(self) -> None:
        ok_provider = OllamaProvider(urlopen_fn=lambda req, timeout=None: _FakeResponse(b"{}", 200))
        self.assertTrue(ok_provider.is_available())

        def fail_open(req, timeout=None):
            raise urllib.error.URLError("refused")

        down_provider = OllamaProvider(urlopen_fn=fail_open)
        self.assertFalse(down_provider.is_available())

    def test_malformed_responses(self) -> None:
        bad_json = OllamaProvider(urlopen_fn=lambda req, timeout=None: _FakeResponse(b"{not-json"))
        with self.assertRaises(LLMMalformedResponseError):
            bad_json.generate(LLMRequest(prompt="hi"))

        missing_resp = OllamaProvider(urlopen_fn=lambda req, timeout=None: _FakeResponse(b'{"done": true}'))
        with self.assertRaises(LLMMalformedResponseError):
            missing_resp.generate(LLMRequest(prompt="hi"))

    def test_connection_timeout_and_model_unavailable_and_no_prompt_in_logs(self) -> None:
        secret_prompt = "SECRET_STUDENT_PROMPT_DO_NOT_LOG"

        def conn_err(req, timeout=None):
            raise urllib.error.URLError("connection refused")

        with self.assertLogs("app.services.llm_provider", level=logging.WARNING) as cm:
            with self.assertRaises(LLMConnectionError) as ctx:
                OllamaProvider(urlopen_fn=conn_err).generate(LLMRequest(prompt=secret_prompt))
        self.assertNotIn(secret_prompt, str(ctx.exception))
        self.assertNotIn(secret_prompt, "\n".join(cm.output))

        def timeout_err(req, timeout=None):
            raise TimeoutError("timed out")

        with self.assertRaises(LLMTimeoutError):
            OllamaProvider(urlopen_fn=timeout_err).generate(LLMRequest(prompt="hi"))

        def model_404(req, timeout=None):
            raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, io.BytesIO(b""))

        with self.assertRaises(LLMModelUnavailableError):
            OllamaProvider(urlopen_fn=model_404).generate(LLMRequest(prompt="hi"))

    def test_configuration_overrides(self) -> None:
        s = Settings(
            ollama_base_url="http://127.0.0.1:11435/",
            ollama_model="custom-model:latest",
            ollama_timeout_seconds=12.5,
        )
        self.assertEqual(s.ollama_base_url, "http://127.0.0.1:11435/")
        p = OllamaProvider(base_url=s.ollama_base_url, default_model=s.ollama_model, timeout_seconds=s.ollama_timeout_seconds)
        self.assertEqual(p.base_url, "http://127.0.0.1:11435")
        self.assertEqual(p.default_model, "custom-model:latest")
        self.assertEqual(p.timeout_seconds, 12.5)


if __name__ == "__main__":
    unittest.main()
