"""Offline cross-domain Generalized Gist recall evaluator (clean_6 vs stressed_66, Gist vs Raw Verbatim).

Measures zero-dependency `crsi_kit.gist_store.recall_gists()` AND the Schema v3
`crsi_kit.memory_index.search_unified_memories()` index honestly on:
  1. Clean 6-doc fixture (`gist_recall_6.json`), comparing:
     - `clean_6`: compressed generalized gists (`<=400` chars + abstract `concept_tags` + `open_question`) via `recall_gists()`
     - `clean_6_verbatim`: full untruncated `raw_chat_excerpt` (no curated tags/open_question) via the same BM25 scorer
     - `clean_6_unified_sqlite`: compressed generalized gists queried through SQLite Schema v3 FTS5 unified index
  2. Stressed 66-doc fixture (`gist_recall_6.json` buried inside 60 realistic multi-domain
     distractors from `gist_recall_stress_60.json`), comparing:
     - `stressed_66`: compressed generalized gists via `recall_gists()`
     - `stressed_66_verbatim`: raw verbatim excerpts buried in the same 60 untagged background notes
     - `stressed_66_unified_sqlite`: compressed generalized gists queried through SQLite Schema v3 FTS5 unified index

Reports exact Recall@1, Recall@3, Recall@5, MRR, average document length (chars),
per-case top-3 hits, and p95 latency (ms) inside isolated temporary `CRSI_HOME`
directories (zero pollution of host `~/.crsi/`).

Usage:
    python examples/cognitive_transfer_bench/eval_gist_recall.py
    python examples/cognitive_transfer_bench/eval_gist_recall.py --json
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import tempfile
import time
from typing import Any

BENCH_DIR = Path(__file__).resolve().parent
REPO_ROOT = BENCH_DIR.parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from crsi_kit.gist_store import _score_gist_candidates, add_gist, recall_gists  # noqa: E402
from crsi_kit.memory_index import search_unified_memories, sync_index  # noqa: E402
from crsi_kit.sim_store import init_ledger  # noqa: E402

FIXED_NOW = datetime(2026, 12, 6, 12, 0, 0, tzinfo=timezone.utc)


def _doc_char_length(summary: str, concept_tags: list[str] | None = None, open_question: str | None = None) -> int:
    parts = [summary.strip()]
    if concept_tags:
        parts.append(" ".join(str(t) for t in concept_tags))
    if open_question:
        parts.append(str(open_question).strip())
    return len(" ".join(p for p in parts if p))


def _summarize_metrics(
    *,
    arm_name: str,
    representation: str,
    engine: str,
    total_docs: int,
    avg_target_summary_chars: float,
    avg_target_doc_chars: float,
    cases_count: int,
    hits_at_1: int,
    hits_at_3: int,
    hits_at_5: int,
    rr_sum: float,
    latencies_ms: list[float],
    per_case: list[dict[str, Any]],
) -> dict[str, Any]:
    n = cases_count or 1
    sorted_lat = sorted(latencies_ms)
    p95_idx = min(len(sorted_lat) - 1, int(0.95 * len(sorted_lat))) if sorted_lat else 0
    return {
        "arm": arm_name,
        "representation": representation,
        "engine": engine,
        "total_gists": total_docs,
        "cases": cases_count,
        "recall_at_1": round(hits_at_1 / n, 4),
        "recall_at_3": round(hits_at_3 / n, 4),
        "recall_at_5": round(hits_at_5 / n, 4),
        "mrr": round(rr_sum / n, 4),
        "avg_target_summary_chars": round(avg_target_summary_chars, 1),
        "avg_target_doc_chars": round(avg_target_doc_chars, 1),
        "p95_latency_ms": round(sorted_lat[p95_idx], 2) if sorted_lat else 0.0,
        "per_case": per_case,
    }


def _eval_arm(
    cases: list[dict[str, Any]],
    distractors: list[dict[str, Any]],
    *,
    arm_name: str,
    use_unified_sqlite: bool = False,
) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        root = Path(tmp)
        home = root / "home"
        home.mkdir(parents=True, exist_ok=True)
        proj = root / "proj"

        # Load distractors first so target gists do not benefit from ID-order bias
        for item in distractors:
            add_gist(
                kind=item["kind"],
                summary=item["summary"],
                concept_tags=item.get("concept_tags") or [],
                open_question=item.get("open_question"),
                epistemic_status=item.get("epistemic_status") or "grounded_note",
                source_mode="manual",
                home_dir=home,
            )

        id_map: dict[str, str] = {}
        target_summary_lens: list[int] = []
        target_doc_lens: list[int] = []
        for case in cases:
            cg = case["compressed_gist"]
            rec = add_gist(
                kind=cg["kind"],
                summary=cg["summary"],
                concept_tags=cg.get("concept_tags") or [],
                open_question=cg.get("open_question"),
                epistemic_status=cg.get("epistemic_status") or "grounded_note",
                source_mode="chat_distill",
                home_dir=home,
            )
            id_map[cg["gist_id"]] = rec["gist_id"]
            target_summary_lens.append(len(cg["summary"]))
            target_doc_lens.append(
                _doc_char_length(cg["summary"], cg.get("concept_tags") or [], cg.get("open_question"))
            )

        engine_used = "gist_store.recall_gists"
        if use_unified_sqlite:
            proj.mkdir(parents=True, exist_ok=True)
            init_ledger(proj, project_name="GistEvalProj", stacks=["python"])
            # Warm the Schema v3 SQLite index before timing steady-state queries
            sync_index(proj, include_global=True, home_dir=home, include_rules=True, include_gists=True)
            engine_used = "memory_index.search_unified_memories(v3)"

        hits_at_1 = 0
        hits_at_3 = 0
        hits_at_5 = 0
        rr_sum = 0.0
        latencies_ms: list[float] = []
        per_case: list[dict[str, Any]] = []

        for case in cases:
            expected = [id_map[gid] for gid in case["expected_gist_ids"]]
            t0 = time.perf_counter()
            if use_unified_sqlite:
                res = search_unified_memories(
                    proj,
                    case["later_query"],
                    include_episodes=False,
                    include_rules=False,
                    include_gists=True,
                    include_global=True,
                    limit=5,
                    home_dir=home,
                )
                top5 = res.get("gists") or []
            else:
                top5 = recall_gists(case["later_query"], limit=5, home_dir=home)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            latencies_ms.append(elapsed_ms)

            top5_ids = [r["gist_id"] for r in top5]
            rank: int | None = None
            for idx, gid in enumerate(top5_ids, start=1):
                if gid in expected:
                    rank = idx
                    break
            if rank == 1:
                hits_at_1 += 1
            if rank is not None and rank <= 3:
                hits_at_3 += 1
            if rank is not None and rank <= 5:
                hits_at_5 += 1
                rr_sum += 1.0 / rank

            per_case.append(
                {
                    "case_id": case["case_id"],
                    "domain_pair": f"{case['domain_origin']} -> {case['domain_target']}",
                    "expected": expected,
                    "rank": rank,
                    "top3": [(r["gist_id"], round(float(r.get("relevance") or 0.0), 4)) for r in top5[:3]],
                    "latency_ms": round(elapsed_ms, 2),
                }
            )

        return _summarize_metrics(
            arm_name=arm_name,
            representation="compressed_gist",
            engine=engine_used,
            total_docs=len(distractors) + len(cases),
            avg_target_summary_chars=sum(target_summary_lens) / max(1, len(target_summary_lens)),
            avg_target_doc_chars=sum(target_doc_lens) / max(1, len(target_doc_lens)),
            cases_count=len(cases),
            hits_at_1=hits_at_1,
            hits_at_3=hits_at_3,
            hits_at_5=hits_at_5,
            rr_sum=rr_sum,
            latencies_ms=latencies_ms,
            per_case=per_case,
        )


def _eval_raw_verbatim_arm(
    cases: list[dict[str, Any]],
    distractors: list[dict[str, Any]],
    *,
    arm_name: str,
) -> dict[str, Any]:
    """Apples-to-apples raw verbatim baseline (untruncated raw_chat_excerpt, zero curated tags/open_question).

    Uses the exact same `_score_gist_candidates()` BM25 scorer without invoking `add_gist()`'s
    `<=400`-char anti-transcript guard so raw chat excerpts are evaluated untruncated.
    Distractors in the verbatim arm also omit `concept_tags` and `open_question` so background
    items do not receive an unfair tag-field advantage over raw targets.
    """
    iso_now = FIXED_NOW.isoformat()
    docs: list[dict[str, Any]] = []

    for idx, item in enumerate(distractors, start=1):
        docs.append(
            {
                "gist_id": f"RAW-DIST-{idx:04d}",
                "kind": item.get("kind") or "research_note",
                "summary": str(item.get("summary") or ""),
                "concept_tags": [],
                "open_question": None,
                "epistemic_status": "grounded_note",
                "recurrence_count": 1,
                "created_at": iso_now,
                "last_reinforced_at": iso_now,
                "status": "active",
            }
        )

    id_map: dict[str, str] = {}
    target_lens: list[int] = []
    for idx, case in enumerate(cases, start=1):
        raw_id = f"RAW-TGT-{idx:04d}"
        raw_text = str(case["raw_chat_excerpt"])
        id_map[case["compressed_gist"]["gist_id"]] = raw_id
        target_lens.append(len(raw_text))
        docs.append(
            {
                "gist_id": raw_id,
                "kind": case["compressed_gist"].get("kind") or "research_note",
                "summary": raw_text,
                "concept_tags": [],
                "open_question": None,
                "epistemic_status": "grounded_note",
                "recurrence_count": 1,
                "created_at": iso_now,
                "last_reinforced_at": iso_now,
                "status": "active",
            }
        )

    hits_at_1 = 0
    hits_at_3 = 0
    hits_at_5 = 0
    rr_sum = 0.0
    latencies_ms: list[float] = []
    per_case: list[dict[str, Any]] = []

    for case in cases:
        expected = [id_map[gid] for gid in case["expected_gist_ids"]]
        t0 = time.perf_counter()
        top5 = _score_gist_candidates(docs, case["later_query"], limit=5, now=FIXED_NOW)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        latencies_ms.append(elapsed_ms)

        top5_ids = [r["gist_id"] for r in top5]
        rank: int | None = None
        for idx, gid in enumerate(top5_ids, start=1):
            if gid in expected:
                rank = idx
                break
        if rank == 1:
            hits_at_1 += 1
        if rank is not None and rank <= 3:
            hits_at_3 += 1
        if rank is not None and rank <= 5:
            hits_at_5 += 1
            rr_sum += 1.0 / rank

        per_case.append(
            {
                "case_id": case["case_id"],
                "domain_pair": f"{case['domain_origin']} -> {case['domain_target']}",
                "expected": expected,
                "rank": rank,
                "top3": [(r["gist_id"], round(float(r.get("relevance") or 0.0), 4)) for r in top5[:3]],
                "latency_ms": round(elapsed_ms, 2),
            }
        )

    avg_len = sum(target_lens) / max(1, len(target_lens))
    return _summarize_metrics(
        arm_name=arm_name,
        representation="raw_verbatim",
        engine="gist_store._score_gist_candidates",
        total_docs=len(docs),
        avg_target_summary_chars=avg_len,
        avg_target_doc_chars=avg_len,
        cases_count=len(cases),
        hits_at_1=hits_at_1,
        hits_at_3=hits_at_3,
        hits_at_5=hits_at_5,
        rr_sum=rr_sum,
        latencies_ms=latencies_ms,
        per_case=per_case,
    )


def run_benchmark() -> dict[str, Any]:
    clean_fixture = json.loads((BENCH_DIR / "gist_recall_6.json").read_text(encoding="utf-8"))
    stress_fixture = json.loads((BENCH_DIR / "gist_recall_stress_60.json").read_text(encoding="utf-8"))
    cases = clean_fixture["cases"]
    distractors = stress_fixture["distractors"]

    clean_6 = _eval_arm(cases, [], arm_name="clean_6", use_unified_sqlite=False)
    clean_6_verbatim = _eval_raw_verbatim_arm(cases, [], arm_name="clean_6_verbatim")
    clean_6_unified = _eval_arm(cases, [], arm_name="clean_6_unified_sqlite", use_unified_sqlite=True)

    stressed_66 = _eval_arm(cases, distractors, arm_name="stressed_66", use_unified_sqlite=False)
    stressed_66_verbatim = _eval_raw_verbatim_arm(cases, distractors, arm_name="stressed_66_verbatim")
    stressed_66_unified = _eval_arm(cases, distractors, arm_name="stressed_66_unified_sqlite", use_unified_sqlite=True)

    return {
        "schema_version": "2",
        "clean_6": clean_6,
        "clean_6_verbatim": clean_6_verbatim,
        "clean_6_unified_sqlite": clean_6_unified,
        "stressed_66": stressed_66,
        "stressed_66_verbatim": stressed_66_verbatim,
        "stressed_66_unified_sqlite": stressed_66_unified,
        "comparisons": {
            "clean_6_gist_minus_verbatim_r3": round(clean_6["recall_at_3"] - clean_6_verbatim["recall_at_3"], 4),
            "clean_6_gist_minus_verbatim_mrr": round(clean_6["mrr"] - clean_6_verbatim["mrr"], 4),
            "stressed_66_gist_minus_verbatim_r3": round(stressed_66["recall_at_3"] - stressed_66_verbatim["recall_at_3"], 4),
            "stressed_66_gist_minus_verbatim_mrr": round(stressed_66["mrr"] - stressed_66_verbatim["mrr"], 4),
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Evaluate cross-domain Generalized Gist vs Raw Verbatim recall (clean_6 & stressed_66)."
    )
    parser.add_argument("--json", dest="as_json", action="store_true", help="Emit JSON metrics")
    args = parser.parse_args(argv)

    report = run_benchmark()
    if args.as_json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0

    print("=== Cross-Domain Generalized Gist vs. Raw Verbatim Recall ===")
    for key in (
        "clean_6_verbatim",
        "clean_6",
        "clean_6_unified_sqlite",
        "stressed_66_verbatim",
        "stressed_66",
        "stressed_66_unified_sqlite",
    ):
        arm = report[key]
        print(
            f"\n[{arm['arm']}] ({arm['representation']} | {arm['engine']}) "
            f"docs={arm['total_gists']} | avg_summary={arm['avg_target_summary_chars']:.0f}ch "
            f"(doc={arm['avg_target_doc_chars']:.0f}ch) | "
            f"R@1={arm['recall_at_1']:.3f} | R@3={arm['recall_at_3']:.3f} | "
            f"R@5={arm['recall_at_5']:.3f} | MRR={arm['mrr']:.4f} | p95={arm['p95_latency_ms']:.2f}ms"
        )
        for row in arm["per_case"]:
            print(f"  {row['case_id']} ({row['domain_pair']}): rank={row['rank']} | top3={row['top3']}")
    cmp = report["comparisons"]
    print(
        f"\nSummary lift (Gist - Raw Verbatim): "
        f"clean_6 R@3={cmp['clean_6_gist_minus_verbatim_r3']:+.4f}, MRR={cmp['clean_6_gist_minus_verbatim_mrr']:+.4f} | "
        f"stressed_66 R@3={cmp['stressed_66_gist_minus_verbatim_r3']:+.4f}, MRR={cmp['stressed_66_gist_minus_verbatim_mrr']:+.4f}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
