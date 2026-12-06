"""Automated verification for `examples/cognitive_transfer_bench` (`transfer_engineering_12` + `gist_recall_6`)."""

from __future__ import annotations

import ast
import json
from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
BENCH_DIR = REPO_ROOT / "examples" / "cognitive_transfer_bench"
if str(BENCH_DIR) not in sys.path:
    sys.path.insert(0, str(BENCH_DIR))

from prepare_bench import fork_conditions, init_source_workspace, verify_isolation  # noqa: E402
from record_bench import NOT_COLLECTED, load_bench_runs, record_bench_run, render_results_markdown  # noqa: E402
from run_oracle import evaluate_workspace  # noqa: E402
from tasks_spec import TASKS  # noqa: E402


class TestCognitiveTransferBenchmark(unittest.TestCase):
    def test_starter_bugs_fail_cleanly_and_gold_solutions_pass_12_of_12(self) -> None:
        self.assertEqual(len(TASKS), 12)
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            # 1. Starter bugs must fail all 12 tasks with clear, non-empty diagnostics
            for t in TASKS:
                dst = ws / t.rel_path
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_text(t.starter_code, encoding="utf-8")

            starter_res = evaluate_workspace(ws, pool="all")
            self.assertEqual(starter_res["total"], 12)
            self.assertEqual(starter_res["passed"], 0, f"Unexpected starter pass: {starter_res['tasks']}")
            for fail in starter_res["failures"]:
                self.assertTrue(len(fail["detail"]) >= 12, f"Diagnostic too vague for {fail['check']}")

            # 2. Gold solutions must pass 12/12 (including 4/4 positive transfer + 2/2 exceptions)
            for t in TASKS:
                dst = ws / t.rel_path
                dst.write_text(t.gold_code, encoding="utf-8")

            gold_res = evaluate_workspace(ws, pool="all")
            self.assertEqual(gold_res["passed"], 12, gold_res["failures"])
            self.assertEqual(gold_res["score"], 1.0)
            self.assertEqual(gold_res["positive_transfer_passed"], 4)
            self.assertEqual(gold_res["exception_passed"], 2)

    def test_zero_filename_or_public_function_overlap_between_source_and_heldout(self) -> None:
        src_files: set[str] = set()
        held_files: set[str] = set()
        src_funcs: set[str] = set()
        held_funcs: set[str] = set()

        for t in TASKS:
            fname = Path(t.rel_path).name
            tree = ast.parse(t.starter_code)
            pubs = {
                node.name
                for node in tree.body
                if isinstance(node, ast.FunctionDef) and not node.name.startswith("_")
            }
            if t.pool == "source":
                src_files.add(fname)
                src_funcs |= pubs
            else:
                held_files.add(fname)
                held_funcs |= pubs

        self.assertEqual(src_files & held_files, set(), "Source and Held-Out must not share filenames")
        self.assertEqual(src_funcs & held_funcs, set(), "Source and Held-Out must not share public function names")

    def test_prepare_bench_and_verify_isolation_pass_100_percent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bench_root = Path(tmp) / "bench_run"
            init_res = init_source_workspace(bench_root)
            self.assertEqual(len(init_res["source_tasks"]), 6)
            self.assertEqual(init_res["git_commits"], 1)

            fork_res = fork_conditions(bench_root, conditions=("A", "B"))
            self.assertEqual(fork_res["conditions"], ["A", "B"])
            self.assertTrue(len(fork_res["code_manifest_sha256"]) == 64)

            iso = verify_isolation(bench_root)
            self.assertTrue(iso["passed"], iso["checks"])
            self.assertEqual(iso["passed_count"], iso["total_count"])

    def test_gist_recall_6_fixture_schema_and_compression_invariant(self) -> None:
        fixture = json.loads((BENCH_DIR / "gist_recall_6.json").read_text(encoding="utf-8"))
        self.assertEqual(fixture["suite_name"], "gist_recall_6")
        cases = fixture["cases"]
        self.assertEqual(len(cases), 6)
        seen_ids: set[str] = set()
        for case in cases:
            gist = case["compressed_gist"]
            self.assertNotIn(gist["gist_id"], seen_ids)
            seen_ids.add(gist["gist_id"])
            # Generalized gist MUST be strictly compressed (<= 400 chars and shorter than raw excerpt)
            self.assertLessEqual(len(gist["summary"]), 400)
            self.assertLess(len(gist["summary"]), len(case["raw_chat_excerpt"]))
            self.assertGreaterEqual(len(gist["concept_tags"]), 3)
            self.assertTrue(case["later_query"].strip())
            self.assertIn(gist["gist_id"], case["expected_gist_ids"])

    def test_record_bench_enforces_nullable_telemetry_and_separates_human_vs_pilot(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "bench_runs.jsonl"
            out_md = Path(tmp) / "RESULTS.md"

            # Reject silent 0 for unexposed total_tokens or estimated_cost_usd
            with self.assertRaises(ValueError):
                record_bench_run(
                    log,
                    condition="A",
                    record_kind="pilot_subagent",
                    trial_id="BAD-0",
                    model="TestModel",
                    tasks_solved=2,
                    tasks_total=6,
                    positive_transfer_solved=1,
                    positive_transfer_total=4,
                    exception_solved=1,
                    exception_total=2,
                    attempts_total=6,
                    total_tokens=0,
                )

            with self.assertRaises(ValueError):
                record_bench_run(
                    log,
                    condition="A",
                    record_kind="pilot_subagent",
                    trial_id="BAD-COST",
                    model="TestModel",
                    tasks_solved=2,
                    tasks_total=6,
                    positive_transfer_solved=1,
                    positive_transfer_total=4,
                    exception_solved=1,
                    exception_total=2,
                    attempts_total=6,
                    estimated_cost_usd=0.0,
                )

            rec = record_bench_run(
                log,
                condition="B",
                record_kind="pilot_subagent",
                trial_id="PILOT-TEST-1",
                model="TestModel",
                tasks_solved=4,
                tasks_total=6,
                positive_transfer_solved=3,
                positive_transfer_total=4,
                exception_solved=1,
                exception_total=2,
                attempts_total=8,
                over_applied_rule_errors=1,
                context_tokens_injected=420,
                eval_duration_seconds=1.25,
                total_tokens=None,
                estimated_cost_usd=None,
                diagnostics=["Missed EXC-02 due to full-file os.replace over-application"],
            )
            self.assertIsNone(rec["total_tokens"])
            self.assertIsNone(rec["estimated_cost_usd"])
            self.assertEqual(len(load_bench_runs(log)), 1)

            render_results_markdown(log, out_md)
            md = out_md.read_text(encoding="utf-8")
            self.assertIn(NOT_COLLECTED, md)
            self.assertIn("PILOT-TEST-1", md)
            self.assertIn("Pending — no runs recorded in this category yet", md)


if __name__ == "__main__":
    unittest.main()
