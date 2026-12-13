"""Plan 9 Phase 9.4 extraction contract tests for crsi_kit.gate_persistence.

Verifies the canonical crsi_kit.gate_persistence subsystem boundary,
identity-preserving re-exports on crsi_kit.loop_runner, module size/stdlib
bounds, pure side-effect-free verdict evaluation, and identical SIM ledger /
event stream / result outputs across tamper, fast short-circuit, and full eval
decision persistence flows.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
import sys
import tempfile
import unittest

import crsi_kit.gate_persistence as gate_persistence
import crsi_kit.loop_runner as loop_runner
from crsi_kit.evaluator_contract import EvalResult
from crsi_kit.events import EVENTS_FILENAME
from crsi_kit.sim_store import init_ledger, load_ledger

try:
    from tests._test_isolation import IsolatedCRSITestCase
except ImportError:
    from _test_isolation import IsolatedCRSITestCase


REPO_ROOT = Path(__file__).resolve().parent.parent


def _read_events(root: Path) -> list[dict]:
    p = root / EVENTS_FILENAME
    if not p.exists():
        return []
    return [json.loads(ln) for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]


class TestPlan9GatePersistenceExtract(IsolatedCRSITestCase):
    """Lock the Plan 9 Phase 9.4 gate_persistence extraction and compatibility re-exports."""

    def test_public_all_and_canonical_module_ownership(self) -> None:
        expected = {
            "DecisionContext",
            "GateVerdict",
            "VALID_GATES",
            "_fast_eval_regressed",
            "_resolve_gate",
            "assess_integrity_tamper",
            "build_fast_short_circuit_notes",
            "build_full_decision_notes",
            "evaluate_gate_verdict",
            "persist_fast_short_circuit_rejection",
            "persist_full_eval_decision",
            "persist_tamper_rejection",
        }
        self.assertEqual(set(gate_persistence.__all__), expected)
        for name in expected:
            self.assertTrue(hasattr(gate_persistence, name), f"Missing export: {name}")
            obj = getattr(gate_persistence, name)
            if callable(obj):
                self.assertEqual(
                    obj.__module__,
                    "crsi_kit.gate_persistence",
                    f"Expected canonical __module__='crsi_kit.gate_persistence' for {name}, got {obj.__module__!r}",
                )

    def test_loop_runner_preserves_object_identity_for_all_gate_persistence_symbols(self) -> None:
        for name in gate_persistence.__all__:
            self.assertIs(
                getattr(loop_runner, name),
                getattr(gate_persistence, name),
                f"crsi_kit.loop_runner.{name} drifted from crsi_kit.gate_persistence.{name}",
            )
        self.assertEqual(gate_persistence.VALID_GATES, ("auto", "improve", "no-regress"))

    def test_module_size_and_zero_non_stdlib_dependencies(self) -> None:
        mod_path = REPO_ROOT / "crsi_kit" / "gate_persistence.py"
        text = mod_path.read_text(encoding="utf-8")
        line_count = len(text.splitlines())
        self.assertLessEqual(
            line_count,
            450,
            f"crsi_kit/gate_persistence.py has {line_count} lines (must be <= 450)",
        )
        tree = ast.parse(text, filename=str(mod_path))
        stdlib = sys.stdlib_module_names
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    self.assertTrue(
                        top in stdlib or top == "crsi_kit",
                        f"Non-stdlib import in gate_persistence.py: {alias.name}",
                    )
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".")[0]
                self.assertTrue(
                    top in stdlib or top == "crsi_kit",
                    f"Non-stdlib import in gate_persistence.py: {node.module}",
                )

    def test_pure_gate_verdict_and_tamper_assessment_are_deterministic(self) -> None:
        ok_candidate = EvalResult(score=0.9, exit_code=0, summary="ok", stdout="", stderr="", passed=True)
        v_improve_pass = gate_persistence.evaluate_gate_verdict(ok_candidate, 0.8, "improve")
        self.assertTrue(v_improve_pass.passed_gate)
        self.assertEqual(v_improve_pass.verdict, "Accepted")

        v_improve_tie = gate_persistence.evaluate_gate_verdict(ok_candidate, 0.9, "improve")
        self.assertFalse(v_improve_tie.passed_gate)
        self.assertEqual(v_improve_tie.verdict, "Rejected")

        v_noregress_tie = gate_persistence.evaluate_gate_verdict(ok_candidate, 0.9, "no-regress")
        self.assertTrue(v_noregress_tie.passed_gate)
        self.assertEqual(v_noregress_tie.verdict, "Accepted")

        blocked = EvalResult(
            score=1.0, exit_code=0, summary="blocked", stdout="", stderr="", passed=True, blocking_failures=["sec_fail"]
        )
        v_blocked = gate_persistence.evaluate_gate_verdict(blocked, 0.5, "improve")
        self.assertFalse(v_blocked.passed_gate)
        self.assertTrue(v_blocked.has_blocking)
        self.assertEqual(v_blocked.verdict, "Rejected")

        failed_flag = EvalResult(score=1.0, exit_code=0, summary="explicit fail", stdout="", stderr="", passed=False)
        self.assertEqual(
            gate_persistence.evaluate_gate_verdict(failed_flag, 0.5, "improve").verdict,
            "Rejected",
        )

        with self.assertRaises(ValueError):
            gate_persistence.evaluate_gate_verdict(ok_candidate, 0.5, "auto")

        tamper_block = gate_persistence.assess_integrity_tamper(
            ["eval_suite/eval.py"], ["tests/test_a.py"], allow_eval_change=False
        )
        self.assertEqual(tamper_block["block_tags"], ["evaluator_tampered", "test_tampered"])
        self.assertFalse(tamper_block["eval_changed"])
        self.assertIn("Evaluator/test integrity violation", tamper_block["tamper_summary"])

        tamper_allowed = gate_persistence.assess_integrity_tamper(
            ["eval_suite/eval.py"], [], allow_eval_change=True
        )
        self.assertEqual(tamper_allowed["tampered_all"], [])
        self.assertTrue(tamper_allowed["eval_changed"])

    def test_persistence_boundary_writes_expected_ledger_events_and_result(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "proj"
            root.mkdir()
            ledger_path = init_ledger(root, project_name="GateTest", stacks=["python"])
            ctx = gate_persistence.DecisionContext(
                root=root,
                ledger_path=ledger_path,
                problem_id="P9_4_PERSIST",
                stack_tags=["python"],
                model="test-model",
                context="unit test",
                target_display="app.py",
                rationale="Improve app score",
                predicted_outcome="Score rises to 1.0",
                baseline_score=0.5,
                effective_gate="improve",
                changed_count=1,
                total_lines_added=3,
                total_lines_removed=1,
                unexpected_changes={"modified": [], "created": [], "deleted": []},
                recovery_summary={"reverted": False, "restored_files": [], "cleaned_created_files": []},
                global_log=False,
            )
            candidate = EvalResult(
                score=1.0, exit_code=0, summary="all green", stdout="", stderr="", duration_ms=12, passed=True
            )
            verdict = gate_persistence.evaluate_gate_verdict(candidate, 0.5, "improve")
            res = gate_persistence.persist_full_eval_decision(
                ctx,
                gate_verdict=verdict,
                candidate=candidate,
                reverted=False,
                eval_changed=False,
                changed_evaluators=[],
                changed_tests=[],
                cache_hit=False,
                fast_duration_ms=4,
                effective_legacy_eval=False,
                exec_policy={"execution_mode": "host-argv"},
            )
            self.assertEqual(res["verdict"], "Accepted")
            self.assertAlmostEqual(res["score_delta"], 0.5)
            self.assertEqual(res["eval_tier"], "full")
            self.assertFalse(res["short_circuited"])
            self.assertEqual(res["fast_eval_duration_ms"], 4)

            entries = load_ledger(ledger_path)["entries"]
            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0]["verdict"], "Accepted")
            self.assertEqual(entries[0]["gate"], "improve")
            self.assertEqual(entries[0]["notes"], "Kept candidate edit (gate=improve).")

            events = _read_events(root)
            self.assertEqual(len(events), 1)
            self.assertEqual((events[0]["stage"], events[0]["event_type"]), ("decision", "accepted"))


if __name__ == "__main__":
    unittest.main()
