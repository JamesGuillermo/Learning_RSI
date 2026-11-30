"""Native CRSI self-evaluator for Learning_RSI / crsi-kit.

Supports:
  - Tier 1 fast pre-flight: `python eval_suite/eval.py --fast-only`
      Runs py_compile across crsi_kit/*.py + tests/test_hygiene.py.
  - Full Tier 2 evaluation: `python eval_suite/eval.py`
      Runs py_compile + tests/test_hygiene.py (hard blocking_failures gate) +
      full unit test suite + automated readiness simulation.

Always prepends the repository/worktree root to PYTHONPATH for all child
subprocesses so `crsi-run worktree evaluate` tests the isolated worktree's
code instead of the main workspace's editable install.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import py_compile
import subprocess
import sys
import time


REPO_ROOT = Path(__file__).resolve().parent.parent


def _isolated_env(root: Path) -> dict[str, str]:
    env = os.environ.copy()
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = str(root) + (os.pathsep + existing if existing else "")
    env["CI"] = "true"
    return env


def _run_py_compile(root: Path) -> tuple[bool, str]:
    targets: list[Path] = []
    pkg_dir = root / "crsi_kit"
    if pkg_dir.is_dir():
        targets.extend(sorted(pkg_dir.rglob("*.py")))
    eval_dir = root / "eval_suite"
    if eval_dir.is_dir():
        targets.extend(sorted(eval_dir.glob("*.py")))
    if not targets:
        return True, "no Python modules found to compile"
    errors: list[str] = []
    for py_file in targets:
        try:
            py_compile.compile(str(py_file), doraise=True)
        except py_compile.PyCompileError as exc:
            errors.append(f"{py_file.relative_to(root).as_posix()}: {exc.msg}")
    if errors:
        return False, "; ".join(errors[:5])
    return True, f"compiled {len(targets)} Python file(s) cleanly"


def _run_subprocess(cmd: list[str], root: Path, env: dict[str, str], timeout: int) -> tuple[bool, str]:
    t0 = time.perf_counter()
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(root),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return False, f"timed out after {timeout}s"
    elapsed = time.perf_counter() - t0
    if proc.returncode == 0:
        return True, f"passed in {elapsed:.1f}s"
    tail = (proc.stderr or proc.stdout or "").strip().splitlines()
    snippet = " | ".join(tail[-3:]) if tail else f"exit={proc.returncode}"
    return False, f"exit={proc.returncode} ({elapsed:.1f}s): {snippet[:260]}"


def run_self_eval(
    root: Path = REPO_ROOT,
    *,
    fast_only: bool = False,
    skip_readiness: bool = False,
    timeout: int = 240,
) -> dict[str, object]:
    root = Path(root).resolve()
    env = _isolated_env(root)
    checks: list[dict[str, object]] = []
    failures: list[str] = []
    blocking_failures: list[str] = []

    def _record(name: str, ok: bool, detail: str, *, blocking: bool = False) -> None:
        checks.append({"name": name, "passed": ok, "detail": detail})
        if not ok:
            failures.append(f"{name}: {detail}")
            if blocking:
                blocking_failures.append(f"{name}_failed")

    ok, detail = _run_py_compile(root)
    _record("py_compile", ok, detail)

    hygiene_file = root / "tests" / "test_hygiene.py"
    if hygiene_file.is_file():
        ok, detail = _run_subprocess(
            [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_hygiene.py"],
            root,
            env,
            timeout=min(timeout, 60),
        )
        _record("privacy_hygiene", ok, detail, blocking=True)

    if not fast_only:
        tests_dir = root / "tests"
        if tests_dir.is_dir():
            ok, detail = _run_subprocess(
                [sys.executable, "-m", "unittest", "discover", "-s", "tests"],
                root,
                env,
                timeout=timeout,
            )
            _record("unit_tests", ok, detail)

        readiness_script = root / "examples" / "readiness_sim" / "run_readiness_sim.py"
        if not skip_readiness and readiness_script.is_file():
            ok, detail = _run_subprocess(
                [sys.executable, str(readiness_script)],
                root,
                env,
                timeout=timeout,
            )
            _record("readiness_sim", ok, detail)

    passed = sum(1 for c in checks if c["passed"])
    total = len(checks)
    score = round(passed / total, 4) if total else 1.0
    mode = "fast-only" if fast_only else ("unit-only" if skip_readiness else "full")
    return {
        "score": score,
        "passed": passed,
        "total": total,
        "mode": mode,
        "checks": checks,
        "failures": failures,
        "blocking_failures": blocking_failures,
        "summary": f"{passed}/{total} self-eval ({mode}) checks passed (score={score:.3f})",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Native CRSI self-evaluator for Learning_RSI.")
    parser.add_argument("--fast-only", action="store_true", help="Run Tier 1 checks only (py_compile + privacy hygiene)")
    parser.add_argument("--skip-readiness", action="store_true", help="Run unit tests without readiness_sim")
    parser.add_argument("--timeout", type=int, default=240, help="Per-check subprocess timeout in seconds")
    args = parser.parse_args(argv)

    result = run_self_eval(
        REPO_ROOT,
        fast_only=args.fast_only,
        skip_readiness=args.skip_readiness,
        timeout=args.timeout,
    )
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["passed"] == result["total"] and not result["blocking_failures"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
