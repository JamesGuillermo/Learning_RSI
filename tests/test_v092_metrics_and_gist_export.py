"""Unit tests for v0.9.2 Phase 1: metrics, change_category, post_hoc_fix, gist export, and ML gating."""

from __future__ import annotations

import contextlib
import csv
import io
import json
from pathlib import Path
import tempfile
import unittest

from crsi_kit.gist_store import add_gist, load_gists
from crsi_kit.metrics import (
    GIST_CSV_COLUMNS,
    METRICS_CSV_COLUMNS,
    classify_change_category,
    compute_ledger_metrics,
    detect_post_hoc_fixes,
    export_gists_csv,
    export_gists_markdown,
    export_metrics_csv,
)
from crsi_kit.risk_advisor import assess_edit_risk
from crsi_kit.sim_cli import main as sim_cli_main
from crsi_kit.sim_store import append_entry, init_ledger


def _capture_cli(argv: list[str]) -> tuple[int, str, str]:
    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = sim_cli_main(argv)
    return rc, out.getvalue(), err.getvalue()


class TestV092MetricsAndGistExport(unittest.TestCase):
    def test_classify_change_category_and_append_entry_auto_tag(self) -> None:
        self.assertEqual(classify_change_category("crsi_kit/metrics.py"), "code")
        self.assertEqual(classify_change_category("tests/test_metrics.py"), "tests")
        self.assertEqual(classify_change_category("eval_suite/eval.py"), "eval")
        self.assertEqual(classify_change_category("docs/plans/PLAN_04B.md, README.md"), "docs")
        self.assertEqual(classify_change_category("crsi_kit/metrics.py, tests/test_metrics.py"), "mixed")
        self.assertEqual(classify_change_category(""), "code")

        with tempfile.TemporaryDirectory() as tmp:
            ledger = init_ledger(tmp, project_name="CatProj", stacks=["python"])
            rec_doc = append_entry(
                ledger,
                {
                    "problem_id": "DOC_UPDATE",
                    "model": "test-model",
                    "context": "ctx",
                    "target": "docs/GUIDE.md, README.md",
                    "rationale": "Clarify quickstart",
                    "predicted_outcome": "clearer",
                    "observed_outcome": "ok",
                    "verdict": "Accepted",
                },
            )
            self.assertEqual(rec_doc["change_category"], "docs")

            rec_code = append_entry(
                ledger,
                {
                    "problem_id": "CODE_FEAT",
                    "model": "test-model",
                    "context": "ctx",
                    "target": "crsi_kit/metrics.py",
                    "rationale": "Add metrics module",
                    "predicted_outcome": "passes",
                    "observed_outcome": "ok",
                    "verdict": "Accepted",
                },
            )
            self.assertEqual(rec_code["change_category"], "code")

    def test_post_hoc_fix_zero_false_positives_and_true_positives(self) -> None:
        entries = [
            {
                "id": "SIM-0001",
                "problem_id": "CORE_LOCK",
                "target": "crsi_kit/sim_store.py",
                "rationale": "Implement initial file_lock helper",
                "verdict": "Accepted",
            },
            # Feature names containing FIX / PREFIX / FIXTURE must NOT trigger false positives
            {
                "id": "SIM-0002",
                "problem_id": "PHASE7_POST_HOC_FIX_METRIC",
                "target": "crsi_kit/sim_store.py",
                "rationale": "Phase 7.1: Add post_hoc_fix_count metric and prefix/fixture helpers",
                "verdict": "Accepted",
            },
            # Genuine post-acceptance bug-fix follow-up on previously accepted target MUST trigger
            {
                "id": "SIM-0003",
                "problem_id": "LOCK_RACE_HOTFIX",
                "target": "crsi_kit/sim_store.py",
                "rationale": "Fix PermissionError race condition in file_lock on Windows",
                "verdict": "Accepted",
            },
            # Bugfix on a brand-new never-accepted target is NOT a post-hoc fix of an accepted change
            {
                "id": "SIM-0004",
                "problem_id": "FIX_NEW_FILE",
                "target": "crsi_kit/brand_new.py",
                "rationale": "Fix crash in brand new module",
                "verdict": "Accepted",
            },
        ]
        flags = detect_post_hoc_fixes(entries)
        self.assertFalse(flags["SIM-0001"])
        self.assertFalse(flags["SIM-0002"])
        self.assertTrue(flags["SIM-0003"])
        self.assertFalse(flags["SIM-0004"])

    def test_metrics_separates_code_vs_docs_and_exports_csv_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger = init_ledger(root, project_name="MetricsProj", stacks=["python"])
            # 1 code Accepted, 1 code Rejected -> Code Acceptance = 50%
            # 2 docs Accepted -> Docs Acceptance = 100%, Overall = 75% (must NOT inflate code rate!)
            sample_runs = [
                ("CODE_1", "crsi_kit/app.py", "Add core handler", "Accepted", 0.5, 0.8),
                ("CODE_2", "crsi_kit/app.py", "Bad refactor", "Rejected", 0.8, 0.4),
                ("DOC_1", "README.md", "Update README", "Accepted", 0.8, 0.8),
                ("DOC_2", "docs/PLAN.md", "Update plan", "Accepted", 0.8, 0.8),
                ("CODE_FIX", "crsi_kit/app.py", "Fix crash in core handler", "Accepted", 0.8, 1.0),
            ]
            for pid, target, rat, verdict, base, cand in sample_runs:
                append_entry(
                    ledger,
                    {
                        "problem_id": pid,
                        "model": "test-model",
                        "context": "ctx",
                        "target": target,
                        "rationale": rat,
                        "predicted_outcome": "pred",
                        "observed_outcome": "obs",
                        "baseline_score": base,
                        "candidate_score": cand,
                        "eval_duration_ms": 1200,
                        "verdict": verdict,
                    },
                )

            rep = compute_ledger_metrics(root, status_budget=800)
            s = rep["summary"]
            self.assertEqual(s["total_entries"], 5)
            self.assertEqual(s["code_runs"], 3)
            self.assertEqual(s["code_accepted"], 2)
            self.assertEqual(s["code_rejected"], 1)
            self.assertAlmostEqual(s["code_acceptance_rate"], round(2 / 3, 4))
            self.assertEqual(s["docs_runs"], 2)
            self.assertEqual(s["docs_acceptance_rate"], 1.0)
            self.assertEqual(s["post_hoc_fix_count"], 1)
            self.assertEqual(len(rep["rows"]), 5)

            csv_out = root / "metrics.csv"
            rc, stdout, stderr = _capture_cli(
                ["--ledger", str(ledger), "metrics", "--csv", str(csv_out)]
            )
            self.assertEqual(rc, 0, stderr)
            self.assertTrue(csv_out.is_file())
            with csv_out.open("r", encoding="utf-8", newline="") as fh:
                reader = list(csv.DictReader(fh))
            self.assertEqual(len(reader), 5)
            self.assertEqual(tuple(reader[0].keys()), METRICS_CSV_COLUMNS)
            self.assertEqual(reader[4]["is_post_hoc_fix"], "True")

            rc_json, json_out, stderr_json = _capture_cli(["--ledger", str(ledger), "metrics", "--json"])
            self.assertEqual(rc_json, 0, stderr_json)
            parsed = json.loads(json_out)
            self.assertEqual(parsed["summary"]["code_accepted"], 2)
            self.assertEqual(parsed["summary"]["docs_accepted"], 2)

            # Direct export_metrics_csv stdout test
            csv_str = export_metrics_csv(rep["rows"])
            self.assertIn("change_category", csv_str.splitlines()[0])

    def test_gist_export_markdown_and_csv_escaping(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = root / "gists.jsonl"
            add_gist(
                kind="mental_model",
                summary="Separate code | docs metrics, \"always\" keep core stdlib-only",
                concept_tags=["analytics", "zero_dep"],
                open_question="How should we visualize | compare token savings?",
                epistemic_status="grounded_note",
                source_mode="chat_distill",
                note="Created during Phase 1 planning",
                store_path=store,
            )
            gists = load_gists(store_path=store)
            self.assertEqual(len(gists), 1)

            md_text = export_gists_markdown(gists)
            self.assertIn("# CRSI Conversation & Idea Replay Log", md_text)
            # Pipes inside cells must be escaped so Markdown table structure never breaks
            self.assertIn(r"Separate code \| docs metrics", md_text)
            self.assertIn(r"visualize \| compare", md_text)

            csv_text = export_gists_csv(gists)
            rows = list(csv.DictReader(io.StringIO(csv_text)))
            self.assertEqual(len(rows), 1)
            self.assertEqual(tuple(rows[0].keys()), GIST_CSV_COLUMNS)
            self.assertIn('Separate code | docs metrics, "always"', rows[0]["summary"])
            self.assertEqual(rows[0]["concept_tags"], "analytics, zero_dep")

            md_file = root / "replay.md"
            csv_file = root / "replay.csv"
            rc, out, err = _capture_cli(
                [
                    "gist",
                    "export",
                    "--store",
                    str(store),
                    "--md",
                    str(md_file),
                    "--csv",
                    str(csv_file),
                    "--json",
                ]
            )
            self.assertEqual(rc, 0, err)
            payload = json.loads(out)
            self.assertEqual(payload["count"], 1)
            self.assertTrue(md_file.is_file())
            self.assertTrue(csv_file.is_file())

    def test_ml_blending_gated_off_by_default_and_opt_in(self) -> None:
        # Uncalibrated imbalanced ledger (majority Accepted -> 0% holdout recall on Rejected)
        entries = []
        for idx in range(30):
            is_rej = idx in (2, 12, 26)
            entries.append(
                {
                    "id": f"SIM-{idx + 1:04d}",
                    "timestamp": f"2026-01-{(idx % 28) + 1:02d}T10:00:00+00:00",
                    "problem_id": f"P_{idx}",
                    "target": "crsi_kit/util.py",
                    "rationale": "Routine module update" if not is_rej else "Routine module update variant",
                    "verdict": "Rejected" if is_rej else "Accepted",
                }
            )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger = root / "sim_ledger.json"
            ledger.write_text(
                json.dumps(
                    {
                        "schema_version": "1.2",
                        "project": "MLGateProj",
                        "stacks": ["python"],
                        "updated_at": "2026-01-01T00:00:00+00:00",
                        "entries": entries,
                    }
                ),
                encoding="utf-8",
            )
            # Default API call on uncalibrated ledger: ML blending gated OFF
            default_rep = assess_edit_risk(
                root,
                targets=["crsi_kit/util.py"],
                rationale="Routine module update",
                include_global=False,
            )
            self.assertIsNone(default_rep["ml_signal"])
            self.assertNotIn("ml_historical_prob", default_rep["signals"])

            # Explicit opt-in API call: ML blending ON
            optin_rep = assess_edit_risk(
                root,
                targets=["crsi_kit/util.py"],
                rationale="Routine module update",
                include_global=False,
                use_ml=True,
            )
            self.assertIsNotNone(optin_rep["ml_signal"])
            self.assertIn("ml_historical_prob", optin_rep["signals"])

            # CLI default: ML OFF; CLI --use-ml: ML ON
            rc_def, out_def, err_def = _capture_cli(
                [
                    "--ledger",
                    str(ledger),
                    "advise",
                    "--target",
                    "crsi_kit/util.py",
                    "--rationale",
                    "Routine module update",
                    "--local-only",
                    "--json",
                ]
            )
            self.assertEqual(rc_def, 0, err_def)
            self.assertIsNone(json.loads(out_def)["ml_signal"])

            rc_ml, out_ml, err_ml = _capture_cli(
                [
                    "--ledger",
                    str(ledger),
                    "advise",
                    "--target",
                    "crsi_kit/util.py",
                    "--rationale",
                    "Routine module update",
                    "--local-only",
                    "--use-ml",
                    "--json",
                ]
            )
            self.assertEqual(rc_ml, 0, err_ml)
            self.assertIsNotNone(json.loads(out_ml)["ml_signal"])


if __name__ == "__main__":
    unittest.main()
