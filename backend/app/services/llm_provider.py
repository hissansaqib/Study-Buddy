import asyncio
import json
import logging
import socket
import threading
import urllib.error
import urllib.request
from collections.abc import AsyncIterator, Iterator, Sequence
from dataclasses import dataclass, replace
from typing import Any, Callable, Literal, Protocol

from app.config import settings

logger = logging.getLogger(__name__)


class LLMProviderError(RuntimeError):
    """Base sanitized error for local LLM provider failures."""


class LLMConnectionError(LLMProviderError):
    """Raised when the local LLM runtime cannot be reached."""


class LLMTimeoutError(LLMProviderError):
    """Raised when the local LLM runtime times out."""


class LLMModelUnavailableError(LLMProviderError):
    """Raised when the requested local model is not available."""


class LLMMalformedResponseError(LLMProviderError):
    """Raised when the local LLM runtime returns invalid or incomplete JSON."""


class LLMCancelledError(LLMProviderError):
    """Raised when a local LLM request is cancelled by the caller."""


MIN_TIMEOUT_SECONDS = 1.0
MAX_TIMEOUT_SECONDS = 120.0
MAX_GENERATION_RETRIES = 0


@dataclass(frozen=True)
class LLMRequest:
    prompt: str
    system_prompt: str | None = None
    temperature: float | None = None
    max_tokens: int | None = None
    model: str | None = None
    cancel_check: Callable[[], bool] | None = None
    response_format: Literal["json"] | dict[str, Any] | None = None
    timeout_seconds: float | None = None


@dataclass(frozen=True)
class LLMChatMessage:
    role: Literal["system", "user", "assistant"]
    content: str


@dataclass(frozen=True)
class LLMChatRequest:
    messages: Sequence[LLMChatMessage]
    model: str | None = None
    timeout_seconds: float | None = None
    num_ctx: int | None = None
    temperature: float = 0.4
    max_tokens: int | None = None
    repeat_penalty: float | None = None
    stop: Sequence[str] | None = None
    cancel_check: Callable[[], bool] | None = None
    register_abort: Callable[[Callable[[], None]], None] | None = None
    on_done_reason: Callable[[str], None] | None = None
    response_format: Literal["json"] | dict[str, Any] | None = None


@dataclass
class StreamMetadata:
    done_reason: str | None = None


_BRIEF_CUES = (
    "briefly",
    "short answer",
    "in 1 sentence",
    "in 2 sentences",
    "one line",
    "tldr",
    "tl;dr",
    "quick summary",
)

_DEEP_CUES = (
    "in detail",
    "step by step",
    "full code",
    "complete code",
    "complete program",
    "explain thoroughly",
    "deep dive",
    "comprehensive",
)


def resolve_chat_max_output_tokens(
    explanation_style: str | None,
    user_message: str,
    configured_default: int,
    is_continuation: bool = False,
) -> int:
    """Resolve an adaptive num_predict token budget from Explanation Style and prompt cues."""
    style = (explanation_style or "balanced").strip().lower()
    if style == "concise":
        base = 768
    elif style == "detailed":
        base = max(2560, configured_default)
    else:
        base = max(1536, configured_default)

    upper_ceiling = min(4096, max(3072, configured_default))
    lowered = (user_message or "").lower()

    if not is_continuation and any(cue in lowered for cue in _BRIEF_CUES):
        return max(128, min(base, 640))

    if is_continuation or any(cue in lowered for cue in _DEEP_CUES):
        return min(upper_ceiling, base + 768)

    return min(upper_ceiling, base)


@dataclass(frozen=True)
class LLMResponse:
    text: str
    model: str
    provider: str
    finish_status: str
    duration_ms: int | None = None
    eval_count: int | None = None


@dataclass(frozen=True)
class LLMAvailabilityStatus:
    status_code: str  # "ready" | "model_missing" | "runtime_unavailable" | "status_error"
    runtime_available: bool
    model_available: bool
    message: str


def _normalize_model_name(name: str) -> str:
    return name if ":" in name else f"{name}:latest"


class LLMProvider(Protocol):
    def generate(self, request: LLMRequest) -> LLMResponse: ...
    def chat(self, request: LLMChatRequest) -> LLMResponse: ...
    def chat_stream(self, request: LLMChatRequest) -> Iterator[str]: ...
    def is_available(self) -> bool: ...
    def check_status(self) -> LLMAvailabilityStatus: ...


