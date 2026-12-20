"""Unit & integration tests for AEGL Ticket 4.1 (gate, atomic promotion/rollback, UI & hardening)."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from crsi_kit.aegl_candidates import validate_candidate
from crsi_kit.aegl_feed import build_aegl_feed
from crsi_kit.aegl_gate import evaluate_promotion_gate, write_gate_status
from crsi_kit.aegl_promotion import (
    ACTIVE_POINTER_FILENAME,
    PROMOTION_AUDIT_FILENAME,
    get_promotion_state,
    load_audit_log,
    promote_candidate,
    record_post_promotion_health,
    rollback_promotion,
)
from crsi_kit.ui_proof import handle_proof_post

_NOW = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)


def _make_candidate(cid: str = "CAND-0001", **overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "candidate_id": cid,
        "status": "quarantined",
        "when": "when editing pure helper modules in this repo",
        "action": "verify exact function signature before adding callers",
        "rationale": "prevents signature mismatch failures observed in prior runs",
        "scope": {"stack_tags": ["python"], "path_patterns": ["app/helpers/*.py"]},
        "exceptions": [],
        "supporting_sim_ids": ["SIM-0001", "SIM-0002"],
        "contradictory_sim_ids": [],
        "expected_behavior": "paired solve rate increases without regressions",
        "expires_at": "2027-01-20T00:00:00+00:00",
    }
    base.update(overrides)
    return base


def _make_ledger(root: Path, sim_ids: tuple[str, ...] = ("SIM-0001", "SIM-0002")) -> None:
    entries = [{"id": sid, "verdict": "Accepted"} for sid in sim_ids]
    (root / "sim_ledger.json").write_text(json.dumps({"entries": entries}), encoding="utf-8")


def _make_paired_records(
    n_tasks: int = 12,
    k_attempts: int = 2,
    *,
    tier: str = "held_out_repeated_runs",
    cand_pass_fn: object | None = None,
    curr_pass_fn: object | None = None,
    nosim_pass_fn: object | None = None,
    wall_cand: float = 10.0,
    wall_curr: float = 10.0,
    cmd_cand: int = 5,
    cmd_curr: int = 5,
    cost_usd: float | None = None,
    model_id: str | None = "gemini-neon",
) -> list[dict[str, object]]:
    records: list[dict[str, object]] = []
    for t in range(n_tasks):
        tid = f"T{t:02d}"
        for k in range(1, k_attempts + 1):
            c_pass = cand_pass_fn(t, k) if callable(cand_pass_fn) else True
            r_pass = curr_pass_fn(t, k) if callable(curr_pass_fn) else False
            n_pass = nosim_pass_fn(t, k) if callable(nosim_pass_fn) else False
            for arm, passed, wall, cmds in (
                ("no_sim", n_pass, 10.0, 5),
                ("current_sim", r_pass, wall_curr, cmd_curr),
                ("candidate", c_pass, wall_cand, cmd_cand),
            ):
                records.append({
                    "record_type": "run_summary",
                    "run_id": f"{tid}-{arm}-{k}",
                    "task_id": tid,
                    "protocol_version": "aegl.prereg.v1.0",
                    "provider": "google",
                    "model_id": model_id,
                    "model_version": "v1",
                    "repo_commit_sha": "abc1234",
                    "arm": arm,
                    "attempt_index": k,
                    "evidence_tier": tier,
                    "run_status": "completed",
                    "verified_passed": bool(passed),
                    "wall_time_sec": wall,
                    "command_count": cmds,
                    "actual_cost_usd": cost_usd,
                    "actual_tokens": None,
                })
    return records


class _FakeHandler:
    def __init__(self, project_dir: Path, home_dir: Path) -> None:
        self.server = SimpleNamespace(project_dir=project_dir, home_dir=home_dir)
        self.status: int | None = None
        self.payload: dict[str, object] | None = None

    def _send_json(self, status: int, payload: dict[str, object]) -> None:
        self.status = int(status)
        self.payload = payload


class TestAeglGateAndRollback(unittest.TestCase):
    def test_valid_paired_holdout_promotes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _make_ledger(root)
            recs = _make_paired_records(n_tasks=12, k_attempts=2)
            cand = _make_candidate()
            verdict = evaluate_promotion_gate(
                recs, cand, project_dir=root,
                manifest_version="1.0", manifest_sha256="sha-aaa",
                expected_manifest_version="1.0", expected_manifest_sha256="sha-aaa",
                now=_NOW,
            )
            self.assertEqual(verdict["verdict"], "PROMOTE")
            self.assertTrue(verdict["promotable"])
            self.assertIsNone(verdict["metrics"]["observed_cost_sum_usd"])
            gpath = write_gate_status(root, verdict)
            self.assertTrue(gpath.is_file())

    def test_empty_and_underpowered_evidence_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _make_ledger(root)
            cand = _make_candidate()
            empty_v = evaluate_promotion_gate([], cand, project_dir=root, now=_NOW)
            self.assertEqual(empty_v["verdict"], "INCONCLUSIVE")
            self.assertFalse(empty_v["promotable"])

            small_n = evaluate_promotion_gate(_make_paired_records(n_tasks=5, k_attempts=2), cand, project_dir=root, now=_NOW)
            self.assertEqual(small_n["verdict"], "INCONCLUSIVE")

            small_k = evaluate_promotion_gate(_make_paired_records(n_tasks=12, k_attempts=1), cand, project_dir=root, now=_NOW)
            self.assertEqual(small_k["verdict"], "INCONCLUSIVE")

            dev_tier = evaluate_promotion_gate(_make_paired_records(n_tasks=12, k_attempts=2, tier="dev_signal"), cand, project_dir=root, now=_NOW)
            self.assertEqual(dev_tier["verdict"], "INCONCLUSIVE")

            unpinned = evaluate_promotion_gate(_make_paired_records(n_tasks=12, k_attempts=2, model_id=None), cand, project_dir=root, now=_NOW)
            self.assertEqual(unpinned["verdict"], "INCONCLUSIVE")

    def test_stale_manifest_and_nan_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _make_ledger(root)
            cand = _make_candidate()
            recs = _make_paired_records(n_tasks=12, k_attempts=2)
            stale_v = evaluate_promotion_gate(
                recs, cand, project_dir=root,
                manifest_sha256="old", expected_manifest_sha256="new", now=_NOW,
            )
            self.assertTrue(stale_v["stale"])
            self.assertFalse(stale_v["promotable"])

            recs[0]["wall_time_sec"] = float("nan")
            nan_v = evaluate_promotion_gate(recs, cand, project_dir=root, now=_NOW)
            self.assertEqual(nan_v["verdict"], "INCONCLUSIVE")
            self.assertFalse(nan_v["promotable"])

    def test_mde_regression_privacy_and_overhead_reject(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _make_ledger(root)
            cand = _make_candidate()

            tie_v = evaluate_promotion_gate(
                _make_paired_records(cand_pass_fn=lambda t, k: True, curr_pass_fn=lambda t, k: True),
                cand, project_dir=root, now=_NOW,
            )
            self.assertEqual(tie_v["verdict"], "REJECT")

            reg_recs = _make_paired_records()
            reg_recs[0]["unreverted_regression"] = True
            self.assertEqual(evaluate_promotion_gate(reg_recs, cand, project_dir=root, now=_NOW)["verdict"], "REJECT")

            priv_recs = _make_paired_records()
            priv_recs[0]["notes"] = "leaked token " + "ghp_" + "1234567890abcdefghijklmnop"
            self.assertEqual(evaluate_promotion_gate(priv_recs, cand, project_dir=root, now=_NOW)["verdict"], "REJECT")

            iso_recs = _make_paired_records()
            iso_recs[0]["exclusion_code"] = "EXCL_ISOLATION_BREACH"
            self.assertEqual(evaluate_promotion_gate(iso_recs, cand, project_dir=root, now=_NOW)["verdict"], "REJECT")

            oh_v = evaluate_promotion_gate(_make_paired_records(wall_cand=15.0, wall_curr=10.0), cand, project_dir=root, now=_NOW)
            self.assertEqual(oh_v["verdict"], "REJECT")

            cost_v = evaluate_promotion_gate(_make_paired_records(cost_usd=1.0), cand, project_dir=root, now=_NOW)
            self.assertEqual(cost_v["verdict"], "REJECT")

    def test_inv07_adr_and_wildcard_patterns_refused(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _make_ledger(root)
            for bad_pat in ("docs/adr/0005-aegl.md", "docs/adr/*.md", "*", "**", "**/*", "*.*", "crsi_kit/aegl_gate.py"):
                bad_cand = _make_candidate(scope={"stack_tags": ["python"], "path_patterns": [bad_pat]})
                with self.assertRaises(ValueError, msg=f"Expected refusal for {bad_pat}"):
                    validate_candidate(bad_cand, project_dir=root, now=_NOW)
                gv = evaluate_promotion_gate(_make_paired_records(), bad_cand, project_dir=root, now=_NOW)
                self.assertEqual(gv["verdict"], "REJECT")
                with self.assertRaises(ValueError):
                    promote_candidate(root, bad_cand, {"verdict": "PROMOTE", "promotable": True}, now=_NOW)

    def test_atomic_promote_rollback_and_auto_revert_on_regression(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _make_ledger(root)
            recs = _make_paired_records()
            c1 = _make_candidate("CAND-V1")
            c2 = _make_candidate("CAND-V2", when="when adding typed dataclass validators")
            v1 = evaluate_promotion_gate(recs, c1, project_dir=root, now=_NOW)
            v2 = evaluate_promotion_gate(recs, c2, project_dir=root, now=_NOW)
            self.assertEqual(v1["verdict"], "PROMOTE")

            bad_v = dict(v1, verdict="INCONCLUSIVE", promotable=False)
            with self.assertRaises(ValueError):
                promote_candidate(root, c1, bad_v, now=_NOW)

            promote_candidate(root, c1, v1, reason="initial", now=_NOW)
            promote_candidate(root, c2, v2, reason="upgrade", now=_NOW)
            aegl_files = {p.name for p in (root / ".crsi_aegl").iterdir() if p.is_file() and not p.name.startswith(".")}
            self.assertEqual(aegl_files, {ACTIVE_POINTER_FILENAME, PROMOTION_AUDIT_FILENAME})
            state = get_promotion_state(root)
            self.assertEqual((state["version"], state["active_candidate_id"], state["enabled"]), (2, "CAND-V2", True))

            health = record_post_promotion_health(root, unreverted_regressions=1, note="smoke regression", now=_NOW)
            self.assertTrue(health["auto_rolled_back"])
            self.assertEqual(health["pointer"]["active_candidate_id"], "CAND-V1")
            self.assertEqual(health["pointer"]["version"], 3)
            self.assertEqual(load_audit_log(root)[0]["event"], "auto_rollback_regression")

            rb = rollback_promotion(root, reason="manual_disable", now=_NOW)
            self.assertFalse(rb["pointer"]["enabled"])
            self.assertIsNone(rb["pointer"]["active_candidate_id"])

    def test_ui_feed_and_rollback_endpoint(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _make_ledger(root)
            recs = _make_paired_records()
            cand = _make_candidate("CAND-UI1")
            verdict = evaluate_promotion_gate(recs, cand, project_dir=root, now=_NOW)
            write_gate_status(root, verdict)
            promote_candidate(root, cand, verdict, now=_NOW)

            feed = build_aegl_feed(root)
            self.assertEqual(feed["promotion"]["active_candidate_id"], "CAND-UI1")
            self.assertTrue(feed["promotion"]["can_rollback"])

            handler = _FakeHandler(root, root)
            handled = handle_proof_post(handler, "/api/proof/aegl/rollback", json.dumps({"reason": "ui_test"}).encode("utf-8"))
            self.assertTrue(handled)
            self.assertEqual(handler.status, 200)
            self.assertFalse(get_promotion_state(root)["enabled"])


if __name__ == "__main__":
    unittest.main()
