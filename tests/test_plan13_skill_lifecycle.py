"""Unit tests for Plan 13 Track 13.2A: Algorithmic Skill Activation, Decay & Reactivation."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import math
import os
from pathlib import Path
import tempfile
import unittest

from crsi_kit.memory_outcome import wilson_lower_bound_score
from crsi_kit.skill_lifecycle import (
    DORMANT_ACTIVATION_THRESHOLD,
    MAX_ACCESS_TIMESTAMPS,
    MAX_STUB_CHARS,
    MIN_ML_OUTCOMES,
    build_dormant_stub,
    compute_actr_activation,
    compute_composite_score,
    compute_retrievability,
    evaluate_skill_lifecycle,
    load_lifecycle_store,
    new_skill_lifecycle_record,
    rank_skills_optional_ml,
    reactivate_skill,
    record_skill_access,
    record_skill_outcome,
    resolve_lifecycle_path,
    save_lifecycle_store,
)


class TestPlan13SkillLifecycle(unittest.TestCase):
    def test_actr_activation_math_bounds_and_timestamp_robustness(self) -> None:
        now = datetime(2026, 12, 27, 12, 0, 0, tzinfo=timezone.utc)
        recent = [(now - timedelta(hours=2)).isoformat()]
        old = [(now - timedelta(days=120)).isoformat()]
        multi = [
            (now - timedelta(hours=2)).isoformat(),
            (now - timedelta(days=1)).isoformat(),
            (now - timedelta(days=3)).isoformat(),
        ]
        b_recent = compute_actr_activation(recent, now=now)
        b_old = compute_actr_activation(old, now=now)
        b_multi = compute_actr_activation(multi, now=now)
        self.assertTrue(math.isfinite(b_recent) and math.isfinite(b_old))
        self.assertGreater(b_multi, b_recent)
        self.assertGreater(b_recent, b_old)

        # Future, malformed, and extreme ancient timestamps never produce NaN/Inf.
        weird = [
            "not-a-date",
            "",
            (now + timedelta(days=365)).isoformat(),
            "1900-01-01T00:00:00+00:00",
        ]
        b_weird = compute_actr_activation(weird, now=now)
        self.assertTrue(math.isfinite(b_weird))
        self.assertTrue(math.isfinite(compute_actr_activation([], now=now)))

        # Retrievability bounded in (0, 1] and decays with age.
        r_fresh = compute_retrievability(0.0, 7.0)
        r_stale = compute_retrievability(90.0, 7.0)
        self.assertEqual(r_fresh, 1.0)
        self.assertGreater(r_fresh, r_stale)
        self.assertGreater(r_stale, 0.0)

    def test_composite_score_reuses_wilson_and_penalizes_regressions(self) -> None:
        clean = compute_composite_score(
            activation=1.2, verified_wins=4, verified_uses=4, query_relevance=80.0, regressions=0
        )
        regressed = compute_composite_score(
            activation=1.2, verified_wins=4, verified_uses=4, query_relevance=80.0, regressions=2
        )
        unscored = compute_composite_score(
            activation=1.2, verified_wins=0, verified_uses=0, query_relevance=80.0, regressions=0
        )
        self.assertEqual(clean["wilson_score"], wilson_lower_bound_score(4, 4))
        self.assertIsNone(unscored["wilson_score"])
        self.assertGreater(clean["composite_score"], regressed["composite_score"])
        self.assertGreater(clean["composite_score"], unscored["composite_score"])
        self.assertGreaterEqual(regressed["composite_score"], 0.0)
        self.assertLessEqual(clean["composite_score"], 100.0)

    def test_active_dormant_reactivated_round_trip_and_ring_buffer(self) -> None:
        t0 = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
        rec = new_skill_lifecycle_record(
            "win_lock_retry",
            tier="hardened",
            summary="Retry transient Windows PermissionError DELETE_PENDING on lock acquire",
            verified=True,
            accepted_refs=3,
            linked_gist_id="GIST-0018",
            now=t0,
        )
        # Ring buffer stays bounded at MAX_ACCESS_TIMESTAMPS.
        for i in range(MAX_ACCESS_TIMESTAMPS + 10):
            record_skill_access(rec, now=t0 + timedelta(minutes=i + 1))
        self.assertEqual(len(rec["access_timestamps"]), MAX_ACCESS_TIMESTAMPS)

        # Long inactivity demotes verified skill to 1-line dormant stub (never deleted).
        t_later = t0 + timedelta(days=400)
        rec["access_timestamps"] = [t0.isoformat()]
        rec["last_activated_at"] = t0.isoformat()
        ev_dormant = evaluate_skill_lifecycle([rec], now=t_later)
        dormant_row = ev_dormant["skills"][0]
        self.assertEqual(dormant_row["status"], "dormant")
        self.assertLess(dormant_row["activation"], DORMANT_ACTIVATION_THRESHOLD)
        self.assertIsNotNone(dormant_row["dormant_stub"])
        self.assertLessEqual(len(dormant_row["dormant_stub"]), MAX_STUB_CHARS)
        self.assertNotIn("\n", dormant_row["dormant_stub"])
        self.assertIn("GIST-0018", dormant_row["dormant_stub"])

        # Query match immediately reactivates dormant skill ("16-year bike" effect).
        ev_wake = evaluate_skill_lifecycle(
            [dormant_row], query="Windows PermissionError lock retry", now=t_later + timedelta(days=1)
        )
        woke = ev_wake["skills"][0]
        self.assertEqual(woke["status"], "reactivated")
        self.assertIsNone(woke["dormant_stub"])
        self.assertEqual(woke["reactivation_count"], 1)
        self.assertIsNotNone(woke["last_reactivated_at"])
        self.assertGreater(woke["activation"], dormant_row["activation"])

    def test_verified_non_deletion_and_unverified_noise_pruning(self) -> None:
        t0 = datetime(2026, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
        t_far = t0 + timedelta(days=365)

        verified = new_skill_lifecycle_record(
            "py311_compat_check",
            summary="Verify Python 3.11 f-string compatibility",
            verified=True,
            accepted_refs=2,
            linked_gist_id="GIST-0070",
            now=t0,
        )
        # Even if someone forces pruned_noise on a verified skill, invariant protects it.
        verified["status"] = "pruned_noise"

        unverified_draft = new_skill_lifecycle_record(
            "scratch_draft_01",
            summary="Unverified temporary draft",
            verified=False,
            accepted_refs=0,
            now=t0,
        )

        result = evaluate_skill_lifecycle([verified, unverified_draft], now=t_far)
        by_id = {row["skill_id"]: row for row in result["skills"]}
        self.assertEqual(by_id["py311_compat_check"]["status"], "dormant")
        self.assertNotEqual(by_id["py311_compat_check"]["status"], "pruned_noise")
        self.assertEqual(by_id["scratch_draft_01"]["status"], "pruned_noise")

    def test_quarantine_on_regression_or_tamper(self) -> None:
        now = datetime(2026, 12, 27, 12, 0, 0, tzinfo=timezone.utc)
        rec = new_skill_lifecycle_record("safe_helper", verified=True, now=now)
        record_skill_outcome(rec, passed=False, regressed=True, now=now)
        self.assertEqual(rec["status"], "quarantined")
        self.assertEqual(rec["regressions"], 1)
        # Quarantined skill cannot be silently reactivated by query hit.
        reactivate_skill(rec, now=now + timedelta(hours=1))
        self.assertEqual(rec["status"], "quarantined")

        rec_tamper = new_skill_lifecycle_record("tampered_helper", verified=True, now=now)
        record_skill_outcome(rec_tamper, passed=True, regressed=False, integrity_ok=False, now=now)
        self.assertEqual(rec_tamper["status"], "quarantined")
        ev = evaluate_skill_lifecycle([rec_tamper], query="tampered helper", now=now)
        self.assertEqual(ev["skills"][0]["status"], "quarantined")

    def test_optional_ml_stub_returns_none_and_stub_truncation(self) -> None:
        stub = build_dormant_stub("long_skill", "Line 1\n" + ("x" * 300), linked_gist_id="GIST-9999")
        self.assertLessEqual(len(stub), MAX_STUB_CHARS)
        self.assertNotIn("\n", stub)
        self.assertIsNone(rank_skills_optional_ml([{"skill_id": "a"}], outcome_count=0))
        self.assertIsNone(rank_skills_optional_ml([{"skill_id": "a"}], outcome_count=MIN_ML_OUTCOMES))

    def test_store_persistence_and_crsi_home_hermetic_isolation(self) -> None:
        prev_home = os.environ.get("CRSI_HOME")
        with tempfile.TemporaryDirectory() as td:
            fake_home = Path(td) / "home"
            proj = Path(td) / "proj"
            fake_home.mkdir()
            proj.mkdir()
            os.environ["CRSI_HOME"] = str(fake_home)
            try:
                g_path = resolve_lifecycle_path(scope="global")
                self.assertTrue(str(g_path).startswith(str(fake_home.resolve())))
                p_path = resolve_lifecycle_path(proj, scope="project")
                self.assertEqual(p_path, proj.resolve() / ".crsi_local" / "skill_lifecycle.json")

                rec = new_skill_lifecycle_record("hermetic_skill", verified=True)
                saved = save_lifecycle_store({"hermetic_skill": rec}, proj, scope="project")
                self.assertTrue(saved.is_file())
                loaded = load_lifecycle_store(proj, scope="project")
                self.assertIn("hermetic_skill", loaded["skills"])

                save_lifecycle_store({"hermetic_skill": rec}, scope="global")
                loaded_global = load_lifecycle_store(scope="global")
                self.assertIn("hermetic_skill", loaded_global["skills"])
            finally:
                if prev_home is None:
                    os.environ.pop("CRSI_HOME", None)
                else:
                    os.environ["CRSI_HOME"] = prev_home


if __name__ == "__main__":
    unittest.main()
