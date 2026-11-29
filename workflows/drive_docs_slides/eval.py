"""Guardrail evaluator for Drive + Docs + Slides pipeline builder."""

from __future__ import annotations

import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from pipeline_builder import MAX_BULLETS_PER_SLIDE, build_doc_markdown, build_slides_outline  # noqa: E402


def evaluate() -> dict[str, object]:
    sample_sections = [
        {
            "heading": "Weekly Goals",
            "bullets": ["Finish Phase 4 kits", "Sync SIM_Master_Ledger", "Review inbox drafts", "Check calendar", "Archive notes", "Test Colab"],
            "notes": "Focus on high-impact items.",
        },
        {
            "heading": "Key Metrics",
            "bullets": ["Pass rate >= 90%", "Zero regressions"],
            "notes": "Compare against baseline.",
        },
    ]
    doc_md = build_doc_markdown("Weekly Ops Summary", sample_sections)
    deck = build_slides_outline("Weekly Ops Summary", sample_sections)

    checks = [
        ("doc_has_title_and_sections", "# Weekly Ops Summary" in doc_md and "## Weekly Goals" in doc_md, "Doc markdown valid"),
        ("slides_non_empty", deck["slide_count"] >= 3, "Title + split content slides generated"),
        (
            "slide_bullet_density_guard",
            all(len(s["bullets"]) <= MAX_BULLETS_PER_SLIDE for s in deck["slides"]),
            f"Every slide <= {MAX_BULLETS_PER_SLIDE} bullets",
        ),
    ]

    passed = sum(1 for _, ok, _ in checks if ok)
    total = len(checks)
    score = round(passed / total, 4)
    failures = [{"check": name, "detail": msg} for name, ok, msg in checks if not ok]
    return {
        "score": score,
        "passed": passed,
        "total": total,
        "summary": f"{passed}/{total} Drive+Docs+Slides checks passed (score={score:.3f})",
        "failures": failures,
    }


if __name__ == "__main__":
    print(json.dumps(evaluate()))
