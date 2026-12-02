"""Detect project technology stacks, package managers, and CRSI evaluator commands."""

from __future__ import annotations

import json
from pathlib import Path
import tomllib
from typing import Any


def load_project_eval_config(project_dir: str | Path) -> dict[str, str]:
    """Read optional `[tool.crsi]` evaluator overrides from pyproject.toml."""
    pyproject = Path(project_dir).resolve() / "pyproject.toml"
    if not pyproject.is_file():
        return {}
    try:
        parsed = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return {}
    tool = parsed.get("tool")
    if not isinstance(tool, dict):
        return {}
    crsi_cfg = tool.get("crsi")
    if not isinstance(crsi_cfg, dict):
        return {}
    out: dict[str, str] = {}
    for key in ("eval_cmd", "fast_eval_cmd"):
        val = crsi_cfg.get(key)
        if isinstance(val, str) and val.strip():
            out[key] = val.strip()
    return out


def is_test_protection_enabled(project_dir: str | Path) -> bool:
    """Return True unless `[tool.crsi] protect_tests = false` is explicitly configured."""
    pyproject = Path(project_dir).resolve() / "pyproject.toml"
    if not pyproject.is_file():
        return True
    try:
        parsed = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return True
    tool = parsed.get("tool")
    if not isinstance(tool, dict):
        return True
    crsi_cfg = tool.get("crsi")
    if not isinstance(crsi_cfg, dict):
        return True
    val = crsi_cfg.get("protect_tests")
    if isinstance(val, bool):
        return val
    return True


def is_eval_cache_allowed(project_dir: str | Path) -> bool:
    """Return True unless `[tool.crsi] cache_eval = false` disables eval caching for non-deterministic evaluators."""
    pyproject = Path(project_dir).resolve() / "pyproject.toml"
    if not pyproject.is_file():
        return True
    try:
        parsed = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return True
    tool = parsed.get("tool")
    if not isinstance(tool, dict):
        return True
    crsi_cfg = tool.get("crsi")
    if not isinstance(crsi_cfg, dict):
        return True
    val = crsi_cfg.get("cache_eval")
    if isinstance(val, bool):
        return val
    return True


def load_protected_evaluator_paths(project_dir: str | Path) -> list[str]:
    """Read optional `[tool.crsi.evaluator] protected_paths = [...]` declarations from pyproject.toml."""
    pyproject = Path(project_dir).resolve() / "pyproject.toml"
    if not pyproject.is_file():
        return []
    try:
        parsed = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return []
    tool = parsed.get("tool")
    if not isinstance(tool, dict):
        return []
    crsi_cfg = tool.get("crsi")
    if not isinstance(crsi_cfg, dict):
        return []
    eval_cfg = crsi_cfg.get("evaluator")
    if not isinstance(eval_cfg, dict):
        return []
    raw = eval_cfg.get("protected_paths")
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    for item in raw:
        if isinstance(item, str) and item.strip():
            norm = item.strip().replace("\\", "/").lstrip("./")
            if norm and norm not in out:
                out.append(norm)
    return out


