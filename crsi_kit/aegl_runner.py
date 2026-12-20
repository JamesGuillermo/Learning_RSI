"""3-Arm Paired Live-Agent Runner for AEGL (Ticket 2.1).

100% zero-dependency Python 3.11+ stdlib (`<= 450` lines):
- Orchestrates paired runs across `no_sim`, `current_sim`, and `sham_candidate`/`candidate`.
- Reuses `control_observer.py`, `trial_compare.py`, `sandbox_adapter.py`, and `sim_store.py`.
- Enforces seeded randomized arm order, pinned model + thinking effort (`EXCL_MODEL_UNPINNED`),
  per-arm isolated `CRSI_HOME` / `CRSI_CONTROLLER_DIR` / worktree / cache (host `~/.crsi/`
  untouched per RULE-0005), cross-arm canary breach detection (`EXCL_ISOLATION_BREACH`),
  <=1 transient retry for `EXCL_RATE_LIMIT`, strict `null` telemetry, and live JSONL streaming
  into `.crsi_aegl/runs.jsonl` matching `crsi_kit/aegl_feed.py`.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from contextlib import suppress
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import random
import secrets
import shutil
import subprocess
import tempfile
import time
from typing import Any

from crsi_kit.control_observer import (
    OBSERVER_DIR_ENV_VAR,
    build_control_env,
    build_observer_record,
    generate_run_id,
)
from crsi_kit.sandbox_adapter import MAX_EVAL_OUTPUT_BYTES, WindowsJobObject, run_bounded_capture
from crsi_kit.sim_store import file_lock, sanitize_text
from crsi_kit.trial_compare import MODEL_METADATA_FIELDS, extract_match_key

AEGL_RUNNER_SCHEMA = "crsi.aegl_run_record.v1"
AEGL_RUNNER_SCHEMA_VERSION = "1.0"
DEFAULT_PROTOCOL_VERSION = "aegl.prereg.v1.0"
DEFAULT_ARM_ORDER_SEED = 20261213
DEFAULT_TIMEOUT_SEC = 180.0
DEFAULT_MAX_RATE_LIMIT_RETRIES = 1
DEFAULT_AEGL_RUNS_FILENAME = "runs.jsonl"
DEFAULT_AEGL_LOCK_FILENAME = ".crsi_aegl_runs.lock"

AEGL_ARM_NO_SIM, AEGL_ARM_CURRENT_SIM = "no_sim", "current_sim"
AEGL_ARM_SHAM, AEGL_ARM_CANDIDATE = "sham_candidate", "candidate"
DEFAULT_AEGL_ARMS = (AEGL_ARM_NO_SIM, AEGL_ARM_CURRENT_SIM, AEGL_ARM_SHAM)
VALID_AEGL_ARMS = (AEGL_ARM_NO_SIM, AEGL_ARM_CURRENT_SIM, AEGL_ARM_SHAM, AEGL_ARM_CANDIDATE)

AEGL_TO_OBSERVER_ARM = {
    AEGL_ARM_NO_SIM: "arm_a_control", AEGL_ARM_CURRENT_SIM: "arm_b_fts5",
    AEGL_ARM_SHAM: "arm_c_full_crsi", AEGL_ARM_CANDIDATE: "arm_c_full_crsi",
}
AEGL_TO_OBSERVER_TIER = {
    "mechanism_test": "mechanism_test", "retrieval_diagnostic": "mechanism_test",
    "agent_dev_signal": "dev_signal", "dev_signal": "dev_signal",
    "independent_agent_qa": "held_out_repeated_runs", "held_out_agent_trial": "held_out_repeated_runs",
    "held_out_single_run": "held_out_single_run", "held_out_repeated_runs": "held_out_repeated_runs",
    "human_trial": "paired_human_trial", "paired_human_trial": "paired_human_trial",
}

EXCL_INFRA_TIMEOUT = "EXCL_INFRA_TIMEOUT"
EXCL_RATE_LIMIT = "EXCL_RATE_LIMIT"
EXCL_ENV_BROKEN = "EXCL_ENV_BROKEN"
EXCL_MODEL_UNPINNED = "EXCL_MODEL_UNPINNED"
EXCL_ISOLATION_BREACH = "EXCL_ISOLATION_BREACH"
EXCL_BUDGET_EXCEEDED = "EXCL_BUDGET_EXCEEDED"
VALID_EXCLUSION_CODES = (
    EXCL_INFRA_TIMEOUT, EXCL_RATE_LIMIT, EXCL_ENV_BROKEN,
    EXCL_MODEL_UNPINNED, EXCL_ISOLATION_BREACH, EXCL_BUDGET_EXCEEDED,
)
_STATUS_TO_OBSERVER = {
    "completed": "completed", "aborted": "aborted", "timed_out": "timed_out",
    "rate_limited": "rate_limited", "error": "error",
}
REQUIRED_MODEL_FIELDS = tuple(MODEL_METADATA_FIELDS) + ("thinking_effort",)


def _now_utc_iso() -> str: return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _opt_finite_num(value: Any, *, integer: bool = False) -> int | float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Expected finite number or null, got {type(value).__name__}")
    num = float(value)
    if not math.isfinite(num) or num < 0.0:
        raise ValueError("Numeric telemetry must be finite and >= 0 (or null)")
    return int(round(num)) if integer else round(num, 6)


def _git_head_sha(project_dir: Path) -> str:
    try:
        proc = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(project_dir), capture_output=True, text=True, timeout=5, check=False)
        return proc.stdout.strip() if proc.returncode == 0 and proc.stdout.strip() else "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def snapshot_dir_digest(path: Path) -> str | None:
    """Compute a deterministic SHA-256 digest of a directory tree (None if absent)."""
    if not path.exists():
        return None
    h = hashlib.sha256()
    if path.is_file():
        return hashlib.sha256(path.read_bytes()).hexdigest()
    for item in sorted(path.rglob("*"), key=lambda p: p.relative_to(path).as_posix()):
        h.update(item.relative_to(path).as_posix().encode("utf-8"))
        if item.is_file():
            try:
                h.update(item.read_bytes())
            except OSError:
                h.update(b"<unreadable>")
    return h.hexdigest()


def plan_arm_order(
    task_id: str, attempt_index: int, arms: Sequence[str] = DEFAULT_AEGL_ARMS, *, seed: int = DEFAULT_ARM_ORDER_SEED
) -> tuple[str, ...]:
    """Return a deterministic seeded permutation of arms for `(task_id, attempt_index)`."""
    arm_list = list(arms)
    for arm in arm_list:
        if arm not in VALID_AEGL_ARMS:
            raise ValueError(f"Unknown AEGL arm {arm!r}; allowed={VALID_AEGL_ARMS}")
    digest = hashlib.sha256(f"{seed}:{task_id}:{attempt_index}".encode("utf-8")).digest()
    random.Random(int.from_bytes(digest[:8], "big")).shuffle(arm_list)
    return tuple(arm_list)


def validate_model_pin(
    model_meta: Mapping[str, Any] | None, *, require_pinned_model: bool = True
) -> tuple[dict[str, str | None], list[str]]:
    """Validate pinned model metadata (`provider`, `model_id`, `model_version`, `thinking_effort`)."""
    raw = model_meta or {}
    cleaned, missing = {}, []
    for field in REQUIRED_MODEL_FIELDS:
        val = raw.get(field)
        sval = val.strip() if isinstance(val, str) else ""
        cleaned[field] = sval or None
        if require_pinned_model and not sval:
            missing.append(field)
    return cleaned, missing


def load_manifest_tasks(
    manifest_path: str | Path, *, split: str = "dev", task_ids: Sequence[str] | None = None
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Load frozen benchmark manifest metadata and filtered tasks for `split`."""
    mpath = Path(manifest_path).resolve()
    data = json.loads(mpath.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("tasks"), list):
        raise ValueError(f"Invalid manifest format: {mpath}")
    wanted = {t.strip() for t in (task_ids or ()) if t and t.strip()}
    tasks = [
        item for item in data["tasks"]
        if isinstance(item, dict) and (split == "all" or item.get("split") == split) and (not wanted or item.get("task_id") in wanted)
    ]
    if not tasks:
        raise ValueError(f"No tasks matched split={split!r} filter={sorted(wanted)} in {mpath.name}")
    meta = {
        "manifest_id": str(data.get("manifest_id") or "").strip() or mpath.stem,
        "manifest_version": str(data.get("manifest_version") or data.get("version") or "0").strip(),
        "manifest_sha256": hashlib.sha256(mpath.read_bytes()).hexdigest(),
        "manifest_dir": mpath.parent,
    }
    return meta, tasks


