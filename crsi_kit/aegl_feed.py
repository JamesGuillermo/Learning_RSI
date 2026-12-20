"""Fail-Closed Live AEGL Evidence Feed for existing crsi-ui (AEGL Ticket 1.1).

100% zero-dependency Python 3.11+ stdlib (`<= 450` lines):
- Reads structured AEGL JSON/JSONL artifacts fail-closed from `<project_dir>/.crsi_aegl/`
  (or an allowlisted `aegl_dir` inside `project_dir` or `$CRSI_HOME/.crsi/`).
- Falls back to `examples/aegl_bench/manifest.json` when `.crsi_aegl/manifest.json` is absent.
- Preserves strict `null` telemetry (`actual_tokens`, `actual_cost_usd` never coerced to 0),
  evidence-tier alignment (`docs/GLOSSARY.md` & `ADR-0005`), and non-composite arm metrics.
- Never renders success-shaped fallbacks for missing, empty, stale, or corrupt artifacts.
"""
from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
from statistics import median
from typing import Any

from crsi_kit.aegl_candidates import check_candidate_exit_eligibility
from crsi_kit.aegl_promotion import get_promotion_state
from crsi_kit.scorecard_export import NULL_TELEMETRY_CONTRACT
from crsi_kit.sim_store import resolve_home_dir

AEGL_FEED_SCHEMA = "crsi.aegl_live_feed.v1"
AEGL_FEED_SCHEMA_VERSION = "1.0"
DEFAULT_AEGL_DIRNAME = ".crsi_aegl"
FALLBACK_BENCHMARK_MANIFEST_RELPATH = "examples/aegl_bench/manifest.json"
FAIL_CLOSED_VERDICT = "ERROR_FAIL_CLOSED"

VALID_AEGL_EVIDENCE_TIERS = (
    "mechanism_test", "retrieval_diagnostic", "agent_dev_signal", "dev_signal",
    "independent_agent_qa", "held_out_agent_trial", "held_out_single_run",
    "held_out_repeated_runs", "human_trial", "paired_human_trial",
)
_VALID_EVIDENCE_TIER_SET = frozenset(VALID_AEGL_EVIDENCE_TIERS)
VALID_GATE_VERDICTS = ("PROMOTE", "REJECT", "INCONCLUSIVE")
_VALID_GATE_VERDICT_SET = frozenset(VALID_GATE_VERDICTS)
_VALID_CANDIDATE_STATUSES = frozenset({"quarantined", "active", "rejected", "contested", "archived", "superseded"})

__all__ = [
    "AEGL_FEED_SCHEMA", "AEGL_FEED_SCHEMA_VERSION", "DEFAULT_AEGL_DIRNAME",
    "FAIL_CLOSED_VERDICT", "FALLBACK_BENCHMARK_MANIFEST_RELPATH",
    "VALID_AEGL_EVIDENCE_TIERS", "VALID_GATE_VERDICTS",
    "build_aegl_feed", "export_aegl_feed_json", "resolve_allowed_aegl_dir",
]


def _rel_display(path: Path, root: Path, crsi_dir: Path) -> str:
    resolved = path.resolve()
    if resolved.is_relative_to(root):
        return resolved.relative_to(root).as_posix() or "."
    if resolved.is_relative_to(crsi_dir):
        return "$CRSI_HOME/.crsi/" + resolved.relative_to(crsi_dir).as_posix()
    return resolved.name


def _reject_non_finite(constant: str) -> Any:
    raise ValueError(f"Non-finite JSON constant: {constant}")


