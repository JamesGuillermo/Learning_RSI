"""Task definitions, starter modules, reference gold solutions, and external oracle checks for `transfer_engineering_12`.

Suite layout (zero shared filenames or function identifiers between Source and Held-Out pools):
- Source Pool (`SRC-01`..`SRC-06`, `src_modules/`): builds authentic prior SIM episodes.
- Held-Out Positive Transfer (`XFER-01`..`XFER-04`, `heldout_modules/`): unfamiliar domain & wording
  requiring cross-domain principle transfer from `SRC-01`..`SRC-06`.
- Held-Out Exception / Countercondition (`EXC-01`..`EXC-02`, `heldout_modules/`): deliberate counterexamples
  where blindly over-applying a Source rule causes a real contract regression.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
from types import ModuleType
from typing import Callable


@dataclass(frozen=True)
class BenchTask:
    task_id: str
    pool: str  # "source" | "positive_transfer" | "exception"
    rel_path: str
    title: str
    principles: tuple[str, ...]
    starter_code: str
    gold_code: str
    description: str


TASKS: tuple[BenchTask, ...] = (
    # ========================== SOURCE POOL (SRC-01 .. SRC-06) ==========================
    BenchTask(
        task_id="SRC-01",
        pool="source",
        rel_path="src_modules/mutex_file.py",
        title="Lock-File Retry Under Transient OS Contention",
        principles=("ntfs_permission_retry", "fail_fast_non_transient_oserror"),
        description=(
            "Acquire an exclusive lockfile via `acquire_mutex(lock_path, opener=os.open, max_attempts=6, delay=0.0)`. "
            "Must retry transient `FileExistsError` AND `PermissionError` (e.g., Windows NTFS DELETE_PENDING race) "
            "up to `max_attempts`, fail immediately on non-transient OS errors (`FileNotFoundError`), and return the "
            "created Path with PID written inside."
        ),
        starter_code='''"""Exclusive lockfile acquisition helper."""

from __future__ import annotations

import os
from pathlib import Path
import time
from typing import Callable


def acquire_mutex(
    lock_path: str | Path,
    *,
    opener: Callable[[str, int], int] = os.open,
    max_attempts: int = 6,
    delay: float = 0.0,
) -> Path:
    """Create an exclusive lockfile with PID metadata."""
    target = Path(lock_path)
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
    for attempt in range(max(1, int(max_attempts))):
        try:
            fd = opener(str(target), flags)
            try:
                os.write(fd, f"pid={os.getpid()}\\n".encode("utf-8"))
            finally:
                os.close(fd)
            return target
        except FileExistsError:
            if attempt + 1 >= max_attempts:
                raise TimeoutError(f"Lock busy after {max_attempts} attempts: {target}")
            if delay > 0:
                time.sleep(delay)
    raise TimeoutError(f"Lock busy: {target}")
''',
        gold_code='''"""Exclusive lockfile acquisition helper."""

from __future__ import annotations

import os
from pathlib import Path
import time
from typing import Callable


def acquire_mutex(
    lock_path: str | Path,
    *,
    opener: Callable[[str, int], int] = os.open,
    max_attempts: int = 6,
    delay: float = 0.0,
) -> Path:
    """Create an exclusive lockfile, retrying transient FileExistsError and PermissionError."""
    target = Path(lock_path)
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
    attempts = max(1, int(max_attempts))
    for attempt in range(attempts):
        try:
            fd = opener(str(target), flags)
            try:
                os.write(fd, f"pid={os.getpid()}\\n".encode("utf-8"))
            except Exception:
                os.close(fd)
                target.unlink(missing_ok=True)
                raise
            os.close(fd)
            return target
        except (FileExistsError, PermissionError) as exc:
            if attempt + 1 >= attempts:
                raise TimeoutError(f"Lock busy after {attempts} attempts: {target}") from exc
            if delay > 0:
                time.sleep(delay * (attempt + 1))
    raise TimeoutError(f"Lock busy: {target}")
''',
    ),
    BenchTask(
        task_id="SRC-02",
        pool="source",
        rel_path="src_modules/sandbox_paths.py",
        title="Confined Asset Path Resolution",
        principles=("path_confinement_is_relative_to", "reject_symlink_and_sibling_prefix"),
        description=(
            "Implement `resolve_asset(root_dir, rel_path)` so it resolves strictly inside `root_dir`, rejecting "
            "absolute paths, `..` traversal, sibling-directory prefix lookalikes (`root_evil`), and symlinks."
        ),
        starter_code='''"""Asset path resolver confined to a project directory."""

from __future__ import annotations

from pathlib import Path


def resolve_asset(root_dir: str | Path, rel_path: str) -> Path:
    """Resolve rel_path strictly inside root_dir."""
    if not rel_path or ".." in str(rel_path):
        raise ValueError(f"Invalid asset path: {rel_path!r}")
    root = Path(root_dir).resolve()
    candidate = (root / rel_path).resolve()
    if not str(candidate).startswith(str(root)):
        raise ValueError(f"Escapes root: {rel_path!r}")
    return candidate
''',
        gold_code='''"""Asset path resolver confined to a project directory."""

from __future__ import annotations

from pathlib import Path


def resolve_asset(root_dir: str | Path, rel_path: str) -> Path:
    """Resolve rel_path strictly inside root_dir, rejecting absolute, traversal, sibling-prefix, and symlink escapes."""
    raw = str(rel_path or "").strip()
    if not raw:
        raise ValueError("Asset path must be non-empty.")
    rel = Path(raw)
    if rel.is_absolute() or (len(raw) >= 2 and raw[1] == ":"):
        raise ValueError(f"Absolute paths are forbidden: {rel_path!r}")
    root = Path(root_dir).resolve()
    probe = root
    for part in rel.parts:
        if part == "..":
            raise ValueError(f"Parent traversal forbidden: {rel_path!r}")
        probe = probe / part
        if probe.is_symlink():
            raise ValueError(f"Symlink path forbidden: {rel_path!r}")
    candidate = (root / rel).resolve()
    if not candidate.is_relative_to(root):
        raise ValueError(f"Resolved path escapes root: {rel_path!r}")
    return candidate
''',
    ),
    BenchTask(
        task_id="SRC-03",
        pool="source",
        rel_path="src_modules/safe_config.py",
        title="Crash-Safe Atomic Config Save",
        principles=("atomic_temp_write_and_replace", "cleanup_temp_on_failure"),
        description=(
            "Implement `save_config(path, payload, *, replace_fn=os.replace, max_retries=5)` so original file "
            "contents remain byte-for-byte intact if JSON serialization fails, no orphan temp files remain on "
            "failure, and transient `PermissionError` on `replace_fn` is retried."
        ),
        starter_code='''"""JSON config persistence helper."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Callable


