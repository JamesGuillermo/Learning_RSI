"""Deterministic, auditable scorecard export (JSON, CSV, Markdown) — Plan 11, Phase 11.1.

100% zero-dependency Python 3.11+ stdlib (`< 450` lines):
- Exposes `build_auditable_scorecard(...)` as the canonical validated report dict for CLI and Phase 11.2 Proof UI.
- Preserves raw `numerator/denominator` counts, strict `null` / `"not_assessable"` telemetry (never coerced to `0`
  or `"pass"`), honest `evidence_tier`, anti-survivorship `timeout_count` + `exclusions`, and sanitized source links.
- Enforces fail-closed anti-laundering on `evidence_tier_override` and cross-platform LF (`\\n`) determinism.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import re
import tempfile
from typing import Any

from crsi_kit.control_observer import load_observer_records
from crsi_kit.learning_metrics import summarize_sim_ledger_learning_metrics
from crsi_kit.metrics import compute_ledger_metrics
from crsi_kit.sim_store import load_ledger
from crsi_kit.statistical_summary import (
    DEFAULT_BOOTSTRAP_RESAMPLES, DEFAULT_BOOTSTRAP_SEED, DEFAULT_CONFIDENCE_LEVEL,
    compute_conservative_statistical_summary,
)
from crsi_kit.trial_compare import (
    DEFAULT_MIN_ATTEMPTS_PER_ARM, DEFAULT_MIN_MATCHED_TASKS, EVIDENCE_TIER_RANK,
    INSUFFICIENT_EVIDENCE_LABEL, normalize_evidence_tier,
)

SCORECARD_SCHEMA_NAME = "crsi.auditable_scorecard.v1"
SCORECARD_SCHEMA_VERSION = "1.0"
NULL_TELEMETRY_CONTRACT = "strict_null_never_zero_or_pass"
NOT_ASSESSABLE = "not_assessable"

SCORECARD_CSV_COLUMNS: tuple[str, ...] = (
    "arm", "evidence_tier", "evidence_label", "inferential_stats_suppressed",
    "eligible_runs", "excluded_runs", "timeout_count", "timeout_rate", "timeout_display",
    "solved_count", "verified_observed", "verified_solve_rate", "verified_solve_display",
    "verified_score_mean", "repeat_error_count_mean",
    "zero_repeat_error_count", "zero_repeat_error_observed", "zero_repeat_error_rate", "zero_repeat_error_display",
    "unreverted_regression_count", "unreverted_regression_observed", "unreverted_regression_rate", "unreverted_regression_display",
    "wall_time_sec_mean", "wall_time_sec_per_solved_task",
    "actual_total_tokens_mean", "actual_tokens_per_solved_task",
    "actual_cost_usd_mean", "actual_cost_usd_per_solved_task",
    "estimated_tokens_mean", "estimated_tokens_per_solved_task",
    "cost_per_solved_task_null_reason", "token_estimate_mape", "source_artifacts",
)

__all__ = [
    "NOT_ASSESSABLE", "NULL_TELEMETRY_CONTRACT", "SCORECARD_CSV_COLUMNS",
    "SCORECARD_SCHEMA_NAME", "SCORECARD_SCHEMA_VERSION",
    "build_auditable_scorecard", "export_scorecard_csv",
    "export_scorecard_json", "export_scorecard_markdown", "write_scorecard_bundle",
]


def _write_utf8_lf_atomic(path: Path, text: str) -> None:
    dest = path.expanduser().resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)
    normalized = text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")
    fd, tmp_name = tempfile.mkstemp(prefix=f".{dest.name}.", suffix=".tmp", dir=str(dest.parent))
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(normalized)
        os.replace(tmp_name, dest)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _maybe_write(text: str, output_path: str | Path | None) -> str:
    if output_path is not None and str(output_path).strip() and str(output_path).strip() != "-":
        _write_utf8_lf_atomic(Path(str(output_path)), text)
    return text


def _sanitize_artifact_path(path: Path, project_root: Path | None) -> str:
    resolved = path.expanduser().resolve()
    if project_root is not None:
        try:
            return resolved.relative_to(project_root.expanduser().resolve()).as_posix()
        except ValueError:
            pass
    return resolved.name


def _describe_artifact(path: Path, role: str, project_root: Path | None) -> dict[str, Any]:
    resolved = path.expanduser().resolve()
    exists = resolved.is_file()
    sha256: str | None = None
    size_bytes: int | None = None
    if exists:
        digest = hashlib.sha256()
        size_bytes = 0
        with resolved.open("rb") as handle:
            for chunk in iter(lambda: handle.read(65536), b""):
                digest.update(chunk)
                size_bytes += len(chunk)
        sha256 = digest.hexdigest()
    return {
        "role": role, "path": _sanitize_artifact_path(resolved, project_root),
        "exists": exists, "sha256": sha256, "size_bytes": size_bytes,
    }


def _dedupe_and_sort_artifacts(artifacts: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    by_key: dict[tuple[str, str], dict[str, Any]] = {}
    for item in artifacts:
        role, rel_path = str(item.get("role") or "artifact"), str(item.get("path") or "")
        if rel_path:
            by_key[(role, rel_path)] = {
                "role": role, "path": rel_path, "exists": bool(item.get("exists", False)),
                "sha256": item.get("sha256"), "size_bytes": item.get("size_bytes"),
            }
    return [by_key[k] for k in sorted(by_key)]


def _validate_non_laundering_tier(
    requested_override: str | None, observed_tier: str, *, context_label: str,
) -> str | None:
    """Fail closed if `evidence_tier_override` attempts to upgrade above `observed_tier`."""
    if requested_override is None:
        return None
    normalized = normalize_evidence_tier(requested_override)
    if EVIDENCE_TIER_RANK[normalized] > EVIDENCE_TIER_RANK[observed_tier]:
        raise ValueError(
            f"Cannot upgrade evidence_tier from '{observed_tier}' to '{normalized}' ({context_label}): "
            "tier laundering is forbidden; --evidence-tier may only preserve or downgrade to a more conservative tier."
        )
    return normalized


_ARM_DIRECT_FIELDS: tuple[str, ...] = (
    "eligible_runs", "timeout_count", "timeout_rate", "solved_count", "verified_observed",
    "verified_solve_rate", "verified_score_mean", "repeat_error_count_mean",
    "zero_repeat_error_count", "zero_repeat_error_observed", "zero_repeat_error_rate",
    "unreverted_regression_count", "unreverted_regression_observed", "unreverted_regression_rate",
    "wall_time_sec_mean", "wall_time_sec_per_solved_task", "actual_total_tokens_mean",
    "actual_tokens_per_solved_task", "actual_cost_usd_mean", "actual_cost_usd_per_solved_task",
    "estimated_tokens_mean", "estimated_tokens_per_solved_task",
    "cost_per_solved_task_null_reason", "token_estimate_mape",
)


def _build_arm_rows(stat_report: Mapping[str, Any], source_paths: Sequence[str]) -> list[dict[str, Any]]:
    excluded_by_arm = Counter(str(e.get("arm") or "") for e in stat_report.get("exclusions") or [])
    rows: list[dict[str, Any]] = []
    for arm in sorted(stat_report["arms"]):
        s = stat_report["arms"][arm]
        row: dict[str, Any] = {
            "arm": arm, "evidence_tier": stat_report["evidence_tier"],
            "evidence_label": stat_report["evidence_label"],
            "inferential_stats_suppressed": bool(stat_report["inferential_stats_suppressed"]),
            "excluded_runs": max(int(s.get("excluded_runs") or 0), int(excluded_by_arm.get(arm, 0))),
            "timeout_display": s["timeout"]["display"],
            "verified_solve_display": s["verified_solve"]["display"],
            "zero_repeat_error_display": s["zero_repeat_error"]["display"],
            "unreverted_regression_display": s["unreverted_regression"]["display"],
            "source_artifact_links": list(source_paths),
        }
        for key in _ARM_DIRECT_FIELDS:
            row[key] = s[key]
        rows.append(row)
    return rows


def _build_pairwise_rows(stat_report: Mapping[str, Any]) -> list[dict[str, Any]]:
    inferential = stat_report.get("inferential_summaries")
    rows: list[dict[str, Any]] = []
    for pair_key in sorted(stat_report.get("pairwise_deltas") or {}):
        pair_data = stat_report["pairwise_deltas"][pair_key]
        inf_pair = (inferential or {}).get(pair_key) if isinstance(inferential, Mapping) else None
        for metric_key in sorted(pair_data["deltas"]):
            series = pair_data["deltas"][metric_key]
            inf_m = (inf_pair.get("metrics") or {}).get(metric_key) if isinstance(inf_pair, Mapping) else None
            rows.append({
                "pair_key": pair_key, "left_arm": pair_data["left_arm"], "right_arm": pair_data["right_arm"],
                "metric": metric_key, "direction": series["direction"],
                "observed": series["observed"], "paired_group_count": series["paired_group_count"],
                "mean_delta": series["mean"], "wins": series["wins"], "ties": series["ties"], "losses": series["losses"],
                "sign_test_p_value": inf_m["sign_test"]["p_value"] if inf_m else None,
                "bootstrap_ci_low": inf_m["bootstrap_ci"]["ci_low"] if inf_m else None,
                "bootstrap_ci_high": inf_m["bootstrap_ci"]["ci_high"] if inf_m else None,
            })
    return rows


def _build_ledger_summary(project_root: Path, ledger_name: str) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    ledger_path = project_root / ledger_name
    if not ledger_path.is_file():
        return None, None
    m = compute_ledger_metrics(project_root, ledger_name=ledger_name)["summary"]
    lrn = summarize_sim_ledger_learning_metrics(load_ledger(ledger_path).get("entries") or [])
    summary = {
        "ledger_path": _sanitize_artifact_path(ledger_path, project_root),
        **{k: m[k] for k in ("total_entries", "accepted", "rejected", "baseline", "overall_acceptance_rate", "code_accepted", "code_runs", "code_acceptance_rate", "docs_accepted", "docs_runs", "docs_acceptance_rate")},
        "post_hoc_fix_count": lrn["post_hoc_fix_count"],
        "post_hoc_rework_denominator": lrn["accepted_total"],
        "post_hoc_rework_rate": lrn["post_hoc_rework_rate"],
        "post_hoc_rework_display": lrn["post_hoc_rework"]["display"],
        "repeat_rejection_count": lrn["repeat_rejection_count"],
        "reuse_opportunities": lrn["reuse_opportunities"],
        "repeat_rejection_rate": lrn["repeat_rejection_rate"],
        "repeat_rejection_avoided_count": lrn["repeat_rejection_avoided_count"],
        "repeat_rejection_avoidance_rate": lrn["repeat_rejection_avoidance_rate"],
        "repeat_rejection_avoidance_display": lrn["repeat_rejection_avoidance"]["display"],
    }
    return summary, _describe_artifact(ledger_path, "sim_ledger", project_root)


def build_auditable_scorecard(
    *,
    observer_logs: str | Path | Sequence[str | Path] | None = None,
    project_dir: str | Path | None = None,
    ledger_name: str = "sim_ledger.json",
    include_ledger: bool = True,
    source_artifacts: Sequence[str | Path | Mapping[str, Any]] | None = None,
    title: str | None = None,
    generated_at: str | None = None,
    min_matched_tasks: int = DEFAULT_MIN_MATCHED_TASKS,
    min_attempts_per_arm: int = DEFAULT_MIN_ATTEMPTS_PER_ARM,
    evidence_tier_override: str | None = None,
    bootstrap_seed: int = DEFAULT_BOOTSTRAP_SEED,
    bootstrap_resamples: int = DEFAULT_BOOTSTRAP_RESAMPLES,
    confidence_level: float = DEFAULT_CONFIDENCE_LEVEL,
) -> dict[str, Any]:
    """Build a canonical, auditable scorecard dict for CLI export and Phase 11.2 Proof UI."""
    project_root = Path(project_dir).expanduser().resolve() if project_dir is not None else None
    log_list = [] if observer_logs is None else ([observer_logs] if isinstance(observer_logs, (str, Path)) else list(observer_logs))

    artifacts: list[dict[str, Any]] = []
    for extra in source_artifacts or ():
        if isinstance(extra, Mapping):
            artifacts.append(_describe_artifact(Path(str(extra.get("path") or "")), str(extra.get("role") or "artifact"), project_root))
        else:
            artifacts.append(_describe_artifact(Path(extra), "artifact", project_root))

    ledger_summary: dict[str, Any] | None = None
    if include_ledger and project_root is not None:
        ledger_summary, ledger_art = _build_ledger_summary(project_root, ledger_name)
        if ledger_art is not None:
            artifacts.append(ledger_art)

    if log_list:
        records: list[dict[str, Any]] = []
        for log_item in log_list:
            resolved_log = Path(log_item).expanduser().resolve()
            artifacts.append(_describe_artifact(resolved_log, "observer_log", project_root))
            records.extend(load_observer_records(resolved_log))

        common_kw = dict(
            min_matched_tasks=min_matched_tasks, min_attempts_per_arm=min_attempts_per_arm,
            bootstrap_seed=bootstrap_seed, bootstrap_resamples=bootstrap_resamples,
            confidence_level=confidence_level,
        )
        base_report = compute_conservative_statistical_summary(records, evidence_tier_override=None, **common_kw)
        safe_override = _validate_non_laundering_tier(
            evidence_tier_override, base_report["evidence_tier"], context_label="observer_logs",
        )
        stat_report = (
            base_report if safe_override is None or safe_override == base_report["evidence_tier"]
            else compute_conservative_statistical_summary(records, evidence_tier_override=safe_override, **common_kw)
        )
        sorted_artifacts = _dedupe_and_sort_artifacts(artifacts)
        exclusions = sorted(
            stat_report["exclusions"],
            key=lambda e: (str(e.get("run_id") or ""), str(e.get("arm") or ""), str(e.get("task_id") or "")),
        )
        counts = stat_report["counts"]
        return {
            "schema": SCORECARD_SCHEMA_NAME, "schema_version": SCORECARD_SCHEMA_VERSION,
            "title": title or "CRSI Auditable Benchmark Scorecard", "generated_at": generated_at,
            "null_telemetry_contract": NULL_TELEMETRY_CONTRACT,
            "evidence_tier": stat_report["evidence_tier"],
            "evidence_tiers_observed": stat_report["evidence_tiers_observed"],
            "evidence_label": stat_report["evidence_label"],
            "is_sufficient": bool(stat_report["is_sufficient"]),
            "inferential_stats_suppressed": bool(stat_report["inferential_stats_suppressed"]),
            "insufficiency_reasons": list(stat_report["insufficiency_reasons"]),
            "anti_survivorship": {
                "eligible_runs": counts["eligible_runs"], "timeout_count": counts["timeout_count"],
                "exclusions_count": counts["exclusions"], "mismatched_groups_count": counts["mismatched_groups"],
                "policy": "timed_out runs counted as verified_passed=False with elapsed time/cost included; non-timeout failures listed in exclusions",
            },
            "counts": dict(counts),
            "arm_rows": _build_arm_rows(stat_report, [a["path"] for a in sorted_artifacts]),
            "pairwise_rows": _build_pairwise_rows(stat_report),
            "ledger_summary": ledger_summary, "exclusions": exclusions,
            "source_artifacts": sorted_artifacts, "scope_caveats": list(stat_report["scope_caveats"]),
        }

    safe_fallback = _validate_non_laundering_tier(
        evidence_tier_override, "dev_signal", context_label="ledger_only_no_observer_logs",
    )
    sorted_artifacts = _dedupe_and_sort_artifacts(artifacts)
    return {
        "schema": SCORECARD_SCHEMA_NAME, "schema_version": SCORECARD_SCHEMA_VERSION,
        "title": title or "CRSI Auditable Scorecard (Ledger-Only / No Observer Runs)", "generated_at": generated_at,
        "null_telemetry_contract": NULL_TELEMETRY_CONTRACT,
        "evidence_tier": safe_fallback or "dev_signal", "evidence_tiers_observed": [],
        "evidence_label": INSUFFICIENT_EVIDENCE_LABEL, "is_sufficient": False,
        "inferential_stats_suppressed": True, "insufficiency_reasons": ["no_observer_logs_provided"],
        "anti_survivorship": {
            "eligible_runs": None, "timeout_count": None, "exclusions_count": None, "mismatched_groups_count": None,
            "policy": "no observer logs provided; anti-survivorship counts remain strictly null (not_assessable)",
        },
        "counts": {
            "matched_tasks": None, "matched_groups": None, "min_attempts_per_arm_observed": None,
            "eligible_runs": None, "timeout_count": None, "exclusions": None, "mismatched_groups": None,
        },
        "arm_rows": [], "pairwise_rows": [], "ledger_summary": ledger_summary, "exclusions": [],
        "source_artifacts": sorted_artifacts,
        "scope_caveats": [
            "No observer JSONL logs were provided; arm-level benchmark metrics and inferential statistics remain strictly null (not_assessable).",
            "SIM ledger summary reflects local development history only (evidence_tier=dev_signal) and is not a matched multi-arm benchmark.",
        ],
    }


def export_scorecard_json(scorecard: Mapping[str, Any], *, output_path: str | Path | None = None) -> str:
    """Serialize an auditable scorecard as canonical sorted-key UTF-8 JSON (`allow_nan=False`, LF)."""
    return _maybe_write(json.dumps(dict(scorecard), indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n", output_path)


def export_scorecard_csv(scorecard: Mapping[str, Any], *, output_path: str | Path | None = None) -> str:
    """Serialize arm scorecard rows as RFC-4180 CSV with strict LF line endings and `None` -> `""`."""
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=SCORECARD_CSV_COLUMNS, extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    source_joined = "; ".join(a["path"] for a in scorecard.get("source_artifacts") or [])
    arm_rows = list(scorecard.get("arm_rows") or [])
    if not arm_rows:
        empty_row: dict[str, Any] = {col: "" for col in SCORECARD_CSV_COLUMNS}
        empty_row.update({
            "arm": NOT_ASSESSABLE, "evidence_tier": scorecard.get("evidence_tier") or "",
            "evidence_label": scorecard.get("evidence_label") or "",
            "inferential_stats_suppressed": bool(scorecard.get("inferential_stats_suppressed", True)),
            "source_artifacts": source_joined,
        })
        writer.writerow(empty_row)
    else:
        for row in sorted(arm_rows, key=lambda r: str(r.get("arm") or "")):
            csv_row = {col: ("" if row.get(col) is None else row.get(col)) for col in SCORECARD_CSV_COLUMNS}
            csv_row["source_artifacts"] = "; ".join(row.get("source_artifact_links") or []) or source_joined
            writer.writerow(csv_row)
    return _maybe_write(buf.getvalue(), output_path)


def _md_val(value: Any) -> str:
    return "`null`" if value is None else re.sub(r"[\r\n]+", " ", str(value)).strip().replace("|", "\\|")


def export_scorecard_markdown(scorecard: Mapping[str, Any], *, output_path: str | Path | None = None) -> str:
    """Render an auditable Markdown scorecard preserving raw counts, `null`s, evidence tier, and source links."""
    anti = scorecard["anti_survivorship"]
    lines = [
        f"# {scorecard['title']}", "",
        f"- **Schema:** `{scorecard['schema']}` v`{scorecard['schema_version']}`",
        f"- **Evidence Tier:** `{scorecard['evidence_tier']}` (`{scorecard['evidence_label']}`)",
        f"- **Inferential Stats Suppressed:** `{scorecard['inferential_stats_suppressed']}` (`is_sufficient={scorecard['is_sufficient']}`)",
        f"- **Anti-Survivorship (Eligible / Timeouts / Exclusions / Mismatches):** {_md_val(anti['eligible_runs'])} / {_md_val(anti['timeout_count'])} / {_md_val(anti['exclusions_count'])} / {_md_val(anti['mismatched_groups_count'])}",
        f"- **Null Telemetry Contract:** `{scorecard['null_telemetry_contract']}` (unknown values remain `null`, never `0` or `pass`)",
    ]
    if scorecard.get("generated_at") is not None:
        lines.append(f"- **Generated At:** `{scorecard['generated_at']}`")
    if scorecard.get("insufficiency_reasons"):
        lines.append(f"- **Insufficiency Reasons:** {', '.join(scorecard['insufficiency_reasons'])}")

    lines.extend(["", "## Arm Scorecard (Raw Counts & Strict Null Telemetry)", ""])
    arm_rows = sorted(scorecard.get("arm_rows") or [], key=lambda r: str(r.get("arm") or ""))
    if not arm_rows:
        lines.append(f"_No observer arm runs available (`{NOT_ASSESSABLE}`; all arm telemetry remains `null`)._")
    else:
        lines.append("| Arm | Eligible | Excl | Timeouts | Verified Solve (num/den) | Repeat Err Mean | Unreverted Reg | Actual Tok/Solved | Actual USD/Solved | Est Tok/Solved |")
        lines.append("| :--- | ---: | ---: | ---: | :--- | ---: | :--- | ---: | ---: | ---: |")
        for r in arm_rows:
            lines.append(
                f"| `{_md_val(r['arm'])}` | {_md_val(r['eligible_runs'])} | {_md_val(r['excluded_runs'])} "
                f"| {_md_val(r['timeout_count'])} | {_md_val(r['verified_solve_display'])} "
                f"| {_md_val(r['repeat_error_count_mean'])} | {_md_val(r['unreverted_regression_display'])} "
                f"| {_md_val(r['actual_tokens_per_solved_task'])} | {_md_val(r['actual_cost_usd_per_solved_task'])} "
                f"| {_md_val(r['estimated_tokens_per_solved_task'])} |"
            )

    pairwise_rows = list(scorecard.get("pairwise_rows") or [])
    if pairwise_rows:
        lines.extend(["", "## Pairwise Matched Deltas", "", "| Pair | Metric | Obs/Groups | Mean Delta | W/T/L | Sign Test p | Bootstrap CI |", "| :--- | :--- | ---: | ---: | :--- | ---: | :--- |"])
        for p in pairwise_rows:
            ci = "`null`" if p["bootstrap_ci_low"] is None else f"[{p['bootstrap_ci_low']}, {p['bootstrap_ci_high']}]"
            lines.append(
                f"| `{_md_val(p['pair_key'])}` | `{_md_val(p['metric'])}` | {p['observed']}/{p['paired_group_count']} "
                f"| {_md_val(p['mean_delta'])} | {p['wins']}/{p['ties']}/{p['losses']} | {_md_val(p['sign_test_p_value'])} | {ci} |"
            )

    ledger = scorecard.get("ledger_summary")
    if isinstance(ledger, Mapping):
        lines.extend([
            "", "## SIM Ledger Summary (Dev Signal)", "",
            "| Metric | Raw Count (num/den) | Rate |", "| :--- | :--- | ---: |",
            f"| Code Acceptance | {ledger['code_accepted']}/{ledger['code_runs']} | {_md_val(ledger['code_acceptance_rate'])} |",
            f"| Docs Acceptance | {ledger['docs_accepted']}/{ledger['docs_runs']} | {_md_val(ledger['docs_acceptance_rate'])} |",
            f"| Post-Hoc Rework | {ledger['post_hoc_fix_count']}/{ledger['post_hoc_rework_denominator']} | {_md_val(ledger['post_hoc_rework_rate'])} |",
            f"| Repeat-Rejection Avoidance | {ledger['repeat_rejection_avoided_count']}/{ledger['reuse_opportunities']} | {_md_val(ledger['repeat_rejection_avoidance_rate'])} |",
        ])

    exclusions = list(scorecard.get("exclusions") or [])
    lines.extend(["", "## Exclusions (Anti-Survivorship Audit)", ""])
    lines.extend(
        ["_0 non-timeout exclusions recorded._"] if not exclusions else [
            f"- `{_md_val(e.get('run_id'))}` · arm=`{_md_val(e.get('arm'))}` · task=`{_md_val(e.get('task_id'))}` · status=`{_md_val(e.get('status'))}`"
            for e in exclusions
        ]
    )

    lines.extend(["", "## Source Artifacts", ""])
    arts = list(scorecard.get("source_artifacts") or [])
    lines.extend(
        ["_No source artifacts linked._"] if not arts else [
            f"- `{a['role']}`: [{a['path']}]({a['path']}) (sha256={'`' + a['sha256'][:12] + '`' if a.get('sha256') else '`null`'}, size={str(a['size_bytes']) + ' B' if a.get('size_bytes') is not None else '`null`'}, exists={a['exists']})"
            for a in arts
        ]
    )

    lines.extend(["", "## Scope Caveats", ""])
    lines.extend(f"- {c}" for c in scorecard.get("scope_caveats") or [])
    return _maybe_write("\n".join(lines) + "\n", output_path)


def write_scorecard_bundle(scorecard: Mapping[str, Any], out_dir: str | Path) -> dict[str, str]:
    """Atomically write `scorecard.json`, `scorecard.csv`, and `SCORECARD.md` into `out_dir`."""
    dest_dir = Path(out_dir).expanduser().resolve()
    dest_dir.mkdir(parents=True, exist_ok=True)
    paths = {"json": dest_dir / "scorecard.json", "csv": dest_dir / "scorecard.csv", "md": dest_dir / "SCORECARD.md"}
    export_scorecard_json(scorecard, output_path=paths["json"])
    export_scorecard_csv(scorecard, output_path=paths["csv"])
    export_scorecard_markdown(scorecard, output_path=paths["md"])
    return {k: str(v) for k, v in paths.items()}
