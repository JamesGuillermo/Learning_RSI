"""Plan 6 Descriptive Learning Metrics (Phase 6.3).

Zero-dependency Python 3.11+ stdlib module implementing `PLAN_05_P6_METRIC_DICTIONARY.md`
(§1, §2.1, §2.4–§2.7): verified solve rate with anti-survivorship `timed_out` inclusion,
observer repeat-error reduction, SIM ledger repeat-rejection avoidance and post-hoc rework
rate, unreverted regression rate, strict 6-field `match_key` pairing, and pairwise deltas
with direction-aware win/tie/loss counts and raw denominators.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
import math
from pathlib import Path
from typing import Any

from crsi_kit.control_observer import VALID_ARMS, validate_observer_record
from crsi_kit.metrics import detect_post_hoc_fixes
from crsi_kit.proof_metrics import (
    COST_CHANNEL_SPECS, ELIGIBLE_RUN_STATUSES, EXCLUDED_RUN_STATUSES, ROUNDING_DECIMALS,
    compute_cost_per_solved_task_delta, effective_verified_passed, is_eligible_run, summarize_arm_costs,
)
from crsi_kit.sim_store import load_ledger
from crsi_kit.trial_compare import ARM_PAIRS, MATCH_KEY_FIELDS, DuplicateRunError

LEARNING_METRICS_SCHEMA_NAME = "crsi.learning_metrics.v1"
LEARNING_METRICS_SCHEMA_VERSION = "1.0"
HIGHER_IS_BETTER = "higher_is_better"
LOWER_IS_BETTER = "lower_is_better"

_DELTA_METRIC_SPECS: tuple[tuple[str, str, str], ...] = (
    ("verified_solve_rate_delta", "verified_solve_rate", HIGHER_IS_BETTER),
    ("verified_score_mean_delta", "verified_score_mean", HIGHER_IS_BETTER),
    ("repeat_error_count_mean_delta", "repeat_error_count_mean", LOWER_IS_BETTER),
    ("zero_repeat_error_rate_delta", "zero_repeat_error_rate", HIGHER_IS_BETTER),
    ("unreverted_regression_rate_delta", "unreverted_regression_rate", LOWER_IS_BETTER),
    ("wall_time_sec_mean_delta", "wall_time_sec_mean", LOWER_IS_BETTER),
    ("actual_total_tokens_mean_delta", "actual_total_tokens_mean", LOWER_IS_BETTER),
    ("actual_cost_usd_mean_delta", "actual_cost_usd_mean", LOWER_IS_BETTER),
    ("estimated_tokens_mean_delta", "estimated_tokens_mean", LOWER_IS_BETTER),
)


def _match_key_tuple(record: Mapping[str, Any]) -> tuple[str | None, ...]:
    return tuple(record.get(field) for field in MATCH_KEY_FIELDS)


def _match_key_sort_key(key_tuple: tuple[str | None, ...]) -> tuple[tuple[bool, str], ...]:
    return tuple((val is None, "" if val is None else str(val)) for val in key_tuple)


def _key_tuple_to_dict(key_tuple: tuple[str | None, ...]) -> dict[str, str | None]:
    return dict(zip(MATCH_KEY_FIELDS, key_tuple))


def _validate_opt_finite_number(value: Any, field: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field} must be a finite number or null")
    num = float(value)
    if not math.isfinite(num):
        raise ValueError(f"{field} must be finite (NaN/Infinity rejected)")
    return num


def _ratio_block(
    numerator: int, denominator: int, rate: float | None, *,
    num_key: str = "count", den_key: str = "observed", extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    block: dict[str, Any] = {num_key: numerator, den_key: denominator, "rate": rate, "display": _format_ratio_display(numerator, denominator, rate)}
    if extra:
        block.update(extra)
    return block


def _format_ratio_display(numerator: int, denominator: int, rate: float | None) -> str:
    return f"null (0/{denominator})" if (denominator == 0 or rate is None) else f"{numerator}/{denominator} ({rate * 100:.1f}%)"


def _summarize_numeric(values: Sequence[int | float | None], field: str) -> dict[str, Any]:
    non_null = [raw for raw in values if raw is not None and _validate_opt_finite_number(raw, field) is not None]
    observed = len(non_null)
    if observed == 0:
        return {"observed": 0, "total": len(values), "mean": None, "sum": None}
    total_sum = sum(non_null)
    return {
        "observed": observed, "total": len(values),
        "mean": round(float(total_sum) / observed, ROUNDING_DECIMALS),
        "sum": round(float(total_sum), ROUNDING_DECIMALS) if isinstance(total_sum, float) else int(total_sum),
    }


def _delta(left: float | int | None, right: float | int | None) -> float | None:
    return None if (left is None or right is None) else round(float(left) - float(right), ROUNDING_DECIMALS)


def _classify_delta_outcome(delta: float, direction: str) -> str:
    if delta == 0.0:
        return "tie"
    return ("win" if delta > 0.0 else "loss") if direction == HIGHER_IS_BETTER else ("win" if delta < 0.0 else "loss")


def compute_repeat_error_relative_reduction(
    treatment_mean: float | int | None,
    baseline_mean: float | int | None,
) -> float | None:
    """Compute `(baseline_mean - treatment_mean) / baseline_mean` (`None` if `baseline_mean <= 0`)."""
    treat_num = _validate_opt_finite_number(treatment_mean, "treatment_mean")
    base_num = _validate_opt_finite_number(baseline_mean, "baseline_mean")
    if treat_num is None or base_num is None or base_num <= 0.0:
        return None
    return round((base_num - treat_num) / base_num, ROUNDING_DECIMALS)


def summarize_arm_learning_metrics(records: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Compute descriptive learning metrics and composed dual-channel cost metrics for one arm."""
    eligible: list[dict[str, Any]] = []
    excluded_runs = 0
    for raw in records:
        rec = dict(raw)
        if is_eligible_run(rec):
            eligible.append(rec)
        elif rec.get("record_type") in (None, "run_summary"):
            excluded_runs += 1

    ordered = sorted(eligible, key=lambda r: (int(r.get("attempt_index") or 0), str(r.get("run_id") or "")))
    eligible_runs = len(ordered)
    timeout_count = sum(1 for r in ordered if r.get("status") == "timed_out")
    timeout_rate = round(timeout_count / eligible_runs, ROUNDING_DECIMALS) if eligible_runs > 0 else None

    non_null_passed = [p for p in (effective_verified_passed(r) for r in ordered) if p is not None]
    verified_observed = len(non_null_passed)
    solved_count = sum(1 for p in non_null_passed if p is True)
    verified_solve_rate = round(solved_count / verified_observed, ROUNDING_DECIMALS) if verified_observed > 0 else None

    verified_score = _summarize_numeric([r.get("verified_score") for r in ordered], "verified_score")
    wall_time = _summarize_numeric([r.get("wall_time_sec") for r in ordered], "wall_time_sec")
    repeat_errors = _summarize_numeric([r.get("repeat_error_count") for r in ordered], "repeat_error_count")
    actual_tokens = _summarize_numeric(
        [r.get("actual_total_tokens") if r.get("actual_total_tokens") is not None else r.get("actual_tokens") for r in ordered],
        "actual_total_tokens",
    )
    actual_cost = _summarize_numeric([r.get("actual_cost_usd") for r in ordered], "actual_cost_usd")
    estimated_tokens = _summarize_numeric([r.get("estimated_tokens") for r in ordered], "estimated_tokens")

    non_null_repeat = [r.get("repeat_error_count") for r in ordered if r.get("repeat_error_count") is not None]
    zero_repeat_obs = len(non_null_repeat)
    zero_repeat_cnt = sum(1 for v in non_null_repeat if v == 0)
    zero_repeat_rate = round(zero_repeat_cnt / zero_repeat_obs, ROUNDING_DECIMALS) if zero_repeat_obs > 0 else None

    non_null_reg: list[bool] = []
    for r in ordered:
        reg = r.get("unreverted_regression")
        if reg is not None:
            if not isinstance(reg, bool):
                raise ValueError("unreverted_regression must be a bool or null")
            non_null_reg.append(reg)
    reg_obs = len(non_null_reg)
    reg_cnt = sum(1 for v in non_null_reg if v is True)
    reg_rate = round(reg_cnt / reg_obs, ROUNDING_DECIMALS) if reg_obs > 0 else None

    cost_summary = summarize_arm_costs(ordered)
    return {
        "eligible_runs": eligible_runs, "excluded_runs": excluded_runs,
        "attempt_indices": [int(r.get("attempt_index") or 0) for r in ordered],
        "run_ids": [str(r.get("run_id") or "") for r in ordered],
        "timeout_count": timeout_count, "timeout_rate": timeout_rate,
        "timeout": _ratio_block(timeout_count, eligible_runs, timeout_rate, den_key="eligible_total"),
        "solved_count": solved_count, "verified_observed": verified_observed, "verified_solve_rate": verified_solve_rate,
        "verified_solve": _ratio_block(solved_count, verified_observed, verified_solve_rate, num_key="solved_count", extra={"eligible_total": eligible_runs}),
        "verified_score_mean": verified_score["mean"], "verified_score": verified_score,
        "repeat_error_count_mean": repeat_errors["mean"], "repeat_error_count": repeat_errors,
        "zero_repeat_error_count": zero_repeat_cnt, "zero_repeat_error_observed": zero_repeat_obs,
        "zero_repeat_error_rate": zero_repeat_rate,
        "zero_repeat_error": _ratio_block(zero_repeat_cnt, zero_repeat_obs, zero_repeat_rate, extra={"total": eligible_runs}),
        "unreverted_regression_count": reg_cnt, "unreverted_regression_observed": reg_obs,
        "unreverted_regression_rate": reg_rate,
        "unreverted_regression": _ratio_block(reg_cnt, reg_obs, reg_rate, extra={"total": eligible_runs}),
        "wall_time_sec_mean": wall_time["mean"], "wall_time_sec_sum": cost_summary["wall_time_sec_sum"],
        "wall_time_sec_per_solved_task": cost_summary["wall_time_sec_per_solved_task"],
        "actual_total_tokens_mean": actual_tokens["mean"], "actual_total_tokens_sum": cost_summary["actual_total_tokens_sum"],
        "actual_tokens_per_solved_task": cost_summary["actual_tokens_per_solved_task"],
        "actual_cost_usd_mean": actual_cost["mean"], "actual_cost_usd_sum": cost_summary["actual_cost_usd_sum"],
        "actual_cost_usd_per_solved_task": cost_summary["actual_cost_usd_per_solved_task"],
        "estimated_tokens_mean": estimated_tokens["mean"], "estimated_tokens_sum": cost_summary["estimated_tokens_sum"],
        "estimated_tokens_per_solved_task": cost_summary["estimated_tokens_per_solved_task"],
        "cost_per_solved_task_null_reason": cost_summary["cost_per_solved_task_null_reason"],
        "channels": cost_summary["channels"],
        "token_estimate_observed": cost_summary["token_estimate_observed"], "token_estimate_total": cost_summary["token_estimate_total"],
        "token_estimate_bias_mean": cost_summary["token_estimate_bias_mean"], "token_estimate_mape": cost_summary["token_estimate_mape"],
    }