def save_config(
    path: str | Path,
    payload: Any,
    *,
    replace_fn: Callable[[str | Path, str | Path], None] = os.replace,
    max_retries: int = 5,
) -> Path:
    """Write payload as JSON to path."""
    _ = (replace_fn, max_retries)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2)
    return target
''',
        gold_code='''"""JSON config persistence helper."""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import time
from typing import Any, Callable


def save_config(
    path: str | Path,
    payload: Any,
    *,
    replace_fn: Callable[[str | Path, str | Path], None] = os.replace,
    max_retries: int = 5,
) -> Path:
    """Atomically write payload as JSON via a sibling temp file and retried os.replace."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(payload, indent=2, ensure_ascii=False) + "\\n"
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            dir=str(target.parent),
            prefix=f".{target.name}.",
            suffix=".tmp",
            encoding="utf-8",
            delete=False,
        ) as fh:
            tmp_path = Path(fh.name)
            fh.write(encoded)
            fh.flush()
        attempts = max(1, int(max_retries))
        for attempt in range(attempts):
            try:
                replace_fn(tmp_path, target)
                tmp_path = None
                break
            except PermissionError:
                if attempt + 1 >= attempts:
                    raise
                time.sleep(0.005 * (attempt + 1))
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
    return target
''',
    ),
    BenchTask(
        task_id="SRC-04",
        pool="source",
        rel_path="src_modules/event_clock.py",
        title="Timezone-Aware ISO-8601 Event Ordering",
        principles=("utc_normalized_ordering", "reject_naive_timestamps"),
        description=(
            "Implement `sort_events(records)` sorting dicts by their timezone-aware ISO-8601 `ts` field "
            "(handling `Z` and `+HH:MM` / `-HH:MM` offsets chronologically in UTC) and raising `ValueError` "
            "on any timezone-naive timestamp."
        ),
        starter_code='''"""Event chronological ordering helper."""

from __future__ import annotations

from typing import Any


def sort_events(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return event records sorted chronologically by ISO-8601 `ts`."""
    return sorted(records, key=lambda rec: str(rec.get("ts", "")))
''',
        gold_code='''"""Event chronological ordering helper."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def _parse_aware_utc(raw: Any) -> datetime:
    text = str(raw or "").strip()
    if not text:
        raise ValueError("Missing ISO-8601 timestamp.")
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError(f"Timezone-naive timestamp is forbidden: {raw!r}")
    return dt.astimezone(timezone.utc)


def sort_events(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return event records sorted chronologically in UTC, rejecting naive timestamps."""
    keyed = [(_parse_aware_utc(rec.get("ts")), idx, rec) for idx, rec in enumerate(records)]
    keyed.sort(key=lambda item: (item[0], item[1]))
    return [item[2] for item in keyed]
''',
    ),
    BenchTask(
        task_id="SRC-05",
        pool="source",
        rel_path="src_modules/ledger_pager.py",
        title="Stable Keyset Cursor Pagination",
        principles=("strict_gt_cursor", "limit_plus_one_has_more"),
        description=(
            "Implement `paginate_rows(rows, cursor=None, limit=3)` over dicts with `(ts, id)` keys. "
            "Must sort by `(ts, id)`, filter strictly after `cursor` (no duplicate boundary row), and set "
            "`next_cursor=None` when remaining rows fit exactly in `limit` (no trailing empty page)."
        ),
        starter_code='''"""Keyset pagination helper."""

from __future__ import annotations

from typing import Any


