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
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
from statistics import median
import tempfile
import time
from typing import Any, Iterator

try:
    from crsi_kit.sim_store import atomic_write_text as _atomic_write_text
    from crsi_kit.sim_store import file_lock as _file_lock
except ImportError:

    def _atomic_write_text(path: str | Path, content: str, encoding: str = "utf-8") -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                dir=str(target.parent),
                prefix=f".{target.name}.",
                suffix=".tmp",
                encoding=encoding,
                delete=False,
            ) as fh:
                tmp_path = Path(fh.name)
                fh.write(content)
                fh.flush()
            for attempt in range(20):
                try:
                    os.replace(tmp_path, target)
                    tmp_path = None
                    break
                except PermissionError:
                    time.sleep(min(0.05, 0.01 * (attempt + 1)))
            if tmp_path is not None:
                os.replace(tmp_path, target)
                tmp_path = None
        finally:
            if tmp_path is not None:
                tmp_path.unlink(missing_ok=True)
        return target

    @contextmanager
    def _file_lock(lock_path: str | Path, timeout_s: float = 15.0) -> Iterator[None]:
        lp = Path(lock_path)
        lp.parent.mkdir(parents=True, exist_ok=True)
        deadline = time.monotonic() + timeout_s
        fd: int | None = None
        while True:
            try:
                fd = os.open(str(lp), os.O_CREAT | os.O_EXCL | os.O_RDWR)
                os.write(fd, f"{os.getpid()}\n".encode("ascii"))
                break
            except (FileExistsError, PermissionError):
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"Timed out waiting for trial lock: {lp}")
                time.sleep(0.02)
        try:
            yield
        finally:
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass
            for attempt in range(10):
                try:
                    lp.unlink(missing_ok=True)
                    break
                except PermissionError:
                    time.sleep(0.02 * (attempt + 1))

