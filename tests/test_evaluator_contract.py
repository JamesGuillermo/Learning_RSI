"""Tests for the strict crsi.eval.v1 evaluator contract and --legacy-eval opt-in (Phase 1.2).

Wires all specification test vectors from docs/EVALUATOR_CONTRACT.md directly to
crsi_kit.loop_runner.parse_eval_output() and crsi_kit.eval_contract.
"""

from __future__ import annotations

from contextlib import redirect_stderr
import io
import json
from pathlib import Path
from typing import Any
import unittest

from crsi_kit.eval_contract import (
    LEGACY_EVAL_DEPRECATION_WARNING,
    REQUIRED_FIELDS,
    SCHEMA_VERSION,
)
from crsi_kit.loop_runner import parse_eval_output

try:
    from tests._test_isolation import IsolatedCRSITestCase
except ImportError:
    from _test_isolation import IsolatedCRSITestCase


def _valid_passing_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "schema": SCHEMA_VERSION,
        "score": 1.0,
        "passed": True,
        "evaluator_type": "deterministic",
        "eval_role": "dev_signal",
        "checks": [
            {"name": "py_compile", "passed": True, "detail": "ok"},
            {"name": "privacy_hygiene", "passed": True, "detail": "ok", "blocking": True},
        ],
        "blocking_failures": [],
        "summary": "2/2 checks passed (score=1.000)",
    }
    payload.update(overrides)
    return payload


