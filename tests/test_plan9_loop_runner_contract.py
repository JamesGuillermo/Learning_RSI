"""Plan 9 Phase 9.1 public contract characterization tests for crsi_kit.loop_runner.

Locks public imports/re-exports, CLI commands, gate resolution, timeouts/launch errors,
evaluator parsing, restore/cleanup ordering, event stream sequences, and SIM ledger
writes BEFORE Phases 9.2-9.4 decompose loop_runner.py.
"""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import crsi_kit.loop_runner as lr
from crsi_kit.events import EVENTS_FILENAME
from tests._test_isolation import IsolatedCRSITestCase


def _py_cmd(script_rel: str) -> str:
    return f'"{sys.executable}" {script_rel}'


def _write_strict_eval_script(
    path: Path,
    *,
    score_expr: str = "1.0",
    passed_expr: str = "True",
    exit_code: int = 0,
    blocking_expr: str = "[]",
    summary: str = "strict ok",
    sleep_seconds: float = 0.0,
) -> None:
    sleep_line = f"import time; time.sleep({sleep_seconds})\n" if sleep_seconds > 0 else ""
    body = (
        "import json\n"
        f"{sleep_line}"
        f"score = {score_expr}\n"
        f"passed = {passed_expr}\n"
        f"blocking = {blocking_expr}\n"
        "print(json.dumps({\n"
        '  "schema": "crsi.eval.v1", "score": score, "passed": passed,\n'
        '  "evaluator_type": "deterministic", "eval_role": "dev_signal",\n'
        '  "checks": [{"name": "c1", "passed": bool(passed), "detail": "ok"}],\n'
        f'  "blocking_failures": blocking, "summary": {summary!r},\n'
        "}))\n"
        f"raise SystemExit({exit_code})\n"
    )
    path.write_text(body, encoding="utf-8")


def _read_events(project_root: Path) -> list[dict]:
    p = project_root / EVENTS_FILENAME
    if not p.exists():
        return []
    return [json.loads(ln) for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]


def _read_ledger(project_root: Path) -> dict:
    return json.loads((project_root / "sim_ledger.json").read_text(encoding="utf-8"))


class TestLoopRunnerPublicExports(IsolatedCRSITestCase):
    """Characterize every public symbol and compatibility re-export on crsi_kit.loop_runner."""

    def test_public_symbols_and_constants_are_exported(self) -> None:
        expected = (
            "STATE_FILENAME", "BACKUP_DIRNAME", "VALID_GATES",
            "DEFAULT_TIMEOUT_SECONDS", "DEFAULT_FAST_TIMEOUT_SECONDS",
            "MANIFEST_SKIP_DIRS", "MANIFEST_SKIP_FILES", "MANIFEST_HASH_MAX_BYTES",
            "EXECUTION_MODE_HOST_ARGV", "EXECUTION_MODE_TRUSTED", "EXECUTION_MODE_SANDBOX",
            "VALID_EXECUTION_MODES", "ExecutionPolicyError", "resolve_execution_policy",
            "EvalResult", "parse_eval_output", "LEGACY_EVAL_DEPRECATION_WARNING",
            "run_evaluator", "snapshot_baseline", "evaluate_and_select",
            "run_cycle", "get_snapshot_status", "abort_snapshot", "_build_cli", "main",
        )
        for name in expected:
            self.assertTrue(hasattr(lr, name), f"Missing export on crsi_kit.loop_runner: {name}")
        self.assertEqual(lr.STATE_FILENAME, ".crsi_state.json")
        self.assertEqual(lr.BACKUP_DIRNAME, ".crsi_backups")
        self.assertEqual(lr.VALID_GATES, ("auto", "improve", "no-regress"))
        self.assertEqual(lr.DEFAULT_TIMEOUT_SECONDS, 300)
        self.assertEqual(lr.DEFAULT_FAST_TIMEOUT_SECONDS, 30)