def _opt_finite_num(value: Any, field: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Field '{field}' must be null or finite number, got {type(value).__name__}.")
    num = float(value)
    if not math.isfinite(num):
        raise ValueError(f"Field '{field}' must be finite (NaN/Inf forbidden).")
    return num


def _load_json_obj(path: Path) -> tuple[dict[str, Any], str]:
    raw = path.read_bytes()
    sha = hashlib.sha256(raw.replace(b"\r\n", b"\n").replace(b"\r", b"\n")).hexdigest()
    try:
        obj = json.loads(raw.decode("utf-8"), parse_constant=_reject_non_finite)
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise ValueError(f"Corrupt JSON in {path.name}: {exc}") from exc
    if not isinstance(obj, dict):
        raise ValueError(f"Expected JSON object in {path.name}, got {type(obj).__name__}.")
    return obj, sha


def _load_jsonl_objs(path: Path) -> tuple[list[tuple[int, dict[str, Any]]], list[str], str]:
    raw = path.read_bytes()
    sha = hashlib.sha256(raw.replace(b"\r\n", b"\n").replace(b"\r", b"\n")).hexdigest()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"Invalid UTF-8 in {path.name}: {exc}") from exc
    rows: list[tuple[int, dict[str, Any]]] = []
    errors: list[str] = []
    for line_no, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        try:
            obj = json.loads(stripped, parse_constant=_reject_non_finite)
        except (json.JSONDecodeError, ValueError) as exc:
            errors.append(f"Malformed JSONL in {path.name} line {line_no}: {exc}")
            continue
        if not isinstance(obj, dict):
            errors.append(f"Expected JSON object in {path.name} line {line_no}, got {type(obj).__name__}.")
            continue
        rows.append((line_no, obj))
    return rows, errors, sha


def resolve_allowed_aegl_dir(
    project_dir: str | Path,
    *,
    home_dir: str | Path | None = None,
    aegl_dir: str | Path | None = None,
) -> tuple[Path, bool]:
    """Resolve AEGL artifact directory strictly inside `project_dir` or `$CRSI_HOME/.crsi/`."""
    root = Path(project_dir).resolve()
    crsi_dir = (resolve_home_dir(home_dir) / ".crsi").resolve()
    if aegl_dir is None or not str(aegl_dir).strip():
        return (root / DEFAULT_AEGL_DIRNAME).resolve(), False
    raw_text = str(aegl_dir).strip()
    candidate = Path(raw_text)
    if ".." in candidate.parts:
        raise ValueError(f"Path traversal is forbidden in aegl_dir parameter: {raw_text!r}")
    resolved = candidate.resolve() if candidate.is_absolute() else (root / candidate).resolve()
    if not (resolved.is_relative_to(root) or resolved.is_relative_to(crsi_dir)):
        raise ValueError("AEGL artifact directory must reside inside project_dir or $CRSI_HOME/.crsi/.")
    return resolved, True


def _parse_manifest(path: Path) -> tuple[dict[str, Any], str]:
    obj, sha = _load_json_obj(path)
    version = str(obj.get("manifest_version") or obj.get("version") or "").strip()
    if not version:
        raise ValueError(f"{path.name}: missing required 'manifest_version'.")
    raw_hashes = obj.get("split_hashes")
    if not isinstance(raw_hashes, dict) or not raw_hashes:
        raise ValueError(f"{path.name}: missing or invalid 'split_hashes' object.")
    split_hashes: dict[str, str] = {}
    for k, v in raw_hashes.items():
        sk, sv = str(k).strip(), str(v or "").strip()
        if not sk or not sv:
            raise ValueError(f"{path.name}: empty split_hashes entry for {k!r}.")
        split_hashes[sk] = sv
    split_counts: dict[str, int] = {}
    if obj.get("split_counts") is not None:
        if not isinstance(obj["split_counts"], dict):
            raise ValueError(f"{path.name}: 'split_counts' must be an object when present.")
        for k, cnt in obj["split_counts"].items():
            if isinstance(cnt, bool) or not isinstance(cnt, int) or cnt < 0:
                raise ValueError(f"{path.name}: invalid split count for {k!r}.")
            split_counts[str(k)] = cnt
    leak_detected, leak_status = None, None
    if obj.get("leak_audit") is not None:
        raw_leak = obj["leak_audit"]
        if not isinstance(raw_leak, dict):
            raise ValueError(f"{path.name}: 'leak_audit' must be an object when present.")
        if raw_leak.get("leaks_detected") is not None:
            ld = raw_leak["leaks_detected"]
            if isinstance(ld, bool) or not isinstance(ld, int) or ld < 0:
                raise ValueError(f"{path.name}: 'leak_audit.leaks_detected' must be a non-negative integer.")
            leak_detected = ld
        if raw_leak.get("status") is not None:
            leak_status = str(raw_leak["status"]).strip() or None
    return {
        "present": True,
        "manifest_id": str(obj.get("manifest_id") or "").strip() or None,
        "manifest_version": version,
        "manifest_sha256": sha,
        "frozen_at": str(obj.get("frozen_at") or "").strip() or None,
        "split_hashes": split_hashes,
        "split_counts": split_counts,
        "leak_audit": {"leaks_detected": leak_detected, "status": leak_status},
    }, sha


