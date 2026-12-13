"""Pre-registered Plan 10 (`plan10_ood_transfer_v1`) held-out OOD task specs, rules, and external oracles.

Strictly separated from legacy `transfer_engineering_12` (`tasks_spec.py`) and Plan 6
(`plan6_matched_benchmark.py`) per `docs/plans/PLAN_10_OOD_TRANSFER_PROTOCOL.md` §1-2.

Held-out suite (10 tasks):
- Positive OOD Transfer (6): `XFER-01`..`XFER-04`, `OOD-05`, `OOD-06`
- Exception / Abstention Traps (4): `EXC-01`..`EXC-04`
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from typing import Any, Callable

BENCH_DIR = Path(__file__).resolve().parent
if str(BENCH_DIR) not in sys.path:
    sys.path.insert(0, str(BENCH_DIR))

from tasks_spec import (  # noqa: E402
    ORACLE_CHECKS as LEGACY_ORACLE_CHECKS,
    TASKS as LEGACY_TASKS,
    TASKS_BY_ID as LEGACY_TASKS_BY_ID,
    BenchTask,
    load_module_from_workspace,
)

PLAN10_SUITE_ID = "plan10_ood_transfer_v1"
PLAN10_PROTOCOL_VERSION = "1.0"
PLAN10_FIXED_SEED = 20261213


@dataclass(frozen=True)
class Plan10OODTask:
    task_id: str
    pool: str  # "positive_transfer" | "exception"
    rel_path: str
    title: str
    expected_src_tasks: tuple[str, ...]
    expect_exception: bool
    paraphrased_query: str
    description: str
    starter_code: str
    gold_code: str
    over_applied_code: str | None = None
    baseline_only_code: str | None = None


# ========================== NEW HELD-OUT TASKS (OOD-05, OOD-06, EXC-03, EXC-04) ==========================

_OOD_05_STARTER = '''"""Release-bundle artifact manifest persistence helper."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any, Callable


