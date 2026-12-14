from __future__ import annotations

from array import array
from contextlib import contextmanager
import math
from pathlib import Path
import sys
from threading import Lock
from typing import Any, Callable, Iterator, Literal

import numpy as np

from app.config import settings

STTStatusState = Literal["unloaded", "loading", "ready", "unavailable"]

DEFAULT_SAMPLE_RATE = 16000
DEFAULT_RMS_SPEECH_THRESHOLD = 0.01


class STTAdmissionBusyError(RuntimeError):
    """Raised when a local speech-to-text session is already active."""


class STTUnavailableError(RuntimeError):
    """Raised when the local Whisper speech model cannot be loaded or used."""


class STTAdmissionLock:
    """Dedicated admission lock limiting active local Whisper STT sessions."""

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

    @property
    def busy(self) -> bool:
        with self._lock:
            return self._active >= self.max_active

    def try_acquire(self) -> None:
        """Acquire the STT slot immediately or raise STTAdmissionBusyError."""
        with self._lock:
            if self._active >= self.max_active:
                raise STTAdmissionBusyError("Voice input is already active in another panel.")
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

    def acquire_lease(self) -> STTAdmissionLease:
        return STTAdmissionLease(self)


class STTAdmissionLease:
    """Idempotent handle for an STT slot held for the lifetime of a WebSocket session."""

    def __init__(self, controller: STTAdmissionLock) -> None:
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


stt_admission = STTAdmissionLock(max_active=1)


def compute_pcm16_rms(pcm_bytes: bytes) -> float:
    """Compute normalized [0.0, 1.0] RMS energy from little-endian int16 PCM bytes."""
    usable = len(pcm_bytes) - (len(pcm_bytes) % 2)
    if usable <= 0:
        return 0.0
    view = memoryview(pcm_bytes)[:usable]
    try:
        samples = np.frombuffer(view, dtype="<i2").astype(np.float32) / 32768.0
        if samples.size == 0:
            return 0.0
        return float(np.sqrt(np.mean(samples * samples)))
    except Exception:
        # Pure-Python fallback if NumPy array conversion fails unexpectedly.
        arr = array("h")
        arr.frombytes(view)
        if sys.byteorder != "little":
            arr.byteswap()
        if not arr:
            return 0.0
        mean_sq = sum((sample / 32768.0) ** 2 for sample in arr) / len(arr)
        return math.sqrt(mean_sq)


def _default_whisper_model_factory(model_size: str, models_dir: Path) -> Any:
    from faster_whisper import WhisperModel

    return WhisperModel(
        model_size,
        device="cpu",
        compute_type="int8",
        download_root=str(models_dir),
    )


