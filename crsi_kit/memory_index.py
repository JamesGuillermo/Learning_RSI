"""Zero-dependency SQLite FTS5/BM25 local search index for SIM ledgers and cross-project lessons.

`sim_ledger.json` and `~/.crsi/lessons.jsonl` remain the canonical sources of truth.
`.crsi_index.sqlite` is a fast, disposable, gitignored local cache that auto-rebuilds
whenever the canonical JSON files change or if the cache is missing/corrupt.
Falls back seamlessly to pure-Python Okapi BM25 if SQLite FTS5 is unavailable.
"""

from __future__ import annotations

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

from crsi_kit.sim_store import (
    _load_global_lessons,
    _normalize_str_list,
    _normalize_tags,
    file_lock,
    global_lessons_path,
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
INDEX_SCHEMA_VERSION = "2"

# Field weights: problem_id, failure_signatures, stack_tags, target, rationale, observed_outcome, notes
FIELD_WEIGHTS = (4.0, 3.5, 2.5, 2.0, 1.8, 1.5, 1.0)
_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")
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
    for tok in raw_tokens:
        if tok not in seen:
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
) -> str:
    sig: dict[str, Any] = {
        "schema": INDEX_SCHEMA_VERSION,
        "ledger": list(_content_signature(ledger_path)),
        "include_global": bool(include_global),
    }
    if include_global:
        gpath = global_lessons_path(home_dir)
        sig["global"] = list(_content_signature(gpath))
    return json.dumps(sig, sort_keys=True)


