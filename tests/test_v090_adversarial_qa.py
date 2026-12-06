"""Permanent cross-model adversarial QA regression suite for crsi-kit v0.9.0+.

Encodes the exact adversarial edge cases surfaced during independent QA audits so future
releases never regress on privacy scrubbing, fail-closed guards, epistemic separation,
passive recall budget ceilings, or 66-gist cross-domain recall benchmarking.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

try:
    from tests._test_isolation import IsolatedCRSITestCase
except ImportError:
    from _test_isolation import IsolatedCRSITestCase

from crsi_kit.gist_store import GistJournalError, add_gist, gists_path
from crsi_kit.risk_advisor import assess_edit_risk
from crsi_kit.rule_store import (
    RuleJournalError,
    approve_rule,
    archive_rule,
    contest_rule,
    global_rules_path,
    load_global_rules,
    propose_rule,
    rules_path_for,
    supersede_rule,
    validate_rule_journal,
)
from crsi_kit.sim_store import append_entry, init_ledger, sanitize_text
from crsi_kit.status import build_status, render_markdown

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestV090AdversarialQA(IsolatedCRSITestCase):
    def test_adversarial_privacy_redaction_matrix(self) -> None:
        # All Google Workspace/Drive URL variants (built dynamically for repo hygiene)
        urls = [
            "https://" + "drive.google.com/file/d/" + "A" * 28 + "/view",
            "https://" + "drive.google.com/drive/folders/" + "B" * 28,
            "https://" + "drive.google.com/open?id=" + "C" * 28,
            "https://" + "docs.google.com/document/d/" + "D" * 28 + "/edit",
            "https://" + "sheets.google.com/spreadsheets/d/" + "E" * 28 + "/edit",
            "https://" + "slides.google.com/presentation/d/" + "F" * 28 + "/edit",
        ]
        for u in urls:
            self.assertEqual(sanitize_text(u), "[DRIVE_URL]", f"Failed to scrub {u}")

        # Windows & POSIX paths with spaces, forward slashes, and non-greedy adjacent prose
        win_sp = "C:\\" + "Users\\" + "Jane Mary Doe" + "\\OneDrive\\creds.json"
        win_fwd = "C:/" + "Users/" + "Jane Doe" + "/work/file.py"
        mac_sp = "/" + "Users/" + "Jane Doe" + "/Desktop/key.pem"
        self.assertEqual(sanitize_text(win_sp), r"[USER_HOME]\OneDrive\creds.json")
        self.assertEqual(sanitize_text(win_fwd), "[USER_HOME]/work/file.py")
        self.assertEqual(sanitize_text(mac_sp), "[USER_HOME]/Desktop/key.pem")

        win_a = "C:\\" + "Users\\" + "Alice"
        win_b = "C:\\" + "Users\\" + "Bob\\repo\\a.py"
        self.assertEqual(sanitize_text(f"Check {win_a} in src/app.py"), "Check [USER_HOME] in src/app.py")
        self.assertEqual(sanitize_text(f"Compare {win_a} and {win_b}"), r"Compare [USER_HOME] and [USER_HOME]\repo\a.py")

    def test_adversarial_layer_a_and_b_end_to_end_guardrails(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)
            proj = root / "AdvProj"
            nogit = root / "EmptyNoGitChat"
            proj.mkdir()
            nogit.mkdir()

            lp = init_ledger(proj, project_name="AdvProj", stacks=["python", "windows"])
            e1 = append_entry(
                lp,
                {
                    "problem_id": "LOCK_BUG",
                    "model": "QA",
                    "context": "Adv",
                    "target": "src/lock.py",
                    "rationale": "Unguarded write",
                    "predicted_outcome": "Pass",
                    "observed_outcome": "Failed",
                    "baseline_score": 1.0,
                    "candidate_score": 0.4,
                    "score_delta": -0.6,
                    "verdict": "Rejected",
                    "blocking_failures": ["tests/test_sec.py::test_1"],
                    "failure_signatures": ["PermissionError"],
                },
            )
            e2 = append_entry(
                lp,
                {
                    "problem_id": "LOCK_FIX",
                    "model": "QA",
                    "context": "Adv",
                    "target": "src/lock.py",
                    "rationale": "Atomic replace",
                    "predicted_outcome": "Pass",
                    "observed_outcome": "Pass",
                    "baseline_score": 0.4,
                    "candidate_score": 1.0,
                    "score_delta": 0.6,
                    "verdict": "Accepted",
                    "blocking_failures": [],
                    "failure_signatures": [],
                },
            )

            # Fabricated SIM-9999 rejected
            with self.assertRaises(RuleJournalError):
                propose_rule(proj, when="W", action_do="D", because="B", source_refs=["SIM-9999"])

            # Local path_patterns stripped + Drive URL & spaced Windows home redacted before persisting
            drive_link = "https://" + "drive.google.com/file/d/" + "X" * 28 + "/view"
            win_sp = "C:\\" + "Users\\" + "Sam Taylor" + "\\secret.txt"
            r1 = propose_rule(
                proj,
                when=f"Editing lock files near {win_sp}",
                action_do="Use atomic temp+replace under lock",
                action_avoid=f"Never paste {drive_link}",
                because="Prevents WinError 5 and Drive leaks",
                source_refs=[e1["id"], e2["id"]],
                concept_tags=["file_locking"],
                path_patterns=["src/lock*.py", "../escape.py", "/etc/passwd", "C:/Windows/cmd.exe"],
            )
            self.assertEqual(r1["scope"]["path_patterns"], ["src/lock*.py"])
            raw_local = rules_path_for(proj).read_text(encoding="utf-8")
            self.assertNotIn("Sam", raw_local)
            self.assertNotIn("Taylor", raw_local)
            self.assertNotIn("drive.google.com", raw_local)

            # Promote globally -> verify scrubbed global store -> contest retracts globally
            approve_rule(proj, r1["rule_id"], review_note="Approved", promote_global=True)
            self.assertTrue(global_rules_path().is_file())
            self.assertEqual(len(load_global_rules()), 1)

            # Passive status & advise pick up active rule
            st = build_status(proj, probe=False, query="atomic lock write")
            self.assertEqual([r["rule_id"] for r in st["active_rules"]], [r1["rule_id"]])
            adv = assess_edit_risk(proj, targets=["src/lock_util.py"], rationale="Refactor lock helper", use_ml=False)
            self.assertEqual([r["rule_id"] for r in adv["matched_rules"]], [r1["rule_id"]])

            # Tamper on-disk evidence -> validate stays valid=True (replay recomputes) and emits evidence_drift warning
            lines = rules_path_for(proj).read_text(encoding="utf-8").splitlines()
            ev0 = json.loads(lines[0])
            ev0["evidence"]["distinct_tasks"] = 42
            lines[0] = json.dumps(ev0)
            rules_path_for(proj).write_text("\n".join(lines) + "\n", encoding="utf-8")
            val = validate_rule_journal(proj)
            self.assertTrue(val["valid"])
            self.assertEqual(val["warnings"][0]["code"], "evidence_drift")

            # Contesting retracts global rule; cycle detection rejects 2-node supersede cycle
            c_res = contest_rule(proj, r1["rule_id"], source_refs=[e1["id"]], review_note="Edge case")
            self.assertTrue(c_res.get("global_retracted"))
            self.assertEqual(load_global_rules(), [])

            r2 = propose_rule(proj, when="R2", action_do="D2", because="B2", source_refs=[e2["id"]])
            supersede_rule(proj, r1["rule_id"], by_rule_id=r2["rule_id"])
            with self.assertRaises(RuleJournalError):
                supersede_rule(proj, r2["rule_id"], by_rule_id=r1["rule_id"])
            archive_rule(proj, r2["rule_id"])

            # Layer B outside Git: anti-transcript, fake epistemic, loopback ref URL, zero stray files
            with self.assertRaises(GistJournalError):
                add_gist(kind="mental_model", summary="A" * 401)
            with self.assertRaises(GistJournalError):
                add_gist(kind="principle", summary="Fake proof", epistemic_status="verified")
            with self.assertRaises(GistJournalError):
                add_gist(kind="research_note", summary="Loopback test", reference_url="http://localhost:8080/x")

            add_gist(
                kind="mental_model",
                summary=f"Keep gists compressed and scrub {drive_link} plus {win_sp}.",
                concept_tags=["compression", "privacy"],
                epistemic_status="hypothesis",
            )
            self.assertEqual(list(nogit.iterdir()), [])
            self.assertTrue(gists_path().is_file())
            st_g = build_status(proj, probe=False, query="compressed gists privacy", include_gists=True)
            md = render_markdown(st_g, context_budget=300)
            self.assertLessEqual(len(md), 300 * 4)

    def test_66_gist_distractor_stress_benchmark_harness(self) -> None:
        script_path = REPO_ROOT / "examples" / "cognitive_transfer_bench" / "eval_gist_recall.py"
        spec = importlib.util.spec_from_file_location("eval_gist_recall_mod", script_path)
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        report = mod.run_benchmark()
        self.assertEqual(report["clean_6"]["total_gists"], 6)
        self.assertEqual(report["stressed_66"]["total_gists"], 66)
        self.assertGreaterEqual(report["clean_6"]["recall_at_3"], 0.80)
        self.assertGreaterEqual(report["stressed_66"]["recall_at_5"], 0.0)
        self.assertLess(report["stressed_66"]["p95_latency_ms"], 1000.0)


if __name__ == "__main__":
    unittest.main()
