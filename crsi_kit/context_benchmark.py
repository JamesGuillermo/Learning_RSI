"""Deterministic recall & context-efficiency benchmark for Plan 7 (Phase 7.4).

100% Python 3.11+ stdlib (<450 lines, zero external dependencies):
- Evaluates `crsi_kit.how_map.build_how_suggestion` against labeled dependency
  manifests and compares against a Full-Tree Exploration baseline.
- Surfaces every false negative FIRST (static vs. dynamic dependency cases).
- Reports raw numerators and denominators alongside rates.
- Keeps unmeasured telemetry (`actual_tokens`, `actual_cost_usd`,
  `live_task_success_rate`) strictly `null` and tags evidence tier honestly.
"""

from __future__ import annotations

import argparse
import importlib
import json
import math
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

from crsi_kit.how_map import DEFAULT_TOP_K, build_how_suggestion
from crsi_kit.repository_context import ESTIMATION_METHOD, is_excluded_rel

SCHEMA_ID = "crsi.plan7_context_benchmark.v1"
SCHEMA_VERSION = "1.0"
EVIDENCE_CAVEAT = (
    "Synthetic mechanism_test benchmark on labeled Phase 7.1 fixture repositories; "
    "measures deterministic static retrieval mechanics only and does NOT constitute "
    "held-out real-repo recall or live LLM task-solve evidence."
)


def _safe_ratio(num: int, den: int) -> float | None:
    return round(num / den, 6) if den > 0 else None


def _estimate_tokens(byte_count: int) -> int:
    return math.ceil(max(0, int(byte_count)) / 4)


def _fmt_pct(value: float | None) -> str:
    return "null" if value is None else f"{value * 100:.1f}%"


def _scan_full_tree_stats(repo_root: Path) -> dict[str, Any]:
    """Deterministically measure full-tree exploration footprint (non-excluded and raw)."""
    root = Path(repo_root).resolve()
    non_ex: dict[str, int] = {}
    excluded: dict[str, int] = {}
    for dirpath, dirnames, filenames in os.walk(root):
        cur = Path(dirpath)
        dirnames[:] = sorted(dirnames)
        for fname in sorted(filenames):
            fpath = cur / fname
            rel = fpath.relative_to(root).as_posix()
            try:
                size = int(fpath.stat().st_size)
            except OSError:
                continue
            (excluded if is_excluded_rel(rel) else non_ex)[rel] = size
    non_ex_bytes = sum(non_ex.values())
    non_ex_toks = sum(_estimate_tokens(b) for b in non_ex.values())
    return {
        "non_excluded_files": non_ex,
        "excluded_files": excluded,
        "non_excluded_count": len(non_ex),
        "non_excluded_bytes": non_ex_bytes,
        "non_excluded_estimated_tokens": non_ex_toks,
        "raw_total_count": len(non_ex) + len(excluded),
        "raw_total_bytes": non_ex_bytes + sum(excluded.values()),
        "raw_total_estimated_tokens": non_ex_toks + sum(_estimate_tokens(b) for b in excluded.values()),
    }


