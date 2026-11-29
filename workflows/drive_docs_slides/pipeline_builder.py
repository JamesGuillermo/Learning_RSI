"""Structured Drive -> Google Doc -> Google Slides outline builder."""

from __future__ import annotations

import json
from typing import Any

MAX_BULLETS_PER_SLIDE = 5


def build_doc_markdown(title: str, sections: list[dict[str, Any]]) -> str:
    """Render clean Markdown suitable for uploading as a Google Doc via gdrive."""
    if not title.strip():
        raise ValueError("Document title cannot be empty.")
    lines = [f"# {title.strip()}", ""]
    for sec in sections:
        heading = str(sec.get("heading", "")).strip()
        bullets = [str(b).strip() for b in sec.get("bullets", []) if str(b).strip()]
        if not heading:
            continue
        lines.append(f"## {heading}")
        lines.append("")
        for bullet in bullets:
            lines.append(f"- {bullet}")
        lines.append("")
    return "\n".join(lines).strip() + "\n"


def build_slides_outline(title: str, sections: list[dict[str, Any]]) -> dict[str, Any]:
    """Generate a density-guarded Slides deck outline JSON."""
    slides: list[dict[str, Any]] = [
        {"slide_number": 1, "layout": "TITLE", "title": title.strip(), "bullets": [], "notes": "Opening title slide."}
    ]
    for sec in sections:
        heading = str(sec.get("heading", "")).strip()
        bullets = [str(b).strip() for b in sec.get("bullets", []) if str(b).strip()]
        if not heading or not bullets:
            continue
        # Split long sections so no single slide exceeds MAX_BULLETS_PER_SLIDE
        for chunk_idx in range(0, len(bullets), MAX_BULLETS_PER_SLIDE):
            chunk = bullets[chunk_idx : chunk_idx + MAX_BULLETS_PER_SLIDE]
            suffix = "" if chunk_idx == 0 else f" (Part {chunk_idx // MAX_BULLETS_PER_SLIDE + 1})"
            slides.append(
                {
                    "slide_number": len(slides) + 1,
                    "layout": "TITLE_AND_BODY",
                    "title": f"{heading}{suffix}",
                    "bullets": chunk,
                    "notes": str(sec.get("notes", "")).strip(),
                }
            )
    return {"deck_title": title.strip(), "slide_count": len(slides), "slides": slides}
