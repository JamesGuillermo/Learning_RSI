"""Tests for Layer C Global Human Conversation Journal (`crsi-sim convo`, `crsi-init`, and `crsi-ui` tab)."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.request import Request, urlopen

from crsi_kit.convo_store import (
    add_conversation_turn,
    export_conversations_csv,
    export_conversations_markdown,
    load_conversations,
    promote_turn_to_gist,
    query_conversations,
    sanitize_convo_text,
)
from crsi_kit.init_project import bootstrap_project
from crsi_kit.sim_cli import main as sim_cli_main
from crsi_kit.ui_server import CRSIStudioServer


class TestConversationJournal(unittest.TestCase):
    def test_sample_pii_replacement_cleans_emails_paths_and_keys(self) -> None:
        raw_email = "real.person" + "@personalmail.org"
        raw_win = "C:\\" + "Users\\SamplePerson\\Documents\\secret.txt"
        raw_unix = "/" + "home/sampleperson/project"
        raw_key = "AIza" + "SyA123456789012345678901234567890123"
        cleaned = sanitize_convo_text(f"Contact {raw_email} at {raw_win} or {raw_unix} with {raw_key}")
        self.assertNotIn(raw_email, cleaned)
        self.assertIn("you@example.com", cleaned)
        self.assertNotIn("SamplePerson", cleaned)
        self.assertIn("<USER_HOME>", cleaned)
        self.assertIn("<HOME>", cleaned)
        self.assertNotIn("AIzaSy", cleaned)

    def test_add_5w1h_effort_and_trivial_prompt_skips_what(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            md_out = Path(tmp) / "CONVERSATION_LOG.md"

            e1 = add_conversation_turn(
                prompt="How should we structure a human conversation journal?",
                prompt_what="What dataset structure supports human backtracking without AI token bloat?",
                insight="Separate Layer C human journal from Layer B AI gists.",
                important_facts=["Stored globally in conversations.jsonl", "Zero auto-injection into crsi-status"],
                pareto_80_20="Store structured JSONL once and render Markdown, CSV, and Studio tab from it.",
                project="DemoProj",
                model="gemini-4-neon",
                thinking_effort="medium",
                why="Users need human-readable backtracking separate from AI context.",
                how="Append-only JSONL with weighted relevance query and Studio tab.",
                why_this="Avoids fragile manual Markdown editing.",
                why_now="Gists only capture session-end summaries.",
                where="crsi_kit/convo_store.py and CRSI Studio",
                who="Solo developers and analysts reviewing agent sessions.",
                tags=["journal", "architecture"],
                linked_sim_ids=["SIM-0107"],
                home_dir=home,
                sync_md_path=md_out,
            )
            self.assertEqual(e1["thinking_effort"], "medium")
            self.assertIsNotNone(e1["prompt_what"])
            self.assertEqual(e1["why"], "Users need human-readable backtracking separate from AI context.")
            self.assertTrue(md_out.exists())
            md_text = md_out.read_text(encoding="utf-8")
            self.assertIn("What? (Distilled question):", md_text)
            self.assertIn("5W1H Breakdown:", md_text)
            self.assertIn("effort: `medium`", md_text)

            # Trivial confirmation prompt must skip prompt_what even if supplied
            e2 = add_conversation_turn(
                prompt="Yes",
                prompt_what="Should be skipped on trivial prompt",
                insight="Confirmed proceeding with implementation.",
                pareto_80_20="Keep trivial turns lightweight.",
                project="DemoProj",
                thinking_effort="low",
                home_dir=home,
            )
            self.assertIsNone(e2["prompt_what"])
            self.assertIsNone(e2["why"])

            csv_text = export_conversations_csv(load_conversations(home_dir=home))
            self.assertIn("thinking_effort,prompt_what,insight", csv_text)
            self.assertIn("why_this,why_now,where,who", csv_text)
            self.assertIn("DemoProj", csv_text)

    def test_weighted_relevance_query_never_dumps_all_and_ranks_best_match(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            for i in range(6):
                add_conversation_turn(
                    prompt=f"Unrelated topic {i} about CSS color palettes",
                    insight=f"Adjusted theme contrast {i}",
                    pareto_80_20="Use CSS variables",
                    project="OtherProj",
                    tags=["ui_colors"],
                    home_dir=home,
                )
            add_conversation_turn(
                prompt="Fix WSL Ubuntu pipx installation under PEP 668",
                prompt_what="How to install crsi-kit in WSL Ubuntu?",
                insight="Use pipx in WSL because PEP 668 blocks system pip.",
                pareto_80_20="Install via pipx and run pipx ensurepath.",
                project="Learning_RSI",
                tags=["wsl", "pipx", "pep668"],
                thinking_effort="low",
                home_dir=home,
            )

            hits = query_conversations("wsl pipx pep668", project="Learning_RSI", limit=2, home_dir=home)
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0]["project"], "Learning_RSI")
            self.assertGreater(hits[0]["relevance"], 0.4)
            self.assertIn("pipx", hits[0]["insight"])

    def test_promote_turn_to_gist_and_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "proj"
            root.mkdir()
            store = Path(tmp) / "conversations.jsonl"
            gstore = Path(tmp) / "gists.jsonl"

            rc = sim_cli_main([
                "--ledger", str(root / "sim_ledger.json"),
                "convo", "add",
                "--prompt", "How to keep AI token cost low?",
                "--prompt-what", "How to avoid conversation log token bloat?",
                "--insight", "Never auto-inject raw turns; query top-K by weighted relevance.",
                "--pareto", "Separate human journal from AI status brief.",
                "--thinking-effort", "high",
                "--why", "Raw transcripts explode prompt size.",
                "--tags", "tokens", "memory",
                "--store", str(store),
                "--json",
            ])
            self.assertEqual(rc, 0)
            items = load_conversations(store_path=store)
            self.assertEqual(len(items), 1)
            tid = items[0]["turn_id"]

            promoted = promote_turn_to_gist(tid, store_path=store, gist_store_path=gstore)
            self.assertTrue(promoted["gist_id"].startswith("GIST-"))
            updated = load_conversations(store_path=store)
            self.assertEqual(updated[0]["promoted_gist_id"], promoted["gist_id"])

    def test_crsi_init_gitignore_convo_log_option(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p_ign = Path(tmp) / "proj_ign"
            res_ign = bootstrap_project(p_ign, project_name="ProjIgn", gitignore_convo_log=True)
            self.assertTrue((p_ign / "CONVERSATION_LOG.md").exists())
            self.assertTrue(res_ign["conversation_log"]["gitignored"])
            self.assertIn("CONVERSATION_LOG.md", (p_ign / ".gitignore").read_text(encoding="utf-8"))

            p_com = Path(tmp) / "proj_com"
            res_com = bootstrap_project(p_com, project_name="ProjCom", gitignore_convo_log=False)
            self.assertTrue((p_com / "CONVERSATION_LOG.md").exists())
            self.assertFalse(res_com["conversation_log"]["gitignored"])
            self.assertNotIn("CONVERSATION_LOG.md", (p_com / ".gitignore").read_text(encoding="utf-8"))

    def test_studio_api_conversations_and_tab_html(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "MyStudioProj"
            home = Path(tmp) / "home"
            bootstrap_project(root, project_name="MyStudioProj", home_dir=home)
            add_conversation_turn(
                prompt="Test Studio conversation tab",
                prompt_what="Does the Conversation Journal tab load live?",
                insight="Separate Studio tab serves dynamic project and global turns.",
                pareto_80_20="Keep Gist Replay intact and add Conversation Journal as its own tab.",
                project="MyStudioProj",
                thinking_effort="medium",
                why="Users want clear separation between Gists and full turns.",
                home_dir=home,
            )

            srv = CRSIStudioServer(("127.0.0.1", 0), root, home_dir=home, probe=False)
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                base = f"http://127.0.0.1:{srv.server_port}"
                hdrs = {"X-CRSI-Token": srv.session_token}

                # HTML includes both the preserved Gist Replay and the new Conversation Journal tab
                req_html = Request(f"{base}/", headers=hdrs)
                with urlopen(req_html, timeout=5) as resp:
                    html = resp.read().decode("utf-8")
                self.assertIn("tab-btn-convo", html)
                self.assertIn("Conversation Journal", html)
                self.assertIn("exec-gists-list", html)
                self.assertIn("refreshConvoJournal", html)

                # API returns structured conversations
                req_api = Request(f"{base}/api/conversations?scope=project", headers=hdrs)
                with urlopen(req_api, timeout=5) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(data["count"], 1)
                self.assertEqual(data["conversations"][0]["thinking_effort"], "medium")

                # Export endpoints return MD and CSV
                req_md = Request(f"{base}/api/export/conversations.md?scope=project", headers=hdrs)
                with urlopen(req_md, timeout=5) as resp:
                    self.assertIn("Conversation Log", resp.read().decode("utf-8"))
                req_csv = Request(f"{base}/api/export/conversations.csv?scope=global", headers=hdrs)
                with urlopen(req_csv, timeout=5) as resp:
                    self.assertIn("thinking_effort", resp.read().decode("utf-8"))
            finally:
                srv.shutdown()
                srv.server_close()


if __name__ == "__main__":
    unittest.main()
