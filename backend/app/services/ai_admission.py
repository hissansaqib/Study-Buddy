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

    @contextmanager
    def admit(self) -> Iterator[None]:
        with self._lock:
            if self._active >= self.max_active:
                raise AIAdmissionBusyError("Local AI runtime is busy with another request.")
            self._active += 1
        try:
            yield
        finally:
            with self._lock:
                self._active -= 1


ai_admission = AIAdmissionController(max_active=1)