def _append_aegl_record(out_dir: Path, record: dict[str, Any]) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    log_path = out_dir / DEFAULT_AEGL_RUNS_FILENAME
    line = json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n"
    with file_lock(out_dir / DEFAULT_AEGL_LOCK_FILENAME):
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(line)
            fh.flush()
            with suppress(OSError):
                os.fsync(fh.fileno())
    return log_path


def _prepare_arm_workspace(
    sandbox_root: Path, manifest_dir: Path, task: Mapping[str, Any], *, arm: str, attempt_index: int, canary_token: str
) -> tuple[Path, Path, dict[str, str]]:
    arm_root = sandbox_root / f"{task['task_id']}_a{attempt_index}_{arm}_{secrets.token_hex(3)}"
    arm_home, arm_obs, arm_cache, arm_tmp, arm_wt = (arm_root / n for n in ("home", "observer", "cache", "tmp", "worktree"))
    for d in (arm_home, arm_obs, arm_cache, arm_tmp, arm_wt):
        d.mkdir(parents=True, exist_ok=True)
    if isinstance(task.get("starter_dir"), str) and (manifest_dir / task["starter_dir"]).is_dir():
        shutil.copytree(manifest_dir / task["starter_dir"], arm_wt, dirs_exist_ok=True)
    if isinstance(task.get("test_path"), str) and (manifest_dir / task["test_path"]).is_file():
        t_src = manifest_dir / task["test_path"]
        shutil.copy2(t_src, arm_wt / t_src.name)
    base_env = {k: v for k, v in os.environ.items() if k not in {"CRSI_HOME", "CRSI_CONTROLLER_DIR", OBSERVER_DIR_ENV_VAR}}
    env = build_control_env(base_env=base_env, isolated_home=arm_home, output_dir=arm_obs)
    env["XDG_CACHE_HOME"] = str(arm_cache)
    env["TMPDIR"] = env["TEMP"] = env["TMP"] = str(arm_tmp)
    env["CRSI_ARM"], env["CRSI_TASK_ID"], env["CRSI_ATTEMPT_INDEX"] = arm, str(task["task_id"]), str(attempt_index)
    env["CRSI_MEMORY_READS_DISABLED"] = "1" if arm == AEGL_ARM_NO_SIM else "0"
    (arm_home / ".crsi_canary").write_text(canary_token, encoding="utf-8")
    return arm_root, arm_wt, env


