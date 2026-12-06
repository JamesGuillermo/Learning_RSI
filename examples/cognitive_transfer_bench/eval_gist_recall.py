"""Offline cross-domain Generalized Gist recall evaluator (6-gist clean vs 66-gist stressed).

Measures zero-dependency `crsi_kit.gist_store.recall_gists()` honestly on:
  1. Clean 6-gist fixture (`gist_recall_6.json`), and
  2. Stressed 66-gist fixture (`gist_recall_6.json` buried inside 60 realistic multi-domain
     distractors from `gist_recall_stress_60.json`),

reporting exact Recall@1, Recall@3, Recall@5, MRR, per-case top-3 hits, and p95 latency (ms)
inside isolated temporary `CRSI_HOME` directories (zero pollution of host `~/.crsi/`).

Usage:
    python examples/cognitive_transfer_bench/eval_gist_recall.py
    python examples/cognitive_transfer_bench/eval_gist_recall.py --json
"""

from __future__ import annotations

import argparse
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

from crsi_kit.gist_store import add_gist, recall_gists  # noqa: E402


def _eval_arm(
    cases: list[dict[str, Any]],
    distractors: list[dict[str, Any]],
    *,
    arm_name: str,
) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        home = Path(tmp) / "home"
        home.mkdir(parents=True, exist_ok=True)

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

        hits_at_1 = 0
        hits_at_3 = 0
        hits_at_5 = 0
        rr_sum = 0.0
        latencies_ms: list[float] = []
        per_case: list[dict[str, Any]] = []

        for case in cases:
            expected = [id_map[gid] for gid in case["expected_gist_ids"]]
            t0 = time.perf_counter()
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

        n = len(cases) or 1
        sorted_lat = sorted(latencies_ms)
        p95_idx = min(len(sorted_lat) - 1, int(0.95 * len(sorted_lat))) if sorted_lat else 0
        return {
            "arm": arm_name,
            "total_gists": len(distractors) + len(cases),
            "cases": len(cases),
            "recall_at_1": round(hits_at_1 / n, 4),
            "recall_at_3": round(hits_at_3 / n, 4),
            "recall_at_5": round(hits_at_5 / n, 4),
            "mrr": round(rr_sum / n, 4),
            "p95_latency_ms": round(sorted_lat[p95_idx], 2) if sorted_lat else 0.0,
            "per_case": per_case,
        }


def run_benchmark() -> dict[str, Any]:
    clean_fixture = json.loads((BENCH_DIR / "gist_recall_6.json").read_text(encoding="utf-8"))
    stress_fixture = json.loads((BENCH_DIR / "gist_recall_stress_60.json").read_text(encoding="utf-8"))
    cases = clean_fixture["cases"]
    distractors = stress_fixture["distractors"]
    return {
        "schema_version": "1",
        "clean_6": _eval_arm(cases, [], arm_name="clean_6"),
        "stressed_66": _eval_arm(cases, distractors, arm_name="stressed_66"),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate cross-domain Generalized Gist recall (6 vs 66 gists).")
    parser.add_argument("--json", dest="as_json", action="store_true", help="Emit JSON metrics")
    args = parser.parse_args(argv)

    report = run_benchmark()
    if args.as_json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0

    print("=== Cross-Domain Generalized Gist Recall Baseline ===")
    for key in ("clean_6", "stressed_66"):
        arm = report[key]
        print(
            f"\n[{arm['arm']}] total_gists={arm['total_gists']} | "
            f"R@1={arm['recall_at_1']:.3f} | R@3={arm['recall_at_3']:.3f} | "
            f"R@5={arm['recall_at_5']:.3f} | MRR={arm['mrr']:.4f} | p95={arm['p95_latency_ms']:.2f}ms"
        )
        for row in arm["per_case"]:
            print(f"  {row['case_id']} ({row['domain_pair']}): rank={row['rank']} | top3={row['top3']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
