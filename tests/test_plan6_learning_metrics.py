"""Tests for Plan 6, Phase 6.3 Descriptive Learning Metrics (`crsi_kit/learning_metrics.py`)."""

from __future__ import annotations

import copy
import json
import math
from pathlib import Path
import tempfile
import unittest

from crsi_kit.learning_metrics import (
    HIGHER_IS_BETTER,
    LOWER_IS_BETTER,
    compute_descriptive_learning_metrics,
    compute_repeat_error_relative_reduction,
    compute_sim_ledger_learning_metrics,
    summarize_arm_learning_metrics,
    summarize_sim_ledger_learning_metrics,
)
from crsi_kit.sim_store import init_ledger
from crsi_kit.trial_compare import DuplicateRunError
from tests._test_isolation import IsolatedCRSITestCase

FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "plan6_metric_test_vectors.json"


def _load_vectors() -> dict[str, dict]:
    payload = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    return {vec["id"]: vec for vec in payload["vectors"]}


class TestPlan6DescriptiveLearningMetrics(IsolatedCRSITestCase):
    """Verify Descriptive Learning Metrics against TV-01, TV-02, TV-04, TV-05/05b, TV-06 and edge cases."""

    def setUp(self) -> None:
        super().setUp()
        self.vectors = _load_vectors()

    def test_tv01_balanced_three_arm_batch(self) -> None:
        vec = self.vectors["TV-01"]
        expected = vec["expected"]
        report = compute_descriptive_learning_metrics(vec["records"])

        self.assertEqual(report["counts"]["matched_tasks"], expected["matched_tasks"])
        self.assertEqual(report["counts"]["min_attempts_per_arm_observed"], expected["min_attempts_per_arm_observed"])
        self.assertEqual(report["counts"]["mismatched_groups"], 0)
        self.assertEqual(report["counts"]["exclusions"], 0)

        for arm_name, exp_arm in expected["arms"].items():
            got = report["arms"][arm_name]
            for key in (
                "eligible_runs",
                "timeout_count",
                "solved_count",
                "verified_solve_rate",
                "verified_score_mean",
                "repeat_error_count_mean",
                "zero_repeat_error_rate",
                "unreverted_regression_rate",
                "wall_time_sec_sum",
                "wall_time_sec_per_solved_task",
                "actual_total_tokens_sum",
                "actual_tokens_per_solved_task",
                "actual_cost_usd_sum",
                "actual_cost_usd_per_solved_task",
                "estimated_tokens_sum",
                "estimated_tokens_per_solved_task",
                "token_estimate_bias_mean",
                "token_estimate_mape",
            ):
                self.assertEqual(got[key], exp_arm[key], msg=f"TV-01 {arm_name}.{key}")
            # Raw denominators always surfaced alongside percentages
            self.assertEqual(got["verified_solve"]["solved_count"], exp_arm["solved_count"])
            self.assertEqual(got["verified_solve"]["observed"], exp_arm["eligible_runs"])
            self.assertIn(f"{exp_arm['solved_count']}/{exp_arm['eligible_runs']}", got["verified_solve"]["display"])

        # All 3 standard pairs must be present
        for pair_key in (
            "arm_c_full_crsi_vs_arm_a_control",
            "arm_c_full_crsi_vs_arm_b_fts5",
            "arm_b_fts5_vs_arm_a_control",
        ):
            self.assertIn(pair_key, report["pairwise_deltas"])
            self.assertEqual(report["pairwise_deltas"][pair_key]["paired_group_count"], 2)

        exp_ca = expected["pairwise_c_vs_a"]
        got_ca = report["pairwise_deltas"]["arm_c_full_crsi_vs_arm_a_control"]
        self.assertEqual(got_ca["deltas"]["verified_solve_rate_delta"]["mean"], exp_ca["verified_solve_rate_delta_mean"])
        self.assertEqual(got_ca["deltas"]["verified_solve_rate_delta"]["wins"], 2)
        self.assertEqual(got_ca["deltas"]["verified_solve_rate_delta"]["ties"], 0)
        self.assertEqual(got_ca["deltas"]["verified_solve_rate_delta"]["losses"], 0)
        self.assertEqual(got_ca["deltas"]["verified_solve_rate_delta"]["direction"], HIGHER_IS_BETTER)
        self.assertEqual(
            got_ca["deltas"]["repeat_error_count_mean_delta"]["mean"],
            exp_ca["repeat_error_count_mean_delta_mean"],
        )
        self.assertEqual(got_ca["deltas"]["repeat_error_count_mean_delta"]["wins"], 2)
        self.assertEqual(got_ca["deltas"]["repeat_error_count_mean_delta"]["direction"], LOWER_IS_BETTER)
        self.assertEqual(
            got_ca["repeat_error_relative_reduction_overall"],
            exp_ca["repeat_error_relative_reduction_overall"],
        )
        self.assertEqual(
            got_ca["deltas"]["repeat_error_relative_reduction"]["group_deltas"],
            exp_ca["repeat_error_relative_reduction_group_means"],
        )
        self.assertEqual(
            got_ca["deltas"]["unreverted_regression_rate_delta"]["mean"],
            exp_ca["unreverted_regression_rate_delta_mean"],
        )
        self.assertEqual(
            got_ca["deltas"]["wall_time_sec_mean_delta"]["mean"],
            exp_ca["wall_time_sec_mean_delta_mean"],
        )
        self.assertEqual(
            got_ca["deltas"]["actual_cost_usd_mean_delta"]["mean"],
            exp_ca["actual_cost_usd_mean_delta_mean"],
        )
        self.assertEqual(
            got_ca["cost_per_solved_task_deltas"]["actual_cost_usd_per_solved_task_delta"],
            exp_ca["actual_cost_usd_per_solved_task_delta"],
        )

    def test_tv02_zero_solved_task_arm(self) -> None:
        vec = self.vectors["TV-02"]
        expected = vec["expected"]
        report = compute_descriptive_learning_metrics(vec["records"])

        arm_a = report["arms"]["arm_a_control"]
        self.assertEqual(arm_a["solved_count"], 0)
        self.assertEqual(arm_a["verified_solve_rate"], 0.0)
        self.assertEqual(arm_a["verified_solve"]["display"], "0/2 (0.0%)")
        self.assertIsNone(arm_a["actual_cost_usd_per_solved_task"])

        got_ca = report["pairwise_deltas"]["arm_c_full_crsi_vs_arm_a_control"]
        self.assertEqual(
            got_ca["deltas"]["verified_solve_rate_delta"]["mean"],
            expected["pairwise_c_vs_a"]["verified_solve_rate_delta_mean"],
        )
        self.assertIsNone(got_ca["cost_per_solved_task_deltas"]["actual_cost_usd_per_solved_task_delta"])

    def test_tv04_zero_baseline_repeat_error_guard(self) -> None:
        vec = self.vectors["TV-04"]
        report = compute_descriptive_learning_metrics(vec["records"])

        got_ca = report["pairwise_deltas"]["arm_c_full_crsi_vs_arm_a_control"]
        self.assertIsNone(got_ca["repeat_error_relative_reduction_overall"])
        self.assertEqual(got_ca["deltas"]["repeat_error_relative_reduction"]["observed"], 0)
        self.assertIsNone(got_ca["deltas"]["repeat_error_relative_reduction"]["mean"])

        # Direct helper checks
        self.assertIsNone(compute_repeat_error_relative_reduction(0.0, 0.0))
        self.assertIsNone(compute_repeat_error_relative_reduction(1.0, -0.5))
        self.assertIsNone(compute_repeat_error_relative_reduction(None, 2.0))
        self.assertEqual(compute_repeat_error_relative_reduction(0.5, 2.0), 0.75)
        self.assertEqual(compute_repeat_error_relative_reduction(3.0, 2.0), -0.5)
        with self.assertRaises(ValueError):
            compute_repeat_error_relative_reduction(math.nan, 2.0)
        with self.assertRaises(ValueError):
            compute_repeat_error_relative_reduction(True, 2.0)  # type: ignore[arg-type]

    def test_tv05_sim_ledger_rework_and_repeat_rejection_and_empty(self) -> None:
        vec = self.vectors["TV-05"]
        exp = vec["expected"]
        got = summarize_sim_ledger_learning_metrics(vec["entries"])

        self.assertEqual(got["accepted_total"], exp["accepted_total"])
        self.assertEqual(got["rejected_total"], exp["rejected_total"])
        self.assertEqual(got["post_hoc_fix_ids"], exp["post_hoc_fix_ids"])
        self.assertEqual(got["post_hoc_fix_count"], exp["post_hoc_fix_count"])
        self.assertEqual(got["post_hoc_rework_rate"], exp["post_hoc_rework_rate"])
        self.assertEqual(got["post_hoc_rework"]["display"], "1/4 (25.0%)")
        self.assertEqual(got["repeat_rejection_count"], exp["repeat_rejection_count"])
        self.assertEqual(got["reuse_opportunities"], exp["reuse_opportunities"])
        self.assertEqual(got["repeat_rejection_rate"], exp["repeat_rejection_rate"])
        self.assertEqual(got["repeat_rejection_avoidance_rate"], exp["repeat_rejection_avoidance_rate"])
        self.assertEqual(got["repeat_rejection_avoidance"]["display"], "0/1 (0.0%)")

        # TV-05b: empty ledger returns strictly None rates
        empty = summarize_sim_ledger_learning_metrics([])
        for key, exp_val in exp["empty_ledger_expected"].items():
            self.assertIs(empty[key], exp_val)
        self.assertEqual(empty["post_hoc_rework"]["display"], "null (0/0)")

        # Subsequent Accepted attempt on previously Rejected problem_id counts as avoided reuse opportunity
        extended = list(vec["entries"]) + [
            {
                "id": "SIM-0007",
                "timestamp": "2026-12-13T00:06:00Z",
                "problem_id": "LOCK_RACE",
                "target": "crsi_kit/foo.py",
                "verdict": "Accepted",
                "rationale": "Clean retry on LOCK_RACE",
            }
        ]
        got_ext = summarize_sim_ledger_learning_metrics(extended)
        self.assertEqual(got_ext["reuse_opportunities"], 2)
        self.assertEqual(got_ext["repeat_rejection_count"], 1)
        self.assertEqual(got_ext["repeat_rejection_rate"], 0.5)
        self.assertEqual(got_ext["repeat_rejection_avoidance_rate"], 0.5)
        self.assertEqual(got_ext["repeat_rejection_avoidance"]["display"], "1/2 (50.0%)")

        # File-backed helper under isolated tempdir
        with tempfile.TemporaryDirectory() as tmp:
            init_ledger(tmp, project_name="tv05-test")
            disk_empty = compute_sim_ledger_learning_metrics(tmp)
            self.assertIsNone(disk_empty["post_hoc_rework_rate"])
            self.assertIsNone(disk_empty["repeat_rejection_avoidance_rate"])

    def test_tv06_anti_survivorship_timeout_exclusions_and_commit_mismatch(self) -> None:
        vec = self.vectors["TV-06"]
        exp = vec["expected"]
        report = compute_descriptive_learning_metrics(vec["records"])

        self.assertEqual(report["counts"]["matched_tasks"], exp["matched_tasks"])
        self.assertEqual([e["run_id"] for e in report["exclusions"]], exp["excluded_non_timeout_run_ids"])
        self.assertEqual([m["task_id"] for m in report["mismatched_groups"]], exp["mismatched_task_ids"])
        self.assertEqual(report["mismatched_groups"][0]["differing_fields"], exp["mismatched_differing_fields"])

        for arm_name, exp_arm in exp["arms"].items():
            got = report["arms"][arm_name]
            for key, exp_val in exp_arm.items():
                self.assertEqual(got[key], exp_val, msg=f"TV-06 {arm_name}.{key}")

        # Anti-survivorship proof: timed_out run is counted as failed (1/2 = 0.5, NOT 1/1 = 1.0)
        self.assertEqual(report["arms"]["arm_a_control"]["verified_solve"]["display"], "1/2 (50.0%)")
        self.assertEqual(report["arms"]["arm_a_control"]["timeout"]["display"], "1/2 (50.0%)")
        self.assertEqual(
            report["pairwise_deltas"]["arm_c_full_crsi_vs_arm_a_control"]["deltas"]["verified_solve_rate_delta"]["mean"],
            exp["pairwise_c_vs_a"]["verified_solve_rate_delta_mean"],
        )

    def test_edge_cases_null_telemetry_error_exclusion_duplicates_and_command_events(self) -> None:
        base_a = copy.deepcopy(self.vectors["TV-04"]["records"][0])
        base_c = copy.deepcopy(self.vectors["TV-04"]["records"][1])

        # Null telemetry stays strictly None (never coerced to 0 or False)
        null_a = copy.deepcopy(base_a)
        null_a["run_id"] = "edge_null_a"
        null_a["verified_passed"] = None
        null_a["verified_score"] = None
        null_a["repeat_error_count"] = None
        null_a["unreverted_regression"] = None
        arm_summary = summarize_arm_learning_metrics([null_a])
        self.assertIsNone(arm_summary["verified_solve_rate"])
        self.assertEqual(arm_summary["verified_solve"]["display"], "null (0/0)")
        self.assertIsNone(arm_summary["repeat_error_count_mean"])
        self.assertIsNone(arm_summary["zero_repeat_error_rate"])
        self.assertIsNone(arm_summary["unreverted_regression_rate"])

        # error status excluded with exclusion_reason; command_event ignored cleanly
        err_rec = copy.deepcopy(base_a)
        err_rec["run_id"] = "edge_err_a"
        err_rec["attempt_index"] = 2
        err_rec["status"] = "error"
        err_rec["exclusion_reason"] = "harness_crash"
        cmd_event = copy.deepcopy(base_a)
        cmd_event["record_type"] = "command_event"
        cmd_event["run_id"] = "edge_cmd_event_1"
        cmd_event["command_argv"] = ["python", "--version"]
        cmd_event["command_exit_code"] = 0
        rep = compute_descriptive_learning_metrics([base_a, base_c, err_rec, cmd_event])
        self.assertEqual(rep["counts"]["ignored_command_events"], 1)
        self.assertEqual(rep["counts"]["exclusions"], 1)
        self.assertEqual(rep["exclusions"][0]["status"], "error")
        self.assertEqual(rep["exclusions"][0]["exclusion_reason"], "harness_crash")

        # Duplicate run_id raises DuplicateRunError
        with self.assertRaises(DuplicateRunError):
            compute_descriptive_learning_metrics([base_a, copy.deepcopy(base_a)])

        # Duplicate (match_key, arm, attempt_index) with different run_id raises DuplicateRunError
        dup_slot = copy.deepcopy(base_a)
        dup_slot["run_id"] = "edge_dup_slot_a"
        with self.assertRaises(DuplicateRunError):
            compute_descriptive_learning_metrics([base_a, dup_slot])

        # Cross-model mismatch refused pairing
        mismatch_c = copy.deepcopy(base_c)
        mismatch_c["run_id"] = "edge_mismatch_c"
        mismatch_c["model_id"] = "other-model"
        rep_mismatch = compute_descriptive_learning_metrics([base_a, mismatch_c])
        self.assertEqual(rep_mismatch["counts"]["matched_groups"], 0)
        self.assertEqual(rep_mismatch["counts"]["mismatched_groups"], 1)
        self.assertEqual(rep_mismatch["mismatched_groups"][0]["differing_fields"], ["model_id"])


if __name__ == "__main__":
    unittest.main()
