"""Reusable CRSI guardrail evaluator for TypeScript/JS, Next.js/Vercel, Firebase, Supabase, and Convex repos."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
from typing import Any

from crsi_kit.stack_detector import detect_stacks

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
CLIENT_DIRS = ("src", "app", "pages", "components")
FIXTURE_DIRS = ("tests", "test", "fixtures", "mock", "mocks", "seed")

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

SECRET_PATTERNS = [
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z\-_]{30,}\b")),
    ("github_pat", re.compile(r"\bghp_[0-9A-Za-z]{20,}\b")),
    ("openai_key", re.compile(r"\bsk-[0-9A-Za-z]{20,}\b")),
    ("private_key_block", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
]

REAL_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@(?:gmail|yahoo|outlook|hotmail)\.com\b", re.IGNORECASE)
OPEN_FIRESTORE_RE = re.compile(r"allow\s+read\s*,\s*write\s*:\s*if\s+true\s*;")
DISABLED_RLS_RE = re.compile(r"disable\s+row\s+level\s+security", re.IGNORECASE)
BLOCKING_CHECKS = {
    "secret_leak_scan",
    "firestore_no_open_wildcard",
    "supabase_client_key_guard",
    "supabase_rls_guard",
    "vercel_no_plaintext_secrets",
}


def _iter_repo_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(
            d for d in dirnames
            if d not in SKIP_DIRS and not d.endswith(".egg-info")
        )
        base = Path(dirpath)
        for fname in sorted(filenames):
            files.append(base / fname)
    return files


def _is_public_firebase_web_key(path: Path, text: str, match: re.Match[str]) -> bool:
    """Firebase web client apiKey values are public identifiers by design."""
    prefix = text[max(0, match.start() - 60) : match.start()]
    if not API_KEY_ASSIGN_RE.search(prefix):
        return False
    if "firebase" in path.name.lower():
        return True
    return any(hint in text for hint in FIREBASE_CLIENT_HINTS)


def _check_json_config(root: Path, filename: str) -> tuple[str, bool, str] | None:
    path = root / filename
    if not path.exists():
        return None
    try:
        json.loads(path.read_text(encoding="utf-8"))
        return (f"json_{filename}", True, f"{filename} is valid JSON")
    except json.JSONDecodeError as exc:
        return (f"json_{filename}", False, f"{filename} invalid JSON: {exc}")


def _check_secret_leaks(root: Path, files: list[Path]) -> tuple[str, bool, str]:
    for path in files:
        if path.name.startswith(".env"):
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for label, pattern in SECRET_PATTERNS:
            for match in pattern.finditer(text):
                if label == "google_api_key" and _is_public_firebase_web_key(path, text, match):
                    continue
                rel = path.relative_to(root).as_posix()
                return ("secret_leak_scan", False, f"Potential {label} found in {rel}")
    return ("secret_leak_scan", True, "No hardcoded secrets found in source files")


def _check_env_gitignore(root: Path) -> tuple[str, bool, str] | None:
    env_files = [p for p in root.iterdir() if p.is_file() and p.name.startswith(".env") and p.name != ".env.example"]
    if not env_files:
        return None
    gitignore = root / ".gitignore"
    if not gitignore.exists():
        return ("env_gitignored", False, ".env file exists without .gitignore")
    lines = {line.strip() for line in gitignore.read_text(encoding="utf-8").splitlines()}
    if ".env" in lines or ".env*" in lines or ".env.*" in lines:
        return ("env_gitignored", True, ".env files are covered by .gitignore")
    return ("env_gitignored", False, ".env exists but is not listed in .gitignore")


def _check_pii_fixtures(root: Path, files: list[Path]) -> tuple[str, bool, str]:
    for path in files:
        rel_parts = {part.lower() for part in path.relative_to(root).parts}
        if not (rel_parts & set(FIXTURE_DIRS)):
            continue
        if path.suffix.lower() not in (".json", ".csv", ".ts", ".js", ".py"):
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        if REAL_EMAIL_RE.search(text):
            rel = path.relative_to(root).as_posix()
            return ("pii_fixture_hygiene", False, f"Real-looking consumer email found in fixture {rel}; use @example.com")
    return ("pii_fixture_hygiene", True, "Test fixtures use safe placeholder data")


def _check_firebase(root: Path) -> list[tuple[str, bool, str]]:
    checks: list[tuple[str, bool, str]] = []
    rules_path = root / "firestore.rules"
    if rules_path.exists():
        text = rules_path.read_text(encoding="utf-8")
        checks.append(("firestore_rules_version", "rules_version" in text, "firestore.rules declares rules_version"))
        no_open_rule = not OPEN_FIRESTORE_RE.search(text)
        checks.append(("firestore_no_open_wildcard", no_open_rule, "No wide-open 'allow read, write: if true;' rule"))
    return checks


def _check_supabase(root: Path, files: list[Path]) -> list[tuple[str, bool, str]]:
    checks: list[tuple[str, bool, str]] = []
    for path in files:
        rel = path.relative_to(root)
        if rel.parts and rel.parts[0].lower() in CLIENT_DIRS and path.suffix.lower() in (".ts", ".tsx", ".js", ".jsx"):
            text = path.read_text(encoding="utf-8", errors="ignore")
            if "SUPABASE_SERVICE_ROLE_KEY" in text:
                checks.append(("supabase_client_key_guard", False, f"Service role key referenced in client file {rel.as_posix()}"))
                break
    else:
        checks.append(("supabase_client_key_guard", True, "Client code does not reference SUPABASE_SERVICE_ROLE_KEY"))

    sql_files = [p for p in files if p.suffix.lower() == ".sql" and "supabase" in {part.lower() for part in p.parts}]
    if sql_files:
        bad_sql = [
            p.relative_to(root).as_posix()
            for p in sql_files
            if DISABLED_RLS_RE.search(p.read_text(encoding="utf-8", errors="ignore"))
            and "crsi-allow-rls-disable" not in p.read_text(encoding="utf-8", errors="ignore")
        ]
        checks.append(
            (
                "supabase_rls_guard",
                len(bad_sql) == 0,
                "No unapproved DISABLE ROW LEVEL SECURITY statements" if not bad_sql else f"RLS disabled in {', '.join(bad_sql)}",
            )
        )
    return checks


def _check_vercel(root: Path) -> list[tuple[str, bool, str]]:
    vercel_path = root / "vercel.json"
    if not vercel_path.exists():
        return []
    try:
        data = json.loads(vercel_path.read_text(encoding="utf-8"))
        env_block = data.get("env")
        has_inline_secret = isinstance(env_block, dict) and any(
            isinstance(v, str)
            and not v.startswith("@")
            and any(tok in str(k).upper() for tok in ("SECRET", "KEY", "TOKEN", "PASSWORD"))
            for k, v in env_block.items()
        )
        return [("vercel_no_plaintext_secrets", not has_inline_secret, "vercel.json env does not store plaintext secrets")]
    except json.JSONDecodeError:
        return []


def _run_tsc_check(root: Path) -> tuple[str, bool | None, str]:
    tsc_bin = root / "node_modules" / ".bin" / "tsc"
    if not tsc_bin.exists() and not (root / "node_modules" / ".bin" / "tsc.cmd").exists():
        return ("typescript_tsc", None, "Local tsc binary not installed (skipped)")
    env = os.environ.copy()
    env["CI"] = "true"
    proc = subprocess.run(
        ["npx", "--no-install", "tsc", "--noEmit"],
        cwd=str(root),
        shell=True,
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
    )
    ok = proc.returncode == 0
    detail = "tsc --noEmit passed" if ok else (proc.stderr.strip() or proc.stdout.strip() or "tsc failed")
    return ("typescript_tsc", ok, detail)


def evaluate_project(
    project_dir: str | Path,
    run_tsc: bool = False,
) -> dict[str, Any]:
    """Run stack-aware full-stack web guardrails on project_dir."""
    root = Path(project_dir).resolve()
    stacks = detect_stacks(root)
    files = _iter_repo_files(root)

    checks: list[tuple[str, bool, str]] = [
        _check_secret_leaks(root, files),
        _check_pii_fixtures(root, files),
    ]
    skipped: list[dict[str, str]] = []

    env_check = _check_env_gitignore(root)
    if env_check:
        checks.append(env_check)

    for cfg_name in ("package.json", "tsconfig.json", "vercel.json", "firebase.json", "convex.json"):
        cfg_check = _check_json_config(root, cfg_name)
        if cfg_check:
            checks.append(cfg_check)

    if "firebase" in stacks:
        checks.extend(_check_firebase(root))
    if "supabase" in stacks:
        checks.extend(_check_supabase(root, files))
    if "vercel" in stacks:
        checks.extend(_check_vercel(root))
    if "convex" in stacks:
        checks.append(("convex_dir_present", (root / "convex").is_dir(), "convex/ directory present"))
    if run_tsc and "typescript" in stacks:
        name, ok, detail = _run_tsc_check(root)
        if ok is None:
            skipped.append({"check": name, "detail": detail})
        else:
            checks.append((name, ok, detail))

    passed = sum(1 for _, ok, _ in checks if ok)
    total = len(checks)
    score = round(passed / total, 4) if total else 1.0
    failures = [{"check": name, "detail": msg} for name, ok, msg in checks if not ok]
    blocking_failures = [name for name, ok, _ in checks if not ok and name in BLOCKING_CHECKS]
    return {
        "score": score,
        "passed": passed,
        "total": total,
        "skipped": skipped,
        "stacks": stacks,
        "summary": f"{passed}/{total} fullstack checks passed (score={score:.3f})",
        "failures": failures,
        "blocking_failures": blocking_failures,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run full-stack web guardrail checks.")
    parser.add_argument("--project-dir", default=".", help="Target repository directory")
    parser.add_argument("--run-tsc", action="store_true", help="Run local tsc --noEmit if installed")
    args = parser.parse_args(argv)

    result = evaluate_project(args.project_dir, run_tsc=args.run_tsc)
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
