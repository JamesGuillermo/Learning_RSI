"""Plan 12.1 tests: global always_on trigger frontmatter & strict sparse retrieval filtering."""

from __future__ import annotations

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from crsi_kit.init_project import bootstrap_project
from crsi_kit.setup_wizard import RULE_CONTENT, SKILL_CONTENT, install_antigravity_global
from crsi_kit.sim_store import append_entry, init_ledger
from crsi_kit.sparse_filter import (
    DEFAULT_MAX_QUERY_REJECTIONS,
    filter_episodes_sparse,
    filter_open_rejections,
    filter_rejected_by_problem,
    tokenize_query,
)
from crsi_kit.status import build_status, render_markdown


class TestPlan12SparseAndTrigger(unittest.TestCase):
    """Verify Plan 12.1 always_on trigger frontmatter and strict query-scoped sparse filtering."""

    def test_global_rule_has_always_on_frontmatter_and_no_full_scan_wording(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp)
            with patch.dict(os.environ, {"CRSI_HOME": str(fake_home)}, clear=False):
                installed = install_antigravity_global(home_dir=fake_home)
                rule_path = Path(installed["rule"])
                self.assertEqual(rule_path.name, "crsi-sim-protocol.md")
                rule_text = rule_path.read_text(encoding="utf-8")

            self.assertTrue(rule_text.startswith("---\n"), "Global rule must start with YAML frontmatter")
            self.assertIn("trigger: always_on", rule_text)
            self.assertNotIn("Inspect `sim_ledger.json`", rule_text)
            self.assertNotIn("Inspect sim_ledger.json", rule_text)
            self.assertNotIn("inspect `sim_ledger.json`", SKILL_CONTENT)
            self.assertIn("crsi_orient", rule_text)
            self.assertIn("crsi_retrieve", rule_text)
            self.assertIn("crsi-status --query", rule_text)
            self.assertIn("trigger: always_on", RULE_CONTENT)

    def test_bootstrap_project_rule_uses_always_on_and_sparse_retrieval(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "demo_proj"
            fake_home = Path(tmp) / "home"
            fake_home.mkdir()
            with patch.dict(os.environ, {"CRSI_HOME": str(fake_home)}, clear=False):
                created = bootstrap_project(root, project_name="DemoProj", home_dir=fake_home)
                local_rule = Path(created["rule"]).read_text(encoding="utf-8")
                agents_md = Path(created["agents_md"]).read_text(encoding="utf-8")

            self.assertTrue(local_rule.startswith("---\n"))
            self.assertIn("trigger: always_on", local_rule)
            for content in (local_rule, agents_md):
                self.assertNotIn("Read `sim_ledger.json`", content)
                self.assertNotIn("Inspect `sim_ledger.json`", content)
                self.assertIn("crsi_orient", content)
                self.assertIn("crsi_retrieve", content)
                self.assertIn("crsi-status --query", content)

    def test_sparse_filter_unit_strict_matching_and_cap(self) -> None:
        rejected = {
            f"UNRELATED_BUG_{i}": {
                "resolved_later": False,
                "attempts": [
                    {"id": f"SIM-000{i}", "rationale": f"Tweak billing widget {i}", "observed": "failed", "resolved": False}
                ],
            }
            for i in range(1, 7)
        }
        for i in range(1, 6):
            rejected[f"OAUTH_TOKEN_BUG_{i}"] = {
                "resolved_later": False,
                "attempts": [
                    {
                        "id": f"SIM-010{i}",
                        "rationale": f"OAuth refresh token cache rotation attempt {i}",
                        "observed": "token_storage_guard rejected",
                        "resolved": False,
                    }
                ],
            }

        # With query: strictly matched, capped at DEFAULT_MAX_QUERY_REJECTIONS (3), zero unrelated
        filtered = filter_rejected_by_problem(rejected, "oauth refresh token")
        self.assertEqual(len(filtered), DEFAULT_MAX_QUERY_REJECTIONS)
        for pid in filtered:
            self.assertTrue(pid.startswith("OAUTH_TOKEN_BUG_"))
            self.assertFalse(pid.startswith("UNRELATED_BUG_"))

        open_ids = filter_open_rejections(rejected, "oauth refresh token")
        self.assertEqual(len(open_ids), 3)
        self.assertTrue(all(pid.startswith("OAUTH_TOKEN_BUG_") for pid in open_ids))

        # Non-matching query returns empty (zero unrelated dumps)
        self.assertEqual(filter_rejected_by_problem(rejected, "quantum flux capacitor"), {})
        self.assertEqual(filter_open_rejections(rejected, "quantum flux capacitor"), [])
        self.assertEqual(filter_rejected_by_problem(rejected, "!!! ???"), {})

        # Empty query preserves full backward compatibility
        self.assertEqual(len(filter_open_rejections(rejected, None)), len(rejected))
        self.assertIn("oauth", tokenize_query("oauth_token_refresh"))

    def test_filter_episodes_sparse_enforces_top_k_and_relevance(self) -> None:
        episodes = [
            {"id": "SIM-1", "problem_id": "OAUTH_FAIL", "rationale": "refresh token", "relevance": 1.2},
            {"id": "SIM-2", "problem_id": "UNRELATED", "rationale": "css padding", "relevance": 0.0},
            {"id": "SIM-3", "problem_id": "TOKEN_CACHE", "rationale": "token expiry", "relevance": 0.8},
        ]
        kept = filter_episodes_sparse(episodes, "oauth token", max_items=2)
        self.assertEqual([e["id"] for e in kept], ["SIM-1", "SIM-3"])
        self.assertEqual(filter_episodes_sparse(episodes, "!!!", max_items=2), [])

    def test_status_query_never_dumps_unrelated_open_rejections(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "proj"
            fake_home = Path(tmp) / "home"
            root.mkdir()
            fake_home.mkdir()
            with patch.dict(os.environ, {"CRSI_HOME": str(fake_home)}, clear=False):
                ledger = init_ledger(root, project_name="SparseProj", stacks=["python"])
                base = {
                    "context": "Plan 12.1 sparse filter unit test",
                    "target": "crsi_kit/app.py",
                    "predicted_outcome": "pass",
                    "observed_outcome": "failed unit tests",
                    "baseline_score": 1.0,
                    "candidate_score": 0.5,
                    "model": "test-model",
                    "verdict": "Rejected",
                }
                unrelated_ids = [
                    "ALPHA_BILLING_INVOICE",
                    "BETA_CSS_LAYOUT_SHIFT",
                    "GAMMA_DOCKER_BUILD_FAIL",
                    "DELTA_EMAIL_TEMPLATE",
                    "EPSILON_FONT_LOADER",
                ]
                for pid in unrelated_ids:
                    append_entry(ledger, {**base, "problem_id": pid, "rationale": f"Unrelated work on {pid}"})

                append_entry(
                    ledger,
                    {
                        **base,
                        "problem_id": "SPARSE_FILTER_CACHE_BUG",
                        "rationale": "Sparse filter dropped matching token in status query",
                        "observed_outcome": "sparse_filter assertion failed",
                    },
                )

                # 1. With matching --query: ONLY the matching open rejection appears, zero unrelated
                st_match = build_status(root, home_dir=fake_home, probe=False, recent=0, query="sparse filter token")
                md_match = render_markdown(st_match)
                self.assertIn("SPARSE_FILTER_CACHE_BUG", md_match)
                self.assertEqual(list(st_match["ledger"]["rejected_by_problem"].keys()), ["SPARSE_FILTER_CACHE_BUG"])
                for pid in unrelated_ids:
                    self.assertNotIn(pid, md_match)
                    self.assertFalse(any(pid in action for action in st_match["next_actions"]))

                # 2. With non-matching --query: ZERO unrelated open rejections dumped
                st_none = build_status(root, home_dir=fake_home, probe=False, recent=0, query="graphql schema federation")
                md_none = render_markdown(st_none)
                self.assertEqual(st_none["ledger"]["rejected_by_problem"], {})
                for pid in (*unrelated_ids, "SPARSE_FILTER_CACHE_BUG"):
                    self.assertNotIn(pid, md_none)
                    self.assertFalse(any(pid in action for action in st_none["next_actions"]))
                self.assertNotIn("## Rejected Approaches", md_none)

                # 3. Without --query: backward-compatible full open rejections remain visible
                st_all = build_status(root, home_dir=fake_home, probe=False)
                self.assertEqual(len(st_all["ledger"]["rejected_by_problem"]), 6)


if __name__ == "__main__":
    unittest.main()
