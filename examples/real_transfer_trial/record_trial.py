"""Record, summarize, and render live cross-model CRSI+SIM transfer trials.

Zero-dependency CLI helper for logging Arms A / B / C runs with nullable telemetry
(`None` -> `"not collected"`, never silent `0`), strict provenance metadata, and
explicit separation between `human_trial` and `pilot_subagent` records:
1. task success (`tasks_solved` / `tasks_total`, plus optional `baseline_score` -> `final_score`)
2. input/output/total token counts (`input_tokens`, `output_tokens`, `total_tokens`; nullable)
3. cycle attempts (`attempts`)
4. validation wall-clock time (`validation_seconds`; nullable)
5. repeated rejected approaches (`repeat_rejections`)
6. unreverted regressions (`regressions`)
7. estimated cost & cost per verified change (`estimated_cost_usd`; nullable)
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
import re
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
VALID_RECORD_KINDS = ("human_trial", "pilot_subagent")
NOT_COLLECTED = "not collected"
_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")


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


def _require_unit_score(name: str, value: Any) -> float:
    val = _require_non_neg_float(name, value)
    if val > 1.0:
        raise ValueError(f"{name} must be between 0.0 and 1.0 (got {value!r})")
    return round(val, 4)


def _require_optional_non_empty_str(name: str, value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string when provided (got {value!r})")
    return value.strip()


def _require_optional_sha256(name: str, value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not _SHA256_RE.match(value.strip()):
        raise ValueError(f"{name} must be a 64-character hex SHA-256 string when provided (got {value!r})")
    return value.strip().lower()


def _normalize_record_kind(record_kind: Any) -> str:
    if not isinstance(record_kind, str) or record_kind.strip() not in VALID_RECORD_KINDS:
        raise ValueError(f"record_kind must be one of {VALID_RECORD_KINDS} (got {record_kind!r})")
    return record_kind.strip()


def record_trial_run(
    log_path: str | Path,
    *,
    arm: str,
    model: str,
    sim_used: bool,
    tasks_solved: int,
    tasks_total: int,
    attempts: int,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    total_tokens: int | None = None,
    validation_seconds: float | None = None,
    repeat_rejections: int = 0,
    regressions: int = 0,
    estimated_cost_usd: float | None = None,
    arm_order: str = "B_first",
    notes: str = "",
    record_kind: str = "human_trial",
    trial_id: str | None = None,
    model_settings: str | None = None,
    task_suite: str | None = None,
    baseline_score: float | None = None,
    final_score: float | None = None,
    code_manifest_sha256: str | None = None,
    prompt_sha256: str | None = None,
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
    norm_kind = _normalize_record_kind(record_kind)

    tasks_total_i = _require_non_neg_int("tasks_total", tasks_total, min_value=1)
    tasks_solved_i = _require_non_neg_int("tasks_solved", tasks_solved, min_value=0)
    if tasks_solved_i > tasks_total_i:
        raise ValueError("tasks_solved must be between 0 and tasks_total (> 0)")
    attempts_i = _require_non_neg_int("attempts", attempts, min_value=0)
    repeat_rejections_i = _require_non_neg_int("repeat_rejections", repeat_rejections, min_value=0)
    regressions_i = _require_non_neg_int("regressions", regressions, min_value=0)

    if (input_tokens is None) != (output_tokens is None):
        raise ValueError("input_tokens and output_tokens must either both be provided or both be None")
    input_tokens_i = _require_non_neg_int("input_tokens", input_tokens, min_value=0) if input_tokens is not None else None
    output_tokens_i = _require_non_neg_int("output_tokens", output_tokens, min_value=0) if output_tokens is not None else None
    if input_tokens_i is not None and output_tokens_i is not None:
        computed_total = input_tokens_i + output_tokens_i
        if total_tokens is not None:
            explicit_total = _require_non_neg_int("total_tokens", total_tokens, min_value=0)
            if explicit_total != computed_total:
                raise ValueError(
                    f"total_tokens ({explicit_total}) does not match input_tokens + output_tokens ({computed_total})"
                )
        total_tokens_i: int | None = computed_total
    elif total_tokens is not None:
        total_tokens_i = _require_non_neg_int("total_tokens", total_tokens, min_value=0)
    else:
        total_tokens_i = None

    validation_seconds_f = (
        round(_require_non_neg_float("validation_seconds", validation_seconds), 2)
        if validation_seconds is not None
        else None
    )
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

    trial_id_s = _require_optional_non_empty_str("trial_id", trial_id)
    model_settings_s = _require_optional_non_empty_str("model_settings", model_settings)
    task_suite_s = _require_optional_non_empty_str("task_suite", task_suite)
    baseline_score_f = _require_unit_score("baseline_score", baseline_score) if baseline_score is not None else None
    final_score_f = _require_unit_score("final_score", final_score) if final_score is not None else None
    code_sha_s = _require_optional_sha256("code_manifest_sha256", code_manifest_sha256)
    prompt_sha_s = _require_optional_sha256("prompt_sha256", prompt_sha256)

    record: dict[str, Any] = {
        "timestamp": _now_iso(),
        "record_kind": norm_kind,
        "trial_id": trial_id_s,
        "arm": norm_arm,
        "model": model.strip(),
        "model_settings": model_settings_s,
        "task_suite": task_suite_s,
        "sim_used": sim_used,
        "arm_order": norm_order,
        "baseline_score": baseline_score_f,
        "final_score": final_score_f,
        "tasks_solved": tasks_solved_i,
        "tasks_total": tasks_total_i,
        "success_rate": round(tasks_solved_i / tasks_total_i, 4),
        "input_tokens": input_tokens_i,
        "output_tokens": output_tokens_i,
        "total_tokens": total_tokens_i,
        "attempts": attempts_i,
        "validation_seconds": validation_seconds_f,
        "repeat_rejections": repeat_rejections_i,
        "regressions": regressions_i,
        "estimated_cost_usd": round(estimated_cost_f, 4) if estimated_cost_f is not None else None,
        "cost_per_verified_change_usd": cost_per_verified,
        "code_manifest_sha256": code_sha_s,
        "prompt_sha256": prompt_sha_s,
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
    if "record_kind" in obj:
        try:
            _normalize_record_kind(obj["record_kind"])
        except ValueError as exc:
            return str(exc)
    try:
        total_i = _require_non_neg_int("tasks_total", obj.get("tasks_total"), min_value=1)
        solved_i = _require_non_neg_int("tasks_solved", obj.get("tasks_solved"), min_value=0)
        if solved_i > total_i:
            return "tasks_solved > tasks_total"
        _require_non_neg_int("attempts", obj.get("attempts"), min_value=0)
        for non_null_int in ("repeat_rejections", "regressions"):
            if non_null_int in obj:
                _require_non_neg_int(non_null_int, obj[non_null_int], min_value=0)
        for nullable_int in ("input_tokens", "output_tokens", "total_tokens"):
            if nullable_int in obj and obj[nullable_int] is not None:
                _require_non_neg_int(nullable_int, obj[nullable_int], min_value=0)
        if "success_rate" in obj:
            _require_non_neg_float("success_rate", obj["success_rate"])
        for nullable_float in ("validation_seconds", "estimated_cost_usd", "cost_per_verified_change_usd"):
            if nullable_float in obj and obj[nullable_float] is not None:
                _require_non_neg_float(nullable_float, obj[nullable_float])
        for score_field in ("baseline_score", "final_score"):
            if score_field in obj and obj[score_field] is not None:
                _require_unit_score(score_field, obj[score_field])
        for opt_str in ("trial_id", "model_settings", "task_suite"):
            if opt_str in obj and obj[opt_str] is not None:
                _require_optional_non_empty_str(opt_str, obj[opt_str])
        for sha_field in ("code_manifest_sha256", "prompt_sha256"):
            if sha_field in obj and obj[sha_field] is not None:
                _require_optional_sha256(sha_field, obj[sha_field])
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


def _record_kind_of(rec: dict[str, Any]) -> str:
    return str(rec.get("record_kind") or "human_trial")


def _fmt_nullable_metric(value: int | float | None, collected: int, total_runs: int, fmt: str) -> str:
    if value is None or collected == 0:
        return NOT_COLLECTED
    rendered = fmt.format(value)
    if collected < total_runs:
        return f"{rendered} ({collected}/{total_runs} runs)"
    return rendered


def _summarize_records(records: list[dict[str, Any]], malformed: list[dict[str, Any]]) -> tuple[dict[str, dict[str, Any]], str]:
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
        n_runs = len(items)
        solved = sum(int(r.get("tasks_solved", 0)) for r in items)
        total = sum(int(r.get("tasks_total", 0)) for r in items)
        attempts = sum(int(r.get("attempts", 0)) for r in items)
        repeats = sum(int(r.get("repeat_rejections", 0)) for r in items)
        regs = sum(int(r.get("regressions", 0)) for r in items)

        tok_list = [int(r["total_tokens"]) for r in items if r.get("total_tokens") is not None]
        val_list = [float(r["validation_seconds"]) for r in items if r.get("validation_seconds") is not None]
        cost_items = [r for r in items if r.get("estimated_cost_usd") is not None]
        costs = [float(r["estimated_cost_usd"]) for r in cost_items]

        tokens_total: int | None = sum(tok_list) if tok_list else None
        tokens_med: float | None = round(float(median(tok_list)), 1) if tok_list else None
        tokens_rng: list[int] | None = [min(tok_list), max(tok_list)] if tok_list else None

        val_total: float | None = round(sum(val_list), 2) if val_list else None
        val_med: float | None = round(float(median(val_list)), 2) if val_list else None

        total_cost: float | None = round(sum(costs), 4) if costs else None
        cost_solved = sum(int(r.get("tasks_solved", 0)) for r in cost_items)
        cpvc: float | None = round(total_cost / cost_solved, 4) if (total_cost is not None and cost_solved > 0) else None

        rates = [float(r.get("success_rate", 0.0)) for r in items]
        att_list = [int(r.get("attempts", 0)) for r in items]
        arm_stats[arm] = {
            "runs": n_runs,
            "tasks_solved": solved,
            "tasks_total": total,
            "success_rate": round(solved / total, 4) if total else 0.0,
            "success_rate_median": round(float(median(rates)), 4),
            "success_rate_range": [round(min(rates), 4), round(max(rates), 4)],
            "total_tokens": tokens_total,
            "tokens_median": tokens_med,
            "tokens_range": tokens_rng,
            "tokens_collected_runs": len(tok_list),
            "attempts": attempts,
            "attempts_median": round(float(median(att_list)), 2),
            "validation_seconds": val_total,
            "validation_seconds_median": val_med,
            "validation_seconds_collected_runs": len(val_list),
            "repeat_rejections": repeats,
            "regressions": regs,
            "total_cost_usd": total_cost,
            "cost_collected_runs": len(costs),
            "cost_per_verified_change_usd": cpvc,
        }

    lines = [
        "| Arm | Runs | Tasks Solved | Tokens | Attempts | Val Time (s) | Repeat Failures | Regressions | Cost / Verified Change |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for arm in ("A", "B", "C"):
        st = arm_stats[arm]
        if st["runs"] == 0:
            lines.append(f"| **Arm {arm}** | 0 | _Pending_ | _Pending_ | _Pending_ | _Pending_ | _Pending_ | _Pending_ | _Pending_ |")
            continue
        tok_str = _fmt_nullable_metric(st["total_tokens"], st["tokens_collected_runs"], st["runs"], "{:,}")
        val_str = _fmt_nullable_metric(st["validation_seconds"], st["validation_seconds_collected_runs"], st["runs"], "{:.2f}")
        cpvc_str = _fmt_nullable_metric(st["cost_per_verified_change_usd"], st["cost_collected_runs"], st["runs"], "${:.4f}")
        lines.append(
            f"| **Arm {arm}** | {st['runs']} | {st['tasks_solved']}/{st['tasks_total']} ({st['success_rate']:.0%}) | "
            f"{tok_str} | {st['attempts']} | {val_str} | "
            f"{st['repeat_rejections']} | {st['regressions']} | {cpvc_str} |"
        )
    if malformed:
        line_nums = ", ".join(str(item["line"]) for item in malformed)
        lines.append("")
        lines.append(
            f"> Warning: skipped {len(malformed)} malformed JSONL line(s) at line(s) {line_nums}."
        )
    return arm_stats, "\n".join(lines)


def summarize_trial_runs(
    log_path: str | Path,
    *,
    strict: bool = False,
    record_kind: str | None = None,
) -> dict[str, Any]:
    """Aggregate recorded trial runs by arm (A / B / C), optionally filtered by `record_kind`."""
    kind_filter = _normalize_record_kind(record_kind) if record_kind is not None else None
    all_records, malformed = load_trial_runs_with_diagnostics(log_path)
    if strict and malformed:
        first = malformed[0]
        raise ValueError(
            f"Malformed JSONL in {Path(log_path).resolve()} at line {first['line']}: {first['error']}"
        )
    counts_by_kind = {
        kind: sum(1 for r in all_records if _record_kind_of(r) == kind)
        for kind in VALID_RECORD_KINDS
    }
    records = (
        [r for r in all_records if _record_kind_of(r) == kind_filter]
        if kind_filter is not None
        else all_records
    )
    arm_stats, markdown_table = _summarize_records(records, malformed)
    return {
        "log_path": str(Path(log_path).resolve()),
        "record_kind_filter": kind_filter,
        "counts_by_record_kind": counts_by_kind,
        "total_runs": len(records),
        "malformed_count": len(malformed),
        "malformed_lines": malformed,
        "arms": arm_stats,
        "markdown_table": markdown_table,
    }


def _short_sha(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        return NOT_COLLECTED
    return f"`{value.strip()[:12]}`"


def _fmt_score_span(rec: dict[str, Any]) -> str:
    b = rec.get("baseline_score")
    f = rec.get("final_score")
    if b is not None and f is not None:
        return f"{b:.3f} -> {f:.3f}"
    if f is not None:
        return f"{f:.3f}"
    return NOT_COLLECTED


def _render_provenance_table(records: list[dict[str, Any]]) -> str:
    lines = [
        "| Trial ID | Arm | Model | Settings | Suite | SIM Used | Order | Baseline -> Final | Solved | Attempts | Val Time (s) | Tokens | Cost (USD) | Repeat Rejects | Regressions | Code SHA | Prompt SHA |",
        "| :--- | :---: | :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for r in records:
        tok = f"{int(r['total_tokens']):,}" if r.get("total_tokens") is not None else NOT_COLLECTED
        val = f"{float(r['validation_seconds']):.2f}" if r.get("validation_seconds") is not None else NOT_COLLECTED
        cost = f"${float(r['estimated_cost_usd']):.4f}" if r.get("estimated_cost_usd") is not None else NOT_COLLECTED
        lines.append(
            f"| {r.get('trial_id') or NOT_COLLECTED} | **Arm {r['arm']}** | {r['model']} | "
            f"{r.get('model_settings') or NOT_COLLECTED} | {r.get('task_suite') or NOT_COLLECTED} | "
            f"{'Yes' if r.get('sim_used') else 'No'} | {r.get('arm_order', 'B_first')} | "
            f"{_fmt_score_span(r)} | {r['tasks_solved']}/{r['tasks_total']} | {r['attempts']} | "
            f"{val} | {tok} | {cost} | {r.get('repeat_rejections', 0)} | {r.get('regressions', 0)} | "
            f"{_short_sha(r.get('code_manifest_sha256'))} | {_short_sha(r.get('prompt_sha256'))} |"
        )
    return "\n".join(lines)


def render_results_markdown(log_path: str | Path, *, strict: bool = False) -> str:
    """Render strictly separated Human-Run and AI-Orchestrated Pilot Markdown sections from `log_path`."""
    all_records, malformed = load_trial_runs_with_diagnostics(log_path)
    if strict and malformed:
        first = malformed[0]
        raise ValueError(
            f"Malformed JSONL in {Path(log_path).resolve()} at line {first['line']}: {first['error']}"
        )
    human_records = [r for r in all_records if _record_kind_of(r) == "human_trial"]
    pilot_records = [r for r in all_records if _record_kind_of(r) == "pilot_subagent"]

    sections: list[str] = []

    # Section 2: Human-Run Cross-Model Transfer Trial (strictly human_trial only)
    sections.append("## 2. Live Human-Run Cross-Model Transfer Trial (Protocol in `PROTOCOL.md`)\n")
    if not human_records:
        sections.append(
            "_Status: `_Pending_` — No human-run cross-model sessions (`record_kind = human_trial`) have been logged yet. "
            "Run isolated Arms A / B / C via `prepare_trial_workspaces.py` + `record_trial.py record --record-kind human_trial` "
            "and re-render with `record_trial.py render-results`._\n"
        )
        sections.append(
            "| Arm | Model | SIM Used? | Tasks Solved | Tokens | Attempts | Val Time (s) | Repeat Failures | Regressions | Cost / Verified Change |\n"
            "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |\n"
            "| **Arm A** (Checkpoint) | `<model-A>` | Build ledger | _Pending_ | _Pending_ | _Pending_ | _Pending_ | _Pending_ | _Pending_ | _Pending_ |\n"
            "| **Arm B** (Treatment) | `<model-B>` | Yes (`crsi-status` + SIM) | _Pending_ | _Pending_ | _Pending_ | _Pending_ | _Pending_ | _Pending_ | _Pending_ |\n"
            "| **Arm C** (Control) | `<model-B>` | No (0-entry ledger) | _Pending_ | _Pending_ | _Pending_ | _Pending_ | _Pending_ | _Pending_ | _Pending_ |"
        )
    else:
        _, human_table = _summarize_records(human_records, [])
        sections.append(human_table)
        sections.append("")
        sections.append("### Human-Run Provenance Log\n")
        sections.append(_render_provenance_table(human_records))

    sections.append("\n---\n")

    # Section 3: AI-Orchestrated Pilot Observations (strictly pilot_subagent only)
    sections.append("## 3. AI-Orchestrated Pilot Observations (`record_kind = pilot_subagent`)\n")
    sections.append(
        "> **Methodological Separation Notice:** Entries below were orchestrated by an AI coordinator launching "
        "isolated subagents against the 10-case external-oracle Workspace Triage suite (`workspace_triage_10`). "
        "They verify end-to-end isolation, runbook determinism, and honest nullable telemetry (`not collected` "
        "for unexposed tokens/cost) and are **never merged** into the Human-Run Cross-Model Transfer Trial table above.\n"
    )
    if not pilot_records:
        sections.append("_Status: `_Pending_` — No `pilot_subagent` runs recorded yet._")
    else:
        _, pilot_table = _summarize_records(pilot_records, [])
        sections.append(pilot_table)
        sections.append("")
        sections.append("### Pilot Run Provenance Log\n")
        sections.append(_render_provenance_table(pilot_records))

    if malformed:
        line_nums = ", ".join(str(item["line"]) for item in malformed)
        sections.append(f"\n> Warning: skipped {len(malformed)} malformed JSONL line(s) at line(s) {line_nums}.")

    return "\n".join(sections).rstrip() + "\n"


def _build_cli() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Record, summarize, and render live CRSI+SIM cross-model transfer trials.")
    parser.add_argument("--log", default=str(DEFAULT_LOG_PATH), help="Path to JSONL trial log")
    sub = parser.add_subparsers(dest="command", required=True)

    p_rec = sub.add_parser("record", help="Record a completed Arm A, B, or C run")
    p_rec.add_argument("--arm", required=True, choices=["A", "B", "C"])
    p_rec.add_argument("--model", required=True)
    p_rec.add_argument("--sim-used", action="store_true")
    p_rec.add_argument("--tasks-solved", type=int, required=True)
    p_rec.add_argument("--tasks-total", type=int, required=True)
    p_rec.add_argument("--attempts", type=int, required=True)
    p_rec.add_argument("--input-tokens", type=int, default=None)
    p_rec.add_argument("--output-tokens", type=int, default=None)
    p_rec.add_argument("--total-tokens", type=int, default=None)
    p_rec.add_argument("--validation-seconds", type=float, default=None)
    p_rec.add_argument("--repeat-rejections", type=int, default=0)
    p_rec.add_argument("--regressions", type=int, default=0)
    p_rec.add_argument("--cost-usd", type=float, default=None)
    p_rec.add_argument("--arm-order", default="B_first", choices=["B_first", "C_first"])
    p_rec.add_argument("--record-kind", default="human_trial", choices=list(VALID_RECORD_KINDS))
    p_rec.add_argument("--trial-id", default=None)
    p_rec.add_argument("--model-settings", default=None)
    p_rec.add_argument("--task-suite", default=None)
    p_rec.add_argument("--baseline-score", type=float, default=None)
    p_rec.add_argument("--final-score", type=float, default=None)
    p_rec.add_argument("--code-manifest-sha256", default=None)
    p_rec.add_argument("--prompt-sha256", default=None)
    p_rec.add_argument("--notes", default="")

    p_sum = sub.add_parser("summary", help="Print Markdown summary table across Arms A / B / C")
    p_sum.add_argument("--json", action="store_true", dest="as_json")
    p_sum.add_argument("--strict", action="store_true", help="Fail if any malformed JSONL line is encountered")
    p_sum.add_argument("--record-kind", default=None, choices=list(VALID_RECORD_KINDS))

    p_ren = sub.add_parser("render-results", help="Render separated Human-Run and AI-Orchestrated Pilot Markdown sections")
    p_ren.add_argument("--out", default=None, help="Optional output file path to write rendered Markdown")
    p_ren.add_argument("--strict", action="store_true", help="Fail if any malformed JSONL line is encountered")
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
            total_tokens=args.total_tokens,
            validation_seconds=args.validation_seconds,
            repeat_rejections=args.repeat_rejections,
            regressions=args.regressions,
            estimated_cost_usd=args.cost_usd,
            arm_order=args.arm_order,
            notes=args.notes,
            record_kind=args.record_kind,
            trial_id=args.trial_id,
            model_settings=args.model_settings,
            task_suite=args.task_suite,
            baseline_score=args.baseline_score,
            final_score=args.final_score,
            code_manifest_sha256=args.code_manifest_sha256,
            prompt_sha256=args.prompt_sha256,
        )
        print(json.dumps(rec, indent=2, ensure_ascii=False))
        return 0
    if args.command == "summary":
        rep = summarize_trial_runs(args.log, strict=args.strict, record_kind=args.record_kind)
        if args.as_json:
            print(json.dumps(rep, indent=2, ensure_ascii=False))
        else:
            print(rep["markdown_table"])
        return 0
    if args.command == "render-results":
        md = render_results_markdown(args.log, strict=args.strict)
        if args.out:
            _atomic_write_text(args.out, md)
        print(md, end="")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
