"""v0.9.2 Step 2: Fault-injection verification gate, module-size ratchet, and 5-line card tests."""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

try:
    from tests._test_isolation import IsolatedCRSITestCase
except ImportError:
    from _test_isolation import IsolatedCRSITestCase

from crsi_kit.loop_runner import evaluate_and_select, snapshot_baseline
from crsi_kit.sim_store import init_ledger, load_ledger
from eval_suite.eval import DEFAULT_NEW_MODULE_LINE_CAP, format_verification_card, run_self_eval


class TestVerificationGateAndFaultInjection(IsolatedCRSITestCase):
    def test_fault_injection_syntax_error_fails_verifier(self) -> None:
        """Deliberate syntax error in crsi_kit/ must cause run_self_eval(fast_only=True) to fail."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pkg = root / "crsi_kit"
            pkg.mkdir()
            (pkg / "broken_mod.py").write_text("def oops(:\n    return 1\n", encoding="utf-8")

            res = run_self_eval(root, fast_only=True)
            self.assertLess(res["score"], 1.0)
            self.assertIs(res["passed"], False)
            self.assertLess(res["passed_checks"], res["total_checks"])
            self.assertTrue(any("py_compile" in f for f in res["failures"]))

    def test_fault_injection_oversized_new_module_fails_ratchet(self) -> None:
        """A new crsi_kit/ module exceeding DEFAULT_NEW_MODULE_LINE_CAP must fail module_size_ratchet."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pkg = root / "crsi_kit"
            pkg.mkdir()
            oversized = "\n".join(f"X_{i} = {i}" for i in range(DEFAULT_NEW_MODULE_LINE_CAP + 5)) + "\n"
            (pkg / "spaghetti_new.py").write_text(oversized, encoding="utf-8")

            res = run_self_eval(root, fast_only=True)
            self.assertLess(res["score"], 1.0)
            self.assertTrue(any("module_size_ratchet" in f for f in res["failures"]))
            self.assertTrue(any("spaghetti_new.py" in f for f in res["failures"]))

    def test_fault_injection_crsi_run_rejects_reverts_and_preserves_unrelated_file(self) -> None:
        """Broken candidate must be rejected, target restored byte-for-byte, unrelated file untouched, and SIM logged."""
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "FaultProj"
            proj.mkdir()
            init_ledger(proj, project_name="FaultProj", stacks=["python"])

            target = proj / "calc.py"
            original_code = "def add(a: int, b: int) -> int:\n    return a + b\n"
            target.write_text(original_code, encoding="utf-8")

            unrelated = proj / "user_notes.txt"
            unrelated_content = "important human notes — must never be touched\n"
            unrelated.write_text(unrelated_content, encoding="utf-8")

            eval_script = proj / "check_calc.py"
            eval_script.write_text(
                "import json, sys\n"
                "from calc import add\n"
                "ok = (add(2, 3) == 5)\n"
                "print(json.dumps({'score': 1.0 if ok else 0.0, 'summary': 'ok' if ok else 'add broken'}))\n"
                "sys.exit(0 if ok else 1)\n",
                encoding="utf-8",
            )
            eval_cmd = f'"{sys.executable}" check_calc.py'

            snap = snapshot_baseline(proj, targets=["calc.py"], eval_cmd=eval_cmd, legacy_eval=True)
            self.assertEqual(snap["baseline_score"], 1.0)

            # Inject deliberate bug into target while leaving unrelated file untouched
            target.write_text("def add(a: int, b: int) -> int:\n    return a - b\n", encoding="utf-8")

            res = evaluate_and_select(
                proj,
                problem_id="FAULT_INJECT_ADD",
                model="TestModel",
                rationale="Deliberately break add() to verify rejection and revert",
                predicted_outcome="Should fail and auto-revert",
            )
            self.assertEqual(res["verdict"], "Rejected")
            self.assertTrue(res["reverted"])
            self.assertEqual(target.read_text(encoding="utf-8"), original_code)
            self.assertEqual(unrelated.read_text(encoding="utf-8"), unrelated_content)

            entries = load_ledger(proj / "sim_ledger.json")["entries"]
            self.assertTrue(any(e.get("problem_id") == "FAULT_INJECT_ADD" and e.get("verdict") == "Rejected" for e in entries))

    def test_verification_card_cli_format(self) -> None:
        """eval_suite/eval.py --fast-only --card renders a concise 5-line human verification card."""
        repo_root = Path(__file__).resolve().parent.parent
        proc = subprocess.run(
            [sys.executable, str(repo_root / "eval_suite" / "eval.py"), "--fast-only", "--card"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr or proc.stdout)
        lines = [ln for ln in proc.stdout.strip().splitlines() if ln.strip()]
        self.assertEqual(len(lines), 5)
        self.assertTrue(lines[0].startswith("VERDICT: PASS"))
        self.assertTrue(any(ln.startswith("Checks:") for ln in lines))
        self.assertTrue(any(ln.startswith("Blocking:") for ln in lines))

        fail_card = format_verification_card(
            {
                "passed": 2,
                "total": 3,
                "score": 0.6667,
                "mode": "fast-only",
                "checks": [],
                "failures": ["module_size_ratchet: foo.py has 510 lines (cap 500)"],
                "blocking_failures": [],
            }
        )
        self.assertIn("VERDICT: FAIL", fail_card)
        self.assertIn("foo.py", fail_card)


if __name__ == "__main__":
    unittest.main()
