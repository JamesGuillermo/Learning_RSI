"""Plan 10 Phase 10.4 — Deterministic Blind Human Audit Packet Builder, Validator & Unblinder.

Zero-dependency Python 3.11+ stdlib module. Separates deterministic facts,
model rationale (`null` when uncollected), and human judgment; enforces strict
blinding anti-leakage checks, `"not_assessable"` / `null` preservation, fail-closed
sealed-before-unblinding gating, and explicit multi-rater disagreement reporting.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import statistics
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "1.0"
DEFAULT_SEED = 20261213
DIMENSIONS: tuple[str, ...] = (
    "correctness",
    "evidence_use",
    "maintainability",
    "causal_explanation",
)
NOT_ASSESSABLE = "not_assessable"

# Forbidden substrings (case-insensitive) that reveal arm identity or internal
# arm-fingerprinting telemetry in blinded packets, templates, or Markdown.
FORBIDDEN_SUBSTRINGS: tuple[str, ...] = (
    "arm_a_control",
    "arm_b_fts5",
    "arm_c_full_crsi",
    "arm_a",
    "arm_b",
    "arm_c",
    "zero-memory",
    "zero_memory",
    "fts5",
    "full_crsi",
    "full crsi",
    "crsi_rules",
    "global_rules",
    "sim_ledger",
    "memory_reads_disabled",
    "memory_reads_count",
    "rule_store",
    "memory_index",
)

# Forbidden whole-word tokens (case-insensitive) to avoid false positives on
# unrelated substrings while still blocking short arm labels and run_id prefixes.
FORBIDDEN_WORD_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("control", re.compile(r"\bcontrol\b", re.IGNORECASE)),
    ("obs_run_id", re.compile(r"\bobs_\d{8}t\d{6}z_[0-9a-f]+\b", re.IGNORECASE)),
)


def canonical_json_bytes(obj: Any) -> bytes:
    """Serialize *obj* to canonical UTF-8 JSON bytes for deterministic hashing."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def compute_packet_sha256(packet: dict[str, Any]) -> str:
    """Compute SHA-256 over the packet payload excluding the `packet_sha256` field."""
    body = {k: v for k, v in packet.items() if k != "packet_sha256"}
    return hashlib.sha256(canonical_json_bytes(body)).hexdigest()


def find_blinding_leaks(payload: Any) -> list[str]:
    """Return sorted list of detected arm-identity or fingerprint leaks in *payload*."""
    text = payload if isinstance(payload, str) else json.dumps(payload, sort_keys=True, ensure_ascii=False)
    lower = text.lower()
    leaks: set[str] = set()
    for token in FORBIDDEN_SUBSTRINGS:
        if token in lower:
            leaks.add(f"substring:{token}")
    for label, pattern in FORBIDDEN_WORD_PATTERNS:
        if pattern.search(text):
            leaks.add(f"pattern:{label}")
    return sorted(leaks)


def assert_no_blinding_leaks(payload: Any, *, context: str = "blinded_artifact") -> None:
    """Raise ValueError if any arm identity or arm-fingerprinting marker leaks."""
    leaks = find_blinding_leaks(payload)
    if leaks:
        raise ValueError(f"Blinding leak detected in {context}: {', '.join(leaks)}")


def _is_valid_score_value(value: Any) -> bool:
    """Allow strictly integer 1..5 (not bool) or literal 'not_assessable'."""
    if value == NOT_ASSESSABLE:
        return True
    if isinstance(value, bool):
        return False
    return isinstance(value, int) and 1 <= value <= 5


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as fh:
        for line_no, raw in enumerate(fh, start=1):
            stripped = raw.strip()
            if not stripped:
                continue
            try:
                rows.append(json.loads(stripped))
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSONL at {path}:{line_no}: {exc}") from exc
    return rows


