"""User-wide Generalized Conversational Gist store (Layer B Fuzzy-Trace cognitive memory).

Implements the v1 Generalized Gist schema specified in `docs/COGNITIVE_MEMORY_ARCHITECTURE.md`:
- Stored outside Git at `$CRSI_HOME/.crsi/gists.jsonl` (lockfile `.crsi_gists.lock`),
  strictly isolated via `resolve_home_dir()` — works with OR without a Git repo or `sim_ledger.json`.
- Enforces Fuzzy-Trace compression (`summary <= 400` chars, `open_question <= 240` chars),
  forbidding verbatim chat transcript hoarding.
- Preserves strict epistemic separation: `epistemic_status` is strictly one of
  `curiosity | hypothesis | grounded_note | reinforced` (never evaluator-verified proof).
- Models reconsolidation (`revise_gist` with `revises` lineage) and observable strengthening
  (`reinforce_gist` incrementing `recurrence_count` and `last_recalled_at`).
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import time
from typing import Any
from urllib.parse import urlparse

from crsi_kit.sim_store import (
    _normalize_tags,
    _now_iso,
    atomic_write_text,
    file_lock,
    generate_multidevice_id,
    resolve_home_dir,
    sanitize_text,
)

GIST_SCHEMA_VERSION = 1
GISTS_REL = Path(".crsi") / "gists.jsonl"
GISTS_LOCK_FILENAME = ".crsi_gists.lock"

MAX_SUMMARY_CHARS = 400
MAX_OPEN_QUESTION_CHARS = 240
MAX_NOTE_CHARS = 400

VALID_GIST_KINDS = ("mental_model", "curiosity", "research_note", "preference", "principle")
VALID_EPISTEMIC_STATUSES = ("curiosity", "hypothesis", "grounded_note", "reinforced")
VALID_GIST_STATUSES = ("active", "revised", "archived")
VALID_GIST_SOURCE_MODES = ("chat_distill", "manual", "research")
VALID_GIST_EVENTS = ("gist_added", "gist_revised", "gist_reinforced", "gist_archived")

_CORE_EVENT_KEYS = {
    "event_type",
    "event_id",
    "gist_id",
    "schema_version",
    "kind",
    "summary",
    "concept_tags",
    "open_question",
    "epistemic_status",
    "revises",
    "revised_by",
    "recurrence_count",
    "last_recalled_at",
    "created_at",
    "status",
    "source_mode",
    "reference_url",
    "note",
}

_PRIVATE_URL_HOSTS = {
    "docs.google.com",
    "drive.google.com",
    "sheets.google.com",
    "slides.google.com",
}

_LOCAL_URL_HOSTS = {
    "localhost",
    "127.0.0.1",
    "::1",
    "0.0.0.0",
}

_STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "been",
    "being",
    "but",
    "by",
    "can",
    "could",
    "did",
    "do",
    "does",
    "for",
    "from",
    "had",
    "has",
    "have",
    "how",
    "if",
    "in",
    "into",
    "is",
    "it",
    "its",
    "just",
    "more",
    "not",
    "of",
    "on",
    "onto",
    "or",
    "our",
    "should",
    "so",
    "than",
    "that",
    "the",
    "their",
    "them",
    "then",
    "there",
    "these",
    "they",
    "this",
    "to",
    "us",
    "was",
    "we",
    "were",
    "what",
    "when",
    "where",
    "which",
    "while",
    "who",
    "why",
    "will",
    "with",
    "would",
    "you",
    "your",
}

_GIST_DECAY_HALF_LIFE_DAYS = 90.0
_GIST_DECAY_FLOOR = 0.35
_BASE_FRESH_GIST_STRENGTH = 1.0 + math.log1p(1)

_DEFAULT_LOCK_TIMEOUT = 15.0
_NEAR_DUPLICATE_THRESHOLD = 0.55
_UNSET: Any = object()


class GistJournalError(ValueError):
    """Raised when a Generalized Gist journal or write violates schema, compression, or privacy invariants."""


# --------------------------------------------------------------------------- path & I/O helpers


def gists_path(
    home_dir: str | Path | None = None,
    *,
    store_path: str | Path | None = None,
) -> Path:
    """Return the append-only gist journal path (default: `$CRSI_HOME/.crsi/gists.jsonl`)."""
    if store_path is not None and str(store_path).strip():
        return Path(str(store_path).strip()).expanduser().resolve()
    return resolve_home_dir(home_dir) / GISTS_REL


def gists_lock_path(
    home_dir: str | Path | None = None,
    *,
    store_path: str | Path | None = None,
) -> Path:
    """Return the transient lockfile path guarding `gists.jsonl`."""
    return gists_path(home_dir, store_path=store_path).with_name(GISTS_LOCK_FILENAME)


def _read_text_retry(path: Path) -> str:
    last_err: PermissionError | None = None
    for attempt in range(10):
        try:
            return path.read_text(encoding="utf-8")
        except PermissionError as exc:
            last_err = exc
            if os.name != "nt":
                raise
            time.sleep(min(0.05, 0.01 * (attempt + 1)))
    if last_err is not None:
        raise last_err
    return path.read_text(encoding="utf-8")


def _read_jsonl_strict(path: Path) -> list[tuple[int, dict[str, Any]]]:
    """Read a JSONL gist journal strictly, reporting exact 1-based line numbers on corruption."""
    if not path.exists():
        return []
    raw_text = _read_text_retry(path)
    records: list[tuple[int, dict[str, Any]]] = []
    for lineno, line in enumerate(raw_text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        try:
            obj = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise GistJournalError(f"{path.name} line {lineno}: malformed JSON ({exc.msg})") from exc
        if not isinstance(obj, dict):
            raise GistJournalError(f"{path.name} line {lineno}: expected JSON object, got {type(obj).__name__}")
        records.append((lineno, obj))
    return records


def _append_gist_event_locked(path: Path, event: dict[str, Any]) -> None:
    """Append one serialized JSONL event crash-atomically while caller holds `.crsi_gists.lock`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = _read_text_retry(path) if path.exists() else ""
    if existing and not existing.endswith("\n"):
        existing += "\n"
    line = json.dumps(event, ensure_ascii=False)
    atomic_write_text(path, existing + line + "\n")


