"""Reporting-analyst-grade CRSI metrics, run categorization, and gist replay export.

100% zero-dependency Python 3.11+ stdlib (`<= 350` lines):
- Deterministic `change_category` classification (`code | tests | eval | docs | mixed`)
- Bug-free `post_hoc_fix_count` detection (zero false positives on feature names containing `FIX`)
- Flat 1-row-per-run analytics dataset export (CSV / JSON) separating Code vs. Docs acceptance
- Token-efficient 5W1H Conversation & Idea Replay export from `gists.jsonl` (Markdown / CSV)
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
import re
from typing import Any

from crsi_kit.sim_store import atomic_write_text, load_ledger

CHARS_PER_TOKEN = 4
VALID_CHANGE_CATEGORIES = ("code", "tests", "eval", "docs", "mixed")

METRICS_CSV_COLUMNS = (
    "id", "timestamp", "problem_id", "change_category", "verdict", "model",
    "baseline_score", "candidate_score", "score_delta", "eval_duration_ms",
    "is_post_hoc_fix", "ledger_tokens_est", "status_brief_tokens_est", "tokens_saved_pct",
)
GIST_CSV_COLUMNS = (
    "gist_id", "created_at", "kind", "status", "epistemic_status", "source_mode",
    "recurrence_count", "concept_tags", "summary", "open_question", "note",
    "revises", "revised_by", "reference_url",
)

_DOCS_EXTENSIONS = {".md", ".txt", ".rst", ".html", ".htm"}
_DOCS_BASENAMES = {
    "readme", "license", "changelog", ".gitignore", "active_plan.json",
    "sim_ledger.md", "agents.md", "claude.md", "start_prompt.md",
}
_TEST_FILE_RE = re.compile(r"(?:^test_.*|_test\.py|\.(?:test|spec)\.[jt]sx?)$", re.IGNORECASE)
_FALSE_POSITIVE_FIX_RE = re.compile(
    r"(?:post[_\-\s]?hoc[_\-\s]?fix(?:[_\-\s]?(?:metric|count))?|"
    r"fix[_\-\s]?(?:metric|count)|fixture|prefix|suffix|infix|affix)",
    re.IGNORECASE,
)
_PID_FIX_RE = re.compile(
    r"(?:^|[_\-\s])(?:bug|bugfix|hotfix|regression|revert|fix)(?:$|[_\-\s])",
    re.IGNORECASE,
)
_RATIONALE_FIX_RE = re.compile(
    r"\b(?:bugfix|hotfix|regression|revert(?:ed|ing)?|crash(?:es|ed|ing)?|broken|"
    r"race\s+condition|fix(?:es|ed|ing)?\s+(?:a\s+|the\s+|bug|crash|race|regression|"
    r"broken|error|failure|issue|leak|flaky|hang|deadlock|permissionerror|typeerror|"
    r"keyerror|valueerror))\b",
    re.IGNORECASE,
)


_SIM_ID_NUM_RE = re.compile(r"^SIM-(\d+)$", re.IGNORECASE)


def metrics_row_sort_key(row: dict[str, Any]) -> tuple[str, int, str]:
    """Documented stable sort key for metrics rows: (timestamp, numeric_sim_id, id)."""
    ts = str(row.get("timestamp") or "")
    rid = str(row.get("id") or "")
    match = _SIM_ID_NUM_RE.match(rid)
    num = int(match.group(1)) if match else 0
    return (ts, num, rid)


def gist_sort_key(gist: dict[str, Any]) -> tuple[str, str]:
    """Documented stable sort key for generalized gists: (created_at, gist_id)."""
    return (str(gist.get("created_at") or ""), str(gist.get("gist_id") or ""))


def _format_concept_tags(raw_tags: Any) -> str:
    if isinstance(raw_tags, list):
        return ", ".join(sorted(str(t) for t in raw_tags))
    return str(raw_tags or "")


def _split_targets(target: str | list[str] | tuple[str, ...] | None) -> list[str]:
    if not target:
        return []
    raw = target.split(",") if isinstance(target, str) else [str(item) for item in target]
    out: list[str] = []
    for item in raw:
        norm = item.strip().replace("\\", "/").lstrip("./")
        if norm and norm not in out:
            out.append(norm)
    return out


def _classify_single_path(path_str: str) -> str:
    norm = path_str.strip().replace("\\", "/").lstrip("./").lower()
    if not norm:
        return "code"
    name = norm.rsplit("/", 1)[-1]
    if norm.startswith("eval_suite/") or "/eval_suite/" in norm or name in ("eval.py", "harness_eval.py"):
        return "eval"
    if norm.startswith("tests/") or "/tests/" in norm or _TEST_FILE_RE.search(name):
        return "tests"
    suffix = "." + name.rsplit(".", 1)[-1] if "." in name else ""
    if (
        norm.startswith("docs/") or "/docs/" in norm or suffix in _DOCS_EXTENSIONS
        or name in _DOCS_BASENAMES or name.startswith("readme.")
    ):
        return "docs"
    return "code"


def classify_change_category(target: str | list[str] | tuple[str, ...] | None) -> str:
    """Deterministically classify target path(s) into `code | tests | eval | docs | mixed`."""
    paths = _split_targets(target)
    if not paths:
        return "code"
    cats = {_classify_single_path(p) for p in paths}
    return next(iter(cats)) if len(cats) == 1 else "mixed"


def _touches_code(target: str | list[str] | tuple[str, ...] | None) -> bool:
    paths = _split_targets(target)
    return True if not paths else any(_classify_single_path(p) == "code" for p in paths)


def is_post_hoc_fix_entry(entry: dict[str, Any], prior_accepted_targets: set[str]) -> bool:
    """Return True only for genuine post-acceptance bug-fix follow-ups on previously accepted targets."""
    if not isinstance(entry, dict) or entry.get("verdict") not in ("Accepted", "Rejected"):
        return False
    targets = {p.lower() for p in _split_targets(entry.get("target"))}
    if not targets or not (targets & prior_accepted_targets):
        return False
    cleaned_pid = _FALSE_POSITIVE_FIX_RE.sub(" ", str(entry.get("problem_id") or ""))
    cleaned_rat = _FALSE_POSITIVE_FIX_RE.sub(" ", str(entry.get("rationale") or ""))
    return bool(_PID_FIX_RE.search(cleaned_pid) or _RATIONALE_FIX_RE.search(cleaned_rat))


def detect_post_hoc_fixes(entries: list[dict[str, Any]]) -> dict[str, bool]:
    """Chronologically detect genuine post-hoc fixes across ledger entries (zero future leakage)."""
    prior_accepted_targets: set[str] = set()
    flags: dict[str, bool] = {}
    for idx, entry in enumerate(entries):
        eid = str(entry.get("id") or f"idx-{idx}")
        flags[eid] = is_post_hoc_fix_entry(entry, prior_accepted_targets)
        if entry.get("verdict") == "Accepted":
            prior_accepted_targets.update(p.lower() for p in _split_targets(entry.get("target")))
    return flags


def is_ml_holdout_calibrated(entries: list[dict[str, Any]]) -> bool:
    """Return True only when ML walk-forward holdout is available with positive precision/recall and Brier < 0.25."""
    try:
        from crsi_kit.ml_advisor import evaluate_ml_holdout

        labeled = [e for e in entries if isinstance(e, dict) and e.get("verdict") in ("Accepted", "Rejected")]
        holdout = evaluate_ml_holdout(labeled)
    except Exception:  # noqa: BLE001
        return False
    if not holdout or not holdout.get("available"):
        return False
    rec, prec, brier = holdout.get("recall"), holdout.get("precision"), holdout.get("brier_score")
    return (
        isinstance(rec, (int, float)) and rec > 0.0
        and isinstance(prec, (int, float)) and prec > 0.0
        and isinstance(brier, (int, float)) and brier < 0.25
    )


def estimate_tokens(text: str) -> int:
    """Estimate token count using CRSI's consistent `~4 chars/token` heuristic."""
    return max(1, (len(text) + CHARS_PER_TOKEN - 1) // CHARS_PER_TOKEN) if text else 0


def _safe_rate(num: int, den: int) -> float | None:
    return round(num / den, 4) if den > 0 else None


def _estimate_status_brief_tokens(root: Path, ledger_name: str, status_budget: int) -> int:
    try:
        from crsi_kit.status import collect_status, render_status_markdown

        brief = render_status_markdown(collect_status(root, ledger_name=ledger_name), context_budget=status_budget)
        return estimate_tokens(brief)
    except Exception:  # noqa: BLE001
        return max(1, int(status_budget))


def compute_ledger_metrics(
    project_dir: str | Path = ".",
    *,
    ledger_name: str = "sim_ledger.json",
    status_budget: int = 800,
) -> dict[str, Any]:
    """Build flat 1-row-per-run analytics records and honest Code vs. Docs summary KPIs."""
    root = Path(project_dir).resolve()
    ledger_path = root / ledger_name
    if ledger_path.exists():
        data = load_ledger(ledger_path)
        raw_ledger_tokens = estimate_tokens(ledger_path.read_text(encoding="utf-8", errors="replace"))
    else:
        data, raw_ledger_tokens = {"entries": []}, 0

    entries = [e for e in (data.get("entries") or []) if isinstance(e, dict)]
    fix_flags = detect_post_hoc_fixes(entries)
    brief_tokens_total = _estimate_status_brief_tokens(root, ledger_name, status_budget) if entries else 0

    by_category: dict[str, dict[str, Any]] = {
        cat: {"total": 0, "accepted": 0, "rejected": 0, "acceptance_rate": None}
        for cat in VALID_CHANGE_CATEGORIES
    }
    accepted_total = rejected_total = baseline_total = 0
    code_accepted = code_rejected = docs_accepted = docs_rejected = repeat_rejection_count = 0
    seen_rejected_pids: set[str] = set()
    rows: list[dict[str, Any]] = []
    cum_chars = 80

    for idx, entry in enumerate(entries):
        eid = str(entry.get("id") or f"idx-{idx}")
        raw_cat = str(entry.get("change_category") or "").strip().lower()
        cat = raw_cat if raw_cat in VALID_CHANGE_CATEGORIES else classify_change_category(entry.get("target"))
        verdict = str(entry.get("verdict") or "")
        pid = str(entry.get("problem_id") or "")

        by_category[cat]["total"] += 1
        if verdict == "Accepted":
            accepted_total += 1
            by_category[cat]["accepted"] += 1
        elif verdict == "Rejected":
            rejected_total += 1
            by_category[cat]["rejected"] += 1
            if pid and pid in seen_rejected_pids:
                repeat_rejection_count += 1
            if pid:
                seen_rejected_pids.add(pid)
        elif verdict == "Baseline":
            baseline_total += 1

        if verdict in ("Accepted", "Rejected"):
            if cat == "code" or (cat == "mixed" and _touches_code(entry.get("target"))):
                code_accepted += int(verdict == "Accepted")
                code_rejected += int(verdict == "Rejected")
            elif cat == "docs":
                docs_accepted += int(verdict == "Accepted")
                docs_rejected += int(verdict == "Rejected")

        cum_chars += len(json.dumps(entry, sort_keys=True, ensure_ascii=False)) + 4
        row_ledger_toks = max(1, (cum_chars + CHARS_PER_TOKEN - 1) // CHARS_PER_TOKEN)
        row_brief_toks = min(row_ledger_toks, brief_tokens_total) if brief_tokens_total else 0
        row_saved = round(max(0.0, (1.0 - row_brief_toks / row_ledger_toks) * 100.0), 1) if row_ledger_toks else 0.0
        rows.append(
            {
                "id": eid,
                "timestamp": entry.get("timestamp") or "",
                "problem_id": pid,
                "change_category": cat,
                "verdict": verdict,
                "model": entry.get("model") or "",
                "baseline_score": entry.get("baseline_score"),
                "candidate_score": entry.get("candidate_score"),
                "score_delta": entry.get("score_delta"),
                "eval_duration_ms": entry.get("eval_duration_ms"),
                "is_post_hoc_fix": bool(fix_flags.get(eid, False)),
                "ledger_tokens_est": row_ledger_toks,
                "status_brief_tokens_est": row_brief_toks,
                "tokens_saved_pct": row_saved,
            }
        )

    for bucket in by_category.values():
        bucket["acceptance_rate"] = _safe_rate(bucket["accepted"], bucket["accepted"] + bucket["rejected"])

    ledger_toks = raw_ledger_tokens or (rows[-1]["ledger_tokens_est"] if rows else 0)
    saved_pct = round(max(0.0, (1.0 - brief_tokens_total / ledger_toks) * 100.0), 1) if ledger_toks else 0.0
    summary = {
        "ledger": str(ledger_path),
        "total_entries": len(entries),
        "accepted": accepted_total,
        "rejected": rejected_total,
        "baseline": baseline_total,
        "overall_acceptance_rate": _safe_rate(accepted_total, accepted_total + rejected_total),
        "code_runs": code_accepted + code_rejected,
        "code_accepted": code_accepted,
        "code_rejected": code_rejected,
        "code_acceptance_rate": _safe_rate(code_accepted, code_accepted + code_rejected),
        "docs_runs": docs_accepted + docs_rejected,
        "docs_accepted": docs_accepted,
        "docs_rejected": docs_rejected,
        "docs_acceptance_rate": _safe_rate(docs_accepted, docs_accepted + docs_rejected),
        "by_category": by_category,
        "post_hoc_fix_count": sum(1 for v in fix_flags.values() if v),
        "repeat_rejection_count": repeat_rejection_count,
        "ledger_tokens_est": ledger_toks,
        "status_brief_tokens_est": brief_tokens_total,
        "tokens_saved_pct": saved_pct,
    }
    return {"summary": summary, "rows": rows}


def _maybe_write(text: str, output_path: str | Path | None) -> str:
    if output_path is not None and str(output_path).strip() and str(output_path).strip() != "-":
        dest = Path(str(output_path)).expanduser().resolve()
        dest.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(dest, text)
    return text


def export_metrics_json(
    report: dict[str, Any],
    *,
    output_path: str | Path | None = None,
    sort_rows: bool = True,
) -> str:
    """Serialize a metrics report as canonical sorted-key UTF-8 JSON with stably ordered rows."""
    payload = dict(report)
    if sort_rows and isinstance(payload.get("rows"), list):
        payload["rows"] = sorted(
            (r for r in payload["rows"] if isinstance(r, dict)),
            key=metrics_row_sort_key,
        )
    text = json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    return _maybe_write(text, output_path)


def export_metrics_csv(
    rows: list[dict[str, Any]],
    *,
    output_path: str | Path | None = None,
    sort_rows: bool = True,
) -> str:
    """Serialize flat metrics rows as RFC-4180 CSV (stably sorted by `metrics_row_sort_key` by default)."""
    ordered = sorted(rows, key=metrics_row_sort_key) if sort_rows else list(rows)
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=METRICS_CSV_COLUMNS, extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    for row in ordered:
        writer.writerow({k: ("" if row.get(k) is None else row.get(k)) for k in METRICS_CSV_COLUMNS})
    return _maybe_write(buf.getvalue(), output_path)


def _md_cell(value: Any) -> str:
    return re.sub(r"[\r\n]+", " ", str(value or "")).strip().replace("|", "\\|")


def export_gists_csv(
    gists: list[dict[str, Any]],
    *,
    output_path: str | Path | None = None,
    sort_rows: bool = True,
) -> str:
    """Export Generalized Gists as a flat RFC-4180 CSV dataset (stably sorted by `gist_sort_key` by default)."""
    ordered = sorted(gists, key=gist_sort_key) if sort_rows else list(gists)
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=GIST_CSV_COLUMNS, extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    for g in ordered:
        writer.writerow(
            {
                "gist_id": g.get("gist_id") or "",
                "created_at": g.get("created_at") or "",
                "kind": g.get("kind") or "",
                "status": g.get("status") or "",
                "epistemic_status": g.get("epistemic_status") or "",
                "source_mode": g.get("source_mode") or "",
                "recurrence_count": g.get("recurrence_count", 1),
                "concept_tags": _format_concept_tags(g.get("concept_tags")),
                "summary": g.get("summary") or "",
                "open_question": g.get("open_question") or "",
                "note": g.get("note") or "",
                "revises": g.get("revises") or "",
                "revised_by": g.get("revised_by") or "",
                "reference_url": g.get("reference_url") or "",
            }
        )
    return _maybe_write(buf.getvalue(), output_path)


def export_gists_markdown(
    gists: list[dict[str, Any]],
    *,
    output_path: str | Path | None = None,
    sort_rows: bool = True,
) -> str:
    """Render a compact, token-efficient 5W1H Markdown replay table (stably sorted by `gist_sort_key` by default)."""
    ordered = sorted(gists, key=gist_sort_key) if sort_rows else list(gists)
    lines = [
        "# CRSI Conversation & Idea Replay Log",
        "",
        f"_Entries: {len(ordered)} (distilled Fuzzy-Trace gists; never raw transcripts)_",
        "",
    ]
    if not ordered:
        lines.append("_No generalized gists found._")
    else:
        lines.append("| ID | When | Kind | Epistemic | xN | Concepts (Where) | Summary (What/Why/How) | Open Question |")
        lines.append("| --- | --- | --- | --- | ---: | --- | --- | --- |")
        for g in ordered:
            when = str(g.get("created_at") or "")[:10]
            tags = _format_concept_tags(g.get("concept_tags"))
            lines.append(
                f"| {_md_cell(g.get('gist_id'))} | {_md_cell(when)} | {_md_cell(g.get('kind'))} "
                f"| {_md_cell(g.get('epistemic_status'))} | {int(g.get('recurrence_count') or 1)} "
                f"| {_md_cell(tags)} | {_md_cell(g.get('summary'))} | {_md_cell(g.get('open_question') or '')} |"
            )
    return _maybe_write("\n".join(lines) + "\n", output_path)
