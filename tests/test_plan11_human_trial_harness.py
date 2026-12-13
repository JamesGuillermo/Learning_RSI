"""Tests for Plan 11, Phase 11.4 — Counterbalanced 4-Task Paired Human Trial Harness."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from urllib.parse import urlparse

from crsi_kit.control_observer import load_observer_records
from crsi_kit.scorecard_export import build_auditable_scorecard
from crsi_kit.ui_proof import handle_proof_get

REPO_ROOT = Path(__file__).resolve().parents[1]
TRIAL_MOD_DIR = REPO_ROOT / "examples" / "real_transfer_trial"
if str(TRIAL_MOD_DIR) not in sys.path:
    sys.path.insert(0, str(TRIAL_MOD_DIR))

import plan11_human_trial as p114  # noqa: E402


class TestPlan11HumanTrialHarness(unittest.TestCase):
    def test_module_under_450_lines(self) -> None:
        lines = (TRIAL_MOD_DIR / "plan11_human_trial.py").read_text(encoding="utf-8").splitlines()
        self.assertLess(len(lines), 450, f"plan11_human_trial.py must stay < 450 lines (got {len(lines)})")

    def test_schedule_is_counterbalanced_2_ab_2_ba(self) -> None:
        self.assertEqual(len(p114.SCHEDULE), 8)
        by_task: dict[str, list[dict]] = {}
        for item in p114.SCHEDULE:
            by_task.setdefault(item["task_id"], []).append(item)
        self.assertEqual(sorted(by_task), ["T02", "T03", "T06", "T12"])
        ab_tasks = [t for t, items in by_task.items() if items[0]["arm"] == "arm_a_control"]
        ba_tasks = [t for t, items in by_task.items() if items[0]["arm"] == "arm_c_full_crsi"]
        self.assertEqual(len(ab_tasks), 2)
        self.assertEqual(len(ba_tasks), 2)

    def test_init_and_verify_isolation_enforces_dev_vs_held_out_and_zero_spoilers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            trial_root = Path(tmp) / "p114_trial"
            fake_host_home = Path(tmp) / "host_home"
            fake_host_home.mkdir()
            prev_home = os.environ.get("CRSI_HOME")
            os.environ["CRSI_HOME"] = str(fake_host_home)
            try:
                init_out = p114.init_trial(trial_root)
                self.assertTrue(init_out["ok"])
                self.assertEqual(init_out["sessions"], 8)

                # Host ~/.crsi must receive zero writes
                self.assertFalse((fake_host_home / ".crsi").exists())

                audit = p114.verify_isolation(trial_root)
                self.assertTrue(audit["ok"], f"Isolation audit failed: {audit['failures']}")
                self.assertEqual(audit["passed"], audit["total"])
                self.assertGreaterEqual(audit["total"], 29)

                # Deliberately inject a trusted_eval reference into Arm C pyproject.toml -> must fail closed
                t02_toml = trial_root / "workspaces" / "T02_arm_c" / "pyproject.toml"
                original = t02_toml.read_text(encoding="utf-8")
                t02_toml.write_text(original + '\n# leak trusted_eval/T02/held_out_eval.py\n', encoding="utf-8")
                broken = p114.verify_isolation(trial_root)
                self.assertFalse(broken["ok"])
                self.assertTrue(any("no_oracle_ref_in_workspaces" in f for f in broken["failures"]))
            finally:
                if prev_home is None:
                    os.environ.pop("CRSI_HOME", None)
                else:
                    os.environ["CRSI_HOME"] = prev_home

    def test_record_is_scorecard_and_proof_ui_compatible_with_null_telemetry_and_interventions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            trial_root = tmp_path / "p114_trial"
            proj_dir = tmp_path / "proj"
            proj_dir.mkdir()
            log_path = proj_dir / "plan11_p11_4_human_trial.jsonl"
            notes_path = proj_dir / "plan11_p11_4_human_notes.jsonl"

            p114.init_trial(trial_root)

            # Simulate a solved T02 Arm C workspace vs untouched T02 Arm A workspace to test record + scorecard wiring
            ws_c = trial_root / "workspaces" / "T02_arm_c"
            (ws_c / "metrics_parser.py").write_text(
                'import json, math\n'
                'def _bad(val):\n    raise ValueError(f"bad constant {val}")\n'
                'def parse_metric_line(raw: str) -> dict:\n'
                '    try:\n        obj = json.loads(raw, parse_constant=_bad)\n'
                '    except Exception as exc:\n        raise ValueError("bad json") from exc\n'
                '    if not isinstance(obj, dict):\n        raise ValueError("not dict")\n'
                '    name, val = obj.get("name"), obj.get("value")\n'
                '    if not isinstance(name, str) or not name.strip():\n        raise ValueError("bad name")\n'
                '    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(float(val)):\n'
                '        raise ValueError("bad value")\n'
                '    return {"name": name.strip(), "value": float(val)}\n',
                encoding="utf-8",
            )

            rec_a = p114.record_session(
                trial_root, task_id="T02", arm="arm_a_control", wall_time_sec=180.5,
                command_count=4, repeat_error_count=1, human_interventions=1,
                intervention_notes="Clarified scope once", log_path=log_path, notes_path=notes_path,
                repo_commit_sha="724c81b",
            )
            rec_c = p114.record_session(
                trial_root, task_id="T02", arm="arm_c_full_crsi", wall_time_sec=140.0,
                command_count=3, repeat_error_count=0, human_interventions=0,
                intervention_notes="", log_path=log_path, notes_path=notes_path,
                repo_commit_sha="724c81b",
            )

            # Verify strict null telemetry & paired_human_trial tier
            self.assertEqual(rec_a["observer_record"]["evidence_tier"], "paired_human_trial")
            self.assertIsNone(rec_a["observer_record"]["actual_total_tokens"])
            self.assertIsNone(rec_a["observer_record"]["actual_cost_usd"])
            self.assertFalse(rec_a["observer_record"]["verified_passed"])
            self.assertTrue(rec_c["observer_record"]["verified_passed"])
            self.assertEqual(rec_a["human_note"]["human_interventions"], 1)
            self.assertEqual(rec_c["human_note"]["human_interventions"], 0)

            # Directly consumable by load_observer_records & build_auditable_scorecard
            loaded = load_observer_records(log_path)
            self.assertEqual(len(loaded), 2)
            sc = build_auditable_scorecard(
                observer_logs=[log_path], evidence_tier_override="paired_human_trial", project_dir=proj_dir,
            )
            self.assertEqual(sc["evidence_tier"], "paired_human_trial")
            self.assertEqual(len(sc["arm_rows"]), 2)

            # Directly consumable by Proof UI GET /api/proof/scorecard
            sent: dict = {}
            fake_handler = SimpleNamespace(
                server=SimpleNamespace(project_dir=proj_dir, home_dir=tmp_path / "ui_home"),
                _send_json=lambda code, data: sent.update({"status": code, "payload": data}),
            )
            handled = handle_proof_get(
                fake_handler, "/api/proof/scorecard", urlparse(f"/api/proof/scorecard?log={log_path.name}"),
            )
            self.assertTrue(handled)
            self.assertEqual(sent["status"], 200)
            payload = sent["payload"]
            self.assertEqual(payload["evidence_tier"], "paired_human_trial")
            self.assertEqual(len(payload["arm_rows"]), 2)

            # Honest report rendering includes descriptive caveat and win/tie/loss tally
            md = p114.render_report(log_path, notes_path)
            self.assertIn("descriptive / insufficient evidence", md)
            self.assertIn("Arm C win", md)
            self.assertIn("null (not collected)", md)


if __name__ == "__main__":
    unittest.main()
