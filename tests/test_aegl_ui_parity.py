"""Byte-for-byte parity tests between AEGL exported artifacts and crsi-ui feed (Ticket 4.2).

Enforces:
- `build_aegl_feed(...)` matches exported `.crsi_aegl/gate_status.json` byte-for-byte on verdict
  metadata, manifest hash, staleness, and all 6 gate checks (`G1`–`G6`).
- `build_aegl_feed(...)` matches exported `.crsi_aegl/scorecard.json` arm counts, solve rates,
  and strict `null` telemetry (`actual_cost_usd` never coerced to `0`).
- `export_aegl_feed_json(...)` is deterministic canonical sorted-key UTF-8 LF JSON.
- Stale manifest hash mismatches fail closed (`ERROR_FAIL_CLOSED`).
- Zero host `~/.crsi/` coupling (`CRSI_HOME` bound to a temporary directory per RULE-0005).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest

from crsi_kit.aegl_feed import FAIL_CLOSED_VERDICT, build_aegl_feed, export_aegl_feed_json
from crsi_kit.aegl_gate import write_gate_status

REPO_ROOT = Path(__file__).resolve().parents[1]
_AEGL_TO_OBSERVER_ARM = {
    "no_sim": "arm_a_control",
    "current_sim": "arm_b_fts5",
    "candidate": "arm_c_full_crsi",
}


def _canonical(obj: object) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, allow_nan=False)


class TestAeglUiParity(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="crsi_aegl_parity_")
        self._old_home = os.environ.get("CRSI_HOME")
        os.environ["CRSI_HOME"] = self._tmp.name

    def tearDown(self) -> None:
        if self._old_home is None:
            os.environ.pop("CRSI_HOME", None)
        else:
            os.environ["CRSI_HOME"] = self._old_home
        self._tmp.cleanup()

    def test_repo_holdout_verdict_matches_feed_byte_for_byte(self) -> None:
        aegl_dir = REPO_ROOT / ".crsi_aegl"
        gate_raw = (aegl_dir / "gate_status.json").read_text(encoding="utf-8")
        gate_obj = json.loads(gate_raw)
        feed = build_aegl_feed(REPO_ROOT, home_dir=self._tmp.name, generated_at="2026-12-20T11:28:00Z")

        self.assertEqual(feed["state"], "ok")
        self.assertFalse(feed["fail_closed"])
        self.assertEqual(feed["errors"], [])

        gs = feed["gate_status"]
        self.assertTrue(gs["present"])
        for field in ("verdict", "evaluated_at", "manifest_version", "manifest_sha256", "stale"):
            self.assertEqual(
                _canonical(gs[field]),
                _canonical(gate_obj[field]),
                f"Feed/verdict byte-for-byte mismatch on field {field!r}",
            )
        self.assertEqual(_canonical(gs["checks"]), _canonical(gate_obj["checks"]))
        self.assertEqual(gs["verdict"], "REJECT")
        self.assertFalse(gate_obj["promotable"])
        self.assertFalse(feed["promotion"]["enabled"])

        # Benchmark manifest hash parity
        self.assertEqual(feed["benchmark"]["manifest_sha256"], gate_obj["manifest_sha256"])
        self.assertEqual(feed["benchmark"]["manifest_version"], gate_obj["manifest_version"])

        # Deterministic canonical export (LF only, sorted keys)
        exported_a = export_aegl_feed_json(feed)
        exported_b = export_aegl_feed_json(
            build_aegl_feed(REPO_ROOT, home_dir=self._tmp.name, generated_at="2026-12-20T11:28:00Z")
        )
        self.assertEqual(exported_a, exported_b)
        self.assertNotIn("\r", exported_a)

    def test_repo_scorecard_matches_feed_arms_and_strict_null_telemetry(self) -> None:
        aegl_dir = REPO_ROOT / ".crsi_aegl"
        scorecard = json.loads((aegl_dir / "scorecard.json").read_text(encoding="utf-8"))
        feed = build_aegl_feed(REPO_ROOT, home_dir=self._tmp.name, generated_at="2026-12-20T11:28:00Z")

        self.assertEqual(feed["runs"]["total_runs"], 144)
        self.assertEqual(feed["runs"]["evidence_tier"], "held_out_repeated_runs")
        self.assertEqual(scorecard["evidence_tier"], "held_out_repeated_runs")
        self.assertIsNone(feed["runs"]["telemetry"]["actual_cost_usd"])
        self.assertIsNotNone(feed["runs"]["telemetry"]["actual_tokens"])
        self.assertGreater(feed["runs"]["telemetry"]["actual_tokens"], 0)
        self.assertEqual(feed["null_telemetry_contract"], scorecard["null_telemetry_contract"])

        sc_by_arm = {row["arm"]: row for row in scorecard["arm_rows"]}
        feed_by_arm = {row["arm"]: row for row in feed["runs"]["arm_metrics"]}
        self.assertEqual(set(feed_by_arm.keys()), set(_AEGL_TO_OBSERVER_ARM.keys()))
        for aegl_arm, obs_arm in _AEGL_TO_OBSERVER_ARM.items():
            fr = feed_by_arm[aegl_arm]
            sr = sc_by_arm[obs_arm]
            self.assertEqual(fr["run_count"], sr["eligible_runs"])
            self.assertEqual(fr["verified_passed_count"], sr["solved_count"])
            self.assertAlmostEqual(fr["verified_solve_rate"], sr["verified_solve_rate"], places=4)
            self.assertIsNone(fr["actual_cost_usd_mean"])
            self.assertIsNone(sr["actual_cost_usd_mean"])
            self.assertIsNone(sr["actual_cost_usd_per_solved_task"])

        # All 3 frozen candidates remain quarantined and visible in feed
        self.assertEqual(feed["candidates"]["total_count"], 3)
        self.assertEqual(feed["candidates"]["quarantined_count"], 3)
        self.assertEqual(feed["candidates"]["active_count"], 0)

    def test_stale_manifest_hash_fails_closed_in_feed(self) -> None:
        with tempfile.TemporaryDirectory(prefix="crsi_aegl_stale_") as td:
            proj = Path(td)
            aegl_dir = proj / ".crsi_aegl"
            aegl_dir.mkdir()
            manifest = json.loads((REPO_ROOT / "examples" / "aegl_bench" / "manifest.json").read_text(encoding="utf-8"))
            (aegl_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            verdict = json.loads((REPO_ROOT / ".crsi_aegl" / "gate_status.json").read_text(encoding="utf-8"))
            verdict["manifest_sha256"] = "0" * 64
            write_gate_status(proj, verdict, aegl_dir=aegl_dir)

            feed = build_aegl_feed(proj, home_dir=self._tmp.name, generated_at="2026-12-20T11:28:00Z")
            self.assertEqual(feed["state"], "error")
            self.assertTrue(feed["fail_closed"])
            self.assertTrue(feed["gate_status"]["stale"])
            self.assertEqual(feed["gate_status"]["verdict"], FAIL_CLOSED_VERDICT)


if __name__ == "__main__":
    unittest.main()
