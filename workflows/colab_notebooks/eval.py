"""Build, syntax-check, and locally execute Colab notebook cells before Drive upload."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from notebook_builder import build_colab_notebook, validate_notebook_syntax  # noqa: E402


def evaluate() -> dict[str, object]:
    script_path = HERE / "starter_crsi_analysis.py"
    checks: list[tuple[str, bool, str]] = []

    with tempfile.TemporaryDirectory() as tmp:
        ipynb_path = Path(tmp) / "starter_crsi_analysis.ipynb"
        build_colab_notebook(script_path, ipynb_path)
        syntax_errors = validate_notebook_syntax(ipynb_path)
        checks.append(("ipynb_schema_and_ast", len(syntax_errors) == 0, "; ".join(syntax_errors) or "Valid nbformat v4"))

        nb = json.loads(ipynb_path.read_text(encoding="utf-8"))
        combined_code = "\n\n".join(
            "".join(c.get("source", [])) for c in nb["cells"] if c.get("cell_type") == "code"
        )
        proc = subprocess.run(
            [sys.executable, "-c", combined_code],
            cwd=tmp,
            capture_output=True,
            text=True,
            timeout=15,
        )
        exec_ok = proc.returncode == 0 and "net_accepted_gain" in proc.stdout
        checks.append(
            (
                "local_cell_execution",
                exec_ok,
                "Cells executed cleanly" if exec_ok else (proc.stderr.strip() or proc.stdout.strip()),
            )
        )

    passed = sum(1 for _, ok, _ in checks if ok)
    total = len(checks)
    score = round(passed / total, 4)
    failures = [{"check": name, "detail": msg} for name, ok, msg in checks if not ok]
    return {
        "score": score,
        "passed": passed,
        "total": total,
        "summary": f"{passed}/{total} Colab notebook checks passed (score={score:.3f})",
        "failures": failures,
    }


if __name__ == "__main__":
    print(json.dumps(evaluate()))
