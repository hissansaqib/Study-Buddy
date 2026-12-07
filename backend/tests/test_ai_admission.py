import threading
import unittest

from app.api.ai import get_ai_status, run_ai_diagnostic_test
from app.services.ai_admission import AIAdmissionBusyError, AIAdmissionController, ai_admission
from app.services.llm_provider import (
    LLMAvailabilityStatus,
    LLMCancelledError,
    LLMRequest,
    LLMResponse,
    LLMTimeoutError,
)


class _BlockingProvider:
    def __init__(self) -> None:
        self.entered = threading.Event()
        self.release = threading.Event()
        self.active = 0
        self.max_seen = 0

    def is_available(self) -> bool:
        return True

    def check_status(self) -> LLMAvailabilityStatus:
        return LLMAvailabilityStatus("ready", True, True, "ok")

    def generate(self, request: LLMRequest) -> LLMResponse:
        self.active += 1
        self.max_seen = max(self.max_seen, self.active)
        self.entered.set()
        self.release.wait(timeout=2.0)
        self.active -= 1
        return LLMResponse(text="OK", model="qwen2.5-coder:7b", provider="ollama", finish_status="stop")


class AIAdmissionTests(unittest.TestCase):
    def test_concurrent_second_request_returns_busy_and_status_is_unblocked(self) -> None:
        provider = _BlockingProvider()
        results: list = []

        t1 = threading.Thread(target=lambda: results.append(run_ai_diagnostic_test(provider=provider)))
        t1.start()
        self.assertTrue(provider.entered.wait(timeout=2.0))

        # Status check must not be blocked or consume capacity
        status_res = get_ai_status(provider=provider)
        self.assertEqual(status_res.status_code, "ready")

        # Simultaneous second generation request must receive busy
        busy_res = run_ai_diagnostic_test(provider=provider)
        self.assertFalse(busy_res.success)
        self.assertEqual(busy_res.status_code, "busy")

        provider.release.set()
        t1.join(timeout=2.0)
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0].success)
        self.assertEqual(provider.max_seen, 1)
        self.assertEqual(ai_admission.active_count, 0)

    def test_admission_released_on_timeout_and_cancellation(self) -> None:
        ctrl = AIAdmissionController(max_active=1)
        with self.assertRaises(LLMTimeoutError):
            with ctrl.admit():
                raise LLMTimeoutError("timeout")
        self.assertEqual(ctrl.active_count, 0)

        with self.assertRaises(LLMCancelledError):
            with ctrl.admit():
                raise LLMCancelledError("cancelled")
        self.assertEqual(ctrl.active_count, 0)

        with ctrl.admit():
            self.assertEqual(ctrl.active_count, 1)
            with self.assertRaises(AIAdmissionBusyError):
                with ctrl.admit():
                    pass
        self.assertEqual(ctrl.active_count, 0)


if __name__ == "__main__":
    unittest.main()
