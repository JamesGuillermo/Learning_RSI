"""Convert `# %%` Python scripts into valid Google Colab .ipynb notebooks (stdlib only)."""

from __future__ import annotations

import argparse
import ast
import json
from pathlib import Path
from typing import Any


def parse_script_to_cells(script_text: str) -> list[dict[str, Any]]:
    """Split a Python script with `# %%` / `# %% [markdown]` markers into notebook cells."""
    cells: list[dict[str, Any]] = []
    current_type = "code"
    buffer: list[str] = []

    def flush() -> None:
        text = "\n".join(buffer).strip("\n")
        if not text:
            return
        if current_type == "markdown":
            md_lines = [line[2:] if line.startswith("# ") else line.lstrip("#") for line in text.splitlines()]
            source = [ln + "\n" for ln in md_lines]
            cells.append({"cell_type": "markdown", "metadata": {}, "source": source})
        else:
            source = [ln + "\n" for ln in text.splitlines()]
            cells.append(
                {
                    "cell_type": "code",
                    "execution_count": None,
                    "metadata": {},
                    "outputs": [],
                    "source": source,
                }
            )

    for raw_line in script_text.splitlines():
        stripped = raw_line.strip()
        if stripped.startswith("# %%"):
            flush()
            buffer.clear()
            current_type = "markdown" if "[markdown]" in stripped.lower() else "code"
        else:
            buffer.append(raw_line)
    flush()
    return cells


def build_colab_notebook(script_path: str | Path, out_ipynb: str | Path, title: str | None = None) -> Path:
    """Create a valid nbformat v4 .ipynb file ready for Google Colab upload."""
    src = Path(script_path).resolve()
    cells = parse_script_to_cells(src.read_text(encoding="utf-8"))
    notebook = {
        "nbformat": 4,
        "nbformat_minor": 5,
        "metadata": {
            "colab": {"name": title or f"{src.stem}.ipynb", "provenance": []},
            "kernelspec": {"display_name": "Python 3", "name": "python3"},
            "language_info": {"name": "python"},
        },
        "cells": cells,
    }
    dest = Path(out_ipynb).resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(notebook, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return dest


def validate_notebook_syntax(ipynb_path: str | Path) -> list[str]:
    """Validate nbformat schema and Python AST syntax of every code cell."""
    nb = json.loads(Path(ipynb_path).read_text(encoding="utf-8"))
    errors: list[str] = []
    if nb.get("nbformat") != 4 or not isinstance(nb.get("cells"), list) or not nb["cells"]:
        errors.append("Invalid nbformat v4 structure or empty cells.")
        return errors

    for idx, cell in enumerate(nb["cells"]):
        if cell.get("cell_type") == "code":
            code = "".join(cell.get("source", []))
            try:
                ast.parse(code)
            except SyntaxError as exc:
                errors.append(f"Cell {idx} syntax error: {exc}")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build a Google Colab .ipynb from a # %% Python script.")
    parser.add_argument("script", help="Input .py script using # %% cell markers")
    parser.add_argument("--out", required=True, help="Output .ipynb path")
    parser.add_argument("--title", default=None, help="Colab notebook title")
    args = parser.parse_args(argv)

    out_path = build_colab_notebook(args.script, args.out, title=args.title)
    errors = validate_notebook_syntax(out_path)
    if errors:
        print(json.dumps({"ok": False, "errors": errors}))
        return 1
    print(json.dumps({"ok": True, "ipynb": str(out_path)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
