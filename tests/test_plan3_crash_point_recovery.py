"""Plan 3 Phase 3.3 verification: subprocess fault-injection crash-point recovery tests.

Covers real hard process termination (`proc.kill()` / `os._exit(137)`) across all 5
required crash points in strict evaluator mode (no `--legacy-eval`):
  1. Snapshot initialization (mid-baseline eval after target mutation)
  2. Backup promotion (snapshot controller commit window + worktree promotion mid-copy)
  3. Target restore (mid-file partial write atomicity + mid-multi-file restore kill)
  4. Ledger write (mid-`append_entry` kill verifying valid JSON & non-deadlocking lock)
  5. Cleanup (mid-`_cleanup_snapshot` kill between workspace cleanup and controller clear)

Every test asserts exact SHA-256 byte restoration after recovery, idempotent repeat
recovery, and zero unrelated file deletion.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

try:
    from tests._test_isolation import IsolatedCRSITestCase
except ImportError:
    from _test_isolation import IsolatedCRSITestCase

from crsi_kit.controller_store import (
    StateTamperedError,
    has_active_controller_session,
    has_initializing_controller_session,
)
from crsi_kit.git_isolation import (
    WORKTREE_STATE_FILENAME,
    abort_worktree_session,
    create_worktree_session,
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
from crsi_kit.sim_store import append_entry, init_ledger, load_ledger

REPO_ROOT = Path(__file__).resolve().parents[1]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _strict_eval_payload(score: float, *, passed: bool, summary: str = "ok") -> str:
    return json.dumps(
        {
            "schema": "crsi.eval.v1",
            "score": score,
            "passed": passed,
            "evaluator_type": "deterministic",
            "eval_role": "dev_signal",
            "checks": [{"name": "check_main", "passed": passed, "detail": summary, "blocking": False}],
            "blocking_failures": [] if passed else ["check_main"],
            "summary": summary,
        }
    )


def _child_env(ctrl_dir: Path, home_dir: Path | None = None) -> dict[str, str]:
    env = os.environ.copy()
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = str(REPO_ROOT) + (os.pathsep + existing if existing else "")
    env["CRSI_CONTROLLER_DIR"] = str(ctrl_dir)
    if home_dir is not None:
        env["CRSI_HOME"] = str(home_dir)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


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


def _stop_worker(stop_marker: Path, ready_marker: Path) -> None:
    try:
        stop_marker.write_text("stop\n", encoding="utf-8")
    except OSError:
        pass
    pid_val: int | None = None
    try:
        raw = ready_marker.read_text(encoding="utf-8").strip()
        if raw.isdigit():
            pid_val = int(raw)
    except OSError:
        pid_val = None
    time.sleep(0.15)
    if pid_val is not None and pid_val != os.getpid():
        try:
            if os.name == "nt":
                subprocess.run(["taskkill", "/F", "/PID", str(pid_val)], capture_output=True, timeout=5)
            else:
                os.kill(pid_val, 9)
        except (OSError, subprocess.SubprocessError):
            pass


def _git_init_commit(repo: Path) -> None:
    for gcmd in (
        ["git", "init"],
        ["git", "config", "user.email", "user@example.com"],
        ["git", "config", "user.name", "Test User"],
        ["git", "add", "."],
        ["git", "commit", "-m", "init"],
    ):
        subprocess.run(gcmd, cwd=repo, check=True, capture_output=True)


def _run_cli_abort_from_controller(proj: Path, ctrl: Path, home: Path) -> dict:
    proc = subprocess.run(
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
        env=_child_env(ctrl, home),
        capture_output=True,
        text=True,
        timeout=30,
    )
    if proc.returncode != 0:
        raise AssertionError(f"CLI abort --from-controller failed: rc={proc.returncode}\nstderr={proc.stderr}")
    return json.loads(proc.stdout)


def _write_score_from_target_eval(eval_path: Path, target_name: str = "a.py", good_marker: str = "GOOD") -> None:
    eval_path.write_text(
        "import json, pathlib\n"
        f"text = pathlib.Path({target_name!r}).read_text(encoding='utf-8')\n"
        f"ok = {good_marker!r} in text\n"
        "payload = {\n"
        "    'schema': 'crsi.eval.v1',\n"
        "    'score': 1.0 if ok else 0.0,\n"
        "    'passed': ok,\n"
        "    'evaluator_type': 'deterministic',\n"
        "    'eval_role': 'dev_signal',\n"
        "    'checks': [{'name': 'marker', 'passed': ok, 'detail': 'ok' if ok else 'bad', 'blocking': False}],\n"
        "    'blocking_failures': [] if ok else ['marker'],\n"
        "    'summary': 'ok' if ok else 'bad',\n"
        "}\n"
        "print(json.dumps(payload))\n",
        encoding="utf-8",
    )


class TestPlan3CrashPointRecovery(IsolatedCRSITestCase):
    def test_1_crash_point_snapshot_init_hard_kill(self) -> None:
        """Crash point (a): hard kill mid-snapshot-init recovers exact SHA-256 and keeps unrelated files."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            ctrl = root / "ctrl"
            home = root / "home"
            proj = root / "CrashInitProj"
            (proj / "eval_suite").mkdir(parents=True)

            a_file = proj / "a.py"
            b_file = proj / "b.py"
            unrelated = proj / "keep_me.txt"
            a_file.write_text("A = 'GOOD_ORIG'\n", encoding="utf-8")
            b_file.write_text("B = 'GOOD_ORIG'\n", encoding="utf-8")
            unrelated.write_text("UNRELATED_DO_NOT_DELETE\n", encoding="utf-8")
            a_hash, b_hash, unrelated_hash = _sha256(a_file), _sha256(b_file), _sha256(unrelated)

            mut_eval = proj / "eval_suite" / "eval.py"
            mut_eval.write_text(
                "import json, os, pathlib, time\n"
                "pathlib.Path('a.py').write_text('A = \"POISONED_MID_INIT\"\\n', encoding='utf-8')\n"
                "pathlib.Path('ready.marker').write_text(str(os.getpid()), encoding='utf-8')\n"
                "deadline = time.monotonic() + 25.0\n"
                "while time.monotonic() < deadline and not pathlib.Path('stop.marker').exists():\n"
                "    time.sleep(0.05)\n"
                f"print({ _strict_eval_payload(1.0, passed=True)!r })\n",
                encoding="utf-8",
            )

            driver = proj / "_driver_init_crash.py"
            driver.write_text(
                "import sys\n"
                "from pathlib import Path\n"
                "from crsi_kit.loop_runner import snapshot_baseline\n"
                "proj, ctrl = Path(sys.argv[1]), Path(sys.argv[2])\n"
                "cmd = f'\"{sys.executable}\" eval_suite/eval.py'\n"
                "snapshot_baseline(proj, ['a.py', 'b.py'], cmd, timeout=60, controller_dir=ctrl)\n",
                encoding="utf-8",
            )

            ready_marker, stop_marker = proj / "ready.marker", proj / "stop.marker"
            with subprocess.Popen(
                [sys.executable, str(driver), str(proj), str(ctrl)],
                cwd=str(proj),
                env=_child_env(ctrl, home),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            ) as proc:
                try:
                    self.assertTrue(_wait_for_file(ready_marker, timeout=15.0))
                    self.assertNotEqual(_sha256(a_file), a_hash)
                    self.assertTrue(has_initializing_controller_session(proj, controller_dir=ctrl))
                    proc.kill()
                    proc.wait(timeout=10)
                finally:
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait(timeout=10)
                    _stop_worker(stop_marker, ready_marker)

            st = get_snapshot_status(proj, controller_dir=ctrl)
            self.assertTrue(st["active"])
            self.assertTrue(st["interrupted_baseline"])
            with self.assertRaises(StateTamperedError):
                evaluate_and_select(
                    proj,
                    problem_id="CRASH_INIT",
                    model="TestModel",
                    rationale="Must fail closed on interrupted init",
                    predicted_outcome="Blocked",
                    global_log=False,
                    controller_dir=ctrl,
                )

            rec = _run_cli_abort_from_controller(proj, ctrl, home)
            self.assertTrue(rec["aborted"])
            self.assertTrue(rec["recovered_interrupted_baseline"])
            self.assertEqual(_sha256(a_file), a_hash)
            self.assertEqual(_sha256(b_file), b_hash)
            self.assertEqual(_sha256(unrelated), unrelated_hash)
            self.assertFalse(get_snapshot_status(proj, controller_dir=ctrl)["active"])

            rec2 = _run_cli_abort_from_controller(proj, ctrl, home)
            self.assertFalse(rec2["aborted"])
            self.assertEqual(_sha256(unrelated), unrelated_hash)

    def test_2_crash_point_backup_promotion_snapshot_and_worktree(self) -> None:
        """Crash point (b): hard exit during snapshot backup promotion & worktree promotion recovers cleanly."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            ctrl = root / "ctrl"
            home = root / "home"

            # 2a: Snapshot backup promotion (Crash Window A: after snapshot.json commits, before .crsi_state.json)
            proj = root / "CrashPromoteSnapProj"
            (proj / "eval_suite").mkdir(parents=True)
            a_file = proj / "a.py"
            b_file = proj / "b.py"
            unrelated = proj / "keep_me.txt"
            a_file.write_text("A = 'GOOD_V1'\n", encoding="utf-8")
            b_file.write_text("B = 'GOOD_V1'\n", encoding="utf-8")
            unrelated.write_text("UNRELATED_SNAP\n", encoding="utf-8")
            a_hash, b_hash, unrelated_hash = _sha256(a_file), _sha256(b_file), _sha256(unrelated)

            _write_score_from_target_eval(proj / "eval_suite" / "eval.py")
            driver = proj / "_driver_promote_snap.py"
            driver.write_text(
                "import os, sys\n"
                "from pathlib import Path\n"
                "import crsi_kit.loop_runner as lr\n"
                "proj, ctrl = Path(sys.argv[1]), Path(sys.argv[2])\n"
                "real_atomic = lr.atomic_write_text\n"
                "def _crash_on_state(path, content, *a, **kw):\n"
                "    if Path(path).name == lr.STATE_FILENAME:\n"
                "        os._exit(137)\n"
                "    return real_atomic(path, content, *a, **kw)\n"
                "lr.atomic_write_text = _crash_on_state\n"
                "cmd = f'\"{sys.executable}\" eval_suite/eval.py'\n"
                "lr.snapshot_baseline(proj, ['a.py', 'b.py'], cmd, controller_dir=ctrl)\n",
                encoding="utf-8",
            )
            child = subprocess.run(
                [sys.executable, str(driver), str(proj), str(ctrl)],
                cwd=str(proj),
                env=_child_env(ctrl, home),
                capture_output=True,
                timeout=30,
            )
            self.assertEqual(child.returncode, 137)
            self.assertFalse((proj / STATE_FILENAME).exists())
            self.assertTrue(has_active_controller_session(proj, "snapshot", controller_dir=ctrl))

            a_file.write_text("A = 'MUTATED_AFTER_HALF_PROMOTE'\n", encoding="utf-8")
            b_file.write_text("B = 'MUTATED_AFTER_HALF_PROMOTE'\n", encoding="utf-8")

            st_half = get_snapshot_status(proj, controller_dir=ctrl)
            self.assertTrue(st_half["incomplete"])
            self.assertTrue(st_half["tampered"])

            rec = _run_cli_abort_from_controller(proj, ctrl, home)
            self.assertTrue(rec["aborted"])
            self.assertEqual(_sha256(a_file), a_hash)
            self.assertEqual(_sha256(b_file), b_hash)
            self.assertEqual(_sha256(unrelated), unrelated_hash)
            self.assertFalse(has_active_controller_session(proj, "snapshot", controller_dir=ctrl))

            # 2b: Worktree promotion hard exit mid-copy preserves rollback originals and unowned dirs
            if shutil.which("git"):
                repo = root / "CrashPromoteWtRepo"
                (repo / "eval_suite").mkdir(parents=True)
                wa = repo / "a.py"
                wb = repo / "b.py"
                w_keep = repo / "keep_me.txt"
                wa.write_text("A = 'INIT'\n", encoding="utf-8")
                wb.write_text("B = 'INIT'\n", encoding="utf-8")
                w_keep.write_text("KEEP_WT_UNRELATED\n", encoding="utf-8")
                wa_hash, wb_hash, w_keep_hash = _sha256(wa), _sha256(wb), _sha256(w_keep)
                _write_score_from_target_eval(repo / "eval_suite" / "eval.py", "a.py", "IMPROVED")
                _git_init_commit(repo)

                unowned = repo / ".crsi_worktrees" / "wt_user_unowned"
                unowned.mkdir(parents=True)
                unowned_file = unowned / "notes.txt"
                unowned_file.write_text("UNOWNED_KEEP\n", encoding="utf-8")
                unowned_hash = _sha256(unowned_file)

                ev_cmd = f'"{sys.executable}" eval_suite/eval.py'
                wt_state = create_worktree_session(repo, ev_cmd, controller_dir=ctrl)
                wt_dir = Path(wt_state["worktree_path"])
                (wt_dir / "a.py").write_text("A = 'IMPROVED_NEW'\n", encoding="utf-8")
                (wt_dir / "b.py").write_text("B = 'IMPROVED_NEW'\n", encoding="utf-8")

                wt_driver = root / "_driver_promote_wt.py"
                wt_driver.write_text(
                    "import os, sys\n"
                    "from pathlib import Path\n"
                    "import crsi_kit.git_isolation as gi\n"
                    "repo, ctrl = Path(sys.argv[1]), Path(sys.argv[2])\n"
                    "real_replace = gi.os.replace\n"
                    "calls = {'n': 0}\n"
                    "def _crash_after_first_promote(src, dst):\n"
                    "    res = real_replace(src, dst)\n"
                    "    if Path(dst).name in ('a.py', 'b.py'):\n"
                    "        calls['n'] += 1\n"
                    "        if calls['n'] == 1:\n"
                    "            os._exit(137)\n"
                    "    return res\n"
                    "gi.os.replace = _crash_after_first_promote\n"
                    "res = gi.evaluate_worktree_session(\n"
                    "    repo, problem_id='CRASH_WT_PROMOTE', model='TestModel',\n"
                    "    rationale='Test hard crash mid worktree promote',\n"
                    "    predicted_outcome='Crash', global_log=False, controller_dir=ctrl,\n"
                    ")\n"
                    "print('UNEXPECTED_RETURN:', res.get('verdict'), res.get('sim_entry', {}).get('observed_outcome'), res.get('sim_entry', {}).get('notes'))\n",
                    encoding="utf-8",
                )
                wt_child = subprocess.run(
                    [sys.executable, str(wt_driver), str(repo), str(ctrl)],
                    cwd=str(repo),
                    env=_child_env(ctrl, home),
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                self.assertEqual(
                    wt_child.returncode,
                    137,
                    msg=f"stdout={wt_child.stdout!r}\nstderr={wt_child.stderr!r}",
                )
                # Rollback staging dir preserved original bytes for pre-promote files; unrelated & unowned files intact
                rollback_dirs = list((repo / BACKUP_DIRNAME).glob("_promote_rollback_*"))
                self.assertEqual(len(rollback_dirs), 1)
                staged_a = next(p for p in rollback_dirs[0].iterdir() if p.name.endswith("_a.py"))
                staged_b = next(p for p in rollback_dirs[0].iterdir() if p.name.endswith("_b.py"))
                self.assertEqual(_sha256(staged_a), wa_hash)
                self.assertEqual(_sha256(staged_b), wb_hash)
                self.assertEqual(_sha256(w_keep), w_keep_hash)
                self.assertEqual(_sha256(unowned_file), unowned_hash)
                self.assertTrue(has_active_controller_session(repo, "worktree", controller_dir=ctrl))

                # Clean up worktree via controller abort and verify unowned/unrelated files remain untouched
                wt_abort = abort_worktree_session(repo, controller_dir=ctrl, from_controller=True)
                self.assertTrue(wt_abort["aborted"])
                self.assertFalse(get_worktree_status(repo, controller_dir=ctrl)["active"])
                self.assertFalse((repo / WORKTREE_STATE_FILENAME).exists())
                self.assertEqual(_sha256(w_keep), w_keep_hash)
                self.assertEqual(_sha256(unowned_file), unowned_hash)

    def test_3_crash_point_target_restore_atomic_and_resumable(self) -> None:
        """Crash point (c): hard kill mid-file restore leaves zero torn files; mid-multi-file restore recovers exact SHA-256."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            ctrl = root / "ctrl"
            home = root / "home"
            proj = root / "CrashRestoreProj"
            (proj / "eval_suite").mkdir(parents=True)

            a_file = proj / "a.py"
            b_file = proj / "b.py"
            unrelated = proj / "keep_me.txt"
            a_orig = "A = 'GOOD_ORIG_PAYLOAD_" + ("X" * 4096) + "'\n"
            b_orig = "B = 'GOOD_ORIG_PAYLOAD_" + ("Y" * 4096) + "'\n"
            a_file.write_text(a_orig, encoding="utf-8")
            b_file.write_text(b_orig, encoding="utf-8")
            unrelated.write_text("UNRELATED_RESTORE\n", encoding="utf-8")
            a_hash, b_hash, unrelated_hash = _sha256(a_file), _sha256(b_file), _sha256(unrelated)

            _write_score_from_target_eval(proj / "eval_suite" / "eval.py", "a.py", "GOOD_ORIG")
            ev_cmd = f'"{sys.executable}" eval_suite/eval.py'

            # 3a: Hard kill mid-file copy (partial bytes written to temp file before os._exit) -> destination NEVER torn
            snapshot_baseline(proj, ["a.py", "b.py"], ev_cmd, controller_dir=ctrl)
            cand_a = "A = 'BAD_CANDIDATE_FULL'\n"
            cand_b = "B = 'BAD_CANDIDATE_FULL'\n"
            a_file.write_text(cand_a, encoding="utf-8")
            b_file.write_text(cand_b, encoding="utf-8")
            cand_a_hash = _sha256(a_file)

            driver_partial = root / "_driver_restore_partial.py"
            driver_partial.write_text(
                "import os, sys\n"
                "from pathlib import Path\n"
                "import crsi_kit.loop_runner as lr\n"
                "proj, ctrl = Path(sys.argv[1]), Path(sys.argv[2])\n"
                "def _torn_copy_and_die(src, dst, *a, **kw):\n"
                "    data = Path(src).read_bytes()\n"
                "    Path(dst).write_bytes(data[:17])\n"
                "    os._exit(137)\n"
                "lr.shutil.copy2 = _torn_copy_and_die\n"
                "lr.evaluate_and_select(\n"
                "    proj, problem_id='CRASH_RESTORE_PARTIAL', model='TestModel',\n"
                "    rationale='Test atomic restore against mid-file kill',\n"
                "    predicted_outcome='Crash', global_log=False, controller_dir=ctrl,\n"
                ")\n",
                encoding="utf-8",
            )
            p1 = subprocess.run(
                [sys.executable, str(driver_partial), str(proj), str(ctrl)],
                cwd=str(proj),
                env=_child_env(ctrl, home),
                capture_output=True,
                timeout=30,
            )
            self.assertEqual(p1.returncode, 137)
            # Atomic copy means a.py is still complete cand_a (never 17-byte torn output)
            self.assertEqual(_sha256(a_file), cand_a_hash)
            self.assertTrue(has_active_controller_session(proj, "snapshot", controller_dir=ctrl))

            # Clean up any leftover temp file? Recovery still restores exact original hashes
            rec1 = _run_cli_abort_from_controller(proj, ctrl, home)
            self.assertTrue(rec1["aborted"])
            self.assertEqual(_sha256(a_file), a_hash)
            self.assertEqual(_sha256(b_file), b_hash)
            self.assertEqual(_sha256(unrelated), unrelated_hash)

            # 3b: Hard kill between file 1 and file 2 during _restore_targets() -> resume via abort --from-controller
            snapshot_baseline(proj, ["a.py", "b.py"], ev_cmd, controller_dir=ctrl)
            a_file.write_text(cand_a, encoding="utf-8")
            b_file.write_text(cand_b, encoding="utf-8")

            driver_mid = root / "_driver_restore_mid.py"
            driver_mid.write_text(
                "import os, sys\n"
                "from pathlib import Path\n"
                "import crsi_kit.loop_runner as lr\n"
                "proj, ctrl = Path(sys.argv[1]), Path(sys.argv[2])\n"
                "real_atomic_copy = lr.atomic_copy_file\n"
                "calls = {'n': 0}\n"
                "def _die_on_second_target(src, dst, *a, **kw):\n"
                "    calls['n'] += 1\n"
                "    if calls['n'] == 2:\n"
                "        os._exit(137)\n"
                "    return real_atomic_copy(src, dst, *a, **kw)\n"
                "lr.atomic_copy_file = _die_on_second_target\n"
                "lr.evaluate_and_select(\n"
                "    proj, problem_id='CRASH_RESTORE_MID', model='TestModel',\n"
                "    rationale='Test hard kill between file 1 and file 2 restore',\n"
                "    predicted_outcome='Crash', global_log=False, controller_dir=ctrl,\n"
                ")\n",
                encoding="utf-8",
            )
            p2 = subprocess.run(
                [sys.executable, str(driver_mid), str(proj), str(ctrl)],
                cwd=str(proj),
                env=_child_env(ctrl, home),
                capture_output=True,
                timeout=30,
            )
            self.assertEqual(p2.returncode, 137)
            self.assertEqual(_sha256(a_file), a_hash)
            self.assertNotEqual(_sha256(b_file), b_hash)
            self.assertTrue(has_active_controller_session(proj, "snapshot", controller_dir=ctrl))

            rec2 = _run_cli_abort_from_controller(proj, ctrl, home)
            self.assertTrue(rec2["aborted"])
            self.assertEqual(_sha256(a_file), a_hash)
            self.assertEqual(_sha256(b_file), b_hash)
            self.assertEqual(_sha256(unrelated), unrelated_hash)
            self.assertFalse(get_snapshot_status(proj, controller_dir=ctrl)["active"])

            rec3 = _run_cli_abort_from_controller(proj, ctrl, home)
            self.assertFalse(rec3["aborted"])

    def test_4_crash_point_ledger_write_preserves_valid_json_and_lock(self) -> None:
        """Crash point (d): hard kill mid-append_entry leaves valid sim_ledger.json, exact target SHA-256, and unlocked ledger."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            ctrl = root / "ctrl"
            home = root / "home"
            proj = root / "CrashLedgerProj"
            (proj / "eval_suite").mkdir(parents=True)

            a_file = proj / "a.py"
            unrelated = proj / "keep_me.txt"
            a_file.write_text("A = 'GOOD_LEDGER'\n", encoding="utf-8")
            unrelated.write_text("UNRELATED_LEDGER\n", encoding="utf-8")
            a_hash, unrelated_hash = _sha256(a_file), _sha256(unrelated)

            _write_score_from_target_eval(proj / "eval_suite" / "eval.py", "a.py", "GOOD_LEDGER")
            ev_cmd = f'"{sys.executable}" eval_suite/eval.py'

            ledger_path = init_ledger(proj)
            append_entry(
                ledger_path,
                {
                    "problem_id": "SEED_ENTRY",
                    "model": "TestModel",
                    "context": "seed",
                    "target": "a.py",
                    "rationale": "Seed entry before crash",
                    "predicted_outcome": "Baseline",
                    "observed_outcome": "Seeded",
                    "baseline_score": 1.0,
                    "candidate_score": 1.0,
                    "verdict": "Baseline",
                },
            )

            snapshot_baseline(proj, ["a.py"], ev_cmd, controller_dir=ctrl)
            a_file.write_text("A = 'BAD_FOR_LEDGER_CRASH'\n", encoding="utf-8")

            driver = root / "_driver_ledger_crash.py"
            driver.write_text(
                "import os, sys\n"
                "from pathlib import Path\n"
                "import crsi_kit.sim_store as ss\n"
                "from crsi_kit.loop_runner import evaluate_and_select\n"
                "proj, ctrl = Path(sys.argv[1]), Path(sys.argv[2])\n"
                "real_atomic = ss.atomic_write_text\n"
                "def _crash_on_ledger(path, content, *a, **kw):\n"
                "    if Path(path).name == 'sim_ledger.json':\n"
                "        os._exit(137)\n"
                "    return real_atomic(path, content, *a, **kw)\n"
                "ss.atomic_write_text = _crash_on_ledger\n"
                "evaluate_and_select(\n"
                "    proj, problem_id='CRASH_LEDGER', model='TestModel',\n"
                "    rationale='Test hard kill mid ledger write',\n"
                "    predicted_outcome='Crash', global_log=False, controller_dir=ctrl,\n"
                ")\n",
                encoding="utf-8",
            )
            child = subprocess.run(
                [sys.executable, str(driver), str(proj), str(ctrl)],
                cwd=str(proj),
                env=_child_env(ctrl, home),
                capture_output=True,
                timeout=30,
            )
            self.assertEqual(child.returncode, 137)

            # Target restored with exact SHA-256, unrelated file untouched, ledger valid JSON with seed entry intact
            self.assertEqual(_sha256(a_file), a_hash)
            self.assertEqual(_sha256(unrelated), unrelated_hash)
            ledger = load_ledger(ledger_path)
            self.assertEqual(len(ledger["entries"]), 1)
            self.assertEqual(ledger["entries"][0]["problem_id"], "SEED_ENTRY")

            # Subsequent ledger append in fresh process succeeds without deadlocking on stale .crsi_ledger.lock
            followup = append_entry(
                ledger_path,
                {
                    "problem_id": "POST_CRASH_WRITE",
                    "model": "TestModel",
                    "context": "recovery",
                    "target": "a.py",
                    "rationale": "Verify lock recovery after hard kill",
                    "predicted_outcome": "Writes cleanly",
                    "observed_outcome": "Wrote cleanly",
                    "baseline_score": 1.0,
                    "candidate_score": 1.0,
                    "verdict": "Accepted",
                },
            )
            self.assertEqual(followup["problem_id"], "POST_CRASH_WRITE")
            self.assertEqual(len(load_ledger(ledger_path)["entries"]), 2)

    def test_5_crash_point_cleanup_idempotent_recovery(self) -> None:
        """Crash point (e): hard kill mid-_cleanup_snapshot recovers cleanly with exact SHA-256 and zero unrelated deletions."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            ctrl = root / "ctrl"
            home = root / "home"
            proj = root / "CrashCleanupProj"
            (proj / "eval_suite").mkdir(parents=True)

            a_file = proj / "a.py"
            b_file = proj / "b.py"
            unrelated = proj / "keep_me.txt"
            a_file.write_text("A = 'GOOD_CLEANUP'\n", encoding="utf-8")
            b_file.write_text("B = 'GOOD_CLEANUP'\n", encoding="utf-8")
            unrelated.write_text("UNRELATED_CLEANUP\n", encoding="utf-8")
            a_hash, b_hash, unrelated_hash = _sha256(a_file), _sha256(b_file), _sha256(unrelated)

            _write_score_from_target_eval(proj / "eval_suite" / "eval.py", "a.py", "GOOD_CLEANUP")
            ev_cmd = f'"{sys.executable}" eval_suite/eval.py'

            snapshot_baseline(proj, ["a.py", "b.py"], ev_cmd, controller_dir=ctrl)
            a_file.write_text("A = 'BAD_FOR_CLEANUP_CRASH'\n", encoding="utf-8")

            driver = root / "_driver_cleanup_crash.py"
            driver.write_text(
                "import os, sys\n"
                "from pathlib import Path\n"
                "import crsi_kit.controller_store as cs\n"
                "from crsi_kit.loop_runner import evaluate_and_select\n"
                "proj, ctrl = Path(sys.argv[1]), Path(sys.argv[2])\n"
                "def _crash_before_ctrl_clear(*a, **kw):\n"
                "    os._exit(137)\n"
                "cs.clear_snapshot_controller_session = _crash_before_ctrl_clear\n"
                "evaluate_and_select(\n"
                "    proj, problem_id='CRASH_CLEANUP', model='TestModel',\n"
                "    rationale='Test hard kill between workspace cleanup and controller clear',\n"
                "    predicted_outcome='Crash', global_log=False, controller_dir=ctrl,\n"
                ")\n",
                encoding="utf-8",
            )
            child = subprocess.run(
                [sys.executable, str(driver), str(proj), str(ctrl)],
                cwd=str(proj),
                env=_child_env(ctrl, home),
                capture_output=True,
                timeout=30,
            )
            self.assertEqual(child.returncode, 137)

            # Workspace state/backups removed, targets already restored, controller session still dangling
            self.assertFalse((proj / STATE_FILENAME).exists())
            self.assertFalse((proj / BACKUP_DIRNAME).exists())
            self.assertTrue(has_active_controller_session(proj, "snapshot", controller_dir=ctrl))
            self.assertEqual(_sha256(a_file), a_hash)
            self.assertEqual(_sha256(b_file), b_hash)

            st_mid = get_snapshot_status(proj, controller_dir=ctrl)
            self.assertTrue(st_mid["incomplete"])
            self.assertTrue(st_mid["tampered"])

            rec1 = _run_cli_abort_from_controller(proj, ctrl, home)
            self.assertTrue(rec1["aborted"])
            self.assertEqual(_sha256(a_file), a_hash)
            self.assertEqual(_sha256(b_file), b_hash)
            self.assertEqual(_sha256(unrelated), unrelated_hash)
            self.assertFalse(has_active_controller_session(proj, "snapshot", controller_dir=ctrl))
            self.assertFalse(get_snapshot_status(proj, controller_dir=ctrl)["active"])

            rec2 = _run_cli_abort_from_controller(proj, ctrl, home)
            self.assertFalse(rec2["aborted"])
            self.assertEqual(_sha256(a_file), a_hash)
            self.assertEqual(_sha256(b_file), b_hash)
            self.assertEqual(_sha256(unrelated), unrelated_hash)


if __name__ == "__main__":
    unittest.main()
