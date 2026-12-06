"""v0.8.1 Phase 3 reliability tests: apples-to-apples ML holdout, unified global lessons lock, and trial recorder hardening."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
import tempfile
import unittest

try:
    from tests._test_isolation import IsolatedCRSITestCase
except ImportError:
    from _test_isolation import IsolatedCRSITestCase

from crsi_kit.risk_advisor import _score_entry_from_prior, calibrate_risk_advisor
from crsi_kit.sim_store import (
    append_entry,
    global_lessons_lock_path,
    global_lessons_path,
    init_ledger,
    load_ledger,
    record_global_lesson,
)
from crsi_kit.workspace_sync import import_global_lessons


class TestV081Hardening(IsolatedCRSITestCase):
    def test_v081_phase3_apples_to_apples_holdout_unified_lessons_lock_and_trial_validation(self) -> None:
        """v0.8.1 Phase 3: identical-slice ML vs rule holdout Brier, concurrent global lessons lock, and trial metric validation."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # 1. Apples-to-apples ML holdout vs rule_holdout_brier on identical evaluated_indices
            proj = root / "CalProj"
            proj.mkdir()
            ledger = init_ledger(proj, project_name="CalProj", stacks=["python", "firebase"])
            for i in range(16):
                append_entry(
                    ledger,
                    {
                        "problem_id": f"ACC_{i}",
                        "model": "<your-model>",
                        "context": "c",
                        "target": "utils.py",
                        "rationale": f"Add clean helper and unit test {i}",
                        "predicted_outcome": "ok",
                        "observed_outcome": "ok",
                        "verdict": "Accepted",
                    },
                )
                append_entry(
                    ledger,
                    {
                        "problem_id": f"REJ_{i}",
                        "model": "<your-model>",
                        "context": "c",
                        "target": "firestore.rules",
                        "rationale": f"Allow wildcard read write bypass auth {i}",
                        "predicted_outcome": "ok",
                        "observed_outcome": "blocked",
                        "verdict": "Rejected",
                    },
                )

            cal = calibrate_risk_advisor(proj)
            ml_h = cal["ml_holdout"]
            self.assertTrue(ml_h["available"])
            eval_idxs = ml_h["evaluated_indices"]
            self.assertEqual(len(eval_idxs), ml_h["holdout_size"])

            # Independently recompute rule Brier strictly on those exact indices
            labeled = [e for e in load_ledger(ledger)["entries"] if e.get("verdict") in ("Accepted", "Rejected")]
            expected_holdout_errs = []
            for idx in eval_idxs:
                pred_score, _ = _score_entry_from_prior(labeled[idx], labeled[:idx])
                is_rej = 1.0 if labeled[idx]["verdict"] == "Rejected" else 0.0
                expected_holdout_errs.append((pred_score - is_rej) ** 2)
            expected_rule_holdout = round(sum(expected_holdout_errs) / len(expected_holdout_errs), 4)
            self.assertEqual(ml_h["rule_holdout_brier"], expected_rule_holdout)
            self.assertEqual(ml_h["rule_baseline_brier"], expected_rule_holdout)
            self.assertEqual(ml_h["full_ledger_rule_brier"], cal["brier_score"])
            self.assertEqual(ml_h["beats_rule_baseline"], float(ml_h["brier_score"]) < float(expected_rule_holdout))

            # 2. Unified global lessons lock: concurrent record_global_lesson + import_global_lessons lose ZERO records
            fake_home = root / "FakeHome"
            fake_home.mkdir()
            self.assertEqual(global_lessons_lock_path(fake_home).name, ".crsi_lessons.lock")
            bundle = root / "import_bundle.jsonl"
            import_rows = [
                {
                    "timestamp": f"2026-12-01T10:00:{i:02d}+00:00",
                    "problem_id": f"IMP_{i}",
                    "stack_tags": ["python"],
                    "verdict": "Accepted",
                    "score_delta": 0.1,
                    "target_type": "mod.py",
                    "rationale": f"Imported lesson {i}",
                    "observed_outcome": "Passed",
                    "failure_signatures": [],
                }
                for i in range(6)
            ]
            bundle.write_text("\n".join(json.dumps(r) for r in import_rows) + "\n", encoding="utf-8")

            def _worker(i: int) -> None:
                if i % 3 == 0:
                    import_global_lessons(bundle, home_dir=fake_home)
                else:
                    record_global_lesson(
                        {
                            "problem_id": f"REC_{i}",
                            "verdict": "Accepted",
                            "stack_tags": ["python"],
                            "target": "app.py",
                            "rationale": f"Recorded concurrently {i}",
                            "observed_outcome": "Passed",
                        },
                        home_dir=fake_home,
                    )

            with ThreadPoolExecutor(max_workers=6) as pool:
                list(pool.map(_worker, range(12)))

            saved_lines = [
                json.loads(ln)
                for ln in global_lessons_path(fake_home).read_text(encoding="utf-8").splitlines()
                if ln.strip()
            ]
            saved_pids = {item["problem_id"] for item in saved_lines}
            for i in range(6):
                self.assertIn(f"IMP_{i}", saved_pids)
            for i in range(12):
                if i % 3 != 0:
                    self.assertIn(f"REC_{i}", saved_pids)

            # 3. Trial recorder rejects negative / NaN values and reports median + min-max range
            repo_root = Path(__file__).resolve().parent.parent
            sys.path.insert(0, str(repo_root / "examples" / "real_transfer_trial"))
            try:
                import record_trial

                log_file = root / "trial.jsonl"
                with self.assertRaises(ValueError):
                    record_trial.record_trial_run(
                        log_file,
                        arm="B",
                        model="M",
                        sim_used=True,
                        tasks_solved=2,
                        tasks_total=5,
                        attempts=2,
                        input_tokens=-10,
                    )
                with self.assertRaises(ValueError):
                    record_trial.record_trial_run(
                        log_file,
                        arm="B",
                        model="M",
                        sim_used=True,
                        tasks_solved=2,
                        tasks_total=5,
                        attempts=2,
                        validation_seconds=float("nan"),
                    )
                with self.assertRaises(ValueError):
                    record_trial.record_trial_run(
                        log_file,
                        arm="B",
                        model="M",
                        sim_used=True,
                        tasks_solved=2,
                        tasks_total=5,
                        attempts=2,
                        estimated_cost_usd=-0.5,
                    )

                record_trial.record_trial_run(
                    log_file,
                    arm="B",
                    model="M",
                    sim_used=True,
                    tasks_solved=3,
                    tasks_total=5,
                    attempts=3,
                    input_tokens=8000,
                    output_tokens=2000,
                    validation_seconds=20.0,
                    estimated_cost_usd=0.15,
                )
                record_trial.record_trial_run(
                    log_file,
                    arm="B",
                    model="M",
                    sim_used=True,
                    tasks_solved=5,
                    tasks_total=5,
                    attempts=5,
                    input_tokens=12000,
                    output_tokens=4000,
                    validation_seconds=40.0,
                    estimated_cost_usd=0.25,
                )
                rep = record_trial.summarize_trial_runs(log_file)
                arm_b = rep["arms"]["B"]
                self.assertEqual(arm_b["success_rate_median"], 0.8)
                self.assertEqual(arm_b["success_rate_range"], [0.6, 1.0])
                self.assertEqual(arm_b["tokens_median"], 13000.0)
                self.assertEqual(arm_b["tokens_range"], [10000, 16000])
                self.assertEqual(arm_b["validation_seconds_median"], 30.0)
            finally:
                sys.path.remove(str(repo_root / "examples" / "real_transfer_trial"))


if __name__ == "__main__":
    unittest.main()
