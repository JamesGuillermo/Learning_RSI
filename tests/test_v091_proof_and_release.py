"""Automated Phase 4.4 empirical proof, tamper-detection & exception-matching tests (`v0.9.1`)."""

from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
BENCH_DIR = REPO_ROOT / "examples" / "cognitive_transfer_bench"
if str(BENCH_DIR) not in sys.path:
    sys.path.insert(0, str(BENCH_DIR))

from crsi_kit.rule_store import match_rule_exceptions  # noqa: E402
from eval_condition_c_vs_b import _populate_authentic_source_episodes, run_benchmark as run_cond_c_vs_b  # noqa: E402
from eval_gist_recall import run_benchmark as run_gist_bench  # noqa: E402
from prepare_bench import fork_conditions, init_source_workspace, verify_isolation  # noqa: E402


class TestV091ProofAndRelease(unittest.TestCase):
    def test_gist_vs_raw_verbatim_benchmark_clean_and_stressed(self) -> None:
        report = run_gist_bench()
        self.assertEqual(report["schema_version"], "2")
        # Compressed gists must beat raw verbatim on both clean_6 and stressed_66
        self.assertGreater(report["clean_6"]["recall_at_3"], report["clean_6_verbatim"]["recall_at_3"])
        self.assertGreater(report["clean_6"]["mrr"], report["clean_6_verbatim"]["mrr"])
        self.assertGreater(report["stressed_66"]["recall_at_3"], report["stressed_66_verbatim"]["recall_at_3"])
        self.assertGreater(report["stressed_66"]["mrr"], report["stressed_66_verbatim"]["mrr"])
        # SQLite Schema v3 unified index maintains parity with recall_gists
        self.assertEqual(report["clean_6_unified_sqlite"]["recall_at_3"], report["clean_6"]["recall_at_3"])
        self.assertEqual(report["stressed_66_unified_sqlite"]["recall_at_3"], report["stressed_66"]["recall_at_3"])
        self.assertLess(report["stressed_66_unified_sqlite"]["p95_latency_ms"], 50.0)

    def test_distractor_hardened_condition_c_beats_condition_b_without_leakage(self) -> None:
        report = run_cond_c_vs_b(distractor_episodes=20)
        self.assertTrue(report["isolation_passed"])
        self.assertEqual(report["src_entries_in_recent_5"], 0)
        self.assertEqual(report["anti_goodhart_leaked_tokens"], [])

        for suite_key in ("paraphrased_v087_queries", "task_spec_queries"):
            suite = report[suite_key]
            b = suite["condition_b"]
            c = suite["condition_c"]
            self.assertGreater(c["recall_at_3"], b["recall_at_3"], f"{suite_key}: Condition C should beat B on R@3")
            self.assertGreater(c["mrr"], b["mrr"], f"{suite_key}: Condition C should beat B on MRR")
            self.assertEqual(b["exception_surfaced_count"], 0)
            self.assertEqual(c["exception_surfaced_count"], 2)
            self.assertEqual(c["false_positive_exception_count"], 0)
            self.assertLess(c["p95_latency_ms"], 50.0)

    def test_verify_isolation_fails_closed_if_rules_leak_into_condition_b(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp) / "tamper_bench"
            init_source_workspace(root)
            _populate_authentic_source_episodes(root / "source_ws")
            fork_conditions(root, conditions=("A", "B", "C"), distractor_episodes=5, seed_rules=True)
            iso_ok = verify_isolation(root)
            self.assertTrue(iso_ok["passed"], iso_ok["checks"])

            # Inject a leaked crsi_rules.jsonl into Condition B and verify fail-closed detection
            leaked = root / "cond_b_flat_sim" / "crsi_rules.jsonl"
            leaked.write_text('{"rule_id":"RULE-LEAK"}\n', encoding="utf-8")
            iso_bad = verify_isolation(root)
            self.assertFalse(iso_bad["passed"])
            failed_names = {c["check"] for c in iso_bad["checks"] if not c["passed"]}
            self.assertIn("cond_B_no_rules_journal", failed_names)

    def test_match_rule_exceptions_handles_prescriptive_sentences_without_false_positives(self) -> None:
        rule = {
            "when": "Persisting serialized file contents crash-safely on disk",
            "action_do": "Write sibling temp file and atomically swap via os.replace",
            "action_avoid": "Opening destination directly in truncate mode",
            "exceptions": [
                "For high-throughput append-only streaming JSONL logs, validate and serialize one complete "
                "newline-terminated line in memory and append in O(1) append mode instead of rewriting the whole file."
            ],
        }
        # Terse query describing the carve-out triggers the prescriptive exception
        hit = match_rule_exceptions(rule, "audit stream append-only jsonl logger no rewrite")
        self.assertEqual(len(hit), 1)
        # Normal rule-body task must NOT trigger the exception
        self.assertEqual(
            match_rule_exceptions(rule, "commit binary cache blob serializer failure swap contention"),
            [],
        )
        self.assertEqual(
            match_rule_exceptions(rule, "save json config file atomically with os.replace on windows"),
            [],
        )

    def test_exact_rule_and_gist_id_lookup_and_status_exception_hint(self) -> None:
        from crsi_kit.gist_store import add_gist
        from crsi_kit.memory_index import search_unified_memories
        from crsi_kit.rule_store import approve_rule, propose_rule
        from crsi_kit.sim_store import append_entry, init_ledger
        from crsi_kit.status import build_status, render_markdown

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)
            proj = root / "IdLookupProj"
            home = root / "home"
            proj.mkdir()
            home.mkdir()
            lp = init_ledger(proj, project_name="IdLookupProj", stacks=["python"])
            e1 = append_entry(
                lp,
                {
                    "problem_id": "CONFINE",
                    "model": "Test",
                    "context": "test",
                    "target": "paths.py",
                    "rationale": "Confine paths cleanly",
                    "predicted_outcome": "Pass",
                    "observed_outcome": "Pass",
                    "verdict": "Accepted",
                },
            )
            r1 = propose_rule(
                proj,
                when="Resolving confined paths",
                action_do="Check Path.is_relative_to",
                because="Prevents traversal",
                source_refs=[e1["id"]],
                exceptions=["Explicitly whitelisted external read-only mounts"],
                concept_tags=["path_confinement"],
            )
            approve_rule(proj, r1["rule_id"], home_dir=home)
            g1 = add_gist(
                kind="mental_model",
                summary="Keep memory layers cleanly separated.",
                concept_tags=["epistemic_separation"],
                home_dir=home,
            )

            # Both SQLite FTS5 and Python BM25 must resolve exact RULE-0001 and GIST-0001 queries
            for use_fts5 in (True, False):
                res_r = search_unified_memories(proj, r1["rule_id"], include_global=True, home_dir=home, use_fts5=use_fts5)
                self.assertTrue(res_r["rules"] and res_r["rules"][0]["rule_id"] == r1["rule_id"])
                res_g = search_unified_memories(proj, g1["gist_id"], include_global=True, home_dir=home, use_fts5=use_fts5)
                self.assertTrue(res_g["gists"] and res_g["gists"][0]["gist_id"] == g1["gist_id"])

            # Status briefing hints about untriggered exceptions so users inspect before applying
            st = build_status(proj, home_dir=home, probe=False, query="confined paths")
            md = render_markdown(st, context_budget=800)
            self.assertIn(f"crsi-sim rule show {r1['rule_id']}", md)


if __name__ == "__main__":
    unittest.main()
