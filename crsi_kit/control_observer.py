"""Passive control observer schema and isolated append-only JSONL storage (Plan 5, Phase 5.1).

Zero-dependency Python 3.11+ stdlib module implementing:
- Pinned session metadata & dual-channel nullable telemetry (ADR 0002 §2.4, MEASUREMENT_PROTOCOL.md §4-5)
- Isolated append-only JSONL storage under $CRSI_HOME / $CRSI_OBSERVER_DIR / explicit output_dir
- Fail-closed validation and fail-loud corruption reporting (never silently drops malformed lines)
- Strict zero memory-layer reads invariant for Arm A (Zero-Memory Control)
"""

from __future__ import annotations

from contextlib import suppress
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import secrets
import sys
from typing import Any

from crsi_kit.sim_store import file_lock, resolve_home_dir, sanitize_text

OBSERVER_SCHEMA_VERSION = "1.0"
DEFAULT_PROTOCOL_VERSION = "1.0"
OBSERVER_DIR_ENV_VAR = "CRSI_OBSERVER_DIR"
CONTROL_MODE_ENV_VAR = "CRSI_CONTROL_MODE"
DEFAULT_OBSERVER_REL = Path(".crsi") / "observer"
DEFAULT_OBSERVER_FILENAME = "observer_runs.jsonl"
OBSERVER_LOCK_FILENAME = ".crsi_observer.lock"

VALID_ARMS = ("arm_a_control", "arm_b_fts5", "arm_c_full_crsi")
VALID_EVIDENCE_TIERS = (
    "mechanism_test",
    "dev_signal",
    "held_out_single_run",
    "held_out_repeated_runs",
    "paired_human_trial",
)
VALID_RUN_STATUSES = ("completed", "aborted", "timed_out", "rate_limited", "error")
VALID_RECORD_TYPES = ("run_summary", "command_event")
CANONICAL_MEMORY_FILENAMES = frozenset(
    {
        "sim_ledger.json",
        "SIM_LEDGER.md",
        "lessons.jsonl",
        "CONVERSATION_LOG.jsonl",
        "CONVERSATION_LOG.md",
        "gists.jsonl",
        "GIST_LOG.md",
        "learned_rules.json",
        "memory_index.db",
    }
)


class ObserverCorruptRecordError(ValueError):
    """Raised when an observer JSONL line is malformed JSON or fails schema validation."""

    def __init__(self, path: Path, line_number: int, detail: str) -> None:
        self.path = path
        self.line_number = line_number
        self.detail = detail
        super().__init__(f"Corrupt observer record at {path.name}:{line_number}: {detail}")


