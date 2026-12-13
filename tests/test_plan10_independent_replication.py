"""Plan 10 Phase 10.5 — Independent Replication Verification Tests (`plan10_p105_independent_replication_v1`)."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
BENCH_DIR = REPO_ROOT / "examples" / "cognitive_transfer_bench"
for _p in (str(REPO_ROOT), str(BENCH_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from crsi_kit.control_observer import VALID_ARMS, load_observer_records  # noqa: E402
from plan10_independent_replication import (  # noqa: E402
    DEFAULT_JSONL_NAME,
    DEFAULT_REPORT_NAME,
    DEFAULT_RESULTS_DIR,
    DEFAULT_SUMMARY_NAME,
    compute_replication_metrics,
    run_independent_replication,
)
from plan10_replication_specs import (  # noqa: E402
    REPLICATION_DISTRACTOR_COUNT,
    REPLICATION_FIXED_SEED,
    REPLICATION_ORACLE_CHECKS,
    REPLICATION_SUITE_ID,
    REPLICATION_TASKS,
    audit_replication_zero_overlap,
    build_replication_distractors,
)


class TestPlan10IndependentReplication(unittest.TestCase):
    def test_zero_overlap_monorepo_layout_and_line_budget(self) -> None:
        audit = audit_replication_zero_overlap()
        self.assertTrue(audit["passed"], f"Zero-overlap audit failed: {audit}")
        self.assertEqual(audit["overlap_with_src"], [])
        self.assertEqual(audit["overlap_with_phase10_2"], [])
        self.assertEqual(audit["leaked_tokens_in_rules"], [])
        self.assertTrue(audit["nested_monorepo_layout"])
        self.assertEqual(len(build_replication_distractors()), REPLICATION_DISTRACTOR_COUNT)

        for fname in ("plan10_replication_specs.py", "plan10_independent_replication.py"):
            lines = (BENCH_DIR / fname).read_text(encoding="utf-8").splitlines()
            self.assertLess(len(lines), 450, f"{fname} exceeded 450-line budget: {len(lines)}")

    def test_oracles_fail_on_starter_and_pass_on_gold(self) -> None:
        with tempfile.TemporaryDirectory(prefix="crsi_p105_oracle_") as td:
            ws = Path(td)
            for task in REPLICATION_TASKS:
                p = ws / task.rel_path
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(task.starter_code, encoding="utf-8", newline="\n")
                with self.assertRaises(Exception, msg=f"Starter unexpectedly passed {task.task_id}"):
                    REPLICATION_ORACLE_CHECKS[task.task_id](ws)

                p.write_text(task.gold_code, encoding="utf-8", newline="\n")
                REPLICATION_ORACLE_CHECKS[task.task_id](ws)

    def test_anti_survivorship_timeouts_and_exclusions_contract(self) -> None:
        rows = [
            {"run_id": "r1", "task_id": "REP-01", "pool": "positive_transfer", "arm": "arm_c_full_crsi", "status": "completed", "verified_passed": True, "false_application": False, "unreverted_regression": False},
            {"run_id": "r2", "task_id": "REP-02", "pool": "positive_transfer", "arm": "arm_c_full_crsi", "status": "timed_out", "verified_passed": True, "false_application": False, "unreverted_regression": False},
            {"run_id": "r3", "task_id": "REP-03", "pool": "positive_transfer", "arm": "arm_c_full_crsi", "status": "rate_limited", "exclusion_reason": "http_429", "verified_passed": False, "false_application": False, "unreverted_regression": False},
            {"run_id": "r4", "task_id": "REP-EXC-01", "pool": "exception", "arm": "arm_c_full_crsi", "status": "aborted", "exclusion_reason": "user_aborted", "verified_passed": False, "false_application": False, "unreverted_regression": False},
        ]
        m = compute_replication_metrics(rows)
        arm_c = m["arms"]["arm_c_full_crsi"]
        # r1 passed + r2 timed_out coerced to False -> 1/2 eligible; r3 & r4 excluded
        self.assertEqual(arm_c["positive_transfer_solve_rate"]["numerator"], 1)
        self.assertEqual(arm_c["positive_transfer_solve_rate"]["denominator"], 2)
        self.assertEqual(arm_c["timeout_count"], 1)
        self.assertEqual(arm_c["excluded_count"], 2)
        self.assertEqual(m["total_timeout_count"], 1)
        self.assertEqual(m["total_excluded_count"], 2)
        self.assertEqual({e["run_id"] for e in m["exclusions"]}, {"r3", "r4"})

    def test_published_artifacts_integrity_null_telemetry_and_verbatim_attenuation(self) -> None:
        jsonl_path = DEFAULT_RESULTS_DIR / DEFAULT_JSONL_NAME
        summary_path = DEFAULT_RESULTS_DIR / DEFAULT_SUMMARY_NAME
        report_path = DEFAULT_RESULTS_DIR / DEFAULT_REPORT_NAME
        for path in (jsonl_path, summary_path, report_path):
            self.assertTrue(path.is_file(), f"Missing published Phase 10.5 artifact: {path}")

        records = load_observer_records(jsonl_path)
        self.assertEqual(len(records), len(REPLICATION_TASKS) * 2 * len(VALID_ARMS))
        for rec in records:
            self.assertEqual(rec["evidence_tier"], "mechanism_test")
            self.assertIsNone(rec["actual_input_tokens"])
            self.assertIsNone(rec["actual_output_tokens"])
            self.assertIsNone(rec["actual_total_tokens"])
            self.assertIsNone(rec["actual_cost_usd"])
            self.assertIsNone(rec["token_estimate_error"])
            if rec["arm"] == "arm_a_control":
                self.assertTrue(rec["memory_reads_disabled"])
                self.assertEqual(rec["memory_reads_count"], 0)

        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        self.assertEqual(summary["suite_id"], REPLICATION_SUITE_ID)
        self.assertEqual(summary["seed"], REPLICATION_FIXED_SEED)
        self.assertEqual(summary["ledger_entry_count"], 56)
        self.assertEqual(summary["evidence_tier"], "mechanism_test")
        self.assertTrue(summary["inferential_stats_suppressed"])
        self.assertTrue(summary["starter_manifest_identical_across_arms"])
        self.assertEqual(summary["isolation_audit"]["arm_a_leaks_detected"], 0)
        self.assertEqual(summary["isolation_audit"]["host_crsi_writes_detected"], 0)

        # Verbatim attenuation & zero-lift must stay visible (never hidden or coerced)
        att = summary["verbatim_attenuation_and_zero_lift"]
        self.assertIn("REP-EXC-02", att["arm_c_exception_surfacing_misses"])
        self.assertIn("REP-NOVEL-01", att["novel_out_of_scope_zero_lift_tasks"])
        for arm in VALID_ARMS:
            nov = summary["metrics"]["arms"][arm]["novel_out_of_scope_solve_rate"]
            self.assertEqual(nov["numerator"], 0)
            self.assertEqual(nov["denominator"], 2)

        report_text = report_path.read_text(encoding="utf-8")
        self.assertIn("mechanism_test", report_text)
        self.assertIn("REP-EXC-02", report_text)
        self.assertIn("REP-NOVEL-01", report_text)

    def test_end_to_end_disposable_run_isolated(self) -> None:
        with tempfile.TemporaryDirectory(prefix="crsi_p105_e2e_") as td:
            summary = run_independent_replication(output_dir=Path(td), attempts_per_arm=1)
            self.assertTrue(summary["zero_overlap_audit"]["passed"])
            self.assertTrue(summary["starter_manifest_identical_across_arms"])
            self.assertEqual(summary["isolation_audit"]["arm_a_leaks_detected"], 0)
            self.assertEqual(summary["isolation_audit"]["host_crsi_writes_detected"], 0)


if __name__ == "__main__":
    unittest.main()
