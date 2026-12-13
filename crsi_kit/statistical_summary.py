"""Plan 6 Conservative Statistical Summary (Phase 6.4).

Zero-dependency Python 3.11+ stdlib module implementing `PLAN_05_P6_METRIC_DICTIONARY.md` (§3):
- Evidence sufficiency gating & mandatory `"descriptive / insufficient evidence"` auto-tagging
  across all 5 ratified conditions (matched_tasks, attempts_per_arm, evidence_tier rollup,
  unpinned model metadata, and mismatched groups).
- Strict inferential suppression (`inferential_stats_suppressed = True`, inferential fields
  strictly `None` / `null`) whenever evidence is insufficient.
- Conservative paired nonparametric summaries ONLY when `is_sufficient == True`:
  exact two-sided sign test (`math.comb` + `Fraction`, ignoring exact 0 ties) and
  deterministic seeded percentile bootstrap CI (`random.Random(seed)` with recorded seed).
- Always-present explicit scope caveats (no causal generalization beyond tested suite,
  pinned model/version, and repo snapshot) alongside raw counts, exclusions, and timeouts.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from fractions import Fraction
import math
from pathlib import Path
import random
from typing import Any

from crsi_kit.control_observer import load_observer_records
from crsi_kit.learning_metrics import compute_descriptive_learning_metrics
from crsi_kit.proof_metrics import ROUNDING_DECIMALS
from crsi_kit.trial_compare import (
    DEFAULT_MIN_ATTEMPTS_PER_ARM,
    DEFAULT_MIN_MATCHED_TASKS,
    EVIDENCE_TIER_RANK,
    INSUFFICIENT_EVIDENCE_LABEL,
    MATCH_KEY_FIELDS,
    MODEL_METADATA_FIELDS,
    SUFFICIENT_EVIDENCE_LABEL,
    normalize_evidence_tier,
)

STATISTICAL_SUMMARY_SCHEMA_NAME = "crsi.statistical_summary.v1"
STATISTICAL_SUMMARY_SCHEMA_VERSION = "1.0"
DEFAULT_BOOTSTRAP_SEED = 20261213
DEFAULT_BOOTSTRAP_RESAMPLES = 2000
DEFAULT_CONFIDENCE_LEVEL = 0.95
MIN_BOOTSTRAP_RESAMPLES = 100

INSUFFICIENT_EVIDENCE_TIERS = frozenset({"mechanism_test", "dev_signal", "held_out_single_run"})
NULL_REASON_NO_NONZERO_DELTAS = "no_nonzero_deltas"
NULL_REASON_NO_OBSERVED_DELTAS = "no_observed_deltas"


def _validate_int(value: Any, field: str, *, minimum: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{field} must be an integer")
    if minimum is not None and value < minimum:
        raise ValueError(f"{field} must be >= {minimum} (got {value})")
    return value


def _validate_finite_float(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field} must be a finite number")
    num = float(value)
    if not math.isfinite(num):
        raise ValueError(f"{field} must be finite (NaN/Infinity rejected)")
    return num


def _clean_finite_deltas(deltas: Sequence[float | int | None]) -> list[float]:
    return [_validate_finite_float(val, "delta") for val in deltas if val is not None]


def _percentile(sorted_values: Sequence[float], quantile: float) -> float:
    if len(sorted_values) == 1:
        return sorted_values[0]
    pos = quantile * (len(sorted_values) - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    return sorted_values[lo] + (pos - lo) * (sorted_values[hi] - sorted_values[lo])


def exact_two_sided_sign_test(deltas: Sequence[float | int | None]) -> dict[str, Any]:
    """Compute exact two-sided binomial sign test over paired deltas (ignoring exact zero ties)."""
    non_null = _clean_finite_deltas(deltas)
    n_positive = sum(1 for d in non_null if d > 0.0)
    n_negative = sum(1 for d in non_null if d < 0.0)
    n_ties = sum(1 for d in non_null if d == 0.0)
    n_nonzero = n_positive + n_negative

    if n_nonzero == 0:
        p_value: float | None = None
        null_reason: str | None = NULL_REASON_NO_NONZERO_DELTAS
    else:
        k = min(n_positive, n_negative)
        tail_sum = sum(math.comb(n_nonzero, i) for i in range(k + 1))
        raw_p = float(Fraction(2 * tail_sum, 1 << n_nonzero))
        p_value = round(min(1.0, raw_p), ROUNDING_DECIMALS)
        null_reason = None

    return {
        "method": "exact_two_sided_sign_test",
        "observed": len(non_null),
        "total": len(deltas),
        "n_positive": n_positive,
        "n_negative": n_negative,
        "n_ties": n_ties,
        "n_nonzero": n_nonzero,
        "p_value": p_value,
        "null_reason": null_reason,
    }


def seeded_bootstrap_ci(
    deltas: Sequence[float | int | None],
    *,
    seed: int = DEFAULT_BOOTSTRAP_SEED,
    resamples: int = DEFAULT_BOOTSTRAP_RESAMPLES,
    confidence_level: float = DEFAULT_CONFIDENCE_LEVEL,
) -> dict[str, Any]:
    """Compute a deterministic seeded percentile bootstrap CI for the mean of paired deltas."""
    seed_val = _validate_int(seed, "seed")
    resamples_val = _validate_int(resamples, "resamples", minimum=MIN_BOOTSTRAP_RESAMPLES)
    conf_val = _validate_finite_float(confidence_level, "confidence_level")
    if not (0.0 < conf_val < 1.0):
        raise ValueError(f"confidence_level must be in (0.0, 1.0) (got {conf_val})")

    non_null = _clean_finite_deltas(deltas)
    observed = len(non_null)
    if observed == 0:
        return {
            "method": "percentile_bootstrap",
            "seed": seed_val,
            "resamples": resamples_val,
            "confidence_level": conf_val,
            "observed": 0,
            "total": len(deltas),
            "observed_mean": None,
            "ci_low": None,
            "ci_high": None,
            "null_reason": NULL_REASON_NO_OBSERVED_DELTAS,
        }

    rng = random.Random(seed_val)
    boot_means = sorted(
        sum(non_null[rng.randrange(observed)] for _ in range(observed)) / observed
        for _ in range(resamples_val)
    )
    alpha = 1.0 - conf_val
    return {
        "method": "percentile_bootstrap",
        "seed": seed_val,
        "resamples": resamples_val,
        "confidence_level": conf_val,
        "observed": observed,
        "total": len(deltas),
        "observed_mean": round(sum(non_null) / observed, ROUNDING_DECIMALS),
        "ci_low": round(_percentile(boot_means, alpha / 2.0), ROUNDING_DECIMALS),
        "ci_high": round(_percentile(boot_means, 1.0 - (alpha / 2.0)), ROUNDING_DECIMALS),
        "null_reason": None,
    }


def evaluate_evidence_sufficiency(
    *,
    matched_tasks: int,
    min_attempts_per_arm_observed: int | None,
    observed_evidence_tiers: Sequence[str],
    unpinned_model_metadata: bool,
    mismatched_groups: int,
    min_matched_tasks: int = DEFAULT_MIN_MATCHED_TASKS,
    min_attempts_per_arm: int = DEFAULT_MIN_ATTEMPTS_PER_ARM,
    evidence_tier_override: str | None = None,
) -> dict[str, Any]:
    """Evaluate all 5 ratified evidence-sufficiency conditions and conservative tier rollup."""
    matched_val = _validate_int(matched_tasks, "matched_tasks", minimum=0)
    mismatched_val = _validate_int(mismatched_groups, "mismatched_groups", minimum=0)
    min_tasks_val = _validate_int(min_matched_tasks, "min_matched_tasks", minimum=1)
    min_attempts_val = _validate_int(min_attempts_per_arm, "min_attempts_per_arm", minimum=1)
    if min_attempts_per_arm_observed is not None:
        observed_k: int | None = _validate_int(min_attempts_per_arm_observed, "min_attempts_per_arm_observed", minimum=0)
    else:
        observed_k = None
    if not isinstance(unpinned_model_metadata, bool):
        raise ValueError("unpinned_model_metadata must be a bool")

    normalized_tiers = sorted(
        {normalize_evidence_tier(tier) for tier in observed_evidence_tiers},
        key=lambda t: EVIDENCE_TIER_RANK[t],
    )
    if evidence_tier_override is not None:
        effective_tier = normalize_evidence_tier(evidence_tier_override)
    else:
        effective_tier = normalized_tiers[0] if normalized_tiers else "mechanism_test"

    reasons: list[str] = []
    if matched_val == 0:
        reasons.append("no_matched_pairs")
    elif matched_val < min_tasks_val:
        reasons.append(f"matched_tasks_below_minimum ({matched_val} < {min_tasks_val})")
    if observed_k is not None and observed_k < min_attempts_val:
        reasons.append(f"attempts_per_arm_below_minimum ({observed_k} < {min_attempts_val})")
    if effective_tier in INSUFFICIENT_EVIDENCE_TIERS:
        reasons.append(f"evidence_tier_not_repeated_held_out ({effective_tier})")
    if unpinned_model_metadata:
        reasons.append("unpinned_model_metadata")
    if mismatched_val > 0:
        reasons.append(f"mismatched_groups_detected ({mismatched_val})")

    is_sufficient = len(reasons) == 0
    return {
        "effective_evidence_tier": effective_tier,
        "evidence_tiers_observed": normalized_tiers,
        "mixed_evidence_tiers": len(normalized_tiers) > 1,
        "unpinned_model_metadata": unpinned_model_metadata,
        "is_sufficient": is_sufficient,
        "evidence_label": SUFFICIENT_EVIDENCE_LABEL if is_sufficient else INSUFFICIENT_EVIDENCE_LABEL,
        "inferential_stats_suppressed": not is_sufficient,
        "insufficiency_reasons": reasons,
        "thresholds": {
            "min_matched_tasks": min_tasks_val,
            "min_attempts_per_arm": min_attempts_val,
        },
    }


def _build_scope_caveats(
    sufficiency: Mapping[str, Any],
    counts: Mapping[str, Any],
) -> list[str]:
    caveats = [
        "Scope bounded strictly to the tested task suite, pinned provider/model/version, and repository commit snapshot; do not generalize causally beyond tested conditions.",
        "Evaluator coverage may be incomplete and wall-time/cost metrics reflect local machine, network, and provider telemetry boundaries.",
    ]
    if counts["timeout_count"] > 0:
        caveats.append(
            f"Anti-survivorship accounting active: {counts['timeout_count']} timed_out run(s) counted as verified_passed=False with elapsed time/cost included."
        )
    if counts["exclusions"] > 0:
        caveats.append(
            f"{counts['exclusions']} non-timeout run(s) (rate_limited/aborted/error) excluded from KPI denominators and listed in exclusions."
        )
    if sufficiency["inferential_stats_suppressed"]:
        caveats.append(
            "Inferential statistics (p-values and confidence intervals) are suppressed because evidence is insufficient: "
            + ", ".join(sufficiency["insufficiency_reasons"])
            + "."
        )
    return caveats


def _compute_inferential_summaries(
    pairwise_deltas: Mapping[str, Mapping[str, Any]],
    *,
    seed: int,
    resamples: int,
    confidence_level: float,
) -> dict[str, dict[str, Any]]:
    summaries: dict[str, dict[str, Any]] = {}
    for pair_key, pair_data in pairwise_deltas.items():
        metric_stats: dict[str, dict[str, Any]] = {}
        for metric_key, series in pair_data["deltas"].items():
            group_deltas = series["group_deltas"]
            metric_stats[metric_key] = {
                "direction": series["direction"],
                "observed": series["observed"],
                "paired_group_count": series["paired_group_count"],
                "mean": series["mean"],
                "wins": series["wins"],
                "ties": series["ties"],
                "losses": series["losses"],
                "sign_test": exact_two_sided_sign_test(group_deltas),
                "bootstrap_ci": seeded_bootstrap_ci(
                    group_deltas,
                    seed=seed,
                    resamples=resamples,
                    confidence_level=confidence_level,
                ),
            }
        summaries[pair_key] = {
            "left_arm": pair_data["left_arm"],
            "right_arm": pair_data["right_arm"],
            "paired_group_count": pair_data["paired_group_count"],
            "metrics": metric_stats,
        }
    return summaries


def compute_conservative_statistical_summary(
    records: Iterable[Mapping[str, Any]],
    *,
    min_matched_tasks: int = DEFAULT_MIN_MATCHED_TASKS,
    min_attempts_per_arm: int = DEFAULT_MIN_ATTEMPTS_PER_ARM,
    evidence_tier_override: str | None = None,
    bootstrap_seed: int = DEFAULT_BOOTSTRAP_SEED,
    bootstrap_resamples: int = DEFAULT_BOOTSTRAP_RESAMPLES,
    confidence_level: float = DEFAULT_CONFIDENCE_LEVEL,
) -> dict[str, Any]:
    """Compute descriptive learning metrics + conservative sufficiency-gated inferential summary."""
    seed_val = _validate_int(bootstrap_seed, "bootstrap_seed")
    resamples_val = _validate_int(bootstrap_resamples, "bootstrap_resamples", minimum=MIN_BOOTSTRAP_RESAMPLES)
    conf_val = _validate_finite_float(confidence_level, "confidence_level")
    if not (0.0 < conf_val < 1.0):
        raise ValueError(f"confidence_level must be in (0.0, 1.0) (got {conf_val})")

    record_list = [dict(r) for r in records]
    descriptive = compute_descriptive_learning_metrics(record_list)

    tier_by_run_id: dict[str, str] = {}
    all_summary_tiers: list[str] = []
    for rec in record_list:
        if rec.get("record_type") == "run_summary" and rec.get("evidence_tier") is not None:
            tier = str(rec["evidence_tier"])
            all_summary_tiers.append(tier)
            if rec.get("run_id") is not None:
                tier_by_run_id[str(rec["run_id"])] = tier

    matched_tiers: list[str] = []
    any_unpinned = False
    for group in descriptive["matched_groups"]:
        key = group["match_key"]
        if any(key.get(field) is None for field in MODEL_METADATA_FIELDS):
            any_unpinned = True
        for arm_summary in group["arms"].values():
            for rid in arm_summary["run_ids"]:
                if rid in tier_by_run_id:
                    matched_tiers.append(tier_by_run_id[rid])

    counts = descriptive["counts"]
    sufficiency = evaluate_evidence_sufficiency(
        matched_tasks=counts["matched_tasks"],
        min_attempts_per_arm_observed=counts["min_attempts_per_arm_observed"],
        observed_evidence_tiers=matched_tiers or all_summary_tiers,
        unpinned_model_metadata=any_unpinned,
        mismatched_groups=counts["mismatched_groups"],
        min_matched_tasks=min_matched_tasks,
        min_attempts_per_arm=min_attempts_per_arm,
        evidence_tier_override=evidence_tier_override,
    )

    if sufficiency["is_sufficient"]:
        inferential_summaries: dict[str, dict[str, Any]] | None = _compute_inferential_summaries(
            descriptive["pairwise_deltas"],
            seed=seed_val,
            resamples=resamples_val,
            confidence_level=conf_val,
        )
    else:
        inferential_summaries = None

    return {
        "schema": STATISTICAL_SUMMARY_SCHEMA_NAME,
        "schema_version": STATISTICAL_SUMMARY_SCHEMA_VERSION,
        "match_key_fields": list(MATCH_KEY_FIELDS),
        "evidence_tier": sufficiency["effective_evidence_tier"],
        "evidence_tiers_observed": sufficiency["evidence_tiers_observed"],
        "mixed_evidence_tiers": sufficiency["mixed_evidence_tiers"],
        "unpinned_model_metadata": sufficiency["unpinned_model_metadata"],
        "is_sufficient": sufficiency["is_sufficient"],
        "evidence_label": sufficiency["evidence_label"],
        "inferential_stats_suppressed": sufficiency["inferential_stats_suppressed"],
        "insufficiency_reasons": sufficiency["insufficiency_reasons"],
        "thresholds": sufficiency["thresholds"],
        "bootstrap_config": {
            "seed": seed_val,
            "resamples": resamples_val,
            "confidence_level": conf_val,
        },
        "counts": counts,
        "arms": descriptive["arms"],
        "pairwise_deltas": descriptive["pairwise_deltas"],
        "inferential_summaries": inferential_summaries,
        "scope_caveats": _build_scope_caveats(sufficiency, counts),
        "matched_groups": descriptive["matched_groups"],
        "unmatched_groups": descriptive["unmatched_groups"],
        "mismatched_groups": descriptive["mismatched_groups"],
        "exclusions": descriptive["exclusions"],
    }


def summarize_observer_logs_statistics(
    log_paths: str | Path | Sequence[str | Path],
    *,
    min_matched_tasks: int = DEFAULT_MIN_MATCHED_TASKS,
    min_attempts_per_arm: int = DEFAULT_MIN_ATTEMPTS_PER_ARM,
    evidence_tier_override: str | None = None,
    bootstrap_seed: int = DEFAULT_BOOTSTRAP_SEED,
    bootstrap_resamples: int = DEFAULT_BOOTSTRAP_RESAMPLES,
    confidence_level: float = DEFAULT_CONFIDENCE_LEVEL,
) -> dict[str, Any]:
    """Load observer JSONL logs fail-loudly and compute a conservative statistical summary."""
    paths = [log_paths] if isinstance(log_paths, (str, Path)) else list(log_paths)
    records: list[dict[str, Any]] = []
    source_files: list[str] = []
    for path_item in paths:
        resolved = Path(path_item).expanduser().resolve()
        source_files.append(resolved.name)
        records.extend(load_observer_records(resolved))
    report = compute_conservative_statistical_summary(
        records,
        min_matched_tasks=min_matched_tasks,
        min_attempts_per_arm=min_attempts_per_arm,
        evidence_tier_override=evidence_tier_override,
        bootstrap_seed=bootstrap_seed,
        bootstrap_resamples=bootstrap_resamples,
        confidence_level=confidence_level,
    )
    report["source_files"] = source_files
    return report


def format_statistical_summary_markdown(report: Mapping[str, Any]) -> str:
    """Render an auditable, caveat-bearing Markdown summary of a conservative statistical report."""
    counts = report["counts"]
    lines = [
        "# Conservative Statistical Summary",
        "",
        f"- **Evidence Status:** `{report['evidence_label']}` (`is_sufficient={report['is_sufficient']}`)",
        f"- **Effective Evidence Tier:** `{report['evidence_tier']}`",
        f"- **Inferential Stats Suppressed:** `{report['inferential_stats_suppressed']}`",
        f"- **Matched Tasks / Groups:** `{counts['matched_tasks']}` tasks (`{counts['matched_groups']}` groups), min K=`{counts['min_attempts_per_arm_observed']}`",
        f"- **Eligible Runs / Timeouts / Exclusions / Mismatches:** `{counts['eligible_runs']}` / `{counts['timeout_count']}` / `{counts['exclusions']}` / `{counts['mismatched_groups']}`",
    ]
    if report["insufficiency_reasons"]:
        lines.append(f"- **Insufficiency Reasons:** {', '.join(report['insufficiency_reasons'])}")

    lines.extend(["", "## Arm Descriptive Summary", "", "| Arm | Eligible | Timeouts | Verified Solve | Repeat Err Mean | Cost/Solved USD | Est Tok/Solved |", "| :--- | ---: | ---: | :--- | ---: | ---: | ---: |"])
    for arm, summary in report["arms"].items():
        lines.append(
            f"| `{arm}` | {summary['eligible_runs']} | {summary['timeout_count']} | "
            f"{summary['verified_solve']['display']} | {summary['repeat_error_count_mean']} | "
            f"{summary['actual_cost_usd_per_solved_task']} | {summary['estimated_tokens_per_solved_task']} |"
        )

    if report["inferential_summaries"] is not None:
        cfg = report["bootstrap_config"]
        lines.extend(["", f"## Paired Nonparametric Inference (seed={cfg['seed']}, resamples={cfg['resamples']}, CI={int(cfg['confidence_level'] * 100)}%)"])
        for pair_key, pair_data in report["inferential_summaries"].items():
            lines.append(f"\n### `{pair_key}` (n={pair_data['paired_group_count']} matched groups)\n")
            lines.append("| Metric | Mean Delta | W/T/L | Sign Test p | Bootstrap CI |")
            lines.append("| :--- | ---: | :--- | ---: | :--- |")
            for metric_key, m in pair_data["metrics"].items():
                ci = m["bootstrap_ci"]
                ci_str = "null" if ci["ci_low"] is None else f"[{ci['ci_low']}, {ci['ci_high']}]"
                lines.append(
                    f"| `{metric_key}` | {m['mean']} | {m['wins']}/{m['ties']}/{m['losses']} | "
                    f"{m['sign_test']['p_value']} | {ci_str} |"
                )

    lines.extend(["", "## Scope Caveats"])
    for caveat in report["scope_caveats"]:
        lines.append(f"- {caveat}")
    return "\n".join(lines) + "\n"
