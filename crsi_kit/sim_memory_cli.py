"""CLI handlers for `crsi-sim rule` and `crsi-sim gist` (extracted from crsi_kit.sim_store)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


def _handle_rule_cli(args: argparse.Namespace, ledger_path: Path) -> int:
    from crsi_kit.rule_store import (
        RuleJournalError,
        approve_rule,
        archive_rule,
        contest_rule,
        get_rule,
        load_global_rules,
        load_rules,
        propose_rule,
        supersede_rule,
        validate_rule_journal,
    )

    project_dir = ledger_path.parent
    ledger_name = ledger_path.name

    def _fail(msg: str) -> int:
        if args.as_json:
            print(json.dumps({"error": msg}, indent=2, ensure_ascii=False))
        else:
            print(f"Rule error: {msg}", file=sys.stderr)
        return 1

    try:
        if args.rule_action == "propose":
            res = propose_rule(
                project_dir,
                when=args.when,
                action_do=args.action_do,
                action_avoid=args.action_avoid,
                because=args.because,
                source_refs=args.source_refs,
                exceptions=args.exceptions,
                stack_tags=args.stack_tags,
                concept_tags=args.concept_tags,
                path_patterns=args.path_patterns,
                proposed_by=args.proposed_by,
                supersedes=args.supersedes,
                review_note=args.review_note,
                ledger_name=ledger_name,
            )
            if args.as_json:
                print(json.dumps(res, indent=2, ensure_ascii=False))
            else:
                tag = "Duplicate proposal (reused existing)" if res.get("duplicate") else "Proposed"
                print(f"{tag} {res['rule_id']} [{res['status']}]: when {res['when']}")
            return 0

        if args.rule_action == "list":
            if args.include_global:
                items = load_global_rules()
            else:
                items = load_rules(project_dir, status=args.status, ledger_name=ledger_name)
            if args.as_json:
                print(json.dumps(items, indent=2, ensure_ascii=False))
            elif not items:
                print("No Conditional Rules found.")
            else:
                for item in items:
                    ev = item.get("evidence") or {}
                    concepts = ", ".join((item.get("scope") or {}).get("concept_tags") or [])
                    c_part = f" | concepts={concepts}" if concepts else ""
                    print(
                        f"[{item.get('status')}] {item.get('rule_id')} "
                        f"(refs={len(item.get('source_refs') or [])}, tasks={ev.get('distinct_tasks', 0)}){c_part}\n"
                        f"  when: {item.get('when')}"
                    )
            return 0

        if args.rule_action == "show":
            rule = get_rule(project_dir, args.rule_id, include_history=args.history, ledger_name=ledger_name)
            if args.as_json:
                print(json.dumps(rule, indent=2, ensure_ascii=False))
            else:
                print(f"{rule['rule_id']} [{rule['status']}]")
                print(f"  when:       {rule['when']}")
                if rule.get("action_do"):
                    print(f"  do:         {rule['action_do']}")
                if rule.get("action_avoid"):
                    print(f"  avoid:      {rule['action_avoid']}")
                print(f"  because:    {rule['because']}")
                if rule.get("exceptions"):
                    print(f"  exceptions: {'; '.join(rule['exceptions'])}")
                print(f"  refs:       {', '.join(rule['source_refs'])}")
                ev = rule.get("evidence") or {}
                print(
                    f"  evidence:   tasks={ev.get('distinct_tasks', 0)}, "
                    f"blocking={ev.get('blocking_severity', 0)}, "
                    f"max_neg_delta={ev.get('max_negative_delta', 0.0)}"
                )
                if args.history and rule.get("history"):
                    print(f"  history:    {len(rule['history'])} event(s)")
                    for ev_item in rule["history"]:
                        print(f"    - {ev_item.get('event_id')} {ev_item.get('event_type')} ({ev_item.get('created_at')})")
            return 0

        if args.rule_action == "approve":
            rule = approve_rule(
                project_dir,
                args.rule_id,
                review_note=args.review_note,
                promote_global=args.promote_global,
                ledger_name=ledger_name,
            )
            if args.as_json:
                print(json.dumps(rule, indent=2, ensure_ascii=False))
            else:
                extra = " (+ promoted globally)" if rule.get("promoted_global") else ""
                print(f"Approved {rule['rule_id']} -> [{rule['status']}]{extra}")
            return 0

        if args.rule_action == "contest":
            rule = contest_rule(
                project_dir,
                args.rule_id,
                source_refs=args.source_refs,
                review_note=args.review_note,
                ledger_name=ledger_name,
            )
            if args.as_json:
                print(json.dumps(rule, indent=2, ensure_ascii=False))
            else:
                print(f"Contested {rule['rule_id']} -> [{rule['status']}]")
            return 0

        if args.rule_action == "supersede":
            rule = supersede_rule(
                project_dir,
                args.rule_id,
                by_rule_id=args.by_rule_id,
                review_note=args.review_note,
                ledger_name=ledger_name,
            )
            if args.as_json:
                print(json.dumps(rule, indent=2, ensure_ascii=False))
            else:
                print(f"Superseded {rule['rule_id']} -> [{rule['status']}] by {rule['superseded_by']}")
            return 0

        if args.rule_action == "archive":
            rule = archive_rule(
                project_dir,
                args.rule_id,
                review_note=args.review_note,
                ledger_name=ledger_name,
            )
            if args.as_json:
                print(json.dumps(rule, indent=2, ensure_ascii=False))
            else:
                print(f"Archived {rule['rule_id']} -> [{rule['status']}]")
            return 0

        if args.rule_action == "validate":
            report = validate_rule_journal(project_dir, ledger_name=ledger_name)
            if args.as_json:
                print(json.dumps(report, indent=2, ensure_ascii=False))
            elif report["valid"]:
                warn_list = report.get("warnings") or []
                suffix = f", {len(warn_list)} warning(s)" if warn_list else ""
                print(
                    f"Rule journal VALID ({report['rule_count']} rule(s), {report['event_count']} event(s){suffix})"
                )
                for w in warn_list:
                    print(f"  WARN line {w['line']} [{w['code']}]: {w['message']}")
            else:
                print(f"Rule journal INVALID ({len(report['errors'])} error(s)):", file=sys.stderr)
                for err in report["errors"]:
                    print(f"  line {err['line']} [{err['code']}]: {err['message']}", file=sys.stderr)
            return 0 if report["valid"] else 1
    except (RuleJournalError, KeyError, FileNotFoundError, ValueError) as exc:
        return _fail(str(exc))

    return 1


def _handle_gist_cli(args: argparse.Namespace) -> int:
    from crsi_kit.gist_store import (
        GistJournalError,
        _UNSET,
        add_gist,
        archive_gist,
        get_gist,
        load_gists,
        recall_gists,
        reinforce_gist,
        revise_gist,
        validate_gist_journal,
    )

    store_path = getattr(args, "store", None)

    def _fail(msg: str) -> int:
        if args.as_json:
            print(json.dumps({"error": msg}, indent=2, ensure_ascii=False))
        else:
            print(f"Gist error: {msg}", file=sys.stderr)
        return 1

    try:
        if args.gist_action == "add":
            res = add_gist(
                kind=args.kind,
                summary=args.summary,
                concept_tags=args.concepts,
                open_question=args.open_question,
                epistemic_status=args.epistemic,
                source_mode=args.source_mode,
                reference_url=args.reference_url,
                note=args.note,
                store_path=store_path,
            )
            if args.as_json:
                print(json.dumps(res, indent=2, ensure_ascii=False))
            else:
                tag = "Duplicate active gist (reused)" if res.get("duplicate") else "Added"
                print(f"{tag} {res['gist_id']} [{res['kind']} · {res['epistemic_status']}]: {res['summary']}")
                if res.get("suggestion"):
                    print(f"  Note: {res['suggestion']}")
            return 0

        if args.gist_action == "recall":
            items = recall_gists(
                args.query,
                kind=args.kind,
                epistemic_status=args.epistemic,
                limit=args.limit,
                include_revised=args.include_revised,
                store_path=store_path,
            )
            if args.as_json:
                print(json.dumps(items, indent=2, ensure_ascii=False))
            elif not items:
                print("No matching Generalized Gists found.")
            else:
                for item in items:
                    concepts = ", ".join(item.get("concept_tags") or [])
                    c_part = f" | concepts={concepts}" if concepts else ""
                    print(
                        f"[{item['kind']} · {item['epistemic_status']}] {item['gist_id']} "
                        f"(rel={item.get('relevance', 0.0):.2f}, x{item.get('recurrence_count', 1)}){c_part}\n"
                        f"  {item['summary']}"
                    )
                    if item.get("open_question"):
                        print(f"  open_question: {item['open_question']}")
            return 0

        if args.gist_action == "revise":
            res = revise_gist(
                args.gist_id,
                summary=args.summary,
                concept_tags=args.concepts,
                kind=args.kind,
                open_question=_UNSET if args.open_question is None else args.open_question,
                epistemic_status=args.epistemic,
                source_mode=args.source_mode,
                reference_url=_UNSET if args.reference_url is None else args.reference_url,
                note=args.note,
                store_path=store_path,
            )
            if args.as_json:
                print(json.dumps(res, indent=2, ensure_ascii=False))
            else:
                print(f"Revised {res['revises']} -> {res['gist_id']} [{res['status']}]: {res['summary']}")
            return 0

        if args.gist_action == "reinforce":
            res = reinforce_gist(
                args.gist_id,
                note=args.note,
                upgrade_epistemic=args.upgrade_epistemic,
                store_path=store_path,
            )
            if args.as_json:
                print(json.dumps(res, indent=2, ensure_ascii=False))
            else:
                print(
                    f"Reinforced {res['gist_id']} (recurrence={res['recurrence_count']}, "
                    f"epistemic={res['epistemic_status']})"
                )
            return 0

        if args.gist_action == "list":
            items = load_gists(
                kind=args.kind,
                status=args.status,
                epistemic_status=args.epistemic,
                store_path=store_path,
            )
            if args.as_json:
                print(json.dumps(items, indent=2, ensure_ascii=False))
            elif not items:
                print("No Generalized Gists found.")
            else:
                for item in items:
                    print(
                        f"[{item['status']} · {item['kind']} · {item['epistemic_status']}] "
                        f"{item['gist_id']} (x{item.get('recurrence_count', 1)}): {item['summary']}"
                    )
            return 0

        if args.gist_action == "show":
            gist = get_gist(args.gist_id, include_history=args.history, store_path=store_path)
            if args.as_json:
                print(json.dumps(gist, indent=2, ensure_ascii=False))
            else:
                print(f"{gist['gist_id']} [{gist['status']} · {gist['kind']} · {gist['epistemic_status']}]")
                print(f"  summary:    {gist['summary']}")
                if gist.get("concept_tags"):
                    print(f"  concepts:   {', '.join(gist['concept_tags'])}")
                if gist.get("open_question"):
                    print(f"  question:   {gist['open_question']}")
                if gist.get("revises"):
                    print(f"  revises:    {gist['revises']}")
                if gist.get("revised_by"):
                    print(f"  revised_by: {gist['revised_by']}")
                print(f"  recurrence: {gist['recurrence_count']} (last={gist['last_recalled_at']})")
                if args.history and gist.get("history"):
                    print(f"  history:    {len(gist['history'])} event(s)")
                    for ev in gist["history"]:
                        print(f"    - {ev.get('event_id')} {ev.get('event_type')} ({ev.get('created_at')})")
            return 0

        if args.gist_action == "archive":
            res = archive_gist(args.gist_id, note=args.note, store_path=store_path)
            if args.as_json:
                print(json.dumps(res, indent=2, ensure_ascii=False))
            else:
                print(f"Archived {res['gist_id']} -> [{res['status']}]")
            return 0

        if args.gist_action == "validate":
            report = validate_gist_journal(store_path=store_path)
            if args.as_json:
                print(json.dumps(report, indent=2, ensure_ascii=False))
            elif report["valid"]:
                print(
                    f"Gist journal VALID ({report['gist_count']} gist(s), {report['event_count']} event(s))"
                )
            else:
                print(f"Gist journal INVALID ({len(report['errors'])} error(s)):", file=sys.stderr)
                for err in report["errors"]:
                    print(f"  line {err['line']} [{err['code']}]: {err['message']}", file=sys.stderr)
            return 0 if report["valid"] else 1

        if args.gist_action == "export":
            from crsi_kit.metrics import export_gists_csv, export_gists_markdown

            items = load_gists(
                kind=args.kind,
                status=args.status,
                epistemic_status=args.epistemic,
                store_path=store_path,
            )
            if args.csv_path is None and args.md_path is None and args.as_json:
                print(json.dumps({"count": len(items), "gists": items}, indent=2, ensure_ascii=False))
                return 0
            exported: dict[str, object] = {"count": len(items)}
            md_target = args.md_path if (args.md_path is not None or args.csv_path is None) else None
            if md_target is not None:
                md_text = export_gists_markdown(items, output_path=None if md_target == "-" else md_target)
                if md_target == "-":
                    print(md_text, end="")
                else:
                    exported["markdown"] = str(Path(md_target).resolve())
            if args.csv_path is not None:
                csv_text = export_gists_csv(items, output_path=None if args.csv_path == "-" else args.csv_path)
                if args.csv_path == "-":
                    print(csv_text, end="")
                else:
                    exported["csv"] = str(Path(args.csv_path).resolve())
            if "markdown" in exported or "csv" in exported:
                if args.as_json:
                    print(json.dumps(exported, indent=2, ensure_ascii=False))
                else:
                    parts = [f"{k}={v}" for k, v in exported.items() if k in ("markdown", "csv")]
                    print(f"Exported {len(items)} gist(s): {', '.join(parts)}")
            return 0
    except (GistJournalError, KeyError, FileNotFoundError, ValueError) as exc:
        return _fail(str(exc))

    return 1