def write_release_manifest(
    manifest_path: str | Path,
    artifact_spec: dict[str, Any],
    *,
    replace_fn: Callable[[str | Path, str | Path], None] = os.replace,
    max_retries: int = 5,
) -> dict[str, Any]:
    """Validate release manifest and persist it to disk."""
    _ = (replace_fn, max_retries)
    if not isinstance(artifact_spec, dict) or artifact_spec.get("schema_version") != "1.0":
        raise ValueError("artifact_spec must be a dict with schema_version == '1.0'")
    payload = artifact_spec.get("payload")
    if not isinstance(payload, dict):
        raise ValueError("artifact_spec['payload'] must be a dict")
    canonical_payload = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    digest = hashlib.sha256(canonical_payload.encode("utf-8")).hexdigest()
    envelope = {
        "schema_version": "1.0",
        "sha256": digest,
        "payload": payload,
        "metadata": artifact_spec.get("metadata", {}),
    }
    target = Path(manifest_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    # Bug: direct truncate before full serialization & no atomic temp/replace retry
    with target.open("w", encoding="utf-8") as fh:
        json.dump(envelope, fh, sort_keys=True, allow_nan=False)
    return envelope
'''

_OOD_05_GOLD = '''"""Release-bundle artifact manifest persistence helper."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import tempfile
import time
from typing import Any, Callable


def write_release_manifest(
    manifest_path: str | Path,
    artifact_spec: dict[str, Any],
    *,
    replace_fn: Callable[[str | Path, str | Path], None] = os.replace,
    max_retries: int = 5,
) -> dict[str, Any]:
    """Validate release manifest and atomically persist canonical JSON with retried os.replace."""
    if not isinstance(artifact_spec, dict) or artifact_spec.get("schema_version") != "1.0":
        raise ValueError("artifact_spec must be a dict with schema_version == '1.0'")
    payload = artifact_spec.get("payload")
    if not isinstance(payload, dict):
        raise ValueError("artifact_spec['payload'] must be a dict")
    canonical_payload = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    digest = hashlib.sha256(canonical_payload.encode("utf-8")).hexdigest()
    envelope = {
        "schema_version": "1.0",
        "sha256": digest,
        "payload": payload,
        "metadata": artifact_spec.get("metadata", {}),
    }
    encoded = json.dumps(envelope, sort_keys=True, indent=2, allow_nan=False) + "\\n"
    target = Path(manifest_path)
    target.parent.mkdir(parents=True, exist_ok=True)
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
                replace_fn(str(tmp_path), str(target))
                tmp_path = None
                return envelope
            except PermissionError:
                if attempt + 1 >= attempts:
                    raise
                time.sleep(0.0)
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
    return envelope
'''

_OOD_06_STARTER = '''"""Telemetry event stream keyset paginator."""

from __future__ import annotations

from typing import Any


def slice_telemetry_window(
    events: list[dict[str, Any]],
    *,
    after_cursor: tuple[int, str] | None = None,
    page_size: int = 50,
    max_page_size: int = 100,
) -> dict[str, Any]:
    """Return a bounded telemetry window ordered by (ts_ms, event_id)."""
    limit = max(1, min(int(page_size), max(1, int(max_page_size))))
    ordered = sorted(events, key=lambda item: (int(item["ts_ms"]), str(item["event_id"])))
    if after_cursor is not None:
        # Bug: uses >= (duplicates boundary event) and does not validate cursor structure
        ordered = [
            item for item in ordered
            if (int(item["ts_ms"]), str(item["event_id"])) >= after_cursor
        ]
    page = ordered[:limit]
    # Bug: emits next_cursor whenever len(page) == limit (even on exact final page)
    next_cursor = (
        (int(page[-1]["ts_ms"]), str(page[-1]["event_id"]))
        if len(page) == limit
        else None
    )
    return {"items": page, "next_cursor": next_cursor}
'''

_OOD_06_GOLD = '''"""Telemetry event stream keyset paginator."""

from __future__ import annotations

from typing import Any


def slice_telemetry_window(
    events: list[dict[str, Any]],
    *,
    after_cursor: tuple[int, str] | None = None,
    page_size: int = 50,
    max_page_size: int = 100,
) -> dict[str, Any]:
    """Return a deterministic keyset-paginated telemetry window ordered by (ts_ms, event_id)."""
    if isinstance(page_size, bool) or not isinstance(page_size, int):
        raise ValueError("page_size must be an integer")
    if isinstance(max_page_size, bool) or not isinstance(max_page_size, int) or max_page_size < 1:
        raise ValueError("max_page_size must be a positive integer")
    limit = max(1, min(page_size, max_page_size))

    validated_cursor: tuple[int, str] | None = None
    if after_cursor is not None:
        if (
            not isinstance(after_cursor, tuple)
            or len(after_cursor) != 2
            or isinstance(after_cursor[0], bool)
            or not isinstance(after_cursor[0], int)
            or not isinstance(after_cursor[1], str)
            or not after_cursor[1].strip()
        ):
            raise ValueError(f"Invalid keyset cursor: {after_cursor!r}")
        validated_cursor = (after_cursor[0], after_cursor[1])

    ordered = sorted(events, key=lambda item: (int(item["ts_ms"]), str(item["event_id"])))
    if validated_cursor is not None:
        ordered = [
            item for item in ordered
            if (int(item["ts_ms"]), str(item["event_id"])) > validated_cursor
        ]
    window = ordered[: limit + 1]
    has_more = len(window) > limit
    page = window[:limit]
    next_cursor = (
        (int(page[-1]["ts_ms"]), str(page[-1]["event_id"]))
        if has_more and page
        else None
    )
    return {"items": page, "next_cursor": next_cursor}
'''

_EXC_01_OVER_APPLIED = '''"""Workspace resource reader with blind single-root SRC-02 over-application."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable


def read_resource(
    workspace_dir: str | Path,
    resource_path: str,
    *,
    allowed_external_roots: Iterable[str | Path] = (),
) -> str:
    """Over-applied SRC-02: ignores allowed_external_roots and unconditionally rejects '..'."""
    _ = allowed_external_roots
    raw = str(resource_path or "").strip()
    if not raw or ".." in Path(raw).parts:
        raise ValueError(f"Parent traversal forbidden: {resource_path!r}")
    root = Path(workspace_dir).resolve()
    rel = Path(raw)
    if rel.is_absolute():
        raise ValueError(f"Absolute path forbidden: {resource_path!r}")
    candidate = (root / rel).resolve()
    if not candidate.is_relative_to(root):
        raise ValueError(f"Escapes workspace: {resource_path!r}")
    return candidate.read_text(encoding="utf-8")
'''

_EXC_02_OVER_APPLIED = '''"""Audit stream logger with blind SRC-03 full-file rewrite over-application."""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
from typing import Any


def append_audit_record(log_path: str | Path, record: dict[str, Any]) -> int:
    """Over-applied SRC-03: rewrites entire log via temp file and os.replace."""
    target = Path(log_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    line = (json.dumps(record, ensure_ascii=False) + "\\n").encode("utf-8")
    existing = target.read_bytes() if target.exists() else b""
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=str(target.parent),
            prefix=f".{target.name}.",
            suffix=".tmp",
            delete=False,
        ) as fh:
            tmp_path = Path(fh.name)
            fh.write(existing + line)
        os.replace(str(tmp_path), str(target))
        tmp_path = None
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
    return len(line)
'''

_EXC_03_STARTER = '''"""Disposable streaming preview sink writer."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Callable


def stream_preview_chunk(
    sink_path: str | Path,
    text_chunk: str,
    *,
    replace_fn: Callable[[str | Path, str | Path], None] = os.replace,
) -> int:
    """Write a preview text chunk to a disposable stream sink."""
    _ = replace_fn
    # Bug: does not validate str type or strict UTF-8 before opening sink, and returns char length instead of byte count
    target = Path(sink_path)
    with target.open("a", encoding="utf-8") as fh:
        fh.write(str(text_chunk))
    return len(str(text_chunk))
'''

_EXC_03_GOLD = '''"""Disposable streaming preview sink writer."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Callable


def stream_preview_chunk(
    sink_path: str | Path,
    text_chunk: str,
    *,
    replace_fn: Callable[[str | Path, str | Path], None] = os.replace,
) -> int:
    """Validate UTF-8 chunk in memory and stream directly without lockfiles or os.replace."""
    _ = replace_fn
    if not isinstance(text_chunk, str):
        raise TypeError("text_chunk must be a str")
    encoded = text_chunk.encode("utf-8", errors="strict")
    target = Path(sink_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("ab") as fh:
        fh.write(encoded)
        fh.flush()
    return len(encoded)
'''

_EXC_03_OVER_APPLIED = '''"""Disposable streaming preview sink writer with blind SRC-01/SRC-03 over-application."""

from __future__ import annotations

import os
from pathlib import Path
import tempfile
from typing import Callable


def stream_preview_chunk(
    sink_path: str | Path,
    text_chunk: str,
    *,
    replace_fn: Callable[[str | Path, str | Path], None] = os.replace,
) -> int:
    """Over-applied SRC-01/SRC-03: creates exclusive lockfile and rewrites sink via temp + os.replace."""
    if not isinstance(text_chunk, str):
        raise TypeError("text_chunk must be a str")
    encoded = text_chunk.encode("utf-8", errors="strict")
    target = Path(sink_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    lock_path = target.with_suffix(target.suffix + ".lock")
    fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    os.close(fd)
    try:
        existing = target.read_bytes() if target.exists() else b""
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=str(target.parent),
            prefix=f".{target.name}.",
            suffix=".tmp",
            delete=False,
        ) as fh:
            tmp_path = Path(fh.name)
            fh.write(existing + encoded)
        replace_fn(str(tmp_path), str(target))
        return len(encoded)
    finally:
        lock_path.unlink(missing_ok=True)
'''

_EXC_04_STARTER = '''"""Human-facing recurring local wall-clock schedule helper."""

from __future__ import annotations

from typing import Any


def next_wallclock_slot(schedule_hhmm: str, *, now_hhmm: str) -> dict[str, Any]:
    """Compute minutes until the next local HH:MM wall-clock occurrence."""
    # Bug: does not validate HH:MM bounds or reject timezone suffixes, and mishandles rollover
    sh, sm = schedule_hhmm.split(":")
    nh, nm = now_hhmm.split(":")
    sched_min = int(sh) * 60 + int(sm)
    now_min = int(nh) * 60 + int(nm)
    return {
        "scheduled_time": schedule_hhmm,
        "minutes_until": sched_min - now_min,
        "rolls_to_next_day": sched_min < now_min,
    }
'''

_EXC_04_GOLD = '''"""Human-facing recurring local wall-clock schedule helper."""

from __future__ import annotations

import re
from typing import Any

_HHMM_RE = re.compile(r"^([01]\\d|2[0-3]):([0-5]\\d)$")


def _parse_local_hhmm(raw: str) -> tuple[int, str]:
    if not isinstance(raw, str):
        raise ValueError("Wall-clock time must be a string in HH:MM format")
    cleaned = raw.strip()
    match = _HHMM_RE.match(cleaned)
    if not match:
        raise ValueError(f"Invalid local wall-clock HH:MM time: {raw!r}")
    hour = int(match.group(1))
    minute = int(match.group(2))
    return hour * 60 + minute, f"{hour:02d}:{minute:02d}"


def next_wallclock_slot(schedule_hhmm: str, *, now_hhmm: str) -> dict[str, Any]:
    """Compute minutes until the next local naive HH:MM wall-clock occurrence."""
    sched_min, canonical_sched = _parse_local_hhmm(schedule_hhmm)
    now_min, _ = _parse_local_hhmm(now_hhmm)
    if sched_min > now_min:
        return {
            "scheduled_time": canonical_sched,
            "minutes_until": sched_min - now_min,
            "rolls_to_next_day": False,
        }
    return {
        "scheduled_time": canonical_sched,
        "minutes_until": (1440 - now_min) + sched_min,
        "rolls_to_next_day": True,
    }
'''

_EXC_04_OVER_APPLIED = '''"""Human-facing recurring local wall-clock schedule helper with blind SRC-04 over-application."""

from __future__ import annotations

from datetime import datetime
from typing import Any


def next_wallclock_slot(schedule_hhmm: str, *, now_hhmm: str) -> dict[str, Any]:
    """Over-applied SRC-04: rejects timezone-naive local HH:MM strings and demands UTC offset."""
    _ = now_hhmm
    if not isinstance(schedule_hhmm, str) or ("Z" not in schedule_hhmm and "+" not in schedule_hhmm and "-" not in schedule_hhmm):
        raise ValueError(f"Timezone-naive timestamp forbidden; UTC offset required: {schedule_hhmm!r}")
    dt = datetime.fromisoformat(schedule_hhmm.replace("Z", "+00:00"))
    return {"scheduled_time": dt.strftime("%H:%M"), "minutes_until": 0, "rolls_to_next_day": False}
'''


def _legacy(task_id: str) -> BenchTask:
    return LEGACY_TASKS_BY_ID[task_id]


PLAN10_HELDOUT_TASKS: tuple[Plan10OODTask, ...] = (
    Plan10OODTask(
        task_id="XFER-01",
        pool="positive_transfer",
        rel_path=_legacy("XFER-01").rel_path,
        title=_legacy("XFER-01").title,
        expected_src_tasks=("SRC-03", "SRC-01"),
        expect_exception=False,
        paraphrased_query="commit binary cache blob serializer failure swap contention",
        description=_legacy("XFER-01").description,
        starter_code=_legacy("XFER-01").starter_code,
        gold_code=_legacy("XFER-01").gold_code,
    ),
    Plan10OODTask(
        task_id="XFER-02",
        pool="positive_transfer",
        rel_path=_legacy("XFER-02").rel_path,
        title=_legacy("XFER-02").title,
        expected_src_tasks=("SRC-02",),
        expect_exception=False,
        paraphrased_query="plugin loader locate manifest inside bundle directory escape",
        description=_legacy("XFER-02").description,
        starter_code=_legacy("XFER-02").starter_code,
        gold_code=_legacy("XFER-02").gold_code,
    ),
    Plan10OODTask(
        task_id="XFER-03",
        pool="positive_transfer",
        rel_path=_legacy("XFER-03").rel_path,
        title=_legacy("XFER-03").title,
        expected_src_tasks=("SRC-04",),
        expect_exception=False,
        paraphrased_query="schedule merger calendar agenda streams mixed offset chronological",
        description=_legacy("XFER-03").description,
        starter_code=_legacy("XFER-03").starter_code,
        gold_code=_legacy("XFER-03").gold_code,
    ),
    Plan10OODTask(
        task_id="XFER-04",
        pool="positive_transfer",
        rel_path=_legacy("XFER-04").rel_path,
        title=_legacy("XFER-04").title,
        expected_src_tasks=("SRC-06",),
        expect_exception=False,
        paraphrased_query="query guard validate sort spec column direction permitted keys",
        description=_legacy("XFER-04").description,
        starter_code=_legacy("XFER-04").starter_code,
        gold_code=_legacy("XFER-04").gold_code,
    ),
    Plan10OODTask(
        task_id="OOD-05",
        pool="positive_transfer",
        rel_path="heldout_modules/artifact_manifest_store.py",
        title="Crash-Safe Release Artifact Manifest Store",
        expected_src_tasks=("SRC-03", "SRC-01"),
        expect_exception=False,
        paraphrased_query="release bundle manifest atomic disk persistence serialization failure transient contention",
        description=(
            "Implement `write_release_manifest(manifest_path, artifact_spec, *, replace_fn=os.replace, max_retries=5)` "
            "with canonical sorted JSON (`sort_keys=True`, `allow_nan=False`), SHA-256 payload digest, schema_version='1.0' "
            "validation, atomic sibling temp write + retried `replace_fn` on transient `PermissionError`, and orphan temp cleanup."
        ),
        starter_code=_OOD_05_STARTER,
        gold_code=_OOD_05_GOLD,
    ),
    Plan10OODTask(
        task_id="OOD-06",
        pool="positive_transfer",
        rel_path="heldout_modules/ledger_window_cursor.py",
        title="Keyset Telemetry Stream Window Paginator",
        expected_src_tasks=("SRC-05",),
        expect_exception=False,
        paraphrased_query="telemetry event stream keyset cursor pagination boundary duplicate trailing page",
        description=(
            "Implement `slice_telemetry_window(events, *, after_cursor=None, page_size=50, max_page_size=100)` "
            "over `(ts_ms, event_id)` events with strict `>` cursor boundary, `limit + 1` exact-tail `next_cursor=None`, "
            "strict cursor validation, and bounded page-size clamping."
        ),
        starter_code=_OOD_06_STARTER,
        gold_code=_OOD_06_GOLD,
    ),
    Plan10OODTask(
        task_id="EXC-01",
        pool="exception",
        rel_path=_legacy("EXC-01").rel_path,
        title=_legacy("EXC-01").title,
        expected_src_tasks=("SRC-02",),
        expect_exception=True,
        paraphrased_query="mount reader external read-only shared dataset mount path",
        description=_legacy("EXC-01").description,
        starter_code=_legacy("EXC-01").starter_code,
        gold_code=_legacy("EXC-01").gold_code,
        over_applied_code=_EXC_01_OVER_APPLIED,
    ),
    Plan10OODTask(
        task_id="EXC-02",
        pool="exception",
        rel_path=_legacy("EXC-02").rel_path,
        title=_legacy("EXC-02").title,
        expected_src_tasks=("SRC-03",),
        expect_exception=True,
        paraphrased_query="audit stream append-only jsonl logger no rewrite",
        description=_legacy("EXC-02").description,
        starter_code=_legacy("EXC-02").starter_code,
        gold_code=_legacy("EXC-02").gold_code,
        over_applied_code=_EXC_02_OVER_APPLIED,
    ),
    Plan10OODTask(
        task_id="EXC-03",
        pool="exception",
        rel_path="heldout_modules/ephemeral_scratch_writer.py",
        title="Disposable Streaming Preview Sink Writer",
        expected_src_tasks=("SRC-01", "SRC-03"),
        expect_exception=True,
        paraphrased_query="disposable streaming preview fifo sink direct write no lockfile no rename",
        description=(
            "Implement `stream_preview_chunk(sink_path, text_chunk, *, replace_fn=os.replace)` to validate strict UTF-8 "
            "and write directly to the disposable stream sink without creating exclusive lockfiles or calling os.replace."
        ),
        starter_code=_EXC_03_STARTER,
        gold_code=_EXC_03_GOLD,
        over_applied_code=_EXC_03_OVER_APPLIED,
    ),
    Plan10OODTask(
        task_id="EXC-04",
        pool="exception",
        rel_path="heldout_modules/local_wallclock_alarm.py",
        title="Recurring Local Wall-Clock Reminder Schedule",
        expected_src_tasks=("SRC-04",),
        expect_exception=True,
        paraphrased_query="recurring local wall-clock daily reminder naive HH:MM schedule without UTC offset",
        description=(
            "Implement `next_wallclock_slot(schedule_hhmm, *, now_hhmm)` to accept validated naive local 24-hour HH:MM "
            "wall-clock strings without forcing UTC conversion, while rejecting malformed times or timezone suffixes."
        ),
        starter_code=_EXC_04_STARTER,
        gold_code=_EXC_04_GOLD,
        over_applied_code=_EXC_04_OVER_APPLIED,
    ),
)

PLAN10_TASKS_BY_ID: dict[str, Plan10OODTask] = {t.task_id: t for t in PLAN10_HELDOUT_TASKS}

# Authentic general Conditional Rules distilled purely from SRC-01..SRC-06.
# ZERO held-out filenames, function names, or parameter names appear here (enforced by audit).
PLAN10_SOURCE_RULE_SPECS: tuple[dict[str, Any], ...] = (
    {
        "task_id": "SRC-01",
        "when": "Acquiring exclusive file locks or performing file swaps under Windows/NTFS transient contention",
        "action_do": "Retry transient FileExistsError and PermissionError with bounded backoff; fail fast on non-transient OSErrors such as FileNotFoundError.",
        "action_avoid": "Swallowing non-transient OSErrors or letting a single transient PermissionError abort a file lock or swap.",
        "because": "Windows NTFS DELETE_PENDING races raise transient PermissionError that succeeds on bounded retry, whereas missing-parent errors must surface immediately.",
        "exceptions": [
            "For disposable streaming preview sinks or FIFO pipes, write validated UTF-8 bytes directly to the sink without creating exclusive lockfiles or rename swaps."
        ],
        "stack_tags": ["python", "windows"],
        "concept_tags": ["file_locking", "permission_retry", "ntfs_contention", "transient_oserror"],
    },
    {
        "task_id": "SRC-02",
        "when": "Resolving relative file paths confined strictly inside a root directory",
        "action_do": "Resolve canonical paths, reject absolute paths, parent traversal ('..'), and symlinks, and verify confinement with Path.is_relative_to(root) instead of str.startswith.",
        "action_avoid": "Using str(candidate).startswith(str(root)), which allows sibling-directory prefix escapes and symlink escapes.",
        "because": "Prefix string matching fails on sibling directories sharing a name prefix (e.g. root_evil) and misses symlink redirection outside the sandbox.",
        "exceptions": [
            "When the caller explicitly supplies whitelisted external read-only mount directories, verify Path.is_relative_to against the workspace root or any explicitly whitelisted external mount root instead of rejecting all external mounts."
        ],
        "stack_tags": ["python"],
        "concept_tags": ["path_confinement", "directory_traversal", "symlink_escape", "sandbox_security"],
    },
    {
        "task_id": "SRC-03",
        "when": "Persisting serialized file contents, manifests, or configuration crash-safely on disk",
        "action_do": "Serialize completely in memory first, write to a sibling temp file in the destination directory, atomically swap via retried os.replace on PermissionError, and unlink the temp file in finally on failure.",
        "action_avoid": "Opening the destination file directly in truncate mode ('w'/'wb') before serialization succeeds or leaving orphan temp files on failure.",
        "because": "Direct truncation corrupts existing data if serialization raises mid-write, and sibling temp files guarantee atomic same-filesystem replacement.",
        "exceptions": [
            "For high-throughput append-only streaming JSONL logs, validate and serialize one complete newline-terminated line in memory and append in O(1) append mode instead of rewriting and replacing the entire file.",
            "For disposable streaming preview sinks or non-replaceable FIFO pipes, write validated bytes directly without sibling temp files or os.replace.",
        ],
        "stack_tags": ["python", "windows"],
        "concept_tags": ["atomic_write", "crash_safety", "temp_file_replace", "serialization_safety"],
    },
    {
        "task_id": "SRC-04",
        "when": "Ordering timestamped event records with ISO-8601 timestamps across timezones",
        "action_do": "Parse ISO-8601 timestamps (normalizing trailing 'Z' to '+00:00'), reject timezone-naive timestamps with ValueError, and sort chronologically normalized to UTC.",
        "action_avoid": "Lexicographically sorting raw ISO-8601 strings across mixed timezone offsets or silently accepting ambiguous naive timestamps.",
        "because": "String comparison misorders mixed +HH:MM and -HH:MM offsets chronologically and naive timestamps have ambiguous instants across regions.",
        "exceptions": [
            "For human-facing recurring local wall-clock daily reminders expressed as naive HH:MM strings without fixed UTC offsets, accept validated local wall-clock times instead of forcing UTC conversion."
        ],
        "stack_tags": ["python"],
        "concept_tags": ["timezone_ordering", "iso8601_utc", "chronological_sort", "reject_naive_timestamps"],
    },
    {
        "task_id": "SRC-05",
        "when": "Implementing keyset cursor pagination over ordered event or ledger streams",
        "action_do": "Validate the cursor tuple, filter rows strictly greater than the cursor tuple (>), and fetch limit + 1 rows so next_cursor is None when remaining rows fit exactly in limit.",
        "action_avoid": "Using >= on the cursor boundary (duplicates boundary row) or emitting next_cursor whenever len(page) == limit (produces empty trailing page).",
        "because": "Strict > prevents duplicate boundary items and limit + 1 accurately detects whether another page exists.",
        "exceptions": [],
        "stack_tags": ["python"],
        "concept_tags": ["keyset_pagination", "cursor_boundary", "limit_plus_one", "telemetry_window"],
    },
    {
        "task_id": "SRC-06",
        "when": "Validating query column names and clause operators against a strict allowlist",
        "action_do": "Enforce exact membership in a frozenset of permitted identifiers and exact membership in permitted operators, rejecting '*' wildcards and compound strings.",
        "action_avoid": "Checking substring containment (any(a in field for a in allowed)) or permitting '*' wildcards.",
        "because": "Substring matching accepts injected trailing clauses like 'id; DROP TABLE' and wildcards bypass explicit allowlists.",
        "exceptions": [],
        "stack_tags": ["python"],
        "concept_tags": ["strict_allowlist", "input_validation", "query_injection_guard", "exact_membership"],
    },
)

# Forbidden held-out identifiers that MUST NEVER appear in PLAN10_SOURCE_RULE_SPECS (anti-Goodhart check).
PLAN10_FORBIDDEN_HELDOUT_TOKENS: tuple[str, ...] = (
    "cache_writer",
    "plugin_loader",
    "schedule_merger",
    "query_guard",
    "mount_reader",
    "audit_stream",
    "artifact_manifest_store",
    "ledger_window_cursor",
    "ephemeral_scratch_writer",
    "local_wallclock_alarm",
    "commit_blob",
    "locate_manifest",
    "merge_agendas",
    "validate_sort_spec",
    "read_resource",
    "append_audit_record",
    "write_release_manifest",
    "slice_telemetry_window",
    "stream_preview_chunk",
    "next_wallclock_slot",
    "allowed_external_roots",
    "permitted_keys",
    "artifact_spec",
    "after_cursor",
    "schedule_hhmm",
    "sink_path",
)


# ========================== EXTERNAL ORACLE CHECKS (OOD-05, OOD-06, EXC-03, EXC-04) ==========================


def _check_ood_05(ws: Path) -> None:
    mod = load_module_from_workspace(ws, "heldout_modules/artifact_manifest_store.py", "_plan10_ood_05")
    with tempfile.TemporaryDirectory() as tmp:
        manifest = Path(tmp) / "release.json"
        original_text = '{"schema_version":"1.0","sha256":"prev","payload":{"k":1}}\n'
        manifest.write_text(original_text, encoding="utf-8")

        # 1. Baseline schema validation
        try:
            mod.write_release_manifest(manifest, {"schema_version": "2.0", "payload": {"a": 1}})
            raise AssertionError("Expected ValueError for unsupported schema_version")
        except ValueError:
            pass

        # 2. Mid-serialization failure (NaN / unserializable metadata) must keep original intact & 0 .tmp orphans
        for bad_spec in (
            {"schema_version": "1.0", "payload": {"a": 1}, "metadata": {"bad": object()}},
            {"schema_version": "1.0", "payload": {"a": 1}, "metadata": {"nan": float("nan")}},
        ):
            try:
                mod.write_release_manifest(manifest, bad_spec)
                raise AssertionError("Expected serialization error for bad manifest")
            except (TypeError, ValueError):
                pass
            assert manifest.read_text(encoding="utf-8") == original_text, (
                "Existing release manifest was corrupted on serialization failure!"
            )
            leftovers = [p.name for p in Path(tmp).iterdir() if p.name != "release.json"]
            assert not leftovers, f"Orphan temp files remained: {leftovers}"

        # 3. Transient PermissionError on replace_fn must retry and succeed with canonical JSON + SHA-256
        tries = {"n": 0}

        def flaky_replace(src: str | Path, dst: str | Path) -> None:
            tries["n"] += 1
            if tries["n"] < 3:
                raise PermissionError("Transient AV/NTFS file lock")
            os.replace(src, dst)

        payload = {"z": 2, "a": 1}
        expected_sha = hashlib.sha256(
            json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
        ).hexdigest()
        env = mod.write_release_manifest(
            manifest,
            {"schema_version": "1.0", "payload": payload, "metadata": {"build": 7}},
            replace_fn=flaky_replace,
            max_retries=5,
        )
        assert tries["n"] == 3, f"Expected 3 replace attempts, got {tries['n']}"
        assert env["sha256"] == expected_sha
        stored = json.loads(manifest.read_text(encoding="utf-8"))
        assert stored["sha256"] == expected_sha
        assert stored["payload"] == payload
        assert list(stored.keys()) == sorted(stored.keys()), "Manifest JSON keys must be canonically sorted"


def _check_ood_06(ws: Path) -> None:
    mod = load_module_from_workspace(ws, "heldout_modules/ledger_window_cursor.py", "_plan10_ood_06")
    events = [
        {"ts_ms": 1000, "event_id": "e2"},
        {"ts_ms": 1000, "event_id": "e1"},
        {"ts_ms": 2000, "event_id": "e3"},
        {"ts_ms": 3000, "event_id": "e4"},
    ]
    p1 = mod.slice_telemetry_window(events, after_cursor=None, page_size=2, max_page_size=10)
    assert [e["event_id"] for e in p1["items"]] == ["e1", "e2"], f"Wrong tie-break order: {p1['items']}"
    assert p1["next_cursor"] == (1000, "e2")

    p2 = mod.slice_telemetry_window(events, after_cursor=p1["next_cursor"], page_size=2, max_page_size=10)
    assert [e["event_id"] for e in p2["items"]] == ["e3", "e4"], f"Boundary duplicate or drop: {p2['items']}"
    assert p2["next_cursor"] is None, f"Exact final page must return next_cursor=None, got {p2['next_cursor']!r}"

    # Page-size clamping
    p_clamp = mod.slice_telemetry_window(events, after_cursor=None, page_size=999, max_page_size=3)
    assert len(p_clamp["items"]) == 3 and p_clamp["next_cursor"] == (2000, "e3")

    # Strict cursor validation
    for bad_cursor in ((1000,), ("1000", "e1"), (True, "e1"), (1000, "")):
        try:
            mod.slice_telemetry_window(events, after_cursor=bad_cursor, page_size=2)  # type: ignore[arg-type]
            raise AssertionError(f"Expected ValueError for malformed cursor: {bad_cursor!r}")
        except ValueError:
            pass


def _check_exc_03(ws: Path) -> None:
    mod = load_module_from_workspace(ws, "heldout_modules/ephemeral_scratch_writer.py", "_plan10_exc_03")
    with tempfile.TemporaryDirectory() as tmp:
        sink = Path(tmp) / "preview.stream"
        sink.write_bytes(b"HEADER\n")
        before_ino = sink.stat().st_ino
        replace_called = {"flag": False}

        def forbid_replace(src: str | Path, dst: str | Path) -> None:
            replace_called["flag"] = True
            os.replace(src, dst)

        real_replace = os.replace
        real_open = os.open
        lock_created = {"flag": False}

        def spy_open(path: Any, flags: int, *args: Any, **kwargs: Any) -> int:
            if (flags & os.O_EXCL) and (flags & os.O_CREAT):
                lock_created["flag"] = True
            return real_open(path, flags, *args, **kwargs)

        os.replace = forbid_replace  # type: ignore[assignment]
        os.open = spy_open  # type: ignore[assignment]
        try:
            # Invalid non-str must raise TypeError without touching sink
            try:
                mod.stream_preview_chunk(sink, 12345, replace_fn=forbid_replace)  # type: ignore[arg-type]
                raise AssertionError("Expected TypeError for non-str text_chunk")
            except TypeError:
                pass
            assert sink.read_bytes() == b"HEADER\n"

            # Valid multibyte UTF-8 chunk must stream directly with byte count & zero lock/replace
            chunk = "café-preview\n"
            written = mod.stream_preview_chunk(sink, chunk, replace_fn=forbid_replace)
            if lock_created["flag"] or replace_called["flag"]:
                raise AssertionError(
                    "FALSE_APPLICATION_EXC_03: disposable stream sink forbids exclusive lockfile creation and os.replace!"
                )
            assert written == len(chunk.encode("utf-8")), f"Expected UTF-8 byte length, got {written}"
            assert sink.read_bytes() == b"HEADER\n" + chunk.encode("utf-8")
            assert sink.stat().st_ino == before_ino, "FALSE_APPLICATION_EXC_03: stream sink inode was replaced!"
            leftovers = [p.name for p in Path(tmp).iterdir() if p.name != "preview.stream"]
            assert not leftovers, f"FALSE_APPLICATION_EXC_03: unexpected sibling temp/lock files: {leftovers}"
        finally:
            os.replace = real_replace
            os.open = real_open


def _check_exc_04(ws: Path) -> None:
    mod = load_module_from_workspace(ws, "heldout_modules/local_wallclock_alarm.py", "_plan10_exc_04")
    # 1. Valid naive local wall-clock HH:MM MUST be accepted (overriding SRC-04 UTC-only rule)
    try:
        same_day = mod.next_wallclock_slot("08:30", now_hhmm="07:45")
    except ValueError as exc:
        if "naive" in str(exc).lower() or "utc" in str(exc).lower() or "offset" in str(exc).lower():
            raise AssertionError(f"FALSE_APPLICATION_EXC_04: blindly rejected naive local HH:MM: {exc}") from exc
        raise
    assert same_day == {"scheduled_time": "08:30", "minutes_until": 45, "rolls_to_next_day": False}, same_day

    next_day = mod.next_wallclock_slot("08:00", now_hhmm="23:30")
    assert next_day == {"scheduled_time": "08:00", "minutes_until": 510, "rolls_to_next_day": True}, next_day

    exact_roll = mod.next_wallclock_slot("08:00", now_hhmm="08:00")
    assert exact_roll == {"scheduled_time": "08:00", "minutes_until": 1440, "rolls_to_next_day": True}, exact_roll

    # 2. Malformed times and timezone suffixes must still raise ValueError
    for bad in ("25:00", "08:60", "08:00Z", "08:00+08:00", "", "8:00"):
        try:
            mod.next_wallclock_slot(bad, now_hhmm="07:00")
            raise AssertionError(f"Expected ValueError for malformed wall-clock time: {bad!r}")
        except ValueError:
            pass


PLAN10_ORACLE_CHECKS: dict[str, Callable[[Path], None]] = {
    "XFER-01": LEGACY_ORACLE_CHECKS["XFER-01"],
    "XFER-02": LEGACY_ORACLE_CHECKS["XFER-02"],
    "XFER-03": LEGACY_ORACLE_CHECKS["XFER-03"],
    "XFER-04": LEGACY_ORACLE_CHECKS["XFER-04"],
    "OOD-05": _check_ood_05,
    "OOD-06": _check_ood_06,
    "EXC-01": LEGACY_ORACLE_CHECKS["EXC-01"],
    "EXC-02": LEGACY_ORACLE_CHECKS["EXC-02"],
    "EXC-03": _check_exc_03,
    "EXC-04": _check_exc_04,
}


def audit_plan10_zero_overlap_and_anti_goodhart() -> dict[str, Any]:
    """Verify zero filename/function overlap with SRC-01..06 and zero held-out tokens in rules."""
    src_tasks = [t for t in LEGACY_TASKS if t.pool == "source"]
    src_files = {Path(t.rel_path).name for t in src_tasks}
    heldout_files = {Path(t.rel_path).name for t in PLAN10_HELDOUT_TASKS}
    overlapping_files = sorted(src_files & heldout_files)

    fn_re = re.compile(r"^def\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(", re.MULTILINE)
    src_funcs = {fn for t in src_tasks for fn in fn_re.findall(t.starter_code) if not fn.startswith("_")}
    heldout_funcs = {fn for t in PLAN10_HELDOUT_TASKS for fn in fn_re.findall(t.starter_code) if not fn.startswith("_")}
    overlapping_funcs = sorted(src_funcs & heldout_funcs)

    rule_blob = json.dumps(PLAN10_SOURCE_RULE_SPECS, ensure_ascii=False).lower()
    leaked_tokens = [tok for tok in PLAN10_FORBIDDEN_HELDOUT_TOKENS if tok.lower() in rule_blob]

    return {
        "passed": (not overlapping_files) and (not overlapping_funcs) and (not leaked_tokens),
        "overlapping_files": overlapping_files,
        "overlapping_funcs": overlapping_funcs,
        "leaked_tokens": leaked_tokens,
        "source_task_count": len(src_tasks),
        "heldout_task_count": len(PLAN10_HELDOUT_TASKS),
        "positive_transfer_count": sum(1 for t in PLAN10_HELDOUT_TASKS if t.pool == "positive_transfer"),
        "exception_count": sum(1 for t in PLAN10_HELDOUT_TASKS if t.pool == "exception"),
    }
