"""Unit and regression tests for Plan 04 Phase 4.2 — Observable Rule Salience, Gist Decay & IR Lift."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import math
from pathlib import Path
import sqlite3
import tempfile
import unittest

from crsi_kit.gist_store import (
    add_gist,
    compute_gist_strength,
    gists_path,
    recall_gists,
    reinforce_gist,
)
from crsi_kit.memory_index import index_path_for, search_unified_memories
from crsi_kit.rule_store import (
    approve_rule,
    compute_rule_salience,
    contest_rule,
    match_rule_exceptions,
    propose_rule,
)
from crsi_kit.sim_store import append_entry, init_ledger
from tests._test_isolation import IsolatedCRSITestCase


class TestV091SalienceAndDecay(IsolatedCRSITestCase):
    def test_compute_rule_salience_monotonic_and_contested_penalty(self) -> None:
        clean_base = {
            "status": "active",
            "source_refs": ["SIM-0001"],
            "evidence": {
                "supporting_refs": ["SIM-0001"],
                "contradicting_refs": [],
                "distinct_tasks": 1,
                "blocking_severity": 0,
                "max_negative_delta": 0.0,
            },
        }
        multi_task_high_sev = {
            "status": "active",
            "source_refs": ["SIM-0001", "SIM-0002", "SIM-0003"],
            "evidence": {
                "supporting_refs": ["SIM-0001", "SIM-0002", "SIM-0003"],
                "contradicting_refs": [],
                "distinct_tasks": 3,
                "blocking_severity": 2,
                "max_negative_delta": 0.5,
            },
        }
        contested_high_sev = {
            "status": "contested",
            "source_refs": ["SIM-0001", "SIM-0002", "SIM-0003"],
            "evidence": {
                "supporting_refs": ["SIM-0001", "SIM-0002", "SIM-0003"],
                "contradicting_refs": ["SIM-0004"],
                "distinct_tasks": 3,
                "blocking_severity": 5,
                "max_negative_delta": 1.0,
            },
        }
        active_with_contradiction = {
            "status": "active",
            "source_refs": ["SIM-0001"],
            "evidence": {
                "supporting_refs": ["SIM-0001"],
                "contradicting_refs": ["SIM-0004"],
                "distinct_tasks": 1,
                "blocking_severity": 0,
                "max_negative_delta": 0.0,
            },
        }

        s_clean = compute_rule_salience(clean_base)
        s_high = compute_rule_salience(multi_task_high_sev)
        s_contested = compute_rule_salience(contested_high_sev)
        s_contra = compute_rule_salience(active_with_contradiction)

        self.assertGreater(s_high, s_clean)
        self.assertLess(s_contra, s_clean)
        self.assertLess(
            s_contested,
            s_clean,
            f"Contested high-severity rule ({s_contested}) must not outrank clean active rule ({s_clean})",
        )

        # Adversarial / malformed evidence inputs never crash or produce NaN/inf
        malformed_rules = [
            {},
            {"status": "active", "evidence": None},
            {
                "status": "active",
                "evidence": {
                    "distinct_tasks": True,
                    "blocking_severity": -99,
                    "max_negative_delta": float("nan"),
                    "supporting_refs": "not-a-list",
                    "contradicting_refs": None,
                },
            },
            {
                "status": "active",
                "evidence": {
                    "distinct_tasks": 10**12,
                    "blocking_severity": "invalid",
                    "max_negative_delta": float("inf"),
                },
            },
        ]
        for bad in malformed_rules:
            val = compute_rule_salience(bad)
            self.assertTrue(math.isfinite(val))
            self.assertGreater(val, 0.0)

    def test_match_rule_exceptions_precision_and_recall(self) -> None:
        rule_path = {
            "exceptions": [
                "Explicitly allowlisted read-only external dataset mounts",
                "Local developer temporary scratch directories",
            ]
        }
        rule_append = {
            "exceptions": [
                "Append-only JSONL audit logs that never rewrite in place",
            ]
        }

        # Counterexample queries trigger the exact exception string intact
        exc1 = match_rule_exceptions(
            rule_path,
            "mount reader external read-only shared dataset mount path",
        )
        self.assertEqual(exc1, ["Explicitly allowlisted read-only external dataset mounts"])

        exc2 = match_rule_exceptions(
            rule_append,
            "audit stream append-only jsonl logger no rewrite",
        )
        self.assertEqual(exc2, ["Append-only JSONL audit logs that never rewrite in place"])

        # Normal queries (even sharing 1 generic word like "read" or "local") must NOT false-trigger
        self.assertEqual(
            match_rule_exceptions(rule_path, "plugin loader locate manifest inside bundle directory escape"),
            [],
        )
        self.assertEqual(
            match_rule_exceptions(rule_path, "read untrusted archive symlink containment"),
            [],
        )
        self.assertEqual(
            match_rule_exceptions(rule_append, "atomic binary cache swap serializer failure"),
            [],
        )

        # Normal queries sharing domain nouns with rule body must NOT false-trigger exceptions
        sort_rule = {
            "when": "Validating user-supplied sort spec keys",
            "action_do": "Check column keys against permitted allowlist",
            "exceptions": ["Internal pre-validated enum sort keys from trusted schema"],
        }
        self.assertEqual(
            match_rule_exceptions(sort_rule, "query guard validate sort spec column direction permitted keys"),
            [],
        )
        self.assertEqual(
            match_rule_exceptions(rule_append, "write jsonl log entry safely"),
            [],
        )

        # Specific single-stem exception (>=4 chars) triggers cleanly
        single_exc_rule = {"exceptions": ["read-only"]}
        self.assertEqual(match_rule_exceptions(single_exc_rule, "read-only snapshot mount"), ["read-only"])
        self.assertEqual(match_rule_exceptions({}, "anything"), [])

    def test_compute_gist_strength_deterministic_decay_and_hostile_timestamps(self) -> None:
        base_dt = datetime(2026, 6, 1, 12, 0, 0, tzinfo=timezone.utc)
        created_iso = base_dt.isoformat()

        g_fresh = {"recurrence_count": 1, "last_recalled_at": created_iso, "created_at": created_iso}
        g_reinf = {"recurrence_count": 10, "last_recalled_at": created_iso, "created_at": created_iso}

        s_0d = compute_gist_strength(g_fresh, now=base_dt)
        s_30d = compute_gist_strength(g_fresh, now=base_dt + timedelta(days=30))
        s_90d = compute_gist_strength(g_fresh, now=base_dt + timedelta(days=90))
        s_180d = compute_gist_strength(g_fresh, now=base_dt + timedelta(days=180))
        s_365d = compute_gist_strength(g_fresh, now=base_dt + timedelta(days=365))
        s_ancient = compute_gist_strength(g_fresh, now=base_dt + timedelta(days=36500))

        # Strictly monotonic decay over time with safe positive floor
        self.assertGreater(s_0d, s_30d)
        self.assertGreater(s_30d, s_90d)
        self.assertGreater(s_90d, s_180d)
        self.assertGreater(s_180d, s_365d)
        self.assertGreater(s_ancient, 0.5)  # safe floor keeps semantic matches alive

        # Predictable reinforcement vs decay tradeoff:
        # 10x reinforced at 180d > fresh 1x at 0d > 10x reinforced at 365d > stale 1x at 180d
        s_reinf_0d = compute_gist_strength(g_reinf, now=base_dt)
        s_reinf_180d = compute_gist_strength(g_reinf, now=base_dt + timedelta(days=180))
        s_reinf_365d = compute_gist_strength(g_reinf, now=base_dt + timedelta(days=365))
        self.assertGreater(s_reinf_0d, s_reinf_180d)
        self.assertGreater(s_reinf_180d, s_0d)
        self.assertGreater(s_0d, s_reinf_365d)
        self.assertGreater(s_reinf_365d, s_180d)

        # Future-dated timestamp clamps cleanly to 0d (never exceeds fresh 0d strength)
        g_future = {
            "recurrence_count": 1,
            "last_recalled_at": (base_dt + timedelta(days=45)).isoformat(),
            "created_at": created_iso,
        }
        self.assertEqual(compute_gist_strength(g_future, now=base_dt), s_0d)

        # Malformed, missing, non-string, and extreme values never crash or yield NaN/inf
        hostile_gists = [
            {},
            {"recurrence_count": 0, "last_recalled_at": "not-a-timestamp", "created_at": ""},
            {"recurrence_count": -5, "last_recalled_at": None, "created_at": 12345},
            {"recurrence_count": True, "last_recalled_at": "0001-01-01T00:00:00+00:00"},
            {"recurrence_count": "bad", "last_recalled_at": "9999-12-31T23:59:59+00:00"},
            {"recurrence_count": 10**9, "last_recalled_at": created_iso},
        ]
        for hg in hostile_gists:
            val = compute_gist_strength(hg, now=base_dt)
            self.assertTrue(math.isfinite(val))
            self.assertGreater(val, 0.0)

    def test_unified_search_salience_exceptions_and_decay_fts5_and_bm25_parity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "SalienceProj"
            proj.mkdir()
            home = self.isolated_home
            ledger = init_ledger(proj, project_name="SalienceProj", stacks=["python"])

            e1 = append_entry(
                ledger,
                {
                    "problem_id": "MOUNT_TASK_A",
                    "model": "M",
                    "context": "unit",
                    "target": "loader.py",
                    "rationale": "Containment check failed with severe drop",
                    "predicted_outcome": "Pass",
                    "observed_outcome": "Blocked",
                    "baseline_score": 1.0,
                    "candidate_score": 0.0,
                    "verdict": "Rejected",
                    "blocking_failures": ["gate_a", "gate_b", "gate_c"],
                },
            )
            e2 = append_entry(
                ledger,
                {
                    "problem_id": "MOUNT_TASK_B",
                    "model": "M",
                    "context": "unit",
                    "target": "loader.py",
                    "rationale": "Clean containment fix",
                    "predicted_outcome": "Pass",
                    "observed_outcome": "Passed",
                    "baseline_score": 0.9,
                    "candidate_score": 1.0,
                    "verdict": "Accepted",
                },
            )

            # High past severity rule that got CONTESTED
            r_contested = propose_rule(
                proj,
                when="Validating sandbox bundle path containment mount rules",
                action_do="Strictly block every path outside root",
                because="Severe past failure on MOUNT_TASK_A",
                exceptions=["Explicitly allowlisted read-only external dataset mounts"],
                source_refs=[e1["id"]],
                concept_tags=["path_containment"],
                home_dir=home,
            )
            approve_rule(proj, r_contested["rule_id"], home_dir=home)
            contest_rule(proj, r_contested["rule_id"], source_refs=[e2["id"]], review_note="Over-blocked mounts", home_dir=home)

            # Clean active rule with lower past severity -> MUST outrank contested rule!
            r_clean = propose_rule(
                proj,
                when="Validating sandbox bundle path containment mount rules",
                action_do="Verify relative_to(root) with explicit carveout checks",
                because="Clean active invariant from MOUNT_TASK_B",
                exceptions=["Explicitly allowlisted read-only external dataset mounts"],
                source_refs=[e2["id"]],
                concept_tags=["path_containment"],
                home_dir=home,
            )
            approve_rule(proj, r_clean["rule_id"], home_dir=home)

            # Seed two identical-topic gists with different timestamps & recurrence
            gp = gists_path(home)
            gp.parent.mkdir(parents=True, exist_ok=True)
            t_old = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
            t_fresh = datetime(2026, 7, 1, 12, 0, 0, tzinfo=timezone.utc)
            g_stale = add_gist(
                kind="curiosity",
                summary="Quantum cache coherence mental model for distributed state sync.",
                concept_tags=["cache_coherence"],
                epistemic_status="curiosity",
                home_dir=home,
            )
            g_fresh = add_gist(
                kind="curiosity",
                summary="Quantum cache coherence mental model for distributed state replication.",
                concept_tags=["cache_coherence"],
                epistemic_status="curiosity",
                home_dir=home,
            )
            reinforce_gist(g_fresh["gist_id"], note="Reinforced", home_dir=home)

            # Backdate g_stale in journal deterministically to t_old and set g_fresh to t_fresh
            raw_lines = gp.read_text(encoding="utf-8").splitlines()
            updated_lines = []
            for line in raw_lines:
                obj = json.loads(line)
                if obj["gist_id"] == g_stale["gist_id"]:
                    obj["created_at"] = t_old.isoformat()
                    obj["last_recalled_at"] = t_old.isoformat()
                elif obj["gist_id"] == g_fresh["gist_id"]:
                    obj["created_at"] = t_fresh.isoformat()
                    obj["last_recalled_at"] = t_fresh.isoformat()
                updated_lines.append(json.dumps(obj))
            gp.write_text("\n".join(updated_lines) + "\n", encoding="utf-8")

            # Verify BOTH SQLite FTS5 and pure-Python BM25 agree on:
            # 1) clean active rule beats contested high-severity rule
            # 2) matched_exceptions surfaces intact on counterexample query
            # 3) fresh reinforced gist strictly beats stale unreinforced gist
            for use_fts5 in (True, False):
                res = search_unified_memories(
                    proj,
                    "mount reader external read-only dataset path containment",
                    rule_statuses=("active", "contested"),
                    include_global=True,
                    home_dir=home,
                    use_fts5=use_fts5,
                    now=t_fresh,
                )
                self.assertEqual(len(res["rules"]), 2)
                self.assertEqual(res["rules"][0]["rule_id"], r_clean["rule_id"])
                self.assertEqual(res["rules"][1]["rule_id"], r_contested["rule_id"])
                self.assertGreater(res["rules"][0]["salience"], res["rules"][1]["salience"])
                self.assertEqual(
                    res["rules"][0]["matched_exceptions"],
                    ["Explicitly allowlisted read-only external dataset mounts"],
                )

                # Normal query without exception trigger leaves matched_exceptions empty
                norm = search_unified_memories(
                    proj,
                    "path containment bundle validation",
                    include_global=True,
                    home_dir=home,
                    use_fts5=use_fts5,
                    now=t_fresh,
                )
                self.assertEqual(norm["rules"][0]["matched_exceptions"], [])

                # Gist decay + reinforcement ranking (and strictly non-zero relevance even when all docs match!)
                gres = search_unified_memories(
                    proj,
                    "quantum cache coherence distributed state",
                    include_episodes=False,
                    include_rules=False,
                    include_gists=True,
                    home_dir=home,
                    use_fts5=use_fts5,
                    now=t_fresh,
                )
                self.assertEqual(gres["gists"][0]["gist_id"], g_fresh["gist_id"])
                self.assertGreater(gres["gists"][0]["strength"], gres["gists"][1]["strength"])
                self.assertGreater(gres["gists"][0]["relevance"], gres["gists"][1]["relevance"])
                self.assertGreater(gres["gists"][1]["relevance"], 0.0)

            # recall_gists with injectable `now` also ranks fresh reinforced first
            recalled = recall_gists("quantum cache coherence distributed state", home_dir=home, now=t_fresh)
            self.assertEqual(recalled[0]["gist_id"], g_fresh["gist_id"])
            self.assertGreater(recalled[0]["strength"], recalled[1]["strength"])

    def test_clean6_unified_recall_and_v41_to_v42_index_auto_rebuild(self) -> None:
        bench_path = Path(__file__).resolve().parent.parent / "examples" / "cognitive_transfer_bench" / "gist_recall_6.json"
        cases = json.loads(bench_path.read_text(encoding="utf-8"))["cases"]
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "Clean6Proj"
            proj.mkdir()
            home = self.isolated_home

            for case in cases:
                cg = case["compressed_gist"]
                add_gist(
                    kind=cg["kind"],
                    summary=cg["summary"],
                    concept_tags=cg["concept_tags"],
                    open_question=cg.get("open_question"),
                    epistemic_status=cg["epistemic_status"],
                    gist_id=cg["gist_id"],
                    home_dir=home,
                )

            # Simulate an older Phase 4.1 v3 SQLite cache (missing token_pipeline / stemmed_body)
            db = index_path_for(proj)
            con = sqlite3.connect(str(db))
            try:
                con.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
                con.execute("INSERT INTO meta VALUES ('schema_version', '3')")
                con.execute("INSERT INTO meta VALUES ('fingerprint', 'phase41_old_fp')")
                con.commit()
            finally:
                con.close()

            # First unified search auto-rebuilds seamlessly and achieves 6/6 R@3 on clean_6
            hits_at_3 = 0
            for idx, case in enumerate(cases):
                res = search_unified_memories(
                    proj,
                    case["later_query"],
                    include_episodes=False,
                    include_rules=False,
                    include_gists=True,
                    limit=3,
                    home_dir=home,
                )
                if idx == 0:
                    self.assertTrue(res["rebuilt"])
                else:
                    self.assertFalse(res["rebuilt"])
                top3_ids = [g["gist_id"] for g in res["gists"]]
                if any(exp in top3_ids for exp in case["expected_gist_ids"]):
                    hits_at_3 += 1
            self.assertEqual(hits_at_3, len(cases), "Unified search must hit 6/6 R@3 on clean_6")


if __name__ == "__main__":
    unittest.main()
