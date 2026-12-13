"""Matched paired comparator for passive observer runs across Arms A/B/C (Plan 5, Phase 5.4).

Zero-dependency Python 3.11+ stdlib module implementing:
- Strict 6-field matching: (task_id, protocol_version, provider, model_id, model_version, repo_commit_sha)
- Fail-closed mismatch detection and duplicate-run rejection (never pairs mismatched runs)
- Explicit exclusions accounting and strict null telemetry preservation (never coerces unknown values to 0)
- Conservative evidence-tier rollup and honest small-N / single-run tagging (MEASUREMENT_PROTOCOL.md §4-6)
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any, Mapping, Sequence

from crsi_kit.control_observer import VALID_ARMS, VALID_EVIDENCE_TIERS, load_observer_records, validate_observer_record

COMPARE_SCHEMA_VERSION = "1.0"
COMPARE_SCHEMA_NAME = "crsi.trial_compare.v1"
MATCH_KEY_FIELDS: tuple[str, ...] = ("task_id", "protocol_version", "provider", "model_id", "model_version", "repo_commit_sha")
MODEL_METADATA_FIELDS: tuple[str, ...] = ("provider", "model_id", "model_version")
DEFAULT_MIN_MATCHED_TASKS = 10
DEFAULT_MIN_ATTEMPTS_PER_ARM = 2
INSUFFICIENT_EVIDENCE_LABEL = "descriptive / insufficient evidence"
SUFFICIENT_EVIDENCE_LABEL = "sufficient_for_protocol_comparison"

EVIDENCE_TIER_RANK: dict[str, int] = {tier: idx for idx, tier in enumerate(VALID_EVIDENCE_TIERS)}
EVIDENCE_TIER_ALIASES: dict[str, str] = {
    "human_trial": "paired_human_trial",
    "pilot_subagent": "dev_signal",
    "independent_qa": "held_out_repeated_runs",
}
ARM_PAIRS: tuple[tuple[str, str], ...] = (
    ("arm_c_full_crsi", "arm_a_control"),
    ("arm_c_full_crsi", "arm_b_fts5"),
    ("arm_b_fts5", "arm_a_control"),
)
_DELTA_SPECS: tuple[tuple[str, str, str], ...] = (
    ("verified_pass_rate_delta", "verified_passed", "rate"),
    ("verified_score_mean_delta", "verified_score", "mean"),
    ("wall_time_sec_mean_delta", "wall_time_sec", "mean"),
    ("repeat_error_count_mean_delta", "repeat_error_count", "mean"),
    ("unreverted_regression_rate_delta", "unreverted_regression", "rate"),
    ("actual_total_tokens_mean_delta", "actual_total_tokens", "mean"),
    ("actual_cost_usd_mean_delta", "actual_cost_usd", "mean"),
    ("estimated_tokens_mean_delta", "estimated_tokens", "mean"),
)


class DuplicateRunError(ValueError):
    """Raised when duplicate run_id or duplicate (match_key, arm, attempt_index) runs are detected."""


def normalize_evidence_tier(tier: str) -> str:
    """Normalize a canonical or Plan 5.4 alias evidence tier string fail-closed."""
    if not isinstance(tier, str) or not tier.strip():
        raise ValueError("evidence_tier must be a non-empty string")
    cleaned = tier.strip()
    mapped = EVIDENCE_TIER_ALIASES.get(cleaned, cleaned)
    if mapped not in EVIDENCE_TIER_RANK:
        allowed = VALID_EVIDENCE_TIERS + tuple(sorted(EVIDENCE_TIER_ALIASES))
        raise ValueError(f"Invalid evidence_tier '{cleaned}' (allowed: {allowed})")
    return mapped


def extract_match_key(record: Mapping[str, Any]) -> dict[str, str | None]:
    """Return the exact 6-field matching key dictionary for an observer record."""
    return {field: record.get(field) for field in MATCH_KEY_FIELDS}


def _match_key_tuple(record: Mapping[str, Any]) -> tuple[str | None, ...]:
    return tuple(record.get(field) for field in MATCH_KEY_FIELDS)


def _match_key_sort_key(key_tuple: tuple[str | None, ...]) -> tuple[tuple[bool, str], ...]:
    return tuple((val is None, "" if val is None else str(val)) for val in key_tuple)


def _key_tuple_to_dict(key_tuple: tuple[str | None, ...]) -> dict[str, str | None]:
    return dict(zip(MATCH_KEY_FIELDS, key_tuple))


def _is_unpinned(key_tuple: tuple[str | None, ...]) -> bool:
    key_map = _key_tuple_to_dict(key_tuple)
    return any(key_map[field] is None for field in MODEL_METADATA_FIELDS)


def _summarize_bool(values: Sequence[bool | None]) -> dict[str, Any]:
    non_null = [v for v in values if v is not None]
    true_count = sum(1 for v in non_null if v is True)
    observed = len(non_null)
    return {
        "true_count": true_count,
        "false_count": observed - true_count,
        "observed": observed,
        "total": len(values),
        "rate": round(true_count / observed, 6) if observed > 0 else None,
    }


def _summarize_numeric(values: Sequence[int | float | None]) -> dict[str, Any]:
    non_null = [v for v in values if v is not None]
    observed = len(non_null)
    if observed == 0:
        return {"observed": 0, "total": len(values), "mean": None, "sum": None}
    total_sum = sum(non_null)
    return {"observed": observed, "total": len(values), "mean": round(total_sum / observed, 6), "sum": round(total_sum, 6) if isinstance(total_sum, float) else total_sum}


def _delta(left: float | int | None, right: float | int | None) -> float | None:
    return None if (left is None or right is None) else round(float(left) - float(right), 6)


def _summarize_arm_runs(runs: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    ordered = sorted(runs, key=lambda r: (int(r["attempt_index"]), str(r["run_id"])))
    return {
        "run_count": len(ordered),
        "attempt_indices": [int(r["attempt_index"]) for r in ordered],
        "run_ids": [str(r["run_id"]) for r in ordered],
        "verified_passed": _summarize_bool([r["verified_passed"] for r in ordered]),
        "verified_score": _summarize_numeric([r["verified_score"] for r in ordered]),
        "wall_time_sec": _summarize_numeric([r["wall_time_sec"] for r in ordered]),
        "command_count": _summarize_numeric([r["command_count"] for r in ordered]),
        "repeat_error_count": _summarize_numeric([r["repeat_error_count"] for r in ordered]),
        "unreverted_regression": _summarize_bool([r["unreverted_regression"] for r in ordered]),
        "actual_total_tokens": _summarize_numeric([r["actual_total_tokens"] for r in ordered]),
        "actual_cost_usd": _summarize_numeric([r["actual_cost_usd"] for r in ordered]),
        "estimated_tokens": _summarize_numeric([r["estimated_tokens"] for r in ordered]),
        "token_estimate_error": _summarize_numeric([r["token_estimate_error"] for r in ordered]),
    }


def _compute_pair_deltas(arm_summaries: Mapping[str, Mapping[str, Any]]) -> dict[str, dict[str, float | None]]:
    deltas: dict[str, dict[str, float | None]] = {}
    for left_arm, right_arm in ARM_PAIRS:
        if left_arm not in arm_summaries or right_arm not in arm_summaries:
            continue
        left, right = arm_summaries[left_arm], arm_summaries[right_arm]
        deltas[f"{left_arm}_vs_{right_arm}"] = {
            name: _delta(left[field][stat], right[field][stat]) for name, field, stat in _DELTA_SPECS
        }
    return deltas


def _detect_mismatched_groups(
    completed_by_key: Mapping[tuple[str | None, ...], Mapping[str, list[dict[str, Any]]]],
) -> list[dict[str, Any]]:
    """Flag any task_id whose completed runs have differing protocol/model/commit matching keys."""
    keys_by_task: dict[str, list[tuple[str | None, ...]]] = defaultdict(list)
    for key_tuple in sorted(completed_by_key, key=_match_key_sort_key):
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
            arm_map = completed_by_key[kt]
            arms = [arm for arm in VALID_ARMS if arm in arm_map]
            run_ids = [
                str(r["run_id"])
                for arm in arms
                for r in sorted(arm_map[arm], key=lambda x: (int(x["attempt_index"]), str(x["run_id"])))
            ]
            variants.append({"match_key": _key_tuple_to_dict(kt), "arms": arms, "run_ids": run_ids})
        mismatched.append({"task_id": task_id, "differing_fields": differing_fields, "variants": variants})
    return mismatched


def _compute_overall_pairwise_deltas(matched_groups: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """Aggregate paired deltas across matched groups where both arms are present."""
    overall: dict[str, dict[str, Any]] = {}
    for left_arm, right_arm in ARM_PAIRS:
        pair_key = f"{left_arm}_vs_{right_arm}"
        paired_groups = [g for g in matched_groups if pair_key in g["pairwise_deltas"]]
        if not paired_groups:
            continue
        overall[pair_key] = {
            "left_arm": left_arm,
            "right_arm": right_arm,
            "paired_group_count": len(paired_groups),
            "deltas": {
                name: _summarize_numeric([g["pairwise_deltas"][pair_key][name] for g in paired_groups])
                for name, _, _ in _DELTA_SPECS
            },
        }
    return overall


def _build_exclusion(record: Mapping[str, Any], key_tuple: tuple[str | None, ...], *, status: str | None = None, reason: str | None = None) -> dict[str, Any]:
    return {
        "run_id": record["run_id"], "batch_id": record["batch_id"], "task_id": record["task_id"],
        "attempt_index": record["attempt_index"], "arm": record["arm"], "status": status or record["status"],
        "exclusion_reason": reason or record["exclusion_reason"], "match_key": _key_tuple_to_dict(key_tuple),
    }


def compare_trial_runs(
    records: Sequence[Mapping[str, Any]],
    *,
    min_matched_tasks: int = DEFAULT_MIN_MATCHED_TASKS,
    min_attempts_per_arm: int = DEFAULT_MIN_ATTEMPTS_PER_ARM,
    require_pinned_model: bool = False,
    evidence_tier_override: str | None = None,
) -> dict[str, Any]:
    """Strictly match and compare passive observer `run_summary` records across Arms A/B/C."""
    if isinstance(min_matched_tasks, bool) or not isinstance(min_matched_tasks, int) or min_matched_tasks < 1:
        raise ValueError("min_matched_tasks must be an integer >= 1")
    if isinstance(min_attempts_per_arm, bool) or not isinstance(min_attempts_per_arm, int) or min_attempts_per_arm < 1:
        raise ValueError("min_attempts_per_arm must be an integer >= 1")
    override_tier = normalize_evidence_tier(evidence_tier_override) if evidence_tier_override is not None else None

    seen_run_ids: set[str] = set()
    seen_slots: set[tuple[tuple[str | None, ...], str, int]] = set()
    ignored_command_events = 0
    total_run_summaries = 0
    exclusions: list[dict[str, Any]] = []
    completed_by_key: dict[tuple[str | None, ...], dict[str, list[dict[str, Any]]]] = defaultdict(
        lambda: defaultdict(list)
    )
    all_summary_tiers: set[str] = set()

    for raw in records:
        validated = validate_observer_record(dict(raw))
        if validated["record_type"] != "run_summary":
            ignored_command_events += 1
            continue
        total_run_summaries += 1
        run_id = validated["run_id"]
        if run_id in seen_run_ids:
            raise DuplicateRunError(f"Duplicate run_id detected: '{run_id}'")
        seen_run_ids.add(run_id)
        all_summary_tiers.add(validated["evidence_tier"])

        key_tuple = _match_key_tuple(validated)
        if validated["status"] != "completed":
            exclusions.append(_build_exclusion(validated, key_tuple))
            continue
        if require_pinned_model and _is_unpinned(key_tuple):
            exclusions.append(_build_exclusion(validated, key_tuple, status="excluded_unpinned", reason="unpinned_model_metadata_refused"))
            continue

        slot = (key_tuple, validated["arm"], int(validated["attempt_index"]))
        if slot in seen_slots:
            raise DuplicateRunError(
                f"Duplicate completed run for task={validated['task_id']}, arm={validated['arm']}, attempt_index={validated['attempt_index']}"
            )
        seen_slots.add(slot)
        completed_by_key[key_tuple][validated["arm"]].append(validated)

    exclusions.sort(key=lambda e: (e["task_id"], e["arm"], int(e["attempt_index"]), e["run_id"]))
    mismatched_groups = _detect_mismatched_groups(completed_by_key)

    matched_groups: list[dict[str, Any]] = []
    unmatched_groups: list[dict[str, Any]] = []
    matched_runs_by_arm: dict[str, list[dict[str, Any]]] = defaultdict(list)
    matched_tiers: set[str] = set()
    any_unpinned = False
    min_observed_attempts: int | None = None

    for key_tuple in sorted(completed_by_key, key=_match_key_sort_key):
        arm_map = completed_by_key[key_tuple]
        present_arms = [arm for arm in VALID_ARMS if arm in arm_map]
        key_dict, unpinned = _key_tuple_to_dict(key_tuple), _is_unpinned(key_tuple)

        if len(present_arms) < 2:
            only_arm = present_arms[0]
            runs = sorted(arm_map[only_arm], key=lambda r: (int(r["attempt_index"]), str(r["run_id"])))
            unmatched_groups.append(
                {"match_key": key_dict, "arm": only_arm, "run_count": len(runs), "run_ids": [str(r["run_id"]) for r in runs], "unpinned_model_metadata": unpinned}
            )
            continue

        any_unpinned = any_unpinned or unpinned
        arm_summaries = {arm: _summarize_arm_runs(arm_map[arm]) for arm in present_arms}
        group_min_attempts = min(arm_summaries[arm]["run_count"] for arm in present_arms)
        min_observed_attempts = group_min_attempts if min_observed_attempts is None else min(min_observed_attempts, group_min_attempts)
        group_tiers = sorted({r["evidence_tier"] for arm in present_arms for r in arm_map[arm]}, key=lambda t: EVIDENCE_TIER_RANK[t])
        for arm in present_arms:
            matched_runs_by_arm[arm].extend(arm_map[arm])
            matched_tiers.update(r["evidence_tier"] for r in arm_map[arm])

        matched_groups.append(
            {
                "match_key": key_dict,
                "arms_present": present_arms,
                "unpinned_model_metadata": unpinned,
                "min_attempts_per_arm": group_min_attempts,
                "evidence_tiers_observed": group_tiers,
                "arms": arm_summaries,
                "pairwise_deltas": _compute_pair_deltas(arm_summaries),
            }
        )

    observed_tiers = sorted(matched_tiers or all_summary_tiers, key=lambda t: EVIDENCE_TIER_RANK[t])
    effective_tier = override_tier if override_tier is not None else (observed_tiers[0] if observed_tiers else "mechanism_test")
    matched_task_count = len({g["match_key"]["task_id"] for g in matched_groups})

    insufficiency_reasons: list[str] = []
    if matched_task_count == 0:
        insufficiency_reasons.append("no_matched_pairs")
    elif matched_task_count < min_matched_tasks:
        insufficiency_reasons.append(f"matched_tasks_below_minimum ({matched_task_count} < {min_matched_tasks})")
    if min_observed_attempts is not None and min_observed_attempts < min_attempts_per_arm:
        insufficiency_reasons.append(f"attempts_per_arm_below_minimum ({min_observed_attempts} < {min_attempts_per_arm})")
    if effective_tier in {"mechanism_test", "dev_signal", "held_out_single_run"}:
        insufficiency_reasons.append(f"evidence_tier_not_repeated_held_out ({effective_tier})")
    if any_unpinned:
        insufficiency_reasons.append("unpinned_model_metadata")
    if mismatched_groups:
        insufficiency_reasons.append(f"mismatched_groups_detected ({len(mismatched_groups)})")

    return {
        "schema": COMPARE_SCHEMA_NAME,
        "schema_version": COMPARE_SCHEMA_VERSION,
        "match_key_fields": list(MATCH_KEY_FIELDS),
        "evidence_tier": effective_tier,
        "evidence_tiers_observed": observed_tiers,
        "mixed_evidence_tiers": len(observed_tiers) > 1,
        "evidence_label": INSUFFICIENT_EVIDENCE_LABEL if insufficiency_reasons else SUFFICIENT_EVIDENCE_LABEL,
        "is_sufficient": not insufficiency_reasons,
        "insufficiency_reasons": insufficiency_reasons,
        "thresholds": {
            "min_matched_tasks": min_matched_tasks,
            "min_attempts_per_arm": min_attempts_per_arm,
            "require_pinned_model": require_pinned_model,
        },
        "counts": {
            "total_run_summaries": total_run_summaries,
            "ignored_command_events": ignored_command_events,
            "matched_groups": len(matched_groups),
            "matched_tasks": matched_task_count,
            "unmatched_groups": len(unmatched_groups),
            "mismatched_groups": len(mismatched_groups),
            "exclusions": len(exclusions),
            "min_attempts_per_arm_observed": min_observed_attempts,
        },
        "unpinned_model_metadata": any_unpinned,
        "arm_summaries": {arm: _summarize_arm_runs(matched_runs_by_arm[arm]) for arm in VALID_ARMS if arm in matched_runs_by_arm},
        "pairwise_deltas": _compute_overall_pairwise_deltas(matched_groups),
        "matched_groups": matched_groups,
        "unmatched_groups": unmatched_groups,
        "mismatched_groups": mismatched_groups,
        "exclusions": exclusions,
    }


def compare_observer_logs(
    log_paths: str | Path | Sequence[str | Path],
    *,
    min_matched_tasks: int = DEFAULT_MIN_MATCHED_TASKS,
    min_attempts_per_arm: int = DEFAULT_MIN_ATTEMPTS_PER_ARM,
    require_pinned_model: bool = False,
    evidence_tier_override: str | None = None,
) -> dict[str, Any]:
    """Load one or more observer JSONL files fail-loudly and compare matched runs."""
    paths = [log_paths] if isinstance(log_paths, (str, Path)) else list(log_paths)
    records: list[dict[str, Any]] = []
    source_files: list[str] = []
    for path_item in paths:
        resolved = Path(path_item).expanduser().resolve()
        source_files.append(resolved.name)
        records.extend(load_observer_records(resolved))
    report = compare_trial_runs(
        records,
        min_matched_tasks=min_matched_tasks,
        min_attempts_per_arm=min_attempts_per_arm,
        require_pinned_model=require_pinned_model,
        evidence_tier_override=evidence_tier_override,
    )
    report["source_files"] = source_files
    return report


def _fmt_ratio(summary: Mapping[str, Any]) -> str:
    if summary["observed"] == 0 or summary["rate"] is None:
        return f"null (0/{summary['total']})"
    return f"{summary['true_count']}/{summary['observed']} ({summary['rate'] * 100:.1f}%)"


def _fmt_num(summary: Mapping[str, Any]) -> str:
    if summary["observed"] == 0 or summary["mean"] is None:
        return f"null (0/{summary['total']})"
    return f"{summary['mean']} ({summary['observed']}/{summary['total']})"


def format_comparison_markdown(report: Mapping[str, Any]) -> str:
    """Render a concise, honest Markdown table from a `compare_trial_runs` report."""
    counts = report["counts"]
    lines = [
        "# Matched Paired Trial Comparison",
        "",
        f"- **Evidence Tier:** `{report['evidence_tier']}`",
        f"- **Evidence Status:** `{report['evidence_label']}`",
        f"- **Matched Tasks / Groups:** `{counts['matched_tasks']}` tasks (`{counts['matched_groups']}` groups)",
        f"- **Unmatched / Mismatched / Exclusions:** `{counts['unmatched_groups']}` / `{counts['mismatched_groups']}` / `{counts['exclusions']}`",
    ]
    if report["insufficiency_reasons"]:
        lines.append(f"- **Insufficiency Reasons:** {', '.join(report['insufficiency_reasons'])}")
    lines.extend(
        [
            "",
            "| Arm | Runs | Verified Passed | Mean Score | Repeat Errors | Actual Tokens | Actual Cost USD | Est. Tokens |",
            "| :--- | ---: | :--- | :--- | :--- | :--- | :--- | :--- |",
        ]
    )
    for arm, summary in report["arm_summaries"].items():
        lines.append(
            f"| `{arm}` | {summary['run_count']} | {_fmt_ratio(summary['verified_passed'])} | "
            f"{_fmt_num(summary['verified_score'])} | {_fmt_num(summary['repeat_error_count'])} | "
            f"{_fmt_num(summary['actual_total_tokens'])} | {_fmt_num(summary['actual_cost_usd'])} | "
            f"{_fmt_num(summary['estimated_tokens'])} |"
        )
    if report["mismatched_groups"]:
        lines.extend(["", "## Mismatched Groups (Refused Pairing)"])
        for item in report["mismatched_groups"]:
            lines.append(f"- `{item['task_id']}`: differing fields = `{', '.join(item['differing_fields'])}`")
    if report["exclusions"]:
        lines.extend(["", "## Explicit Exclusions"])
        for exc in report["exclusions"]:
            lines.append(
                f"- `{exc['run_id']}` (`{exc['task_id']}` / `{exc['arm']}` / attempt {exc['attempt_index']}): "
                f"`{exc['status']}` — {exc['exclusion_reason']}"
            )
    return "\n".join(lines) + "\n"
