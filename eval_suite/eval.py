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
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import py_compile
import subprocess
import sys
import time


REPO_ROOT = Path(__file__).resolve().parent.parent

DEFAULT_NEW_MODULE_LINE_CAP = 500
LEGACY_MODULE_LINE_CAPS: dict[str, int] = {
    "loop_runner.py": 2493,
    "sim_store.py": 1278,
    "memory_index.py": 2058,
    "rule_store.py": 1612,
    "status.py": 1429,
    "gist_store.py": 1301,
    "git_isolation.py": 1290,
    "init_project.py": 811,
    "ui_server.py": 804,
    "controller_store.py": 732,
    "workspace_sync.py": 622,
    "risk_advisor.py": 620,
}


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


def _run_module_size_ratchet(root: Path) -> tuple[bool, str]:
    """Prevent spaghetti growth: new crsi_kit modules <= 500 lines; legacy modules cannot exceed current caps."""
    pkg_dir = root / "crsi_kit"
    if not pkg_dir.is_dir():
        return True, "no crsi_kit/ directory found"
    py_files = sorted(pkg_dir.rglob("*.py"))
    violations: list[str] = []
    for py_file in py_files:
        rel = py_file.relative_to(pkg_dir).as_posix()
        cap = LEGACY_MODULE_LINE_CAPS.get(rel, DEFAULT_NEW_MODULE_LINE_CAP)
        line_count = len(py_file.read_text(encoding="utf-8", errors="replace").splitlines())
        if line_count > cap:
            violations.append(f"{rel} ({line_count} > {cap} lines)")
    if violations:
        return False, "module size cap exceeded: " + ", ".join(violations[:5])
    return True, f"{len(py_files)} module(s) within size caps (new cap={DEFAULT_NEW_MODULE_LINE_CAP})"


def format_verification_card(result: dict[str, object]) -> str:
    """Render a concise 5-line human-readable verification card."""
    raw_passed = result.get("passed_checks")
    if raw_passed is None:
        raw_passed = result.get("passed")
    total = int(result.get("total_checks") or result.get("total") or 0)
    passed = (total if raw_passed else 0) if isinstance(raw_passed, bool) else int(raw_passed or 0)
    score = float(result.get("score") or 0.0)
    mode = str(result.get("mode") or "unknown")
    blocking = list(result.get("blocking_failures") or [])
    failures = list(result.get("failures") or [])
    verdict = "PASS" if (passed == total and not blocking) else "FAIL"
    checks_summary = ", ".join(
        f"{c['name']}={'OK' if c['passed'] else 'FAIL'}"
        for c in (result.get("checks") or [])
        if isinstance(c, dict)
    ) or f"{passed}/{total}"
    return "\n".join(
        [
            f"VERDICT: {verdict} ({passed}/{total} checks, score={score:.3f})",
            f"Mode: {mode}",
            f"Checks: {checks_summary}",
            f"Blocking: {', '.join(str(b) for b in blocking) if blocking else 'none'}",
            f"Failures: {'; '.join(str(f) for f in failures[:3]) if failures else 'none'}",
        ]
    )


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


def _default_workers() -> int:
    return min(6, max(1, os.cpu_count() or 1))


