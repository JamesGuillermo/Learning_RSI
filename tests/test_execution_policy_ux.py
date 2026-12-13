"""Focused unit tests for Plan 2 Phase 2.2: Explicit Trusted-Mode UX & Safe argv Default."""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from crsi_kit.events import EVENTS_FILENAME
from crsi_kit.git_isolation import (
    create_worktree_session,
    evaluate_worktree_session,
    get_worktree_status,
)
from crsi_kit.loop_cli import _build_cli, main as loop_cli_main
from crsi_kit.loop_runner import (
    EXECUTION_MODE_HOST_ARGV,
    EXECUTION_MODE_SANDBOX,
    EXECUTION_MODE_TRUSTED,
    ExecutionPolicyError,
    evaluate_and_select,
    get_snapshot_status,
    resolve_execution_policy,
    run_evaluator,
    snapshot_baseline,
)
from crsi_kit.sandbox_adapter import SandboxProbeResult
from tests._test_isolation import IsolatedCRSITestCase


_STRICT_PASS_SCRIPT = (
    "import json\n"
    "print(json.dumps({\n"
    "    'schema': 'crsi.eval.v1',\n"
    "    'score': 1.0,\n"
    "    'passed': True,\n"
    "    'evaluator_type': 'deterministic',\n"
    "    'eval_role': 'dev_signal',\n"
    "    'checks': [{'name': 'unit', 'passed': True, 'detail': 'ok', 'blocking': False}],\n"
    "    'blocking_failures': [],\n"
    "    'summary': '1/1 checks passed',\n"
    "}))\n"
)


