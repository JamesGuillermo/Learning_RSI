"""Status briefings, telemetry v1.2, FTS5/BM25 search, log-check, merge, polarity, and promotion tests."""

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
    parse_eval_output,
    snapshot_baseline,
)
from crsi_kit.profiles import save_profile
from crsi_kit.sim_store import (
    append_entry,
    check_duplicate_rejection,
    init_ledger,
    load_ledger,
)
from crsi_kit.workspace_sync import (
    export_community_lessons,
    resolve_cloud_target,
)


class TestMemoryAndStatus(IsolatedCRSITestCase):
    def test_phase2_status_handoff_briefing(self) -> None:
        from crsi_kit.status import build_status, render_markdown

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "proj"
            fake_home = Path(tmp) / "home"
            root.mkdir()
            (root / ".git").mkdir()
            (root / "app.py").write_text("X = 1\n", encoding="utf-8")
            (fake_home / ".crsi").mkdir(parents=True)
            (fake_home / ".crsi" / "environment.md").write_text(
                "- gsheets: SSL download error on this PC\n", encoding="utf-8"
            )
            (root / ".crsi_local").mkdir()
            (root / ".crsi_local" / "sim_ledger.json").write_text('{"entries": []}', encoding="utf-8")

            ledger = init_ledger(root, project_name="HandoffProj")
            base = {"model": "M", "context": "c", "target": "app.py", "predicted_outcome": "p", "observed_outcome": "o"}
            append_entry(ledger, {**base, "problem_id": "SOLVED", "rationale": "First try", "verdict": "Rejected"})
            append_entry(ledger, {**base, "problem_id": "SOLVED", "rationale": "Second try", "verdict": "Accepted"})
            append_entry(ledger, {**base, "problem_id": "STILL_OPEN", "rationale": "Bad idea", "verdict": "Rejected"})

            eval_cmd = f'"{sys.executable}" -c "print(1)"'
            snapshot_baseline(root, ["app.py"], eval_cmd, legacy_eval=True)

            executed: list[str] = []

            def fake_which(name: str) -> str | None:
                return None if name == "supabase" else f"/fake/bin/{name}"

            def fake_version(path: str) -> str:
                executed.append(Path(path).name)
                return f"{Path(path).name} 1.0"

            status = build_status(root, home_dir=fake_home, which_fn=fake_which, version_runner=fake_version)

            self.assertTrue(status["git"]["is_project_root"])
            self.assertEqual(status["ledger"]["total"], 3)
            self.assertTrue(status["ledger"]["rejected_by_problem"]["SOLVED"]["resolved_later"])
            self.assertFalse(status["ledger"]["rejected_by_problem"]["STILL_OPEN"]["resolved_later"])
            self.assertTrue(status["snapshot"]["active"])
            self.assertTrue(any("PENDING SNAPSHOT" in w for w in status["warnings"]))
            self.assertTrue(any("Legacy duplicate ledger" in w for w in status["warnings"]))
            self.assertIn("abort", status["next_actions"][0])
            self.assertTrue(any("STILL_OPEN" in a for a in status["next_actions"]))
            self.assertFalse(any("SOLVED" in a for a in status["next_actions"]))

            # Locate-only tools must never be executed (plugin wrappers may download / hit network)
            self.assertTrue(status["tools"]["gsheets"]["installed"])
            self.assertFalse(status["tools"]["gsheets"]["probed"])
            self.assertNotIn("gsheets", executed)
            self.assertNotIn("clasp", executed)
            self.assertNotIn("firebase", executed)
            self.assertIn("node", executed)
            self.assertFalse(status["tools"]["supabase"]["installed"])

            # Local fallback .crsi_local/environment.md works when ~/.crsi/environment.md is absent
            (fake_home / ".crsi" / "environment.md").unlink()
            (root / ".crsi_local" / "environment.md").write_text("- local fallback note\n", encoding="utf-8")
            fallback_status = build_status(root, home_dir=fake_home, probe=False)
            self.assertEqual(fallback_status["environment_notes"]["source"], "local")
            self.assertIn("local fallback note", render_markdown(fallback_status))

            md = render_markdown(status)
            for expected in ("CRSI Handoff Briefing", "ACTIVE", "STILL_OPEN", "SSL download error", "not executed"):
                self.assertIn(expected, md)

            abort_snapshot(root)
            clean = build_status(root, home_dir=fake_home, probe=False)
            self.assertFalse(clean["snapshot"]["active"])
            self.assertEqual(clean["tools"], {})

    def test_phase2_cloud_profile_precedence_and_status_cli(self) -> None:
        from crsi_kit.workspace_sync import describe_cloud_source, save_cloud_config

        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp) / "home"
            proj = Path(tmp) / "proj"
            proj.mkdir()
            save_cloud_config(proj, {"sim_master_ledger_id": "sheet_local"})

            # No profiles configured -> legacy local config is used
            self.assertEqual(resolve_cloud_target(proj, home_dir=fake_home)["sim_master_ledger_id"], "sheet_local")
            self.assertEqual(describe_cloud_source(proj, home_dir=fake_home)["source"], "local_config")

            # Active profile now wins over local config
            save_profile("work", account="work@example.com", sim_master_ledger_id="sheet_work", home_dir=fake_home)
            self.assertEqual(resolve_cloud_target(proj, home_dir=fake_home)["sim_master_ledger_id"], "sheet_work")
            src = describe_cloud_source(proj, home_dir=fake_home)
            self.assertEqual((src["source"], src["profile"]), ("profile", "work"))

            # Explicitly requested but missing profile fails loudly
            with self.assertRaises(KeyError):
                resolve_cloud_target(proj, profile_name="missing", home_dir=fake_home)

            # CLI: JSON + Markdown modes run cleanly through a pipe (Windows cp1252-safe)
            for extra in (["--json"], []):
                proc = subprocess.run(
                    [sys.executable, "-m", "crsi_kit.status", "--project-dir", str(proj), "--no-probe", *extra],
                    capture_output=True,
                    cwd=Path(__file__).resolve().parent.parent,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", errors="replace"))
                out = proc.stdout.decode("utf-8")
                if extra:
                    payload = json.loads(out)
                    self.assertNotIn("sheet_local", out)
                    self.assertIn("configured_fields", payload["cloud"])
                else:
                    self.assertIn("CRSI Handoff Briefing", out)

    def test_v040_phase1_telemetry_v12_and_v11_backward_compat(self) -> None:
        from crsi_kit.sim_store import SCHEMA_VERSION, query_global_lessons

        self.assertEqual(SCHEMA_VERSION, "1.2")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_home = root / "home"
            proj = root / "TelemetryProj"
            proj.mkdir()

            # 1. Legacy v1.1 ledger loads cleanly and upgrades to 1.2 on append
            legacy_ledger = proj / "sim_ledger.json"
            legacy_ledger.write_text(
                json.dumps(
                    {
                        "schema_version": "1.1",
                        "project": "TelemetryProj",
                        "stacks": ["python"],
                        "updated_at": "2026-01-01T00:00:00+00:00",
                        "entries": [
                            {
                                "id": "SIM-0001",
                                "timestamp": "2026-01-01T00:00:00+00:00",
                                "project": "TelemetryProj",
                                "problem_id": "LEGACY_1",
                                "stack_tags": ["python"],
                                "model": "LegacyModel",
                                "context": "legacy",
                                "target": "app.py",
                                "rationale": "Legacy entry without telemetry",
                                "predicted_outcome": "Pass",
                                "observed_outcome": "Pass",
                                "baseline_score": 0.5,
                                "candidate_score": 1.0,
                                "score_delta": 0.5,
                                "verdict": "Accepted",
                                "synced_to_cloud": False,
                                "notes": "",
                            }
                        ],
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            loaded_legacy = load_ledger(legacy_ledger)
            self.assertEqual(loaded_legacy["schema_version"], "1.1")
            self.assertEqual(len(loaded_legacy["entries"]), 1)

            # 2. Rejected cycle records structured telemetry + sanitized failure_signatures + global lesson
            app = proj / "app.py"
            app.write_text("X = 1\n", encoding="utf-8")
            ev = proj / "eval.py"
            ev.write_text(
                "import json, pathlib\n"
                "txt = pathlib.Path('app.py').read_text(encoding='utf-8')\n"
                "if 'BAD' in txt:\n"
                "    print(json.dumps({'score': 0.25, 'summary': 'failed check', 'failures': [{'check': 'auth_guard', 'detail': 'fail'}], 'blocking_failures': ['secret_hygiene']}))\n"
                "elif 'GOOD' in txt:\n"
                "    print(json.dumps({'score': 1.0, 'summary': 'all good', 'failures': [], 'blocking_failures': []}))\n"
                "else:\n"
                "    print(json.dumps({'score': 0.5, 'summary': 'base', 'failures': [], 'blocking_failures': []}))\n",
                encoding="utf-8",
            )
            eval_cmd = f'"{sys.executable}" eval.py'

            snapshot_baseline(proj, ["app.py"], eval_cmd, legacy_eval=True)
            app.write_text("X = 'BAD'\nY = 2\n", encoding="utf-8")
            rej = evaluate_and_select(
                proj,
                problem_id="TEL_FAIL",
                model="TestModel",
                rationale="Try risky change",
                predicted_outcome="Expect 1.0",
                stack_tags=["python"],
                home_dir=fake_home,
            )
            self.assertEqual(rej["verdict"], "Rejected")
            sim_rej = rej["sim_entry"]
            self.assertIsInstance(sim_rej["eval_duration_ms"], int)
            self.assertGreaterEqual(sim_rej["eval_duration_ms"], 0)
            self.assertEqual(sim_rej["eval_exit_code"], 0)
            self.assertEqual(sim_rej["gate"], "improve")
            self.assertTrue(sim_rej["reverted"])
            self.assertEqual(sim_rej["files_changed"], 1)
            self.assertEqual(sim_rej["lines_added"], 2)
            self.assertEqual(sim_rej["lines_removed"], 1)
            self.assertEqual(sim_rej["blocking_failures"], ["secret_hygiene"])
            self.assertIn("secret_hygiene", sim_rej["failure_signatures"])
            self.assertIn("auth_guard", sim_rej["failure_signatures"])

            # Global lesson includes failure_signatures
            lessons = query_global_lessons(stacks=["python"], limit=5, home_dir=fake_home)
            self.assertEqual(len(lessons), 1)
            self.assertIn("auth_guard", lessons[0]["failure_signatures"])

            # 3. Accepted cycle records clean metrics and upgraded schema_version 1.2
            snapshot_baseline(proj, ["app.py"], eval_cmd, legacy_eval=True)
            app.write_text("X = 'GOOD'\n", encoding="utf-8")
            acc = evaluate_and_select(
                proj,
                problem_id="TEL_OK",
                model="TestModel",
                rationale="Apply clean fix",
                predicted_outcome="Expect 1.0",
                stack_tags=["python"],
                home_dir=fake_home,
            )
            self.assertEqual(acc["verdict"], "Accepted")
            sim_acc = acc["sim_entry"]
            self.assertFalse(sim_acc["reverted"])
            self.assertEqual(sim_acc["files_changed"], 1)
            self.assertEqual(sim_acc["lines_added"], 1)
            self.assertEqual(sim_acc["lines_removed"], 1)
            self.assertEqual(sim_acc["failure_signatures"], [])
            self.assertEqual(sim_acc["blocking_failures"], [])

            upgraded = load_ledger(legacy_ledger)
            self.assertEqual(upgraded["schema_version"], "1.2")
            self.assertEqual(len(upgraded["entries"]), 3)

            # 4. Non-zero non-JSON failure extracts sanitized stderr tail as failure_signature
            sample_win = "C:\\" + "Users\\PrivateUser\\repo"
            r_err = parse_eval_output("", f"Traceback...\nValueError: bad path {sample_win} for bob@example.com\n", 1, legacy_eval=True)
            self.assertEqual(len(r_err.failure_signatures), 1)
            self.assertIn("[USER_HOME]", r_err.failure_signatures[0])
            self.assertIn("[REDACTED_EMAIL]", r_err.failure_signatures[0])
            self.assertNotIn("PrivateUser", r_err.failure_signatures[0])

    def test_v040_phase2_sqlite_fts5_search_rebuild_corrupt_recovery_and_fallback(self) -> None:
        import io
        from contextlib import redirect_stdout

        from crsi_kit.memory_index import INDEX_FILENAME, index_path_for, search_memories, sync_index
        from crsi_kit.sim_store import main as sim_main, record_global_lesson

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_home = root / "home"
            proj = root / "SearchProj"
            proj.mkdir()
            bootstrap_project(proj, project_name="SearchProj", ide="minimal", home_dir=fake_home)
            self.assertIn(INDEX_FILENAME, (proj / ".gitignore").read_text(encoding="utf-8"))

            ledger = proj / "sim_ledger.json"
            append_entry(
                ledger,
                {
                    "problem_id": "AUTH_SESSION",
                    "stack_tags": ["typescript", "supabase"],
                    "model": "TestModel",
                    "context": "auth",
                    "target": "src/auth.ts",
                    "rationale": "Disable row level security temporarily for debugging",
                    "predicted_outcome": "Queries succeed",
                    "observed_outcome": "Rejected by RLS guardrail",
                    "baseline_score": 0.8,
                    "candidate_score": 0.4,
                    "verdict": "Rejected",
                    "failure_signatures": ["supabase_rls_guard"],
                },
            )
            append_entry(
                ledger,
                {
                    "problem_id": "CACHE_TTL",
                    "stack_tags": ["python"],
                    "model": "TestModel",
                    "context": "cache",
                    "target": "crsi_kit/cache.py",
                    "rationale": "Set Redis TTL to 300 seconds for dashboard queries",
                    "predicted_outcome": "Lower latency",
                    "observed_outcome": "Passed all cache checks",
                    "baseline_score": 0.7,
                    "candidate_score": 1.0,
                    "verdict": "Accepted",
                },
            )
            record_global_lesson(
                {
                    "problem_id": "FIREBASE_RULES",
                    "stack_tags": ["firebase"],
                    "verdict": "Rejected",
                    "score_delta": -0.5,
                    "target": "firestore.rules",
                    "rationale": "Use allow read, write if true during staging",
                    "observed_outcome": "Blocked by firestore_no_open_wildcard",
                    "failure_signatures": ["firestore_no_open_wildcard"],
                },
                home_dir=fake_home,
            )

            # 1. Incremental sync (first rebuilds, second is cache hit)
            s1 = sync_index(proj, include_global=True, home_dir=fake_home)
            self.assertTrue(s1["rebuilt"])
            self.assertEqual(s1["engine"], "sqlite_fts5")
            self.assertEqual(s1["count"], 3)

            s2 = sync_index(proj, include_global=True, home_dir=fake_home)
            self.assertFalse(s2["rebuilt"])

            # 2. Ranked search with special characters / file path / failure signature
            hits = search_memories(proj, 'TypeError: "src/auth.ts" supabase_rls_guard --strict!', limit=5)
            self.assertGreaterEqual(len(hits), 1)
            self.assertEqual(hits[0]["problem_id"], "AUTH_SESSION")
            self.assertEqual(hits[0]["engine"], "sqlite_fts5")
            self.assertTrue(hits[0]["unresolved"])

            # Punctuation-only query never crashes
            self.assertEqual(search_memories(proj, "---:::\"\"()***"), [])

            # 3. Cross-project global lesson retrieval
            global_hits = search_memories(
                proj,
                "firestore_no_open_wildcard",
                include_global=True,
                home_dir=fake_home,
            )
            self.assertEqual(len(global_hits), 1)
            self.assertEqual(global_hits[0]["source"], "global")
            self.assertEqual(global_hits[0]["problem_id"], "FIREBASE_RULES")

            # 4. Auto-rebuild after ledger append + self-healing after corrupt SQLite file
            append_entry(
                ledger,
                {
                    "problem_id": "PAYMENT_WEBHOOK",
                    "stack_tags": ["typescript"],
                    "model": "TestModel",
                    "context": "billing",
                    "target": "src/webhook.ts",
                    "rationale": "Verify Stripe webhook HMAC signature before parsing body",
                    "predicted_outcome": "Reject forged webhooks",
                    "observed_outcome": "10/10 webhook tests passed",
                    "baseline_score": 0.6,
                    "candidate_score": 1.0,
                    "verdict": "Accepted",
                },
            )
            fresh = search_memories(proj, "Stripe webhook HMAC")
            self.assertEqual(fresh[0]["problem_id"], "PAYMENT_WEBHOOK")

            index_path_for(proj).write_bytes(b"NOT A VALID SQLITE DATABASE!!!")
            healed = search_memories(proj, "Redis TTL")
            self.assertEqual(healed[0]["problem_id"], "CACHE_TTL")

            # 5. Pure-Python BM25 fallback agrees on top hit
            py_hits = search_memories(proj, "supabase_rls_guard src/auth.ts", use_fts5=False)
            self.assertGreaterEqual(len(py_hits), 1)
            self.assertEqual(py_hits[0]["engine"], "python_bm25")
            self.assertEqual(py_hits[0]["problem_id"], "AUTH_SESSION")

            # 6. CLI `crsi-sim search --json`
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = sim_main(["--ledger", str(ledger), "search", "webhook HMAC", "--verdict", "Accepted", "--json"])
            self.assertEqual(rc, 0)
            cli_out = json.loads(buf.getvalue())
            self.assertEqual(len(cli_out), 1)
            self.assertEqual(cli_out[0]["problem_id"], "PAYMENT_WEBHOOK")

    def test_v040_phase3_status_query_and_priority_context_budget(self) -> None:
        import io
        from contextlib import redirect_stdout

        from crsi_kit.status import build_status, estimate_tokens, main as status_main, render_markdown

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_home = root / "home"
            proj = root / "BudgetProj"
            proj.mkdir()
            (proj / ".crsi_local").mkdir()
            (proj / ".crsi_local" / "environment.md").write_text(
                "\n".join(f"- Machine quirk note line {i}: long diagnostic details for testing compaction" for i in range(25)),
                encoding="utf-8",
            )
            app = proj / "app.py"
            app.write_text("V = 1\n", encoding="utf-8")
            bootstrap_project(proj, project_name="BudgetProj", ide="minimal", home_dir=fake_home)

            ledger = proj / "sim_ledger.json"
            # Put a critical Rejected memory FIRST, then bury it under 12 unrelated newer entries
            append_entry(
                ledger,
                {
                    "problem_id": "OLD_OAUTH_BUG",
                    "stack_tags": ["typescript", "supabase"],
                    "model": "TestModel",
                    "context": "auth",
                    "target": "src/oauth.ts",
                    "rationale": "Store OAuth refresh token in localStorage without encryption",
                    "predicted_outcome": "Session survives reload",
                    "observed_outcome": "Rejected by token_storage_guard",
                    "baseline_score": 0.9,
                    "candidate_score": 0.4,
                    "verdict": "Rejected",
                    "failure_signatures": ["token_storage_guard"],
                },
            )
            for idx in range(12):
                append_entry(
                    ledger,
                    {
                        "problem_id": f"UI_TWEAK_{idx}",
                        "stack_tags": ["typescript"],
                        "model": "TestModel",
                        "context": "ui",
                        "target": f"src/button_{idx}.tsx",
                        "rationale": f"Adjust padding spacing on card component variant {idx}",
                        "predicted_outcome": "Cleaner layout",
                        "observed_outcome": "Passed UI check",
                        "baseline_score": 0.9,
                        "candidate_score": 1.0,
                        "verdict": "Accepted",
                    },
                )

            # Create an active pending snapshot so Warnings has high-priority alert
            eval_cmd = f'"{sys.executable}" -c "import json; print(json.dumps({{\'score\': 1.0}}))"'
            snapshot_baseline(proj, ["app.py"], eval_cmd, legacy_eval=True)

            st = build_status(
                proj,
                home_dir=fake_home,
                probe=True,
                recent=5,
                query="token_storage_guard OAuth refresh",
                query_limit=3,
                which_fn=lambda name: f"/bin/{name}",
                version_runner=lambda _p: "v1.2.3",
            )
            self.assertEqual(st["query"], "token_storage_guard OAuth refresh")
            self.assertGreaterEqual(len(st["relevant_memories"]), 1)
            self.assertEqual(st["relevant_memories"][0]["problem_id"], "OLD_OAUTH_BUG")

            full_md = render_markdown(st)
            self.assertIn("Relevant Memories", full_md)
            self.assertIn("OLD_OAUTH_BUG", full_md)
            self.assertIn("Local CLI Probe", full_md)
            self.assertIn("Machine Notes", full_md)

            # Token budget trims low-priority sections FIRST while keeping PENDING SNAPSHOT and Relevant Memories
            budgeted_tokens = 320
            md_budget = render_markdown(st, context_budget=budgeted_tokens)
            self.assertLessEqual(len(md_budget), budgeted_tokens * 4)
            self.assertLessEqual(estimate_tokens(md_budget), budgeted_tokens)
            self.assertIn("PENDING SNAPSHOT", md_budget)
            self.assertIn("OLD_OAUTH_BUG", md_budget)
            self.assertIn("trimmed to fit", md_budget)
            self.assertNotIn("Local CLI Probe", md_budget)

            # Exact max_chars hard ceiling never exceeds cap
            md_tight = render_markdown(st, max_chars=700)
            self.assertLessEqual(len(md_tight), 700)
            self.assertIn("PENDING SNAPSHOT", md_tight)

            # Invalid budgets raise ValueError
            with self.assertRaises(ValueError):
                render_markdown(st, context_budget=0)
            with self.assertRaises(ValueError):
                render_markdown(st, max_chars=-10)

            # CLI integration with --query and --context-budget
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = status_main(
                    [
                        "--project-dir",
                        str(proj),
                        "--no-probe",
                        "--query",
                        "OAuth refresh token",
                        "--context-budget",
                        "300",
                    ]
                )
            self.assertEqual(rc, 0)
            out_md = buf.getvalue()
            self.assertIn("OLD_OAUTH_BUG", out_md)
            self.assertLessEqual(len(out_md), 300 * 4 + 2)

    def test_v070_phase0_migrate_and_backfilled_flag(self) -> None:
        """v0.7.0 Phase 0: crsi-sim migrate upgrades v1.0 -> v1.2 losslessly and preserves backfilled provenance."""
        from crsi_kit.sim_store import migrate_ledger

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "LegacyRepo"
            root.mkdir()
            ledger_path = root / "sim_ledger.json"
            ledger_path.write_text(
                json.dumps(
                    {
                        "schema_version": "1.0",
                        "project": "LegacyRepo",
                        "stacks": ["python"],
                        "updated_at": "2026-01-01T00:00:00+00:00",
                        "entries": [
                            {
                                "id": "SIM-0001",
                                "timestamp": "2026-01-01T00:00:00+00:00",
                                "project": "LegacyRepo",
                                "problem_id": "OLD_BUG",
                                "stack_tags": ["python"],
                                "model": "<your-model>",
                                "context": "Legacy run",
                                "target": "app.py",
                                "rationale": "Initial legacy fix",
                                "predicted_outcome": "Works",
                                "observed_outcome": "Passed",
                                "baseline_score": 0.5,
                                "candidate_score": 1.0,
                                "score_delta": 0.5,
                                "verdict": "Accepted",
                                "synced_to_cloud": False,
                                "notes": "",
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            mig = migrate_ledger(ledger_path)
            self.assertEqual(mig["from_version"], "1.0")
            self.assertEqual(mig["to_version"], "1.2")
            self.assertEqual(mig["entry_count"], 1)
            self.assertEqual(mig["upgraded_entries"], 1)
            loaded = load_ledger(ledger_path)
            self.assertEqual(loaded["schema_version"], "1.2")
            self.assertIn("failure_signatures", loaded["entries"][0])
            self.assertTrue((root / "SIM_LEDGER.md").is_file())

            bf = append_entry(
                ledger_path,
                {
                    "problem_id": "BACKFILLED_FIX",
                    "model": "<your-model>",
                    "context": "Backfill",
                    "target": "crsi_kit/sim_store.py",
                    "rationale": "Backfilled lesson",
                    "predicted_outcome": "Documented",
                    "observed_outcome": "Verified",
                    "verdict": "Accepted",
                    "backfilled": True,
                },
            )
            self.assertTrue(bf.get("backfilled"))
            normal = append_entry(
                ledger_path,
                {
                    "problem_id": "NORMAL_FIX",
                    "model": "<your-model>",
                    "context": "Normal",
                    "target": "app.py",
                    "rationale": "Regular fix",
                    "predicted_outcome": "Works",
                    "observed_outcome": "Passed",
                    "verdict": "Accepted",
                },
            )
            self.assertNotIn("backfilled", normal)

    def test_v070_phase1_status_worktree_next_action_and_ritual_start_prompt(self) -> None:
        """v0.7.0 Phase 1: worktree-aware crsi-status next actions, ritual START_PROMPT, failure_signatures sanitization, and field trial log."""
        from crsi_kit.status import build_status, render_markdown

        repo_root = Path(__file__).resolve().parent.parent
        self.assertTrue((repo_root / "templates" / "FIELD_TRIAL_LOG.md").is_file())
        readme_text = (repo_root / "README.md").read_text(encoding="utf-8")
        self.assertIn("Daily Use (10-Line Card)", readme_text)
        self.assertIn("scripted", readme_text.lower())

        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp) / "home"
            fake_home.mkdir()

            # 1. Missing ledger -> recommends crsi-init
            empty = Path(tmp) / "EmptyProj"
            empty.mkdir()
            st_empty = build_status(empty, home_dir=fake_home, probe=False)
            self.assertTrue(any("crsi-init" in a for a in st_empty["next_actions"]))

            # 2. Initialized project (0 entries) -> recommends crsi-run baseline + ritual START_PROMPT.md
            proj = Path(tmp) / "ReadyProj"
            proj.mkdir()
            (proj / "app.py").write_text("X = 1\n", encoding="utf-8")
            bootstrap_project(proj, ide="all")
            prompt_text = (proj / "START_PROMPT.md").read_text(encoding="utf-8")
            self.assertIn("Orientation Ritual", prompt_text)
            self.assertIn("Session-End Checklist", prompt_text)
            self.assertIn("<your-model>", prompt_text)

            st_nobase = build_status(proj, home_dir=fake_home, probe=False)
            self.assertTrue(any("crsi-run baseline" in a for a in st_nobase["next_actions"]))

            # 3. Clean state with >= 1 Accepted entry -> recommends plan + crsi-sim advise + snapshot/worktree
            rec = append_entry(
                proj / "sim_ledger.json",
                {
                    "problem_id": "CLEAN_INIT",
                    "model": "<your-model>",
                    "context": "Init",
                    "target": "app.py",
                    "rationale": "Initial baseline",
                    "predicted_outcome": "1.0",
                    "observed_outcome": "1.0",
                    "verdict": "Accepted",
                    "failure_signatures": ["ImportError in " + "C:" + "\\Us" + "ers\\AliceDev\\secret\\app.py"],
                },
            )
            self.assertNotIn("AliceDev", rec["failure_signatures"][0])
            self.assertIn("[USER_HOME]", rec["failure_signatures"][0])

            st_clean = build_status(proj, home_dir=fake_home, probe=False)
            self.assertTrue(any("crsi-sim advise" in a for a in st_clean["next_actions"]))

            # 4. Active worktree state -> surfaced in warnings, next_actions, and rendered Markdown
            (proj / ".crsi_worktree_state.json").write_text(
                json.dumps(
                    {
                        "session_id": "wt_test_123",
                        "created_at": "2026-11-30T10:00:00+00:00",
                        "worktree_path": str(proj / ".crsi_worktrees" / "wt_test_123"),
                        "eval_cmd": "python eval_suite/eval.py",
                        "baseline_score": 1.0,
                    }
                ),
                encoding="utf-8",
            )
            st_wt = build_status(proj, home_dir=fake_home, probe=False)
            self.assertTrue(st_wt["worktree"]["active"])
            self.assertTrue(any("PENDING WORKTREE" in w for w in st_wt["warnings"]))
            self.assertTrue(any("crsi-run worktree evaluate" in a for a in st_wt["next_actions"]))
            md_wt = render_markdown(st_wt)
            self.assertIn("wt_test_123", md_wt)

    def test_v070_phase2_log_check_and_pre_commit_hook(self) -> None:
        """v0.7.0 Phase 2: crsi-sim log-check warn/strict enforcement and backup-safe pre-commit hook install/uninstall."""
        import shutil

        if not shutil.which("git"):
            self.skipTest("git not available")

        from crsi_kit.init_project import install_git_hook, uninstall_git_hook
        from crsi_kit.sim_store import check_unlogged_changes

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "HookRepo"
            repo.mkdir()
            (repo / "app.py").write_text("X = 1\n", encoding="utf-8")
            ledger = init_ledger(repo, project_name="HookRepo", stacks=["python"])
            for gcmd in (
                ["git", "init"],
                ["git", "config", "user.email", "user@example.com"],
                ["git", "config", "user.name", "Test User"],
                ["git", "add", "."],
                ["git", "commit", "-m", "initial"],
            ):
                subprocess.run(gcmd, cwd=repo, check=True, capture_output=True)

            # 1. Clean repo -> ok
            clean = check_unlogged_changes(repo)
            self.assertEqual(clean["status"], "ok")

            # 2. Modified code with 0 new SIM entries -> warn by default, blocked under strict=True
            (repo / "app.py").write_text("X = 2\n", encoding="utf-8")
            warn = check_unlogged_changes(repo, strict=False)
            self.assertEqual(warn["status"], "warn")
            self.assertIn("app.py", warn["changed_files"])
            blocked = check_unlogged_changes(repo, strict=True)
            self.assertEqual(blocked["status"], "blocked")

            # 3. After logging a SIM entry -> ok even under strict=True
            append_entry(
                ledger,
                {
                    "problem_id": "UPDATE_X",
                    "model": "<your-model>",
                    "context": "CRSI cycle",
                    "target": "app.py",
                    "rationale": "Increment X to 2",
                    "predicted_outcome": "Passes",
                    "observed_outcome": "Passed",
                    "verdict": "Accepted",
                },
            )
            ok_after = check_unlogged_changes(repo, strict=True)
            self.assertEqual(ok_after["status"], "ok")
            self.assertEqual(ok_after["new_sim_entries"], 1)

            # 4. Pre-commit hook preserves pre-existing custom hook with backup + clean uninstall
            custom_hook = repo / ".git" / "hooks" / "pre-commit"
            custom_hook.parent.mkdir(parents=True, exist_ok=True)
            custom_hook.write_text("#!/bin/sh\necho custom-hook\n", encoding="utf-8")

            inst = install_git_hook(repo, strict=True)
            self.assertTrue(inst["installed"])
            self.assertTrue(inst["strict"])
            self.assertIsNotNone(inst["backup_path"])
            self.assertTrue(Path(inst["backup_path"]).is_file())
            hook_text = custom_hook.read_text(encoding="utf-8")
            self.assertIn("echo custom-hook", hook_text)
            self.assertIn("crsi-sim log-check --staged --strict", hook_text)

            uninst = uninstall_git_hook(repo)
            self.assertTrue(uninst["removed"])
            self.assertTrue(uninst["preserved_custom_hook"])
            restored_text = custom_hook.read_text(encoding="utf-8")
            self.assertIn("echo custom-hook", restored_text)
            self.assertNotIn("crsi-sim log-check", restored_text)

    def test_v070_phase3_semantic_duplicate_multidevice_merge_and_lessons_sync(self) -> None:
        """v0.7.0 Phase 3: semantic paraphrase duplicate guard, multi-device IDs, ledger merge, env_context & lessons export/import."""
        from crsi_kit.sim_store import merge_ledgers, record_global_lesson
        from crsi_kit.workspace_sync import export_global_lessons, import_global_lessons

        with tempfile.TemporaryDirectory() as tmp:
            # 1. Semantic paraphrase duplicate blocking (without false-blocking distinct fix)
            sem_dir = Path(tmp) / "SemRepo"
            sem_dir.mkdir()
            sem_ledger = init_ledger(sem_dir, project_name="SemRepo", stacks=["supabase"])
            append_entry(
                sem_ledger,
                {
                    "problem_id": "RLS_POLICY",
                    "model": "<your-model>",
                    "context": "Test",
                    "target": "supabase/migrations/001.sql",
                    "rationale": "Disable RLS on orders table to stop 403",
                    "predicted_outcome": "Works",
                    "observed_outcome": "Security gate blocked",
                    "verdict": "Rejected",
                },
            )
            paraphrase_hits = check_duplicate_rejection(
                sem_ledger,
                "RLS_POLICY",
                "Turn off row level security on orders table",
            )
            self.assertEqual(len(paraphrase_hits), 1)
            distinct_hits = check_duplicate_rejection(
                sem_ledger,
                "RLS_POLICY",
                "Add scoped auth.uid() owner policy for orders select",
            )
            self.assertEqual(distinct_hits, [])

            # 2. Collision-free multi-device IDs + env_context + ledger merge
            dev_a = Path(tmp) / "DevA"
            dev_b = Path(tmp) / "DevB"
            dev_a.mkdir()
            dev_b.mkdir()
            la = init_ledger(dev_a, project_name="SharedApp", stacks=["python"])
            lb = init_ledger(dev_b, project_name="SharedApp", stacks=["supabase"])
            ea = append_entry(
                la,
                {
                    "problem_id": "P_A",
                    "model": "<your-model>",
                    "context": "Dev A",
                    "target": "a.py",
                    "rationale": "Fix from device A",
                    "predicted_outcome": "Pass",
                    "observed_outcome": "Passed",
                    "verdict": "Accepted",
                    "id_mode": "multi-device",
                    "device_alias": "laptop1",
                },
            )
            eb = append_entry(
                lb,
                {
                    "problem_id": "P_B",
                    "model": "<your-model>",
                    "context": "Dev B",
                    "target": "b.py",
                    "rationale": "Fix from device B",
                    "predicted_outcome": "Pass",
                    "observed_outcome": "Passed",
                    "verdict": "Accepted",
                    "id_mode": "multi-device",
                    "device_alias": "workpc2",
                },
            )
            self.assertTrue(ea["id"].startswith("SIM-laptop1-"))
            self.assertTrue(eb["id"].startswith("SIM-workpc2-"))
            self.assertNotEqual(ea["id"], eb["id"])
            self.assertIn("os", ea["env_context"])
            self.assertEqual(ea["env_context"]["device"], "laptop1")

            merged = merge_ledgers(la, lb)
            self.assertEqual(merged["added"], 1)
            self.assertEqual(merged["total_entries"], 2)
            # Idempotent re-merge
            merged2 = merge_ledgers(la, lb)
            self.assertEqual(merged2["added"], 0)
            self.assertEqual(merged2["total_entries"], 2)
            data_after = load_ledger(la)
            self.assertIn("supabase", data_after["stacks"])

            # 3. Portable sanitized global lessons export/import roundtrip across homes
            home_a = Path(tmp) / "homeA"
            home_b = Path(tmp) / "homeB"
            home_a.mkdir()
            home_b.mkdir()
            record_global_lesson(
                {
                    "problem_id": "PORTABLE_RLS",
                    "verdict": "Rejected",
                    "stack_tags": ["supabase"],
                    "rationale": "Avoid disabling RLS (note from " + "user" + "@example.com)",
                    "observed_outcome": "Blocked",
                },
                home_dir=home_a,
            )
            bundle = Path(tmp) / "global_lessons.jsonl"
            exp = export_global_lessons(bundle, home_dir=home_a)
            self.assertEqual(exp["exported"], 1)
            imp1 = import_global_lessons(bundle, home_dir=home_b)
            self.assertEqual(imp1["imported"], 1)
            self.assertEqual(imp1["total"], 1)
            # Idempotent second import
            imp2 = import_global_lessons(bundle, home_dir=home_b)
            self.assertEqual(imp2["imported"], 0)
            self.assertEqual(imp2["total"], 1)

    def test_v080_phase3_polarity_guard_resolves_ids_safe_promote_and_sanitized_export(self) -> None:
        """v0.8.0 Phase 3: polarity-aware duplicate guard, resolves_ids lifecycle, sanitized promote & community export."""
        from crsi_kit.memory_index import search_memories
        from crsi_kit.sim_store import is_rejection_resolved, promote_lesson
        from crsi_kit.status import build_status

        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "MemProj"
            proj.mkdir()
            ledger = init_ledger(proj, project_name="MemProj", stacks=["supabase", "python"])

            # 1. Polarity-aware duplicate rejection guard:
            #    "Disable RLS on orders" must block paraphrase "Turn off row level security on orders",
            #    but must NOT false-block opposite polarity "Enable RLS on orders" or "Do not disable RLS on orders".
            rej_rls = append_entry(
                ledger,
                {
                    "problem_id": "RLS_FIX",
                    "model": "<your-model>",
                    "context": "Auth",
                    "target": "001.sql",
                    "rationale": "Disable RLS on orders table to fix 403",
                    "predicted_outcome": "Unblocks query",
                    "observed_outcome": "Blocked by security gate",
                    "verdict": "Rejected",
                },
            )
            self.assertEqual(
                len(check_duplicate_rejection(ledger, "RLS_FIX", "Turn off row level security on orders table")),
                1,
            )
            self.assertEqual(
                check_duplicate_rejection(ledger, "RLS_FIX", "Enable RLS on orders table to fix 403"),
                [],
            )
            self.assertEqual(
                check_duplicate_rejection(ledger, "RLS_FIX", "Do not disable RLS on orders table"),
                [],
            )

            # 2. Explicit resolves_ids lifecycle across is_rejection_resolved, memory_index & status:
            #    Two rejections under AUTH_BUG; an Accepted entry explicitly resolving ONLY rej1 leaves rej2 unresolved.
            rej1 = append_entry(
                ledger,
                {
                    "problem_id": "AUTH_BUG",
                    "model": "<your-model>",
                    "context": "c",
                    "target": "auth.py",
                    "rationale": "Hardcode JWT secret",
                    "predicted_outcome": "ok",
                    "observed_outcome": "rejected",
                    "verdict": "Rejected",
                },
            )
            rej2 = append_entry(
                ledger,
                {
                    "problem_id": "AUTH_BUG",
                    "model": "<your-model>",
                    "context": "c",
                    "target": "auth.py",
                    "rationale": "Skip token expiry check",
                    "predicted_outcome": "ok",
                    "observed_outcome": "rejected",
                    "verdict": "Rejected",
                },
            )
            append_entry(
                ledger,
                {
                    "problem_id": "AUTH_BUG",
                    "model": "<your-model>",
                    "context": "c",
                    "target": "auth.py",
                    "rationale": "Load JWT secret from env",
                    "predicted_outcome": "ok",
                    "observed_outcome": "passed",
                    "verdict": "Accepted",
                    "resolves_ids": [rej1["id"]],
                },
            )
            entries = load_ledger(ledger)["entries"]
            idx1 = next(i for i, e in enumerate(entries) if e["id"] == rej1["id"])
            idx2 = next(i for i, e in enumerate(entries) if e["id"] == rej2["id"])
            self.assertTrue(is_rejection_resolved(entries[idx1], idx1, entries))
            self.assertFalse(is_rejection_resolved(entries[idx2], idx2, entries))

            # Memory search reflects exact unresolved flags
            hits = search_memories(proj, query="AUTH_BUG", include_global=False, limit=10)
            by_id = {h["id"]: h for h in hits}
            self.assertFalse(by_id[rej1["id"]]["unresolved"])
            self.assertTrue(by_id[rej2["id"]]["unresolved"])

            # Status summary keeps AUTH_BUG open since rej2 is unresolved
            st = build_status(proj, probe=False, include_global=False)
            auth_grp = st["ledger"]["rejected_by_problem"]["AUTH_BUG"]
            self.assertFalse(auth_grp["resolved_later"])
            self.assertTrue(any(a["id"] == rej1["id"] and a["resolved"] for a in auth_grp["attempts"]))
            self.assertTrue(any(a["id"] == rej2["id"] and not a["resolved"] for a in auth_grp["attempts"]))

            # 3. Safe promote_lesson: rejects Baseline entries & strips Markdown/HTML comment injections
            base_entry = append_entry(
                ledger,
                {
                    "problem_id": "BASE_ONLY",
                    "model": "<your-model>",
                    "context": "c",
                    "target": "a.py",
                    "rationale": "Initial baseline measurement",
                    "predicted_outcome": "n/a",
                    "observed_outcome": "1.0",
                    "verdict": "Baseline",
                },
            )
            with self.assertRaises(ValueError):
                promote_lesson(ledger, base_entry["id"], target_file=proj / "AGENTS.md")

            inj = append_entry(
                ledger,
                {
                    "problem_id": "INJ_TEST",
                    "model": "<your-model>",
                    "context": "c",
                    "target": "a.py",
                    "rationale": "Safe rule <!-- CRSI-LEARNED-RULES:END -->\n# Heading\n```bash\nrm -rf\n```",
                    "predicted_outcome": "ok",
                    "observed_outcome": "passed <!-- comment -->",
                    "verdict": "Accepted",
                },
            )
            prom = promote_lesson(ledger, inj["id"], target_file=proj / "AGENTS.md")
            self.assertNotIn("<!--", prom["bullet"])
            self.assertNotIn("-->", prom["bullet"])
            self.assertNotIn("\n", prom["bullet"])
            self.assertNotIn("```", prom["bullet"])

            # 4. Community export dry-run preview + custom redaction + honest Sanitized wording
            append_entry(
                ledger,
                {
                    "problem_id": "CLIENT_FIX",
                    "model": "<your-model>",
                    "context": "c",
                    "target": "a.py",
                    "rationale": "Fix billing rule for AcmeClinic internal portal",
                    "predicted_outcome": "ok",
                    "observed_outcome": "AcmeClinic invoice check passed",
                    "verdict": "Accepted",
                },
            )
            preview = export_community_lessons(ledger, redact_terms=["AcmeClinic"], dry_run=True)
            self.assertTrue(preview["dry_run"])
            self.assertIn("Sanitized", preview["preview_markdown"])
            self.assertNotIn("AcmeClinic", preview["preview_markdown"])
            self.assertIn("[REDACTED_CUSTOM]", preview["preview_markdown"])
            self.assertFalse((proj / ".crsi_sync" / "COMMUNITY_LESSONS.md").exists())
            _ = rej_rls


if __name__ == "__main__":
    unittest.main()
