"""Automated 10-case evaluator for the Workspace triage sandbox."""

from __future__ import annotations

import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from triage_harness import classify_task, load_rules  # noqa: E402


def evaluate() -> dict[str, object]:
    cases = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))
    rules = load_rules(HERE / "harness_rules.json")

    passed = 0
    failures: list[dict[str, object]] = []
    for case in cases:
        predicted = classify_task(case["text"], rules)
        expected = case["expected"]
        if predicted == expected:
            passed += 1
        else:
            failures.append(
                {
                    "id": case["id"],
                    "expected": expected,
                    "predicted": predicted,
                }
            )

    total = len(cases)
    score = round(passed / total, 4) if total else 0.0
    return {
        "score": score,
        "passed": passed,
        "total": total,
        "summary": f"{passed}/{total} cases passed (score={score:.3f})",
        "failures": failures,
    }


if __name__ == "__main__":
    print(json.dumps(evaluate()))