# --------------------------------------------------------------------------- normalization & validation helpers


def _collapse_ws(text: Any) -> str:
    raw = re.sub(r"[\r\n]+", " ", str(text or ""))
    return re.sub(r"\s{2,}", " ", raw).strip()


def _validate_summary(summary: Any) -> str:
    raw_clean = _collapse_ws(summary)
    if not raw_clean:
        raise GistJournalError("'summary' must be a non-empty compressed takeaway.")
    if len(raw_clean) > MAX_SUMMARY_CHARS:
        raise GistJournalError(
            f"'summary' exceeds hard {MAX_SUMMARY_CHARS}-char Fuzzy-Trace compression cap "
            f"(got {len(raw_clean)} chars). Distill the abstract takeaway instead of dumping raw transcripts."
        )
    scrubbed = _collapse_ws(sanitize_text(raw_clean))
    if not scrubbed:
        raise GistJournalError("'summary' is empty after privacy sanitization.")
    if len(scrubbed) > MAX_SUMMARY_CHARS:
        raise GistJournalError(
            f"Sanitized 'summary' exceeds hard {MAX_SUMMARY_CHARS}-char cap (got {len(scrubbed)} chars)."
        )
    return scrubbed


def _validate_open_question(open_question: Any) -> str | None:
    if open_question is None:
        return None
    raw_clean = _collapse_ws(open_question)
    if not raw_clean:
        return None
    if len(raw_clean) > MAX_OPEN_QUESTION_CHARS:
        raise GistJournalError(
            f"'open_question' exceeds hard {MAX_OPEN_QUESTION_CHARS}-char cap (got {len(raw_clean)} chars)."
        )
    scrubbed = _collapse_ws(sanitize_text(raw_clean))
    if not scrubbed:
        return None
    if len(scrubbed) > MAX_OPEN_QUESTION_CHARS:
        raise GistJournalError(
            f"Sanitized 'open_question' exceeds hard {MAX_OPEN_QUESTION_CHARS}-char cap (got {len(scrubbed)} chars)."
        )
    return scrubbed


def _validate_note(note: Any) -> str:
    scrubbed = _collapse_ws(sanitize_text(note))
    if len(scrubbed) > MAX_NOTE_CHARS:
        scrubbed = scrubbed[:MAX_NOTE_CHARS].rstrip()
    return scrubbed


def _validate_reference_url(url: Any) -> str | None:
    if url is None:
        return None
    cleaned = str(url).strip()
    if not cleaned:
        return None
    if sanitize_text(cleaned) != cleaned:
        raise GistJournalError("'reference_url' must not contain personal paths, emails, Drive URLs, or secrets.")
    parsed = urlparse(cleaned)
    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").lower()
    if scheme not in ("http", "https") or not host:
        raise GistJournalError(
            f"'reference_url' must be a public http:// or https:// URL, got '{cleaned}'."
        )
    if host in _PRIVATE_URL_HOSTS or host.endswith(".docs.google.com") or host.endswith(".drive.google.com"):
        raise GistJournalError(
            f"'reference_url' must be a public URL, never a private Google Drive/Docs link ('{host}')."
        )
    if host in _LOCAL_URL_HOSTS or host.endswith(".local") or host.endswith(".localhost"):
        raise GistJournalError(
            f"'reference_url' must be a public URL, never a local/loopback host ('{host}')."
        )
    return cleaned


def _validate_enum(value: Any, allowed: tuple[str, ...], field: str) -> str:
    cleaned = str(value or "").strip().lower()
    if cleaned not in allowed:
        raise GistJournalError(f"Invalid {field} '{value}'. Must be one of: {', '.join(allowed)}")
    return cleaned


def _generate_prefixed_id(
    prefix: str,
    existing_ids: set[str],
    *,
    id_mode: str | None = None,
    device_alias: str | None = None,
    home_dir: str | Path | None = None,
) -> str:
    mode = str(id_mode or os.environ.get("CRSI_ID_MODE") or "").strip().lower()
    if mode == "multi-device":
        while True:
            raw = generate_multidevice_id(device_alias=device_alias, home_dir=home_dir)
            suffix = raw[4:] if raw.startswith("SIM-") else raw
            candidate = f"{prefix}-{suffix}"
            if candidate not in existing_ids:
                return candidate
    next_num = len(existing_ids) + 1
    while f"{prefix}-{next_num:04d}" in existing_ids:
        next_num += 1
    return f"{prefix}-{next_num:04d}"


# --------------------------------------------------------------------------- tokenization & cycle helpers


