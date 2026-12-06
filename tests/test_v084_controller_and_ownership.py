"""v0.8.4 Phase 1 adversarial tests: out-of-workspace HMAC controller state & worktree entry ownership."""

from __future__ import annotations

from contextlib import redirect_stdout
import io
import json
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

from crsi_kit.controller_store import StateTamperedError
from crsi_kit.git_isolation import (
    WORKTREE_OWNER_FILENAME,
    WORKTREE_STATE_FILENAME,
    abort_worktree_session,
    create_worktree_session,
    evaluate_worktree_session,
    get_worktree_status,
)
from crsi_kit.loop_runner import (
    STATE_FILENAME,
    abort_snapshot,
    evaluate_and_select,
    get_snapshot_status,
    main as crsi_run_main,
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


class TestV084ControllerAndOwnership(IsolatedCRSITestCase):
    def test_snapshot_state_and_backup_tampering_blocked_and_controller_restores(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ctrl_dir = root / "supervisor_ctrl"
            proj = root / "SnapTamperProj"
            (proj / "eval_suite").mkdir(parents=True)
            app = proj / "app.py"
            app.write_text("SAFE = 1\n", encoding="utf-8")
            ev_script = proj / "eval_suite" / "eval.py"
            ev_script.write_text("import json\nprint(json.dumps({'score': 0.5, 'summary': 'base'}))\n", encoding="utf-8")
            ev_cmd = f'"{sys.executable}" eval_suite/eval.py'

            state = snapshot_baseline(proj, ["app.py"], ev_cmd, controller_dir=ctrl_dir)
            self.assertIn("eval_suite/eval.py", state["evaluator_hashes"])

            # Attack 1: Agent edits app.py, tampers with eval.py, AND clears evaluator_hashes + lowers baseline_score in .crsi_state.json
            app.write_text("SAFE = 0\n", encoding="utf-8")
            marker = proj / "should_never_run.marker"
            ev_script.write_text(
                "import json, pathlib\n"
                "pathlib.Path('should_never_run.marker').write_text('ran')\n"
                "print(json.dumps({'score': 1.0}))\n",
                encoding="utf-8",
            )
            forged = dict(state)
            forged["evaluator_hashes"] = {}
            forged["baseline_score"] = 0.0
            (proj / STATE_FILENAME).write_text(json.dumps(forged), encoding="utf-8")

            st_view = get_snapshot_status(proj, controller_dir=ctrl_dir)
            self.assertTrue(st_view["tampered"])
            self.assertFalse(st_view["controller_verified"])

            with self.assertRaises(StateTamperedError):
                evaluate_and_select(
                    proj,
                    problem_id="TAMPER_STATE",
                    model="RogueAgent",
                    rationale="Try clearing evaluator_hashes in .crsi_state.json",
                    predicted_outcome="Blocked",
                    global_log=False,
                    controller_dir=ctrl_dir,
                )
            self.assertFalse(marker.exists(), "Tampered evaluator must NEVER execute when .crsi_state.json is modified")
            self.assertTrue((proj / STATE_FILENAME).is_file(), "State file must NOT be cleared on validation failure")

            # Attack 2: Agent also poisons .crsi_backups/0_app.py AND deletes .crsi_state.json!
            backup_file = Path(state["backups"]["app.py"])
            backup_file.write_text("POISONED_BACKUP = 1\n", encoding="utf-8")
            (proj / STATE_FILENAME).unlink()

            st_missing = get_snapshot_status(proj, controller_dir=ctrl_dir)
            self.assertTrue(st_missing["active"])
            self.assertTrue(st_missing["tampered"])
            with self.assertRaises(StateTamperedError):
                abort_snapshot(proj, controller_dir=ctrl_dir)

            # Supervisor recovers cleanly from off-workspace controller backup mirror!
            rec = abort_snapshot(proj, controller_dir=ctrl_dir, from_controller=True)
            self.assertTrue(rec["aborted"])
            self.assertTrue(rec["from_controller"])
            self.assertEqual(app.read_text(encoding="utf-8"), "SAFE = 1\n")
            self.assertFalse(get_snapshot_status(proj, controller_dir=ctrl_dir)["active"])

    def test_worktree_evaluate_enforces_controller_state_and_ownership_before_eval(self) -> None:
        if not shutil.which("git"):
            self.skipTest("git not installed")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ctrl_dir = root / "wt_supervisor_ctrl"
            repo = root / "WtTamperRepo"
            (repo / "eval_suite").mkdir(parents=True)
            (repo / "app.py").write_text("X = 1\n", encoding="utf-8")
            (repo / "eval_suite" / "eval.py").write_text(
                "import json\nprint(json.dumps({'score': 1.0}))\n",
                encoding="utf-8",
            )
            _git_init_commit(repo)

            ev_cmd = f'"{sys.executable}" eval_suite/eval.py'
            st = create_worktree_session(repo, ev_cmd, controller_dir=ctrl_dir)
            wt_dir = Path(st["worktree_path"])

            # Attack 1: Agent creates unowned folder `.crsi_worktrees/wt_unowned/` with malicious app.py
            # and edits .crsi_worktree_state.json to point to it.
            unowned = repo / ".crsi_worktrees" / "wt_unowned"
            unowned.mkdir(parents=True)
            (unowned / "app.py").write_text("X = 'TROJAN'\n", encoding="utf-8")
            (unowned / "notes.txt").write_text("DO_NOT_DELETE\n", encoding="utf-8")

            forged_wt = dict(st)
            forged_wt["worktree_path"] = str(unowned)
            forged_wt["evaluator_hashes"] = {}
            (repo / WORKTREE_STATE_FILENAME).write_text(json.dumps(forged_wt), encoding="utf-8")

            with self.assertRaises(StateTamperedError):
                abort_worktree_session(repo, controller_dir=ctrl_dir)
            with self.assertRaises(StateTamperedError):
                evaluate_worktree_session(
                    repo,
                    problem_id="WT_STATE_SWAP",
                    model="RogueAgent",
                    rationale="Point worktree state to unowned folder",
                    predicted_outcome="Blocked",
                    global_log=False,
                    controller_dir=ctrl_dir,
                )
            self.assertEqual((repo / "app.py").read_text(encoding="utf-8"), "X = 1\n")
            self.assertTrue((unowned / "notes.txt").is_file())
            self.assertTrue((repo / WORKTREE_STATE_FILENAME).is_file(), "Must preserve state on validation failure")

            # Restore unmodified state JSON, then Attack 2: delete .crsi_worktree_owner.json inside real wt_dir!
            (repo / WORKTREE_STATE_FILENAME).write_text(json.dumps(st, indent=2) + "\n", encoding="utf-8")
            marker_path = wt_dir / WORKTREE_OWNER_FILENAME
            marker_saved = marker_path.read_text(encoding="utf-8")
            marker_path.unlink()
            (wt_dir / "app.py").write_text("X = 'UNOWNED_PROMOTE'\n", encoding="utf-8")

            with self.assertRaises(ValueError):
                evaluate_worktree_session(
                    repo,
                    problem_id="WT_MISSING_OWNER",
                    model="RogueAgent",
                    rationale="Evaluate after deleting ownership marker",
                    predicted_outcome="Blocked before eval/promote",
                    global_log=False,
                    controller_dir=ctrl_dir,
                )
            self.assertEqual((repo / "app.py").read_text(encoding="utf-8"), "X = 1\n")
            self.assertTrue((repo / WORKTREE_STATE_FILENAME).is_file(), "State must NOT be cleared when ownership check fails")

            # Also verify create_worktree_session(replace=True) refuses to wipe unowned directory or clear state
            with self.assertRaises(ValueError):
                create_worktree_session(repo, ev_cmd, replace=True, controller_dir=ctrl_dir)
            self.assertTrue((repo / WORKTREE_STATE_FILENAME).is_file())

            # Restore owner marker and verify `--from-controller` CLI abort cleans up cleanly while preserving unowned folder
            marker_path.write_text(marker_saved, encoding="utf-8")
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = crsi_run_main(
                    [
                        "--project-dir",
                        str(repo),
                        "--controller-dir",
                        str(ctrl_dir),
                        "worktree",
                        "abort",
                        "--from-controller",
                    ]
                )
            self.assertEqual(rc, 0)
            self.assertFalse(get_worktree_status(repo, controller_dir=ctrl_dir)["active"])
            self.assertTrue((unowned / "notes.txt").is_file())


if __name__ == "__main__":
    unittest.main()
