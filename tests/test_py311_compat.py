"""Static & runtime Python 3.11 compatibility guard (prevents local Python 3.13 from shipping 3.12+ breakages)."""

from __future__ import annotations

import ast
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCAN_ROOTS = ("crsi_kit", "eval_suite", "tests", "examples", "workflows")
SKIP_DIRS = {"__pycache__", ".crsi_backups", ".crsi_worktrees", ".crsi_local", ".git", ".ruff_cache"}


def _iter_python_files() -> list[Path]:
    found: list[Path] = []
    for folder in SCAN_ROOTS:
        base = REPO_ROOT / folder
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*.py")):
            if any(part in SKIP_DIRS for part in path.parts):
                continue
            found.append(path)
    return found


def _call_name(node: ast.expr) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return ""


class TestPython311Compatibility(unittest.TestCase):
    def test_all_python_files_parse_under_python_311_grammar(self) -> None:
        errors: list[str] = []
        for path in _iter_python_files():
            rel = path.relative_to(REPO_ROOT).as_posix()
            src = path.read_text(encoding="utf-8")
            try:
                ast.parse(src, filename=rel, feature_version=(3, 11))
            except SyntaxError as exc:
                errors.append(f"{rel}:{exc.lineno}: {exc.msg}")
        self.assertEqual(errors, [], "Python 3.12+ syntax detected (project requires >=3.11):\n" + "\n".join(errors))

    def test_no_unguarded_python_312_stdlib_apis(self) -> None:
        violations: list[str] = []
        for path in _iter_python_files():
            rel = path.relative_to(REPO_ROOT).as_posix()
            if rel == "tests/test_py311_compat.py":
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel, feature_version=(3, 11))

            # Check imports of 3.12+ stdlib symbols
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module == "itertools":
                    for alias in node.names:
                        if alias.name == "batched":
                            violations.append(f"{rel}:{node.lineno}: itertools.batched requires Python 3.12+")
                elif isinstance(node, ast.Attribute) and node.attr == "batched" and isinstance(node.value, ast.Name) and node.value.id == "itertools":
                    violations.append(f"{rel}:{node.lineno}: itertools.batched requires Python 3.12+")
                elif isinstance(node, ast.Call):
                    cname = _call_name(node.func)
                    kw_names = {kw.arg for kw in node.keywords if kw.arg}
                    if cname == "NamedTemporaryFile" and "delete_on_close" in kw_names:
                        violations.append(f"{rel}:{node.lineno}: NamedTemporaryFile(delete_on_close=...) requires Python 3.12+")

            # Check shutil.rmtree(..., onexc=...) has a sibling Python 3.11 onerror= fallback in same function
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    has_onexc = False
                    has_onerror = False
                    onexc_line = node.lineno
                    for child in ast.walk(node):
                        if isinstance(child, ast.Call) and _call_name(child.func) == "rmtree":
                            kws = {kw.arg for kw in child.keywords if kw.arg}
                            if "onexc" in kws:
                                has_onexc = True
                                onexc_line = child.lineno
                            if "onerror" in kws:
                                has_onerror = True
                    if has_onexc and not has_onerror:
                        violations.append(
                            f"{rel}:{onexc_line}: shutil.rmtree(onexc=...) requires Python 3.12+; guard with sys.version_info >= (3, 12) and onerror= fallback"
                        )

        self.assertEqual(violations, [], "Unguarded Python 3.12+ stdlib usage found:\n" + "\n".join(violations))

    def test_no_pep701_fstring_conversion_whitespace(self) -> None:
        # Python 3.13's ast.parse(..., feature_version=(3, 11)) misses PEP 701
        # lexer rules like whitespace between !r/!s/!a and '}' inside f-strings.
        bad_conv = re.compile(r"![rsa]\s+\}")
        violations: list[str] = []
        for path in _iter_python_files():
            rel = path.relative_to(REPO_ROOT).as_posix()
            if rel == "tests/test_py311_compat.py":
                continue
            for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if bad_conv.search(line) and ('f"' in line or "f'" in line or "{" in line):
                    violations.append(f"{rel}:{lineno}: {line.strip()}")
        self.assertEqual(
            violations,
            [],
            "PEP 701 f-string conversion whitespace (breaks Python 3.11) found:\n" + "\n".join(violations),
        )

    def test_prepare_bench_rmtree_safe_removes_readonly_tree(self) -> None:
        bench_dir = REPO_ROOT / "examples" / "cognitive_transfer_bench"
        if str(bench_dir) not in sys.path:
            sys.path.insert(0, str(bench_dir))
        from prepare_bench import _rmtree_safe

        with tempfile.TemporaryDirectory() as tmp:
            victim = Path(tmp) / "readonly_tree"
            (victim / "sub").mkdir(parents=True)
            ro_file = victim / "sub" / "pack.idx"
            ro_file.write_text("locked", encoding="utf-8")
            os.chmod(ro_file, stat.S_IREAD)
            _rmtree_safe(victim)
            self.assertFalse(victim.exists())


if __name__ == "__main__":
    unittest.main()
