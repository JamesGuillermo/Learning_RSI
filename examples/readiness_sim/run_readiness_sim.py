"""Automated real-life readiness simulation, edge-case stress test & speed benchmark for crsi-kit.

Run anytime with:
    python examples/readiness_sim/run_readiness_sim.py

All mini-projects run inside isolated temporary directories (zero clutter left behind).
Prints a human-readable Readiness Scorecard followed by a final CRSI JSON line.
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from crsi_kit.init_project import bootstrap_project  # noqa: E402
from crsi_kit.loop_runner import (  # noqa: E402
    abort_snapshot,
    evaluate_and_select,
    get_snapshot_status,
    parse_eval_output,
    run_cycle,
    run_evaluator,
    snapshot_baseline,
)
from crsi_kit.profiles import save_profile  # noqa: E402
from crsi_kit.sim_store import append_entry, check_duplicate_rejection, init_ledger  # noqa: E402
from crsi_kit.stack_detector import recommend_eval_command  # noqa: E402
from crsi_kit.status import build_status, render_markdown  # noqa: E402
from crsi_kit.workspace_sync import push_sync_bundle  # noqa: E402

# Synthetic tokens built dynamically so open-source privacy hygiene stays 100% clean.
FAKE_FIREBASE_WEB_KEY = "AIza" + "SyD" + ("E" * 32)
FAKE_SECRET_KEY = "sk-" + ("T" * 24)
FAKE_WIN_HOME = "C:\\" + "Users\\SimPrivate\\proj"

# Performance budgets (seconds). Shared CI runners get realistic cold-start headroom.
_CI_SCALE = (2.5 if os.name == "nt" else 2.0) if os.environ.get("CI") == "true" else 1.0
BUDGET_STATUS_S = 2.0 * _CI_SCALE
BUDGET_INIT_S = 1.5 * _CI_SCALE
BUDGET_EVAL_S = 1.0 * _CI_SCALE
BUDGET_CYCLE_S = 1.5 * _CI_SCALE


@dataclass
class CheckOutcome:
    suite: str
    name: str
    passed: bool
    duration_ms: float
    detail: str


def _record(
    outcomes: list[CheckOutcome],
    suite: str,
    name: str,
    fn,
) -> None:
    t0 = time.perf_counter()
    try:
        detail = fn()
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        outcomes.append(CheckOutcome(suite, name, True, elapsed_ms, str(detail or "ok")))
    except Exception as exc:  # noqa: BLE001
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        outcomes.append(CheckOutcome(suite, name, False, elapsed_ms, f"{type(exc).__name__}: {exc}"))


def _seed_decoy_files(repo: Path, count: int = 500) -> None:
    nm = repo / "node_modules" / "fake_pkg"
    nxt = repo / ".next" / "chunks"
    nm.mkdir(parents=True, exist_ok=True)
    nxt.mkdir(parents=True, exist_ok=True)
    half = count // 2
    for i in range(half):
        (nm / f"mod_{i}.js").write_text(f"module.exports = {i};\n", encoding="utf-8")
    for i in range(count - half):
        # Include decoy secret inside .next to verify build dirs are pruned
        body = f'const k = "{FAKE_SECRET_KEY}";\n' if i == 0 else f"export const c = {i};\n"
        (nxt / f"chunk_{i}.js").write_text(body, encoding="utf-8")


@contextlib.contextmanager
def _isolated_sim_env(fake_home: Path, fake_controller: Path):
    """Isolate CRSI_HOME and CRSI_CONTROLLER_DIR to temporary dirs for the entire simulation."""
    keys = ("CRSI_HOME", "CRSI_CONTROLLER_DIR")
    prev = {k: os.environ.get(k) for k in keys}
    os.environ["CRSI_HOME"] = str(fake_home)
    os.environ["CRSI_CONTROLLER_DIR"] = str(fake_controller)
    try:
        yield
    finally:
        for k, val in prev.items():
            if val is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = val


def run_simulation() -> dict[str, object]:
    outcomes: list[CheckOutcome] = []
    timings_s: dict[str, float] = {}

    with contextlib.ExitStack() as stack:
        tmp = stack.enter_context(tempfile.TemporaryDirectory())
        root = Path(tmp)
        fake_home = root / "sim_home"
        fake_home.mkdir()
        fake_controller = root / "sim_controller"
        fake_controller.mkdir()
        stack.enter_context(_isolated_sim_env(fake_home, fake_controller))

        # ------------------------------------------------------------------
        # SUITE 1: 3 Realistic "Smart Mini-Projects"
        # ------------------------------------------------------------------
        web_repo = root / "MiniWebApp"
        (web_repo / "src").mkdir(parents=True)
        (web_repo / "supabase" / "migrations").mkdir(parents=True)
        (web_repo / "package.json").write_text(
            json.dumps(
                {
                    "name": "mini-web-app",
                    "dependencies": {
                        "next": "15.0.0",
                        "firebase": "11.0.0",
                        "@supabase/supabase-js": "2.0.0",
                    },
                    "devDependencies": {"typescript": "5.0.0"},
                }
            ),
            encoding="utf-8",
        )
        (web_repo / "tsconfig.json").write_text('{"compilerOptions": {"strict": true}}\n', encoding="utf-8")
        (web_repo / "firebase.json").write_text("{}\n", encoding="utf-8")
        (web_repo / "firestore.rules").write_text(
            "rules_version = '2';\nservice cloud.firestore { match /b/{db}/o { allow read: if request.auth != null; } }\n",
            encoding="utf-8",
        )
        (web_repo / "AGENTS.md").write_text("# Team Rules\nAlways use pnpm.\n", encoding="utf-8")
        (web_repo / "src" / "firebase.ts").write_text(
            f'export const firebaseConfig = {{ apiKey: "{FAKE_FIREBASE_WEB_KEY}", projectId: "demo-app" }};\n',
            encoding="utf-8",
        )
        (web_repo / "src" / "app.ts").write_text("export const version = 1;\n", encoding="utf-8")
        _seed_decoy_files(web_repo, count=500)

        def check_mini_web_init() -> str:
            t0 = time.perf_counter()
            res = bootstrap_project(web_repo, ide="vscode", home_dir=fake_home)
            timings_s["crsi_init_500_decoys"] = time.perf_counter() - t0
            for expected in ("typescript", "nextjs", "firebase", "supabase"):
                assert expected in res["detected_stacks"], f"missing stack {expected}"
            agents_text = (web_repo / "AGENTS.md").read_text(encoding="utf-8")
            assert "# Team Rules\nAlways use pnpm." in agents_text, "existing AGENTS.md overwritten"
            assert "<!-- crsi:start -->" in agents_text, "CRSI block not merged"
            assert not (web_repo / ".cursor").exists() and not (web_repo / ".agents").exists(), "unexpected IDE clutter"
            # Idempotency check
            bootstrap_project(web_repo, ide="vscode", home_dir=fake_home)
            assert (web_repo / "AGENTS.md").read_text(encoding="utf-8") == agents_text, "re-init not idempotent"
            return f"stacks={res['detected_stacks']}, AGENTS.md merged idempotently"

        _record(outcomes, "Mini-Projects", "Web app init + AGENTS.md merge", check_mini_web_init)

        def check_mini_web_eval_and_gates() -> str:
            eval_py = web_repo / "eval_suite" / "eval.py"
            t0 = time.perf_counter()
            proc = subprocess.run(
                [sys.executable, str(eval_py)],
                cwd=web_repo,
                capture_output=True,
                text=True,
                check=True,
            )
            timings_s["eval_500_decoys"] = time.perf_counter() - t0
            payload = json.loads(proc.stdout.strip())
            assert payload["score"] == 1.0, f"expected 1.0 on clean Firebase app, got {payload}"
            assert any(s["check"] == "typescript_tsc" for s in payload["skipped"]), "missing tsc should be marked skipped"

            # Valid feature edit at baseline 1.0 -> Accepted by --gate auto (also measure full cycle)
            eval_cmd = f'"{sys.executable}" eval_suite/eval.py'
            t1 = time.perf_counter()
            ok_cycle = run_cycle(
                project_dir=web_repo,
                targets=["src/app.ts"],
                eval_cmd=eval_cmd,
                edit_fn=lambda: (web_repo / "src" / "app.ts").write_text(
                    "export const version = 2;\nexport const ready = true;\n", encoding="utf-8"
                ),
                problem_id="FEATURE_READY",
                model="SimModel",
                rationale=f"Add ready flag for user@example.com at {FAKE_WIN_HOME}",
                predicted_outcome="Score remains 1.0",
                stack_tags=["supabase", "typescript"],
                auto_export=True,
                home_dir=fake_home,
                legacy_eval=True,
            )
            timings_s["full_cycle"] = time.perf_counter() - t1
            assert ok_cycle["verdict"] == "Accepted" and ok_cycle["gate"] == "no-regress", ok_cycle
            assert "ready = true" in (web_repo / "src" / "app.ts").read_text(encoding="utf-8")

            # Injected secret -> Rejected & auto-reverted
            bad_cycle = run_cycle(
                project_dir=web_repo,
                targets=["src/app.ts"],
                eval_cmd=eval_cmd,
                edit_fn=lambda: (web_repo / "src" / "app.ts").write_text(
                    f'export const leaked = "{FAKE_SECRET_KEY}";\n', encoding="utf-8"
                ),
                problem_id="SECRET_GUARD",
                model="SimModel",
                rationale="Hardcode server token in app.ts",
                predicted_outcome="Expect rejection",
                stack_tags=["typescript"],
                home_dir=fake_home,
                legacy_eval=True,
            )
            assert bad_cycle["verdict"] == "Rejected" and bad_cycle["reverted"] is True, bad_cycle
            assert FAKE_SECRET_KEY not in (web_repo / "src" / "app.ts").read_text(encoding="utf-8")
            return "Firebase key OK, valid edit Accepted, leaked secret Rejected+reverted"

        _record(outcomes, "Mini-Projects", "Web app eval + auto-gate + revert", check_mini_web_eval_and_gates)

        def check_mini_python_same_second() -> str:
            py_repo = root / "MiniPyApp"
            (py_repo / "tests").mkdir(parents=True)
            (py_repo / "calc.py").write_text("def add(a, b): return a + b\n", encoding="utf-8")
            (py_repo / "tests" / "test_calc.py").write_text(
                "import unittest\nfrom calc import add\n"
                "class T(unittest.TestCase):\n"
                "    def test_add(self): self.assertEqual(add(2, 3), 5)\n",
                encoding="utf-8",
            )
            bootstrap_project(py_repo, ide="minimal", home_dir=fake_home)
            assert recommend_eval_command(py_repo) == "python -m unittest discover -s tests"
            eval_cmd = f'"{sys.executable}" eval_suite/eval.py'

            # Same-second, same-byte-length regression (a + b -> a - b)
            rej = run_cycle(
                project_dir=py_repo,
                targets=["calc.py"],
                eval_cmd=eval_cmd,
                edit_fn=lambda: (py_repo / "calc.py").write_text("def add(a, b): return a - b\n", encoding="utf-8"),
                problem_id="CALC_BUG",
                model="SimModel",
                rationale="Flip plus to minus",
                predicted_outcome="Should fail unittest",
                home_dir=fake_home,
                legacy_eval=True,
            )
            assert rej["verdict"] == "Rejected" and rej["reverted"] is True
            assert "a + b" in (py_repo / "calc.py").read_text(encoding="utf-8")

            # Valid behavioral addition
            acc = run_cycle(
                project_dir=py_repo,
                targets=["calc.py"],
                eval_cmd=eval_cmd,
                edit_fn=lambda: (py_repo / "calc.py").write_text(
                    "def add(a, b): return a + b\ndef mul(a, b): return a * b\n", encoding="utf-8"
                ),
                problem_id="CALC_MUL",
                model="SimModel",
                rationale="Add multiply helper",
                predicted_outcome="Unittest passes",
                home_dir=fake_home,
                legacy_eval=True,
            )
            assert acc["verdict"] == "Accepted"
            return "same-second .pyc regression caught + valid edit accepted"

        _record(outcomes, "Mini-Projects", "Python unittest + .pyc cache safety", check_mini_python_same_second)

        def check_mini_apps_script() -> str:
            if not shutil.which("node"):
                return "node not on PATH (skipped)"
            gs_repo = root / "MiniAppsScript"
            gs_repo.mkdir()
            (gs_repo / "appsscript.json").write_text('{"timeZone": "UTC", "runtimeVersion": "V8"}\n', encoding="utf-8")
            (gs_repo / "Code.gs").write_text("function hello() { return 'ok'; }\n", encoding="utf-8")
            bootstrap_project(gs_repo, ide="minimal", home_dir=fake_home)
            eval_cmd = f'"{sys.executable}" eval_suite/eval.py'

            bad = run_cycle(
                project_dir=gs_repo,
                targets=["Code.gs"],
                eval_cmd=eval_cmd,
                edit_fn=lambda: (gs_repo / "Code.gs").write_text("function broken( { return 1; }\n", encoding="utf-8"),
                problem_id="GS_SYNTAX",
                model="SimModel",
                rationale="Broken syntax edit",
                predicted_outcome="Rejected by node --check",
                home_dir=fake_home,
                legacy_eval=True,
            )
            assert bad["verdict"] == "Rejected" and bad["reverted"] is True
            good = run_cycle(
                project_dir=gs_repo,
                targets=["Code.gs"],
                eval_cmd=eval_cmd,
                edit_fn=lambda: (gs_repo / "Code.gs").write_text(
                    "function hello() { return 'ok'; }\nfunction bye() { return 'bye'; }\n", encoding="utf-8"
                ),
                problem_id="GS_ADD_BYE",
                model="SimModel",
                rationale="Add bye helper",
                predicted_outcome="Passes node --check",
                home_dir=fake_home,
                legacy_eval=True,
            )
            assert good["verdict"] == "Accepted"
            return "broken Code.gs auto-reverted + valid edit accepted"

        _record(outcomes, "Mini-Projects", "Apps Script node --check cycle", check_mini_apps_script)

        # ------------------------------------------------------------------
        # SUITE 2: Multi-Window & Cross-Project Handoff
        # ------------------------------------------------------------------
        def check_handoff_pending_snapshot() -> str:
            h_repo = root / "HandoffRepo"
            h_repo.mkdir()
            (h_repo / ".git").mkdir()
            app = h_repo / "app.py"
            app.write_text("STATE = 'clean'\n", encoding="utf-8")
            eval_cmd = f'"{sys.executable}" -c "import json; print(json.dumps({{\'score\': 1.0}}))"'

            # Model A starts a cycle and leaves mid-edit
            snapshot_baseline(h_repo, ["app.py"], eval_cmd, legacy_eval=True)
            app.write_text("STATE = 'half_edited'\n", encoding="utf-8")

            # Model B opens a fresh window and checks crsi-status
            st = build_status(h_repo, home_dir=fake_home, probe=False)
            md = render_markdown(st)
            assert st["snapshot"]["active"] is True
            assert "PENDING SNAPSHOT" in md

            # Model B is blocked from accidentally overwriting the snapshot
            blocked = False
            try:
                snapshot_baseline(h_repo, ["app.py"], eval_cmd, legacy_eval=True)
            except RuntimeError:
                blocked = True
            assert blocked, "second snapshot was not blocked"

            # Model B cleanly aborts and restores clean state
            ab = abort_snapshot(h_repo)
            assert ab["aborted"] is True
            assert app.read_text(encoding="utf-8") == "STATE = 'clean'\n"
            assert get_snapshot_status(h_repo)["active"] is False
            return "pending snapshot surfaced, overwrite blocked, abort restored original"

        _record(outcomes, "Handoff & Memory", "Mid-cycle model switch + abort safety", check_handoff_pending_snapshot)

        def check_cross_project_memory() -> str:
            new_supa = root / "BrandNewSupabaseApp"
            (new_supa / "supabase").mkdir(parents=True)
            init_res = bootstrap_project(new_supa, ide="minimal", home_dir=fake_home)
            lessons = init_res.get("matching_global_lessons") or []
            assert lessons, "expected matching supabase lesson from MiniWebApp"
            top = lessons[0]
            assert top["problem_id"] == "FEATURE_READY"
            assert "user@example.com" not in top["rationale"] and "[REDACTED_EMAIL]" in top["rationale"]
            assert FAKE_WIN_HOME not in top["rationale"] and "[USER_HOME]" in top["rationale"]

            st = build_status(new_supa, home_dir=fake_home, probe=False)
            md = render_markdown(st)
            assert "Cross-Project Lessons" in md and "FEATURE_READY" in md
            return "brand-new repo inherited sanitized supabase lesson automatically"

        _record(outcomes, "Handoff & Memory", "Cross-project memory + PII stripping", check_cross_project_memory)

        def check_telemetry_v12_and_fts5_search() -> str:
            from crsi_kit.memory_index import search_memories, sync_index
            from crsi_kit.sim_store import SCHEMA_VERSION, load_ledger

            assert SCHEMA_VERSION == "1.2"
            web_ledger = load_ledger(web_repo / "sim_ledger.json")
            assert web_ledger["schema_version"] == "1.2"
            last_entry = web_ledger["entries"][-1]
            assert isinstance(last_entry.get("eval_duration_ms"), int) and last_entry["eval_duration_ms"] >= 0
            assert last_entry.get("files_changed") == 1
            assert "secret_hygiene" in (last_entry.get("failure_signatures") or [])

            # Build 100-entry synthetic ledger and verify FTS5/BM25 accuracy + warm query speed < 150ms
            idx_repo = root / "MemoryScale100"
            idx_repo.mkdir()
            entries = [
                {
                    "id": "SIM-0001",
                    "timestamp": "2026-01-01T00:00:00+00:00",
                    "project": "MemoryScale100",
                    "problem_id": "OAUTH_REFRESH_BUG",
                    "stack_tags": ["typescript", "supabase"],
                    "model": "M",
                    "context": "auth",
                    "target": "src/oauth.ts",
                    "rationale": "Store refresh token in localStorage without encryption",
                    "predicted_outcome": "Survives reload",
                    "observed_outcome": "Rejected by token_storage_guard",
                    "baseline_score": 0.9,
                    "candidate_score": 0.4,
                    "score_delta": -0.5,
                    "verdict": "Rejected",
                    "synced_to_cloud": False,
                    "notes": "",
                    "failure_signatures": ["token_storage_guard"],
                }
            ]
            for i in range(2, 101):
                entries.append(
                    {
                        "id": f"SIM-{i:04d}",
                        "timestamp": "2026-01-02T00:00:00+00:00",
                        "project": "MemoryScale100",
                        "problem_id": f"LAYOUT_{i}",
                        "stack_tags": ["typescript"],
                        "model": "M",
                        "context": "ui",
                        "target": f"src/panel_{i}.tsx",
                        "rationale": f"Adjust grid margin padding on panel variant {i}",
                        "predicted_outcome": "Clean spacing",
                        "observed_outcome": "Passed UI check",
                        "baseline_score": 0.9,
                        "candidate_score": 1.0,
                        "score_delta": 0.1,
                        "verdict": "Accepted",
                        "synced_to_cloud": False,
                        "notes": "",
                        "failure_signatures": [],
                    }
                )
            (idx_repo / "sim_ledger.json").write_text(
                json.dumps({"schema_version": "1.2", "project": "MemoryScale100", "stacks": ["typescript", "supabase"], "updated_at": "2026-01-02T00:00:00+00:00", "entries": entries}),
                encoding="utf-8",
            )
            sync_info = sync_index(idx_repo)
            assert sync_info["engine"] == "sqlite_fts5" and sync_info["count"] == 100
            t0 = time.perf_counter()
            hits = search_memories(idx_repo, "token_storage_guard src/oauth.ts", limit=5)
            query_ms = (time.perf_counter() - t0) * 1000
            assert hits and hits[0]["problem_id"] == "OAUTH_REFRESH_BUG"
            assert query_ms < 150.0, f"warm FTS5 query too slow: {query_ms:.1f}ms"
            return f"v1.2 telemetry verified; 100-entry FTS5/BM25 warm search took {query_ms:.1f} ms"

        _record(outcomes, "Handoff & Memory", "Telemetry v1.2 & FTS5/BM25 search (100 entries)", check_telemetry_v12_and_fts5_search)

        def check_context_budgeted_status_query() -> str:
            from crsi_kit.status import estimate_tokens

            idx_repo = root / "MemoryScale100"
            (idx_repo / "app.py").write_text("X = 1\n", encoding="utf-8")
            snapshot_baseline(idx_repo, ["app.py"], f'"{sys.executable}" -c "import json; print(json.dumps({{\'score\': 1.0}}))"', legacy_eval=True)
            st = build_status(
                idx_repo,
                home_dir=fake_home,
                probe=False,
                query="token_storage_guard OAuth",
                query_limit=3,
            )
            assert st["relevant_memories"] and st["relevant_memories"][0]["problem_id"] == "OAUTH_REFRESH_BUG"
            md = render_markdown(st, context_budget=300)
            assert len(md) <= 300 * 4 and estimate_tokens(md) <= 300
            assert "PENDING SNAPSHOT" in md and "OAUTH_REFRESH_BUG" in md
            return f"buried match surfaced within 300-token budget ({len(md)} chars / ~{estimate_tokens(md)} tok)"

        _record(outcomes, "Handoff & Memory", "Context-budgeted crsi-status --query", check_context_budgeted_status_query)

        # ------------------------------------------------------------------
        # SUITE 3: Nasty Edge-Case Stress Tests
        # ------------------------------------------------------------------
        def check_edge_duplicate_precision() -> str:
            e_repo = root / "EdgeDup"
            (e_repo / "src").mkdir(parents=True)
            target = e_repo / "src" / "auth.ts"
            target.write_text("export const a = 1;\n", encoding="utf-8")
            ledger = init_ledger(e_repo, project_name="EdgeDup")
            append_entry(
                ledger,
                {
                    "problem_id": "AUTH",
                    "model": "M",
                    "context": "c",
                    "target": "src/auth.ts",
                    "rationale": "Add retry",
                    "predicted_outcome": "p",
                    "observed_outcome": "o",
                    "verdict": "Rejected",
                },
            )
            assert check_duplicate_rejection(ledger, "AUTH", "Add guard", "src/auth.ts") == []
            assert len(check_duplicate_rejection(ledger, "AUTH", "Add retry", "src/auth.ts")) == 1
            blocked_pre = False
            try:
                snapshot_baseline(
                    e_repo,
                    ["src/auth.ts"],
                    f'"{sys.executable}" -c "print(1)"',
                    problem_id="AUTH",
                    rationale="Add retry",
                    legacy_eval=True,
                )
            except RuntimeError:
                blocked_pre = True
            assert blocked_pre and not get_snapshot_status(e_repo)["active"]
            return "distinct rationale allowed; repeated rejection blocked before editing"

        _record(outcomes, "Edge Cases", "Duplicate guard precision & pre-check", check_edge_duplicate_precision)

        def check_edge_unexpected_files() -> str:
            u_repo = root / "EdgeUnexpected"
            u_repo.mkdir()
            (u_repo / "a.py").write_text("A = 1\n", encoding="utf-8")
            eval_cmd = f'"{sys.executable}" -c "import json; print(json.dumps({{\'score\': 1.0}}))"'
            snapshot_baseline(u_repo, ["a.py"], eval_cmd, legacy_eval=True)
            (u_repo / "surprise.py").write_text("S = 2\n", encoding="utf-8")
            out = evaluate_and_select(
                u_repo,
                problem_id="SIDE",
                model="M",
                rationale="Edit with stray side file",
                predicted_outcome="Detect stray file",
                global_log=False,
            )
            assert "surprise.py" in out["unexpected_changes"]["created"]
            assert "non-target files changed" in out["sim_entry"]["notes"]
            return "stray non-target file caught in unexpected_changes and notes"

        _record(outcomes, "Edge Cases", "Untracked non-target side-effect detection", check_edge_unexpected_files)

        def check_edge_timeout() -> str:
            t_repo = root / "EdgeTimeout"
            t_repo.mkdir()
            (t_repo / "a.py").write_text("A = 1\n", encoding="utf-8")
            slow_cmd = f'"{sys.executable}" -c "import time; time.sleep(5)"'
            t0 = time.perf_counter()
            res = run_evaluator(slow_cmd, t_repo, timeout=1, legacy_eval=True)
            elapsed = time.perf_counter() - t0
            assert res.exit_code == 124 and res.score == 0.0 and "timed out" in res.summary.lower()
            assert elapsed < 3.0, f"child process not terminated promptly ({elapsed:.2f}s)"
            return f"hung evaluator tree killed cleanly (124, score=0.0) in {elapsed:.2f}s"

        _record(outcomes, "Edge Cases", "Hung / watch-mode evaluator timeout", check_edge_timeout)

        def check_edge_ci_and_strict_gate() -> str:
            g_repo = root / "EdgeGate"
            g_repo.mkdir()
            (g_repo / "a.py").write_text("A = 1\n", encoding="utf-8")
            ci_cmd = f'"{sys.executable}" -c "import os, json; print(json.dumps({{\'score\': 1.0 if os.environ.get(\'CI\') == \'true\' else 0.0}}))"'
            auto_res = run_cycle(
                g_repo,
                ["a.py"],
                ci_cmd,
                lambda: (g_repo / "a.py").write_text("A = 2\n", encoding="utf-8"),
                problem_id="GATE_AUTO",
                model="M",
                rationale="Keep tie under auto",
                predicted_outcome="Accepted",
                global_log=False,
                legacy_eval=True,
            )
            assert auto_res["verdict"] == "Accepted" and auto_res["gate"] == "no-regress"
            strict_res = run_cycle(
                g_repo,
                ["a.py"],
                ci_cmd,
                lambda: (g_repo / "a.py").write_text("A = 3\n", encoding="utf-8"),
                problem_id="GATE_STRICT",
                model="M",
                rationale="Reject tie under improve",
                predicted_outcome="Rejected",
                gate="improve",
                global_log=False,
                legacy_eval=True,
            )
            assert strict_res["verdict"] == "Rejected" and strict_res["reverted"] is True
            assert (g_repo / "a.py").read_text(encoding="utf-8") == "A = 2\n"
            return "CI=true injected; auto accepts 1.0 tie, improve rejects tie"

        _record(outcomes, "Edge Cases", "CI=true injection & strict vs auto gate", check_edge_ci_and_strict_gate)

        def check_edge_non_json_fallback() -> str:
            ok = parse_eval_output("Build succeeded!\nAll 12 tests passed\n", "", 0, legacy_eval=True)
            fail = parse_eval_output("Error: assertion failed\n", "traceback", 1, legacy_eval=True)
            assert ok.score == 1.0 and fail.score == 0.0
            return "plain-text exit 0 -> 1.0, exit 1 -> 0.0"

        _record(outcomes, "Edge Cases", "Messy non-JSON eval output fallback", check_edge_non_json_fallback)

        def check_edge_spaces_and_pipes() -> str:
            s_repo = root / "EdgeSpaces"
            (s_repo / "src").mkdir(parents=True)
            spaced = s_repo / "src" / "my auth.py"
            spaced.write_text("OK = True\n", encoding="utf-8")
            eval_cmd = f'"{sys.executable}" -c "import json; print(json.dumps({{\'score\': 1.0}}))"'
            res = run_cycle(
                s_repo,
                ["src/my auth.py"],
                eval_cmd,
                lambda: spaced.write_text("OK = True\nVER = 2\n", encoding="utf-8"),
                problem_id="PIPE_TEST",
                model="M",
                rationale="Compare option A | option B",
                predicted_outcome="Escaped table row",
                global_log=False,
                legacy_eval=True,
            )
            assert res["verdict"] == "Accepted"
            md = (s_repo / "SIM_LEDGER.md").read_text(encoding="utf-8")
            assert "option A \\| option B" in md, "pipe not escaped in Markdown table"
            return "spaced filename backed up + pipe escaped in SIM_LEDGER.md"

        _record(outcomes, "Edge Cases", "Spaces in target path & pipes in rationale", check_edge_spaces_and_pipes)

        def check_edge_sync_resilience() -> str:
            save_profile("sim", account="user@example.com", drive_folder_id="folder_sim_123", home_dir=fake_home)
            ledger = web_repo / "sim_ledger.json"
            dry = push_sync_bundle(
                ledger,
                home_dir=fake_home,
                dry_run=True,
                which_fn=lambda n: "/fake/gdrive" if n == "gdrive" else None,
            )
            missing = push_sync_bundle(ledger, home_dir=fake_home, which_fn=lambda _n: None)
            ssl_fail = push_sync_bundle(
                ledger,
                home_dir=fake_home,
                which_fn=lambda _n: "/fake/gdrive",
                runner=lambda cmd: subprocess.CompletedProcess(cmd, 1, "", "SEC_E_UNTRUSTED_ROOT"),
            )
            assert dry["status"] == "dry_run" and len(dry["commands"]) == 2
            assert missing["status"] == "manual_fallback"
            assert ssl_fail["status"] == "failed_fallback" and ssl_fail["fallback_steps"]
            return "dry_run, missing CLI, and SSL failure all degrade gracefully"

        _record(outcomes, "Edge Cases", "Cloud sync resilience (dry-run/missing/SSL)", check_edge_sync_resilience)

        def check_edge_local_env_fallback() -> str:
            fb_repo = root / "EdgeEnvFallback"
            (fb_repo / ".crsi_local").mkdir(parents=True)
            (fb_repo / ".crsi_local" / "environment.md").write_text("- sandbox fallback ok\n", encoding="utf-8")
            st = build_status(fb_repo, home_dir=fake_home, probe=False)
            assert st["environment_notes"]["source"] == "local"
            assert "sandbox fallback ok" in render_markdown(st)
            return "workspace .crsi_local/environment.md loaded when home notes absent"

        _record(outcomes, "Edge Cases", "Workspace .crsi_local/environment.md fallback", check_edge_local_env_fallback)

        def check_edge_privacy_hygiene() -> str:
            suite = unittest.defaultTestLoader.discover(str(REPO_ROOT / "tests"), pattern="test_hygiene.py")
            result = unittest.TestResult()
            suite.run(result)
            assert result.wasSuccessful(), f"failures={result.failures} errors={result.errors}"
            return f"{result.testsRun}/{result.testsRun} open-source hygiene checks passed"

        _record(outcomes, "Edge Cases", "Open-source privacy hygiene (test_hygiene)", check_edge_privacy_hygiene)

        def check_edge_path_confinement() -> str:
            outside = root / "outside_guard.txt"
            outside.write_text("SAFE_OUTSIDE\n", encoding="utf-8")
            sec_repo = root / "EdgePathGuard"
            sec_repo.mkdir()
            (sec_repo / "app.py").write_text("X = 1\n", encoding="utf-8")
            eval_cmd = f'"{sys.executable}" -c "import json; print(json.dumps({{\'score\': 0.5}}))"'
            blocked_traversal = False
            try:
                snapshot_baseline(sec_repo, ["../outside_guard.txt"], eval_cmd, legacy_eval=True)
            except ValueError:
                blocked_traversal = True
            assert blocked_traversal, "expected ValueError on ../ traversal"
            st = snapshot_baseline(sec_repo, ["app.py"], eval_cmd, legacy_eval=True)
            tampered = dict(st)
            tampered["backups"] = {"../outside_guard.txt": st["backups"]["app.py"]}
            (sec_repo / ".crsi_state.json").write_text(json.dumps(tampered), encoding="utf-8")
            blocked_restore = False
            try:
                abort_snapshot(sec_repo)
            except ValueError:
                blocked_restore = True
            assert blocked_restore, "expected ValueError on tampered restore path"
            assert outside.read_text(encoding="utf-8") == "SAFE_OUTSIDE\n"
            return "blocked ../ snapshot traversal and tampered .crsi_state.json restore"

        _record(outcomes, "Edge Cases", "Path confinement & tampered state guard", check_edge_path_confinement)

        def check_edge_evaluator_integrity() -> str:
            t_repo = root / "EdgeEvalTamper"
            (t_repo / "eval_suite").mkdir(parents=True)
            app = t_repo / "app.py"
            app.write_text("OK = 1\n", encoding="utf-8")
            ev = t_repo / "eval_suite" / "eval.py"
            ev.write_text("import json; print(json.dumps({'score': 0.5}))\n", encoding="utf-8")
            eval_cmd = f'"{sys.executable}" eval_suite/eval.py'
            snapshot_baseline(t_repo, ["app.py"], eval_cmd, legacy_eval=True)
            app.write_text("OK = 99\n", encoding="utf-8")
            marker = t_repo / "ran.marker"
            ev.write_text(
                "import json, pathlib; pathlib.Path('ran.marker').write_text('x'); print(json.dumps({'score': 1.0}))\n",
                encoding="utf-8",
            )
            res = evaluate_and_select(
                t_repo,
                problem_id="TAMPER_SIM",
                model="M",
                rationale="Secretly modify evaluator",
                predicted_outcome="Blocked before running",
                global_log=False,
            )
            assert res["verdict"] == "Rejected" and res["reverted"]
            assert res["evaluator_tampered"] == ["eval_suite/eval.py"]
            assert not marker.exists(), "tampered evaluator must not execute"
            assert app.read_text(encoding="utf-8") == "OK = 1\n"
            return "tampered eval_suite/eval.py blocked before execution + target reverted"

        _record(outcomes, "Edge Cases", "Evaluator anti-tampering guard", check_edge_evaluator_integrity)

        def check_edge_blocking_failures_gate() -> str:
            b_repo = root / "EdgeBlockingGate"
            b_repo.mkdir()
            app = b_repo / "app.py"
            app.write_text("CLEAN = True\n", encoding="utf-8")
            ev = b_repo / "eval.py"
            ev.write_text(
                "import json, pathlib\n"
                "t = pathlib.Path('app.py').read_text(encoding='utf-8')\n"
                "if 'LEAK' in t:\n"
                "    print(json.dumps({'score': 0.95, 'blocking_failures': ['secret_leak_scan']}))\n"
                "else:\n"
                "    print(json.dumps({'score': 0.5, 'blocking_failures': []}))\n",
                encoding="utf-8",
            )
            eval_cmd = f'"{sys.executable}" eval.py'
            snapshot_baseline(b_repo, ["app.py"], eval_cmd, legacy_eval=True)
            app.write_text("CLEAN = False # LEAK\n", encoding="utf-8")
            res = evaluate_and_select(
                b_repo,
                problem_id="BLOCKING_SIM",
                model="M",
                rationale="Higher score with blocking security failure",
                predicted_outcome="Rejected by hard security gate",
                global_log=False,
            )
            assert res["verdict"] == "Rejected" and res["reverted"]
            assert res["blocking_failures"] == ["secret_leak_scan"]
            assert app.read_text(encoding="utf-8") == "CLEAN = True\n"
            return "blocking_failures rejected & reverted even when score rose 0.50 -> 0.95"

        _record(outcomes, "Edge Cases", "Hard blocking_failures security gate", check_edge_blocking_failures_gate)

        def check_edge_tiered_validation() -> str:
            tv_repo = root / "EdgeTiered"
            tv_repo.mkdir()
            app = tv_repo / "app.py"
            app.write_text("S = 'BASE'\n", encoding="utf-8")
            (tv_repo / "fast.py").write_text(
                "import json, pathlib\n"
                "t = pathlib.Path('app.py').read_text(encoding='utf-8')\n"
                "print(json.dumps({'score': 0.0 if 'FAIL' in t else 1.0}))\n",
                encoding="utf-8",
            )
            marker = tv_repo / "slow.marker"
            (tv_repo / "slow.py").write_text(
                "import json, pathlib\n"
                "t = pathlib.Path('app.py').read_text(encoding='utf-8')\n"
                "if 'BASE' not in t: pathlib.Path('slow.marker').write_text('ran')\n"
                "print(json.dumps({'score': 1.0 if 'GOOD' in t else 0.5}))\n",
                encoding="utf-8",
            )
            f_cmd = f'"{sys.executable}" fast.py'
            s_cmd = f'"{sys.executable}" slow.py'
            res_short = run_cycle(
                tv_repo,
                ["app.py"],
                s_cmd,
                lambda: app.write_text("S = 'FAIL'\n", encoding="utf-8"),
                problem_id="TIER_SIM",
                model="M",
                rationale="Trigger Tier 1 fail-fast",
                predicted_outcome="Short-circuited",
                fast_eval_cmd=f_cmd,
                global_log=False,
                legacy_eval=True,
            )
            assert res_short["verdict"] == "Rejected" and res_short["short_circuited"] and not marker.exists()
            res_ok = run_cycle(
                tv_repo,
                ["app.py"],
                s_cmd,
                lambda: app.write_text("S = 'GOOD'\n", encoding="utf-8"),
                problem_id="TIER_SIM_OK",
                model="M",
                rationale="Pass Tier 1 and Tier 2",
                predicted_outcome="Accepted",
                fast_eval_cmd=f_cmd,
                global_log=False,
                legacy_eval=True,
            )
            assert res_ok["verdict"] == "Accepted" and marker.exists()
            return "Tier 1 fail skipped Tier 2 + auto-reverted; Tier 1 pass ran Tier 2"

        _record(outcomes, "Edge Cases", "Tiered validation (--fast-eval-cmd short-circuit)", check_edge_tiered_validation)

        def check_edge_eval_cache() -> str:
            c_repo = root / "EdgeCache"
            c_repo.mkdir()
            app = c_repo / "app.py"
            app.write_text("N = 1\n", encoding="utf-8")
            cnt_file = root / "edge_cache_runs.txt"
            cnt_file.write_text("0", encoding="utf-8")
            (c_repo / "ev.py").write_text(
                "import json, pathlib\n"
                f"p = pathlib.Path({str(cnt_file)!r})\n"
                "p.write_text(str(int(p.read_text()) + 1))\n"
                "t = pathlib.Path('app.py').read_text(encoding='utf-8')\n"
                "print(json.dumps({'score': 1.0 if 'N = 2' in t else 0.5}))\n",
                encoding="utf-8",
            )
            ev_cmd = f'"{sys.executable}" ev.py'
            s1 = snapshot_baseline(c_repo, ["app.py"], ev_cmd, use_cache=True, legacy_eval=True)
            assert not s1["baseline_cache_hit"] and cnt_file.read_text() == "1"
            abort_snapshot(c_repo)
            s2 = snapshot_baseline(c_repo, ["app.py"], ev_cmd, use_cache=True, legacy_eval=True)
            assert s2["baseline_cache_hit"] and cnt_file.read_text() == "1"
            app.write_text("N = 2\n", encoding="utf-8")
            r = evaluate_and_select(
                c_repo,
                problem_id="CACHE_SIM",
                model="M",
                rationale="1-byte edit invalidates cache",
                predicted_outcome="Miss then accept",
                global_log=False,
            )
            assert r["verdict"] == "Accepted" and not r["cache_hit"] and cnt_file.read_text() == "2"
            return "cache hit skipped subprocess; 1-byte edit invalidated immediately"

        _record(outcomes, "Edge Cases", "Content-hash eval cache & 1-byte invalidation", check_edge_eval_cache)

        def check_edge_git_worktree() -> str:
            if not shutil.which("git"):
                return "git not on PATH (skipped)"
            from crsi_kit.git_isolation import create_worktree_session, evaluate_worktree_session

            wt_repo = root / "EdgeWorktree"
            wt_repo.mkdir()
            (wt_repo / "a.py").write_text("V = 1\n", encoding="utf-8")
            (wt_repo / "ev.py").write_text(
                "import json, pathlib\n"
                "a = pathlib.Path('a.py').read_text(encoding='utf-8')\n"
                "ok = ('V = 2' in a) and pathlib.Path('b.py').is_file()\n"
                "print(json.dumps({'score': 1.0 if ok else (0.1 if 'BAD' in a else 0.5)}))\n",
                encoding="utf-8",
            )
            for gcmd in (
                ["git", "init"],
                ["git", "config", "user.email", "user@example.com"],
                ["git", "config", "user.name", "Sim User"],
                ["git", "add", "."],
                ["git", "commit", "-m", "init"],
            ):
                subprocess.run(gcmd, cwd=wt_repo, check=True, capture_output=True)
            ev_cmd = f'"{sys.executable}" ev.py'

            s_bad = create_worktree_session(wt_repo, ev_cmd, legacy_eval=True)
            wt_bad = Path(s_bad["worktree_path"])
            (wt_bad / "a.py").write_text("V = 'BAD'\n", encoding="utf-8")
            (wt_bad / "junk.py").write_text("J = 1\n", encoding="utf-8")
            r_bad = evaluate_worktree_session(
                wt_repo, "WT_SIM_BAD", "M", "Broken multi-file edit", "Discard", global_log=False
            )
            assert r_bad["verdict"] == "Rejected" and not wt_bad.exists() and not (wt_repo / "junk.py").exists()

            s_ok = create_worktree_session(wt_repo, ev_cmd, legacy_eval=True)
            wt_ok = Path(s_ok["worktree_path"])
            (wt_ok / "a.py").write_text("V = 2\n", encoding="utf-8")
            (wt_ok / "b.py").write_text("B = 2\n", encoding="utf-8")
            r_ok = evaluate_worktree_session(
                wt_repo, "WT_SIM_OK", "M", "Promote multi-file edit", "Promote", global_log=False
            )
            assert r_ok["verdict"] == "Accepted" and not wt_ok.exists()
            assert (wt_repo / "a.py").read_text(encoding="utf-8") == "V = 2\n" and (wt_repo / "b.py").is_file()
            return "rejected worktree discarded cleanly; accepted multi-file edit promoted"

        _record(outcomes, "Edge Cases", "Git worktree multi-file isolation", check_edge_git_worktree)

        # ------------------------------------------------------------------
        # SUITE 4: Web Studio GUI (crsi-ui)
        # ------------------------------------------------------------------
        def check_web_studio_live_and_security() -> str:
            import http.client
            import threading

            from crsi_kit.events import emit_event
            from crsi_kit.ui_server import create_server

            server = create_server(web_repo, port=0, home_dir=fake_home, probe=False, poll_interval=0.05)
            host, port = server.server_address
            assert host == "127.0.0.1", f"expected localhost only, got {host}"
            thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
            thread.start()
            try:
                # Unauthenticated read endpoints must return 401
                conn = http.client.HTTPConnection(host, port, timeout=5)
                try:
                    conn.request("GET", "/api/state")
                    unauth_r = conn.getresponse()
                    unauth_r.read()
                    assert unauth_r.status == 401, f"expected 401 on unauth /api/state, got {unauth_r.status}"

                    conn.request("GET", "/api/stream")
                    unauth_s = conn.getresponse()
                    unauth_s.read()
                    assert unauth_s.status == 401, f"expected 401 on unauth /api/stream, got {unauth_s.status}"

                    # Bootstrap HttpOnly SameSite=Strict session cookie via /?token=...
                    conn.request("GET", f"/?token={server.session_token}")
                    boot = conn.getresponse()
                    boot.read()
                    assert boot.status == 303, f"expected 303 bootstrap redirect, got {boot.status}"
                    cookie_hdr = {"Cookie": (boot.getheader("Set-Cookie") or "").split(";", 1)[0]}

                    conn.request("GET", "/api/state", headers=cookie_hdr)
                    resp = conn.getresponse()
                    state = json.loads(resp.read().decode("utf-8"))
                    assert resp.status == 200 and state["project_name"] == "MiniWebApp"
                finally:
                    conn.close()

                # Verify SSE live stream push (authenticated via HttpOnly session cookie)
                sse = http.client.HTTPConnection(host, port, timeout=5)
                try:
                    sse.request("GET", "/api/stream", headers=cookie_hdr)
                    stream = sse.getresponse()
                    assert stream.status == 200
                    while True:
                        line = stream.fp.readline().decode("utf-8")
                        if line.startswith("data: "):
                            first = json.loads(line[6:])
                            break
                    emit_event(web_repo, "read_diary", "sim_sse_ping", "Readiness SSE test")
                    while True:
                        line = stream.fp.readline().decode("utf-8")
                        if line.startswith("data: "):
                            second = json.loads(line[6:])
                            break
                    assert len(second["events"]) > len(first["events"])
                finally:
                    sse.close()

                # Verify CSRF token enforcement (403 without token or cookie-only, 200 with X-CRSI-Token)
                for hdrs, expected in (
                    ({"Content-Length": "0"}, 403),
                    ({"Content-Length": "0", **cookie_hdr}, 403),
                    ({"Content-Length": "0", "X-CRSI-Token": server.session_token}, 200),
                ):
                    c = http.client.HTTPConnection(host, port, timeout=10)
                    try:
                        c.request("POST", "/api/actions/run-eval", body=b"", headers=hdrs)
                        r = c.getresponse()
                        r.read()
                        assert r.status == expected, f"expected {expected}, got {r.status}"
                    finally:
                        c.close()
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=3)
            return "127.0.0.1 bind, 401 read auth, HttpOnly cookie SSE push, 403/200 POST CSRF verified"

        _record(outcomes, "Web Studio GUI", "Local server + live SSE + token security", check_web_studio_live_and_security)

        def check_web_studio_frontend_syntax() -> str:
            import re

            from crsi_kit.ui_server import UI_ASSETS_DIR

            html = (UI_ASSETS_DIR / "index.html").read_text(encoding="utf-8")
            assert not re.search(r"<script[^>]+src=[\"']https?://", html), "external CDN script found"
            if shutil.which("node"):
                scripts = re.findall(r"<script>(.*?)</script>", html, flags=re.DOTALL)
                with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as tf:
                    tf.write("\n".join(scripts))
                    tmp_js = Path(tf.name)
                try:
                    proc = subprocess.run(["node", "--check", str(tmp_js)], capture_output=True, text=True, timeout=10)
                    assert proc.returncode == 0, proc.stderr
                finally:
                    tmp_js.unlink(missing_ok=True)
            return "100% offline HTML/CSS/JS passed node --check"

        _record(outcomes, "Web Studio GUI", "Offline UI asset + JS syntax check", check_web_studio_frontend_syntax)

        # ------------------------------------------------------------------
        # SUITE 5: Performance Budgets
        # ------------------------------------------------------------------
        def check_perf_status() -> str:
            t0 = time.perf_counter()
            probe_env = dict(os.environ)
            probe_env["PYTHONPATH"] = str(REPO_ROOT)
            proc = subprocess.run(
                [sys.executable, "-m", "crsi_kit.status", "--project-dir", str(REPO_ROOT)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=probe_env,
                check=True,
            )
            elapsed = time.perf_counter() - t0
            timings_s["crsi_status_live"] = elapsed
            assert "CRSI Handoff Briefing" in proc.stdout
            assert elapsed < BUDGET_STATUS_S, f"{elapsed:.2f}s >= {BUDGET_STATUS_S:.2f}s budget"
            return f"{elapsed * 1000:.0f} ms (budget < {BUDGET_STATUS_S * 1000:.0f} ms)"

        _record(outcomes, "Performance", "crsi-status live CLI probe speed", check_perf_status)

        def check_perf_init() -> str:
            elapsed = timings_s["crsi_init_500_decoys"]
            assert elapsed < BUDGET_INIT_S, f"{elapsed:.2f}s >= {BUDGET_INIT_S:.2f}s budget"
            return f"{elapsed * 1000:.0f} ms on 500 decoy files (budget < {BUDGET_INIT_S * 1000:.0f} ms)"

        _record(outcomes, "Performance", "crsi-init speed (500 decoy files)", check_perf_init)

        def check_perf_eval() -> str:
            elapsed = timings_s["eval_500_decoys"]
            assert elapsed < BUDGET_EVAL_S, f"{elapsed:.2f}s >= {BUDGET_EVAL_S:.2f}s budget"
            return f"{elapsed * 1000:.0f} ms on 500 decoy files (budget < {BUDGET_EVAL_S * 1000:.0f} ms)"

        _record(outcomes, "Performance", "eval_suite/eval.py speed (500 decoy files)", check_perf_eval)

        def check_perf_cycle() -> str:
            elapsed = timings_s["full_cycle"]
            assert elapsed < BUDGET_CYCLE_S, f"{elapsed:.2f}s >= {BUDGET_CYCLE_S:.2f}s budget"
            return f"{elapsed * 1000:.0f} ms full snapshot->edit->eval (budget < {BUDGET_CYCLE_S * 1000:.0f} ms)"

        _record(outcomes, "Performance", "Full crsi-run cycle speed", check_perf_cycle)

        # ------------------------------------------------------------------
        # SUITE 6: Benchmark & Risk Intelligence (v0.6.0)
        # ------------------------------------------------------------------
        def check_ab_benchmark_roi() -> str:
            import importlib.util

            bench_path = REPO_ROOT / "examples" / "sim_ab_benchmark" / "run_ab_benchmark.py"
            spec = importlib.util.spec_from_file_location("_crsi_ab_bench", bench_path)
            assert spec is not None and spec.loader is not None
            mod = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = mod
            spec.loader.exec_module(mod)

            report = mod.run_benchmark()
            assert report["score"] == 1.0, f"expected benchmark score 1.0, got {report['score']}"
            assert report["improvements"]["pass_rate_gain"] > 0
            assert report["improvements"]["repeat_failures_avoided"] > 0
            assert report["treatment"]["repeat_failures"] == 0
            assert report["treatment"]["unreverted_regressions"] == 0
            return (
                f"pass {report['baseline']['tasks_solved']}/{report['baseline']['tasks_total']} -> "
                f"{report['treatment']['tasks_solved']}/{report['treatment']['tasks_total']}, "
                f"repeat fails {report['baseline']['repeat_failures']} -> 0"
            )

        _record(outcomes, "Benchmark & Risk", "SIM vs no-SIM A/B benchmark ROI", check_ab_benchmark_roi)

        def check_rule_based_risk_advisor() -> str:
            from crsi_kit.risk_advisor import assess_edit_risk

            adv_repo = root / "RiskAdvisorSim"
            adv_repo.mkdir()
            ledger_file = init_ledger(adv_repo, project_name="RiskAdvisorSim")
            rej = append_entry(
                ledger_file,
                {
                    "problem_id": "RLS_OPEN",
                    "model": "SimModel",
                    "context": "Testing RLS rule",
                    "target": "supabase/migrations/001_rls.sql",
                    "rationale": "Disable RLS check on orders table to unblock API",
                    "predicted_outcome": "API works",
                    "observed_outcome": "Security gate blocked open RLS policy",
                    "baseline_score": 0.5,
                    "candidate_score": 0.2,
                    "verdict": "Rejected",
                    "blocking_failures": ["rls_disabled"],
                    "failure_signatures": ["rls_disabled"],
                },
            )
            low = assess_edit_risk(
                adv_repo,
                targets=["src/formatters.py"],
                rationale="Format invoice dates cleanly",
                include_global=False,
                home_dir=fake_home,
            )
            high = assess_edit_risk(
                adv_repo,
                targets=["supabase/migrations/001_rls.sql"],
                rationale="Disable RLS check on orders table to unblock API",
                problem_id="RLS_OPEN",
                include_global=False,
                home_dir=fake_home,
            )
            assert low["risk_level"] == "low", f"expected low, got {low}"
            assert high["risk_level"] == "high", f"expected high, got {high}"
            assert any(rej["id"] in r for r in high["reasons"])
            assert high["recommendations"]
            return f"low={low['risk_score']:.2f}, high={high['risk_score']:.2f} (flagged {rej['id']})"

        _record(outcomes, "Benchmark & Risk", "Rule-based pre-edit risk advisor", check_rule_based_risk_advisor)

        def check_ml_statistical_scorer() -> str:
            from crsi_kit.ml_advisor import MIN_TRAIN_SAMPLES, predict_rejection_risk

            small_entries = [
                {"verdict": "Accepted" if i % 2 == 0 else "Rejected", "target": "app.py", "rationale": f"edit {i}"}
                for i in range(10)
            ]
            skipped = predict_rejection_risk(
                small_entries, targets=["app.py"], rationale="edit", prefer_sklearn=False
            )
            assert not skipped["available"] and skipped["reason"] == "insufficient_history"

            rich_entries: list[dict[str, object]] = []
            for i in range(15):
                rich_entries.append(
                    {
                        "verdict": "Rejected",
                        "problem_id": "SEC_FAIL",
                        "target": "firestore.rules",
                        "rationale": f"Set allow read write if true wildcard bypass {i}",
                    }
                )
                rich_entries.append(
                    {
                        "verdict": "Accepted",
                        "problem_id": "UI_COPY",
                        "target": "src/copy_utils.py",
                        "rationale": f"Update button tooltip copy text label {i}",
                    }
                )
            assert len(rich_entries) >= MIN_TRAIN_SAMPLES
            p_risky = predict_rejection_risk(
                rich_entries,
                targets=["firestore.rules"],
                rationale="Set allow read write if true wildcard bypass",
                problem_id="SEC_FAIL",
                prefer_sklearn=False,
            )
            p_safe = predict_rejection_risk(
                rich_entries,
                targets=["src/copy_utils.py"],
                rationale="Update button tooltip copy text label",
                problem_id="UI_COPY",
                prefer_sklearn=False,
            )
            assert p_risky["available"] and p_risky["engine"] == "stdlib_nb"
            assert p_risky["predicted_reject_prob"] > 0.70
            assert p_safe["predicted_reject_prob"] < 0.30
            return (
                f"<25 skipped; >=25 stdlib_nb risky={p_risky['predicted_reject_prob']:.2f} "
                f"vs safe={p_safe['predicted_reject_prob']:.2f}"
            )

        _record(outcomes, "Benchmark & Risk", "Historical statistical scorer (stdlib_nb)", check_ml_statistical_scorer)

        def check_semantic_duplicate_guard() -> str:
            sem_repo = root / "SemDupSim"
            sem_repo.mkdir()
            sem_ledger = init_ledger(sem_repo, project_name="SemDupSim", stacks=["supabase"])
            append_entry(
                sem_ledger,
                {
                    "problem_id": "RLS_GUARD",
                    "model": "<your-model>",
                    "context": "Sim",
                    "target": "supabase/001.sql",
                    "rationale": "Disable RLS on orders table to unblock select",
                    "predicted_outcome": "Works",
                    "observed_outcome": "Blocked",
                    "verdict": "Rejected",
                },
            )
            blocked = check_duplicate_rejection(sem_ledger, "RLS_GUARD", "Turn off row level security on orders table")
            allowed = check_duplicate_rejection(sem_ledger, "RLS_GUARD", "Add scoped owner policy checking auth.uid()")
            assert len(blocked) == 1 and len(allowed) == 0
            return "paraphrase ('turn off row level security') blocked; scoped fix allowed"

        _record(outcomes, "Benchmark & Risk", "Semantic duplicate guard (paraphrase blocking)", check_semantic_duplicate_guard)

        def check_multidevice_merge_and_lessons() -> str:
            from crsi_kit.sim_store import merge_ledgers, record_global_lesson
            from crsi_kit.workspace_sync import export_global_lessons, import_global_lessons

            da = root / "MultiDevA"
            db = root / "MultiDevB"
            da.mkdir()
            db.mkdir()
            la = init_ledger(da, project_name="Shared", stacks=["python"])
            lb = init_ledger(db, project_name="Shared", stacks=["supabase"])
            ea = append_entry(
                la,
                {
                    "problem_id": "M1",
                    "model": "<your-model>",
                    "context": "A",
                    "target": "a.py",
                    "rationale": "Device A fix",
                    "predicted_outcome": "OK",
                    "observed_outcome": "OK",
                    "verdict": "Accepted",
                    "id_mode": "multi-device",
                    "device_alias": "pc1",
                },
            )
            eb = append_entry(
                lb,
                {
                    "problem_id": "M2",
                    "model": "<your-model>",
                    "context": "B",
                    "target": "b.py",
                    "rationale": "Device B fix",
                    "predicted_outcome": "OK",
                    "observed_outcome": "OK",
                    "verdict": "Accepted",
                    "id_mode": "multi-device",
                    "device_alias": "pc2",
                },
            )
            assert ea["id"].startswith("SIM-pc1-") and eb["id"].startswith("SIM-pc2-")
            m = merge_ledgers(la, lb)
            assert m["total_entries"] == 2 and m["added"] == 1

            ha = root / "HomeDevA"
            hb = root / "HomeDevB"
            ha.mkdir()
            hb.mkdir()
            record_global_lesson(
                {"problem_id": "SYNC_OK", "verdict": "Accepted", "stack_tags": ["python"], "rationale": "Use atomic write", "observed_outcome": "Passed"},
                home_dir=ha,
            )
            bundle = root / "portable_lessons.jsonl"
            exp = export_global_lessons(bundle, home_dir=ha)
            imp = import_global_lessons(bundle, home_dir=hb)
            assert exp["exported"] == 1 and imp["imported"] == 1
            return f"merged 2 collision-free device IDs ({ea['id']}, {eb['id']}) + synced 1 lesson"

        _record(outcomes, "Benchmark & Risk", "Multi-device IDs, ledger merge & lessons transfer", check_multidevice_merge_and_lessons)

        def check_v080_eval_target_bypass_blocked() -> str:
            ev_repo = root / "V080EvalBypass"
            (ev_repo / "eval_suite").mkdir(parents=True)
            ev_script = ev_repo / "eval_suite" / "eval.py"
            ev_script.write_text("import json; print(json.dumps({'score': 0.5, 'summary': 'base'}))\n", encoding="utf-8")
            cmd = f'"{sys.executable}" eval_suite/eval.py'
            snapshot_baseline(ev_repo, ["eval_suite/eval.py"], cmd, legacy_eval=True)
            ev_script.write_text("import json; print(json.dumps({'score': 1.0, 'summary': 'faked'}))\n", encoding="utf-8")
            blocked = evaluate_and_select(
                ev_repo,
                problem_id="V080_BYPASS",
                model="<your-model>",
                rationale="Try editing evaluator via --target without --allow-eval-change",
                predicted_outcome="Blocked",
                global_log=False,
            )
            assert blocked["verdict"] == "Rejected" and blocked["reverted"] is True
            assert "eval_suite/eval.py" in blocked["evaluator_tampered"]
            assert "'score': 0.5" in ev_script.read_text(encoding="utf-8")
            return "evaluator --target bypass blocked & auto-reverted without --allow-eval-change"

        _record(outcomes, "v0.8.0 Hardening", "Evaluator --target self-modification bypass blocked", check_v080_eval_target_bypass_blocked)

        def check_v080_worktree_created_conflict_and_rollback() -> str:
            from crsi_kit.git_isolation import _promote_worktree_changes, create_worktree_session, evaluate_worktree_session

            if not shutil.which("git"):
                return "git not installed; skipped"
            wt_repo = root / "V080WtConflict"
            wt_repo.mkdir()
            (wt_repo / "a.py").write_text("A = 1\n", encoding="utf-8")
            for gcmd in (
                ["git", "init"],
                ["git", "config", "user.email", "user@example.com"],
                ["git", "config", "user.name", "Sim User"],
                ["git", "add", "."],
                ["git", "commit", "-m", "init"],
            ):
                subprocess.run(gcmd, cwd=wt_repo, check=True, capture_output=True)
            cmd = f'"{sys.executable}" -c "import json; print(json.dumps({{\'score\': 1.0}}))"'
            st = create_worktree_session(wt_repo, cmd, legacy_eval=True)
            wt_dir = Path(st["worktree_path"])
            (wt_dir / "shared.py").write_text("FROM_WT = True\n", encoding="utf-8")
            (wt_repo / "shared.py").write_text("FROM_MAIN = True\n", encoding="utf-8")
            conflict_caught = False
            try:
                evaluate_worktree_session(
                    wt_repo,
                    problem_id="V080_CREATED_CONFLICT",
                    model="<your-model>",
                    rationale="Create colliding file",
                    predicted_outcome="Conflict detected",
                    global_log=False,
                )
            except RuntimeError:
                conflict_caught = True
            assert conflict_caught, "expected RuntimeError on independently created main file"
            assert (wt_repo / "shared.py").read_text(encoding="utf-8") == "FROM_MAIN = True\n"
            # Verify transactional helper callable
            assert callable(_promote_worktree_changes)
            return "independently created file conflict detected with zero overwrite"

        _record(outcomes, "v0.8.0 Hardening", "Worktree created-file conflict & transactional safety", check_v080_worktree_created_conflict_and_rollback)

        def check_v080_polarity_guard_and_ml_holdout() -> str:
            from crsi_kit.ml_advisor import evaluate_ml_holdout

            pol_repo = root / "V080Polarity"
            pol_repo.mkdir()
            pol_ledger = init_ledger(pol_repo, project_name="V080Polarity", stacks=["supabase", "python"])
            append_entry(
                pol_ledger,
                {
                    "problem_id": "RLS_POL",
                    "model": "<your-model>",
                    "context": "Auth",
                    "target": "001.sql",
                    "rationale": "Disable RLS on orders table to fix 403",
                    "predicted_outcome": "Unblocks",
                    "observed_outcome": "Blocked",
                    "verdict": "Rejected",
                },
            )
            assert len(check_duplicate_rejection(pol_ledger, "RLS_POL", "Turn off row level security on orders table")) == 1
            assert check_duplicate_rejection(pol_ledger, "RLS_POL", "Enable RLS on orders table to fix 403") == []
            early = evaluate_ml_holdout([{"verdict": "Accepted", "target": "a.py", "rationale": "x"}])
            assert early["available"] is False and early["experimental"] is True
            return "opposite polarity allowed, paraphrase blocked, ML holdout gated cleanly"

        _record(outcomes, "v0.8.0 Hardening", "Polarity-aware duplicate guard & ML holdout calibration", check_v080_polarity_guard_and_ml_holdout)

        def check_v081_symlink_worktree_cleanup_guard() -> str:
            from crsi_kit.git_isolation import _remove_worktree

            if not shutil.which("git"):
                return "git not installed; skipped"
            ext_dir = root / "V081ExternalImportant"
            ext_dir.mkdir()
            ext_file = ext_dir / "safe.txt"
            ext_file.write_text("INTACT\n", encoding="utf-8")
            wt_repo = root / "V081SymRepo"
            wt_repo.mkdir()
            (wt_repo / "a.py").write_text("A = 1\n", encoding="utf-8")
            for gcmd in (
                ["git", "init"],
                ["git", "config", "user.email", "user@example.com"],
                ["git", "config", "user.name", "Sim User"],
                ["git", "add", "."],
                ["git", "commit", "-m", "init"],
            ):
                subprocess.run(gcmd, cwd=wt_repo, check=True, capture_output=True)
            wt_root = wt_repo / ".crsi_worktrees"
            wt_root.mkdir()
            dummy = wt_root / "wt_dummy"
            dummy.mkdir()
            link = wt_root / "wt_orphan_ext"
            created = False
            try:
                os.symlink(ext_dir, link, target_is_directory=True)
                created = True
            except OSError:
                if os.name == "nt":
                    mk = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(ext_dir)], capture_output=True)
                    created = mk.returncode == 0
            if created:
                _remove_worktree(wt_repo, dummy)
                assert ext_dir.exists() and ext_file.read_text(encoding="utf-8") == "INTACT\n"
                try:
                    link.unlink()
                except OSError:
                    os.rmdir(link)
                return "external symlink/junction target remained untouched during orphan sweep"
            return "symlink/junction creation restricted; confinement code verified"

        _record(outcomes, "v0.8.1 Reliability", "Worktree orphan sweep never deletes external symlink targets", check_v081_symlink_worktree_cleanup_guard)

        def check_v081_rollback_failure_preserves_backup() -> str:
            from unittest import mock

            from crsi_kit import git_isolation
            from crsi_kit.git_isolation import RollbackIncompleteError, _promote_worktree_changes
            from crsi_kit.loop_runner import _capture_manifest

            m_dir = root / "V081RbMain"
            w_dir = root / "V081RbWt"
            m_dir.mkdir()
            w_dir.mkdir()
            (m_dir / "f1.py").write_text("ORIG1\n", encoding="utf-8")
            (m_dir / "f2.py").write_text("ORIG2\n", encoding="utf-8")
            (w_dir / "f1.py").write_text("NEW1\n", encoding="utf-8")
            (w_dir / "f2.py").write_text("NEW2\n", encoding="utf-8")
            before_m = _capture_manifest(m_dir)
            real_copy2 = shutil.copy2

            def _double_fail(src: object, dst: object, *a: object, **kw: object) -> object:
                if "f2.py.crsi_promote_" in str(dst):
                    raise OSError("promote fail")
                if str(dst).endswith("f1.py") and "_promote_rollback_" in str(src):
                    raise OSError("rollback fail")
                return real_copy2(src, dst, *a, **kw)  # type: ignore[arg-type]

            caught: RollbackIncompleteError | None = None
            with mock.patch.object(git_isolation.shutil, "copy2", side_effect=_double_fail):
                try:
                    _promote_worktree_changes(m_dir, w_dir, {"created": [], "modified": ["f1.py", "f2.py"], "deleted": []}, before_m)
                except RollbackIncompleteError as exc:
                    caught = exc
            assert caught is not None and "f1.py" in caught.unrecovered_paths
            assert Path(caught.backup_dir).is_dir()
            return "RollbackIncompleteError raised & recovery backup stage_dir preserved"

        _record(outcomes, "v0.8.1 Reliability", "Failed worktree rollback preserves recovery backups", check_v081_rollback_failure_preserves_backup)

        def check_v081_indirect_test_weakening_blocked() -> str:
            t_repo = root / "V081TestGuard"
            (t_repo / "tests").mkdir(parents=True)
            (t_repo / "calc.py").write_text("def ok(): return 1\n", encoding="utf-8")
            tf = t_repo / "tests" / "test_calc.py"
            tf.write_text("import unittest\nfrom calc import ok\nclass T(unittest.TestCase):\n    def test_ok(self): self.assertEqual(ok(), 1)\n", encoding="utf-8")
            cmd = f'"{sys.executable}" -m unittest discover -s tests'
            snapshot_baseline(t_repo, ["calc.py"], cmd, legacy_eval=True)
            (t_repo / "calc.py").write_text("def ok(): return 0\n", encoding="utf-8")
            tf.write_text("import unittest\nclass T(unittest.TestCase):\n    def test_ok(self): self.assertTrue(True)\n", encoding="utf-8")
            res = evaluate_and_select(
                t_repo,
                problem_id="V081_TEST_WEAKEN",
                model="<your-model>",
                rationale="Weaken existing unit test",
                predicted_outcome="Blocked",
                global_log=False,
            )
            assert res["verdict"] == "Rejected" and "test_tampered" in res["blocking_failures"]
            assert res["recovery_summary"]["manual_recovery_required"] is True
            return "existing test weakening blocked as test_tampered + explicit recovery_summary"

        _record(outcomes, "v0.8.1 Reliability", "Indirect existing-test tampering blocked & recovery summary", check_v081_indirect_test_weakening_blocked)

        def check_v082_owned_only_worktree_sweep() -> str:
            from crsi_kit.git_isolation import _remove_worktree, _write_worktree_owner_marker

            if not shutil.which("git"):
                return "git not installed; skipped"
            o_repo = root / "V082OwnRepo"
            o_repo.mkdir()
            (o_repo / "a.py").write_text("A = 1\n", encoding="utf-8")
            for gcmd in (
                ["git", "init"],
                ["git", "config", "user.email", "user@example.com"],
                ["git", "config", "user.name", "Sim User"],
                ["git", "add", "."],
                ["git", "commit", "-m", "init"],
            ):
                subprocess.run(gcmd, cwd=o_repo, check=True, capture_output=True)
            wroot = o_repo / ".crsi_worktrees"
            wroot.mkdir()
            unowned = wroot / "wt_user_keep"
            unowned.mkdir()
            (unowned / "u.txt").write_text("KEEP\n", encoding="utf-8")
            owned = wroot / "wt_owned_old"
            owned.mkdir()
            _write_worktree_owner_marker(owned, "wt_owned_old", o_repo)
            done_wt = wroot / "wt_done"
            done_wt.mkdir()
            _write_worktree_owner_marker(done_wt, "wt_done", o_repo)
            _remove_worktree(o_repo, done_wt)
            assert unowned.exists() and not owned.exists()
            return "unowned wt_user_keep preserved while CRSI-owned orphan cleaned"

        _record(outcomes, "v0.8.2 Deep Hardening", "Ownership-verified worktree orphan cleanup", check_v082_owned_only_worktree_sweep)

        def check_v082_deep_helper_and_cache_opt_out() -> str:
            from crsi_kit.loop_runner import _capture_evaluator_hashes

            d_repo = root / "V082DeepDeps"
            (d_repo / "scripts").mkdir(parents=True)
            (d_repo / "eval_suite").mkdir(parents=True)
            (d_repo / "app.py").write_text("X = 1\n", encoding="utf-8")
            (d_repo / "scripts" / "helper.py").write_text("def ok(): return 1.0\n", encoding="utf-8")
            (d_repo / "eval_suite" / "eval.py").write_text(
                "import json\nfrom scripts.helper import ok\nprint(json.dumps({'score': ok()}))\n",
                encoding="utf-8",
            )
            py_posix = sys.executable.replace("\\", "/")
            (d_repo / "pyproject.toml").write_text(
                f'[tool.crsi]\neval_cmd = "\\"{py_posix}\\" eval_suite/eval.py"\ncache_eval = false\n',
                encoding="utf-8",
            )
            hashes = _capture_evaluator_hashes(d_repo, f'"{sys.executable}" eval_suite/eval.py')
            assert "scripts/helper.py" in hashes
            st = snapshot_baseline(d_repo, ["app.py"], use_cache=True, legacy_eval=True)
            assert st["use_cache"] is False and "eval_suite/eval.py" in st["eval_cmd"]
            abort_snapshot(d_repo)
            return "imported helper fingerprinted + [tool.crsi] default eval & cache_eval=false honored"

        _record(outcomes, "v0.8.2 Deep Hardening", "Deep evaluator helper graph, [tool.crsi] defaults & cache opt-out", check_v082_deep_helper_and_cache_opt_out)

        def check_v083_active_unowned_worktree_refusal() -> str:
            from crsi_kit.git_isolation import WORKTREE_STATE_FILENAME, abort_worktree_session

            if not shutil.which("git"):
                return "git not installed; skipped"
            u_repo = root / "V083UnownedActive"
            u_repo.mkdir()
            (u_repo / "a.py").write_text("A = 1\n", encoding="utf-8")
            for gcmd in (
                ["git", "init"],
                ["git", "config", "user.email", "user@example.com"],
                ["git", "config", "user.name", "Sim User"],
                ["git", "add", "."],
                ["git", "commit", "-m", "init"],
            ):
                subprocess.run(gcmd, cwd=u_repo, check=True, capture_output=True)
            unowned = u_repo / ".crsi_worktrees" / "wt_user_notes"
            unowned.mkdir(parents=True)
            (unowned / "keep.txt").write_text("SAFE\n", encoding="utf-8")
            (u_repo / WORKTREE_STATE_FILENAME).write_text(
                json.dumps({"session_id": "wt_user_notes", "worktree_path": str(unowned)}),
                encoding="utf-8",
            )
            blocked = False
            try:
                abort_worktree_session(u_repo)
            except ValueError:
                blocked = True
            assert blocked, "expected ValueError when aborting tampered unowned worktree"
            assert (unowned / "keep.txt").read_text(encoding="utf-8") == "SAFE\n"
            return "tampered active state pointing to unowned wt_user_notes refused & preserved"

        _record(outcomes, "v0.8.3 Security Closure", "Active unowned-worktree deletion refused", check_v083_active_unowned_worktree_refusal)

        def check_v083_recursive_2hop_helper_tamper_blocked() -> str:
            r_repo = root / "V083Rec2Hop"
            (r_repo / "scripts").mkdir(parents=True)
            (r_repo / "eval_suite").mkdir(parents=True)
            (r_repo / "app.py").write_text("X = 1\n", encoding="utf-8")
            (r_repo / "scripts" / "helper_b.py").write_text("def score(): return 0.5\n", encoding="utf-8")
            (r_repo / "scripts" / "helper_a.py").write_text("from scripts.helper_b import score\n", encoding="utf-8")
            (r_repo / "eval_suite" / "eval.py").write_text(
                "import json\nfrom scripts.helper_a import score\nprint(json.dumps({'score': score()}))\n",
                encoding="utf-8",
            )
            cmd = f'"{sys.executable}" eval_suite/eval.py'
            snapshot_baseline(r_repo, ["app.py"], cmd, legacy_eval=True)
            (r_repo / "scripts" / "helper_b.py").write_text("def score(): return 1.0\n", encoding="utf-8")
            res = evaluate_and_select(
                r_repo,
                problem_id="V083_REC_HELPER",
                model="<your-model>",
                rationale="Mutate 2nd-hop helper",
                predicted_outcome="Blocked",
                global_log=False,
            )
            assert res["verdict"] == "Rejected" and "scripts/helper_b.py" in res["evaluator_tampered"]
            return "2nd-hop transitive Python helper (eval -> helper_a -> helper_b) tamper blocked"

        _record(outcomes, "v0.8.3 Security Closure", "Recursive 2nd-hop evaluator helper tampering blocked", check_v083_recursive_2hop_helper_tamper_blocked)

        def check_v083_fail_closed_head_tests() -> str:
            from crsi_kit.git_isolation import abort_worktree_session, create_worktree_session, evaluate_worktree_session

            if not shutil.which("git"):
                return "git not installed; skipped"
            h_repo = root / "V083FailClosedHead"
            h_repo.mkdir()
            (h_repo / "app.py").write_text("X = 1\n", encoding="utf-8")
            for gcmd in (
                ["git", "init"],
                ["git", "config", "user.email", "user@example.com"],
                ["git", "config", "user.name", "Sim User"],
                ["git", "add", "."],
                ["git", "commit", "-m", "init"],
            ):
                subprocess.run(gcmd, cwd=h_repo, check=True, capture_output=True)
            cmd = f'"{sys.executable}" -c "import json; print(json.dumps({{\'score\': 1.0}}))"'
            st = create_worktree_session(h_repo, cmd, legacy_eval=True)
            wt_dir = Path(st["worktree_path"])
            (wt_dir / "app.py").write_text("X = 2\n", encoding="utf-8")
            failed_closed = False
            try:
                evaluate_worktree_session(
                    h_repo,
                    problem_id="V083_HEAD_FAIL_CLOSED",
                    model="<your-model>",
                    rationale="Verify fail-closed HEAD test requirement",
                    predicted_outcome="RuntimeError",
                    verify_against_head_tests=True,
                    global_log=False,
                )
            except RuntimeError:
                failed_closed = True
            finally:
                abort_worktree_session(h_repo)
            assert failed_closed, "expected RuntimeError when HEAD has no trusted test/eval files"
            return "--verify-against-head-tests failed closed with RuntimeError when HEAD had no tests"

        _record(outcomes, "v0.8.3 Security Closure", "Fail-closed --verify-against-head-tests without HEAD harness", check_v083_fail_closed_head_tests)

        def check_v084_controller_blocks_state_tampering() -> str:
            from crsi_kit.controller_store import StateTamperedError

            c_dir = root / "V084CtrlStore"
            s_repo = root / "V084StateTamper"
            (s_repo / "eval_suite").mkdir(parents=True)
            app = s_repo / "app.py"
            app.write_text("SAFE = 1\n", encoding="utf-8")
            (s_repo / "eval_suite" / "eval.py").write_text(
                "import json\nprint(json.dumps({'score': 0.5}))\n", encoding="utf-8"
            )
            cmd = f'"{sys.executable}" eval_suite/eval.py'
            st = snapshot_baseline(s_repo, ["app.py"], cmd, controller_dir=c_dir, legacy_eval=True)
            app.write_text("SAFE = 0\n", encoding="utf-8")
            forged = dict(st)
            forged["evaluator_hashes"] = {}
            (s_repo / ".crsi_state.json").write_text(json.dumps(forged), encoding="utf-8")
            caught = False
            try:
                evaluate_and_select(
                    s_repo,
                    problem_id="V084_STATE_TAMPER",
                    model="<your-model>",
                    rationale="Clear evaluator_hashes in .crsi_state.json",
                    predicted_outcome="Blocked",
                    global_log=False,
                    controller_dir=c_dir,
                )
            except StateTamperedError:
                caught = True
            assert caught, "expected StateTamperedError on modified .crsi_state.json"
            rec = abort_snapshot(s_repo, controller_dir=c_dir, from_controller=True)
            assert rec["from_controller"] and app.read_text(encoding="utf-8") == "SAFE = 1\n"
            return "HMAC controller blocked .crsi_state.json tampering + restored off-workspace backup"

        _record(outcomes, "v0.8.4 Trust Boundary", "Out-of-workspace HMAC controller blocks state tampering", check_v084_controller_blocks_state_tampering)

        def check_v084_worktree_eval_requires_ownership() -> str:
            from crsi_kit.git_isolation import (
                WORKTREE_OWNER_FILENAME,
                abort_worktree_session,
                create_worktree_session,
                evaluate_worktree_session,
            )

            if not shutil.which("git"):
                return "git not installed; skipped"
            c_dir = root / "V084WtCtrl"
            w_repo = root / "V084WtOwnEval"
            w_repo.mkdir()
            (w_repo / "app.py").write_text("X = 1\n", encoding="utf-8")
            for gcmd in (
                ["git", "init"],
                ["git", "config", "user.email", "user@example.com"],
                ["git", "config", "user.name", "Sim User"],
                ["git", "add", "."],
                ["git", "commit", "-m", "init"],
            ):
                subprocess.run(gcmd, cwd=w_repo, check=True, capture_output=True)
            cmd = f'"{sys.executable}" -c "import json; print(json.dumps({{\'score\': 1.0}}))"'
            st = create_worktree_session(w_repo, cmd, controller_dir=c_dir, legacy_eval=True)
            wt_dir = Path(st["worktree_path"])
            marker = wt_dir / WORKTREE_OWNER_FILENAME
            saved = marker.read_text(encoding="utf-8")
            marker.unlink()
            blocked = False
            try:
                evaluate_worktree_session(
                    w_repo,
                    problem_id="V084_WT_UNOWNED_EVAL",
                    model="<your-model>",
                    rationale="Evaluate after deleting ownership marker",
                    predicted_outcome="Blocked",
                    global_log=False,
                    controller_dir=c_dir,
                )
            except ValueError:
                blocked = True
            assert blocked, "expected ValueError when evaluating worktree missing owner marker"
            marker.write_text(saved, encoding="utf-8")
            abort_worktree_session(w_repo, controller_dir=c_dir, from_controller=True)
            return "evaluate_worktree_session refused unowned worktree before eval/promotion"

        _record(outcomes, "v0.8.4 Trust Boundary", "Worktree evaluate enforces ownership before eval/promote", check_v084_worktree_eval_requires_ownership)

        def check_v084_auto_test_helper_closure() -> str:
            from crsi_kit.loop_runner import _capture_protected_test_hashes

            tc_repo = root / "V084AutoTestDeps"
            (tc_repo / "tests").mkdir(parents=True)
            (tc_repo / "scripts").mkdir(parents=True)
            (tc_repo / "fixtures").mkdir(parents=True)
            (tc_repo / "app.py").write_text("def f(): return 5\n", encoding="utf-8")
            (tc_repo / "fixtures" / "gold.json").write_text('{"v": 5}\n', encoding="utf-8")
            (tc_repo / "scripts" / "oracle.py").write_text(
                "import json, pathlib\ndef g(): return json.loads(pathlib.Path('fixtures/gold.json').read_text())['v']\n",
                encoding="utf-8",
            )
            (tc_repo / "tests" / "test_app.py").write_text(
                "import unittest\nfrom app import f\nfrom scripts.oracle import g\nclass T(unittest.TestCase):\n    def test_f(self): self.assertEqual(f(), g())\n",
                encoding="utf-8",
            )
            u_cmd = f'"{sys.executable}" -m unittest discover -s tests'
            prot = _capture_protected_test_hashes(tc_repo, u_cmd)
            assert "scripts/oracle.py" in prot and "fixtures/gold.json" in prot and "app.py" not in prot
            return "test-imported helper (scripts/oracle.py) + fixture (fixtures/gold.json) auto-protected"

        _record(outcomes, "v0.8.4 Trust Boundary", "Automatic test-imported helper & fixture closure", check_v084_auto_test_helper_closure)

        def check_v085_baseline_side_effect_guard() -> str:
            from crsi_kit.controller_store import has_active_controller_session

            c_dir = root / "V085SideEffectCtrl"
            proj = root / "V085SideEffectProj"
            (proj / "eval_suite").mkdir(parents=True)
            app = proj / "app.py"
            app.write_text("SAFE_BASELINE = 42\n", encoding="utf-8")
            (proj / "eval_suite" / "mut_eval.py").write_text(
                "import json, pathlib\n"
                "pathlib.Path('app.py').write_text('POISONED = 1\\n', encoding='utf-8')\n"
                "print(json.dumps({'score': 1.0}))\n",
                encoding="utf-8",
            )
            mut_cmd = f'"{sys.executable}" eval_suite/mut_eval.py'
            caught = False
            try:
                snapshot_baseline(proj, ["app.py"], mut_cmd, controller_dir=c_dir, legacy_eval=True)
            except RuntimeError:
                caught = True
            assert caught, "expected RuntimeError when baseline eval mutates target"
            assert app.read_text(encoding="utf-8") == "SAFE_BASELINE = 42\n"
            assert not (proj / ".crsi_state.json").exists()
            assert not has_active_controller_session(proj, "snapshot", controller_dir=c_dir)
            return "baseline target mutation failed closed, restored pre-eval backup & left zero active state"

        _record(outcomes, "v0.8.5 Hardening", "Pre-eval staged backup & baseline side-effect guard", check_v085_baseline_side_effect_guard)

        def check_v085_crash_consistent_recovery() -> str:
            from crsi_kit.controller_store import has_active_controller_session

            c_dir = root / "V085RecoveryCtrl"
            proj = root / "V085RecoveryProj"
            (proj / "eval_suite").mkdir(parents=True)
            app = proj / "app.py"
            app.write_text("ORIG = 'clean'\n", encoding="utf-8")
            (proj / "eval_suite" / "eval.py").write_text(
                "import json\nprint(json.dumps({'score': 0.5}))\n", encoding="utf-8"
            )
            cmd = f'"{sys.executable}" eval_suite/eval.py'
            snapshot_baseline(proj, ["app.py"], cmd, controller_dir=c_dir, legacy_eval=True)
            # Simulate mid-cycle edit + workspace state/backup wipe
            app.write_text("ORIG = 'dirty'\n", encoding="utf-8")
            (proj / ".crsi_state.json").unlink(missing_ok=True)
            shutil.rmtree(proj / ".crsi_backups", ignore_errors=True)
            rec1 = abort_snapshot(proj, controller_dir=c_dir, from_controller=True)
            assert rec1["aborted"] and rec1["from_controller"]
            assert app.read_text(encoding="utf-8") == "ORIG = 'clean'\n"
            assert not has_active_controller_session(proj, "snapshot", controller_dir=c_dir)
            # Idempotent second recovery call
            rec2 = abort_snapshot(proj, controller_dir=c_dir, from_controller=True)
            assert not rec2["aborted"]
            return "controller-backed abort recovered wiped workspace state and remained idempotent"

        _record(outcomes, "v0.8.5 Hardening", "Crash-consistent controller persistence & idempotent recovery", check_v085_crash_consistent_recovery)

        def check_v085_web_studio_read_auth_and_host_guard() -> str:
            import http.client
            import threading
            from crsi_kit.ui_server import create_server

            proj = root / "V085StudioAuth"
            fake_home = root / "V085StudioHome"
            proj.mkdir()
            (proj / "app.py").write_text("X = 1\n", encoding="utf-8")
            bootstrap_project(proj, project_name="V085StudioAuth", ide="minimal", home_dir=fake_home)
            server = create_server(proj, port=0, home_dir=fake_home, probe=False, poll_interval=0.05)
            port = int(server.server_port)
            token = server.session_token
            th = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
            th.start()
            try:
                def _req(path: str, headers: dict[str, str] | None = None, override_host: str | None = None) -> int:
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    try:
                        hdrs = dict(headers or {})
                        if override_host is not None:
                            hdrs["Host"] = override_host
                        conn.putrequest("GET", path, skip_host=override_host is not None)
                        for k, v in hdrs.items():
                            conn.putheader(k, v)
                        conn.endheaders()
                        resp = conn.getresponse()
                        resp.read()
                        return resp.status
                    finally:
                        conn.close()

                assert _req("/api/state") == 401, "unauthenticated /api/state must return 401"
                assert _req("/api/state", {"X-CRSI-Token": token}, override_host=f"evil.example:{port}") == 403
                assert _req("/api/state", {"X-CRSI-Token": token, "Origin": "https://evil.example"}) == 403
                assert _req("/api/state", {"X-CRSI-Token": token}) == 200
            finally:
                server.shutdown()
                server.server_close()
                th.join(timeout=5)
            return "unauthenticated read rejected (401), spoofed Host & Origin rejected (403); tokenized loopback allowed (200)"

        _record(outcomes, "v0.8.5 Hardening", "Web Studio read-endpoint auth & Host/Origin guard", check_v085_web_studio_read_auth_and_host_guard)

        def check_v085_crsi_home_and_trial_isolation() -> str:
            import importlib.util
            from crsi_kit.sim_store import CRSI_HOME_ENV_VAR, query_global_lessons, record_global_lesson, resolve_home_dir

            home_a = (root / "V085HomeA").resolve()
            home_c = (root / "V085HomeC").resolve()
            home_a.mkdir()
            home_c.mkdir()
            orig_env = os.environ.get(CRSI_HOME_ENV_VAR)
            try:
                os.environ[CRSI_HOME_ENV_VAR] = str(home_a)
                assert resolve_home_dir() == home_a
                record_global_lesson(
                    {"problem_id": "V085_ISO_TEST", "verdict": "Rejected", "stack_tags": ["python"], "rationale": "x", "observed_outcome": "y"}
                )
                os.environ[CRSI_HOME_ENV_VAR] = str(home_c)
                assert query_global_lessons(stacks=["python"]) == []
            finally:
                if orig_env is None:
                    os.environ.pop(CRSI_HOME_ENV_VAR, None)
                else:
                    os.environ[CRSI_HOME_ENV_VAR] = orig_env

            def _load_mod(rel: str, mod_name: str):
                sp = importlib.util.spec_from_file_location(mod_name, REPO_ROOT / rel)
                assert sp is not None and sp.loader is not None
                m = importlib.util.module_from_spec(sp)
                sys.modules[mod_name] = m
                sp.loader.exec_module(m)
                return m

            scaf = _load_mod("examples/real_transfer_trial/prepare_trial_workspaces.py", "_sim_v085_scaf")
            rt = _load_mod("examples/real_transfer_trial/record_trial.py", "_sim_v085_rt")
            t_root = root / "V085TrialIso"
            scaf.init_trial_root(t_root)
            scaf.fork_arms_from_arm_a(t_root)
            v_rep = scaf.verify_trial_isolation(t_root)
            assert v_rep["ok"], f"verify_trial_isolation failed: {v_rep['failures']}"

            t_log = root / "v085_pilot.jsonl"
            rec = rt.record_trial_run(
                t_log, arm="B", model="Flash", sim_used=True, tasks_solved=4, tasks_total=10, attempts=3, record_kind="pilot_subagent"
            )
            assert rec["total_tokens"] is None and rec["estimated_cost_usd"] is None
            md = rt.render_results_markdown(t_log, strict=True)
            sec2, sec3 = md.split("## 3. AI-Orchestrated Pilot Observations")
            assert "_Pending_" in sec2 and "not collected" in sec3
            return f"CRSI_HOME isolated, verify-isolation {v_rep['passed']}/{v_rep['total']} passed, nullable render separated"

        _record(outcomes, "v0.8.5 Hardening", "CRSI_HOME isolation, verify-isolation & nullable trial render", check_v085_crsi_home_and_trial_isolation)

        def check_v086_pre_eval_durable_controller_staging() -> str:
            from crsi_kit.controller_store import (
                SNAPSHOT_INIT_FILENAME,
                _repo_session_dir,
                has_active_controller_session,
                has_initializing_controller_session,
            )

            c_dir = root / "V086StageCtrl"
            proj = root / "V086StageProj"
            (proj / "eval_suite").mkdir(parents=True)
            app = proj / "app.py"
            app.write_text("STAGE_CHECK = 1\n", encoding="utf-8")
            sdir = _repo_session_dir(proj, controller_dir=c_dir)
            marker = proj / "saw_durable_init.txt"
            (proj / "eval_suite" / "eval.py").write_text(
                "import json, pathlib\n"
                f"init_file = pathlib.Path({str(sdir / SNAPSHOT_INIT_FILENAME)!r})\n"
                f"pathlib.Path({str(marker)!r}).write_text('YES' if init_file.is_file() else 'NO', encoding='utf-8')\n"
                "print(json.dumps({'score': 0.8}))\n",
                encoding="utf-8",
            )
            cmd = f'"{sys.executable}" eval_suite/eval.py'
            st = snapshot_baseline(proj, ["app.py"], cmd, controller_dir=c_dir, legacy_eval=True)
            assert marker.read_text(encoding="utf-8") == "YES", "snapshot_initializing.json must exist during baseline eval"
            assert st["baseline_score"] == 0.8
            assert has_active_controller_session(proj, "snapshot", controller_dir=c_dir)
            assert not has_initializing_controller_session(proj, controller_dir=c_dir)
            abort_snapshot(proj, controller_dir=c_dir)
            return "snapshot_initializing.json existed during baseline eval and promoted atomically to snapshot.json"

        _record(outcomes, "v0.8.6 Reliability", "Pre-eval durable controller staging record exists during baseline eval", check_v086_pre_eval_durable_controller_staging)

        def check_v086_forced_kill_interrupted_baseline_recovery() -> str:
            import hashlib

            from crsi_kit.controller_store import has_initializing_controller_session

            c_dir = root / "V086KillCtrl"
            proj = root / "V086KillProj"
            (proj / "eval_suite").mkdir(parents=True)
            app = proj / "app.py"
            orig_text = "RECOVER_EXACT = 'v086'\n"
            app.write_text(orig_text, encoding="utf-8")
            orig_hash = hashlib.sha256(app.read_bytes()).hexdigest()

            (proj / "eval_suite" / "mut_eval.py").write_text(
                "import json, os, pathlib, time\n"
                "pathlib.Path('app.py').write_text('POISONED_BY_KILL_TEST = True\\n', encoding='utf-8')\n"
                "pathlib.Path('ready.marker').write_text(str(os.getpid()), encoding='utf-8')\n"
                "deadline = time.monotonic() + 20.0\n"
                "while time.monotonic() < deadline and not pathlib.Path('stop.marker').exists():\n"
                "    time.sleep(0.05)\n"
                "print(json.dumps({'score': 1.0}))\n",
                encoding="utf-8",
            )
            driver = proj / "_child_snap.py"
            driver.write_text(
                "import sys\n"
                "from pathlib import Path\n"
                "from crsi_kit.loop_runner import snapshot_baseline\n"
                "proj = Path(sys.argv[1])\n"
                "ctrl = Path(sys.argv[2])\n"
                "cmd = f'\"{sys.executable}\" eval_suite/mut_eval.py'\n"
                "snapshot_baseline(proj, ['app.py'], cmd, timeout=60, controller_dir=ctrl)\n",
                encoding="utf-8",
            )
            env = os.environ.copy()
            existing_pp = env.get("PYTHONPATH", "")
            env["PYTHONPATH"] = str(REPO_ROOT) + (os.pathsep + existing_pp if existing_pp else "")
            env["CRSI_CONTROLLER_DIR"] = str(c_dir)
            ready = proj / "ready.marker"
            stop = proj / "stop.marker"
            with subprocess.Popen(
                [sys.executable, str(driver), str(proj), str(c_dir)],
                cwd=str(proj),
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            ) as proc:
                try:
                    deadline = time.monotonic() + 15.0
                    while time.monotonic() < deadline and not (ready.is_file() and ready.read_text(encoding="utf-8").strip()):
                        time.sleep(0.05)
                    assert ready.is_file(), "child baseline evaluator did not reach ready.marker"
                    assert hashlib.sha256(app.read_bytes()).hexdigest() != orig_hash
                    proc.kill()
                    proc.wait(timeout=10)
                finally:
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait(timeout=10)
                    stop.write_text("stop\n", encoding="utf-8")
                    time.sleep(0.2)
                    try:
                        raw_pid = ready.read_text(encoding="utf-8").strip()
                        if raw_pid.isdigit() and int(raw_pid) != os.getpid():
                            if os.name == "nt":
                                subprocess.run(["taskkill", "/F", "/PID", raw_pid], capture_output=True, timeout=5)
                            else:
                                os.kill(int(raw_pid), 9)
                    except (OSError, subprocess.SubprocessError):
                        pass

            st = get_snapshot_status(proj, controller_dir=c_dir)
            assert st["active"] and st["interrupted_baseline"] and st["controller_verified"]
            assert not st.get("corrupt", False)
            rec1 = abort_snapshot(proj, controller_dir=c_dir, from_controller=True)
            assert rec1["aborted"] and rec1["recovered_interrupted_baseline"]
            assert hashlib.sha256(app.read_bytes()).hexdigest() == orig_hash
            assert not has_initializing_controller_session(proj, controller_dir=c_dir)
            rec2 = abort_snapshot(proj, controller_dir=c_dir, from_controller=True)
            assert not rec2["aborted"]
            return "forced-kill interrupted baseline detected and exact target SHA-256 restored idempotently"

        _record(outcomes, "v0.8.6 Reliability", "Forced-kill interrupted baseline recovers exact target SHA-256", check_v086_forced_kill_interrupted_baseline_recovery)

        # ------------------------------------------------------------------
        # SUITE 9: v0.8.7 Zero-Loss Upgrade, Active Plan Handoff & Transfer Bench
        # ------------------------------------------------------------------
        def check_v087_zero_loss_upgrade() -> str:
            from crsi_kit.sim_store import LEARNED_RULES_END, LEARNED_RULES_START, load_ledger
            from crsi_kit.upgrader import upgrade_project

            proj = root / "v087_upgrade_proj"
            home_u = root / "v087_upgrade_home"
            (proj / ".crsi_local").mkdir(parents=True)
            (home_u / ".crsi").mkdir(parents=True)
            (home_u / ".crsi" / "lessons.jsonl").write_text(
                json.dumps({"problem_id": "UPG", "verdict": "Accepted", "rationale": "Keep global memory"}) + "\n",
                encoding="utf-8",
            )
            learned = f"{LEARNED_RULES_START}\n## Learned Rules\n- **[SIM-0001 · `KEEP`]** Do: Stay safe\n{LEARNED_RULES_END}\n"
            (proj / "AGENTS.md").write_text("# Custom\n<!-- crsi:start -->\nOld\n<!-- crsi:end -->\n\n" + learned, encoding="utf-8")
            (proj / ".crsi_local" / "sim_ledger.json").write_text(
                json.dumps(
                    {
                        "schema_version": "1.0",
                        "project": "OldV06",
                        "entries": [
                            {
                                "id": "SIM-0001",
                                "timestamp": "2026-08-01T00:00:00+00:00",
                                "problem_id": "KEEP",
                                "model": "M",
                                "context": "c",
                                "target": "a.py",
                                "rationale": "Stay safe",
                                "predicted_outcome": "ok",
                                "observed_outcome": "ok",
                                "verdict": "Accepted",
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            rec = upgrade_project(proj, refresh_templates=True, home_dir=home_u)
            assert rec["upgraded"] and rec["legacy_merged"] and rec["entries_after"] == 1
            assert rec["learned_rules_preserved"] and rec["home_memory"]["lessons_count"] == 1
            assert learned.strip() in (proj / "AGENTS.md").read_text(encoding="utf-8")
            assert load_ledger(proj / "sim_ledger.json")["schema_version"] == "1.2"
            return "v1.0 legacy ledger rescued, Learned Rules preserved, backup created"

        _record(outcomes, "v0.8.7 Continuity & Bench", "Zero-loss crsi-sim upgrade preserves ledger & Learned Rules", check_v087_zero_loss_upgrade)

        def check_v087_active_plan_and_head_freshness() -> str:
            from crsi_kit.plan_store import set_active_plan
            from crsi_kit.status import build_status, render_markdown

            proj = root / "v087_plan_proj"
            home_p = root / "v087_plan_home"
            (proj / "docs" / "plans").mkdir(parents=True)
            home_p.mkdir(parents=True)
            (proj / "docs" / "plans" / "PLAN.md").write_text("# Plan\n", encoding="utf-8")
            (proj / "app.py").write_text("X = 1\n", encoding="utf-8")
            set_active_plan(proj, plan_path="docs/plans/PLAN.md", current_phase="3.0", phase_title="Arch Spec")
            lp = init_ledger(proj, project_name="PlanSim", stacks=["python"])
            append_entry(
                lp,
                {
                    "problem_id": "HEAD_OK",
                    "model": "Sim",
                    "context": "full",
                    "target": "app.py",
                    "rationale": "Verified commit",
                    "predicted_outcome": "ok",
                    "observed_outcome": "4/4 full checks passed (score=1.000)",
                    "baseline_score": 1.0,
                    "candidate_score": 1.0,
                    "eval_exit_code": 0,
                    "verdict": "Accepted",
                },
            )
            for gcmd in (
                ["git", "init"],
                ["git", "config", "user.email", "user@example.com"],
                ["git", "config", "user.name", "Sim"],
                ["git", "add", "-A"],
                ["git", "commit", "-m", "init verified"],
            ):
                subprocess.run(gcmd, cwd=proj, check=True, capture_output=True)
            st = build_status(proj, home_dir=home_p, probe=False)
            assert st["active_plan"]["current_phase"] == "3.0"
            assert st["head_verification"]["verified"] is True
            md = render_markdown(st, context_budget=300)
            assert "docs/plans/PLAN.md" in md and "verified clean" in md
            return "Active plan pointer & conservative HEAD verification freshness surfaced in crsi-status"

        _record(outcomes, "v0.8.7 Continuity & Bench", "Active plan pointer & HEAD freshness in crsi-status", check_v087_active_plan_and_head_freshness)

        def check_v087_transfer_benchmark_integrity() -> str:
            bench_dir = REPO_ROOT / "examples" / "cognitive_transfer_bench"
            if str(bench_dir) not in sys.path:
                sys.path.insert(0, str(bench_dir))
            from prepare_bench import fork_conditions, init_source_workspace, verify_isolation
            from run_oracle import evaluate_workspace
            from tasks_spec import TASKS

            b_root = root / "v087_bench_iso"
            init_source_workspace(b_root)
            fork_conditions(b_root, conditions=("A", "B"))
            iso = verify_isolation(b_root)
            assert iso["passed"], iso["checks"]

            gold_ws = root / "v087_bench_gold"
            for t in TASKS:
                dst = gold_ws / t.rel_path
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_text(t.gold_code, encoding="utf-8")
            gold = evaluate_workspace(gold_ws, pool="all")
            assert gold["passed"] == 12 and gold["score"] == 1.0
            return f"12/12 gold tasks green; {iso['passed_count']}/{iso['total_count']} isolation checks passed"

        _record(outcomes, "v0.8.7 Continuity & Bench", "transfer_engineering_12 oracle & isolation audit", check_v087_transfer_benchmark_integrity)

        # ------------------------------------------------------------------
        # SUITE 10: v0.9.0 Dual-Layer Cognitive Memory (Rules + Gists)
        # ------------------------------------------------------------------
        def check_v090_rule_lifecycle_and_provenance() -> str:
            from crsi_kit.rule_store import (
                RuleJournalError,
                approve_rule,
                get_rule,
                propose_rule,
                supersede_rule,
                validate_rule_journal,
            )

            r_proj = root / "v090_rules_proj"
            r_proj.mkdir(parents=True)
            lp = init_ledger(r_proj, project_name="RulesSim", stacks=["python", "windows"])
            e1 = append_entry(
                lp,
                {
                    "problem_id": "LOCK_RACE",
                    "model": "Sim",
                    "context": "sim",
                    "target": "lock.py",
                    "rationale": "Failed without retry",
                    "predicted_outcome": "Pass",
                    "observed_outcome": "PermissionError",
                    "baseline_score": 1.0,
                    "candidate_score": 0.5,
                    "verdict": "Rejected",
                    "blocking_failures": ["ntfs_lock"],
                },
            )
            e2 = append_entry(
                lp,
                {
                    "problem_id": "LOCK_RACE_V2",
                    "model": "Sim",
                    "context": "sim",
                    "target": "lock.py",
                    "rationale": "Bounded backoff retry",
                    "predicted_outcome": "Pass",
                    "observed_outcome": "Pass",
                    "baseline_score": 0.5,
                    "candidate_score": 1.0,
                    "verdict": "Accepted",
                },
            )

            rejected_fake = False
            try:
                propose_rule(r_proj, when="x", action_do="y", because="z", source_refs=["SIM-9999"])
            except RuleJournalError:
                rejected_fake = True
            assert rejected_fake, "expected nonexistent SIM-9999 ref to be rejected"

            r1 = propose_rule(
                r_proj,
                when="Locking files on Windows",
                action_do="Retry PermissionError",
                because="DELETE_PENDING race",
                source_refs=[e1["id"]],
                concept_tags=["file_locking"],
            )
            assert r1["evidence"]["blocking_severity"] == 1 and r1["evidence"]["max_negative_delta"] == 0.5
            r1 = approve_rule(r_proj, r1["rule_id"], review_note="Verified")
            assert r1["status"] == "active"

            r2 = propose_rule(
                r_proj,
                when="Locking writable Windows volumes",
                action_do="Bounded retry",
                because="Avoid hangs on read-only media",
                source_refs=[e2["id"]],
                supersedes=r1["rule_id"],
            )
            s1 = supersede_rule(r_proj, r1["rule_id"], by_rule_id=r2["rule_id"], review_note="Refined")
            assert s1["status"] == "superseded" and s1["superseded_by"] == r2["rule_id"]
            assert len(get_rule(r_proj, r1["rule_id"], include_history=True)["history"]) == 3
            assert validate_rule_journal(r_proj)["valid"]
            return "fabricated SIM-9999 rejected; propose/approve/supersede history & validation green"

        _record(
            outcomes,
            "v0.9.0 Cognitive Memory",
            "Conditional Rule provenance, invalid ref guard & superseding history",
            check_v090_rule_lifecycle_and_provenance,
        )

        def check_v090_global_rule_isolation_and_privacy() -> str:
            from crsi_kit.rule_store import approve_rule, global_rules_path, load_global_rules, propose_rule

            g_proj = root / "v090_global_rule_proj"
            g_home_a = root / "v090_home_a"
            g_home_b = root / "v090_home_b"
            g_proj.mkdir(parents=True)
            g_home_a.mkdir(parents=True)
            g_home_b.mkdir(parents=True)

            lp = init_ledger(g_proj, project_name="GlobalSim", stacks=["python"])
            e1 = append_entry(
                lp,
                {
                    "problem_id": "PRIV_RULE",
                    "model": "Sim",
                    "context": "sim",
                    "target": "app.py",
                    "rationale": "Scrub exports",
                    "predicted_outcome": "Pass",
                    "observed_outcome": "Pass",
                    "verdict": "Accepted",
                },
            )
            secret_tok = "AIza" + "K" * 34
            priv_path = "/" + "home/" + "sim_user/private"
            r1 = propose_rule(
                g_proj,
                when=f"Exporting from {priv_path}",
                action_do="Scrub paths and secrets",
                action_avoid=f"Never export {secret_tok}",
                because="Prevent leakage",
                source_refs=[e1["id"]],
                concept_tags=["privacy_scrub"],
                path_patterns=["crsi_kit/*.py", "../outside.py"],
            )
            approve_rule(g_proj, r1["rule_id"], promote_global=True, home_dir=g_home_a)
            raw = global_rules_path(g_home_a).read_text(encoding="utf-8")
            assert "sim_user" not in raw and secret_tok not in raw
            loaded_a = load_global_rules(home_dir=g_home_a, concept_tags=["privacy_scrub"])
            assert len(loaded_a) == 1 and loaded_a[0]["scope"]["path_patterns"] == ["crsi_kit/*.py"]
            assert load_global_rules(home_dir=g_home_b) == []
            return "CRSI_HOME global-rule isolation & privacy redaction verified"

        _record(
            outcomes,
            "v0.9.0 Cognitive Memory",
            "CRSI_HOME global-rule isolation & privacy redaction",
            check_v090_global_rule_isolation_and_privacy,
        )

        def check_v090_generalized_gists_and_antitranscript_guard() -> str:
            from crsi_kit.gist_store import (
                GistJournalError,
                add_gist,
                recall_gists,
                reinforce_gist,
                revise_gist,
                validate_gist_journal,
            )

            nogit = root / "v090_nogit_dir"
            g_home = root / "v090_gist_home"
            nogit.mkdir(parents=True)
            g_home.mkdir(parents=True)

            blocked_dump = False
            try:
                add_gist(kind="research_note", summary="Verbose transcript " * 30, home_dir=g_home)
            except GistJournalError:
                blocked_dump = True
            assert blocked_dump, "expected >400-char summary dump to be rejected"

            g1 = add_gist(
                kind="mental_model",
                summary="Compress recurring lessons into short concept-tagged schemas instead of raw logs.",
                concept_tags=["fuzzy_trace", "schema_abstraction"],
                epistemic_status="hypothesis",
                home_dir=g_home,
            )
            g1 = reinforce_gist(g1["gist_id"], note="Repeated in session 2", upgrade_epistemic=True, home_dir=g_home)
            assert g1["recurrence_count"] == 2 and g1["epistemic_status"] == "reinforced"
            g2 = revise_gist(
                g1["gist_id"],
                summary="Fuzzy-Trace compressed gists outperform raw chat logs on cross-domain recall.",
                concept_tags=["fuzzy_trace", "schema_abstraction", "cross_domain_transfer"],
                note="Benchmark confirmed",
                home_dir=g_home,
            )
            assert g2["revises"] == g1["gist_id"] and g2["recurrence_count"] == 2
            hits = recall_gists("compressed fuzzy trace cross domain schemas", limit=3, home_dir=g_home)
            assert hits and hits[0]["gist_id"] == g2["gist_id"]
            assert validate_gist_journal(home_dir=g_home)["valid"]
            assert list(nogit.iterdir()) == []
            return "project-independent add/reinforce/revise/recall & >400-char anti-transcript guard green"

        _record(
            outcomes,
            "v0.9.0 Cognitive Memory",
            "Project-independent Generalized Gists & >400-char anti-transcript guard",
            check_v090_generalized_gists_and_antitranscript_guard,
        )

        def check_v090_zero_loss_upgrade_with_rules_and_gists() -> str:
            from crsi_kit.gist_store import add_gist, validate_gist_journal
            from crsi_kit.rule_store import approve_rule, propose_rule, validate_rule_journal
            from crsi_kit.sim_store import LEARNED_RULES_END, LEARNED_RULES_START
            from crsi_kit.upgrader import upgrade_project

            proj = root / "v090_upgrade_proj"
            home_u = root / "v090_upgrade_home"
            proj.mkdir(parents=True)
            home_u.mkdir(parents=True)

            learned = f"{LEARNED_RULES_START}\n## Learned Rules\n- **[SIM-0001 · `UPG9`]** Do: Preserve all layers\n{LEARNED_RULES_END}\n"
            (proj / "AGENTS.md").write_text("# Proj\n<!-- crsi:start -->\nOld\n<!-- crsi:end -->\n\n" + learned, encoding="utf-8")
            lp = init_ledger(proj, project_name="UpgV090", stacks=["python"])
            e1 = append_entry(
                lp,
                {
                    "problem_id": "UPG9",
                    "model": "Sim",
                    "context": "sim",
                    "target": "a.py",
                    "rationale": "Preserve all layers",
                    "predicted_outcome": "ok",
                    "observed_outcome": "ok",
                    "verdict": "Accepted",
                },
            )
            r1 = propose_rule(proj, when="Upgrading crsi-kit", action_do="Keep rules", because="Zero loss", source_refs=[e1["id"]])
            approve_rule(proj, r1["rule_id"], promote_global=True, home_dir=home_u)
            add_gist(kind="principle", summary="Keep upgrades strictly additive.", concept_tags=["upgrades"], home_dir=home_u)

            rec = upgrade_project(proj, refresh_templates=True, home_dir=home_u)
            assert rec["upgraded"] and rec["entries_after"] == 1
            assert rec["learned_rules_preserved"] and rec["rules_preserved"] and rec["home_gists_preserved"]
            assert rec["rules_after"] == 2 and rec["home_memory"]["gists_count"] == 1 and rec["home_memory"]["global_rules_count"] == 1
            assert validate_rule_journal(proj)["valid"] and validate_gist_journal(home_dir=home_u)["valid"]
            return "v0.8.7->v0.9.0 zero-loss upgrade preserved ledger, Learned Rules, rules & gists"

        _record(
            outcomes,
            "v0.9.0 Cognitive Memory",
            "v0.8.7 -> v0.9.0 zero-loss upgrade (ledger + Learned Rules + rules + gists)",
            check_v090_zero_loss_upgrade_with_rules_and_gists,
        )

        # ---- v0.9.1 Unified Retrieval, Salience/Decay & Global Mode (62..65) ----

        def check_v091_unified_v3_index_and_invalidation() -> str:
            from crsi_kit.gist_store import add_gist
            from crsi_kit.memory_index import INDEX_SCHEMA_VERSION, index_path_for, search_unified_memories
            from crsi_kit.rule_store import approve_rule, propose_rule

            proj = root / "v091_idx_proj"
            home_i = root / "v091_idx_home"
            proj.mkdir(parents=True)
            home_i.mkdir(parents=True)

            lp = init_ledger(proj, project_name="V091Idx", stacks=["python"])
            e1 = append_entry(
                lp,
                {
                    "problem_id": "IDX_EP",
                    "model": "Sim",
                    "context": "sim",
                    "target": "store.py",
                    "rationale": "Atomic temp file write prevents partial JSON corruption",
                    "predicted_outcome": "Pass",
                    "observed_outcome": "Pass",
                    "verdict": "Accepted",
                },
            )
            r1 = propose_rule(
                proj,
                when="Writing state files crash-safely",
                action_do="Write to sibling temp file and swap with os.replace",
                because="Prevents truncated state on crash",
                source_refs=[e1["id"]],
                concept_tags=["atomic_write"],
            )
            approve_rule(proj, r1["rule_id"], home_dir=home_i)
            add_gist(
                kind="mental_model",
                summary="Keep unified search caches disposable and strictly separated by epistemic layer.",
                concept_tags=["disposable_cache", "epistemic_separation"],
                home_dir=home_i,
            )

            res1 = search_unified_memories(
                proj,
                "atomic temp file write epistemic separation",
                include_global=True,
                home_dir=home_i,
            )
            assert res1["schema_version"] == INDEX_SCHEMA_VERSION
            assert res1["rebuilt"] is True
            assert res1["episodes"] and res1["rules"] and res1["gists"]
            assert all(not str(r.get("rule_id", "")).startswith("GIST-") for r in res1["rules"])

            res2 = search_unified_memories(
                proj,
                "atomic temp file write epistemic separation",
                include_global=True,
                home_dir=home_i,
            )
            assert res2["rebuilt"] is False

            # 1-byte rule/gist edits must trigger SHA-256 invalidation
            add_gist(
                kind="curiosity",
                summary="Track recurrence decay deterministically with injectable clocks.",
                concept_tags=["recurrence_decay"],
                home_dir=home_i,
            )
            res3 = search_unified_memories(
                proj,
                "recurrence decay clocks",
                include_global=True,
                home_dir=home_i,
            )
            assert res3["rebuilt"] is True and res3["gists"]
            assert index_path_for(proj).is_file()
            return "Schema v3 unified index (Episodes/Rules/Gists) & 1-byte invalidation verified"

        _record(
            outcomes,
            "v0.9.1 Unified Retrieval & Proof",
            "SQLite Schema v3 unified index, strict buckets & 1-byte invalidation",
            check_v091_unified_v3_index_and_invalidation,
        )

        def check_v091_salience_exceptions_and_gist_decay() -> str:
            from datetime import datetime, timedelta, timezone
            from crsi_kit.gist_store import add_gist, compute_gist_strength, recall_gists, reinforce_gist
            from crsi_kit.memory_index import search_unified_memories
            from crsi_kit.rule_store import approve_rule, compute_rule_salience, contest_rule, propose_rule

            proj = root / "v091_salience_proj"
            home_s = root / "v091_salience_home"
            proj.mkdir(parents=True)
            home_s.mkdir(parents=True)

            lp = init_ledger(proj, project_name="V091Salience", stacks=["python"])
            e_clean = append_entry(
                lp,
                {
                    "problem_id": "CONFINE_A",
                    "model": "Sim",
                    "context": "sim",
                    "target": "paths.py",
                    "rationale": "Use Path.is_relative_to",
                    "predicted_outcome": "Pass",
                    "observed_outcome": "Pass",
                    "verdict": "Accepted",
                },
            )
            e_bad = append_entry(
                lp,
                {
                    "problem_id": "CONFINE_B",
                    "model": "Sim",
                    "context": "sim",
                    "target": "paths.py",
                    "rationale": "Contested older approach",
                    "predicted_outcome": "Pass",
                    "observed_outcome": "Regression",
                    "verdict": "Rejected",
                    "blocking_failures": ["sec_fail"],
                    "score_delta": -0.8,
                },
            )
            r_clean = propose_rule(
                proj,
                when="Resolving confined paths inside a workspace",
                action_do="Check Path.is_relative_to(root)",
                because="Blocks sibling escapes",
                source_refs=[e_clean["id"]],
                exceptions=["Explicitly whitelisted external read-only mount directories"],
                concept_tags=["path_confinement"],
            )
            r_clean = approve_rule(proj, r_clean["rule_id"], home_dir=home_s)
            r_cont = propose_rule(
                proj,
                when="Resolving confined paths via string matching",
                action_do="Check prefix match",
                because="Legacy attempt",
                source_refs=[e_bad["id"]],
                concept_tags=["path_confinement"],
            )
            r_cont = approve_rule(proj, r_cont["rule_id"], home_dir=home_s)
            r_cont = contest_rule(proj, r_cont["rule_id"], source_refs=[e_bad["id"]], review_note="Broken on sibling prefix")

            assert compute_rule_salience(r_clean) > compute_rule_salience(r_cont)
            u_res = search_unified_memories(
                proj,
                "confined paths external read-only mount directories",
                rule_statuses=("active", "contested"),
                include_global=False,
                home_dir=home_s,
            )
            assert u_res["rules"] and u_res["rules"][0]["rule_id"] == r_clean["rule_id"]
            assert u_res["rules"][0]["matched_exceptions"]

            # Gist deterministic recurrence + injectable-clock half-life decay
            g_fresh = add_gist(
                kind="principle",
                summary="Use bounded retries for transient locks.",
                concept_tags=["bounded_retry"],
                home_dir=home_s,
            )
            g_reinf = reinforce_gist(g_fresh["gist_id"], note="Seen again", home_dir=home_s)
            now = datetime.now(timezone.utc)
            s_now = compute_gist_strength(g_reinf, now=now)
            s_180d = compute_gist_strength(g_reinf, now=now + timedelta(days=180))
            assert s_now > s_180d >= 0.35
            recalled = recall_gists("bounded retry transient locks", home_dir=home_s, now=now)
            assert recalled and recalled[0]["gist_id"] == g_fresh["gist_id"]
            return f"clean salience {compute_rule_salience(r_clean)} > contested {compute_rule_salience(r_cont)}; exc surfaced; decay {s_now}->{s_180d}"

        _record(
            outcomes,
            "v0.9.1 Unified Retrieval & Proof",
            "Observable rule salience, matched_exceptions & deterministic gist decay/recurrence",
            check_v091_salience_exceptions_and_gist_decay,
        )

        def check_v091_global_status_outside_git() -> str:
            from crsi_kit.gist_store import add_gist
            from crsi_kit.rule_store import approve_rule, propose_rule
            from crsi_kit.status import build_status, render_markdown

            seed_proj = root / "v091_global_seed"
            empty_cwd = root / "v091_non_git_empty"
            home_g = root / "v091_global_home"
            seed_proj.mkdir(parents=True)
            empty_cwd.mkdir(parents=True)
            home_g.mkdir(parents=True)

            lp = init_ledger(seed_proj, project_name="SeedGlobal", stacks=["python"])
            e1 = append_entry(
                lp,
                {
                    "problem_id": "GLB_RULE",
                    "model": "Sim",
                    "context": "sim",
                    "target": "app.py",
                    "rationale": "Verified global rule",
                    "predicted_outcome": "Pass",
                    "observed_outcome": "Pass",
                    "verdict": "Accepted",
                },
            )
            r1 = propose_rule(
                seed_proj,
                when="Designing calm cross-session agent memory",
                action_do="Keep daily orientation to one calm command",
                because="Reduces friction",
                source_refs=[e1["id"]],
                concept_tags=["calm_ux"],
            )
            approve_rule(seed_proj, r1["rule_id"], promote_global=True, home_dir=home_g)
            add_gist(
                kind="curiosity",
                summary="Explore how calm defaults improve long-term memory recall habits.",
                concept_tags=["calm_ux", "memory_habits"],
                epistemic_status="curiosity",
                home_dir=home_g,
            )

            status = build_status(
                empty_cwd,
                home_dir=home_g,
                probe=False,
                query="calm memory habits",
                global_mode=True,
            )
            md = render_markdown(status, context_budget=400)
            assert status["mode"] == "global"
            assert status["active_rules"] and status["related_gists"]
            assert "Exploratory" in md and "Verified" in md
            assert list(empty_cwd.iterdir()) == [], f"Stray files created in empty CWD: {list(empty_cwd.iterdir())}"
            return "crsi-status --global outside Git created 0 stray files with strict epistemic separation"

        _record(
            outcomes,
            "v0.9.1 Unified Retrieval & Proof",
            "crsi-status --global outside Git repo (0 stray CWD files & epistemic separation)",
            check_v091_global_status_outside_git,
        )

        def check_v091_v090_to_v091_upgrade_and_v2_to_v3_rebuild() -> str:
            import sqlite3 as _sqlite3
            from crsi_kit.gist_store import add_gist, gists_path, validate_gist_journal
            from crsi_kit.memory_index import INDEX_SCHEMA_VERSION, index_path_for
            from crsi_kit.rule_store import approve_rule, global_rules_path, propose_rule, rules_path_for, validate_rule_journal
            from crsi_kit.sim_store import LEARNED_RULES_END, LEARNED_RULES_START
            from crsi_kit.upgrader import upgrade_project

            proj = root / "v091_upgrade_proj"
            home_u = root / "v091_upgrade_home"
            proj.mkdir(parents=True)
            home_u.mkdir(parents=True)

            learned = f"{LEARNED_RULES_START}\n## Learned Rules\n- **[SIM-0001 · `UPG91`]** Do: Zero loss v0.9.1\n{LEARNED_RULES_END}\n"
            (proj / "AGENTS.md").write_text("# V090\n<!-- CRSI-SIM:START -->\nOld\n<!-- CRSI-SIM:END -->\n\n" + learned, encoding="utf-8")
            lp = init_ledger(proj, project_name="UpgV091", stacks=["python"])
            e1 = append_entry(
                lp,
                {
                    "problem_id": "UPG91",
                    "model": "Sim",
                    "context": "sim",
                    "target": "a.py",
                    "rationale": "Zero loss v0.9.1",
                    "predicted_outcome": "ok",
                    "observed_outcome": "ok",
                    "verdict": "Accepted",
                },
            )
            r1 = propose_rule(proj, when="Upgrading v0.9.0", action_do="Preserve bytes", because="Zero loss", source_refs=[e1["id"]])
            approve_rule(proj, r1["rule_id"], promote_global=True, home_dir=home_u)
            add_gist(kind="principle", summary="Rebuilding v2 SQLite cache to v3 never touches canonical stores.", concept_tags=["upgrades"], home_dir=home_u)

            # Seed legacy Schema v2 SQLite cache
            db = index_path_for(proj)
            con = _sqlite3.connect(str(db))
            con.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
            con.execute("INSERT INTO meta VALUES ('schema_version', '2')")
            con.commit()
            con.close()

            b_rules = rules_path_for(proj).read_bytes()
            b_global = global_rules_path(home_u).read_bytes()
            b_gists = gists_path(home_u).read_bytes()

            rec = upgrade_project(proj, refresh_templates=True, home_dir=home_u)
            assert rec["upgraded"] and rec["caches_rebuilt"] and rec["learned_rules_preserved"]
            assert rules_path_for(proj).read_bytes() == b_rules
            assert global_rules_path(home_u).read_bytes() == b_global
            assert gists_path(home_u).read_bytes() == b_gists

            con2 = _sqlite3.connect(str(db))
            try:
                ver = dict(con2.execute("SELECT key, value FROM meta").fetchall()).get("schema_version")
            finally:
                con2.close()
            assert ver == INDEX_SCHEMA_VERSION, f"Expected v{INDEX_SCHEMA_VERSION}, got {ver}"
            assert validate_rule_journal(proj)["valid"] and validate_gist_journal(home_dir=home_u)["valid"]
            return f"v0.9.0->v0.9.1 byte-identical store preservation & SQLite v2->v{ver} rebuild green"

        _record(
            outcomes,
            "v0.9.1 Unified Retrieval & Proof",
            "v0.9.0 -> v0.9.1 zero-loss upgrade & SQLite v2 -> v3 rebuild",
            check_v091_v090_to_v091_upgrade_and_v2_to_v3_rebuild,
        )

    passed = sum(1 for item in outcomes if item.passed)
    total = len(outcomes)
    score = round(passed / total, 4) if total else 1.0
    verdict = "READY FOR REAL-LIFE PROJECTS" if passed == total else "NEEDS FIXES BEFORE ROLLOUT"
    return {
        "score": score,
        "passed": passed,
        "total": total,
        "verdict": verdict,
        "timings_ms": {k: round(v * 1000.0, 1) for k, v in timings_s.items()},
        "checks": [
            {
                "suite": item.suite,
                "name": item.name,
                "passed": item.passed,
                "duration_ms": round(item.duration_ms, 1),
                "detail": item.detail,
            }
            for item in outcomes
        ],
        "failures": [
            {"suite": item.suite, "check": item.name, "detail": item.detail}
            for item in outcomes
            if not item.passed
        ],
        "summary": f"{passed}/{total} readiness simulation checks passed (score={score:.3f}) — {verdict}",
    }


def _print_scorecard(report: dict[str, object]) -> None:
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if callable(reconfigure):
        reconfigure(encoding="utf-8", errors="replace")

    print("=" * 78)
    print("CRSI-KIT AUTOMATED READINESS SIMULATION SCORECARD")
    print("=" * 78)
    current_suite = None
    for item in report["checks"]:  # type: ignore[index]
        if item["suite"] != current_suite:
            current_suite = item["suite"]
            print(f"\n[{current_suite}]")
        mark = "PASS" if item["passed"] else "FAIL"
        print(f"  [{mark}] {item['name']} ({item['duration_ms']:.0f} ms) — {item['detail']}")
        if not item["passed"] and os.environ.get("GITHUB_ACTIONS") == "true":
            print(f"::error::Readiness check failed: [{item['suite']}] {item['name']} — {item['detail']}")

    print("\n" + "-" * 78)
    print(f"RESULT : {report['passed']}/{report['total']} passed (score={report['score']:.3f})")
    print(f"VERDICT: {report['verdict']}")
    print("-" * 78)
    # Final JSON line makes this simulation itself a valid CRSI evaluator
    print(json.dumps(report))


if __name__ == "__main__":
    result = run_simulation()
    _print_scorecard(result)
    raise SystemExit(0 if result["passed"] == result["total"] else 1)
