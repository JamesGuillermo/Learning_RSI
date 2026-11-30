"""Lightweight local telemetry events (.crsi_events.jsonl) and snapshot diff previews.

Used by crsi-ui to show real-time pipeline progress across any AI tool (Antigravity,
VS Code, Cursor, Claude, Gemini CLI, or terminal) without modifying CLI output formats.
"""

from __future__ import annotations

from datetime import datetime
import difflib
import json
from pathlib import Path
from typing import Any

from crsi_kit.sim_store import atomic_write_text, sanitize_text

EVENTS_FILENAME = ".crsi_events.jsonl"
MAX_EVENTS = 300
TRIM_BYTE_ESTIMATE_PER_EVENT = 350
MAX_DIFF_LINES = 120
PIPELINE_STAGES = (
    "read_diary",
    "pre_check",
    "snapshot",
    "edit_diff",
    "evaluate",
    "decision",
)


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def events_path(project_dir: str | Path) -> Path:
    """Return path to the project-local CRSI telemetry log."""
    return Path(project_dir).resolve() / EVENTS_FILENAME


def _sanitize_payload(value: Any) -> Any:
    if isinstance(value, str):
        return sanitize_text(value)
    if isinstance(value, list):
        return [_sanitize_payload(item) for item in value]
    if isinstance(value, dict):
        return {str(k): _sanitize_payload(v) for k, v in value.items()}
    return value


def trim_events(project_dir: str | Path, max_events: int = MAX_EVENTS) -> int:
    """Atomically trim .crsi_events.jsonl to at most max_events latest lines."""
    if max_events <= 0:
        return 0
    path = events_path(project_dir)
    try:
        if not path.exists():
            return 0
        lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        if len(lines) <= max_events:
            return len(lines)
        kept = lines[-max_events:]
        atomic_write_text(path, "\n".join(kept) + "\n")
        return len(kept)
    except (OSError, PermissionError):
        return 0


def emit_event(
    project_dir: str | Path,
    stage: str,
    event_type: str,
    summary: str,
    status: str = "ok",
    data: dict[str, Any] | None = None,
    max_events: int = MAX_EVENTS,
) -> dict[str, Any] | None:
    """Append one sanitized telemetry event to .crsi_events.jsonl (O(1) append, atomic periodic trim)."""
    if stage not in PIPELINE_STAGES:
        raise ValueError(f"Invalid pipeline stage '{stage}'. Expected one of: {', '.join(PIPELINE_STAGES)}")

    record: dict[str, Any] = {
        "timestamp": _now_iso(),
        "stage": stage,
        "event_type": str(event_type).strip(),
        "status": str(status).strip(),
        "summary": sanitize_text(summary),
        "data": _sanitize_payload(data or {}),
    }

    path = events_path(project_dir)
    line = json.dumps(record, ensure_ascii=False)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
        if max_events > 0:
            needs_trim = max_events <= 50 or path.stat().st_size > max_events * TRIM_BYTE_ESTIMATE_PER_EVENT
            if needs_trim:
                trim_events(project_dir, max_events=max_events)
    except (OSError, PermissionError):
        return None
    return record


def read_events(
    project_dir: str | Path,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """Read the latest telemetry events from .crsi_events.jsonl."""
    path = events_path(project_dir)
    try:
        if not path.exists():
            return []
        lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    except (OSError, PermissionError):
        return []

    parsed: list[dict[str, Any]] = []
    for line in lines:
        try:
            obj = json.loads(line)
            if isinstance(obj, dict):
                parsed.append(obj)
        except json.JSONDecodeError:
            continue
    return parsed[-limit:] if limit > 0 else parsed


def compute_snapshot_diffs(
    project_dir: str | Path,
    backup_map: dict[str, str],
    max_lines_per_file: int = MAX_DIFF_LINES,
) -> list[dict[str, Any]]:
    """Compute compact unified diffs between snapshot backups and current files on disk."""
    root = Path(project_dir).resolve()
    backup_root = (root / ".crsi_backups").resolve()
    diffs: list[dict[str, Any]] = []

    for rel_path, backup_file in backup_map.items():
        if not rel_path or Path(rel_path).is_absolute():
            raise ValueError(f"Invalid diff target path in snapshot state: {rel_path!r}")
        raw_after = root / rel_path
        raw_before = Path(backup_file)
        if raw_after.is_symlink() or raw_before.is_symlink():
            raise ValueError(f"Refusing to diff symlink path in snapshot state: {rel_path!r}")
        after_path = raw_after.resolve(strict=False)
        before_path = raw_before.resolve(strict=False)
        try:
            after_path.relative_to(root)
            before_path.relative_to(backup_root)
        except ValueError as exc:
            raise ValueError(f"Snapshot diff path escapes allowed directory: {rel_path!r}") from exc

        before_lines = (
            before_path.read_text(encoding="utf-8", errors="replace").splitlines()
            if before_path.exists()
            else []
        )
        after_lines = (
            after_path.read_text(encoding="utf-8", errors="replace").splitlines()
            if after_path.exists()
            else []
        )
        raw_diff = list(
            difflib.unified_diff(
                before_lines,
                after_lines,
                fromfile=f"a/{rel_path}",
                tofile=f"b/{rel_path}",
                lineterm="",
                n=2,
            )
        )
        added = sum(1 for ln in raw_diff if ln.startswith("+") and not ln.startswith("+++"))
        removed = sum(1 for ln in raw_diff if ln.startswith("-") and not ln.startswith("---"))
        truncated = max_lines_per_file > 0 and len(raw_diff) > max_lines_per_file
        shown = raw_diff[:max_lines_per_file] if truncated else raw_diff
        diffs.append(
            {
                "file": rel_path,
                "changed": bool(raw_diff),
                "added": added,
                "removed": removed,
                "truncated": truncated,
                "diff": sanitize_text("\n".join(shown)) if shown else "",
            }
        )
    return diffs
