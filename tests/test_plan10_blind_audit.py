"""Tests for Plan 10 Phase 10.4 Blind Human Audit Rubric & Tooling."""

from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BENCH_DIR = REPO_ROOT / "examples" / "cognitive_transfer_bench"
RESULTS_DIR = BENCH_DIR / "plan10_results"
if str(BENCH_DIR) not in sys.path:
    sys.path.insert(0, str(BENCH_DIR))

import plan10_blind_audit as audit  # noqa: E402


def _make_sealed_sheet(
    template: dict,
    *,
    rater_id: str,
    score_fn,
) -> dict:
    sheet = copy.deepcopy(template)
    sheet["rater_id"] = rater_id
    sheet["human_scoring_status"] = "completed"
    sheet["reviewer_signoff"] = {
        "sealed_before_unblinding": True,
        "sealed_at_utc": "2026-12-13T16:00:00+00:00",
        "unblinded_at_utc": None,
    }
    for idx, item in enumerate(sheet["items"]):
        item["scores"] = score_fn(idx, item)
    return sheet


class TestPlan10BlindAudit(unittest.TestCase):
    """Verify determinism, anti-leakage, not_assessable preservation, and rater disagreement."""

    def setUp(self) -> None:
        self.runs_jsonl = RESULTS_DIR / "plan10_ood_observer_runs.jsonl"
        self.packet_path = RESULTS_DIR / "plan10_blind_packet.json"
        self.key_path = RESULTS_DIR / "plan10_blind_key.json"
        self.template_path = RESULTS_DIR / "plan10_blind_score_template.json"
        self.markdown_path = RESULTS_DIR / "PLAN10_P10_4_BLIND_AUDIT_PACKET.md"

    def test_generated_artifacts_exist_and_keep_human_scoring_pending(self) -> None:
        for path in (self.packet_path, self.key_path, self.template_path, self.markdown_path):
            self.assertTrue(path.exists(), f"Missing generated Phase 10.4 artifact: {path}")

        packet = json.loads(self.packet_path.read_text(encoding="utf-8"))
        template = json.loads(self.template_path.read_text(encoding="utf-8"))
        key = json.loads(self.key_path.read_text(encoding="utf-8"))

        self.assertEqual(packet["human_scoring_status"], "pending")
        self.assertEqual(template["human_scoring_status"], "pending")
        self.assertEqual(template["blinding_status"], "blinded")
        self.assertFalse(template["reviewer_signoff"]["sealed_before_unblinding"])
        self.assertEqual(packet["item_count"], 30)
        self.assertEqual(key["item_count"], 30)
        self.assertEqual(packet["packet_sha256"], key["packet_sha256"])
        self.assertEqual(packet["packet_sha256"], template["packet_sha256"])
        self.assertEqual(audit.validate_score_sheet(template, packet, require_complete=False), [])

    def test_deterministic_rebuild_matches_committed_packet_sha256(self) -> None:
        packet_a, key_a, tmpl_a = audit.build_blinded_packet(self.runs_jsonl, seed=20261213, attempt_index=1)
        packet_b, key_b, tmpl_b = audit.build_blinded_packet(self.runs_jsonl, seed=20261213, attempt_index=1)
        self.assertEqual(packet_a["packet_sha256"], packet_b["packet_sha256"])
        self.assertEqual(packet_a, packet_b)
        self.assertEqual(key_a, key_b)
        self.assertEqual(tmpl_a, tmpl_b)

        committed_packet = json.loads(self.packet_path.read_text(encoding="utf-8"))
        self.assertEqual(packet_a["packet_sha256"], committed_packet["packet_sha256"])

    def test_zero_blinding_leaks_in_all_blinded_artifacts(self) -> None:
        packet_text = self.packet_path.read_text(encoding="utf-8")
        template_text = self.template_path.read_text(encoding="utf-8")
        md_text = self.markdown_path.read_text(encoding="utf-8")

        self.assertEqual(audit.find_blinding_leaks(packet_text), [])
        self.assertEqual(audit.find_blinding_leaks(template_text), [])
        self.assertEqual(audit.find_blinding_leaks(md_text), [])

        # Confirm key actually holds the stripped arm labels separately.
        key_text = self.key_path.read_text(encoding="utf-8")
        self.assertIn("arm_a_control", key_text)
        self.assertIn("arm_b_fts5", key_text)
        self.assertIn("arm_c_full_crsi", key_text)

    def test_adversarial_anti_leakage_catches_short_labels_and_internal_markers(self) -> None:
        samples = [
            ("short_arm_a", '{"note": "looks like arm_a"}'),
            ("short_arm_b", '{"note": "arm_b output"}'),
            ("short_arm_c", '{"note": "arm_c winner"}'),
            ("word_control", '{"note": "this is the control baseline"}'),
            ("crsi_rules", '{"crsi_rules": ["RULE-0001"]}'),
            ("global_rules", '{"global_rules": []}'),
            ("sim_ledger", '{"source": "sim_ledger.json"}'),
            ("memory_reads_disabled", '{"memory_reads_disabled": true}'),
            ("memory_reads_count", '{"memory_reads_count": 0}'),
            ("obs_run_id", '{"ref": "obs_20261213T072022Z_a6166ff6"}'),
        ]
        for label, sample in samples:
            leaks = audit.find_blinding_leaks(sample)
            self.assertTrue(leaks, f"Expected leak detector to flag {label}: {sample}")
            with self.assertRaises(ValueError):
                audit.assert_no_blinding_leaks(sample, context=label)

    def test_validator_enforces_not_assessable_and_rejects_coercion(self) -> None:
        packet = json.loads(self.packet_path.read_text(encoding="utf-8"))
        template = json.loads(self.template_path.read_text(encoding="utf-8"))

        # Pending template must fail strict completeness validation.
        pending_errors = audit.validate_score_sheet(template, packet, require_complete=True)
        self.assertTrue(pending_errors)

        # Invalid coerced values must all be rejected.
        for bad_val in (0, 6, -1, True, False, "pass", "fail", "", "N/A"):
            bad_sheet = _make_sealed_sheet(
                template,
                rater_id="rater_bad",
                score_fn=lambda _i, _it, v=bad_val: {
                    "correctness": v,
                    "evidence_use": "not_assessable",
                    "maintainability": 3,
                    "causal_explanation": "not_assessable",
                },
            )
            errors = audit.validate_score_sheet(bad_sheet, packet, require_complete=True)
            self.assertTrue(errors, f"Expected validator to reject {bad_val!r}")

    def test_unblind_refuses_unsealed_or_tampered_sheet(self) -> None:
        packet = json.loads(self.packet_path.read_text(encoding="utf-8"))
        key = json.loads(self.key_path.read_text(encoding="utf-8"))
        template = json.loads(self.template_path.read_text(encoding="utf-8"))

        unsealed = _make_sealed_sheet(
            template,
            rater_id="rater_1",
            score_fn=lambda _i, _it: {
                "correctness": 4,
                "evidence_use": "not_assessable",
                "maintainability": 4,
                "causal_explanation": "not_assessable",
            },
        )
        unsealed["reviewer_signoff"]["sealed_before_unblinding"] = False
        with self.assertRaisesRegex(ValueError, "sealed_before_unblinding"):
            audit.unblind_and_summarize(unsealed, key, packet)

        tampered = copy.deepcopy(unsealed)
        tampered["reviewer_signoff"]["sealed_before_unblinding"] = True
        tampered["packet_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "packet_sha256"):
            audit.unblind_and_summarize(tampered, key, packet)

    def test_single_rater_unblind_preserves_null_means_and_null_inter_rater(self) -> None:
        packet = json.loads(self.packet_path.read_text(encoding="utf-8"))
        key = json.loads(self.key_path.read_text(encoding="utf-8"))
        template = json.loads(self.template_path.read_text(encoding="utf-8"))

        sheet = _make_sealed_sheet(
            template,
            rater_id="human_rater_1",
            score_fn=lambda _i, _it: {
                "correctness": 5,
                "evidence_use": "not_assessable",
                "maintainability": 4,
                "causal_explanation": "not_assessable",
            },
        )
        summary = audit.unblind_and_summarize(sheet, key, packet)
        self.assertEqual(summary["rater_count"], 1)
        self.assertEqual(summary["inter_rater_status"], "not_assessable_single_rater")
        self.assertIsNone(summary["inter_rater_agreement"])
        self.assertIsNone(summary["disagreement_items"])

        for arm in ("arm_a_control", "arm_b_fts5", "arm_c_full_crsi"):
            arm_stats = summary["arms"][arm]
            self.assertEqual(arm_stats["correctness"]["assessed_count"], 10)
            self.assertEqual(arm_stats["correctness"]["mean"], 5.0)
            self.assertEqual(arm_stats["evidence_use"]["assessed_count"], 0)
            self.assertEqual(arm_stats["evidence_use"]["not_assessable_count"], 10)
            self.assertIsNone(arm_stats["evidence_use"]["mean"])
            self.assertIsNone(arm_stats["causal_explanation"]["mean"])

    def test_multi_rater_unblind_preserves_explicit_disagreement_and_spread(self) -> None:
        packet = json.loads(self.packet_path.read_text(encoding="utf-8"))
        key = json.loads(self.key_path.read_text(encoding="utf-8"))
        template = json.loads(self.template_path.read_text(encoding="utf-8"))

        sheet_1 = _make_sealed_sheet(
            template,
            rater_id="rater_alpha",
            score_fn=lambda i, _it: {
                "correctness": 5 if i == 0 else 4,
                "evidence_use": 4 if i == 1 else "not_assessable",
                "maintainability": 4,
                "causal_explanation": "not_assessable",
            },
        )
        sheet_2 = _make_sealed_sheet(
            template,
            rater_id="rater_beta",
            score_fn=lambda i, _it: {
                "correctness": 2 if i == 0 else 4,  # major disagreement (spread=3) on BLIND-001
                "evidence_use": "not_assessable",   # assessability mismatch on BLIND-002
                "maintainability": 3 if i == 2 else 4,  # minor spread=1 on BLIND-003
                "causal_explanation": "not_assessable",
            },
        )
        summary = audit.unblind_and_summarize([sheet_1, sheet_2], key, packet)
        self.assertEqual(summary["rater_count"], 2)
        self.assertEqual(summary["inter_rater_status"], "computed")

        ira = summary["inter_rater_agreement"]
        self.assertIsNotNone(ira)
        self.assertEqual(ira["overall"]["score_disagreement_count"], 2)
        self.assertEqual(ira["overall"]["major_disagreement_count"], 1)
        self.assertEqual(ira["overall"]["assessability_disagreement_count"], 1)
        self.assertEqual(ira["overall"]["max_spread"], 3)

        # Verify explicit per-item disagreement records are preserved verbatim.
        disagreements = summary["disagreement_items"]
        self.assertEqual(len(disagreements), 3)
        by_key = {(d["blind_id"], d["dimension"]): d for d in disagreements}

        d_major = by_key[("BLIND-001", "correctness")]
        self.assertEqual(d_major["disagreement_type"], "numeric_spread")
        self.assertEqual(d_major["spread"], 3)
        self.assertEqual(d_major["rater_scores"], {"rater_alpha": 5, "rater_beta": 2})

        d_assess = by_key[("BLIND-002", "evidence_use")]
        self.assertEqual(d_assess["disagreement_type"], "assessability_mismatch")
        self.assertIsNone(d_assess["spread"])
        self.assertEqual(d_assess["rater_scores"], {"rater_alpha": 4, "rater_beta": "not_assessable"})

        d_minor = by_key[("BLIND-003", "maintainability")]
        self.assertEqual(d_minor["disagreement_type"], "numeric_spread")
        self.assertEqual(d_minor["spread"], 1)

    def test_cli_build_and_validate_in_temp_dir_zero_host_writes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "out"
            rc_build = audit.main(
                [
                    "build",
                    "--runs-jsonl",
                    str(self.runs_jsonl),
                    "--out-dir",
                    str(out_dir),
                    "--seed",
                    "20261213",
                    "--attempt-index",
                    "1",
                ]
            )
            self.assertEqual(rc_build, 0)
            rc_val_pending = audit.main(
                [
                    "validate",
                    "--packet",
                    str(out_dir / "plan10_blind_packet.json"),
                    "--score-sheet",
                    str(out_dir / "plan10_blind_score_template.json"),
                    "--allow-pending",
                ]
            )
            self.assertEqual(rc_val_pending, 0)


if __name__ == "__main__":
    unittest.main()
