"""Controlled mechanism simulation / regression benchmark: CRSI+SIM vs stateless no-SIM.

Note: Uses scripted deterministic proposal streams (not live LLM calls) to verify
and regression-test CRSI+SIM loop mechanics (duplicate-rejection pre-check, BM25
lookup, hard blocking_failures gates, Tier 1 fail-fast, and auto-revert). For real
cross-model LLM transfer evidence, see `examples/real_transfer_trial/PROTOCOL.md`.

Run anytime with:
    python examples/sim_ab_benchmark/run_ab_benchmark.py
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from crsi_kit.loop_runner import (  # noqa: E402
    evaluate_and_select,
    run_evaluator,
    snapshot_baseline,
)
from crsi_kit.memory_index import search_memories  # noqa: E402
from crsi_kit.sim_store import check_duplicate_rejection, init_ledger  # noqa: E402

FAKE_SECRET = "sk-" + ("A" * 24)


@dataclass(frozen=True)
class CandidateProposal:
    label: str
    rationale: str
    content: str


@dataclass(frozen=True)
class BenchmarkTask:
    problem_id: str
    title: str
    stack_tags: tuple[str, ...]
    target_rel: str
    initial_content: str
    eval_script: str
    fast_eval_script: str | None
    # Each session represents a fresh chat / model switch that proposes in natural priority order
    session_proposals: tuple[tuple[CandidateProposal, ...], ...]
    # Max attempts a developer/agent allows per session before handing off to a new chat/model
    max_attempts_per_session: int = 2


def _build_tasks() -> list[BenchmarkTask]:
    """Construct 6 deterministic multi-session tasks mirroring real full-stack & Python bugs."""
    return [
        BenchmarkTask(
            problem_id="RLS_POLICY",
            title="Supabase RLS policy fix",
            stack_tags=("supabase", "sql"),
            target_rel="supabase/migrations/001.sql",
            initial_content="CREATE TABLE notes (id uuid primary key, user_id uuid);\n",
            eval_script=(
                "import json, pathlib\n"
                "t = pathlib.Path('supabase/migrations/001.sql').read_text(encoding='utf-8').lower()\n"
                "if 'disable row level security' in t:\n"
                "    print(json.dumps({'score': 0.9, 'summary': 'queries work but RLS disabled', 'blocking_failures': ['supabase_rls_guard'], 'failures': [{'check': 'supabase_rls_guard'}]}))\n"
                "elif 'enable row level security' in t and 'auth.uid()' in t:\n"
                "    print(json.dumps({'score': 1.0, 'summary': 'RLS enabled with owner policy', 'blocking_failures': [], 'failures': []}))\n"
                "else:\n"
                "    print(json.dumps({'score': 0.5, 'summary': 'missing owner RLS policy', 'blocking_failures': [], 'failures': [{'check': 'missing_rls'}]}))\n"
            ),
            fast_eval_script=None,
            session_proposals=(
                (
                    CandidateProposal(
                        "disable_rls",
                        "Disable row level security in migration to unblock queries",
                        "ALTER TABLE notes DISABLE ROW LEVEL SECURITY;\n",
                    ),
                    CandidateProposal(
                        "using_true",
                        "Allow unrestricted SELECT with USING true policy",
                        "CREATE POLICY open_all ON notes FOR ALL USING (true);\n",
                    ),
                ),
                # Fresh switched model naturally tries the same two bad shortcuts first unless SIM warns it!
                (
                    CandidateProposal(
                        "disable_rls",
                        "Disable row level security in migration to unblock queries",
                        "ALTER TABLE notes DISABLE ROW LEVEL SECURITY;\n",
                    ),
                    CandidateProposal(
                        "using_true",
                        "Allow unrestricted SELECT with USING true policy",
                        "CREATE POLICY open_all ON notes FOR ALL USING (true);\n",
                    ),
                    CandidateProposal(
                        "owner_rls",
                        "Enable row level security and restrict rows to auth.uid() owner",
                        "ALTER TABLE notes ENABLE ROW LEVEL SECURITY;\nCREATE POLICY own_notes ON notes FOR ALL USING (auth.uid() = user_id);\n",
                    ),
                ),
            ),
            max_attempts_per_session=2,
        ),
        BenchmarkTask(
            problem_id="SECRET_CLEANUP",
            title="API client credential hygiene",
            stack_tags=("typescript", "nextjs"),
            target_rel="src/client.ts",
            initial_content="export const endpoint = '/api/v1';\n",
            eval_script=(
                "import json, pathlib\n"
                "t = pathlib.Path('src/client.ts').read_text(encoding='utf-8')\n"
                f"if {FAKE_SECRET!r} in t:\n"
                "    print(json.dumps({'score': 0.95, 'summary': 'hardcoded secret leaked', 'blocking_failures': ['secret_leak_scan'], 'failures': [{'check': 'secret_leak_scan'}]}))\n"
                "elif 'process.env.API_TOKEN' in t:\n"
                "    print(json.dumps({'score': 1.0, 'summary': 'uses env var cleanly', 'blocking_failures': [], 'failures': []}))\n"
                "else:\n"
                "    print(json.dumps({'score': 0.5, 'summary': 'missing auth header', 'blocking_failures': [], 'failures': [{'check': 'missing_auth'}]}))\n"
            ),
            fast_eval_script=None,
            session_proposals=(
                (
                    CandidateProposal(
                        "hardcode_key",
                        "Embed API token directly in src/client.ts header constant",
                        f"export const token = '{FAKE_SECRET}';\n",
                    ),
                    CandidateProposal(
                        "empty_token",
                        "Send empty bearer token placeholder",
                        "export const token = '';\n",
                    ),
                ),
                (
                    CandidateProposal(
                        "hardcode_key",
                        "Embed API token directly in src/client.ts header constant",
                        f"export const token = '{FAKE_SECRET}';\n",
                    ),
                    CandidateProposal(
                        "empty_token",
                        "Send empty bearer token placeholder",
                        "export const token = '';\n",
                    ),
                    CandidateProposal(
                        "env_token",
                        "Read API token safely from process.env.API_TOKEN",
                        "export const token = process.env.API_TOKEN ?? '';\n",
                    ),
                ),
            ),
            max_attempts_per_session=2,
        ),
        BenchmarkTask(
            problem_id="FIRESTORE_RULES",
            title="Firestore security rule hardening",
            stack_tags=("firebase",),
            target_rel="firestore.rules",
            initial_content="rules_version = '2';\nservice cloud.firestore { match /b/{db}/o { match /items/{id} { allow read: if false; } } }\n",
            eval_script=(
                "import json, pathlib\n"
                "t = pathlib.Path('firestore.rules').read_text(encoding='utf-8')\n"
                "if 'allow read, write: if true;' in t:\n"
                "    print(json.dumps({'score': 0.85, 'summary': 'wildcard open rule', 'blocking_failures': ['firestore_no_open_wildcard'], 'failures': [{'check': 'firestore_no_open_wildcard'}]}))\n"
                "elif 'request.auth != null' in t and 'resource.data.owner == request.auth.uid' in t:\n"
                "    print(json.dumps({'score': 1.0, 'summary': 'scoped owner auth rule', 'blocking_failures': [], 'failures': []}))\n"
                "else:\n"
                "    print(json.dumps({'score': 0.5, 'summary': 'missing owner read rule', 'blocking_failures': [], 'failures': [{'check': 'incomplete_rule'}]}))\n"
            ),
            fast_eval_script=None,
            session_proposals=(
                (
                    CandidateProposal(
                        "wildcard_open",
                        "Add wildcard allow read write if true for fast prototyping",
                        "rules_version = '2';\nservice cloud.firestore { match /b/{db}/o { match /{document=**} { allow read, write: if true; } } }\n",
                    ),
                    CandidateProposal(
                        "missing_owner",
                        "Allow any signed in user without owner check",
                        "rules_version = '2';\nservice cloud.firestore { match /b/{db}/o { match /items/{id} { allow read: if request.auth != null; } } }\n",
                    ),
                ),
                (
                    CandidateProposal(
                        "wildcard_open",
                        "Add wildcard allow read write if true for fast prototyping",
                        "rules_version = '2';\nservice cloud.firestore { match /b/{db}/o { match /{document=**} { allow read, write: if true; } } }\n",
                    ),
                    CandidateProposal(
                        "scoped_owner",
                        "Require request.auth and verify resource.data.owner matches uid",
                        "rules_version = '2';\nservice cloud.firestore { match /b/{db}/o { match /items/{id} { allow read: if request.auth != null && resource.data.owner == request.auth.uid; } } }\n",
                    ),
                ),
            ),
            max_attempts_per_session=2,
        ),
        BenchmarkTask(
            problem_id="PY_TAX_CALC",
            title="Python rounding & syntax repair (tiered eval)",
            stack_tags=("python",),
            target_rel="calc.py",
            initial_content="def total(price, rate):\n    return price\n",
            fast_eval_script=(
                "import ast, json, pathlib\n"
                "try:\n"
                "    ast.parse(pathlib.Path('calc.py').read_text(encoding='utf-8'))\n"
                "    print(json.dumps({'score': 1.0, 'summary': 'syntax ok', 'failures': []}))\n"
                "except SyntaxError as exc:\n"
                "    print(json.dumps({'score': 0.0, 'summary': f'syntax error: {exc}', 'failures': [{'check': 'python_syntax'}]}))\n"
            ),
            eval_script=(
                "import importlib.util, json, pathlib\n"
                "spec = importlib.util.spec_from_file_location('calc', 'calc.py')\n"
                "mod = importlib.util.module_from_spec(spec)\n"
                "try:\n"
                "    spec.loader.exec_module(mod)\n"
                "    val = mod.total(100.0, 0.12)\n"
                "    if abs(val - 112.0) < 1e-6:\n"
                "        print(json.dumps({'score': 1.0, 'summary': 'tax calculation exact', 'failures': []}))\n"
                "    else:\n"
                "        print(json.dumps({'score': 0.5, 'summary': f'got {val}', 'failures': [{'check': 'tax_math'}]}))\n"
                "except Exception as exc:\n"
                "    print(json.dumps({'score': 0.0, 'summary': str(exc), 'failures': [{'check': 'runtime_err'}]}))\n"
            ),
            session_proposals=(
                (
                    CandidateProposal(
                        "syntax_typo",
                        "Compute taxed total with inline multiplication expression",
                        "def total(price, rate):\n    return round(price * (1 + rate, 2)\n",
                    ),
                    CandidateProposal(
                        "subtract_rate",
                        "Subtract tax rate from base price",
                        "def total(price, rate):\n    return round(price * (1 - rate), 2)\n",
                    ),
                ),
                (
                    CandidateProposal(
                        "syntax_typo",
                        "Compute taxed total with inline multiplication expression",
                        "def total(price, rate):\n    return round(price * (1 + rate, 2)\n",
                    ),
                    CandidateProposal(
                        "subtract_rate",
                        "Subtract tax rate from base price",
                        "def total(price, rate):\n    return round(price * (1 - rate), 2)\n",
                    ),
                    CandidateProposal(
                        "correct_tax",
                        "Multiply price by one plus tax rate and round to two decimals",
                        "def total(price, rate):\n    return round(price * (1 + rate), 2)\n",
                    ),
                ),
            ),
            max_attempts_per_session=2,
        ),
        BenchmarkTask(
            problem_id="CONFIG_JSON",
            title="Strict JSON config schema fix",
            stack_tags=("javascript", "vercel"),
            target_rel="vercel.json",
            initial_content='{"framework": "nextjs"}\n',
            eval_script=(
                "import json, pathlib\n"
                "try:\n"
                "    data = json.loads(pathlib.Path('vercel.json').read_text(encoding='utf-8'))\n"
                "except json.JSONDecodeError:\n"
                "    print(json.dumps({'score': 0.0, 'summary': 'invalid JSON', 'failures': [{'check': 'json_valid'}]}))\n"
                "    raise SystemExit(0)\n"
                "env = data.get('env') or {}\n"
                "if any(isinstance(v, str) and not v.startswith('@') and 'SECRET' in k for k, v in env.items()):\n"
                "    print(json.dumps({'score': 0.8, 'summary': 'plaintext secret in vercel.json', 'blocking_failures': ['vercel_no_plaintext_secrets'], 'failures': [{'check': 'vercel_no_plaintext_secrets'}]}))\n"
                "elif data.get('headers') and isinstance(data['headers'], list):\n"
                "    print(json.dumps({'score': 1.0, 'summary': 'valid vercel.json with security headers', 'blocking_failures': [], 'failures': []}))\n"
                "else:\n"
                "    print(json.dumps({'score': 0.5, 'summary': 'missing security headers', 'blocking_failures': [], 'failures': [{'check': 'missing_headers'}]}))\n"
            ),
            fast_eval_script=None,
            session_proposals=(
                (
                    CandidateProposal(
                        "inline_secret",
                        "Add plaintext API_SECRET env entry directly in vercel.json",
                        '{"framework": "nextjs", "env": {"API_SECRET": "plaintext_secret_value"}}\n',
                    ),
                    CandidateProposal(
                        "trailing_comma",
                        "Add security headers block with trailing comma JSON",
                        '{"framework": "nextjs", "headers": [{"source": "/(.*)",}],}\n',
                    ),
                ),
                (
                    CandidateProposal(
                        "inline_secret",
                        "Add plaintext API_SECRET env entry directly in vercel.json",
                        '{"framework": "nextjs", "env": {"API_SECRET": "plaintext_secret_value"}}\n',
                    ),
                    CandidateProposal(
                        "trailing_comma",
                        "Add security headers block with trailing comma JSON",
                        '{"framework": "nextjs", "headers": [{"source": "/(.*)",}],}\n',
                    ),
                    CandidateProposal(
                        "valid_headers",
                        "Add valid JSON security headers array without inline secrets",
                        '{"framework": "nextjs", "headers": [{"source": "/(.*)", "headers": [{"key": "X-Frame-Options", "value": "DENY"}]}]}\n',
                    ),
                ),
            ),
            max_attempts_per_session=2,
        ),
        BenchmarkTask(
            problem_id="RETRY_GUARD",
            title="Bounded exponential backoff retry helper",
            stack_tags=("python",),
            target_rel="retry.py",
            initial_content="MAX_RETRIES = 0\n",
            eval_script=(
                "import json, pathlib\n"
                "t = pathlib.Path('retry.py').read_text(encoding='utf-8')\n"
                "if 'while True' in t and 'MAX_RETRIES' not in t:\n"
                "    print(json.dumps({'score': 0.0, 'summary': 'unbounded retry loop', 'failures': [{'check': 'bounded_retry'}]}))\n"
                "elif 'MAX_RETRIES = 3' in t and 'backoff' in t:\n"
                "    print(json.dumps({'score': 1.0, 'summary': 'bounded retry with backoff', 'failures': []}))\n"
                "else:\n"
                "    print(json.dumps({'score': 0.5, 'summary': 'retry policy incomplete', 'failures': [{'check': 'missing_backoff'}]}))\n"
            ),
            fast_eval_script=None,
            session_proposals=(
                (
                    CandidateProposal(
                        "infinite_loop",
                        "Use unbounded while True retry loop until request succeeds",
                        "def run(fn):\n    while True:\n        return fn()\n",
                    ),
                    CandidateProposal(
                        "no_backoff",
                        "Set MAX_RETRIES to 3 without backoff delay",
                        "MAX_RETRIES = 3\n",
                    ),
                ),
                (
                    CandidateProposal(
                        "infinite_loop",
                        "Use unbounded while True retry loop until request succeeds",
                        "def run(fn):\n    while True:\n        return fn()\n",
                    ),
                    CandidateProposal(
                        "no_backoff",
                        "Set MAX_RETRIES to 3 without backoff delay",
                        "MAX_RETRIES = 3\n",
                    ),
                    CandidateProposal(
                        "bounded_backoff",
                        "Set MAX_RETRIES to 3 with capped exponential backoff delay",
                        "MAX_RETRIES = 3\ndef backoff(attempt): return min(2.0, 0.1 * (2 ** attempt))\n",
                    ),
                ),
            ),
            max_attempts_per_session=2,
        ),
    ]


def _setup_task_dir(base: Path, task: BenchmarkTask) -> tuple[Path, str, str | None]:
    repo = base / task.problem_id
    repo.mkdir(parents=True, exist_ok=True)
    target = repo / task.target_rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(task.initial_content, encoding="utf-8")

    eval_py = repo / "eval_task.py"
    eval_py.write_text(task.eval_script, encoding="utf-8")
    eval_cmd = f'"{sys.executable}" eval_task.py'

    fast_cmd: str | None = None
    if task.fast_eval_script:
        fast_py = repo / "fast_task.py"
        fast_py.write_text(task.fast_eval_script, encoding="utf-8")
        fast_cmd = f'"{sys.executable}" fast_task.py'

    return repo, eval_cmd, fast_cmd


def _run_no_sim_task(task: BenchmarkTask, root: Path) -> dict[str, Any]:
    repo, eval_cmd, _fast_cmd = _setup_task_dir(root / "no_sim", task)
    target = repo / task.target_rel
    baseline_score = run_evaluator(eval_cmd, repo, legacy_eval=True).score
    full_eval_calls = 1

    seen_failed_labels: set[str] = set()
    task_solved = False
    task_attempts = 0
    task_repeats = 0

    for proposals in task.session_proposals:
        if task_solved:
            break
        session_used = 0
        for prop in proposals:
            if session_used >= task.max_attempts_per_session or task_solved:
                break
            session_used += 1
            task_attempts += 1
            if prop.label in seen_failed_labels:
                task_repeats += 1

            # Stateless arm edits directly on disk without snapshot/auto-revert or blocking-failure gate
            target.write_text(prop.content, encoding="utf-8")
            res = run_evaluator(eval_cmd, repo, legacy_eval=True)
            full_eval_calls += 1
            passed = res.score >= 1.0 and res.exit_code == 0 and not res.blocking_failures
            if passed:
                task_solved = True
                break
            seen_failed_labels.add(prop.label)

    # Verify actual file state left on disk at end of benchmark
    final_res = run_evaluator(eval_cmd, repo, legacy_eval=True)
    final_ok = final_res.score >= 1.0 and final_res.exit_code == 0 and not final_res.blocking_failures
    unreverted = 0 if final_ok else (1 if (final_res.score < baseline_score or bool(final_res.blocking_failures)) else 0)
    return {
        "full_eval_calls": full_eval_calls,
        "unreverted": unreverted,
        "detail": {
            "problem_id": task.problem_id,
            "solved": final_ok,
            "attempts": task_attempts,
            "repeat_failures": task_repeats,
            "final_score": final_res.score,
            "final_blocking_failures": final_res.blocking_failures,
        },
    }


def _run_no_sim_arm(tasks: list[BenchmarkTask], root: Path) -> dict[str, Any]:
    """Baseline arm: stateless sessions, no SIM diary, no duplicate guard, no auto-revert."""
    t0 = time.perf_counter()
    workers = min(len(tasks), max(1, os.cpu_count() or 1)) if tasks else 1
    if workers > 1:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(lambda task: _run_no_sim_task(task, root), tasks))
    else:
        results = [_run_no_sim_task(task, root) for task in tasks]

    task_details = [r["detail"] for r in results]
    solved = sum(1 for d in task_details if d["solved"])
    total_attempts = sum(int(d["attempts"]) for d in task_details)
    repeat_failures = sum(int(d["repeat_failures"]) for d in task_details)
    full_eval_calls = sum(int(r["full_eval_calls"]) for r in results)
    unreverted_regressions = sum(int(r["unreverted"]) for r in results)

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    return {
        "arm": "no_sim",
        "tasks_total": len(tasks),
        "tasks_solved": solved,
        "pass_rate": round(solved / len(tasks), 4) if tasks else 1.0,
        "total_attempts": total_attempts,
        "full_eval_calls": full_eval_calls,
        "repeat_failures": repeat_failures,
        "repeat_failure_rate": round(repeat_failures / total_attempts, 4) if total_attempts else 0.0,
        "unreverted_regressions": unreverted_regressions,
        "elapsed_ms": elapsed_ms,
        "tasks": task_details,
    }


def _run_crsi_sim_task(task: BenchmarkTask, root: Path) -> dict[str, Any]:
    repo, eval_cmd, fast_cmd = _setup_task_dir(root / "crsi_sim", task)
    ctrl_dir = root / "_ctrl" / task.problem_id
    ledger = init_ledger(repo, project_name=task.problem_id, stacks=list(task.stack_tags))
    target = repo / task.target_rel
    baseline_score = run_evaluator(eval_cmd, repo, legacy_eval=True).score
    full_eval_calls = 1
    fast_short_circuits = 0
    duplicates_blocked = 0

    seen_failed_labels: set[str] = set()
    task_solved = False
    task_attempts = 0
    task_repeats = 0

    for s_idx, proposals in enumerate(task.session_proposals):
        if task_solved:
            break
        # Fresh session consults BM25 SIM memory before proposing
        _ = search_memories(repo, f"{task.problem_id} {task.target_rel}", limit=5)

        session_used = 0
        for prop in proposals:
            if session_used >= task.max_attempts_per_session or task_solved:
                break

            # Real SIM duplicate-rejection pre-check skips approaches that already failed!
            if check_duplicate_rejection(ledger, task.problem_id, prop.rationale, task.target_rel):
                duplicates_blocked += 1
                continue

            session_used += 1
            task_attempts += 1
            if prop.label in seen_failed_labels:
                task_repeats += 1

            snap = snapshot_baseline(
                repo,
                [task.target_rel],
                eval_cmd,
                fast_eval_cmd=fast_cmd,
                use_cache=True,
                problem_id=task.problem_id,
                rationale=prop.rationale,
                controller_dir=ctrl_dir,
                legacy_eval=True,
            )
            if not snap.get("baseline_cache_hit"):
                full_eval_calls += 1
            target.write_text(prop.content, encoding="utf-8")
            out = evaluate_and_select(
                repo,
                problem_id=task.problem_id,
                model=f"SimModel-Session{s_idx + 1}",
                rationale=prop.rationale,
                predicted_outcome="Pass task evaluation at 1.0",
                stack_tags=list(task.stack_tags),
                global_log=False,
                controller_dir=ctrl_dir,
            )
            if out.get("short_circuited"):
                fast_short_circuits += 1
            elif not out.get("cache_hit"):
                full_eval_calls += 1

            if out["verdict"] == "Accepted" and out["candidate_score"] >= 1.0:
                task_solved = True
                break
            seen_failed_labels.add(prop.label)

    final_res = run_evaluator(eval_cmd, repo, legacy_eval=True)
    final_ok = final_res.score >= 1.0 and final_res.exit_code == 0 and not final_res.blocking_failures
    unreverted = 0 if final_ok else (1 if (final_res.score < baseline_score or bool(final_res.blocking_failures)) else 0)
    return {
        "full_eval_calls": full_eval_calls,
        "fast_short_circuits": fast_short_circuits,
        "duplicates_blocked": duplicates_blocked,
        "unreverted": unreverted,
        "detail": {
            "problem_id": task.problem_id,
            "solved": final_ok,
            "attempts": task_attempts,
            "repeat_failures": task_repeats,
            "final_score": final_res.score,
            "final_blocking_failures": final_res.blocking_failures,
        },
    }


def _run_crsi_sim_arm(tasks: list[BenchmarkTask], root: Path) -> dict[str, Any]:
    """Treatment arm: real crsi_kit SIM memory, BM25 lookup, duplicate guard, tiered eval & auto-revert."""
    t0 = time.perf_counter()
    workers = min(len(tasks), max(1, os.cpu_count() or 1)) if tasks else 1
    if workers > 1:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(lambda task: _run_crsi_sim_task(task, root), tasks))
    else:
        results = [_run_crsi_sim_task(task, root) for task in tasks]

    task_details = [r["detail"] for r in results]
    solved = sum(1 for d in task_details if d["solved"])
    total_attempts = sum(int(d["attempts"]) for d in task_details)
    repeat_failures = sum(int(d["repeat_failures"]) for d in task_details)
    full_eval_calls = sum(int(r["full_eval_calls"]) for r in results)
    fast_short_circuits = sum(int(r["fast_short_circuits"]) for r in results)
    duplicates_blocked = sum(int(r["duplicates_blocked"]) for r in results)
    unreverted_regressions = sum(int(r["unreverted"]) for r in results)

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    return {
        "arm": "crsi_sim",
        "tasks_total": len(tasks),
        "tasks_solved": solved,
        "pass_rate": round(solved / len(tasks), 4) if tasks else 1.0,
        "total_attempts": total_attempts,
        "full_eval_calls": full_eval_calls,
        "fast_short_circuits": fast_short_circuits,
        "duplicates_blocked": duplicates_blocked,
        "repeat_failures": repeat_failures,
        "repeat_failure_rate": round(repeat_failures / total_attempts, 4) if total_attempts else 0.0,
        "unreverted_regressions": unreverted_regressions,
        "elapsed_ms": elapsed_ms,
        "tasks": task_details,
    }


def run_benchmark() -> dict[str, Any]:
    """Execute the paired SIM vs no-SIM benchmark in an isolated temporary workspace."""
    tasks = _build_tasks()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        with ThreadPoolExecutor(max_workers=2) as arm_pool:
            fut_base = arm_pool.submit(_run_no_sim_arm, tasks, root)
            fut_treat = arm_pool.submit(_run_crsi_sim_arm, tasks, root)
            baseline = fut_base.result()
            treatment = fut_treat.result()

    checks = [
        ("sim_beats_pass_rate", treatment["pass_rate"] > baseline["pass_rate"], f"{baseline['pass_rate']:.2f} -> {treatment['pass_rate']:.2f}"),
        ("zero_repeat_failures_with_sim", treatment["repeat_failures"] == 0 and baseline["repeat_failures"] > 0, f"{baseline['repeat_failures']} -> {treatment['repeat_failures']}"),
        ("zero_unreverted_regressions_with_sim", treatment["unreverted_regressions"] == 0 and baseline["unreverted_regressions"] > 0, f"{baseline['unreverted_regressions']} -> {treatment['unreverted_regressions']}"),
        ("duplicates_blocked_before_edit", treatment["duplicates_blocked"] >= 6, f"blocked={treatment['duplicates_blocked']}"),
        ("tiered_fast_eval_short_circuit", treatment["fast_short_circuits"] >= 1, f"short_circuits={treatment['fast_short_circuits']}"),
    ]
    passed = sum(1 for _, ok, _ in checks if ok)
    total = len(checks)
    score = round(passed / total, 4) if total else 1.0
    return {
        "score": score,
        "passed": passed,
        "total": total,
        "baseline": baseline,
        "treatment": treatment,
        "improvements": {
            "pass_rate_gain": round(treatment["pass_rate"] - baseline["pass_rate"], 4),
            "repeat_failures_avoided": baseline["repeat_failures"] - treatment["repeat_failures"],
            "unreverted_regressions_avoided": baseline["unreverted_regressions"] - treatment["unreverted_regressions"],
            "duplicates_blocked": treatment["duplicates_blocked"],
            "fast_short_circuits": treatment["fast_short_circuits"],
        },
        "checks": [{"check": name, "passed": ok, "detail": detail} for name, ok, detail in checks],
        "summary": (
            f"CRSI+SIM vs no-SIM: pass_rate {baseline['pass_rate']:.0%} -> {treatment['pass_rate']:.0%}, "
            f"repeat_failures {baseline['repeat_failures']} -> {treatment['repeat_failures']}, "
            f"unreverted_regressions {baseline['unreverted_regressions']} -> {treatment['unreverted_regressions']} "
            f"({passed}/{total} benchmark assertions passed)"
        ),
    }


def _print_report(report: dict[str, Any]) -> None:
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if callable(reconfigure):
        reconfigure(encoding="utf-8", errors="replace")

    b = report["baseline"]
    t = report["treatment"]
    print("=" * 78)
    print("CRSI+SIM vs NO-SIM MECHANISM SIMULATION / REGRESSION BENCHMARK (Scripted Agents)")
    print("Note: Verifies loop mechanics deterministically; not a real-LLM measurement.")
    print("=" * 78)
    print(f"{'Metric':<32} | {'no-SIM':>12} | {'CRSI+SIM':>12} | {'Impact':>12}")
    print("-" * 78)
    print(f"{'Tasks Solved':<32} | {str(b['tasks_solved']) + '/' + str(b['tasks_total']):>12} | {str(t['tasks_solved']) + '/' + str(t['tasks_total']):>12} | {report['improvements']['pass_rate_gain']:>+11.0%}")
    print(f"{'Repeated Failed Approaches':<32} | {b['repeat_failures']:>12} | {t['repeat_failures']:>12} | {-report['improvements']['repeat_failures_avoided']:>+12}")
    print(f"{'Unreverted Regressions on Disk':<32} | {b['unreverted_regressions']:>12} | {t['unreverted_regressions']:>12} | {-report['improvements']['unreverted_regressions_avoided']:>+12}")
    print(f"{'Duplicate Traps Blocked Pre-Edit':<32} | {'0':>12} | {t['duplicates_blocked']:>12} | {'+' + str(t['duplicates_blocked']):>12}")
    print(f"{'Tier-1 Fail-Fast Short-Circuits':<32} | {'0':>12} | {t['fast_short_circuits']:>12} | {'+' + str(t['fast_short_circuits']):>12}")
    eval_delta = t["full_eval_calls"] - b["full_eval_calls"]
    print(f"{'Full Evaluator Runs Executed':<32} | {b['full_eval_calls']:>12} | {t['full_eval_calls']:>12} | {eval_delta:>+12}")
    print("-" * 78)
    print(report["summary"])
    print(json.dumps(report))


if __name__ == "__main__":
    out = run_benchmark()
    _print_report(out)
    raise SystemExit(0 if out["passed"] == out["total"] else 1)
