"""Markdown/CSV exporters and `crsi-init` scaffolding for the Layer C Conversation Journal."""

from __future__ import annotations

import csv
import io
from pathlib import Path
import sys
from typing import Any

from crsi_kit.sim_store import atomic_write_text

CONVO_MD_FILENAME = "CONVERSATION_LOG.md"


def export_conversations_markdown(entries: list[dict[str, Any]], *, project: str | None = None) -> str:
    """Render structured conversation turns into human-readable `CONVERSATION_LOG.md`."""
    title = f"# Conversation Log — {project}" if project else "# Conversation Log — Global"
    lines = [
        title,
        "",
        "> Human backtracking & learning record (sanitized; never auto-dumped into AI `crsi-status` context).",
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
        turn_id = item.get("turn_id", f"CONV-{idx:04d}")
        effort = item.get("thinking_effort", "unknown")
        model = item.get("model", "unknown")
        ts = str(item.get("timestamp") or "")[:19].replace("T", " ")
        lines.extend([
            "---",
            "",
            f"## Conversation {idx} (`{turn_id}` · `{item.get('project', 'global')}` · effort: `{effort}` · {model} · {ts})",
            "- **My prompt:**",
            f"  > {item.get('prompt', '')}",
        ])
        if item.get("prompt_what"):
            lines.append(f"- **What? (Distilled question):** {item['prompt_what']}")
        lines.append("- **Summarized response:**")
        lines.append(f"  - **Insight:** {item.get('insight', '')}")
        facts = item.get("important_facts") or []
        if facts:
            lines.append(f"  - **Important things to know:** {'; '.join(facts)}")
        lines.append(f"  - **Pareto 80/20:** {item.get('pareto_80_20', '')}")

        present_5w1h = [(label, item[k]) for k, label in w_labels if item.get(k)]
        if present_5w1h:
            lines.append("- **5W1H Breakdown:**")
            for label, val in present_5w1h:
                lines.append(f"  - **{label}:** {val}")

        meta_bits: list[str] = []
        if item.get("tags"):
            meta_bits.append(f"tags: `{', '.join(item['tags'])}`")
        if item.get("linked_sim_ids"):
            meta_bits.append(f"SIM: `{', '.join(item['linked_sim_ids'])}`")
        if item.get("linked_files"):
            meta_bits.append(f"files: `{', '.join(item['linked_files'])}`")
        if item.get("promoted_gist_id"):
            meta_bits.append(f"gist: `{item['promoted_gist_id']}`")
        if meta_bits:
            lines.append(f"- **Trace:** {' · '.join(meta_bits)}")
        lines.append("")
    return "\n".join(lines)


def export_conversations_csv(entries: list[dict[str, Any]]) -> str:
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
            "turn_id": item.get("turn_id", ""),
            "session_id": item.get("session_id", ""),
            "turn_index": item.get("turn_index", ""),
            "timestamp": item.get("timestamp", ""),
            "project": item.get("project", ""),
            "model": item.get("model", ""),
            "thinking_effort": item.get("thinking_effort", "unknown"),
            "prompt_what": item.get("prompt_what") or "",
            "insight": item.get("insight", ""),
            "important_facts": "; ".join(item.get("important_facts") or []),
            "pareto_80_20": item.get("pareto_80_20", ""),
            "why": item.get("why") or "",
            "how": item.get("how") or "",
            "why_this": item.get("why_this") or "",
            "why_now": item.get("why_now") or "",
            "where": item.get("where") or "",
            "who": item.get("who") or "",
            "tags": ",".join(item.get("tags") or []),
            "linked_sim_ids": ",".join(item.get("linked_sim_ids") or []),
            "linked_files": ",".join(item.get("linked_files") or []),
            "promoted_gist_id": item.get("promoted_gist_id") or "",
            "prompt": item.get("prompt", ""),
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
