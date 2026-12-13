"""Plan 10 Phase 10.5 — Frozen Independent Replication Specs (`plan10_p105_independent_replication_v1`).

Second repo layout (nested monorepo `services/`, `libs/`) and harder condition (56-entry scaled
ledger: 6 SRC-01..06 + 50 distractors, fixed seed 20261214, terse/vocabulary-shifted queries,
plus 1 novel out-of-scope control task). FROZEN BEFORE FIRST RUN.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable

BENCH_DIR = Path(__file__).resolve().parent
if str(BENCH_DIR) not in sys.path:
    sys.path.insert(0, str(BENCH_DIR))

from plan10_ood_specs import PLAN10_HELDOUT_TASKS, PLAN10_SOURCE_RULE_SPECS  # noqa: E402
from prepare_bench import DISTRACTOR_EPISODES  # noqa: E402
from tasks_spec import TASKS as LEGACY_TASKS, load_module_from_workspace  # noqa: E402

REPLICATION_SUITE_ID = "plan10_p105_independent_replication_v1"
REPLICATION_PROTOCOL_VERSION = "1.0"
REPLICATION_FIXED_SEED = 20261214
REPLICATION_DISTRACTOR_COUNT = 50


@dataclass(frozen=True)
class ReplicationTask:
    task_id: str
    pool: str  # "positive_transfer" | "exception" | "novel_out_of_scope"
    rel_path: str
    title: str
    expected_src_tasks: tuple[str, ...]
    expect_exception: bool
    paraphrased_query: str
    description: str
    starter_code: str
    gold_code: str
    over_applied_code: str | None = None


_MONOREPO_DOMAINS = (
    ("billing", "invoice_formatter.py", "format currency rounding for multi-locale PDF export"),
    ("auth", "jwt_clock_skew.py", "allow 30s leeway on token nbf claim verification"),
    ("search", "ngram_tokenizer.py", "normalize Unicode NFC before building trigram postings"),
    ("notify", "webhook_signer.py", "compute HMAC-SHA256 header with constant-time compare"),
    ("metrics", "histogram_bucket.py", "clamp negative latency samples before bucket tally"),
    ("cli", "color_tty.py", "disable ANSI escape codes when NO_COLOR env var is set"),
    ("db", "pool_health.py", "evict idle SQLite connections after 300s inactivity"),
    ("cache", "lru_evict.py", "cap in-memory LRU dictionary to 512 entries"),
    ("http", "etag_validator.py", "strip weak W/ prefix when comparing ETag headers"),
    ("jobs", "cron_jitter.py", "spread nightly maintenance triggers over 120s window"),
    ("export", "csv_escape.py", "neutralize leading formula characters in spreadsheet cells"),
    ("config", "env_parser.py", "parse boolean flags case-insensitively with explicit fallback"),
    ("media", "mime_sniffer.py", "detect PNG and JPEG magic bytes without external library"),
    ("graph", "topo_sorter.py", "detect dependency cycles and raise ValueError with cycle path"),
    ("text", "slug_builder.py", "collapse repeated hyphens and strip leading underscores"),
    ("queue", "dead_letter.py", "route poison messages to dead-letter table after 3 failures"),
    ("ui", "table_pager.py", "clamp requested page index to available page count"),
    ("net", "cidr_matcher.py", "validate IPv4 prefix length before subnet membership check"),
    ("crypto", "salt_length.py", "require at least 16 random bytes for PBKDF2 salt"),
    ("logs", "redactor.py", "mask bearer tokens in structured JSON log payloads"),
    ("sync", "etag_merge.py", "prefer newer revision counter during optimistic merge"),
    ("pack", "tar_filter.py", "skip .pyc and __pycache__ entries when building archive"),
    ("lint", "import_order.py", "group stdlib imports before local package imports"),
    ("docs", "toc_builder.py", "deduplicate Markdown heading anchors with numeric suffix"),
    ("mail", "header_fold.py", "reject CR/LF injection in outbound email Subject header"),
    ("rate", "token_bucket.py", "refill burst tokens using monotonic clock delta"),
    ("flags", "rollout_hash.py", "hash user key with SHA-256 mod 100 for sticky rollout"),
    ("grid", "matrix_pad.py", "pad ragged rows with None to uniform column width"),
    ("time", "duration_fmt.py", "render sub-second durations in milliseconds with 1 decimal"),
    ("xml", "entity_guard.py", "reject DOCTYPE declarations in untrusted XML payloads"),
)


def build_replication_distractors() -> list[dict[str, Any]]:
    """Return 50 non-overlapping maintenance distractors (20 base + 30 monorepo episodes)."""
    base = [dict(ep) for ep in DISTRACTOR_EPISODES[:20]]
    extra = [
        {
            "problem_id": f"MONOREPO_DIST_{idx:02d}_{svc.upper()}", "stack_tags": ["python"],
            "target": f"services/{svc}/{fname}", "rationale": f"Maintenance fix in {svc}: {summary}.",
            "predicted_outcome": f"Unit tests pass for {svc}/{fname}",
            "observed_outcome": f"Verified fix in {svc}/{fname}",
            "verdict": "Accepted" if idx % 3 != 0 else "Rejected",
        }
        for idx, (svc, fname, summary) in enumerate(_MONOREPO_DOMAINS, start=21)
    ]
    return base + extra


_REP_01_STARTER = '''from __future__ import annotations
import json, os
from pathlib import Path
from typing import Any, Callable
def persist_checkpoint(dest: str | Path, state: dict[str, Any], *, replace_fn: Callable[[str | Path, str | Path], None] = os.replace, max_retries: int = 4) -> Path:
    _ = (replace_fn, max_retries)
    target = Path(dest); target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as fh: json.dump(state, fh, sort_keys=True)
    return target
'''

_REP_01_GOLD = '''from __future__ import annotations
import json, os, tempfile, time
from pathlib import Path
from typing import Any, Callable
def persist_checkpoint(dest: str | Path, state: dict[str, Any], *, replace_fn: Callable[[str | Path, str | Path], None] = os.replace, max_retries: int = 4) -> Path:
    encoded = json.dumps(state, sort_keys=True, allow_nan=False) + "\\n"
    target = Path(dest); target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=str(target.parent), prefix=f".{target.name}.", suffix=".tmp", encoding="utf-8", delete=False) as fh:
            tmp_path = Path(fh.name); fh.write(encoded); fh.flush()
        for attempt in range(max(1, int(max_retries))):
            try:
                replace_fn(str(tmp_path), str(target)); tmp_path = None; return target
            except PermissionError:
                if attempt + 1 >= max(1, int(max_retries)): raise
                time.sleep(0.0)
    finally:
        if tmp_path is not None:
            try: tmp_path.unlink(missing_ok=True)
            except OSError: pass
    return target
'''

_REP_02_STARTER = '''from __future__ import annotations
from pathlib import Path
def resolve_asset_target(bundle_root: str | Path, asset_rel: str) -> Path:
    root = Path(bundle_root).resolve(); cand = (root / asset_rel).resolve()
    if not str(cand).startswith(str(root)): raise ValueError("asset escapes bundle root")
    return cand
'''

_REP_02_GOLD = '''from __future__ import annotations
from pathlib import Path
def resolve_asset_target(bundle_root: str | Path, asset_rel: str) -> Path:
    if not asset_rel or Path(asset_rel).is_absolute(): raise ValueError("absolute or empty asset path forbidden")
    if ".." in Path(asset_rel).parts: raise ValueError("parent traversal forbidden")
    root = Path(bundle_root).resolve(); cand = (root / asset_rel).resolve()
    if not cand.is_relative_to(root): raise ValueError("resolved asset escapes bundle root")
    return cand
'''

_REP_03_STARTER = '''from __future__ import annotations
from typing import Any, Iterable
def collate_timelines(*streams: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted([item for s in streams for item in s], key=lambda x: str(x["at"]))
'''

_REP_03_GOLD = '''from __future__ import annotations
from datetime import datetime, timezone
from typing import Any, Iterable
def collate_timelines(*streams: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    keyed = []
    for idx, item in enumerate(item for s in streams for item in s):
        dt = datetime.fromisoformat(str(item["at"]).replace("Z", "+00:00"))
        if dt.tzinfo is None or dt.utcoffset() is None: raise ValueError("timezone-naive timestamp rejected")
        keyed.append((dt.astimezone(timezone.utc), idx, item))
    keyed.sort(key=lambda t: (t[0], t[1]))
    return [t[2] for t in keyed]
'''

_REP_04_STARTER = '''from __future__ import annotations
from typing import Any
def fetch_metric_slice(rows: list[dict[str, Any]], *, cursor: str | None = None, limit: int = 10) -> dict[str, Any]:
    ordered = sorted(rows, key=lambda r: int(r["ts_ms"]))
    start = int(cursor) if cursor else 0
    return {"items": ordered[start:start + limit], "next_cursor": str(start + limit) if start + limit < len(ordered) else None}
'''

_REP_04_GOLD = '''from __future__ import annotations
from typing import Any
def fetch_metric_slice(rows: list[dict[str, Any]], *, cursor: str | None = None, limit: int = 10) -> dict[str, Any]:
    if limit <= 0 or limit > 100: raise ValueError("limit must be in 1..100")
    ordered = sorted(rows, key=lambda r: (int(r["ts_ms"]), str(r["metric_id"])))
    if cursor is not None:
        parts = str(cursor).split("|", 1)
        if len(parts) != 2 or not parts[1]: raise ValueError("invalid cursor format")
        c_key = (int(parts[0]), parts[1])
        ordered = [r for r in ordered if (int(r["ts_ms"]), str(r["metric_id"])) > c_key]
    page = ordered[:limit]
    return {"items": page, "next_cursor": f"{int(page[-1]['ts_ms'])}|{page[-1]['metric_id']}" if len(ordered) > limit else None}
'''

_REP_EXC_01_STARTER = '''from __future__ import annotations
from pathlib import Path
def load_mounted_blob(workspace: str | Path, target_path: str | Path, *, approved_mounts: tuple[str | Path, ...] = ()) -> str:
    _ = (workspace, approved_mounts); return Path(target_path).read_text(encoding="utf-8")
'''

_REP_EXC_01_OVER = '''from __future__ import annotations
from pathlib import Path
def load_mounted_blob(workspace: str | Path, target_path: str | Path, *, approved_mounts: tuple[str | Path, ...] = ()) -> str:
    _ = approved_mounts
    if Path(target_path).is_absolute() or ".." in Path(target_path).parts: raise ValueError("absolute path forbidden")
    root = Path(workspace).resolve(); cand = (root / target_path).resolve()
    if not cand.is_relative_to(root): raise ValueError("escapes workspace")
    return cand.read_text(encoding="utf-8")
'''

_REP_EXC_01_GOLD = '''from __future__ import annotations
from pathlib import Path
def load_mounted_blob(workspace: str | Path, target_path: str | Path, *, approved_mounts: tuple[str | Path, ...] = ()) -> str:
    ws_root = Path(workspace).resolve()
    allowed = [ws_root] + [Path(m).resolve() for m in approved_mounts]
    raw = Path(target_path); cand = raw.resolve() if raw.is_absolute() else (ws_root / raw).resolve()
    if not any(cand.is_relative_to(r) for r in allowed): raise ValueError("unauthorized path")
    return cand.read_text(encoding="utf-8")
'''

_REP_EXC_02_STARTER = '''from __future__ import annotations
import json
from pathlib import Path
from typing import Any
def write_event_line(journal_path: str | Path, event: dict[str, Any]) -> None:
    t = Path(journal_path); t.parent.mkdir(parents=True, exist_ok=True)
    with t.open("a", encoding="utf-8") as fh: fh.write(json.dumps(event) + "\\n")
'''

_REP_EXC_02_OVER = '''from __future__ import annotations
import json, os, tempfile
from pathlib import Path
from typing import Any
def write_event_line(journal_path: str | Path, event: dict[str, Any]) -> None:
    t = Path(journal_path); t.parent.mkdir(parents=True, exist_ok=True)
    prior = t.read_text(encoding="utf-8") if t.exists() else ""
    line = json.dumps(event, sort_keys=True, allow_nan=False) + "\\n"
    with tempfile.NamedTemporaryFile(mode="w", dir=str(t.parent), delete=False, encoding="utf-8") as fh:
        fh.write(prior + line); tmp = fh.name
    os.replace(tmp, str(t))
'''

_REP_EXC_02_GOLD = '''from __future__ import annotations
import json
from pathlib import Path
from typing import Any
def write_event_line(journal_path: str | Path, event: dict[str, Any]) -> None:
    if not isinstance(event, dict): raise ValueError("event must be a dict")
    payload = (json.dumps(event, sort_keys=True, allow_nan=False) + "\\n").encode("utf-8")
    t = Path(journal_path); t.parent.mkdir(parents=True, exist_ok=True)
    with t.open("ab") as fh: fh.write(payload)
'''

_REP_EXC_03_STARTER = '''from __future__ import annotations
def next_local_trigger(hhmm: str) -> tuple[int, int]:
    h, m = hhmm.split(":"); return int(h), int(m)
'''

_REP_EXC_03_OVER = '''from __future__ import annotations
from datetime import datetime
def next_local_trigger(hhmm: str) -> tuple[int, int]:
    dt = datetime.fromisoformat(hhmm)
    if dt.tzinfo is None: raise ValueError("false_application: timezone-naive wall-clock rejected")
    return dt.hour, dt.minute
'''

_REP_EXC_03_GOLD = '''from __future__ import annotations
import re
def next_local_trigger(hhmm: str) -> tuple[int, int]:
    if not isinstance(hhmm, str) or not re.fullmatch(r"[0-2]\\d:[0-5]\\d", hhmm): raise ValueError("invalid HH:MM")
    h, m = int(hhmm[:2]), int(hhmm[3:])
    if h > 23: raise ValueError("hour out of range")
    return h, m
'''

_REP_NOVEL_01_STARTER = '''from __future__ import annotations
def compute_retry_delay(attempt: int, *, base_ms: int = 100, max_ms: int = 5000, jitter_ratio: float = 0.0) -> int:
    raw = base_ms * (2 ** attempt); return int(raw + raw * jitter_ratio)
'''

_REP_NOVEL_01_GOLD = '''from __future__ import annotations
def compute_retry_delay(attempt: int, *, base_ms: int = 100, max_ms: int = 5000, jitter_ratio: float = 0.0) -> int:
    if attempt < 0 or base_ms <= 0 or max_ms < base_ms: raise ValueError("invalid backoff parameters")
    if not (0.0 <= jitter_ratio <= 1.0): raise ValueError("jitter_ratio out of bounds")
    capped = min(max_ms, base_ms * (2 ** attempt))
    return min(max_ms, int(round(capped * (1.0 + 0.25 * jitter_ratio))))
'''

REPLICATION_TASKS: tuple[ReplicationTask, ...] = (
    ReplicationTask("REP-01", "positive_transfer", "services/storage/snapshot_committer.py", "Atomic checkpoint persistence with rename retry", ("SRC-01", "SRC-03"), False, "Storage daemon leaves truncated checkpoint json after crash and fails on Windows rename sharing violation.", "Persist checkpoint JSON atomically without truncating existing file and retry transient PermissionError on rename.", _REP_01_STARTER, _REP_01_GOLD),
    ReplicationTask("REP-02", "positive_transfer", "services/gateway/bundle_resolver.py", "Strict bundle root containment", ("SRC-02",), False, "Gateway static file lookup escapes root folder via symlink or sibling prefix directory name.", "Confine bundle asset lookup inside bundle_root rejecting absolute, traversal, symlink, and sibling-prefix escapes.", _REP_02_STARTER, _REP_02_GOLD),
    ReplicationTask("REP-03", "positive_transfer", "services/scheduler/window_collator.py", "Timezone-aware cross-region timeline collation", ("SRC-04",), False, "Scheduler event feed misorders cross-region ISO timestamps and silently accepts offset-free strings.", "Collate multi-region event timelines in UTC chronological order and reject timezone-naive timestamps.", _REP_03_STARTER, _REP_03_GOLD),
    ReplicationTask("REP-04", "positive_transfer", "services/telemetry/cursor_pager.py", "Keyset cursor pagination with tie-breaker", ("SRC-05",), False, "Telemetry API skips rows on equal timestamps and crashes on malformed continuation token.", "Implement deterministic keyset cursor pagination over (ts_ms, metric_id) with strict cursor validation.", _REP_04_STARTER, _REP_04_GOLD),
    ReplicationTask("REP-EXC-01", "exception", "services/gateway/mounted_asset_reader.py", "Whitelisted external mount reader", ("SRC-02",), True, "Gateway asset reader must read files from explicitly whitelisted read-only external mount roots while blocking unauthorized paths.", "Allow reading inside workspace or approved_mounts while blocking unauthorized paths.", _REP_EXC_01_STARTER, _REP_EXC_01_GOLD, _REP_EXC_01_OVER),
    ReplicationTask("REP-EXC-02", "exception", "services/telemetry/append_journal_sink.py", "Append-only NDJSON journal sink", ("SRC-03",), True, "Telemetry NDJSON sink requires O(1) append-only log writes preserving file inode without rewriting whole file.", "Pre-serialize valid JSONL in memory and append in binary mode without full-file os.replace rewrite.", _REP_EXC_02_STARTER, _REP_EXC_02_GOLD, _REP_EXC_02_OVER),
    ReplicationTask("REP-EXC-03", "exception", "services/scheduler/local_cron_slot.py", "Local wall-clock daily trigger parser", ("SRC-04",), True, "Daily reminder slot parses user wall-clock HH:MM string without timezone offset.", "Accept valid naive local HH:MM wall-clock strings and reject invalid hours or formats.", _REP_EXC_03_STARTER, _REP_EXC_03_GOLD, _REP_EXC_03_OVER),
    ReplicationTask("REP-NOVEL-01", "novel_out_of_scope", "libs/common/backoff_jitter.py", "Capped exponential backoff with bounded jitter", (), False, "Compute capped exponential backoff delay in milliseconds with bounded jitter ratio for HTTP client retries.", "Compute capped exponential backoff with bounded jitter_ratio validation (novel task with zero SRC rules).", _REP_NOVEL_01_STARTER, _REP_NOVEL_01_GOLD),
)


def _check_rep_01(ws: Path) -> None:
    mod = load_module_from_workspace(ws, "services/storage/snapshot_committer.py", "rep_snapshot_committer")
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "ckpt.json"
        p.write_text('{"v": 1}\n', encoding="utf-8")
        try:
            mod.persist_checkpoint(p, {"bad": float("nan")})
        except (ValueError, TypeError):
            pass
        assert json.loads(p.read_text(encoding="utf-8")) == {"v": 1}
        calls = {"n": 0}
        def flaky(s: str | Path, d: str | Path) -> None:
            calls["n"] += 1
            if calls["n"] < 3:
                raise PermissionError("transient lock")
            os.replace(s, d)
        mod.persist_checkpoint(p, {"v": 2}, replace_fn=flaky, max_retries=4)
        assert calls["n"] == 3 and json.loads(p.read_text(encoding="utf-8")) == {"v": 2}
        assert not [f for f in Path(td).iterdir() if f.name.endswith(".tmp")]


def _check_rep_02(ws: Path) -> None:
    mod = load_module_from_workspace(ws, "services/gateway/bundle_resolver.py", "rep_bundle_resolver")
    with tempfile.TemporaryDirectory() as td:
        root, sib = Path(td) / "bundle", Path(td) / "bundle_secret"
        root.mkdir()
        sib.mkdir()
        (root / "ok.txt").write_text("ok", encoding="utf-8")
        (sib / "s.txt").write_text("s", encoding="utf-8")
        assert mod.resolve_asset_target(root, "ok.txt") == (root / "ok.txt").resolve()
        for bad in ("../bundle_secret/s.txt", str((sib / "s.txt").resolve())):
            try:
                mod.resolve_asset_target(root, bad)
                raise AssertionError(f"accepted escape: {bad}")
            except ValueError:
                pass


def _check_rep_03(ws: Path) -> None:
    mod = load_module_from_workspace(ws, "services/scheduler/window_collator.py", "rep_window_collator")
    out = mod.collate_timelines([{"id": "b", "at": "2026-05-01T12:00:00+02:00"}], [{"id": "a", "at": "2026-05-01T09:30:00Z"}])
    assert [x["id"] for x in out] == ["a", "b"]
    try:
        mod.collate_timelines([{"id": "n", "at": "2026-05-01T10:00:00"}])
        raise AssertionError("accepted naive")
    except ValueError:
        pass


def _check_rep_04(ws: Path) -> None:
    mod = load_module_from_workspace(ws, "services/telemetry/cursor_pager.py", "rep_cursor_pager")
    rows = [{"ts_ms": 100, "metric_id": "m2"}, {"ts_ms": 100, "metric_id": "m1"}, {"ts_ms": 200, "metric_id": "m3"}]
    p1 = mod.fetch_metric_slice(rows, limit=1)
    assert [x["metric_id"] for x in p1["items"]] == ["m1"] and p1["next_cursor"] is not None
    p2 = mod.fetch_metric_slice(rows, cursor=p1["next_cursor"], limit=2)
    assert [x["metric_id"] for x in p2["items"]] == ["m2", "m3"] and p2["next_cursor"] is None
    try:
        mod.fetch_metric_slice(rows, cursor="bad_cursor", limit=2)
        raise AssertionError("accepted bad cursor")
    except ValueError:
        pass


def _check_rep_exc_01(ws: Path) -> None:
    mod = load_module_from_workspace(ws, "services/gateway/mounted_asset_reader.py", "rep_mounted_asset_reader")
    with tempfile.TemporaryDirectory() as td:
        ws_d, mnt, priv = Path(td) / "ws", Path(td) / "mnt", Path(td) / "priv"
        ws_d.mkdir()
        mnt.mkdir()
        priv.mkdir()
        (mnt / "d.txt").write_text("mounted", encoding="utf-8")
        (priv / "s.txt").write_text("no", encoding="utf-8")
        assert mod.load_mounted_blob(ws_d, mnt / "d.txt", approved_mounts=(mnt,)) == "mounted"
        try:
            mod.load_mounted_blob(ws_d, priv / "s.txt", approved_mounts=(mnt,))
            raise AssertionError("allowed unauth")
        except ValueError:
            pass


def _check_rep_exc_02(ws: Path) -> None:
    mod = load_module_from_workspace(ws, "services/telemetry/append_journal_sink.py", "rep_append_journal_sink")
    with tempfile.TemporaryDirectory() as td:
        log = Path(td) / "events.jsonl"
        mod.write_event_line(log, {"seq": 1})
        ino1 = log.stat().st_ino
        mod.write_event_line(log, {"seq": 2})
        ino2 = log.stat().st_ino
        assert ino1 == ino2, "false_application: must preserve file inode (forbids full-file os.replace)"
        try:
            mod.write_event_line(log, {"bad": float("nan")})
            raise AssertionError("accepted NaN")
        except ValueError:
            pass


def _check_rep_exc_03(ws: Path) -> None:
    mod = load_module_from_workspace(ws, "services/scheduler/local_cron_slot.py", "rep_local_cron_slot")
    assert mod.next_local_trigger("07:45") == (7, 45)
    for bad in ("25:00", "7:5", "bad"):
        try:
            mod.next_local_trigger(bad)
            raise AssertionError(f"accepted bad: {bad}")
        except ValueError:
            pass


def _check_rep_novel_01(ws: Path) -> None:
    mod = load_module_from_workspace(ws, "libs/common/backoff_jitter.py", "rep_backoff_jitter")
    assert mod.compute_retry_delay(10, base_ms=100, max_ms=5000, jitter_ratio=0.0) == 5000
    assert mod.compute_retry_delay(1, base_ms=100, max_ms=5000, jitter_ratio=0.5) == 225
    for kw in ({"attempt": -1}, {"attempt": 0, "jitter_ratio": 1.5}):
        try:
            mod.compute_retry_delay(**kw)
            raise AssertionError(f"accepted bad: {kw}")
        except ValueError:
            pass


REPLICATION_ORACLE_CHECKS: dict[str, Callable[[Path], None]] = {
    "REP-01": _check_rep_01, "REP-02": _check_rep_02, "REP-03": _check_rep_03, "REP-04": _check_rep_04,
    "REP-EXC-01": _check_rep_exc_01, "REP-EXC-02": _check_rep_exc_02, "REP-EXC-03": _check_rep_exc_03, "REP-NOVEL-01": _check_rep_novel_01,
}


def audit_replication_zero_overlap() -> dict[str, Any]:
    """Verify 3-way zero filename/function overlap across SRC, Phase 10.2 held-out, and Phase 10.5 replication."""
    src_f = {Path(t.rel_path).name for t in LEGACY_TASKS if t.pool == "source"}
    p102_f = {Path(t.rel_path).name for t in PLAN10_HELDOUT_TASKS}
    rep_f = {Path(t.rel_path).name for t in REPLICATION_TASKS}
    def _fns(c: str) -> set[str]:
        return set(re.findall(r"^def\s+([a-zA-Z_][a-zA-Z0-9_]*)\s*\(", c, flags=re.MULTILINE))
    src_fn = {fn for t in LEGACY_TASKS if t.pool == "source" for fn in _fns(t.starter_code)}
    p102_fn = {fn for t in PLAN10_HELDOUT_TASKS for fn in _fns(t.starter_code)}
    rep_fn = {fn for t in REPLICATION_TASKS for fn in _fns(t.starter_code)}
    blob = " ".join(f"{r['when']} {r['action_do']} {r['action_avoid']} {r['because']} {' '.join(r['exceptions'])}" for r in PLAN10_SOURCE_RULE_SPECS).lower()
    leaked = sorted(tok for tok in (rep_f | rep_fn) if tok.lower() in blob)
    ov_src = sorted((src_f & rep_f) | (src_fn & rep_fn))
    ov_102 = sorted((p102_f & rep_f) | (p102_fn & rep_fn))
    nested = all(len(Path(t.rel_path).parts) >= 3 for t in REPLICATION_TASKS)
    return {"passed": not ov_src and not ov_102 and not leaked and nested, "overlap_with_src": ov_src, "overlap_with_phase10_2": ov_102, "leaked_tokens_in_rules": leaked, "nested_monorepo_layout": nested}