def _now_utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def generate_run_id() -> str:
    """Generate a unique observer run identifier."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"obs_{stamp}_{secrets.token_hex(4)}"


def _req_str(value: Any, field: str, allowed: tuple[str, ...] | None = None) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    cleaned = value.strip()
    if allowed is not None and cleaned not in allowed:
        raise ValueError(f"Invalid {field} '{cleaned}' (allowed: {allowed})")
    return cleaned


def _opt_str(value: Any, field: str, *, sanitize: bool = False) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a string or null")
    cleaned = sanitize_text(value) if sanitize else value.strip()
    return cleaned or None


def _req_bool(value: Any, field: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{field} must be a bool")
    return value


def _opt_bool(value: Any, field: str) -> bool | None:
    return None if value is None else _req_bool(value, field)


def _req_int(value: Any, field: str, *, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(f"{field} must be an integer >= {minimum}")
    return value


def _opt_int(value: Any, field: str) -> int | None:
    return None if value is None else _req_int(value, field, minimum=0)


def _opt_float(
    value: Any,
    field: str,
    *,
    minimum: float | None = 0.0,
    maximum: float | None = None,
) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field} must be a finite number or null")
    num = float(value)
    if not math.isfinite(num):
        raise ValueError(f"{field} must be finite (NaN/Infinity rejected)")
    if minimum is not None and num < minimum:
        raise ValueError(f"{field} must be >= {minimum}")
    if maximum is not None and num > maximum:
        raise ValueError(f"{field} must be <= {maximum}")
    return num


def compute_token_estimate_error(
    actual_total_tokens: int | None,
    estimated_tokens: int | None,
) -> float | None:
    """Compute relative estimation error strictly when actual_total_tokens > 0 and estimated_tokens is non-null."""
    if actual_total_tokens is None or estimated_tokens is None:
        return None
    if isinstance(actual_total_tokens, bool) or not isinstance(actual_total_tokens, int):
        raise ValueError("actual_total_tokens must be an int or null")
    if isinstance(estimated_tokens, bool) or not isinstance(estimated_tokens, int):
        raise ValueError("estimated_tokens must be an int or null")
    if actual_total_tokens <= 0:
        return None
    return round((estimated_tokens - actual_total_tokens) / actual_total_tokens, 6)


def resolve_observer_dir(
    output_dir: str | Path | None = None,
    *,
    home_dir: str | Path | None = None,
) -> Path:
    """Resolve isolated observer directory (`output_dir > $CRSI_OBSERVER_DIR > $CRSI_HOME/.crsi/observer`)."""
    if output_dir is not None and str(output_dir).strip():
        return Path(str(output_dir).strip()).expanduser().resolve()
    env_dir = os.environ.get(OBSERVER_DIR_ENV_VAR, "").strip()
    if env_dir:
        return Path(env_dir).expanduser().resolve()
    return (resolve_home_dir(home_dir) / DEFAULT_OBSERVER_REL).resolve()


def observer_log_path(
    output_dir: str | Path | None = None,
    *,
    home_dir: str | Path | None = None,
    filename: str = DEFAULT_OBSERVER_FILENAME,
) -> Path:
    """Return the validated append-only JSONL path inside the isolated observer directory."""
    clean_name = _req_str(filename, "filename")
    if "/" in clean_name or "\\" in clean_name or clean_name in {".", ".."} or ".." in clean_name:
        raise ValueError("filename must be a plain basename without directory separators or traversal")
    target = resolve_observer_dir(output_dir=output_dir, home_dir=home_dir) / clean_name
    if target.name in CANONICAL_MEMORY_FILENAMES:
        raise ValueError(
            f"Observer storage refuses canonical memory filename '{target.name}'; use an isolated observer JSONL file."
        )
    return target


def build_control_env(
    base_env: dict[str, str] | None = None,
    *,
    isolated_home: str | Path,
    output_dir: str | Path | None = None,
) -> dict[str, str]:
    """Build an isolated subprocess environment for Arm A (Zero-Memory Control) runs."""
    home_path = Path(isolated_home).expanduser().resolve()
    obs_dir = (
        Path(output_dir).expanduser().resolve()
        if output_dir is not None and str(output_dir).strip()
        else (home_path / DEFAULT_OBSERVER_REL).resolve()
    )
    env = dict(os.environ if base_env is None else base_env)
    env["CRSI_HOME"] = str(home_path)
    env["CRSI_CONTROLLER_DIR"] = str((home_path / ".crsi" / "controller").resolve())
    env[OBSERVER_DIR_ENV_VAR] = str(obs_dir)
    env[CONTROL_MODE_ENV_VAR] = "1"
    return env


def validate_observer_record(record: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalize a passive observer record fail-closed."""
    if not isinstance(record, dict):
        raise ValueError("observer record must be a JSON object")

    schema_version = _req_str(record.get("schema_version"), "schema_version")
    if schema_version != OBSERVER_SCHEMA_VERSION:
        raise ValueError(f"Unsupported schema_version '{schema_version}' (expected '{OBSERVER_SCHEMA_VERSION}')")

    record_type = _req_str(record.get("record_type"), "record_type", VALID_RECORD_TYPES)
    arm = _req_str(record.get("arm"), "arm", VALID_ARMS)
    evidence_tier = _req_str(record.get("evidence_tier"), "evidence_tier", VALID_EVIDENCE_TIERS)
    status = _req_str(record.get("status"), "status", VALID_RUN_STATUSES)

    exclusion_reason = _opt_str(record.get("exclusion_reason"), "exclusion_reason", sanitize=True)
    if status != "completed" and not exclusion_reason:
        raise ValueError("exclusion_reason is required when status is not 'completed'")

    memory_reads_disabled = _req_bool(record.get("memory_reads_disabled"), "memory_reads_disabled")
    memory_reads_count = _req_int(record.get("memory_reads_count"), "memory_reads_count", minimum=0)
    if arm == "arm_a_control" and (not memory_reads_disabled or memory_reads_count != 0):
        raise ValueError("arm_a_control requires memory_reads_disabled=True and memory_reads_count=0")

    actual_in = _opt_int(record.get("actual_input_tokens"), "actual_input_tokens")
    actual_out = _opt_int(record.get("actual_output_tokens"), "actual_output_tokens")
    actual_total = _opt_int(record.get("actual_total_tokens"), "actual_total_tokens")
    actual_alias = _opt_int(record.get("actual_tokens"), "actual_tokens")

    if actual_total is None and actual_alias is not None:
        actual_total = actual_alias
    elif actual_alias is None and actual_total is not None:
        actual_alias = actual_total
    elif actual_total is not None and actual_alias is not None and actual_total != actual_alias:
        raise ValueError("actual_tokens must match actual_total_tokens when both are provided")
    if actual_total is None and actual_in is not None and actual_out is not None:
        actual_total = actual_in + actual_out
        actual_alias = actual_total

    actual_cost_usd = _opt_float(record.get("actual_cost_usd"), "actual_cost_usd")
    estimated_tokens = _opt_int(record.get("estimated_tokens"), "estimated_tokens")
    supplied_err = _opt_float(record.get("token_estimate_error"), "token_estimate_error", minimum=None)
    expected_err = compute_token_estimate_error(actual_total, estimated_tokens)
    if supplied_err is not None:
        if expected_err is None:
            raise ValueError(
                "token_estimate_error must be null unless actual_total_tokens > 0 and estimated_tokens is non-null"
            )
        if abs(supplied_err - expected_err) > 1e-5:
            raise ValueError(f"token_estimate_error={supplied_err} does not match expected {expected_err}")
        token_estimate_error = supplied_err
    else:
        token_estimate_error = expected_err

    raw_persisted = _req_bool(record.get("raw_stdout_stderr_persisted"), "raw_stdout_stderr_persisted")
    raw_stdout = record.get("raw_stdout")
    raw_stderr = record.get("raw_stderr")
    if (raw_stdout is not None and not isinstance(raw_stdout, str)) or (raw_stderr is not None and not isinstance(raw_stderr, str)):
        raise ValueError("raw_stdout and raw_stderr must be strings or null")
    if not raw_persisted and (raw_stdout is not None or raw_stderr is not None):
        raise ValueError("raw_stdout/raw_stderr must be null when raw_stdout_stderr_persisted is False")

    out: dict[str, Any] = {
        "schema_version": schema_version,
        "record_type": record_type,
        "run_id": _req_str(record.get("run_id"), "run_id"),
        "batch_id": _req_str(record.get("batch_id"), "batch_id"),
        "task_id": _req_str(record.get("task_id"), "task_id"),
        "attempt_index": _req_int(record.get("attempt_index"), "attempt_index", minimum=1),
        "arm": arm,
        "protocol_version": _req_str(record.get("protocol_version"), "protocol_version"),
        "evidence_tier": evidence_tier,
        "provider": _opt_str(record.get("provider"), "provider"),
        "model_id": _opt_str(record.get("model_id"), "model_id"),
        "model_version": _opt_str(record.get("model_version"), "model_version"),
        "repo_commit_sha": _req_str(record.get("repo_commit_sha"), "repo_commit_sha"),
        "os_platform": _req_str(record.get("os_platform"), "os_platform"),
        "python_version": _req_str(record.get("python_version"), "python_version"),
        "started_at_utc": _req_str(record.get("started_at_utc"), "started_at_utc"),
        "finished_at_utc": _opt_str(record.get("finished_at_utc"), "finished_at_utc"),
        "status": status,
        "exclusion_reason": exclusion_reason,
        "verified_passed": _opt_bool(record.get("verified_passed"), "verified_passed"),
        "verified_score": _opt_float(record.get("verified_score"), "verified_score", maximum=1.0),
        "wall_time_sec": _opt_float(record.get("wall_time_sec"), "wall_time_sec"),
        "command_count": _req_int(record.get("command_count"), "command_count", minimum=0),
        "repeat_error_count": _req_int(record.get("repeat_error_count"), "repeat_error_count", minimum=0),
        "unreverted_regression": _opt_bool(record.get("unreverted_regression"), "unreverted_regression"),
        "diff_files_changed": _opt_int(record.get("diff_files_changed"), "diff_files_changed"),
        "diff_lines_added": _opt_int(record.get("diff_lines_added"), "diff_lines_added"),
        "diff_lines_deleted": _opt_int(record.get("diff_lines_deleted"), "diff_lines_deleted"),
        "actual_input_tokens": actual_in,
        "actual_output_tokens": actual_out,
        "actual_total_tokens": actual_total,
        "actual_tokens": actual_alias,
        "actual_cost_usd": actual_cost_usd,
        "estimated_tokens": estimated_tokens,
        "token_estimate_error": token_estimate_error,
        "raw_stdout_stderr_persisted": raw_persisted,
        "memory_reads_disabled": memory_reads_disabled,
        "memory_reads_count": memory_reads_count,
    }
    if record_type == "command_event":
        argv_val = record.get("command_argv")
        if argv_val is not None:
            if not isinstance(argv_val, list) or not all(isinstance(a, str) and a.strip() for a in argv_val):
                raise ValueError("command_argv must be a list of non-empty strings or null")
            argv_val = [sanitize_text(a) for a in argv_val]
        exit_val = record.get("exit_code")
        if exit_val is not None and (isinstance(exit_val, bool) or not isinstance(exit_val, int)):
            raise ValueError("exit_code must be an integer or null")
        out.update(
            {
                "command_argv": argv_val,
                "exit_code": exit_val,
                "duration_sec": _opt_float(record.get("duration_sec"), "duration_sec"),
                "timed_out": _opt_bool(record.get("timed_out"), "timed_out"),
                "failure_signature": _opt_str(record.get("failure_signature"), "failure_signature", sanitize=True),
                "stdout_bytes": _opt_int(record.get("stdout_bytes"), "stdout_bytes"),
                "stderr_bytes": _opt_int(record.get("stderr_bytes"), "stderr_bytes"),
                "raw_stdout": raw_stdout if raw_persisted else None,
                "raw_stderr": raw_stderr if raw_persisted else None,
            }
        )
    return out


