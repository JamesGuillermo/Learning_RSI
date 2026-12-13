"""Plan 9 Phase 9.2 extraction contract tests for crsi_kit.evaluator_contract.

Verifies the canonical crsi_kit.evaluator_contract subsystem boundary, backward-compatible
re-export shims on crsi_kit.eval_contract and crsi_kit.loop_runner, is_eval_timeout,
and single-responsibility module size bounds.
"""

from __future__ import annotations

from contextlib import redirect_stderr
import io
import json
from pathlib import Path
import unittest

import crsi_kit.eval_contract as eval_contract_shim
import crsi_kit.evaluator_contract as evaluator_contract
import crsi_kit.loop_runner as loop_runner

try:
    from tests._test_isolation import IsolatedCRSITestCase
except ImportError:
    from _test_isolation import IsolatedCRSITestCase


REPO_ROOT = Path(__file__).resolve().parent.parent


class TestPlan9EvaluatorContractExtract(IsolatedCRSITestCase):
    """Lock the Plan 9 Phase 9.2 evaluator_contract extraction and compatibility shims."""

    def test_public_all_and_exports_on_evaluator_contract(self) -> None:
        expected = {
            "SCHEMA_VERSION",
            "VALID_EVALUATOR_TYPES",
            "VALID_EVAL_ROLES",
            "REQUIRED_FIELDS",
            "LEGACY_EVAL_DEPRECATION_WARNING",
            "EvalResult",
            "is_eval_timeout",
            "validate_strict_eval_payload",
            "parse_eval_output",
        }
        self.assertEqual(set(evaluator_contract.__all__), expected)
        for name in expected:
            self.assertTrue(hasattr(evaluator_contract, name), f"Missing export: {name}")

    def test_shim_and_loop_runner_preserve_object_identity(self) -> None:
        shared_shim_symbols = (
            "SCHEMA_VERSION",
            "VALID_EVALUATOR_TYPES",
            "VALID_EVAL_ROLES",
            "REQUIRED_FIELDS",
            "LEGACY_EVAL_DEPRECATION_WARNING",
            "EvalResult",
            "is_eval_timeout",
            "validate_strict_eval_payload",
            "parse_eval_output",
            "_normalize_blocking_failures",
            "_extract_failure_signatures",
            "_reject_non_finite_constant",
            "_dedupe",
            "_build_legacy_json_eval_result",
            "_parse_legacy_eval_output",
        )
        for name in shared_shim_symbols:
            self.assertIs(
                getattr(eval_contract_shim, name),
                getattr(evaluator_contract, name),
                f"crsi_kit.eval_contract.{name} drifted from crsi_kit.evaluator_contract.{name}",
            )

        loop_runner_symbols = (
            ("EvalResult", "EvalResult"),
            ("parse_eval_output", "parse_eval_output"),
            ("LEGACY_EVAL_DEPRECATION_WARNING", "LEGACY_EVAL_DEPRECATION_WARNING"),
            ("_extract_failure_signatures", "_extract_failure_signatures"),
            ("_normalize_blocking_failures", "_normalize_blocking_failures"),
            ("_is_eval_timeout", "is_eval_timeout"),
        )
        for lr_name, ec_name in loop_runner_symbols:
            self.assertIs(
                getattr(loop_runner, lr_name),
                getattr(evaluator_contract, ec_name),
                f"crsi_kit.loop_runner.{lr_name} drifted from crsi_kit.evaluator_contract.{ec_name}",
            )

    def test_is_eval_timeout_predicate(self) -> None:
        timed_out = evaluator_contract.EvalResult(
            score=0.0,
            exit_code=124,
            summary="Evaluator timed out after 5s",
            stdout="",
            stderr="",
            failure_signatures=["evaluator_timeout"],
        )
        self.assertTrue(evaluator_contract.is_eval_timeout(timed_out))
        self.assertTrue(loop_runner._is_eval_timeout(timed_out))

        exit_124_other = evaluator_contract.EvalResult(
            score=0.0,
            exit_code=124,
            summary="Other 124 error",
            stdout="",
            stderr="",
            failure_signatures=["other_error"],
        )
        self.assertFalse(evaluator_contract.is_eval_timeout(exit_124_other))

        exit_zero_with_sig = evaluator_contract.EvalResult(
            score=1.0,
            exit_code=0,
            summary="Passed",
            stdout="",
            stderr="",
            failure_signatures=["evaluator_timeout"],
        )
        self.assertFalse(evaluator_contract.is_eval_timeout(exit_zero_with_sig))

    def test_strict_and_legacy_parse_directly_via_evaluator_contract(self) -> None:
        payload = json.dumps({
            "schema": evaluator_contract.SCHEMA_VERSION,
            "score": 1.0,
            "passed": True,
            "evaluator_type": "deterministic",
            "eval_role": "dev_signal",
            "checks": [{"name": "unit", "passed": True, "detail": "ok"}],
            "blocking_failures": [],
            "summary": "1/1 checks passed",
        })
        strict_res = evaluator_contract.parse_eval_output(payload, "", 0)
        self.assertEqual(strict_res.score, 1.0)
        self.assertTrue(strict_res.passed)
        self.assertEqual(strict_res.blocking_failures, [])

        err_buf = io.StringIO()
        with redirect_stderr(err_buf):
            legacy_res = evaluator_contract.parse_eval_output("CRSI_SCORE=0.75\n", "", 0, legacy_eval=True)
        self.assertEqual(legacy_res.score, 0.75)
        self.assertTrue(legacy_res.legacy_eval)
        self.assertIn(evaluator_contract.LEGACY_EVAL_DEPRECATION_WARNING, err_buf.getvalue())

    def test_extracted_module_and_shim_size_bounds(self) -> None:
        ec_lines = len((REPO_ROOT / "crsi_kit" / "evaluator_contract.py").read_text(encoding="utf-8").splitlines())
        shim_lines = len((REPO_ROOT / "crsi_kit" / "eval_contract.py").read_text(encoding="utf-8").splitlines())
        self.assertLessEqual(ec_lines, 450, f"evaluator_contract.py exceeded 450-line target ({ec_lines})")
        self.assertLessEqual(shim_lines, 50, f"eval_contract.py shim exceeded 50 lines ({shim_lines})")


if __name__ == "__main__":
    unittest.main()
