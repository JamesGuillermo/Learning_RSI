"""Plan 13 E2E Reachability Gate (AST + import caller scanner).

Prevents dead "automatic" modules that pass unit tests while having zero
production callers in CLI, MCP, UI, or `loop_runner.py`.

Wave 1 (`13.1`): verifies the AST reachability scanner, Wave 1 module contracts
(`user_taste.py`, `plan13/**` CI trigger), and scaffolds the Wave 3 strict
contract. Phase `13.3` flips `ENFORCE_WAVE3_REACHABILITY = True` to hard-fail
on any unwired Plan 13 symbol.
"""

from __future__ import annotations

import ast
from pathlib import Path
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
CRSI_KIT_DIR = REPO_ROOT / "crsi_kit"

# Flipped to True in Phase 13.3 once CLI, MCP, loop_runner, and UI wiring lands.
ENFORCE_WAVE3_REACHABILITY = False

WAVE3_REQUIRED_CALLERS: tuple[tuple[str, str], ...] = (
    ("crsi_kit.skill_registry", "harden_skill"),
    ("crsi_kit.skill_compiler", "compile_workflow_skill"),
    ("crsi_kit.skill_compiler", "compile_hardened_skill"),
    ("crsi_kit.skill_lifecycle", "evaluate_skill_lifecycle"),
    ("crsi_kit.user_taste", "load_user_taste"),
    ("crsi_kit.external_skills", "search_external_skills"),
    ("crsi_kit.handoff", "build_handoff_bundle"),
    ("crsi_kit.skill_dashboard", "build_skill_dashboard_payload"),
)


def _module_name_for(py_file: Path, pkg_root: Path) -> str:
    rel = py_file.relative_to(pkg_root.parent).with_suffix("")
    return ".".join(rel.parts)


def find_production_callers(
    target_module: str,
    symbol: str,
    pkg_dir: Path = CRSI_KIT_DIR,
) -> list[str]:
    """Return sorted production module names in `pkg_dir` that import and call `symbol`."""
    callers: list[str] = []
    target_short = target_module.rsplit(".", 1)[-1]

    for py_file in sorted(pkg_dir.glob("*.py")):
        mod_name = _module_name_for(py_file, pkg_dir)
        if mod_name == target_module:
            continue
        source = py_file.read_text(encoding="utf-8", errors="replace")
        try:
            tree = ast.parse(source, filename=str(py_file))
        except SyntaxError:
            continue

        direct_aliases: set[str] = set()
        module_aliases: set[str] = set()

        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                if node.module == target_module:
                    for alias in node.names:
                        if alias.name == symbol:
                            direct_aliases.add(alias.asname or alias.name)
                elif node.module == target_module.rsplit(".", 1)[0]:
                    for alias in node.names:
                        if alias.name == target_short:
                            module_aliases.add(alias.asname or alias.name)
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == target_module:
                        module_aliases.add(alias.asname or target_module)

        if not direct_aliases and not module_aliases:
            continue

        called = False
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if isinstance(func, ast.Name) and func.id in direct_aliases:
                called = True
                break
            if isinstance(func, ast.Attribute) and func.attr == symbol:
                if isinstance(func.value, ast.Name) and func.value.id in module_aliases:
                    called = True
                    break
        if called:
            callers.append(mod_name)

    return sorted(callers)


class TestPlan13Reachability(unittest.TestCase):
    def test_wave1_user_taste_contract_and_stdlib_only(self) -> None:
        taste_path = CRSI_KIT_DIR / "user_taste.py"
        self.assertTrue(taste_path.is_file(), "crsi_kit/user_taste.py must exist in Wave 1.")
        lines = taste_path.read_text(encoding="utf-8").splitlines()
        self.assertLessEqual(len(lines), 320, f"user_taste.py exceeded 320L Wave 1 budget ({len(lines)}L).")

        tree = ast.parse("\n".join(lines), filename=str(taste_path))
        exported_defs = {
            node.name for node in tree.body if isinstance(node, ast.FunctionDef)
        }
        required_api = {
            "resolve_taste_paths",
            "default_user_taste",
            "load_user_taste",
            "save_user_taste",
            "update_user_taste",
            "reset_user_taste",
            "format_taste_for_orient",
        }
        self.assertTrue(required_api.issubset(exported_defs), f"Missing API: {required_api - exported_defs}")

        # Verify scanner finds real production dependency from user_taste -> sim_store.sanitize_text
        callers = find_production_callers("crsi_kit.sim_store", "sanitize_text")
        self.assertIn("crsi_kit.user_taste", callers)

    def test_wave1_ci_workflow_triggers_on_plan13_branches(self) -> None:
        ci_text = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        self.assertIn("plan13/**", ci_text)

    def test_ast_reachability_scanner_detects_direct_attr_and_dead_symbols(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            pkg = Path(td) / "demo_pkg"
            pkg.mkdir(parents=True, exist_ok=True)
            (pkg / "__init__.py").write_text("", encoding="utf-8")
            (pkg / "provider.py").write_text(
                "def live_direct():\n    return 1\n\n"
                "def live_attr():\n    return 2\n\n"
                "def dead_symbol():\n    return 3\n",
                encoding="utf-8",
            )
            (pkg / "caller_a.py").write_text(
                "from demo_pkg.provider import live_direct as ld\n"
                "def run():\n    return ld()\n",
                encoding="utf-8",
            )
            (pkg / "caller_b.py").write_text(
                "from demo_pkg import provider\n"
                "def run():\n    return provider.live_attr()\n",
                encoding="utf-8",
            )
            self.assertEqual(
                find_production_callers("demo_pkg.provider", "live_direct", pkg_dir=pkg),
                ["demo_pkg.caller_a"],
            )
            self.assertEqual(
                find_production_callers("demo_pkg.provider", "live_attr", pkg_dir=pkg),
                ["demo_pkg.caller_b"],
            )
            self.assertEqual(
                find_production_callers("demo_pkg.provider", "dead_symbol", pkg_dir=pkg),
                [],
            )

    @unittest.skipUnless(
        ENFORCE_WAVE3_REACHABILITY,
        "Strict Plan 13 E2E reachability activates in Phase 13.3 wiring.",
    )
    def test_wave3_all_plan13_symbols_have_production_callers(self) -> None:
        unwired: list[str] = []
        for target_mod, symbol in WAVE3_REQUIRED_CALLERS:
            callers = find_production_callers(target_mod, symbol)
            if not callers:
                unwired.append(f"{target_mod}:{symbol}")
        self.assertEqual(
            unwired,
            [],
            f"Dead/unwired Plan 13 symbol(s) with zero production callers: {unwired}",
        )


if __name__ == "__main__":
    unittest.main()
