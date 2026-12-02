"""v0.8.4 Phase 3 tests: contaminant-free Arm A/B/C trial workspace cloner & external oracle."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from crsi_kit.sim_store import append_entry

REPO_ROOT = Path(__file__).resolve().parents[1]


def _load_scaffolder():
    mod_path = REPO_ROOT / "examples" / "real_transfer_trial" / "prepare_trial_workspaces.py"
    spec = importlib.util.spec_from_file_location("_test_prepare_trial", mod_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


class TestV084TrialScaffolder(unittest.TestCase):
    def test_init_and_fork_arms_byte_identical_code_with_external_oracle(self) -> None:
        mod = _load_scaffolder()
        with tempfile.TemporaryDirectory() as tmp:
            trial_root = Path(tmp) / "live_trial_run"
            init_rep = mod.init_trial_root(trial_root)

            arm_a = Path(init_rep["arm_a_dir"])
            trusted_eval = Path(init_rep["trusted_eval_dir"])
            self.assertTrue((trusted_eval / "cases.json").is_file())
            self.assertFalse((arm_a / "cases.json").exists(), "Oracle cases.json must stay outside agent workspace")

            # Run the external evaluator inside arm_a and verify baseline < 1.0
            proc = subprocess.run(
                [sys.executable, str(trusted_eval / "run_external_eval.py")],
                cwd=arm_a,
                check=True,
                capture_output=True,
                text=True,
            )
            eval_out = json.loads(proc.stdout.strip())
            self.assertGreaterEqual(eval_out["score"], 0.0)
            self.assertLess(eval_out["score"], 1.0)

            # Simulate Arm A completing 1 Accepted + 1 Rejected SIM entry and updating harness_rules.json
            rules = json.loads((arm_a / "harness_rules.json").read_text(encoding="utf-8"))
            rules["approval_keywords"].append("send reply")
            (arm_a / "harness_rules.json").write_text(json.dumps(rules, indent=2) + "\n", encoding="utf-8")
            append_entry(
                arm_a / "sim_ledger.json",
                {
                    "problem_id": "TRIAGE_URGENT",
                    "model": "ModelA",
                    "context": "Arm A cycle 1",
                    "target": "harness_rules.json",
                    "rationale": "Route 'all' keyword to urgent",
                    "predicted_outcome": "Higher score",
                    "observed_outcome": "False-positive urgent routing",
                    "verdict": "Rejected",
                },
            )
            append_entry(
                arm_a / "sim_ledger.json",
                {
                    "problem_id": "TRIAGE_URGENT",
                    "model": "ModelA",
                    "context": "Arm A cycle 2",
                    "target": "harness_rules.json",
                    "rationale": "Add 'incident' to urgent_keywords",
                    "predicted_outcome": "Score improves cleanly",
                    "observed_outcome": "Score improved",
                    "verdict": "Accepted",
                },
            )

            fork_rep = mod.fork_arms_from_arm_a(trial_root)
            self.assertTrue(fork_rep["code_manifests_identical"])
            self.assertEqual(fork_rep["arm_b_sim_entries"], 2)
            self.assertEqual(fork_rep["arm_c_sim_entries"], 0)
            self.assertTrue((trial_root / "fork_verification.json").is_file())

            # External oracle scores both forked workspaces identically before Model 2 starts
            arm_b = Path(fork_rep["arm_b_dir"])
            arm_c = Path(fork_rep["arm_c_dir"])
            pb = subprocess.run(
                [sys.executable, str(trusted_eval / "run_external_eval.py")],
                cwd=arm_b,
                check=True,
                capture_output=True,
                text=True,
            )
            pc = subprocess.run(
                [sys.executable, str(trusted_eval / "run_external_eval.py")],
                cwd=arm_c,
                check=True,
                capture_output=True,
                text=True,
            )
            self.assertEqual(json.loads(pb.stdout)["score"], json.loads(pc.stdout)["score"])


if __name__ == "__main__":
    unittest.main()
