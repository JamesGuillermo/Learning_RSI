"""Deterministic per-project cross-process session locking with PID-aware diagnostics.

Serializes concurrent CRSI lifecycle operations (`snapshot_baseline`, `evaluate_and_select`,
`abort_snapshot`, `create_worktree_session`, `evaluate_worktree_session`,
`abort_worktree_session`) operating on the same project root while keeping independent
projects completely unblocked.

Lock location:
- `$CRSI_CONTROLLER_DIR/sessions/<repo_hash>/session.lock`
- Inherits `controller_dir` / `$CRSI_CONTROLLER_DIR` / `$CRSI_HOME` test isolation and
  never pollutes the project workspace or manifest.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from datetime import datetime
import functools
import inspect
import json
import os
from pathlib import Path
import re
import secrets
import socket
import threading
import time
from typing import Any, TypeVar

from crsi_kit.controller_store import StateTamperedError, _is_link_or_reparse, _repo_session_dir
from crsi_kit.sim_store import _is_pid_alive

SESSION_LOCK_FILENAME = "session.lock"
SESSION_LOCK_TIMEOUT_ENV = "CRSI_SESSION_LOCK_TIMEOUT"
DEFAULT_SESSION_LOCK_TIMEOUT = 15.0
DEFAULT_STALE_CORRUPT_SECONDS = 300.0

_F = TypeVar("_F", bound=Callable[..., Any])
_REENTRANT_GUARD = threading.Lock()
_REENTRANT_DEPTH: dict[tuple[int, int, str], int] = {}
_LEGACY_PID_RE = re.compile(r"\bpid=(\d+)\b")


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


@dataclass(frozen=True)
class SessionLockLease:
    """Active per-project session lock lease returned by `project_session_lock()`."""

    lock_path: Path
    project_root: Path
    operation: str
    pid: int
    token: str
    acquired_at: str
    reentrant: bool = False
    recovered_stale_lock: dict[str, Any] | None = None


class ProjectLockError(TimeoutError):
    """Raised when a per-project session lock cannot be acquired within timeout."""

    def __init__(
        self,
        *,
        project_root: str,
        lock_path: str,
        operation: str,
        waited_seconds: float,
        holder_pid: int | None = None,
        holder_operation: str | None = None,
        holder_acquired_at: str | None = None,
        holder_alive: bool | None = None,
        diagnostics: dict[str, Any] | None = None,
    ) -> None:
        self.project_root = project_root
        self.lock_path = lock_path
        self.operation = operation
        self.waited_seconds = round(float(waited_seconds), 3)
        self.holder_pid = holder_pid
        self.holder_operation = holder_operation
        self.holder_acquired_at = holder_acquired_at
        self.holder_alive = holder_alive
        self.diagnostics = dict(diagnostics or {})
        holder_desc = (
            f"pid={holder_pid} (alive={holder_alive}), operation={holder_operation!r}, acquired_at={holder_acquired_at!r}"
            if holder_pid is not None
            else "unparsed/initializing lock metadata"
        )
        msg = (
            f"Could not acquire CRSI session lock for '{project_root}' "
            f"(operation={operation!r}, waited {self.waited_seconds:.2f}s). "
            f"Active holder: {holder_desc}. "
            f"Lock file: {lock_path}. Wait for the other session to finish, or if the holder process "
            f"is no longer running, remove the stale lock file."
        )
        super().__init__(msg)


def session_lock_path(
    project_dir: str | Path,
    *,
    controller_dir: str | Path | None = None,
) -> Path:
    """Return the deterministic out-of-workspace session lock path for `project_dir`."""
    project_root = Path(project_dir).resolve()
    sdir = _repo_session_dir(project_root, controller_dir=controller_dir)
    if _is_link_or_reparse(sdir):
        raise StateTamperedError(f"Refusing to use symlink/junction session directory: {sdir}")
    lpath = sdir / SESSION_LOCK_FILENAME
    if _is_link_or_reparse(lpath):
        raise StateTamperedError(f"Refusing to use symlink/junction session lock file: {lpath}")
    return lpath


def _resolve_timeout(timeout: float | None) -> float:
    if timeout is not None:
        return max(0.05, float(timeout))
    raw = os.environ.get(SESSION_LOCK_TIMEOUT_ENV, "").strip()
    if raw:
        try:
            return max(0.05, float(raw))
        except ValueError:
            pass
    return DEFAULT_SESSION_LOCK_TIMEOUT


def _parse_lock_file(lpath: Path) -> tuple[dict[str, Any] | None, float | None]:
    try:
        mtime = lpath.stat().st_mtime
        raw = lpath.read_text(encoding="utf-8", errors="ignore").strip()
    except OSError:
        return None, None
    if not raw:
        return None, mtime
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            pid_val = parsed.get("pid")
            if isinstance(pid_val, int) and not isinstance(pid_val, bool):
                return parsed, mtime
    except json.JSONDecodeError:
        pass
    match = _LEGACY_PID_RE.search(raw)
    if match:
        try:
            return {"pid": int(match.group(1)), "operation": None, "acquired_at": None}, mtime
        except ValueError:
            pass
    return None, mtime


def inspect_project_session_lock(
    project_dir: str | Path,
    *,
    controller_dir: str | Path | None = None,
    stale_seconds: float = DEFAULT_STALE_CORRUPT_SECONDS,
) -> dict[str, Any]:
    """Inspect current per-project session lock state and stale diagnostics without mutating it."""
    project_root = Path(project_dir).resolve()
    lpath = session_lock_path(project_root, controller_dir=controller_dir)
    if not lpath.exists():
        return {
            "locked": False,
            "lock_path": str(lpath),
            "project_root": str(project_root),
            "pid": None,
            "operation": None,
            "acquired_at": None,
            "alive": None,
            "stale": False,
            "stale_reason": None,
            "age_seconds": None,
        }
    meta, mtime = _parse_lock_file(lpath)
    age = max(0.0, time.time() - mtime) if mtime is not None else None
    pid = meta.get("pid") if isinstance(meta, dict) else None
    alive = _is_pid_alive(pid) if isinstance(pid, int) else None
    stale = False
    stale_reason: str | None = None
    if isinstance(pid, int) and not alive:
        stale = True
        stale_reason = "dead_pid"
    elif pid is None and age is not None and age >= stale_seconds:
        stale = True
        stale_reason = "corrupt_expired"
    return {
        "locked": True,
        "lock_path": str(lpath),
        "project_root": str(project_root),
        "pid": pid,
        "operation": meta.get("operation") if isinstance(meta, dict) else None,
        "acquired_at": meta.get("acquired_at") if isinstance(meta, dict) else None,
        "alive": alive,
        "stale": stale,
        "stale_reason": stale_reason,
        "age_seconds": round(age, 3) if age is not None else None,
    }


def _try_reclaim_stale_lock(
    lpath: Path,
    stale_seconds: float,
) -> tuple[bool, dict[str, Any] | None, dict[str, Any] | None]:
    meta, mtime = _parse_lock_file(lpath)
    if meta is None and mtime is None:
        return True, None, None

    if isinstance(meta, dict) and isinstance(meta.get("pid"), int):
        owner_pid = int(meta["pid"])
        if not _is_pid_alive(owner_pid):
            with suppress(OSError):
                lpath.unlink(missing_ok=True)
            return (
                True,
                {
                    "pid": owner_pid,
                    "operation": meta.get("operation"),
                    "acquired_at": meta.get("acquired_at"),
                    "reason": "dead_pid",
                },
                None,
            )
        return False, None, {**meta, "alive": True}

    age = max(0.0, time.time() - mtime) if mtime is not None else 0.0
    if age >= stale_seconds:
        with suppress(OSError):
            lpath.unlink(missing_ok=True)
        return (
            True,
            {
                "pid": None,
                "operation": None,
                "acquired_at": None,
                "reason": "corrupt_expired",
                "age_seconds": round(age, 3),
            },
            None,
        )
    return False, None, {"pid": None, "operation": None, "acquired_at": None, "alive": None, "corrupt": True}


def _release_lock_file(lpath: Path, expected_token: str) -> None:
    for _ in range(8):
        try:
            meta, _ = _parse_lock_file(lpath)
            if isinstance(meta, dict) and meta.get("token") and meta.get("token") != expected_token:
                return
            lpath.unlink(missing_ok=True)
            return
        except PermissionError:
            time.sleep(0.01)
        except OSError:
            return


@contextmanager
def project_session_lock(
    project_dir: str | Path,
    *,
    operation: str = "session",
    controller_dir: str | Path | None = None,
    timeout: float | None = None,
    stale_seconds: float = DEFAULT_STALE_CORRUPT_SECONDS,
) -> Iterator[SessionLockLease]:
    """Acquire an exclusive per-project cross-process session lock with stale-lock diagnostics."""
    project_root = Path(project_dir).resolve()
    lpath = session_lock_path(project_root, controller_dir=controller_dir)
    re_key = (os.getpid(), threading.get_ident(), os.path.normcase(str(lpath)))

    with _REENTRANT_GUARD:
        current_depth = _REENTRANT_DEPTH.get(re_key, 0)
        if current_depth > 0:
            _REENTRANT_DEPTH[re_key] = current_depth + 1
            reentrant = True
        else:
            reentrant = False

    if reentrant:
        try:
            yield SessionLockLease(
                lock_path=lpath,
                project_root=project_root,
                operation=operation,
                pid=os.getpid(),
                token="",
                acquired_at=_now_iso(),
                reentrant=True,
                recovered_stale_lock=None,
            )
        finally:
            with _REENTRANT_GUARD:
                rem = _REENTRANT_DEPTH.get(re_key, 1) - 1
                if rem <= 0:
                    _REENTRANT_DEPTH.pop(re_key, None)
                else:
                    _REENTRANT_DEPTH[re_key] = rem
        return

    lpath.parent.mkdir(parents=True, exist_ok=True)
    eff_timeout = _resolve_timeout(timeout)
    started = time.monotonic()
    deadline = started + eff_timeout
    token = secrets.token_hex(12)
    acquired_at = _now_iso()
    pid = os.getpid()
    payload = (
        json.dumps(
            {
                "pid": pid,
                "operation": str(operation),
                "project_root": str(project_root),
                "acquired_at": acquired_at,
                "host": socket.gethostname(),
                "token": token,
            },
            sort_keys=True,
            ensure_ascii=True,
        )
        + "\n"
    ).encode("utf-8")

    nt_perm_retries = 0
    recovered_stale: dict[str, Any] | None = None
    last_holder: dict[str, Any] | None = None

    while True:
        try:
            fd = os.open(str(lpath), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            try:
                os.write(fd, payload)
                with suppress(OSError):
                    os.fsync(fd)
            finally:
                os.close(fd)
            break
        except PermissionError:
            if os.name == "nt" and nt_perm_retries < 25 and time.monotonic() < deadline:
                nt_perm_retries += 1
                time.sleep(0.01)
                continue
            raise
        except FileExistsError:
            reclaimed, stale_info, holder_info = _try_reclaim_stale_lock(lpath, stale_seconds)
            if holder_info is not None:
                last_holder = holder_info
            if reclaimed:
                if stale_info is not None:
                    recovered_stale = stale_info
                continue
            now = time.monotonic()
            if now >= deadline:
                holder = last_holder or {}
                raise ProjectLockError(
                    project_root=str(project_root),
                    lock_path=str(lpath),
                    operation=str(operation),
                    waited_seconds=now - started,
                    holder_pid=holder.get("pid"),
                    holder_operation=holder.get("operation"),
                    holder_acquired_at=holder.get("acquired_at"),
                    holder_alive=holder.get("alive"),
                    diagnostics=holder,
                )
            time.sleep(0.02)

    with _REENTRANT_GUARD:
        _REENTRANT_DEPTH[re_key] = 1
    try:
        yield SessionLockLease(
            lock_path=lpath,
            project_root=project_root,
            operation=str(operation),
            pid=pid,
            token=token,
            acquired_at=acquired_at,
            reentrant=False,
            recovered_stale_lock=recovered_stale,
        )
    finally:
        with _REENTRANT_GUARD:
            _REENTRANT_DEPTH.pop(re_key, None)
        _release_lock_file(lpath, expected_token=token)


def with_project_session_lock(operation: str) -> Callable[[_F], _F]:
    """Decorator acquiring `project_session_lock()` for functions accepting `(project_dir, ..., controller_dir=...)`."""

    def _decorator(fn: _F) -> _F:
        sig = inspect.signature(fn)

        @functools.wraps(fn)
        def _wrapped(*args: Any, **kwargs: Any) -> Any:
            bound = sig.bind_partial(*args, **kwargs)
            project_dir = bound.arguments.get("project_dir")
            if project_dir is None:
                return fn(*args, **kwargs)
            controller_dir = bound.arguments.get("controller_dir")
            with project_session_lock(project_dir, operation=operation, controller_dir=controller_dir):
                return fn(*args, **kwargs)

        return _wrapped  # type: ignore[return-value]

    return _decorator


def bind_project_session_locks(namespace: dict[str, Any], func_names: Iterable[str]) -> None:
    """Wrap named lifecycle functions in `namespace` with `with_project_session_lock(name)`."""
    for name in func_names:
        fn = namespace.get(name)
        if callable(fn):
            namespace[name] = with_project_session_lock(name)(fn)
