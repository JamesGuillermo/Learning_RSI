"""Configurable Workspace triage rule processor (the editable CRSI harness)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

DEFAULT_RULES_PATH = Path(__file__).with_name("harness_rules.json")


def load_rules(rules_path: str | Path = DEFAULT_RULES_PATH) -> dict[str, Any]:
    return json.loads(Path(rules_path).read_text(encoding="utf-8"))


def classify_task(text: str, rules: dict[str, Any] | None = None) -> dict[str, Any]:
    """Classify a Workspace task using declarative harness_rules.json."""
    active_rules = rules or load_rules()
    lowered = text.lower()
    result = dict(active_rules["default_result"])

    for route in active_rules.get("app_routes", []):
        if any(kw in lowered for kw in route.get("keywords", [])):
            result["target_app"] = route["target_app"]
            result["category"] = route["category"]
            result["priority"] = route["priority"]
            break

    approval_kws = active_rules.get("approval_keywords", [])
    result["requires_approval"] = any(kw in lowered for kw in approval_kws)
    return result
