"""Tests for AEGL Ticket 3.1: Quarantined Candidate Store & Post-Task Proposer Hook."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import tempfile
import unittest

from crsi_kit.aegl_candidates import (
    DEFAULT_TTL_DAYS,
    candidates_path_for,
    check_candidate_exit_eligibility,
    draft_candidate_from_outcome,
    emit_post_task_candidate,
    load_candidates,
    record_candidate,
    validate_candidate,
)
from crsi_kit.aegl_feed import build_aegl_feed
from crsi_kit.gate_persistence import DecisionContext, GateVerdict, persist_full_eval_decision
from crsi_kit.evaluator_contract import EvalResult
from crsi_kit.sim_store import append_entry, init_ledger
from crsi_kit.status import build_status


def _seed_project(root: Path, *, with_holdout: bool = True) -> tuple[Path, str, str, str]:
    ledger_path = init_ledger(root, project_name="demo_proj", stacks=["python"])
    e1 = append_entry(
        ledger_path,
        {
            "problem_id": "CONV_FIX_1",
            "stack_tags": ["python"],
            "model": "test",
            "context": "ctx",
            "target": "src/app.py",
            "rationale": "preserve trailing newline on export",
            "predicted_outcome": "pass",
            "observed_outcome": "5/5 passed",
            "baseline_score": 0.8,
            "candidate_score": 1.0,
            "verdict": "Accepted",
        },
    )
    e2 = append_entry(
        ledger_path,
        {
            "problem_id": "CONV_FIX_2",
            "stack_tags": ["python"],
            "model": "test",
            "context": "ctx",
            "target": "src/app.py",
            "rationale": "preserve trailing newline on export",
            "predicted_outcome": "pass",
            "observed_outcome": "5/5 passed",
            "baseline_score": 0.9,
            "candidate_score": 1.0,
            "verdict": "Accepted",
        },
    )
    e3 = append_entry(
        ledger_path,
        {
            "problem_id": "CONV_FIX_3",
            "stack_tags": ["python"],
            "model": "test",
            "context": "ctx",
            "target": "src/app.py",
            "rationale": "newline broke binary fixture",
            "predicted_outcome": "pass",
            "observed_outcome": "failed",
            "baseline_score": 1.0,
            "candidate_score": 0.5,
            "verdict": "Rejected",
        },
    )
    if with_holdout:
        manifest_dir = root / "examples" / "aegl_bench"
        manifest_dir.mkdir(parents=True, exist_ok=True)
        manifest = {
            "manifest_id": "test_manifest",
            "manifest_version": "1.0.0",
            "split_hashes": {"train": "aaa", "holdout": "bbb"},
            "tasks": [
                {"task_id": "TR-OK-01", "split": "train", "answer_tokens": ["TRAIN_TOK_99"]},
                {"task_id": "HO-SECRET-01", "split": "holdout", "answer_tokens": ["SECRET_HO_TOKEN"]},
            ],
        }
        (manifest_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return ledger_path, e1["id"], e2["id"], e3["id"]


def _valid_raw(sim_id: str, **overrides: object) -> dict[str, object]:
    data: dict[str, object] = {
        "when": "when exporting UTF-8 text files",
        "action": "preserve a single trailing LF newline",
        "rationale": "matches repo formatting tests",
        "scope": {"stack_tags": ["python"], "path_patterns": ["src/*.py"]},
        "exceptions": ["binary fixture files"],
        "supporting_sim_ids": [sim_id],
        "contradictory_sim_ids": [],
        "expected_behavior": "export tests pass with zero EOF diff failures",
        "ttl_days": DEFAULT_TTL_DAYS,
    }
    data.update(overrides)
    return data


class TestAeglCandidates(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._root = Path(self._tmp.name) / "proj"
        self._home = Path(self._tmp.name) / "home"
        self._root.mkdir(parents=True)
        self._home.mkdir(parents=True)
        self._old_crsi_home = os.environ.get("CRSI_HOME")
        os.environ["CRSI_HOME"] = str(self._home)
        self._ledger, self._s1, self._s2, self._s3 = _seed_project(self._root)

    def tearDown(self) -> None:
        if self._old_crsi_home is None:
            os.environ.pop("CRSI_HOME", None)
        else:
            os.environ["CRSI_HOME"] = self._old_crsi_home
        self._tmp.cleanup()

    def test_schema_and_forced_quarantine(self) -> None:
        cand = validate_candidate(
            _valid_raw(self._s1, status="active"),
            project_dir=self._root,
        )
        self.assertEqual(cand["status"], "quarantined")
        self.assertEqual(cand["verification_status"], "unverified_candidate")
        self.assertEqual(cand["scope_authority"], "quarantined_candidate")
        self.assertFalse(cand["has_conflict"])
        for req in (
            "when",
            "action",
            "rationale",
            "scope",
            "exceptions",
            "supporting_sim_ids",
            "contradictory_sim_ids",
            "expected_behavior",
            "ttl_days",
            "expires_at",
        ):
            self.assertIn(req, cand)

    def test_missing_required_fields_rejected(self) -> None:
        for field in ("when", "action", "rationale", "expected_behavior", "exceptions", "scope"):
            bad = _valid_raw(self._s1)
            bad.pop(field)
            with self.assertRaises(ValueError, msg=f"Expected failure for missing {field}"):
                validate_candidate(bad, project_dir=self._root)

    def test_self_rationale_only_rejected(self) -> None:
        bad = _valid_raw(self._s1, supporting_sim_ids=[], contradictory_sim_ids=[])
        with self.assertRaisesRegex(ValueError, "self-rationale-only"):
            validate_candidate(bad, project_dir=self._root)

    def test_sanitization_and_relative_path_guards(self) -> None:
        with self.assertRaises(ValueError):
            validate_candidate(_valid_raw(self._s1, rationale="email me at alice@example.com"), project_dir=self._root)
        with self.assertRaises(ValueError):
            validate_candidate(
                _valid_raw(self._s1, scope={"stack_tags": ["python"], "path_patterns": ["../secret.py"]}),
                project_dir=self._root,
            )
        with self.assertRaises(ValueError):
            validate_candidate(
                _valid_raw(self._s1, scope={"stack_tags": ["python"], "path_patterns": ["C:\\Users\\bob\\x.py"]}),
                project_dir=self._root,
            )

    def test_size_caps_enforced(self) -> None:
        with self.assertRaisesRegex(ValueError, "size cap"):
            validate_candidate(_valid_raw(self._s1, rationale="x" * 600), project_dir=self._root)

    def test_inv02_holdout_ref_and_answer_token_refused(self) -> None:
        with self.assertRaisesRegex(ValueError, "INV-02"):
            validate_candidate(_valid_raw(self._s1, rationale="learned from HO-SECRET-01"), project_dir=self._root)
        with self.assertRaisesRegex(ValueError, "INV-02"):
            validate_candidate(_valid_raw(self._s1, action="emit SECRET_HO_TOKEN"), project_dir=self._root)

    def test_inv07_executable_target_refused(self) -> None:
        with self.assertRaisesRegex(ValueError, "INV-07"):
            validate_candidate(
                _valid_raw(self._s1, scope={"stack_tags": ["python"], "path_patterns": ["crsi_kit/rule_store.py"]}),
                project_dir=self._root,
            )
        with self.assertRaisesRegex(ValueError, "INV-07"):
            validate_candidate(
                _valid_raw(self._s1, scope={"stack_tags": ["python"], "path_patterns": ["eval_suite/eval.py"]}),
                project_dir=self._root,
            )

    def test_unverified_sim_id_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "Unverified SIM provenance"):
            validate_candidate(_valid_raw("SIM-9999"), project_dir=self._root)

    def test_deduplication_and_conflict_retention(self) -> None:
        r1 = record_candidate(self._root, _valid_raw(self._s1))
        self.assertFalse(r1["deduplicated"])
        r2 = record_candidate(
            self._root,
            _valid_raw(self._s2, contradictory_sim_ids=[self._s3]),
        )
        self.assertTrue(r2["deduplicated"])
        rows = load_candidates(self._root)
        self.assertEqual(len(rows), 1)
        merged = rows[0]
        self.assertEqual(sorted(merged["supporting_sim_ids"]), sorted([self._s1, self._s2]))
        self.assertEqual(merged["contradictory_sim_ids"], [self._s3])
        self.assertTrue(merged["has_conflict"])
        self.assertEqual(merged["status"], "quarantined")

    def test_multi_evidence_minimum_and_expiry(self) -> None:
        single = record_candidate(self._root, _valid_raw(self._s1))["candidate"]
        check_single = check_candidate_exit_eligibility(single, project_dir=self._root)
        self.assertFalse(check_single["eligible_for_gate"])
        self.assertTrue(any("insufficient_supporting_evidence" in r for r in check_single["reasons"]))

        two_sup = record_candidate(self._root, _valid_raw(self._s1, supporting_sim_ids=[self._s1, self._s2]))["candidate"]
        check_two = check_candidate_exit_eligibility(two_sup, project_dir=self._root)
        self.assertTrue(check_two["eligible_for_gate"])

        future = datetime.now(timezone.utc) + timedelta(days=DEFAULT_TTL_DAYS + 5)
        check_exp = check_candidate_exit_eligibility(two_sup, project_dir=self._root, now=future)
        self.assertFalse(check_exp["eligible_for_gate"])
        self.assertIn("candidate_expired", check_exp["reasons"])

    def test_post_task_hook_opt_in_and_aegl_feed_compat(self) -> None:
        ctx_off = DecisionContext(
            root=self._root,
            ledger_path=self._ledger,
            problem_id="TASK_OFF",
            stack_tags=["python"],
            model="test",
            context="ctx",
            target_display="src/app.py",
            rationale="do not emit when flag false",
            predicted_outcome="pass",
            baseline_score=0.9,
            effective_gate="no-regress",
            changed_count=1,
            total_lines_added=2,
            total_lines_removed=1,
            unexpected_changes={},
            recovery_summary={},
            global_log=False,
            home_dir=self._home,
            emit_aegl_candidate=False,
        )
        res_off = persist_full_eval_decision(
            ctx_off,
            gate_verdict=GateVerdict(True, "Accepted", True, False, "no-regress"),
            candidate=EvalResult(1.0, 0, "ok", 10, [], [], True),
            reverted=False,
            eval_changed=False,
            changed_evaluators=(),
            changed_tests=(),
            cache_hit=False,
            fast_duration_ms=5,
            effective_legacy_eval=False,
            exec_policy={},
        )
        self.assertNotIn("aegl_candidate", res_off)
        self.assertFalse(candidates_path_for(self._root).exists())

        ctx_on = DecisionContext(**{**ctx_off.__dict__, "problem_id": "TASK_ON", "emit_aegl_candidate": True})
        res_on = persist_full_eval_decision(
            ctx_on,
            gate_verdict=GateVerdict(True, "Accepted", True, False, "no-regress"),
            candidate=EvalResult(1.0, 0, "ok", 10, [], [], True),
            reverted=False,
            eval_changed=False,
            changed_evaluators=(),
            changed_tests=(),
            cache_hit=False,
            fast_duration_ms=5,
            effective_legacy_eval=False,
            exec_policy={},
        )
        self.assertIsNotNone(res_on["aegl_candidate"])
        self.assertTrue(candidates_path_for(self._root).is_file())

        feed = build_aegl_feed(self._root, home_dir=self._home)
        self.assertEqual(feed["state"], "ok")
        self.assertEqual(feed["candidates"]["quarantined_count"], 1)
        self.assertEqual(feed["candidates"]["active_count"], 0)

    def test_done_check_active_crsi_status_returns_zero_unvalidated_candidates(self) -> None:
        draft = draft_candidate_from_outcome(
            {
                "id": self._s1,
                "problem_id": "CONV_FIX_1",
                "stack_tags": ["python"],
                "target": "src/app.py",
                "rationale": "preserve trailing newline",
                "observed_outcome": "5/5 passed",
                "verdict": "Accepted",
            }
        )
        record_candidate(self._root, draft)
        emit_post_task_candidate(
            self._root,
            {
                "id": self._s2,
                "problem_id": "CONV_FIX_2",
                "stack_tags": ["python"],
                "target": "src/app.py",
                "rationale": "avoid blank line spam",
                "observed_outcome": "5/5 passed",
                "verdict": "Accepted",
            },
        )
        self.assertEqual(len(load_candidates(self._root)), 2)

        snap = build_status(
            self._root,
            home_dir=self._home,
            probe=False,
            query="preserve trailing newline",
            include_unverified_candidates=False,
        )
        self.assertEqual(snap.get("active_rules") or [], [])
        self.assertEqual(snap.get("global_lessons") or [], [])
        self.assertNotIn("CAND-", json.dumps(snap))


if __name__ == "__main__":
    unittest.main()
