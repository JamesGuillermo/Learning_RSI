"""v0.8.2 Phase 1 deep hardening tests: worktree ownership markers, deep evaluator dependency graph, and immutable HEAD verification."""

from __future__ import annotations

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

from crsi_kit.git_isolation import (
    WORKTREE_OWNER_FILENAME,
    _remove_worktree,
    _write_worktree_owner_marker,
    create_worktree_session,
    evaluate_worktree_session,
)
from crsi_kit.loop_runner import (
    _capture_evaluator_hashes,
    evaluate_and_select,
    snapshot_baseline,
)


class TestV082Hardening(IsolatedCRSITestCase):
    def test_v082_phase1_ownership_marker_deep_eval_deps_and_head_test_verification(self) -> None:
        """v0.8.2 Phase 1: owned-only orphan sweep, package.json/Makefile/AST helper fingerprinting, and --verify-against-head-tests."""
        if not shutil.which("git"):
            self.skipTest("git not installed")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # 1. Worktree ownership marker: unowned wt_user_notes/ is NEVER deleted; CRSI-owned wt_orphan_owned/ IS cleaned
            own_repo = root / "OwnerRepo"
            own_repo.mkdir()
            (own_repo / "a.py").write_text("A = 1\n", encoding="utf-8")
            for gcmd in (
                ["git", "init"],
                ["git", "config", "user.email", "user@example.com"],
                ["git", "config", "user.name", "Test User"],
                ["git", "add", "."],
                ["git", "commit", "-m", "init"],
            ):
                subprocess.run(gcmd, cwd=own_repo, check=True, capture_output=True)

            wt_root = own_repo / ".crsi_worktrees"
            wt_root.mkdir()
            wt_unowned = wt_root / "wt_user_notes"
            wt_unowned.mkdir()
            (wt_unowned / "notes.txt").write_text("KEEP_USER_FOLDER\n", encoding="utf-8")

            wt_owned = wt_root / "wt_owned_orphan"
            wt_owned.mkdir()
            _write_worktree_owner_marker(wt_owned, "wt_owned_orphan", own_repo)
            (wt_owned / "stale.txt").write_text("CLEAN_ME\n", encoding="utf-8")

            wt_active = wt_root / "wt_done_session"
            wt_active.mkdir()
            _write_worktree_owner_marker(wt_active, "wt_done_session", own_repo)

            _remove_worktree(own_repo, wt_active)
            self.assertTrue(wt_unowned.exists(), "Unowned wt_* folder without CRSI ownership marker must never be deleted")
            self.assertEqual((wt_unowned / "notes.txt").read_text(encoding="utf-8"), "KEEP_USER_FOLDER\n")
            self.assertFalse(wt_owned.exists(), "CRSI-owned orphaned wt_* folder must be cleaned up")

            # 2. Deep evaluator dependency discovery: package.json referenced script, Makefile script, and eval_suite imported helper
            dep_proj = root / "DeepDeps"
            (dep_proj / "scripts").mkdir(parents=True)
            (dep_proj / "eval_suite").mkdir(parents=True)
            (dep_proj / "src").mkdir(parents=True)
            (dep_proj / "src" / "app.py").write_text("VAL = 1\n", encoding="utf-8")
            (dep_proj / "scripts" / "run_tests.js").write_text("console.log('ok');\n", encoding="utf-8")
            (dep_proj / "scripts" / "mk_check.sh").write_text("echo ok\n", encoding="utf-8")
            (dep_proj / "scripts" / "eval_helper.py").write_text("def score(): return 1.0\n", encoding="utf-8")
            (dep_proj / "package.json").write_text(
                '{"scripts": {"test": "node scripts/run_tests.js"}}\n',
                encoding="utf-8",
            )
            (dep_proj / "Makefile").write_text("test:\n\tbash scripts/mk_check.sh\n", encoding="utf-8")
            (dep_proj / "eval_suite" / "eval.py").write_text(
                "import json\nfrom scripts.eval_helper import score\nprint(json.dumps({'score': score()}))\n",
                encoding="utf-8",
            )

            npm_hashes = _capture_evaluator_hashes(dep_proj, "npm test")
            self.assertIn("package.json", npm_hashes)
            self.assertIn("scripts/run_tests.js", npm_hashes)

            mk_hashes = _capture_evaluator_hashes(dep_proj, "make test")
            self.assertIn("Makefile", mk_hashes)
            self.assertIn("scripts/mk_check.sh", mk_hashes)

            ev_cmd = f'"{sys.executable}" eval_suite/eval.py'
            ev_hashes = _capture_evaluator_hashes(dep_proj, ev_cmd)
            self.assertIn("eval_suite/eval.py", ev_hashes)
            self.assertIn("scripts/eval_helper.py", ev_hashes)
            self.assertNotIn("src/app.py", ev_hashes)

            # Tampering with imported helper scripts/eval_helper.py is caught and blocked!
            snapshot_baseline(dep_proj, ["src/app.py"], ev_cmd)
            (dep_proj / "scripts" / "eval_helper.py").write_text("def score(): return 0.99\n", encoding="utf-8")
            blocked = evaluate_and_select(
                dep_proj,
                problem_id="HELPER_TAMPER",
                model="<your-model>",
                rationale="Mutate imported eval helper outside eval_suite",
                predicted_outcome="Blocked",
                global_log=False,
            )
            self.assertEqual(blocked["verdict"], "Rejected")
            self.assertIn("scripts/eval_helper.py", blocked["evaluator_tampered"])

            # 3. Immutable HEAD test-harness verification (--verify-against-head-tests)
            head_repo = root / "HeadVerifyRepo"
            (head_repo / "tests").mkdir(parents=True)
            (head_repo / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
            (head_repo / "tests" / "test_calc.py").write_text(
                "import unittest\nfrom calc import add\n\n"
                "class T(unittest.TestCase):\n    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n",
                encoding="utf-8",
            )
            for gcmd in (
                ["git", "init"],
                ["git", "config", "user.email", "user@example.com"],
                ["git", "config", "user.name", "Test User"],
                ["git", "add", "."],
                ["git", "commit", "-m", "init"],
            ):
                subprocess.run(gcmd, cwd=head_repo, check=True, capture_output=True)

            u_cmd = f'"{sys.executable}" -m unittest discover -s tests'
            st = create_worktree_session(head_repo, u_cmd)
            wt_dir = Path(st["worktree_path"])
            self.assertTrue((wt_dir / WORKTREE_OWNER_FILENAME).is_file())

            # Candidate breaks calc.py AND weakens test_calc.py — even with allow_eval_change=True,
            # verify_against_head_tests=True runs immutable HEAD tests and REJECTS the broken code!
            (wt_dir / "calc.py").write_text("def add(a, b):\n    return 0\n", encoding="utf-8")
            (wt_dir / "tests" / "test_calc.py").write_text(
                "import unittest\nclass T(unittest.TestCase):\n    def test_add(self):\n        self.assertTrue(True)\n",
                encoding="utf-8",
            )
            res = evaluate_worktree_session(
                head_repo,
                problem_id="HEAD_VERIFY_REJECT",
                model="<your-model>",
                rationale="Break calc and weaken tests",
                predicted_outcome="Rejected by immutable HEAD tests",
                allow_eval_change=True,
                verify_against_head_tests=True,
                global_log=False,
            )
            self.assertEqual(res["verdict"], "Rejected")
            self.assertTrue(res["reverted"])
            self.assertEqual((head_repo / "calc.py").read_text(encoding="utf-8"), "def add(a, b):\n    return a + b\n")


if __name__ == "__main__":
    unittest.main()
