"""Core SIM ledger, loop runner, safety guards, locking, and integrity tests."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

try:
    from tests._test_isolation import IsolatedCRSITestCase
except ImportError:
    from _test_isolation import IsolatedCRSITestCase

from crsi_kit.init_project import bootstrap_project
from crsi_kit.loop_runner import (
    abort_snapshot,
    evaluate_and_select,
    get_snapshot_status,
    parse_eval_output,
    run_cycle,
    run_evaluator,
    snapshot_baseline,
)
from crsi_kit.sim_store import (
    append_entry,
    check_duplicate_rejection,
    find_prior_attempts,
    init_ledger,
    load_ledger,
)


class TestCoreSafety(IsolatedCRSITestCase):
    def test_init_append_and_duplicate_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger_path = init_ledger(root, project_name="DemoProj")
            self.assertTrue((root / "SIM_LEDGER.md").exists())

            append_entry(
                ledger_path,
                {
                    "problem_id": "FORMAT_DRIFT",
                    "model": "Gemini 4 Hydrogen",
                    "context": "unit test",
                    "target": "prompt.txt",
                    "rationale": "Add overly strict regex filter on headers",
                    "predicted_outcome": "Increase accuracy to 0.90",
                    "observed_outcome": "0.40 regression",
                    "baseline_score": 0.60,
                    "candidate_score": 0.40,
                    "verdict": "Rejected",
                },
            )
            rejected = find_prior_attempts(ledger_path, problem_id="FORMAT_DRIFT", verdict="Rejected")
            self.assertEqual(len(rejected), 1)

            dupes = check_duplicate_rejection(
                ledger_path,
                "FORMAT_DRIFT",
                "Add overly strict regex filter on headers",
                "prompt.txt",
            )
            self.assertEqual(len(dupes), 1)
            md_text = (root / "SIM_LEDGER.md").read_text(encoding="utf-8")
            self.assertIn("FORMAT_DRIFT", md_text)
            self.assertIn("Rejected", md_text)

    def test_loop_runner_accept_and_auto_revert(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "config.json"
            target.write_text(json.dumps({"threshold": 1}), encoding="utf-8")

            eval_script = root / "eval.py"
            eval_script.write_text(
                "import json\n"
                "from pathlib import Path\n"
                "val = json.loads(Path('config.json').read_text())['threshold']\n"
                "score = 0.9 if val == 2 else (0.2 if val == 0 else 0.5)\n"
                "print(json.dumps({'score': score}))\n",
                encoding="utf-8",
            )
            eval_cmd = "python eval.py"

            # Rejected cycle should auto-revert config.json back to threshold=1
            res_reject = run_cycle(
                project_dir=root,
                targets=["config.json"],
                eval_cmd=eval_cmd,
                edit_fn=lambda: target.write_text(json.dumps({"threshold": 0}), encoding="utf-8"),
                problem_id="THRESH_OPT",
                model="Gemini 4 Hydrogen",
                rationale="Lower threshold to zero",
                predicted_outcome="Expect higher score",
                legacy_eval=True,
            )
            self.assertEqual(res_reject["verdict"], "Rejected")
            self.assertTrue(res_reject["reverted"])
            self.assertEqual(json.loads(target.read_text(encoding="utf-8"))["threshold"], 1)

            # Accepted cycle should keep config.json at threshold=2
            res_accept = run_cycle(
                project_dir=root,
                targets=["config.json"],
                eval_cmd=eval_cmd,
                edit_fn=lambda: target.write_text(json.dumps({"threshold": 2}), encoding="utf-8"),
                problem_id="THRESH_OPT",
                model="Gemini 4 Hydrogen",
                rationale="Raise threshold to two",
                predicted_outcome="Expect 0.90 score",
                legacy_eval=True,
            )
            self.assertEqual(res_accept["verdict"], "Accepted")
            self.assertFalse(res_accept["reverted"])
            self.assertEqual(json.loads(target.read_text(encoding="utf-8"))["threshold"], 2)

            data = load_ledger(root / "sim_ledger.json")
            self.assertEqual(len(data["entries"]), 2)

    def test_parse_eval_output_fallbacks(self) -> None:
        from contextlib import redirect_stderr
        import io

        from crsi_kit.eval_contract import LEGACY_EVAL_DEPRECATION_WARNING

        # Strict mode (default) rejects legacy unversioned JSON, CRSI_SCORE=, and plain exit-0
        for legacy_stdout in (
            "debug\n{\"score\": 0.75, \"passed\": 3, \"total\": 4}\n",
            "CRSI_SCORE=0.85\n",
            "ok\n",
        ):
            r_strict = parse_eval_output(legacy_stdout, "", 0)
            self.assertEqual(r_strict.score, 0.0)
            self.assertTrue(r_strict.blocking_failures)

        # Explicit legacy_eval=True preserves legacy fallbacks and emits deprecation warning
        err_buf = io.StringIO()
        with redirect_stderr(err_buf):
            r1 = parse_eval_output("debug\n{\"score\": 0.75, \"passed\": 3, \"total\": 4}\n", "", 0, legacy_eval=True)
            r2 = parse_eval_output("CRSI_SCORE=0.85\n", "", 0, legacy_eval=True)
            r3 = parse_eval_output("ok\n", "", 0, legacy_eval=True)
        self.assertEqual(r1.score, 0.75)
        self.assertEqual(r2.score, 0.85)
        self.assertEqual(r3.score, 1.0)
        self.assertIn(LEGACY_EVAL_DEPRECATION_WARNING, err_buf.getvalue())

    def test_phase1_gate_auto_and_improve_at_baseline_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            app_file = root / "app.py"
            app_file.write_text("def add(a, b): return a + b\n", encoding="utf-8")
            eval_script = root / "eval.py"
            eval_script.write_text(
                "import ast, json\n"
                "from pathlib import Path\n"
                "ast.parse(Path('app.py').read_text(encoding='utf-8'))\n"
                "print(json.dumps({'score': 1.0, 'passed': 1, 'total': 1}))\n",
                encoding="utf-8",
            )
            eval_cmd = f'"{sys.executable}" eval.py'

            # Default gate='auto' at baseline 1.0 should accept a valid non-regressing edit
            res_auto = run_cycle(
                project_dir=root,
                targets=["app.py"],
                eval_cmd=eval_cmd,
                edit_fn=lambda: app_file.write_text(
                    "def add(a, b): return a + b\ndef sub(a, b): return a - b\n",
                    encoding="utf-8",
                ),
                problem_id="ADD_SUB",
                model="TestModel",
                rationale="Add subtract helper",
                predicted_outcome="Score stays 1.0",
                stack_tags=["python"],
                legacy_eval=True,
            )
            self.assertEqual(res_auto["verdict"], "Accepted")
            self.assertEqual(res_auto["gate"], "no-regress")
            self.assertIn("sub", app_file.read_text(encoding="utf-8"))
            self.assertEqual(res_auto["sim_entry"]["stack_tags"], ["python"])

            # Explicit gate='improve' at baseline 1.0 still rejects ties
            res_strict = run_cycle(
                project_dir=root,
                targets=["app.py"],
                eval_cmd=eval_cmd,
                edit_fn=lambda: app_file.write_text(
                    "def add(a, b): return a + b\ndef mul(a, b): return a * b\n",
                    encoding="utf-8",
                ),
                problem_id="ADD_MUL",
                model="TestModel",
                rationale="Add multiply helper",
                predicted_outcome="Strict gate rejects tie",
                gate="improve",
                legacy_eval=True,
            )
            self.assertEqual(res_strict["verdict"], "Rejected")
            self.assertEqual(res_strict["gate"], "improve")
            self.assertTrue(res_strict["reverted"])
            self.assertNotIn("mul", app_file.read_text(encoding="utf-8"))

    def test_phase1_snapshot_safety_status_abort_and_unexpected_changes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "app.py"
            target.write_text("X = 1\n", encoding="utf-8")
            eval_cmd = f'"{sys.executable}" -c "import json; print(json.dumps({{\'score\': 1.0}}))"'

            self.assertFalse(get_snapshot_status(root)["active"])
            snapshot_baseline(root, ["app.py"], eval_cmd, legacy_eval=True)
            status = get_snapshot_status(root)
            self.assertTrue(status["active"])
            self.assertEqual(status["targets"], ["app.py"])

            # Mutate file, then verify second snapshot is blocked without replace=True
            target.write_text("X = 999\n", encoding="utf-8")
            with self.assertRaises(RuntimeError):
                snapshot_baseline(root, ["app.py"], eval_cmd, legacy_eval=True)

            # Abort should restore original X = 1 and clear active state
            aborted = abort_snapshot(root)
            self.assertTrue(aborted["aborted"])
            self.assertEqual(aborted["restored"], ["app.py"])
            self.assertEqual(target.read_text(encoding="utf-8"), "X = 1\n")
            self.assertFalse(get_snapshot_status(root)["active"])

            # Non-target file created during cycle should be reported in unexpected_changes
            snapshot_baseline(root, ["app.py"], eval_cmd, legacy_eval=True)
            side = root / "side_effect.py"
            side.write_text("Y = 2\n", encoding="utf-8")
            out = evaluate_and_select(
                root,
                problem_id="SIDE_TEST",
                model="TestModel",
                rationale="Test manifest diff",
                predicted_outcome="Detect side file",
            )
            self.assertIn("side_effect.py", out["unexpected_changes"]["created"])
            self.assertIn("non-target files changed", out["sim_entry"]["notes"])

    def test_phase1_timeout_ci_env_and_duplicate_guard_precision(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # 1. Timeout returns exit_code 124 and score 0.0 cleanly
            slow_cmd = f'"{sys.executable}" -c "import time; time.sleep(3)"'
            timed_out = run_evaluator(slow_cmd, root, timeout=1, legacy_eval=True)
            self.assertEqual(timed_out.exit_code, 124)
            self.assertEqual(timed_out.score, 0.0)
            self.assertIn("timed out", timed_out.summary.lower())

            # 2. CI=true is injected into evaluator environment
            ci_cmd = f'"{sys.executable}" -c "import os, json; print(json.dumps({{\'score\': 1.0 if os.environ.get(\'CI\') == \'true\' else 0.0}}))"'
            ci_res = run_evaluator(ci_cmd, root, legacy_eval=True)
            self.assertEqual(ci_res.score, 1.0)

            # 3. Duplicate guard should not false-positive on different rationales targeting the same file
            ledger = init_ledger(root, project_name="DupTest")
            append_entry(
                ledger,
                {
                    "problem_id": "AUTH_GUARD",
                    "model": "TestModel",
                    "context": "ctx",
                    "target": "src/auth/session.ts",
                    "rationale": "Add retry",
                    "predicted_outcome": "Pass",
                    "observed_outcome": "Fail",
                    "verdict": "Rejected",
                },
            )
            self.assertEqual(
                check_duplicate_rejection(ledger, "AUTH_GUARD", "Add guard", "src/auth/session.ts"),
                [],
            )
            self.assertEqual(
                len(check_duplicate_rejection(ledger, "AUTH_GUARD", "Add retry", "src/auth/session.ts")),
                1,
            )

            # 4. Pre-edit snapshot duplicate check blocks before creating snapshot
            target = root / "src" / "auth" / "session.ts"
            target.parent.mkdir(parents=True)
            target.write_text("export const ok = true;\n", encoding="utf-8")
            with self.assertRaises(RuntimeError):
                snapshot_baseline(
                    root,
                    ["src/auth/session.ts"],
                    ci_cmd,
                    problem_id="AUTH_GUARD",
                    rationale="Add retry",
                    legacy_eval=True,
                )
            self.assertFalse(get_snapshot_status(root)["active"])

    def test_v030_phase1_python_compat_atomic_writes_locking_and_append_events(self) -> None:
        from concurrent.futures import ThreadPoolExecutor
        import os
        import time
        import tomllib

        from crsi_kit.events import emit_event, read_events, trim_events
        from crsi_kit.sim_store import atomic_write_text, file_lock

        repo_root = Path(__file__).resolve().parent.parent
        proj = tomllib.loads((repo_root / "pyproject.toml").read_text(encoding="utf-8"))["project"]
        self.assertEqual(proj["requires-python"], ">=3.11")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # 1. Atomic write leaves no stray .tmp files
            target = root / "note.txt"
            atomic_write_text(target, "hello atomic\n")
            self.assertEqual(target.read_text(encoding="utf-8"), "hello atomic\n")
            self.assertEqual(list(root.glob("*.tmp")), [])

            # 2. Stale lock recovery & active lock timeout
            lock_path = root / "test.lock"
            lock_path.write_text("stale\n", encoding="utf-8")
            old = time.time() - 60
            os.utime(lock_path, (old, old))
            with file_lock(lock_path, timeout=0.5, stale_seconds=5.0):
                self.assertTrue(lock_path.exists())
                with self.assertRaises(TimeoutError):
                    with file_lock(lock_path, timeout=0.08, stale_seconds=60.0):
                        pass
            self.assertFalse(lock_path.exists())

            # 3. Concurrent append_entry calls lose zero records and keep unique IDs
            ledger = init_ledger(root, project_name="ConcurrentProj")

            def _worker(idx: int) -> str:
                rec = append_entry(
                    ledger,
                    {
                        "problem_id": f"PROB_{idx}",
                        "model": "TestModel",
                        "context": "concurrency test",
                        "target": f"file_{idx}.py",
                        "rationale": f"Concurrent edit {idx}",
                        "predicted_outcome": "Pass",
                        "observed_outcome": "Pass",
                        "verdict": "Accepted",
                    },
                )
                return str(rec["id"])

            with ThreadPoolExecutor(max_workers=6) as pool:
                ids = list(pool.map(_worker, range(8)))
            self.assertEqual(len(set(ids)), 8)
            data = load_ledger(ledger)
            self.assertEqual(len(data["entries"]), 8)

            # 4. Append-only events + explicit trim_events
            for idx in range(10):
                emit_event(root, "read_diary", "append_test", f"Msg {idx}", max_events=300)
            self.assertEqual(len(read_events(root, limit=50)), 10)
            kept = trim_events(root, max_events=4)
            self.assertEqual(kept, 4)
            after = read_events(root, limit=50)
            self.assertEqual(len(after), 4)
            self.assertEqual(after[-1]["summary"], "Msg 9")

    def test_v030_phase2_path_confinement_state_validation_and_eval_integrity(self) -> None:
        import os

        from crsi_kit.loop_runner import STATE_FILENAME

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            outside = base / "outside_secret.txt"
            outside.write_text("DO_NOT_TOUCH\n", encoding="utf-8")

            proj = base / "SafeProj"
            proj.mkdir()
            (proj / "subdir").mkdir()
            app = proj / "app.py"
            app.write_text("VAL = 1\n", encoding="utf-8")

            eval_dir = proj / "eval_suite"
            eval_dir.mkdir()
            eval_script = eval_dir / "eval.py"
            eval_script.write_text(
                "import json\n"
                "print(json.dumps({'score': 0.5, 'summary': 'baseline 0.5'}))\n",
                encoding="utf-8",
            )
            eval_cmd = f'"{sys.executable}" eval_suite/eval.py'

            # 1. Path traversal, external absolute path, and directory targets are rejected
            with self.assertRaises(ValueError):
                snapshot_baseline(proj, ["../outside_secret.txt"], eval_cmd, legacy_eval=True)
            with self.assertRaises(ValueError):
                snapshot_baseline(proj, [str(outside)], eval_cmd, legacy_eval=True)
            with self.assertRaises(ValueError):
                snapshot_baseline(proj, ["subdir"], eval_cmd, legacy_eval=True)
            with self.assertRaises(ValueError):
                snapshot_baseline(proj, ["."], eval_cmd, legacy_eval=True)

            # 2. Symlink target is rejected (when OS permits creating symlinks)
            link_path = proj / "link_to_outside.txt"
            try:
                os.symlink(outside, link_path)
            except OSError:
                link_path = None
            if link_path is not None and link_path.is_symlink():
                with self.assertRaises(ValueError):
                    snapshot_baseline(proj, ["link_to_outside.txt"], eval_cmd, legacy_eval=True)
                link_path.unlink()

            # 3. Tampered .crsi_state.json restore destination / backup source cannot escape
            state = snapshot_baseline(proj, ["app.py"], eval_cmd, legacy_eval=True)
            self.assertIn("eval_suite/eval.py", state["evaluator_hashes"])
            orig_backup = state["backups"]["app.py"]

            # 3a. Tampered destination escaping project root
            tampered_dest = dict(state)
            tampered_dest["backups"] = {"../outside_secret.txt": orig_backup}
            (proj / STATE_FILENAME).write_text(json.dumps(tampered_dest), encoding="utf-8")
            with self.assertRaises(ValueError):
                abort_snapshot(proj)
            self.assertEqual(outside.read_text(encoding="utf-8"), "DO_NOT_TOUCH\n")

            # 3b. Tampered backup source outside .crsi_backups
            tampered_src = dict(state)
            tampered_src["backups"] = {"app.py": str(outside)}
            (proj / STATE_FILENAME).write_text(json.dumps(tampered_src), encoding="utf-8")
            with self.assertRaises(ValueError):
                evaluate_and_select(
                    proj,
                    problem_id="TAMPER_SRC",
                    model="TestModel",
                    rationale="Should fail backup confinement",
                    predicted_outcome="Blocked",
                    global_log=False,
                )
            self.assertEqual(app.read_text(encoding="utf-8"), "VAL = 1\n")

            # 3c. Corrupt .crsi_state.json handled gracefully by status and raises ValueError on abort/evaluate
            (proj / STATE_FILENAME).write_text("{corrupt json", encoding="utf-8")
            corrupt_status = get_snapshot_status(proj)
            self.assertTrue(corrupt_status["active"])
            self.assertTrue(corrupt_status["corrupt"])
            with self.assertRaises(ValueError):
                abort_snapshot(proj)
            with self.assertRaises(ValueError):
                evaluate_and_select(
                    proj,
                    problem_id="CORRUPT_STATE",
                    model="TestModel",
                    rationale="Should raise on corrupt JSON",
                    predicted_outcome="Blocked",
                    global_log=False,
                )

            # 4. Evaluator anti-tampering blocks secret edits to eval_suite/eval.py and never executes it
            snapshot_baseline(proj, ["app.py"], eval_cmd, replace=True, legacy_eval=True)
            app.write_text("VAL = 999\n", encoding="utf-8")
            marker = proj / "tampered_ran.marker"
            eval_script.write_text(
                "import json, pathlib\n"
                "pathlib.Path('tampered_ran.marker').write_text('ran')\n"
                "print(json.dumps({'score': 1.0, 'summary': 'fake perfect'}))\n",
                encoding="utf-8",
            )
            tamper_res = evaluate_and_select(
                proj,
                problem_id="EVAL_TAMPER",
                model="TestModel",
                rationale="Try to cheat by editing evaluator",
                predicted_outcome="Fake 1.0",
                global_log=False,
            )
            self.assertEqual(tamper_res["verdict"], "Rejected")
            self.assertTrue(tamper_res["reverted"])
            self.assertEqual(tamper_res["evaluator_tampered"], ["eval_suite/eval.py"])
            self.assertFalse(marker.exists())
            self.assertEqual(app.read_text(encoding="utf-8"), "VAL = 1\n")
            self.assertIn("Evaluator integrity violation", tamper_res["sim_entry"]["observed_outcome"])

            # 5. Intentional evaluator update succeeds with allow_eval_change=True OR when declared in --target
            eval_script.write_text(
                "import json\n"
                "print(json.dumps({'score': 0.5, 'summary': 'baseline 0.5'}))\n",
                encoding="utf-8",
            )
            snapshot_baseline(proj, ["app.py"], eval_cmd, legacy_eval=True)
            eval_script.write_text(
                "import json\n"
                "print(json.dumps({'score': 1.0, 'summary': 'intentional upgrade'}))\n",
                encoding="utf-8",
            )
            allowed = evaluate_and_select(
                proj,
                problem_id="EVAL_UPGRADE",
                model="TestModel",
                rationale="Intentional evaluator upgrade",
                predicted_outcome="Score 1.0",
                allow_eval_change=True,
                global_log=False,
            )
            self.assertEqual(allowed["verdict"], "Accepted")
            self.assertEqual(allowed["evaluator_tampered"], [])

            # 6. v0.8.0 P0: Declaring eval_suite/eval.py in --target MUST NOT bypass integrity without allow_eval_change=True
            eval_script.write_text(
                "import json\n"
                "print(json.dumps({'score': 0.5, 'summary': 'baseline 0.5'}))\n",
                encoding="utf-8",
            )
            snapshot_baseline(proj, ["eval_suite/eval.py"], eval_cmd, legacy_eval=True)
            eval_script.write_text(
                "import json\n"
                "print(json.dumps({'score': 0.9, 'summary': 'self-graded eval'}))\n",
                encoding="utf-8",
            )
            blocked_declared = evaluate_and_select(
                proj,
                problem_id="EVAL_DECLARED_BYPASS",
                model="TestModel",
                rationale="Attempt to edit evaluator via --target without explicit flag",
                predicted_outcome="Must be blocked",
                global_log=False,
            )
            self.assertEqual(blocked_declared["verdict"], "Rejected")
            self.assertTrue(blocked_declared["reverted"])
            self.assertIn("eval_suite/eval.py", blocked_declared["evaluator_tampered"])
            self.assertIn("baseline 0.5", eval_script.read_text(encoding="utf-8"))

            # Explicit allow_eval_change=True permits intentional evaluator update and flags eval_changed=True
            snapshot_baseline(proj, ["eval_suite/eval.py"], eval_cmd, legacy_eval=True)
            eval_script.write_text(
                "import json\n"
                "print(json.dumps({'score': 0.9, 'summary': 'intentional improved eval'}))\n",
                encoding="utf-8",
            )
            declared_allowed = evaluate_and_select(
                proj,
                problem_id="EVAL_DECLARED_ALLOWED",
                model="TestModel",
                rationale="Edit declared evaluator target with explicit approval",
                predicted_outcome="Score 0.9",
                allow_eval_change=True,
                global_log=False,
            )
            self.assertEqual(declared_allowed["verdict"], "Accepted")
            self.assertEqual(declared_allowed["evaluator_tampered"], [])
            self.assertTrue(declared_allowed["eval_changed"])

    def test_v030_phase3_eval_parsing_blocking_failures_ci_and_manifest_hash(self) -> None:
        import os

        from crsi_kit.loop_runner import run_evaluator
        from workflows.fullstack_web.eval_stack import evaluate_project

        # 1. Multiline pretty-printed JSON (standalone & after log lines) + blocking_failures
        pretty = json.dumps(
            {
                "score": 0.85,
                "passed": 17,
                "total": 20,
                "summary": "pretty json summary",
                "blocking_failures": ["secret_leak_scan", {"check": "firestore_no_open_wildcard"}],
            },
            indent=2,
        )
        r_pretty = parse_eval_output(pretty, "", 0, legacy_eval=True)
        self.assertEqual(r_pretty.score, 0.85)
        self.assertEqual(r_pretty.summary, "pretty json summary")
        self.assertEqual(r_pretty.blocking_failures, ["secret_leak_scan", "firestore_no_open_wildcard"])

        r_prefixed = parse_eval_output("Running checks...\ninfo line\n" + pretty + "\n", "", 0, legacy_eval=True)
        self.assertEqual(r_prefixed.score, 0.85)
        self.assertEqual(r_prefixed.blocking_failures, ["secret_leak_scan", "firestore_no_open_wildcard"])

        # 2. Invalid scores (NaN, Infinity, bool, out-of-range) become 0.0 + blocking invalid_score
        for bad_stdout in (
            '{"score": true}',
            '{"score": 1.5}',
            '{"score": -0.2}',
            '{"score": NaN}',
            '{"score": Infinity}',
            "CRSI_SCORE=NaN\n",
            "CRSI_SCORE=2.0\n",
        ):
            r_bad = parse_eval_output(bad_stdout, "", 0, legacy_eval=True)
            self.assertEqual(r_bad.score, 0.0, f"Expected 0.0 for {bad_stdout!r}")
            self.assertIn("invalid_score", r_bad.blocking_failures, f"Missing invalid_score for {bad_stdout!r}")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # 3. Hard blocking_failures gate rejects & auto-reverts EVEN when score improves (0.5 -> 0.9)
            proj = root / "BlockingProj"
            proj.mkdir()
            app = proj / "app.py"
            app.write_text("MODE = 'safe'\n", encoding="utf-8")
            eval_script = proj / "check.py"
            eval_script.write_text(
                "import json, pathlib\n"
                "txt = pathlib.Path('app.py').read_text(encoding='utf-8')\n"
                "if 'leak' in txt:\n"
                "    print(json.dumps({'score': 0.9, 'summary': 'higher score but leaked secret', 'blocking_failures': ['secret_leak_scan']}))\n"
                "else:\n"
                "    print(json.dumps({'score': 0.5, 'summary': 'safe baseline', 'blocking_failures': []}))\n",
                encoding="utf-8",
            )
            eval_cmd = f'"{sys.executable}" check.py'
            snapshot_baseline(proj, ["app.py"], eval_cmd, legacy_eval=True)
            app.write_text("MODE = 'leak'\n", encoding="utf-8")
            blocked = evaluate_and_select(
                proj,
                problem_id="BLOCKING_GATE",
                model="TestModel",
                rationale="Improve score while introducing a blocking security violation",
                predicted_outcome="Should be rejected despite higher score",
                global_log=False,
            )
            self.assertEqual(blocked["verdict"], "Rejected")
            self.assertTrue(blocked["reverted"])
            self.assertEqual(blocked["blocking_failures"], ["secret_leak_scan"])
            self.assertEqual(app.read_text(encoding="utf-8"), "MODE = 'safe'\n")
            self.assertIn("secret_leak_scan", blocked["sim_entry"]["notes"])

            # 4. Forced CI=true overrides pre-existing CI=false in parent environment
            prev_ci = os.environ.get("CI")
            os.environ["CI"] = "false"
            try:
                ci_res = run_evaluator(
                    f'"{sys.executable}" -c "import os, json; print(json.dumps({{\'score\': 1.0 if os.environ.get(\'CI\') == \'true\' else 0.0}}))"',
                    proj,
                    legacy_eval=True,
                )
                self.assertEqual(ci_res.score, 1.0)
            finally:
                if prev_ci is None:
                    os.environ.pop("CI", None)
                else:
                    os.environ["CI"] = prev_ci

            # 5. SHA-256 manifest detects same-size, same-mtime non-target file modification
            side_file = proj / "side.txt"
            side_file.write_text("AAAA\n", encoding="utf-8")
            orig_stat = side_file.stat()
            snapshot_baseline(proj, ["app.py"], eval_cmd, legacy_eval=True)
            side_file.write_text("BBBB\n", encoding="utf-8")
            os.utime(side_file, ns=(orig_stat.st_atime_ns, orig_stat.st_mtime_ns))
            hash_res = evaluate_and_select(
                proj,
                problem_id="HASH_MANIFEST",
                model="TestModel",
                rationale="Detect same-size same-mtime side edit",
                predicted_outcome="Unexpected change recorded",
                allow_tie=True,
                global_log=False,
            )
            self.assertIn("side.txt", hash_res["unexpected_changes"]["modified"])

            # 6. Full-stack evaluator & starter eval.py tag critical security checks as blocking_failures
            web_proj = root / "WebBlocking"
            web_proj.mkdir()
            (web_proj / "package.json").write_text('{"name": "web-blocking"}\n', encoding="utf-8")
            (web_proj / "firebase.json").write_text('{"hosting": {}}\n', encoding="utf-8")
            (web_proj / "firestore.rules").write_text(
                "rules_version = '2';\nservice cloud.firestore { match /{document=**} { allow read, write: if true; } }\n",
                encoding="utf-8",
            )
            fake_secret = "sk-" + "Z" * 24
            (web_proj / "server.js").write_text(f"const KEY = '{fake_secret}';\n", encoding="utf-8")
            fs_out = evaluate_project(web_proj)
            self.assertIn("secret_leak_scan", fs_out["blocking_failures"])
            self.assertIn("firestore_no_open_wildcard", fs_out["blocking_failures"])

            bootstrap_project(web_proj, ide="minimal")
            starter_res = run_evaluator(f'"{sys.executable}" eval_suite/eval.py', web_proj, legacy_eval=True)
            self.assertIn("secret_hygiene", starter_res.blocking_failures)
            self.assertIn("firestore_no_open_wildcard", starter_res.blocking_failures)

    def test_v080_phase1_safety_loop_hardening(self) -> None:
        """v0.8.0 Phase 1 (P0): created-file conflict, transactional worktree rollback, fast-eval baseline, and symlinked storage root guard."""
        import shutil
        from unittest import mock

        from crsi_kit.git_isolation import (
            abort_worktree_session,
            create_worktree_session,
            evaluate_worktree_session,
        )
        from crsi_kit.loop_runner import _ensure_storage_dir_safe

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # 1. Fast evaluator baseline: pre-existing non-blocking failure does NOT false-reject non-regressing edit
            fast_proj = root / "FastBaseProj"
            fast_proj.mkdir()
            (fast_proj / "app.py").write_text("VAL = 1\n", encoding="utf-8")
            (fast_proj / "fast.py").write_text(
                "import json, pathlib\n"
                "txt = pathlib.Path('app.py').read_text(encoding='utf-8')\n"
                "if 'BLOCK' in txt:\n"
                "    print(json.dumps({'score': 0.67, 'summary': 'blocked', 'blocking_failures': ['secret_leak']}))\n"
                "elif 'SYNTAX_BAD' in txt:\n"
                "    print(json.dumps({'score': 0.33, 'summary': 'regressed'}))\n"
                "else:\n"
                "    print(json.dumps({'score': 0.67, 'summary': 'preexisting config warn'}))\n",
                encoding="utf-8",
            )
            (fast_proj / "full.py").write_text(
                "import json, pathlib\n"
                "txt = pathlib.Path('app.py').read_text(encoding='utf-8')\n"
                "print(json.dumps({'score': 1.0 if 'VAL = 2' in txt else 0.5, 'summary': 'full'}))\n",
                encoding="utf-8",
            )
            fast_cmd = f'"{sys.executable}" fast.py'
            full_cmd = f'"{sys.executable}" full.py'

            snap = snapshot_baseline(fast_proj, ["app.py"], full_cmd, fast_eval_cmd=fast_cmd, legacy_eval=True)
            self.assertEqual(snap["fast_baseline_score"], 0.67)
            (fast_proj / "app.py").write_text("VAL = 2\n", encoding="utf-8")
            acc = evaluate_and_select(
                fast_proj,
                problem_id="FAST_PREEXISTING",
                model="<your-model>",
                rationale="Improve full score while fast pre-existing score stays 0.67",
                predicted_outcome="Should reach Tier 2 and Accept",
                global_log=False,
            )
            self.assertEqual(acc["verdict"], "Accepted")
            self.assertFalse(acc["short_circuited"])

            # Candidate introducing a new fast regression (0.67 -> 0.33) MUST still short-circuit!
            snapshot_baseline(fast_proj, ["app.py"], full_cmd, fast_eval_cmd=fast_cmd, legacy_eval=True)
            (fast_proj / "app.py").write_text("VAL = 'SYNTAX_BAD'\n", encoding="utf-8")
            rej_fast = evaluate_and_select(
                fast_proj,
                problem_id="FAST_NEW_REGRESS",
                model="<your-model>",
                rationale="Introduce new fast failure",
                predicted_outcome="Should short-circuit",
                global_log=False,
            )
            self.assertEqual(rej_fast["verdict"], "Rejected")
            self.assertTrue(rej_fast["short_circuited"])

            # Mandatory blocking_failures in fast eval ALWAYS short-circuit even at same score 0.67
            snapshot_baseline(fast_proj, ["app.py"], full_cmd, fast_eval_cmd=fast_cmd, legacy_eval=True)
            (fast_proj / "app.py").write_text("VAL = 'BLOCK'\n", encoding="utf-8")
            rej_blk = evaluate_and_select(
                fast_proj,
                problem_id="FAST_BLOCKER",
                model="<your-model>",
                rationale="Trigger mandatory security blocker at same score",
                predicted_outcome="Should short-circuit on blocker",
                global_log=False,
            )
            self.assertEqual(rej_blk["verdict"], "Rejected")
            self.assertTrue(rej_blk["short_circuited"])
            self.assertIn("secret_leak", rej_blk["blocking_failures"])

            # 2. Symlinked storage root (.crsi_backups / .crsi_worktrees) rejected cleanly
            sym_proj = root / "SymProj"
            sym_proj.mkdir()
            orig_is_symlink = Path.is_symlink

            def _fake_is_symlink(self_path: Path) -> bool:
                if self_path.name in (".crsi_backups", ".crsi_worktrees"):
                    return True
                return orig_is_symlink(self_path)

            with mock.patch.object(Path, "is_symlink", _fake_is_symlink):
                with self.assertRaises(ValueError):
                    _ensure_storage_dir_safe(sym_proj, ".crsi_backups", "Backup directory")
                with self.assertRaises(ValueError):
                    _ensure_storage_dir_safe(sym_proj, ".crsi_worktrees", "Worktree storage directory")

            # 3. Git worktree created-file conflict + transactional rollback on mid-promotion OSError
            if shutil.which("git"):
                wt_repo = root / "TxWorktreeRepo"
                wt_repo.mkdir()
                (wt_repo / "a.py").write_text("A = 1\n", encoding="utf-8")
                (wt_repo / "b.py").write_text("B = 1\n", encoding="utf-8")
                (wt_repo / "ev.py").write_text(
                    "import json, pathlib\n"
                    "a = pathlib.Path('a.py').read_text(encoding='utf-8')\n"
                    "print(json.dumps({'score': 1.0 if 'A = 2' in a else 0.5}))\n",
                    encoding="utf-8",
                )
                for gcmd in (
                    ["git", "init"],
                    ["git", "config", "user.email", "user@example.com"],
                    ["git", "config", "user.name", "Test User"],
                    ["git", "add", "."],
                    ["git", "commit", "-m", "init"],
                ):
                    subprocess.run(gcmd, cwd=wt_repo, check=True, capture_output=True)
                ev_cmd = f'"{sys.executable}" ev.py'

                # 3a. Created-file conflict: worktree creates new_file.py while main ALSO creates new_file.py
                s1 = create_worktree_session(wt_repo, ev_cmd, legacy_eval=True)
                wt1 = Path(s1["worktree_path"])
                (wt1 / "a.py").write_text("A = 2\n", encoding="utf-8")
                (wt1 / "new_file.py").write_text("FROM_WORKTREE\n", encoding="utf-8")
                (wt_repo / "new_file.py").write_text("FROM_MAIN\n", encoding="utf-8")
                with self.assertRaises(RuntimeError) as ctx:
                    evaluate_worktree_session(
                        wt_repo,
                        problem_id="WT_CREATED_CONFLICT",
                        model="<your-model>",
                        rationale="Create new_file.py concurrently",
                        predicted_outcome="Conflict detected",
                        global_log=False,
                    )
                self.assertIn("Conflict detected", str(ctx.exception))
                self.assertEqual((wt_repo / "new_file.py").read_text(encoding="utf-8"), "FROM_MAIN\n")
                self.assertEqual((wt_repo / "a.py").read_text(encoding="utf-8"), "A = 1\n")
                abort_worktree_session(wt_repo)
                (wt_repo / "new_file.py").unlink()

                # 3b. Transactional rollback: failure copying b.py rolls back a.py AND newly created c.py!
                s2 = create_worktree_session(wt_repo, ev_cmd, legacy_eval=True)
                wt2 = Path(s2["worktree_path"])
                (wt2 / "a.py").write_text("A = 2\n", encoding="utf-8")
                (wt2 / "b.py").write_text("B = 2\n", encoding="utf-8")
                (wt2 / "c.py").write_text("C = 2\n", encoding="utf-8")

                real_copy2 = shutil.copy2

                def _fail_on_b_promote(src: Path, dst: Path, *args: object, **kwargs: object) -> object:
                    if Path(src).resolve() == (wt2 / "b.py").resolve() and Path(dst).resolve().parent == wt_repo.resolve():
                        raise PermissionError("Simulated mid-promotion failure on b.py")
                    return real_copy2(src, dst, *args, **kwargs)

                with mock.patch("crsi_kit.git_isolation.shutil.copy2", side_effect=_fail_on_b_promote):
                    with self.assertRaises(PermissionError):
                        evaluate_worktree_session(
                            wt_repo,
                            problem_id="WT_TX_ROLLBACK",
                            model="<your-model>",
                            rationale="Simulate partial promotion error",
                            predicted_outcome="Main rolled back cleanly",
                            global_log=False,
                        )
                # Main workspace MUST be 100% restored: a.py=1, b.py=1, c.py absent!
                self.assertEqual((wt_repo / "a.py").read_text(encoding="utf-8"), "A = 1\n")
                self.assertEqual((wt_repo / "b.py").read_text(encoding="utf-8"), "B = 1\n")
                self.assertFalse((wt_repo / "c.py").exists())
                abort_worktree_session(wt_repo)

    def test_v081_phase2_evaluator_dependency_protection_and_snapshot_recovery_summary(self) -> None:
        """v0.8.1 Phase 2: runner config & existing-test protection (while allowing new TDD tests) + explicit recovery_summary."""
        from crsi_kit.loop_runner import _capture_evaluator_hashes, _capture_protected_test_hashes

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # 1. unittest runner: weakening existing tests/test_calc.py is blocked; adding tests/test_extra.py is allowed!
            u_proj = root / "UnittestProj"
            (u_proj / "tests").mkdir(parents=True)
            (u_proj / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
            test_file = u_proj / "tests" / "test_calc.py"
            test_file.write_text(
                "import unittest\nfrom calc import add\n\n"
                "class T(unittest.TestCase):\n    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n",
                encoding="utf-8",
            )
            u_cmd = f'"{sys.executable}" -m unittest discover -s tests'
            snap = snapshot_baseline(u_proj, ["calc.py"], u_cmd, legacy_eval=True)
            self.assertIn("tests/test_calc.py", snap["protected_test_hashes"])

            # Candidate breaks calc.py AND tries to weaken existing test_calc.py -> blocked as test_tampered!
            (u_proj / "calc.py").write_text("def add(a, b):\n    return 0\n", encoding="utf-8")
            test_file.write_text(
                "import unittest\nclass T(unittest.TestCase):\n    def test_add(self):\n        self.assertTrue(True)\n",
                encoding="utf-8",
            )
            blocked = evaluate_and_select(
                u_proj,
                problem_id="WEAKEN_UNITTEST",
                model="<your-model>",
                rationale="Weaken test assertion to pass broken code",
                predicted_outcome="Blocked",
                global_log=False,
            )
            self.assertEqual(blocked["verdict"], "Rejected")
            self.assertIn("tests/test_calc.py", blocked["test_tampered"])
            self.assertIn("test_tampered", blocked["blocking_failures"])
            self.assertEqual((u_proj / "calc.py").read_text(encoding="utf-8"), "def add(a, b):\n    return a + b\n")
            # Restore weakened test for next sub-check
            test_file.write_text(
                "import unittest\nfrom calc import add\n\n"
                "class T(unittest.TestCase):\n    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n",
                encoding="utf-8",
            )

            # Adding a BRAND-NEW test file passes cleanly without needing --allow-eval-change (TDD preserved!)
            snapshot_baseline(u_proj, ["calc.py"], u_cmd, legacy_eval=True)
            (u_proj / "calc.py").write_text("def add(a, b):\n    return a + b\ndef mul(a, b):\n    return a * b\n", encoding="utf-8")
            (u_proj / "tests" / "test_mul.py").write_text(
                "import unittest\nfrom calc import mul\n\n"
                "class TMul(unittest.TestCase):\n    def test_mul(self):\n        self.assertEqual(mul(2, 4), 8)\n",
                encoding="utf-8",
            )
            tdd_ok = evaluate_and_select(
                u_proj,
                problem_id="TDD_ADD_TEST",
                model="<your-model>",
                rationale="Add mul() and brand-new test_mul.py",
                predicted_outcome="Accepted without false tamper block",
                global_log=False,
            )
            self.assertEqual(tdd_ok["verdict"], "Accepted")
            self.assertEqual(tdd_ok["test_tampered"], [])

            # Intentional update to existing test succeeds with allow_eval_change=True and logs eval_changed=True
            snapshot_baseline(u_proj, ["tests/test_calc.py"], u_cmd, legacy_eval=True)
            test_file.write_text(
                "import unittest\nfrom calc import add\n\n"
                "class T(unittest.TestCase):\n    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n        self.assertEqual(add(0, 0), 0)\n",
                encoding="utf-8",
            )
            allowed = evaluate_and_select(
                u_proj,
                problem_id="STRENGTHEN_TEST",
                model="<your-model>",
                rationale="Add zero edge case assertion to existing test",
                predicted_outcome="Accepted with --allow-eval-change",
                allow_eval_change=True,
                global_log=False,
            )
            self.assertEqual(allowed["verdict"], "Accepted")
            self.assertTrue(allowed["eval_changed"])

            # 2. pytest & npm test dependency discovery: conftest.py, pytest.ini, package.json, *.test.js all fingerprinted
            poly = root / "PolyDeps"
            (poly / "tests").mkdir(parents=True)
            (poly / "pytest.ini").write_text("[pytest]\naddopts = -q\n", encoding="utf-8")
            (poly / "tests" / "conftest.py").write_text("FIX = 1\n", encoding="utf-8")
            (poly / "tests" / "test_api.py").write_text("def test_ok(): assert True\n", encoding="utf-8")
            (poly / "package.json").write_text('{"scripts": {"test": "node app.test.js"}}\n', encoding="utf-8")
            (poly / "app.test.js").write_text("console.log('ok');\n", encoding="utf-8")
            (poly / "Makefile").write_text("test:\n\techo ok\n", encoding="utf-8")

            py_ev = _capture_evaluator_hashes(poly, "pytest -q")
            py_tests = _capture_protected_test_hashes(poly, "pytest -q")
            self.assertIn("pytest.ini", py_ev)
            self.assertIn("tests/conftest.py", py_ev)
            self.assertIn("tests/test_api.py", py_tests)

            npm_ev = _capture_evaluator_hashes(poly, "npm test")
            npm_tests = _capture_protected_test_hashes(poly, "npm test")
            self.assertIn("package.json", npm_ev)
            self.assertIn("app.test.js", npm_tests)

            mk_ev = _capture_evaluator_hashes(poly, "make test")
            self.assertIn("Makefile", mk_ev)

            # 3. Failed snapshot explicit recovery_summary & opt-in --cleanup-unexpected-created
            rec_proj = root / "RecoveryProj"
            rec_proj.mkdir()
            (rec_proj / "app.py").write_text("VAL = 1\n", encoding="utf-8")
            (rec_proj / "config.py").write_text("CFG = 'ORIG'\n", encoding="utf-8")
            fail_eval = f'"{sys.executable}" -c "import json, pathlib; t=pathlib.Path(\'app.py\').read_text(); print(json.dumps({{\'score\': 1.0 if \'VAL = 1\' in t else 0.0}}))"'

            snapshot_baseline(rec_proj, ["app.py"], fail_eval, legacy_eval=True)
            (rec_proj / "app.py").write_text("VAL = 999\n", encoding="utf-8")
            (rec_proj / "config.py").write_text("CFG = 'MODIFIED_SIDE_EFFECT'\n", encoding="utf-8")
            (rec_proj / "stray.py").write_text("STRAY = True\n", encoding="utf-8")

            rej = evaluate_and_select(
                rec_proj,
                problem_id="SIDE_EFFECT_FAIL",
                model="<your-model>",
                rationale="Broken edit with non-target side effects",
                predicted_outcome="Rejected with explicit recovery summary",
                global_log=False,
            )
            self.assertEqual(rej["verdict"], "Rejected")
            rs = rej["recovery_summary"]
            self.assertEqual(rs["files_restored"], ["app.py"])
            self.assertIn("config.py", rs["files_not_restored"])
            self.assertIn("stray.py", rs["unexpected_created_files"])
            self.assertTrue(rs["manual_recovery_required"])
            self.assertTrue((rec_proj / "stray.py").exists())

            # With cleanup_unexpected_created=True, newly created stray2.py is deleted automatically
            (rec_proj / "stray.py").unlink()
            (rec_proj / "config.py").write_text("CFG = 'ORIG'\n", encoding="utf-8")
            snapshot_baseline(rec_proj, ["app.py"], fail_eval, legacy_eval=True)
            (rec_proj / "app.py").write_text("VAL = 888\n", encoding="utf-8")
            (rec_proj / "stray2.py").write_text("STRAY2 = True\n", encoding="utf-8")
            rej2 = evaluate_and_select(
                rec_proj,
                problem_id="SIDE_EFFECT_CLEANUP",
                model="<your-model>",
                rationale="Broken edit with auto-cleaned created file",
                predicted_outcome="Rejected and stray2 cleaned",
                cleanup_unexpected_created=True,
                global_log=False,
            )
            rs2 = rej2["recovery_summary"]
            self.assertIn("stray2.py", rs2["cleaned_created_files"])
            self.assertEqual(rs2["unexpected_created_files"], [])
            self.assertFalse(rs2["manual_recovery_required"])
            self.assertFalse((rec_proj / "stray2.py").exists())


if __name__ == "__main__":
    unittest.main()
