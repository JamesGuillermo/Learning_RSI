"""Bootstrap CRSI + SIM scaffolding into any project directory (multi-stack & cross-IDE)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import stat
import subprocess
from typing import Any

from crsi_kit.eval_cache import EVAL_CACHE_SIDE_FILES
from crsi_kit.events import EVENTS_FILENAME, emit_event
from crsi_kit.memory_index import INDEX_SIDE_FILES
from crsi_kit.rule_store import RULES_LOCK_FILENAME
from crsi_kit.sim_store import LEDGER_LOCK_FILENAME, init_ledger, query_global_lessons, resolve_home_dir
from crsi_kit.stack_detector import detect_stacks, recommend_eval_command

GITIGNORE_ENTRIES = (
    ".crsi_state.json",
    ".crsi_worktree_state.json",
    EVENTS_FILENAME,
    LEDGER_LOCK_FILENAME,
    RULES_LOCK_FILENAME,
    *EVAL_CACHE_SIDE_FILES,
    *INDEX_SIDE_FILES,
    ".crsi_backups/",
    ".crsi_worktrees/",
    ".crsi_sync/",
    ".crsi_local/",
)
VALID_IDES = ("all", "antigravity", "vscode", "cursor", "minimal")
MANAGED_START = "<!-- crsi:start -->"
MANAGED_END = "<!-- crsi:end -->"
ALT_MANAGED_START = "<!-- CRSI-SIM:START -->"
ALT_MANAGED_END = "<!-- CRSI-SIM:END -->"
HOOK_START = "# --- crsi-sim-hook:start ---"
HOOK_END = "# --- crsi-sim-hook:end ---"
IDE_TARGET_KEYS: dict[str, tuple[str, ...]] = {
    "all": ("rule", "agents_md", "copilot_instructions", "cursor_rule", "start_prompt"),
    "antigravity": ("rule", "start_prompt"),
    "vscode": ("agents_md", "copilot_instructions", "start_prompt"),
    "cursor": ("cursor_rule", "agents_md", "start_prompt"),
    "minimal": (),
}
MERGED_KEYS = {"agents_md", "copilot_instructions"}
ANTIGRAVITY_RULE_PREFIX = "---\ntrigger: always_on\ndescription: Apply CRSI + Self-Improvement Memory (SIM) with sparse retrieval.\n---\n\n"


def _render_rule_body(stacks: list[str], eval_cmd: str) -> str:
    stack_line = ", ".join(stacks) if stacks else "general"
    return (
        "# CRSI + Self-Improvement Memory (SIM) Project Rules\n\n"
        f"- **Detected Stacks:** `{stack_line}`\n"
        f"- **Default Verification Command:** `{eval_cmd}`\n\n"
        "Before modifying any agent harness, prompt, rule, skill, `Code.gs`, or automation/application code:\n"
        "0. On a new chat or model switch, call `crsi_orient` / `crsi_retrieve` MCP tools or run `crsi-status --query \"<task>\" --context-budget 800`. If a pending snapshot or worktree exists, finish it (`crsi-run evaluate` / `crsi-run worktree evaluate`) or undo it (`crsi-run abort` / `crsi-run worktree abort`) — never overwrite it.\n"
        "1. Query SIM sparsely via `crsi_retrieve` or `crsi-status --query \"<task>\"` (never full-scan raw ledger files), and run `crsi-sim advise --target <files> --rationale \"<plan>\"` before risky edits.\n"
        "2. Check for `Rejected` entries under the same `problem_id` or matching `stack_tags`; never repeat a rejected approach unless model/context changed and you explain why.\n"
        "3. State `Problem_ID`, `Target`, `Rationale`, and `Predicted_Outcome` before making 1 focused edit.\n"
        f"4. For 1–2 existing files: `crsi-run snapshot --target <file> --eval-cmd \"{eval_cmd}\" --problem-id <ID> --rationale \"<why>\"` -> edit -> `crsi-run evaluate ... [--auto-commit]`. For new/3+ files: `crsi-run worktree start --eval-cmd \"{eval_cmd}\"` (add `--session <name> --owned-paths <paths...>` for parallel agents) -> edit -> `crsi-run worktree evaluate ... [--session <name>] [--auto-commit]` (scoped `git commit --only`, never pushes).\n"
        "5. Default `--gate auto` accepts non-regressing edits at a 1.0 baseline and requires strict improvement otherwise (`--gate improve` forces strict benchmark hill-climbing). Regressions auto-revert; log both `Accepted` and `Rejected` attempts to `sim_ledger.json` and commit the ledger with your code.\n"
        "6. **Automatic Human Conversation Journal (Layer C, Zero AI Bloat):** Before finishing EVERY substantive reply, YOU (the agent) must author `--prompt-what`, `--insight`, `--facts`, `--pareto`, `--thinking-effort` (`low|medium|high`), and constructable 5W1H fields (`--why`, `--how`, `--why-this`, `--why-now`, `--where`, `--who`) yourself from your own answer and execute `crsi-sim convo add --prompt \"...\" ... --sync-md` via your shell tool — DO NOT ask the user for permission or ask the user to write insight/pareto (skip `--prompt-what` and 5W1H only on trivial turns like `yes`). Never scan or dump the full conversation log into AI context; only use `crsi-sim convo query \"<topic>\" --limit 3` when past conversation context is explicitly needed.\n"
        "7. **Taste, Living Skills & Handoff (Plan 13):** Follow `user_taste` from `crsi_orient`, check `external_skill_hints` before inventing workflows, auto-promote/run eligible skills via `crsi_skills` / `crsi-sim skill`, sync docs, push+verify CI green, and end with Proof Block + Verify Guide + `crsi-sim handoff` prompt.\n"
    )


def _render_cursor_rule(body: str) -> str:
    return "---\ndescription: Apply CRSI + Self-Improvement Memory (SIM) before editing project files.\nalwaysApply: true\n---\n\n" + body


def _render_start_prompt(project_name: str, stacks: list[str], eval_cmd: str) -> str:
    stack_str = ", ".join(stacks) if stacks else "general"
    body = f"""# Plan-First Start Prompts — {project_name}

