"""Locked atomic benchmark recorder & honest RESULTS.md renderer for `transfer_engineering_12`.

Strictly enforces:
- Nullable telemetry (`total_tokens`, `estimated_cost_usd`, `eval_duration_seconds`, etc.):
  omitted metrics are stored as `None` and rendered as `"not collected"` — NEVER fabricated `0`.
- Explicit separation of `human_trial` vs `pilot_subagent` runs.
- Split reporting of Positive Transfer (`XFER-01`..`XFER-04`) vs Exception / Countercondition (`EXC-01`..`EXC-02`).
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
from typing import Any

from crsi_kit.sim_store import atomic_write_text, file_lock

DEFAULT_LOG_PATH = Path(__file__).resolve().parent / "bench_runs.jsonl"
DEFAULT_RESULTS_PATH = Path(__file__).resolve().parent / "RESULTS.md"
VALID_CONDITIONS = ("A", "B", "C", "D")
VALID_RECORD_KINDS = ("human_trial", "pilot_subagent")
NOT_COLLECTED = "not collected"


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _req_non_neg_int(name: str, val: Any, *, min_val: int = 0) -> int:
    if isinstance(val, bool) or not isinstance(val, int) or val < min_val:
        raise ValueError(f"{name} must be an int >= {min_val} (got {val!r})")
    return val


def _opt_pos_int(name: str, val: Any) -> int | None:
    if val is None:
        return None
    if isinstance(val, bool) or not isinstance(val, int) or val <= 0:
        raise ValueError(f"{name} must be None (not collected) or a positive int > 0 (got {val!r})")
    return val


def _opt_non_neg_float(name: str, val: Any, *, max_val: float | None = None, strictly_positive: bool = False) -> float | None:
    if val is None:
        return None
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ValueError(f"{name} must be None or a finite number (got {val!r})")
    f = float(val)
    if not math.isfinite(f) or f < 0.0 or (strictly_positive and f <= 0.0):
        raise ValueError(f"{name} out of range (got {val!r})")
    if max_val is not None and f > max_val:
        raise ValueError(f"{name} must be <= {max_val} (got {val!r})")
    return round(f, 4)


def record_bench_run(
    log_path: str | Path = DEFAULT_LOG_PATH,
    *,
    condition: str,
    record_kind: str,
    trial_id: str,
    model: str,
    arm_order: str = "A_first",
    tasks_solved: int,
    tasks_total: int,
    positive_transfer_solved: int,
    positive_transfer_total: int,
    exception_solved: int,
    exception_total: int,
    attempts_total: int,
    repeat_rejected_approaches: int = 0,
    over_applied_rule_errors: int = 0,
    unreverted_regressions: int = 0,
    retrieval_recall_at_k: float | None = None,
    mrr: float | None = None,
    stale_memory_rate: float | None = None,
    contradiction_surfaced_rate: float | None = None,
    context_tokens_injected: int | None = None,
    eval_duration_seconds: float | None = None,
    total_tokens: int | None = None,
    estimated_cost_usd: float | None = None,
    code_manifest_sha256: str | None = None,
    diagnostics: list[str] | None = None,
    notes: str = "",
) -> dict[str, Any]:
    """Validate and atomically append one transfer_engineering_12 benchmark run."""
    cond = str(condition).strip().upper()
    if cond not in VALID_CONDITIONS:
        raise ValueError(f"condition must be one of {VALID_CONDITIONS} (got {condition!r})")
    rk = str(record_kind).strip()
    if rk not in VALID_RECORD_KINDS:
        raise ValueError(f"record_kind must be one of {VALID_RECORD_KINDS} (got {record_kind!r})")
    if not str(trial_id or "").strip():
        raise ValueError("trial_id must be non-empty")
    if not str(model or "").strip():
        raise ValueError("model must be non-empty")

    solved = _req_non_neg_int("tasks_solved", tasks_solved)
    total = _req_non_neg_int("tasks_total", tasks_total, min_val=1)
    if solved > total:
        raise ValueError(f"tasks_solved ({solved}) cannot exceed tasks_total ({total})")
    pos_s = _req_non_neg_int("positive_transfer_solved", positive_transfer_solved)
    pos_t = _req_non_neg_int("positive_transfer_total", positive_transfer_total)
    exc_s = _req_non_neg_int("exception_solved", exception_solved)
    exc_t = _req_non_neg_int("exception_total", exception_total)
    if pos_s > pos_t or exc_s > exc_t:
        raise ValueError("Solved count cannot exceed total count in positive_transfer or exception splits.")

    attempts = _req_non_neg_int("attempts_total", attempts_total)
    attempts_per_solved = round(attempts / solved, 2) if solved > 0 else None

    record: dict[str, Any] = {
        "schema_version": "1",
        "suite": "transfer_engineering_12",
        "timestamp": _now_iso(),
        "trial_id": str(trial_id).strip(),
        "record_kind": rk,
        "condition": cond,
        "model": str(model).strip(),
        "arm_order": str(arm_order).strip(),
        "tasks_solved": solved,
        "tasks_total": total,
        "positive_transfer_solved": pos_s,
        "positive_transfer_total": pos_t,
        "exception_solved": exc_s,
        "exception_total": exc_t,
        "attempts_total": attempts,
        "attempts_per_solved_task": attempts_per_solved,
        "repeat_rejected_approaches": _req_non_neg_int("repeat_rejected_approaches", repeat_rejected_approaches),
        "over_applied_rule_errors": _req_non_neg_int("over_applied_rule_errors", over_applied_rule_errors),
        "unreverted_regressions": _req_non_neg_int("unreverted_regressions", unreverted_regressions),
        "retrieval_recall_at_k": _opt_non_neg_float("retrieval_recall_at_k", retrieval_recall_at_k, max_val=1.0),
        "mrr": _opt_non_neg_float("mrr", mrr, max_val=1.0),
        "stale_memory_rate": _opt_non_neg_float("stale_memory_rate", stale_memory_rate, max_val=1.0),
        "contradiction_surfaced_rate": _opt_non_neg_float("contradiction_surfaced_rate", contradiction_surfaced_rate, max_val=1.0),
        "context_tokens_injected": _req_non_neg_int("context_tokens_injected", context_tokens_injected) if context_tokens_injected is not None else None,
        "eval_duration_seconds": _opt_non_neg_float("eval_duration_seconds", eval_duration_seconds),
        # Strictly reject silent 0 for unexposed billing/token telemetry!
        "total_tokens": _opt_pos_int("total_tokens", total_tokens),
        "estimated_cost_usd": _opt_non_neg_float("estimated_cost_usd", estimated_cost_usd, strictly_positive=True),
        "code_manifest_sha256": str(code_manifest_sha256).strip() if code_manifest_sha256 else None,
        "diagnostics": [str(d).strip() for d in (diagnostics or []) if str(d).strip()],
        "notes": str(notes or "").strip(),
    }

    path = Path(log_path).resolve()
    lock_path = path.with_name(f".{path.name}.lock")
    with file_lock(lock_path):
        existing_lines: list[str] = []
        if path.is_file():
            existing_lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        existing_lines.append(json.dumps(record, ensure_ascii=False))
        atomic_write_text(path, "\n".join(existing_lines) + "\n")
    return record


def load_bench_runs(log_path: str | Path = DEFAULT_LOG_PATH) -> list[dict[str, Any]]:
    path = Path(log_path).resolve()
    if not path.is_file():
        return []
    out: list[dict[str, Any]] = []
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        try:
            obj = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Malformed JSONL at {path}:{lineno}: {exc}") from exc
        if isinstance(obj, dict):
            out.append(obj)
    return out


def _fmt_opt(val: Any, suffix: str = "") -> str:
    if val is None:
        return NOT_COLLECTED
    return f"{val}{suffix}"


def _render_table(rows: list[dict[str, Any]]) -> list[str]:
    if not rows:
        return ["_Pending — no runs recorded in this category yet._", ""]
    lines = [
        "| Trial ID | Cond | Model | Order | Solved | XFER | EXC | Attempts | Repeat Rej | Over-Applied | Regressions | Ctx Toks | Val (s) | Tokens | Cost |",
        "| :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for r in rows:
        lines.append(
            f"| {r['trial_id']} | **{r['condition']}** | {r['model']} | {r['arm_order']} | "
            f"{r['tasks_solved']}/{r['tasks_total']} | "
            f"{r['positive_transfer_solved']}/{r['positive_transfer_total']} | "
            f"{r['exception_solved']}/{r['exception_total']} | "
            f"{r['attempts_total']} | {r['repeat_rejected_approaches']} | "
            f"{r['over_applied_rule_errors']} | {r['unreverted_regressions']} | "
            f"{_fmt_opt(r.get('context_tokens_injected'))} | "
            f"{_fmt_opt(r.get('eval_duration_seconds'))} | "
            f"{_fmt_opt(r.get('total_tokens'))} | "
            f"{_fmt_opt(r.get('estimated_cost_usd'))} |"
        )
    lines.append("")
    return lines


def render_results_markdown(
    log_path: str | Path = DEFAULT_LOG_PATH,
    out_path: str | Path = DEFAULT_RESULTS_PATH,
    *,
    extra_diagnostics: list[str] | None = None,
) -> Path:
    runs = load_bench_runs(log_path)
    human = [r for r in runs if r.get("record_kind") == "human_trial"]
    pilot = [r for r in runs if r.get("record_kind") == "pilot_subagent"]

    lines = [
        "# Cognitive Transfer Benchmark Results (`transfer_engineering_12`)",
        "",
        "> **Methodological Separation:** Human-run trials (`human_trial`) and AI-orchestrated pilot runs (`pilot_subagent`) are strictly separated below. Unexposed token or billing metrics are always recorded as `null` and rendered as `not collected` (never silent `0`).",
        "",
        "## Conditions",
        "- **Condition A:** No persistent memory (`0`-entry ledger, empty isolated `CRSI_HOME`).",
        "- **Condition B:** Current `crsi-kit` flat SIM ledger + SQLite FTS5/BM25 (`SRC-01`..`SRC-06` episodes only).",
        "- **Condition C:** Structured Conditional Rules with explicit `exceptions` & `concept_tags` (Plan 04).",
        "- **Condition D:** Local-model consolidated rules after human review (Plan 05).",
        "",
        "---",
        "",
        "## 1. Human-Run Cross-Model Trials (`record_kind = human_trial`)",
        "",
        *_render_table(human),
        "---",
        "",
        "## 2. AI-Orchestrated Pilot Runs (`record_kind = pilot_subagent`)",
        "",
        *_render_table(pilot),
        "---",
        "",
        "## 3. Diagnostic Failure Breakdown (Informing Plan 03 & Plan 04)",
        "",
    ]
    diag_items: list[str] = []
    for r in runs:
        for d in r.get("diagnostics") or []:
            diag_items.append(f"- **[{r['trial_id']} · Cond {r['condition']}]** {d}")
    for extra in extra_diagnostics or []:
        diag_items.append(f"- {extra}")
    if diag_items:
        lines.extend(diag_items)
    else:
        lines.append("_No diagnostic breakdowns logged yet._")
    lines.append("")

    target = Path(out_path).resolve()
    atomic_write_text(target, "\n".join(lines))
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Record and render transfer_engineering_12 benchmark runs.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_rec = sub.add_parser("record", help="Record one condition run")
    p_rec.add_argument("--log", default=str(DEFAULT_LOG_PATH))
    p_rec.add_argument("--condition", required=True, choices=VALID_CONDITIONS)
    p_rec.add_argument("--record-kind", required=True, choices=VALID_RECORD_KINDS)
    p_rec.add_argument("--trial-id", required=True)
    p_rec.add_argument("--model", required=True)
    p_rec.add_argument("--arm-order", default="A_first")
    p_rec.add_argument("--tasks-solved", type=int, required=True)
    p_rec.add_argument("--tasks-total", type=int, required=True)
    p_rec.add_argument("--positive-solved", type=int, required=True)
    p_rec.add_argument("--positive-total", type=int, required=True)
    p_rec.add_argument("--exception-solved", type=int, required=True)
    p_rec.add_argument("--exception-total", type=int, required=True)
    p_rec.add_argument("--attempts", type=int, required=True)
    p_rec.add_argument("--repeat-rejects", type=int, default=0)
    p_rec.add_argument("--over-applied", type=int, default=0)
    p_rec.add_argument("--regressions", type=int, default=0)
    p_rec.add_argument("--context-tokens", type=int, default=None)
    p_rec.add_argument("--eval-seconds", type=float, default=None)
    p_rec.add_argument("--total-tokens", type=int, default=None)
    p_rec.add_argument("--cost-usd", type=float, default=None)
    p_rec.add_argument("--manifest-sha256", default=None)
    p_rec.add_argument("--diagnostic", action="append", default=[])
    p_rec.add_argument("--notes", default="")

    p_ren = sub.add_parser("render-results", help="Render RESULTS.md from bench_runs.jsonl")
    p_ren.add_argument("--log", default=str(DEFAULT_LOG_PATH))
    p_ren.add_argument("--out", default=str(DEFAULT_RESULTS_PATH))

    args = parser.parse_args(argv)
    if args.cmd == "record":
        rec = record_bench_run(
            args.log,
            condition=args.condition,
            record_kind=args.record_kind,
            trial_id=args.trial_id,
            model=args.model,
            arm_order=args.arm_order,
            tasks_solved=args.tasks_solved,
            tasks_total=args.tasks_total,
            positive_transfer_solved=args.positive_solved,
            positive_transfer_total=args.positive_total,
            exception_solved=args.exception_solved,
            exception_total=args.exception_total,
            attempts_total=args.attempts,
            repeat_rejected_approaches=args.repeat_rejects,
            over_applied_rule_errors=args.over_applied,
            unreverted_regressions=args.regressions,
            context_tokens_injected=args.context_tokens,
            eval_duration_seconds=args.eval_seconds,
            total_tokens=args.total_tokens,
            estimated_cost_usd=args.cost_usd,
            code_manifest_sha256=args.manifest_sha256,
            diagnostics=args.diagnostic,
            notes=args.notes,
        )
        print(json.dumps(rec, indent=2))
        return 0
    if args.cmd == "render-results":
        out = render_results_markdown(args.log, args.out)
        print(f"Rendered {out}")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
