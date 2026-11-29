"""Guardrail evaluator for the Google Sheets + Apps Script (clasp) workflow kit."""

from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
REQUIRED_FUNCTIONS = ("onOpen", "computeMissingDeltas", "formatVerdictColors", "summarizeSimStats")
FORBIDDEN_DESTRUCTIVE_CALLS = ("deleteSpreadsheet", "deleteSheet", "clearContents", "deleteRows")


def evaluate() -> dict[str, object]:
    checks: list[tuple[str, bool, str]] = []

    manifest_path = HERE / "appsscript.json"
    code_path = HERE / "Code.gs"

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest_ok = manifest.get("runtimeVersion") == "V8" and bool(manifest.get("timeZone"))
        checks.append(("manifest_valid", manifest_ok, "appsscript.json has V8 runtime and timeZone"))
    except Exception as exc:
        checks.append(("manifest_valid", False, str(exc)))

    code = code_path.read_text(encoding="utf-8")
    for fn in REQUIRED_FUNCTIONS:
        ok = bool(re.search(rf"\bfunction\s+{fn}\s*\(", code))
        checks.append((f"has_{fn}", ok, f"Function {fn} declared"))

    no_destructive = not any(bad in code for bad in FORBIDDEN_DESTRUCTIVE_CALLS)
    checks.append(("non_destructive_guard", no_destructive, "No unguarded destructive Sheet calls"))

    # Use Node syntax check on a temporary .js file if Node is available
    node_ok = True
    node_msg = "Node syntax check passed"
    try:
        with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as tf:
            tf.write(code)
            tmp_js = Path(tf.name)
        try:
            proc = subprocess.run(
                ["node", "--check", str(tmp_js)],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if proc.returncode != 0:
                node_ok = False
                node_msg = proc.stderr.strip() or "Node syntax error"
        finally:
            tmp_js.unlink(missing_ok=True)
    except FileNotFoundError:
        node_msg = "node not installed (skipped)"
    checks.append(("js_syntax_check", node_ok, node_msg))

    passed = sum(1 for _, ok, _ in checks if ok)
    total = len(checks)
    score = round(passed / total, 4) if total else 0.0
    failures = [{"check": name, "detail": msg} for name, ok, msg in checks if not ok]
    return {
        "score": score,
        "passed": passed,
        "total": total,
        "summary": f"{passed}/{total} Apps Script checks passed (score={score:.3f})",
        "failures": failures,
    }


if __name__ == "__main__":
    print(json.dumps(evaluate()))
