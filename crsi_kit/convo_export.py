"""Markdown/CSV exporters and `crsi-init` scaffolding for the Layer C Conversation Journal."""

from __future__ import annotations

import csv
import io
from pathlib import Path
import re
import sys
from typing import Any

from crsi_kit.sim_store import REDACTION_LIMIT_NOTICE, atomic_write_text

CONVO_MD_FILENAME = "CONVERSATION_LOG.md"

_WIN_SPACED_HOME_RE = re.compile(
    r"[A-Za-z]:(?P<sep>[\\/])Users(?P=sep)[^\\/\s:\"*?<>|,;()\[\]'`]+"
    r"(?:[ ][^\\/\s:\"*?<>|,;()\[\]'`]+){0,2}(?=(?P=sep))"
    r"|[A-Za-z]:[\\/]Users[\\/][^\\/\s\"'`<>|]+",
    re.IGNORECASE,
)
_UNIX_SPACED_HOME_RE = re.compile(
    r"(?:/Users/|/home/)[A-Za-z0-9._-]+(?:[ ][A-Za-z0-9._-]+){0,2}(?=/)"
    r"|(?:/Users/|/home/)[A-Za-z0-9._-]+"
)


def _sanitize_export_text(value: Any, *, redact_terms: list[str] | None = None) -> str:
    """Re-sanitize exported conversation text, including spaced home paths and custom terms."""
    if value is None:
        return ""
    from crsi_kit.convo_store import sanitize_convo_text

    cleaned = str(value)
    cleaned = _WIN_SPACED_HOME_RE.sub("<USER_HOME>", cleaned)
    cleaned = _UNIX_SPACED_HOME_RE.sub("<HOME>", cleaned)
    cleaned = sanitize_convo_text(cleaned)
    if redact_terms:
        for term in redact_terms:
            t = str(term).strip()
            if t:
                cleaned = re.sub(re.escape(t), "[REDACTED_CUSTOM]", cleaned, flags=re.IGNORECASE)
    return cleaned


def _sanitize_export_list(items: Any, *, redact_terms: list[str] | None = None) -> list[str]:
    if not items:
        return []
    raw = [items] if isinstance(items, str) else list(items)
    return [c for item in raw if (c := _sanitize_export_text(item, redact_terms=redact_terms))]


def export_conversations_markdown(
    entries: list[dict[str, Any]],
    *,
    project: str | None = None,
    redact_terms: list[str] | None = None,
) -> str:
    """Render structured conversation turns into human-readable `CONVERSATION_LOG.md`."""
    safe_project = _sanitize_export_text(project, redact_terms=redact_terms) if project else None
    title = f"# Conversation Log — {safe_project}" if safe_project else "# Conversation Log — Global"
    lines = [
        title,
        "",
        "> Human backtracking & learning record (sanitized; never auto-dumped into AI `crsi-status` context).",
        f"> **Redaction notice:** {REDACTION_LIMIT_NOTICE}",
        "",
    ]
    if not entries:
        lines.append("_No conversation turns recorded yet. New turns will appear here going forward._")
        return "\n".join(lines) + "\n"

    w_labels = (
        ("why", "Why"),
        ("how", "How"),
        ("why_this", "Why this"),
        ("why_now", "Why now"),
        ("where", "Where"),
        ("who", "Who"),
    )

    for idx, item in enumerate(entries, start=1):
        turn_id = _sanitize_export_text(item.get("turn_id", f"CONV-{idx:04d}"), redact_terms=redact_terms)
        proj = _sanitize_export_text(item.get("project", "global"), redact_terms=redact_terms) or "global"
        effort = _sanitize_export_text(item.get("thinking_effort", "unknown"), redact_terms=redact_terms) or "unknown"
        model = _sanitize_export_text(item.get("model", "unknown"), redact_terms=redact_terms) or "unknown"
        ts = str(item.get("timestamp") or "")[:19].replace("T", " ")
        prompt_text = _sanitize_export_text(item.get("prompt", ""), redact_terms=redact_terms)
        insight_text = _sanitize_export_text(item.get("insight", ""), redact_terms=redact_terms)
        pareto_text = _sanitize_export_text(item.get("pareto_80_20", ""), redact_terms=redact_terms)
        lines.extend([
            "---",
            "",
            f"## Conversation {idx} (`{turn_id}` · `{proj}` · effort: `{effort}` · {model} · {ts})",
            "- **My prompt:**",
            f"  > {prompt_text}",
        ])
        prompt_what = _sanitize_export_text(item.get("prompt_what"), redact_terms=redact_terms)
        if prompt_what:
            lines.append(f"- **What? (Distilled question):** {prompt_what}")
        lines.append("- **Summarized response:**")
        lines.append(f"  - **Insight:** {insight_text}")
        facts = _sanitize_export_list(item.get("important_facts"), redact_terms=redact_terms)
        if facts:
            lines.append(f"  - **Important things to know:** {'; '.join(facts)}")
        lines.append(f"  - **Pareto 80/20:** {pareto_text}")

        present_5w1h = [
            (label, val)
            for k, label in w_labels
            if (val := _sanitize_export_text(item.get(k), redact_terms=redact_terms))
        ]
        if present_5w1h:
            lines.append("- **5W1H Breakdown:**")
            for label, val in present_5w1h:
                lines.append(f"  - **{label}:** {val}")

        meta_bits: list[str] = []
        tags = _sanitize_export_list(item.get("tags"), redact_terms=redact_terms)
        if tags:
            meta_bits.append(f"tags: `{', '.join(tags)}`")
        sim_ids = _sanitize_export_list(item.get("linked_sim_ids"), redact_terms=redact_terms)
        if sim_ids:
            meta_bits.append(f"SIM: `{', '.join(sim_ids)}`")
        linked_files = _sanitize_export_list(item.get("linked_files"), redact_terms=redact_terms)
        if linked_files:
            meta_bits.append(f"files: `{', '.join(linked_files)}`")
        gist_id = _sanitize_export_text(item.get("promoted_gist_id"), redact_terms=redact_terms)
        if gist_id:
            meta_bits.append(f"gist: `{gist_id}`")
        if meta_bits:
            lines.append(f"- **Trace:** {' · '.join(meta_bits)}")
        lines.append("")
    return "\n".join(lines)


