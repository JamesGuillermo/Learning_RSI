"""Non-interfering passive command wrapper (Plan 5, Phase 5.2).

Zero-dependency Python 3.11+ stdlib module implementing:
- Byte-exact stdout, stderr, and exit-code pass-through to the caller (`shell=False`)
- Monotonic timing, git diff stats (`None` when unavailable), and sanitized failure signatures
- Never persists raw stdout/stderr without explicit opt-in (`raw_stdout_stderr_persisted=False`)
- Strict Arm A control isolation (`CRSI_HOME`, `CRSI_CONTROLLER_DIR`, zero memory-layer reads)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import io
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
from typing import Any, BinaryIO, Sequence, TextIO

from crsi_kit.control_observer import (
    CONTROL_MODE_ENV_VAR,
    DEFAULT_OBSERVER_FILENAME,
    DEFAULT_PROTOCOL_VERSION,
    OBSERVER_DIR_ENV_VAR,
    OBSERVER_SCHEMA_VERSION,
    append_observer_record,
    build_control_env,
    generate_run_id,
    resolve_observer_dir,
)
from crsi_kit.error_signatures import (
    DEFAULT_SIGNATURE_MAX_LEN,
    extract_fingerprint_from_signature,
    normalize_error_signature,
)
from crsi_kit.sim_store import sanitize_text

DEFAULT_MAX_CAPTURE_BYTES = 65536
DEFAULT_GIT_TIMEOUT_SEC = 5.0
_CHUNK_SIZE = 4096


@dataclass(frozen=True)
class WrappedCommandResult:
    """Structured result returned by `run_observed_command`."""

    exit_code: int | None
    timed_out: bool
    duration_sec: float
    stdout_bytes: int
    stderr_bytes: int
    failure_signature: str | None
    diff_stats: dict[str, int | None]
    record: dict[str, Any]
    log_path: Path


def _now_utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _empty_diff_stats() -> dict[str, int | None]:
    return {"diff_files_changed": None, "diff_lines_added": None, "diff_lines_deleted": None}


def _git_run(args: list[str], cwd: Path, timeout_sec: float) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(args, cwd=str(cwd), capture_output=True, text=True, timeout=timeout_sec, shell=False)
    except (OSError, subprocess.TimeoutExpired):
        return None


def collect_git_diff_stats(
    cwd: str | Path | None = None,
    *,
    base_commit: str | None = None,
    timeout_sec: float = DEFAULT_GIT_TIMEOUT_SEC,
) -> dict[str, int | None]:
    """Compute git diff numstat counts (`None` for all fields when unavailable or outside git)."""
    work_dir = Path(cwd).expanduser().resolve() if cwd is not None else Path.cwd()
    if not work_dir.exists():
        return _empty_diff_stats()
    inside = _git_run(["git", "rev-parse", "--is-inside-work-tree"], work_dir, timeout_sec)
    if inside is None or inside.returncode != 0 or inside.stdout.strip().lower() != "true":
        return _empty_diff_stats()

    diff_cmd = ["git", "diff", "--numstat"]
    candidate_ref = (base_commit or "").strip()
    if candidate_ref:
        verify = _git_run(["git", "rev-parse", "--verify", f"{candidate_ref}^{{commit}}"], work_dir, timeout_sec)
        if verify is None:
            return _empty_diff_stats()
        if verify.returncode == 0:
            diff_cmd.append(candidate_ref)
    if len(diff_cmd) == 3:
        head_ok = _git_run(["git", "rev-parse", "--verify", "HEAD^{commit}"], work_dir, timeout_sec)
        if head_ok is None:
            return _empty_diff_stats()
        if head_ok.returncode == 0:
            diff_cmd.append("HEAD")

    proc = _git_run(diff_cmd, work_dir, timeout_sec)
    if proc is None or proc.returncode != 0:
        return _empty_diff_stats()

    files_changed = lines_added = lines_deleted = 0
    for line in proc.stdout.splitlines():
        parts = line.split("\t", 2)
        if len(parts) < 3 or not line.strip():
            continue
        files_changed += 1
        if parts[0].isdigit():
            lines_added += int(parts[0])
        if parts[1].isdigit():
            lines_deleted += int(parts[1])
    return {"diff_files_changed": files_changed, "diff_lines_added": lines_added, "diff_lines_deleted": lines_deleted}


def extract_failure_signature(
    stderr_bytes: bytes,
    stdout_bytes: bytes,
    exit_code: int | None,
    *,
    timed_out: bool = False,
    max_len: int = DEFAULT_SIGNATURE_MAX_LEN,
) -> str | None:
    """Extract a bounded, deterministic, privacy-sanitized failure signature (`None` on exit_code == 0)."""
    norm = normalize_error_signature(stderr_bytes, stdout_bytes, exit_code, timed_out=timed_out)
    return norm.compact_signature(max_len=max_len) if norm is not None else None


def _write_chunk(target: BinaryIO | TextIO | None, chunk: bytes) -> None:
    if target is None or not chunk:
        return
    buf = getattr(target, "buffer", None)
    if buf is not None:
        buf.write(chunk)
        buf.flush()
    elif isinstance(target, (io.BufferedIOBase, io.RawIOBase, io.BytesIO)) or "b" in str(getattr(target, "mode", "")):
        target.write(chunk)  # type: ignore[arg-type]
        target.flush()
    else:
        target.write(chunk.decode("utf-8", errors="replace"))  # type: ignore[arg-type]
        target.flush()


def _pump_pipe(pipe: BinaryIO, target: BinaryIO | TextIO | None, max_capture_bytes: int, out_state: dict[str, Any]) -> None:
    total = 0
    tail = bytearray()
    cap = max(0, max_capture_bytes)
    try:
        while chunk := pipe.read(_CHUNK_SIZE):
            total += len(chunk)
            _write_chunk(target, chunk)
            if cap > 0:
                tail.extend(chunk)
                if len(tail) > cap * 2:
                    del tail[:-cap]
    finally:
        try:
            pipe.close()
        except OSError:
            pass
    out_state["bytes"] = total
    out_state["tail"] = bytes(tail[-cap:]) if cap > 0 else b""


def run_observed_command(
    argv: Sequence[str],
    *,
    batch_id: str,
    task_id: str,
    attempt_index: int,
    arm: str,
    repo_commit_sha: str,
    run_id: str | None = None,
    command_index: int = 1,
    repeat_error_count: int = 0,
    prior_failure_fingerprints: set[str] | None = None,
    cwd: str | Path | None = None,
    env: dict[str, str] | None = None,
    timeout_sec: float | None = None,
    output_dir: str | Path | None = None,
    home_dir: str | Path | None = None,
    isolated_home: str | Path | None = None,
    filename: str = DEFAULT_OBSERVER_FILENAME,
    evidence_tier: str = "mechanism_test",
    protocol_version: str = DEFAULT_PROTOCOL_VERSION,
    provider: str | None = None,
    model_id: str | None = None,
    model_version: str | None = None,
    persist_raw_output: bool = False,
    max_capture_bytes: int = DEFAULT_MAX_CAPTURE_BYTES,
    forward_streams: bool = True,
    stdout_stream: BinaryIO | TextIO | None = None,
    stderr_stream: BinaryIO | TextIO | None = None,
    base_commit: str | None = None,
) -> WrappedCommandResult:
    """Execute `argv` (`shell=False`) with exact stdout/stderr/exit-code pass-through and passive JSONL logging."""
    if isinstance(argv, (str, bytes)) or not argv:
        raise ValueError("argv must be a non-empty sequence of string arguments (shell=False)")
    cmd_list = [str(a) for a in argv]
    if any(not a.strip() for a in cmd_list):
        raise ValueError("argv entries must be non-empty strings")

    obs_dir = resolve_observer_dir(output_dir=output_dir, home_dir=home_dir)
    if arm == "arm_a_control":
        iso_root = isolated_home if isolated_home is not None else home_dir
        if iso_root is not None:
            child_env: dict[str, str] | None = build_control_env(base_env=env, isolated_home=iso_root, output_dir=obs_dir)
        else:
            child_env = dict(os.environ if env is None else env)
            child_env[OBSERVER_DIR_ENV_VAR] = str(obs_dir)
            child_env[CONTROL_MODE_ENV_VAR] = "1"
    else:
        child_env = dict(env) if env is not None else None

    out_target = (sys.stdout if stdout_stream is None else stdout_stream) if forward_streams else None
    err_target = (sys.stderr if stderr_stream is None else stderr_stream) if forward_streams else None
    work_dir = Path(cwd).expanduser().resolve() if cwd is not None else None

    started_at = _now_utc_iso()
    t0 = time.monotonic()
    timed_out = False
    exit_code: int | None = None
    spawn_error: OSError | None = None
    out_state: dict[str, Any] = {"bytes": 0, "tail": b""}
    err_state: dict[str, Any] = {"bytes": 0, "tail": b""}

    try:
        proc = subprocess.Popen(
            cmd_list,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=str(work_dir) if work_dir is not None else None,
            env=child_env,
            shell=False,
        )
    except OSError as exc:
        spawn_error = exc
        duration_sec = round(max(0.0, time.monotonic() - t0), 6)
    else:
        assert proc.stdout is not None and proc.stderr is not None
        t_out = threading.Thread(target=_pump_pipe, args=(proc.stdout, out_target, max_capture_bytes, out_state), daemon=True)
        t_err = threading.Thread(target=_pump_pipe, args=(proc.stderr, err_target, max_capture_bytes, err_state), daemon=True)
        t_out.start()
        t_err.start()
        try:
            exit_code = proc.wait(timeout=timeout_sec)
        except subprocess.TimeoutExpired:
            timed_out = True
            proc.kill()
            try:
                proc.wait(timeout=5.0)
            except subprocess.TimeoutExpired:
                pass
        t_out.join(timeout=5.0)
        t_err.join(timeout=5.0)
        duration_sec = round(max(0.0, time.monotonic() - t0), 6)

    finished_at = _now_utc_iso()
    diff_stats = collect_git_diff_stats(work_dir, base_commit=base_commit or repo_commit_sha)

    if spawn_error is not None:
        status = "error"
        exclusion_reason: str | None = sanitize_text(f"{type(spawn_error).__name__}: {spawn_error}")
        failure_sig: str | None = extract_failure_signature(exclusion_reason.encode("utf-8", errors="replace"), b"", None)
    elif timed_out:
        status, exclusion_reason, failure_sig = "timed_out", "command_timed_out", "TIMEOUT"
    else:
        status, exclusion_reason = "completed", None
        failure_sig = extract_failure_signature(err_state["tail"], out_state["tail"], exit_code)

    effective_repeat_count = repeat_error_count
    if prior_failure_fingerprints is not None and failure_sig is not None:
        fp = extract_fingerprint_from_signature(failure_sig)
        if fp is not None:
            if fp in prior_failure_fingerprints:
                effective_repeat_count += 1
            else:
                prior_failure_fingerprints.add(fp)

    raw_persisted = bool(persist_raw_output)
    record: dict[str, Any] = {
        "schema_version": OBSERVER_SCHEMA_VERSION,
        "record_type": "command_event",
        "run_id": run_id or generate_run_id(),
        "batch_id": batch_id,
        "task_id": task_id,
        "attempt_index": attempt_index,
        "arm": arm,
        "protocol_version": protocol_version,
        "evidence_tier": evidence_tier,
        "provider": provider,
        "model_id": model_id,
        "model_version": model_version,
        "repo_commit_sha": repo_commit_sha,
        "os_platform": sys.platform,
        "python_version": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        "started_at_utc": started_at,
        "finished_at_utc": finished_at,
        "status": status,
        "exclusion_reason": exclusion_reason,
        "verified_passed": None,
        "verified_score": None,
        "wall_time_sec": duration_sec,
        "command_count": command_index,
        "repeat_error_count": effective_repeat_count,
        "unreverted_regression": None,
        "diff_files_changed": diff_stats["diff_files_changed"],
        "diff_lines_added": diff_stats["diff_lines_added"],
        "diff_lines_deleted": diff_stats["diff_lines_deleted"],
        "actual_input_tokens": None,
        "actual_output_tokens": None,
        "actual_total_tokens": None,
        "actual_tokens": None,
        "actual_cost_usd": None,
        "estimated_tokens": None,
        "token_estimate_error": None,
        "raw_stdout_stderr_persisted": raw_persisted,
        "memory_reads_disabled": arm == "arm_a_control",
        "memory_reads_count": 0,
        "command_argv": [sanitize_text(a) for a in cmd_list],
        "exit_code": exit_code,
        "duration_sec": duration_sec,
        "timed_out": timed_out,
        "failure_signature": failure_sig,
        "stdout_bytes": out_state["bytes"],
        "stderr_bytes": err_state["bytes"],
        "raw_stdout": out_state["tail"].decode("utf-8", errors="replace") if raw_persisted else None,
        "raw_stderr": err_state["tail"].decode("utf-8", errors="replace") if raw_persisted else None,
    }
    log_path = append_observer_record(record, output_dir=obs_dir, home_dir=home_dir, filename=filename)
    if spawn_error is not None:
        raise spawn_error
    return WrappedCommandResult(
        exit_code=exit_code,
        timed_out=timed_out,
        duration_sec=duration_sec,
        stdout_bytes=out_state["bytes"],
        stderr_bytes=err_state["bytes"],
        failure_signature=failure_sig,
        diff_stats=diff_stats,
        record=record,
        log_path=log_path,
    )


@dataclass
class CommandObserverSession:
    """Stateful passive wrapper session sharing pinned metadata across multiple commands."""

    batch_id: str
    task_id: str
    attempt_index: int
    arm: str
    repo_commit_sha: str
    run_id: str = field(default_factory=generate_run_id)
    output_dir: str | Path | None = None
    home_dir: str | Path | None = None
    isolated_home: str | Path | None = None
    filename: str = DEFAULT_OBSERVER_FILENAME
    evidence_tier: str = "mechanism_test"
    protocol_version: str = DEFAULT_PROTOCOL_VERSION
    provider: str | None = None
    model_id: str | None = None
    model_version: str | None = None
    persist_raw_output: bool = False
    max_capture_bytes: int = DEFAULT_MAX_CAPTURE_BYTES
    command_count: int = 0
    repeat_error_count: int = 0
    _seen_failure_fingerprints: set[str] = field(default_factory=set, init=False, repr=False)

    def run(
        self,
        argv: Sequence[str],
        *,
        cwd: str | Path | None = None,
        env: dict[str, str] | None = None,
        timeout_sec: float | None = None,
        forward_streams: bool = True,
        stdout_stream: BinaryIO | TextIO | None = None,
        stderr_stream: BinaryIO | TextIO | None = None,
        base_commit: str | None = None,
    ) -> WrappedCommandResult:
        """Execute a command under this session, increment `command_count`, and track repeat failures."""
        self.command_count += 1
        result = run_observed_command(
            argv,
            batch_id=self.batch_id,
            task_id=self.task_id,
            attempt_index=self.attempt_index,
            arm=self.arm,
            repo_commit_sha=self.repo_commit_sha,
            run_id=self.run_id,
            command_index=self.command_count,
            repeat_error_count=self.repeat_error_count,
            prior_failure_fingerprints=self._seen_failure_fingerprints,
            cwd=cwd,
            env=env,
            timeout_sec=timeout_sec,
            output_dir=self.output_dir,
            home_dir=self.home_dir,
            isolated_home=self.isolated_home,
            filename=self.filename,
            evidence_tier=self.evidence_tier,
            protocol_version=self.protocol_version,
            provider=self.provider,
            model_id=self.model_id,
            model_version=self.model_version,
            persist_raw_output=self.persist_raw_output,
            max_capture_bytes=self.max_capture_bytes,
            forward_streams=forward_streams,
            stdout_stream=stdout_stream,
            stderr_stream=stderr_stream,
            base_commit=base_commit,
        )
        self.repeat_error_count = int(result.record["repeat_error_count"])
        return result
