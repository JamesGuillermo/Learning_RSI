"""Plan 11 Phase 11.1 tests: Deterministic Auditable Scorecard Export (JSON/CSV/Markdown)."""

from __future__ import annotations

import csv
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from crsi_kit.control_observer import build_observer_record
from crsi_kit.scorecard_export import (
    NOT_ASSESSABLE,
    SCORECARD_CSV_COLUMNS,
    SCORECARD_SCHEMA_NAME,
    build_auditable_scorecard,
    export_scorecard_csv,
    export_scorecard_json,
    export_scorecard_markdown,
    write_scorecard_bundle,
)
from crsi_kit.sim_store import init_ledger

REPO_ROOT = Path(__file__).resolve().parents[1]
PLAN105_JSONL = (
    REPO_ROOT
    / "examples"
    / "cognitive_transfer_bench"
    / "plan10_results"
    / "plan10_replication_observer_runs.jsonl"
)


def _make_run(
    *,
    run_id: str,
    arm: str,
    task_id: str = "T-01",
    attempt_index: int = 1,
    status: str = "completed",
    verified_passed: bool | None = True,
    verified_score: float | None = 1.0,
    evidence_tier: str = "mechanism_test",
    wall_time_sec: float = 1.5,
    repeat_error_count: int = 0,
    unreverted_regression: bool | None = False,
    actual_total_tokens: int | None = None,
    actual_cost_usd: float | None = None,
    estimated_tokens: int | None = 400,
) -> dict:
    return build_observer_record(
        batch_id="batch_p11_1",
        run_id=run_id,
        arm=arm,
        task_id=task_id,
        attempt_index=attempt_index,
        protocol_version="v1.0",
        evidence_tier=evidence_tier,
        provider="test_provider",
        model_id="test_model",
        model_version="2026-12",
        repo_commit_sha="abc1234",
        status=status,
        exclusion_reason=(f"synthetic_{status}" if status != "completed" else None),
        verified_passed=verified_passed,
        verified_score=verified_score,
        wall_time_sec=wall_time_sec,
        repeat_error_count=repeat_error_count,
        unreverted_regression=unreverted_regression,
        actual_total_tokens=actual_total_tokens,
        actual_cost_usd=actual_cost_usd,
        estimated_tokens=estimated_tokens,
    )


def _write_jsonl(path: Path, records: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(rec, sort_keys=True, ensure_ascii=False) for rec in records]
    path.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
    return path