class TestLoopRunnerGatesAndParsing(IsolatedCRSITestCase):
    """Characterize gate resolution, evaluator parsing re-exports, and timeout/launch contracts."""

    def test_resolve_gate_matrix(self) -> None:
        self.assertEqual(lr._resolve_gate("auto", False, 1.0, 0), "no-regress")
        self.assertEqual(lr._resolve_gate("auto", False, 0.75, 0), "improve")
        self.assertEqual(lr._resolve_gate("auto", False, 1.0, 1), "improve")
        self.assertEqual(lr._resolve_gate("improve", False, 1.0, 0), "improve")
        self.assertEqual(lr._resolve_gate("no-regress", False, 0.2, 1), "no-regress")
        self.assertEqual(lr._resolve_gate("improve", True, 0.2, 0), "no-regress")
        with self.assertRaises(ValueError):
            lr._resolve_gate("unknown-gate", False, 0.5, 0)

    def test_parse_eval_output_strict_and_legacy_via_loop_runner(self) -> None:
        strict_ok = json.dumps({
            "schema": "crsi.eval.v1", "score": 0.9, "passed": True,
            "evaluator_type": "deterministic", "eval_role": "dev_signal",
            "checks": [{"name": "unit", "passed": True, "detail": "9/10"}],
            "blocking_failures": [], "summary": "strict pass",
        })
        parsed = lr.parse_eval_output(strict_ok, "", 0)
        self.assertAlmostEqual(parsed.score, 0.9)
        self.assertTrue(parsed.passed)
        self.assertEqual(parsed.blocking_failures, [])

        # Strict mode fails closed when exit_code == 0 without crsi.eval.v1 JSON.
        missing = lr.parse_eval_output("plain text ok\n", "", 0)
        self.assertEqual(missing.score, 0.0)
        self.assertFalse(missing.passed)
        self.assertTrue(missing.blocking_failures)

        # Strict mode rejects llm_judge for deterministic gate.
        llm_payload = json.dumps({
            "schema": "crsi.eval.v1", "score": 1.0, "passed": True,
            "evaluator_type": "llm_judge", "eval_role": "dev_signal",
            "checks": [{"name": "judge", "passed": True, "detail": "ok"}],
            "blocking_failures": [], "summary": "judge ok",
        })
        rejected_llm = lr.parse_eval_output(llm_payload, "", 0, required_gate="deterministic")
        self.assertEqual(rejected_llm.score, 0.0)
        self.assertFalse(rejected_llm.passed)
        self.assertTrue(rejected_llm.blocking_failures)

        # Opt-in legacy mode parses CRSI_SCORE= with deprecation warning on stderr.
        err_buf = io.StringIO()
        with redirect_stderr(err_buf):
            legacy = lr.parse_eval_output("CRSI_SCORE=0.80\n", "", 0, legacy_eval=True)
        self.assertAlmostEqual(legacy.score, 0.80)
        self.assertTrue(legacy.legacy_eval)
        self.assertIn("deprecated", err_buf.getvalue().lower())

    def test_run_evaluator_timeout_and_launch_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_strict_eval_script(root / "slow_eval.py", sleep_seconds=5.0)
            timed_out = lr.run_evaluator(_py_cmd("slow_eval.py"), root, timeout=1)
            self.assertEqual(timed_out.exit_code, 124)
            self.assertEqual(timed_out.score, 0.0)
            self.assertIn("evaluator_timeout", timed_out.failure_signatures)
            self.assertIn("timed out", timed_out.summary.lower())

            missing_exec = lr.run_evaluator("definitely_missing_crsi_binary_xyz_12345 --version", root, timeout=5)
            self.assertEqual(missing_exec.exit_code, 127)
            self.assertEqual(missing_exec.score, 0.0)
            self.assertFalse(missing_exec.passed)
            self.assertIn("evaluator_exec_error", missing_exec.blocking_failures)
            self.assertIn("evaluator_exec_error", missing_exec.failure_signatures)


