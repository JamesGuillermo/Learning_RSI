"""Focused unit tests for Plan 7 Phase 7.2 deterministic read-only context ranker."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from crsi_kit.repository_context import (
    ESTIMATION_METHOD,
    SCHEMA_ID,
    SCHEMA_VERSION,
    is_excluded_rel,
    rank_repository_context,
)
from tests.fixtures.plan7_dependency_fixtures import (
    compute_repo_tree_sha256,
    load_dependency_manifest,
    materialize_all_fixture_repos,
)


class TestPlan7RepositoryContext(unittest.TestCase):
    """Exercise crsi_kit.repository_context against Phase 7.1 labeled fixtures."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_root = Path(self._tmp.name)
        self.crsi_home = self.tmp_root / "isolated_crsi_home"
        self.controller_dir = self.tmp_root / "isolated_controller"
        self.crsi_home.mkdir(parents=True, exist_ok=True)
        self.controller_dir.mkdir(parents=True, exist_ok=True)
        self._env_patch = mock.patch.dict(
            os.environ,
            {
                "CRSI_HOME": str(self.crsi_home),
                "CRSI_CONTROLLER_DIR": str(self.controller_dir),
            },
            clear=False,
        )
        self._env_patch.start()
        self.manifest = load_dependency_manifest()
        self.repos = materialize_all_fixture_repos(self.tmp_root / "fixtures")
        self.cases_by_id = {c["case_id"]: c for c in self.manifest["cases"]}

    def tearDown(self) -> None:
        self._env_patch.stop()
        self._tmp.cleanup()

    def _run_case(self, case_id: str, **kwargs: object) -> dict:
        case = self.cases_by_id[case_id]
        return rank_repository_context(
            self.repos[case["repo_id"]],
            query=case["query"],
            target_files=case["target_files"],
            target_symbols=case["target_symbols"],
            **kwargs,
        )

    def test_deterministic_ordering_schema_and_estimated_budget(self) -> None:
        for case_id in sorted(self.cases_by_id.keys()):
            first = self._run_case(case_id)
            second = self._run_case(case_id)
            self.assertEqual(
                json.dumps(first, sort_keys=True),
                json.dumps(second, sort_keys=True),
                f"Non-deterministic output on {case_id}",
            )
            self.assertEqual(first["schema"], SCHEMA_ID)
            self.assertEqual(first["schema_version"], SCHEMA_VERSION)
            self.assertIsNone(first["budget"]["actual_tokens"])
            self.assertEqual(first["budget"]["estimation_method"], ESTIMATION_METHOD)
            self.assertGreater(first["budget"]["estimated_bytes"], 0)
            self.assertGreater(first["budget"]["estimated_tokens"], 0)
            self.assertTrue(first["ranked_files"])
            for row in first["ranked_files"]:
                self.assertGreater(row["score"], 0)
                self.assertTrue(row["reasons"])
                self.assertEqual(
                    row["score"],
                    sum(r["weight"] for r in row["reasons"]),
                )

    def test_quarantined_and_vendor_directories_excluded(self) -> None:
        self.assertTrue(is_excluded_rel("vendor/third_party_stub.py"))
        self.assertTrue(is_excluded_rel("experiments/latent_bridge/quarantined_stub.py"))
        self.assertTrue(is_excluded_rel("node_modules/fake_dep/index.js"))
        self.assertTrue(is_excluded_rel("non_coder_pack/guide.md"))
        self.assertTrue(is_excluded_rel("workflows/sync.py"))
        self.assertFalse(is_excluded_rel("billing_app/invoice.py"))

        for case_id, case in self.cases_by_id.items():
            res = self._run_case(case_id)
            ranked_paths = {r["rel_path"] for r in res["ranked_files"]}
            for qpath in case["excluded_quarantined_files"]:
                self.assertNotIn(qpath, ranked_paths, f"{case_id} leaked excluded file {qpath}")
            if case["excluded_quarantined_files"]:
                self.assertGreater(res["scan_summary"]["excluded_dir_count"], 0)

    def test_static_layered_imports_callers_configs_and_tests(self) -> None:
        # P7-C01: direct target + static imports + dep config + direct test
        res_c01 = self._run_case("P7-C01")
        scores_c01 = {r["rel_path"]: r["score"] for r in res_c01["ranked_files"]}
        c01 = self.cases_by_id["P7-C01"]
        for req in c01["necessary_files"]:
            self.assertIn(req, scores_c01, f"P7-C01 missing necessary file {req}")
        min_nec_c01 = min(scores_c01[f] for f in c01["necessary_files"])
        for dist in c01["distractor_files"]:
            self.assertLess(scores_c01.get(dist, 0), min_nec_c01, f"P7-C01 distractor {dist} ranked too high")

        # P7-C02: upstream static callers (invoice.py, cli.py) + direct test, no caller-import leak
        res_c02 = self._run_case("P7-C02")
        scores_c02 = {r["rel_path"]: r["score"] for r in res_c02["ranked_files"]}
        c02 = self.cases_by_id["P7-C02"]
        for req in c02["necessary_files"]:
            self.assertIn(req, scores_c02, f"P7-C02 missing necessary file {req}")
        min_nec_c02 = min(scores_c02[f] for f in c02["necessary_files"])
        for dist in c02["distractor_files"]:
            self.assertLess(scores_c02.get(dist, 0), min_nec_c02, f"P7-C02 distractor {dist} ranked too high")

        # P7-C03: relative imports (.clock, .rules), TOML+JSON configs, resist old_rules_backup.py
        res_c03 = self._run_case("P7-C03")
        scores_c03 = {r["rel_path"]: r["score"] for r in res_c03["ranked_files"]}
        c03 = self.cases_by_id["P7-C03"]
        for req in c03["necessary_files"]:
            self.assertIn(req, scores_c03, f"P7-C03 missing necessary file {req}")
        min_nec_c03 = min(scores_c03[f] for f in c03["necessary_files"])
        for dist in c03["distractor_files"]:
            self.assertLess(scores_c03.get(dist, 0), min_nec_c03, f"P7-C03 distractor {dist} ranked too high")

    def test_cycle_safe_traversal_and_scc_reporting(self) -> None:
        res = self._run_case("P7-C05")
        ranked_paths = [r["rel_path"] for r in res["ranked_files"]]
        for req in self.cases_by_id["P7-C05"]["necessary_files"]:
            self.assertIn(req, ranked_paths)
        self.assertIn(["taskhub.core", "taskhub.state"], res["circular_groups"])
        self.assertFalse(res["dynamic_risk"])
        self.assertEqual(res["dynamic_risk_signals"], [])

    def test_dynamic_risk_detection_across_all_cases(self) -> None:
        for case_id, case in self.cases_by_id.items():
            res = self._run_case(case_id)
            self.assertEqual(
                res["dynamic_risk"],
                case["has_dynamic_risk"],
                f"Unexpected dynamic_risk flag on {case_id}",
            )

        res_c04 = self._run_case("P7-C04")
        self.assertIn("importlib.import_module", res_c04["dynamic_risk_mechanisms"])
        self.assertIn("getattr", res_c04["dynamic_risk_mechanisms"])
        self.assertTrue(any(s["rel_path"] == "pipeline/registry.py" for s in res_c04["dynamic_risk_signals"]))

        res_c06 = self._run_case("P7-C06")
        for mech in ("pkgutil.iter_modules", "importlib.import_module", "getattr"):
            self.assertIn(mech, res_c06["dynamic_risk_mechanisms"])
        self.assertTrue(any(s["rel_path"] == "taskhub/hooks.py" for s in res_c06["dynamic_risk_signals"]))

    def test_bounded_traversal_top_k_and_read_only_invariance(self) -> None:
        repo_dir = self.repos["repo_01_static_layered"]
        before_sha = compute_repo_tree_sha256(repo_dir)

        res_bounded = rank_repository_context(
            repo_dir,
            target_files=["billing_app/invoice.py"],
            max_files=3,
        )
        self.assertTrue(res_bounded["scan_summary"]["truncated"])
        self.assertEqual(res_bounded["scan_summary"]["scanned_file_count"], 3)

        res_top2 = self._run_case("P7-C01", top_k=2)
        self.assertEqual(len(res_top2["ranked_files"]), 2)
        self.assertGreater(res_top2["all_ranked_count"], 2)
        self.assertEqual(res_top2["budget"]["selected_file_count"], 2)

        after_sha = compute_repo_tree_sha256(repo_dir)
        self.assertEqual(before_sha, after_sha)

    def test_symbol_only_ranking_and_dunder_import_detection(self) -> None:
        mini = self.tmp_root / "mini_dunder"
        mini.mkdir(parents=True, exist_ok=True)
        (mini / "loader.py").write_text(
            'def load_mod(name: str):\n    return __import__(name)\n',
            encoding="utf-8",
        )
        res = rank_repository_context(mini, target_symbols=["load_mod"])
        self.assertEqual([r["rel_path"] for r in res["ranked_files"]], ["loader.py"])
        self.assertTrue(res["dynamic_risk"])
        self.assertIn("__import__", res["dynamic_risk_mechanisms"])


if __name__ == "__main__":
    unittest.main()
