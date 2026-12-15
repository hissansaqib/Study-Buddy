import io
import subprocess
import threading
import time
import unittest
from unittest.mock import MagicMock, patch

from app.config import settings
from app.services.execution_adapter import (
    MAX_CODE_BYTES,
    MAX_OUTPUT_CHARS,
    MAX_STDIN_BYTES,
    PODMAN_SOCKET_UNREACHABLE_MESSAGE,
    ContainerExecutionAdapter,
    ExecutionRequest,
    ExecutionValidationError,
    reset_podman_runtime_state,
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


def _ok_probe_run(cmd, **kwargs):
    res = MagicMock()
    res.returncode = 0
    res.stdout = "crun\n"
    res.stderr = ""
    return res


class ExecutionAdapterTests(unittest.TestCase):
    def setUp(self) -> None:
        reset_podman_runtime_state()

    def tearDown(self) -> None:
        reset_podman_runtime_state()

    def test_unavailable_sandbox_fails_closed(self) -> None:
        adapter = ContainerExecutionAdapter(runtime_override="")
        status = adapter.check_status()
        self.assertFalse(status.available)
        self.assertIsNone(status.runtime)
        self.assertEqual(status.supported_languages, ())

        res = adapter.execute(ExecutionRequest(language_slug="python", code="print(1)"))
        self.assertEqual(res.status, "sandbox_unavailable")
        self.assertIsNone(res.exit_code)

    def test_check_status_fails_closed_when_daemon_stopped_or_images_missing(self) -> None:
        adapter = ContainerExecutionAdapter(runtime_override="podman")
        stopped = MagicMock(returncode=1, stdout="", stderr="cannot connect")
        with patch("app.services.execution_adapter.subprocess.run", return_value=stopped):
            status = adapter.check_status()
        self.assertFalse(status.available)
        self.assertEqual(status.supported_languages, ())

        # Daemon up, only python image present
        def _only_python(cmd, **kwargs):
            if cmd[1] == "info":
                return MagicMock(returncode=0, stdout="crun\n", stderr="")
            if cmd[1:3] == ["image", "exists"]:
                return MagicMock(returncode=0 if cmd[3] == settings.sandbox_python_image else 1)
            return MagicMock(returncode=0)

        with patch("app.services.execution_adapter.subprocess.run", side_effect=_only_python):
            status_py = adapter.check_status()
        self.assertTrue(status_py.available)
        self.assertEqual(status_py.supported_languages, ("python",))

    def test_validation_rejects_unsupported_language_and_oversized_inputs(self) -> None:
        adapter = ContainerExecutionAdapter(runtime_override="podman")
        with self.assertRaises(ExecutionValidationError):
            adapter.execute(ExecutionRequest(language_slug="ruby", code="puts 1"))
        with self.assertRaises(ExecutionValidationError):
            adapter.execute(ExecutionRequest(language_slug="python", code="   "))
        with self.assertRaises(ExecutionValidationError):
            adapter.execute(ExecutionRequest(language_slug="python", code="x" * (MAX_CODE_BYTES + 1)))
        with self.assertRaises(ExecutionValidationError):
            adapter.execute(ExecutionRequest(language_slug="python", code="print(1)", stdin="a" * (MAX_STDIN_BYTES + 1)))

    def test_python_hardening_flags_digest_and_bounded_output(self) -> None:
        adapter = ContainerExecutionAdapter(runtime_override="podman")
        captured_cmds: list[list[str]] = []
        huge_stdout = b"A" * (MAX_OUTPUT_CHARS + 5000)

        def _popen_side_effect(cmd, **kwargs):
            captured_cmds.append(cmd)
            self.assertFalse(kwargs.get("shell"))
            return _fake_popen(0, stdout_bytes=huge_stdout, stderr_bytes=b"")

        with (
            patch("app.services.execution_adapter.subprocess.run", side_effect=_ok_probe_run),
            patch("app.services.execution_adapter.subprocess.Popen", side_effect=_popen_side_effect),
        ):
            res = adapter.execute(ExecutionRequest(language_slug="python", code="print('hello')", stdin="in"))

        self.assertEqual(res.status, "passed")
        self.assertEqual(len(res.stdout), MAX_OUTPUT_CHARS)
        cmd = captured_cmds[0]
        self.assertEqual(cmd[0], "podman")
        self.assertIn("--network=none", cmd)
        self.assertIn("--read-only", cmd)
        self.assertIn("--cap-drop=ALL", cmd)
        self.assertIn("--security-opt=no-new-privileges:true", cmd)
        self.assertIn("--memory=256m", cmd)
        self.assertIn("--memory-swap=256m", cmd)
        self.assertIn("--cpus=1.0", cmd)
        self.assertIn("--pids-limit=64", cmd)
        self.assertIn("--user=65534:65534", cmd)
        self.assertIn("study_buddy.exec=true", cmd)
        self.assertIn(settings.sandbox_python_image, cmd)

    def test_cpp_single_compile_multi_test_and_java_execution(self) -> None:
        adapter = ContainerExecutionAdapter(runtime_override="podman")
        cpp_cmds: list[list[str]] = []

        def _cpp_popen(cmd, **kwargs):
            cpp_cmds.append(cmd)
            return _fake_popen(0, stdout_bytes=b"ok\n", stderr_bytes=b"")

        with (
            patch("app.services.execution_adapter.subprocess.run", side_effect=_ok_probe_run),
            patch("app.services.execution_adapter.subprocess.Popen", side_effect=_cpp_popen),
        ):
            results = adapter.execute_batch("cpp", "int main(){return 0;}", ["1", "2", "3"])

        self.assertEqual(len(results), 3)
        self.assertTrue(all(r.status == "passed" for r in results))
        # 1 compile invocation + 3 run invocations (no duplicate compilation!)
        self.assertEqual(len(cpp_cmds), 4)
        self.assertIn("g++ -std=c++20", " ".join(cpp_cmds[0]))
        self.assertEqual(cpp_cmds[1][-1], "/build/main")

        java_cmds: list[list[str]] = []

        def _java_popen(cmd, **kwargs):
            java_cmds.append(cmd)
            return _fake_popen(0, stdout_bytes=b"java-ok\n", stderr_bytes=b"")

        with (
            patch("app.services.execution_adapter.subprocess.run", side_effect=_ok_probe_run),
            patch("app.services.execution_adapter.subprocess.Popen", side_effect=_java_popen),
        ):
            java_results = adapter.execute_batch(
                "java",
                "public class Main { public static void main(String[] args) {} }",
                ["a", "b"],
            )

        self.assertEqual(len(java_results), 2)
        self.assertEqual(len(java_cmds), 3)
        self.assertIn("javac", java_cmds[0])
        self.assertIn("--memory=384m", java_cmds[0])
        self.assertIn("--pids-limit=128", java_cmds[0])
        self.assertIn(settings.sandbox_java_image, java_cmds[0])
        self.assertIn("java", java_cmds[1])
        self.assertIn("-Xmx192m", java_cmds[1])

    def test_timeout_triggers_force_remove_orphan_cleanup(self) -> None:
        adapter = ContainerExecutionAdapter(runtime_override="podman")
        run_calls: list[list[str]] = []

        def _track_run(cmd, **kwargs):
            run_calls.append(cmd)
            return _ok_probe_run(cmd, **kwargs)

        with (
            patch("app.services.execution_adapter.subprocess.run", side_effect=_track_run),
            patch(
                "app.services.execution_adapter.subprocess.Popen",
                return_value=_fake_popen(0, timeout_on_wait=True),
            ),
        ):
            res_to = adapter.execute(ExecutionRequest(language_slug="python", code="while True: pass"))

        self.assertEqual(res_to.status, "timeout")
        self.assertIsNone(res_to.exit_code)
        rm_calls = [c for c in run_calls if len(c) >= 3 and c[1:3] == ["rm", "-f"]]
        self.assertEqual(len(rm_calls), 1)
        self.assertTrue(rm_calls[0][-1].startswith("sb_exec_"))

    def test_semaphore_serializes_concurrent_executions(self) -> None:
        adapter = ContainerExecutionAdapter(runtime_override="podman", semaphore=threading.Semaphore(1))
        active = 0
        max_active = 0
        lock = threading.Lock()

        def _slow_popen(cmd, **kwargs):
            nonlocal active, max_active
            with lock:
                active += 1
                max_active = max(max_active, active)
            time.sleep(0.03)
            with lock:
                active -= 1
            return _fake_popen(0, stdout_bytes=b"ok\n")

        with (
            patch("app.services.execution_adapter.subprocess.run", side_effect=_ok_probe_run),
            patch("app.services.execution_adapter.subprocess.Popen", side_effect=_slow_popen),
        ):
            threads = [
                threading.Thread(
                    target=lambda: adapter.execute(ExecutionRequest(language_slug="python", code="print(1)"))
                )
                for _ in range(3)
            ]
            for t in threads:
                t.start()
            for t in threads:
                t.join()

        self.assertEqual(max_active, 1)

    def test_dead_socket_triggers_single_recovery_and_retries_to_pass(self) -> None:
        adapter = ContainerExecutionAdapter(runtime_override="podman")

        # Subtest A: podman info fails with dead socket; machine stop times out -> gvproxy + wsl --terminate -> start -> pass
        recovered = False
        run_cmds: list[list[str]] = []

        def _probe_then_recover(cmd, **kwargs):
            nonlocal recovered
            run_cmds.append(cmd)
            if cmd[:2] == ["podman", "info"]:
                if not recovered:
                    return MagicMock(
                        returncode=125,
                        stdout="",
                        stderr=(
                            "Error: unable to connect to Podman socket: dial tcp 127.0.0.1:52910: "
                            "connectex: No connection could be made because the target machine actively refused it."
                        ),
                    )
                return MagicMock(returncode=0, stdout="crun\n", stderr="")
            if cmd[:3] == ["podman", "machine", "stop"]:
                raise subprocess.TimeoutExpired(cmd=cmd, timeout=12.0)
            if cmd[:3] == ["podman", "machine", "list"]:
                return MagicMock(returncode=0, stdout="podman-machine-default*\n", stderr="")
            if cmd[:2] == ["taskkill", "/F"]:
                return MagicMock(returncode=0, stdout="", stderr="")
            if cmd[:2] == ["wsl", "--terminate"]:
                return MagicMock(returncode=0, stdout="", stderr="")
            if cmd[:3] == ["podman", "machine", "start"]:
                recovered = True
                return MagicMock(returncode=0, stdout="", stderr="")
            return MagicMock(returncode=0, stdout="", stderr="")

        with (
            patch("app.services.execution_adapter.sys.platform", "win32"),
            patch("app.services.execution_adapter.subprocess.run", side_effect=_probe_then_recover),
            patch(
                "app.services.execution_adapter.subprocess.Popen",
                return_value=_fake_popen(0, stdout_bytes=b"42\n"),
            ),
        ):
            res = adapter.execute(ExecutionRequest(language_slug="python", code="print(42)"))

        self.assertEqual(res.status, "passed")
        self.assertEqual(res.exit_code, 0)
        self.assertEqual(res.stdout, "42\n")
        self.assertEqual(sum(1 for c in run_cmds if c[:3] == ["podman", "machine", "start"]), 1)
        self.assertTrue(any(c[:3] == ["taskkill", "/F", "/IM"] for c in run_cmds))
        self.assertTrue(any(c == ["wsl", "--terminate", "podman-machine-default"] for c in run_cmds))

        # Subtest B: podman info succeeds, then podman run hits dead socket -> single recovery -> retry succeeds
        reset_podman_runtime_state()
        popen_calls = 0
        run_cmds_b: list[list[str]] = []

        def _run_side_effect_b(cmd, **kwargs):
            run_cmds_b.append(cmd)
            if cmd[:2] == ["podman", "info"]:
                return MagicMock(returncode=0, stdout="crun\n", stderr="")
            return MagicMock(returncode=0, stdout="", stderr="")

        def _popen_side_effect_b(cmd, **kwargs):
            nonlocal popen_calls
            popen_calls += 1
            if popen_calls == 1:
                return _fake_popen(
                    125,
                    stderr_bytes=b"Cannot connect to Podman. unable to connect to Podman socket",
                )
            return _fake_popen(0, stdout_bytes=b"recovered\n")

        with (
            patch("app.services.execution_adapter.sys.platform", "win32"),
            patch("app.services.execution_adapter.subprocess.run", side_effect=_run_side_effect_b),
            patch("app.services.execution_adapter.subprocess.Popen", side_effect=_popen_side_effect_b),
        ):
            res_b = adapter.execute(ExecutionRequest(language_slug="python", code="print('recovered')"))

        self.assertEqual(res_b.status, "passed")
        self.assertEqual(res_b.exit_code, 0)
        self.assertEqual(popen_calls, 2)
        self.assertEqual(sum(1 for c in run_cmds_b if c[:3] == ["podman", "machine", "start"]), 1)

    def test_student_compile_and_runtime_errors_do_not_trigger_recovery(self) -> None:
        adapter = ContainerExecutionAdapter(runtime_override="podman")
        run_cmds: list[list[str]] = []

        def _ok_run(cmd, **kwargs):
            run_cmds.append(cmd)
            return _ok_probe_run(cmd, **kwargs)

        with (
            patch("app.services.execution_adapter.sys.platform", "win32"),
            patch("app.services.execution_adapter.subprocess.run", side_effect=_ok_run),
            patch(
                "app.services.execution_adapter.subprocess.Popen",
                return_value=_fake_popen(1, stderr_bytes=b"ZeroDivisionError: division by zero\n"),
            ),
        ):
            py_res = adapter.execute(ExecutionRequest(language_slug="python", code="print(1/0)"))

        self.assertEqual(py_res.status, "runtime_error")
        self.assertEqual(py_res.exit_code, 1)
        self.assertFalse(any("machine" in c for c in run_cmds))

        with (
            patch("app.services.execution_adapter.sys.platform", "win32"),
            patch("app.services.execution_adapter.subprocess.run", side_effect=_ok_run),
            patch(
                "app.services.execution_adapter.subprocess.Popen",
                return_value=_fake_popen(1, stderr_bytes=b"error: expected ';' before '}' token\n"),
            ),
        ):
            cpp_res = adapter.execute(ExecutionRequest(language_slug="cpp", code="int main(){return 0}"))

        self.assertEqual(cpp_res.status, "compile_error")
        self.assertEqual(cpp_res.exit_code, 1)
        self.assertFalse(any("machine" in c for c in run_cmds))

    def test_recovery_cooldown_prevents_restart_storms_and_returns_actionable_message(self) -> None:
        adapter = ContainerExecutionAdapter(runtime_override="podman")
        run_cmds: list[list[str]] = []

        def _failing_recovery(cmd, **kwargs):
            run_cmds.append(cmd)
            if cmd[:2] == ["podman", "info"]:
                return MagicMock(
                    returncode=125,
                    stdout="",
                    stderr="unable to connect to Podman socket: connection refused",
                )
            if cmd[:3] == ["podman", "machine", "start"]:
                return MagicMock(returncode=1, stdout="", stderr="WSL failed")
            return MagicMock(returncode=0, stdout="", stderr="")

        with (
            patch("app.services.execution_adapter.sys.platform", "win32"),
            patch("app.services.execution_adapter.subprocess.run", side_effect=_failing_recovery),
        ):
            first = adapter.execute(ExecutionRequest(language_slug="python", code="print(1)"))
            second = adapter.execute(ExecutionRequest(language_slug="python", code="print(2)"))

        self.assertEqual(first.status, "sandbox_unavailable")
        self.assertEqual(first.error_message, PODMAN_SOCKET_UNREACHABLE_MESSAGE)
        self.assertEqual(second.status, "sandbox_unavailable")
        self.assertEqual(second.error_message, PODMAN_SOCKET_UNREACHABLE_MESSAGE)
        # Cooldown prevents repeated machine start calls on immediate second attempt
        self.assertEqual(sum(1 for c in run_cmds if c[:3] == ["podman", "machine", "start"]), 1)

    def test_non_sticky_availability_transitions_false_to_true_immediately_and_caches_true_briefly(self) -> None:
        adapter = ContainerExecutionAdapter(runtime_override="podman")
        vm_up = False
        info_calls = 0

        def _toggle_run(cmd, **kwargs):
            nonlocal info_calls
            if cmd[:2] == ["podman", "info"]:
                info_calls += 1
                if not vm_up:
                    return MagicMock(returncode=125, stdout="", stderr="unable to connect to Podman socket")
                return MagicMock(returncode=0, stdout="crun\n", stderr="")
            return MagicMock(returncode=0, stdout="", stderr="")

        with patch("app.services.execution_adapter.subprocess.run", side_effect=_toggle_run):
            self.assertFalse(adapter.is_available())
            vm_up = True
            # Never caches False: next call immediately observes True
            self.assertTrue(adapter.is_available())
            calls_after_recovery = info_calls
            # Subsequent check within TTL uses brief True cache without re-probing
            self.assertTrue(adapter.is_available())
            self.assertEqual(info_calls, calls_after_recovery)
            # Explicit force_refresh bypasses True cache
            self.assertTrue(adapter.is_available(force_refresh=True))
            self.assertEqual(info_calls, calls_after_recovery + 1)
