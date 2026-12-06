"""Append-only event-sourced Conditional Rule store & validator (Layer A cognitive memory).

Implements the v1 Conditional Rule schema specified in `docs/COGNITIVE_MEMORY_ARCHITECTURE.md`:
- Project rules live in git-tracked `crsi_rules.jsonl` (lockfile `.crsi_rules.lock`, gitignored).
- Optional sanitized global rules live in `$CRSI_HOME/.crsi/global_rules.jsonl`
  (lockfile `.crsi_global_rules.lock`), strictly isolated via `resolve_home_dir()`.
- Every rule reference (`source_refs`, `supporting_refs`, `contradicting_refs`) is verified
  against `sim_ledger.json`, and `evidence` metrics are derived deterministically from
  referenced ledger entries (never manually faked or scored by arbitrary salience floats).
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import re
import time
from typing import Any

from crsi_kit.sim_store import (
    _normalize_str_list,
    _normalize_tags,
    _now_iso,
    atomic_write_text,
    file_lock,
    generate_multidevice_id,
    load_ledger,
    resolve_home_dir,
    sanitize_text,
)

RULE_SCHEMA_VERSION = 1
RULES_FILENAME = "crsi_rules.jsonl"
RULES_LOCK_FILENAME = ".crsi_rules.lock"
GLOBAL_RULES_REL = Path(".crsi") / "global_rules.jsonl"
GLOBAL_RULES_LOCK_FILENAME = ".crsi_global_rules.lock"

VALID_RULE_STATUSES = ("candidate", "active", "contested", "superseded", "archived")
VALID_RULE_EVENTS = (
    "rule_proposed",
    "rule_approved",
    "rule_evidence_added",
    "rule_contested",
    "rule_superseded",
    "rule_archived",
)

_CORE_EVENT_KEYS = {
    "event_type",
    "event_id",
    "rule_id",
    "schema_version",
    "when",
    "action_do",
    "action_avoid",
    "because",
    "exceptions",
    "scope",
    "source_refs",
    "supporting_refs",
    "contradicting_refs",
    "status",
    "supersedes",
    "superseded_by",
    "evidence",
    "proposed_by",
    "created_at",
    "reviewed_at",
    "review_note",
}

_ABS_WIN_PATH_RE = re.compile(r"^[A-Za-z]:[/\\]")
_REDACTED_TOKEN_RE = re.compile(r"\[(?:USER_HOME|REDACTED_EMAIL|REDACTED_SECRET|DRIVE_URL)\]")
_DEFAULT_LOCK_TIMEOUT = 15.0


class RuleJournalError(ValueError):
    """Raised when a Conditional Rule journal or transition violates integrity invariants."""


# --------------------------------------------------------------------------- path helpers


def rules_path_for(project_dir: str | Path) -> Path:
    """Return the git-tracked project rule journal path (`<project>/crsi_rules.jsonl`)."""
    return Path(project_dir).resolve() / RULES_FILENAME


def rules_lock_path_for(project_dir: str | Path) -> Path:
    """Return the transient lockfile path guarding `crsi_rules.jsonl`."""
    return Path(project_dir).resolve() / RULES_LOCK_FILENAME


def global_rules_path(home_dir: str | Path | None = None) -> Path:
    """Return the user-level sanitized global rules path (`$CRSI_HOME/.crsi/global_rules.jsonl`)."""
    return resolve_home_dir(home_dir) / GLOBAL_RULES_REL


def global_rules_lock_path(home_dir: str | Path | None = None) -> Path:
    """Return the lockfile guarding `$CRSI_HOME/.crsi/global_rules.jsonl`."""
    return global_rules_path(home_dir).with_name(GLOBAL_RULES_LOCK_FILENAME)


# --------------------------------------------------------------------------- normalization helpers


def _clean_single_line(text: Any, *, max_len: int | None = None) -> str:
    cleaned = sanitize_text(str(text or ""))
    cleaned = re.sub(r"[\r\n]+", " ", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
    if max_len is not None and len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rstrip()
    return cleaned


def _dedupe_refs(refs: Any) -> list[str]:
    if not refs:
        return []
    if isinstance(refs, str):
        raw = [part.strip() for part in refs.split(",")]
    elif isinstance(refs, (list, tuple, set)):
        raw = [str(part).strip() for part in refs]
    else:
        raw = [str(refs).strip()]
    seen: list[str] = []
    for item in raw:
        if item and item not in seen:
            seen.append(item)
    return seen


def _normalize_path_patterns(patterns: Any, *, strict_relative: bool = False) -> list[str]:
    if not patterns:
        return []
    if isinstance(patterns, str):
        raw = [p.strip() for p in patterns.split(",")]
    elif isinstance(patterns, (list, tuple, set)):
        raw = [str(p).strip() for p in patterns]
    else:
        raw = [str(patterns).strip()]
    seen: list[str] = []
    for item in raw:
        cleaned = sanitize_text(item).replace("\\", "/").strip()
        if not cleaned:
            continue
        if strict_relative:
            if (
                cleaned.startswith("/")
                or _ABS_WIN_PATH_RE.match(cleaned)
                or ".." in Path(cleaned).parts
                or _REDACTED_TOKEN_RE.search(cleaned)
            ):
                continue
        if cleaned not in seen:
            seen.append(cleaned)
    return seen


def _normalize_scope(
    scope: dict[str, Any] | None = None,
    *,
    stack_tags: Any = None,
    concept_tags: Any = None,
    path_patterns: Any = None,
    strict_relative_paths: bool = False,
) -> dict[str, list[str]]:
    base = scope if isinstance(scope, dict) else {}
    stacks = _normalize_tags(stack_tags if stack_tags is not None else base.get("stack_tags"))
    concepts = _normalize_tags(concept_tags if concept_tags is not None else base.get("concept_tags"))
    patterns = _normalize_path_patterns(
        path_patterns if path_patterns is not None else base.get("path_patterns"),
        strict_relative=strict_relative_paths,
    )
    return {
        "stack_tags": stacks,
        "concept_tags": concepts,
        "path_patterns": patterns,
    }


def _proposal_fingerprint(when: str, action_do: str, action_avoid: str, scope: dict[str, list[str]]) -> tuple[Any, ...]:
    def _norm(s: str) -> str:
        return re.sub(r"\s+", " ", str(s or "").strip().lower())

    return (
        _norm(when),
        _norm(action_do),
        _norm(action_avoid),
        tuple(sorted(scope.get("stack_tags") or [])),
        tuple(sorted(scope.get("concept_tags") or [])),
        tuple(sorted(scope.get("path_patterns") or [])),
    )


def _generate_prefixed_id(
    prefix: str,
    existing_ids: set[str],
    *,
    id_mode: str | None = None,
    device_alias: str | None = None,
    home_dir: str | Path | None = None,
) -> str:
    mode = str(id_mode or os.environ.get("CRSI_ID_MODE") or "").strip().lower()
    if mode == "multi-device":
        while True:
            raw = generate_multidevice_id(device_alias=device_alias, home_dir=home_dir)
            suffix = raw[4:] if raw.startswith("SIM-") else raw
            candidate = f"{prefix}-{suffix}"
            if candidate not in existing_ids:
                return candidate
    next_num = len(existing_ids) + 1
    while f"{prefix}-{next_num:04d}" in existing_ids:
        next_num += 1
    return f"{prefix}-{next_num:04d}"


# --------------------------------------------------------------------------- ledger & evidence helpers


def _load_ledger_index(
    project_dir: Path,
    ledger_name: str = "sim_ledger.json",
    *,
    required: bool = True,
) -> tuple[dict[str, dict[str, Any]], bool]:
    ledger_path = project_dir / ledger_name
    if not ledger_path.exists():
        if required:
            raise RuleJournalError(f"SIM ledger not found for provenance verification: {ledger_path}")
        return {}, False
    try:
        data = load_ledger(ledger_path)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        raise RuleJournalError(f"Failed to load SIM ledger '{ledger_path}': {exc}") from exc
    by_id: dict[str, dict[str, Any]] = {}
    for entry in data.get("entries") or []:
        if isinstance(entry, dict):
            eid = str(entry.get("id") or "").strip()
            if eid:
                by_id[eid] = entry
    return by_id, True


def compute_rule_evidence(
    supporting_refs: list[str],
    contradicting_refs: list[str],
    ledger_by_id: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Deterministically derive observable rule evidence metrics from `sim_ledger.json` entries."""
    sup = _dedupe_refs(supporting_refs)
    con = _dedupe_refs(contradicting_refs)
    all_refs = _dedupe_refs([*sup, *con])

    distinct_tasks: set[str] = set()
    for ref in sup:
        entry = ledger_by_id.get(ref)
        if not isinstance(entry, dict):
            continue
        pid = str(entry.get("problem_id") or "").strip()
        if pid:
            distinct_tasks.add(pid)

    blocking_severity = 0
    neg_deltas: list[float] = []
    for ref in all_refs:
        entry = ledger_by_id.get(ref)
        if not isinstance(entry, dict):
            continue
        bf = entry.get("blocking_failures")
        if isinstance(bf, list):
            blocking_severity += sum(1 for item in bf if str(item or "").strip())
        delta = entry.get("score_delta")
        if isinstance(delta, (int, float)) and not isinstance(delta, bool) and float(delta) < 0.0:
            neg_deltas.append(abs(float(delta)))

    max_negative_delta = round(max(neg_deltas), 6) if neg_deltas else 0.0
    return {
        "supporting_refs": sup,
        "contradicting_refs": con,
        "distinct_tasks": len(distinct_tasks),
        "blocking_severity": blocking_severity,
        "max_negative_delta": max_negative_delta,
    }