class TestPlan11ScorecardExport(unittest.TestCase):
    def test_module_size_under_450_lines(self) -> None:
        mod_path = REPO_ROOT / "crsi_kit" / "scorecard_export.py"
        line_count = len(mod_path.read_text(encoding="utf-8").splitlines())
        self.assertLess(line_count, 450, f"scorecard_export.py must stay < 450 lines (got {line_count})")

    def test_observer_scorecard_raw_counts_strict_nulls_and_anti_survivorship(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            init_ledger(root, project_name="demo")
            log_path = _write_jsonl(
                root / "logs" / "runs.jsonl",
                [
                    _make_run(run_id="r-a1", arm="arm_a_control", attempt_index=1, status="timed_out", verified_passed=None, verified_score=0.0, repeat_error_count=2),
                    _make_run(run_id="r-a2", arm="arm_a_control", attempt_index=2, status="rate_limited", verified_passed=None, verified_score=None),
                    _make_run(run_id="r-c1", arm="arm_c_full_crsi", attempt_index=1, status="completed", verified_passed=True, verified_score=1.0, repeat_error_count=0),
                    _make_run(run_id="r-c2", arm="arm_c_full_crsi", attempt_index=2, status="completed", verified_passed=True, verified_score=1.0, repeat_error_count=0),
                ],
            )
            extra = root / "docs" / "notes.md"
            extra.parent.mkdir(parents=True, exist_ok=True)
            extra.write_text("# Notes\n", encoding="utf-8")

            sc = build_auditable_scorecard(
                observer_logs=[log_path],
                project_dir=root,
                source_artifacts=[extra],
            )
            self.assertEqual(sc["schema"], SCORECARD_SCHEMA_NAME)
            self.assertEqual(sc["evidence_tier"], "mechanism_test")
            self.assertTrue(sc["inferential_stats_suppressed"])
            self.assertEqual(sc["anti_survivorship"]["timeout_count"], 1)
            self.assertEqual(sc["anti_survivorship"]["exclusions_count"], 1)
            self.assertEqual(len(sc["exclusions"]), 1)
            self.assertEqual(sc["exclusions"][0]["run_id"], "r-a2")

            by_arm = {r["arm"]: r for r in sc["arm_rows"]}
            # Anti-survivorship: timed_out counted as verified_passed=False -> 0/1
            self.assertEqual(by_arm["arm_a_control"]["solved_count"], 0)
            self.assertEqual(by_arm["arm_a_control"]["verified_observed"], 1)
            self.assertEqual(by_arm["arm_a_control"]["timeout_count"], 1)
            self.assertEqual(by_arm["arm_a_control"]["excluded_runs"], 1)
            # Strict null telemetry: never coerced to 0 or "pass"
            for field in (
                "actual_total_tokens_mean",
                "actual_tokens_per_solved_task",
                "actual_cost_usd_mean",
                "actual_cost_usd_per_solved_task",
                "token_estimate_mape",
            ):
                self.assertIsNone(by_arm["arm_c_full_crsi"][field])
            # Suppressed inferential fields remain strictly None
            for prow in sc["pairwise_rows"]:
                self.assertIsNone(prow["sign_test_p_value"])
                self.assertIsNone(prow["bootstrap_ci_low"])
                self.assertIsNone(prow["bootstrap_ci_high"])

            # Sanitized POSIX relative source links (no host personal paths)
            art_paths = [a["path"] for a in sc["source_artifacts"]]
            self.assertEqual(art_paths, ["docs/notes.md", "logs/runs.jsonl", "sim_ledger.json"])
            for art in sc["source_artifacts"]:
                self.assertTrue(art["exists"])
                self.assertEqual(len(art["sha256"]), 64)
                self.assertNotIn(":\\", art["path"])

            # JSON export preserves strict null
            json_text = export_scorecard_json(sc)
            self.assertNotIn("\r\n", json_text)
            parsed = json.loads(json_text)
            self.assertIsNone(parsed["arm_rows"][0]["actual_cost_usd_per_solved_task"])

            # CSV export: LF-only, None -> "", raw numerator/denominator columns present
            csv_text = export_scorecard_csv(sc)
            self.assertNotIn("\r\n", csv_text)
            reader = list(csv.DictReader(io.StringIO(csv_text)))
            self.assertEqual(tuple(reader[0].keys()), SCORECARD_CSV_COLUMNS)
            arm_c_csv = next(r for r in reader if r["arm"] == "arm_c_full_crsi")
            self.assertEqual(arm_c_csv["solved_count"], "2")
            self.assertEqual(arm_c_csv["verified_observed"], "2")
            self.assertEqual(arm_c_csv["actual_cost_usd_per_solved_task"], "")
            self.assertEqual(arm_c_csv["actual_tokens_per_solved_task"], "")
            self.assertEqual(arm_c_csv["evidence_tier"], "mechanism_test")

            # Markdown export: literal `null`, raw ratios, exclusions, and relative links
            md_text = export_scorecard_markdown(sc)
            self.assertNotIn("\r\n", md_text)
            self.assertIn("`null`", md_text)
            self.assertIn("0/1 (0.0%)", md_text)
            self.assertIn("2/2 (100.0%)", md_text)
            self.assertIn("r-a2", md_text)
            self.assertIn("[logs/runs.jsonl](logs/runs.jsonl)", md_text)

    def test_no_evidence_tier_laundering_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            log_mech = _write_jsonl(
                root / "mech.jsonl",
                [
                    _make_run(run_id="m1", arm="arm_a_control", evidence_tier="mechanism_test"),
                    _make_run(run_id="m2", arm="arm_c_full_crsi", evidence_tier="mechanism_test"),
                ],
            )
            for forbidden in ("dev_signal", "held_out_single_run", "held_out_repeated_runs", "paired_human_trial"):
                with self.assertRaises(ValueError) as ctx:
                    build_auditable_scorecard(
                        observer_logs=[log_mech],
                        project_dir=root,
                        include_ledger=False,
                        evidence_tier_override=forbidden,
                    )
                self.assertIn("tier laundering", str(ctx.exception).lower())

            # Downgrading a higher tier to a stricter/lower tier is allowed
            log_rep = _write_jsonl(
                root / "rep.jsonl",
                [
                    _make_run(run_id="h1", arm="arm_a_control", evidence_tier="held_out_repeated_runs"),
                    _make_run(run_id="h2", arm="arm_c_full_crsi", evidence_tier="held_out_repeated_runs"),
                ],
            )
            downgraded = build_auditable_scorecard(
                observer_logs=[log_rep],
                project_dir=root,
                include_ledger=False,
                evidence_tier_override="dev_signal",
            )
            self.assertEqual(downgraded["evidence_tier"], "dev_signal")
            self.assertTrue(downgraded["inferential_stats_suppressed"])

            # Ledger-only mode also forbids upgrading above dev_signal
            with self.assertRaises(ValueError):
                build_auditable_scorecard(
                    observer_logs=None,
                    project_dir=root,
                    include_ledger=False,
                    evidence_tier_override="held_out_repeated_runs",
                )
            fallback = build_auditable_scorecard(
                observer_logs=None,
                project_dir=root,
                include_ledger=False,
                evidence_tier_override="mechanism_test",
            )
            self.assertEqual(fallback["evidence_tier"], "mechanism_test")

    def test_cross_platform_byte_identical_determinism_and_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            log_path = _write_jsonl(
                root / "runs.jsonl",
                [
                    _make_run(run_id="r1", arm="arm_a_control", verified_passed=False, verified_score=0.0),
                    _make_run(run_id="r2", arm="arm_c_full_crsi", verified_passed=True, verified_score=1.0),
                ],
            )
            sc1 = build_auditable_scorecard(observer_logs=[log_path], project_dir=root, include_ledger=False)
            sc2 = build_auditable_scorecard(observer_logs=[log_path], project_dir=root, include_ledger=False)
            self.assertIsNone(sc1["generated_at"])

            out1 = root / "bundle1"
            out2 = root / "bundle2"
            write_scorecard_bundle(sc1, out1)
            write_scorecard_bundle(sc2, out2)

            for fname in ("scorecard.json", "scorecard.csv", "SCORECARD.md"):
                b1 = (out1 / fname).read_bytes()
                b2 = (out2 / fname).read_bytes()
                self.assertEqual(b1, b2, f"{fname} must be byte-identical across repeated runs")
                self.assertNotIn(b"\r\n", b1, f"{fname} must use strict LF line endings")

            # Injectable generated_at is preserved when explicitly passed
            sc_ts = build_auditable_scorecard(
                observer_logs=[log_path],
                project_dir=root,
                include_ledger=False,
                generated_at="2026-12-13T16:00:00+08:00",
            )
            self.assertEqual(sc_ts["generated_at"], "2026-12-13T16:00:00+08:00")
            self.assertIn("2026-12-13T16:00:00+08:00", export_scorecard_markdown(sc_ts))

    def test_ledger_only_not_assessable_contract(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            init_ledger(root, project_name="ledger_only")
            sc = build_auditable_scorecard(observer_logs=None, project_dir=root, include_ledger=True)
            self.assertEqual(sc["evidence_tier"], "dev_signal")
            self.assertTrue(sc["inferential_stats_suppressed"])
            self.assertIsNone(sc["anti_survivorship"]["timeout_count"])
            self.assertEqual(sc["arm_rows"], [])

            csv_rows = list(csv.DictReader(io.StringIO(export_scorecard_csv(sc))))
            self.assertEqual(len(csv_rows), 1)
            self.assertEqual(csv_rows[0]["arm"], NOT_ASSESSABLE)
            self.assertEqual(csv_rows[0]["solved_count"], "")
            self.assertEqual(csv_rows[0]["timeout_count"], "")
            self.assertIn(NOT_ASSESSABLE, export_scorecard_markdown(sc))

    def test_real_plan105_replication_jsonl_scorecard(self) -> None:
        if not PLAN105_JSONL.is_file():
            self.skipTest("Plan 10.5 replication JSONL not present")
        sc = build_auditable_scorecard(
            observer_logs=[PLAN105_JSONL],
            project_dir=REPO_ROOT,
            include_ledger=False,
            title="Plan 10.5 Independent Replication Scorecard",
        )
        self.assertEqual(sc["evidence_tier"], "mechanism_test")
        self.assertTrue(sc["inferential_stats_suppressed"])
        self.assertEqual(sc["anti_survivorship"]["timeout_count"], 0)
        self.assertEqual(sc["anti_survivorship"]["exclusions_count"], 0)

        by_arm = {r["arm"]: r for r in sc["arm_rows"]}
        self.assertEqual((by_arm["arm_a_control"]["solved_count"], by_arm["arm_a_control"]["verified_observed"]), (0, 16))
        self.assertEqual((by_arm["arm_b_fts5"]["solved_count"], by_arm["arm_b_fts5"]["verified_observed"]), (6, 16))
        self.assertEqual((by_arm["arm_c_full_crsi"]["solved_count"], by_arm["arm_c_full_crsi"]["verified_observed"]), (12, 16))
        self.assertIsNone(by_arm["arm_c_full_crsi"]["actual_cost_usd_per_solved_task"])
        self.assertIsNone(by_arm["arm_c_full_crsi"]["actual_tokens_per_solved_task"])
        self.assertEqual(
            sc["source_artifacts"][0]["path"],
            "examples/cognitive_transfer_bench/plan10_results/plan10_replication_observer_runs.jsonl",
        )

    def test_cli_scorecard_bundle_and_fail_closed_laundering(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "proj"
            home = Path(tmp) / "crsi_home"
            ctrl = Path(tmp) / "ctrl"
            root.mkdir()
            init_ledger(root, project_name="cli_demo")
            log_path = _write_jsonl(
                root / "obs.jsonl",
                [
                    _make_run(run_id="c1", arm="arm_a_control", verified_passed=False, verified_score=0.0),
                    _make_run(run_id="c2", arm="arm_c_full_crsi", verified_passed=True, verified_score=1.0),
                ],
            )
            env = os.environ.copy()
            env["CRSI_HOME"] = str(home)
            env["CRSI_CONTROLLER_DIR"] = str(ctrl)
            env["PYTHONPATH"] = str(REPO_ROOT)

            out_dir = root / "exports"
            proc = subprocess.run(
                [
                    sys.executable, "-m", "crsi_kit.sim_cli",
                    "--ledger", str(root / "sim_ledger.json"),
                    "scorecard",
                    "--observer-log", str(log_path),
                    "--out-dir", str(out_dir),
                ],
                cwd=str(root),
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            self.assertTrue((out_dir / "scorecard.json").is_file())
            self.assertTrue((out_dir / "scorecard.csv").is_file())
            self.assertTrue((out_dir / "SCORECARD.md").is_file())

            # Tier laundering attempt via CLI fails closed with exit code 1
            bad = subprocess.run(
                [
                    sys.executable, "-m", "crsi_kit.sim_cli",
                    "--ledger", str(root / "sim_ledger.json"),
                    "scorecard",
                    "--observer-log", str(log_path),
                    "--evidence-tier", "paired_human_trial",
                    "--json", "-",
                ],
                cwd=str(root),
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(bad.returncode, 1)
            self.assertIn("tier laundering", bad.stderr.lower())

    def test_anti_laundering_aegl_5_1_provenance_and_strict_nulls(self) -> None:
        """AEGL 5.1: prevent human_trial laundering across automated 10.4 QA and 11.4 agent runs."""
        p10_dir = REPO_ROOT / "examples" / "cognitive_transfer_bench" / "plan10_results"
        p11_dir = REPO_ROOT / "examples" / "real_transfer_trial"
        auto_log = p11_dir / "plan11_p11_4_automated_agent_trial.jsonl"
        human_log = p11_dir / "plan11_p11_4_human_trial.jsonl"
        auto_notes = p11_dir / "plan11_p11_4_automated_agent_notes.jsonl"
        qa_path = p10_dir / "plan10_p10_4_automated_qa_summary.json"
        if not (auto_log.is_file() and qa_path.is_file()):
            self.skipTest("AEGL 5.1 closure artifacts not present")

        # 1. Upgrading held_out_single_run to paired_human_trial / human_trial fails closed
        for forbidden in ("paired_human_trial", "human_trial"):
            with self.assertRaises(ValueError) as ctx:
                build_auditable_scorecard(
                    observer_logs=[auto_log],
                    project_dir=REPO_ROOT,
                    include_ledger=False,
                    evidence_tier_override=forbidden,
                )
            self.assertIn("tier laundering", str(ctx.exception).lower())

        # 2. Separate files, zero run_id overlap, strict null telemetry, honest tier
        human_rows = [json.loads(ln) for ln in human_log.read_text(encoding="utf-8").splitlines() if ln.strip()]
        auto_rows = [json.loads(ln) for ln in auto_log.read_text(encoding="utf-8").splitlines() if ln.strip()]
        note_rows = [json.loads(ln) for ln in auto_notes.read_text(encoding="utf-8").splitlines() if ln.strip()]
        self.assertEqual(len(human_rows), 2)
        self.assertTrue(all(r["evidence_tier"] == "paired_human_trial" for r in human_rows))
        self.assertEqual(len(auto_rows), 8)
        self.assertEqual(len(note_rows), 8)
        self.assertFalse({r["run_id"] for r in human_rows} & {r["run_id"] for r in auto_rows})
        for r in auto_rows:
            self.assertEqual(r["evidence_tier"], "held_out_single_run")
            self.assertNotEqual(r["evidence_tier"], "paired_human_trial")
            for nf in ("actual_input_tokens", "actual_output_tokens", "actual_total_tokens", "actual_tokens", "actual_cost_usd"):
                self.assertIsNone(r[nf], f"{r['run_id']}.{nf} must remain strictly null")
        for n in note_rows:
            self.assertEqual(n["aegl_evidence_tier"], "held_out_agent_trial")
            self.assertIs(n["human_verified"], False)
            self.assertEqual(n["session_actor"], "automated_agent")

        sc = build_auditable_scorecard(observer_logs=[auto_log], project_dir=REPO_ROOT, include_ledger=False)
        self.assertEqual(sc["evidence_tier"], "held_out_single_run")
        self.assertTrue(sc["inferential_stats_suppressed"])
        for row in sc["arm_rows"]:
            self.assertIsNone(row["actual_cost_usd_per_solved_task"])
            self.assertIsNone(row["actual_tokens_per_solved_task"])

        # 3. Plan 10.4 automated blinded QA keeps independent_agent_qa & not_assessable intact
        qa = json.loads(qa_path.read_text(encoding="utf-8"))
        self.assertEqual(qa["evidence_tier"], "independent_agent_qa")
        self.assertIs(qa["human_verified"], False)
        self.assertEqual(qa["human_scoring_status"], "pending")
        self.assertEqual(qa["blinding_audit"]["blinding_leaks_detected"], 0)
        self.assertEqual(qa["blinding_audit"]["auditor_tool_calls"], 0)
        self.assertEqual(qa["rater_count"], 2)
        for arm_data in qa["arms"].values():
            for na_dim in ("evidence_use", "maintainability", "causal_explanation"):
                self.assertEqual(arm_data[na_dim]["assessed_count"], 0)
                self.assertIsNone(arm_data[na_dim]["mean"])

        # 4. Sealed score sheets pass blinding leak check
        sys.path.insert(0, str(REPO_ROOT / "examples" / "cognitive_transfer_bench"))
        from plan10_blind_audit import assert_no_blinding_leaks
        for sname in ("plan10_auto_qa_sheet_a.json", "plan10_auto_qa_sheet_b.json"):
            assert_no_blinding_leaks(json.loads((p10_dir / sname).read_text(encoding="utf-8")), context=sname)


if __name__ == "__main__":
    unittest.main()
