"""Cloud sync helpers, safe multi-project CSV merge, and sanitized community export."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any, Callable

from crsi_kit.profiles import get_active_profile
from crsi_kit.sim_store import REDACTION_LIMIT_NOTICE, load_ledger, sanitize_text

CLOUD_CONFIG_FILENAME = "crsi_cloud_config.json"

# Columns A..O preserve exact indices expected by Apps Script Code.gs; Stack_Tags is appended as col P.
SHEET_HEADERS = [
    "ID", "Timestamp", "Project", "Problem_ID", "Model", "Context", "Target",
    "Rationale", "Predicted_Outcome", "Observed_Outcome", "Baseline_Score",
    "Candidate_Score", "Score_Delta", "Verdict", "Notes", "Stack_Tags",
]


def _entry_to_row_dict(entry: dict[str, Any]) -> dict[str, Any]:
    tags = entry.get("stack_tags") or []
    tag_str = ", ".join(sanitize_text(str(t)) for t in tags) if isinstance(tags, list) else sanitize_text(str(tags))
    return {
        "ID": entry.get("id", ""),
        "Timestamp": entry.get("timestamp", ""),
        "Project": sanitize_text(str(entry.get("project", ""))),
        "Problem_ID": sanitize_text(str(entry.get("problem_id", ""))),
        "Model": sanitize_text(str(entry.get("model", ""))),
        "Context": sanitize_text(str(entry.get("context", ""))),
        "Target": sanitize_text(str(entry.get("target", ""))),
        "Rationale": sanitize_text(str(entry.get("rationale", ""))),
        "Predicted_Outcome": sanitize_text(str(entry.get("predicted_outcome", ""))),
        "Observed_Outcome": sanitize_text(str(entry.get("observed_outcome", ""))),
        "Baseline_Score": "" if entry.get("baseline_score") is None else entry.get("baseline_score"),
        "Candidate_Score": "" if entry.get("candidate_score") is None else entry.get("candidate_score"),
        "Score_Delta": "" if entry.get("score_delta") is None else entry.get("score_delta"),
        "Verdict": entry.get("verdict", ""),
        "Notes": sanitize_text(str(entry.get("notes", ""))),
        "Stack_Tags": tag_str,
    }


def entries_to_rows(entries: list[dict[str, Any]], include_header: bool = True) -> list[list[Any]]:
    """Convert SIM ledger entries into 2D rows for CSV or gsheets batch write."""
    rows: list[list[Any]] = [list(SHEET_HEADERS)] if include_header else []
    for entry in entries:
        row_dict = _entry_to_row_dict(entry)
        rows.append([row_dict.get(col, "") for col in SHEET_HEADERS])
    return rows


def merge_cloud_csv_rows(
    existing_csv_path: str | Path | None,
    local_entries: list[dict[str, Any]],
) -> list[list[Any]]:
    """Merge existing cloud CSV rows with local entries keyed by (Project, ID) without losing other projects."""
    merged: dict[tuple[str, str], dict[str, Any]] = {}
    order: list[tuple[str, str]] = []

    if existing_csv_path and Path(existing_csv_path).exists():
        with Path(existing_csv_path).open("r", newline="", encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                proj = str(row.get("Project", "")).strip()
                eid = str(row.get("ID", "")).strip()
                if not proj and not eid:
                    continue
                key = (proj, eid)
                if key not in merged:
                    order.append(key)
                merged[key] = {col: row.get(col, "") for col in SHEET_HEADERS}

    for entry in local_entries:
        row_dict = _entry_to_row_dict(entry)
        key = (str(row_dict["Project"]).strip(), str(row_dict["ID"]).strip())
        if key not in merged:
            order.append(key)
        merged[key] = row_dict

    rows: list[list[Any]] = [list(SHEET_HEADERS)]
    for key in order:
        item = merged[key]
        rows.append([item.get(col, "") for col in SHEET_HEADERS])
    return rows


def export_sync_bundle(
    ledger_path: str | Path,
    out_dir: str | Path | None = None,
    only_unsynced: bool = False,
    merge_csv: str | Path | None = None,
) -> dict[str, Any]:
    """Export CSV, gsheets batch JSON, and Playbook Markdown from sim_ledger.json."""
    lpath = Path(ledger_path).resolve()
    data = load_ledger(lpath)
    entries = data.get("entries", [])
    selected = [e for e in entries if not e.get("synced_to_cloud")] if only_unsynced else entries

    target_dir = Path(out_dir).resolve() if out_dir else (lpath.parent / ".crsi_sync")
    target_dir.mkdir(parents=True, exist_ok=True)

    csv_path = target_dir / "SIM_Master_Ledger.csv"
    if merge_csv is not None and not only_unsynced:
        rows = merge_cloud_csv_rows(merge_csv, selected)
        exported_count = max(0, len(rows) - 1)
    else:
        rows = entries_to_rows(selected, include_header=not only_unsynced)
        exported_count = len(selected)

    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerows(rows)

    batch_ops = [
        {
            "op": "append" if only_unsynced else "write",
            "range": "SIM_Ledger!A1",
            "data": rows,
        }
    ]
    batch_path = target_dir / "gsheets_batch.json"
    batch_path.write_text(json.dumps(batch_ops, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    playbook_path = target_dir / "SIM_Playbook.md"
    playbook_path.write_text(build_playbook_markdown(data), encoding="utf-8")

    return {
        "entry_count": exported_count,
        "local_entry_count": len(selected),
        "csv_path": str(csv_path),
        "batch_path": str(batch_path),
        "playbook_path": str(playbook_path),
        "redaction_notice": REDACTION_LIMIT_NOTICE,
    }


def _apply_custom_redactions(text: str, redact_terms: list[str] | None = None) -> str:
    """Case-insensitively redact user-specified custom terms (e.g. client or repo names)."""
    cleaned = sanitize_text(text)
    if not redact_terms:
        return cleaned
    for term in redact_terms:
        t = str(term).strip()
        if not t:
            continue
        cleaned = re.sub(re.escape(t), "[REDACTED_CUSTOM]", cleaned, flags=re.IGNORECASE)
    return cleaned


def export_community_lessons(
    ledger_path: str | Path,
    out_dir: str | Path | None = None,
    *,
    redact_terms: list[str] | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Export sanitized stack lessons (always review before public sharing)."""
    lpath = Path(ledger_path).resolve()
    data = load_ledger(lpath)
    target_dir = Path(out_dir).resolve() if out_dir else (lpath.parent / ".crsi_sync")

    effective_terms = list(redact_terms or [])
    proj_name = str(data.get("project") or "").strip()
    if len(proj_name) >= 3 and proj_name not in effective_terms:
        effective_terms.append(proj_name)

    lessons: list[dict[str, Any]] = []
    for entry in data.get("entries", []):
        verdict = entry.get("verdict")
        if verdict not in ("Accepted", "Rejected"):
            continue
        target_name = Path(str(entry.get("target", ""))).name or "harness"
        lessons.append(
            {
                "problem_id": _apply_custom_redactions(str(entry.get("problem_id", "")), effective_terms),
                "stack_tags": [_apply_custom_redactions(str(t), effective_terms) for t in (entry.get("stack_tags") or []) if str(t).strip()],
                "verdict": verdict,
                "score_delta": entry.get("score_delta"),
                "target_type": _apply_custom_redactions(target_name, effective_terms),
                "rationale": _apply_custom_redactions(str(entry.get("rationale", "")), effective_terms),
                "observed_outcome": _apply_custom_redactions(str(entry.get("observed_outcome", "")), effective_terms),
            }
        )

    accepted = [item for item in lessons if item["verdict"] == "Accepted"]
    rejected = [item for item in lessons if item["verdict"] == "Rejected"]
    lines = [
        "# Community Stack Lessons (Sanitized — Review Before Public Sharing)",
        "",
        "Sanitized patterns and pitfalls exported with `crsi-sync export-community`.",
        f"> **Redaction notice:** {REDACTION_LIMIT_NOTICE}",
        "",
        "## Proven Patterns (Accepted)",
        "",
    ]
    if accepted:
        for item in accepted:
            tags = f" [{', '.join(item['stack_tags'])}]" if item["stack_tags"] else ""
            lines.append(f"- **`{item['problem_id']}`**{tags} (`{item['target_type']}`): {item['rationale']} -> {item['observed_outcome']}")
    else:
        lines.append("- None exported yet.")

    lines.extend(["", "## Pitfalls to Avoid (Rejected)", ""])
    if rejected:
        for item in rejected:
            tags = f" [{', '.join(item['stack_tags'])}]" if item["stack_tags"] else ""
            lines.append(f"- **`{item['problem_id']}`**{tags} (`{item['target_type']}`): {item['rationale']} -> {item['observed_outcome']}")
    else:
        lines.append("- None exported yet.")
    lines.append("")

    md_text = "\n".join(lines)
    json_path = target_dir / "COMMUNITY_LESSONS.json"
    md_path = target_dir / "COMMUNITY_LESSONS.md"

    if dry_run:
        return {
            "dry_run": True,
            "lesson_count": len(lessons),
            "json_path": str(json_path),
            "md_path": str(md_path),
            "preview_markdown": md_text,
            "lessons": lessons,
            "redaction_notice": REDACTION_LIMIT_NOTICE,
        }

    target_dir.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps({"lessons": lessons}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    md_path.write_text(md_text, encoding="utf-8")
    return {"dry_run": False, "lesson_count": len(lessons), "json_path": str(json_path), "md_path": str(md_path), "redaction_notice": REDACTION_LIMIT_NOTICE}


def build_playbook_markdown(data: dict[str, Any]) -> str:
    """Distill proven Accepted rules and Rejected pitfalls into a Playbook document."""
    entries = data.get("entries", [])
    accepted = [e for e in entries if e.get("verdict") == "Accepted"]
    rejected = [e for e in entries if e.get("verdict") == "Rejected"]

    lines = [
        "# Antigravity CRSI + SIM Playbook",
        "",
        f"Project: {sanitize_text(str(data.get('project', 'Workspace')))}",
        f"Last Updated: {data.get('updated_at', '')}",
        f"> **Redaction notice:** {REDACTION_LIMIT_NOTICE}",
        "",
        "## Proven Practices (Accepted)",
        "",
    ]
    if accepted:
        for e in accepted:
            delta = e.get("score_delta")
            delta_str = f"{delta:+.3f}" if isinstance(delta, (int, float)) else "n/a"
            lines.append(
                f"- [{sanitize_text(str(e.get('problem_id')))}] ({sanitize_text(str(e.get('model')))}): "
                f"{sanitize_text(str(e.get('rationale')))} (Delta: {delta_str} on {sanitize_text(str(e.get('target')))})"
            )
    else:
        lines.append("- No accepted optimizations logged yet.")

    lines.extend(["", "## Known Pitfalls (Rejected - Avoid Repeating)", ""])
    if rejected:
        for e in rejected:
            lines.append(
                f"- [{sanitize_text(str(e.get('problem_id')))}] ({sanitize_text(str(e.get('model')))}): "
                f"{sanitize_text(str(e.get('rationale')))} — Observed: {sanitize_text(str(e.get('observed_outcome')))}"
            )
    else:
        lines.append("- No rejected experiments logged yet.")

    lines.append("")
    return "\n".join(lines)


def mark_entries_synced(ledger_path: str | Path, entry_ids: list[str] | None = None) -> int:
    """Mark specified (or all) SIM entries as synced_to_cloud=True atomically under ledger lock."""
    from crsi_kit.sim_store import mutate_ledger

    lpath = Path(ledger_path).resolve()
    id_set = set(entry_ids) if entry_ids is not None else None

    def _mutate(data: dict[str, Any]) -> int:
        count = 0
        for entry in data.get("entries", []):
            if id_set is None or entry.get("id") in id_set:
                if not entry.get("synced_to_cloud"):
                    entry["synced_to_cloud"] = True
                    count += 1
        return count

    return int(mutate_ledger(lpath, _mutate, sync_markdown=True))


def describe_cloud_source(
    project_dir: str | Path,
    profile_name: str | None = None,
    home_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Explain which cloud config wins and return it under 'config'.

    Precedence: explicit profile_name > active ~/.crsi/profiles.json profile > legacy
    local crsi_cloud_config.json. An explicitly requested but missing profile raises KeyError.
    """
    restricted = False
    try:
        profile = get_active_profile(name=profile_name, home_dir=home_dir)
    except PermissionError:
        profile = None
        restricted = True
    if profile_name and profile is None and not restricted:
        raise KeyError(f"Profile '{profile_name}' does not exist.")
    if profile:
        return {"source": "profile", "profile": profile.get("name"), "restricted": False, "config": profile}

    local_cfg = load_cloud_config(project_dir)
    if local_cfg:
        return {"source": "local_config", "profile": None, "restricted": restricted, "config": local_cfg}
    return {"source": "none", "profile": None, "restricted": restricted, "config": {}}


def resolve_cloud_target(
    project_dir: str | Path,
    profile_name: str | None = None,
    home_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Resolve cloud IDs: explicit/active ~/.crsi profile first, legacy local crsi_cloud_config.json as fallback."""
    return describe_cloud_source(project_dir, profile_name=profile_name, home_dir=home_dir)["config"]


def save_cloud_config(project_dir: str | Path, config: dict[str, Any]) -> Path:
    path = Path(project_dir).resolve() / CLOUD_CONFIG_FILENAME
    path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    return path


def load_cloud_config(project_dir: str | Path) -> dict[str, Any]:
    path = Path(project_dir).resolve() / CLOUD_CONFIG_FILENAME
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def push_sync_bundle(
    ledger_path: str | Path,
    project_dir: str | Path | None = None,
    out_dir: str | Path | None = None,
    merge_csv: str | Path | None = None,
    profile_name: str | None = None,
    home_dir: str | Path | None = None,
    dry_run: bool = False,
    which_fn: Callable[[str], str | None] = shutil.which,
    runner: Callable[[list[str]], subprocess.CompletedProcess[str]] | None = None,
) -> dict[str, Any]:
    """Export .crsi_sync/ and push to Google Drive via gdrive CLI with safe fallback."""
    lpath = Path(ledger_path).resolve()
    proj_root = Path(project_dir).resolve() if project_dir else lpath.parent
    bundle = export_sync_bundle(lpath, out_dir=out_dir, merge_csv=merge_csv)

    source_info = describe_cloud_source(proj_root, profile_name=profile_name, home_dir=home_dir)
    cfg = source_info.get("config") or {}
    folder_id = str(cfg.get("drive_folder_id") or "").strip()
    gdrive_bin = which_fn("gdrive")

    commands: list[list[str]] = []
    if folder_id:
        exe = gdrive_bin or "gdrive"
        commands.append([exe, "upload", bundle["csv_path"], "--parent", folder_id])
        commands.append([exe, "upload", bundle["playbook_path"], "--parent", folder_id])

    fallback_steps = [
        f"Exported bundle is ready at: {bundle['csv_path']} and {bundle['playbook_path']}",
        "Import SIM_Master_Ledger.csv into your Google Sheet (File -> Import -> Replace current sheet) if CLI upload is unavailable.",
    ]

    result: dict[str, Any] = {
        "status": "dry_run" if dry_run else "pending",
        "cloud_source": source_info.get("source"),
        "profile": source_info.get("profile"),
        "drive_folder_configured": bool(folder_id),
        "gdrive_available": bool(gdrive_bin),
        "bundle": bundle,
        "commands": commands,
        "fallback_steps": fallback_steps,
    }

    if dry_run:
        return result

    if not gdrive_bin:
        result["status"] = "manual_fallback"
        result["reason"] = "gdrive CLI not found on PATH."
        return result

    if not folder_id:
        result["status"] = "manual_fallback"
        result["reason"] = "No drive_folder_id configured in active profile or crsi_cloud_config.json."
        return result

    exec_fn = runner or (
        lambda cmd: subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
    )
    executed: list[dict[str, Any]] = []
    for cmd in commands:
        try:
            proc = exec_fn(cmd)
            ok = proc.returncode == 0
            executed.append(
                {
                    "ok": ok,
                    "returncode": proc.returncode,
                    "detail": (proc.stdout or proc.stderr or "").strip()[:240],
                }
            )
            if not ok:
                result["status"] = "failed_fallback"
                result["executed"] = executed
                result["reason"] = f"gdrive exited with code {proc.returncode}"
                return result
        except (OSError, subprocess.SubprocessError) as exc:
            result["status"] = "failed_fallback"
            result["executed"] = executed
            result["reason"] = str(exc)
            return result

    result["status"] = "pushed"
    result["executed"] = executed
    return result


def _sanitize_lesson_record(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "timestamp": str(item.get("timestamp") or ""),
        "problem_id": sanitize_text(str(item.get("problem_id") or "")),
        "verdict": str(item.get("verdict") or ""),
        "stack_tags": [str(t).strip().lower() for t in (item.get("stack_tags") or []) if str(t).strip()],
        "rationale": sanitize_text(str(item.get("rationale") or "")),
        "observed_outcome": sanitize_text(str(item.get("observed_outcome") or "")),
        "score_delta": item.get("score_delta"),
        "failure_signatures": [sanitize_text(str(s)) for s in (item.get("failure_signatures") or []) if str(s).strip()],
    }


def _lesson_dedup_key(item: dict[str, Any]) -> tuple[str, str, str, str]:
    return (
        str(item.get("problem_id") or "").strip().lower(),
        str(item.get("verdict") or "").strip(),
        str(item.get("rationale") or "").strip().lower(),
        str(item.get("observed_outcome") or "").strip().lower(),
    )


def export_global_lessons(
    out_path: str | Path,
    *,
    home_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Export sanitized ~/.crsi/lessons.jsonl to a portable JSONL bundle for another device."""
    from crsi_kit.sim_store import atomic_write_text, global_lessons_path

    src = global_lessons_path(home_dir)
    dest = Path(out_path).resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)

    seen: set[tuple[str, str, str, str]] = set()
    cleaned_lines: list[str] = []
    if src.exists():
        for raw in src.read_text(encoding="utf-8", errors="ignore").splitlines():
            raw = raw.strip()
            if not raw:
                continue
            try:
                rec = _sanitize_lesson_record(json.loads(raw))
            except json.JSONDecodeError:
                continue
            key = _lesson_dedup_key(rec)
            if key in seen or not rec["problem_id"]:
                continue
            seen.add(key)
            cleaned_lines.append(json.dumps(rec, ensure_ascii=False))

    atomic_write_text(dest, ("\n".join(cleaned_lines) + "\n") if cleaned_lines else "")
    return {"exported": len(cleaned_lines), "out_path": str(dest), "redaction_notice": REDACTION_LIMIT_NOTICE}


def import_global_lessons(
    in_path: str | Path,
    *,
    home_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Import and deduplicate a portable sanitized lessons JSONL bundle into ~/.crsi/lessons.jsonl."""
    from crsi_kit.sim_store import global_lessons_path, mutate_global_lessons

    src = Path(in_path).resolve()
    if not src.exists():
        raise FileNotFoundError(f"Lessons bundle not found: {src}")
    incoming_raw: list[dict[str, Any]] = []
    for raw in src.read_text(encoding="utf-8", errors="ignore").splitlines():
        raw = raw.strip()
        if not raw:
            continue
        try:
            incoming_raw.append(_sanitize_lesson_record(json.loads(raw)))
        except json.JSONDecodeError:
            continue

    def _merge(existing_raw: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        merged: list[dict[str, Any]] = []
        seen: set[tuple[str, str, str, str]] = set()
        for item in existing_raw:
            rec = _sanitize_lesson_record(item)
            key = _lesson_dedup_key(rec)
            if key not in seen:
                seen.add(key)
                merged.append(rec)

        imported = 0
        for rec in incoming_raw:
            key = _lesson_dedup_key(rec)
            if key in seen or not rec["problem_id"]:
                continue
            seen.add(key)
            merged.append(rec)
            imported += 1
        return merged, {"imported": imported, "total": len(merged), "dest_path": str(global_lessons_path(home_dir))}

    return mutate_global_lessons(_merge, home_dir=home_dir)


def _build_cli() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Export and manage CRSI cloud sync payloads.")
    parser.add_argument("--ledger", default="sim_ledger.json", help="Path to sim_ledger.json")
    sub = parser.add_subparsers(dest="command", required=True)

    p_exp = sub.add_parser("export", help="Generate CSV, gsheets batch JSON, and Playbook MD")
    p_exp.add_argument("--out-dir", default=None)
    p_exp.add_argument("--only-unsynced", action="store_true")
    p_exp.add_argument("--merge-csv", default=None, help="Existing cloud CSV to merge by (Project, ID)")

    p_comm = sub.add_parser("export-community", help="Export sanitized stack lessons (review before public sharing)")
    p_comm.add_argument("--out-dir", default=None)
    p_comm.add_argument("--redact", nargs="*", default=None, help="Custom strings (e.g. client/company names) to redact")
    p_comm.add_argument("--dry-run", action="store_true", help="Preview sanitized Markdown without writing files")

    p_mark = sub.add_parser("mark-synced", help="Mark SIM entries as synced_to_cloud=true")
    p_mark.add_argument("--ids", nargs="*", default=None, help="Specific SIM IDs (omit for all)")

    p_push = sub.add_parser("push", help="Export bundle and upload via gdrive CLI with safe fallback")
    p_push.add_argument("--project-dir", default=None, help="Project dir for cloud config resolution")
    p_push.add_argument("--out-dir", default=None)
    p_push.add_argument("--merge-csv", default=None, help="Existing cloud CSV to merge by (Project, ID)")
    p_push.add_argument("--profile", default=None, help="Explicit ~/.crsi profile name")
    p_push.add_argument("--dry-run", action="store_true", help="Plan commands without uploading")

    p_lessons = sub.add_parser("lessons", help="Export or import sanitized cross-project ~/.crsi/lessons.jsonl across devices")
    l_sub = p_lessons.add_subparsers(dest="lessons_action", required=True)
    p_lexp = l_sub.add_parser("export", help="Export sanitized global lessons to a portable JSONL file")
    p_lexp.add_argument("--out", default=".crsi_sync/global_lessons.jsonl", help="Destination JSONL file path")
    p_limp = l_sub.add_parser("import", help="Import and deduplicate global lessons from a portable JSONL file")
    p_limp.add_argument("--in", dest="in_path", required=True, help="Source JSONL file path")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_cli().parse_args(argv)
    if args.command == "export":
        res = export_sync_bundle(
            args.ledger,
            out_dir=args.out_dir,
            only_unsynced=args.only_unsynced,
            merge_csv=args.merge_csv,
        )
        print(json.dumps(res, indent=2))
        return 0
    if args.command == "export-community":
        res = export_community_lessons(args.ledger, out_dir=args.out_dir, redact_terms=args.redact, dry_run=args.dry_run)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0
    if args.command == "mark-synced":
        updated = mark_entries_synced(args.ledger, entry_ids=args.ids)
        print(json.dumps({"marked_synced": updated}))
        return 0
    if args.command == "push":
        res = push_sync_bundle(
            args.ledger,
            project_dir=args.project_dir,
            out_dir=args.out_dir,
            merge_csv=args.merge_csv,
            profile_name=args.profile,
            dry_run=args.dry_run,
        )
        print(json.dumps(res, indent=2))
        return 0
    if args.command == "lessons":
        if args.lessons_action == "export":
            print(json.dumps(export_global_lessons(args.out), indent=2))
            return 0
        if args.lessons_action == "import":
            print(json.dumps(import_global_lessons(args.in_path), indent=2))
            return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
