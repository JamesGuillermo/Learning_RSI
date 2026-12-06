"""CLI contract tests for `crsi-sim gist` (works anywhere, even with zero Git repo / zero sim_ledger.json)."""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from crsi_kit.gist_store import gists_path
from crsi_kit.sim_store import main as sim_main


def _run_gist_cli(argv: list[str], *, env_extra: dict[str, str]) -> tuple[int, str, str]:
    out = io.StringIO()
    err = io.StringIO()
    with mock.patch.dict(os.environ, env_extra, clear=False), redirect_stdout(out), redirect_stderr(err):
        rc = sim_main(argv)
    return rc, out.getvalue(), err.getvalue()


class TestGistCliContracts(unittest.TestCase):
    def setUp(self) -> None:
        self._home_tmp = tempfile.TemporaryDirectory()
        self._nogit_tmp = tempfile.TemporaryDirectory()
        self.home = Path(self._home_tmp.name)
        self.nogit_dir = Path(self._nogit_tmp.name)
        self.env = {"CRSI_HOME": str(self.home)}

    def tearDown(self) -> None:
        self._home_tmp.cleanup()
        self._nogit_tmp.cleanup()

    def test_all_eight_subcommands_work_outside_git_and_without_ledger(self) -> None:
        prev_cwd = os.getcwd()
        try:
            os.chdir(self.nogit_dir)
            self.assertFalse((self.nogit_dir / ".git").exists())
            self.assertFalse((self.nogit_dir / "sim_ledger.json").exists())

            # 1. add --json
            rc, out, err = _run_gist_cli(
                [
                    "gist",
                    "add",
                    "--kind",
                    "mental_model",
                    "--summary",
                    "Discard noisy surface details and compress recurring lessons into abstract transferable schemas.",
                    "--concepts",
                    "schema_abstraction",
                    "memory_compression",
                    "--open-question",
                    "How should recall balance recurrence against novelty?",
                    "--epistemic",
                    "grounded_note",
                    "--source-mode",
                    "chat_distill",
                    "--json",
                ],
                env_extra=self.env,
            )
            self.assertEqual(rc, 0, err)
            added = json.loads(out)
            self.assertEqual(added["gist_id"], "GIST-0001")
            self.assertEqual(added["status"], "active")
            self.assertEqual(added["epistemic_status"], "grounded_note")
            self.assertEqual(list(self.nogit_dir.iterdir()), [])

            # 2. recall --json (and human-readable mode)
            rc, out, err = _run_gist_cli(
                ["gist", "recall", "abstract transferable memory schemas", "--limit", "3", "--json"],
                env_extra=self.env,
            )
            self.assertEqual(rc, 0, err)
            recalled = json.loads(out)
            self.assertEqual(len(recalled), 1)
            self.assertEqual(recalled[0]["gist_id"], "GIST-0001")

            rc, out_txt, err = _run_gist_cli(
                ["gist", "recall", "abstract transferable memory schemas"],
                env_extra=self.env,
            )
            self.assertEqual(rc, 0, err)
            self.assertIn("GIST-0001", out_txt)

            # 3. reinforce --upgrade-epistemic --json
            rc, out, err = _run_gist_cli(
                ["gist", "reinforce", "GIST-0001", "--note", "Useful in new project", "--upgrade-epistemic", "--json"],
                env_extra=self.env,
            )
            self.assertEqual(rc, 0, err)
            reinf = json.loads(out)
            self.assertEqual(reinf["recurrence_count"], 2)
            self.assertEqual(reinf["epistemic_status"], "reinforced")

            # 4. revise --json
            rc, out, err = _run_gist_cli(
                [
                    "gist",
                    "revise",
                    "GIST-0001",
                    "--summary",
                    "Fuzzy-Trace gists discard session trivia and keep concept-tagged schemas under 400 chars.",
                    "--concepts",
                    "fuzzy_trace",
                    "schema_abstraction",
                    "--note",
                    "Refined after benchmark",
                    "--json",
                ],
                env_extra=self.env,
            )
            self.assertEqual(rc, 0, err)
            rev = json.loads(out)
            self.assertEqual(rev["gist_id"], "GIST-0002")
            self.assertEqual(rev["revises"], "GIST-0001")
            self.assertEqual(rev["recurrence_count"], 2)

            # 5. list --status active --json
            rc, out, err = _run_gist_cli(["gist", "list", "--status", "active", "--json"], env_extra=self.env)
            self.assertEqual(rc, 0, err)
            active_list = json.loads(out)
            self.assertEqual([g["gist_id"] for g in active_list], ["GIST-0002"])

            # 6. show --history --json (and text mode)
            rc, out, err = _run_gist_cli(["gist", "show", "GIST-0001", "--history", "--json"], env_extra=self.env)
            self.assertEqual(rc, 0, err)
            shown = json.loads(out)
            self.assertEqual(shown["status"], "revised")
            self.assertEqual(len(shown["history"]), 3)

            rc, out_txt, err = _run_gist_cli(["gist", "show", "GIST-0001", "--history"], env_extra=self.env)
            self.assertEqual(rc, 0, err)
            self.assertIn("GIST-0001 [revised", out_txt)
            self.assertIn("history:", out_txt)

            # 7. archive --json
            rc, out, err = _run_gist_cli(
                ["gist", "archive", "GIST-0002", "--note", "Retired for test", "--json"],
                env_extra=self.env,
            )
            self.assertEqual(rc, 0, err)
            self.assertEqual(json.loads(out)["status"], "archived")

            # 8. validate --json (valid -> exit 0)
            rc, out, err = _run_gist_cli(["gist", "validate", "--json"], env_extra=self.env)
            self.assertEqual(rc, 0, err)
            val = json.loads(out)
            self.assertTrue(val["valid"])
            self.assertEqual(val["gist_count"], 2)

            # Error contracts: >400 char dump & fake 'verified' epistemic status fail closed with exit 1
            rc, out, err = _run_gist_cli(
                ["gist", "add", "--kind", "research_note", "--summary", "X" * 405, "--json"],
                env_extra=self.env,
            )
            self.assertEqual(rc, 1)
            self.assertIn("400", json.loads(out)["error"])

            rc, out, err = _run_gist_cli(
                ["gist", "add", "--kind", "principle", "--summary", "Short", "--epistemic", "verified", "--json"],
                env_extra=self.env,
            )
            self.assertEqual(rc, 1)
            self.assertIn("error", json.loads(out))

            # Corrupt JSONL makes validate exit 1
            with gists_path(self.home).open("a", encoding="utf-8") as fh:
                fh.write("{broken\n")
            rc, out, err = _run_gist_cli(["gist", "validate", "--json"], env_extra=self.env)
            self.assertEqual(rc, 1)
            bad = json.loads(out)
            self.assertFalse(bad["valid"])
            self.assertEqual(bad["errors"][0]["code"], "corrupt_jsonl")
        finally:
            os.chdir(prev_cwd)


if __name__ == "__main__":
    unittest.main()
