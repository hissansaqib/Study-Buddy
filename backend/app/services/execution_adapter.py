from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time
from typing import Literal, Protocol

MAX_CODE_BYTES = 32_768
MAX_STDIN_BYTES = 4_096
MAX_OUTPUT_CHARS = 65_536
COMPILE_TIMEOUT_SECONDS = 10.0
RUN_TIMEOUT_SECONDS = 5.0
CONTAINER_MEMORY = "256m"
CONTAINER_CPUS = "1.0"
CONTAINER_PIDS_LIMIT = "64"

CPP_IMAGE = "gcc:14"
PYTHON_IMAGE = "python:3.12-slim"

ExecutionStatus = Literal[
    "passed",
    "compile_error",
    "runtime_error",
    "timeout",
    "sandbox_unavailable",
]


class ExecutionValidationError(ValueError):
    """Raised when execution input violates language or size bounds."""


@dataclass(frozen=True)
class ExecutionRequest:
    language_slug: str
    code: str
    stdin: str = ""


@dataclass(frozen=True)
class ExecutionResult:
    status: ExecutionStatus
    stdout: str
    stderr: str
    exit_code: int | None
    duration_ms: int
    error_message: str | None = None


@dataclass(frozen=True)
class SandboxStatus:
    available: bool
    runtime: str | None
    reason: str
    supported_languages: tuple[str, ...]
    limits: dict[str, object]


class ExecutionAdapter(Protocol):
    def check_status(self) -> SandboxStatus:
        ...

    def execute(self, req: ExecutionRequest) -> ExecutionResult:
        ...


def validate_execution_request(req: ExecutionRequest) -> None:
    if req.language_slug not in ("python", "cpp"):
        raise ExecutionValidationError(f"Unsupported language: {req.language_slug}")
    if not req.code or not req.code.strip():
        raise ExecutionValidationError("Source code must not be empty.")
    if len(req.code.encode("utf-8")) > MAX_CODE_BYTES:
        raise ExecutionValidationError(f"Source code exceeds {MAX_CODE_BYTES} bytes limit.")
    if len(req.stdin.encode("utf-8")) > MAX_STDIN_BYTES:
        raise ExecutionValidationError(f"Standard input exceeds {MAX_STDIN_BYTES} bytes limit.")


def _truncate_output(text: str | bytes | None) -> str:
    if text is None:
        return ""
    if isinstance(text, bytes):
        text = text.decode("utf-8", errors="replace")
    return text[:MAX_OUTPUT_CHARS]


