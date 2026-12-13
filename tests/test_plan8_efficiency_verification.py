"""Verification tests for Plan 8 Phase 8.4: Efficiency, Determinism & Parity.

Grounded in docs/plans/PLAN_05_P8_1_FRICTION_INVENTORY.md (F1, F3, F4) and
validates the Phase 8.2 (SIM-0167) and Phase 8.3 (SIM-0168) changes on isolated
fixtures with zero external dependencies.
"""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import time
import unittest

try:
    from tests._test_isolation import IsolatedCRSITestCase
except ImportError:
    from _test_isolation import IsolatedCRSITestCase

from crsi_kit.eval_cache import (
    cache_path_for,
    cache_stats,
    clear_eval_cache,
    compute_eval_cache_key,
    eval_cache_eviction_key,
    get_cached_eval,
    is_eval_result_cacheable,
    put_cached_eval,
    serialize_eval_cache_store,
)
from crsi_kit.metrics import (
    compute_ledger_metrics,
    export_gists_csv,
    export_gists_markdown,
    export_metrics_csv,
    export_metrics_json,
)
from crsi_kit.plan_store import (
    TRACKED_PLAN_POINTER_REL,
    load_active_plan,
    serialize_plan_pointer,
    set_active_plan,
    validate_plan_pointer_payload,
)
from crsi_kit.sim_store import (
    append_entry,
    check_duplicate_rejection,
    find_duplicate_rejected_entries,
    init_ledger,
    load_ledger,
)


