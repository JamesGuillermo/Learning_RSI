"""Proposer -> Evaluator -> Selector loop runner with snapshot/auto-revert safety."""

from __future__ import annotations

import argparse
import ast
from dataclasses import dataclass, field
from datetime import datetime
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shlex
import shutil
import signal
import subprocess
import tempfile
import time
from typing import Any, Callable

from crsi_kit.eval_cache import (
    EVAL_CACHE_SIDE_FILES,
    cache_stats,
    clear_eval_cache,
    compute_eval_cache_key,
    get_cached_eval,
    put_cached_eval,
)
from crsi_kit.events import EVENTS_FILENAME, compute_snapshot_diffs, emit_event
from crsi_kit.sim_store import (
    LEDGER_LOCK_FILENAME,
    append_entry,
    atomic_write_text,
    check_duplicate_rejection,
    init_ledger,
    record_global_lesson,
    sanitize_text,
)

STATE_FILENAME = ".crsi_state.json"
BACKUP_DIRNAME = ".crsi_backups"
VALID_GATES = ("auto", "improve", "no-regress")
DEFAULT_TIMEOUT_SECONDS = 300
DEFAULT_FAST_TIMEOUT_SECONDS = 30
MANIFEST_SKIP_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "__pycache__",
    ".next",
    ".vercel",
    "dist",
    "build",
    BACKUP_DIRNAME,
    ".crsi_worktrees",
    ".crsi_sync",
    ".crsi_local",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".turbo",
    ".cache",
    "coverage",
}
MANIFEST_SKIP_FILES = {
    STATE_FILENAME,
    ".crsi_worktree_state.json",
    ".crsi_worktree_owner.json",
    EVENTS_FILENAME,
    LEDGER_LOCK_FILENAME,
    *EVAL_CACHE_SIDE_FILES,
    ".crsi_index.sqlite",
    ".crsi_index.lock",
    ".crsi_index.sqlite-wal",
    ".crsi_index.sqlite-shm",
    ".crsi_index.sqlite-journal",
    "sim_ledger.json",
    "SIM_LEDGER.md",
}
MANIFEST_HASH_MAX_BYTES = 20 * 1024 * 1024  # 20 MB streaming SHA-256 cap for manifest hashing


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


@dataclass
class EvalResult:
    """Normalized result parsed from an evaluator command."""

    score: float
    exit_code: int
    summary: str
    stdout: str
    stderr: str
    blocking_failures: list[str] = field(default_factory=list)
    failure_signatures: list[str] = field(default_factory=list)
    duration_ms: int | None = None


