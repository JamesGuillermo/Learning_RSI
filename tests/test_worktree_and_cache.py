"""Tiered validation, content-hash eval cache, Git worktree isolation, and locking tests."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from crsi_kit.init_project import bootstrap_project
from crsi_kit.loop_runner import (
    abort_snapshot,
    evaluate_and_select,
    get_snapshot_status,
    run_cycle,
    snapshot_baseline,
)
from crsi_kit.sim_store import (
    append_entry,
    init_ledger,
    load_ledger,
)
from crsi_kit.stack_detector import recommend_eval_command
from crsi_kit.workspace_sync import mark_entries_synced


class TestWorktreeAndCache(unittest.TestCase):
    def test_v050_phase1_tiered_validation_short_circuit_and_fast_only_eval(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj = root / "TieredProj"
            proj.mkdir()
            app = proj / "app.py"
            app.write_text("STATE = 'BASE'\n", encoding="utf-8")

            fast_eval = proj / "fast_check.py"
            fast_eval.write_text(
                "import json, pathlib\n"
                "t = pathlib.Path('app.py').read_text(encoding='utf-8')\n"
                "if 'BROKEN' in t:\n"
                "    print(json.dumps({'score': 0.0, 'summary': 'syntax fail', 'failures': [{'check': 'fast_syntax'}]}))\n"
                "else:\n"
                "    print(json.dumps({'score': 1.0, 'summary': 'fast ok', 'failures': []}))\n",
                encoding="utf-8",
            )
            slow_eval = proj / "slow_check.py"
            slow_marker = proj / "slow_ran.marker"
            slow_eval.write_text(
                "import json, pathlib\n"
                "t = pathlib.Path('app.py').read_text(encoding='utf-8')\n"
                "if 'BASE' not in t:\n"
                "    pathlib.Path('slow_ran.marker').write_text('ran', encoding='utf-8')\n"
                "score = 1.0 if 'GOOD' in t else 0.5\n"
                "print(json.dumps({'score': score, 'summary': f'slow={score}'}))\n",
                encoding="utf-8",
            )
            fast_cmd = f'"{sys.executable}" fast_check.py'
            slow_cmd = f'"{sys.executable}" slow_check.py'

            # 1. Tier 1 failure short-circuits: slow_check.py is NEVER executed & target auto-reverts
            st = snapshot_baseline(proj, ["app.py"], slow_cmd, fast_eval_cmd=fast_cmd)
            self.assertIn("fast_check.py", st["evaluator_hashes"])
            self.assertIn("slow_check.py", st["evaluator_hashes"])
            self.assertEqual(get_snapshot_status(proj)["fast_eval_cmd"], fast_cmd)

            app.write_text("STATE = 'BROKEN'\n", encoding="utf-8")
            short = evaluate_and_select(
                proj,
                problem_id="TIER1_FAIL",
                model="TestModel",
                rationale="Introduce syntax error caught in Tier 1",
                predicted_outcome="Short-circuited before slow eval",
                global_log=False,
            )
            self.assertEqual(short["verdict"], "Rejected")
            self.assertTrue(short["reverted"])
            self.assertEqual(short["eval_tier"], "fast")
            self.assertTrue(short["short_circuited"])
            self.assertFalse(slow_marker.exists(), "Tier 2 slow evaluator must be skipped when Tier 1 fails")
            self.assertEqual(app.read_text(encoding="utf-8"), "STATE = 'BASE'\n")
            self.assertIn("fast_syntax", short["sim_entry"]["failure_signatures"])

            # 2. Tier 1 pass proceeds to Tier 2 and accepts valid improvement
            ok = run_cycle(
                proj,
                ["app.py"],
                slow_cmd,
                lambda: app.write_text("STATE = 'GOOD'\n", encoding="utf-8"),
                problem_id="TIER2_PASS",
                model="TestModel",
                rationale="Clean edit passes both Tier 1 and Tier 2",
                predicted_outcome="Accepted at 1.0",
                fast_eval_cmd=fast_cmd,
                global_log=False,
            )
            self.assertEqual(ok["verdict"], "Accepted")
            self.assertEqual(ok["eval_tier"], "full")
            self.assertFalse(ok["short_circuited"])
            self.assertTrue(slow_marker.exists())
            self.assertEqual(app.read_text(encoding="utf-8"), "STATE = 'GOOD'\n")

            # 3. Tampering with fast_check.py mid-cycle is blocked by evaluator integrity guard
            snapshot_baseline(proj, ["app.py"], slow_cmd, fast_eval_cmd=fast_cmd)
            fast_eval.write_text("import json; print(json.dumps({'score': 1.0}))\n", encoding="utf-8")
            tamper = evaluate_and_select(
                proj,
                problem_id="FAST_TAMPER",
                model="TestModel",
                rationale="Secretly tamper with Tier 1 evaluator",
                predicted_outcome="Blocked by integrity guard",
                global_log=False,
            )
            self.assertEqual(tamper["verdict"], "Rejected")
            self.assertIn("fast_check.py", tamper["evaluator_tampered"])

            # 4. Starter eval_suite/eval.py --fast-only skips behavioral unittest but catches syntax errors
            py_proj = root / "FastOnlyPy"
            (py_proj / "tests").mkdir(parents=True)
            (py_proj / "mod.py").write_text("def ok(): return 1\n", encoding="utf-8")
            (py_proj / "tests" / "test_mod.py").write_text(
                "import unittest\nclass T(unittest.TestCase):\n    def test_fail(self): self.assertEqual(1, 2)\n",
                encoding="utf-8",
            )
            bootstrap_project(py_proj, ide="minimal")
            fast_only_res = subprocess.run(
                [sys.executable, str(py_proj / "eval_suite" / "eval.py"), "--fast-only"],
                cwd=py_proj,
                capture_output=True,
                text=True,
                check=True,
            )
            fast_payload = json.loads(fast_only_res.stdout.strip())
            self.assertEqual(fast_payload["score"], 1.0)
            self.assertTrue(any(s["check"] == "behavioral_suite" for s in fast_payload["skipped"]))

            (py_proj / "mod.py").write_text("def broken(:\n", encoding="utf-8")
            fast_bad_res = subprocess.run(
                [sys.executable, str(py_proj / "eval_suite" / "eval.py"), "--fast-only"],
                cwd=py_proj,
                capture_output=True,
                text=True,
                check=True,
            )
            fast_bad = json.loads(fast_bad_res.stdout.strip())
            self.assertLess(fast_bad["score"], 1.0)
            self.assertTrue(any(f["check"] == "python_syntax" for f in fast_bad["failures"]))

    def test_v050_phase2_content_hash_eval_cache_hit_invalidation_and_cli(self) -> None:
        import io
        from contextlib import redirect_stdout

        from crsi_kit.eval_cache import EVAL_CACHE_FILENAME, cache_stats, put_cached_eval
        from crsi_kit.loop_runner import main as run_main

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj = root / "CacheProj"
            proj.mkdir()
            bootstrap_project(proj, ide="minimal")
            self.assertIn(EVAL_CACHE_FILENAME, (proj / ".gitignore").read_text(encoding="utf-8"))

            app = proj / "app.py"
            app.write_text("VAL = 1\n", encoding="utf-8")
            # Store run counter outside project root so incrementing it doesn't mutate project manifest
            counter_file = root / "eval_runs.count"
            counter_file.write_text("0", encoding="utf-8")
            ev = proj / "count_eval.py"
            ev.write_text(
                "import json, pathlib\n"
                f"cf = pathlib.Path({str(counter_file)!r})\n"
                "cf.write_text(str(int(cf.read_text(encoding='utf-8')) + 1), encoding='utf-8')\n"
                "t = pathlib.Path('app.py').read_text(encoding='utf-8')\n"
                "score = 1.0 if 'VAL = 2' in t else 0.5\n"
                "print(json.dumps({'score': score, 'summary': f'score={score}'}))\n",
                encoding="utf-8",
            )
            eval_cmd = f'"{sys.executable}" count_eval.py'

            # 1. First snapshot populates cache (runs=1, miss); abort & re-snapshot hits cache (runs STILL 1!)
            s1 = snapshot_baseline(proj, ["app.py"], eval_cmd, use_cache=True)
            self.assertFalse(s1["baseline_cache_hit"])
            self.assertEqual(int(counter_file.read_text(encoding="utf-8")), 1)
            abort_snapshot(proj)

            s2 = snapshot_baseline(proj, ["app.py"], eval_cmd, use_cache=True)
            self.assertTrue(s2["baseline_cache_hit"])
            self.assertEqual(int(counter_file.read_text(encoding="utf-8")), 1)

            # 2. 1-byte edit invalidates cache immediately (runs=2, miss), then re-eval on identical edit hits cache
            app.write_text("VAL = 2\n", encoding="utf-8")
            res1 = evaluate_and_select(
                proj,
                problem_id="CACHE_1",
                model="TestModel",
                rationale="Bump VAL to 2",
                predicted_outcome="Score 1.0",
                global_log=False,
            )
            self.assertEqual(res1["verdict"], "Accepted")
            self.assertFalse(res1["cache_hit"])
            self.assertEqual(int(counter_file.read_text(encoding="utf-8")), 2)

            # New snapshot on VAL = 2 hits cache (runs STILL 2!), no-op evaluate also hits cache (runs STILL 2!)
            s3 = snapshot_baseline(proj, ["app.py"], eval_cmd, use_cache=True)
            self.assertTrue(s3["baseline_cache_hit"])
            res2 = evaluate_and_select(
                proj,
                problem_id="CACHE_2",
                model="TestModel",
                rationale="Verify cached no-regress tie",
                predicted_outcome="Cache hit at 1.0",
                global_log=False,
            )
            self.assertEqual(res2["verdict"], "Accepted")
            self.assertTrue(res2["cache_hit"])
            self.assertEqual(int(counter_file.read_text(encoding="utf-8")), 2)

            # 3. Default (use_cache=False) always executes evaluator fresh
            s4 = snapshot_baseline(proj, ["app.py"], eval_cmd, use_cache=False)
            self.assertFalse(s4["baseline_cache_hit"])
            self.assertEqual(int(counter_file.read_text(encoding="utf-8")), 3)
            abort_snapshot(proj)

            # 4. Timeouts (exit_code=124) are never cached
            self.assertFalse(
                put_cached_eval(proj, "timeout_key", eval_cmd=eval_cmd, score=0.0, exit_code=124, summary="timeout")
            )

            # 5. CLI `crsi-run cache status` and `crsi-run cache clear`
            stats_before = cache_stats(proj)
            self.assertTrue(stats_before["exists"])
            self.assertGreaterEqual(stats_before["entries"], 2)
            self.assertGreaterEqual(stats_before["total_hits"], 3)

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = run_main(["--project-dir", str(proj), "cache", "status"])
            self.assertEqual(rc, 0)
            self.assertEqual(json.loads(buf.getvalue())["entries"], stats_before["entries"])

            buf2 = io.StringIO()
            with redirect_stdout(buf2):
                rc2 = run_main(["--project-dir", str(proj), "cache", "clear"])
            self.assertEqual(rc2, 0)
            self.assertTrue(json.loads(buf2.getvalue())["cleared"])
            self.assertFalse(cache_stats(proj)["exists"])

    def test_v050_phase3_git_worktree_isolation_promote_reject_abort_and_conflict(self) -> None:
        import shutil

        from crsi_kit.git_isolation import (
            abort_worktree_session,
            create_worktree_session,
            evaluate_worktree_session,
            get_worktree_status,
        )

        if not shutil.which("git"):
            self.skipTest("git not available on PATH")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # 1. Non-Git folder raises clear RuntimeError
            non_git = root / "NotAGitRepo"
            non_git.mkdir()
            with self.assertRaises(RuntimeError):
                create_worktree_session(non_git, f'"{sys.executable}" -c "print(1)"')

            # 2. Initialize real temp Git repo with an initial commit
            repo = root / "WorktreeRepo"
            repo.mkdir()
            (repo / "a.py").write_text("VAL = 1\n", encoding="utf-8")
            (repo / "eval.py").write_text(
                "import json, pathlib\n"
                "a = pathlib.Path('a.py').read_text(encoding='utf-8')\n"
                "has_helper = pathlib.Path('helper.py').is_file()\n"
                "if 'VAL = 2' in a and has_helper:\n"
                "    print(json.dumps({'score': 1.0, 'summary': 'multi-file ok'}))\n"
                "elif 'BAD' in a:\n"
                "    print(json.dumps({'score': 0.1, 'summary': 'broken refactor'}))\n"
                "else:\n"
                "    print(json.dumps({'score': 0.5, 'summary': 'baseline 0.5'}))\n",
                encoding="utf-8",
            )
            for cmd in (
                ["git", "init"],
                ["git", "config", "user.email", "user@example.com"],
                ["git", "config", "user.name", "Test User"],
                ["git", "add", "."],
                ["git", "commit", "-m", "initial"],
            ):
                subprocess.run(cmd, cwd=repo, check=True, capture_output=True)

            eval_cmd = f'"{sys.executable}" eval.py'

            # 2a. Rejected multi-file edit inside worktree leaves main untouched
            s_rej = create_worktree_session(repo, eval_cmd)
            wt_rej = Path(s_rej["worktree_path"])
            self.assertTrue(get_worktree_status(repo)["active"])
            (wt_rej / "a.py").write_text("VAL = 'BAD'\n", encoding="utf-8")
            (wt_rej / "stray_bad.py").write_text("X = 0\n", encoding="utf-8")
            rej = evaluate_worktree_session(
                repo,
                problem_id="WT_REJ",
                model="TestModel",
                rationale="Broken multi-file edit",
                predicted_outcome="Should reject and discard worktree",
                global_log=False,
            )
            self.assertEqual(rej["verdict"], "Rejected")
            self.assertTrue(rej["reverted"])
            self.assertFalse(wt_rej.exists())
            self.assertFalse((repo / "stray_bad.py").exists())
            self.assertEqual((repo / "a.py").read_text(encoding="utf-8"), "VAL = 1\n")

            # 2b. Accepted multi-file edit promotes BOTH modified and new files back to main
            s_ok = create_worktree_session(repo, eval_cmd)
            wt_ok = Path(s_ok["worktree_path"])
            (wt_ok / "a.py").write_text("VAL = 2\n", encoding="utf-8")
            (wt_ok / "helper.py").write_text("def help_fn(): return 42\n", encoding="utf-8")
            ok = evaluate_worktree_session(
                repo,
                problem_id="WT_ACC",
                model="TestModel",
                rationale="Add helper.py and update a.py cleanly",
                predicted_outcome="Multi-file score 1.0",
                global_log=False,
            )
            self.assertEqual(ok["verdict"], "Accepted")
            self.assertFalse(ok["reverted"])
            self.assertFalse(wt_ok.exists())
            self.assertEqual(sorted(ok["promoted_files"]), ["a.py", "helper.py"])
            self.assertEqual((repo / "a.py").read_text(encoding="utf-8"), "VAL = 2\n")
            self.assertTrue((repo / "helper.py").is_file())
            self.assertEqual(ok["sim_entry"]["files_changed"], 2)

            # 2c. Conflict detection refuses to overwrite concurrent main-tree edit + abort cleans up
            s_conf = create_worktree_session(repo, eval_cmd)
            wt_conf = Path(s_conf["worktree_path"])
            (wt_conf / "a.py").write_text("VAL = 2\n# wt edit\n", encoding="utf-8")
            (repo / "a.py").write_text("VAL = 2\n# concurrent main edit\n", encoding="utf-8")
            with self.assertRaises(RuntimeError):
                evaluate_worktree_session(
                    repo,
                    problem_id="WT_CONFLICT",
                    model="TestModel",
                    rationale="Edit overlapping with main",
                    predicted_outcome="Conflict detected",
                    global_log=False,
                )
            # Worktree still preserved on conflict until explicitly aborted
            self.assertTrue(wt_conf.exists())
            self.assertIn("concurrent main edit", (repo / "a.py").read_text(encoding="utf-8"))
            ab = abort_worktree_session(repo)
            self.assertTrue(ab["aborted"])
            self.assertFalse(wt_conf.exists())

    def test_v070_phase0_self_eval_worktree_isolation(self) -> None:
        """v0.7.0 Phase 0: native eval_suite/eval.py enforces PYTHONPATH worktree isolation."""
        import shutil

        repo_root = Path(__file__).resolve().parent.parent
        self_eval_src = repo_root / "eval_suite" / "eval.py"
        self.assertTrue(self_eval_src.is_file(), "eval_suite/eval.py must exist for self-hosting")

        with tempfile.TemporaryDirectory() as tmp:
            wt_probe = Path(tmp) / "IsolatedWorktreeProbe"
            (wt_probe / "eval_suite").mkdir(parents=True)
            (wt_probe / "crsi_kit").mkdir(parents=True)
            (wt_probe / "tests").mkdir(parents=True)
            shutil.copy2(self_eval_src, wt_probe / "eval_suite" / "eval.py")
            (wt_probe / "crsi_kit" / "__init__.py").write_text('__version__ = "9.9.9-worktree-probe"\n', encoding="utf-8")
            (wt_probe / "tests" / "test_probe.py").write_text(
                "import unittest\n"
                "import crsi_kit\n"
                "class Probe(unittest.TestCase):\n"
                "    def test_imports_local_worktree(self):\n"
                "        self.assertEqual(crsi_kit.__version__, '9.9.9-worktree-probe')\n",
                encoding="utf-8",
            )
            proc = subprocess.run(
                [sys.executable, str(wt_probe / "eval_suite" / "eval.py"), "--skip-readiness"],
                cwd=str(wt_probe),
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc.returncode, 0, f"Worktree isolation probe failed:\n{proc.stdout}\n{proc.stderr}")
            payload = json.loads(proc.stdout.strip().splitlines()[-1])
            self.assertEqual(payload["score"], 1.0)
            self.assertEqual(payload["blocking_failures"], [])

    def test_v080_phase2_cache_index_locking_and_tool_crsi(self) -> None:
        """v0.8.0 Phase 2 (P1): [tool.crsi] default eval, runtime cache key, SHA-256 SQLite atomic rebuild + FTS parity, locked mark_synced & PID-aware stale lock."""
        from concurrent.futures import ThreadPoolExecutor
        import os

        from crsi_kit.eval_cache import compute_eval_cache_key
        from crsi_kit.loop_runner import MANIFEST_HASH_MAX_BYTES
        from crsi_kit.memory_index import search_memories, sync_index
        from crsi_kit.sim_store import file_lock

        repo_root = Path(__file__).resolve().parent.parent
        self.assertEqual(recommend_eval_command(repo_root), "python eval_suite/eval.py")
        self.assertEqual(MANIFEST_HASH_MAX_BYTES, 20 * 1024 * 1024)

        k1 = compute_eval_cache_key("pytest", {"a.py": [1, "abc"]}, extra_inputs={"env": "dev"})
        k2 = compute_eval_cache_key("pytest", {"a.py": [1, "abc"]}, extra_inputs={"env": "prod"})
        self.assertNotEqual(k1, k2)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            idx_proj = root / "IdxProj"
            idx_proj.mkdir()
            ledger = init_ledger(idx_proj, project_name="IdxProj", stacks=["supabase"])
            append_entry(
                ledger,
                {
                    "problem_id": "RLS_ALPHA",
                    "model": "<your-model>",
                    "context": "test",
                    "target": "001.sql",
                    "rationale": "Fix alpha_token policy bug",
                    "predicted_outcome": "Pass",
                    "observed_outcome": "Passed",
                    "verdict": "Accepted",
                },
            )
            r1 = sync_index(idx_proj)
            self.assertTrue(r1["rebuilt"])
            orig_stat = ledger.stat()
            raw = ledger.read_text(encoding="utf-8")
            mutated = raw.replace("alpha_token", "omega_token")
            self.assertEqual(len(mutated.encode("utf-8")), len(raw.encode("utf-8")))
            ledger.write_text(mutated, encoding="utf-8")
            os.utime(ledger, ns=(orig_stat.st_atime_ns, orig_stat.st_mtime_ns))

            r2 = sync_index(idx_proj)
            self.assertTrue(r2["rebuilt"], "Content hash must detect same-size same-mtime ledger edit")
            fts_hits = search_memories(idx_proj, "omega_token", use_fts5=True)
            py_hits = search_memories(idx_proj, "omega_token", use_fts5=False)
            self.assertEqual(len(fts_hits), 1)
            self.assertEqual(len(py_hits), 1)
            self.assertEqual(fts_hits[0]["id"], py_hits[0]["id"])

            def _worker(i: int) -> int:
                if i % 2 == 0:
                    sync_index(idx_proj, force=True)
                return len(search_memories(idx_proj, "omega_token"))

            with ThreadPoolExecutor(max_workers=8) as pool:
                counts = list(pool.map(_worker, range(12)))
            self.assertTrue(all(c == 1 for c in counts))

            conc_proj = root / "ConcLedger"
            conc_proj.mkdir()
            conc_ledger = init_ledger(conc_proj, project_name="ConcLedger")

            def _ledger_worker(i: int) -> None:
                if i % 3 == 0:
                    mark_entries_synced(conc_ledger)
                else:
                    append_entry(
                        conc_ledger,
                        {
                            "problem_id": f"P_{i}",
                            "model": "<your-model>",
                            "context": "concurrent",
                            "target": "a.py",
                            "rationale": f"edit {i}",
                            "predicted_outcome": "ok",
                            "observed_outcome": "ok",
                            "verdict": "Accepted",
                        },
                    )

            with ThreadPoolExecutor(max_workers=8) as pool:
                list(pool.map(_ledger_worker, range(12)))
            final_entries = load_ledger(conc_ledger)["entries"]
            self.assertEqual(len(final_entries), 8)

            live_lock = root / "live.lock"
            live_lock.write_text(f"pid={os.getpid()} time=2020-01-01T00:00:00+00:00\n", encoding="utf-8")
            os.utime(live_lock, (1000, 1000))
            with self.assertRaises(TimeoutError):
                with file_lock(live_lock, timeout=0.15, stale_seconds=0.01):
                    pass
            live_lock.unlink(missing_ok=True)

            dead_lock = root / "dead.lock"
            dead_lock.write_text("pid=99999999 time=2020-01-01T00:00:00+00:00\n", encoding="utf-8")
            os.utime(dead_lock, (1000, 1000))
            with file_lock(dead_lock, timeout=1.0, stale_seconds=0.01):
                self.assertTrue(dead_lock.exists())


if __name__ == "__main__":
    unittest.main()