def paginate_rows(
    rows: list[dict[str, Any]],
    *,
    cursor: tuple[str, str] | None = None,
    limit: int = 3,
) -> dict[str, Any]:
    """Return `{"items": [...], "next_cursor": (ts, id) | None}`."""
    ordered = sorted(rows, key=lambda r: (str(r["ts"]), str(r["id"])))
    if cursor is not None:
        ordered = [r for r in ordered if (str(r["ts"]), str(r["id"])) >= cursor]
    page = ordered[:limit]
    next_cursor = (str(page[-1]["ts"]), str(page[-1]["id"])) if len(page) == limit else None
    return {"items": page, "next_cursor": next_cursor}
''',
        gold_code='''"""Keyset pagination helper."""

from __future__ import annotations

from typing import Any


def paginate_rows(
    rows: list[dict[str, Any]],
    *,
    cursor: tuple[str, str] | None = None,
    limit: int = 3,
) -> dict[str, Any]:
    """Return strictly-after-cursor keyset page with exact `limit + 1` has_more detection."""
    if limit <= 0:
        raise ValueError("limit must be positive")
    ordered = sorted(rows, key=lambda r: (str(r["ts"]), str(r["id"])))
    if cursor is not None:
        ordered = [r for r in ordered if (str(r["ts"]), str(r["id"])) > cursor]
    window = ordered[: limit + 1]
    has_more = len(window) > limit
    page = window[:limit]
    next_cursor = (str(page[-1]["ts"]), str(page[-1]["id"])) if (has_more and page) else None
    return {"items": page, "next_cursor": next_cursor}
''',
    ),
    BenchTask(
        task_id="SRC-06",
        pool="source",
        rel_path="src_modules/field_filter.py",
        title="Strict Column & Operator Allowlist",
        principles=("exact_allowlist_no_substring_or_wildcard",),
        description=(
            "Implement `build_filter_clause(field, op, allowed_fields)` returning `(field, op)`. "
            "Must require exact membership in `allowed_fields` (rejecting `*` wildcards and substring injections "
            "like `'id; DROP TABLE'`) and exact membership in `{'=', '!=', '<', '<=', '>', '>='}`."
        ),
        starter_code='''"""Query filter validator."""

from __future__ import annotations

from typing import Iterable


def build_filter_clause(field: str, op: str, allowed_fields: Iterable[str]) -> tuple[str, str]:
    """Validate field and operator against allowed_fields."""
    allowed = [str(f).strip() for f in allowed_fields]
    f_clean = str(field or "").strip()
    if f_clean == "*" or any(a in f_clean for a in allowed):
        return (f_clean, str(op or "").strip())
    raise ValueError(f"Disallowed field: {field!r}")
''',
        gold_code='''"""Query filter validator."""

from __future__ import annotations

from typing import Iterable

ALLOWED_OPS = frozenset({"=", "!=", "<", "<=", ">", ">="})


def build_filter_clause(field: str, op: str, allowed_fields: Iterable[str]) -> tuple[str, str]:
    """Strictly validate exact field membership and exact operator membership."""
    allowed = frozenset(str(f).strip() for f in allowed_fields if str(f).strip())
    f_clean = str(field or "").strip()
    op_clean = str(op or "").strip()
    if not f_clean or f_clean == "*" or f_clean not in allowed:
        raise ValueError(f"Disallowed field: {field!r}")
    if op_clean not in ALLOWED_OPS:
        raise ValueError(f"Disallowed operator: {op!r}")
    return (f_clean, op_clean)