DEFAULT_LOG_PATH = Path(__file__).resolve().parent / "trial_runs.jsonl"


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _require_non_neg_int(name: str, value: Any, *, min_value: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer >= {min_value} (got {value!r})")
    if value < min_value:
        raise ValueError(f"{name} must be >= {min_value} (got {value})")
    return value


def _require_non_neg_float(name: str, value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number >= 0 (got {value!r})")
    val = float(value)
    if not math.isfinite(val) or val < 0.0:
        raise ValueError(f"{name} must be a finite number >= 0 (got {value!r})")
    return val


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
    """Atomically append one live trial arm record to a JSONL log and return the stored dict."""
    norm_arm = str(arm).strip().upper()
    if norm_arm not in ("A", "B", "C"):
        raise ValueError(f"arm must be A, B, or C (got '{arm}')")
    if not isinstance(model, str) or not model.strip():
        raise ValueError(f"model must be a non-empty string (got {model!r})")
    if not isinstance(sim_used, bool):
        raise ValueError(f"sim_used must be a boolean True or False (got {sim_used!r})")
    if not isinstance(arm_order, str) or arm_order.strip() not in ("B_first", "C_first"):
        raise ValueError(f"arm_order must be 'B_first' or 'C_first' (got {arm_order!r})")
    norm_order = arm_order.strip()
    tasks_total_i = _require_non_neg_int("tasks_total", tasks_total, min_value=1)
    tasks_solved_i = _require_non_neg_int("tasks_solved", tasks_solved, min_value=0)
    if tasks_solved_i > tasks_total_i:
        raise ValueError("tasks_solved must be between 0 and tasks_total (> 0)")
    attempts_i = _require_non_neg_int("attempts", attempts, min_value=0)
    input_tokens_i = _require_non_neg_int("input_tokens", input_tokens, min_value=0)
    output_tokens_i = _require_non_neg_int("output_tokens", output_tokens, min_value=0)
    repeat_rejections_i = _require_non_neg_int("repeat_rejections", repeat_rejections, min_value=0)
    regressions_i = _require_non_neg_int("regressions", regressions, min_value=0)
    validation_seconds_f = _require_non_neg_float("validation_seconds", validation_seconds)
    estimated_cost_f = (
        _require_non_neg_float("estimated_cost_usd", estimated_cost_usd)
        if estimated_cost_usd is not None
        else None
    )

    cost_per_verified = (
        round(estimated_cost_f / tasks_solved_i, 4)
        if (estimated_cost_f is not None and tasks_solved_i > 0)
        else None
    )
    record: dict[str, Any] = {
        "timestamp": _now_iso(),
        "arm": norm_arm,
        "model": model.strip(),
        "sim_used": sim_used,
        "arm_order": norm_order,
        "tasks_solved": tasks_solved_i,
        "tasks_total": tasks_total_i,
        "success_rate": round(tasks_solved_i / tasks_total_i, 4),
        "input_tokens": input_tokens_i,
        "output_tokens": output_tokens_i,
        "total_tokens": input_tokens_i + output_tokens_i,
        "attempts": attempts_i,
        "validation_seconds": round(validation_seconds_f, 2),
        "repeat_rejections": repeat_rejections_i,
        "regressions": regressions_i,
        "estimated_cost_usd": round(estimated_cost_f, 4) if estimated_cost_f is not None else None,
        "cost_per_verified_change_usd": cost_per_verified,
        "notes": str(notes).strip(),
    }

    dest = Path(log_path).resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)
    lock_path = dest.with_name(f".{dest.name}.lock")
    line = json.dumps(record, ensure_ascii=False) + "\n"
    with _file_lock(lock_path):
        existing = dest.read_text(encoding="utf-8") if dest.exists() else ""
        if existing and not existing.endswith("\n"):
            existing += "\n"
        _atomic_write_text(dest, existing + line)
    return record


def _validate_loaded_record(obj: dict[str, Any]) -> str | None:
    """Return an error reason if a parsed JSON object violates the trial record schema, else None."""
    arm = obj.get("arm")
    if not isinstance(arm, str) or arm.strip().upper() not in ("A", "B", "C"):
        return f"invalid arm {arm!r}"
    model = obj.get("model")
    if not isinstance(model, str) or not model.strip():
        return f"invalid model {model!r}"
    if "sim_used" in obj and not isinstance(obj["sim_used"], bool):
        return f"sim_used must be bool, got {obj['sim_used']!r}"
    if "arm_order" in obj and obj["arm_order"] not in ("B_first", "C_first"):
        return f"invalid arm_order {obj['arm_order']!r}"
    try:
        total_i = _require_non_neg_int("tasks_total", obj.get("tasks_total"), min_value=1)
        solved_i = _require_non_neg_int("tasks_solved", obj.get("tasks_solved"), min_value=0)
        if solved_i > total_i:
            return "tasks_solved > tasks_total"
        for req_int in ("attempts",):
            _require_non_neg_int(req_int, obj.get(req_int), min_value=0)
        for opt_int in ("input_tokens", "output_tokens", "total_tokens", "repeat_rejections", "regressions"):
            if opt_int in obj:
                _require_non_neg_int(opt_int, obj[opt_int], min_value=0)
        for opt_float in ("validation_seconds", "success_rate"):
            if opt_float in obj:
                _require_non_neg_float(opt_float, obj[opt_float])
        if obj.get("estimated_cost_usd") is not None:
            _require_non_neg_float("estimated_cost_usd", obj["estimated_cost_usd"])
    except ValueError as exc:
        return str(exc)
    return None


def load_trial_runs_with_diagnostics(log_path: str | Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Load valid JSONL trial records alongside any malformed or schema-invalid lines (1-based line numbers)."""
    path = Path(log_path).resolve()
    if not path.exists():
        return [], []
    records: list[dict[str, Any]] = []
    malformed: list[dict[str, Any]] = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), start=1):
        raw = line.strip()
        if not raw:
            continue
        try:
            obj = json.loads(raw)
        except json.JSONDecodeError as exc:
            malformed.append({"line": line_no, "error": f"JSONDecodeError: {exc.msg}"})
            continue
        if not isinstance(obj, dict):
            malformed.append({"line": line_no, "error": f"expected JSON object, got {type(obj).__name__}"})
            continue
        schema_err = _validate_loaded_record(obj)
        if schema_err is not None:
            malformed.append({"line": line_no, "error": f"SchemaError: {schema_err}"})
            continue
        records.append(obj)
    return records, malformed


def load_trial_runs(log_path: str | Path, *, strict: bool = False) -> list[dict[str, Any]]:
    records, malformed = load_trial_runs_with_diagnostics(log_path)
    if strict and malformed:
        first = malformed[0]
        raise ValueError(
            f"Malformed JSONL in {Path(log_path).resolve()} at line {first['line']}: {first['error']}"
        )
    return records


def summarize_trial_runs(log_path: str | Path, *, strict: bool = False) -> dict[str, Any]:
    """Aggregate recorded trial runs by arm (A / B / C) and render a Markdown comparison table."""
    records, malformed = load_trial_runs_with_diagnostics(log_path)
    if strict and malformed:
        first = malformed[0]
        raise ValueError(
            f"Malformed JSONL in {Path(log_path).resolve()} at line {first['line']}: {first['error']}"
        )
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
    if malformed:
        line_nums = ", ".join(str(item["line"]) for item in malformed)
        lines.append("")
        lines.append(
            f"> Warning: skipped {len(malformed)} malformed JSONL line(s) at line(s) {line_nums}."
        )
    return {
        "log_path": str(Path(log_path).resolve()),
        "total_runs": len(records),
        "malformed_count": len(malformed),
        "malformed_lines": malformed,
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
    p_sum.add_argument("--strict", action="store_true", help="Fail if any malformed JSONL line is encountered")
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
        rep = summarize_trial_runs(args.log, strict=args.strict)
        if args.as_json:
            print(json.dumps(rep, indent=2, ensure_ascii=False))
        else:
            print(rep["markdown_table"])
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