def build_observer_record(
    *,
    batch_id: str,
    task_id: str,
    attempt_index: int,
    arm: str,
    repo_commit_sha: str,
    evidence_tier: str = "mechanism_test",
    protocol_version: str = DEFAULT_PROTOCOL_VERSION,
    run_id: str | None = None,
    provider: str | None = None,
    model_id: str | None = None,
    model_version: str | None = None,
    started_at_utc: str | None = None,
    finished_at_utc: str | None = None,
    status: str = "completed",
    exclusion_reason: str | None = None,
    verified_passed: bool | None = None,
    verified_score: float | None = None,
    wall_time_sec: float | None = None,
    command_count: int = 0,
    repeat_error_count: int = 0,
    unreverted_regression: bool | None = None,
    diff_files_changed: int | None = None,
    diff_lines_added: int | None = None,
    diff_lines_deleted: int | None = None,
    actual_input_tokens: int | None = None,
    actual_output_tokens: int | None = None,
    actual_total_tokens: int | None = None,
    actual_tokens: int | None = None,
    actual_cost_usd: float | None = None,
    estimated_tokens: int | None = None,
    token_estimate_error: float | None = None,
    raw_stdout_stderr_persisted: bool = False,
    memory_reads_disabled: bool | None = None,
    memory_reads_count: int = 0,
) -> dict[str, Any]:
    """Construct and validate a passive observer `run_summary` record (unknown tokens/cost stay `None`)."""
    raw: dict[str, Any] = {
        "schema_version": OBSERVER_SCHEMA_VERSION,
        "record_type": "run_summary",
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
        "started_at_utc": started_at_utc or _now_utc_iso(),
        "finished_at_utc": finished_at_utc,
        "status": status,
        "exclusion_reason": exclusion_reason,
        "verified_passed": verified_passed,
        "verified_score": verified_score,
        "wall_time_sec": wall_time_sec,
        "command_count": command_count,
        "repeat_error_count": repeat_error_count,
        "unreverted_regression": unreverted_regression,
        "diff_files_changed": diff_files_changed,
        "diff_lines_added": diff_lines_added,
        "diff_lines_deleted": diff_lines_deleted,
        "actual_input_tokens": actual_input_tokens,
        "actual_output_tokens": actual_output_tokens,
        "actual_total_tokens": actual_total_tokens,
        "actual_tokens": actual_tokens,
        "actual_cost_usd": actual_cost_usd,
        "estimated_tokens": estimated_tokens,
        "token_estimate_error": token_estimate_error,
        "raw_stdout_stderr_persisted": raw_stdout_stderr_persisted,
        "memory_reads_disabled": (arm == "arm_a_control") if memory_reads_disabled is None else memory_reads_disabled,
        "memory_reads_count": memory_reads_count,
    }
    return validate_observer_record(raw)


