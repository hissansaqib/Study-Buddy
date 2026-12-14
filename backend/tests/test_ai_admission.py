import threading
import time
import unittest

from app.api.ai import get_ai_status, run_ai_diagnostic_test
from app.config import settings
from app.services.ai_admission import AIAdmissionBusyError, AIAdmissionController, AdmissionLease, ai_admission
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

    def test_default_concurrency_is_one_and_optional_two_slots_work(self) -> None:
        self.assertEqual(settings.ai_max_concurrent, 1)
        self.assertEqual(ai_admission.max_active, 1)

        ctrl = AIAdmissionController(max_active=2)
        with ctrl.admit():
            self.assertEqual(ctrl.active_count, 1)
            with ctrl.admit():
                self.assertEqual(ctrl.active_count, 2)
                with self.assertRaises(AIAdmissionBusyError):
                    ctrl.try_acquire()
        self.assertEqual(ctrl.active_count, 0)

    def test_interactive_brief_wait_acquires_when_lease_releases_and_rejects_on_timeout(self) -> None:
        ctrl = AIAdmissionController(max_active=1)
        lease1 = AdmissionLease(ctrl)
        acquired = threading.Event()
        errors: list[Exception] = []

        def _waiter() -> None:
            try:
                with ctrl.admit(wait_seconds=1.5):
                    acquired.set()
            except Exception as exc:
                errors.append(exc)

        t = threading.Thread(target=_waiter)
        t.start()
        time.sleep(0.05)
        self.assertFalse(acquired.is_set())
        lease1.release()
        t.join(timeout=2.0)
        self.assertTrue(acquired.is_set())
        self.assertEqual(errors, [])
        self.assertEqual(ctrl.active_count, 0)

        # Timeout expires when active lease is not released in time
        with ctrl.admit():
            with self.assertRaises(AIAdmissionBusyError):
                ctrl.try_acquire(wait_seconds=0.05)
        self.assertEqual(ctrl.active_count, 0)

    def test_background_lease_yields_to_active_or_waiting_interactive(self) -> None:
        # Even with max_active=2, background yields if any interactive request is active
        ctrl = AIAdmissionController(max_active=2)
        with ctrl.admit():
            with self.assertRaises(AIAdmissionBusyError):
                AdmissionLease(ctrl, background=True)

        # Background also yields when an interactive waiter is waiting
        ctrl1 = AIAdmissionController(max_active=1)
        lease = AdmissionLease(ctrl1)
        waiter_started = threading.Event()
        waiter_done = threading.Event()

        def _interactive_waiter() -> None:
            waiter_started.set()
            with ctrl1.admit(wait_seconds=1.0):
                waiter_done.set()

        t = threading.Thread(target=_interactive_waiter)
        t.start()
        self.assertTrue(waiter_started.wait(timeout=1.0))
        # Give the waiter thread a brief moment to enter Condition.wait
        deadline = time.monotonic() + 0.5
        while ctrl1.interactive_waiters == 0 and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertEqual(ctrl1.interactive_waiters, 1)

        with self.assertRaises(AIAdmissionBusyError):
            AdmissionLease(ctrl1, background=True)

        lease.release()
        t.join(timeout=2.0)
        self.assertTrue(waiter_done.is_set())
        self.assertEqual(ctrl1.active_count, 0)

        # Succeeds when completely idle
        bg = AdmissionLease(ctrl1, background=True)
        self.assertEqual(ctrl1.active_count, 1)
        bg.release()
        self.assertEqual(ctrl1.active_count, 0)


if __name__ == "__main__":
    unittest.main()