class TestExecutionPolicyUX(IsolatedCRSITestCase):
    def _make_project(self) -> Path:
        root = Path(tempfile.mkdtemp(prefix="crsi_p22_"))
        self.addCleanup(lambda: __import__("shutil").rmtree(root, ignore_errors=True))
        (root / "target.py").write_text("VALUE = 1\n", encoding="utf-8")
        (root / "eval_ok.py").write_text(_STRICT_PASS_SCRIPT, encoding="utf-8")
        return root

    def _init_git_repo(self, root: Path) -> None:
        subprocess.run(["git", "init"], cwd=str(root), check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=str(root), check=True, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test User"], cwd=str(root), check=True, capture_output=True)
        subprocess.run(["git", "add", "."], cwd=str(root), check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "initial"], cwd=str(root), check=True, capture_output=True)

    def test_host_argv_default_uses_shell_false_and_emits_banner(self) -> None:
        root = self._make_project()
        eval_cmd = f'"{sys.executable}" eval_ok.py'
        stderr_buf = io.StringIO()
        real_popen = subprocess.Popen
        recorded_calls: list[tuple[object, bool]] = []

        def spy_popen(args, *p_args, **p_kwargs):
            recorded_calls.append((args, bool(p_kwargs.get("shell", False))))
            return real_popen(args, *p_args, **p_kwargs)

        with mock.patch("crsi_kit.loop_runner.subprocess.Popen", side_effect=spy_popen):
            with contextlib.redirect_stderr(stderr_buf):
                res = run_evaluator(eval_cmd, root)

        self.assertEqual(res.exit_code, 0)
        self.assertEqual(res.score, 1.0)
        self.assertTrue(res.passed)
        self.assertEqual(len(recorded_calls), 1)
        popen_args, used_shell = recorded_calls[0]
        self.assertFalse(used_shell, "Default host-argv must invoke subprocess.Popen with shell=False")
        self.assertIsInstance(popen_args, list)
        self.assertIn("NO FS/net isolation", stderr_buf.getvalue())
        self.assertIn("host-argv", stderr_buf.getvalue())

    def test_quoted_semicolon_in_python_c_allowed_under_host_argv(self) -> None:
        root = self._make_project()
        code = (
            "import json; print(json.dumps({'schema':'crsi.eval.v1','score':1.0,'passed':True,"
            "'evaluator_type':'deterministic','eval_role':'dev_signal',"
            "'checks':[{'name':'inline','passed':True,'detail':'ok','blocking':False}],"
            "'blocking_failures':[],'summary':'inline ok'}))"
        )
        # Semicolon is inside double quotes -> valid argv argument, NOT shell chaining.
        eval_cmd = f'"{sys.executable}" -c "{code}"'
        stderr_buf = io.StringIO()
        with contextlib.redirect_stderr(stderr_buf):
            res = run_evaluator(eval_cmd, root)
        self.assertEqual(res.exit_code, 0)
        self.assertEqual(res.score, 1.0)
        self.assertIn("NO FS/net isolation", stderr_buf.getvalue())

    def test_unquoted_shell_metacharacters_rejected_in_host_argv_zero_exec(self) -> None:
        root = self._make_project()
        marker = root / "pwned.txt"
        bad_cmds = [
            f'"{sys.executable}" eval_ok.py && "{sys.executable}" -c "open(\'pwned.txt\',\'w\').write(\'x\')"',
            f'"{sys.executable}" eval_ok.py ; echo hi',
            f'"{sys.executable}" eval_ok.py | cat',
            f'"{sys.executable}" eval_ok.py > out.txt',
            f'"{sys.executable}" -c "print(1)" || echo fallback',
            'echo $(whoami)',
            'echo `whoami`',
        ]
        with mock.patch("crsi_kit.loop_runner.subprocess.Popen") as mocked_popen:
            for cmd in bad_cmds:
                with self.subTest(cmd=cmd):
                    with self.assertRaises(ExecutionPolicyError) as ctx:
                        run_evaluator(cmd, root)
                    self.assertIn("--trusted-exec", str(ctx.exception))
            mocked_popen.assert_not_called()
        self.assertFalse(marker.exists())

    def test_trusted_exec_allows_shell_metacharacters_with_visible_warning(self) -> None:
        root = self._make_project()
        eval_cmd = f'"{sys.executable}" -c "import sys; sys.exit(0)" && "{sys.executable}" eval_ok.py'
        stderr_buf = io.StringIO()
        with contextlib.redirect_stderr(stderr_buf):
            res = run_evaluator(eval_cmd, root, trusted_exec=True)
        self.assertEqual(res.exit_code, 0)
        self.assertEqual(res.score, 1.0)
        stderr_txt = stderr_buf.getvalue()
        self.assertIn("trusted-exec", stderr_txt)
        self.assertIn("NO FS/net isolation", stderr_txt)

    def test_mutually_exclusive_flags_in_cli_and_api(self) -> None:
        with self.assertRaises(ExecutionPolicyError):
            resolve_execution_policy(trusted_exec=True, sandbox=True)

        parser = _build_cli()
        for argv in (
            ["snapshot", "--target", "target.py", "--trusted-exec", "--sandbox"],
            [
                "evaluate",
                "--problem-id",
                "P1",
                "--model",
                "m",
                "--rationale",
                "r",
                "--predicted",
                "p",
                "--trusted-exec",
                "--sandbox",
            ],
            ["worktree", "start", "--trusted-exec", "--sandbox"],
            [
                "worktree",
                "evaluate",
                "--problem-id",
                "P1",
                "--model",
                "m",
                "--rationale",
                "r",
                "--predicted",
                "p",
                "--trusted-exec",
                "--sandbox",
            ],
            ["baseline", "--target", "target.py", "--eval-cmd", "python eval.py", "--model", "m", "--trusted-exec", "--sandbox"],
        ):
            with self.subTest(argv=argv):
                err_buf = io.StringIO()
                with contextlib.redirect_stderr(err_buf):
                    with self.assertRaises(SystemExit) as ctx:
                        parser.parse_args(argv)
                self.assertEqual(ctx.exception.code, 2)

    def test_sandbox_fails_closed_with_zero_subprocess_and_no_downgrade(self) -> None:
        root = self._make_project()
        eval_cmd = f'"{sys.executable}" eval_ok.py'
        no_sandbox = SandboxProbeResult(available=False, backend=None, reason="simulated unavailable sandbox backend")
        with (
            mock.patch("crsi_kit.sandbox_adapter.probe_sandbox", return_value=no_sandbox),
            mock.patch("crsi_kit.loop_runner.subprocess.Popen") as mocked_popen,
        ):
            with self.assertRaises(ExecutionPolicyError) as ctx:
                run_evaluator(eval_cmd, root, sandbox=True)
            self.assertIn("fail-closed", str(ctx.exception).lower())
            self.assertIn("downgrade", str(ctx.exception).lower())

            with self.assertRaises(ExecutionPolicyError):
                snapshot_baseline(root, ["target.py"], eval_cmd, sandbox=True)

            # CLI baseline --sandbox exits nonzero (2) cleanly with error on stderr
            out_buf = io.StringIO()
            err_buf = io.StringIO()
            with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
                rc = loop_cli_main(
                    [
                        "--project-dir",
                        str(root),
                        "baseline",
                        "--target",
                        "target.py",
                        "--eval-cmd",
                        eval_cmd,
                        "--model",
                        "test-model",
                        "--sandbox",
                    ]
                )
            self.assertEqual(rc, 2)
            self.assertIn("fail-closed", err_buf.getvalue().lower())
            mocked_popen.assert_not_called()

    def test_repo_config_tighten_only_precedence(self) -> None:
        root = self._make_project()
        eval_cmd = f'"{sys.executable}" eval_ok.py'

        # 1. Repo config requesting sandbox tightens default host-argv -> fails closed (zero subprocess)
        (root / "pyproject.toml").write_text('[tool.crsi]\nexecution_mode = "sandbox"\n', encoding="utf-8")
        policy = resolve_execution_policy(root)
        self.assertEqual(policy["execution_mode"], EXECUTION_MODE_SANDBOX)
        no_sandbox = SandboxProbeResult(available=False, backend=None, reason="simulated unavailable sandbox backend")
        with (
            mock.patch("crsi_kit.sandbox_adapter.probe_sandbox", return_value=no_sandbox),
            mock.patch("crsi_kit.loop_runner.subprocess.Popen") as mocked_popen,
        ):
            with self.assertRaises(ExecutionPolicyError):
                run_evaluator(eval_cmd, root)
            mocked_popen.assert_not_called()

        # 2. Repo config attempting to enable trusted-exec or shell=true is strictly forbidden
        for bad_toml in (
            '[tool.crsi]\nexecution_mode = "trusted-exec"\n',
            '[tool.crsi]\nexecution_mode = "trusted"\n',
            '[tool.crsi]\nexecution_mode = "shell"\n',
            '[tool.crsi]\nshell = true\n',
            '[tool.crsi]\ntrusted_exec = true\n',
        ):
            with self.subTest(toml=bad_toml.strip()):
                (root / "pyproject.toml").write_text(bad_toml, encoding="utf-8")
                with mock.patch("crsi_kit.loop_runner.subprocess.Popen") as mocked_popen:
                    with self.assertRaises(ExecutionPolicyError) as ctx:
                        run_evaluator(eval_cmd, root)
                    self.assertIn("tighten-only", str(ctx.exception).lower())
                    mocked_popen.assert_not_called()

    def test_snapshot_status_evaluate_and_events_record_execution_provenance(self) -> None:
        root = self._make_project()
        eval_cmd = f'"{sys.executable}" eval_ok.py'
        stderr_buf = io.StringIO()
        with contextlib.redirect_stderr(stderr_buf):
            snap = snapshot_baseline(root, ["target.py"], eval_cmd)
        self.assertEqual(snap["execution_mode"], EXECUTION_MODE_HOST_ARGV)
        self.assertIsNone(snap["sandbox_backend"])
        self.assertFalse(snap["isolation_guarantees"]["filesystem"])
        self.assertFalse(snap["isolation_guarantees"]["network"])
        self.assertIn("NO FS/net isolation", snap["execution_warning"])

        status = get_snapshot_status(root)
        self.assertEqual(status["execution_mode"], EXECUTION_MODE_HOST_ARGV)
        self.assertIn("NO FS/net isolation", status["execution_warning"])

        (root / "target.py").write_text("VALUE = 2\n", encoding="utf-8")
        with contextlib.redirect_stderr(stderr_buf):
            res = evaluate_and_select(
                root,
                problem_id="P22_PROVENANCE",
                model="test-model",
                rationale="verify execution provenance in snapshot evaluate",
                predicted_outcome="accepted with provenance",
                gate="no-regress",
                global_log=False,
            )
        self.assertEqual(res["verdict"], "Accepted")
        self.assertEqual(res["execution_mode"], EXECUTION_MODE_HOST_ARGV)
        self.assertIsNone(res["sandbox_backend"])
        self.assertIn("NO FS/net isolation", res["execution_warning"])

        events_path = root / EVENTS_FILENAME
        self.assertTrue(events_path.is_file())
        events = [json.loads(ln) for ln in events_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        eval_events = [e for e in events if e.get("event_type") in ("snapshot_created", "eval_started", "eval_finished")]
        self.assertGreaterEqual(len(eval_events), 3)
        for ev in eval_events:
            data = ev.get("data") or {}
            self.assertEqual(data.get("execution_mode"), EXECUTION_MODE_HOST_ARGV)
            self.assertIn("NO FS/net isolation", str(data.get("execution_warning") or ""))

    def test_worktree_execution_provenance_and_sandbox_fail_closed(self) -> None:
        root = self._make_project()
        self._init_git_repo(root)
        eval_cmd = f'"{sys.executable}" eval_ok.py'

        # worktree start --sandbox fails closed before creating any worktree
        no_sandbox = SandboxProbeResult(available=False, backend=None, reason="simulated unavailable sandbox backend")
        with mock.patch("crsi_kit.sandbox_adapter.probe_sandbox", return_value=no_sandbox):
            with self.assertRaises(ExecutionPolicyError):
                create_worktree_session(root, eval_cmd, sandbox=True)
        self.assertFalse((root / ".crsi_worktrees").exists())

        stderr_buf = io.StringIO()
        with contextlib.redirect_stderr(stderr_buf):
            wt = create_worktree_session(root, eval_cmd, trusted_exec=True)
        self.assertEqual(wt["execution_mode"], EXECUTION_MODE_TRUSTED)
        self.assertIn("NO FS/net isolation", wt["execution_warning"])

        wt_status = get_worktree_status(root)
        self.assertEqual(wt_status["execution_mode"], EXECUTION_MODE_TRUSTED)
        self.assertIn("NO FS/net isolation", wt_status["execution_warning"])

        wt_target = Path(wt["worktree_path"]) / "target.py"
        wt_target.write_text("VALUE = 3\n", encoding="utf-8")
        with contextlib.redirect_stderr(stderr_buf):
            wt_res = evaluate_worktree_session(
                root,
                problem_id="P22_WT_PROVENANCE",
                model="test-model",
                rationale="verify execution provenance in worktree evaluate",
                predicted_outcome="accepted with trusted-exec provenance",
                gate="no-regress",
                global_log=False,
            )
        self.assertEqual(wt_res["verdict"], "Accepted")
        self.assertEqual(wt_res["execution_mode"], EXECUTION_MODE_TRUSTED)
        self.assertIn("NO FS/net isolation", wt_res["execution_warning"])


if __name__ == "__main__":
    unittest.main()
