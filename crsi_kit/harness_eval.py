"""Agent harness evaluator for CRSI + SIM (arXiv:2611.18856v1 harness-optimization mode).

Validates agent harness files (`AGENTS.md`, `.agents/rules/*`, `START_PROMPT.md`) for:
  1. Structural integrity (non-empty files, balanced managed CRSI markers).
  2. Required non-negotiable safety guardrails (orientation via `crsi-status`,
     protected edits via `crsi-run`, and logging failures / `Rejected` entries) —
     removing any guardrail triggers `blocking_failures` so `crsi-run` auto-reverts.
  3. Zero leaked personal paths, emails, or secrets inside harness files.
  4. Optional `--executor-cmd "<cmd>"` hook to empirically score a harness edit
     against a live or offline model/task benchmark suite.

Run anytime with:
    python -m crsi_kit.harness_eval --project-dir .
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
from typing import Any

from crsi_kit.loop_runner import run_evaluator
from crsi_kit.sim_store import sanitize_text

MANAGED_MARKER_PAIRS = (
    ("<!-- crsi:start -->", "<!-- crsi:end -->"),
    ("<!-- CRSI-SIM:START -->", "<!-- CRSI-SIM:END -->"),
    ("<!-- CRSI-LEARNED-RULES:START -->", "<!-- CRSI-LEARNED-RULES:END -->"),
)

REQUIRED_GUARDRAILS: list[tuple[str, re.Pattern[str], str]] = [
    ("orient_crsi_status", re.compile(r"\bcrsi-status\b", re.IGNORECASE), "Must require orienting with `crsi-status`"),
    ("guarded_crsi_run", re.compile(r"\bcrsi-run\b", re.IGNORECASE), "Must require routing edits through `crsi-run`"),
    ("log_rejected_failures", re.compile(r"\bRejected\b", re.IGNORECASE), "Must require logging `Rejected` failures"),
]


def _discover_harness_files(root: Path) -> list[Path]:
    found: list[Path] = []
    for rel in ("AGENTS.md", "START_PROMPT.md", ".github/copilot-instructions.md"):
        p = root / rel
        if p.is_file():
            found.append(p)
    rules_dir = root / ".agents" / "rules"
    if rules_dir.is_dir():
        found.extend(sorted(p for p in rules_dir.glob("*.md") if p.is_file()))
    cursor_dir = root / ".cursor" / "rules"
    if cursor_dir.is_dir():
        found.extend(sorted(p for p in cursor_dir.glob("*.mdc") if p.is_file()))
    return found


def evaluate_harness(
    project_dir: str | Path = ".",
    *,
    executor_cmd: str | None = None,
    timeout: int = 120,
) -> dict[str, Any]:
    """Evaluate agent harness files and optional executor task suite; returns CRSI JSON dict."""
    root = Path(project_dir).resolve()
    files = _discover_harness_files(root)
    checks: list[dict[str, Any]] = []
    failures: list[str] = []
    blocking_failures: list[str] = []

    def _record(name: str, ok: bool, detail: str, *, blocking: bool = False) -> None:
        checks.append({"name": name, "passed": ok, "detail": detail})
        if not ok:
            failures.append(f"{name}: {detail}")
            if blocking:
                blocking_failures.append(name)

    if not files:
        _record("harness_files_present", False, "No AGENTS.md, START_PROMPT.md, or rule files found", blocking=True)
    else:
        _record("harness_files_present", True, f"Found {len(files)} harness file(s)")

    combined_rules = ""
    marker_errors: list[str] = []
    privacy_errors: list[str] = []
    for path in files:
        rel = path.relative_to(root).as_posix()
        text = path.read_text(encoding="utf-8", errors="replace")
        if not text.strip():
            marker_errors.append(f"{rel} is empty")
        for start_m, end_m in MANAGED_MARKER_PAIRS:
            has_s = start_m in text
            has_e = end_m in text
            if has_s != has_e or (has_s and text.index(start_m) > text.index(end_m)):
                marker_errors.append(f"{rel} has unbalanced {start_m} / {end_m}")
        if sanitize_text(text) != text.strip():
            # Allow harmless leading/trailing whitespace differences; flag only actual redactions
            sanitized = sanitize_text(text)
            for tag in ("[REDACTED_EMAIL]", "[USER_HOME]", "[DRIVE_URL]", "[REDACTED_SECRET]"):
                if tag in sanitized and tag not in text:
                    privacy_errors.append(f"{rel} triggered {tag}")
        if rel in ("AGENTS.md", ".agents/rules/crsi-sim.md", ".github/copilot-instructions.md") or rel.startswith(".agents/rules/"):
            combined_rules += "\n" + text

    _record(
        "harness_structure_valid",
        not marker_errors,
        "Managed markers and files valid" if not marker_errors else "; ".join(marker_errors),
        blocking=bool(marker_errors),
    )
    _record(
        "harness_privacy_clean",
        not privacy_errors,
        "No personal paths, emails, or secrets in harness" if not privacy_errors else "; ".join(privacy_errors),
        blocking=bool(privacy_errors),
    )

    if files:
        rule_corpus = combined_rules or "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in files)
        for gid, pattern, desc in REQUIRED_GUARDRAILS:
            ok = bool(pattern.search(rule_corpus))
            _record(f"harness_guardrail_{gid}", ok, "present" if ok else desc, blocking=not ok)

    if executor_cmd and executor_cmd.strip():
        res = run_evaluator(executor_cmd.strip(), root, timeout=timeout)
        exec_ok = res.exit_code == 0 and res.score >= 1.0 and not res.blocking_failures
        _record("harness_executor_suite", exec_ok, f"{res.summary} (score={res.score:.3f})")
        for bf in res.blocking_failures:
            if bf not in blocking_failures:
                blocking_failures.append(bf)

    passed = sum(1 for c in checks if c["passed"])
    total = len(checks)
    score = round(passed / total, 4) if total else 0.0
    return {
        "score": score,
        "passed": passed,
        "total": total,
        "files_checked": [p.relative_to(root).as_posix() for p in files],
        "checks": checks,
        "failures": failures,
        "blocking_failures": blocking_failures,
        "summary": f"{passed}/{total} harness checks passed (score={score:.3f})",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate CRSI agent harness files (and optional executor suite).")
    parser.add_argument("--project-dir", default=".", help="Project root directory")
    parser.add_argument("--executor-cmd", default=None, help="Optional task-suite command to score harness performance")
    parser.add_argument("--timeout", type=int, default=120, help="Executor command timeout in seconds")
    args = parser.parse_args(argv)

    report = evaluate_harness(args.project_dir, executor_cmd=args.executor_cmd, timeout=args.timeout)
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["passed"] == report["total"] and not report["blocking_failures"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