def _detect_canary_breach(text_blobs: Sequence[str], other_canaries: Mapping[str, str]) -> bool:
    haystack = "\n".join(b for b in text_blobs if b)
    return bool(other_canaries) and any(tok and tok in haystack for tok in other_canaries.values())


def _default_noop_executor(ctx: dict[str, Any]) -> dict[str, Any]:
    """Safe offline default executor for dry-run / isolation checks (zero cloud calls)."""
    return {
        "run_status": "completed", "verified_passed": None, "wall_time_sec": 0.0,
        "command_count": 0, "repeat_error_count": 0, "unreverted_regression": False,
        "actual_input_tokens": None, "actual_output_tokens": None, "actual_total_tokens": None,
        "actual_tokens": None, "actual_cost_usd": None, "estimated_tokens": None,
        "memory_reads_count": 0, "stdout": f"noop:{ctx['arm']}:{ctx['task_id']}",
    }


def _execute_command(cmd: Sequence[str], cwd: Path, env: dict[str, str], timeout_sec: float) -> dict[str, Any]:
    start = time.monotonic()
    win_job = WindowsJobObject() if os.name == "nt" else None
    try:
        proc = subprocess.Popen(
            list(cmd), cwd=str(cwd), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            shell=False, start_new_session=(os.name != "nt"),
        )
        assigned = bool(win_job.assign(proc)) if win_job is not None else False
        cap = run_bounded_capture(proc, timeout=timeout_sec, max_output_bytes=MAX_EVAL_OUTPUT_BYTES, win_job=win_job, job_assigned=assigned)
        elapsed = round(time.monotonic() - start, 4)
        if cap.timed_out:
            return {"run_status": "timed_out", "exclusion_code": EXCL_INFRA_TIMEOUT, "wall_time_sec": elapsed, "stdout": cap.stdout, "stderr": cap.stderr}
        return {"run_status": "completed" if cap.returncode == 0 else "error", "verified_passed": cap.returncode == 0, "wall_time_sec": elapsed, "command_count": 1, "stdout": cap.stdout, "stderr": cap.stderr}
    finally:
        if win_job is not None:
            win_job.close()


