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


if __name__ == "__main__":
    unittest.main()
