"""v0.9.2 Phase 3 tests: parallel eval_suite discovery, fail-closed reporting, and --workers parity."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

try:
    from tests._test_isolation import IsolatedCRSITestCase
except ImportError:
    from _test_isolation import IsolatedCRSITestCase


REPO_ROOT = Path(__file__).resolve().parent.parent


class TestV092EvalSpeed(IsolatedCRSITestCase):
    def _seed_mini_repo(self, root: Path, *, fail_second: bool = False) -> Path:
        (root / "eval_suite").mkdir(parents=True)
        (root / "crsi_kit").mkdir(parents=True)
        (root / "tests").mkdir(parents=True)
        shutil.copy2(REPO_ROOT / "eval_suite" / "eval.py", root / "eval_suite" / "eval.py")
        (root / "crsi_kit" / "__init__.py").write_text('__version__ = "0.0.0-speed-test"\n', encoding="utf-8")
        (root / "tests" / "test_alpha.py").write_text(
            "import unittest\n"
            "class Alpha(unittest.TestCase):\n"
            "    def test_ok(self):\n"
            "        self.assertEqual(1 + 1, 2)\n",
            encoding="utf-8",
        )
        second_assert = "self.assertEqual(1, 2)" if fail_second else "self.assertEqual(2 + 2, 4)"
        (root / "tests" / "test_beta.py").write_text(
            "import unittest\n"
            "class Beta(unittest.TestCase):\n"
            "    def test_check(self):\n"
            f"        {second_assert}\n",
            encoding="utf-8",
        )
        return root

    def test_parallel_discovery_passes_and_matches_serial_parity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = self._seed_mini_repo(Path(tmp) / "pass_repo", fail_second=False)
            for workers in (2, 1):
                proc = subprocess.run(
                    [sys.executable, str(repo / "eval_suite" / "eval.py"), "--skip-readiness", "--workers", str(workers)],
                    cwd=str(repo),
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    timeout=60,
                )
                self.assertEqual(proc.returncode, 0, msg=proc.stderr or proc.stdout)
                payload = json.loads(proc.stdout.strip().splitlines()[-1])
                self.assertEqual(payload["score"], 1.0)
                self.assertIs(payload["passed"], True)
                self.assertEqual(payload["passed_checks"], payload["total_checks"])
                unit_check = next(c for c in payload["checks"] if c["name"] == "unit_tests")
                self.assertTrue(unit_check["passed"])
                if workers == 2:
                    self.assertIn("2 modules", str(unit_check["detail"]))

    def test_parallel_eval_fails_closed_when_any_module_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = self._seed_mini_repo(Path(tmp) / "fail_repo", fail_second=True)
            proc = subprocess.run(
                [sys.executable, str(repo / "eval_suite" / "eval.py"), "--skip-readiness", "--workers", "2"],
                cwd=str(repo),
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=60,
            )
            self.assertNotEqual(proc.returncode, 0)
            payload = json.loads(proc.stdout.strip().splitlines()[-1])
            self.assertLess(payload["score"], 1.0)
            unit_check = next(c for c in payload["checks"] if c["name"] == "unit_tests")
            self.assertFalse(unit_check["passed"])
            self.assertIn("test_beta.py", str(unit_check["detail"]))


if __name__ == "__main__":
    unittest.main()
