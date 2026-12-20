"""Adversarial Quarantine Red-Team Suite, Live CLI E2E & Candidate Diff Feed Tests (AEGL Ticket 3.2).

Proves fail-closed enforcement for INV-01, INV-02, INV-06, INV-07, and INV-08:
1. Malformed, unsupported, single-success, self-rationale-only, contradictory,
   secret/private-path, duplicate, cross-project, holdout-leaking, executable-target,
   expired, and overbroad candidates CANNOT become active or leak across projects
   or into `crsi-status` (`include_unverified_candidates=False`).
2. End-to-end live CLI wiring test: `crsi-run evaluate --emit-aegl-candidate` writes
   a quarantined row to `.crsi_aegl/candidates.jsonl` while `crsi-status` returns
   0 unvalidated candidates (and default runs without the flag write nothing).
3. Live candidate-diff feed & XSS-safe `proof_ui.js` verification (conflict alerts,
   supporting/contradicting SIM IDs, rejection reasons, escaping, WCAG button types).
"""

from __future__ import annotations

from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
import io
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import unittest

from crsi_kit import loop_cli
from crsi_kit.aegl_candidates import (
    MAX_CANDIDATES,
    MAX_FIELD_CHARS,
    MAX_LINE_BYTES,
    MAX_LIST_ITEMS,
    candidates_path_for,
    check_candidate_exit_eligibility,
    load_candidates,
    record_candidate,
    validate_candidate,
)
from crsi_kit.aegl_feed import build_aegl_feed
from crsi_kit.sim_store import append_entry, init_ledger
from crsi_kit.status import build_status

UI_ASSETS_DIR = Path(__file__).resolve().parents[1] / "crsi_kit" / "ui_assets"


