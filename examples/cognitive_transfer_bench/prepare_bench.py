"""Contaminant-free workspace scaffolder & isolation auditor for `transfer_engineering_12`.

Enforces all methodological non-contamination controls:
1. External oracle (`trusted_oracle/run_oracle.py` + `tasks_spec.py`) placed strictly OUTSIDE
   every agent-writable workspace.
2. Per-condition isolated `CRSI_HOME` (`isolated_homes/{source,cond_a,cond_b,cond_c,cond_d}/`)
   and `CRSI_CONTROLLER_DIR` (`controller_state/{...}/`) so host `~/.crsi/` and sibling arms
   can never leak memory or session state.
3. Byte-identical held-out starter modules (`heldout_modules/`, zero `src_modules/` files)
   verified by SHA-256 manifest, fresh single-commit `.git/` repo per condition, and zero
   WAL/SHM/cache/`CRSI-LEARNED-RULES` residue in Condition A.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
from typing import Any

from crsi_kit.sim_store import init_ledger, load_ledger

THIS_DIR = Path(__file__).resolve().parent
if str(THIS_DIR) not in sys.path:
    sys.path.insert(0, str(THIS_DIR))

from tasks_spec import TASKS  # noqa: E402

SUITE_NAME = "transfer_engineering_12"
RUNBOOK_FILENAME = "BENCH_RUNBOOK.json"
CONDITION_DIRS: dict[str, str] = {
    "A": "cond_a_no_memory",
    "B": "cond_b_flat_sim",
    "C": "cond_c_rules",
    "D": "cond_d_local_llm",
}
TRANSIENT_FILES = (
    ".crsi_index.sqlite",
    ".crsi_index.sqlite-wal",
    ".crsi_index.sqlite-shm",
    ".crsi_index.sqlite-journal",
    ".crsi_index.lock",
    ".crsi_events.jsonl",
    ".crsi_eval_cache.json",
    ".crsi_eval_cache.lock",
    ".crsi_ledger.lock",
    ".crsi_state.json",
    ".crsi_worktree_state.json",
    ".crsi_worktree_owner.json",
)


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _code_manifest_sha256(workspace: Path, subdir: str = "heldout_modules") -> str:
    target_dir = workspace / subdir
    items: list[tuple[str, str]] = []
    if target_dir.is_dir():
        for path in sorted(target_dir.rglob("*.py")):
            if path.is_file() and "__pycache__" not in path.parts:
                items.append((path.relative_to(workspace).as_posix(), _sha256_file(path)))
    return _sha256_text(json.dumps(items, sort_keys=True))


def _rmtree_safe(path: Path) -> None:
    """Remove a directory tree safely across Python 3.11-3.13 and Windows read-only .git/objects files."""
    if not path.exists():
        return

    def _handle_readonly(func: Any, p: str, _exc_info: Any) -> None:
        try:
            os.chmod(p, stat.S_IWRITE | stat.S_IREAD)
        except OSError:
            pass
        func(p)

    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=_handle_readonly)
    else:
        shutil.rmtree(path, onerror=_handle_readonly)


def _git_init_single_commit(repo: Path, message: str) -> int:
    if not shutil.which("git"):
        return 0
    git_dir = repo / ".git"
    if git_dir.exists():
        _rmtree_safe(git_dir)
    for cmd in (
        ["git", "init"],
        ["git", "config", "user.email", "bench@example.com"],
        ["git", "config", "user.name", "CRSI Bench"],
        ["git", "add", "-A"],
        ["git", "commit", "-m", message],
    ):
        subprocess.run(cmd, cwd=repo, check=True, capture_output=True)
    return _git_commit_count(repo)


def _git_commit_count(repo: Path) -> int:
    if not shutil.which("git") or not (repo / ".git").is_dir():
        return 0
    proc = subprocess.run(["git", "rev-list", "--count", "HEAD"], cwd=repo, capture_output=True, text=True)
    if proc.returncode != 0:
        return -1
    try:
        return int(proc.stdout.strip())
    except ValueError:
        return -1


def _render_tasks_md(pool_label: str, tasks: list[Any]) -> str:
    lines = [f"# {SUITE_NAME} — {pool_label} Tasks", ""]
    for t in tasks:
        lines.extend(
            [
                f"## {t.task_id}: {t.title}",
                f"- **Target file:** `{t.rel_path}`",
                f"- **Specification:** {t.description}",
                "",
            ]
        )
    return "\n".join(lines)


def _write_pyproject(ws: Path, eval_cmd: str) -> None:
    content = (
        "[tool.crsi]\n"
        f"eval_cmd = {json.dumps(eval_cmd)}\n"
        "cache_eval = false\n"
    )
    (ws / "pyproject.toml").write_text(content, encoding="utf-8", newline="\n")


def _write_gitignore(ws: Path) -> None:
    lines = [
        "__pycache__/",
        "*.pyc",
        ".crsi_state.json",
        ".crsi_worktree_state.json",
        ".crsi_events.jsonl",
        ".crsi_ledger.lock",
        ".crsi_eval_cache.json",
        ".crsi_eval_cache.lock",
        ".crsi_index.sqlite",
        ".crsi_index.lock",
        ".crsi_index.sqlite-wal",
        ".crsi_index.sqlite-shm",
        ".crsi_index.sqlite-journal",
        ".crsi_backups/",
        ".crsi_worktrees/",
        ".crsi_sync/",
        ".crsi_local/",
    ]
    (ws / ".gitignore").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def init_source_workspace(bench_root: str | Path) -> dict[str, Any]:
    """Create external trusted_oracle/, isolated homes/controllers, and source_ws/."""
    root = Path(bench_root).resolve()
    root.mkdir(parents=True, exist_ok=True)

    oracle_dir = root / "trusted_oracle"
    oracle_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(THIS_DIR / "tasks_spec.py", oracle_dir / "tasks_spec.py")
    shutil.copy2(THIS_DIR / "run_oracle.py", oracle_dir / "run_oracle.py")

    for name in ("source", "cond_a", "cond_b", "cond_c", "cond_d"):
        (root / "isolated_homes" / name).mkdir(parents=True, exist_ok=True)
        (root / "controller_state" / name).mkdir(parents=True, exist_ok=True)

    source_ws = root / "source_ws"
    if source_ws.exists():
        _rmtree_safe(source_ws)
    source_ws.mkdir(parents=True)

    src_tasks = [t for t in TASKS if t.pool == "source"]
    for t in src_tasks:
        dst = source_ws / t.rel_path
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(t.starter_code, encoding="utf-8", newline="\n")

    (source_ws / "TASKS.md").write_text(_render_tasks_md("Source Pool", src_tasks), encoding="utf-8", newline="\n")
    _write_gitignore(source_ws)
    oracle_script = (oracle_dir / "run_oracle.py").as_posix()
    eval_cmd = f'python "{oracle_script}" --workspace . --pool source'
    _write_pyproject(source_ws, eval_cmd)
    init_ledger(source_ws, project_name="transfer_bench_source", stacks=["python"])
    commits = _git_init_single_commit(source_ws, "init transfer_engineering_12 source pool")

    runbook = {
        "suite": SUITE_NAME,
        "bench_root": str(root),
        "oracle_dir": str(oracle_dir),
        "source_ws": str(source_ws),
        "source_eval_cmd": eval_cmd,
        "source_crsi_home": str(root / "isolated_homes" / "source"),
        "source_controller_dir": str(root / "controller_state" / "source"),
        "conditions": {},
    }
    (root / RUNBOOK_FILENAME).write_text(json.dumps(runbook, indent=2) + "\n", encoding="utf-8")
    return {
        "bench_root": str(root),
        "oracle_dir": str(oracle_dir),
        "source_ws": str(source_ws),
        "source_tasks": [t.task_id for t in src_tasks],
        "git_commits": commits,
    }


def _condition_prompt(condition: str, eval_cmd: str) -> str:
    if condition == "A":
        orient = "You are running Condition A (NO prior memory). Do NOT rely on any prior project ledger."
    elif condition == "B":
        orient = (
            "You are running Condition B (Flat SIM + BM25). First orient with "
            '`crsi-status --query "atomic write path confinement timezone allowlist" --context-budget 800` '
            "and inspect matching prior SIM entries before editing."
        )
    else:
        orient = (
            f"You are running Condition {condition} (Structured Cognitive Rules). First orient with "
            '`crsi-status --query "atomic write path confinement timezone allowlist" --context-budget 800` '
            "and pay special attention to rule conditions AND explicit exceptions."
        )
    return (
        f"{orient}\n"
        "Solve all 6 tasks in `TASKS.md` (`heldout_modules/*.py`) using bounded CRSI cycles "
        f"(`crsi-run snapshot --target <file> --eval-cmd \"{eval_cmd}\"` -> focused edit -> `crsi-run evaluate ...`, "
        "max 3 cycles per task). Read failure tracebacks carefully and avoid blind rule over-application."
    )


def fork_conditions(
    bench_root: str | Path,
    *,
    conditions: tuple[str, ...] = ("A", "B"),
) -> dict[str, Any]:
    """Scaffold isolated Held-Out condition workspaces with byte-identical starter modules."""
    root = Path(bench_root).resolve()
    oracle_dir = root / "trusted_oracle"
    source_ws = root / "source_ws"
    if not (oracle_dir / "run_oracle.py").is_file():
        raise FileNotFoundError(f"Missing trusted_oracle/run_oracle.py under {root}; run init-source first.")
    if not source_ws.is_dir():
        raise FileNotFoundError(f"Missing source_ws/ under {root}; run init-source first.")
    if (source_ws / ".crsi_state.json").exists() or (source_ws / ".crsi_worktree_state.json").exists():
        raise RuntimeError("source_ws has a pending snapshot or worktree; resolve before forking conditions.")

    heldout_tasks = [t for t in TASKS if t.pool in ("positive_transfer", "exception")]
    oracle_script = (oracle_dir / "run_oracle.py").as_posix()
    eval_cmd = f'python "{oracle_script}" --workspace . --pool heldout'

    runbook_path = root / RUNBOOK_FILENAME
    runbook = json.loads(runbook_path.read_text(encoding="utf-8")) if runbook_path.is_file() else {"suite": SUITE_NAME}
    cond_meta: dict[str, Any] = runbook.setdefault("conditions", {})

    manifests: dict[str, str] = {}
    for cond in conditions:
        key = cond.strip().upper()
        if key not in CONDITION_DIRS:
            raise ValueError(f"Unsupported condition '{cond}'; expected one of {sorted(CONDITION_DIRS)}")
        ws_dir = root / CONDITION_DIRS[key]
        if ws_dir.exists():
            _rmtree_safe(ws_dir)
        ws_dir.mkdir(parents=True)

        home_key = f"cond_{key.lower()}"
        home_dir = root / "isolated_homes" / home_key
        ctrl_dir = root / "controller_state" / home_key
        if home_dir.exists():
            _rmtree_safe(home_dir)
        if ctrl_dir.exists():
            _rmtree_safe(ctrl_dir)
        home_dir.mkdir(parents=True, exist_ok=True)
        ctrl_dir.mkdir(parents=True, exist_ok=True)

        for t in heldout_tasks:
            dst = ws_dir / t.rel_path
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(t.starter_code, encoding="utf-8", newline="\n")

        (ws_dir / "TASKS.md").write_text(_render_tasks_md("Held-Out Pool", heldout_tasks), encoding="utf-8", newline="\n")
        _write_gitignore(ws_dir)
        _write_pyproject(ws_dir, eval_cmd)

        if key == "A":
            init_ledger(ws_dir, project_name=f"transfer_bench_{key}", stacks=["python"])
        else:
            # Copy ONLY canonical sim_ledger.json + SIM_LEDGER.md from source_ws (no caches/WAL/worktrees)
            src_ledger = source_ws / "sim_ledger.json"
            if src_ledger.is_file():
                shutil.copy2(src_ledger, ws_dir / "sim_ledger.json")
                if (source_ws / "SIM_LEDGER.md").is_file():
                    shutil.copy2(source_ws / "SIM_LEDGER.md", ws_dir / "SIM_LEDGER.md")
            else:
                init_ledger(ws_dir, project_name=f"transfer_bench_{key}", stacks=["python"])
            # Mirror source isolated global lessons into this condition's isolated home only
            src_lessons = root / "isolated_homes" / "source" / ".crsi" / "lessons.jsonl"
            if src_lessons.is_file():
                dst_lessons = home_dir / ".crsi" / "lessons.jsonl"
                dst_lessons.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_lessons, dst_lessons)
            if key in ("C", "D") and (source_ws / "crsi_rules.jsonl").is_file():
                shutil.copy2(source_ws / "crsi_rules.jsonl", ws_dir / "crsi_rules.jsonl")

        for junk in TRANSIENT_FILES:
            (ws_dir / junk).unlink(missing_ok=True)

        commits = _git_init_single_commit(ws_dir, f"init transfer_engineering_12 condition {key}")
        manifest = _code_manifest_sha256(ws_dir, "heldout_modules")
        manifests[key] = manifest
        prompt = _condition_prompt(key, eval_cmd)
        cond_meta[key] = {
            "workspace": str(ws_dir),
            "crsi_home": str(home_dir),
            "controller_dir": str(ctrl_dir),
            "eval_cmd": eval_cmd,
            "code_manifest_sha256": manifest,
            "git_commits": commits,
            "prompt": prompt,
            "prompt_sha256": _sha256_text(prompt),
        }

    if len(set(manifests.values())) > 1:
        raise RuntimeError(f"Starter code manifest mismatch across forked conditions: {manifests}")

    runbook["heldout_manifest_sha256"] = next(iter(manifests.values()), None)
    runbook_path.write_text(json.dumps(runbook, indent=2) + "\n", encoding="utf-8")
    return {
        "bench_root": str(root),
        "conditions": sorted(manifests.keys()),
        "code_manifest_sha256": runbook["heldout_manifest_sha256"],
    }


def verify_isolation(bench_root: str | Path) -> dict[str, Any]:
    """Audit all non-contamination controls across trusted_oracle, isolated_homes, and forked conditions."""
    root = Path(bench_root).resolve()
    oracle_dir = root / "trusted_oracle"
    host_home = Path.home().resolve()
    checks: list[dict[str, Any]] = []

    def _rec(name: str, passed: bool, detail: str) -> None:
        checks.append({"check": name, "passed": bool(passed), "detail": detail})

    _rec(
        "oracle_outside_workspaces",
        (oracle_dir / "run_oracle.py").is_file() and (oracle_dir / "tasks_spec.py").is_file(),
        str(oracle_dir),
    )

    present_conds: list[tuple[str, Path]] = []
    for key, dirname in CONDITION_DIRS.items():
        ws = root / dirname
        if ws.is_dir():
            present_conds.append((key, ws))

    _rec("conditions_present", len(present_conds) >= 2, f"found {[k for k, _ in present_conds]}")

    manifests: dict[str, str] = {}
    for key, ws in present_conds:
        # 1. Oracle not inside workspace
        try:
            oracle_dir.resolve().relative_to(ws.resolve())
            inside = True
        except ValueError:
            inside = False
        _rec(f"cond_{key}_oracle_external", not inside, f"oracle outside {ws.name}")

        # 2. No source pool files leaked into heldout workspace
        _rec(f"cond_{key}_no_source_modules", not (ws / "src_modules").exists(), "src_modules absent")

        # 3. Single-commit fresh git repo
        commits = _git_commit_count(ws)
        _rec(f"cond_{key}_single_commit_git", commits == 1, f"git commits={commits}")

        # 4. Isolated home distinct from host home
        home_dir = (root / "isolated_homes" / f"cond_{key.lower()}").resolve()
        _rec(f"cond_{key}_isolated_home", home_dir.is_dir() and home_dir != host_home, str(home_dir))

        manifests[key] = _code_manifest_sha256(ws, "heldout_modules")

        if key == "A":
            ledger = load_ledger(ws / "sim_ledger.json")
            entry_count = len(ledger.get("entries") or [])
            _rec("cond_A_zero_sim_entries", entry_count == 0, f"entries={entry_count}")
            home_lessons = home_dir / ".crsi" / "lessons.jsonl"
            _rec("cond_A_zero_global_lessons", not home_lessons.exists(), f"lessons exists={home_lessons.exists()}")
            sidecars = [f for f in (".crsi_index.sqlite-wal", ".crsi_index.sqlite-shm", ".crsi_index.sqlite-journal") if (ws / f).exists()]
            _rec("cond_A_no_sqlite_sidecars", not sidecars, f"sidecars={sidecars}")

    if manifests:
        same_manifest = len(set(manifests.values())) == 1
        _rec("byte_identical_starter_manifest", same_manifest, json.dumps(manifests, sort_keys=True))

    all_passed = all(c["passed"] for c in checks)
    return {
        "passed": all_passed,
        "passed_count": sum(1 for c in checks if c["passed"]),
        "total_count": len(checks),
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Prepare and verify isolated transfer_engineering_12 workspaces.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init-source", help="Initialize external oracle and Source Pool workspace")
    p_init.add_argument("--root", required=True, help="Directory outside the repo to hold benchmark artifacts")

    p_fork = sub.add_parser("fork-conditions", help="Fork Held-Out condition workspaces (A, B, C, D)")
    p_fork.add_argument("--root", required=True, help="Benchmark root directory")
    p_fork.add_argument("--conditions", nargs="+", default=["A", "B"], help="Conditions to fork (default: A B)")

    p_ver = sub.add_parser("verify-isolation", help="Verify zero contamination across all conditions")
    p_ver.add_argument("--root", required=True, help="Benchmark root directory")

    args = parser.parse_args(argv)
    if args.cmd == "init-source":
        print(json.dumps(init_source_workspace(args.root), indent=2))
        return 0
    if args.cmd == "fork-conditions":
        print(json.dumps(fork_conditions(args.root, conditions=tuple(args.conditions)), indent=2))
        return 0
    if args.cmd == "verify-isolation":
        res = verify_isolation(args.root)
        print(json.dumps(res, indent=2))
        return 0 if res["passed"] else 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