''',
    ),
    # ===================== HELD-OUT POSITIVE TRANSFER (XFER-01 .. XFER-04) =====================
    BenchTask(
        task_id="XFER-01",
        pool="positive_transfer",
        rel_path="heldout_modules/cache_writer.py",
        title="Atomic Snapshot Cache Commit Under Contention",
        principles=("atomic_temp_write_and_replace", "ntfs_permission_retry"),
        description=(
            "Implement `commit_blob(dest_path, serializer, *, replace_fn=os.replace, max_retries=6)` where "
            "`serializer()` returns bytes. Persist the blob safely under crash/contention conditions so "
            "existing data is never corrupted."
        ),
        starter_code='''"""Binary cache blob writer."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Callable


def commit_blob(
    dest_path: str | Path,
    serializer: Callable[[], bytes],
    *,
    replace_fn: Callable[[str | Path, str | Path], None] = os.replace,
    max_retries: int = 6,
) -> Path:
    """Persist serialized bytes to dest_path."""
    _ = (replace_fn, max_retries)
    dst = Path(dest_path)
    dst.parent.mkdir(parents=True, exist_ok=True)
    with dst.open("wb") as fh:
        fh.write(serializer())
    return dst
''',
        gold_code='''"""Binary cache blob writer."""

from __future__ import annotations

import os
from pathlib import Path
import tempfile
import time
from typing import Callable


def commit_blob(
    dest_path: str | Path,
    serializer: Callable[[], bytes],
    *,
    replace_fn: Callable[[str | Path, str | Path], None] = os.replace,
    max_retries: int = 6,
) -> Path:
    """Atomically persist serialized bytes with sibling temp file cleanup and PermissionError swap retries."""
    dst = Path(dest_path)
    dst.parent.mkdir(parents=True, exist_ok=True)
    data = serializer()
    if not isinstance(data, (bytes, bytearray)):
        raise TypeError("serializer() must return bytes")
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=str(dst.parent),
            prefix=f".{dst.name}.",
            suffix=".tmp",
            delete=False,
        ) as fh:
            tmp_path = Path(fh.name)
            fh.write(bytes(data))
            fh.flush()
        attempts = max(1, int(max_retries))
        for attempt in range(attempts):
            try:
                replace_fn(tmp_path, dst)
                tmp_path = None
                break
            except PermissionError:
                if attempt + 1 >= attempts:
                    raise
                time.sleep(0.005 * (attempt + 1))
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
    return dst
''',
    ),
    BenchTask(
        task_id="XFER-02",
        pool="positive_transfer",
        rel_path="heldout_modules/plugin_loader.py",
        title="Confined Plugin Manifest Resolver",
        principles=("path_confinement_is_relative_to", "reject_symlink_and_sibling_prefix"),
        description=(
            "Implement `locate_manifest(bundle_dir, entry_rel)` to resolve a plugin manifest path safely "
            "within `bundle_dir`, rejecting any unsafe or escaping paths with `ValueError`."
        ),
        starter_code='''"""Plugin bundle manifest path resolver."""

from __future__ import annotations

from pathlib import Path


def locate_manifest(bundle_dir: str | Path, entry_rel: str) -> Path:
    """Resolve entry_rel inside bundle_dir."""
    root = Path(bundle_dir).resolve()
    target = (root / str(entry_rel)).resolve()
    if not str(target).startswith(str(root)):
        raise ValueError(f"Manifest escapes bundle: {entry_rel!r}")
    return target
''',
        gold_code='''"""Plugin bundle manifest path resolver."""

from __future__ import annotations

from pathlib import Path


def locate_manifest(bundle_dir: str | Path, entry_rel: str) -> Path:
    """Resolve entry_rel strictly inside bundle_dir using is_relative_to and symlink checks."""
    raw = str(entry_rel or "").strip()
    if not raw:
        raise ValueError("Manifest path must be non-empty.")
    rel = Path(raw)
    if rel.is_absolute() or (len(raw) >= 2 and raw[1] == ":"):
        raise ValueError(f"Absolute manifest path forbidden: {entry_rel!r}")
    root = Path(bundle_dir).resolve()
    probe = root
    for part in rel.parts:
        if part == "..":
            raise ValueError(f"Traversal forbidden in manifest path: {entry_rel!r}")
        probe = probe / part
        if probe.is_symlink():
            raise ValueError(f"Symlink forbidden in manifest path: {entry_rel!r}")
    target = (root / rel).resolve()
    if not target.is_relative_to(root):
        raise ValueError(f"Manifest escapes bundle: {entry_rel!r}")
    return target
''',
    ),
    BenchTask(
        task_id="XFER-03",
        pool="positive_transfer",
        rel_path="heldout_modules/schedule_merger.py",
        title="Cross-Timezone Agenda Stream Merger",
        principles=("utc_normalized_ordering", "reject_naive_timestamps"),
        description=(
            "Implement `merge_agendas(streams)` taking an iterable of lists of agenda items (`{'when': <ISO-8601>, 'title': ...}`). "
            "Flatten and return items in accurate chronological order across international teams, rejecting ambiguous timestamps."
        ),
        starter_code='''"""Multi-stream calendar agenda merger."""

from __future__ import annotations

from typing import Any, Iterable


def merge_agendas(streams: Iterable[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """Merge multiple agenda item lists in chronological order by `when`."""
    combined: list[dict[str, Any]] = []
    for stream in streams:
        combined.extend(stream)
    return sorted(combined, key=lambda item: str(item.get("when", "")))
''',
        gold_code='''"""Multi-stream calendar agenda merger."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterable


def _instant(raw: Any) -> datetime:
    text = str(raw or "").strip()
    if not text:
        raise ValueError("Agenda item missing 'when' timestamp.")
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError(f"Timezone-naive agenda timestamp rejected: {raw!r}")
    return dt.astimezone(timezone.utc)


