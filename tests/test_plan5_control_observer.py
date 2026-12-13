"""Focused unit tests for Plan 5 Phase 5.1: Observer Schema & Isolated Storage."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from crsi_kit import control_observer as co
from crsi_kit import convo_store, gist_store, memory_index, rule_store, sim_store


class ControlObserverSchemaAndStorageTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.isolated_home = self.root / "isolated_home"
        self.isolated_home.mkdir(parents=True, exist_ok=True)
        self._env_patch = mock.patch.dict(
            os.environ,
            {
                "CRSI_HOME": str(self.isolated_home),
                "CRSI_CONTROLLER_DIR": str(self.isolated_home / ".crsi" / "controller"),
            },
            clear=False,
        )
        self._env_patch.start()
        os.environ.pop(co.OBSERVER_DIR_ENV_VAR, None)

    def tearDown(self) -> None:
        self._env_patch.stop()
        self._tmp.cleanup()

    def test_nullable_token_and_cost_fields_never_coerce_to_zero(self) -> None:
        rec = co.build_observer_record(
            batch_id="batch-001",
            task_id="T01",
            attempt_index=1,
            arm="arm_a_control",
            repo_commit_sha="abc1234",
            estimated_tokens=1200,
        )
        self.assertIsNone(rec["actual_input_tokens"])
        self.assertIsNone(rec["actual_output_tokens"])
        self.assertIsNone(rec["actual_total_tokens"])
        self.assertIsNone(rec["actual_tokens"])
        self.assertIsNone(rec["actual_cost_usd"])
        self.assertEqual(rec["estimated_tokens"], 1200)
        self.assertIsNone(rec["token_estimate_error"])
        self.assertTrue(rec["memory_reads_disabled"])
        self.assertEqual(rec["memory_reads_count"], 0)
        self.assertFalse(rec["raw_stdout_stderr_persisted"])

        log_path = co.append_observer_record(rec)
        raw_line = log_path.read_text(encoding="utf-8").strip()
        parsed = json.loads(raw_line)
        self.assertIsNone(parsed["actual_tokens"])
        self.assertIsNone(parsed["actual_total_tokens"])
        self.assertIsNone(parsed["actual_cost_usd"])
        self.assertIsNone(parsed["token_estimate_error"])
        self.assertIn('"actual_tokens": null', raw_line)
        self.assertIn('"actual_cost_usd": null', raw_line)

    def test_dual_channel_token_estimate_error_computed_only_when_actual_positive(self) -> None:
        rec = co.build_observer_record(
            batch_id="batch-002",
            task_id="T02",
            attempt_index=1,
            arm="arm_c_full_crsi",
            repo_commit_sha="def5678",
            actual_input_tokens=600,
            actual_output_tokens=400,
            actual_cost_usd=0.015,
            estimated_tokens=1250,
            verified_passed=True,
            verified_score=1.0,
            wall_time_sec=4.25,
        )
        self.assertEqual(rec["actual_total_tokens"], 1000)
        self.assertEqual(rec["actual_tokens"], 1000)
        self.assertAlmostEqual(rec["token_estimate_error"], 0.25, places=6)

        # When actual_total_tokens is 0, token_estimate_error must stay None
        zero_actual = co.build_observer_record(
            batch_id="batch-002",
            task_id="T02",
            attempt_index=2,
            arm="arm_b_fts5",
            repo_commit_sha="def5678",
            actual_total_tokens=0,
            estimated_tokens=500,
        )
        self.assertIsNone(zero_actual["token_estimate_error"])

        # Fabricating a non-null token_estimate_error when actual is null must fail closed
        with self.assertRaises(ValueError):
            co.build_observer_record(
                batch_id="batch-002",
                task_id="T02",
                attempt_index=3,
                arm="arm_a_control",
                repo_commit_sha="def5678",
                estimated_tokens=500,
                token_estimate_error=0.1,
            )

    def test_fail_closed_validation_rejects_bad_types_nan_and_arm_a_memory_reads(self) -> None:
        base = dict(
            batch_id="batch-003",
            task_id="T03",
            attempt_index=1,
            arm="arm_a_control",
            repo_commit_sha="111aaaa",
        )
        with self.assertRaises(ValueError):
            co.build_observer_record(**base, memory_reads_disabled=False)
        with self.assertRaises(ValueError):
            co.build_observer_record(**base, memory_reads_count=1)
        with self.assertRaises(ValueError):
            co.build_observer_record(**base, verified_score=math.nan)
        with self.assertRaises(ValueError):
            co.build_observer_record(**base, verified_score=1.5)
        with self.assertRaises(ValueError):
            co.build_observer_record(**base, actual_cost_usd=math.inf)
        with self.assertRaises(ValueError):
            co.build_observer_record(**base, actual_tokens=True)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            co.build_observer_record(**base, wall_time_sec=False)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            co.build_observer_record(**base, status="timed_out")

        aborted = co.build_observer_record(
            **base,
            status="timed_out",
            exclusion_reason="evaluator exceeded 30s timeout",
        )
        self.assertEqual(aborted["status"], "timed_out")
        self.assertEqual(aborted["exclusion_reason"], "evaluator exceeded 30s timeout")

    def test_append_only_jsonl_durability_and_fail_loud_corruption(self) -> None:
        r1 = co.build_observer_record(
            batch_id="batch-004",
            task_id="T04",
            attempt_index=1,
            arm="arm_a_control",
            repo_commit_sha="222bbbb",
        )
        r2 = co.build_observer_record(
            batch_id="batch-004",
            task_id="T04",
            attempt_index=2,
            arm="arm_a_control",
            repo_commit_sha="222bbbb",
        )
        p1 = co.append_observer_record(r1)
        p2 = co.append_observer_record(r2)
        self.assertEqual(p1, p2)
        self.assertTrue(p1.resolve().is_relative_to(self.isolated_home.resolve()))

        loaded = co.load_observer_records(p1)
        self.assertEqual(len(loaded), 2)
        self.assertEqual([r["run_id"] for r in loaded], [r1["run_id"], r2["run_id"]])

        with p1.open("a", encoding="utf-8") as fh:
            fh.write("{not-valid-json\n")
        with self.assertRaises(co.ObserverCorruptRecordError) as ctx:
            co.load_observer_records(p1)
        self.assertEqual(ctx.exception.line_number, 3)

    def test_isolated_storage_paths_and_canonical_store_guard(self) -> None:
        custom_dir = self.root / "custom_observer_out"
        with mock.patch.dict(os.environ, {co.OBSERVER_DIR_ENV_VAR: str(custom_dir)}):
            resolved = co.resolve_observer_dir()
            self.assertEqual(resolved, custom_dir.resolve())

        explicit_dir = self.root / "explicit_out"
        self.assertEqual(co.resolve_observer_dir(output_dir=explicit_dir), explicit_dir.resolve())

        for forbidden in ("sim_ledger.json", "lessons.jsonl", "CONVERSATION_LOG.jsonl", "../escape.jsonl"):
            with self.assertRaises(ValueError):
                co.observer_log_path(output_dir=explicit_dir, filename=forbidden)

        ctrl_env = co.build_control_env(isolated_home=self.isolated_home, output_dir=explicit_dir)
        self.assertEqual(ctrl_env["CRSI_HOME"], str(self.isolated_home.resolve()))
        self.assertEqual(ctrl_env["CRSI_OBSERVER_DIR"], str(explicit_dir.resolve()))
        self.assertEqual(ctrl_env["CRSI_CONTROL_MODE"], "1")
        self.assertTrue(ctrl_env["CRSI_CONTROLLER_DIR"].startswith(str(self.isolated_home.resolve())))

    def test_zero_memory_layer_reads_in_arm_a_control_mode(self) -> None:
        crsi_dir = self.isolated_home / ".crsi"
        crsi_dir.mkdir(parents=True, exist_ok=True)
        (crsi_dir / "lessons.jsonl").write_text('{"trap":"TRAP_LESSONS_MARKER"}\n', encoding="utf-8")
        (self.root / "sim_ledger.json").write_text('{"trap":"TRAP_LEDGER_MARKER"}', encoding="utf-8")
        (self.root / "CONVERSATION_LOG.jsonl").write_text('{"trap":"TRAP_CONVO_MARKER"}\n', encoding="utf-8")

        def _forbid(*args: object, **kwargs: object) -> None:
            raise AssertionError("Memory layer must never be read in Arm A control mode")

        with (
            mock.patch.object(sim_store, "load_ledger", side_effect=_forbid),
            mock.patch.object(convo_store, "load_conversations", side_effect=_forbid),
            mock.patch.object(rule_store, "load_rules", side_effect=_forbid),
            mock.patch.object(gist_store, "load_gists", side_effect=_forbid),
            mock.patch.object(memory_index, "search_memories", side_effect=_forbid),
            mock.patch.object(memory_index, "search_unified_memories", side_effect=_forbid),
        ):
            rec = co.build_observer_record(
                batch_id="batch-trap",
                task_id="T08",
                attempt_index=1,
                arm="arm_a_control",
                repo_commit_sha="333cccc",
            )
            log_path = co.append_observer_record(rec)
            loaded = co.load_observer_records(log_path)

        self.assertEqual(len(loaded), 1)
        content = log_path.read_text(encoding="utf-8")
        self.assertNotIn("TRAP_LESSONS_MARKER", content)
        self.assertNotIn("TRAP_LEDGER_MARKER", content)
        self.assertNotIn("TRAP_CONVO_MARKER", content)


if __name__ == "__main__":
    unittest.main()
