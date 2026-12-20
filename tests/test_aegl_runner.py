"""Unit and Runtime Done-Check tests for AEGL 3-Arm Paired Runner (Ticket 2.1)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from crsi_kit.aegl_feed import build_aegl_feed
from crsi_kit.aegl_runner import (
    DEFAULT_AEGL_ARMS,
    EXCL_BUDGET_EXCEEDED,
    EXCL_INFRA_TIMEOUT,
    EXCL_ISOLATION_BREACH,
    EXCL_MODEL_UNPINNED,
    EXCL_RATE_LIMIT,
    plan_arm_order,
    run_aegl_batch,
    snapshot_dir_digest,
)
from crsi_kit.trial_compare import extract_match_key

REPO_ROOT = Path(__file__).resolve().parent.parent
STAGE_A_MANIFEST = REPO_ROOT / "examples" / "aegl_bench" / "manifest.json"
PINNED_MODEL = {
    "provider": "google",
    "model_id": "gemini-neon",
    "model_version": "2026-12",
    "thinking_effort": "medium",
}


class TestAeglRunner(unittest.TestCase):
    def _write_fake_manifest(self, root: Path, *, num_tasks: int = 2) -> Path:
        tasks = []
        for idx in range(1, num_tasks + 1):
            tdir = root / "bench" / f"T-{idx:02d}"
            starter = tdir / "starter"
            starter.mkdir(parents=True, exist_ok=True)
            (starter / "solution.py").write_text("VALUE = 0\n", encoding="utf-8")
            (tdir / "test_oracle.py").write_text(
                "import unittest\nclass T(unittest.TestCase):\n    def test_ok(self):\n        self.assertTrue(True)\n",
                encoding="utf-8",
            )
            tasks.append(
                {
                    "task_id": f"T-{idx:02d}",
                    "split": "dev",
                    "test_cmd": "python -m unittest test_oracle.py",
                    "test_path": f"bench/T-{idx:02d}/test_oracle.py",
                    "starter_dir": f"bench/T-{idx:02d}/starter",
                    "license": "MIT",
                }
            )
        manifest_path = root / "manifest.json"
        manifest_path.write_text(
            json.dumps(
                {
                    "manifest_id": "fake_aegl_v1",
                    "manifest_version": "1.0.0",
                    "split_hashes": {"dev": "abc123"},
                    "split_counts": {"dev": num_tasks},
                    "leak_audit": {"leaks_detected": 0, "status": "passed"},
                    "tasks": tasks,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        return manifest_path

    def test_seeded_arm_order_is_deterministic_and_randomized(self) -> None:
        o1 = plan_arm_order("DV-CHK-01", 1, DEFAULT_AEGL_ARMS, seed=42)
        o2 = plan_arm_order("DV-CHK-01", 1, DEFAULT_AEGL_ARMS, seed=42)
        self.assertEqual(o1, o2)
        self.assertEqual(set(o1), set(DEFAULT_AEGL_ARMS))
        orders = {plan_arm_order(f"T-{i:02d}", k, DEFAULT_AEGL_ARMS, seed=42) for i in range(12) for k in (1, 2)}
        self.assertGreater(len(orders), 1)

    def test_paired_batch_match_keys_null_telemetry_and_live_feed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = self._write_fake_manifest(root, num_tasks=2)
            out_dir = root / ".crsi_aegl"
            seen_envs: list[dict[str, str]] = []

            def fake_exec(ctx: dict[str, object]) -> dict[str, object]:
                env = ctx["env"]
                assert isinstance(env, dict)
                seen_envs.append(dict(env))
                # Confirm per-arm isolated CRSI_HOME/CRSI_CONTROLLER_DIR are distinct
                return {
                    "run_status": "completed",
                    "verified_passed": ctx["arm"] != "no_sim",
                    "wall_time_sec": 0.12,
                    "command_count": 2,
                    "repeat_error_count": 0,
                    "unreverted_regression": False,
                    "actual_tokens": None,
                    "actual_cost_usd": None,
                    "estimated_tokens": 150,
                    "memory_reads_count": 0 if ctx["arm"] == "no_sim" else 3,
                }

            report = run_aegl_batch(
                project_dir=root,
                manifest_path=manifest,
                split="dev",
                attempts=2,
                seed=20261213,
                model_meta=PINNED_MODEL,
                output_dir=out_dir,
                agent_executor=fake_exec,
                repo_commit_sha="deadbeef",
                evidence_tier="agent_dev_signal",
            )
            self.assertEqual(report["status"], "completed")
            self.assertFalse(report["batch_invalidated"])
            self.assertEqual(report["total_records"], 12)
            self.assertEqual(len({e["CRSI_HOME"] for e in seen_envs}), 12)
            self.assertEqual(len({e["CRSI_CONTROLLER_DIR"] for e in seen_envs}), 12)

            runs_path = out_dir / "runs.jsonl"
            records = [json.loads(line) for line in runs_path.read_text(encoding="utf-8").splitlines() if line.strip()]
            self.assertEqual(len(records), 12)

            # Identical 6-field extract_match_key pairing per task across all 3 arms
            by_task: dict[str, list[dict[str, str | None]]] = {}
            for rec in records:
                mk = extract_match_key(rec)
                self.assertEqual(mk, rec["match_key"])
                by_task.setdefault(rec["task_id"], []).append(mk)
                self.assertIsNone(rec["actual_tokens"])
                self.assertIsNone(rec["actual_total_tokens"])
                self.assertIsNone(rec["actual_cost_usd"])
            for task_id, keys in by_task.items():
                self.assertEqual(len(keys), 6, msg=task_id)
                self.assertEqual(len({tuple(sorted(k.items())) for k in keys}), 1, msg=task_id)

            # Live aegl_feed.py ingestion verification
            shutil.copy2(manifest, out_dir / "manifest.json")
            feed = build_aegl_feed(root, aegl_dir=out_dir)
            self.assertEqual(feed["state"], "ok")
            self.assertFalse(feed["fail_closed"])
            self.assertTrue(feed["has_runs"])
            self.assertEqual(feed["runs"]["total_runs"], 12)
            self.assertEqual(feed["runs"]["arm_run_counts"], {"no_sim": 4, "current_sim": 4, "sham_candidate": 4})
            self.assertIsNone(feed["runs"]["telemetry"]["actual_tokens"])
            self.assertIsNone(feed["runs"]["telemetry"]["actual_cost_usd"])
            self.assertEqual(feed["runs"]["telemetry"]["estimated_tokens_total"], 1800)

    def test_cross_arm_canary_leak_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = self._write_fake_manifest(root, num_tasks=1)
            out_dir = root / ".crsi_aegl"
            leaked_token: dict[str, str] = {}

            def leaking_exec(ctx: dict[str, object]) -> dict[str, object]:
                arm = str(ctx["arm"])
                token = str(ctx["canary_token"])
                if not leaked_token:
                    leaked_token["val"] = token
                    leaked_token["src_arm"] = arm
                    return {"run_status": "completed", "verified_passed": True, "stdout": f"ok {arm}"}
                # Deliberately leak first arm's canary into second arm's stdout
                return {"run_status": "completed", "verified_passed": True, "stdout": f"leak {leaked_token['val']}"}

            report = run_aegl_batch(
                project_dir=root,
                manifest_path=manifest,
                split="dev",
                attempts=1,
                seed=7,
                model_meta=PINNED_MODEL,
                output_dir=out_dir,
                agent_executor=leaking_exec,
                repo_commit_sha="deadbeef",
            )
            self.assertEqual(report["status"], EXCL_ISOLATION_BREACH)
            self.assertTrue(report["batch_invalidated"])
            self.assertIn(EXCL_ISOLATION_BREACH, report["exclusion_counts"])
            records = [json.loads(line) for line in (out_dir / "runs.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertTrue(any(r["exclusion_code"] == EXCL_ISOLATION_BREACH and r["canary_detected"] for r in records))

    def test_unpinned_model_metadata_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = self._write_fake_manifest(root, num_tasks=1)
            out_dir = root / ".crsi_aegl"
            report = run_aegl_batch(
                project_dir=root,
                manifest_path=manifest,
                split="dev",
                attempts=1,
                model_meta={"provider": "google", "model_id": "", "model_version": None, "thinking_effort": "medium"},
                output_dir=out_dir,
                require_pinned_model=True,
                repo_commit_sha="deadbeef",
            )
            self.assertEqual(report["status"], EXCL_MODEL_UNPINNED)
            self.assertTrue(report["batch_invalidated"])
            self.assertIn(EXCL_MODEL_UNPINNED, report["exclusion_counts"])

    def test_rate_limit_retries_at_most_once_and_timeout_budget_recorded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = self._write_fake_manifest(root, num_tasks=1)
            out_dir = root / ".crsi_aegl"
            calls: dict[str, int] = {}

            def flaky_exec(ctx: dict[str, object]) -> dict[str, object]:
                arm = str(ctx["arm"])
                calls[arm] = calls.get(arm, 0) + 1
                if arm == "no_sim":
                    return {"run_status": "rate_limited", "exclusion_code": EXCL_RATE_LIMIT}
                if arm == "current_sim":
                    return {"run_status": "timed_out", "exclusion_code": EXCL_INFRA_TIMEOUT}
                return {"run_status": "completed", "verified_passed": True}

            report = run_aegl_batch(
                project_dir=root,
                manifest_path=manifest,
                split="dev",
                attempts=1,
                model_meta=PINNED_MODEL,
                output_dir=out_dir,
                agent_executor=flaky_exec,
                max_rate_limit_retries=1,
                repo_commit_sha="deadbeef",
            )
            # rate_limited retries at most once (2 total attempts); timed_out retries 0 times
            self.assertEqual(calls["no_sim"], 2)
            self.assertEqual(calls["current_sim"], 1)
            self.assertEqual(report["exclusion_counts"].get(EXCL_RATE_LIMIT), 1)
            self.assertEqual(report["exclusion_counts"].get(EXCL_INFRA_TIMEOUT), 1)

            # Budget cap emits EXCL_BUDGET_EXCEEDED without silent drop
            budget_dir = root / ".crsi_aegl_budget"
            b_report = run_aegl_batch(
                project_dir=root,
                manifest_path=manifest,
                split="dev",
                attempts=1,
                model_meta=PINNED_MODEL,
                output_dir=budget_dir,
                agent_executor=lambda ctx: {"run_status": "completed", "verified_passed": True},
                max_runs=1,
                repo_commit_sha="deadbeef",
            )
            self.assertEqual(b_report["status"], EXCL_BUDGET_EXCEEDED)
            self.assertEqual(b_report["exclusion_counts"].get(EXCL_BUDGET_EXCEEDED), 1)

    def test_clean_empty_home_host_crsi_unchanged_rule_0005(self) -> None:
        with tempfile.TemporaryDirectory() as fake_home_str, tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(fake_home_str)
            host_crsi = fake_home / ".crsi"
            before = snapshot_dir_digest(host_crsi)
            env = dict(os.environ)
            env.pop("CRSI_HOME", None)
            env.pop("CRSI_CONTROLLER_DIR", None)
            env.pop("CRSI_OBSERVER_DIR", None)
            env["HOME"] = str(fake_home)
            env["USERPROFILE"] = str(fake_home)
            env["PYTHONPATH"] = str(REPO_ROOT)

            out_dir = Path(tmp) / ".crsi_aegl"
            proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "crsi_kit.sim_cli",
                    "aegl-run",
                    "--manifest",
                    str(STAGE_A_MANIFEST),
                    "--split",
                    "dev",
                    "--task-id",
                    "DV-CHK-01",
                    "--attempts",
                    "1",
                    "--provider",
                    "google",
                    "--model-id",
                    "gemini-neon",
                    "--model-version",
                    "2026-12",
                    "--thinking-effort",
                    "medium",
                    "--output-dir",
                    str(out_dir),
                    "--json",
                ],
                env=env,
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr or proc.stdout)
            payload = json.loads(proc.stdout)
            self.assertTrue(payload["host_crsi_unchanged"])
            self.assertEqual(payload["total_records"], 3)
            after = snapshot_dir_digest(host_crsi)
            self.assertEqual(before, after)
            self.assertFalse(host_crsi.exists())

    def test_cli_fails_nonzero_on_unpinned_model(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / ".crsi_aegl"
            proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "crsi_kit.sim_cli",
                    "aegl-run",
                    "--manifest",
                    str(STAGE_A_MANIFEST),
                    "--split",
                    "dev",
                    "--task-id",
                    "DV-CHK-01",
                    "--output-dir",
                    str(out_dir),
                    "--json",
                ],
                env={**os.environ, "PYTHONPATH": str(REPO_ROOT)},
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(proc.returncode, 0)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["status"], EXCL_MODEL_UNPINNED)


if __name__ == "__main__":
    unittest.main()
