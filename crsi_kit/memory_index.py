"""Zero-dependency SQLite FTS5/BM25 unified local search index (Schema v3).

Canonical sources of truth remain plain-text JSON / append-only JSONL files:
1. `sim_ledger.json` (local episodic SIM journal)
2. `crsi_rules.jsonl` (local Layer A Conditional Rules)
3. `$CRSI_HOME/.crsi/lessons.jsonl` (cross-project episodic lessons)
4. `$CRSI_HOME/.crsi/global_rules.jsonl` (sanitized cross-project Layer A rules)
5. `$CRSI_HOME/.crsi/gists.jsonl` (user-wide Layer B Exploratory Generalized Gists)

`.crsi_index.sqlite` is a fast, 100% disposable, gitignored local cache that auto-rebuilds
atomically whenever any canonical source changes by even 1 byte, or if the cache is
missing, corrupt, or from an older schema version (`v2 -> v3`).
Falls back seamlessly to pure-Python Okapi BM25 if SQLite FTS5 is unavailable.
Strict epistemic separation is enforced: Episodes, Conditional Rules, and Exploratory Gists
live in separate tables and are returned under strictly separate keys.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time
from typing import Any

from crsi_kit.gist_store import (
    VALID_GIST_STATUSES,
    _STOPWORDS as _GIST_STOPWORDS,
    _strength_rank_multiplier,
    _tokenize_terms,
    compute_gist_strength,
    gists_path,
    load_gists,
)
from crsi_kit.rule_store import (
    VALID_RULE_STATUSES,
    compute_rule_salience,
    global_rules_path,
    load_global_rules,
    load_rules,
    match_rule_exceptions,
    rules_path_for,
)
from crsi_kit.sim_store import (
    _load_global_lessons,
    _normalize_str_list,
    _normalize_tags,
    file_lock,
    global_lessons_path,
    is_rejection_resolved,
    load_ledger,
    sanitize_text,
)

INDEX_FILENAME = ".crsi_index.sqlite"
INDEX_LOCK_FILENAME = ".crsi_index.lock"
INDEX_SIDE_FILES = (
    INDEX_FILENAME,
    INDEX_LOCK_FILENAME,
    f"{INDEX_FILENAME}-wal",
    f"{INDEX_FILENAME}-shm",
    f"{INDEX_FILENAME}-journal",
)
INDEX_SCHEMA_VERSION = "3"
_TOKEN_PIPELINE_VERSION = "4.4"
_PREFIXED_ID_RE = re.compile(r"\b(?:rule|gist|sim)-[a-z0-9]+(?:-[a-z0-9]+)*\b")

# Episodes field weights: problem_id, failure_signatures, stack_tags, target, rationale, observed_outcome, notes
FIELD_WEIGHTS = (4.0, 3.5, 2.5, 2.0, 1.8, 1.5, 1.0)
# Rules field weights: concept_tags, when_text, action_do, action_avoid, because, exceptions, stack_tags, path_patterns, stemmed_body
RULE_FIELD_WEIGHTS = (4.0, 3.0, 2.5, 2.5, 1.8, 2.0, 2.2, 1.5, 2.2)
# Gists field weights: concept_tags, summary, open_question, kind, stemmed_body
GIST_FIELD_WEIGHTS = (3.5, 2.2, 1.6, 1.0, 2.2)

_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")
_SUBTOKEN_RE = re.compile(r"[a-z0-9]+")
_FTS5_SUPPORTED_CACHE: bool | None = None


def index_path_for(project_dir: str | Path) -> Path:
    """Return the path to the disposable local SQLite FTS5 cache for project_dir."""
    return Path(project_dir).resolve() / INDEX_FILENAME


def sqlite_supports_fts5() -> bool:
    """Return True if the active Python sqlite3 module supports FTS5."""
    global _FTS5_SUPPORTED_CACHE
    if _FTS5_SUPPORTED_CACHE is not None:
        return _FTS5_SUPPORTED_CACHE
    con: sqlite3.Connection | None = None
    try:
        con = sqlite3.connect(":memory:")
        con.execute("CREATE VIRTUAL TABLE _fts5_probe USING fts5(body)")
        _FTS5_SUPPORTED_CACHE = True
    except sqlite3.OperationalError:
        _FTS5_SUPPORTED_CACHE = False
    finally:
        if con is not None:
            con.close()
    return _FTS5_SUPPORTED_CACHE


def extract_query_tokens(query: str, max_tokens: int = 16) -> list[str]:
    """Extract normalized alphanumeric search tokens safely from arbitrary user queries."""
    raw_tokens = _TOKEN_RE.findall(str(query or "").lower())
    seen: list[str] = []
    for raw in raw_tokens:
        tok = raw[:64]
        if tok and tok not in seen:
            seen.append(tok)
    filtered = [tok for tok in seen if len(tok) >= 2]
    chosen = filtered if filtered else seen
    return chosen[:max_tokens]


def build_fts_query(query: str) -> str:
    """Convert arbitrary user text into a safe SQLite FTS5 MATCH expression."""
    tokens = extract_query_tokens(query)
    if not tokens:
        return ""
    parts = [f'"{tok}"*' if len(tok) >= 3 else f'"{tok}"' for tok in tokens]
    return " OR ".join(parts)


def extract_semantic_query_tokens(query: str, max_tokens: int = 24) -> list[str]:
    """Extract stopword-filtered stemmed tokens without double-counting prefix-redundant inflections."""
    raw_str = str(query or "")
    exact_raw = _TOKEN_RE.findall(raw_str.lower())

    seen: list[str] = []
    # 0. Preserve canonical prefixed IDs (e.g. `RULE-0002` -> `rule_0002`) for exact ID lookup
    for id_tok in _PREFIXED_ID_RE.findall(raw_str.lower()):
        norm_id = id_tok.replace("-", "_")[:64]
        if norm_id and norm_id not in seen:
            seen.append(norm_id)

    # 1. Preserve exact underscore identifiers verbatim (e.g. `alpha_lr_token`, `path_containment`)
    for tok in exact_raw:
        clipped = tok[:64]
        if clipped and "_" in clipped and clipped not in seen:
            seen.append(clipped)

    # 2. Emit stemmed content tokens; only retain raw token too if stem is not a prefix of raw
    #    (avoids double-counting `"projects"* OR "project"*` in FTS5 while keeping `"unverified"` + `"unverify"`).
    for tok in exact_raw:
        if len(tok) < 2 or tok in _GIST_STOPWORDS or "_" in tok:
            continue
        stems = _tokenize_terms(tok)
        stem = stems[0][:64] if stems else tok[:64]
        if stem and stem not in seen:
            seen.append(stem)
        raw_clipped = tok[:64]
        if raw_clipped != stem and not (len(stem) >= 3 and raw_clipped.startswith(stem)):
            if raw_clipped not in seen:
                seen.append(raw_clipped)

    if not seen:
        return extract_query_tokens(raw_str, max_tokens=max_tokens)
    return seen[:max_tokens]


def build_semantic_fts_query(query: str) -> str:
    """Convert natural-language queries into stopword-filtered, stemmed FTS5 MATCH expressions."""
    tokens = extract_semantic_query_tokens(query)
    if not tokens:
        return ""
    parts = [f'"{tok}"*' if len(tok) >= 3 else f'"{tok}"' for tok in tokens]
    return " OR ".join(parts)


def _build_stemmed_body(*parts: str) -> str:
    """Emit morphological stems not already verbatim in primary text (avoids double-counting)."""
    raw_seen: set[str] = set()
    novel_stems: list[str] = []
    for part in parts:
        if not part:
            continue
        raw_seen.update(_TOKEN_RE.findall(part.lower()))
    for part in parts:
        if not part:
            continue
        for stem in _tokenize_terms(part):
            if stem not in raw_seen:
                novel_stems.append(stem)
    return " ".join(novel_stems)


def _expand_tag_text(tags: list[str]) -> str:
    """Expand snake_case / kebab-case tags into exact tag + sub-tokens for FTS5 and BM25 parity."""
    out: list[str] = []
    for tag in _normalize_tags(tags):
        out.append(tag)
        if "_" in tag or "-" in tag:
            for sub in _SUBTOKEN_RE.findall(tag.lower()):
                if len(sub) >= 2 and sub != tag:
                    out.append(sub)
    return " ".join(out)


def _clean_origin_label(name: str) -> str:
    cleaned = sanitize_text(str(name or ""))
    cleaned = re.sub(r"[\r\n]+", " ", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
    if len(cleaned) > 80:
        cleaned = cleaned[:80].rstrip()
    return cleaned or "project"


def _content_signature(path: Path) -> tuple[bool, int, str]:
    """Return a streaming SHA-256 content signature so same-size/same-mtime edits always reindex."""
    try:
        h = hashlib.sha256()
        size = 0
        with path.open("rb") as fh:
            while True:
                chunk = fh.read(65536)
                if not chunk:
                    break
                size += len(chunk)
                h.update(chunk)
        return (True, size, h.hexdigest())
    except OSError:
        return (False, 0, "")


def _source_fingerprint(
    ledger_path: Path,
    include_global: bool,
    home_dir: str | Path | None,
    *,
    rules_path: Path | None = None,
    include_rules: bool = True,
    include_gists: bool | None = None,
) -> str:
    """Hash all active canonical sources (up to 5 files) so any 1-byte edit triggers rebuild."""
    effective_gists = bool(include_global) if include_gists is None else bool(include_gists)
    effective_rules_path = rules_path if rules_path is not None else rules_path_for(ledger_path.parent)
    sig: dict[str, Any] = {
        "schema": INDEX_SCHEMA_VERSION,
        "token_pipeline": _TOKEN_PIPELINE_VERSION,
        "ledger": list(_content_signature(ledger_path)),
        "include_rules": bool(include_rules),
        "include_global": bool(include_global),
        "include_gists": effective_gists,
    }
    if include_rules:
        sig["rules"] = list(_content_signature(effective_rules_path))
    if include_global:
        sig["global_lessons"] = list(_content_signature(global_lessons_path(home_dir)))
        if include_rules:
            sig["global_rules"] = list(_content_signature(global_rules_path(home_dir)))
    if effective_gists:
        sig["gists"] = list(_content_signature(gists_path(home_dir)))
    return json.dumps(sig, sort_keys=True)


# --------------------------------------------------------------------------- canonical record collectors


def _collect_memory_records(
    ledger_path: Path,
    include_global: bool = False,
    home_dir: str | Path | None = None,
    warnings: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Load canonical local SIM entries and optional cross-project global lessons."""
    records: list[dict[str, Any]] = []

    if ledger_path.exists():
        try:
            data = load_ledger(ledger_path)
            entries: list[dict[str, Any]] = data.get("entries") or []
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            entries = []
            if warnings is not None:
                warnings.append(f"{ledger_path.name}: {exc}")

        for idx, entry in enumerate(entries):
            pid = str(entry.get("problem_id", "")).strip()
            verdict = str(entry.get("verdict", "")).strip()
            unresolved = False
            if verdict == "Rejected" and pid:
                unresolved = not is_rejection_resolved(entry, idx, entries)
            records.append(
                {
                    "source": "local",
                    "id": str(entry.get("id", f"SIM-{idx + 1:04d}")),
                    "seq": idx,
                    "timestamp": str(entry.get("timestamp", "")),
                    "problem_id": pid,
                    "verdict": verdict,
                    "unresolved": unresolved,
                    "stack_tags": _normalize_tags(entry.get("stack_tags") or []),
                    "target": sanitize_text(str(entry.get("target", ""))),
                    "rationale": sanitize_text(str(entry.get("rationale", ""))),
                    "observed_outcome": sanitize_text(str(entry.get("observed_outcome", ""))),
                    "failure_signatures": _normalize_str_list(entry.get("failure_signatures")),
                    "blocking_failures": _normalize_str_list(entry.get("blocking_failures")),
                    "baseline_score": entry.get("baseline_score"),
                    "candidate_score": entry.get("candidate_score"),
                    "score_delta": entry.get("score_delta"),
                    "eval_duration_ms": entry.get("eval_duration_ms"),
                    "notes": sanitize_text(str(entry.get("notes", ""))),
                }
            )

    if include_global:
        try:
            lessons = _load_global_lessons(home_dir)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            lessons = []
            if warnings is not None:
                warnings.append(f"lessons.jsonl: {exc}")
        for idx, item in enumerate(lessons):
            records.append(
                {
                    "source": "global",
                    "id": f"GLOBAL-{idx + 1:04d}",
                    "seq": idx,
                    "timestamp": str(item.get("timestamp", "")),
                    "problem_id": str(item.get("problem_id", "")).strip(),
                    "verdict": str(item.get("verdict", "")).strip(),
                    "unresolved": False,
                    "stack_tags": _normalize_tags(item.get("stack_tags") or []),
                    "target": sanitize_text(str(item.get("target_type", ""))),
                    "rationale": sanitize_text(str(item.get("rationale", ""))),
                    "observed_outcome": sanitize_text(str(item.get("observed_outcome", ""))),
                    "failure_signatures": _normalize_str_list(item.get("failure_signatures")),
                    "blocking_failures": [],
                    "baseline_score": None,
                    "candidate_score": None,
                    "score_delta": item.get("score_delta"),
                    "eval_duration_ms": None,
                    "notes": "",
                }
            )

    return records


