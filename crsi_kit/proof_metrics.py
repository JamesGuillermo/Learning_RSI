"""Plan 6 Dual-Channel Cost Contract and proof metrics (Phase 6.2).

Zero-dependency Python 3.11+ stdlib module implementing the ratified contract in
`docs/plans/PLAN_05_P6_METRIC_DICTIONARY.md` (§1, §2.2, §2.3):
- Strict separation between measured channels (`actual_cost_usd`,
  `actual_total_tokens` / `actual_tokens`, `wall_time_sec`) and heuristic
  `estimated_tokens` (explicitly labeled `"estimated"`, never `"measured"`).
- Signed per-run `token_estimate_error` (bias, v1.0 `control_observer.py`
  compatible) AND unsigned `token_estimate_abs_error` (magnitude), plus batch/arm
  `token_estimate_bias_mean` and primary headline `token_estimate_mape` with
  `observed / total` denominators.
- All 4 separate cost-per-solved-task channels enforcing both strict `null` rules:
  `zero_solved_tasks` when `solved_count == 0`, and `incomplete_channel_telemetry`
  with `missing_count` when any eligible run lacks that channel.
- Anti-survivorship `timed_out` accounting (`effective_verified_passed = False`
  while elapsed cost/time still counts) and fail-closed rejection of `NaN`,
  `Infinity`, booleans, negative values, and conflicting token aliases.
"""

from __future__ import annotations

from collections.abc import Iterable
import math
from typing import Any

from crsi_kit.control_observer import (
    compute_token_estimate_error as _observer_token_estimate_error,
)

PROOF_METRICS_SCHEMA_VERSION = "1.0"
ROUNDING_DECIMALS = 6

ELIGIBLE_RUN_STATUSES = ("completed", "timed_out")
EXCLUDED_RUN_STATUSES = ("rate_limited", "aborted", "error")

CHANNEL_CLASS_MEASURED = "measured"
CHANNEL_CLASS_ESTIMATED = "estimated"

NULL_REASON_ZERO_SOLVED = "zero_solved_tasks"
NULL_REASON_INCOMPLETE_TELEMETRY = "incomplete_channel_telemetry"
NULL_REASON_NO_TOKEN_PAIRS = "no_eligible_token_pairs"

STANDARD_ARM_PAIRS: tuple[tuple[str, str, str], ...] = (
    ("arm_c_vs_arm_a", "arm_c_full_crsi", "arm_a_control"),
    ("arm_c_vs_arm_b", "arm_c_full_crsi", "arm_b_fts5"),
    ("arm_b_vs_arm_a", "arm_b_fts5", "arm_a_control"),
)

COST_CHANNEL_SPECS: tuple[dict[str, Any], ...] = (
    {
        "key": "actual_cost_usd_per_solved_task",
        "sum_key": "actual_cost_usd_sum",
        "missing_key": "actual_cost_usd_missing_count",
        "field": "actual_cost_usd",
        "channel_class": CHANNEL_CLASS_MEASURED,
        "unit": "usd",
        "is_int": False,
    },
    {
        "key": "actual_tokens_per_solved_task",
        "sum_key": "actual_total_tokens_sum",
        "missing_key": "actual_tokens_missing_count",
        "field": "actual_total_tokens",
        "channel_class": CHANNEL_CLASS_MEASURED,
        "unit": "tokens",
        "is_int": True,
    },
    {
        "key": "wall_time_sec_per_solved_task",
        "sum_key": "wall_time_sec_sum",
        "missing_key": "wall_time_sec_missing_count",
        "field": "wall_time_sec",
        "channel_class": CHANNEL_CLASS_MEASURED,
        "unit": "seconds",
        "is_int": False,
    },
    {
        "key": "estimated_tokens_per_solved_task",
        "sum_key": "estimated_tokens_sum",
        "missing_key": "estimated_tokens_missing_count",
        "field": "estimated_tokens",
        "channel_class": CHANNEL_CLASS_ESTIMATED,
        "unit": "tokens",
        "is_int": True,
    },
)


