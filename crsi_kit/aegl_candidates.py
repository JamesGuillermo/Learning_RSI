"""Quarantined Candidate Store & Post-Task Proposer Hook (AEGL Ticket 3.1).

100% zero-dependency Python 3.11+ stdlib (`<= 450` lines):
- Stores quarantined candidate rules in `<project_dir>/.crsi_aegl/candidates.jsonl`.
- Drafts structured candidates solely from recorded evaluated task outcomes & diffs
  (or explicitly supplied untrusted external drafts). Zero cloud calls, zero auto-promotion.
- Enforces required schema fields, size caps, sanitization, relative-only scope patterns,
  provenance verification against `sim_ledger.json`, holdout-ref refusal (INV-02),
  deduplication with conflict retention (INV-06), executable-target refusal (INV-07),
  and multi-evidence minimum before any candidate may leave quarantine.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
from typing import Any

from crsi_kit.promotion_firewall import UNVERIFIED_CANDIDATE_TAG, tag_unverified_candidate
from crsi_kit.sim_store import atomic_write_text, file_lock, load_ledger, sanitize_text

AEGL_CANDIDATE_SCHEMA = "crsi.aegl_candidate.v1"
DEFAULT_AEGL_DIRNAME = ".crsi_aegl"
CANDIDATES_FILENAME = "candidates.jsonl"
CANDIDATES_LOCK_FILENAME = ".candidates.lock"
DEFAULT_MANIFEST_RELPATH = "examples/aegl_bench/manifest.json"
DEFAULT_TTL_DAYS = 30
MAX_TTL_DAYS = 365
MAX_CANDIDATES = 500
MAX_LINE_BYTES = 8192
MAX_FIELD_CHARS = 480
MAX_LIST_ITEMS = 24
MIN_SUPPORTING_EVIDENCE = 2

VALID_STATUSES = frozenset({"quarantined", "active", "rejected", "contested", "archived", "superseded"})
_ABS_WIN_PATH_RE = re.compile(r"^[A-Za-z]:[\\/]")
_REDACTED_TOKEN_RE = re.compile(r"\[(?:REDACTED_EMAIL|REDACTED_SECRET|USER_HOME|DRIVE_URL)\]")
_EXEC_TARGET_PREFIXES = ("crsi_kit/", "eval_suite/", "docs/adr/", "examples/aegl_bench/", ".github/")
_EXEC_TARGET_SUFFIXES = (".py", ".sh", ".ps1", ".bat", ".exe", ".yaml", ".yml")

__all__ = [
    "AEGL_CANDIDATE_SCHEMA", "CANDIDATES_FILENAME", "DEFAULT_AEGL_DIRNAME",
    "DEFAULT_TTL_DAYS", "MIN_SUPPORTING_EVIDENCE", "VALID_STATUSES",
    "candidates_path_for", "check_candidate_exit_eligibility",
    "draft_candidate_from_outcome", "emit_post_task_candidate",
    "load_candidates", "load_holdout_refs", "record_candidate", "validate_candidate",
]


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def _parse_iso(ts: str | None) -> datetime | None:
    raw = str(ts or "").strip()
    if not raw:
        return None
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def candidates_path_for(project_dir: str | Path, *, aegl_dir: str | Path | None = None) -> Path:
    """Return path to `.crsi_aegl/candidates.jsonl` for a project."""
    root = Path(project_dir).resolve()
    return (Path(aegl_dir).resolve() if aegl_dir else (root / DEFAULT_AEGL_DIRNAME)) / CANDIDATES_FILENAME


def _lock_path_for(cand_path: Path) -> Path:
    return cand_path.with_name(CANDIDATES_LOCK_FILENAME)


def _clean_text(value: Any, *, field: str, max_chars: int = MAX_FIELD_CHARS) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if sanitize_text(text) != text:
        raise ValueError(f"Unscrubbed secret, email, home path, or URL in field '{field}'.")
    if _REDACTED_TOKEN_RE.search(text):
        raise ValueError(f"Redacted placeholder token forbidden in field '{field}'.")
    if len(text) > max_chars:
        raise ValueError(f"Field '{field}' exceeds size cap ({len(text)} > {max_chars} chars).")
    return text


def _clean_str_list(items: Any, *, field: str, max_items: int = MAX_LIST_ITEMS, max_chars: int = 160) -> list[str]:
    if items is None:
        return []
    if isinstance(items, str):
        raw_list = [items]
    elif isinstance(items, (list, tuple, set)):
        raw_list = list(items)
    else:
        raise ValueError(f"Field '{field}' must be a list of strings.")
    if len(raw_list) > max_items:
        raise ValueError(f"Field '{field}' exceeds max list length ({len(raw_list)} > {max_items}).")
    out: list[str] = []
    for item in raw_list:
        val = _clean_text(item, field=field, max_chars=max_chars)
        if val and val not in out:
            out.append(val)
    return out


def _is_relative_pattern(pattern: str) -> bool:
    cleaned = str(pattern or "").replace("\\", "/").strip()
    if not cleaned:
        return False
    if cleaned.startswith("/") or _ABS_WIN_PATH_RE.match(cleaned) or ".." in Path(cleaned).parts or _REDACTED_TOKEN_RE.search(cleaned):
        return False
    return sanitize_text(cleaned) == cleaned


_WILDCARD_ONLY_RE = re.compile(r"^(?:\./)?(?:[\*\./])+$")


def _targets_executable_or_policy(scope: Mapping[str, Any], action: str) -> bool:
    for pat in (str(p or "").replace("\\", "/").strip().lower() for p in (scope.get("path_patterns") or [])):
        if "*" in pat and _WILDCARD_ONLY_RE.match(pat):
            return True
        if any(pat.startswith(pref) for pref in _EXEC_TARGET_PREFIXES):
            if pat.endswith(_EXEC_TARGET_SUFFIXES) or pat.startswith(("examples/aegl_bench/", "docs/adr/")):
                return True
    act_low = action.lower()
    return any(tok in act_low for tok in ("edit eval_suite/", "modify eval_suite/", "disable firewall", "auto-promote"))


def load_holdout_refs(project_dir: str | Path, *, manifest_path: str | Path | None = None) -> tuple[frozenset[str], frozenset[str]]:
    """Return `(holdout_task_ids, holdout_answer_tokens)` from benchmark manifest for INV-02."""
    path = Path(manifest_path).resolve() if manifest_path else (Path(project_dir).resolve() / DEFAULT_MANIFEST_RELPATH)
    if not path.is_file():
        return frozenset(), frozenset()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return frozenset(), frozenset()
    if not isinstance(data, Mapping):
        return frozenset(), frozenset()
    task_ids: set[str] = set()
    answer_tokens: set[str] = set()
    for task in data.get("tasks") or []:
        if not isinstance(task, Mapping) or "holdout" not in str(task.get("split") or "").strip().lower():
            continue
        tid = str(task.get("task_id") or "").strip()
        if tid:
            task_ids.add(tid)
        for tok in task.get("answer_tokens") or []:
            st = str(tok or "").strip()
            if len(st) >= 4:
                answer_tokens.add(st)
    return frozenset(task_ids), frozenset(answer_tokens)


def _check_no_holdout_leak(candidate: Mapping[str, Any], holdout_task_ids: Iterable[str], holdout_tokens: Iterable[str]) -> None:
    if not holdout_task_ids and not holdout_tokens:
        return
    blob_low = json.dumps(dict(candidate), sort_keys=True, ensure_ascii=False).lower()
    for tid in holdout_task_ids:
        if tid and tid.lower() in blob_low:
            raise ValueError(f"INV-02 holdout leakage blocked: references holdout task_id '{tid}'.")
    for tok in holdout_tokens:
        if tok and tok.lower() in blob_low:
            raise ValueError(f"INV-02 holdout leakage blocked: contains holdout answer token '{tok}'.")


def _load_ledger_ids(project_dir: str | Path, ledger_name: str = "sim_ledger.json") -> set[str] | None:
    path = Path(project_dir).resolve() / ledger_name
    if not path.is_file():
        return None
    data = load_ledger(path)
    return {str(e.get("id") or "").strip() for e in (data.get("entries") or []) if isinstance(e, Mapping) and str(e.get("id") or "").strip()}


def _candidate_fingerprint(when: str, action: str, scope: Mapping[str, Any]) -> str:
    norm_scope = json.dumps({"stack_tags": sorted(scope.get("stack_tags") or []), "path_patterns": sorted(scope.get("path_patterns") or [])}, sort_keys=True)
    raw = "||".join((" ".join(when.lower().split()), " ".join(action.lower().split()), norm_scope))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def validate_candidate(
    raw: Mapping[str, Any],
    *,
    project_dir: str | Path | None = None,
    ledger_name: str = "sim_ledger.json",
    manifest_path: str | Path | None = None,
    verify_provenance: bool = True,
    now: datetime | None = None,
    allow_executable_target: bool = False,
) -> dict[str, Any]:
    """Validate, sanitize, and force-quarantine a candidate rule payload."""
    if not isinstance(raw, Mapping):
        raise ValueError("Candidate must be a JSON object/mapping.")
    when = _clean_text(raw.get("when"), field="when")
    action = _clean_text(raw.get("action"), field="action")
    rationale = _clean_text(raw.get("rationale"), field="rationale")
    expected_behavior = _clean_text(raw.get("expected_behavior"), field="expected_behavior")
    for fname, fval in (("when", when), ("action", action), ("rationale", rationale), ("expected_behavior", expected_behavior)):
        if not fval:
            raise ValueError(f"Missing required candidate field: '{fname}'.")

    raw_scope = raw.get("scope")
    if not isinstance(raw_scope, Mapping):
        raise ValueError("Missing or invalid required candidate field: 'scope' (must be an object).")
    stack_tags = _clean_str_list(raw_scope.get("stack_tags"), field="scope.stack_tags")
    path_patterns = _clean_str_list(raw_scope.get("path_patterns"), field="scope.path_patterns")
    for idx, pat in enumerate(path_patterns):
        if not _is_relative_pattern(pat):
            raise ValueError(f"Non-relative or unsafe path pattern at scope.path_patterns[{idx}].")
    if not stack_tags and not path_patterns:
        raise ValueError("Candidate 'scope' must include at least one stack_tag or relative path_pattern.")
    scope = {"stack_tags": stack_tags, "path_patterns": path_patterns}

    if not allow_executable_target and _targets_executable_or_policy(scope, action):
        raise ValueError("INV-07 bounded autonomy violation: executable code/evaluator target refused.")
    if "exceptions" not in raw or raw.get("exceptions") is None:
        raise ValueError("Missing required candidate field: 'exceptions' (explicit list required).")
    exceptions = _clean_str_list(raw.get("exceptions"), field="exceptions")
    supporting_sim_ids = _clean_str_list(raw.get("supporting_sim_ids"), field="supporting_sim_ids", max_chars=48)
    contradictory_sim_ids = _clean_str_list(raw.get("contradictory_sim_ids"), field="contradictory_sim_ids", max_chars=48)
    if not supporting_sim_ids and not contradictory_sim_ids:
        raise ValueError("Candidate must cite at least one SIM ID (self-rationale-only refused).")

    ref_now = now or _utc_now()
    ttl_days = raw.get("ttl_days", DEFAULT_TTL_DAYS)
    if isinstance(ttl_days, bool) or not isinstance(ttl_days, int) or ttl_days < 1 or ttl_days > MAX_TTL_DAYS:
        raise ValueError(f"Invalid 'ttl_days': must be int in [1, {MAX_TTL_DAYS}].")
    expires_at = _clean_text(raw.get("expires_at"), field="expires_at", max_chars=64)
    if expires_at and _parse_iso(expires_at) is None:
        raise ValueError("Invalid 'expires_at': expected ISO-8601 timestamp.")
    expires_at = expires_at or _iso_utc(ref_now + timedelta(days=ttl_days))
    created_at = _clean_text(raw.get("created_at"), field="created_at", max_chars=64) or _iso_utc(ref_now)
    source_mode = _clean_text(raw.get("source_mode") or "post_task_hook", field="source_mode", max_chars=64)
    origin_task = _clean_text(raw.get("origin_task"), field="origin_task", max_chars=120) or None

    fingerprint = _candidate_fingerprint(when, action, scope)
    cid = _clean_text(raw.get("candidate_id"), field="candidate_id", max_chars=64) or f"CAND-{fingerprint[:10]}"
    has_conflict = bool(contradictory_sim_ids) or bool(set(supporting_sim_ids) & set(contradictory_sim_ids))
    candidate: dict[str, Any] = tag_unverified_candidate(
        {
            "schema": AEGL_CANDIDATE_SCHEMA, "candidate_id": cid, "fingerprint": fingerprint,
            "status": "quarantined", "tag": UNVERIFIED_CANDIDATE_TAG,
            "when": when, "action": action, "rationale": rationale, "scope": scope, "exceptions": exceptions,
            "supporting_sim_ids": supporting_sim_ids, "contradictory_sim_ids": contradictory_sim_ids,
            "expected_behavior": expected_behavior, "ttl_days": ttl_days,
            "created_at": created_at, "expires_at": expires_at,
            "has_conflict": has_conflict,
            "conflict_reason": f"contradictory_sim_ids={','.join(contradictory_sim_ids)}" if has_conflict else None,
            "source_mode": source_mode, "origin_task": origin_task,
        }
    )
    candidate["scope"] = scope
    candidate["scope_authority"] = "quarantined_candidate"

    if project_dir is not None:
        h_ids, h_toks = load_holdout_refs(project_dir, manifest_path=manifest_path)
        _check_no_holdout_leak(candidate, h_ids, h_toks)
        if verify_provenance:
            ledger_ids = _load_ledger_ids(project_dir, ledger_name=ledger_name)
            if ledger_ids is not None:
                missing = [sid for sid in (supporting_sim_ids + contradictory_sim_ids) if sid not in ledger_ids]
                if missing:
                    raise ValueError(f"Unverified SIM provenance IDs: {', '.join(missing)}.")
    if len(json.dumps(candidate, sort_keys=True, ensure_ascii=False).encode("utf-8")) > MAX_LINE_BYTES:
        raise ValueError(f"Serialized candidate exceeds line byte cap ({MAX_LINE_BYTES} bytes).")
    return candidate


def check_candidate_exit_eligibility(
    candidate: Mapping[str, Any],
    *,
    project_dir: str | Path | None = None,
    ledger_name: str = "sim_ledger.json",
    now: datetime | None = None,
) -> dict[str, Any]:
    """Fail-closed check determining whether a candidate meets minimum quarantine-exit criteria."""
    reasons: list[str] = []
    if candidate.get("status") != "quarantined":
        reasons.append(f"unexpected_status:{candidate.get('status')}")
    sup = [str(s).strip() for s in (candidate.get("supporting_sim_ids") or []) if str(s).strip()]
    con = [str(s).strip() for s in (candidate.get("contradictory_sim_ids") or []) if str(s).strip()]
    if not sup:
        reasons.append("self_rationale_only_no_supporting_sim_ids")
    elif len(set(sup)) < MIN_SUPPORTING_EVIDENCE:
        reasons.append(f"insufficient_supporting_evidence:{len(set(sup))}<{MIN_SUPPORTING_EVIDENCE}")
    if con or candidate.get("has_conflict"):
        reasons.append("contradictory_evidence_present")
    if project_dir is not None:
        ledger_ids = _load_ledger_ids(project_dir, ledger_name=ledger_name)
        if ledger_ids is not None:
            missing = [s for s in set(sup + con) if s not in ledger_ids]
            if missing:
                reasons.append(f"unverified_sim_refs:{','.join(sorted(missing))}")
    exp = _parse_iso(str(candidate.get("expires_at") or ""))
    if exp is None:
        reasons.append("missing_or_invalid_expires_at")
    elif exp <= (now or _utc_now()):
        reasons.append("candidate_expired")
    return {"eligible_for_gate": len(reasons) == 0, "reasons": reasons}


def load_candidates(project_dir: str | Path, *, aegl_dir: str | Path | None = None) -> list[dict[str, Any]]:
    """Load all candidate records from `.crsi_aegl/candidates.jsonl`."""
    path = candidates_path_for(project_dir, aegl_dir=aegl_dir)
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


def record_candidate(
    project_dir: str | Path,
    raw: Mapping[str, Any],
    *,
    aegl_dir: str | Path | None = None,
    ledger_name: str = "sim_ledger.json",
    manifest_path: str | Path | None = None,
    verify_provenance: bool = True,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Validate, deduplicate, and atomically store a quarantined candidate."""
    candidate = validate_candidate(
        raw, project_dir=project_dir, ledger_name=ledger_name,
        manifest_path=manifest_path, verify_provenance=verify_provenance, now=now,
    )
    path = candidates_path_for(project_dir, aegl_dir=aegl_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    with file_lock(_lock_path_for(path)):
        existing = load_candidates(project_dir, aegl_dir=aegl_dir)
        deduplicated = False
        for idx, row in enumerate(existing):
            if row.get("fingerprint") == candidate["fingerprint"]:
                merged_sup = sorted(set(row.get("supporting_sim_ids") or []) | set(candidate["supporting_sim_ids"]))
                merged_con = sorted(set(row.get("contradictory_sim_ids") or []) | set(candidate["contradictory_sim_ids"]))
                has_conflict = bool(merged_con)
                row = dict(row)
                row.update({
                    "supporting_sim_ids": merged_sup, "contradictory_sim_ids": merged_con,
                    "has_conflict": has_conflict,
                    "conflict_reason": f"contradictory_sim_ids={','.join(merged_con)}" if has_conflict else None,
                    "status": "quarantined", "verification_status": "unverified_candidate",
                    "updated_at": candidate["created_at"],
                })
                existing[idx] = row
                candidate = row
                deduplicated = True
                break
        if not deduplicated:
            if len(existing) >= MAX_CANDIDATES:
                raise ValueError(f"Quarantined candidate store at capacity ({MAX_CANDIDATES}).")
            existing.append(candidate)
        atomic_write_text(path, "\n".join(json.dumps(r, sort_keys=True, ensure_ascii=False) for r in existing) + "\n")
    return {"candidate": candidate, "deduplicated": deduplicated, "path": str(path)}


def draft_candidate_from_outcome(
    sim_entry: Mapping[str, Any],
    *,
    diff_summary: str | None = None,
    external_draft: Mapping[str, Any] | None = None,
    ttl_days: int = DEFAULT_TTL_DAYS,
) -> dict[str, Any]:
    """Draft a quarantined candidate solely from an evaluated outcome (or untrusted external draft)."""
    sim_id = str(sim_entry.get("id") or "").strip()
    if not sim_id:
        raise ValueError("sim_entry must include a non-empty 'id' (SIM-XXXX).")
    verdict = str(sim_entry.get("verdict") or "").strip()
    sup, con = ([sim_id], []) if verdict == "Accepted" else ([], [sim_id]) if verdict == "Rejected" else ([], [])
    if external_draft is not None:
        merged = dict(external_draft)
        merged["supporting_sim_ids"] = sorted(set(list(merged.get("supporting_sim_ids") or []) + sup))
        merged["contradictory_sim_ids"] = sorted(set(list(merged.get("contradictory_sim_ids") or []) + con))
        merged["status"] = "quarantined"
        merged.setdefault("ttl_days", ttl_days)
        merged.setdefault("source_mode", "untrusted_external_draft")
        merged.setdefault("origin_task", str(sim_entry.get("problem_id") or "").strip() or None)
        return merged

    target = str(sim_entry.get("target") or "").strip()
    stack_tags = [str(t).strip() for t in (sim_entry.get("stack_tags") or []) if str(t).strip()]
    path_pats = [t.strip().replace("\\", "/") for t in target.split(",") if _is_relative_pattern(t.strip())]
    rationale = str(sim_entry.get("rationale") or "").strip()
    observed = str(sim_entry.get("observed_outcome") or "").strip()
    if diff_summary:
        observed = f"{observed} [diff: {diff_summary.strip()}]"[:MAX_FIELD_CHARS]
    problem_id = str(sim_entry.get("problem_id") or "evaluated_task").strip()
    action_prefix = "apply pattern" if verdict == "Accepted" else "avoid failed pattern"
    return {
        "when": f"when working on {problem_id} ({', '.join(stack_tags) or 'repo'})"[:MAX_FIELD_CHARS],
        "action": f"{action_prefix} from {problem_id}: {rationale}"[:MAX_FIELD_CHARS],
        "rationale": (observed or rationale)[:MAX_FIELD_CHARS],
        "scope": {"stack_tags": stack_tags or ["python"], "path_patterns": path_pats[:8]},
        "exceptions": [], "supporting_sim_ids": sup, "contradictory_sim_ids": con,
        "expected_behavior": f"future {problem_id} evaluations pass without regressing baseline_score"[:MAX_FIELD_CHARS],
        "ttl_days": ttl_days, "source_mode": "post_task_hook", "origin_task": problem_id,
    }


def emit_post_task_candidate(
    project_dir: str | Path,
    sim_entry: Mapping[str, Any],
    *,
    diff_summary: str | None = None,
    external_draft: Mapping[str, Any] | None = None,
    aegl_dir: str | Path | None = None,
) -> dict[str, Any] | None:
    """Best-effort opt-in hook emitting a quarantined candidate after an evaluated task."""
    if str(sim_entry.get("verdict") or "") not in ("Accepted", "Rejected"):
        return None
    draft = draft_candidate_from_outcome(sim_entry, diff_summary=diff_summary, external_draft=external_draft)
    return record_candidate(project_dir, draft, aegl_dir=aegl_dir, verify_provenance=True)