class LocalWhisperSTTService:
    """Thread-safe, lazy-loaded local faster-whisper speech-to-text service."""

    def __init__(
        self,
        *,
        model_size: str | None = None,
        models_dir: Path | None = None,
        enabled: bool | None = None,
        model_factory: Callable[[str, Path], Any] | None = None,
        admission_lock: STTAdmissionLock | None = None,
    ) -> None:
        self._model_size_override = model_size
        self._models_dir_override = models_dir
        self._enabled_override = enabled
        self._model_factory = model_factory or _default_whisper_model_factory
        self._admission_lock = admission_lock or stt_admission

        self._state_lock = Lock()
        self._load_lock = Lock()
        self._model: Any | None = None
        self._status: STTStatusState = "unloaded"
        self._error_message: str | None = None

    @property
    def _effective_enabled(self) -> bool:
        if self._enabled_override is not None:
            return self._enabled_override
        return bool(settings.stt_enabled)

    @property
    def _effective_model_size(self) -> str:
        if self._model_size_override is not None:
            return self._model_size_override
        return str(settings.stt_model_size).strip() or "base.en"

    @property
    def _effective_models_dir(self) -> Path:
        if self._models_dir_override is not None:
            return self._models_dir_override
        return settings.resolved_stt_models_dir

    def get_status(self) -> dict[str, Any]:
        """Return sanitized local STT availability and loading state."""
        model_size = self._effective_model_size
        busy = self._admission_lock.busy

        if not self._effective_enabled:
            return {
                "available": False,
                "status": "unavailable",
                "model": model_size,
                "busy": busy,
                "message": "Local speech-to-text is disabled in configuration.",
            }

        with self._state_lock:
            status = self._status
            error_message = self._error_message

        if status == "ready":
            return {
                "available": True,
                "status": "ready",
                "model": model_size,
                "busy": busy,
                "message": f"Local speech model '{model_size}' is ready.",
            }
        if status == "loading":
            return {
                "available": True,
                "status": "loading",
                "model": model_size,
                "busy": busy,
                "message": f"Loading local speech model '{model_size}'...",
            }
        if status == "unavailable":
            return {
                "available": False,
                "status": "unavailable",
                "model": model_size,
                "busy": busy,
                "message": error_message
                or (
                    f"Local speech model '{model_size}' is not cached yet. "
                    f"Connect once to download it into {self._effective_models_dir}."
                ),
            }
        return {
            "available": True,
            "status": "unloaded",
            "model": model_size,
            "busy": busy,
            "message": f"Local speech model '{model_size}' ready to load on first dictation.",
        }

    def ensure_loaded(self) -> Any:
        """Lazily load WhisperModel on first dictation request."""
        if not self._effective_enabled:
            raise STTUnavailableError("Local speech-to-text is disabled in configuration.")

        with self._state_lock:
            if self._model is not None and self._status == "ready":
                return self._model

        with self._load_lock:
            with self._state_lock:
                if self._model is not None and self._status == "ready":
                    return self._model
                self._status = "loading"
                self._error_message = None

            model_size = self._effective_model_size
            models_dir = self._effective_models_dir

            try:
                models_dir.mkdir(parents=True, exist_ok=True)
                loaded_model = self._model_factory(model_size, models_dir)
            except Exception as exc:
                msg = (
                    f"Local speech model '{model_size}' is not cached yet. "
                    f"Connect once to download it into {models_dir}."
                )
                with self._state_lock:
                    self._model = None
                    self._status = "unavailable"
                    self._error_message = msg
                raise STTUnavailableError(msg) from exc

            with self._state_lock:
                self._model = loaded_model
                self._status = "ready"
                self._error_message = None
            return loaded_model

    def transcribe_pcm16(self, pcm_bytes: bytes, sample_rate: int = DEFAULT_SAMPLE_RATE) -> str:
        """Transcribe little-endian int16 mono PCM bytes without logging raw audio or text."""
        usable = len(pcm_bytes) - (len(pcm_bytes) % 2)
        if usable <= 0:
            return ""
        if sample_rate <= 0:
            raise ValueError("sample_rate must be positive")

        model = self.ensure_loaded()
        audio = np.frombuffer(memoryview(pcm_bytes)[:usable], dtype="<i2").astype(np.float32) / 32768.0
        if audio.size == 0:
            return ""

        if sample_rate != DEFAULT_SAMPLE_RATE:
            target_len = max(1, int(round(audio.size * (DEFAULT_SAMPLE_RATE / sample_rate))))
            src_idx = np.linspace(0, audio.size - 1, num=audio.size, dtype=np.float32)
            dst_idx = np.linspace(0, audio.size - 1, num=target_len, dtype=np.float32)
            audio = np.interp(dst_idx, src_idx, audio).astype(np.float32)

        segments, _info = model.transcribe(
            audio,
            language="en",
            beam_size=1,
            vad_filter=False,
        )
        parts: list[str] = []
        for segment in segments:
            text = str(getattr(segment, "text", "")).strip()
            if text:
                parts.append(text)
        return " ".join(parts).strip()

    def reset(self) -> None:
        """Clear cached model state (intended for tests)."""
        with self._load_lock:
            with self._state_lock:
                self._model = None
                self._status = "unloaded"
                self._error_message = None


stt_service = LocalWhisperSTTService()