class OllamaProvider:
    """Backend-owned adapter for the local Ollama HTTP runtime (no cloud fallback)."""

    provider_name = "ollama"

    def __init__(
        self,
        *,
        base_url: str | None = None,
        default_model: str | None = None,
        timeout_seconds: float | None = None,
        default_num_ctx: int | None = None,
        urlopen_fn: Callable[..., object] = urllib.request.urlopen,
    ) -> None:
        self.base_url = (base_url or settings.ollama_base_url).rstrip("/")
        self.default_model = default_model or settings.ollama_model
        raw_timeout = timeout_seconds if timeout_seconds is not None else settings.ollama_timeout_seconds
        if not (MIN_TIMEOUT_SECONDS <= raw_timeout <= MAX_TIMEOUT_SECONDS):
            raise ValueError(
                f"timeout_seconds must be between {MIN_TIMEOUT_SECONDS} and {MAX_TIMEOUT_SECONDS}"
            )
        self.timeout_seconds = raw_timeout
        self.default_num_ctx = default_num_ctx if default_num_ctx is not None else settings.ollama_num_ctx
        self._urlopen = urlopen_fn

    def is_available(self) -> bool:
        return self.check_status().runtime_available

    def check_status(self) -> LLMAvailabilityStatus:
        req = urllib.request.Request(f"{self.base_url}/api/tags", method="GET")
        try:
            with self._urlopen(req, timeout=min(self.timeout_seconds, 5.0)) as resp:
                raw_bytes = resp.read()
        except Exception:
            return LLMAvailabilityStatus(
                status_code="runtime_unavailable",
                runtime_available=False,
                model_available=False,
                message="Local AI runtime is unreachable.",
            )

        try:
            data = json.loads(raw_bytes.decode("utf-8"))
            models = data.get("models")
            if not isinstance(data, dict) or not isinstance(models, list):
                raise ValueError("Invalid tags payload")
            installed = {
                _normalize_model_name(str(m["name"]))
                for m in models
                if isinstance(m, dict) and isinstance(m.get("name"), str)
            }
        except Exception:
            return LLMAvailabilityStatus(
                status_code="status_error",
                runtime_available=True,
                model_available=False,
                message="Local AI runtime returned an unexpected status response.",
            )

        target = _normalize_model_name(self.default_model)
        if target in installed:
            return LLMAvailabilityStatus(
                status_code="ready",
                runtime_available=True,
                model_available=True,
                message="Local AI runtime and configured model are available.",
            )
        return LLMAvailabilityStatus(
            status_code="model_missing",
            runtime_available=True,
            model_available=False,
            message="Local AI runtime is reachable, but the configured model is not installed.",
        )

    def generate(self, request: LLMRequest) -> LLMResponse:
        if request.cancel_check is not None and request.cancel_check():
            raise LLMCancelledError("Local AI request was cancelled.")

        timeout = request.timeout_seconds if request.timeout_seconds is not None else self.timeout_seconds
        if not (MIN_TIMEOUT_SECONDS <= timeout <= MAX_TIMEOUT_SECONDS):
            raise ValueError(
                f"timeout_seconds must be between {MIN_TIMEOUT_SECONDS} and {MAX_TIMEOUT_SECONDS}"
            )

        model = request.model or self.default_model
        payload: dict[str, object] = {
            "model": model,
            "prompt": request.prompt,
            "stream": False,
        }
        if request.system_prompt is not None:
            payload["system"] = request.system_prompt
        if request.response_format == "json" or isinstance(request.response_format, dict):
            payload["format"] = request.response_format
        options: dict[str, object] = {}
        if request.temperature is not None:
            options["temperature"] = request.temperature
        if request.max_tokens is not None:
            options["num_predict"] = request.max_tokens
        if options:
            payload["options"] = options

        req = urllib.request.Request(
            f"{self.base_url}/api/generate",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with self._urlopen(req, timeout=timeout) as resp:
                raw_bytes = resp.read()
        except urllib.error.HTTPError as exc:
            logger.warning("Ollama HTTP error status=%s model=%s", exc.code, model)
            if exc.code == 404:
                raise LLMModelUnavailableError(f"Requested local model '{model}' is unavailable.") from exc
            raise LLMConnectionError(f"Local LLM runtime returned HTTP {exc.code}.") from exc
        except (TimeoutError, socket.timeout) as exc:
            logger.warning("Ollama request timed out model=%s", model)
            raise LLMTimeoutError("Local LLM runtime request timed out.") from exc
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, (TimeoutError, socket.timeout)):
                logger.warning("Ollama request timed out model=%s", model)
                raise LLMTimeoutError("Local LLM runtime request timed out.") from exc
            logger.warning("Ollama connection failed model=%s", model)
            raise LLMConnectionError("Local LLM runtime is unreachable.") from exc

        if request.cancel_check is not None and request.cancel_check():
            raise LLMCancelledError("Local AI request was cancelled.")

        try:
            data = json.loads(raw_bytes.decode("utf-8"))
        except Exception as exc:
            raise LLMMalformedResponseError("Local LLM runtime returned invalid JSON.") from exc

        if not isinstance(data, dict) or not isinstance(data.get("response"), str):
            raise LLMMalformedResponseError("Local LLM runtime response is missing 'response' text.")

        total_ns = data.get("total_duration")
        duration_ms = int(total_ns // 1_000_000) if isinstance(total_ns, int) else None
        eval_count = data.get("eval_count") if isinstance(data.get("eval_count"), int) else None
        done_reason = data.get("done_reason")
        finish_status = str(done_reason) if isinstance(done_reason, str) else ("stop" if data.get("done") else "unknown")

        return LLMResponse(
            text=data["response"],
            model=str(data.get("model") or model),
            provider=self.provider_name,
            finish_status=finish_status,
            duration_ms=duration_ms,
            eval_count=eval_count,
        )

    def _build_chat_request(
        self, request: LLMChatRequest, *, stream: bool
    ) -> tuple[urllib.request.Request, str, float]:
        if request.cancel_check is not None and request.cancel_check():
            raise LLMCancelledError("Local AI request was cancelled.")
        if not request.messages:
            raise ValueError("LLMChatRequest.messages must not be empty.")

        timeout = request.timeout_seconds if request.timeout_seconds is not None else self.timeout_seconds
        if not (MIN_TIMEOUT_SECONDS <= timeout <= MAX_TIMEOUT_SECONDS):
            raise ValueError(
                f"timeout_seconds must be between {MIN_TIMEOUT_SECONDS} and {MAX_TIMEOUT_SECONDS}"
            )

        model = request.model or self.default_model
        num_ctx = request.num_ctx if request.num_ctx is not None else self.default_num_ctx
        options: dict[str, object] = {
            "num_ctx": num_ctx,
            "temperature": request.temperature,
        }
        if stream:
            effective_max_tokens = (
                request.max_tokens if request.max_tokens is not None else settings.ai_max_output_tokens
            )
            options["num_predict"] = effective_max_tokens
            options["repeat_penalty"] = (
                request.repeat_penalty if request.repeat_penalty is not None else 1.1
            )
            effective_timeout = (
                request.timeout_seconds
                if request.timeout_seconds is not None
                else min(timeout, settings.ollama_stream_read_timeout_seconds)
            )
        else:
            if request.max_tokens is not None:
                options["num_predict"] = request.max_tokens
            if request.repeat_penalty is not None:
                options["repeat_penalty"] = request.repeat_penalty
            effective_timeout = timeout

        if request.stop:
            options["stop"] = list(request.stop)

        payload: dict[str, object] = {
            "model": model,
            "messages": [{"role": m.role, "content": m.content} for m in request.messages],
            "stream": stream,
            "options": options,
        }
        if request.response_format == "json" or isinstance(request.response_format, dict):
            payload["format"] = request.response_format
        req = urllib.request.Request(
            f"{self.base_url}/api/chat",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        return req, model, effective_timeout

    def _map_http_error(self, exc: Exception, model: str) -> LLMProviderError:
        if isinstance(exc, urllib.error.HTTPError):
            logger.warning("Ollama HTTP error status=%s model=%s", exc.code, model)
            if exc.code == 404:
                return LLMModelUnavailableError(f"Requested local model '{model}' is unavailable.")
            return LLMConnectionError(f"Local LLM runtime returned HTTP {exc.code}.")
        if isinstance(exc, (TimeoutError, socket.timeout)):
            logger.warning("Ollama request timed out model=%s", model)
            return LLMTimeoutError("Local LLM runtime request timed out.")
        if isinstance(exc, urllib.error.URLError):
            if isinstance(exc.reason, (TimeoutError, socket.timeout)):
                logger.warning("Ollama request timed out model=%s", model)
                return LLMTimeoutError("Local LLM runtime request timed out.")
            logger.warning("Ollama connection failed model=%s", model)
            return LLMConnectionError("Local LLM runtime is unreachable.")
        return LLMConnectionError("Local LLM runtime request failed.")

    def chat(self, request: LLMChatRequest) -> LLMResponse:
        req, model, timeout = self._build_chat_request(request, stream=False)
        try:
            with self._urlopen(req, timeout=timeout) as resp:
                raw_bytes = resp.read()
        except (urllib.error.HTTPError, TimeoutError, socket.timeout, urllib.error.URLError) as exc:
            raise self._map_http_error(exc, model) from exc

        if request.cancel_check is not None and request.cancel_check():
            raise LLMCancelledError("Local AI request was cancelled.")

        try:
            data = json.loads(raw_bytes.decode("utf-8"))
        except Exception as exc:
            raise LLMMalformedResponseError("Local LLM runtime returned invalid JSON.") from exc

        msg = data.get("message") if isinstance(data, dict) else None
        if not isinstance(msg, dict) or not isinstance(msg.get("content"), str):
            raise LLMMalformedResponseError("Local LLM runtime response is missing 'message.content' text.")

        total_ns = data.get("total_duration")
        duration_ms = int(total_ns // 1_000_000) if isinstance(total_ns, int) else None
        eval_count = data.get("eval_count") if isinstance(data.get("eval_count"), int) else None
        done_reason = data.get("done_reason")
        finish_status = str(done_reason) if isinstance(done_reason, str) else ("stop" if data.get("done") else "unknown")

        return LLMResponse(
            text=msg["content"],
            model=str(data.get("model") or model),
            provider=self.provider_name,
            finish_status=finish_status,
            duration_ms=duration_ms,
            eval_count=eval_count,
        )

    def chat_stream(self, request: LLMChatRequest) -> Iterator[str]:
        req, model, timeout = self._build_chat_request(request, stream=True)
        close_fn: Callable[[], None] | None = None
        try:
            with self._urlopen(req, timeout=timeout) as resp:
                candidate_close = getattr(resp, "close", None)
                if callable(candidate_close):
                    close_fn = candidate_close
                    if request.register_abort is not None:
                        request.register_abort(close_fn)
                try:
                    for raw_line in resp:
                        if request.cancel_check is not None and request.cancel_check():
                            raise LLMCancelledError("Local AI request was cancelled.")
                        line = (
                            raw_line.decode("utf-8").strip()
                            if isinstance(raw_line, (bytes, bytearray))
                            else str(raw_line).strip()
                        )
                        if not line:
                            continue
                        try:
                            chunk = json.loads(line)
                        except Exception as exc:
                            raise LLMMalformedResponseError("Local LLM stream returned invalid JSON.") from exc
                        if not isinstance(chunk, dict):
                            raise LLMMalformedResponseError("Local LLM stream chunk must be a JSON object.")
                        msg = chunk.get("message")
                        if isinstance(msg, dict) and isinstance(msg.get("content"), str) and msg["content"]:
                            yield msg["content"]
                        if chunk.get("done") is True:
                            raw_reason = chunk.get("done_reason")
                            reason = (
                                raw_reason.strip().lower()
                                if isinstance(raw_reason, str) and raw_reason.strip()
                                else "stop"
                            )
                            if request.on_done_reason is not None:
                                request.on_done_reason(reason)
                            break
                finally:
                    if close_fn is not None:
                        try:
                            close_fn()
                        except Exception:
                            pass
        except (urllib.error.HTTPError, TimeoutError, socket.timeout, urllib.error.URLError, OSError, ValueError) as exc:
            if request.cancel_check is not None and request.cancel_check():
                raise LLMCancelledError("Local AI request was cancelled.") from exc
            if isinstance(exc, (urllib.error.HTTPError, TimeoutError, socket.timeout, urllib.error.URLError)):
                raise self._map_http_error(exc, model) from exc
            raise LLMConnectionError("Local LLM runtime stream closed unexpectedly.") from exc


class StreamOutputGuard:
    """Lightweight repetition and runaway-output guardrail for streamed AI responses."""

    def __init__(
        self,
        *,
        max_chars: int | None = None,
        max_consecutive_blank_lines: int = 8,
        max_repeated_lines: int = 6,
    ) -> None:
        self.max_chars = (
            max_chars if max_chars is not None else max(12_000, settings.ai_max_output_tokens * 6)
        )
        self.max_consecutive_blank_lines = max_consecutive_blank_lines
        self.max_repeated_lines = max_repeated_lines
        self._total_chars = 0
        self._line_buf = ""
        self._tail_buf = ""
        self._blank_lines = 0
        self._last_nonempty_line = ""
        self._repeated_line_count = 0

    def feed(self, token: str) -> tuple[str, bool]:
        if not token:
            return "", False

        remaining = self.max_chars - self._total_chars
        if remaining <= 0:
            return "", True

        emit = token[:remaining]
        truncated = len(emit) < len(token)
        self._total_chars += len(emit)

        self._tail_buf = (self._tail_buf + emit)[-900:]
        self._line_buf += emit
        while "\n" in self._line_buf:
            completed_line, self._line_buf = self._line_buf.split("\n", 1)
            stripped = completed_line.strip()
            if not stripped:
                self._blank_lines += 1
                if self._blank_lines >= self.max_consecutive_blank_lines:
                    return emit, True
            else:
                self._blank_lines = 0
                if stripped == self._last_nonempty_line:
                    self._repeated_line_count += 1
                    if self._repeated_line_count >= self.max_repeated_lines:
                        return emit, True
                else:
                    self._last_nonempty_line = stripped
                    self._repeated_line_count = 1

        # Detect degenerate repeated multi-char blocks (>=40 chars repeated 3x at the tail)
        tail_len = len(self._tail_buf)
        if tail_len >= 120:
            max_block = min(240, tail_len // 3)
            for size in range(40, max_block + 1):
                block = self._tail_buf[-size:]
                if block.strip() and self._tail_buf.endswith(block * 3):
                    return emit, True

        return emit, truncated or (self._total_chars >= self.max_chars)


async def iter_chat_stream_with_disconnect(
    provider: LLMProvider,
    request: LLMChatRequest,
    http_request: Any | None = None,
    *,
    poll_interval: float = 0.25,
    meta: StreamMetadata | None = None,
) -> AsyncIterator[str]:
    """Bridge synchronous provider.chat_stream() into async SSE with disconnect abort."""
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[tuple[str, Any]] = asyncio.Queue()
    cancel_event = threading.Event()
    abort_lock = threading.Lock()
    abort_callbacks: list[Callable[[], None]] = []

    orig_cancel = request.cancel_check
    orig_register = request.register_abort
    orig_done_reason = request.on_done_reason

    def _is_cancelled() -> bool:
        return cancel_event.is_set() or (orig_cancel() if orig_cancel is not None else False)

    def _register_abort(fn: Callable[[], None]) -> None:
        with abort_lock:
            abort_callbacks.append(fn)
            already_cancelled = cancel_event.is_set()
        if orig_register is not None:
            orig_register(fn)
        if already_cancelled:
            try:
                fn()
            except Exception:
                pass

    def _on_done_reason(reason: str) -> None:
        if meta is not None:
            meta.done_reason = reason
        if orig_done_reason is not None:
            orig_done_reason(reason)

    def _trigger_abort() -> None:
        cancel_event.set()
        with abort_lock:
            callbacks = list(abort_callbacks)
        for fn in callbacks:
            try:
                fn()
            except Exception:
                pass

    bridged_request = replace(
        request,
        cancel_check=_is_cancelled,
        register_abort=_register_abort,
        on_done_reason=_on_done_reason,
    )

    def _worker() -> None:
        stream_iter: Iterator[str] | None = None
        try:
            stream_iter = provider.chat_stream(bridged_request)
            for tok in stream_iter:
                if cancel_event.is_set():
                    break
                loop.call_soon_threadsafe(queue.put_nowait, ("token", tok))
            if not cancel_event.is_set():
                loop.call_soon_threadsafe(queue.put_nowait, ("done", None))
        except BaseException as exc:
            if not cancel_event.is_set():
                loop.call_soon_threadsafe(queue.put_nowait, ("error", exc))
        finally:
            close_iter = getattr(stream_iter, "close", None)
            if callable(close_iter):
                try:
                    close_iter()
                except Exception:
                    pass

    thread = threading.Thread(target=_worker, name="ollama-chat-stream", daemon=True)
    thread.start()

    try:
        while True:
            if http_request is not None and await http_request.is_disconnected():
                _trigger_abort()
                return
            try:
                kind, payload = await asyncio.wait_for(queue.get(), timeout=poll_interval)
            except asyncio.TimeoutError:
                continue

            if kind == "token":
                if http_request is not None and await http_request.is_disconnected():
                    _trigger_abort()
                    return
                yield str(payload)
            elif kind == "done":
                if meta is not None and meta.done_reason is None:
                    meta.done_reason = "stop"
                return
            elif kind == "error":
                raise payload
    finally:
        _trigger_abort()
