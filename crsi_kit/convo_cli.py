"""CLI parser registration and handlers for `crsi-sim convo` (Layer C Conversation Journal)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

from crsi_kit.convo_store import (
    CONVO_MD_FILENAME,
    ConvoJournalError,
    VALID_THINKING_EFFORTS,
    add_conversation_turn,
    export_conversations_csv,
    export_conversations_markdown,
    load_conversations,
    promote_turn_to_gist,
    query_conversations,
    repair_conversations,
)
from crsi_kit.sim_store import atomic_write_text


def _register_convo_parser(sub: Any) -> None:
    """Attach `crsi-sim convo` subcommands onto the main `crsi-sim` subparsers."""
    p_convo = sub.add_parser(
        "convo",
        help="Global Human Conversation Journal (Layer C: sanitized, structured 5W1H + weighted relevance query)",
    )
    convo_sub = p_convo.add_subparsers(dest="convo_action", required=True)

    p_add = convo_sub.add_parser("add", help="Record a sanitized conversation turn to $CRSI_HOME/.crsi/conversations.jsonl")
    p_add.add_argument("--prompt", required=True, help="User prompt (personal emails/paths/keys auto-replaced with samples)")
    p_add.add_argument("--insight", required=True, help="Concise core insight from the response")
    p_add.add_argument("--pareto", required=True, help="Pareto 80/20 takeaway (20%% that gives 80%% result)")
    p_add.add_argument("--facts", nargs="*", default=[], help="Important things to know (space-separated strings)")
    p_add.add_argument("--prompt-what", default=None, help="Distilled 'What?' question from prompt (skipped for trivial prompts)")
    p_add.add_argument(
        "--thinking-effort",
        default="unknown",
        choices=VALID_THINKING_EFFORTS,
        help="Agent thinking effort level (low | medium | high | unknown)",
    )
    p_add.add_argument("--why", default=None, help="Why (1 measurable sentence; omit if not constructable)")
    p_add.add_argument("--how", default=None, help="How (1 measurable sentence; omit if not constructable)")
    p_add.add_argument("--why-this", default=None, help="Why this approach (1 sentence; omit if not constructable)")
    p_add.add_argument("--why-now", default=None, help="Why now / timing (1 sentence; omit if not constructable)")
    p_add.add_argument("--where", default=None, help="Where in codebase/workflow (1 sentence; omit if not constructable)")
    p_add.add_argument("--who", default=None, help="Who benefits / audience (1 sentence; omit if not constructable)")
    p_add.add_argument("--tags", nargs="*", default=[], help="Topic tags for filtering and relevance weighting")
    p_add.add_argument("--sim", nargs="*", default=[], dest="sim_ids", help="Linked SIM entry IDs (e.g. SIM-0107)")
    p_add.add_argument("--files", nargs="*", default=[], help="Linked workspace file paths")
    p_add.add_argument("--model", default="unknown", help="Model name (e.g. gemini-4-neon)")
    p_add.add_argument("--project", default=None, help="Project name (defaults to current folder name)")
    p_add.add_argument("--session-id", default=None, help="Optional session identifier (defaults to YYYY-MM-DD)")
    p_add.add_argument("--sync-md", action="store_true", help="Also refresh project CONVERSATION_LOG.md")
    p_add.add_argument("--store", default=None, help="Optional explicit conversations JSONL path")
    p_add.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_list = convo_sub.add_parser("list", help="List recorded conversation turns")
    p_list.add_argument("--project", default=None, help="Filter by project name (defaults to current project unless --all-projects)")
    p_list.add_argument("--all-projects", action="store_true", help="Include turns across all projects")
    p_list.add_argument("--effort", default=None, choices=VALID_THINKING_EFFORTS, help="Filter by thinking effort")
    p_list.add_argument("--tag", default=None, help="Filter by tag")
    p_list.add_argument("--limit", type=int, default=20, help="Max turns to show (default: 20)")
    p_list.add_argument("--store", default=None, help="Optional explicit conversations JSONL path")
    p_list.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_query = convo_sub.add_parser("query", help="Weighted relevance search (returns only top-K compact matches)")
    p_query.add_argument("query", help="Search keywords or question")
    p_query.add_argument("--project", default=None, help="Project to boost in relevance scoring (defaults to current project)")
    p_query.add_argument("--all-projects", action="store_true", help="Do not boost current project")
    p_query.add_argument("--limit", type=int, default=3, help="Max results to return (1..10, default: 3)")
    p_query.add_argument("--store", default=None, help="Optional explicit conversations JSONL path")
    p_query.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_exp = convo_sub.add_parser("export", help="Export conversation journal as CONVERSATION_LOG.md or CSV")
    p_exp.add_argument("--md", nargs="?", const="-", default=None, dest="md_path", help="Export Markdown to stdout or <path>")
    p_exp.add_argument("--csv", nargs="?", const="-", default=None, dest="csv_path", help="Export CSV to stdout or <path>")
    p_exp.add_argument("--project", default=None, help="Filter by project name")
    p_exp.add_argument("--all-projects", action="store_true", help="Export across all projects globally")
    p_exp.add_argument("--store", default=None, help="Optional explicit conversations JSONL path")
    p_exp.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_prom = convo_sub.add_parser("promote", help="Promote a conversation turn into a Layer B Generalized Gist")
    p_prom.add_argument("turn_id", help="Conversation turn ID (e.g. CONV-0001)")
    p_prom.add_argument("--kind", default="mental_model", help="Gist kind (default: mental_model)")
    p_prom.add_argument("--store", default=None, help="Optional explicit conversations JSONL path")
    p_prom.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_rep = convo_sub.add_parser(
        "repair",
        help="Quarantine corrupt conversation journal lines non-destructively into conversations.quarantine.jsonl",
    )
    p_rep.add_argument("--dry-run", action="store_true", help="Report corrupt line numbers without modifying disk")
    p_rep.add_argument("--store", default=None, help="Optional explicit conversations JSONL path")
    p_rep.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")


def _handle_convo_cli(args: argparse.Namespace, ledger_path: Path) -> int:
    project_dir = ledger_path.parent
    default_project = project_dir.name
    store_path = Path(args.store).resolve() if getattr(args, "store", None) else None

    def _fail(msg: str) -> int:
        if getattr(args, "as_json", False):
            print(json.dumps({"error": msg}, indent=2, ensure_ascii=False))
        else:
            print(f"Conversation journal error: {msg}", file=sys.stderr)
        return 1

    try:
        if args.convo_action == "add":
            proj = args.project or default_project
            sync_target = (project_dir / CONVO_MD_FILENAME) if args.sync_md else None
            entry = add_conversation_turn(
                prompt=args.prompt,
                insight=args.insight,
                pareto_80_20=args.pareto,
                important_facts=args.facts,
                project=proj,
                model=args.model,
                thinking_effort=args.thinking_effort,
                prompt_what=args.prompt_what,
                why=args.why,
                how=args.how,
                why_this=args.why_this,
                why_now=args.why_now,
                where=args.where,
                who=args.who,
                tags=args.tags,
                linked_sim_ids=args.sim_ids,
                linked_files=args.files,
                session_id=args.session_id,
                store_path=store_path,
                sync_md_path=sync_target,
            )
            if args.as_json:
                print(json.dumps(entry, indent=2, ensure_ascii=False))
            else:
                print(
                    f"Logged {entry['turn_id']} [{entry['project']} · effort={entry['thinking_effort']}]: "
                    f"{entry['insight']}"
                )
            return 0

        if args.convo_action == "list":
            proj = None if args.all_projects else (args.project or default_project)
            items = load_conversations(
                project=proj,
                thinking_effort=args.effort,
                tag=args.tag,
                store_path=store_path,
            )
            if args.limit > 0:
                items = items[-args.limit:]
            if args.as_json:
                print(json.dumps(items, indent=2, ensure_ascii=False))
            elif not items:
                print("No conversation turns recorded.")
            else:
                for it in items:
                    what = f" | what={it['prompt_what']}" if it.get("prompt_what") else ""
                    print(
                        f"[{it['turn_id']} · {it['project']} · effort={it.get('thinking_effort', 'unknown')}]"
                        f"{what}\n  insight={it['insight']}\n  80/20={it['pareto_80_20']}"
                    )
            return 0

        if args.convo_action == "query":
            proj = None if args.all_projects else (args.project or default_project)
            hits = query_conversations(
                args.query,
                project=proj,
                limit=args.limit,
                store_path=store_path,
            )
            if args.as_json:
                print(json.dumps(hits, indent=2, ensure_ascii=False))
            elif not hits:
                print("No relevant conversation turns found.")
            else:
                for h in hits:
                    print(
                        f"[{h['turn_id']} · {h['project']} · rel={h['relevance']:.2f} · effort={h['thinking_effort']}]\n"
                        f"  insight={h['insight']}\n  80/20={h['pareto_80_20']}"
                    )
            return 0

        if args.convo_action == "export":
            proj = None if args.all_projects else (args.project or default_project)
            items = load_conversations(project=proj, store_path=store_path)
            if not args.md_path and not args.csv_path:
                args.md_path = "-"
            written: dict[str, Any] = {"count": len(items), "project": proj or "global"}
            if args.md_path:
                md_text = export_conversations_markdown(items, project=proj)
                if args.md_path == "-":
                    if not args.as_json:
                        print(md_text, end="")
                    written["markdown"] = md_text
                else:
                    dest = Path(args.md_path).resolve()
                    atomic_write_text(dest, md_text)
                    written["md_path"] = str(dest)
            if args.csv_path:
                csv_text = export_conversations_csv(items)
                if args.csv_path == "-":
                    if not args.as_json:
                        print(csv_text, end="")
                    written["csv"] = csv_text
                else:
                    dest = Path(args.csv_path).resolve()
                    atomic_write_text(dest, csv_text)
                    written["csv_path"] = str(dest)
            if args.as_json:
                print(json.dumps(written, indent=2, ensure_ascii=False))
            elif args.md_path != "-" and args.csv_path != "-":
                print(f"Exported {len(items)} conversation turn(s).")
            return 0

        if args.convo_action == "promote":
            res = promote_turn_to_gist(args.turn_id, kind=args.kind, store_path=store_path)
            if args.as_json:
                print(json.dumps(res, indent=2, ensure_ascii=False))
            else:
                print(f"Promoted {res['turn_id']} -> {res['gist_id']}")
            return 0

        if args.convo_action == "repair":
            res = repair_conversations(store_path=store_path, dry_run=bool(args.dry_run))
            if args.as_json:
                print(json.dumps(res, indent=2, ensure_ascii=False))
            elif res["corrupt_count"] == 0:
                print(f"Conversation journal clean ({res['valid_count']} valid turn(s), 0 corrupt).")
            elif res["dry_run"]:
                nums = ", ".join(str(n) for n in res["corrupt_line_numbers"])
                print(
                    f"[dry-run] Found {res['corrupt_count']} corrupt line(s) at line(s) {nums}; "
                    f"would quarantine {res['would_quarantine_count']} (skip {res['skipped_duplicates']} duplicate(s))."
                )
            else:
                nums = ", ".join(str(n) for n in res["corrupt_line_numbers"])
                print(
                    f"Repaired conversation journal: quarantined {res['quarantined_count']} line(s) "
                    f"(skipped {res['skipped_duplicates']} duplicate(s)) from line(s) {nums} -> {res['quarantine_path']}; "
                    f"preserved {res['valid_count']} valid turn(s)."
                )
            return 0

    except ConvoJournalError as exc:
        return _fail(str(exc))

    return _fail(f"Unknown convo action: {args.convo_action}")
