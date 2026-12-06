"""v0.8.5 Phase 2 failure-injection tests: crash-consistent controller persistence & recovery."""

from __future__ import annotations

import hashlib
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
from unittest.mock import patch

from crsi_kit.controller_store import (
    StateTamperedError,
    _repo_session_dir,
    clear_snapshot_controller_session,
    clear_worktree_controller_session,
    has_active_controller_session,
)
from crsi_kit.git_isolation import (
    WORKTREE_OWNER_FILENAME,
    WORKTREE_STATE_FILENAME,
    abort_worktree_session,
    create_worktree_session,
    evaluate_worktree_session,
    get_worktree_status,
)
from crsi_kit.loop_runner import (
    BACKUP_DIRNAME,
    STATE_FILENAME,
    abort_snapshot,
    evaluate_and_select,
    get_snapshot_status,
    snapshot_baseline,
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _git_init_commit(repo: Path) -> None:
    for gcmd in (
        ["git", "init"],
        ["git", "config", "user.email", "user@example.com"],
        ["git", "config", "user.name", "Test User"],
        ["git", "add", "."],
        ["git", "commit", "-m", "init"],
    ):
        subprocess.run(gcmd, cwd=repo, check=True, capture_output=True)


def _backup_subdirs(session_dir: Path) -> list[Path]:
    if not session_dir.is_dir():
        return []
    return sorted(
        p for p in session_dir.iterdir() if p.is_dir() and (p.name == "backups" or p.name.startswith("backups_"))
    )


class TestV085Phase2CrashConsistency(IsolatedCRSITestCase):
    def test_1_failure_during_external_backup_creation(self) -> None:
        """Boundary 1: failure mid-copy during external backup creation leaves no corrupt state and preserves prior snapshot on replace."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ctrl = root / "ctrl"
            proj = root / "Boundary1Proj"
            (proj / "eval_suite").mkdir(parents=True)
            a_file = proj / "a.py"
            b_file = proj / "b.py"
            a_file.write_text("A = 1\n", encoding="utf-8")
            b_file.write_text("B = 1\n", encoding="utf-8")
            a_hash = _sha256(a_file)
            ev = proj / "eval_suite" / "eval.py"
            ev.write_text("import json\nprint(json.dumps({'score': 0.5}))\n", encoding="utf-8")
            ev_cmd = f'"{sys.executable}" eval_suite/eval.py'

            # 1a: Fresh session fails on 2nd controller backup copy (strictly inside ctrl dir)
            real_copy2 = shutil.copy2
            ctrl_real = ctrl.resolve()
            calls = {"n": 0}

            def _fail_second_copy(src, dst, *args, **kwargs):
                try:
                    in_ctrl = Path(dst).resolve().is_relative_to(ctrl_real)
                except ValueError:
                    in_ctrl = False
                if in_ctrl:
                    calls["n"] += 1
                    if calls["n"] == 2:
                        raise OSError("simulated disk full on 2nd controller backup copy")
                return real_copy2(src, dst, *args, **kwargs)

            with patch("crsi_kit.controller_store.shutil.copy2", side_effect=_fail_second_copy):
                with self.assertRaises(OSError):
                    snapshot_baseline(proj, ["a.py", "b.py"], ev_cmd, controller_dir=ctrl)

            sdir = _repo_session_dir(proj, controller_dir=ctrl)
            self.assertFalse((proj / STATE_FILENAME).exists())
            self.assertFalse((proj / BACKUP_DIRNAME).exists())
            self.assertFalse(has_active_controller_session(proj, "snapshot", controller_dir=ctrl))
            self.assertEqual(_backup_subdirs(sdir), [], "Abandoned backup staging dir must be cleaned up on failure")

            # 1b: replace=True fails mid-copy -> prior valid snapshot + controller backups remain 100% intact
            snapshot_baseline(proj, ["a.py"], ev_cmd, controller_dir=ctrl)
            a_file.write_text("A = 2  # pending candidate edit\n", encoding="utf-8")
            calls["n"] = 0
            with patch("crsi_kit.controller_store.shutil.copy2", side_effect=_fail_second_copy):
                with self.assertRaises(OSError):
                    snapshot_baseline(proj, ["a.py", "b.py"], ev_cmd, replace=True, controller_dir=ctrl)

            st_after = get_snapshot_status(proj, controller_dir=ctrl)
            self.assertTrue(st_after["active"])
            self.assertTrue(st_after["controller_verified"])
            self.assertEqual(len(_backup_subdirs(sdir)), 1, "Only the active session's backup dir may remain")
            rec = abort_snapshot(proj, controller_dir=ctrl, from_controller=True)
            self.assertTrue(rec["aborted"])
            self.assertEqual(_sha256(a_file), a_hash)

    def test_2_failure_after_external_backups_before_controller_record_commit(self) -> None:
        """Boundary 2: failure committing snapshot.json cleans up unreferenced backups and preserves prior session."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ctrl = root / "ctrl"
            proj = root / "Boundary2Proj"
            (proj / "eval_suite").mkdir(parents=True)
            app = proj / "app.py"
            app.write_text("ORIG = 1\n", encoding="utf-8")
            orig_hash = _sha256(app)
            ev = proj / "eval_suite" / "eval.py"
            ev.write_text("import json\nprint(json.dumps({'score': 0.5}))\n", encoding="utf-8")
            ev_cmd = f'"{sys.executable}" eval_suite/eval.py'

            from crsi_kit import controller_store as cs_mod

            real_atomic = cs_mod.atomic_write_text

            def _fail_snapshot_record(path, content, *args, **kwargs):
                if Path(path).name == "snapshot.json":
                    raise OSError("simulated crash before snapshot.json rename")
                return real_atomic(path, content, *args, **kwargs)

            # 2a: Fresh session
            with patch("crsi_kit.controller_store.atomic_write_text", side_effect=_fail_snapshot_record):
                with self.assertRaises(OSError):
                    snapshot_baseline(proj, ["app.py"], ev_cmd, controller_dir=ctrl)

            sdir = _repo_session_dir(proj, controller_dir=ctrl)
            self.assertFalse((proj / STATE_FILENAME).exists())
            self.assertFalse((proj / BACKUP_DIRNAME).exists())
            self.assertFalse(has_active_controller_session(proj, "snapshot", controller_dir=ctrl))
            self.assertEqual(_backup_subdirs(sdir), [])

            # 2b: replace=True preserves prior valid session intact
            snapshot_baseline(proj, ["app.py"], ev_cmd, controller_dir=ctrl)
            app.write_text("ORIG = 2\n", encoding="utf-8")
            with patch("crsi_kit.controller_store.atomic_write_text", side_effect=_fail_snapshot_record):
                with self.assertRaises(OSError):
                    snapshot_baseline(proj, ["app.py"], ev_cmd, replace=True, controller_dir=ctrl)

            st_after = get_snapshot_status(proj, controller_dir=ctrl)
            self.assertTrue(st_after["active"])
            self.assertTrue(st_after["controller_verified"])
            self.assertEqual(len(_backup_subdirs(sdir)), 1)
            rec = abort_snapshot(proj, controller_dir=ctrl, from_controller=True)
            self.assertEqual(_sha256(app), orig_hash)
            self.assertTrue(rec["aborted"])

    def test_3_failure_after_controller_commit_before_workspace_state(self) -> None:
        """Boundary 3: workspace write failure rolls back fresh controller record; hard-crash half-commit recovers idempotently."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ctrl = root / "ctrl"
            proj = root / "Boundary3Proj"
            (proj / "eval_suite").mkdir(parents=True)
            app = proj / "app.py"
            app.write_text("SAFE = 1\n", encoding="utf-8")
            orig_hash = _sha256(app)
            ev = proj / "eval_suite" / "eval.py"
            ev.write_text("import json\nprint(json.dumps({'score': 0.5}))\n", encoding="utf-8")
            ev_cmd = f'"{sys.executable}" eval_suite/eval.py'

            # 3a: Graceful write failure when writing .crsi_state.json -> rolls back controller record cleanly
            with patch("crsi_kit.loop_runner.atomic_write_text", side_effect=OSError("workspace disk full")):
                with self.assertRaises(OSError):
                    snapshot_baseline(proj, ["app.py"], ev_cmd, controller_dir=ctrl)

            self.assertFalse((proj / STATE_FILENAME).exists())
            self.assertFalse((proj / BACKUP_DIRNAME).exists())
            self.assertFalse(has_active_controller_session(proj, "snapshot", controller_dir=ctrl))
            self.assertFalse(get_snapshot_status(proj, controller_dir=ctrl)["active"])

            # 3b: Simulated hard kill after controller commit before workspace state exists (snapshot)
            snapshot_baseline(proj, ["app.py"], ev_cmd, controller_dir=ctrl)
            (proj / STATE_FILENAME).unlink()
            shutil.rmtree(proj / BACKUP_DIRNAME)
            app.write_text("SAFE = 999\n", encoding="utf-8")

            st_half = get_snapshot_status(proj, controller_dir=ctrl)
            self.assertTrue(st_half["active"])
            self.assertTrue(st_half["corrupt"])
            self.assertTrue(st_half["tampered"])
            self.assertTrue(st_half["incomplete"])
            self.assertFalse(st_half["controller_verified"])
            with self.assertRaises(StateTamperedError):
                evaluate_and_select(
                    proj,
                    problem_id="HALF_COMMIT",
                    model="TestModel",
                    rationale="Should fail closed without workspace state",
                    predicted_outcome="Blocked",
                    global_log=False,
                    controller_dir=ctrl,
                )

            rec1 = abort_snapshot(proj, controller_dir=ctrl, from_controller=True)
            self.assertTrue(rec1["aborted"])
            self.assertEqual(_sha256(app), orig_hash)
            self.assertFalse(get_snapshot_status(proj, controller_dir=ctrl)["active"])

            # Repeated recovery command must be idempotent and harmless
            rec2 = abort_snapshot(proj, controller_dir=ctrl, from_controller=True)
            self.assertFalse(rec2["aborted"])
            self.assertEqual(rec2["restored"], [])
            self.assertEqual(_sha256(app), orig_hash)

    def test_4_after_workspace_state_orphaned_without_controller_detected(self) -> None:
        """Boundary 4: orphaned/forged workspace state without matching controller record is flagged incomplete/tampered and fails closed."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ctrl = root / "ctrl"
            proj = root / "Boundary4Proj"
            (proj / "eval_suite").mkdir(parents=True)
            app = proj / "app.py"
            app.write_text("X = 1\n", encoding="utf-8")
            ev = proj / "eval_suite" / "eval.py"
            ev.write_text("import json\nprint(json.dumps({'score': 1.0}))\n", encoding="utf-8")
            ev_cmd = f'"{sys.executable}" eval_suite/eval.py'

            # 4a: Snapshot workspace state exists with missing controller record
            snapshot_baseline(proj, ["app.py"], ev_cmd, controller_dir=ctrl)
            clear_snapshot_controller_session(proj, controller_dir=ctrl)

            st_orphan = get_snapshot_status(proj, controller_dir=ctrl)
            self.assertTrue(st_orphan["active"])
            self.assertTrue(st_orphan["tampered"])
            self.assertTrue(st_orphan["incomplete"])
            self.assertFalse(st_orphan["controller_verified"])
            self.assertIn("controller session", st_orphan.get("error", ""))
            with self.assertRaises(StateTamperedError):
                evaluate_and_select(
                    proj,
                    problem_id="ORPHAN_SNAP",
                    model="TestModel",
                    rationale="Must not evaluate orphaned workspace state",
                    predicted_outcome="Blocked",
                    global_log=False,
                    controller_dir=ctrl,
                )
            with self.assertRaises(StateTamperedError):
                abort_snapshot(proj, controller_dir=ctrl, from_controller=True)

            # 4b: Worktree workspace state exists with missing controller record
            if shutil.which("git"):
                repo = root / "Boundary4Repo"
                (repo / "eval_suite").mkdir(parents=True)
                (repo / "app.py").write_text("X = 1\n", encoding="utf-8")
                (repo / "eval_suite" / "eval.py").write_text(
                    "import json\nprint(json.dumps({'score': 1.0}))\n", encoding="utf-8"
                )
                _git_init_commit(repo)
                create_worktree_session(repo, ev_cmd, controller_dir=ctrl)
                clear_worktree_controller_session(repo, controller_dir=ctrl)

                wt_orphan = get_worktree_status(repo, controller_dir=ctrl)
                self.assertTrue(wt_orphan["active"])
                self.assertTrue(wt_orphan["tampered"])
                self.assertTrue(wt_orphan["incomplete"])
                self.assertFalse(wt_orphan["controller_verified"])
                self.assertIn("controller session", wt_orphan.get("error", ""))
                with self.assertRaises(StateTamperedError):
                    evaluate_worktree_session(
                        repo,
                        problem_id="ORPHAN_WT",
                        model="TestModel",
                        rationale="Must not evaluate orphaned worktree state",
                        predicted_outcome="Blocked",
                        global_log=False,
                        controller_dir=ctrl,
                    )
                with self.assertRaises(StateTamperedError):
                    abort_worktree_session(repo, controller_dir=ctrl, from_controller=True)

    def test_5_failure_during_worktree_initialization(self) -> None:
        """Boundary 5: interruption or persistence failure during worktree init cleans up owned worktree and preserves unowned dirs."""
        if not shutil.which("git"):
            self.skipTest("git not installed")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ctrl = root / "ctrl"
            repo = root / "Boundary5Repo"
            (repo / "eval_suite").mkdir(parents=True)
            (repo / "app.py").write_text("X = 1\n", encoding="utf-8")
            (repo / "eval_suite" / "eval.py").write_text(
                "import json\nprint(json.dumps({'score': 1.0}))\n", encoding="utf-8"
            )
            _git_init_commit(repo)
            ev_cmd = f'"{sys.executable}" eval_suite/eval.py'

            unowned = repo / ".crsi_worktrees" / "wt_user_unowned"
            unowned.mkdir(parents=True)
            (unowned / "keep.txt").write_text("KEEP_ME\n", encoding="utf-8")

            # 5a: KeyboardInterrupt mid-baseline eval
            with patch("crsi_kit.git_isolation.run_evaluator", side_effect=KeyboardInterrupt("Ctrl+C")):
                with self.assertRaises(KeyboardInterrupt):
                    create_worktree_session(repo, ev_cmd, controller_dir=ctrl)

            self.assertFalse((repo / WORKTREE_STATE_FILENAME).exists())
            self.assertFalse(has_active_controller_session(repo, "worktree", controller_dir=ctrl))
            self.assertEqual([p.name for p in (repo / ".crsi_worktrees").iterdir()], ["wt_user_unowned"])
            self.assertTrue((unowned / "keep.txt").is_file())

            # 5b: Failure persisting authoritative controller worktree record
            with patch(
                "crsi_kit.git_isolation.save_worktree_controller_session",
                side_effect=OSError("controller disk full"),
            ):
                with self.assertRaises(OSError):
                    create_worktree_session(repo, ev_cmd, controller_dir=ctrl)

            self.assertFalse((repo / WORKTREE_STATE_FILENAME).exists())
            self.assertFalse(has_active_controller_session(repo, "worktree", controller_dir=ctrl))
            self.assertEqual([p.name for p in (repo / ".crsi_worktrees").iterdir()], ["wt_user_unowned"])

            # 5c: Failure writing workspace .crsi_worktree_state.json AFTER controller record commit
            from crsi_kit import git_isolation as gi_mod

            real_atomic = gi_mod.atomic_write_text

            def _fail_wt_state(path, content, *args, **kwargs):
                if Path(path).name == WORKTREE_STATE_FILENAME:
                    raise OSError("workspace state write failed")
                return real_atomic(path, content, *args, **kwargs)

            with patch("crsi_kit.git_isolation.atomic_write_text", side_effect=_fail_wt_state):
                with self.assertRaises(OSError):
                    create_worktree_session(repo, ev_cmd, controller_dir=ctrl)

            self.assertFalse((repo / WORKTREE_STATE_FILENAME).exists())
            self.assertFalse(has_active_controller_session(repo, "worktree", controller_dir=ctrl))
            self.assertEqual([p.name for p in (repo / ".crsi_worktrees").iterdir()], ["wt_user_unowned"])
            self.assertTrue((unowned / "keep.txt").is_file())

    def test_6_failure_during_worktree_cleanup_and_idempotent_recovery(self) -> None:
        """Boundary 6: interrupted worktree cleanup finishes cleanly on retry, stays idempotent, and never deletes unowned dirs."""
        if not shutil.which("git"):
            self.skipTest("git not installed")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ctrl = root / "ctrl"
            repo = root / "Boundary6Repo"
            (repo / "eval_suite").mkdir(parents=True)
            (repo / "app.py").write_text("X = 1\n", encoding="utf-8")
            (repo / "eval_suite" / "eval.py").write_text(
                "import json\nprint(json.dumps({'score': 1.0}))\n", encoding="utf-8"
            )
            _git_init_commit(repo)
            ev_cmd = f'"{sys.executable}" eval_suite/eval.py'

            unowned = repo / ".crsi_worktrees" / "wt_user_keep"
            unowned.mkdir(parents=True)
            (unowned / "notes.txt").write_text("DO_NOT_DELETE\n", encoding="utf-8")

            st = create_worktree_session(repo, ev_cmd, controller_dir=ctrl)
            wt_dir = Path(st["worktree_path"])

            # Simulate crash right after removing wt_dir & workspace state, before clearing controller session
            with patch(
                "crsi_kit.git_isolation.clear_worktree_controller_session",
                side_effect=OSError("crash clearing controller record"),
            ):
                with self.assertRaises(OSError):
                    abort_worktree_session(repo, controller_dir=ctrl)

            self.assertFalse(wt_dir.exists())
            self.assertFalse((repo / WORKTREE_STATE_FILENAME).exists())
            self.assertTrue(has_active_controller_session(repo, "worktree", controller_dir=ctrl))

            st_mid = get_worktree_status(repo, controller_dir=ctrl)
            self.assertTrue(st_mid["active"])
            self.assertTrue(st_mid["corrupt"])
            self.assertTrue(st_mid["tampered"])
            self.assertTrue(st_mid["incomplete"])

            # Recovery finishes cleanly even though wt_dir is already gone
            rec1 = abort_worktree_session(repo, controller_dir=ctrl, from_controller=True)
            self.assertTrue(rec1["aborted"])
            self.assertTrue(rec1["worktree_removed"])
            self.assertFalse(get_worktree_status(repo, controller_dir=ctrl)["active"])
            self.assertFalse(has_active_controller_session(repo, "worktree", controller_dir=ctrl))

            # Repeat recovery is idempotent and harmless
            rec2 = abort_worktree_session(repo, controller_dir=ctrl, from_controller=True)
            self.assertFalse(rec2["aborted"])
            self.assertTrue((unowned / "notes.txt").is_file())

            # Ownership protection still holds during controller recovery if owner marker is removed
            st2 = create_worktree_session(repo, ev_cmd, controller_dir=ctrl)
            wt_dir2 = Path(st2["worktree_path"])
            (wt_dir2 / WORKTREE_OWNER_FILENAME).unlink()
            with self.assertRaises(ValueError):
                abort_worktree_session(repo, controller_dir=ctrl, from_controller=True)
            self.assertTrue(wt_dir2.is_dir(), "Unowned directory must never be deleted during recovery")
            self.assertTrue(has_active_controller_session(repo, "worktree", controller_dir=ctrl))

    def test_7_failure_during_rollback_recovery_and_corrupt_backup_guard(self) -> None:
        """Boundary 7: mid-restore failure preserves controller backups for safe retry; corrupt backup fails SHA-256 check."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ctrl = root / "ctrl"
            proj = root / "Boundary7Proj"
            (proj / "eval_suite").mkdir(parents=True)
            a_file = proj / "a.py"
            b_file = proj / "b.py"
            a_file.write_text("A = 'ORIG'\n", encoding="utf-8")
            b_file.write_text("B = 'ORIG'\n", encoding="utf-8")
            a_hash = _sha256(a_file)
            b_hash = _sha256(b_file)
            ev = proj / "eval_suite" / "eval.py"
            ev.write_text("import json\nprint(json.dumps({'score': 0.5}))\n", encoding="utf-8")
            ev_cmd = f'"{sys.executable}" eval_suite/eval.py'

            snapshot_baseline(proj, ["a.py", "b.py"], ev_cmd, controller_dir=ctrl)
            a_file.write_text("A = 'BROKEN'\n", encoding="utf-8")
            b_file.write_text("B = 'BROKEN'\n", encoding="utf-8")

            # 7a: Inject failure on 2nd file copy during controller restore -> controller session MUST survive for retry
            real_copy2 = shutil.copy2
            calls = {"n": 0}

            def _fail_second_restore(src, dst, *args, **kwargs):
                calls["n"] += 1
                if calls["n"] == 2:
                    raise OSError("simulated transient write error mid-restore")
                return real_copy2(src, dst, *args, **kwargs)

            with patch("crsi_kit.controller_store.shutil.copy2", side_effect=_fail_second_restore):
                with self.assertRaises(OSError):
                    abort_snapshot(proj, controller_dir=ctrl, from_controller=True)

            self.assertTrue(has_active_controller_session(proj, "snapshot", controller_dir=ctrl))

            # Retry recovery succeeds completely and restores exact pre-eval SHA-256 hashes
            rec1 = abort_snapshot(proj, controller_dir=ctrl, from_controller=True)
            self.assertTrue(rec1["aborted"])
            self.assertEqual(_sha256(a_file), a_hash)
            self.assertEqual(_sha256(b_file), b_hash)
            self.assertFalse(has_active_controller_session(proj, "snapshot", controller_dir=ctrl))

            # Repeating recovery after completion is idempotent
            rec2 = abort_snapshot(proj, controller_dir=ctrl, from_controller=True)
            self.assertFalse(rec2["aborted"])
            self.assertEqual(_sha256(a_file), a_hash)
            self.assertEqual(_sha256(b_file), b_hash)

            # 7b: Corrupt off-workspace controller backup fails closed on SHA-256 verification before touching targets
            snapshot_baseline(proj, ["a.py", "b.py"], ev_cmd, controller_dir=ctrl)
            a_file.write_text("A = 'CURRENT'\n", encoding="utf-8")
            sdir = _repo_session_dir(proj, controller_dir=ctrl)
            env = json.loads((sdir / "snapshot.json").read_text(encoding="utf-8"))
            c_backup_a = Path(env["body"]["controller_backups"]["a.py"])
            c_backup_a.write_text("CORRUPTED_BACKUP_BYTES\n", encoding="utf-8")

            with self.assertRaises(StateTamperedError):
                abort_snapshot(proj, controller_dir=ctrl, from_controller=True)
            self.assertEqual(a_file.read_text(encoding="utf-8"), "A = 'CURRENT'\n")
            self.assertTrue(has_active_controller_session(proj, "snapshot", controller_dir=ctrl))


if __name__ == "__main__":
    unittest.main()
