"""Unit and CLI tests for Plan 04 Phase 4.3 — Project-Independent `crsi-status --global` & Unified Briefing."""

from __future__ import annotations

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest

from crsi_kit.gist_store import add_gist, gists_path, reinforce_gist
from crsi_kit.risk_advisor import assess_edit_risk
from crsi_kit.rule_store import approve_rule, global_rules_path, propose_rule
from crsi_kit.sim_store import (
    append_entry,
    global_lessons_path,
    init_ledger,
    main as sim_main,
    record_global_lesson,
)
from crsi_kit.status import build_status, main as status_main, render_markdown
from tests._test_isolation import IsolatedCRSITestCase


class TestV091GlobalStatusAndBriefing(IsolatedCRSITestCase):
    def _seed_global_stores(self, base: Path) -> dict[str, str]:
        home = self.isolated_home
        src_proj = base / "SeedOriginProj"
        src_proj.mkdir(parents=True, exist_ok=True)
        ledger = init_ledger(src_proj, project_name="SeedOriginProj", stacks=["python"])
        e1 = append_entry(
            ledger,
            {
                "problem_id": "PATH_ESCAPE_GUARD",
                "model": "TestModel",
                "context": "unit",
                "target": "sandbox.py",
                "rationale": "Reject symlinks escaping bundle root",
                "predicted_outcome": "Block escape",
                "observed_outcome": "Blocked escape attempt",
                "baseline_score": 1.0,
                "candidate_score": 0.5,
                "verdict": "Rejected",
                "blocking_failures": ["path_escape_gate"],
            },
        )
        r1 = propose_rule(
            src_proj,
            when="Resolving untrusted bundle or archive member paths",
            action_do="Resolve symlinks and verify relative_to(root)",
            action_avoid="Never rely on raw string prefix checks",
            because="Symlinks bypass naive prefix checks",
            exceptions=["Explicitly allowlisted read-only external dataset mounts"],
            source_refs=[e1["id"]],
            stack_tags=["python"],
            concept_tags=["path_containment", "symlink_guard"],
            path_patterns=["src/loader*.py"],
            home_dir=home,
        )
        approve_rule(src_proj, r1["rule_id"], review_note="Verified", promote_global=True, home_dir=home)

        record_global_lesson(
            {
                "problem_id": "NTFS_LOCK_RETRY",
                "stack_tags": ["python", "windows"],
                "verdict": "Accepted",
                "score_delta": 0.5,
                "target": "sim_store.py",
                "rationale": "Retry transient PermissionError on NTFS DELETE_PENDING lock race",
                "observed_outcome": "Passed 24-thread Windows stress test",
                "failure_signatures": ["ntfs_delete_pending"],
            },
            home_dir=home,
        )

        g1 = add_gist(
            kind="mental_model",
            summary="Separate unverified curiosity notes from empirically tested safety guardrails.",
            concept_tags=["epistemic_separation", "path_containment"],
            open_question="How should briefings mark speculative notes clearly?",
            epistemic_status="hypothesis",
            source_mode="chat_distill",
            home_dir=home,
        )
        reinforce_gist(g1["gist_id"], note="Reinforced across chats", home_dir=home)
        return {"rule_id": r1["rule_id"], "gist_id": g1["gist_id"]}

    def test_global_mode_brand_new_empty_home_and_zero_stray_files_in_empty_cwd(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            empty_cwd = Path(tmp) / "empty_non_git_chat"
            empty_cwd.mkdir()

            # Brand-new CRSI_HOME with no .crsi directory at all
            self.assertFalse((self.isolated_home / ".crsi").exists())

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = status_main(["--project-dir", str(empty_cwd), "--global"])
            self.assertEqual(rc, 0)
            md = buf.getvalue()
            self.assertIn("# CRSI Global Memory Briefing", md)
            self.assertIn("## Getting Started", md)
            self.assertEqual(list(empty_cwd.rglob("*")), [], "Global mode must create 0 files in CWD")
            self.assertFalse((self.isolated_home / ".crsi").exists(), "Global read must not create ~/.crsi")

            # JSON output also leaves CWD untouched
            buf_json = io.StringIO()
            with redirect_stdout(buf_json):
                rc_j = status_main(["--project-dir", str(empty_cwd), "--global", "--json"])
            self.assertEqual(rc_j, 0)
            payload = json.loads(buf_json.getvalue())
            self.assertEqual(payload["mode"], "global")
            self.assertEqual(payload["active_rules"], [])
            self.assertEqual(payload["related_gists"], [])
            self.assertEqual(list(empty_cwd.rglob("*")), [])

    def test_global_mode_epistemic_sections_exceptions_no_gists_and_budget(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ids = self._seed_global_stores(base)
            empty_cwd = base / "non_git_workspace"
            empty_cwd.mkdir()

            # 1. Counterexample query triggers matched_exceptions in --global mode with 0 CWD writes
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = status_main(
                    [
                        "--project-dir",
                        str(empty_cwd),
                        "--global",
                        "--query",
                        "mount reader external read-only shared dataset mount path containment",
                        "--context-budget",
                        "400",
                    ]
                )
            self.assertEqual(rc, 0)
            md = buf.getvalue()
            self.assertEqual(list(empty_cwd.rglob("*")), [], "Global --query must leave CWD 100% untouched")
            self.assertIn("# CRSI Global Memory Briefing", md)
            self.assertIn("## Global Active Conditional Rules (Verified SIM Provenance)", md)
            self.assertIn("Exception applies:", md)
            self.assertIn("Explicitly allowlisted read-only external dataset mounts", md)
            self.assertIn("## Generalized Gists (Exploratory — Unverified)", md)
            self.assertIn("[Exploratory · mental_model · hypothesis · ×2]", md)
            self.assertIn("_Open question:_", md)
            self.assertLessEqual(len(md.rstrip("\n")), 400 * 4)

            # Strict epistemic separation in JSON: gist NEVER appears in active_rules
            st = build_status(
                empty_cwd,
                home_dir=self.isolated_home,
                query="path containment",
                global_mode=True,
            )
            self.assertTrue(all("gist_id" not in r for r in st["active_rules"]))
            self.assertEqual([r["rule_id"] for r in st["active_rules"]], [ids["rule_id"]])
            self.assertEqual([g["gist_id"] for g in st["related_gists"]], [ids["gist_id"]])

            # 2. --no-gists suppresses exploratory gists cleanly
            st_no_gists = build_status(
                empty_cwd,
                home_dir=self.isolated_home,
                include_gists=False,
                global_mode=True,
            )
            self.assertEqual(st_no_gists["related_gists"], [])
            self.assertGreaterEqual(len(st_no_gists["active_rules"]), 1)

            # 3. Ultra-tight --context-budget 120 (480 chars) preserves triggered exception warning!
            st_exc = build_status(
                empty_cwd,
                home_dir=self.isolated_home,
                query="mount reader external read-only shared dataset mount path containment",
                global_mode=True,
            )
            md_exc_120 = render_markdown(st_exc, context_budget=120)
            self.assertLessEqual(len(md_exc_120), 120 * 4)
            self.assertIn("Exception applies:", md_exc_120)

            # 4. Ultra-tight --context-budget 120 (480 chars) & 60 (240 chars) obey exact char caps
            st_full = build_status(empty_cwd, home_dir=self.isolated_home, global_mode=True)
            for budget in (120, 60):
                trimmed = render_markdown(st_full, context_budget=budget)
                self.assertLessEqual(len(trimmed), budget * 4)
                # Valid UTF-8 round-trip
                self.assertEqual(trimmed.encode("utf-8").decode("utf-8"), trimmed)
                # Exploratory gists never appear before the Exploratory section header
                rule_hdr = "## Global Active Conditional Rules"
                gist_hdr = "## Generalized Gists"
                if rule_hdr in trimmed and ids["gist_id"] in trimmed:
                    self.assertIn(gist_hdr, trimmed)
                    self.assertGreater(trimmed.index(ids["gist_id"]), trimmed.index(gist_hdr))

    def test_global_mode_corrupt_jsonl_warnings_preserve_healthy_stores(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            self._seed_global_stores(base)
            empty_cwd = base / "corrupt_probe_cwd"
            empty_cwd.mkdir()

            # Corrupt gists.jsonl -> warning surfaced, rules & lessons still healthy
            gists_path(self.isolated_home).write_text("{bad json line\n", encoding="utf-8")
            st1 = build_status(empty_cwd, home_dir=self.isolated_home, global_mode=True)
            self.assertTrue(any("gists.jsonl" in w for w in st1["warnings"]))
            self.assertEqual(len(st1["active_rules"]), 1)
            self.assertEqual(len(st1["cross_project_lessons"]), 1)
            md1 = render_markdown(st1)
            self.assertIn("## ⚠️ Warnings", md1)
            self.assertIn("## Global Active Conditional Rules", md1)
            self.assertEqual(list(empty_cwd.rglob("*")), [])

            # Corrupt global_rules.jsonl + append malformed line to lessons.jsonl
            global_rules_path(self.isolated_home).write_text("not-json\n", encoding="utf-8")
            lp = global_lessons_path(self.isolated_home)
            lp.write_text(lp.read_text(encoding="utf-8") + "{corrupt lesson\n", encoding="utf-8")
            st2 = build_status(empty_cwd, home_dir=self.isolated_home, global_mode=True)
            self.assertTrue(any("global_rules.jsonl" in w for w in st2["warnings"]))
            self.assertTrue(any("lessons.jsonl" in w for w in st2["warnings"]))
            self.assertEqual(len(st2["cross_project_lessons"]), 1)
            self.assertEqual(list(empty_cwd.rglob("*")), [])

    def test_project_status_unified_query_and_advise_matched_exceptions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            # Also seed an external project global rule with RULE-0001 to verify non-collision!
            self._seed_global_stores(base)

            proj = base / "LocalProj"
            proj.mkdir()
            ledger = init_ledger(proj, project_name="LocalProj", stacks=["python"])
            e_loc = append_entry(
                ledger,
                {
                    "problem_id": "ATOMIC_CACHE_SWAP",
                    "model": "TestModel",
                    "context": "unit",
                    "target": "crsi_kit/cache.py",
                    "rationale": "Write cache file via temp file and os.replace",
                    "predicted_outcome": "Atomic write succeeds",
                    "observed_outcome": "Passed crash test",
                    "baseline_score": 0.7,
                    "candidate_score": 1.0,
                    "verdict": "Accepted",
                },
            )
            r_loc = propose_rule(
                proj,
                when="Persisting mutable cache or state JSON files",
                action_do="Write temporary sibling file then os.replace atomically",
                action_avoid="Never truncate and rewrite mutable state files in place",
                because="Crashes mid-write corrupt truncated JSON",
                exceptions=["Append-only JSONL audit logs that never rewrite in place"],
                source_refs=[e_loc["id"]],
                stack_tags=["python"],
                concept_tags=["atomic_write", "crash_consistency"],
                path_patterns=["crsi_kit/cache.py"],
                home_dir=self.isolated_home,
            )
            approve_rule(proj, r_loc["rule_id"], review_note="Approved", home_dir=self.isolated_home)

            # Project-mode `crsi-status --query` uses unified index and surfaces matched_exceptions
            st_q = build_status(
                proj,
                home_dir=self.isolated_home,
                probe=False,
                query="audit stream append-only jsonl logger no rewrite atomic write",
            )
            self.assertEqual(st_q["active_rules"][0]["rule_id"], r_loc["rule_id"])
            self.assertEqual(st_q["active_rules"][0]["source"], "project")
            self.assertGreater(float(st_q["active_rules"][0]["salience"]), 0.0)
            self.assertEqual(
                st_q["active_rules"][0]["matched_exceptions"],
                ["Append-only JSONL audit logs that never rewrite in place"],
            )
            md_q = render_markdown(st_q)
            self.assertIn("Exception applies:", md_q)
            self.assertIn("Append-only JSONL audit logs that never rewrite in place", md_q)

            # `crsi-sim advise` surfaces matched_exceptions on counterexample plan
            adv_exc = assess_edit_risk(
                proj,
                targets=["crsi_kit/cache.py"],
                rationale="Add append-only JSONL audit stream logger with no rewrite in place",
                home_dir=self.isolated_home,
            )
            self.assertEqual(adv_exc["matched_rules"][0]["rule_id"], r_loc["rule_id"])
            self.assertEqual(adv_exc["matched_rules"][0]["source"], "project")
            self.assertEqual(
                adv_exc["matched_rules"][0]["matched_exceptions"],
                ["Append-only JSONL audit logs that never rewrite in place"],
            )
            self.assertTrue(any("do not over-apply" in rec for rec in adv_exc["recommendations"]))

            # CLI `crsi-sim advise` prints the exception caution clearly
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = sim_main(
                    [
                        "--ledger",
                        str(ledger),
                        "advise",
                        "--target",
                        "crsi_kit/cache.py",
                        "--rationale",
                        "Add append-only JSONL audit stream logger with no rewrite in place",
                    ]
                )
            self.assertEqual(rc, 0)
            cli_out = buf.getvalue()
            self.assertIn("Exception may apply (do not over-apply):", cli_out)

            # Normal plan on same target does NOT false-trigger exception warning
            adv_norm = assess_edit_risk(
                proj,
                targets=["crsi_kit/cache.py"],
                rationale="Update mutable cache TTL metadata serialization",
                home_dir=self.isolated_home,
            )
            self.assertEqual(adv_norm["matched_rules"][0]["rule_id"], r_loc["rule_id"])
            self.assertEqual(adv_norm["matched_rules"][0]["matched_exceptions"], [])

            # Cross-project RULE-0001 from SeedOriginProj is NOT hidden by local RULE-0001!
            st_plain = build_status(proj, home_dir=self.isolated_home, probe=False)
            sources = {(r["source"], r["rule_id"]) for r in st_plain["active_rules"]}
            self.assertIn(("project", "RULE-0001"), sources)
            self.assertIn(("global", "RULE-0001"), sources)


if __name__ == "__main__":
    unittest.main()
