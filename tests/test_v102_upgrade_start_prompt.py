"""Tests for v1.0.0 LCOS START_PROMPT.md generation & crsi-sim upgrade refresh."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from crsi_kit.init_project import MANAGED_END, MANAGED_START, bootstrap_project
from crsi_kit.sim_store import init_ledger
from crsi_kit.upgrader import upgrade_project


LEGACY_START_PROMPT = """# Plan-First Start Prompts — LegacyGame

Copy-paste the prompts below whenever starting a new chat.

## 0. New Chat / Model-Switch Orientation Ritual (Paste First!)

```text
Before doing anything on LegacyGame (python):
1. Read `AGENTS.md` and `START_PROMPT.md`.
2. Run `crsi-status --query "<a few words about today's task>" --context-budget 800` and read the output.
Do NOT edit any files yet.
```
"""


class TestV102UpgradeStartPrompt(unittest.TestCase):
    def test_bootstrap_generates_v100_mcp_managed_start_prompt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj = root / "FreshProj"
            home = root / "home"
            proj.mkdir()
            created = bootstrap_project(proj, project_name="FreshProj", stacks=["python"], home_dir=home)
            text = Path(created["start_prompt"]).read_text(encoding="utf-8")
            self.assertIn(MANAGED_START, text)
            self.assertIn(MANAGED_END, text)
            self.assertIn("crsi_orient", text)
            self.assertIn("crsi_retrieve", text)
            self.assertIn("crsi-mcp", text)
            self.assertIn("crsi_advise", text)

    def test_upgrade_refreshes_legacy_start_prompt_and_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj = root / "LegacyGame"
            home = root / "home"
            proj.mkdir()
            init_ledger(proj, project_name="LegacyGame", stacks=["python"])
            (proj / "START_PROMPT.md").write_text(LEGACY_START_PROMPT, encoding="utf-8")

            dry = upgrade_project(proj, refresh_templates=True, dry_run=True, home_dir=home)
            self.assertEqual(dry["templates_refreshed"].get("start_prompt"), "would_update")
            self.assertEqual((proj / "START_PROMPT.md").read_text(encoding="utf-8"), LEGACY_START_PROMPT)

            real = upgrade_project(proj, refresh_templates=True, home_dir=home)
            self.assertEqual(real["templates_refreshed"].get("start_prompt"), "updated")
            updated = (proj / "START_PROMPT.md").read_text(encoding="utf-8")
            self.assertIn(MANAGED_START, updated)
            self.assertIn("crsi_orient", updated)
            self.assertIn("crsi_retrieve", updated)
            self.assertIn("crsi-mcp", updated)
            self.assertIn("LegacyGame", updated)

            # Original legacy START_PROMPT.md is preserved in backup
            backup_sp = Path(real["backup_dir"]) / "project" / "START_PROMPT.md"
            self.assertEqual(backup_sp.read_text(encoding="utf-8"), LEGACY_START_PROMPT)

            # Second run is idempotent
            second = upgrade_project(proj, refresh_templates=True, home_dir=home)
            self.assertEqual(second["templates_refreshed"].get("start_prompt"), "unchanged")

    def test_upgrade_preserves_custom_prose_outside_managed_start_prompt_and_unmanaged_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"

            # Case 1: Custom notes outside managed markers are preserved
            proj1 = root / "ManagedWithNotes"
            proj1.mkdir()
            init_ledger(proj1, project_name="ManagedWithNotes", stacks=["python"])
            (proj1 / "START_PROMPT.md").write_text(
                "# My Custom Top Note\n\n"
                f"{MANAGED_START}\nOld managed start prompt\n{MANAGED_END}\n\n"
                "## My Custom Footer\nKeep me!\n",
                encoding="utf-8",
            )
            res1 = upgrade_project(proj1, refresh_templates=True, home_dir=home)
            self.assertEqual(res1["templates_refreshed"].get("start_prompt"), "updated")
            after1 = (proj1 / "START_PROMPT.md").read_text(encoding="utf-8")
            self.assertIn("# My Custom Top Note", after1)
            self.assertIn("## My Custom Footer\nKeep me!", after1)
            self.assertIn("crsi_orient", after1)
            self.assertNotIn("Old managed start prompt", after1)

            # Case 2: Completely custom hand-written START_PROMPT.md is untouched
            proj2 = root / "CustomPrompt"
            proj2.mkdir()
            init_ledger(proj2, project_name="CustomPrompt", stacks=["python"])
            custom_text = "# Team Custom Start Guide\nDo not overwrite this.\n"
            (proj2 / "START_PROMPT.md").write_text(custom_text, encoding="utf-8")
            res2 = upgrade_project(proj2, refresh_templates=True, home_dir=home)
            self.assertEqual(res2["templates_refreshed"].get("start_prompt"), "preserved_unmanaged")
            self.assertEqual((proj2 / "START_PROMPT.md").read_text(encoding="utf-8"), custom_text)

    def test_cli_upgrade_reports_template_status_clearly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj = root / "CliTemplateProj"
            home = root / "home"
            proj.mkdir()
            (proj / "sim_ledger.json").write_text(
                json.dumps({"schema_version": "1.2", "project": "CliTemplateProj", "entries": []}),
                encoding="utf-8",
            )
            (proj / "START_PROMPT.md").write_text(LEGACY_START_PROMPT, encoding="utf-8")
            env = os.environ.copy()
            env["CRSI_HOME"] = str(home)
            env["PYTHONPATH"] = str(Path(__file__).resolve().parent.parent)

            no_tpl = subprocess.run(
                [sys.executable, "-m", "crsi_kit.sim_store", "--ledger", str(proj / "sim_ledger.json"), "upgrade"],
                capture_output=True,
                text=True,
                env=env,
                check=True,
            )
            self.assertIn("Templates: skipped", no_tpl.stdout)
            self.assertIn("--refresh-templates", no_tpl.stdout)

            with_tpl = subprocess.run(
                [sys.executable, "-m", "crsi_kit.sim_store", "--ledger", str(proj / "sim_ledger.json"), "upgrade", "--refresh-templates"],
                capture_output=True,
                text=True,
                env=env,
                check=True,
            )
            self.assertIn("start_prompt=updated", with_tpl.stdout)


if __name__ == "__main__":
    unittest.main()