class TestEvaluatorContractSpec(IsolatedCRSITestCase):
    def test_contract_doc_covers_required_fields_and_migration_window(self) -> None:
        doc_path = Path(__file__).resolve().parent.parent / "docs" / "EVALUATOR_CONTRACT.md"
        self.assertTrue(doc_path.is_file(), "docs/EVALUATOR_CONTRACT.md must exist")
        text = doc_path.read_text(encoding="utf-8")
        for token in (
            SCHEMA_VERSION,
            "`score`",
            "`passed`",
            "`evaluator_type`",
            "`eval_role`",
            "`checks`",
            "`blocking_failures`",
            "`summary`",
            "--legacy-eval",
            "1 minor release",
            "llm_judge",
        ):
            self.assertIn(token, text)

    def test_valid_deterministic_passing_payloads(self) -> None:
        for role in ("dev_signal", "held_out"):
            payload = _valid_passing_payload(eval_role=role)
            res = parse_eval_output(json.dumps(payload), "", 0)
            self.assertEqual(res.score, 1.0)
            self.assertTrue(res.passed)
            self.assertEqual(res.blocking_failures, [])
            self.assertEqual(res.schema, SCHEMA_VERSION)
            self.assertEqual(res.evaluator_type, "deterministic")
            self.assertEqual(res.eval_role, role)
            self.assertFalse(res.legacy_eval)

    def test_valid_human_payload_requires_human_gate(self) -> None:
        payload = _valid_passing_payload(evaluator_type="human")
        res_det = parse_eval_output(json.dumps(payload), "", 0, required_gate="deterministic")
        self.assertEqual(res_det.score, 0.0)
        self.assertFalse(res_det.passed)
        self.assertIn("human_evaluator_requires_human_gate", res_det.blocking_failures)

        res_human = parse_eval_output(json.dumps(payload), "", 0, required_gate="human")
        self.assertEqual(res_human.score, 1.0)
        self.assertTrue(res_human.passed)
        self.assertEqual(res_human.blocking_failures, [])

    def test_rejects_absent_or_non_json_payload_even_on_exit_zero(self) -> None:
        for stdout in ("", "   \n", "All tests passed!", "CRSI_SCORE=1.0"):
            res = parse_eval_output(stdout, "", 0)
            self.assertEqual(res.score, 0.0, f"Must fail closed on {stdout!r}")
            self.assertFalse(res.passed)
            self.assertTrue(res.blocking_failures, f"Expected blocking_failures on {stdout!r}")

    def test_rejects_malformed_and_multiple_json_objects(self) -> None:
        valid = json.dumps(_valid_passing_payload())
        cases = [
            ("{not valid json", "invalid_eval_json"),
            ("[1, 2, 3]", "invalid_eval_json"),
            (f"{valid}\n{valid}", "multiple_json_objects"),
            (f"{valid} trailing text", "invalid_eval_json"),
            (f"log prefix\n{valid}", "invalid_eval_json"),
        ]
        for stdout, expected_reason in cases:
            res = parse_eval_output(stdout, "", 0)
            self.assertEqual(res.score, 0.0, f"Expected score=0.0 for {stdout[:40]!r}")
            self.assertFalse(res.passed)
            self.assertIn(expected_reason, res.blocking_failures)

    def test_rejects_non_finite_out_of_range_and_bool_scores(self) -> None:
        raw_nan = json.dumps(_valid_passing_payload()).replace('"score": 1.0', '"score": NaN')
        raw_inf = json.dumps(_valid_passing_payload()).replace('"score": 1.0', '"score": Infinity')
        raw_ninf = json.dumps(_valid_passing_payload()).replace('"score": 1.0', '"score": -Infinity')
        for raw in (raw_nan, raw_inf, raw_ninf):
            res = parse_eval_output(raw, "", 0)
            self.assertEqual(res.score, 0.0)
            self.assertFalse(res.passed)
            self.assertIn("invalid_score", res.blocking_failures)

        for bad_score in (-0.01, 1.01, True, False, "1.0", None):
            payload = _valid_passing_payload(score=bad_score)
            res = parse_eval_output(json.dumps(payload), "", 0)
            self.assertEqual(res.score, 0.0, f"Expected rejection for score={bad_score!r}")
            self.assertFalse(res.passed)
            self.assertIn("invalid_score", res.blocking_failures)

    def test_rejects_missing_required_fields_and_legacy_int_passed(self) -> None:
        for field in REQUIRED_FIELDS:
            payload = _valid_passing_payload()
            del payload[field]
            res = parse_eval_output(json.dumps(payload), "", 0)
            self.assertEqual(res.score, 0.0)
            self.assertFalse(res.passed)
            self.assertIn(f"missing_required_field:{field}", res.blocking_failures)

        # Legacy eval_suite/eval.py integer 'passed' count must fail strict mode
        legacy_int_passed = _valid_passing_payload(passed=2)
        res = parse_eval_output(json.dumps(legacy_int_passed), "", 0)
        self.assertEqual(res.score, 0.0)
        self.assertFalse(res.passed)
        self.assertIn("invalid_field_type:passed", res.blocking_failures)

    def test_rejects_contradictory_payloads_and_nonzero_exit(self) -> None:
        # passed=True with blocking_failures
        p1 = _valid_passing_payload(blocking_failures=["privacy_hygiene_failed"])
        res = parse_eval_output(json.dumps(p1), "", 0)
        self.assertEqual(res.score, 0.0)
        self.assertIn("contradictory_eval_payload", res.blocking_failures)

        # passed=True with a failing check
        p2 = _valid_passing_payload(
            checks=[{"name": "unit_tests", "passed": False, "detail": "1 failed"}]
        )
        res = parse_eval_output(json.dumps(p2), "", 0)
        self.assertEqual(res.score, 0.0)
        self.assertIn("contradictory_eval_payload", res.blocking_failures)

        # passed=True with score=0.0
        p3 = _valid_passing_payload(score=0.0)
        res = parse_eval_output(json.dumps(p3), "", 0)
        self.assertEqual(res.score, 0.0)
        self.assertIn("contradictory_eval_payload", res.blocking_failures)

        # passed=True with nonzero exit code
        p4 = _valid_passing_payload()
        res = parse_eval_output(json.dumps(p4), "", 1)
        self.assertEqual(res.score, 0.0)
        self.assertIn("contradictory_exit_code", res.blocking_failures)

        # passed=False with score=1.0, all checks passing, no blocking failures
        p5 = _valid_passing_payload(passed=False)
        res = parse_eval_output(json.dumps(p5), "", 1)
        self.assertEqual(res.score, 0.0)
        self.assertIn("contradictory_eval_payload", res.blocking_failures)

        # blocking check failed without blocking_failures entry
        p6 = _valid_passing_payload(
            passed=False,
            score=0.5,
            checks=[
                {"name": "py_compile", "passed": True, "detail": "ok"},
                {"name": "privacy_hygiene", "passed": False, "detail": "fail", "blocking": True},
            ],
            blocking_failures=[],
        )
        res = parse_eval_output(json.dumps(p6), "", 1)
        self.assertEqual(res.score, 0.0)
        self.assertIn("contradictory_blocking_failures", res.blocking_failures)

        # Well-formed failing payload with nonzero exit code still fails closed
        p7 = _valid_passing_payload(
            passed=False,
            score=0.5,
            checks=[
                {"name": "py_compile", "passed": True, "detail": "ok"},
                {"name": "unit_tests", "passed": False, "detail": "1 failed"},
            ],
            blocking_failures=[],
        )
        res = parse_eval_output(json.dumps(p7), "", 1)
        self.assertEqual(res.score, 0.0)
        self.assertFalse(res.passed)
        self.assertIn("nonzero_exit_code", res.blocking_failures)

    def test_rejects_llm_judge_on_deterministic_gate(self) -> None:
        payload = _valid_passing_payload(evaluator_type="llm_judge")
        res = parse_eval_output(json.dumps(payload), "", 0, required_gate="deterministic")
        self.assertEqual(res.score, 0.0)
        self.assertFalse(res.passed)
        self.assertIn("llm_judge_cannot_satisfy_deterministic_gate", res.blocking_failures)

    def test_legacy_eval_opt_in_emits_deprecation_warning_and_parses_legacy(self) -> None:
        err_buf = io.StringIO()
        with redirect_stderr(err_buf):
            res_json = parse_eval_output('{"score": 0.75, "passed": 3, "total": 4}\n', "", 0, legacy_eval=True)
            res_marker = parse_eval_output("CRSI_SCORE=0.85\n", "", 0, legacy_eval=True)
            res_exit0 = parse_eval_output("all good\n", "", 0, legacy_eval=True)

        self.assertEqual(res_json.score, 0.75)
        self.assertTrue(res_json.legacy_eval)
        self.assertEqual(res_marker.score, 0.85)
        self.assertTrue(res_marker.legacy_eval)
        self.assertEqual(res_exit0.score, 1.0)
        self.assertTrue(res_exit0.legacy_eval)
        self.assertIn(LEGACY_EVAL_DEPRECATION_WARNING, err_buf.getvalue())

    def test_self_eval_emits_strict_crsi_eval_v1_payload(self) -> None:
        import subprocess
        import sys

        repo_root = Path(__file__).resolve().parent.parent
        proc = subprocess.run(
            [sys.executable, str(repo_root / "eval_suite" / "eval.py"), "--fast-only"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr or proc.stdout)
        res = parse_eval_output(proc.stdout, proc.stderr, proc.returncode, legacy_eval=False)
        self.assertEqual(res.schema, SCHEMA_VERSION)
        self.assertEqual(res.score, 1.0)
        self.assertIs(res.passed, True)
        self.assertEqual(res.evaluator_type, "deterministic")
        self.assertEqual(res.eval_role, "dev_signal")
        self.assertEqual(res.blocking_failures, [])
        self.assertFalse(res.legacy_eval)

    def test_crsi_run_legacy_eval_emits_warning_and_strict_rejects_legacy_script(self) -> None:
        import subprocess
        import sys
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "LegacyEvalProj"
            proj.mkdir()
            (proj / "legacy_eval.py").write_text(
                "import json\n"
                "print(json.dumps({'score': 1.0, 'passed': 1, 'total': 1, 'summary': 'legacy ok'}))\n",
                encoding="utf-8",
            )
            eval_cmd = f'"{sys.executable}" legacy_eval.py'

            # Strict mode (default) rejects legacy unversioned JSON
            strict_proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "crsi_kit.loop_cli",
                    "--project-dir",
                    str(proj),
                    "baseline",
                    "--target",
                    "legacy_eval.py",
                    "--model",
                    "TestModel",
                    "--eval-cmd",
                    eval_cmd,
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=True,
            )
            strict_json = json.loads(strict_proc.stdout)
            self.assertEqual(strict_json["baseline_score"], 0.0)
            self.assertIn("missing_required_field:schema", strict_json["blocking_failures"])

            # Explicit --legacy-eval accepts legacy JSON and emits deprecation warning to stderr
            legacy_proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "crsi_kit.loop_cli",
                    "--project-dir",
                    str(proj),
                    "baseline",
                    "--target",
                    "legacy_eval.py",
                    "--model",
                    "TestModel",
                    "--eval-cmd",
                    eval_cmd,
                    "--legacy-eval",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=True,
            )
            legacy_json = json.loads(legacy_proc.stdout)
            self.assertEqual(legacy_json["baseline_score"], 1.0)
            self.assertEqual(legacy_json["blocking_failures"], [])
            self.assertIn(LEGACY_EVAL_DEPRECATION_WARNING, legacy_proc.stderr)


