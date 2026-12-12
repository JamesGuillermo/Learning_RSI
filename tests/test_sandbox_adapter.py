"""Focused Phase 2.3 unit tests for crsi_kit.sandbox_adapter and policy/runner wiring."""

from __future__ import annotations

import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from crsi_kit.loop_cli import ExecutionPolicyError, _require_runnable_policy
from crsi_kit.loop_runner import run_evaluator
from crsi_kit.sandbox_adapter import (
    JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS,
    JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
    MAX_EVAL_OUTPUT_BYTES,
    SandboxProbeResult,
    SandboxUnavailableError,
    WindowsJobObject,
    build_bwrap_command,
    parse_bwrap_version,
    probe_sandbox,
    run_bounded_capture,
)


def _pair_flags(cmd: list[str], flag: str) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    i = 0
    while i < len(cmd):
        if cmd[i] == flag and i + 2 < len(cmd):
            pairs.append((cmd[i + 1], cmd[i + 2]))
            i += 3
        else:
            i += 1
    return pairs


class TestSandboxProbe(unittest.TestCase):
    def test_probe_fails_closed_on_windows(self) -> None:
        res = probe_sandbox(platform_name="win32", os_name="nt")
        self.assertFalse(res.available)
        self.assertIsNone(res.backend)
        self.assertIn("Job Objects", res.reason or "")
        self.assertIn("do NOT isolate FS/net", res.reason or "")

    def test_probe_fails_closed_on_macos(self) -> None:
        res = probe_sandbox(platform_name="darwin", os_name="posix")
        self.assertFalse(res.available)
        self.assertIsNone(res.backend)
        self.assertIn("darwin", res.reason or "")

    def test_probe_fails_closed_when_bwrap_missing_on_linux(self) -> None:
        res = probe_sandbox(
            platform_name="linux",
            os_name="posix",
            which_fn=lambda _: None,
        )
        self.assertFalse(res.available)
        self.assertIn("bwrap binary not found", res.reason or "")

    def test_probe_fails_closed_when_userns_blocked_and_surfaces_stderr(self) -> None:
        def fake_run(cmd: list[str], **_: object) -> subprocess.CompletedProcess[str]:
            if "--version" in cmd:
                return subprocess.CompletedProcess(cmd, 0, stdout="bubblewrap 0.12.0\n", stderr="")
            return subprocess.CompletedProcess(
                cmd, 1, stdout="", stderr="bwrap: setting up uid map: Permission denied"
            )

        res = probe_sandbox(
            platform_name="linux",
            os_name="posix",
            which_fn=lambda _: "/usr/bin/bwrap",
            run_fn=fake_run,
            path_exists_fn=lambda p: p in {"/usr", "/bin", "/lib", "/bin/true"},
        )
        self.assertFalse(res.available)
        self.assertIn("Permission denied", res.reason or "")
        self.assertIn("unprivileged_userns_clone", res.reason or "")

    def test_probe_fails_closed_on_timeout(self) -> None:
        def fake_run(cmd: list[str], **_: object) -> subprocess.CompletedProcess[str]:
            if "--version" in cmd:
                return subprocess.CompletedProcess(cmd, 0, stdout="bubblewrap 0.12.1\n", stderr="")
            raise subprocess.TimeoutExpired(cmd=cmd, timeout=5)

        res = probe_sandbox(
            platform_name="linux",
            os_name="posix",
            which_fn=lambda _: "/usr/bin/bwrap",
            run_fn=fake_run,
            path_exists_fn=lambda p: p in {"/usr", "/bin", "/bin/true"},
        )
        self.assertFalse(res.available)
        self.assertIn("timed out", res.reason or "")

    def test_probe_emits_cve_2026_87766_warning_when_bwrap_below_0_12_0(self) -> None:
        def fake_run(cmd: list[str], **_: object) -> subprocess.CompletedProcess[str]:
            if "--version" in cmd:
                return subprocess.CompletedProcess(cmd, 0, stdout="bubblewrap 0.11.0\n", stderr="")
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        res = probe_sandbox(
            platform_name="linux",
            os_name="posix",
            which_fn=lambda _: "/usr/bin/bwrap",
            run_fn=fake_run,
            path_exists_fn=lambda p: p in {"/usr", "/bin", "/lib64", "/bin/true"},
        )
        self.assertTrue(res.available)
        self.assertEqual(res.backend, "bwrap")
        self.assertEqual(res.version, (0, 11, 0))
        self.assertIn("CVE-2026-87766", res.warning or "")
        self.assertTrue(res.isolation_guarantees["filesystem"])
        self.assertTrue(res.isolation_guarantees["network"])

    def test_probe_no_warning_when_bwrap_0_12_0_or_newer(self) -> None:
        def fake_run(cmd: list[str], **_: object) -> subprocess.CompletedProcess[str]:
            if "--version" in cmd:
                return subprocess.CompletedProcess(cmd, 0, stdout="bubblewrap 0.12.0\n", stderr="")
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        res = probe_sandbox(
            platform_name="linux",
            os_name="posix",
            which_fn=lambda _: "/usr/bin/bwrap",
            run_fn=fake_run,
            path_exists_fn=lambda p: p in {"/usr", "/bin", "/usr/bin/true"},
        )
        self.assertTrue(res.available)
        self.assertIsNone(res.warning)
        self.assertEqual(parse_bwrap_version("bubblewrap 0.12.3"), (0, 12, 3))
        self.assertIsNone(parse_bwrap_version("no-version-here"))


