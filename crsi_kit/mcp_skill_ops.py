"""Plan 13 MCP skill & orientation helpers (extracted to keep `mcp_tools.py <= 500L`).

100% Python 3.11+ stdlib (`<= 320` lines):
- `build_orient_plan13_extras()` adds compact `user_taste` (<= 200 tokens),
  forwards `environment_notes` when available, and attaches sparse top-k
  Tier-1 `workflow_skills`, `external_skill_hints`, and `skill_compile_needed`.
- `handle_crsi_skills()` implements all 6 `crsi_skills` actions:
  `list`, `run`, `propose`, `harden`, `lifecycle`, `external`.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from crsi_kit.external_skills import list_external_skills, search_external_skills
from crsi_kit.sim_store import sanitize_text
from crsi_kit.skill_compiler import (
    build_compile_queue, compile_hardened_skill, compile_workflow_skill,
    detect_workflow_candidates, list_workflow_skills, load_compile_queue,
)
from crsi_kit.skill_lifecycle import (
    evaluate_skill_lifecycle, load_lifecycle_store, new_skill_lifecycle_record,
    record_skill_access, record_skill_outcome, save_lifecycle_store,
)
from crsi_kit import skill_registry as _default_skill_registry
from crsi_kit.user_taste import format_taste_for_orient, load_user_taste

VALID_SKILL_ACTIONS = ("list", "run", "propose", "harden", "lifecycle", "external")


def _clip(text: Any, limit: int = 160) -> str:
    cleaned = sanitize_text(str(text or "")).strip()
    return cleaned if len(cleaned) <= limit else cleaned[: max(0, limit - 1)].rstrip() + "…"


def _is_initialized(root: Path) -> bool:
    return (root / "sim_ledger.json").is_file() or (root / "crsi_rules.jsonl").is_file() or (root / ".crsi_local").is_dir()


def _sync_lifecycle_records(
    root: Path, *, initialized: bool, home_dir: str | Path | None = None
) -> dict[str, dict[str, Any]]:
    scope, proj = ("project", root) if initialized else ("global", None)
    try:
        store = load_lifecycle_store(proj, scope=scope, home_dir=home_dir)
        records: dict[str, dict[str, Any]] = {
            str(k): dict(v) for k, v in (store.get("skills") or {}).items() if isinstance(v, Mapping)
        }
    except (OSError, ValueError):
        records = {}
    for rec in list_workflow_skills(project_dir=proj, scope="auto", home_dir=home_dir):
        sid = str(rec.get("skill_id") or "").strip()
        if sid and sid not in records:
            records[sid] = new_skill_lifecycle_record(
                sid, tier="workflow", summary=str(rec.get("summary") or sid),
                verified=int(rec.get("verified_count") or 0) > 0,
                accepted_refs=int(rec.get("verified_count") or 0),
                linked_gist_id=(rec.get("gist_refs") or [None])[0],
            )
    for rec in _default_skill_registry.list_skills(project_dir=proj, scope="auto", home_dir=home_dir):
        sid = str(rec.get("skill_id") or "").strip()
        if sid and sid not in records:
            records[sid] = new_skill_lifecycle_record(
                sid, tier="hardened", summary=str(rec.get("summary") or sid),
                verified=True, accepted_refs=len(rec.get("source_sim_ids") or ()),
            )
    return records


def build_orient_plan13_extras(
    root: Path, *, initialized: bool, status: Mapping[str, Any], clean_query: str,
    limit: int = 3, home_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Build Plan 13 orientation extras (taste, env notes, workflows, external hints, queue)."""
    taste_obj = load_user_taste(project_dir=root if initialized else None, home_dir=home_dir)
    extras: dict[str, Any] = {"user_taste": format_taste_for_orient(taste_obj)}

    env_notes = status.get("environment_notes")
    if isinstance(env_notes, Mapping) and env_notes.get("available"):
        raw_lines = [sanitize_text(str(ln)).strip() for ln in (env_notes.get("lines") or ()) if str(ln).strip()]
        if raw_lines:
            extras["environment_notes"] = {"source": str(env_notes.get("source") or "global"), "lines": raw_lines[:8]}

    try:
        wf_list = list_workflow_skills(project_dir=root if initialized else None, scope="auto", query=clean_query, home_dir=home_dir)
        extras["workflow_skills"] = [
            {"skill_id": str(w.get("skill_id") or ""), "summary": _clip(w.get("summary"), 140), "verified_count": int(w.get("verified_count") or 0)}
            for w in wf_list[: max(1, int(limit))]
        ]
    except (OSError, ValueError):
        extras["workflow_skills"] = []

    if clean_query:
        try:
            ext_hits = search_external_skills(clean_query, k=max(1, int(limit)), project_dir=root if initialized else None, home_dir=home_dir)
            extras["external_skill_hints"] = [
                {"id": str(h.get("id") or ""), "name": str(h.get("name") or ""), "source": str(h.get("source") or ""),
                 "location": str(h.get("location") or ""), "one_line_desc": _clip(h.get("one_line_desc"), 140)}
                for h in ext_hits
            ]
        except (OSError, ValueError):
            extras["external_skill_hints"] = []
    else:
        extras["external_skill_hints"] = []

    if initialized:
        try:
            q_data = load_compile_queue(root)
            if not q_data.get("items"):
                q_data = build_compile_queue(root, home_dir=home_dir, persist=False)
            pending = [it for it in (q_data.get("items") or []) if it.get("status") == "skill_compile_needed"]
            extras["skill_compile_needed"] = [
                {"skill_id": str(it.get("skill_id") or ""), "source_kind": str(it.get("source_kind") or ""), "summary": _clip(it.get("summary"), 120)}
                for it in pending[: max(1, int(limit))]
            ]
        except (OSError, ValueError):
            extras["skill_compile_needed"] = []
    return extras


