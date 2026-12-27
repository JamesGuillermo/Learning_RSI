"""CLI entrypoint for `crsi-sim` (extracted from crsi_kit.sim_store)."""

from __future__ import annotations

import json
from pathlib import Path
import sys


def main(argv: list[str] | None = None) -> int:
    from crsi_kit.sim_cli_parser import _build_cli
    from crsi_kit.sim_memory_cli import _handle_gist_cli, _handle_rule_cli
    from crsi_kit.sim_store import (
        _markdown_path_for,
        check_duplicate_rejection,
        check_unlogged_changes,
        compute_dogfooding_coverage,
        find_prior_attempts,
        init_ledger,
        load_ledger,
        merge_ledgers,
        migrate_ledger,
        promote_lesson,
        save_ledger,
    )

    args = _build_cli().parse_args(argv)
    if args.command == "init":
        path = init_ledger(args.dir, project_name=args.name, force=args.force, stacks=args.stacks)
        print(f"Initialized SIM ledger at {path}")
        return 0
    if args.command == "list":
        entries = find_prior_attempts(
            args.ledger,
            problem_id=args.problem_id,
            verdict=args.verdict,
            stack=args.stack,
        )
        print(json.dumps(entries, indent=2, ensure_ascii=False))
        return 0
    if args.command == "check":
        dupes = check_duplicate_rejection(args.ledger, args.problem_id, args.rationale, args.target)
        print(json.dumps({"duplicate_rejections": dupes}, indent=2, ensure_ascii=False))
        return 1 if dupes else 0
    if args.command == "search":
        from crsi_kit.memory_index import search_memories

        ledger_path = Path(args.ledger).resolve()
        results = search_memories(
            ledger_path.parent,
            query=args.query,
            verdict=args.verdict,
            stack=args.stack,
            include_global=args.include_global,
            limit=args.limit,
            ledger_name=ledger_path.name,
        )
        if args.as_json:
            print(json.dumps(results, indent=2, ensure_ascii=False))
        elif not results:
            print("No matching SIM memories found.")
        else:
            for item in results:
                src = "global" if item["source"] == "global" else item["id"]
                sigs = f" | sigs={','.join(item['failure_signatures'][:3])}" if item.get("failure_signatures") else ""
                print(
                    f"[{item['verdict']}] {src} ({item['problem_id']}) rel={item['relevance']:.2f}{sigs}\n"
                    f"  target={item['target']} | rationale={item['rationale']}\n"
                    f"  observed={item['observed_outcome']}"
                )
        return 0
    if args.command == "advise":
        from crsi_kit.risk_advisor import assess_edit_risk

        ledger_path = Path(args.ledger).resolve()
        report = assess_edit_risk(
            ledger_path.parent,
            targets=args.target,
            rationale=args.rationale,
            problem_id=args.problem_id,
            include_global=not args.local_only,
            ledger_name=ledger_path.name,
            use_ml=bool(args.use_ml and not args.no_ml),
        )
        if args.as_json:
            print(json.dumps(report, indent=2, ensure_ascii=False))
        else:
            print(f"RISK: {report['risk_level'].upper()} ({report['risk_score']:.2f}) | targets={', '.join(report['targets'])}")
            for reason in report["reasons"]:
                print(f"  - Reason: {reason}")
            for rule in report.get("matched_rules") or []:
                action_bits: list[str] = []
                if rule.get("action_do"):
                    action_bits.append(f"Do: {rule['action_do']}")
                if rule.get("action_avoid"):
                    action_bits.append(f"Avoid: {rule['action_avoid']}")
                action_str = " | ".join(action_bits)
                sal = rule.get("salience")
                sal_part = f" · salience={float(sal):.2f}" if isinstance(sal, (int, float)) else ""
                print(f"  ! Active Rule [{rule['rule_id']} · {rule['source']}{sal_part}]: when {rule['when']} -> {action_str}")
                for exc in rule.get("matched_exceptions") or []:
                    print(f"    ! Exception may apply (do not over-apply): {exc}")
            for rec in report["recommendations"]:
                print(f"  * Advice: {rec}")
        return 0
    if args.command == "render":
        data = load_ledger(args.ledger)
        save_ledger(args.ledger, data, sync_markdown=True)
        print(f"Rendered {_markdown_path_for(Path(args.ledger))}")
        return 0
    if args.command == "migrate":
        summary = migrate_ledger(args.ledger)
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return 0
    if args.command == "upgrade":
        from crsi_kit.upgrader import upgrade_project

        ledger_path = Path(args.ledger).resolve()
        try:
            receipt = upgrade_project(
                ledger_path.parent,
                ledger_name=ledger_path.name,
                refresh_templates=args.refresh_templates,
                dry_run=args.dry_run,
            )
        except RuntimeError as exc:
            if args.as_json:
                print(json.dumps({"upgraded": False, "error": str(exc)}, indent=2, ensure_ascii=False))
            else:
                print(f"Upgrade blocked: {exc}", file=sys.stderr)
            return 1
        if args.as_json:
            print(json.dumps(receipt, indent=2, ensure_ascii=False))
        else:
            mode = "DRY-RUN" if receipt["dry_run"] else "COMPLETE"
            print(f"CRSI Safe Upgrade [{mode}] (crsi-kit v{receipt['crsi_version']})")
            print(
                f"  Ledger: {receipt['from_schema']} -> {receipt['to_schema']} | "
                f"entries: {receipt['entries_before']} -> {receipt['entries_after']}"
                + (" (legacy merged)" if receipt.get("legacy_merged") else "")
            )
            print(
                f"  Preserved: Learned Rules={receipt['learned_rules_preserved']} | "
                f"custom eval={receipt['custom_eval_preserved']} | "
                f"rules={receipt.get('rules_after', 0)} | "
                f"global lessons={receipt['home_memory']['lessons_count']} | "
                f"global rules={receipt['home_memory'].get('global_rules_count', 0)} | "
                f"gists={receipt['home_memory'].get('gists_count', 0)} | "
                f"profiles={receipt['home_memory']['profiles_exists']}"
            )
            if receipt.get("backup_dir"):
                print(f"  Backup: {receipt['backup_dir']}")
            tpl = receipt.get("templates_refreshed") or {}
            if tpl:
                tpl_summary = ", ".join(f"{k}={v}" for k, v in sorted(tpl.items()))
                print(f"  Templates: {tpl_summary}")
            elif not args.refresh_templates:
                print("  Templates: skipped (pass --refresh-templates to update AGENTS.md, IDE rules & START_PROMPT.md)")
            for act in receipt.get("planned_actions") or receipt.get("actions") or []:
                print(f"  - {act}")
        return 0
    if args.command == "log-check":
        ledger_path = Path(args.ledger).resolve()
        if args.coverage:
            cov = compute_dogfooding_coverage(ledger_path.parent, ledger_name=ledger_path.name)
            print(json.dumps(cov, indent=2, ensure_ascii=False))
            return 0
        report = check_unlogged_changes(
            ledger_path.parent,
            strict=args.strict,
            staged_only=args.staged,
            ledger_name=ledger_path.name,
        )
        if args.as_json:
            print(json.dumps(report, indent=2, ensure_ascii=False))
        else:
            print(report["message"])
        return 1 if report["status"] == "blocked" else 0
    if args.command == "merge":
        summary = merge_ledgers(args.ledger, args.other_ledger)
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return 0
    if args.command == "promote":
        summary = promote_lesson(args.ledger, args.sim_id, target_file=args.target, dry_run=args.dry_run)
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return 0
    if args.command == "calibrate":
        from crsi_kit.risk_advisor import calibrate_risk_advisor

        ledger_path = Path(args.ledger).resolve()
        rep = calibrate_risk_advisor(ledger_path.parent, ledger_name=ledger_path.name)
        if args.as_json:
            print(json.dumps(rep, indent=2, ensure_ascii=False))
        else:
            print(f"Calibration ({rep['labeled_entries']} labeled entries, Brier={rep['brier_score']}):")
            for lvl in ("low", "medium", "high"):
                b = rep["buckets"][lvl]
                rate = f"{b['observed_reject_rate']:.0%}" if b["observed_reject_rate"] is not None else "n/a"
                print(f"  - {lvl:<6}: n={b['total']} (Accepted={b['accepted']}, Rejected={b['rejected']}, reject_rate={rate})")
            ml_h = rep.get("ml_holdout") or {}
            if ml_h.get("available"):
                prec = f"{ml_h['precision']:.2f}" if ml_h.get("precision") is not None else "n/a"
                rec = f"{ml_h['recall']:.2f}" if ml_h.get("recall") is not None else "n/a"
                print(
                    f"  - ml_holdout ({ml_h.get('engine')}, n={ml_h.get('holdout_size')}): "
                    f"Brier={ml_h.get('brier_score')} (rule={ml_h.get('rule_baseline_brier')}), "
                    f"precision={prec}, recall={rec}"
                )
            for s in rep["suggestions"]:
                print(f"  * {s}")
        return 0
    if args.command == "metrics":
        from crsi_kit.metrics import compute_ledger_metrics, export_metrics_csv

        ledger_path = Path(args.ledger).resolve()
        rep = compute_ledger_metrics(
            ledger_path.parent,
            ledger_name=ledger_path.name,
            status_budget=args.context_budget,
        )
        if args.csv_path is not None:
            csv_text = export_metrics_csv(rep["rows"], output_path=None if args.csv_path == "-" else args.csv_path)
            if args.csv_path == "-":
                print(csv_text, end="")
            elif args.as_json:
                print(json.dumps({"exported_csv": str(Path(args.csv_path).resolve()), "rows": len(rep["rows"])}, indent=2))
            else:
                print(f"Exported {len(rep['rows'])} row(s) to {Path(args.csv_path).resolve()}")
            return 0
        if args.as_json:
            print(json.dumps(rep, indent=2, ensure_ascii=False))
        else:
            s = rep["summary"]
            c_rate = f"{s['code_acceptance_rate']:.0%}" if s["code_acceptance_rate"] is not None else "n/a"
            d_rate = f"{s['docs_acceptance_rate']:.0%}" if s["docs_acceptance_rate"] is not None else "n/a"
            print(
                f"CRSI Metrics ({s['total_entries']} entries: {s['accepted']} Accepted, "
                f"{s['rejected']} Rejected, {s['baseline']} Baseline)"
            )
            print(f"  - Code Acceptance: {c_rate} ({s['code_accepted']}/{s['code_runs']})")
            print(f"  - Docs Acceptance: {d_rate} ({s['docs_accepted']}/{s['docs_runs']})")
            print(f"  - Post-Hoc Fixes:  {s['post_hoc_fix_count']} | Repeat Rejections: {s['repeat_rejection_count']}")
            print(
                f"  - Token Savings:   {s['tokens_saved_pct']:.1f}% "
                f"(ledger ~{s['ledger_tokens_est']} vs brief ~{s['status_brief_tokens_est']} tokens)"
            )
        return 0
    if args.command == "scorecard":
        from crsi_kit.scorecard_export import (
            build_auditable_scorecard,
            export_scorecard_csv,
            export_scorecard_json,
            export_scorecard_markdown,
            write_scorecard_bundle,
        )

        ledger_path = Path(args.ledger).resolve()
        try:
            scorecard = build_auditable_scorecard(
                observer_logs=args.observer_logs or None,
                project_dir=ledger_path.parent,
                ledger_name=ledger_path.name,
                include_ledger=not args.no_ledger,
                source_artifacts=args.artifacts or None,
                title=args.title,
                generated_at=args.generated_at,
                evidence_tier_override=args.evidence_tier,
            )
        except (ValueError, OSError) as exc:
            print(f"Scorecard export failed: {exc}", file=sys.stderr)
            return 1

        exported_any = False
        if args.out_dir:
            written = write_scorecard_bundle(scorecard, args.out_dir)
            print(json.dumps({"exported": written, "evidence_tier": scorecard["evidence_tier"]}, indent=2, sort_keys=True))
            exported_any = True
        if args.json_path is not None:
            txt = export_scorecard_json(scorecard, output_path=None if args.json_path == "-" else args.json_path)
            if args.json_path == "-":
                print(txt, end="")
            else:
                print(f"Exported scorecard JSON to {Path(args.json_path).resolve()}")
            exported_any = True
        if args.csv_path is not None:
            txt = export_scorecard_csv(scorecard, output_path=None if args.csv_path == "-" else args.csv_path)
            if args.csv_path == "-":
                print(txt, end="")
            else:
                print(f"Exported scorecard CSV to {Path(args.csv_path).resolve()}")
            exported_any = True
        if args.md_path is not None:
            txt = export_scorecard_markdown(scorecard, output_path=None if args.md_path == "-" else args.md_path)
            if args.md_path == "-":
                print(txt, end="")
            else:
                print(f"Exported scorecard Markdown to {Path(args.md_path).resolve()}")
            exported_any = True
        if not exported_any:
            print(export_scorecard_markdown(scorecard), end="")
        return 0
    if args.command == "plan":
        from crsi_kit.plan_store import clear_active_plan, load_active_plan, set_active_plan

        project_dir = Path(args.ledger).resolve().parent
        if args.plan_action == "set":
            try:
                res = set_active_plan(
                    project_dir,
                    plan_path=args.plan_file,
                    current_phase=args.phase,
                    phase_title=args.title,
                    status=args.status,
                    notes=args.notes,
                    local=args.local,
                )
            except ValueError as exc:
                if args.as_json:
                    print(json.dumps({"error": str(exc)}, indent=2, ensure_ascii=False))
                else:
                    print(f"Invalid plan pointer: {exc}", file=sys.stderr)
                return 1
            if args.as_json:
                print(json.dumps(res, indent=2, ensure_ascii=False))
            else:
                print(
                    f"Active plan set ({res['scope']}): {res['plan_path']} · Phase {res['current_phase']} [{res['status']}]"
                )
            return 0
        if args.plan_action == "show":
            plan = load_active_plan(project_dir)
            if args.as_json:
                print(json.dumps(plan or {"active": False}, indent=2, ensure_ascii=False))
            elif not plan:
                print("No active plan pointer set.")
            elif plan.get("corrupt"):
                print(f"CORRUPT plan pointer ({plan.get('pointer_file')}): {plan.get('error')}")
            else:
                title = f" — {plan['phase_title']}" if plan.get("phase_title") else ""
                print(
                    f"Active plan ({plan['scope']}): {plan['plan_path']} · "
                    f"Phase {plan['current_phase']} [{plan['status']}]{title}"
                )
            return 0
        if args.plan_action == "clear":
            res = clear_active_plan(project_dir, local=args.local, both=args.both)
            if args.as_json:
                print(json.dumps(res, indent=2, ensure_ascii=False))
            else:
                print(f"Cleared plan pointer(s): {', '.join(res['cleared']) or 'none'}")
            return 0
    if args.command == "rule":
        return _handle_rule_cli(args, Path(args.ledger).resolve())
    if args.command == "gist":
        return _handle_gist_cli(args)
    if args.command == "convo":
        from crsi_kit.convo_cli import _handle_convo_cli

        return _handle_convo_cli(args, Path(args.ledger).resolve())
    if args.command in ("taste", "skill", "handoff"):
        from crsi_kit.skill_cli import _handle_handoff_cli, _handle_skill_cli, _handle_taste_cli

        ledger = Path(args.ledger).resolve()
        if args.command == "taste":
            return _handle_taste_cli(args, ledger)
        if args.command == "skill":
            return _handle_skill_cli(args, ledger)
        return _handle_handoff_cli(args, ledger)
    if args.command == "aegl-run":
        from crsi_kit.aegl_runner import handle_aegl_run_cli

        return handle_aegl_run_cli(args, Path(args.ledger).resolve().parent)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