def export_conversations_csv(
    entries: list[dict[str, Any]],
    *,
    redact_terms: list[str] | None = None,
) -> str:
    """Export flat, analytics-ready CSV for Google Sheets / BI comparison."""
    cols = [
        "turn_id", "session_id", "turn_index", "timestamp", "project", "model",
        "thinking_effort", "prompt_what", "insight", "important_facts",
        "pareto_80_20", "why", "how", "why_this", "why_now", "where", "who",
        "tags", "linked_sim_ids", "linked_files", "promoted_gist_id", "prompt",
    ]
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=cols, lineterminator="\n")
    writer.writeheader()
    for item in entries:
        writer.writerow({
            "turn_id": _sanitize_export_text(item.get("turn_id", ""), redact_terms=redact_terms),
            "session_id": _sanitize_export_text(item.get("session_id", ""), redact_terms=redact_terms),
            "turn_index": item.get("turn_index", ""),
            "timestamp": item.get("timestamp", ""),
            "project": _sanitize_export_text(item.get("project", ""), redact_terms=redact_terms),
            "model": _sanitize_export_text(item.get("model", ""), redact_terms=redact_terms),
            "thinking_effort": _sanitize_export_text(item.get("thinking_effort", "unknown"), redact_terms=redact_terms) or "unknown",
            "prompt_what": _sanitize_export_text(item.get("prompt_what"), redact_terms=redact_terms),
            "insight": _sanitize_export_text(item.get("insight", ""), redact_terms=redact_terms),
            "important_facts": "; ".join(_sanitize_export_list(item.get("important_facts"), redact_terms=redact_terms)),
            "pareto_80_20": _sanitize_export_text(item.get("pareto_80_20", ""), redact_terms=redact_terms),
            "why": _sanitize_export_text(item.get("why"), redact_terms=redact_terms),
            "how": _sanitize_export_text(item.get("how"), redact_terms=redact_terms),
            "why_this": _sanitize_export_text(item.get("why_this"), redact_terms=redact_terms),
            "why_now": _sanitize_export_text(item.get("why_now"), redact_terms=redact_terms),
            "where": _sanitize_export_text(item.get("where"), redact_terms=redact_terms),
            "who": _sanitize_export_text(item.get("who"), redact_terms=redact_terms),
            "tags": ",".join(_sanitize_export_list(item.get("tags"), redact_terms=redact_terms)),
            "linked_sim_ids": ",".join(_sanitize_export_list(item.get("linked_sim_ids"), redact_terms=redact_terms)),
            "linked_files": ",".join(_sanitize_export_list(item.get("linked_files"), redact_terms=redact_terms)),
            "promoted_gist_id": _sanitize_export_text(item.get("promoted_gist_id"), redact_terms=redact_terms),
            "prompt": _sanitize_export_text(item.get("prompt", ""), redact_terms=redact_terms),
        })
    return buf.getvalue()


def scaffold_convo_log(
    project_dir: str | Path,
    *,
    project_name: str,
    gitignore_convo_log: bool = True,
) -> dict[str, Any]:
    """Create starter `CONVERSATION_LOG.md` during `crsi-init` and optionally add to `.gitignore`."""
    root = Path(project_dir).resolve()
    md_path = root / CONVO_MD_FILENAME
    created_md = False
    if not md_path.exists():
        atomic_write_text(md_path, export_conversations_markdown([], project=project_name))
        created_md = True

    gitignored = False
    if gitignore_convo_log:
        gi_path = root / ".gitignore"
        existing = gi_path.read_text(encoding="utf-8", errors="replace") if gi_path.exists() else ""
        lines = existing.splitlines()
        if CONVO_MD_FILENAME not in lines:
            lines.append(CONVO_MD_FILENAME)
            gi_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
        gitignored = True

    return {
        "convo_log_path": str(md_path),
        "created": created_md,
        "gitignored": gitignored,
    }


def prompt_gitignore_convo_choice(
    gitignore_flag: bool = False,
    commit_flag: bool = False,
) -> bool:
    """Resolve whether CONVERSATION_LOG.md should be gitignored (interactive if TTY & no flag)."""
    if commit_flag and not gitignore_flag:
        return False
    if gitignore_flag:
        return True
    try:
        if sys.stdin.isatty() and sys.stdout.isatty():
            ans = input("Add CONVERSATION_LOG.md to .gitignore so it is not committed? [Y/n]: ").strip().lower()
            return ans not in ("n", "no")
    except (EOFError, OSError):
        pass
    return True