def _strict_mean(vals: list[float | None]) -> float | None:
    if not vals or any(v is None for v in vals):
        return None
    return round(sum(float(v) for v in vals if v is not None) / len(vals), 4)


def _strict_sum(vals: list[float | None]) -> float | int | None:
    if not vals or any(v is None for v in vals):
        return None
    total = sum(float(v) for v in vals if v is not None)
    return int(total) if total.is_integer() else round(total, 6)


def _parse_runs(path: Path) -> tuple[dict[str, Any], list[str], str]:
    rows, errors, sha = _load_jsonl_objs(path)
    arm_buckets: dict[str, list[dict[str, Any]]] = {}
    tiers_seen: list[str] = []
    hv_flags: list[bool] = []
    for idx, row in rows:
        arm, task_id = str(row.get("arm") or "").strip(), str(row.get("task_id") or "").strip()
        tier = str(row.get("evidence_tier") or "").strip()
        if not arm or not task_id:
            errors.append(f"{path.name} line {idx}: missing required 'arm' or 'task_id'.")
            continue
        if tier not in _VALID_EVIDENCE_TIER_SET:
            errors.append(f"{path.name} line {idx}: unknown evidence_tier {tier!r}.")
            continue
        try:
            raw_tok = row.get("actual_tokens") if row.get("actual_tokens") is not None else row.get("actual_total_tokens")
            act_tok = _opt_finite_num(raw_tok, "actual_tokens")
            act_in = _opt_finite_num(row.get("actual_input_tokens"), "actual_input_tokens")
            act_out = _opt_finite_num(row.get("actual_output_tokens"), "actual_output_tokens")
            act_cost = _opt_finite_num(row.get("actual_cost_usd"), "actual_cost_usd")
            est_tok = _opt_finite_num(row.get("estimated_tokens"), "estimated_tokens")
            wall_s = _opt_finite_num(row.get("wall_time_sec"), "wall_time_sec")
        except ValueError as exc:
            errors.append(f"{path.name} line {idx}: {exc}")
            continue
        if tier not in tiers_seen:
            tiers_seen.append(tier)
        hv_flags.append(bool(row.get("human_verified", False)))
        r_status = str(row.get("run_status") or "").strip().lower()
        arm_buckets.setdefault(arm, []).append({
            "verified_passed": row.get("verified_passed") is True,
            "critical_regression": bool(row.get("critical_regression") or row.get("unreverted_regression")),
            "timed_out": r_status == "timed_out",
            "excluded": bool(row.get("exclusion_code")) or r_status in ("aborted", "rate_limited", "error"),
            "wall_time_sec": wall_s, "actual_tokens": act_tok, "actual_input_tokens": act_in,
            "actual_output_tokens": act_out, "actual_cost_usd": act_cost, "estimated_tokens": est_tok,
        })

    arm_run_counts: dict[str, int] = {}
    arm_metrics: list[dict[str, Any]] = []
    all_rows = [item for bucket in arm_buckets.values() for item in bucket]
    for arm_name, bucket in arm_buckets.items():
        n = len(bucket)
        arm_run_counts[arm_name] = n
        passed = sum(1 for item in bucket if item["verified_passed"])
        walls = [item["wall_time_sec"] for item in bucket if item["wall_time_sec"] is not None]
        ests = [item["estimated_tokens"] for item in bucket if item["estimated_tokens"] is not None]
        arm_metrics.append({
            "arm": arm_name, "run_count": n, "verified_passed_count": passed,
            "verified_solve_rate": round(passed / n, 4) if n > 0 else None,
            "critical_regression_count": sum(1 for item in bucket if item["critical_regression"]),
            "timeout_count": sum(1 for item in bucket if item["timed_out"]),
            "excluded_count": sum(1 for item in bucket if item["excluded"]),
            "median_wall_time_sec": round(float(median(walls)), 3) if walls else None,
            "actual_tokens_mean": _strict_mean([item["actual_tokens"] for item in bucket]),
            "actual_cost_usd_mean": _strict_mean([item["actual_cost_usd"] for item in bucket]),
            "estimated_tokens_mean": round(sum(ests) / len(ests), 1) if ests else None,
        })
    est_all = [item["estimated_tokens"] for item in all_rows if item["estimated_tokens"] is not None]
    est_total = (int(sum(est_all)) if float(sum(est_all)).is_integer() else round(sum(est_all), 1)) if est_all else None
    ev_tier = tiers_seen[0] if len(tiers_seen) == 1 else ("mixed" if len(tiers_seen) > 1 else None)
    act_tok_sum = _strict_sum([item["actual_tokens"] for item in all_rows])
    return {
        "total_runs": len(all_rows), "arm_run_counts": arm_run_counts, "evidence_tier": ev_tier,
        "evidence_tiers_observed": tiers_seen, "human_verified": bool(hv_flags) and all(hv_flags),
        "arm_metrics": arm_metrics,
        "telemetry": {
            "actual_tokens": act_tok_sum, "actual_total_tokens": act_tok_sum,
            "actual_input_tokens": _strict_sum([item["actual_input_tokens"] for item in all_rows]),
            "actual_output_tokens": _strict_sum([item["actual_output_tokens"] for item in all_rows]),
            "actual_cost_usd": _strict_sum([item["actual_cost_usd"] for item in all_rows]),
            "estimated_tokens_total": est_total, "estimated_tokens_label": "estimated_local_heuristic",
        },
    }, errors, sha


