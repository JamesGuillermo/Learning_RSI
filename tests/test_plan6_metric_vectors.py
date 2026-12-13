"""Verification tests for Plan 6 Phase 6.1 Metric Dictionary & hand-derived test vectors.

100% stdlib unittest; zero production runtime edits in Phase 6.1.
Validates:
- Metric dictionary coverage of all required KPIs and human-reviewed formula rules
- Strict schema compliance of all fixture records against `control_observer.validate_observer_record`
- Exact mathematical self-consistency of hand-derived expectations (TV-01 through TV-06)
- Alignment with existing Plan 5 (`trial_compare.py`) and `metrics.py` primitives
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import tempfile
from typing import Any
import unittest
from unittest import mock

from crsi_kit.control_observer import compute_token_estimate_error, validate_observer_record
from crsi_kit.metrics import compute_ledger_metrics, detect_post_hoc_fixes
from crsi_kit.trial_compare import INSUFFICIENT_EVIDENCE_LABEL, compare_trial_runs

REPO_ROOT = Path(__file__).resolve().parents[1]
DICT_PATH = REPO_ROOT / "docs" / "plans" / "PLAN_05_P6_METRIC_DICTIONARY.md"
VECTORS_PATH = REPO_ROOT / "tests" / "fixtures" / "plan6_metric_test_vectors.json"


def _load_vectors() -> dict[str, Any]:
    return json.loads(VECTORS_PATH.read_text(encoding="utf-8"))


def _vector_by_id(vector_id: str) -> dict[str, Any]:
    data = _load_vectors()
    for item in data["vectors"]:
        if item["id"] == vector_id:
            return item
    raise KeyError(f"Missing vector {vector_id}")


def _assert_no_nonfinite(obj: Any) -> None:
    if isinstance(obj, float):
        if not math.isfinite(obj):
            raise AssertionError(f"Non-finite float found: {obj!r}")
    elif isinstance(obj, dict):
        for val in obj.values():
            _assert_no_nonfinite(val)
    elif isinstance(obj, list):
        for val in obj:
            _assert_no_nonfinite(val)


def _cost_per_solved(runs: list[dict[str, Any]], field: str, solved_count: int) -> tuple[float | None, str | None]:
    """Reference oracle for Plan 6.1 strict completeness cost-per-solved-task rule."""
    if solved_count == 0:
        return None, "zero_solved_tasks"
    vals = [r.get(field) for r in runs]
    if any(v is None for v in vals):
        return None, "incomplete_channel_telemetry"
    return round(sum(float(v) for v in vals) / solved_count, 6), None


def _token_abs_error(actual: int | None, estimated: int | None) -> float | None:
    if actual is None or estimated is None or actual <= 0:
        return None
    return round(abs(estimated - actual) / actual, 6)


def _repeat_error_reduction(baseline_mean: float | None, treatment_mean: float | None) -> float | None:
    if baseline_mean is None or treatment_mean is None or baseline_mean <= 0:
        return None
    return round((baseline_mean - treatment_mean) / baseline_mean, 6)


def _oracle_arm_summary(runs: list[dict[str, Any]]) -> dict[str, Any]:
    """Reference oracle implementing Plan 6.1 Metric Dictionary formulas (incl. anti-survivorship timed_out)."""
    eligible = [r for r in runs if r["status"] in ("completed", "timed_out")]
    timeout_count = sum(1 for r in eligible if r["status"] == "timed_out")
    effective_passed = [
        False if r["status"] == "timed_out" else r["verified_passed"]
        for r in eligible
    ]
    observed_passed = [v for v in effective_passed if v is not None]
    solved_count = sum(1 for v in observed_passed if v is True)
    solve_rate = round(solved_count / len(observed_passed), 6) if observed_passed else None

    scores = [r["verified_score"] for r in eligible if r["verified_score"] is not None]
    score_mean = round(sum(scores) / len(scores), 6) if scores else None

    wall_vals = [r["wall_time_sec"] for r in eligible if r["wall_time_sec"] is not None]
    wall_sum = round(sum(wall_vals), 6) if wall_vals else None

    rep_vals = [r["repeat_error_count"] for r in eligible]
    rep_mean = round(sum(rep_vals) / len(rep_vals), 6) if rep_vals else None
    zero_rep_rate = round(sum(1 for v in rep_vals if v == 0) / len(rep_vals), 6) if rep_vals else None

    reg_vals = [r["unreverted_regression"] for r in eligible if r["unreverted_regression"] is not None]
    reg_rate = round(sum(1 for v in reg_vals if v is True) / len(reg_vals), 6) if reg_vals else None

    signed_errs = [
        compute_token_estimate_error(r["actual_total_tokens"], r["estimated_tokens"])
        for r in eligible
    ]
    signed_non_null = [v for v in signed_errs if v is not None]
    abs_errs = [
        _token_abs_error(r["actual_total_tokens"], r["estimated_tokens"])
        for r in eligible
    ]
    abs_non_null = [v for v in abs_errs if v is not None]

    cost_usd_per_solved, cost_null_reason = _cost_per_solved(eligible, "actual_cost_usd", solved_count)
    actual_toks_per_solved, _ = _cost_per_solved(eligible, "actual_total_tokens", solved_count)
    wall_per_solved, _ = _cost_per_solved(eligible, "wall_time_sec", solved_count)
    est_toks_per_solved, _ = _cost_per_solved(eligible, "estimated_tokens", solved_count)

    act_tok_vals = [r["actual_total_tokens"] for r in eligible if r["actual_total_tokens"] is not None]
    cost_vals = [r["actual_cost_usd"] for r in eligible if r["actual_cost_usd"] is not None]
    est_vals = [r["estimated_tokens"] for r in eligible if r["estimated_tokens"] is not None]

    return {
        "eligible_runs": len(eligible),
        "timeout_count": timeout_count,
        "timeout_rate": round(timeout_count / len(eligible), 6) if eligible else None,
        "solved_count": solved_count,
        "verified_solve_rate": solve_rate,
        "verified_score_mean": score_mean,
        "wall_time_sec_sum": wall_sum,
        "wall_time_sec_per_solved_task": wall_per_solved,
        "repeat_error_count_mean": rep_mean,
        "zero_repeat_error_rate": zero_rep_rate,
        "unreverted_regression_rate": reg_rate,
        "actual_total_tokens_sum": sum(act_tok_vals) if act_tok_vals else None,
        "actual_tokens_per_solved_task": actual_toks_per_solved,
        "actual_cost_usd_sum": round(sum(cost_vals), 6) if cost_vals else None,
        "actual_cost_usd_per_solved_task": cost_usd_per_solved,
        "actual_cost_usd_missing_count": sum(1 for r in eligible if r["actual_cost_usd"] is None),
        "cost_per_solved_task_null_reason": cost_null_reason,
        "estimated_tokens_sum": sum(est_vals) if est_vals else None,
        "estimated_tokens_per_solved_task": est_toks_per_solved,
        "token_estimate_observed": len(signed_non_null),
        "token_estimate_bias_mean": round(sum(signed_non_null) / len(signed_non_null), 6) if signed_non_null else None,
        "token_estimate_mape": round(sum(abs_non_null) / len(abs_non_null), 6) if abs_non_null else None,
    }


class TestPlan6MetricDictionaryAndVectors(unittest.TestCase):
    def test_metric_dictionary_covers_required_kpis_and_ratified_rules(self) -> None:
        text = DICT_PATH.read_text(encoding="utf-8")
        required_terms = [
            "verified_solve_rate",
            "actual_cost_usd_per_solved_task",
            "wall_time_sec_per_solved_task",
            "estimated_tokens_per_solved_task",
            "token_estimate_error",
            "token_estimate_abs_error",
            "token_estimate_mape",
            "repeat_error_relative_reduction",
            "(baseline_mean - treatment_mean) / baseline_mean",
            "post_hoc_rework_rate",
            "unreverted_regression_rate",
            "timed_out",
            "timeout_count",
            "descriptive / insufficient evidence",
            "TV-01",
            "TV-06",
        ]
        for term in required_terms:
            self.assertIn(term, text, f"Metric dictionary missing required term: {term}")

    def test_all_fixture_observer_records_pass_fail_closed_schema_validation(self) -> None:
        data = _load_vectors()
        self.assertEqual(data["schema"], "crsi.plan6_metric_test_vectors.v1")
        _assert_no_nonfinite(data)
        self.assertEqual([v["id"] for v in data["vectors"]], ["TV-01", "TV-02", "TV-03", "TV-04", "TV-05", "TV-06"])

        for vector in data["vectors"]:
            if vector["kind"] != "observer_batch":
                continue
            for rec in vector["records"]:
                validated = validate_observer_record(dict(rec))
                expected_signed = compute_token_estimate_error(
                    validated["actual_total_tokens"], validated["estimated_tokens"]
                )
                self.assertEqual(validated["token_estimate_error"], expected_signed)

    def test_tv01_balanced_three_arm_batch_and_mape_vs_bias(self) -> None:
        tv = _vector_by_id("TV-01")
        report = compare_trial_runs(tv["records"])
        exp = tv["expected"]

        self.assertEqual(report["counts"]["matched_tasks"], exp["matched_tasks"])
        self.assertEqual(report["counts"]["min_attempts_per_arm_observed"], exp["min_attempts_per_arm_observed"])
        self.assertIs(report["is_sufficient"], exp["is_sufficient"])
        self.assertEqual(report["evidence_label"], exp["evidence_label"])

        for arm, exp_arm in exp["arms"].items():
            arm_runs = [r for r in tv["records"] if r["arm"] == arm]
            got = _oracle_arm_summary(arm_runs)
            for key, expected_val in exp_arm.items():
                self.assertEqual(got[key], expected_val, f"TV-01 {arm}.{key}: got {got[key]} != {expected_val}")
            tc_arm = report["arm_summaries"][arm]
            self.assertEqual(tc_arm["verified_passed"]["rate"], exp_arm["verified_solve_rate"])
            self.assertEqual(tc_arm["repeat_error_count"]["mean"], exp_arm["repeat_error_count_mean"])
            self.assertEqual(tc_arm["unreverted_regression"]["rate"], exp_arm["unreverted_regression_rate"])
            self.assertEqual(tc_arm["token_estimate_error"]["mean"], exp_arm["token_estimate_bias_mean"])

        c_vs_a = exp["pairwise_c_vs_a"]
        overall_red = _repeat_error_reduction(
            exp["arms"]["arm_a_control"]["repeat_error_count_mean"],
            exp["arms"]["arm_c_full_crsi"]["repeat_error_count_mean"],
        )
        self.assertEqual(overall_red, c_vs_a["repeat_error_relative_reduction_overall"])

        group_reds = []
        for grp in report["matched_groups"]:
            base_m = grp["arms"]["arm_a_control"]["repeat_error_count"]["mean"]
            treat_m = grp["arms"]["arm_c_full_crsi"]["repeat_error_count"]["mean"]
            group_reds.append(_repeat_error_reduction(base_m, treat_m))
        self.assertEqual(group_reds, c_vs_a["repeat_error_relative_reduction_group_means"])

        tc_pair = report["pairwise_deltas"]["arm_c_full_crsi_vs_arm_a_control"]["deltas"]
        self.assertEqual(tc_pair["verified_pass_rate_delta"]["mean"], c_vs_a["verified_solve_rate_delta_mean"])
        self.assertEqual(tc_pair["repeat_error_count_mean_delta"]["mean"], c_vs_a["repeat_error_count_mean_delta_mean"])
        self.assertEqual(tc_pair["unreverted_regression_rate_delta"]["mean"], c_vs_a["unreverted_regression_rate_delta_mean"])
        self.assertEqual(tc_pair["wall_time_sec_mean_delta"]["mean"], c_vs_a["wall_time_sec_mean_delta_mean"])
        self.assertEqual(tc_pair["actual_cost_usd_mean_delta"]["mean"], c_vs_a["actual_cost_usd_mean_delta_mean"])

        cost_delta = round(
            exp["arms"]["arm_c_full_crsi"]["actual_cost_usd_per_solved_task"]
            - exp["arms"]["arm_a_control"]["actual_cost_usd_per_solved_task"],
            6,
        )
        self.assertEqual(cost_delta, c_vs_a["actual_cost_usd_per_solved_task_delta"])

    def test_tv02_zero_solved_tasks_returns_strict_null_cost_per_solved(self) -> None:
        tv = _vector_by_id("TV-02")
        exp = tv["expected"]
        for arm, exp_arm in exp["arms"].items():
            arm_runs = [r for r in tv["records"] if r["arm"] == arm]
            got = _oracle_arm_summary(arm_runs)
            for key, expected_val in exp_arm.items():
                self.assertEqual(got[key], expected_val, f"TV-02 {arm}.{key}: got {got[key]} != {expected_val}")

        self.assertIsNone(exp["arms"]["arm_a_control"]["actual_cost_usd_per_solved_task"])
        self.assertIsNone(exp["pairwise_c_vs_a"]["actual_cost_usd_per_solved_task_delta"])

    def test_tv03_partial_and_zero_actual_telemetry_preserves_strict_nulls(self) -> None:
        tv = _vector_by_id("TV-03")
        exp = tv["expected"]
        for arm, exp_arm in exp["arms"].items():
            arm_runs = [r for r in tv["records"] if r["arm"] == arm]
            got = _oracle_arm_summary(arm_runs)
            for key, expected_val in exp_arm.items():
                self.assertEqual(got[key], expected_val, f"TV-03 {arm}.{key}: got {got[key]} != {expected_val}")

    def test_tv04_small_n_single_run_unpinned_and_zero_baseline_repeat_guard(self) -> None:
        tv = _vector_by_id("TV-04")
        exp = tv["expected"]
        report = compare_trial_runs(tv["records"])

        self.assertEqual(report["counts"]["matched_tasks"], exp["matched_tasks"])
        self.assertEqual(report["counts"]["min_attempts_per_arm_observed"], exp["min_attempts_per_arm_observed"])
        self.assertFalse(report["is_sufficient"])
        self.assertEqual(report["evidence_label"], INSUFFICIENT_EVIDENCE_LABEL)
        for reason in exp["required_insufficiency_reasons"]:
            self.assertIn(reason, report["insufficiency_reasons"])

        red = _repeat_error_reduction(
            report["arm_summaries"]["arm_a_control"]["repeat_error_count"]["mean"],
            report["arm_summaries"]["arm_c_full_crsi"]["repeat_error_count"]["mean"],
        )
        self.assertIsNone(red)
        self.assertEqual(red, exp["pairwise_c_vs_a"]["repeat_error_relative_reduction_overall"])

    def test_tv05_ledger_rework_rate_false_positive_guard_and_empty_ledger(self) -> None:
        tv = _vector_by_id("TV-05")
        exp = tv["expected"]
        with tempfile.TemporaryDirectory() as td:
            tmp_path = Path(td)
            env_patch = {
                "CRSI_HOME": str(tmp_path / "home"),
                "CRSI_CONTROLLER_DIR": str(tmp_path / "controller"),
            }
            with mock.patch.dict(os.environ, env_patch, clear=False):
                proj = tmp_path / "proj"
                proj.mkdir()
                (proj / "sim_ledger.json").write_text(
                    json.dumps({"schema_version": "1.0", "entries": tv["entries"]}, indent=2),
                    encoding="utf-8",
                )

                flags = detect_post_hoc_fixes(tv["entries"])
                self.assertEqual([eid for eid, is_fix in flags.items() if is_fix], exp["post_hoc_fix_ids"])

                summary = compute_ledger_metrics(proj)["summary"]
                self.assertEqual(summary["accepted"], exp["accepted_total"])
                self.assertEqual(summary["rejected"], exp["rejected_total"])
                self.assertEqual(summary["post_hoc_fix_count"], exp["post_hoc_fix_count"])
                self.assertEqual(summary["repeat_rejection_count"], exp["repeat_rejection_count"])
                self.assertEqual(round(summary["post_hoc_fix_count"] / summary["accepted"], 6), exp["post_hoc_rework_rate"])

                empty_proj = tmp_path / "empty_proj"
                empty_proj.mkdir()
                empty_summary = compute_ledger_metrics(empty_proj)["summary"]
                empty_rework = (
                    round(empty_summary["post_hoc_fix_count"] / empty_summary["accepted"], 6)
                    if empty_summary["accepted"] > 0
                    else None
                )
                self.assertIsNone(empty_rework)
                self.assertEqual(empty_rework, exp["empty_ledger_expected"]["post_hoc_rework_rate"])

    def test_tv06_anti_survivorship_timed_out_exclusions_and_commit_mismatch(self) -> None:
        tv = _vector_by_id("TV-06")
        exp = tv["expected"]

        non_timeout_exclusions = [
            r["run_id"] for r in tv["records"] if r["status"] in ("rate_limited", "aborted", "error")
        ]
        self.assertEqual(non_timeout_exclusions, exp["excluded_non_timeout_run_ids"])

        report = compare_trial_runs(tv["records"])
        self.assertEqual([m["task_id"] for m in report["mismatched_groups"]], exp["mismatched_task_ids"])
        self.assertEqual(report["mismatched_groups"][0]["differing_fields"], exp["mismatched_differing_fields"])

        t01_records = [r for r in tv["records"] if r["task_id"] == "T01"]
        for arm, exp_arm in exp["arms"].items():
            arm_runs = [r for r in t01_records if r["arm"] == arm]
            got = _oracle_arm_summary(arm_runs)
            for key, expected_val in exp_arm.items():
                self.assertEqual(got[key], expected_val, f"TV-06 {arm}.{key}: got {got[key]} != {expected_val}")

        solve_delta = round(
            exp["arms"]["arm_c_full_crsi"]["verified_solve_rate"]
            - exp["arms"]["arm_a_control"]["verified_solve_rate"],
            6,
        )
        self.assertEqual(solve_delta, exp["pairwise_c_vs_a"]["verified_solve_rate_delta_mean"])


if __name__ == "__main__":
    unittest.main()