def _validate_opt_nonneg_int(value: Any, field: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{field} must be a non-negative integer or null")
    if value < 0:
        raise ValueError(f"{field} must be >= 0 (got {value})")
    return value


def _validate_opt_finite_float(
    value: Any,
    field: str,
    *,
    allow_negative: bool = False,
) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field} must be a finite number or null")
    num = float(value)
    if not math.isfinite(num):
        raise ValueError(f"{field} must be finite (NaN/Infinity rejected)")
    if not allow_negative and num < 0.0:
        raise ValueError(f"{field} must be >= 0.0 (got {num})")
    return num


def _extract_actual_total_tokens(record: dict[str, Any]) -> int | None:
    """Extract measured actual total tokens without ever substituting estimated_tokens."""
    actual_in = _validate_opt_nonneg_int(record.get("actual_input_tokens"), "actual_input_tokens")
    actual_out = _validate_opt_nonneg_int(record.get("actual_output_tokens"), "actual_output_tokens")
    actual_total = _validate_opt_nonneg_int(record.get("actual_total_tokens"), "actual_total_tokens")
    actual_alias = _validate_opt_nonneg_int(record.get("actual_tokens"), "actual_tokens")

    if actual_total is not None and actual_alias is not None and actual_total != actual_alias:
        raise ValueError("actual_tokens must match actual_total_tokens when both are provided")
    if actual_total is None and actual_alias is not None:
        actual_total = actual_alias
    if actual_total is None and actual_in is not None and actual_out is not None:
        actual_total = actual_in + actual_out
    return actual_total


def is_eligible_run(record: dict[str, Any]) -> bool:
    """Return True for `run_summary` records with status in `('completed', 'timed_out')`."""
    if not isinstance(record, dict):
        raise ValueError("observer record must be a dict")
    record_type = record.get("record_type")
    if record_type is not None and record_type != "run_summary":
        return False
    status = record.get("status")
    if status in ELIGIBLE_RUN_STATUSES:
        return True
    if status in EXCLUDED_RUN_STATUSES:
        return False
    raise ValueError(f"Unsupported run status '{status}'")


def effective_verified_passed(record: dict[str, Any]) -> bool | None:
    """Return effective pass status honoring anti-survivorship (`timed_out` -> `False`)."""
    status = record.get("status")
    if status == "timed_out":
        return False
    if status != "completed":
        raise ValueError(f"effective_verified_passed requires eligible status, got '{status}'")
    passed = record.get("verified_passed")
    if passed is not None and not isinstance(passed, bool):
        raise ValueError("verified_passed must be a bool or null")
    return passed


def compute_token_estimate_error(
    actual_total_tokens: int | None,
    estimated_tokens: int | None,
) -> float | None:
    """Signed relative estimation error `(estimated - actual) / actual` (v1.0 compatible).

    Returns `None` unless both values are non-null and `actual_total_tokens > 0`.
    """
    actual_val = _validate_opt_nonneg_int(actual_total_tokens, "actual_total_tokens")
    est_val = _validate_opt_nonneg_int(estimated_tokens, "estimated_tokens")
    return _observer_token_estimate_error(actual_val, est_val)


def compute_token_estimate_abs_error(
    actual_total_tokens: int | None,
    estimated_tokens: int | None,
) -> float | None:
    """Unsigned relative estimation error `abs(estimated - actual) / actual`.

    Returns `None` unless both values are non-null and `actual_total_tokens > 0`.
    """
    actual_val = _validate_opt_nonneg_int(actual_total_tokens, "actual_total_tokens")
    est_val = _validate_opt_nonneg_int(estimated_tokens, "estimated_tokens")
    if actual_val is None or est_val is None or actual_val <= 0:
        return None
    return round(abs(est_val - actual_val) / actual_val, ROUNDING_DECIMALS)


