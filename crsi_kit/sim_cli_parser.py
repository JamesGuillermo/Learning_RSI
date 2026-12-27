"""CLI argument parser for `crsi-sim` (extracted from crsi_kit.sim_store)."""

from __future__ import annotations

import argparse


def _build_cli() -> argparse.ArgumentParser:
    from crsi_kit.sim_store import VALID_VERDICTS

    parser = argparse.ArgumentParser(description="Manage CRSI Self-Improvement Memory (SIM) ledger.")
    parser.add_argument("--ledger", default="sim_ledger.json", help="Path to sim_ledger.json")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Initialize sim_ledger.json and SIM_LEDGER.md")
    p_init.add_argument("--dir", default=".", help="Project directory")
    p_init.add_argument("--name", default=None, help="Project display name")
    p_init.add_argument("--stacks", nargs="*", default=None, help="Stack tags")
    p_init.add_argument("--force", action="store_true", help="Overwrite existing sim_ledger.json")

    p_list = sub.add_parser("list", help="List entries in the ledger")
    p_list.add_argument("--problem-id", default=None, help="Filter by problem_id")
    p_list.add_argument("--verdict", default=None, choices=VALID_VERDICTS, help="Filter by verdict")
    p_list.add_argument("--stack", default=None, help="Filter by stack tag (e.g., typescript, supabase)")

    p_check = sub.add_parser("check", help="Check if a proposed rationale duplicates a Rejected attempt")
    p_check.add_argument("--problem-id", required=True)
    p_check.add_argument("--rationale", required=True)
    p_check.add_argument("--target", default="")

    p_search = sub.add_parser("search", help="Search SIM memory (and optional cross-project lessons) using BM25")
    p_search.add_argument("query", nargs="?", default="", help="Search terms, error signature, file path, or problem_id")
    p_search.add_argument("--verdict", default=None, choices=VALID_VERDICTS, help="Filter by verdict")
    p_search.add_argument("--stack", default=None, help="Filter by stack tag")
    p_search.add_argument("--include-global", action="store_true", help="Also search ~/.crsi/lessons.jsonl")
    p_search.add_argument("--limit", type=int, default=5, help="Max results to return (default: 5)")
    p_search.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_advise = sub.add_parser("advise", help="Score pre-edit risk and recommend CRSI safeguards before modifying files")
    p_advise.add_argument("--target", nargs="+", required=True, help="Target file(s) you plan to edit")
    p_advise.add_argument("--rationale", required=True, help="Planned change rationale")
    p_advise.add_argument("--problem-id", default=None, help="Optional problem_id")
    p_advise.add_argument("--local-only", action="store_true", help="Skip cross-project ~/.crsi/lessons.jsonl")
    p_advise.add_argument("--use-ml", action="store_true", help="Opt in to experimental statistical/ML risk blending")
    p_advise.add_argument("--no-ml", action="store_true", help="Disable optional statistical/ML risk blending (default)")
    p_advise.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    sub.add_parser("render", help="Regenerate SIM_LEDGER.md from sim_ledger.json")
    sub.add_parser("migrate", help="Upgrade sim_ledger.json to schema v1.2, regenerate SIM_LEDGER.md, and rebuild search index")

    p_upg = sub.add_parser(
        "upgrade",
        help="Safely upgrade an existing project to the latest crsi-kit version with automatic backup & zero memory loss",
    )
    p_upg.add_argument("--dry-run", action="store_true", help="Preview upgrade actions without modifying files")
    p_upg.add_argument(
        "--refresh-templates",
        action="store_true",
        help="Safely refresh CRSI-managed protocol blocks in existing IDE rule files (preserves Learned Rules & eval_suite/eval.py)",
    )
    p_upg.add_argument("--json", action="store_true", dest="as_json", help="Print structured Memory Retention Receipt JSON")

    p_lc = sub.add_parser("log-check", help="Check whether tracked code changes since HEAD have at least one new SIM entry")
    p_lc.add_argument("--strict", action="store_true", help="Exit 1 when code changed with 0 new SIM entries (or set CRSI_HOOK_STRICT=1)")
    p_lc.add_argument("--staged", action="store_true", help="Inspect only staged Git changes (used by pre-commit hook)")
    p_lc.add_argument("--coverage", action="store_true", help="Report dogfooding commit coverage since sim_ledger.json was tracked")
    p_lc.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_merge = sub.add_parser("merge", help="Merge another device's sim_ledger.json into this ledger by entry ID")
    p_merge.add_argument("other_ledger", help="Path to the second sim_ledger.json to merge")

    p_prom = sub.add_parser("promote", help="Graduate a proven SIM entry into AGENTS.md Learned Rules")
    p_prom.add_argument("sim_id", help="SIM entry ID to promote (e.g., SIM-0018)")
    p_prom.add_argument("--target", default=None, help="Target Markdown rule file (default: sibling AGENTS.md)")
    p_prom.add_argument("--dry-run", action="store_true", help="Preview diff without modifying target file")

    p_cal = sub.add_parser("calibrate", help="Report empirical rejection rates per risk level across historical SIM entries")
    p_cal.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_met = sub.add_parser("metrics", help="Compute honest Code vs. Docs metrics and export 1-row-per-run analytics dataset")
    p_met.add_argument("--csv", nargs="?", const="-", default=None, dest="csv_path", help="Export flat CSV to stdout or <path>")
    p_met.add_argument("--context-budget", type=int, default=800, help="Status brief token budget for savings estimate (default: 800)")
    p_met.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_sc = sub.add_parser(
        "scorecard",
        help="Export deterministic auditable scorecard (JSON/CSV/Markdown) with raw counts, strict nulls, evidence tier, and source links",
    )
    p_sc.add_argument("--observer-log", action="extend", nargs="+", default=[], dest="observer_logs", help="Observer JSONL log path(s)")
    p_sc.add_argument("--artifact", action="extend", nargs="+", default=[], dest="artifacts", help="Extra source artifact path(s) to link")
    p_sc.add_argument("--no-ledger", action="store_true", help="Omit SIM ledger summary from scorecard")
    p_sc.add_argument("--title", default=None, help="Optional scorecard title")
    p_sc.add_argument("--generated-at", default=None, dest="generated_at", help="Optional explicit ISO-8601 timestamp (omitted by default for determinism)")
    p_sc.add_argument("--evidence-tier", default=None, dest="evidence_tier", help="Conservative evidence_tier override (downgrade/fallback only; upgrades fail closed)")
    p_sc.add_argument("--json", nargs="?", const="-", default=None, dest="json_path", help="Export canonical JSON to stdout or <path>")
    p_sc.add_argument("--csv", nargs="?", const="-", default=None, dest="csv_path", help="Export RFC-4180 CSV (LF) to stdout or <path>")
    p_sc.add_argument("--md", nargs="?", const="-", default=None, dest="md_path", help="Export auditable Markdown to stdout or <path>")
    p_sc.add_argument("--out-dir", default=None, dest="out_dir", help="Write scorecard.json, scorecard.csv, and SCORECARD.md into <dir>")

    p_plan = sub.add_parser("plan", help="Manage the active roadmap/plan pointer surfaced by crsi-status across chat windows")
    plan_sub = p_plan.add_subparsers(dest="plan_action", required=True)

    p_plan_set = plan_sub.add_parser("set", help="Set or advance the active plan file and next phase")
    p_plan_set.add_argument("--file", required=True, dest="plan_file", help="Relative path to plan Markdown file (e.g. docs/plans/PLAN_02.md)")
    p_plan_set.add_argument("--phase", required=True, help="Current or next phase identifier (e.g. 2.1)")
    p_plan_set.add_argument("--title", default="", help="Short phase title")
    p_plan_set.add_argument(
        "--status",
        default="pending",
        choices=("pending", "in_progress", "blocked", "completed"),
        help="Phase status (default: pending)",
    )
    p_plan_set.add_argument("--notes", default="", help="Optional brief handoff note")
    p_plan_set.add_argument("--local", action="store_true", help="Write gitignored local override (.crsi_local/active_plan.json) instead of docs/plans/ACTIVE_PLAN.json")
    p_plan_set.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_plan_show = plan_sub.add_parser("show", help="Show the currently active plan pointer")
    p_plan_show.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_plan_clear = plan_sub.add_parser("clear", help="Clear the active plan pointer")
    p_plan_clear.add_argument("--local", action="store_true", help="Clear only .crsi_local/active_plan.json")
    p_plan_clear.add_argument("--both", action="store_true", help="Clear both local and git-tracked plan pointers")
    p_plan_clear.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_rule = sub.add_parser("rule", help="Manage provenance-backed Conditional Rules (crsi_rules.jsonl)")
    rule_sub = p_rule.add_subparsers(dest="rule_action", required=True)

    p_rule_prop = rule_sub.add_parser("propose", help="Propose a new Conditional Rule backed by SIM-XXXX refs")
    p_rule_prop.add_argument("--when", required=True, help="Trigger condition describing when the rule applies")
    p_rule_prop.add_argument("--do", default="", dest="action_do", help="Recommended invariant or action")
    p_rule_prop.add_argument("--avoid", default="", dest="action_avoid", help="Anti-pattern or failure mode to avoid")
    p_rule_prop.add_argument("--because", required=True, help="Causal mechanism explaining why the rule holds")
    p_rule_prop.add_argument(
        "--exception",
        action="append",
        default=[],
        dest="exceptions",
        help="Explicit countercondition where rule does not apply (repeatable)",
    )
    p_rule_prop.add_argument(
        "--source-ref",
        action="extend",
        nargs="+",
        required=True,
        dest="source_refs",
        help="Verified SIM entry ID(s) in sim_ledger.json",
    )
    p_rule_prop.add_argument("--concept-tags", nargs="*", default=[], help="Abstract cross-domain concept tags")
    p_rule_prop.add_argument("--stack-tags", nargs="*", default=[], help="Stack/platform tags")
    p_rule_prop.add_argument("--path-patterns", nargs="*", default=[], help="Optional relative file path patterns")
    p_rule_prop.add_argument("--proposed-by", default="", help="Proposer model/user/tool label")
    p_rule_prop.add_argument("--supersedes", default=None, help="Optional prior rule_id replaced by this rule")
    p_rule_prop.add_argument("--note", default="", dest="review_note", help="Optional note")
    p_rule_prop.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_rule_list = rule_sub.add_parser("list", help="List Conditional Rules in this project (or global store)")
    p_rule_list.add_argument(
        "--status",
        default="all",
        choices=("active", "candidate", "contested", "superseded", "archived", "all"),
        help="Filter project rules by lifecycle status (default: all)",
    )
    p_rule_list.add_argument(
        "--global",
        action="store_true",
        dest="include_global",
        help="List sanitized global rules from $CRSI_HOME/.crsi/global_rules.jsonl",
    )
    p_rule_list.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_rule_show = rule_sub.add_parser("show", help="Show a single Conditional Rule by rule_id")
    p_rule_show.add_argument("rule_id", help="Rule identifier (e.g., RULE-0001)")
    p_rule_show.add_argument("--history", action="store_true", help="Include full append-only event history")
    p_rule_show.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_rule_approve = rule_sub.add_parser("approve", help="Approve a candidate or contested rule into active status")
    p_rule_approve.add_argument("rule_id", help="Rule identifier (e.g., RULE-0001)")
    p_rule_approve.add_argument("--note", default="", dest="review_note", help="Reviewer rationale")
    p_rule_approve.add_argument(
        "--promote-global",
        action="store_true",
        help="Also export sanitized active rule to $CRSI_HOME/.crsi/global_rules.jsonl",
    )
    p_rule_approve.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_rule_contest = rule_sub.add_parser("contest", help="Contest a rule with contradicting SIM-XXXX evidence")
    p_rule_contest.add_argument("rule_id", help="Rule identifier (e.g., RULE-0001)")
    p_rule_contest.add_argument(
        "--source-ref",
        action="extend",
        nargs="+",
        required=True,
        dest="source_refs",
        help="Contradicting SIM entry ID(s) in sim_ledger.json",
    )
    p_rule_contest.add_argument("--note", default="", dest="review_note", help="Explanation of countercondition")
    p_rule_contest.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_rule_super = rule_sub.add_parser("supersede", help="Supersede a rule with a replacement rule_id")
    p_rule_super.add_argument("rule_id", help="Rule identifier being superseded")
    p_rule_super.add_argument("--by", required=True, dest="by_rule_id", help="Replacement rule identifier")
    p_rule_super.add_argument("--note", default="", dest="review_note", help="Reason for superseding")
    p_rule_super.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_rule_arch = rule_sub.add_parser("archive", help="Archive/retire a rule without erasing history")
    p_rule_arch.add_argument("rule_id", help="Rule identifier to archive")
    p_rule_arch.add_argument("--note", default="", dest="review_note", help="Deprecation/archival note")
    p_rule_arch.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_rule_val = rule_sub.add_parser("validate", help="Validate crsi_rules.jsonl integrity and SIM provenance")
    p_rule_val.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_gist = sub.add_parser(
        "gist",
        help="Manage user-wide Generalized Conversational Gists ($CRSI_HOME/.crsi/gists.jsonl; works with or without Git)",
    )
    gist_sub = p_gist.add_subparsers(dest="gist_action", required=True)

    p_gist_add = gist_sub.add_parser("add", help="Add a compressed Generalized Gist (summary <= 400 chars)")
    p_gist_add.add_argument("--kind", required=True, help="mental_model | curiosity | research_note | preference | principle")
    p_gist_add.add_argument("--summary", required=True, help="Compressed abstract takeaway (hard cap <= 400 chars)")
    p_gist_add.add_argument(
        "--concepts",
        "--concept-tags",
        nargs="*",
        default=[],
        dest="concepts",
        help="Abstract cross-domain concept tags",
    )
    p_gist_add.add_argument("--open-question", default=None, help="Optional unresolved curiosity thread (<= 240 chars)")
    p_gist_add.add_argument(
        "--epistemic",
        default="grounded_note",
        help="curiosity | hypothesis | grounded_note | reinforced (separate from evaluator proof)",
    )
    p_gist_add.add_argument("--source-mode", default="manual", help="chat_distill | manual | research")
    p_gist_add.add_argument("--reference-url", default=None, help="Optional public http(s) URL (no Drive links/local paths)")
    p_gist_add.add_argument("--note", default="", help="Optional sanitized note")
    p_gist_add.add_argument("--store", default=None, help="Optional explicit gist JSONL path")
    p_gist_add.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_gist_recall = gist_sub.add_parser("recall", help="Recall relevant Generalized Gists by concept tags & keywords")
    p_gist_recall.add_argument("query", nargs="?", default="", help="Question, theme, or cross-domain query")
    p_gist_recall.add_argument("--kind", default=None, help="Filter by gist kind")
    p_gist_recall.add_argument("--epistemic", default=None, help="Filter by epistemic_status")
    p_gist_recall.add_argument("--limit", type=int, default=5, help="Max results to return (default: 5)")
    p_gist_recall.add_argument("--include-revised", action="store_true", help="Also search revised prior traces")
    p_gist_recall.add_argument("--store", default=None, help="Optional explicit gist JSONL path")
    p_gist_recall.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_gist_rev = gist_sub.add_parser("revise", help="Reconsolidate an active gist into a refined successor")
    p_gist_rev.add_argument("gist_id", help="Active gist_id to revise (e.g., GIST-0001)")
    p_gist_rev.add_argument("--summary", default=None, help="Refined compressed summary (<= 400 chars)")
    p_gist_rev.add_argument(
        "--concepts",
        "--concept-tags",
        nargs="*",
        default=None,
        dest="concepts",
        help="Updated concept tags",
    )
    p_gist_rev.add_argument("--kind", default=None, help="Updated kind")
    p_gist_rev.add_argument("--open-question", default=None, help="Updated open question (<= 240 chars)")
    p_gist_rev.add_argument("--epistemic", default=None, help="Updated epistemic_status")
    p_gist_rev.add_argument("--source-mode", default=None, help="Updated source_mode")
    p_gist_rev.add_argument("--reference-url", default=None, help="Updated public reference URL")
    p_gist_rev.add_argument("--note", default="", help="Reason for reconsolidation")
    p_gist_rev.add_argument("--store", default=None, help="Optional explicit gist JSONL path")
    p_gist_rev.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_gist_reinf = gist_sub.add_parser("reinforce", help="Strengthen an active gist (+1 recurrence_count)")
    p_gist_reinf.add_argument("gist_id", help="Active gist_id to reinforce (e.g., GIST-0001)")
    p_gist_reinf.add_argument("--note", default="", help="Context note for reinforcement")
    p_gist_reinf.add_argument(
        "--upgrade-epistemic",
        action="store_true",
        help="Also upgrade epistemic_status to 'reinforced'",
    )
    p_gist_reinf.add_argument("--store", default=None, help="Optional explicit gist JSONL path")
    p_gist_reinf.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_gist_list = gist_sub.add_parser("list", help="List Generalized Gists in $CRSI_HOME/.crsi/gists.jsonl")
    p_gist_list.add_argument("--kind", default=None, help="Filter by gist kind")
    p_gist_list.add_argument(
        "--status",
        default="all",
        choices=("active", "revised", "archived", "all"),
        help="Filter by lifecycle status (default: all)",
    )
    p_gist_list.add_argument("--epistemic", default=None, help="Filter by epistemic_status")
    p_gist_list.add_argument("--store", default=None, help="Optional explicit gist JSONL path")
    p_gist_list.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_gist_show = gist_sub.add_parser("show", help="Show a single Generalized Gist by gist_id")
    p_gist_show.add_argument("gist_id", help="Gist identifier (e.g., GIST-0001)")
    p_gist_show.add_argument("--history", action="store_true", help="Include full append-only event history")
    p_gist_show.add_argument("--store", default=None, help="Optional explicit gist JSONL path")
    p_gist_show.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_gist_arch = gist_sub.add_parser("archive", help="Archive a gist without erasing history")
    p_gist_arch.add_argument("gist_id", help="Gist identifier to archive")
    p_gist_arch.add_argument("--note", default="", help="Archival note")
    p_gist_arch.add_argument("--store", default=None, help="Optional explicit gist JSONL path")
    p_gist_arch.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_gist_val = gist_sub.add_parser("validate", help="Validate $CRSI_HOME/.crsi/gists.jsonl integrity")
    p_gist_val.add_argument("--store", default=None, help="Optional explicit gist JSONL path")
    p_gist_val.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_gist_exp = gist_sub.add_parser("export", help="Export Conversation & Idea Replay log as compact Markdown table or CSV")
    p_gist_exp.add_argument("--csv", nargs="?", const="-", default=None, dest="csv_path", help="Export flat CSV to stdout or <path>")
    p_gist_exp.add_argument("--md", nargs="?", const="-", default=None, dest="md_path", help="Export Markdown replay table to stdout or <path>")
    p_gist_exp.add_argument("--kind", default=None, help="Filter by gist kind")
    p_gist_exp.add_argument(
        "--status",
        default="active",
        choices=("active", "revised", "archived", "all"),
        help="Filter by lifecycle status (default: active)",
    )
    p_gist_exp.add_argument("--epistemic", default=None, help="Filter by epistemic_status")
    p_gist_exp.add_argument("--store", default=None, help="Optional explicit gist JSONL path")
    p_gist_exp.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    from crsi_kit.convo_cli import _register_convo_parser
    from crsi_kit.skill_cli import _register_skill_cli_parsers

    _register_convo_parser(sub)
    _register_skill_cli_parsers(sub)

    p_aegl = sub.add_parser("aegl-run", help="Run a paired 3-arm AEGL benchmark batch and stream to .crsi_aegl/runs.jsonl")
    p_aegl.add_argument("--manifest", default="examples/aegl_bench/manifest.json", help="Path to frozen AEGL manifest.json")
    p_aegl.add_argument("--split", default="dev", choices=("train", "dev", "holdout", "all"), help="Benchmark split")
    p_aegl.add_argument("--task-id", action="append", default=[], help="Optional task ID filter (repeatable)")
    p_aegl.add_argument("--treatment-arm", default="sham_candidate", choices=("sham_candidate", "candidate"), help="Arm 2 treatment ID")
    p_aegl.add_argument("--attempts", type=int, default=1, help="Repeats per arm per task")
    p_aegl.add_argument("--seed", type=int, default=20261213, help="Deterministic arm-order seed")
    p_aegl.add_argument("--batch-id", default=None, help="Optional explicit batch_id")
    p_aegl.add_argument("--provider", default="", help="Pinned model provider")
    p_aegl.add_argument("--model-id", default="", help="Pinned model_id")
    p_aegl.add_argument("--model-version", default="", help="Pinned model_version")
    p_aegl.add_argument("--thinking-effort", default="", help="Pinned thinking effort (e.g. medium, high)")
    p_aegl.add_argument("--allow-unpinned", action="store_true", help="Disable fail-closed pinned model requirement")
    p_aegl.add_argument("--evidence-tier", default="agent_dev_signal", help="Evidence tier tag for streamed records")
    p_aegl.add_argument("--timeout-sec", type=float, default=180.0, help="Per-attempt timeout in seconds")
    p_aegl.add_argument("--max-runs", type=int, default=None, help="Optional batch run-count cap")
    p_aegl.add_argument("--max-wall-sec", type=float, default=None, help="Optional batch wall-time cap in seconds")
    p_aegl.add_argument("--max-cost-usd", type=float, default=None, help="Optional batch cost cap in USD")
    p_aegl.add_argument("--output-dir", default=None, help="Optional AEGL output directory (default: .crsi_aegl)")
    p_aegl.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON summary")
    return parser
