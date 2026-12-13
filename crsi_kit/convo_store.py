"""Global Human Conversation Journal & Backtracking Store (Layer C).

Designed strictly for human record, learning, and backtracking without polluting
AI `crsi-status` token budgets:
- Stored globally at `$CRSI_HOME/.crsi/conversations.jsonl` (lockfile `.crsi_conversations.lock`)
  with a `project` field for per-project or global export & Studio filtering.
- Replaces personal details with clean sample placeholders (`you@example.com`,
  `<USER_HOME>`, `<HOME>`, `<API_KEY>`, `<DRIVE_ID>`) so exported logs pass privacy hygiene.
- Captures structured, measurable fields: `thinking_effort`, nullable `prompt_what`,
  `insight`, `important_facts`, `pareto_80_20`, and constructable 5W1H dimensions
  (`why`, `how`, `why_this`, `why_now`, `where`, `who`).
- Supports weighted relevance retrieval (`query_conversations`) so an AI only pulls
  top-K relevant turns on explicit demand instead of scanning full history.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
from typing import Any

from crsi_kit.convo_export import (
    CONVO_MD_FILENAME as CONVO_MD_FILENAME,
    export_conversations_csv as export_conversations_csv,
    export_conversations_markdown as export_conversations_markdown,
    prompt_gitignore_convo_choice as prompt_gitignore_convo_choice,
    scaffold_convo_log as scaffold_convo_log,
)
from crsi_kit.convo_quarantine import (
    CONVO_LOCK_FILENAME as CONVO_LOCK_FILENAME,
    CONVO_QUARANTINE_REL as CONVO_QUARANTINE_REL,
    CONVO_QUARANTINE_SCHEMA_VERSION as CONVO_QUARANTINE_SCHEMA_VERSION,
    CONVO_REL as CONVO_REL,
    ConvoCorruptionError as ConvoCorruptionError,
    ConvoJournalError as ConvoJournalError,
    _lock_path_for,
    conversations_path as conversations_path,
    conversations_quarantine_path as conversations_quarantine_path,
    format_corruption_error,
    inspect_conversations as inspect_conversations,
    repair_conversations as repair_conversations,
    scan_conversations,
)
from crsi_kit.sim_store import (
    _normalize_tags,
    _now_iso,
    atomic_write_text,
    file_lock,
    sanitize_text,
)

CONVO_SCHEMA_VERSION = 1

VALID_THINKING_EFFORTS = ("low", "medium", "high", "unknown")
FIVE_W_ONE_H_FIELDS = ("why", "how", "why_this", "why_now", "where", "who")

_ALLOWED_SAMPLE_EMAILS = {
    "you@example.com",
    "user@example.com",
    "alice@example.com",
    "bob@example.com",
    "client@acme.com",
    "noreply@digest.com",
    "peer@team.org",
    "legal@partner.org",
}

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_WIN_USER_RE = re.compile(r"[A-Za-z]:\\Users\\[^\\\s\"'`]+", re.IGNORECASE)
_UNIX_HOME_RE = re.compile(r"(?:/Users/|/home/)[A-Za-z0-9._-]+")
_PHONE_RE = re.compile(r"(?<!\w)(?:\+?\d{1,3}[\s.-]?)?(?:\(\d{3}\)|\d{3})[\s.-]\d{3}[\s.-]\d{4}(?!\w)")
_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "been", "by", "can", "do",
    "for", "from", "had", "has", "have", "how", "i", "if", "in", "is", "it",
    "me", "my", "no", "not", "of", "on", "or", "our", "so", "that", "the",
    "their", "them", "then", "there", "these", "they", "this", "to", "was",
    "we", "were", "what", "when", "where", "which", "who", "why", "will",
    "with", "yes", "you", "your",
}

_TRIVIAL_PROMPTS = {"yes", "y", "no", "n", "ok", "okay", "sure", "go", "proceed", "continue", "done", "thanks", "thank you"}


def sanitize_convo_text(text: str | None) -> str:
    """Replace personal emails, home paths, phone numbers, and secrets with safe sample values."""
    if not text:
        return ""
    cleaned = str(text)
    cleaned = _WIN_USER_RE.sub("<USER_HOME>", cleaned)
    cleaned = _UNIX_HOME_RE.sub("<HOME>", cleaned)
    cleaned = _PHONE_RE.sub("555-010-0000", cleaned)

    preserved: list[str] = []

    def _stash_or_sample(match: re.Match[str]) -> str:
        addr = match.group(0)
        replacement = addr if addr.lower() in _ALLOWED_SAMPLE_EMAILS else "you@example.com"
        idx = len(preserved)
        preserved.append(replacement)
        return f"__CRSI_EMAIL_SAMPLE_{idx}__"

    cleaned = _EMAIL_RE.sub(_stash_or_sample, cleaned)
    cleaned = sanitize_text(cleaned)
    for idx, sample_addr in enumerate(preserved):
        cleaned = cleaned.replace(f"__CRSI_EMAIL_SAMPLE_{idx}__", sample_addr)
    return cleaned.strip()


def _clean_optional_field(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = sanitize_convo_text(value)
    if not cleaned or cleaned.lower() in ("none", "null", "n/a", "skip", "-"):
        return None
    return cleaned


def _normalize_effort(value: str | None) -> str:
    norm = str(value or "unknown").strip().lower()
    if norm in VALID_THINKING_EFFORTS:
        return norm
    if norm in ("hi", "deep", "max"):
        return "high"
    if norm in ("med", "mid", "normal", "standard"):
        return "medium"
    if norm in ("lo", "fast", "minimal"):
        return "low"
    raise ConvoJournalError(
        f"Invalid thinking_effort '{value}'. Must be one of: {', '.join(VALID_THINKING_EFFORTS)}"
    )


def _normalize_str_list(items: list[str] | str | None, *, max_items: int = 12) -> list[str]:
    if not items:
        return []
    raw_list = [items] if isinstance(items, str) else list(items)
    out: list[str] = []
    seen: set[str] = set()
    for item in raw_list:
        cleaned = sanitize_convo_text(str(item))
        if not cleaned or cleaned in seen:
            continue
        seen.add(cleaned)
        out.append(cleaned)
        if len(out) >= max_items:
            break
    return out


def _is_trivial_prompt(prompt: str) -> bool:
    norm = re.sub(r"[^a-z0-9\s]", "", prompt.lower()).strip()
    return not norm or norm in _TRIVIAL_PROMPTS


def load_conversations(
    *,
    project: str | None = None,
    thinking_effort: str | None = None,
    tag: str | None = None,
    session_id: str | None = None,
    home_dir: str | Path | None = None,
    store_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Load conversation turns from the global JSONL store with optional filters.

    Fail-loud & read-only: raises `ConvoCorruptionError` with exact 1-based line numbers
    if any malformed JSON line, non-object JSON line, or row missing `turn_id` is found,
    without mutating disk.
    """
    path = conversations_path(home_dir, store_path)
    if not path.exists():
        return []
    rows, _valid_raw, corrupt_lines = scan_conversations(path)
    if corrupt_lines:
        raise ConvoCorruptionError(
            format_corruption_error(path, corrupt_lines),
            path=path,
            corrupt_lines=corrupt_lines,
        )

    if project:
        proj_low = project.strip().lower()
        rows = [r for r in rows if str(r.get("project") or "").strip().lower() == proj_low]
    if thinking_effort:
        eff_low = thinking_effort.strip().lower()
        rows = [r for r in rows if str(r.get("thinking_effort") or "unknown").strip().lower() == eff_low]
    if tag:
        tag_low = tag.strip().lower()
        rows = [r for r in rows if tag_low in [str(t).lower() for t in (r.get("tags") or [])]]
    if session_id:
        rows = [r for r in rows if str(r.get("session_id") or "") == session_id]
    return rows


