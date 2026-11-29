"""Evaluator for the Gmail + Calendar triage workflow kit."""

from __future__ import annotations

import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from triage_processor import load_rules, triage_inbox  # noqa: E402


def evaluate() -> dict[str, object]:
    rules = load_rules(HERE / "triage_rules.json")
    sample_emails = [
        {"id": "m1", "from": "client@acme.com", "subject": "URGENT invoice due", "snippet": "Please confirm receipt."},
        {"id": "m2", "from": "noreply@digest.com", "subject": "Weekly news", "snippet": "Read more"},
        {"id": "m3", "from": "peer@team.org", "subject": "Quick question", "snippet": "Can we meet tomorrow?"},
    ]
    sample_events = [
        {"title": "Client Call", "start": "2026-11-30T10:00:00+08:00", "end": "2026-11-30T11:00:00+08:00"},
        {"title": "Sprint Sync", "start": "2026-11-30T10:30:00+08:00", "end": "2026-11-30T11:30:00+08:00"},
    ]

    result = triage_inbox(sample_emails, sample_events, rules)
    checks = [
        ("draft_only_guard", result["auto_send"] is False, "auto_send is False"),
        ("ignores_noreply", all(item["id"] != "m2" for item in result["action_items"]), "noreply filtered out"),
        ("captures_urgent_and_reply", len(result["action_items"]) == 2, "2 actionable emails detected"),
        ("all_actions_require_approval", all(item["requires_approval"] for item in result["action_items"]), "approval required"),
        ("detects_overlap", len(result["calendar_conflicts"]) == 1, "1 calendar conflict detected"),
    ]

    passed = sum(1 for _, ok, _ in checks if ok)
    total = len(checks)
    score = round(passed / total, 4)
    failures = [{"check": name, "detail": msg} for name, ok, msg in checks if not ok]
    return {
        "score": score,
        "passed": passed,
        "total": total,
        "summary": f"{passed}/{total} Gmail+Calendar checks passed (score={score:.3f})",
        "failures": failures,
    }


if __name__ == "__main__":
    print(json.dumps(evaluate()))
