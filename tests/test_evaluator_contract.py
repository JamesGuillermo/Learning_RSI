"""Specification test vectors for the strict crsi.eval.v1 evaluator contract (Phase 1.1).

Phase 1.1 defines the versioned JSON schema, fail-closed validation rules,
contradiction checks, and gate-authority constraints in docs/EVALUATOR_CONTRACT.md.
Phase 1.2 will wire parse_eval_output() in crsi_kit/loop_runner.py to enforce these
exact vectors directly.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any
import unittest

try:
    from tests._test_isolation import IsolatedCRSITestCase
except ImportError:
    from _test_isolation import IsolatedCRSITestCase


SCHEMA_VERSION = "crsi.eval.v1"
VALID_EVALUATOR_TYPES = frozenset({"deterministic", "human", "llm_judge"})
VALID_EVAL_ROLES = frozenset({"dev_signal", "held_out"})
REQUIRED_FIELDS = (
    "schema",
    "score",
    "passed",
    "evaluator_type",
    "eval_role",
    "checks",
    "blocking_failures",
    "summary",
)


def _reject_non_finite_constant(token: str) -> Any:
    raise ValueError(f"Non-finite JSON constant not allowed: {token}")


def validate_strict_eval_output(
    stdout: str,
    exit_code: int,
    *,
    required_gate: str = "deterministic",
) -> tuple[bool, list[str]]:
    """Reference validator matching docs/EVALUATOR_CONTRACT.md (crsi.eval.v1)."""
    stripped = stdout.strip()
    if not stripped:
        return False, ["missing_eval_payload"]

    decoder = json.JSONDecoder(parse_constant=_reject_non_finite_constant)
    try:
        payload, end_idx = decoder.raw_decode(stripped)
    except (json.JSONDecodeError, ValueError) as exc:
        msg = str(exc)
        if "Non-finite JSON constant" in msg:
            return False, ["invalid_score"]
        return False, ["invalid_eval_json"]

    trailing = stripped[end_idx:].strip()
    if trailing:
        if trailing.startswith("{"):
            return False, ["multiple_json_objects"]
        return False, ["invalid_eval_json"]

    if not isinstance(payload, dict):
        return False, ["invalid_eval_json"]

    reasons: list[str] = []

    for field in REQUIRED_FIELDS:
        if field not in payload:
            reasons.append(f"missing_required_field:{field}")

    if reasons:
        return False, reasons

    if payload["schema"] != SCHEMA_VERSION:
        reasons.append("invalid_schema_version")

    raw_score = payload["score"]
    if isinstance(raw_score, bool) or not isinstance(raw_score, (int, float)):
        reasons.append("invalid_score")
        score = None
    else:
        score = float(raw_score)
        if not math.isfinite(score) or score < 0.0 or score > 1.0:
            reasons.append("invalid_score")

    passed = payload["passed"]
    if not isinstance(passed, bool):
        reasons.append("invalid_field_type:passed")

    evaluator_type = payload["evaluator_type"]
    if not isinstance(evaluator_type, str) or evaluator_type not in VALID_EVALUATOR_TYPES:
        reasons.append("invalid_evaluator_type")

    eval_role = payload["eval_role"]
    if not isinstance(eval_role, str) or eval_role not in VALID_EVAL_ROLES:
        reasons.append("invalid_eval_role")

    checks = payload["checks"]
    checks_valid = isinstance(checks, list) and len(checks) > 0
    if not checks_valid:
        reasons.append("invalid_checks")
    else:
        for item in checks:
            if not isinstance(item, dict):
                reasons.append("invalid_checks")
                checks_valid = False
                break
            name = item.get("name")
            item_passed = item.get("passed")
            detail = item.get("detail")
            blocking = item.get("blocking", False)
            if (
                not isinstance(name, str)
                or not name.strip()
                or not isinstance(item_passed, bool)
                or not isinstance(detail, str)
                or not isinstance(blocking, bool)
            ):
                reasons.append("invalid_checks")
                checks_valid = False
                break

    blocking_failures = payload["blocking_failures"]
    blocking_valid = isinstance(blocking_failures, list) and all(
        isinstance(x, str) and bool(x.strip()) for x in blocking_failures
    )
    if not blocking_valid:
        reasons.append("invalid_field_type:blocking_failures")

    summary = payload["summary"]
    if not isinstance(summary, str) or not summary.strip():
        reasons.append("invalid_field_type:summary")

    if reasons:
        return False, reasons

    # Gate authority check
    if required_gate == "deterministic" and evaluator_type == "llm_judge":
        reasons.append("llm_judge_cannot_satisfy_deterministic_gate")
    elif required_gate == "deterministic" and evaluator_type == "human":
        reasons.append("human_evaluator_requires_human_gate")

    # Blocking check consistency
    has_failed_blocking_check = any(
        item.get("blocking", False) is True and item["passed"] is False for item in checks
    )
    if has_failed_blocking_check and not blocking_failures:
        reasons.append("contradictory_blocking_failures")

    # Contradiction rules
    all_checks_passed = all(item["passed"] is True for item in checks)
    assert score is not None
    if passed is True:
        if exit_code != 0:
            reasons.append("contradictory_exit_code")
        if blocking_failures:
            reasons.append("contradictory_eval_payload")
        if not all_checks_passed:
            reasons.append("contradictory_eval_payload")
        if score <= 0.0:
            reasons.append("contradictory_eval_payload")
    else:
        if score == 1.0 and not blocking_failures and all_checks_passed:
            reasons.append("contradictory_eval_payload")

    if reasons:
        return False, reasons

    # Nonzero exit code always fails closed even on well-formed failing payloads
    if exit_code != 0:
        return False, ["nonzero_exit_code"]

    return passed is True, ([] if passed is True else ["eval_failed"])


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
            ok, reasons = validate_strict_eval_output(json.dumps(payload), exit_code=0)
            self.assertTrue(ok, f"Expected pass for {role}, got {reasons}")
            self.assertEqual(reasons, [])

    def test_valid_human_payload_requires_human_gate(self) -> None:
        payload = _valid_passing_payload(evaluator_type="human")
        ok_det, reasons_det = validate_strict_eval_output(
            json.dumps(payload), exit_code=0, required_gate="deterministic"
        )
        self.assertFalse(ok_det)
        self.assertIn("human_evaluator_requires_human_gate", reasons_det)

        ok_human, reasons_human = validate_strict_eval_output(
            json.dumps(payload), exit_code=0, required_gate="human"
        )
        self.assertTrue(ok_human)
        self.assertEqual(reasons_human, [])

    def test_rejects_absent_or_non_json_payload_even_on_exit_zero(self) -> None:
        for stdout in ("", "   \n", "All tests passed!", "CRSI_SCORE=1.0"):
            ok, reasons = validate_strict_eval_output(stdout, exit_code=0)
            self.assertFalse(ok, f"Must fail closed on {stdout!r}")
            self.assertTrue(reasons)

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
            ok, reasons = validate_strict_eval_output(stdout, exit_code=0)
            self.assertFalse(ok, f"Expected rejection for {stdout[:40]!r}")
            self.assertIn(expected_reason, reasons)

    def test_rejects_non_finite_out_of_range_and_bool_scores(self) -> None:
        raw_nan = json.dumps(_valid_passing_payload()).replace('"score": 1.0', '"score": NaN')
        raw_inf = json.dumps(_valid_passing_payload()).replace('"score": 1.0', '"score": Infinity')
        raw_ninf = json.dumps(_valid_passing_payload()).replace('"score": 1.0', '"score": -Infinity')
        for raw in (raw_nan, raw_inf, raw_ninf):
            ok, reasons = validate_strict_eval_output(raw, exit_code=0)
            self.assertFalse(ok)
            self.assertIn("invalid_score", reasons)

        for bad_score in (-0.01, 1.01, True, False, "1.0", None):
            payload = _valid_passing_payload(score=bad_score)
            ok, reasons = validate_strict_eval_output(json.dumps(payload), exit_code=0)
            self.assertFalse(ok, f"Expected rejection for score={bad_score!r}")
            self.assertIn("invalid_score", reasons)

    def test_rejects_missing_required_fields_and_legacy_int_passed(self) -> None:
        for field in REQUIRED_FIELDS:
            payload = _valid_passing_payload()
            del payload[field]
            ok, reasons = validate_strict_eval_output(json.dumps(payload), exit_code=0)
            self.assertFalse(ok)
            self.assertIn(f"missing_required_field:{field}", reasons)

        # Legacy eval_suite/eval.py integer 'passed' count must fail strict mode
        legacy_int_passed = _valid_passing_payload(passed=2)
        ok, reasons = validate_strict_eval_output(json.dumps(legacy_int_passed), exit_code=0)
        self.assertFalse(ok)
        self.assertIn("invalid_field_type:passed", reasons)

    def test_rejects_contradictory_payloads_and_nonzero_exit(self) -> None:
        # passed=True with blocking_failures
        p1 = _valid_passing_payload(blocking_failures=["privacy_hygiene_failed"])
        ok, reasons = validate_strict_eval_output(json.dumps(p1), exit_code=0)
        self.assertFalse(ok)
        self.assertIn("contradictory_eval_payload", reasons)

        # passed=True with a failing check
        p2 = _valid_passing_payload(
            checks=[{"name": "unit_tests", "passed": False, "detail": "1 failed"}]
        )
        ok, reasons = validate_strict_eval_output(json.dumps(p2), exit_code=0)
        self.assertFalse(ok)
        self.assertIn("contradictory_eval_payload", reasons)

        # passed=True with score=0.0
        p3 = _valid_passing_payload(score=0.0)
        ok, reasons = validate_strict_eval_output(json.dumps(p3), exit_code=0)
        self.assertFalse(ok)
        self.assertIn("contradictory_eval_payload", reasons)

        # passed=True with nonzero exit code
        p4 = _valid_passing_payload()
        ok, reasons = validate_strict_eval_output(json.dumps(p4), exit_code=1)
        self.assertFalse(ok)
        self.assertIn("contradictory_exit_code", reasons)

        # passed=False with score=1.0, all checks passing, no blocking failures
        p5 = _valid_passing_payload(passed=False)
        ok, reasons = validate_strict_eval_output(json.dumps(p5), exit_code=1)
        self.assertFalse(ok)
        self.assertIn("contradictory_eval_payload", reasons)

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
        ok, reasons = validate_strict_eval_output(json.dumps(p6), exit_code=1)
        self.assertFalse(ok)
        self.assertIn("contradictory_blocking_failures", reasons)

    def test_rejects_llm_judge_on_deterministic_gate(self) -> None:
        payload = _valid_passing_payload(evaluator_type="llm_judge")
        ok, reasons = validate_strict_eval_output(
            json.dumps(payload), exit_code=0, required_gate="deterministic"
        )
        self.assertFalse(ok)
        self.assertIn("llm_judge_cannot_satisfy_deterministic_gate", reasons)


if __name__ == "__main__":
    unittest.main()
