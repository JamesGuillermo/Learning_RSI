"""v0.8.6 Phase 1 regression tests: forced-process-termination baseline crash recovery."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

try:
    from tests._test_isolation import IsolatedCRSITestCase
except ImportError:
    from _test_isolation import IsolatedCRSITestCase
from unittest import mock

from crsi_kit.controller_store import (
    SNAPSHOT_INIT_FILENAME,
    StateTamperedError,
    _prune_deleted_repo_sessions,
    _repo_session_dir,
    begin_snapshot_controller_init,
    commit_snapshot_controller_init,
    has_active_controller_session,
    has_initializing_controller_session,
    load_initializing_controller_session,
    restore_initializing_snapshot_from_controller,
)
from crsi_kit.loop_runner import (
    BACKUP_DIRNAME,
    STATE_FILENAME,
    abort_snapshot,
    evaluate_and_select,
    get_snapshot_status,
    snapshot_baseline,
)
from crsi_kit.status import build_status, render_markdown

REPO_ROOT = Path(__file__).resolve().parents[1]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _wait_for_file(path: Path, timeout: float = 15.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.is_file():
            try:
                if path.read_text(encoding="utf-8").strip():
                    return True
            except OSError:
                pass
        time.sleep(0.05)
    return False


def _stop_eval_worker(stop_marker: Path, ready_marker: Path) -> None:
    """Signal the cooperative sleep loop inside the test evaluator to exit cleanly before tempdir teardown."""
    try:
        stop_marker.write_text("stop\n", encoding="utf-8")
    except OSError:
        pass
    # Give the test evaluator a brief moment to notice stop_marker and release cwd on Windows.
    pid_val: int | None = None
    try:
        raw = ready_marker.read_text(encoding="utf-8").strip()
        if raw.isdigit():
            pid_val = int(raw)
    except OSError:
        pid_val = None
    time.sleep(0.2)
    if pid_val is not None and pid_val != os.getpid():
        try:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/F", "/PID", str(pid_val)],
                    capture_output=True,
                    timeout=5,
                )
            else:
                os.kill(pid_val, 9)
        except (OSError, subprocess.SubprocessError):
            pass


def _child_env(ctrl_dir: Path) -> dict[str, str]:
    env = os.environ.copy()
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = str(REPO_ROOT) + (os.pathsep + existing if existing else "")
    env["CRSI_CONTROLLER_DIR"] = str(ctrl_dir)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def _write_mutating_blocking_eval(eval_script: Path, new_content: str) -> None:
    eval_script.write_text(
        "import json, os, pathlib, time\n"
        f"pathlib.Path('app.py').write_text({new_content!r}, encoding='utf-8')\n"
        "pathlib.Path('ready.marker').write_text(str(os.getpid()), encoding='utf-8')\n"
        "deadline = time.monotonic() + 25.0\n"
        "while time.monotonic() < deadline and not pathlib.Path('stop.marker').exists():\n"
        "    time.sleep(0.05)\n"
        "print(json.dumps({'score': 1.0}))\n",
        encoding="utf-8",
    )


class TestV086HardCrashRecovery(IsolatedCRSITestCase):
    def test_1_forced_process_termination_during_baseline_recovers_exact_hash(self) -> None:
        """Forced kill (TerminateProcess / SIGKILL) mid-baseline leaves durable HMAC backups that restore exact SHA-256."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            ctrl = root / "ctrl"
            proj = root / "HardCrashProj"
            (proj / "eval_suite").mkdir(parents=True)
            app = proj / "app.py"
            original_text = "CRITICAL_VALUE = 'original_pre_eval_bytes'\n"
            app.write_text(original_text, encoding="utf-8")
            original_hash = _sha256(app)

            unowned = proj / "user_notes.txt"
            unowned.write_text("DO_NOT_DELETE_UNOWNED\n", encoding="utf-8")

            mut_eval = proj / "eval_suite" / "mut_sleep_eval.py"
            _write_mutating_blocking_eval(mut_eval, "CRITICAL_VALUE = 'poisoned_during_baseline'\n")

            driver = proj / "_run_snap_child.py"
            driver.write_text(
                "import sys\n"
                "from pathlib import Path\n"
                "from crsi_kit.loop_runner import snapshot_baseline\n"
                "proj = Path(sys.argv[1])\n"
                "ctrl = Path(sys.argv[2])\n"
                "cmd = f'\"{sys.executable}\" eval_suite/mut_sleep_eval.py'\n"
                "snapshot_baseline(proj, ['app.py'], cmd, timeout=60, controller_dir=ctrl)\n",
                encoding="utf-8",
            )

            ready_marker = proj / "ready.marker"
            stop_marker = proj / "stop.marker"
            with subprocess.Popen(
                [sys.executable, str(driver), str(proj), str(ctrl)],
                cwd=str(proj),
                env=_child_env(ctrl),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            ) as proc:
                try:
                    appeared = _wait_for_file(ready_marker, timeout=15.0)
                    self.assertTrue(appeared, f"Evaluator never reached ready.marker; proc.poll={proc.poll()}")
                    # Confirm evaluator mutated app.py on disk while parent CRSI process is still mid-baseline
                    self.assertNotEqual(_sha256(app), original_hash)
                    self.assertIn("poisoned_during_baseline", app.read_text(encoding="utf-8"))
                    self.assertTrue(has_initializing_controller_session(proj, controller_dir=ctrl))

                    # Forcibly terminate parent CRSI process without allowing any Python cleanup / except handlers
                    proc.kill()
                    proc.wait(timeout=10)
                finally:
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait(timeout=10)
                    _stop_eval_worker(stop_marker, ready_marker)

            # Fresh verification after forced termination
            self.assertFalse((proj / STATE_FILENAME).exists())
            self.assertFalse((proj / BACKUP_DIRNAME).exists())
            self.assertFalse(has_active_controller_session(proj, "snapshot", controller_dir=ctrl))
            self.assertTrue(has_initializing_controller_session(proj, controller_dir=ctrl))

            st = get_snapshot_status(proj, controller_dir=ctrl)
            self.assertTrue(st["active"])
            self.assertTrue(st["interrupted_baseline"])
            self.assertTrue(st["incomplete"])
            self.assertTrue(st["controller_verified"])
            self.assertFalse(st.get("corrupt", False))
            self.assertEqual(st["targets"], ["app.py"])
            self.assertEqual(st["recovery_hint"], "crsi-run abort --from-controller")

            # status.py must surface a high-priority warning and recovery action
            with mock.patch.dict(os.environ, {"CRSI_CONTROLLER_DIR": str(ctrl)}):
                bstat = build_status(proj, probe=False)
                self.assertTrue(bstat["snapshot"]["interrupted_baseline"])
                self.assertTrue(any("INTERRUPTED BASELINE" in w for w in bstat["warnings"]))
                self.assertTrue(any("crsi-run abort --from-controller" in a for a in bstat["next_actions"]))
                md = render_markdown(bstat)
                self.assertIn("INTERRUPTED BASELINE", md)
                self.assertIn("crsi-run abort --from-controller", md)

            # New snapshot without --replace, evaluate, and plain abort MUST fail closed
            safe_eval = proj / "eval_suite" / "safe_eval.py"
            safe_eval.write_text("import json\nprint(json.dumps({'score': 1.0}))\n", encoding="utf-8")
            with self.assertRaises(RuntimeError):
                snapshot_baseline(proj, ["app.py"], f'"{sys.executable}" eval_suite/safe_eval.py', controller_dir=ctrl)
            with self.assertRaises(StateTamperedError):
                evaluate_and_select(
                    proj,
                    problem_id="AFTER_CRASH",
                    model="TestModel",
                    rationale="Should not evaluate interrupted baseline",
                    predicted_outcome="Blocked",
                    global_log=False,
                    controller_dir=ctrl,
                )
            with self.assertRaises(RuntimeError):
                abort_snapshot(proj, controller_dir=ctrl, from_controller=False)

            # Recover in an independent fresh Python CLI subprocess (`python -m crsi_kit.loop_runner ...`)
            cli_abort = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "crsi_kit.loop_runner",
                    "--project-dir",
                    str(proj),
                    "--controller-dir",
                    str(ctrl),
                    "abort",
                    "--from-controller",
                ],
                cwd=str(proj),
                env=_child_env(ctrl),
                capture_output=True,
                text=True,
                timeout=20,
            )
            self.assertEqual(cli_abort.returncode, 0, msg=cli_abort.stderr)
            rec1 = json.loads(cli_abort.stdout)
            self.assertTrue(rec1["aborted"])
            self.assertTrue(rec1["from_controller"])
            self.assertTrue(rec1["recovered_interrupted_baseline"])
            self.assertFalse(rec1["prior_snapshot_preserved"])
            self.assertEqual(rec1["restored"], ["app.py"])

            # Exact original bytes restored and controller state cleanly cleared
            self.assertEqual(_sha256(app), original_hash)
            self.assertEqual(app.read_text(encoding="utf-8"), original_text)
            self.assertFalse(has_initializing_controller_session(proj, controller_dir=ctrl))
            self.assertFalse(get_snapshot_status(proj, controller_dir=ctrl)["active"])

            # Second recovery call is idempotent and leaves unowned files intact
            rec2 = abort_snapshot(proj, controller_dir=ctrl, from_controller=True)
            self.assertFalse(rec2["aborted"])
            self.assertEqual(rec2["restored"], [])
            self.assertEqual(_sha256(app), original_hash)
            self.assertEqual(unowned.read_text(encoding="utf-8"), "DO_NOT_DELETE_UNOWNED\n")

    def test_2_forced_kill_during_replace_preserves_prior_snapshot_layered_recovery(self) -> None:
        """Option A layered recovery: forced kill during replace=True preserves v1 snapshot.json and recovers in layers."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            ctrl = root / "ctrl"
            proj = root / "ReplaceCrashProj"
            (proj / "eval_suite").mkdir(parents=True)
            app = proj / "app.py"
            v1_text = "STAGE = 'v1_original'\n"
            app.write_text(v1_text, encoding="utf-8")
            v1_hash = _sha256(app)

            safe_eval = proj / "eval_suite" / "safe_eval.py"
            safe_eval.write_text("import json\nprint(json.dumps({'score': 0.5}))\n", encoding="utf-8")
            safe_cmd = f'"{sys.executable}" eval_suite/safe_eval.py'

            # Start valid v1 snapshot
            snapshot_baseline(proj, ["app.py"], safe_cmd, controller_dir=ctrl)
            self.assertTrue(get_snapshot_status(proj, controller_dir=ctrl)["controller_verified"])

            # User edits app.py to edit-1 before attempting replace=True
            edit1_text = "STAGE = 'edit_1_before_replace'\n"
            app.write_text(edit1_text, encoding="utf-8")
            edit1_hash = _sha256(app)

            mut_eval = proj / "eval_suite" / "mut_replace_eval.py"
            _write_mutating_blocking_eval(mut_eval, "STAGE = 'poisoned_v2_during_replace'\n")

            driver = proj / "_run_replace_child.py"
            driver.write_text(
                "import sys\n"
                "from pathlib import Path\n"
                "from crsi_kit.loop_runner import snapshot_baseline\n"
                "proj = Path(sys.argv[1])\n"
                "ctrl = Path(sys.argv[2])\n"
                "cmd = f'\"{sys.executable}\" eval_suite/mut_replace_eval.py'\n"
                "snapshot_baseline(proj, ['app.py'], cmd, replace=True, timeout=60, controller_dir=ctrl)\n",
                encoding="utf-8",
            )

            ready_marker = proj / "ready.marker"
            stop_marker = proj / "stop.marker"
            with subprocess.Popen(
                [sys.executable, str(driver), str(proj), str(ctrl)],
                cwd=str(proj),
                env=_child_env(ctrl),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            ) as proc:
                try:
                    self.assertTrue(_wait_for_file(ready_marker, timeout=15.0))
                    self.assertIn("poisoned_v2_during_replace", app.read_text(encoding="utf-8"))
                    proc.kill()
                    proc.wait(timeout=10)
                finally:
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait(timeout=10)
                    _stop_eval_worker(stop_marker, ready_marker)

            # Both prior valid snapshot.json AND interrupted snapshot_initializing.json exist cleanly
            self.assertTrue(has_active_controller_session(proj, "snapshot", controller_dir=ctrl))
            self.assertTrue(has_initializing_controller_session(proj, controller_dir=ctrl))
            st_both = get_snapshot_status(proj, controller_dir=ctrl)
            self.assertTrue(st_both["active"])
            self.assertTrue(st_both["interrupted_baseline"])
            self.assertTrue(st_both["controller_verified"])
            self.assertFalse(st_both.get("corrupt", False))
            self.assertEqual(st_both["interrupted_targets"], ["app.py"])
            self.assertIn("prior active snapshot", st_both.get("warning", ""))

            # Evaluate fails closed while interrupted baseline record exists
            with self.assertRaises(StateTamperedError):
                evaluate_and_select(
                    proj,
                    problem_id="REPLACE_CRASH",
                    model="TestModel",
                    rationale="Must block eval while interrupted replace exists",
                    predicted_outcome="Blocked",
                    global_log=False,
                    controller_dir=ctrl,
                )

            # Layer 1 abort --from-controller: restores edit-1 and clears snapshot_initializing.json, keeping v1 intact
            rec_layer1 = abort_snapshot(proj, controller_dir=ctrl, from_controller=True)
            self.assertTrue(rec_layer1["aborted"])
            self.assertTrue(rec_layer1["recovered_interrupted_baseline"])
            self.assertTrue(rec_layer1["prior_snapshot_preserved"])
            self.assertEqual(_sha256(app), edit1_hash)
            self.assertFalse(has_initializing_controller_session(proj, controller_dir=ctrl))
            self.assertTrue(has_active_controller_session(proj, "snapshot", controller_dir=ctrl))

            st_v1 = get_snapshot_status(proj, controller_dir=ctrl)
            self.assertTrue(st_v1["active"])
            self.assertTrue(st_v1["controller_verified"])
            self.assertFalse(st_v1.get("interrupted_baseline", False))

            # Layer 2 abort --from-controller: restores v1_original and clears v1 snapshot.json
            rec_layer2 = abort_snapshot(proj, controller_dir=ctrl, from_controller=True)
            self.assertTrue(rec_layer2["aborted"])
            self.assertEqual(_sha256(app), v1_hash)
            self.assertFalse(has_active_controller_session(proj, "snapshot", controller_dir=ctrl))
            self.assertFalse(get_snapshot_status(proj, controller_dir=ctrl)["active"])

            # Layer 3 abort --from-controller: idempotent no-op
            rec_layer3 = abort_snapshot(proj, controller_dir=ctrl, from_controller=True)
            self.assertFalse(rec_layer3["aborted"])
            self.assertEqual(_sha256(app), v1_hash)

    def test_3_tampered_initializing_record_or_backup_fails_closed(self) -> None:
        """Tampered HMAC on snapshot_initializing.json or modified backup bytes raise StateTamperedError."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            ctrl = root / "ctrl"
            proj = root / "TamperInitProj"
            proj.mkdir()
            app = proj / "app.py"
            app.write_text("SAFE = 1\n", encoding="utf-8")

            init_rec = begin_snapshot_controller_init(proj, [app], controller_dir=ctrl)
            sdir = _repo_session_dir(proj, controller_dir=ctrl)
            init_path = sdir / SNAPSHOT_INIT_FILENAME
            self.assertTrue(init_path.is_file())

            # 3a: Corrupt backup file bytes -> SHA-256 mismatch on restore AND commit
            app.write_text("CURRENT = 2\n", encoding="utf-8")
            backup_file = Path(init_rec["controller_backups"]["app.py"])
            orig_backup_bytes = backup_file.read_bytes()
            backup_file.write_text("CORRUPT_BACKUP\n", encoding="utf-8")

            with self.assertRaises(StateTamperedError):
                restore_initializing_snapshot_from_controller(proj, controller_dir=ctrl)
            with self.assertRaises(StateTamperedError):
                abort_snapshot(proj, controller_dir=ctrl, from_controller=True)
            with self.assertRaises(StateTamperedError):
                commit_snapshot_controller_init(
                    proj,
                    {"backups": {"app.py": str(proj / BACKUP_DIRNAME / "0_app.py")}},
                    init_rec,
                    controller_dir=ctrl,
                )
            # Current disk file untouched on tamper failure
            self.assertEqual(app.read_text(encoding="utf-8"), "CURRENT = 2\n")

            # Restore backup bytes, now tamper HMAC in snapshot_initializing.json
            backup_file.write_bytes(orig_backup_bytes)
            env = json.loads(init_path.read_text(encoding="utf-8"))
            env["hmac"] = "0" * 64
            init_path.write_text(json.dumps(env, indent=2) + "\n", encoding="utf-8")

            with self.assertRaises(StateTamperedError):
                load_initializing_controller_session(proj, controller_dir=ctrl)
            with self.assertRaises(StateTamperedError):
                abort_snapshot(proj, controller_dir=ctrl, from_controller=True)

            st_bad = get_snapshot_status(proj, controller_dir=ctrl)
            self.assertTrue(st_bad["active"])
            self.assertTrue(st_bad["corrupt"])
            self.assertTrue(st_bad["tampered"])
            self.assertTrue(st_bad["interrupted_baseline"])
            self.assertFalse(st_bad["controller_verified"])
            self.assertEqual(app.read_text(encoding="utf-8"), "CURRENT = 2\n")

    def test_4_symlink_or_junction_destination_refused_during_init_recovery(self) -> None:
        """restore_initializing_snapshot_from_controller refuses symlink/junction destinations without overwriting external files."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            ctrl = root / "ctrl"
            proj = root / "SymlinkRecoveryProj"
            outside = root / "OutsideSecretDir"
            (proj / "sub").mkdir(parents=True)
            outside.mkdir()

            target = proj / "sub" / "app.py"
            target.write_text("ORIG_TARGET = 1\n", encoding="utf-8")
            outside_file = outside / "app.py"
            outside_file.write_text("OUTSIDE_DO_NOT_TOUCH\n", encoding="utf-8")

            begin_snapshot_controller_init(proj, [target], controller_dir=ctrl)

            # Replace target with a file symlink (POSIX / privileged Windows) OR replace parent `sub` with an NTFS junction
            target.unlink()
            link_created = False
            cleanup_link: Path | None = None
            try:
                os.symlink(outside_file, target)
                link_created = True
                cleanup_link = target
            except OSError:
                if os.name == "nt":
                    (proj / "sub").rmdir()
                    mk = subprocess.run(
                        ["cmd", "/c", "mklink", "/J", str(proj / "sub"), str(outside)],
                        capture_output=True,
                    )
                    if mk.returncode == 0:
                        link_created = True
                        cleanup_link = proj / "sub"

            self.assertTrue(link_created, "Could not create symlink or NTFS directory junction to test link guard")
            try:
                with self.assertRaises(StateTamperedError):
                    restore_initializing_snapshot_from_controller(proj, controller_dir=ctrl)
                with self.assertRaises(StateTamperedError):
                    abort_snapshot(proj, controller_dir=ctrl, from_controller=True)
                self.assertEqual(outside_file.read_text(encoding="utf-8"), "OUTSIDE_DO_NOT_TOUCH\n")
                # Controller record preserved since recovery refused
                self.assertTrue(has_initializing_controller_session(proj, controller_dir=ctrl))
            finally:
                if cleanup_link is not None:
                    try:
                        cleanup_link.unlink()
                    except OSError:
                        try:
                            os.rmdir(cleanup_link)
                        except OSError:
                            pass

    def test_5_dead_repo_pruner_preserves_live_initializing_record(self) -> None:
        """_prune_deleted_repo_sessions keeps live snapshot_initializing.json records intact."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            ctrl = root / "ctrl"
            proj = root / "LiveInitRepo"
            proj.mkdir()
            app = proj / "app.py"
            app.write_text("ALIVE = True\n", encoding="utf-8")

            begin_snapshot_controller_init(proj, [app], controller_dir=ctrl)
            _prune_deleted_repo_sessions(ctrl)
            self.assertTrue(has_initializing_controller_session(proj, controller_dir=ctrl))
            loaded = load_initializing_controller_session(proj, controller_dir=ctrl)
            self.assertEqual(loaded["kind"], "snapshot_initializing")


if __name__ == "__main__":
    unittest.main()
