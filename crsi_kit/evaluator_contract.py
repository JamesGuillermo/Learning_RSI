"""Strict crsi.eval.v1 evaluator result contract and opt-in legacy compatibility parser."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import math
import re
import sys
from typing import Any

from crsi_kit.sim_store import sanitize_text

SCHEMA_VERSION = "crsi.eval.v1"
VALID_EVALUATOR_TYPES = frozenset({"deterministic", "human", "llm_judge"})
VALID_EVAL_ROLES = frozenset({"dev_signal", "held_out"})
REQUIRED_FIELDS = ("schema", "score", "passed", "evaluator_type", "eval_role", "checks", "blocking_failures", "summary")
LEGACY_EVAL_DEPRECATION_WARNING = (
    "WARNING: --legacy-eval is deprecated and will be removed in v0.11.0. "
    "Upgrade your evaluator to emit crsi.eval.v1 JSON (see docs/EVALUATOR_CONTRACT.md)."
)
__all__ = [
    "SCHEMA_VERSION", "VALID_EVALUATOR_TYPES", "VALID_EVAL_ROLES", "REQUIRED_FIELDS",
    "LEGACY_EVAL_DEPRECATION_WARNING", "EvalResult", "is_eval_timeout",
    "validate_strict_eval_payload", "parse_eval_output",
]


@dataclass
class EvalResult:
    """Normalized result parsed from an evaluator command."""

    score: float
    exit_code: int
    summary: str
    stdout: str
    stderr: str
    blocking_failures: list[str] = field(default_factory=list)
    failure_signatures: list[str] = field(default_factory=list)
    duration_ms: int | None = None
    schema: str | None = None
    passed: bool | None = None
    evaluator_type: str | None = None
    eval_role: str | None = None
    legacy_eval: bool = False


def is_eval_timeout(result: EvalResult) -> bool:
    """Return True if an EvalResult represents a timed-out evaluator invocation."""
    return result.exit_code == 124 and "evaluator_timeout" in (result.failure_signatures or [])


def _normalize_blocking_failures(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    for item in raw:
        if isinstance(item, dict):
            label = str(item.get("check") or item.get("name") or item.get("id") or item).strip()
        else:
            label = str(item).strip()
        label = sanitize_text(label).replace("\n", " ").strip()
        if label and label not in out:
            out.append(label)
    return out


def _extract_failure_signatures(
    payload: dict[str, Any] | None,
    stdout: str,
    stderr: str,
    exit_code: int,
    blocking: list[str],
) -> list[str]:
    sigs: list[str] = []
    for item in blocking:
        if item not in sigs:
            sigs.append(item)
    if isinstance(payload, dict):
        for item in _normalize_blocking_failures(payload.get("failures")):
            if item not in sigs:
                sigs.append(item)
    if exit_code != 0 and not sigs:
        source = stderr.strip() or stdout.strip()
        lines = [ln.strip() for ln in source.splitlines() if ln.strip()]
        if lines:
            tail = sanitize_text(lines[-1])
            if len(tail) > 100:
                tail = tail[:99] + "…"
            if tail:
                sigs.append(tail)
        else:
            sigs.append(f"exit_code={exit_code}")
    return sigs[:20]


def _reject_non_finite_constant(token: str) -> Any:
    raise ValueError(f"Non-finite JSON constant not allowed: {token}")


def _dedupe(items: list[str]) -> list[str]:
    out: list[str] = []
    for item in items:
        if item and item not in out:
            out.append(item)
    return out


def validate_strict_eval_payload(
    stdout: str,
    exit_code: int,
    *,
    required_gate: str = "deterministic",
) -> tuple[bool, list[str], dict[str, Any] | None]:
    """Validate evaluator stdout/exit_code against docs/EVALUATOR_CONTRACT.md (crsi.eval.v1)."""
    stripped = stdout.strip()
    if not stripped:
        return False, ["missing_eval_payload"], None

    decoder = json.JSONDecoder(parse_constant=_reject_non_finite_constant)
    try:
        payload, end_idx = decoder.raw_decode(stripped)
    except (json.JSONDecodeError, ValueError) as exc:
        if "Non-finite JSON constant" in str(exc):
            return False, ["invalid_score"], None
        return False, ["invalid_eval_json"], None

    trailing = stripped[end_idx:].strip()
    if trailing:
        if trailing.startswith("{"):
            return False, ["multiple_json_objects"], None
        return False, ["invalid_eval_json"], None

    if not isinstance(payload, dict):
        return False, ["invalid_eval_json"], None

    reasons: list[str] = []
    for field_name in REQUIRED_FIELDS:
        if field_name not in payload:
            reasons.append(f"missing_required_field:{field_name}")
    if reasons:
        return False, reasons, payload

    if payload["schema"] != SCHEMA_VERSION:
        reasons.append("invalid_schema_version")

    raw_score = payload["score"]
    score: float | None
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
    if not isinstance(checks, list) or len(checks) == 0:
        reasons.append("invalid_checks")
    else:
        for item in checks:
            if not isinstance(item, dict):
                reasons.append("invalid_checks")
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
                break

    blocking_failures = payload["blocking_failures"]
    if not isinstance(blocking_failures, list) or not all(
        isinstance(x, str) and bool(x.strip()) for x in blocking_failures
    ):
        reasons.append("invalid_field_type:blocking_failures")

    summary = payload["summary"]
    if not isinstance(summary, str) or not summary.strip():
        reasons.append("invalid_field_type:summary")

    if reasons:
        return False, _dedupe(reasons), payload

    if required_gate == "deterministic" and evaluator_type == "llm_judge":
        reasons.append("llm_judge_cannot_satisfy_deterministic_gate")
    elif required_gate == "deterministic" and evaluator_type == "human":
        reasons.append("human_evaluator_requires_human_gate")

    has_failed_blocking_check = any(
        item.get("blocking", False) is True and item["passed"] is False for item in checks
    )
    if has_failed_blocking_check and not blocking_failures:
        reasons.append("contradictory_blocking_failures")

    all_checks_passed = all(item["passed"] is True for item in checks)
    assert score is not None
    if passed is True:
        if exit_code != 0:
            reasons.append("contradictory_exit_code")
        if blocking_failures or not all_checks_passed or score <= 0.0:
            reasons.append("contradictory_eval_payload")
    else:
        if score == 1.0 and not blocking_failures and all_checks_passed:
            reasons.append("contradictory_eval_payload")

    if reasons:
        return False, _dedupe(reasons), payload

    if exit_code != 0:
        return False, ["nonzero_exit_code"], payload

    return passed is True, [], payload


def _build_legacy_json_eval_result(
    payload: Any,
    stdout: str,
    stderr: str,
    exit_code: int,
) -> EvalResult | None:
    if not isinstance(payload, dict) or "score" not in payload:
        return None
    raw_score = payload["score"]
    blocking = _normalize_blocking_failures(payload.get("blocking_failures"))
    score: float | None = (
        None
        if isinstance(raw_score, bool) or not isinstance(raw_score, (int, float))
        else float(raw_score)
    )
    if score is None or not math.isfinite(score) or score < 0.0 or score > 1.0:
        all_blocking = _dedupe(blocking + ["invalid_score"])
        return EvalResult(
            0.0,
            exit_code,
            f"Invalid evaluator score ({raw_score!r}); expected finite float in [0.0, 1.0]",
            stdout,
            stderr,
            blocking_failures=all_blocking,
            failure_signatures=_extract_failure_signatures(payload, stdout, stderr, exit_code, all_blocking),
            legacy_eval=True,
        )
    passed = payload.get("passed")
    total = payload.get("total")
    default_summary = (
        f"{passed}/{total} passed (score={score:.3f})"
        if passed is not None and total is not None
        else f"score={score:.3f}"
    )
    summary = str(payload.get("summary") or default_summary)
    failure_sigs = _extract_failure_signatures(payload, stdout, stderr, exit_code, blocking)
    return EvalResult(
        score,
        exit_code,
        summary,
        stdout,
        stderr,
        blocking_failures=blocking,
        failure_signatures=failure_sigs,
        legacy_eval=True,
    )


def _parse_legacy_eval_output(stdout: str, stderr: str, exit_code: int) -> EvalResult:
    """Deprecated legacy parser (unversioned JSON, CRSI_SCORE=, exit-0 fallback)."""
    print(LEGACY_EVAL_DEPRECATION_WARNING, file=sys.stderr)
    stripped = stdout.strip()
    if stripped.startswith("{") and stripped.endswith("}"):
        try:
            payload = json.loads(stripped)
            parsed = _build_legacy_json_eval_result(payload, stdout, stderr, exit_code)
            if parsed is not None:
                return parsed
        except json.JSONDecodeError:
            pass

    raw_lines = stdout.splitlines()
    lines = [line.strip() for line in raw_lines if line.strip()]
    for line in reversed(lines):
        if line.startswith("{") and line.endswith("}"):
            try:
                payload = json.loads(line)
                parsed = _build_legacy_json_eval_result(payload, stdout, stderr, exit_code)
                if parsed is not None:
                    return parsed
            except json.JSONDecodeError:
                pass

    if stripped.endswith("}"):
        for idx in range(len(raw_lines) - 1, -1, -1):
            if raw_lines[idx].lstrip().startswith("{"):
                chunk = "\n".join(raw_lines[idx:]).strip()
                try:
                    payload = json.loads(chunk)
                    parsed = _build_legacy_json_eval_result(payload, stdout, stderr, exit_code)
                    if parsed is not None:
                        return parsed
                except json.JSONDecodeError:
                    continue

    marker = re.search(
        r"CRSI_SCORE\s*=\s*([+-]?(?:[0-9]+(?:\.[0-9]+)?|nan|inf(?:inity)?))",
        stdout,
        re.IGNORECASE,
    )
    if marker:
        raw_val = marker.group(1)
        score = float(raw_val)
        if not math.isfinite(score) or score < 0.0 or score > 1.0:
            return EvalResult(
                0.0,
                exit_code,
                f"Invalid CRSI_SCORE ({raw_val}); expected finite float in [0.0, 1.0]",
                stdout,
                stderr,
                blocking_failures=["invalid_score"],
                failure_signatures=["invalid_score"],
                legacy_eval=True,
            )
        sigs = _extract_failure_signatures(None, stdout, stderr, exit_code, [])
        return EvalResult(
            score,
            exit_code,
            f"CRSI_SCORE={score:.3f}",
            stdout,
            stderr,
            failure_signatures=sigs,
            legacy_eval=True,
        )

    fallback = 1.0 if exit_code == 0 else 0.0
    summary = f"exit_code={exit_code} (score={fallback:.3f})"
    sigs = _extract_failure_signatures(None, stdout, stderr, exit_code, [])
    return EvalResult(
        fallback,
        exit_code,
        summary,
        stdout,
        stderr,
        failure_signatures=sigs,
        legacy_eval=True,
    )


def parse_eval_output(
    stdout: str,
    stderr: str,
    exit_code: int,
    *,
    legacy_eval: bool = False,
    required_gate: str = "deterministic",
) -> EvalResult:
    """Parse and validate evaluator output.

    Strict mode (`legacy_eval=False`, default) enforces docs/EVALUATOR_CONTRACT.md
    (`crsi.eval.v1`) and fails closed with `score=0.0` and blocking failure codes on
    any schema, type, contradiction, gate-authority, or exit-code violation.
    """
    if legacy_eval:
        return _parse_legacy_eval_output(stdout, stderr, exit_code)

    ok, reasons, payload = validate_strict_eval_payload(
        stdout,
        exit_code,
        required_gate=required_gate,
    )
    payload_blocking = (
        _normalize_blocking_failures(payload.get("blocking_failures"))
        if isinstance(payload, dict)
        else []
    )
    if reasons:
        all_blocking = _dedupe(payload_blocking + reasons)
        summary = (
            f"Strict evaluator contract violation ({', '.join(reasons)})"
            if reasons != ["nonzero_exit_code"]
            else f"{str(payload.get('summary')).strip()} (exit_code={exit_code})"
            if isinstance(payload, dict) and isinstance(payload.get("summary"), str) and payload.get("summary").strip()
            else f"Evaluator exited with code {exit_code}"
        )
        return EvalResult(
            score=0.0,
            exit_code=exit_code,
            summary=summary,
            stdout=stdout,
            stderr=stderr,
            blocking_failures=all_blocking,
            failure_signatures=_extract_failure_signatures(payload, stdout, stderr, exit_code, all_blocking),
            schema=payload.get("schema") if isinstance(payload, dict) and isinstance(payload.get("schema"), str) else None,
            passed=False,
            evaluator_type=(
                payload.get("evaluator_type")
                if isinstance(payload, dict) and isinstance(payload.get("evaluator_type"), str)
                else None
            ),
            eval_role=(
                payload.get("eval_role")
                if isinstance(payload, dict) and isinstance(payload.get("eval_role"), str)
                else None
            ),
            legacy_eval=False,
        )

    assert payload is not None
    score = float(payload["score"])
    passed = bool(payload["passed"])
    summary = str(payload["summary"]).strip()
    failure_sigs = _extract_failure_signatures(payload, stdout, stderr, exit_code, payload_blocking)
    return EvalResult(
        score=score if ok else 0.0 if payload_blocking else score,
        exit_code=exit_code,
        summary=summary,
        stdout=stdout,
        stderr=stderr,
        blocking_failures=payload_blocking,
        failure_signatures=failure_sigs,
        schema=str(payload["schema"]),
        passed=passed,
        evaluator_type=str(payload["evaluator_type"]),
        eval_role=str(payload["eval_role"]),
        legacy_eval=False,
    )
