"""Record and summarize live human-run cross-model CRSI+SIM transfer trials.

Zero-dependency CLI helper for logging Arms A / B / C runs with all 8 quantitative metrics:
1. task success (`tasks_solved` / `tasks_total`)
2. input/output token counts (`input_tokens`, `output_tokens`)
3. cycle attempts (`attempts`)
4. validation wall-clock time (`validation_seconds`)
5. repeated rejected approaches (`repeat_rejections`)
6. unreverted regressions (`regressions`)
7. estimated cost & cost per verified change (`estimated_cost_usd`)
8. counterbalanced arm ordering (`arm_order`: `B_first` vs `C_first`)
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
from statistics import median
from typing import Any

DEFAULT_LOG_PATH = Path(__file__).resolve().parent / "trial_runs.jsonl"


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def record_trial_run(
    log_path: str | Path,
    *,
    arm: str,
    model: str,
    sim_used: bool,
    tasks_solved: int,
    tasks_total: int,
    attempts: int,
    input_tokens: int = 0,
    output_tokens: int = 0,
    validation_seconds: float = 0.0,
    repeat_rejections: int = 0,
    regressions: int = 0,
    estimated_cost_usd: float | None = None,
    arm_order: str = "B_first",
    notes: str = "",
) -> dict[str, Any]:
    """Append one live trial arm record to a JSONL log and return the stored dict."""
    norm_arm = str(arm).strip().upper()
    if norm_arm not in ("A", "B", "C"):
        raise ValueError(f"arm must be A, B, or C (got '{arm}')")
    if tasks_total <= 0 or tasks_solved < 0 or tasks_solved > tasks_total:
        raise ValueError("tasks_solved must be between 0 and tasks_total (> 0)")
    if attempts < 0:
        raise ValueError("attempts must be >= 0")
    for name, val in (
        ("input_tokens", input_tokens),
        ("output_tokens", output_tokens),
        ("repeat_rejections", repeat_rejections),
        ("regressions", regressions),
    ):
        if int(val) < 0:
            raise ValueError(f"{name} must be >= 0 (got {val})")
    if not math.isfinite(float(validation_seconds)) or float(validation_seconds) < 0.0:
        raise ValueError(f"validation_seconds must be a finite number >= 0 (got {validation_seconds})")
    if estimated_cost_usd is not None and (
        not math.isfinite(float(estimated_cost_usd)) or float(estimated_cost_usd) < 0.0
    ):
        raise ValueError(f"estimated_cost_usd must be a finite number >= 0 (got {estimated_cost_usd})")

    cost_per_verified = (
        round(float(estimated_cost_usd) / tasks_solved, 4)
        if (estimated_cost_usd is not None and tasks_solved > 0)
        else None
    )
    record: dict[str, Any] = {
        "timestamp": _now_iso(),
        "arm": norm_arm,
        "model": str(model).strip(),
        "sim_used": bool(sim_used),
        "arm_order": str(arm_order).strip(),
        "tasks_solved": int(tasks_solved),
        "tasks_total": int(tasks_total),
        "success_rate": round(tasks_solved / tasks_total, 4),
        "input_tokens": int(input_tokens),
        "output_tokens": int(output_tokens),
        "total_tokens": int(input_tokens) + int(output_tokens),
        "attempts": int(attempts),
        "validation_seconds": round(float(validation_seconds), 2),
        "repeat_rejections": int(repeat_rejections),
        "regressions": int(regressions),
        "estimated_cost_usd": round(float(estimated_cost_usd), 4) if estimated_cost_usd is not None else None,
        "cost_per_verified_change_usd": cost_per_verified,
        "notes": str(notes).strip(),
    }

    dest = Path(log_path).resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def load_trial_runs(log_path: str | Path) -> list[dict[str, Any]]:
    path = Path(log_path).resolve()
    if not path.exists():
        return []
    records: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        raw = line.strip()
        if not raw:
            continue
        obj = json.loads(raw)
        if isinstance(obj, dict):
            records.append(obj)
    return records


def summarize_trial_runs(log_path: str | Path) -> dict[str, Any]:
    """Aggregate recorded trial runs by arm (A / B / C) and render a Markdown comparison table."""
    records = load_trial_runs(log_path)
    by_arm: dict[str, list[dict[str, Any]]] = {"A": [], "B": [], "C": []}
    for rec in records:
        arm = str(rec.get("arm", "")).upper()
        if arm in by_arm:
            by_arm[arm].append(rec)

    arm_stats: dict[str, dict[str, Any]] = {}
    for arm, items in by_arm.items():
        if not items:
            arm_stats[arm] = {"runs": 0}
            continue
        solved = sum(int(r.get("tasks_solved", 0)) for r in items)
        total = sum(int(r.get("tasks_total", 0)) for r in items)
        tokens = sum(int(r.get("total_tokens", 0)) for r in items)
        attempts = sum(int(r.get("attempts", 0)) for r in items)
        val_s = round(sum(float(r.get("validation_seconds", 0.0)) for r in items), 2)
        repeats = sum(int(r.get("repeat_rejections", 0)) for r in items)
        regs = sum(int(r.get("regressions", 0)) for r in items)
        costs = [float(r["estimated_cost_usd"]) for r in items if r.get("estimated_cost_usd") is not None]
        total_cost = round(sum(costs), 4) if costs else None
        cpvc = round(total_cost / solved, 4) if (total_cost is not None and solved > 0) else None
        rates = [float(r.get("success_rate", 0.0)) for r in items]
        tok_list = [int(r.get("total_tokens", 0)) for r in items]
        val_list = [float(r.get("validation_seconds", 0.0)) for r in items]
        att_list = [int(r.get("attempts", 0)) for r in items]
        arm_stats[arm] = {
            "runs": len(items),
            "tasks_solved": solved,
            "tasks_total": total,
            "success_rate": round(solved / total, 4) if total else 0.0,
            "success_rate_median": round(float(median(rates)), 4),
            "success_rate_range": [round(min(rates), 4), round(max(rates), 4)],
            "total_tokens": tokens,
            "tokens_median": round(float(median(tok_list)), 1),
            "tokens_range": [min(tok_list), max(tok_list)],
            "attempts": attempts,
            "attempts_median": round(float(median(att_list)), 2),
            "validation_seconds": val_s,
            "validation_seconds_median": round(float(median(val_list)), 2),
            "repeat_rejections": repeats,
            "regressions": regs,
            "total_cost_usd": total_cost,
            "cost_per_verified_change_usd": cpvc,
        }

    lines = [
        "| Arm | Runs | Tasks Solved | Tokens | Attempts | Val Time (s) | Repeat Failures | Regressions | Cost / Verified Change |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for arm in ("A", "B", "C"):
        st = arm_stats[arm]
        if st["runs"] == 0:
            lines.append(f"| **Arm {arm}** | 0 | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ |")
            continue
        cpvc_str = f"${st['cost_per_verified_change_usd']:.4f}" if st["cost_per_verified_change_usd"] is not None else "n/a"
        lines.append(
            f"| **Arm {arm}** | {st['runs']} | {st['tasks_solved']}/{st['tasks_total']} ({st['success_rate']:.0%}) | "
            f"{st['total_tokens']:,} | {st['attempts']} | {st['validation_seconds']:.1f} | "
            f"{st['repeat_rejections']} | {st['regressions']} | {cpvc_str} |"
        )
    return {
        "log_path": str(Path(log_path).resolve()),
        "total_runs": len(records),
        "arms": arm_stats,
        "markdown_table": "\n".join(lines),
    }


def _build_cli() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Record and summarize live CRSI+SIM cross-model transfer trials.")
    parser.add_argument("--log", default=str(DEFAULT_LOG_PATH), help="Path to JSONL trial log")
    sub = parser.add_subparsers(dest="command", required=True)

    p_rec = sub.add_parser("record", help="Record a completed Arm A, B, or C run")
    p_rec.add_argument("--arm", required=True, choices=["A", "B", "C"])
    p_rec.add_argument("--model", required=True)
    p_rec.add_argument("--sim-used", action="store_true")
    p_rec.add_argument("--tasks-solved", type=int, required=True)
    p_rec.add_argument("--tasks-total", type=int, required=True)
    p_rec.add_argument("--attempts", type=int, required=True)
    p_rec.add_argument("--input-tokens", type=int, default=0)
    p_rec.add_argument("--output-tokens", type=int, default=0)
    p_rec.add_argument("--validation-seconds", type=float, default=0.0)
    p_rec.add_argument("--repeat-rejections", type=int, default=0)
    p_rec.add_argument("--regressions", type=int, default=0)
    p_rec.add_argument("--cost-usd", type=float, default=None)
    p_rec.add_argument("--arm-order", default="B_first", choices=["B_first", "C_first"])
    p_rec.add_argument("--notes", default="")

    p_sum = sub.add_parser("summary", help="Print Markdown summary table across Arms A / B / C")
    p_sum.add_argument("--json", action="store_true", dest="as_json")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_cli().parse_args(argv)
    if args.command == "record":
        rec = record_trial_run(
            args.log,
            arm=args.arm,
            model=args.model,
            sim_used=args.sim_used,
            tasks_solved=args.tasks_solved,
            tasks_total=args.tasks_total,
            attempts=args.attempts,
            input_tokens=args.input_tokens,
            output_tokens=args.output_tokens,
            validation_seconds=args.validation_seconds,
            repeat_rejections=args.repeat_rejections,
            regressions=args.regressions,
            estimated_cost_usd=args.cost_usd,
            arm_order=args.arm_order,
            notes=args.notes,
        )
        print(json.dumps(rec, indent=2, ensure_ascii=False))
        return 0
    if args.command == "summary":
        rep = summarize_trial_runs(args.log)
        if args.as_json:
            print(json.dumps(rep, indent=2, ensure_ascii=False))
        else:
            print(rep["markdown_table"])
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
