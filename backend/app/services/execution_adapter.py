from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from typing import Literal, Protocol

from app.config import settings

MAX_CODE_BYTES = 32_768
MAX_STDIN_BYTES = 4_096
MAX_OUTPUT_CHARS = 65_536
COMPILE_TIMEOUT_SECONDS = 10.0
RUN_TIMEOUT_SECONDS = 5.0
JAVA_COMPILE_TIMEOUT_SECONDS = 15.0
JAVA_RUN_TIMEOUT_SECONDS = 6.0
CONTAINER_MEMORY = "256m"
JAVA_CONTAINER_MEMORY = "384m"
CONTAINER_CPUS = "1.0"
CONTAINER_PIDS_LIMIT = "64"
JAVA_CONTAINER_PIDS_LIMIT = "128"
NON_ROOT_USER = "65534:65534"
CONTAINER_LABEL = "study_buddy.exec=true"
RUNTIME_PROBE_TIMEOUT_SECONDS = 5.0
WINDOWS_PODMAN_FALLBACK = Path(r"C:\Program Files\RedHat\Podman\podman.exe")

SUPPORTED_EXECUTION_LANGUAGES: tuple[str, ...] = ("python", "cpp", "java")

# Module-level sequential execution gate (1 container execution at a time on 15.70 GiB host).
_EXECUTION_SEMAPHORE = threading.Semaphore(1)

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
    status_reason: str = "ready"
    missing_languages: tuple[str, ...] = ()


class ExecutionAdapter(Protocol):
    def check_status(self) -> SandboxStatus:
        ...

    def execute(self, req: ExecutionRequest) -> ExecutionResult:
        ...


