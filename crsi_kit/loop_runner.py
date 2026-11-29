"""Proposer -> Evaluator -> Selector loop runner with snapshot/auto-revert safety."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import tempfile
from typing import Any, Callable

from crsi_kit.events import EVENTS_FILENAME, compute_snapshot_diffs, emit_event
from crsi_kit.sim_store import append_entry, check_duplicate_rejection, init_ledger, record_global_lesson

STATE_FILENAME = ".crsi_state.json"
BACKUP_DIRNAME = ".crsi_backups"
VALID_GATES = ("auto", "improve", "no-regress")
DEFAULT_TIMEOUT_SECONDS = 300
MANIFEST_SKIP_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "__pycache__",
    ".next",
    ".vercel",
    "dist",
    "build",
    BACKUP_DIRNAME,
    ".crsi_sync",
    ".crsi_local",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".turbo",
    ".cache",
    "coverage",
}
MANIFEST_SKIP_FILES = {STATE_FILENAME, EVENTS_FILENAME, "sim_ledger.json", "SIM_LEDGER.md"}


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


@dataclass
class EvalResult:
    """Normalized result parsed from an evaluator command."""

    score: float
    exit_code: int
    summary: str
    stdout: str
    stderr: str


def parse_eval_output(stdout: str, stderr: str, exit_code: int) -> EvalResult:
    """Extract numeric score and summary from evaluator stdout/stderr.

    Supports:
    1. A JSON object (or last JSON line) containing `"score": <float>`.
    2. A `CRSI_SCORE=<float>` marker anywhere in stdout.
    3. Fallback: `1.0` if `exit_code == 0` else `0.0`.
    """
    lines = [line.strip() for line in stdout.splitlines() if line.strip()]
    for line in reversed(lines):
        if line.startswith("{") and line.endswith("}"):
            try:
                payload = json.loads(line)
                if "score" in payload and isinstance(payload["score"], (int, float)):
                    passed = payload.get("passed")
                    total = payload.get("total")
                    default_summary = (
                        f"{passed}/{total} passed (score={payload['score']:.3f})"
                        if passed is not None and total is not None
                        else f"score={payload['score']:.3f}"
                    )
                    summary = str(payload.get("summary") or default_summary)
                    return EvalResult(float(payload["score"]), exit_code, summary, stdout, stderr)
            except json.JSONDecodeError:
                pass

    marker = re.search(r"CRSI_SCORE\s*=\s*([0-9]+(?:\.[0-9]+)?)", stdout)
    if marker:
        score = float(marker.group(1))
        return EvalResult(score, exit_code, f"CRSI_SCORE={score:.3f}", stdout, stderr)

    fallback = 1.0 if exit_code == 0 else 0.0
    summary = f"exit_code={exit_code} (score={fallback:.3f})"
    return EvalResult(fallback, exit_code, summary, stdout, stderr)


def _coerce_text(value: str | bytes | None) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value


def _create_win_job() -> Any:
    """Create a Win32 Job Object so timeouts terminate shell=True child trees cleanly."""
    if os.name != "nt":
        return None
    try:
        import ctypes

        k32 = ctypes.windll.kernel32
        k32.CreateJobObjectW.restype = ctypes.c_void_p
        return k32.CreateJobObjectW(None, None)
    except Exception:  # noqa: BLE001
        return None


def _assign_win_job(job: Any, proc: subprocess.Popen[Any]) -> bool:
    if not job or os.name != "nt":
        return False
    try:
        import ctypes

        k32 = ctypes.windll.kernel32
        k32.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        return bool(k32.AssignProcessToJobObject(job, int(proc._handle)))  # noqa: SLF001
    except Exception:  # noqa: BLE001
        return False


def _close_win_job(job: Any) -> None:
    if not job or os.name != "nt":
        return
    try:
        import ctypes

        k32 = ctypes.windll.kernel32
        k32.CloseHandle.argtypes = [ctypes.c_void_p]
        k32.CloseHandle(job)
    except Exception:  # noqa: BLE001
        pass


def _terminate_process_tree(proc: subprocess.Popen[Any], win_job: Any = None, job_assigned: bool = False) -> None:
    """Terminate a timed-out evaluator and its entire child process tree cleanly."""
    if os.name == "nt":
        if win_job and job_assigned:
            try:
                import ctypes

                k32 = ctypes.windll.kernel32
                k32.TerminateJobObject.argtypes = [ctypes.c_void_p, ctypes.c_uint]
                k32.TerminateJobObject(win_job, 124)
            except Exception:  # noqa: BLE001
                pass
        try:
            proc.kill()
        except OSError:
            pass
    else:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except OSError:
            try:
                proc.kill()
            except OSError:
                pass


def run_evaluator(
    eval_cmd: str,
    cwd: str | Path,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> EvalResult:
    """Execute the evaluator command in cwd with CI=true and process-tree timeout protection."""
    env = os.environ.copy()
    env.setdefault("CI", "true")
    env.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    popen_kwargs: dict[str, Any] = {}
    if os.name != "nt":
        popen_kwargs["start_new_session"] = True

    win_job = _create_win_job()
    try:
        with tempfile.TemporaryFile(mode="w+b") as out_f, tempfile.TemporaryFile(mode="w+b") as err_f:
            proc = subprocess.Popen(
                eval_cmd,
                cwd=str(cwd),
                shell=True,
                stdout=out_f,
                stderr=err_f,
                env=env,
                **popen_kwargs,
            )
            job_assigned = _assign_win_job(win_job, proc)
            timed_out = False
            try:
                proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                timed_out = True
                _terminate_process_tree(proc, win_job=win_job, job_assigned=job_assigned)
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    pass

            out_f.seek(0)
            err_f.seek(0)
            stdout = out_f.read().decode("utf-8", errors="replace")
            stderr = err_f.read().decode("utf-8", errors="replace")
    finally:
        _close_win_job(win_job)

    if timed_out:
        return EvalResult(
            score=0.0,
            exit_code=124,
            summary=f"Evaluator timed out after {timeout}s",
            stdout=stdout,
            stderr=stderr,
        )
    return parse_eval_output(stdout, stderr, proc.returncode)


def _resolve_targets(project_root: Path, targets: list[str | Path]) -> list[Path]:
    resolved: list[Path] = []
    for raw in targets:
        path = Path(raw)
        if not path.is_absolute():
            path = (project_root / path).resolve()
        if not path.exists():
            raise FileNotFoundError(f"Target file does not exist: {path}")
        resolved.append(path)
    return resolved


def _backup_targets(project_root: Path, targets: list[Path]) -> dict[str, str]:
    backup_root = project_root / BACKUP_DIRNAME
    if backup_root.exists():
        shutil.rmtree(backup_root)
    backup_root.mkdir(parents=True, exist_ok=True)

    mapping: dict[str, str] = {}
    for idx, target in enumerate(targets):
        rel = _relative_display(project_root, target)
        backup_file = backup_root / f"{idx}_{target.name}"
        shutil.copy2(target, backup_file)
        mapping[rel] = str(backup_file)
    return mapping


def _restore_targets(project_root: Path, backup_map: dict[str, str]) -> list[str]:
    restored: list[str] = []
    for rel_path, backup_file in backup_map.items():
        dest = (project_root / rel_path).resolve()
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(backup_file, dest)
        restored.append(rel_path)
    return restored


def _cleanup_snapshot(project_root: Path) -> None:
    state_file = project_root / STATE_FILENAME
    backup_root = project_root / BACKUP_DIRNAME
    if state_file.exists():
        state_file.unlink()
    if backup_root.exists():
        shutil.rmtree(backup_root)


def _relative_display(project_root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(project_root.resolve()).as_posix()
    except ValueError:
        return str(path)


def _capture_manifest(project_root: Path) -> dict[str, list[int]]:
    """Capture a lightweight (size, mtime_ns) manifest of workspace files."""
    manifest: dict[str, list[int]] = {}
    root = project_root.resolve()
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [
            d for d in dirnames
            if d not in MANIFEST_SKIP_DIRS and not d.endswith(".egg-info")
        ]
        base = Path(dirpath)
        for fname in filenames:
            if base == root and fname in MANIFEST_SKIP_FILES:
                continue
            fpath = base / fname
            try:
                st = fpath.stat()
            except OSError:
                continue
            rel = fpath.relative_to(root).as_posix()
            manifest[rel] = [int(st.st_size), int(st.st_mtime_ns)]
    return manifest


def _diff_manifest(
    before: dict[str, list[int]],
    after: dict[str, list[int]],
    ignored_rels: set[str],
) -> dict[str, list[str]]:
    """Return non-target files modified, created, or deleted since snapshot."""
    before_keys = set(before.keys()) - ignored_rels
    after_keys = set(after.keys()) - ignored_rels
    created = sorted(after_keys - before_keys)
    deleted = sorted(before_keys - after_keys)
    modified = sorted(
        key for key in (before_keys & after_keys)
        if before[key] != after[key]
    )
    return {"modified": modified, "created": created, "deleted": deleted}


def _resolve_gate(
    gate: str,
    allow_tie: bool,
    baseline_score: float,
    baseline_exit_code: int,
) -> str:
    if gate not in VALID_GATES:
        raise ValueError(f"Invalid gate '{gate}'. Must be one of: {', '.join(VALID_GATES)}")
    if allow_tie:
        return "no-regress"
    if gate == "auto":
        return "no-regress" if (baseline_score >= 1.0 and baseline_exit_code == 0) else "improve"
    return gate


def get_snapshot_status(project_dir: str | Path) -> dict[str, Any]:
    """Return the active snapshot summary, or {'active': False} when none is pending."""
    root = Path(project_dir).resolve()
    state_file = root / STATE_FILENAME
    if not state_file.exists():
        return {"active": False, "state_file": str(state_file)}
    state = json.loads(state_file.read_text(encoding="utf-8"))
    backups = state.get("backups") or {}
    return {
        "active": True,
        "state_file": str(state_file),
        "created_at": state.get("created_at"),
        "targets": list(backups.keys()),
        "eval_cmd": state.get("eval_cmd"),
        "baseline_score": state.get("baseline_score"),
        "baseline_exit_code": state.get("baseline_exit_code"),
        "baseline_summary": state.get("baseline_summary"),
        "timeout": state.get("timeout", DEFAULT_TIMEOUT_SECONDS),
    }


def abort_snapshot(project_dir: str | Path) -> dict[str, Any]:
    """Restore backed-up target files and clear the active snapshot."""
    root = Path(project_dir).resolve()
    state_file = root / STATE_FILENAME
    if not state_file.exists():
        return {"aborted": False, "restored": [], "message": "No active snapshot to abort."}
    state = json.loads(state_file.read_text(encoding="utf-8"))
    restored = _restore_targets(root, state.get("backups") or {})
    _cleanup_snapshot(root)
    emit_event(
        root,
        "decision",
        "aborted",
        f"Aborted pending snapshot and restored {len(restored)} file(s)",
        status="aborted",
        data={"restored": restored},
    )
    return {"aborted": True, "restored": restored}


def snapshot_baseline(
    project_dir: str | Path,
    targets: list[str | Path],
    eval_cmd: str,
    replace: bool = False,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
    problem_id: str | None = None,
    rationale: str | None = None,
    ledger_name: str = "sim_ledger.json",
) -> dict[str, Any]:
    """Snapshot target harness files and capture baseline evaluation score."""
    root = Path(project_dir).resolve()
    state_file = root / STATE_FILENAME
    if state_file.exists() and not replace:
        existing = json.loads(state_file.read_text(encoding="utf-8"))
        existing_targets = ", ".join((existing.get("backups") or {}).keys()) or "<unknown>"
        raise RuntimeError(
            f"Active snapshot already exists for [{existing_targets}]. "
            "Run 'crsi-run status', 'crsi-run evaluate', or 'crsi-run abort' first "
            "(or pass --replace to overwrite)."
        )

    init_ledger(root)
    resolved_targets = _resolve_targets(root, targets)
    target_display = ", ".join(_relative_display(root, t) for t in resolved_targets)

    if problem_id and rationale:
        dupes = check_duplicate_rejection(root / ledger_name, problem_id, rationale, target_display)
        if dupes:
            ids = ", ".join(d["id"] for d in dupes)
            emit_event(
                root,
                "pre_check",
                "duplicate_blocked",
                f"Blocked repeat of rejected attempt(s) [{ids}] for {problem_id}",
                status="rejected",
                data={"problem_id": problem_id, "matched_ids": [d["id"] for d in dupes], "target": target_display},
            )
            raise RuntimeError(
                f"Blocked by SIM pre-check: rationale overlaps prior Rejected attempt(s) [{ids}] "
                f"for '{problem_id}'. Revise your approach before snapshotting."
            )
        emit_event(
            root,
            "pre_check",
            "pre_check_passed",
            f"No duplicate rejection found for {problem_id}",
            status="ok",
            data={"problem_id": problem_id, "target": target_display},
        )

    baseline = run_evaluator(eval_cmd, root, timeout=timeout)
    backup_map = _backup_targets(root, resolved_targets)
    manifest = _capture_manifest(root)

    state = {
        "created_at": _now_iso(),
        "eval_cmd": eval_cmd,
        "timeout": timeout,
        "baseline_score": baseline.score,
        "baseline_summary": baseline.summary,
        "baseline_exit_code": baseline.exit_code,
        "backups": backup_map,
        "manifest": manifest,
    }
    state_file.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    emit_event(
        root,
        "snapshot",
        "snapshot_created",
        f"Backed up {len(backup_map)} target(s); baseline={baseline.score:.3f}",
        status="ok",
        data={
            "targets": list(backup_map.keys()),
            "eval_cmd": eval_cmd,
            "baseline_score": baseline.score,
            "baseline_exit_code": baseline.exit_code,
            "baseline_summary": baseline.summary,
        },
    )
    return state


def evaluate_and_select(
    project_dir: str | Path,
    problem_id: str,
    model: str,
    rationale: str,
    predicted_outcome: str,
    context: str = "CRSI cycle",
    allow_tie: bool = False,
    force_duplicate: bool = False,
    ledger_name: str = "sim_ledger.json",
    stack_tags: list[str] | None = None,
    gate: str = "auto",
    timeout: int | None = None,
    global_log: bool = True,
    auto_export: bool = False,
    home_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Evaluate candidate edits against saved snapshot, accept or revert, and log to SIM."""
    root = Path(project_dir).resolve()
    state_file = root / STATE_FILENAME
    if not state_file.exists():
        raise FileNotFoundError(
            f"No active snapshot found ({state_file}). Run 'snapshot' before 'evaluate'."
        )

    state = json.loads(state_file.read_text(encoding="utf-8"))
    ledger_path = root / ledger_name
    backup_map: dict[str, str] = state["backups"]
    target_display = ", ".join(backup_map.keys())

    if not force_duplicate:
        dupes = check_duplicate_rejection(ledger_path, problem_id, rationale, target_display)
        if dupes:
            _restore_targets(root, backup_map)
            _cleanup_snapshot(root)
            ids = ", ".join(d["id"] for d in dupes)
            emit_event(
                root,
                "pre_check",
                "duplicate_blocked",
                f"Blocked repeat of rejected attempt(s) [{ids}] for {problem_id}; reverted edits",
                status="rejected",
                data={"problem_id": problem_id, "matched_ids": [d["id"] for d in dupes], "target": target_display},
            )
            raise RuntimeError(
                f"Blocked by SIM guard: rationale overlaps prior Rejected attempt(s) [{ids}] "
                f"for '{problem_id}'. Reverted edits. Pass force_duplicate=True if model/context changed."
            )

    diffs = compute_snapshot_diffs(root, backup_map)
    unexpected_changes: dict[str, list[str]] = {"modified": [], "created": [], "deleted": []}
    if isinstance(state.get("manifest"), dict):
        after_manifest = _capture_manifest(root)
        unexpected_changes = _diff_manifest(
            state["manifest"],
            after_manifest,
            ignored_rels=set(backup_map.keys()),
        )

    changed_count = sum(1 for d in diffs if d["changed"])
    emit_event(
        root,
        "edit_diff",
        "diff_captured",
        f"Captured diff across {changed_count}/{len(diffs)} target file(s)",
        status="ok",
        data={"diffs": diffs, "unexpected_changes": unexpected_changes},
    )

    effective_timeout = timeout if timeout is not None else int(state.get("timeout", DEFAULT_TIMEOUT_SECONDS))
    emit_event(
        root,
        "evaluate",
        "eval_started",
        f"Running evaluator: {state['eval_cmd']}",
        status="running",
        data={"eval_cmd": state["eval_cmd"], "problem_id": problem_id},
    )
    candidate = run_evaluator(state["eval_cmd"], root, timeout=effective_timeout)
    baseline_score = float(state["baseline_score"])
    baseline_exit_code = int(state.get("baseline_exit_code", 0))
    effective_gate = _resolve_gate(gate, allow_tie, baseline_score, baseline_exit_code)

    improved = (
        candidate.score >= baseline_score
        if effective_gate == "no-regress"
        else candidate.score > baseline_score
    )
    passed_gate = improved and candidate.exit_code == 0
    verdict = "Accepted" if passed_gate else "Rejected"

    emit_event(
        root,
        "evaluate",
        "eval_finished",
        f"{candidate.summary} (gate={effective_gate}, exit={candidate.exit_code})",
        status="ok" if passed_gate else "error",
        data={
            "problem_id": problem_id,
            "baseline_score": baseline_score,
            "candidate_score": candidate.score,
            "exit_code": candidate.exit_code,
            "gate": effective_gate,
            "summary": candidate.summary,
            "stdout_preview": candidate.stdout[-800:],
            "stderr_preview": candidate.stderr[-800:],
        },
    )

    reverted = False
    if verdict == "Rejected":
        _restore_targets(root, backup_map)
        reverted = True
    _cleanup_snapshot(root)

    notes_parts = [
        f"Auto-reverted to snapshot (gate={effective_gate})."
        if reverted
        else f"Kept candidate edit (gate={effective_gate})."
    ]
    unexpected_flat = (
        unexpected_changes["modified"]
        + unexpected_changes["created"]
        + unexpected_changes["deleted"]
    )
    if unexpected_flat:
        notes_parts.append(
            f"Warning: non-target files changed ({', '.join(unexpected_flat[:5])}) and were not in --target backup."
        )

    entry = append_entry(
        ledger_path,
        {
            "problem_id": problem_id,
            "stack_tags": stack_tags or [],
            "model": model,
            "context": context,
            "target": target_display,
            "rationale": rationale,
            "predicted_outcome": predicted_outcome,
            "observed_outcome": candidate.summary,
            "baseline_score": baseline_score,
            "candidate_score": candidate.score,
            "verdict": verdict,
            "notes": " ".join(notes_parts),
        },
    )
    emit_event(
        root,
        "decision",
        verdict.lower(),
        f"{entry['id']} {verdict} ({baseline_score:.3f} -> {candidate.score:.3f}) for {problem_id}",
        status="accepted" if verdict == "Accepted" else "rejected",
        data={
            "id": entry["id"],
            "problem_id": problem_id,
            "verdict": verdict,
            "reverted": reverted,
            "gate": effective_gate,
            "baseline_score": baseline_score,
            "candidate_score": candidate.score,
            "score_delta": entry["score_delta"],
            "target": target_display,
            "rationale": rationale,
        },
    )
    recorded = record_global_lesson(entry, home_dir=home_dir) if global_log else None
    result: dict[str, Any] = {
        "verdict": verdict,
        "gate": effective_gate,
        "reverted": reverted,
        "baseline_score": baseline_score,
        "candidate_score": candidate.score,
        "score_delta": entry["score_delta"],
        "unexpected_changes": unexpected_changes,
        "global_lesson_recorded": recorded is not None,
        "sim_entry": entry,
    }
    if auto_export:
        from crsi_kit.workspace_sync import export_sync_bundle

        result["sync_export"] = export_sync_bundle(ledger_path)
    return result


