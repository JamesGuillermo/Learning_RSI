"""Strict query-scoped sparse filtering for CRSI rejections and episodic memories.

When `--query` is supplied to `crsi-status` (or MCP retrieval tools), this module
enforces strict top-k filtering so zero unrelated open rejections or noisy episodes
are dumped into agent context. When `query` is empty/None, full unfiltered sets are
preserved for backward compatibility.
"""

from __future__ import annotations

import re
from typing import Any

DEFAULT_MAX_QUERY_REJECTIONS = 3
DEFAULT_MAX_ATTEMPTS_PER_PROBLEM = 2
DEFAULT_MAX_EPISODES = 5

_STOP_WORDS = frozenset(
    "the and for with from that this into onto not are was were has have had "
    "can all any via use using run add fix new old set get out off per non pre sub".split()
)

_TOKEN_RE = re.compile(r"[a-z0-9_]+")


def tokenize_query(text: str | None) -> set[str]:
    """Extract normalized lowercase search tokens, expanding snake_case parts."""
    raw = str(text or "").lower()
    tokens: set[str] = set()
    for chunk in _TOKEN_RE.findall(raw):
        if len(chunk) >= 3 and chunk not in _STOP_WORDS:
            tokens.add(chunk)
        if "_" in chunk:
            for part in chunk.split("_"):
                if len(part) >= 3 and part not in _STOP_WORDS:
                    tokens.add(part)
    return tokens


def _attempt_text(attempt: dict[str, Any]) -> str:
    parts = [
        str(attempt.get("id") or ""),
        str(attempt.get("rationale") or ""),
        str(attempt.get("observed") or attempt.get("observed_outcome") or ""),
        str(attempt.get("target") or ""),
    ]
    sigs = attempt.get("failure_signatures")
    if isinstance(sigs, list):
        parts.extend(str(s) for s in sigs)
    return " ".join(parts)


def score_rejection_group(
    problem_id: str,
    group: dict[str, Any],
    query_tokens: set[str],
) -> float:
    """Return positive match score if a rejection group overlaps query_tokens, else 0.0."""
    if not query_tokens:
        return 0.0

    pid_tokens = tokenize_query(problem_id)
    pid_overlap = len(query_tokens & pid_tokens)

    attempt_tokens: set[str] = set()
    attempts = group.get("attempts")
    if isinstance(attempts, list):
        for att in attempts:
            if isinstance(att, dict):
                attempt_tokens.update(tokenize_query(_attempt_text(att)))
    att_overlap = len(query_tokens & attempt_tokens)

    score = (2.0 * pid_overlap) + (1.0 * att_overlap)
    return float(score)


def _select_matched_attempts(
    attempts: list[dict[str, Any]],
    query_tokens: set[str],
    max_attempts: int,
) -> list[dict[str, Any]]:
    """Keep up to `max_attempts` attempts prioritized by query match and unresolved state."""
    if max_attempts <= 0 or not attempts:
        return []

    scored: list[tuple[int, int, int, dict[str, Any]]] = []
    for idx, att in enumerate(attempts):
        if not isinstance(att, dict):
            continue
        overlap = len(query_tokens & tokenize_query(_attempt_text(att)))
        unresolved = 0 if att.get("resolved") else 1
        scored.append((unresolved, overlap, idx, att))

    scored.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
    return [item[3] for item in scored[:max_attempts]]


def filter_rejected_by_problem(
    rejected_by_problem: dict[str, dict[str, Any]] | None,
    query: str | None,
    *,
    max_items: int = DEFAULT_MAX_QUERY_REJECTIONS,
    max_attempts_per_problem: int = DEFAULT_MAX_ATTEMPTS_PER_PROBLEM,
    include_resolved: bool = True,
) -> dict[str, dict[str, Any]]:
    """Filter `rejected_by_problem` strictly to query-matched items (max `max_items`).

    When `query` is empty or None, returns the full mapping (optionally excluding
    resolved groups if `include_resolved=False`). When `query` is provided, every
    returned group MUST have a positive token overlap with `query` (zero unrelated dumps).
    """
    source = rejected_by_problem or {}
    clean_query = str(query or "").strip()
    if not clean_query:
        if include_resolved:
            return dict(source)
        return {
            pid: grp
            for pid, grp in source.items()
            if isinstance(grp, dict) and not grp.get("resolved_later")
        }

    q_tokens = tokenize_query(clean_query)
    cap = max(0, int(max_items))
    if not q_tokens or cap == 0:
        return {}

    ranked: list[tuple[int, float, str, dict[str, Any]]] = []
    for pid, group in source.items():
        if not isinstance(group, dict):
            continue
        is_resolved = bool(group.get("resolved_later"))
        if is_resolved and not include_resolved:
            continue
        score = score_rejection_group(pid, group, q_tokens)
        if score <= 0.0:
            continue
        unresolved_priority = 0 if is_resolved else 1
        ranked.append((unresolved_priority, score, str(pid), group))

    ranked.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)

    filtered: dict[str, dict[str, Any]] = {}
    for _, _, pid, group in ranked[:cap]:
        attempts = group.get("attempts")
        kept_attempts = (
            _select_matched_attempts(attempts, q_tokens, max_attempts_per_problem)
            if isinstance(attempts, list)
            else []
        )
        filtered[pid] = {
            **group,
            "attempts": kept_attempts,
        }
    return filtered


def filter_open_rejections(
    rejected_by_problem: dict[str, dict[str, Any]] | None,
    query: str | None,
    *,
    max_items: int = DEFAULT_MAX_QUERY_REJECTIONS,
) -> list[str]:
    """Return open rejection problem_ids; strictly query-matched (max 3) when `query` is set."""
    source = rejected_by_problem or {}
    clean_query = str(query or "").strip()
    if not clean_query:
        return [
            pid
            for pid, group in source.items()
            if isinstance(group, dict) and not group.get("resolved_later")
        ]
    matched = filter_rejected_by_problem(
        source,
        clean_query,
        max_items=max_items,
        include_resolved=False,
    )
    return list(matched.keys())


def _episode_blob(episode: dict[str, Any]) -> str:
    parts = [
        str(episode.get("problem_id") or ""),
        str(episode.get("target") or ""),
        str(episode.get("rationale") or ""),
        str(episode.get("observed_outcome") or ""),
        str(episode.get("notes") or ""),
    ]
    for field in ("failure_signatures", "blocking_failures", "stack_tags"):
        vals = episode.get(field)
        if isinstance(vals, list):
            parts.extend(str(v) for v in vals)
    return " ".join(parts)


def filter_episodes_sparse(
    episodes: list[dict[str, Any]] | None,
    query: str | None,
    *,
    max_items: int = DEFAULT_MAX_EPISODES,
) -> list[dict[str, Any]]:
    """Enforce strict top-k episode filtering with positive query relevance."""
    items = [ep for ep in (episodes or []) if isinstance(ep, dict)]
    cap = max(0, int(max_items))
    if cap == 0 or not items:
        return []

    clean_query = str(query or "").strip()
    if not clean_query:
        return items[:cap]

    q_tokens = tokenize_query(clean_query)
    if not q_tokens:
        return []

    kept: list[dict[str, Any]] = []
    for ep in items:
        rel = ep.get("relevance")
        if rel is None:
            rel = ep.get("score")
        has_positive_score = isinstance(rel, (int, float)) and float(rel) > 0.0
        has_token_overlap = bool(q_tokens & tokenize_query(_episode_blob(ep)))
        if has_positive_score or has_token_overlap:
            kept.append(ep)
        if len(kept) >= cap:
            break
    return kept
