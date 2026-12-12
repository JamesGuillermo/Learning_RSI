"""v0.8.5 Phase 1 regression tests: pre-eval snapshot backups, side-effect guard, and timeout cleanup."""

from __future__ import annotations

import hashlib
from pathlib import Path
import sys
import tempfile
import unittest

try:
    from tests._test_isolation import IsolatedCRSITestCase
except ImportError:
    from _test_isolation import IsolatedCRSITestCase
from unittest.mock import patch

from crsi_kit.controller_store import has_active_controller_session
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


class TestV085Phase1SnapshotOrdering(IsolatedCRSITestCase):
    def test_a_baseline_evaluator_modifying_or_deleting_target_fails_closed_and_restores(self) -> None:
        """Test A: baseline evaluator mutating or deleting a target fails closed, restores original, and preserves prior snapshot on replace."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ctrl = root / "ctrl"
            proj = root / "MutateProj"
            (proj / "eval_suite").mkdir(parents=True)
            app = proj / "app.py"
            original_text = "VALUE = 42\n"
            app.write_text(original_text, encoding="utf-8")
            original_hash = _sha256(app)

            # A1: Full baseline evaluator modifies declared target
            mut_eval = proj / "eval_suite" / "mutate_eval.py"
            mut_eval.write_text(
                "import json, pathlib\n"
                "pathlib.Path('app.py').write_text('VALUE = 999  # poisoned\\n', encoding='utf-8')\n"
                "print(json.dumps({'score': 1.0, 'summary': 'mutated'}))\n",
                encoding="utf-8",
            )
            mut_cmd = f'"{sys.executable}" eval_suite/mutate_eval.py'

            with self.assertRaises(RuntimeError):
                snapshot_baseline(proj, ["app.py"], mut_cmd, controller_dir=ctrl, legacy_eval=True)

            self.assertEqual(app.read_text(encoding="utf-8"), original_text)
            self.assertEqual(_sha256(app), original_hash)
            self.assertFalse((proj / STATE_FILENAME).exists())
            self.assertFalse((proj / BACKUP_DIRNAME).exists())
            self.assertFalse(has_active_controller_session(proj, "snapshot", controller_dir=ctrl))
            self.assertFalse(get_snapshot_status(proj, controller_dir=ctrl)["active"])

            # A2: Fast baseline evaluator modifies declared target -> full eval must NOT run
            full_marker = proj / "full_ran.marker"
            clean_full = proj / "eval_suite" / "clean_full.py"
            clean_full.write_text(
                "import json, pathlib\n"
                "pathlib.Path('full_ran.marker').write_text('ran', encoding='utf-8')\n"
                "print(json.dumps({'score': 1.0, 'summary': 'ok'}))\n",
                encoding="utf-8",
            )
            clean_full_cmd = f'"{sys.executable}" eval_suite/clean_full.py'

            with self.assertRaises(RuntimeError):
                snapshot_baseline(
                    proj,
                    ["app.py"],
                    clean_full_cmd,
                    fast_eval_cmd=mut_cmd,
                    controller_dir=ctrl,
                    legacy_eval=True,
                )

            self.assertFalse(full_marker.exists(), "Full evaluator must not run after fast baseline mutates a target")
            self.assertEqual(_sha256(app), original_hash)
            self.assertFalse((proj / STATE_FILENAME).exists())
            self.assertFalse((proj / BACKUP_DIRNAME).exists())
            self.assertFalse(has_active_controller_session(proj, "snapshot", controller_dir=ctrl))

            # A3: Baseline evaluator deletes declared target -> fails closed and restores file
            del_eval = proj / "eval_suite" / "delete_eval.py"
            del_eval.write_text(
                "import json, pathlib\n"
                "pathlib.Path('app.py').unlink()\n"
                "print(json.dumps({'score': 1.0}))\n",
                encoding="utf-8",
            )
            del_cmd = f'"{sys.executable}" eval_suite/delete_eval.py'

            with self.assertRaises(RuntimeError):
                snapshot_baseline(proj, ["app.py"], del_cmd, controller_dir=ctrl, legacy_eval=True)

            self.assertTrue(app.is_file())
            self.assertEqual(_sha256(app), original_hash)
            self.assertFalse((proj / STATE_FILENAME).exists())
            self.assertFalse((proj / BACKUP_DIRNAME).exists())
            self.assertFalse(has_active_controller_session(proj, "snapshot", controller_dir=ctrl))

            # A4: replace=True with failing mutating baseline must NOT destroy an existing valid snapshot
            safe_eval = proj / "eval_suite" / "safe_eval.py"
            safe_eval.write_text(
                "import json\nprint(json.dumps({'score': 0.5, 'summary': 'safe'}))\n",
                encoding="utf-8",
            )
            safe_cmd = f'"{sys.executable}" eval_suite/safe_eval.py'
            snapshot_baseline(proj, ["app.py"], safe_cmd, controller_dir=ctrl, legacy_eval=True)
            self.assertTrue(get_snapshot_status(proj, controller_dir=ctrl)["controller_verified"])

            with self.assertRaises(RuntimeError):
                snapshot_baseline(proj, ["app.py"], mut_cmd, replace=True, controller_dir=ctrl, legacy_eval=True)

            self.assertEqual(_sha256(app), original_hash)
            st_after = get_snapshot_status(proj, controller_dir=ctrl)
            self.assertTrue(st_after["active"])
            self.assertTrue(st_after["controller_verified"])
            aborted = abort_snapshot(proj, controller_dir=ctrl)
            self.assertTrue(aborted["aborted"])
            self.assertEqual(_sha256(app), original_hash)

    def test_b_baseline_evaluator_errors_and_tdd_failing_baseline(self) -> None:
        """Test B: crashing/mutating error baseline fails closed; clean non-zero TDD baseline stays supported."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ctrl = root / "ctrl"
            proj = root / "ErrorProj"
            (proj / "eval_suite").mkdir(parents=True)
            app = proj / "app.py"
            original_text = "BUGGY = True\n"
            app.write_text(original_text, encoding="utf-8")
            original_hash = _sha256(app)

            # B1: Evaluator mutates target AND exits non-zero -> fails closed + restores target
            err_mut = proj / "eval_suite" / "err_mut.py"
            err_mut.write_text(
                "import pathlib, sys\n"
                "pathlib.Path('app.py').write_text('CORRUPTED = True\\n', encoding='utf-8')\n"
                "sys.exit(1)\n",
                encoding="utf-8",
            )
            with self.assertRaises(RuntimeError):
                snapshot_baseline(proj, ["app.py"], f'"{sys.executable}" eval_suite/err_mut.py', controller_dir=ctrl, legacy_eval=True)

            self.assertEqual(_sha256(app), original_hash)
            self.assertFalse((proj / STATE_FILENAME).exists())
            self.assertFalse((proj / BACKUP_DIRNAME).exists())
            self.assertFalse(has_active_controller_session(proj, "snapshot", controller_dir=ctrl))

            # B2: Unexpected interruption / exception mid-baseline after target mutation -> restores & leaves no state
            def _interrupting_eval(*_args, **_kwargs):
                app.write_text("HALF_WRITTEN = True\n", encoding="utf-8")
                raise KeyboardInterrupt("simulated Ctrl+C during baseline eval")

            with patch("crsi_kit.loop_runner.run_evaluator", side_effect=_interrupting_eval):
                with self.assertRaises(KeyboardInterrupt):
                    snapshot_baseline(proj, ["app.py"], f'"{sys.executable}" -c "pass"', controller_dir=ctrl, legacy_eval=True)

            self.assertEqual(_sha256(app), original_hash)
            self.assertFalse((proj / STATE_FILENAME).exists())
            self.assertFalse((proj / BACKUP_DIRNAME).exists())
            self.assertFalse(has_active_controller_session(proj, "snapshot", controller_dir=ctrl))

            # B3: Legitimate failing TDD baseline (exit_code=1, score=0.0, target untouched) stays supported
            tdd_eval = proj / "eval_suite" / "tdd_eval.py"
            tdd_eval.write_text(
                "import json, pathlib, sys\n"
                "ok = 'BUGGY = False' in pathlib.Path('app.py').read_text(encoding='utf-8')\n"
                "print(json.dumps({'score': 1.0 if ok else 0.0, 'summary': 'pass' if ok else 'fail'}))\n"
                "sys.exit(0 if ok else 1)\n",
                encoding="utf-8",
            )
            tdd_cmd = f'"{sys.executable}" eval_suite/tdd_eval.py'
            st = snapshot_baseline(proj, ["app.py"], tdd_cmd, controller_dir=ctrl, legacy_eval=True)
            self.assertEqual(st["baseline_exit_code"], 1)
            self.assertEqual(st["baseline_score"], 0.0)
            self.assertEqual(_sha256(app), original_hash)

            app.write_text("BUGGY = False\n", encoding="utf-8")
            res = evaluate_and_select(
                proj,
                problem_id="TDD_FIX",
                model="TestModel",
                rationale="Fix buggy flag to pass failing baseline test",
                predicted_outcome="Score rises 0.0 -> 1.0",
                global_log=False,
                controller_dir=ctrl,
            )
            self.assertEqual(res["verdict"], "Accepted")
            self.assertEqual(res["candidate_score"], 1.0)

    def test_c_baseline_evaluator_timeout_fails_closed_and_restores(self) -> None:
        """Test C: baseline evaluator timeout fails closed, cleans up, and restores mutated targets."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ctrl = root / "ctrl"
            proj = root / "TimeoutProj"
            (proj / "eval_suite").mkdir(parents=True)
            app = proj / "app.py"
            original_text = "TIMEOUT_SAFE = 1\n"
            app.write_text(original_text, encoding="utf-8")
            original_hash = _sha256(app)

            # C1: Full baseline evaluator mutates target then hangs past timeout
            hang_mut = proj / "eval_suite" / "hang_mut.py"
            hang_mut.write_text(
                "import pathlib, time\n"
                "pathlib.Path('app.py').write_text('DIRTY_BEFORE_HANG = 1\\n', encoding='utf-8')\n"
                "time.sleep(5)\n",
                encoding="utf-8",
            )
            with self.assertRaises(RuntimeError):
                snapshot_baseline(
                    proj,
                    ["app.py"],
                    f'"{sys.executable}" eval_suite/hang_mut.py',
                    timeout=1,
                    controller_dir=ctrl,
                    legacy_eval=True,
                )

            self.assertEqual(_sha256(app), original_hash)
            self.assertFalse((proj / STATE_FILENAME).exists())
            self.assertFalse((proj / BACKUP_DIRNAME).exists())
            self.assertFalse(has_active_controller_session(proj, "snapshot", controller_dir=ctrl))

            # C2: Clean timeout without mutation also fails closed (invalid baseline)
            hang_clean = proj / "eval_suite" / "hang_clean.py"
            hang_clean.write_text("import time\ntime.sleep(5)\n", encoding="utf-8")
            with self.assertRaises(RuntimeError):
                snapshot_baseline(
                    proj,
                    ["app.py"],
                    f'"{sys.executable}" eval_suite/hang_clean.py',
                    timeout=1,
                    controller_dir=ctrl,
                    legacy_eval=True,
                )
            self.assertEqual(_sha256(app), original_hash)
            self.assertFalse((proj / STATE_FILENAME).exists())
            self.assertFalse((proj / BACKUP_DIRNAME).exists())
            self.assertFalse(has_active_controller_session(proj, "snapshot", controller_dir=ctrl))

            # C3: Fast baseline evaluator timeout fails closed before running full evaluator
            full_marker = proj / "full_after_fast_timeout.marker"
            ok_full = proj / "eval_suite" / "ok_full.py"
            ok_full.write_text(
                "import json, pathlib\n"
                "pathlib.Path('full_after_fast_timeout.marker').write_text('ran', encoding='utf-8')\n"
                "print(json.dumps({'score': 1.0}))\n",
                encoding="utf-8",
            )
            with self.assertRaises(RuntimeError):
                snapshot_baseline(
                    proj,
                    ["app.py"],
                    f'"{sys.executable}" eval_suite/ok_full.py',
                    fast_eval_cmd=f'"{sys.executable}" eval_suite/hang_clean.py',
                    fast_timeout=1,
                    controller_dir=ctrl,
                    legacy_eval=True,
                )
            self.assertFalse(full_marker.exists())
            self.assertFalse((proj / STATE_FILENAME).exists())
            self.assertFalse((proj / BACKUP_DIRNAME).exists())
            self.assertFalse(has_active_controller_session(proj, "snapshot", controller_dir=ctrl))

    def test_d_and_e_normal_baseline_and_rejected_candidate_recovery(self) -> None:
        """Tests D & E: normal baseline succeeds with matching backup hashes and rejected candidate restores exact original hash."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ctrl = root / "ctrl"
            proj = root / "NormalRecoveryProj"
            (proj / "eval_suite").mkdir(parents=True)
            app = proj / "app.py"
            original_text = "SCORE = 0.6\n"
            app.write_text(original_text, encoding="utf-8")
            original_hash = _sha256(app)

            ev = proj / "eval_suite" / "eval.py"
            ev.write_text(
                "import json, pathlib\n"
                "text = pathlib.Path('app.py').read_text(encoding='utf-8')\n"
                "score = 0.2 if 'BROKEN' in text else (0.9 if 'IMPROVED' in text else 0.6)\n"
                "print(json.dumps({'score': score, 'summary': f'score={score}'}))\n",
                encoding="utf-8",
            )
            ev_cmd = f'"{sys.executable}" eval_suite/eval.py'

            # Test D: Normal baseline
            state = snapshot_baseline(proj, ["app.py"], ev_cmd, controller_dir=ctrl, legacy_eval=True)
            self.assertEqual(state["baseline_score"], 0.6)
            self.assertEqual(state["baseline_exit_code"], 0)
            st = get_snapshot_status(proj, controller_dir=ctrl)
            self.assertTrue(st["active"])
            self.assertTrue(st["controller_verified"])
            ws_backup = Path(state["backups"]["app.py"])
            self.assertEqual(_sha256(ws_backup), original_hash)

            # Test E: Rejected candidate cycle restores exact original SHA-256
            app.write_text("SCORE = 'BROKEN'\n", encoding="utf-8")
            self.assertNotEqual(_sha256(app), original_hash)
            res_rej = evaluate_and_select(
                proj,
                problem_id="PHASE1_RECOVER",
                model="TestModel",
                rationale="Introduce regression to verify hash-exact rollback",
                predicted_outcome="Rejected and reverted",
                global_log=False,
                controller_dir=ctrl,
            )
            self.assertEqual(res_rej["verdict"], "Rejected")
            self.assertTrue(res_rej["reverted"])
            self.assertEqual(_sha256(app), original_hash)
            self.assertEqual(app.read_text(encoding="utf-8"), original_text)
            self.assertFalse(get_snapshot_status(proj, controller_dir=ctrl)["active"])
            self.assertFalse(has_active_controller_session(proj, "snapshot", controller_dir=ctrl))

            # Follow-up normal accepted cycle still works cleanly
            snapshot_baseline(proj, ["app.py"], ev_cmd, controller_dir=ctrl, legacy_eval=True)
            app.write_text("SCORE = 'IMPROVED'\n", encoding="utf-8")
            res_acc = evaluate_and_select(
                proj,
                problem_id="PHASE1_RECOVER",
                model="TestModel",
                rationale="Apply valid improvement after rollback",
                predicted_outcome="Accepted at 0.9",
                global_log=False,
                controller_dir=ctrl,
            )
            self.assertEqual(res_acc["verdict"], "Accepted")
            self.assertEqual(res_acc["candidate_score"], 0.9)


if __name__ == "__main__":
    unittest.main()