def _build_stream_record(
    *, batch_id: str, task: Mapping[str, Any], attempt_index: int, arm: str, arm_order_index: int,
    arm_order_seed: int, model_pin: Mapping[str, str | None], repo_commit_sha: str, protocol_version: str,
    evidence_tier: str, manifest_meta: Mapping[str, Any], raw: Mapping[str, Any], started_at: str, canary_detected: bool,
) -> dict[str, Any]:
    run_status = str(raw.get("run_status") or "completed").strip().lower()
    run_status = run_status if run_status in _STATUS_TO_OBSERVER else "error"
    excl_code = str(raw.get("exclusion_code") or "").strip() or None
    run_status = {EXCL_INFRA_TIMEOUT: "timed_out", EXCL_RATE_LIMIT: "rate_limited"}.get(excl_code or "", run_status)
    if excl_code and excl_code not in {EXCL_INFRA_TIMEOUT, EXCL_RATE_LIMIT} and run_status == "completed":
        run_status = "error"
    obs_status = _STATUS_TO_OBSERVER[run_status]
    obs_excl = excl_code or (f"status_{obs_status}" if obs_status != "completed" else None)
    act_in, act_out = _opt_finite_num(raw.get("actual_input_tokens"), integer=True), _opt_finite_num(raw.get("actual_output_tokens"), integer=True)
    act_tot, act_tok = _opt_finite_num(raw.get("actual_total_tokens"), integer=True), _opt_finite_num(raw.get("actual_tokens"), integer=True)
    act_tot = act_tok if act_tot is None else act_tot
    act_tok = act_tot if act_tok is None else act_tok
    act_cost = _opt_finite_num(raw.get("actual_cost_usd"), integer=False)
    est_tok = _opt_finite_num(raw.get("estimated_tokens"), integer=True)
    wall_s = _opt_finite_num(raw.get("wall_time_sec"), integer=False)
    mem_disabled = arm == AEGL_ARM_NO_SIM
    mem_count = 0 if mem_disabled else int(_opt_finite_num(raw.get("memory_reads_count", 0), integer=True) or 0)
    obs_arm = AEGL_TO_OBSERVER_ARM[arm]
    obs_tier = AEGL_TO_OBSERVER_TIER.get(evidence_tier, "mechanism_test")
    obs_rec = build_observer_record(
        batch_id=batch_id, task_id=str(task["task_id"]), attempt_index=attempt_index, arm=obs_arm,
        repo_commit_sha=repo_commit_sha, evidence_tier=obs_tier, protocol_version=protocol_version,
        run_id=str(raw.get("run_id") or generate_run_id()), provider=model_pin.get("provider"),
        model_id=model_pin.get("model_id"), model_version=model_pin.get("model_version"),
        started_at_utc=started_at, finished_at_utc=_now_utc_iso(), status=obs_status, exclusion_reason=obs_excl,
        verified_passed=raw.get("verified_passed") if isinstance(raw.get("verified_passed"), bool) else None,
        verified_score=_opt_finite_num(raw.get("verified_score"), integer=False), wall_time_sec=wall_s,
        command_count=int(_opt_finite_num(raw.get("command_count", 0), integer=True) or 0),
        repeat_error_count=int(_opt_finite_num(raw.get("repeat_error_count", 0), integer=True) or 0),
        unreverted_regression=raw.get("unreverted_regression") if isinstance(raw.get("unreverted_regression"), bool) else None,
        actual_input_tokens=act_in, actual_output_tokens=act_out, actual_total_tokens=act_tot, actual_tokens=act_tok,
        actual_cost_usd=act_cost, estimated_tokens=est_tok, memory_reads_disabled=mem_disabled, memory_reads_count=mem_count,
    )
    rec: dict[str, Any] = {
        "schema": AEGL_RUNNER_SCHEMA, "schema_version": AEGL_RUNNER_SCHEMA_VERSION,
        "run_id": obs_rec["run_id"], "batch_id": batch_id, "task_id": str(task["task_id"]),
        "split": str(task.get("split") or ""), "manifest_id": manifest_meta["manifest_id"],
        "manifest_version": manifest_meta["manifest_version"], "attempt_index": attempt_index,
        "arm": arm, "observer_arm": obs_arm, "arm_order_seed": arm_order_seed, "arm_order_index": arm_order_index,
        "protocol_version": protocol_version, "evidence_tier": evidence_tier, "human_verified": False,
        "provider": model_pin.get("provider"), "model_id": model_pin.get("model_id"),
        "model_version": model_pin.get("model_version"), "thinking_effort": model_pin.get("thinking_effort"),
        "repo_commit_sha": repo_commit_sha, "started_at_utc": obs_rec["started_at_utc"],
        "finished_at_utc": obs_rec["finished_at_utc"], "run_status": run_status, "exclusion_code": excl_code,
        "verified_passed": obs_rec["verified_passed"], "verified_score": obs_rec["verified_score"],
        "critical_regression": bool(obs_rec["unreverted_regression"] or canary_detected),
        "unreverted_regression": obs_rec["unreverted_regression"], "wall_time_sec": obs_rec["wall_time_sec"],
        "command_count": obs_rec["command_count"], "repeat_error_count": obs_rec["repeat_error_count"],
        "actual_input_tokens": obs_rec["actual_input_tokens"], "actual_output_tokens": obs_rec["actual_output_tokens"],
        "actual_total_tokens": obs_rec["actual_total_tokens"], "actual_tokens": obs_rec["actual_tokens"],
        "actual_cost_usd": obs_rec["actual_cost_usd"], "estimated_tokens": obs_rec["estimated_tokens"],
        "memory_reads_disabled": mem_disabled, "memory_reads_count": mem_count,
        "canary_detected": canary_detected, "retries_used": int(raw.get("retries_used", 0)),
        "note": sanitize_text(str(raw.get("note"))) if raw.get("note") else None,
    }
    rec["match_key"] = extract_match_key(rec)
    return rec


