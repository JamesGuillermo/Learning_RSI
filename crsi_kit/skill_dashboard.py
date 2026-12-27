"""Read-only Living Skills, Compile Queue, External Router & User Taste UI payload (Plan 13.3).

100% Python 3.11+ stdlib (`<= 300` lines):
- Builds the live dashboard payload consumed by `crsi_kit/ui_dashboard.py` and
  `crsi_kit/ui_assets/skills_panel.js`.
- Never mutates project files on read (uses `persist=False` for compile queue fallback).
"""

from __future__ import annotations

from collections.abc import Mapping
import json
from pathlib import Path
from typing import Any

from crsi_kit.external_skills import list_external_skills
from crsi_kit.skill_compiler import (
    build_compile_queue,
    list_workflow_skills,
    load_compile_queue,
)
from crsi_kit.skill_lifecycle import (
    evaluate_skill_lifecycle,
    load_lifecycle_store,
    new_skill_lifecycle_record,
)
from crsi_kit.skill_registry import list_skills
from crsi_kit.user_taste import (
    format_taste_for_orient,
    load_user_taste,
    resolve_taste_paths,
)

__all__ = ["build_skill_dashboard_payload"]


def _read_local_override_keys(local_path: Path | None) -> list[str]:
    if local_path is None or not local_path.is_file():
        return []
    try:
        raw = json.loads(local_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return []
        return sorted(k for k in raw.keys() if k not in ("schema_version", "updated_at"))
    except (OSError, json.JSONDecodeError):
        return []


def _merge_skill_rows(
    root: Path,
    workflows: list[dict[str, Any]],
    hardened: list[dict[str, Any]],
    *,
    home_dir: str | Path | None = None,
    query: str | None = None,
) -> dict[str, Any]:
    try:
        persisted = load_lifecycle_store(root, scope="project", home_dir=home_dir).get("skills") or {}
    except (OSError, ValueError):
        persisted = {}

    by_id: dict[str, dict[str, Any]] = {}
    meta_by_id: dict[str, dict[str, Any]] = {}

    for sid, rec in persisted.items():
        if isinstance(rec, Mapping):
            by_id[str(sid)] = dict(rec)

    for wf in workflows:
        sid = str(wf.get("skill_id") or "").strip()
        if not sid:
            continue
        meta_by_id[sid] = {
            "tier": "workflow",
            "source_sim_ids": list(wf.get("source_sim_ids") or ()),
            "scope": str(wf.get("scope") or "project"),
        }
        if sid not in by_id:
            by_id[sid] = new_skill_lifecycle_record(
                sid,
                tier="workflow",
                summary=str(wf.get("summary") or sid),
                verified=int(wf.get("verified_count") or 0) > 0,
                accepted_refs=int(wf.get("verified_count") or 0),
                linked_gist_id=(wf.get("gist_refs") or [None])[0],
            )
        else:
            by_id[sid]["tier"] = "workflow"

    for sk in hardened:
        sid = str(sk.get("skill_id") or "").strip()
        if not sid:
            continue
        meta_by_id[sid] = {
            "tier": "hardened",
            "source_sim_ids": list(sk.get("source_sim_ids") or ()),
            "scope": str(sk.get("scope") or "project"),
        }
        if sid not in by_id:
            by_id[sid] = new_skill_lifecycle_record(
                sid,
                tier="hardened",
                summary=str(sk.get("summary") or sid),
                verified=True,
                accepted_refs=len(sk.get("source_sim_ids") or ()),
            )
        else:
            by_id[sid]["tier"] = "hardened"
            by_id[sid]["verified"] = True

    evaluated = evaluate_skill_lifecycle(list(by_id.values()), query=query, auto_reactivate=False)
    rows: list[dict[str, Any]] = []
    for item in evaluated.get("skills") or []:
        sid = str(item.get("skill_id") or "")
        meta = meta_by_id.get(sid, {})
        rows.append({
            "skill_id": sid,
            "tier": str(item.get("tier") or meta.get("tier") or "workflow"),
            "status": str(item.get("status") or "active"),
            "activation": item.get("activation"),
            "wilson_score": item.get("wilson_score"),
            "composite_score": item.get("composite_score"),
            "last_activated_at": item.get("last_activated_at"),
            "regressions": int(item.get("regressions") or 0),
            "source_sim_ids": list(meta.get("source_sim_ids") or ()),
            "summary": str(item.get("summary") or ""),
            "dormant_stub": item.get("dormant_stub"),
            "why_state": str(item.get("why_state") or ""),
            "scope": str(meta.get("scope") or "project"),
        })
    return {
        "ranking_engine": evaluated.get("ranking_engine", "stdlib_actr_wilson"),
        "counts": evaluated.get("counts", {}),
        "rows": rows,
    }


def build_skill_dashboard_payload(
    project_dir: str | Path,
    *,
    home_dir: str | Path | None = None,
    query: str | None = None,
) -> dict[str, Any]:
    """Assemble the read-only Plan 13 Living Skills, Queue, External Router & Taste payload."""
    root = Path(project_dir).resolve()

    try:
        workflows = list_workflow_skills(project_dir=root, scope="auto", home_dir=home_dir)
    except (OSError, ValueError):
        workflows = []
    try:
        hardened = list_skills(project_dir=root, scope="auto", home_dir=home_dir)
    except (OSError, ValueError):
        hardened = []

    merged = _merge_skill_rows(root, workflows, hardened, home_dir=home_dir, query=query)
    counts = merged["counts"]

    try:
        queue = load_compile_queue(root)
        if not queue.get("items") and (root / "sim_ledger.json").is_file():
            queue = build_compile_queue(root, home_dir=home_dir, persist=False)
    except (OSError, ValueError):
        queue = {"pending_count": 0, "items": []}

    try:
        external_items = list_external_skills(project_dir=root, home_dir=home_dir, limit=25)
    except (OSError, ValueError):
        external_items = []

    taste_effective = load_user_taste(project_dir=root, home_dir=home_dir)
    taste_paths = resolve_taste_paths(project_dir=root, home_dir=home_dir)
    local_override_keys = _read_local_override_keys(taste_paths.get("local"))

    active_total = int(counts.get("active", 0)) + int(counts.get("reactivated", 0))
    return {
        "schema_version": "1",
        "ranking_engine": merged["ranking_engine"],
        "summary": {
            "workflow_count": len(workflows),
            "hardened_count": len(hardened),
            "active_count": active_total,
            "dormant_count": int(counts.get("dormant", 0)),
            "reactivated_count": int(counts.get("reactivated", 0)),
            "quarantined_count": int(counts.get("quarantined", 0)),
            "pruned_noise_count": int(counts.get("pruned_noise", 0)),
            "compile_queue_pending": int(queue.get("pending_count", 0)),
            "compile_queue_total": len(queue.get("items") or ()),
            "external_indexed_count": len(external_items),
        },
        "skills": merged["rows"],
        "compile_queue": {
            "pending_count": int(queue.get("pending_count", 0)),
            "items": list(queue.get("items") or ())[:50],
        },
        "external_skills": {
            "count": len(external_items),
            "items": external_items,
        },
        "user_taste": {
            "compact": format_taste_for_orient(taste_effective),
            "effective": taste_effective,
            "local_override_keys": local_override_keys,
            "global_path_exists": bool(taste_paths["global"] and taste_paths["global"].is_file()),
            "local_path_exists": bool(taste_paths["local"] and taste_paths["local"].is_file()),
        },
    }
