"""Persistent compact user taste & analogy preference store (Plan 13.1).

Stores cross-window, cross-harness communication and verification taste in:
- Global: `$CRSI_HOME/.crsi/user_taste.json`
- Local override (optional): `<project>/.crsi_local/user_taste.json`

Project-local keys override global keys on load. Writes are schema-validated,
privacy-checked via `sanitize_text()`, and committed atomically under `file_lock`.
"""

from __future__ import annotations

from datetime import datetime
import json
import math
from pathlib import Path
import re
from typing import Any

from crsi_kit.sim_store import atomic_write_text, file_lock, resolve_home_dir, sanitize_text

SCHEMA_VERSION = "1"
GLOBAL_TASTE_REL = Path(".crsi") / "user_taste.json"
LOCAL_TASTE_REL = Path(".crsi_local") / "user_taste.json"
TASTE_LOCK_NAME = ".crsi_user_taste.lock"
MAX_ORIENT_TOKENS = 200
MAX_LIST_ITEMS = 12
MAX_ITEM_CHARS = 180
MAX_TEXT_CHARS = 320

_MUTABLE_KEYS = frozenset({
    "response_style",
    "verification_rules",
    "analogy_preferences",
    "handoff_contract",
    "skill_reuse_first",
})
_ALLOWED_KEYS = _MUTABLE_KEYS | frozenset({"schema_version", "updated_at"})
_REDACTION_MARKERS = ("[REDACTED_SECRET]", "[REDACTED_EMAIL]", "[USER_HOME]", "[DRIVE_URL]")
_TOKEN_SPLIT_RE = re.compile(r"\S+")


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def estimate_tokens(text: str) -> int:
    """Conservative deterministic token estimate (max of word count and 4-char chunks)."""
    cleaned = str(text or "").strip()
    if not cleaned:
        return 0
    return max(len(_TOKEN_SPLIT_RE.findall(cleaned)), int(math.ceil(len(cleaned) / 4.0)))


def default_user_taste() -> dict[str, Any]:
    """Return safe, privacy-clean v1 user taste defaults."""
    return {
        "schema_version": SCHEMA_VERSION,
        "response_style": ["direct", "short", "no fluff", "flag unwired gaps honestly"],
        "verification_rules": [
            "never claim automatic without E2E proof",
            "emit proof block and step-by-step verify commands",
        ],
        "analogy_preferences": "concise structural analogies only when clarifying decisions",
        "handoff_contract": "proof block + 3-5 verify commands + copy-paste next-window handoff",
        "skill_reuse_first": True,
        "updated_at": "",
    }


def resolve_taste_paths(
    project_dir: str | Path | None = None, *, home_dir: str | Path | None = None
) -> dict[str, Path | None]:
    """Resolve global (`$CRSI_HOME/.crsi/user_taste.json`) and optional local paths."""
    global_path = resolve_home_dir(home_dir) / GLOBAL_TASTE_REL
    local_path = (
        Path(str(project_dir).strip()).expanduser().resolve() / LOCAL_TASTE_REL
        if project_dir is not None and str(project_dir).strip()
        else None
    )
    return {"global": global_path, "local": local_path}


def _check_privacy(raw_text: str, field_name: str, *, strict: bool) -> str:
    cleaned = sanitize_text(raw_text)
    if strict and any(marker in cleaned for marker in _REDACTION_MARKERS):
        raise ValueError(
            f"user_taste field {field_name!r} rejected by privacy sanitizer "
            "(contains secret, email, local home path, or Drive URL)."
        )
    return cleaned


def _normalize_str_list(value: Any, field_name: str, *, strict_privacy: bool) -> list[str]:
    if isinstance(value, str):
        raw_items = [p.strip() for p in re.split(r"[,;\n]+", value) if p.strip()]
    elif isinstance(value, list):
        raw_items = []
        for item in value:
            if not isinstance(item, str):
                raise ValueError(f"user_taste field {field_name!r} items must be strings.")
            if item.strip():
                raw_items.append(item.strip())
    else:
        raise ValueError(f"user_taste field {field_name!r} must be a list of strings or a string.")

    result: list[str] = []
    seen: set[str] = set()
    for item in raw_items:
        safe = _check_privacy(item, field_name, strict=strict_privacy)[:MAX_ITEM_CHARS]
        if safe and safe.lower() not in seen:
            seen.add(safe.lower())
            result.append(safe)
        if len(result) >= MAX_LIST_ITEMS:
            break
    return result


