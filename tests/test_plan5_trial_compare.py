"""Focused tests for Plan 5, Phase 5.4 — Matched Paired Comparator (`crsi_kit/trial_compare.py`)."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from crsi_kit.control_observer import append_observer_record, build_observer_record
from crsi_kit.trial_compare import (
    COMPARE_SCHEMA_NAME,
    INSUFFICIENT_EVIDENCE_LABEL,
    SUFFICIENT_EVIDENCE_LABEL,
    DuplicateRunError,
    compare_observer_logs,
    compare_trial_runs,
    format_comparison_markdown,
    normalize_evidence_tier,
)


def _make_run(
    *,
    task_id: str = "T01",
    arm: str = "arm_a_control",
    attempt_index: int = 1,
    protocol_version: str = "1.0",
    provider: str | None = "google",
    model_id: str | None = "gemini-4-neon",
    model_version: str | None = "2026-12",
    repo_commit_sha: str = "abc1234",
    evidence_tier: str = "held_out_repeated_runs",
    status: str = "completed",
    exclusion_reason: str | None = None,
    verified_passed: bool | None = True,
    verified_score: float | None = 1.0,
    wall_time_sec: float | None = 12.5,
    command_count: int = 3,
    repeat_error_count: int = 0,
    unreverted_regression: bool | None = False,
    actual_total_tokens: int | None = None,
    actual_cost_usd: float | None = None,
    estimated_tokens: int | None = None,
    run_id: str | None = None,
) -> dict:
    return build_observer_record(
        batch_id="batch_01",
        task_id=task_id,
        attempt_index=attempt_index,
        arm=arm,
        protocol_version=protocol_version,
        provider=provider,
        model_id=model_id,
        model_version=model_version,
        repo_commit_sha=repo_commit_sha,
        evidence_tier=evidence_tier,
        status=status,
        exclusion_reason=exclusion_reason,
        verified_passed=verified_passed,
        verified_score=verified_score,
        wall_time_sec=wall_time_sec,
        command_count=command_count,
        repeat_error_count=repeat_error_count,
        unreverted_regression=unreverted_regression,
        actual_total_tokens=actual_total_tokens,
        actual_cost_usd=actual_cost_usd,
        estimated_tokens=estimated_tokens,
        run_id=run_id,
    )


class TestPlan5TrialCompare(unittest.TestCase):
    def test_strict_6_field_matching_and_paired_deltas(self) -> None:
        records = [
            _make_run(
                task_id="T01",
                arm="arm_a_control",
                attempt_index=1,
                verified_passed=False,
                verified_score=0.5,
                wall_time_sec=20.0,
                repeat_error_count=3,
                unreverted_regression=True,
                actual_total_tokens=1000,
                actual_cost_usd=0.02,
                estimated_tokens=1100,
            ),
            _make_run(
                task_id="T01",
                arm="arm_a_control",
                attempt_index=2,
                verified_passed=True,
                verified_score=1.0,
                wall_time_sec=16.0,
                repeat_error_count=1,
                unreverted_regression=False,
                actual_total_tokens=800,
                actual_cost_usd=0.016,
                estimated_tokens=850,
            ),
            _make_run(
                task_id="T01",
                arm="arm_b_fts5",
                attempt_index=1,
                verified_passed=True,
                verified_score=1.0,
                wall_time_sec=14.0,
                repeat_error_count=1,
                unreverted_regression=False,
                actual_total_tokens=700,
                actual_cost_usd=0.014,
                estimated_tokens=720,
            ),
            _make_run(
                task_id="T01",
                arm="arm_b_fts5",
                attempt_index=2,
                verified_passed=True,
                verified_score=1.0,
                wall_time_sec=12.0,
                repeat_error_count=0,
                unreverted_regression=False,
                actual_total_tokens=600,
                actual_cost_usd=0.012,
                estimated_tokens=610,
            ),
            _make_run(
                task_id="T01",
                arm="arm_c_full_crsi",
                attempt_index=1,
                verified_passed=True,
                verified_score=1.0,
                wall_time_sec=10.0,
                repeat_error_count=0,
                unreverted_regression=False,
                actual_total_tokens=500,
                actual_cost_usd=0.01,
                estimated_tokens=520,
            ),
            _make_run(
                task_id="T01",
                arm="arm_c_full_crsi",
                attempt_index=2,
                verified_passed=True,
                verified_score=1.0,
                wall_time_sec=8.0,
                repeat_error_count=0,
                unreverted_regression=False,
                actual_total_tokens=500,
                actual_cost_usd=0.01,
                estimated_tokens=500,
            ),
        ]
        report = compare_trial_runs(records)
        self.assertEqual(report["schema"], COMPARE_SCHEMA_NAME)
        self.assertEqual(report["counts"]["matched_groups"], 1)
        self.assertEqual(report["counts"]["matched_tasks"], 1)
        self.assertEqual(report["counts"]["mismatched_groups"], 0)
        self.assertEqual(report["counts"]["unmatched_groups"], 0)

        arm_a = report["arm_summaries"]["arm_a_control"]
        arm_c = report["arm_summaries"]["arm_c_full_crsi"]
        self.assertEqual(arm_a["verified_passed"]["true_count"], 1)
        self.assertEqual(arm_a["verified_passed"]["observed"], 2)
        self.assertAlmostEqual(arm_a["verified_passed"]["rate"], 0.5)
        self.assertAlmostEqual(arm_c["verified_passed"]["rate"], 1.0)

        c_vs_a = report["pairwise_deltas"]["arm_c_full_crsi_vs_arm_a_control"]["deltas"]
        self.assertAlmostEqual(c_vs_a["verified_pass_rate_delta"]["mean"], 0.5)
        self.assertAlmostEqual(c_vs_a["repeat_error_count_mean_delta"]["mean"], -2.0)
        self.assertAlmostEqual(c_vs_a["actual_total_tokens_mean_delta"]["mean"], -400.0)
        self.assertAlmostEqual(c_vs_a["actual_cost_usd_mean_delta"]["mean"], -0.008)

    def test_refuses_pairing_on_any_mismatched_key_field(self) -> None:
        mismatches = [
            ("protocol_version", {"protocol_version": "2.0"}),
            ("provider", {"provider": "openai"}),
            ("model_id", {"model_id": "other-model"}),
            ("model_version", {"model_version": "2026-11"}),
            ("repo_commit_sha", {"repo_commit_sha": "def5678"}),
        ]
        for field_name, override in mismatches:
            with self.subTest(mismatch_field=field_name):
                rec_a = _make_run(task_id="T02", arm="arm_a_control", attempt_index=1)
                rec_c = _make_run(task_id="T02", arm="arm_c_full_crsi", attempt_index=1, **override)
                report = compare_trial_runs([rec_a, rec_c])
                self.assertEqual(report["counts"]["matched_groups"], 0)
                self.assertEqual(report["counts"]["unmatched_groups"], 2)
                self.assertEqual(report["counts"]["mismatched_groups"], 1)
                self.assertEqual(report["mismatched_groups"][0]["task_id"], "T02")
                self.assertEqual(report["mismatched_groups"][0]["differing_fields"], [field_name])
                self.assertEqual(report["evidence_label"], INSUFFICIENT_EVIDENCE_LABEL)
                self.assertTrue(
                    any("mismatched_groups_detected" in r for r in report["insufficiency_reasons"])
                )

    def test_explicit_exclusions_ignored_command_events_and_duplicate_guard(self) -> None:
        cmd_event = _make_run(task_id="T03", arm="arm_a_control", attempt_index=1)
        cmd_event["record_type"] = "command_event"
        cmd_event["command_argv"] = ["pytest"]
        cmd_event["exit_code"] = 0

        records = [
            cmd_event,
            _make_run(task_id="T03", arm="arm_a_control", attempt_index=1, run_id="run_a1"),
            _make_run(task_id="T03", arm="arm_c_full_crsi", attempt_index=1, run_id="run_c1"),
            _make_run(
                task_id="T03",
                arm="arm_b_fts5",
                attempt_index=1,
                status="timed_out",
                exclusion_reason="evaluator exceeded 30s cap",
                run_id="run_b1_timeout",
            ),
            _make_run(
                task_id="T03",
                arm="arm_a_control",
                attempt_index=2,
                status="rate_limited",
                exclusion_reason="HTTP 429 quota",
                run_id="run_a2_rl",
            ),
        ]
        report = compare_trial_runs(records)
        self.assertEqual(report["counts"]["ignored_command_events"], 1)
        self.assertEqual(report["counts"]["total_run_summaries"], 4)
        self.assertEqual(report["counts"]["exclusions"], 2)
        reasons = {e["run_id"]: (e["status"], e["exclusion_reason"]) for e in report["exclusions"]}
        self.assertEqual(reasons["run_b1_timeout"], ("timed_out", "evaluator exceeded 30s cap"))
        self.assertEqual(reasons["run_a2_rl"], ("rate_limited", "HTTP 429 quota"))

        # Duplicate run_id fails closed
        dup_id_a = _make_run(task_id="T03", arm="arm_a_control", attempt_index=1, run_id="same_id")
        dup_id_b = _make_run(task_id="T03", arm="arm_c_full_crsi", attempt_index=1, run_id="same_id")
        with self.assertRaises(DuplicateRunError):
            compare_trial_runs([dup_id_a, dup_id_b])

        # Duplicate (match_key, arm, attempt_index) fails closed
        slot_1 = _make_run(task_id="T03", arm="arm_a_control", attempt_index=1, run_id="id_1")
        slot_2 = _make_run(task_id="T03", arm="arm_a_control", attempt_index=1, run_id="id_2")
        with self.assertRaises(DuplicateRunError):
            compare_trial_runs([slot_1, slot_2])

    def test_null_telemetry_strictly_preserved_never_coerced_to_zero(self) -> None:
        rec_a = _make_run(
            task_id="T04",
            arm="arm_a_control",
            attempt_index=1,
            verified_passed=None,
            verified_score=None,
            wall_time_sec=None,
            unreverted_regression=None,
            actual_total_tokens=None,
            actual_cost_usd=None,
            estimated_tokens=400,
        )
        rec_c = _make_run(
            task_id="T04",
            arm="arm_c_full_crsi",
            attempt_index=1,
            verified_passed=None,
            verified_score=None,
            wall_time_sec=None,
            unreverted_regression=None,
            actual_total_tokens=None,
            actual_cost_usd=None,
            estimated_tokens=300,
        )
        report = compare_trial_runs([rec_a, rec_c])
        arm_a = report["arm_summaries"]["arm_a_control"]
        self.assertIsNone(arm_a["verified_passed"]["rate"])
        self.assertIsNone(arm_a["verified_score"]["mean"])
        self.assertIsNone(arm_a["wall_time_sec"]["mean"])
        self.assertIsNone(arm_a["unreverted_regression"]["rate"])
        self.assertIsNone(arm_a["actual_total_tokens"]["mean"])
        self.assertIsNone(arm_a["actual_total_tokens"]["sum"])
        self.assertIsNone(arm_a["actual_cost_usd"]["mean"])
        self.assertIsNone(arm_a["token_estimate_error"]["mean"])
        # Separate estimated_tokens channel works independently of null actual tokens
        self.assertEqual(arm_a["estimated_tokens"]["mean"], 400.0)

        deltas = report["pairwise_deltas"]["arm_c_full_crsi_vs_arm_a_control"]["deltas"]
        self.assertIsNone(deltas["actual_total_tokens_mean_delta"]["mean"])
        self.assertIsNone(deltas["actual_cost_usd_mean_delta"]["mean"])
        self.assertAlmostEqual(deltas["estimated_tokens_mean_delta"]["mean"], -100.0)

        # JSON serialization preserves null strictly
        dumped = json.loads(json.dumps(report, allow_nan=False))
        self.assertIsNone(dumped["arm_summaries"]["arm_a_control"]["actual_cost_usd"]["mean"])

    def test_evidence_tier_normalization_mixed_rollup_and_small_n_sufficiency(self) -> None:
        self.assertEqual(normalize_evidence_tier("human_trial"), "paired_human_trial")
        self.assertEqual(normalize_evidence_tier("pilot_subagent"), "dev_signal")
        self.assertEqual(normalize_evidence_tier("independent_qa"), "held_out_repeated_runs")
        self.assertEqual(normalize_evidence_tier("mechanism_test"), "mechanism_test")
        with self.assertRaises(ValueError):
            normalize_evidence_tier("made_up_tier")

        # Mixed tiers roll up conservatively to lowest observed tier
        mixed = [
            _make_run(task_id="T01", arm="arm_a_control", attempt_index=1, evidence_tier="paired_human_trial"),
            _make_run(task_id="T01", arm="arm_c_full_crsi", attempt_index=1, evidence_tier="dev_signal"),
        ]
        mixed_report = compare_trial_runs(mixed)
        self.assertEqual(mixed_report["evidence_tier"], "dev_signal")
        self.assertTrue(mixed_report["mixed_evidence_tiers"])
        self.assertEqual(mixed_report["evidence_label"], INSUFFICIENT_EVIDENCE_LABEL)

        # Full 10 tasks x K=2 held_out_repeated_runs with pinned model -> sufficient
        full_records = []
        for idx in range(1, 11):
            tid = f"T{idx:02d}"
            for attempt in (1, 2):
                full_records.append(_make_run(task_id=tid, arm="arm_a_control", attempt_index=attempt))
                full_records.append(_make_run(task_id=tid, arm="arm_c_full_crsi", attempt_index=attempt))
        full_report = compare_trial_runs(full_records)
        self.assertEqual(full_report["evidence_label"], SUFFICIENT_EVIDENCE_LABEL)
        self.assertTrue(full_report["is_sufficient"])
        self.assertEqual(full_report["insufficiency_reasons"], [])

        # Single-run K=1 on 10 tasks -> still insufficient
        single_run = [r for r in full_records if r["attempt_index"] == 1]
        single_report = compare_trial_runs(single_run)
        self.assertEqual(single_report["evidence_label"], INSUFFICIENT_EVIDENCE_LABEL)
        self.assertTrue(any("attempts_per_arm_below_minimum" in r for r in single_report["insufficiency_reasons"]))

        # Unpinned model metadata -> flagged insufficient (and refused when require_pinned_model=True)
        unpinned = [
            _make_run(task_id=f"T{idx:02d}", arm=arm, attempt_index=att, model_version=None)
            for idx in range(1, 11)
            for att in (1, 2)
            for arm in ("arm_a_control", "arm_c_full_crsi")
        ]
        unpinned_report = compare_trial_runs(unpinned)
        self.assertTrue(unpinned_report["unpinned_model_metadata"])
        self.assertEqual(unpinned_report["evidence_label"], INSUFFICIENT_EVIDENCE_LABEL)
        self.assertIn("unpinned_model_metadata", unpinned_report["insufficiency_reasons"])

        strict_unpinned = compare_trial_runs(unpinned, require_pinned_model=True)
        self.assertEqual(strict_unpinned["counts"]["matched_groups"], 0)
        self.assertEqual(strict_unpinned["counts"]["exclusions"], len(unpinned))

    def test_compare_observer_logs_and_markdown_in_isolated_crsi_home(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home_dir = root / "isolated_home"
            ctrl_dir = home_dir / ".crsi" / "controller"
            obs_dir = home_dir / ".crsi" / "observer"
            env_patch = {
                "CRSI_HOME": str(home_dir),
                "CRSI_CONTROLLER_DIR": str(ctrl_dir),
                "CRSI_OBSERVER_DIR": str(obs_dir),
            }
            with patch.dict("os.environ", env_patch, clear=False):
                log_a = append_observer_record(
                    _make_run(task_id="T05", arm="arm_a_control", attempt_index=1, actual_cost_usd=None),
                    filename="arm_a.jsonl",
                )
                log_c = append_observer_record(
                    _make_run(task_id="T05", arm="arm_c_full_crsi", attempt_index=1, actual_cost_usd=None),
                    filename="arm_c.jsonl",
                )
                report = compare_observer_logs([log_a, log_c])
                self.assertEqual(report["source_files"], ["arm_a.jsonl", "arm_c.jsonl"])
                self.assertEqual(report["counts"]["matched_groups"], 1)
                md = format_comparison_markdown(report)
                self.assertIn("descriptive / insufficient evidence", md)
                self.assertIn("null (0/1)", md)
                self.assertIn("arm_a_control", md)
                self.assertIn("arm_c_full_crsi", md)


if __name__ == "__main__":
    unittest.main()
