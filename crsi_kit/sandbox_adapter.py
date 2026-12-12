"""Single-purpose OS sandbox adapter, Win32 Job Object lifecycle, and bounded output capture.

Implements Plan 2 Phase 2.3 (docs/EXECUTION_THREAT_MODEL.md §6-§10):
- Deterministic Linux `bwrap` preflight probe (with CVE-2026-87766 warning if < 0.12.0)
- Linux `bwrap` command builder (minimal RO mounts, active venv RO bind ordering, no `--share-net`)
- Honest Windows Job Object lifecycle (`JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`, explicit failure logging)
- Deadlock-free bounded stdout/stderr capture (`MAX_EVAL_OUTPUT_BYTES = 4 MiB` default)
"""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import threading
from typing import Any, Callable, TextIO

MAX_EVAL_OUTPUT_BYTES = 4 * 1024 * 1024  # 4 MiB per stream (stdout/stderr independently)
MIN_RECOMMENDED_BWRAP_VERSION = (0, 12, 0)
DEFAULT_PROBE_TIMEOUT_SECONDS = 5
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS = 9
_READ_CHUNK_BYTES = 65536
_SYSTEM_RO_BINDS = ("/usr", "/bin", "/lib", "/lib64", "/etc/ld.so.cache", "/etc/alternatives")
_PROBE_RO_BINDS = ("/usr", "/bin", "/lib", "/lib64")
_VERSION_RE = re.compile(r"(\d+)\.(\d+)(?:\.(\d+))?")
_UNISOLATED_GUARANTEES = {
    "filesystem": False,
    "network": False,
    "env_scrub": False,
    "process_tree_kill": True,
    "timeout": True,
}


class SandboxUnavailableError(RuntimeError):
    """Raised when OS sandbox isolation is requested but cannot be verified (fail-closed)."""


@dataclass(frozen=True)
class SandboxProbeResult:
    """Deterministic result of probing OS sandbox availability."""

    available: bool
    backend: str | None = None
    version: tuple[int, int, int] | None = None
    bwrap_path: str | None = None
    warning: str | None = None
    reason: str | None = None
    isolation_guarantees: dict[str, bool] = field(default_factory=lambda: dict(_UNISOLATED_GUARANTEES))


@dataclass(frozen=True)
class BoundedCaptureResult:
    """Result of running a subprocess with deadlock-free bounded stdout/stderr capture."""

    stdout: str
    stderr: str
    stdout_truncated: bool
    stderr_truncated: bool
    stdout_bytes: int
    stderr_bytes: int
    timed_out: bool
    returncode: int | None


def parse_bwrap_version(version_output: str) -> tuple[int, int, int] | None:
    """Parse semantic version from `bwrap --version` output."""
    match = _VERSION_RE.search(str(version_output or ""))
    if not match:
        return None
    return (int(match.group(1)), int(match.group(2)), int(match.group(3)) if match.group(3) else 0)


def _format_bwrap_version_warning(version: tuple[int, int, int]) -> str:
    ver = f"{version[0]}.{version[1]}.{version[2]}"
    return (
        f"[crsi-run] WARNING: bubblewrap {ver} is older than 0.12.0 "
        "(see CVE-2026-87766); upgrade to bubblewrap >= 0.12.0 (LGPL-2.1-or-later)."
    )


