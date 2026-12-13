"""Unit tests for Plan 8 Phase 8.2 pure deterministic operations & compatibility wrappers."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

try:
    from tests._test_isolation import IsolatedCRSITestCase
except ImportError:
    from _test_isolation import IsolatedCRSITestCase

from crsi_kit.eval_cache import (
    build_eval_cache_key_payload,
    compute_eval_cache_key,
    get_cached_eval,
    is_eval_result_cacheable,
    put_cached_eval,
)
from crsi_kit.plan_store import (
    PLAN_NOTES_MAX_CHARS,
    TRACKED_PLAN_POINTER_REL,
    load_active_plan,
    set_active_plan,
    validate_plan_pointer_payload,
)
from crsi_kit.sim_store import (
    append_entry,
    check_duplicate_rejection,
    find_duplicate_rejected_entries,
    init_ledger,
)


class TestPlan8PureDeterministicOps(IsolatedCRSITestCase):
    # --- F1: eval_cache pure cacheability guard & injectable-runtime key builder ---

    def test_eval_result_cacheability_guard_rejects_timeouts_and_nonzero_exits(self) -> None:
        self.assertEqual(is_eval_result_cacheable(0), (True, "ok"))
        self.assertEqual(is_eval_result_cacheable(0, blocking_failures=[]), (True, "ok"))
        self.assertEqual(is_eval_result_cacheable(124), (False, "timeout"))
        self.assertEqual(is_eval_result_cacheable(1), (False, "nonzero_exit"))
        self.assertEqual(is_eval_result_cacheable(2), (False, "nonzero_exit"))
        # Opt-in strict mode rejects blocking_failures even when exit_code == 0
        self.assertEqual(
            is_eval_result_cacheable(0, blocking_failures=["unit_tests"], allow_blocking_failures=False),
            (False, "blocking_failures"),
        )
        # Default preserves backward compatibility for deterministic exit_code=0 results
        self.assertEqual(
            is_eval_result_cacheable(0, blocking_failures=["evaluator_contract_violation"]),
            (True, "ok"),
        )

    def test_put_cached_eval_refuses_transient_nonzero_failures_but_caches_clean_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp)
            # Nonzero exit (e.g., SIM-0122 transient flake) must NOT poison the cache
            self.assertFalse(
                put_cached_eval(
                    proj,
                    "k_fail",
                    eval_cmd="python eval_suite/eval.py",
                    score=0.8,
                    exit_code=1,
                    summary="transient flake",
                )
            )
            self.assertIsNone(get_cached_eval(proj, "k_fail"))

            # Timeout (exit_code=124) must NOT poison the cache
            self.assertFalse(
                put_cached_eval(
                    proj,
                    "k_timeout",
                    eval_cmd="python eval_suite/eval.py",
                    score=0.0,
                    exit_code=124,
                    summary="timeout",
                )
            )
            self.assertIsNone(get_cached_eval(proj, "k_timeout"))

            # Clean passing run (exit_code=0) caches and hits
            self.assertTrue(
                put_cached_eval(
                    proj,
                    "k_pass",
                    eval_cmd="python eval_suite/eval.py",
                    score=1.0,
                    exit_code=0,
                    summary="5/5 passed",
                )
            )
            hit = get_cached_eval(proj, "k_pass")
            self.assertIsNotNone(hit)
            assert hit is not None
            self.assertEqual(hit["exit_code"], 0)
            self.assertEqual(hit["score"], 1.0)

    def test_eval_cache_key_injectable_runtime_and_default_parity(self) -> None:
        manifest = {"b.py": [2, "h2"], "a.py": [1, "h1"]}
        eval_hashes = {"eval.py": "eh1"}
        extra = {"z": 1, "a": 2}

        payload_a = build_eval_cache_key_payload(
            "  python eval.py  ",
            manifest,
            eval_hashes,
            extra_inputs=extra,
            python_version="3.11.9",
            platform_name="linux",
        )
        self.assertEqual(payload_a["eval_cmd"], "python eval.py")
        self.assertEqual(payload_a["runtime"], {"python": "3.11.9", "platform": "linux"})
        self.assertEqual([k for k, _ in payload_a["manifest"]], ["a.py", "b.py"])
        self.assertEqual([k for k, _ in payload_a["extra_inputs"]], ["a", "z"])

        key_linux = compute_eval_cache_key(
            "python eval.py",
            manifest,
            eval_hashes,
            extra_inputs=extra,
            python_version="3.11.9",
            platform_name="linux",
        )
        key_win = compute_eval_cache_key(
            "python eval.py",
            manifest,
            eval_hashes,
            extra_inputs=extra,
            python_version="3.11.9",
            platform_name="win32",
        )
        self.assertNotEqual(key_linux, key_win)

        # Default wrapper matches explicit current runtime injection
        cur_py = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
        key_default = compute_eval_cache_key("python eval.py", manifest, eval_hashes, extra_inputs=extra)
        key_explicit = compute_eval_cache_key(
            "python eval.py",
            manifest,
            eval_hashes,
            extra_inputs=extra,
            python_version=cur_py,
            platform_name=sys.platform,
        )
        self.assertEqual(key_default, key_explicit)

    # --- F4: plan_store pure validation & non-coercing status / long notes ---

    def test_validate_plan_pointer_payload_rejects_invalid_status_and_preserves_long_notes(self) -> None:
        long_notes = "N" * 700
        validated, errors = validate_plan_pointer_payload(
            {
                "plan_path": "docs/plans/PLAN_05.md",
                "current_phase": "8.2",
                "phase_title": "Extract Pure Ops",
                "status": "in_progress",
                "notes": long_notes,
            }
        )
        self.assertEqual(errors, [])
        self.assertIsNotNone(validated)
        assert validated is not None
        self.assertEqual(len(validated["notes"]), 700)
        self.assertGreaterEqual(PLAN_NOTES_MAX_CHARS, 700)

        # Invalid status MUST NOT be silently coerced to "pending"
        bad_val, bad_errs = validate_plan_pointer_payload(
            {
                "plan_path": "docs/plans/PLAN_05.md",
                "current_phase": "8.2",
                "status": "not_a_real_status",
            }
        )
        self.assertIsNone(bad_val)
        self.assertTrue(any("Invalid plan status" in e for e in bad_errs))

        # Non-dict and path traversal rejected cleanly
        non_dict_val, non_dict_errs = validate_plan_pointer_payload(["not", "a", "dict"])
        self.assertIsNone(non_dict_val)
        self.assertTrue(non_dict_errs)

        trav_val, trav_errs = validate_plan_pointer_payload(
            {"plan_path": "../escape.md", "current_phase": "1.0"}
        )
        self.assertIsNone(trav_val)
        self.assertTrue(any("parent traversal" in e for e in trav_errs))

    def test_load_active_plan_surfaces_invalid_status_as_corrupt_and_roundtrips_long_notes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan_file = root / "docs" / "plans" / "PLAN.md"
            plan_file.parent.mkdir(parents=True)
            plan_file.write_text("# Plan\n", encoding="utf-8")

            long_notes = "Telemetry summary: " + ("x" * 680)
            set_active_plan(
                root,
                plan_path="docs/plans/PLAN.md",
                current_phase="8.2",
                phase_title="Pure Ops",
                status="pending",
                notes=long_notes,
            )
            loaded = load_active_plan(root)
            self.assertIsNotNone(loaded)
            assert loaded is not None
            self.assertFalse(loaded["corrupt"])
            self.assertEqual(loaded["notes"], long_notes)

            # Corrupt status on disk must report corrupt=True instead of silently coercing to pending
            pointer_path = root / TRACKED_PLAN_POINTER_REL
            raw = json.loads(pointer_path.read_text(encoding="utf-8"))
            raw["status"] = "bogus_status"
            pointer_path.write_text(json.dumps(raw), encoding="utf-8")

            corrupt = load_active_plan(root)
            self.assertIsNotNone(corrupt)
            assert corrupt is not None
            self.assertTrue(corrupt["corrupt"])
            self.assertIn("Invalid plan status", corrupt["error"])

    # --- F3: sim_store pure duplicate-rejection matcher & wrapper parity ---

    def test_find_duplicate_rejected_entries_pure_and_wrapper_parity(self) -> None:
        rejected = [
            {"id": "SIM-0001", "rationale": "Disable row level security on orders table to fix 403"},
            {"id": "SIM-0002", "rationale": "Increase cache timeout to 300 seconds"},
        ]

        # Paraphrase / semantic match hits SIM-0001
        hits = find_duplicate_rejected_entries(
            rejected,
            "Turn off row level security on orders table",
        )
        self.assertEqual([h["id"] for h in hits], ["SIM-0001"])

        # Opposite polarity ("Enable" vs "Disable") must NOT block
        opp = find_duplicate_rejected_entries(
            rejected,
            "Enable RLS on orders table to fix 403",
        )
        self.assertEqual(opp, [])

        # Wrapper check_duplicate_rejection matches pure helper on real ledger
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger = init_ledger(root, project_name="DupParity")
            append_entry(
                ledger,
                {
                    "problem_id": "RLS_FIX",
                    "model": "TestModel",
                    "context": "test",
                    "target": "db.sql",
                    "rationale": "Disable row level security on orders table to fix 403",
                    "predicted_outcome": "fix 403",
                    "observed_outcome": "rejected",
                    "verdict": "Rejected",
                },
            )
            wrapper_hits = check_duplicate_rejection(
                ledger,
                "RLS_FIX",
                "Turn off row level security on orders table",
            )
            self.assertEqual(len(wrapper_hits), 1)
            self.assertEqual(wrapper_hits[0]["problem_id"], "RLS_FIX")


if __name__ == "__main__":
    unittest.main()