class TestBwrapCommandBuilder(unittest.TestCase):
    def test_bwrap_argv_layout_and_in_workspace_venv_ro_bind_order(self) -> None:
        cwd = "/work/repo"
        existing = {
            "/usr",
            "/bin",
            "/lib",
            "/lib64",
            "/etc/ld.so.cache",
            "/opt/python311",
            "/work/repo/.venv",
        }
        cmd = build_bwrap_command(
            ["python", "eval_suite/eval.py"],
            cwd=cwd,
            bwrap_path="/usr/bin/bwrap",
            sys_base_prefix="/opt/python311",
            sys_prefix="/work/repo/.venv",
            path_exists_fn=lambda p: p in existing,
        )

        self.assertEqual(cmd[0], "/usr/bin/bwrap")
        for required_flag in ("--unshare-all", "--die-with-parent", "--new-session", "--clearenv"):
            self.assertIn(required_flag, cmd)
        self.assertNotIn("--share-net", cmd)

        setenv_map = dict(_pair_flags(cmd, "--setenv"))
        self.assertEqual(setenv_map["CI"], "true")
        self.assertEqual(setenv_map["PYTHONDONTWRITEBYTECODE"], "1")
        self.assertEqual(setenv_map["HOME"], "/tmp")
        self.assertEqual(setenv_map["TMPDIR"], "/tmp")
        self.assertTrue(setenv_map["PATH"].startswith("/work/repo/.venv/bin:"))

        ro_binds = _pair_flags(cmd, "--ro-bind")
        rw_binds = _pair_flags(cmd, "--bind")
        self.assertEqual(rw_binds, [(cwd, cwd)])
        self.assertIn(("/opt/python311", "/opt/python311"), ro_binds)
        self.assertIn(("/work/repo/.venv", "/work/repo/.venv"), ro_binds)
        self.assertNotIn(("/etc/alternatives", "/etc/alternatives"), ro_binds)

        # Critical invariant: in-workspace .venv RO bind MUST appear AFTER --bind <cwd> <cwd>
        rw_idx = cmd.index("--bind")
        venv_ro_idx = max(i for i, tok in enumerate(cmd) if tok == "/work/repo/.venv")
        self.assertGreater(venv_ro_idx, rw_idx)

        chdir_idx = cmd.index("--chdir")
        self.assertEqual(cmd[chdir_idx + 1], cwd)
        self.assertEqual(cmd[-3:], ["--", "python", "eval_suite/eval.py"])

    def test_bwrap_builder_raises_when_missing_bwrap(self) -> None:
        with self.assertRaises(SandboxUnavailableError):
            build_bwrap_command(["python", "-V"], cwd="/work/repo", bwrap_path=None, which_fn=lambda _: None)