def probe_sandbox(
    *,
    timeout: int = DEFAULT_PROBE_TIMEOUT_SECONDS,
    platform_name: str | None = None,
    os_name: str | None = None,
    which_fn: Callable[[str], str | None] = shutil.which,
    run_fn: Callable[..., subprocess.CompletedProcess[Any]] = subprocess.run,
    path_exists_fn: Callable[[str], bool] = os.path.exists,
) -> SandboxProbeResult:
    """Deterministically probe whether a verified V1 OS sandbox backend is usable."""
    eff_os = os.name if os_name is None else os_name
    eff_platform = sys.platform if platform_name is None else platform_name

    def _fail(reason: str, **extra: Any) -> SandboxProbeResult:
        return SandboxProbeResult(available=False, reason=reason, **extra)

    if eff_os == "nt" or eff_platform.startswith("win"):
        return _fail("Win32 Job Objects enforce process-tree/timeout limits only and do NOT isolate FS/net (no verified Windows OS sandbox backend in V1).")
    if not eff_platform.startswith("linux"):
        return _fail(f"No verified V1 OS sandbox backend on platform '{eff_platform}' (macOS sandbox-exec is deprecated and unsupported in V1).")
    bwrap_bin = which_fn("bwrap")
    if not bwrap_bin:
        return _fail("sandbox_unavailable: bwrap binary not found on PATH. Install bubblewrap >= 0.12.0 or pass --trusted-exec explicitly.")

    warning: str | None = None
    version: tuple[int, int, int] | None = None
    run_kw: dict[str, Any] = {"capture_output": True, "text": True, "encoding": "utf-8", "errors": "replace", "timeout": timeout, "check": False}
    try:
        ver_proc = run_fn([bwrap_bin, "--version"], **run_kw)
        version = parse_bwrap_version(f"{ver_proc.stdout or ''}\n{ver_proc.stderr or ''}")
        if version is not None and version < MIN_RECOMMENDED_BWRAP_VERSION:
            warning = _format_bwrap_version_warning(version)
    except (OSError, subprocess.SubprocessError):
        version = None

    true_bin = "/bin/true" if path_exists_fn("/bin/true") else "/usr/bin/true"
    probe_cmd = [bwrap_bin, "--unshare-all", "--die-with-parent", "--tmpfs", "/"]
    for sys_path in _PROBE_RO_BINDS:
        if path_exists_fn(sys_path):
            probe_cmd.extend(["--ro-bind", sys_path, sys_path])
    probe_cmd.extend(["--", true_bin])

    meta = {"bwrap_path": bwrap_bin, "version": version, "warning": warning}
    try:
        probe_proc = run_fn(probe_cmd, **run_kw)
    except subprocess.TimeoutExpired:
        return _fail(
            f"sandbox_unavailable: bwrap user-namespace preflight probe timed out after {timeout}s. "
            "Check kernel.unprivileged_userns_clone, AppArmor/seccomp policy, or pass --trusted-exec explicitly.",
            **meta,
        )
    except OSError as exc:
        return _fail(
            f"sandbox_unavailable: failed to execute bwrap preflight probe ({exc}). "
            "Verify bubblewrap installation or pass --trusted-exec explicitly.",
            **meta,
        )

    if probe_proc.returncode != 0:
        detail = (probe_proc.stderr or probe_proc.stdout or "").strip()
        detail_msg = f" stderr={detail!r}" if detail else ""
        return _fail(
            f"sandbox_unavailable: bwrap user-namespace capability probe failed (exit={probe_proc.returncode})."
            f"{detail_msg} Check kernel.unprivileged_userns_clone, AppArmor "
            "(kernel.apparmor_restrict_unprivileged_userns), or container seccomp policy; or pass --trusted-exec explicitly.",
            **meta,
        )

    return SandboxProbeResult(
        available=True, backend="bwrap", version=version, bwrap_path=bwrap_bin, warning=warning, reason=None,
        isolation_guarantees={"filesystem": True, "network": True, "env_scrub": True, "process_tree_kill": True, "timeout": True},
    )


def _is_subpath(child: str, parent: str) -> bool:
    c, p = child.rstrip("/"), parent.rstrip("/")
    return True if not p else (c == p or c.startswith(p + "/"))


