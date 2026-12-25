"""Optional Git worktree isolation for safe multi-file CRSI refactors.

Creates an isolated detached `git worktree` under `.crsi_worktrees/<session_id>`,
mirrors uncommitted tracked changes, runs baseline and candidate evaluations
inside the worktree, and either promotes verified multi-file changes cleanly
back to the main working tree (with conflict checking) or discards the entire
worktree without touching the main workspace.
"""

from __future__ import annotations

from datetime import datetime
import difflib
import io
import json
import os
from pathlib import Path
import secrets
import shutil
import stat
import subprocess
import tarfile
import tempfile
import time
from typing import Any

from crsi_kit.controller_store import (
    StateTamperedError, clear_worktree_controller_session, has_active_controller_session,
    list_active_worktree_controller_sessions, load_controller_worktree_state,
    normalize_worktree_session_name, save_worktree_controller_session, verify_worktree_controller_session,
)
from crsi_kit.worktree_sessions import (
    check_owned_paths_overlap, check_owned_paths_scope, list_active_worktree_sessions,
    normalize_owned_paths, scoped_auto_commit, worktree_state_path,
)
from crsi_kit.events import emit_event
from crsi_kit.session_lock import bind_project_session_locks
from crsi_kit.loop_runner import (
    BACKUP_DIRNAME,
    DEFAULT_FAST_TIMEOUT_SECONDS,
    DEFAULT_TIMEOUT_SECONDS,
    MANIFEST_SKIP_DIRS,
    MANIFEST_SKIP_FILES,
    _capture_evaluator_hashes,
    _capture_manifest,
    _capture_protected_test_hashes,
    _check_evaluator_integrity,
    _detect_unresolved_dynamic_loads,
    _diff_manifest,
    _ensure_storage_dir_safe,
    _ensure_within_root,
    _fast_eval_regressed,
    _require_runnable_policy,
    _resolve_gate,
    resolve_execution_policy,
    run_evaluator,
)
from crsi_kit.sim_store import (
    append_entry,
    atomic_write_text,
    check_duplicate_rejection,
    init_ledger,
    record_global_lesson,
)

WORKTREE_DIRNAME = ".crsi_worktrees"
WORKTREE_STATE_FILENAME = ".crsi_worktree_state.json"
WORKTREE_OWNER_FILENAME = ".crsi_worktree_owner.json"


class RollbackIncompleteError(RuntimeError):
    """Raised when worktree promotion fails AND one or more files could not be restored."""

    def __init__(
        self,
        unrecovered_paths: list[str],
        backup_dir: Path,
        original_error: Exception,
    ) -> None:
        self.unrecovered_paths = list(unrecovered_paths)
        self.backup_dir = str(backup_dir)
        self.original_error = original_error
        paths_display = ", ".join(self.unrecovered_paths)
        super().__init__(
            f"Worktree promotion failed ({original_error}) and rollback was incomplete for: {paths_display}. "
            f"Recovery backups were preserved at: {self.backup_dir}"
        )


def _is_link_or_junction(path: Path) -> bool:
    """Return True for POSIX/Windows symlinks as well as Windows NTFS directory junctions (Python 3.11+)."""
    try:
        if path.is_symlink():
            return True
    except OSError:
        return True
    is_junction = getattr(path, "is_junction", None)
    if callable(is_junction):
        try:
            if is_junction():
                return True
        except OSError:
            return True
    if os.name == "nt":
        try:
            st = os.lstat(path)
            attrs = int(getattr(st, "st_file_attributes", 0))
            if attrs & int(getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)):
                return True
        except FileNotFoundError:
            return False
        except OSError:
            return True
    return False


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _run_git(
    args: list[str],
    cwd: Path,
    input_bytes: bytes | None = None,
    check: bool = True,
) -> subprocess.CompletedProcess[bytes]:
    git_bin = shutil.which("git")
    if not git_bin:
        raise RuntimeError("git executable not found on PATH; worktree isolation requires Git.")
    git_prefix = ["-c", "core.longpaths=true"] if os.name == "nt" else []
    proc = subprocess.run([git_bin, *git_prefix, *args], cwd=str(cwd), input=input_bytes, capture_output=True, timeout=60)
    if check and proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip() or proc.stdout.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"git {' '.join(args)} failed (exit={proc.returncode}): {err}")
    return proc


def _require_git_project_root(project_dir: str | Path) -> tuple[Path, str]:
    root = Path(project_dir).resolve()
    top = _run_git(["rev-parse", "--show-toplevel"], root, check=False)
    if top.returncode != 0:
        raise RuntimeError(f"'{root}' is not inside a Git repository. Use standard `crsi-run snapshot` for non-Git folders.")
    git_root = Path(top.stdout.decode("utf-8", errors="replace").strip()).resolve()
    if git_root != root:
        raise RuntimeError(
            f"Worktree isolation requires project root to match Git root (project='{root}', git_root='{git_root}')."
        )
    head = _run_git(["rev-parse", "--verify", "HEAD"], root, check=False)
    if head.returncode != 0:
        raise RuntimeError("Git repository has no commits yet. Make an initial commit before starting a worktree session.")
    return root, head.stdout.decode("utf-8", errors="replace").strip()