def evaluate_benchmark_case(
    case: dict[str, Any],
    repo_root: str | Path,
    *,
    top_k: int | None = DEFAULT_TOP_K,
    show_all: bool = False,
    max_depth: int = 2,
) -> dict[str, Any]:
    """Evaluate one labeled benchmark case comparing `/how` ranking vs. full-tree exploration."""
    root = Path(repo_root).resolve()
    cid = str(case.get("case_id") or "")
    rid = str(case.get("repo_id") or root.name)
    payload = build_how_suggestion(
        root,
        query=str(case.get("query") or ""),
        target_files=list(case.get("target_files") or []),
        target_symbols=list(case.get("target_symbols") or []),
        top_k=top_k,
        show_all=show_all,
        max_depth=max_depth,
    )

    sel_paths = [str(r["rel_path"]) for r in payload.get("ranked_files") or []]
    sel_set = set(sel_paths)
    nec_set = set(case.get("necessary_files") or [])
    opt_set = set(case.get("optional_context_files") or [])
    dist_set = set(case.get("distractor_files") or [])
    quar_set = set(case.get("excluded_quarantined_files") or [])
    dyn_dep_set = set(case.get("dynamic_dependency_files") or [])
    roles_map = dict(case.get("necessary_file_roles") or {})

    false_negatives = [
        {
            "case_id": cid,
            "repo_id": rid,
            "rel_path": rel,
            "role": str(roles_map.get(rel, "unknown")),
            "is_dynamic_dependency": rel in dyn_dep_set,
            "dynamic_risk_flagged": bool(payload.get("dynamic_risk")),
            "dynamic_risk_mechanisms": list(payload.get("dynamic_risk_mechanisms") or []),
        }
        for rel in sorted(nec_set - sel_set)
    ]

    rec_nec = sorted(nec_set & sel_set)
    sel_dist = sorted(sel_set & dist_set)
    sel_opt = sorted(sel_set & opt_set)
    sel_non_nec = sorted(sel_set - nec_set)
    quar_leaks = sorted(sel_set & quar_set)

    ft = _scan_full_tree_stats(root)
    ft_paths = set(ft["non_excluded_files"].keys())
    ft_cnt = int(ft["non_excluded_count"])
    ft_bytes = int(ft["non_excluded_bytes"])
    ft_toks = int(ft["non_excluded_estimated_tokens"])

    budget = payload.get("budget") or {}
    r_bytes = int(budget.get("estimated_bytes") or 0)
    r_toks = int(budget.get("estimated_tokens") or 0)
    n_sel = len(sel_paths)

    return {
        "case_id": cid,
        "repo_id": rid,
        "title": str(case.get("title") or ""),
        "has_dynamic_risk": bool(case.get("has_dynamic_risk")),
        "expected_dynamic_mechanisms": list(case.get("dynamic_risk_mechanisms") or []),
        "observed_dynamic_risk": bool(payload.get("dynamic_risk")),
        "observed_dynamic_mechanisms": list(payload.get("dynamic_risk_mechanisms") or []),
        "dynamic_risk_warning_emitted": bool(payload.get("dynamic_risk_warning")),
        "false_negatives": false_negatives,
        "false_negative_count": len(false_negatives),
        "zero_false_negatives": len(false_negatives) == 0,
        "ranked": {
            "selected_files": sel_paths,
            "selected_count": n_sel,
            "all_ranked_count": int(payload.get("all_ranked_count") or n_sel),
            "omitted_ranked_count": int(payload.get("omitted_ranked_count") or 0),
            "necessary_recalled": len(rec_nec),
            "necessary_total": len(nec_set),
            "necessary_recall": _safe_ratio(len(rec_nec), len(nec_set)),
            "distractor_count": len(sel_dist),
            "distractor_files": sel_dist,
            "distractor_rate": _safe_ratio(len(sel_dist), n_sel),
            "optional_context_count": len(sel_opt),
            "non_necessary_count": len(sel_non_nec),
            "non_necessary_rate": _safe_ratio(len(sel_non_nec), n_sel),
            "quarantined_leaks": quar_leaks,
            "quarantined_leak_count": len(quar_leaks),
            "estimated_bytes": r_bytes,
            "estimated_tokens": r_toks,
            "actual_tokens": None,
        },
        "full_tree": {
            "selected_count": ft_cnt,
            "raw_total_count": int(ft["raw_total_count"]),
            "necessary_recalled": len(nec_set & ft_paths),
            "necessary_total": len(nec_set),
            "necessary_recall": _safe_ratio(len(nec_set & ft_paths), len(nec_set)),
            "distractor_count": len(ft_paths & dist_set),
            "distractor_rate": _safe_ratio(len(ft_paths & dist_set), ft_cnt),
            "non_necessary_count": len(ft_paths - nec_set),
            "non_necessary_rate": _safe_ratio(len(ft_paths - nec_set), ft_cnt),
            "estimated_bytes": ft_bytes,
            "estimated_tokens": ft_toks,
            "raw_total_bytes": int(ft["raw_total_bytes"]),
            "actual_tokens": None,
        },
        "comparison_vs_full_tree": {
            "files_saved": ft_cnt - n_sel,
            "files_reduction_ratio": _safe_ratio(ft_cnt - n_sel, ft_cnt),
            "bytes_saved": ft_bytes - r_bytes,
            "bytes_reduction_ratio": _safe_ratio(ft_bytes - r_bytes, ft_bytes),
            "estimated_tokens_saved": ft_toks - r_toks,
            "estimated_tokens_reduction_ratio": _safe_ratio(ft_toks - r_toks, ft_toks),
        },
        "live_task_success_rate": None,
    }


