"""Active roadmap/plan pointer store for zero-waste cross-window & cross-IDE handoffs.

Stores a tiny JSON pointer either:
- Tracked in Git: `docs/plans/ACTIVE_PLAN.json` (shared across chat windows, IDEs, and PCs)
- Local private override: `.crsi_local/active_plan.json` (gitignored, takes precedence when present)
"""

from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
from typing import Any

from crsi_kit.sim_store import atomic_write_text, sanitize_text

PLAN_SCHEMA_VERSION = "1"
TRACKED_PLAN_POINTER_REL = Path("docs") / "plans" / "ACTIVE_PLAN.json"
LOCAL_PLAN_POINTER_REL = Path(".crsi_local") / "active_plan.json"
VALID_PLAN_STATUSES = ("pending", "in_progress", "blocked", "completed")
PLAN_TITLE_MAX_CHARS = 160
PLAN_NOTES_MAX_CHARS = 1000


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _validate_plan_relpath_pure(raw_path: str) -> str:
    """Pure string/POSIX validation for plan_path (no filesystem I/O)."""
    cleaned = str(raw_path or "").strip().replace("\\", "/")
    if not cleaned:
        raise ValueError("plan_path must be a non-empty relative path inside the project.")
    if cleaned.startswith("/") or (len(cleaned) >= 2 and cleaned[1] == ":"):
        raise ValueError(f"plan_path must be relative to project root, not absolute: {cleaned}")
    rel = Path(cleaned)
    if ".." in rel.parts:
        raise ValueError(f"plan_path must not contain parent traversal ('..'): {cleaned}")
    sanitized = sanitize_text(cleaned)
    if sanitized != cleaned:
        raise ValueError("plan_path must not contain personal home paths, emails, or secrets.")
    return rel.as_posix()


def _validate_plan_relpath(root: Path, raw_path: str) -> str:
    """Confine plan_path strictly inside root as a clean relative POSIX path (no traversal/symlinks)."""
    norm_rel = _validate_plan_relpath_pure(raw_path)
    rel = Path(norm_rel)

    resolved_root = root.resolve()
    candidate = resolved_root / rel
    if candidate.is_symlink():
        raise ValueError(f"plan_path must not be a symlink: {norm_rel}")
    try:
        resolved_candidate = candidate.resolve()
        resolved_candidate.relative_to(resolved_root)
    except (OSError, ValueError) as exc:
        raise ValueError(f"plan_path escapes project root: {norm_rel}") from exc
    return rel.as_posix()


def validate_plan_pointer_payload(
    data: Any,
    *,
    valid_statuses: tuple[str, ...] = VALID_PLAN_STATUSES,
    max_title_chars: int = PLAN_TITLE_MAX_CHARS,
    max_notes_chars: int = PLAN_NOTES_MAX_CHARS,
) -> tuple[dict[str, Any] | None, list[str]]:
    """Pure validator/normalizer for an active plan pointer payload (zero filesystem I/O).

    Returns ``(normalized_payload, [])`` when valid, or ``(None, errors)`` when invalid.
    Invalid ``status`` values are rejected explicitly rather than silently coerced.
    """
    if not isinstance(data, dict):
        return None, ["Active plan pointer must be a JSON object."]

    errors: list[str] = []
    norm_path = ""
    try:
        norm_path = _validate_plan_relpath_pure(str(data.get("plan_path") or ""))
    except ValueError as exc:
        errors.append(str(exc))

    clean_phase = sanitize_text(str(data.get("current_phase") or "")).strip()
    if not clean_phase:
        errors.append("current_phase must be non-empty (e.g., '2.1').")

    raw_status = data.get("status")
    clean_status = (
        "pending"
        if raw_status is None or str(raw_status).strip() == ""
        else str(raw_status).strip().lower()
    )
    if clean_status not in valid_statuses:
        errors.append(
            f"Invalid plan status '{clean_status}'. Must be one of: {', '.join(valid_statuses)}"
        )

    if errors:
        return None, errors

    return (
        {
            "schema_version": str(data.get("schema_version") or PLAN_SCHEMA_VERSION),
            "plan_path": norm_path,
            "current_phase": clean_phase,
            "phase_title": sanitize_text(str(data.get("phase_title") or "")).strip()[: max(0, int(max_title_chars))],
            "status": clean_status,
            "notes": sanitize_text(str(data.get("notes") or "")).strip()[: max(0, int(max_notes_chars))],
            "updated_at": str(data.get("updated_at") or ""),
        },
        [],
    )