_RULE_EXC_STOPWORDS = {
    "a",
    "an",
    "and",
    "any",
    "are",
    "as",
    "at",
    "be",
    "been",
    "being",
    "but",
    "by",
    "can",
    "could",
    "did",
    "do",
    "does",
    "for",
    "from",
    "had",
    "has",
    "have",
    "how",
    "if",
    "in",
    "into",
    "is",
    "it",
    "its",
    "may",
    "might",
    "must",
    "no",
    "not",
    "of",
    "on",
    "only",
    "onto",
    "or",
    "our",
    "should",
    "so",
    "such",
    "than",
    "that",
    "the",
    "their",
    "them",
    "then",
    "there",
    "these",
    "they",
    "this",
    "to",
    "was",
    "we",
    "were",
    "what",
    "when",
    "where",
    "which",
    "while",
    "who",
    "why",
    "will",
    "with",
    "would",
    "you",
    "your",
}


def _safe_nonneg_int(value: Any, *, cap: int = 1_000_000) -> int:
    if isinstance(value, bool):
        return 0
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return 0
    return max(0, min(parsed, cap))


def _safe_unit_float(value: Any) -> float:
    if isinstance(value, bool):
        return 0.0
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(parsed):
        return 0.0
    return max(0.0, min(1.0, parsed))


def _stem_rule_word(tok: str) -> str:
    if len(tok) <= 3:
        return tok
    if tok.endswith("ies") and len(tok) > 4:
        return tok[:-3] + "y"
    if tok.endswith("ied") and len(tok) > 4:
        return tok[:-3] + "y"
    if tok.endswith("ation") and len(tok) > 6:
        return tok[:-5]
    if tok.endswith("tion") and len(tok) > 5:
        return tok[:-3]
    if tok.endswith("ment") and len(tok) > 5:
        return tok[:-4]
    if tok.endswith("ness") and len(tok) > 5:
        return tok[:-4]
    if tok.endswith("ing") and len(tok) > 5:
        stem = tok[:-3]
        if len(stem) >= 3 and stem[-1] == stem[-2] and stem[-1] not in "lszdf":
            stem = stem[:-1]
        return stem
    if tok.endswith("ed") and len(tok) > 4:
        stem = tok[:-2]
        if len(stem) >= 3 and stem[-1] == stem[-2] and stem[-1] not in "lszdf":
            stem = stem[:-1]
        return stem
    if tok.endswith(("ches", "shes", "xes", "zes", "sses")) and len(tok) > 5:
        return tok[:-2]
    if tok.endswith("s") and len(tok) > 3 and not tok.endswith(("ss", "us", "is")):
        return tok[:-1]
    return tok


def _rule_stems_match(a: str, b: str) -> bool:
    if a == b:
        return True
    shorter = min(len(a), len(b))
    if shorter >= 4 and abs(len(a) - len(b)) <= 4:
        return a.startswith(b) or b.startswith(a)
    return False


def _tokenize_exception_stems(text: str) -> set[str]:
    stems: set[str] = set()
    for tok in re.findall(r"[a-z0-9]+", str(text or "").lower()):
        if len(tok) < 2 or tok in _RULE_EXC_STOPWORDS:
            continue
        stemmed = _stem_rule_word(tok)
        if len(stemmed) >= 2 and stemmed not in _RULE_EXC_STOPWORDS:
            stems.add(stemmed)
    return stems


def compute_rule_salience(rule: dict[str, Any]) -> float:
    """Compute transparent, deterministic rule salience strictly from SIM-derived evidence fields.

    Zero arbitrary LLM floats:
    - Positive bounded lift from `distinct_tasks`, `blocking_severity`, `max_negative_delta`,
      and `supporting_refs` breadth.
    - Explicit multiplicative penalty for `contradicting_refs` and `status == "contested"`
      so contested rules never dominate clean active rules even with high past blocking severity.
    """
    if not isinstance(rule, dict):
        return 0.5
    ev = rule.get("evidence") if isinstance(rule.get("evidence"), dict) else {}
    sup_refs = ev.get("supporting_refs") if isinstance(ev.get("supporting_refs"), list) else (
        rule.get("source_refs") if isinstance(rule.get("source_refs"), list) else []
    )
    con_refs = ev.get("contradicting_refs") if isinstance(ev.get("contradicting_refs"), list) else []

    distinct_tasks = _safe_nonneg_int(ev.get("distinct_tasks", 0))
    blocking_severity = _safe_nonneg_int(ev.get("blocking_severity", 0))
    max_neg_delta = _safe_unit_float(ev.get("max_negative_delta", 0.0))
    n_sup = sum(1 for item in sup_refs if str(item or "").strip())
    n_con = sum(1 for item in con_refs if str(item or "").strip())

    base = (
        1.0
        + 0.25 * math.log1p(distinct_tasks)
        + 0.30 * math.log1p(blocking_severity)
        + 0.40 * max_neg_delta
        + 0.10 * math.log1p(max(0, n_sup - 1))
    )
    contradiction_factor = 1.0 / (1.0 + 0.65 * n_con)

    status = str(rule.get("status") or "active").strip().lower()
    if status == "contested":
        status_factor = 0.35
    elif status in ("candidate", "superseded", "archived"):
        status_factor = 0.50
    else:
        status_factor = 1.0

    salience = base * contradiction_factor * status_factor
    if not math.isfinite(salience):
        return 0.5
    return round(max(0.05, salience), 4)


