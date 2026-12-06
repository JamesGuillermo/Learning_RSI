"""Permanent cross-version upgrade & zero-loss memory retention tests (v0.5 -> v0.6 -> v0.7 -> v0.8+).

Every future schema release (v0.9, v1.0, ...) MUST keep these fixtures green and append
a prior-version fixture proving 0 lost SIM entries, 0 lost Learned Rules, and 0 lost
`$CRSI_HOME/.crsi/` records across upgrades.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from crsi_kit.init_project import bootstrap_project
from crsi_kit.loop_runner import snapshot_baseline
from crsi_kit.sim_store import (
    LEARNED_RULES_END,
    LEARNED_RULES_START,
    SCHEMA_VERSION,
    load_ledger,
)
from crsi_kit.upgrader import upgrade_project


def _write_home_memory(home: Path) -> None:
    crsi_dir = home / ".crsi"
    crsi_dir.mkdir(parents=True, exist_ok=True)
    lessons = [
        {
            "timestamp": "2026-09-01T10:00:00+00:00",
            "problem_id": "WIN_LOCK",
            "stack_tags": ["python"],
            "verdict": "Accepted",
            "score_delta": 0.5,
            "target_type": "sim_store.py",
            "rationale": "Retry transient PermissionError on Windows NTFS lock",
            "observed_outcome": "Passed 24-thread stress test",
        },
        {
            "timestamp": "2026-09-02T10:00:00+00:00",
            "problem_id": "BROAD_MATCH",
            "stack_tags": ["python"],
            "verdict": "Rejected",
            "score_delta": -0.2,
            "target_type": "router.py",
            "rationale": "Avoid broad keyword catchall",
            "observed_outcome": "Regressed 2 cases",
        },
    ]
    (crsi_dir / "lessons.jsonl").write_text(
        "\n".join(json.dumps(item) for item in lessons) + "\n",
        encoding="utf-8",
    )
    (crsi_dir / "profiles.json").write_text(
        json.dumps({"active_profile": "personal", "profiles": {"personal": {"account": "user@example.com"}}}, indent=2),
        encoding="utf-8",
    )
    (crsi_dir / "device.json").write_text(json.dumps({"device_alias": "pc01"}), encoding="utf-8")
    (crsi_dir / "environment.md").write_text("# Local Machine Notes\n- Windows 11\n", encoding="utf-8")


class TestZeroLossVersionUpgrades(unittest.TestCase):
    def test_v05_v06_legacy_local_ledger_rescue_and_v10_schema_migration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj = root / "LegacyV06Project"
            home = root / "home"
            proj.mkdir()
            _write_home_memory(home)

            # Simulate v0.5/v0.6 project storing v1.0 ledger inside .crsi_local/sim_ledger.json
            legacy_dir = proj / ".crsi_local"
            legacy_dir.mkdir()
            legacy_ledger = {
                "schema_version": "1.0",
                "project": "LegacyV06Project",
                "stacks": ["python"],
                "updated_at": "2026-08-01T00:00:00+00:00",
                "entries": [
                    {
                        "id": "SIM-0001",
                        "timestamp": "2026-08-01T00:01:00+00:00",
                        "problem_id": "OLD_BUG",
                        "stack_tags": ["python"],
                        "model": "ModelA",
                        "context": "legacy test",
                        "target": "app.py",
                        "rationale": "First attempt failed",
                        "predicted_outcome": "Pass",
                        "observed_outcome": "Fail",
                        "verdict": "Rejected",
                        "custom_legacy_field": "preserve-me-v10",
                    },
                    {
                        "id": "SIM-0002",
                        "timestamp": "2026-08-01T00:05:00+00:00",
                        "problem_id": "OLD_BUG",
                        "stack_tags": ["python"],
                        "model": "ModelB",
                        "context": "legacy test",
                        "target": "app.py",
                        "rationale": "Fix root cause cleanly",
                        "predicted_outcome": "Pass",
                        "observed_outcome": "Pass",
                        "verdict": "Accepted",
                    },
                ],
            }
            (legacy_dir / "sim_ledger.json").write_text(json.dumps(legacy_ledger, indent=2), encoding="utf-8")

            custom_eval = "# CUSTOM USER EVAL CHECKS\nimport json\nprint(json.dumps({'score': 1.0}))\n"
            (proj / "eval_suite").mkdir()
            (proj / "eval_suite" / "eval.py").write_text(custom_eval, encoding="utf-8")

            receipt = upgrade_project(proj, home_dir=home)
            self.assertTrue(receipt["upgraded"])
            self.assertTrue(receipt["legacy_merged"])
            self.assertEqual(receipt["from_schema"], "1.0")
            self.assertEqual(receipt["to_schema"], SCHEMA_VERSION)
            self.assertEqual(receipt["entries_after"], 2)
            self.assertTrue(receipt["custom_eval_preserved"])
            self.assertEqual(receipt["home_memory"]["lessons_count"], 2)
            self.assertTrue(receipt["home_memory"]["profiles_exists"])

            # Canonical ledger migrated, custom unknown field preserved, legacy duplicate retired
            canonical = load_ledger(proj / "sim_ledger.json")
            self.assertEqual(canonical["schema_version"], SCHEMA_VERSION)
            self.assertEqual([e["id"] for e in canonical["entries"]], ["SIM-0001", "SIM-0002"])
            self.assertEqual(canonical["entries"][0].get("custom_legacy_field"), "preserve-me-v10")
            self.assertIn("failure_signatures", canonical["entries"][0])
            self.assertFalse((legacy_dir / "sim_ledger.json").exists())
            self.assertTrue((proj / "SIM_LEDGER.md").is_file())

            # Custom eval_suite/eval.py untouched
            self.assertEqual((proj / "eval_suite" / "eval.py").read_text(encoding="utf-8"), custom_eval)

            # Backup created with manifest + original legacy ledger
            backup_dir = Path(receipt["backup_dir"])
            self.assertTrue((backup_dir / "backup_manifest.json").is_file())
            self.assertTrue((backup_dir / "project" / ".crsi_local" / "sim_ledger.json").is_file())
            self.assertTrue((backup_dir / "home_crsi" / "lessons.jsonl").is_file())

    def test_v07_upgrade_preserves_learned_rules_custom_prose_and_rebuilds_stale_caches(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj = root / "V07Project"
            home = root / "home"
            proj.mkdir()
            _write_home_memory(home)

            learned_block = (
                f"{LEARNED_RULES_START}\n"
                "## Learned Rules (Promoted from SIM)\n"
                "- **[SIM-0001 · `AUTH_FIX`]** Do: Always check auth before mutation _(verified: 10/10)_\n"
                f"{LEARNED_RULES_END}\n"
            )
            agents_text = (
                "# Team Project Instructions\n"
                "Always keep API backwards compatible.\n\n"
                "<!-- crsi:start -->\n"
                "# Old v0.7 CRSI Protocol Block\n"
                "Old instructions.\n"
                "<!-- crsi:end -->\n\n"
                + learned_block
            )
            (proj / "AGENTS.md").write_text(agents_text, encoding="utf-8")
            (proj / "app.py").write_text("X = 1\n", encoding="utf-8")

            custom_eval = "import json\n# Custom v0.7 check\nprint(json.dumps({'score': 1.0}))\n"
            (proj / "eval_suite").mkdir()
            (proj / "eval_suite" / "eval.py").write_text(custom_eval, encoding="utf-8")

            v07_ledger = {
                "schema_version": "1.1",
                "project": "V07Project",
                "stacks": ["python"],
                "updated_at": "2026-10-01T00:00:00+00:00",
                "entries": [
                    {
                        "id": "SIM-0001",
                        "timestamp": "2026-10-01T00:00:00+00:00",
                        "problem_id": "AUTH_FIX",
                        "stack_tags": ["python"],
                        "model": "ModelX",
                        "context": "v0.7 test",
                        "target": "app.py",
                        "rationale": "Always check auth before mutation",
                        "predicted_outcome": "Pass",
                        "observed_outcome": "10/10",
                        "verdict": "Accepted",
                        "extra_future_meta": {"origin": "v0.7"},
                    }
                ],
            }
            (proj / "sim_ledger.json").write_text(json.dumps(v07_ledger, indent=2), encoding="utf-8")

            # Seed stale v1 SQLite cache + stale eval cache
            stale_db = proj / ".crsi_index.sqlite"
            con = sqlite3.connect(str(stale_db))
            con.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
            con.execute("INSERT INTO meta VALUES ('schema_version', '1')")
            con.commit()
            con.close()
            (proj / ".crsi_eval_cache.json").write_text(json.dumps({"schema_version": "1", "entries": {"k": {}}}), encoding="utf-8")

            receipt = upgrade_project(proj, refresh_templates=True, home_dir=home)
            self.assertTrue(receipt["upgraded"])
            self.assertTrue(receipt["learned_rules_preserved"])
            self.assertTrue(receipt["custom_eval_preserved"])
            self.assertTrue(receipt["eval_cache_cleared"])
            self.assertTrue(receipt["caches_rebuilt"])
            self.assertEqual(receipt["entries_before"], 1)
            self.assertEqual(receipt["entries_after"], 1)
            self.assertEqual(receipt["templates_refreshed"].get("agents_md"), "updated")

            # Verify AGENTS.md refreshed CRSI block while preserving custom prose AND Learned Rules
            updated_agents = (proj / "AGENTS.md").read_text(encoding="utf-8")
            self.assertIn("Always keep API backwards compatible.", updated_agents)
            self.assertIn(learned_block.strip(), updated_agents)
            self.assertNotIn("Old v0.7 CRSI Protocol Block", updated_agents)
            self.assertIn("crsi-status", updated_agents)

            # Verify custom eval & unknown entry metadata preserved
            self.assertEqual((proj / "eval_suite" / "eval.py").read_text(encoding="utf-8"), custom_eval)
            after_ledger = load_ledger(proj / "sim_ledger.json")
            self.assertEqual(after_ledger["entries"][0]["extra_future_meta"], {"origin": "v0.7"})

            # Verify idempotency on second run
            second = upgrade_project(proj, refresh_templates=True, home_dir=home)
            self.assertEqual(second["entries_before"], 1)
            self.assertEqual(second["entries_after"], 1)
            self.assertEqual(second["templates_refreshed"].get("agents_md"), "unchanged")

    def test_dry_run_modifies_zero_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj = root / "DryRunProj"
            home = root / "home"
            proj.mkdir()
            _write_home_memory(home)
            ledger_raw = json.dumps(
                {
                    "schema_version": "1.0",
                    "project": "DryRunProj",
                    "stacks": ["python"],
                    "entries": [],
                }
            )
            (proj / "sim_ledger.json").write_text(ledger_raw, encoding="utf-8")

            receipt = upgrade_project(proj, dry_run=True, refresh_templates=True, home_dir=home)
            self.assertTrue(receipt["dry_run"])
            self.assertFalse(receipt["upgraded"])
            self.assertIsNone(receipt["backup_dir"])
            self.assertEqual((proj / "sim_ledger.json").read_text(encoding="utf-8"), ledger_raw)
            self.assertFalse((proj / ".crsi_local" / "upgrade_backups").exists())

    def test_upgrade_refuses_when_snapshot_pending(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj = root / "PendingProj"
            ctrl = root / "ctrl"
            proj.mkdir()
            (proj / "app.py").write_text("X = 1\n", encoding="utf-8")
            (proj / "eval_ok.py").write_text("import json\nprint(json.dumps({'score': 1.0}))\n", encoding="utf-8")
            snapshot_baseline(
                proj,
                targets=["app.py"],
                eval_cmd=f'"{sys.executable}" eval_ok.py',
                controller_dir=ctrl,
            )
            with self.assertRaises(RuntimeError) as ctx:
                upgrade_project(proj, controller_dir=ctrl)
            self.assertIn("snapshot", str(ctx.exception).lower())

    def test_bootstrap_overwrite_templates_preserves_learned_rules_and_user_prose(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "BootProj"
            proj.mkdir()
            learned = (
                f"{LEARNED_RULES_START}\n"
                "## Learned Rules (Promoted from SIM)\n"
                "- **[SIM-0018 · `FILE_LOCK`]** Do: Retry transient PermissionError\n"
                f"{LEARNED_RULES_END}\n"
            )
            (proj / "AGENTS.md").write_text(
                "# Custom Header\nKeep this note.\n\n"
                "<!-- CRSI-SIM:START -->\nOld block\n<!-- CRSI-SIM:END -->\n\n"
                + learned,
                encoding="utf-8",
            )
            bootstrap_project(proj, ide="vscode", overwrite_templates=True)
            after = (proj / "AGENTS.md").read_text(encoding="utf-8")
            self.assertIn("# Custom Header\nKeep this note.", after)
            self.assertIn(learned.strip(), after)
            self.assertIn("<!-- CRSI-SIM:START -->", after)
            self.assertNotIn("Old block", after)

    def test_cli_crsi_sim_upgrade_json_and_dry_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj = root / "CliProj"
            home = root / "home"
            proj.mkdir()
            _write_home_memory(home)
            (proj / "sim_ledger.json").write_text(
                json.dumps({"schema_version": "1.0", "project": "CliProj", "entries": []}),
                encoding="utf-8",
            )
            env = os.environ.copy()
            env["CRSI_HOME"] = str(home)
            dry = subprocess.run(
                [sys.executable, "-m", "crsi_kit.sim_store", "--ledger", str(proj / "sim_ledger.json"), "upgrade", "--dry-run", "--json"],
                capture_output=True,
                text=True,
                env=env,
                check=True,
            )
            dry_json = json.loads(dry.stdout)
            self.assertTrue(dry_json["dry_run"])
            self.assertEqual(dry_json["home_memory"]["lessons_count"], 2)

            real = subprocess.run(
                [sys.executable, "-m", "crsi_kit.sim_store", "--ledger", str(proj / "sim_ledger.json"), "upgrade", "--json"],
                capture_output=True,
                text=True,
                env=env,
                check=True,
            )
            real_json = json.loads(real.stdout)
            self.assertTrue(real_json["upgraded"])
            self.assertEqual(real_json["to_schema"], SCHEMA_VERSION)

    def test_v087_to_v090_zero_loss_preserves_ledger_learned_rules_rules_and_gists(self) -> None:
        from crsi_kit.gist_store import add_gist, load_gists, validate_gist_journal
        from crsi_kit.rule_store import (
            approve_rule,
            load_global_rules,
            load_rules,
            propose_rule,
            validate_rule_journal,
        )
        from crsi_kit.sim_store import append_entry, init_ledger

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj = root / "V087ToV090Proj"
            home = root / "home"
            proj.mkdir()
            _write_home_memory(home)

            learned = (
                f"{LEARNED_RULES_START}\n"
                "## Learned Rules (Promoted from SIM)\n"
                "- **[SIM-0001 · `WIN_LOCK`]** Do: Retry transient PermissionError on NTFS\n"
                f"{LEARNED_RULES_END}\n"
            )
            (proj / "AGENTS.md").write_text(
                "# V087 Project\n<!-- crsi:start -->\nOld block\n<!-- crsi:end -->\n\n" + learned,
                encoding="utf-8",
            )
            (proj / "eval_suite").mkdir()
            custom_eval = "import json\nprint(json.dumps({'score': 1.0}))\n"
            (proj / "eval_suite" / "eval.py").write_text(custom_eval, encoding="utf-8")

            lp = init_ledger(proj, project_name="V087ToV090Proj", stacks=["python", "windows"])
            e1 = append_entry(
                lp,
                {
                    "problem_id": "WIN_LOCK",
                    "model": "ModelA",
                    "context": "v0.8.7 fixture",
                    "target": "lock.py",
                    "rationale": "Retry transient PermissionError",
                    "predicted_outcome": "Pass",
                    "observed_outcome": "Pass",
                    "verdict": "Accepted",
                },
            )
            rule = propose_rule(
                proj,
                when="Locking files on Windows NTFS",
                action_do="Retry PermissionError with backoff",
                because="DELETE_PENDING race",
                source_refs=[e1["id"]],
                stack_tags=["python", "windows"],
                concept_tags=["file_locking"],
            )
            approve_rule(proj, rule["rule_id"], review_note="Verified", promote_global=True, home_dir=home)
            add_gist(
                kind="mental_model",
                summary="Keep memory layers separated by epistemic bar.",
                concept_tags=["epistemic_separation"],
                epistemic_status="grounded_note",
                home_dir=home,
            )

            receipt = upgrade_project(proj, refresh_templates=True, home_dir=home)
            self.assertTrue(receipt["upgraded"])
            self.assertEqual(receipt["entries_before"], 1)
            self.assertEqual(receipt["entries_after"], 1)
            self.assertTrue(receipt["learned_rules_preserved"])
            self.assertTrue(receipt["custom_eval_preserved"])
            self.assertEqual(receipt["rules_before"], 2)
            self.assertEqual(receipt["rules_after"], 2)
            self.assertTrue(receipt["rules_preserved"])
            self.assertTrue(receipt["home_gists_preserved"])
            self.assertEqual(receipt["home_memory"]["lessons_count"], 2)
            self.assertEqual(receipt["home_memory"]["global_rules_count"], 1)
            self.assertEqual(receipt["home_memory"]["gists_count"], 1)

            # Confirm journals, Learned Rules, .gitignore (.crsi_rules.lock), and backups are 100% intact
            self.assertTrue(validate_rule_journal(proj)["valid"])
            self.assertEqual(len(load_rules(proj)), 1)
            self.assertEqual(len(load_global_rules(home_dir=home)), 1)
            self.assertTrue(validate_gist_journal(home_dir=home)["valid"])
            self.assertEqual(len(load_gists(home_dir=home)), 1)
            self.assertIn(learned.strip(), (proj / "AGENTS.md").read_text(encoding="utf-8"))
            self.assertIn(".crsi_rules.lock", (proj / ".gitignore").read_text(encoding="utf-8"))
            self.assertEqual(receipt["templates_refreshed"].get("gitignore"), "updated")
            backup_dir = Path(receipt["backup_dir"])
            self.assertTrue((backup_dir / "project" / "crsi_rules.jsonl").is_file())
            self.assertTrue((backup_dir / "home_crsi" / "gists.jsonl").is_file())
            self.assertTrue((backup_dir / "home_crsi" / "global_rules.jsonl").is_file())

            # Second upgrade with --refresh-templates reports gitignore unchanged (idempotent)
            second = upgrade_project(proj, refresh_templates=True, home_dir=home)
            self.assertEqual(second["templates_refreshed"].get("gitignore"), "unchanged")

    def test_v090_to_v091_zero_loss_upgrade_and_v2_to_v3_index_rebuild(self) -> None:
        from crsi_kit.gist_store import add_gist, gists_path, load_gists, reinforce_gist, validate_gist_journal
        from crsi_kit.memory_index import INDEX_SCHEMA_VERSION, index_path_for, search_unified_memories
        from crsi_kit.rule_store import (
            approve_rule,
            global_rules_path,
            load_global_rules,
            load_rules,
            propose_rule,
            rules_path_for,
            validate_rule_journal,
        )
        from crsi_kit.sim_store import append_entry, init_ledger

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj = root / "V090ToV091Proj"
            home = root / "home"
            proj.mkdir()
            _write_home_memory(home)

            learned = (
                f"{LEARNED_RULES_START}\n"
                "## Learned Rules (Promoted from SIM)\n"
                "- **[SIM-0001 · `PATH_CONFINE`]** Do: Always check Path.is_relative_to\n"
                f"{LEARNED_RULES_END}\n"
            )
            (proj / "AGENTS.md").write_text(
                "# V090 Project Notes\nKeep strict epistemic boundaries.\n\n"
                "<!-- CRSI-SIM:START -->\nOld v0.9.0 block\n<!-- CRSI-SIM:END -->\n\n"
                + learned,
                encoding="utf-8",
            )
            (proj / "eval_suite").mkdir()
            custom_eval = "import json\n# Custom v0.9.0 eval\nprint(json.dumps({'score': 1.0}))\n"
            (proj / "eval_suite" / "eval.py").write_text(custom_eval, encoding="utf-8")

            lp = init_ledger(proj, project_name="V090ToV091Proj", stacks=["python"])
            e1 = append_entry(
                lp,
                {
                    "problem_id": "PATH_CONFINE",
                    "model": "ModelA",
                    "context": "v0.9.0 fixture",
                    "target": "paths.py",
                    "rationale": "Use Path.is_relative_to instead of str.startswith",
                    "predicted_outcome": "Pass",
                    "observed_outcome": "Pass",
                    "verdict": "Accepted",
                },
            )
            e2 = append_entry(
                lp,
                {
                    "problem_id": "PATH_CONFINE",
                    "model": "ModelA",
                    "context": "v0.9.0 fixture",
                    "target": "paths.py",
                    "rationale": "Reject sibling prefix escape",
                    "predicted_outcome": "Pass",
                    "observed_outcome": "Blocked prefix escape",
                    "verdict": "Rejected",
                    "blocking_failures": ["path_escape"],
                    "score_delta": -0.5,
                },
            )
            rule = propose_rule(
                proj,
                when="Resolving relative file paths inside a root directory",
                action_do="Check Path.is_relative_to(root) and reject symlinks",
                action_avoid="Using str.startswith on resolved paths",
                because="Prevents sibling prefix escapes",
                source_refs=[e1["id"], e2["id"]],
                exceptions=["Explicitly whitelisted read-only external dataset mounts"],
                stack_tags=["python"],
                concept_tags=["path_confinement"],
            )
            approve_rule(proj, rule["rule_id"], review_note="Verified v0.9.0", promote_global=True, home_dir=home)
            g1 = add_gist(
                kind="mental_model",
                summary="Keep exploratory chat gists cleanly separated from verified engineering rules.",
                concept_tags=["epistemic_separation", "cognitive_memory"],
                epistemic_status="hypothesis",
                home_dir=home,
            )
            reinforce_gist(g1["gist_id"], note="Repeated in second session", upgrade_epistemic=True, home_dir=home)

            # Seed a legacy v0.9.0 Schema v2 SQLite index (memories only, no rules/gists tables)
            legacy_db = index_path_for(proj)
            con = sqlite3.connect(str(legacy_db))
            con.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
            con.execute("INSERT INTO meta VALUES ('schema_version', '2')")
            con.execute("CREATE TABLE memories (rowid INTEGER PRIMARY KEY, entry_id TEXT)")
            con.commit()
            con.close()

            # Snapshot canonical store bytes before upgrade to prove zero-loss byte integrity
            before_rules = rules_path_for(proj).read_bytes()
            before_global_rules = global_rules_path(home).read_bytes()
            before_gists = gists_path(home).read_bytes()
            before_lessons = (home / ".crsi" / "lessons.jsonl").read_bytes()

            receipt = upgrade_project(proj, refresh_templates=True, home_dir=home)
            self.assertTrue(receipt["upgraded"])
            self.assertEqual(receipt["entries_before"], 2)
            self.assertEqual(receipt["entries_after"], 2)
            self.assertTrue(receipt["learned_rules_preserved"])
            self.assertTrue(receipt["custom_eval_preserved"])
            self.assertTrue(receipt["rules_preserved"])
            self.assertTrue(receipt["home_gists_preserved"])
            self.assertTrue(receipt["caches_rebuilt"])

            # Byte-for-byte preservation across all canonical stores + custom eval
            self.assertEqual(rules_path_for(proj).read_bytes(), before_rules)
            self.assertEqual(global_rules_path(home).read_bytes(), before_global_rules)
            self.assertEqual(gists_path(home).read_bytes(), before_gists)
            self.assertEqual((home / ".crsi" / "lessons.jsonl").read_bytes(), before_lessons)
            self.assertEqual((proj / "eval_suite" / "eval.py").read_text(encoding="utf-8"), custom_eval)
            self.assertIn(learned.strip(), (proj / "AGENTS.md").read_text(encoding="utf-8"))
            self.assertIn("Keep strict epistemic boundaries.", (proj / "AGENTS.md").read_text(encoding="utf-8"))

            # Verify .crsi_index.sqlite was cleanly rebuilt from Schema v2 -> v3
            con2 = sqlite3.connect(str(legacy_db))
            try:
                meta = dict(con2.execute("SELECT key, value FROM meta").fetchall())
                tables = {r[0] for r in con2.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            finally:
                con2.close()
            self.assertEqual(meta.get("schema_version"), INDEX_SCHEMA_VERSION)
            self.assertTrue({"memories", "rules", "gists"}.issubset(tables))

            # Unified search queries v3 cleanly with matched_exceptions & strict epistemic separation
            res = search_unified_memories(
                proj,
                "path confinement external read-only dataset mounts epistemic separation",
                include_global=True,
                home_dir=home,
            )
            self.assertEqual(res["schema_version"], INDEX_SCHEMA_VERSION)
            self.assertTrue(res["rules"])
            self.assertTrue(res["rules"][0]["matched_exceptions"])
            self.assertTrue(res["gists"])
            self.assertTrue(all(not str(r.get("rule_id", "")).startswith("GIST-") for r in res["rules"]))
            self.assertTrue(validate_rule_journal(proj)["valid"])
            self.assertEqual(len(load_rules(proj)), 1)
            self.assertEqual(len(load_global_rules(home_dir=home)), 1)
            self.assertTrue(validate_gist_journal(home_dir=home)["valid"])
            self.assertEqual(len(load_gists(home_dir=home)), 1)

            # Second run is idempotent
            second = upgrade_project(proj, refresh_templates=True, home_dir=home)
            self.assertEqual(second["entries_after"], 2)
            self.assertEqual(second["templates_refreshed"].get("agents_md"), "unchanged")


if __name__ == "__main__":
    unittest.main()