class TestLoopRunnerCLIEventsRestoreAndLedger(IsolatedCRSITestCase):
    """Characterize CLI commands, restore order, event streams, and SIM ledger writes."""

    def _run_cli(self, argv: list[str]) -> tuple[int, str, str]:
        out_buf, err_buf = io.StringIO(), io.StringIO()
        with redirect_stdout(out_buf), redirect_stderr(err_buf):
            code = lr.main(argv)
        return code, out_buf.getvalue(), err_buf.getvalue()

    def test_cli_baseline_snapshot_status_abort_cache_and_policy_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "app.py"
            target.write_text("VALUE = 1\n", encoding="utf-8")
            _write_strict_eval_script(root / "eval_check.py", score_expr="0.5", passed_expr="True", summary="half ok")

            code, out, _ = self._run_cli([
                "--project-dir", str(root), "baseline",
                "--target", "app.py", "--eval-cmd", _py_cmd("eval_check.py"),
                "--problem-id", "P9_BASE", "--model", "test-model",
            ])
            self.assertEqual(code, 0)
            base_payload = json.loads(out)
            self.assertEqual(base_payload["verdict"], "Baseline")
            self.assertEqual(base_payload["execution_mode"], lr.EXECUTION_MODE_HOST_ARGV)
            self.assertEqual(_read_ledger(root)["entries"][0]["verdict"], "Baseline")

            code, out, _ = self._run_cli([
                "--project-dir", str(root), "snapshot",
                "--target", "app.py", "--eval-cmd", _py_cmd("eval_check.py"),
            ])
            self.assertEqual(code, 0)
            snap_payload = json.loads(out)
            self.assertNotIn("manifest", snap_payload)
            self.assertGreaterEqual(snap_payload["tracked_files"], 1)
            self.assertAlmostEqual(snap_payload["baseline_score"], 0.5)

            code, out, _ = self._run_cli(["--project-dir", str(root), "status"])
            self.assertEqual(code, 0)
            status_payload = json.loads(out)
            self.assertTrue(status_payload["active"])
            self.assertTrue(status_payload["controller_verified"])
            self.assertEqual(status_payload["targets"], ["app.py"])

            target.write_text("VALUE = 999\n", encoding="utf-8")
            code, out, _ = self._run_cli(["--project-dir", str(root), "abort"])
            self.assertEqual(code, 0)
            abort_payload = json.loads(out)
            self.assertTrue(abort_payload["aborted"])
            self.assertEqual(abort_payload["restored"], ["app.py"])
            self.assertEqual(target.read_text(encoding="utf-8"), "VALUE = 1\n")

            code, out, _ = self._run_cli(["--project-dir", str(root), "abort"])
            self.assertEqual(code, 0)
            self.assertFalse(json.loads(out)["aborted"])

            for action in ("status", "clear"):
                code, out, _ = self._run_cli(["--project-dir", str(root), "cache", action])
                self.assertEqual(code, 0)
                self.assertIsInstance(json.loads(out), dict)

            code, _, err = self._run_cli([
                "--project-dir", str(root), "snapshot",
                "--target", "app.py", "--eval-cmd", "echo a && echo b",
            ])
            self.assertEqual(code, 2)
            self.assertIn("ERROR:", err)

    def test_accepted_cycle_events_and_ledger_contract(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "app.py"
            target.write_text("SCORE = 0.5\n", encoding="utf-8")
            (root / "eval_score.py").write_text(
                "import json\n"
                "ns = {}; exec(open('app.py', encoding='utf-8').read(), ns)\n"
                "s = float(ns['SCORE'])\n"
                "print(json.dumps({\n"
                "  'schema': 'crsi.eval.v1', 'score': s, 'passed': True,\n"
                "  'evaluator_type': 'deterministic', 'eval_role': 'dev_signal',\n"
                "  'checks': [{'name': 'score', 'passed': True, 'detail': f'{s:.2f}'}],\n"
                "  'blocking_failures': [], 'summary': f'score={s:.2f}'\n"
                "}))\n",
                encoding="utf-8",
            )
            lr.snapshot_baseline(root, ["app.py"], _py_cmd("eval_score.py"))
            target.write_text("SCORE = 1.0\n", encoding="utf-8")
            res = lr.evaluate_and_select(
                project_dir=root, problem_id="P9_ACCEPT", model="test-model",
                rationale="Raise SCORE from 0.5 to 1.0", predicted_outcome="Score improves to 1.0",
                global_log=False,
            )
            self.assertEqual(res["verdict"], "Accepted")
            self.assertEqual(res["gate"], "improve")
            self.assertFalse(res["reverted"])
            self.assertAlmostEqual(res["score_delta"], 0.5)

            events = [(e["stage"], e["event_type"]) for e in _read_events(root)]
            self.assertEqual(events, [
                ("snapshot", "snapshot_created"),
                ("edit_diff", "diff_captured"),
                ("evaluate", "eval_started"),
                ("evaluate", "eval_finished"),
                ("decision", "accepted"),
            ])
            entry = _read_ledger(root)["entries"][-1]
            self.assertEqual(entry["verdict"], "Accepted")
            self.assertEqual(entry["gate"], "improve")
            self.assertFalse(entry["reverted"])
            self.assertEqual(entry["eval_exit_code"], 0)
            self.assertEqual(entry["files_changed"], 1)
            self.assertEqual(entry["blocking_failures"], [])

    def test_rejected_restore_order_unexpected_cleanup_and_timeout_revert(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "app.py"
            target.write_text("MODE = 'ok'\n", encoding="utf-8")
            (root / "eval_mode.py").write_text(
                "import json, time\n"
                "ns = {}; exec(open('app.py', encoding='utf-8').read(), ns)\n"
                "m = ns['MODE']\n"
                "if m == 'sleep': time.sleep(5)\n"
                "ok = (m == 'ok')\n"
                "print(json.dumps({\n"
                "  'schema': 'crsi.eval.v1', 'score': 1.0 if ok else 0.0, 'passed': ok,\n"
                "  'evaluator_type': 'deterministic', 'eval_role': 'dev_signal',\n"
                "  'checks': [{'name': 'mode', 'passed': ok, 'detail': m}],\n"
                "  'blocking_failures': [] if ok else ['mode_broken'], 'summary': f'mode={m}'\n"
                "}))\n"
                "raise SystemExit(0 if ok else 1)\n",
                encoding="utf-8",
            )

            lr.snapshot_baseline(root, ["app.py"], _py_cmd("eval_mode.py"))
            target.write_text("MODE = 'bad'\n", encoding="utf-8")
            stray = root / "stray_artifact.txt"
            stray.write_text("untracked\n", encoding="utf-8")

            call_order: list[str] = []
            orig_restore = lr._restore_targets
            orig_clean_created = lr._cleanup_unexpected_created_files
            orig_clean_snap = lr._cleanup_snapshot

            def spy_restore(*a, **kw):
                call_order.append("_restore_targets")
                return orig_restore(*a, **kw)

            def spy_clean_created(*a, **kw):
                call_order.append("_cleanup_unexpected_created_files")
                return orig_clean_created(*a, **kw)

            def spy_clean_snap(*a, **kw):
                call_order.append("_cleanup_snapshot")
                return orig_clean_snap(*a, **kw)

            with (
                patch.object(lr, "_restore_targets", side_effect=spy_restore),
                patch.object(lr, "_cleanup_unexpected_created_files", side_effect=spy_clean_created),
                patch.object(lr, "_cleanup_snapshot", side_effect=spy_clean_snap),
            ):
                res = lr.evaluate_and_select(
                    project_dir=root, problem_id="P9_REJECT_ORDER", model="test-model",
                    rationale="Break mode to verify restore order", predicted_outcome="Reject and restore",
                    cleanup_unexpected_created=True, global_log=False,
                )

            self.assertEqual(res["verdict"], "Rejected")
            self.assertTrue(res["reverted"])
            self.assertEqual(call_order, ["_restore_targets", "_cleanup_unexpected_created_files", "_cleanup_snapshot"])
            self.assertEqual(target.read_text(encoding="utf-8"), "MODE = 'ok'\n")
            self.assertFalse(stray.exists())
            self.assertEqual(res["recovery_summary"]["cleaned_created_files"], ["stray_artifact.txt"])

            lr.snapshot_baseline(root, ["app.py"], _py_cmd("eval_mode.py"), timeout=1)
            target.write_text("MODE = 'sleep'\n", encoding="utf-8")
            to_res = lr.evaluate_and_select(
                project_dir=root, problem_id="P9_TIMEOUT", model="test-model",
                rationale="Trigger candidate evaluator timeout", predicted_outcome="Times out and reverts",
                timeout=1, global_log=False,
            )
            self.assertEqual(to_res["verdict"], "Rejected")
            self.assertTrue(to_res["reverted"])
            self.assertEqual(target.read_text(encoding="utf-8"), "MODE = 'ok'\n")
            self.assertEqual(to_res["sim_entry"]["eval_exit_code"], 124)
            self.assertIn("evaluator_timeout", to_res["sim_entry"]["failure_signatures"])

    def test_fast_eval_short_circuit_tamper_and_run_cycle_exception_restore(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "app.py"
            target.write_text("OK = True\n", encoding="utf-8")
            script_body = (
                "import json\n"
                "ns = {}; exec(open('app.py', encoding='utf-8').read(), ns)\n"
                "ok = bool(ns['OK'])\n"
                "print(json.dumps({\n"
                "  'schema': 'crsi.eval.v1', 'score': 1.0 if ok else 0.0, 'passed': ok,\n"
                "  'evaluator_type': 'deterministic', 'eval_role': 'dev_signal',\n"
                "  'checks': [{'name': 'ok', 'passed': ok, 'detail': str(ok)}],\n"
                "  'blocking_failures': [] if ok else ['fast_fail'], 'summary': 'ok' if ok else 'bad'\n"
                "}))\n"
                "raise SystemExit(0 if ok else 1)\n"
            )
            (root / "fast_eval.py").write_text(script_body, encoding="utf-8")
            full_script = root / "full_eval.py"
            full_script.write_text(script_body, encoding="utf-8")

            # 1) Tier 1 fast-eval short-circuit
            lr.snapshot_baseline(root, ["app.py"], _py_cmd("full_eval.py"), fast_eval_cmd=_py_cmd("fast_eval.py"))
            target.write_text("OK = False\n", encoding="utf-8")
            short_res = lr.evaluate_and_select(
                project_dir=root, problem_id="P9_FAST_SHORT", model="test-model",
                rationale="Break fast check to trigger short-circuit", predicted_outcome="Short-circuits at Tier 1",
                global_log=False,
            )
            self.assertEqual(short_res["verdict"], "Rejected")
            self.assertTrue(short_res["short_circuited"])
            self.assertEqual(short_res["eval_tier"], "fast")
            self.assertTrue(short_res["reverted"])
            self.assertEqual(target.read_text(encoding="utf-8"), "OK = True\n")
            short_events = [(e["stage"], e["event_type"]) for e in _read_events(root)]
            self.assertIn(("evaluate", "fast_eval_started"), short_events)
            self.assertIn(("evaluate", "eval_short_circuited"), short_events)
            self.assertNotIn(("evaluate", "eval_started"), short_events)

            # 2) Evaluator tamper rejection
            (root / EVENTS_FILENAME).unlink(missing_ok=True)
            lr.snapshot_baseline(root, ["app.py"], _py_cmd("full_eval.py"))
            target.write_text("OK = False\n", encoding="utf-8")
            full_script.write_text(script_body + "# tampered\n", encoding="utf-8")
            tamper_res = lr.evaluate_and_select(
                project_dir=root, problem_id="P9_TAMPER", model="test-model",
                rationale="Attempt evaluator modification without allow_eval_change",
                predicted_outcome="Rejected as evaluator tamper", global_log=False,
            )
            self.assertEqual(tamper_res["verdict"], "Rejected")
            self.assertTrue(tamper_res["reverted"])
            self.assertIn("full_eval.py", tamper_res["evaluator_tampered"])
            self.assertIsNone(tamper_res["sim_entry"]["eval_exit_code"])
            self.assertIn("evaluator_tampered", tamper_res["sim_entry"]["blocking_failures"])
            self.assertEqual(target.read_text(encoding="utf-8"), "OK = True\n")
            self.assertEqual(
                [(e["stage"], e["event_type"]) for e in _read_events(root)],
                [
                    ("snapshot", "snapshot_created"),
                    ("edit_diff", "diff_captured"),
                    ("evaluate", "eval_tampered"),
                    ("decision", "rejected"),
                ],
            )

            # 3) run_cycle edit_fn exception restores target and cleans snapshot
            full_script.write_text(script_body, encoding="utf-8")

            def failing_edit() -> None:
                target.write_text("OK = False\n", encoding="utf-8")
                raise RuntimeError("edit exploded")

            with self.assertRaisesRegex(RuntimeError, "edit exploded"):
                lr.run_cycle(
                    project_dir=root, targets=["app.py"], eval_cmd=_py_cmd("full_eval.py"),
                    edit_fn=failing_edit, problem_id="P9_CYCLE_EXC", model="test-model",
                    rationale="Verify run_cycle restores on edit_fn error",
                    predicted_outcome="Restores original target", global_log=False,
                )
            self.assertEqual(target.read_text(encoding="utf-8"), "OK = True\n")
            self.assertFalse(lr.get_snapshot_status(root)["active"])


if __name__ == "__main__":
    unittest.main()
