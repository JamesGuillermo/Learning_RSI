"""One-command handoff briefing for new chat windows, switched models, and new PCs.

`crsi-status` prints everything a fresh AI session needs before touching code:
canonical ledger + recent history, open Rejected approaches, pending snapshot,
detected stacks + eval command, cloud profile source, machine notes, and an
offline CLI probe. It never makes network calls and never prints cloud IDs.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any, Callable

from crsi_kit.events import emit_event
from crsi_kit.loop_runner import get_snapshot_status
from crsi_kit.sim_store import query_global_lessons
from crsi_kit.stack_detector import detect_stacks, recommend_eval_command

LEDGER_FILENAME = "sim_ledger.json"
LEGACY_LEDGER_PATHS = (Path(".crsi_local") / "sim_ledger.json",)
ENVIRONMENT_NOTES_REL = Path(".crsi") / "environment.md"
LOCAL_ENVIRONMENT_NOTES_REL = Path(".crsi_local") / "environment.md"
MAX_NOTE_LINES = 40

# Tools whose `--version` is fast and offline.
VERSION_PROBE_TOOLS = ("python", "node", "npm", "git", "tsc", "pytest", "gh")
# Tools that are only located on PATH, never executed: plugin wrappers may download
# binaries on first run, and heavy Node CLIs (clasp/firebase/supabase) are slow or hit network.
LOCATE_ONLY_TOOLS = ("clasp", "gdrive", "gsheets", "gdocs", "firebase", "supabase")
DEFAULT_TOOLS = VERSION_PROBE_TOOLS + LOCATE_ONLY_TOOLS
PROBE_TIMEOUT_SECONDS = 3


# --------------------------------------------------------------------------- probes


def _default_version_runner(path: str) -> str:
    proc = subprocess.run(
        [path, "--version"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=PROBE_TIMEOUT_SECONDS,
    )
    text = (proc.stdout or proc.stderr or "").strip()
    return text.splitlines()[0].strip() if text else ""


def probe_tools(
    tools: tuple[str, ...] | list[str] = DEFAULT_TOOLS,
    which_fn: Callable[[str], str | None] = shutil.which,
    version_runner: Callable[[str], str] = _default_version_runner,
) -> dict[str, dict[str, Any]]:
    """Locate CLIs on PATH and read versions for safe tools only (offline, no auth checks)."""

    def _probe(name: str) -> tuple[str, dict[str, Any]]:
        path = which_fn(name)
        if not path:
            return name, {"installed": False, "path": None, "version": None, "probed": False}
        if name not in VERSION_PROBE_TOOLS:
            return name, {"installed": True, "path": path, "version": None, "probed": False}
        try:
            version = version_runner(path) or None
        except (OSError, subprocess.SubprocessError):
            version = None
        return name, {"installed": True, "path": path, "version": version, "probed": True}

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = dict(pool.map(_probe, list(tools)))
    return {name: results[name] for name in tools}


# --------------------------------------------------------------------------- helpers


def _find_git_root(start: Path) -> Path | None:
    for candidate in (start, *start.parents):
        if (candidate / ".git").exists():
            return candidate
    return None


def _read_environment_notes(home: Path, project_root: Path | None = None) -> dict[str, Any]:
    path = home / ENVIRONMENT_NOTES_REL
    restricted = False
    try:
        if path.exists():
            lines = path.read_text(encoding="utf-8").splitlines()
            return {
                "path": str(path),
                "source": "home",
                "available": True,
                "lines": lines[:MAX_NOTE_LINES],
                "truncated": len(lines) > MAX_NOTE_LINES,
            }
    except PermissionError:
        restricted = True

    if project_root is not None:
        local_path = project_root / LOCAL_ENVIRONMENT_NOTES_REL
        try:
            if local_path.exists():
                lines = local_path.read_text(encoding="utf-8").splitlines()
                return {
                    "path": str(local_path),
                    "source": "local",
                    "available": True,
                    "restricted_home": restricted,
                    "lines": lines[:MAX_NOTE_LINES],
                    "truncated": len(lines) > MAX_NOTE_LINES,
                }
        except OSError:
            pass

    result: dict[str, Any] = {"path": str(path), "source": "none", "available": False, "lines": []}
    if restricted:
        result["restricted"] = True
    return result


def _cloud_summary(root: Path, home: Path | None) -> dict[str, Any]:
    """Describe which cloud config would be used, without exposing IDs."""
    from crsi_kit.workspace_sync import describe_cloud_source

    try:
        source = describe_cloud_source(root, home_dir=home)
    except (OSError, ValueError) as exc:
        return {"source": "error", "detail": str(exc)}
    config = source.pop("config", {}) or {}
    source["configured_fields"] = sorted(
        key for key in ("drive_folder_id", "sim_master_ledger_id", "sim_playbook_id") if config.get(key)
    )
    return source


def _summarize_entry(entry: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": entry.get("id"),
        "problem_id": entry.get("problem_id"),
        "verdict": entry.get("verdict"),
        "baseline_score": entry.get("baseline_score"),
        "candidate_score": entry.get("candidate_score"),
        "model": entry.get("model"),
        "target": entry.get("target"),
        "rationale": entry.get("rationale"),
    }


def _ledger_summary(ledger_path: Path, recent: int) -> dict[str, Any]:
    if not ledger_path.exists():
        return {"path": str(ledger_path), "exists": False}
    try:
        data = json.loads(ledger_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {"path": str(ledger_path), "exists": True, "error": str(exc)}

    entries: list[dict[str, Any]] = data.get("entries") or []
    counts = {verdict: sum(1 for e in entries if e.get("verdict") == verdict) for verdict in ("Accepted", "Rejected", "Baseline")}

    rejected_by_problem: dict[str, dict[str, Any]] = {}
    for idx, entry in enumerate(entries):
        if entry.get("verdict") != "Rejected":
            continue
        pid = str(entry.get("problem_id", ""))
        later_accepted = any(
            later.get("problem_id") == pid and later.get("verdict") == "Accepted" for later in entries[idx + 1:]
        )
        group = rejected_by_problem.setdefault(pid, {"resolved_later": False, "attempts": []})
        group["attempts"].append({"id": entry.get("id"), "rationale": entry.get("rationale"), "observed": entry.get("observed_outcome")})
        group["resolved_later"] = group["resolved_later"] or later_accepted

    return {
        "path": str(ledger_path),
        "exists": True,
        "project": data.get("project"),
        "stacks": data.get("stacks") or [],
        "updated_at": data.get("updated_at"),
        "total": len(entries),
        "counts": counts,
        "recent": [_summarize_entry(e) for e in entries[-recent:]] if recent > 0 else [],
        "rejected_by_problem": rejected_by_problem,
    }


# --------------------------------------------------------------------------- build


def build_status(
    project_dir: str | Path = ".",
    home_dir: str | Path | None = None,
    probe: bool = True,
    recent: int = 5,
    ledger_name: str = LEDGER_FILENAME,
    which_fn: Callable[[str], str | None] = shutil.which,
    version_runner: Callable[[str], str] = _default_version_runner,
) -> dict[str, Any]:
    """Collect a handoff briefing for project_dir."""
    root = Path(project_dir).resolve()
    home = Path(home_dir).resolve() if home_dir else Path.home()

    warnings: list[str] = []
    next_actions: list[str] = []

    git_root = _find_git_root(root)
    git_info = {"root": str(git_root) if git_root else None, "is_project_root": git_root == root}
    if git_root is None:
        warnings.append("Project is not inside a Git repository (crsi-run backups are the only undo safety net).")
    elif git_root != root:
        if git_root == home:
            warnings.append("Git root is your HOME folder. Run `git init` inside this project to isolate it.")
        else:
            warnings.append(f"Project is nested inside a parent Git repo at {git_root}.")

    ledger = _ledger_summary(root / ledger_name, recent)
    if not ledger.get("exists"):
        next_actions.append("Run `crsi-init .` to create sim_ledger.json and starter eval.")
    for legacy in LEGACY_LEDGER_PATHS:
        if (root / legacy).exists():
            warnings.append(f"Legacy duplicate ledger found at {legacy.as_posix()}; canonical ledger is {ledger_name}.")

    snapshot = get_snapshot_status(root)
    if snapshot.get("active"):
        warnings.append(
            "PENDING SNAPSHOT for [" + ", ".join(snapshot.get("targets") or []) + "] — do NOT start a new snapshot."
        )
        next_actions.insert(0, "Finish the pending cycle: `crsi-run evaluate ...` to keep/revert, or `crsi-run abort` to restore.")

    stacks = detect_stacks(root)
    eval_cmd = recommend_eval_command(root, stacks)
    eval_file_missing = eval_cmd.startswith("python eval_suite/eval.py") and not (root / "eval_suite" / "eval.py").exists()
    if eval_file_missing:
        next_actions.append("Recommended eval script eval_suite/eval.py is missing; run `crsi-init .` or pass your own --eval-cmd.")

    open_rejections = [pid for pid, group in (ledger.get("rejected_by_problem") or {}).items() if not group["resolved_later"]]
    if open_rejections:
        next_actions.append("Unresolved Rejected problems (check before proposing): " + ", ".join(open_rejections))

    if not next_actions:
        next_actions.append("Pick one problem_id, state Target/Rationale/Predicted_Outcome, then `crsi-run snapshot`.")

    return {
        "project_root": str(root),
        "git": git_info,
        "ledger": ledger,
        "snapshot": snapshot,
        "stacks": stacks,
        "recommended_eval_cmd": eval_cmd,
        "eval_file_missing": eval_file_missing,
        "cloud": _cloud_summary(root, Path(home_dir).resolve() if home_dir else None),
        "environment_notes": _read_environment_notes(home, project_root=root),
        "cross_project_lessons": query_global_lessons(stacks=stacks, limit=5, home_dir=home),
        "tools": probe_tools(which_fn=which_fn, version_runner=version_runner) if probe else {},
        "warnings": warnings,
        "next_actions": next_actions,
    }


# --------------------------------------------------------------------------- render


def _fmt_score(base: Any, cand: Any) -> str:
    if isinstance(base, (int, float)) and isinstance(cand, (int, float)):
        return f"{base:.3f}->{cand:.3f}"
    return "-"


def _truncate(text: Any, limit: int = 90) -> str:
    value = " ".join(str(text or "").split())
    return value if len(value) <= limit else value[: limit - 1] + "…"


def render_markdown(status: dict[str, Any]) -> str:
    """Render a compact Markdown handoff briefing."""
    lines = ["# CRSI Handoff Briefing", "", f"- **Project:** `{status['project_root']}`"]
    git = status["git"]
    lines.append(f"- **Git root:** `{git['root'] or 'none'}`" + (" (project root ✅)" if git["is_project_root"] else ""))
    lines.append(f"- **Stacks:** `{', '.join(status['stacks']) or 'general'}`")
    lines.append(f"- **Eval command:** `{status['recommended_eval_cmd']}`" + (" ⚠️ missing" if status["eval_file_missing"] else ""))

    ledger = status["ledger"]
    if ledger.get("exists") and "error" not in ledger:
        c = ledger["counts"]
        lines.append(
            f"- **Ledger:** `{Path(ledger['path']).name}` — {ledger['total']} entries "
            f"({c['Accepted']} Accepted, {c['Rejected']} Rejected, {c['Baseline']} Baseline)"
        )
    else:
        lines.append(f"- **Ledger:** {'invalid: ' + ledger['error'] if 'error' in ledger else 'not initialized'}")

    snap = status["snapshot"]
    if snap.get("active"):
        lines.append(
            f"- **Snapshot:** ⚠️ ACTIVE since `{snap.get('created_at')}` on `{', '.join(snap.get('targets') or [])}` "
            f"(baseline {snap.get('baseline_score')})"
        )
    else:
        lines.append("- **Snapshot:** none pending")

    cloud = status["cloud"]
    cloud_label = cloud.get("source", "none")
    if cloud.get("profile"):
        cloud_label += f" (profile `{cloud['profile']}`)"
    if cloud.get("restricted"):
        cloud_label += " — ~/.crsi not readable here"
    fields = cloud.get("configured_fields") or []
    lines.append(f"- **Cloud config:** {cloud_label}" + (f"; set: {', '.join(fields)}" if fields else ""))

    if status["warnings"]:
        lines.extend(["", "## ⚠️ Warnings", ""])
        lines.extend(f"- {w}" for w in status["warnings"])

    lines.extend(["", "## Next Actions", ""])
    lines.extend(f"{i}. {a}" for i, a in enumerate(status["next_actions"], start=1))

    recent = ledger.get("recent") or []
    if recent:
        lines.extend(["", "## Recent Ledger Entries", "", "| ID | Problem | Verdict | Score | Rationale |", "| :--- | :--- | :--- | :--- | :--- |"])
        for e in recent:
            lines.append(
                f"| {e['id']} | `{e['problem_id']}` | {e['verdict']} | {_fmt_score(e['baseline_score'], e['candidate_score'])} | "
                f"{_truncate(e['rationale']).replace('|', '/')} |"
            )

    rejected = ledger.get("rejected_by_problem") or {}
    if rejected:
        lines.extend(["", "## Rejected Approaches (do not repeat blindly)", ""])
        for pid, group in rejected.items():
            tag = "resolved later" if group["resolved_later"] else "OPEN"
            for attempt in group["attempts"]:
                lines.append(f"- `{pid}` [{tag}] {attempt['id']}: {_truncate(attempt['rationale'])} → {_truncate(attempt['observed'], 60)}")

    cross_lessons = status.get("cross_project_lessons") or []
    if cross_lessons:
        lines.extend(["", "## Cross-Project Lessons (matching stacks)", ""])
        for item in cross_lessons:
            tags = f" [{', '.join(item.get('stack_tags') or [])}]" if item.get("stack_tags") else ""
            lines.append(
                f"- **{item.get('verdict')}** `{item.get('problem_id')}`{tags}: "
                f"{_truncate(item.get('rationale'))} → {_truncate(item.get('observed_outcome'), 60)}"
            )

    tools = status["tools"]
    if tools:
        lines.extend(["", "## Local CLI Probe (offline)", ""])
        for name, info in tools.items():
            if not info["installed"]:
                lines.append(f"- `{name}`: not found")
            elif info["version"]:
                lines.append(f"- `{name}`: ✅ {_truncate(info['version'], 60)}")
            elif info["probed"]:
                lines.append(f"- `{name}`: ✅ found (version unavailable)")
            else:
                lines.append(f"- `{name}`: ✅ found (not executed; auth/network untested)")

    notes = status["environment_notes"]
    notes_label = (
        ".crsi_local/environment.md"
        if notes.get("source") == "local"
        else "~/.crsi/environment.md"
    )
    lines.extend(["", f"## Machine Notes ({notes_label})", ""])
    if notes.get("available"):
        lines.extend(notes["lines"])
        if notes.get("truncated"):
            lines.append("…(truncated)")
    elif notes.get("restricted"):
        lines.append("_~/.crsi/environment.md is permission-restricted here; add workspace-local `.crsi_local/environment.md` for sandboxed sessions._")
    else:
        lines.append("_None yet. Record machine quirks (e.g. CLIs that fail auth/SSL) in ~/.crsi/environment.md or .crsi_local/environment.md._")

    lines.append("")
    return "\n".join(lines)


# --------------------------------------------------------------------------- cli


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Print a CRSI handoff briefing for new chats, models, or PCs.")
    parser.add_argument("--project-dir", default=".", help="Project root (default: current directory)")
    parser.add_argument("--json", action="store_true", help="Emit JSON instead of Markdown")
    parser.add_argument("--no-probe", action="store_true", help="Skip the local CLI probe")
    parser.add_argument("--recent", type=int, default=5, help="Number of recent ledger entries to show")
    args = parser.parse_args(argv)

    # Windows consoles/pipes may default to cp1252; never crash on emoji or arrows.
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if callable(reconfigure):
        reconfigure(encoding="utf-8", errors="replace")

    status = build_status(args.project_dir, probe=not args.no_probe, recent=args.recent)
    ledger = status.get("ledger") or {}
    emit_event(
        args.project_dir,
        "read_diary",
        "status_checked",
        f"Checked handoff briefing ({ledger.get('total', 0)} ledger entries)",
        status="warn" if (status.get("snapshot") or {}).get("active") else "ok",
        data={
            "stacks": status.get("stacks") or [],
            "eval_cmd": status.get("recommended_eval_cmd"),
            "snapshot_active": bool((status.get("snapshot") or {}).get("active")),
        },
    )
    if args.json:
        print(json.dumps(status, indent=2, ensure_ascii=False))
    else:
        print(render_markdown(status))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
