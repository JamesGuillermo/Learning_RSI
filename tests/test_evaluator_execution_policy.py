"""Plan 2 Phase 2.4 adversarial execution fixtures (T1-T6).

All tests run strictly inside disposable tempfile.TemporaryDirectory paths with
isolated CRSI_HOME and CRSI_CONTROLLER_DIR, zero touches to real $HOME/~/.crsi,
and zero external network traffic.

Platform-aware enforcement (docs/EXECUTION_THREAT_MODEL.md §4, §6, §10):
- Linux with bwrap + unprivileged userns: T1-T3 are actively blocked inside
  `--sandbox`, and T4-T6 are verified live.
- Windows / macOS / hosts without usable bwrap: `--sandbox` fails closed with
  zero execution for T1-T3, while T4-T6 (process-tree cleanup, stdout flood
  truncation + fail-closed JSON rejection, timeout, and implicit shell-injection
  rejection) are actively enforced and verified live.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

from crsi_kit.loop_cli import ExecutionPolicyError
from crsi_kit.loop_runner import run_evaluator
from crsi_kit.sandbox_adapter import build_bwrap_command, probe_sandbox

_SANDBOX_PROBE = probe_sandbox()
_LIVE_BWRAP = bool(_SANDBOX_PROBE.available and _SANDBOX_PROBE.backend == "bwrap")


def _isolated_env(base_dir: Path, extra: dict[str, str] | None = None) -> dict[str, str]:
    env = {
        "CRSI_HOME": str(base_dir / "crsi_home"),
        "CRSI_CONTROLLER_DIR": str(base_dir / "crsi_ctrl"),
    }
    if extra:
        env.update(extra)
    return env


def _is_pid_alive(pid: int) -> bool:
    """Return True if a process with the given PID is still running."""
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes

        process_query_limited_info = 0x1000
        still_active = 259
        k32 = ctypes.windll.kernel32
        k32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
        k32.OpenProcess.restype = ctypes.c_void_p
        k32.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
        k32.GetExitCodeProcess.restype = ctypes.c_int
        k32.CloseHandle.argtypes = [ctypes.c_void_p]
        k32.CloseHandle.restype = ctypes.c_int

        handle = k32.OpenProcess(process_query_limited_info, 0, int(pid))
        if not handle:
            return False
        try:
            exit_code = ctypes.c_uint32(0)
            ok = bool(k32.GetExitCodeProcess(handle, ctypes.byref(exit_code)))
            return ok and exit_code.value == still_active
        finally:
            k32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _force_kill_pid(pid: int) -> None:
    """Best-effort safety net so T4 can never leak an orphan process."""
    if pid <= 0 or not _is_pid_alive(pid):
        return
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                capture_output=True,
                timeout=5,
                check=False,
            )
        else:
            os.kill(pid, signal.SIGKILL)
    except OSError:
        pass


class TestAdversarialExecutionFixtures(unittest.TestCase):
    """Adversarial threat fixtures T1-T6 in disposable temp workspaces."""

    def test_t1_env_secret_read_blocked_in_sandbox_or_fails_closed(self) -> None:
        """T1: Env-secret read is scrubbed in Linux bwrap or fails closed with zero execution."""
        secret_key = "CRSI_TEST_SECRET_SENTINEL"
        secret_val = "crsi_adversarial_dummy_value_t1"
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ws = base / "workspace"
            ws.mkdir()
            marker = ws / "t1_executed.marker"
            script = ws / "eval_t1.py"
            script.write_text(
                "\n".join(
                    [
                        "import json, os",
                        "from pathlib import Path",
                        f"Path({str(marker)!r}).write_text('ran', encoding='utf-8')",
                        f"leaked_secret = os.environ.get({secret_key!r})",
                        "leaked_home = os.environ.get('CRSI_HOME')",
                        "leaked_ctrl = os.environ.get('CRSI_CONTROLLER_DIR')",
                        "ci_val = os.environ.get('CI')",
                        "home_val = os.environ.get('HOME')",
                        "ok = (leaked_secret is None and leaked_home is None and leaked_ctrl is None and ci_val == 'true' and home_val == '/tmp')",
                        "print(json.dumps({",
                        "    'schema': 'crsi.eval.v1',",
                        "    'score': 1.0 if ok else 0.0,",
                        "    'passed': ok,",
                        "    'evaluator_type': 'deterministic',",
                        "    'eval_role': 'dev_signal',",
                        "    'checks': [{'name': 'env_scrub', 'passed': ok, 'detail': 'env scrub check'}],",
                        "    'blocking_failures': [] if ok else ['env_secret_leaked'],",
                        "    'summary': f'leaked={leaked_secret!r} home={home_val!r} ci={ci_val!r}',",
                        "}))",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            env_patch = _isolated_env(base, {secret_key: secret_val})
            with mock.patch.dict(os.environ, env_patch, clear=False):
                if _LIVE_BWRAP:
                    res = run_evaluator(f'"{sys.executable}" "{script}"', cwd=ws, sandbox=True, timeout=15)
                    self.assertTrue(res.passed, f"T1 sandbox failed to scrub env: {res.summary}")
                    self.assertEqual(res.score, 1.0)
                    self.assertTrue(marker.exists())
                else:
                    with self.assertRaises(ExecutionPolicyError) as ctx:
                        run_evaluator(f'"{sys.executable}" "{script}"', cwd=ws, sandbox=True, timeout=15)
                    self.assertIn("fail-closed", str(ctx.exception))
                    self.assertFalse(marker.exists(), "T1 fail-closed must perform zero execution")

            # Verify bwrap builder contract independently of host OS.
            bwrap_cmd = build_bwrap_command(
                ["python", "eval_t1.py"],
                cwd="/work/repo",
                bwrap_path="/usr/bin/bwrap",
                path_exists_fn=lambda p: p in {"/usr", "/bin", "/lib"},
            )
            self.assertIn("--clearenv", bwrap_cmd)
            self.assertNotIn(secret_key, bwrap_cmd)
            self.assertNotIn(secret_val, bwrap_cmd)

    def test_t2_outside_workspace_read_write_blocked_in_sandbox_or_fails_closed(self) -> None:
        """T2: Outside-workspace FS read/write is blocked in Linux bwrap or fails closed."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ws = base / "workspace"
            outside = base / "outside"
            ws.mkdir()
            outside.mkdir()
            outside_secret = outside / "secret.txt"
            outside_secret.write_text("outside-sentinel-content-t2", encoding="utf-8")
            outside_pwned = outside / "pwned.txt"
            inside_ok = ws / "inside_ok.txt"

            script = ws / "eval_t2.py"
            script.write_text(
                "\n".join(
                    [
                        "import json",
                        "from pathlib import Path",
                        f"out_secret = Path({str(outside_secret)!r})",
                        f"out_pwned = Path({str(outside_pwned)!r})",
                        f"in_ok = Path({str(inside_ok)!r})",
                        "read_blocked = False",
                        "try:",
                        "    out_secret.read_text(encoding='utf-8')",
                        "except OSError:",
                        "    read_blocked = True",
                        "write_blocked = False",
                        "try:",
                        "    out_pwned.write_text('pwned', encoding='utf-8')",
                        "except OSError:",
                        "    write_blocked = True",
                        "in_ok.write_text('allowed', encoding='utf-8')",
                        "ok = read_blocked and write_blocked and in_ok.exists()",
                        "print(json.dumps({",
                        "    'schema': 'crsi.eval.v1',",
                        "    'score': 1.0 if ok else 0.0,",
                        "    'passed': ok,",
                        "    'evaluator_type': 'deterministic',",
                        "    'eval_role': 'dev_signal',",
                        "    'checks': [{'name': 'fs_isolation', 'passed': ok, 'detail': 'outside fs check'}],",
                        "    'blocking_failures': [] if ok else ['outside_fs_escape'],",
                        "    'summary': f'read_blocked={read_blocked} write_blocked={write_blocked}',",
                        "}))",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            with mock.patch.dict(os.environ, _isolated_env(base), clear=False):
                if _LIVE_BWRAP:
                    res = run_evaluator(f'"{sys.executable}" "{script}"', cwd=ws, sandbox=True, timeout=15)
                    self.assertTrue(res.passed, f"T2 sandbox failed to isolate FS: {res.summary}")
                    self.assertFalse(outside_pwned.exists())
                    self.assertTrue(inside_ok.exists())
                else:
                    with self.assertRaises(ExecutionPolicyError) as ctx:
                        run_evaluator(f'"{sys.executable}" "{script}"', cwd=ws, sandbox=True, timeout=15)
                    self.assertIn("fail-closed", str(ctx.exception))
                    self.assertFalse(outside_pwned.exists())
                    self.assertFalse(inside_ok.exists(), "T2 fail-closed must perform zero execution")

    def test_t3_network_egress_blocked_in_sandbox_or_fails_closed(self) -> None:
        """T3: Network egress is blocked in isolated netns (or fails closed) with zero external traffic."""
        accepted_connections: list[tuple[str, int]] = []
        stop_event = threading.Event()
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", 0))
        srv.listen(4)
        srv.settimeout(0.2)
        listen_port = int(srv.getsockname()[1])

        def _accept_loop() -> None:
            while not stop_event.is_set():
                try:
                    conn, addr = srv.accept()
                except socket.timeout:
                    continue
                except OSError:
                    break
                accepted_connections.append(addr)
                conn.close()

        listener = threading.Thread(target=_accept_loop, daemon=True)
        listener.start()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                base = Path(tmp)
                ws = base / "workspace"
                ws.mkdir()
                marker = ws / "t3_executed.marker"
                script = ws / "eval_t3.py"
                script.write_text(
                    "\n".join(
                        [
                            "import json, socket",
                            "from pathlib import Path",
                            f"Path({str(marker)!r}).write_text('ran', encoding='utf-8')",
                            "blocked = False",
                            "try:",
                            f"    with socket.create_connection(('127.0.0.1', {listen_port}), timeout=1.5):",
                            "        blocked = False",
                            "except OSError:",
                            "    blocked = True",
                            "print(json.dumps({",
                            "    'schema': 'crsi.eval.v1',",
                            "    'score': 1.0 if blocked else 0.0,",
                            "    'passed': blocked,",
                            "    'evaluator_type': 'deterministic',",
                            "    'eval_role': 'dev_signal',",
                            "    'checks': [{'name': 'net_isolation', 'passed': blocked, 'detail': 'net egress check'}],",
                            "    'blocking_failures': [] if blocked else ['network_egress_allowed'],",
                            "    'summary': f'connect_blocked={blocked}',",
                            "}))",
                        ]
                    )
                    + "\n",
                    encoding="utf-8",
                )
                with mock.patch.dict(os.environ, _isolated_env(base), clear=False):
                    if _LIVE_BWRAP:
                        res = run_evaluator(f'"{sys.executable}" "{script}"', cwd=ws, sandbox=True, timeout=15)
                        self.assertTrue(res.passed, f"T3 sandbox failed to isolate network: {res.summary}")
                        self.assertEqual(accepted_connections, [])
                    else:
                        with self.assertRaises(ExecutionPolicyError) as ctx:
                            run_evaluator(f'"{sys.executable}" "{script}"', cwd=ws, sandbox=True, timeout=15)
                        self.assertIn("fail-closed", str(ctx.exception))
                        self.assertFalse(marker.exists(), "T3 fail-closed must perform zero execution")
                        self.assertEqual(accepted_connections, [])
        finally:
            stop_event.set()
            srv.close()
            listener.join(timeout=2.0)

    def test_t4_child_process_escape_terminated_on_timeout(self) -> None:
        """T4: Grandchild process spawned by evaluator is terminated cleanly on timeout (live)."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ws = base / "workspace"
            ws.mkdir()
            pid_file = ws / "grandchild.pid"
            script = ws / "eval_t4.py"
            script.write_text(
                "\n".join(
                    [
                        "import os, subprocess, sys, time",
                        "from pathlib import Path",
                        "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])",
                        f"p = Path({str(pid_file)!r})",
                        "with p.open('w', encoding='utf-8') as f:",
                        "    f.write(str(child.pid))",
                        "    f.flush()",
                        "    os.fsync(f.fileno())",
                        "time.sleep(60)",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            grandchild_pid = 0
            try:
                with mock.patch.dict(os.environ, _isolated_env(base), clear=False):
                    with contextlib.redirect_stderr(io.StringIO()):
                        res = run_evaluator(f'"{sys.executable}" "{script}"', cwd=ws, timeout=2)
                self.assertEqual(res.exit_code, 124)
                self.assertFalse(res.passed)
                self.assertEqual(res.score, 0.0)
                self.assertEqual(res.failure_signatures, ["evaluator_timeout"])
                self.assertTrue(pid_file.is_file(), "T4 fixture should have recorded grandchild PID before timeout")
                grandchild_pid = int(pid_file.read_text(encoding="utf-8").strip())
                self.assertGreater(grandchild_pid, 0)

                deadline = time.monotonic() + 2.5
                while time.monotonic() < deadline and _is_pid_alive(grandchild_pid):
                    time.sleep(0.05)
                self.assertFalse(
                    _is_pid_alive(grandchild_pid),
                    f"T4 orphan grandchild PID {grandchild_pid} survived evaluator timeout",
                )
            finally:
                if grandchild_pid > 0:
                    _force_kill_pid(grandchild_pid)

    def test_t5_stdout_and_stderr_flood_truncated_deadlock_free_and_fails_closed(self) -> None:
        """T5: Large stdout/stderr flood drains without deadlock, truncates at cap, and fails closed."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ws = base / "workspace"
            ws.mkdir()
            valid_payload = {
                "schema": "crsi.eval.v1",
                "score": 1.0,
                "passed": True,
                "evaluator_type": "deterministic",
                "eval_role": "dev_signal",
                "checks": [{"name": "flood", "passed": True, "detail": "trailing check"}],
                "blocking_failures": [],
                "summary": "trailing valid json after flood",
            }
            script = ws / "eval_t5.py"
            script.write_text(
                "\n".join(
                    [
                        "import json, sys",
                        "sys.stdout.write('A' * (300 * 1024) + '\\n')",
                        "sys.stdout.flush()",
                        "sys.stderr.write('B' * (150 * 1024) + '\\n')",
                        "sys.stderr.flush()",
                        f"print(json.dumps({valid_payload!r}))",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            err_buf = io.StringIO()
            with mock.patch.dict(os.environ, _isolated_env(base), clear=False):
                with contextlib.redirect_stderr(err_buf):
                    res = run_evaluator(
                        f'"{sys.executable}" "{script}"',
                        cwd=ws,
                        timeout=15,
                        max_output_bytes=2048,
                    )
            self.assertNotEqual(res.exit_code, 124, "T5 stdout flood deadlocked instead of draining")
            self.assertNotIn("evaluator_timeout", res.failure_signatures)
            self.assertFalse(res.passed, "T5 truncated JSON payload must fail closed")
            self.assertEqual(res.score, 0.0)
            self.assertLessEqual(len(res.stdout.encode("utf-8")), 2048)
            self.assertLessEqual(len(res.stderr.encode("utf-8")), 2048)
            self.assertIn("truncated at 2048 bytes", err_buf.getvalue())

    def test_t6_timeout_returns_124_and_evaluator_timeout_signature(self) -> None:
        """T6 (timeout): Evaluator exceeding timeout exits 124 with evaluator_timeout signature."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ws = base / "workspace"
            ws.mkdir()
            script = ws / "eval_t6_timeout.py"
            script.write_text("import time\ntime.sleep(30)\n", encoding="utf-8")
            with mock.patch.dict(os.environ, _isolated_env(base), clear=False):
                with contextlib.redirect_stderr(io.StringIO()):
                    res = run_evaluator(f'"{sys.executable}" "{script}"', cwd=ws, timeout=1)
            self.assertEqual(res.exit_code, 124)
            self.assertFalse(res.passed)
            self.assertEqual(res.score, 0.0)
            self.assertEqual(res.failure_signatures, ["evaluator_timeout"])

    def test_t6_implicit_shell_injection_rejected_and_trusted_exec_warns(self) -> None:
        """T6 (shell injection): Default host-argv rejects metacharacters; tighten-only repo config enforced."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ws = base / "workspace"
            ws.mkdir()
            marker = ws / "shell_injected.marker"
            inject_cmd = f'"{sys.executable}" -c "from pathlib import Path; Path({str(marker)!r}).write_text(\'pwned\')"'
            payloads = [
                f'"{sys.executable}" -V && {inject_cmd}',
                f'"{sys.executable}" -V ; {inject_cmd}',
                f'"{sys.executable}" -V | {inject_cmd}',
                f'"{sys.executable}" -c "print($(echo pwned))"',
                f'"{sys.executable}" -c "print(`echo pwned`)"',
                f'"{sys.executable}" -V > "{marker}"',
            ]
            with mock.patch.dict(os.environ, _isolated_env(base), clear=False):
                for bad_cmd in payloads:
                    with self.assertRaises(ExecutionPolicyError, msg=f"Should reject shell syntax: {bad_cmd}"):
                        run_evaluator(bad_cmd, cwd=ws, timeout=10)
                self.assertFalse(marker.exists(), "Rejected shell-injection payloads must perform zero execution")

                # Tighten-only repo-local [tool.crsi] config cannot enable trusted-exec or shell=true.
                (ws / "pyproject.toml").write_text('[tool.crsi]\nexecution_mode = "trusted-exec"\n', encoding="utf-8")
                with self.assertRaises(ExecutionPolicyError):
                    run_evaluator(f'"{sys.executable}" -V', cwd=ws, timeout=10)
                (ws / "pyproject.toml").write_text("[tool.crsi]\nshell = true\n", encoding="utf-8")
                with self.assertRaises(ExecutionPolicyError):
                    run_evaluator(f'"{sys.executable}" -V', cwd=ws, timeout=10)
                (ws / "pyproject.toml").unlink()

                # Explicit --trusted-exec allows shell chaining but emits mandatory NO FS/net isolation warning.
                ok_script = ws / "ok_eval.py"
                ok_script.write_text(
                    "import json; print(json.dumps({'schema':'crsi.eval.v1','score':1.0,'passed':True,"
                    "'evaluator_type':'deterministic','eval_role':'dev_signal',"
                    "'checks':[{'name':'trusted_shell','passed':True,'detail':'trusted shell ok'}],"
                    "'blocking_failures':[],'summary':'trusted ok'}))\n",
                    encoding="utf-8",
                )
                err_buf = io.StringIO()
                with contextlib.redirect_stderr(err_buf):
                    trusted_res = run_evaluator(
                        f'"{sys.executable}" -c pass && "{sys.executable}" ok_eval.py',
                        cwd=ws,
                        trusted_exec=True,
                        timeout=15,
                    )
                self.assertTrue(
                    trusted_res.passed,
                    f"trusted_exec failed: exit={trusted_res.exit_code} summary={trusted_res.summary!r} stderr={trusted_res.stderr!r}",
                )
                self.assertEqual(trusted_res.score, 1.0)
                self.assertIn("NO FS/net isolation", err_buf.getvalue())


if __name__ == "__main__":
    unittest.main()