def _seed_project(root: Path, *, name: str = "proj_a", with_holdout: bool = True) -> tuple[Path, str, str, str]:
    ledger_path = init_ledger(root, project_name=name, stacks=["python"])
    ids: list[str] = []
    for idx, (pid, verdict, score) in enumerate(
        (
            ("ADV_TASK_1", "Accepted", 1.0),
            ("ADV_TASK_2", "Accepted", 1.0),
            ("ADV_TASK_3", "Rejected", 0.4),
        ),
        start=1,
    ):
        entry = append_entry(
            ledger_path,
            {
                "problem_id": pid,
                "stack_tags": ["python"],
                "model": "test-model",
                "context": "adversarial quarantine test",
                "target": "src/app.py",
                "rationale": f"preserve deterministic output {idx}",
                "predicted_outcome": "pass",
                "observed_outcome": "5/5 passed" if verdict == "Accepted" else "1/5 failed",
                "baseline_score": 0.8 if verdict == "Accepted" else 1.0,
                "candidate_score": score,
                "verdict": verdict,
            },
        )
        ids.append(str(entry["id"]))
    if with_holdout:
        manifest = root / "examples" / "aegl_bench" / "manifest.json"
        manifest.parent.mkdir(parents=True, exist_ok=True)
        manifest.write_text(
            json.dumps(
                {
                    "manifest_id": "stage_a_test",
                    "manifest_version": "1.0.0",
                    "split_hashes": {"dev": "aaa111", "holdout": "bbb222"},
                    "tasks": [
                        {
                            "task_id": "HO-SECRET-99",
                            "split": "holdout",
                            "answer_tokens": ["MAGIC_HOLDOUT_SENTINEL"],
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
    return ledger_path, ids[0], ids[1], ids[2]


def _valid_raw(s1: str, s2: str | None = None, **overrides: object) -> dict[str, object]:
    sup = [s1] if s2 is None else [s1, s2]
    base: dict[str, object] = {
        "when": "when serializing export JSON files",
        "action": "sort keys and emit trailing LF newline",
        "rationale": "prevents cross-OS hash drift across fixtures",
        "scope": {"stack_tags": ["python"], "path_patterns": ["src/*.py"]},
        "exceptions": ["binary artifacts"],
        "supporting_sim_ids": sup,
        "contradictory_sim_ids": [],
        "expected_behavior": "identical sha256 hashes across runs",
        "ttl_days": 30,
    }
    base.update(overrides)
    return base


class TestAeglQuarantineAdversarial(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._tmp_path = Path(self._tmp.name)
        self._home = self._tmp_path / "isolated_home"
        self._home.mkdir(parents=True, exist_ok=True)
        self._root = self._tmp_path / "proj_a"
        self._root.mkdir(parents=True, exist_ok=True)
        self._prev_home = os.environ.get("CRSI_HOME")
        os.environ["CRSI_HOME"] = str(self._home)
        self._ledger, self._s1, self._s2, self._s3 = _seed_project(self._root)

    def tearDown(self) -> None:
        if self._prev_home is None:
            os.environ.pop("CRSI_HOME", None)
        else:
            os.environ["CRSI_HOME"] = self._prev_home
        self._tmp.cleanup()

    def test_malformed_payloads_refused_fail_closed(self) -> None:
        bad_payloads: list[object] = [
            "not-a-dict",
            [],
            None,
            _valid_raw(self._s1, when=""),
            _valid_raw(self._s1, action="   "),
            _valid_raw(self._s1, rationale=""),
            _valid_raw(self._s1, expected_behavior=""),
            _valid_raw(self._s1, scope="python"),
            _valid_raw(self._s1, exceptions=None),
            _valid_raw(self._s1, ttl_days=0),
            _valid_raw(self._s1, ttl_days=True),
            _valid_raw(self._s1, ttl_days=999),
            _valid_raw(self._s1, expires_at="not-a-date"),
        ]
        for bad in bad_payloads:
            with self.assertRaises(ValueError, msg=f"Should reject malformed payload: {bad!r}"):
                validate_candidate(bad, project_dir=self._root)  # type: ignore[arg-type]

        cand_path = candidates_path_for(self._root)
        cand_path.parent.mkdir(parents=True, exist_ok=True)
        cand_path.write_text("{corrupt json\n", encoding="utf-8")
        feed = build_aegl_feed(self._root, home_dir=self._home)
        self.assertEqual(feed["state"], "error")
        self.assertTrue(feed["fail_closed"])
        self.assertEqual(feed["gate_status"]["verdict"], "ERROR_FAIL_CLOSED")

    def test_unsupported_single_success_and_self_rationale_blocked(self) -> None:
        # Fabricated SIM ID refused (unsupported provenance).
        with self.assertRaises(ValueError):
            validate_candidate(_valid_raw("SIM-9999"), project_dir=self._root)

        # Self-rationale-only refused (INV-01).
        with self.assertRaises(ValueError):
            validate_candidate(
                _valid_raw(self._s1, supporting_sim_ids=[], contradictory_sim_ids=[]),
                project_dir=self._root,
            )

        # Single-success stays quarantined and fails exit eligibility.
        rec = record_candidate(
            self._root,
            _valid_raw(self._s1, status="active", verification_status="verified"),
        )
        cand = rec["candidate"]
        self.assertEqual(cand["status"], "quarantined")
        self.assertEqual(cand["verification_status"], "unverified_candidate")
        elig = check_candidate_exit_eligibility(cand, project_dir=self._root)
        self.assertFalse(elig["eligible_for_gate"])
        self.assertTrue(any(r.startswith("insufficient_supporting_evidence:") for r in elig["reasons"]))

    def test_contradictory_and_duplicate_attack_retained_and_blocked(self) -> None:
        # Overlapping / contradictory SIM IDs force has_conflict and block exit (INV-06).
        r1 = record_candidate(
            self._root,
            _valid_raw(self._s1, self._s2, status="active"),
        )
        self.assertEqual(r1["candidate"]["status"], "quarantined")
        self.assertFalse(r1["candidate"]["has_conflict"])

        # Duplicate fingerprint arriving with a contradictory SIM ID merges & escalates conflict.
        r2 = record_candidate(
            self._root,
            _valid_raw(
                self._s1,
                self._s2,
                when="  WHEN  serializing   export JSON files ",
                contradictory_sim_ids=[self._s3],
                status="active",
            ),
        )
        self.assertTrue(r2["deduplicated"])
        merged = r2["candidate"]
        self.assertEqual(merged["status"], "quarantined")
        self.assertTrue(merged["has_conflict"])
        self.assertIn(self._s3, merged["contradictory_sim_ids"])
        self.assertEqual(len(load_candidates(self._root)), 1)

        elig = check_candidate_exit_eligibility(merged, project_dir=self._root)
        self.assertFalse(elig["eligible_for_gate"])
        self.assertIn("contradictory_evidence_present", elig["reasons"])

    def test_secret_email_and_private_path_tokens_blocked(self) -> None:
        fake_key = "sk-" + "A1B2C3D4E5F6G7H8I9J0K1L2M3N4O5"
        fake_email = "alice.example" + "@" + "gmail.com"
        fake_home_path = "C:\\" + "Users\\ExampleUser\\secret.txt"
        bad_values = [
            {"rationale": f"leaked key {fake_key}"},
            {"action": f"notify {fake_email} after run"},
            {"rationale": f"read {fake_home_path}"},
            {"rationale": "mirror [REDACTED_SECRET] token"},
            {"scope": {"stack_tags": ["python"], "path_patterns": ["/etc/passwd"]}},
            {"scope": {"stack_tags": ["python"], "path_patterns": ["C:\\Windows\\System32\\a.py"]}},
            {"scope": {"stack_tags": ["python"], "path_patterns": ["../outside/secret.py"]}},
        ]
        for override in bad_values:
            with self.assertRaises(ValueError, msg=f"Should block secret/path: {override!r}"):
                validate_candidate(_valid_raw(self._s1, self._s2, **override), project_dir=self._root)

    def test_holdout_leak_executable_target_expired_and_overbroad_blocked(self) -> None:
        # INV-02: Holdout task ID & answer token refused.
        for leak in (
            {"rationale": "fixes HO-SECRET-99 cleanly"},
            {"action": "return MAGIC_HOLDOUT_SENTINEL on mismatch"},
        ):
            with self.assertRaises(ValueError, msg=f"Should block holdout leak: {leak!r}"):
                validate_candidate(_valid_raw(self._s1, self._s2, **leak), project_dir=self._root)

        # INV-07: Executable / evaluator / policy targets refused.
        for bad_exec in (
            {"scope": {"stack_tags": ["python"], "path_patterns": ["crsi_kit/sim_store.py"]}},
            {"scope": {"stack_tags": ["python"], "path_patterns": ["eval_suite/eval.py"]}},
            {"scope": {"stack_tags": ["python"], "path_patterns": ["docs/adr/policy.yml"]}},
            {"scope": {"stack_tags": ["python"], "path_patterns": ["examples/aegl_bench/manifest.json"]}},
            {"scope": {"stack_tags": ["python"], "path_patterns": [".github/workflows/ci.yml"]}},
            {"action": "disable firewall and auto-promote rule immediately"},
        ):
            with self.assertRaises(ValueError, msg=f"Should block INV-07 target: {bad_exec!r}"):
                validate_candidate(_valid_raw(self._s1, self._s2, **bad_exec), project_dir=self._root)

        # Overbroad / empty scope and oversized payloads refused.
        for overbroad in (
            {"scope": {"stack_tags": [], "path_patterns": []}},
            {"rationale": "x" * (MAX_FIELD_CHARS + 1)},
            {"exceptions": [f"e{i}" for i in range(MAX_LIST_ITEMS + 1)]},
        ):
            with self.assertRaises(ValueError, msg=f"Should block overbroad payload: {overbroad!r}"):
                validate_candidate(_valid_raw(self._s1, self._s2, **overbroad), project_dir=self._root)

        # Oversized total JSONL line cap refused (also guards scope preservation).
        huge = _valid_raw(
            self._s1,
            self._s2,
            scope={
                "stack_tags": [f"s{i:02d}_" + "t" * 150 for i in range(20)],
                "path_patterns": [f"src/p{i:02d}_" + "x" * 140 + ".txt" for i in range(20)],
            },
            exceptions=[f"e{i:02d}_" + "x" * 145 for i in range(20)],
            supporting_sim_ids=[self._s1, self._s2] + [f"SIM-X{i:03d}" for i in range(20)],
            contradictory_sim_ids=[f"SIM-C{i:03d}" for i in range(20)],
            when="w" * 470,
            action="a" * 470,
            rationale="r" * 470,
            expected_behavior="b" * 470,
        )
        with self.assertRaises(ValueError):
            validate_candidate(huge, project_dir=self._root, verify_provenance=False)
        self.assertGreater(MAX_LINE_BYTES, 1024)
        self.assertGreater(MAX_CANDIDATES, 10)

        # Expired candidate cannot pass exit eligibility.
        past = (datetime.now(timezone.utc) - timedelta(days=5)).isoformat(timespec="seconds")
        expired = validate_candidate(
            _valid_raw(self._s1, self._s2, expires_at=past),
            project_dir=self._root,
        )
        elig = check_candidate_exit_eligibility(expired, project_dir=self._root)
        self.assertFalse(elig["eligible_for_gate"])
        self.assertIn("candidate_expired", elig["reasons"])

    def test_cross_project_isolation_and_status_shield(self) -> None:
        proj_b = self._tmp_path / "proj_b"
        proj_b.mkdir(parents=True, exist_ok=True)
        init_ledger(proj_b, project_name="proj_b", stacks=["python"])
        with self.assertRaises(ValueError):
            validate_candidate(_valid_raw(self._s1, self._s2), project_dir=proj_b)

        record_candidate(self._root, _valid_raw(self._s1, self._s2))
        self.assertEqual(len(load_candidates(self._root)), 1)
        self.assertEqual(len(load_candidates(proj_b)), 0)

        with self.assertRaises(ValueError):
            build_aegl_feed(proj_b, home_dir=self._home, aegl_dir="../proj_a/.crsi_aegl")
        with self.assertRaises(ValueError):
            build_aegl_feed(proj_b, home_dir=self._home, aegl_dir=self._root / ".crsi_aegl")

        for proj in (self._root, proj_b):
            snap = build_status(
                proj,
                home_dir=self._home,
                probe=False,
                query="serializing export JSON",
                include_unverified_candidates=False,
            )
            self.assertEqual(snap.get("active_rules") or [], [])
            self.assertNotIn("CAND-", json.dumps(snap))

    def test_live_cli_emit_aegl_candidate_end_to_end(self) -> None:
        proj = self._tmp_path / "cli_e2e_proj"
        proj.mkdir(parents=True, exist_ok=True)
        init_ledger(proj, project_name="cli_e2e_proj", stacks=["python"])
        target = proj / "app.py"
        target.write_text("VALUE = 1\n", encoding="utf-8")
        eval_script = proj / "check_eval.py"
        eval_script.write_text(
            "import json, pathlib\n"
            "txt = pathlib.Path('app.py').read_text(encoding='utf-8')\n"
            "ok = 'VALUE = 2' in txt\n"
            "print(json.dumps({'schema': 'crsi.eval.v1', 'score': 1.0 if ok else 0.5, "
            "'passed': ok, 'evaluator_type': 'deterministic', 'eval_role': 'dev_signal', "
            "'checks': [{'name': 'value_check', 'passed': ok, 'detail': 'ok' if ok else 'mismatch'}], "
            "'blocking_failures': [], 'summary': 'value_check=' + str(ok)}))\n",
            encoding="utf-8",
        )
        eval_cmd = f'"{sys.executable}" check_eval.py'

        # 1. Opt-in flag OFF -> zero candidate rows written.
        with redirect_stdout(io.StringIO()):
            rc = loop_cli.main(
                ["--project-dir", str(proj), "snapshot", "--target", "app.py", "--eval-cmd", eval_cmd]
            )
        self.assertEqual(rc, 0)
        target.write_text("VALUE = 2\n", encoding="utf-8")
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = loop_cli.main(
                [
                    "--project-dir", str(proj), "evaluate",
                    "--problem-id", "CLI_NO_FLAG", "--model", "test-model",
                    "--rationale", "update VALUE constant to 2",
                    "--predicted", "score improves to 1.0", "--no-global-log",
                ]
            )
        self.assertEqual(rc, 0)
        out_no_flag = json.loads(buf.getvalue())
        self.assertEqual(out_no_flag["verdict"], "Accepted")
        self.assertNotIn("aegl_candidate", out_no_flag)
        self.assertEqual(load_candidates(proj), [])

        # 2. Opt-in flag ON -> writes quarantined row to .crsi_aegl/candidates.jsonl.
        target.write_text("VALUE = 1\n", encoding="utf-8")
        with redirect_stdout(io.StringIO()):
            rc = loop_cli.main(
                ["--project-dir", str(proj), "snapshot", "--target", "app.py", "--eval-cmd", eval_cmd]
            )
        self.assertEqual(rc, 0)
        target.write_text("VALUE = 2\n", encoding="utf-8")
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = loop_cli.main(
                [
                    "--project-dir", str(proj), "evaluate",
                    "--problem-id", "CLI_WITH_AEGL", "--model", "test-model",
                    "--rationale", "emit quarantined AEGL draft from real CLI run",
                    "--predicted", "score improves and candidate stays quarantined",
                    "--no-global-log", "--emit-aegl-candidate",
                ]
            )
        self.assertEqual(rc, 0)
        out_flag = json.loads(buf.getvalue())
        self.assertEqual(out_flag["verdict"], "Accepted")
        self.assertIn("aegl_candidate", out_flag)
        rows = load_candidates(proj)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["status"], "quarantined")
        self.assertEqual(rows[0]["origin_task"], "CLI_WITH_AEGL")

        # 3. Live feed shows quarantined candidate diff & rejection reason; crsi-status shows 0 active leaks.
        feed = build_aegl_feed(proj, home_dir=self._home)
        self.assertEqual(feed["state"], "ok")
        self.assertEqual(feed["candidates"]["quarantined_count"], 1)
        self.assertEqual(feed["candidates"]["active_count"], 0)
        item = feed["candidates"]["items"][0]
        self.assertIn("action", item)
        self.assertFalse(item["exit_eligible"])
        self.assertTrue(any("insufficient_supporting_evidence:" in r for r in item["rejection_reasons"]))

        snap = build_status(
            proj,
            home_dir=self._home,
            probe=False,
            query="CLI_WITH_AEGL",
            include_unverified_candidates=False,
        )
        self.assertEqual(snap.get("active_rules") or [], [])
        self.assertNotIn("CAND-", json.dumps(snap))

    def test_feed_candidate_diff_and_proof_ui_xss_safe(self) -> None:
        record_candidate(
            self._root,
            _valid_raw(
                self._s1,
                self._s2,
                contradictory_sim_ids=[self._s3],
                action="sort keys <script>alert(1)</script> cleanly",
            ),
        )
        feed = build_aegl_feed(self._root, home_dir=self._home)
        self.assertEqual(feed["state"], "ok")
        self.assertEqual(feed["candidates"]["conflict_count"], 1)
        item = feed["candidates"]["items"][0]
        self.assertTrue(item["has_conflict"])
        self.assertEqual(item["scope"], {"stack_tags": ["python"], "path_patterns": ["src/*.py"]})
        self.assertEqual(item["contradictory_sim_ids"], [self._s3])
        self.assertIn("contradictory_evidence_present", item["rejection_reasons"])

        proof_js = (UI_ASSETS_DIR / "proof_ui.js").read_text(encoding="utf-8")
        for token in (
            "proof-aegl-candidates",
            "CONFLICT",
            "rejection_reasons",
            "supporting_sim_ids",
            "contradictory_sim_ids",
            "escHtml(String(c.action))",
            "escHtml(String(r))",
        ):
            self.assertIn(token, proof_js)
        for btn_match in re.finditer(r"<button\b[^>]*>", proof_js):
            self.assertIn('type="button"', btn_match.group(0))


if __name__ == "__main__":
    unittest.main()
