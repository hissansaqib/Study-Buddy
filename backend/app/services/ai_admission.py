from contextlib import contextmanager
from threading import Condition, Lock
import time
from typing import Iterator

from app.config import settings


class AIAdmissionBusyError(RuntimeError):
    """Raised when the local AI generation slot is already occupied."""


class AIAdmissionController:
    """Bounded admission controller for local AI generations.

    Interactive requests (`background=False`) may wait briefly (up to `wait_seconds`)
    for an active slot to clear. Background requests (`background=True`) acquire a
    slot only when completely idle (`active_count == 0` and no interactive waiters),
    yielding immediately to interactive chats.
    """

    def __init__(self, max_active: int | None = None) -> None:
        resolved_max = settings.ai_max_concurrent if max_active is None else max_active
        if resolved_max < 1:
            raise ValueError("max_active must be >= 1")
        self.max_active = resolved_max
        self._lock = Lock()
        self._cond = Condition(self._lock)
        self._active = 0
        self._interactive_waiters = 0

    @property
    def active_count(self) -> int:
        with self._lock:
            return self._active

    @property
    def interactive_waiters(self) -> int:
        with self._lock:
            return self._interactive_waiters

    def try_acquire(self, *, background: bool = False, wait_seconds: float = 0.0) -> None:
        """Acquire one generation slot or raise AIAdmissionBusyError."""
        with self._cond:
            if background:
                if self._active > 0 or self._interactive_waiters > 0:
                    raise AIAdmissionBusyError(
                        "Local AI runtime is busy or has interactive requests waiting."
                    )
                self._active += 1
                return

            if self._active < self.max_active:
                self._active += 1
                return

            if wait_seconds <= 0.0:
                raise AIAdmissionBusyError("Local AI runtime is busy with another request.")

            deadline = time.monotonic() + wait_seconds
            self._interactive_waiters += 1
            try:
                while self._active >= self.max_active:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0.0:
                        raise AIAdmissionBusyError("Local AI runtime is busy with another request.")
                    self._cond.wait(timeout=remaining)
                self._active += 1
            finally:
                self._interactive_waiters -= 1

    def release(self) -> None:
        with self._cond:
            if self._active > 0:
                self._active -= 1
            self._cond.notify_all()

    @contextmanager
    def admit(self, *, background: bool = False, wait_seconds: float = 0.0) -> Iterator[None]:
        self.try_acquire(background=background, wait_seconds=wait_seconds)
        try:
            yield
        finally:
            self.release()


class AdmissionLease:
    """Idempotent handle for a slot held across a streaming response lifetime."""

    def __init__(
        self,
        controller: AIAdmissionController,
        *,
        background: bool = False,
        wait_seconds: float = 0.0,
    ) -> None:
        controller.try_acquire(background=background, wait_seconds=wait_seconds)
        self._controller = controller
        self._released = False
        self._lock = Lock()

    @property
    def released(self) -> bool:
        return self._released

    def release(self) -> None:
        with self._lock:
            if self._released:
                return
            self._released = True
        self._controller.release()


ai_admission = AIAdmissionController(max_active=settings.ai_max_concurrent)
