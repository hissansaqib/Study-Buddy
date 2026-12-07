import unittest

from app.api.ai import MAX_DIAGNOSTIC_RESPONSE_CHARS, get_ai_status, run_ai_diagnostic_test
from app.services.llm_provider import (
    LLMAvailabilityStatus,
    LLMCancelledError,
    LLMConnectionError,
    LLMMalformedResponseError,
    LLMModelUnavailableError,
    LLMRequest,
    LLMResponse,
    LLMTimeoutError,
)


class _StubProvider:
    def __init__(self, outcome) -> None:
        self.outcome = outcome
        self.generate_calls = 0

    def is_available(self) -> bool:
        return True

    def check_status(self) -> LLMAvailabilityStatus:
        return LLMAvailabilityStatus(
            status_code="ready",
            runtime_available=True,
            model_available=True,
            message="Local AI runtime and configured model are available.",
        )

    def generate(self, request: LLMRequest) -> LLMResponse:
        self.generate_calls += 1
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


class AIDiagnosticTests(unittest.TestCase):
    def test_successful_diagnostic_and_length_limit(self) -> None:
        long_text = "A" * (MAX_DIAGNOSTIC_RESPONSE_CHARS + 100)
        provider = _StubProvider(
            LLMResponse(text=long_text, model="qwen2.5-coder:7b", provider="ollama", finish_status="stop")
        )
        res = run_ai_diagnostic_test(provider=provider)
        self.assertTrue(res.success)
        self.assertEqual(res.status_code, "ok")
        self.assertEqual(len(res.response_text or ""), MAX_DIAGNOSTIC_RESPONSE_CHARS)
        self.assertEqual(provider.generate_calls, 1)

    def test_failure_modes_and_sanitization(self) -> None:
        cases = [
            (LLMCancelledError("secret"), "cancelled"),
            (LLMConnectionError("secret"), "runtime_unavailable"),
            (LLMModelUnavailableError("secret"), "model_missing"),
            (LLMTimeoutError("secret"), "timeout"),
            (LLMMalformedResponseError("secret"), "malformed_response"),
            (RuntimeError("C:\\internal\\path\\secret"), "provider_error"),
            (LLMResponse(text="   ", model="m", provider="ollama", finish_status="stop"), "malformed_response"),
        ]
        for outcome, expected_code in cases:
            res = run_ai_diagnostic_test(provider=_StubProvider(outcome))
            self.assertFalse(res.success)
            self.assertEqual(res.status_code, expected_code)
            self.assertNotIn("secret", res.message)
            self.assertIsNone(res.response_text)

    def test_status_does_not_trigger_generation_and_recovery_works(self) -> None:
        provider = _StubProvider(LLMConnectionError("down"))
        get_ai_status(provider=provider)
        self.assertEqual(provider.generate_calls, 0)

        fail_res = run_ai_diagnostic_test(provider=provider)
        self.assertFalse(fail_res.success)

        provider.outcome = LLMResponse(text="OK", model="qwen2.5-coder:7b", provider="ollama", finish_status="stop")
        ok_res = run_ai_diagnostic_test(provider=provider)
        self.assertTrue(ok_res.success)
        self.assertEqual(ok_res.response_text, "OK")


if __name__ == "__main__":
    unittest.main()
