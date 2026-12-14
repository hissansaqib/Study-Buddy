import io
import json
import logging
import unittest
import urllib.error
from contextlib import nullcontext

from app.config import Settings
from app.services.llm_provider import (
    LLMCancelledError,
    LLMChatMessage,
    LLMChatRequest,
    LLMConnectionError,
    LLMMalformedResponseError,
    LLMModelUnavailableError,
    LLMRequest,
    LLMTimeoutError,
    MAX_GENERATION_RETRIES,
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
            self.assertEqual(payload["model"], "qwen2.5-coder:3b")
            self.assertEqual(payload["stream"], False)
            return _FakeResponse(
                json.dumps({
                    "model": "qwen2.5-coder:3b",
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
        self.assertEqual(res.model, "qwen2.5-coder:3b")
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

        logging.getLogger("app.services.llm_provider").disabled = False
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

    def test_status_states_and_tag_matching(self) -> None:
        # 1. Ready (exact tag)
        ready_p = OllamaProvider(
            default_model="qwen2.5-coder:7b",
            urlopen_fn=lambda req, timeout=None: _FakeResponse(
                json.dumps({"models": [{"name": "qwen2.5-coder:7b"}]}).encode("utf-8")
            ),
        )
        s_ready = ready_p.check_status()
        self.assertEqual(s_ready.status_code, "ready")
        self.assertTrue(s_ready.runtime_available)
        self.assertTrue(s_ready.model_available)

        # 2. Tag matching (:latest normalization)
        latest_p = OllamaProvider(
            default_model="llama3",
            urlopen_fn=lambda req, timeout=None: _FakeResponse(
                json.dumps({"models": [{"name": "llama3:latest"}]}).encode("utf-8")
            ),
        )
        self.assertEqual(latest_p.check_status().status_code, "ready")

        # 3. Model missing
        missing_p = OllamaProvider(
            default_model="qwen2.5-coder:7b",
            urlopen_fn=lambda req, timeout=None: _FakeResponse(
                json.dumps({"models": [{"name": "other:7b"}]}).encode("utf-8")
            ),
        )
        s_missing = missing_p.check_status()
        self.assertEqual(s_missing.status_code, "model_missing")
        self.assertTrue(s_missing.runtime_available)
        self.assertFalse(s_missing.model_available)

        # 4. Runtime unreachable
        def fail_open(req, timeout=None):
            raise urllib.error.URLError("refused")

        s_down = OllamaProvider(urlopen_fn=fail_open).check_status()
        self.assertEqual(s_down.status_code, "runtime_unavailable")
        self.assertFalse(s_down.runtime_available)
        self.assertFalse(s_down.model_available)

        # 5. Malformed tags response
        s_err = OllamaProvider(urlopen_fn=lambda req, timeout=None: _FakeResponse(b"{bad")).check_status()
        self.assertEqual(s_err.status_code, "status_error")
        self.assertTrue(s_err.runtime_available)
        self.assertFalse(s_err.model_available)

    def test_ai_status_endpoint_returns_sanitized_schema(self) -> None:
        from app.api.ai import get_ai_status
        res = get_ai_status(provider=OllamaProvider())
        self.assertIn(res.status_code, {"ready", "model_missing", "runtime_unavailable", "status_error"})
        self.assertIsInstance(res.runtime_available, bool)
        self.assertIsInstance(res.model_available, bool)
        self.assertIsInstance(res.message, str)

    def test_timeout_bounds_no_retry_and_cancellation(self) -> None:
        self.assertEqual(MAX_GENERATION_RETRIES, 0)
        with self.assertRaises(ValueError):
            OllamaProvider(timeout_seconds=0.5)
        with self.assertRaises(ValueError):
            OllamaProvider(timeout_seconds=121.0)

        calls = 0

        def timeout_once(req, timeout=None):
            nonlocal calls
            calls += 1
            raise TimeoutError("timed out")

        with self.assertRaises(LLMTimeoutError):
            OllamaProvider(urlopen_fn=timeout_once).generate(LLMRequest(prompt="hi"))
        self.assertEqual(calls, 1)

        # Cancelled before dispatch -> never calls urlopen, never retries
        calls = 0
        with self.assertRaises(LLMCancelledError):
            OllamaProvider(urlopen_fn=timeout_once).generate(
                LLMRequest(prompt="hi", cancel_check=lambda: True)
            )
        self.assertEqual(calls, 0)

    def test_chat_and_chat_stream_pass_messages_num_ctx_and_handle_cancel(self) -> None:
        captured: dict[str, object] = {}

        def fake_chat_urlopen(req, timeout=None):
            captured["url"] = req.full_url
            captured["timeout"] = timeout
            captured["payload"] = json.loads(req.data.decode("utf-8"))
            return _FakeResponse(
                json.dumps({
                    "model": "qwen2.5-coder:3b",
                    "message": {"role": "assistant", "content": "Loops repeat a block of code."},
                    "done": True,
                    "done_reason": "stop",
                    "total_duration": 120_000_000,
                    "eval_count": 8,
                }).encode("utf-8")
            )

        provider = OllamaProvider(urlopen_fn=fake_chat_urlopen)
        res = provider.chat(
            LLMChatRequest(
                messages=[
                    LLMChatMessage(role="system", content="You are Study Buddy."),
                    LLMChatMessage(role="user", content="Explain loops"),
                ]
            )
        )
        self.assertEqual(captured["url"], "http://127.0.0.1:11434/api/chat")
        self.assertEqual(captured["timeout"], 120.0)
        payload = captured["payload"]
        assert isinstance(payload, dict)
        self.assertEqual(payload["model"], "qwen2.5-coder:3b")
        self.assertEqual(payload["stream"], False)
        self.assertNotIn("format", payload)
        self.assertEqual(payload["options"], {"num_ctx": 8192, "temperature": 0.4})
        self.assertEqual(
            payload["messages"],
            [
                {"role": "system", "content": "You are Study Buddy."},
                {"role": "user", "content": "Explain loops"},
            ],
        )
        self.assertEqual(res.text, "Loops repeat a block of code.")

        # Streaming NDJSON response + mid-stream cancellation
        class _StreamFakeResponse:
            def __init__(self, lines: list[bytes]) -> None:
                self._lines = iter(lines)
                self.closed = False

            def __iter__(self):
                return self

            def __next__(self) -> bytes:
                return next(self._lines)

            def __enter__(self):
                return self

            def __exit__(self, *_args) -> None:
                self.closed = True

        stream_lines = [
            json.dumps({"message": {"role": "assistant", "content": "Hello "}, "done": False}).encode("utf-8") + b"\n",
            json.dumps({"message": {"role": "assistant", "content": "world"}, "done": False}).encode("utf-8") + b"\n",
            json.dumps({"message": {"role": "assistant", "content": ""}, "done": True}).encode("utf-8") + b"\n",
        ]
        stream_holder: list[_StreamFakeResponse] = []

        def fake_stream_urlopen(req, timeout=None):
            captured["stream_payload"] = json.loads(req.data.decode("utf-8"))
            r = _StreamFakeResponse(stream_lines)
            stream_holder.append(r)
            return r

        tokens = list(
            OllamaProvider(urlopen_fn=fake_stream_urlopen).chat_stream(
                LLMChatRequest(messages=[LLMChatMessage(role="user", content="Hi")], num_ctx=4096)
            )
        )
        self.assertEqual(tokens, ["Hello ", "world"])
        self.assertEqual(captured["stream_payload"]["stream"], True)
        self.assertEqual(captured["stream_payload"]["options"]["num_ctx"], 4096)
        self.assertEqual(captured["stream_payload"]["options"]["num_predict"], 1024)
        self.assertEqual(captured["stream_payload"]["options"]["repeat_penalty"], 1.1)
        self.assertTrue(stream_holder[0].closed)

        # Streaming breaks immediately on done: true without reading trailing lines, and uses explicit max_tokens + stream timeout
        stream_timeouts: list[float | None] = []
        trailing_sentinel = [False]

        class _DoneBreakResponse:
            def __init__(self) -> None:
                self._idx = 0
                self.closed = False
                self._lines = [
                    json.dumps({"message": {"role": "assistant", "content": "Part 1"}, "done": False}).encode("utf-8") + b"\n",
                    json.dumps({"message": {"role": "assistant", "content": ""}, "done": True}).encode("utf-8") + b"\n",
                    json.dumps({"message": {"role": "assistant", "content": "SHOULD_NOT_READ"}, "done": False}).encode("utf-8") + b"\n",
                ]

            def __iter__(self):
                return self

            def __next__(self) -> bytes:
                if self._idx >= len(self._lines):
                    raise StopIteration
                if self._idx == 2:
                    trailing_sentinel[0] = True
                line = self._lines[self._idx]
                self._idx += 1
                return line

            def close(self) -> None:
                self.closed = True

            def __enter__(self):
                return self

            def __exit__(self, *_args) -> None:
                self.closed = True

        done_holder: list[_DoneBreakResponse] = []

        def fake_done_urlopen(req, timeout=None):
            stream_timeouts.append(timeout)
            captured["override_payload"] = json.loads(req.data.decode("utf-8"))
            r = _DoneBreakResponse()
            done_holder.append(r)
            return r

        aborts: list[object] = []
        done_tokens = list(
            OllamaProvider(urlopen_fn=fake_done_urlopen, timeout_seconds=120.0).chat_stream(
                LLMChatRequest(
                    messages=[LLMChatMessage(role="user", content="Hi")],
                    max_tokens=512,
                    register_abort=aborts.append,
                )
            )
        )
        self.assertEqual(done_tokens, ["Part 1"])
        self.assertFalse(trailing_sentinel[0])
        self.assertEqual(captured["override_payload"]["options"]["num_predict"], 512)
        self.assertLessEqual(stream_timeouts[0], 45.0)
        self.assertEqual(len(aborts), 1)
        self.assertTrue(done_holder[0].closed)

        # StreamOutputGuard stops on blank lines, repeated lines, repeated blocks, and max_chars
        from app.services.llm_provider import StreamOutputGuard

        guard_blanks = StreamOutputGuard(max_chars=5000, max_consecutive_blank_lines=4)
        stopped = False
        for _ in range(10):
            _, stop_now = guard_blanks.feed("\n")
            if stop_now:
                stopped = True
                break
        self.assertTrue(stopped)

        guard_rep = StreamOutputGuard(max_chars=5000, max_repeated_lines=3)
        stopped_rep = False
        for _ in range(5):
            _, stop_now = guard_rep.feed("int x = 0;\n")
            if stop_now:
                stopped_rep = True
                break
        self.assertTrue(stopped_rep)

        guard_block = StreamOutputGuard(max_chars=5000)
        block = "This is a degenerate repeated explanation sentence. "
        _, s1 = guard_block.feed(block)
        _, s2 = guard_block.feed(block)
        _, s3 = guard_block.feed(block)
        self.assertFalse(s1)
        self.assertFalse(s2)
        self.assertTrue(s3)

        guard_cap = StreamOutputGuard(max_chars=10)
        emitted, s_cap = guard_cap.feed("abcdefghijklmno")
        self.assertEqual(emitted, "abcdefghij")
        self.assertTrue(s_cap)

        # Adaptive output token budgets & done_reason callback
        from app.services.llm_provider import resolve_chat_max_output_tokens

        self.assertEqual(resolve_chat_max_output_tokens("concise", "explain pointers", 1024), 768)
        self.assertEqual(resolve_chat_max_output_tokens("balanced", "explain pointers", 1024), 1536)
        self.assertEqual(resolve_chat_max_output_tokens("detailed", "explain pointers", 1024), 2560)
        self.assertEqual(
            resolve_chat_max_output_tokens("detailed", "briefly explain pointers in 2 sentences", 1024),
            640,
        )
        self.assertEqual(
            resolve_chat_max_output_tokens("balanced", "explain pointers in detail with full code", 1024),
            2304,
        )
        self.assertEqual(
            resolve_chat_max_output_tokens("detailed", "explain pointers", 1024, is_continuation=True),
            3072,
        )

        # done_reason propagation from Ollama NDJSON final chunk
        reasons: list[str] = []

        class _LengthDoneResponse:
            def __iter__(self):
                return iter(
                    [
                        json.dumps({"message": {"role": "assistant", "content": "Part"}, "done": False}).encode("utf-8") + b"\n",
                        json.dumps({"message": {"role": "assistant", "content": ""}, "done": True, "done_reason": "length"}).encode("utf-8") + b"\n",
                    ]
                )

            def close(self) -> None:
                pass

            def __enter__(self):
                return self

            def __exit__(self, *_args) -> None:
                pass

        list(
            OllamaProvider(urlopen_fn=lambda req, timeout=None: _LengthDoneResponse()).chat_stream(
                LLMChatRequest(
                    messages=[LLMChatMessage(role="user", content="Hi")],
                    on_done_reason=reasons.append,
                )
            )
        )
        self.assertEqual(reasons, ["length"])

        # Mid-stream cancellation closes response cleanly
        seen = 0

        def cancel_after_one() -> bool:
            return seen >= 1

        def fake_cancel_urlopen(req, timeout=None):
            r = _StreamFakeResponse(stream_lines)
            stream_holder.append(r)
            return r

        gen = OllamaProvider(urlopen_fn=fake_cancel_urlopen).chat_stream(
            LLMChatRequest(
                messages=[LLMChatMessage(role="user", content="Hi")],
                cancel_check=cancel_after_one,
            )
        )
        first = next(gen)
        self.assertEqual(first, "Hello ")
        seen += 1
        with self.assertRaises(LLMCancelledError):
            next(gen)
        self.assertTrue(stream_holder[-1].closed)


if __name__ == "__main__":
    unittest.main()
