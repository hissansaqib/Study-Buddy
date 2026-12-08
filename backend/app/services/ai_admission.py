from contextlib import contextmanager
from threading import Lock
from typing import Iterator


class AIAdmissionBusyError(RuntimeError):
    """Raised when the local AI generation slot is already occupied."""


class AIAdmissionController:
    """Immediate-admission controller limiting active local AI generations (default max_active=1)."""

    def __init__(self, max_active: int = 1) -> None:
        if max_active < 1:
            raise ValueError("max_active must be >= 1")
        self.max_active = max_active
        self._lock = Lock()
        self._active = 0

    @property
    def active_count(self) -> int:
        with self._lock:
            return self._active

    def try_acquire(self) -> None:
        """Acquire one generation slot immediately or raise AIAdmissionBusyError."""
        with self._lock:
            if self._active >= self.max_active:
                raise AIAdmissionBusyError("Local AI runtime is busy with another request.")
            self._active += 1

    def release(self) -> None:
        with self._lock:
            if self._active > 0:
                self._active -= 1

    @contextmanager
    def admit(self) -> Iterator[None]:
        self.try_acquire()
        try:
            yield
        finally:
            self.release()


class AdmissionLease:
    """Idempotent handle for a slot held across a streaming response lifetime."""

    def __init__(self, controller: AIAdmissionController) -> None:
        controller.try_acquire()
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


ai_admission = AIAdmissionController(max_active=1)
