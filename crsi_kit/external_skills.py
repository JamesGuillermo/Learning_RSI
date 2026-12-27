"""Reference-only external skill router with progressive disclosure (Plan 13.2C).

Indexes `SKILL.md` YAML frontmatter (`name`, `description`, `tags`, `triggers`)
and curated external registry metadata into an incremental SQLite FTS5 (or
pure-Python fallback) cache at `$CRSI_HOME/.crsi/external_skills.db`.
Zero body indexing and zero third-party code copying.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import re
import sqlite3
from typing import Any, Sequence

from crsi_kit.memory_index import sqlite_supports_fts5
from crsi_kit.sim_store import atomic_write_text, file_lock, resolve_home_dir, sanitize_text

SCHEMA_VERSION, EXTERNAL_ROOTS_ENV_VAR = "1", "CRSI_EXTERNAL_SKILL_ROOTS"
EXTERNAL_DB_REL, EXTERNAL_DB_LOCK_NAME = Path(".crsi") / "external_skills.db", ".external_skills.lock"
EXTERNAL_REGISTRY_REL, EXTERNAL_REGISTRY_LOCK_NAME = Path(".crsi") / "external_skills_registry.json", ".external_skills_registry.lock"
MAX_FRONTMATTER_LINES, MAX_FRONTMATTER_BYTES, MAX_DESC_CHARS, MAX_LIST_ITEMS = 64, 4096, 200, 12
_SKIP_DIR_NAMES = frozenset({".git", "node_modules", "__pycache__", ".venv", "venv"})
_TOKEN_RE = re.compile(r"[a-z0-9]+")
_REDACTION_MARKERS = ("[REDACTED_SECRET]", "[REDACTED_EMAIL]", "[DRIVE_URL]")

_SEED_REGISTRY: tuple[tuple[str, str, str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    ("ext:mattpocock-grill-me", "grill-me", "https://github.com/mattpocock/skills",
     "Relentless design interview to resolve spec gaps and architecture decisions before coding.",
     ("interview", "planning", "spec", "grill"), ("grill", "interview", "clarify requirements", "design decisions")),
    ("ext:agentskills-browser", "browser", "https://agentskills.io",
     "Live browser automation and visual verification workflow for interactive web apps.",
     ("browser", "web", "ui", "verification"), ("browser", "web app", "click", "visual check")),
    ("ext:pstack-dune-boundaries", "pstack-dune-boundaries", "https://github.com/poteto/pstack",
     "P-Stack and Dune capability boundary rules for deterministic no-prose agent modularity.",
     ("pstack", "dune", "architecture", "boundaries", "no-prose"), ("pstack", "dune", "module boundary", "capability boundary")),
    ("ext:agentskills-spec", "agentskills-spec", "https://github.com/agentskills/agentskills",
     "Open SKILL.md progressive disclosure specification using minimal YAML frontmatter.",
     ("agentskills", "skill-md", "frontmatter", "progressive-disclosure"), ("agentskills", "skill.md", "progressive disclosure", "frontmatter")),
)


def resolve_external_db_path(home_dir: str | Path | None = None) -> Path:
    return resolve_home_dir(home_dir) / EXTERNAL_DB_REL


def resolve_registry_path(home_dir: str | Path | None = None) -> Path:
    return resolve_home_dir(home_dir) / EXTERNAL_REGISTRY_REL


def _tokenize(text: str) -> list[str]:
    return list(dict.fromkeys(t[:48] for t in _TOKEN_RE.findall(str(text or "").lower()) if len(t) >= 2))


def _clean_one_line(text: str, limit: int = MAX_DESC_CHARS) -> str:
    collapsed = " ".join(sanitize_text(str(text or "")).split())
    return collapsed if len(collapsed) <= limit else collapsed[: max(1, limit - 3)].rstrip() + "..."


def _normalize_terms(value: Any) -> list[str]:
    if isinstance(value, str):
        raw = [p.strip() for p in re.split(r"[,;\n]+", value) if p.strip()]
    elif isinstance(value, (list, tuple)):
        raw = [str(item).strip() for item in value if str(item).strip()]
    else:
        return []
    out, seen = [], set()
    for item in raw:
        cleaned = _clean_one_line(item, limit=64)
        if cleaned and cleaned.lower() not in seen:
            seen.add(cleaned.lower())
            out.append(cleaned)
            if len(out) >= MAX_LIST_ITEMS:
                break
    return out


def _unquote(raw: str) -> str:
    s = raw.strip()
    return s[1:-1].strip() if len(s) >= 2 and s[0] == s[-1] and s[0] in ("'", '"') else s


def parse_frontmatter_lines(lines: Sequence[str], *, fallback_name: str = "") -> dict[str, Any] | None:
    """Parse leading YAML frontmatter lines only; ignores everything after closing `---`."""
    if not lines or lines[0].strip() != "---":
        return None
    fm_lines: list[str] = []
    for raw_line in lines[1 : MAX_FRONTMATTER_LINES + 1]:
        if raw_line.strip() in ("---", "..."):
            break
        fm_lines.append(raw_line.rstrip("\r\n"))
    else:
        return None

    parsed: dict[str, Any] = {}
    idx = 0
    while idx < len(fm_lines):
        line = fm_lines[idx]
        idx += 1
        if not line.strip() or line.lstrip().startswith("#") or ":" not in line or line[0].isspace():
            continue
        key, _, rest = line.partition(":")
        key_norm, val_raw = key.strip().lower(), rest.strip()
        if val_raw in (">", "|", ">-", "|-"):
            block = []
            while idx < len(fm_lines) and (not fm_lines[idx].strip() or fm_lines[idx][0].isspace()):
                if fm_lines[idx].strip():
                    block.append(fm_lines[idx].strip())
                idx += 1
            parsed[key_norm] = " ".join(block)
        elif not val_raw:
            items = []
            while idx < len(fm_lines) and (not fm_lines[idx].strip() or fm_lines[idx].strip().startswith("- ")):
                if fm_lines[idx].strip().startswith("- "):
                    items.append(_unquote(fm_lines[idx].strip()[2:]))
                idx += 1
            parsed[key_norm] = items if items else ""
        elif val_raw.startswith("[") and val_raw.endswith("]"):
            inner = val_raw[1:-1].strip()
            parsed[key_norm] = [_unquote(p) for p in inner.split(",") if _unquote(p)] if inner else []
        else:
            parsed[key_norm] = _unquote(val_raw)

    name = _clean_one_line(str(parsed.get("name") or fallback_name), limit=96)
    desc = _clean_one_line(str(parsed.get("description") or ""), limit=MAX_DESC_CHARS)
    if not name and not desc:
        return None
    return {"name": name or _clean_one_line(fallback_name, limit=96) or "unnamed-skill", "description": desc,
            "tags": _normalize_terms(parsed.get("tags")), "triggers": _normalize_terms(parsed.get("triggers"))}


def read_skill_frontmatter(skill_md_path: str | Path) -> dict[str, Any] | None:
    """Read only the YAML frontmatter header from a `SKILL.md` file (zero body reads)."""
    path, lines, total_bytes = Path(skill_md_path), [], 0
    try:
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            for _ in range(MAX_FRONTMATTER_LINES + 2):
                line = fh.readline()
                if not line:
                    break
                total_bytes += len(line.encode("utf-8", errors="ignore"))
                if total_bytes > MAX_FRONTMATTER_BYTES:
                    break
                lines.append(line)
                if len(lines) > 1 and line.strip() in ("---", "..."):
                    break
    except OSError:
        return None
    return parse_frontmatter_lines(lines, fallback_name=path.parent.name)


def default_external_registry() -> list[dict[str, Any]]:
    """Bundled reference-only seed metadata (zero copied third-party code)."""
    return [
        {"id": sid, "name": name, "source": "curated_registry", "location": loc,
         "description": desc, "tags": list(tags), "triggers": list(trigs)}
        for sid, name, loc, desc, tags, trigs in _SEED_REGISTRY
    ]


def _validate_registry_entry(entry: dict[str, Any], *, strict_privacy: bool = True) -> dict[str, Any]:
    if not isinstance(entry, dict):
        raise ValueError("External registry entry must be a dict.")
    name = _clean_one_line(str(entry.get("name") or ""), limit=96)
    location = str(entry.get("location") or "").strip()
    desc = _clean_one_line(str(entry.get("description") or entry.get("one_line_desc") or ""), limit=MAX_DESC_CHARS)
    if not name or not location:
        raise ValueError("External registry entry requires non-empty 'name' and 'location'.")
    if strict_privacy and any(m in field for field in (name, desc) for m in _REDACTION_MARKERS):
        raise ValueError("External registry entry rejected by privacy sanitizer.")
    slug = re.sub(r"[^a-z0-9_-]+", "-", name.lower()).strip("-") or "skill"
    return {
        "id": str(entry.get("id") or f"ext:{slug}").strip()[:128], "name": name,
        "source": _clean_one_line(str(entry.get("source") or "curated_registry"), limit=48),
        "location": location[:512], "description": desc,
        "tags": _normalize_terms(entry.get("tags")), "triggers": _normalize_terms(entry.get("triggers")),
    }


def load_external_registry(*, home_dir: str | Path | None = None, include_seed: bool = True) -> list[dict[str, Any]]:
    """Load merged reference-only external registry (seed + `$CRSI_HOME/.crsi/external_skills_registry.json`)."""
    merged: dict[str, dict[str, Any]] = {e["id"]: dict(e) for e in default_external_registry()} if include_seed else {}
    reg_path = resolve_registry_path(home_dir)
    if reg_path.is_file():
        try:
            raw = json.loads(reg_path.read_text(encoding="utf-8"))
            entries = raw.get("entries", []) if isinstance(raw, dict) else (raw if isinstance(raw, list) else [])
            for item in entries:
                try:
                    clean = _validate_registry_entry(item, strict_privacy=False)
                    merged[clean["id"]] = clean
                except ValueError:
                    continue
        except (OSError, json.JSONDecodeError):
            pass
    return sorted(merged.values(), key=lambda r: r["id"])


def register_external_skill(entry: dict[str, Any], *, home_dir: str | Path | None = None) -> dict[str, Any]:
    """Add or update a reference-only external skill entry in `$CRSI_HOME/.crsi/external_skills_registry.json`."""
    clean = _validate_registry_entry(entry, strict_privacy=True)
    reg_path = resolve_registry_path(home_dir)
    with file_lock(reg_path.with_name(EXTERNAL_REGISTRY_LOCK_NAME)):
        by_id = {item["id"]: item for item in load_external_registry(home_dir=home_dir, include_seed=False)}
        by_id[clean["id"]] = clean
        atomic_write_text(reg_path, json.dumps({"schema_version": SCHEMA_VERSION, "entries": sorted(by_id.values(), key=lambda r: r["id"])}, indent=2, ensure_ascii=False) + "\n")
    return clean


def unregister_external_skill(skill_id: str, *, home_dir: str | Path | None = None) -> bool:
    """Remove a user-registered external skill entry by `skill_id`."""
    reg_path = resolve_registry_path(home_dir)
    if not reg_path.is_file():
        return False
    with file_lock(reg_path.with_name(EXTERNAL_REGISTRY_LOCK_NAME)):
        existing = load_external_registry(home_dir=home_dir, include_seed=False)
        kept = [item for item in existing if item["id"] != skill_id]
        if len(kept) == len(existing):
            return False
        atomic_write_text(reg_path, json.dumps({"schema_version": SCHEMA_VERSION, "entries": kept}, indent=2, ensure_ascii=False) + "\n")
    return True


def discover_external_skill_roots(
    project_dir: str | Path | None = None, *, home_dir: str | Path | None = None, extra_roots: Sequence[str | Path] | None = None,
) -> list[tuple[str, Path]]:
    """Discover existing read-only external skill root directories without hardcoded personal paths."""
    candidates: list[tuple[str, Path]] = []
    if project_dir is not None and str(project_dir).strip():
        candidates.append(("project_skills", Path(str(project_dir).strip()).expanduser() / ".agents" / "skills"))
    home = resolve_home_dir(home_dir)
    candidates.append(("home_skills", home / ".gemini" / "config" / "skills"))
    plugins_dir = home / ".gemini" / "config" / "plugins"
    if plugins_dir.is_dir():
        try:
            candidates.extend(("plugin_skills", p / "skills") for p in sorted(plugins_dir.iterdir()) if p.is_dir())
        except OSError:
            pass
    candidates.extend(("env_root", Path(r.strip()).expanduser()) for r in os.environ.get(EXTERNAL_ROOTS_ENV_VAR, "").split(os.pathsep) if r.strip())
    candidates.extend(("extra_root", Path(str(r).strip()).expanduser()) for r in (extra_roots or ()) if str(r).strip())
    resolved, seen = [], set()
    for label, root_path in candidates:
        try:
            if root_path.is_dir():
                canon = root_path.resolve()
                if canon not in seen:
                    seen.add(canon)
                    resolved.append((label, canon))
        except OSError:
            continue
    return resolved


def _discover_skill_files(roots: Sequence[tuple[str, Path]]) -> list[tuple[str, Path]]:
    found, seen = [], set()
    for label, root in roots:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames if d not in _SKIP_DIR_NAMES)
            for fname in sorted(filenames):
                if fname.lower() == "skill.md":
                    fpath = (Path(dirpath) / fname).resolve()
                    if fpath not in seen:
                        seen.add(fpath)
                        found.append((label, fpath))
    return found


def _init_db(con: sqlite3.Connection, use_fts5: bool) -> None:
    con.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS skills (id TEXT PRIMARY KEY, name TEXT, source TEXT, location TEXT, one_line_desc TEXT, tags TEXT, triggers TEXT, mtime_ns INTEGER, size_bytes INTEGER)")
    if use_fts5:
        con.execute("CREATE VIRTUAL TABLE IF NOT EXISTS skills_fts USING fts5(id UNINDEXED, name, one_line_desc, tags, triggers, source, tokenize='porter unicode61')")
    con.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('schema_version', ?)", (SCHEMA_VERSION,))
    con.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('engine', ?)", ("fts5" if use_fts5 else "python_fallback",))


def _upsert_skill(
    con: sqlite3.Connection, use_fts5: bool, sid: str, name: str, source: str, location: str,
    desc: str, tags: list[str], triggers: list[str], mtime_ns: int, size_bytes: int,
) -> None:
    con.execute("INSERT OR REPLACE INTO skills VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (sid, name, source, location, desc, json.dumps(tags, ensure_ascii=False), json.dumps(triggers, ensure_ascii=False), mtime_ns, size_bytes))
    if use_fts5:
        con.execute("DELETE FROM skills_fts WHERE id = ?", (sid,))
        con.execute("INSERT INTO skills_fts(id, name, one_line_desc, tags, triggers, source) VALUES (?, ?, ?, ?, ?, ?)",
                    (sid, name, desc, " ".join(tags), " ".join(triggers), source))


def sync_external_skills_index(
    *, project_dir: str | Path | None = None, home_dir: str | Path | None = None,
    extra_roots: Sequence[str | Path] | None = None, include_registry: bool = True,
    include_seed_registry: bool = True, force_rebuild: bool = False, _use_fts5: bool | None = None,
) -> dict[str, Any]:
    """Incrementally sync frontmatter metadata and curated registry into `$CRSI_HOME/.crsi/external_skills.db`."""
    db_path = resolve_external_db_path(home_dir)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    use_fts5 = sqlite_supports_fts5() if _use_fts5 is None else bool(_use_fts5 and sqlite_supports_fts5())
    roots = discover_external_skill_roots(project_dir=project_dir, home_dir=home_dir, extra_roots=extra_roots)
    skill_files = _discover_skill_files(roots)
    reg_entries = load_external_registry(home_dir=home_dir, include_seed=include_seed_registry) if include_registry else []
    parsed_count = reused_count = removed_count = 0
    with file_lock(db_path.with_name(EXTERNAL_DB_LOCK_NAME)):
        con = sqlite3.connect(str(db_path))
        try:
            if force_rebuild:
                for tbl in ("skills_fts", "skills", "meta"):
                    con.execute(f"DROP TABLE IF EXISTS {tbl}")
            _init_db(con, use_fts5)
            existing = {r[0]: (r[1], r[2], r[3]) for r in con.execute("SELECT id, location, mtime_ns, size_bytes FROM skills")}
            active_ids: set[str] = set()
            for source_label, fpath in skill_files:
                try:
                    st = fpath.stat()
                except OSError:
                    continue
                loc_str = str(fpath)
                sid = "local:" + hashlib.sha256(loc_str.encode("utf-8", errors="replace")).hexdigest()[:12]
                if existing.get(sid) == (loc_str, st.st_mtime_ns, st.st_size):
                    active_ids.add(sid)
                    reused_count += 1
                    continue
                fm = read_skill_frontmatter(fpath)
                if fm is None:
                    continue
                active_ids.add(sid)
                parsed_count += 1
                _upsert_skill(con, use_fts5, sid, fm["name"], source_label, loc_str, fm["description"], fm["tags"], fm["triggers"], st.st_mtime_ns, st.st_size)
            for entry in reg_entries:
                sid = entry["id"]
                sig = int(hashlib.sha256(json.dumps(entry, sort_keys=True).encode("utf-8")).hexdigest()[:12], 16)
                active_ids.add(sid)
                if existing.get(sid) == (entry["location"], sig, len(entry["description"])):
                    reused_count += 1
                    continue
                parsed_count += 1
                _upsert_skill(con, use_fts5, sid, entry["name"], entry["source"], entry["location"], entry["description"], entry["tags"], entry["triggers"], sig, len(entry["description"]))
            for sid in sorted(set(existing.keys()) - active_ids):
                con.execute("DELETE FROM skills WHERE id = ?", (sid,))
                if use_fts5:
                    con.execute("DELETE FROM skills_fts WHERE id = ?", (sid,))
                removed_count += 1
            con.commit()
            total = int(con.execute("SELECT COUNT(*) FROM skills").fetchone()[0])
        finally:
            con.close()

    return {"db_path": str(db_path), "engine": "fts5" if use_fts5 else "python_fallback",
            "roots": [str(r) for _, r in roots], "indexed": total,
            "parsed": parsed_count, "reused": reused_count, "removed": removed_count}


def _row_to_pointer(row: tuple[Any, ...], score: float) -> dict[str, Any]:
    try:
        loaded = json.loads(row[5] or "[]")
        tags = [str(t) for t in loaded] if isinstance(loaded, list) else []
    except json.JSONDecodeError:
        tags = []
    return {"id": str(row[0]), "name": str(row[1]), "source": str(row[2]), "location": str(row[3]),
            "score": round(float(score), 4), "one_line_desc": str(row[4]), "tags": tags}


def _search_python_fallback(con: sqlite3.Connection, tokens: list[str], k: int) -> list[dict[str, Any]]:
    rows = con.execute("SELECT id, name, source, location, one_line_desc, tags, triggers FROM skills").fetchall()
    if not rows or not tokens:
        return []
    n_docs, df, doc_fields = len(rows), {t: 0 for t in tokens}, []
    for row in rows:
        fields = {"name": _tokenize(row[1]), "desc": _tokenize(row[4]), "tags": _tokenize(row[5]), "triggers": _tokenize(row[6])}
        all_toks = set(fields["name"]) | set(fields["desc"]) | set(fields["tags"]) | set(fields["triggers"])
        for t in tokens:
            if any(dt.startswith(t) or t in dt for dt in all_toks):
                df[t] += 1
        doc_fields.append((row, fields))

    weights = {"name": 3.0, "tags": 2.5, "triggers": 2.5, "desc": 1.8}
    scored = []
    for row, fields in doc_fields:
        score = 0.0
        for t in tokens:
            idf = math.log(1.0 + (n_docs - df[t] + 0.5) / (df[t] + 0.5))
            for fname, w in weights.items():
                ftoks = fields[fname]
                score += (w * idf) if t in ftoks else (0.6 * w * idf if any(dt.startswith(t) for dt in ftoks) else 0.0)
        if score > 0.0:
            scored.append((score, str(row[0]), _row_to_pointer(row, score)))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [item[2] for item in scored[:k]]


def search_external_skills(
    query: str, k: int = 3, *, project_dir: str | Path | None = None, home_dir: str | Path | None = None,
    extra_roots: Sequence[str | Path] | None = None, include_registry: bool = True,
    include_seed_registry: bool = True, force_rebuild: bool = False, _use_fts5: bool | None = None,
) -> list[dict[str, Any]]:
    """Return top-`k` reference-only external skill pointers matching `query` (zero body indexing)."""
    limit, tokens = max(1, min(int(k), 25)), _tokenize(query)
    if not tokens:
        return []
    sync_info = sync_external_skills_index(
        project_dir=project_dir, home_dir=home_dir, extra_roots=extra_roots,
        include_registry=include_registry, include_seed_registry=include_seed_registry,
        force_rebuild=force_rebuild, _use_fts5=_use_fts5,
    )
    con = sqlite3.connect(str(resolve_external_db_path(home_dir)))
    try:
        if sync_info["engine"] == "fts5":
            fts_query = " OR ".join(f'"{tok}"*' for tok in tokens[:12])
            try:
                rows = con.execute(
                    "SELECT s.id, s.name, s.source, s.location, s.one_line_desc, s.tags, s.triggers, "
                    "-bm25(skills_fts, 3.0, 2.0, 2.5, 2.5, 0.5) AS rank_score "
                    "FROM skills_fts JOIN skills s ON s.id = skills_fts.id "
                    "WHERE skills_fts MATCH ? ORDER BY rank_score DESC, s.id ASC LIMIT ?",
                    (fts_query, limit),
                ).fetchall()
                if rows:
                    return [_row_to_pointer(r[:7], max(0.0001, float(r[7]))) for r in rows]
            except sqlite3.OperationalError:
                pass
        return _search_python_fallback(con, tokens, limit)
    finally:
        con.close()


def list_external_skills(
    *, project_dir: str | Path | None = None, home_dir: str | Path | None = None,
    extra_roots: Sequence[str | Path] | None = None, include_registry: bool = True,
    include_seed_registry: bool = True, limit: int = 50,
) -> list[dict[str, Any]]:
    """List indexed external skill pointers (metadata-only, sorted by source and name)."""
    sync_external_skills_index(
        project_dir=project_dir, home_dir=home_dir, extra_roots=extra_roots,
        include_registry=include_registry, include_seed_registry=include_seed_registry,
    )
    con = sqlite3.connect(str(resolve_external_db_path(home_dir)))
    try:
        rows = con.execute(
            "SELECT id, name, source, location, one_line_desc, tags, triggers FROM skills ORDER BY source ASC, name ASC, id ASC LIMIT ?",
            (max(1, min(int(limit), 200)),),
        ).fetchall()
        return [_row_to_pointer(r, 1.0) for r in rows]
    finally:
        con.close()
