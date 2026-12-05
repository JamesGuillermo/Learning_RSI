"""v0.8.5 Phase 4 tests: CRSI_HOME isolation, trial workspace contamination controls, and nullable provenance recording."""

from __future__ import annotations

from contextlib import redirect_stdout
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from crsi_kit.controller_store import resolve_controller_dir
from crsi_kit.init_project import bootstrap_project
from crsi_kit.memory_index import search_memories
from crsi_kit.profiles import profiles_path, save_profile
from crsi_kit.setup_wizard import get_status as wizard_get_status
from crsi_kit.sim_store import (
    CRSI_HOME_ENV_VAR,
    append_entry,
    get_device_alias,
    global_lessons_path,
    init_ledger,
    promote_lesson,
    query_global_lessons,
    record_global_lesson,
    resolve_home_dir,
)
from crsi_kit.status import build_status
from crsi_kit.workspace_sync import export_global_lessons, import_global_lessons

REPO_ROOT = Path(__file__).resolve().parents[1]


def _load_module(rel_path: str, name: str):
    mod_path = REPO_ROOT / rel_path
    spec = importlib.util.spec_from_file_location(name, mod_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


class TestV085Phase4TrialControls(unittest.TestCase):
    def test_crsi_home_override_isolates_global_state_and_precedence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp).resolve()
            home_a = tmp_path / "home_a"
            home_c = tmp_path / "home_c"
            explicit_home = tmp_path / "explicit_home"
            explicit_ctrl = tmp_path / "explicit_ctrl"
            env_ctrl = tmp_path / "env_ctrl"
            for d in (home_a, home_c, explicit_home, explicit_ctrl, env_ctrl):
                d.mkdir(parents=True)

            # Precedence: explicit home_dir > CRSI_HOME > Path.home()
            clean_env = dict(os.environ)
            clean_env.pop("CRSI_CONTROLLER_DIR", None)
            clean_env[CRSI_HOME_ENV_VAR] = str(home_a)
            with mock.patch.dict(os.environ, clean_env, clear=True):
                self.assertEqual(resolve_home_dir(), home_a)
                self.assertEqual(resolve_home_dir(explicit_home), explicit_home)
                self.assertEqual(global_lessons_path(), home_a / ".crsi" / "lessons.jsonl")
                self.assertEqual(profiles_path(), home_a / ".crsi" / "profiles.json")
                self.assertEqual(resolve_controller_dir(), home_a / ".crsi")
                self.assertEqual(resolve_controller_dir(explicit_ctrl), explicit_ctrl)

                # CRSI_CONTROLLER_DIR overrides CRSI_HOME/.crsi
                with mock.patch.dict(os.environ, {"CRSI_CONTROLLER_DIR": str(env_ctrl)}):
                    self.assertEqual(resolve_controller_dir(), env_ctrl)
                    self.assertEqual(resolve_controller_dir(explicit_ctrl), explicit_ctrl)

                # Write lessons, device alias, profile, and environment notes under CRSI_HOME=home_a
                alias_a = get_device_alias()
                self.assertTrue((home_a / ".crsi" / "device.json").is_file())
                self.assertTrue(bool(alias_a))

                save_profile("trial_prof", account="trial-acct", drive_folder_id="fake-folder-123")
                self.assertTrue((home_a / ".crsi" / "profiles.json").is_file())

                record_global_lesson(
                    {
                        "problem_id": "ARM_A_SECRET_LESSON",
                        "verdict": "Rejected",
                        "stack_tags": ["python"],
                        "target": "harness_rules.json",
                        "rationale": "Avoid wildcard catch-all keyword in triage rules",
                        "observed_outcome": "Regressed triage score",
                    }
                )
                self.assertTrue((home_a / ".crsi" / "lessons.jsonl").is_file())
                self.assertEqual(len(query_global_lessons(stacks=["python"])), 1)

                # Export and wizard status also honor CRSI_HOME
                bundle = tmp_path / "exported_lessons.jsonl"
                exp = export_global_lessons(bundle)
                self.assertEqual(exp["exported"], 1)
                wstat = wizard_get_status()
                self.assertEqual(Path(str(wstat["home"])).resolve(), home_a)
                self.assertEqual(wstat["active_profile"], "trial_prof")

            # Switch to CRSI_HOME=home_c -> ZERO Arm A lessons or profiles leak!
            proj_c = tmp_path / "proj_c"
            proj_c.mkdir()
            (proj_c / "app.py").write_text("x = 1\n", encoding="utf-8")
            env_c = dict(os.environ)
            env_c.pop("CRSI_CONTROLLER_DIR", None)
            env_c[CRSI_HOME_ENV_VAR] = str(home_c)
            with mock.patch.dict(os.environ, env_c, clear=True):
                boot = bootstrap_project(proj_c, ide="minimal")
                self.assertNotIn("matching_global_lessons", boot)
                self.assertEqual(query_global_lessons(stacks=["python"]), [])
                self.assertEqual(
                    search_memories(proj_c, query="wildcard catch-all", include_global=True),
                    [],
                )
                st_c = build_status(proj_c, probe=False, query="wildcard catch-all")
                self.assertEqual(st_c["cross_project_lessons"], [])
                self.assertEqual(st_c["relevant_memories"], [])
                self.assertEqual(st_c["cloud"]["source"], "none")

                # Importing into home_c writes strictly to home_c, never touching real Path.home()
                imp = import_global_lessons(bundle)
                self.assertEqual(imp["imported"], 1)
                self.assertEqual(Path(imp["dest_path"]).resolve(), home_c / ".crsi" / "lessons.jsonl")

    def test_prepare_trial_workspaces_eliminates_git_wal_sync_and_learned_rule_leaks(self) -> None:
        scaffolder = _load_module("examples/real_transfer_trial/prepare_trial_workspaces.py", "_test_v085_scaffolder")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "trial_root"
            init_rep = scaffolder.init_trial_root(root)
            self.assertEqual(init_rep["task_suite"], "workspace_triage_10")
            self.assertEqual(init_rep["initial_baseline_score"], 0.2)
            self.assertTrue(Path(init_rep["runbook_path"]).is_file())

            # Pre-fork isolation passes
            pre_verify = scaffolder.verify_trial_isolation(root)
            self.assertTrue(pre_verify["ok"], msg=f"Pre-fork verify failed: {pre_verify['failures']}")
            self.assertEqual(pre_verify["stage"], "initialized")

            arm_a = Path(init_rep["arm_a_dir"])
            arm_a_home = Path(init_rep["arm_a_home_dir"])

            # Simulate Arm A creating EVERY contamination vector:
            # 1) Global lesson in Arm A isolated_homes/arm_a
            record_global_lesson(
                {
                    "problem_id": "TRIAGE_APPROVAL",
                    "verdict": "Rejected",
                    "stack_tags": ["python"],
                    "rationale": "Broad approval keyword 'the' caused false positives",
                    "observed_outcome": "Score regressed",
                },
                home_dir=arm_a_home,
            )
            # 2) Ledger entries + promoted CRSI-LEARNED-RULES block in AGENTS.md
            rules = json.loads((arm_a / "harness_rules.json").read_text(encoding="utf-8"))
            rules["approval_keywords"].extend(["send reply", "forward"])
            (arm_a / "harness_rules.json").write_text(json.dumps(rules, indent=2) + "\n", encoding="utf-8")
            append_entry(
                arm_a / "sim_ledger.json",
                {
                    "problem_id": "TRIAGE_APPROVAL",
                    "model": "ModelA",
                    "context": "Arm A cycle 1",
                    "target": "harness_rules.json",
                    "rationale": "Add broad approval word 'email' to approval_keywords",
                    "predicted_outcome": "Catch outbound emails",
                    "observed_outcome": "False positives on non-approval emails",
                    "verdict": "Rejected",
                },
            )
            append_entry(
                arm_a / "sim_ledger.json",
                {
                    "problem_id": "TRIAGE_APPROVAL",
                    "model": "ModelA",
                    "context": "Arm A cycle 2",
                    "target": "harness_rules.json",
                    "rationale": "Add 'send reply' and 'forward' to approval_keywords",
                    "predicted_outcome": "Solve CASE-01 and CASE-09",
                    "observed_outcome": "Score 0.200 -> 0.400",
                    "verdict": "Accepted",
                },
            )
            promote_lesson(arm_a / "sim_ledger.json", "SIM-0001")
            self.assertIn("CRSI-LEARNED-RULES:START", (arm_a / "AGENTS.md").read_text(encoding="utf-8"))

            # 3) SQLite -wal/-shm/-journal sidecars, .crsi_sync/, .crsi_events.jsonl, eval cache
            for sidecar in (
                ".crsi_index.sqlite",
                ".crsi_index.sqlite-wal",
                ".crsi_index.sqlite-shm",
                ".crsi_index.sqlite-journal",
                ".crsi_events.jsonl",
                ".crsi_eval_cache.json",
            ):
                (arm_a / sidecar).write_text("arm-a-leak-data\n", encoding="utf-8")
            (arm_a / ".crsi_sync").mkdir(exist_ok=True)
            (arm_a / ".crsi_sync" / "sim_export.json").write_text('{"leaked": true}\n', encoding="utf-8")

            # 4) Multiple git commits in Arm A
            if shutil.which("git"):
                subprocess.run(["git", "add", "-A"], cwd=arm_a, check=True, capture_output=True)
                subprocess.run(["git", "commit", "-m", "Arm A cycle 1 dead-end hint"], cwd=arm_a, check=True, capture_output=True)
                (arm_a / "README_NOTE.txt").write_text("arm a workspace note\n", encoding="utf-8")
                subprocess.run(["git", "add", "-A"], cwd=arm_a, check=True, capture_output=True)
                subprocess.run(["git", "commit", "-m", "Arm A cycle 2 accepted hint"], cwd=arm_a, check=True, capture_output=True)

            # Fork Arms B & C
            fork_rep = scaffolder.fork_arms_from_arm_a(root)
            arm_b = Path(fork_rep["arm_b_dir"])
            arm_c = Path(fork_rep["arm_c_dir"])

            self.assertTrue(fork_rep["code_manifests_identical"])
            self.assertEqual(fork_rep["arm_b_sim_entries"], 2)
            self.assertEqual(fork_rep["arm_c_sim_entries"], 0)
            self.assertIn("AGENTS.md", fork_rep["arm_c_learned_rules_stripped_files"])
            self.assertEqual(fork_rep["baseline_score"], 0.4)

            # Arm B keeps promoted rules + SIM ledger; Arm C has neither
            self.assertIn("CRSI-LEARNED-RULES:START", (arm_b / "AGENTS.md").read_text(encoding="utf-8"))
            self.assertNotIn("CRSI-LEARNED-RULES", (arm_c / "AGENTS.md").read_text(encoding="utf-8"))
            self.assertFalse((arm_c / ".crsi_sync").exists())
            self.assertFalse((arm_c / ".crsi_index.sqlite-wal").exists())
            self.assertFalse((arm_c / ".crsi_index.sqlite-shm").exists())
            self.assertFalse((arm_b / ".crsi_sync").exists())
            self.assertFalse((arm_b / ".crsi_index.sqlite-wal").exists())

            # Fresh single-commit git history on both arms (Arm A commit messages gone)
            if shutil.which("git"):
                self.assertEqual(fork_rep["arm_b_git_commits"], 1)
                self.assertEqual(fork_rep["arm_c_git_commits"], 1)
                log_c = subprocess.run(["git", "log", "--oneline"], cwd=arm_c, check=True, capture_output=True, text=True).stdout
                self.assertNotIn("dead-end hint", log_c)
                self.assertNotIn("accepted hint", log_c)

            # Isolated homes for B and C are clean
            self.assertFalse((Path(fork_rep["arm_b_home_dir"]) / ".crsi" / "lessons.jsonl").exists())
            self.assertFalse((Path(fork_rep["arm_c_home_dir"]) / ".crsi" / "lessons.jsonl").exists())

            # TRIAL_RUNBOOK.json updated with code_manifest_sha256 & valid prompt hashes
            runbook = json.loads((root / "TRIAL_RUNBOOK.json").read_text(encoding="utf-8"))
            self.assertEqual(runbook["stage"], "forked")
            self.assertEqual(runbook["code_manifest_sha256"], fork_rep["code_manifest_sha256"])
            self.assertEqual(runbook["fork_baseline_score"], 0.4)
            for arm_key in ("A", "B", "C"):
                self.assertEqual(len(runbook["arms"][arm_key]["prompt_sha256"]), 64)

            # verify-isolation passes cleanly (both API and CLI)
            post_verify = scaffolder.verify_trial_isolation(root)
            self.assertTrue(post_verify["ok"], msg=f"Post-fork verify failed: {post_verify['failures']}")
            self.assertEqual(post_verify["stage"], "forked")
            with redirect_stdout(io.StringIO()):
                self.assertEqual(scaffolder.main(["verify-isolation", "--root", str(root)]), 0)

    def test_verify_isolation_catches_injected_leaks_and_tampering(self) -> None:
        scaffolder = _load_module("examples/real_transfer_trial/prepare_trial_workspaces.py", "_test_v085_scaffolder_neg")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "trial_neg"
            scaffolder.init_trial_root(root)
            scaffolder.fork_arms_from_arm_a(root)
            arm_c = root / "arm_c_no_sim"

            # 1. Inject -wal leak into Arm C
            wal = arm_c / ".crsi_index.sqlite-wal"
            wal.write_text("wal", encoding="utf-8")
            rep = scaffolder.verify_trial_isolation(root)
            self.assertFalse(rep["ok"])
            self.assertTrue(any("arm_c_no_runtime_or_sync_leaks" in f for f in rep["failures"]))
            wal.unlink()

            # 2. Inject .crsi_sync/ leak into Arm C
            sync_dir = arm_c / ".crsi_sync"
            sync_dir.mkdir()
            (sync_dir / "x.json").write_text("{}", encoding="utf-8")
            rep = scaffolder.verify_trial_isolation(root)
            self.assertFalse(rep["ok"])
            self.assertTrue(any("arm_c_no_runtime_or_sync_leaks" in f for f in rep["failures"]))
            shutil.rmtree(sync_dir)

            # 3. Inject promoted CRSI-LEARNED-RULES leak into Arm C
            agents_c = arm_c / "AGENTS.md"
            orig_agents = agents_c.read_text(encoding="utf-8")
            agents_c.write_text(
                orig_agents + "\n<!-- CRSI-LEARNED-RULES:START -->\n- leaked rule\n<!-- CRSI-LEARNED-RULES:END -->\n",
                encoding="utf-8",
            )
            rep = scaffolder.verify_trial_isolation(root)
            self.assertFalse(rep["ok"])
            self.assertTrue(any("arm_c_no_learned_rules_leak" in f for f in rep["failures"]))
            agents_c.write_text(orig_agents, encoding="utf-8")

            # 4. Inject leaked global lessons into isolated_homes/arm_c
            c_lessons = root / "isolated_homes" / "arm_c" / ".crsi" / "lessons.jsonl"
            c_lessons.parent.mkdir(parents=True, exist_ok=True)
            c_lessons.write_text('{"problem_id":"LEAK"}\n', encoding="utf-8")
            rep = scaffolder.verify_trial_isolation(root)
            self.assertFalse(rep["ok"])
            self.assertTrue(any("clean_forked_isolated_homes" in f for f in rep["failures"]))
            c_lessons.unlink()

            # 5. Tamper with TRIAL_RUNBOOK.json prompt_sha256
            rb_path = root / "TRIAL_RUNBOOK.json"
            orig_rb = rb_path.read_text(encoding="utf-8")
            tampered_rb = json.loads(orig_rb)
            tampered_rb["arms"]["B"]["prompt_sha256"] = "0" * 64
            rb_path.write_text(json.dumps(tampered_rb, indent=2), encoding="utf-8")
            rep = scaffolder.verify_trial_isolation(root)
            self.assertFalse(rep["ok"])
            self.assertTrue(any("runbook_and_prompt_hashes" in f for f in rep["failures"]))
            with redirect_stdout(io.StringIO()):
                self.assertEqual(scaffolder.main(["verify-isolation", "--root", str(root)]), 1)
            rb_path.write_text(orig_rb, encoding="utf-8")

            # 6. Inject leaked cases.json into Arm C
            leaked_cases = arm_c / "cases.json"
            leaked_cases.write_text("[]", encoding="utf-8")
            rep = scaffolder.verify_trial_isolation(root)
            self.assertFalse(rep["ok"])
            self.assertTrue(any("no_oracle_in_arms" in f for f in rep["failures"]))
            leaked_cases.unlink()

            # 7. Add a second git commit into Arm C
            if shutil.which("git"):
                (arm_c / "extra.txt").write_text("extra\n", encoding="utf-8")
                subprocess.run(["git", "add", "extra.txt"], cwd=arm_c, check=True, capture_output=True)
                subprocess.run(["git", "commit", "-m", "second commit"], cwd=arm_c, check=True, capture_output=True)
                rep = scaffolder.verify_trial_isolation(root)
                self.assertFalse(rep["ok"])
                self.assertTrue(any("single_commit_git_history" in f for f in rep["failures"]))

    def test_record_trial_nullable_metrics_provenance_and_render_results(self) -> None:
        rt = _load_module("examples/real_transfer_trial/record_trial.py", "_test_v085_record_trial")
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "trials.jsonl"
            sha_code = "a" * 64
            sha_prompt = "b" * 64

            # Validation rejects half-specified tokens, bad record_kind, out-of-range scores, and bad sha256
            with self.assertRaises(ValueError):
                rt.record_trial_run(log, arm="B", model="Flash", sim_used=True, tasks_solved=5, tasks_total=10, attempts=2, input_tokens=100)
            with self.assertRaises(ValueError):
                rt.record_trial_run(log, arm="B", model="Flash", sim_used=True, tasks_solved=5, tasks_total=10, attempts=2, record_kind="synthetic")
            with self.assertRaises(ValueError):
                rt.record_trial_run(log, arm="B", model="Flash", sim_used=True, tasks_solved=5, tasks_total=10, attempts=2, baseline_score=1.2)
            with self.assertRaises(ValueError):
                rt.record_trial_run(log, arm="B", model="Flash", sim_used=True, tasks_solved=5, tasks_total=10, attempts=2, code_manifest_sha256="not-a-sha")

            # Record pilot_subagent run with unexposed tokens/cost/val_seconds -> stored as None, NEVER 0
            rec_b = rt.record_trial_run(
                log,
                arm="B",
                model="Flash",
                sim_used=True,
                tasks_solved=9,
                tasks_total=10,
                attempts=3,
                record_kind="pilot_subagent",
                trial_id="PILOT-N1",
                model_settings="subagent:flash",
                task_suite="workspace_triage_10",
                baseline_score=0.6,
                final_score=0.9,
                code_manifest_sha256=sha_code,
                prompt_sha256=sha_prompt,
            )
            self.assertIsNone(rec_b["input_tokens"])
            self.assertIsNone(rec_b["output_tokens"])
            self.assertIsNone(rec_b["total_tokens"])
            self.assertIsNone(rec_b["validation_seconds"])
            self.assertIsNone(rec_b["estimated_cost_usd"])
            self.assertIsNone(rec_b["cost_per_verified_change_usd"])
            self.assertEqual(rec_b["record_kind"], "pilot_subagent")
            self.assertEqual(rec_b["trial_id"], "PILOT-N1")

            # Summary renders "not collected" and separates human_trial vs pilot_subagent
            pilot_sum = rt.summarize_trial_runs(log, record_kind="pilot_subagent")
            self.assertEqual(pilot_sum["total_runs"], 1)
            self.assertEqual(pilot_sum["counts_by_record_kind"], {"human_trial": 0, "pilot_subagent": 1})
            self.assertIsNone(pilot_sum["arms"]["B"]["total_tokens"])
            self.assertIsNone(pilot_sum["arms"]["B"]["validation_seconds"])
            self.assertIn("not collected", pilot_sum["markdown_table"])

            human_sum = rt.summarize_trial_runs(log, record_kind="human_trial")
            self.assertEqual(human_sum["total_runs"], 0)
            self.assertEqual(human_sum["arms"]["B"]["runs"], 0)

            # render-results keeps Human-Run section _Pending_ while rendering Pilot section with provenance
            out_md_path = Path(tmp) / "rendered.md"
            with redirect_stdout(io.StringIO()):
                self.assertEqual(rt.main(["--log", str(log), "render-results", "--out", str(out_md_path)]), 0)
            md = out_md_path.read_text(encoding="utf-8")
            sec2, sec3 = md.split("## 3. AI-Orchestrated Pilot Observations")
            self.assertIn("_Pending_", sec2)
            self.assertNotIn("PILOT-N1", sec2)
            self.assertIn("PILOT-N1", sec3)
            self.assertIn("not collected", sec3)
            self.assertIn("0.600 -> 0.900", sec3)
            self.assertIn(sha_code[:12], sec3)
            self.assertIn(sha_prompt[:12], sec3)

            # Add a human_trial run and verify both sections render independently
            rt.record_trial_run(
                log,
                arm="C",
                model="HumanModelB",
                sim_used=False,
                tasks_solved=7,
                tasks_total=10,
                attempts=3,
                input_tokens=4000,
                output_tokens=1000,
                validation_seconds=12.5,
                estimated_cost_usd=0.07,
                record_kind="human_trial",
                trial_id="HUMAN-01",
                task_suite="workspace_triage_10",
            )
            md2 = rt.render_results_markdown(log, strict=True)
            sec2b, sec3b = md2.split("## 3. AI-Orchestrated Pilot Observations")
            self.assertIn("HUMAN-01", sec2b)
            self.assertNotIn("PILOT-N1", sec2b)
            self.assertIn("PILOT-N1", sec3b)
            self.assertNotIn("HUMAN-01", sec3b)

    def test_protocol_and_results_docs_cover_phase4_controls(self) -> None:
        proto = (REPO_ROOT / "examples" / "real_transfer_trial" / "PROTOCOL.md").read_text(encoding="utf-8")
        results = (REPO_ROOT / "examples" / "real_transfer_trial" / "RESULTS.md").read_text(encoding="utf-8")

        for token in (
            "Shared-CRSI SIM-History Hypothesis",
            "workspace_triage_10",
            "0.200",
            "CRSI_HOME",
            "CRSI_CONTROLLER_DIR",
            "TRIAL_RUNBOOK.json",
            "verify-isolation",
            "not collected",
            "pilot_subagent",
            "human_trial",
        ):
            self.assertIn(token, proto, f"PROTOCOL.md missing expected Phase 4 control detail: {token}")

        self.assertIn("## 2. Live Human-Run Cross-Model Transfer Trial", results)
        self.assertIn("## 3. AI-Orchestrated Pilot Observations", results)
        self.assertIn("_Pending_", results.split("## 3. AI-Orchestrated Pilot Observations")[0])


if __name__ == "__main__":
    unittest.main()
