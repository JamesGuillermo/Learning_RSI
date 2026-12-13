"""Tests for Plan 6, Phase 6.2 Dual-Channel Cost Contract (`crsi_kit/proof_metrics.py`)."""

from __future__ import annotations

import json
import math
from pathlib import Path
import unittest

from crsi_kit.control_observer import (
    append_observer_record,
    build_observer_record,
    load_observer_records,
)
from crsi_kit.proof_metrics import (
    CHANNEL_CLASS_ESTIMATED,
    CHANNEL_CLASS_MEASURED,
    NULL_REASON_INCOMPLETE_TELEMETRY,
    NULL_REASON_NO_TOKEN_PAIRS,
    NULL_REASON_ZERO_SOLVED,
    compute_cost_per_solved_task_delta,
    compute_token_estimate_abs_error,
    compute_token_estimate_error,
    compute_token_estimate_summary,
    extract_run_cost_channels,
    summarize_arm_costs,
    summarize_batch_costs,
)
from tests._test_isolation import IsolatedCRSITestCase

FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "plan6_metric_test_vectors.json"


def _load_vectors() -> dict[str, dict]:
    payload = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    return {vec["id"]: vec for vec in payload["vectors"]}


class TestPlan6DualChannelCostContract(IsolatedCRSITestCase):
    """Verify Dual-Channel Cost Contract against TV-01..TV-03 and edge cases."""

    def setUp(self) -> None:
        super().setUp()
        self.vectors = _load_vectors()

    def test_tv01_balanced_three_arm_batch_and_mape_non_cancellation(self) -> None:
        vec = self.vectors["TV-01"]
        result = summarize_batch_costs(vec["records"])
        expected_arms = vec["expected"]["arms"]

        for arm_name, exp in expected_arms.items():
            arm = result["arms"][arm_name]
            self.assertEqual(arm["eligible_runs"], exp["eligible_runs"])
            self.assertEqual(arm["timeout_count"], exp["timeout_count"])
            self.assertEqual(arm["solved_count"], exp["solved_count"])
            self.assertEqual(arm["actual_cost_usd_sum"], exp["actual_cost_usd_sum"])
            self.assertEqual(
                arm["actual_cost_usd_per_solved_task"],
                exp["actual_cost_usd_per_solved_task"],
            )
            self.assertEqual(arm["actual_total_tokens_sum"], exp["actual_total_tokens_sum"])
            self.assertEqual(
                arm["actual_tokens_per_solved_task"],
                exp["actual_tokens_per_solved_task"],
            )
            self.assertEqual(arm["wall_time_sec_sum"], exp["wall_time_sec_sum"])
            self.assertEqual(
                arm["wall_time_sec_per_solved_task"],
                exp["wall_time_sec_per_solved_task"],
            )
            self.assertEqual(arm["estimated_tokens_sum"], exp["estimated_tokens_sum"])
            self.assertEqual(
                arm["estimated_tokens_per_solved_task"],
                exp["estimated_tokens_per_solved_task"],
            )
            # Signed bias cancels to 0.0 while headline MAPE stays strictly positive
            self.assertEqual(arm["token_estimate_bias_mean"], exp["token_estimate_bias_mean"])
            self.assertEqual(arm["token_estimate_mape"], exp["token_estimate_mape"])
            self.assertEqual(arm["token_estimate_observed"], 4)
            self.assertEqual(arm["token_estimate_total"], 4)
            self.assertIsNone(arm["cost_per_solved_task_null_reason"])

            # Strict measured vs estimated labeling
            self.assertEqual(
                arm["channels"]["actual_cost_usd_per_solved_task"]["channel_class"],
                CHANNEL_CLASS_MEASURED,
            )
            self.assertEqual(
                arm["channels"]["actual_tokens_per_solved_task"]["channel_class"],
                CHANNEL_CLASS_MEASURED,
            )
            self.assertEqual(
                arm["channels"]["wall_time_sec_per_solved_task"]["channel_class"],
                CHANNEL_CLASS_MEASURED,
            )
            self.assertEqual(
                arm["channels"]["estimated_tokens_per_solved_task"]["channel_class"],
                CHANNEL_CLASS_ESTIMATED,
            )

        self.assertEqual(
            result["pairwise_cost_deltas"]["arm_c_vs_arm_a"][
                "actual_cost_usd_per_solved_task_delta"
            ],
            vec["expected"]["pairwise_c_vs_a"]["actual_cost_usd_per_solved_task_delta"],
        )
        # Strict finite JSON round-trip
        encoded = json.dumps(result, allow_nan=False)
        self.assertEqual(json.loads(encoded), result)

    def test_tv02_zero_solved_task_arm_returns_strict_null_never_zero_or_inf(self) -> None:
        vec = self.vectors["TV-02"]
        result = summarize_batch_costs(vec["records"])

        arm_a = result["arms"]["arm_a_control"]
        exp_a = vec["expected"]["arms"]["arm_a_control"]
        self.assertEqual(arm_a["solved_count"], 0)
        self.assertIsNone(arm_a["actual_cost_usd_per_solved_task"])
        self.assertIsNone(arm_a["actual_tokens_per_solved_task"])
        self.assertIsNone(arm_a["wall_time_sec_per_solved_task"])
        self.assertIsNone(arm_a["estimated_tokens_per_solved_task"])
        self.assertEqual(arm_a["cost_per_solved_task_null_reason"], exp_a["cost_per_solved_task_null_reason"])
        for ch_meta in arm_a["channels"].values():
            self.assertIsNone(ch_meta["value"])
            self.assertEqual(ch_meta["null_reason"], NULL_REASON_ZERO_SOLVED)

        arm_c = result["arms"]["arm_c_full_crsi"]
        exp_c = vec["expected"]["arms"]["arm_c_full_crsi"]
        self.assertEqual(arm_c["solved_count"], exp_c["solved_count"])
        self.assertEqual(arm_c["actual_cost_usd_per_solved_task"], exp_c["actual_cost_usd_per_solved_task"])
        self.assertEqual(arm_c["actual_tokens_per_solved_task"], exp_c["actual_tokens_per_solved_task"])
        self.assertEqual(arm_c["wall_time_sec_per_solved_task"], exp_c["wall_time_sec_per_solved_task"])
        self.assertEqual(arm_c["estimated_tokens_per_solved_task"], exp_c["estimated_tokens_per_solved_task"])

        self.assertIsNone(
            result["pairwise_cost_deltas"]["arm_c_vs_arm_a"][
                "actual_cost_usd_per_solved_task_delta"
            ]
        )

    def test_tv03_partial_telemetry_and_zero_actual_tokens_strict_completeness(self) -> None:
        vec = self.vectors["TV-03"]
        result = summarize_batch_costs(vec["records"])

        arm_a = result["arms"]["arm_a_control"]
        exp_a = vec["expected"]["arms"]["arm_a_control"]
        self.assertEqual(arm_a["solved_count"], exp_a["solved_count"])
        self.assertIsNone(arm_a["actual_cost_usd_per_solved_task"])
        self.assertEqual(arm_a["actual_cost_usd_missing_count"], exp_a["actual_cost_usd_missing_count"])
        self.assertEqual(
            arm_a["channels"]["actual_cost_usd_per_solved_task"]["null_reason"],
            NULL_REASON_INCOMPLETE_TELEMETRY,
        )
        self.assertIsNone(arm_a["actual_cost_usd_sum"])
        self.assertEqual(arm_a["actual_tokens_per_solved_task"], exp_a["actual_tokens_per_solved_task"])
        self.assertEqual(arm_a["wall_time_sec_per_solved_task"], exp_a["wall_time_sec_per_solved_task"])
        self.assertEqual(arm_a["estimated_tokens_per_solved_task"], exp_a["estimated_tokens_per_solved_task"])
        self.assertEqual(arm_a["token_estimate_observed"], exp_a["token_estimate_observed"])
        self.assertEqual(arm_a["token_estimate_total"], 2)
        self.assertEqual(arm_a["token_estimate_bias_mean"], exp_a["token_estimate_bias_mean"])
        self.assertEqual(arm_a["token_estimate_mape"], exp_a["token_estimate_mape"])

        arm_c = result["arms"]["arm_c_full_crsi"]
        exp_c = vec["expected"]["arms"]["arm_c_full_crsi"]
        self.assertEqual(arm_c["solved_count"], exp_c["solved_count"])
        self.assertIsNone(arm_c["actual_cost_usd_per_solved_task"])
        self.assertIsNone(arm_c["actual_tokens_per_solved_task"])
        self.assertEqual(arm_c["actual_cost_usd_missing_count"], 2)
        self.assertEqual(arm_c["actual_tokens_missing_count"], 2)
        self.assertEqual(arm_c["wall_time_sec_per_solved_task"], exp_c["wall_time_sec_per_solved_task"])
        self.assertEqual(arm_c["estimated_tokens_per_solved_task"], exp_c["estimated_tokens_per_solved_task"])
        self.assertEqual(arm_c["token_estimate_observed"], exp_c["token_estimate_observed"])
        self.assertIsNone(arm_c["token_estimate_bias_mean"])
        self.assertIsNone(arm_c["token_estimate_mape"])
        self.assertEqual(arm_c["token_estimate_null_reason"], NULL_REASON_NO_TOKEN_PAIRS)

    def test_token_estimate_error_and_abs_error_edge_cases(self) -> None:
        self.assertEqual(compute_token_estimate_error(2000, 2200), 0.1)
        self.assertEqual(compute_token_estimate_abs_error(2000, 2200), 0.1)
        self.assertEqual(compute_token_estimate_error(2000, 1600), -0.2)
        self.assertEqual(compute_token_estimate_abs_error(2000, 1600), 0.2)
        self.assertEqual(compute_token_estimate_error(1500, 1500), 0.0)
        self.assertEqual(compute_token_estimate_abs_error(1500, 1500), 0.0)

        # Null or actual == 0 must return None
        self.assertIsNone(compute_token_estimate_error(None, 1000))
        self.assertIsNone(compute_token_estimate_error(1000, None))
        self.assertIsNone(compute_token_estimate_error(0, 800))
        self.assertIsNone(compute_token_estimate_abs_error(None, 1000))
        self.assertIsNone(compute_token_estimate_abs_error(1000, None))
        self.assertIsNone(compute_token_estimate_abs_error(0, 800))

        # Reject invalid types / negative values fail-closed
        for bad_actual, bad_est in (
            (True, 100),
            (100, False),
            (-10, 100),
            (100, -1),
            (float("nan"), 100),
            (100, float("inf")),
        ):
            with self.assertRaises(ValueError):
                compute_token_estimate_error(bad_actual, bad_est)  # type: ignore[arg-type]
            with self.assertRaises(ValueError):
                compute_token_estimate_abs_error(bad_actual, bad_est)  # type: ignore[arg-type]

    def test_fail_closed_rejects_nan_infinity_negative_and_token_mismatch(self) -> None:
        base_rec = {
            "record_type": "run_summary",
            "run_id": "r1",
            "arm": "arm_a_control",
            "status": "completed",
            "verified_passed": True,
            "wall_time_sec": 10.0,
            "actual_total_tokens": 1000,
            "actual_tokens": 1000,
            "actual_cost_usd": 0.01,
            "estimated_tokens": 1000,
        }
        for field, bad_val in (
            ("actual_cost_usd", math.nan),
            ("actual_cost_usd", math.inf),
            ("actual_cost_usd", -math.inf),
            ("actual_cost_usd", -0.01),
            ("actual_cost_usd", True),
            ("wall_time_sec", math.nan),
            ("wall_time_sec", math.inf),
            ("wall_time_sec", -1.0),
            ("actual_total_tokens", -5),
            ("estimated_tokens", -1),
        ):
            mutated = dict(base_rec)
            mutated[field] = bad_val
            if field == "actual_total_tokens":
                mutated["actual_tokens"] = bad_val
            with self.assertRaises(ValueError, msg=f"Expected ValueError for {field}={bad_val!r}"):
                summarize_arm_costs([mutated])

        mismatch = dict(base_rec, actual_total_tokens=1000, actual_tokens=999)
        with self.assertRaises(ValueError):
            extract_run_cost_channels(mismatch)

        for bad_delta in (math.nan, math.inf, -math.inf, True):
            with self.assertRaises(ValueError):
                compute_cost_per_solved_task_delta(bad_delta, 0.01)  # type: ignore[arg-type]

    def test_anti_survivorship_timed_out_cost_counts_and_exclusions_ignored(self) -> None:
        records = [
            {
                "record_type": "run_summary",
                "run_id": "r_ok",
                "arm": "arm_a_control",
                "status": "completed",
                "verified_passed": True,
                "wall_time_sec": 40.0,
                "actual_total_tokens": 2000,
                "actual_cost_usd": 0.02,
                "estimated_tokens": 2000,
            },
            {
                "record_type": "run_summary",
                "run_id": "r_timeout",
                "arm": "arm_a_control",
                "status": "timed_out",
                "verified_passed": True,  # anti-survivorship forces False
                "wall_time_sec": 300.0,
                "actual_total_tokens": 6000,
                "actual_cost_usd": 0.08,
                "estimated_tokens": 6000,
            },
            {
                "record_type": "run_summary",
                "run_id": "r_rl",
                "arm": "arm_a_control",
                "status": "rate_limited",
                "verified_passed": None,
                "wall_time_sec": 5.0,
                "actual_total_tokens": None,
                "actual_cost_usd": None,
                "estimated_tokens": None,
            },
        ]
        arm = summarize_arm_costs(records)
        self.assertEqual(arm["eligible_runs"], 2)
        self.assertEqual(arm["excluded_runs"], 1)
        self.assertEqual(arm["timeout_count"], 1)
        self.assertEqual(arm["solved_count"], 1)
        # Elapsed cost and time of timed_out run MUST be included
        self.assertEqual(arm["actual_cost_usd_sum"], 0.1)
        self.assertEqual(arm["actual_cost_usd_per_solved_task"], 0.1)
        self.assertEqual(arm["actual_total_tokens_sum"], 8000)
        self.assertEqual(arm["actual_tokens_per_solved_task"], 8000.0)
        self.assertEqual(arm["wall_time_sec_sum"], 340.0)
        self.assertEqual(arm["wall_time_sec_per_solved_task"], 340.0)
        # Token estimate summary excludes rate_limited
        tok = compute_token_estimate_summary(records)
        self.assertEqual(tok["observed"], 2)
        self.assertEqual(tok["total"], 2)

    def test_isolated_observer_jsonl_round_trip(self) -> None:
        rec_a = build_observer_record(
            batch_id="batch_iso",
            task_id="T01",
            attempt_index=1,
            arm="arm_a_control",
            repo_commit_sha="abc1234",
            evidence_tier="held_out_repeated_runs",
            provider="demo-provider",
            model_id="demo-model",
            model_version="2026-12-01",
            verified_passed=True,
            verified_score=1.0,
            wall_time_sec=20.0,
            actual_input_tokens=800,
            actual_output_tokens=200,
            actual_cost_usd=0.01,
            estimated_tokens=1100,
        )
        rec_c = build_observer_record(
            batch_id="batch_iso",
            task_id="T01",
            attempt_index=1,
            arm="arm_c_full_crsi",
            repo_commit_sha="abc1234",
            evidence_tier="held_out_repeated_runs",
            provider="demo-provider",
            model_id="demo-model",
            model_version="2026-12-01",
            verified_passed=True,
            verified_score=1.0,
            wall_time_sec=10.0,
            actual_total_tokens=None,
            actual_cost_usd=None,
            estimated_tokens=900,
            memory_reads_disabled=False,
            memory_reads_count=2,
        )
        log_path = append_observer_record(rec_a)
        append_observer_record(rec_c)
        self.assertTrue(log_path.resolve().is_relative_to(self.isolated_home.resolve()))

        loaded = load_observer_records(log_path)
        summary = summarize_batch_costs(loaded)
        self.assertEqual(summary["arms"]["arm_a_control"]["actual_cost_usd_per_solved_task"], 0.01)
        self.assertEqual(summary["arms"]["arm_a_control"]["token_estimate_mape"], 0.1)
        # Arm C has no measured tokens/cost -> stays strictly null while estimated_tokens works
        self.assertIsNone(summary["arms"]["arm_c_full_crsi"]["actual_cost_usd_per_solved_task"])
        self.assertIsNone(summary["arms"]["arm_c_full_crsi"]["actual_tokens_per_solved_task"])
        self.assertEqual(summary["arms"]["arm_c_full_crsi"]["estimated_tokens_per_solved_task"], 900.0)
        self.assertEqual(
            summary["arms"]["arm_c_full_crsi"]["channels"]["estimated_tokens_per_solved_task"][
                "channel_class"
            ],
            CHANNEL_CLASS_ESTIMATED,
        )


if __name__ == "__main__":
    unittest.main()