def _stem_token(tok: str) -> str:
    """Conservative, bug-free English suffix stemmer (zero domain-specific rules)."""
    if len(tok) <= 3:
        return tok
    if tok.endswith("ies") and len(tok) > 4:
        return tok[:-3] + "y"
    if tok.endswith("ied") and len(tok) > 4:
        return tok[:-3] + "y"
    if tok.endswith("ation") and len(tok) > 6:
        return tok[:-5]
    if tok.endswith("tion") and len(tok) > 5:
        return tok[:-3]
    if tok.endswith("ment") and len(tok) > 5:
        return tok[:-4]
    if tok.endswith("ness") and len(tok) > 5:
        return tok[:-4]
    if tok.endswith("ing") and len(tok) > 5:
        stem = tok[:-3]
        if len(stem) >= 3 and stem[-1] == stem[-2] and stem[-1] not in "lszdf":
            stem = stem[:-1]
        return stem
    if tok.endswith("ed") and len(tok) > 4:
        stem = tok[:-2]
        if len(stem) >= 3 and stem[-1] == stem[-2] and stem[-1] not in "lszdf":
            stem = stem[:-1]
        return stem
    if tok.endswith(("ches", "shes", "xes", "zes", "sses")) and len(tok) > 5:
        return tok[:-2]
    if tok.endswith("s") and len(tok) > 3 and not tok.endswith(("ss", "us", "is")):
        return tok[:-1]
    return tok


def _tokenize_terms(text: str) -> list[str]:
    raw = re.findall(r"[a-z0-9]+", str(text or "").lower())
    out: list[str] = []
    for tok in raw:
        if len(tok) < 2 or tok in _STOPWORDS:
            continue
        stemmed = _stem_token(tok)
        if stemmed and len(stemmed) >= 2 and stemmed not in _STOPWORDS:
            out.append(stemmed)
    return out


def _concept_terms(concept_tags: list[str]) -> list[str]:
    terms: list[str] = []
    for tag in _normalize_tags(concept_tags):
        # Include exact normalized tag and split stemmed sub-tokens for cross-domain bridge recall
        terms.append(tag)
        terms.extend(_tokenize_terms(tag.replace("_", " ").replace("-", " ")))
    return terms


def _has_reach(edges: dict[str, set[str]], start: str, target: str) -> bool:
    visited: set[str] = set()
    stack = [start]
    while stack:
        node = stack.pop()
        if node == target:
            return True
        if node in visited:
            continue
        visited.add(node)
        stack.extend(edges.get(node, ()))
    return False


def _detect_any_cycle(edges: dict[str, set[str]]) -> list[str] | None:
    state: dict[str, int] = {}
    path: list[str] = []

    def _dfs(node: str) -> list[str] | None:
        state[node] = 1
        path.append(node)
        for nxt in sorted(edges.get(node, ())):
            st = state.get(nxt, 0)
            if st == 1:
                idx = path.index(nxt)
                return path[idx:] + [nxt]
            if st == 0:
                found = _dfs(nxt)
                if found is not None:
                    return found
        path.pop()
        state[node] = 2
        return None

    for node in sorted(edges):
        if state.get(node, 0) == 0:
            found = _dfs(node)
            if found is not None:
                return found
    return None


def _parse_iso_ts(raw: Any) -> float | None:
    if not raw or not isinstance(raw, str):
        return None
    try:
        dt = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        ts = dt.timestamp()
        return ts if math.isfinite(ts) else None
    except (ValueError, OSError, OverflowError):
        return None


def compute_gist_strength(
    gist: dict[str, Any],
    *,
    now: datetime | None = None,
    half_life_days: float = _GIST_DECAY_HALF_LIFE_DAYS,
) -> float:
    """Compute observable, deterministic gist strength from `recurrence_count` and recency decay.

    Formula:
      `(1.0 + log1p(max(1, recurrence_count))) * (floor + (1 - floor) * 0.5 ** (age_days / half_life_days))`
    Safe against missing, malformed, extreme-past, or future-dated timestamps (never NaN/inf).
    """
    if not isinstance(gist, dict):
        return round(_BASE_FRESH_GIST_STRENGTH * 0.85, 4)

    rec_raw = gist.get("recurrence_count", 1)
    if isinstance(rec_raw, bool):
        rec_count = 1
    else:
        try:
            rec_count = max(1, min(int(rec_raw), 1_000_000))
        except (TypeError, ValueError):
            rec_count = 1
    recurrence_factor = 1.0 + math.log1p(rec_count)

    if now is None:
        now_ts = datetime.now(timezone.utc).timestamp()
    else:
        dt_now = now.replace(tzinfo=timezone.utc) if now.tzinfo is None else now
        now_ts = dt_now.timestamp()

    recalled_ts = _parse_iso_ts(gist.get("last_recalled_at"))
    if recalled_ts is None:
        recalled_ts = _parse_iso_ts(gist.get("created_at"))
    if recalled_ts is None:
        age_days = 30.0
    else:
        age_days = max(0.0, min((now_ts - recalled_ts) / 86400.0, 36500.0))

    try:
        hl = float(half_life_days)
        if not math.isfinite(hl) or hl <= 0.0:
            hl = _GIST_DECAY_HALF_LIFE_DAYS
    except (TypeError, ValueError):
        hl = _GIST_DECAY_HALF_LIFE_DAYS

    decay_factor = _GIST_DECAY_FLOOR + (1.0 - _GIST_DECAY_FLOOR) * (0.5 ** (age_days / hl))
    strength = recurrence_factor * decay_factor
    if not math.isfinite(strength):
        return round(_BASE_FRESH_GIST_STRENGTH, 4)
    return round(max(0.05, strength), 4)


def _strength_rank_multiplier(strength: float) -> float:
    """Map observable gist strength to a bounded monotonic ranking multiplier (`[0.65, 1.75]`)."""
    if not isinstance(strength, (int, float)) or not math.isfinite(float(strength)):
        return 1.0
    ratio = float(strength) / _BASE_FRESH_GIST_STRENGTH
    mult = 0.70 + 0.30 * ratio
    return max(0.65, min(1.75, mult))


# --------------------------------------------------------------------------- deterministic replay


