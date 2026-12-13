"""Plan 4 Phase 4.4 verification tests: Cross-Project Promotion Firewall, Lineage & Rebuild Integrity."""

from __future__ import annotations

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest

from crsi_kit.convo_store import add_conversation_turn, promote_turn_to_gist
from crsi_kit.gist_store import add_gist, revise_gist
from crsi_kit.promotion_firewall import (
    COALA_STORE_CLASSIFICATION,
    UNVERIFIED_CANDIDATE_TAG,
    verify_index_rebuild_integrity,
    verify_memory_lineage,
    verify_promotion_gates,
)
from crsi_kit.rule_store import (
    RuleJournalError,
    approve_rule,
    archive_rule,
    contest_rule,
    global_rules_path,
    load_global_rules,
    promote_rule_to_global,
    propose_rule,
    supersede_rule,
)
from crsi_kit.sim_store import (
    append_entry,
    global_lessons_path,
    init_ledger,
    record_global_lesson,
)
from crsi_kit.status import build_status, main as status_main, render_markdown
from tests._test_isolation import IsolatedCRSITestCase


class TestPlan4PromotionFirewallAndRebuild(IsolatedCRSITestCase):
    def test_coala_classification_and_no_auto_promotion_from_lessons_to_global_rules(self) -> None:
        self.assertEqual(COALA_STORE_CLASSIFICATION["lessons.jsonl"]["memory_type"], "episodic")
        self.assertEqual(COALA_STORE_CLASSIFICATION["lessons.jsonl"]["scope"], "global_candidate")
        self.assertEqual(COALA_STORE_CLASSIFICATION["global_rules.jsonl"]["memory_type"], "procedural")
        self.assertEqual(COALA_STORE_CLASSIFICATION["global_rules.jsonl"]["scope"], "global_verified")

        record_global_lesson(
            {
                "problem_id": "UNVERIFIED_CACHE_HINT",
                "stack_tags": ["python"],
                "verdict": "Accepted",
                "score_delta": 0.25,
                "target": "cache.py",
                "rationale": "Advisory cross-project lesson must stay in global_candidate only",
                "observed_outcome": "Passed local smoke test",
            },
            home_dir=self.isolated_home,
        )
        self.assertTrue(global_lessons_path(self.isolated_home).is_file())
        self.assertFalse(global_rules_path(self.isolated_home).exists())
        self.assertEqual(load_global_rules(home_dir=self.isolated_home), [])

    def test_cross_project_candidate_opt_in_and_unverified_tag(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj_b = root / "ConsumerProj"
            proj_b.mkdir()
            init_ledger(proj_b, project_name="ConsumerProj", stacks=["python"])

            record_global_lesson(
                {
                    "problem_id": "CANDIDATE_POOL_TIMEOUT",
                    "stack_tags": ["python"],
                    "verdict": "Accepted",
                    "score_delta": 0.3,
                    "target": "db.py",
                    "rationale": "Set explicit pool checkout timeout",
                    "observed_outcome": "Avoided hang",
                },
                home_dir=self.isolated_home,
            )

            # 1. CLI `crsi-status` excludes unverified global_candidate lessons by default
            buf_def = io.StringIO()
            with redirect_stdout(buf_def):
                rc_def = status_main(["--project-dir", str(proj_b), "--no-probe"])
            self.assertEqual(rc_def, 0)
            self.assertNotIn("CANDIDATE_POOL_TIMEOUT", buf_def.getvalue())

            # 2. CLI `crsi-status --include-unverified-candidates` opts in and tags [UNVERIFIED CANDIDATE]
            buf_opt = io.StringIO()
            with redirect_stdout(buf_opt):
                rc_opt = status_main(
                    ["--project-dir", str(proj_b), "--no-probe", "--include-unverified-candidates"]
                )
            self.assertEqual(rc_opt, 0)
            out_opt = buf_opt.getvalue()
            self.assertIn("CANDIDATE_POOL_TIMEOUT", out_opt)
            self.assertIn(UNVERIFIED_CANDIDATE_TAG, out_opt)

            # 3. CLI `--global` also excludes unverified candidates by default, includes with opt-in flag
            buf_g_def = io.StringIO()
            with redirect_stdout(buf_g_def):
                rc_g_def = status_main(["--project-dir", str(proj_b), "--global"])
            self.assertEqual(rc_g_def, 0)
            self.assertNotIn("CANDIDATE_POOL_TIMEOUT", buf_g_def.getvalue())

            buf_g_opt = io.StringIO()
            with redirect_stdout(buf_g_opt):
                rc_g_opt = status_main(
                    ["--project-dir", str(proj_b), "--global", "--include-unverified-candidates"]
                )
            self.assertEqual(rc_g_opt, 0)
            self.assertIn("CANDIDATE_POOL_TIMEOUT", buf_g_opt.getvalue())
            self.assertIn(UNVERIFIED_CANDIDATE_TAG, buf_g_opt.getvalue())

            # 4. --local-only / include_global=False never leaks cross-project lessons
            st_local = build_status(proj_b, home_dir=self.isolated_home, probe=False, include_global=False)
            self.assertEqual(st_local["cross_project_lessons"], [])

            # 5. Python API tags returned candidate lesson dicts explicitly
            st_tagged = build_status(
                proj_b,
                home_dir=self.isolated_home,
                probe=False,
                include_unverified_candidates=True,
            )
            self.assertEqual(len(st_tagged["cross_project_lessons"]), 1)
            self.assertEqual(st_tagged["cross_project_lessons"][0]["scope"], "global_candidate")
            self.assertEqual(st_tagged["cross_project_lessons"][0]["verification_status"], "unverified_candidate")
            self.assertIn(UNVERIFIED_CANDIDATE_TAG, render_markdown(st_tagged))

    def test_three_gate_promotion_firewall_blocks_unapproved_and_scrubs_secrets(self) -> None:
        # Synthetic secrets/PII constructed via concatenation to keep repo hygiene clean
        syn_ghp = "ghp_" + ("9" * 24)
        syn_email = "private.dev" + "@corp-internal.org"
        syn_win = "C:\\" + "Users\\Jane Doe\\SecretRepo\\app.py"
        syn_drive = "https://" + "docs.google.com/" + "document/d/" + ("Z" * 24) + "/edit"

        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "FirewallProj"
            proj.mkdir()
            ledger = init_ledger(proj, project_name="FirewallProj", stacks=["python"])
            e1 = append_entry(
                ledger,
                {
                    "problem_id": "TOKEN_SCRUB_GATE",
                    "model": "TestModel",
                    "context": "security",
                    "target": "src/safe/auth.py",
                    "rationale": "Reject unscrubbed secrets during global export",
                    "predicted_outcome": "Zero raw tokens",
                    "observed_outcome": "Passed audit",
                    "baseline_score": 0.5,
                    "candidate_score": 1.0,
                    "verdict": "Accepted",
                },
            )
            e2 = append_entry(
                ledger,
                {
                    "problem_id": "TOKEN_SCRUB_REGRESSION",
                    "model": "TestModel",
                    "context": "security",
                    "target": "src/safe/auth.py",
                    "rationale": "Edge case contradicted rule",
                    "predicted_outcome": "Pass",
                    "observed_outcome": "Failed",
                    "baseline_score": 1.0,
                    "candidate_score": 0.4,
                    "verdict": "Rejected",
                },
            )

            # Gate (b): Fabricated SIM provenance is rejected fail-closed
            with self.assertRaises(RuleJournalError):
                propose_rule(
                    proj,
                    when="Exporting project rules globally",
                    action_do="Scrub secrets first",
                    because="Unverified SIM ID must fail",
                    source_refs=["SIM-9999"],
                    home_dir=self.isolated_home,
                )

            # Propose rule with embedded synthetic secrets and unsafe path_patterns
            r1 = propose_rule(
                proj,
                when=f"Exporting auth config for {syn_email} with {syn_ghp}",
                action_do=f"Scrub tokens before writing outside {syn_win}",
                action_avoid=f"Never leak {syn_drive}",
                because="Secrets must never cross the project_private boundary",
                source_refs=[e1["id"]],
                stack_tags=["python"],
                concept_tags=["privacy_firewall"],
                path_patterns=[
                    "src/safe/*.py",
                    syn_win,
                    "/etc/shadow",
                    "../escape.py",
                ],
                home_dir=self.isolated_home,
            )

            # Gate (c): Unapproved candidate cannot be promoted globally
            audit_cand = verify_promotion_gates(proj, r1["rule_id"], home_dir=self.isolated_home)
            self.assertFalse(audit_cand["eligible"])
            self.assertFalse(audit_cand["gates"]["explicit_approval"])
            with self.assertRaises(RuleJournalError):
                promote_rule_to_global(proj, r1["rule_id"], home_dir=self.isolated_home)

            # Approve + promote -> passes all 3 gates and scrubs secrets + non-relative paths
            approve_rule(
                proj,
                r1["rule_id"],
                review_note="Human approved for global_verified",
                promote_global=True,
                home_dir=self.isolated_home,
            )
            audit_active = verify_promotion_gates(proj, r1["rule_id"], home_dir=self.isolated_home)
            self.assertTrue(audit_active["eligible"])
            self.assertEqual(
                audit_active["gates"],
                {"secret_scrubbed": True, "verifiable_provenance": True, "explicit_approval": True},
            )

            global_text = global_rules_path(self.isolated_home).read_text(encoding="utf-8")
            for forbidden in (syn_ghp, syn_email, "Jane Doe", "Z" * 24, "/etc/shadow", "../escape.py"):
                self.assertNotIn(forbidden, global_text)
            promoted = load_global_rules(home_dir=self.isolated_home)
            self.assertEqual(len(promoted), 1)
            self.assertEqual(promoted[0]["scope"]["path_patterns"], ["src/safe/*.py"])

            # Contesting or archiving retracts from global_verified and blocks re-promotion
            contest_rule(proj, r1["rule_id"], source_refs=[e2["id"]], review_note="Contested", home_dir=self.isolated_home)
            self.assertEqual(load_global_rules(home_dir=self.isolated_home), [])
            with self.assertRaises(RuleJournalError):
                promote_rule_to_global(proj, r1["rule_id"], home_dir=self.isolated_home)

            archive_rule(proj, r1["rule_id"], review_note="Archived", home_dir=self.isolated_home)
            with self.assertRaises(RuleJournalError):
                promote_rule_to_global(proj, r1["rule_id"], home_dir=self.isolated_home)

    def test_cross_store_lineage_verification_and_rebuild_bit_identity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "LineageProj"
            proj.mkdir()
            ledger = init_ledger(proj, project_name="LineageProj", stacks=["python"])

            e1 = append_entry(
                ledger,
                {
                    "problem_id": "REBUILD_TEST",
                    "model": "TestModel",
                    "context": "unit",
                    "target": "index.py",
                    "rationale": "Initial broken attempt",
                    "predicted_outcome": "Pass",
                    "observed_outcome": "Failed",
                    "baseline_score": 0.5,
                    "candidate_score": 0.2,
                    "verdict": "Rejected",
                },
            )
            e2 = append_entry(
                ledger,
                {
                    "problem_id": "REBUILD_TEST",
                    "model": "TestModel",
                    "context": "unit",
                    "target": "index.py",
                    "rationale": "Atomic FTS5 rebuild without mutating canonical files",
                    "predicted_outcome": "Pass",
                    "observed_outcome": "Passed",
                    "baseline_score": 0.5,
                    "candidate_score": 1.0,
                    "verdict": "Accepted",
                    "resolves_ids": [e1["id"]],
                },
            )
            record_global_lesson(
                {
                    "problem_id": "REBUILD_TEST",
                    "stack_tags": ["python"],
                    "verdict": "Accepted",
                    "score_delta": 0.5,
                    "target": "index.py",
                    "rationale": "Rebuild SQLite cache without touching canonical files",
                    "observed_outcome": "Passed",
                },
                home_dir=self.isolated_home,
            )

            r1 = propose_rule(
                proj,
                when="Rebuilding local search cache",
                action_do="Write to temp file then replace",
                because="Prevents partial DB writes",
                source_refs=[e1["id"]],
                home_dir=self.isolated_home,
            )
            r2 = propose_rule(
                proj,
                when="Rebuilding derived SQLite FTS5 cache from canonical files",
                action_do="Keep all canonical files strictly read-only and verify SHA-256",
                because="Derived caches must never mutate authoritative stores",
                source_refs=[e2["id"]],
                supersedes=r1["rule_id"],
                home_dir=self.isolated_home,
            )
            supersede_rule(proj, r1["rule_id"], by_rule_id=r2["rule_id"], home_dir=self.isolated_home)
            approve_rule(proj, r2["rule_id"], review_note="Verified", promote_global=True, home_dir=self.isolated_home)

            g1 = add_gist(
                kind="mental_model",
                summary="Canonical files are authoritative; SQLite is strictly disposable.",
                concept_tags=["data_authority"],
                epistemic_status="hypothesis",
                home_dir=self.isolated_home,
            )
            revise_gist(
                g1["gist_id"],
                summary="Canonical plain-text files remain bit-identical across SQLite FTS5 rebuilds.",
                concept_tags=["data_authority", "rebuild_integrity"],
                home_dir=self.isolated_home,
            )

            turn = add_conversation_turn(
                prompt="How do we prove SQLite rebuilds never mutate canonical files?",
                prompt_what="Verify SHA-256 bit-identity across index rebuilds.",
                insight="Hash all 7 canonical files before and after deleting and rebuilding .crsi_index.sqlite.",
                pareto_80_20="Derived caches must never write back to canonical JSON/JSONL files.",
                project="LineageProj",
                thinking_effort="medium",
                linked_sim_ids=[e2["id"]],
                home_dir=self.isolated_home,
            )
            promote_turn_to_gist(turn["turn_id"], home_dir=self.isolated_home)

            # 1. Positive lineage check across all 5 stores
            lineage = verify_memory_lineage(proj, home_dir=self.isolated_home)
            self.assertTrue(lineage["valid"], f"Unexpected lineage errors: {lineage}")
            self.assertEqual(lineage["broken_links"], [])
            self.assertEqual(lineage["firewall_violations"], [])
            self.assertEqual(lineage["checked_counts"]["sim_entries"], 2)
            self.assertEqual(lineage["checked_counts"]["local_rules"], 2)
            self.assertEqual(lineage["checked_counts"]["global_rules"], 1)
            self.assertGreaterEqual(lineage["checked_counts"]["gists"], 3)
            self.assertEqual(lineage["checked_counts"]["conversations"], 1)

            # 2. Prove SQLite FTS5 rebuild leaves ALL 7 canonical files bit-identical (SHA-256)
            rebuild = verify_index_rebuild_integrity(proj, home_dir=self.isolated_home)
            self.assertTrue(rebuild["bit_identical"], f"Rebuild mutated canonical files: {rebuild['mismatches']}")
            self.assertEqual(rebuild["mismatches"], [])
            self.assertEqual(len(rebuild["checked_files"]), 7)
            self.assertTrue(rebuild["sync_result"]["rebuilt"])

            # 3. Negative lineage + firewall checks fail loud
            add_conversation_turn(
                prompt="Broken SIM link test",
                insight="Testing dangling SIM reference detection.",
                pareto_80_20="Fail loud on dangling links.",
                project="LineageProj",
                thinking_effort="low",
                linked_sim_ids=["SIM-9999"],
                home_dir=self.isolated_home,
            )
            gpath = global_rules_path(self.isolated_home)
            gpath.write_text(
                gpath.read_text(encoding="utf-8")
                + json.dumps({"rule_id": "", "origin_project": "Other", "status": "candidate", "source_refs": []})
                + "\n",
                encoding="utf-8",
            )
            bad_lineage = verify_memory_lineage(proj, home_dir=self.isolated_home)
            self.assertFalse(bad_lineage["valid"])
            self.assertTrue(any(b["target_id"] == "SIM-9999" for b in bad_lineage["broken_links"]))
            self.assertTrue(len(bad_lineage["firewall_violations"]) >= 1)


if __name__ == "__main__":
    unittest.main()