def _normalize_blocking_failures(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    for item in raw:
        if isinstance(item, dict):
            label = str(item.get("check") or item.get("name") or item.get("id") or item).strip()
        else:
            label = str(item).strip()
        label = sanitize_text(label).replace("\n", " ").strip()
        if label and label not in out:
            out.append(label)
    return out


def _extract_failure_signatures(
    payload: dict[str, Any] | None,
    stdout: str,
    stderr: str,
    exit_code: int,
    blocking: list[str],
) -> list[str]:
    sigs: list[str] = []
    for item in blocking:
        if item not in sigs:
            sigs.append(item)
    if isinstance(payload, dict):
        for item in _normalize_blocking_failures(payload.get("failures")):
            if item not in sigs:
                sigs.append(item)
    if exit_code != 0 and not sigs:
        source = stderr.strip() or stdout.strip()
        lines = [ln.strip() for ln in source.splitlines() if ln.strip()]
        if lines:
            tail = sanitize_text(lines[-1])
            if len(tail) > 100:
                tail = tail[:99] + "…"
            if tail:
                sigs.append(tail)
        else:
            sigs.append(f"exit_code={exit_code}")
    return sigs[:20]


def _build_json_eval_result(
    payload: Any,
    stdout: str,
    stderr: str,
    exit_code: int,
) -> EvalResult | None:
    if not isinstance(payload, dict) or "score" not in payload:
        return None
    raw_score = payload["score"]
    blocking = _normalize_blocking_failures(payload.get("blocking_failures"))
    if isinstance(raw_score, bool) or not isinstance(raw_score, (int, float)):
        all_blocking = blocking + (["invalid_score"] if "invalid_score" not in blocking else [])
        return EvalResult(
            0.0,
            exit_code,
            f"Invalid evaluator score ({raw_score!r}); expected finite float in [0.0, 1.0]",
            stdout,
            stderr,
            blocking_failures=all_blocking,
            failure_signatures=_extract_failure_signatures(payload, stdout, stderr, exit_code, all_blocking),
        )
    score = float(raw_score)
    if not math.isfinite(score) or score < 0.0 or score > 1.0:
        all_blocking = blocking + (["invalid_score"] if "invalid_score" not in blocking else [])
        return EvalResult(
            0.0,
            exit_code,
            f"Invalid evaluator score ({raw_score!r}); expected finite float in [0.0, 1.0]",
            stdout,
            stderr,
            blocking_failures=all_blocking,
            failure_signatures=_extract_failure_signatures(payload, stdout, stderr, exit_code, all_blocking),
        )
    passed = payload.get("passed")
    total = payload.get("total")
    default_summary = (
        f"{passed}/{total} passed (score={score:.3f})"
        if passed is not None and total is not None
        else f"score={score:.3f}"
    )
    summary = str(payload.get("summary") or default_summary)
    failure_sigs = _extract_failure_signatures(payload, stdout, stderr, exit_code, blocking)
    return EvalResult(
        score,
        exit_code,
        summary,
        stdout,
        stderr,
        blocking_failures=blocking,
        failure_signatures=failure_sigs,
    )


def parse_eval_output(stdout: str, stderr: str, exit_code: int) -> EvalResult:
    """Extract numeric score, summary, and optional blocking_failures from evaluator output.

    Supports:
    1. A complete JSON object (single-line or pretty-printed multiline) containing `"score"`.
    2. A trailing single-line or multiline JSON object in stdout.
    3. A `CRSI_SCORE=<float>` marker anywhere in stdout.
    4. Fallback: `1.0` if `exit_code == 0` else `0.0`.
    """
    stripped = stdout.strip()
    if stripped.startswith("{") and stripped.endswith("}"):
        try:
            payload = json.loads(stripped)
            parsed = _build_json_eval_result(payload, stdout, stderr, exit_code)
            if parsed is not None:
                return parsed
        except json.JSONDecodeError:
            pass

    raw_lines = stdout.splitlines()
    lines = [line.strip() for line in raw_lines if line.strip()]
    for line in reversed(lines):
        if line.startswith("{") and line.endswith("}"):
            try:
                payload = json.loads(line)
                parsed = _build_json_eval_result(payload, stdout, stderr, exit_code)
                if parsed is not None:
                    return parsed
            except json.JSONDecodeError:
                pass

    # Support log text followed by a pretty-printed multiline JSON object at the end
    if stripped.endswith("}"):
        for idx in range(len(raw_lines) - 1, -1, -1):
            if raw_lines[idx].lstrip().startswith("{"):
                chunk = "\n".join(raw_lines[idx:]).strip()
                try:
                    payload = json.loads(chunk)
                    parsed = _build_json_eval_result(payload, stdout, stderr, exit_code)
                    if parsed is not None:
                        return parsed
                except json.JSONDecodeError:
                    continue

    marker = re.search(
        r"CRSI_SCORE\s*=\s*([+-]?(?:[0-9]+(?:\.[0-9]+)?|nan|inf(?:inity)?))",
        stdout,
        re.IGNORECASE,
    )
    if marker:
        raw_val = marker.group(1)
        score = float(raw_val)
        if not math.isfinite(score) or score < 0.0 or score > 1.0:
            return EvalResult(
                0.0,
                exit_code,
                f"Invalid CRSI_SCORE ({raw_val}); expected finite float in [0.0, 1.0]",
                stdout,
                stderr,
                blocking_failures=["invalid_score"],
                failure_signatures=["invalid_score"],
            )
        sigs = _extract_failure_signatures(None, stdout, stderr, exit_code, [])
        return EvalResult(score, exit_code, f"CRSI_SCORE={score:.3f}", stdout, stderr, failure_signatures=sigs)

    fallback = 1.0 if exit_code == 0 else 0.0
    summary = f"exit_code={exit_code} (score={fallback:.3f})"
    sigs = _extract_failure_signatures(None, stdout, stderr, exit_code, [])
    return EvalResult(fallback, exit_code, summary, stdout, stderr, failure_signatures=sigs)


def _coerce_text(value: str | bytes | None) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value


def _create_win_job() -> Any:
    """Create a Win32 Job Object so timeouts terminate shell=True child trees cleanly."""
    if os.name != "nt":
        return None
    try:
        import ctypes

        k32 = ctypes.windll.kernel32
        k32.CreateJobObjectW.restype = ctypes.c_void_p
        return k32.CreateJobObjectW(None, None)
    except Exception:  # noqa: BLE001
        return None


def _assign_win_job(job: Any, proc: subprocess.Popen[Any]) -> bool:
    if not job or os.name != "nt":
        return False
    try:
        import ctypes

        k32 = ctypes.windll.kernel32
        k32.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        return bool(k32.AssignProcessToJobObject(job, int(proc._handle)))  # noqa: SLF001
    except Exception:  # noqa: BLE001
        return False


def _close_win_job(job: Any) -> None:
    if not job or os.name != "nt":
        return
    try:
        import ctypes

        k32 = ctypes.windll.kernel32
        k32.CloseHandle.argtypes = [ctypes.c_void_p]
        k32.CloseHandle(job)
    except Exception:  # noqa: BLE001
        pass


def _terminate_process_tree(proc: subprocess.Popen[Any], win_job: Any = None, job_assigned: bool = False) -> None:
    """Terminate a timed-out evaluator and its entire child process tree cleanly."""
    if os.name == "nt":
        if win_job and job_assigned:
            try:
                import ctypes

                k32 = ctypes.windll.kernel32
                k32.TerminateJobObject.argtypes = [ctypes.c_void_p, ctypes.c_uint]
                k32.TerminateJobObject(win_job, 124)
            except Exception:  # noqa: BLE001
                pass
        try:
            proc.kill()
        except OSError:
            pass
    else:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except OSError:
            try:
                proc.kill()
            except OSError:
                pass


def run_evaluator(
    eval_cmd: str,
    cwd: str | Path,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> EvalResult:
    """Execute the evaluator command in cwd with CI=true and process-tree timeout protection."""
    env = os.environ.copy()
    env["CI"] = "true"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    popen_kwargs: dict[str, Any] = {}
    if os.name != "nt":
        popen_kwargs["start_new_session"] = True

    win_job = _create_win_job()
    t0 = time.perf_counter()
    try:
        with tempfile.TemporaryFile(mode="w+b") as out_f, tempfile.TemporaryFile(mode="w+b") as err_f:
            proc = subprocess.Popen(
                eval_cmd,
                cwd=str(cwd),
                shell=True,
                stdout=out_f,
                stderr=err_f,
                env=env,
                **popen_kwargs,
            )
            job_assigned = _assign_win_job(win_job, proc)
            timed_out = False
            try:
                proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                timed_out = True
                _terminate_process_tree(proc, win_job=win_job, job_assigned=job_assigned)
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    pass

            out_f.seek(0)
            err_f.seek(0)
            stdout = out_f.read().decode("utf-8", errors="replace")
            stderr = err_f.read().decode("utf-8", errors="replace")
    finally:
        _close_win_job(win_job)

    duration_ms = max(0, int(round((time.perf_counter() - t0) * 1000)))
    if timed_out:
        return EvalResult(
            score=0.0,
            exit_code=124,
            summary=f"Evaluator timed out after {timeout}s",
            stdout=stdout,
            stderr=stderr,
            failure_signatures=["evaluator_timeout"],
            duration_ms=duration_ms,
        )
    parsed = parse_eval_output(stdout, stderr, proc.returncode)
    parsed.duration_ms = duration_ms
    return parsed


def _parse_cache_extra_inputs(raw_items: list[str] | None) -> dict[str, str]:
    """Parse repeatable KEY=VALUE pairs passed via --cache-extra-input."""
    parsed: dict[str, str] = {}
    for raw in raw_items or []:
        text = str(raw).strip()
        if not text:
            continue
        if "=" not in text:
            raise ValueError(f"Invalid --cache-extra-input '{raw}': expected KEY=VALUE format.")
        key, val = text.split("=", 1)
        clean_k = key.strip()
        if not clean_k:
            raise ValueError(f"Invalid --cache-extra-input '{raw}': key cannot be empty.")
        parsed[clean_k] = val.strip()
    return parsed


def _build_cache_extra_inputs(eval_cmd: str, user_extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """Combine user-declared cache inputs with runner runtime fingerprints (e.g., node --version)."""
    merged: dict[str, Any] = dict(user_extra or {})
    tokens = _tokenize_eval_cmd(eval_cmd)
    if "node" in _detect_eval_runners(tokens) and "node_version" not in merged:
        node_bin = shutil.which("node")
        if node_bin:
            try:
                proc = subprocess.run(
                    [node_bin, "--version"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=3,
                )
                if proc.returncode == 0 and proc.stdout.strip():
                    merged["node_version"] = proc.stdout.strip().splitlines()[0]
            except (OSError, subprocess.SubprocessError):
                pass
    return merged


def _resolve_default_eval_commands(
    project_root: Path,
    eval_cmd: str | None,
    fast_eval_cmd: str | None,
) -> tuple[str, str | None]:
    """Resolve optional --eval-cmd / --fast-eval-cmd from [tool.crsi] or stack recommendation."""
    from crsi_kit.stack_detector import load_project_eval_config, recommend_eval_command

    cfg = load_project_eval_config(project_root)
    resolved_eval = str(eval_cmd).strip() if eval_cmd and str(eval_cmd).strip() else ""
    if not resolved_eval:
        resolved_eval = cfg.get("eval_cmd") or recommend_eval_command(project_root)
    resolved_fast = str(fast_eval_cmd).strip() if fast_eval_cmd and str(fast_eval_cmd).strip() else None
    if resolved_fast is None and not (eval_cmd and str(eval_cmd).strip()):
        resolved_fast = cfg.get("fast_eval_cmd")
    return resolved_eval, resolved_fast


def _run_evaluator_with_cache(
    project_root: Path,
    eval_cmd: str,
    timeout: int,
    manifest: dict[str, Any],
    evaluator_hashes: dict[str, str],
    use_cache: bool,
    extra_inputs: dict[str, Any] | None = None,
) -> tuple[EvalResult, bool]:
    """Run eval_cmd or return a content-hashed cached EvalResult when use_cache=True."""
    if not use_cache:
        return run_evaluator(eval_cmd, project_root, timeout=timeout), False

    eff_extra = _build_cache_extra_inputs(eval_cmd, extra_inputs)
    cache_key = compute_eval_cache_key(eval_cmd, manifest, evaluator_hashes, extra_inputs=eff_extra or None)
    cached = get_cached_eval(project_root, cache_key)
    if cached is not None:
        return (
            EvalResult(
                score=float(cached["score"]),
                exit_code=int(cached["exit_code"]),
                summary=str(cached["summary"]),
                stdout=str(cached.get("stdout", "")),
                stderr=str(cached.get("stderr", "")),
                blocking_failures=list(cached.get("blocking_failures") or []),
                failure_signatures=list(cached.get("failure_signatures") or []),
                duration_ms=0,
            ),
            True,
        )

    res = run_evaluator(eval_cmd, project_root, timeout=timeout)
    put_cached_eval(
        project_root,
        cache_key,
        eval_cmd=eval_cmd,
        score=res.score,
        exit_code=res.exit_code,
        summary=res.summary,
        stdout=res.stdout,
        stderr=res.stderr,
        blocking_failures=res.blocking_failures,
        failure_signatures=res.failure_signatures,
        duration_ms=res.duration_ms,
    )
    return res, False


_EVAL_SCRIPT_EXTS = {".py", ".js", ".mjs", ".cjs", ".ts", ".sh", ".ps1", ".json"}
_TEST_FILE_RE = re.compile(
    r"^(?:test_.*\.py|.*_test\.py|.*\.(?:test|spec)\.(?:js|jsx|ts|tsx|mjs|cjs))$",
    re.IGNORECASE,
)
_NODE_RUNNER_TOKENS = {"npm", "pnpm", "yarn", "bun", "npx", "jest", "vitest", "mocha"}
_NODE_CONFIG_FILES = (
    "package.json",
    "tsconfig.json",
    "vitest.config.ts",
    "vitest.config.js",
    "vitest.config.mjs",
    "jest.config.js",
    "jest.config.ts",
    "jest.config.cjs",
    "jest.config.mjs",
    "jest.config.json",
)
_PYTEST_CONFIG_FILES = ("pytest.ini", "pyproject.toml", "setup.cfg", "tox.ini")
_MAKE_FILES = ("Makefile", "makefile", "GNUmakefile")


def _tokenize_eval_cmd(eval_cmd: str) -> list[str]:
    try:
        return shlex.split(eval_cmd, posix=(os.name != "nt"))
    except ValueError:
        return eval_cmd.split()


def _detect_eval_runners(tokens: list[str]) -> set[str]:
    lowered = [Path(t.strip().strip("\"'")).name.lower() for t in tokens if t.strip()]
    joined = " ".join(t.strip().strip("\"'").lower() for t in tokens)
    runners: set[str] = set()
    if any(tok in _NODE_RUNNER_TOKENS or tok.rstrip(".cmd").rstrip(".exe") in _NODE_RUNNER_TOKENS for tok in lowered):
        runners.add("node")
    if "pytest" in lowered or "pytest" in joined:
        runners.add("pytest")
    if "unittest" in lowered or "unittest" in joined:
        runners.add("unittest")
    if any(tok in ("make", "make.exe", "gmake") for tok in lowered):
        runners.add("make")
    if "eval_suite" in joined:
        runners.add("eval_suite")
    return runners


def _add_confined_regular_file(root_real: Path, path: Path, out: list[Path]) -> None:
    if path.is_symlink() or not path.is_file():
        return
    try:
        confined = _ensure_within_root(root_real, path, "Evaluator dependency")
    except ValueError:
        return
    if confined not in out:
        out.append(confined)


def _ensure_within_root(root: Path, candidate: Path, label: str = "Path") -> Path:
    """Resolve candidate and enforce that it stays strictly inside root."""
    root_real = root.resolve(strict=False)
    cand_real = candidate.resolve(strict=False)
    try:
        rel = cand_real.relative_to(root_real)
    except ValueError as exc:
        raise ValueError(f"{label} escapes allowed directory '{root_real}': {candidate}") from exc
    if str(rel) in ("", "."):
        raise ValueError(f"{label} cannot be the root directory itself: {candidate}")
    return cand_real


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


_HELPER_IMPORT_DIRS = {"eval_suite", "scripts", "tools", "tests", "test", "__tests__", "fixtures", "testing", "test_helpers"}
_FIXTURE_EXTS = {".json", ".jsonl", ".yaml", ".yml", ".toml", ".csv", ".sql", ".txt", ".golden", ".snap"}


def _is_trusted_helper_location(root_real: Path, path: Path) -> bool:
    """Return True when `path` resides under a dedicated eval/test/scripts/tools/fixtures directory."""
    try:
        rel_parts = path.resolve().relative_to(root_real).parts
    except ValueError:
        return False
    return bool(rel_parts) and rel_parts[0] in _HELPER_IMPORT_DIRS


def _add_helper_dependency(root_real: Path, path: Path, out: list[Path]) -> None:
    """Add a non-test local helper script to evaluator_hashes (test files stay in protected_test_hashes)."""
    if _TEST_FILE_RE.match(path.name):
        return
    _add_confined_regular_file(root_real, path, out)


def _discover_package_json_scripts(root_real: Path, tokens: list[str], out: list[Path]) -> None:
    """Fingerprint local helper scripts referenced by the invoked package.json script."""
    pkg_path = root_real / "package.json"
    if not pkg_path.is_file() or pkg_path.is_symlink():
        return
    try:
        data = json.loads(pkg_path.read_text(encoding="utf-8", errors="ignore"))
    except (OSError, json.JSONDecodeError):
        return
    scripts = data.get("scripts")
    if not isinstance(scripts, dict):
        return

    lowered = [t.strip().strip("\"'") for t in tokens if t.strip()]
    script_names: list[str] = []
    if "run" in lowered:
        idx = lowered.index("run")
        if idx + 1 < len(lowered):
            script_names.append(lowered[idx + 1])
    if "test" in lowered and "test" not in script_names:
        script_names.append("test")
    if not script_names and "test" in scripts:
        script_names.append("test")

    for name in script_names:
        cmd_val = scripts.get(name)
        if not isinstance(cmd_val, str):
            continue
        for tok in _tokenize_eval_cmd(cmd_val):
            cleaned = tok.strip().strip("\"'")
            if not cleaned or cleaned.startswith("-"):
                continue
            p = Path(cleaned)
            if p.suffix.lower() in _EVAL_SCRIPT_EXTS:
                joined = p if p.is_absolute() else (root_real / p)
                _add_helper_dependency(root_real, joined, out)


def _discover_makefile_scripts(root_real: Path, makefile_path: Path, out: list[Path]) -> None:
    """Fingerprint local script paths referenced inside a Makefile."""
    if not makefile_path.is_file() or makefile_path.is_symlink():
        return
    try:
        text = makefile_path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return
    for raw_tok in re.findall(r"[A-Za-z0-9_./\\-]+\.(?:py|js|mjs|cjs|ts|sh|ps1|json)", text):
        p = Path(raw_tok)
        joined = p if p.is_absolute() else (root_real / p)
        _add_helper_dependency(root_real, joined, out)


def _discover_python_local_imports(root_real: Path, py_path: Path, out: list[Path]) -> None:
    """Fingerprint local helper .py modules imported by an evaluator script (scoped to helper dirs)."""
    if not py_path.is_file() or py_path.is_symlink() or py_path.suffix.lower() != ".py":
        return
    try:
        tree = ast.parse(py_path.read_text(encoding="utf-8", errors="ignore"))
    except (OSError, SyntaxError):
        return

    module_candidates: list[Path] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                parts = alias.name.split(".")
                if parts and parts[0] in _HELPER_IMPORT_DIRS:
                    module_candidates.append(root_real.joinpath(*parts).with_suffix(".py"))
                    module_candidates.append(root_real.joinpath(*parts, "__init__.py"))
                elif py_path.parent != root_real and parts:
                    module_candidates.append(py_path.parent.joinpath(*parts).with_suffix(".py"))
        elif isinstance(node, ast.ImportFrom):
            if node.level > 0:
                base_dir = py_path.parent
                for _ in range(node.level - 1):
                    base_dir = base_dir.parent
                parts = (node.module or "").split(".") if node.module else []
                parts = [p for p in parts if p]
                if parts:
                    module_candidates.append(base_dir.joinpath(*parts).with_suffix(".py"))
                    module_candidates.append(base_dir.joinpath(*parts, "__init__.py"))
                for alias in node.names:
                    if alias.name != "*":
                        module_candidates.append(base_dir.joinpath(*parts, alias.name).with_suffix(".py"))
            elif node.module:
                parts = node.module.split(".")
                if parts and parts[0] in _HELPER_IMPORT_DIRS:
                    module_candidates.append(root_real.joinpath(*parts).with_suffix(".py"))
                    module_candidates.append(root_real.joinpath(*parts, "__init__.py"))
                elif py_path.parent != root_real and parts:
                    module_candidates.append(py_path.parent.joinpath(*parts).with_suffix(".py"))

    for cand in module_candidates:
        _add_helper_dependency(root_real, cand, out)


_JS_IMPORT_RE = re.compile(
    r"""(?:(?:import|export)\s+(?:[^'"]*?\s+from\s+)?|import\s*\(\s*|require\s*\(\s*)['"](\.\.?/[^'"]+)['"]""",
    re.MULTILINE,
)
_JS_STRING_LITERAL_RE = re.compile(r"""['"]([A-Za-z0-9_./\\-]+)['"]""")
_JS_DYNAMIC_REQUIRE_RE = re.compile(r"""\b(?:require|import)\s*\(\s*(?!['"`])([^)\n]{1,60})\)""")
_SHELL_SCRIPT_REF_RE = re.compile(
    r"""(?<![A-Za-z0-9_./\\-])([A-Za-z0-9_./\\-]+\.(?:py|js|mjs|cjs|ts|sh|ps1|json))(?![A-Za-z0-9_])"""
)


def _discover_js_local_imports(root_real: Path, js_path: Path, out: list[Path]) -> None:
    """Fingerprint local relative JS/TS helper modules imported by a discovered JS/TS script."""
    if not js_path.is_file() or js_path.is_symlink():
        return
    try:
        text = js_path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return
    for match in _JS_IMPORT_RE.finditer(text):
        rel_ref = match.group(1).strip()
        if not rel_ref:
            continue
        base = js_path.parent / rel_ref
        candidates_js: list[Path] = [base]
        if not base.suffix:
            for ext in (".js", ".mjs", ".cjs", ".ts", ".json"):
                candidates_js.append(base.with_suffix(ext))
            for idx_name in ("index.js", "index.mjs", "index.ts"):
                candidates_js.append(base / idx_name)
        for cand in candidates_js:
            if cand.is_file() and not cand.is_symlink():
                _add_helper_dependency(root_real, cand, out)
                break


def _discover_shell_script_refs(root_real: Path, sh_path: Path, out: list[Path]) -> None:
    """Fingerprint local helper scripts referenced inside a shell or PowerShell script."""
    if not sh_path.is_file() or sh_path.is_symlink():
        return
    try:
        text = sh_path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return
    for match in _SHELL_SCRIPT_REF_RE.finditer(text):
        raw_ref = match.group(1).strip()
        if not raw_ref:
            continue
        p = Path(raw_ref)
        for cand in (p if p.is_absolute() else (root_real / p), sh_path.parent / p):
            if cand.is_file() and not cand.is_symlink():
                _add_helper_dependency(root_real, cand, out)
                break


def _discover_static_fixture_refs(root_real: Path, script_path: Path, out: list[Path]) -> None:
    """Discover static string-literal fixture/data files referenced inside an evaluator or test script."""
    if not script_path.is_file() or script_path.is_symlink():
        return
    ext = script_path.suffix.lower()
    literals: list[str] = []
    try:
        text = script_path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return

    if ext == ".py":
        try:
            tree = ast.parse(text)
        except SyntaxError:
            return
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                val = node.value.strip()
                if 1 < len(val) <= 200 and "\n" not in val:
                    literals.append(val)
    elif ext in {".js", ".mjs", ".cjs", ".ts"}:
        for m in _JS_STRING_LITERAL_RE.finditer(text):
            literals.append(m.group(1).strip())
    else:
        return

    allowed_exts = _FIXTURE_EXTS | _EVAL_SCRIPT_EXTS
    for raw in literals:
        cleaned = raw.replace("\\", "/").strip()
        if not cleaned or "://" in cleaned or cleaned.startswith("-"):
            continue
        p = Path(cleaned)
        if p.suffix.lower() not in allowed_exts:
            continue
        for cand in (root_real / p, script_path.parent / p):
            if not cand.is_file() or cand.is_symlink():
                continue
            if _is_trusted_helper_location(root_real, cand):
                _add_helper_dependency(root_real, cand, out)
                break


def _detect_unresolved_dynamic_loads(root_real: Path, files: list[Path]) -> list[str]:
    """Report non-literal dynamic imports (`importlib.import_module(var)`, `require(expr)`) for transparency."""
    warnings: list[str] = []
    for fpath in sorted(set(files)):
        if not fpath.is_file() or fpath.is_symlink():
            continue
        rel = _relative_display(root_real, fpath)
        ext = fpath.suffix.lower()
        try:
            text = fpath.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if ext == ".py":
            try:
                tree = ast.parse(text)
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                fn_name = ""
                if isinstance(node.func, ast.Name) and node.func.id == "__import__":
                    fn_name = "__import__"
                elif isinstance(node.func, ast.Attribute) and node.func.attr == "import_module":
                    fn_name = "import_module"
                if fn_name and (not node.args or not (isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str))):
                    tag = f"{rel}:{fn_name}(<dynamic>)"
                    if tag not in warnings:
                        warnings.append(tag)
        elif ext in {".js", ".mjs", ".cjs", ".ts"}:
            for line in text.splitlines():
                stripped = line.lstrip()
                if stripped.startswith("//") or stripped.startswith("*"):
                    continue
                if _JS_DYNAMIC_REQUIRE_RE.search(stripped):
                    tag = f"{rel}:dynamic_import"
                    if tag not in warnings:
                        warnings.append(tag)
                    break
    return sorted(warnings)


def _expand_dependency_worklist(
    root_real: Path,
    seeds: list[Path],
    out: list[Path],
    *,
    require_trusted_dir: bool = False,
) -> None:
    """Run BFS dependency discovery across Python, JS/TS, shell, and static fixtures starting from `seeds`."""
    queue: list[Path] = list(seeds)
    visited: set[Path] = set()
    idx = 0
    while idx < len(queue):
        cur = queue[idx]
        idx += 1
        if cur in visited:
            continue
        visited.add(cur)
        discovered: list[Path] = []
        ext = cur.suffix.lower()
        if ext == ".py":
            _discover_python_local_imports(root_real, cur, discovered)
            _discover_static_fixture_refs(root_real, cur, discovered)
        elif ext in {".js", ".mjs", ".cjs", ".ts"}:
            _discover_js_local_imports(root_real, cur, discovered)
            _discover_static_fixture_refs(root_real, cur, discovered)
        elif ext in {".sh", ".ps1"}:
            _discover_shell_script_refs(root_real, cur, discovered)

        for dep in discovered:
            if require_trusted_dir and not _is_trusted_helper_location(root_real, dep):
                continue
            if dep not in out:
                out.append(dep)
            if dep not in visited:
                queue.append(dep)


def _discover_declared_protected_paths(root_real: Path, out: list[Path]) -> None:
    """Add explicit files/directories declared under `[tool.crsi.evaluator] protected_paths`."""
    from crsi_kit.stack_detector import load_protected_evaluator_paths

    for rel in load_protected_evaluator_paths(root_real):
        raw = root_real / rel.rstrip("/")
        if raw.is_symlink():
            continue
        try:
            confined = _ensure_within_root(root_real, raw, "Protected evaluator path")
        except ValueError:
            continue
        if confined.is_file():
            _add_confined_regular_file(root_real, confined, out)
        elif confined.is_dir():
            for dirpath, dirnames, filenames in os.walk(confined):
                dirnames[:] = [d for d in dirnames if d not in MANIFEST_SKIP_DIRS]
                cur = Path(dirpath)
                for fname in filenames:
                    _add_confined_regular_file(root_real, cur / fname, out)


def _discover_evaluator_files(project_root: Path, eval_cmd: str) -> list[Path]:
    """Recursively identify local evaluator scripts, runner configs, declared protected paths, and transitive helpers."""
    root_real = project_root.resolve()
    candidates: list[Path] = []

    eval_suite_dir = root_real / "eval_suite"
    if eval_suite_dir.is_dir() and not eval_suite_dir.is_symlink():
        for dirpath, dirnames, filenames in os.walk(eval_suite_dir):
            dirnames[:] = [d for d in dirnames if d not in MANIFEST_SKIP_DIRS]
            cur = Path(dirpath)
            for fname in filenames:
                p = cur / fname
                if p.suffix.lower() in _EVAL_SCRIPT_EXTS:
                    _add_confined_regular_file(root_real, p, candidates)

    _discover_declared_protected_paths(root_real, candidates)

    tokens = _tokenize_eval_cmd(eval_cmd)
    for raw_tok in tokens:
        cleaned = raw_tok.strip().strip("\"'")
        if not cleaned or cleaned.startswith("-"):
            continue
        p = Path(cleaned)
        if p.suffix.lower() not in _EVAL_SCRIPT_EXTS:
            continue
        joined = p if p.is_absolute() else (root_real / p)
        _add_confined_regular_file(root_real, joined, candidates)

    runners = _detect_eval_runners(tokens)
    if "node" in runners:
        for cfg in _NODE_CONFIG_FILES:
            _add_confined_regular_file(root_real, root_real / cfg, candidates)
        _discover_package_json_scripts(root_real, tokens, candidates)
    if "pytest" in runners:
        for cfg in _PYTEST_CONFIG_FILES:
            _add_confined_regular_file(root_real, root_real / cfg, candidates)
        for dirpath, dirnames, filenames in os.walk(root_real):
            dirnames[:] = [d for d in dirnames if d not in MANIFEST_SKIP_DIRS]
            if "conftest.py" in filenames:
                _add_confined_regular_file(root_real, Path(dirpath) / "conftest.py", candidates)
    if "unittest" in runners:
        _add_confined_regular_file(root_real, root_real / "pyproject.toml", candidates)
    if "make" in runners:
        for mk in _MAKE_FILES:
            mk_path = root_real / mk
            _add_confined_regular_file(root_real, mk_path, candidates)
            _discover_makefile_scripts(root_real, mk_path, candidates)

    # Recursive BFS worklist with visited set to capture multi-hop transitive Python, JS/TS, shell & fixture helpers
    _expand_dependency_worklist(root_real, list(candidates), candidates, require_trusted_dir=False)
    return sorted(candidates)


def _discover_protected_test_files(project_root: Path, eval_cmd: str) -> list[Path]:
    """Identify existing test files AND transitive helpers/fixtures they import (while allowing new TDD tests)."""
    from crsi_kit.stack_detector import is_test_protection_enabled

    root_real = project_root.resolve()
    if not is_test_protection_enabled(root_real):
        return []
    tokens = _tokenize_eval_cmd(eval_cmd)
    runners = _detect_eval_runners(tokens)
    if not runners:
        return []

    eval_files = set(_discover_evaluator_files(root_real, eval_cmd))
    test_roots: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root_real):
        dirnames[:] = [d for d in dirnames if d not in MANIFEST_SKIP_DIRS]
        cur = Path(dirpath)
        for fname in filenames:
            if not _TEST_FILE_RE.match(fname):
                continue
            full = cur / fname
            if full.is_symlink() or not full.is_file():
                continue
            try:
                confined = _ensure_within_root(root_real, full, "Protected test file")
            except ValueError:
                continue
            if confined not in eval_files and confined not in test_roots:
                test_roots.append(confined)

    protected: list[Path] = list(test_roots)
    test_helpers: list[Path] = []
    _expand_dependency_worklist(root_real, test_roots, test_helpers, require_trusted_dir=True)
    for helper in test_helpers:
        if helper not in eval_files and helper not in protected:
            protected.append(helper)
    return sorted(protected)


def _capture_evaluator_hashes(project_root: Path, eval_cmd: str) -> dict[str, str]:
    root_real = project_root.resolve()
    return {
        _relative_display(root_real, path): _sha256_file(path)
        for path in _discover_evaluator_files(root_real, eval_cmd)
    }


def _capture_protected_test_hashes(project_root: Path, eval_cmd: str) -> dict[str, str]:
    root_real = project_root.resolve()
    return {
        _relative_display(root_real, path): _sha256_file(path)
        for path in _discover_protected_test_files(root_real, eval_cmd)
    }


def _cleanup_unexpected_created_files(project_root: Path, created_rels: list[str]) -> list[str]:
    """Safely delete newly created non-target regular files strictly inside project_root."""
    root_real = project_root.resolve()
    cleaned: list[str] = []
    for rel in created_rels:
        raw = root_real / rel
        if raw.is_symlink() or not raw.is_file():
            continue
        try:
            confined = _ensure_within_root(root_real, raw, "Unexpected created file")
            confined.unlink(missing_ok=True)
            cleaned.append(rel)
        except (ValueError, OSError):
            continue
    return sorted(cleaned)


def _build_recovery_summary(
    restored_targets: list[str],
    unexpected_changes: dict[str, list[str]],
    *,
    reverted: bool,
    cleaned_created: list[str] | None = None,
) -> dict[str, Any]:
    """Build explicit recovery report distinguishing restored targets from unrestored non-target side effects."""
    cleaned_set = set(cleaned_created or [])
    files_restored = sorted(restored_targets) if reverted else []
    files_not_restored = (
        sorted(set(unexpected_changes.get("modified", []) + unexpected_changes.get("deleted", [])))
        if reverted
        else []
    )
    remaining_created = sorted(
        rel for rel in unexpected_changes.get("created", []) if rel not in cleaned_set
    )
    manual_required = bool(reverted and (files_not_restored or remaining_created))
    return {
        "files_restored": files_restored,
        "files_not_restored": files_not_restored,
        "unexpected_created_files": remaining_created,
        "cleaned_created_files": sorted(cleaned_set),
        "manual_recovery_required": manual_required,
    }


def _check_evaluator_integrity(
    project_root: Path,
    evaluator_hashes: dict[str, str],
    declared_targets: set[str],
) -> list[str]:
    """Return evaluator files modified/deleted mid-cycle without being declared in --target."""
    root_real = project_root.resolve()
    tampered: list[str] = []
    for rel_path, expected_hash in sorted(evaluator_hashes.items()):
        if rel_path in declared_targets:
            continue
        try:
            full_path = _ensure_within_root(root_real, root_real / rel_path, "Evaluator script")
        except ValueError:
            tampered.append(rel_path)
            continue
        if not full_path.is_file() or full_path.is_symlink():
            tampered.append(rel_path)
            continue
        if _sha256_file(full_path) != expected_hash:
            tampered.append(rel_path)
    return tampered


def _load_snapshot_state_raw(project_root: Path) -> dict[str, Any]:
    """Parse and validate basic schema of .crsi_state.json without controller verification."""
    state_file = project_root.resolve() / STATE_FILENAME
    if not state_file.exists():
        raise FileNotFoundError(
            f"No active snapshot found ({state_file}). Run 'snapshot' before 'evaluate'."
        )
    try:
        state = json.loads(state_file.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Malformed snapshot state in {state_file}: {exc}") from exc

    if not isinstance(state, dict):
        raise ValueError(f"Invalid snapshot state in {state_file}: expected JSON object")
    eval_cmd = state.get("eval_cmd")
    backups = state.get("backups")
    baseline = state.get("baseline_score")
    if not isinstance(eval_cmd, str) or not eval_cmd.strip():
        raise ValueError(f"Invalid snapshot state in {state_file}: missing 'eval_cmd'")
    if not isinstance(backups, dict) or not backups or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in backups.items()
    ):
        raise ValueError(f"Invalid snapshot state in {state_file}: invalid 'backups' map")
    if isinstance(baseline, bool) or not isinstance(baseline, (int, float)):
        raise ValueError(f"Invalid snapshot state in {state_file}: invalid 'baseline_score'")
    return state


def _load_snapshot_state(
    project_root: Path,
    *,
    controller_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Load .crsi_state.json and verify it against the authoritative out-of-workspace controller record."""
    from crsi_kit.controller_store import (
        StateTamperedError,
        has_active_controller_session,
        has_initializing_controller_session,
        verify_snapshot_controller_session,
    )

    root_real = project_root.resolve()
    state_file = root_real / STATE_FILENAME
    if has_initializing_controller_session(root_real, controller_dir=controller_dir):
        raise StateTamperedError(
            "An interrupted baseline initialization exists in the authoritative controller store "
            "(snapshot_initializing.json). Use `crsi-run abort --from-controller` to restore pre-eval targets safely "
            "before evaluating."
        )
    if not state_file.exists():
        if has_active_controller_session(root_real, "snapshot", controller_dir=controller_dir):
            raise StateTamperedError(
                f"Workspace snapshot state ({state_file}) was deleted while an authoritative controller session is active. "
                "Use `crsi-run abort --from-controller` to restore target files safely."
            )
        raise FileNotFoundError(
            f"No active snapshot found ({state_file}). Run 'snapshot' before 'evaluate'."
        )
    raw = _load_snapshot_state_raw(root_real)
    return verify_snapshot_controller_session(root_real, raw, controller_dir=controller_dir)


def _resolve_targets(project_root: Path, targets: list[str | Path]) -> list[Path]:
    root_real = project_root.resolve()
    resolved: list[Path] = []
    seen: set[Path] = set()
    for raw in targets:
        raw_str = str(raw).strip()
        if not raw_str:
            raise ValueError("Target path cannot be empty.")
        raw_path = Path(raw_str)
        candidate = raw_path if raw_path.is_absolute() else (root_real / raw_path)
        if candidate.is_symlink():
            raise ValueError(f"Symlink targets are not allowed for snapshot safety: {raw}")
        # Check containment before existence so external probes never leak info or escape root
        confined = _ensure_within_root(root_real, candidate, "Target path")
        if not confined.exists():
            raise FileNotFoundError(f"Target file does not exist: {confined}")
        if not confined.is_file():
            raise ValueError(f"Target must be a regular file, not a directory: {raw}")
        if confined not in seen:
            seen.add(confined)
            resolved.append(confined)
    return resolved


def _ensure_storage_dir_safe(project_root: Path, dirname: str, label: str) -> Path:
    """Validate that an internal storage directory (.crsi_backups / .crsi_worktrees) is not a symlink escaping root."""
    root_real = project_root.resolve()
    raw = root_real / dirname
    if raw.is_symlink():
        raise ValueError(f"Refusing to use symlinked {label}: {raw}")
    if raw.exists() and not raw.is_dir():
        raise ValueError(f"{label} path must be a directory, not a file: {raw}")
    return _ensure_within_root(root_real, raw, label)


def _fast_eval_regressed(
    fast_res: EvalResult,
    baseline_score: float | None,
    baseline_exit_code: int | None,
    baseline_blocking: list[str] | None = None,
) -> bool:
    """Return True if Tier 1 fast eval introduced a regression or triggered any mandatory blocking failure."""
    _ = baseline_blocking  # Mandatory blocking failures ALWAYS block regardless of baseline.
    if fast_res.blocking_failures:
        return True
    if baseline_score is None:
        return fast_res.exit_code != 0 or fast_res.score < 1.0
    if fast_res.score < float(baseline_score):
        return True
    if baseline_exit_code == 0 and fast_res.exit_code != 0:
        return True
    return False


def _stage_target_backups(
    project_root: Path,
    targets: list[Path],
    stage_dir: Path,
) -> tuple[dict[str, Path], dict[str, str]]:
    """Copy declared targets into an isolated staging dir before baseline eval and record SHA-256 hashes."""
    staged_sources: dict[str, Path] = {}
    pre_eval_hashes: dict[str, str] = {}
    for idx, target in enumerate(targets):
        rel = _relative_display(project_root, target)
        staged_file = stage_dir / f"{idx}_{target.name}"
        shutil.copy2(target, staged_file)
        staged_sources[rel] = staged_file
        pre_eval_hashes[rel] = _sha256_file(staged_file)
    return staged_sources, pre_eval_hashes


def _find_mutated_targets(
    project_root: Path,
    targets: list[Path],
    expected_hashes: dict[str, str],
) -> list[str]:
    """Return declared target relative paths modified, deleted, or turned into symlinks/reparse points."""
    from crsi_kit.controller_store import _is_link_or_reparse

    root_real = project_root.resolve()
    mutated: list[str] = []
    for target in targets:
        rel = _relative_display(root_real, target)
        raw_path = root_real / rel
        if _is_link_or_reparse(raw_path) or not raw_path.is_file():
            mutated.append(rel)
            continue
        try:
            if _sha256_file(raw_path) != expected_hashes[rel]:
                mutated.append(rel)
        except OSError:
            mutated.append(rel)
    return mutated


def _restore_targets_from_stage(
    project_root: Path,
    staged_sources: dict[str, Path],
    expected_hashes: dict[str, str],
) -> list[str]:
    """Restore any declared targets modified or deleted during baseline evaluation from pre-eval staged copies."""
    from crsi_kit.controller_store import _is_link_or_reparse

    root_real = project_root.resolve()
    restored: list[str] = []
    for rel, staged_src in staged_sources.items():
        raw_dest = root_real / rel
        dest = _ensure_within_root(root_real, raw_dest, "Restore destination")
        needs_restore = False
        if _is_link_or_reparse(raw_dest):
            needs_restore = True
            try:
                raw_dest.unlink()
            except OSError:
                raw_dest.rmdir()
        elif not dest.is_file():
            needs_restore = True
        else:
            try:
                if _sha256_file(dest) != expected_hashes[rel]:
                    needs_restore = True
            except OSError:
                needs_restore = True
        if needs_restore:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(staged_src, dest)
            restored.append(rel)
    return restored


def _is_eval_timeout(result: EvalResult) -> bool:
    """Return True if an EvalResult represents a timed-out evaluator invocation."""
    return result.exit_code == 124 and "evaluator_timeout" in (result.failure_signatures or [])


def _backup_targets(
    project_root: Path,
    targets: list[Path],
    *,
    staged_sources: dict[str, Path] | None = None,
) -> dict[str, str]:
    backup_root = _ensure_storage_dir_safe(project_root, BACKUP_DIRNAME, "Backup directory")
    if backup_root.exists():
        shutil.rmtree(backup_root)
    backup_root.mkdir(parents=True, exist_ok=True)

    mapping: dict[str, str] = {}
    for idx, target in enumerate(targets):
        rel = _relative_display(project_root, target)
        src_file = staged_sources[rel] if staged_sources is not None and rel in staged_sources else target
        backup_file = backup_root / f"{idx}_{target.name}"
        shutil.copy2(src_file, backup_file)
        mapping[rel] = str(backup_file)
    return mapping


def _validate_backup_map(
    project_root: Path,
    backup_map: dict[str, str],
) -> list[tuple[str, Path, Path]]:
    """Pre-validate every backup source and restore destination before reading or writing."""
    root_real = project_root.resolve()
    backup_root = _ensure_storage_dir_safe(root_real, BACKUP_DIRNAME, "Backup directory")
    validated: list[tuple[str, Path, Path]] = []

    for rel_path, backup_file in backup_map.items():
        if not rel_path or Path(rel_path).is_absolute():
            raise ValueError(f"Invalid restore target path in snapshot state: {rel_path!r}")
        raw_dest = root_real / rel_path
        if raw_dest.is_symlink():
            raise ValueError(f"Refusing to restore over symlink destination: {rel_path}")
        dest = _ensure_within_root(root_real, raw_dest, "Restore destination")

        raw_src = Path(backup_file)
        if raw_src.is_symlink():
            raise ValueError(f"Refusing to restore from symlink backup: {backup_file}")
        src = _ensure_within_root(backup_root, raw_src, "Backup source")
        if not src.is_file():
            raise FileNotFoundError(f"Snapshot backup file missing: {src}")
        validated.append((rel_path, src, dest))
    return validated


def _restore_targets(project_root: Path, backup_map: dict[str, str]) -> list[str]:
    validated = _validate_backup_map(project_root, backup_map)
    restored: list[str] = []
    for rel_path, src, dest in validated:
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        restored.append(rel_path)
    return restored


def _planned_backup_map(project_root: Path, targets: list[Path]) -> dict[str, str]:
    """Compute and validate deterministic workspace backup paths before committing controller state."""
    backup_root = _ensure_storage_dir_safe(project_root, BACKUP_DIRNAME, "Backup directory")
    return {
        _relative_display(project_root, target): str(backup_root / f"{idx}_{target.name}")
        for idx, target in enumerate(targets)
    }


def _cleanup_snapshot(
    project_root: Path,
    *,
    controller_dir: str | Path | None = None,
) -> None:
    from crsi_kit.controller_store import _is_link_or_reparse, clear_snapshot_controller_session

    state_file = project_root / STATE_FILENAME
    backup_root = project_root / BACKUP_DIRNAME
    if state_file.exists() and not _is_link_or_reparse(state_file):
        state_file.unlink(missing_ok=True)
    if backup_root.exists() and not _is_link_or_reparse(backup_root):
        shutil.rmtree(backup_root, ignore_errors=True)
    clear_snapshot_controller_session(project_root.resolve(), controller_dir=controller_dir)


def _relative_display(project_root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(project_root.resolve()).as_posix()
    except ValueError:
        return str(path)


def _capture_manifest(project_root: Path) -> dict[str, list[int | str]]:
    """Capture a content-hashed manifest (size, sha256) for files <= 20 MB (MANIFEST_HASH_MAX_BYTES), else (size, mtime_ns)."""
    manifest: dict[str, list[int | str]] = {}
    root = project_root.resolve()
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [
            d for d in dirnames
            if d not in MANIFEST_SKIP_DIRS and not d.endswith(".egg-info")
        ]
        base = Path(dirpath)
        for fname in filenames:
            if base == root and fname in MANIFEST_SKIP_FILES:
                continue
            fpath = base / fname
            if fpath.is_symlink():
                continue
            try:
                st = fpath.stat()
                size = int(st.st_size)
                if size <= MANIFEST_HASH_MAX_BYTES:
                    sig: list[int | str] = [size, _sha256_file(fpath)]
                else:
                    sig = [size, int(st.st_mtime_ns)]
            except OSError:
                continue
            rel = fpath.relative_to(root).as_posix()
            manifest[rel] = sig
    return manifest


def _diff_manifest(
    before: dict[str, list[int | str]],
    after: dict[str, list[int | str]],
    ignored_rels: set[str],
) -> dict[str, list[str]]:
    """Return non-target files modified, created, or deleted since snapshot."""
    before_keys = set(before.keys()) - ignored_rels
    after_keys = set(after.keys()) - ignored_rels
    created = sorted(after_keys - before_keys)
    deleted = sorted(before_keys - after_keys)
    modified = sorted(
        key for key in (before_keys & after_keys)
        if before[key] != after[key]
    )
    return {"modified": modified, "created": created, "deleted": deleted}


def _resolve_gate(
    gate: str,
    allow_tie: bool,
    baseline_score: float,
    baseline_exit_code: int,
) -> str:
    if gate not in VALID_GATES:
        raise ValueError(f"Invalid gate '{gate}'. Must be one of: {', '.join(VALID_GATES)}")
    if allow_tie:
        return "no-regress"
    if gate == "auto":
        return "no-regress" if (baseline_score >= 1.0 and baseline_exit_code == 0) else "improve"
    return gate


def get_snapshot_status(
    project_dir: str | Path,
    *,
    controller_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Return the active snapshot summary, or {'active': False} when none is pending."""
    from crsi_kit.controller_store import (
        StateTamperedError,
        has_active_controller_session,
        has_initializing_controller_session,
        load_initializing_controller_session,
        verify_snapshot_controller_session,
    )

    root = Path(project_dir).resolve()
    state_file = root / STATE_FILENAME
    has_ctrl = has_active_controller_session(root, "snapshot", controller_dir=controller_dir)
    has_init = has_initializing_controller_session(root, controller_dir=controller_dir)

    init_body: dict[str, Any] | None = None
    init_error: str | None = None
    if has_init:
        try:
            init_body = load_initializing_controller_session(root, controller_dir=controller_dir)
        except StateTamperedError as exc:
            init_error = str(exc)

    if not state_file.exists():
        if has_ctrl:
            out_missing: dict[str, Any] = {
                "active": True,
                "corrupt": True,
                "tampered": True,
                "incomplete": True,
                "controller_verified": False,
                "state_file": str(state_file),
                "error": "Workspace .crsi_state.json missing while authoritative controller session is active",
            }
            if has_init:
                out_missing["interrupted_baseline"] = True
                out_missing["recovery_hint"] = "crsi-run abort --from-controller"
                if init_body is not None:
                    out_missing["interrupted_targets"] = sorted((init_body.get("backup_hashes") or {}).keys())
                if init_error is not None:
                    out_missing["interrupted_baseline_error"] = init_error
            return out_missing
        if has_init:
            if init_error is not None:
                return {
                    "active": True,
                    "corrupt": True,
                    "tampered": True,
                    "incomplete": True,
                    "interrupted_baseline": True,
                    "controller_verified": False,
                    "state_file": str(state_file),
                    "recovery_hint": "crsi-run abort --from-controller",
                    "error": f"Interrupted baseline initialization record failed verification: {init_error}",
                }
            assert init_body is not None
            return {
                "active": True,
                "interrupted_baseline": True,
                "incomplete": True,
                "controller_verified": True,
                "state_file": str(state_file),
                "created_at": init_body.get("created_at"),
                "init_id": init_body.get("init_id"),
                "init_pid": init_body.get("pid"),
                "targets": sorted((init_body.get("backup_hashes") or {}).keys()),
                "recovery_hint": "crsi-run abort --from-controller",
                "warning": (
                    "Interrupted baseline initialization detected (process exited before baseline completed). "
                    "Run `crsi-run abort --from-controller` to restore original pre-eval target files safely."
                ),
            }
        return {"active": False, "state_file": str(state_file)}
    try:
        state = _load_snapshot_state_raw(root)
    except ValueError as exc:
        out_corrupt: dict[str, Any] = {
            "active": True,
            "corrupt": True,
            "controller_verified": False,
            "state_file": str(state_file),
            "error": str(exc),
        }
        if has_init:
            out_corrupt["interrupted_baseline"] = True
            out_corrupt["recovery_hint"] = "crsi-run abort --from-controller"
        return out_corrupt
    tampered = False
    incomplete = False
    tamper_error: str | None = None
    if has_ctrl:
        try:
            verify_snapshot_controller_session(root, state, controller_dir=controller_dir)
        except StateTamperedError as exc:
            tampered = True
            tamper_error = str(exc)
    else:
        tampered = True
        incomplete = True
        tamper_error = (
            "Workspace .crsi_state.json exists without a matching authoritative controller session "
            "(incomplete or unauthorized state file)."
        )
    backups = state.get("backups") or {}
    out: dict[str, Any] = {
        "active": True,
        "state_file": str(state_file),
        "controller_verified": has_ctrl and not tampered,
        "created_at": state.get("created_at"),
        "targets": list(backups.keys()),
        "eval_cmd": state.get("eval_cmd"),
        "fast_eval_cmd": state.get("fast_eval_cmd"),
        "baseline_score": state.get("baseline_score"),
        "baseline_exit_code": state.get("baseline_exit_code"),
        "baseline_summary": state.get("baseline_summary"),
        "timeout": state.get("timeout", DEFAULT_TIMEOUT_SECONDS),
        "fast_timeout": state.get("fast_timeout", DEFAULT_FAST_TIMEOUT_SECONDS),
        "evaluator_hashes": state.get("evaluator_hashes") or {},
    }
    if tampered:
        out["tampered"] = True
        if incomplete:
            out["incomplete"] = True
        out["error"] = tamper_error
    if has_init:
        out["interrupted_baseline"] = True
        out["recovery_hint"] = "crsi-run abort --from-controller"
        if init_error is not None:
            out["tampered"] = True
            out["controller_verified"] = False
            out["interrupted_baseline_error"] = init_error
            out["warning"] = (
                "Both an active snapshot and a tampered interrupted --replace baseline exist "
                f"({init_error})."
            )
        elif init_body is not None:
            out["interrupted_targets"] = sorted((init_body.get("backup_hashes") or {}).keys())
            out["init_id"] = init_body.get("init_id")
            out["init_pid"] = init_body.get("pid")
            out["warning"] = (
                "Both a prior active snapshot and an interrupted --replace baseline exist. "
                "Run `crsi-run abort --from-controller` to recover pre-eval target files from the interrupted "
                "baseline while preserving the prior snapshot."
            )
    return out


def abort_snapshot(
    project_dir: str | Path,
    *,
    controller_dir: str | Path | None = None,
    from_controller: bool = False,
) -> dict[str, Any]:
    """Restore backed-up target files and clear the active snapshot."""
    from crsi_kit.controller_store import (
        clear_initializing_controller_session,
        has_active_controller_session,
        has_initializing_controller_session,
        restore_initializing_snapshot_from_controller,
        restore_snapshot_from_controller,
    )

    root = Path(project_dir).resolve()
    state_file = root / STATE_FILENAME
    has_ctrl = has_active_controller_session(root, "snapshot", controller_dir=controller_dir)
    has_init = has_initializing_controller_session(root, controller_dir=controller_dir)
    if from_controller:
        if has_init:
            # Layered recovery (Option A): recover interrupted baseline targets first and clear
            # snapshot_initializing.json while preserving any intact prior snapshot.json.
            restored = restore_initializing_snapshot_from_controller(root, controller_dir=controller_dir)
            clear_initializing_controller_session(root, controller_dir=controller_dir)
            prior_preserved = has_active_controller_session(root, "snapshot", controller_dir=controller_dir)
            emit_event(
                root,
                "decision",
                "aborted",
                f"Recovered and restored {len(restored)} file(s) from interrupted baseline controller backups",
                status="aborted",
                data={
                    "restored": restored,
                    "from_controller": True,
                    "recovered_interrupted_baseline": True,
                    "prior_snapshot_preserved": prior_preserved,
                },
            )
            return {
                "aborted": True,
                "restored": restored,
                "from_controller": True,
                "recovered_interrupted_baseline": True,
                "prior_snapshot_preserved": prior_preserved,
            }
        if not state_file.exists() and not has_ctrl:
            return {
                "aborted": False,
                "restored": [],
                "from_controller": True,
                "message": "No active snapshot to abort.",
            }
        restored = restore_snapshot_from_controller(root, controller_dir=controller_dir)
        _cleanup_snapshot(root, controller_dir=controller_dir)
        emit_event(
            root,
            "decision",
            "aborted",
            f"Recovered and restored {len(restored)} file(s) from authoritative controller backups",
            status="aborted",
            data={"restored": restored, "from_controller": True},
        )
        return {"aborted": True, "restored": restored, "from_controller": True}

    if has_init:
        raise RuntimeError(
            "An interrupted baseline initialization exists in the controller store; "
            "run 'crsi-run abort --from-controller' to restore pre-eval target files safely."
        )
    if not state_file.exists() and not has_ctrl:
        return {"aborted": False, "restored": [], "message": "No active snapshot to abort."}
    state = _load_snapshot_state(root, controller_dir=controller_dir)
    restored = _restore_targets(root, state["backups"])
    _cleanup_snapshot(root, controller_dir=controller_dir)
    emit_event(
        root,
        "decision",
        "aborted",
        f"Aborted pending snapshot and restored {len(restored)} file(s)",
        status="aborted",
        data={"restored": restored},
    )
    return {"aborted": True, "restored": restored}


def snapshot_baseline(
    project_dir: str | Path,
    targets: list[str | Path],
    eval_cmd: str | None = None,
    replace: bool = False,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
    problem_id: str | None = None,
    rationale: str | None = None,
    ledger_name: str = "sim_ledger.json",
    fast_eval_cmd: str | None = None,
    fast_timeout: int = DEFAULT_FAST_TIMEOUT_SECONDS,
    use_cache: bool = False,
    cache_extra_inputs: dict[str, Any] | None = None,
    controller_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Snapshot target harness files and capture baseline evaluation score."""
    from crsi_kit.controller_store import (
        begin_snapshot_controller_init,
        clear_initializing_controller_session,
        commit_snapshot_controller_init,
        has_active_controller_session,
        has_initializing_controller_session,
    )
    from crsi_kit.stack_detector import is_eval_cache_allowed

    root = Path(project_dir).resolve()
    resolved_eval_cmd, clean_fast_cmd = _resolve_default_eval_commands(root, eval_cmd, fast_eval_cmd)
    effective_cache = bool(use_cache) and is_eval_cache_allowed(root)
    extra_inputs_map = dict(cache_extra_inputs or {})
    state_file = root / STATE_FILENAME
    has_ctrl = has_active_controller_session(root, "snapshot", controller_dir=controller_dir)
    has_init = has_initializing_controller_session(root, controller_dir=controller_dir)
    if has_init and not replace:
        raise RuntimeError(
            "An interrupted baseline initialization exists in the controller store "
            "(snapshot_initializing.json). Run 'crsi-run status' or 'crsi-run abort --from-controller' "
            "to restore original target files first (or pass --replace to overwrite)."
        )
    if (state_file.exists() or has_ctrl) and not replace:
        try:
            existing = _load_snapshot_state_raw(root)
            existing_targets = ", ".join((existing.get("backups") or {}).keys()) or "<unknown>"
        except (ValueError, FileNotFoundError):
            existing_targets = "<corrupt/tampered>"
        raise RuntimeError(
            f"Active snapshot already exists for [{existing_targets}]. "
            "Run 'crsi-run status', 'crsi-run evaluate', or 'crsi-run abort' first "
            "(or pass --replace to overwrite)."
        )

    init_ledger(root)
    resolved_targets = _resolve_targets(root, targets)
    target_display = ", ".join(_relative_display(root, t) for t in resolved_targets)

    if problem_id and rationale:
        dupes = check_duplicate_rejection(root / ledger_name, problem_id, rationale, target_display)
        if dupes:
            ids = ", ".join(d["id"] for d in dupes)
            emit_event(
                root,
                "pre_check",
                "duplicate_blocked",
                f"Blocked repeat of rejected attempt(s) [{ids}] for {problem_id}",
                status="rejected",
                data={"problem_id": problem_id, "matched_ids": [d["id"] for d in dupes], "target": target_display},
            )
            raise RuntimeError(
                f"Blocked by SIM pre-check: rationale overlaps prior Rejected attempt(s) [{ids}] "
                f"for '{problem_id}'. Revise your approach before snapshotting."
            )
        emit_event(
            root,
            "pre_check",
            "pre_check_passed",
            f"No duplicate rejection found for {problem_id}",
            status="ok",
            data={"problem_id": problem_id, "target": target_display},
        )

    # Durable pre-eval staging: persist HMAC-signed off-workspace backups BEFORE executing any evaluator so
    # even forced process termination (SIGKILL / TerminateProcess) leaves recoverable pre-eval target bytes.
    init_rec = begin_snapshot_controller_init(root, resolved_targets, controller_dir=controller_dir)
    pre_eval_hashes: dict[str, str] = dict(init_rec["backup_hashes"])
    staged_sources: dict[str, Path] = {
        rel: Path(p) for rel, p in init_rec["controller_backups"].items()
    }
    committed_ctrl = False
    try:
        evaluator_hashes = _capture_evaluator_hashes(root, resolved_eval_cmd)
        protected_test_hashes = _capture_protected_test_hashes(root, resolved_eval_cmd)
        if clean_fast_cmd:
            evaluator_hashes.update(_capture_evaluator_hashes(root, clean_fast_cmd))
            protected_test_hashes.update(_capture_protected_test_hashes(root, clean_fast_cmd))
        inspected_paths = [root / rel for rel in sorted(set(evaluator_hashes) | set(protected_test_hashes))]
        unresolved_dynamic = _detect_unresolved_dynamic_loads(root, inspected_paths)
        manifest = _capture_manifest(root)
        fast_baseline: EvalResult | None = None
        if clean_fast_cmd:
            fast_baseline, _ = _run_evaluator_with_cache(
                root,
                clean_fast_cmd,
                timeout=int(fast_timeout),
                manifest=manifest,
                evaluator_hashes=evaluator_hashes,
                use_cache=effective_cache,
                extra_inputs=extra_inputs_map,
            )
            mutated_fast = _find_mutated_targets(root, resolved_targets, pre_eval_hashes)
            if mutated_fast:
                _restore_targets_from_stage(root, staged_sources, pre_eval_hashes)
                raise RuntimeError(
                    "Fast baseline evaluator modified declared target file(s) during snapshot initialization "
                    f"({', '.join(mutated_fast)}). Original target file(s) were restored; snapshot aborted."
                )
            if _is_eval_timeout(fast_baseline):
                raise RuntimeError(
                    f"Fast baseline evaluator timed out after {int(fast_timeout)}s; "
                    "refusing to initialize snapshot with an invalid baseline."
                )
        baseline, baseline_cache_hit = _run_evaluator_with_cache(
            root,
            resolved_eval_cmd,
            timeout=timeout,
            manifest=manifest,
            evaluator_hashes=evaluator_hashes,
            use_cache=effective_cache,
            extra_inputs=extra_inputs_map,
        )
        mutated_full = _find_mutated_targets(root, resolved_targets, pre_eval_hashes)
        if mutated_full:
            _restore_targets_from_stage(root, staged_sources, pre_eval_hashes)
            raise RuntimeError(
                "Baseline evaluator modified declared target file(s) during snapshot initialization "
                f"({', '.join(mutated_full)}). Original target file(s) were restored; snapshot aborted."
            )
        if _is_eval_timeout(baseline):
            raise RuntimeError(
                f"Baseline evaluator timed out after {timeout}s; "
                "refusing to initialize snapshot with an invalid baseline."
            )

        had_prior_session = state_file.exists() or has_ctrl
        backup_map = _planned_backup_map(root, resolved_targets)

        state = {
            "created_at": _now_iso(),
            "eval_cmd": resolved_eval_cmd,
            "fast_eval_cmd": clean_fast_cmd,
            "timeout": timeout,
            "fast_timeout": int(fast_timeout),
            "use_cache": effective_cache,
            "cache_extra_inputs": extra_inputs_map,
            "baseline_cache_hit": baseline_cache_hit,
            "baseline_score": baseline.score,
            "baseline_summary": baseline.summary,
            "baseline_exit_code": baseline.exit_code,
            "fast_baseline_score": fast_baseline.score if fast_baseline is not None else None,
            "fast_baseline_exit_code": fast_baseline.exit_code if fast_baseline is not None else None,
            "fast_baseline_blocking_failures": list(fast_baseline.blocking_failures) if fast_baseline is not None else [],
            "fast_baseline_summary": fast_baseline.summary if fast_baseline is not None else None,
            "backups": backup_map,
            "evaluator_hashes": evaluator_hashes,
            "protected_test_hashes": protected_test_hashes,
            "unresolved_dynamic_dependencies": unresolved_dynamic,
            "manifest": manifest,
        }
        # Crash-consistent commit order: promote authoritative HMAC snapshot.json FIRST (reusing pre-eval backups),
        # then materialize workspace backups and .crsi_state.json so partial workspace failures roll back cleanly.
        commit_snapshot_controller_init(
            root,
            state,
            init_rec,
            controller_dir=controller_dir,
        )
        committed_ctrl = True
        try:
            _backup_targets(root, resolved_targets, staged_sources=staged_sources)
            atomic_write_text(state_file, json.dumps(state, indent=2) + "\n")
        except BaseException:
            if not had_prior_session:
                _cleanup_snapshot(root, controller_dir=controller_dir)
            raise
    except BaseException:
        if not committed_ctrl:
            if _find_mutated_targets(root, resolved_targets, pre_eval_hashes):
                _restore_targets_from_stage(root, staged_sources, pre_eval_hashes)
            clear_initializing_controller_session(root, controller_dir=controller_dir)
        raise
    emit_event(
        root,
        "snapshot",
        "snapshot_created",
        f"Backed up {len(backup_map)} target(s); baseline={baseline.score:.3f}",
        status="ok",
        data={
            "targets": list(backup_map.keys()),
            "eval_cmd": resolved_eval_cmd,
            "baseline_score": baseline.score,
            "baseline_exit_code": baseline.exit_code,
            "baseline_summary": baseline.summary,
            "evaluator_files": sorted(evaluator_hashes.keys()),
        },
    )
    return state


def evaluate_and_select(
    project_dir: str | Path,
    problem_id: str,
    model: str,
    rationale: str,
    predicted_outcome: str,
    context: str = "CRSI cycle",
    allow_tie: bool = False,
    force_duplicate: bool = False,
    ledger_name: str = "sim_ledger.json",
    stack_tags: list[str] | None = None,
    gate: str = "auto",
    timeout: int | None = None,
    global_log: bool = True,
    auto_export: bool = False,
    home_dir: str | Path | None = None,
    allow_eval_change: bool = False,
    fast_timeout: int | None = None,
    use_cache: bool | None = None,
    cleanup_unexpected_created: bool = False,
    cache_extra_inputs: dict[str, Any] | None = None,
    controller_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Evaluate candidate edits against saved snapshot, accept or revert, and log to SIM."""
    root = Path(project_dir).resolve()
    state = _load_snapshot_state(root, controller_dir=controller_dir)
    ledger_path = root / ledger_name
    backup_map: dict[str, str] = state["backups"]
    _validate_backup_map(root, backup_map)
    target_display = ", ".join(backup_map.keys())

    if not force_duplicate:
        dupes = check_duplicate_rejection(ledger_path, problem_id, rationale, target_display)
        if dupes:
            _restore_targets(root, backup_map)
            _cleanup_snapshot(root, controller_dir=controller_dir)
            ids = ", ".join(d["id"] for d in dupes)
            emit_event(
                root,
                "pre_check",
                "duplicate_blocked",
                f"Blocked repeat of rejected attempt(s) [{ids}] for {problem_id}; reverted edits",
                status="rejected",
                data={"problem_id": problem_id, "matched_ids": [d["id"] for d in dupes], "target": target_display},
            )
            raise RuntimeError(
                f"Blocked by SIM guard: rationale overlaps prior Rejected attempt(s) [{ids}] "
                f"for '{problem_id}'. Reverted edits. Pass force_duplicate=True if model/context changed."
            )

    diffs = compute_snapshot_diffs(root, backup_map)
    unexpected_changes: dict[str, list[str]] = {"modified": [], "created": [], "deleted": []}
    after_manifest: dict[str, list[int | str]] | None = None
    if isinstance(state.get("manifest"), dict):
        after_manifest = _capture_manifest(root)
        unexpected_changes = _diff_manifest(
            state["manifest"],
            after_manifest,
            ignored_rels=set(backup_map.keys()),
        )

    changed_count = sum(1 for d in diffs if d["changed"])
    total_lines_added = sum(int(d.get("added", 0)) for d in diffs)
    total_lines_removed = sum(int(d.get("removed", 0)) for d in diffs)
    emit_event(
        root,
        "edit_diff",
        "diff_captured",
        f"Captured diff across {changed_count}/{len(diffs)} target file(s)",
        status="ok",
        data={"diffs": diffs, "unexpected_changes": unexpected_changes},
    )

    baseline_score = float(state["baseline_score"])
    baseline_exit_code = int(state.get("baseline_exit_code", 0))
    effective_gate = _resolve_gate(gate, allow_tie, baseline_score, baseline_exit_code)

    evaluator_hashes = state.get("evaluator_hashes")
    protected_test_hashes = state.get("protected_test_hashes")
    changed_evaluators: list[str] = []
    changed_tests: list[str] = []
    if isinstance(evaluator_hashes, dict) and evaluator_hashes:
        # Never exempt --target from evaluator integrity: editing an evaluator ALWAYS requires --allow-eval-change.
        changed_evaluators = _check_evaluator_integrity(
            root,
            evaluator_hashes,
            set(),
        )
    if isinstance(protected_test_hashes, dict) and protected_test_hashes:
        changed_tests = _check_evaluator_integrity(
            root,
            protected_test_hashes,
            set(),
        )
    tampered_evaluators = [] if allow_eval_change else changed_evaluators
    tampered_tests = [] if allow_eval_change else changed_tests
    tampered_all = sorted(set(tampered_evaluators + tampered_tests))
    eval_changed = bool(allow_eval_change and (changed_evaluators or changed_tests))

    if tampered_all:
        tamper_list = ", ".join(tampered_all)
        block_tags: list[str] = []
        if tampered_evaluators:
            block_tags.append("evaluator_tampered")
        if tampered_tests:
            block_tags.append("test_tampered")
        violation_label = "Evaluator/test integrity violation" if tampered_tests else "Evaluator integrity violation"
        tamper_summary = f"{violation_label}: unauthorized modification to {tamper_list}"
        emit_event(
            root,
            "evaluate",
            "eval_tampered",
            tamper_summary,
            status="error",
            data={
                "problem_id": problem_id,
                "tampered_files": tampered_all,
                "test_tampered": tampered_tests,
                "gate": effective_gate,
            },
        )
        restored_files = _restore_targets(root, backup_map)
        cleaned_created = (
            _cleanup_unexpected_created_files(root, unexpected_changes["created"])
            if cleanup_unexpected_created
            else []
        )
        _cleanup_snapshot(root, controller_dir=controller_dir)
        recovery_summary = _build_recovery_summary(
            restored_files,
            unexpected_changes,
            reverted=True,
            cleaned_created=cleaned_created,
        )
        entry = append_entry(
            ledger_path,
            {
                "problem_id": problem_id,
                "stack_tags": stack_tags or [],
                "model": model,
                "context": context,
                "target": target_display,
                "rationale": rationale,
                "predicted_outcome": predicted_outcome,
                "observed_outcome": tamper_summary,
                "baseline_score": baseline_score,
                "candidate_score": 0.0,
                "verdict": "Rejected",
                "notes": (
                    f"Auto-reverted to snapshot ({violation_label.lower()}: {tamper_list}). "
                    "Pass --allow-eval-change explicitly if updating evaluator scripts or existing tests is intentional."
                ),
                "eval_duration_ms": 0,
                "eval_exit_code": None,
                "gate": effective_gate,
                "reverted": True,
                "files_changed": changed_count,
                "lines_added": total_lines_added,
                "lines_removed": total_lines_removed,
                "failure_signatures": block_tags,
                "blocking_failures": block_tags,
            },
        )
        emit_event(
            root,
            "decision",
            "rejected",
            f"{entry['id']} Rejected (integrity tampered: {tamper_list}) for {problem_id}",
            status="rejected",
            data={
                "id": entry["id"],
                "problem_id": problem_id,
                "verdict": "Rejected",
                "reverted": True,
                "gate": effective_gate,
                "baseline_score": baseline_score,
                "candidate_score": 0.0,
                "score_delta": entry["score_delta"],
                "target": target_display,
                "rationale": rationale,
                "evaluator_tampered": tampered_all,
                "test_tampered": tampered_tests,
                "recovery_summary": recovery_summary,
            },
        )
        recorded = record_global_lesson(entry, home_dir=home_dir) if global_log else None
        result: dict[str, Any] = {
            "verdict": "Rejected",
            "gate": effective_gate,
            "reverted": True,
            "baseline_score": baseline_score,
            "candidate_score": 0.0,
            "score_delta": entry["score_delta"],
            "unexpected_changes": unexpected_changes,
            "recovery_summary": recovery_summary,
            "evaluator_tampered": tampered_all,
            "test_tampered": tampered_tests,
            "blocking_failures": block_tags,
            "global_lesson_recorded": recorded is not None,
            "sim_entry": entry,
        }
        if auto_export:
            from crsi_kit.workspace_sync import export_sync_bundle

            result["sync_export"] = export_sync_bundle(ledger_path)
        return result

    from crsi_kit.stack_detector import is_eval_cache_allowed

    effective_timeout = timeout if timeout is not None else int(state.get("timeout", DEFAULT_TIMEOUT_SECONDS))
    requested_cache = bool(state.get("use_cache", False)) if use_cache is None else bool(use_cache)
    effective_cache = requested_cache and is_eval_cache_allowed(root)
    merged_extra_inputs: dict[str, Any] = dict(state.get("cache_extra_inputs") or {})
    if cache_extra_inputs:
        merged_extra_inputs.update(cache_extra_inputs)
    eval_manifest = after_manifest if after_manifest is not None else (_capture_manifest(root) if effective_cache else {})
    eval_hashes_for_cache = evaluator_hashes if isinstance(evaluator_hashes, dict) else {}
    if effective_cache and allow_eval_change:
        eval_hashes_for_cache = _capture_evaluator_hashes(root, state["eval_cmd"])
        if isinstance(state.get("fast_eval_cmd"), str) and state["fast_eval_cmd"].strip():
            eval_hashes_for_cache.update(_capture_evaluator_hashes(root, state["fast_eval_cmd"]))

    fast_eval_cmd = state.get("fast_eval_cmd")
    fast_duration_ms: int | None = None
    if isinstance(fast_eval_cmd, str) and fast_eval_cmd.strip():
        eff_fast_timeout = (
            fast_timeout
            if fast_timeout is not None
            else int(state.get("fast_timeout", DEFAULT_FAST_TIMEOUT_SECONDS))
        )
        emit_event(
            root,
            "evaluate",
            "fast_eval_started",
            f"Running Tier 1 fast evaluator: {fast_eval_cmd}",
            status="running",
            data={"fast_eval_cmd": fast_eval_cmd, "problem_id": problem_id, "eval_tier": "fast"},
        )
        fast_res, fast_cache_hit = _run_evaluator_with_cache(
            root,
            fast_eval_cmd,
            timeout=eff_fast_timeout,
            manifest=eval_manifest,
            evaluator_hashes=eval_hashes_for_cache,
            use_cache=effective_cache,
            extra_inputs=merged_extra_inputs,
        )
        fast_duration_ms = fast_res.duration_ms
        fast_failed = _fast_eval_regressed(
            fast_res,
            state.get("fast_baseline_score"),
            state.get("fast_baseline_exit_code"),
            state.get("fast_baseline_blocking_failures"),
        )
        if fast_failed:
            emit_event(
                root,
                "evaluate",
                "eval_short_circuited",
                f"Tier 1 fast eval failed ({fast_res.summary}); skipped full evaluator",
                status="error",
                data={
                    "problem_id": problem_id,
                    "eval_tier": "fast",
                    "cache_hit": fast_cache_hit,
                    "fast_score": fast_res.score,
                    "exit_code": fast_res.exit_code,
                    "blocking_failures": fast_res.blocking_failures,
                    "summary": fast_res.summary,
                },
            )
            restored_files = _restore_targets(root, backup_map)
            cleaned_created = (
                _cleanup_unexpected_created_files(root, unexpected_changes["created"])
                if cleanup_unexpected_created
                else []
            )
            _cleanup_snapshot(root, controller_dir=controller_dir)
            short_recovery = _build_recovery_summary(
                restored_files,
                unexpected_changes,
                reverted=True,
                cleaned_created=cleaned_created,
            )
            short_notes = [
                f"Short-circuited at Tier 1 fast eval (skipped full eval; gate={effective_gate}). Auto-reverted to snapshot."
            ]
            if fast_res.blocking_failures:
                short_notes.append(
                    f"Blocked by critical failure(s): {', '.join(fast_res.blocking_failures)}."
                )
            unexpected_flat = (
                unexpected_changes["modified"]
                + unexpected_changes["created"]
                + unexpected_changes["deleted"]
            )
            if unexpected_flat:
                short_notes.append(
                    f"Warning: non-target files changed ({', '.join(unexpected_flat[:5])}) and were not in --target backup."
                )
            entry = append_entry(
                ledger_path,
                {
                    "problem_id": problem_id,
                    "stack_tags": stack_tags or [],
                    "model": model,
                    "context": context,
                    "target": target_display,
                    "rationale": rationale,
                    "predicted_outcome": predicted_outcome,
                    "observed_outcome": f"[Tier 1 fast eval] {fast_res.summary}",
                    "baseline_score": baseline_score,
                    "candidate_score": fast_res.score,
                    "verdict": "Rejected",
                    "notes": " ".join(short_notes),
                    "eval_duration_ms": fast_res.duration_ms,
                    "eval_exit_code": fast_res.exit_code,
                    "gate": effective_gate,
                    "reverted": True,
                    "files_changed": changed_count,
                    "lines_added": total_lines_added,
                    "lines_removed": total_lines_removed,
                    "failure_signatures": fast_res.failure_signatures,
                    "blocking_failures": fast_res.blocking_failures,
                },
            )
            emit_event(
                root,
                "decision",
                "rejected",
                f"{entry['id']} Rejected at Tier 1 fast eval ({fast_res.summary}) for {problem_id}",
                status="rejected",
                data={
                    "id": entry["id"],
                    "problem_id": problem_id,
                    "verdict": "Rejected",
                    "reverted": True,
                    "eval_tier": "fast",
                    "short_circuited": True,
                    "cache_hit": fast_cache_hit,
                    "gate": effective_gate,
                    "baseline_score": baseline_score,
                    "candidate_score": fast_res.score,
                    "score_delta": entry["score_delta"],
                    "target": target_display,
                    "rationale": rationale,
                    "blocking_failures": fast_res.blocking_failures,
                    "recovery_summary": short_recovery,
                },
            )
            recorded = record_global_lesson(entry, home_dir=home_dir) if global_log else None
            short_result: dict[str, Any] = {
                "verdict": "Rejected",
                "gate": effective_gate,
                "reverted": True,
                "eval_tier": "fast",
                "short_circuited": True,
                "cache_hit": fast_cache_hit,
                "fast_eval_duration_ms": fast_res.duration_ms,
                "baseline_score": baseline_score,
                "candidate_score": fast_res.score,
                "score_delta": entry["score_delta"],
                "unexpected_changes": unexpected_changes,
                "recovery_summary": short_recovery,
                "evaluator_tampered": [],
                "test_tampered": [],
                "blocking_failures": fast_res.blocking_failures,
                "global_lesson_recorded": recorded is not None,
                "sim_entry": entry,
            }
            if auto_export:
                from crsi_kit.workspace_sync import export_sync_bundle

                short_result["sync_export"] = export_sync_bundle(ledger_path)
            return short_result

        emit_event(
            root,
            "evaluate",
            "fast_eval_passed",
            f"Tier 1 fast eval passed ({fast_res.summary}); proceeding to full evaluator",
            status="ok",
            data={
                "problem_id": problem_id,
                "eval_tier": "fast",
                "cache_hit": fast_cache_hit,
                "fast_score": fast_res.score,
                "duration_ms": fast_res.duration_ms,
            },
        )

    emit_event(
        root,
        "evaluate",
        "eval_started",
        f"Running evaluator: {state['eval_cmd']}",
        status="running",
        data={"eval_cmd": state["eval_cmd"], "problem_id": problem_id, "eval_tier": "full"},
    )
    candidate, cache_hit = _run_evaluator_with_cache(
        root,
        state["eval_cmd"],
        timeout=effective_timeout,
        manifest=eval_manifest,
        evaluator_hashes=eval_hashes_for_cache,
        use_cache=effective_cache,
        extra_inputs=merged_extra_inputs,
    )

    improved = (
        candidate.score >= baseline_score
        if effective_gate == "no-regress"
        else candidate.score > baseline_score
    )
    has_blocking = bool(candidate.blocking_failures)
    passed_gate = improved and candidate.exit_code == 0 and not has_blocking
    verdict = "Accepted" if passed_gate else "Rejected"

    emit_event(
        root,
        "evaluate",
        "eval_finished",
        f"{candidate.summary} (gate={effective_gate}, exit={candidate.exit_code})",
        status="ok" if passed_gate else "error",
        data={
            "problem_id": problem_id,
            "baseline_score": baseline_score,
            "candidate_score": candidate.score,
            "exit_code": candidate.exit_code,
            "gate": effective_gate,
            "summary": candidate.summary,
            "blocking_failures": candidate.blocking_failures,
            "stdout_preview": candidate.stdout[-800:],
            "stderr_preview": candidate.stderr[-800:],
        },
    )

    reverted = False
    restored_files: list[str] = []
    cleaned_created: list[str] = []
    if verdict == "Rejected":
        restored_files = _restore_targets(root, backup_map)
        if cleanup_unexpected_created:
            cleaned_created = _cleanup_unexpected_created_files(root, unexpected_changes["created"])
        reverted = True
    _cleanup_snapshot(root, controller_dir=controller_dir)
    recovery_summary = _build_recovery_summary(
        restored_files,
        unexpected_changes,
        reverted=reverted,
        cleaned_created=cleaned_created,
    )

    notes_parts = [
        f"Auto-reverted to snapshot (gate={effective_gate})."
        if reverted
        else f"Kept candidate edit (gate={effective_gate})."
    ]
    if has_blocking:
        notes_parts.append(
            f"Blocked by critical failure(s): {', '.join(candidate.blocking_failures)}."
        )
    unexpected_flat = (
        unexpected_changes["modified"]
        + unexpected_changes["created"]
        + unexpected_changes["deleted"]
    )
    if unexpected_flat:
        notes_parts.append(
            f"Warning: non-target files changed ({', '.join(unexpected_flat[:5])}) and were not in --target backup."
        )
    if eval_changed:
        all_eval_changed = sorted(set(changed_evaluators + changed_tests))
        notes_parts.append(f"[eval_changed=true: {', '.join(all_eval_changed)}]")

    entry = append_entry(
        ledger_path,
        {
            "problem_id": problem_id,
            "stack_tags": stack_tags or [],
            "model": model,
            "context": context,
            "target": target_display,
            "rationale": rationale,
            "predicted_outcome": predicted_outcome,
            "observed_outcome": candidate.summary,
            "baseline_score": baseline_score,
            "candidate_score": candidate.score,
            "verdict": verdict,
            "notes": " ".join(notes_parts),
            "eval_duration_ms": candidate.duration_ms,
            "eval_exit_code": candidate.exit_code,
            "gate": effective_gate,
            "reverted": reverted,
            "files_changed": changed_count,
            "lines_added": total_lines_added,
            "lines_removed": total_lines_removed,
            "failure_signatures": candidate.failure_signatures,
            "blocking_failures": candidate.blocking_failures,
        },
    )
    emit_event(
        root,
        "decision",
        verdict.lower(),
        f"{entry['id']} {verdict} ({baseline_score:.3f} -> {candidate.score:.3f}) for {problem_id}",
        status="accepted" if verdict == "Accepted" else "rejected",
        data={
            "id": entry["id"],
            "problem_id": problem_id,
            "verdict": verdict,
            "reverted": reverted,
            "gate": effective_gate,
            "baseline_score": baseline_score,
            "candidate_score": candidate.score,
            "score_delta": entry["score_delta"],
            "target": target_display,
            "rationale": rationale,
            "blocking_failures": candidate.blocking_failures,
            "recovery_summary": recovery_summary,
        },
    )
    recorded = record_global_lesson(entry, home_dir=home_dir) if global_log else None
    result = {
        "verdict": verdict,
        "gate": effective_gate,
        "eval_changed": eval_changed,
        "reverted": reverted,
        "eval_tier": "full",
        "short_circuited": False,
        "cache_hit": cache_hit,
        "fast_eval_duration_ms": fast_duration_ms,
        "baseline_score": baseline_score,
        "candidate_score": candidate.score,
        "score_delta": entry["score_delta"],
        "unexpected_changes": unexpected_changes,
        "recovery_summary": recovery_summary,
        "evaluator_tampered": [],
        "test_tampered": [],
        "blocking_failures": candidate.blocking_failures,
        "global_lesson_recorded": recorded is not None,
        "sim_entry": entry,
    }
    if auto_export:
        from crsi_kit.workspace_sync import export_sync_bundle

        result["sync_export"] = export_sync_bundle(ledger_path)
    return result


def run_cycle(
    project_dir: str | Path,
    targets: list[str | Path],
    eval_cmd: str,
    edit_fn: Callable[[], None],
    problem_id: str,
    model: str,
    rationale: str,
    predicted_outcome: str,
    context: str = "CRSI automated cycle",
    allow_tie: bool = False,
    force_duplicate: bool = False,
    stack_tags: list[str] | None = None,
    gate: str = "auto",
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
    replace: bool = False,
    global_log: bool = True,
    auto_export: bool = False,
    home_dir: str | Path | None = None,
    allow_eval_change: bool = False,
    fast_eval_cmd: str | None = None,
    fast_timeout: int = DEFAULT_FAST_TIMEOUT_SECONDS,
    use_cache: bool = False,
    controller_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Execute a complete atomic CRSI cycle in Python."""
    snapshot_baseline(
        project_dir,
        targets,
        eval_cmd,
        replace=replace,
        timeout=timeout,
        fast_eval_cmd=fast_eval_cmd,
        fast_timeout=fast_timeout,
        use_cache=use_cache,
        controller_dir=controller_dir,
    )
    try:
        edit_fn()
    except Exception:
        root = Path(project_dir).resolve()
        state_file = root / STATE_FILENAME
        if state_file.exists():
            state = _load_snapshot_state(root, controller_dir=controller_dir)
            _restore_targets(root, state["backups"])
            _cleanup_snapshot(root, controller_dir=controller_dir)
        raise
    return evaluate_and_select(
        project_dir=project_dir,
        problem_id=problem_id,
        model=model,
        rationale=rationale,
        predicted_outcome=predicted_outcome,
        context=context,
        allow_tie=allow_tie,
        force_duplicate=force_duplicate,
        stack_tags=stack_tags,
        gate=gate,
        timeout=timeout,
        global_log=global_log,
        auto_export=auto_export,
        home_dir=home_dir,
        allow_eval_change=allow_eval_change,
        fast_timeout=fast_timeout,
        use_cache=use_cache,
        controller_dir=controller_dir,
    )


def _build_cli() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run CRSI Proposer->Evaluator->Selector cycles.")
    parser.add_argument("--project-dir", default=".", help="Project root containing sim_ledger.json")
    parser.add_argument(
        "--controller-dir",
        default=None,
        help="Out-of-workspace directory storing HMAC-verified controller session state (defaults to $CRSI_CONTROLLER_DIR or ~/.crsi)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_snap = sub.add_parser("snapshot", help="Backup targets and record baseline eval score")
    p_snap.add_argument("--target", nargs="+", required=True, help="Target harness file(s)")
    p_snap.add_argument(
        "--eval-cmd",
        default=None,
        help="Full evaluator command (Tier 2; defaults to [tool.crsi] eval_cmd or stack recommendation)",
    )
    p_snap.add_argument("--fast-eval-cmd", default=None, help="Optional fast Tier 1 pre-flight command (short-circuits full eval on failure)")
    p_snap.add_argument("--fast-timeout", type=int, default=DEFAULT_FAST_TIMEOUT_SECONDS, help="Fast evaluator timeout in seconds")
    p_snap.add_argument("--cache-eval", action="store_true", help="Enable opt-in content-hash caching (deterministic local evaluators only)")
    p_snap.add_argument(
        "--cache-extra-input",
        action="append",
        default=None,
        help="Repeatable KEY=VALUE extra fingerprint input for --cache-eval (e.g. DB_SCHEMA=v3)",
    )
    p_snap.add_argument("--replace", action="store_true", help="Overwrite an existing active snapshot")
    p_snap.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SECONDS, help="Evaluator timeout in seconds")
    p_snap.add_argument("--problem-id", default=None, help="Optional problem_id for pre-edit SIM duplicate check")
    p_snap.add_argument("--rationale", default=None, help="Optional rationale for pre-edit SIM duplicate check")

    p_eval = sub.add_parser("evaluate", help="Evaluate edited targets, accept/revert, and log to SIM")
    p_eval.add_argument("--problem-id", required=True)
    p_eval.add_argument("--model", required=True)
    p_eval.add_argument("--rationale", required=True)
    p_eval.add_argument("--predicted", required=True)
    p_eval.add_argument("--context", default="CRSI cycle")
    p_eval.add_argument(
        "--gate",
        choices=VALID_GATES,
        default="auto",
        help="Acceptance rule: auto (no-regress at 1.0, improve otherwise), improve (>), or no-regress (>=)",
    )
    p_eval.add_argument("--allow-tie", action="store_true", help="Alias for --gate no-regress")
    p_eval.add_argument("--force-duplicate", action="store_true")
    p_eval.add_argument("--stack-tags", nargs="*", default=None, help="Stack tags (e.g., typescript supabase)")
    p_eval.add_argument("--timeout", type=int, default=None, help="Override snapshot evaluator timeout in seconds")
    p_eval.add_argument("--fast-timeout", type=int, default=None, help="Override fast evaluator timeout in seconds")
    p_eval.add_argument("--cache-eval", action="store_true", default=None, help="Enable opt-in content-hash caching (deterministic local evaluators only)")
    p_eval.add_argument(
        "--cache-extra-input",
        action="append",
        default=None,
        help="Repeatable KEY=VALUE extra fingerprint input for --cache-eval",
    )
    p_eval.add_argument("--no-global-log", action="store_true", help="Skip appending sanitized lesson to ~/.crsi/lessons.jsonl")
    p_eval.add_argument("--auto-export", action="store_true", help="Refresh .crsi_sync/ export bundle after logging")
    p_eval.add_argument(
        "--allow-eval-change",
        action="store_true",
        help="Allow evaluator script or existing test modifications during this cycle (otherwise rejected as tampering)",
    )
    p_eval.add_argument(
        "--cleanup-unexpected-created",
        action="store_true",
        help="When rejected, automatically remove newly created regular files outside --target",
    )

    sub.add_parser("status", help="Show active snapshot status")
    p_abort = sub.add_parser("abort", help="Restore active snapshot backups and clear pending state")
    p_abort.add_argument(
        "--from-controller",
        action="store_true",
        help="Restore target files directly from off-workspace controller backups (when .crsi_state.json or .crsi_backups/ was tampered)",
    )

    p_cache = sub.add_parser("cache", help="Inspect or clear the local content-hash eval cache")
    p_cache.add_argument("action", choices=("status", "clear"), help="Cache action")

    p_wt = sub.add_parser("worktree", help="Run isolated multi-file CRSI cycles in a detached Git worktree")
    wt_sub = p_wt.add_subparsers(dest="wt_command", required=True)

    p_wt_start = wt_sub.add_parser("start", help="Create isolated Git worktree and record baseline")
    p_wt_start.add_argument(
        "--eval-cmd",
        default=None,
        help="Full evaluator command (defaults to [tool.crsi] eval_cmd or stack recommendation)",
    )
    p_wt_start.add_argument("--fast-eval-cmd", default=None, help="Optional Tier 1 fast pre-flight command")
    p_wt_start.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SECONDS)
    p_wt_start.add_argument("--fast-timeout", type=int, default=DEFAULT_FAST_TIMEOUT_SECONDS)
    p_wt_start.add_argument("--replace", action="store_true", help="Replace an existing active worktree session")
    p_wt_start.add_argument(
        "--reuse-verified-head",
        action="store_true",
        help="Skip redundant full baseline eval when clean HEAD matches the latest Accepted full-verified SIM commit",
    )

    wt_sub.add_parser("status", help="Show active Git worktree session status")
    p_wt_abort = wt_sub.add_parser("abort", help="Discard isolated worktree without modifying main workspace")
    p_wt_abort.add_argument(
        "--from-controller",
        action="store_true",
        help="Use authoritative off-workspace controller state when .crsi_worktree_state.json was tampered/deleted",
    )

    p_wt_eval = wt_sub.add_parser("evaluate", help="Evaluate worktree edits, promote on Accepted or discard on Rejected")
    p_wt_eval.add_argument("--problem-id", required=True)
    p_wt_eval.add_argument("--model", required=True)
    p_wt_eval.add_argument("--rationale", required=True)
    p_wt_eval.add_argument("--predicted", required=True)
    p_wt_eval.add_argument("--context", default="CRSI worktree cycle")
    p_wt_eval.add_argument("--gate", choices=VALID_GATES, default="auto")
    p_wt_eval.add_argument("--allow-tie", action="store_true")
    p_wt_eval.add_argument("--force-duplicate", action="store_true")
    p_wt_eval.add_argument("--stack-tags", nargs="*", default=None)
    p_wt_eval.add_argument("--timeout", type=int, default=None)
    p_wt_eval.add_argument("--fast-timeout", type=int, default=None)
    p_wt_eval.add_argument("--no-global-log", action="store_true")
    p_wt_eval.add_argument("--allow-eval-change", action="store_true")
    p_wt_eval.add_argument("--force-promote", action="store_true", help="Overwrite files changed in main while worktree was active")
    p_wt_eval.add_argument(
        "--verify-against-head-tests",
        action="store_true",
        help="Run verification against an immutable HEAD copy of eval_suite/ and tests/ overlaid onto candidate code",
    )

    p_base = sub.add_parser("baseline", help="Run evaluator only and log a Baseline entry")
    p_base.add_argument("--target", required=True, help="Target file label")
    p_base.add_argument("--eval-cmd", required=True)
    p_base.add_argument("--problem-id", default="BASELINE")
    p_base.add_argument("--model", required=True)
    p_base.add_argument("--context", default="Initial baseline")
    p_base.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SECONDS, help="Evaluator timeout in seconds")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_cli().parse_args(argv)
    root = Path(args.project_dir).resolve()
    ctrl_dir = args.controller_dir

    if args.command == "snapshot":
        state = snapshot_baseline(
            root,
            args.target,
            args.eval_cmd,
            replace=args.replace,
            timeout=args.timeout,
            problem_id=args.problem_id,
            rationale=args.rationale,
            fast_eval_cmd=args.fast_eval_cmd,
            fast_timeout=args.fast_timeout,
            use_cache=args.cache_eval,
            cache_extra_inputs=_parse_cache_extra_inputs(args.cache_extra_input),
            controller_dir=ctrl_dir,
        )
        # Omit large manifest map from stdout for readability
        printable = {k: v for k, v in state.items() if k != "manifest"}
        printable["tracked_files"] = len(state.get("manifest") or {})
        print(json.dumps(printable, indent=2))
        return 0

    if args.command == "evaluate":
        result = evaluate_and_select(
            project_dir=root,
            problem_id=args.problem_id,
            model=args.model,
            rationale=args.rationale,
            predicted_outcome=args.predicted,
            context=args.context,
            allow_tie=args.allow_tie,
            force_duplicate=args.force_duplicate,
            stack_tags=args.stack_tags,
            gate=args.gate,
            timeout=args.timeout,
            global_log=not args.no_global_log,
            auto_export=args.auto_export,
            allow_eval_change=args.allow_eval_change,
            fast_timeout=args.fast_timeout,
            use_cache=args.cache_eval,
            cleanup_unexpected_created=args.cleanup_unexpected_created,
            cache_extra_inputs=_parse_cache_extra_inputs(args.cache_extra_input),
            controller_dir=ctrl_dir,
        )
        print(json.dumps(result, indent=2))
        return 0

    if args.command == "status":
        print(json.dumps(get_snapshot_status(root, controller_dir=ctrl_dir), indent=2))
        return 0

    if args.command == "abort":
        print(json.dumps(abort_snapshot(root, controller_dir=ctrl_dir, from_controller=args.from_controller), indent=2))
        return 0

    if args.command == "cache":
        out = cache_stats(root) if args.action == "status" else clear_eval_cache(root)
        print(json.dumps(out, indent=2))
        return 0

    if args.command == "worktree":
        from crsi_kit.git_isolation import (
            abort_worktree_session,
            create_worktree_session,
            evaluate_worktree_session,
            get_worktree_status,
        )

        if args.wt_command == "start":
            resolved_wt_eval, resolved_wt_fast = _resolve_default_eval_commands(root, args.eval_cmd, args.fast_eval_cmd)
            wt_state = create_worktree_session(
                root,
                resolved_wt_eval,
                fast_eval_cmd=resolved_wt_fast,
                timeout=args.timeout,
                fast_timeout=args.fast_timeout,
                replace=args.replace,
                reuse_verified_head=args.reuse_verified_head,
                controller_dir=ctrl_dir,
            )
            printable = {k: v for k, v in wt_state.items() if k not in ("baseline_manifest", "main_manifest")}
            print(json.dumps(printable, indent=2))
            return 0
        if args.wt_command == "status":
            print(json.dumps(get_worktree_status(root, controller_dir=ctrl_dir), indent=2))
            return 0
        if args.wt_command == "abort":
            print(json.dumps(abort_worktree_session(root, controller_dir=ctrl_dir, from_controller=args.from_controller), indent=2))
            return 0
        if args.wt_command == "evaluate":
            res = evaluate_worktree_session(
                root,
                problem_id=args.problem_id,
                model=args.model,
                rationale=args.rationale,
                predicted_outcome=args.predicted,
                context=args.context,
                allow_tie=args.allow_tie,
                force_duplicate=args.force_duplicate,
                stack_tags=args.stack_tags,
                gate=args.gate,
                timeout=args.timeout,
                fast_timeout=args.fast_timeout,
                global_log=not args.no_global_log,
                allow_eval_change=args.allow_eval_change,
                force_promote=args.force_promote,
                verify_against_head_tests=args.verify_against_head_tests,
                controller_dir=ctrl_dir,
            )
            print(json.dumps(res, indent=2))
            return 0

    if args.command == "baseline":
        init_ledger(root)
        res = run_evaluator(args.eval_cmd, root, timeout=args.timeout)
        entry = append_entry(
            root / "sim_ledger.json",
            {
                "problem_id": args.problem_id,
                "model": args.model,
                "context": args.context,
                "target": args.target,
                "rationale": "Record initial benchmark baseline before edits",
                "predicted_outcome": "Establish reproducible starting score",
                "observed_outcome": res.summary,
                "baseline_score": res.score,
                "candidate_score": res.score,
                "verdict": "Baseline",
                "eval_duration_ms": res.duration_ms,
                "eval_exit_code": res.exit_code,
                "failure_signatures": res.failure_signatures,
                "blocking_failures": res.blocking_failures,
            },
        )
        print(json.dumps(entry, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
