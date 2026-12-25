"""One-command handoff briefing for new chat windows, switched models, and new PCs.

`crsi-status` prints everything a fresh AI session needs before touching code:
canonical ledger + recent history, open Rejected approaches, pending snapshot,
detected stacks + eval command, cloud profile source, machine notes, and an
offline CLI probe. It never makes network calls and never prints cloud IDs.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any, Callable

from crsi_kit.events import emit_event
from crsi_kit.git_isolation import get_worktree_status
from crsi_kit.loop_runner import get_snapshot_status
from crsi_kit.memory_index import (
    _clean_origin_label,
    _normalize_rule_record,
    _python_bm25_search,
    _python_bm25_search_rules,
    search_unified_memories,
)
from crsi_kit.plan_store import load_active_plan
from crsi_kit.promotion_firewall import UNVERIFIED_CANDIDATE_TAG, tag_unverified_candidate
from crsi_kit.sim_store import (
    _normalize_str_list,
    _normalize_tags,
    global_lessons_path,
    is_rejection_resolved,
    query_global_lessons,
    resolve_home_dir,
    sanitize_text,
)
from crsi_kit.sparse_filter import filter_episodes_sparse, filter_open_rejections, filter_rejected_by_problem
from crsi_kit.stack_detector import detect_stacks, recommend_eval_command

CHARS_PER_TOKEN = 4

LEDGER_FILENAME = "sim_ledger.json"
LEGACY_LEDGER_PATHS = (Path(".crsi_local") / "sim_ledger.json",)
ENVIRONMENT_NOTES_REL = Path(".crsi") / "environment.md"
LOCAL_ENVIRONMENT_NOTES_REL = Path(".crsi_local") / "environment.md"
MAX_NOTE_LINES = 40

# Tools whose `--version` is native/in-process, fast, and offline.
VERSION_PROBE_TOOLS = ("python", "node", "git", "pytest", "gh")
# Tools that are only located on PATH, never executed: plugin wrappers may download
# binaries on first run, and heavy Node JS wrappers (npm/tsc/clasp/firebase/supabase) are slow on Windows or hit network.
LOCATE_ONLY_TOOLS = ("npm", "tsc", "clasp", "gdrive", "gsheets", "gdocs", "firebase", "supabase")
DEFAULT_TOOLS = VERSION_PROBE_TOOLS + LOCATE_ONLY_TOOLS
PROBE_TIMEOUT_SECONDS = 3


# --------------------------------------------------------------------------- probes


def _default_version_runner(path: str) -> str:
    proc = subprocess.run(
        [path, "--version"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=PROBE_TIMEOUT_SECONDS,
    )
    text = (proc.stdout or proc.stderr or "").strip()
    return text.splitlines()[0].strip() if text else ""


def probe_tools(
    tools: tuple[str, ...] | list[str] = DEFAULT_TOOLS,
    which_fn: Callable[[str], str | None] = shutil.which,
    version_runner: Callable[[str], str] = _default_version_runner,
) -> dict[str, dict[str, Any]]:
    """Locate CLIs on PATH and read versions for safe tools only (offline, no auth checks)."""

    def _probe(name: str) -> tuple[str, dict[str, Any]]:
        path = which_fn(name)
        if not path:
            return name, {"installed": False, "path": None, "version": None, "probed": False}
        if name not in VERSION_PROBE_TOOLS:
            return name, {"installed": True, "path": path, "version": None, "probed": False}
        if version_runner is _default_version_runner:
            if name == "python":
                return name, {
                    "installed": True,
                    "path": path,
                    "version": f"Python {sys.version.split()[0]}",
                    "probed": True,
                }
            if name == "pytest":
                try:
                    import importlib.metadata

                    pv = importlib.metadata.version("pytest")
                    return name, {"installed": True, "path": path, "version": f"pytest {pv}", "probed": True}
                except Exception:  # noqa: BLE001
                    pass
        try:
            version = version_runner(path) or None
        except (OSError, subprocess.SubprocessError):
            version = None
        return name, {"installed": True, "path": path, "version": version, "probed": True}

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = dict(pool.map(_probe, list(tools)))
    return {name: results[name] for name in tools}


# --------------------------------------------------------------------------- helpers


def _find_git_root(start: Path) -> Path | None:
    for candidate in (start, *start.parents):
        if (candidate / ".git").exists():
            return candidate
    return None


def _head_verification_status(
    root: Path,
    git_root: Path | None,
    ledger_path: Path,
) -> dict[str, Any]:
    """Conservatively check if clean git HEAD already matches a full-verified Accepted SIM entry.

    Never returns verified=True when the working tree is dirty, when code commits landed after the
    last ledger commit, or when the last Accepted entry was only a fast-only check.
    """
    if git_root is None or git_root != root:
        return {"available": False, "verified": False, "reason": "not_project_git_root"}
    git_bin = shutil.which("git")
    if not git_bin:
        return {"available": False, "verified": False, "reason": "git_missing"}

    def _git(args: list[str]) -> subprocess.CompletedProcess[str] | None:
        try:
            return subprocess.run(
                [git_bin, *args],
                cwd=str(root),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=5,
            )
        except (OSError, subprocess.SubprocessError):
            return None

    head_proc = _git(["rev-parse", "HEAD"])
    if head_proc is None or head_proc.returncode != 0:
        return {"available": False, "verified": False, "reason": "no_commits"}
    head_full = head_proc.stdout.strip()
    head_short = head_full[:7]

    porcelain_proc = _git(["status", "--porcelain"])
    if porcelain_proc is None or porcelain_proc.returncode != 0:
        return {"available": True, "verified": False, "head_sha": head_short, "reason": "git_status_failed"}
    if porcelain_proc.stdout.strip():
        return {
            "available": True,
            "verified": False,
            "clean": False,
            "head_sha": head_short,
            "reason": "dirty_working_tree",
        }

    if not ledger_path.is_file():
        return {
            "available": True,
            "verified": False,
            "clean": True,
            "head_sha": head_short,
            "reason": "no_ledger",
        }

    ledger_rel = ledger_path.name
    last_ledger_proc = _git(["log", "-n", "1", "--format=%H", "--", ledger_rel])
    if last_ledger_proc is None or last_ledger_proc.returncode != 0:
        return {"available": True, "verified": False, "clean": True, "head_sha": head_short, "reason": "ledger_not_tracked"}
    last_ledger_sha = last_ledger_proc.stdout.strip()
    if not last_ledger_sha or last_ledger_sha != head_full:
        return {
            "available": True,
            "verified": False,
            "clean": True,
            "head_sha": head_short,
            "reason": "commits_after_last_sim_entry",
        }

    try:
        data = json.loads(ledger_path.read_text(encoding="utf-8"))
        entries = data.get("entries") or []
    except (OSError, json.JSONDecodeError):
        return {"available": True, "verified": False, "clean": True, "head_sha": head_short, "reason": "unreadable_ledger"}

    if not entries or not isinstance(entries[-1], dict):
        return {"available": True, "verified": False, "clean": True, "head_sha": head_short, "reason": "empty_ledger"}

    latest = entries[-1]
    verdict = str(latest.get("verdict") or "")
    cand_score = latest.get("candidate_score")
    exit_code = latest.get("eval_exit_code")
    blocking = latest.get("blocking_failures") or []
    observed = str(latest.get("observed_outcome") or "")

    if verdict != "Accepted":
        return {"available": True, "verified": False, "clean": True, "head_sha": head_short, "reason": f"latest_verdict_{verdict.lower()}"}
    if not isinstance(cand_score, (int, float)) or float(cand_score) < 1.0:
        return {"available": True, "verified": False, "clean": True, "head_sha": head_short, "reason": "score_below_1"}
    if exit_code not in (0, None) or blocking:
        return {"available": True, "verified": False, "clean": True, "head_sha": head_short, "reason": "eval_errors"}
    if "fast-only" in observed.lower():
        return {"available": True, "verified": False, "clean": True, "head_sha": head_short, "reason": "fast_only_eval"}

    return {
        "available": True,
        "verified": True,
        "clean": True,
        "head_sha": head_short,
        "sim_id": str(latest.get("id") or ""),
        "score": float(cand_score),
        "observed": observed,
        "reason": "head_matches_verified_sim",
    }


def check_head_verification(
    project_dir: str | Path = ".",
    *,
    ledger_name: str = LEDGER_FILENAME,
) -> dict[str, Any]:
    """Return conservative HEAD verification freshness status for a project root."""
    root = Path(project_dir).resolve()
    git_root = _find_git_root(root)
    return _head_verification_status(root, git_root, root / ledger_name)


def _read_environment_notes(home: Path, project_root: Path | None = None) -> dict[str, Any]:
    path = home / ENVIRONMENT_NOTES_REL
    restricted = False
    try:
        if path.exists():
            lines = path.read_text(encoding="utf-8").splitlines()
            return {
                "path": str(path),
                "source": "home",
                "available": True,
                "lines": lines[:MAX_NOTE_LINES],
                "truncated": len(lines) > MAX_NOTE_LINES,
            }
    except PermissionError:
        restricted = True

    if project_root is not None:
        local_path = project_root / LOCAL_ENVIRONMENT_NOTES_REL
        try:
            if local_path.exists():
                lines = local_path.read_text(encoding="utf-8").splitlines()
                return {
                    "path": str(local_path),
                    "source": "local",
                    "available": True,
                    "restricted_home": restricted,
                    "lines": lines[:MAX_NOTE_LINES],
                    "truncated": len(lines) > MAX_NOTE_LINES,
                }
        except OSError:
            pass

    result: dict[str, Any] = {"path": str(path), "source": "none", "available": False, "lines": []}
    if restricted:
        result["restricted"] = True
    return result


def _cloud_summary(root: Path, home: Path | None) -> dict[str, Any]:
    """Describe which cloud config would be used, without exposing IDs."""
    from crsi_kit.workspace_sync import describe_cloud_source

    try:
        source = describe_cloud_source(root, home_dir=home)
    except (OSError, ValueError) as exc:
        return {"source": "error", "detail": str(exc)}
    config = source.pop("config", {}) or {}
    source["configured_fields"] = sorted(
        key for key in ("drive_folder_id", "sim_master_ledger_id", "sim_playbook_id") if config.get(key)
    )
    return source


def _summarize_entry(entry: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": entry.get("id"),
        "problem_id": entry.get("problem_id"),
        "verdict": entry.get("verdict"),
        "baseline_score": entry.get("baseline_score"),
        "candidate_score": entry.get("candidate_score"),
        "model": entry.get("model"),
        "target": entry.get("target"),
        "rationale": entry.get("rationale"),
    }


def _ledger_summary(ledger_path: Path, recent: int) -> dict[str, Any]:
    if not ledger_path.exists():
        return {"path": str(ledger_path), "exists": False}
    try:
        data = json.loads(ledger_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {"path": str(ledger_path), "exists": True, "error": str(exc)}

    entries: list[dict[str, Any]] = data.get("entries") or []
    counts = {verdict: sum(1 for e in entries if e.get("verdict") == verdict) for verdict in ("Accepted", "Rejected", "Baseline")}

    rejected_by_problem: dict[str, dict[str, Any]] = {}
    for idx, entry in enumerate(entries):
        if entry.get("verdict") != "Rejected":
            continue
        pid = str(entry.get("problem_id", ""))
        later_accepted = is_rejection_resolved(entry, idx, entries)
        group = rejected_by_problem.setdefault(pid, {"resolved_later": True, "attempts": []})
        group["attempts"].append(
            {
                "id": entry.get("id"),
                "rationale": entry.get("rationale"),
                "observed": entry.get("observed_outcome"),
                "resolved": later_accepted,
            }
        )
        group["resolved_later"] = group["resolved_later"] and later_accepted

    return {
        "path": str(ledger_path),
        "exists": True,
        "project": data.get("project"),
        "stacks": data.get("stacks") or [],
        "updated_at": data.get("updated_at"),
        "total": len(entries),
        "counts": counts,
        "recent": [_summarize_entry(e) for e in entries[-recent:]] if recent > 0 else [],
        "rejected_by_problem": rejected_by_problem,
    }


# --------------------------------------------------------------------------- build


def _query_tokens(text: str) -> set[str]:
    return {tok for tok in re.findall(r"[a-z0-9_]{3,}", str(text or "").lower())}


def _format_rule_summary(rule: dict[str, Any], *, default_source: str = "project") -> dict[str, Any]:
    raw_src = str(rule.get("source") or default_source).strip().lower()
    src = "project" if raw_src in ("local", "project") else raw_src
    item: dict[str, Any] = {
        "source": src,
        "rule_id": str(rule.get("rule_id") or ""),
        "when": str(rule.get("when") or ""),
        "action_do": str(rule.get("action_do") or ""),
        "action_avoid": str(rule.get("action_avoid") or ""),
        "exceptions": list(rule.get("exceptions") or []),
        "matched_exceptions": list(rule.get("matched_exceptions") or []),
        "source_refs": list(rule.get("source_refs") or []),
        "scope": rule.get("scope") if isinstance(rule.get("scope"), dict) else {},
        "salience": rule.get("salience"),
    }
    if rule.get("origin_project"):
        item["origin_project"] = str(rule["origin_project"])
    if rule.get("relevance") is not None:
        item["relevance"] = rule["relevance"]
    return item


def _format_gist_summary(gist: dict[str, Any]) -> dict[str, Any]:
    return {
        "gist_id": gist.get("gist_id"),
        "kind": gist.get("kind"),
        "epistemic_status": gist.get("epistemic_status"),
        "summary": gist.get("summary"),
        "concept_tags": list(gist.get("concept_tags") or []),
        "open_question": gist.get("open_question"),
        "recurrence_count": int(gist.get("recurrence_count") or 1),
        "strength": gist.get("strength"),
        "relevance": gist.get("relevance"),
    }


def _collect_active_rules(
    root: Path,
    home: Path,
    stacks: list[str],
    query: str,
    include_global: bool,
    ledger_name: str,
    warnings: list[str],
    limit: int = 5,
) -> list[dict[str, Any]]:
    """Load compact active Conditional Rules (project + optional sanitized global) ranked by salience."""
    from crsi_kit.rule_store import (
        RuleJournalError,
        compute_rule_salience,
        global_rules_path,
        load_global_rules,
        load_rules,
        match_rule_exceptions,
        rules_path_for,
    )

    items: list[dict[str, Any]] = []
    local_ids: set[str] = set()
    seen_global_keys: set[str] = set()
    local_origin = _clean_origin_label(root.name)

    local_jpath = rules_path_for(root)
    if local_jpath.is_file():
        try:
            for r in load_rules(root, status="active", ledger_name=ledger_name):
                rid = str(r.get("rule_id") or "")
                local_ids.add(rid)
                sal = compute_rule_salience(r)
                mexc = match_rule_exceptions(r, query) if query else []
                items.append(
                    _format_rule_summary(
                        {**r, "source": "project", "salience": sal, "matched_exceptions": mexc},
                        default_source="project",
                    )
                )
        except (OSError, RuleJournalError) as exc:
            warnings.append(f"CORRUPT RULE JOURNAL in crsi_rules.jsonl: {exc}")

    if include_global:
        gpath = global_rules_path(home)
        if gpath.is_file():
            try:
                g_rules = load_global_rules(home_dir=home, stack_tags=stacks or None, limit=limit)
                if not g_rules and query:
                    g_rules = load_global_rules(home_dir=home, limit=limit)
                for r in g_rules:
                    if str(r.get("status") or "active").strip().lower() != "active":
                        continue
                    rid = str(r.get("rule_id") or "")
                    origin = str(r.get("origin_project") or "").strip()
                    gkey = str(r.get("global_key") or f"{origin}:{rid}")
                    if gkey in seen_global_keys:
                        continue
                    if rid in local_ids and gkey == f"{local_origin}:{rid}":
                        continue
                    seen_global_keys.add(gkey)
                    sal = compute_rule_salience(r)
                    mexc = match_rule_exceptions(r, query) if query else []
                    items.append(
                        _format_rule_summary(
                            {**r, "source": "global", "salience": sal, "matched_exceptions": mexc},
                            default_source="global",
                        )
                    )
            except (OSError, RuleJournalError) as exc:
                warnings.append(f"CORRUPT GLOBAL RULES in ~/.crsi/global_rules.jsonl: {exc}")

    if not items:
        return []

    q_toks = _query_tokens(query)
    if q_toks:
        def _rank_key(item: dict[str, Any]) -> tuple[int, float, int]:
            scope = item.get("scope") if isinstance(item.get("scope"), dict) else {}
            blob = " ".join(
                [
                    str(item.get("when", "")),
                    str(item.get("action_do", "")),
                    str(item.get("action_avoid", "")),
                    " ".join(scope.get("concept_tags") or []),
                    " ".join(scope.get("stack_tags") or []),
                ]
            )
            overlap = len(q_toks & _query_tokens(blob))
            return (overlap, float(item.get("salience") or 1.0), 1 if item.get("source") == "project" else 0)

        items.sort(key=_rank_key, reverse=True)
    else:
        items.sort(
            key=lambda item: (
                float(item.get("salience") or 1.0),
                1 if item.get("source") == "project" else 0,
            ),
            reverse=True,
        )

    return items[:limit]


def _collect_related_gists(
    home: Path,
    query: str,
    include_gists: bool | None,
    warnings: list[str],
    limit: int = 2,
) -> list[dict[str, Any]]:
    """Load top exploratory Generalized Gists (strictly separate from verified rules)."""
    if include_gists is False:
        return []
    if include_gists is None and not query:
        return []

    from crsi_kit.gist_store import (
        GistJournalError,
        compute_gist_strength,
        gists_path,
        load_gists,
        recall_gists,
    )

    gpath = gists_path(home)
    if not gpath.is_file():
        return []

    try:
        if query:
            found = recall_gists(query, limit=limit, home_dir=home)
        else:
            active = load_gists(status="active", home_dir=home)
            enriched = [{**g, "strength": compute_gist_strength(g)} for g in active]
            enriched.sort(
                key=lambda g: (
                    float(g.get("strength") or 0.0),
                    int(g.get("recurrence_count") or 1),
                    str(g.get("last_recalled_at") or ""),
                ),
                reverse=True,
            )
            found = enriched[:limit]
    except (OSError, GistJournalError) as exc:
        warnings.append(f"CORRUPT GIST JOURNAL in ~/.crsi/gists.jsonl: {exc}")
        return []

    return [_format_gist_summary(g) for g in found[:limit]]


def _load_global_lessons_checked(home: Path, warnings: list[str]) -> list[dict[str, Any]]:
    """Read `$CRSI_HOME/.crsi/lessons.jsonl` directly, surfacing corrupt lines without crashing."""
    lpath = global_lessons_path(home)
    if not lpath.is_file():
        return []
    records: list[dict[str, Any]] = []
    bad_count = 0
    first_bad_line = 0
    try:
        raw_lines = lpath.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as exc:
        warnings.append(f"UNREADABLE GLOBAL LESSONS in ~/.crsi/lessons.jsonl: {exc}")
        return []

    for lineno, raw in enumerate(raw_lines, start=1):
        stripped = raw.strip()
        if not stripped:
            continue
        try:
            item = json.loads(stripped)
        except json.JSONDecodeError:
            bad_count += 1
            if first_bad_line == 0:
                first_bad_line = lineno
            continue
        if not isinstance(item, dict):
            bad_count += 1
            if first_bad_line == 0:
                first_bad_line = lineno
            continue
        idx = len(records)
        records.append(
            {
                "source": "global",
                "id": f"GLOBAL-{idx + 1:04d}",
                "seq": idx,
                "timestamp": str(item.get("timestamp", "")),
                "problem_id": str(item.get("problem_id", "")).strip(),
                "verdict": str(item.get("verdict", "")).strip(),
                "unresolved": False,
                "stack_tags": _normalize_tags(item.get("stack_tags") or []),
                "target": sanitize_text(str(item.get("target_type", ""))),
                "rationale": sanitize_text(str(item.get("rationale", ""))),
                "observed_outcome": sanitize_text(str(item.get("observed_outcome", ""))),
                "failure_signatures": _normalize_str_list(item.get("failure_signatures")),
                "blocking_failures": [],
                "baseline_score": None,
                "candidate_score": None,
                "score_delta": item.get("score_delta"),
                "eval_duration_ms": None,
                "notes": "",
                "scope": "global_candidate",
                "verification_status": "unverified_candidate",
            }
        )

    if bad_count:
        warnings.append(
            f"CORRUPT GLOBAL LESSONS in ~/.crsi/lessons.jsonl: skipped {bad_count} malformed line(s) (first at line {first_bad_line})."
        )
    return records


def _build_global_status(
    *,
    home: Path,
    query: str | None = None,
    query_limit: int = 5,
    include_gists: bool | None = None,
    include_unverified_candidates: bool = True,
) -> dict[str, Any]:
    """Build a project-independent global memory briefing reading strictly `$CRSI_HOME/.crsi/`.

    Never reads, checks, or creates any file inside the current working directory.
    """
    from crsi_kit.gist_store import (
        GistJournalError,
        _score_gist_candidates,
        gists_path,
        load_gists,
    )
    from crsi_kit.rule_store import RuleJournalError, global_rules_path, load_global_rules

    limit = max(1, int(query_limit))
    clean_query = str(query or "").strip()
    warnings: list[str] = []
    crsi_dir = home / ".crsi"
    home_exists = crsi_dir.is_dir()

    # 1. Global active Conditional Rules (verified SIM provenance)
    total_global_rules = 0
    global_rules_out: list[dict[str, Any]] = []
    g_rules_path = global_rules_path(home)
    if g_rules_path.is_file():
        try:
            raw_global_rules = load_global_rules(home_dir=home)
            # Reverse back to chronological order before BM25 ranking
            rule_records = [
                _normalize_rule_record(item, source="global", seq=idx)
                for idx, item in enumerate(reversed(raw_global_rules))
            ]
            active_only = [r for r in rule_records if r["status"] == "active"]
            total_global_rules = len(active_only)
            ranked_rules = _python_bm25_search_rules(
                active_only,
                clean_query,
                allowed_statuses=("active",),
                limit=limit,
            )
            global_rules_out = [_format_rule_summary(r, default_source="global") for r in ranked_rules]
        except (OSError, RuleJournalError, ValueError) as exc:
            warnings.append(f"CORRUPT GLOBAL RULES in ~/.crsi/global_rules.jsonl: {exc}")

    # 2. Cross-project SIM lessons (episodic / global_candidate — unverified)
    lesson_records = _load_global_lessons_checked(home, warnings) if include_unverified_candidates else []
    total_lessons = len(lesson_records)
    ranked_lessons = _python_bm25_search(lesson_records, clean_query, limit=limit) if lesson_records else []

    # 3. Exploratory Generalized Gists (shown by default in --global unless --no-gists)
    total_gists = 0
    gists_out: list[dict[str, Any]] = []
    show_gists = include_gists is not False
    gp = gists_path(home)
    if gp.is_file():
        try:
            all_active_gists = load_gists(status="active", home_dir=home)
            total_gists = len(all_active_gists)
            if show_gists and all_active_gists:
                found_gists = _score_gist_candidates(all_active_gists, clean_query, limit=limit)
                gists_out = [_format_gist_summary(g) for g in found_gists[:limit]]
        except (OSError, GistJournalError, ValueError) as exc:
            warnings.append(f"CORRUPT GIST JOURNAL in ~/.crsi/gists.jsonl: {exc}")

    env_notes = _read_environment_notes(home, project_root=None)

    next_actions: list[str] = []
    if total_global_rules == 0 and total_lessons == 0 and total_gists == 0 and not warnings:
        next_actions.append(
            'Save a cross-chat takeaway anywhere: `crsi-sim gist add --kind mental_model --summary "..." --concepts tag_one tag_two`'
        )
        next_actions.append(
            "Promote a verified project rule globally: `crsi-sim rule approve <RULE-ID> --promote-global`"
        )
    elif clean_query and not global_rules_out and not ranked_lessons and not gists_out:
        next_actions.append(
            "No global memories matched this query — try broader keywords or run `crsi-status --global` without `--query`."
        )

    return {
        "mode": "global",
        "home_crsi_dir": str(crsi_dir),
        "query": clean_query or None,
        "global_summary": {
            "home_exists": home_exists,
            "global_rules_total": total_global_rules,
            "lessons_total": total_lessons,
            "gists_total": total_gists,
        },
        "active_rules": global_rules_out,
        "cross_project_lessons": ranked_lessons,
        "related_gists": gists_out,
        "environment_notes": env_notes,
        "warnings": warnings,
        "next_actions": next_actions,
    }


def build_status(
    project_dir: str | Path = ".",
    home_dir: str | Path | None = None,
    probe: bool = True,
    recent: int = 5,
    ledger_name: str = LEDGER_FILENAME,
    which_fn: Callable[[str], str | None] = shutil.which,
    version_runner: Callable[[str], str] = _default_version_runner,
    query: str | None = None,
    query_limit: int = 5,
    include_global: bool = True,
    include_gists: bool | None = None,
    global_mode: bool = False,
    include_unverified_candidates: bool | None = None,
) -> dict[str, Any]:
    """Collect a handoff briefing for project_dir (or user-wide `~/.crsi` when `global_mode=True`)."""
    home = resolve_home_dir(home_dir)
    if global_mode:
        return _build_global_status(
            home=home,
            query=query,
            query_limit=query_limit,
            include_gists=include_gists,
            include_unverified_candidates=(True if include_unverified_candidates is None else bool(include_unverified_candidates)),
        )

    root = Path(project_dir).resolve()

    warnings: list[str] = []
    next_actions: list[str] = []

    git_root = _find_git_root(root)
    git_info = {"root": str(git_root) if git_root else None, "is_project_root": git_root == root}
    if git_root is None:
        warnings.append("Project is not inside a Git repository (crsi-run backups are the only undo safety net).")
    elif git_root != root:
        if git_root == home:
            warnings.append("Git root is your HOME folder. Run `git init` inside this project to isolate it.")
        else:
            warnings.append(f"Project is nested inside a parent Git repo at {git_root}.")

    ledger = _ledger_summary(root / ledger_name, recent)
    if not ledger.get("exists"):
        next_actions.append("Run `crsi-init .` to create sim_ledger.json and starter eval.")
    for legacy in LEGACY_LEDGER_PATHS:
        if (root / legacy).exists():
            warnings.append(f"Legacy duplicate ledger found at {legacy.as_posix()}; canonical ledger is {ledger_name}.")

    snapshot = get_snapshot_status(root)
    if snapshot.get("corrupt"):
        warnings.append(f"CORRUPT SNAPSHOT STATE in .crsi_state.json: {snapshot.get('error', 'invalid JSON')}")
        if snapshot.get("interrupted_baseline"):
            next_actions.insert(
                0,
                "Interrupted baseline detected; inspect and recover with `crsi-run abort --from-controller`.",
            )
        else:
            next_actions.insert(0, "Inspect or replace corrupt snapshot with `crsi-run snapshot --replace ...`.")
    elif snapshot.get("interrupted_baseline"):
        init_targets = ", ".join(snapshot.get("interrupted_targets") or snapshot.get("targets") or [])
        warnings.append(
            f"INTERRUPTED BASELINE INITIALIZATION for [{init_targets}] — run `crsi-run abort --from-controller` to restore pre-eval target files."
        )
        next_actions.insert(
            0,
            "Recover interrupted baseline: run `crsi-run abort --from-controller` before starting new edits.",
        )
    elif snapshot.get("active"):
        warnings.append(
            "PENDING SNAPSHOT for [" + ", ".join(snapshot.get("targets") or []) + "] — do NOT start a new snapshot."
        )
        next_actions.insert(0, "Finish the pending cycle: `crsi-run evaluate ...` to keep/revert, or `crsi-run abort` to restore.")

    worktree = get_worktree_status(root)
    if worktree.get("corrupt"):
        warnings.append(f"CORRUPT WORKTREE STATE in .crsi_worktree_state.json: {worktree.get('error', 'invalid JSON')}")
        next_actions.insert(0, "Inspect or replace corrupt worktree state with `crsi-run worktree abort`.")
    elif worktree.get("active"):
        warnings.append(
            f"PENDING WORKTREE session `{worktree.get('session_id')}` at `{worktree.get('worktree_path')}` — resolve before starting new work."
        )
        next_actions.insert(
            0,
            "Finish the pending worktree: `crsi-run worktree evaluate ...` to promote/discard, or `crsi-run worktree abort`.",
        )

    stacks = detect_stacks(root)
    eval_cmd = recommend_eval_command(root, stacks)
    eval_file_missing = eval_cmd.startswith("python eval_suite/eval.py") and not (root / "eval_suite" / "eval.py").exists()
    if eval_file_missing:
        next_actions.append("Recommended eval script eval_suite/eval.py is missing; run `crsi-init .` or pass your own --eval-cmd.")

    if ledger.get("exists") and "error" not in ledger and int(ledger.get("total") or 0) == 0:
        next_actions.append(
            f'No baseline recorded yet — run `crsi-run baseline --target <file> --eval-cmd "{eval_cmd}" --model "<your-model>"`.'
        )

    clean_query = str(query or "").strip()
    if clean_query and isinstance(ledger.get("rejected_by_problem"), dict):
        ledger["rejected_by_problem"] = filter_rejected_by_problem(ledger["rejected_by_problem"], clean_query)
    open_rejections = filter_open_rejections(ledger.get("rejected_by_problem") or {}, clean_query or None)
    if open_rejections:
        next_actions.append("Unresolved Rejected problems (check before proposing): " + ", ".join(open_rejections))

    active_plan = load_active_plan(root)
    if active_plan and active_plan.get("corrupt"):
        warnings.append(
            f"CORRUPT ACTIVE PLAN POINTER in {active_plan.get('pointer_file')}: {active_plan.get('error', 'invalid JSON')}"
        )
    elif active_plan and active_plan.get("status") != "completed":
        plan_label = f"`{active_plan['plan_path']}` (Phase `{active_plan['current_phase']}`"
        if active_plan.get("phase_title"):
            plan_label += f" — {active_plan['phase_title']}"
        plan_label += ")"
        next_actions.insert(0 if not (snapshot.get("active") or worktree.get("active")) else len(next_actions), f"Active plan ready: open {plan_label}.")

    head_verification = _head_verification_status(root, git_root, root / ledger_name)

    if not next_actions:
        next_actions.append(
            'Clean state — plan first, run `crsi-sim advise --target <files> --rationale "<plan>"`, then `crsi-run snapshot` (1–2 files) or `crsi-run worktree start` (new/3+ files).'
        )

    allow_unverified = bool(include_global) if include_unverified_candidates is None else (bool(include_global) and bool(include_unverified_candidates))
    relevant_memories: list[dict[str, Any]] = []
    if clean_query:
        q_lim = max(1, int(query_limit))
        want_gists = include_gists is not False
        unified = search_unified_memories(
            root,
            query=clean_query,
            include_episodes=True,
            include_rules=True,
            include_gists=want_gists,
            include_global=include_global,
            limit=q_lim,
            ledger_name=ledger_name,
            home_dir=home,
            stacks_boost=stacks,
        )
        for uwarn in unified.get("warnings") or []:
            msg = f"CORRUPT MEMORY STORE ({uwarn})"
            if msg not in warnings:
                warnings.append(msg)
        relevant_memories = filter_episodes_sparse([ep for ep in (unified.get("episodes") or []) if allow_unverified or ep.get("source") != "global"], clean_query, max_items=q_lim)
        active_rules = [
            _format_rule_summary(r, default_source="project")
            for r in (unified.get("rules") or [])[:q_lim]
        ]
        gist_cap = q_lim if include_gists is True else min(q_lim, 3)
        related_gists = (
            [_format_gist_summary(g) for g in (unified.get("gists") or [])[:gist_cap]]
            if want_gists
            else []
        )
    else:
        active_rules = _collect_active_rules(
            root,
            home,
            stacks,
            clean_query,
            include_global=include_global,
            ledger_name=ledger_name,
            warnings=warnings,
        )
        related_gists = _collect_related_gists(
            home,
            clean_query,
            include_gists=include_gists,
            warnings=warnings,
        )

    return {
        "project_root": str(root),
        "git": git_info,
        "ledger": ledger,
        "active_plan": active_plan,
        "head_verification": head_verification,
        "snapshot": snapshot,
        "worktree": worktree,
        "stacks": stacks,
        "recommended_eval_cmd": eval_cmd,
        "eval_file_missing": eval_file_missing,
        "cloud": _cloud_summary(root, home),
        "environment_notes": _read_environment_notes(home, project_root=root),
        "cross_project_lessons": (
            [tag_unverified_candidate(item) for item in query_global_lessons(stacks=stacks, limit=5, home_dir=home)]
            if allow_unverified
            else []
        ),
        "active_rules": active_rules,
        "related_gists": related_gists,
        "query": clean_query or None,
        "relevant_memories": relevant_memories,
        "tools": probe_tools(which_fn=which_fn, version_runner=version_runner) if probe else {},
        "warnings": warnings,
        "next_actions": next_actions,
    }


# --------------------------------------------------------------------------- render


def estimate_tokens(text: str) -> int:
    """Estimate LLM token count deterministically using the standard ~4 chars/token heuristic."""
    if not text:
        return 0
    return math.ceil(len(text) / CHARS_PER_TOKEN)


def _fmt_score(base: Any, cand: Any) -> str:
    if isinstance(base, (int, float)) and isinstance(cand, (int, float)):
        return f"{base:.3f}->{cand:.3f}"
    return "-"


def _truncate(text: Any, limit: int = 90) -> str:
    value = " ".join(str(text or "").split())
    return value if len(value) <= limit else value[: limit - 1] + "…"


def _render_sections(
    status: dict[str, Any],
    *,
    compact_header: bool = False,
    max_relevant: int | None = None,
    include_resolved_rejected: bool = True,
    max_recent: int | None = None,
    include_active_rules: bool = True,
    include_gists: bool = True,
    include_cross_lessons: bool = True,
    include_notes: bool = True,
    include_tools: bool = True,
) -> str:
    lines = ["# CRSI Handoff Briefing", "", f"- **Project:** `{status['project_root']}`"]
    git = status["git"]
    if not compact_header or not git["is_project_root"]:
        lines.append(f"- **Git root:** `{git['root'] or 'none'}`" + (" (project root ✅)" if git["is_project_root"] else ""))
    lines.append(f"- **Stacks:** `{', '.join(status['stacks']) or 'general'}`")
    lines.append(f"- **Eval command:** `{status['recommended_eval_cmd']}`" + (" ⚠️ missing" if status["eval_file_missing"] else ""))

    ledger = status["ledger"]
    if ledger.get("exists") and "error" not in ledger:
        c = ledger["counts"]
        lines.append(
            f"- **Ledger:** `{Path(ledger['path']).name}` — {ledger['total']} entries "
            f"({c['Accepted']} Accepted, {c['Rejected']} Rejected, {c['Baseline']} Baseline)"
        )
    else:
        lines.append(f"- **Ledger:** {'invalid: ' + ledger['error'] if 'error' in ledger else 'not initialized'}")

    active_plan = status.get("active_plan")
    if isinstance(active_plan, dict):
        if active_plan.get("corrupt"):
            lines.append(f"- **Active plan:** ⚠️ CORRUPT (`{active_plan.get('pointer_file')}`)")
        else:
            title_part = f" — {_truncate(active_plan.get('phase_title'), 60)}" if active_plan.get("phase_title") else ""
            missing_part = " ⚠️ file missing" if not active_plan.get("plan_exists") else ""
            lines.append(
                f"- **Active plan:** `{active_plan['plan_path']}` · Phase `{active_plan['current_phase']}` "
                f"[{active_plan.get('status', 'pending')}]{title_part}{missing_part}"
            )

    head_ver = status.get("head_verification") or {}
    if head_ver.get("verified"):
        lines.append(
            f"- **HEAD status:** verified clean ✅ (`{head_ver.get('head_sha')}` via `{head_ver.get('sim_id')}` — skip redundant baseline eval)"
        )

    snap = status["snapshot"]
    if snap.get("corrupt"):
        lines.append(f"- **Snapshot:** ⚠️ CORRUPT ({_truncate(snap.get('error'), 80)})")
    elif snap.get("interrupted_baseline"):
        init_targets = ", ".join(snap.get("interrupted_targets") or snap.get("targets") or [])
        lines.append(
            f"- **Snapshot:** ⚠️ INTERRUPTED BASELINE on `{init_targets}` — recover via `crsi-run abort --from-controller`"
        )
    elif snap.get("active"):
        lines.append(
            f"- **Snapshot:** ⚠️ ACTIVE since `{snap.get('created_at')}` on `{', '.join(snap.get('targets') or [])}` "
            f"(baseline {snap.get('baseline_score')})"
        )
    elif not compact_header:
        lines.append("- **Snapshot:** none pending")

    wt = status.get("worktree") or {}
    if wt.get("corrupt"):
        lines.append(f"- **Worktree:** ⚠️ CORRUPT ({_truncate(wt.get('error'), 80)})")
    elif wt.get("active"):
        lines.append(
            f"- **Worktree:** ⚠️ ACTIVE `{wt.get('session_id')}` since `{wt.get('created_at')}` "
            f"(baseline {wt.get('baseline_score')})"
        )
    elif not compact_header:
        lines.append("- **Worktree:** none pending")

    if not compact_header:
        cloud = status["cloud"]
        cloud_label = cloud.get("source", "none")
        if cloud.get("profile"):
            cloud_label += f" (profile `{cloud['profile']}`)"
        if cloud.get("restricted"):
            cloud_label += " — ~/.crsi not readable here"
        fields = cloud.get("configured_fields") or []
        lines.append(f"- **Cloud config:** {cloud_label}" + (f"; set: {', '.join(fields)}" if fields else ""))

    if status["warnings"]:
        lines.extend(["", "## ⚠️ Warnings", ""])
        lines.extend(f"- {w}" for w in status["warnings"])

    lines.extend(["", "## Next Actions", ""])
    lines.extend(f"{i}. {a}" for i, a in enumerate(status["next_actions"], start=1))

    query_text = status.get("query")
    relevant = status.get("relevant_memories") or []
    if query_text:
        shown_rel = relevant if max_relevant is None else relevant[:max_relevant]
        lines.extend(["", f'## Relevant Memories (query: "{_truncate(query_text, 60)}")', ""])
        if shown_rel:
            for item in shown_rel:
                src = "global" if item.get("source") == "global" else item.get("id")
                tag = " OPEN" if item.get("unresolved") else ""
                sigs = item.get("failure_signatures") or []
                sig_part = f" [sigs: {', '.join(sigs[:2])}]" if sigs else ""
                lines.append(
                    f"- **{item.get('verdict')}{tag}** `{item.get('problem_id')}` ({src}){sig_part}: "
                    f"{_truncate(item.get('rationale'), 80)} → {_truncate(item.get('observed_outcome'), 55)}"
                )
        else:
            lines.append("_No matching memories found for this query._")

    recent = ledger.get("recent") or []
    if recent and (max_recent is None or max_recent > 0):
        shown_recent = recent if max_recent is None else recent[-max_recent:]
        lines.extend(["", "## Recent Ledger Entries", "", "| ID | Problem | Verdict | Score | Rationale |", "| :--- | :--- | :--- | :--- | :--- |"])
        for e in shown_recent:
            lines.append(
                f"| {e['id']} | `{e['problem_id']}` | {e['verdict']} | {_fmt_score(e['baseline_score'], e['candidate_score'])} | "
                f"{_truncate(e['rationale']).replace('|', '/')} |"
            )

    rejected = filter_rejected_by_problem(ledger.get("rejected_by_problem") or {}, query_text, include_resolved=include_resolved_rejected)
    if rejected:
        rej_lines: list[str] = []
        # Always list unresolved OPEN rejections ahead of resolved ones
        ordered_rejected = sorted(rejected.items(), key=lambda pair: (bool(pair[1]["resolved_later"]), pair[0]))
        for pid, group in ordered_rejected:
            if group["resolved_later"] and not include_resolved_rejected:
                continue
            tag = "resolved later" if group["resolved_later"] else "OPEN"
            for attempt in group["attempts"]:
                rej_lines.append(f"- `{pid}` [{tag}] {attempt['id']}: {_truncate(attempt['rationale'])} → {_truncate(attempt['observed'], 60)}")
        if rej_lines:
            lines.extend(["", "## Rejected Approaches (do not repeat blindly)", ""])
            lines.extend(rej_lines)

    active_rules = status.get("active_rules") or []
    if active_rules and include_active_rules:
        lines.extend(["", "## Active Conditional Rules (Verified SIM Provenance)", ""])
        for rule in active_rules:
            src_tag = str(rule.get("source") or "project")
            refs_n = len(rule.get("source_refs") or [])
            sal_val = rule.get("salience")
            meta_str = f"refs={refs_n}" + (f" · salience={float(sal_val):.2f}" if isinstance(sal_val, (int, float)) else "")
            act_parts: list[str] = []
            if rule.get("action_do"):
                act_parts.append(f"Do: {_truncate(rule['action_do'], 70)}")
            if rule.get("action_avoid"):
                act_parts.append(f"Avoid: {_truncate(rule['action_avoid'], 70)}")
            act_str = " | ".join(act_parts)
            lines.append(
                f"- **[{src_tag}]** `{rule.get('rule_id')}` ({meta_str}): "
                f"when {_truncate(rule.get('when'), 65)} → {act_str}"
            )
            matched_excs = rule.get("matched_exceptions") or []
            for exc in matched_excs:
                lines.append(f"  - ⚠️ **Exception applies:** {_truncate(exc, 110)}")
            if not matched_excs and rule.get("exceptions"):
                n_exc = len(rule["exceptions"])
                rid = rule.get("rule_id")
                lines.append(
                    f"  - _Has {n_exc} exception{'s' if n_exc != 1 else ''} — inspect via `crsi-sim rule show {rid}`_"
                )

    related_gists = status.get("related_gists") or []
    if related_gists and include_gists:
        lines.extend(["", "## Related Generalized Gists (Exploratory — Unverified)", ""])
        for g in related_gists:
            rec_n = int(g.get("recurrence_count") or 1)
            rec_badge = f" · ×{rec_n}" if rec_n > 1 else ""
            lines.append(
                f"- **[Exploratory · {g.get('kind')} · {g.get('epistemic_status')}{rec_badge}]** `{g.get('gist_id')}`: "
                f"{_truncate(g.get('summary'), 110)}"
            )
            if g.get("open_question"):
                lines.append(f"  - _Open question:_ {_truncate(g['open_question'], 100)}")

    cross_lessons = status.get("cross_project_lessons") or []
    if cross_lessons and include_cross_lessons:
        lines.extend(["", f"## Cross-Project Lessons {UNVERIFIED_CANDIDATE_TAG} (matching stacks)", ""])
        for item in cross_lessons:
            tags = f" [{', '.join(item.get('stack_tags') or [])}]" if item.get("stack_tags") else ""
            lines.append(
                f"- **{UNVERIFIED_CANDIDATE_TAG} {item.get('verdict')}** `{item.get('problem_id')}`{tags}: "
                f"{_truncate(item.get('rationale'))} → {_truncate(item.get('observed_outcome'), 60)}"
            )

    tools = status["tools"]
    if tools and include_tools:
        lines.extend(["", "## Local CLI Probe (offline)", ""])
        for name, info in tools.items():
            if not info["installed"]:
                lines.append(f"- `{name}`: not found")
            elif info["version"]:
                lines.append(f"- `{name}`: ✅ {_truncate(info['version'], 60)}")
            elif info["probed"]:
                lines.append(f"- `{name}`: ✅ found (version unavailable)")
            else:
                lines.append(f"- `{name}`: ✅ found (not executed; auth/network untested)")

    if include_notes:
        notes = status["environment_notes"]
        notes_label = (
            ".crsi_local/environment.md"
            if notes.get("source") == "local"
            else "~/.crsi/environment.md"
        )
        lines.extend(["", f"## Machine Notes ({notes_label})", ""])
        if notes.get("available"):
            lines.extend(notes["lines"])
            if notes.get("truncated"):
                lines.append("…(truncated)")
        elif notes.get("restricted"):
            lines.append("_~/.crsi/environment.md is permission-restricted here; add workspace-local `.crsi_local/environment.md` for sandboxed sessions._")
        else:
            lines.append("_None yet. Record machine quirks (e.g. CLIs that fail auth/SSL) in ~/.crsi/environment.md or .crsi_local/environment.md._")

    lines.append("")
    return "\n".join(lines)


def _resolve_char_budget(context_budget: int | None, max_chars: int | None) -> tuple[int | None, str]:
    limits: list[int] = []
    labels: list[str] = []
    if context_budget is not None:
        if int(context_budget) <= 0:
            raise ValueError("--context-budget must be a positive integer (estimated tokens).")
        limits.append(int(context_budget) * CHARS_PER_TOKEN)
        labels.append(f"~{int(context_budget)} tokens")
    if max_chars is not None:
        if int(max_chars) <= 0:
            raise ValueError("--max-chars must be a positive integer.")
        limits.append(int(max_chars))
        labels.append(f"{int(max_chars)} chars")
    if not limits:
        return None, ""
    return min(limits), " / ".join(labels)


def _render_global_sections(
    status: dict[str, Any],
    *,
    compact_header: bool = False,
    compact_items: bool = False,
    ultra_compact: bool = False,
    max_rules: int | None = None,
    max_lessons: int | None = None,
    max_gists: int | None = None,
    include_open_questions: bool = True,
    include_notes: bool = True,
) -> str:
    """Render a calm, scannable Markdown briefing for `crsi-status --global` with strict epistemic buckets."""
    summary = status.get("global_summary") or {}
    r_tot = int(summary.get("global_rules_total") or 0)
    l_tot = int(summary.get("lessons_total") or 0)
    g_tot = int(summary.get("gists_total") or 0)

    lines = ["# CRSI Global Memory Briefing", ""]
    if compact_header:
        lines.append(f"- **Scope:** `~/.crsi` ({r_tot} rules · {l_tot} lessons · {g_tot} gists)")
    else:
        lines.append("- **Scope:** User-wide (`~/.crsi`) · project-independent")
        lines.append(f"- **Stores:** {r_tot} global rules · {l_tot} cross-project lessons · {g_tot} active gists")
    if status.get("query") and not ultra_compact:
        lines.append(f'- **Query:** "{_truncate(status["query"], 50 if compact_header else 60)}"')

    if status.get("warnings"):
        lines.extend(["", "## ⚠️ Warnings", ""])
        lines.extend(f"- {w}" for w in status["warnings"])

    active_rules = status.get("active_rules") or []
    cross_lessons = status.get("cross_project_lessons") or []
    related_gists = status.get("related_gists") or []

    shown_rules = active_rules if max_rules is None else active_rules[:max_rules]
    if shown_rules:
        lines.extend(["", "## Global Active Conditional Rules (Verified SIM Provenance)", ""])
        when_cap = 32 if ultra_compact else (45 if compact_items else 65)
        act_cap = 36 if ultra_compact else (50 if compact_items else 70)
        for rule in shown_rules:
            origin = str(rule.get("origin_project") or "global")
            refs_n = len(rule.get("source_refs") or [])
            sal_val = rule.get("salience")
            if ultra_compact:
                meta_str = f"s={float(sal_val):.2f}" if isinstance(sal_val, (int, float)) else f"r={refs_n}"
            else:
                meta_str = f"refs={refs_n}" + (f" · salience={float(sal_val):.2f}" if isinstance(sal_val, (int, float)) else "")
            act_parts: list[str] = []
            if rule.get("action_do"):
                act_parts.append(f"Do: {_truncate(rule['action_do'], act_cap)}")
            if rule.get("action_avoid") and not ultra_compact:
                act_parts.append(f"Avoid: {_truncate(rule['action_avoid'], act_cap)}")
            act_str = " | ".join(act_parts)
            lines.append(
                f"- **[{origin}]** `{rule.get('rule_id')}` ({meta_str}): "
                f"when {_truncate(rule.get('when'), when_cap)} → {act_str}"
            )
            # Always preserve triggered exception carve-out warnings even under ultra-compact budgets
            matched_excs = rule.get("matched_exceptions") or []
            for exc in matched_excs:
                lines.append(f"  - ⚠️ **Exception applies:** {_truncate(exc, 75 if ultra_compact else (90 if compact_items else 110))}")
            if not matched_excs and not ultra_compact and not compact_items and rule.get("exceptions"):
                n_exc = len(rule["exceptions"])
                lines.append(f"  - _Has {n_exc} exception{'s' if n_exc != 1 else ''} — check before applying_")

    shown_lessons = cross_lessons if max_lessons is None else cross_lessons[:max_lessons]
    if shown_lessons:
        lines.extend(["", f"## Cross-Project SIM Lessons {UNVERIFIED_CANDIDATE_TAG}", ""])
        rat_cap = 55 if compact_items else 85
        obs_cap = 40 if compact_items else 55
        for item in shown_lessons:
            tags = f" [{', '.join(item.get('stack_tags') or [])}]" if item.get("stack_tags") else ""
            lines.append(
                f"- **{UNVERIFIED_CANDIDATE_TAG} {item.get('verdict')}** `{item.get('problem_id')}`{tags}: "
                f"{_truncate(item.get('rationale'), rat_cap)} → {_truncate(item.get('observed_outcome'), obs_cap)}"
            )

    shown_gists = related_gists if max_gists is None else related_gists[:max_gists]
    if shown_gists:
        lines.extend(["", "## Generalized Gists (Exploratory — Unverified)", ""])
        sum_cap = 80 if compact_items else 120
        for g in shown_gists:
            rec_n = int(g.get("recurrence_count") or 1)
            rec_badge = f" · ×{rec_n}" if rec_n > 1 else ""
            lines.append(
                f"- **[Exploratory · {g.get('kind')} · {g.get('epistemic_status')}{rec_badge}]** `{g.get('gist_id')}`: "
                f"{_truncate(g.get('summary'), sum_cap)}"
            )
            if include_open_questions and g.get("open_question"):
                lines.append(f"  - _Open question:_ {_truncate(g['open_question'], 85 if compact_items else 110)}")

    if status.get("next_actions"):
        heading = "## Getting Started" if (r_tot == 0 and l_tot == 0 and g_tot == 0) else "## Next Actions"
        lines.extend(["", heading, ""])
        lines.extend(f"{i}. {a}" for i, a in enumerate(status["next_actions"], start=1))

    if include_notes:
        notes = status.get("environment_notes") or {}
        if notes.get("available"):
            lines.extend(["", "## Machine Notes (~/.crsi/environment.md)", ""])
            lines.extend(notes["lines"])
            if notes.get("truncated"):
                lines.append("…(truncated)")

    lines.append("")
    return "\n".join(lines)


def _trim_lines_cleanly(text: str, allowance: int) -> str:
    """Line-aware hard cap that never leaves dangling `## Heading` lines or breaks UTF-8."""
    kept_lines: list[str] = []
    used = 0
    for line in text.splitlines():
        add_len = len(line) + (1 if kept_lines else 0)
        if used + add_len > allowance:
            break
        kept_lines.append(line)
        used += add_len
    while kept_lines and (not kept_lines[-1].strip() or kept_lines[-1].lstrip().startswith("## ")):
        kept_lines.pop()
    return "\n".join(kept_lines) if kept_lines else text[:allowance]


def render_markdown(
    status: dict[str, Any],
    context_budget: int | None = None,
    max_chars: int | None = None,
) -> str:
    """Render a compact Markdown handoff briefing, optionally trimmed to a token/char budget."""
    is_global = status.get("mode") == "global"
    renderer = _render_global_sections if is_global else _render_sections
    full_text = renderer(status)
    char_limit, budget_label = _resolve_char_budget(context_budget, max_chars)
    if char_limit is None or len(full_text) <= char_limit:
        return full_text

    footer_template = f"\n_(trimmed to fit {budget_label} budget)_\n"
    if is_global:
        stages: list[dict[str, Any]] = [
            {"include_notes": False},
            {"include_notes": False, "compact_header": True, "max_rules": 3, "max_lessons": 3, "max_gists": 3},
            {"include_notes": False, "compact_header": True, "max_rules": 2, "max_lessons": 2, "max_gists": 2, "include_open_questions": False},
            {"include_notes": False, "compact_header": True, "compact_items": True, "max_rules": 2, "max_lessons": 1, "max_gists": 2, "include_open_questions": False},
            {"include_notes": False, "compact_header": True, "compact_items": True, "max_rules": 1, "max_lessons": 1, "max_gists": 1, "include_open_questions": False},
            {"include_notes": False, "compact_header": True, "compact_items": True, "max_rules": 1, "max_lessons": 0, "max_gists": 1, "include_open_questions": False},
            {"include_notes": False, "compact_header": True, "compact_items": True, "ultra_compact": True, "max_rules": 1, "max_lessons": 0, "max_gists": 1, "include_open_questions": False},
            {"include_notes": False, "compact_header": True, "compact_items": True, "ultra_compact": True, "max_rules": 1, "max_lessons": 0, "max_gists": 0, "include_open_questions": False},
        ]
    else:
        # Progressively drop lowest-priority sections while preserving warnings, snapshot alerts, and top query hits
        stages = [
            {"include_tools": False},
            {"include_tools": False, "include_notes": False},
            {"include_tools": False, "include_notes": False, "include_gists": False, "include_cross_lessons": False},
            {"include_tools": False, "include_notes": False, "include_gists": False, "include_cross_lessons": False, "max_recent": 3},
            {"include_tools": False, "include_notes": False, "include_gists": False, "include_cross_lessons": False, "max_recent": 0},
            {"include_tools": False, "include_notes": False, "include_gists": False, "include_cross_lessons": False, "max_recent": 0, "include_resolved_rejected": False},
            {"include_tools": False, "include_notes": False, "include_gists": False, "include_cross_lessons": False, "max_recent": 0, "include_resolved_rejected": False, "include_active_rules": False},
            {"include_tools": False, "include_notes": False, "include_gists": False, "include_cross_lessons": False, "max_recent": 0, "include_resolved_rejected": False, "include_active_rules": False, "max_relevant": 3},
            {"include_tools": False, "include_notes": False, "include_gists": False, "include_cross_lessons": False, "max_recent": 0, "include_resolved_rejected": False, "include_active_rules": False, "max_relevant": 2, "compact_header": True},
            {"include_tools": False, "include_notes": False, "include_gists": False, "include_cross_lessons": False, "max_recent": 0, "include_resolved_rejected": False, "include_active_rules": False, "max_relevant": 1, "compact_header": True},
        ]

    chosen = full_text
    for opts in stages:
        candidate = renderer(status, **opts)
        if len(candidate) + len(footer_template) <= char_limit:
            return candidate.rstrip("\n") + "\n" + footer_template.lstrip("\n")
        chosen = candidate

    # Final hard line-aware ceiling so output NEVER exceeds char_limit
    if char_limit <= len(footer_template) + 16:
        return chosen[:char_limit]
    allowance = char_limit - len(footer_template) - 1
    body = _trim_lines_cleanly(chosen, allowance)
    return body.rstrip("\n") + "\n" + footer_template.lstrip("\n")


# --------------------------------------------------------------------------- cli


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Print a CRSI handoff briefing for new chats, models, or PCs.")
    parser.add_argument("--project-dir", default=".", help="Project root (default: current directory)")
    parser.add_argument("-g", "--global", dest="global_mode", action="store_true", help="Read user-wide memory from $CRSI_HOME/.crsi/ without requiring a Git repo or sim_ledger.json (0 files written to CWD)")
    parser.add_argument("--json", action="store_true", help="Emit JSON instead of Markdown")
    parser.add_argument("--no-probe", action="store_true", help="Skip the local CLI probe")
    parser.add_argument("--recent", type=int, default=5, help="Number of recent ledger entries to show")
    parser.add_argument("-q", "--query", default=None, help="Rank relevant local + cross-project memories for a task or error")
    parser.add_argument("--limit", type=int, default=5, help="Max relevant memories to include with --query (default: 5)")
    parser.add_argument("--local-only", action="store_true", help="With --query, search only this project's sim_ledger.json")
    parser.add_argument("--include-gists", action="store_true", help="Include top exploratory Generalized Gists from $CRSI_HOME/.crsi/gists.jsonl even without --query")
    parser.add_argument("--no-gists", action="store_true", help="Suppress exploratory Generalized Gists even when --query or --global is set")
    parser.add_argument("--include-unverified-candidates", action="store_true", help="Opt in to surfacing unverified global_candidate lessons from ~/.crsi/lessons.jsonl")
    parser.add_argument("--context-budget", type=int, default=None, help="Max estimated token budget for Markdown output (~4 chars/token, e.g. 500)")
    parser.add_argument("--max-chars", type=int, default=None, help="Optional exact character ceiling for Markdown output")
    from crsi_kit.how_map import dispatch_how_args, register_how_args
    register_how_args(parser)
    args = parser.parse_args(argv)

    # Windows consoles/pipes may default to cp1252; never crash on emoji or arrows.
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if callable(reconfigure):
        reconfigure(encoding="utf-8", errors="replace")

    if args.how:
        return dispatch_how_args(args)

    gists_opt: bool | None = False if args.no_gists else (True if args.include_gists else None)
    status = build_status(
        args.project_dir,
        probe=(not args.no_probe) and (not args.global_mode),
        recent=args.recent,
        query=args.query,
        query_limit=args.limit,
        include_global=True if args.global_mode else (not args.local_only),
        include_gists=gists_opt,
        global_mode=bool(args.global_mode),
        include_unverified_candidates=bool(args.include_unverified_candidates),
    )
    if not args.global_mode:
        ledger = status.get("ledger") or {}
        emit_event(
            args.project_dir,
            "read_diary",
            "status_checked",
            f"Checked handoff briefing ({ledger.get('total', 0)} ledger entries)",
            status="warn" if (status.get("snapshot") or {}).get("active") else "ok",
            data={
                "stacks": status.get("stacks") or [],
                "eval_cmd": status.get("recommended_eval_cmd"),
                "snapshot_active": bool((status.get("snapshot") or {}).get("active")),
                "query": status.get("query"),
                "relevant_count": len(status.get("relevant_memories") or []),
            },
        )
    if args.json:
        print(json.dumps(status, indent=2, ensure_ascii=False))
    else:
        print(
            render_markdown(
                status,
                context_budget=args.context_budget,
                max_chars=args.max_chars,
            )
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