def _normalize_rule_record(
    item: dict[str, Any],
    *,
    source: str,
    seq: int,
) -> dict[str, Any]:
    scope_raw = item.get("scope") if isinstance(item.get("scope"), dict) else {}
    stack_tags = _normalize_tags(scope_raw.get("stack_tags") or [])
    concept_tags = _normalize_tags(scope_raw.get("concept_tags") or [])
    path_patterns = _normalize_str_list(scope_raw.get("path_patterns") or [], max_items=30, max_len=240)
    exceptions = _normalize_str_list(item.get("exceptions") or [], max_items=30, max_len=240)
    source_refs = _normalize_str_list(item.get("source_refs") or [], max_items=50, max_len=120)
    ev_raw = item.get("evidence") if isinstance(item.get("evidence"), dict) else {}
    evidence = {
        "supporting_refs": _normalize_str_list(ev_raw.get("supporting_refs") or source_refs, max_items=50, max_len=120),
        "contradicting_refs": _normalize_str_list(ev_raw.get("contradicting_refs") or [], max_items=50, max_len=120),
        "distinct_tasks": int(ev_raw.get("distinct_tasks") or 0),
        "blocking_severity": int(ev_raw.get("blocking_severity") or 0),
        "max_negative_delta": float(ev_raw.get("max_negative_delta") or 0.0),
    }
    status = str(item.get("status") or ("active" if source == "global" else "candidate")).strip().lower()
    if status not in VALID_RULE_STATUSES:
        status = "archived"

    return {
        "source": source,
        "rule_id": str(item.get("rule_id") or f"RULE-{seq + 1:04d}").strip(),
        "global_key": str(item.get("global_key") or "").strip(),
        "origin_project": str(item.get("origin_project") or "").strip(),
        "seq": seq,
        "status": status,
        "when": sanitize_text(str(item.get("when") or "")),
        "action_do": sanitize_text(str(item.get("action_do") or "")),
        "action_avoid": sanitize_text(str(item.get("action_avoid") or "")),
        "because": sanitize_text(str(item.get("because") or "")),
        "exceptions": exceptions,
        "scope": {
            "stack_tags": stack_tags,
            "concept_tags": concept_tags,
            "path_patterns": path_patterns,
        },
        "source_refs": source_refs,
        "evidence": evidence,
        "supersedes": str(item["supersedes"]).strip() if item.get("supersedes") else None,
        "superseded_by": str(item["superseded_by"]).strip() if item.get("superseded_by") else None,
        "proposed_by": sanitize_text(str(item.get("proposed_by") or "")),
        "created_at": str(item.get("created_at") or item.get("promoted_at") or "").strip(),
        "reviewed_at": str(item["reviewed_at"]).strip() if item.get("reviewed_at") else None,
        "review_note": sanitize_text(str(item.get("review_note") or "")),
    }