def append_observer_record(
    record: dict[str, Any],
    *,
    output_dir: str | Path | None = None,
    home_dir: str | Path | None = None,
    filename: str = DEFAULT_OBSERVER_FILENAME,
) -> Path:
    """Validate and append a single observer record to an isolated append-only JSONL file."""
    validated = validate_observer_record(record)
    log_path = observer_log_path(output_dir=output_dir, home_dir=home_dir, filename=filename)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(validated, ensure_ascii=False, allow_nan=False) + "\n"
    with file_lock(log_path.with_name(OBSERVER_LOCK_FILENAME)):
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(line)
            fh.flush()
            with suppress(OSError):
                os.fsync(fh.fileno())
    return log_path


def load_observer_records(
    log_path: str | Path | None = None,
    *,
    output_dir: str | Path | None = None,
    home_dir: str | Path | None = None,
    filename: str = DEFAULT_OBSERVER_FILENAME,
) -> list[dict[str, Any]]:
    """Read and validate all records from an observer JSONL file (fail-loud on corrupt lines)."""
    target = (
        Path(log_path).expanduser().resolve()
        if log_path is not None
        else observer_log_path(output_dir=output_dir, home_dir=home_dir, filename=filename)
    )
    if not target.exists():
        return []
    records: list[dict[str, Any]] = []
    with target.open("r", encoding="utf-8") as fh:
        for line_number, raw_line in enumerate(fh, start=1):
            stripped = raw_line.strip()
            if not stripped:
                continue
            try:
                parsed = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise ObserverCorruptRecordError(target, line_number, f"invalid JSON: {exc.msg}") from exc
            try:
                records.append(validate_observer_record(parsed))
            except ValueError as exc:
                raise ObserverCorruptRecordError(target, line_number, str(exc)) from exc
    return records
