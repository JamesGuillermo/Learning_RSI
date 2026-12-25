"""Honest Live LCOS Learning Monitor (Side-Quest 11.4b-1).

100% zero-dependency Python 3.11+ stdlib (`< 450` lines):
- Single source of truth aligned with `crsi_kit/learning_metrics.py` and `crsi_kit/scorecard_export.py`.
- Computes rolling-window First-Try Acceptance, Failure-Signature Recurrence (`0` vs `>=1`, open vs
  resolved), rolling Post-Hoc Rework & Rollback trends, and observational Memory/Rule attribution.
- Enforces strict `null` / `"not_assessable"` boundary for unmeasured provider tokens & USD, keeping
  local brief compaction strictly separated as a heuristic local file-size metric.
- Emits Plan-12-ready `crsi.live_learning_monitor.v1` JSON without unlocking Plan 12.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from typing import Any

from crsi_kit.events import events_path, read_events
from crsi_kit.gist_store import gists_path, load_gists
from crsi_kit.learning_metrics import summarize_sim_ledger_learning_metrics
from crsi_kit.memory_outcome import build_memory_scoreboard, has_mcp_retrieval_events
from crsi_kit.metrics import CHARS_PER_TOKEN, classify_change_category, compute_ledger_metrics, detect_post_hoc_fixes
from crsi_kit.proof_metrics import ROUNDING_DECIMALS
from crsi_kit.rule_store import global_rules_path, load_global_rules, load_rules, rules_path_for
from crsi_kit.scorecard_export import NOT_ASSESSABLE, NULL_TELEMETRY_CONTRACT
from crsi_kit.sim_store import load_ledger
from crsi_kit.skill_registry import list_skills
from crsi_kit.trial_compare import INSUFFICIENT_EVIDENCE_LABEL

LIVE_LEARNING_MONITOR_SCHEMA = "crsi.live_learning_monitor.v1"
LIVE_LEARNING_MONITOR_SCHEMA_VERSION = "1.0"
DEFAULT_ROLLING_WINDOW = 10
CAUSALITY_DISCLAIMER = "observational_only_no_causal_attribution"
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")

__all__ = [
    "CAUSALITY_DISCLAIMER",
    "DEFAULT_ROLLING_WINDOW",
    "LIVE_LEARNING_MONITOR_SCHEMA",
    "LIVE_LEARNING_MONITOR_SCHEMA_VERSION",
    "build_live_learning_monitor",
    "export_live_learning_monitor_json",
    "summarize_failure_signature_recurrence",
    "summarize_first_try_and_trends",
]


def _ratio_block(numerator: int, denominator: int) -> dict[str, Any]:
    if denominator <= 0:
        return {"numerator": numerator, "denominator": 0, "rate": None, "display": "null (0/0)"}
    rate = round(numerator / denominator, ROUNDING_DECIMALS)
    return {"numerator": numerator, "denominator": denominator, "rate": rate, "display": f"{numerator}/{denominator} ({rate * 100:.1f}%)"}


def _delta(recent: float | None, early: float | None) -> float | None:
    if recent is None or early is None:
        return None
    return round(float(recent) - float(early), ROUNDING_DECIMALS)


def _split_target_paths(target: Any) -> list[str]:
    if not target:
        return []
    raw = target.split(",") if isinstance(target, str) else [str(item) for item in target]
    return [p.strip().replace("\\", "/").lstrip("./") for p in raw if str(p).strip()]


def _entry_touches_code(target: Any) -> bool:
    paths = _split_target_paths(target)
    return True if not paths else any(classify_change_category(p) == "code" for p in paths)


def _normalize_failure_sig(entry: Mapping[str, Any]) -> str:
    pid = str(entry.get("problem_id") or "").strip().upper()
    if pid:
        return pid
    outcome = str(entry.get("observed_outcome") or entry.get("rationale") or "").strip().lower()
    slug = _NON_ALNUM_RE.sub("_", outcome).strip("_")[:48]
    return f"SIG_{slug.upper()}" if slug else "UNCLASSIFIED_FAILURE"


def _extract_resolves_ids(entry: Mapping[str, Any]) -> set[str]:
    raw = entry.get("resolves_ids")
    if isinstance(raw, str):
        return {part.strip() for part in raw.split(",") if part.strip()}
    if isinstance(raw, Sequence) and not isinstance(raw, (bytes, bytearray)):
        return {str(item).strip() for item in raw if str(item).strip()}
    return set()


def summarize_first_try_and_trends(
    entries: Sequence[Mapping[str, Any]],
    *,
    window_size: int = DEFAULT_ROLLING_WINDOW,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Compute rolling First-Try Acceptance, Early-vs-Recent split, and Rework/Rollback trends."""
    win = max(1, int(window_size))
    entry_list = [dict(e) for e in entries if isinstance(e, Mapping)]
    fix_flags = detect_post_hoc_fixes(entry_list)

    seen_rejected_pids: set[str] = set()
    decided: list[dict[str, Any]] = []
    for idx, entry in enumerate(entry_list):
        verdict = str(entry.get("verdict") or "")
        if verdict not in ("Accepted", "Rejected"):
            continue
        eid = str(entry.get("id") or f"idx-{idx}")
        pid = str(entry.get("problem_id") or "").strip().upper()
        raw_cat = str(entry.get("change_category") or "").strip().lower()
        cat = raw_cat if raw_cat in ("code", "tests", "eval", "docs", "mixed") else classify_change_category(entry.get("target"))
        is_code = cat == "code" or (cat == "mixed" and _entry_touches_code(entry.get("target")))
        if verdict == "Accepted":
            first_try = not (pid and pid in seen_rejected_pids)
        else:
            first_try = False
            if pid:
                seen_rejected_pids.add(pid)
        decided.append({
            "id": eid, "verdict": verdict, "is_code": is_code,
            "first_try_accepted": first_try, "is_post_hoc_fix": bool(fix_flags.get(eid, False)),
        })

    overall_ft = _ratio_block(sum(1 for d in decided if d["first_try_accepted"]), len(decided))
    code_decided = [d for d in decided if d["is_code"]]
    code_ft = _ratio_block(sum(1 for d in code_decided if d["first_try_accepted"]), len(code_decided))

    if len(decided) >= 2:
        mid = len(decided) // 2
        early_slice, recent_slice = decided[:mid], decided[mid:]
        early_ft = _ratio_block(sum(1 for d in early_slice if d["first_try_accepted"]), len(early_slice))
        recent_ft = _ratio_block(sum(1 for d in recent_slice if d["first_try_accepted"]), len(recent_slice))
        early_rb = _ratio_block(sum(1 for d in early_slice if d["verdict"] == "Rejected"), len(early_slice))
        recent_rb = _ratio_block(sum(1 for d in recent_slice if d["verdict"] == "Rejected"), len(recent_slice))
        early_acc = sum(1 for d in early_slice if d["verdict"] == "Accepted")
        recent_acc = sum(1 for d in recent_slice if d["verdict"] == "Accepted")
        early_rw = _ratio_block(sum(1 for d in early_slice if d["is_post_hoc_fix"]), early_acc)
        recent_rw = _ratio_block(sum(1 for d in recent_slice if d["is_post_hoc_fix"]), recent_acc)
    else:
        early_ft = _ratio_block(0, 0)
        recent_ft = _ratio_block(0, 0)
        early_rb = _ratio_block(0, 0)
        recent_rb = _ratio_block(0, 0)
        early_rw = _ratio_block(0, 0)
        recent_rw = _ratio_block(0, 0)

    ft_series: list[dict[str, Any]] = []
    trend_series: list[dict[str, Any]] = []
    for i, item in enumerate(decided):
        w_slice = decided[max(0, i - win + 1) : i + 1]
        w_n = len(w_slice)
        w_ft = sum(1 for d in w_slice if d["first_try_accepted"])
        w_rej = sum(1 for d in w_slice if d["verdict"] == "Rejected")
        w_acc = w_n - w_rej
        w_fix = sum(1 for d in w_slice if d["is_post_hoc_fix"])
        ft_blk = _ratio_block(w_ft, w_n)
        rb_blk = _ratio_block(w_rej, w_n)
        rw_blk = _ratio_block(w_fix, w_acc)
        ft_series.append({
            "id": item["id"], "index": i + 1, "window_n": w_n,
            "first_try_count": w_ft, "decided_count": w_n,
            "first_try_rate": ft_blk["rate"], "display": ft_blk["display"],
        })
        trend_series.append({
            "id": item["id"], "index": i + 1, "window_n": w_n,
            "rejected_count": w_rej, "accepted_count": w_acc, "post_hoc_fix_count": w_fix,
            "rollback_rate": rb_blk["rate"], "rollback_display": rb_blk["display"],
            "post_hoc_rework_rate": rw_blk["rate"], "post_hoc_rework_display": rw_blk["display"],
        })

    first_try_block = {
        "window_size": win,
        "overall": overall_ft,
        "code_only": code_ft,
        "early_vs_recent": {
            "early": early_ft, "recent": recent_ft,
            "recent_minus_early_delta": _delta(recent_ft["rate"], early_ft["rate"]),
        },
        "rolling_series": ft_series,
    }
    rework_rollback_block = {
        "window_size": win,
        "early_vs_recent_rollback": {
            "early": early_rb, "recent": recent_rb,
            "recent_minus_early_delta": _delta(recent_rb["rate"], early_rb["rate"]),
        },
        "early_vs_recent_rework": {
            "early": early_rw, "recent": recent_rw,
            "recent_minus_early_delta": _delta(recent_rw["rate"], early_rw["rate"]),
        },
        "rolling_series": trend_series,
    }
    return first_try_block, rework_rollback_block