def build_bwrap_command(
    argv: list[str],
    cwd: str | Path,
    *,
    bwrap_path: str | None = None,
    extra_env: dict[str, str] | None = None,
    sys_base_prefix: str | None = None,
    sys_prefix: str | None = None,
    path_exists_fn: Callable[[str], bool] = os.path.exists,
    which_fn: Callable[[str], str | None] = shutil.which,
) -> list[str]:
    """Build a minimal-privilege Linux `bwrap` argv command for an evaluator."""
    if not argv:
        raise ValueError("Evaluator argv cannot be empty.")
    bwrap_bin = bwrap_path or which_fn("bwrap")
    if not bwrap_bin:
        raise SandboxUnavailableError("sandbox_unavailable: bwrap binary not found on PATH.")

    cwd_str = str(cwd).rstrip("/") or "/"
    base_prefix = (sys.base_prefix if sys_base_prefix is None else sys_base_prefix).rstrip("/")
    prefix = (sys.prefix if sys_prefix is None else sys_prefix).rstrip("/")
    active_venv = prefix if (prefix and base_prefix and prefix != base_prefix) else None

    path_parts: list[str] = [f"{active_venv}/bin"] if active_venv else []
    in_cwd_dot_venv = f"{cwd_str}/.venv" if cwd_str != "/" else "/.venv"
    if path_exists_fn(in_cwd_dot_venv) and f"{in_cwd_dot_venv}/bin" not in path_parts:
        path_parts.append(f"{in_cwd_dot_venv}/bin")
    path_parts.extend(["/usr/bin", "/bin"])

    env_allowlist: dict[str, str] = {
        "PATH": ":".join(path_parts), "CI": "true", "PYTHONDONTWRITEBYTECODE": "1",
        "HOME": "/tmp", "TMPDIR": "/tmp", "LANG": "C.UTF-8",
    }
    for key, val in (extra_env or {}).items():
        if key:
            env_allowlist[str(key)] = str(val)

    cmd = [bwrap_bin, "--unshare-all", "--die-with-parent", "--new-session", "--clearenv"]
    for key, val in env_allowlist.items():
        cmd.extend(["--setenv", key, val])
    cmd.extend(["--tmpfs", "/", "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp"])

    bound_ro: set[str] = set()
    for sys_path in _SYSTEM_RO_BINDS:
        if path_exists_fn(sys_path) and sys_path not in bound_ro:
            cmd.extend(["--ro-bind", sys_path, sys_path])
            bound_ro.add(sys_path)
    for pre_path in (base_prefix, active_venv):
        if pre_path and not _is_subpath(pre_path, "/usr") and not _is_subpath(pre_path, cwd_str):
            if path_exists_fn(pre_path) and pre_path not in bound_ro:
                cmd.extend(["--ro-bind", pre_path, pre_path])
                bound_ro.add(pre_path)

    # Single read-write mount: target workspace / worktree
    cmd.extend(["--bind", cwd_str, cwd_str])

    # In-workspace venv RO binds MUST follow --bind <cwd> <cwd> so RW mount does not shadow RO protection.
    post_ro = [active_venv] if (active_venv and _is_subpath(active_venv, cwd_str) and active_venv != cwd_str) else []
    if in_cwd_dot_venv not in post_ro:
        post_ro.append(in_cwd_dot_venv)
    for ro_venv in post_ro:
        if path_exists_fn(ro_venv) and ro_venv not in bound_ro:
            cmd.extend(["--ro-bind", ro_venv, ro_venv])
            bound_ro.add(ro_venv)

    cmd.extend(["--chdir", cwd_str, "--", *argv])
    return cmd


def _build_win_extended_limit_info() -> Any:
    """Construct Win32 JOBOBJECT_EXTENDED_LIMIT_INFORMATION with KILL_ON_JOB_CLOSE."""
    import ctypes

    class _IO_COUNTERS(ctypes.Structure):
        _fields_ = [(n, ctypes.c_ulonglong) for n in (
            "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
            "ReadTransferCount", "WriteTransferCount", "OtherTransferCount",
        )]

    class _JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", ctypes.c_uint32), ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", ctypes.c_uint32),
            ("Affinity", ctypes.c_size_t), ("PriorityClass", ctypes.c_uint32), ("SchedulingClass", ctypes.c_uint32),
        ]

    class _JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", _JOBOBJECT_BASIC_LIMIT_INFORMATION), ("IoInfo", _IO_COUNTERS),
            ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    info = _JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
    info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    return info


