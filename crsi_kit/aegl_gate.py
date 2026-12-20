"""Fail-Closed Statistical Promotion Gate for AEGL (Ticket 4.1).

100% zero-dependency Python 3.11+ stdlib (`<= 450` lines):
- Implements the frozen 6-gate rule (`G1-G6`) from `AEGL_PREREGISTRATION.md` §5.3:
  G1 evidence sufficiency, G2 MDE & non-inferiority, G3 bootstrap CI + sign test,
  G4 critical regression/privacy/isolation/evaluator ceiling (0), G5 resource overhead
  caps (<= +20% wall/commands, cost cap if exposed), G6 provenance & INV-07 target check.
- Any missing, stale, duplicate, non-finite, or underpowered evidence fails closed.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
from statistics import median
from typing import Any

from crsi_kit.aegl_candidates import (
    DEFAULT_AEGL_DIRNAME, _targets_executable_or_policy, check_candidate_exit_eligibility,
)
from crsi_kit.promotion_firewall import (
    verify_index_rebuild_integrity, verify_memory_lineage, verify_promotion_gates,
)
from crsi_kit.sim_store import atomic_write_text, file_lock, sanitize_text
from crsi_kit.statistical_summary import (
    DEFAULT_BOOTSTRAP_RESAMPLES, DEFAULT_BOOTSTRAP_SEED, DEFAULT_CONFIDENCE_LEVEL,
    evaluate_evidence_sufficiency, exact_two_sided_sign_test, seeded_bootstrap_ci,
)
from crsi_kit.trial_compare import (
    DEFAULT_MIN_ATTEMPTS_PER_ARM, DEFAULT_MIN_MATCHED_TASKS, MATCH_KEY_FIELDS,
    MODEL_METADATA_FIELDS, extract_match_key, normalize_evidence_tier,
)

AEGL_GATE_VERDICT_SCHEMA = "crsi.aegl_gate_verdict.v1"
AEGL_GATE_SCHEMA_VERSION = "1.0"
GATE_STATUS_FILENAME = "gate_status.json"
GATE_LOCK_FILENAME = ".gate_status.lock"
DEFAULT_MDE_SOLVE_RATE = 0.10
DEFAULT_MAX_SIGN_TEST_P = 0.05
DEFAULT_MAX_OVERHEAD_RATIO = 0.20
DEFAULT_MAX_BATCH_COST_USD = 25.0
VALID_VERDICTS = ("PROMOTE", "REJECT", "INCONCLUSIVE")

_ARM_ALIASES: dict[str, str] = {
    "no_sim": "no_sim", "arm_a_control": "no_sim",
    "current_sim": "current_sim", "arm_c_full_crsi": "current_sim",
    "candidate": "candidate", "sham_candidate": "sham_candidate",
}
_EXCLUDED_STATUSES = frozenset({"aborted", "rate_limited", "error"})

__all__ = [
    "AEGL_GATE_SCHEMA_VERSION", "AEGL_GATE_VERDICT_SCHEMA", "DEFAULT_MAX_BATCH_COST_USD",
    "DEFAULT_MAX_OVERHEAD_RATIO", "DEFAULT_MAX_SIGN_TEST_P", "DEFAULT_MDE_SOLVE_RATE",
    "GATE_STATUS_FILENAME", "VALID_VERDICTS", "evaluate_promotion_gate", "write_gate_status",
]


def _utc_iso(now: datetime | None = None) -> str:
    return (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat(timespec="seconds")


def _canonical_sha256(payload: Mapping[str, Any]) -> str:
    return hashlib.sha256(json.dumps(dict(payload), sort_keys=True, ensure_ascii=False, allow_nan=False).encode("utf-8")).hexdigest()


def _opt_finite(val: Any, field: str) -> float | None:
    if val is None:
        return None
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ValueError(f"Non-numeric value for '{field}': {type(val).__name__}")
    num = float(val)
    if not math.isfinite(num):
        raise ValueError(f"Non-finite value (NaN/Inf) for '{field}'")
    return num


def _match_key_tuple(rec: Mapping[str, Any]) -> tuple[str | None, ...]:
    mk = extract_match_key(rec)
    return tuple(str(mk[f]).strip() if mk[f] is not None and str(mk[f]).strip() else None for f in MATCH_KEY_FIELDS)


def _is_unpinned(key_tuple: tuple[str | None, ...]) -> bool:
    return any(val is None for f, val in zip(MATCH_KEY_FIELDS, key_tuple) if f in MODEL_METADATA_FIELDS)


def _has_unscrubbed(rec: Mapping[str, Any], fields: Sequence[str]) -> list[str]:
    return [f for f in fields if isinstance(rec.get(f), str) and rec[f] and sanitize_text(rec[f]) != rec[f]]


def _gate(status: str, passed: bool, reasons: list[str], metrics: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"passed": passed, "status": status, "reasons": reasons, "metrics": metrics or {}}


def _mean(vals: Sequence[float | None]) -> float | None:
    nn = [v for v in vals if v is not None]
    return round(sum(nn) / len(nn), 6) if nn else None


def _median(vals: Sequence[float | None]) -> float | None:
    nn = [v for v in vals if v is not None]
    return round(float(median(nn)), 6) if nn else None


def _check_g6_provenance(
    candidate: Mapping[str, Any] | None, *, project_dir: str | Path | None,
    ledger_name: str, rule_id: str | None, now: datetime | None,
) -> dict[str, Any]:
    if candidate is None:
        return _gate("REJECT", False, ["missing_candidate_payload"])
    if not isinstance(candidate, Mapping):
        return _gate("REJECT", False, ["invalid_candidate_payload"])
    reasons: list[str] = []
    scope = candidate.get("scope") if isinstance(candidate.get("scope"), Mapping) else {}
    if _targets_executable_or_policy(scope, str(candidate.get("action") or "")):
        reasons.append("inv07_executable_or_policy_target_refused")
    reasons.extend(f"privacy_unscrubbed_candidate_{f}" for f in _has_unscrubbed(candidate, ("when", "action", "rationale", "expected_behavior")))
    elig = check_candidate_exit_eligibility(candidate, project_dir=project_dir, ledger_name=ledger_name, now=now)
    metrics: dict[str, Any] = {"exit_eligible": bool(elig["eligible_for_gate"])}
    if not elig["eligible_for_gate"]:
        reasons.extend(str(r) for r in elig["reasons"])
    if project_dir is not None and rule_id:
        p_gate = verify_promotion_gates(project_dir, rule_id, ledger_name=ledger_name)
        lineage = verify_memory_lineage(project_dir, ledger_name=ledger_name)
        idx_ok = verify_index_rebuild_integrity(project_dir, ledger_name=ledger_name)
        metrics.update({
            "promotion_firewall_eligible": bool(p_gate.get("eligible")),
            "memory_lineage_ok": bool(lineage.get("ok", False)),
            "index_rebuild_ok": bool(idx_ok.get("ok", False)),
        })
        if not p_gate.get("eligible"):
            reasons.append("promotion_firewall_blocked")
        if not lineage.get("ok", False):
            reasons.append("memory_lineage_check_failed")
        if not idx_ok.get("ok", False):
            reasons.append("index_rebuild_integrity_failed")
    return _gate("PASS" if not reasons else "REJECT", not reasons, reasons, metrics)


def _ingest_runs(records: Sequence[Mapping[str, Any]]) -> tuple[dict[tuple[str | None, ...], dict[str, list[dict[str, Any]]]], dict[str, Any], list[str], list[str]]:
    completed: dict[tuple[str | None, ...], dict[str, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
    seen_ids: set[str] = set()
    seen_slots: set[tuple[tuple[str | None, ...], str, int]] = set()
    inc_errs: list[str] = []
    rej_errs: list[str] = []
    counts: dict[str, Any] = {
        "total_records": 0, "excluded_runs": 0, "timeout_runs": 0,
        "unreverted_regressions": 0, "privacy_breaches": 0, "isolation_breaches": 0,
        "evaluator_violations": 0, "observed_cost_sum_usd": None, "observed_cost_count": 0,
    }
    cost_sum, tiers_seen = 0.0, []
    for idx, raw in enumerate(records):
        if not isinstance(raw, Mapping):
            inc_errs.append(f"record_{idx}_not_mapping")
            continue
        if raw.get("record_type") not in (None, "run_summary"):
            continue
        counts["total_records"] += 1
        arm = _ARM_ALIASES.get(str(raw.get("arm") or "").strip().lower())
        run_id = str(raw.get("run_id") or "").strip()
        if arm is None or not run_id:
            inc_errs.append(f"record_{idx}_missing_arm_or_run_id")
            continue
        if run_id in seen_ids:
            rej_errs.append(f"duplicate_run_id:{run_id}")
            continue
        seen_ids.add(run_id)
        if str(raw.get("exclusion_code") or "").strip().upper() == "EXCL_ISOLATION_BREACH" or raw.get("isolation_breach"):
            counts["isolation_breaches"] += 1
        if raw.get("unreverted_regression") or raw.get("critical_regression"):
            counts["unreverted_regressions"] += 1
        if raw.get("privacy_breach") or raw.get("hygiene_failure") or _has_unscrubbed(raw, ("notes", "summary", "error_message", "failure_signature", "rationale", "exclusion_reason")):
            counts["privacy_breaches"] += 1
        if raw.get("evaluator_tamper") or raw.get("sandbox_violation"):
            counts["evaluator_violations"] += 1
        try:
            wall_s = _opt_finite(raw.get("wall_time_sec"), "wall_time_sec")
            cmd_c = _opt_finite(raw.get("command_count"), "command_count")
            cost_usd = _opt_finite(raw.get("actual_cost_usd"), "actual_cost_usd")
            _opt_finite(raw.get("actual_tokens") if raw.get("actual_tokens") is not None else raw.get("actual_total_tokens"), "actual_tokens")
            _opt_finite(raw.get("verified_score"), "verified_score")
        except ValueError as exc:
            inc_errs.append(f"record_{run_id}_invalid_metric:{exc}")
            continue
        if cost_usd is not None:
            cost_sum += cost_usd
            counts["observed_cost_count"] += 1
        raw_tier = str(raw.get("evidence_tier") or "").strip()
        if raw_tier:
            try:
                norm_tier = normalize_evidence_tier(raw_tier)
                if norm_tier not in tiers_seen:
                    tiers_seen.append(norm_tier)
            except ValueError:
                inc_errs.append(f"record_{run_id}_invalid_evidence_tier:{raw_tier}")
                continue
        status = str(raw.get("run_status") or raw.get("status") or "completed").strip().lower()
        if status == "timed_out":
            counts["timeout_runs"] += 1
            passed_flag = False
        elif status in _EXCLUDED_STATUSES:
            counts["excluded_runs"] += 1
            continue
        elif isinstance(raw.get("verified_passed"), bool):
            passed_flag = raw["verified_passed"]
        else:
            inc_errs.append(f"record_{run_id}_missing_boolean_verified_passed")
            continue
        kt = _match_key_tuple(raw)
        attempt_idx = raw.get("attempt_index", 1)
        if not kt[0] or isinstance(attempt_idx, bool) or not isinstance(attempt_idx, int) or attempt_idx < 0:
            inc_errs.append(f"record_{run_id}_invalid_task_or_attempt")
            continue
        slot = (kt, arm, attempt_idx)
        if slot in seen_slots:
            rej_errs.append(f"duplicate_slot:{kt[0]}:{arm}:{attempt_idx}")
            continue
        seen_slots.add(slot)
        completed[kt][arm].append({"run_id": run_id, "verified_passed": passed_flag, "wall_time_sec": wall_s, "command_count": cmd_c})
    if counts["observed_cost_count"] > 0:
        counts["observed_cost_sum_usd"] = round(cost_sum, 6)
    counts["tiers_seen"] = tiers_seen
    return completed, counts, inc_errs, rej_errs


def evaluate_promotion_gate(
    records: Sequence[Mapping[str, Any]] | None,
    candidate: Mapping[str, Any] | None = None,
    *,
    project_dir: str | Path | None = None, ledger_name: str = "sim_ledger.json",
    rule_id: str | None = None, manifest_version: str | None = None,
    manifest_sha256: str | None = None, expected_manifest_version: str | None = None,
    expected_manifest_sha256: str | None = None, min_matched_tasks: int = DEFAULT_MIN_MATCHED_TASKS,
    min_attempts_per_arm: int = DEFAULT_MIN_ATTEMPTS_PER_ARM, mde_solve_rate: float = DEFAULT_MDE_SOLVE_RATE,
    max_sign_test_p: float = DEFAULT_MAX_SIGN_TEST_P, max_overhead_ratio: float = DEFAULT_MAX_OVERHEAD_RATIO,
    max_batch_cost_usd: float = DEFAULT_MAX_BATCH_COST_USD, bootstrap_seed: int = DEFAULT_BOOTSTRAP_SEED,
    bootstrap_resamples: int = DEFAULT_BOOTSTRAP_RESAMPLES, confidence_level: float = DEFAULT_CONFIDENCE_LEVEL,
    evidence_tier_override: str | None = None, now: datetime | None = None,
) -> dict[str, Any]:
    """Evaluate all 6 fail-closed AEGL promotion gates (G1-G6) on paired run records."""
    pre_reasons: list[str] = []
    if expected_manifest_sha256 and manifest_sha256 and expected_manifest_sha256 != manifest_sha256:
        pre_reasons.append("stale_manifest_sha256_mismatch")
    if expected_manifest_version and manifest_version and expected_manifest_version != manifest_version:
        pre_reasons.append("stale_manifest_version_mismatch")
    stale = bool(pre_reasons)
    g6 = _check_g6_provenance(candidate, project_dir=project_dir, ledger_name=ledger_name, rule_id=rule_id, now=now)
    if not records:
        reasons = pre_reasons + ["missing_or_empty_run_records"]
        gates = {
            "G1_evidence_sufficiency": _gate("INCONCLUSIVE", False, reasons),
            "G2_practical_effect_mde": _gate("INCONCLUSIVE", False, ["no_matched_pairs"]),
            "G3_uncertainty_and_significance": _gate("INCONCLUSIVE", False, ["no_matched_pairs"]),
            "G4_critical_regression_ceiling": _gate("PASS", True, []),
            "G5_resource_overhead_caps": _gate("INCONCLUSIVE", False, ["no_matched_pairs"]),
            "G6_provenance_and_quarantine": g6,
        }
        return {
            "schema": AEGL_GATE_VERDICT_SCHEMA, "schema_version": AEGL_GATE_SCHEMA_VERSION,
            "verdict": "REJECT" if not g6["passed"] else "INCONCLUSIVE", "promotable": False, "stale": stale,
            "evaluated_at": _utc_iso(now),
            "candidate_id": candidate.get("candidate_id") if isinstance(candidate, Mapping) else None,
            "manifest_version": manifest_version, "manifest_sha256": manifest_sha256,
            "reasons": sorted(set(reasons + g6["reasons"])), "checks": gates,
            "metrics": {"total_records": 0, "matched_tasks": 0},
        }

    completed, counts, inc_errs, rej_errs = _ingest_runs(records)
    keys_by_task: dict[str, set[tuple[str | None, ...]]] = defaultdict(set)
    for kt in completed:
        keys_by_task[str(kt[0])].add(kt)
    mismatches = sum(1 for s in keys_by_task.values() if len(s) > 1)
    deltas_curr, deltas_nosim = [], []
    c_walls, r_walls, c_cmds, r_cmds = [], [], [], []
    matched_curr, matched_all3, min_k = set(), set(), None
    for kt, amap in sorted(completed.items(), key=lambda kv: str(kv[0][0] or "")):
        if "candidate" not in amap or "current_sim" not in amap:
            continue
        cr, rr = amap["candidate"], amap["current_sim"]
        c_rate = sum(1 for r in cr if r["verified_passed"]) / len(cr)
        r_rate = sum(1 for r in rr if r["verified_passed"]) / len(rr)
        deltas_curr.append(round(c_rate - r_rate, 6))
        matched_curr.add(str(kt[0]))
        c_walls.extend(r["wall_time_sec"] for r in cr)
        r_walls.extend(r["wall_time_sec"] for r in rr)
        c_cmds.extend(r["command_count"] for r in cr)
        r_cmds.extend(r["command_count"] for r in rr)
        k_pair = min(len(cr), len(rr))
        if "no_sim" in amap:
            nr = amap["no_sim"]
            deltas_nosim.append(round(c_rate - (sum(1 for r in nr if r["verified_passed"]) / len(nr)), 6))
            matched_all3.add(str(kt[0]))
            k_pair = min(k_pair, len(nr))
        min_k = k_pair if min_k is None else min(min_k, k_pair)

    suff = evaluate_evidence_sufficiency(
        matched_tasks=len(matched_curr), min_attempts_per_arm_observed=min_k,
        observed_evidence_tiers=counts["tiers_seen"], unpinned_model_metadata=any(_is_unpinned(kt) for kt in completed),
        mismatched_groups=mismatches, min_matched_tasks=min_matched_tasks,
        min_attempts_per_arm=min_attempts_per_arm, evidence_tier_override=evidence_tier_override,
    )
    g1_reasons = pre_reasons + inc_errs + list(suff["insufficiency_reasons"])
    g1_ok = not g1_reasons and bool(suff["is_sufficient"])
    g1 = _gate("PASS" if g1_ok else "INCONCLUSIVE", g1_ok, g1_reasons, {"matched_tasks": len(matched_curr), "min_attempts_per_arm": min_k, "effective_tier": suff["effective_evidence_tier"]})

    mean_curr, mean_nosim = _mean(deltas_curr), _mean(deltas_nosim)
    g2_reasons, g2_status = [], "PASS"
    if mean_curr is None:
        g2_reasons, g2_status = ["no_candidate_vs_current_pairs"], "INCONCLUSIVE"
    else:
        if mean_curr < mde_solve_rate:
            g2_reasons.append(f"mde_not_met:{mean_curr}<{mde_solve_rate}")
            g2_status = "REJECT"
        if mean_nosim is None:
            g2_reasons.append("missing_no_sim_pairs_for_non_inferiority")
            g2_status = "INCONCLUSIVE" if g2_status == "PASS" else g2_status
        elif mean_nosim < 0.0:
            g2_reasons.append(f"inferior_to_no_sim:{mean_nosim}<0.0")
            g2_status = "REJECT"
    g2 = _gate(g2_status, g2_status == "PASS" and not g2_reasons, g2_reasons, {"mean_delta_vs_current": mean_curr, "mean_delta_vs_no_sim": mean_nosim, "mde_threshold": mde_solve_rate})

    g3_reasons, g3_status = [], "PASS"
    if not g1_ok or not deltas_curr or inc_errs:
        sign_res: dict[str, Any] = {"p_value": None}
        boot_res: dict[str, Any] = {"ci_low": None, "ci_high": None}
        g3_reasons = ["inferential_stats_suppressed_insufficient_evidence" if not g1_ok else "missing_or_invalid_paired_deltas"]
        g3_status = "INCONCLUSIVE"
    else:
        sign_res = exact_two_sided_sign_test(deltas_curr)
        boot_res = seeded_bootstrap_ci(deltas_curr, seed=bootstrap_seed, resamples=bootstrap_resamples, confidence_level=confidence_level)
        p_val, ci_low = sign_res["p_value"], boot_res["ci_low"]
        if p_val is None or ci_low is None:
            g3_reasons, g3_status = ["underpowered_or_all_tie_deltas"], "INCONCLUSIVE"
        else:
            if ci_low <= 0.0:
                g3_reasons.append(f"bootstrap_ci_crosses_zero:{ci_low}")
                g3_status = "REJECT"
            if p_val > max_sign_test_p:
                g3_reasons.append(f"sign_test_p_above_alpha:{p_val}>{max_sign_test_p}")
                g3_status = "REJECT"
    g3 = _gate(g3_status, g3_status == "PASS" and not g3_reasons, g3_reasons, {"sign_test": sign_res, "bootstrap_ci": boot_res})

    g4_reasons = list(rej_errs) + [f"{lbl}:{counts[k]}" for k, lbl in (
        ("unreverted_regressions", "unreverted_critical_regressions"), ("privacy_breaches", "privacy_or_hygiene_breaches"),
        ("isolation_breaches", "cross_arm_isolation_breaches"), ("evaluator_violations", "evaluator_or_sandbox_violations"),
    ) if counts[k] > 0]
    g4 = _gate("PASS" if not g4_reasons else "REJECT", not g4_reasons, g4_reasons, {k: counts[k] for k in ("unreverted_regressions", "privacy_breaches", "isolation_breaches", "evaluator_violations")})

    cw, rw, cc, rc = _median(c_walls), _median(r_walls), _mean(c_cmds), _mean(r_cmds)
    wall_oh = round((cw - rw) / rw, 6) if (cw is not None and rw and rw > 0) else None
    cmd_oh = round((cc - rc) / rc, 6) if (cc is not None and rc and rc > 0) else None
    g5_reasons = []
    if wall_oh is not None and wall_oh > max_overhead_ratio:
        g5_reasons.append(f"wall_time_overhead_exceeded:{wall_oh}>{max_overhead_ratio}")
    if cmd_oh is not None and cmd_oh > max_overhead_ratio:
        g5_reasons.append(f"command_count_overhead_exceeded:{cmd_oh}>{max_overhead_ratio}")
    if counts["observed_cost_sum_usd"] is not None and counts["observed_cost_sum_usd"] > max_batch_cost_usd:
        g5_reasons.append(f"batch_cost_cap_exceeded:{counts['observed_cost_sum_usd']}>{max_batch_cost_usd}")
    g5 = _gate("PASS" if not g5_reasons else "REJECT", not g5_reasons, g5_reasons, {"wall_time_overhead_ratio": wall_oh, "command_count_overhead_ratio": cmd_oh, "observed_cost_sum_usd": counts["observed_cost_sum_usd"]})

    gates = {
        "G1_evidence_sufficiency": g1, "G2_practical_effect_mde": g2,
        "G3_uncertainty_and_significance": g3, "G4_critical_regression_ceiling": g4,
        "G5_resource_overhead_caps": g5, "G6_provenance_and_quarantine": g6,
    }
    statuses = [g["status"] for g in gates.values()]
    verdict = "REJECT" if "REJECT" in statuses else ("INCONCLUSIVE" if "INCONCLUSIVE" in statuses else "PROMOTE")
    out: dict[str, Any] = {
        "schema": AEGL_GATE_VERDICT_SCHEMA, "schema_version": AEGL_GATE_SCHEMA_VERSION,
        "verdict": verdict, "promotable": verdict == "PROMOTE", "stale": stale, "evaluated_at": _utc_iso(now),
        "candidate_id": candidate.get("candidate_id") if isinstance(candidate, Mapping) else None,
        "manifest_version": manifest_version, "manifest_sha256": manifest_sha256,
        "reasons": sorted({r for g in gates.values() for r in g["reasons"]}), "checks": gates,
        "metrics": {
            "total_records": counts["total_records"], "matched_tasks": len(matched_curr),
            "matched_tasks_all_3_arms": len(matched_all3), "excluded_runs": counts["excluded_runs"],
            "timeout_runs": counts["timeout_runs"], "observed_cost_sum_usd": counts["observed_cost_sum_usd"],
        },
    }
    out["verdict_sha256"] = _canonical_sha256(out)
    return out


def write_gate_status(project_dir: str | Path, verdict: Mapping[str, Any], *, aegl_dir: str | Path | None = None) -> Path:
    """Atomically persist `gate_status.json` for live `crsi-ui` observability."""
    target_dir = Path(aegl_dir).resolve() if aegl_dir else (Path(project_dir).resolve() / DEFAULT_AEGL_DIRNAME)
    target_dir.mkdir(parents=True, exist_ok=True)
    path = target_dir / GATE_STATUS_FILENAME
    with file_lock(target_dir / GATE_LOCK_FILENAME):
        atomic_write_text(path, json.dumps(dict(verdict), indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n")
    return path