def match_rule_exceptions(rule: dict[str, Any], query: str) -> list[str]:
    """Return exact `exceptions` clauses from `rule` triggered by `query` (countercondition warnings).

    Enforces three general precision guards (zero hardcoded terms):
    1. Stopword-filtered stemmed overlap >= 2 AND >= 40% of the exception's content stems
       (or exact match on a 1-stem specific exception >= 4 chars).
    2. When the rule carries `when`/`action_do`/`action_avoid`, requires overlapping with the
       exception's *distinctive* carve-out terms (not merely words already in the rule body),
       preventing false-positive warnings on normal tasks that match the rule's own domain.
    """
    if not isinstance(rule, dict):
        return []
    raw_exceptions = rule.get("exceptions")
    if not isinstance(raw_exceptions, list) or not raw_exceptions:
        return []
    q_stems = _tokenize_exception_stems(query)
    if not q_stems:
        return []

    rule_body_text = " ".join(
        str(rule.get(k) or "") for k in ("when", "action_do", "action_avoid")
    ).strip()
    rule_body_stems = _tokenize_exception_stems(rule_body_text) if rule_body_text else set()

    matched: list[str] = []
    for raw_exc in raw_exceptions:
        exc_text = str(raw_exc or "").strip()
        if not exc_text:
            continue
        exc_stems = _tokenize_exception_stems(exc_text)
        if not exc_stems:
            continue
        overlap = {
            es for es in exc_stems if es in q_stems or any(_rule_stems_match(es, qs) for qs in q_stems)
        }
        if not overlap:
            continue

        distinctive_exc = exc_stems - rule_body_stems if rule_body_stems else exc_stems
        distinctive_hits = overlap & distinctive_exc

        if len(exc_stems) == 1:
            sole = next(iter(overlap))
            if len(sole) >= 4 and (not rule_body_stems or sole in distinctive_exc):
                matched.append(exc_text)
            continue

        coverage = len(overlap) / len(exc_stems)
        ok_compact = len(overlap) >= 2 and coverage >= 0.40 and (
            not distinctive_exc
            or (len(distinctive_exc) == 1 and len(distinctive_hits) == 1)
            or len(distinctive_hits) >= 2
        )
        ok_prescriptive = (
            len(distinctive_hits) >= 3
            and len(distinctive_exc) > 0
            and (len(distinctive_hits) / min(len(distinctive_exc), len(q_stems))) >= 0.35
        )
        if ok_compact or ok_prescriptive:
            matched.append(exc_text)
    return matched


def _has_cycle_or_reach(edges: dict[str, set[str]], start: str, target: str) -> bool:
    """Return True if `target` is reachable from `start` in directed supersession graph `edges`."""
    visited: set[str] = set()
    stack = [start]
    while stack:
        node = stack.pop()
        if node == target:
            return True
        if node in visited:
            continue
        visited.add(node)
        stack.extend(edges.get(node, ()))
    return False


def _detect_any_cycle(edges: dict[str, set[str]]) -> list[str] | None:
    """Return a list of rule IDs participating in a directed cycle, or None if acyclic."""
    state: dict[str, int] = {}  # 0=unvisited, 1=visiting, 2=done
    path: list[str] = []

    def _dfs(node: str) -> list[str] | None:
        state[node] = 1
        path.append(node)
        for nxt in sorted(edges.get(node, ())):
            st = state.get(nxt, 0)
            if st == 1:
                idx = path.index(nxt)
                return path[idx:] + [nxt]
            if st == 0:
                found = _dfs(nxt)
                if found is not None:
                    return found
        path.pop()
        state[node] = 2
        return None

    for node in sorted(edges):
        if state.get(node, 0) == 0:
            found = _dfs(node)
            if found is not None:
                return found
    return None


# --------------------------------------------------------------------------- JSONL reading & replay


def _read_text_retry(path: Path) -> str:
    last_err: PermissionError | None = None
    for attempt in range(10):
        try:
            return path.read_text(encoding="utf-8")
        except PermissionError as exc:
            last_err = exc
            if os.name != "nt":
                raise
            time.sleep(min(0.05, 0.01 * (attempt + 1)))
    if last_err is not None:
        raise last_err
    return path.read_text(encoding="utf-8")


