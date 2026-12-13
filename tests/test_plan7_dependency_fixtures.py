"""Focused unit tests for Plan 7 Phase 7.1 labeled dependency benchmark fixtures."""

from __future__ import annotations

import ast
import copy
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from typing import Any

from crsi_kit.arch_graph import build_arch_graph

_TESTS_DIR = Path(__file__).resolve().parent
if str(_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIR))
from _test_isolation import IsolatedCRSITestCase  # noqa: E402


def _load_fixture_module() -> Any:
    mod_path = _TESTS_DIR / "fixtures" / "plan7_dependency_fixtures.py"
    spec = importlib.util.spec_from_file_location("plan7_dependency_fixtures", mod_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestPlan7DependencyFixtures(IsolatedCRSITestCase):
    """Verify fixture determinism, ground-truth label schema, AST/runtime validity, and isolation."""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.fx = _load_fixture_module()
        cls.manifest = cls.fx.load_dependency_manifest()

    def test_manifest_schema_and_ground_truth_invariants(self) -> None:
        errors = self.fx.validate_dependency_manifest(self.manifest)
        self.assertEqual(errors, [], f"Unexpected manifest errors: {errors}")

        repos_by_id = {r["repo_id"]: set(r["files"]) for r in self.manifest["repos"]}
        self.assertEqual(len(repos_by_id), 4)
        self.assertEqual(len(self.manifest["cases"]), 6)

        saw_distractors = False
        saw_quarantined = False
        saw_dynamic = False
        for case in self.manifest["cases"]:
            repo_files = repos_by_id[case["repo_id"]]
            partition = (
                set(case["necessary_files"])
                | set(case["optional_context_files"])
                | set(case["distractor_files"])
                | set(case["excluded_quarantined_files"])
            )
            self.assertEqual(
                partition,
                repo_files,
                f"Case {case['case_id']} does not partition every file in {case['repo_id']}",
            )
            self.assertIsNone(case["measured_recall"])
            self.assertIsNone(case["measured_irrelevant_rate"])
            if case["distractor_files"]:
                saw_distractors = True
            if case["excluded_quarantined_files"]:
                saw_quarantined = True
            if case["has_dynamic_risk"]:
                saw_dynamic = True

        self.assertTrue(saw_distractors)
        self.assertTrue(saw_quarantined)
        self.assertTrue(saw_dynamic)

    def test_manifest_validator_rejects_corrupted_labels(self) -> None:
        bad_overlap = copy.deepcopy(self.manifest)
        first_nec = bad_overlap["cases"][0]["necessary_files"][0]
        bad_overlap["cases"][0]["distractor_files"].append(first_nec)
        errs_overlap = self.fx.validate_dependency_manifest(bad_overlap)
        self.assertTrue(any("overlap" in e for e in errs_overlap), errs_overlap)

        bad_null = copy.deepcopy(self.manifest)
        bad_null["cases"][0]["measured_recall"] = 0.0
        errs_null = self.fx.validate_dependency_manifest(bad_null)
        self.assertTrue(any("must remain null" in e for e in errs_null), errs_null)

        bad_dyn = copy.deepcopy(self.manifest)
        dyn_case = next(c for c in bad_dyn["cases"] if c["has_dynamic_risk"])
        dyn_case["dynamic_risk_mechanisms"] = []
        errs_dyn = self.fx.validate_dependency_manifest(bad_dyn)
        self.assertTrue(any("dynamic_risk_mechanisms" in e for e in errs_dyn), errs_dyn)

    def test_fixture_materialization_is_byte_deterministic(self) -> None:
        expected_shas = {r["repo_id"]: r["expected_tree_sha256"] for r in self.manifest["repos"]}
        with tempfile.TemporaryDirectory() as td1, tempfile.TemporaryDirectory() as td2:
            run1 = self.fx.materialize_all_fixture_repos(td1)
            run2 = self.fx.materialize_all_fixture_repos(td2)
            self.assertEqual(sorted(run1.keys()), sorted(expected_shas.keys()))
            for repo_id, expected_sha in expected_shas.items():
                sha1 = self.fx.compute_repo_tree_sha256(run1[repo_id])
                sha2 = self.fx.compute_repo_tree_sha256(run2[repo_id])
                self.assertEqual(sha1, sha2, f"Non-deterministic materialization for {repo_id}")
                self.assertEqual(sha1, expected_sha, f"Manifest SHA mismatch for {repo_id}")

        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(KeyError):
                self.fx.materialize_fixture_repo("repo_unknown_999", td)

    def test_ast_parseability_cycle_detection_and_untraced_dynamic_deps(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repos = self.fx.materialize_all_fixture_repos(td)
            for repo_id, repo_dir in repos.items():
                for py_file in sorted(repo_dir.rglob("*.py")):
                    src = py_file.read_text(encoding="utf-8")
                    ast.parse(src, filename=str(py_file))

            # Verify dynamic_dependency files are genuinely NOT statically imported by non-test modules.
            for case in self.manifest["cases"]:
                if not case["has_dynamic_risk"]:
                    continue
                repo_dir = repos[case["repo_id"]]
                imported_tokens: set[str] = set()
                for py_file in sorted(repo_dir.rglob("*.py")):
                    rel = py_file.relative_to(repo_dir).as_posix()
                    if rel.startswith("tests/"):
                        continue
                    tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=rel)
                    for node in ast.walk(tree):
                        if isinstance(node, ast.Import):
                            for alias in node.names:
                                imported_tokens.add(alias.name)
                        elif isinstance(node, ast.ImportFrom):
                            mod = node.module or ""
                            if mod:
                                imported_tokens.add(mod)
                            for alias in node.names:
                                imported_tokens.add(f"{mod}.{alias.name}" if mod else alias.name)
                for dyn_rel in case["dynamic_dependency_files"]:
                    dyn_mod = dyn_rel[:-3].replace("/", ".")
                    dyn_leaf = dyn_mod.rsplit(".", 1)[-1]
                    self.assertFalse(
                        any(tok == dyn_mod or tok.endswith(f".{dyn_leaf}") for tok in imported_tokens),
                        f"{dyn_rel} in {case['case_id']} was statically imported ({imported_tokens})",
                    )

            # Verify arch_graph detects the static circular pair in repo_04 and excludes quarantined dirs.
            graph = build_arch_graph(repos["repo_04_dynamic_hooks_and_cycle"], package_dir="taskhub")
            self.assertIn(["taskhub.core", "taskhub.state"], graph["circular_pairs"])
            node_rel_paths = {n["rel_path"] for n in graph["nodes"]}
            self.assertFalse(any("workflows/" in p or "non_coder_pack/" in p for p in node_rel_paths))

    def test_materialized_fixture_repos_pass_their_own_unit_tests(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repos = self.fx.materialize_all_fixture_repos(td)
            for repo_id, repo_dir in repos.items():
                env = os.environ.copy()
                env["PYTHONPATH"] = str(repo_dir)
                env["CRSI_HOME"] = str(self.isolated_home)
                env["CRSI_CONTROLLER_DIR"] = str(self.isolated_controller_dir)
                proc = subprocess.run(
                    [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
                    cwd=str(repo_dir),
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=30,
                    check=False,
                )
                self.assertEqual(
                    proc.returncode,
                    0,
                    f"Fixture repo {repo_id} self-tests failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
                )

    def test_strict_crsi_home_and_controller_isolation(self) -> None:
        self.assertEqual(os.environ.get("CRSI_HOME"), str(self.isolated_home))
        self.assertEqual(os.environ.get("CRSI_CONTROLLER_DIR"), str(self.isolated_controller_dir))
        with tempfile.TemporaryDirectory() as td:
            self.fx.materialize_all_fixture_repos(td)
            self.assertEqual(self.fx.validate_dependency_manifest(self.manifest), [])
        self.assertEqual(list(self.isolated_home.iterdir()), [])
        self.assertEqual(list(self.isolated_controller_dir.iterdir()), [])