class WindowsJobObject:
    """Honest Win32 Job Object lifecycle (process-tree termination only; NO FS/net isolation)."""

    def __init__(self, *, kernel32: Any = None, warn_stream: TextIO | None = None, os_name: str | None = None) -> None:
        self._os_name = os.name if os_name is None else os_name
        self._warn_stream = sys.stderr if warn_stream is None else warn_stream
        self._k32 = kernel32
        self.handle: Any = None
        self.limit_configured: bool = False
        self.assigned: bool = False
        self.assignment_error: str | None = None
        if self._os_name != "nt":
            return
        try:
            import ctypes

            k32 = self._k32 or ctypes.windll.kernel32
            self._k32 = k32
            k32.CreateJobObjectW.restype = ctypes.c_void_p
            self.handle = k32.CreateJobObjectW(None, None)
            if not self.handle:
                self._warn("CreateJobObjectW returned NULL; process-tree Job Object cleanup unavailable.")
                return
            info = _build_win_extended_limit_info()
            k32.SetInformationJobObject.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32]
            k32.SetInformationJobObject.restype = ctypes.c_int
            ok = bool(k32.SetInformationJobObject(
                self.handle, JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS, ctypes.byref(info), ctypes.sizeof(info)
            ))
            self.limit_configured = ok
            if not ok:
                self._warn(f"SetInformationJobObject(KILL_ON_JOB_CLOSE) failed (err={self._last_error()}).")
        except Exception as exc:  # noqa: BLE001
            self._warn(f"Failed to initialize Win32 Job Object: {exc}")
            self.handle = None

    def _last_error(self) -> int | None:
        try:
            return int(self._k32.GetLastError()) if self._k32 is not None else None
        except Exception:  # noqa: BLE001
            return None

    def _warn(self, message: str) -> None:
        _safe_call(lambda: print(f"[crsi-run] WARNING: {message}", file=self._warn_stream))

    def assign(self, proc: subprocess.Popen[Any]) -> bool:
        """Assign a spawned subprocess to the Job Object, logging explicitly on failure."""
        if not self.handle or self._os_name != "nt":
            return False
        try:
            import ctypes
            self._k32.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
            self._k32.AssignProcessToJobObject.restype = ctypes.c_int
            ok = bool(self._k32.AssignProcessToJobObject(self.handle, int(proc._handle)))  # noqa: SLF001
            self.assigned = ok
            if not ok:
                self.assignment_error = f"AssignProcessToJobObject failed (err={self._last_error()})"
                self._warn(f"{self.assignment_error}; child process tree may not be terminated atomically.")
            return ok
        except Exception as exc:  # noqa: BLE001
            self.assigned, self.assignment_error = False, f"AssignProcessToJobObject raised {exc}"
            self._warn(f"{self.assignment_error}; child process tree may not be terminated atomically.")
            return False

    def terminate(self, exit_code: int = 124) -> bool:
        """Terminate all processes in the Job Object."""
        if not self.handle or self._os_name != "nt":
            return False
        try:
            import ctypes
            self._k32.TerminateJobObject.argtypes = [ctypes.c_void_p, ctypes.c_uint]
            self._k32.TerminateJobObject.restype = ctypes.c_int
            return bool(self._k32.TerminateJobObject(self.handle, int(exit_code)))
        except Exception:  # noqa: BLE001
            return False

    def close(self) -> None:
        """Close the Job Object handle (also triggers KILL_ON_JOB_CLOSE if configured)."""
        if not self.handle or self._os_name != "nt":
            return
        handle, self.handle = self.handle, None
        try:
            import ctypes
            self._k32.CloseHandle.argtypes = [ctypes.c_void_p]
            self._k32.CloseHandle.restype = ctypes.c_int
            self._k32.CloseHandle(handle)
        except Exception:  # noqa: BLE001
            pass