def _load_worktree_state_raw(root: Path, *, session_name: str | None = None) -> dict[str, Any]:
    state_file = worktree_state_path(root, session_name, worktree_dirname=WORKTREE_DIRNAME, default_filename=WORKTREE_STATE_FILENAME)
    if not state_file.exists():
        raise FileNotFoundError(f"No active worktree session found ({state_file}). Run 'crsi-run worktree start' first.")
    try:
        state = json.loads(state_file.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Malformed worktree state in {state_file}: {exc}") from exc
    if not isinstance(state, dict) or not isinstance(state.get("worktree_path"), str) or not isinstance(state.get("eval_cmd"), str):
        raise ValueError(f"Invalid worktree state in {state_file}")
    return state


def _load_worktree_state(root: Path, *, controller_dir: str | Path | None = None, session_name: str | None = None) -> dict[str, Any]:
    root_real, norm = root.resolve(), normalize_worktree_session_name(session_name)
    state_file = worktree_state_path(root_real, norm, worktree_dirname=WORKTREE_DIRNAME, default_filename=WORKTREE_STATE_FILENAME)
    if not state_file.exists():
        if has_active_controller_session(root_real, "worktree", controller_dir=controller_dir, session_name=norm):
            raise StateTamperedError(
                f"Workspace worktree state ({state_file}) was deleted while an authoritative controller session is active. "
                "Use `crsi-run worktree abort --from-controller` to clean up safely."
            )
        raise FileNotFoundError(f"No active worktree session found ({state_file}). Run 'crsi-run worktree start' first.")
    return verify_worktree_controller_session(root_real, _load_worktree_state_raw(root_real, session_name=norm), controller_dir=controller_dir, session_name=norm)


def _rmtree_with_retry(target: Path, attempts: int = 8) -> None:
    """Remove a directory tree with read-only clearing and transient Windows/OneDrive lock retries."""
    if _is_link_or_junction(target):
        return

    def _clear_readonly(func: Any, path_str: str, _exc: Any) -> None:
        try:
            os.chmod(path_str, stat.S_IWRITE | stat.S_IREAD)
            func(path_str)
        except OSError:
            pass

    for attempt in range(attempts):
        if not target.exists():
            return
        try:
            shutil.rmtree(target, onerror=_clear_readonly)
            if not target.exists():
                return
        except OSError:
            pass
        time.sleep(min(0.25, 0.03 * (attempt + 1)))
    if target.exists():
        shutil.rmtree(target, ignore_errors=True)


def _registered_worktree_paths(root: Path) -> set[Path] | None:
    """Return resolved paths of Git-registered worktrees, or None if git worktree list fails."""
    proc = _run_git(["worktree", "list", "--porcelain"], root, check=False)
    if proc.returncode != 0:
        return None
    active: set[Path] = set()
    for line in proc.stdout.decode("utf-8", errors="replace").splitlines():
        if line.startswith("worktree "):
            raw = line[len("worktree ") :].strip()
            if raw:
                try:
                    active.add(Path(raw).resolve())
                except OSError:
                    pass
    return active


def _write_worktree_owner_marker(wt_path: Path, session_id: str, repo_root: Path) -> None:
    """Write a CRSI ownership marker inside a worktree directory so cleanup never deletes unowned folders."""
    payload = {
        "owner": "crsi-kit",
        "session_id": session_id,
        "repo_root": str(repo_root.resolve()),
        "created_at": _now_iso(),
    }
    atomic_write_text(wt_path / WORKTREE_OWNER_FILENAME, json.dumps(payload, indent=2) + "\n")


def _is_owned_worktree_dir(
    candidate: Path,
    expected_root: Path,
    *,
    expected_session_id: str | None = None,
) -> bool:
    """Return True only when candidate is a non-link directory with a valid CRSI owner marker for expected_root."""
    if _is_link_or_junction(candidate) or not candidate.is_dir():
        return False
    marker = candidate / WORKTREE_OWNER_FILENAME
    if _is_link_or_junction(marker) or not marker.is_file():
        return False
    try:
        data = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    if not isinstance(data, dict) or data.get("owner") != "crsi-kit":
        return False
    raw_repo = data.get("repo_root")
    if not isinstance(raw_repo, str) or not raw_repo.strip():
        return False
    if expected_session_id is not None and str(data.get("session_id") or "") != str(expected_session_id):
        return False
    try:
        return Path(raw_repo).resolve() == expected_root.resolve()
    except OSError:
        return False


_HEAD_RUNNER_CONFIG_NAMES = {
    "conftest.py",
    "pytest.ini",
    "pyproject.toml",
    "setup.cfg",
    "tox.ini",
    "package.json",
    "tsconfig.json",
    "Makefile",
    "makefile",
    "GNUmakefile",
    "vitest.config.ts",
    "vitest.config.js",
    "vitest.config.mjs",
    "jest.config.js",
    "jest.config.ts",
    "jest.config.cjs",
    "jest.config.mjs",
    "jest.config.json",
}


def _stage_head_tests_verification_dir(
    root: Path,
    wt_path: Path,
    head_sha: str,
    *,
    trusted_paths: set[str] | None = None,
) -> Path:
    """Create a disposable verification workspace with candidate code + immutable HEAD test/evaluator closure (fail-closed)."""
    from crsi_kit.stack_detector import load_protected_evaluator_paths

    stage_root = Path(tempfile.mkdtemp(prefix="crsi_head_verify_")).resolve()
    try:
        def _ignore_fn(_cur_dir: str, names: list[str]) -> set[str]:
            return {n for n in names if n in MANIFEST_SKIP_DIRS or n == WORKTREE_OWNER_FILENAME}

        shutil.copytree(wt_path, stage_root, dirs_exist_ok=True, ignore=_ignore_fn, symlinks=False)

        ls_proc = _run_git(["ls-tree", "-r", "--name-only", head_sha], root, check=False)
        if ls_proc.returncode != 0:
            raise RuntimeError(
                f"Cannot verify against immutable HEAD tests: failed to list tracked files at {head_sha}."
            )
        head_all = [
            ln.strip().replace("\\", "/")
            for ln in ls_proc.stdout.decode("utf-8", errors="replace").splitlines()
            if ln.strip()
        ]

        declared = [p.rstrip("/") for p in load_protected_evaluator_paths(root)]
        exact_trusted = {p.replace("\\", "/").lstrip("./") for p in (trusted_paths or set()) if p}
        dir_prefixes = {"eval_suite", "tests"}
        for dp in declared:
            if (root / dp).is_dir():
                dir_prefixes.add(dp)
            else:
                exact_trusted.add(dp)

        def _is_trusted_rel(rel: str) -> bool:
            if rel in exact_trusted:
                return True
            parts = rel.split("/")
            if parts[-1] in _HEAD_RUNNER_CONFIG_NAMES:
                return True
            for pref in dir_prefixes:
                if rel == pref or rel.startswith(pref + "/"):
                    return True
            return False

        matched_head_files = sorted(rel for rel in head_all if _is_trusted_rel(rel))
        if not matched_head_files:
            raise RuntimeError(
                f"Cannot verify against immutable HEAD tests: no trusted evaluator/test files found in commit {head_sha}."
            )

        # Wipe any candidate-modified/created copies inside trusted directories or matching trusted paths first
        for pref in dir_prefixes:
            cand_dir = stage_root / pref
            if cand_dir.is_dir() and not _is_link_or_junction(cand_dir):
                _rmtree_with_retry(cand_dir, attempts=4)
        for rel in exact_trusted:
            cand_file = stage_root / rel
            if cand_file.exists() and not _is_link_or_junction(cand_file):
                if cand_file.is_dir():
                    _rmtree_with_retry(cand_file, attempts=4)
                else:
                    cand_file.unlink(missing_ok=True)
        for dirpath, dirnames, filenames in os.walk(stage_root):
            dirnames[:] = [d for d in dirnames if d not in MANIFEST_SKIP_DIRS]
            cur = Path(dirpath)
            for fname in filenames:
                if fname in _HEAD_RUNNER_CONFIG_NAMES:
                    (cur / fname).unlink(missing_ok=True)

        arch_proc = _run_git(["archive", "--format=tar", head_sha, "--", *matched_head_files], root, check=True)
        extracted_count = 0
        with tarfile.open(fileobj=io.BytesIO(arch_proc.stdout), mode="r:") as tf:
            for member in tf.getmembers():
                if not member.isfile():
                    continue
                rel_member = Path(member.name)
                dest = _ensure_within_root(stage_root, stage_root / rel_member, "HEAD archive member")
                dest.parent.mkdir(parents=True, exist_ok=True)
                extracted = tf.extractfile(member)
                if extracted is not None:
                    dest.write_bytes(extracted.read())
                    extracted_count += 1
        if extracted_count == 0:
            raise RuntimeError(
                f"Cannot verify against immutable HEAD tests: extracted 0 trusted files from commit {head_sha}."
            )
        return stage_root
    except Exception:
        _rmtree_with_retry(stage_root, attempts=4)
        raise


def _remove_worktree(
    root: Path,
    wt_path: Path,
    *,
    expected_session_id: str | None = None,
    raise_on_unowned: bool = False,
) -> None:
    try:
        wt_root = _ensure_storage_dir_safe(root, WORKTREE_DIRNAME, "Worktree storage directory")
        wt_root_real = wt_root.resolve()
        if _is_link_or_junction(wt_path):
            if raise_on_unowned:
                raise ValueError(f"Refusing to remove symlink/junction worktree path: {wt_path}")
            return
        confined = _ensure_within_root(wt_root_real, wt_path, "Worktree path")
    except ValueError:
        if raise_on_unowned:
            raise
        return

    if confined.exists():
        is_direct_child = confined.parent == wt_root_real
        is_owned = is_direct_child and _is_owned_worktree_dir(
            confined,
            root,
            expected_session_id=expected_session_id,
        )
        if not is_owned:
            if raise_on_unowned:
                raise ValueError(
                    f"Refusing to delete unowned worktree directory '{confined}': "
                    f"missing or mismatched {WORKTREE_OWNER_FILENAME}."
                )
        else:
            _run_git(["worktree", "remove", "--force", str(confined)], root, check=False)
            if confined.exists() and not _is_link_or_junction(confined):
                _rmtree_with_retry(confined)
    _run_git(["worktree", "prune"], root, check=False)

    # Also sweep orphaned CRSI-owned wt_* folders left behind by transient Windows/OneDrive/IDE locks,
    # strictly skipping symlinks/junctions, unowned folders, out-of-root paths, and when Git worktree list fails.
    if wt_root.is_dir() and not _is_link_or_junction(wt_root):
        active_paths = _registered_worktree_paths(root)
        if active_paths is not None:
            for child in list(wt_root.iterdir()):
                if _is_link_or_junction(child):
                    continue
                if not child.is_dir() or not child.name.startswith("wt_"):
                    continue
                if not _is_owned_worktree_dir(child, root):
                    continue
                try:
                    resolved_child = child.resolve()
                    resolved_child.relative_to(wt_root_real)
                except (OSError, ValueError):
                    continue
                if resolved_child == wt_root_real:
                    continue
                if resolved_child not in active_paths:
                    _rmtree_with_retry(child, attempts=4)
    try:
        if wt_root.is_dir() and not any(wt_root.iterdir()):
            wt_root.rmdir()
    except OSError:
        pass


def _require_owned_active_worktree(
    root: Path,
    wt_path_raw: str | Path,
    expected_session_id: str | None,
) -> Path:
    """Validate confinement, link/junction safety, direct-child placement, and CRSI ownership marker before using a worktree."""
    wt_root = _ensure_storage_dir_safe(root, WORKTREE_DIRNAME, "Worktree storage directory")
    wt_root_real = wt_root.resolve()
    raw = Path(wt_path_raw)
    if _is_link_or_junction(raw):
        raise ValueError(f"Refusing to use symlink/junction worktree path: {raw}")
    wt_path = _ensure_within_root(wt_root_real, raw, "Worktree path")
    if not wt_path.is_dir():
        raise FileNotFoundError(f"Worktree directory missing: {wt_path}")
    if wt_path.parent != wt_root_real:
        raise ValueError(f"Worktree path must be a direct child of {wt_root_real}: {wt_path}")
    if not _is_owned_worktree_dir(wt_path, root, expected_session_id=expected_session_id):
        raise ValueError(
            f"Refusing to evaluate or promote unowned worktree directory '{wt_path}': "
            f"missing or mismatched {WORKTREE_OWNER_FILENAME}."
        )
    return wt_path


def _cleanup_worktree_state(
    root: Path, wt_path: Path | None = None, *, expected_session_id: str | None = None,
    raise_on_unowned: bool = True, controller_dir: str | Path | None = None, session_name: str | None = None,
) -> None:
    norm = normalize_worktree_session_name(session_name)
    if wt_path is not None:
        _remove_worktree(root, wt_path, expected_session_id=expected_session_id, raise_on_unowned=raise_on_unowned)
    worktree_state_path(root, norm, worktree_dirname=WORKTREE_DIRNAME, default_filename=WORKTREE_STATE_FILENAME).unlink(missing_ok=True)
    clear_worktree_controller_session(root.resolve(), controller_dir=controller_dir, session_name=norm)


def _count_diff_lines(before_text: str, after_text: str) -> tuple[int, int]:
    diff = list(difflib.unified_diff(before_text.splitlines(), after_text.splitlines(), lineterm="", n=0))
    return (
        sum(1 for ln in diff if ln.startswith("+") and not ln.startswith("+++")),
        sum(1 for ln in diff if ln.startswith("-") and not ln.startswith("---")),
    )


def get_worktree_status(
    project_dir: str | Path, *, controller_dir: str | Path | None = None, session_name: str | None = None
) -> dict[str, Any]:
    """Return active Git worktree session status, or {'active': False}."""
    root, norm = Path(project_dir).resolve(), normalize_worktree_session_name(session_name)
    state_file = worktree_state_path(root, norm, worktree_dirname=WORKTREE_DIRNAME, default_filename=WORKTREE_STATE_FILENAME)
    has_ctrl = has_active_controller_session(root, "worktree", controller_dir=controller_dir, session_name=norm)
    active_sessions = list_active_worktree_sessions(
        root, list_active_worktree_controller_sessions(root, controller_dir=controller_dir),
        worktree_dirname=WORKTREE_DIRNAME, default_filename=WORKTREE_STATE_FILENAME, is_link_fn=_is_link_or_junction,
    )
    if not state_file.exists():
        if has_ctrl:
            return {
                "active": True, "session_name": norm, "active_sessions": active_sessions, "corrupt": True, "tampered": True,
                "incomplete": True, "controller_verified": False, "state_file": str(state_file),
                "error": f"Workspace {state_file.name} missing while authoritative controller session is active",
            }
        return {"active": False, "session_name": norm, "active_sessions": active_sessions, "state_file": str(state_file)}
    try:
        state = _load_worktree_state_raw(root, session_name=norm)
    except ValueError as exc:
        return {"active": True, "session_name": norm, "active_sessions": active_sessions, "corrupt": True, "controller_verified": False, "state_file": str(state_file), "error": str(exc)}
    tampered, incomplete, tamper_error = False, False, None
    if has_ctrl:
        try:
            verify_worktree_controller_session(root, state, controller_dir=controller_dir, session_name=norm)
        except StateTamperedError as exc:
            tampered, tamper_error = True, str(exc)
    else:
        tampered, incomplete = True, True
        tamper_error = f"Workspace {state_file.name} exists without a matching authoritative controller session (incomplete or unauthorized state file)."
    wt_path = Path(state["worktree_path"])
    status_policy = resolve_execution_policy(None, inherited_mode=state.get("execution_mode"))
    out: dict[str, Any] = {
        "active": True, "session_name": norm, "active_sessions": active_sessions, "owned_paths": list(state.get("owned_paths") or []),
        "state_file": str(state_file), "controller_verified": has_ctrl and not tampered, "session_id": state.get("session_id"),
        "worktree_path": str(wt_path), "worktree_exists": wt_path.exists(), "created_at": state.get("created_at"),
        "head_sha": state.get("head_sha"), "eval_cmd": state.get("eval_cmd"), "fast_eval_cmd": state.get("fast_eval_cmd"),
        "baseline_score": state.get("baseline_score"), "baseline_summary": state.get("baseline_summary"),
        **{k: state.get(k, v) for k, v in status_policy.items()},
    }
    if tampered:
        out["tampered"] = True
        if incomplete:
            out["incomplete"] = True
        out["error"] = tamper_error
    return out


def abort_worktree_session(
    project_dir: str | Path, *, controller_dir: str | Path | None = None, from_controller: bool = False, session_name: str | None = None
) -> dict[str, Any]:
    """Discard the isolated worktree without modifying the main working tree."""
    root, norm = Path(project_dir).resolve(), normalize_worktree_session_name(session_name)
    state_file = worktree_state_path(root, norm, worktree_dirname=WORKTREE_DIRNAME, default_filename=WORKTREE_STATE_FILENAME)
    has_ctrl = has_active_controller_session(root, "worktree", controller_dir=controller_dir, session_name=norm)
    if from_controller:
        if not state_file.exists() and not has_ctrl:
            return {"aborted": False, "session_name": norm, "from_controller": True, "message": "No active worktree session to abort."}
        state = load_controller_worktree_state(root, controller_dir=controller_dir, session_name=norm)
        wt_path = Path(state["worktree_path"])
        _cleanup_worktree_state(root, wt_path, expected_session_id=state.get("session_id"), raise_on_unowned=True, controller_dir=controller_dir, session_name=norm)
        emit_event(root, "decision", "worktree_aborted", f"Recovered and discarded isolated worktree session {state.get('session_id', '')} from controller", status="aborted", data={"session_id": state.get("session_id"), "session_name": norm, "from_controller": True})
        return {"aborted": True, "session_name": norm, "session_id": state.get("session_id"), "worktree_removed": not wt_path.exists(), "from_controller": True}
    if not state_file.exists() and not has_ctrl:
        return {"aborted": False, "session_name": norm, "message": "No active worktree session to abort."}
    state = _load_worktree_state(root, controller_dir=controller_dir, session_name=norm)
    wt_path = Path(state["worktree_path"])
    _cleanup_worktree_state(root, wt_path, expected_session_id=state.get("session_id"), raise_on_unowned=True, controller_dir=controller_dir, session_name=norm)
    emit_event(root, "decision", "worktree_aborted", f"Discarded isolated worktree session {state.get('session_id', '')}", status="aborted", data={"session_id": state.get("session_id"), "session_name": norm})
    return {"aborted": True, "session_name": norm, "session_id": state.get("session_id"), "worktree_removed": not wt_path.exists()}


def _try_reuse_verified_head_baseline(
    root: Path,
    eval_cmd: str,
    fast_baseline: Any,
    *,
    pre_head_verification: dict[str, Any],
) -> tuple[Any, str | None, str | None]:
    """Fail-closed check allowing worktree start to reuse verified clean HEAD baseline.

    Returns `(reused_eval_result, verified_sim_id, fallback_reason)`.
    Only succeeds when:
      1. Main working tree had zero staged/unstaged/untracked changes before worktree creation,
      2. HEAD matches the exact commit of the latest Accepted full-eval SIM entry (>=1.0, 0 blocking),
      3. Requested eval_cmd matches [tool.crsi] eval_cmd or stack_detector recommendation,
      4. Any provided fast pre-flight command ran fresh and passed cleanly.
    """
    if not pre_head_verification.get("verified"):
        return None, None, str(pre_head_verification.get("reason") or "head_not_verified")

    from crsi_kit.loop_runner import EvalResult
    from crsi_kit.stack_detector import detect_stacks, load_project_eval_config, recommend_eval_command

    norm_req = " ".join(str(eval_cmd or "").split())
    allowed: set[str] = set()
    cfg = load_project_eval_config(root)
    if cfg.get("eval_cmd"):
        allowed.add(" ".join(str(cfg["eval_cmd"]).split()))
    rec = recommend_eval_command(root, detect_stacks(root))
    if rec:
        allowed.add(" ".join(str(rec).split()))
    if not norm_req or norm_req not in allowed:
        return None, None, "eval_cmd_mismatch"

    if fast_baseline is not None:
        if (
            int(fast_baseline.exit_code) != 0
            or float(fast_baseline.score) < 1.0
            or bool(fast_baseline.blocking_failures)
        ):
            return None, None, "fast_preflight_failed"

    sim_id = str(pre_head_verification.get("sim_id") or "")
    head_short = str(pre_head_verification.get("head_sha") or "")
    observed = str(pre_head_verification.get("observed") or "verified clean")
    reused = EvalResult(
        score=float(pre_head_verification.get("score", 1.0)),
        exit_code=0,
        summary=f"Reused verified HEAD {head_short} baseline ({sim_id}: {observed})",
        stdout="",
        stderr="",
        blocking_failures=[],
        failure_signatures=[],
        duration_ms=0,
    )
    return reused, sim_id, None


def create_worktree_session(
    project_dir: str | Path, eval_cmd: str, *, fast_eval_cmd: str | None = None,
    timeout: int = DEFAULT_TIMEOUT_SECONDS, fast_timeout: int = DEFAULT_FAST_TIMEOUT_SECONDS,
    replace: bool = False, reuse_verified_head: bool = False, controller_dir: str | Path | None = None,
    legacy_eval: bool = False, trusted_exec: bool = False, sandbox: bool = False,
    session_name: str | None = None, owned_paths: list[str] | None = None,
) -> dict[str, Any]:
    """Create an isolated detached Git worktree and capture baseline evaluation inside it."""
    root, head_sha = _require_git_project_root(project_dir)
    norm, norm_owned = normalize_worktree_session_name(session_name), normalize_owned_paths(root, owned_paths, _ensure_within_root)
    exec_policy = _require_runnable_policy(root, trusted_exec=trusted_exec, sandbox=sandbox)
    state_file = worktree_state_path(root, norm, worktree_dirname=WORKTREE_DIRNAME, default_filename=WORKTREE_STATE_FILENAME)
    has_ctrl = has_active_controller_session(root, "worktree", controller_dir=controller_dir, session_name=norm)
    if state_file.exists() or has_ctrl:
        if not replace:
            raise RuntimeError(
                f"An active worktree session '{norm}' already exists. Run 'crsi-run worktree status', "
                "'crsi-run worktree evaluate', or 'crsi-run worktree abort' first (or pass --replace)."
            )
        if has_ctrl:
            old = load_controller_worktree_state(root, controller_dir=controller_dir, session_name=norm)
            _cleanup_worktree_state(root, Path(old["worktree_path"]), expected_session_id=old.get("session_id"), raise_on_unowned=True, controller_dir=controller_dir, session_name=norm)
        else:
            try:
                old = _load_worktree_state_raw(root, session_name=norm)
            except ValueError:
                state_file.unlink(missing_ok=True)
            else:
                _cleanup_worktree_state(root, Path(old["worktree_path"]), expected_session_id=old.get("session_id"), raise_on_unowned=True, controller_dir=controller_dir, session_name=norm)
    active_sessions = list_active_worktree_sessions(
        root, list_active_worktree_controller_sessions(root, controller_dir=controller_dir),
        worktree_dirname=WORKTREE_DIRNAME, default_filename=WORKTREE_STATE_FILENAME, is_link_fn=_is_link_or_junction,
    )
    check_owned_paths_overlap(norm, norm_owned, active_sessions, lambda sn: _load_worktree_state_raw(root, session_name=sn))

    pre_head_verification: dict[str, Any] = {}
    if reuse_verified_head:
        from crsi_kit.status import check_head_verification

        pre_head_verification = check_head_verification(root)

    init_ledger(root)
    session_id = f"wt_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{secrets.token_hex(3)}"
    wt_root = _ensure_storage_dir_safe(root, WORKTREE_DIRNAME, "Worktree storage directory")
    wt_root.mkdir(parents=True, exist_ok=True)
    wt_path = (wt_root / session_id).resolve()

    _run_git(["worktree", "add", "--detach", str(wt_path), "HEAD"], root)
    ctrl_committed = False
    try:
        _write_worktree_owner_marker(wt_path, session_id, root)
        # Mirror current uncommitted tracked changes from main working tree into worktree
        diff_proc = _run_git(["diff", "--binary", "HEAD"], root)
        if diff_proc.stdout:
            _run_git(["apply", "--whitespace=nowarn"], wt_path, input_bytes=diff_proc.stdout)

        # Also mirror untracked, non-gitignored workspace files so back-to-back cycles see newly created files
        untracked_proc = _run_git(["ls-files", "--others", "--exclude-standard", "-z"], root, check=False)
        if untracked_proc.returncode == 0 and untracked_proc.stdout:
            for raw_rel in untracked_proc.stdout.split(b"\x00"):
                rel = raw_rel.decode("utf-8", errors="replace").strip()
                if not rel:
                    continue
                parts = Path(rel).parts
                if (parts and parts[0] in MANIFEST_SKIP_DIRS) or (len(parts) == 1 and parts[0] in MANIFEST_SKIP_FILES):
                    continue
                src_u = root / rel
                if src_u.is_file() and not src_u.is_symlink():
                    dst_u = _ensure_within_root(wt_path, wt_path / rel, "Worktree untracked mirror")
                    dst_u.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src_u, dst_u)

        clean_fast_cmd = str(fast_eval_cmd).strip() if fast_eval_cmd and str(fast_eval_cmd).strip() else None
        evaluator_hashes = _capture_evaluator_hashes(wt_path, eval_cmd)
        protected_test_hashes = _capture_protected_test_hashes(wt_path, eval_cmd)
        if clean_fast_cmd:
            evaluator_hashes.update(_capture_evaluator_hashes(wt_path, clean_fast_cmd))
            protected_test_hashes.update(_capture_protected_test_hashes(wt_path, clean_fast_cmd))
        inspected_wt = [wt_path / rel for rel in sorted(set(evaluator_hashes) | set(protected_test_hashes))]
        unresolved_dynamic = _detect_unresolved_dynamic_loads(wt_path, inspected_wt)

        baseline_manifest = _capture_manifest(wt_path)
        main_manifest = _capture_manifest(root)
        eff_mode = exec_policy["execution_mode"]
        fast_baseline = run_evaluator(clean_fast_cmd, wt_path, timeout=int(fast_timeout), legacy_eval=legacy_eval, execution_mode=eff_mode) if clean_fast_cmd else None
        baseline_reused = False
        baseline_verified_sim_id: str | None = None
        baseline_reuse_fallback: str | None = None
        if reuse_verified_head:
            reused_res, verified_sid, fallback_reason = _try_reuse_verified_head_baseline(
                root, eval_cmd, fast_baseline, pre_head_verification=pre_head_verification
            )
            if reused_res is not None:
                baseline, baseline_reused, baseline_verified_sim_id = reused_res, True, verified_sid
            else:
                baseline_reuse_fallback = fallback_reason
                baseline = run_evaluator(eval_cmd, wt_path, timeout=timeout, legacy_eval=legacy_eval, execution_mode=eff_mode)
        else:
            baseline = run_evaluator(eval_cmd, wt_path, timeout=timeout, legacy_eval=legacy_eval, execution_mode=eff_mode)

        state = {
            "created_at": _now_iso(), "session_id": session_id, "session_name": norm, "owned_paths": norm_owned,
            "worktree_path": str(wt_path), "head_sha": head_sha, "eval_cmd": eval_cmd, "fast_eval_cmd": clean_fast_cmd,
            "timeout": int(timeout), "fast_timeout": int(fast_timeout), "legacy_eval": bool(legacy_eval), **exec_policy,
            "baseline_score": baseline.score, "baseline_summary": baseline.summary, "baseline_exit_code": baseline.exit_code,
            "baseline_reused_verified_head": baseline_reused, "baseline_verified_sim_id": baseline_verified_sim_id,
            "baseline_reuse_fallback_reason": baseline_reuse_fallback,
            "fast_baseline_score": fast_baseline.score if fast_baseline is not None else None,
            "fast_baseline_exit_code": fast_baseline.exit_code if fast_baseline is not None else None,
            "fast_baseline_blocking_failures": list(fast_baseline.blocking_failures) if fast_baseline is not None else [],
            "fast_baseline_summary": fast_baseline.summary if fast_baseline is not None else None,
            "evaluator_hashes": evaluator_hashes, "protected_test_hashes": protected_test_hashes,
            "unresolved_dynamic_dependencies": unresolved_dynamic, "baseline_manifest": baseline_manifest, "main_manifest": main_manifest,
        }
        save_worktree_controller_session(root, state, controller_dir=controller_dir, session_name=norm)
        ctrl_committed = True
        atomic_write_text(state_file, json.dumps(state, indent=2) + "\n")
    except BaseException:
        if ctrl_committed:
            _cleanup_worktree_state(root, wt_path, expected_session_id=session_id, raise_on_unowned=False, controller_dir=controller_dir, session_name=norm)
        else:
            _remove_worktree(root, wt_path, expected_session_id=session_id, raise_on_unowned=False)
        raise
    emit_event(
        root, "snapshot", "worktree_created", f"Created isolated Git worktree {session_id} (session={norm}); baseline={baseline.score:.3f}",
        status="ok", data={"session_id": session_id, "session_name": norm, "owned_paths": norm_owned, "worktree_path": str(wt_path), "baseline_score": baseline.score, "eval_cmd": eval_cmd, **exec_policy},
    )
    return state


