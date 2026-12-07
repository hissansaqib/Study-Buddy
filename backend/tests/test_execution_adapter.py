import io
import subprocess
import unittest
from unittest.mock import MagicMock, patch

from app.services.execution_adapter import (
    MAX_CODE_BYTES,
    MAX_OUTPUT_CHARS,
    MAX_STDIN_BYTES,
    ContainerExecutionAdapter,
    ExecutionRequest,
    ExecutionValidationError,
)


def _fake_popen(returncode: int, stdout_bytes: bytes = b"", stderr_bytes: bytes = b"", *, timeout_on_wait: bool = False):
    proc = MagicMock()
    proc.stdin = io.BytesIO()
    proc.stdout = io.BytesIO(stdout_bytes)
    proc.stderr = io.BytesIO(stderr_bytes)
    if timeout_on_wait:
        def _wait(timeout=None):
            if timeout is not None:
                raise subprocess.TimeoutExpired(cmd=["podman"], timeout=timeout)
            return -9
        proc.wait.side_effect = _wait
    else:
        proc.wait.return_value = returncode
    return proc


class ExecutionAdapterTests(unittest.TestCase):
    def test_unavailable_sandbox_fails_closed(self) -> None:
        adapter = ContainerExecutionAdapter(runtime_override="")
        status = adapter.check_status()
        self.assertFalse(status.available)
        self.assertIsNone(status.runtime)

        res = adapter.execute(ExecutionRequest(language_slug="python", code="print(1)"))
        self.assertEqual(res.status, "sandbox_unavailable")
        self.assertIsNone(res.exit_code)

    def test_validation_rejects_unsupported_language_and_oversized_inputs(self) -> None:
        adapter = ContainerExecutionAdapter(runtime_override="podman")
        with self.assertRaises(ExecutionValidationError):
            adapter.execute(ExecutionRequest(language_slug="java", code="class A {}"))
        with self.assertRaises(ExecutionValidationError):
            adapter.execute(ExecutionRequest(language_slug="python", code="   "))
        with self.assertRaises(ExecutionValidationError):
            adapter.execute(ExecutionRequest(language_slug="python", code="x" * (MAX_CODE_BYTES + 1)))
        with self.assertRaises(ExecutionValidationError):
            adapter.execute(ExecutionRequest(language_slug="python", code="print(1)", stdin="a" * (MAX_STDIN_BYTES + 1)))

    def test_python_execution_hardening_flags_and_bounded_output(self) -> None:
        adapter = ContainerExecutionAdapter(runtime_override="podman")
        captured_cmds: list[list[str]] = []
        huge_stdout = b"A" * (MAX_OUTPUT_CHARS + 5000)

        def _popen_side_effect(cmd, **kwargs):
            captured_cmds.append(cmd)
            self.assertFalse(kwargs.get("shell"))
            return _fake_popen(0, stdout_bytes=huge_stdout, stderr_bytes=b"")

        with patch("app.services.execution_adapter.subprocess.Popen", side_effect=_popen_side_effect):
            res = adapter.execute(ExecutionRequest(language_slug="python", code="print('hello')", stdin="in"))

        self.assertEqual(res.status, "passed")
        self.assertEqual(len(res.stdout), MAX_OUTPUT_CHARS)
        cmd = captured_cmds[0]
        self.assertEqual(cmd[0], "podman")
        self.assertIn("--network=none", cmd)
        self.assertIn("--read-only", cmd)
        self.assertIn("--cap-drop=ALL", cmd)
        self.assertIn("--memory=256m", cmd)
        self.assertIn("--cpus=1.0", cmd)
        self.assertIn("--pids-limit=64", cmd)

    def test_cpp_compile_error_and_timeout(self) -> None:
        adapter = ContainerExecutionAdapter(runtime_override="podman")

        with patch(
            "app.services.execution_adapter.subprocess.Popen",
            return_value=_fake_popen(1, stdout_bytes=b"", stderr_bytes=b"error: expected ';'"),
        ):
            res = adapter.execute(ExecutionRequest(language_slug="cpp", code="int main() { return 0 }"))
        self.assertEqual(res.status, "compile_error")
        self.assertIn("expected ';'", res.stderr)

        with patch(
            "app.services.execution_adapter.subprocess.Popen",
            return_value=_fake_popen(0, timeout_on_wait=True),
        ):
            res_to = adapter.execute(ExecutionRequest(language_slug="python", code="while True: pass"))
        self.assertEqual(res_to.status, "timeout")
        self.assertIsNone(res_to.exit_code)