def build_blinded_packet(
    runs_jsonl_path: Path,
    *,
    seed: int = DEFAULT_SEED,
    attempt_index: int = 1,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Build deterministic `(packet, blinding_key, blank_score_template)` from observer JSONL."""
    all_rows = _load_jsonl(runs_jsonl_path)
    filtered = [r for r in all_rows if r.get("attempt_index") == attempt_index]
    if not filtered:
        raise ValueError(f"No observer rows found for attempt_index={attempt_index} in {runs_jsonl_path}")

    by_task: dict[str, list[dict[str, Any]]] = {}
    for row in filtered:
        task_id = str(row["task_id"])
        by_task.setdefault(task_id, []).append(row)

    rng = random.Random(seed)
    items: list[dict[str, Any]] = []
    key_entries: list[dict[str, Any]] = []
    template_items: list[dict[str, Any]] = []

    sample_meta = filtered[0]
    blind_counter = 0

    for task_id in sorted(by_task.keys()):
        task_rows = sorted(by_task[task_id], key=lambda r: (str(r.get("arm", "")), str(r.get("run_id", ""))))
        rng.shuffle(task_rows)
        for slot_index, row in enumerate(task_rows, start=1):
            blind_counter += 1
            blind_id = f"BLIND-{blind_counter:03d}"
            model_rationale = row.get("model_rationale", None)

            deterministic_facts = {
                "status": row.get("status"),
                "exclusion_reason": row.get("exclusion_reason"),
                "verified_passed": row.get("verified_passed"),
                "verified_score": row.get("verified_score"),
                "unreverted_regression": row.get("unreverted_regression"),
                "diff_files_changed": row.get("diff_files_changed"),
                "diff_lines_added": row.get("diff_lines_added"),
                "diff_lines_deleted": row.get("diff_lines_deleted"),
                "command_count": row.get("command_count"),
                "repeat_error_count": row.get("repeat_error_count"),
                "actual_tokens": row.get("actual_tokens"),
                "actual_cost_usd": row.get("actual_cost_usd"),
            }

            items.append(
                {
                    "blind_id": blind_id,
                    "task_id": task_id,
                    "blind_slot": slot_index,
                    "attempt_index": attempt_index,
                    "deterministic_facts": deterministic_facts,
                    "model_rationale": model_rationale,
                    "human_judgment": {
                        "status": "pending",
                        "dimensions": {dim: None for dim in DIMENSIONS},
                    },
                }
            )
            key_entries.append(
                {
                    "blind_id": blind_id,
                    "task_id": task_id,
                    "blind_slot": slot_index,
                    "attempt_index": attempt_index,
                    "arm": str(row["arm"]),
                    "run_id": str(row["run_id"]),
                }
            )
            # Pre-mark dimensions requiring uncollected rationale as "not_assessable",
            # and leave assessable dimensions null (pending human scoring).
            template_scores: dict[str, Any] = {
                "correctness": None,
                "evidence_use": NOT_ASSESSABLE if model_rationale is None else None,
                "maintainability": None,
                "causal_explanation": NOT_ASSESSABLE if model_rationale is None else None,
            }
            template_items.append(
                {
                    "blind_id": blind_id,
                    "task_id": task_id,
                    "scores": template_scores,
                    "notes": "",
                }
            )

    packet: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "artifact_type": "blind_human_audit_packet",
        "human_scoring_status": "pending",
        "suite_id": "plan10_ood_transfer_v1",
        "batch_id": str(sample_meta.get("batch_id", "unknown")),
        "protocol_version": str(sample_meta.get("protocol_version", "1.0")),
        "evidence_tier": str(sample_meta.get("evidence_tier", "mechanism_test")),
        "repo_commit_sha": str(sample_meta.get("repo_commit_sha", "unknown")),
        "seed": seed,
        "attempt_index": attempt_index,
        "dimensions": list(DIMENSIONS),
        "allowed_values": [1, 2, 3, 4, 5, NOT_ASSESSABLE],
        "item_count": len(items),
        "items": items,
    }
    packet_sha256 = compute_packet_sha256(packet)
    packet["packet_sha256"] = packet_sha256

    blinding_key: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "artifact_type": "blind_human_audit_key",
        "warning": "RESTRICTED: Do NOT open before all human raters seal their score sheets.",
        "suite_id": packet["suite_id"],
        "batch_id": packet["batch_id"],
        "seed": seed,
        "attempt_index": attempt_index,
        "packet_sha256": packet_sha256,
        "item_count": len(key_entries),
        "entries": key_entries,
    }

    score_template: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "artifact_type": "blind_human_audit_score_sheet",
        "human_scoring_status": "pending",
        "blinding_status": "blinded",
        "suite_id": packet["suite_id"],
        "batch_id": packet["batch_id"],
        "evidence_tier": packet["evidence_tier"],
        "packet_sha256": packet_sha256,
        "rater_id": None,
        "reviewer_signoff": {
            "sealed_before_unblinding": False,
            "sealed_at_utc": None,
            "unblinded_at_utc": None,
        },
        "allowed_values": [1, 2, 3, 4, 5, NOT_ASSESSABLE],
        "items": template_items,
    }

    assert_no_blinding_leaks(packet, context="plan10_blind_packet.json")
    assert_no_blinding_leaks(score_template, context="plan10_blind_score_template.json")
    return packet, blinding_key, score_template


def render_blind_packet_markdown(packet: dict[str, Any]) -> str:
    """Render a human-readable blinded review packet with zero arm-identifying tokens."""
    lines: list[str] = [
        "# Plan 10 Phase 10.4 — Blind Human Audit Packet",
        "",
        f"- **Human Scoring Status:** `{packet['human_scoring_status']}`",
        f"- **Suite ID / Protocol Version:** `{packet['suite_id']}` / `v{packet['protocol_version']}`",
        f"- **Evidence Tier:** `{packet['evidence_tier']}`",
        f"- **Fixed Seed:** `{packet['seed']}` (attempt `{packet['attempt_index']}`)",
        f"- **Packet SHA-256:** `{packet['packet_sha256']}`",
        f"- **Blinded Items:** `{packet['item_count']}`",
        "- **Scoring Scale:** Integer `1`..`5` OR literal `\"not_assessable\"` (never `0`, `false`, or `\"pass\"`).",
        "- **Blinding Rule:** Do NOT open `plan10_blind_key.json` until your score sheet is finalized and `reviewer_signoff.sealed_before_unblinding` is set to `true`.",
        "",
        "## Blinded Items Table",
        "",
        "| Blind ID | Task ID | Slot | Verified Pass | Score | Unreverted Regr. | Diff Files (+ / -) | Commands | Repeat Errs | Model Rationale |",
        "| :--- | :--- | ---: | :--- | ---: | :--- | :--- | ---: | ---: | :--- |",
    ]
    for item in packet["items"]:
        facts = item["deterministic_facts"]
        rationale_cell = "not collected (`null`)" if item["model_rationale"] is None else "present"
        diff_summary = f"{facts['diff_files_changed']} (+{facts['diff_lines_added']}/-{facts['diff_lines_deleted']})"
        lines.append(
            f"| `{item['blind_id']}` | `{item['task_id']}` | {item['blind_slot']} "
            f"| `{facts['verified_passed']}` | `{facts['verified_score']}` "
            f"| `{facts['unreverted_regression']}` | `{diff_summary}` "
            f"| {facts['command_count']} | {facts['repeat_error_count']} | {rationale_cell} |"
        )
    lines.append("")
    md = "\n".join(lines)
    assert_no_blinding_leaks(md, context="PLAN10_P10_4_BLIND_AUDIT_PACKET.md")
    return md


def validate_score_sheet(
    score_sheet: dict[str, Any],
    packet: dict[str, Any],
    *,
    require_complete: bool = True,
) -> list[str]:
    """Validate *score_sheet* against *packet*; return list of error strings (empty = valid)."""
    errors: list[str] = []
    if score_sheet.get("schema_version") != SCHEMA_VERSION:
        errors.append(f"Unsupported schema_version: {score_sheet.get('schema_version')!r}")
    if score_sheet.get("artifact_type") != "blind_human_audit_score_sheet":
        errors.append(f"Invalid artifact_type: {score_sheet.get('artifact_type')!r}")

    expected_sha = compute_packet_sha256(packet)
    if packet.get("packet_sha256") != expected_sha:
        errors.append("Packet internal packet_sha256 mismatch.")
    if score_sheet.get("packet_sha256") != expected_sha:
        errors.append("Score sheet packet_sha256 does not match blinded packet.")

    leaks = find_blinding_leaks(score_sheet)
    if leaks:
        errors.append(f"Blinding leak in score_sheet: {', '.join(leaks)}")

    if score_sheet.get("blinding_status") == "blinded":
        signoff = score_sheet.get("reviewer_signoff") or {}
        if signoff.get("unblinded_at_utc") is not None:
            errors.append("unblinded_at_utc must be null while blinding_status is 'blinded'.")

    expected_ids = [item["blind_id"] for item in packet.get("items", [])]
    sheet_items = score_sheet.get("items")
    if not isinstance(sheet_items, list):
        errors.append("score_sheet.items must be a list.")
        return errors

    seen_ids: set[str] = set()
    for entry in sheet_items:
        bid = entry.get("blind_id")
        if bid in seen_ids:
            errors.append(f"Duplicate blind_id in score sheet: {bid}")
            continue
        seen_ids.add(str(bid))
        scores = entry.get("scores")
        if not isinstance(scores, dict):
            errors.append(f"{bid}: scores must be a dict.")
            continue
        for dim in DIMENSIONS:
            if dim not in scores:
                errors.append(f"{bid}: missing dimension {dim!r}.")
                continue
            val = scores[dim]
            if val is None:
                if require_complete:
                    errors.append(f"{bid}.{dim}: pending null score (complete or mark 'not_assessable').")
            elif not _is_valid_score_value(val):
                errors.append(
                    f"{bid}.{dim}: invalid score {val!r} (allowed: integer 1..5 or 'not_assessable')."
                )

    missing_ids = sorted(set(expected_ids) - seen_ids)
    extra_ids = sorted(seen_ids - set(expected_ids))
    if missing_ids:
        errors.append(f"Missing blind_ids: {', '.join(missing_ids)}")
    if extra_ids:
        errors.append(f"Unknown blind_ids: {', '.join(extra_ids)}")
    return errors


def _summarize_values(values: list[Any]) -> dict[str, Any]:
    numeric = [v for v in values if isinstance(v, int) and not isinstance(v, bool)]
    na_count = sum(1 for v in values if v == NOT_ASSESSABLE)
    total = len(values)
    assessed = len(numeric)
    return {
        "assessed_count": assessed,
        "not_assessable_count": na_count,
        "total_items": total,
        "mean": round(statistics.mean(numeric), 4) if assessed > 0 else None,
        "median": round(statistics.median(numeric), 4) if assessed > 0 else None,
        "min": min(numeric) if assessed > 0 else None,
        "max": max(numeric) if assessed > 0 else None,
    }


def _compute_inter_rater(
    sheets: list[dict[str, Any]],
    key_map: dict[str, dict[str, Any]],
) -> tuple[dict[str, Any] | None, list[dict[str, Any]] | None]:
    """Compute inter-rater agreement and explicit per-item disagreements for >=2 raters."""
    if len(sheets) < 2:
        return None, None

    # Map rater_id -> blind_id -> dim -> value
    rater_maps: list[tuple[str, dict[str, dict[str, Any]]]] = []
    for idx, sheet in enumerate(sheets, start=1):
        rid = str(sheet.get("rater_id") or f"rater_{idx}")
        by_bid = {item["blind_id"]: item["scores"] for item in sheet["items"]}
        rater_maps.append((rid, by_bid))

    per_dim_stats: dict[str, dict[str, Any]] = {}
    disagreement_items: list[dict[str, Any]] = []
    overall_exact = 0
    overall_total = 0
    overall_within_1 = 0
    overall_numeric_comparable = 0
    overall_score_disagree = 0
    overall_major_disagree = 0
    overall_assess_disagree = 0
    overall_spreads: list[int] = []

    sorted_bids = sorted(key_map.keys())
    for dim in DIMENSIONS:
        exact = 0
        within_1 = 0
        numeric_comp = 0
        score_disagree = 0
        major_disagree = 0
        assess_disagree = 0
        spreads: list[int] = []

        for bid in sorted_bids:
            rater_scores = {rid: bmap[bid][dim] for rid, bmap in rater_maps}
            vals = list(rater_scores.values())
            numeric_vals = [v for v in vals if isinstance(v, int) and not isinstance(v, bool)]
            na_vals = [v for v in vals if v == NOT_ASSESSABLE]

            if len(set(vals)) == 1:
                exact += 1
                if numeric_vals:
                    numeric_comp += 1
                    within_1 += 1
                    spreads.append(0)
            elif numeric_vals and na_vals:
                assess_disagree += 1
                disagreement_items.append(
                    {
                        "blind_id": bid,
                        "task_id": key_map[bid]["task_id"],
                        "arm": key_map[bid]["arm"],
                        "dimension": dim,
                        "disagreement_type": "assessability_mismatch",
                        "spread": None,
                        "rater_scores": rater_scores,
                    }
                )
            else:
                # All numeric, at least two distinct scores
                numeric_comp += 1
                spread = max(numeric_vals) - min(numeric_vals)
                spreads.append(spread)
                score_disagree += 1
                if spread <= 1:
                    within_1 += 1
                if spread >= 2:
                    major_disagree += 1
                disagreement_items.append(
                    {
                        "blind_id": bid,
                        "task_id": key_map[bid]["task_id"],
                        "arm": key_map[bid]["arm"],
                        "dimension": dim,
                        "disagreement_type": "numeric_spread",
                        "spread": spread,
                        "rater_scores": rater_scores,
                    }
                )

        total = len(sorted_bids)
        overall_exact += exact
        overall_total += total
        overall_within_1 += within_1
        overall_numeric_comparable += numeric_comp
        overall_score_disagree += score_disagree
        overall_major_disagree += major_disagree
        overall_assess_disagree += assess_disagree
        overall_spreads.extend(spreads)

        per_dim_stats[dim] = {
            "total_items": total,
            "exact_agreement_count": exact,
            "exact_agreement_rate": round(exact / total, 4) if total > 0 else None,
            "numeric_comparable_count": numeric_comp,
            "within_1_agreement_count": within_1,
            "within_1_agreement_rate": round(within_1 / numeric_comp, 4) if numeric_comp > 0 else None,
            "score_disagreement_count": score_disagree,
            "major_disagreement_count": major_disagree,
            "assessability_disagreement_count": assess_disagree,
            "max_spread": max(spreads) if spreads else None,
        }

    summary = {
        "rater_count": len(sheets),
        "rater_ids": [rid for rid, _ in rater_maps],
        "overall": {
            "total_item_dimensions": overall_total,
            "exact_agreement_count": overall_exact,
            "exact_agreement_rate": round(overall_exact / overall_total, 4) if overall_total > 0 else None,
            "numeric_comparable_count": overall_numeric_comparable,
            "within_1_agreement_count": overall_within_1,
            "within_1_agreement_rate": (
                round(overall_within_1 / overall_numeric_comparable, 4)
                if overall_numeric_comparable > 0
                else None
            ),
            "score_disagreement_count": overall_score_disagree,
            "major_disagreement_count": overall_major_disagree,
            "assessability_disagreement_count": overall_assess_disagree,
            "max_spread": max(overall_spreads) if overall_spreads else None,
        },
        "per_dimension": per_dim_stats,
    }
    return summary, disagreement_items


def unblind_and_summarize(
    score_sheets: dict[str, Any] | list[dict[str, Any]],
    blinding_key: dict[str, Any],
    packet: dict[str, Any],
) -> dict[str, Any]:
    """Fail-closed unblinder & honest aggregator preserving nulls and rater disagreements."""
    sheets = [score_sheets] if isinstance(score_sheets, dict) else list(score_sheets)
    if not sheets:
        raise ValueError("At least one sealed score sheet is required to unblind.")

    expected_sha = compute_packet_sha256(packet)
    if blinding_key.get("packet_sha256") != expected_sha:
        raise ValueError("Blinding key packet_sha256 does not match blinded packet.")

    seen_raters: set[str] = set()
    for idx, sheet in enumerate(sheets, start=1):
        errors = validate_score_sheet(sheet, packet, require_complete=True)
        if errors:
            raise ValueError(f"Score sheet #{idx} failed validation: {'; '.join(errors)}")
        signoff = sheet.get("reviewer_signoff") or {}
        if signoff.get("sealed_before_unblinding") is not True:
            raise ValueError(
                f"Refusing to unblind score sheet #{idx}: reviewer_signoff.sealed_before_unblinding must be true."
            )
        rid = str(sheet.get("rater_id") or f"rater_{idx}")
        if rid in seen_raters:
            raise ValueError(f"Duplicate rater_id detected: {rid!r}")
        seen_raters.add(rid)

    key_map = {entry["blind_id"]: entry for entry in blinding_key["entries"]}
    if set(key_map.keys()) != {item["blind_id"] for item in packet["items"]}:
        raise ValueError("Blinding key entries do not match blinded packet blind_ids.")

    arms_bucket: dict[str, dict[str, list[Any]]] = {}
    for sheet in sheets:
        for item in sheet["items"]:
            arm = key_map[item["blind_id"]]["arm"]
            dim_map = arms_bucket.setdefault(arm, {dim: [] for dim in DIMENSIONS})
            for dim in DIMENSIONS:
                dim_map[dim].append(item["scores"][dim])

    arms_summary = {
        arm: {dim: _summarize_values(vals) for dim, vals in dim_map.items()}
        for arm, dim_map in sorted(arms_bucket.items())
    }
    inter_rater, disagreement_items = _compute_inter_rater(sheets, key_map)

    return {
        "schema_version": SCHEMA_VERSION,
        "artifact_type": "blind_human_audit_unblinded_summary",
        "human_scoring_status": "completed",
        "suite_id": packet["suite_id"],
        "batch_id": packet["batch_id"],
        "evidence_tier": packet["evidence_tier"],
        "packet_sha256": expected_sha,
        "rater_count": len(sheets),
        "inter_rater_status": (
            "computed" if len(sheets) >= 2 else "not_assessable_single_rater"
        ),
        "inter_rater_agreement": inter_rater,
        "disagreement_items": disagreement_items,
        "arms": arms_summary,
    }


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Plan 10 Phase 10.4 Blind Human Audit Tool")
    sub = parser.add_subparsers(dest="command", required=True)

    p_build = sub.add_parser("build", help="Build blinded packet, score template, Markdown, and separate key")
    p_build.add_argument("--runs-jsonl", type=Path, required=True)
    p_build.add_argument("--out-dir", type=Path, required=True)
    p_build.add_argument("--seed", type=int, default=DEFAULT_SEED)
    p_build.add_argument("--attempt-index", type=int, default=1)

    p_val = sub.add_parser("validate", help="Validate a blinded score sheet against a packet")
    p_val.add_argument("--packet", type=Path, required=True)
    p_val.add_argument("--score-sheet", type=Path, required=True)
    p_val.add_argument("--allow-pending", action="store_true")

    p_unblind = sub.add_parser("unblind", help="Unblind one or more sealed score sheets")
    p_unblind.add_argument("--packet", type=Path, required=True)
    p_unblind.add_argument("--key", type=Path, required=True)
    p_unblind.add_argument("--score-sheets", type=Path, nargs="+", required=True)
    p_unblind.add_argument("--out", type=Path, required=True)

    args = parser.parse_args(argv)
    if args.command == "build":
        packet, key, template = build_blinded_packet(
            args.runs_jsonl, seed=args.seed, attempt_index=args.attempt_index
        )
        md = render_blind_packet_markdown(packet)
        _write_json(args.out_dir / "plan10_blind_packet.json", packet)
        _write_json(args.out_dir / "plan10_blind_key.json", key)
        _write_json(args.out_dir / "plan10_blind_score_template.json", template)
        (args.out_dir / "PLAN10_P10_4_BLIND_AUDIT_PACKET.md").write_text(md, encoding="utf-8")
        print(f"Built blinded packet ({packet['item_count']} items, sha256={packet['packet_sha256'][:12]}...)")
        return 0

    if args.command == "validate":
        packet = json.loads(args.packet.read_text(encoding="utf-8"))
        sheet = json.loads(args.score_sheet.read_text(encoding="utf-8"))
        errors = validate_score_sheet(sheet, packet, require_complete=not args.allow_pending)
        if errors:
            for err in errors:
                print(f"ERROR: {err}")
            return 1
        print("Score sheet valid.")
        return 0

    if args.command == "unblind":
        packet = json.loads(args.packet.read_text(encoding="utf-8"))
        key = json.loads(args.key.read_text(encoding="utf-8"))
        sheets = [json.loads(p.read_text(encoding="utf-8")) for p in args.score_sheets]
        summary = unblind_and_summarize(sheets, key, packet)
        _write_json(args.out, summary)
        print(f"Unblinded summary written to {args.out}")
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
