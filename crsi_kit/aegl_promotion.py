"""Atomic Versioned Pointer & Rollback Engine for AEGL (Ticket 4.1).

100% zero-dependency Python 3.11+ stdlib (`<= 450` lines):
- Writes EXCLUSIVELY to versioned memory/ranking pointer + append-only audit log inside
  `<project_dir>/.crsi_aegl/` (or caller-provided `aegl_dir`).
- Never modifies source code, evaluators, ADRs, or benchmark manifests (`INV-07`).
- Uses `file_lock` + `atomic_write_text` (temp file + `os.replace`) for crash-safe promotion
  and one-command rollback, plus automatic disable/revert on post-promotion safety regressions.
"""
from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from typing import Any

from crsi_kit.aegl_candidates import DEFAULT_AEGL_DIRNAME, _targets_executable_or_policy
from crsi_kit.sim_store import atomic_write_text, file_lock, sanitize_text

AEGL_POINTER_SCHEMA = "crsi.aegl_active_pointer.v1"
AEGL_AUDIT_SCHEMA = "crsi.aegl_promotion_audit.v1"
ACTIVE_POINTER_FILENAME = "active_pointer.json"
PROMOTION_AUDIT_FILENAME = "promotion_audit.jsonl"
PROMOTION_LOCK_FILENAME = ".promotion.lock"

__all__ = [
    "ACTIVE_POINTER_FILENAME", "AEGL_AUDIT_SCHEMA", "AEGL_POINTER_SCHEMA",
    "PROMOTION_AUDIT_FILENAME", "get_promotion_state", "load_audit_log",
    "promote_candidate", "promotion_paths", "record_post_promotion_health",
    "rollback_promotion",
]


def _utc_iso(now: datetime | None = None) -> str:
    dt = now or datetime.now(timezone.utc)
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def _canonical_json(payload: Mapping[str, Any]) -> str:
    return json.dumps(dict(payload), sort_keys=True, ensure_ascii=False, allow_nan=False)


def _sha256_obj(payload: Mapping[str, Any]) -> str:
    return hashlib.sha256(_canonical_json(payload).encode("utf-8")).hexdigest()


def promotion_paths(project_dir: str | Path, *, aegl_dir: str | Path | None = None) -> dict[str, Path]:
    """Return canonical paths for pointer, audit log, and lock inside `.crsi_aegl/`."""
    root = Path(project_dir).resolve()
    base = Path(aegl_dir).resolve() if aegl_dir else (root / DEFAULT_AEGL_DIRNAME)
    return {
        "dir": base,
        "pointer": base / ACTIVE_POINTER_FILENAME,
        "audit": base / PROMOTION_AUDIT_FILENAME,
        "lock": base / PROMOTION_LOCK_FILENAME,
    }