class ContainerExecutionAdapter:
    """Out-of-process container execution adapter (Podman preferred, Docker alternative)."""

    def __init__(self, *, runtime_override: str | None = None) -> None:
        self._runtime_override = runtime_override

    def _detect_runtime(self) -> str | None:
        if self._runtime_override is not None:
            return self._runtime_override or None
        for candidate in ("podman", "docker"):
            if shutil.which(candidate):
                return candidate
        return None

    def check_status(self) -> SandboxStatus:
        runtime = self._detect_runtime()
        limits = {
            "max_code_bytes": MAX_CODE_BYTES,
            "max_stdin_bytes": MAX_STDIN_BYTES,
            "compile_timeout_seconds": COMPILE_TIMEOUT_SECONDS,
            "run_timeout_seconds": RUN_TIMEOUT_SECONDS,
            "memory": CONTAINER_MEMORY,
            "cpus": CONTAINER_CPUS,
            "pids_limit": int(CONTAINER_PIDS_LIMIT),
            "network": "none",
        }
        if runtime is None:
            return SandboxStatus(
                available=False,
                runtime=None,
                reason="No hardened container runtime (podman/docker) is installed on this host.",
                supported_languages=("python", "cpp"),
                limits=limits,
            )
        return SandboxStatus(
            available=True,
            runtime=runtime,
            reason=f"Container runtime '{runtime}' detected.",
            supported_languages=("python", "cpp"),
            limits=limits,
        )

    def _base_container_cmd(self, runtime: str, workspace_dir: Path, image: str) -> list[str]:
        return [
            runtime,
            "run",
            "--rm",
            "-i",
            "--network=none",
            "--read-only",
            "--cap-drop=ALL",
            f"--memory={CONTAINER_MEMORY}",
            f"--cpus={CONTAINER_CPUS}",
            f"--pids-limit={CONTAINER_PIDS_LIMIT}",
            "--user=65534:65534",
            "--tmpfs",
            "/tmp:rw,exec,nosuid,size=64m",
            "-v",
            f"{workspace_dir.resolve()}:/workspace:ro",
            image,
        ]

    def execute(self, req: ExecutionRequest) -> ExecutionResult:
        validate_execution_request(req)
        runtime = self._detect_runtime()
        if runtime is None:
            return ExecutionResult(
                status="sandbox_unavailable",
                stdout="",
                stderr="",
                exit_code=None,
                duration_ms=0,
                error_message="Execution sandbox is unavailable (WSL2/Podman/Docker not installed).",
            )

        start = time.monotonic()
        with tempfile.TemporaryDirectory(prefix="sb_exec_") as tmp_dir:
            workspace = Path(tmp_dir)
            if req.language_slug == "python":
                (workspace / "main.py").write_text(req.code, encoding="utf-8")
                cmd = self._base_container_cmd(runtime, workspace, PYTHON_IMAGE) + [
                    "python3",
                    "-I",
                    "/workspace/main.py",
                ]
                return self._run_subprocess(cmd, req.stdin, RUN_TIMEOUT_SECONDS, start, stage="run")

            # C++20: compile then run in single ephemeral container invocation
            (workspace / "main.cpp").write_text(req.code, encoding="utf-8")
            compile_cmd = self._base_container_cmd(runtime, workspace, CPP_IMAGE) + [
                "sh",
                "-c",
                "g++ -std=c++20 -O2 /workspace/main.cpp -o /tmp/main",
            ]
            compile_res = self._run_subprocess(
                compile_cmd,
                "",
                COMPILE_TIMEOUT_SECONDS,
                start,
                stage="compile",
            )
            if compile_res.status != "passed":
                return compile_res

            # Note: In production container execution with a persistent volume/single-container
            # session, /tmp/main would live inside that container; here we run a combined command
            # for statelessness while keeping compile and run bounded.
            run_cmd = self._base_container_cmd(runtime, workspace, CPP_IMAGE) + [
                "sh",
                "-c",
                "g++ -std=c++20 -O2 /workspace/main.cpp -o /tmp/main && /tmp/main",
            ]
            return self._run_subprocess(run_cmd, req.stdin, RUN_TIMEOUT_SECONDS, start, stage="run")

    def _read_bounded_stream(self, stream, bucket: list[str]) -> None:
        if stream is None:
            return
        chunks: list[bytes] = []
        total = 0
        limit = MAX_OUTPUT_CHARS
        try:
            while True:
                chunk = stream.read(4096)
                if not chunk:
                    break
                if total < limit:
                    keep = chunk[: limit - total]
                    chunks.append(keep)
                    total += len(keep)
        finally:
            try:
                stream.close()
            except Exception:
                pass
        bucket.append(b"".join(chunks).decode("utf-8", errors="replace"))

    def _run_subprocess(
        self,
        cmd: list[str],
        stdin_data: str,
        timeout_seconds: float,
        start_time: float,
        *,
        stage: Literal["compile", "run"],
    ) -> ExecutionResult:
        try:
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                shell=False,
            )
        except OSError as exc:
            elapsed = int((time.monotonic() - start_time) * 1000)
            return ExecutionResult(
                status="sandbox_unavailable",
                stdout="",
                stderr="",
                exit_code=None,
                duration_ms=elapsed,
                error_message=f"Sandbox invocation failed: {type(exc).__name__}",
            )

        out_bucket: list[str] = []
        err_bucket: list[str] = []
        t_out = threading.Thread(target=self._read_bounded_stream, args=(proc.stdout, out_bucket), daemon=True)
        t_err = threading.Thread(target=self._read_bounded_stream, args=(proc.stderr, err_bucket), daemon=True)
        t_out.start()
        t_err.start()

        try:
            if proc.stdin is not None:
                try:
                    proc.stdin.write(stdin_data.encode("utf-8"))
                    proc.stdin.close()
                except BrokenPipeError:
                    pass
            returncode = proc.wait(timeout=timeout_seconds)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            t_out.join(timeout=1.0)
            t_err.join(timeout=1.0)
            elapsed = int((time.monotonic() - start_time) * 1000)
            return ExecutionResult(
                status="timeout",
                stdout=out_bucket[0] if out_bucket else "",
                stderr=err_bucket[0] if err_bucket else "",
                exit_code=None,
                duration_ms=elapsed,
                error_message=f"Execution timed out during {stage} ({timeout_seconds:.1f}s limit).",
            )

        t_out.join(timeout=1.0)
        t_err.join(timeout=1.0)
        elapsed = int((time.monotonic() - start_time) * 1000)
        stdout = out_bucket[0] if out_bucket else ""
        stderr = err_bucket[0] if err_bucket else ""
        if returncode == 0:
            return ExecutionResult(
                status="passed",
                stdout=stdout,
                stderr=stderr,
                exit_code=0,
                duration_ms=elapsed,
            )
        return ExecutionResult(
            status="compile_error" if stage == "compile" else "runtime_error",
            stdout=stdout,
            stderr=stderr,
            exit_code=returncode,
            duration_ms=elapsed,
            error_message=f"{'Compilation' if stage == 'compile' else 'Runtime'} failed with exit code {returncode}.",
        )
