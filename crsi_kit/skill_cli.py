"""CLI subcommands for `crsi-sim taste`, `crsi-sim skill`, and `crsi-sim handoff` (Plan 13.3).

100% Python 3.11+ stdlib (`<= 350` lines). Delegates from `sim_cli_parser.py` and `sim_cli.py`.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

from crsi_kit.external_skills import list_external_skills, search_external_skills
from crsi_kit.handoff import (
    build_handoff_bundle,
    load_handoff_state,
    render_handoff_prompt,
    save_handoff_state,
)
from crsi_kit.skill_compiler import (
    auto_compile_deterministic_helpers,
    build_compile_queue,
    compile_hardened_skill,
    compile_workflow_skill,
    detect_workflow_candidates,
    list_workflow_skills,
)
from crsi_kit.skill_lifecycle import (
    evaluate_skill_lifecycle,
    load_lifecycle_store,
    new_skill_lifecycle_record,
    save_lifecycle_store,
)
from crsi_kit.skill_registry import list_skills, run_hardened_skill
from crsi_kit.user_taste import (
    format_taste_for_orient,
    load_user_taste,
    reset_user_taste,
    update_user_taste,
)


def _register_skill_cli_parsers(sub: Any) -> None:
    """Register `taste`, `skill`, and `handoff` subcommands on `crsi-sim`."""
    p_taste = sub.add_parser("taste", help="Manage persistent cross-window user taste & analogy preferences")
    t_sub = p_taste.add_subparsers(dest="taste_action", required=True)

    p_t_show = t_sub.add_parser("show", help="Show effective user taste (global + project-local override)")
    p_t_show.add_argument("--json", action="store_true", dest="as_json")

    p_t_set = t_sub.add_parser("set", help="Update user taste keys in global or project-local scope")
    p_t_set.add_argument("--scope", default="global", choices=("global", "local"))
    p_t_set.add_argument("--style", default=None, help="Comma-separated response style items")
    p_t_set.add_argument("--verify", default=None, help="Comma-separated verification rules")
    p_t_set.add_argument("--analogy", default=None, help="Analogy preference text")
    p_t_set.add_argument("--handoff", default=None, help="Handoff contract text")
    p_t_set.add_argument("--reuse-first", default=None, choices=("true", "false"))
    p_t_set.add_argument("--json", action="store_true", dest="as_json")

    p_t_reset = t_sub.add_parser("reset", help="Reset global taste to defaults or remove local override")
    p_t_reset.add_argument("--scope", default="global", choices=("global", "local"))
    p_t_reset.add_argument("--json", action="store_true", dest="as_json")

    p_sk = sub.add_parser("skill", help="Manage Tier-1 workflows, Tier-2 hardened skills, lifecycle & external router")
    s_sub = p_sk.add_subparsers(dest="skill_action", required=True)

    p_s_list = s_sub.add_parser("list", help="List workflow and/or hardened skills")
    p_s_list.add_argument("--tier", default="all", choices=("workflow", "hardened", "all"))
    p_s_list.add_argument("--scope", default="auto", choices=("auto", "project", "global"))
    p_s_list.add_argument("--query", default="")
    p_s_list.add_argument("--json", action="store_true", dest="as_json")

    p_s_queue = s_sub.add_parser("queue", help="Inspect or rebuild the Tier-2 skill compile queue")
    p_s_queue.add_argument("--no-persist", action="store_true", help="Compute queue without writing disk")
    p_s_queue.add_argument("--json", action="store_true", dest="as_json")

    p_s_comp = s_sub.add_parser("compile", help="Compile Tier-1 workflows or deterministic Tier-2 helpers")
    p_s_comp.add_argument("--tier", default="workflow", choices=("workflow", "hardened", "all"))
    p_s_comp.add_argument("--scope", default="project", choices=("project", "global"))
    p_s_comp.add_argument("--auto-promote", action="store_true", help="Auto-promote detected Tier-1 workflows")
    p_s_comp.add_argument("--skill-id", default=None)
    p_s_comp.add_argument("--summary", default=None)
    p_s_comp.add_argument("--when", default=None, dest="when_to_use")
    p_s_comp.add_argument("--steps", nargs="+", default=None)
    p_s_comp.add_argument("--avoid", nargs="*", default=[])
    p_s_comp.add_argument("--source-ref", nargs="*", default=[], dest="source_sim_ids")
    p_s_comp.add_argument("--json", action="store_true", dest="as_json")

    p_s_hard = s_sub.add_parser("harden", help="Harden a Python skill via isolated unittest + SHA-256 lock")
    p_s_hard.add_argument("--skill-id", required=True)
    p_s_hard.add_argument("--summary", required=True)
    p_s_hard.add_argument("--code-file", required=True)
    p_s_hard.add_argument("--test-file", required=True)
    p_s_hard.add_argument("--source-ref", nargs="+", required=True, dest="source_sim_ids")
    p_s_hard.add_argument("--scope", default="project", choices=("project", "global"))
    p_s_hard.add_argument("--json", action="store_true", dest="as_json")

    p_s_life = s_sub.add_parser("lifecycle", help="Evaluate ACT-R activation, decay, dormancy & composite scores")
    p_s_life.add_argument("--query", default="")
    p_s_life.add_argument("--scope", default="project", choices=("project", "global"))
    p_s_life.add_argument("--persist", action="store_true", help="Persist evaluated lifecycle records")
    p_s_life.add_argument("--json", action="store_true", dest="as_json")

    p_s_run = s_sub.add_parser("run", help="Run a hardened read-only Python skill")
    p_s_run.add_argument("skill_id")
    p_s_run.add_argument("--args", default="{}", help="JSON object of skill arguments")
    p_s_run.add_argument("--scope", default="auto", choices=("auto", "project", "global"))
    p_s_run.add_argument("--json", action="store_true", dest="as_json")

    p_s_ext = s_sub.add_parser("external", help="Query reference-only external skills router (zero code copy)")
    p_s_ext.add_argument("--query", default="")
    p_s_ext.add_argument("--k", type=int, default=5)
    p_s_ext.add_argument("--json", action="store_true", dest="as_json")

    p_ho = sub.add_parser("handoff", help="Show, save, or render a copy-paste next-window handoff prompt")
    h_sub = p_ho.add_subparsers(dest="handoff_action", required=True)
    for act in ("show", "save", "prompt"):
        p_act = h_sub.add_parser(act, help=f"{act.capitalize()} handoff state or prompt")
        p_act.add_argument("--next-phase", default=None)
        p_act.add_argument("--summary", default="")
        p_act.add_argument("--json", action="store_true", dest="as_json")


def _print_json(data: Any) -> int:
    print(json.dumps(data, indent=2, ensure_ascii=False))
    return 0


def _handle_taste_cli(args: argparse.Namespace, ledger_path: Path) -> int:
    root = ledger_path.parent
    try:
        if args.taste_action == "show":
            eff = load_user_taste(project_dir=root)
            compact = format_taste_for_orient(eff)
            if args.as_json:
                return _print_json({"effective": eff, "compact": compact})
            print(compact)
            return 0
        if args.taste_action == "set":
            updates: dict[str, Any] = {}
            if args.style is not None:
                updates["response_style"] = args.style
            if args.verify is not None:
                updates["verification_rules"] = args.verify
            if args.analogy is not None:
                updates["analogy_preferences"] = args.analogy
            if args.handoff is not None:
                updates["handoff_contract"] = args.handoff
            if args.reuse_first is not None:
                updates["skill_reuse_first"] = args.reuse_first == "true"
            if not updates:
                print("Provide at least one flag (--style, --verify, --analogy, --handoff, --reuse-first).", file=sys.stderr)
                return 1
            eff = update_user_taste(updates, scope=args.scope, project_dir=root)
            return _print_json({"updated": True, "scope": args.scope, "effective": eff}) if args.as_json else (print(format_taste_for_orient(eff)) or 0)
        if args.taste_action == "reset":
            eff = reset_user_taste(scope=args.scope, project_dir=root)
            return _print_json({"reset": True, "scope": args.scope, "effective": eff}) if args.as_json else (print(format_taste_for_orient(eff)) or 0)
    except ValueError as exc:
        print(f"Taste error: {exc}", file=sys.stderr)
        return 1
    return 1


def _handle_skill_cli(args: argparse.Namespace, ledger_path: Path) -> int:
    root = ledger_path.parent
    act = args.skill_action
    try:
        if act == "list":
            wf = list_workflow_skills(project_dir=root, scope=args.scope, query=args.query) if args.tier in ("workflow", "all") else []
            hd = list_skills(project_dir=root, scope=args.scope, query=args.query) if args.tier in ("hardened", "all") else []
            payload = {"tier": args.tier, "workflow_skills": wf, "hardened_skills": hd, "counts": {"workflow": len(wf), "hardened": len(hd)}}
            if args.as_json:
                return _print_json(payload)
            print(f"Skills ({len(wf)} workflow, {len(hd)} hardened):")
            for w in wf:
                print(f"  [workflow] {w['skill_id']} (n={w.get('verified_count', 0)}): {w.get('summary', '')}")
            for h in hd:
                print(f"  [hardened] {h['skill_id']} (v{h.get('version', '1.0.0')}): {h.get('summary', '')}")
            return 0

        if act == "queue":
            q = build_compile_queue(root, persist=not args.no_persist)
            if args.as_json:
                return _print_json(q)
            print(f"Compile Queue: {q['pending_count']} pending / {len(q['items'])} total")
            for it in q["items"][:15]:
                print(f"  [{it.get('status')}] {it.get('skill_id')} ({it.get('source_kind')}): {it.get('summary', '')}")
            return 0

        if act == "compile":
            out: dict[str, Any] = {}
            if args.skill_id and args.summary and args.when_to_use and args.steps:
                out["workflow"] = compile_workflow_skill(
                    args.skill_id, args.summary, args.when_to_use, args.steps,
                    avoid=args.avoid, source_sim_ids=args.source_sim_ids, project_dir=root, scope=args.scope,
                )
            else:
                if args.tier in ("workflow", "all"):
                    out["workflow_candidates"] = detect_workflow_candidates(root, auto_promote=args.auto_promote, scope=args.scope)
                if args.tier in ("hardened", "all"):
                    out["hardened"] = auto_compile_deterministic_helpers(root, scope=args.scope)
            return _print_json(out) if args.as_json else (print(json.dumps(out, indent=2, ensure_ascii=False)) or 0)

        if act == "harden":
            code = Path(args.code_file).read_text(encoding="utf-8")
            test_code = Path(args.test_file).read_text(encoding="utf-8")
            res = compile_hardened_skill(
                args.skill_id, args.summary, code, test_code, args.source_sim_ids,
                project_dir=root if args.scope == "project" else None, scope=args.scope,
            )
            if args.as_json:
                _print_json(res)
            else:
                print(f"Harden {args.skill_id}: {res['status']}" + (f" ({res['error']})" if res.get("error") else ""))
            return 0 if res.get("ok") else 1

        if act == "lifecycle":
            store = load_lifecycle_store(root if args.scope == "project" else None, scope=args.scope)
            recs = {str(k): dict(v) for k, v in (store.get("skills") or {}).items()}
            for w in list_workflow_skills(project_dir=root, scope="auto"):
                recs.setdefault(w["skill_id"], new_skill_lifecycle_record(w["skill_id"], tier="workflow", summary=w.get("summary", ""), verified=int(w.get("verified_count", 0)) > 0, accepted_refs=int(w.get("verified_count", 0))))
            for h in list_skills(project_dir=root, scope="auto"):
                recs.setdefault(h["skill_id"], new_skill_lifecycle_record(h["skill_id"], tier="hardened", summary=h.get("summary", ""), verified=True, accepted_refs=len(h.get("source_sim_ids") or ())))
            ev = evaluate_skill_lifecycle(list(recs.values()), query=args.query or None)
            if args.persist and ev["skills"]:
                save_lifecycle_store({r["skill_id"]: r for r in ev["skills"]}, root if args.scope == "project" else None, scope=args.scope)
            if args.as_json:
                return _print_json(ev)
            print(f"Skill Lifecycle ({ev['ranking_engine']}): {ev['counts']}")
            for r in ev["skills"][:15]:
                print(f"  [{r['status']}] {r['skill_id']} ({r['tier']}) B_i={r['activation']} score={r['composite_score']} — {r['why_state']}")
            return 0

        if act == "run":
            parsed_args = json.loads(args.args) if args.args else {}
            res = run_hardened_skill(args.skill_id, args=parsed_args, project_dir=root, scope=args.scope)
            if args.as_json:
                _print_json(res)
            else:
                print(res.get("stdout") or json.dumps(res, indent=2, ensure_ascii=False))
            return 0 if res.get("ok") else 1

        if act == "external":
            hits = search_external_skills(args.query, k=args.k, project_dir=root) if args.query.strip() else list_external_skills(project_dir=root, limit=args.k)
            if args.as_json:
                return _print_json({"query": args.query, "count": len(hits), "skills": hits})
            print(f"External Skills ({len(hits)}):")
            for h in hits:
                print(f"  [{h['source']}] {h['name']} ({h['id']}) -> {h['location']} | {h['one_line_desc']}")
            return 0
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"Skill CLI error: {exc}", file=sys.stderr)
        return 1
    return 1


def _handle_handoff_cli(args: argparse.Namespace, ledger_path: Path) -> int:
    root = ledger_path.parent
    act = args.handoff_action
    try:
        if act == "show":
            saved = load_handoff_state(root)
            bundle = saved or build_handoff_bundle(root, next_phase=args.next_phase, summary=args.summary)
            return _print_json(bundle) if args.as_json else (print(render_handoff_prompt(bundle), end="") or 0)
        if act == "save":
            res = save_handoff_state(root, next_phase=args.next_phase, summary=args.summary)
            return _print_json(res) if args.as_json else (print(f"Saved handoff to {res['path']}") or 0)
        if act == "prompt":
            bundle = build_handoff_bundle(root, next_phase=args.next_phase, summary=args.summary)
            prompt = render_handoff_prompt(bundle)
            return _print_json({"prompt": prompt, "bundle": bundle}) if args.as_json else (print(prompt, end="") or 0)
    except (OSError, ValueError) as exc:
        print(f"Handoff error: {exc}", file=sys.stderr)
        return 1
    return 1