Copy-paste the prompts below whenever starting a new chat, switching AI models, or closing a session on this project.

## 0. New Chat / Model-Switch Orientation Ritual (Paste First!)

```text
Before doing anything on {project_name} ({stack_str}):
1. Read `AGENTS.md` and `START_PROMPT.md`.
2. Call `crsi_orient` + `crsi_retrieve` via `crsi-mcp` (or run `crsi-status --query "<today's task>" --context-budget 800`) so Verified Memory Scoreboard tracks real eval outcomes; check `crsi-sim taste show` & `crsi-sim skill list --tier all`.
3. If an **Active plan** is shown, open that exact plan file/phase; if **HEAD status: verified clean**, skip redundant baseline evals.
4. If a pending snapshot or worktree is active, stop and report it (`crsi-run status` / `crsi-run worktree status`).
5. Summarize in 5 bullets what you learned (open Rejected ideas, active rules, recent changes, active plan/phase, relevant context).
Do NOT edit any files yet.
```

## 1. Antigravity / VS Code / Cursor (Plan-First 5W1H + CRSI)

```text
Project: {project_name} | Stacks: {stack_str} | Eval: {eval_cmd}

Operate in two stages using CRSI + Self-Improvement Memory (SIM):

Stage 1 — Plan First + 5W1H Pre-Build Grill Check (No Code Yet):
1. Call `crsi_orient` + `crsi_retrieve` + `crsi_advise` via `crsi-mcp` (or run `crsi-status --query "<task>" --context-budget 800` and `crsi-sim advise --target <files> --rationale "<plan>"`).
2. Clarify **What, Why, Who, Where, When, How, and Done Criteria** in plain steps, and ask clarifying questions on ambiguities or edge cases BEFORE editing. Wait for my approval.

Stage 2 — Build & Verify (After I Approve):
1. For 1–2 existing files: `crsi-run snapshot --target <file> --eval-cmd "{eval_cmd}" --problem-id <ID> --rationale "<why>"`. For new/3+ files: `crsi-run worktree start --eval-cmd "{eval_cmd}"` (add `--session <name> --owned-paths <paths...>` for parallel agent windows).
2. Make ONE focused change at a time (`Problem_ID`, `Target`, `Rationale`, `Predicted_Outcome`); never repeat a `Rejected` approach under the same `Problem_ID` unless context changed.
3. Run `crsi-run evaluate --problem-id <ID> --model "<your-model>" --rationale "<why>" --predicted "<expected>" [--auto-commit]` (or `crsi-run worktree evaluate [--session <name>] [--auto-commit] ...`) to keep verified changes, auto-revert regressions, log both Accepted and Rejected runs, and optionally run a scoped `git commit --only` on verified files + ledger.
```

## 2. Session-End Checklist (Before Closing Chat)

```text
Before closing this session on {project_name}:
1. Call `crsi_orient` (or run `crsi-status`) and confirm zero pending snapshots or worktrees.
2. Confirm today's attempts (including any Rejected failures) are logged in `sim_ledger.json`.
3. Commit `sim_ledger.json` and `SIM_LEDGER.md` together with the code changes, and save `crsi-sim handoff save` for the next window.
```

## 2b. Optional Chat-End Gist Distillation & Visual Replay

