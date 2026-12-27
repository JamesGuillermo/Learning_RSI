"""Algorithmic Skill Activation, Decay & Reactivation Engine (Plan 13 — Track 13.2A).

100% zero-dependency Python 3.11+ stdlib (`<= 450` physical lines):
- ACT-R base-level activation: B_i = ln(sum_j max(t_j, eps)^(-d)), d=0.5.
- FSRS-inspired stability & retrievability with bounded 32-item access ring buffer.
- Composite score (0.0-100.0) blending normalized activation, Wilson lower-bound utility
  (reused from `crsi_kit.memory_outcome`), token query relevance, and contradiction penalty.
- Lifecycle states: `active`, `dormant`, `reactivated`, `quarantined`, `pruned_noise`.
- Verified skills NEVER hard-delete: inactive verified skills demote to 1-line dormant
  stubs (<= 160 chars) + linked gist ID and reactivate immediately on match or re-run.
- Optional `[ml]` reranker stub (`rank_skills_optional_ml`) gated on `sklearn_available()`
  and `>= 100` verified outcome records.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
from typing import Any

from crsi_kit.memory_outcome import wilson_lower_bound_score
from crsi_kit.ml_advisor import sklearn_available
from crsi_kit.sim_store import atomic_write_text, file_lock, resolve_home_dir, sanitize_text

SCHEMA_VERSION = "1"
GLOBAL_LIFECYCLE_REL, LOCAL_LIFECYCLE_REL = Path(".crsi") / "skill_lifecycle.json", Path(".crsi_local") / "skill_lifecycle.json"
LIFECYCLE_LOCK_NAME = ".crsi_skill_lifecycle.lock"
DEFAULT_DECAY, MIN_AGE_DAYS, MAX_AGE_DAYS, EMPTY_ACTIVATION = 0.5, 1.0 / 24.0, 36500.0, -5.0
DEFAULT_STABILITY_DAYS, MAX_STABILITY_DAYS = 7.0, 3650.0
MAX_ACCESS_TIMESTAMPS, MAX_STUB_CHARS = 32, 160
DORMANT_ACTIVATION_THRESHOLD, DORMANT_INACTIVITY_DAYS, NOISE_EXPIRY_DAYS = -1.5, 30.0, 14.0
CONTRADICTION_PENALTY_WEIGHT, NEUTRAL_WILSON_PRIOR, MIN_ML_OUTCOMES = 0.65, 50.0, 100  # 0.65 matches rule_store.py:435
VALID_STATES = frozenset({"active", "dormant", "reactivated", "quarantined", "pruned_noise"})
RETRIEVABLE_STATES = frozenset({"active", "reactivated"})
_TOKEN_RE = re.compile(r"[a-z0-9_]+")

__all__ = [
    "CONTRADICTION_PENALTY_WEIGHT", "DEFAULT_DECAY", "DEFAULT_STABILITY_DAYS",
    "DORMANT_ACTIVATION_THRESHOLD", "DORMANT_INACTIVITY_DAYS", "MAX_ACCESS_TIMESTAMPS",
    "MAX_STUB_CHARS", "MIN_AGE_DAYS", "MIN_ML_OUTCOMES", "NOISE_EXPIRY_DAYS",
    "RETRIEVABLE_STATES", "SCHEMA_VERSION", "VALID_STATES", "build_dormant_stub",
    "compute_actr_activation", "compute_composite_score", "compute_query_relevance",
    "compute_retrievability", "evaluate_skill_lifecycle", "load_lifecycle_store",
    "new_skill_lifecycle_record", "rank_skills_optional_ml", "reactivate_skill",
    "record_skill_access", "record_skill_outcome", "resolve_lifecycle_path",
    "save_lifecycle_store",
]


def _utc_now(now: datetime | None = None) -> datetime:
    if now is None:
        return datetime.now(timezone.utc)
    return now.replace(tzinfo=timezone.utc) if now.tzinfo is None else now.astimezone(timezone.utc)


def _utc_iso(dt: datetime | None = None) -> str:
    return _utc_now(dt).isoformat(timespec="seconds")


def _parse_iso_utc(raw: Any) -> datetime | None:
    if not isinstance(raw, str) or not (text := raw.strip()):
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _safe_nonneg_int(value: Any, default: int = 0) -> int:
    if isinstance(value, bool):
        return default
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return default


def _safe_finite_float(value: Any, default: float) -> float:
    if isinstance(value, bool):
        return default
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    return num if math.isfinite(num) else default


def _clean_single_line(text: Any, max_chars: int = MAX_STUB_CHARS) -> str:
    compact = re.sub(r"\s+", " ", " ".join(sanitize_text(str(text or "")).splitlines())).strip()
    if len(compact) <= max_chars:
        return compact
    return compact[:max_chars] if max_chars <= 3 else compact[: max_chars - 3].rstrip() + "..."


def _tokenize(text: Any) -> set[str]:
    return {tok for tok in _TOKEN_RE.findall(str(text or "").lower()) if len(tok) >= 2}


def resolve_lifecycle_path(
    project_dir: str | Path | None = None, *, scope: str = "project", home_dir: str | Path | None = None
) -> Path:
    """Resolve project (`.crsi_local/skill_lifecycle.json`) or global lifecycle store."""
    clean_scope = str(scope or "project").strip().lower()
    if clean_scope == "global":
        return resolve_home_dir(home_dir) / GLOBAL_LIFECYCLE_REL
    if clean_scope == "project":
        if project_dir is None or not str(project_dir).strip():
            raise ValueError("project_dir is required for scope='project'.")
        return Path(str(project_dir).strip()).expanduser().resolve() / LOCAL_LIFECYCLE_REL
    raise ValueError("scope must be 'project' or 'global'.")


def compute_actr_activation(
    access_timestamps: Sequence[str], *, now: datetime | None = None,
    decay: float = DEFAULT_DECAY, min_age_days: float = MIN_AGE_DAYS,
) -> float:
    """Compute ACT-R base-level activation B_i = ln(sum_j max(t_j, eps)^(-d))."""
    ref = _utc_now(now)
    d = max(0.05, min(2.0, _safe_finite_float(decay, DEFAULT_DECAY)))
    eps = max(1e-6, min(1.0, _safe_finite_float(min_age_days, MIN_AGE_DAYS)))
    total = sum(
        max(eps, min(MAX_AGE_DAYS, (ref - dt).total_seconds() / 86400.0)) ** (-d)
        for raw_ts in access_timestamps if (dt := _parse_iso_utc(raw_ts)) is not None
    )
    if total <= 0.0 or not math.isfinite(total):
        return EMPTY_ACTIVATION
    val = math.log(total)
    return round(val, 4) if math.isfinite(val) else EMPTY_ACTIVATION


def compute_retrievability(age_days: float, stability_days: float = DEFAULT_STABILITY_DAYS) -> float:
    """FSRS-inspired retrievability R(t, S) = (1 + t / (9 * S))^(-1) in (0, 1]."""
    t = max(0.0, min(MAX_AGE_DAYS, _safe_finite_float(age_days, 0.0)))
    s = max(0.25, min(MAX_STABILITY_DAYS, _safe_finite_float(stability_days, DEFAULT_STABILITY_DAYS)))
    return round(max(0.0, min(1.0, 1.0 / (1.0 + (t / (9.0 * s))))), 4)


def compute_query_relevance(query: str | None, skill_text: str) -> float:
    """Compute bounded token overlap relevance score in [0.0, 100.0]."""
    q_tokens, s_tokens = _tokenize(query), _tokenize(skill_text)
    if not q_tokens or not s_tokens:
        return 0.0
    exact_hits = len(q_tokens & s_tokens)
    prefix_hits = sum(
        0.5 for qt in (q_tokens - s_tokens)
        if len(qt) >= 4 and any(st.startswith(qt) or qt.startswith(st) for st in s_tokens if len(st) >= 4)
    )
    return round(min(1.0, (exact_hits + prefix_hits) / len(q_tokens)) * 100.0, 1)


def compute_composite_score(
    *, activation: float, verified_wins: int = 0, verified_uses: int = 0,
    query_relevance: float | None = None, regressions: int = 0,
) -> dict[str, Any]:
    """Compute transparent 0.0-100.0 composite score with Wilson & contradiction terms."""
    act = _safe_finite_float(activation, EMPTY_ACTIVATION)
    norm_act = 100.0 / (1.0 + math.exp(-0.9 * max(-20.0, min(20.0, act + 0.5))))
    wilson = wilson_lower_bound_score(_safe_nonneg_int(verified_wins), _safe_nonneg_int(verified_uses))
    w_eff = wilson if wilson is not None else NEUTRAL_WILSON_PRIOR
    penalty = 1.0 / (1.0 + CONTRADICTION_PENALTY_WEIGHT * _safe_nonneg_int(regressions))
    rel = None if query_relevance is None else max(0.0, min(100.0, _safe_finite_float(query_relevance, 0.0)))
    raw = (0.35 * norm_act + 0.35 * w_eff + 0.30 * rel) if rel is not None else (0.50 * norm_act + 0.50 * w_eff)
    return {
        "composite_score": round(max(0.0, min(100.0, raw * penalty)), 1), "activation_norm": round(norm_act, 1),
        "wilson_score": wilson, "query_relevance": round(rel, 1) if rel is not None else None,
        "contradiction_factor": round(penalty, 4),
    }


def build_dormant_stub(
    skill_id: str, summary: str, *, linked_gist_id: str | None = None, max_chars: int = MAX_STUB_CHARS
) -> str:
    """Build a compact 1-line dormant stub (<= 160 chars) retaining gist pointer."""
    clean_id = _clean_single_line(skill_id, 48) or "skill"
    gist_suffix = f" [gist:{_clean_single_line(linked_gist_id, 32)}]" if linked_gist_id else ""
    prefix = f"[dormant:{clean_id}] "
    body = _clean_single_line(summary or clean_id, max(16, max_chars - len(prefix) - len(gist_suffix)))
    return _clean_single_line(f"{prefix}{body}{gist_suffix}", max_chars)


def new_skill_lifecycle_record(
    skill_id: str, *, tier: str = "workflow", summary: str = "", verified: bool = False,
    accepted_refs: int = 0, linked_gist_id: str | None = None, now: datetime | None = None,
) -> dict[str, Any]:
    """Create a canonical skill lifecycle record with bounded access history."""
    clean_id = _clean_single_line(skill_id, 64)
    if not clean_id:
        raise ValueError("skill_id must be a non-empty string.")
    ts = _utc_iso(now)
    return {
        "skill_id": clean_id, "tier": str(tier or "workflow").strip().lower(),
        "summary": _clean_single_line(summary or clean_id, 240),
        "verified": bool(verified), "accepted_refs": _safe_nonneg_int(accepted_refs),
        "linked_gist_id": _clean_single_line(linked_gist_id, 48) if linked_gist_id else None,
        "status": "active", "access_timestamps": [ts], "last_activated_at": ts, "created_at": ts,
        "stability_days": DEFAULT_STABILITY_DAYS, "verified_uses": 0, "verified_wins": 0,
        "regressions": 0, "integrity_ok": True, "dormant_stub": None,
        "reactivation_count": 0, "last_reactivated_at": None, "why_state": "newly active skill",
    }


def _is_verified_protected(record: Mapping[str, Any]) -> bool:
    return bool(
        record.get("verified")
        or _safe_nonneg_int(record.get("accepted_refs")) > 0
        or _safe_nonneg_int(record.get("verified_wins")) > 0
    )


def _append_bounded_ts(timestamps: Sequence[str], ts: str) -> list[str]:
    cleaned = [str(item).strip() for item in timestamps if _parse_iso_utc(item) is not None]
    cleaned.append(ts)
    return cleaned[-MAX_ACCESS_TIMESTAMPS:]


def _inactivity_days(record: Mapping[str, Any], ref: datetime) -> float:
    candidates = [_parse_iso_utc(record.get("last_activated_at")), _parse_iso_utc(record.get("created_at"))]
    candidates.extend(_parse_iso_utc(raw) for raw in (record.get("access_timestamps") or ()))
    valid = [dt for dt in candidates if dt is not None]
    return MAX_AGE_DAYS if not valid else max(0.0, (ref - max(valid)).total_seconds() / 86400.0)


def record_skill_access(
    record: dict[str, Any], *, now: datetime | None = None, reactivate_if_dormant: bool = True
) -> dict[str, Any]:
    """Record a skill hit/access, updating ring buffer, stability, and reactivation."""
    if record.get("status") in {"quarantined", "pruned_noise"}:
        return record
    ref, was_dormant = _utc_now(now), record.get("status") == "dormant"
    ts = _utc_iso(ref)
    prev_s = _safe_finite_float(record.get("stability_days"), DEFAULT_STABILITY_DAYS)
    growth = 1.35 if _inactivity_days(record, ref) >= 1.0 else 1.1
    record["stability_days"] = round(min(MAX_STABILITY_DAYS, max(1.0, prev_s * growth)), 2)
    record["access_timestamps"] = _append_bounded_ts(record.get("access_timestamps") or (), ts)
    record["last_activated_at"] = ts
    record["dormant_stub"] = None
    if was_dormant and reactivate_if_dormant:
        record["status"] = "reactivated"
        record["reactivation_count"] = _safe_nonneg_int(record.get("reactivation_count")) + 1
        record["last_reactivated_at"] = ts
        record["why_state"] = "reactivated from dormant stub on query/execution hit"
    else:
        record["status"] = "active"
        record["why_state"] = "active from recent verified access"
    return record


def reactivate_skill(record: dict[str, Any], *, now: datetime | None = None) -> dict[str, Any]:
    """Immediately restore a dormant skill back to retrievable `reactivated` state."""
    st = record.get("status")
    if st == "quarantined":
        record["why_state"] = "quarantined skill requires re-verification before reactivation"
        return record
    if st == "pruned_noise":
        record["why_state"] = "pruned unverified noise cannot be reactivated"
        return record
    return record_skill_access(record, now=now, reactivate_if_dormant=(st == "dormant"))


def record_skill_outcome(
    record: dict[str, Any], *, passed: bool, regressed: bool = False,
    integrity_ok: bool = True, now: datetime | None = None,
) -> dict[str, Any]:
    """Update verified outcome counters and quarantine automatically on regression/tamper."""
    ref = _utc_now(now)
    record["verified_uses"] = _safe_nonneg_int(record.get("verified_uses")) + 1
    if passed and not regressed and integrity_ok:
        record["verified_wins"] = _safe_nonneg_int(record.get("verified_wins")) + 1
        record["verified"] = True
        record["integrity_ok"] = True
        return record_skill_access(record, now=ref, reactivate_if_dormant=True)
    if not integrity_ok:
        record["integrity_ok"] = False
        record["status"] = "quarantined"
        record["why_state"] = "quarantined due to SHA-256 integrity failure"
        return record
    if regressed or not passed:
        record["regressions"] = _safe_nonneg_int(record.get("regressions")) + 1
        prev_s = _safe_finite_float(record.get("stability_days"), DEFAULT_STABILITY_DAYS)
        record["stability_days"] = round(max(1.0, prev_s * 0.5), 2)
        if regressed:
            record["status"] = "quarantined"
            record["why_state"] = "quarantined due to verified regression"
    return record


def rank_skills_optional_ml(
    candidates: Sequence[Mapping[str, Any]], *, outcome_count: int = 0, min_outcomes: int = MIN_ML_OUTCOMES
) -> list[dict[str, Any]] | None:
    """Future `[ml]` skill reranker extension point (returns None until >= 100 outcomes + sklearn)."""
    if not candidates or _safe_nonneg_int(outcome_count) < max(1, _safe_nonneg_int(min_outcomes, MIN_ML_OUTCOMES)):
        return None
    if not sklearn_available():
        return None
    return None


def _ensure_stub(rec: dict[str, Any]) -> str:
    return build_dormant_stub(
        str(rec.get("skill_id") or ""), str(rec.get("summary") or ""), linked_gist_id=rec.get("linked_gist_id")
    )


def _evaluate_single_record(
    record: dict[str, Any], *, ref: datetime, query: str | None, decay: float,
    dormant_threshold: float, inactivity_days: float, noise_expiry_days: float, auto_reactivate: bool,
) -> dict[str, Any]:
    rec = dict(record)
    skill_text = f"{rec.get('skill_id', '')} {rec.get('summary', '')} {rec.get('dormant_stub') or ''}"
    rel = compute_query_relevance(query, skill_text) if query else None
    age = _inactivity_days(rec, ref)
    act = compute_actr_activation(rec.get("access_timestamps") or (), now=ref, decay=decay)
    retr = compute_retrievability(age, _safe_finite_float(rec.get("stability_days"), DEFAULT_STABILITY_DAYS))
    protected, status = _is_verified_protected(rec), str(rec.get("status") or "active")

    if not rec.get("integrity_ok", True):
        status, rec["why_state"] = "quarantined", "quarantined due to SHA-256 integrity failure"
    elif _safe_nonneg_int(rec.get("regressions")) > 0 and status == "quarantined":
        rec["why_state"] = "quarantined due to verified regression"
    elif status == "dormant" and auto_reactivate and rel is not None and rel >= 25.0:
        rec = reactivate_skill(rec, now=ref)
        status, age = rec["status"], 0.0
        act = compute_actr_activation(rec.get("access_timestamps") or (), now=ref, decay=decay)
        retr = compute_retrievability(0.0, _safe_finite_float(rec.get("stability_days"), DEFAULT_STABILITY_DAYS))
    elif status in RETRIEVABLE_STATES:
        if (not protected) and age >= noise_expiry_days and _safe_nonneg_int(rec.get("verified_uses")) == 0:
            status, rec["dormant_stub"] = "pruned_noise", None
            rec["why_state"] = f"pruned unverified expired draft after {round(age, 1)}d inactivity"
        elif act < dormant_threshold and age >= inactivity_days:
            status, rec["dormant_stub"] = "dormant", _ensure_stub(rec)
            rec["why_state"] = f"demoted to 1-line dormant stub (B_i={act:.2f} < {dormant_threshold}, idle {round(age, 1)}d)"
        else:
            status = "active" if status == "reactivated" and age > 1.0 else status
            rec["why_state"] = rec.get("why_state") or "active skill within activation threshold"
    elif status == "dormant":
        rec["dormant_stub"] = rec.get("dormant_stub") or _ensure_stub(rec)
        rec["why_state"] = rec.get("why_state") or f"dormant stub retained (idle {round(age, 1)}d)"

    if protected and status == "pruned_noise":
        status, rec["dormant_stub"] = "dormant", _ensure_stub(rec)
        rec["why_state"] = "verified skill protected from deletion; retained as dormant stub"

    scores = compute_composite_score(
        activation=act, verified_wins=_safe_nonneg_int(rec.get("verified_wins")),
        verified_uses=_safe_nonneg_int(rec.get("verified_uses")),
        query_relevance=rel, regressions=_safe_nonneg_int(rec.get("regressions")),
    )
    rec.update({
        "status": status, "activation": act, "retrievability": retr, "inactivity_days": round(age, 2),
        "wilson_score": scores["wilson_score"], "query_relevance": scores["query_relevance"],
        "composite_score": scores["composite_score"],
    })
    return rec


def evaluate_skill_lifecycle(
    records: Sequence[Mapping[str, Any]], *, query: str | None = None, now: datetime | None = None,
    decay: float = DEFAULT_DECAY, dormant_threshold: float = DORMANT_ACTIVATION_THRESHOLD,
    inactivity_days: float = DORMANT_INACTIVITY_DAYS, noise_expiry_days: float = NOISE_EXPIRY_DAYS,
    auto_reactivate: bool = True, outcome_count: int = 0,
) -> dict[str, Any]:
    """Evaluate ACT-R activation, transitions, and composite ranking across skills."""
    ref = _utc_now(now)
    evaluated = [
        _evaluate_single_record(
            dict(item), ref=ref, query=query, decay=decay, dormant_threshold=dormant_threshold,
            inactivity_days=inactivity_days, noise_expiry_days=noise_expiry_days, auto_reactivate=auto_reactivate,
        )
        for item in records if isinstance(item, Mapping) and str(item.get("skill_id") or "").strip()
    ]
    ml_ranked = rank_skills_optional_ml(evaluated, outcome_count=outcome_count)
    if ml_ranked is not None:
        ordered, ranking_engine = ml_ranked, "optional_ml"
    else:
        ordered = sorted(
            evaluated,
            key=lambda r: (
                r["status"] not in RETRIEVABLE_STATES, -float(r.get("composite_score", 0.0)),
                -float(r.get("activation", EMPTY_ACTIVATION)), str(r.get("skill_id", "")),
            ),
        )
        ranking_engine = "stdlib_actr_wilson"
    counts = {state: 0 for state in sorted(VALID_STATES)}
    for row in ordered:
        if (st := row.get("status", "active")) in counts:
            counts[st] += 1
    return {
        "schema_version": SCHEMA_VERSION, "evaluated_at": _utc_iso(ref),
        "ranking_engine": ranking_engine, "counts": counts, "skills": ordered,
    }


def load_lifecycle_store(
    project_dir: str | Path | None = None, *, scope: str = "project", home_dir: str | Path | None = None
) -> dict[str, Any]:
    """Load persisted skill lifecycle records (empty store if missing)."""
    path = resolve_lifecycle_path(project_dir, scope=scope, home_dir=home_dir)
    if path.is_symlink():
        raise ValueError(f"Refusing to read symlink lifecycle store: {path.name}")
    if not path.is_file():
        return {"schema_version": SCHEMA_VERSION, "updated_at": "", "skills": {}}
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not isinstance(raw.get("skills"), dict):
        raise ValueError("Invalid skill_lifecycle.json format.")
    return {
        "schema_version": str(raw.get("schema_version") or SCHEMA_VERSION),
        "updated_at": str(raw.get("updated_at") or ""),
        "skills": dict(raw["skills"]),
    }


def save_lifecycle_store(
    skills_by_id: Mapping[str, Mapping[str, Any]], project_dir: str | Path | None = None,
    *, scope: str = "project", home_dir: str | Path | None = None,
) -> Path:
    """Atomically persist skill lifecycle records under `file_lock`."""
    path = resolve_lifecycle_path(project_dir, scope=scope, home_dir=home_dir)
    if path.is_symlink():
        raise ValueError(f"Refusing to write symlink lifecycle store: {path.name}")
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": SCHEMA_VERSION, "updated_at": _utc_iso(),
        "skills": {str(k): dict(v) for k, v in sorted(skills_by_id.items())},
    }
    encoded = json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n"
    with file_lock(path.parent / LIFECYCLE_LOCK_NAME):
        atomic_write_text(path, encoded)
    return path
