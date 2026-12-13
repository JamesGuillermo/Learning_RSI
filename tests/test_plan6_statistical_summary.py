"""Unit tests for Plan 6 Phase 6.4 Conservative Statistical Summary."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from crsi_kit.learning_metrics import summarize_sim_ledger_learning_metrics
from crsi_kit.statistical_summary import (
    DEFAULT_BOOTSTRAP_SEED,
    INSUFFICIENT_EVIDENCE_LABEL,
    NULL_REASON_NO_NONZERO_DELTAS,
    NULL_REASON_NO_OBSERVED_DELTAS,
    STATISTICAL_SUMMARY_SCHEMA_NAME,
    STATISTICAL_SUMMARY_SCHEMA_VERSION,
    SUFFICIENT_EVIDENCE_LABEL,
    compute_conservative_statistical_summary,
    evaluate_evidence_sufficiency,
    exact_two_sided_sign_test,
    format_statistical_summary_markdown,
    seeded_bootstrap_ci,
    summarize_observer_logs_statistics,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
VECTORS_PATH = REPO_ROOT / "tests" / "fixtures" / "plan6_metric_test_vectors.json"


def _load_vectors() -> dict[str, dict]:
    payload = json.loads(VECTORS_PATH.read_text(encoding="utf-8"))
    return {vec["id"]: vec for vec in payload["vectors"]}


def _make_record(
    *,
    task_id: str,
    arm: str,
    attempt_index: int,
    verified_passed: bool,
    verified_score: float,
    wall_time_sec: float,
    repeat_error_count: int,
    unreverted_regression: bool = False,
    evidence_tier: str = "held_out_repeated_runs",
    provider: str | None = "demo-provider",
    model_id: str | None = "demo-model",
    model_version: str | None = "2026-12-01",
    repo_commit_sha: str = "aaa1111",
    status: str = "completed",
    actual_total_tokens: int | None = 2000,
    actual_cost_usd: float | None = 0.02,
    estimated_tokens: int | None = 2000,
) -> dict:
    return {
        "schema_version": "1.0",
        "record_type": "run_summary",
        "run_id": f"{task_id}_{arm}_{attempt_index}_{repo_commit_sha}",
        "batch_id": "batch_sufficient",
        "task_id": task_id,
        "attempt_index": attempt_index,
        "arm": arm,
        "protocol_version": "1.0",
        "evidence_tier": evidence_tier,
        "provider": provider,
        "model_id": model_id,
        "model_version": model_version,
        "repo_commit_sha": repo_commit_sha,
        "os_platform": "linux",
        "python_version": "3.11.9",
        "started_at_utc": "2026-12-13T00:00:00+00:00",
        "finished_at_utc": "2026-12-13T00:00:30+00:00",
        "status": status,
        "exclusion_reason": "timeout" if status == "timed_out" else None,
        "verified_passed": None if status == "timed_out" else verified_passed,
        "verified_score": None if status == "timed_out" else verified_score,
        "wall_time_sec": wall_time_sec,
        "command_count": 3,
        "repeat_error_count": repeat_error_count,
        "unreverted_regression": None if status == "timed_out" else unreverted_regression,
        "diff_files_changed": 1,
        "diff_lines_added": 6,
        "diff_lines_deleted": 2,
        "actual_input_tokens": None if actual_total_tokens is None else int(actual_total_tokens * 0.75),
        "actual_output_tokens": None if actual_total_tokens is None else int(actual_total_tokens * 0.25),
        "actual_total_tokens": actual_total_tokens,
        "actual_tokens": actual_total_tokens,
        "actual_cost_usd": actual_cost_usd,
        "estimated_tokens": estimated_tokens,
        "token_estimate_error": 0.0 if (actual_total_tokens and estimated_tokens is not None) else None,
        "raw_stdout_stderr_persisted": False,
        "memory_reads_disabled": arm == "arm_a_control",
        "memory_reads_count": 0 if arm == "arm_a_control" else 3,
    }


def _make_sufficient_batch(
    *,
    num_tasks: int = 10,
    attempts_per_arm: int = 2,
    evidence_tier: str = "held_out_repeated_runs",
    model_version: str | None = "2026-12-01",
    tie_tasks: int = 0,
) -> list[dict]:
    records: list[dict] = []
    for idx in range(1, num_tasks + 1):
        task_id = f"T{idx:02d}"
        is_tie = idx <= tie_tasks
        for attempt in range(1, attempts_per_arm + 1):
            a_pass = True if is_tie else (attempt == 1)
            c_pass = True
            records.append(
                _make_record(
                    task_id=task_id,
                    arm="arm_a_control",
                    attempt_index=attempt,
                    verified_passed=a_pass,
                    verified_score=1.0 if a_pass else 0.0,
                    wall_time_sec=40.0 + idx,
                    repeat_error_count=2,
                    unreverted_regression=not a_pass,
                    evidence_tier=evidence_tier,
                    model_version=model_version,
                    actual_total_tokens=2000,
                    actual_cost_usd=0.02,
                    estimated_tokens=2000,
                )
            )
            records.append(
                _make_record(
                    task_id=task_id,
                    arm="arm_c_full_crsi",
                    attempt_index=attempt,
                    verified_passed=c_pass,
                    verified_score=1.0,
                    wall_time_sec=25.0 + (idx * 0.5),
                    repeat_error_count=0,
                    unreverted_regression=False,
                    evidence_tier=evidence_tier,
                    model_version=model_version,
                    actual_total_tokens=1500,
                    actual_cost_usd=0.015,
                    estimated_tokens=1500,
                )
            )
    return records


class TestPlan6StatisticalSummary(unittest.TestCase):
    """Verify Plan 6 Phase 6.4 sufficiency gating, sign test, bootstrap CI, and TV-01..TV-06."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._env_patch = patch.dict(
            os.environ,
            {
                "CRSI_HOME": str(Path(self._tmp.name) / "crsi_home"),
                "CRSI_CONTROLLER_DIR": str(Path(self._tmp.name) / "crsi_controller"),
            },
            clear=False,
        )
        self._env_patch.start()
        self.vectors = _load_vectors()

    def tearDown(self) -> None:
        self._env_patch.stop()
        self._tmp.cleanup()

    def test_tv01_through_tv06_ratified_vectors(self) -> None:
        # TV-01: balanced 3-arm K=2, 2 tasks -> insufficient (2 < 10), inference suppressed
        tv01 = self.vectors["TV-01"]
        r01 = compute_conservative_statistical_summary(tv01["records"])
        exp01 = tv01["expected"]
        self.assertEqual(r01["schema"], STATISTICAL_SUMMARY_SCHEMA_NAME)
        self.assertEqual(r01["schema_version"], STATISTICAL_SUMMARY_SCHEMA_VERSION)
        self.assertEqual(r01["counts"]["matched_tasks"], exp01["matched_tasks"])
        self.assertEqual(r01["counts"]["min_attempts_per_arm_observed"], exp01["min_attempts_per_arm_observed"])
        self.assertIs(r01["is_sufficient"], exp01["is_sufficient"])
        self.assertEqual(r01["evidence_label"], exp01["evidence_label"])
        self.assertIs(r01["inferential_stats_suppressed"], exp01["inferential_stats_suppressed"])
        self.assertIsNone(r01["inferential_summaries"])
        self.assertEqual(r01["insufficiency_reasons"], ["matched_tasks_below_minimum (2 < 10)"])

        # TV-02 & TV-03: small-N batches suppress inference and preserve null cost telemetry
        for vid in ("TV-02", "TV-03"):
            rep = compute_conservative_statistical_summary(self.vectors[vid]["records"])
            self.assertFalse(rep["is_sufficient"])
            self.assertEqual(rep["evidence_label"], INSUFFICIENT_EVIDENCE_LABEL)
            self.assertTrue(rep["inferential_stats_suppressed"])
            self.assertIsNone(rep["inferential_summaries"])

        # TV-04: exact 4 insufficiency reasons match ratified fixture verbatim
        tv04 = self.vectors["TV-04"]
        r04 = compute_conservative_statistical_summary(tv04["records"])
        exp04 = tv04["expected"]
        self.assertEqual(r04["counts"]["matched_tasks"], exp04["matched_tasks"])
        self.assertEqual(r04["counts"]["min_attempts_per_arm_observed"], exp04["min_attempts_per_arm_observed"])
        self.assertFalse(r04["is_sufficient"])
        self.assertEqual(r04["evidence_label"], exp04["evidence_label"])
        self.assertTrue(r04["inferential_stats_suppressed"])
        self.assertIsNone(r04["inferential_summaries"])
        self.assertEqual(r04["insufficiency_reasons"], exp04["required_insufficiency_reasons"])

        # TV-05: SIM ledger vector remains consistent alongside statistical summary module
        tv05 = self.vectors["TV-05"]
        r05 = summarize_sim_ledger_learning_metrics(tv05["entries"])
        self.assertEqual(r05["post_hoc_rework_rate"], tv05["expected"]["post_hoc_rework_rate"])

        # TV-06: anti-survivorship timeout + exclusions + commit-SHA mismatch triggers mismatch reason
        tv06 = self.vectors["TV-06"]
        r06 = compute_conservative_statistical_summary(tv06["records"])
        self.assertFalse(r06["is_sufficient"])
        self.assertTrue(r06["inferential_stats_suppressed"])
        self.assertIsNone(r06["inferential_summaries"])
        self.assertEqual(r06["counts"]["timeout_count"], 1)
        self.assertEqual(r06["counts"]["exclusions"], 2)
        self.assertEqual(r06["counts"]["mismatched_groups"], 1)
        self.assertIn("mismatched_groups_detected (1)", r06["insufficiency_reasons"])
        self.assertTrue(any("Anti-survivorship" in c for c in r06["scope_caveats"]))
        self.assertTrue(any("excluded from KPI denominators" in c for c in r06["scope_caveats"]))

    def test_exact_two_sided_sign_test_known_values(self) -> None:
        # 10 positive, 0 negative: 2 * C(10,0) / 2^10 = 2 / 1024 = 0.001953125
        res10 = exact_two_sided_sign_test([0.5] * 10)
        self.assertEqual(res10["n_positive"], 10)
        self.assertEqual(res10["n_negative"], 0)
        self.assertEqual(res10["n_ties"], 0)
        self.assertEqual(res10["n_nonzero"], 10)
        self.assertEqual(res10["p_value"], round(2 / 1024, 6))
        self.assertIsNone(res10["null_reason"])

        # 8 positive, 0 negative, 2 zero ties -> ties ignored: 2 / 256 = 0.0078125 -> 0.007812
        res_ties = exact_two_sided_sign_test([0.5] * 8 + [0.0, 0.0, None])
        self.assertEqual(res_ties["observed"], 10)
        self.assertEqual(res_ties["total"], 11)
        self.assertEqual(res_ties["n_ties"], 2)
        self.assertEqual(res_ties["n_nonzero"], 8)
        self.assertEqual(res_ties["p_value"], round(2 / 256, 6))

        # 9 positive, 1 negative: 2 * (1 + 10) / 1024 = 22 / 1024 = 0.021484375
        res9_1 = exact_two_sided_sign_test([1.0] * 9 + [-0.5])
        self.assertEqual(res9_1["p_value"], round(22 / 1024, 6))

        # Balanced 5 positive, 5 negative -> clamped to 1.0
        res_bal = exact_two_sided_sign_test([1.0] * 5 + [-1.0] * 5)
        self.assertEqual(res_bal["p_value"], 1.0)

        # All zero ties -> p_value strictly None
        res_zero = exact_two_sided_sign_test([0.0, 0.0, 0.0])
        self.assertEqual(res_zero["n_nonzero"], 0)
        self.assertIsNone(res_zero["p_value"])
        self.assertEqual(res_zero["null_reason"], NULL_REASON_NO_NONZERO_DELTAS)

    def test_seeded_bootstrap_ci_determinism_and_null_handling(self) -> None:
        deltas = [0.5, 0.25, 0.5, 0.75, 0.0, 0.5, 0.25, 0.5, 0.5, 1.0]
        first = seeded_bootstrap_ci(deltas, seed=42, resamples=1000, confidence_level=0.95)
        second = seeded_bootstrap_ci(deltas, seed=42, resamples=1000, confidence_level=0.95)
        self.assertEqual(first, second)
        self.assertEqual(first["seed"], 42)
        self.assertEqual(first["resamples"], 1000)
        self.assertEqual(first["confidence_level"], 0.95)
        self.assertEqual(first["observed"], 10)
        self.assertLessEqual(first["ci_low"], first["observed_mean"])
        self.assertLessEqual(first["observed_mean"], first["ci_high"])
        self.assertIsNone(first["null_reason"])

        # Constant deltas collapse CI to exact point value
        const = seeded_bootstrap_ci([0.5] * 10, seed=DEFAULT_BOOTSTRAP_SEED, resamples=500)
        self.assertEqual(const["ci_low"], 0.5)
        self.assertEqual(const["ci_high"], 0.5)

        # Empty / all-null deltas stay strictly None
        empty = seeded_bootstrap_ci([None, None], seed=7, resamples=500)
        self.assertIsNone(empty["observed_mean"])
        self.assertIsNone(empty["ci_low"])
        self.assertIsNone(empty["ci_high"])
        self.assertEqual(empty["null_reason"], NULL_REASON_NO_OBSERVED_DELTAS)

    def test_sufficient_batch_enables_nonparametric_inference(self) -> None:
        records = _make_sufficient_batch(num_tasks=10, attempts_per_arm=2, tie_tasks=2)
        report_a = compute_conservative_statistical_summary(records, bootstrap_seed=12345, bootstrap_resamples=1000)
        report_b = compute_conservative_statistical_summary(records, bootstrap_seed=12345, bootstrap_resamples=1000)
        self.assertEqual(report_a, report_b)

        self.assertTrue(report_a["is_sufficient"])
        self.assertEqual(report_a["evidence_label"], SUFFICIENT_EVIDENCE_LABEL)
        self.assertFalse(report_a["inferential_stats_suppressed"])
        self.assertEqual(report_a["insufficiency_reasons"], [])
        self.assertIsNotNone(report_a["inferential_summaries"])
        self.assertTrue(any("do not generalize causally" in c for c in report_a["scope_caveats"]))

        pair = report_a["inferential_summaries"]["arm_c_full_crsi_vs_arm_a_control"]
        self.assertEqual(pair["paired_group_count"], 10)
        solve_stats = pair["metrics"]["verified_solve_rate_delta"]
        # 8 tasks have delta +0.5, 2 tie tasks have delta 0.0
        self.assertEqual(solve_stats["wins"], 8)
        self.assertEqual(solve_stats["ties"], 2)
        self.assertEqual(solve_stats["losses"], 0)
        self.assertEqual(solve_stats["sign_test"]["n_nonzero"], 8)
        self.assertEqual(solve_stats["sign_test"]["p_value"], round(2 / 256, 6))
        self.assertGreater(solve_stats["bootstrap_ci"]["ci_low"], 0.0)
        self.assertLessEqual(solve_stats["bootstrap_ci"]["ci_low"], solve_stats["mean"])
        self.assertLessEqual(solve_stats["mean"], solve_stats["bootstrap_ci"]["ci_high"])

        # Wall time strictly faster on all 10 tasks (negative deltas, lower_is_better)
        wt_stats = pair["metrics"]["wall_time_sec_mean_delta"]
        self.assertEqual(wt_stats["wins"], 10)
        self.assertEqual(wt_stats["sign_test"]["n_negative"], 10)
        self.assertEqual(wt_stats["sign_test"]["p_value"], round(2 / 1024, 6))
        self.assertLess(wt_stats["bootstrap_ci"]["ci_high"], 0.0)

        md = format_statistical_summary_markdown(report_a)
        self.assertIn("Paired Nonparametric Inference", md)
        self.assertIn("seed=12345", md)
        self.assertIn("Scope Caveats", md)

    def test_each_of_five_insufficiency_conditions_independently_suppresses(self) -> None:
        # (a1) matched_tasks == 0
        r_empty = compute_conservative_statistical_summary([])
        self.assertFalse(r_empty["is_sufficient"])
        self.assertTrue(r_empty["inferential_stats_suppressed"])
        self.assertIsNone(r_empty["inferential_summaries"])
        self.assertIn("no_matched_pairs", r_empty["insufficiency_reasons"])

        # (a2) matched_tasks < 10
        r_small = compute_conservative_statistical_summary(_make_sufficient_batch(num_tasks=9, attempts_per_arm=2))
        self.assertFalse(r_small["is_sufficient"])
        self.assertEqual(r_small["insufficiency_reasons"], ["matched_tasks_below_minimum (9 < 10)"])
        self.assertIsNone(r_small["inferential_summaries"])

        # (b) K == 1 < 2
        r_k1 = compute_conservative_statistical_summary(_make_sufficient_batch(num_tasks=10, attempts_per_arm=1))
        self.assertFalse(r_k1["is_sufficient"])
        self.assertEqual(r_k1["insufficiency_reasons"], ["attempts_per_arm_below_minimum (1 < 2)"])
        self.assertIsNone(r_k1["inferential_summaries"])

        # (c) evidence_tier conservative rollup: 1 dev_signal among held_out_repeated_runs -> dev_signal
        mixed_records = _make_sufficient_batch(num_tasks=10, attempts_per_arm=2)
        mixed_records[0]["evidence_tier"] = "dev_signal"
        r_tier = compute_conservative_statistical_summary(mixed_records)
        self.assertFalse(r_tier["is_sufficient"])
        self.assertEqual(r_tier["evidence_tier"], "dev_signal")
        self.assertTrue(r_tier["mixed_evidence_tiers"])
        self.assertEqual(r_tier["insufficiency_reasons"], ["evidence_tier_not_repeated_held_out (dev_signal)"])
        self.assertIsNone(r_tier["inferential_summaries"])

        # (d) unpinned_model_metadata
        r_unpinned = compute_conservative_statistical_summary(
            _make_sufficient_batch(num_tasks=10, attempts_per_arm=2, model_version=None)
        )
        self.assertFalse(r_unpinned["is_sufficient"])
        self.assertEqual(r_unpinned["insufficiency_reasons"], ["unpinned_model_metadata"])
        self.assertIsNone(r_unpinned["inferential_summaries"])

        # (e) mismatched_groups > 0
        mismatched = _make_sufficient_batch(num_tasks=10, attempts_per_arm=2)
        mismatched.append(
            _make_record(
                task_id="T11", arm="arm_a_control", attempt_index=1, verified_passed=True,
                verified_score=1.0, wall_time_sec=30.0, repeat_error_count=0, repo_commit_sha="aaa1111",
            )
        )
        mismatched.append(
            _make_record(
                task_id="T11", arm="arm_c_full_crsi", attempt_index=1, verified_passed=True,
                verified_score=1.0, wall_time_sec=25.0, repeat_error_count=0, repo_commit_sha="bbb2222",
            )
        )
        r_mismatch = compute_conservative_statistical_summary(mismatched)
        self.assertFalse(r_mismatch["is_sufficient"])
        self.assertEqual(r_mismatch["insufficiency_reasons"], ["mismatched_groups_detected (1)"])
        self.assertIsNone(r_mismatch["inferential_summaries"])

    def test_log_loader_and_fail_closed_validation(self) -> None:
        log_path = Path(self._tmp.name) / "observer.jsonl"
        records = _make_sufficient_batch(num_tasks=10, attempts_per_arm=2)
        log_path.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")

        loaded = summarize_observer_logs_statistics(log_path, bootstrap_resamples=200)
        self.assertEqual(loaded["source_files"], ["observer.jsonl"])
        self.assertTrue(loaded["is_sufficient"])

        with self.assertRaises(ValueError):
            exact_two_sided_sign_test([math.nan])
        with self.assertRaises(ValueError):
            exact_two_sided_sign_test([math.inf])
        with self.assertRaises(ValueError):
            exact_two_sided_sign_test([True])  # type: ignore[list-item]
        with self.assertRaises(ValueError):
            seeded_bootstrap_ci([0.5], resamples=10)
        with self.assertRaises(ValueError):
            seeded_bootstrap_ci([0.5], confidence_level=1.0)
        with self.assertRaises(ValueError):
            evaluate_evidence_sufficiency(
                matched_tasks=10,
                min_attempts_per_arm_observed=2,
                observed_evidence_tiers=["held_out_repeated_runs"],
                unpinned_model_metadata=False,
                mismatched_groups=0,
                min_matched_tasks=0,
            )


if __name__ == "__main__":
    unittest.main()