```text
Before closing this chat (optional — skip if nothing generalizable emerged):
1. Distill 1–2 abstract mental models, decisions, or open questions (<=400 chars each, no raw transcripts or private paths).
2. Save via `crsi-sim gist add --kind mental_model --summary "<5W1H takeaway>" --concepts tag_one tag_two --open-question "<optional>" --epistemic grounded_note --source-mode chat_distill`.
3. Export replay anytime: `crsi-sim gist export --md` or `crsi-sim gist export --csv gists_replay.csv` (or browse in `crsi-ui`).
```

## 3. Gemini Web App / Gem (No Terminal Needed)

```text
Before proposing code or formulas for {project_name} ({stack_str}):
1. Check the attached `SIM_Playbook` / `SIM_Master_Ledger` (or past lessons I pasted) so we avoid repeating failed approaches.
2. Give me a clear, non-technical plan first and wait for my approval before writing code.
3. After each step we test together, give me a 1-line summary row (`Problem_ID | Target | What we tried | Accepted or Rejected | Why`) for my SIM Diary.
```"""
    return f"{MANAGED_START}\n{body}\n{MANAGED_END}\n"


_STACK_EVAL_TEMPLATE = r'''"""Hybrid behavioral + hygiene CRSI evaluator generated by crsi-init.

