"""Deterministic, read-only repository context ranker for crsi-kit (Plan 7.2).

100% Python 3.11+ stdlib (<450 lines, zero external dependencies):
- Bounded repository traversal excluding vendor/generated/quarantined directories
- Reuses stdlib AST static import/SCC helpers from crsi_kit.arch_graph
- Cycle-safe forward (static imports) and reverse (static callers) BFS
- Direct test discovery, config file linkage, and exact symbol definition matching
- Explicit AST detection of dynamic/untraced dependency risk signals
- Explainable additive scoring, stable deterministic tie-breaking, and estimated-only budgets
"""

from __future__ import annotations

import ast
import math
import os
import re
from collections import deque
from pathlib import Path
from typing import Any

from crsi_kit.arch_graph import (
    EXCLUDED_DIR_NAMES as _ARCH_EXCLUDED_DIR_NAMES,
    EXCLUDED_REL_PREFIXES as _ARCH_EXCLUDED_REL_PREFIXES,
    _collect_raw_imports,
    _find_sccs,
    _module_name_for,
    _resolve_imports,
)

SCHEMA_ID = "crsi.repository_context.v1"
SCHEMA_VERSION = "1.0"
ESTIMATION_METHOD = "ceil(bytes / 4)"

EXCLUDED_DIR_NAMES: frozenset[str] = _ARCH_EXCLUDED_DIR_NAMES | frozenset({"vendor"})
EXCLUDED_REL_PREFIXES: tuple[str, ...] = tuple(_ARCH_EXCLUDED_REL_PREFIXES)
CONFIG_EXTENSIONS: frozenset[str] = frozenset({".json", ".toml", ".ini", ".cfg", ".yaml", ".yml"})

WEIGHTS: dict[str, int] = {
    "direct_target": 100,
    "static_import_hop1": 50,
    "direct_test_import": 45,
    "config_direct_ref": 45,
    "static_caller_hop1": 40,
    "config_dep_ref": 35,
    "package_reexport_caller": 25,
    "direct_test_name_match": 25,
    "symbol_definition_match": 20,
    "static_import_hop2": 20,
    "static_caller_hop2": 15,
    "query_token_match": 5,
}
MAX_SYMBOL_MATCH_BONUS = 40
MAX_QUERY_TOKEN_BONUS = 15

_TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}")
_STOPWORDS: frozenset[str] = frozenset({
    "the", "and", "for", "with", "from", "that", "this", "into", "when",
    "fix", "bug", "update", "change", "add", "debug", "error", "handling",
    "order", "file", "files", "code", "test", "tests",
})
_DYNAMIC_CALL_MAP: dict[str, str] = {
    "importlib.import_module": "importlib.import_module",
    "importlib.util.spec_from_file_location": "importlib.util.spec_from_file_location",
    "pkgutil.iter_modules": "pkgutil.iter_modules",
    "pkgutil.walk_packages": "pkgutil.walk_packages",
    "builtins.__import__": "__import__",
    "__import__": "__import__",
    "builtins.getattr": "getattr",
    "getattr": "getattr",
}


def is_excluded_rel(rel_posix: str) -> bool:
    """Return True if a POSIX relative path falls under an excluded/quarantined directory."""
    parts = [p for p in rel_posix.split("/") if p]
    return any(p in EXCLUDED_DIR_NAMES for p in parts) or any(
        rel_posix == pref or rel_posix.startswith(pref + "/") for pref in EXCLUDED_REL_PREFIXES
    )


def _normalize_rel(rel_path: str) -> str:
    return rel_path.replace("\\", "/").lstrip("./")


def _is_test_file(rel_posix: str) -> bool:
    parts = rel_posix.split("/")
    name = parts[-1]
    return name.endswith(".py") and ("tests" in parts[:-1] or name.startswith("test_") or name.endswith("_test.py"))


def _estimate_tokens(byte_count: int) -> int:
    return math.ceil(max(0, int(byte_count)) / 4)


def _tokenize_query(query: str) -> list[str]:
    seen: set[str] = set()
    return [
        low for tok in _TOKEN_RE.findall(query or "")
        if (low := tok.lower()) not in _STOPWORDS and not (low in seen or seen.add(low))
    ]


