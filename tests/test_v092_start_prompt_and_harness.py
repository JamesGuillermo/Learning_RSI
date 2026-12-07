"""v0.9.2 Phase 4 tests: 5W1H Pre-Build Grill Check, Box 2b gist export, and harness_eval 6/6."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from crsi_kit.harness_eval import evaluate_harness
from crsi_kit.init_project import bootstrap_project


class TestV092StartPromptAndHarness(unittest.TestCase):
    """Verify root and rendered START_PROMPT.md contain 5W1H + gist export and pass harness_eval 6/6."""

    def test_root_start_prompt_has_5w1h_and_gist_export(self) -> None:
        repo_root = Path(__file__).resolve().parent.parent
        text = (repo_root / "START_PROMPT.md").read_text(encoding="utf-8")
        for token in (
            "5W1H",
            "What, Why, Who, Where, When, How, and Done Criteria",
            "clarifying questions",
            "crsi-sim gist add",
            "crsi-sim gist export --md",
            "crsi-sim gist export --csv",
        ):
            self.assertIn(token, text)
        self.assertLessEqual(len(text.splitlines()), 70, "START_PROMPT.md should stay concise and scannable")

    def test_init_project_start_prompt_stays_in_sync(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            created = bootstrap_project(tmp, project_name="SyncCheck", stacks=["python"])
            text = Path(created["start_prompt"]).read_text(encoding="utf-8")
            for token in (
                "Stage 1 — Plan First",
                "5W1H",
                "What, Why, Who, Where, When, How, and Done Criteria",
                "crsi-sim gist add",
                "crsi-sim gist export --md",
                "crsi-sim gist export --csv",
            ):
                self.assertIn(token, text)

    def test_repo_harness_eval_passes_six_of_six(self) -> None:
        repo_root = Path(__file__).resolve().parent.parent
        report = evaluate_harness(repo_root)
        self.assertEqual(report["total"], 6)
        self.assertEqual(report["passed"], 6)
        self.assertEqual(report["score"], 1.0)
        self.assertEqual(report["blocking_failures"], [])


if __name__ == "__main__":
    unittest.main()
