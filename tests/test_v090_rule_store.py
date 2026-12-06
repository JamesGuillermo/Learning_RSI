"""Regression tests for Plan 03 Layer A Conditional Rules (`crsi_kit.rule_store` & `crsi-sim rule` CLI)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from crsi_kit.rule_store import (
    RuleJournalError,
    add_rule_evidence,
    approve_rule,
    archive_rule,
    contest_rule,
    get_rule,
    global_rules_path,
    load_global_rules,
    load_rules,
    promote_rule_to_global,
    propose_rule,
    rules_lock_path_for,
    rules_path_for,
    supersede_rule,
    validate_rule_journal,
)
from crsi_kit.sim_store import append_entry, init_ledger, main as sim_main, sanitize_text


def _seed_ledger(root: Path) -> tuple[Path, dict[str, dict]]:
    """Initialize a project ledger with 3 realistic SIM entries for provenance tests."""
    ledger_path = init_ledger(root, project_name="demo_rules_proj", stacks=["python", "windows"])
    e1 = append_entry(
        ledger_path,
        {
            "problem_id": "NTFS_LOCK_RACE",
            "model": "test-model",
            "context": "unit",
            "target": "crsi_kit/sim_store.py",
            "rationale": "Open lockfile without PermissionError retry",
            "predicted_outcome": "Pass stress test",
            "observed_outcome": "Failed with PermissionError",
            "baseline_score": 1.0,
            "candidate_score": 0.5,
            "verdict": "Rejected",
            "blocking_failures": ["ntfs_delete_pending"],
        },
    )
    e2 = append_entry(
        ledger_path,
        {
            "problem_id": "NTFS_LOCK_RACE_VERIFY",
            "model": "test-model",
            "context": "unit",
            "target": "crsi_kit/sim_store.py",
            "rationale": "Retry transient PermissionError on Windows lock acquire/unlock",
            "predicted_outcome": "Pass 24-thread stress test",
            "observed_outcome": "Passed all checks",
            "baseline_score": 0.5,
            "candidate_score": 1.0,
            "verdict": "Accepted",
        },
    )
    e3 = append_entry(
        ledger_path,
        {
            "problem_id": "MOUNT_READONLY_EDGE",
            "model": "test-model",
            "context": "unit",
            "target": "crsi_kit/sim_store.py",
            "rationale": "Retry forever on genuinely read-only volume",
            "predicted_outcome": "Eventual lock success",
            "observed_outcome": "Timed out with blocking failure",
            "baseline_score": 1.0,
            "candidate_score": 0.25,
            "verdict": "Rejected",
            "blocking_failures": ["lock_timeout", "readonly_fs"],
        },
    )
    return ledger_path, {"e1": e1, "e2": e2, "e3": e3}


def _run_sim_cli(argv: list[str], *, env_extra: dict[str, str] | None = None) -> tuple[int, str, str]:
    out = io.StringIO()
    err = io.StringIO()
    ctx = mock.patch.dict(os.environ, env_extra, clear=False) if env_extra else mock.patch.dict(os.environ, {}, clear=False)
    with ctx, redirect_stdout(out), redirect_stderr(err):
        rc = sim_main(argv)
    return rc, out.getvalue(), err.getvalue()


class TestConditionalRuleStore(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._home_tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "proj"
        self.root.mkdir(parents=True, exist_ok=True)
        self.home = Path(self._home_tmp.name)
        self.ledger_path, self.entries = _seed_ledger(self.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()
        self._home_tmp.cleanup()

    def test_roundtrip_event_replay_and_unknown_additive_fields(self) -> None:
        r1 = propose_rule(
            self.root,
            when="Acquiring exclusive lockfiles on Windows NTFS",
            action_do="Retry transient PermissionError with bounded backoff",
            action_avoid="Fail immediately on first PermissionError",
            because="NTFS DELETE_PENDING race triggers transient PermissionError after unlink",
            source_refs=[self.entries["e1"]["id"]],
            exceptions=["Read-only mounted volume"],
            stack_tags=["Python", "Windows"],
            concept_tags=["file_locking", "ntfs_retry"],
            path_patterns=["crsi_kit/*.py"],
            proposed_by="test-agent",
        )
        self.assertTrue(r1["created"])
        self.assertFalse(r1["duplicate"])
        self.assertEqual(r1["rule_id"], "RULE-0001")
        self.assertEqual(r1["status"], "candidate")

        # Inject a forward-compatible additive field into the raw JSONL event and confirm replay preserves it
        jpath = rules_path_for(self.root)
        raw_lines = jpath.read_text(encoding="utf-8").splitlines()
        first_ev = json.loads(raw_lines[0])
        first_ev["future_extension_tag"] = "v1.1-preview"
        jpath.write_text(json.dumps(first_ev) + "\n", encoding="utf-8")

        replayed = load_rules(self.root, include_history=True)
        self.assertEqual(len(replayed), 1)
        self.assertEqual(replayed[0]["future_extension_tag"], "v1.1-preview")
        self.assertEqual(len(replayed[0]["history"]), 1)
        self.assertEqual(replayed[0]["scope"]["stack_tags"], ["python", "windows"])
        self.assertEqual(replayed[0]["scope"]["concept_tags"], ["file_locking", "ntfs_retry"])
        self.assertEqual(replayed[0]["exceptions"], ["Read-only mounted volume"])

    def test_fabricated_sim_ref_rejected_across_mutations_and_validate(self) -> None:
        with self.assertRaises(RuleJournalError):
            propose_rule(
                self.root,
                when="Writing config files",
                action_do="Use atomic replace",
                because="Avoid half-written files",
                source_refs=["SIM-9999"],
            )

        r1 = propose_rule(
            self.root,
            when="Writing config files",
            action_do="Use atomic replace",
            because="Avoid half-written files",
            source_refs=[self.entries["e1"]["id"]],
        )
        with self.assertRaises(RuleJournalError):
            add_rule_evidence(self.root, r1["rule_id"], supporting_refs=["SIM-8888"])
        with self.assertRaises(RuleJournalError):
            contest_rule(self.root, r1["rule_id"], source_refs=["SIM-7777"], review_note="Fake ref")

        # Tamper JSONL directly to inject a fabricated SIM ID and verify validator fails closed
        jpath = rules_path_for(self.root)
        ev = json.loads(jpath.read_text(encoding="utf-8").splitlines()[0])
        ev["source_refs"] = ["SIM-9999"]
        jpath.write_text(json.dumps(ev) + "\n", encoding="utf-8")

        val = validate_rule_journal(self.root)
        self.assertFalse(val["valid"])
        codes = {err["code"] for err in val["errors"]}
        self.assertIn("unknown_sim_ref", codes)

    def test_deterministic_evidence_derivation_overrides_tampered_salience(self) -> None:
        r1 = propose_rule(
            self.root,
            when="Locking shared state under contention",
            action_do="Retry PermissionError cleanly",
            because="Prevents flaky crashes",
            source_refs=[self.entries["e1"]["id"]],
        )
        self.assertEqual(r1["evidence"]["distinct_tasks"], 1)
        self.assertEqual(r1["evidence"]["blocking_severity"], 1)
        self.assertAlmostEqual(r1["evidence"]["max_negative_delta"], 0.5)

        r1 = add_rule_evidence(
            self.root,
            r1["rule_id"],
            supporting_refs=[self.entries["e2"]["id"]],
            contradicting_refs=[self.entries["e3"]["id"]],
        )
        # Supporting refs span 2 distinct problem_ids (NTFS_LOCK_RACE, NTFS_LOCK_RACE_VERIFY)
        # Blocking failures across e1 (1) + e2 (0) + e3 (2) = 3; worst negative delta = abs(-0.75) = 0.75
        self.assertEqual(r1["evidence"]["distinct_tasks"], 2)
        self.assertEqual(r1["evidence"]["blocking_severity"], 3)
        self.assertAlmostEqual(r1["evidence"]["max_negative_delta"], 0.75)

        # Tamper stored evidence in JSONL and verify replay recomputes truth from sim_ledger.json
        jpath = rules_path_for(self.root)
        lines = jpath.read_text(encoding="utf-8").splitlines()
        ev0 = json.loads(lines[0])
        ev0["evidence"] = {
            "supporting_refs": [self.entries["e1"]["id"]],
            "contradicting_refs": [],
            "distinct_tasks": 999,
            "blocking_severity": 999,
            "max_negative_delta": 99.0,
        }
        lines[0] = json.dumps(ev0)
        jpath.write_text("\n".join(lines) + "\n", encoding="utf-8")

        materialized = get_rule(self.root, r1["rule_id"])
        self.assertEqual(materialized["evidence"]["distinct_tasks"], 2)
        self.assertEqual(materialized["evidence"]["blocking_severity"], 3)
        self.assertAlmostEqual(materialized["evidence"]["max_negative_delta"], 0.75)

    def test_full_lifecycle_transitions_duplicate_guard_and_illegal_transitions(self) -> None:
        r1 = propose_rule(
            self.root,
            when="Locking files on Windows",
            action_do="Retry transient PermissionError",
            action_avoid="Abort on first PermissionError",
            because="DELETE_PENDING race",
            source_refs=[self.entries["e1"]["id"]],
            stack_tags=["python", "windows"],
            concept_tags=["file_locking"],
        )
        # Duplicate identical proposal returns existing rule idempotently
        dup = propose_rule(
            self.root,
            when="  locking files on windows ",
            action_do="Retry transient PermissionError",
            action_avoid="Abort on first PermissionError",
            because="Different wording should still dedupe",
            source_refs=[self.entries["e2"]["id"]],
            stack_tags=["windows", "python"],
            concept_tags=["file_locking"],
        )
        self.assertTrue(dup["duplicate"])
        self.assertFalse(dup["created"])
        self.assertEqual(dup["rule_id"], r1["rule_id"])
        self.assertEqual(len(load_rules(self.root)), 1)

        # candidate -> active -> contested -> active (re-approved) -> superseded -> archived
        active = approve_rule(self.root, r1["rule_id"], review_note="Verified on CI")
        self.assertEqual(active["status"], "active")
        self.assertIsNotNone(active["reviewed_at"])

        # Cannot approve already-active rule
        with self.assertRaises(RuleJournalError):
            approve_rule(self.root, r1["rule_id"], review_note="Double approve")

        contested = contest_rule(
            self.root,
            r1["rule_id"],
            source_refs=[self.entries["e3"]["id"]],
            review_note="Fails on read-only mount",
        )
        self.assertEqual(contested["status"], "contested")
        self.assertIn(self.entries["e3"]["id"], contested["evidence"]["contradicting_refs"])

        reapproved = approve_rule(self.root, r1["rule_id"], review_note="Exception documented")
        self.assertEqual(reapproved["status"], "active")

        r2 = propose_rule(
            self.root,
            when="Locking files on writable Windows volumes",
            action_do="Retry transient PermissionError up to 25 times",
            because="Bounded retry avoids infinite loop on read-only media",
            source_refs=[self.entries["e2"]["id"]],
            supersedes=r1["rule_id"],
        )
        superseded = supersede_rule(self.root, r1["rule_id"], by_rule_id=r2["rule_id"], review_note="Replaced by bounded version")
        self.assertEqual(superseded["status"], "superseded")
        self.assertEqual(superseded["superseded_by"], r2["rule_id"])

        # Cannot approve or contest a superseded rule
        with self.assertRaises(RuleJournalError):
            approve_rule(self.root, r1["rule_id"])
        with self.assertRaises(RuleJournalError):
            contest_rule(self.root, r1["rule_id"], source_refs=[self.entries["e3"]["id"]])

        archived = archive_rule(self.root, r1["rule_id"], review_note="Retired")
        self.assertEqual(archived["status"], "archived")

        # Cannot archive twice or add evidence to archived rule
        with self.assertRaises(RuleJournalError):
            archive_rule(self.root, r1["rule_id"])
        with self.assertRaises(RuleJournalError):
            add_rule_evidence(self.root, r1["rule_id"], supporting_refs=[self.entries["e2"]["id"]])

        # Filtering by status & full history preservation
        self.assertEqual([r["rule_id"] for r in load_rules(self.root, status="archived")], [r1["rule_id"]])
        self.assertEqual([r["rule_id"] for r in load_rules(self.root, status="candidate")], [r2["rule_id"]])
        full_r1 = get_rule(self.root, r1["rule_id"], include_history=True)
        self.assertEqual(
            [ev["event_type"] for ev in full_r1["history"]],
            ["rule_proposed", "rule_approved", "rule_contested", "rule_approved", "rule_superseded", "rule_archived"],
        )
        val = validate_rule_journal(self.root)
        self.assertTrue(val["valid"])
        self.assertEqual(val["rule_count"], 2)

    def test_supersede_cycle_rejection_direct_and_three_node(self) -> None:
        r1 = propose_rule(self.root, when="Case 1", action_do="Do 1", because="B1", source_refs=[self.entries["e1"]["id"]])
        r2 = propose_rule(self.root, when="Case 2", action_do="Do 2", because="B2", source_refs=[self.entries["e2"]["id"]])
        r3 = propose_rule(self.root, when="Case 3", action_do="Do 3", because="B3", source_refs=[self.entries["e2"]["id"]])

        # Self-supersede rejected
        with self.assertRaises(RuleJournalError):
            supersede_rule(self.root, r1["rule_id"], by_rule_id=r1["rule_id"])

        # Nonexistent target rejected
        with self.assertRaises(KeyError):
            supersede_rule(self.root, r1["rule_id"], by_rule_id="RULE-9999")

        # r2 supersedes r1, r3 supersedes r2 -> r1 cannot supersede r3 (3-node cycle)
        supersede_rule(self.root, r1["rule_id"], by_rule_id=r2["rule_id"])
        with self.assertRaises(RuleJournalError):
            supersede_rule(self.root, r2["rule_id"], by_rule_id=r1["rule_id"])

        supersede_rule(self.root, r2["rule_id"], by_rule_id=r3["rule_id"])
        with self.assertRaises(RuleJournalError):
            supersede_rule(self.root, r3["rule_id"], by_rule_id=r1["rule_id"])

        val = validate_rule_journal(self.root)
        self.assertTrue(val["valid"])

    def test_corrupt_jsonl_line_fails_closed_with_line_number(self) -> None:
        propose_rule(self.root, when="Case A", action_do="Do A", because="Because A", source_refs=[self.entries["e1"]["id"]])
        jpath = rules_path_for(self.root)
        with jpath.open("a", encoding="utf-8") as fh:
            fh.write("{truncated_json_line\n")

        val = validate_rule_journal(self.root)
        self.assertFalse(val["valid"])
        self.assertEqual(val["errors"][0]["code"], "corrupt_jsonl")
        self.assertEqual(val["errors"][0]["line"], 2)

        with self.assertRaises(RuleJournalError) as ctx:
            load_rules(self.root)
        self.assertIn("line 2", str(ctx.exception))

    def test_global_rule_isolation_and_privacy_scrubbing(self) -> None:
        # Dynamically construct sensitive strings so test_hygiene.py stays clean
        win_home = "C:" + chr(92) + "Users" + chr(92) + "private_alice" + chr(92) + "secrets"
        unix_home = "/" + "home/" + "private_bob/project"
        secret_tok = "AIza" + "Z" * 34
        priv_email = "private_dev" + "@" + "internal-corp.org"
        drive_url = "https://" + "docs.google.com/document/d/" + "B" * 28 + "/edit"

        r1 = propose_rule(
            self.root,
            when=f"Opening lock near {win_home}",
            action_do=f"Retry instead of emailing {priv_email}",
            action_avoid=f"Never log {secret_tok}",
            because=f"Seen in {drive_url}",
            source_refs=[self.entries["e1"]["id"]],
            stack_tags=["python", "windows"],
            concept_tags=["file_locking"],
            path_patterns=["crsi_kit/*.py", win_home + "/file.py", unix_home + "/a.py", "../escape.py"],
        )

        # Candidate rules cannot be promoted globally
        with self.assertRaises(RuleJournalError):
            promote_rule_to_global(self.root, r1["rule_id"], home_dir=self.home)

        approved = approve_rule(self.root, r1["rule_id"], review_note="Approved", promote_global=True, home_dir=self.home)
        self.assertIn("promoted_global", approved)

        gpath = global_rules_path(self.home)
        self.assertTrue(gpath.is_file())
        raw_global = gpath.read_text(encoding="utf-8")
        self.assertNotIn("private_alice", raw_global)
        self.assertNotIn("private_bob", raw_global)
        self.assertNotIn(secret_tok, raw_global)
        self.assertNotIn(priv_email, raw_global)
        self.assertNotIn("B" * 28, raw_global)
        self.assertIn("[USER_HOME]", raw_global)
        self.assertIn("[REDACTED_EMAIL]", raw_global)
        self.assertIn("[REDACTED_SECRET]", raw_global)
        self.assertIn("[DRIVE_URL]", raw_global)

        globals_loaded = load_global_rules(home_dir=self.home, concept_tags=["file_locking"])
        self.assertEqual(len(globals_loaded), 1)
        self.assertEqual(globals_loaded[0]["scope"]["path_patterns"], ["crsi_kit/*.py"])

        # Re-promoting is idempotent (updates rather than duplicating)
        second = promote_rule_to_global(self.root, r1["rule_id"], home_dir=self.home)
        self.assertTrue(second["updated"])
        self.assertEqual(len(load_global_rules(home_dir=self.home)), 1)

        # Separate CRSI_HOME sees zero rules
        with tempfile.TemporaryDirectory() as other_home:
            self.assertEqual(load_global_rules(home_dir=other_home), [])

    def test_multidevice_id_mode(self) -> None:
        r1 = propose_rule(
            self.root,
            when="Multi-device offline edit",
            action_do="Use collision-free IDs",
            because="Avoid merge collisions across PCs",
            source_refs=[self.entries["e2"]["id"]],
            id_mode="multi-device",
            device_alias="laptop1",
            home_dir=self.home,
        )
        self.assertTrue(r1["rule_id"].startswith("RULE-laptop1-"))
        full = get_rule(self.root, r1["rule_id"], include_history=True)
        self.assertTrue(full["history"][0]["event_id"].startswith("EVT-laptop1-"))

    def test_multithread_windows_lock_stress(self) -> None:
        total_workers = 16

        def _worker(idx: int) -> str:
            res = propose_rule(
                self.root,
                when=f"Concurrent invariant condition #{idx}",
                action_do=f"Enforce atomic guard #{idx}",
                because=f"Prevent race #{idx}",
                source_refs=[self.entries["e1"]["id"]],
                concept_tags=[f"tag_{idx}"],
            )
            return res["rule_id"]

        with ThreadPoolExecutor(max_workers=8) as pool:
            ids = list(pool.map(_worker, range(total_workers)))

        self.assertEqual(len(set(ids)), total_workers)
        loaded = load_rules(self.root)
        self.assertEqual(len(loaded), total_workers)
        val = validate_rule_journal(self.root)
        self.assertTrue(val["valid"])
        self.assertEqual(val["rule_count"], total_workers)
        self.assertFalse(rules_lock_path_for(self.root).exists())

    def test_cli_json_and_text_contracts_all_subcommands(self) -> None:
        env = {"CRSI_HOME": str(self.home)}
        base = ["--ledger", str(self.ledger_path), "rule"]

        # 1. propose --json
        rc, out, err = _run_sim_cli(
            [
                *base,
                "propose",
                "--when",
                "Acquiring file lock on Windows",
                "--do",
                "Retry PermissionError",
                "--avoid",
                "Crash on transient NTFS lock",
                "--because",
                "DELETE_PENDING race",
                "--exception",
                "Read-only filesystem",
                "--source-ref",
                self.entries["e1"]["id"],
                self.entries["e2"]["id"],
                "--concept-tags",
                "file_locking",
                "ntfs_retry",
                "--stack-tags",
                "python",
                "windows",
                "--json",
            ],
            env_extra=env,
        )
        self.assertEqual(rc, 0, err)
        prop = json.loads(out)
        self.assertEqual(prop["rule_id"], "RULE-0001")
        self.assertEqual(prop["evidence"]["distinct_tasks"], 2)
        self.assertEqual(prop["exceptions"], ["Read-only filesystem"])

        # 2. list --status candidate --json
        rc, out, err = _run_sim_cli([*base, "list", "--status", "candidate", "--json"], env_extra=env)
        self.assertEqual(rc, 0, err)
        listed = json.loads(out)
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0]["rule_id"], "RULE-0001")

        # 3. approve --promote-global --json
        rc, out, err = _run_sim_cli(
            [*base, "approve", "RULE-0001", "--note", "Verified across 2 tasks", "--promote-global", "--json"],
            env_extra=env,
        )
        self.assertEqual(rc, 0, err)
        appr = json.loads(out)
        self.assertEqual(appr["status"], "active")
        self.assertIn("promoted_global", appr)

        # list --global --json confirms CRSI_HOME isolation
        rc, out, err = _run_sim_cli([*base, "list", "--global", "--json"], env_extra=env)
        self.assertEqual(rc, 0, err)
        self.assertEqual(len(json.loads(out)), 1)

        # 4. contest --json
        rc, out, err = _run_sim_cli(
            [*base, "contest", "RULE-0001", "--source-ref", self.entries["e3"]["id"], "--note", "Readonly edge", "--json"],
            env_extra=env,
        )
        self.assertEqual(rc, 0, err)
        self.assertEqual(json.loads(out)["status"], "contested")

        # 5. propose RULE-0002 & supersede RULE-0001 --by RULE-0002 --json
        rc, out, err = _run_sim_cli(
            [
                *base,
                "propose",
                "--when",
                "Acquiring file lock on writable Windows volume",
                "--do",
                "Bounded retry PermissionError",
                "--because",
                "Avoid hangs on read-only mounts",
                "--source-ref",
                self.entries["e2"]["id"],
                "--json",
            ],
            env_extra=env,
        )
        self.assertEqual(rc, 0, err)
        self.assertEqual(json.loads(out)["rule_id"], "RULE-0002")

        rc, out, err = _run_sim_cli(
            [*base, "supersede", "RULE-0001", "--by", "RULE-0002", "--note", "Refined scope", "--json"],
            env_extra=env,
        )
        self.assertEqual(rc, 0, err)
        sup = json.loads(out)
        self.assertEqual(sup["status"], "superseded")
        self.assertEqual(sup["superseded_by"], "RULE-0002")

        # 6. archive --json
        rc, out, err = _run_sim_cli(
            [*base, "archive", "RULE-0001", "--note", "Deprecated", "--json"],
            env_extra=env,
        )
        self.assertEqual(rc, 0, err)
        self.assertEqual(json.loads(out)["status"], "archived")

        # 7. show --history --json (and human-readable mode)
        rc, out, err = _run_sim_cli([*base, "show", "RULE-0001", "--history", "--json"], env_extra=env)
        self.assertEqual(rc, 0, err)
        shown = json.loads(out)
        self.assertEqual(len(shown["history"]), 5)

        rc, out_txt, err = _run_sim_cli([*base, "show", "RULE-0001", "--history"], env_extra=env)
        self.assertEqual(rc, 0, err)
        self.assertIn("RULE-0001 [archived]", out_txt)
        self.assertIn("history:", out_txt)

        # 8. validate --json (valid -> exit 0)
        rc, out, err = _run_sim_cli([*base, "validate", "--json"], env_extra=env)
        self.assertEqual(rc, 0, err)
        val = json.loads(out)
        self.assertTrue(val["valid"])
        self.assertEqual(val["rule_count"], 2)

        # Error contract: nonexistent SIM ref returns exit 1 + structured JSON error
        rc, out, err = _run_sim_cli(
            [
                *base,
                "propose",
                "--when",
                "Bad ref",
                "--do",
                "Fail closed",
                "--because",
                "Test",
                "--source-ref",
                "SIM-4040",
                "--json",
            ],
            env_extra=env,
        )
        self.assertEqual(rc, 1)
        self.assertIn("error", json.loads(out))

        # Corrupt journal makes validate exit 1
        with rules_path_for(self.root).open("a", encoding="utf-8") as fh:
            fh.write("not-valid-json\n")
        rc, out, err = _run_sim_cli([*base, "validate", "--json"], env_extra=env)
        self.assertEqual(rc, 1)
        bad_val = json.loads(out)
        self.assertFalse(bad_val["valid"])
        self.assertEqual(bad_val["errors"][0]["code"], "corrupt_jsonl")

    def test_sanitize_drive_urls_spaced_home_paths_local_paths_and_global_retraction(self) -> None:
        # 1. sanitize_text redacts drive/sheets/slides Google URLs and spaced/forward-slash Windows & POSIX home paths
        drive_file = "https://" + "drive.google.com/file/d/" + "D" * 28 + "/view"
        drive_folder = "https://" + "drive.google.com/drive/folders/" + "F" * 28
        drive_open = "https://" + "drive.google.com/open?id=" + "O" * 28
        sheets_url = "https://" + "sheets.google.com/spreadsheets/d/" + "S" * 28
        slides_url = "https://" + "slides.google.com/presentation/d/" + "P" * 28
        for u in (drive_file, drive_folder, drive_open, sheets_url, slides_url):
            self.assertEqual(sanitize_text(u), "[DRIVE_URL]")

        win_spaced = "C:\\" + "Users\\" + "Alice Smith" + "\\OneDrive\\secret.txt"
        win_fwd = "C:/" + "Users/" + "Alice Smith" + "/OneDrive/secret.txt"
        mac_spaced = "/" + "Users/" + "Alice Smith" + "/Docs/secret.txt"
        self.assertEqual(sanitize_text(win_spaced), r"[USER_HOME]\OneDrive\secret.txt")
        self.assertEqual(sanitize_text(win_fwd), "[USER_HOME]/OneDrive/secret.txt")
        self.assertEqual(sanitize_text(mac_spaced), "[USER_HOME]/Docs/secret.txt")

        # Non-greedy guard: must not swallow adjacent prose or separate paths
        win_alice = "C:\\" + "Users\\" + "Alice"
        win_bob_file = "C:\\" + "Users\\" + "Bob\\foo.txt"
        self.assertEqual(
            sanitize_text(f"Check {win_alice} in src/app.py"),
            "Check [USER_HOME] in src/app.py",
        )
        self.assertEqual(
            sanitize_text(f"Read {win_alice} and {win_bob_file}"),
            r"Read [USER_HOME] and [USER_HOME]\foo.txt",
        )

        # 2. propose_rule strips non-relative path_patterns in local crsi_rules.jsonl too
        r1 = propose_rule(
            self.root,
            when=f"Opening {win_spaced}",
            action_do=f"Never paste {drive_file}",
            because=f"Avoid leaking {win_fwd}",
            source_refs=[self.entries["e1"]["id"]],
            concept_tags=["privacy_guard"],
            path_patterns=["crsi_kit/*.py", "../outside.py", "/etc/passwd", "C:/Windows/cmd.exe", "a/../b.py"],
        )
        self.assertEqual(r1["scope"]["path_patterns"], ["crsi_kit/*.py"])
        raw_local = rules_path_for(self.root).read_text(encoding="utf-8")
        self.assertNotIn("Alice", raw_local)
        self.assertNotIn("Smith", raw_local)
        self.assertNotIn("drive.google.com", raw_local)
        self.assertIn("[DRIVE_URL]", raw_local)

        # 3. Contesting, superseding, or archiving retracts promoted global rule so it never goes stale
        approve_rule(self.root, r1["rule_id"], review_note="Promote", promote_global=True, home_dir=self.home)
        self.assertEqual(len(load_global_rules(home_dir=self.home)), 1)

        contested = contest_rule(
            self.root,
            r1["rule_id"],
            source_refs=[self.entries["e2"]["id"]],
            review_note="Contested locally",
            home_dir=self.home,
        )
        self.assertTrue(contested.get("global_retracted"))
        self.assertEqual(load_global_rules(home_dir=self.home), [])

        # Re-approve + re-promote, then supersede -> retracted again
        approve_rule(self.root, r1["rule_id"], review_note="Re-approved", promote_global=True, home_dir=self.home)
        self.assertEqual(len(load_global_rules(home_dir=self.home)), 1)
        r2 = propose_rule(
            self.root,
            when="Replacement rule",
            action_do="Use stricter pattern",
            because="Supersedes r1",
            source_refs=[self.entries["e3"]["id"]],
        )
        sup = supersede_rule(self.root, r1["rule_id"], by_rule_id=r2["rule_id"], home_dir=self.home)
        self.assertTrue(sup.get("global_retracted"))
        self.assertEqual(load_global_rules(home_dir=self.home), [])

        # Approve + promote r2, then archive -> retracted again
        approve_rule(self.root, r2["rule_id"], review_note="Promote r2", promote_global=True, home_dir=self.home)
        self.assertEqual(len(load_global_rules(home_dir=self.home)), 1)
        arch = archive_rule(self.root, r2["rule_id"], review_note="Retired", home_dir=self.home)
        self.assertTrue(arch.get("global_retracted"))
        self.assertEqual(load_global_rules(home_dir=self.home), [])

    def test_evidence_drift_warning_passive_status_recall_and_advise_matching(self) -> None:
        from crsi_kit.gist_store import add_gist
        from crsi_kit.risk_advisor import assess_edit_risk
        from crsi_kit.status import build_status, render_markdown

        # 1. Propose + approve an active project rule and keep a 2nd candidate rule unapproved
        r_active = propose_rule(
            self.root,
            when="Writing shared cache JSON files concurrently on Windows",
            action_do="Use file_lock with DELETE_PENDING retry and atomic replace",
            action_avoid="Direct unguarded write",
            because="Prevents partial reads and WinError 5",
            source_refs=[self.entries["e1"]["id"], self.entries["e3"]["id"]],
            stack_tags=["python", "windows"],
            concept_tags=["file_locking", "atomic_io"],
            path_patterns=["src/cache*.py"],
        )
        approve_rule(self.root, r_active["rule_id"], review_note="Verified", home_dir=self.home)
        propose_rule(
            self.root,
            when="Unapproved draft candidate",
            action_do="Should never appear as active rule in status or advise",
            because="Draft only",
            source_refs=[self.entries["e2"]["id"]],
        )

        # Clean validation has 0 warnings
        clean_val = validate_rule_journal(self.root)
        self.assertTrue(clean_val["valid"])
        self.assertEqual(clean_val["warnings"], [])

        # Tamper persisted evidence on line 1 -> replay still recomputes truth, validate emits evidence_drift warning
        jpath = rules_path_for(self.root)
        raw_lines = jpath.read_text(encoding="utf-8").splitlines()
        first_ev = json.loads(raw_lines[0])
        first_ev["evidence"]["distinct_tasks"] = 999
        first_ev["evidence"]["blocking_severity"] = 777
        raw_lines[0] = json.dumps(first_ev)
        jpath.write_text("\n".join(raw_lines) + "\n", encoding="utf-8")

        drift_val = validate_rule_journal(self.root)
        self.assertTrue(drift_val["valid"])
        self.assertEqual(len(drift_val["warnings"]), 1)
        self.assertEqual(drift_val["warnings"][0]["code"], "evidence_drift")
        self.assertEqual(drift_val["warnings"][0]["line"], 1)
        self.assertIn("distinct_tasks", drift_val["warnings"][0]["fields"])
        self.assertEqual(get_rule(self.root, r_active["rule_id"])["evidence"]["distinct_tasks"], 2)

        # 2. Seed an exploratory gist in isolated CRSI_HOME
        add_gist(
            kind="mental_model",
            summary="Delayed feedback loops cause oscillation; keep edits small and measure between steps.",
            concept_tags=["feedback_delay", "small_batch"],
            epistemic_status="hypothesis",
            home_dir=self.home,
        )

        # Without query or --include-gists: active rules shown, candidate hidden, gists not injected
        st_plain = build_status(self.root, home_dir=self.home, probe=False)
        self.assertEqual([r["rule_id"] for r in st_plain["active_rules"]], [r_active["rule_id"]])
        self.assertEqual(st_plain["related_gists"], [])
        md_plain = render_markdown(st_plain)
        self.assertIn("## Active Conditional Rules (Verified SIM Provenance)", md_plain)
        self.assertNotIn("Unapproved draft candidate", md_plain)
        self.assertNotIn("Related Generalized Gists", md_plain)

        # With --query: both verified active rules and clearly separated Exploratory Gists surface
        st_q = build_status(
            self.root,
            home_dir=self.home,
            probe=False,
            query="Why do delayed feedback loops oscillate during file_locking refactors?",
        )
        self.assertEqual(len(st_q["related_gists"]), 1)
        md_q = render_markdown(st_q)
        self.assertIn("## Related Generalized Gists (Exploratory — Unverified)", md_q)
        self.assertIn("[Exploratory · mental_model · hypothesis]", md_q)

        # --no-gists (include_gists=False) suppresses gists even with query
        st_nogist = build_status(
            self.root,
            home_dir=self.home,
            probe=False,
            query="delayed feedback loops",
            include_gists=False,
        )
        self.assertEqual(st_nogist["related_gists"], [])

        # Tight context budget still obeys hard char ceiling
        md_tight = render_markdown(st_q, context_budget=250)
        self.assertLessEqual(len(md_tight), 250 * 4)

        # 3. assess_edit_risk surfaces matched active rule by path_patterns without changing score
        adv = assess_edit_risk(
            self.root,
            targets=["src/cache_writer.py"],
            rationale="Refactor cache JSON writer",
            home_dir=self.home,
            use_ml=False,
        )
        self.assertEqual([r["rule_id"] for r in adv["matched_rules"]], [r_active["rule_id"]])
        self.assertEqual(adv["matched_rules"][0]["source"], "project")


if __name__ == "__main__":
    unittest.main()