def _collect_rule_records(
    project_dir: Path,
    *,
    ledger_name: str = "sim_ledger.json",
    include_global: bool = False,
    home_dir: str | Path | None = None,
    warnings: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Load local Conditional Rules (`crsi_rules.jsonl`) and optional sanitized global rules."""
    records: list[dict[str, Any]] = []
    local_rule_ids: set[str] = set()
    local_origin = _clean_origin_label(project_dir.name)
    seq = 0

    jpath = rules_path_for(project_dir)
    if jpath.exists():
        try:
            local_rules = load_rules(project_dir, status="all", ledger_name=ledger_name)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            local_rules = []
            if warnings is not None:
                warnings.append(f"{jpath.name}: {exc}")

        for item in local_rules:
            rec = _normalize_rule_record(item, source="local", seq=seq)
            local_rule_ids.add(rec["rule_id"])
            records.append(rec)
            seq += 1

    if include_global:
        gpath = global_rules_path(home_dir)
        if gpath.exists():
            try:
                global_items = load_global_rules(home_dir)
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                global_items = []
                if warnings is not None:
                    warnings.append(f"{gpath.name}: {exc}")

            # load_global_rules returns newest-first when unfiltered; reverse so seq reflects file order
            for item in reversed(global_items):
                rid = str(item.get("rule_id") or "").strip()
                origin = str(item.get("origin_project") or "").strip()
                gkey = str(item.get("global_key") or f"{origin}:{rid}").strip()
                if rid and rid in local_rule_ids and gkey == f"{local_origin}:{rid}":
                    continue
                rec = _normalize_rule_record(item, source="global", seq=seq)
                records.append(rec)
                seq += 1

    return records


def _collect_gist_records(
    home_dir: str | Path | None = None,
    warnings: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Load user-wide Generalized Gists (`$CRSI_HOME/.crsi/gists.jsonl`)."""
    jpath = gists_path(home_dir)
    if not jpath.exists():
        return []
    try:
        items = load_gists(home_dir, status="all")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        if warnings is not None:
            warnings.append(f"{jpath.name}: {exc}")
        return []

    records: list[dict[str, Any]] = []
    for idx, item in enumerate(items):
        status = str(item.get("status") or "active").strip().lower()
        if status not in VALID_GIST_STATUSES:
            status = "archived"
        rec_count_raw = item.get("recurrence_count", 1)
        try:
            rec_count = max(1, int(rec_count_raw))
        except (TypeError, ValueError):
            rec_count = 1
        records.append(
            {
                "gist_id": str(item.get("gist_id") or f"GIST-{idx + 1:04d}").strip(),
                "seq": idx,
                "kind": str(item.get("kind") or "mental_model").strip().lower(),
                "summary": sanitize_text(str(item.get("summary") or "")),
                "concept_tags": _normalize_tags(item.get("concept_tags") or []),
                "open_question": sanitize_text(str(item["open_question"])) if item.get("open_question") else None,
                "epistemic_status": str(item.get("epistemic_status") or "grounded_note").strip().lower(),
                "revises": str(item["revises"]).strip() if item.get("revises") else None,
                "revised_by": str(item["revised_by"]).strip() if item.get("revised_by") else None,
                "recurrence_count": rec_count,
                "last_recalled_at": str(item.get("last_recalled_at") or item.get("created_at") or "").strip(),
                "created_at": str(item.get("created_at") or "").strip(),
                "status": status,
                "source_mode": str(item.get("source_mode") or "manual").strip().lower(),
                "reference_url": str(item["reference_url"]).strip() if item.get("reference_url") else None,
                "note": sanitize_text(str(item.get("note") or "")),
            }
        )
    return records


# --------------------------------------------------------------------------- SQLite schema v3 management


def _unlink_index_files(db_path: Path) -> None:
    """Remove disposable SQLite DB and sidecar files without disturbing the active `.crsi_index.lock`."""
    for name in (
        INDEX_FILENAME,
        f"{INDEX_FILENAME}-wal",
        f"{INDEX_FILENAME}-shm",
        f"{INDEX_FILENAME}-journal",
    ):
        target = db_path.parent / name
        for attempt in range(4):
            try:
                target.unlink(missing_ok=True)
                break
            except PermissionError:
                if os.name != "nt" or attempt == 3:
                    break
                time.sleep(min(0.025, 0.005 * (attempt + 1)))


def _create_schema(con: sqlite3.Connection) -> None:
    con.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")

    # 1. Episodic SIM memories + cross-project lessons (backward compatible with v2)
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS memories (
            rowid INTEGER PRIMARY KEY AUTOINCREMENT,
            source TEXT NOT NULL,
            entry_id TEXT NOT NULL,
            seq INTEGER NOT NULL,
            timestamp TEXT NOT NULL,
            problem_id TEXT NOT NULL,
            verdict TEXT NOT NULL,
            unresolved INTEGER NOT NULL,
            stack_tags_json TEXT NOT NULL,
            stack_tags_text TEXT NOT NULL,
            target TEXT NOT NULL,
            rationale TEXT NOT NULL,
            observed_outcome TEXT NOT NULL,
            failure_signatures_json TEXT NOT NULL,
            failure_signatures_text TEXT NOT NULL,
            blocking_failures_json TEXT NOT NULL,
            baseline_score REAL,
            candidate_score REAL,
            score_delta REAL,
            eval_duration_ms INTEGER,
            notes TEXT NOT NULL
        )
        """
    )
    con.execute(
        """
        CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(
            problem_id,
            failure_signatures,
            stack_tags,
            target,
            rationale,
            observed_outcome,
            notes,
            content='memories',
            content_rowid='rowid',
            tokenize='unicode61 tokenchars _'
        )
        """
    )

    # 2. Layer A — Conditional Rules (local + sanitized global)
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS rules (
            rowid INTEGER PRIMARY KEY AUTOINCREMENT,
            source TEXT NOT NULL,
            rule_id TEXT NOT NULL,
            global_key TEXT NOT NULL,
            origin_project TEXT NOT NULL,
            seq INTEGER NOT NULL,
            status TEXT NOT NULL,
            when_text TEXT NOT NULL,
            action_do TEXT NOT NULL,
            action_avoid TEXT NOT NULL,
            because TEXT NOT NULL,
            exceptions_json TEXT NOT NULL,
            exceptions_text TEXT NOT NULL,
            concept_tags_json TEXT NOT NULL,
            concept_tags_text TEXT NOT NULL,
            stack_tags_json TEXT NOT NULL,
            stack_tags_text TEXT NOT NULL,
            path_patterns_json TEXT NOT NULL,
            path_patterns_text TEXT NOT NULL,
            stemmed_body TEXT NOT NULL,
            source_refs_json TEXT NOT NULL,
            evidence_json TEXT NOT NULL,
            supersedes TEXT,
            superseded_by TEXT,
            proposed_by TEXT NOT NULL,
            created_at TEXT NOT NULL,
            reviewed_at TEXT,
            review_note TEXT NOT NULL
        )
        """
    )
    con.execute(
        """
        CREATE VIRTUAL TABLE IF NOT EXISTS rules_fts USING fts5(
            concept_tags_text,
            when_text,
            action_do,
            action_avoid,
            because,
            exceptions_text,
            stack_tags_text,
            path_patterns_text,
            stemmed_body,
            content='rules',
            content_rowid='rowid',
            tokenize='unicode61 tokenchars _'
        )
        """
    )

    # 3. Layer B — Exploratory Generalized Gists (strictly separate from verified rules)
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS gists (
            rowid INTEGER PRIMARY KEY AUTOINCREMENT,
            gist_id TEXT NOT NULL,
            seq INTEGER NOT NULL,
            kind TEXT NOT NULL,
            summary TEXT NOT NULL,
            concept_tags_json TEXT NOT NULL,
            concept_tags_text TEXT NOT NULL,
            open_question TEXT NOT NULL,
            stemmed_body TEXT NOT NULL,
            epistemic_status TEXT NOT NULL,
            revises TEXT,
            revised_by TEXT,
            recurrence_count INTEGER NOT NULL,
            last_recalled_at TEXT NOT NULL,
            created_at TEXT NOT NULL,
            status TEXT NOT NULL,
            source_mode TEXT NOT NULL,
            reference_url TEXT,
            note TEXT NOT NULL
        )
        """
    )
    con.execute(
        """
        CREATE VIRTUAL TABLE IF NOT EXISTS gists_fts USING fts5(
            concept_tags_text,
            summary,
            open_question,
            kind,
            stemmed_body,
            content='gists',
            content_rowid='rowid',
            tokenize='unicode61 tokenchars _'
        )
        """
    )


def _populate_database(
    con: sqlite3.Connection,
    episodes: list[dict[str, Any]],
    rules: list[dict[str, Any]],
    gists: list[dict[str, Any]],
    fingerprint: str,
    warnings: list[str],
) -> None:
    con.execute("PRAGMA journal_mode = DELETE")
    con.execute("PRAGMA synchronous = NORMAL")

    for tbl in ("memories_fts", "memories", "rules_fts", "rules", "gists_fts", "gists", "meta"):
        con.execute(f"DROP TABLE IF EXISTS {tbl}")
    _create_schema(con)

    for rec in episodes:
        stack_text = _expand_tag_text(rec["stack_tags"])
        fail_text = " ".join(rec["failure_signatures"])
        cur = con.execute(
            """
            INSERT INTO memories (
                source, entry_id, seq, timestamp, problem_id, verdict, unresolved,
                stack_tags_json, stack_tags_text, target, rationale, observed_outcome,
                failure_signatures_json, failure_signatures_text, blocking_failures_json,
                baseline_score, candidate_score, score_delta, eval_duration_ms, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                rec["source"],
                rec["id"],
                int(rec["seq"]),
                rec["timestamp"],
                rec["problem_id"],
                rec["verdict"],
                1 if rec["unresolved"] else 0,
                json.dumps(rec["stack_tags"]),
                stack_text,
                rec["target"],
                rec["rationale"],
                rec["observed_outcome"],
                json.dumps(rec["failure_signatures"]),
                fail_text,
                json.dumps(rec["blocking_failures"]),
                rec["baseline_score"],
                rec["candidate_score"],
                rec["score_delta"],
                rec["eval_duration_ms"],
                rec["notes"],
            ),
        )
        con.execute(
            """
            INSERT INTO memories_fts (
                rowid, problem_id, failure_signatures, stack_tags,
                target, rationale, observed_outcome, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                cur.lastrowid,
                rec["problem_id"],
                fail_text,
                stack_text,
                rec["target"],
                rec["rationale"],
                rec["observed_outcome"],
                rec["notes"],
            ),
        )

    for rec in rules:
        scope = rec["scope"]
        concept_text = _expand_tag_text(scope["concept_tags"])
        stack_text = _expand_tag_text(scope["stack_tags"])
        path_text = " ".join(scope["path_patterns"])
        exc_text = " ".join(rec["exceptions"])
        rule_id_tok = rec["rule_id"].lower().replace("-", "_")
        rule_stemmed = " ".join(
            part
            for part in (
                rule_id_tok,
                _build_stemmed_body(
                    concept_text.replace("_", " ").replace("-", " "),
                    rec["when"],
                    rec["action_do"],
                    rec["action_avoid"],
                    rec["because"],
                    exc_text,
                ),
            )
            if part
        )
        cur = con.execute(
            """
            INSERT INTO rules (
                source, rule_id, global_key, origin_project, seq, status,
                when_text, action_do, action_avoid, because,
                exceptions_json, exceptions_text,
                concept_tags_json, concept_tags_text,
                stack_tags_json, stack_tags_text,
                path_patterns_json, path_patterns_text, stemmed_body,
                source_refs_json, evidence_json,
                supersedes, superseded_by, proposed_by,
                created_at, reviewed_at, review_note
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                rec["source"],
                rec["rule_id"],
                rec["global_key"],
                rec["origin_project"],
                int(rec["seq"]),
                rec["status"],
                rec["when"],
                rec["action_do"],
                rec["action_avoid"],
                rec["because"],
                json.dumps(rec["exceptions"]),
                exc_text,
                json.dumps(scope["concept_tags"]),
                concept_text,
                json.dumps(scope["stack_tags"]),
                stack_text,
                json.dumps(scope["path_patterns"]),
                path_text,
                rule_stemmed,
                json.dumps(rec["source_refs"]),
                json.dumps(rec["evidence"]),
                rec["supersedes"],
                rec["superseded_by"],
                rec["proposed_by"],
                rec["created_at"],
                rec["reviewed_at"],
                rec["review_note"],
            ),
        )
        con.execute(
            """
            INSERT INTO rules_fts (
                rowid, concept_tags_text, when_text, action_do, action_avoid,
                because, exceptions_text, stack_tags_text, path_patterns_text, stemmed_body
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                cur.lastrowid,
                concept_text,
                rec["when"],
                rec["action_do"],
                rec["action_avoid"],
                rec["because"],
                exc_text,
                stack_text,
                path_text,
                rule_stemmed,
            ),
        )

    for rec in gists:
        concept_text = _expand_tag_text(rec["concept_tags"])
        open_q = rec["open_question"] or ""
        gist_id_tok = rec["gist_id"].lower().replace("-", "_")
        gist_stemmed = " ".join(
            part
            for part in (
                gist_id_tok,
                _build_stemmed_body(
                    concept_text.replace("_", " ").replace("-", " "),
                    rec["summary"],
                    open_q,
                ),
            )
            if part
        )
        cur = con.execute(
            """
            INSERT INTO gists (
                gist_id, seq, kind, summary,
                concept_tags_json, concept_tags_text,
                open_question, stemmed_body, epistemic_status, revises, revised_by,
                recurrence_count, last_recalled_at, created_at,
                status, source_mode, reference_url, note
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                rec["gist_id"],
                int(rec["seq"]),
                rec["kind"],
                rec["summary"],
                json.dumps(rec["concept_tags"]),
                concept_text,
                open_q,
                gist_stemmed,
                rec["epistemic_status"],
                rec["revises"],
                rec["revised_by"],
                int(rec["recurrence_count"]),
                rec["last_recalled_at"],
                rec["created_at"],
                rec["status"],
                rec["source_mode"],
                rec["reference_url"],
                rec["note"],
            ),
        )
        con.execute(
            """
            INSERT INTO gists_fts (
                rowid, concept_tags_text, summary, open_question, kind, stemmed_body
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                cur.lastrowid,
                concept_text,
                rec["summary"],
                open_q,
                rec["kind"],
                gist_stemmed,
            ),
        )

    con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('fingerprint', ?)", (fingerprint,))
    con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('schema_version', ?)", (INDEX_SCHEMA_VERSION,))
    con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('warnings_json', ?)", (json.dumps(warnings),))
    con.commit()


def _read_existing_index_state(db_path: Path, expected_fingerprint: str) -> dict[str, Any] | None:
    if not db_path.exists():
        return None
    con: sqlite3.Connection | None = None
    try:
        con = sqlite3.connect(str(db_path), timeout=5.0)
        meta_rows = dict(con.execute("SELECT key, value FROM meta").fetchall())
        if meta_rows.get("schema_version") != INDEX_SCHEMA_VERSION:
            return None
        if meta_rows.get("fingerprint") != expected_fingerprint:
            return None
        tables = {
            row[0]
            for row in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
        }
        required_tables = {"memories", "memories_fts", "rules", "rules_fts", "gists", "gists_fts"}
        if not required_tables.issubset(tables):
            return None
        ep_cnt = int(con.execute("SELECT COUNT(*) FROM memories").fetchone()[0])
        rule_cnt = int(con.execute("SELECT COUNT(*) FROM rules").fetchone()[0])
        gist_cnt = int(con.execute("SELECT COUNT(*) FROM gists").fetchone()[0])
        raw_warnings = meta_rows.get("warnings_json", "[]")
        try:
            parsed_warnings = json.loads(raw_warnings)
            warnings = [str(w) for w in parsed_warnings] if isinstance(parsed_warnings, list) else []
        except (ValueError, TypeError):
            warnings = []
        return {
            "episodes": ep_cnt,
            "rules": rule_cnt,
            "gists": gist_cnt,
            "warnings": warnings,
        }
    except sqlite3.DatabaseError:
        return None
    finally:
        if con is not None:
            con.close()


def sync_index(
    project_dir: str | Path,
    ledger_name: str = "sim_ledger.json",
    include_global: bool = False,
    home_dir: str | Path | None = None,
    force: bool = False,
    *,
    include_rules: bool = True,
    include_gists: bool | None = None,
) -> dict[str, Any]:
    """Ensure `.crsi_index.sqlite` (Schema v3) is synchronized with all canonical sources."""
    root = Path(project_dir).resolve()
    ledger_path = root / ledger_name
    rules_path = rules_path_for(root)
    db_path = index_path_for(root)
    effective_gists = bool(include_global) if include_gists is None else bool(include_gists)
    fingerprint = _source_fingerprint(
        ledger_path,
        include_global=include_global,
        home_dir=home_dir,
        rules_path=rules_path,
        include_rules=include_rules,
        include_gists=effective_gists,
    )

    if not sqlite_supports_fts5():
        return {
            "path": str(db_path),
            "rebuilt": False,
            "engine": "python_bm25",
            "schema_version": INDEX_SCHEMA_VERSION,
            "count": 0,
            "counts": {"episodes": 0, "rules": 0, "gists": 0},
            "warnings": [],
        }

    if not force:
        existing = _read_existing_index_state(db_path, fingerprint)
        if existing is not None:
            counts = {
                "episodes": existing["episodes"],
                "rules": existing["rules"],
                "gists": existing["gists"],
            }
            return {
                "path": str(db_path),
                "rebuilt": False,
                "engine": "sqlite_fts5",
                "schema_version": INDEX_SCHEMA_VERSION,
                "count": counts["episodes"] + counts["rules"] + counts["gists"],
                "counts": counts,
                "warnings": existing["warnings"],
            }

    lock_path = root / INDEX_LOCK_FILENAME
    root.mkdir(parents=True, exist_ok=True)
    with file_lock(lock_path, timeout=10.0):
        if not force:
            existing = _read_existing_index_state(db_path, fingerprint)
            if existing is not None:
                counts = {
                    "episodes": existing["episodes"],
                    "rules": existing["rules"],
                    "gists": existing["gists"],
                }
                return {
                    "path": str(db_path),
                    "rebuilt": False,
                    "engine": "sqlite_fts5",
                    "schema_version": INDEX_SCHEMA_VERSION,
                    "count": counts["episodes"] + counts["rules"] + counts["gists"],
                    "counts": counts,
                    "warnings": existing["warnings"],
                }

        warnings: list[str] = []
        episodes = _collect_memory_records(
            ledger_path,
            include_global=include_global,
            home_dir=home_dir,
            warnings=warnings,
        )
        rules = (
            _collect_rule_records(
                root,
                ledger_name=ledger_name,
                include_global=include_global,
                home_dir=home_dir,
                warnings=warnings,
            )
            if include_rules
            else []
        )
        gists = _collect_gist_records(home_dir=home_dir, warnings=warnings) if effective_gists else []

        db_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_db = db_path.with_name(f".crsi_index.{os.getpid()}.{secrets.token_hex(4)}.tmp")
        con: sqlite3.Connection | None = None
        try:
            con = sqlite3.connect(str(tmp_db), timeout=5.0)
            _populate_database(con, episodes, rules, gists, fingerprint, warnings)
            con.close()
            con = None

            for suffix in ("-wal", "-shm", "-journal"):
                Path(f"{db_path}{suffix}").unlink(missing_ok=True)

            replaced = False
            last_err: OSError | None = None
            for attempt in range(8):
                try:
                    os.replace(tmp_db, db_path)
                    replaced = True
                    break
                except PermissionError as exc:
                    last_err = exc
                    time.sleep(min(0.025, 0.005 * (attempt + 1)))
            if not replaced:
                _unlink_index_files(db_path)
                con = sqlite3.connect(str(db_path), timeout=0.5)
                _populate_database(con, episodes, rules, gists, fingerprint, warnings)
                con.close()
                con = None
                if last_err is not None and not db_path.exists():
                    raise last_err
        finally:
            if con is not None:
                con.close()
            tmp_db.unlink(missing_ok=True)
            for suffix in ("-wal", "-shm", "-journal"):
                Path(f"{tmp_db}{suffix}").unlink(missing_ok=True)

    counts = {
        "episodes": len(episodes),
        "rules": len(rules),
        "gists": len(gists),
    }
    return {
        "path": str(db_path),
        "rebuilt": True,
        "engine": "sqlite_fts5",
        "schema_version": INDEX_SCHEMA_VERSION,
        "count": counts["episodes"] + counts["rules"] + counts["gists"],
        "counts": counts,
        "warnings": warnings,
    }


# --------------------------------------------------------------------------- ranking & row serializers


def _apply_ranking_boost(
    base_score: float,
    source: str,
    verdict: str,
    unresolved: bool,
    entry_stacks: list[str],
    boost_stacks: set[str],
) -> float:
    score = float(base_score)
    if source == "local":
        score += 0.25
    if verdict == "Rejected" and unresolved:
        score += 0.20
    elif verdict == "Accepted":
        score += 0.10
    if boost_stacks and entry_stacks:
        score += 0.35 * len(boost_stacks & set(entry_stacks))
    return round(score, 4)


def _apply_rule_boost(
    base_score: float,
    source: str,
    rule_stacks: list[str],
    boost_stacks: set[str],
) -> float:
    score = float(base_score)
    if source == "local":
        score += 0.25
    if boost_stacks and rule_stacks:
        score += 0.35 * len(boost_stacks & set(rule_stacks))
    return round(score, 4)


def _row_to_result(row: sqlite3.Row, relevance: float, engine: str) -> dict[str, Any]:
    return {
        "source": row["source"],
        "id": row["entry_id"],
        "timestamp": row["timestamp"],
        "problem_id": row["problem_id"],
        "verdict": row["verdict"],
        "unresolved": bool(row["unresolved"]),
        "stack_tags": json.loads(row["stack_tags_json"]),
        "target": row["target"],
        "rationale": row["rationale"],
        "observed_outcome": row["observed_outcome"],
        "failure_signatures": json.loads(row["failure_signatures_json"]),
        "blocking_failures": json.loads(row["blocking_failures_json"]),
        "baseline_score": row["baseline_score"],
        "candidate_score": row["candidate_score"],
        "score_delta": row["score_delta"],
        "eval_duration_ms": row["eval_duration_ms"],
        "notes": row["notes"],
        "relevance": relevance,
        "engine": engine,
    }


def _rule_row_to_result(
    row: sqlite3.Row,
    relevance: float,
    engine: str,
    *,
    salience: float,
    matched_exceptions: list[str],
) -> dict[str, Any]:
    return {
        "source": row["source"],
        "rule_id": row["rule_id"],
        "global_key": row["global_key"] or None,
        "origin_project": row["origin_project"] or None,
        "status": row["status"],
        "when": row["when_text"],
        "action_do": row["action_do"],
        "action_avoid": row["action_avoid"],
        "because": row["because"],
        "exceptions": json.loads(row["exceptions_json"]),
        "matched_exceptions": matched_exceptions,
        "scope": {
            "stack_tags": json.loads(row["stack_tags_json"]),
            "concept_tags": json.loads(row["concept_tags_json"]),
            "path_patterns": json.loads(row["path_patterns_json"]),
        },
        "source_refs": json.loads(row["source_refs_json"]),
        "evidence": json.loads(row["evidence_json"]),
        "salience": salience,
        "supersedes": row["supersedes"],
        "superseded_by": row["superseded_by"],
        "proposed_by": row["proposed_by"],
        "created_at": row["created_at"],
        "reviewed_at": row["reviewed_at"],
        "review_note": row["review_note"],
        "relevance": relevance,
        "engine": engine,
    }


def _gist_row_to_result(
    row: sqlite3.Row,
    relevance: float,
    engine: str,
    *,
    strength: float,
) -> dict[str, Any]:
    return {
        "gist_id": row["gist_id"],
        "kind": row["kind"],
        "summary": row["summary"],
        "concept_tags": json.loads(row["concept_tags_json"]),
        "open_question": row["open_question"] or None,
        "epistemic_status": row["epistemic_status"],
        "revises": row["revises"],
        "revised_by": row["revised_by"],
        "recurrence_count": int(row["recurrence_count"]),
        "last_recalled_at": row["last_recalled_at"],
        "created_at": row["created_at"],
        "status": row["status"],
        "source_mode": row["source_mode"],
        "reference_url": row["reference_url"],
        "note": row["note"],
        "strength": strength,
        "relevance": relevance,
        "engine": engine,
    }


# --------------------------------------------------------------------------- pure-Python Okapi BM25 fallbacks


def _python_bm25_core(
    doc_fields: list[list[list[str]]],
    field_weights: tuple[float, ...],
    q_tokens: list[str],
) -> list[float]:
    """Compute field-weighted Okapi BM25 scores over tokenized field lists."""
    n_docs = len(doc_fields)
    if n_docs == 0 or not q_tokens:
        return [0.0] * n_docs

    doc_lengths: list[float] = []
    df: dict[str, int] = {tok: 0 for tok in q_tokens}
    for fields in doc_fields:
        doc_lengths.append(sum(len(f) for f in fields) or 1.0)
        all_doc_tokens = [t for f in fields for t in f]
        for qtok in q_tokens:
            if any(dt == qtok or (len(qtok) >= 3 and dt.startswith(qtok)) for dt in all_doc_tokens):
                df[qtok] += 1

    avgdl = sum(doc_lengths) / n_docs if n_docs else 1.0
    k1 = 1.5
    b = 0.75
    scores: list[float] = []
    for idx, fields in enumerate(doc_fields):
        dl = doc_lengths[idx]
        bm25_total = 0.0
        for qtok in q_tokens:
            if df[qtok] == 0:
                continue
            idf = math.log(1.0 + (n_docs - df[qtok] + 0.5) / (df[qtok] + 0.5))
            weighted_tf = 0.0
            for field_tokens, weight in zip(fields, field_weights):
                tf = sum(
                    1 for dt in field_tokens if dt == qtok or (len(qtok) >= 3 and dt.startswith(qtok))
                )
                weighted_tf += weight * tf
            if weighted_tf > 0.0:
                bm25_total += idf * ((weighted_tf * (k1 + 1.0)) / (weighted_tf + k1 * (1.0 - b + b * (dl / avgdl))))
        scores.append(bm25_total)
    return scores


def _python_bm25_search(
    records: list[dict[str, Any]],
    query: str,
    verdict: str | None = None,
    stack: str | None = None,
    stacks_boost: list[str] | None = None,
    limit: int = 5,
) -> list[dict[str, Any]]:
    """Pure-Python Okapi BM25 fallback matching the SQLite FTS5 episode field weights."""
    wanted_stack = stack.strip().lower() if stack else None
    filtered: list[dict[str, Any]] = []
    for rec in records:
        if verdict and rec["verdict"] != verdict:
            continue
        if wanted_stack and wanted_stack not in rec["stack_tags"]:
            continue
        filtered.append(rec)

    if not filtered:
        return []

    boost_set = set(_normalize_tags(stacks_boost or []))
    stripped_query = str(query or "").strip()
    if not stripped_query:
        ordered = list(reversed(filtered))[:limit]
        return [
            {
                **{k: v for k, v in rec.items() if k != "seq"},
                "relevance": _apply_ranking_boost(
                    0.0, rec["source"], rec["verdict"], rec["unresolved"], rec["stack_tags"], boost_set
                ),
                "engine": "python_bm25",
            }
            for rec in ordered
        ]

    q_tokens = extract_query_tokens(stripped_query)
    if not q_tokens:
        return []

    doc_fields = [
        [
            _TOKEN_RE.findall(rec["problem_id"].lower()),
            _TOKEN_RE.findall(" ".join(rec["failure_signatures"]).lower()),
            _TOKEN_RE.findall(_expand_tag_text(rec["stack_tags"]).lower()),
            _TOKEN_RE.findall(rec["target"].lower()),
            _TOKEN_RE.findall(rec["rationale"].lower()),
            _TOKEN_RE.findall(rec["observed_outcome"].lower()),
            _TOKEN_RE.findall(rec["notes"].lower()),
        ]
        for rec in filtered
    ]
    bm25_scores = _python_bm25_core(doc_fields, FIELD_WEIGHTS, q_tokens)

    scored: list[tuple[float, int, dict[str, Any]]] = []
    for idx, (rec, bm25_total) in enumerate(zip(filtered, bm25_scores)):
        if bm25_total > 0.0:
            final = _apply_ranking_boost(
                bm25_total,
                rec["source"],
                rec["verdict"],
                rec["unresolved"],
                rec["stack_tags"],
                boost_set,
            )
            scored.append((final, idx, rec))

    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [
        {
            **{k: v for k, v in rec.items() if k != "seq"},
            "relevance": rel,
            "engine": "python_bm25",
        }
        for rel, _, rec in scored[:limit]
    ]


def _python_bm25_search_rules(
    records: list[dict[str, Any]],
    query: str,
    *,
    allowed_statuses: tuple[str, ...] = ("active",),
    stacks_boost: list[str] | None = None,
    limit: int = 5,
) -> list[dict[str, Any]]:
    """Pure-Python Okapi BM25 fallback matching SQLite FTS5 Conditional Rule weights + salience."""
    status_set = set(allowed_statuses)
    filtered = [rec for rec in records if rec["status"] in status_set]
    if not filtered:
        return []

    boost_set = set(_normalize_tags(stacks_boost or []))
    stripped_query = str(query or "").strip()

    def _format(
        rec: dict[str, Any],
        rel: float,
        *,
        salience: float,
        matched_exceptions: list[str],
    ) -> dict[str, Any]:
        return {
            **{k: v for k, v in rec.items() if k != "seq"},
            "global_key": rec["global_key"] or None,
            "origin_project": rec["origin_project"] or None,
            "salience": salience,
            "matched_exceptions": matched_exceptions,
            "relevance": rel,
            "engine": "python_bm25",
        }

    if not stripped_query:
        ranked_empty: list[tuple[float, float, int, int, dict[str, Any]]] = []
        for rec in filtered:
            sal = compute_rule_salience(rec)
            rel = round(
                sal + _apply_rule_boost(0.0, rec["source"], rec["scope"]["stack_tags"], boost_set),
                4,
            )
            ranked_empty.append((rel, sal, 1 if rec["source"] == "local" else 0, int(rec["seq"]), rec))
        ranked_empty.sort(key=lambda item: (item[0], item[1], item[2], item[3]), reverse=True)
        return [_format(rec, rel, salience=sal, matched_exceptions=[]) for rel, sal, _, _, rec in ranked_empty[:limit]]

    q_tokens = extract_semantic_query_tokens(stripped_query)
    if not q_tokens:
        return []

    doc_fields = []
    for rec in filtered:
        concept_text = _expand_tag_text(rec["scope"]["concept_tags"])
        exc_text = " ".join(rec["exceptions"])
        rule_id_tok = rec["rule_id"].lower().replace("-", "_")
        stemmed = " ".join(
            part
            for part in (
                rule_id_tok,
                _build_stemmed_body(
                    concept_text.replace("_", " ").replace("-", " "),
                    rec["when"],
                    rec["action_do"],
                    rec["action_avoid"],
                    rec["because"],
                    exc_text,
                ),
            )
            if part
        )
        doc_fields.append(
            [
                _TOKEN_RE.findall(concept_text.lower()),
                _TOKEN_RE.findall(rec["when"].lower()),
                _TOKEN_RE.findall(rec["action_do"].lower()),
                _TOKEN_RE.findall(rec["action_avoid"].lower()),
                _TOKEN_RE.findall(rec["because"].lower()),
                _TOKEN_RE.findall(exc_text.lower()),
                _TOKEN_RE.findall(_expand_tag_text(rec["scope"]["stack_tags"]).lower()),
                _TOKEN_RE.findall(" ".join(rec["scope"]["path_patterns"]).lower()),
                _TOKEN_RE.findall(stemmed.lower()),
            ]
        )
    bm25_scores = _python_bm25_core(doc_fields, RULE_FIELD_WEIGHTS, q_tokens)

    scored: list[tuple[float, float, int, dict[str, Any], list[str]]] = []
    for idx, (rec, bm25_total) in enumerate(zip(filtered, bm25_scores)):
        if bm25_total > 0.0:
            sal = compute_rule_salience(rec)
            matched_exc = match_rule_exceptions(rec, stripped_query)
            boosted = _apply_rule_boost(bm25_total, rec["source"], rec["scope"]["stack_tags"], boost_set)
            final = round(boosted * sal, 4)
            scored.append((final, sal, idx, rec, matched_exc))

    scored.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
    return [_format(rec, rel, salience=sal, matched_exceptions=mexc) for rel, sal, _, rec, mexc in scored[:limit]]


def _python_bm25_search_gists(
    records: list[dict[str, Any]],
    query: str,
    *,
    allowed_statuses: tuple[str, ...] = ("active",),
    limit: int = 5,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Pure-Python Okapi BM25 fallback matching SQLite FTS5 Generalized Gist weights + decay."""
    status_set = set(allowed_statuses)
    filtered = [rec for rec in records if rec["status"] in status_set]
    if not filtered:
        return []

    ref_now = now if now is not None else datetime.now(timezone.utc)
    stripped_query = str(query or "").strip()

    def _format(rec: dict[str, Any], rel: float, *, strength: float) -> dict[str, Any]:
        return {
            **{k: v for k, v in rec.items() if k != "seq"},
            "strength": strength,
            "relevance": rel,
            "engine": "python_bm25",
        }

    if not stripped_query:
        ranked_empty: list[tuple[float, int, str, int, dict[str, Any]]] = []
        for rec in filtered:
            strength = compute_gist_strength(rec, now=ref_now)
            ranked_empty.append((strength, int(rec["recurrence_count"]), rec["last_recalled_at"], int(rec["seq"]), rec))
        ranked_empty.sort(key=lambda item: (item[0], item[1], item[2], item[3]), reverse=True)
        return [_format(rec, strength, strength=strength) for strength, _, _, _, rec in ranked_empty[:limit]]

    q_tokens = extract_semantic_query_tokens(stripped_query)
    if not q_tokens:
        return []

    doc_fields = []
    for rec in filtered:
        concept_text = _expand_tag_text(rec["concept_tags"])
        open_q = rec["open_question"] or ""
        gist_id_tok = rec["gist_id"].lower().replace("-", "_")
        stemmed = " ".join(
            part
            for part in (
                gist_id_tok,
                _build_stemmed_body(
                    concept_text.replace("_", " ").replace("-", " "),
                    rec["summary"],
                    open_q,
                ),
            )
            if part
        )
        doc_fields.append(
            [
                _TOKEN_RE.findall(concept_text.lower()),
                _TOKEN_RE.findall(rec["summary"].lower()),
                _TOKEN_RE.findall(open_q.lower()),
                _TOKEN_RE.findall(rec["kind"].lower()),
                _TOKEN_RE.findall(stemmed.lower()),
            ]
        )
    bm25_scores = _python_bm25_core(doc_fields, GIST_FIELD_WEIGHTS, q_tokens)

    scored: list[tuple[float, float, int, str, int, dict[str, Any]]] = []
    for idx, (rec, bm25_total) in enumerate(zip(filtered, bm25_scores)):
        if bm25_total > 0.0:
            strength = compute_gist_strength(rec, now=ref_now)
            final = round(bm25_total * _strength_rank_multiplier(strength), 4)
            scored.append((final, strength, int(rec["recurrence_count"]), rec["last_recalled_at"], idx, rec))

    scored.sort(key=lambda item: (item[0], item[1], item[2], item[3], item[4]), reverse=True)
    return [_format(rec, rel, strength=strength) for rel, strength, _, _, _, rec in scored[:limit]]


# --------------------------------------------------------------------------- SQLite FTS5 bucket queries


def _fts5_positive_relevance(raw_rank: float) -> float:
    """Convert SQLite FTS5 `bm25()` score (negative = better) into a strictly positive relevance.

    In small corpora where `df >= N / 2`, SQLite FTS5 clamps IDF to `1e-6`, returning tiny
    negative ranks (~`-1e-6`) that round to `0.0000` and erase salience/decay multipliers.
    Applying a monotonic `0.05` floor keeps matched rows strictly positive without inverting
    any pair of scores.
    """
    val = float(raw_rank)
    pos = -val if val < 0.0 else 0.0
    return max(0.05, pos)


def _query_episodes_sqlite(
    con: sqlite3.Connection,
    fts_expr: str,
    *,
    verdict: str | None = None,
    stack: str | None = None,
    stacks_boost: list[str] | None = None,
    limit: int = 5,
) -> list[dict[str, Any]]:
    wanted_stack = stack.strip().lower() if stack else None
    boost_set = set(_normalize_tags(stacks_boost or []))

    where_clauses: list[str] = []
    params: list[Any] = []
    if verdict:
        where_clauses.append("m.verdict = ?")
        params.append(verdict)

    if fts_expr:
        where_clauses.insert(0, "memories_fts MATCH ?")
        params.insert(0, fts_expr)
        weights_sql = ", ".join(str(w) for w in FIELD_WEIGHTS)
        sql = (
            f"SELECT m.*, bm25(memories_fts, {weights_sql}) AS rank_score "
            "FROM memories_fts "
            "JOIN memories m ON memories_fts.rowid = m.rowid "
            f"WHERE {' AND '.join(where_clauses)} "
            "ORDER BY rank_score ASC, m.rowid DESC "
            "LIMIT ?"
        )
        params.append(max(limit * 4, 25))
    else:
        where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
        sql = (
            "SELECT m.*, 0.0 AS rank_score FROM memories m "
            f"{where_sql} "
            "ORDER BY m.rowid DESC "
            "LIMIT ?"
        )
        params.append(max(limit * 4, 25))

    rows = con.execute(sql, params).fetchall()
    ranked: list[tuple[float, int, dict[str, Any]]] = []
    for row in rows:
        tags = json.loads(row["stack_tags_json"])
        if wanted_stack and wanted_stack not in tags:
            continue
        base_rel = _fts5_positive_relevance(row["rank_score"]) if fts_expr else 0.0
        final_rel = _apply_ranking_boost(
            base_rel,
            row["source"],
            row["verdict"],
            bool(row["unresolved"]),
            tags,
            boost_set,
        )
        ranked.append((final_rel, int(row["rowid"]), _row_to_result(row, final_rel, "sqlite_fts5")))

    ranked.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [item[2] for item in ranked[:limit]]


def _query_rules_sqlite(
    con: sqlite3.Connection,
    fts_expr: str,
    raw_query: str = "",
    *,
    allowed_statuses: tuple[str, ...] = ("active",),
    stacks_boost: list[str] | None = None,
    limit: int = 5,
) -> list[dict[str, Any]]:
    if not allowed_statuses:
        return []
    boost_set = set(_normalize_tags(stacks_boost or []))
    placeholders = ", ".join("?" for _ in allowed_statuses)
    params: list[Any] = list(allowed_statuses)
    fetch_cap = max(limit * 6, 40)

    if fts_expr:
        weights_sql = ", ".join(str(w) for w in RULE_FIELD_WEIGHTS)
        sql = (
            f"SELECT r.*, bm25(rules_fts, {weights_sql}) AS rank_score "
            "FROM rules_fts "
            "JOIN rules r ON rules_fts.rowid = r.rowid "
            f"WHERE rules_fts MATCH ? AND r.status IN ({placeholders}) "
            "ORDER BY rank_score ASC, r.rowid DESC "
            "LIMIT ?"
        )
        params = [fts_expr, *params, fetch_cap]
    else:
        sql = (
            "SELECT r.*, 0.0 AS rank_score FROM rules r "
            f"WHERE r.status IN ({placeholders}) "
            "ORDER BY CASE WHEN r.source = 'local' THEN 1 ELSE 0 END DESC, r.rowid DESC "
            "LIMIT ?"
        )
        params.append(fetch_cap)

    rows = con.execute(sql, params).fetchall()
    ranked: list[tuple[float, float, int, int, dict[str, Any]]] = []
    for row in rows:
        stack_tags = json.loads(row["stack_tags_json"])
        exceptions = json.loads(row["exceptions_json"])
        evidence = json.loads(row["evidence_json"])
        source_refs = json.loads(row["source_refs_json"])
        rule_obj = {
            "status": row["status"],
            "when": row["when_text"],
            "action_do": row["action_do"],
            "action_avoid": row["action_avoid"],
            "exceptions": exceptions,
            "evidence": evidence,
            "source_refs": source_refs,
        }
        salience = compute_rule_salience(rule_obj)
        matched_exc = match_rule_exceptions(rule_obj, raw_query) if raw_query else []
        if fts_expr:
            base_rel = _fts5_positive_relevance(row["rank_score"])
            boosted = _apply_rule_boost(base_rel, row["source"], stack_tags, boost_set)
            final_rel = round(boosted * salience, 4)
        else:
            final_rel = round(
                salience + _apply_rule_boost(0.0, row["source"], stack_tags, boost_set),
                4,
            )
        ranked.append(
            (
                final_rel,
                salience,
                1 if row["source"] == "local" else 0,
                int(row["rowid"]),
                _rule_row_to_result(
                    row,
                    final_rel,
                    "sqlite_fts5",
                    salience=salience,
                    matched_exceptions=matched_exc,
                ),
            )
        )

    ranked.sort(key=lambda item: (item[0], item[1], item[2], item[3]), reverse=True)
    return [item[4] for item in ranked[:limit]]


def _query_gists_sqlite(
    con: sqlite3.Connection,
    fts_expr: str,
    *,
    allowed_statuses: tuple[str, ...] = ("active",),
    limit: int = 5,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    if not allowed_statuses:
        return []
    ref_now = now if now is not None else datetime.now(timezone.utc)
    placeholders = ", ".join("?" for _ in allowed_statuses)
    params: list[Any] = list(allowed_statuses)
    fetch_cap = max(limit * 6, 40)

    if fts_expr:
        weights_sql = ", ".join(str(w) for w in GIST_FIELD_WEIGHTS)
        sql = (
            f"SELECT g.*, bm25(gists_fts, {weights_sql}) AS rank_score "
            "FROM gists_fts "
            "JOIN gists g ON gists_fts.rowid = g.rowid "
            f"WHERE gists_fts MATCH ? AND g.status IN ({placeholders}) "
            "ORDER BY rank_score ASC, g.recurrence_count DESC, g.last_recalled_at DESC "
            "LIMIT ?"
        )
        params = [fts_expr, *params, fetch_cap]
    else:
        sql = (
            "SELECT g.*, 0.0 AS rank_score FROM gists g "
            f"WHERE g.status IN ({placeholders}) "
            "ORDER BY g.recurrence_count DESC, g.last_recalled_at DESC, g.rowid DESC "
            "LIMIT ?"
        )
        params.append(fetch_cap)

    rows = con.execute(sql, params).fetchall()
    ranked: list[tuple[float, float, int, str, int, dict[str, Any]]] = []
    for row in rows:
        rec_count = max(1, int(row["recurrence_count"]))
        strength = compute_gist_strength(
            {
                "recurrence_count": rec_count,
                "last_recalled_at": row["last_recalled_at"],
                "created_at": row["created_at"],
            },
            now=ref_now,
        )
        if fts_expr:
            base_rel = _fts5_positive_relevance(row["rank_score"])
            final_rel = round(base_rel * _strength_rank_multiplier(strength), 4)
        else:
            final_rel = strength
        ranked.append(
            (
                final_rel,
                strength,
                rec_count,
                str(row["last_recalled_at"]),
                int(row["rowid"]),
                _gist_row_to_result(row, final_rel, "sqlite_fts5", strength=strength),
            )
        )

    ranked.sort(key=lambda item: (item[0], item[1], item[2], item[3], item[4]), reverse=True)
    return [item[5] for item in ranked[:limit]]


# --------------------------------------------------------------------------- public search APIs


def search_memories(
    project_dir: str | Path,
    query: str = "",
    *,
    verdict: str | None = None,
    stack: str | None = None,
    stacks_boost: list[str] | None = None,
    include_global: bool = False,
    limit: int = 5,
    ledger_name: str = "sim_ledger.json",
    home_dir: str | Path | None = None,
    use_fts5: bool | None = None,
) -> list[dict[str, Any]]:
    """Search local SIM entries (and optional cross-project lessons) with BM25 ranking."""
    root = Path(project_dir).resolve()
    ledger_path = root / ledger_name
    limit = max(1, int(limit))
    should_use_fts5 = sqlite_supports_fts5() if use_fts5 is None else (bool(use_fts5) and sqlite_supports_fts5())

    if not should_use_fts5:
        records = _collect_memory_records(ledger_path, include_global=include_global, home_dir=home_dir)
        return _python_bm25_search(
            records,
            query=query,
            verdict=verdict,
            stack=stack,
            stacks_boost=stacks_boost,
            limit=limit,
        )

    try:
        sync_index(
            root,
            ledger_name=ledger_name,
            include_global=include_global,
            home_dir=home_dir,
        )
    except (OSError, PermissionError, TimeoutError, sqlite3.Error):
        records = _collect_memory_records(ledger_path, include_global=include_global, home_dir=home_dir)
        return _python_bm25_search(
            records,
            query=query,
            verdict=verdict,
            stack=stack,
            stacks_boost=stacks_boost,
            limit=limit,
        )

    db_path = index_path_for(root)
    if not db_path.exists():
        return []

    stripped_query = str(query or "").strip()
    fts_expr = build_fts_query(stripped_query) if stripped_query else ""
    if stripped_query and not fts_expr:
        return []

    for attempt in range(2):
        con: sqlite3.Connection | None = None
        try:
            con = sqlite3.connect(str(db_path), timeout=5.0)
            con.row_factory = sqlite3.Row
            return _query_episodes_sqlite(
                con,
                fts_expr,
                verdict=verdict,
                stack=stack,
                stacks_boost=stacks_boost,
                limit=limit,
            )
        except sqlite3.Error:
            if con is not None:
                con.close()
                con = None
            if attempt == 0:
                try:
                    sync_index(
                        root,
                        ledger_name=ledger_name,
                        include_global=include_global,
                        home_dir=home_dir,
                        force=True,
                    )
                    continue
                except (OSError, PermissionError, TimeoutError, sqlite3.Error):
                    pass
            records = _collect_memory_records(ledger_path, include_global=include_global, home_dir=home_dir)
            return _python_bm25_search(
                records,
                query=query,
                verdict=verdict,
                stack=stack,
                stacks_boost=stacks_boost,
                limit=limit,
            )
        finally:
            if con is not None:
                con.close()

    return []


def _normalize_status_filter(
    requested: tuple[str, ...] | list[str] | None,
    valid: tuple[str, ...],
    default: tuple[str, ...],
) -> tuple[str, ...]:
    if requested is None:
        return default
    out: list[str] = []
    for item in requested:
        norm = str(item or "").strip().lower()
        if norm in valid and norm not in out:
            out.append(norm)
    return tuple(out)


def search_unified_memories(
    project_dir: str | Path,
    query: str = "",
    *,
    include_episodes: bool = True,
    include_rules: bool = True,
    include_gists: bool = True,
    include_global: bool = True,
    limit: int = 5,
    ledger_name: str = "sim_ledger.json",
    home_dir: str | Path | None = None,
    stacks_boost: list[str] | None = None,
    rule_statuses: tuple[str, ...] | list[str] | None = None,
    gist_statuses: tuple[str, ...] | list[str] | None = None,
    use_fts5: bool | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Search Episodes, Conditional Rules, and Generalized Gists with strict epistemic separation.

    Returns a dict with strictly separated buckets:
      - `"episodes"`: local SIM entries + optional cross-project lessons
      - `"rules"`: approved `active` Conditional Rules with observable `salience` & `matched_exceptions`
      - `"gists"`: exploratory `active` Generalized Gists with observable `strength` (never in `"rules"`)
      - `"engine"`: `"sqlite_fts5"` or `"python_bm25"`
      - `"schema_version"`: `"3"`
      - `"rebuilt"`: bool indicating whether `.crsi_index.sqlite` was rebuilt on this call
      - `"warnings"`: non-fatal per-store load warnings (empty when all stores are healthy)
    """
    root = Path(project_dir).resolve()
    ledger_path = root / ledger_name
    limit = max(1, int(limit))
    ref_now = now if now is not None else datetime.now(timezone.utc)
    allowed_rule_statuses = _normalize_status_filter(rule_statuses, VALID_RULE_STATUSES, ("active",))
    allowed_gist_statuses = _normalize_status_filter(gist_statuses, VALID_GIST_STATUSES, ("active",))
    should_use_fts5 = sqlite_supports_fts5() if use_fts5 is None else (bool(use_fts5) and sqlite_supports_fts5())

    def _run_python_fallback(*, rebuilt_flag: bool = False) -> dict[str, Any]:
        warnings: list[str] = []
        ep_out: list[dict[str, Any]] = []
        rule_out: list[dict[str, Any]] = []
        gist_out: list[dict[str, Any]] = []
        if include_episodes:
            ep_recs = _collect_memory_records(
                ledger_path,
                include_global=include_global,
                home_dir=home_dir,
                warnings=warnings,
            )
            ep_out = _python_bm25_search(
                ep_recs,
                query=query,
                stacks_boost=stacks_boost,
                limit=limit,
            )
        if include_rules and allowed_rule_statuses:
            rule_recs = _collect_rule_records(
                root,
                ledger_name=ledger_name,
                include_global=include_global,
                home_dir=home_dir,
                warnings=warnings,
            )
            rule_out = _python_bm25_search_rules(
                rule_recs,
                query=query,
                allowed_statuses=allowed_rule_statuses,
                stacks_boost=stacks_boost,
                limit=limit,
            )
        if include_gists and allowed_gist_statuses:
            gist_recs = _collect_gist_records(home_dir=home_dir, warnings=warnings)
            gist_out = _python_bm25_search_gists(
                gist_recs,
                query=query,
                allowed_statuses=allowed_gist_statuses,
                limit=limit,
                now=ref_now,
            )
        return {
            "episodes": ep_out,
            "rules": rule_out,
            "gists": gist_out,
            "engine": "python_bm25",
            "schema_version": INDEX_SCHEMA_VERSION,
            "rebuilt": rebuilt_flag,
            "warnings": warnings,
        }

    if not (include_episodes or include_rules or include_gists):
        return {
            "episodes": [],
            "rules": [],
            "gists": [],
            "engine": "sqlite_fts5" if should_use_fts5 else "python_bm25",
            "schema_version": INDEX_SCHEMA_VERSION,
            "rebuilt": False,
            "warnings": [],
        }

    if not should_use_fts5:
        return _run_python_fallback(rebuilt_flag=False)

    try:
        sync_info = sync_index(
            root,
            ledger_name=ledger_name,
            include_global=include_global,
            home_dir=home_dir,
            include_rules=True,
            include_gists=include_gists or include_global,
        )
    except (OSError, PermissionError, TimeoutError, sqlite3.Error):
        return _run_python_fallback(rebuilt_flag=False)

    if sync_info.get("engine") != "sqlite_fts5":
        return _run_python_fallback(rebuilt_flag=False)

    db_path = index_path_for(root)
    if not db_path.exists():
        return _run_python_fallback(rebuilt_flag=False)

    rebuilt = bool(sync_info.get("rebuilt"))
    warnings = list(sync_info.get("warnings") or [])
    stripped_query = str(query or "").strip()
    ep_fts_expr = build_fts_query(stripped_query) if stripped_query else ""
    sem_fts_expr = build_semantic_fts_query(stripped_query) if stripped_query else ""
    if stripped_query and not ep_fts_expr and not sem_fts_expr:
        return {
            "episodes": [],
            "rules": [],
            "gists": [],
            "engine": "sqlite_fts5",
            "schema_version": INDEX_SCHEMA_VERSION,
            "rebuilt": rebuilt,
            "warnings": warnings,
        }

    for attempt in range(2):
        con: sqlite3.Connection | None = None
        try:
            con = sqlite3.connect(str(db_path), timeout=5.0)
            con.row_factory = sqlite3.Row
            episodes_out = (
                _query_episodes_sqlite(con, ep_fts_expr, stacks_boost=stacks_boost, limit=limit)
                if (include_episodes and (not stripped_query or ep_fts_expr))
                else []
            )
            rules_out = (
                _query_rules_sqlite(
                    con,
                    sem_fts_expr,
                    stripped_query,
                    allowed_statuses=allowed_rule_statuses,
                    stacks_boost=stacks_boost,
                    limit=limit,
                )
                if (include_rules and (not stripped_query or sem_fts_expr))
                else []
            )
            gists_out = (
                _query_gists_sqlite(
                    con,
                    sem_fts_expr,
                    allowed_statuses=allowed_gist_statuses,
                    limit=limit,
                    now=ref_now,
                )
                if (include_gists and (not stripped_query or sem_fts_expr))
                else []
            )
            return {
                "episodes": episodes_out,
                "rules": rules_out,
                "gists": gists_out,
                "engine": "sqlite_fts5",
                "schema_version": INDEX_SCHEMA_VERSION,
                "rebuilt": rebuilt,
                "warnings": warnings,
            }
        except sqlite3.Error:
            if con is not None:
                con.close()
                con = None
            if attempt == 0:
                try:
                    healed_sync = sync_index(
                        root,
                        ledger_name=ledger_name,
                        include_global=include_global,
                        home_dir=home_dir,
                        force=True,
                        include_rules=True,
                        include_gists=include_gists or include_global,
                    )
                    if healed_sync.get("engine") == "sqlite_fts5":
                        rebuilt = True
                        warnings = list(healed_sync.get("warnings") or [])
                        continue
                except (OSError, PermissionError, TimeoutError, sqlite3.Error):
                    pass
            return _run_python_fallback(rebuilt_flag=rebuilt)
        finally:
            if con is not None:
                con.close()

    return _run_python_fallback(rebuilt_flag=rebuilt)