class TestWindowsJobObjectLifecycle(unittest.TestCase):
    def test_mocked_job_object_configures_kill_on_close_and_logs_assign_failure(self) -> None:
        calls: list[tuple[str, tuple[object, ...]]] = []

        class _FakeFn:
            def __init__(self, name: str, ret: int) -> None:
                self.name = name
                self.ret = ret
                self.argtypes: object = None
                self.restype: object = None

            def __call__(self, *args: object) -> int:
                calls.append((self.name, args))
                return self.ret

        class _FakeKernel32:
            def __init__(self) -> None:
                self.CreateJobObjectW = _FakeFn("CreateJobObjectW", 12345)
                self.SetInformationJobObject = _FakeFn("SetInformationJobObject", 1)
                self.AssignProcessToJobObject = _FakeFn("AssignProcessToJobObject", 0)
                self.TerminateJobObject = _FakeFn("TerminateJobObject", 1)
                self.CloseHandle = _FakeFn("CloseHandle", 1)
                self.GetLastError = _FakeFn("GetLastError", 5)

        fake_k32 = _FakeKernel32()
        warn_buf = io.StringIO()
        job = WindowsJobObject(kernel32=fake_k32, warn_stream=warn_buf, os_name="nt")
        self.assertEqual(job.handle, 12345)
        self.assertTrue(job.limit_configured)

        set_info_calls = [args for name, args in calls if name == "SetInformationJobObject"]
        self.assertEqual(len(set_info_calls), 1)
        self.assertEqual(set_info_calls[0][1], JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS)

        fake_proc = mock.Mock(_handle=999)
        assigned = job.assign(fake_proc)
        self.assertFalse(assigned)
        self.assertIsNotNone(job.assignment_error)
        self.assertIn("AssignProcessToJobObject failed", warn_buf.getvalue())

        self.assertTrue(job.terminate(124))
        job.close()
        self.assertIsNone(job.handle)
        self.assertTrue(any(name == "TerminateJobObject" for name, _ in calls))
        self.assertTrue(any(name == "CloseHandle" for name, _ in calls))

    @unittest.skipUnless(os.name == "nt", "Windows-only live Win32 Job Object check")
    def test_live_win32_job_object_sets_kill_on_close_and_assigns(self) -> None:
        warn_buf = io.StringIO()
        job = WindowsJobObject(warn_stream=warn_buf)
        try:
            self.assertIsNotNone(job.handle)
            self.assertTrue(job.limit_configured, f"SetInformationJobObject failed: {warn_buf.getvalue()}")
            self.assertEqual(JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE, 0x00002000)
            proc = subprocess.Popen(
                [sys.executable, "-c", "import time; time.sleep(0.05)"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            try:
                self.assertTrue(job.assign(proc), f"Assign failed: {warn_buf.getvalue()}")
                proc.wait(timeout=5)
            finally:
                if proc.stdout:
                    proc.stdout.close()
                if proc.stderr:
                    proc.stderr.close()
        finally:
            job.close()
        self.assertIsNone(job.handle)


class TestBoundedCaptureAndPolicyWiring(unittest.TestCase):
    def test_deadlock_free_output_cap_drains_excess_bytes_without_blocking(self) -> None:
        script = (
            "import sys; "
            "sys.stdout.write('A' * (256 * 1024)); sys.stdout.flush(); "
            "sys.stderr.write('B' * (128 * 1024)); sys.stderr.flush()"
        )
        proc = subprocess.Popen(
            [sys.executable, "-c", script],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        cap = run_bounded_capture(proc, timeout=15, max_output_bytes=4096)
        self.assertFalse(cap.timed_out)
        self.assertEqual(cap.returncode, 0)
        self.assertTrue(cap.stdout_truncated)
        self.assertTrue(cap.stderr_truncated)
        self.assertEqual(len(cap.stdout.encode("utf-8")), 4096)
        self.assertEqual(len(cap.stderr.encode("utf-8")), 4096)
        self.assertGreaterEqual(cap.stdout_bytes, 256 * 1024)
        self.assertGreaterEqual(cap.stderr_bytes, 128 * 1024)
        self.assertEqual(MAX_EVAL_OUTPUT_BYTES, 4 * 1024 * 1024)

    def test_run_evaluator_truncation_corrupting_json_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env_patch = {"CRSI_HOME": str(Path(tmp) / "home"), "CRSI_CONTROLLER_DIR": str(Path(tmp) / "ctrl")}
            payload = {
                "schema": "crsi.eval.v1",
                "score": 1.0,
                "passed": True,
                "evaluator_type": "deterministic",
                "eval_role": "dev_signal",
                "checks": [],
                "blocking_failures": [],
                "summary": "x" * 400,
            }
            script_path = Path(tmp) / "flood_eval.py"
            script_path.write_text(f"import json; print(json.dumps({payload!r}))\n", encoding="utf-8")
            with mock.patch.dict(os.environ, env_patch, clear=False):
                res = run_evaluator(f'"{sys.executable}" "{script_path}"', cwd=tmp, timeout=15, max_output_bytes=64)
            self.assertFalse(res.passed)
            self.assertEqual(res.score, 0.0)

    def test_require_runnable_policy_uses_probe_and_propagates_backend_and_warning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ok_probe = SandboxProbeResult(
                available=True,
                backend="bwrap",
                version=(0, 11, 0),
                bwrap_path="/usr/bin/bwrap",
                warning="[crsi-run] WARNING: bubblewrap 0.11.0 is older than 0.12.0 (see CVE-2026-87766)",
                isolation_guarantees={
                    "filesystem": True,
                    "network": True,
                    "env_scrub": True,
                    "process_tree_kill": True,
                    "timeout": True,
                },
            )
            with mock.patch("crsi_kit.sandbox_adapter.probe_sandbox", return_value=ok_probe):
                policy = _require_runnable_policy(tmp, sandbox=True)
            self.assertEqual(policy["execution_mode"], "sandbox")
            self.assertEqual(policy["sandbox_backend"], "bwrap")
            self.assertTrue(policy["isolation_guarantees"]["filesystem"])
            self.assertIn("CVE-2026-87766", policy["execution_warning"])

            fail_probe = SandboxProbeResult(available=False, reason="sandbox_unavailable: userns disabled")
            with mock.patch("crsi_kit.sandbox_adapter.probe_sandbox", return_value=fail_probe):
                with self.assertRaises(ExecutionPolicyError) as ctx:
                    _require_runnable_policy(tmp, sandbox=True)
            self.assertIn("fail-closed", str(ctx.exception))
            self.assertIn("userns disabled", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
