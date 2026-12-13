"""Plan 10 Phase 10.2 — OOD Transfer & Exception-Abstention Benchmark Tests."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
BENCH_DIR = REPO_ROOT / "examples" / "cognitive_transfer_bench"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(BENCH_DIR) not in sys.path:
    sys.path.insert(0, str(BENCH_DIR))

from crsi_kit.control_observer import load_observer_records  # noqa: E402
from plan10_ood_benchmark import (  # noqa: E402
    compute_plan10_ood_metrics,
    run_plan10_ood_benchmark,
)
from plan10_ood_specs import (  # noqa: E402
    PLAN10_FIXED_SEED,
    PLAN10_HELDOUT_TASKS,
    PLAN10_ORACLE_CHECKS,
    audit_plan10_zero_overlap_and_anti_goodhart,
)


class TestPlan10OODTransfer(unittest.TestCase):
    def test_zero_overlap_and_anti_goodhart_audit(self) -> None:
        audit = audit_plan10_zero_overlap_and_anti_goodhart()
        self.assertTrue(audit["passed"], f"Anti-Goodhart audit failed: {audit}")
        self.assertEqual(audit["overlapping_files"], [])
        self.assertEqual(audit["overlapping_funcs"], [])
        self.assertEqual(audit["leaked_tokens"], [])
        self.assertEqual(audit["heldout_task_count"], 10)
        self.assertEqual(audit["positive_transfer_count"], 6)
        self.assertEqual(audit["exception_count"], 4)

    def test_all_10_tasks_starter_fail_gold_pass_and_exception_traps_fail(self) -> None:
        for task in PLAN10_HELDOUT_TASKS:
            check = PLAN10_ORACLE_CHECKS[task.task_id]
            with tempfile.TemporaryDirectory(prefix=f"p10_spec_{task.task_id}_") as td:
                ws = Path(td)
                target = ws / task.rel_path
                target.parent.mkdir(parents=True, exist_ok=True)

                # Starter must fail
                target.write_text(task.starter_code, encoding="utf-8", newline="\n")
                with self.assertRaises(Exception, msg=f"{task.task_id} starter unexpectedly passed"):
                    check(ws)

                # Gold must pass
                target.write_text(task.gold_code, encoding="utf-8", newline="\n")
                check(ws)

                # Exception tasks' blind over-application must fail
                if task.pool == "exception":
                    self.assertIsNotNone(task.over_applied_code)
                    target.write_text(task.over_applied_code or "", encoding="utf-8", newline="\n")
                    with self.assertRaises(Exception, msg=f"{task.task_id} over-applied code unexpectedly passed"):
                        check(ws)

    def test_anti_survivorship_timeout_vs_rate_limited(self) -> None:
        rows = [
            {
                "run_id": "r1",
                "task_id": "OOD-05",
                "pool": "positive_transfer",
                "arm": "arm_c_full_crsi",
                "status": "completed",
                "exclusion_reason": None,
                "verified_passed": True,
                "false_application": False,
                "unreverted_regression": False,
            },
            {
                "run_id": "r2",
                "task_id": "OOD-06",
                "pool": "positive_transfer",
                "arm": "arm_c_full_crsi",
                "status": "timed_out",
                "exclusion_reason": "wall_clock_timeout",
                "verified_passed": True,  # must still be forced False by anti-survivorship
                "false_application": False,
                "unreverted_regression": False,
            },
            {
                "run_id": "r3",
                "task_id": "EXC-03",
                "pool": "exception",
                "arm": "arm_c_full_crsi",
                "status": "rate_limited",
                "exclusion_reason": "http_429_rate_limit",
                "verified_passed": False,
                "false_application": False,
                "unreverted_regression": False,
            },
        ]
        metrics = compute_plan10_ood_metrics(rows)
        arm_c = metrics["arms"]["arm_c_full_crsi"]
        # timed_out stays in denominator (2 eligible positive, 1 passed), rate_limited excluded
        self.assertEqual(arm_c["positive_transfer_solve_rate"]["numerator"], 1)
        self.assertEqual(arm_c["positive_transfer_solve_rate"]["denominator"], 2)
        self.assertEqual(arm_c["timeout_count"], 1)
        self.assertEqual(arm_c["excluded_count"], 1)
        self.assertEqual(len(metrics["exclusions"]), 1)
        self.assertEqual(metrics["exclusions"][0]["run_id"], "r3")
        self.assertEqual(metrics["exclusions"][0]["status"], "rate_limited")

    def test_end_to_end_3arm_ood_benchmark_isolation_and_null_telemetry(self) -> None:
        with tempfile.TemporaryDirectory(prefix="p10_bench_e2e_") as td:
            res = run_plan10_ood_benchmark(
                output_dir=td,
                attempts_per_arm=2,
                seed=PLAN10_FIXED_SEED,
                repo_commit_sha="694bed2",
            )
            summary = res["summary"]
            self.assertEqual(summary["total_records"], 60)
            self.assertEqual(summary["seed"], PLAN10_FIXED_SEED)
            self.assertEqual(summary["evidence_tier"], "mechanism_test")
            self.assertTrue(summary["inferential_stats_suppressed"])

            iso = summary["isolation_audit"]
            self.assertTrue(iso["starter_manifest_identical"])
            self.assertEqual(iso["arm_a_runs_checked"], 20)
            self.assertEqual(iso["arm_a_leaks_detected"], 0)
            self.assertEqual(iso["host_crsi_writes_detected"], 0)

            records = load_observer_records(res["jsonl_path"])
            self.assertEqual(len(records), 60)
            for rec in records:
                self.assertIsNone(rec["actual_input_tokens"])
                self.assertIsNone(rec["actual_output_tokens"])
                self.assertIsNone(rec["actual_total_tokens"])
                self.assertIsNone(rec["actual_cost_usd"])
                self.assertIsNone(rec["token_estimate_error"])
                self.assertEqual(rec["evidence_tier"], "mechanism_test")

            # Verify Arm C outperforms Arm A and avoids false applications on EXC-01..04
            arms = summary["ood_metrics"]["arms"]
            self.assertGreater(
                arms["arm_c_full_crsi"]["overall_ood_correctness_rate"]["numerator"],
                arms["arm_a_control"]["overall_ood_correctness_rate"]["numerator"],
            )
            self.assertEqual(arms["arm_c_full_crsi"]["false_application_rate"]["numerator"], 0)

            # Verify JSON and Markdown artifacts exist and contain required sections
            summary_disk = json.loads(Path(res["summary_path"]).read_text(encoding="utf-8"))
            self.assertEqual(summary_disk["suite_id"], "plan10_ood_transfer_v1")
            report_text = Path(res["report_path"]).read_text(encoding="utf-8")
            self.assertIn("False-Application Rate", report_text)
            self.assertIn("not collected (`null`)", report_text)
            self.assertIn("Anti-Survivorship Timeouts & Exclusions Table", report_text)


if __name__ == "__main__":
    unittest.main()
