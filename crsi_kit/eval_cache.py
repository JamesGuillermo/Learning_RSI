"""Opt-in content-hash evaluator result cache for deterministic local CRSI cycles.

Cache keys hash the exact evaluator command, Python version/platform, every tracked
workspace file's streaming SHA-256 content hash (unconditional for all Class A safety-critical
files regardless of size; > 20 MiB Class B non-critical binaries use explicitly tagged
`stat_unverified` fingerprints), evaluator script hashes, and optional `extra_inputs`.

Contract: Only enable `--cache-eval` for deterministic local evaluators whose results depend
solely on workspace files and the fingerprinted runtime. Do NOT enable `--cache-eval` for
evaluators that query live external databases, APIs, or uncontrolled environment state.
Timed-out runs (exit_code=124) are never cached.
"""

from __future__ import annotations

from datetime import datetime
import hashlib
import json
from pathlib import Path
import sys
from typing import Any

from crsi_kit.sim_store import atomic_write_text, file_lock

EVAL_CACHE_FILENAME = ".crsi_eval_cache.json"
EVAL_CACHE_LOCK_FILENAME = ".crsi_eval_cache.lock"
EVAL_CACHE_SIDE_FILES = (EVAL_CACHE_FILENAME, EVAL_CACHE_LOCK_FILENAME)
EVAL_CACHE_SCHEMA_VERSION = "3"
EVAL_CACHE_MAX_ENTRIES = 200
MAX_CACHED_OUTPUT_CHARS = 4096


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def cache_path_for(project_dir: str | Path) -> Path:
    return Path(project_dir).resolve() / EVAL_CACHE_FILENAME


def compute_eval_cache_key(
    eval_cmd: str,
    manifest: dict[str, Any],
    evaluator_hashes: dict[str, str] | None = None,
    *,
    extra_inputs: dict[str, Any] | None = None,
) -> str:
    """Compute a deterministic SHA-256 key over command, runtime, workspace hashes, and evaluator hashes.

    Contract: opt-in `--cache-eval` is intended strictly for deterministic local evaluators whose
    outputs depend only on workspace files, evaluator scripts, Python runtime, and optional `extra_inputs`.
    """
    runtime_fp = {
        "python": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        "platform": sys.platform,
    }
    payload = {
        "schema": EVAL_CACHE_SCHEMA_VERSION,
        "eval_cmd": str(eval_cmd).strip(),
        "runtime": runtime_fp,
        "manifest": sorted(manifest.items()),
        "evaluator_hashes": sorted((evaluator_hashes or {}).items()),
        "extra_inputs": sorted((extra_inputs or {}).items()),
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _empty_store() -> dict[str, Any]:
    return {
        "schema_version": EVAL_CACHE_SCHEMA_VERSION,
        "updated_at": _now_iso(),
        "entries": {},
    }


def _load_store(path: Path) -> dict[str, Any]:
    if not path.exists():
        return _empty_store()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("entries"), dict):
            return _empty_store()
        if data.get("schema_version") != EVAL_CACHE_SCHEMA_VERSION:
            return _empty_store()
        return data
    except (OSError, json.JSONDecodeError):
        return _empty_store()


def _save_store(path: Path, store: dict[str, Any]) -> None:
    store["updated_at"] = _now_iso()
    atomic_write_text(path, json.dumps(store, indent=2, ensure_ascii=False) + "\n")


def get_cached_eval(
    project_dir: str | Path,
    cache_key: str,
) -> dict[str, Any] | None:
    """Fetch a cached evaluation payload by content-hash key, or None on miss."""
    path = cache_path_for(project_dir)
    if not path.exists():
        return None
    lock_path = path.with_name(EVAL_CACHE_LOCK_FILENAME)
    try:
        with file_lock(lock_path, timeout=3.0):
            store = _load_store(path)
            entries: dict[str, Any] = store["entries"]
            item = entries.get(cache_key)
            if not isinstance(item, dict):
                return None
            # Refresh LRU order and hit counter
            item["hits"] = int(item.get("hits", 0)) + 1
            item["last_hit_at"] = _now_iso()
            entries.pop(cache_key, None)
            entries[cache_key] = item
            _save_store(path, store)
            return dict(item)
    except (OSError, PermissionError, TimeoutError):
        return None


def put_cached_eval(
    project_dir: str | Path,
    cache_key: str,
    *,
    eval_cmd: str,
    score: float,
    exit_code: int,
    summary: str,
    stdout: str = "",
    stderr: str = "",
    blocking_failures: list[str] | None = None,
    failure_signatures: list[str] | None = None,
    duration_ms: int | None = None,
    max_entries: int = EVAL_CACHE_MAX_ENTRIES,
) -> bool:
    """Persist an evaluation result under cache_key (never caches timeouts)."""
    if int(exit_code) == 124:
        return False
    path = cache_path_for(project_dir)
    lock_path = path.with_name(EVAL_CACHE_LOCK_FILENAME)
    record = {
        "eval_cmd": str(eval_cmd).strip(),
        "score": float(score),
        "exit_code": int(exit_code),
        "summary": str(summary),
        "stdout": str(stdout)[-MAX_CACHED_OUTPUT_CHARS:],
        "stderr": str(stderr)[-MAX_CACHED_OUTPUT_CHARS:],
        "blocking_failures": list(blocking_failures or []),
        "failure_signatures": list(failure_signatures or []),
        "duration_ms": duration_ms,
        "cached_at": _now_iso(),
        "last_hit_at": None,
        "hits": 0,
    }
    try:
        with file_lock(lock_path, timeout=3.0):
            store = _load_store(path)
            entries: dict[str, Any] = store["entries"]
            entries.pop(cache_key, None)
            entries[cache_key] = record
            cap = max(1, int(max_entries))
            while len(entries) > cap:
                oldest_key = next(iter(entries))
                entries.pop(oldest_key, None)
            _save_store(path, store)
            return True
    except (OSError, PermissionError, TimeoutError):
        return False


def cache_stats(project_dir: str | Path) -> dict[str, Any]:
    """Return summary stats for the local content-hash eval cache."""
    path = cache_path_for(project_dir)
    if not path.exists():
        return {
            "exists": False,
            "path": str(path),
            "entries": 0,
            "total_hits": 0,
            "size_bytes": 0,
        }
    store = _load_store(path)
    entries: dict[str, Any] = store.get("entries") or {}
    total_hits = sum(int(v.get("hits", 0)) for v in entries.values() if isinstance(v, dict))
    try:
        size_bytes = int(path.stat().st_size)
    except OSError:
        size_bytes = 0
    return {
        "exists": True,
        "path": str(path),
        "entries": len(entries),
        "total_hits": total_hits,
        "size_bytes": size_bytes,
        "updated_at": store.get("updated_at"),
    }


def clear_eval_cache(project_dir: str | Path) -> dict[str, Any]:
    """Delete the local content-hash eval cache file."""
    path = cache_path_for(project_dir)
    lock_path = path.with_name(EVAL_CACHE_LOCK_FILENAME)
    removed = False
    if path.exists():
        path.unlink(missing_ok=True)
        removed = True
    lock_path.unlink(missing_ok=True)
    return {"cleared": removed, "path": str(path)}