def _replay_gist_events(
    records: list[tuple[int, dict[str, Any]]],
) -> tuple[dict[str, dict[str, Any]], dict[str, list[dict[str, Any]]], list[dict[str, Any]], set[str]]:
    gists: dict[str, dict[str, Any]] = {}
    histories: dict[str, list[dict[str, Any]]] = {}
    errors: list[dict[str, Any]] = []
    seen_event_ids: set[str] = set()
    # Directed graph: newer_gist_id -> {prior_gist_id}
    revise_edges: dict[str, set[str]] = {}

    def _err(lineno: int, code: str, message: str) -> None:
        errors.append({"line": lineno, "code": code, "message": message})

    for lineno, event in records:
        etype = str(event.get("event_type") or "").strip()
        eid = str(event.get("event_id") or "").strip()
        gid = str(event.get("gist_id") or "").strip()
        schema_ver = event.get("schema_version")

        if etype not in VALID_GIST_EVENTS:
            _err(lineno, "invalid_event_type", f"Unknown event_type '{etype}'")
            continue
        if not eid:
            _err(lineno, "missing_event_id", "Missing required non-empty 'event_id'")
            continue
        if eid in seen_event_ids:
            _err(lineno, "duplicate_event_id", f"Duplicate event_id '{eid}'")
            continue
        seen_event_ids.add(eid)

        if not gid:
            _err(lineno, "missing_gist_id", "Missing required non-empty 'gist_id'")
            continue
        if isinstance(schema_ver, bool) or not isinstance(schema_ver, int) or schema_ver < 1:
            _err(lineno, "invalid_schema_version", f"Invalid schema_version '{schema_ver}'; expected integer >= 1")
            continue

        if etype in ("gist_added", "gist_revised"):
            if gid in gists:
                _err(lineno, "duplicate_gist_id", f"{etype} cannot reuse existing gist_id '{gid}'")
                continue

            revises = str(event.get("revises")).strip() if event.get("revises") else None
            if etype == "gist_added" and revises is not None:
                if revises == gid:
                    _err(lineno, "revise_self", f"{gid}: gist cannot revise itself")
                    continue
                if revises not in gists:
                    _err(lineno, "unknown_revises", f"{gid}: revises nonexistent gist_id '{revises}'")
                    continue
                revise_edges.setdefault(gid, set()).add(revises)
            elif etype == "gist_revised":
                if not revises:
                    _err(lineno, "missing_revises", f"{gid}: gist_revised requires non-empty 'revises'")
                    continue
                if revises == gid:
                    _err(lineno, "revise_self", f"{gid}: gist cannot revise itself")
                    continue
                if revises not in gists:
                    _err(lineno, "unknown_revises", f"{gid}: revises nonexistent gist_id '{revises}'")
                    continue
                if gists[revises]["status"] == "archived":
                    _err(lineno, "illegal_transition", f"{gid}: cannot revise archived gist '{revises}'")
                    continue
                if _has_reach(revise_edges, revises, gid):
                    _err(lineno, "revision_cycle", f"{gid}: revising '{revises}' creates a cycle")
                    continue
                revise_edges.setdefault(gid, set()).add(revises)

            try:
                kind = _validate_enum(event.get("kind"), VALID_GIST_KINDS, "kind")
                summary = _validate_summary(event.get("summary"))
                open_q = _validate_open_question(event.get("open_question"))
                epistemic = _validate_enum(event.get("epistemic_status"), VALID_EPISTEMIC_STATUSES, "epistemic_status")
                source_mode = _validate_enum(event.get("source_mode") or "manual", VALID_GIST_SOURCE_MODES, "source_mode")
                ref_url = _validate_reference_url(event.get("reference_url"))
            except GistJournalError as exc:
                _err(lineno, "schema_violation", f"{gid}: {exc}")
                continue

            created_at = str(event.get("created_at") or "").strip()
            if not created_at:
                _err(lineno, "missing_created_at", f"{gid}: 'created_at' must be non-empty")
                continue

            rec_raw = event.get("recurrence_count", 1)
            if isinstance(rec_raw, bool) or not isinstance(rec_raw, int) or rec_raw < 1:
                _err(lineno, "invalid_recurrence_count", f"{gid}: recurrence_count must be integer >= 1")
                continue

            raw_status = str(event.get("status") or "active").strip().lower()
            if raw_status != "active":
                _err(lineno, "invalid_initial_status", f"{gid}: {etype} must start in 'active', got '{raw_status}'")
                continue

            last_recalled = str(event.get("last_recalled_at") or created_at).strip()
            concept_tags = _normalize_tags(event.get("concept_tags") or [])

            materialized: dict[str, Any] = {
                "gist_id": gid,
                "schema_version": schema_ver,
                "kind": kind,
                "summary": summary,
                "concept_tags": concept_tags,
                "open_question": open_q,
                "epistemic_status": epistemic,
                "revises": revises,
                "revised_by": None,
                "recurrence_count": rec_raw,
                "last_recalled_at": last_recalled,
                "created_at": created_at,
                "status": "active",
                "source_mode": source_mode,
                "reference_url": ref_url,
                "note": _validate_note(event.get("note")),
            }
            for k, v in event.items():
                if k not in _CORE_EVENT_KEYS and k not in materialized:
                    materialized[k] = v

            if etype == "gist_revised" and revises is not None:
                gists[revises]["status"] = "revised"
                gists[revises]["revised_by"] = gid
                histories[revises].append(dict(event))

            gists[gid] = materialized
            histories[gid] = [dict(event)]
            continue

        # Target-mutating events: gist_reinforced, gist_archived
        if gid not in gists:
            _err(lineno, "unknown_gist_id", f"{etype} references nonexistent gist_id '{gid}'")
            continue

        gist = gists[gid]
        cur_status = gist["status"]
        note = _validate_note(event.get("note"))

        if etype == "gist_reinforced":
            if cur_status != "active":
                _err(lineno, "illegal_transition", f"{gid}: cannot reinforce gist in status '{cur_status}'")
                continue
            gist["recurrence_count"] = int(gist["recurrence_count"]) + 1
            recalled_ts = str(event.get("last_recalled_at") or event.get("created_at") or "").strip()
            if recalled_ts:
                gist["last_recalled_at"] = recalled_ts
            if event.get("epistemic_status"):
                try:
                    gist["epistemic_status"] = _validate_enum(
                        event.get("epistemic_status"),
                        VALID_EPISTEMIC_STATUSES,
                        "epistemic_status",
                    )
                except GistJournalError as exc:
                    _err(lineno, "schema_violation", f"{gid}: {exc}")
                    continue
            if note:
                gist["note"] = note

        elif etype == "gist_archived":
            if cur_status == "archived":
                _err(lineno, "illegal_transition", f"{gid}: gist is already archived")
                continue
            gist["status"] = "archived"
            if note:
                gist["note"] = note

        for k, v in event.items():
            if k not in _CORE_EVENT_KEYS:
                gist[k] = v

        histories[gid].append(dict(event))

    cycle = _detect_any_cycle(revise_edges)
    if cycle is not None:
        errors.append(
            {
                "line": 0,
                "code": "revision_cycle",
                "message": f"Revision cycle detected: {' -> '.join(cycle)}",
            }
        )

    return gists, histories, errors, seen_event_ids