def _read_jsonl_strict(path: Path) -> list[tuple[int, dict[str, Any]]]:
    """Read a JSONL journal strictly, raising RuleJournalError with 1-based line number on corruption."""
    if not path.exists():
        return []
    raw_text = _read_text_retry(path)
    records: list[tuple[int, dict[str, Any]]] = []
    for lineno, line in enumerate(raw_text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        try:
            obj = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise RuleJournalError(f"{path.name} line {lineno}: malformed JSON ({exc.msg})") from exc
        if not isinstance(obj, dict):
            raise RuleJournalError(f"{path.name} line {lineno}: expected JSON object, got {type(obj).__name__}")
        records.append((lineno, obj))
    return records


def _replay_rule_events(
    records: list[tuple[int, dict[str, Any]]],
    ledger_by_id: dict[str, dict[str, Any]],
    *,
    verify_refs: bool,
) -> tuple[dict[str, dict[str, Any]], dict[str, list[dict[str, Any]]], list[dict[str, Any]], set[str]]:
    """Replay append-only rule events deterministically, collecting validation errors."""
    rules: dict[str, dict[str, Any]] = {}
    histories: dict[str, list[dict[str, Any]]] = {}
    errors: list[dict[str, Any]] = []
    seen_event_ids: set[str] = set()
    # Directed graph: newer_rule_id -> {older_rule_id}
    supersede_edges: dict[str, set[str]] = {}

    def _err(lineno: int, code: str, message: str) -> None:
        errors.append({"line": lineno, "code": code, "message": message})

    def _check_refs(lineno: int, field: str, refs: list[str]) -> None:
        if not verify_refs:
            return
        missing = [r for r in refs if r not in ledger_by_id]
        if missing:
            _err(lineno, "unknown_sim_ref", f"{field} references nonexistent SIM entry ID(s): {', '.join(missing)}")

    for lineno, event in records:
        etype = str(event.get("event_type") or "").strip()
        eid = str(event.get("event_id") or "").strip()
        rid = str(event.get("rule_id") or "").strip()
        schema_ver = event.get("schema_version")

        if etype not in VALID_RULE_EVENTS:
            _err(lineno, "invalid_event_type", f"Unknown event_type '{etype}'")
            continue
        if not eid:
            _err(lineno, "missing_event_id", "Missing required non-empty 'event_id'")
            continue
        if eid in seen_event_ids:
            _err(lineno, "duplicate_event_id", f"Duplicate event_id '{eid}'")
            continue
        seen_event_ids.add(eid)

        if not rid:
            _err(lineno, "missing_rule_id", "Missing required non-empty 'rule_id'")
            continue
        if isinstance(schema_ver, bool) or not isinstance(schema_ver, int) or schema_ver < 1:
            _err(lineno, "invalid_schema_version", f"Invalid schema_version '{schema_ver}'; expected integer >= 1")
            continue

        if etype == "rule_proposed":
            if rid in rules:
                _err(lineno, "duplicate_rule_id", f"rule_proposed cannot reuse existing rule_id '{rid}'")
                continue
            when = _clean_single_line(event.get("when"))
            action_do = _clean_single_line(event.get("action_do"))
            action_avoid = _clean_single_line(event.get("action_avoid"))
            because = _clean_single_line(event.get("because"))
            source_refs = _dedupe_refs(event.get("source_refs"))
            raw_status = str(event.get("status") or "candidate").strip()
            supersedes = str(event.get("supersedes")).strip() if event.get("supersedes") else None

            if not when:
                _err(lineno, "missing_when", f"{rid}: 'when' must be non-empty")
            if not action_do and not action_avoid:
                _err(lineno, "missing_action", f"{rid}: at least one of 'action_do' or 'action_avoid' must be non-empty")
            if not because:
                _err(lineno, "missing_because", f"{rid}: 'because' must be non-empty")
            if not source_refs:
                _err(lineno, "missing_source_refs", f"{rid}: 'source_refs' must contain at least one SIM ID")
            else:
                _check_refs(lineno, "source_refs", source_refs)
            if raw_status != "candidate":
                _err(lineno, "invalid_initial_status", f"{rid}: rule_proposed must start in 'candidate', got '{raw_status}'")
            if supersedes is not None:
                if supersedes == rid:
                    _err(lineno, "supersede_self", f"{rid}: rule cannot supersede itself")
                elif supersedes not in rules:
                    _err(lineno, "unknown_supersedes", f"{rid}: supersedes nonexistent rule_id '{supersedes}'")
                else:
                    supersede_edges.setdefault(rid, set()).add(supersedes)

            scope = _normalize_scope(event.get("scope") if isinstance(event.get("scope"), dict) else None)
            exceptions = _normalize_str_list(event.get("exceptions"), max_items=30, max_len=240)
            ev_obj = event.get("evidence") if isinstance(event.get("evidence"), dict) else {}
            sup_refs = _dedupe_refs([*source_refs, *(ev_obj.get("supporting_refs") or [])])
            con_refs = _dedupe_refs(ev_obj.get("contradicting_refs") or [])
            if sup_refs:
                _check_refs(lineno, "supporting_refs", sup_refs)
            if con_refs:
                _check_refs(lineno, "contradicting_refs", con_refs)

            created_at = str(event.get("created_at") or "").strip()
            if not created_at:
                _err(lineno, "missing_created_at", f"{rid}: 'created_at' must be non-empty")

            materialized: dict[str, Any] = {
                "rule_id": rid,
                "schema_version": schema_ver,
                "when": when,
                "action_do": action_do,
                "action_avoid": action_avoid,
                "because": because,
                "exceptions": exceptions,
                "scope": scope,
                "source_refs": source_refs,
                "status": "candidate",
                "supersedes": supersedes,
                "superseded_by": None,
                "evidence": compute_rule_evidence(sup_refs, con_refs, ledger_by_id),
                "proposed_by": _clean_single_line(event.get("proposed_by"), max_len=120),
                "created_at": created_at,
                "reviewed_at": None,
                "review_note": _clean_single_line(event.get("review_note"), max_len=400),
            }
            # Preserve unrecognized additive fields for forward compatibility
            for k, v in event.items():
                if k not in _CORE_EVENT_KEYS and k not in materialized:
                    materialized[k] = v

            rules[rid] = materialized
            histories[rid] = [dict(event)]
            continue

        # All subsequent events target an existing rule_id
        if rid not in rules:
            _err(lineno, "unknown_rule_id", f"{etype} references nonexistent rule_id '{rid}'")
            continue

        rule = rules[rid]
        cur_status = rule["status"]
        review_ts = str(event.get("reviewed_at") or event.get("created_at") or "").strip()
        review_note = _clean_single_line(event.get("review_note"), max_len=400)

        if etype == "rule_approved":
            if cur_status not in ("candidate", "contested"):
                _err(lineno, "illegal_transition", f"{rid}: cannot approve rule in status '{cur_status}'")
                continue
            if not rule["source_refs"]:
                _err(lineno, "missing_source_refs", f"{rid}: cannot approve rule with zero verified source_refs")
                continue
            _check_refs(lineno, "source_refs", rule["source_refs"])
            rule["status"] = "active"
            rule["reviewed_at"] = review_ts or rule.get("reviewed_at")
            if review_note:
                rule["review_note"] = review_note

        elif etype == "rule_evidence_added":
            if cur_status == "archived":
                _err(lineno, "illegal_transition", f"{rid}: cannot add evidence to archived rule")
                continue
            add_sup = _dedupe_refs(event.get("supporting_refs") or event.get("source_refs"))
            add_con = _dedupe_refs(event.get("contradicting_refs"))
            if not add_sup and not add_con:
                _err(lineno, "missing_evidence_refs", f"{rid}: rule_evidence_added requires supporting_refs or contradicting_refs")
                continue
            _check_refs(lineno, "supporting_refs", add_sup)
            _check_refs(lineno, "contradicting_refs", add_con)
            rule["source_refs"] = _dedupe_refs([*rule["source_refs"], *add_sup])
            sup_refs = _dedupe_refs([*rule["evidence"]["supporting_refs"], *add_sup])
            con_refs = _dedupe_refs([*rule["evidence"]["contradicting_refs"], *add_con])
            rule["evidence"] = compute_rule_evidence(sup_refs, con_refs, ledger_by_id)
            if review_note:
                rule["review_note"] = review_note

        elif etype == "rule_contested":
            if cur_status not in ("candidate", "active", "contested"):
                _err(lineno, "illegal_transition", f"{rid}: cannot contest rule in status '{cur_status}'")
                continue
            con_add = _dedupe_refs(event.get("contradicting_refs") or event.get("source_refs"))
            if not con_add:
                _err(lineno, "missing_contradicting_refs", f"{rid}: rule_contested requires at least one contradicting SIM ref")
                continue
            _check_refs(lineno, "contradicting_refs", con_add)
            sup_refs = list(rule["evidence"]["supporting_refs"])
            con_refs = _dedupe_refs([*rule["evidence"]["contradicting_refs"], *con_add])
            rule["status"] = "contested"
            rule["evidence"] = compute_rule_evidence(sup_refs, con_refs, ledger_by_id)
            rule["reviewed_at"] = review_ts or rule.get("reviewed_at")
            if review_note:
                rule["review_note"] = review_note

        elif etype == "rule_superseded":
            if cur_status not in ("candidate", "active", "contested"):
                _err(lineno, "illegal_transition", f"{rid}: cannot supersede rule in status '{cur_status}'")
                continue
            by_id = str(event.get("superseded_by") or "").strip()
            if not by_id:
                _err(lineno, "missing_superseded_by", f"{rid}: rule_superseded requires non-empty 'superseded_by'")
                continue
            if by_id == rid:
                _err(lineno, "supersede_self", f"{rid}: rule cannot supersede itself")
                continue
            if by_id not in rules:
                _err(lineno, "unknown_superseded_by", f"{rid}: replacement rule_id '{by_id}' does not exist")
                continue
            if rules[by_id]["status"] == "archived":
                _err(lineno, "archived_replacement", f"{rid}: replacement rule_id '{by_id}' is archived")
                continue
            if _has_cycle_or_reach(supersede_edges, rid, by_id):
                _err(lineno, "supersede_cycle", f"{rid}: superseding by '{by_id}' creates a cycle")
                continue
            supersede_edges.setdefault(by_id, set()).add(rid)
            rule["status"] = "superseded"
            rule["superseded_by"] = by_id
            rule["reviewed_at"] = review_ts or rule.get("reviewed_at")
            if review_note:
                rule["review_note"] = review_note
            if rules[by_id].get("supersedes") is None:
                rules[by_id]["supersedes"] = rid

        elif etype == "rule_archived":
            if cur_status == "archived":
                _err(lineno, "illegal_transition", f"{rid}: rule is already archived")
                continue
            rule["status"] = "archived"
            rule["reviewed_at"] = review_ts or rule.get("reviewed_at")
            if review_note:
                rule["review_note"] = review_note

        # Preserve any unrecognized additive keys on update events too
        for k, v in event.items():
            if k not in _CORE_EVENT_KEYS:
                rule[k] = v

        histories[rid].append(dict(event))

    cycle = _detect_any_cycle(supersede_edges)
    if cycle is not None:
        errors.append(
            {
                "line": 0,
                "code": "supersede_cycle",
                "message": f"Superseding cycle detected: {' -> '.join(cycle)}",
            }
        )

    return rules, histories, errors, seen_event_ids


def _append_rule_event_locked(path: Path, event: dict[str, Any]) -> None:
    """Append one serialized JSONL event crash-atomically while caller holds `.crsi_rules.lock`."""
    existing = _read_text_retry(path) if path.exists() else ""
    if existing and not existing.endswith("\n"):
        existing += "\n"
    line = json.dumps(event, ensure_ascii=False)
    atomic_write_text(path, existing + line + "\n")


# --------------------------------------------------------------------------- public read & validate APIs


def load_rules(
    project_dir: str | Path,
    *,
    include_history: bool = False,
    status: str | None = None,
    ledger_name: str = "sim_ledger.json",
) -> list[dict[str, Any]]:
    """Deterministically materialize current Conditional Rules from `crsi_rules.jsonl`."""
    root = Path(project_dir).resolve()
    jpath = rules_path_for(root)
    if not jpath.exists():
        return []

    records = _read_jsonl_strict(jpath)
    if not records:
        return []

    ledger_by_id, _ = _load_ledger_index(root, ledger_name=ledger_name, required=False)
    rules, histories, errors, _ = _replay_rule_events(records, ledger_by_id, verify_refs=False)
    if errors:
        first = errors[0]
        raise RuleJournalError(f"{jpath.name} line {first['line']}: {first['message']}")

    wanted_status = str(status).strip().lower() if status else None
    if wanted_status and wanted_status != "all" and wanted_status not in VALID_RULE_STATUSES:
        raise RuleJournalError(
            f"Invalid status filter '{status}'. Must be one of: {', '.join(VALID_RULE_STATUSES)}, all"
        )

    out: list[dict[str, Any]] = []
    for rid, rule in rules.items():
        if wanted_status and wanted_status != "all" and rule["status"] != wanted_status:
            continue
        item = dict(rule)
        item["scope"] = {
            "stack_tags": list(rule["scope"]["stack_tags"]),
            "concept_tags": list(rule["scope"]["concept_tags"]),
            "path_patterns": list(rule["scope"]["path_patterns"]),
        }
        item["exceptions"] = list(rule["exceptions"])
        item["source_refs"] = list(rule["source_refs"])
        item["evidence"] = {
            **rule["evidence"],
            "supporting_refs": list(rule["evidence"]["supporting_refs"]),
            "contradicting_refs": list(rule["evidence"]["contradicting_refs"]),
        }
        if include_history:
            item["history"] = [dict(ev) for ev in histories.get(rid, [])]
        out.append(item)
    return out


def get_rule(
    project_dir: str | Path,
    rule_id: str,
    *,
    include_history: bool = False,
    ledger_name: str = "sim_ledger.json",
) -> dict[str, Any]:
    """Retrieve a single materialized Conditional Rule by `rule_id`."""
    wanted = str(rule_id or "").strip()
    for rule in load_rules(project_dir, include_history=include_history, ledger_name=ledger_name):
        if rule["rule_id"] == wanted:
            return rule
    raise KeyError(f"Rule '{wanted}' not found in {rules_path_for(project_dir)}")


def validate_rule_journal(
    project_dir: str | Path,
    *,
    ledger_name: str = "sim_ledger.json",
) -> dict[str, Any]:
    """Fail-closed validator for `crsi_rules.jsonl` against `sim_ledger.json`."""
    root = Path(project_dir).resolve()
    jpath = rules_path_for(root)
    if not jpath.exists():
        return {
            "valid": True,
            "journal_path": str(jpath),
            "exists": False,
            "event_count": 0,
            "rule_count": 0,
            "status_counts": {},
            "errors": [],
            "warnings": [],
        }

    try:
        records = _read_jsonl_strict(jpath)
    except RuleJournalError as exc:
        line_match = re.search(r"\bline\s+(\d+):", str(exc))
        lineno = int(line_match.group(1)) if line_match else 0
        return {
            "valid": False,
            "journal_path": str(jpath),
            "exists": True,
            "event_count": 0,
            "rule_count": 0,
            "status_counts": {},
            "errors": [{"line": lineno, "code": "corrupt_jsonl", "message": str(exc)}],
            "warnings": [],
        }

    if not records:
        return {
            "valid": True,
            "journal_path": str(jpath),
            "exists": True,
            "event_count": 0,
            "rule_count": 0,
            "status_counts": {},
            "errors": [],
            "warnings": [],
        }

    try:
        ledger_by_id, ledger_exists = _load_ledger_index(root, ledger_name=ledger_name, required=True)
    except RuleJournalError as exc:
        return {
            "valid": False,
            "journal_path": str(jpath),
            "exists": True,
            "event_count": len(records),
            "rule_count": 0,
            "status_counts": {},
            "errors": [{"line": 0, "code": "ledger_unavailable", "message": str(exc)}],
            "warnings": [],
        }

    rules, _, errors, _ = _replay_rule_events(records, ledger_by_id, verify_refs=ledger_exists)
    warnings: list[dict[str, Any]] = []
    if ledger_exists and not errors:
        for lineno, event in records:
            if event.get("event_type") != "rule_proposed":
                continue
            persisted_ev = event.get("evidence")
            if not isinstance(persisted_ev, dict):
                continue
            rid = str(event.get("rule_id") or "").strip()
            s_refs = _dedupe_refs(event.get("source_refs"))
            sup_refs = _dedupe_refs(event.get("supporting_refs") or s_refs)
            con_refs = _dedupe_refs(event.get("contradicting_refs"))
            expected_ev = compute_rule_evidence(sup_refs, con_refs, ledger_by_id)
            mismatched_keys = [
                k
                for k in ("distinct_tasks", "blocking_severity", "max_negative_delta")
                if persisted_ev.get(k) != expected_ev.get(k)
            ]
            if mismatched_keys:
                warnings.append(
                    {
                        "line": lineno,
                        "code": "evidence_drift",
                        "rule_id": rid,
                        "fields": mismatched_keys,
                        "message": (
                            f"{rid}: persisted on-disk evidence differs from sim_ledger.json truth "
                            f"for {', '.join(mismatched_keys)} (replay recomputes authoritative values)."
                        ),
                    }
                )

    status_counts: dict[str, int] = {}
    for rule in rules.values():
        st = str(rule.get("status") or "")
        status_counts[st] = status_counts.get(st, 0) + 1

    return {
        "valid": len(errors) == 0,
        "journal_path": str(jpath),
        "exists": True,
        "event_count": len(records),
        "rule_count": len(rules),
        "status_counts": status_counts,
        "errors": errors,
        "warnings": warnings,
    }


# --------------------------------------------------------------------------- public mutation APIs


def _load_locked_state(
    root: Path,
    ledger_name: str,
) -> tuple[Path, dict[str, dict[str, Any]], dict[str, dict[str, Any]], set[str]]:
    jpath = rules_path_for(root)
    ledger_by_id, _ = _load_ledger_index(root, ledger_name=ledger_name, required=True)
    records = _read_jsonl_strict(jpath)
    rules, _, errors, seen_event_ids = _replay_rule_events(records, ledger_by_id, verify_refs=True)
    if errors:
        first = errors[0]
        raise RuleJournalError(f"Cannot mutate corrupt rule journal ({jpath.name} line {first['line']}): {first['message']}")
    return jpath, ledger_by_id, rules, seen_event_ids


def _verify_refs_exist(refs: list[str], ledger_by_id: dict[str, dict[str, Any]], field: str) -> None:
    if not refs:
        raise RuleJournalError(f"'{field}' must include at least one verified SIM entry ID.")
    missing = [r for r in refs if r not in ledger_by_id]
    if missing:
        raise RuleJournalError(f"'{field}' references nonexistent SIM entry ID(s): {', '.join(missing)}")


def propose_rule(
    project_dir: str | Path,
    *,
    when: str,
    action_do: str = "",
    action_avoid: str = "",
    because: str,
    source_refs: list[str] | str,
    exceptions: list[str] | str | None = None,
    stack_tags: list[str] | str | None = None,
    concept_tags: list[str] | str | None = None,
    path_patterns: list[str] | str | None = None,
    proposed_by: str = "",
    supersedes: str | None = None,
    review_note: str = "",
    id_mode: str | None = None,
    device_alias: str | None = None,
    home_dir: str | Path | None = None,
    ledger_name: str = "sim_ledger.json",
    lock_timeout: float = _DEFAULT_LOCK_TIMEOUT,
) -> dict[str, Any]:
    """Propose a new Conditional Rule (`candidate`) backed by real `SIM-XXXX` entries.

    Idempotently returns an existing non-archived/non-superseded rule with `duplicate=True`
    if an identical `(when, action_do, action_avoid, scope)` proposal already exists.
    """
    root = Path(project_dir).resolve()
    clean_when = _clean_single_line(when)
    clean_do = _clean_single_line(action_do)
    clean_avoid = _clean_single_line(action_avoid)
    clean_because = _clean_single_line(because)
    clean_refs = _dedupe_refs(source_refs)
    clean_exceptions = _normalize_str_list(exceptions, max_items=30, max_len=240)
    clean_scope = _normalize_scope(
        stack_tags=stack_tags,
        concept_tags=concept_tags,
        path_patterns=path_patterns,
        strict_relative_paths=True,
    )
    clean_by = _clean_single_line(proposed_by, max_len=120)
    clean_supersedes = str(supersedes).strip() if supersedes else None
    clean_note = _clean_single_line(review_note, max_len=400)

    if not clean_when:
        raise RuleJournalError("'when' must be a non-empty precondition.")
    if not clean_do and not clean_avoid:
        raise RuleJournalError("At least one of 'action_do' or 'action_avoid' must be non-empty.")
    if not clean_because:
        raise RuleJournalError("'because' must be a non-empty causal explanation.")

    fp = _proposal_fingerprint(clean_when, clean_do, clean_avoid, clean_scope)

    with file_lock(rules_lock_path_for(root), timeout=lock_timeout):
        jpath, ledger_by_id, rules, seen_event_ids = _load_locked_state(root, ledger_name)
        _verify_refs_exist(clean_refs, ledger_by_id, "source_refs")

        if clean_supersedes is not None and clean_supersedes not in rules:
            raise RuleJournalError(f"Cannot propose rule superseding nonexistent rule_id '{clean_supersedes}'.")

        # Idempotent duplicate guard across active/candidate/contested rules
        for existing in rules.values():
            if existing["status"] in ("archived", "superseded"):
                continue
            existing_fp = _proposal_fingerprint(
                existing["when"],
                existing["action_do"],
                existing["action_avoid"],
                existing["scope"],
            )
            if existing_fp == fp:
                return {**existing, "created": False, "duplicate": True}

        rule_id = _generate_prefixed_id(
            "RULE",
            set(rules.keys()),
            id_mode=id_mode,
            device_alias=device_alias,
            home_dir=home_dir,
        )
        event_id = _generate_prefixed_id(
            "EVT",
            seen_event_ids,
            id_mode=id_mode,
            device_alias=device_alias,
            home_dir=home_dir,
        )
        now = _now_iso()
        evidence = compute_rule_evidence(clean_refs, [], ledger_by_id)
        event = {
            "event_type": "rule_proposed",
            "event_id": event_id,
            "rule_id": rule_id,
            "schema_version": RULE_SCHEMA_VERSION,
            "when": clean_when,
            "action_do": clean_do,
            "action_avoid": clean_avoid,
            "because": clean_because,
            "exceptions": clean_exceptions,
            "scope": clean_scope,
            "source_refs": clean_refs,
            "status": "candidate",
            "supersedes": clean_supersedes,
            "evidence": evidence,
            "proposed_by": clean_by,
            "created_at": now,
            "reviewed_at": None,
            "review_note": clean_note,
        }
        _append_rule_event_locked(jpath, event)

    materialized = get_rule(root, rule_id, ledger_name=ledger_name)
    return {**materialized, "created": True, "duplicate": False}


def approve_rule(
    project_dir: str | Path,
    rule_id: str,
    *,
    review_note: str = "",
    promote_global: bool = False,
    id_mode: str | None = None,
    device_alias: str | None = None,
    home_dir: str | Path | None = None,
    ledger_name: str = "sim_ledger.json",
    lock_timeout: float = _DEFAULT_LOCK_TIMEOUT,
) -> dict[str, Any]:
    """Approve a `candidate` or `contested` rule into `active` status (optionally promoting globally)."""
    root = Path(project_dir).resolve()
    target_id = str(rule_id or "").strip()
    clean_note = _clean_single_line(review_note, max_len=400)

    with file_lock(rules_lock_path_for(root), timeout=lock_timeout):
        jpath, ledger_by_id, rules, seen_event_ids = _load_locked_state(root, ledger_name)
        if target_id not in rules:
            raise KeyError(f"Rule '{target_id}' not found in {jpath}")
        rule = rules[target_id]
        if rule["status"] not in ("candidate", "contested"):
            raise RuleJournalError(f"Cannot approve rule '{target_id}' from status '{rule['status']}'.")
        _verify_refs_exist(rule["source_refs"], ledger_by_id, "source_refs")

        event_id = _generate_prefixed_id(
            "EVT",
            seen_event_ids,
            id_mode=id_mode,
            device_alias=device_alias,
            home_dir=home_dir,
        )
        now = _now_iso()
        event = {
            "event_type": "rule_approved",
            "event_id": event_id,
            "rule_id": target_id,
            "schema_version": RULE_SCHEMA_VERSION,
            "created_at": now,
            "reviewed_at": now,
            "review_note": clean_note,
        }
        _append_rule_event_locked(jpath, event)

    updated = get_rule(root, target_id, ledger_name=ledger_name)
    if promote_global:
        promoted = promote_rule_to_global(root, target_id, home_dir=home_dir, ledger_name=ledger_name)
        updated["promoted_global"] = promoted
    return updated


def add_rule_evidence(
    project_dir: str | Path,
    rule_id: str,
    *,
    supporting_refs: list[str] | str | None = None,
    contradicting_refs: list[str] | str | None = None,
    review_note: str = "",
    id_mode: str | None = None,
    device_alias: str | None = None,
    home_dir: str | Path | None = None,
    ledger_name: str = "sim_ledger.json",
    lock_timeout: float = _DEFAULT_LOCK_TIMEOUT,
) -> dict[str, Any]:
    """Attach verified supporting and/or contradicting `SIM-XXXX` refs to an existing rule."""
    root = Path(project_dir).resolve()
    target_id = str(rule_id or "").strip()
    add_sup = _dedupe_refs(supporting_refs)
    add_con = _dedupe_refs(contradicting_refs)
    if not add_sup and not add_con:
        raise RuleJournalError("add_rule_evidence requires at least one supporting_ref or contradicting_ref.")
    clean_note = _clean_single_line(review_note, max_len=400)

    with file_lock(rules_lock_path_for(root), timeout=lock_timeout):
        jpath, ledger_by_id, rules, seen_event_ids = _load_locked_state(root, ledger_name)
        if target_id not in rules:
            raise KeyError(f"Rule '{target_id}' not found in {jpath}")
        if rules[target_id]["status"] == "archived":
            raise RuleJournalError(f"Cannot add evidence to archived rule '{target_id}'.")
        if add_sup:
            _verify_refs_exist(add_sup, ledger_by_id, "supporting_refs")
        if add_con:
            _verify_refs_exist(add_con, ledger_by_id, "contradicting_refs")

        event_id = _generate_prefixed_id(
            "EVT",
            seen_event_ids,
            id_mode=id_mode,
            device_alias=device_alias,
            home_dir=home_dir,
        )
        now = _now_iso()
        event = {
            "event_type": "rule_evidence_added",
            "event_id": event_id,
            "rule_id": target_id,
            "schema_version": RULE_SCHEMA_VERSION,
            "supporting_refs": add_sup,
            "contradicting_refs": add_con,
            "created_at": now,
            "review_note": clean_note,
        }
        _append_rule_event_locked(jpath, event)

    return get_rule(root, target_id, ledger_name=ledger_name)


def contest_rule(
    project_dir: str | Path,
    rule_id: str,
    *,
    source_refs: list[str] | str,
    review_note: str = "",
    id_mode: str | None = None,
    device_alias: str | None = None,
    home_dir: str | Path | None = None,
    ledger_name: str = "sim_ledger.json",
    lock_timeout: float = _DEFAULT_LOCK_TIMEOUT,
) -> dict[str, Any]:
    """Mark a rule `contested` with at least one verified contradicting `SIM-XXXX` reference."""
    root = Path(project_dir).resolve()
    target_id = str(rule_id or "").strip()
    con_refs = _dedupe_refs(source_refs)
    clean_note = _clean_single_line(review_note, max_len=400)

    with file_lock(rules_lock_path_for(root), timeout=lock_timeout):
        jpath, ledger_by_id, rules, seen_event_ids = _load_locked_state(root, ledger_name)
        if target_id not in rules:
            raise KeyError(f"Rule '{target_id}' not found in {jpath}")
        if rules[target_id]["status"] not in ("candidate", "active", "contested"):
            raise RuleJournalError(f"Cannot contest rule '{target_id}' from status '{rules[target_id]['status']}'.")
        _verify_refs_exist(con_refs, ledger_by_id, "contradicting_refs")

        event_id = _generate_prefixed_id(
            "EVT",
            seen_event_ids,
            id_mode=id_mode,
            device_alias=device_alias,
            home_dir=home_dir,
        )
        now = _now_iso()
        event = {
            "event_type": "rule_contested",
            "event_id": event_id,
            "rule_id": target_id,
            "schema_version": RULE_SCHEMA_VERSION,
            "contradicting_refs": con_refs,
            "created_at": now,
            "reviewed_at": now,
            "review_note": clean_note,
        }
        _append_rule_event_locked(jpath, event)

    updated = get_rule(root, target_id, ledger_name=ledger_name)
    if _retract_global_rule_if_present(root, target_id, home_dir=home_dir, lock_timeout=lock_timeout):
        updated["global_retracted"] = True
    return updated


def supersede_rule(
    project_dir: str | Path,
    rule_id: str,
    *,
    by_rule_id: str,
    review_note: str = "",
    id_mode: str | None = None,
    device_alias: str | None = None,
    home_dir: str | Path | None = None,
    ledger_name: str = "sim_ledger.json",
    lock_timeout: float = _DEFAULT_LOCK_TIMEOUT,
) -> dict[str, Any]:
    """Mark `rule_id` as `superseded` by an existing, acyclic replacement `by_rule_id`."""
    root = Path(project_dir).resolve()
    target_id = str(rule_id or "").strip()
    replacement_id = str(by_rule_id or "").strip()
    clean_note = _clean_single_line(review_note, max_len=400)

    if not replacement_id:
        raise RuleJournalError("'by_rule_id' must be a non-empty replacement rule_id.")
    if target_id == replacement_id:
        raise RuleJournalError(f"Rule '{target_id}' cannot supersede itself.")

    with file_lock(rules_lock_path_for(root), timeout=lock_timeout):
        jpath, _, rules, seen_event_ids = _load_locked_state(root, ledger_name)
        if target_id not in rules:
            raise KeyError(f"Rule '{target_id}' not found in {jpath}")
        if replacement_id not in rules:
            raise KeyError(f"Replacement rule '{replacement_id}' not found in {jpath}")
        if rules[target_id]["status"] not in ("candidate", "active", "contested"):
            raise RuleJournalError(f"Cannot supersede rule '{target_id}' from status '{rules[target_id]['status']}'.")
        if rules[replacement_id]["status"] == "archived":
            raise RuleJournalError(f"Replacement rule '{replacement_id}' is archived.")

        # Build current supersession graph and verify adding replacement_id -> target_id creates no cycle
        edges: dict[str, set[str]] = {}
        for rid, item in rules.items():
            sup_old = item.get("supersedes")
            if sup_old:
                edges.setdefault(rid, set()).add(str(sup_old))
            sup_by = item.get("superseded_by")
            if sup_by:
                edges.setdefault(str(sup_by), set()).add(rid)
        if _has_cycle_or_reach(edges, target_id, replacement_id):
            raise RuleJournalError(
                f"Cannot supersede '{target_id}' by '{replacement_id}': would create a superseding cycle."
            )

        event_id = _generate_prefixed_id(
            "EVT",
            seen_event_ids,
            id_mode=id_mode,
            device_alias=device_alias,
            home_dir=home_dir,
        )
        now = _now_iso()
        event = {
            "event_type": "rule_superseded",
            "event_id": event_id,
            "rule_id": target_id,
            "superseded_by": replacement_id,
            "schema_version": RULE_SCHEMA_VERSION,
            "created_at": now,
            "reviewed_at": now,
            "review_note": clean_note,
        }
        _append_rule_event_locked(jpath, event)

    updated = get_rule(root, target_id, ledger_name=ledger_name)
    if _retract_global_rule_if_present(root, target_id, home_dir=home_dir, lock_timeout=lock_timeout):
        updated["global_retracted"] = True
    return updated


def archive_rule(
    project_dir: str | Path,
    rule_id: str,
    *,
    review_note: str = "",
    id_mode: str | None = None,
    device_alias: str | None = None,
    home_dir: str | Path | None = None,
    ledger_name: str = "sim_ledger.json",
    lock_timeout: float = _DEFAULT_LOCK_TIMEOUT,
) -> dict[str, Any]:
    """Retire a rule into terminal `archived` status without erasing journal history."""
    root = Path(project_dir).resolve()
    target_id = str(rule_id or "").strip()
    clean_note = _clean_single_line(review_note, max_len=400)

    with file_lock(rules_lock_path_for(root), timeout=lock_timeout):
        jpath, _, rules, seen_event_ids = _load_locked_state(root, ledger_name)
        if target_id not in rules:
            raise KeyError(f"Rule '{target_id}' not found in {jpath}")
        if rules[target_id]["status"] == "archived":
            raise RuleJournalError(f"Rule '{target_id}' is already archived.")

        event_id = _generate_prefixed_id(
            "EVT",
            seen_event_ids,
            id_mode=id_mode,
            device_alias=device_alias,
            home_dir=home_dir,
        )
        now = _now_iso()
        event = {
            "event_type": "rule_archived",
            "event_id": event_id,
            "rule_id": target_id,
            "schema_version": RULE_SCHEMA_VERSION,
            "created_at": now,
            "reviewed_at": now,
            "review_note": clean_note,
        }
        _append_rule_event_locked(jpath, event)

    updated = get_rule(root, target_id, ledger_name=ledger_name)
    if _retract_global_rule_if_present(root, target_id, home_dir=home_dir, lock_timeout=lock_timeout):
        updated["global_retracted"] = True
    return updated


# --------------------------------------------------------------------------- sanitized global rule export/import


def _retract_global_rule_if_present(
    project_dir: Path,
    rule_id: str,
    *,
    home_dir: str | Path | None = None,
    lock_timeout: float = _DEFAULT_LOCK_TIMEOUT,
) -> bool:
    """Remove a previously promoted global rule if its local source is contested, superseded, or archived."""
    gpath = global_rules_path(home_dir)
    if not gpath.exists():
        return False
    origin_project = _clean_single_line(project_dir.name, max_len=80) or "project"
    target_key = f"{origin_project}:{rule_id}"
    try:
        with file_lock(global_rules_lock_path(home_dir), timeout=lock_timeout):
            if not gpath.exists():
                return False
            existing_records = _read_jsonl_strict(gpath)
            kept: list[dict[str, Any]] = []
            removed = False
            for _, item in existing_records:
                key = str(item.get("global_key") or f"{item.get('origin_project', '')}:{item.get('rule_id', '')}")
                if key == target_key:
                    removed = True
                else:
                    kept.append(item)
            if not removed:
                return False
            content = ("\n".join(json.dumps(item, ensure_ascii=False) for item in kept) + "\n") if kept else ""
            atomic_write_text(gpath, content)
    except (OSError, RuleJournalError):
        return False
    return True


def promote_rule_to_global(
    project_dir: str | Path,
    rule_id: str,
    *,
    home_dir: str | Path | None = None,
    ledger_name: str = "sim_ledger.json",
    lock_timeout: float = _DEFAULT_LOCK_TIMEOUT,
) -> dict[str, Any]:
    """Export an `active` rule to `$CRSI_HOME/.crsi/global_rules.jsonl` after full privacy scrubbing."""
    root = Path(project_dir).resolve()
    validation = validate_rule_journal(root, ledger_name=ledger_name)
    if not validation["valid"]:
        first = validation["errors"][0]
        raise RuleJournalError(f"Cannot promote rule from invalid journal: {first['message']}")

    rule = get_rule(root, rule_id, ledger_name=ledger_name)
    if rule["status"] != "active":
        raise RuleJournalError(
            f"Only 'active' rules can be promoted globally; '{rule['rule_id']}' is '{rule['status']}'."
        )

    origin_project = _clean_single_line(root.name, max_len=80) or "project"
    global_record: dict[str, Any] = {
        "schema_version": RULE_SCHEMA_VERSION,
        "global_key": f"{origin_project}:{rule['rule_id']}",
        "rule_id": rule["rule_id"],
        "origin_project": origin_project,
        "when": _clean_single_line(rule["when"]),
        "action_do": _clean_single_line(rule["action_do"]),
        "action_avoid": _clean_single_line(rule["action_avoid"]),
        "because": _clean_single_line(rule["because"]),
        "exceptions": [_clean_single_line(item, max_len=240) for item in rule.get("exceptions") or [] if str(item).strip()],
        "scope": _normalize_scope(rule.get("scope"), strict_relative_paths=True),
        "source_refs": list(rule.get("source_refs") or []),
        "evidence": dict(rule.get("evidence") or {}),
        "status": "active",
        "proposed_by": _clean_single_line(rule.get("proposed_by"), max_len=120),
        "review_note": _clean_single_line(rule.get("review_note"), max_len=400),
        "promoted_at": _now_iso(),
    }

    gpath = global_rules_path(home_dir)
    gpath.parent.mkdir(parents=True, exist_ok=True)
    with file_lock(global_rules_lock_path(home_dir), timeout=lock_timeout):
        existing_records = _read_jsonl_strict(gpath)
        updated: list[dict[str, Any]] = []
        replaced = False
        for _, item in existing_records:
            key = str(item.get("global_key") or f"{item.get('origin_project', '')}:{item.get('rule_id', '')}")
            if key == global_record["global_key"]:
                updated.append(global_record)
                replaced = True
            else:
                updated.append(item)
        if not replaced:
            updated.append(global_record)
        content = "\n".join(json.dumps(item, ensure_ascii=False) for item in updated) + "\n"
        atomic_write_text(gpath, content)

    return {**global_record, "global_rules_path": str(gpath), "updated": replaced}


def load_global_rules(
    home_dir: str | Path | None = None,
    *,
    stack_tags: list[str] | str | None = None,
    concept_tags: list[str] | str | None = None,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """Load sanitized global rules from `$CRSI_HOME/.crsi/global_rules.jsonl` (strict JSONL parsing)."""
    gpath = global_rules_path(home_dir)
    if not gpath.exists():
        return []
    records = _read_jsonl_strict(gpath)
    items = [obj for _, obj in records]

    wanted_stacks = set(_normalize_tags(stack_tags))
    wanted_concepts = set(_normalize_tags(concept_tags))

    if wanted_stacks or wanted_concepts:
        scored: list[tuple[int, int, int, dict[str, Any]]] = []
        for idx, item in enumerate(items):
            scope = item.get("scope") if isinstance(item.get("scope"), dict) else {}
            st = set(_normalize_tags(scope.get("stack_tags")))
            ct = set(_normalize_tags(scope.get("concept_tags")))
            overlap = len(wanted_stacks & st) + 2 * len(wanted_concepts & ct)
            if overlap <= 0:
                continue
            ev = item.get("evidence") if isinstance(item.get("evidence"), dict) else {}
            distinct_tasks = int(ev.get("distinct_tasks") or 0)
            scored.append((overlap, distinct_tasks, idx, item))
        scored.sort(key=lambda row: (row[0], row[1], row[2]), reverse=True)
        items = [row[3] for row in scored]
    else:
        items = list(reversed(items))

    if limit is not None and limit >= 0:
        return items[:limit]
    return items