def summarize_failure_signature_recurrence(entries: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Track every normalized Rejected failure signature: 0 vs >=1 recurrences and open vs resolved."""
    by_sig: dict[str, dict[str, Any]] = {}
    id_to_sig: dict[str, str] = {}

    for idx, raw in enumerate(entries):
        if not isinstance(raw, Mapping):
            continue
        eid = str(raw.get("id") or f"idx-{idx}")
        verdict = str(raw.get("verdict") or "")
        if verdict == "Rejected":
            sig = _normalize_failure_sig(raw)
            id_to_sig[eid] = sig
            rec = by_sig.get(sig)
            if rec is None:
                by_sig[sig] = {
                    "signature": sig, "first_seen_id": eid, "last_seen_id": eid,
                    "entry_ids": [eid], "total_occurrences": 1,
                    "status": "open", "resolved_by_id": None,
                }
            else:
                rec["last_seen_id"] = eid
                rec["entry_ids"].append(eid)
                rec["total_occurrences"] += 1
                rec["status"] = "open"
                rec["resolved_by_id"] = None
        elif verdict == "Accepted":
            pid = str(raw.get("problem_id") or "").strip().upper()
            if pid and pid in by_sig and by_sig[pid]["status"] == "open":
                by_sig[pid]["status"] = "resolved"
                by_sig[pid]["resolved_by_id"] = eid
            for ref_id in _extract_resolves_ids(raw):
                sig = id_to_sig.get(ref_id)
                if sig and sig in by_sig and by_sig[sig]["status"] == "open":
                    by_sig[sig]["status"] = "resolved"
                    by_sig[sig]["resolved_by_id"] = eid

    signatures: list[dict[str, Any]] = []
    for rec in by_sig.values():
        recurrences = max(0, int(rec["total_occurrences"]) - 1)
        signatures.append({
            "signature": rec["signature"],
            "first_seen_id": rec["first_seen_id"],
            "last_seen_id": rec["last_seen_id"],
            "total_occurrences": rec["total_occurrences"],
            "recurrences_after_first": recurrences,
            "recurred": recurrences >= 1,
            "status": rec["status"],
            "resolved_by_id": rec["resolved_by_id"],
        })
    signatures.sort(key=lambda r: (0 if r["status"] == "open" else 1, -int(r["recurrences_after_first"]), r["signature"]))

    distinct = len(signatures)
    zero_rec = sum(1 for r in signatures if not r["recurred"])
    recurred = distinct - zero_rec
    open_cnt = sum(1 for r in signatures if r["status"] == "open")
    resolved_cnt = distinct - open_cnt
    return {
        "distinct_signatures": distinct,
        "zero_recurrence_count": zero_rec,
        "recurred_count": recurred,
        "zero_recurrence": _ratio_block(zero_rec, distinct),
        "open_count": open_cnt,
        "resolved_count": resolved_cnt,
        "signatures": signatures,
    }


def _collect_memory_attribution(root: Path, home_dir: str | Path | None) -> dict[str, Any]:
    local_rules = load_rules(root) if rules_path_for(root).is_file() else []
    global_rules = load_global_rules(home_dir=home_dir) if global_rules_path(home_dir).is_file() else []
    gists = load_gists(home_dir=home_dir) if gists_path(home_dir).is_file() else []

    rule_counts = {"project_active": 0, "project_candidate": 0, "project_contested": 0, "project_archived": 0, "global_verified": len(global_rules)}
    for r in local_rules:
        st = str(r.get("status") or "").lower()
        if st in ("active", "approved"):
            rule_counts["project_active"] += 1
        elif st == "candidate":
            rule_counts["project_candidate"] += 1
        elif st == "contested":
            rule_counts["project_contested"] += 1
        elif st in ("archived", "superseded"):
            rule_counts["project_archived"] += 1

    active_gists = sum(1 for g in gists if str(g.get("status") or "active") == "active")
    ev_path = events_path(root)
    if ev_path.is_file():
        events = read_events(root, limit=0)
        status_ev = sum(1 for e in events if str(e.get("stage") or e.get("event") or "") in ("read_diary", "status"))
        precheck_ev = sum(1 for e in events if str(e.get("stage") or e.get("event") or "") in ("pre_check", "advise"))
        decision_ev = sum(1 for e in events if str(e.get("stage") or e.get("event") or "") == "decision")
        retrieval = {
            "event_log_present": True, "status": "observed",
            "total_events": len(events), "status_or_brief_events": status_ev,
            "pre_check_or_advise_events": precheck_ev, "decision_events": decision_ev,
        }
    else:
        retrieval = {
            "event_log_present": False, "status": "not_collected",
            "total_events": None, "status_or_brief_events": None,
            "pre_check_or_advise_events": None, "decision_events": None,
        }

    return {
        "causality_claim": CAUSALITY_DISCLAIMER,
        "note": "Observational inventory of active memory artifacts and local retrieval events; does not claim unmeasured causal lift.",
        "rules": rule_counts,
        "gists_active": active_gists,
        "retrieval_events": retrieval,
    }


def _build_aligned_ledger_metrics(m_summary: Mapping[str, Any], lrn: Mapping[str, Any], ledger_name: str) -> dict[str, Any]:
    return {
        "ledger_path": ledger_name,
        **{k: m_summary[k] for k in (
            "total_entries", "accepted", "rejected", "baseline", "overall_acceptance_rate",
            "code_accepted", "code_runs", "code_acceptance_rate",
            "docs_accepted", "docs_runs", "docs_acceptance_rate",
        )},
        "post_hoc_fix_count": lrn["post_hoc_fix_count"],
        "post_hoc_rework_denominator": lrn["accepted_total"],
        "post_hoc_rework_rate": lrn["post_hoc_rework_rate"],
        "post_hoc_rework_display": lrn["post_hoc_rework"]["display"],
        "repeat_rejection_count": lrn["repeat_rejection_count"],
        "reuse_opportunities": lrn["reuse_opportunities"],
        "repeat_rejection_rate": lrn["repeat_rejection_rate"],
        "repeat_rejection_avoided_count": lrn["repeat_rejection_avoided_count"],
        "repeat_rejection_avoidance_rate": lrn["repeat_rejection_avoidance_rate"],
        "repeat_rejection_avoidance_display": lrn["repeat_rejection_avoidance"]["display"],
    }


def _collect_verified_memory_scoreboard(root: Path, home_dir: str | Path | None) -> dict[str, Any]:
    try:
        return build_memory_scoreboard(root, home_dir=home_dir)
    except (OSError, ValueError) as exc:
        return {
            "schema": "crsi.memory_outcome.v1", "schema_version": "1.0",
            "chain_valid": False, "chain_head_sha256": None, "error": str(exc),
            "outcome_event_count": 0, "mcp_events_attached": has_mcp_retrieval_events(root),
            "fleet": {"avg": None, "median": None, "scored_count": 0, "unscored_count": 0, "total_count": 0, "compile_candidate_count": 0},
            "compile_candidates": [], "memories": [],
        }


def _collect_hardened_skills_summary(root: Path, home_dir: str | Path | None) -> dict[str, Any]:
    try:
        items = list_skills(project_dir=root, home_dir=home_dir)
    except (OSError, ValueError):
        items = []
    compact = [
        {
            "skill_id": str(s.get("skill_id") or ""), "summary": str(s.get("summary") or ""),
            "version": str(s.get("version") or "1.0.0"), "scope": str(s.get("scope") or "project"),
            "read_only": bool(s.get("read_only", True)), "source_count": len(s.get("source_sim_ids") or []),
            "verified_at": s.get("verified_at"),
        }
        for s in items if isinstance(s, dict)
    ]
    return {"count": len(compact), "skills": compact}


def build_live_learning_monitor(
    project_dir: str | Path = ".",
    *,
    home_dir: str | Path | None = None,
    ledger_name: str = "sim_ledger.json",
    status_budget: int = 800,
    window_size: int = DEFAULT_ROLLING_WINDOW,
    generated_at: str | None = None,
) -> dict[str, Any]:
    """Build the canonical `crsi.live_learning_monitor.v1` payload aligned with `scorecard_export.py`."""
    root = Path(project_dir).resolve()
    ledger_path = root / ledger_name
    entries = [e for e in (load_ledger(ledger_path).get("entries") or []) if isinstance(e, dict)] if ledger_path.is_file() else []
    ledger_bytes = int(ledger_path.stat().st_size) if ledger_path.is_file() else 0

    metrics = compute_ledger_metrics(root, ledger_name=ledger_name, status_budget=status_budget)
    m_summary = metrics["summary"]
    lrn = summarize_sim_ledger_learning_metrics(entries)
    aligned = _build_aligned_ledger_metrics(m_summary, lrn, ledger_name)
    first_try, rework_rollback = summarize_first_try_and_trends(entries, window_size=window_size)
    recurrence = summarize_failure_signature_recurrence(entries)
    attribution = _collect_memory_attribution(root, home_dir)
    scoreboard = _collect_verified_memory_scoreboard(root, home_dir)
    hardened_skills = _collect_hardened_skills_summary(root, home_dir)
    mcp_attached = bool(scoreboard.get("mcp_events_attached"))

    ledger_toks = int(m_summary.get("ledger_tokens_est") or 0)
    brief_toks = int(m_summary.get("status_brief_tokens_est") or 0)
    compaction_pct = round(max(0.0, (1.0 - brief_toks / ledger_toks) * 100.0), 1) if ledger_toks > 0 else None

    return {
        "schema": LIVE_LEARNING_MONITOR_SCHEMA,
        "schema_version": LIVE_LEARNING_MONITOR_SCHEMA_VERSION,
        "project_id": root.name,
        "generated_at": generated_at or datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "evidence_tier": "dev_signal",
        "evidence_label": INSUFFICIENT_EVIDENCE_LABEL,
        "null_telemetry_contract": NULL_TELEMETRY_CONTRACT,
        "aligned_ledger_metrics": aligned,
        "first_try_acceptance": first_try,
        "rework_and_rollback_trend": rework_rollback,
        "failure_signature_recurrence": recurrence,
        "memory_attribution": attribution,
        "context_and_token_boundary": {
            "local_context_served": {
                "ledger_bytes": ledger_bytes,
                "ledger_tokens_est": ledger_toks,
                "status_brief_bytes_est": brief_toks * CHARS_PER_TOKEN,
                "status_brief_tokens_est": brief_toks,
                "local_compaction_ratio_pct": compaction_pct,
                "heuristic_basis": "4_chars_per_token_local_file_size_only",
                "warning": "Heuristic local file compaction only; does NOT measure actual LLM provider tokens saved.",
            },
            "provider_telemetry": {
                "actual_input_tokens": None,
                "actual_output_tokens": None,
                "actual_total_tokens": None,
                "actual_cost_usd": None,
                "telemetry_source": None,
                "status": NOT_ASSESSABLE,
                "reason": "Local CLI/IDE harness does not expose exact provider token usage; remains strictly null until an API/MCP/local-LLM runtime supplies real usage counts.",
            },
        },
        "scope_caveats": [
            "Live self-hosting telemetry is single-arm development history (evidence_tier=dev_signal) and is not a matched multi-arm benchmark.",
            "Actual provider tokens and USD cost remain strictly null (not_assessable) unless supplied by a real provider usage telemetry source.",
            "Memory and rule attribution counts are observational only and do not establish causal lift.",
        ],
        "verified_memory_scoreboard": scoreboard,
        "hardened_skills": hardened_skills,
        "ext_plan12_hooks": {
            "registry_project_key": None,
            "mcp_events_attached": mcp_attached,
            "local_llm_usage_attached": False,
        },
    }


def export_live_learning_monitor_json(monitor: Mapping[str, Any]) -> str:
    """Serialize a live learning monitor payload as canonical sorted-key UTF-8 JSON (`allow_nan=False`, LF)."""
    return json.dumps(dict(monitor), indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n"
