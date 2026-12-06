"""Unit and regression tests for Plan 04 Phase 4.1 — SQLite Schema v3 Unified Index."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest
from unittest import mock

from crsi_kit.gist_store import add_gist, archive_gist, gists_path, reinforce_gist, revise_gist
from crsi_kit.memory_index import (
    INDEX_SCHEMA_VERSION,
    index_path_for,
    search_memories,
    search_unified_memories,
    sync_index,
)
from crsi_kit.rule_store import (
    approve_rule,
    archive_rule,
    contest_rule,
    global_rules_path,
    propose_rule,
    rules_path_for,
    supersede_rule,
)
from crsi_kit.sim_store import append_entry, global_lessons_path, init_ledger, record_global_lesson
from crsi_kit.upgrader import upgrade_project
from tests._test_isolation import IsolatedCRSITestCase


def _sha256_bytes(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _same_size_same_mtime_replace(path: Path, old: str, new: str) -> None:
    assert len(old.encode("utf-8")) == len(new.encode("utf-8"))
    st = path.stat()
    raw = path.read_text(encoding="utf-8")
    assert old in raw
    mutated = raw.replace(old, new, 1)
    assert len(mutated.encode("utf-8")) == len(raw.encode("utf-8"))
    path.write_text(mutated, encoding="utf-8")
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))


class TestV091UnifiedIndex(IsolatedCRSITestCase):
    def _seed_five_sources(self, base: Path) -> tuple[Path, Path, dict[str, str]]:
        home = self.isolated_home
        proj = base / "UnifiedProj"
        proj.mkdir(parents=True, exist_ok=True)
        ledger = init_ledger(proj, project_name="UnifiedProj", stacks=["python", "windows"])

        e1 = append_entry(
            ledger,
            {
                "problem_id": "NTFS_LOCK_RETRY",
                "stack_tags": ["python", "windows"],
                "model": "TestModel",
                "context": "unit",
                "target": "crsi_kit/sim_store.py",
                "rationale": "Retry transient PermissionError alpha_ep_token on NTFS unlock",
                "predicted_outcome": "Pass stress test",
                "observed_outcome": "Passed 24-thread Windows test",
                "baseline_score": 0.5,
                "candidate_score": 1.0,
                "verdict": "Accepted",
            },
        )
        e2 = append_entry(
            ledger,
            {
                "problem_id": "PATH_ESCAPE_FIX",
                "stack_tags": ["python", "security"],
                "model": "TestModel",
                "context": "unit",
                "target": "crsi_kit/sandbox.py",
                "rationale": "Reject symlink escape outside bundle root",
                "predicted_outcome": "Block traversal",
                "observed_outcome": "Blocked traversal attempt",
                "baseline_score": 1.0,
                "candidate_score": 0.6,
                "verdict": "Rejected",
                "failure_signatures": ["symlink_escape_blocked"],
                "blocking_failures": ["path_escape_gate"],
            },
        )
        record_global_lesson(
            {
                "problem_id": "GLOBAL_WEBHOOK_HMAC",
                "stack_tags": ["typescript"],
                "verdict": "Accepted",
                "score_delta": 0.4,
                "target": "src/webhook.ts",
                "rationale": "Verify alpha_gl_token HMAC signature before JSON parse",
                "observed_outcome": "Webhook auth passed",
                "failure_signatures": ["hmac_mismatch"],
            },
            home_dir=home,
        )

        # Active local rule (also promoted to global -> must not duplicate locally)
        r_active = propose_rule(
            proj,
            when="Resolving untrusted archive or bundle member paths",
            action_do="Resolve symlinks and verify relative_to(root) with alpha_lr_token check",
            action_avoid="Never trust string prefix checks on raw paths",
            because="Symlinks and parent segments bypass naive prefix checks",
            exceptions=["Explicitly allowlisted read-only external dataset mounts"],
            source_refs=[e2["id"]],
            stack_tags=["python"],
            concept_tags=["path_containment", "symlink_guard"],
            path_patterns=["crsi_kit/*.py"],
            home_dir=home,
        )
        approve_rule(proj, r_active["rule_id"], review_note="Verified", promote_global=True, home_dir=home)

        # Candidate, archived, contested, superseded rules (must NEVER appear in default active search)
        r_cand = propose_rule(
            proj,
            when="Candidate unapproved draft about path_containment symlink_guard",
            action_do="Draft action only",
            because="Not yet reviewed",
            source_refs=[e1["id"]],
            concept_tags=["path_containment"],
            home_dir=home,
        )
        r_arch = propose_rule(
            proj,
            when="Archived obsolete rule about path_containment symlink_guard",
            action_do="Old action",
            because="Retired",
            source_refs=[e1["id"]],
            concept_tags=["path_containment"],
            home_dir=home,
        )
        approve_rule(proj, r_arch["rule_id"], home_dir=home)
        archive_rule(proj, r_arch["rule_id"], review_note="Retired", home_dir=home)

        r_cont = propose_rule(
            proj,
            when="Contested rule about path_containment symlink_guard",
            action_do="Contested action",
            because="Contradicted",
            source_refs=[e1["id"]],
            concept_tags=["path_containment"],
            home_dir=home,
        )
        approve_rule(proj, r_cont["rule_id"], home_dir=home)
        contest_rule(proj, r_cont["rule_id"], source_refs=[e2["id"]], review_note="Contested", home_dir=home)

        r_old = propose_rule(
            proj,
            when="Superseded rule about path_containment symlink_guard",
            action_do="Old superseded action",
            because="Replaced by r_active",
            source_refs=[e1["id"]],
            concept_tags=["path_containment"],
            home_dir=home,
        )
        supersede_rule(proj, r_old["rule_id"], by_rule_id=r_active["rule_id"], home_dir=home)

        # Separate project promoting a distinct global rule
        other = base / "OtherProj"
        other.mkdir(parents=True, exist_ok=True)
        other_ledger = init_ledger(other, project_name="OtherProj", stacks=["python"])
        oe1 = append_entry(
            other_ledger,
            {
                "problem_id": "TZ_UTC_NORM",
                "model": "TestModel",
                "context": "unit",
                "target": "clock.py",
                "rationale": "Normalize mixed timezone offsets to UTC before merge",
                "predicted_outcome": "Chronological sort succeeds",
                "observed_outcome": "Passed timezone tests",
                "baseline_score": 0.5,
                "candidate_score": 1.0,
                "verdict": "Accepted",
            },
        )
        r_other = propose_rule(
            other,
            when="Merging event streams from mixed timezone offsets",
            action_do="Normalize timestamps to UTC with alpha_gr_token before sorting",
            because="Naive strings sort out of chronological order across offsets",
            source_refs=[oe1["id"]],
            stack_tags=["python"],
            concept_tags=["timezone_normalization", "chronological_ordering"],
            home_dir=home,
        )
        approve_rule(other, r_other["rule_id"], promote_global=True, home_dir=home)

        # User-wide exploratory gists (active, reinforced, revised, archived)
        g_active = add_gist(
            kind="mental_model",
            summary="Goodhart pressure bends proxy scores when evaluation alpha_gt_token targets become objectives.",
            concept_tags=["metric_gaming", "feedback_loops", "path_containment"],
            open_question="How do we detect proxy drift before deployment?",
            epistemic_status="hypothesis",
            source_mode="chat_distill",
            home_dir=home,
        )
        reinforce_gist(g_active["gist_id"], note="Seen again in benchmark design", home_dir=home)

        g_old = add_gist(
            kind="curiosity",
            summary="Initial rough note on metric_gaming prior to reconsolidation.",
            concept_tags=["metric_gaming"],
            epistemic_status="curiosity",
            home_dir=home,
        )
        g_revised = revise_gist(
            g_old["gist_id"],
            summary="Reconsolidated note on proxy drift and causal verification boundaries.",
            concept_tags=["causal_verification"],
            home_dir=home,
        )
        g_arch = add_gist(
            kind="research_note",
            summary="Archived note about metric_gaming that must not leak into active search.",
            concept_tags=["metric_gaming"],
            epistemic_status="grounded_note",
            home_dir=home,
        )
        archive_gist(g_arch["gist_id"], note="Obsolete", home_dir=home)

        ids = {
            "e1": e1["id"],
            "e2": e2["id"],
            "r_active": r_active["rule_id"],
            "r_cand": r_cand["rule_id"],
            "r_arch": r_arch["rule_id"],
            "r_cont": r_cont["rule_id"],
            "r_old": r_old["rule_id"],
            "r_other": r_other["rule_id"],
            "g_active": g_active["gist_id"],
            "g_old": g_old["gist_id"],
            "g_revised": g_revised["gist_id"],
            "g_arch": g_arch["gist_id"],
        }
        return proj, ledger, ids

    def test_v3_unified_index_epistemic_separation_and_dedup(self) -> None:
        self.assertEqual(INDEX_SCHEMA_VERSION, "3")
        with tempfile.TemporaryDirectory() as tmp:
            proj, _, ids = self._seed_five_sources(Path(tmp))

            # Cold unified search rebuilds v3 index
            res1 = search_unified_memories(
                proj,
                "path containment symlink",
                include_global=True,
                home_dir=self.isolated_home,
            )
            self.assertEqual(res1["schema_version"], "3")
            self.assertEqual(res1["engine"], "sqlite_fts5")
            self.assertTrue(res1["rebuilt"])
            self.assertEqual(res1["warnings"], [])

            # Warm unified search is a cache hit
            res2 = search_unified_memories(
                proj,
                "path containment symlink",
                include_global=True,
                home_dir=self.isolated_home,
            )
            self.assertFalse(res2["rebuilt"])
            self.assertEqual(res2["engine"], "sqlite_fts5")

            # Strict epistemic separation & active-only filtering on rules
            rule_ids = [r["rule_id"] for r in res2["rules"]]
            self.assertEqual(rule_ids, [ids["r_active"]])
            self.assertEqual(res2["rules"][0]["source"], "local")
            self.assertNotIn(ids["r_cand"], rule_ids)
            self.assertNotIn(ids["r_arch"], rule_ids)
            self.assertNotIn(ids["r_cont"], rule_ids)
            self.assertNotIn(ids["r_old"], rule_ids)
            # Exploratory gist also shares tag `path_containment`, MUST appear only in `gists`, NEVER in `rules`
            self.assertTrue(all("gist_id" not in r for r in res2["rules"]))
            self.assertTrue(all("epistemic_status" not in r for r in res2["rules"]))

            gist_ids = [g["gist_id"] for g in res2["gists"]]
            self.assertIn(ids["g_active"], gist_ids)
            self.assertNotIn(ids["g_old"], gist_ids)
            self.assertNotIn(ids["g_arch"], gist_ids)
            self.assertEqual(res2["gists"][0]["epistemic_status"], "hypothesis")
            self.assertEqual(res2["gists"][0]["recurrence_count"], 2)

            # Distinct global rule from OtherProj IS retrieved cleanly
            tz_res = search_unified_memories(
                proj,
                "timezone normalization UTC",
                include_global=True,
                home_dir=self.isolated_home,
            )
            self.assertFalse(tz_res["rebuilt"])
            self.assertEqual(len(tz_res["rules"]), 1)
            self.assertEqual(tz_res["rules"][0]["source"], "global")
            self.assertEqual(tz_res["rules"][0]["origin_project"], "OtherProj")

            # Backward-compatible search_memories still works and hits warm cache
            ep_hits = search_memories(proj, "NTFS PermissionError", include_global=True, home_dir=self.isolated_home)
            self.assertGreaterEqual(len(ep_hits), 1)
            self.assertEqual(ep_hits[0]["problem_id"], "NTFS_LOCK_RETRY")

    def test_five_source_one_byte_sha256_invalidation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj, ledger, _ = self._seed_five_sources(Path(tmp))
            home = self.isolated_home

            s0 = sync_index(proj, include_global=True, home_dir=home)
            self.assertTrue(s0["rebuilt"])
            self.assertEqual(s0["schema_version"], "3")
            self.assertEqual(s0["counts"]["episodes"], 3)
            self.assertEqual(s0["counts"]["rules"], 6)  # 5 local (deduped) + 1 global from OtherProj
            self.assertEqual(s0["counts"]["gists"], 4)  # active + revised + old + archived

            # Second sync is cache hit
            self.assertFalse(sync_index(proj, include_global=True, home_dir=home)["rebuilt"])

            # Mutate 1 byte (same size, same mtime) in EACH of the 5 canonical sources
            mutations = [
                (ledger, "alpha_ep_token", "bravo_ep_token", "episodes"),
                (rules_path_for(proj), "alpha_lr_token", "bravo_lr_token", "rules"),
                (global_lessons_path(home), "alpha_gl_token", "bravo_gl_token", "episodes"),
                (global_rules_path(home), "alpha_gr_token", "bravo_gr_token", "rules"),
                (gists_path(home), "alpha_gt_token", "bravo_gt_token", "gists"),
            ]
            for target_path, old_tok, new_tok, bucket in mutations:
                _same_size_same_mtime_replace(target_path, old_tok, new_tok)
                res = search_unified_memories(proj, new_tok, include_global=True, home_dir=home)
                self.assertTrue(res["rebuilt"], f"1-byte edit to {target_path.name} failed to invalidate index")
                self.assertGreaterEqual(len(res[bucket]), 1, f"Expected hit in {bucket} for {new_tok}")
                # Immediate repeat query must be warm cache hit
                res_warm = search_unified_memories(proj, new_tok, include_global=True, home_dir=home)
                self.assertFalse(res_warm["rebuilt"])

    def test_fts5_and_python_bm25_parity_and_mocked_no_fts5(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj, _, ids = self._seed_five_sources(Path(tmp))
            home = self.isolated_home

            fts_res = search_unified_memories(proj, "path containment", include_global=True, home_dir=home, use_fts5=True)
            py_res = search_unified_memories(proj, "path containment", include_global=True, home_dir=home, use_fts5=False)
            self.assertEqual(fts_res["engine"], "sqlite_fts5")
            self.assertEqual(py_res["engine"], "python_bm25")
            self.assertEqual([r["rule_id"] for r in fts_res["rules"]], [r["rule_id"] for r in py_res["rules"]])
            self.assertEqual([g["gist_id"] for g in fts_res["gists"]], [g["gist_id"] for g in py_res["gists"]])
            self.assertEqual([e["id"] for e in fts_res["episodes"]], [e["id"] for e in py_res["episodes"]])

            # Forced sqlite_supports_fts5() == False mock
            with mock.patch("crsi_kit.memory_index.sqlite_supports_fts5", return_value=False):
                sync_no_fts = sync_index(proj, include_global=True, home_dir=home)
                self.assertEqual(sync_no_fts["engine"], "python_bm25")
                mock_res = search_unified_memories(proj, "metric gaming", include_global=True, home_dir=home)
                self.assertEqual(mock_res["engine"], "python_bm25")
                self.assertEqual(mock_res["schema_version"], "3")
                self.assertEqual(mock_res["gists"][0]["gist_id"], ids["g_active"])
                # Candidate/archived rules still excluded in fallback
                empty_q = search_unified_memories(proj, "", include_global=True, home_dir=home)
                self.assertTrue(all(r["status"] == "active" for r in empty_q["rules"]))
                self.assertTrue(all(g["status"] == "active" for g in empty_q["gists"]))

    def test_corrupt_sqlite_v2_auto_heal_and_upgrader_zero_loss(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj, ledger, ids = self._seed_five_sources(Path(tmp))
            home = self.isolated_home
            db = index_path_for(proj)

            before_hashes = {
                "ledger": _sha256_bytes(ledger),
                "rules": _sha256_bytes(rules_path_for(proj)),
                "lessons": _sha256_bytes(global_lessons_path(home)),
                "global_rules": _sha256_bytes(global_rules_path(home)),
                "gists": _sha256_bytes(gists_path(home)),
            }

            # 1. Corrupt random bytes
            db.write_bytes(os.urandom(512))
            healed = search_unified_memories(proj, "symlink escape", include_global=True, home_dir=home)
            self.assertTrue(healed["rebuilt"])
            self.assertEqual(healed["engine"], "sqlite_fts5")
            self.assertEqual(healed["rules"][0]["rule_id"], ids["r_active"])

            # 2. 0-byte truncated SQLite file
            db.write_bytes(b"")
            healed_zero = search_unified_memories(proj, "Goodhart proxy", include_global=True, home_dir=home)
            self.assertTrue(healed_zero["rebuilt"])
            self.assertEqual(healed_zero["gists"][0]["gist_id"], ids["g_active"])

            # 2b. Corrupt FTS5 internal shadow table while meta & table headers look valid -> auto-heals immediately
            con_corrupt = sqlite3.connect(str(db))
            try:
                con_corrupt.execute("DELETE FROM rules_fts_data")
                con_corrupt.commit()
            finally:
                con_corrupt.close()
            healed_shadow = search_unified_memories(proj, "symlink escape", include_global=True, home_dir=home)
            self.assertTrue(healed_shadow["rebuilt"])
            self.assertEqual(healed_shadow["engine"], "sqlite_fts5")
            self.assertEqual(healed_shadow["rules"][0]["rule_id"], ids["r_active"])
            warm_after_shadow = search_unified_memories(proj, "symlink escape", include_global=True, home_dir=home)
            self.assertFalse(warm_after_shadow["rebuilt"])
            self.assertEqual(warm_after_shadow["engine"], "sqlite_fts5")

            # 3. Real legacy schema v2 SQLite database -> auto-upgrades via sync AND upgrade_project
            db.unlink(missing_ok=True)
            con = sqlite3.connect(str(db))
            try:
                con.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
                con.execute("CREATE TABLE memories (rowid INTEGER PRIMARY KEY, entry_id TEXT)")
                con.execute("INSERT INTO meta VALUES ('schema_version', '2')")
                con.execute("INSERT INTO meta VALUES ('fingerprint', 'legacy_v2_fp')")
                con.commit()
            finally:
                con.close()

            up_res = upgrade_project(
                proj,
                home_dir=home,
                controller_dir=self.isolated_controller_dir,
            )
            self.assertTrue(up_res["upgraded"])
            self.assertTrue(up_res["index_rebuilt"])
            self.assertEqual(up_res["index_schema_version"], "3")
            self.assertEqual(up_res["index_counts"]["episodes"], 3)
            self.assertEqual(up_res["index_counts"]["rules"], 6)
            self.assertEqual(up_res["index_counts"]["gists"], 4)

            # Canonical files preserved byte-for-byte (rules, lessons, global_rules, gists)
            self.assertEqual(_sha256_bytes(rules_path_for(proj)), before_hashes["rules"])
            self.assertEqual(_sha256_bytes(global_lessons_path(home)), before_hashes["lessons"])
            self.assertEqual(_sha256_bytes(global_rules_path(home)), before_hashes["global_rules"])
            self.assertEqual(_sha256_bytes(gists_path(home)), before_hashes["gists"])

    def test_hostile_fts5_queries_missing_ledger_and_corrupt_store_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj, ledger, ids = self._seed_five_sources(Path(tmp))
            home = self.isolated_home

            # Hostile FTS5 syntax, SQL injection, NUL bytes, punctuation-only
            hostile_queries = [
                'foo:bar (baz*) OR NOT "unclosed --- [x]',
                "'; DROP TABLE rules; --",
                "symlink\x00guard",
                "---:::\"\"()***",
                "a" * 5000,
            ]
            for hq in hostile_queries:
                res = search_unified_memories(proj, hq, include_global=True, home_dir=home)
                self.assertEqual(res["engine"], "sqlite_fts5")
                self.assertIn("rules", res)
                self.assertIn("gists", res)

            # Verify rules table survived SQL injection attempt
            check = search_unified_memories(proj, "path_containment", include_global=True, home_dir=home)
            self.assertEqual(check["rules"][0]["rule_id"], ids["r_active"])

            # Delete sim_ledger.json while gists.jsonl exists -> returns gists without creating sim_ledger.json
            ledger.unlink()
            self.assertFalse(ledger.exists())
            no_ledger_res = search_unified_memories(proj, "Goodhart proxy", include_global=True, home_dir=home)
            self.assertTrue(no_ledger_res["rebuilt"])
            self.assertFalse(ledger.exists(), "Unified search must NEVER create sim_ledger.json")
            self.assertEqual(no_ledger_res["episodes"], [])
            self.assertEqual(no_ledger_res["gists"][0]["gist_id"], ids["g_active"])

            # Corrupt crsi_rules.jsonl -> surfaces warning without crashing healthy gist search
            rules_path_for(proj).write_text("{corrupt json line\n", encoding="utf-8")
            corrupt_res = search_unified_memories(proj, "Goodhart proxy", include_global=True, home_dir=home)
            self.assertTrue(corrupt_res["rebuilt"])
            self.assertGreaterEqual(len(corrupt_res["warnings"]), 1)
            self.assertTrue(any("crsi_rules.jsonl" in w for w in corrupt_res["warnings"]))
            self.assertEqual(corrupt_res["gists"][0]["gist_id"], ids["g_active"])

    def test_scale_latency_and_concurrent_rebuilds(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            proj = base / "Scale Proj — café"
            proj.mkdir()
            home = self.isolated_home
            ledger = init_ledger(proj, project_name="ScaleProj", stacks=["python"])

            # Seed 100 episodes
            ledger_data = json.loads(ledger.read_text(encoding="utf-8"))
            for i in range(100):
                ledger_data["entries"].append(
                    {
                        "id": f"SIM-{i + 1:04d}",
                        "timestamp": "2026-12-06T12:00:00+08:00",
                        "project": "ScaleProj",
                        "problem_id": f"TASK_{i:03d}",
                        "stack_tags": ["python"],
                        "model": "BenchModel",
                        "context": "bench",
                        "target": f"src/mod_{i}.py",
                        "rationale": f"Episode rationale {i} covering retry lock token_{i}",
                        "predicted_outcome": "Pass",
                        "observed_outcome": "Passed",
                        "baseline_score": 0.5,
                        "candidate_score": 1.0,
                        "score_delta": 0.5,
                        "verdict": "Accepted",
                        "failure_signatures": [],
                        "blocking_failures": [],
                    }
                )
            ledger.write_text(json.dumps(ledger_data), encoding="utf-8")

            # Seed 30 active rules directly in journal format
            rule_lines: list[str] = []
            for i in range(30):
                rid = f"RULE-{i + 1:04d}"
                rule_lines.append(
                    json.dumps(
                        {
                            "event_type": "rule_proposed",
                            "event_id": f"EVT-P{i + 1:04d}",
                            "rule_id": rid,
                            "schema_version": 1,
                            "when": f"Handling workflow scenario rule_scenario_{i}",
                            "action_do": f"Apply guard_pattern_{i} consistently",
                            "action_avoid": f"Avoid anti_pattern_{i}",
                            "because": f"Observed regression on TASK_{i:03d}",
                            "exceptions": [f"Exception carveout_{i}"],
                            "scope": {
                                "stack_tags": ["python"],
                                "concept_tags": [f"concept_bridge_{i}", "reliability"],
                                "path_patterns": [f"src/mod_{i}.py"],
                            },
                            "source_refs": [f"SIM-{i + 1:04d}"],
                            "status": "candidate",
                            "supersedes": None,
                            "evidence": {
                                "supporting_refs": [f"SIM-{i + 1:04d}"],
                                "contradicting_refs": [],
                                "distinct_tasks": 1,
                                "blocking_severity": 0,
                                "max_negative_delta": 0.0,
                            },
                            "proposed_by": "bench",
                            "created_at": "2026-12-06T12:00:00+08:00",
                            "reviewed_at": None,
                            "review_note": "",
                        }
                    )
                )
                rule_lines.append(
                    json.dumps(
                        {
                            "event_type": "rule_approved",
                            "event_id": f"EVT-A{i + 1:04d}",
                            "rule_id": rid,
                            "schema_version": 1,
                            "created_at": "2026-12-06T12:01:00+08:00",
                            "reviewed_at": "2026-12-06T12:01:00+08:00",
                            "review_note": "approved",
                        }
                    )
                )
            rules_path_for(proj).write_text("\n".join(rule_lines) + "\n", encoding="utf-8")

            # Seed 66 gists directly in journal format
            gp = gists_path(home)
            gp.parent.mkdir(parents=True, exist_ok=True)
            gist_lines: list[str] = []
            for i in range(66):
                gist_lines.append(
                    json.dumps(
                        {
                            "event_type": "gist_added",
                            "event_id": f"EVT-G{i + 1:04d}",
                            "gist_id": f"GIST-{i + 1:04d}",
                            "schema_version": 1,
                            "kind": "mental_model",
                            "summary": f"Abstract principle gist_topic_{i} about system resilience and feedback.",
                            "concept_tags": [f"gist_concept_{i}", "systems_thinking"],
                            "open_question": f"Does gist_topic_{i} hold under load?",
                            "epistemic_status": "grounded_note",
                            "revises": None,
                            "recurrence_count": 1 + (i % 4),
                            "last_recalled_at": "2026-12-06T12:00:00+08:00",
                            "created_at": "2026-12-06T12:00:00+08:00",
                            "status": "active",
                            "source_mode": "manual",
                            "reference_url": None,
                            "note": "",
                        }
                    )
                )
            gp.write_text("\n".join(gist_lines) + "\n", encoding="utf-8")

            # Cold rebuild
            cold = search_unified_memories(proj, "guard_pattern_15 gist_topic_42 token_77", include_global=True, home_dir=home)
            self.assertTrue(cold["rebuilt"])
            self.assertEqual(cold["episodes"][0]["id"], "SIM-0078")
            self.assertEqual(cold["rules"][0]["rule_id"], "RULE-0016")
            self.assertEqual(cold["gists"][0]["gist_id"], "GIST-0043")

            # Measure 25 warm queries -> p95 must be < 50 ms
            latencies_ms: list[float] = []
            for idx in range(25):
                t0 = time.perf_counter()
                w = search_unified_memories(
                    proj,
                    f"guard_pattern_{idx % 30} gist_topic_{idx % 66} token_{idx % 100}",
                    include_global=True,
                    home_dir=home,
                )
                latencies_ms.append((time.perf_counter() - t0) * 1000.0)
                self.assertFalse(w["rebuilt"])
            latencies_ms.sort()
            p95 = latencies_ms[int(len(latencies_ms) * 0.95) - 1]
            self.assertLess(p95, 50.0, f"Warm unified query p95 too slow: {p95:.2f} ms")

            # Concurrent read + forced rebuild stress test
            def _worker(i: int) -> bool:
                if i % 3 == 0:
                    sync_index(proj, include_global=True, home_dir=home, force=True)
                out = search_unified_memories(proj, "guard_pattern_15 gist_topic_42", include_global=True, home_dir=home)
                return bool(out["rules"]) and bool(out["gists"])

            with ThreadPoolExecutor(max_workers=6) as pool:
                results = list(pool.map(_worker, range(12)))
            self.assertTrue(all(results))


if __name__ == "__main__":
    unittest.main()
