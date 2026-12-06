"""Structured Self-Improvement Memory (SIM) ledger store and Markdown renderer."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime
import difflib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any, Callable, Iterator

SCHEMA_VERSION = "1.2"
VALID_VERDICTS = ("Accepted", "Rejected", "Baseline")
CRSI_HOME_ENV_VAR = "CRSI_HOME"
GLOBAL_LESSONS_REL = Path(".crsi") / "lessons.jsonl"
DEVICE_CONFIG_REL = Path(".crsi") / "device.json"
LEDGER_LOCK_FILENAME = ".crsi_ledger.lock"


def resolve_home_dir(home_dir: str | Path | None = None) -> Path:
    """Resolve the effective CRSI user home directory (`explicit home_dir > $CRSI_HOME > Path.home()`)."""
    if home_dir is not None and str(home_dir).strip():
        return Path(str(home_dir).strip()).expanduser().resolve()
    env_home = os.environ.get(CRSI_HOME_ENV_VAR, "").strip()
    if env_home:
        return Path(env_home).expanduser().resolve()
    return Path.home().resolve()

_SEMANTIC_PHRASE_MAP: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(?:turn\s+off|switch\s+off|disable|disabled|remove|drop|bypass|skip|ignore)\b", re.IGNORECASE), " concept_disable "),
    (re.compile(r"\b(?:row\s+level\s+security|row_level_security|rls)\b", re.IGNORECASE), " concept_rls "),
    (re.compile(r"\b(?:allow\s+read\s*,?\s*write\s*:?\s*if\s+true|if\s+true|wildcard|unrestricted|allow\s+all|public\s+write)\b", re.IGNORECASE), " concept_open_wildcard "),
    (re.compile(r"\b(?:hardcode|hardcoded|commit|embed|inline)\b", re.IGNORECASE), " concept_hardcode "),
    (re.compile(r"\b(?:api\s+key|secret\s+key|service_role|private\s+key|access\s+token|secret)\b", re.IGNORECASE), " concept_secret "),
    (re.compile(r"\b(?:broad|generic|catchall|catch-all)\b", re.IGNORECASE), " concept_broad "),
]


def _base36_encode(num: int) -> str:
    alphabet = "0123456789abcdefghijklmnopqrstuvwxyz"
    if num <= 0:
        return "0"
    chars: list[str] = []
    while num > 0:
        num, rem = divmod(num, 36)
        chars.append(alphabet[rem])
    return "".join(reversed(chars))


def _sanitize_device_alias(raw: str | None) -> str:
    cleaned = re.sub(r"[^a-z0-9]", "", str(raw or "").lower())[:10]
    return cleaned or "dev0"


def get_device_alias(home_dir: str | Path | None = None, *, explicit_alias: str | None = None) -> str:
    """Return a privacy-safe short device alias (never uses OS hostname or username)."""
    if explicit_alias and explicit_alias.strip():
        return _sanitize_device_alias(explicit_alias)
    env_alias = os.environ.get("CRSI_DEVICE_ALIAS", "").strip()
    if env_alias:
        return _sanitize_device_alias(env_alias)
    home = resolve_home_dir(home_dir)
    dev_file = home / DEVICE_CONFIG_REL
    try:
        if dev_file.exists():
            data = json.loads(dev_file.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("device_alias"):
                return _sanitize_device_alias(str(data["device_alias"]))
        alias = "d" + secrets.token_hex(2)
        dev_file.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(dev_file, json.dumps({"device_alias": alias}, indent=2) + "\n")
        return alias
    except (OSError, json.JSONDecodeError):
        return "d" + secrets.token_hex(2)


def build_env_context(
    home_dir: str | Path | None = None,
    *,
    device_alias: str | None = None,
) -> dict[str, str]:
    """Return sanitized runtime metadata (OS, Python minor version, privacy-safe device alias)."""
    plat = sys.platform.lower()
    if plat.startswith("win"):
        os_name = "windows"
    elif plat == "darwin":
        os_name = "darwin"
    elif plat.startswith("linux"):
        os_name = "linux"
    else:
        os_name = plat
    return {
        "os": os_name,
        "python": f"{sys.version_info.major}.{sys.version_info.minor}",
        "device": get_device_alias(home_dir=home_dir, explicit_alias=device_alias),
    }


def generate_multidevice_id(
    device_alias: str | None = None,
    home_dir: str | Path | None = None,
) -> str:
    """Generate a collision-free multi-device SIM entry ID (`SIM-<dev>-<ts36>-<rand4>`)."""
    alias = get_device_alias(home_dir=home_dir, explicit_alias=device_alias)
    ts_ms = int(time.time() * 1000)
    return f"SIM-{alias}-{_base36_encode(ts_ms)}-{secrets.token_hex(2)}"

_SANITIZE_PATTERNS = [
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[REDACTED_EMAIL]"),
    (
        re.compile(
            r"[A-Za-z]:(?P<sep>[\\/])Users(?P=sep)[^\\/\s:\"*?<>|,;()\[\]'`]+"
            r"(?:[ ][^\\/\s:\"*?<>|,;()\[\]'`]+){0,2}(?=(?P=sep))"
            r"|[A-Za-z]:[\\/]Users[\\/][^\\/\s\"'`<>|]+",
            re.IGNORECASE,
        ),
        "[USER_HOME]",
    ),
    (
        re.compile(
            r"(?:/Users/|/home/)[A-Za-z0-9._-]+(?:[ ][A-Za-z0-9._-]+){0,2}(?=/)"
            r"|(?:/Users/|/home/)[A-Za-z0-9._-]+"
        ),
        "[USER_HOME]",
    ),
    (re.compile(r"(?:https?://)?\b(?:docs|drive|sheets|slides)\.google\.com/\S+", re.IGNORECASE), "[DRIVE_URL]"),
    (re.compile(r"(?<![A-Za-z0-9])(?:AIza|ghp_|sk-)[0-9A-Za-z\-_]{16,}\b"), "[REDACTED_SECRET]"),
]


def sanitize_text(text: str) -> str:
    """Strip emails, local home paths, Drive URLs, and common secrets from shared text."""
    cleaned = str(text or "").strip()
    for regex, replacement in _SANITIZE_PATTERNS:
        cleaned = regex.sub(replacement, cleaned)
    return cleaned
REQUIRED_ENTRY_FIELDS = (
    "problem_id",
    "model",
    "context",
    "target",
    "rationale",
    "predicted_outcome",
    "observed_outcome",
    "verdict",
)


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _normalize_tags(tags: Any) -> list[str]:
    if not tags:
        return []
    if isinstance(tags, str):
        raw = [t.strip() for t in tags.split(",")]
    else:
        raw = [str(t).strip() for t in tags]
    seen: list[str] = []
    for item in raw:
        norm = sanitize_text(item).lower()
        if norm and norm not in seen:
            seen.append(norm)
    return seen


def _normalize_str_list(items: Any, max_items: int = 20, max_len: int = 120) -> list[str]:
    if not items:
        return []
    if isinstance(items, str):
        raw = [items]
    elif isinstance(items, (list, tuple, set)):
        raw = list(items)
    else:
        raw = [str(items)]
    seen: list[str] = []
    for item in raw:
        cleaned = sanitize_text(str(item)).replace("\n", " ").strip()
        if max_len > 0 and len(cleaned) > max_len:
            cleaned = cleaned[: max_len - 1] + "…"
        if cleaned and cleaned not in seen:
            seen.append(cleaned)
            if len(seen) >= max_items:
                break
    return seen


def _coerce_optional_int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return int(value)


def _coerce_optional_bool(value: Any) -> bool | None:
    return bool(value) if isinstance(value, bool) else None


def _default_ledger(project_name: str, stacks: list[str] | None = None) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "project": project_name,
        "stacks": _normalize_tags(stacks or []),
        "updated_at": _now_iso(),
        "entries": [],
    }


def _markdown_path_for(ledger_path: Path) -> Path:
    return ledger_path.with_name("SIM_LEDGER.md")


_DUP_STOPWORDS = {
    "the",
    "and",
    "for",
    "with",
    "from",
    "into",
    "that",
    "this",
    "add",
    "fix",
    "use",
    "set",
    "get",
    "update",
    "change",
    "edit",
    "modify",
    "file",
}


def _tokenize(text: str) -> set[str]:
    return {tok for tok in re.findall(r"[a-z0-9_]+", text.lower()) if len(tok) > 2}


def _tokenize_rationale(text: str) -> set[str]:
    tokens = _tokenize(text)
    filtered = tokens - _DUP_STOPWORDS
    return filtered or tokens


_NEGATION_RE = re.compile(r"\b(?:not|never|don't|dont|do\s+not|cannot|can't|cant|without|no)\b", re.IGNORECASE)
_POLARITY_AXES: tuple[tuple[str, re.Pattern[str], re.Pattern[str]], ...] = (
    (
        "enable_disable",
        re.compile(r"\b(?:enable|enabling|enabled|activate|turn\s+on|switch\s+on|enforce|require)\b", re.IGNORECASE),
        re.compile(r"\b(?:disable|disabling|disabled|deactivate|turn\s+off|switch\s+off|bypass|skip|suppress|ignore)\b", re.IGNORECASE),
    ),
    (
        "allow_deny",
        re.compile(r"\b(?:allow|permit|grant|accept|whitelist)\b", re.IGNORECASE),
        re.compile(r"\b(?:deny|block|reject|forbid|disallow|blacklist|revoke)\b", re.IGNORECASE),
    ),
    (
        "add_remove",
        re.compile(r"\b(?:add|adding|added|insert|include|keep|retain|preserve)\b", re.IGNORECASE),
        re.compile(r"\b(?:remove|removing|removed|delete|drop|strip|omit|exclude)\b", re.IGNORECASE),
    ),
    (
        "increase_decrease",
        re.compile(r"\b(?:increase|raise|boost|expand|higher|more|widen|strict|stricter)\b", re.IGNORECASE),
        re.compile(r"\b(?:decrease|lower|reduce|shrink|smaller|fewer|narrow|relax|loosen)\b", re.IGNORECASE),
    ),
    (
        "true_false",
        re.compile(r"\btrue\b", re.IGNORECASE),
        re.compile(r"\bfalse\b", re.IGNORECASE),
    ),
)


def _extract_polarity(text: str) -> dict[str, int]:
    """Extract coarse directional polarity (+1 / -1) across engineering antonym axes."""
    raw = str(text or "")
    out: dict[str, int] = {}
    for axis, pos_re, neg_re in _POLARITY_AXES:
        has_pos = bool(pos_re.search(raw))
        has_neg = bool(neg_re.search(raw))
        if has_pos and not has_neg:
            out[axis] = 1
        elif has_neg and not has_pos:
            out[axis] = -1
    out["negated"] = -1 if _NEGATION_RE.search(raw) else 1
    return out


def _has_opposite_polarity(text_a: str, text_b: str) -> bool:
    """Return True when two rationales express opposing engineering actions (e.g. Enable vs Disable)."""
    pol_a = _extract_polarity(text_a)
    pol_b = _extract_polarity(text_b)
    for axis, _, _ in _POLARITY_AXES:
        va = pol_a.get(axis)
        vb = pol_b.get(axis)
        if va is not None and vb is not None and va != vb:
            return True
    # Also guard explicit negation flips ("do not disable X" vs "disable X")
    if pol_a.get("negated") != pol_b.get("negated"):
        return True
    return False


def is_rejection_resolved(entry: dict[str, Any], idx: int, entries: list[dict[str, Any]]) -> bool:
    """Determine if a Rejected entry at `idx` was resolved by a later Accepted entry.

    Checks explicit `resolves_ids` first (any later Accepted entry listing this entry's ID),
    then falls back to the legacy heuristic (a later Accepted entry with the same `problem_id`
    and no conflicting explicit `resolves_ids` that excludes this entry).
    """
    if entry.get("verdict") != "Rejected":
        return False
    eid = str(entry.get("id") or "").strip()
    pid = str(entry.get("problem_id") or "").strip()

    for later in entries[idx + 1 :]:
        if later.get("verdict") != "Accepted":
            continue
        resolves = [str(r).strip() for r in (later.get("resolves_ids") or []) if str(r).strip()]
        if resolves:
            if eid and eid in resolves:
                return True
            continue
        if pid and str(later.get("problem_id") or "").strip() == pid:
            return True
    return False


def _semantic_concept_tokens(text: str) -> set[str]:
    """Normalize common engineering paraphrases into canonical concept tokens."""
    expanded = str(text or "")
    for pattern, token in _SEMANTIC_PHRASE_MAP:
        expanded = pattern.sub(token, expanded)
    tokens = _tokenize(expanded)
    filtered = tokens - _DUP_STOPWORDS
    return filtered or tokens


def load_ledger(ledger_path: str | Path) -> dict[str, Any]:
    """Load a SIM ledger JSON file and normalize top-level keys."""
    path = Path(ledger_path)
    if not path.exists():
        raise FileNotFoundError(f"SIM ledger not found: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if "entries" not in data or not isinstance(data["entries"], list):
        raise ValueError(f"Invalid SIM ledger schema in {path}: missing 'entries' list")
    data.setdefault("schema_version", SCHEMA_VERSION)
    data.setdefault("project", path.parent.name)
    data.setdefault("stacks", [])
    data.setdefault("updated_at", _now_iso())
    return data


def render_markdown(data: dict[str, Any]) -> str:
    """Render a SIM ledger dictionary as a readable Markdown report."""
    entries: list[dict[str, Any]] = data.get("entries", [])
    accepted = sum(1 for e in entries if e.get("verdict") == "Accepted")
    rejected = sum(1 for e in entries if e.get("verdict") == "Rejected")
    baselines = sum(1 for e in entries if e.get("verdict") == "Baseline")
    stacks = data.get("stacks") or []

    lines = [
        f"# Self-Improvement Memory (SIM) Ledger — {data.get('project', 'Project')}",
        "",
        f"- **Schema Version:** `{data.get('schema_version', SCHEMA_VERSION)}`",
        f"- **Last Updated:** `{data.get('updated_at', '')}`",
        f"- **Totals:** {len(entries)} entries ({accepted} Accepted, {rejected} Rejected, {baselines} Baseline)",
    ]
    if stacks:
        lines.append(f"- **Detected Stacks:** `{', '.join(stacks)}`")
    lines.append("")

    if not entries:
        lines.append("_No experiments recorded yet. Run a CRSI cycle to log your first entry._")
        lines.append("")
        return "\n".join(lines)

    lines.extend(
        [
            "## Experiment History",
            "",
            "| ID | Problem ID | Verdict | Score (Base -> Cand) | Delta | Model | Target | Rationale | Observed |",
            "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
        ]
    )

    for entry in entries:
        base = entry.get("baseline_score")
        cand = entry.get("candidate_score")
        delta = entry.get("score_delta")
        score_str = f"{base:.3f} -> {cand:.3f}" if isinstance(base, (int, float)) and isinstance(cand, (int, float)) else "-"
        delta_str = f"{delta:+.3f}" if isinstance(delta, (int, float)) else "-"
        row = [
            str(entry.get("id", "")),
            f"`{entry.get('problem_id', '')}`",
            f"**{entry.get('verdict', '')}**",
            score_str,
            delta_str,
            str(entry.get("model", "")),
            f"`{entry.get('target', '')}`",
            _escape_md(str(entry.get("rationale", ""))),
            _escape_md(str(entry.get("observed_outcome", ""))),
        ]
        lines.append("| " + " | ".join(row) + " |")

    rejected_entries = [e for e in entries if e.get("verdict") == "Rejected"]
    if rejected_entries:
        lines.extend(["", "## Rejected Approaches (Do Not Repeat Blindly)", ""])
        for entry in rejected_entries:
            lines.append(
                f"- **{entry.get('id')}** (`{entry.get('problem_id')}` on `{entry.get('model')}`): "
                f"{entry.get('rationale')} — *Observed:* {entry.get('observed_outcome')}"
            )

    lines.append("")
    return "\n".join(lines)


def _escape_md(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ").strip()


def atomic_write_text(path: str | Path, content: str, encoding: str = "utf-8") -> Path:
    """Write text atomically via a same-directory temporary file and os.replace()."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            dir=str(target.parent),
            prefix=f".{target.name}.",
            suffix=".tmp",
            encoding=encoding,
            delete=False,
        ) as fh:
            tmp_path = Path(fh.name)
            fh.write(content)
            fh.flush()
            try:
                os.fsync(fh.fileno())
            except OSError:
                pass

        last_err: OSError | None = None
        for attempt in range(20):
            try:
                os.replace(tmp_path, target)
                tmp_path = None
                break
            except PermissionError as exc:
                last_err = exc
                time.sleep(min(0.05, 0.01 * (attempt + 1)))
        if tmp_path is not None and last_err is not None:
            raise last_err
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
    return target