def _safe_call(fn: Callable[[], Any]) -> None:
    try:
        fn()
    except Exception:  # noqa: BLE001
        pass


def terminate_process_tree(
    proc: subprocess.Popen[Any], *, win_job: WindowsJobObject | Any = None, job_assigned: bool = False
) -> None:
    """Terminate an evaluator subprocess and its entire child process tree cleanly."""
    if os.name == "nt":
        if win_job is not None and (job_assigned or getattr(win_job, "assigned", False)):
            if isinstance(win_job, WindowsJobObject):
                win_job.terminate(124)
            else:
                def _term_raw() -> None:
                    import ctypes
                    k32 = ctypes.windll.kernel32
                    k32.TerminateJobObject.argtypes = [ctypes.c_void_p, ctypes.c_uint]
                    k32.TerminateJobObject(win_job, 124)
                _safe_call(_term_raw)
        _safe_call(proc.kill)
    else:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except OSError:
            _safe_call(proc.kill)


def _drain_pipe_bounded(stream: Any, cap_bytes: int, result_slot: dict[str, Any]) -> None:
    """Read stream up to cap_bytes, then continue draining and discarding to EOF to prevent pipe deadlock."""
    buf, total_bytes, truncated = bytearray(), 0, False
    try:
        while stream is not None:
            chunk = stream.read(_READ_CHUNK_BYTES)
            if not chunk:
                break
            total_bytes += len(chunk)
            remaining = cap_bytes - len(buf)
            if remaining > 0:
                buf.extend(chunk[:remaining])
            if len(chunk) > remaining:
                truncated = True
    except OSError:
        pass
    finally:
        if stream is not None:
            _safe_call(stream.close)
        result_slot.update({"bytes": bytes(buf), "truncated": truncated, "total_bytes": total_bytes})


def run_bounded_capture(
    proc: subprocess.Popen[Any],
    *,
    timeout: int | float,
    max_output_bytes: int = MAX_EVAL_OUTPUT_BYTES,
    win_job: WindowsJobObject | Any = None,
    job_assigned: bool = False,
) -> BoundedCaptureResult:
    """Wait for proc with timeout while capturing stdout/stderr with deadlock-free byte caps."""
    cap = max(0, int(max_output_bytes))
    out_slot: dict[str, Any] = {"bytes": b"", "truncated": False, "total_bytes": 0}
    err_slot: dict[str, Any] = {"bytes": b"", "truncated": False, "total_bytes": 0}
    t_out = threading.Thread(target=_drain_pipe_bounded, args=(proc.stdout, cap, out_slot), daemon=True)
    t_err = threading.Thread(target=_drain_pipe_bounded, args=(proc.stderr, cap, err_slot), daemon=True)
    t_out.start()
    t_err.start()

    timed_out = False
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        terminate_process_tree(proc, win_job=win_job, job_assigned=job_assigned)
        _safe_call(lambda: proc.wait(timeout=2))

    join_timeout = 2.0 if timed_out else 5.0
    t_out.join(timeout=join_timeout)
    t_err.join(timeout=join_timeout)
    return BoundedCaptureResult(
        stdout=out_slot["bytes"].decode("utf-8", errors="replace"),
        stderr=err_slot["bytes"].decode("utf-8", errors="replace"),
        stdout_truncated=bool(out_slot["truncated"]), stderr_truncated=bool(err_slot["truncated"]),
        stdout_bytes=int(out_slot["total_bytes"]), stderr_bytes=int(err_slot["total_bytes"]),
        timed_out=timed_out, returncode=proc.returncode,
    )