def validate_user_taste(
    payload: dict[str, Any],
    *,
    partial: bool = False,
    strict_privacy: bool = True,
) -> dict[str, Any]:
    """Validate and normalize a v1 user taste dict (full or partial update)."""
    if not isinstance(payload, dict):
        raise ValueError("user_taste payload must be a JSON object.")
    unknown = sorted(set(payload.keys()) - _ALLOWED_KEYS)
    if unknown:
        raise ValueError(f"Unknown user_taste key(s): {', '.join(unknown)}")
    if "schema_version" in payload and str(payload["schema_version"]) != SCHEMA_VERSION:
        raise ValueError(f"Unsupported user_taste schema_version: {payload['schema_version']!r}")

    out: dict[str, Any] = {} if partial else default_user_taste()
    if "response_style" in payload:
        out["response_style"] = _normalize_str_list(
            payload["response_style"], "response_style", strict_privacy=strict_privacy
        )
    if "verification_rules" in payload:
        out["verification_rules"] = _normalize_str_list(
            payload["verification_rules"], "verification_rules", strict_privacy=strict_privacy
        )
    if "analogy_preferences" in payload:
        val = payload["analogy_preferences"]
        if not isinstance(val, str):
            raise ValueError("user_taste field 'analogy_preferences' must be a string.")
        out["analogy_preferences"] = _check_privacy(
            val, "analogy_preferences", strict=strict_privacy
        )[:MAX_TEXT_CHARS]
    if "handoff_contract" in payload:
        val = payload["handoff_contract"]
        if isinstance(val, bool):
            out["handoff_contract"] = val
        elif isinstance(val, str):
            out["handoff_contract"] = _check_privacy(
                val, "handoff_contract", strict=strict_privacy
            )[:MAX_TEXT_CHARS]
        else:
            raise ValueError("user_taste field 'handoff_contract' must be a bool or string.")
    if "skill_reuse_first" in payload:
        val = payload["skill_reuse_first"]
        if not isinstance(val, bool):
            raise ValueError("user_taste field 'skill_reuse_first' must be a boolean.")
        out["skill_reuse_first"] = val
    if "updated_at" in payload:
        val = payload["updated_at"]
        if not isinstance(val, str):
            raise ValueError("user_taste field 'updated_at' must be an ISO timestamp string.")
        out["updated_at"] = _check_privacy(val, "updated_at", strict=strict_privacy)[:64]

    if not partial:
        out["schema_version"] = SCHEMA_VERSION
    return out


def _read_taste_file(path: Path | None) -> dict[str, Any] | None:
    if path is None or not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return (
            validate_user_taste(raw, partial=True, strict_privacy=False)
            if isinstance(raw, dict)
            else None
        )
    except (OSError, json.JSONDecodeError, ValueError):
        return None


def load_user_taste(
    project_dir: str | Path | None = None, *, home_dir: str | Path | None = None
) -> dict[str, Any]:
    """Load effective user taste: defaults <- global <- project-local override."""
    paths = resolve_taste_paths(project_dir=project_dir, home_dir=home_dir)
    merged = default_user_taste()
    for scope_key in ("global", "local"):
        layer = _read_taste_file(paths[scope_key])
        if layer:
            merged.update(layer)
    merged["schema_version"] = SCHEMA_VERSION
    return merged


def _resolve_target_path(scope: str, project_dir: str | Path | None, home_dir: str | Path | None) -> Path:
    norm = str(scope or "global").strip().lower()
    paths = resolve_taste_paths(project_dir=project_dir, home_dir=home_dir)
    if norm == "global":
        assert paths["global"] is not None
        return paths["global"]
    if norm == "local":
        if paths["local"] is None:
            raise ValueError("project_dir is required when scope='local'.")
        return paths["local"]
    raise ValueError(f"Unsupported user_taste scope: {scope!r} (expected 'global' or 'local').")


def save_user_taste(
    payload: dict[str, Any], *, scope: str = "global", project_dir: str | Path | None = None, home_dir: str | Path | None = None
) -> Path:
    """Validate and atomically write user_taste.json to global or project-local scope."""
    norm = str(scope or "global").strip().lower()
    validated = validate_user_taste(payload, partial=(norm == "local"), strict_privacy=True)
    validated["schema_version"] = SCHEMA_VERSION
    validated["updated_at"] = _now_iso()
    target = _resolve_target_path(norm, project_dir, home_dir)
    with file_lock(target.with_name(TASTE_LOCK_NAME)):
        atomic_write_text(target, json.dumps(validated, indent=2, ensure_ascii=False) + "\n")
    return target


