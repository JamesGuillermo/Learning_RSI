"""Deterministic Gmail + Google Calendar triage processor (draft-only safety)."""

from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
from typing import Any

DEFAULT_RULES = Path(__file__).with_name("triage_rules.json")


def load_rules(path: str | Path = DEFAULT_RULES) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def detect_calendar_conflicts(events: list[dict[str, str]]) -> list[dict[str, str]]:
    """Find overlapping ISO-8601 calendar events."""
    parsed: list[tuple[datetime, datetime, str]] = []
    for ev in events:
        start = datetime.fromisoformat(ev["start"])
        end = datetime.fromisoformat(ev["end"])
        parsed.append((start, end, ev.get("title", "Untitled")))

    parsed.sort(key=lambda item: item[0])
    conflicts: list[dict[str, str]] = []
    for i in range(len(parsed) - 1):
        s1, e1, t1 = parsed[i]
        s2, e2, t2 = parsed[i + 1]
        if s2 < e1:
            conflicts.append(
                {
                    "event_a": t1,
                    "event_b": t2,
                    "overlap_start": s2.isoformat(),
                    "overlap_end": min(e1, e2).isoformat(),
                }
            )
    return conflicts


def triage_inbox(
    emails: list[dict[str, str]],
    events: list[dict[str, str]],
    rules: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Classify emails into action items/drafts and flag calendar conflicts."""
    cfg = rules or load_rules()
    if cfg.get("auto_send", False):
        raise ValueError("Safety violation: auto_send must remain False.")

    urgent_kws = [k.lower() for k in cfg.get("urgent_keywords", [])]
    reply_kws = [k.lower() for k in cfg.get("reply_keywords", [])]
    ignore_senders = [s.lower() for s in cfg.get("ignore_senders", [])]

    action_items: list[dict[str, Any]] = []
    for mail in emails:
        sender = mail.get("from", "").lower()
        text = f"{mail.get('subject', '')} {mail.get('snippet', '')}".lower()
        if any(pat in sender for pat in ignore_senders):
            continue
        is_urgent = any(kw in text for kw in urgent_kws)
        needs_reply = is_urgent or any(kw in text for kw in reply_kws)
        if needs_reply:
            action_items.append(
                {
                    "id": mail.get("id", ""),
                    "from": mail.get("from", ""),
                    "subject": mail.get("subject", ""),
                    "priority": "high" if is_urgent else "medium",
                    "recommended_action": "create_draft",
                    "requires_approval": True,
                }
            )

    conflicts = detect_calendar_conflicts(events)
    return {
        "auto_send": False,
        "action_items": action_items,
        "calendar_conflicts": conflicts,
    }