def _run_unit_tests_parallel(
    root: Path,
    env: dict[str, str],
    timeout: int,
    workers: int,
) -> tuple[bool, str]:
    """Run discovered tests/test_*.py modules in isolated child processes."""
    tests_dir = root / "tests"
    test_files = sorted(tests_dir.glob("test_*.py"))
    if not test_files or workers <= 1 or len(test_files) <= 1:
        return _run_subprocess(
            [sys.executable, "-m", "unittest", "discover", "-s", "tests"],
            root,
            env,
            timeout=timeout,
        )

    t0 = time.perf_counter()
    actual_workers = min(workers, len(test_files))

    def _run_one(tf: Path) -> tuple[str, bool, str]:
        ok, detail = _run_subprocess(
            [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", tf.name],
            root,
            env,
            timeout=timeout,
        )
        return tf.name, ok, detail

    with ThreadPoolExecutor(max_workers=actual_workers) as pool:
        results = list(pool.map(_run_one, test_files))

    elapsed = time.perf_counter() - t0
    failed = [(name, detail) for name, ok, detail in results if not ok]
    if not failed:
        return True, f"passed {len(test_files)} modules in {elapsed:.1f}s (workers={actual_workers})"
    summary = "; ".join(f"{name}: {detail}" for name, detail in failed[:3])
    return False, f"{len(failed)}/{len(test_files)} module(s) failed ({elapsed:.1f}s): {summary[:300]}"


def run_self_eval(
    root: Path = REPO_ROOT,
    *,
    fast_only: bool = False,
    skip_readiness: bool = False,
    timeout: int = 240,
    workers: int | None = None,
) -> dict[str, object]:
    root = Path(root).resolve()
    env = _isolated_env(root)
    effective_workers = max(1, int(workers)) if workers is not None else _default_workers()
    checks: list[dict[str, object]] = []
    failures: list[str] = []
    blocking_failures: list[str] = []

    def _record(name: str, ok: bool, detail: str, *, blocking: bool = False) -> None:
        checks.append({"name": name, "passed": bool(ok), "detail": str(detail), "blocking": bool(blocking)})
        if not ok:
            failures.append(f"{name}: {detail}")
            if blocking:
                blocking_failures.append(f"{name}_failed")

    ok, detail = _run_py_compile(root)
    _record("py_compile", ok, detail)

    ok, detail = _run_module_size_ratchet(root)
    _record("module_size_ratchet", ok, detail)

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
        has_tests = tests_dir.is_dir()
        readiness_script = root / "examples" / "readiness_sim" / "run_readiness_sim.py"
        run_readiness = not skip_readiness and readiness_script.is_file()

        if has_tests and run_readiness and effective_workers > 1:
            unit_workers = max(1, effective_workers - 1)
            with ThreadPoolExecutor(max_workers=2) as stage_pool:
                fut_units = stage_pool.submit(_run_unit_tests_parallel, root, env, timeout, unit_workers)
                fut_ready = stage_pool.submit(
                    _run_subprocess,
                    [sys.executable, str(readiness_script)],
                    root,
                    env,
                    timeout,
                )
                u_ok, u_detail = fut_units.result()
                r_ok, r_detail = fut_ready.result()
            _record("unit_tests", u_ok, u_detail)
            _record("readiness_sim", r_ok, r_detail)
        else:
            if has_tests:
                ok, detail = _run_unit_tests_parallel(root, env, timeout, effective_workers)
                _record("unit_tests", ok, detail)
            if run_readiness:
                ok, detail = _run_subprocess(
                    [sys.executable, str(readiness_script)],
                    root,
                    env,
                    timeout=timeout,
                )
                _record("readiness_sim", ok, detail)

    passed_checks = sum(1 for c in checks if c["passed"])
    total = len(checks)
    score = round(passed_checks / total, 4) if total else 1.0
    all_passed = passed_checks == total and not blocking_failures
    mode = "fast-only" if fast_only else ("unit-only" if skip_readiness else "full")
    return {
        "schema": "crsi.eval.v1",
        "score": score,
        "passed": all_passed,
        "evaluator_type": "deterministic",
        "eval_role": "dev_signal",
        "checks": checks,
        "blocking_failures": blocking_failures,
        "summary": f"{passed_checks}/{total} self-eval ({mode}) checks passed (score={score:.3f})",
        "passed_checks": passed_checks,
        "total_checks": total,
        "total": total,
        "mode": mode,
        "failures": failures,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Native CRSI self-evaluator for Learning_RSI.")
    parser.add_argument("--fast-only", action="store_true", help="Run Tier 1 checks only (py_compile + privacy hygiene)")
    parser.add_argument("--skip-readiness", action="store_true", help="Run unit tests without readiness_sim")
    parser.add_argument("--timeout", type=int, default=240, help="Per-check subprocess timeout in seconds")
    parser.add_argument("--workers", type=int, default=None, help="Parallel worker count for unit tests (1 = serial)")
    parser.add_argument("--card", action="store_true", help="Print a concise 5-line human verification card instead of JSON")
    args = parser.parse_args(argv)

    result = run_self_eval(
        REPO_ROOT,
        fast_only=args.fast_only,
        skip_readiness=args.skip_readiness,
        timeout=args.timeout,
        workers=args.workers,
    )
    if args.card:
        print(format_verification_card(result))
    else:
        print(json.dumps(result, ensure_ascii=False))
    return 0 if result["passed"] is True and not result["blocking_failures"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
