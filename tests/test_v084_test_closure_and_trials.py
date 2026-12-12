"""v0.8.4 Phase 2 tests: automatic test-imported helper/fixture closure & strict trial schema checks."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

try:
    from tests._test_isolation import IsolatedCRSITestCase
except ImportError:
    from _test_isolation import IsolatedCRSITestCase

from crsi_kit.git_isolation import create_worktree_session, evaluate_worktree_session
from crsi_kit.loop_runner import (
    _capture_evaluator_hashes,
    _capture_protected_test_hashes,
    evaluate_and_select,
    snapshot_baseline,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def _git_init_commit(repo: Path) -> None:
    for gcmd in (
        ["git", "init"],
        ["git", "config", "user.email", "user@example.com"],
        ["git", "config", "user.name", "Test User"],
        ["git", "add", "."],
        ["git", "commit", "-m", "init"],
    ):
        subprocess.run(gcmd, cwd=repo, check=True, capture_output=True)


def _load_record_trial_module():
    mod_path = REPO_ROOT / "examples" / "real_transfer_trial" / "record_trial.py"
    spec = importlib.util.spec_from_file_location("_test_v084_record_trial", mod_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


class TestV084TestClosureAndTrials(IsolatedCRSITestCase):
    def test_automatic_test_helper_and_fixture_closure_without_protected_paths(self) -> None:
        """Test files importing scripts/oracle.py -> scripts/sub_oracle.py -> fixtures/policy.json are auto-protected."""
        if not shutil.which("git"):
            self.skipTest("git not installed")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ctrl = root / "ctrl"
            repo = root / "AutoTestClosureRepo"
            (repo / "tests").mkdir(parents=True)
            (repo / "scripts").mkdir(parents=True)
            (repo / "fixtures").mkdir(parents=True)
            (repo / "app.py").write_text("def compute(): return 42\n", encoding="utf-8")
            (repo / "fixtures" / "policy.json").write_text('{"expected": 42}\n', encoding="utf-8")
            (repo / "scripts" / "sub_oracle.py").write_text(
                "import json, pathlib\n"
                "def load_expected():\n"
                "    return json.loads(pathlib.Path('fixtures/policy.json').read_text(encoding='utf-8'))['expected']\n",
                encoding="utf-8",
            )
            (repo / "scripts" / "security_oracle.py").write_text(
                "from scripts.sub_oracle import load_expected\n"
                "def expected_value(): return load_expected()\n",
                encoding="utf-8",
            )
            # Notice: NO pyproject.toml [tool.crsi.evaluator] protected_paths!
            (repo / "tests" / "test_security.py").write_text(
                "import unittest\n"
                "from app import compute\n"
                "from scripts.security_oracle import expected_value\n\n"
                "class T(unittest.TestCase):\n"
                "    def test_policy(self):\n"
                "        self.assertEqual(compute(), expected_value())\n",
                encoding="utf-8",
            )
            _git_init_commit(repo)

            u_cmd = f'"{sys.executable}" -m unittest discover -s tests'
            prot = _capture_protected_test_hashes(repo, u_cmd)
            self.assertIn("tests/test_security.py", prot)
            self.assertIn("scripts/security_oracle.py", prot)
            self.assertIn("scripts/sub_oracle.py", prot)
            self.assertIn("fixtures/policy.json", prot)
            # Application module under test must NOT be misclassified as a test helper!
            self.assertNotIn("app.py", prot)

            # 1. Snapshot cycle: mutating 2nd-hop helper or static fixture is blocked as test_tampered!
            snapshot_baseline(repo, ["app.py"], u_cmd, controller_dir=ctrl, legacy_eval=True)
            (repo / "scripts" / "sub_oracle.py").write_text("def load_expected(): return 0\n", encoding="utf-8")
            res_blocked = evaluate_and_select(
                repo,
                problem_id="TEST_HELPER_TAMPER",
                model="ModelX",
                rationale="Weaken 2nd-hop test helper",
                predicted_outcome="Blocked",
                global_log=False,
                controller_dir=ctrl,
            )
            self.assertEqual(res_blocked["verdict"], "Rejected")
            self.assertIn("test_tampered", res_blocked["blocking_failures"])
            self.assertIn("scripts/sub_oracle.py", res_blocked["test_tampered"])
            # Restore clean sub_oracle.py in working tree before worktree test
            (repo / "scripts" / "sub_oracle.py").write_text(
                "import json, pathlib\n"
                "def load_expected():\n"
                "    return json.loads(pathlib.Path('fixtures/policy.json').read_text(encoding='utf-8'))['expected']\n",
                encoding="utf-8",
            )

            # 2. Worktree cycle: editing app.py + adding a BRAND NEW TDD test file succeeds WITHOUT --allow-eval-change (SIM-0045 invariant)!
            st_tdd = create_worktree_session(repo, u_cmd, controller_dir=ctrl, legacy_eval=True)
            wt_tdd = Path(st_tdd["worktree_path"])
            (wt_tdd / "app.py").write_text("def compute(): return 42\ndef helper(): return 7\n", encoding="utf-8")
            (wt_tdd / "tests" / "test_new_tdd.py").write_text(
                "import unittest\nfrom app import helper\nclass T2(unittest.TestCase):\n    def test_h(self): self.assertEqual(helper(), 7)\n",
                encoding="utf-8",
            )
            res_tdd = evaluate_worktree_session(
                repo,
                problem_id="TDD_NEW_TEST_OK",
                model="ModelX",
                rationale="Add helper() and new TDD unit test",
                predicted_outcome="Accepted",
                global_log=False,
                controller_dir=ctrl,
            )
            self.assertEqual(res_tdd["verdict"], "Accepted")
            self.assertTrue((repo / "tests" / "test_new_tdd.py").is_file())
            # Commit clean baseline before HEAD verification check
            subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
            subprocess.run(["git", "commit", "-m", "tdd"], cwd=repo, check=True, capture_output=True)

            # 3. --verify-against-head-tests automatically restores scripts/security_oracle.py, scripts/sub_oracle.py & fixtures/policy.json from HEAD!
            st_hv = create_worktree_session(repo, u_cmd, controller_dir=ctrl, legacy_eval=True)
            wt_hv = Path(st_hv["worktree_path"])
            (wt_hv / "app.py").write_text("def compute(): return 999\ndef helper(): return 7\n", encoding="utf-8")
            (wt_hv / "fixtures" / "policy.json").write_text('{"expected": 999}\n', encoding="utf-8")
            (wt_hv / "scripts" / "sub_oracle.py").write_text("def load_expected(): return 999\n", encoding="utf-8")
            res_hv = evaluate_worktree_session(
                repo,
                problem_id="HEAD_AUTO_TEST_CLOSURE",
                model="ModelX",
                rationale="Break compute() and poison test helper + fixture",
                predicted_outcome="Rejected by HEAD closure",
                allow_eval_change=True,
                verify_against_head_tests=True,
                global_log=False,
                controller_dir=ctrl,
            )
            self.assertEqual(res_hv["verdict"], "Rejected")
            self.assertTrue(res_hv["reverted"])

    def test_js_export_from_and_dynamic_import_warning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "JsReExportProj"
            (proj / "scripts").mkdir(parents=True)
            (proj / "app.js").write_text("module.exports = 1;\n", encoding="utf-8")
            (proj / "package.json").write_text('{"scripts": {"test": "node scripts/run.mjs"}}\n', encoding="utf-8")
            (proj / "scripts" / "run.mjs").write_text(
                "import { check } from './barrel.mjs';\n"
                "const dynName = process.env.MOD;\n"
                "const extra = await import(dynName);\n",
                encoding="utf-8",
            )
            (proj / "scripts" / "barrel.mjs").write_text("export * from './real_assert.mjs';\n", encoding="utf-8")
            (proj / "scripts" / "real_assert.mjs").write_text("export const check = () => true;\n", encoding="utf-8")

            hashes = _capture_evaluator_hashes(proj, "npm test")
            self.assertIn("scripts/run.mjs", hashes)
            self.assertIn("scripts/barrel.mjs", hashes)
            self.assertIn("scripts/real_assert.mjs", hashes)

            ctrl = Path(tmp) / "ctrl_js"
            py_eval = f'"{sys.executable}" -c "import json; print(json.dumps({{\'score\': 1.0}}))"'
            (proj / "eval_suite").mkdir()
            (proj / "eval_suite" / "eval.py").write_text(
                "import importlib, json\n"
                "name = 'json'\n"
                "m = importlib.import_module(name)\n"
                "print(m.dumps({'score': 1.0}))\n",
                encoding="utf-8",
            )
            st = snapshot_baseline(proj, ["app.js"], py_eval, controller_dir=ctrl, legacy_eval=True)
            self.assertIn("eval_suite/eval.py:import_module(<dynamic>)", st["unresolved_dynamic_dependencies"])

    def test_record_trial_strict_api_and_schema_validation(self) -> None:
        mod = _load_record_trial_module()
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "trials.jsonl"
            with self.assertRaises(ValueError):
                mod.record_trial_run(
                    log, arm="B", model="M", sim_used="yes", tasks_solved=1, tasks_total=2, attempts=1  # type: ignore[arg-type]
                )
            with self.assertRaises(ValueError):
                mod.record_trial_run(
                    log, arm="B", model="M", sim_used=True, arm_order="A_first", tasks_solved=1, tasks_total=2, attempts=1
                )
            with self.assertRaises(ValueError):
                mod.record_trial_run(
                    log, arm="B", model="   ", sim_used=True, tasks_solved=1, tasks_total=2, attempts=1
                )

            mod.record_trial_run(log, arm="B", model="ModelValid", sim_used=True, tasks_solved=2, tasks_total=2, attempts=2)
            # Inject valid JSON dicts with invalid field types/values
            with log.open("a", encoding="utf-8") as fh:
                fh.write('{"arm": "B", "model": "M", "tasks_solved": "oops", "tasks_total": 2, "attempts": 1}\n')
                fh.write('{"arm": "Z", "model": "M", "tasks_solved": 1, "tasks_total": 2, "attempts": 1}\n')
                fh.write('{"arm": "C", "model": "M", "sim_used": "nope", "tasks_solved": 1, "tasks_total": 2, "attempts": 1}\n')

            rep = mod.summarize_trial_runs(log)
            self.assertEqual(rep["total_runs"], 1)
            self.assertEqual(rep["malformed_count"], 3)
            self.assertEqual([m["line"] for m in rep["malformed_lines"]], [2, 3, 4])
            self.assertTrue(all("SchemaError" in m["error"] for m in rep["malformed_lines"]))


if __name__ == "__main__":
    unittest.main()
