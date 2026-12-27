"""Native MCP tool implementations for `crsi-mcp` (100% Python 3.11+ stdlib).

Provides 5 sparse, token-efficient tools over existing `crsi_kit` engines:
1. `crsi_orient`   — auto-detects project vs. global mode; zero stray files in blank workspaces.
2. `crsi_retrieve` — strict sparse BM25/FTS5 retrieval with `.crsi_local/retrieval_trace.jsonl`.
3. `crsi_advise`   — pre-edit risk & conditional rule advisor wrapping `risk_advisor`.
4. `crsi_skills`   — lists or invokes hardened read-only skills (graceful when unwired).
5. `crsi_log_turn` — appends sanitized Layer C conversation turns via `convo_store`.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
from typing import Any
import uuid

from crsi_kit.convo_store import add_conversation_turn, sanitize_convo_text
from crsi_kit.mcp_skill_ops import build_orient_plan13_extras, handle_crsi_skills
from crsi_kit.memory_index import search_unified_memories
from crsi_kit.memory_outcome import build_memory_scoreboard
from crsi_kit.risk_advisor import assess_edit_risk
from crsi_kit.sim_store import _now_iso, file_lock, resolve_home_dir, sanitize_text
from crsi_kit import skill_registry as _skill_registry
from crsi_kit.sparse_filter import (
    DEFAULT_MAX_QUERY_REJECTIONS,
    filter_episodes_sparse,
    filter_open_rejections,
)
from crsi_kit.status import CHARS_PER_TOKEN, LEDGER_FILENAME, build_status

RETRIEVAL_TRACE_REL = Path(".crsi_local") / "retrieval_trace.jsonl"
RETRIEVAL_TRACE_LOCK_REL = Path(".crsi_local") / ".retrieval_trace.lock"
DEFAULT_ORIENT_LIMIT = 3
MAX_RETRIEVE_K = 20
_PROCESS_SESSION_ID = f"mcp-{uuid.uuid4().hex[:12]}"


def _tool_def(name: str, description: str, properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {
        "name": name,
        "description": description,
        "inputSchema": {"type": "object", "properties": properties, "required": required},
    }


TOOL_DEFINITIONS: list[dict[str, Any]] = [
    _tool_def(
        "crsi_orient",
        "Orient in project or global mode without full ledger scans or stray files. Returns top-3 rules/episodes/gists/skills.",
        {
            "query": {"type": "string", "description": "Task or topic query for sparse orientation."},
            "workspace_dir": {"type": "string", "default": "."},
            "budget": {"type": "integer", "default": 600, "minimum": 100, "maximum": 4000},
        },
        ["query"],
    ),
    _tool_def(
        "crsi_retrieve",
        "Strict sparse BM25/FTS5 retrieval across episodes, conditional rules, and gists with project retrieval trace logging.",
        {
            "query": {"type": "string", "description": "Search keywords or problem topic."},
            "k": {"type": "integer", "default": 3, "minimum": 1, "maximum": MAX_RETRIEVE_K},
            "scope": {"type": "string", "enum": ["auto", "project", "global", "all"], "default": "auto"},
            "workspace_dir": {"type": "string", "default": "."},
        },
        ["query"],
    ),
    _tool_def(
        "crsi_advise",
        "Assess pre-edit risk, historical rejections, hotspots, and active conditional rules.",
        {
            "targets": {"oneOf": [{"type": "array", "items": {"type": "string"}}, {"type": "string"}]},
            "rationale": {"type": "string"},
            "workspace_dir": {"type": "string", "default": "."},
            "problem_id": {"type": "string"},
        },
        ["targets", "rationale"],
    ),
    _tool_def(
        "crsi_skills",
        "List, run, propose, harden, evaluate lifecycle, or query external reference skills.",
        {
            "action": {"type": "string", "enum": ["list", "run", "propose", "harden", "lifecycle", "external"], "default": "list"},
            "skill_id": {"type": "string"},
            "args": {"type": "object"},
            "query": {"type": "string", "default": ""},
            "summary": {"type": "string"},
            "code": {"type": "string"},
            "test_code": {"type": "string"},
            "source_sim_ids": {"type": "array", "items": {"type": "string"}},
            "when_to_use": {"type": "string"},
            "steps": {"type": "array", "items": {"type": "string"}},
            "avoid": {"type": "array", "items": {"type": "string"}},
            "k": {"type": "integer", "default": 5},
            "workspace_dir": {"type": "string", "default": "."},
        },
        ["action"],
    ),
    _tool_def(
        "crsi_log_turn",
        "Append a sanitized Layer C conversation turn to the global conversation journal.",
        {
            "prompt": {"type": "string"},
            "insight": {"type": "string"},
            "facts": {"oneOf": [{"type": "array", "items": {"type": "string"}}, {"type": "string"}]},
            "pareto": {"type": "string"},
            "thinking_effort": {"type": "string", "enum": ["low", "medium", "high", "unknown"], "default": "medium"},
            "workspace_dir": {"type": "string", "default": "."},
            "prompt_what": {"type": "string"},
            "tags": {"type": "array", "items": {"type": "string"}},
        },
        ["prompt", "insight", "facts", "pareto"],
    ),
]


def is_initialized_project(workspace_dir: str | Path) -> bool:
    """Return True if workspace_dir already contains CRSI project state."""
    root = Path(workspace_dir).resolve()
    return (
        (root / LEDGER_FILENAME).is_file()
        or (root / "crsi_rules.jsonl").is_file()
        or (root / ".crsi_local").is_dir()
    )


def _clip(text: Any, limit: int = 180) -> str:
    cleaned = sanitize_text(str(text or "")).strip()
    return cleaned if len(cleaned) <= limit else cleaned[: max(0, limit - 1)].rstrip() + "…"


def _compact_rule(rule: dict[str, Any]) -> dict[str, Any]:
    return {
        "rule_id": str(rule.get("rule_id") or ""), "source": str(rule.get("source") or "project"),
        "when": _clip(rule.get("when"), 120), "action_do": _clip(rule.get("action_do"), 140),
        "action_avoid": _clip(rule.get("action_avoid"), 120),
        "salience": rule.get("salience"), "relevance": rule.get("relevance"),
    }


def _compact_episode(ep: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(ep.get("id") or ""), "source": str(ep.get("source") or "local"),
        "problem_id": str(ep.get("problem_id") or ""), "verdict": str(ep.get("verdict") or ""),
        "target": _clip(ep.get("target"), 80), "rationale": _clip(ep.get("rationale"), 140),
        "relevance": ep.get("relevance"),
    }


def _compact_gist(gist: dict[str, Any]) -> dict[str, Any]:
    return {
        "gist_id": str(gist.get("gist_id") or ""), "kind": str(gist.get("kind") or ""),
        "summary": _clip(gist.get("summary"), 160), "concept_tags": list(gist.get("concept_tags") or [])[:5],
        "strength": gist.get("strength"), "relevance": gist.get("relevance"),
    }


def _load_optional_skill_registry() -> Any | None:
    return _skill_registry


def _list_skills_safe(
    root: Path, *, query: str = "", limit: int = DEFAULT_ORIENT_LIMIT, home_dir: str | Path | None = None
) -> tuple[bool, list[dict[str, Any]]]:
    mod = _load_optional_skill_registry()
    list_fn = getattr(mod, "list_skills", None) if mod is not None else None
    if not callable(list_fn):
        return False, []
    try:
        raw = list_fn(project_dir=root, query=query, home_dir=home_dir)
    except TypeError:
        raw = list_fn(root)
    except (OSError, ValueError):
        return True, []
    if not isinstance(raw, list):
        return True, []
    out = [
        {
            "skill_id": str(e.get("skill_id") or ""),
            "summary": _clip(e.get("summary"), 140),
            "version": e.get("version"),
            "entry_args": e.get("entry_args") or [],
            **(({"signature": _clip(e.get("signature"), 160)} if e.get("signature") else {})),
        }
        for e in raw[: max(1, int(limit))]
        if isinstance(e, dict)
    ]
    return True, out


def _compile_candidates_safe(root: Path, *, home_dir: str | Path | None = None) -> list[str]:
    try:
        sb = build_memory_scoreboard(root, home_dir=home_dir)
        return [str(mid) for mid in (sb.get("compile_candidates") or [])[:DEFAULT_ORIENT_LIMIT]]
    except (OSError, ValueError):
        return []


def _enforce_budget(payload: dict[str, Any], budget_tokens: int) -> dict[str, Any]:
    char_limit = max(400, int(budget_tokens) * CHARS_PER_TOKEN)
    if len(json.dumps(payload, ensure_ascii=False)) <= char_limit:
        payload["truncated"] = False
        return payload
    trimmed = dict(payload)
    for key in (
        "gists", "episodes", "external_skill_hints", "workflow_skills", "skill_compile_needed",
        "skills", "compile_candidates", "rules", "next_actions", "warnings",
    ):
        items = list(trimmed.get(key) or [])
        while items and len(json.dumps(trimmed, ensure_ascii=False)) > char_limit:
            items.pop()
            trimmed[key] = items
    if len(json.dumps(trimmed, ensure_ascii=False)) > char_limit:
        trimmed.pop("environment_notes", None)
    if len(json.dumps(trimmed, ensure_ascii=False)) > char_limit and isinstance(trimmed.get("user_taste"), str):
        excess = len(json.dumps(trimmed, ensure_ascii=False)) - char_limit
        keep = max(0, len(trimmed["user_taste"]) - excess - 3)
        trimmed["user_taste"] = (trimmed["user_taste"][:keep].rstrip() + "...") if keep >= 8 else ""
    for opt_key in ("external_skill_hints", "workflow_skills", "skill_compile_needed", "user_taste"):
        if len(json.dumps(trimmed, ensure_ascii=False)) > char_limit and not trimmed.get(opt_key):
            trimmed.pop(opt_key, None)
    trimmed["truncated"] = True
    return trimmed


def _append_retrieval_trace(
    root: Path, *, query: str, scope: str, memory_ids: list[str], session_id: str | None = None
) -> bool:
    """Append a retrieval attribution line ONLY for initialized CRSI projects."""
    if not is_initialized_project(root):
        return False
    trace_path = root / RETRIEVAL_TRACE_REL
    trace_path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "session_id": str(session_id or os.environ.get("CRSI_SESSION_ID") or _PROCESS_SESSION_ID),
        "timestamp": _now_iso(),
        "query": sanitize_text(query),
        "scope": scope,
        "memory_ids": list(memory_ids),
    }
    with file_lock(root / RETRIEVAL_TRACE_LOCK_REL):
        with trace_path.open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    return True


def crsi_orient(
    query: str,
    workspace_dir: str | Path = ".",
    budget: int = 600,
    *,
    home_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Auto-detect project vs. global mode and return sparse top-3 orientation."""
    root = Path(workspace_dir).resolve()
    clean_query = str(query or "").strip()
    eff_budget = max(100, min(4000, int(budget)))
    initialized = is_initialized_project(root)
    _, skills = _list_skills_safe(root, query=clean_query, limit=DEFAULT_ORIENT_LIMIT, home_dir=home_dir)

    status = build_status(
        project_dir=root, home_dir=home_dir, probe=False, recent=DEFAULT_ORIENT_LIMIT,
        query=clean_query or None, query_limit=DEFAULT_ORIENT_LIMIT,
        include_global=True, include_gists=True, global_mode=not initialized,
    )
    payload: dict[str, Any] = {
        "mode": "project" if initialized else "global", "initialized_project": initialized,
        "workspace_dir": str(root), "query": clean_query, "budget": eff_budget,
        "open_rejections": [],
        "rules": [_compact_rule(r) for r in (status.get("active_rules") or [])[:DEFAULT_ORIENT_LIMIT]],
        "episodes": [],
        "gists": [_compact_gist(g) for g in (status.get("related_gists") or [])[:DEFAULT_ORIENT_LIMIT]],
        "skills": skills, "warnings": list(status.get("warnings") or [])[:4],
        "next_actions": list(status.get("next_actions") or [])[:3],
    }

    payload.update(
        build_orient_plan13_extras(
            root, initialized=initialized, status=status, clean_query=clean_query,
            limit=DEFAULT_ORIENT_LIMIT, home_dir=home_dir,
        )
    )

    if not initialized:
        eps = filter_episodes_sparse(status.get("cross_project_lessons") or [], clean_query or None, max_items=DEFAULT_ORIENT_LIMIT)
        payload["episodes"] = [_compact_episode(ep) for ep in eps]
        return _enforce_budget(payload, eff_budget)

    ledger = status.get("ledger") or {}
    open_rej = filter_open_rejections(ledger.get("rejected_by_problem") or {}, clean_query or None, max_items=DEFAULT_MAX_QUERY_REJECTIONS)
    raw_eps = status.get("relevant_memories") if clean_query else (ledger.get("recent") or [])
    eps = filter_episodes_sparse(raw_eps or [], clean_query or None, max_items=DEFAULT_ORIENT_LIMIT)
    ap = status.get("active_plan")
    compile_cands = _compile_candidates_safe(root, home_dir=home_dir)
    if compile_cands:
        payload["compile_candidates"] = compile_cands
        payload["next_actions"] = (
            payload["next_actions"][:2] + [f"Compile-ready memories ({', '.join(compile_cands)}): harden via skill_registry."]
        )
    payload.update({
        "recommended_eval_cmd": status.get("recommended_eval_cmd"),
        "pending_snapshot": bool((status.get("snapshot") or {}).get("active")),
        "pending_worktree": bool((status.get("worktree") or {}).get("active")),
        "active_plan": (
            {"plan_path": ap.get("plan_path"), "current_phase": ap.get("current_phase"), "status": ap.get("status")}
            if isinstance(ap, dict) and not ap.get("corrupt") else None
        ),
        "open_rejections": open_rej[:DEFAULT_MAX_QUERY_REJECTIONS],
        "episodes": [_compact_episode(ep) for ep in eps],
    })
    return _enforce_budget(payload, eff_budget)