class TestEvaluatorContractEndToEndGate(IsolatedCRSITestCase):
    """Phase 1.4: End-to-end crsi-run gate verification in disposable fixtures."""

    def _run_loop_cli(self, proj: Path, *args: str) -> tuple[str, str]:
        from contextlib import redirect_stdout

        from crsi_kit.loop_cli import main as loop_cli_main

        out_buf = io.StringIO()
        err_buf = io.StringIO()
        with redirect_stdout(out_buf), redirect_stderr(err_buf):
            rc = loop_cli_main(["--project-dir", str(proj), *args])
        self.assertEqual(rc, 0, msg=err_buf.getvalue() or out_buf.getvalue())
        return out_buf.getvalue(), err_buf.getvalue()

    def test_e2e_fake_exit_zero_without_json_is_rejected_and_reverted_in_strict_mode(self) -> None:
        import sys
        import tempfile

        from crsi_kit.sim_store import load_ledger

        cases = [
            ("plain_text", "print('All tests passed!')\n", "invalid_eval_json"),
            ("empty_stdout", "pass\n", "missing_eval_payload"),
        ]
        for label, eval_body, expected_code in cases:
            with self.subTest(case=label), tempfile.TemporaryDirectory() as tmp:
                proj = Path(tmp) / f"FakeExitZero_{label}"
                proj.mkdir()
                app = proj / "app.py"
                baseline_src = "VERSION = 1\n"
                app.write_text(baseline_src, encoding="utf-8")
                (proj / "fake_eval.py").write_text(eval_body, encoding="utf-8")
                eval_cmd = f'"{sys.executable}" fake_eval.py'

                snap_out, _ = self._run_loop_cli(
                    proj,
                    "snapshot",
                    "--target",
                    "app.py",
                    "--eval-cmd",
                    eval_cmd,
                )
                snap_json = json.loads(snap_out)
                self.assertFalse(snap_json["legacy_eval"])
                self.assertEqual(snap_json["baseline_score"], 0.0)

                app.write_text("VERSION = 2\n", encoding="utf-8")

                eval_out, _ = self._run_loop_cli(
                    proj,
                    "evaluate",
                    "--problem-id",
                    f"FAKE_EXIT_ZERO_{label.upper()}",
                    "--model",
                    "TestModel",
                    "--rationale",
                    "Attempt edit under fake exit-0 evaluator without JSON",
                    "--predicted",
                    "Must be rejected and auto-reverted in strict mode",
                    "--allow-tie",
                    "--no-global-log",
                )
                eval_json = json.loads(eval_out)
                self.assertEqual(eval_json["verdict"], "Rejected")
                self.assertTrue(eval_json["reverted"])
                self.assertEqual(eval_json["candidate_score"], 0.0)
                self.assertIn(expected_code, eval_json["blocking_failures"])
                self.assertEqual(app.read_text(encoding="utf-8"), baseline_src)

                ledger = load_ledger(proj / "sim_ledger.json")
                self.assertEqual(len(ledger["entries"]), 1)
                self.assertEqual(ledger["entries"][0]["verdict"], "Rejected")

    def test_e2e_strict_valid_passing_and_failing_payloads_map_deterministically(self) -> None:
        import sys
        import tempfile

        from crsi_kit.sim_store import load_ledger

        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "StrictContractProj"
            proj.mkdir()
            app = proj / "app.py"
            app.write_text("STATE = 'base'\n", encoding="utf-8")
            (proj / "strict_eval.py").write_text(
                "import json, pathlib, sys\n"
                "txt = pathlib.Path('app.py').read_text(encoding='utf-8')\n"
                "if \"'pass'\" in txt:\n"
                "    payload = {\n"
                "        'schema': 'crsi.eval.v1',\n"
                "        'score': 1.0,\n"
                "        'passed': True,\n"
                "        'evaluator_type': 'deterministic',\n"
                "        'eval_role': 'dev_signal',\n"
                "        'checks': [{'name': 'unit_tests', 'passed': True, 'detail': '2/2 passed'}],\n"
                "        'blocking_failures': [],\n"
                "        'summary': '2/2 deterministic checks passed',\n"
                "    }\n"
                "    print(json.dumps(payload))\n"
                "    sys.exit(0)\n"
                "if \"'fail'\" in txt:\n"
                "    payload = {\n"
                "        'schema': 'crsi.eval.v1',\n"
                "        'score': 0.5,\n"
                "        'passed': False,\n"
                "        'evaluator_type': 'deterministic',\n"
                "        'eval_role': 'dev_signal',\n"
                "        'checks': [\n"
                "            {'name': 'py_compile', 'passed': True, 'detail': 'ok'},\n"
                "            {'name': 'unit_tests', 'passed': False, 'detail': '1 failed', 'blocking': True},\n"
                "        ],\n"
                "        'blocking_failures': ['unit_tests_failed'],\n"
                "        'summary': '1/2 checks passed; blocked by unit_tests_failed',\n"
                "    }\n"
                "    print(json.dumps(payload))\n"
                "    sys.exit(1)\n"
                "if \"'llm_judge'\" in txt:\n"
                "    payload = {\n"
                "        'schema': 'crsi.eval.v1',\n"
                "        'score': 1.0,\n"
                "        'passed': True,\n"
                "        'evaluator_type': 'llm_judge',\n"
                "        'eval_role': 'dev_signal',\n"
                "        'checks': [{'name': 'judge_rubric', 'passed': True, 'detail': 'looks good'}],\n"
                "        'blocking_failures': [],\n"
                "        'summary': 'LLM judge passed',\n"
                "    }\n"
                "    print(json.dumps(payload))\n"
                "    sys.exit(0)\n"
                "payload = {\n"
                "    'schema': 'crsi.eval.v1',\n"
                "    'score': 0.5,\n"
                "    'passed': True,\n"
                "    'evaluator_type': 'deterministic',\n"
                "    'eval_role': 'dev_signal',\n"
                "    'checks': [{'name': 'unit_tests', 'passed': True, 'detail': 'baseline ok'}],\n"
                "    'blocking_failures': [],\n"
                "    'summary': 'baseline deterministic check passed',\n"
                "}\n"
                "print(json.dumps(payload))\n",
                encoding="utf-8",
            )
            eval_cmd = f'"{sys.executable}" strict_eval.py'

            # 1. Valid passing crsi.eval.v1 payload -> Accepted and edit preserved
            snap1_out, _ = self._run_loop_cli(proj, "snapshot", "--target", "app.py", "--eval-cmd", eval_cmd)
            self.assertEqual(json.loads(snap1_out)["baseline_score"], 0.5)
            app.write_text("STATE = 'pass'\n", encoding="utf-8")
            pass_out, _ = self._run_loop_cli(
                proj,
                "evaluate",
                "--problem-id",
                "STRICT_PASS",
                "--model",
                "TestModel",
                "--rationale",
                "Upgrade to passing state",
                "--predicted",
                "Accepted with score 1.0",
                "--no-global-log",
            )
            res_pass = json.loads(pass_out)
            self.assertEqual(res_pass["verdict"], "Accepted")
            self.assertFalse(res_pass["reverted"])
            self.assertEqual(res_pass["candidate_score"], 1.0)
            self.assertEqual(res_pass["blocking_failures"], [])
            self.assertEqual(app.read_text(encoding="utf-8"), "STATE = 'pass'\n")

            # 2. Valid failing crsi.eval.v1 payload -> Rejected and auto-reverted
            snap2_out, _ = self._run_loop_cli(proj, "snapshot", "--target", "app.py", "--eval-cmd", eval_cmd)
            self.assertEqual(json.loads(snap2_out)["baseline_score"], 1.0)
            app.write_text("STATE = 'fail'\n", encoding="utf-8")
            fail_out, _ = self._run_loop_cli(
                proj,
                "evaluate",
                "--problem-id",
                "STRICT_FAIL",
                "--model",
                "TestModel",
                "--rationale",
                "Introduce failing state",
                "--predicted",
                "Rejected and reverted",
                "--no-global-log",
            )
            res_fail = json.loads(fail_out)
            self.assertEqual(res_fail["verdict"], "Rejected")
            self.assertTrue(res_fail["reverted"])
            self.assertEqual(res_fail["candidate_score"], 0.0)
            self.assertIn("unit_tests_failed", res_fail["blocking_failures"])
            self.assertEqual(app.read_text(encoding="utf-8"), "STATE = 'pass'\n")

            # 3. Valid crsi.eval.v1 payload with evaluator_type=llm_judge -> Rejected on deterministic gate
            self._run_loop_cli(proj, "snapshot", "--target", "app.py", "--eval-cmd", eval_cmd)
            app.write_text("STATE = 'llm_judge'\n", encoding="utf-8")
            judge_out, _ = self._run_loop_cli(
                proj,
                "evaluate",
                "--problem-id",
                "STRICT_LLM_JUDGE_BLOCK",
                "--model",
                "TestModel",
                "--rationale",
                "Attempt to satisfy deterministic gate with llm_judge",
                "--predicted",
                "Rejected by deterministic gate authority",
                "--no-global-log",
            )
            res_judge = json.loads(judge_out)
            self.assertEqual(res_judge["verdict"], "Rejected")
            self.assertTrue(res_judge["reverted"])
            self.assertIn("llm_judge_cannot_satisfy_deterministic_gate", res_judge["blocking_failures"])
            self.assertEqual(app.read_text(encoding="utf-8"), "STATE = 'pass'\n")

            ledger = load_ledger(proj / "sim_ledger.json")
            self.assertEqual([e["verdict"] for e in ledger["entries"]], ["Accepted", "Rejected", "Rejected"])

    def test_e2e_explicit_legacy_eval_accepts_and_emits_deprecation_warning(self) -> None:
        import sys
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "LegacyGateProj"
            proj.mkdir()
            app = proj / "app.py"
            app.write_text("MODE = 'v1'\n", encoding="utf-8")
            (proj / "legacy_marker_eval.py").write_text(
                "import pathlib\n"
                "txt = pathlib.Path('app.py').read_text(encoding='utf-8')\n"
                "print('CRSI_SCORE=0.95' if 'v2' in txt else 'CRSI_SCORE=0.60')\n",
                encoding="utf-8",
            )
            eval_cmd = f'"{sys.executable}" legacy_marker_eval.py'

            snap_out, snap_err = self._run_loop_cli(
                proj,
                "snapshot",
                "--target",
                "app.py",
                "--eval-cmd",
                eval_cmd,
                "--legacy-eval",
            )
            snap_json = json.loads(snap_out)
            self.assertTrue(snap_json["legacy_eval"])
            self.assertEqual(snap_json["baseline_score"], 0.6)
            self.assertIn(LEGACY_EVAL_DEPRECATION_WARNING, snap_err)

            app.write_text("MODE = 'v2'\n", encoding="utf-8")
            eval_out, eval_err = self._run_loop_cli(
                proj,
                "evaluate",
                "--problem-id",
                "LEGACY_OPT_IN",
                "--model",
                "TestModel",
                "--rationale",
                "Improve legacy CRSI_SCORE from 0.60 to 0.95 under explicit --legacy-eval",
                "--predicted",
                "Accepted with deprecation warning",
                "--legacy-eval",
                "--no-global-log",
            )
            eval_json = json.loads(eval_out)
            self.assertEqual(eval_json["verdict"], "Accepted")
            self.assertFalse(eval_json["reverted"])
            self.assertEqual(eval_json["candidate_score"], 0.95)
            self.assertEqual(app.read_text(encoding="utf-8"), "MODE = 'v2'\n")
            self.assertIn(LEGACY_EVAL_DEPRECATION_WARNING, eval_err)


if __name__ == "__main__":
    unittest.main()
