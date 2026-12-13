"""Focused stdlib unittest suite for Plan 7 Phase 7.4 context benchmark."""

from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from crsi_kit import context_benchmark
from tests.fixtures import plan7_dependency_fixtures as p7_fixtures


class TestPlan7ContextBenchmark(unittest.TestCase):
    """Verify deterministic recall/efficiency benchmark, FN audit, and telemetry honesty."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="crsi_p7_bench_test_")
        self._tmp_root = Path(self._tmp.name)
        self._env_patch = mock.patch.dict(
            os.environ,
            {
                "CRSI_HOME": str(self._tmp_root / "crsi_home"),
                "CRSI_CONTROLLER_DIR": str(self._tmp_root / "crsi_controller"),
            },
            clear=False,
        )
        self._env_patch.start()

    def tearDown(self) -> None:
        self._env_patch.stop()
        self._tmp.cleanup()

    def test_end_to_end_plan7_fixture_benchmark_and_false_negatives_first(self) -> None:
        report = context_benchmark.run_plan7_fixture_benchmark(top_k=10, show_all=False, max_depth=2)

        self.assertEqual(report["schema"], context_benchmark.SCHEMA_ID)
        self.assertEqual(report["evidence_tier"], "mechanism_test")

        honesty = report["telemetry_honesty"]
        self.assertIsNone(honesty["actual_tokens"])
        self.assertIsNone(honesty["actual_cost_usd"])
        self.assertIsNone(honesty["live_task_success_rate"])
        self.assertTrue(honesty["is_estimated_only"])

        fn_audit = report["false_negatives_audit"]
        self.assertEqual(fn_audit["static_case_false_negatives"], 0)
        self.assertEqual(fn_audit["dynamic_case_false_negatives"], 1)
        self.assertEqual(fn_audit["total_false_negatives"], 1)
        self.assertTrue(fn_audit["all_false_negatives_warned"])
        self.assertEqual(len(fn_audit["items"]), 1)
        fn_item = fn_audit["items"][0]
        self.assertEqual(fn_item["case_id"], "P7-C04")
        self.assertEqual(fn_item["rel_path"], "pipeline/plugins/normalize.py")
        self.assertEqual(fn_item["role"], "dynamic_dependency")
        self.assertTrue(fn_item["is_dynamic_dependency"])
        self.assertTrue(fn_item["dynamic_risk_flagged"])
        self.assertIn("importlib.import_module", fn_item["dynamic_risk_mechanisms"])

        overall = report["summary"]["overall"]
        static_s = report["summary"]["static_cases"]
        dyn_s = report["summary"]["dynamic_risk_cases"]

        self.assertEqual(static_s["case_count"], 4)
        self.assertEqual(static_s["ranked"]["necessary_recalled"], 18)
        self.assertEqual(static_s["ranked"]["necessary_total"], 18)
        self.assertEqual(static_s["ranked"]["micro_recall"], 1.0)
        self.assertEqual(static_s["zero_fn_cases"], 4)

        self.assertEqual(dyn_s["case_count"], 2)
        self.assertEqual(dyn_s["ranked"]["necessary_recalled"], 9)
        self.assertEqual(dyn_s["ranked"]["necessary_total"], 10)
        self.assertAlmostEqual(dyn_s["ranked"]["micro_recall"], 0.9, places=6)
        self.assertEqual(dyn_s["zero_fn_cases"], 1)

        self.assertEqual(overall["case_count"], 6)
        self.assertEqual(overall["ranked"]["necessary_recalled"], 27)
        self.assertEqual(overall["ranked"]["necessary_total"], 28)
        self.assertEqual(overall["full_tree"]["necessary_recalled"], 28)
        self.assertEqual(overall["full_tree"]["necessary_total"], 28)
        self.assertEqual(overall["ranked"]["quarantined_leak_count"], 0)
        self.assertIsNone(overall["ranked"]["actual_tokens"])
        self.assertIsNone(overall["full_tree"]["actual_tokens"])
        self.assertIsNone(overall["live_task_success_rate"])

        dyn_det = overall["dynamic_risk_detection"]
        self.assertEqual(dyn_det["true_dynamic_cases"], 2)
        self.assertEqual(dyn_det["flagged_true_dynamic_cases"], 2)
        self.assertEqual(dyn_det["warning_recall"], 1.0)
        self.assertEqual(dyn_det["static_cases"], 4)
        self.assertEqual(dyn_det["false_positive_flags"], 0)
        self.assertEqual(dyn_det["false_positive_rate"], 0.0)

        cmp_ft = overall["comparison_vs_full_tree"]
        self.assertGreater(cmp_ft["bytes_saved"], 0)
        self.assertGreater(cmp_ft["estimated_tokens_saved"], 0)
        self.assertLess(overall["ranked"]["distractor_rate"], overall["full_tree"]["distractor_rate"])
        self.assertLess(overall["ranked"]["non_necessary_rate"], overall["full_tree"]["non_necessary_rate"])

    def test_determinism_and_truncation_sensitivity(self) -> None:
        run_a = context_benchmark.run_plan7_fixture_benchmark(top_k=10, show_all=False)
        run_b = context_benchmark.run_plan7_fixture_benchmark(top_k=10, show_all=False)
        self.assertEqual(json.dumps(run_a, sort_keys=True), json.dumps(run_b, sort_keys=True))

        all_run = context_benchmark.run_plan7_fixture_benchmark(show_all=True)
        self.assertEqual(all_run["config"]["top_k"], None)
        self.assertTrue(all_run["config"]["show_all"])
        self.assertEqual(all_run["false_negatives_audit"]["total_false_negatives"], 1)

        tight_run = context_benchmark.run_plan7_fixture_benchmark(top_k=2, show_all=False)
        self.assertGreater(tight_run["false_negatives_audit"]["total_false_negatives"], 1)

    def test_markdown_rendering_orders_false_negatives_first_and_has_no_host_paths(self) -> None:
        report = context_benchmark.run_plan7_fixture_benchmark(top_k=10, show_all=False)
        all_report = context_benchmark.run_plan7_fixture_benchmark(show_all=True)
        md = context_benchmark.render_benchmark_markdown(report, all_mode_report=all_report)

        fn_idx = md.index("## 1. False Negatives Audit (Inspected First)")
        agg_idx = md.index("## 2. Aggregate Summary")
        case_idx = md.index("## 3. Per-Case Breakdown")
        trunc_idx = md.index("## 4. Truncation Sensitivity")
        self.assertTrue(fn_idx < agg_idx < case_idx < trunc_idx)
        self.assertIn("`mechanism_test`", md)
        self.assertIn("`actual_tokens=null`", md)
        self.assertIn("`live_task_success_rate=null`", md)
        self.assertIn("`pipeline/plugins/normalize.py`", md)
        self.assertNotIn(str(self._tmp_root), md)

    def test_cli_json_and_write_markdown(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = context_benchmark.main(["--json"])
        self.assertEqual(rc, 0)
        parsed = json.loads(buf.getvalue())
        self.assertEqual(parsed["schema"], context_benchmark.SCHEMA_ID)
        self.assertEqual(len(parsed["cases"]), 6)

        out_md = self._tmp_root / "bench_report.md"
        rc_md = context_benchmark.main(["--write-markdown", str(out_md)])
        self.assertEqual(rc_md, 0)
        self.assertTrue(out_md.is_file())
        self.assertIn("## 1. False Negatives Audit (Inspected First)", out_md.read_text(encoding="utf-8"))

    def test_missing_repo_root_raises_key_error(self) -> None:
        manifest = p7_fixtures.load_dependency_manifest()
        with self.assertRaises(KeyError):
            context_benchmark.run_context_benchmark(manifest, {})


if __name__ == "__main__":
    unittest.main()