def summarize_sim_ledger_learning_metrics(entries: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Compute chronological SIM ledger post-hoc rework and repeat-rejection avoidance metrics."""
    entry_list = [dict(e) for e in entries if isinstance(e, Mapping)]
    fix_flags = detect_post_hoc_fixes(entry_list)

    accepted_total = rejected_total = baseline_total = repeat_rejection_count = reuse_opportunities = 0
    seen_rejected_pids: set[str] = set()
    post_hoc_fix_ids: list[str] = []

    for idx, entry in enumerate(entry_list):
        eid = str(entry.get("id") or f"idx-{idx}")
        if fix_flags.get(eid, False):
            post_hoc_fix_ids.append(eid)
        verdict = str(entry.get("verdict") or "")
        pid = str(entry.get("problem_id") or "").strip()

        if verdict == "Accepted":
            accepted_total += 1
            if pid and pid in seen_rejected_pids:
                reuse_opportunities += 1
        elif verdict == "Rejected":
            rejected_total += 1
            if pid and pid in seen_rejected_pids:
                reuse_opportunities += 1
                repeat_rejection_count += 1
            if pid:
                seen_rejected_pids.add(pid)
        elif verdict == "Baseline":
            baseline_total += 1

    post_hoc_fix_count = len(post_hoc_fix_ids)
    post_hoc_rework_rate = round(post_hoc_fix_count / accepted_total, ROUNDING_DECIMALS) if accepted_total > 0 else None
    if reuse_opportunities > 0:
        repeat_rejection_rate: float | None = round(repeat_rejection_count / reuse_opportunities, ROUNDING_DECIMALS)
        avoided_count = reuse_opportunities - repeat_rejection_count
        repeat_rejection_avoidance_rate: float | None = round(1.0 - (repeat_rejection_count / reuse_opportunities), ROUNDING_DECIMALS)
    else:
        repeat_rejection_rate = repeat_rejection_avoidance_rate = None
        avoided_count = 0

    return {
        "schema": LEARNING_METRICS_SCHEMA_NAME, "schema_version": LEARNING_METRICS_SCHEMA_VERSION,
        "total_entries": len(entry_list), "accepted_total": accepted_total,
        "rejected_total": rejected_total, "baseline_total": baseline_total,
        "post_hoc_fix_ids": post_hoc_fix_ids, "post_hoc_fix_count": post_hoc_fix_count,
        "post_hoc_rework_rate": post_hoc_rework_rate,
        "post_hoc_rework": _ratio_block(post_hoc_fix_count, accepted_total, post_hoc_rework_rate, num_key="numerator", den_key="denominator"),
        "repeat_rejection_count": repeat_rejection_count, "reuse_opportunities": reuse_opportunities,
        "repeat_rejection_rate": repeat_rejection_rate,
        "repeat_rejection": _ratio_block(repeat_rejection_count, reuse_opportunities, repeat_rejection_rate, num_key="numerator", den_key="denominator"),
        "repeat_rejection_avoided_count": avoided_count,
        "repeat_rejection_avoidance_rate": repeat_rejection_avoidance_rate,
        "repeat_rejection_avoidance": _ratio_block(avoided_count, reuse_opportunities, repeat_rejection_avoidance_rate, num_key="numerator", den_key="denominator"),
    }


def compute_sim_ledger_learning_metrics(project_dir: str | Path = ".", *, ledger_name: str = "sim_ledger.json") -> dict[str, Any]:
    """Load `sim_ledger.json` under `project_dir` and compute SIM ledger learning metrics."""
    ledger_path = Path(project_dir).resolve() / ledger_name
    entries = (load_ledger(ledger_path).get("entries") or []) if ledger_path.exists() else []
    result = summarize_sim_ledger_learning_metrics(entries)
    result["ledger"] = str(ledger_path)
    return result


def _detect_mismatched_groups(
    eligible_by_key: Mapping[tuple[str | None, ...], Mapping[str, list[dict[str, Any]]]],
) -> list[dict[str, Any]]:
    """Flag any task_id whose eligible runs have differing 6-field match keys."""
    keys_by_task: dict[str, list[tuple[str | None, ...]]] = defaultdict(list)
    for key_tuple in sorted(eligible_by_key, key=_match_key_sort_key):
        keys_by_task[str(key_tuple[0])].append(key_tuple)

    mismatched: list[dict[str, Any]] = []
    for task_id in sorted(keys_by_task):
        key_list = keys_by_task[task_id]
        if len(key_list) < 2:
            continue
        differing_fields = [
            field for idx, field in enumerate(MATCH_KEY_FIELDS) if idx > 0 and len({kt[idx] for kt in key_list}) > 1
        ]
        variants = []
        for kt in key_list:
            arm_map = eligible_by_key[kt]
            arms = [arm for arm in VALID_ARMS if arm in arm_map]
            run_ids = [
                str(r["run_id"])
                for arm in arms
                for r in sorted(arm_map[arm], key=lambda x: (int(x["attempt_index"]), str(x["run_id"])))
            ]
            variants.append({"match_key": _key_tuple_to_dict(kt), "arms": arms, "run_ids": run_ids})
        mismatched.append({"task_id": task_id, "differing_fields": differing_fields, "variants": variants})
    return mismatched


def _compute_group_pair_deltas(arm_summaries: Mapping[str, Mapping[str, Any]]) -> dict[str, dict[str, float | None]]:
    deltas: dict[str, dict[str, float | None]] = {}
    for left_arm, right_arm in ARM_PAIRS:
        if left_arm not in arm_summaries or right_arm not in arm_summaries:
            continue
        left, right = arm_summaries[left_arm], arm_summaries[right_arm]
        pair_deltas: dict[str, float | None] = {
            delta_key: _delta(left[field_key], right[field_key]) for delta_key, field_key, _ in _DELTA_METRIC_SPECS
        }
        pair_deltas["repeat_error_relative_reduction"] = compute_repeat_error_relative_reduction(
            left["repeat_error_count_mean"], right["repeat_error_count_mean"]
        )
        for spec in COST_CHANNEL_SPECS:
            pair_deltas[f"{spec['key']}_delta"] = compute_cost_per_solved_task_delta(left[spec["key"]], right[spec["key"]])
        deltas[f"{left_arm}_vs_{right_arm}"] = pair_deltas
    return deltas


def _aggregate_delta_series(values: Sequence[float | None], direction: str) -> dict[str, Any]:
    non_null = [v for v in values if v is not None]
    observed = len(non_null)
    wins = ties = losses = 0
    for val in non_null:
        outcome = _classify_delta_outcome(val, direction)
        wins += int(outcome == "win")
        ties += int(outcome == "tie")
        losses += int(outcome == "loss")
    return {
        "direction": direction, "observed": observed, "paired_group_count": len(values),
        "mean": round(sum(non_null) / observed, ROUNDING_DECIMALS) if observed > 0 else None,
        "wins": wins, "ties": ties, "losses": losses, "group_deltas": list(values),
    }


def _compute_overall_pairwise_deltas(
    matched_groups: Sequence[Mapping[str, Any]],
    eligible_by_key: Mapping[tuple[str | None, ...], Mapping[str, list[dict[str, Any]]]],
) -> dict[str, dict[str, Any]]:
    overall: dict[str, dict[str, Any]] = {}
    all_specs = [(k, d) for k, _, d in _DELTA_METRIC_SPECS] + [
        ("repeat_error_relative_reduction", HIGHER_IS_BETTER),
        *((f"{spec['key']}_delta", LOWER_IS_BETTER) for spec in COST_CHANNEL_SPECS),
    ]
    for left_arm, right_arm in ARM_PAIRS:
        pair_key = f"{left_arm}_vs_{right_arm}"
        paired_groups = [g for g in matched_groups if pair_key in g["pairwise_deltas"]]
        if not paired_groups:
            continue
        left_runs: list[dict[str, Any]] = []
        right_runs: list[dict[str, Any]] = []
        for g in paired_groups:
            kt = tuple(g["match_key"][field] for field in MATCH_KEY_FIELDS)
            left_runs.extend(eligible_by_key[kt][left_arm])
            right_runs.extend(eligible_by_key[kt][right_arm])
        left_overall = summarize_arm_learning_metrics(left_runs)
        right_overall = summarize_arm_learning_metrics(right_runs)
        overall[pair_key] = {
            "left_arm": left_arm, "right_arm": right_arm, "paired_group_count": len(paired_groups),
            "deltas": {k: _aggregate_delta_series([g["pairwise_deltas"][pair_key][k] for g in paired_groups], d) for k, d in all_specs},
            "repeat_error_relative_reduction_overall": compute_repeat_error_relative_reduction(
                left_overall["repeat_error_count_mean"], right_overall["repeat_error_count_mean"]
            ),
            "cost_per_solved_task_deltas": {
                f"{spec['key']}_delta": compute_cost_per_solved_task_delta(left_overall[spec["key"]], right_overall[spec["key"]])
                for spec in COST_CHANNEL_SPECS
            },
        }
    return overall


def compute_descriptive_learning_metrics(records: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Compute strictly paired descriptive learning metrics with anti-survivorship timeout handling."""
    seen_run_ids: set[str] = set()
    seen_slots: set[tuple[tuple[str | None, ...], str, int]] = set()
    ignored_command_events = total_run_summaries = total_eligible_runs = total_timeout_count = 0
    exclusions: list[dict[str, Any]] = []
    eligible_by_key: dict[tuple[str | None, ...], dict[str, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))

    for raw in records:
        validated = validate_observer_record(dict(raw))
        if validated["record_type"] != "run_summary":
            ignored_command_events += 1
            continue
        total_run_summaries += 1
        run_id = str(validated["run_id"])
        if run_id in seen_run_ids:
            raise DuplicateRunError(f"Duplicate run_id detected: '{run_id}'")
        seen_run_ids.add(run_id)

        key_tuple = _match_key_tuple(validated)
        status = validated["status"]
        if status in EXCLUDED_RUN_STATUSES:
            exclusions.append({
                "run_id": run_id, "batch_id": validated["batch_id"], "task_id": validated["task_id"],
                "attempt_index": validated["attempt_index"], "arm": validated["arm"], "status": status,
                "exclusion_reason": validated["exclusion_reason"], "match_key": _key_tuple_to_dict(key_tuple),
            })
            continue
        if status not in ELIGIBLE_RUN_STATUSES:
            raise ValueError(f"Unsupported run status '{status}'")

        slot = (key_tuple, str(validated["arm"]), int(validated["attempt_index"]))
        if slot in seen_slots:
            raise DuplicateRunError(
                f"Duplicate eligible run for task={validated['task_id']}, arm={validated['arm']}, attempt_index={validated['attempt_index']}"
            )
        seen_slots.add(slot)
        total_eligible_runs += 1
        total_timeout_count += int(status == "timed_out")
        eligible_by_key[key_tuple][str(validated["arm"])].append(validated)

    exclusions.sort(key=lambda e: (e["task_id"], e["arm"], int(e["attempt_index"]), e["run_id"]))
    mismatched_groups = _detect_mismatched_groups(eligible_by_key)

    matched_groups: list[dict[str, Any]] = []
    unmatched_groups: list[dict[str, Any]] = []
    matched_runs_by_arm: dict[str, list[dict[str, Any]]] = defaultdict(list)
    min_observed_attempts: int | None = None

    for key_tuple in sorted(eligible_by_key, key=_match_key_sort_key):
        arm_map = eligible_by_key[key_tuple]
        present_arms = [arm for arm in VALID_ARMS if arm in arm_map]
        key_dict = _key_tuple_to_dict(key_tuple)

        if len(present_arms) < 2:
            only_arm = present_arms[0]
            runs = sorted(arm_map[only_arm], key=lambda r: (int(r["attempt_index"]), str(r["run_id"])))
            unmatched_groups.append({"match_key": key_dict, "arm": only_arm, "run_count": len(runs), "run_ids": [str(r["run_id"]) for r in runs]})
            continue

        arm_summaries = {arm: summarize_arm_learning_metrics(arm_map[arm]) for arm in present_arms}
        group_min_attempts = min(arm_summaries[arm]["eligible_runs"] for arm in present_arms)
        min_observed_attempts = group_min_attempts if min_observed_attempts is None else min(min_observed_attempts, group_min_attempts)
        for arm in present_arms:
            matched_runs_by_arm[arm].extend(arm_map[arm])
        matched_groups.append({
            "match_key": key_dict, "arms_present": present_arms, "min_attempts_per_arm": group_min_attempts,
            "arms": arm_summaries, "pairwise_deltas": _compute_group_pair_deltas(arm_summaries),
        })

    return {
        "schema": LEARNING_METRICS_SCHEMA_NAME, "schema_version": LEARNING_METRICS_SCHEMA_VERSION,
        "match_key_fields": list(MATCH_KEY_FIELDS),
        "counts": {
            "total_run_summaries": total_run_summaries, "ignored_command_events": ignored_command_events,
            "eligible_runs": total_eligible_runs, "timeout_count": total_timeout_count,
            "matched_groups": len(matched_groups), "matched_tasks": len({g["match_key"]["task_id"] for g in matched_groups}),
            "unmatched_groups": len(unmatched_groups), "mismatched_groups": len(mismatched_groups),
            "exclusions": len(exclusions), "min_attempts_per_arm_observed": min_observed_attempts,
        },
        "arms": {arm: summarize_arm_learning_metrics(matched_runs_by_arm[arm]) for arm in VALID_ARMS if arm in matched_runs_by_arm},
        "pairwise_deltas": _compute_overall_pairwise_deltas(matched_groups, eligible_by_key),
        "matched_groups": matched_groups, "unmatched_groups": unmatched_groups,
        "mismatched_groups": mismatched_groups, "exclusions": exclusions,
    }
