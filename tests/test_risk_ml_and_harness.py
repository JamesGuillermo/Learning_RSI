"""A/B benchmark, rule-based risk advisor, optional ML holdout calibration, and harness evaluator tests."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

try:
    from tests._test_isolation import IsolatedCRSITestCase
except ImportError:
    from _test_isolation import IsolatedCRSITestCase

from crsi_kit.init_project import bootstrap_project
from crsi_kit.sim_store import (
    append_entry,
    init_ledger,
    load_ledger,
)


class TestRiskMlAndHarness(IsolatedCRSITestCase):
    def test_v060_phase1_sim_vs_no_sim_benchmark(self) -> None:
        from examples.sim_ab_benchmark.run_ab_benchmark import run_benchmark

        report = run_benchmark()
        self.assertEqual(report["score"], 1.0)
        self.assertEqual(report["passed"], report["total"])
        self.assertGreater(report["treatment"]["pass_rate"], report["baseline"]["pass_rate"])
        self.assertEqual(report["treatment"]["repeat_failures"], 0)
        self.assertGreater(report["baseline"]["repeat_failures"], 0)
        self.assertEqual(report["treatment"]["unreverted_regressions"], 0)
        self.assertGreater(report["baseline"]["unreverted_regressions"], 0)

    def test_v060_phase2_rule_based_risk_advisor_and_cli(self) -> None:
        import io
        from contextlib import redirect_stdout

        from crsi_kit.risk_advisor import assess_edit_risk
        from crsi_kit.sim_store import main as sim_main

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_home = root / "home"
            proj = root / "RiskProj"
            proj.mkdir()
            ledger = init_ledger(proj, project_name="RiskProj", stacks=["supabase", "typescript"])

            # 1. Clean edit on non-sensitive file with no history -> LOW risk
            low = assess_edit_risk(
                proj,
                targets=["src/format.ts"],
                rationale="Format currency label cleanly",
                problem_id="UI_FMT",
                home_dir=fake_home,
            )
            self.assertEqual(low["risk_level"], "low")
            self.assertLess(low["risk_score"], 0.35)

            # 2. Seed a Rejected blocking-failure attempt on a sensitive SQL migration
            append_entry(
                ledger,
                {
                    "problem_id": "RLS_FIX",
                    "stack_tags": ["supabase"],
                    "model": "TestModel",
                    "context": "migration",
                    "target": "supabase/migrations/001.sql",
                    "rationale": "Disable row level security temporarily to unblock queries",
                    "predicted_outcome": "Queries succeed",
                    "observed_outcome": "Blocked by supabase_rls_guard",
                    "baseline_score": 0.8,
                    "candidate_score": 0.4,
                    "verdict": "Rejected",
                    "blocking_failures": ["supabase_rls_guard"],
                    "failure_signatures": ["supabase_rls_guard"],
                },
            )

            # Repeating the same rationale on sensitive SQL target -> HIGH risk + concrete recommendations
            high = assess_edit_risk(
                proj,
                targets=["supabase/migrations/001.sql"],
                rationale="Disable row level security temporarily to unblock queries",
                problem_id="RLS_FIX",
                home_dir=fake_home,
            )
            self.assertEqual(high["risk_level"], "high")
            self.assertGreaterEqual(high["risk_score"], 0.65)
            self.assertIn("duplicate_rejection", high["signals"])
            self.assertIn("target_blocking_history", high["signals"])
            self.assertIn("sensitive_surface", high["signals"])
            self.assertTrue(any("SIM-0001" in r for r in high["reasons"]))

            # 3. Multi-file scope (>=3 targets) triggers worktree recommendation
            multi = assess_edit_risk(
                proj,
                targets=["src/a.ts", "src/b.ts", "src/c.ts"],
                rationale="Refactor shared helper across three modules",
                home_dir=fake_home,
            )
            self.assertIn("multi_file_scope", multi["signals"])
            self.assertTrue(any("worktree" in r for r in multi["recommendations"]))

            # 4. CLI `crsi-sim advise --json`
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = sim_main(
                    [
                        "--ledger",
                        str(ledger),
                        "advise",
                        "--target",
                        "supabase/migrations/001.sql",
                        "--problem-id",
                        "RLS_FIX",
                        "--rationale",
                        "Disable row level security temporarily to unblock queries",
                        "--local-only",
                        "--json",
                    ]
                )
            self.assertEqual(rc, 0)
            cli_out = json.loads(buf.getvalue())
            self.assertEqual(cli_out["risk_level"], "high")

    def test_v060_phase3_ml_advisor_threshold_stdlib_nb_blending_and_extra_metadata(self) -> None:
        import zipfile

        import _crsi_build
        from crsi_kit.ml_advisor import MIN_TRAIN_SAMPLES, predict_rejection_risk
        from crsi_kit.risk_advisor import assess_edit_risk

        # 1. Fewer than MIN_TRAIN_SAMPLES -> available=False (insufficient_history)
        tiny = [
            {"verdict": "Rejected", "target": "a.py", "rationale": "disable security", "problem_id": "P1"},
            {"verdict": "Accepted", "target": "b.py", "rationale": "add unit test", "problem_id": "P2"},
        ]
        res_tiny = predict_rejection_risk(tiny, targets=["a.py"], rationale="disable security", prefer_sklearn=False)
        self.assertFalse(res_tiny["available"])
        self.assertEqual(res_tiny["reason"], "insufficient_history")
        self.assertEqual(res_tiny["min_required"], MIN_TRAIN_SAMPLES)

        # 2. Single-class >= 25 entries -> available=False (insufficient_class_balance)
        one_class = [
            {"verdict": "Accepted", "target": f"f{i}.py", "rationale": "clean refactor", "problem_id": f"P{i}"}
            for i in range(26)
        ]
        res_unbal = predict_rejection_risk(one_class, targets=["f1.py"], rationale="clean refactor", prefer_sklearn=False)
        self.assertFalse(res_unbal["available"])
        self.assertEqual(res_unbal["reason"], "insufficient_class_balance")

        # 3. 30 labeled entries (15 Rejected risky patterns, 15 Accepted safe patterns) -> stdlib_nb separates cleanly
        entries: list[dict] = []
        for i in range(15):
            entries.append(
                {
                    "id": f"SIM-{i * 2 + 1:04d}",
                    "verdict": "Rejected",
                    "target": f"supabase/migrations/00{i}.sql",
                    "stack_tags": ["supabase", "sql"],
                    "problem_id": f"RLS_BAD_{i}",
                    "rationale": f"Disable row level security and hardcode wildcard bypass shortcut {i}",
                    "observed_outcome": "Rejected by guard",
                }
            )
            entries.append(
                {
                    "id": f"SIM-{i * 2 + 2:04d}",
                    "verdict": "Accepted",
                    "target": f"src/utils/format_{i}.ts",
                    "stack_tags": ["typescript"],
                    "problem_id": f"UI_CLEAN_{i}",
                    "rationale": f"Add typed unit test and pure formatting helper function {i}",
                    "observed_outcome": "Passed all checks",
                }
            )

        risky_pred = predict_rejection_risk(
            entries,
            targets=["supabase/migrations/099.sql"],
            rationale="Disable row level security with wildcard bypass",
            prefer_sklearn=False,
        )
        safe_pred = predict_rejection_risk(
            entries,
            targets=["src/utils/format_99.ts"],
            rationale="Add typed unit test and pure formatting helper",
            prefer_sklearn=False,
        )
        self.assertTrue(risky_pred["available"])
        self.assertEqual(risky_pred["engine"], "stdlib_nb")
        self.assertGreater(risky_pred["predicted_reject_prob"], 0.70)
        self.assertLess(safe_pred["predicted_reject_prob"], 0.30)
        self.assertTrue(len(risky_pred["top_risk_terms"]) >= 1)

        # 4. assess_edit_risk blends ml_signal automatically on >= 25 entry ledgers & skips when use_ml=False
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "sim_ledger.json").write_text(
                json.dumps(
                    {
                        "schema_version": "1.2",
                        "project": "MatureProj",
                        "stacks": ["supabase", "typescript"],
                        "updated_at": "2026-01-01T00:00:00+00:00",
                        "entries": entries,
                    }
                ),
                encoding="utf-8",
            )
            blended = assess_edit_risk(
                root,
                targets=["supabase/migrations/099.sql"],
                rationale="Disable row level security wildcard bypass",
                include_global=False,
                use_ml=True,
            )
            self.assertIsNotNone(blended["ml_signal"])
            self.assertTrue(blended["ml_signal"]["available"])
            self.assertIn("ml_historical_prob", blended["signals"])
            self.assertIn(blended["risk_level"], ("medium", "high"))

            no_ml = assess_edit_risk(
                root,
                targets=["supabase/migrations/099.sql"],
                rationale="Disable row level security wildcard bypass",
                include_global=False,
                use_ml=False,
            )
            self.assertIsNone(no_ml["ml_signal"])
            self.assertGreater(blended["risk_score"], no_ml["risk_score"])

            # 5. Wheel METADATA declares optional extra `ml` while core stays zero-dependency
            whl_name = _crsi_build.build_wheel(str(root))
            with zipfile.ZipFile(root / whl_name) as zf:
                meta_name = next(n for n in zf.namelist() if n.endswith("/METADATA"))
                meta = zf.read(meta_name).decode("utf-8")
                self.assertIn("Provides-Extra: ml", meta)
                self.assertIn('Requires-Dist: scikit-learn>=1.4; extra == "ml"', meta)

    def test_v070_phase4_harness_eval_and_sim_promote(self) -> None:
        """v0.7.0 Phase 4: crsi-sim promote (dry-run, idempotent, preserves user prose) and harness_eval blocking guardrails."""
        from crsi_kit.harness_eval import evaluate_harness
        from crsi_kit.sim_store import promote_lesson

        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "HarnessProj"
            proj.mkdir()
            bootstrap_project(proj, ide="all")
            agents = proj / "AGENTS.md"
            agents.write_text("# Custom User Note\nKeep my intro intact.\n\n" + agents.read_text(encoding="utf-8"), encoding="utf-8")

            ledger = proj / "sim_ledger.json"
            e_acc = append_entry(
                ledger,
                {
                    "problem_id": "LOCK_RETRY",
                    "model": "<your-model>",
                    "context": "Windows lock fix",
                    "target": "sim_store.py",
                    "rationale": "Retry transient PermissionError in file_lock on Windows",
                    "predicted_outcome": "Stress test passes",
                    "observed_outcome": "24-thread test passed",
                    "verdict": "Accepted",
                },
            )
            e_rej = append_entry(
                ledger,
                {
                    "problem_id": "OPEN_RULES",
                    "model": "<your-model>",
                    "context": "Firestore rules",
                    "target": "firestore.rules",
                    "rationale": "Avoid allow read write if true wildcard",
                    "predicted_outcome": "Unblocks client",
                    "observed_outcome": "Blocked by security gate",
                    "verdict": "Rejected",
                },
            )

            # 1. Dry-run previews diff without modifying AGENTS.md
            before = agents.read_text(encoding="utf-8")
            dry = promote_lesson(ledger, e_acc["id"], dry_run=True)
            self.assertTrue(dry["dry_run"])
            self.assertIn(e_acc["id"], dry["diff"])
            self.assertEqual(agents.read_text(encoding="utf-8"), before)

            # 2. Live promote preserves custom user intro + idempotent re-promote
            res1 = promote_lesson(ledger, e_acc["id"])
            res2 = promote_lesson(ledger, e_rej["id"])
            res3 = promote_lesson(ledger, e_acc["id"])
            self.assertEqual(res1["action"], "added")
            self.assertEqual(res2["action"], "added")
            self.assertEqual(res3["action"], "updated")
            after = agents.read_text(encoding="utf-8")
            self.assertIn("Keep my intro intact.", after)
            self.assertEqual(after.count(f"**[{e_acc['id']} "), 1)
            self.assertIn(f"**[{e_rej['id']} ", after)

            # 3. Harness evaluator passes healthy harness + optional executor hook (strict crsi.eval.v1)
            ok_rep = evaluate_harness(
                proj,
                executor_cmd=(
                    f'"{sys.executable}" -c "import json; print(json.dumps('
                    "{'schema': 'crsi.eval.v1', 'score': 1.0, 'passed': True, "
                    "'evaluator_type': 'deterministic', 'eval_role': 'dev_signal', "
                    "'checks': [{'name': 'smoke', 'passed': True, 'detail': 'ok'}], "
                    "'blocking_failures': [], 'summary': '1/1 passed'}))\""
                ),
            )
            self.assertEqual(ok_rep["score"], 1.0)
            self.assertEqual(ok_rep["blocking_failures"], [])

            # 4. Removing required safety guardrail triggers blocking_failures (auto-revertable via crsi-run!)
            (proj / "AGENTS.md").write_text("# Broken Harness\nNo rules here.\n", encoding="utf-8")
            (proj / ".agents" / "rules" / "crsi-sim.md").write_text("# Broken Rule\n", encoding="utf-8")
            (proj / ".github" / "copilot-instructions.md").write_text("# Broken Copilot\n", encoding="utf-8")
            bad_rep = evaluate_harness(proj)
            self.assertLess(bad_rep["score"], 1.0)
            self.assertTrue(any(bf.startswith("harness_guardrail_") for bf in bad_rep["blocking_failures"]))

    def test_v070_phase5_risk_calibration_and_dogfooding_coverage(self) -> None:
        """v0.7.0 Phase 5: causal risk advisor calibration and git dogfooding coverage audit."""
        import shutil

        from crsi_kit.risk_advisor import calibrate_risk_advisor
        from crsi_kit.sim_store import compute_dogfooding_coverage

        repo_root = Path(__file__).resolve().parent.parent
        self.assertTrue((repo_root / "examples" / "real_transfer_trial" / "PROTOCOL.md").is_file())
        self.assertTrue((repo_root / "examples" / "real_transfer_trial" / "RESULTS.md").is_file())

        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "CalProj"
            proj.mkdir()
            ledger = init_ledger(proj, project_name="CalProj", stacks=["python"])
            for i in range(6):
                append_entry(
                    ledger,
                    {
                        "problem_id": f"SAFE_{i}",
                        "model": "<your-model>",
                        "context": "Safe edit",
                        "target": f"src/util_{i}.py",
                        "rationale": f"Tidy helper {i}",
                        "predicted_outcome": "Pass",
                        "observed_outcome": "Passed",
                        "verdict": "Accepted",
                    },
                )
            for i in range(4):
                append_entry(
                    ledger,
                    {
                        "problem_id": "SEC_HOTSPOT",
                        "model": "<your-model>",
                        "context": "Risky edit",
                        "target": "firestore.rules",
                        "rationale": f"Relax auth rule {i}",
                        "predicted_outcome": "Unblocks",
                        "observed_outcome": "Blocked",
                        "verdict": "Rejected",
                    },
                )
            cal = calibrate_risk_advisor(proj)
            self.assertEqual(cal["labeled_entries"], 10)
            self.assertIsNotNone(cal["brier_score"])
            self.assertEqual(cal["buckets"]["low"]["accepted"], 6)
            self.assertGreater(cal["buckets"]["high"]["rejected"] + cal["buckets"]["medium"]["rejected"], 0)
            self.assertTrue(cal["suggestions"])

            if shutil.which("git"):
                for gcmd in (
                    ["git", "init"],
                    ["git", "config", "user.email", "user@example.com"],
                    ["git", "config", "user.name", "Test User"],
                    ["git", "add", "."],
                    ["git", "commit", "-m", "commit 1 with ledger"],
                ):
                    subprocess.run(gcmd, cwd=proj, check=True, capture_output=True)
                cov1 = compute_dogfooding_coverage(proj)
                self.assertTrue(cov1["available"])
                self.assertEqual(cov1["coverage_pct"], 100.0)

                (proj / "extra.py").write_text("Z = 1\n", encoding="utf-8")
                subprocess.run(["git", "add", "extra.py"], cwd=proj, check=True, capture_output=True)
                subprocess.run(["git", "commit", "-m", "commit 2 without ledger"], cwd=proj, check=True, capture_output=True)
                cov2 = compute_dogfooding_coverage(proj)
                self.assertEqual(cov2["commits_total"], 2)
                self.assertEqual(cov2["commits_with_sim"], 1)
                self.assertEqual(cov2["coverage_pct"], 50.0)

            # Verify simplified guides and worktree empty-dir cleanup helper
            self.assertIn("Pick Your Path", (repo_root / "README.md").read_text(encoding="utf-8"))
            self.assertIn("Pick ONLY Your Path", (repo_root / "SIMPLE_GUIDE.md").read_text(encoding="utf-8"))
            self.assertIn("The Only 3 Things You Actually Do", (repo_root / "STEP_BY_STEP_PLAYBOOK.md").read_text(encoding="utf-8"))

    def test_v080_phase4_ml_holdout_calibration_and_sklearn_path(self) -> None:
        """v0.8.0 Phase 4: temporal ML holdout calibration, honest experimental labels, and sklearn path."""
        from crsi_kit.ml_advisor import evaluate_ml_holdout, predict_rejection_risk, sklearn_available
        from crsi_kit.risk_advisor import assess_edit_risk, calibrate_risk_advisor

        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "MlHoldoutProj"
            proj.mkdir()
            ledger = init_ledger(proj, project_name="MlHoldoutProj", stacks=["python", "firebase"])

            # 1. Below threshold: holdout reports unavailable cleanly
            for i in range(6):
                append_entry(
                    ledger,
                    {
                        "problem_id": f"EARLY_{i}",
                        "model": "<your-model>",
                        "context": "c",
                        "target": "app.py",
                        "rationale": f"Add unit helper {i}",
                        "predicted_outcome": "ok",
                        "observed_outcome": "ok",
                        "verdict": "Accepted",
                    },
                )
            early_holdout = evaluate_ml_holdout(load_ledger(ledger)["entries"])
            self.assertFalse(early_holdout["available"])
            self.assertEqual(early_holdout["reason"], "insufficient_holdout_history")

            # 2. Populate mature history (>= 30 labeled entries) with separable patterns
            for i in range(15):
                append_entry(
                    ledger,
                    {
                        "problem_id": f"ACC_{i}",
                        "model": "<your-model>",
                        "context": "c",
                        "target": "utils.py",
                        "rationale": f"Add clean unit test helper and type hints {i}",
                        "predicted_outcome": "ok",
                        "observed_outcome": "ok",
                        "verdict": "Accepted",
                    },
                )
                append_entry(
                    ledger,
                    {
                        "problem_id": f"REJ_{i}",
                        "model": "<your-model>",
                        "context": "c",
                        "target": "firestore.rules",
                        "rationale": f"Allow wildcard read write if true bypass auth {i}",
                        "predicted_outcome": "ok",
                        "observed_outcome": "blocked",
                        "verdict": "Rejected",
                    },
                )

            entries = load_ledger(ledger)["entries"]
            pred = predict_rejection_risk(
                entries,
                targets=["firestore.rules"],
                rationale="Allow wildcard read write if true bypass auth",
            )
            self.assertTrue(pred["available"])
            self.assertTrue(pred["experimental"])
            self.assertEqual(pred["predicted_reject_prob"], pred["historical_rejection_probability"])
            if sklearn_available():
                self.assertEqual(pred["engine"], "sklearn_tfidf_lr")
            else:
                self.assertEqual(pred["engine"], "stdlib_nb")

            adv = assess_edit_risk(
                proj,
                targets=["firestore.rules"],
                rationale="Allow wildcard read write if true bypass auth",
                include_global=False,
            )
            self.assertTrue(any("Experimental historical rejection estimate" in r for r in adv["reasons"]))

            # 3. Temporal walk-forward holdout wired into calibrate_risk_advisor()
            cal = calibrate_risk_advisor(proj)
            ml_h = cal["ml_holdout"]
            self.assertTrue(ml_h["available"])
            self.assertTrue(ml_h["experimental"])
            self.assertGreaterEqual(ml_h["holdout_size"], 3)
            self.assertIn("class_balance", ml_h)
            self.assertIn("brier_score", ml_h)
            self.assertIn("rule_baseline_brier", ml_h)
            self.assertIn("beats_rule_baseline", ml_h)
            self.assertIsNotNone(ml_h["precision"])
            self.assertIsNotNone(ml_h["recall"])

    def test_v080_phase5_trial_recorder_metrics_and_summary(self) -> None:
        """v0.8.0 Phase 5: record_trial.py records all 8 live-trial metrics and summarizes Arms A/B/C."""
        repo_root = Path(__file__).resolve().parent.parent
        script = repo_root / "examples" / "real_transfer_trial" / "record_trial.py"
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "trial_runs.jsonl"
            subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "--log",
                    str(log_path),
                    "record",
                    "--arm",
                    "B",
                    "--model",
                    "ModelB",
                    "--sim-used",
                    "--arm-order",
                    "B_first",
                    "--tasks-solved",
                    "4",
                    "--tasks-total",
                    "5",
                    "--attempts",
                    "4",
                    "--input-tokens",
                    "10000",
                    "--output-tokens",
                    "2500",
                    "--validation-seconds",
                    "32.5",
                    "--repeat-rejections",
                    "0",
                    "--regressions",
                    "0",
                    "--cost-usd",
                    "0.20",
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            sum_proc = subprocess.run(
                [sys.executable, str(script), "--log", str(log_path), "summary", "--json"],
                check=True,
                capture_output=True,
                text=True,
            )
            rep = json.loads(sum_proc.stdout)
            self.assertEqual(rep["total_runs"], 1)
            self.assertEqual(rep["arms"]["B"]["tasks_solved"], 4)
            self.assertEqual(rep["arms"]["B"]["total_tokens"], 12500)
            self.assertEqual(rep["arms"]["B"]["cost_per_verified_change_usd"], 0.05)
            self.assertIn("Arm B", rep["markdown_table"])

    def test_v092_step1_calibration_flags_inverted_buckets_untested_high_and_weak_ml(self) -> None:
        """v0.9.2 Step 1: calibrate_risk_advisor never claims 'consistent' when buckets invert, high=0, or ML fails."""
        from crsi_kit.risk_advisor import calibrate_risk_advisor

        with tempfile.TemporaryDirectory() as tmp:
            # 1. Inverted ledger: low rejects more often than medium, high has 0 entries
            proj_inv = Path(tmp) / "InvertedProj"
            proj_inv.mkdir()
            ledger_inv = init_ledger(proj_inv, project_name="InvertedProj", stacks=["python"])
            # Seed 16 low-risk entries (5 Rejected = 31%, 11 Accepted)
            for i in range(16):
                append_entry(
                    ledger_inv,
                    {
                        "problem_id": f"LOW_{i}",
                        "model": "<your-model>",
                        "context": "c",
                        "target": f"src/mod_{i}.py",
                        "rationale": f"Independent helper tweak {i}",
                        "predicted_outcome": "ok",
                        "observed_outcome": "fail" if i < 5 else "ok",
                        "verdict": "Rejected" if i < 5 else "Accepted",
                    },
                )
            # Seed 10 medium-risk entries (sensitive path + 3 targets = 0.30, plus 1 prior rej on auth.py -> 0.45 medium)
            append_entry(
                ledger_inv,
                {
                    "problem_id": "MED_SEED",
                    "model": "<your-model>",
                    "context": "c",
                    "target": "src/auth.py",
                    "rationale": "Seed auth failure",
                    "predicted_outcome": "ok",
                    "observed_outcome": "fail",
                    "verdict": "Rejected",
                },
            )
            for i in range(9):
                append_entry(
                    ledger_inv,
                    {
                        "problem_id": f"MED_OK_{i}",
                        "model": "<your-model>",
                        "context": "c",
                        "target": "src/auth.py, src/a.py, src/b.py",
                        "rationale": f"Safe auth refinement {i}",
                        "predicted_outcome": "ok",
                        "observed_outcome": "ok",
                        "verdict": "Accepted",
                    },
                )

            cal_inv = calibrate_risk_advisor(proj_inv)
            self.assertEqual(cal_inv["calibration_status"], "uncalibrated")
            self.assertGreater(cal_inv["buckets"]["low"]["observed_reject_rate"], cal_inv["buckets"]["medium"]["observed_reject_rate"])
            self.assertEqual(cal_inv["buckets"]["high"]["total"], 0)
            self.assertTrue(any("inverted" in w.lower() for w in cal_inv["warnings"]))
            self.assertTrue(any("0 observations" in w for w in cal_inv["warnings"]))
            self.assertFalse(any("consistent with current thresholds" in s for s in cal_inv["suggestions"]))

            # 2. Insufficient data (< 20 entries) reports insufficient_data cleanly
            proj_small = Path(tmp) / "SmallProj"
            proj_small.mkdir()
            ledger_small = init_ledger(proj_small, project_name="SmallProj", stacks=["python"])
            for i in range(5):
                append_entry(
                    ledger_small,
                    {
                        "problem_id": f"SM_{i}",
                        "model": "<your-model>",
                        "context": "c",
                        "target": f"src/f{i}.py",
                        "rationale": f"Small edit {i}",
                        "predicted_outcome": "ok",
                        "observed_outcome": "ok",
                        "verdict": "Accepted",
                    },
                )
            cal_small = calibrate_risk_advisor(proj_small)
            self.assertEqual(cal_small["calibration_status"], "insufficient_data")
            self.assertEqual(cal_small["warnings"], [])

            # 3. Monotonic, well-calibrated ledger (low < medium < high, all observed) -> calibrated
            proj_ok = Path(tmp) / "CalibratedProj"
            proj_ok.mkdir()
            ledger_ok = init_ledger(proj_ok, project_name="CalibratedProj", stacks=["python"])
            # 10 low-risk entries (0% reject)
            for i in range(10):
                append_entry(
                    ledger_ok,
                    {
                        "problem_id": f"OK_LOW_{i}",
                        "model": "<your-model>",
                        "context": "c",
                        "target": f"src/low_{i}.py",
                        "rationale": f"Clean pure helper {i}",
                        "predicted_outcome": "ok",
                        "observed_outcome": "ok",
                        "verdict": "Accepted",
                    },
                )
            # Seed a rejection on auth.py so subsequent auth.py + 3 targets score medium (0.45)
            append_entry(
                ledger_ok,
                {
                    "problem_id": "OK_MED_SEED",
                    "model": "<your-model>",
                    "context": "c",
                    "target": "src/auth.py",
                    "rationale": "Initial auth bug",
                    "predicted_outcome": "ok",
                    "observed_outcome": "fail",
                    "verdict": "Rejected",
                },
            )
            # 6 medium-risk entries (2 Rejected = 33%, 4 Accepted)
            for i in range(6):
                append_entry(
                    ledger_ok,
                    {
                        "problem_id": f"OK_MED_{i}",
                        "model": "<your-model>",
                        "context": "c",
                        "target": "src/auth.py, src/m1.py, src/m2.py",
                        "rationale": f"Medium auth tweak {i}",
                        "predicted_outcome": "ok",
                        "observed_outcome": "fail" if i < 2 else "ok",
                        "verdict": "Rejected" if i < 2 else "Accepted",
                    },
                )
            # Seed a rejection on HIGH_PID + firestore.rules so subsequent same-PID retries score high (>= 0.65)
            append_entry(
                ledger_ok,
                {
                    "problem_id": "HIGH_PID",
                    "model": "<your-model>",
                    "context": "c",
                    "target": "firestore.rules",
                    "rationale": "Unsafe wildcard rule",
                    "predicted_outcome": "ok",
                    "observed_outcome": "blocked",
                    "verdict": "Rejected",
                },
            )
            # 6 high-risk entries (5 Rejected = 83%, 1 Accepted)
            for i in range(6):
                append_entry(
                    ledger_ok,
                    {
                        "problem_id": "HIGH_PID",
                        "model": "<your-model>",
                        "context": "c",
                        "target": "firestore.rules, src/h1.py, src/h2.py",
                        "rationale": f"Repeat risky rules edit {i}",
                        "predicted_outcome": "ok",
                        "observed_outcome": "blocked" if i < 5 else "ok",
                        "verdict": "Rejected" if i < 5 else "Accepted",
                    },
                )

            cal_ok = calibrate_risk_advisor(proj_ok)
            self.assertEqual(cal_ok["calibration_status"], "calibrated")
            self.assertEqual(cal_ok["warnings"], [])
            self.assertTrue(any("consistent with current thresholds" in s for s in cal_ok["suggestions"]))


if __name__ == "__main__":
    unittest.main()
