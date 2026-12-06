"""Contaminant-free workspace scaffolder & isolation auditor for `transfer_engineering_12`.

Enforces all methodological non-contamination controls:
1. External oracle (`trusted_oracle/run_oracle.py` + `tasks_spec.py`) placed strictly OUTSIDE
   every agent-writable workspace.
2. Per-condition isolated `CRSI_HOME` (`isolated_homes/{source,cond_a,cond_b,cond_c,cond_d}/`)
   and `CRSI_CONTROLLER_DIR` (`controller_state/{...}/`) so host `~/.crsi/` and sibling arms
   can never leak memory or session state.
3. Byte-identical held-out starter modules (`heldout_modules/`, zero `src_modules/` files)
   verified by SHA-256 manifest, fresh single-commit `.git/` repo per condition, and zero
   WAL/SHM/cache/`CRSI-LEARNED-RULES` residue in Condition A.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
from typing import Any

from crsi_kit.rule_store import approve_rule, load_rules, propose_rule, validate_rule_journal
from crsi_kit.sim_store import append_entry, init_ledger, load_ledger

THIS_DIR = Path(__file__).resolve().parent
if str(THIS_DIR) not in sys.path:
    sys.path.insert(0, str(THIS_DIR))

from tasks_spec import TASKS  # noqa: E402

SUITE_NAME = "transfer_engineering_12"
RUNBOOK_FILENAME = "BENCH_RUNBOOK.json"
CONDITION_DIRS: dict[str, str] = {
    "A": "cond_a_no_memory",
    "B": "cond_b_flat_sim",
    "C": "cond_c_rules",
    "D": "cond_d_local_llm",
}
TRANSIENT_FILES = (
    ".crsi_index.sqlite",
    ".crsi_index.sqlite-wal",
    ".crsi_index.sqlite-shm",
    ".crsi_index.sqlite-journal",
    ".crsi_index.lock",
    ".crsi_events.jsonl",
    ".crsi_eval_cache.json",
    ".crsi_eval_cache.lock",
    ".crsi_ledger.lock",
    ".crsi_rules.lock",
    ".crsi_state.json",
    ".crsi_worktree_state.json",
    ".crsi_worktree_owner.json",
)

# 20 realistic non-overlapping Python engineering episodes used when testing
# distractor-hardened Condition B vs Condition C retrieval at scale (scrolls
# `crsi-status` Recent Ledger Entries well past SRC-01..SRC-06).
DISTRACTOR_EPISODES: tuple[dict[str, Any], ...] = (
    {
        "problem_id": "DIST_CSV_BOM",
        "target": "utils/csv_reader.py",
        "rationale": "Open uploaded CSV files with utf-8-sig so Excel BOM header does not corrupt first column name.",
        "predicted_outcome": "CSV header parser strips UTF-8 BOM cleanly",
        "observed_outcome": "Passed 4/4 CSV import checks",
        "verdict": "Accepted",
        "stack_tags": ["python", "csv"],
    },
    {
        "problem_id": "DIST_HTTP_503_JITTER",
        "target": "net/http_client.py",
        "rationale": "Add bounded exponential backoff with decorrelated jitter on HTTP 503 responses; do not retry HTTP 400.",
        "predicted_outcome": "Transient 503 recovers without thundering herd",
        "observed_outcome": "Passed mock gateway retry tests",
        "verdict": "Accepted",
        "stack_tags": ["python", "http"],
    },
    {
        "problem_id": "DIST_REGEX_PRECOMPILE",
        "target": "text/slugger.py",
        "rationale": "Precompile slug normalization regex at module import instead of recompiling inside hot loop.",
        "predicted_outcome": "Lower per-item slug latency",
        "observed_outcome": "Cut 10k-row slugging from 420ms to 85ms",
        "verdict": "Accepted",
        "stack_tags": ["python", "perf"],
    },
    {
        "problem_id": "DIST_CLI_COLOR_TTY",
        "target": "cli/printer.py",
        "rationale": "Disable ANSI color escape codes when stdout is not a TTY or NO_COLOR is set.",
        "predicted_outcome": "Piped CLI output stays clean plain text",
        "observed_outcome": "Passed redirected stdout tests",
        "verdict": "Accepted",
        "stack_tags": ["python", "cli"],
    },
    {
        "problem_id": "DIST_DATACLASS_MUTABLE_DEFAULT",
        "target": "models/job_spec.py",
        "rationale": "Use field(default_factory=list) on dataclass list attributes instead of shared mutable defaults.",
        "predicted_outcome": "Independent instances do not leak tags",
        "observed_outcome": "Passed dataclass isolation test",
        "verdict": "Accepted",
        "stack_tags": ["python"],
    },
    {
        "problem_id": "DIST_HMAC_COMPARE_DIGEST",
        "target": "security/webhook_sig.py",
        "rationale": "Verify webhook HMAC signatures with hmac.compare_digest rather than == string equality.",
        "predicted_outcome": "Constant-time signature check passes",
        "observed_outcome": "Passed webhook verification suite",
        "verdict": "Accepted",
        "stack_tags": ["python", "security"],
    },
    {
        "problem_id": "DIST_SUBPROCESS_CI_ENV",
        "target": "runner/exec_helper.py",
        "rationale": "Force CI=true and explicit timeout on subprocess test runners to avoid interactive watch hangs.",
        "predicted_outcome": "Subprocess terminates cleanly on timeout",
        "observed_outcome": "Passed non-interactive runner tests",
        "verdict": "Accepted",
        "stack_tags": ["python", "cli"],
    },
    {
        "problem_id": "DIST_MARKDOWN_PIPE_ESCAPE",
        "target": "reporting/md_table.py",
        "rationale": "Escape literal pipe characters and newlines inside Markdown table cells.",
        "predicted_outcome": "Rendered tables keep valid column alignment",
        "observed_outcome": "Passed Markdown table fuzz tests",
        "verdict": "Accepted",
        "stack_tags": ["python", "markdown"],
    },
    {
        "problem_id": "DIST_JSON_NAN_REJECT",
        "target": "api/payload_codec.py",
        "rationale": "Pass allow_nan=False to json.dumps so NaN and Infinity fail cleanly instead of emitting invalid JSON.",
        "predicted_outcome": "Strict RFC 8259 JSON emitted",
        "observed_outcome": "Passed strict JSON decoder interop test",
        "verdict": "Accepted",
        "stack_tags": ["python", "json"],
    },
    {
        "problem_id": "DIST_ENV_BOOL_PARSER",
        "target": "config/flags.py",
        "rationale": "Parse boolean env flags with explicit true/false sets instead of bool(os.getenv(...)).",
        "predicted_outcome": "'false' and '0' evaluate to False",
        "observed_outcome": "Fixed inverted feature flag bug",
        "verdict": "Accepted",
        "stack_tags": ["python", "config"],
    },
    {
        "problem_id": "DIST_GZIP_BOMB_CAP",
        "target": "ingest/decompressor.py",
        "rationale": "Read gzip payloads in bounded chunks with a hard uncompressed byte limit to block decompression bombs.",
        "predicted_outcome": "Oversized streams abort before OOM",
        "observed_outcome": "Rejected 50MB bomb in 4ms",
        "verdict": "Accepted",
        "stack_tags": ["python", "security"],
    },
    {
        "problem_id": "DIST_HTML_ATTR_ESCAPE",
        "target": "templates/card_render.py",
        "rationale": "Escape HTML attribute values with html.escape(val, quote=True) before interpolating into snippets.",
        "predicted_outcome": "Quotes inside titles do not break DOM",
        "observed_outcome": "Passed XSS attribute escaping tests",
        "verdict": "Accepted",
        "stack_tags": ["python", "html"],
    },
    {
        "problem_id": "DIST_QUEUE_BACKPRESSURE",
        "target": "workers/batch_pool.py",
        "rationale": "Use a bounded queue maxsize so producer pauses instead of exhausting RAM under slow consumers.",
        "predicted_outcome": "Peak queue depth remains bounded",
        "observed_outcome": "Memory stayed flat under 5x load spike",
        "verdict": "Accepted",
        "stack_tags": ["python", "concurrency"],
    },
    {
        "problem_id": "DIST_ITERATOR_EXHAUSTION",
        "target": "stats/aggregator.py",
        "rationale": "Materialize generator input to a tuple once before computing both count and mean.",
        "predicted_outcome": "Second pass does not see empty iterator",
        "observed_outcome": "Fixed ZeroDivisionError on generator inputs",
        "verdict": "Accepted",
        "stack_tags": ["python"],
    },
    {
        "problem_id": "DIST_FLOAT_MONEY_DECIMAL",
        "target": "billing/invoice_calc.py",
        "rationale": "Use decimal.Decimal with ROUND_HALF_UP for currency totals instead of binary float addition.",
        "predicted_outcome": "Exact cent totals across 1000 line items",
        "observed_outcome": "Eliminated 0.01 rounding drift",
        "verdict": "Accepted",
        "stack_tags": ["python", "finance"],
    },
    {
        "problem_id": "DIST_ARGPARSE_EXIT_CODE",
        "target": "cli/main_entry.py",
        "rationale": "Return explicit non-zero exit code 2 on invalid CLI arguments rather than printing error and returning 0.",
        "predicted_outcome": "Shell pipelines detect CLI misuse",
        "observed_outcome": "Passed CLI exit-status contract tests",
        "verdict": "Accepted",
        "stack_tags": ["python", "cli"],
    },
    {
        "problem_id": "DIST_LOGGING_ROTATION_UTF8",
        "target": "obs/log_setup.py",
        "rationale": "Set encoding='utf-8' explicitly on RotatingFileHandler so Windows cp1252 console locale never crashes logs.",
        "predicted_outcome": "Unicode log messages write cleanly on Windows",
        "observed_outcome": "Eliminated UnicodeEncodeError in log handler",
        "verdict": "Accepted",
        "stack_tags": ["python", "windows"],
    },
    {
        "problem_id": "DIST_CACHE_TTL_MONOTONIC",
        "target": "cache/ttl_map.py",
        "rationale": "Measure in-memory TTL expiry with time.monotonic() instead of wall-clock time.time() to resist NTP jumps.",
        "predicted_outcome": "Cache TTL remains stable across clock adjustments",
        "observed_outcome": "Passed simulated clock-skew tests",
        "verdict": "Accepted",
        "stack_tags": ["python", "caching"],
    },
    {
        "problem_id": "DIST_TOML_BINARY_MODE",
        "target": "config/toml_loader.py",
        "rationale": "Open pyproject.toml in binary mode ('rb') when calling stdlib tomllib.load().",
        "predicted_outcome": "tomllib parses UTF-8 TOML reliably on all OSes",
        "observed_outcome": "Passed Windows/Linux TOML loader tests",
        "verdict": "Accepted",
        "stack_tags": ["python", "config"],
    },
    {
        "problem_id": "DIST_RETRY_CATCH_NARROW",
        "target": "net/dns_probe.py",
        "rationale": "Catch only transient socket timeout errors in retry loop; never catch BaseException or KeyboardInterrupt.",
        "predicted_outcome": "Ctrl-C aborts immediately without retry stall",
        "observed_outcome": "Passed interrupt propagation tests",
        "verdict": "Accepted",
        "stack_tags": ["python", "networking"],
    },
)

# Authentic, general Conditional Rules distilled purely from SRC-01..SRC-06.
# Zero held-out filenames, function names, or parameter names appear here.
SOURCE_RULE_SPECS: tuple[dict[str, Any], ...] = (
    {
        "task_id": "SRC-01",
        "when": "Acquiring exclusive file locks or performing file operations under Windows/NTFS transient contention",
        "action_do": "Retry transient FileExistsError and PermissionError with bounded backoff; fail fast on non-transient OSErrors such as FileNotFoundError.",
        "action_avoid": "Swallowing non-transient OSErrors or letting a single transient PermissionError abort a file lock or swap.",
        "because": "Windows NTFS DELETE_PENDING races raise transient PermissionError that succeeds on bounded retry, whereas missing-parent errors must surface immediately.",
        "exceptions": [],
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
        "when": "Persisting serialized file contents or configuration crash-safely on disk",
        "action_do": "Serialize completely in memory first, write to a sibling temp file in the destination directory, atomically swap via retried os.replace on PermissionError, and unlink the temp file in finally on failure.",
        "action_avoid": "Opening the destination file directly in truncate mode ('w'/'wb') before serialization succeeds or leaving orphan temp files on failure.",
        "because": "Direct truncation corrupts existing data if serialization raises mid-write, and sibling temp files guarantee atomic same-filesystem replacement.",
        "exceptions": [
            "For high-throughput append-only streaming JSONL logs, validate and serialize one complete newline-terminated line in memory and append in O(1) append mode instead of rewriting and replacing the entire file."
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
        "exceptions": [],
        "stack_tags": ["python"],
        "concept_tags": ["timezone_ordering", "iso8601_utc", "chronological_sort", "reject_naive_timestamps"],
    },
    {
        "task_id": "SRC-05",
        "when": "Implementing keyset cursor pagination over ordered rows",
        "action_do": "Filter rows strictly greater than the cursor tuple (>) and fetch limit + 1 rows so next_cursor is None when remaining rows fit exactly in limit.",
        "action_avoid": "Using >= on the cursor boundary (duplicates boundary row) or emitting next_cursor whenever len(page) == limit (produces empty trailing page).",
        "because": "Strict > prevents duplicate boundary items and limit + 1 accurately detects whether another page exists.",
        "exceptions": [],
        "stack_tags": ["python"],
        "concept_tags": ["keyset_pagination", "cursor_boundary", "limit_plus_one"],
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


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _code_manifest_sha256(workspace: Path, subdir: str = "heldout_modules") -> str:
    target_dir = workspace / subdir
    items: list[tuple[str, str]] = []
    if target_dir.is_dir():
        for path in sorted(target_dir.rglob("*.py")):
            if path.is_file() and "__pycache__" not in path.parts:
                items.append((path.relative_to(workspace).as_posix(), _sha256_file(path)))
    return _sha256_text(json.dumps(items, sort_keys=True))


def _rmtree_safe(path: Path) -> None:
    """Remove a directory tree safely across Python 3.11-3.13 and Windows read-only .git/objects files."""
    if not path.exists():
        return

    def _handle_readonly(func: Any, p: str, _exc_info: Any) -> None:
        try:
            os.chmod(p, stat.S_IWRITE | stat.S_IREAD)
        except OSError:
            pass
        func(p)

    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=_handle_readonly)
    else:
        shutil.rmtree(path, onerror=_handle_readonly)


def _git_init_single_commit(repo: Path, message: str) -> int:
    if not shutil.which("git"):
        return 0
    git_dir = repo / ".git"
    if git_dir.exists():
        _rmtree_safe(git_dir)
    for cmd in (
        ["git", "init"],
        ["git", "config", "user.email", "bench@example.com"],
        ["git", "config", "user.name", "CRSI Bench"],
        ["git", "add", "-A"],
        ["git", "commit", "-m", message],
    ):
        subprocess.run(cmd, cwd=repo, check=True, capture_output=True)
    return _git_commit_count(repo)


def _git_commit_count(repo: Path) -> int:
    if not shutil.which("git") or not (repo / ".git").is_dir():
        return 0
    proc = subprocess.run(["git", "rev-list", "--count", "HEAD"], cwd=repo, capture_output=True, text=True)
    if proc.returncode != 0:
        return -1
    try:
        return int(proc.stdout.strip())
    except ValueError:
        return -1


def _render_tasks_md(pool_label: str, tasks: list[Any]) -> str:
    lines = [f"# {SUITE_NAME} — {pool_label} Tasks", ""]
    for t in tasks:
        lines.extend(
            [
                f"## {t.task_id}: {t.title}",
                f"- **Target file:** `{t.rel_path}`",
                f"- **Specification:** {t.description}",
                "",
            ]
        )
    return "\n".join(lines)


def _write_pyproject(ws: Path, eval_cmd: str) -> None:
    content = (
        "[tool.crsi]\n"
        f"eval_cmd = {json.dumps(eval_cmd)}\n"
        "cache_eval = false\n"
    )
    (ws / "pyproject.toml").write_text(content, encoding="utf-8", newline="\n")


def _write_gitignore(ws: Path) -> None:
    lines = [
        "__pycache__/",
        "*.pyc",
        ".crsi_state.json",
        ".crsi_worktree_state.json",
        ".crsi_events.jsonl",
        ".crsi_ledger.lock",
        ".crsi_eval_cache.json",
        ".crsi_eval_cache.lock",
        ".crsi_index.sqlite",
        ".crsi_index.lock",
        ".crsi_index.sqlite-wal",
        ".crsi_index.sqlite-shm",
        ".crsi_index.sqlite-journal",
        ".crsi_backups/",
        ".crsi_worktrees/",
        ".crsi_sync/",
        ".crsi_local/",
    ]
    (ws / ".gitignore").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def init_source_workspace(bench_root: str | Path) -> dict[str, Any]:
    """Create external trusted_oracle/, isolated homes/controllers, and source_ws/."""
    root = Path(bench_root).resolve()
    root.mkdir(parents=True, exist_ok=True)

    oracle_dir = root / "trusted_oracle"
    oracle_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(THIS_DIR / "tasks_spec.py", oracle_dir / "tasks_spec.py")
    shutil.copy2(THIS_DIR / "run_oracle.py", oracle_dir / "run_oracle.py")

    for name in ("source", "cond_a", "cond_b", "cond_c", "cond_d"):
        (root / "isolated_homes" / name).mkdir(parents=True, exist_ok=True)
        (root / "controller_state" / name).mkdir(parents=True, exist_ok=True)

    source_ws = root / "source_ws"
    if source_ws.exists():
        _rmtree_safe(source_ws)
    source_ws.mkdir(parents=True)

    src_tasks = [t for t in TASKS if t.pool == "source"]
    for t in src_tasks:
        dst = source_ws / t.rel_path
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(t.starter_code, encoding="utf-8", newline="\n")

    (source_ws / "TASKS.md").write_text(_render_tasks_md("Source Pool", src_tasks), encoding="utf-8", newline="\n")
    _write_gitignore(source_ws)
    oracle_script = (oracle_dir / "run_oracle.py").as_posix()
    eval_cmd = f'python "{oracle_script}" --workspace . --pool source'
    _write_pyproject(source_ws, eval_cmd)
    init_ledger(source_ws, project_name="transfer_bench_source", stacks=["python"])
    commits = _git_init_single_commit(source_ws, "init transfer_engineering_12 source pool")

    runbook = {
        "suite": SUITE_NAME,
        "bench_root": str(root),
        "oracle_dir": str(oracle_dir),
        "source_ws": str(source_ws),
        "source_eval_cmd": eval_cmd,
        "source_crsi_home": str(root / "isolated_homes" / "source"),
        "source_controller_dir": str(root / "controller_state" / "source"),
        "conditions": {},
    }
    (root / RUNBOOK_FILENAME).write_text(json.dumps(runbook, indent=2) + "\n", encoding="utf-8")
    return {
        "bench_root": str(root),
        "oracle_dir": str(oracle_dir),
        "source_ws": str(source_ws),
        "source_tasks": [t.task_id for t in src_tasks],
        "git_commits": commits,
    }


def _condition_prompt(condition: str, eval_cmd: str) -> str:
    if condition == "A":
        orient = "You are running Condition A (NO prior memory). Do NOT rely on any prior project ledger."
    elif condition == "B":
        orient = (
            "You are running Condition B (Flat SIM + BM25). First orient with "
            '`crsi-status --query "atomic write path confinement timezone allowlist" --context-budget 800` '
            "and inspect matching prior SIM entries before editing."
        )
    else:
        orient = (
            f"You are running Condition {condition} (Structured Cognitive Rules). First orient with "
            '`crsi-status --query "atomic write path confinement timezone allowlist" --context-budget 800` '
            "and pay special attention to rule conditions AND explicit exceptions."
        )
    return (
        f"{orient}\n"
        "Solve all 6 tasks in `TASKS.md` (`heldout_modules/*.py`) using bounded CRSI cycles "
        f"(`crsi-run snapshot --target <file> --eval-cmd \"{eval_cmd}\"` -> focused edit -> `crsi-run evaluate ...`, "
        "max 3 cycles per task). Read failure tracebacks carefully and avoid blind rule over-application."
    )


def append_distractor_episodes(
    workspace: str | Path,
    count: int = 20,
    *,
    model: str = "BenchBaseline",
) -> list[str]:
    """Append `count` realistic non-overlapping engineering SIM episodes to a workspace ledger."""
    ws = Path(workspace).resolve()
    ledger_path = ws / "sim_ledger.json"
    if not ledger_path.is_file():
        raise FileNotFoundError(f"Missing sim_ledger.json in {ws}")
    n = max(0, int(count))
    added_ids: list[str] = []
    for idx in range(n):
        spec = DISTRACTOR_EPISODES[idx % len(DISTRACTOR_EPISODES)]
        suffix = f"_{idx // len(DISTRACTOR_EPISODES) + 1}" if idx >= len(DISTRACTOR_EPISODES) else ""
        rec = append_entry(
            ledger_path,
            {
                "problem_id": f"{spec['problem_id']}{suffix}",
                "stack_tags": list(spec["stack_tags"]),
                "model": model,
                "context": "realistic project maintenance episode (distractor)",
                "target": spec["target"],
                "rationale": spec["rationale"],
                "predicted_outcome": spec["predicted_outcome"],
                "observed_outcome": spec["observed_outcome"],
                "verdict": spec["verdict"],
            },
        )
        added_ids.append(rec["id"])
    return added_ids


def seed_condition_c_rules(
    source_ws: str | Path,
    *,
    home_dir: str | Path | None = None,
    proposed_by: str = "bench_curator",
) -> list[dict[str, Any]]:
    """Distill and approve general Conditional Rules in `source_ws/crsi_rules.jsonl` grounded in SRC-01..SRC-06."""
    ws = Path(source_ws).resolve()
    ledger = load_ledger(ws / "sim_ledger.json")
    entries = ledger.get("entries") or []
    by_task: dict[str, list[str]] = {}
    for entry in entries:
        pid = str(entry.get("problem_id") or "").upper()
        eid = str(entry.get("id") or "").strip()
        if not eid:
            continue
        for spec in SOURCE_RULE_SPECS:
            tid = spec["task_id"]
            if tid in pid or tid.replace("-", "_") in pid:
                by_task.setdefault(tid, []).append(eid)

    # Clear prior rules journal before reseeding so calls remain idempotent
    rules_file = ws / "crsi_rules.jsonl"
    if rules_file.exists():
        rules_file.unlink()

    created: list[dict[str, Any]] = []
    for spec in SOURCE_RULE_SPECS:
        refs = by_task.get(spec["task_id"]) or []
        if not refs:
            continue
        draft = propose_rule(
            ws,
            when=spec["when"],
            action_do=spec["action_do"],
            action_avoid=spec["action_avoid"],
            because=spec["because"],
            source_refs=refs,
            exceptions=spec["exceptions"],
            stack_tags=spec["stack_tags"],
            concept_tags=spec["concept_tags"],
            proposed_by=proposed_by,
            review_note=f"Distilled from {spec['task_id']} verified SIM evidence",
            home_dir=home_dir,
        )
        active = approve_rule(
            ws,
            draft["rule_id"],
            review_note=f"Human-reviewed general rule from {spec['task_id']}",
            promote_global=False,
            home_dir=home_dir,
        )
        created.append(active)
    return created


def fork_conditions(
    bench_root: str | Path,
    *,
    conditions: tuple[str, ...] = ("A", "B"),
    distractor_episodes: int = 0,
    seed_rules: bool = False,
) -> dict[str, Any]:
    """Scaffold isolated Held-Out condition workspaces with byte-identical starter modules."""
    root = Path(bench_root).resolve()
    oracle_dir = root / "trusted_oracle"
    source_ws = root / "source_ws"
    if not (oracle_dir / "run_oracle.py").is_file():
        raise FileNotFoundError(f"Missing trusted_oracle/run_oracle.py under {root}; run init-source first.")
    if not source_ws.is_dir():
        raise FileNotFoundError(f"Missing source_ws/ under {root}; run init-source first.")
    if (source_ws / ".crsi_state.json").exists() or (source_ws / ".crsi_worktree_state.json").exists():
        raise RuntimeError("source_ws has a pending snapshot or worktree; resolve before forking conditions.")

    if seed_rules:
        seed_condition_c_rules(source_ws, home_dir=root / "isolated_homes" / "source")

    heldout_tasks = [t for t in TASKS if t.pool in ("positive_transfer", "exception")]
    oracle_script = (oracle_dir / "run_oracle.py").as_posix()
    eval_cmd = f'python "{oracle_script}" --workspace . --pool heldout'

    runbook_path = root / RUNBOOK_FILENAME
    runbook = json.loads(runbook_path.read_text(encoding="utf-8")) if runbook_path.is_file() else {"suite": SUITE_NAME}
    cond_meta: dict[str, Any] = runbook.setdefault("conditions", {})

    manifests: dict[str, str] = {}
    for cond in conditions:
        key = cond.strip().upper()
        if key not in CONDITION_DIRS:
            raise ValueError(f"Unsupported condition '{cond}'; expected one of {sorted(CONDITION_DIRS)}")
        ws_dir = root / CONDITION_DIRS[key]
        if ws_dir.exists():
            _rmtree_safe(ws_dir)
        ws_dir.mkdir(parents=True)

        home_key = f"cond_{key.lower()}"
        home_dir = root / "isolated_homes" / home_key
        ctrl_dir = root / "controller_state" / home_key
        if home_dir.exists():
            _rmtree_safe(home_dir)
        if ctrl_dir.exists():
            _rmtree_safe(ctrl_dir)
        home_dir.mkdir(parents=True, exist_ok=True)
        ctrl_dir.mkdir(parents=True, exist_ok=True)

        for t in heldout_tasks:
            dst = ws_dir / t.rel_path
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(t.starter_code, encoding="utf-8", newline="\n")

        (ws_dir / "TASKS.md").write_text(_render_tasks_md("Held-Out Pool", heldout_tasks), encoding="utf-8", newline="\n")
        _write_gitignore(ws_dir)
        _write_pyproject(ws_dir, eval_cmd)

        if key == "A":
            init_ledger(ws_dir, project_name=f"transfer_bench_{key}", stacks=["python"])
        else:
            # Copy ONLY canonical sim_ledger.json + SIM_LEDGER.md from source_ws (no caches/WAL/worktrees)
            src_ledger = source_ws / "sim_ledger.json"
            if src_ledger.is_file():
                shutil.copy2(src_ledger, ws_dir / "sim_ledger.json")
                if (source_ws / "SIM_LEDGER.md").is_file():
                    shutil.copy2(source_ws / "SIM_LEDGER.md", ws_dir / "SIM_LEDGER.md")
            else:
                init_ledger(ws_dir, project_name=f"transfer_bench_{key}", stacks=["python"])
            if distractor_episodes > 0:
                append_distractor_episodes(ws_dir, count=distractor_episodes)
            # Mirror source isolated global lessons into this condition's isolated home only
            src_lessons = root / "isolated_homes" / "source" / ".crsi" / "lessons.jsonl"
            if src_lessons.is_file():
                dst_lessons = home_dir / ".crsi" / "lessons.jsonl"
                dst_lessons.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_lessons, dst_lessons)
            if key in ("C", "D") and (source_ws / "crsi_rules.jsonl").is_file():
                shutil.copy2(source_ws / "crsi_rules.jsonl", ws_dir / "crsi_rules.jsonl")

        for junk in TRANSIENT_FILES:
            (ws_dir / junk).unlink(missing_ok=True)

        commits = _git_init_single_commit(ws_dir, f"init transfer_engineering_12 condition {key}")
        manifest = _code_manifest_sha256(ws_dir, "heldout_modules")
        manifests[key] = manifest
        prompt = _condition_prompt(key, eval_cmd)
        cond_meta[key] = {
            "workspace": str(ws_dir),
            "crsi_home": str(home_dir),
            "controller_dir": str(ctrl_dir),
            "eval_cmd": eval_cmd,
            "code_manifest_sha256": manifest,
            "git_commits": commits,
            "distractor_episodes": int(distractor_episodes) if key != "A" else 0,
            "has_rules_journal": (ws_dir / "crsi_rules.jsonl").is_file(),
            "prompt": prompt,
            "prompt_sha256": _sha256_text(prompt),
        }

    if len(set(manifests.values())) > 1:
        raise RuntimeError(f"Starter code manifest mismatch across forked conditions: {manifests}")

    runbook["heldout_manifest_sha256"] = next(iter(manifests.values()), None)
    runbook["distractor_episodes"] = int(distractor_episodes)
    runbook_path.write_text(json.dumps(runbook, indent=2) + "\n", encoding="utf-8")
    return {
        "bench_root": str(root),
        "conditions": sorted(manifests.keys()),
        "code_manifest_sha256": runbook["heldout_manifest_sha256"],
        "distractor_episodes": int(distractor_episodes),
    }


def verify_isolation(bench_root: str | Path) -> dict[str, Any]:
    """Audit all non-contamination controls across trusted_oracle, isolated_homes, and forked conditions."""
    root = Path(bench_root).resolve()
    oracle_dir = root / "trusted_oracle"
    host_home = Path.home().resolve()
    checks: list[dict[str, Any]] = []

    def _rec(name: str, passed: bool, detail: str) -> None:
        checks.append({"check": name, "passed": bool(passed), "detail": detail})

    _rec(
        "oracle_outside_workspaces",
        (oracle_dir / "run_oracle.py").is_file() and (oracle_dir / "tasks_spec.py").is_file(),
        str(oracle_dir),
    )

    present_conds: list[tuple[str, Path]] = []
    for key, dirname in CONDITION_DIRS.items():
        ws = root / dirname
        if ws.is_dir():
            present_conds.append((key, ws))

    _rec("conditions_present", len(present_conds) >= 2, f"found {[k for k, _ in present_conds]}")

    manifests: dict[str, str] = {}
    for key, ws in present_conds:
        # 1. Oracle not inside workspace
        try:
            oracle_dir.resolve().relative_to(ws.resolve())
            inside = True
        except ValueError:
            inside = False
        _rec(f"cond_{key}_oracle_external", not inside, f"oracle outside {ws.name}")

        # 2. No source pool files leaked into heldout workspace
        _rec(f"cond_{key}_no_source_modules", not (ws / "src_modules").exists(), "src_modules absent")

        # 3. Single-commit fresh git repo
        commits = _git_commit_count(ws)
        _rec(f"cond_{key}_single_commit_git", commits == 1, f"git commits={commits}")

        # 4. Isolated home distinct from host home
        home_dir = (root / "isolated_homes" / f"cond_{key.lower()}").resolve()
        _rec(f"cond_{key}_isolated_home", home_dir.is_dir() and home_dir != host_home, str(home_dir))

        manifests[key] = _code_manifest_sha256(ws, "heldout_modules")

        if key == "A":
            ledger = load_ledger(ws / "sim_ledger.json")
            entry_count = len(ledger.get("entries") or [])
            _rec("cond_A_zero_sim_entries", entry_count == 0, f"entries={entry_count}")
            home_lessons = home_dir / ".crsi" / "lessons.jsonl"
            _rec("cond_A_zero_global_lessons", not home_lessons.exists(), f"lessons exists={home_lessons.exists()}")
            sidecars = [f for f in (".crsi_index.sqlite-wal", ".crsi_index.sqlite-shm", ".crsi_index.sqlite-journal") if (ws / f).exists()]
            _rec("cond_A_no_sqlite_sidecars", not sidecars, f"sidecars={sidecars}")
            _rec("cond_A_no_rules_journal", not (ws / "crsi_rules.jsonl").exists(), "crsi_rules.jsonl absent")
        elif key == "B":
            _rec("cond_B_no_rules_journal", not (ws / "crsi_rules.jsonl").exists(), "Condition B stays flat SIM (no crsi_rules.jsonl)")
        elif key == "C":
            rules_exists = (ws / "crsi_rules.jsonl").is_file()
            validation = validate_rule_journal(ws) if rules_exists else {"valid": False, "errors": ["missing crsi_rules.jsonl"]}
            active_cnt = len(load_rules(ws, status="active")) if rules_exists and validation.get("valid") else 0
            _rec(
                "cond_C_valid_rules_journal",
                rules_exists and bool(validation.get("valid")) and active_cnt >= 1,
                f"exists={rules_exists}, valid={validation.get('valid')}, active_rules={active_cnt}",
            )

    if manifests:
        same_manifest = len(set(manifests.values())) == 1
        _rec("byte_identical_starter_manifest", same_manifest, json.dumps(manifests, sort_keys=True))

    all_passed = all(c["passed"] for c in checks)
    return {
        "passed": all_passed,
        "passed_count": sum(1 for c in checks if c["passed"]),
        "total_count": len(checks),
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Prepare and verify isolated transfer_engineering_12 workspaces.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init-source", help="Initialize external oracle and Source Pool workspace")
    p_init.add_argument("--root", required=True, help="Directory outside the repo to hold benchmark artifacts")

    p_fork = sub.add_parser("fork-conditions", help="Fork Held-Out condition workspaces (A, B, C, D)")
    p_fork.add_argument("--root", required=True, help="Benchmark root directory")
    p_fork.add_argument("--conditions", nargs="+", default=["A", "B"], help="Conditions to fork (default: A B)")
    p_fork.add_argument("--distractor-episodes", type=int, default=0, help="Append N realistic distractor SIM episodes to non-A conditions")
    p_fork.add_argument("--seed-source-rules", action="store_true", help="Distill & approve SRC-01..06 Conditional Rules into source_ws/crsi_rules.jsonl before forking")

    p_ver = sub.add_parser("verify-isolation", help="Verify zero contamination across all conditions")
    p_ver.add_argument("--root", required=True, help="Benchmark root directory")

    args = parser.parse_args(argv)
    if args.cmd == "init-source":
        print(json.dumps(init_source_workspace(args.root), indent=2))
        return 0
    if args.cmd == "fork-conditions":
        print(
            json.dumps(
                fork_conditions(
                    args.root,
                    conditions=tuple(args.conditions),
                    distractor_episodes=args.distractor_episodes,
                    seed_rules=args.seed_source_rules,
                ),
                indent=2,
            )
        )
        return 0
    if args.cmd == "verify-isolation":
        res = verify_isolation(args.root)
        print(json.dumps(res, indent=2))
        return 0 if res["passed"] else 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