def extract_run_cost_channels(record: dict[str, Any]) -> dict[str, Any]:
    """Return strictly separated measured vs. estimated cost channels for one run record."""
    if not isinstance(record, dict):
        raise ValueError("observer record must be a dict")
    actual_total = _extract_actual_total_tokens(record)
    actual_cost_usd = _validate_opt_finite_float(record.get("actual_cost_usd"), "actual_cost_usd")
    wall_time_sec = _validate_opt_finite_float(record.get("wall_time_sec"), "wall_time_sec")
    estimated_tokens = _validate_opt_nonneg_int(record.get("estimated_tokens"), "estimated_tokens")
    signed_err = compute_token_estimate_error(actual_total, estimated_tokens)
    abs_err = compute_token_estimate_abs_error(actual_total, estimated_tokens)
    return {
        "run_id": record.get("run_id"),
        "arm": record.get("arm"),
        "status": record.get("status"),
        "measured": {
            "channel_class": CHANNEL_CLASS_MEASURED,
            "actual_total_tokens": actual_total,
            "actual_tokens": actual_total,
            "actual_cost_usd": actual_cost_usd,
            "wall_time_sec": wall_time_sec,
        },
        "estimated": {
            "channel_class": CHANNEL_CLASS_ESTIMATED,
            "estimated_tokens": estimated_tokens,
        },
        "token_estimate_error": signed_err,
        "token_estimate_abs_error": abs_err,
    }


