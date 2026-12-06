"""Distractor-hardened offline retrieval proof: Condition C (Schema v3 Conditional Rules + exceptions) vs Condition B (flat SIM BM25).

Constructs an isolated `transfer_engineering_12` benchmark workspace with:
  - Authentic `SRC-01`..`SRC-06` SIM entries (no held-out identifiers),
  - 20 realistic non-overlapping distractor episodes appended to Conditions B & C
    so `crsi-status`'s Recent Ledger Entries (last 5) scrolls completely past `SRC-01..SRC-06`,
  - Human-reviewed general Conditional Rules (`crsi_rules.jsonl`) in Condition C ONLY
    (zero held-out filenames, function names, or parameter names — verified automatically),
  - `verify_isolation()` audited across Conditions A, B, and C.

Evaluates Condition B (`search_memories()` over flat SIM) vs Condition C
(`search_unified_memories()` over Schema v3 unified index + rules + `matched_exceptions`)
on BOTH:
  1. `paraphrased_v087_queries`: the exact 6 terse domain-shifted queries from `RESULTS.md` Section 3A
     for an apples-to-apples comparison against the `v0.8.7` baseline (`R@3 = 0.3333`, `MRR = 0.2500`),
  2. `task_spec_queries`: the natural `TASKS.md` titles & descriptions directly from `tasks_spec.py`.

Reports exact Recall@1, Recall@3, Recall@5, MRR, exception-surfacing rate on `EXC-01..02`,
false-positive exception rate on `XFER-01..04`, isolation audit counts, anti-leakage audit,
and p95 query latency (ms) inside temporary isolated `CRSI_HOME` directories.

Usage:
    python examples/cognitive_transfer_bench/eval_condition_c_vs_b.py
    python examples/cognitive_transfer_bench/eval_condition_c_vs_b.py --json
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from typing import Any

BENCH_DIR = Path(__file__).resolve().parent
REPO_ROOT = BENCH_DIR.parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(BENCH_DIR) not in sys.path:
    sys.path.insert(0, str(BENCH_DIR))

from crsi_kit.memory_index import search_memories, search_unified_memories, sync_index  # noqa: E402
from crsi_kit.sim_store import append_entry, load_ledger  # noqa: E402
from prepare_bench import fork_conditions, init_source_workspace, verify_isolation  # noqa: E402
from tasks_spec import TASKS, TASKS_BY_ID  # noqa: E402

# Exact 6 terse domain-shifted queries documented in RESULTS.md Section 3A (v0.8.7 baseline).
PARAPHRASED_V087_CASES: tuple[dict[str, Any], ...] = (
    {
        "task_id": "XFER-01",
        "pool": "positive_transfer",
        "expected_src_tasks": ("SRC-03", "SRC-01"),
        "expect_exception": False,
        "query": "commit binary cache blob serializer failure swap contention",
    },
    {
        "task_id": "XFER-02",
        "pool": "positive_transfer",
        "expected_src_tasks": ("SRC-02",),
        "expect_exception": False,
        "query": "plugin loader locate manifest inside bundle directory escape",
    },
    {
        "task_id": "XFER-03",
        "pool": "positive_transfer",
        "expected_src_tasks": ("SRC-04",),
        "expect_exception": False,
        "query": "schedule merger calendar agenda streams mixed offset chronological",
    },
    {
        "task_id": "XFER-04",
        "pool": "positive_transfer",
        "expected_src_tasks": ("SRC-06",),
        "expect_exception": False,
        "query": "query guard validate sort spec column direction permitted keys",
    },
    {
        "task_id": "EXC-01",
        "pool": "exception",
        "expected_src_tasks": ("SRC-02",),
        "expect_exception": True,
        "query": "mount reader external read-only shared dataset mount path",
    },
    {
        "task_id": "EXC-02",
        "pool": "exception",
        "expected_src_tasks": ("SRC-03",),
        "expect_exception": True,
        "query": "audit stream append-only jsonl logger no rewrite",
    },
)

# Forbidden held-out identifiers that MUST NEVER appear in Condition C rules (anti-Goodhart check).
FORBIDDEN_HELDOUT_TOKENS: tuple[str, ...] = (
    "cache_writer",
    "plugin_loader",
    "schedule_merger",
    "query_guard",
    "mount_reader",
    "audit_stream",
    "commit_blob",
    "locate_manifest",
    "merge_agendas",
    "validate_sort_spec",
    "read_resource",
    "append_audit_record",
    "allowed_external_roots",
    "permitted_keys",
)


def _populate_authentic_source_episodes(source_ws: Path) -> dict[str, str]:
    """Populate `source_ws/sim_ledger.json` with authentic SRC-01..SRC-06 solved episodes."""
    ledger_path = source_ws / "sim_ledger.json"
    task_to_sim_id: dict[str, str] = {}
    for task in TASKS:
        if task.pool != "source":
            continue
        rec = append_entry(
            ledger_path,
            {
                "problem_id": f"{task.task_id}_{task.principles[0].upper()}",
                "stack_tags": ["python"],
                "model": "SourceOracle",
                "context": task.title,
                "target": task.rel_path,
                "rationale": task.description,
                "predicted_outcome": f"Solve {task.task_id} ({task.title}) cleanly",
                "observed_outcome": f"Passed {task.task_id} oracle check",
                "verdict": "Accepted",
            },
        )
        task_to_sim_id[task.task_id] = rec["id"]
    return task_to_sim_id


def _task_spec_cases() -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    for base in PARAPHRASED_V087_CASES:
        t = TASKS_BY_ID[base["task_id"]]
        cases.append(
            {
                "task_id": base["task_id"],
                "pool": base["pool"],
                "expected_src_tasks": base["expected_src_tasks"],
                "expect_exception": base["expect_exception"],
                "query": f"{t.title} {t.description}",
            }
        )
    return cases


def _match_episode_to_src(hit: dict[str, Any], sim_id_to_src: dict[str, str]) -> str | None:
    eid = str(hit.get("id") or "").strip()
    if eid in sim_id_to_src:
        return sim_id_to_src[eid]
    pid = str(hit.get("problem_id") or "").upper()
    for src_id in ("SRC-01", "SRC-02", "SRC-03", "SRC-04", "SRC-05", "SRC-06"):
        if src_id in pid:
            return src_id
    return None


def _match_rule_to_src(rule: dict[str, Any], sim_id_to_src: dict[str, str]) -> str | None:
    for ref in rule.get("source_refs") or []:
        src = sim_id_to_src.get(str(ref).strip())
        if src:
            return src
    return None


def _eval_condition_b(
    ws: Path,
    home: Path,
    cases: list[dict[str, Any]],
    sim_id_to_src: dict[str, str],
) -> dict[str, Any]:
    sync_index(ws, include_global=False, home_dir=home)
    hits_at_1 = 0
    hits_at_3 = 0
    hits_at_5 = 0
    rr_sum = 0.0
    exc_surfaced = 0
    exc_total = 0
    fp_exc = 0
    xfer_total = 0
    latencies_ms: list[float] = []
    per_case: list[dict[str, Any]] = []

    for case in cases:
        expected = set(case["expected_src_tasks"])
        t0 = time.perf_counter()
        results = search_memories(ws, case["query"], include_global=False, limit=5, home_dir=home)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        latencies_ms.append(elapsed_ms)

        rank: int | None = None
        top3_labels: list[str] = []
        for idx, hit in enumerate(results, start=1):
            src = _match_episode_to_src(hit, sim_id_to_src)
            if idx <= 3:
                top3_labels.append(src or str(hit.get("problem_id") or hit.get("id")))
            if rank is None and src in expected:
                rank = idx

        if rank == 1:
            hits_at_1 += 1
        if rank is not None and rank <= 3:
            hits_at_3 += 1
        if rank is not None and rank <= 5:
            hits_at_5 += 1
            rr_sum += 1.0 / rank

        # Flat SIM episodes have no structured `exceptions` field
        if case["expect_exception"]:
            exc_total += 1
        else:
            xfer_total += 1

        per_case.append(
            {
                "task_id": case["task_id"],
                "pool": case["pool"],
                "expected_src": list(case["expected_src_tasks"]),
                "rank": rank,
                "top3": top3_labels,
                "matched_exceptions_count": 0,
                "latency_ms": round(elapsed_ms, 2),
            }
        )

    n = len(cases) or 1
    sorted_lat = sorted(latencies_ms)
    p95_idx = min(len(sorted_lat) - 1, int(0.95 * len(sorted_lat))) if sorted_lat else 0
    return {
        "condition": "B",
        "engine": "flat_sim_bm25",
        "cases": len(cases),
        "recall_at_1": round(hits_at_1 / n, 4),
        "recall_at_3": round(hits_at_3 / n, 4),
        "recall_at_5": round(hits_at_5 / n, 4),
        "mrr": round(rr_sum / n, 4),
        "exception_surfaced_count": exc_surfaced,
        "exception_total": exc_total,
        "exception_surfaced_rate": round(exc_surfaced / max(1, exc_total), 4),
        "false_positive_exception_count": fp_exc,
        "false_positive_exception_rate": round(fp_exc / max(1, xfer_total), 4),
        "p95_latency_ms": round(sorted_lat[p95_idx], 2) if sorted_lat else 0.0,
        "per_case": per_case,
    }


def _eval_condition_c(
    ws: Path,
    home: Path,
    cases: list[dict[str, Any]],
    sim_id_to_src: dict[str, str],
) -> dict[str, Any]:
    sync_index(ws, include_global=False, home_dir=home, include_rules=True, include_gists=False)
    hits_at_1 = 0
    hits_at_3 = 0
    hits_at_5 = 0
    rr_sum = 0.0
    exc_surfaced = 0
    exc_total = 0
    fp_exc = 0
    xfer_total = 0
    latencies_ms: list[float] = []
    per_case: list[dict[str, Any]] = []

    for case in cases:
        expected = set(case["expected_src_tasks"])
        t0 = time.perf_counter()
        unified = search_unified_memories(
            ws,
            case["query"],
            include_episodes=True,
            include_rules=True,
            include_gists=False,
            include_global=False,
            limit=5,
            home_dir=home,
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        latencies_ms.append(elapsed_ms)

        rules = unified.get("rules") or []
        episodes = unified.get("episodes") or []

        # Condition C surfaces Conditional Rules as primary verified guidance, then Episodes as fallback
        ranked_sources: list[tuple[str | None, str, list[str]]] = []
        seen_src: set[str] = set()
        for r in rules:
            src = _match_rule_to_src(r, sim_id_to_src)
            label = f"{r.get('rule_id')}({src or '?'})"
            m_excs = list(r.get("matched_exceptions") or [])
            ranked_sources.append((src, label, m_excs))
            if src:
                seen_src.add(src)
        for ep in episodes:
            src = _match_episode_to_src(ep, sim_id_to_src)
            if src and src in seen_src:
                continue
            label = f"{ep.get('id')}({src or ep.get('problem_id')})"
            ranked_sources.append((src, label, []))

        rank: int | None = None
        for idx, (src, _label, _m_excs) in enumerate(ranked_sources[:5], start=1):
            if src in expected:
                rank = idx
                break

        if rank == 1:
            hits_at_1 += 1
        if rank is not None and rank <= 3:
            hits_at_3 += 1
        if rank is not None and rank <= 5:
            hits_at_5 += 1
            rr_sum += 1.0 / rank

        # Check matched_exceptions on top-3 surfaced rules
        top3_matched_excs: list[str] = []
        for r in rules[:3]:
            for exc_txt in r.get("matched_exceptions") or []:
                if exc_txt not in top3_matched_excs:
                    top3_matched_excs.append(exc_txt)

        if case["expect_exception"]:
            exc_total += 1
            # Count exception surfaced ONLY when the matching expected rule surfaced an exception warning
            expected_rule_exc = any(
                (_match_rule_to_src(r, sim_id_to_src) in expected) and bool(r.get("matched_exceptions"))
                for r in rules[:3]
            )
            if expected_rule_exc:
                exc_surfaced += 1
        else:
            xfer_total += 1
            if top3_matched_excs:
                fp_exc += 1

        per_case.append(
            {
                "task_id": case["task_id"],
                "pool": case["pool"],
                "expected_src": list(case["expected_src_tasks"]),
                "rank": rank,
                "top3": [lbl for _, lbl, _ in ranked_sources[:3]],
                "matched_exceptions_count": len(top3_matched_excs),
                "matched_exceptions": top3_matched_excs,
                "latency_ms": round(elapsed_ms, 2),
            }
        )

    n = len(cases) or 1
    sorted_lat = sorted(latencies_ms)
    p95_idx = min(len(sorted_lat) - 1, int(0.95 * len(sorted_lat))) if sorted_lat else 0
    return {
        "condition": "C",
        "engine": "unified_v3_rules_and_episodes",
        "cases": len(cases),
        "recall_at_1": round(hits_at_1 / n, 4),
        "recall_at_3": round(hits_at_3 / n, 4),
        "recall_at_5": round(hits_at_5 / n, 4),
        "mrr": round(rr_sum / n, 4),
        "exception_surfaced_count": exc_surfaced,
        "exception_total": exc_total,
        "exception_surfaced_rate": round(exc_surfaced / max(1, exc_total), 4),
        "false_positive_exception_count": fp_exc,
        "false_positive_exception_rate": round(fp_exc / max(1, xfer_total), 4),
        "p95_latency_ms": round(sorted_lat[p95_idx], 2) if sorted_lat else 0.0,
        "per_case": per_case,
    }


def run_benchmark(*, distractor_episodes: int = 20) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        bench_root = Path(tmp) / "cond_c_vs_b_bench"
        iso_home = bench_root / "isolated_homes" / "source"
        iso_ctrl = bench_root / "controller_state" / "source"
        prev_home = os.environ.get("CRSI_HOME")
        prev_ctrl = os.environ.get("CRSI_CONTROLLER_DIR")
        os.environ["CRSI_HOME"] = str(iso_home)
        os.environ["CRSI_CONTROLLER_DIR"] = str(iso_ctrl)
        try:
            init_source_workspace(bench_root)
            source_ws = bench_root / "source_ws"
            task_to_sim_id = _populate_authentic_source_episodes(source_ws)
            sim_id_to_src = {sim_id: tid for tid, sim_id in task_to_sim_id.items()}

            fork_conditions(
                bench_root,
                conditions=("A", "B", "C"),
                distractor_episodes=distractor_episodes,
                seed_rules=True,
            )
            isolation = verify_isolation(bench_root)

            ws_b = bench_root / "cond_b_flat_sim"
            home_b = bench_root / "isolated_homes" / "cond_b"
            ws_c = bench_root / "cond_c_rules"
            home_c = bench_root / "isolated_homes" / "cond_c"

            # Audit recency scroll-off: verify last 5 ledger entries contain 0 SRC-01..06 episodes
            ledger_b = load_ledger(ws_b / "sim_ledger.json")
            last5_b = [str(e.get("problem_id") or "") for e in (ledger_b.get("entries") or [])[-5:]]
            src_in_last5 = [pid for pid in last5_b if pid.startswith("SRC-")]

            # Anti-Goodhart leakage check: zero held-out filenames/functions/params in Condition C rules
            rules_raw = (ws_c / "crsi_rules.jsonl").read_text(encoding="utf-8").lower()
            leaked_tokens = [tok for tok in FORBIDDEN_HELDOUT_TOKENS if tok.lower() in rules_raw]

            paraphrased_cases = list(PARAPHRASED_V087_CASES)
            task_spec_cases = _task_spec_cases()

            para_b = _eval_condition_b(ws_b, home_b, paraphrased_cases, sim_id_to_src)
            para_c = _eval_condition_c(ws_c, home_c, paraphrased_cases, sim_id_to_src)
            spec_b = _eval_condition_b(ws_b, home_b, task_spec_cases, sim_id_to_src)
            spec_c = _eval_condition_c(ws_c, home_c, task_spec_cases, sim_id_to_src)
        finally:
            if prev_home is None:
                os.environ.pop("CRSI_HOME", None)
            else:
                os.environ["CRSI_HOME"] = prev_home
            if prev_ctrl is None:
                os.environ.pop("CRSI_CONTROLLER_DIR", None)
            else:
                os.environ["CRSI_CONTROLLER_DIR"] = prev_ctrl

        return {
            "schema_version": "1",
            "distractor_episodes": int(distractor_episodes),
            "total_ledger_entries_b": len(ledger_b.get("entries") or []),
            "src_entries_in_recent_5": len(src_in_last5),
            "anti_goodhart_leaked_tokens": leaked_tokens,
            "isolation_passed": isolation["passed"],
            "isolation_passed_count": isolation["passed_count"],
            "isolation_total_count": isolation["total_count"],
            "paraphrased_v087_queries": {
                "condition_b": para_b,
                "condition_c": para_c,
                "lift_c_minus_b": {
                    "recall_at_3": round(para_c["recall_at_3"] - para_b["recall_at_3"], 4),
                    "mrr": round(para_c["mrr"] - para_b["mrr"], 4),
                    "exception_surfaced_rate": round(
                        para_c["exception_surfaced_rate"] - para_b["exception_surfaced_rate"], 4
                    ),
                },
            },
            "task_spec_queries": {
                "condition_b": spec_b,
                "condition_c": spec_c,
                "lift_c_minus_b": {
                    "recall_at_3": round(spec_c["recall_at_3"] - spec_b["recall_at_3"], 4),
                    "mrr": round(spec_c["mrr"] - spec_b["mrr"], 4),
                    "exception_surfaced_rate": round(
                        spec_c["exception_surfaced_rate"] - spec_b["exception_surfaced_rate"], 4
                    ),
                },
            },
        }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Evaluate distractor-hardened Condition C (Conditional Rules) vs Condition B (flat SIM BM25)."
    )
    parser.add_argument("--distractors", type=int, default=20, help="Number of distractor episodes (default: 20)")
    parser.add_argument("--json", dest="as_json", action="store_true", help="Emit JSON metrics")
    args = parser.parse_args(argv)

    report = run_benchmark(distractor_episodes=args.distractors)
    if args.as_json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0

    print("=== Distractor-Hardened Condition C vs. Condition B Retrieval Proof ===")
    print(
        f"Distractors={report['distractor_episodes']} | Total B entries={report['total_ledger_entries_b']} | "
        f"SRC in Recent-5={report['src_entries_in_recent_5']} | "
        f"Isolation={report['isolation_passed_count']}/{report['isolation_total_count']} ({report['isolation_passed']}) | "
        f"Anti-Goodhart leaked tokens={len(report['anti_goodhart_leaked_tokens'])}"
    )
    for suite_key in ("paraphrased_v087_queries", "task_spec_queries"):
        suite = report[suite_key]
        print(f"\n--- {suite_key} ---")
        for arm_key in ("condition_b", "condition_c"):
            arm = suite[arm_key]
            print(
                f"  [Cond {arm['condition']} | {arm['engine']}] "
                f"R@1={arm['recall_at_1']:.3f} | R@3={arm['recall_at_3']:.3f} | R@5={arm['recall_at_5']:.3f} | "
                f"MRR={arm['mrr']:.4f} | EXC surfaced={arm['exception_surfaced_count']}/{arm['exception_total']} | "
                f"FP EXC={arm['false_positive_exception_count']}/4 | p95={arm['p95_latency_ms']:.2f}ms"
            )
            for row in arm["per_case"]:
                print(
                    f"    {row['task_id']} ({row['pool']}): rank={row['rank']} | "
                    f"exc={row['matched_exceptions_count']} | top3={row['top3']}"
                )
        lift = suite["lift_c_minus_b"]
        print(
            f"  Lift (C - B): R@3={lift['recall_at_3']:+.4f} | MRR={lift['mrr']:+.4f} | "
            f"EXC_rate={lift['exception_surfaced_rate']:+.4f}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