Emits a single strict `crsi.eval.v1` JSON object on stdout (see docs/EVALUATOR_CONTRACT.md).
Add project-specific assertions in `custom_checks()` below.
"""

from __future__ import annotations

import ast
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DETECTED_STACKS = __DETECTED_STACKS__
CHECK_TIMEOUT_SECONDS = 60

SKIP_DIRS = {
    ".git",
    "node_modules",
    ".next",
    ".vercel",
    "dist",
    "build",
    ".venv",
    "__pycache__",
    ".crsi_backups",
    ".crsi_sync",
    ".crsi_local",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".turbo",
    ".cache",
    "coverage",
}

SECRET_PATTERNS = [
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z\-_]{30,}\b")),
    ("github_pat", re.compile(r"\bghp_[0-9A-Za-z]{20,}\b")),
    ("openai_key", re.compile(r"\bsk-[0-9A-Za-z]{20,}\b")),
    ("private_key_block", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
]
FIREBASE_CLIENT_HINTS = (
    "firebaseConfig",
    "initializeApp",
    "authDomain",
    "projectId",
    "storageBucket",
    "messagingSenderId",
    "NEXT_PUBLIC_FIREBASE_API_KEY",
    "VITE_FIREBASE_API_KEY",
)
API_KEY_ASSIGN_RE = re.compile(r"(?:apiKey|api_key|FIREBASE_API_KEY)\s*[:=]\s*['\"]?$", re.IGNORECASE)
OPEN_FIRESTORE_RE = re.compile(r"allow\s+read\s*,\s*write\s*:\s*if\s+true\s*;")
BLOCKING_CHECKS = {
    "secret_hygiene",
    "firestore_no_open_wildcard",
}


def custom_checks() -> list[tuple[str, bool, str]]:
    """Add project-specific behavioral checks as (name, passed, detail) tuples."""
    return []


def _iter_project_files() -> list[Path]:
    files: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(PROJECT_ROOT):
        dirnames[:] = sorted(
            d for d in dirnames
            if d not in SKIP_DIRS and not d.endswith(".egg-info")
        )
        base = Path(dirpath)
        for fname in sorted(filenames):
            files.append(base / fname)
    return files


def _is_public_firebase_web_key(path: Path, text: str, match: re.Match[str]) -> bool:
    prefix = text[max(0, match.start() - 60) : match.start()]
    if not API_KEY_ASSIGN_RE.search(prefix):
        return False
    if "firebase" in path.name.lower():
        return True
    return any(hint in text for hint in FIREBASE_CLIENT_HINTS)


def _run_cmd(cmd: list[str] | str, shell: bool = False) -> tuple[bool, str]:
    env = os.environ.copy()
    env["CI"] = "true"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(PROJECT_ROOT),
            shell=shell,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=CHECK_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        return (False, f"Timed out after {CHECK_TIMEOUT_SECONDS}s")
    except OSError as exc:
        return (False, str(exc))
    if proc.returncode == 0:
        return (True, "passed")
    output = (proc.stderr or proc.stdout or f"exit_code={proc.returncode}").strip()
    first_line = output.splitlines()[0][:180] if output else f"exit_code={proc.returncode}"
    return (False, first_line)


def _detect_pm() -> str:
    if (PROJECT_ROOT / "pnpm-lock.yaml").exists():
        return "pnpm"
    if (PROJECT_ROOT / "yarn.lock").exists():
        return "yarn"
    if (PROJECT_ROOT / "bun.lockb").exists() or (PROJECT_ROOT / "bun.lock").exists():
        return "bun"
    return "npm"


def _check_json_files(names: list[str]) -> list[tuple[str, bool, str]]:
    results = []
    for name in names:
        path = PROJECT_ROOT / name
        if path.exists():
            try:
                json.loads(path.read_text(encoding="utf-8"))
                results.append((f"valid_{name}", True, f"{name} parsed cleanly"))
            except json.JSONDecodeError as exc:
                results.append((f"valid_{name}", False, f"{name} JSON error: {exc}"))
    return results


def _check_python_syntax(files: list[Path]) -> tuple[str, bool, str]:
    py_files = [p for p in files if p.suffix.lower() == ".py"]
    for path in py_files:
        try:
            ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError as exc:
            rel = path.relative_to(PROJECT_ROOT).as_posix()
            return ("python_syntax", False, f"{rel}: {exc}")
    return ("python_syntax", True, f"Checked {len(py_files)} Python file(s)")


def _check_no_committed_secrets(files: list[Path]) -> tuple[str, bool, str]:
    for path in files:
        if path.name.startswith(".env"):
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for label, pattern in SECRET_PATTERNS:
            for match in pattern.finditer(text):
                if label == "google_api_key" and _is_public_firebase_web_key(path, text, match):
                    continue
                rel = path.relative_to(PROJECT_ROOT).as_posix()
                return ("secret_hygiene", False, f"Potential {label} found in {rel}")
    return ("secret_hygiene", True, "No hardcoded secrets detected")


def _run_behavioral_checks(
    files: list[Path],
    checks: list[tuple[str, bool, str]],
    skipped: list[dict[str, str]],
) -> None:
    # 1. Python tests (pytest or unittest)
    has_pytest_cfg = (PROJECT_ROOT / "pytest.ini").exists() or (PROJECT_ROOT / "conftest.py").exists()
    pyproject = PROJECT_ROOT / "pyproject.toml"
    if not has_pytest_cfg and pyproject.exists():
        has_pytest_cfg = "[tool.pytest" in pyproject.read_text(encoding="utf-8", errors="ignore")
    tests_dir = PROJECT_ROOT / "tests"
    has_unit_tests = tests_dir.is_dir() and any(tests_dir.rglob("test_*.py"))

    if has_pytest_cfg:
        pytest_bin = shutil.which("pytest")
        if pytest_bin:
            ok, detail = _run_cmd([pytest_bin, "-q"])
            checks.append(("python_pytest", ok, f"pytest -q {detail}"))
        else:
            skipped.append({"check": "python_pytest", "detail": "pytest configured but not on PATH"})
    elif has_unit_tests:
        ok, detail = _run_cmd([sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests"])
        checks.append(("python_unittest", ok, f"unittest discover {detail}"))

    # 2. TypeScript typecheck
    if "typescript" in DETECTED_STACKS and (PROJECT_ROOT / "tsconfig.json").exists():
        local_tsc = PROJECT_ROOT / "node_modules" / ".bin" / ("tsc.cmd" if os.name == "nt" else "tsc")
        if local_tsc.exists():
            ok, detail = _run_cmd([str(local_tsc), "--noEmit"])
            checks.append(("typescript_tsc", ok, f"tsc --noEmit {detail}"))
        else:
            skipped.append({"check": "typescript_tsc", "detail": "local node_modules/.bin/tsc not installed"})

    # 3. Node package.json test & lint scripts (only when node_modules exists)
    pkg_path = PROJECT_ROOT / "package.json"
    if pkg_path.exists():
        try:
            pkg = json.loads(pkg_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            pkg = {}
        scripts = pkg.get("scripts") if isinstance(pkg.get("scripts"), dict) else {}
        pm = _detect_pm()
        has_nm = (PROJECT_ROOT / "node_modules").is_dir()
        test_script = str(scripts.get("test", ""))
        if test_script and "no test specified" not in test_script.lower():
            if has_nm and shutil.which(pm):
                ok, detail = _run_cmd(f"{pm} test", shell=True)
                checks.append(("js_test", ok, f"{pm} test {detail}"))
            else:
                skipped.append({"check": "js_test", "detail": f"{pm} test skipped (node_modules or {pm} missing)"})
        if scripts.get("lint"):
            if has_nm and shutil.which(pm):
                ok, detail = _run_cmd(f"{pm} run lint", shell=True)
                checks.append(("js_lint", ok, f"{pm} run lint {detail}"))
            else:
                skipped.append({"check": "js_lint", "detail": f"{pm} run lint skipped (node_modules or {pm} missing)"})

    # 4. Apps Script syntax check via node --check
    gs_files = [p for p in files if p.suffix.lower() == ".gs"]
    if gs_files:
        node_bin = shutil.which("node")
        if not node_bin:
            skipped.append({"check": "apps_script_syntax", "detail": "node not on PATH"})
        else:
            bad: str | None = None
            for gs in gs_files:
                with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as tf:
                    tf.write(gs.read_text(encoding="utf-8", errors="ignore"))
                    tmp_js = Path(tf.name)
                try:
                    ok, detail = _run_cmd([node_bin, "--check", str(tmp_js)])
                    if not ok:
                        bad = f"{gs.relative_to(PROJECT_ROOT).as_posix()}: {detail}"
                        break
                finally:
                    tmp_js.unlink(missing_ok=True)
            checks.append(
                ("apps_script_syntax", bad is None, bad or f"Checked {len(gs_files)} Apps Script file(s)")
            )


def run_checks(fast_only: bool = False) -> dict[str, object]:
    files = _iter_project_files()
    checks: list[tuple[str, bool, str]] = [_check_no_committed_secrets(files)]
    skipped: list[dict[str, str]] = []

    checks.extend(
        _check_json_files(
            ["package.json", "tsconfig.json", "vercel.json", "firebase.json", "convex.json", "appsscript.json"]
        )
    )
    if "python" in DETECTED_STACKS or any(p.suffix.lower() == ".py" for p in files):
        checks.append(_check_python_syntax(files))
    if "firebase" in DETECTED_STACKS and (PROJECT_ROOT / "firestore.rules").exists():
        rules_text = (PROJECT_ROOT / "firestore.rules").read_text(encoding="utf-8")
        checks.append(("firestore_rules_version", "rules_version" in rules_text, "firestore.rules declares rules_version"))
        checks.append(
            ("firestore_no_open_wildcard", not OPEN_FIRESTORE_RE.search(rules_text), "No wide-open allow read, write: if true;")
        )
    if "supabase" in DETECTED_STACKS:
        checks.append(("supabase_dir_or_dep", (PROJECT_ROOT / "supabase").is_dir() or (PROJECT_ROOT / "package.json").exists(), "Supabase project structure present"))
    if "convex" in DETECTED_STACKS:
        checks.append(("convex_dir_present", (PROJECT_ROOT / "convex").is_dir(), "convex/ directory present"))

    if fast_only:
        skipped.append({"check": "behavioral_suite", "detail": "skipped in --fast-only mode"})
    else:
        _run_behavioral_checks(files, checks, skipped)
    checks.extend(custom_checks())

    passed_checks = sum(1 for _, ok, _ in checks if ok)
    total = len(checks)
    score = round(passed_checks / total, 4) if total else 1.0
    check_items = [
        {"name": name, "passed": bool(ok), "detail": str(msg), "blocking": name in BLOCKING_CHECKS}
        for name, ok, msg in checks
    ]
    failures = [{"check": name, "detail": msg} for name, ok, msg in checks if not ok]
    blocking_failures = [name for name, ok, _ in checks if not ok and name in BLOCKING_CHECKS]
    skip_suffix = f", {len(skipped)} skipped" if skipped else ""
    tier_label = "fast " if fast_only else ""
    return {
        "schema": "crsi.eval.v1", "score": score, "passed": passed_checks == total and not blocking_failures,
        "evaluator_type": "deterministic", "eval_role": "dev_signal", "checks": check_items,
        "blocking_failures": blocking_failures,
        "summary": f"{passed_checks}/{total} {tier_label}stack checks passed{skip_suffix} (score={score:.3f})",
        "passed_checks": passed_checks, "total_checks": total, "total": total,
        "skipped": skipped, "stacks": DETECTED_STACKS, "failures": failures,
    }


if __name__ == "__main__":
    print(json.dumps(run_checks(fast_only="--fast-only" in sys.argv[1:])))
'''


def _render_stack_eval_script(stacks: list[str]) -> str:
    return _STACK_EVAL_TEMPLATE.replace("__DETECTED_STACKS__", json.dumps(stacks))


def _ensure_gitignore(root: Path) -> None:
    gitignore = root / ".gitignore"
    existing = gitignore.read_text(encoding="utf-8").splitlines() if gitignore.exists() else []
    missing = [item for item in GITIGNORE_ENTRIES if item not in existing]
    if not missing:
        return
    if existing and existing[-1] != "":
        existing.append("")
    existing.append("# CRSI temporary state")
    existing.extend(missing)
    gitignore.write_text("\n".join(existing) + "\n", encoding="utf-8")


def _write_if_needed(path: Path, content: str, overwrite: bool) -> bool:
    if path.exists() and not overwrite:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return True


def _find_managed_span(text: str) -> tuple[int, int, str, str] | None:
    """Locate either the default `<!-- crsi:start -->` or `<!-- CRSI-SIM:START -->` managed block."""
    for start_marker, end_marker in (
        (MANAGED_START, MANAGED_END),
        (ALT_MANAGED_START, ALT_MANAGED_END),
    ):
        s_idx = text.find(start_marker)
        if s_idx != -1:
            e_idx = text.find(end_marker, s_idx + len(start_marker))
            if e_idx != -1:
                return (s_idx, e_idx + len(end_marker), start_marker, end_marker)
    return None


def _merge_managed_block(path: Path, body: str, overwrite: bool) -> str:
    """Create or non-destructively merge/update a CRSI managed block without wiping user prose or Learned Rules."""
    block = f"{MANAGED_START}\n{body.strip()}\n{MANAGED_END}\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(block, encoding="utf-8")
        return "created"

    existing = path.read_text(encoding="utf-8")
    span = _find_managed_span(existing)
    if span is not None:
        start_idx, end_after, start_marker, end_marker = span
        if end_after < len(existing) and existing[end_after] == "\n":
            end_after += 1
        replacement = f"{start_marker}\n{body.strip()}\n{end_marker}\n"
        updated = existing[:start_idx] + replacement + existing[end_after:]
        path.write_text(updated, encoding="utf-8")
        return "updated"

    # Never wipe existing user rules or promoted <!-- CRSI-LEARNED-RULES:START --> blocks even when overwrite=True.
    _ = overwrite
    prefix = existing.rstrip()
    merged = f"{prefix}\n\n{block}" if prefix else block
    path.write_text(merged, encoding="utf-8")
    return "merged"


def refresh_managed_rules(
    target_dir: str | Path,
    *,
    stacks: list[str] | None = None,
    eval_cmd: str | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Safely refresh CRSI-managed protocol blocks in IDE rule files, START_PROMPT.md, and .gitignore.

    Preserves `<!-- CRSI-LEARNED-RULES:START -->` blocks, custom user prose, custom START_PROMPT.md, and eval_suite/eval.py.
    """
    root = Path(target_dir).resolve()
    detected_stacks = stacks if stacks is not None else detect_stacks(root)
    resolved_eval_cmd = eval_cmd or recommend_eval_command(root, detected_stacks)
    rule_body = _render_rule_body(detected_stacks, resolved_eval_cmd)

    actions: dict[str, str] = {}
    merged_targets = (
        ("agents_md", root / "AGENTS.md"),
        ("copilot_instructions", root / ".github" / "copilot-instructions.md"),
    )
    for key, path in merged_targets:
        if not path.exists():
            continue
        existing = path.read_text(encoding="utf-8", errors="replace")
        span = _find_managed_span(existing)
        if span is not None:
            start_idx, end_after, start_marker, end_marker = span
            if end_after < len(existing) and existing[end_after] == "\n":
                end_after += 1
            replacement = f"{start_marker}\n{rule_body.strip()}\n{end_marker}\n"
            candidate = existing[:start_idx] + replacement + existing[end_after:]
            if candidate == existing:
                actions[key] = "unchanged"
            else:
                if not dry_run:
                    path.write_text(candidate, encoding="utf-8")
                actions[key] = "would_update" if dry_run else "updated"
        else:
            actions[key] = "preserved_unmanaged"

    standalone_targets = (
        ("rule", root / ".agents" / "rules" / "crsi-sim.md", ANTIGRAVITY_RULE_PREFIX + rule_body),
        ("cursor_rule", root / ".cursor" / "rules" / "crsi-sim.mdc", _render_cursor_rule(rule_body)),
    )
    for key, path, content in standalone_targets:
        if not path.exists():
            continue
        existing = path.read_text(encoding="utf-8", errors="replace")
        if existing == content:
            actions[key] = "unchanged"
        else:
            if not dry_run:
                path.write_text(content, encoding="utf-8")
            actions[key] = "would_update" if dry_run else "updated"

    gitignore_path = root / ".gitignore"
    before_gi = gitignore_path.read_text(encoding="utf-8") if gitignore_path.exists() else ""
    existing_lines = before_gi.splitlines() if before_gi else []
    missing_gi = [item for item in GITIGNORE_ENTRIES if item not in existing_lines]
    if missing_gi:
        if not dry_run:
            _ensure_gitignore(root)
        actions["gitignore"] = "would_update" if dry_run else "updated"
    else:
        actions["gitignore"] = "unchanged"

    return {
        "dry_run": bool(dry_run),
        "detected_stacks": detected_stacks,
        "recommended_eval_cmd": resolved_eval_cmd,
        "actions": actions,
    }