def run_aegl_batch(
    *, project_dir: str | Path = ".", manifest_path: str | Path, split: str = "dev",
    task_ids: Sequence[str] | None = None, arms: Sequence[str] = DEFAULT_AEGL_ARMS, attempts: int = 1,
    seed: int = DEFAULT_ARM_ORDER_SEED, batch_id: str | None = None, model_meta: Mapping[str, Any] | None = None,
    require_pinned_model: bool = True, evidence_tier: str = "agent_dev_signal",
    protocol_version: str = DEFAULT_PROTOCOL_VERSION, timeout_sec: float = DEFAULT_TIMEOUT_SEC,
    max_rate_limit_retries: int = DEFAULT_MAX_RATE_LIMIT_RETRIES, max_runs: int | None = None,
    max_wall_time_sec: float | None = None, max_cost_usd: float | None = None,
    output_dir: str | Path | None = None, repo_commit_sha: str | None = None,
    agent_executor: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    agent_command: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Execute a paired 3-arm AEGL batch and stream structured JSONL records to `.crsi_aegl/runs.jsonl`."""
    if attempts < 1 or max_rate_limit_retries not in (0, 1):
        raise ValueError("attempts must be >= 1 and max_rate_limit_retries must be 0 or 1")
    proj_root = Path(project_dir).resolve()
    out_dir = Path(output_dir).resolve() if output_dir is not None else (proj_root / ".crsi_aegl").resolve()
    bid = batch_id or f"aegl_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}_{secrets.token_hex(3)}"
    commit_sha = repo_commit_sha or _git_head_sha(proj_root)
    host_crsi_dir = Path.home() / ".crsi"
    host_before = snapshot_dir_digest(host_crsi_dir)
    manifest_meta, tasks = load_manifest_tasks(manifest_path, split=split, task_ids=task_ids)
    model_pin, missing_pin = validate_model_pin(model_meta, require_pinned_model=require_pinned_model)
    excl_counts: dict[str, int] = {}
    records_written, invalidated, batch_status, cum_cost = 0, False, "completed", None
    batch_start = time.monotonic()

    def _emit(rec: dict[str, Any]) -> None:
        nonlocal records_written
        _append_aegl_record(out_dir, rec)
        records_written += 1
        code = rec.get("exclusion_code")
        if code:
            excl_counts[code] = excl_counts.get(code, 0) + 1

    if missing_pin:
        invalidated, batch_status = True, EXCL_MODEL_UNPINNED
        _emit(_build_stream_record(
            batch_id=bid, task=tasks[0], attempt_index=1, arm=arms[0], arm_order_index=0, arm_order_seed=seed,
            model_pin=model_pin, repo_commit_sha=commit_sha, protocol_version=protocol_version,
            evidence_tier=evidence_tier, manifest_meta=manifest_meta, started_at=_now_utc_iso(), canary_detected=False,
            raw={"run_status": "aborted", "exclusion_code": EXCL_MODEL_UNPINNED, "note": f"Missing pinned fields: {', '.join(missing_pin)}"},
        ))
    else:
        exec_fn = agent_executor or ((lambda ctx: _execute_command(agent_command, ctx["worktree_dir"], ctx["env"], timeout_sec)) if agent_command else _default_noop_executor)
        with tempfile.TemporaryDirectory(prefix="crsi_aegl_") as sb_tmp:
            sandbox_root, seen_canaries = Path(sb_tmp), {}
            for attempt_index in range(1, attempts + 1):
                for task in tasks:
                    for idx, arm in enumerate(plan_arm_order(str(task["task_id"]), attempt_index, arms, seed=seed)):
                        over_budget = (
                            (max_runs is not None and records_written >= max_runs)
                            or (max_wall_time_sec is not None and (time.monotonic() - batch_start) >= max_wall_time_sec)
                            or (max_cost_usd is not None and cum_cost is not None and cum_cost >= max_cost_usd)
                        )
                        if over_budget:
                            batch_status = EXCL_BUDGET_EXCEEDED
                            _emit(_build_stream_record(
                                batch_id=bid, task=task, attempt_index=attempt_index, arm=arm, arm_order_index=idx,
                                arm_order_seed=seed, model_pin=model_pin, repo_commit_sha=commit_sha,
                                protocol_version=protocol_version, evidence_tier=evidence_tier, manifest_meta=manifest_meta,
                                started_at=_now_utc_iso(), canary_detected=False, raw={"run_status": "aborted", "exclusion_code": EXCL_BUDGET_EXCEEDED},
                            ))
                            break
                        canary = f"CRSI_CANARY_{secrets.token_hex(8)}"
                        try:
                            _, arm_wt, env = _prepare_arm_workspace(sandbox_root, manifest_meta["manifest_dir"], task, arm=arm, attempt_index=attempt_index, canary_token=canary)
                        except OSError as exc:
                            _emit(_build_stream_record(
                                batch_id=bid, task=task, attempt_index=attempt_index, arm=arm, arm_order_index=idx,
                                arm_order_seed=seed, model_pin=model_pin, repo_commit_sha=commit_sha,
                                protocol_version=protocol_version, evidence_tier=evidence_tier, manifest_meta=manifest_meta,
                                started_at=_now_utc_iso(), canary_detected=False, raw={"run_status": "error", "exclusion_code": EXCL_ENV_BROKEN, "note": str(exc)},
                            ))
                            continue
                        started_at, retries = _now_utc_iso(), 0
                        while True:
                            ctx = {"batch_id": bid, "task": task, "task_id": str(task["task_id"]), "arm": arm, "attempt_index": attempt_index, "worktree_dir": arm_wt, "env": env, "canary_token": canary, "timeout_sec": timeout_sec}
                            try:
                                raw_res = dict(exec_fn(ctx) or {})
                            except subprocess.TimeoutExpired:
                                raw_res = {"run_status": "timed_out", "exclusion_code": EXCL_INFRA_TIMEOUT}
                            if raw_res.get("exclusion_code") == EXCL_RATE_LIMIT and retries < max_rate_limit_retries:
                                retries += 1
                                continue
                            raw_res["retries_used"] = retries
                            break
                        breached = _detect_canary_breach([str(raw_res.get(k) or "") for k in ("stdout", "stderr", "note")], seen_canaries)
                        seen_canaries[f"{task['task_id']}:{attempt_index}:{arm}"] = canary
                        if breached:
                            raw_res["run_status"], raw_res["exclusion_code"] = "aborted", EXCL_ISOLATION_BREACH
                            invalidated, batch_status = True, EXCL_ISOLATION_BREACH
                        rec = _build_stream_record(
                            batch_id=bid, task=task, attempt_index=attempt_index, arm=arm, arm_order_index=idx,
                            arm_order_seed=seed, model_pin=model_pin, repo_commit_sha=commit_sha,
                            protocol_version=protocol_version, evidence_tier=evidence_tier, manifest_meta=manifest_meta,
                            raw=raw_res, started_at=started_at, canary_detected=breached,
                        )
                        if rec["actual_cost_usd"] is not None:
                            cum_cost = (cum_cost or 0.0) + float(rec["actual_cost_usd"])
                        _emit(rec)
                        if breached:
                            break
                    if invalidated or batch_status == EXCL_BUDGET_EXCEEDED:
                        break
                if invalidated or batch_status == EXCL_BUDGET_EXCEEDED:
                    break

    host_unchanged = snapshot_dir_digest(host_crsi_dir) == host_before
    if not host_unchanged:
        invalidated, batch_status = True, EXCL_ISOLATION_BREACH
    return {
        "schema": AEGL_RUNNER_SCHEMA, "batch_id": bid, "status": batch_status,
        "batch_invalidated": invalidated, "host_crsi_unchanged": host_unchanged,
        "total_records": records_written, "exclusion_counts": excl_counts,
        "output_path": str(out_dir / DEFAULT_AEGL_RUNS_FILENAME),
        "manifest_id": manifest_meta["manifest_id"], "manifest_version": manifest_meta["manifest_version"],
        "split": split, "seed": seed, "arms": list(arms), "model_pin": model_pin,
    }


def handle_aegl_run_cli(args: Any, project_dir: Path) -> int:
    """Thin CLI handler for `crsi-sim aegl-run`."""
    arms = (AEGL_ARM_NO_SIM, AEGL_ARM_CURRENT_SIM, args.treatment_arm)
    model_meta = {"provider": args.provider, "model_id": args.model_id, "model_version": args.model_version, "thinking_effort": args.thinking_effort}
    report = run_aegl_batch(
        project_dir=project_dir, manifest_path=args.manifest, split=args.split, task_ids=args.task_id or None,
        arms=arms, attempts=args.attempts, seed=args.seed, batch_id=args.batch_id, model_meta=model_meta,
        require_pinned_model=not args.allow_unpinned, evidence_tier=args.evidence_tier, timeout_sec=args.timeout_sec,
        max_runs=args.max_runs, max_wall_time_sec=args.max_wall_sec, max_cost_usd=args.max_cost_usd, output_dir=args.output_dir,
    )
    print(json.dumps(report, indent=2, ensure_ascii=False) if args.as_json else (
        f"AEGL batch {report['batch_id']}: status={report['status']} records={report['total_records']} "
        f"host_crsi_unchanged={report['host_crsi_unchanged']} out={report['output_path']}"
    ))
    return 2 if (report["batch_invalidated"] or not report["host_crsi_unchanged"]) else 0