def handle_crsi_skills(
    action: str = "list", *, skill_id: str | None = None, args: dict[str, Any] | None = None,
    query: str = "", workspace_dir: str | Path = ".", home_dir: str | Path | None = None,
    extra: Mapping[str, Any] | None = None, registry_mod: Any = _default_skill_registry,
) -> dict[str, Any]:
    """Dispatch `crsi_skills` MCP actions: list, run, propose, harden, lifecycle, external."""
    root = Path(workspace_dir).resolve()
    initialized = _is_initialized(root)
    norm_action = str(action or "list").strip().lower()
    if norm_action not in VALID_SKILL_ACTIONS:
        raise ValueError(f"Invalid action '{action}'. Must be one of: {', '.join(VALID_SKILL_ACTIONS)}.")

    params: dict[str, Any] = dict(args) if isinstance(args, Mapping) else {}
    if isinstance(extra, Mapping):
        for k, v in extra.items():
            if v is not None and k not in params:
                params[k] = v

    if norm_action == "list":
        list_fn = getattr(registry_mod, "list_skills", None) if registry_mod is not None else None
        if not callable(list_fn):
            return {"action": "list", "available": False, "skills": [], "count": 0}
        try:
            raw_hardened = list_fn(project_dir=root if initialized else None, query=query, home_dir=home_dir)
        except TypeError:
            raw_hardened = list_fn(root)
        compact_hardened = [
            {
                "skill_id": str(e.get("skill_id") or ""), "tier": "hardened", "summary": _clip(e.get("summary"), 140),
                "version": e.get("version"), "entry_args": e.get("entry_args") or [],
                **(({"signature": _clip(e.get("signature"), 160)} if e.get("signature") else {})),
            }
            for e in (raw_hardened if isinstance(raw_hardened, list) else [])[:20] if isinstance(e, dict)
        ]
        workflows = list_workflow_skills(project_dir=root if initialized else None, scope="auto", query=query, home_dir=home_dir)
        compact_wf = [
            {"skill_id": str(w.get("skill_id") or ""), "tier": "workflow", "summary": _clip(w.get("summary"), 140),
             "when_to_use": _clip(w.get("when_to_use"), 120), "verified_count": int(w.get("verified_count") or 0)}
            for w in workflows[:20]
        ]
        return {
            "action": "list", "available": True, "skills": compact_hardened,
            "workflow_skills": compact_wf, "count": len(compact_hardened), "workflow_count": len(compact_wf),
        }

    if norm_action == "run":
        clean_id = str(skill_id or params.get("skill_id") or "").strip()
        if not clean_id:
            raise ValueError("skill_id is required when action='run'.")
        runner = getattr(registry_mod, "run_hardened_skill", None) if registry_mod is not None else None
        if not callable(runner):
            return {"action": "run", "available": False, "ok": False, "skill_id": clean_id, "error": "skill_registry is not available yet."}
        try:
            res = runner(clean_id, args=args or {}, project_dir=root, home_dir=home_dir)
        except ValueError as exc:
            return {"action": "run", "available": True, "ok": False, "skill_id": clean_id, "error": str(exc)}
        ok_flag = bool(res.get("ok")) if isinstance(res, dict) and "ok" in res else (isinstance(res, dict) and res.get("exit_code") == 0)
        if initialized:
            try:
                recs = _sync_lifecycle_records(root, initialized=True, home_dir=home_dir)
                rec = recs.get(clean_id) or new_skill_lifecycle_record(clean_id, tier="hardened", verified=True)
                recs[clean_id] = record_skill_outcome(rec, passed=ok_flag, regressed=not ok_flag, integrity_ok=True)
                save_lifecycle_store(recs, root, scope="project", home_dir=home_dir)
            except (OSError, ValueError):
                pass
        return {"action": "run", "available": True, "ok": ok_flag, "skill_id": clean_id, "result": res}

    if norm_action == "propose":
        if params.get("steps") and params.get("summary") and params.get("when_to_use"):
            sid = str(skill_id or params.get("skill_id") or "").strip()
            if not sid:
                raise ValueError("skill_id is required when compiling a workflow skill via propose.")
            rec = compile_workflow_skill(
                sid, str(params["summary"]), str(params["when_to_use"]), list(params["steps"]),
                avoid=list(params.get("avoid") or ()), source_sim_ids=list(params.get("source_sim_ids") or ()),
                gist_refs=list(params.get("gist_refs") or ()),
                project_dir=root if initialized else None, scope="project" if initialized else "global", home_dir=home_dir,
            )
            return {"action": "propose", "ok": True, "compiled_workflow": rec}
        if not initialized:
            return {"action": "propose", "ok": True, "workflow_candidates": [], "compile_queue": {"pending_count": 0, "items": []}}
        wf_cands = detect_workflow_candidates(root, home_dir=home_dir, auto_promote=bool(params.get("auto_promote", False)))
        queue = build_compile_queue(root, home_dir=home_dir, persist=True)
        return {"action": "propose", "ok": True, "workflow_candidates": wf_cands[:10], "compile_queue": {"pending_count": queue["pending_count"], "items": queue["items"][:10]}}

    if norm_action == "harden":
        clean_id = str(skill_id or params.get("skill_id") or "").strip()
        summary, code, test_code = str(params.get("summary") or "").strip(), str(params.get("code") or ""), str(params.get("test_code") or "")
        source_sim_ids = list(params.get("source_sim_ids") or ())
        if not clean_id or not code or not test_code:
            raise ValueError("action='harden' requires skill_id, code, and test_code.")
        scope = str(params.get("scope") or ("project" if initialized else "global"))
        res = compile_hardened_skill(
            clean_id, summary or f"Hardened skill {clean_id}", code, test_code, source_sim_ids,
            project_dir=root if scope == "project" else None, scope=scope, home_dir=home_dir,
            entry_args=params.get("entry_args") if isinstance(params.get("entry_args"), dict) else None,
            compile_candidate_proof=params.get("compile_candidate_proof") if isinstance(params.get("compile_candidate_proof"), dict) else None,
            update_queue=initialized,
        )
        if res.get("ok") and initialized:
            try:
                recs = _sync_lifecycle_records(root, initialized=True, home_dir=home_dir)
                rec = recs.get(clean_id) or new_skill_lifecycle_record(clean_id, tier="hardened", summary=summary or clean_id, verified=True, accepted_refs=len(source_sim_ids))
                recs[clean_id] = record_skill_access(rec)
                save_lifecycle_store(recs, root, scope="project", home_dir=home_dir)
            except (OSError, ValueError):
                pass
        return {"action": "harden", **res}

    if norm_action == "lifecycle":
        recs = _sync_lifecycle_records(root, initialized=initialized, home_dir=home_dir)
        evaluated = evaluate_skill_lifecycle(list(recs.values()), query=query or None)
        if initialized and evaluated["skills"]:
            try:
                save_lifecycle_store({r["skill_id"]: r for r in evaluated["skills"]}, root, scope="project", home_dir=home_dir)
            except (OSError, ValueError):
                pass
        return {"action": "lifecycle", "ok": True, **evaluated}

    top_k = max(1, min(20, int(params.get("k", 5))))
    hits = search_external_skills(query, k=top_k, project_dir=root if initialized else None, home_dir=home_dir) if query.strip() else list_external_skills(project_dir=root if initialized else None, home_dir=home_dir, limit=top_k)
    return {"action": "external", "ok": True, "query": query, "count": len(hits), "skills": hits}
