import json
import logging
import unittest
from unittest.mock import patch

from app.api.ai import get_ai_status, run_ai_diagnostic_test
from app.services.llm_provider import LLMAvailabilityStatus, LLMRequest, LLMResponse, LLMTimeoutError


class _SecretResponseProvider:
    def is_available(self) -> bool:
        return True

    def check_status(self) -> LLMAvailabilityStatus:
        return LLMAvailabilityStatus("ready", True, True, "ok")

    def generate(self, request: LLMRequest) -> LLMResponse:
        return LLMResponse(
            text="SECRET_MODEL_RESPONSE_DO_NOT_LOG",
            model="qwen2.5-coder:7b",
            provider="ollama",
            finish_status="stop",
            duration_ms=42,
        )


class AIDiagnosticsLoggingTests(unittest.TestCase):
    def test_status_and_diagnostic_log_allowlisted_fields_only(self) -> None:
        logging.getLogger("study_buddy.ai_diagnostics").disabled = False
        provider = _SecretResponseProvider()
        with self.assertLogs("study_buddy.ai_diagnostics", level=logging.INFO) as cm:
            get_ai_status(provider=provider)
            res = run_ai_diagnostic_test(provider=provider)
        self.assertTrue(res.success)
        joined = "\n".join(cm.output)
        self.assertIn("ai.status_checked", joined)
        self.assertIn("ai.diagnostic_completed", joined)
        self.assertNotIn("SECRET_MODEL_RESPONSE_DO_NOT_LOG", joined)
        self.assertNotIn("Reply with the single word", joined)

    def test_logging_failure_does_not_break_generation(self) -> None:
        provider = _SecretResponseProvider()
        with patch("app.services.ai_diagnostics.logger.info", side_effect=RuntimeError("disk full")):
            res = run_ai_diagnostic_test(provider=provider)
        self.assertTrue(res.success)
        self.assertEqual(res.response_text, "SECRET_MODEL_RESPONSE_DO_NOT_LOG")


if __name__ == "__main__":
    unittest.main()
