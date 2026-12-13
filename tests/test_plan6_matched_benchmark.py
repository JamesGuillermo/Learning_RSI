"""Focused verification tests for Plan 6 Phase 6.5 Matched 3-Arm Benchmark Runs."""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
BENCH_SCRIPT = REPO_ROOT / "examples" / "cognitive_transfer_bench" / "plan6_matched_benchmark.py"
RESULTS_DIR = REPO_ROOT / "examples" / "cognitive_transfer_bench" / "plan6_results"
COMMITTED_JSONL = RESULTS_DIR / "plan6_3arm_observer_runs.jsonl"
COMMITTED_REPORT = RESULTS_DIR / "PLAN6_BENCHMARK_REPORT.md"


def _load_bench_module():
    spec = importlib.util.spec_from_file_location("plan6_matched_benchmark", BENCH_SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["plan6_matched_benchmark"] = mod
    spec.loader.exec_module(mod)
    return mod


class TestPlan6MatchedBenchmark(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="crsi_test_p65_")
        self.tmp_root = Path(self._tmp.name)
        self._env_backup = {
            "CRSI_HOME": os.environ.get("CRSI_HOME"),
            "CRSI_CONTROLLER_DIR": os.environ.get("CRSI_CONTROLLER_DIR"),
            "CRSI_OBSERVER_DIR": os.environ.get("CRSI_OBSERVER_DIR"),
            "CRSI_CONTROL_MODE": os.environ.get("CRSI_CONTROL_MODE"),
        }
        os.environ["CRSI_HOME"] = str(self.tmp_root / "isolated_home")
        os.environ["CRSI_CONTROLLER_DIR"] = str(self.tmp_root / "isolated_ctrl")
        os.environ.pop("CRSI_OBSERVER_DIR", None)
        os.environ.pop("CRSI_CONTROL_MODE", None)

    def tearDown(self) -> None:
        for key, val in self._env_backup.items():
            if val is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = val
        self._tmp.cleanup()

    def test_committed_72_row_artifact_integrity_and_conservative_gating(self) -> None:
        from crsi_kit.control_observer import load_observer_records
        from crsi_kit.statistical_summary import summarize_observer_logs_statistics

        self.assertTrue(COMMITTED_JSONL.is_file(), f"Missing {COMMITTED_JSONL}")
        self.assertTrue(COMMITTED_REPORT.is_file(), f"Missing {COMMITTED_REPORT}")

        records = load_observer_records(COMMITTED_JSONL)
        self.assertEqual(len(records), 72)

        # Verify all 12 pre-registered tasks T01..T12 are present with K=2 x 3 arms
        task_ids = sorted({r["task_id"] for r in records})
        self.assertEqual(task_ids, [f"T{i:02d}" for i in range(1, 13)])

        # Verify strict null telemetry for unexposed provider tokens/cost and Arm A zero-memory invariant
        for rec in records:
            self.assertIsNone(rec["actual_input_tokens"])
            self.assertIsNone(rec["actual_output_tokens"])
            self.assertIsNone(rec["actual_total_tokens"])
            self.assertIsNone(rec["actual_tokens"])
            self.assertIsNone(rec["actual_cost_usd"])
            self.assertIsNone(rec["token_estimate_error"])
            self.assertIsInstance(rec["estimated_tokens"], int)
            self.assertGreater(rec["estimated_tokens"], 0)
            self.assertEqual(rec["evidence_tier"], "mechanism_test")
            if rec["arm"] == "arm_a_control":
                self.assertTrue(rec["memory_reads_disabled"])
                self.assertEqual(rec["memory_reads_count"], 0)

        summary = summarize_observer_logs_statistics(COMMITTED_JSONL)
        self.assertEqual(summary["counts"]["matched_tasks"], 12)
        self.assertEqual(summary["counts"]["min_attempts_per_arm_observed"], 2)
        self.assertEqual(summary["counts"]["eligible_runs"], 72)
        self.assertEqual(summary["counts"]["timeout_count"], 0)
        self.assertEqual(summary["counts"]["exclusions"], 0)
        self.assertEqual(summary["counts"]["mismatched_groups"], 0)

        # Conservative sufficiency gate MUST suppress inference for mechanism_test
        self.assertFalse(summary["is_sufficient"])
        self.assertEqual(summary["evidence_label"], "descriptive / insufficient evidence")
        self.assertTrue(summary["inferential_stats_suppressed"])
        self.assertIsNone(summary["inferential_summaries"])

        # Dual-channel cost per solved task: actual USD/tokens strictly None, wall-time & est tokens non-null
        for arm_data in summary["arms"].values():
            self.assertIsNone(arm_data["actual_cost_usd_per_solved_task"])
            self.assertIsNone(arm_data["actual_tokens_per_solved_task"])
            self.assertIsNotNone(arm_data["wall_time_sec_per_solved_task"])
            self.assertIsNotNone(arm_data["estimated_tokens_per_solved_task"])

        # Regression trap (T12) prevented in Arm C (0/24 unreverted regressions)
        self.assertEqual(summary["arms"]["arm_c_full_crsi"]["unreverted_regression"]["count"], 0)
        self.assertGreater(summary["arms"]["arm_a_control"]["unreverted_regression"]["count"], 0)

        # Report contains required auditable sections & T08 hand-verification guide
        report_text = COMMITTED_REPORT.read_text(encoding="utf-8")
        self.assertIn("descriptive / insufficient evidence", report_text)
        self.assertIn("Human Hand-Verification Guide", report_text)
        self.assertIn("T08", report_text)
        self.assertIn("`null`", report_text)

    def test_live_isolated_runner_with_zero_leakage_trap_audit(self) -> None:
        bench = _load_bench_module()
        out_dir = self.tmp_root / "live_out"
        result = bench.run_matched_3arm_benchmark(
            output_dir=out_dir,
            attempts_per_arm=1,
            repo_commit_sha="testsha1",
            batch_id="test_batch_k1",
        )
        self.assertEqual(result["total_records"], 36)
        self.assertEqual(result["trap_audit"]["arm_a_runs_checked"], 12)
        self.assertEqual(result["trap_audit"]["arm_a_leaks_detected"], 0)
        self.assertFalse(result["summary"]["is_sufficient"])
        self.assertTrue(result["summary"]["inferential_stats_suppressed"])
        self.assertIsNone(result["summary"]["inferential_summaries"])
        self.assertTrue((out_dir / bench.DEFAULT_JSONL_NAME).is_file())
        self.assertTrue((out_dir / bench.DEFAULT_REPORT_NAME).is_file())


if __name__ == "__main__":
    unittest.main()