def _collect_memory_records(
    ledger_path: Path,
    include_global: bool = False,
    home_dir: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Load canonical local SIM entries and optional cross-project global lessons."""
    records: list[dict[str, Any]] = []

    if ledger_path.exists():
        try:
            data = load_ledger(ledger_path)
            entries: list[dict[str, Any]] = data.get("entries") or []
        except (OSError, ValueError, json.JSONDecodeError):
            entries = []

        for idx, entry in enumerate(entries):
            pid = str(entry.get("problem_id", "")).strip()
            verdict = str(entry.get("verdict", "")).strip()
            unresolved = False
            if verdict == "Rejected" and pid:
                unresolved = not any(
                    later.get("problem_id") == pid and later.get("verdict") == "Accepted"
                    for later in entries[idx + 1 :]
                )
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
        lessons = _load_global_lessons(home_dir)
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


def _unlink_index_files(db_path: Path) -> None:
    for name in INDEX_SIDE_FILES:
        (db_path.parent / name).unlink(missing_ok=True)


def _create_schema(con: sqlite3.Connection) -> None:
    con.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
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


def _populate_database(
    con: sqlite3.Connection,
    records: list[dict[str, Any]],
    fingerprint: str,
) -> None:
    con.execute("DROP TABLE IF EXISTS memories_fts")
    con.execute("DROP TABLE IF EXISTS memories")
    con.execute("DROP TABLE IF EXISTS meta")
    _create_schema(con)

    for rec in records:
        stack_text = " ".join(rec["stack_tags"])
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

    con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('fingerprint', ?)", (fingerprint,))
    con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('schema_version', ?)", (INDEX_SCHEMA_VERSION,))
    con.commit()


def _read_existing_index_count(db_path: Path, expected_fingerprint: str) -> int | None:
    if not db_path.exists():
        return None
    con: sqlite3.Connection | None = None
    try:
        con = sqlite3.connect(str(db_path), timeout=5.0)
        row = con.execute("SELECT value FROM meta WHERE key = 'fingerprint'").fetchone()
        cnt = con.execute("SELECT COUNT(*) FROM memories").fetchone()
        if row and row[0] == expected_fingerprint:
            return int(cnt[0]) if cnt else 0
        return None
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
) -> dict[str, Any]:
    """Ensure `.crsi_index.sqlite` is synchronized with canonical JSON sources (locked + atomic swap)."""
    root = Path(project_dir).resolve()
    ledger_path = root / ledger_name
    db_path = index_path_for(root)
    fingerprint = _source_fingerprint(ledger_path, include_global=include_global, home_dir=home_dir)

    if not sqlite_supports_fts5():
        return {"path": str(db_path), "rebuilt": False, "engine": "python_bm25", "count": 0}

    if not force:
        existing_count = _read_existing_index_count(db_path, fingerprint)
        if existing_count is not None:
            return {
                "path": str(db_path),
                "rebuilt": False,
                "engine": "sqlite_fts5",
                "count": existing_count,
            }

    lock_path = root / INDEX_LOCK_FILENAME
    with file_lock(lock_path, timeout=10.0):
        if not force:
            existing_count = _read_existing_index_count(db_path, fingerprint)
            if existing_count is not None:
                return {
                    "path": str(db_path),
                    "rebuilt": False,
                    "engine": "sqlite_fts5",
                    "count": existing_count,
                }

        records = _collect_memory_records(ledger_path, include_global=include_global, home_dir=home_dir)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_db = db_path.with_name(f".crsi_index.{os.getpid()}.{secrets.token_hex(4)}.tmp")
        con: sqlite3.Connection | None = None
        try:
            con = sqlite3.connect(str(tmp_db), timeout=5.0)
            _populate_database(con, records, fingerprint)
            con.close()
            con = None

            for suffix in ("-wal", "-shm", "-journal"):
                Path(f"{db_path}{suffix}").unlink(missing_ok=True)

            replaced = False
            last_err: OSError | None = None
            for attempt in range(20):
                try:
                    os.replace(tmp_db, db_path)
                    replaced = True
                    break
                except PermissionError as exc:
                    last_err = exc
                    time.sleep(min(0.05, 0.01 * (attempt + 1)))
            if not replaced:
                _unlink_index_files(db_path)
                con = sqlite3.connect(str(db_path), timeout=5.0)
                _populate_database(con, records, fingerprint)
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

    return {
        "path": str(db_path),
        "rebuilt": True,
        "engine": "sqlite_fts5",
        "count": len(records),
    }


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


def _python_bm25_search(
    records: list[dict[str, Any]],
    query: str,
    verdict: str | None = None,
    stack: str | None = None,
    stacks_boost: list[str] | None = None,
    limit: int = 5,
) -> list[dict[str, Any]]:
    """Pure-Python Okapi BM25 fallback matching the SQLite FTS5 field weights."""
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

    # Build weighted field token lists for each document
    doc_fields: list[list[list[str]]] = []
    doc_lengths: list[float] = []
    df: dict[str, int] = {tok: 0 for tok in q_tokens}

    for rec in filtered:
        fields = [
            _TOKEN_RE.findall(rec["problem_id"].lower()),
            _TOKEN_RE.findall(" ".join(rec["failure_signatures"]).lower()),
            _TOKEN_RE.findall(" ".join(rec["stack_tags"]).lower()),
            _TOKEN_RE.findall(rec["target"].lower()),
            _TOKEN_RE.findall(rec["rationale"].lower()),
            _TOKEN_RE.findall(rec["observed_outcome"].lower()),
            _TOKEN_RE.findall(rec["notes"].lower()),
        ]
        doc_fields.append(fields)
        doc_lengths.append(sum(len(f) for f in fields) or 1.0)
        all_doc_tokens = [t for f in fields for t in f]
        for qtok in q_tokens:
            if any(dt == qtok or (len(qtok) >= 3 and dt.startswith(qtok)) for dt in all_doc_tokens):
                df[qtok] += 1

    n_docs = len(filtered)
    avgdl = sum(doc_lengths) / n_docs if n_docs else 1.0
    k1 = 1.5
    b = 0.75

    scored: list[tuple[float, int, dict[str, Any]]] = []
    for idx, rec in enumerate(filtered):
        fields = doc_fields[idx]
        dl = doc_lengths[idx]
        bm25_total = 0.0
        for qtok in q_tokens:
            if df[qtok] == 0:
                continue
            idf = math.log(1.0 + (n_docs - df[qtok] + 0.5) / (df[qtok] + 0.5))
            weighted_tf = 0.0
            for field_tokens, weight in zip(fields, FIELD_WEIGHTS):
                tf = sum(
                    1 for dt in field_tokens if dt == qtok or (len(qtok) >= 3 and dt.startswith(qtok))
                )
                weighted_tf += weight * tf
            if weighted_tf > 0.0:
                bm25_total += idf * ((weighted_tf * (k1 + 1.0)) / (weighted_tf + k1 * (1.0 - b + b * (dl / avgdl))))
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

    wanted_stack = stack.strip().lower() if stack else None
    boost_set = set(_normalize_tags(stacks_boost or []))

    con: sqlite3.Connection | None = None
    try:
        con = sqlite3.connect(str(db_path), timeout=5.0)
        con.row_factory = sqlite3.Row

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
    except sqlite3.Error:
        if con is not None:
            con.close()
            con = None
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

    ranked: list[tuple[float, int, dict[str, Any]]] = []
    for row in rows:
        tags = json.loads(row["stack_tags_json"])
        if wanted_stack and wanted_stack not in tags:
            continue
        base_rel = -float(row["rank_score"]) if fts_expr else 0.0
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
