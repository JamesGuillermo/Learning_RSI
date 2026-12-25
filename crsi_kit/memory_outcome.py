"""Code-Only Per-Memory Outcome Scoring Engine (Plan 12 — Track 12.2B).

100% zero-dependency Python 3.11+ stdlib (`<= 450` lines):
- Cold-start honesty: newly created memories start `verified_score: None`, `status: "unscored"`, `verified_uses: 0`.
- Rejects manual/AI-injected numeric scores fail-closed (`ManualScoreInjectionError`).
- Records outcomes ONLY from code-verified eval runs into SHA-256-chained `.crsi_local/memory_outcomes.jsonl`.
- Computes transparent Wilson lower-bound conservative scores (`0-100`, 1 decimal), fleet `avg`/`median`
  (excluding `None`), and Voyager `compile_candidate` flags (`wins >= 3`, `score >= 85.0`, `regressions == 0`).
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
from statistics import median as _stats_median
from typing import Any

from crsi_kit.gist_store import gists_path, load_gists
from crsi_kit.rule_store import load_rules, rules_path_for
from crsi_kit.sim_store import atomic_write_text, file_lock, load_ledger, sanitize_text

MEMORY_OUTCOME_SCHEMA = "crsi.memory_outcome.v1"
MEMORY_OUTCOME_SCHEMA_VERSION = "1.0"
LOCAL_STATE_DIRNAME = ".crsi_local"
OUTCOMES_FILENAME = "memory_outcomes.jsonl"
OUTCOMES_LOCK_FILENAME = ".memory_outcomes.lock"
RETRIEVAL_TRACE_FILENAME = "retrieval_trace.jsonl"
GENESIS_HASH = "GENESIS"

# Calibrated so n=1 clean win -> 67.1 (never exaggerates mastery) while n>=3 clean wins -> 86.0..100.0.
WILSON_Z = 0.70
COMPILE_MIN_WINS = 3
COMPILE_MIN_SCORE = 85.0

VALID_VERDICTS = frozenset({"Accepted", "Rejected"})
VALID_CODE_EVAL_SOURCES = frozenset({"code_eval", "crsi_run", "eval_suite"})
FORBIDDEN_SCORE_KEYS = frozenset({
    "verified_score", "score", "manual_score", "llm_score", "ai_score", "agent_score",
    "human_score", "salience", "confidence", "override_score", "self_score", "rating",
})

__all__ = [
    "COMPILE_MIN_SCORE", "COMPILE_MIN_WINS", "FORBIDDEN_SCORE_KEYS", "GENESIS_HASH",
    "MEMORY_OUTCOME_SCHEMA", "MEMORY_OUTCOME_SCHEMA_VERSION", "ManualScoreInjectionError",
    "OUTCOMES_FILENAME", "OutcomeChainTamperedError", "RETRIEVAL_TRACE_FILENAME",
    "VALID_CODE_EVAL_SOURCES", "VALID_VERDICTS", "WILSON_Z", "build_memory_scoreboard",
    "compute_memory_scores", "get_memory_score", "has_mcp_retrieval_events", "load_outcomes",
    "new_unscored_memory", "outcomes_lock_path", "outcomes_path", "read_recent_retrieval_ids",
    "record_verified_outcome", "reject_manual_score_payload", "retrieval_trace_path",
    "summarize_score_fleet", "verify_outcome_chain", "wilson_lower_bound_score",
]


class ManualScoreInjectionError(ValueError):
    """Raised when manual, AI, or non-code-verified memory scoring is attempted."""


class OutcomeChainTamperedError(ValueError):
    """Raised when `.crsi_local/memory_outcomes.jsonl` fails SHA-256 chain integrity."""


def _utc_iso(now: datetime | None = None) -> str:
    return (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat(timespec="seconds")


def _reject_non_finite(constant: str) -> Any:
    raise ValueError(f"Non-finite JSON constant forbidden: {constant}")


def _canonical_json(payload: Mapping[str, Any]) -> str:
    return json.dumps(dict(payload), sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _compute_record_hash(record: Mapping[str, Any]) -> str:
    body = {k: v for k, v in record.items() if k != "record_sha256"}
    return hashlib.sha256(_canonical_json(body).encode("utf-8")).hexdigest()


def _require_finite_float(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Field '{field}' must be a finite number, got {type(value).__name__}.")
    num = float(value)
    if not math.isfinite(num):
        raise ValueError(f"Field '{field}' must be finite (NaN/Inf forbidden).")
    return num


def _infer_memory_kind(memory_id: str) -> str:
    upper = memory_id.upper()
    for prefix, kind in (("RULE-", "rule"), ("GIST-", "gist"), ("SIM-", "sim")):
        if upper.startswith(prefix):
            return kind
    return "memory"


def _normalize_memory_id(memory_id: Any) -> str:
    if not isinstance(memory_id, str) or not (cleaned := sanitize_text(memory_id).strip()):
        raise ValueError(f"memory_id must be a non-empty string, got {memory_id!r}.")
    return cleaned


def outcomes_path(project_dir: str | Path) -> Path:
    return Path(project_dir).resolve() / LOCAL_STATE_DIRNAME / OUTCOMES_FILENAME


def outcomes_lock_path(project_dir: str | Path) -> Path:
    return Path(project_dir).resolve() / LOCAL_STATE_DIRNAME / OUTCOMES_LOCK_FILENAME


def retrieval_trace_path(project_dir: str | Path) -> Path:
    return Path(project_dir).resolve() / LOCAL_STATE_DIRNAME / RETRIEVAL_TRACE_FILENAME


def reject_manual_score_payload(payload: Mapping[str, Any]) -> None:
    """Fail closed if a payload tries to inject manual/AI scores or non-code sources."""
    for key in payload:
        if str(key).strip().lower() in FORBIDDEN_SCORE_KEYS:
            raise ManualScoreInjectionError(
                f"Manual/AI score injection rejected: '{key}' is computed strictly from code-verified eval outcomes."
            )
    for src_key in ("source", "score_source", "origin"):
        if src_key in payload and payload[src_key] is not None:
            if str(payload[src_key]).strip().lower() not in VALID_CODE_EVAL_SOURCES:
                raise ManualScoreInjectionError(
                    f"Non-code outcome source '{payload[src_key]}' rejected; allowed: {sorted(VALID_CODE_EVAL_SOURCES)}."
                )


def new_unscored_memory(memory_id: str, *, kind: str | None = None, label: str | None = None, **extra: Any) -> dict[str, Any]:
    """Return the canonical cold-start state (`verified_score: None`, `status: 'unscored'`)."""
    if extra:
        reject_manual_score_payload(extra)
        raise TypeError(f"Unexpected keyword argument(s) for new_unscored_memory: {', '.join(sorted(map(str, extra)))}")
    mid = _normalize_memory_id(memory_id)
    clean_label = sanitize_text(str(label)).strip()[:160] if label else mid
    return {
        "memory_id": mid, "kind": str(kind).strip().lower() if kind else _infer_memory_kind(mid),
        "label": clean_label or mid, "verified_score": None, "status": "unscored",
        "verified_uses": 0, "verified_passes": 0, "verified_wins": 0, "regressions": 0,
        "verified_pass_rate": None, "no_regression_rate": None, "compile_candidate": False,
        "last_sim_id": None, "last_verified_at": None,
    }


def wilson_lower_bound_score(successes: int, total: int, *, z: float = WILSON_Z) -> float | None:
    """Compute conservative Wilson lower-bound score on a `0.0-100.0` scale (1 decimal)."""
    if isinstance(total, bool) or isinstance(successes, bool):
        raise ValueError("successes and total must be integers, not bool.")
    n = int(total)
    if n <= 0:
        return None
    k = max(0, min(int(successes), n))
    zf = _require_finite_float(z, "z")
    if zf < 0.0:
        raise ValueError("Wilson z must be non-negative.")
    p, z2 = k / n, zf * zf
    denom = 1.0 + (z2 / n)
    center = p + (z2 / (2.0 * n))
    margin = zf * math.sqrt(((p * (1.0 - p)) + (z2 / (4.0 * n))) / n)
    return round(max(0.0, min(1.0, (center - margin) / denom)) * 100.0, 1)


def summarize_score_fleet(scores: Sequence[float | int | None]) -> dict[str, Any]:
    """Compute `avg` and `median` strictly across scored memories, reporting `unscored_count`."""
    scored: list[float] = []
    unscored_count = 0
    for idx, val in enumerate(scores):
        if val is None:
            unscored_count += 1
        else:
            scored.append(_require_finite_float(val, f"scores[{idx}]"))
    if not scored:
        return {"avg": None, "median": None, "scored_count": 0, "unscored_count": unscored_count, "total_count": unscored_count}
    return {
        "avg": round(sum(scored) / len(scored), 1), "median": round(float(_stats_median(scored)), 1),
        "scored_count": len(scored), "unscored_count": unscored_count, "total_count": len(scored) + unscored_count,
    }


def _read_and_verify_chain(path: Path) -> tuple[list[dict[str, Any]], list[str]]:
    if path.is_symlink():
        return [], [f"Refusing to read symlink outcome log: {path.name}"]
    if not path.exists():
        return [], []
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return [], [f"Failed reading {path.name}: {exc}"]

    records: list[dict[str, Any]] = []
    errors: list[str] = []
    expected_prev, expected_seq = GENESIS_HASH, 1
    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped:
            continue
        try:
            obj = json.loads(stripped, parse_constant=_reject_non_finite)
        except (json.JSONDecodeError, ValueError) as exc:
            errors.append(f"line {line_no}: malformed JSON ({exc})")
            continue
        if not isinstance(obj, dict):
            errors.append(f"line {line_no}: expected JSON object")
            continue
        if obj.get("seq") != expected_seq:
            errors.append(f"line {line_no}: expected seq={expected_seq}, got {obj.get('seq')!r}")
        if obj.get("prev_sha256") != expected_prev:
            errors.append(f"line {line_no}: broken SHA-256 chain (expected {expected_prev!r}, got {obj.get('prev_sha256')!r})")
        recorded_hash, computed_hash = obj.get("record_sha256"), _compute_record_hash(obj)
        if not isinstance(recorded_hash, str) or recorded_hash != computed_hash:
            errors.append(f"line {line_no}: record_sha256 mismatch (recorded={recorded_hash!r}, computed={computed_hash!r})")
        if str(obj.get("source") or "").strip().lower() not in VALID_CODE_EVAL_SOURCES:
            errors.append(f"line {line_no}: non-code source {obj.get('source')!r}")
        if any(str(k).lower() in FORBIDDEN_SCORE_KEYS for k in obj):
            errors.append(f"line {line_no}: forbidden injected score field present")
        records.append(obj)
        expected_prev = recorded_hash if isinstance(recorded_hash, str) else computed_hash
        expected_seq += 1
    return records, errors


def verify_outcome_chain(project_dir: str | Path, *, raise_on_error: bool = False) -> dict[str, Any]:
    """Verify the SHA-256 hash chain of `.crsi_local/memory_outcomes.jsonl`."""
    path = outcomes_path(project_dir)
    records, errors = _read_and_verify_chain(path)
    valid = not errors
    if raise_on_error and not valid:
        raise OutcomeChainTamperedError("; ".join(errors[:5]))
    return {
        "valid": valid, "count": len(records),
        "head_sha256": records[-1]["record_sha256"] if (valid and records) else None,
        "errors": errors, "path": str(path),
    }


def load_outcomes(project_dir: str | Path, *, verify_chain: bool = True) -> list[dict[str, Any]]:
    """Load recorded code-verified outcomes, verifying the SHA-256 chain by default."""
    records, errors = _read_and_verify_chain(outcomes_path(project_dir))
    if verify_chain and errors:
        raise OutcomeChainTamperedError("; ".join(errors[:5]))
    return records


def record_verified_outcome(
    project_dir: str | Path,
    sim_id: str,
    retrieved_ids: Sequence[str],
    baseline_score: float,
    candidate_score: float,
    verdict: str,
    eval_exit_code: int,
    *,
    source: str = "code_eval",
    timestamp: str | None = None,
    **extra: Any,
) -> dict[str, Any] | None:
    """Append a SHA-256-chained outcome record strictly from a code-verified evaluation."""
    if extra:
        reject_manual_score_payload(extra)
        raise TypeError(f"Unexpected keyword argument(s): {', '.join(sorted(map(str, extra)))}")
    clean_source = str(source or "").strip().lower()
    if clean_source not in VALID_CODE_EVAL_SOURCES:
        raise ManualScoreInjectionError(f"Outcome source '{source}' rejected; allowed: {sorted(VALID_CODE_EVAL_SOURCES)}.")
    clean_sim_id = _normalize_memory_id(sim_id)
    if isinstance(retrieved_ids, (str, bytes)):
        raise TypeError("retrieved_ids must be a sequence of memory ID strings, not a single str/bytes.")
    deduped_ids = list(dict.fromkeys(mid for r in retrieved_ids if (mid := sanitize_text(str(r or "")).strip())))
    base_val, cand_val = _require_finite_float(baseline_score, "baseline_score"), _require_finite_float(candidate_score, "candidate_score")
    clean_verdict = str(verdict or "").strip()
    if clean_verdict not in VALID_VERDICTS:
        raise ValueError(f"verdict must be one of {sorted(VALID_VERDICTS)}, got {verdict!r}.")
    if isinstance(eval_exit_code, bool) or not isinstance(eval_exit_code, int):
        raise ValueError(f"eval_exit_code must be an int, got {type(eval_exit_code).__name__}.")
    if clean_verdict == "Accepted" and eval_exit_code != 0:
        raise ValueError("Cannot record Accepted verdict when eval_exit_code != 0.")
    if not deduped_ids:
        return None

    path = outcomes_path(project_dir)
    if path.is_symlink():
        raise OutcomeChainTamperedError(f"Refusing to write to symlink outcome log: {path.name}")
    regressed = (cand_val < base_val) or (eval_exit_code != 0)
    passed = (clean_verdict == "Accepted") and (eval_exit_code == 0)
    path.parent.mkdir(parents=True, exist_ok=True)
    with file_lock(outcomes_lock_path(project_dir)):
        existing, errors = _read_and_verify_chain(path)
        if errors:
            raise OutcomeChainTamperedError("; ".join(errors[:5]))
        record: dict[str, Any] = {
            "schema": MEMORY_OUTCOME_SCHEMA, "schema_version": MEMORY_OUTCOME_SCHEMA_VERSION,
            "seq": len(existing) + 1, "timestamp": str(timestamp).strip() if timestamp else _utc_iso(),
            "source": clean_source, "sim_id": clean_sim_id, "retrieved_ids": deduped_ids,
            "baseline_score": round(base_val, 6), "candidate_score": round(cand_val, 6),
            "verdict": clean_verdict, "eval_exit_code": int(eval_exit_code),
            "passed": passed, "regressed": regressed, "win": passed and (not regressed),
            "prev_sha256": existing[-1]["record_sha256"] if existing else GENESIS_HASH,
        }
        record["record_sha256"] = _compute_record_hash(record)
        atomic_write_text(path, "\n".join(_canonical_json(r) for r in (*existing, record)) + "\n")
    return record


def compute_memory_scores(
    outcomes: Sequence[Mapping[str, Any]],
    *,
    known_memory_ids: Sequence[str] | None = None,
    memory_labels: Mapping[str, str] | None = None,
) -> dict[str, dict[str, Any]]:
    """Aggregate verified outcome records into per-memory deterministic score cards."""
    labels = dict(memory_labels or {})
    stats: dict[str, dict[str, Any]] = {}
    for mid in known_memory_ids or ():
        clean_id = _normalize_memory_id(mid)
        stats.setdefault(clean_id, new_unscored_memory(clean_id, label=labels.get(clean_id)))

    for row in outcomes:
        mids = row.get("retrieved_ids")
        if not isinstance(mids, Sequence) or isinstance(mids, (str, bytes)):
            continue
        passed, regressed, win = bool(row.get("passed")), bool(row.get("regressed")), bool(row.get("win"))
        sim_id, ts = str(row.get("sim_id") or "") or None, str(row.get("timestamp") or "") or None
        for raw_mid in mids:
            mid = sanitize_text(str(raw_mid or "")).strip()
            if not mid:
                continue
            entry = stats.setdefault(mid, new_unscored_memory(mid, label=labels.get(mid)))
            entry["verified_uses"] += 1
            entry["verified_passes"] += int(passed)
            entry["verified_wins"] += int(win)
            entry["regressions"] += int(regressed)
            entry["last_sim_id"], entry["last_verified_at"] = sim_id, ts

    for entry in stats.values():
        n = entry["verified_uses"]
        if n <= 0:
            continue
        wins, regressions = entry["verified_wins"], entry["regressions"]
        score = wilson_lower_bound_score(wins, n)
        compile_ready = bool(wins >= COMPILE_MIN_WINS and score is not None and score >= COMPILE_MIN_SCORE and regressions == 0)
        entry["verified_pass_rate"] = round(entry["verified_passes"] / n, 4)
        entry["no_regression_rate"] = round((n - regressions) / n, 4)
        entry["verified_score"] = score
        entry["compile_candidate"] = compile_ready
        entry["status"] = "compile_ready" if compile_ready else ("needs_review" if regressions > 0 else "scored")
    return stats


def get_memory_score(project_dir: str | Path, memory_id: str) -> dict[str, Any]:
    """Return the verified score card for a single memory (cold-start `None` if unseen)."""
    mid = _normalize_memory_id(memory_id)
    return compute_memory_scores(load_outcomes(project_dir, verify_chain=True), known_memory_ids=[mid])[mid]


def read_recent_retrieval_ids(project_dir: str | Path, *, limit_traces: int = 20) -> list[str]:
    """Read deduplicated memory IDs from `.crsi_local/retrieval_trace.jsonl` (read-only)."""
    path = retrieval_trace_path(project_dir)
    if path.is_symlink() or not path.is_file():
        return []
    try:
        lines = [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    except (OSError, UnicodeDecodeError):
        return []
    recent = lines[-max(1, int(limit_traces)) :] if limit_traces > 0 else lines
    ids: list[str] = []
    seen: set[str] = set()
    for line in recent:
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and isinstance(obj.get("memory_ids"), list):
            for item in obj["memory_ids"]:
                mid = sanitize_text(str(item or "")).strip()
                if mid and mid not in seen:
                    seen.add(mid)
                    ids.append(mid)
    return ids


def has_mcp_retrieval_events(project_dir: str | Path) -> bool:
    """Return True strictly when `.crsi_local/retrieval_trace.jsonl` has >= 1 valid trace."""
    return bool(read_recent_retrieval_ids(project_dir, limit_traces=50))


def _discover_known_memories(project_dir: str | Path, *, home_dir: str | Path | None = None) -> tuple[list[str], dict[str, str]]:
    root, ids, labels = Path(project_dir).resolve(), [], {}

    def _add(mid: str, label: str) -> None:
        if mid and mid not in labels:
            ids.append(mid)
            labels[mid] = sanitize_text(label)[:160]

    for loader in (
        lambda: [(str(e["id"]).strip(), str(e.get("problem_id") or e["id"])) for e in (load_ledger(root / "sim_ledger.json").get("entries") or ()) if isinstance(e, dict) and e.get("id")] if (root / "sim_ledger.json").is_file() else [],
        lambda: [(rid, str(r.get("action_do") or r.get("when") or rid)) for r in load_rules(root) if (rid := str(r.get("rule_id") or "").strip())] if rules_path_for(root).is_file() else [],
        lambda: [(gid, str(g.get("summary") or gid)) for g in load_gists(home_dir=home_dir) if (gid := str(g.get("gist_id") or "").strip())] if gists_path(home_dir=home_dir).is_file() else [],
    ):
        try:
            for mid, lbl in loader():
                _add(mid, lbl)
        except (OSError, ValueError):
            pass
    return ids, labels


def build_memory_scoreboard(
    project_dir: str | Path,
    *,
    known_memory_ids: Sequence[str] | None = None,
    memory_labels: Mapping[str, str] | None = None,
    home_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Build the fail-closed Verified Memory Scoreboard payload for `crsi-ui` and MCP."""
    chain = verify_outcome_chain(project_dir, raise_on_error=True)
    outcomes = load_outcomes(project_dir, verify_chain=False)
    if known_memory_ids is None:
        target_ids, discovered_labels = _discover_known_memories(project_dir, home_dir=home_dir)
        merged_labels = {**discovered_labels, **dict(memory_labels or {})}
    else:
        target_ids, merged_labels = known_memory_ids, dict(memory_labels or {})

    by_id = compute_memory_scores(outcomes, known_memory_ids=target_ids, memory_labels=merged_labels)
    ordered = sorted(
        by_id.values(),
        key=lambda item: (item["verified_score"] is None, -(item["verified_score"] if item["verified_score"] is not None else -1.0), -item["verified_uses"], item["memory_id"]),
    )
    fleet = summarize_score_fleet([item["verified_score"] for item in ordered])
    compile_candidates = [item["memory_id"] for item in ordered if item["compile_candidate"]]
    fleet["compile_candidate_count"] = len(compile_candidates)
    return {
        "schema": MEMORY_OUTCOME_SCHEMA, "schema_version": MEMORY_OUTCOME_SCHEMA_VERSION,
        "chain_valid": chain["valid"], "chain_head_sha256": chain["head_sha256"],
        "outcome_event_count": len(outcomes), "mcp_events_attached": has_mcp_retrieval_events(project_dir),
        "fleet": fleet, "compile_candidates": compile_candidates, "memories": ordered,
    }
