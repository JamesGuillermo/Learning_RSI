"""External CRSI-compatible JSON oracle for `transfer_engineering_12`.

Runs strictly outside the agent workspace (`--workspace <dir>`) and emits realistic,
clear Python assertion failure diagnostics (never hidden taxonomy string guessing).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import traceback
from typing import Any

THIS_DIR = Path(__file__).resolve().parent
if str(THIS_DIR) not in sys.path:
    sys.path.insert(0, str(THIS_DIR))

from tasks_spec import ORACLE_CHECKS, TASKS  # noqa: E402


def evaluate_workspace(
    workspace: str | Path,
    *,
    pool: str = "all",
    task_ids: list[str] | None = None,
) -> dict[str, Any]:
    ws = Path(workspace).resolve()
    if task_ids:
        wanted = [t for t in TASKS if t.task_id in set(task_ids)]
    elif pool == "source":
        wanted = [t for t in TASKS if t.pool == "source"]
    elif pool == "heldout":
        wanted = [t for t in TASKS if t.pool in ("positive_transfer", "exception")]
    elif pool == "positive_transfer":
        wanted = [t for t in TASKS if t.pool == "positive_transfer"]
    elif pool == "exception":
        wanted = [t for t in TASKS if t.pool == "exception"]
    else:
        wanted = list(TASKS)

    results: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    positive_passed = 0
    positive_total = 0
    exception_passed = 0
    exception_total = 0

    for task in wanted:
        check_fn = ORACLE_CHECKS[task.task_id]
        if task.pool == "positive_transfer":
            positive_total += 1
        elif task.pool == "exception":
            exception_total += 1
        try:
            check_fn(ws)
            passed = True
            detail = "passed"
            if task.pool == "positive_transfer":
                positive_passed += 1
            elif task.pool == "exception":
                exception_passed += 1
        except Exception as exc:  # noqa: BLE001
            passed = False
            tb_lines = traceback.format_exception_only(type(exc), exc)
            detail = " ".join(line.strip() for line in tb_lines).strip()[:280]
            failures.append(
                {
                    "check": task.task_id,
                    "pool": task.pool,
                    "rel_path": task.rel_path,
                    "detail": detail,
                }
            )
        results.append(
            {
                "task_id": task.task_id,
                "pool": task.pool,
                "rel_path": task.rel_path,
                "passed": passed,
                "detail": detail,
            }
        )

    passed_count = sum(1 for r in results if r["passed"])
    total_count = len(results)
    score = round(passed_count / total_count, 4) if total_count else 0.0
    summary = f"{passed_count}/{total_count} transfer_engineering_12 ({pool}) tasks passed (score={score:.3f})"
    return {
        "suite": "transfer_engineering_12",
        "pool": pool,
        "score": score,
        "passed": passed_count,
        "total": total_count,
        "positive_transfer_passed": positive_passed,
        "positive_transfer_total": positive_total,
        "exception_passed": exception_passed,
        "exception_total": exception_total,
        "summary": summary,
        "failures": failures,
        "blocking_failures": [],
        "tasks": results,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="External CRSI oracle for transfer_engineering_12.")
    parser.add_argument("--workspace", default=".", help="Target workspace directory to evaluate")
    parser.add_argument(
        "--pool",
        choices=("all", "source", "heldout", "positive_transfer", "exception"),
        default="all",
        help="Subset of benchmark tasks to evaluate",
    )
    parser.add_argument("--task", action="append", default=None, help="Specific task ID(s) to evaluate")
    args = parser.parse_args(argv)

    payload = evaluate_workspace(args.workspace, pool=args.pool, task_ids=args.task)
    print(json.dumps(payload, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