def _has_global_antigravity_rule(home_dir: str | Path | None = None) -> bool:
    base = resolve_home_dir(home_dir)
    rule_path = base / ".gemini" / "config" / "rules" / "crsi-sim-protocol.md"
    try:
        return rule_path.exists()
    except PermissionError:
        return False


def bootstrap_project(
    target_dir: str | Path,
    project_name: str | None = None,
    overwrite_templates: bool = False,
    stacks: list[str] | None = None,
    ide: str = "all",
    skip_local_rule_if_global: bool = False,
    home_dir: str | Path | None = None,
    gitignore_convo_log: bool = True,
) -> dict[str, Any]:
    """Initialize CRSI + SIM files inside any project directory with stack detection & IDE filtering."""
    if ide not in VALID_IDES:
        raise ValueError(f"Invalid ide '{ide}'. Must be one of: {', '.join(VALID_IDES)}")

    root = Path(target_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)

    detected_stacks = stacks if stacks is not None else detect_stacks(root)
    eval_cmd = recommend_eval_command(root, detected_stacks)
    rule_body = _render_rule_body(detected_stacks, eval_cmd)

    created: dict[str, Any] = {
        "ide": ide,
        "detected_stacks": detected_stacks,
        "recommended_eval_cmd": eval_cmd,
    }
    notes: list[str] = []

    resolved_name = project_name or root.name
    ledger_path = init_ledger(root, project_name=resolved_name, stacks=detected_stacks)
    created["sim_ledger"] = str(ledger_path)
    created["sim_markdown"] = str(root / "SIM_LEDGER.md")

    all_ide_targets = {
        "rule": (root / ".agents" / "rules" / "crsi-sim.md", ANTIGRAVITY_RULE_PREFIX + rule_body),
        "agents_md": (root / "AGENTS.md", rule_body),
        "copilot_instructions": (root / ".github" / "copilot-instructions.md", rule_body),
        "cursor_rule": (root / ".cursor" / "rules" / "crsi-sim.mdc", _render_cursor_rule(rule_body)),
        "start_prompt": (root / "START_PROMPT.md", _render_start_prompt(resolved_name, detected_stacks, eval_cmd)),
    }
    selected_keys = IDE_TARGET_KEYS[ide]
    global_rule_present = _has_global_antigravity_rule(home_dir)

    for key in selected_keys:
        path, content = all_ide_targets[key]
        if key == "rule" and global_rule_present:
            if skip_local_rule_if_global:
                created["skipped_local_rule"] = "global_rule_installed"
                continue
            notes.append(
                "Global Antigravity rule is already installed; pass --skip-local-rule-if-global to avoid duplicate rule loading."
            )
        if key in MERGED_KEYS:
            _merge_managed_block(path, content, overwrite_templates)
            created[key] = str(path)
        elif _write_if_needed(path, content, overwrite_templates):
            created[key] = str(path)

    eval_path = root / "eval_suite" / "eval.py"
    if _write_if_needed(eval_path, _render_stack_eval_script(detected_stacks), overwrite_templates):
        created["eval_template"] = str(eval_path)

    _ensure_gitignore(root)
    from crsi_kit.convo_store import scaffold_convo_log
    created["conversation_log"] = scaffold_convo_log(root, project_name=resolved_name, gitignore_convo_log=gitignore_convo_log)
    created["gitignore"] = str(root / ".gitignore")
    matching_lessons = query_global_lessons(stacks=detected_stacks, limit=5, home_dir=home_dir)
    if matching_lessons:
        created["matching_global_lessons"] = matching_lessons
    if notes:
        created["notes"] = notes
    emit_event(
        root,
        "read_diary",
        "project_initialized",
        f"Initialized CRSI ({ide}) for stacks: {', '.join(detected_stacks) or 'general'}",
        status="ok",
        data={"ide": ide, "stacks": detected_stacks, "eval_cmd": eval_cmd},
    )
    return created


