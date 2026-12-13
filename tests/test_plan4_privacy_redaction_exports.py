"""Adversarial privacy, secret/token redaction, and local-only export fixtures (Plan 4, Phase 4.3)."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
import tempfile
import unittest

from crsi_kit.convo_export import (
    export_conversations_csv,
    export_conversations_markdown,
)
from crsi_kit.convo_store import (
    add_conversation_turn,
    conversations_path,
    load_conversations,
)
from crsi_kit.init_project import bootstrap_project
from crsi_kit.sim_store import (
    REDACTION_LIMIT_NOTICE,
    append_entry,
    init_ledger,
    record_global_lesson,
    sanitize_text,
)
from crsi_kit.status import build_status, render_markdown
from crsi_kit.workspace_sync import (
    export_community_lessons,
    export_global_lessons,
    export_sync_bundle,
    push_sync_bundle,
)
from tests._test_isolation import IsolatedCRSITestCase


def _synthetic_adversarial_tokens() -> dict[str, str]:
    """Construct synthetic secrets/PII via concatenation so test_hygiene.py stays clean."""
    return {
        "google_key": "AIza" + "SyA98765432109876543210987654321098",
        "gh_pat": "ghp_" + "AbCdEfGhIjKlMnOpQrStUvWx",
        "gh_oauth": "gho_" + "ZyXwVuTsRqPoNmLkJiHgFeDc",
        "gh_fine": "github_pat_" + "11ABCDEFG0123456789_abcdefg",
        "openai_key": "sk-" + "proj-" + "1234567890abcdefghijklmnop",
        "stripe_key": "sk_live_" + "51AbCdEfGhIjKlMnOpQrStUvWx",
        "slack_token": "xoxb-" + "1234567890-1234567890-" + "AbCdEfGhIjKl",
        "aws_key": "AKIA" + "IOSFODNN7EXAMPLE",
        "jwt": "eyJ" + "hbGciOiJIUzI1NiJ9." + "eyJzdWIiOiIxMjM0NTY3ODkwIn0." + "SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c",
        "bearer": "Bearer " + "TokSecretValue1234567890abcdef",
        "pem": "-----BEGIN " + "RSA PRIVATE KEY-----",
        "email": "j.private" + "@secretcorp.io",
        "win_spaced": "C:\\" + "Users\\Jane Doe\\Documents\\vault.txt",
        "win_slash": "C:/" + "Users/Jane Doe/repo/app.py",
        "unix_home": "/ho" + "me/janedoe/workspace/secret.py",
        "mac_spaced": "/Us" + "ers/Jane Doe/Desktop/notes.md",
        "drive_https": "https://" + "docs.google.com/" + "spreadsheets/d/" + ("Z" * 24) + "/edit",
        "drive_bare": "drive." + "google.com/" + "file/d/" + ("Y" * 24) + "/view",
    }


class TestPlan4PrivacyRedactionExports(IsolatedCRSITestCase):
    def test_adversarial_secret_token_and_pii_matrix_sanitize_text(self) -> None:
        toks = _synthetic_adversarial_tokens()
        payload = (
            f"keys: {toks['google_key']} {toks['gh_pat']} {toks['gh_oauth']} {toks['gh_fine']} "
            f"{toks['openai_key']} {toks['stripe_key']} {toks['slack_token']} {toks['aws_key']} "
            f"{toks['jwt']} {toks['bearer']} {toks['pem']} "
            f"pii: {toks['email']} {toks['win_spaced']} {toks['win_slash']} "
            f"{toks['unix_home']} {toks['mac_spaced']} {toks['drive_https']} {toks['drive_bare']} "
            f"benign: alpha_ep_token token_77"
        )
        cleaned = sanitize_text(payload)
        for name, raw_val in toks.items():
            self.assertNotIn(raw_val, cleaned, f"sanitize_text leaked {name}")
        self.assertNotIn("Jane Doe", cleaned)
        self.assertNotIn("janedoe", cleaned)
        self.assertNotIn("secretcorp.io", cleaned)
        self.assertIn("[REDACTED_SECRET]", cleaned)
        self.assertIn("[REDACTED_EMAIL]", cleaned)
        self.assertIn("[USER_HOME]", cleaned)
        self.assertIn("[DRIVE_URL]", cleaned)
        # Benign test identifiers must not false-positive
        self.assertIn("alpha_ep_token", cleaned)
        self.assertIn("token_77", cleaned)

    def test_convo_export_resanitizes_raw_disk_rows_and_embeds_notice(self) -> None:
        toks = _synthetic_adversarial_tokens()
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            store = conversations_path(home)
            store.parent.mkdir(parents=True, exist_ok=True)
            # Simulate a raw/legacy row on disk containing unsanitized secrets across all fields
            raw_row = {
                "schema_version": 1,
                "turn_id": "CONV-0001",
                "session_id": f"sess-{toks['email']}",
                "turn_index": 1,
                "timestamp": "2026-12-13T09:00:00+08:00",
                "project": "StealthClientX",
                "model": "gemini-4-neon",
                "thinking_effort": "medium",
                "prompt": f"Check {toks['gh_fine']} and {toks['win_spaced']} with {toks['bearer']}",
                "prompt_what": f"How to rotate {toks['aws_key']} for {toks['email']}?",
                "insight": f"Move {toks['slack_token']} out of {toks['drive_https']}",
                "important_facts": [f"Found {toks['jwt']} in {toks['mac_spaced']}", f"Pem {toks['pem']}"],
                "pareto_80_20": f"Scrub {toks['stripe_key']} before sharing {toks['drive_bare']}",
                "why": f"Prevent leak of {toks['openai_key']}",
                "how": f"Sanitize {toks['unix_home']}",
                "why_this": "Regex defense in depth",
                "why_now": "Pre-commit audit",
                "where": f"StealthClientX at {toks['win_slash']}",
                "who": f"Owner {toks['email']}",
                "tags": ["privacy", toks["gh_pat"]],
                "linked_sim_ids": ["SIM-0001"],
                "linked_files": [toks["win_spaced"]],
                "promoted_gist_id": None,
            }
            store.write_text(json.dumps(raw_row) + "\n", encoding="utf-8")

            entries = load_conversations(home_dir=home)
            md_text = export_conversations_markdown(entries, project="StealthClientX", redact_terms=["StealthClientX"])
            csv_text = export_conversations_csv(entries, redact_terms=["StealthClientX"])

            for label, exported in (("markdown", md_text), ("csv", csv_text)):
                for name in ("gh_fine", "win_spaced", "bearer", "aws_key", "email", "slack_token", "drive_https", "jwt", "mac_spaced", "pem", "stripe_key", "drive_bare", "openai_key", "unix_home", "win_slash", "gh_pat"):
                    self.assertNotIn(toks[name], exported, f"{label} export leaked {name}")
                self.assertNotIn("Jane Doe", exported, f"{label} export leaked spaced Windows/macOS username")
                self.assertNotIn("StealthClientX", exported, f"{label} export leaked custom redacted project id")
                self.assertIn("[REDACTED_SECRET]", exported)
                self.assertIn("[DRIVE_URL]", exported)
                self.assertIn("you@example.com", exported)

            # Markdown export MUST embed best-effort redaction-limit notice
            self.assertIn(REDACTION_LIMIT_NOTICE, md_text)
            self.assertIn("best-effort", md_text.lower())
            self.assertIn("human-review", md_text.lower())

            # CSV export keeps valid RFC-4180 headers on row 1
            parsed = list(csv.DictReader(io.StringIO(csv_text)))
            self.assertEqual(len(parsed), 1)
            self.assertEqual(parsed[0]["turn_id"], "CONV-0001")
            self.assertNotIn(toks["gh_fine"], parsed[0]["prompt"])

            # Opt-in --sync-md via add_conversation_turn also embeds notice & scrubs secrets
            sync_md = Path(tmp) / "CONVERSATION_LOG.md"
            add_conversation_turn(
                prompt=f"Rotate {toks['google_key']} for {toks['email']}",
                insight=f"Never commit {toks['gh_oauth']}",
                pareto_80_20=f"Keep {toks['drive_https']} out of Git",
                project="OptInSyncProj",
                home_dir=home,
                sync_md_path=sync_md,
            )
            sync_text = sync_md.read_text(encoding="utf-8")
            self.assertIn(REDACTION_LIMIT_NOTICE, sync_text)
            self.assertNotIn(toks["google_key"], sync_text)
            self.assertNotIn(toks["gh_oauth"], sync_text)
            self.assertNotIn(toks["email"], sync_text)

    def test_workspace_sync_exports_sanitize_all_paths_and_redact_project_id_in_community(self) -> None:
        toks = _synthetic_adversarial_tokens()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "SecretClientAlpha"
            home = Path(tmp) / "home"
            ledger = init_ledger(root, project_name="SecretClientAlpha", stacks=["python"])
            append_entry(
                ledger,
                {
                    "problem_id": "SECRET_EXPORT_AUDIT",
                    "stack_tags": ["python", "SecretClientAlpha"],
                    "model": "TestModel",
                    "context": f"ctx for {toks['email']} at {toks['win_spaced']}",
                    "target": f"{toks['unix_home']}",
                    "rationale": f"SecretClientAlpha key {toks['gh_fine']} {toks['bearer']} {toks['drive_https']}",
                    "predicted_outcome": f"Clean {toks['aws_key']}",
                    "observed_outcome": f"Removed {toks['jwt']} and {toks['slack_token']} for SecretClientAlpha",
                    "baseline_score": 0.5,
                    "candidate_score": 1.0,
                    "verdict": "Accepted",
                    "notes": f"Pem {toks['pem']} and {toks['stripe_key']}",
                },
            )
            record_global_lesson(
                {
                    "problem_id": "GLOBAL_TOKEN_AUDIT",
                    "stack_tags": ["python"],
                    "verdict": "Rejected",
                    "score_delta": -0.5,
                    "target": "auth.py",
                    "rationale": f"Avoid hardcoding {toks['gh_pat']} or {toks['openai_key']}",
                    "observed_outcome": f"Blocked {toks['email']} at {toks['drive_bare']}",
                },
                home_dir=home,
            )

            # 1. export_sync_bundle (CSV + batch JSON + Playbook MD)
            bundle = export_sync_bundle(ledger)
            self.assertEqual(bundle["redaction_notice"], REDACTION_LIMIT_NOTICE)
            for path_key in ("csv_path", "batch_path", "playbook_path"):
                content = Path(bundle[path_key]).read_text(encoding="utf-8")
                for name in ("email", "win_spaced", "unix_home", "gh_fine", "bearer", "drive_https", "aws_key", "jwt", "slack_token", "pem", "stripe_key"):
                    self.assertNotIn(toks[name], content, f"{path_key} leaked {name}")
                self.assertNotIn("Jane Doe", content)
            playbook_text = Path(bundle["playbook_path"]).read_text(encoding="utf-8")
            self.assertIn(REDACTION_LIMIT_NOTICE, playbook_text)

            # 2. export_community_lessons (dry_run + write) auto-redacts project identifier too
            comm_dry = export_community_lessons(ledger, dry_run=True)
            self.assertEqual(comm_dry["redaction_notice"], REDACTION_LIMIT_NOTICE)
            self.assertNotIn("SecretClientAlpha", comm_dry["preview_markdown"])
            self.assertIn(REDACTION_LIMIT_NOTICE, comm_dry["preview_markdown"])

            comm = export_community_lessons(ledger)
            self.assertEqual(comm["redaction_notice"], REDACTION_LIMIT_NOTICE)
            for path_key in ("md_path", "json_path"):
                content = Path(comm[path_key]).read_text(encoding="utf-8")
                self.assertNotIn("SecretClientAlpha", content, f"{path_key} leaked project identifier")
                for name in ("gh_fine", "bearer", "drive_https", "jwt", "slack_token"):
                    self.assertNotIn(toks[name], content, f"{path_key} leaked {name}")

            # 3. export_global_lessons
            gl_out = Path(tmp) / "exported_lessons.jsonl"
            gl_res = export_global_lessons(gl_out, home_dir=home)
            self.assertEqual(gl_res["redaction_notice"], REDACTION_LIMIT_NOTICE)
            gl_text = gl_out.read_text(encoding="utf-8")
            for name in ("gh_pat", "openai_key", "email", "drive_bare"):
                self.assertNotIn(toks[name], gl_text, f"export_global_lessons leaked {name}")

    def test_conversations_strictly_local_only_never_auto_exported_or_synced(self) -> None:
        trap = "CONVO_LOCAL_ONLY_TRAP_9F3A"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "LocalOnlyProj"
            home = Path(tmp) / "home"
            boot = bootstrap_project(root, project_name="LocalOnlyProj", ide="minimal", home_dir=home)
            # Default init gitignores CONVERSATION_LOG.md and embeds redaction notice
            self.assertTrue(boot["conversation_log"]["gitignored"])
            self.assertIn("CONVERSATION_LOG.md", (root / ".gitignore").read_text(encoding="utf-8"))
            self.assertIn(REDACTION_LIMIT_NOTICE, (root / "CONVERSATION_LOG.md").read_text(encoding="utf-8"))

            # Adding a turn without sync_md_path does NOT touch CONVERSATION_LOG.md
            add_conversation_turn(
                prompt=f"Private user thought {trap}",
                insight=f"Private insight {trap}",
                pareto_80_20=f"Private takeaway {trap}",
                project="LocalOnlyProj",
                home_dir=home,
            )
            self.assertNotIn(trap, (root / "CONVERSATION_LOG.md").read_text(encoding="utf-8"))

            ledger = root / "sim_ledger.json"
            append_entry(
                ledger,
                {
                    "problem_id": "SYNC_ISOLATION",
                    "model": "TestModel",
                    "context": "unit",
                    "target": "app.py",
                    "rationale": "Normal SIM rationale",
                    "predicted_outcome": "Pass",
                    "observed_outcome": "Pass",
                    "verdict": "Accepted",
                },
            )

            # None of workspace_sync exports or status briefings may read or leak Layer C conversations.jsonl
            bundle = export_sync_bundle(ledger)
            comm = export_community_lessons(ledger)
            gl_out = Path(tmp) / "gl.jsonl"
            export_global_lessons(gl_out, home_dir=home)
            push = push_sync_bundle(ledger, home_dir=home, dry_run=True, which_fn=lambda _: "/fake/gdrive")

            for out_file in (
                Path(bundle["csv_path"]),
                Path(bundle["batch_path"]),
                Path(bundle["playbook_path"]),
                Path(comm["md_path"]),
                Path(comm["json_path"]),
                gl_out,
            ):
                self.assertNotIn(trap, out_file.read_text(encoding="utf-8"), f"{out_file.name} leaked Layer C conversation")

            for cmd in push["commands"]:
                joined = " ".join(cmd)
                self.assertNotIn("conversations.jsonl", joined)
                self.assertNotIn("CONVERSATION_LOG.md", joined)

            status_md = render_markdown(build_status(root, home_dir=home, probe=False))
            self.assertNotIn(trap, status_md)


if __name__ == "__main__":
    unittest.main()