def serialize_plan_pointer(payload: dict[str, Any]) -> str:
    """Serialize an active plan pointer payload as canonical sorted-key UTF-8 JSON with trailing newline."""
    return json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def set_active_plan(
    project_dir: str | Path,
    *,
    plan_path: str,
    current_phase: str,
    phase_title: str = "",
    status: str = "pending",
    notes: str = "",
    local: bool = False,
) -> dict[str, Any]:
    """Create or update the active plan pointer (git-tracked by default, or local override)."""
    root = Path(project_dir).resolve()
    validated, errors = validate_plan_pointer_payload(
        {
            "schema_version": PLAN_SCHEMA_VERSION,
            "plan_path": plan_path,
            "current_phase": current_phase,
            "phase_title": phase_title,
            "status": status,
            "notes": notes,
        }
    )
    if errors or validated is None:
        raise ValueError("; ".join(errors))
    norm_path = _validate_plan_relpath(root, validated["plan_path"])

    payload = {
        **validated,
        "plan_path": norm_path,
        "updated_at": _now_iso(),
    }

    pointer_rel = LOCAL_PLAN_POINTER_REL if local else TRACKED_PLAN_POINTER_REL
    pointer_path = root / pointer_rel
    pointer_path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(pointer_path, serialize_plan_pointer(payload))

    return {
        **payload,
        "scope": "local" if local else "tracked",
        "pointer_file": pointer_rel.as_posix(),
        "plan_exists": (root / norm_path).is_file(),
    }


def load_active_plan(project_dir: str | Path) -> dict[str, Any] | None:
    """Load the active plan pointer (local override precedes tracked pointer). Returns None if unset."""
    root = Path(project_dir).resolve()
    candidates = (
        ("local", LOCAL_PLAN_POINTER_REL),
        ("tracked", TRACKED_PLAN_POINTER_REL),
    )
    for scope, rel in candidates:
        pointer_path = root / rel
        if not pointer_path.exists():
            continue
        try:
            data = json.loads(pointer_path.read_text(encoding="utf-8"))
            validated, errors = validate_plan_pointer_payload(data)
            if errors or validated is None:
                raise ValueError("; ".join(errors))
            norm_path = _validate_plan_relpath(root, validated["plan_path"])
            return {
                **validated,
                "plan_path": norm_path,
                "scope": scope,
                "pointer_file": rel.as_posix(),
                "plan_exists": (root / norm_path).is_file(),
                "corrupt": False,
                "error": None,
            }
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            return {
                "schema_version": None,
                "plan_path": None,
                "current_phase": None,
                "phase_title": None,
                "status": None,
                "notes": None,
                "updated_at": None,
                "scope": scope,
                "pointer_file": rel.as_posix(),
                "plan_exists": False,
                "corrupt": True,
                "error": str(exc),
            }
    return None


def clear_active_plan(
    project_dir: str | Path,
    *,
    local: bool = False,
    both: bool = False,
) -> dict[str, Any]:
    """Remove the local, tracked, or both active plan pointer file(s)."""
    root = Path(project_dir).resolve()
    targets: list[Path] = []
    if both:
        targets = [LOCAL_PLAN_POINTER_REL, TRACKED_PLAN_POINTER_REL]
    elif local:
        targets = [LOCAL_PLAN_POINTER_REL]
    else:
        targets = [TRACKED_PLAN_POINTER_REL]

    cleared: list[str] = []
    for rel in targets:
        path = root / rel
        if path.exists():
            path.unlink(missing_ok=True)
            cleared.append(rel.as_posix())
    return {"removed": bool(cleared), "cleared": sorted(cleared)}
