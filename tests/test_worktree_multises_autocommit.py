"""Tests for Windows longpaths, scoped --auto-commit, and named multi-session worktrees."""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

try:
    from tests._test_isolation import IsolatedCRSITestCase
except ImportError:
    from _test_isolation import IsolatedCRSITestCase

from crsi_kit.git_isolation import (
    _run_git,
    abort_worktree_session,
    create_worktree_session,
    evaluate_worktree_session,
    get_worktree_status,
)
from crsi_kit.loop_cli import _build_cli
from crsi_kit.loop_runner import evaluate_and_select, snapshot_baseline


def _init_git_repo(repo: Path) -> None:
    subprocess.run(["git", "init"], cwd=str(repo), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "user@example.com"], cwd=str(repo), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "CRSI CI"], cwd=str(repo), check=True, capture_output=True)
    (repo / ".gitignore").write_text(".crsi_worktrees/\n.crsi_backups/\n.crsi_events.jsonl\n", encoding="utf-8")
    (repo / "src").mkdir(exist_ok=True)
    (repo / "src" / "a.py").write_text("VAL_A = 1\n", encoding="utf-8")
    (repo / "src" / "b.py").write_text("VAL_B = 1\n", encoding="utf-8")
    (repo / "unrelated.txt").write_text("base\n", encoding="utf-8")
    (repo / "eval_check.py").write_text(
        "import json, pathlib\n"
        "a = pathlib.Path('src/a.py').read_text(encoding='utf-8')\n"
        "b = pathlib.Path('src/b.py').read_text(encoding='utf-8')\n"
        "score = 0.5\n"
        "if 'VAL_A = 2' in a:\n"
        "    score += 0.25\n"
        "if 'VAL_B = 2' in b:\n"
        "    score += 0.25\n"
        "print(json.dumps({'schema': 'crsi.eval.v1', 'score': score, 'passed': True, 'evaluator_type': 'deterministic', 'eval_role': 'dev_signal', 'checks': [{'name': 'ab', 'passed': True, 'detail': 'ok'}], 'blocking_failures': [], 'summary': f'score={score}'}))\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "add", "."], cwd=str(repo), check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=str(repo), check=True, capture_output=True)


class TestWorktreeMultiSessionAndAutoCommit(IsolatedCRSITestCase):
    def test_windows_longpaths_prefix_in_run_git(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_proc = subprocess.CompletedProcess(args=["git"], returncode=0, stdout=b"ok\n", stderr=b"")
            with mock.patch("crsi_kit.git_isolation.shutil.which", return_value="git"):
                with mock.patch("crsi_kit.git_isolation.os.name", "nt"):
                    with mock.patch("crsi_kit.git_isolation.subprocess.run", return_value=fake_proc) as m_run:
                        _run_git(["status", "--short"], root)
                        cmd = m_run.call_args.args[0]
                        self.assertEqual(cmd[:3], ["git", "-c", "core.longpaths=true"])
                        self.assertEqual(cmd[3:], ["status", "--short"])

                with mock.patch("crsi_kit.git_isolation.os.name", "posix"):
                    with mock.patch("crsi_kit.git_isolation.subprocess.run", return_value=fake_proc) as m_run:
                        _run_git(["status", "--short"], root)
                        cmd = m_run.call_args.args[0]
                        self.assertEqual(cmd, ["git", "status", "--short"])

    def test_cli_parses_auto_commit_session_and_owned_paths(self) -> None:
        parser = _build_cli()
        ns_start = parser.parse_args(
            [
                "worktree",
                "start",
                "--session",
                "track-a",
                "--owned-paths",
                "src/a.py",
                "src/sub/",
                "--eval-cmd",
                "python eval_check.py",
            ]
        )
        self.assertEqual(ns_start.session, "track-a")
        self.assertEqual(ns_start.owned_paths, ["src/a.py", "src/sub/"])

        ns_wt_eval = parser.parse_args(
            [
                "worktree",
                "evaluate",
                "--session",
                "track-a",
                "--auto-commit",
                "--problem-id",
                "P1",
                "--model",
                "M",
                "--rationale",
                "R",
                "--predicted",
                "OK",
            ]
        )
        self.assertEqual(ns_wt_eval.session, "track-a")
        self.assertTrue(ns_wt_eval.auto_commit)

        ns_eval = parser.parse_args(
            [
                "evaluate",
                "--auto-commit",
                "--problem-id",
                "P1",
                "--model",
                "M",
                "--rationale",
                "R",
                "--predicted",
                "OK",
            ]
        )
        self.assertTrue(ns_eval.auto_commit)

    def test_parallel_named_worktrees_owned_paths_and_scoped_auto_commit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "Repo"
            repo.mkdir()
            _init_git_repo(repo)
            eval_cmd = f'"{sys.executable}" eval_check.py'

            (repo / "unrelated.txt").write_text("unrelated staged edit\n", encoding="utf-8")
            subprocess.run(["git", "add", "unrelated.txt"], cwd=str(repo), check=True, capture_output=True)

            st_a = create_worktree_session(repo, eval_cmd, session_name="track-a", owned_paths=["src/a.py"])
            st_b = create_worktree_session(repo, eval_cmd, session_name="track-b", owned_paths=["src/b.py"])
            self.assertEqual(st_a["session_name"], "track-a")
            self.assertEqual(st_b["session_name"], "track-b")

            status_a = get_worktree_status(repo, session_name="track-a")
            self.assertTrue(status_a["active"])
            self.assertTrue(status_a["controller_verified"])
            self.assertEqual(status_a["active_sessions"], ["track-a", "track-b"])

            with self.assertRaisesRegex(RuntimeError, "Owned-paths overlap"):
                create_worktree_session(repo, eval_cmd, session_name="track-c", owned_paths=["src/"])

            wt_a = Path(st_a["worktree_path"])
            wt_b = Path(st_b["worktree_path"])
            (wt_a / "src" / "b.py").write_text("VAL_B = 999\n", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "Owned-paths violation"):
                evaluate_worktree_session(
                    repo,
                    problem_id="OOS_TEST",
                    model="TestModel",
                    rationale="Attempt out of scope edit",
                    predicted_outcome="Blocked",
                    session_name="track-a",
                    global_log=False,
                    auto_commit=True,
                )
            (wt_a / "src" / "b.py").write_text("VAL_B = 1\n", encoding="utf-8")
            (wt_a / "src" / "a.py").write_text("VAL_A = 2\n", encoding="utf-8")
            (wt_b / "src" / "b.py").write_text("VAL_B = 2\n", encoding="utf-8")

            res_a = evaluate_worktree_session(
                repo,
                problem_id="TRACK_A",
                model="TestModel",
                rationale="Improve VAL_A to 2",
                predicted_outcome="Score rises to 0.75",
                session_name="track-a",
                global_log=False,
                auto_commit=True,
            )
            self.assertEqual(res_a["verdict"], "Accepted")
            self.assertTrue(res_a["auto_commit"]["committed"])
            self.assertTrue(bool(res_a["commit_sha"]))
            self.assertIn("src/a.py", res_a["auto_commit"]["committed_files"])
            self.assertNotIn("unrelated.txt", res_a["auto_commit"]["committed_files"])

            show_a = subprocess.run(
                ["git", "show", "--name-only", "--pretty=format:", res_a["commit_sha"]],
                cwd=str(repo),
                check=True,
                capture_output=True,
                text=True,
            ).stdout.splitlines()
            self.assertIn("src/a.py", show_a)
            self.assertIn("sim_ledger.json", show_a)
            self.assertNotIn("unrelated.txt", show_a)

            res_b = evaluate_worktree_session(
                repo,
                problem_id="TRACK_B",
                model="TestModel",
                rationale="Improve VAL_B to 2",
                predicted_outcome="Score rises to 0.75",
                session_name="track-b",
                global_log=False,
                auto_commit=True,
            )
            self.assertEqual(res_b["verdict"], "Accepted")
            self.assertTrue(res_b["auto_commit"]["committed"])
            self.assertNotEqual(res_a["commit_sha"], res_b["commit_sha"])

            self.assertEqual((repo / "src" / "a.py").read_text(encoding="utf-8"), "VAL_A = 2\n")
            self.assertEqual((repo / "src" / "b.py").read_text(encoding="utf-8"), "VAL_B = 2\n")
            staged_left = subprocess.run(
                ["git", "diff", "--cached", "--name-only"],
                cwd=str(repo),
                check=True,
                capture_output=True,
                text=True,
            ).stdout.splitlines()
            self.assertEqual(staged_left, ["unrelated.txt"])
            self.assertEqual(get_worktree_status(repo)["active_sessions"], [])

    def test_abort_named_session_leaves_sibling_intact(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "Repo"
            repo.mkdir()
            _init_git_repo(repo)
            eval_cmd = f'"{sys.executable}" eval_check.py'

            create_worktree_session(repo, eval_cmd, session_name="s1", owned_paths=["src/a.py"])
            create_worktree_session(repo, eval_cmd, session_name="s2", owned_paths=["src/b.py"])

            ab = abort_worktree_session(repo, session_name="s1")
            self.assertTrue(ab["aborted"])
            self.assertFalse(get_worktree_status(repo, session_name="s1")["active"])
            self.assertTrue(get_worktree_status(repo, session_name="s2")["active"])

            ab2 = abort_worktree_session(repo, session_name="s2")
            self.assertTrue(ab2["aborted"])
            self.assertEqual(get_worktree_status(repo)["active_sessions"], [])

    def test_snapshot_evaluate_scoped_auto_commit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "Repo"
            repo.mkdir()
            _init_git_repo(repo)
            eval_cmd = f'"{sys.executable}" eval_check.py'

            (repo / "unrelated.txt").write_text("keep staged\n", encoding="utf-8")
            subprocess.run(["git", "add", "unrelated.txt"], cwd=str(repo), check=True, capture_output=True)

            snapshot_baseline(repo, ["src/a.py"], eval_cmd)
            (repo / "src" / "a.py").write_text("VAL_A = 2\n", encoding="utf-8")
            res = evaluate_and_select(
                repo,
                problem_id="SNAP_COMMIT",
                model="TestModel",
                rationale="Improve VAL_A in snapshot mode",
                predicted_outcome="Score rises and commits only target + ledger",
                global_log=False,
                auto_commit=True,
            )
            self.assertEqual(res["verdict"], "Accepted")
            self.assertTrue(res["auto_commit"]["committed"])
            show = subprocess.run(
                ["git", "show", "--name-only", "--pretty=format:", res["commit_sha"]],
                cwd=str(repo),
                check=True,
                capture_output=True,
                text=True,
            ).stdout.splitlines()
            self.assertIn("src/a.py", show)
            self.assertIn("sim_ledger.json", show)
            self.assertNotIn("unrelated.txt", show)


if __name__ == "__main__":
    unittest.main()