def _summarize_subset(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute micro/macro summary with raw numerators and denominators."""
    n = len(rows)
    s = lambda arm, key: sum(int(c[arm][key]) for c in rows)  # noqa: E731
    r_rec, r_tot, r_sel = s("ranked", "necessary_recalled"), s("ranked", "necessary_total"), s("ranked", "selected_count")
    r_dist, r_non, r_leaks = s("ranked", "distractor_count"), s("ranked", "non_necessary_count"), s("ranked", "quarantined_leak_count")
    r_bytes, r_toks = s("ranked", "estimated_bytes"), s("ranked", "estimated_tokens")
    f_rec, f_tot, f_sel = s("full_tree", "necessary_recalled"), s("full_tree", "necessary_total"), s("full_tree", "selected_count")
    f_dist, f_non = s("full_tree", "distractor_count"), s("full_tree", "non_necessary_count")
    f_bytes, f_toks = s("full_tree", "estimated_bytes"), s("full_tree", "estimated_tokens")

    zero_fn = sum(1 for c in rows if c["zero_false_negatives"])
    macro = [c["ranked"]["necessary_recall"] for c in rows if c["ranked"]["necessary_recall"] is not None]
    dyn_t = [c for c in rows if c["has_dynamic_risk"]]
    dyn_f = [c for c in rows if not c["has_dynamic_risk"]]
    dyn_tp = sum(1 for c in dyn_t if c["observed_dynamic_risk"] and c["dynamic_risk_warning_emitted"])
    dyn_fp = sum(1 for c in dyn_f if c["observed_dynamic_risk"])

    return {
        "case_count": n,
        "false_negative_count": sum(c["false_negative_count"] for c in rows),
        "zero_fn_cases": zero_fn,
        "zero_fn_case_rate": _safe_ratio(zero_fn, n),
        "ranked": {
            "necessary_recalled": r_rec, "necessary_total": r_tot,
            "micro_recall": _safe_ratio(r_rec, r_tot),
            "macro_recall": round(sum(macro) / len(macro), 6) if macro else None,
            "selected_files_total": r_sel, "distractor_count": r_dist,
            "distractor_rate": _safe_ratio(r_dist, r_sel),
            "non_necessary_count": r_non, "non_necessary_rate": _safe_ratio(r_non, r_sel),
            "quarantined_leak_count": r_leaks, "estimated_bytes": r_bytes,
            "estimated_tokens": r_toks, "actual_tokens": None,
        },
        "full_tree": {
            "necessary_recalled": f_rec, "necessary_total": f_tot,
            "micro_recall": _safe_ratio(f_rec, f_tot),
            "selected_files_total": f_sel, "distractor_count": f_dist,
            "distractor_rate": _safe_ratio(f_dist, f_sel),
            "non_necessary_count": f_non, "non_necessary_rate": _safe_ratio(f_non, f_sel),
            "estimated_bytes": f_bytes, "estimated_tokens": f_toks, "actual_tokens": None,
        },
        "comparison_vs_full_tree": {
            "files_saved": f_sel - r_sel, "files_reduction_ratio": _safe_ratio(f_sel - r_sel, f_sel),
            "bytes_saved": f_bytes - r_bytes, "bytes_reduction_ratio": _safe_ratio(f_bytes - r_bytes, f_bytes),
            "estimated_tokens_saved": f_toks - r_toks, "estimated_tokens_reduction_ratio": _safe_ratio(f_toks - r_toks, f_toks),
        },
        "dynamic_risk_detection": {
            "true_dynamic_cases": len(dyn_t), "flagged_true_dynamic_cases": dyn_tp,
            "warning_recall": _safe_ratio(dyn_tp, len(dyn_t)),
            "static_cases": len(dyn_f), "false_positive_flags": dyn_fp,
            "false_positive_rate": _safe_ratio(dyn_fp, len(dyn_f)),
        },
        "live_task_success_rate": None,
    }


def run_context_benchmark(
    manifest: dict[str, Any],
    repo_roots: dict[str, Path],
    *,
    top_k: int | None = DEFAULT_TOP_K,
    show_all: bool = False,
    max_depth: int = 2,
) -> dict[str, Any]:
    """Run the Plan 7 recall & context-efficiency benchmark across all manifest cases."""
    case_results: list[dict[str, Any]] = []
    for case in manifest.get("cases") or []:
        rid = str(case.get("repo_id") or "")
        if rid not in repo_roots:
            raise KeyError(f"Missing materialized repo_root for repo_id {rid!r}")
        case_results.append(
            evaluate_benchmark_case(case, repo_roots[rid], top_k=top_k, show_all=show_all, max_depth=max_depth)
        )

    all_fns = [fn for c in case_results for fn in c["false_negatives"]]
    fn_by_role: dict[str, int] = {}
    for fn in all_fns:
        fn_by_role[str(fn["role"])] = fn_by_role.get(str(fn["role"]), 0) + 1
    static_c = [c for c in case_results if not c["has_dynamic_risk"]]
    dyn_c = [c for c in case_results if c["has_dynamic_risk"]]

    return {
        "schema": SCHEMA_ID,
        "schema_version": SCHEMA_VERSION,
        "manifest_schema": str(manifest.get("schema") or ""),
        "evidence_tier": str(manifest.get("evidence_tier") or "mechanism_test"),
        "config": {
            "top_k": None if show_all else (DEFAULT_TOP_K if top_k is None else int(top_k)),
            "show_all": bool(show_all), "max_depth": int(max_depth), "estimation_method": ESTIMATION_METHOD,
        },
        "telemetry_honesty": {
            "actual_tokens": None, "actual_cost_usd": None, "live_task_success_rate": None,
            "is_estimated_only": True, "evidence_caveat": EVIDENCE_CAVEAT,
        },
        "false_negatives_audit": {
            "total_false_negatives": len(all_fns),
            "static_case_false_negatives": sum(c["false_negative_count"] for c in static_c),
            "dynamic_case_false_negatives": sum(c["false_negative_count"] for c in dyn_c),
            "by_role": dict(sorted(fn_by_role.items())),
            "all_false_negatives_warned": all(bool(fn["dynamic_risk_flagged"]) for fn in all_fns) if all_fns else True,
            "items": all_fns,
        },
        "summary": {
            "overall": _summarize_subset(case_results),
            "static_cases": _summarize_subset(static_c),
            "dynamic_risk_cases": _summarize_subset(dyn_c),
        },
        "cases": case_results,
    }


def run_plan7_fixture_benchmark(
    *, top_k: int | None = DEFAULT_TOP_K, show_all: bool = False, max_depth: int = 2
) -> dict[str, Any]:
    """Materialize Phase 7.1 fixtures in a temp directory and run the benchmark."""
    fixtures = importlib.import_module("tests.fixtures.plan7_dependency_fixtures")
    manifest = fixtures.load_dependency_manifest()
    with tempfile.TemporaryDirectory(prefix="crsi_p7_bench_") as tmpdir:
        repo_roots = fixtures.materialize_all_fixture_repos(Path(tmpdir))
        return run_context_benchmark(manifest, repo_roots, top_k=top_k, show_all=show_all, max_depth=max_depth)


def render_benchmark_markdown(
    report: dict[str, Any], *, all_mode_report: dict[str, Any] | None = None
) -> str:
    """Render an auditable Markdown benchmark report with False Negatives FIRST."""
    cfg, fn_a = report["config"], report["false_negatives_audit"]
    ov, st, dy = report["summary"]["overall"], report["summary"]["static_cases"], report["summary"]["dynamic_risk_cases"]
    dd = ov["dynamic_risk_detection"]

    lines: list[str] = [
        "# Plan 7 Phase 7.4 — Recall & Context Efficiency Benchmark Report", "",
        f"- **Schema:** `{report['schema']}` (`v{report['schema_version']}`)",
        f"- **Evidence tier:** `{report['evidence_tier']}` _(synthetic labeled fixtures — NOT held-out real-repo or live LLM evidence)_",
        f"- **Mode:** `top_k={cfg['top_k']}`, `show_all={cfg['show_all']}`, `max_depth={cfg['max_depth']}`",
        f"- **Telemetry honesty:** `actual_tokens=null`, `actual_cost_usd=null`, `live_task_success_rate=null`; estimated tokens via `{cfg['estimation_method']}`",
        "- **Reproduce command:** `python -m crsi_kit.context_benchmark --markdown` (or `--json`)", "",
        "## 1. False Negatives Audit (Inspected First)", "",
        f"- **Total false negatives:** `{fn_a['total_false_negatives']}` (Static cases: `{fn_a['static_case_false_negatives']}`, Dynamic-risk cases: `{fn_a['dynamic_case_false_negatives']}`)",
        f"- **Dynamic-risk warning recall:** `{dd['flagged_true_dynamic_cases']}/{dd['true_dynamic_cases']}` ({_fmt_pct(dd['warning_recall'])}); false-positive warning flags on static cases: `{dd['false_positive_flags']}/{dd['static_cases']}`", "",
    ]
    if fn_a["items"]:
        lines.extend([
            "| Case | Repo | Missing Necessary File | Role | Dynamic Dep? | Dynamic Risk Flagged? | Detected Mechanisms |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ])
        for it in fn_a["items"]:
            mechs = ", ".join(f"`{m}`" for m in it["dynamic_risk_mechanisms"]) or "-"
            lines.append(
                f"| `{it['case_id']}` | `{it['repo_id']}` | `{it['rel_path']}` | `{it['role']}` | "
                f"`{it['is_dynamic_dependency']}` | `{it['dynamic_risk_flagged']}` | {mechs} |"
            )
    else:
        lines.append("_No false negatives observed._")

    lines.extend([
        "", "## 2. Aggregate Summary (Ranked `/how` vs. Full-Tree Exploration)", "",
        "| Slice | Cases | Necessary Recall (Ranked) | Necessary Recall (Full-Tree) | Distractor Rate (Ranked vs. Full-Tree) | Non-Necessary Rate (Ranked vs. Full-Tree) | Quarantined Leaks | Bytes Read (Ranked vs. Full-Tree / Saved) | Est. Tokens (Ranked vs. Full-Tree / Saved) | Zero-FN Cases (Proxy) |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ])
    for label, sub in (("Static-only", st), ("Dynamic-risk", dy), ("**Overall**", ov)):
        rk, ft, cp = sub["ranked"], sub["full_tree"], sub["comparison_vs_full_tree"]
        lines.append(
            f"| {label} | {sub['case_count']} | `{rk['necessary_recalled']}/{rk['necessary_total']}` ({_fmt_pct(rk['micro_recall'])}) | "
            f"`{ft['necessary_recalled']}/{ft['necessary_total']}` ({_fmt_pct(ft['micro_recall'])}) | "
            f"`{rk['distractor_count']}/{rk['selected_files_total']}` ({_fmt_pct(rk['distractor_rate'])}) vs. `{ft['distractor_count']}/{ft['selected_files_total']}` ({_fmt_pct(ft['distractor_rate'])}) | "
            f"`{rk['non_necessary_count']}/{rk['selected_files_total']}` ({_fmt_pct(rk['non_necessary_rate'])}) vs. `{ft['non_necessary_count']}/{ft['selected_files_total']}` ({_fmt_pct(ft['non_necessary_rate'])}) | "
            f"`{rk['quarantined_leak_count']}` | `{rk['estimated_bytes']}` vs. `{ft['estimated_bytes']}` (-{_fmt_pct(cp['bytes_reduction_ratio'])}) | "
            f"`{rk['estimated_tokens']}` vs. `{ft['estimated_tokens']}` (-{_fmt_pct(cp['estimated_tokens_reduction_ratio'])}) | "
            f"`{sub['zero_fn_cases']}/{sub['case_count']}` ({_fmt_pct(sub['zero_fn_case_rate'])}) |"
        )

    lines.extend([
        "", "## 3. Per-Case Breakdown", "",
        "| Case | Dynamic? | Recall (Ranked) | FNs | Selected / Full-Tree Files | Distractors (Ranked) | Non-Necessary (Ranked) | Bytes Ranked / Full-Tree (Saved) | Est. Tokens Ranked / Full-Tree | Dynamic Warning |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ])
    for c in report["cases"]:
        rk, ft, cp = c["ranked"], c["full_tree"], c["comparison_vs_full_tree"]
        lines.append(
            f"| `{c['case_id']}` | `{c['has_dynamic_risk']}` | `{rk['necessary_recalled']}/{rk['necessary_total']}` ({_fmt_pct(rk['necessary_recall'])}) | "
            f"`{c['false_negative_count']}` | `{rk['selected_count']}/{ft['selected_count']}` | "
            f"`{rk['distractor_count']}/{rk['selected_count']}` ({_fmt_pct(rk['distractor_rate'])}) | "
            f"`{rk['non_necessary_count']}/{rk['selected_count']}` ({_fmt_pct(rk['non_necessary_rate'])}) | "
            f"`{rk['estimated_bytes']}` / `{ft['estimated_bytes']}` (-{_fmt_pct(cp['bytes_reduction_ratio'])}) | "
            f"`{rk['estimated_tokens']}` / `{ft['estimated_tokens']}` | `{c['dynamic_risk_warning_emitted']}` |"
        )

    if all_mode_report is not None:
        afn, aov = all_mode_report["false_negatives_audit"], all_mode_report["summary"]["overall"]
        lines.extend([
            "", "## 4. Truncation Sensitivity (`top_k=10` vs. `--all`)", "",
            f"- **`top_k={cfg['top_k']}`:** recall `{ov['ranked']['necessary_recalled']}/{ov['ranked']['necessary_total']}` ({_fmt_pct(ov['ranked']['micro_recall'])}), false negatives `{fn_a['total_false_negatives']}`, selected `{ov['ranked']['selected_files_total']}` files, `{ov['ranked']['estimated_bytes']}` bytes.",
            f"- **`--all` (`top_k=None`):** recall `{aov['ranked']['necessary_recalled']}/{aov['ranked']['necessary_total']}` ({_fmt_pct(aov['ranked']['micro_recall'])}), false negatives `{afn['total_false_negatives']}`, selected `{aov['ranked']['selected_files_total']}` files, `{aov['ranked']['estimated_bytes']}` bytes.",
        ])

    lines.extend([
        "", "## 5. Evidence Tier & Phase 7.5 Human Gate Notes", "",
        f"- **Caveat:** {report['telemetry_honesty']['evidence_caveat']}",
        "- **Task success boundary:** `zero_fn_cases` is a deterministic context-completeness proxy only; `live_task_success_rate` remains `null`.",
        "- **Phase 7.5 (`[HUMAN GATE]`):** No constraint-gate decision is made in Phase 7.4; `/how` remains strictly advisory-only pending human review in Phase 7.5.", "",
    ])
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Plan 7 Phase 7.4 recall & context efficiency benchmark.")
    parser.add_argument("--top-k", type=int, default=DEFAULT_TOP_K, help=f"Top-K cutoff (default: {DEFAULT_TOP_K})")
    parser.add_argument("--all", dest="show_all", action="store_true", help="Disable top-K cutoff")
    parser.add_argument("--max-depth", type=int, default=2, help="Max static BFS depth (default: 2)")
    parser.add_argument("--json", dest="as_json", action="store_true", help="Emit JSON output")
    parser.add_argument("--markdown", action="store_true", help="Emit Markdown report (default)")
    parser.add_argument("--write-markdown", default=None, help="Optional file path to write Markdown report")
    args = parser.parse_args(argv)

    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if callable(reconfigure):
        reconfigure(encoding="utf-8", errors="replace")

    report = run_plan7_fixture_benchmark(top_k=args.top_k, show_all=bool(args.show_all), max_depth=args.max_depth)
    if args.as_json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0

    all_report = None if args.show_all else run_plan7_fixture_benchmark(show_all=True, max_depth=args.max_depth)
    md = render_benchmark_markdown(report, all_mode_report=all_report)
    if args.write_markdown:
        out_path = Path(args.write_markdown)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(md, encoding="utf-8", newline="\n")
    else:
        print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
