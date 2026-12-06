"""Tests for cross-window Active Plan pointer (`crsi-sim plan`) and HEAD verification freshness in `crsi-status`."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

try:
    from tests._test_isolation import IsolatedCRSITestCase
except ImportError:
    from _test_isolation import IsolatedCRSITestCase

from crsi_kit.plan_store import (
    LOCAL_PLAN_POINTER_REL,
    TRACKED_PLAN_POINTER_REL,
    clear_active_plan,
    load_active_plan,
    set_active_plan,
)
from crsi_kit.sim_store import append_entry, init_ledger
from crsi_kit.status import build_status, render_markdown


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True, check=True)


class TestPlanHandoffAndHeadFreshness(IsolatedCRSITestCase):
    def test_set_load_local_precedence_and_clear_active_plan(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan_file = root / "docs" / "plans" / "PLAN_02.md"
            plan_file.parent.mkdir(parents=True)
            plan_file.write_text("# Plan 02\n", encoding="utf-8")

            self.assertIsNone(load_active_plan(root))

            # Tracked pointer
            tracked = set_active_plan(
                root,
                plan_path="docs/plans/PLAN_02.md",
                current_phase="2.1",
                phase_title="Design suite",
                status="pending",
            )
            self.assertEqual(tracked["scope"], "tracked")
            self.assertTrue(tracked["plan_exists"])
            self.assertTrue((root / TRACKED_PLAN_POINTER_REL).is_file())

            loaded = load_active_plan(root)
            assert loaded is not None
            self.assertEqual(loaded["scope"], "tracked")
            self.assertEqual(loaded["current_phase"], "2.1")
            self.assertFalse(loaded["corrupt"])

            # Local override takes precedence
            local = set_active_plan(
                root,
                plan_path="docs/plans/PLAN_02.md",
                current_phase="2.2",
                phase_title="Local override",
                status="in_progress",
                local=True,
            )
            self.assertEqual(local["scope"], "local")
            self.assertTrue((root / LOCAL_PLAN_POINTER_REL).is_file())
            loaded_local = load_active_plan(root)
            assert loaded_local is not None
            self.assertEqual(loaded_local["scope"], "local")
            self.assertEqual(loaded_local["current_phase"], "2.2")

            # Clearing local falls back to tracked
            clr_local = clear_active_plan(root, local=True)
            self.assertTrue(clr_local["removed"])
            after_local = load_active_plan(root)
            assert after_local is not None
            self.assertEqual(after_local["scope"], "tracked")

            # Clearing both removes everything
            clr_both = clear_active_plan(root, both=True)
            self.assertTrue(clr_both["removed"])
            self.assertIsNone(load_active_plan(root))

    def test_plan_path_rejects_traversal_absolute_and_personal_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for bad in (
                "../escape.md",
                "/etc/passwd",
                "C:\\Users\\alice\\plan.md",
                "",
            ):
                with self.assertRaises(ValueError, msg=f"Should reject {bad!r}"):
                    set_active_plan(root, plan_path=bad, current_phase="1.0")

    def test_cli_crsi_sim_plan_set_show_clear_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "docs" / "plans").mkdir(parents=True)
            (root / "docs" / "plans" / "P2.md").write_text("# P2\n", encoding="utf-8")
            init_ledger(root, project_name="PlanCliTest")

            res_set = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "crsi_kit.sim_store",
                    "--ledger",
                    str(root / "sim_ledger.json"),
                    "plan",
                    "set",
                    "--file",
                    "docs/plans/P2.md",
                    "--phase",
                    "2.1",
                    "--title",
                    "Benchmark Design",
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            data_set = json.loads(res_set.stdout)
            self.assertEqual(data_set["plan_path"], "docs/plans/P2.md")
            self.assertTrue(data_set["plan_exists"])

            res_show = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "crsi_kit.sim_store",
                    "--ledger",
                    str(root / "sim_ledger.json"),
                    "plan",
                    "show",
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertEqual(json.loads(res_show.stdout)["current_phase"], "2.1")

            res_clear = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "crsi_kit.sim_store",
                    "--ledger",
                    str(root / "sim_ledger.json"),
                    "plan",
                    "clear",
                    "--both",
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertTrue(json.loads(res_clear.stdout)["removed"])

    def test_head_verification_freshness_and_status_budget_visibility(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "RepoFresh"
            home = Path(tmp) / "home"
            root.mkdir()
            home.mkdir()
            _git(root, "init")
            _git(root, "config", "user.name", "Test User")
            _git(root, "config", "user.email", "user@example.com")

            (root / "app.py").write_text("X = 1\n", encoding="utf-8")
            (root / "docs" / "plans").mkdir(parents=True)
            (root / "docs" / "plans" / "PLAN.md").write_text("# Active Plan\n", encoding="utf-8")
            set_active_plan(
                root,
                plan_path="docs/plans/PLAN.md",
                current_phase="2.2",
                phase_title="Build Harness",
                status="pending",
            )
            ledger_path = init_ledger(root, project_name="RepoFresh", stacks=["python"])
            append_entry(
                ledger_path,
                {
                    "problem_id": "INIT_OK",
                    "model": "TestModel",
                    "context": "full check",
                    "target": "app.py",
                    "rationale": "Initial verified code",
                    "predicted_outcome": "4/4 pass",
                    "observed_outcome": "4/4 full checks passed (score=1.000)",
                    "baseline_score": 1.0,
                    "candidate_score": 1.0,
                    "eval_exit_code": 0,
                    "verdict": "Accepted",
                },
            )
            _git(root, "add", "-A")
            _git(root, "commit", "-m", "initial verified commit")

            # 1. Clean HEAD matching verified Accepted full-eval entry -> verified=True
            st_clean = build_status(root, home_dir=home, probe=False)
            self.assertTrue(st_clean["head_verification"]["verified"])
            self.assertEqual(st_clean["head_verification"]["sim_id"], "SIM-0001")
            md_tight = render_markdown(st_clean, context_budget=250)
            self.assertIn("docs/plans/PLAN.md", md_tight)
            self.assertIn("verified clean", md_tight)

            # 2. Dirty working tree -> verified=False
            (root / "app.py").write_text("X = 2\n", encoding="utf-8")
            st_dirty = build_status(root, home_dir=home, probe=False)
            self.assertFalse(st_dirty["head_verification"]["verified"])
            self.assertEqual(st_dirty["head_verification"]["reason"], "dirty_working_tree")

            # 3. Code commit without ledger update -> verified=False
            _git(root, "add", "app.py")
            _git(root, "commit", "-m", "code change without sim entry")
            st_unlogged = build_status(root, home_dir=home, probe=False)
            self.assertFalse(st_unlogged["head_verification"]["verified"])
            self.assertEqual(st_unlogged["head_verification"]["reason"], "commits_after_last_sim_entry")

            # 4. Fast-only Accepted entry on HEAD -> verified=False (never false-green!)
            append_entry(
                ledger_path,
                {
                    "problem_id": "FAST_ONLY_EDIT",
                    "model": "TestModel",
                    "context": "fast only",
                    "target": "app.py",
                    "rationale": "Quick edit",
                    "predicted_outcome": "2/2 pass",
                    "observed_outcome": "2/2 self-eval (fast-only) checks passed (score=1.000)",
                    "baseline_score": 1.0,
                    "candidate_score": 1.0,
                    "eval_exit_code": 0,
                    "verdict": "Accepted",
                },
            )
            _git(root, "add", "sim_ledger.json", "SIM_LEDGER.md")
            _git(root, "commit", "-m", "fast only entry")
            st_fast = build_status(root, home_dir=home, probe=False)
            self.assertFalse(st_fast["head_verification"]["verified"])
            self.assertEqual(st_fast["head_verification"]["reason"], "fast_only_eval")

            # Ensure unused os import isn't needed; verify env var isolation sanity
            self.assertIsNotNone(os.fspath(root))


if __name__ == "__main__":
    unittest.main()