def _resolve_pre_commit_hook_path(project_dir: Path) -> Path:
    git_bin = shutil.which("git")
    if not git_bin:
        raise RuntimeError("git executable not found on PATH; cannot manage Git hooks.")
    proc = subprocess.run(
        [git_bin, "rev-parse", "--git-path", "hooks/pre-commit"],
        cwd=str(project_dir),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=15,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"'{project_dir}' is not inside a Git repository.")
    raw = proc.stdout.strip()
    path = Path(raw)
    return path if path.is_absolute() else (project_dir / path).resolve()


def _render_hook_block(strict: bool = False) -> str:
    strict_flag = " --strict" if strict else ""
    return (
        f"{HOOK_START}\n"
        f"# CRSI + SIM pre-commit check (set CRSI_HOOK_STRICT=1 to block; bypass trivial typos with git commit --no-verify)\n"
        f"if command -v crsi-sim >/dev/null 2>&1; then\n"
        f"  crsi-sim log-check --staged{strict_flag} || exit 1\n"
        f"elif command -v python >/dev/null 2>&1; then\n"
        f"  python -m crsi_kit.sim_store log-check --staged{strict_flag} || exit 1\n"
        f"fi\n"
        f"{HOOK_END}\n"
    )


def install_git_hook(project_dir: str | Path, *, strict: bool = False) -> dict[str, Any]:
    """Install or update a backup-safe CRSI pre-commit hook without clobbering existing hooks."""
    root = Path(project_dir).resolve()
    hook_path = _resolve_pre_commit_hook_path(root)
    hook_path.parent.mkdir(parents=True, exist_ok=True)
    block = _render_hook_block(strict=strict)
    backup_path: Path | None = None

    if hook_path.exists():
        existing = hook_path.read_text(encoding="utf-8", errors="replace")
        if HOOK_START in existing and HOOK_END in existing:
            s_idx = existing.index(HOOK_START)
            e_idx = existing.index(HOOK_END) + len(HOOK_END)
            updated = existing[:s_idx].rstrip() + ("\n\n" if existing[:s_idx].strip() else "") + block + existing[e_idx:].lstrip("\n")
        else:
            backup_path = hook_path.with_name("pre-commit.crsi-backup")
            if not backup_path.exists():
                shutil.copy2(hook_path, backup_path)
            updated = existing.rstrip() + "\n\n" + block
    else:
        updated = "#!/bin/sh\n\n" + block

    hook_path.write_text(updated, encoding="utf-8", newline="\n")
    try:
        mode = hook_path.stat().st_mode
        hook_path.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    except OSError:
        pass
    return {
        "installed": True,
        "strict": bool(strict),
        "hook_path": str(hook_path),
        "backup_path": str(backup_path) if backup_path else None,
    }