# --------------------------------------------------------------------------- public read & validation APIs


def load_gists(
    home_dir: str | Path | None = None,
    *,
    include_history: bool = False,
    kind: str | None = None,
    status: str | None = None,
    epistemic_status: str | None = None,
    store_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Deterministically materialize Generalized Gists from `$CRSI_HOME/.crsi/gists.jsonl`."""
    jpath = gists_path(home_dir, store_path=store_path)
    if not jpath.exists():
        return []
    records = _read_jsonl_strict(jpath)
    if not records:
        return []

    gists, histories, errors, _ = _replay_gist_events(records)
    if errors:
        first = errors[0]
        raise GistJournalError(f"{jpath.name} line {first['line']}: {first['message']}")

    wanted_kind = _validate_enum(kind, VALID_GIST_KINDS, "kind") if kind else None
    wanted_ep = _validate_enum(epistemic_status, VALID_EPISTEMIC_STATUSES, "epistemic_status") if epistemic_status else None
    wanted_status = str(status).strip().lower() if status else None
    if wanted_status and wanted_status != "all" and wanted_status not in VALID_GIST_STATUSES:
        raise GistJournalError(
            f"Invalid status filter '{status}'. Must be one of: {', '.join(VALID_GIST_STATUSES)}, all"
        )

    out: list[dict[str, Any]] = []
    for gid, gist in gists.items():
        if wanted_kind and gist["kind"] != wanted_kind:
            continue
        if wanted_ep and gist["epistemic_status"] != wanted_ep:
            continue
        if wanted_status and wanted_status != "all" and gist["status"] != wanted_status:
            continue
        item = dict(gist)
        item["concept_tags"] = list(gist["concept_tags"])
        if include_history:
            item["history"] = [dict(ev) for ev in histories.get(gid, [])]
        out.append(item)
    return out


def get_gist(
    gist_id: str,
    *,
    include_history: bool = False,
    home_dir: str | Path | None = None,
    store_path: str | Path | None = None,
) -> dict[str, Any]:
    """Retrieve a single materialized gist by `gist_id`."""
    wanted = str(gist_id or "").strip()
    for gist in load_gists(home_dir, include_history=include_history, store_path=store_path):
        if gist["gist_id"] == wanted:
            return gist
    raise KeyError(f"Gist '{wanted}' not found in {gists_path(home_dir, store_path=store_path)}")


def validate_gist_journal(
    home_dir: str | Path | None = None,
    *,
    store_path: str | Path | None = None,
) -> dict[str, Any]:
    """Fail-closed validator for `$CRSI_HOME/.crsi/gists.jsonl`."""
    jpath = gists_path(home_dir, store_path=store_path)
    if not jpath.exists():
        return {
            "valid": True,
            "journal_path": str(jpath),
            "exists": False,
            "event_count": 0,
            "gist_count": 0,
            "status_counts": {},
            "errors": [],
        }

    try:
        records = _read_jsonl_strict(jpath)
    except GistJournalError as exc:
        line_match = re.search(r"\bline\s+(\d+):", str(exc))
        lineno = int(line_match.group(1)) if line_match else 0
        return {
            "valid": False,
            "journal_path": str(jpath),
            "exists": True,
            "event_count": 0,
            "gist_count": 0,
            "status_counts": {},
            "errors": [{"line": lineno, "code": "corrupt_jsonl", "message": str(exc)}],
        }

    if not records:
        return {
            "valid": True,
            "journal_path": str(jpath),
            "exists": True,
            "event_count": 0,
            "gist_count": 0,
            "status_counts": {},
            "errors": [],
        }

    gists, _, errors, _ = _replay_gist_events(records)
    status_counts: dict[str, int] = {}
    for gist in gists.values():
        st = str(gist.get("status") or "")
        status_counts[st] = status_counts.get(st, 0) + 1

    return {
        "valid": len(errors) == 0,
        "journal_path": str(jpath),
        "exists": True,
        "event_count": len(records),
        "gist_count": len(gists),
        "status_counts": status_counts,
        "errors": errors,
    }


# --------------------------------------------------------------------------- public mutation APIs


def _load_locked_state(
    jpath: Path,
) -> tuple[dict[str, dict[str, Any]], set[str]]:
    records = _read_jsonl_strict(jpath)
    gists, _, errors, seen_event_ids = _replay_gist_events(records)
    if errors:
        first = errors[0]
        raise GistJournalError(f"Cannot mutate corrupt gist journal ({jpath.name} line {first['line']}): {first['message']}")
    return gists, seen_event_ids


def _find_similar_active_gists(
    summary: str,
    concept_tags: list[str],
    gists: dict[str, dict[str, Any]],
    *,
    threshold: float = _NEAR_DUPLICATE_THRESHOLD,
) -> list[dict[str, Any]]:
    cand_tokens = set(_tokenize_terms(summary)) | set(_concept_terms(concept_tags))
    if not cand_tokens:
        return []
    matches: list[dict[str, Any]] = []
    for item in gists.values():
        if item["status"] != "active":
            continue
        other_tokens = set(_tokenize_terms(item["summary"])) | set(_concept_terms(item["concept_tags"]))
        if not other_tokens:
            continue
        union = cand_tokens | other_tokens
        sim = len(cand_tokens & other_tokens) / len(union) if union else 0.0
        if sim >= threshold:
            matches.append(
                {
                    "gist_id": item["gist_id"],
                    "similarity": round(sim, 3),
                    "summary": item["summary"],
                }
            )
    matches.sort(key=lambda m: m["similarity"], reverse=True)
    return matches[:3]


def add_gist(
    *,
    kind: str,
    summary: str,
    concept_tags: list[str] | str | None = None,
    open_question: str | None = None,
    epistemic_status: str = "grounded_note",
    source_mode: str = "manual",
    reference_url: str | None = None,
    note: str = "",
    gist_id: str | None = None,
    id_mode: str | None = None,
    device_alias: str | None = None,
    home_dir: str | Path | None = None,
    store_path: str | Path | None = None,
    lock_timeout: float = _DEFAULT_LOCK_TIMEOUT,
) -> dict[str, Any]:
    """Create a compressed Generalized Gist (`summary <= 400` chars) with privacy & near-duplicate checks."""
    clean_kind = _validate_enum(kind, VALID_GIST_KINDS, "kind")
    clean_summary = _validate_summary(summary)
    clean_concepts = _normalize_tags(concept_tags or [])
    clean_question = _validate_open_question(open_question)
    clean_ep = _validate_enum(epistemic_status, VALID_EPISTEMIC_STATUSES, "epistemic_status")
    clean_source = _validate_enum(source_mode, VALID_GIST_SOURCE_MODES, "source_mode")
    clean_url = _validate_reference_url(reference_url)
    clean_note = _validate_note(note)

    jpath = gists_path(home_dir, store_path=store_path)
    lpath = gists_lock_path(home_dir, store_path=store_path)

    exact_fp = (clean_kind, clean_summary.lower(), tuple(sorted(clean_concepts)))

    with file_lock(lpath, timeout=lock_timeout):
        gists, seen_event_ids = _load_locked_state(jpath)

        # Idempotent exact-duplicate check across active gists
        for existing in gists.values():
            if existing["status"] != "active":
                continue
            ex_fp = (existing["kind"], existing["summary"].lower(), tuple(sorted(existing["concept_tags"])))
            if ex_fp == exact_fp:
                return {
                    **existing,
                    "created": False,
                    "duplicate": True,
                    "similar_existing": [],
                    "suggestion": (
                        f"Exact duplicate active gist '{existing['gist_id']}' exists; "
                        "consider `crsi-sim gist reinforce` (reinforce_gist) or `crsi-sim gist revise` (revise_gist)."
                    ),
                }

        similar = _find_similar_active_gists(clean_summary, clean_concepts, gists)

        if gist_id is not None and str(gist_id).strip():
            chosen_gid = str(gist_id).strip()
            if chosen_gid in gists:
                raise GistJournalError(f"Gist ID '{chosen_gid}' already exists in {jpath.name}.")
        else:
            chosen_gid = _generate_prefixed_id(
                "GIST",
                set(gists.keys()),
                id_mode=id_mode,
                device_alias=device_alias,
                home_dir=home_dir,
            )

        event_id = _generate_prefixed_id(
            "EVT",
            seen_event_ids,
            id_mode=id_mode,
            device_alias=device_alias,
            home_dir=home_dir,
        )
        now = _now_iso()
        event = {
            "event_type": "gist_added",
            "event_id": event_id,
            "gist_id": chosen_gid,
            "schema_version": GIST_SCHEMA_VERSION,
            "kind": clean_kind,
            "summary": clean_summary,
            "concept_tags": clean_concepts,
            "open_question": clean_question,
            "epistemic_status": clean_ep,
            "revises": None,
            "recurrence_count": 1,
            "last_recalled_at": now,
            "created_at": now,
            "status": "active",
            "source_mode": clean_source,
            "reference_url": clean_url,
            "note": clean_note,
        }
        _append_gist_event_locked(jpath, event)

    materialized = get_gist(chosen_gid, home_dir=home_dir, store_path=store_path)
    suggestion = ""
    if similar:
        ids = ", ".join(item["gist_id"] for item in similar)
        suggestion = (
            f"Similar active gist(s) detected ({ids}); "
            "consider `crsi-sim gist revise` (revise_gist) or `crsi-sim gist reinforce` (reinforce_gist) to avoid fragmentation."
        )
    return {
        **materialized,
        "created": True,
        "duplicate": False,
        "similar_existing": similar,
        "suggestion": suggestion,
    }


def revise_gist(
    gist_id: str,
    *,
    summary: str | None = None,
    concept_tags: list[str] | str | None = None,
    kind: str | None = None,
    open_question: Any = _UNSET,
    epistemic_status: str | None = None,
    source_mode: str | None = None,
    reference_url: Any = _UNSET,
    note: str = "",
    id_mode: str | None = None,
    device_alias: str | None = None,
    home_dir: str | Path | None = None,
    store_path: str | Path | None = None,
    lock_timeout: float = _DEFAULT_LOCK_TIMEOUT,
) -> dict[str, Any]:
    """Reconsolidate an active gist into a refined successor (`revises: gist_id`) while preserving history."""
    prior_id = str(gist_id or "").strip()
    clean_note = _validate_note(note)

    jpath = gists_path(home_dir, store_path=store_path)
    lpath = gists_lock_path(home_dir, store_path=store_path)

    with file_lock(lpath, timeout=lock_timeout):
        gists, seen_event_ids = _load_locked_state(jpath)
        if prior_id not in gists:
            raise KeyError(f"Gist '{prior_id}' not found in {jpath}")
        prior = gists[prior_id]
        if prior["status"] != "active":
            hint = f" (superseded by '{prior['revised_by']}')" if prior.get("revised_by") else ""
            raise GistJournalError(
                f"Cannot revise gist '{prior_id}' in status '{prior['status']}'{hint}; revise the active trace instead."
            )

        clean_kind = _validate_enum(kind if kind is not None else prior["kind"], VALID_GIST_KINDS, "kind")
        clean_summary = _validate_summary(summary if summary is not None else prior["summary"])
        clean_concepts = _normalize_tags(concept_tags if concept_tags is not None else prior["concept_tags"])
        clean_question = (
            prior["open_question"] if open_question is _UNSET else _validate_open_question(open_question)
        )
        clean_ep = _validate_enum(
            epistemic_status if epistemic_status is not None else prior["epistemic_status"],
            VALID_EPISTEMIC_STATUSES,
            "epistemic_status",
        )
        clean_source = _validate_enum(
            source_mode if source_mode is not None else prior["source_mode"],
            VALID_GIST_SOURCE_MODES,
            "source_mode",
        )
        clean_url = prior["reference_url"] if reference_url is _UNSET else _validate_reference_url(reference_url)

        new_gid = _generate_prefixed_id(
            "GIST",
            set(gists.keys()),
            id_mode=id_mode,
            device_alias=device_alias,
            home_dir=home_dir,
        )
        event_id = _generate_prefixed_id(
            "EVT",
            seen_event_ids,
            id_mode=id_mode,
            device_alias=device_alias,
            home_dir=home_dir,
        )
        now = _now_iso()
        event = {
            "event_type": "gist_revised",
            "event_id": event_id,
            "gist_id": new_gid,
            "revises": prior_id,
            "schema_version": GIST_SCHEMA_VERSION,
            "kind": clean_kind,
            "summary": clean_summary,
            "concept_tags": clean_concepts,
            "open_question": clean_question,
            "epistemic_status": clean_ep,
            "recurrence_count": max(1, int(prior["recurrence_count"])),
            "last_recalled_at": now,
            "created_at": now,
            "status": "active",
            "source_mode": clean_source,
            "reference_url": clean_url,
            "note": clean_note,
        }
        _append_gist_event_locked(jpath, event)

    return get_gist(new_gid, home_dir=home_dir, store_path=store_path)


def reinforce_gist(
    gist_id: str,
    *,
    note: str = "",
    upgrade_epistemic: bool = False,
    id_mode: str | None = None,
    device_alias: str | None = None,
    home_dir: str | Path | None = None,
    store_path: str | Path | None = None,
    lock_timeout: float = _DEFAULT_LOCK_TIMEOUT,
) -> dict[str, Any]:
    """Strengthen an active gist by incrementing `recurrence_count` and updating `last_recalled_at`."""
    target_id = str(gist_id or "").strip()
    clean_note = _validate_note(note)

    jpath = gists_path(home_dir, store_path=store_path)
    lpath = gists_lock_path(home_dir, store_path=store_path)

    with file_lock(lpath, timeout=lock_timeout):
        gists, seen_event_ids = _load_locked_state(jpath)
        if target_id not in gists:
            raise KeyError(f"Gist '{target_id}' not found in {jpath}")
        if gists[target_id]["status"] != "active":
            raise GistJournalError(
                f"Cannot reinforce gist '{target_id}' in status '{gists[target_id]['status']}'."
            )

        event_id = _generate_prefixed_id(
            "EVT",
            seen_event_ids,
            id_mode=id_mode,
            device_alias=device_alias,
            home_dir=home_dir,
        )
        now = _now_iso()
        event: dict[str, Any] = {
            "event_type": "gist_reinforced",
            "event_id": event_id,
            "gist_id": target_id,
            "schema_version": GIST_SCHEMA_VERSION,
            "created_at": now,
            "last_recalled_at": now,
            "note": clean_note,
        }
        if upgrade_epistemic:
            event["epistemic_status"] = "reinforced"
        _append_gist_event_locked(jpath, event)

    return get_gist(target_id, home_dir=home_dir, store_path=store_path)


def archive_gist(
    gist_id: str,
    *,
    note: str = "",
    id_mode: str | None = None,
    device_alias: str | None = None,
    home_dir: str | Path | None = None,
    store_path: str | Path | None = None,
    lock_timeout: float = _DEFAULT_LOCK_TIMEOUT,
) -> dict[str, Any]:
    """Retire a gist into `archived` status without erasing prior history."""
    target_id = str(gist_id or "").strip()
    clean_note = _validate_note(note)

    jpath = gists_path(home_dir, store_path=store_path)
    lpath = gists_lock_path(home_dir, store_path=store_path)

    with file_lock(lpath, timeout=lock_timeout):
        gists, seen_event_ids = _load_locked_state(jpath)
        if target_id not in gists:
            raise KeyError(f"Gist '{target_id}' not found in {jpath}")
        if gists[target_id]["status"] == "archived":
            raise GistJournalError(f"Gist '{target_id}' is already archived.")

        event_id = _generate_prefixed_id(
            "EVT",
            seen_event_ids,
            id_mode=id_mode,
            device_alias=device_alias,
            home_dir=home_dir,
        )
        now = _now_iso()
        event = {
            "event_type": "gist_archived",
            "event_id": event_id,
            "gist_id": target_id,
            "schema_version": GIST_SCHEMA_VERSION,
            "created_at": now,
            "note": clean_note,
        }
        _append_gist_event_locked(jpath, event)

    return get_gist(target_id, home_dir=home_dir, store_path=store_path)


# --------------------------------------------------------------------------- zero-dep cross-domain recall


def _score_gist_candidates(
    candidates: list[dict[str, Any]],
    query: str,
    *,
    limit: int = 5,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Rank pre-loaded Generalized Gists in memory with BM25 + observable strength (zero disk I/O)."""
    if not candidates or limit <= 0:
        return []

    ref_now = now if now is not None else datetime.now(timezone.utc)
    stripped_query = str(query or "").strip()
    if not stripped_query:
        # Empty query: rank by observable gist strength, then recurrence_count and recency
        ranked = sorted(
            candidates,
            key=lambda g: (
                compute_gist_strength(g, now=ref_now),
                int(g.get("recurrence_count") or 1),
                str(g.get("last_recalled_at") or ""),
            ),
            reverse=True,
        )
        return [
            {
                **g,
                "strength": compute_gist_strength(g, now=ref_now),
                "relevance": compute_gist_strength(g, now=ref_now),
            }
            for g in ranked[:limit]
        ]

    q_terms = _tokenize_terms(stripped_query)
    if not q_terms:
        # Non-empty query with zero searchable terms (punctuation/stopwords only) -> 0 hits
        return []

    # Build field-weighted token bags for Okapi BM25
    doc_fields: list[tuple[list[str], list[str], list[str]]] = []
    df: dict[str, int] = {}
    doc_lengths: list[int] = []

    for g in candidates:
        c_terms = _concept_terms(g.get("concept_tags") or [])
        s_terms = _tokenize_terms(g.get("summary") or "")
        o_terms = _tokenize_terms(g.get("open_question") or "")
        doc_fields.append((c_terms, s_terms, o_terms))
        combined = set(c_terms) | set(s_terms) | set(o_terms)
        for tok in combined:
            df[tok] = df.get(tok, 0) + 1
        doc_lengths.append(max(1, len(c_terms) + len(s_terms) + len(o_terms)))

    n_docs = len(candidates)
    avgdl = sum(doc_lengths) / n_docs if n_docs else 1.0
    k1 = 1.2
    b = 0.75
    unique_q = list(dict.fromkeys(q_terms))

    scored: list[tuple[float, float, int, str, dict[str, Any]]] = []
    for idx, g in enumerate(candidates):
        c_terms, s_terms, o_terms = doc_fields[idx]
        c_counts: dict[str, int] = {}
        for t in c_terms:
            c_counts[t] = c_counts.get(t, 0) + 1
        s_counts: dict[str, int] = {}
        for t in s_terms:
            s_counts[t] = s_counts.get(t, 0) + 1
        o_counts: dict[str, int] = {}
        for t in o_terms:
            o_counts[t] = o_counts.get(t, 0) + 1

        dl = doc_lengths[idx]
        bm25 = 0.0
        for qt in unique_q:
            tf = 2.5 * c_counts.get(qt, 0) + 1.8 * s_counts.get(qt, 0) + 1.2 * o_counts.get(qt, 0)
            if tf <= 0.0:
                continue
            doc_freq = df.get(qt, 0)
            idf = math.log(1.0 + (n_docs - doc_freq + 0.5) / (doc_freq + 0.5))
            bm25 += idf * (tf * (k1 + 1.0)) / (tf + k1 * (1.0 - b + b * (dl / avgdl)))

        if bm25 <= 0.0:
            continue

        strength = compute_gist_strength(g, now=ref_now)
        final_score = bm25 * _strength_rank_multiplier(strength)
        rec_count = max(1, int(g.get("recurrence_count") or 1))
        scored.append((final_score, strength, rec_count, str(g.get("last_recalled_at") or ""), g))

    scored.sort(key=lambda row: (row[0], row[1], row[2], row[3]), reverse=True)
    return [
        {
            **row[4],
            "strength": row[1],
            "relevance": round(row[0], 4),
        }
        for row in scored[:limit]
    ]


def recall_gists(
    query: str,
    *,
    kind: str | None = None,
    epistemic_status: str | None = None,
    limit: int = 5,
    include_revised: bool = False,
    home_dir: str | Path | None = None,
    store_path: str | Path | None = None,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Fast zero-dep concept-tag + BM25 + observable strength recall over Generalized Gists."""
    items = load_gists(
        home_dir,
        kind=kind,
        epistemic_status=epistemic_status,
        store_path=store_path,
    )
    allowed_statuses = ("active", "revised") if include_revised else ("active",)
    candidates = [g for g in items if g["status"] in allowed_statuses]
    return _score_gist_candidates(candidates, query, limit=limit, now=now)