def validate_execution_request(req: ExecutionRequest) -> None:
    if req.language_slug not in SUPPORTED_EXECUTION_LANGUAGES:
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

    def __init__(
        self,
        *,
        runtime_override: str | None = None,
        semaphore: threading.Semaphore | None = None,
    ) -> None:
        self._runtime_override = runtime_override
        self._semaphore = semaphore or _EXECUTION_SEMAPHORE

    def _detect_runtime(self) -> str | None:
        if self._runtime_override is not None:
            return self._runtime_override or None
        if settings.sandbox_runtime:
            return settings.sandbox_runtime
        podman_path = shutil.which("podman")
        if podman_path:
            return podman_path
        if WINDOWS_PODMAN_FALLBACK.exists():
            return str(WINDOWS_PODMAN_FALLBACK)
        docker_path = shutil.which("docker")
        if docker_path:
            return docker_path
        return None

    def _image_for_language(self, language_slug: str) -> str:
        if language_slug == "python":
            return settings.sandbox_python_image
        if language_slug == "cpp":
            return settings.sandbox_cpp_image
        if language_slug == "java":
            return settings.sandbox_java_image
        raise ExecutionValidationError(f"Unsupported language: {language_slug}")

    def _limits_summary(self) -> dict[str, object]:
        return {
            "max_code_bytes": MAX_CODE_BYTES,
            "max_stdin_bytes": MAX_STDIN_BYTES,
            "compile_timeout_seconds": COMPILE_TIMEOUT_SECONDS,
            "run_timeout_seconds": RUN_TIMEOUT_SECONDS,
            "java_compile_timeout_seconds": JAVA_COMPILE_TIMEOUT_SECONDS,
            "java_run_timeout_seconds": JAVA_RUN_TIMEOUT_SECONDS,
            "memory": CONTAINER_MEMORY,
            "java_memory": JAVA_CONTAINER_MEMORY,
            "cpus": CONTAINER_CPUS,
            "pids_limit": int(CONTAINER_PIDS_LIMIT),
            "java_pids_limit": int(JAVA_CONTAINER_PIDS_LIMIT),
            "network": "none",
            "read_only": True,
            "non_root_user": NON_ROOT_USER,
        }

    def _probe_runtime_ready(self, runtime: str) -> tuple[bool, str]:
        try:
            proc = subprocess.run(
                [runtime, "info", "--format", "{{.Host.OCIRuntime.Name}}"],
                capture_output=True,
                text=True,
                timeout=RUNTIME_PROBE_TIMEOUT_SECONDS,
                shell=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return (
                False,
                f"Podman VM is unreachable ({type(exc).__name__}). Run 'podman machine start' (or use start_study_buddy.ps1) to enable code execution.",
            )
        if proc.returncode != 0:
            return (
                False,
                "Podman VM is stopped. Run 'podman machine start' (or use start_study_buddy.ps1) to enable code execution.",
            )
        return True, "ok"

    def _probe_image_exists(self, runtime: str, image: str) -> bool:
        try:
            proc = subprocess.run(
                [runtime, "image", "exists", image],
                capture_output=True,
                text=True,
                timeout=RUNTIME_PROBE_TIMEOUT_SECONDS,
                shell=False,
            )
            return proc.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False

    def check_status(self) -> SandboxStatus:
        runtime = self._detect_runtime()
        limits = self._limits_summary()
        if runtime is None:
            return SandboxStatus(
                available=False,
                runtime=None,
                reason="Podman CLI not found on PATH.",
                supported_languages=(),
                limits=limits,
                status_reason="cli_missing",
                missing_languages=SUPPORTED_EXECUTION_LANGUAGES,
            )

        ready, reason = self._probe_runtime_ready(runtime)
        if not ready:
            return SandboxStatus(
                available=False,
                runtime=runtime,
                reason=reason,
                supported_languages=(),
                limits=limits,
                status_reason="vm_stopped",
                missing_languages=SUPPORTED_EXECUTION_LANGUAGES,
            )

        available_langs = tuple(
            lang
            for lang in SUPPORTED_EXECUTION_LANGUAGES
            if self._probe_image_exists(runtime, self._image_for_language(lang))
        )
        missing_langs = tuple(
            lang for lang in SUPPORTED_EXECUTION_LANGUAGES if lang not in available_langs
        )
        if not available_langs:
            return SandboxStatus(
                available=False,
                runtime=runtime,
                reason=f"Required sandbox runtime images are missing for: {', '.join(missing_langs)}.",
                supported_languages=(),
                limits=limits,
                status_reason="images_missing",
                missing_languages=missing_langs,
            )

        if missing_langs:
            return SandboxStatus(
                available=True,
                runtime=runtime,
                reason=(
                    f"Hardened container runtime '{runtime}' ready ({', '.join(available_langs)}); "
                    f"missing images for: {', '.join(missing_langs)}."
                ),
                supported_languages=available_langs,
                limits=limits,
                status_reason="partial_images",
                missing_languages=missing_langs,
            )

        return SandboxStatus(
            available=True,
            runtime=runtime,
            reason=f"Hardened container runtime '{runtime}' ready ({', '.join(available_langs)}).",
            supported_languages=available_langs,
            limits=limits,
            status_reason="ready",
            missing_languages=(),
        )

    def _new_container_name(self) -> str:
        return f"sb_exec_{uuid.uuid4().hex[:12]}"

    def _base_container_cmd(
        self,
        runtime: str,
        container_name: str,
        image: str,
        *,
        mounts: list[str],
        memory: str = CONTAINER_MEMORY,
        pids_limit: str = CONTAINER_PIDS_LIMIT,
    ) -> list[str]:
        cmd = [
            runtime,
            "run",
            "--rm",
            "-i",
            "--name",
            container_name,
            "--label",
            CONTAINER_LABEL,
            "--network=none",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges:true",
            f"--memory={memory}",
            f"--memory-swap={memory}",
            f"--cpus={CONTAINER_CPUS}",
            f"--pids-limit={pids_limit}",
            f"--user={NON_ROOT_USER}",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=64m",
        ]
        for mount in mounts:
            cmd.extend(["-v", mount])
        cmd.append(image)
        return cmd

    def _force_remove_container(self, runtime: str, container_name: str) -> None:
        try:
            subprocess.run(
                [runtime, "rm", "-f", "-t", "0", container_name],
                capture_output=True,
                text=True,
                timeout=RUNTIME_PROBE_TIMEOUT_SECONDS,
                shell=False,
            )
        except Exception:
            pass

    def cleanup_orphan_containers(self) -> int:
        runtime = self._detect_runtime()
        if runtime is None:
            return 0
        try:
            listed = subprocess.run(
                [runtime, "ps", "-a", "--filter", f"label={CONTAINER_LABEL}", "--format", "{{.Names}}"],
                capture_output=True,
                text=True,
                timeout=RUNTIME_PROBE_TIMEOUT_SECONDS,
                shell=False,
            )
        except Exception:
            return 0
        if listed.returncode != 0:
            return 0
        names = [line.strip() for line in listed.stdout.splitlines() if line.strip()]
        for name in names:
            self._force_remove_container(runtime, name)
        return len(names)

    def execute(self, req: ExecutionRequest, *, run_timeout_seconds: float | None = None) -> ExecutionResult:
        validate_execution_request(req)
        return self.execute_batch(
            req.language_slug,
            req.code,
            [req.stdin],
            run_timeout_seconds=run_timeout_seconds,
        )[0]

    def execute_batch(
        self,
        language_slug: str,
        code: str,
        stdins: list[str],
        *,
        run_timeout_seconds: float | None = None,
    ) -> list[ExecutionResult]:
        if not stdins:
            stdins = [""]
        for stdin_val in stdins:
            validate_execution_request(ExecutionRequest(language_slug=language_slug, code=code, stdin=stdin_val))

        with self._semaphore:
            runtime = self._detect_runtime()
            if runtime is None:
                return [
                    ExecutionResult(
                        status="sandbox_unavailable",
                        stdout="",
                        stderr="",
                        exit_code=None,
                        duration_ms=0,
                        error_message="Execution sandbox is unavailable (WSL2/Podman/Docker not installed).",
                    )
                    for _ in stdins
                ]

            ready, reason = self._probe_runtime_ready(runtime)
            if not ready:
                return [
                    ExecutionResult(
                        status="sandbox_unavailable",
                        stdout="",
                        stderr="",
                        exit_code=None,
                        duration_ms=0,
                        error_message=reason,
                    )
                    for _ in stdins
                ]

            image = self._image_for_language(language_slug)
            if not self._probe_image_exists(runtime, image):
                return [
                    ExecutionResult(
                        status="sandbox_unavailable",
                        stdout="",
                        stderr="",
                        exit_code=None,
                        duration_ms=0,
                        error_message=f"Required sandbox image for '{language_slug}' is not available locally.",
                    )
                    for _ in stdins
                ]

            temp_kwargs: dict[str, object] = {"prefix": "sb_exec_"}
            if settings.sandbox_temp_root:
                Path(settings.sandbox_temp_root).mkdir(parents=True, exist_ok=True)
                temp_kwargs["dir"] = settings.sandbox_temp_root

            with tempfile.TemporaryDirectory(**temp_kwargs) as tmp_dir:  # type: ignore[arg-type]
                root = Path(tmp_dir)
                src_dir = root / "src"
                build_dir = root / "build"
                src_dir.mkdir(parents=True, exist_ok=True)
                build_dir.mkdir(parents=True, exist_ok=True)

                if language_slug == "python":
                    effective_py_timeout = (
                        min(max(0.5, run_timeout_seconds), RUN_TIMEOUT_SECONDS)
                        if run_timeout_seconds is not None
                        else RUN_TIMEOUT_SECONDS
                    )
                    (src_dir / "main.py").write_text(code, encoding="utf-8")
                    results: list[ExecutionResult] = []
                    for stdin_val in stdins:
                        cname = self._new_container_name()
                        cmd = self._base_container_cmd(
                            runtime,
                            cname,
                            image,
                            mounts=[f"{src_dir.resolve()}:/workspace:ro"],
                            memory=CONTAINER_MEMORY,
                            pids_limit=CONTAINER_PIDS_LIMIT,
                        ) + ["python3", "-I", "/workspace/main.py"]
                        results.append(
                            self._run_subprocess(
                                runtime,
                                cname,
                                cmd,
                                stdin_val,
                                effective_py_timeout,
                                time.monotonic(),
                                stage="run",
                            )
                        )
                    return results

                if language_slug == "cpp":
                    (src_dir / "main.cpp").write_text(code, encoding="utf-8")
                    compile_name = self._new_container_name()
                    compile_cmd = self._base_container_cmd(
                        runtime,
                        compile_name,
                        image,
                        mounts=[
                            f"{src_dir.resolve()}:/workspace:ro",
                            f"{build_dir.resolve()}:/build:rw",
                        ],
                        memory=CONTAINER_MEMORY,
                        pids_limit=CONTAINER_PIDS_LIMIT,
                    ) + [
                        "g++",
                        "-std=c++20",
                        "-O2",
                        "-Wall",
                        "-Wextra",
                        "/workspace/main.cpp",
                        "-o",
                        "/build/main",
                    ]
                    compile_res = self._run_subprocess(
                        runtime,
                        compile_name,
                        compile_cmd,
                        "",
                        COMPILE_TIMEOUT_SECONDS,
                        time.monotonic(),
                        stage="compile",
                    )
                    if compile_res.status != "passed":
                        return [compile_res for _ in stdins]

                    effective_cpp_timeout = (
                        min(max(0.5, run_timeout_seconds), RUN_TIMEOUT_SECONDS)
                        if run_timeout_seconds is not None
                        else RUN_TIMEOUT_SECONDS
                    )
                    results = []
                    for stdin_val in stdins:
                        run_name = self._new_container_name()
                        run_cmd = self._base_container_cmd(
                            runtime,
                            run_name,
                            image,
                            mounts=[f"{build_dir.resolve()}:/build:ro"],
                            memory=CONTAINER_MEMORY,
                            pids_limit=CONTAINER_PIDS_LIMIT,
                        ) + ["/build/main"]
                        results.append(
                            self._run_subprocess(
                                runtime,
                                run_name,
                                run_cmd,
                                stdin_val,
                                effective_cpp_timeout,
                                time.monotonic(),
                                stage="run",
                            )
                        )
                    return results

                # Java 25 LTS: compile Main.java once, then run each test case in a fresh container
                (src_dir / "Main.java").write_text(code, encoding="utf-8")
                compile_name = self._new_container_name()
                compile_cmd = self._base_container_cmd(
                    runtime,
                    compile_name,
                    image,
                    mounts=[
                        f"{src_dir.resolve()}:/workspace:ro",
                        f"{build_dir.resolve()}:/build:rw",
                    ],
                    memory=JAVA_CONTAINER_MEMORY,
                    pids_limit=JAVA_CONTAINER_PIDS_LIMIT,
                ) + [
                    "javac",
                    "-J-Xmx256m",
                    "-J-XX:ActiveProcessorCount=1",
                    "-J-XX:+UseSerialGC",
                    "-d",
                    "/build",
                    "/workspace/Main.java",
                ]
                compile_res = self._run_subprocess(
                    runtime,
                    compile_name,
                    compile_cmd,
                    "",
                    JAVA_COMPILE_TIMEOUT_SECONDS,
                    time.monotonic(),
                    stage="compile",
                )
                if compile_res.status != "passed":
                    return [compile_res for _ in stdins]

                effective_java_timeout = (
                    min(max(0.5, run_timeout_seconds), JAVA_RUN_TIMEOUT_SECONDS)
                    if run_timeout_seconds is not None
                    else JAVA_RUN_TIMEOUT_SECONDS
                )
                results = []
                for stdin_val in stdins:
                    run_name = self._new_container_name()
                    run_cmd = self._base_container_cmd(
                        runtime,
                        run_name,
                        image,
                        mounts=[f"{build_dir.resolve()}:/build:ro"],
                        memory=JAVA_CONTAINER_MEMORY,
                        pids_limit=JAVA_CONTAINER_PIDS_LIMIT,
                    ) + [
                        "java",
                        "-Xmx192m",
                        "-Xms32m",
                        "-XX:ActiveProcessorCount=1",
                        "-XX:+UseSerialGC",
                        "-XX:MaxMetaspaceSize=64m",
                        "-Djava.io.tmpdir=/tmp",
                        "-cp",
                        "/build",
                        "Main",
                    ]
                    results.append(
                        self._run_subprocess(
                            runtime,
                            run_name,
                            run_cmd,
                            stdin_val,
                            effective_java_timeout,
                            time.monotonic(),
                            stage="run",
                        )
                    )
                return results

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
        runtime: str,
        container_name: str,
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
            self._force_remove_container(runtime, container_name)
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
            self._force_remove_container(runtime, container_name)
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
        except BaseException:
            try:
                proc.kill()
                proc.wait(timeout=2.0)
            except Exception:
                pass
            self._force_remove_container(runtime, container_name)
            t_out.join(timeout=1.0)
            t_err.join(timeout=1.0)
            raise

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