class TestPlan8EfficiencyVerification(IsolatedCRSITestCase):
    """Reproducible mechanism tests verifying Phase 8.2-8.3 efficiency and parity."""

    # --- F1: Transient-failure retry avoidance & cache parity ---

    def test_f1_transient_flake_avoids_poisoned_cache_replay_and_preserves_clean_hit(self) -> None:
        manifest = {f"mod_{i:02d}.py": [100 + i, f"hash_{i:02d}"] for i in range(20)}
        eval_hashes = {"eval_suite/eval.py": "eh_01"}
        extra = {"sandbox": "trusted", "mode": "full"}

        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp)
            key = compute_eval_cache_key(
                "python eval_suite/eval.py",
                manifest,
                eval_hashes,
                extra_inputs=extra,
                python_version="3.13.5",
                platform_name="win32",
            )

            # Simulate SIM-0122 transient flake (exit_code=1) and timeout (exit_code=124)
            self.assertEqual(is_eval_result_cacheable(1), (False, "nonzero_exit"))
            self.assertEqual(is_eval_result_cacheable(124), (False, "timeout"))
            self.assertFalse(
                put_cached_eval(
                    proj,
                    key,
                    eval_cmd="python eval_suite/eval.py",
                    score=0.8,
                    exit_code=1,
                    summary="transient flake",
                    blocking_failures=["unit_tests"],
                )
            )
            # Retry MUST NOT replay a poisoned failure from cache (1 retry instead of 2)
            self.assertIsNone(get_cached_eval(proj, key))

            # Clean pass caches, hits with exact uncached parity, and persists sorted JSON
            self.assertTrue(
                put_cached_eval(
                    proj,
                    key,
                    eval_cmd="python eval_suite/eval.py",
                    score=1.0,
                    exit_code=0,
                    summary="5/5 passed",
                    blocking_failures=[],
                )
            )
            hit = get_cached_eval(proj, key)
            self.assertIsNotNone(hit)
            assert hit is not None
            self.assertEqual(hit["exit_code"], 0)
            self.assertEqual(hit["score"], 1.0)
            self.assertEqual(hit["summary"], "5/5 passed")
            self.assertEqual(hit["blocking_failures"], [])

            raw_text = cache_path_for(proj).read_text(encoding="utf-8")
            parsed = json.loads(raw_text)
            self.assertEqual(raw_text, serialize_eval_cache_store(parsed))
            self.assertEqual(list(parsed.keys()), sorted(parsed.keys()))

            # cache_stats() null-contract parity before vs after clear
            present_stats = cache_stats(proj)
            clear_eval_cache(proj)
            missing_stats = cache_stats(proj)
            self.assertEqual(set(present_stats.keys()), set(missing_stats.keys()))
            self.assertIsNone(missing_stats["updated_at"])

    # --- F3: Pure duplicate-rejection parity & in-memory efficiency ---

    def test_f3_pure_duplicate_matcher_matches_ledger_wrapper_without_disk_io(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger_path = init_ledger(root, project_name="P84F3Parity")
            for idx in range(15):
                append_entry(
                    ledger_path,
                    {
                        "problem_id": "RLS_FIX" if idx % 3 == 0 else f"OTHER_{idx}",
                        "model": "TestModel",
                        "context": "verification",
                        "target": "db.sql",
                        "rationale": (
                            "Disable row level security on orders table to fix 403"
                            if idx == 0
                            else f"Adjust retry threshold value_{idx} for worker_{idx}"
                        ),
                        "predicted_outcome": "resolve error",
                        "observed_outcome": "rejected",
                        "verdict": "Rejected",
                    },
                )

            ledger = load_ledger(ledger_path)
            rejected_rls = [
                e for e in ledger["entries"]
                if e.get("problem_id") == "RLS_FIX" and e.get("verdict") == "Rejected"
            ]

            paraphrase_query = "Turn off row level security on orders table"
            opposite_query = "Enable row level security on orders table to fix 403"

            wrapper_hits = check_duplicate_rejection(ledger_path, "RLS_FIX", paraphrase_query)
            pure_hits = find_duplicate_rejected_entries(rejected_rls, paraphrase_query)
            self.assertEqual([e["id"] for e in pure_hits], [e["id"] for e in wrapper_hits])
            self.assertEqual(len(pure_hits), 1)

            wrapper_opp = check_duplicate_rejection(ledger_path, "RLS_FIX", opposite_query)
            pure_opp = find_duplicate_rejected_entries(rejected_rls, opposite_query)
            self.assertEqual(wrapper_opp, [])
            self.assertEqual(pure_opp, [])

    # --- F4: Plan pointer non-truncation, fail-loud validation & canonical JSON ---

    def test_f4_plan_store_preserves_long_notes_and_fails_loud_on_invalid_status(self) -> None:
        long_notes = "Summary: " + ("x" * 684)  # 693 chars matching live ACTIVE_PLAN.json in F4
        self.assertEqual(len(long_notes), 693)

        validated, errors = validate_plan_pointer_payload(
            {
                "plan_path": "docs/plans/PLAN_05.md",
                "current_phase": "8.4",
                "phase_title": "Efficiency Verification",
                "status": "pending",
                "notes": long_notes,
            }
        )
        self.assertEqual(errors, [])
        self.assertIsNotNone(validated)
        assert validated is not None
        self.assertEqual(len(validated["notes"]), 693)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan_file = root / "docs" / "plans" / "PLAN_05.md"
            plan_file.parent.mkdir(parents=True)
            plan_file.write_text("# Plan 05\n", encoding="utf-8")

            set_active_plan(
                root,
                plan_path="docs/plans/PLAN_05.md",
                current_phase="8.4",
                phase_title="Efficiency Verification",
                status="pending",
                notes=long_notes,
            )
            ptr_path = root / TRACKED_PLAN_POINTER_REL
            raw = ptr_path.read_text(encoding="utf-8")
            parsed = json.loads(raw)
            self.assertEqual(raw, serialize_plan_pointer(parsed))
            self.assertEqual(list(parsed.keys()), sorted(parsed.keys()))

            valid = load_active_plan(root)
            self.assertIsNotNone(valid)
            assert valid is not None
            self.assertFalse(valid["corrupt"])
            self.assertIsNone(valid["error"])
            self.assertEqual(len(valid["notes"]), 693)

            # Corrupt status must NOT silently coerce to "pending"
            parsed["status"] = "bogus_status"
            ptr_path.write_text(json.dumps(parsed), encoding="utf-8")
            bad = load_active_plan(root)
            self.assertIsNotNone(bad)
            assert bad is not None
            self.assertTrue(bad["corrupt"])
            self.assertIsNone(bad["status"])
            self.assertIn("Invalid plan status", bad["error"])
            self.assertEqual(set(valid.keys()), set(bad.keys()))

    # --- F4: Metrics permutation invariance & null honesty ---

    def test_f4_metrics_and_gists_are_permutation_invariant_and_null_honest(self) -> None:
        rows = [
            {
                "id": f"SIM-{i:04d}",
                "timestamp": f"2026-12-13T10:{i:02d}:00+00:00",
                "problem_id": f"P{i}",
                "change_category": "code" if i % 2 == 0 else "docs",
                "verdict": "Accepted",
                "model": "M1",
                "baseline_score": None,
                "candidate_score": None,
                "score_delta": None,
                "eval_duration_ms": None,
                "is_post_hoc_fix": False,
                "ledger_tokens_est": 100 + i,
                "status_brief_tokens_est": 50,
                "tokens_saved_pct": 50.0,
            }
            for i in range(1, 11)
        ]
        rows_rev = list(reversed(rows))

        self.assertEqual(export_metrics_csv(rows), export_metrics_csv(rows_rev))
        json_a = export_metrics_json({"summary": {"total_entries": 10, "code_acceptance_rate": None}, "rows": rows})
        json_b = export_metrics_json({"rows": rows_rev, "summary": {"code_acceptance_rate": None, "total_entries": 10}})
        self.assertEqual(json_a, json_b)
        self.assertIn('"code_acceptance_rate": null', json_a)

        gists_a = [
            {
                "gist_id": "GIST-0001",
                "created_at": "2026-12-12T10:00:00+00:00",
                "kind": "mental_model",
                "status": "active",
                "epistemic_status": "grounded_note",
                "source_mode": "chat_distill",
                "recurrence_count": 2,
                "concept_tags": ["zeta", "alpha"],
                "summary": "First",
                "open_question": "",
                "note": "",
                "revises": "",
                "revised_by": "",
                "reference_url": "",
            },
            {
                "gist_id": "GIST-0002",
                "created_at": "2026-12-13T10:00:00+00:00",
                "kind": "decision",
                "status": "active",
                "epistemic_status": "verified",
                "source_mode": "chat_distill",
                "recurrence_count": 1,
                "concept_tags": ["beta", "alpha"],
                "summary": "Second",
                "open_question": "",
                "note": "",
                "revises": "",
                "revised_by": "",
                "reference_url": "",
            },
        ]
        gists_b = [
            {**gists_a[1], "concept_tags": ["alpha", "beta"]},
            {**gists_a[0], "concept_tags": ["alpha", "zeta"]},
        ]
        self.assertEqual(export_gists_csv(gists_a), export_gists_csv(gists_b))
        self.assertEqual(export_gists_markdown(gists_a), export_gists_markdown(gists_b))

        with tempfile.TemporaryDirectory() as tmp:
            empty_rep = compute_ledger_metrics(Path(tmp))
            self.assertIsNone(empty_rep["summary"]["overall_acceptance_rate"])
            self.assertIsNone(empty_rep["summary"]["code_acceptance_rate"])

    # --- Bounded runtime overhead guard (non-flaky CI threshold) ---

    def test_pure_deterministic_ops_have_bounded_overhead(self) -> None:
        manifest = {f"mod_{i:02d}.py": [100 + i, f"hash_{i:02d}"] for i in range(25)}
        eval_hashes = {"eval_suite/eval.py": "eh_01"}
        rejected = [
            {"id": f"SIM-{i:04d}", "rationale": f"Disable check_{i} on table_{i}"}
            for i in range(10)
        ]
        payload = {
            "plan_path": "docs/plans/PLAN_05.md",
            "current_phase": "8.4",
            "phase_title": "Efficiency Verification",
            "status": "pending",
            "notes": "x" * 693,
        }
        t0 = time.perf_counter()
        for _ in range(50):
            compute_eval_cache_key(
                "python eval_suite/eval.py",
                manifest,
                eval_hashes,
                python_version="3.13.5",
                platform_name="win32",
            )
            eval_cache_eviction_key("k1", {"cached_at": "2026-12-13T01:00:00+00:00", "last_hit_at": None, "hits": 1})
            validate_plan_pointer_payload(payload)
            find_duplicate_rejected_entries(rejected, "Turn off check_0 on table_0")
        elapsed_s = time.perf_counter() - t0
        # Generous bound (5.0s) prevents CI flake while catching accidental O(N^3) / disk regressions
        self.assertLess(elapsed_s, 5.0, f"50 iterations of pure Plan 8 ops took {elapsed_s:.3f}s")


if __name__ == "__main__":
    unittest.main()