def add_conversation_turn(
    *,
    prompt: str,
    insight: str,
    pareto_80_20: str,
    important_facts: list[str] | str | None = None,
    project: str = "global",
    model: str = "unknown",
    thinking_effort: str = "unknown",
    prompt_what: str | None = None,
    why: str | None = None,
    how: str | None = None,
    why_this: str | None = None,
    why_now: str | None = None,
    where: str | None = None,
    who: str | None = None,
    tags: list[str] | str | None = None,
    linked_sim_ids: list[str] | str | None = None,
    linked_files: list[str] | str | None = None,
    session_id: str | None = None,
    home_dir: str | Path | None = None,
    store_path: str | Path | None = None,
    sync_md_path: str | Path | None = None,
) -> dict[str, Any]:
    """Append one sanitized, structured conversation turn to `$CRSI_HOME/.crsi/conversations.jsonl`."""
    clean_prompt = sanitize_convo_text(prompt)
    clean_insight = sanitize_convo_text(insight)
    clean_pareto = sanitize_convo_text(pareto_80_20)
    if not clean_prompt:
        raise ConvoJournalError("prompt cannot be empty.")
    if not clean_insight:
        raise ConvoJournalError("insight cannot be empty.")
    if not clean_pareto:
        raise ConvoJournalError("pareto_80_20 cannot be empty.")

    effort = _normalize_effort(thinking_effort)
    clean_what = None if _is_trivial_prompt(clean_prompt) else _clean_optional_field(prompt_what)
    clean_project = sanitize_convo_text(project) or "global"
    clean_model = sanitize_convo_text(model) or "unknown"
    now_iso = _now_iso()
    resolved_session = sanitize_convo_text(session_id) if session_id else now_iso[:10]

    path = conversations_path(home_dir, store_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with file_lock(_lock_path_for(path)):
        existing = load_conversations(home_dir=home_dir, store_path=path)
        existing_ids = {str(r.get("turn_id")) for r in existing}
        seq = len(existing) + 1
        while f"CONV-{seq:04d}" in existing_ids:
            seq += 1
        turn_id = f"CONV-{seq:04d}"
        project_count = sum(1 for r in existing if str(r.get("project") or "") == clean_project)
        entry: dict[str, Any] = {
            "schema_version": CONVO_SCHEMA_VERSION,
            "turn_id": turn_id,
            "session_id": resolved_session,
            "turn_index": project_count + 1,
            "timestamp": now_iso,
            "project": clean_project,
            "model": clean_model,
            "thinking_effort": effort,
            "prompt": clean_prompt,
            "prompt_what": clean_what,
            "insight": clean_insight,
            "important_facts": _normalize_str_list(important_facts, max_items=10),
            "pareto_80_20": clean_pareto,
            "why": _clean_optional_field(why),
            "how": _clean_optional_field(how),
            "why_this": _clean_optional_field(why_this),
            "why_now": _clean_optional_field(why_now),
            "where": _clean_optional_field(where),
            "who": _clean_optional_field(who),
            "tags": _normalize_tags(tags),
            "linked_sim_ids": _normalize_str_list(linked_sim_ids, max_items=12),
            "linked_files": _normalize_str_list(linked_files, max_items=12),
            "promoted_gist_id": None,
        }
        with path.open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")

    if sync_md_path is not None:
        md_target = Path(sync_md_path).resolve()
        proj_entries = load_conversations(project=clean_project, home_dir=home_dir, store_path=path)
        atomic_write_text(md_target, export_conversations_markdown(proj_entries, project=clean_project))
    return entry


def _tokenize(text: str) -> set[str]:
    return {
        tok
        for tok in re.findall(r"[a-z0-9_]+", str(text or "").lower())
        if len(tok) >= 2 and tok not in _STOPWORDS
    }


def _recency_weight(timestamp_iso: str, now: datetime) -> float:
    try:
        dt = datetime.fromisoformat(timestamp_iso.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        age_days = max(0.0, (now - dt.astimezone(timezone.utc)).total_seconds() / 86400.0)
        return math.exp(-age_days / 30.0)
    except (ValueError, TypeError):
        return 0.5


def query_conversations(
    query: str,
    *,
    project: str | None = None,
    limit: int = 3,
    min_relevance: float = 0.05,
    home_dir: str | Path | None = None,
    store_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Weighted relevance retrieval over global conversations (never dumps full log).

    Ranks turns by weighted field overlap (`tags`, `prompt_what`, `insight`, `pareto_80_20`,
    5W1H dimensions, `important_facts`, `prompt`), project match boost, and recency decay.
    """
    q_terms = _tokenize(query)
    if not q_terms:
        return []
    capped_limit = max(1, min(10, int(limit)))
    entries = load_conversations(project=project, home_dir=home_dir, store_path=store_path)
    if not entries:
        return []

    now = datetime.now(timezone.utc)
    proj_low = project.strip().lower() if project else None
    scored: list[tuple[float, dict[str, Any]]] = []

    field_weights = (
        ("tags", 2.5),
        ("prompt_what", 2.2),
        ("insight", 2.0),
        ("pareto_80_20", 1.8),
        ("why", 1.3),
        ("how", 1.3),
        ("why_this", 1.2),
        ("why_now", 1.1),
        ("where", 1.0),
        ("who", 1.0),
        ("important_facts", 1.2),
        ("prompt", 0.9),
    )

    for entry in entries:
        raw_score = 0.0
        max_possible = 0.0
        for field, weight in field_weights:
            val = entry.get(field)
            if not val:
                continue
            text = " ".join(val) if isinstance(val, list) else str(val)
            tokens = _tokenize(text)
            if not tokens:
                continue
            overlap = len(q_terms & tokens)
            if overlap:
                raw_score += weight * (overlap / len(q_terms))
            max_possible += weight
        if raw_score <= 0.0:
            continue
        norm_match = raw_score / max(1.0, min(max_possible, 6.0))
        recency = _recency_weight(str(entry.get("timestamp") or ""), now)
        proj_boost = 0.20 if (proj_low and str(entry.get("project") or "").strip().lower() == proj_low) else 0.0
        relevance = round(min(1.0, (0.75 * norm_match) + (0.15 * recency) + proj_boost), 4)
        if relevance < min_relevance:
            continue
        compact = {
            "turn_id": entry["turn_id"],
            "timestamp": entry.get("timestamp"),
            "project": entry.get("project"),
            "thinking_effort": entry.get("thinking_effort", "unknown"),
            "relevance": relevance,
            "prompt_what": entry.get("prompt_what"),
            "insight": entry.get("insight"),
            "pareto_80_20": entry.get("pareto_80_20"),
            "why": entry.get("why"),
            "how": entry.get("how"),
            "tags": entry.get("tags") or [],
            "linked_sim_ids": entry.get("linked_sim_ids") or [],
        }
        scored.append((relevance, compact))

    scored.sort(key=lambda item: (item[0], str(item[1].get("timestamp") or "")), reverse=True)
    return [item for _, item in scored[:capped_limit]]


def promote_turn_to_gist(
    turn_id: str,
    *,
    kind: str = "mental_model",
    home_dir: str | Path | None = None,
    store_path: str | Path | None = None,
    gist_store_path: str | Path | None = None,
) -> dict[str, Any]:
    """Promote a high-value conversation turn into a Layer B Generalized Gist."""
    from crsi_kit.gist_store import add_gist

    path = conversations_path(home_dir, store_path)
    with file_lock(_lock_path_for(path)):
        entries = load_conversations(home_dir=home_dir, store_path=path)
        target_idx = next((i for i, e in enumerate(entries) if e.get("turn_id") == turn_id), None)
        if target_idx is None:
            raise ConvoJournalError(f"Conversation turn '{turn_id}' not found.")
        entry = entries[target_idx]
        summary_parts = [str(entry.get("insight") or "")]
        if entry.get("pareto_80_20"):
            summary_parts.append(f"80/20: {entry['pareto_80_20']}")
        summary = " ".join(summary_parts)[:395].strip()
        gist = add_gist(
            kind=kind,
            summary=summary,
            concept_tags=entry.get("tags") or [str(entry.get("project") or "general")],
            open_question=entry.get("prompt_what")[:235] if entry.get("prompt_what") else None,
            epistemic_status="grounded_note",
            source_mode="chat_distill",
            note=f"Promoted from {turn_id} ({entry.get('project', 'global')})",
            home_dir=home_dir,
            store_path=gist_store_path,
        )
        entry["promoted_gist_id"] = gist["gist_id"]
        entries[target_idx] = entry
        payload = "\n".join(json.dumps(e, ensure_ascii=False) for e in entries) + "\n"
        atomic_write_text(path, payload)
    return {"turn_id": turn_id, "gist_id": gist["gist_id"], "gist": gist}