def _promote_worktree_changes(
    root: Path,
    wt_path: Path,
    changes: dict[str, list[str]],
    main_before: dict[str, Any],
    force_promote: bool = False,
) -> list[str]:
    """Pre-validate and copy accepted multi-file changes from worktree back to main working tree."""
    root_real = root.resolve()
    wt_real = wt_path.resolve()
    main_now = _capture_manifest(root_real)

    # 1. Pre-validate every path and check for concurrent edits in main working tree
    to_copy: list[tuple[str, Path, Path]] = []
    to_delete: list[tuple[str, Path]] = []

    for rel in [*changes["created"], *changes["modified"]]:
        if rel.startswith(".git/") or rel == ".git":
            continue
        raw_src = wt_real / rel
        raw_dst = root_real / rel
        if raw_src.is_symlink() or raw_dst.is_symlink():
            raise ValueError(f"Refusing to promote symlink path from worktree: {rel}")
        src = _ensure_within_root(wt_real, raw_src, "Worktree source")
        dst = _ensure_within_root(root_real, raw_dst, "Main promote destination")
        if not force_promote:
            if rel in changes["created"] and (rel in main_now or dst.exists()):
                raise RuntimeError(
                    f"Conflict detected: '{rel}' was independently created in main working tree while worktree session was active. "
                    "Resolve or pass --force-promote."
                )
            if rel in changes["modified"] and main_now.get(rel) != main_before.get(rel):
                raise RuntimeError(
                    f"Conflict detected: '{rel}' was modified in main working tree while worktree session was active. "
                    "Resolve or pass --force-promote."
                )
        to_copy.append((rel, src, dst))

    for rel in changes["deleted"]:
        if rel.startswith(".git/") or rel == ".git":
            continue
        raw_dst = root_real / rel
        if raw_dst.is_symlink():
            raise ValueError(f"Refusing to delete symlink path in main working tree: {rel}")
        dst = _ensure_within_root(root_real, raw_dst, "Main delete destination")
        if not force_promote and main_now.get(rel) != main_before.get(rel):
            raise RuntimeError(
                f"Conflict detected: '{rel}' changed in main working tree before deletion. Resolve or pass --force-promote."
            )
        to_delete.append((rel, dst))

    # 2. Transactional promotion: preserve overwritten/deleted originals and roll back atomically on any failure
    backup_root = _ensure_storage_dir_safe(root_real, BACKUP_DIRNAME, "Backup directory")
    stage_dir = backup_root / f"_promote_rollback_{secrets.token_hex(4)}"
    stage_dir.mkdir(parents=True, exist_ok=True)
    saved_originals: list[tuple[str, Path, Path]] = []
    created_dests: list[tuple[str, Path]] = []
    created_dirs: list[Path] = []
    promoted: list[str] = []
    preserve_stage_dir = False

    def _track_missing_parents(parent_dir: Path) -> None:
        missing: list[Path] = []
        cur = parent_dir
        while cur != root_real and not cur.exists():
            missing.append(cur)
            cur = cur.parent
        for d in reversed(missing):
            if d not in created_dirs:
                created_dirs.append(d)

    try:
        idx = 0
        for rel, _src, dst in to_copy:
            if dst.exists():
                bfile = stage_dir / f"{idx}_{dst.name}"
                shutil.copy2(dst, bfile)
                saved_originals.append((rel, bfile, dst))
                idx += 1
        for rel, dst in to_delete:
            if dst.exists():
                bfile = stage_dir / f"{idx}_{dst.name}"
                shutil.copy2(dst, bfile)
                saved_originals.append((rel, bfile, dst))
                idx += 1

        for rel, src, dst in to_copy:
            existed_before = dst.exists()
            _track_missing_parents(dst.parent)
            dst.parent.mkdir(parents=True, exist_ok=True)
            tmp_dst = dst.parent / f".{dst.name}.crsi_promote_{secrets.token_hex(4)}.tmp"
            try:
                shutil.copy2(src, tmp_dst)
                os.replace(tmp_dst, dst)
            except Exception:
                tmp_dst.unlink(missing_ok=True)
                raise
            if not existed_before:
                created_dests.append((rel, dst))
            promoted.append(rel)
        for rel, dst in to_delete:
            dst.unlink(missing_ok=True)
            promoted.append(rel)
    except Exception as orig_exc:
        rollback_failures: list[str] = []
        for rel, created_path in reversed(created_dests):
            try:
                created_path.unlink(missing_ok=True)
            except OSError:
                rollback_failures.append(rel)
        for rel, bfile, orig_dst in reversed(saved_originals):
            try:
                orig_dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(bfile, orig_dst)
            except OSError:
                rollback_failures.append(rel)
        for new_dir in reversed(created_dirs):
            try:
                if new_dir.is_dir() and not any(new_dir.iterdir()):
                    new_dir.rmdir()
            except OSError:
                pass
        if rollback_failures:
            preserve_stage_dir = True
            raise RollbackIncompleteError(rollback_failures, stage_dir, orig_exc) from orig_exc
        raise
    finally:
        if not preserve_stage_dir:
            shutil.rmtree(stage_dir, ignore_errors=True)
            try:
                if backup_root.is_dir() and not any(backup_root.iterdir()):
                    backup_root.rmdir()
            except OSError:
                pass
    return promoted


