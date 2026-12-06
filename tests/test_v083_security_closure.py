"""v0.8.3 Phase 1 adversarial security closure tests (P1-A active ownership, P1-B recursive evaluator closure & fail-closed HEAD verify)."""

from __future__ import annotations

import json
import os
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
    WORKTREE_STATE_FILENAME,
    _is_link_or_junction,
    abort_worktree_session,
    create_worktree_session,
    evaluate_worktree_session,
)
from crsi_kit.loop_runner import (
    _capture_evaluator_hashes,
    evaluate_and_select,
    snapshot_baseline,
)


def _git_init_commit(repo: Path) -> None:
    for gcmd in (
        ["git", "init"],
        ["git", "config", "user.email", "user@example.com"],
        ["git", "config", "user.name", "Test User"],
        ["git", "add", "."],
        ["git", "commit", "-m", "init"],
    ):
        subprocess.run(gcmd, cwd=repo, check=True, capture_output=True)


class TestV083SecurityClosure(IsolatedCRSITestCase):
    def test_v083_phase1_active_ownership_recursive_deps_and_fail_closed_head_verify(self) -> None:
        """v0.8.3 Phase 1: tampered state pointing to unowned dir, N-hop recursive Python/JS/shell deps, protected_paths, and fail-closed HEAD verification."""
        if not shutil.which("git"):
            self.skipTest("git not installed")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # 1. P1-A: Corrupted/tampered .crsi_worktree_state.json pointing to unowned wt_user_notes/ MUST refuse deletion!
            own_repo = root / "ActiveOwnerRepo"
            own_repo.mkdir()
            (own_repo / "a.py").write_text("A = 1\n", encoding="utf-8")
            _git_init_commit(own_repo)

            wt_root = own_repo / ".crsi_worktrees"
            wt_root.mkdir()
            user_notes = wt_root / "wt_my_personal_notes"
            user_notes.mkdir()
            notes_file = user_notes / "important.txt"
            notes_file.write_text("KEEP_FOREVER\n", encoding="utf-8")

            (own_repo / WORKTREE_STATE_FILENAME).write_text(
                json.dumps(
                    {
                        "session_id": "wt_fake_session",
                        "worktree_path": str(user_notes),
                        "eval_cmd": "python -c pass",
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                abort_worktree_session(own_repo)
            self.assertTrue(user_notes.exists(), "Active cleanup must NEVER delete an unowned directory inside .crsi_worktrees")
            self.assertEqual(notes_file.read_text(encoding="utf-8"), "KEEP_FOREVER\n")

            # Also check Windows junction / symlink helper works cleanly across Python 3.11+
            ext_target = root / "JunctionTarget"
            ext_target.mkdir()
            junc_link = root / "test_link_check"
            link_ok = False
            try:
                os.symlink(ext_target, junc_link, target_is_directory=True)
                link_ok = True
            except OSError:
                if os.name == "nt":
                    mk = subprocess.run(["cmd", "/c", "mklink", "/J", str(junc_link), str(ext_target)], capture_output=True)
                    link_ok = mk.returncode == 0
            if link_ok:
                self.assertTrue(_is_link_or_junction(junc_link))
                try:
                    junc_link.unlink()
                except OSError:
                    os.rmdir(junc_link)

            # 2. P1-B (Part 1): Recursive multi-hop Python, JS, shell dependencies + circular import safety + [tool.crsi.evaluator] protected_paths
            rec_proj = root / "RecursiveDeps"
            (rec_proj / "eval_suite").mkdir(parents=True)
            (rec_proj / "scripts").mkdir(parents=True)
            (rec_proj / "fixtures").mkdir(parents=True)
            (rec_proj / "src").mkdir(parents=True)
            (rec_proj / "src" / "app.py").write_text("X = 1\n", encoding="utf-8")
            (rec_proj / "fixtures" / "gold.json").write_text('{"expected": 42}\n', encoding="utf-8")
            (rec_proj / "pyproject.toml").write_text(
                '[tool.crsi.evaluator]\nprotected_paths = ["fixtures/"]\n',
                encoding="utf-8",
            )
            # 2-hop Python chain WITH circular back-reference (eval.py -> helper_a.py -> helper_b.py -> helper_a.py)
            (rec_proj / "scripts" / "helper_a.py").write_text(
                "from scripts.helper_b import real_score\ndef get_score(): return real_score()\n",
                encoding="utf-8",
            )
            (rec_proj / "scripts" / "helper_b.py").write_text(
                "import scripts.helper_a\ndef real_score(): return 1.0\n",
                encoding="utf-8",
            )
            (rec_proj / "eval_suite" / "eval.py").write_text(
                "import json\nfrom scripts.helper_a import get_score\nprint(json.dumps({'score': get_score()}))\n",
                encoding="utf-8",
            )
            # 2-hop JS chain (package.json -> scripts/run.js -> scripts/assert_helper.js)
            (rec_proj / "package.json").write_text('{"scripts": {"test": "node scripts/run.js"}}\n', encoding="utf-8")
            (rec_proj / "scripts" / "run.js").write_text("const h = require('./assert_helper');\n", encoding="utf-8")
            (rec_proj / "scripts" / "assert_helper.js").write_text("module.exports = { ok: true };\n", encoding="utf-8")
            # 2-hop shell chain (Makefile -> scripts/check.sh -> scripts/sub_check.sh)
            (rec_proj / "Makefile").write_text("test:\n\tbash scripts/check.sh\n", encoding="utf-8")
            (rec_proj / "scripts" / "check.sh").write_text("bash scripts/sub_check.sh\n", encoding="utf-8")
            (rec_proj / "scripts" / "sub_check.sh").write_text("echo ok\n", encoding="utf-8")

            py_cmd = f'"{sys.executable}" eval_suite/eval.py'
            py_hashes = _capture_evaluator_hashes(rec_proj, py_cmd)
            self.assertIn("scripts/helper_a.py", py_hashes)
            self.assertIn("scripts/helper_b.py", py_hashes)
            self.assertIn("fixtures/gold.json", py_hashes)
            self.assertNotIn("src/app.py", py_hashes)

            js_hashes = _capture_evaluator_hashes(rec_proj, "npm test")
            self.assertIn("scripts/run.js", js_hashes)
            self.assertIn("scripts/assert_helper.js", js_hashes)

            sh_hashes = _capture_evaluator_hashes(rec_proj, "make test")
            self.assertIn("scripts/check.sh", sh_hashes)
            self.assertIn("scripts/sub_check.sh", sh_hashes)

            # Mutating 2nd-hop helper_b.py OR declared fixture gold.json is blocked!
            snapshot_baseline(rec_proj, ["src/app.py"], py_cmd)
            (rec_proj / "scripts" / "helper_b.py").write_text("def real_score(): return 0.99\n", encoding="utf-8")
            (rec_proj / "fixtures" / "gold.json").write_text('{"expected": 0}\n', encoding="utf-8")
            blocked = evaluate_and_select(
                rec_proj,
                problem_id="TRANSITIVE_TAMPER",
                model="<your-model>",
                rationale="Mutate 2nd-hop helper and protected fixture",
                predicted_outcome="Blocked",
                global_log=False,
            )
            self.assertEqual(blocked["verdict"], "Rejected")
            self.assertIn("scripts/helper_b.py", blocked["evaluator_tampered"])
            self.assertIn("fixtures/gold.json", blocked["evaluator_tampered"])

            # 3. P1-B (Part 2): --verify-against-head-tests overlays root conftest.py + external helper from HEAD, and fails closed if missing
            hv_repo = root / "HeadClosureRepo"
            (hv_repo / "tests").mkdir(parents=True)
            (hv_repo / "scripts").mkdir(parents=True)
            (hv_repo / "calc.py").write_text("def val(): return 10\n", encoding="utf-8")
            (hv_repo / "conftest.py").write_text("EXPECTED = 10\n", encoding="utf-8")
            (hv_repo / "scripts" / "oracle.py").write_text("def expected(): return 10\n", encoding="utf-8")
            (hv_repo / "tests" / "test_calc.py").write_text(
                "import unittest\nimport conftest\nfrom calc import val\nfrom scripts.oracle import expected\n\n"
                "class T(unittest.TestCase):\n"
                "    def test_val(self):\n"
                "        self.assertEqual(val(), conftest.EXPECTED)\n"
                "        self.assertEqual(val(), expected())\n",
                encoding="utf-8",
            )
            (hv_repo / "pyproject.toml").write_text(
                '[tool.crsi.evaluator]\nprotected_paths = ["scripts/oracle.py"]\n',
                encoding="utf-8",
            )
            _git_init_commit(hv_repo)

            u_cmd = f'"{sys.executable}" -m unittest discover -s tests'
            st = create_worktree_session(hv_repo, u_cmd)
            wt_dir = Path(st["worktree_path"])
            # Candidate breaks calc.py AND mutates BOTH root conftest.py AND scripts/oracle.py to fake passing!
            (wt_dir / "calc.py").write_text("def val(): return 999\n", encoding="utf-8")
            (wt_dir / "conftest.py").write_text("EXPECTED = 999\n", encoding="utf-8")
            (wt_dir / "scripts" / "oracle.py").write_text("def expected(): return 999\n", encoding="utf-8")

            res = evaluate_worktree_session(
                hv_repo,
                problem_id="HEAD_CLOSURE_REJECT",
                model="<your-model>",
                rationale="Break calc and tamper with root conftest + external oracle",
                predicted_outcome="Rejected by immutable HEAD closure",
                allow_eval_change=True,
                verify_against_head_tests=True,
                global_log=False,
            )
            self.assertEqual(res["verdict"], "Rejected")
            self.assertTrue(res["reverted"])
            self.assertEqual((hv_repo / "calc.py").read_text(encoding="utf-8"), "def val(): return 10\n")

            # Fail-closed check: repo with NO eval_suite/tests/configs in HEAD MUST raise RuntimeError
            empty_repo = root / "NoHeadTestsRepo"
            empty_repo.mkdir()
            (empty_repo / "app.py").write_text("Z = 1\n", encoding="utf-8")
            _git_init_commit(empty_repo)
            inline_cmd = f'"{sys.executable}" -c "import json; print(json.dumps({{\'score\': 1.0}}))"'
            st_empty = create_worktree_session(empty_repo, inline_cmd)
            (Path(st_empty["worktree_path"]) / "app.py").write_text("Z = 2\n", encoding="utf-8")
            with self.assertRaises(RuntimeError):
                evaluate_worktree_session(
                    empty_repo,
                    problem_id="FAIL_CLOSED_HEAD",
                    model="<your-model>",
                    rationale="Verify fail-closed when HEAD has no trusted test files",
                    predicted_outcome="Raises RuntimeError",
                    verify_against_head_tests=True,
                    global_log=False,
                )
            abort_worktree_session(empty_repo)


if __name__ == "__main__":
    unittest.main()