def _is_pid_alive(pid: int) -> bool:
    """Best-effort cross-platform process liveness check for PID-aware stale-lock recovery."""
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            import ctypes

            SYNCHRONIZE = 0x00100000
            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            handle = ctypes.windll.kernel32.OpenProcess(
                SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION,
                False,
                int(pid),
            )
            if not handle:
                return False
            try:
                exit_code = ctypes.c_ulong()
                STILL_ACTIVE = 259
                if ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                    return int(exit_code.value) == STILL_ACTIVE
                return True
            finally:
                ctypes.windll.kernel32.CloseHandle(handle)
        except Exception:  # noqa: BLE001
            return False
    try:
        os.kill(int(pid), 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def _read_lock_pid(lpath: Path) -> int | None:
    try:
        text = lpath.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None
    match = re.search(r"\bpid=(\d+)\b", text)
    if not match:
        return None
    try:
        return int(match.group(1))
    except ValueError:
        return None


@contextmanager
def file_lock(
    lock_path: str | Path,
    timeout: float = 5.0,
    stale_seconds: float = 30.0,
) -> Iterator[None]:
    """Cross-platform exclusive lockfile with PID-aware stale-lock recovery."""
    lpath = Path(lock_path)
    lpath.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + max(0.05, float(timeout))
    fd: int | None = None
    nt_perm_retries = 0

    while True:
        try:
            fd = os.open(str(lpath), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            try:
                os.write(fd, f"pid={os.getpid()} time={_now_iso()}\n".encode("utf-8"))
            finally:
                os.close(fd)
                fd = None
            break
        except PermissionError:
            if os.name == "nt" and nt_perm_retries < 25 and time.monotonic() < deadline:
                nt_perm_retries += 1
                time.sleep(0.01)
                continue
            raise
        except FileExistsError:
            try:
                age = time.time() - lpath.stat().st_mtime
                if age >= stale_seconds:
                    owner_pid = _read_lock_pid(lpath)
                    if owner_pid is None or not _is_pid_alive(owner_pid):
                        lpath.unlink(missing_ok=True)
                        continue
            except OSError:
                continue
            if time.monotonic() >= deadline:
                raise TimeoutError(f"Timed out waiting for lock: {lpath}")
            time.sleep(0.02)

    try:
        yield
    finally:
        for _ in range(5):
            try:
                lpath.unlink(missing_ok=True)
                break
            except PermissionError:
                time.sleep(0.01)
            except OSError:
                break


def mutate_ledger(
    ledger_path: str | Path,
    mutator: Any,
    *,
    sync_markdown: bool = True,
) -> Any:
    """Execute a read-modify-write ledger mutation atomically under the shared ledger lock."""
    path = Path(ledger_path).resolve()
    with file_lock(path.with_name(LEDGER_LOCK_FILENAME)):
        data = load_ledger(path) if path.exists() else _default_ledger(path.parent.name)
        result = mutator(data)
        save_ledger(path, data, sync_markdown=sync_markdown)
    return result


def save_ledger(ledger_path: str | Path, data: dict[str, Any], sync_markdown: bool = True) -> Path:
    """Atomically save sim_ledger.json and optionally regenerate sibling SIM_LEDGER.md."""
    path = Path(ledger_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data["updated_at"] = _now_iso()
    atomic_write_text(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    if sync_markdown:
        atomic_write_text(_markdown_path_for(path), render_markdown(data))
    return path


def init_ledger(
    project_dir: str | Path,
    project_name: str | None = None,
    force: bool = False,
    stacks: list[str] | None = None,
) -> Path:
    """Initialize sim_ledger.json and SIM_LEDGER.md inside project_dir (under shared ledger lock)."""
    root = Path(project_dir)
    root.mkdir(parents=True, exist_ok=True)
    ledger_path = root / "sim_ledger.json"
    with file_lock(ledger_path.with_name(LEDGER_LOCK_FILENAME)):
        if ledger_path.exists() and not force:
            data = load_ledger(ledger_path)
            changed = False
            if stacks:
                old_stacks = list(data.get("stacks") or [])
                merged_stacks = _normalize_tags([*old_stacks, *stacks])
                if merged_stacks != old_stacks:
                    data["stacks"] = merged_stacks
                    changed = True
            if changed or not _markdown_path_for(ledger_path).exists():
                save_ledger(ledger_path, data, sync_markdown=True)
            return ledger_path
        data = _default_ledger(project_name or root.resolve().name, stacks=stacks)
        return save_ledger(ledger_path, data, sync_markdown=True)


def append_entry(ledger_path: str | Path, entry: dict[str, Any]) -> dict[str, Any]:
    """Validate and append one experiment record to sim_ledger.json."""
    missing = [field for field in REQUIRED_ENTRY_FIELDS if not str(entry.get(field, "")).strip()]
    if missing:
        raise ValueError(f"Missing required SIM entry fields: {', '.join(missing)}")

    verdict = str(entry["verdict"])
    if verdict not in VALID_VERDICTS:
        raise ValueError(f"Invalid verdict '{verdict}'. Must be one of: {', '.join(VALID_VERDICTS)}")

    path = Path(ledger_path)
    with file_lock(path.with_name(LEDGER_LOCK_FILENAME)):
        data = load_ledger(path) if path.exists() else _default_ledger(path.parent.name)
        entries = data["entries"]

        next_num = len(entries) + 1
        existing_ids = {e.get("id") for e in entries}
        while f"SIM-{next_num:04d}" in existing_ids:
            next_num += 1

        id_mode = str(entry.get("id_mode") or data.get("id_mode") or os.environ.get("CRSI_ID_MODE") or "").strip().lower()
        explicit_id = entry.get("id")
        if explicit_id:
            entry_id = str(explicit_id).strip()
        elif id_mode == "multi-device":
            entry_id = generate_multidevice_id(device_alias=entry.get("device_alias"))
            while entry_id in existing_ids:
                entry_id = generate_multidevice_id(device_alias=entry.get("device_alias"))
        else:
            entry_id = f"SIM-{next_num:04d}"

        base = entry.get("baseline_score")
        cand = entry.get("candidate_score")
        delta = entry.get("score_delta")
        if delta is None and isinstance(base, (int, float)) and isinstance(cand, (int, float)):
            delta = round(float(cand) - float(base), 6)

        stack_tags = _normalize_tags(entry.get("stack_tags") or data.get("stacks") or [])
        env_ctx = entry.get("env_context")
        if not isinstance(env_ctx, dict):
            env_ctx = build_env_context(device_alias=entry.get("device_alias"))

        record = {
            "id": entry_id,
            "timestamp": entry.get("timestamp") or _now_iso(),
            "project": entry.get("project") or data.get("project", path.parent.name),
            "problem_id": str(entry["problem_id"]).strip(),
            "stack_tags": stack_tags,
            "model": str(entry["model"]).strip(),
            "context": str(entry["context"]).strip(),
            "target": str(entry["target"]).strip(),
            "rationale": str(entry["rationale"]).strip(),
            "predicted_outcome": str(entry["predicted_outcome"]).strip(),
            "observed_outcome": str(entry["observed_outcome"]).strip(),
            "baseline_score": float(base) if isinstance(base, (int, float)) else None,
            "candidate_score": float(cand) if isinstance(cand, (int, float)) else None,
            "score_delta": float(delta) if isinstance(delta, (int, float)) else None,
            "verdict": verdict,
            "synced_to_cloud": bool(entry.get("synced_to_cloud", False)),
            "notes": str(entry.get("notes", "")).strip(),
            "eval_duration_ms": _coerce_optional_int(entry.get("eval_duration_ms")),
            "eval_exit_code": _coerce_optional_int(entry.get("eval_exit_code")),
            "gate": str(entry["gate"]).strip() if entry.get("gate") else None,
            "reverted": _coerce_optional_bool(entry.get("reverted")),
            "files_changed": _coerce_optional_int(entry.get("files_changed")),
            "lines_added": _coerce_optional_int(entry.get("lines_added")),
            "lines_removed": _coerce_optional_int(entry.get("lines_removed")),
            "failure_signatures": [sanitize_text(s) for s in _normalize_str_list(entry.get("failure_signatures"))],
            "blocking_failures": [sanitize_text(s) for s in _normalize_str_list(entry.get("blocking_failures"))],
            "env_context": env_ctx,
        }
        if entry.get("backfilled"):
            record["backfilled"] = True
        resolves_ids = _normalize_str_list(entry.get("resolves_ids"))
        if resolves_ids:
            record["resolves_ids"] = resolves_ids

        data["schema_version"] = SCHEMA_VERSION
        entries.append(record)
        save_ledger(path, data, sync_markdown=True)
    return record


def migrate_ledger(ledger_path: str | Path) -> dict[str, Any]:
    """Upgrade a v1.0/v1.1 sim_ledger.json in place to current SCHEMA_VERSION (v1.2)."""
    path = Path(ledger_path).resolve()
    with file_lock(path.with_name(LEDGER_LOCK_FILENAME)):
        data = load_ledger(path)
        previous_version = str(data.get("schema_version") or "1.0")
        entries = data.get("entries") or []
        upgraded_entries = 0
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            changed = False
            for key, default in (
                ("eval_duration_ms", None),
                ("eval_exit_code", None),
                ("gate", None),
                ("reverted", None),
                ("files_changed", None),
                ("lines_added", None),
                ("lines_removed", None),
                ("failure_signatures", []),
                ("blocking_failures", []),
            ):
                if key not in entry:
                    entry[key] = list(default) if isinstance(default, list) else default
                    changed = True
            if changed:
                upgraded_entries += 1
        md_path = _markdown_path_for(path)
        if previous_version != SCHEMA_VERSION or upgraded_entries > 0 or not md_path.exists():
            data["schema_version"] = SCHEMA_VERSION
            save_ledger(path, data, sync_markdown=True)

    try:
        from crsi_kit.memory_index import rebuild_index

        rebuild_index(path.parent, ledger_name=path.name)
    except Exception:  # noqa: BLE001
        pass

    return {
        "ledger": str(path),
        "from_version": previous_version,
        "to_version": SCHEMA_VERSION,
        "entry_count": len(entries),
        "upgraded_entries": upgraded_entries,
    }


def check_unlogged_changes(
    project_dir: str | Path = ".",
    *,
    strict: bool = False,
    staged_only: bool = False,
    ledger_name: str = "sim_ledger.json",
) -> dict[str, Any]:
    """Compare modified Git files since HEAD against new SIM ledger entries."""
    root = Path(project_dir).resolve()
    effective_strict = bool(strict or os.environ.get("CRSI_HOOK_STRICT", "").strip() == "1")
    git_bin = shutil.which("git")
    if not git_bin:
        return {
            "status": "ok",
            "strict": effective_strict,
            "changed_files": [],
            "new_sim_entries": 0,
            "message": "git not found on PATH; skipping log-check.",
        }

    def _git(args: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [git_bin, *args],
            cwd=str(root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
        )

    top = _git(["rev-parse", "--show-toplevel"])
    if top.returncode != 0:
        return {
            "status": "ok",
            "strict": effective_strict,
            "changed_files": [],
            "new_sim_entries": 0,
            "message": "Not inside a Git repository; skipping log-check.",
        }

    ledger_skip = {ledger_name, _markdown_path_for(Path(ledger_name)).name}
    changed: set[str] = set()
    staged_proc = _git(["diff", "--cached", "--name-only"])
    if staged_proc.returncode == 0:
        for line in staged_proc.stdout.splitlines():
            rel = line.strip().replace("\\", "/")
            if rel and rel not in ledger_skip:
                changed.add(rel)
    if not staged_only:
        wt_proc = _git(["diff", "--name-only"])
        if wt_proc.returncode == 0:
            for line in wt_proc.stdout.splitlines():
                rel = line.strip().replace("\\", "/")
                if rel and rel not in ledger_skip:
                    changed.add(rel)

    changed_list = sorted(changed)
    ledger_path = root / ledger_name
    current_count = 0
    if ledger_path.exists():
        try:
            current_count = len(load_ledger(ledger_path).get("entries") or [])
        except (OSError, ValueError):
            current_count = 0

    head_count = 0
    has_head = _git(["rev-parse", "--verify", "HEAD"]).returncode == 0
    if has_head:
        show = _git(["show", f"HEAD:{ledger_name}"])
        if show.returncode == 0 and show.stdout.strip():
            try:
                head_data = json.loads(show.stdout)
                head_count = len(head_data.get("entries") or [])
            except json.JSONDecodeError:
                head_count = 0

    new_entries = max(0, current_count - head_count)
    if not changed_list:
        return {
            "status": "ok",
            "strict": effective_strict,
            "changed_files": [],
            "new_sim_entries": new_entries,
            "message": "No non-ledger tracked code changes detected.",
        }
    if new_entries > 0:
        return {
            "status": "ok",
            "strict": effective_strict,
            "changed_files": changed_list,
            "new_sim_entries": new_entries,
            "message": f"OK: {len(changed_list)} file(s) changed with {new_entries} new SIM entry(ies) logged.",
        }
    status = "blocked" if effective_strict else "warn"
    return {
        "status": status,
        "strict": effective_strict,
        "changed_files": changed_list,
        "new_sim_entries": 0,
        "message": (
            f"{status.upper()}: {len(changed_list)} file(s) changed since HEAD with 0 new SIM entries in {ledger_name}. "
            "Route edits through `crsi-run` (or bypass trivial typo commits with `git commit --no-verify`)."
        ),
    }


def compute_dogfooding_coverage(
    project_dir: str | Path = ".",
    *,
    ledger_name: str = "sim_ledger.json",
    since_commit: str | None = None,
) -> dict[str, Any]:
    """Measure % of Git commits since sim_ledger.json was first tracked that updated the ledger."""
    root = Path(project_dir).resolve()
    git_bin = shutil.which("git")
    if not git_bin:
        return {"available": False, "reason": "git not on PATH"}

    def _git(args: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [git_bin, *args],
            cwd=str(root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
        )

    if _git(["rev-parse", "--verify", "HEAD"]).returncode != 0:
        return {"available": False, "reason": "no git commits yet"}

    anchor = since_commit
    if not anchor:
        first_proc = _git(["log", "--diff-filter=A", "--format=%H", "--", ledger_name])
        lines = [ln.strip() for ln in first_proc.stdout.splitlines() if ln.strip()]
        if not lines:
            return {"available": False, "reason": f"{ledger_name} is not yet tracked in Git history"}
        anchor = lines[-1]

    all_commits_proc = _git(["log", "--format=%H", f"{anchor}^..HEAD"])
    if all_commits_proc.returncode != 0:
        # Anchor is root commit
        all_commits_proc = _git(["log", "--format=%H", "HEAD"])
    all_commits = [ln.strip() for ln in all_commits_proc.stdout.splitlines() if ln.strip()]

    ledger_commits_proc = _git(["log", "--format=%H", f"{anchor}^..HEAD", "--", ledger_name])
    if ledger_commits_proc.returncode != 0:
        ledger_commits_proc = _git(["log", "--format=%H", "HEAD", "--", ledger_name])
    ledger_commits = set(ln.strip() for ln in ledger_commits_proc.stdout.splitlines() if ln.strip())

    covered = sum(1 for sha in all_commits if sha in ledger_commits)
    total = len(all_commits)
    pct = round((covered / total) * 100.0, 1) if total else 0.0
    return {
        "available": True,
        "since_commit": anchor[:7],
        "commits_total": total,
        "commits_with_sim": covered,
        "coverage_pct": pct,
        "uncovered_commits": [sha[:7] for sha in all_commits if sha not in ledger_commits],
    }


def find_prior_attempts(
    ledger_path: str | Path,
    problem_id: str | None = None,
    verdict: str | None = None,
    stack: str | None = None,
) -> list[dict[str, Any]]:
    """Return prior SIM entries filtered by problem_id, verdict, and/or stack tag."""
    data = load_ledger(ledger_path)
    results = data["entries"]
    if problem_id:
        results = [e for e in results if e.get("problem_id") == problem_id]
    if verdict:
        results = [e for e in results if e.get("verdict") == verdict]
    if stack:
        wanted = stack.strip().lower()
        results = [e for e in results if wanted in _normalize_tags(e.get("stack_tags", []))]
    return results


def check_duplicate_rejection(
    ledger_path: str | Path,
    problem_id: str,
    rationale: str,
    target: str = "",
    similarity_threshold: float = 0.6,
    semantic_threshold: float = 0.55,
) -> list[dict[str, Any]]:
    """Find prior Rejected entries under the same problem_id via lexical + semantic concept overlap."""
    _ = target  # Retained for API compatibility; target path tokens must not inflate rationale similarity.
    rejected = find_prior_attempts(ledger_path, problem_id=problem_id, verdict="Rejected")
    if not rejected:
        return []

    candidate_tokens = _tokenize_rationale(rationale)
    candidate_concepts = _semantic_concept_tokens(rationale)
    if not candidate_tokens and not candidate_concepts:
        return []

    matches: list[dict[str, Any]] = []
    for entry in rejected:
        prior_text = str(entry.get("rationale", ""))
        if _has_opposite_polarity(rationale, prior_text):
            continue
        prior_tokens = _tokenize_rationale(prior_text)
        lexical_sim = (
            len(candidate_tokens & prior_tokens) / len(candidate_tokens | prior_tokens)
            if candidate_tokens and prior_tokens
            else 0.0
        )
        if lexical_sim >= similarity_threshold:
            matches.append(entry)
            continue

        prior_concepts = _semantic_concept_tokens(prior_text)
        if candidate_concepts and prior_concepts:
            shared = candidate_concepts & prior_concepts
            semantic_sim = len(shared) / len(candidate_concepts | prior_concepts)
            # Require at least 2 shared concepts/tokens so single-word coincidences never false-block
            if len(shared) >= 2 and semantic_sim >= semantic_threshold:
                matches.append(entry)
    return matches


def merge_ledgers(
    primary_ledger_path: str | Path,
    other_ledger_path: str | Path,
) -> dict[str, Any]:
    """Union two SIM ledgers by entry ID (multi-device safe), sort chronologically, and rebuild index."""
    primary = Path(primary_ledger_path).resolve()
    other = Path(other_ledger_path).resolve()
    other_data = load_ledger(other)

    with file_lock(primary.with_name(LEDGER_LOCK_FILENAME)):
        base_data = load_ledger(primary) if primary.exists() else _default_ledger(primary.parent.name)
        by_id: dict[str, dict[str, Any]] = {}
        for entry in base_data.get("entries") or []:
            eid = str(entry.get("id") or "").strip()
            if eid:
                by_id[eid] = entry

        added = 0
        updated = 0
        for entry in other_data.get("entries") or []:
            eid = str(entry.get("id") or "").strip()
            if not eid:
                continue
            if eid not in by_id:
                by_id[eid] = entry
                added += 1
            elif str(entry.get("timestamp") or "") > str(by_id[eid].get("timestamp") or ""):
                by_id[eid] = entry
                updated += 1

        merged_entries = sorted(
            by_id.values(),
            key=lambda item: (str(item.get("timestamp") or ""), str(item.get("id") or "")),
        )
        base_data["entries"] = merged_entries
        base_data["stacks"] = _normalize_tags([*(base_data.get("stacks") or []), *(other_data.get("stacks") or [])])
        base_data["schema_version"] = SCHEMA_VERSION
        save_ledger(primary, base_data, sync_markdown=True)

    try:
        from crsi_kit.memory_index import rebuild_index

        rebuild_index(primary.parent, ledger_name=primary.name)
    except Exception:  # noqa: BLE001
        pass

    return {
        "primary": str(primary),
        "other": str(other),
        "total_entries": len(merged_entries),
        "added": added,
        "updated": updated,
    }


LEARNED_RULES_START = "<!-- CRSI-LEARNED-RULES:START -->"
LEARNED_RULES_END = "<!-- CRSI-LEARNED-RULES:END -->"


def _sanitize_promoted_text(text: str, max_len: int | None = None) -> str:
    """Strip HTML comments, code fences, heading markers, and newlines from promoted Markdown text."""
    cleaned = sanitize_text(str(text or ""))
    cleaned = cleaned.replace("<!--", "").replace("-->", "").replace("```", "`")
    cleaned = re.sub(r"[\r\n]+", " ", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
    cleaned = cleaned.lstrip("#>-* ").strip()
    if max_len is not None and len(cleaned) > max_len:
        cleaned = cleaned[: max(0, max_len - 3)] + "..."
    return cleaned


def promote_lesson(
    ledger_path: str | Path,
    sim_id: str,
    *,
    target_file: str | Path | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Graduate a proven SIM entry into a managed Learned Rules bullet in AGENTS.md (idempotent)."""
    lpath = Path(ledger_path).resolve()
    data = load_ledger(lpath)
    wanted_id = str(sim_id).strip()
    match = next((e for e in (data.get("entries") or []) if str(e.get("id") or "").strip() == wanted_id), None)
    if match is None:
        raise KeyError(f"SIM entry '{wanted_id}' not found in {lpath}")

    dest = Path(target_file).resolve() if target_file else (lpath.parent / "AGENTS.md")
    verdict = str(match.get("verdict") or "")
    if verdict not in ("Accepted", "Rejected"):
        raise ValueError(
            f"Cannot promote SIM entry '{wanted_id}' with verdict '{verdict}': only Accepted or Rejected entries can be promoted."
        )
    pid = _sanitize_promoted_text(str(match.get("problem_id") or "GENERAL"), max_len=80) or "GENERAL"
    rationale = _sanitize_promoted_text(str(match.get("rationale") or ""), max_len=240)
    observed = _sanitize_promoted_text(str(match.get("observed_outcome") or ""), max_len=120)
    if verdict == "Rejected":
        bullet = f"- **[{wanted_id} · `{pid}`]** Avoid: {rationale} _(pitfall: {observed})_"
    else:
        bullet = f"- **[{wanted_id} · `{pid}`]** Do: {rationale} _(verified: {observed})_"

    before = dest.read_text(encoding="utf-8", errors="replace") if dest.exists() else ""
    id_marker = f"**[{wanted_id} "

    if LEARNED_RULES_START in before and LEARNED_RULES_END in before:
        s_idx = before.index(LEARNED_RULES_START) + len(LEARNED_RULES_START)
        e_idx = before.index(LEARNED_RULES_END)
        inner = before[s_idx:e_idx]
        inner_lines = [
            ln for ln in inner.splitlines()
            if "_Use `crsi-sim promote" not in ln
        ]
        replaced = False
        new_inner_lines: list[str] = []
        for ln in inner_lines:
            if id_marker in ln:
                new_inner_lines.append(bullet)
                replaced = True
            else:
                new_inner_lines.append(ln)
        if not replaced:
            if not any("## Learned Rules" in ln for ln in new_inner_lines):
                new_inner_lines = ["", "## Learned Rules (Promoted from SIM)", "", *new_inner_lines]
            # Trim trailing blank lines before appending bullet
            while new_inner_lines and not new_inner_lines[-1].strip():
                new_inner_lines.pop()
            new_inner_lines.append(bullet)
        body = "\n".join(new_inner_lines).strip("\n")
        after = before[:s_idx] + "\n" + body + "\n" + before[e_idx:]
        action = "updated" if replaced else "added"
    else:
        block = (
            f"{LEARNED_RULES_START}\n"
            "## Learned Rules (Promoted from SIM)\n\n"
            f"{bullet}\n"
            f"{LEARNED_RULES_END}\n"
        )
        after = (before.rstrip() + "\n\n" + block) if before.strip() else block
        action = "added"

    diff_text = "".join(
        difflib.unified_diff(
            before.splitlines(keepends=True),
            after.splitlines(keepends=True),
            fromfile=dest.name,
            tofile=dest.name,
        )
    )
    if not dry_run:
        dest.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(dest, after)

    return {
        "sim_id": wanted_id,
        "verdict": verdict,
        "target_file": str(dest),
        "action": action,
        "dry_run": bool(dry_run),
        "bullet": bullet,
        "diff": diff_text,
    }


GLOBAL_LESSONS_LOCK_FILENAME = ".crsi_lessons.lock"


def global_lessons_path(home_dir: str | Path | None = None) -> Path:
    """Return path to the user-level sanitized cross-project lessons cache."""
    base = resolve_home_dir(home_dir)
    return base / GLOBAL_LESSONS_REL


def global_lessons_lock_path(home_dir: str | Path | None = None) -> Path:
    """Return the single canonical lock file path guarding ~/.crsi/lessons.jsonl."""
    return global_lessons_path(home_dir).with_name(GLOBAL_LESSONS_LOCK_FILENAME)


def _load_global_lessons(home_dir: str | Path | None = None) -> list[dict[str, Any]]:
    path = global_lessons_path(home_dir)
    try:
        if not path.exists():
            return []
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, PermissionError):
        return []
    lessons: list[dict[str, Any]] = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
            if isinstance(obj, dict):
                lessons.append(obj)
        except json.JSONDecodeError:
            continue
    return lessons


def mutate_global_lessons(
    mutator: Callable[[list[dict[str, Any]]], tuple[list[dict[str, Any]], Any]],
    *,
    home_dir: str | Path | None = None,
) -> Any:
    """Atomically lock, load, mutate, and replace ~/.crsi/lessons.jsonl under the unified lock."""
    path = global_lessons_path(home_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    with file_lock(global_lessons_lock_path(home_dir)):
        existing = _load_global_lessons(home_dir)
        updated, result = mutator(existing)
        content = "\n".join(json.dumps(item, ensure_ascii=False) for item in updated) + ("\n" if updated else "")
        atomic_write_text(path, content)
        return result


def record_global_lesson(
    entry: dict[str, Any],
    home_dir: str | Path | None = None,
) -> dict[str, Any] | None:
    """Atomically append a sanitized Accepted/Rejected lesson to ~/.crsi/lessons.jsonl (fail-safe on PermissionError)."""
    verdict = str(entry.get("verdict", ""))
    if verdict not in ("Accepted", "Rejected"):
        return None

    raw_target = str(entry.get("target", "")).split(",")[0].strip()
    lesson = {
        "timestamp": entry.get("timestamp") or _now_iso(),
        "problem_id": str(entry.get("problem_id", "")).strip(),
        "stack_tags": _normalize_tags(entry.get("stack_tags") or []),
        "verdict": verdict,
        "score_delta": entry.get("score_delta"),
        "target_type": Path(raw_target).name or "harness",
        "rationale": sanitize_text(str(entry.get("rationale", ""))),
        "observed_outcome": sanitize_text(str(entry.get("observed_outcome", ""))),
        "failure_signatures": _normalize_str_list(entry.get("failure_signatures")),
    }

    dedupe_key = (lesson["problem_id"], lesson["verdict"], lesson["rationale"].lower())

    def _append_if_new(existing: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        for item in existing:
            item_key = (
                str(item.get("problem_id", "")),
                str(item.get("verdict", "")),
                str(item.get("rationale", "")).lower(),
            )
            if item_key == dedupe_key:
                return existing, item
        return [*existing, lesson], lesson

    try:
        return mutate_global_lessons(_append_if_new, home_dir=home_dir)
    except (OSError, PermissionError, TimeoutError):
        return None


def query_global_lessons(
    stacks: list[str] | None = None,
    verdict: str | None = None,
    limit: int = 5,
    home_dir: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Query ~/.crsi/lessons.jsonl for sanitized lessons matching any stack tag."""
    lessons = _load_global_lessons(home_dir)
    if not lessons:
        return []
    if verdict:
        lessons = [item for item in lessons if item.get("verdict") == verdict]

    wanted = set(_normalize_tags(stacks or []))
    if wanted:
        scored: list[tuple[int, int, dict[str, Any]]] = []
        for idx, item in enumerate(lessons):
            tags = set(_normalize_tags(item.get("stack_tags") or []))
            overlap = len(wanted & tags)
            if overlap > 0:
                scored.append((overlap, idx, item))
        scored.sort(key=lambda pair: (pair[0], pair[1]), reverse=True)
        return [item for _, _, item in scored[:limit]]

    return list(reversed(lessons))[:limit]


def _build_cli() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Manage CRSI Self-Improvement Memory (SIM) ledger.")
    parser.add_argument("--ledger", default="sim_ledger.json", help="Path to sim_ledger.json")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Initialize sim_ledger.json and SIM_LEDGER.md")
    p_init.add_argument("--dir", default=".", help="Project directory")
    p_init.add_argument("--name", default=None, help="Project display name")
    p_init.add_argument("--stacks", nargs="*", default=None, help="Stack tags")
    p_init.add_argument("--force", action="store_true", help="Overwrite existing sim_ledger.json")

    p_list = sub.add_parser("list", help="List entries in the ledger")
    p_list.add_argument("--problem-id", default=None, help="Filter by problem_id")
    p_list.add_argument("--verdict", default=None, choices=VALID_VERDICTS, help="Filter by verdict")
    p_list.add_argument("--stack", default=None, help="Filter by stack tag (e.g., typescript, supabase)")

    p_check = sub.add_parser("check", help="Check if a proposed rationale duplicates a Rejected attempt")
    p_check.add_argument("--problem-id", required=True)
    p_check.add_argument("--rationale", required=True)
    p_check.add_argument("--target", default="")

    p_search = sub.add_parser("search", help="Search SIM memory (and optional cross-project lessons) using BM25")
    p_search.add_argument("query", nargs="?", default="", help="Search terms, error signature, file path, or problem_id")
    p_search.add_argument("--verdict", default=None, choices=VALID_VERDICTS, help="Filter by verdict")
    p_search.add_argument("--stack", default=None, help="Filter by stack tag")
    p_search.add_argument("--include-global", action="store_true", help="Also search ~/.crsi/lessons.jsonl")
    p_search.add_argument("--limit", type=int, default=5, help="Max results to return (default: 5)")
    p_search.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_advise = sub.add_parser("advise", help="Score pre-edit risk and recommend CRSI safeguards before modifying files")
    p_advise.add_argument("--target", nargs="+", required=True, help="Target file(s) you plan to edit")
    p_advise.add_argument("--rationale", required=True, help="Planned change rationale")
    p_advise.add_argument("--problem-id", default=None, help="Optional problem_id")
    p_advise.add_argument("--local-only", action="store_true", help="Skip cross-project ~/.crsi/lessons.jsonl")
    p_advise.add_argument("--no-ml", action="store_true", help="Disable optional statistical/ML risk blending")
    p_advise.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    sub.add_parser("render", help="Regenerate SIM_LEDGER.md from sim_ledger.json")
    sub.add_parser("migrate", help="Upgrade sim_ledger.json to schema v1.2, regenerate SIM_LEDGER.md, and rebuild search index")

    p_upg = sub.add_parser(
        "upgrade",
        help="Safely upgrade an existing project to the latest crsi-kit version with automatic backup & zero memory loss",
    )
    p_upg.add_argument("--dry-run", action="store_true", help="Preview upgrade actions without modifying files")
    p_upg.add_argument(
        "--refresh-templates",
        action="store_true",
        help="Safely refresh CRSI-managed protocol blocks in existing IDE rule files (preserves Learned Rules & eval_suite/eval.py)",
    )
    p_upg.add_argument("--json", action="store_true", dest="as_json", help="Print structured Memory Retention Receipt JSON")

    p_lc = sub.add_parser("log-check", help="Check whether tracked code changes since HEAD have at least one new SIM entry")
    p_lc.add_argument("--strict", action="store_true", help="Exit 1 when code changed with 0 new SIM entries (or set CRSI_HOOK_STRICT=1)")
    p_lc.add_argument("--staged", action="store_true", help="Inspect only staged Git changes (used by pre-commit hook)")
    p_lc.add_argument("--coverage", action="store_true", help="Report dogfooding commit coverage since sim_ledger.json was tracked")
    p_lc.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_merge = sub.add_parser("merge", help="Merge another device's sim_ledger.json into this ledger by entry ID")
    p_merge.add_argument("other_ledger", help="Path to the second sim_ledger.json to merge")

    p_prom = sub.add_parser("promote", help="Graduate a proven SIM entry into AGENTS.md Learned Rules")
    p_prom.add_argument("sim_id", help="SIM entry ID to promote (e.g., SIM-0018)")
    p_prom.add_argument("--target", default=None, help="Target Markdown rule file (default: sibling AGENTS.md)")
    p_prom.add_argument("--dry-run", action="store_true", help="Preview diff without modifying target file")

    p_cal = sub.add_parser("calibrate", help="Report empirical rejection rates per risk level across historical SIM entries")
    p_cal.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_plan = sub.add_parser("plan", help="Manage the active roadmap/plan pointer surfaced by crsi-status across chat windows")
    plan_sub = p_plan.add_subparsers(dest="plan_action", required=True)

    p_plan_set = plan_sub.add_parser("set", help="Set or advance the active plan file and next phase")
    p_plan_set.add_argument("--file", required=True, dest="plan_file", help="Relative path to plan Markdown file (e.g. docs/plans/PLAN_02.md)")
    p_plan_set.add_argument("--phase", required=True, help="Current or next phase identifier (e.g. 2.1)")
    p_plan_set.add_argument("--title", default="", help="Short phase title")
    p_plan_set.add_argument(
        "--status",
        default="pending",
        choices=("pending", "in_progress", "blocked", "completed"),
        help="Phase status (default: pending)",
    )
    p_plan_set.add_argument("--notes", default="", help="Optional brief handoff note")
    p_plan_set.add_argument("--local", action="store_true", help="Write gitignored local override (.crsi_local/active_plan.json) instead of docs/plans/ACTIVE_PLAN.json")
    p_plan_set.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_plan_show = plan_sub.add_parser("show", help="Show the currently active plan pointer")
    p_plan_show.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_plan_clear = plan_sub.add_parser("clear", help="Clear the active plan pointer")
    p_plan_clear.add_argument("--local", action="store_true", help="Clear only .crsi_local/active_plan.json")
    p_plan_clear.add_argument("--both", action="store_true", help="Clear both local and git-tracked plan pointers")
    p_plan_clear.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_rule = sub.add_parser("rule", help="Manage provenance-backed Conditional Rules (crsi_rules.jsonl)")
    rule_sub = p_rule.add_subparsers(dest="rule_action", required=True)

    p_rule_prop = rule_sub.add_parser("propose", help="Propose a new Conditional Rule backed by SIM-XXXX refs")
    p_rule_prop.add_argument("--when", required=True, help="Trigger condition describing when the rule applies")
    p_rule_prop.add_argument("--do", default="", dest="action_do", help="Recommended invariant or action")
    p_rule_prop.add_argument("--avoid", default="", dest="action_avoid", help="Anti-pattern or failure mode to avoid")
    p_rule_prop.add_argument("--because", required=True, help="Causal mechanism explaining why the rule holds")
    p_rule_prop.add_argument(
        "--exception",
        action="append",
        default=[],
        dest="exceptions",
        help="Explicit countercondition where rule does not apply (repeatable)",
    )
    p_rule_prop.add_argument(
        "--source-ref",
        action="extend",
        nargs="+",
        required=True,
        dest="source_refs",
        help="Verified SIM entry ID(s) in sim_ledger.json",
    )
    p_rule_prop.add_argument("--concept-tags", nargs="*", default=[], help="Abstract cross-domain concept tags")
    p_rule_prop.add_argument("--stack-tags", nargs="*", default=[], help="Stack/platform tags")
    p_rule_prop.add_argument("--path-patterns", nargs="*", default=[], help="Optional relative file path patterns")
    p_rule_prop.add_argument("--proposed-by", default="", help="Proposer model/user/tool label")
    p_rule_prop.add_argument("--supersedes", default=None, help="Optional prior rule_id replaced by this rule")
    p_rule_prop.add_argument("--note", default="", dest="review_note", help="Optional note")
    p_rule_prop.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_rule_list = rule_sub.add_parser("list", help="List Conditional Rules in this project (or global store)")
    p_rule_list.add_argument(
        "--status",
        default="all",
        choices=("active", "candidate", "contested", "superseded", "archived", "all"),
        help="Filter project rules by lifecycle status (default: all)",
    )
    p_rule_list.add_argument(
        "--global",
        action="store_true",
        dest="include_global",
        help="List sanitized global rules from $CRSI_HOME/.crsi/global_rules.jsonl",
    )
    p_rule_list.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_rule_show = rule_sub.add_parser("show", help="Show a single Conditional Rule by rule_id")
    p_rule_show.add_argument("rule_id", help="Rule identifier (e.g., RULE-0001)")
    p_rule_show.add_argument("--history", action="store_true", help="Include full append-only event history")
    p_rule_show.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_rule_approve = rule_sub.add_parser("approve", help="Approve a candidate or contested rule into active status")
    p_rule_approve.add_argument("rule_id", help="Rule identifier (e.g., RULE-0001)")
    p_rule_approve.add_argument("--note", default="", dest="review_note", help="Reviewer rationale")
    p_rule_approve.add_argument(
        "--promote-global",
        action="store_true",
        help="Also export sanitized active rule to $CRSI_HOME/.crsi/global_rules.jsonl",
    )
    p_rule_approve.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_rule_contest = rule_sub.add_parser("contest", help="Contest a rule with contradicting SIM-XXXX evidence")
    p_rule_contest.add_argument("rule_id", help="Rule identifier (e.g., RULE-0001)")
    p_rule_contest.add_argument(
        "--source-ref",
        action="extend",
        nargs="+",
        required=True,
        dest="source_refs",
        help="Contradicting SIM entry ID(s) in sim_ledger.json",
    )
    p_rule_contest.add_argument("--note", default="", dest="review_note", help="Explanation of countercondition")
    p_rule_contest.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_rule_super = rule_sub.add_parser("supersede", help="Supersede a rule with a replacement rule_id")
    p_rule_super.add_argument("rule_id", help="Rule identifier being superseded")
    p_rule_super.add_argument("--by", required=True, dest="by_rule_id", help="Replacement rule identifier")
    p_rule_super.add_argument("--note", default="", dest="review_note", help="Reason for superseding")
    p_rule_super.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_rule_arch = rule_sub.add_parser("archive", help="Archive/retire a rule without erasing history")
    p_rule_arch.add_argument("rule_id", help="Rule identifier to archive")
    p_rule_arch.add_argument("--note", default="", dest="review_note", help="Deprecation/archival note")
    p_rule_arch.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_rule_val = rule_sub.add_parser("validate", help="Validate crsi_rules.jsonl integrity and SIM provenance")
    p_rule_val.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_gist = sub.add_parser(
        "gist",
        help="Manage user-wide Generalized Conversational Gists ($CRSI_HOME/.crsi/gists.jsonl; works with or without Git)",
    )
    gist_sub = p_gist.add_subparsers(dest="gist_action", required=True)

    p_gist_add = gist_sub.add_parser("add", help="Add a compressed Generalized Gist (summary <= 400 chars)")
    p_gist_add.add_argument("--kind", required=True, help="mental_model | curiosity | research_note | preference | principle")
    p_gist_add.add_argument("--summary", required=True, help="Compressed abstract takeaway (hard cap <= 400 chars)")
    p_gist_add.add_argument(
        "--concepts",
        "--concept-tags",
        nargs="*",
        default=[],
        dest="concepts",
        help="Abstract cross-domain concept tags",
    )
    p_gist_add.add_argument("--open-question", default=None, help="Optional unresolved curiosity thread (<= 240 chars)")
    p_gist_add.add_argument(
        "--epistemic",
        default="grounded_note",
        help="curiosity | hypothesis | grounded_note | reinforced (separate from evaluator proof)",
    )
    p_gist_add.add_argument("--source-mode", default="manual", help="chat_distill | manual | research")
    p_gist_add.add_argument("--reference-url", default=None, help="Optional public http(s) URL (no Drive links/local paths)")
    p_gist_add.add_argument("--note", default="", help="Optional sanitized note")
    p_gist_add.add_argument("--store", default=None, help="Optional explicit gist JSONL path")
    p_gist_add.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_gist_recall = gist_sub.add_parser("recall", help="Recall relevant Generalized Gists by concept tags & keywords")
    p_gist_recall.add_argument("query", nargs="?", default="", help="Question, theme, or cross-domain query")
    p_gist_recall.add_argument("--kind", default=None, help="Filter by gist kind")
    p_gist_recall.add_argument("--epistemic", default=None, help="Filter by epistemic_status")
    p_gist_recall.add_argument("--limit", type=int, default=5, help="Max results to return (default: 5)")
    p_gist_recall.add_argument("--include-revised", action="store_true", help="Also search revised prior traces")
    p_gist_recall.add_argument("--store", default=None, help="Optional explicit gist JSONL path")
    p_gist_recall.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_gist_rev = gist_sub.add_parser("revise", help="Reconsolidate an active gist into a refined successor")
    p_gist_rev.add_argument("gist_id", help="Active gist_id to revise (e.g., GIST-0001)")
    p_gist_rev.add_argument("--summary", default=None, help="Refined compressed summary (<= 400 chars)")
    p_gist_rev.add_argument(
        "--concepts",
        "--concept-tags",
        nargs="*",
        default=None,
        dest="concepts",
        help="Updated concept tags",
    )
    p_gist_rev.add_argument("--kind", default=None, help="Updated kind")
    p_gist_rev.add_argument("--open-question", default=None, help="Updated open question (<= 240 chars)")
    p_gist_rev.add_argument("--epistemic", default=None, help="Updated epistemic_status")
    p_gist_rev.add_argument("--source-mode", default=None, help="Updated source_mode")
    p_gist_rev.add_argument("--reference-url", default=None, help="Updated public reference URL")
    p_gist_rev.add_argument("--note", default="", help="Reason for reconsolidation")
    p_gist_rev.add_argument("--store", default=None, help="Optional explicit gist JSONL path")
    p_gist_rev.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_gist_reinf = gist_sub.add_parser("reinforce", help="Strengthen an active gist (+1 recurrence_count)")
    p_gist_reinf.add_argument("gist_id", help="Active gist_id to reinforce (e.g., GIST-0001)")
    p_gist_reinf.add_argument("--note", default="", help="Context note for reinforcement")
    p_gist_reinf.add_argument(
        "--upgrade-epistemic",
        action="store_true",
        help="Also upgrade epistemic_status to 'reinforced'",
    )
    p_gist_reinf.add_argument("--store", default=None, help="Optional explicit gist JSONL path")
    p_gist_reinf.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_gist_list = gist_sub.add_parser("list", help="List Generalized Gists in $CRSI_HOME/.crsi/gists.jsonl")
    p_gist_list.add_argument("--kind", default=None, help="Filter by gist kind")
    p_gist_list.add_argument(
        "--status",
        default="all",
        choices=("active", "revised", "archived", "all"),
        help="Filter by lifecycle status (default: all)",
    )
    p_gist_list.add_argument("--epistemic", default=None, help="Filter by epistemic_status")
    p_gist_list.add_argument("--store", default=None, help="Optional explicit gist JSONL path")
    p_gist_list.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_gist_show = gist_sub.add_parser("show", help="Show a single Generalized Gist by gist_id")
    p_gist_show.add_argument("gist_id", help="Gist identifier (e.g., GIST-0001)")
    p_gist_show.add_argument("--history", action="store_true", help="Include full append-only event history")
    p_gist_show.add_argument("--store", default=None, help="Optional explicit gist JSONL path")
    p_gist_show.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_gist_arch = gist_sub.add_parser("archive", help="Archive a gist without erasing history")
    p_gist_arch.add_argument("gist_id", help="Gist identifier to archive")
    p_gist_arch.add_argument("--note", default="", help="Archival note")
    p_gist_arch.add_argument("--store", default=None, help="Optional explicit gist JSONL path")
    p_gist_arch.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")

    p_gist_val = gist_sub.add_parser("validate", help="Validate $CRSI_HOME/.crsi/gists.jsonl integrity")
    p_gist_val.add_argument("--store", default=None, help="Optional explicit gist JSONL path")
    p_gist_val.add_argument("--json", action="store_true", dest="as_json", help="Print structured JSON output")
    return parser


def _handle_rule_cli(args: argparse.Namespace, ledger_path: Path) -> int:
    from crsi_kit.rule_store import (
        RuleJournalError,
        approve_rule,
        archive_rule,
        contest_rule,
        get_rule,
        load_global_rules,
        load_rules,
        propose_rule,
        supersede_rule,
        validate_rule_journal,
    )

    project_dir = ledger_path.parent
    ledger_name = ledger_path.name

    def _fail(msg: str) -> int:
        if args.as_json:
            print(json.dumps({"error": msg}, indent=2, ensure_ascii=False))
        else:
            print(f"Rule error: {msg}", file=sys.stderr)
        return 1

    try:
        if args.rule_action == "propose":
            res = propose_rule(
                project_dir,
                when=args.when,
                action_do=args.action_do,
                action_avoid=args.action_avoid,
                because=args.because,
                source_refs=args.source_refs,
                exceptions=args.exceptions,
                stack_tags=args.stack_tags,
                concept_tags=args.concept_tags,
                path_patterns=args.path_patterns,
                proposed_by=args.proposed_by,
                supersedes=args.supersedes,
                review_note=args.review_note,
                ledger_name=ledger_name,
            )
            if args.as_json:
                print(json.dumps(res, indent=2, ensure_ascii=False))
            else:
                tag = "Duplicate proposal (reused existing)" if res.get("duplicate") else "Proposed"
                print(f"{tag} {res['rule_id']} [{res['status']}]: when {res['when']}")
            return 0

        if args.rule_action == "list":
            if args.include_global:
                items = load_global_rules()
            else:
                items = load_rules(project_dir, status=args.status, ledger_name=ledger_name)
            if args.as_json:
                print(json.dumps(items, indent=2, ensure_ascii=False))
            elif not items:
                print("No Conditional Rules found.")
            else:
                for item in items:
                    ev = item.get("evidence") or {}
                    concepts = ", ".join((item.get("scope") or {}).get("concept_tags") or [])
                    c_part = f" | concepts={concepts}" if concepts else ""
                    print(
                        f"[{item.get('status')}] {item.get('rule_id')} "
                        f"(refs={len(item.get('source_refs') or [])}, tasks={ev.get('distinct_tasks', 0)}){c_part}\n"
                        f"  when: {item.get('when')}"
                    )
            return 0

        if args.rule_action == "show":
            rule = get_rule(project_dir, args.rule_id, include_history=args.history, ledger_name=ledger_name)
            if args.as_json:
                print(json.dumps(rule, indent=2, ensure_ascii=False))
            else:
                print(f"{rule['rule_id']} [{rule['status']}]")
                print(f"  when:       {rule['when']}")
                if rule.get("action_do"):
                    print(f"  do:         {rule['action_do']}")
                if rule.get("action_avoid"):
                    print(f"  avoid:      {rule['action_avoid']}")
                print(f"  because:    {rule['because']}")
                if rule.get("exceptions"):
                    print(f"  exceptions: {'; '.join(rule['exceptions'])}")
                print(f"  refs:       {', '.join(rule['source_refs'])}")
                ev = rule.get("evidence") or {}
                print(
                    f"  evidence:   tasks={ev.get('distinct_tasks', 0)}, "
                    f"blocking={ev.get('blocking_severity', 0)}, "
                    f"max_neg_delta={ev.get('max_negative_delta', 0.0)}"
                )
                if args.history and rule.get("history"):
                    print(f"  history:    {len(rule['history'])} event(s)")
                    for ev_item in rule["history"]:
                        print(f"    - {ev_item.get('event_id')} {ev_item.get('event_type')} ({ev_item.get('created_at')})")
            return 0

        if args.rule_action == "approve":
            rule = approve_rule(
                project_dir,
                args.rule_id,
                review_note=args.review_note,
                promote_global=args.promote_global,
                ledger_name=ledger_name,
            )
            if args.as_json:
                print(json.dumps(rule, indent=2, ensure_ascii=False))
            else:
                extra = " (+ promoted globally)" if rule.get("promoted_global") else ""
                print(f"Approved {rule['rule_id']} -> [{rule['status']}]{extra}")
            return 0

        if args.rule_action == "contest":
            rule = contest_rule(
                project_dir,
                args.rule_id,
                source_refs=args.source_refs,
                review_note=args.review_note,
                ledger_name=ledger_name,
            )
            if args.as_json:
                print(json.dumps(rule, indent=2, ensure_ascii=False))
            else:
                print(f"Contested {rule['rule_id']} -> [{rule['status']}]")
            return 0

        if args.rule_action == "supersede":
            rule = supersede_rule(
                project_dir,
                args.rule_id,
                by_rule_id=args.by_rule_id,
                review_note=args.review_note,
                ledger_name=ledger_name,
            )
            if args.as_json:
                print(json.dumps(rule, indent=2, ensure_ascii=False))
            else:
                print(f"Superseded {rule['rule_id']} -> [{rule['status']}] by {rule['superseded_by']}")
            return 0

        if args.rule_action == "archive":
            rule = archive_rule(
                project_dir,
                args.rule_id,
                review_note=args.review_note,
                ledger_name=ledger_name,
            )
            if args.as_json:
                print(json.dumps(rule, indent=2, ensure_ascii=False))
            else:
                print(f"Archived {rule['rule_id']} -> [{rule['status']}]")
            return 0

        if args.rule_action == "validate":
            report = validate_rule_journal(project_dir, ledger_name=ledger_name)
            if args.as_json:
                print(json.dumps(report, indent=2, ensure_ascii=False))
            elif report["valid"]:
                warn_list = report.get("warnings") or []
                suffix = f", {len(warn_list)} warning(s)" if warn_list else ""
                print(
                    f"Rule journal VALID ({report['rule_count']} rule(s), {report['event_count']} event(s){suffix})"
                )
                for w in warn_list:
                    print(f"  WARN line {w['line']} [{w['code']}]: {w['message']}")
            else:
                print(f"Rule journal INVALID ({len(report['errors'])} error(s)):", file=sys.stderr)
                for err in report["errors"]:
                    print(f"  line {err['line']} [{err['code']}]: {err['message']}", file=sys.stderr)
            return 0 if report["valid"] else 1
    except (RuleJournalError, KeyError, FileNotFoundError, ValueError) as exc:
        return _fail(str(exc))

    return 1


def _handle_gist_cli(args: argparse.Namespace) -> int:
    from crsi_kit.gist_store import (
        GistJournalError,
        _UNSET,
        add_gist,
        archive_gist,
        get_gist,
        load_gists,
        recall_gists,
        reinforce_gist,
        revise_gist,
        validate_gist_journal,
    )

    store_path = getattr(args, "store", None)

    def _fail(msg: str) -> int:
        if args.as_json:
            print(json.dumps({"error": msg}, indent=2, ensure_ascii=False))
        else:
            print(f"Gist error: {msg}", file=sys.stderr)
        return 1

    try:
        if args.gist_action == "add":
            res = add_gist(
                kind=args.kind,
                summary=args.summary,
                concept_tags=args.concepts,
                open_question=args.open_question,
                epistemic_status=args.epistemic,
                source_mode=args.source_mode,
                reference_url=args.reference_url,
                note=args.note,
                store_path=store_path,
            )
            if args.as_json:
                print(json.dumps(res, indent=2, ensure_ascii=False))
            else:
                tag = "Duplicate active gist (reused)" if res.get("duplicate") else "Added"
                print(f"{tag} {res['gist_id']} [{res['kind']} · {res['epistemic_status']}]: {res['summary']}")
                if res.get("suggestion"):
                    print(f"  Note: {res['suggestion']}")
            return 0

        if args.gist_action == "recall":
            items = recall_gists(
                args.query,
                kind=args.kind,
                epistemic_status=args.epistemic,
                limit=args.limit,
                include_revised=args.include_revised,
                store_path=store_path,
            )
            if args.as_json:
                print(json.dumps(items, indent=2, ensure_ascii=False))
            elif not items:
                print("No matching Generalized Gists found.")
            else:
                for item in items:
                    concepts = ", ".join(item.get("concept_tags") or [])
                    c_part = f" | concepts={concepts}" if concepts else ""
                    print(
                        f"[{item['kind']} · {item['epistemic_status']}] {item['gist_id']} "
                        f"(rel={item.get('relevance', 0.0):.2f}, x{item.get('recurrence_count', 1)}){c_part}\n"
                        f"  {item['summary']}"
                    )
                    if item.get("open_question"):
                        print(f"  open_question: {item['open_question']}")
            return 0

        if args.gist_action == "revise":
            res = revise_gist(
                args.gist_id,
                summary=args.summary,
                concept_tags=args.concepts,
                kind=args.kind,
                open_question=_UNSET if args.open_question is None else args.open_question,
                epistemic_status=args.epistemic,
                source_mode=args.source_mode,
                reference_url=_UNSET if args.reference_url is None else args.reference_url,
                note=args.note,
                store_path=store_path,
            )
            if args.as_json:
                print(json.dumps(res, indent=2, ensure_ascii=False))
            else:
                print(f"Revised {res['revises']} -> {res['gist_id']} [{res['status']}]: {res['summary']}")
            return 0

        if args.gist_action == "reinforce":
            res = reinforce_gist(
                args.gist_id,
                note=args.note,
                upgrade_epistemic=args.upgrade_epistemic,
                store_path=store_path,
            )
            if args.as_json:
                print(json.dumps(res, indent=2, ensure_ascii=False))
            else:
                print(
                    f"Reinforced {res['gist_id']} (recurrence={res['recurrence_count']}, "
                    f"epistemic={res['epistemic_status']})"
                )
            return 0

        if args.gist_action == "list":
            items = load_gists(
                kind=args.kind,
                status=args.status,
                epistemic_status=args.epistemic,
                store_path=store_path,
            )
            if args.as_json:
                print(json.dumps(items, indent=2, ensure_ascii=False))
            elif not items:
                print("No Generalized Gists found.")
            else:
                for item in items:
                    print(
                        f"[{item['status']} · {item['kind']} · {item['epistemic_status']}] "
                        f"{item['gist_id']} (x{item.get('recurrence_count', 1)}): {item['summary']}"
                    )
            return 0

        if args.gist_action == "show":
            gist = get_gist(args.gist_id, include_history=args.history, store_path=store_path)
            if args.as_json:
                print(json.dumps(gist, indent=2, ensure_ascii=False))
            else:
                print(f"{gist['gist_id']} [{gist['status']} · {gist['kind']} · {gist['epistemic_status']}]")
                print(f"  summary:    {gist['summary']}")
                if gist.get("concept_tags"):
                    print(f"  concepts:   {', '.join(gist['concept_tags'])}")
                if gist.get("open_question"):
                    print(f"  question:   {gist['open_question']}")
                if gist.get("revises"):
                    print(f"  revises:    {gist['revises']}")
                if gist.get("revised_by"):
                    print(f"  revised_by: {gist['revised_by']}")
                print(f"  recurrence: {gist['recurrence_count']} (last={gist['last_recalled_at']})")
                if args.history and gist.get("history"):
                    print(f"  history:    {len(gist['history'])} event(s)")
                    for ev in gist["history"]:
                        print(f"    - {ev.get('event_id')} {ev.get('event_type')} ({ev.get('created_at')})")
            return 0

        if args.gist_action == "archive":
            res = archive_gist(args.gist_id, note=args.note, store_path=store_path)
            if args.as_json:
                print(json.dumps(res, indent=2, ensure_ascii=False))
            else:
                print(f"Archived {res['gist_id']} -> [{res['status']}]")
            return 0

        if args.gist_action == "validate":
            report = validate_gist_journal(store_path=store_path)
            if args.as_json:
                print(json.dumps(report, indent=2, ensure_ascii=False))
            elif report["valid"]:
                print(
                    f"Gist journal VALID ({report['gist_count']} gist(s), {report['event_count']} event(s))"
                )
            else:
                print(f"Gist journal INVALID ({len(report['errors'])} error(s)):", file=sys.stderr)
                for err in report["errors"]:
                    print(f"  line {err['line']} [{err['code']}]: {err['message']}", file=sys.stderr)
            return 0 if report["valid"] else 1
    except (GistJournalError, KeyError, FileNotFoundError, ValueError) as exc:
        return _fail(str(exc))

    return 1


def main(argv: list[str] | None = None) -> int:
    args = _build_cli().parse_args(argv)
    if args.command == "init":
        path = init_ledger(args.dir, project_name=args.name, force=args.force, stacks=args.stacks)
        print(f"Initialized SIM ledger at {path}")
        return 0
    if args.command == "list":
        entries = find_prior_attempts(
            args.ledger,
            problem_id=args.problem_id,
            verdict=args.verdict,
            stack=args.stack,
        )
        print(json.dumps(entries, indent=2, ensure_ascii=False))
        return 0
    if args.command == "check":
        dupes = check_duplicate_rejection(args.ledger, args.problem_id, args.rationale, args.target)
        print(json.dumps({"duplicate_rejections": dupes}, indent=2, ensure_ascii=False))
        return 1 if dupes else 0
    if args.command == "search":
        from crsi_kit.memory_index import search_memories

        ledger_path = Path(args.ledger).resolve()
        results = search_memories(
            ledger_path.parent,
            query=args.query,
            verdict=args.verdict,
            stack=args.stack,
            include_global=args.include_global,
            limit=args.limit,
            ledger_name=ledger_path.name,
        )
        if args.as_json:
            print(json.dumps(results, indent=2, ensure_ascii=False))
        elif not results:
            print("No matching SIM memories found.")
        else:
            for item in results:
                src = "global" if item["source"] == "global" else item["id"]
                sigs = f" | sigs={','.join(item['failure_signatures'][:3])}" if item.get("failure_signatures") else ""
                print(
                    f"[{item['verdict']}] {src} ({item['problem_id']}) rel={item['relevance']:.2f}{sigs}\n"
                    f"  target={item['target']} | rationale={item['rationale']}\n"
                    f"  observed={item['observed_outcome']}"
                )
        return 0
    if args.command == "advise":
        from crsi_kit.risk_advisor import assess_edit_risk

        ledger_path = Path(args.ledger).resolve()
        report = assess_edit_risk(
            ledger_path.parent,
            targets=args.target,
            rationale=args.rationale,
            problem_id=args.problem_id,
            include_global=not args.local_only,
            ledger_name=ledger_path.name,
            use_ml=not args.no_ml,
        )
        if args.as_json:
            print(json.dumps(report, indent=2, ensure_ascii=False))
        else:
            print(f"RISK: {report['risk_level'].upper()} ({report['risk_score']:.2f}) | targets={', '.join(report['targets'])}")
            for reason in report["reasons"]:
                print(f"  - Reason: {reason}")
            for rule in report.get("matched_rules") or []:
                action_bits: list[str] = []
                if rule.get("action_do"):
                    action_bits.append(f"Do: {rule['action_do']}")
                if rule.get("action_avoid"):
                    action_bits.append(f"Avoid: {rule['action_avoid']}")
                action_str = " | ".join(action_bits)
                sal = rule.get("salience")
                sal_part = f" · salience={float(sal):.2f}" if isinstance(sal, (int, float)) else ""
                print(f"  ! Active Rule [{rule['rule_id']} · {rule['source']}{sal_part}]: when {rule['when']} -> {action_str}")
                for exc in rule.get("matched_exceptions") or []:
                    print(f"    ! Exception may apply (do not over-apply): {exc}")
            for rec in report["recommendations"]:
                print(f"  * Advice: {rec}")
        return 0
    if args.command == "render":
        data = load_ledger(args.ledger)
        save_ledger(args.ledger, data, sync_markdown=True)
        print(f"Rendered {_markdown_path_for(Path(args.ledger))}")
        return 0
    if args.command == "migrate":
        summary = migrate_ledger(args.ledger)
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return 0
    if args.command == "upgrade":
        from crsi_kit.upgrader import upgrade_project

        ledger_path = Path(args.ledger).resolve()
        try:
            receipt = upgrade_project(
                ledger_path.parent,
                ledger_name=ledger_path.name,
                refresh_templates=args.refresh_templates,
                dry_run=args.dry_run,
            )
        except RuntimeError as exc:
            if args.as_json:
                print(json.dumps({"upgraded": False, "error": str(exc)}, indent=2, ensure_ascii=False))
            else:
                print(f"Upgrade blocked: {exc}", file=sys.stderr)
            return 1
        if args.as_json:
            print(json.dumps(receipt, indent=2, ensure_ascii=False))
        else:
            mode = "DRY-RUN" if receipt["dry_run"] else "COMPLETE"
            print(f"CRSI Safe Upgrade [{mode}] (crsi-kit v{receipt['crsi_version']})")
            print(
                f"  Ledger: {receipt['from_schema']} -> {receipt['to_schema']} | "
                f"entries: {receipt['entries_before']} -> {receipt['entries_after']}"
                + (" (legacy merged)" if receipt.get("legacy_merged") else "")
            )
            print(
                f"  Preserved: Learned Rules={receipt['learned_rules_preserved']} | "
                f"custom eval={receipt['custom_eval_preserved']} | "
                f"rules={receipt.get('rules_after', 0)} | "
                f"global lessons={receipt['home_memory']['lessons_count']} | "
                f"global rules={receipt['home_memory'].get('global_rules_count', 0)} | "
                f"gists={receipt['home_memory'].get('gists_count', 0)} | "
                f"profiles={receipt['home_memory']['profiles_exists']}"
            )
            if receipt.get("backup_dir"):
                print(f"  Backup: {receipt['backup_dir']}")
            for act in receipt.get("planned_actions") or receipt.get("actions") or []:
                print(f"  - {act}")
        return 0
    if args.command == "log-check":
        ledger_path = Path(args.ledger).resolve()
        if args.coverage:
            cov = compute_dogfooding_coverage(ledger_path.parent, ledger_name=ledger_path.name)
            print(json.dumps(cov, indent=2, ensure_ascii=False))
            return 0
        report = check_unlogged_changes(
            ledger_path.parent,
            strict=args.strict,
            staged_only=args.staged,
            ledger_name=ledger_path.name,
        )
        if args.as_json:
            print(json.dumps(report, indent=2, ensure_ascii=False))
        else:
            print(report["message"])
        return 1 if report["status"] == "blocked" else 0
    if args.command == "merge":
        summary = merge_ledgers(args.ledger, args.other_ledger)
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return 0
    if args.command == "promote":
        summary = promote_lesson(args.ledger, args.sim_id, target_file=args.target, dry_run=args.dry_run)
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return 0
    if args.command == "calibrate":
        from crsi_kit.risk_advisor import calibrate_risk_advisor

        ledger_path = Path(args.ledger).resolve()
        rep = calibrate_risk_advisor(ledger_path.parent, ledger_name=ledger_path.name)
        if args.as_json:
            print(json.dumps(rep, indent=2, ensure_ascii=False))
        else:
            print(f"Calibration ({rep['labeled_entries']} labeled entries, Brier={rep['brier_score']}):")
            for lvl in ("low", "medium", "high"):
                b = rep["buckets"][lvl]
                rate = f"{b['observed_reject_rate']:.0%}" if b["observed_reject_rate"] is not None else "n/a"
                print(f"  - {lvl:<6}: n={b['total']} (Accepted={b['accepted']}, Rejected={b['rejected']}, reject_rate={rate})")
            ml_h = rep.get("ml_holdout") or {}
            if ml_h.get("available"):
                prec = f"{ml_h['precision']:.2f}" if ml_h.get("precision") is not None else "n/a"
                rec = f"{ml_h['recall']:.2f}" if ml_h.get("recall") is not None else "n/a"
                print(
                    f"  - ml_holdout ({ml_h.get('engine')}, n={ml_h.get('holdout_size')}): "
                    f"Brier={ml_h.get('brier_score')} (rule={ml_h.get('rule_baseline_brier')}), "
                    f"precision={prec}, recall={rec}"
                )
            for s in rep["suggestions"]:
                print(f"  * {s}")
        return 0
    if args.command == "plan":
        from crsi_kit.plan_store import clear_active_plan, load_active_plan, set_active_plan

        project_dir = Path(args.ledger).resolve().parent
        if args.plan_action == "set":
            try:
                res = set_active_plan(
                    project_dir,
                    plan_path=args.plan_file,
                    current_phase=args.phase,
                    phase_title=args.title,
                    status=args.status,
                    notes=args.notes,
                    local=args.local,
                )
            except ValueError as exc:
                if args.as_json:
                    print(json.dumps({"error": str(exc)}, indent=2, ensure_ascii=False))
                else:
                    print(f"Invalid plan pointer: {exc}", file=sys.stderr)
                return 1
            if args.as_json:
                print(json.dumps(res, indent=2, ensure_ascii=False))
            else:
                print(
                    f"Active plan set ({res['scope']}): {res['plan_path']} · Phase {res['current_phase']} [{res['status']}]"
                )
            return 0
        if args.plan_action == "show":
            plan = load_active_plan(project_dir)
            if args.as_json:
                print(json.dumps(plan or {"active": False}, indent=2, ensure_ascii=False))
            elif not plan:
                print("No active plan pointer set.")
            elif plan.get("corrupt"):
                print(f"CORRUPT plan pointer ({plan.get('pointer_file')}): {plan.get('error')}")
            else:
                title = f" — {plan['phase_title']}" if plan.get("phase_title") else ""
                print(
                    f"Active plan ({plan['scope']}): {plan['plan_path']} · "
                    f"Phase {plan['current_phase']} [{plan['status']}]{title}"
                )
            return 0
        if args.plan_action == "clear":
            res = clear_active_plan(project_dir, local=args.local, both=args.both)
            if args.as_json:
                print(json.dumps(res, indent=2, ensure_ascii=False))
            else:
                print(f"Cleared plan pointer(s): {', '.join(res['cleared']) or 'none'}")
            return 0
    if args.command == "rule":
        return _handle_rule_cli(args, Path(args.ledger).resolve())
    if args.command == "gist":
        return _handle_gist_cli(args)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
