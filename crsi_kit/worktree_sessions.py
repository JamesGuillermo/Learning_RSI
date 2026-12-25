"""Named multi-session worktree helpers, owned-path guards, and scoped Git auto-commit."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any, Callable

_WORKTREE_SESSION_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,47}$")


def _run_git_cmd(
    args: list[str],
    cwd: Path,
    input_bytes: bytes | None = None,
    check: bool = True,
) -> subprocess.CompletedProcess[bytes]:
    git_bin = shutil.which("git")
    if not git_bin:
        raise RuntimeError("git executable not found on PATH; auto-commit requires Git.")
    git_prefix = ["-c", "core.longpaths=true"] if os.name == "nt" else []
    proc = subprocess.run(
        [git_bin, *git_prefix, *args],
        cwd=str(cwd),
        input=input_bytes,
        capture_output=True,
        timeout=60,
    )
    if check and proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip() or proc.stdout.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"git {' '.join(args)} failed (exit={proc.returncode}): {err}")
    return proc


def normalize_worktree_session_name(session_name: str | None) -> str:
    """Normalize and validate an optional named worktree session identifier."""
    if session_name is None:
        return "default"
    cleaned = str(session_name).strip()
    if not cleaned or cleaned == "default":
        return "default"
    if not _WORKTREE_SESSION_NAME_RE.match(cleaned) or ".." in cleaned:
        raise ValueError(
            f"Invalid worktree session name {session_name!r}: must match ^[A-Za-z0-9][A-Za-z0-9._-]{{0,47}}$ without '..'."
        )
    return cleaned


def worktree_record_filename(session_name: str | None = None) -> str:
    norm = normalize_worktree_session_name(session_name)
    return "worktree.json" if norm == "default" else f"worktree_{norm}.json"


def worktree_state_path(
    root: Path,
    session_name: str | None = None,
    *,
    worktree_dirname: str = ".crsi_worktrees",
    default_filename: str = ".crsi_worktree_state.json",
) -> Path:
    norm = normalize_worktree_session_name(session_name)
    if norm == "default":
        return root / default_filename
    return root / worktree_dirname / f"state_{norm}.json"


def list_controller_worktree_names(sdir: Path, is_link_fn: Callable[[Path], bool]) -> list[str]:
    if not sdir.is_dir() or is_link_fn(sdir):
        return []
    sessions: list[str] = []
    for entry in sdir.iterdir():
        if is_link_fn(entry) or not entry.is_file():
            continue
        name = entry.name
        if name == "worktree.json":
            sessions.append("default")
        elif name.startswith("worktree_") and name.endswith(".json"):
            sn = name[len("worktree_") : -len(".json")]
            if sn:
                sessions.append(sn)
    return sorted(set(sessions))


def list_active_worktree_sessions(
    root: Path,
    controller_sessions: list[str],
    *,
    worktree_dirname: str = ".crsi_worktrees",
    default_filename: str = ".crsi_worktree_state.json",
    is_link_fn: Callable[[Path], bool] | None = None,
) -> list[str]:
    root_real = root.resolve()
    names = set(controller_sessions)
    if (root_real / default_filename).exists():
        names.add("default")
    wt_root = root_real / worktree_dirname
    if wt_root.is_dir() and not (is_link_fn is not None and is_link_fn(wt_root)):
        for entry in wt_root.iterdir():
            if entry.is_file() and entry.name.startswith("state_") and entry.name.endswith(".json"):
                sn = entry.name[len("state_") : -len(".json")]
                if sn:
                    names.add(sn)
    return sorted(names)


def normalize_owned_paths(
    root: Path,
    owned_paths: list[str] | None,
    ensure_within_fn: Callable[[Path, Path, str], Path],
) -> list[str]:
    if not owned_paths:
        return []
    root_real = root.resolve()
    normalized: list[str] = []
    for raw in owned_paths:
        cleaned = str(raw).strip().replace("\\", "/")
        while cleaned.startswith("./"):
            cleaned = cleaned[2:]
        cleaned = cleaned.rstrip("/")
        if not cleaned or cleaned == ".":
            raise ValueError(f"Invalid owned path {raw!r}: must specify a relative file or subdirectory.")
        p = Path(cleaned)
        if p.is_absolute() or ".." in p.parts:
            raise ValueError(f"Invalid owned path {raw!r}: must stay inside project root.")
        ensure_within_fn(root_real, root_real / cleaned, "Owned path")
        normalized.append(cleaned)
    return sorted(set(normalized))


def path_matches_owned(rel_posix: str, owned_paths: list[str]) -> bool:
    norm = rel_posix.replace("\\", "/").lstrip("./")
    return any(norm == owned or norm.startswith(owned + "/") for owned in owned_paths)


def check_owned_paths_overlap(
    norm_name: str,
    norm_owned: list[str],
    active_sessions: list[str],
    load_raw_fn: Callable[[str], dict[str, Any]],
) -> None:
    if not norm_owned:
        return
    for other_name in active_sessions:
        if other_name == norm_name:
            continue
        try:
            other_state = load_raw_fn(other_name)
        except (FileNotFoundError, ValueError):
            continue
        other_owned = list(other_state.get("owned_paths") or [])
        overlaps = [
            (a, b)
            for a in norm_owned
            for b in other_owned
            if a == b or a.startswith(b + "/") or b.startswith(a + "/")
        ]
        if overlaps:
            pairs = ", ".join(f"{a} <-> {b}" for a, b in overlaps[:5])
            raise RuntimeError(
                f"Owned-paths overlap with active worktree session '{other_name}': {pairs}. "
                "Assign disjoint --owned-paths for parallel worktree sessions."
            )


def check_owned_paths_scope(norm_name: str, declared_owned: list[str], changed_files: list[str]) -> None:
    if not declared_owned:
        return
    out_of_scope = [rel for rel in changed_files if not path_matches_owned(rel, declared_owned)]
    if out_of_scope:
        raise RuntimeError(
            f"Owned-paths violation in worktree session '{norm_name}': modified out-of-scope file(s): "
            f"{', '.join(out_of_scope)}. Declared --owned-paths: {', '.join(declared_owned)}."
        )


def scoped_auto_commit(
    project_dir: str | Path,
    paths: list[str],
    sim_id: str,
    rationale: str,
    *,
    ledger_name: str = "sim_ledger.json",
    run_git_fn: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Stage and commit strictly the verified paths plus SIM ledger using `git commit --only` (never pushes)."""
    git_exec = run_git_fn if run_git_fn is not None else _run_git_cmd
    root = Path(project_dir).resolve()
    inside = git_exec(["rev-parse", "--is-inside-work-tree"], root, check=False)
    if inside.returncode != 0 or inside.stdout.decode("utf-8", errors="replace").strip().lower() != "true":
        return {"committed": False, "skipped_reason": "not_a_git_repo", "commit_sha": None, "committed_files": []}

    raw_candidates: list[str] = []
    for p in paths:
        rel = str(p).strip().replace("\\", "/")
        while rel.startswith("./"):
            rel = rel[2:]
        if not rel or rel == ".git" or rel.startswith(".git/"):
            continue
        raw_candidates.append(rel)
    for meta_file in (ledger_name, "SIM_LEDGER.md"):
        if (root / meta_file).is_file():
            raw_candidates.append(meta_file)

    commit_paths: list[str] = []
    seen: set[str] = set()
    for rel in raw_candidates:
        if rel in seen:
            continue
        seen.add(rel)
        if (root / rel).exists():
            commit_paths.append(rel)
            continue
        if git_exec(["ls-files", "--error-unmatch", "--", rel], root, check=False).returncode == 0:
            commit_paths.append(rel)

    if not commit_paths:
        return {"committed": False, "skipped_reason": "no_paths", "commit_sha": None, "committed_files": []}
    status_proc = git_exec(["status", "--porcelain", "--", *commit_paths], root, check=False)
    if status_proc.returncode != 0 or not status_proc.stdout.strip():
        return {"committed": False, "skipped_reason": "no_changes", "commit_sha": None, "committed_files": []}

    git_exec(["add", "--", *commit_paths], root)
    subject = " ".join(str(rationale or "").split())[:72] or "verified change"
    msg = f"crsi({sim_id}): {subject}"
    git_exec(["commit", "--only", "-m", msg, "--", *commit_paths], root)
    sha = git_exec(["rev-parse", "HEAD"], root).stdout.decode("utf-8", errors="replace").strip()
    return {"committed": True, "commit_sha": sha, "committed_files": commit_paths, "message": msg}


def register_worktree_cli_args(
    p_eval: argparse.ArgumentParser,
    p_wt_start: argparse.ArgumentParser,
    p_wt_status: argparse.ArgumentParser,
    p_wt_abort: argparse.ArgumentParser,
    p_wt_eval: argparse.ArgumentParser,
) -> None:
    """Attach --auto-commit, --session, and --owned-paths CLI flags to crsi-run subparsers."""
    commit_help = "On Accepted, run scoped `git commit --only` for verified files + SIM ledger (never pushes)"
    sess_help = "Optional named worktree session for parallel agents (default: 'default')"
    p_eval.add_argument("--auto-commit", action="store_true", help=commit_help)
    p_wt_start.add_argument("--session", default=None, help=sess_help)
    p_wt_start.add_argument(
        "--owned-paths",
        nargs="*",
        default=None,
        help="Optional relative files/dirs owned by this session (blocks overlap and out-of-scope edits)",
    )
    p_wt_status.add_argument("--session", default=None, help=sess_help)
    p_wt_abort.add_argument("--session", default=None, help=sess_help)
    p_wt_eval.add_argument("--session", default=None, help=sess_help)
    p_wt_eval.add_argument("--auto-commit", action="store_true", help=commit_help)