def _scan_repository_files(
    root: Path, *, max_files: int, max_file_bytes: int
) -> tuple[list[tuple[str, Path, int]], dict[str, Any]]:
    """Deterministically walk root with directory pruning and file-count bounds."""
    files: list[tuple[str, Path, int]] = []
    excluded_dir_count = excluded_file_count = oversized_count = 0
    truncated = False

    for dirpath, dirnames, filenames in os.walk(root):
        cur = Path(dirpath)
        kept_dirs: list[str] = []
        for d in sorted(dirnames):
            if is_excluded_rel((cur / d).relative_to(root).as_posix()):
                excluded_dir_count += 1
            else:
                kept_dirs.append(d)
        dirnames[:] = kept_dirs

        for fname in sorted(filenames):
            fpath = cur / fname
            rel_f = fpath.relative_to(root).as_posix()
            if is_excluded_rel(rel_f):
                excluded_file_count += 1
                continue
            if len(files) >= max_files:
                truncated = True
                break
            try:
                size = int(fpath.stat().st_size)
            except OSError:
                continue
            if size > max_file_bytes:
                oversized_count += 1
            files.append((rel_f, fpath, size))
        if truncated:
            break

    return files, {
        "scanned_file_count": len(files),
        "excluded_dir_count": excluded_dir_count,
        "excluded_file_count": excluded_file_count,
        "oversized_file_count": oversized_count,
        "truncated": truncated,
        "max_files": max_files,
        "max_file_bytes": max_file_bytes,
    }


def _call_dotted_name(func: ast.expr) -> str:
    parts: list[str] = []
    cur: ast.expr = func
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if not isinstance(cur, ast.Name):
        return ""
    parts.append(cur.id)
    return ".".join(reversed(parts))


def _analyze_python_ast(fpath: Path, rel_posix: str, file_size: int, max_file_bytes: int) -> dict[str, Any]:
    """Parse one Python file safely and extract imports, defined symbols, strings, and dynamic signals."""
    empty = {"raw_imports": [], "defined_symbols": set(), "string_literals": set(), "dynamic_signals": [], "parse_error": None}
    if file_size > max_file_bytes:
        empty["parse_error"] = f"Skipped AST parse: file exceeds {max_file_bytes} bytes"
        return empty
    try:
        tree = ast.parse(fpath.read_text(encoding="utf-8", errors="replace"), filename=rel_posix)
    except (OSError, SyntaxError) as exc:
        empty["parse_error"] = str(exc)
        return empty

    defined_symbols: set[str] = set()
    string_literals: set[str] = set()
    import_aliases: dict[str, str] = {}
    calls: list[ast.Call] = []

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            defined_symbols.add(node.name)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if 0 < len(val := node.value.strip()) <= 200:
                string_literals.add(val)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                import_aliases[alias.asname or alias.name] = alias.name
        elif isinstance(node, ast.ImportFrom) and node.module:
            for alias in node.names:
                import_aliases[alias.asname or alias.name] = f"{node.module}.{alias.name}"
        elif isinstance(node, ast.Call):
            calls.append(node)

    dynamic_signals: list[dict[str, Any]] = []
    for node in calls:
        dotted = _call_dotted_name(node.func)
        if not dotted:
            continue
        head, *rest = dotted.split(".")
        resolved = ".".join([import_aliases.get(head, head), *rest]) if rest else import_aliases.get(head, head)
        mechanism = _DYNAMIC_CALL_MAP.get(resolved) or _DYNAMIC_CALL_MAP.get(dotted)
        if mechanism:
            lineno = int(getattr(node, "lineno", 0) or 0)
            dynamic_signals.append({
                "rel_path": rel_posix,
                "line": lineno,
                "mechanism": mechanism,
                "detail": f"AST call `{dotted}(...)` in {rel_posix}:{lineno}",
            })

    dynamic_signals.sort(key=lambda s: (s["rel_path"], s["line"], s["mechanism"]))
    return {
        "raw_imports": _collect_raw_imports(tree),
        "defined_symbols": defined_symbols,
        "string_literals": string_literals,
        "dynamic_signals": dynamic_signals,
        "parse_error": None,
    }


def _bfs_hops(seeds: list[str], adjacency: dict[str, list[str]], max_depth: int) -> dict[str, int]:
    """Cycle-safe BFS returning shortest hop distance (1..max_depth) from seeds."""
    visited: set[str] = set(seeds)
    distances: dict[str, int] = {}
    queue: deque[tuple[str, int]] = deque((s, 0) for s in sorted(seeds))
    while queue:
        cur, depth = queue.popleft()
        if depth >= max_depth:
            continue
        for nxt in adjacency.get(cur, ()):
            if nxt not in visited:
                visited.add(nxt)
                distances[nxt] = depth + 1
                queue.append((nxt, depth + 1))
    return distances