def uninstall_git_hook(project_dir: str | Path) -> dict[str, Any]:
    """Remove only the managed CRSI block from .git/hooks/pre-commit, preserving any user hook."""
    root = Path(project_dir).resolve()
    hook_path = _resolve_pre_commit_hook_path(root)
    if not hook_path.exists():
        return {"removed": False, "hook_path": str(hook_path), "preserved_custom_hook": False}
    existing = hook_path.read_text(encoding="utf-8", errors="replace")
    if HOOK_START not in existing or HOOK_END not in existing:
        return {"removed": False, "hook_path": str(hook_path), "preserved_custom_hook": True}
    s_idx = existing.index(HOOK_START)
    e_idx = existing.index(HOOK_END) + len(HOOK_END)
    remaining = (existing[:s_idx].rstrip() + "\n" + existing[e_idx:].lstrip()).strip()
    if not remaining or remaining == "#!/bin/sh":
        hook_path.unlink(missing_ok=True)
        return {"removed": True, "hook_path": str(hook_path), "preserved_custom_hook": False}
    hook_path.write_text(remaining + "\n", encoding="utf-8", newline="\n")
    return {"removed": True, "hook_path": str(hook_path), "preserved_custom_hook": True}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Bootstrap CRSI + SIM into any project folder.")
    parser.add_argument("target_dir", help="Target project directory path")
    parser.add_argument("--name", default=None, help="Project name for sim_ledger.json")
    parser.add_argument("--stacks", nargs="*", default=None, help="Override detected stacks")
    parser.add_argument(
        "--ide",
        choices=VALID_IDES,
        default="all",
        help="Which IDE rule files to scaffold (default: all)",
    )
    parser.add_argument(
        "--skip-local-rule-if-global",
        action="store_true",
        help="Skip .agents/rules/crsi-sim.md if the global Antigravity rule is installed",
    )
    parser.add_argument("--overwrite-templates", action="store_true", help="Overwrite rule/eval templates")
    parser.add_argument("--hooks", action="store_true", help="Install optional CRSI pre-commit hook (warn-only by default)")
    parser.add_argument("--hooks-strict", action="store_true", help="Install CRSI pre-commit hook in strict blocking mode")
    parser.add_argument("--uninstall-hooks", action="store_true", help="Remove CRSI managed block from Git pre-commit hook")
    parser.add_argument("--gitignore-convo-log", action="store_true", help="Add CONVERSATION_LOG.md to .gitignore")
    parser.add_argument("--commit-convo-log", action="store_true", help="Keep CONVERSATION_LOG.md committable (do not gitignore)")
    args = parser.parse_args(argv)

    if args.uninstall_hooks:
        print(json.dumps(uninstall_git_hook(args.target_dir), indent=2))
        return 0

    from crsi_kit.convo_store import prompt_gitignore_convo_choice
    gi_convo = prompt_gitignore_convo_choice(args.gitignore_convo_log, args.commit_convo_log)
    result = bootstrap_project(
        args.target_dir,
        project_name=args.name,
        overwrite_templates=args.overwrite_templates,
        stacks=args.stacks,
        ide=args.ide,
        skip_local_rule_if_global=args.skip_local_rule_if_global,
        gitignore_convo_log=gi_convo,
    )
    if args.hooks or args.hooks_strict:
        result["git_hook"] = install_git_hook(args.target_dir, strict=args.hooks_strict)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
