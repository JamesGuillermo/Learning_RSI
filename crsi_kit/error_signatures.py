"""Deterministic error normalization, repeat-error detection, and regression signatures (Plan 5, Phase 5.3).

Zero-dependency Python 3.11+ stdlib module implementing:
- Privacy-first, transparent error normalization with explicit `rules_applied` audit trail
- Anti-false-duplicate preservation of error class, location, exit code, and semantic values
- Deterministic repeat-error counting within and across attempts
- Fail-closed regression signature comparison (`unreverted_regression=None` when baseline is unknown)
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
import hashlib
import re
from typing import Any, Mapping, Sequence

from crsi_kit.sim_store import sanitize_text

DEFAULT_SIGNATURE_MAX_LEN = 240
DEFAULT_MESSAGE_MAX_LEN = 180
FINGERPRINT_HEX_LEN = 16

_FINGERPRINT_TAG_RE = re.compile(r"\[([0-9a-f]{16})\]")
_TRACEBACK_FRAME_RE = re.compile(r'^\s*File\s+"([^"]+)",\s+line\s+\d+(?:,\s+in\s+([^\s]+))?', re.IGNORECASE)
_PYTEST_FAILED_RE = re.compile(r"^\s*(?:FAILED|ERROR)\s+([^\s]+::[^\s]+)(?:\s+-\s+(.+))?$")
_FILE_LINECOL_PREFIX_RE = re.compile(r"^\s*([^\s:]+\.[A-Za-z0-9_]{1,8}):\d+(?::\d+)?:\s*(.+)$")
_EXCEPTION_LINE_RE = re.compile(
    r"^(?:[A-Za-z_][A-Za-z0-9_.]*\.)?([A-Za-z_][A-Za-z0-9_]*(?:Error|Exception|Warning|Exit|Interrupt))\s*:\s*(.*)$"
)
_BARE_EXCEPTION_RE = re.compile(
    r"^(?:[A-Za-z_][A-Za-z0-9_.]*\.)?([A-Za-z_][A-Za-z0-9_]*(?:Error|Exception|Warning|Exit|Interrupt))$"
)
_ERROR_LINE_RE = re.compile(
    r"(?:Error|Exception|Traceback|FAILED|AssertionError|SyntaxError|TypeError|ValueError|"
    r"RuntimeError|ImportError|ModuleNotFoundError|KeyError|AttributeError|OSError|"
    r"PermissionError|FileNotFoundError|panic:|fatal:|error:)",
    re.IGNORECASE,
)

# Transparent, semantic-preserving transient-noise normalizers
_WORKTREE_PATH_RE = re.compile(r"(?:[^\s\"'`<>|]*?/)?\.crsi_worktrees/wt_[0-9_]+_[0-9a-fA-F]+/", re.IGNORECASE)
_TEMP_PATH_RE = re.compile(
    r"(?:[A-Za-z]:)?(?:\[USER_HOME\]|/Users/[^/\s\"'`]+|/home/[^/\s\"'`]+)?"
    r"/(?:AppData/Local/Temp|private/tmp|tmp|var/folders/[^/\s\"'`]+/[^/\s\"'`]+/T)/"
    r"(?:pytest-of-[^/\s\"'`]+/pytest-\d+/[^/\s\"'`]+/|tmp[^/\s\"'`]+/|[^/\s\"'`]*tmp[^/\s\"'`]*/)?",
    re.IGNORECASE,
)
_ISO_TIMESTAMP_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?\b")
_UUID_RE = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")
_MEM_ADDR_RE = re.compile(r"\b0x[0-9a-fA-F]{6,}\b")  # Preserves short hex constants like 0x10 / 0xff.
_PID_TID_RE = re.compile(r"\b(pid|tid)(\s*[=:]\s*|\s+)\d+\b", re.IGNORECASE)
_LINE_PHRASE_RE = re.compile(r"\bline\s+\d+(?:,\s*col(?:umn)?\s+\d+)?\b", re.IGNORECASE)
_FILE_COLON_LINE_RE = re.compile(r"(\.[A-Za-z0-9_]{1,8}):\d+(?::\d+)?\b")  # Preserves host:port like localhost:8080.
_DURATION_RE = re.compile(r"\b\d+(?:\.\d+)?\s*(?:ms|msec|msecs|s|sec|secs|seconds)\b", re.IGNORECASE)
_WIN_PATH_SEP_RE = re.compile(r"(?:[A-Za-z]:|\[USER_HOME\]|[A-Za-z0-9_.-]+)(?:\\[^\s\"'`<>|,;()]+)+")


@dataclass(frozen=True)
class NormalizedErrorSignature:
    """Transparent, deterministic representation of a normalized failure signature."""

    fingerprint: str
    canonical: str
    error_type: str
    location: str | None
    normalized_message: str
    exit_code: int | None
    timed_out: bool
    rules_applied: tuple[str, ...]

    def compact_signature(
        self,
        max_len: int = DEFAULT_SIGNATURE_MAX_LEN,
        *,
        include_fingerprint: bool = False,
    ) -> str:
        """Return a bounded single-line signature compatible with `command_event.failure_signature`."""
        if self.timed_out:
            return "TIMEOUT"
        prefix = f"exit={self.exit_code}: " if self.exit_code is not None else "error: "
        loc_part = f"@{self.location}" if self.location else ""
        body = (
            self.normalized_message
            if self.error_type == "exit_error" and not loc_part
            else f"{self.error_type}{loc_part}: {self.normalized_message}"
        )
        fp_part = f"[{self.fingerprint}] " if include_fingerprint else ""
        sig = f"{prefix}{fp_part}{body}".strip()
        return sig if len(sig) <= max_len else sig[: max(1, max_len - 3)].rstrip() + "..."


@dataclass(frozen=True)
class RepeatErrorGroup:
    """A normalized failure signature seen two or more times."""

    fingerprint: str
    canonical: str
    count: int
    event_indices: tuple[int, ...]


@dataclass(frozen=True)
class RepeatErrorReport:
    """Deterministic repeat-error summary across a sequence of command events or signatures."""

    total_failures: int
    unique_signatures: int
    repeat_error_count: int
    repeated_groups: tuple[RepeatErrorGroup, ...]


@dataclass(frozen=True)
class PersistingFailureStatus:
    """Comparison of a check failing in both baseline and final states."""

    check_name: str
    baseline_fingerprint: str | None
    final_fingerprint: str | None
    same_root_error: bool | None


@dataclass(frozen=True)
class RegressionReport:
    """Deterministic baseline-vs-final regression comparison."""

    unreverted_regression: bool | None
    regressed_checks: tuple[str, ...]
    missing_baseline_checks: tuple[str, ...]
    newly_passing_checks: tuple[str, ...]
    persisting_failures: tuple[PersistingFailureStatus, ...]
    regression_signatures: dict[str, str | None]


def _decode_text(raw: str | bytes | None) -> str:
    if raw is None:
        return ""
    return raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else str(raw)


def _add_rule(rules: list[str], name: str) -> None:
    if name not in rules:
        rules.append(name)


def _normalize_path_for_location(raw_path: str, rules: list[str]) -> str:
    """Normalize a file path for location matching while preserving distinguishing relative segments."""
    cleaned = sanitize_text(raw_path).strip().strip("\"'")
    if "\\" in cleaned:
        cleaned = cleaned.replace("\\", "/")
        _add_rule(rules, "path_sep")

    for pattern in (_WORKTREE_PATH_RE, _TEMP_PATH_RE):
        updated = pattern.sub("<TMP>/", cleaned)
        if updated != cleaned:
            cleaned = updated
            _add_rule(rules, "temp_path")

    if cleaned.startswith("<TMP>/"):
        parts = [p for p in cleaned[len("<TMP>/") :].split("/") if p]
        return "<TMP>/" + "/".join(parts[-3:]) if parts else "<TMP>"

    is_abs = cleaned.startswith(("/", "[USER_HOME]")) or bool(re.match(r"^[A-Za-z]:/", cleaned))
    parts = [p for p in cleaned.split("/") if p and p != "."]
    if is_abs:
        _add_rule(rules, "abs_path_prefix")
        filtered = [p for p in parts if p != "[USER_HOME]" and not re.match(r"^[A-Za-z]:$", p)]
        return "/".join(filtered[-2:]) if len(filtered) >= 2 else (filtered[-1] if filtered else cleaned)
    return "/".join(parts) if parts else cleaned


def _normalize_transient_tokens(text: str, rules: list[str]) -> str:
    """Apply transparent, semantic-preserving transient noise normalizers."""
    out = sanitize_text(text)
    if out != str(text or "").strip():
        _add_rule(rules, "privacy_sanitize")
    slashed = _WIN_PATH_SEP_RE.sub(lambda m: m.group(0).replace("\\", "/"), out)
    if slashed != out:
        out = slashed
        _add_rule(rules, "path_sep")

    replacements: tuple[tuple[str, re.Pattern[str], Any], ...] = (
        ("temp_path", _WORKTREE_PATH_RE, "<TMP>/"),
        ("temp_path", _TEMP_PATH_RE, "<TMP>/"),
        ("timestamp", _ISO_TIMESTAMP_RE, "<TIMESTAMP>"),
        ("uuid", _UUID_RE, "<UUID>"),
        ("memory_addr", _MEM_ADDR_RE, "0x<ADDR>"),
        ("pid_tid", _PID_TID_RE, lambda m: f"{m.group(1).lower()}=<{m.group(1).upper()}>"),
        ("line_col_number", _LINE_PHRASE_RE, "line <LINE>"),
        ("line_col_number", _FILE_COLON_LINE_RE, r"\1:<LINE>"),
        ("duration", _DURATION_RE, "<DURATION>"),
    )
    for rule_name, pattern, repl in replacements:
        updated = pattern.sub(repl, out)
        if updated != out:
            out = updated
            _add_rule(rules, rule_name)

    collapsed = " ".join(out.split())
    if collapsed != out:
        _add_rule(rules, "whitespace")
    return collapsed


def _split_exception(line: str) -> tuple[str, str] | None:
    exc = _EXCEPTION_LINE_RE.match(line)
    if exc:
        return exc.group(1), exc.group(2).strip() or exc.group(1)
    bare = _BARE_EXCEPTION_RE.match(line)
    if bare:
        return bare.group(1), bare.group(1)
    return None


def _extract_location_and_error(lines: list[str], rules: list[str]) -> tuple[str | None, str, str]:
    """Extract `(location, error_type, raw_message)` deterministically from output lines."""
    location: str | None = None
    for line in reversed(lines):
        frame = _TRACEBACK_FRAME_RE.match(line)
        if frame:
            norm_file = _normalize_path_for_location(frame.group(1), rules)
            func = (frame.group(2) or "").strip()
            location = f"{norm_file}:{func}" if func else norm_file
            break

    selected = lines[-1] if lines else "<no_output>"
    for line in reversed(lines):
        if _ERROR_LINE_RE.search(line):
            selected = line
            break

    pytest_match = _PYTEST_FAILED_RE.match(selected)
    if pytest_match:
        node_raw = pytest_match.group(1)
        if "::" in node_raw:
            path_part, rest = node_raw.split("::", 1)
            location = f"{_normalize_path_for_location(path_part, rules)}::{rest}"
        else:
            location = _normalize_path_for_location(node_raw, rules)
        detail = (pytest_match.group(2) or "").strip()
        if detail:
            split = _split_exception(detail)
            return (location, split[0], split[1]) if split else (location, "pytest_failed", detail)
        return location, "pytest_failed", "<failed>"

    file_prefix = _FILE_LINECOL_PREFIX_RE.match(selected)
    if file_prefix:
        if location is None:
            location = _normalize_path_for_location(file_prefix.group(1), rules)
        selected = file_prefix.group(2).strip()

    split = _split_exception(selected)
    if split:
        return location, split[0], split[1]
    return location, "exit_error", selected


def normalize_error_signature(
    stderr: str | bytes | None,
    stdout: str | bytes | None = "",
    exit_code: int | None = 1,
    *,
    timed_out: bool = False,
    max_message_len: int = DEFAULT_MESSAGE_MAX_LEN,
) -> NormalizedErrorSignature | None:
    """Normalize command error output into a deterministic, privacy-safe signature (`None` on exit 0)."""
    if timed_out:
        fp = hashlib.sha256(b"TIMEOUT").hexdigest()[:FINGERPRINT_HEX_LEN]
        return NormalizedErrorSignature(fp, "TIMEOUT", "TimeoutExpired", None, "command_timed_out", exit_code, True, ("timeout",))
    if exit_code == 0:
        return None

    lines = [ln.strip() for ln in _decode_text(stderr).splitlines() if ln.strip()] or [
        ln.strip() for ln in _decode_text(stdout).splitlines() if ln.strip()
    ]
    rules: list[str] = []
    if not lines:
        location, error_type, normalized_msg = None, "exit_error", "<no_output>"
    else:
        location, error_type, raw_msg = _extract_location_and_error(lines, rules)
        normalized_msg = _normalize_transient_tokens(raw_msg, rules) or "<no_output>"

    if len(normalized_msg) > max_message_len:
        normalized_msg = normalized_msg[: max(1, max_message_len - 3)].rstrip() + "..."
        _add_rule(rules, "truncate")

    exit_label = str(exit_code) if exit_code is not None else "err"
    canonical = f"exit={exit_label}|type={error_type}|loc={location or 'none'}|msg={normalized_msg}"
    fp = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:FINGERPRINT_HEX_LEN]
    return NormalizedErrorSignature(fp, canonical, error_type, location, normalized_msg, exit_code, False, tuple(rules))


_COMPACT_SIG_RE = re.compile(
    r"^(?:exit=(?P<exit>-?\d+)|error):\s*(?:(?P<etype>[A-Za-z_][A-Za-z0-9_]*)(?:@(?P<loc>[^:\s]+(?::[^:\s]+)*))?:\s*)?(?P<msg>.+)$"
)


def extract_fingerprint_from_signature(signature: str | NormalizedErrorSignature | None) -> str | None:
    """Extract or derive a deterministic 16-hex fingerprint from a signature string or object."""
    if signature is None:
        return None
    if isinstance(signature, NormalizedErrorSignature):
        return signature.fingerprint
    cleaned = str(signature).strip()
    if not cleaned:
        return None
    if cleaned == "TIMEOUT":
        return hashlib.sha256(b"TIMEOUT").hexdigest()[:FINGERPRINT_HEX_LEN]
    match = _FINGERPRINT_TAG_RE.search(cleaned)
    if match:
        return match.group(1)
    compact = _COMPACT_SIG_RE.match(cleaned)
    if compact:
        exit_label = compact.group("exit") or "err"
        etype = compact.group("etype") or "exit_error"
        loc = compact.group("loc") or "none"
        msg = compact.group("msg").strip()
        canonical = f"exit={exit_label}|type={etype}|loc={loc}|msg={msg}"
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:FINGERPRINT_HEX_LEN]
    norm = normalize_error_signature(cleaned, "", exit_code=None)
    return norm.fingerprint if norm is not None else None


def detect_repeat_errors(
    events: Sequence[Mapping[str, Any] | NormalizedErrorSignature | str | None],
) -> RepeatErrorReport:
    """Deterministically count repeated normalized failure signatures across command events or signatures."""
    groups: OrderedDict[str, tuple[str, list[int]]] = OrderedDict()
    total_failures = 0

    for idx, item in enumerate(events, start=1):
        fp: str | None = None
        canonical = ""
        if item is None:
            continue
        if isinstance(item, NormalizedErrorSignature):
            fp, canonical = item.fingerprint, item.canonical
        elif isinstance(item, str):
            fp, canonical = extract_fingerprint_from_signature(item), item.strip()
        elif isinstance(item, Mapping):
            exit_code = item.get("exit_code")
            timed_out = bool(item.get("timed_out", False))
            if exit_code == 0 and not timed_out:
                continue
            sig_val = item.get("failure_signature")
            if sig_val is not None:
                fp, canonical = extract_fingerprint_from_signature(sig_val), str(sig_val).strip()
            elif timed_out or (exit_code is not None and exit_code != 0):
                norm = normalize_error_signature(item.get("raw_stderr", ""), item.get("raw_stdout", ""), exit_code=exit_code, timed_out=timed_out)
                if norm is not None:
                    fp, canonical = norm.fingerprint, norm.canonical
        else:
            raise TypeError(f"Unsupported event item type: {type(item).__name__}")

        if not fp:
            continue
        total_failures += 1
        if fp in groups:
            groups[fp][1].append(idx)
        else:
            groups[fp] = (canonical, [idx])

    repeated = tuple(
        RepeatErrorGroup(fp, canon, len(indices), tuple(indices))
        for fp, (canon, indices) in groups.items()
        if len(indices) >= 2
    )
    return RepeatErrorReport(total_failures, len(groups), sum(g.count - 1 for g in repeated), repeated)


def _normalize_check_sig(passed: bool, raw_sig: Any) -> str | None:
    if passed or raw_sig is None:
        return None
    if isinstance(raw_sig, NormalizedErrorSignature):
        return raw_sig.compact_signature()
    parsed = normalize_error_signature(str(raw_sig), "", exit_code=1)
    return parsed.compact_signature() if parsed is not None else None


def _coerce_check_map(checks: Mapping[str, Any] | Sequence[Mapping[str, Any]] | None) -> dict[str, tuple[bool, str | None]]:
    """Normalize check results into `{name: (passed, failure_signature_or_none)}`."""
    if not checks:
        return {}
    result: dict[str, tuple[bool, str | None]] = {}
    items = checks.items() if isinstance(checks, Mapping) else (
        (item.get("name", ""), item) for item in checks if isinstance(item, Mapping)
    )
    if not isinstance(checks, Mapping) and any(not isinstance(item, Mapping) for item in checks):
        raise ValueError("Each check entry must be a mapping with 'name' and 'passed'")
    for name, val in items:
        key = str(name).strip()
        if not key:
            continue
        if isinstance(val, bool):
            result[key] = (val, None)
        elif isinstance(val, Mapping):
            passed = bool(val.get("passed", False))
            raw_sig = val.get("failure_signature") or val.get("error") or val.get("detail")
            result[key] = (passed, _normalize_check_sig(passed, raw_sig))
        else:
            raise ValueError(f"Check '{key}' must be a bool or mapping")
    return result


def compare_regression_signatures(
    baseline_checks: Mapping[str, Any] | Sequence[Mapping[str, Any]] | None,
    final_checks: Mapping[str, Any] | Sequence[Mapping[str, Any]] | None,
) -> RegressionReport:
    """Compare baseline vs. final checks deterministically (`unreverted_regression=None` if unknown)."""
    base_map = _coerce_check_map(baseline_checks)
    final_map = _coerce_check_map(final_checks)
    if not base_map or not final_map:
        return RegressionReport(None, (), (), (), (), {})

    regressed: list[str] = []
    missing_base: list[str] = []
    newly_passing: list[str] = []
    persisting: list[PersistingFailureStatus] = []
    reg_sigs: dict[str, str | None] = {}

    for name in sorted(base_map):
        base_passed, base_sig = base_map[name]
        if name not in final_map:
            if base_passed:
                missing_base.append(name)
                reg_sigs[name] = "MISSING_BASELINE_CHECK"
            continue
        final_passed, final_sig = final_map[name]
        if base_passed and not final_passed:
            regressed.append(name)
            reg_sigs[name] = final_sig
        elif not base_passed and final_passed:
            newly_passing.append(name)
        elif not base_passed and not final_passed:
            base_fp = extract_fingerprint_from_signature(base_sig)
            final_fp = extract_fingerprint_from_signature(final_sig)
            same = (base_fp == final_fp) if (base_fp is not None and final_fp is not None) else None
            persisting.append(PersistingFailureStatus(name, base_fp, final_fp, same))

    return RegressionReport(
        unreverted_regression=bool(regressed or missing_base),
        regressed_checks=tuple(regressed),
        missing_baseline_checks=tuple(missing_base),
        newly_passing_checks=tuple(newly_passing),
        persisting_failures=tuple(persisting),
        regression_signatures=reg_sigs,
    )
