"""Plan 12.2B tests: code-only per-memory outcome scoring, honesty, Wilson math & SHA-256 chain."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from crsi_kit.gist_store import add_gist
from crsi_kit.memory_outcome import (
    GENESIS_HASH,
    ManualScoreInjectionError,
    OutcomeChainTamperedError,
    build_memory_scoreboard,
    compute_memory_scores,
    get_memory_score,
    has_mcp_retrieval_events,
    load_outcomes,
    new_unscored_memory,
    outcomes_path,
    read_recent_retrieval_ids,
    record_verified_outcome,
    reject_manual_score_payload,
    retrieval_trace_path,
    summarize_score_fleet,
    verify_outcome_chain,
    wilson_lower_bound_score,
)
from crsi_kit.sim_store import append_entry, init_ledger


class TestPlan12MemoryOutcome(unittest.TestCase):
    """Verify cold-start honesty, injection rejection, math, and SHA-256 chain integrity."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp_root = Path(self._tmp.name)
        self.project_dir = self.tmp_root / "proj"
        self.fake_home = self.tmp_root / "home"
        self.project_dir.mkdir(parents=True, exist_ok=True)
        self.fake_home.mkdir(parents=True, exist_ok=True)
        self._env_patch = patch.dict(os.environ, {"CRSI_HOME": str(self.fake_home)}, clear=False)
        self._env_patch.start()
        self.addCleanup(self._env_patch.stop)

    def test_new_memories_start_unscored_none(self) -> None:
        for mid, expected_kind in (("SIM-0001", "sim"), ("RULE-0001", "rule"), ("GIST-0001", "gist")):
            rec = new_unscored_memory(mid)
            self.assertIsNone(rec["verified_score"])
            self.assertEqual(rec["status"], "unscored")
            self.assertEqual(rec["verified_uses"], 0)
            self.assertEqual(rec["kind"], expected_kind)
            self.assertFalse(rec["compile_candidate"])
            self.assertIsNone(rec["verified_pass_rate"])
            self.assertIsNone(rec["no_regression_rate"])

        unseen = get_memory_score(self.project_dir, "RULE-9999")
        self.assertIsNone(unseen["verified_score"])
        self.assertEqual(unseen["status"], "unscored")
        self.assertEqual(unseen["verified_uses"], 0)

    def test_manual_and_ai_score_injection_rejected(self) -> None:
        forbidden_fields = (
            "verified_score",
            "score",
            "manual_score",
            "llm_score",
            "ai_score",
            "agent_score",
            "human_score",
            "salience",
            "confidence",
            "override_score",
            "self_score",
            "rating",
        )
        for field in forbidden_fields:
            with self.assertRaises(ManualScoreInjectionError):
                new_unscored_memory("RULE-0001", **{field: 95.0})
            with self.assertRaises(ManualScoreInjectionError):
                reject_manual_score_payload({field: 90.0})
            with self.assertRaises(ManualScoreInjectionError):
                record_verified_outcome(
                    self.project_dir,
                    "SIM-0010",
                    ["RULE-0001"],
                    1.0,
                    1.0,
                    "Accepted",
                    0,
                    **{field: 99.0},
                )

        for bad_source in ("manual", "llm", "ai", "agent", "human", "self_eval"):
            with self.assertRaises(ManualScoreInjectionError):
                record_verified_outcome(
                    self.project_dir,
                    "SIM-0011",
                    ["RULE-0001"],
                    1.0,
                    1.0,
                    "Accepted",
                    0,
                    source=bad_source,
                )
            with self.assertRaises(ManualScoreInjectionError):
                reject_manual_score_payload({"source": bad_source})

        # Contradictory Accepted + non-zero exit code rejected
        with self.assertRaises(ValueError):
            record_verified_outcome(self.project_dir, "SIM-0012", ["RULE-0001"], 1.0, 1.0, "Accepted", 1)

        # Non-finite and boolean values rejected
        with self.assertRaises(ValueError):
            record_verified_outcome(self.project_dir, "SIM-0013", ["RULE-0001"], float("nan"), 1.0, "Accepted", 0)
        with self.assertRaises(ValueError):
            record_verified_outcome(self.project_dir, "SIM-0014", ["RULE-0001"], True, 1.0, "Accepted", 0)
        with self.assertRaises(TypeError):
            record_verified_outcome(self.project_dir, "SIM-0015", "RULE-0001", 1.0, 1.0, "Accepted", 0)

        # Nothing written on rejected calls
        self.assertFalse(outcomes_path(self.project_dir).exists())

    def test_exact_fleet_avg_and_median_math_excluding_unscored(self) -> None:
        # Exact reference check from Plan 12 Track 12.2B
        exact = summarize_score_fleet([95, 70, 87, 97, 80])
        self.assertEqual(exact["avg"], 85.8)
        self.assertEqual(exact["median"], 87.0)
        self.assertEqual(exact["scored_count"], 5)
        self.assertEqual(exact["unscored_count"], 0)
        self.assertEqual(exact["total_count"], 5)

        # Unscored (None) entries must NEVER drag avg/median toward 0
        with_none = summarize_score_fleet([95, None, 70, 87, None, 97, 80, None])
        self.assertEqual(with_none["avg"], 85.8)
        self.assertEqual(with_none["median"], 87.0)
        self.assertEqual(with_none["scored_count"], 5)
        self.assertEqual(with_none["unscored_count"], 3)
        self.assertEqual(with_none["total_count"], 8)

        # All-unscored fleet remains honestly None
        all_none = summarize_score_fleet([None, None])
        self.assertIsNone(all_none["avg"])
        self.assertIsNone(all_none["median"])
        self.assertEqual(all_none["scored_count"], 0)
        self.assertEqual(all_none["unscored_count"], 2)

        # Even-length median check
        even = summarize_score_fleet([70.0, 80.0, 90.0, 100.0])
        self.assertEqual(even["avg"], 85.0)
        self.assertEqual(even["median"], 85.0)

    def test_wilson_scoring_conservatism_and_compile_candidate_gate(self) -> None:
        self.assertIsNone(wilson_lower_bound_score(0, 0))
        s1 = wilson_lower_bound_score(1, 1)
        s2 = wilson_lower_bound_score(2, 2)
        s3 = wilson_lower_bound_score(3, 3)
        s5 = wilson_lower_bound_score(5, 5)
        self.assertIsNotNone(s1)
        self.assertIsNotNone(s2)
        self.assertIsNotNone(s3)
        self.assertIsNotNone(s5)
        # n=1 never exaggerates mastery; n>=3 consistent wins converge cleanly into 85-100
        self.assertLess(s1, 75.0)
        self.assertLess(s1, s2)
        self.assertLess(s2, s3)
        self.assertGreaterEqual(s3, 85.0)
        self.assertLessEqual(s5, 100.0)
        self.assertEqual(wilson_lower_bound_score(0, 3), 0.0)

        # Record 1 verified win -> scored but NOT compile_candidate
        record_verified_outcome(self.project_dir, "SIM-0101", ["RULE-0001"], 0.8, 1.0, "Accepted", 0)
        m1 = get_memory_score(self.project_dir, "RULE-0001")
        self.assertEqual(m1["verified_uses"], 1)
        self.assertEqual(m1["verified_pass_rate"], 1.0)
        self.assertEqual(m1["no_regression_rate"], 1.0)
        self.assertEqual(m1["verified_score"], s1)
        self.assertEqual(m1["status"], "scored")
        self.assertFalse(m1["compile_candidate"])

        # 2 more consistent wins (n=3) -> compile_candidate flips True
        record_verified_outcome(self.project_dir, "SIM-0102", ["RULE-0001"], 1.0, 1.0, "Accepted", 0)
        record_verified_outcome(self.project_dir, "SIM-0103", ["RULE-0001"], 1.0, 1.0, "Accepted", 0)
        m3 = get_memory_score(self.project_dir, "RULE-0001")
        self.assertEqual(m3["verified_uses"], 3)
        self.assertEqual(m3["verified_wins"], 3)
        self.assertEqual(m3["regressions"], 0)
        self.assertGreaterEqual(m3["verified_score"], 85.0)
        self.assertTrue(m3["compile_candidate"])
        self.assertEqual(m3["status"], "compile_ready")

        # Any regression immediately disqualifies compile_candidate and marks needs_review
        record_verified_outcome(self.project_dir, "SIM-0104", ["RULE-0001"], 1.0, 0.5, "Rejected", 1)
        m4 = get_memory_score(self.project_dir, "RULE-0001")
        self.assertEqual(m4["verified_uses"], 4)
        self.assertEqual(m4["regressions"], 1)
        self.assertEqual(m4["verified_pass_rate"], 0.75)
        self.assertEqual(m4["no_regression_rate"], 0.75)
        self.assertFalse(m4["compile_candidate"])
        self.assertEqual(m4["status"], "needs_review")

    def test_sha256_chain_integrity_and_tamper_detection(self) -> None:
        r1 = record_verified_outcome(self.project_dir, "SIM-0201", ["RULE-0001", "SIM-0010"], 0.8, 1.0, "Accepted", 0)
        r2 = record_verified_outcome(self.project_dir, "SIM-0202", ["RULE-0001"], 1.0, 1.0, "Accepted", 0)
        self.assertIsNotNone(r1)
        self.assertIsNotNone(r2)
        self.assertEqual(r1["seq"], 1)
        self.assertEqual(r1["prev_sha256"], GENESIS_HASH)
        self.assertEqual(r2["seq"], 2)
        self.assertEqual(r2["prev_sha256"], r1["record_sha256"])

        check = verify_outcome_chain(self.project_dir)
        self.assertTrue(check["valid"])
        self.assertEqual(check["count"], 2)
        self.assertEqual(check["head_sha256"], r2["record_sha256"])
        self.assertEqual(check["errors"], [])

        # Tamper with record 1 candidate_score on disk -> fail-closed
        log_path = outcomes_path(self.project_dir)
        lines = log_path.read_text(encoding="utf-8").splitlines()
        tampered_obj = json.loads(lines[0])
        tampered_obj["candidate_score"] = 0.0
        lines[0] = json.dumps(tampered_obj, sort_keys=True, separators=(",", ":"))
        log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

        bad_check = verify_outcome_chain(self.project_dir)
        self.assertFalse(bad_check["valid"])
        self.assertTrue(any("record_sha256 mismatch" in err for err in bad_check["errors"]))
        with self.assertRaises(OutcomeChainTamperedError):
            load_outcomes(self.project_dir, verify_chain=True)
        with self.assertRaises(OutcomeChainTamperedError):
            build_memory_scoreboard(self.project_dir)
        with self.assertRaises(OutcomeChainTamperedError):
            record_verified_outcome(self.project_dir, "SIM-0203", ["RULE-0001"], 1.0, 1.0, "Accepted", 0)

        # Even re-hashing a forged record with source="llm" must fail chain verification
        forged = {
            "schema": "crsi.memory_outcome.v1",
            "schema_version": "1.0",
            "seq": 1,
            "timestamp": "2026-01-01T00:00:00+00:00",
            "source": "llm",
            "sim_id": "SIM-9999",
            "retrieved_ids": ["RULE-0001"],
            "baseline_score": 1.0,
            "candidate_score": 1.0,
            "verdict": "Accepted",
            "eval_exit_code": 0,
            "passed": True,
            "regressed": False,
            "win": True,
            "prev_sha256": GENESIS_HASH,
        }
        forged_body = json.dumps(forged, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        forged["record_sha256"] = hashlib.sha256(forged_body.encode("utf-8")).hexdigest()
        log_path.write_text(json.dumps(forged, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8")
        with self.assertRaises(OutcomeChainTamperedError):
            verify_outcome_chain(self.project_dir, raise_on_error=True)

    def test_scoreboard_discovery_crsi_home_isolation_and_retrieval_trace(self) -> None:
        # Empty retrieval trace -> honest mcp_events_attached=False and no stray files created
        self.assertFalse(has_mcp_retrieval_events(self.project_dir))
        self.assertEqual(read_recent_retrieval_ids(self.project_dir), [])
        self.assertIsNone(record_verified_outcome(self.project_dir, "SIM-0001", [], 1.0, 1.0, "Accepted", 0))
        self.assertFalse(outcomes_path(self.project_dir).exists())

        # Populate isolated ledger + CRSI_HOME gist (never touches real user home)
        ledger = init_ledger(self.project_dir, project_name="ScoreProj", stacks=["python"])
        sim_entry = append_entry(
            ledger,
            {
                "problem_id": "SCORE_TEST_CASE",
                "context": "Plan 12.2B isolated test",
                "target": "crsi_kit/memory_outcome.py",
                "rationale": "Verify cold-start discovery",
                "predicted_outcome": "passes",
                "observed_outcome": "passed",
                "baseline_score": 1.0,
                "candidate_score": 1.0,
                "model": "test-model",
                "verdict": "Accepted",
            },
        )
        gist = add_gist(
            kind="mental_model",
            summary="Code-only evaluation prevents LLM self-grading drift.",
            concept_tags=["memory_scoring", "verification"],
            epistemic_status="grounded_note",
            source_mode="chat_distill",
            home_dir=self.fake_home,
        )
        self.assertTrue((self.fake_home / ".crsi" / "gists.jsonl").is_file())

        # Write a retrieval trace entry -> mcp_events_attached flips True
        trace_file = retrieval_trace_path(self.project_dir)
        trace_file.parent.mkdir(parents=True, exist_ok=True)
        trace_file.write_text(
            json.dumps(
                {
                    "session_id": "sess-1",
                    "timestamp": "2026-01-01T00:00:00+00:00",
                    "query": "scoring",
                    "memory_ids": [sim_entry["id"], "RULE-0005", sim_entry["id"]],
                }
            )
            + "\n",
            encoding="utf-8",
        )
        self.assertTrue(has_mcp_retrieval_events(self.project_dir))
        self.assertEqual(read_recent_retrieval_ids(self.project_dir), [sim_entry["id"], "RULE-0005"])

        # Score RULE-0005 3 times, leave sim_entry and gist unscored
        for idx in range(1, 4):
            record_verified_outcome(
                self.project_dir,
                f"SIM-030{idx}",
                ["RULE-0005"],
                1.0,
                1.0,
                "Accepted",
                0,
                source="crsi_run",
            )

        board = build_memory_scoreboard(self.project_dir, home_dir=self.fake_home)
        self.assertTrue(board["chain_valid"])
        self.assertTrue(board["mcp_events_attached"])
        self.assertEqual(board["outcome_event_count"], 3)
        self.assertEqual(board["compile_candidates"], ["RULE-0005"])
        self.assertEqual(board["fleet"]["scored_count"], 1)
        self.assertEqual(board["fleet"]["unscored_count"], 2)
        self.assertEqual(board["fleet"]["total_count"], 3)
        self.assertEqual(board["fleet"]["compile_candidate_count"], 1)

        by_id = {row["memory_id"]: row for row in board["memories"]}
        self.assertIsNone(by_id[sim_entry["id"]]["verified_score"])
        self.assertEqual(by_id[sim_entry["id"]]["status"], "unscored")
        self.assertIsNone(by_id[gist["gist_id"]]["verified_score"])
        self.assertEqual(by_id[gist["gist_id"]]["status"], "unscored")
        self.assertGreaterEqual(by_id["RULE-0005"]["verified_score"], 85.0)
        self.assertTrue(by_id["RULE-0005"]["compile_candidate"])

        # Direct pure compute_memory_scores sanity check
        pure = compute_memory_scores([], known_memory_ids=["GIST-0099"])
        self.assertIsNone(pure["GIST-0099"]["verified_score"])


if __name__ == "__main__":
    unittest.main()