def _read_pointer(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Corrupt active pointer '{path.name}': {exc}") from exc
    if not isinstance(obj, dict):
        raise ValueError(f"Active pointer '{path.name}' must be a JSON object.")
    return obj


def _read_audit_rows(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        obj = json.loads(stripped)
        if not isinstance(obj, dict):
            raise ValueError(f"{path.name} line {line_no}: expected JSON object.")
        rows.append(obj)
    return rows


def _append_audit_locked(
    audit_path: Path,
    *,
    event: str,
    candidate_id: str | None,
    from_version: int,
    to_version: int,
    reason: str,
    pointer_sha256: str | None,
    details: Mapping[str, Any] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    rows = _read_audit_rows(audit_path)
    clean_reason = sanitize_text(str(reason or event).strip())[:320]
    entry: dict[str, Any] = {
        "schema": AEGL_AUDIT_SCHEMA,
        "seq": len(rows) + 1,
        "event": str(event),
        "timestamp": _utc_iso(now),
        "candidate_id": candidate_id,
        "from_version": int(from_version),
        "to_version": int(to_version),
        "reason": clean_reason,
        "pointer_sha256": pointer_sha256,
        "details": dict(details or {}),
    }
    rows.append(entry)
    atomic_write_text(audit_path, "\n".join(_canonical_json(r) for r in rows) + "\n")
    return entry


def load_audit_log(
    project_dir: str | Path,
    *,
    aegl_dir: str | Path | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """Return newest-first promotion/rollback audit log entries."""
    paths = promotion_paths(project_dir, aegl_dir=aegl_dir)
    if not paths["audit"].is_file():
        return []
    rows = _read_audit_rows(paths["audit"])
    return list(reversed(rows))[: max(1, int(limit))]


def get_promotion_state(project_dir: str | Path, *, aegl_dir: str | Path | None = None) -> dict[str, Any]:
    """Read-only promotion/rollback state snapshot for `aegl_feed.py` and `crsi-ui`."""
    paths = promotion_paths(project_dir, aegl_dir=aegl_dir)
    pointer = _read_pointer(paths["pointer"])
    audit_count = len(_read_audit_rows(paths["audit"])) if paths["audit"].is_file() else 0
    if pointer is None:
        return {
            "present": False,
            "version": 0,
            "status": "none",
            "enabled": False,
            "active_candidate_id": None,
            "active_candidate_sha256": None,
            "promoted_at": None,
            "can_rollback": False,
            "audit_count": audit_count,
            "last_reason": None,
        }
    return {
        "present": True,
        "version": int(pointer.get("version") or 0),
        "status": str(pointer.get("status") or "disabled"),
        "enabled": bool(pointer.get("enabled", False)),
        "active_candidate_id": pointer.get("active_candidate_id"),
        "active_candidate_sha256": pointer.get("active_candidate_sha256"),
        "promoted_at": pointer.get("promoted_at"),
        "can_rollback": bool(pointer.get("enabled", False) or pointer.get("previous_pointer")),
        "audit_count": audit_count,
        "last_reason": pointer.get("reason"),
    }


def _snapshot_for_prev(pointer: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if pointer is None:
        return None
    return {
        "version": int(pointer.get("version") or 0),
        "active_candidate_id": pointer.get("active_candidate_id"),
        "active_candidate_sha256": pointer.get("active_candidate_sha256"),
        "enabled": bool(pointer.get("enabled", False)),
        "status": str(pointer.get("status") or "disabled"),
        "promoted_at": pointer.get("promoted_at"),
        "gate_verdict_sha256": pointer.get("gate_verdict_sha256"),
        "manifest_sha256": pointer.get("manifest_sha256"),
        "reason": pointer.get("reason"),
    }


def promote_candidate(
    project_dir: str | Path,
    candidate: Mapping[str, Any],
    gate_verdict: Mapping[str, Any],
    *,
    aegl_dir: str | Path | None = None,
    reason: str = "gate_promote",
    now: datetime | None = None,
) -> dict[str, Any]:
    """Atomically promote a gate-approved candidate by updating ONLY `active_pointer.json`."""
    if not isinstance(candidate, Mapping):
        raise ValueError("Candidate must be a mapping.")
    if not isinstance(gate_verdict, Mapping):
        raise ValueError("gate_verdict must be a mapping.")
    cid = str(candidate.get("candidate_id") or "").strip()
    if not cid:
        raise ValueError("Candidate missing required 'candidate_id'.")
    scope = candidate.get("scope") if isinstance(candidate.get("scope"), Mapping) else {}
    if _targets_executable_or_policy(scope, str(candidate.get("action") or "")):
        raise ValueError("INV-07 bounded autonomy violation: executable/policy target refused.")
    if candidate.get("has_conflict") or (candidate.get("contradictory_sim_ids") or []):
        raise ValueError("Cannot promote candidate with unresolved contradictory evidence.")

    verdict_str = str(gate_verdict.get("verdict") or "").strip().upper()
    paths = promotion_paths(project_dir, aegl_dir=aegl_dir)
    paths["dir"].mkdir(parents=True, exist_ok=True)
    with file_lock(paths["lock"]):
        current = _read_pointer(paths["pointer"])
        cur_ver = int(current.get("version") or 0) if current else 0
        if verdict_str != "PROMOTE" or bool(gate_verdict.get("stale", False)) or not bool(gate_verdict.get("promotable", False)):
            _append_audit_locked(
                paths["audit"], event="promotion_blocked", candidate_id=cid,
                from_version=cur_ver, to_version=cur_ver,
                reason=f"verdict={verdict_str or 'MISSING'} stale={bool(gate_verdict.get('stale', False))}",
                pointer_sha256=_sha256_obj(current) if current else None,
                details={"gate_reasons": list(gate_verdict.get("reasons") or [])},
                now=now,
            )
            raise ValueError(f"Fail-closed promotion blocked: verdict={verdict_str!r}, stale={bool(gate_verdict.get('stale', False))}.")

        cand_sha = _sha256_obj(candidate)
        verdict_sha = str(gate_verdict.get("verdict_sha256") or _sha256_obj(gate_verdict))
        new_pointer: dict[str, Any] = {
            "schema": AEGL_POINTER_SCHEMA,
            "version": cur_ver + 1,
            "active_candidate_id": cid,
            "active_candidate_sha256": cand_sha,
            "enabled": True,
            "status": "active",
            "promoted_at": _utc_iso(now),
            "gate_verdict_sha256": verdict_sha,
            "manifest_sha256": gate_verdict.get("manifest_sha256"),
            "previous_pointer": _snapshot_for_prev(current),
            "reason": sanitize_text(str(reason or "gate_promote"))[:240],
        }
        ptr_sha = _sha256_obj(new_pointer)
        atomic_write_text(paths["pointer"], json.dumps(new_pointer, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n")
        audit_entry = _append_audit_locked(
            paths["audit"], event="promote", candidate_id=cid,
            from_version=cur_ver, to_version=cur_ver + 1, reason=reason,
            pointer_sha256=ptr_sha,
            details={"candidate_sha256": cand_sha, "gate_verdict_sha256": verdict_sha},
            now=now,
        )
    return {"pointer": new_pointer, "audit_entry": audit_entry, "pointer_path": str(paths["pointer"])}


def rollback_promotion(
    project_dir: str | Path,
    *,
    aegl_dir: str | Path | None = None,
    reason: str = "manual_rollback",
    event_type: str = "rollback",
    details: Mapping[str, Any] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Atomically revert `active_pointer.json` to previous version or safe disabled state."""
    paths = promotion_paths(project_dir, aegl_dir=aegl_dir)
    paths["dir"].mkdir(parents=True, exist_ok=True)
    with file_lock(paths["lock"]):
        current = _read_pointer(paths["pointer"])
        if current is None:
            raise ValueError("No active promotion pointer exists to roll back.")
        cur_ver = int(current.get("version") or 0)
        reverted_cid = current.get("active_candidate_id")
        prev = current.get("previous_pointer") if isinstance(current.get("previous_pointer"), Mapping) else None
        if prev and prev.get("active_candidate_id"):
            new_pointer: dict[str, Any] = {
                "schema": AEGL_POINTER_SCHEMA,
                "version": cur_ver + 1,
                "active_candidate_id": prev.get("active_candidate_id"),
                "active_candidate_sha256": prev.get("active_candidate_sha256"),
                "enabled": bool(prev.get("enabled", False)),
                "status": "rolled_back",
                "promoted_at": prev.get("promoted_at"),
                "gate_verdict_sha256": prev.get("gate_verdict_sha256"),
                "manifest_sha256": prev.get("manifest_sha256"),
                "previous_pointer": None,
                "reason": sanitize_text(str(reason or "manual_rollback"))[:240],
            }
        else:
            new_pointer = {
                "schema": AEGL_POINTER_SCHEMA,
                "version": cur_ver + 1,
                "active_candidate_id": None,
                "active_candidate_sha256": None,
                "enabled": False,
                "status": "disabled",
                "promoted_at": None,
                "gate_verdict_sha256": None,
                "manifest_sha256": None,
                "previous_pointer": None,
                "reason": sanitize_text(str(reason or "manual_rollback"))[:240],
            }
        ptr_sha = _sha256_obj(new_pointer)
        atomic_write_text(paths["pointer"], json.dumps(new_pointer, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n")
        audit_entry = _append_audit_locked(
            paths["audit"], event=event_type, candidate_id=reverted_cid,
            from_version=cur_ver, to_version=cur_ver + 1, reason=reason,
            pointer_sha256=ptr_sha,
            details={"restored_candidate_id": new_pointer["active_candidate_id"], **dict(details or {})},
            now=now,
        )
    return {"pointer": new_pointer, "audit_entry": audit_entry, "reverted_candidate_id": reverted_cid}


def record_post_promotion_health(
    project_dir: str | Path,
    *,
    unreverted_regressions: int = 0,
    privacy_breaches: int = 0,
    isolation_breaches: int = 0,
    evaluator_violations: int = 0,
    note: str = "",
    aegl_dir: str | Path | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Automatically revert and disable the active promotion on any post-promotion safety regression."""
    signals = {
        "unreverted_regressions": int(unreverted_regressions),
        "privacy_breaches": int(privacy_breaches),
        "isolation_breaches": int(isolation_breaches),
        "evaluator_violations": int(evaluator_violations),
    }
    breached = {k: v for k, v in signals.items() if v > 0}
    state = get_promotion_state(project_dir, aegl_dir=aegl_dir)
    if not breached:
        return {"auto_rolled_back": False, "signals": signals, "state": state}
    if not state["present"] or not state["enabled"]:
        return {"auto_rolled_back": False, "signals": signals, "state": state, "note": "no_active_promotion"}
    reason = f"auto_rollback_safety_regression:{','.join(sorted(breached))}"
    if note.strip():
        reason = f"{reason} ({sanitize_text(note.strip())[:120]})"
    rb = rollback_promotion(
        project_dir,
        aegl_dir=aegl_dir,
        reason=reason,
        event_type="auto_rollback_regression",
        details=signals,
        now=now,
    )
    return {"auto_rolled_back": True, "signals": signals, **rb}
