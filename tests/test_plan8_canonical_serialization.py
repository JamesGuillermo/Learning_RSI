"""Golden tests for Plan 8 Phase 8.3: canonical serialization, stable ordering, and null/error contracts."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

try:
    from tests._test_isolation import IsolatedCRSITestCase
except ImportError:
    from _test_isolation import IsolatedCRSITestCase

from crsi_kit.eval_cache import (
    EVAL_CACHE_SCHEMA_VERSION,
    cache_path_for,
    cache_stats,
    eval_cache_eviction_key,
    put_cached_eval,
    serialize_eval_cache_store,
)
from crsi_kit.metrics import (
    compute_ledger_metrics,
    export_gists_csv,
    export_gists_markdown,
    export_metrics_csv,
    export_metrics_json,
    gist_sort_key,
    metrics_row_sort_key,
)
from crsi_kit.plan_store import (
    TRACKED_PLAN_POINTER_REL,
    clear_active_plan,
    load_active_plan,
    serialize_plan_pointer,
    set_active_plan,
)


class TestPlan8CanonicalSerialization(IsolatedCRSITestCase):
    # --- eval_cache.py ---

    def test_eval_cache_canonical_json_golden_and_disk_format(self) -> None:
        store_a = {
            "updated_at": "2026-12-13T10:00:00+00:00",
            "schema_version": EVAL_CACHE_SCHEMA_VERSION,
            "entries": {
                "k_b": {"score": 1.0, "exit_code": 0, "hits": 2},
                "k_a": {"hits": 0, "exit_code": 0, "score": 0.5},
            },
        }
        store_b = {
            "entries": {
                "k_a": {"score": 0.5, "hits": 0, "exit_code": 0},
                "k_b": {"hits": 2, "score": 1.0, "exit_code": 0},
            },
            "schema_version": EVAL_CACHE_SCHEMA_VERSION,
            "updated_at": "2026-12-13T10:00:00+00:00",
        }
        expected = (
            "{\n"
            '  "entries": {\n'
            '    "k_a": {\n'
            '      "exit_code": 0,\n'
            '      "hits": 0,\n'
            '      "score": 0.5\n'
            "    },\n"
            '    "k_b": {\n'
            '      "exit_code": 0,\n'
            '      "hits": 2,\n'
            '      "score": 1.0\n'
            "    }\n"
            "  },\n"
            f'  "schema_version": "{EVAL_CACHE_SCHEMA_VERSION}",\n'
            '  "updated_at": "2026-12-13T10:00:00+00:00"\n'
            "}\n"
        )
        self.assertEqual(serialize_eval_cache_store(store_a), expected)
        self.assertEqual(serialize_eval_cache_store(store_b), expected)

        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp)
            self.assertTrue(
                put_cached_eval(
                    proj,
                    "k_z",
                    eval_cmd="python eval.py",
                    score=1.0,
                    exit_code=0,
                    summary="ok",
                )
            )
            self.assertTrue(
                put_cached_eval(
                    proj,
                    "k_a",
                    eval_cmd="python eval.py",
                    score=1.0,
                    exit_code=0,
                    summary="ok",
                )
            )
            raw_text = cache_path_for(proj).read_text(encoding="utf-8")
            parsed = json.loads(raw_text)
            self.assertEqual(raw_text, serialize_eval_cache_store(parsed))
            self.assertEqual(list(parsed.keys()), ["entries", "schema_version", "updated_at"])
            self.assertEqual(list(parsed["entries"].keys()), ["k_a", "k_z"])

    def test_eval_cache_deterministic_lru_eviction_survives_sorted_disk_roundtrip(self) -> None:
        # Pure key ordering check: oldest last_used first, then fewest hits, then lexicographic key
        self.assertLess(
            eval_cache_eviction_key("z_old", {"cached_at": "2026-12-13T01:00:00+00:00", "last_hit_at": None, "hits": 5}),
            eval_cache_eviction_key("a_new", {"cached_at": "2026-12-13T02:00:00+00:00", "last_hit_at": None, "hits": 0}),
        )
        self.assertLess(
            eval_cache_eviction_key("b_low", {"cached_at": "2026-12-13T02:00:00+00:00", "last_hit_at": None, "hits": 0}),
            eval_cache_eviction_key("a_high", {"cached_at": "2026-12-13T02:00:00+00:00", "last_hit_at": None, "hits": 3}),
        )

        # Disk roundtrip: 'a_recent' sorts alphabetically BEFORE 'z_oldest', yet 'z_oldest' MUST be evicted!
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp)
            seed_store = {
                "schema_version": EVAL_CACHE_SCHEMA_VERSION,
                "updated_at": "2026-12-13T02:00:00+00:00",
                "entries": {
                    "a_recent": {
                        "eval_cmd": "python eval.py",
                        "score": 1.0,
                        "exit_code": 0,
                        "summary": "recent",
                        "stdout": "",
                        "stderr": "",
                        "blocking_failures": [],
                        "failure_signatures": [],
                        "duration_ms": 10,
                        "cached_at": "2026-12-13T02:00:00+00:00",
                        "last_hit_at": "2026-12-13T03:00:00+00:00",
                        "hits": 2,
                    },
                    "z_oldest": {
                        "eval_cmd": "python eval.py",
                        "score": 1.0,
                        "exit_code": 0,
                        "summary": "oldest",
                        "stdout": "",
                        "stderr": "",
                        "blocking_failures": [],
                        "failure_signatures": [],
                        "duration_ms": 10,
                        "cached_at": "2026-12-13T01:00:00+00:00",
                        "last_hit_at": None,
                        "hits": 0,
                    },
                },
            }
            cache_path_for(proj).write_text(serialize_eval_cache_store(seed_store), encoding="utf-8")

            self.assertTrue(
                put_cached_eval(
                    proj,
                    "m_newest",
                    eval_cmd="python eval.py",
                    score=1.0,
                    exit_code=0,
                    summary="newest",
                    max_entries=2,
                )
            )
            after = json.loads(cache_path_for(proj).read_text(encoding="utf-8"))
            self.assertEqual(sorted(after["entries"].keys()), ["a_recent", "m_newest"])
            self.assertNotIn("z_oldest", after["entries"])

    def test_eval_cache_stats_null_contract_parity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp)
            missing = cache_stats(proj)
            self.assertFalse(missing["exists"])
            self.assertIn("updated_at", missing)
            self.assertIsNone(missing["updated_at"])

            put_cached_eval(proj, "k1", eval_cmd="python eval.py", score=1.0, exit_code=0, summary="ok")
            present = cache_stats(proj)
            self.assertTrue(present["exists"])
            self.assertEqual(set(missing.keys()), set(present.keys()))
            self.assertIsInstance(present["updated_at"], str)

    # --- plan_store.py ---

    def test_plan_store_canonical_json_golden_and_null_error_contract(self) -> None:
        payload_a = {
            "updated_at": "2026-12-13T12:00:00+08:00",
            "status": "pending",
            "schema_version": "1",
            "plan_path": "docs/plans/PLAN_05.md",
            "phase_title": "Canonical Serialization",
            "notes": "Golden test",
            "current_phase": "8.3",
        }
        payload_b = {k: payload_a[k] for k in reversed(list(payload_a.keys()))}
        expected = (
            "{\n"
            '  "current_phase": "8.3",\n'
            '  "notes": "Golden test",\n'
            '  "phase_title": "Canonical Serialization",\n'
            '  "plan_path": "docs/plans/PLAN_05.md",\n'
            '  "schema_version": "1",\n'
            '  "status": "pending",\n'
            '  "updated_at": "2026-12-13T12:00:00+08:00"\n'
            "}\n"
        )
        self.assertEqual(serialize_plan_pointer(payload_a), expected)
        self.assertEqual(serialize_plan_pointer(payload_b), expected)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan_file = root / "docs" / "plans" / "PLAN_05.md"
            plan_file.parent.mkdir(parents=True)
            plan_file.write_text("# Plan 05\n", encoding="utf-8")

            set_active_plan(
                root,
                plan_path="docs/plans/PLAN_05.md",
                current_phase="8.3",
                phase_title="Canonical Serialization",
                status="pending",
                notes="Golden test",
            )
            pointer_path = root / TRACKED_PLAN_POINTER_REL
            raw_text = pointer_path.read_text(encoding="utf-8")
            parsed = json.loads(raw_text)
            self.assertEqual(raw_text, serialize_plan_pointer(parsed))
            self.assertEqual(
                list(parsed.keys()),
                ["current_phase", "notes", "phase_title", "plan_path", "schema_version", "status", "updated_at"],
            )

            valid = load_active_plan(root)
            self.assertIsNotNone(valid)
            assert valid is not None
            self.assertFalse(valid["corrupt"])
            self.assertIsNone(valid["error"])

            # Corrupt pointer must expose the exact same key set with null payload fields
            pointer_path.write_text("{not valid json", encoding="utf-8")
            corrupt = load_active_plan(root)
            self.assertIsNotNone(corrupt)
            assert corrupt is not None
            self.assertTrue(corrupt["corrupt"])
            self.assertEqual(set(valid.keys()), set(corrupt.keys()))
            self.assertIsInstance(corrupt["error"], str)
            self.assertTrue(corrupt["error"])
            self.assertFalse(corrupt["plan_exists"])
            for null_key in (
                "schema_version",
                "plan_path",
                "current_phase",
                "phase_title",
                "status",
                "notes",
                "updated_at",
            ):
                self.assertIsNone(corrupt[null_key])

            # clear_active_plan returns canonically sorted paths
            set_active_plan(root, plan_path="docs/plans/PLAN_05.md", current_phase="8.3", local=True)
            cleared = clear_active_plan(root, both=True)
            self.assertEqual(cleared["cleared"], sorted(cleared["cleared"]))
            self.assertEqual(
                cleared["cleared"],
                [".crsi_local/active_plan.json", "docs/plans/ACTIVE_PLAN.json"],
            )

    # --- metrics.py ---

    def test_metrics_sort_keys_and_golden_permutation_invariance(self) -> None:
        # Numeric SIM ID ordering handles >9999 cleanly
        self.assertLess(
            metrics_row_sort_key({"timestamp": "2026-12-13T10:00:00+00:00", "id": "SIM-0002"}),
            metrics_row_sort_key({"timestamp": "2026-12-13T10:00:00+00:00", "id": "SIM-0010"}),
        )
        self.assertLess(
            metrics_row_sort_key({"timestamp": "2026-12-13T10:00:00+00:00", "id": "SIM-9999"}),
            metrics_row_sort_key({"timestamp": "2026-12-13T10:00:00+00:00", "id": "SIM-10000"}),
        )
        self.assertLess(
            gist_sort_key({"created_at": "2026-12-12T00:00:00+00:00", "gist_id": "GIST-0002"}),
            gist_sort_key({"created_at": "2026-12-13T00:00:00+00:00", "gist_id": "GIST-0001"}),
        )

        row1 = {
            "id": "SIM-0001",
            "timestamp": "2026-12-13T10:00:00+00:00",
            "problem_id": "P1",
            "change_category": "code",
            "verdict": "Accepted",
            "model": "M1",
            "baseline_score": 0.5,
            "candidate_score": 1.0,
            "score_delta": 0.5,
            "eval_duration_ms": 120,
            "is_post_hoc_fix": False,
            "ledger_tokens_est": 100,
            "status_brief_tokens_est": 50,
            "tokens_saved_pct": 50.0,
        }
        row2 = {
            "id": "SIM-0002",
            "timestamp": "2026-12-13T10:00:00+00:00",
            "problem_id": "P2",
            "change_category": "docs",
            "verdict": "Accepted",
            "model": "M1",
            "baseline_score": None,
            "candidate_score": None,
            "score_delta": None,
            "eval_duration_ms": None,
            "is_post_hoc_fix": False,
            "ledger_tokens_est": 200,
            "status_brief_tokens_est": 50,
            "tokens_saved_pct": 75.0,
        }
        # Shuffled row order produces byte-identical CSV & canonical JSON
        csv_a = export_metrics_csv([row1, row2])
        csv_b = export_metrics_csv([row2, row1])
        self.assertEqual(csv_a, csv_b)
        lines = csv_a.splitlines()
        self.assertTrue(lines[1].startswith("SIM-0001,"))
        self.assertTrue(lines[2].startswith("SIM-0002,"))

        rep_a = {"summary": {"total_entries": 2, "code_acceptance_rate": None}, "rows": [row1, row2]}
        rep_b = {"rows": [row2, row1], "summary": {"code_acceptance_rate": None, "total_entries": 2}}
        json_a = export_metrics_json(rep_a)
        json_b = export_metrics_json(rep_b)
        self.assertEqual(json_a, json_b)
        self.assertIn('"code_acceptance_rate": null', json_a)
        self.assertEqual(
            [r["id"] for r in json.loads(json_a)["rows"]],
            ["SIM-0001", "SIM-0002"],
        )

        # Shuffled gists and shuffled concept_tags produce byte-identical CSV and Markdown
        g1 = {
            "gist_id": "GIST-0001",
            "created_at": "2026-12-12T10:00:00+00:00",
            "kind": "mental_model",
            "status": "active",
            "epistemic_status": "grounded_note",
            "source_mode": "chat_distill",
            "recurrence_count": 2,
            "concept_tags": ["zeta", "alpha"],
            "summary": "First gist",
            "open_question": "",
            "note": "",
            "revises": "",
            "revised_by": "",
            "reference_url": "",
        }
        g2 = {
            "gist_id": "GIST-0002",
            "created_at": "2026-12-13T10:00:00+00:00",
            "kind": "decision",
            "status": "active",
            "epistemic_status": "verified",
            "source_mode": "chat_distill",
            "recurrence_count": 1,
            "concept_tags": ["beta", "alpha"],
            "summary": "Second gist",
            "open_question": "Next?",
            "note": "",
            "revises": "",
            "revised_by": "",
            "reference_url": "",
        }
        g1_shuf = {**g1, "concept_tags": ["alpha", "zeta"]}
        g2_shuf = {**g2, "concept_tags": ["alpha", "beta"]}

        self.assertEqual(export_gists_csv([g2, g1]), export_gists_csv([g1_shuf, g2_shuf]))
        self.assertEqual(export_gists_markdown([g2, g1]), export_gists_markdown([g1_shuf, g2_shuf]))
        md_out = export_gists_markdown([g2, g1])
        self.assertLess(md_out.index("GIST-0001"), md_out.index("GIST-0002"))
        self.assertIn("alpha, zeta", md_out)
        self.assertIn("alpha, beta", md_out)

    def test_compute_ledger_metrics_empty_null_contract_and_key_order_invariance(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            empty_proj = Path(tmp) / "empty"
            empty_proj.mkdir()
            empty_rep = compute_ledger_metrics(empty_proj)
            s = empty_rep["summary"]
            self.assertIsNone(s["overall_acceptance_rate"])
            self.assertIsNone(s["code_acceptance_rate"])
            self.assertIsNone(s["docs_acceptance_rate"])
            for bucket in s["by_category"].values():
                self.assertIsNone(bucket["acceptance_rate"])

            # Entry key order invariance for ledger_tokens_est
            proj_a = Path(tmp) / "proj_a"
            proj_b = Path(tmp) / "proj_b"
            proj_a.mkdir()
            proj_b.mkdir()
            entry_a = {
                "id": "SIM-0001",
                "timestamp": "2026-12-13T10:00:00+00:00",
                "problem_id": "P1",
                "target": "crsi_kit/metrics.py",
                "verdict": "Accepted",
                "model": "M1",
            }
            entry_b = {k: entry_a[k] for k in reversed(list(entry_a.keys()))}
            (proj_a / "sim_ledger.json").write_text(
                json.dumps({"schema_version": "1.2", "entries": [entry_a]}),
                encoding="utf-8",
            )
            (proj_b / "sim_ledger.json").write_text(
                json.dumps({"schema_version": "1.2", "entries": [entry_b]}),
                encoding="utf-8",
            )
            rep_a = compute_ledger_metrics(proj_a)
            rep_b = compute_ledger_metrics(proj_b)
            self.assertEqual(rep_a["rows"][0]["ledger_tokens_est"], rep_b["rows"][0]["ledger_tokens_est"])
            self.assertIsNone(rep_a["rows"][0]["baseline_score"])
            self.assertIsNone(rep_a["rows"][0]["eval_duration_ms"])


if __name__ == "__main__":
    unittest.main()
