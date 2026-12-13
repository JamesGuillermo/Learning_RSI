"""Fail-loud scanning and non-destructive quarantine for Layer C Conversation Journal.

Implements Plan 4 Phase 4.2 (CoALA 4x3 Authority Table §5.3 Decision 1 & ADR 0002 §2.1):
- Quarantine sidecar path: `$CRSI_HOME/.crsi/conversations.quarantine.jsonl` (strictly local,
  out of Git, preserving `CRSI_HOME` and `--store` test isolation).
- Read-only scans (`scan_conversations`, `inspect_conversations`, `load_conversations`) report
  exact 1-based corrupt line numbers without mutating disk.
- Explicit repair (`repair_conversations` / `crsi-sim convo repair`) preserves corrupt lines
  non-destructively in the quarantine sidecar (atomic quarantine-first write, SHA-256
  deduplicated) before rewriting the main journal with only valid entries.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from crsi_kit.sim_store import _now_iso, atomic_write_text, file_lock, resolve_home_dir

CONVO_REL = Path(".crsi") / "conversations.jsonl"
CONVO_QUARANTINE_REL = Path(".crsi") / "conversations.quarantine.jsonl"
CONVO_LOCK_FILENAME = ".crsi_conversations.lock"
CONVO_QUARANTINE_SCHEMA_VERSION = 1


class ConvoJournalError(ValueError):
    """Raised when a conversation journal entry or operation is invalid."""


class ConvoCorruptionError(ConvoJournalError):
    """Raised on read-only loads when corrupt lines exist in the conversation journal."""

    def __init__(self, message: str, *, path: Path, corrupt_lines: list[dict[str, Any]]) -> None:
        super().__init__(message)
        self.path = path
        self.corrupt_lines = list(corrupt_lines)
        self.line_numbers = [int(item["line"]) for item in corrupt_lines]


def conversations_path(home_dir: str | Path | None = None, store_path: str | Path | None = None) -> Path:
    """Resolve the global `$CRSI_HOME/.crsi/conversations.jsonl` path."""
    if store_path is not None:
        return Path(store_path).expanduser().resolve()
    return resolve_home_dir(home_dir) / CONVO_REL


def conversations_quarantine_path(home_dir: str | Path | None = None, store_path: str | Path | None = None) -> Path:
    """Resolve the local `$CRSI_HOME/.crsi/conversations.quarantine.jsonl` sidecar path."""
    if store_path is not None:
        resolved = Path(store_path).expanduser().resolve()
        return resolved.with_name("conversations.quarantine.jsonl")
    return resolve_home_dir(home_dir) / CONVO_QUARANTINE_REL


def _lock_path_for(path: Path) -> Path:
    return path.parent / CONVO_LOCK_FILENAME


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()


def scan_conversations(path: Path) -> tuple[list[dict[str, Any]], list[str], list[dict[str, Any]]]:
    """Read-only scan returning `(valid_rows, valid_raw_lines, corrupt_lines)` without touching disk."""
    if not path.exists():
        return [], [], []
    valid_rows: list[dict[str, Any]] = []
    valid_raw_lines: list[str] = []
    corrupt_lines: list[dict[str, Any]] = []
    raw_text = path.read_text(encoding="utf-8", errors="replace")
    for lineno, line in enumerate(raw_text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        try:
            item = json.loads(stripped)
        except json.JSONDecodeError as exc:
            corrupt_lines.append(
                {
                    "line": lineno,
                    "reason": "malformed_json",
                    "detail": exc.msg,
                    "raw": line,
                    "raw_sha256": _sha256_text(line),
                }
            )
            continue
        if not isinstance(item, dict):
            corrupt_lines.append(
                {
                    "line": lineno,
                    "reason": "not_object",
                    "detail": f"expected JSON object, got {type(item).__name__}",
                    "raw": line,
                    "raw_sha256": _sha256_text(line),
                }
            )
            continue
        turn_id = item.get("turn_id")
        if not isinstance(turn_id, str) or not turn_id.strip():
            corrupt_lines.append(
                {
                    "line": lineno,
                    "reason": "missing_turn_id",
                    "detail": "missing or empty turn_id",
                    "raw": line,
                    "raw_sha256": _sha256_text(line),
                }
            )
            continue
        valid_rows.append(item)
        valid_raw_lines.append(line)
    return valid_rows, valid_raw_lines, corrupt_lines


def format_corruption_error(path: Path, corrupt_lines: list[dict[str, Any]]) -> str:
    """Build a concise, actionable fail-loud error message listing exact 1-based line numbers."""
    nums = ", ".join(str(c["line"]) for c in corrupt_lines)
    preview = "; ".join(
        f"line {c['line']}: {c['reason']} ({c['detail']})"
        for c in corrupt_lines[:5]
    )
    if len(corrupt_lines) > 5:
        preview += f"; ... (+{len(corrupt_lines) - 5} more)"
    return (
        f"Corrupt conversation journal {path.name}: {len(corrupt_lines)} corrupt line(s) "
        f"at line(s) {nums} ({preview}). "
        "Run 'crsi-sim convo repair' to quarantine corrupt lines non-destructively."
    )


def inspect_conversations(
    *,
    home_dir: str | Path | None = None,
    store_path: str | Path | None = None,
) -> dict[str, Any]:
    """Read-only diagnostic report for the conversation journal (never mutates disk)."""
    path = conversations_path(home_dir, store_path)
    qpath = conversations_quarantine_path(home_dir, store_path)
    valid_rows, _valid_raw, corrupt_lines = scan_conversations(path)
    return {
        "path": str(path),
        "quarantine_path": str(qpath),
        "exists": path.exists(),
        "valid_count": len(valid_rows),
        "corrupt_count": len(corrupt_lines),
        "corrupt_line_numbers": [int(c["line"]) for c in corrupt_lines],
        "corrupt_lines": corrupt_lines,
    }


def _read_existing_quarantine(qpath: Path) -> tuple[list[str], set[str]]:
    if not qpath.exists():
        return [], set()
    existing_lines: list[str] = []
    seen_hashes: set[str] = set()
    for line in qpath.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        existing_lines.append(line)
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            seen_hashes.add(_sha256_text(line))
            continue
        if isinstance(obj, dict):
            h = obj.get("raw_sha256")
            if isinstance(h, str) and h:
                seen_hashes.add(h)
            elif isinstance(obj.get("raw_line"), str):
                seen_hashes.add(_sha256_text(obj["raw_line"]))
    return existing_lines, seen_hashes


def repair_conversations(
    *,
    home_dir: str | Path | None = None,
    store_path: str | Path | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Quarantine corrupt lines non-destructively into `conversations.quarantine.jsonl`.

    - When `dry_run=True`, performs zero disk mutations and reports what would be quarantined.
    - Writes the quarantine sidecar atomically BEFORE rewriting `conversations.jsonl`.
    - Deduplicates sidecar records by `raw_sha256` so repeated calls never append duplicate junk.
    - Preserves all valid journal lines verbatim.
    """
    path = conversations_path(home_dir, store_path)
    qpath = conversations_quarantine_path(home_dir, store_path)
    if not path.exists():
        return {
            "path": str(path),
            "quarantine_path": str(qpath),
            "exists": False,
            "valid_count": 0,
            "corrupt_count": 0,
            "quarantined_count": 0,
            "skipped_duplicates": 0,
            "corrupt_line_numbers": [],
            "corrupt_lines": [],
            "repaired": False,
            "dry_run": dry_run,
        }

    if dry_run:
        valid_rows, _valid_raw, corrupt_lines = scan_conversations(path)
        _existing_q, seen_hashes = _read_existing_quarantine(qpath)
        new_hashes: set[str] = set()
        would_quarantine = 0
        would_skip = 0
        for item in corrupt_lines:
            h = str(item["raw_sha256"])
            if h in seen_hashes or h in new_hashes:
                would_skip += 1
            else:
                new_hashes.add(h)
                would_quarantine += 1
        return {
            "path": str(path),
            "quarantine_path": str(qpath),
            "exists": True,
            "valid_count": len(valid_rows),
            "corrupt_count": len(corrupt_lines),
            "quarantined_count": 0,
            "would_quarantine_count": would_quarantine,
            "skipped_duplicates": would_skip,
            "corrupt_line_numbers": [int(c["line"]) for c in corrupt_lines],
            "corrupt_lines": corrupt_lines,
            "repaired": False,
            "dry_run": True,
        }

    path.parent.mkdir(parents=True, exist_ok=True)
    with file_lock(_lock_path_for(path)):
        valid_rows, valid_raw_lines, corrupt_lines = scan_conversations(path)
        if not corrupt_lines:
            return {
                "path": str(path),
                "quarantine_path": str(qpath),
                "exists": True,
                "valid_count": len(valid_rows),
                "corrupt_count": 0,
                "quarantined_count": 0,
                "skipped_duplicates": 0,
                "corrupt_line_numbers": [],
                "corrupt_lines": [],
                "repaired": False,
                "dry_run": False,
            }

        existing_q_lines, seen_hashes = _read_existing_quarantine(qpath)
        now_iso = _now_iso()
        new_q_lines: list[str] = []
        skipped_duplicates = 0
        for item in corrupt_lines:
            raw_hash = str(item["raw_sha256"])
            if raw_hash in seen_hashes:
                skipped_duplicates += 1
                continue
            seen_hashes.add(raw_hash)
            record = {
                "schema_version": CONVO_QUARANTINE_SCHEMA_VERSION,
                "quarantined_at": now_iso,
                "source_file": path.name,
                "line_number": int(item["line"]),
                "reason": str(item["reason"]),
                "detail": str(item["detail"]),
                "raw_sha256": raw_hash,
                "raw_line": str(item["raw"]),
            }
            new_q_lines.append(json.dumps(record, ensure_ascii=False))

        if new_q_lines:
            qpath.parent.mkdir(parents=True, exist_ok=True)
            combined_q = "\n".join(existing_q_lines + new_q_lines) + "\n"
            atomic_write_text(qpath, combined_q)

        cleaned_payload = ("\n".join(valid_raw_lines) + "\n") if valid_raw_lines else ""
        atomic_write_text(path, cleaned_payload)

    return {
        "path": str(path),
        "quarantine_path": str(qpath),
        "exists": True,
        "valid_count": len(valid_rows),
        "corrupt_count": len(corrupt_lines),
        "quarantined_count": len(new_q_lines),
        "skipped_duplicates": skipped_duplicates,
        "corrupt_line_numbers": [int(c["line"]) for c in corrupt_lines],
        "corrupt_lines": corrupt_lines,
        "repaired": True,
        "dry_run": False,
    }
