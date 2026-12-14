import json
import logging
import socket
import urllib.error
import urllib.request
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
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
    cancel_check: Callable[[], bool] | None = None
    response_format: Literal["json"] | dict[str, Any] | None = None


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
        payload: dict[str, object] = {
            "model": model,
            "messages": [{"role": m.role, "content": m.content} for m in request.messages],
            "stream": stream,
            "options": {
                "num_ctx": num_ctx,
                "temperature": request.temperature,
            },
        }
        if request.response_format == "json" or isinstance(request.response_format, dict):
            payload["format"] = request.response_format
        req = urllib.request.Request(
            f"{self.base_url}/api/chat",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        return req, model, timeout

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
        try:
            with self._urlopen(req, timeout=timeout) as resp:
                for raw_line in resp:
                    if request.cancel_check is not None and request.cancel_check():
                        raise LLMCancelledError("Local AI request was cancelled.")
                    line = raw_line.decode("utf-8").strip() if isinstance(raw_line, (bytes, bytearray)) else str(raw_line).strip()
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
                        break
        except (urllib.error.HTTPError, TimeoutError, socket.timeout, urllib.error.URLError) as exc:
            raise self._map_http_error(exc, model) from exc