def _read_package_json(root: Path) -> dict[str, Any]:
    pkg = root / "package.json"
    if not pkg.exists():
        return {}
    try:
        return json.loads(pkg.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _has_glob(root: Path, pattern: str) -> bool:
    for p in root.glob(pattern):
        if p.is_file():
            return True
    return False


def detect_package_manager(project_dir: str | Path) -> str:
    """Detect JS/TS package manager from lockfiles (defaults to npm)."""
    root = Path(project_dir).resolve()
    if (root / "pnpm-lock.yaml").exists():
        return "pnpm"
    if (root / "yarn.lock").exists():
        return "yarn"
    if (root / "bun.lockb").exists() or (root / "bun.lock").exists():
        return "bun"
    return "npm"


def detect_python_test_command(project_dir: str | Path) -> str | None:
    """Return a concrete Python test command if pytest or unittest suites are present."""
    root = Path(project_dir).resolve()
    has_pytest_cfg = (root / "pytest.ini").exists() or (root / "conftest.py").exists()
    if not has_pytest_cfg and (root / "pyproject.toml").exists():
        try:
            text = (root / "pyproject.toml").read_text(encoding="utf-8", errors="ignore")
            has_pytest_cfg = "[tool.pytest" in text
        except OSError:
            pass
    if not has_pytest_cfg and (root / "setup.cfg").exists():
        try:
            text = (root / "setup.cfg").read_text(encoding="utf-8", errors="ignore")
            has_pytest_cfg = "[tool:pytest]" in text
        except OSError:
            pass
    if has_pytest_cfg:
        return "pytest -q"

    tests_dir = root / "tests"
    if tests_dir.is_dir() and (_has_glob(tests_dir, "test_*.py") or _has_glob(tests_dir, "**/test_*.py")):
        return "python -m unittest discover -s tests"
    return None


def detect_stacks(project_dir: str | Path) -> list[str]:
    """Inspect project_dir and return detected stack tags."""
    root = Path(project_dir).resolve()
    if not root.exists():
        return []

    pkg = _read_package_json(root)
    deps: set[str] = set()
    for section in ("dependencies", "devDependencies", "peerDependencies"):
        sec = pkg.get(section)
        if isinstance(sec, dict):
            deps.update(str(k).lower() for k in sec.keys())

    stacks: list[str] = []

    if (root / "tsconfig.json").exists() or "typescript" in deps or _has_glob(root, "src/**/*.ts") or _has_glob(root, "*.ts"):
        stacks.append("typescript")
    if pkg or _has_glob(root, "*.js") or _has_glob(root, "src/**/*.js"):
        stacks.append("javascript")
    if "next" in deps or any((root / name).exists() for name in ("next.config.js", "next.config.mjs", "next.config.ts")):
        stacks.append("nextjs")
    if (root / "vercel.json").exists() or any(d.startswith("@vercel/") for d in deps):
        stacks.append("vercel")
    if (root / "firebase.json").exists() or (root / "firestore.rules").exists() or "firebase" in deps or "firebase-admin" in deps:
        stacks.append("firebase")
    if (root / "supabase").is_dir() or "@supabase/supabase-js" in deps:
        stacks.append("supabase")
    if (root / "convex").is_dir() or (root / "convex.json").exists() or "convex" in deps:
        stacks.append("convex")
    if (root / "appsscript.json").exists() or (root / ".clasp.json").exists() or _has_glob(root, "*.gs") or _has_glob(root, "src/*.gs"):
        stacks.append("apps_script")
    if _has_glob(root, "*.ipynb") or _has_glob(root, "**/*.ipynb"):
        stacks.append("colab")
    if (
        (root / "pyproject.toml").exists()
        or (root / "requirements.txt").exists()
        or _has_glob(root, "*.py")
        or _has_glob(root, "src/**/*.py")
    ):
        stacks.append("python")

    return stacks


def recommend_eval_command(project_dir: str | Path, stacks: list[str] | None = None) -> str:
    """Suggest the default evaluation command based on [tool.crsi], detected stacks, and scripts."""
    root = Path(project_dir).resolve()
    explicit = load_project_eval_config(root)
    if explicit.get("eval_cmd"):
        return explicit["eval_cmd"]
    detected = stacks if stacks is not None else detect_stacks(root)
    pkg = _read_package_json(root)
    scripts = pkg.get("scripts") if isinstance(pkg.get("scripts"), dict) else {}
    pm = detect_package_manager(root)

    if "test" in scripts and "no test specified" not in str(scripts["test"]).lower():
        return f"{pm} test"
    if "typescript" in detected and "typecheck" in scripts:
        return f"{pm} run typecheck"
    if "build" in scripts and ("nextjs" in detected or "typescript" in detected):
        return f"{pm} run build"
    if "python" in detected:
        py_cmd = detect_python_test_command(root)
        if py_cmd:
            return py_cmd
    return "python eval_suite/eval.py"