def update_user_taste(
    updates: dict[str, Any], *, scope: str = "global", project_dir: str | Path | None = None, home_dir: str | Path | None = None
) -> dict[str, Any]:
    """Merge validated partial updates into global or local user_taste.json."""
    if not isinstance(updates, dict) or not updates:
        raise ValueError("updates must be a non-empty dict.")
    bad_keys = sorted(set(updates.keys()) - _MUTABLE_KEYS)
    if bad_keys:
        raise ValueError(f"Non-updatable user_taste key(s): {', '.join(bad_keys)}")

    norm = str(scope or "global").strip().lower()
    clean_updates = validate_user_taste(updates, partial=True, strict_privacy=True)
    target = _resolve_target_path(norm, project_dir, home_dir)
    with file_lock(target.with_name(TASTE_LOCK_NAME)):
        existing = _read_taste_file(target) or ({} if norm == "local" else default_user_taste())
        existing.update(clean_updates)
        existing["schema_version"] = SCHEMA_VERSION
        existing["updated_at"] = _now_iso()
        atomic_write_text(target, json.dumps(existing, indent=2, ensure_ascii=False) + "\n")
    return load_user_taste(project_dir=project_dir, home_dir=home_dir)


def reset_user_taste(
    *, scope: str = "global", project_dir: str | Path | None = None, home_dir: str | Path | None = None
) -> dict[str, Any]:
    """Reset global taste to safe defaults, or remove the project-local override file."""
    norm = str(scope or "global").strip().lower()
    target = _resolve_target_path(norm, project_dir, home_dir)
    with file_lock(target.with_name(TASTE_LOCK_NAME)):
        if norm == "local":
            target.unlink(missing_ok=True)
        else:
            defaults = default_user_taste()
            defaults["updated_at"] = _now_iso()
            atomic_write_text(target, json.dumps(defaults, indent=2, ensure_ascii=False) + "\n")
    return load_user_taste(project_dir=project_dir, home_dir=home_dir)


def _truncate_to_token_budget(text: str, max_tokens: int) -> str:
    budget = max(1, min(int(max_tokens), MAX_ORIENT_TOKENS))
    if estimate_tokens(text) <= budget:
        return text
    char_limit = max(4, budget * 4 - 3)
    words = text[:char_limit].rstrip().split()
    while words and estimate_tokens(" ".join(words) + "...") > budget:
        words.pop()
    return (" ".join(words) + "...") if words else (text[: max(1, char_limit)] + "...")[: budget * 4]


def format_taste_for_orient(
    taste: dict[str, Any] | None = None,
    *,
    project_dir: str | Path | None = None,
    home_dir: str | Path | None = None,
    max_tokens: int = MAX_ORIENT_TOKENS,
) -> str:
    """Format user taste into a deterministic, sanitized, <=200-token orient block."""
    data = (
        validate_user_taste(taste, partial=False, strict_privacy=False)
        if taste is not None
        else load_user_taste(project_dir=project_dir, home_dir=home_dir)
    )
    parts: list[str] = []
    style = [sanitize_text(s) for s in data.get("response_style") or [] if sanitize_text(s)]
    if style:
        parts.append("Style: " + ", ".join(style))
    verify = [sanitize_text(v) for v in data.get("verification_rules") or [] if sanitize_text(v)]
    if verify:
        parts.append("Verify: " + "; ".join(verify))
    analogy = sanitize_text(str(data.get("analogy_preferences") or ""))
    if analogy:
        parts.append("Analogies: " + analogy)
    handoff = data.get("handoff_contract")
    if isinstance(handoff, bool):
        parts.append("Handoff: " + ("required" if handoff else "optional"))
    elif isinstance(handoff, str) and sanitize_text(handoff):
        parts.append("Handoff: " + sanitize_text(handoff))
    parts.append("Reuse skills first: " + ("yes" if bool(data.get("skill_reuse_first", True)) else "no"))
    return _truncate_to_token_budget(" | ".join(parts), max_tokens=max_tokens)
