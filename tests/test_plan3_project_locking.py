"""Multi-process tests for Plan 3 Phase 3.4: Per-project cross-process locking & global index atomicity."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest

from crsi_kit.memory_index import search_unified_memories
from crsi_kit.session_lock import (
    ProjectLockError,
    inspect_project_session_lock,
    project_session_lock,
    session_lock_path,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def _isolated_env(home_dir: Path, controller_dir: Path, **extra: str) -> dict[str, str]:
    env = dict(os.environ)
    env["CRSI_HOME"] = str(home_dir)
    env["CRSI_CONTROLLER_DIR"] = str(controller_dir)
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{REPO_ROOT}{os.pathsep}{existing_pp}" if existing_pp else str(REPO_ROOT)
    env.update(extra)
    return env


def _write_strict_eval(project_dir: Path) -> str:
    """Create a deterministic strict-JSON evaluator reading `app.py` (`VALUE = <int>`)."""
    eval_py = project_dir / "eval_strict.py"
    eval_py.write_text(
        "import json, pathlib, re\n"
        "text = (pathlib.Path(__file__).parent / 'app.py').read_text(encoding='utf-8')\n"
        "m = re.search(r'VALUE\\s*=\\s*(\\d+)', text)\n"
        "val = int(m.group(1)) if m else 0\n"
        "score = min(1.0, val / 10.0)\n"
        "print(json.dumps({\n"
        "    'schema': 'crsi.eval.v1',\n"
        "    'score': score,\n"
        "    'passed': val >= 5,\n"
        "    'evaluator_type': 'deterministic',\n"
        "    'eval_role': 'dev_signal',\n"
        "    'checks': [{'name': 'value_check', 'passed': val >= 5, 'detail': f'value={val}', 'blocking': False}],\n"
        "    'blocking_failures': [],\n"
        "    'summary': f'value={val}',\n"
        "}))\n",
        encoding="utf-8",
    )
    return f'"{sys.executable}" "{eval_py}"'


def _init_project(project_dir: Path, initial_value: int = 5) -> str:
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "app.py").write_text(f"VALUE = {initial_value}\n", encoding="utf-8")
    return _write_strict_eval(project_dir)


def _init_git_repo(repo_dir: Path, initial_value: int = 5) -> str:
    eval_cmd = _init_project(repo_dir, initial_value=initial_value)
    subprocess.run(["git", "init"], cwd=str(repo_dir), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=str(repo_dir), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=str(repo_dir), check=True, capture_output=True)
    subprocess.run(["git", "add", "."], cwd=str(repo_dir), check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=str(repo_dir), check=True, capture_output=True)
    return eval_cmd


def _spawn_lock_holder(
    project_dir: Path,
    *,
    operation: str,
    ready_file: Path,
    release_file: Path,
    env: dict[str, str],
) -> subprocess.Popen[str]:
    code = (
        "import pathlib, sys, time\n"
        "from crsi_kit.session_lock import project_session_lock\n"
        "proj, op, ready, rel = sys.argv[1], sys.argv[2], pathlib.Path(sys.argv[3]), pathlib.Path(sys.argv[4])\n"
        "with project_session_lock(proj, operation=op, timeout=5.0):\n"
        "    ready.write_text('READY', encoding='utf-8')\n"
        "    deadline = time.monotonic() + 20.0\n"
        "    while not rel.exists() and time.monotonic() < deadline:\n"
        "        time.sleep(0.02)\n"
    )
    proc = subprocess.Popen(
        [sys.executable, "-c", code, str(project_dir), operation, str(ready_file), str(release_file)],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    deadline = time.monotonic() + 10.0
    while not ready_file.exists() and time.monotonic() < deadline:
        if proc.poll() is not None:
            out, err = proc.communicate(timeout=2)
            raise AssertionError(f"Lock holder exited early: rc={proc.returncode} stdout={out} stderr={err}")
        time.sleep(0.02)
    if not ready_file.exists():
        proc.kill()
        raise AssertionError("Timed out waiting for lock holder to acquire lock")
    return proc


class TestPlan3ProjectLocking(unittest.TestCase):
    """Verify per-project cross-process locks, stale-lock recovery, cross-project independence, and global atomicity."""

    def test_same_project_conflict_fails_cleanly_with_actionable_diagnostics(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            home_dir = base / "home"
            ctrl_dir = base / "ctrl"
            proj_a = base / "project_a"
            eval_cmd = _init_project(proj_a)
            env = _isolated_env(home_dir, ctrl_dir, CRSI_SESSION_LOCK_TIMEOUT="0.25")
            ready = base / "ready.flag"
            release = base / "release.flag"

            holder = _spawn_lock_holder(
                proj_a,
                operation="snapshot_baseline",
                ready_file=ready,
                release_file=release,
                env=env,
            )
            try:
                info = inspect_project_session_lock(proj_a, controller_dir=ctrl_dir)
                self.assertTrue(info["locked"])
                self.assertEqual(info["pid"], holder.pid)
                self.assertEqual(info["operation"], "snapshot_baseline")
                self.assertTrue(info["alive"])
                self.assertFalse(info["stale"])

                challenger_code = (
                    "import json, sys\n"
                    "from crsi_kit.loop_runner import snapshot_baseline\n"
                    "from crsi_kit.session_lock import ProjectLockError\n"
                    "try:\n"
                    "    snapshot_baseline(sys.argv[1], ['app.py'], eval_cmd=sys.argv[2])\n"
                    "    print(json.dumps({'locked_out': False}))\n"
                    "except ProjectLockError as exc:\n"
                    "    print(json.dumps({\n"
                    "        'locked_out': True,\n"
                    "        'holder_pid': exc.holder_pid,\n"
                    "        'holder_operation': exc.holder_operation,\n"
                    "        'holder_alive': exc.holder_alive,\n"
                    "        'holder_acquired_at': exc.holder_acquired_at,\n"
                    "        'lock_path': exc.lock_path,\n"
                    "        'message': str(exc),\n"
                    "    }))\n"
                )
                res = subprocess.run(
                    [sys.executable, "-c", challenger_code, str(proj_a), eval_cmd],
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=15,
                    check=True,
                )
                payload = json.loads(res.stdout.strip())
                self.assertTrue(payload["locked_out"])
                self.assertEqual(payload["holder_pid"], holder.pid)
                self.assertEqual(payload["holder_operation"], "snapshot_baseline")
                self.assertTrue(payload["holder_alive"])
                self.assertTrue(payload["holder_acquired_at"])
                self.assertIn(str(holder.pid), payload["message"])
                self.assertIn("session.lock", payload["lock_path"])
            finally:
                release.write_text("GO", encoding="utf-8")
                holder.communicate(timeout=10)

            after = inspect_project_session_lock(proj_a, controller_dir=ctrl_dir)
            self.assertFalse(after["locked"])

    def test_same_project_concurrent_sessions_serialize_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            home_dir = base / "home"
            ctrl_dir = base / "ctrl"
            proj_a = base / "project_a"
            eval_cmd = _init_project(proj_a)
            env = _isolated_env(home_dir, ctrl_dir, CRSI_SESSION_LOCK_TIMEOUT="10.0")
            ready = base / "ready.flag"
            release = base / "release.flag"

            holder = _spawn_lock_holder(
                proj_a,
                operation="snapshot_baseline",
                ready_file=ready,
                release_file=release,
                env=env,
            )
            try:
                waiter_code = (
                    "import json, sys, time\n"
                    "from crsi_kit.loop_runner import snapshot_baseline\n"
                    "t0 = time.monotonic()\n"
                    "state = snapshot_baseline(sys.argv[1], ['app.py'], eval_cmd=sys.argv[2])\n"
                    "print(json.dumps({'elapsed': round(time.monotonic() - t0, 3), 'score': state['baseline_score']}))\n"
                )
                waiter = subprocess.Popen(
                    [sys.executable, "-c", waiter_code, str(proj_a), eval_cmd],
                    env=env,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                )
                time.sleep(0.35)
                self.assertIsNone(waiter.poll(), "Waiter should still be blocked while holder owns the lock")
                release.write_text("GO", encoding="utf-8")
                holder.communicate(timeout=10)
                out, err = waiter.communicate(timeout=30)
                self.assertEqual(waiter.returncode, 0, f"Waiter failed: stdout={out} stderr={err}")
                data = json.loads(out.strip())
                self.assertGreaterEqual(data["elapsed"], 0.25)
                self.assertAlmostEqual(data["score"], 0.5, places=3)
            finally:
                release.write_text("GO", encoding="utf-8")
                if holder.poll() is None:
                    holder.communicate(timeout=10)

    def test_dead_pid_and_corrupt_stale_lock_diagnostics_and_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ctrl_dir = base / "ctrl"
            proj_a = base / "project_a"
            proj_a.mkdir(parents=True, exist_ok=True)

            # Spawn and wait for a real short-lived subprocess to obtain a guaranteed dead PID.
            dead_proc = subprocess.Popen([sys.executable, "-c", "pass"])
            dead_proc.wait(timeout=10)
            dead_pid = dead_proc.pid

            lpath = session_lock_path(proj_a, controller_dir=ctrl_dir)
            lpath.parent.mkdir(parents=True, exist_ok=True)
            lpath.write_text(
                json.dumps(
                    {
                        "pid": dead_pid,
                        "operation": "evaluate_and_select",
                        "project_root": str(proj_a.resolve()),
                        "acquired_at": "2026-01-01T00:00:00+00:00",
                        "token": "deadtoken",
                    }
                ),
                encoding="utf-8",
            )

            inspected = inspect_project_session_lock(proj_a, controller_dir=ctrl_dir)
            self.assertTrue(inspected["locked"])
            self.assertEqual(inspected["pid"], dead_pid)
            self.assertFalse(inspected["alive"])
            self.assertTrue(inspected["stale"])
            self.assertEqual(inspected["stale_reason"], "dead_pid")

            t0 = time.monotonic()
            with project_session_lock(proj_a, operation="abort_snapshot", controller_dir=ctrl_dir, timeout=2.0) as lease:
                elapsed = time.monotonic() - t0
                self.assertLess(elapsed, 1.0)
                self.assertIsNotNone(lease.recovered_stale_lock)
                assert lease.recovered_stale_lock is not None
                self.assertEqual(lease.recovered_stale_lock["reason"], "dead_pid")
                self.assertEqual(lease.recovered_stale_lock["pid"], dead_pid)
                self.assertEqual(lease.recovered_stale_lock["operation"], "evaluate_and_select")
            self.assertFalse(lpath.exists())

            # Corrupt expired lock recovery.
            lpath.write_text("{not-valid-json", encoding="utf-8")
            old_ts = time.time() - 600.0
            os.utime(lpath, (old_ts, old_ts))
            corrupt_info = inspect_project_session_lock(proj_a, controller_dir=ctrl_dir, stale_seconds=60.0)
            self.assertTrue(corrupt_info["stale"])
            self.assertEqual(corrupt_info["stale_reason"], "corrupt_expired")

            with project_session_lock(
                proj_a,
                operation="snapshot_baseline",
                controller_dir=ctrl_dir,
                timeout=2.0,
                stale_seconds=60.0,
            ) as lease2:
                self.assertIsNotNone(lease2.recovered_stale_lock)
                assert lease2.recovered_stale_lock is not None
                self.assertEqual(lease2.recovered_stale_lock["reason"], "corrupt_expired")
            self.assertFalse(lpath.exists())

    def test_cross_project_independence_project_b_unblocked_while_project_a_locked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            home_dir = base / "home"
            ctrl_dir = base / "ctrl"
            proj_a = base / "project_a"
            proj_b = base / "project_b"
            _init_project(proj_a, initial_value=5)
            eval_cmd_b = _init_project(proj_b, initial_value=5)
            env = _isolated_env(home_dir, ctrl_dir, CRSI_SESSION_LOCK_TIMEOUT="0.5")
            ready = base / "ready_a.flag"
            release = base / "release_a.flag"

            holder_a = _spawn_lock_holder(
                proj_a,
                operation="snapshot_baseline",
                ready_file=ready,
                release_file=release,
                env=env,
            )
            try:
                # Project B must complete full snapshot + edit + evaluate while Project A stays locked.
                proj_b_code = (
                    "import json, pathlib, sys\n"
                    "from crsi_kit.loop_runner import evaluate_and_select, snapshot_baseline\n"
                    "proj, cmd = pathlib.Path(sys.argv[1]), sys.argv[2]\n"
                    "snapshot_baseline(proj, ['app.py'], eval_cmd=cmd)\n"
                    "(proj / 'app.py').write_text('VALUE = 8\\n', encoding='utf-8')\n"
                    "res = evaluate_and_select(proj, 'CROSS_PROJ_B', 'test-model', 'Improve B', 'Higher score')\n"
                    "print(json.dumps({'verdict': res['verdict'], 'score': res['candidate_score']}))\n"
                )
                res_b = subprocess.run(
                    [sys.executable, "-c", proj_b_code, str(proj_b), eval_cmd_b],
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=30,
                    check=True,
                )
                out_b = json.loads(res_b.stdout.strip())
                self.assertEqual(out_b["verdict"], "Accepted")
                self.assertAlmostEqual(out_b["score"], 0.8, places=3)

                # Confirm Project A's lock was still held throughout Project B's run.
                info_a = inspect_project_session_lock(proj_a, controller_dir=ctrl_dir)
                self.assertTrue(info_a["locked"])
                self.assertEqual(info_a["pid"], holder_a.pid)
            finally:
                release.write_text("GO", encoding="utf-8")
                holder_a.communicate(timeout=10)

    def test_worktree_lifecycle_enforces_per_project_lock_and_cross_project_independence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            home_dir = base / "home"
            ctrl_dir = base / "ctrl"
            repo_a = base / "repo_a"
            repo_b = base / "repo_b"
            eval_a = _init_git_repo(repo_a)
            eval_b = _init_git_repo(repo_b)
            env = _isolated_env(home_dir, ctrl_dir, CRSI_SESSION_LOCK_TIMEOUT="0.25")
            ready = base / "wt_ready.flag"
            release = base / "wt_release.flag"

            holder = _spawn_lock_holder(
                repo_a,
                operation="create_worktree_session",
                ready_file=ready,
                release_file=release,
                env=env,
            )
            try:
                # Repo A worktree start is blocked cleanly with ProjectLockError.
                blocked_code = (
                    "import json, sys\n"
                    "from crsi_kit.git_isolation import create_worktree_session\n"
                    "from crsi_kit.session_lock import ProjectLockError\n"
                    "try:\n"
                    "    create_worktree_session(sys.argv[1], sys.argv[2])\n"
                    "    print(json.dumps({'blocked': False}))\n"
                    "except ProjectLockError as exc:\n"
                    "    print(json.dumps({'blocked': True, 'holder_pid': exc.holder_pid}))\n"
                )
                res_a = subprocess.run(
                    [sys.executable, "-c", blocked_code, str(repo_a), eval_a],
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=15,
                    check=True,
                )
                data_a = json.loads(res_a.stdout.strip())
                self.assertTrue(data_a["blocked"])
                self.assertEqual(data_a["holder_pid"], holder.pid)

                # Repo B worktree start + abort succeeds independently while Repo A is locked.
                ok_b_code = (
                    "import json, sys\n"
                    "from crsi_kit.git_isolation import abort_worktree_session, create_worktree_session\n"
                    "st = create_worktree_session(sys.argv[1], sys.argv[2])\n"
                    "ab = abort_worktree_session(sys.argv[1])\n"
                    "print(json.dumps({'created': bool(st['session_id']), 'aborted': bool(ab['aborted'])}))\n"
                )
                res_b = subprocess.run(
                    [sys.executable, "-c", ok_b_code, str(repo_b), eval_b],
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=30,
                    check=True,
                )
                data_b = json.loads(res_b.stdout.strip())
                self.assertTrue(data_b["created"])
                self.assertTrue(data_b["aborted"])
            finally:
                release.write_text("GO", encoding="utf-8")
                holder.communicate(timeout=10)

    def test_concurrent_multi_project_global_lessons_and_sqlite_index_atomicity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            home_dir = base / "shared_home"
            ctrl_dir = base / "shared_ctrl"
            env = _isolated_env(home_dir, ctrl_dir, CRSI_SESSION_LOCK_TIMEOUT="10.0")

            projects: list[tuple[Path, str]] = []
            for idx in range(4):
                pdir = base / f"proj_{idx}"
                cmd = _init_project(pdir, initial_value=5)
                projects.append((pdir, cmd))

            worker_code = (
                "import pathlib, sys\n"
                "from crsi_kit.loop_runner import evaluate_and_select, snapshot_baseline\n"
                "from crsi_kit.memory_index import sync_index\n"
                "proj, cmd, idx = pathlib.Path(sys.argv[1]), sys.argv[2], int(sys.argv[3])\n"
                "for step in range(2):\n"
                "    snapshot_baseline(proj, ['app.py'], eval_cmd=cmd)\n"
                "    (proj / 'app.py').write_text(f'VALUE = {6 + step}\\n', encoding='utf-8')\n"
                "    res = evaluate_and_select(\n"
                "        proj,\n"
                "        problem_id=f'CONCURRENT_P{idx}_S{step}',\n"
                "        model='test-model',\n"
                "        rationale=f'Concurrent atomic update proj={idx} step={step}',\n"
                "        predicted_outcome='Higher score',\n"
                "        global_log=True,\n"
                "    )\n"
                "    assert res['verdict'] == 'Accepted', res\n"
                "    sync_index(proj, include_global=True, force=True)\n"
            )

            procs = [
                subprocess.Popen(
                    [sys.executable, "-c", worker_code, str(pdir), cmd, str(idx)],
                    env=env,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                )
                for idx, (pdir, cmd) in enumerate(projects)
            ]

            results: list[tuple[int, int, str, str]] = []
            try:
                for idx, proc in enumerate(procs):
                    out, err = proc.communicate(timeout=60)
                    results.append((idx, proc.returncode, out, err))
            finally:
                for proc in procs:
                    if proc.poll() is None:
                        proc.kill()
                        proc.communicate(timeout=5)
            for idx, rc, out, err in results:
                self.assertEqual(rc, 0, f"Worker {idx} failed: stdout={out} stderr={err}")

            # Verify shared global lessons.jsonl has all 8 lessons intact with zero corrupt lines.
            lessons_file = home_dir / ".crsi" / "lessons.jsonl"
            self.assertTrue(lessons_file.is_file(), "Shared lessons.jsonl should exist")
            lines = [ln for ln in lessons_file.read_text(encoding="utf-8").splitlines() if ln.strip()]
            parsed = [json.loads(ln) for ln in lines]
            recorded_ids = {item["problem_id"] for item in parsed}
            expected_ids = {f"CONCURRENT_P{i}_S{s}" for i in range(4) for s in range(2)}
            self.assertEqual(recorded_ids, expected_ids)

            # Verify each project's SQLite index passes integrity_check and returns global lessons.
            for idx, (pdir, _cmd) in enumerate(projects):
                db_path = pdir / ".crsi_index.sqlite"
                self.assertTrue(db_path.is_file(), f"SQLite index missing for proj_{idx}")
                con = sqlite3.connect(str(db_path))
                try:
                    row = con.execute("PRAGMA integrity_check").fetchone()
                    self.assertEqual(row[0], "ok")
                finally:
                    con.close()
                hits = search_unified_memories(
                    pdir,
                    "CONCURRENT_P0_S1",
                    include_global=True,
                    home_dir=home_dir,
                    limit=5,
                )
                self.assertTrue(hits["episodes"], f"Expected global/local episode hit for proj_{idx}")


if __name__ == "__main__":
    unittest.main()