def run_cycle(
    project_dir: str | Path,
    targets: list[str | Path],
    eval_cmd: str,
    edit_fn: Callable[[], None],
    problem_id: str,
    model: str,
    rationale: str,
    predicted_outcome: str,
    context: str = "CRSI automated cycle",
    allow_tie: bool = False,
    force_duplicate: bool = False,
    stack_tags: list[str] | None = None,
    gate: str = "auto",
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
    replace: bool = False,
    global_log: bool = True,
    auto_export: bool = False,
    home_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Execute a complete atomic CRSI cycle in Python."""
    snapshot_baseline(
        project_dir,
        targets,
        eval_cmd,
        replace=replace,
        timeout=timeout,
    )
    try:
        edit_fn()
    except Exception:
        root = Path(project_dir).resolve()
        state_file = root / STATE_FILENAME
        if state_file.exists():
            state = json.loads(state_file.read_text(encoding="utf-8"))
            _restore_targets(root, state["backups"])
            _cleanup_snapshot(root)
        raise
    return evaluate_and_select(
        project_dir=project_dir,
        problem_id=problem_id,
        model=model,
        rationale=rationale,
        predicted_outcome=predicted_outcome,
        context=context,
        allow_tie=allow_tie,
        force_duplicate=force_duplicate,
        stack_tags=stack_tags,
        gate=gate,
        timeout=timeout,
        global_log=global_log,
        auto_export=auto_export,
        home_dir=home_dir,
    )


def _build_cli() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run CRSI Proposer->Evaluator->Selector cycles.")
    parser.add_argument("--project-dir", default=".", help="Project root containing sim_ledger.json")
    sub = parser.add_subparsers(dest="command", required=True)

    p_snap = sub.add_parser("snapshot", help="Backup targets and record baseline eval score")
    p_snap.add_argument("--target", nargs="+", required=True, help="Target harness file(s)")
    p_snap.add_argument("--eval-cmd", required=True, help="Evaluator command")
    p_snap.add_argument("--replace", action="store_true", help="Overwrite an existing active snapshot")
    p_snap.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SECONDS, help="Evaluator timeout in seconds")
    p_snap.add_argument("--problem-id", default=None, help="Optional problem_id for pre-edit SIM duplicate check")
    p_snap.add_argument("--rationale", default=None, help="Optional rationale for pre-edit SIM duplicate check")

    p_eval = sub.add_parser("evaluate", help="Evaluate edited targets, accept/revert, and log to SIM")
    p_eval.add_argument("--problem-id", required=True)
    p_eval.add_argument("--model", required=True)
    p_eval.add_argument("--rationale", required=True)
    p_eval.add_argument("--predicted", required=True)
    p_eval.add_argument("--context", default="CRSI cycle")
    p_eval.add_argument(
        "--gate",
        choices=VALID_GATES,
        default="auto",
        help="Acceptance rule: auto (no-regress at 1.0, improve otherwise), improve (>), or no-regress (>=)",
    )
    p_eval.add_argument("--allow-tie", action="store_true", help="Alias for --gate no-regress")
    p_eval.add_argument("--force-duplicate", action="store_true")
    p_eval.add_argument("--stack-tags", nargs="*", default=None, help="Stack tags (e.g., typescript supabase)")
    p_eval.add_argument("--timeout", type=int, default=None, help="Override snapshot evaluator timeout in seconds")
    p_eval.add_argument("--no-global-log", action="store_true", help="Skip appending sanitized lesson to ~/.crsi/lessons.jsonl")
    p_eval.add_argument("--auto-export", action="store_true", help="Refresh .crsi_sync/ export bundle after logging")

    sub.add_parser("status", help="Show active snapshot status")
    sub.add_parser("abort", help="Restore active snapshot backups and clear pending state")

    p_base = sub.add_parser("baseline", help="Run evaluator only and log a Baseline entry")
    p_base.add_argument("--target", required=True, help="Target file label")
    p_base.add_argument("--eval-cmd", required=True)
    p_base.add_argument("--problem-id", default="BASELINE")
    p_base.add_argument("--model", required=True)
    p_base.add_argument("--context", default="Initial baseline")
    p_base.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SECONDS, help="Evaluator timeout in seconds")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_cli().parse_args(argv)
    root = Path(args.project_dir).resolve()

    if args.command == "snapshot":
        state = snapshot_baseline(
            root,
            args.target,
            args.eval_cmd,
            replace=args.replace,
            timeout=args.timeout,
            problem_id=args.problem_id,
            rationale=args.rationale,
        )
        # Omit large manifest map from stdout for readability
        printable = {k: v for k, v in state.items() if k != "manifest"}
        printable["tracked_files"] = len(state.get("manifest") or {})
        print(json.dumps(printable, indent=2))
        return 0

    if args.command == "evaluate":
        result = evaluate_and_select(
            project_dir=root,
            problem_id=args.problem_id,
            model=args.model,
            rationale=args.rationale,
            predicted_outcome=args.predicted,
            context=args.context,
            allow_tie=args.allow_tie,
            force_duplicate=args.force_duplicate,
            stack_tags=args.stack_tags,
            gate=args.gate,
            timeout=args.timeout,
            global_log=not args.no_global_log,
            auto_export=args.auto_export,
        )
        print(json.dumps(result, indent=2))
        return 0

    if args.command == "status":
        print(json.dumps(get_snapshot_status(root), indent=2))
        return 0

    if args.command == "abort":
        print(json.dumps(abort_snapshot(root), indent=2))
        return 0

    if args.command == "baseline":
        init_ledger(root)
        res = run_evaluator(args.eval_cmd, root, timeout=args.timeout)
        entry = append_entry(
            root / "sim_ledger.json",
            {
                "problem_id": args.problem_id,
                "model": args.model,
                "context": args.context,
                "target": args.target,
                "rationale": "Record initial benchmark baseline before edits",
                "predicted_outcome": "Establish reproducible starting score",
                "observed_outcome": res.summary,
                "baseline_score": res.score,
                "candidate_score": res.score,
                "verdict": "Baseline",
            },
        )
        print(json.dumps(entry, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