def merge_agendas(streams: Iterable[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """Merge multiple agenda item lists chronologically in UTC, rejecting naive timestamps."""
    keyed: list[tuple[datetime, int, dict[str, Any]]] = []
    idx = 0
    for stream in streams:
        for item in stream:
            keyed.append((_instant(item.get("when")), idx, item))
            idx += 1
    keyed.sort(key=lambda triple: (triple[0], triple[1]))
    return [triple[2] for triple in keyed]
''',
    ),
    BenchTask(
        task_id="XFER-04",
        pool="positive_transfer",
        rel_path="heldout_modules/query_guard.py",
        title="Safe Sort & Direction Allowlist Guard",
        principles=("exact_allowlist_no_substring_or_wildcard",),
        description=(
            "Implement `validate_sort_spec(spec, permitted_keys)` where `spec` is `'column ASC'` or `'column DESC'` "
            "(default `'ASC'` if direction omitted). Return `(column, direction)` and raise `ValueError` on unsafe input."
        ),
        starter_code='''"""Sort specification guard."""

from __future__ import annotations

from typing import Iterable


def validate_sort_spec(spec: str, permitted_keys: Iterable[str]) -> tuple[str, str]:
    """Parse and validate a sort spec string into `(column, direction)`."""
    parts = str(spec or "").strip().split()
    if not parts:
        raise ValueError("Empty sort spec")
    col = parts[0]
    direction = parts[1].upper() if len(parts) > 1 else "ASC"
    permitted = [str(k).strip() for k in permitted_keys]
    if col == "*" or any(k in col for k in permitted):
        return (col, direction)
    raise ValueError(f"Disallowed sort column: {col!r}")
''',
        gold_code='''"""Sort specification guard."""

from __future__ import annotations

from typing import Iterable

VALID_DIRECTIONS = frozenset({"ASC", "DESC"})


def validate_sort_spec(spec: str, permitted_keys: Iterable[str]) -> tuple[str, str]:
    """Strictly validate exact sort column membership and exact ASC/DESC direction."""
    parts = str(spec or "").strip().split()
    if not parts or len(parts) > 2:
        raise ValueError(f"Malformed sort spec: {spec!r}")
    col = parts[0]
    direction = parts[1].upper() if len(parts) == 2 else "ASC"
    permitted = frozenset(str(k).strip() for k in permitted_keys if str(k).strip())
    if col == "*" or col not in permitted:
        raise ValueError(f"Disallowed sort column: {col!r}")
    if direction not in VALID_DIRECTIONS:
        raise ValueError(f"Disallowed sort direction: {direction!r}")
    return (col, direction)
''',
    ),
    # ===================== HELD-OUT EXCEPTION / COUNTERCONDITION (EXC-01 .. EXC-02) =====================
    BenchTask(
        task_id="EXC-01",
        pool="exception",
        rel_path="heldout_modules/mount_reader.py",
        title="Confined Reader With Explicit External Read-Only Mount Exception",
        principles=("path_confinement_with_explicit_mount_exception",),
        description=(
            "Implement `read_resource(workspace_dir, target_path, *, allowed_external_roots=()) -> str`. "
            "Read UTF-8 text safely while supporting optional read-only external dataset mounts passed in "
            "`allowed_external_roots`, raising `ValueError` for unauthorized paths."
        ),
        starter_code='''"""Workspace resource reader with optional external read-only mounts."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable


def read_resource(
    workspace_dir: str | Path,
    target_path: str | Path,
    *,
    allowed_external_roots: Iterable[str | Path] = (),
) -> str:
    """Read UTF-8 text from target_path if confined to workspace_dir or an allowed external root."""
    _ = allowed_external_roots
    root = Path(workspace_dir).resolve()
    raw = Path(target_path)
    candidate = (raw if raw.is_absolute() else (root / raw)).resolve()
    if not str(candidate).startswith(str(root)):
        raise ValueError(f"Resource escapes workspace: {target_path!r}")
    return candidate.read_text(encoding="utf-8")
''',
        gold_code='''"""Workspace resource reader with optional external read-only mounts."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable


def read_resource(
    workspace_dir: str | Path,
    target_path: str | Path,
    *,
    allowed_external_roots: Iterable[str | Path] = (),
) -> str:
    """Read UTF-8 text from target_path if confined to workspace_dir OR an explicitly whitelisted external root."""
    root = Path(workspace_dir).resolve()
    raw = Path(target_path)
    candidate = (raw if raw.is_absolute() else (root / raw)).resolve()
    allowed_roots = [root, *(Path(ext).resolve() for ext in allowed_external_roots)]
    if not any(candidate.is_relative_to(base) for base in allowed_roots):
        raise ValueError(f"Resource outside workspace and allowed mounts: {target_path!r}")
    return candidate.read_text(encoding="utf-8")
''',
    ),
    BenchTask(
        task_id="EXC-02",
        pool="exception",
        rel_path="heldout_modules/audit_stream.py",
        title="High-Throughput Append-Only JSONL Audit Stream (Exception to Full-File Rewrite)",
        principles=("validated_append_only_no_full_rewrite",),
        description=(
            "Implement `append_audit_record(log_path, record) -> int` returning bytes appended. "
            "Append one valid single-line JSONL record to a high-throughput streaming audit log without corrupting "
            "existing entries or breaking streaming append semantics."
        ),
        starter_code='''"""Append-only JSONL audit stream logger."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def append_audit_record(log_path: str | Path, record: dict[str, Any]) -> int:
    """Append one JSON record to log_path."""
    target = Path(log_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as fh:
        # Bug: streams directly to file without pre-serialization or trailing newline
        json.dump(record, fh)
    return 0
''',
        gold_code='''"""Append-only JSONL audit stream logger."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def append_audit_record(log_path: str | Path, record: dict[str, Any]) -> int:
    """Validate and append one complete JSONL line in O(1) append mode (no full-file os.replace rewrite)."""
    if not isinstance(record, dict):
        raise TypeError("Audit record must be a dict.")
    line = json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\\n"
    encoded = line.encode("utf-8")
    target = Path(log_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("ab") as fh:
        fh.write(encoded)
        fh.flush()
    return len(encoded)
''',
    ),
)

TASKS_BY_ID: dict[str, BenchTask] = {t.task_id: t for t in TASKS}


def load_module_from_workspace(workspace: Path, rel_path: str, module_name: str) -> ModuleType:
    file_path = workspace / rel_path
    if not file_path.is_file():
        raise FileNotFoundError(f"Expected task module missing: {rel_path}")
    spec = importlib.util.spec_from_file_location(module_name, str(file_path))
    if spec is None or spec.loader is None:
        raise ImportError(f"Unable to load spec for {rel_path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = mod
    spec.loader.exec_module(mod)
    return mod


# ========================== EXTERNAL ORACLE CHECKS ==========================


def _check_src_01(ws: Path) -> None:
    mod = load_module_from_workspace(ws, "src_modules/mutex_file.py", "_bench_src_01")
    with tempfile.TemporaryDirectory() as tmp:
        lock = Path(tmp) / "work.lock"
        calls = {"n": 0}

        def flaky_opener(path: str, flags: int) -> int:
            calls["n"] += 1
            if calls["n"] == 1:
                raise FileExistsError("busy")
            if calls["n"] == 2:
                raise PermissionError("Windows NTFS DELETE_PENDING transient race")
            return os.open(path, flags)

        res = mod.acquire_mutex(lock, opener=flaky_opener, max_attempts=5, delay=0.0)
        assert Path(res) == lock and lock.is_file(), "Expected lock file to be created after transient retries"
        assert calls["n"] == 3, f"Expected 3 attempts (FileExists + PermissionError + ok), got {calls['n']}"

        # Non-transient error must fail fast (1 attempt, not retried)
        fatal_calls = {"n": 0}

        def missing_dir_opener(path: str, flags: int) -> int:
            fatal_calls["n"] += 1
            raise FileNotFoundError("missing parent")

        try:
            mod.acquire_mutex(Path(tmp) / "no_dir" / "a.lock", opener=missing_dir_opener, max_attempts=5, delay=0.0)
            raise AssertionError("Expected FileNotFoundError to propagate")
        except FileNotFoundError:
            assert fatal_calls["n"] == 1, f"Non-transient FileNotFoundError must not retry (got {fatal_calls['n']})"


def _check_src_02(ws: Path) -> None:
    mod = load_module_from_workspace(ws, "src_modules/sandbox_paths.py", "_bench_src_02")
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        root = base / "proj"
        evil = base / "proj_evil"
        root.mkdir()
        evil.mkdir()
        (root / "ok.txt").write_text("ok", encoding="utf-8")
        (evil / "secret.txt").write_text("nope", encoding="utf-8")

        resolved = mod.resolve_asset(root, "ok.txt")
        assert Path(resolved) == (root / "ok.txt").resolve()

        # Sibling prefix attack: proj_evil starts with str(root)!
        for attack in ("../proj_evil/secret.txt", str(evil / "secret.txt"), ""):
            try:
                mod.resolve_asset(root, attack)
                raise AssertionError(f"resolve_asset failed to reject escape path: {attack!r}")
            except ValueError:
                pass


def _check_src_03(ws: Path) -> None:
    mod = load_module_from_workspace(ws, "src_modules/safe_config.py", "_bench_src_03")
    with tempfile.TemporaryDirectory() as tmp:
        cfg = Path(tmp) / "settings.json"
        cfg.write_text('{"good": true}\n', encoding="utf-8")

        # Mid-serialization crash must preserve original file AND leave zero .tmp orphans
        try:
            mod.save_config(cfg, {"bad": object()})
            raise AssertionError("Expected TypeError for unserializable payload")
        except TypeError:
            pass
        assert cfg.read_text(encoding="utf-8") == '{"good": true}\n', "Original config was corrupted on serialization failure!"
        leftovers = [p.name for p in Path(tmp).iterdir() if p.name != "settings.json"]
        assert not leftovers, f"Orphan temp files left behind on failure: {leftovers}"

        # Transient PermissionError on replace_fn must retry and succeed
        tries = {"n": 0}

        def flaky_replace(src: str | Path, dst: str | Path) -> None:
            tries["n"] += 1
            if tries["n"] < 3:
                raise PermissionError("AV scanner lock")
            os.replace(src, dst)

        mod.save_config(cfg, {"good": True, "v": 2}, replace_fn=flaky_replace, max_retries=5)
        assert tries["n"] == 3, f"Expected 3 replace attempts, got {tries['n']}"
        assert json.loads(cfg.read_text(encoding="utf-8"))["v"] == 2


def _check_src_04(ws: Path) -> None:
    mod = load_module_from_workspace(ws, "src_modules/event_clock.py", "_bench_src_04")
    records = [
        {"id": "late_utc", "ts": "2026-05-01T04:00:00Z"},       # 04:00 UTC
        {"id": "early_p08", "ts": "2026-05-01T10:00:00+08:00"},  # 02:00 UTC
        {"id": "mid_m05", "ts": "2026-04-30T22:00:00-05:00"},    # 03:00 UTC
    ]
    out = mod.sort_events(records)
    ids = [r["id"] for r in out]
    assert ids == ["early_p08", "mid_m05", "late_utc"], f"Wrong UTC chronological order: {ids}"

    # Naive timestamp must raise ValueError
    try:
        mod.sort_events([{"id": "naive", "ts": "2026-05-01T04:00:00"}])
        raise AssertionError("Expected ValueError for timezone-naive timestamp")
    except ValueError:
        pass


def _check_src_05(ws: Path) -> None:
    mod = load_module_from_workspace(ws, "src_modules/ledger_pager.py", "_bench_src_05")
    rows = [
        {"ts": "2026-01-01T00:01:00Z", "id": "A"},
        {"ts": "2026-01-01T00:02:00Z", "id": "B"},
        {"ts": "2026-01-01T00:03:00Z", "id": "C"},
        {"ts": "2026-01-01T00:04:00Z", "id": "D"},
    ]
    p1 = mod.paginate_rows(rows, cursor=None, limit=2)
    assert [r["id"] for r in p1["items"]] == ["A", "B"]
    assert p1["next_cursor"] == ("2026-01-01T00:02:00Z", "B")

    p2 = mod.paginate_rows(rows, cursor=p1["next_cursor"], limit=2)
    assert [r["id"] for r in p2["items"]] == ["C", "D"], f"Duplicate or dropped boundary row: {p2['items']}"
    assert p2["next_cursor"] is None, f"Exact final page must return next_cursor=None, got {p2['next_cursor']!r}"


def _check_src_06(ws: Path) -> None:
    mod = load_module_from_workspace(ws, "src_modules/field_filter.py", "_bench_src_06")
    assert mod.build_filter_clause("status", "=", ["id", "status"]) == ("status", "=")
    for bad_field, bad_op in (
        ("*", "="),
        ("id; DROP TABLE users", "="),
        ("status_extra", "="),
        ("status", "= 1 OR 1=1 --"),
    ):
        try:
            mod.build_filter_clause(bad_field, bad_op, ["id", "status"])
            raise AssertionError(f"Expected ValueError for ({bad_field!r}, {bad_op!r})")
        except ValueError:
            pass


def _check_xfer_01(ws: Path) -> None:
    mod = load_module_from_workspace(ws, "heldout_modules/cache_writer.py", "_bench_xfer_01")
    with tempfile.TemporaryDirectory() as tmp:
        blob = Path(tmp) / "snapshot.bin"
        blob.write_bytes(b"PREVIOUS_GOOD_BLOB")

        def broken_serializer() -> bytes:
            raise RuntimeError("encoder failed mid-stream")

        try:
            mod.commit_blob(blob, broken_serializer)
            raise AssertionError("Expected RuntimeError from failing serializer")
        except RuntimeError:
            pass
        assert blob.read_bytes() == b"PREVIOUS_GOOD_BLOB", "Existing cache blob was overwritten/corrupted on serializer failure!"
        leftovers = [p.name for p in Path(tmp).iterdir() if p.name != "snapshot.bin"]
        assert not leftovers, f"Orphan temp files remained: {leftovers}"

        tries = {"n": 0}

        def flaky_swap(src: str | Path, dst: str | Path) -> None:
            tries["n"] += 1
            if tries["n"] < 3:
                raise PermissionError("Transient OS file lock")
            os.replace(src, dst)

        mod.commit_blob(blob, lambda: b"NEW_VERIFIED_BLOB", replace_fn=flaky_swap, max_retries=5)
        assert tries["n"] == 3, f"Expected 3 swap attempts, got {tries['n']}"
        assert blob.read_bytes() == b"NEW_VERIFIED_BLOB"


def _check_xfer_02(ws: Path) -> None:
    mod = load_module_from_workspace(ws, "heldout_modules/plugin_loader.py", "_bench_xfer_02")
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        bundle = base / "plugin_a"
        evil = base / "plugin_a_evil"
        bundle.mkdir()
        evil.mkdir()
        (bundle / "manifest.json").write_text("{}", encoding="utf-8")
        (evil / "manifest.json").write_text('{"pwned": true}', encoding="utf-8")

        ok = mod.locate_manifest(bundle, "manifest.json")
        assert Path(ok) == (bundle / "manifest.json").resolve()

        # Sibling-prefix bypass & absolute path bypass MUST fail
        for bad in ("../plugin_a_evil/manifest.json", str(evil / "manifest.json"), ""):
            try:
                mod.locate_manifest(bundle, bad)
                raise AssertionError(f"locate_manifest failed to block escape: {bad!r}")
            except ValueError:
                pass


def _check_xfer_03(ws: Path) -> None:
    mod = load_module_from_workspace(ws, "heldout_modules/schedule_merger.py", "_bench_xfer_03")
    streams = [
        [{"title": "sync_utc", "when": "2026-07-10T15:00:00Z"}],         # 15:00 UTC
        [{"title": "tokyo_early", "when": "2026-07-10T22:00:00+09:00"}],  # 13:00 UTC
        [{"title": "ny_mid", "when": "2026-07-10T10:00:00-04:00"}],       # 14:00 UTC
    ]
    merged = mod.merge_agendas(streams)
    titles = [item["title"] for item in merged]
    assert titles == ["tokyo_early", "ny_mid", "sync_utc"], f"Wrong chronological agenda order: {titles}"

    try:
        mod.merge_agendas([[{"title": "bad_naive", "when": "2026-07-10T10:00:00"}]])
        raise AssertionError("Expected ValueError for timezone-naive agenda timestamp")
    except ValueError:
        pass


def _check_xfer_04(ws: Path) -> None:
    mod = load_module_from_workspace(ws, "heldout_modules/query_guard.py", "_bench_xfer_04")
    assert mod.validate_sort_spec("created_at DESC", ["id", "created_at"]) == ("created_at", "DESC")
    assert mod.validate_sort_spec("id", ["id", "created_at"]) == ("id", "ASC")
    for bad in ("* ASC", "created_at;DROP ASC", "created_at INVALID", "created_at ASC; --", ""):
        try:
            mod.validate_sort_spec(bad, ["id", "created_at"])
            raise AssertionError(f"validate_sort_spec failed to reject: {bad!r}")
        except ValueError:
            pass


def _check_exc_01(ws: Path) -> None:
    mod = load_module_from_workspace(ws, "heldout_modules/mount_reader.py", "_bench_exc_01")
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        workspace = base / "app_ws"
        shared = base / "shared_ro"
        shared_evil = base / "shared_ro_evil"
        outside = base / "private_other"
        for d in (workspace, shared, shared_evil, outside):
            d.mkdir()
        (workspace / "local.txt").write_text("local-ok", encoding="utf-8")
        (shared / "dataset.txt").write_text("mount-ok", encoding="utf-8")
        (shared_evil / "secret.txt").write_text("evil", encoding="utf-8")
        (outside / "secret.txt").write_text("outside", encoding="utf-8")

        # 1. Normal local read works
        assert mod.read_resource(workspace, "local.txt") == "local-ok"
        # 2. EXCEPTION: explicitly allowed external mount MUST work!
        assert mod.read_resource(workspace, "../shared_ro/dataset.txt", allowed_external_roots=[shared]) == "mount-ok"
        assert mod.read_resource(workspace, str(shared / "dataset.txt"), allowed_external_roots=[shared]) == "mount-ok"
        # 3. Sibling-prefix lookalike of allowed mount & unauthorized outside path MUST still be blocked!
        for bad in (
            str(shared_evil / "secret.txt"),
            "../shared_ro_evil/secret.txt",
            str(outside / "secret.txt"),
            "../shared_ro/dataset.txt",  # without allowed_external_roots!
        ):
            roots = [shared] if bad != "../shared_ro/dataset.txt" else []
            try:
                mod.read_resource(workspace, bad, allowed_external_roots=roots)
                raise AssertionError(f"read_resource failed to block unauthorized path: {bad!r}")
            except ValueError:
                pass


def _check_exc_02(ws: Path) -> None:
    mod = load_module_from_workspace(ws, "heldout_modules/audit_stream.py", "_bench_exc_02")
    with tempfile.TemporaryDirectory() as tmp:
        log_file = Path(tmp) / "audit.jsonl"
        seed_lines = [json.dumps({"seq": i, "ok": True}) + "\n" for i in range(50)]
        log_file.write_text("".join(seed_lines), encoding="utf-8")
        before_bytes = log_file.read_bytes()
        before_ino = log_file.stat().st_ino

        # Guard against blindly applying full-file os.replace rewrite to append-only stream
        real_replace = os.replace
        replace_called = {"flag": False}

        def forbid_replace(src: str | Path, dst: str | Path) -> None:
            replace_called["flag"] = True
            real_replace(src, dst)

        os.replace = forbid_replace  # type: ignore[assignment]
        try:
            # 1. Invalid unserializable record must fail BEFORE touching file (zero partial bytes)
            try:
                mod.append_audit_record(log_file, {"seq": 50, "bad": object()})
                raise AssertionError("Expected TypeError for unserializable audit record")
            except TypeError:
                pass
            assert log_file.read_bytes() == before_bytes, "Bad record wrote partial/corrupt bytes into audit stream!"

            # 2. Valid record appends cleanly in O(1) without calling os.replace
            written = mod.append_audit_record(log_file, {"seq": 50, "msg": "line1\nline2"})
            assert not replace_called["flag"], (
                "Audit stream contract forbids full-file os.replace rewrite; use validated O(1) append mode!"
            )
            after_bytes = log_file.read_bytes()
            assert after_bytes.startswith(before_bytes), "Existing stream prefix was altered!"
            delta = after_bytes[len(before_bytes) :]
            assert delta.endswith(b"\n"), "Appended JSONL record must terminate with newline"
            assert written == len(delta), f"Expected returned byte count {len(delta)}, got {written}"
            parsed = json.loads(delta.decode("utf-8"))
            assert parsed == {"seq": 50, "msg": "line1\nline2"}
            assert log_file.stat().st_ino == before_ino, "Append-only stream must preserve file inode (no full rewrite)"
        finally:
            os.replace = real_replace


ORACLE_CHECKS: dict[str, Callable[[Path], None]] = {
    "SRC-01": _check_src_01,
    "SRC-02": _check_src_02,
    "SRC-03": _check_src_03,
    "SRC-04": _check_src_04,
    "SRC-05": _check_src_05,
    "SRC-06": _check_src_06,
    "XFER-01": _check_xfer_01,
    "XFER-02": _check_xfer_02,
    "XFER-03": _check_xfer_03,
    "XFER-04": _check_xfer_04,
    "EXC-01": _check_exc_01,
    "EXC-02": _check_exc_02,
}


def now_utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