def _file_references_config(string_literals: set[str], config_rel: str) -> bool:
    """Return True if a Python file's string literals reference config_rel or its filename."""
    norm_cfg = _normalize_rel(config_rel)
    fname = Path(norm_cfg).name
    parent_parts = [p for p in Path(norm_cfg).parent.parts if p and p != "."]
    norm_lits = {lit.replace("\\", "/") for lit in string_literals}
    if any(lit == norm_cfg or lit.endswith("/" + norm_cfg) for lit in norm_lits):
        return True
    if any(lit == fname or lit.endswith("/" + fname) for lit in norm_lits):
        if not parent_parts:
            return True
        return all(any(part == lit or f"/{part}" in lit or f"{part}/" in lit for lit in norm_lits) for part in parent_parts)
    return False


def rank_repository_context(
    project_dir: str | Path,
    *,
    query: str = "",
    target_files: list[str] | tuple[str, ...] | None = None,
    target_symbols: list[str] | tuple[str, ...] | None = None,
    top_k: int | None = None,
    max_depth: int = 2,
    max_files: int = 2000,
    max_file_bytes: int = 512_000,
) -> dict[str, Any]:
    """Deterministically rank repository files for a task without mutating disk state."""
    root = Path(project_dir).resolve()
    scanned, scan_meta = _scan_repository_files(
        root, max_files=max(1, int(max_files)), max_file_bytes=max(1024, int(max_file_bytes))
    )
    size_by_rel = {rel: sz for rel, _, sz in scanned}
    all_rels = [rel for rel, _, _ in scanned]
    all_rel_set = set(all_rels)

    norm_targets = sorted({_normalize_rel(t) for t in (target_files or ()) if _normalize_rel(t) in all_rel_set})
    missing_targets = sorted({_normalize_rel(t) for t in (target_files or ()) if _normalize_rel(t) not in all_rel_set})
    norm_symbols = sorted({s.strip() for s in (target_symbols or ()) if s and s.strip()})
    query_tokens = _tokenize_query(query)

    py_entries: list[tuple[str, str, Path, int]] = []
    rel_to_mod: dict[str, str] = {}
    mod_to_rel: dict[str, str] = {}
    for rel, fpath, sz in scanned:
        if rel.endswith(".py"):
            mod_id = _module_name_for(root, fpath)
            py_entries.append((mod_id, rel, fpath, sz))
            rel_to_mod[rel] = mod_id
            mod_to_rel[mod_id] = rel

    known_mods = set(mod_to_rel.keys())
    py_analysis: dict[str, dict[str, Any]] = {}
    adj_imports: dict[str, list[str]] = {m: [] for m in known_mods}
    adj_callers: dict[str, list[str]] = {m: [] for m in known_mods}

    for mod_id, rel, fpath, sz in py_entries:
        info = _analyze_python_ast(fpath, rel, sz, max_file_bytes)
        py_analysis[rel] = info
        deps = _resolve_imports(info["raw_imports"], mod_id, fpath.name == "__init__.py", known_mods)
        adj_imports[mod_id] = deps
        for dep in deps:
            adj_callers[dep].append(mod_id)
    for m in known_mods:
        adj_callers[m] = sorted(set(adj_callers[m]))

    circular_groups = _find_sccs(sorted(known_mods), adj_imports)
    target_mods = [rel_to_mod[t] for t in norm_targets if t in rel_to_mod]
    depth_cap = max(1, int(max_depth))
    forward_rel_hops = {mod_to_rel[m]: d for m, d in _bfs_hops(target_mods, adj_imports, depth_cap).items() if m in mod_to_rel}
    reverse_rel_hops = {mod_to_rel[m]: d for m, d in _bfs_hops(target_mods, adj_callers, depth_cap).items() if m in mod_to_rel}
    target_stems = {Path(t).stem for t in norm_targets if t.endswith(".py")}

    hop1_import_rels = sorted(r for r, d in forward_rel_hops.items() if d == 1)
    config_direct_refs: dict[str, list[str]] = {}
    config_dep_refs: dict[str, list[str]] = {}
    for cfg in (rel for rel in all_rels if Path(rel).suffix.lower() in CONFIG_EXTENSIONS):
        if direct := [t for t in norm_targets if t in py_analysis and _file_references_config(py_analysis[t]["string_literals"], cfg)]:
            config_direct_refs[cfg] = direct
        if dep_h := [dep for dep in hop1_import_rels if dep in py_analysis and _file_references_config(py_analysis[dep]["string_literals"], cfg)]:
            config_dep_refs[cfg] = dep_h

    scored_rows: list[dict[str, Any]] = []
    for rel in all_rels:
        reasons: list[dict[str, Any]] = []
        hop: int | None = None
        is_target, is_test = rel in norm_targets, _is_test_file(rel)

        def _add(code: str, detail: str, weight: int | None = None, candidate_hop: int | None = None) -> None:
            nonlocal hop
            reasons.append({"code": code, "weight": WEIGHTS[code] if weight is None else weight, "detail": detail})
            if candidate_hop is not None:
                hop = candidate_hop if hop is None else min(hop, candidate_hop)

        if is_target:
            _add("direct_target", "Explicitly listed in target_files", candidate_hop=0)
        if (f_hop := forward_rel_hops.get(rel)) == 1:
            _add("static_import_hop1", "Directly imported by a target module", candidate_hop=1)
        elif f_hop is not None and f_hop >= 2:
            _add("static_import_hop2", f"Static import at hop {f_hop} from target", candidate_hop=f_hop)

        if (r_hop := reverse_rel_hops.get(rel)) == 1:
            if is_test:
                _add("direct_test_import", "Test module statically importing a target module", candidate_hop=1)
            elif Path(rel).name == "__init__.py":
                _add("package_reexport_caller", "Package __init__.py re-exporting a target module", candidate_hop=1)
            else:
                _add("static_caller_hop1", "Directly imports a target module (blast radius)", candidate_hop=1)
        elif r_hop is not None and r_hop >= 2:
            _add("static_caller_hop2", f"Upstream caller at hop {r_hop}", candidate_hop=r_hop)

        if is_test and not is_target:
            stem = Path(rel).stem
            if matched_stems := sorted(ts for ts in target_stems if stem in (f"test_{ts}", f"{ts}_test")):
                _add("direct_test_name_match", f"Test filename matches target stem ({', '.join(matched_stems)})", candidate_hop=1)

        if rel in config_direct_refs:
            _add("config_direct_ref", f"Config referenced by target ({', '.join(config_direct_refs[rel])})", candidate_hop=1)
        elif rel in config_dep_refs:
            _add("config_dep_ref", f"Config referenced by static import ({', '.join(config_dep_refs[rel])})", candidate_hop=2)

        if rel in py_analysis and norm_symbols:
            if matched_syms := sorted(sym for sym in norm_symbols if sym in py_analysis[rel]["defined_symbols"]):
                _add("symbol_definition_match", f"Defines target symbol(s): {', '.join(matched_syms)}", weight=min(MAX_SYMBOL_MATCH_BONUS, len(matched_syms) * WEIGHTS["symbol_definition_match"]))

        if query_tokens:
            stem_low = Path(rel).stem.lower()
            defs_low = {s.lower() for s in py_analysis[rel]["defined_symbols"]} if rel in py_analysis else set()
            if matched_toks := sorted(tok for tok in query_tokens if tok == stem_low or tok in defs_low):
                _add("query_token_match", f"Matches query identifier(s): {', '.join(matched_toks)}", weight=min(MAX_QUERY_TOKEN_BONUS, len(matched_toks) * WEIGHTS["query_token_match"]))

        if (score := sum(int(r["weight"]) for r in reasons)) <= 0:
            continue
        fbytes = size_by_rel[rel]
        scored_rows.append({
            "rel_path": rel,
            "score": score,
            "hop_distance": hop,
            "bytes": fbytes,
            "estimated_tokens": _estimate_tokens(fbytes),
            "reasons": reasons,
        })

    scored_rows.sort(key=lambda r: (-int(r["score"]), 999 if r["hop_distance"] is None else int(r["hop_distance"]), str(r["rel_path"])))
    selected = scored_rows[: max(1, int(top_k))] if top_k is not None else scored_rows

    risk_scope = sorted(set(norm_targets) | set(forward_rel_hops.keys())) if norm_targets else [r["rel_path"] for r in selected if r["rel_path"] in py_analysis]
    dynamic_signals = sorted(
        (sig for rel in risk_scope if rel in py_analysis for sig in py_analysis[rel]["dynamic_signals"]),
        key=lambda s: (s["rel_path"], s["line"], s["mechanism"]),
    )

    return {
        "schema": SCHEMA_ID,
        "schema_version": SCHEMA_VERSION,
        "project_name": root.name,
        "query": query,
        "target_files": norm_targets,
        "missing_target_files": missing_targets,
        "target_symbols": norm_symbols,
        "ranked_files": selected,
        "all_ranked_count": len(scored_rows),
        "budget": {
            "selected_file_count": len(selected),
            "estimated_bytes": sum(int(r["bytes"]) for r in selected),
            "estimated_tokens": sum(int(r["estimated_tokens"]) for r in selected),
            "actual_tokens": None,
            "estimation_method": ESTIMATION_METHOD,
        },
        "dynamic_risk": bool(dynamic_signals),
        "dynamic_risk_mechanisms": sorted({s["mechanism"] for s in dynamic_signals}),
        "dynamic_risk_signals": dynamic_signals,
        "circular_groups": circular_groups,
        "scan_summary": scan_meta,
    }