def crsi_retrieve(
    query: str,
    k: int = 3,
    scope: str = "auto",
    workspace_dir: str | Path = ".",
    *,
    session_id: str | None = None,
    home_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Strict sparse BM25/FTS5 retrieval with optional trace logging in initialized projects."""
    root = Path(workspace_dir).resolve()
    home = resolve_home_dir(home_dir)
    clean_query = str(query or "").strip()
    top_k = max(1, min(MAX_RETRIEVE_K, int(k)))
    norm_scope = str(scope or "auto").strip().lower()
    if norm_scope not in ("auto", "project", "global", "all"):
        raise ValueError(f"Invalid scope '{scope}'. Must be one of: auto, project, global, all.")

    initialized = is_initialized_project(root)
    eff_scope = ("all" if initialized else "global") if norm_scope == "auto" else norm_scope
    if eff_scope == "project" and not initialized:
        return {
            "query": clean_query, "k": top_k, "scope": eff_scope, "engine": "none",
            "episodes": [], "rules": [], "gists": [], "memory_ids": [], "trace_logged": False,
        }

    if eff_scope == "global":
        search_root, include_global, include_gists, use_fts5 = home / ".crsi" / "__global_only__", True, True, False
    elif eff_scope == "project":
        search_root, include_global, include_gists, use_fts5 = root, False, False, None
    else:
        search_root, include_global, include_gists, use_fts5 = root, True, True, (None if initialized else False)

    unified = search_unified_memories(
        search_root, query=clean_query, include_episodes=True, include_rules=True,
        include_gists=include_gists, include_global=include_global,
        limit=top_k, home_dir=home, use_fts5=use_fts5,
    )
    raw_eps, raw_rules, raw_gists = unified.get("episodes") or [], unified.get("rules") or [], unified.get("gists") or []
    if clean_query:
        raw_eps = filter_episodes_sparse(raw_eps, clean_query, max_items=top_k)
        raw_rules = [r for r in raw_rules if float(r.get("relevance") or 0.0) > 0.0][:top_k]
        raw_gists = [g for g in raw_gists if float(g.get("relevance") or 0.0) > 0.0][:top_k]
    else:
        raw_eps, raw_rules, raw_gists = raw_eps[:top_k], raw_rules[:top_k], raw_gists[:top_k]

    episodes = [_compact_episode(ep) for ep in raw_eps]
    rules = [_compact_rule(r) for r in raw_rules]
    gists = [_compact_gist(g) for g in raw_gists]
    memory_ids = list(dict.fromkeys(
        mid for mid in ([r["rule_id"] for r in rules] + [ep["id"] for ep in episodes] + [g["gist_id"] for g in gists]) if mid
    ))
    trace_logged = _append_retrieval_trace(
        root, query=clean_query, scope=eff_scope, memory_ids=memory_ids, session_id=session_id
    )
    return {
        "query": clean_query, "k": top_k, "scope": eff_scope,
        "engine": str(unified.get("engine") or "python_bm25"),
        "episodes": episodes, "rules": rules, "gists": gists,
        "memory_ids": memory_ids, "trace_logged": trace_logged,
    }


def crsi_advise(
    targets: list[str] | str, rationale: str, workspace_dir: str | Path = ".", *,
    problem_id: str | None = None, include_global: bool = True, home_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Wrap `risk_advisor.assess_edit_risk` with zero stray files in blank workspaces."""
    root = Path(workspace_dir).resolve()
    if is_initialized_project(root):
        return assess_edit_risk(root, targets, rationale, problem_id=problem_id, include_global=include_global, home_dir=home_dir)
    with tempfile.TemporaryDirectory(prefix="crsi_mcp_advise_") as tmp_dir:
        return assess_edit_risk(tmp_dir, targets, rationale, problem_id=problem_id, include_global=include_global, home_dir=home_dir)


def crsi_skills(
    action: str = "list", skill_id: str | None = None, args: dict[str, Any] | None = None,
    query: str = "", workspace_dir: str | Path = ".", *, home_dir: str | Path | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """List, run, propose, harden, evaluate lifecycle, or query external skills."""
    return handle_crsi_skills(
        action, skill_id=skill_id, args=args, query=query,
        workspace_dir=workspace_dir, home_dir=home_dir, extra=extra,
        registry_mod=_load_optional_skill_registry(),
    )


def crsi_log_turn(
    prompt: str, insight: str, facts: list[str] | str, pareto: str,
    thinking_effort: str = "medium", workspace_dir: str | Path = ".", *,
    prompt_what: str | None = None, tags: list[str] | str | None = None,
    model: str = "mcp-client", session_id: str | None = None, home_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Wrap Layer C `convo_store.add_conversation_turn` without creating workspace files."""
    root = Path(workspace_dir).resolve()
    project_name = sanitize_convo_text(root.name) if is_initialized_project(root) else "global"
    entry = add_conversation_turn(
        prompt=prompt, insight=insight, pareto_80_20=pareto, important_facts=facts,
        project=project_name or "global", model=model, thinking_effort=thinking_effort,
        prompt_what=prompt_what, tags=tags, session_id=session_id, home_dir=home_dir, sync_md_path=None,
    )
    return {
        "logged": True, "turn_id": entry["turn_id"], "project": entry["project"],
        "thinking_effort": entry["thinking_effort"], "timestamp": entry["timestamp"],
    }


def dispatch_tool(
    name: str,
    arguments: dict[str, Any] | None = None,
    *,
    default_workspace: str | Path = ".",
    home_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Validate tool name and dispatch to the matching native MCP tool."""
    args = dict(arguments) if isinstance(arguments, dict) else {}
    ws = args.get("workspace_dir", default_workspace)
    if name == "crsi_orient":
        return crsi_orient(str(args.get("query", "")), workspace_dir=ws, budget=int(args.get("budget", 600)), home_dir=home_dir)
    if name == "crsi_retrieve":
        return crsi_retrieve(str(args.get("query", "")), k=int(args.get("k", 3)), scope=str(args.get("scope", "auto")), workspace_dir=ws, home_dir=home_dir)
    if name == "crsi_advise":
        if "targets" not in args or "rationale" not in args:
            raise ValueError("crsi_advise requires 'targets' and 'rationale'.")
        return crsi_advise(args["targets"], str(args["rationale"]), workspace_dir=ws, problem_id=args.get("problem_id"), home_dir=home_dir)
    if name == "crsi_skills":
        raw_args = args.get("args") if isinstance(args.get("args"), dict) else None
        extra_keys = {
            k: args[k] for k in ("summary", "code", "test_code", "source_sim_ids", "when_to_use", "steps", "avoid", "k", "scope", "auto_promote", "entry_args", "compile_candidate_proof")
            if k in args
        }
        return crsi_skills(
            str(args.get("action", "list")), skill_id=args.get("skill_id"), args=raw_args,
            query=str(args.get("query", "")), workspace_dir=ws, home_dir=home_dir, extra=extra_keys,
        )
    if name == "crsi_log_turn":
        for req in ("prompt", "insight", "facts", "pareto"):
            if req not in args:
                raise ValueError(f"crsi_log_turn requires '{req}'.")
        return crsi_log_turn(
            str(args["prompt"]), str(args["insight"]), args["facts"], str(args["pareto"]),
            thinking_effort=str(args.get("thinking_effort", "medium")), workspace_dir=ws,
            prompt_what=args.get("prompt_what"), tags=args.get("tags"), home_dir=home_dir,
        )
    raise KeyError(f"Unknown tool: {name}")