def _parse_candidates(path: Path, project_dir: Path | None = None) -> tuple[dict[str, Any], list[str], str]:
    rows, errors, sha = _load_jsonl_objs(path)
    counts = {"quarantined": 0, "active": 0, "rejected": 0}
    conflicts = 0
    preview: list[dict[str, Any]] = []
    for idx, row in rows:
        cid = str(row.get("candidate_id") or row.get("rule_id") or "").strip()
        st = str(row.get("status") or "").strip().lower()
        if not cid or st not in _VALID_CANDIDATE_STATUSES:
            errors.append(f"{path.name} line {idx}: missing candidate_id or invalid status {st!r}.")
            continue
        if st in counts:
            counts[st] += 1
        sup = [str(s) for s in (row.get("supporting_sim_ids") or [])]
        con = [str(s) for s in (row.get("contradictory_sim_ids") or [])]
        has_conflict = bool(row.get("has_conflict")) or bool(con) or bool(set(sup) & set(con))
        conflicts += int(has_conflict)
        elig = check_candidate_exit_eligibility(row, project_dir=project_dir)
        preview.append({
            "candidate_id": cid, "status": st, "when": str(row.get("when") or "")[:160],
            "action": str(row.get("action") or "")[:240], "rationale": str(row.get("rationale") or "")[:200],
            "scope": row.get("scope") if isinstance(row.get("scope"), dict) else {},
            "exceptions": [str(x) for x in (row.get("exceptions") or [])][:8],
            "expected_behavior": str(row.get("expected_behavior") or "")[:160],
            "expires_at": str(row.get("expires_at") or "").strip() or None,
            "source_mode": str(row.get("source_mode") or "").strip() or None,
            "origin_task": str(row.get("origin_task") or "").strip() or None,
            "has_conflict": has_conflict, "conflict_reason": row.get("conflict_reason"),
            "supporting_sim_ids": sup, "contradictory_sim_ids": con,
            "exit_eligible": bool(elig["eligible_for_gate"]), "rejection_reasons": list(elig["reasons"]),
        })
    return {
        "total_count": sum(counts.values()), "quarantined_count": counts["quarantined"],
        "active_count": counts["active"], "rejected_count": counts["rejected"], "conflict_count": conflicts,
        "items": list(reversed(preview))[:20],
    }, errors, sha