def compute_token_estimate_summary(records: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Compute directional bias (`token_estimate_bias_mean`) and headline `token_estimate_mape`."""
    eligible = [r for r in records if is_eligible_run(r)]
    signed_errors: list[float] = []
    abs_errors: list[float] = []
    for rec in eligible:
        actual_total = _extract_actual_total_tokens(rec)
        estimated_tokens = _validate_opt_nonneg_int(rec.get("estimated_tokens"), "estimated_tokens")
        signed_err = compute_token_estimate_error(actual_total, estimated_tokens)
        abs_err = compute_token_estimate_abs_error(actual_total, estimated_tokens)
        if signed_err is not None and abs_err is not None:
            signed_errors.append(signed_err)
            abs_errors.append(abs_err)
    observed = len(signed_errors)
    return {
        "observed": observed,
        "total": len(eligible),
        "token_estimate_bias_mean": (
            round(sum(signed_errors) / observed, ROUNDING_DECIMALS) if observed > 0 else None
        ),
        "token_estimate_mape": (
            round(sum(abs_errors) / observed, ROUNDING_DECIMALS) if observed > 0 else None
        ),
        "null_reason": None if observed > 0 else NULL_REASON_NO_TOKEN_PAIRS,
    }


def compute_cost_per_solved_task_delta(
    left_value: float | None,
    right_value: float | None,
) -> float | None:
    """Compute `left - right` for a cost-per-solved-task channel (`None` if either is `None`)."""
    left_num = _validate_opt_finite_float(left_value, "left_value", allow_negative=True)
    right_num = _validate_opt_finite_float(right_value, "right_value", allow_negative=True)
    if left_num is None or right_num is None:
        return None
    return round(left_num - right_num, ROUNDING_DECIMALS)


def summarize_arm_costs(records: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Summarize all 4 dual-channel cost-per-solved-task channels and token error metrics for an arm."""
    all_records = list(records)
    eligible: list[dict[str, Any]] = []
    excluded_runs = 0
    for rec in all_records:
        if is_eligible_run(rec):
            eligible.append(rec)
        elif rec.get("record_type") in (None, "run_summary"):
            excluded_runs += 1

    eligible_runs = len(eligible)
    timeout_count = sum(1 for r in eligible if r.get("status") == "timed_out")
    solved_count = sum(1 for r in eligible if effective_verified_passed(r) is True)
    extracted = [extract_run_cost_channels(r) for r in eligible]

    channels: dict[str, dict[str, Any]] = {}
    flat_fields: dict[str, Any] = {}
    any_incomplete = False

    for spec in COST_CHANNEL_SPECS:
        field = spec["field"]
        is_estimated = spec["channel_class"] == CHANNEL_CLASS_ESTIMATED
        bucket = "estimated" if is_estimated else "measured"
        values = [item[bucket][field] for item in extracted]
        missing_count = sum(1 for v in values if v is None)
        observed = eligible_runs - missing_count

        if eligible_runs > 0 and missing_count == 0:
            raw_sum = sum(values)  # type: ignore[arg-type]
            total_sum: int | float | None = (
                int(raw_sum) if spec["is_int"] else round(float(raw_sum), ROUNDING_DECIMALS)
            )
        else:
            total_sum = None

        if solved_count == 0:
            per_solved: float | None = None
            null_reason: str | None = NULL_REASON_ZERO_SOLVED
        elif missing_count > 0:
            per_solved = None
            null_reason = NULL_REASON_INCOMPLETE_TELEMETRY
            any_incomplete = True
        else:
            per_solved = round(float(total_sum) / solved_count, ROUNDING_DECIMALS)  # type: ignore[arg-type]
            null_reason = None

        channels[spec["key"]] = {
            "channel_class": spec["channel_class"],
            "unit": spec["unit"],
            "value": per_solved,
            "sum": total_sum,
            "observed": observed,
            "total": eligible_runs,
            "missing_count": missing_count,
            "solved_count": solved_count,
            "null_reason": null_reason,
        }
        flat_fields[spec["sum_key"]] = total_sum
        flat_fields[spec["key"]] = per_solved
        flat_fields[spec["missing_key"]] = missing_count

    if solved_count == 0:
        overall_null_reason: str | None = NULL_REASON_ZERO_SOLVED
    elif any_incomplete:
        overall_null_reason = NULL_REASON_INCOMPLETE_TELEMETRY
    else:
        overall_null_reason = None

    token_est = compute_token_estimate_summary(eligible)
    return {
        "schema_version": PROOF_METRICS_SCHEMA_VERSION,
        "eligible_runs": eligible_runs,
        "excluded_runs": excluded_runs,
        "timeout_count": timeout_count,
        "solved_count": solved_count,
        **flat_fields,
        "cost_per_solved_task_null_reason": overall_null_reason,
        "channels": channels,
        "token_estimate_observed": token_est["observed"],
        "token_estimate_total": token_est["total"],
        "token_estimate_bias_mean": token_est["token_estimate_bias_mean"],
        "token_estimate_mape": token_est["token_estimate_mape"],
        "token_estimate_null_reason": token_est["null_reason"],
        "token_estimate": token_est,
    }


def summarize_batch_costs(records: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Group observer records by arm and compute dual-channel cost summaries and pairwise deltas."""
    grouped: dict[str, list[dict[str, Any]]] = {}
    for rec in records:
        if not isinstance(rec, dict):
            raise ValueError("observer record must be a dict")
        if rec.get("record_type") not in (None, "run_summary"):
            continue
        arm = rec.get("arm")
        if not isinstance(arm, str) or not arm.strip():
            raise ValueError("arm must be a non-empty string")
        grouped.setdefault(arm.strip(), []).append(rec)

    arms = {arm: summarize_arm_costs(grouped[arm]) for arm in sorted(grouped)}
    pairwise_cost_deltas: dict[str, dict[str, float | None]] = {}
    for pair_key, left_arm, right_arm in STANDARD_ARM_PAIRS:
        if left_arm in arms and right_arm in arms:
            pairwise_cost_deltas[pair_key] = {
                spec["key"] + "_delta": compute_cost_per_solved_task_delta(
                    arms[left_arm][spec["key"]],
                    arms[right_arm][spec["key"]],
                )
                for spec in COST_CHANNEL_SPECS
            }
    return {
        "schema_version": PROOF_METRICS_SCHEMA_VERSION,
        "arms": arms,
        "pairwise_cost_deltas": pairwise_cost_deltas,
    }
