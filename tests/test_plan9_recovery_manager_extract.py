"""Plan 9 Phase 9.3 extraction contract tests for crsi_kit.recovery_manager.

Verifies the canonical crsi_kit.recovery_manager subsystem boundary, identity-preserving
re-exports on crsi_kit.loop_runner, module size/stdlib bounds, copy_file_fn hook
compatibility, and lock-guarded abort_snapshot recovery.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
import sys
import tempfile
import unittest

import crsi_kit.loop_runner as loop_runner
import crsi_kit.recovery_manager as recovery_manager

try:
    from tests._test_isolation import IsolatedCRSITestCase
except ImportError:
    from _test_isolation import IsolatedCRSITestCase


REPO_ROOT = Path(__file__).resolve().parent.parent


class TestPlan9RecoveryManagerExtract(IsolatedCRSITestCase):
    """Lock the Plan 9 Phase 9.3 recovery_manager extraction and compatibility re-exports."""

    def test_public_all_and_canonical_module_ownership(self) -> None:
        expected = {
            "BACKUP_DIRNAME",
            "STATE_FILENAME",
            "_backup_targets",
            "_build_recovery_summary",
            "_cleanup_snapshot",
            "_cleanup_unexpected_created_files",
            "_ensure_storage_dir_safe",
            "_ensure_within_root",
            "_find_mutated_targets",
            "_load_snapshot_state",
            "_load_snapshot_state_raw",
            "_planned_backup_map",
            "_relative_display",
            "_restore_targets",
            "_restore_targets_from_stage",
            "_sha256_file",
            "_stage_target_backups",
            "_validate_backup_map",
            "abort_snapshot",
        }
        self.assertEqual(set(recovery_manager.__all__), expected)
        for name in expected:
            self.assertTrue(hasattr(recovery_manager, name), f"Missing export: {name}")
            obj = getattr(recovery_manager, name)
            if callable(obj):
                self.assertEqual(
                    obj.__module__,
                    "crsi_kit.recovery_manager",
                    f"Expected canonical __module__='crsi_kit.recovery_manager' for {name}, got {obj.__module__!r}",
                )

    def test_loop_runner_preserves_object_identity_for_all_recovery_symbols(self) -> None:
        for name in recovery_manager.__all__:
            self.assertIs(
                getattr(loop_runner, name),
                getattr(recovery_manager, name),
                f"crsi_kit.loop_runner.{name} drifted from crsi_kit.recovery_manager.{name}",
            )
        self.assertEqual(recovery_manager.STATE_FILENAME, ".crsi_state.json")
        self.assertEqual(recovery_manager.BACKUP_DIRNAME, ".crsi_backups")

    def test_module_size_and_zero_non_stdlib_dependencies(self) -> None:
        mod_path = REPO_ROOT / "crsi_kit" / "recovery_manager.py"
        text = mod_path.read_text(encoding="utf-8")
        line_count = len(text.splitlines())
        self.assertLessEqual(
            line_count,
            450,
            f"crsi_kit/recovery_manager.py has {line_count} lines (must be <= 450)",
        )
        tree = ast.parse(text, filename=str(mod_path))
        stdlib = sys.stdlib_module_names
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    self.assertTrue(
                        top in stdlib or top == "crsi_kit",
                        f"Non-stdlib import in recovery_manager.py: {alias.name}",
                    )
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".")[0]
                self.assertTrue(
                    top in stdlib or top == "crsi_kit",
                    f"Non-stdlib import in recovery_manager.py: {node.module}",
                )

    def test_restore_targets_supports_copy_file_fn_and_rejects_escape(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "proj"
            root.mkdir()
            target = root / "app.py"
            target.write_text("ORIG = 1\n", encoding="utf-8")

            backup_map = recovery_manager._backup_targets(root, [target])
            target.write_text("MUTATED = 2\n", encoding="utf-8")

            calls: list[tuple[Path, Path]] = []

            def _spy_copy(src: Path, dst: Path, **kw) -> None:
                calls.append((Path(src), Path(dst)))
                recovery_manager.atomic_copy_file(src, dst, **kw)

            restored = recovery_manager._restore_targets(root, backup_map, copy_file_fn=_spy_copy)
            self.assertEqual(restored, ["app.py"])
            self.assertEqual(len(calls), 1)
            self.assertEqual(target.read_text(encoding="utf-8"), "ORIG = 1\n")

            with self.assertRaises(ValueError):
                recovery_manager._validate_backup_map(root, {"../escape.py": backup_map["app.py"]})

    def test_abort_snapshot_restores_targets_and_clears_state(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "proj"
            ctrl = Path(tmp) / "ctrl"
            (root / "eval_suite").mkdir(parents=True)
            app = root / "app.py"
            app.write_text("VALUE = 10\n", encoding="utf-8")
            ev = root / "eval_suite" / "eval.py"
            ev.write_text(
                "import json\n"
                "print(json.dumps({\n"
                '  "schema": "crsi.eval.v1", "score": 1.0, "passed": True,\n'
                '  "evaluator_type": "deterministic", "eval_role": "dev_signal",\n'
                '  "checks": [{"name": "ok", "passed": True, "detail": "ok"}],\n'
                '  "blocking_failures": [], "summary": "ok",\n'
                "}))\n",
                encoding="utf-8",
            )
            ev_cmd = f'"{sys.executable}" eval_suite/eval.py'
            loop_runner.snapshot_baseline(root, ["app.py"], ev_cmd, controller_dir=ctrl)
            app.write_text("VALUE = 999\n", encoding="utf-8")

            res = recovery_manager.abort_snapshot(root, controller_dir=ctrl)
            self.assertTrue(res["aborted"])
            self.assertEqual(res["restored"], ["app.py"])
            self.assertEqual(app.read_text(encoding="utf-8"), "VALUE = 10\n")
            self.assertFalse((root / recovery_manager.STATE_FILENAME).exists())
            self.assertFalse((root / recovery_manager.BACKUP_DIRNAME).exists())


if __name__ == "__main__":
    unittest.main()