def evaluate_worktree_session(
    project_dir: str | Path, problem_id: str, model: str, rationale: str, predicted_outcome: str, *,
    context: str = "CRSI worktree cycle", allow_tie: bool = False, force_duplicate: bool = False,
    ledger_name: str = "sim_ledger.json", stack_tags: list[str] | None = None, gate: str = "auto",
    timeout: int | None = None, fast_timeout: int | None = None, global_log: bool = True,
    home_dir: str | Path | None = None, allow_eval_change: bool = False, force_promote: bool = False,
    verify_against_head_tests: bool = False, controller_dir: str | Path | None = None,
    legacy_eval: bool | None = None, trusted_exec: bool = False, sandbox: bool = False,
    session_name: str | None = None, auto_commit: bool = False,
) -> dict[str, Any]:
    """Evaluate candidate edits inside the active worktree, promote on Accepted or discard on Rejected."""
    root, norm = Path(project_dir).resolve(), normalize_worktree_session_name(session_name)
    state = _load_worktree_state(root, controller_dir=controller_dir, session_name=norm)
    exec_policy = _require_runnable_policy(root, trusted_exec=trusted_exec, sandbox=sandbox, inherited_mode=state.get("execution_mode"))
    wt_path = _require_owned_active_worktree(root, state["worktree_path"], state.get("session_id"))

    ledger_path = root / ledger_name
    before_manifest: dict[str, Any] = state.get("baseline_manifest") or {}
    after_manifest = _capture_manifest(wt_path)
    changes = _diff_manifest(before_manifest, after_manifest, ignored_rels=set())
    changed_files = sorted(set(changes["modified"] + changes["created"] + changes["deleted"]))
    target_display = ", ".join(changed_files[:10]) if changed_files else "(no files changed)"
    check_owned_paths_scope(norm, list(state.get("owned_paths") or []), changed_files)

    if not force_duplicate:
        dupes = check_duplicate_rejection(ledger_path, problem_id, rationale, target_display)
        if dupes:
            _cleanup_worktree_state(root, wt_path, expected_session_id=state.get("session_id"), raise_on_unowned=True, controller_dir=controller_dir, session_name=norm)
            ids = ", ".join(d["id"] for d in dupes)
            raise RuntimeError(f"Blocked by SIM guard: rationale overlaps prior Rejected attempt(s) [{ids}] for '{problem_id}'. Discarded worktree.")

    # Calculate diff line metrics between main baseline and worktree candidate
    total_added = 0
    total_removed = 0
    for rel in changed_files:
        before_file = root / rel
        after_file = wt_path / rel
        before_txt = before_file.read_text(encoding="utf-8", errors="replace") if before_file.is_file() else ""
        after_txt = after_file.read_text(encoding="utf-8", errors="replace") if after_file.is_file() else ""
        add_n, rem_n = _count_diff_lines(before_txt, after_txt)
        total_added += add_n
        total_removed += rem_n

    baseline_score = float(state["baseline_score"])
    baseline_exit_code = int(state.get("baseline_exit_code", 0))
    effective_gate = _resolve_gate(gate, allow_tie, baseline_score, baseline_exit_code)

    evaluator_hashes = state.get("evaluator_hashes")
    protected_test_hashes = state.get("protected_test_hashes")
    tampered_evals: list[str] = []
    tampered_tests: list[str] = []
    if not allow_eval_change and isinstance(evaluator_hashes, dict) and evaluator_hashes:
        tampered_evals = _check_evaluator_integrity(wt_path, evaluator_hashes, set())
    if not allow_eval_change and isinstance(protected_test_hashes, dict) and protected_test_hashes:
        tampered_tests = _check_evaluator_integrity(wt_path, protected_test_hashes, set())
    tampered = sorted(set(tampered_evals + tampered_tests))

    if tampered:
        tamper_list = ", ".join(tampered)
        block_tags: list[str] = []
        if tampered_evals:
            block_tags.append("evaluator_tampered")
        if tampered_tests:
            block_tags.append("test_tampered")
        _cleanup_worktree_state(root, wt_path, expected_session_id=state.get("session_id"), raise_on_unowned=True, controller_dir=controller_dir, session_name=norm)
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
                "observed_outcome": f"Evaluator/test integrity violation in worktree: {tamper_list}",
                "baseline_score": baseline_score,
                "candidate_score": 0.0,
                "verdict": "Rejected",
                "notes": f"Discarded worktree (integrity tampered: {tamper_list}). Pass --allow-eval-change if intentional.",
                "eval_duration_ms": 0,
                "gate": effective_gate,
                "reverted": True,
                "files_changed": len(changed_files),
                "lines_added": total_added,
                "lines_removed": total_removed,
                "failure_signatures": block_tags,
                "blocking_failures": block_tags,
            },
        )
        recorded = record_global_lesson(entry, home_dir=home_dir) if global_log else None
        return {
            "verdict": "Rejected",
            "gate": effective_gate,
            "reverted": True,
            "promoted_files": [],
            "changed_files": changed_files,
            "evaluator_tampered": tampered,
            "test_tampered": tampered_tests,
            "blocking_failures": block_tags,
            "baseline_score": baseline_score,
            "candidate_score": 0.0,
            "score_delta": entry["score_delta"],
            "global_lesson_recorded": recorded is not None,
            "sim_entry": entry,
        }

    # Optional Tier 1 fast eval + full eval (either directly in worktree or overlaid with immutable HEAD tests)
    eval_tier = "full"
    short_circuited = False
    fast_eval_cmd = state.get("fast_eval_cmd")
    verify_dir: Path | None = None
    eval_cwd = wt_path
    try:
        if verify_against_head_tests:
            head_sha = str(state.get("head_sha") or "HEAD")
            trusted_closure: set[str] = set()
            if isinstance(evaluator_hashes, dict):
                trusted_closure.update(evaluator_hashes.keys())
            if isinstance(protected_test_hashes, dict):
                trusted_closure.update(protected_test_hashes.keys())
            verify_dir = _stage_head_tests_verification_dir(
                root,
                wt_path,
                head_sha,
                trusted_paths=trusted_closure,
            )
            eval_cwd = verify_dir
        eff_legacy = bool(state.get("legacy_eval", False)) if legacy_eval is None else bool(legacy_eval)
        eff_mode = exec_policy["execution_mode"]
        if isinstance(fast_eval_cmd, str) and fast_eval_cmd.strip():
            eff_fast_timeout = fast_timeout if fast_timeout is not None else int(state.get("fast_timeout", DEFAULT_FAST_TIMEOUT_SECONDS))
            fast_res = run_evaluator(fast_eval_cmd, eval_cwd, timeout=eff_fast_timeout, legacy_eval=eff_legacy, execution_mode=eff_mode)
            if _fast_eval_regressed(fast_res, state.get("fast_baseline_score"), state.get("fast_baseline_exit_code"), state.get("fast_baseline_blocking_failures")):
                eval_tier, short_circuited, candidate = "fast", True, fast_res
            else:
                eff_timeout = timeout if timeout is not None else int(state.get("timeout", DEFAULT_TIMEOUT_SECONDS))
                candidate = run_evaluator(state["eval_cmd"], eval_cwd, timeout=eff_timeout, legacy_eval=eff_legacy, execution_mode=eff_mode)
        else:
            eff_timeout = timeout if timeout is not None else int(state.get("timeout", DEFAULT_TIMEOUT_SECONDS))
            candidate = run_evaluator(state["eval_cmd"], eval_cwd, timeout=eff_timeout, legacy_eval=eff_legacy, execution_mode=eff_mode)
    finally:
        if verify_dir is not None:
            _rmtree_with_retry(verify_dir, attempts=4)

    if short_circuited:
        passed_gate = False
    else:
        improved = (
            candidate.score >= baseline_score
            if effective_gate == "no-regress"
            else candidate.score > baseline_score
        )
        passed_gate = improved and candidate.exit_code == 0 and not candidate.blocking_failures and candidate.passed is not False

    verdict = "Accepted" if passed_gate else "Rejected"
    promoted_files: list[str] = []
    if verdict == "Accepted":
        promoted_files = _promote_worktree_changes(root, wt_path, changes, state.get("main_manifest") or {}, force_promote=force_promote)
    _cleanup_worktree_state(root, wt_path, expected_session_id=state.get("session_id"), raise_on_unowned=True, controller_dir=controller_dir, session_name=norm)

    reverted = verdict == "Rejected"
    notes = (
        f"Discarded isolated worktree (gate={effective_gate}, tier={eval_tier}); main workspace untouched."
        if reverted
        else f"Promoted {len(promoted_files)} file(s) from isolated worktree (gate={effective_gate})."
    )
    entry = append_entry(
        ledger_path,
        {
            "problem_id": problem_id, "stack_tags": stack_tags or [], "model": model, "context": context,
            "target": target_display, "rationale": rationale, "predicted_outcome": predicted_outcome,
            "observed_outcome": candidate.summary, "baseline_score": baseline_score, "candidate_score": candidate.score,
            "verdict": verdict, "notes": notes, "eval_duration_ms": candidate.duration_ms, "eval_exit_code": candidate.exit_code,
            "gate": effective_gate, "reverted": reverted, "files_changed": len(changed_files),
            "lines_added": total_added, "lines_removed": total_removed,
            "failure_signatures": candidate.failure_signatures, "blocking_failures": candidate.blocking_failures,
        },
    )
    commit_info = scoped_auto_commit(root, promoted_files, str(entry["id"]), rationale, ledger_name=ledger_name, run_git_fn=_run_git) if (verdict == "Accepted" and auto_commit) else None
    try:
        from crsi_kit import memory_outcome
        _ret_ids = memory_outcome.read_recent_retrieval_ids(root)
        if _ret_ids:
            memory_outcome.record_verified_outcome(root, str(entry["id"]), _ret_ids, baseline_score, candidate.score, verdict, candidate.exit_code, source="crsi_run")
    except (OSError, ValueError):
        pass
    emit_event(
        root, "decision", verdict.lower(),
        f"{entry['id']} {verdict} (worktree, {baseline_score:.3f} -> {candidate.score:.3f}) for {problem_id}",
        status="accepted" if verdict == "Accepted" else "rejected",
        data={
            "id": entry["id"], "problem_id": problem_id, "verdict": verdict, "reverted": reverted, "session_name": norm,
            "eval_tier": eval_tier, "short_circuited": short_circuited, "promoted_files": promoted_files,
            **({"commit_sha": commit_info.get("commit_sha"), "auto_commit": commit_info} if commit_info is not None else {}), **exec_policy,
        },
    )
    recorded = record_global_lesson(entry, home_dir=home_dir) if global_log else None
    out: dict[str, Any] = {
        "verdict": verdict, "gate": effective_gate, "reverted": reverted, "session_name": norm, "eval_tier": eval_tier,
        "short_circuited": short_circuited, "promoted_files": promoted_files, "changed_files": changed_files,
        "evaluator_tampered": [], "unresolved_dynamic_dependencies": list(state.get("unresolved_dynamic_dependencies") or []),
        "blocking_failures": candidate.blocking_failures, "baseline_score": baseline_score, "candidate_score": candidate.score,
        "score_delta": entry["score_delta"], **exec_policy, "global_lesson_recorded": recorded is not None, "sim_entry": entry,
    }
    if commit_info is not None:
        out["auto_commit"], out["commit_sha"] = commit_info, commit_info.get("commit_sha")
    return out
bind_project_session_locks(globals(), ("create_worktree_session", "evaluate_worktree_session", "abort_worktree_session"))