def _parse_gate_status(path: Path, benchmark: Mapping[str, Any]) -> tuple[dict[str, Any], list[str], str]:
    obj, sha = _load_json_obj(path)
    errors: list[str] = []
    verdict = str(obj.get("verdict") or "").strip().upper()
    if verdict not in _VALID_GATE_VERDICT_SET:
        errors.append(f"{path.name}: invalid gate verdict {verdict!r}; expected one of {VALID_GATE_VERDICTS}.")
    stale = bool(obj.get("stale", False))
    g_sha = str(obj.get("manifest_sha256") or "").strip() or None
    g_ver = str(obj.get("manifest_version") or "").strip() or None
    if benchmark.get("present"):
        if g_sha and benchmark.get("manifest_sha256") and g_sha != benchmark["manifest_sha256"]:
            stale = True
            errors.append(f"{path.name}: stale gate verdict (manifest_sha256 mismatch against loaded manifest).")
        if g_ver and benchmark.get("manifest_version") and g_ver != benchmark["manifest_version"]:
            stale = True
            errors.append(f"{path.name}: stale gate verdict (manifest_version mismatch against loaded manifest).")
    if stale and not errors:
        errors.append(f"{path.name}: gate verdict marked stale=true; failing closed.")
    checks = obj.get("checks")
    if checks is not None and not isinstance(checks, dict):
        errors.append(f"{path.name}: 'checks' must be an object when present.")
        checks = {}
    return {
        "present": True, "verdict": verdict if not errors else FAIL_CLOSED_VERDICT,
        "evaluated_at": str(obj.get("evaluated_at") or "").strip() or None,
        "manifest_version": g_ver, "manifest_sha256": g_sha, "stale": stale, "checks": dict(checks or {}),
    }, errors, sha


def build_aegl_feed(
    project_dir: str | Path = ".",
    *,
    home_dir: str | Path | None = None,
    aegl_dir: str | Path | None = None,
    generated_at: str | None = None,
) -> dict[str, Any]:
    """Build the fail-closed `crsi.aegl_live_feed.v1` payload for `crsi-ui`."""
    root = Path(project_dir).resolve()
    crsi_dir = (resolve_home_dir(home_dir) / ".crsi").resolve()
    target_dir, explicit = resolve_allowed_aegl_dir(root, home_dir=home_dir, aegl_dir=aegl_dir)

    errors: list[str] = []
    warnings: list[str] = []
    source_artifacts: list[dict[str, Any]] = []
    benchmark: dict[str, Any] = {
        "present": False, "manifest_id": None, "manifest_version": None, "manifest_sha256": None,
        "frozen_at": None, "split_hashes": {}, "split_counts": {},
        "leak_audit": {"leaks_detected": None, "status": None},
    }
    runs: dict[str, Any] = {
        "total_runs": 0, "arm_run_counts": {}, "evidence_tier": None, "evidence_tiers_observed": [],
        "human_verified": False, "arm_metrics": [],
        "telemetry": {
            "actual_tokens": None, "actual_input_tokens": None, "actual_output_tokens": None,
            "actual_total_tokens": None, "actual_cost_usd": None,
            "estimated_tokens_total": None, "estimated_tokens_label": "estimated_local_heuristic",
        },
    }
    candidates: dict[str, Any] = {
        "total_count": 0, "quarantined_count": 0, "active_count": 0, "rejected_count": 0, "conflict_count": 0, "items": [],
    }
    gate_status: dict[str, Any] = {
        "present": False, "verdict": None, "evaluated_at": None,
        "manifest_version": None, "manifest_sha256": None, "stale": False, "checks": {},
    }

    if explicit and not target_dir.is_dir():
        errors.append(f"Requested AEGL artifact directory does not exist: {_rel_display(target_dir, root, crsi_dir)}")

    m_path = target_dir / "manifest.json"
    if not m_path.is_file() and not explicit and (root / FALLBACK_BENCHMARK_MANIFEST_RELPATH).is_file():
        m_path = (root / FALLBACK_BENCHMARK_MANIFEST_RELPATH).resolve()
    if m_path.is_file():
        rel = _rel_display(m_path, root, crsi_dir)
        try:
            benchmark, sha = _parse_manifest(m_path)
            source_artifacts.append({"role": "benchmark_manifest", "path": rel, "status": "ok", "sha256": sha})
        except (ValueError, OSError) as exc:
            errors.append(str(exc))
            source_artifacts.append({"role": "benchmark_manifest", "path": rel, "status": "error", "sha256": None})

    for role, names, parser in (
        ("aegl_runs", ("runs.jsonl", "aegl_runs.jsonl"), _parse_runs),
        ("aegl_candidates", ("candidates.jsonl", "quarantine.jsonl"), lambda p: _parse_candidates(p, root)),
    ):
        found = next((target_dir / nm for nm in names if (target_dir / nm).is_file()), None)
        if found is None:
            continue
        rel = _rel_display(found, root, crsi_dir)
        try:
            parsed, p_errs, sha = parser(found)
            if role == "aegl_runs":
                runs = parsed
            else:
                candidates = parsed
            errors.extend(p_errs)
            source_artifacts.append({"role": role, "path": rel, "status": "error" if p_errs else "ok", "sha256": sha})
        except (ValueError, OSError) as exc:
            errors.append(str(exc))
            source_artifacts.append({"role": role, "path": rel, "status": "error", "sha256": None})

    g_path = next((target_dir / nm for nm in ("gate_status.json", "verdict.json") if (target_dir / nm).is_file()), None)
    if g_path is not None:
        rel = _rel_display(g_path, root, crsi_dir)
        try:
            gate_status, g_errs, sha = _parse_gate_status(g_path, benchmark)
            errors.extend(g_errs)
            source_artifacts.append({"role": "aegl_gate_status", "path": rel, "status": "error" if g_errs else "ok", "sha256": sha})
        except (ValueError, OSError) as exc:
            errors.append(str(exc))
            source_artifacts.append({"role": "aegl_gate_status", "path": rel, "status": "error", "sha256": None})

    if errors:
        state, fail_closed = "error", True
        gate_status["verdict"] = FAIL_CLOSED_VERDICT
    elif not source_artifacts:
        state, fail_closed = "empty", False
        warnings.append("No AEGL artifacts yet (honest empty/null state until Phase 1.2/2.2 populate artifacts).")
    else:
        state, fail_closed = "ok", False

    return {
        "schema": AEGL_FEED_SCHEMA, "schema_version": AEGL_FEED_SCHEMA_VERSION,
        "project_id": root.name, "generated_at": generated_at or datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "null_telemetry_contract": NULL_TELEMETRY_CONTRACT, "state": state, "fail_closed": fail_closed,
        "has_runs": runs["total_runs"] > 0, "errors": errors, "warnings": warnings,
        "artifact_root": _rel_display(target_dir, root, crsi_dir), "source_artifacts": source_artifacts,
        "benchmark": benchmark, "runs": runs, "candidates": candidates, "gate_status": gate_status,
        "promotion": get_promotion_state(root, aegl_dir=target_dir),
    }


def export_aegl_feed_json(feed: Mapping[str, Any]) -> str:
    """Serialize AEGL feed payload as canonical sorted-key UTF-8 JSON (`allow_nan=False`, LF)."""
    return json.dumps(dict(feed), indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n"
