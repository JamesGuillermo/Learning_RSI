"""Plan 11, Phase 11.2a tests: Proof UI, Human Approval Queue & Data Ownership Backend APIs."""
from __future__ import annotations

import contextlib
import hashlib
import http.client
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from urllib.parse import quote

from crsi_kit.control_observer import append_observer_record, build_observer_record
from crsi_kit.convo_store import add_conversation_turn, conversations_path, load_conversations
from crsi_kit.gist_store import add_gist, get_gist
from crsi_kit.memory_index import index_path_for
from crsi_kit.rule_store import get_rule, load_global_rules, propose_rule, rules_path_for
from crsi_kit.scorecard_export import SCORECARD_SCHEMA_NAME
from crsi_kit.sim_store import append_entry, global_lessons_path, init_ledger
from crsi_kit.ui_proof import OWNERSHIP_EXPORT_SCHEMA, REDACTION_CAVEAT
from crsi_kit.ui_server import create_server


class TestPlan11ProofUIApi(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_root = Path(self._tmp.name)
        self.project_dir = self.tmp_root / "sample_proj"
        self.project_dir.mkdir(parents=True, exist_ok=True)
        self.home_dir = self.tmp_root / "isolated_home"
        self.home_dir.mkdir(parents=True, exist_ok=True)
        self.ctrl_dir = self.tmp_root / "isolated_ctrl"
        self.ctrl_dir.mkdir(parents=True, exist_ok=True)

        self._orig_env = {
            "CRSI_HOME": os.environ.get("CRSI_HOME"),
            "CRSI_CONTROLLER_DIR": os.environ.get("CRSI_CONTROLLER_DIR"),
        }
        os.environ["CRSI_HOME"] = str(self.home_dir)
        os.environ["CRSI_CONTROLLER_DIR"] = str(self.ctrl_dir)

        self.ledger_path = init_ledger(self.project_dir, project_name="sample_proj", stacks=["python"])
        append_entry(
            self.ledger_path,
            {
                "problem_id": "DEMO_FIX",
                "model": "test-model",
                "context": "unit test fixture",
                "target": "crsi_kit/demo.py",
                "rationale": "Fix edge case safely",
                "predicted_outcome": "Tests pass",
                "verdict": "Accepted",
                "baseline_score": 0.5,
                "candidate_score": 1.0,
                "observed_outcome": "All tests pass",
            },
        )
        append_entry(
            self.ledger_path,
            {
                "problem_id": "DEMO_FIX_2",
                "model": "test-model",
                "context": "unit test fixture",
                "target": "crsi_kit/demo2.py",
                "rationale": "Second verified fix",
                "predicted_outcome": "Tests pass",
                "verdict": "Accepted",
                "baseline_score": 0.8,
                "candidate_score": 1.0,
                "observed_outcome": "All tests pass",
            },
        )

        self.server = create_server(
            project_dir=self.project_dir,
            port=0,
            home_dir=self.home_dir,
            probe=False,
            poll_interval=0.2,
        )
        self.port = self.server.server_port
        self.token = self.server.session_token
        self._thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self._thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self._thread.join(timeout=2.0)
        for key, val in self._orig_env.items():
            if val is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = val
        self._tmp.cleanup()

    def _request(
        self,
        method: str,
        path: str,
        *,
        body: dict | None = None,
        token: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        hdrs: dict[str, str] = {"Host": f"127.0.0.1:{self.port}"}
        if token is not None:
            hdrs["X-CRSI-Token"] = token
        if headers:
            hdrs.update(headers)
        raw_body = b""
        if body is not None:
            raw_body = json.dumps(body).encode("utf-8")
            hdrs.setdefault("Content-Type", "application/json")
        conn.request(method, path, body=raw_body if method == "POST" else None, headers=hdrs)
        resp = conn.getresponse()
        data = resp.read()
        resp_hdrs = {k.lower(): v for k, v in resp.getheaders()}
        conn.close()
        return resp.status, resp_hdrs, data

    def _write_observer_log(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        for arm, passed in (("arm_a_control", False), ("arm_c_full_crsi", True)):
            rec = build_observer_record(
                batch_id="batch_1",
                task_id="T-01",
                attempt_index=1,
                arm=arm,
                repo_commit_sha="deadbeef1234",
                evidence_tier="mechanism_test",
                verified_passed=passed,
                verified_score=1.0 if passed else 0.0,
                wall_time_sec=1.25,
                actual_total_tokens=None,
                actual_cost_usd=None,
                estimated_tokens=300,
                memory_reads_disabled=(arm == "arm_a_control"),
            )
            append_observer_record(rec, output_dir=path.parent, filename=path.name)

    def test_scorecard_ledger_only_preserves_strict_nulls(self) -> None:
        status, _, raw = self._request("GET", "/api/proof/scorecard", token=self.token)
        self.assertEqual(status, 200)
        data = json.loads(raw.decode("utf-8"))
        self.assertEqual(data["schema"], SCORECARD_SCHEMA_NAME)
        self.assertEqual(data["evidence_tier"], "dev_signal")
        self.assertTrue(data["inferential_stats_suppressed"])
        self.assertEqual(data["arm_rows"], [])
        self.assertIsNone(data["anti_survivorship"]["eligible_runs"])
        self.assertIsNone(data["anti_survivorship"]["timeout_count"])

    def test_scorecard_with_project_and_crsi_home_observer_logs_and_exports(self) -> None:
        proj_log = self.project_dir / "logs" / "obs.jsonl"
        self._write_observer_log(proj_log)

        status, _, raw = self._request("GET", "/api/proof/scorecard?log=logs/obs.jsonl", token=self.token)
        self.assertEqual(status, 200)
        data = json.loads(raw.decode("utf-8"))
        self.assertEqual(data["evidence_tier"], "mechanism_test")
        self.assertEqual(len(data["arm_rows"]), 2)
        for row in data["arm_rows"]:
            self.assertIsNone(row["actual_total_tokens_mean"])
            self.assertIsNone(row["actual_cost_usd_per_solved_task"])

        for ext, expected_ct in ((".json", "application/json"), (".csv", "text/csv"), (".md", "text/markdown")):
            st, hdrs, body = self._request("GET", f"/api/proof/scorecard{ext}?log=logs/obs.jsonl", token=self.token)
            self.assertEqual(st, 200)
            self.assertIn(expected_ct, hdrs["content-type"])
            self.assertIn("attachment;", hdrs.get("content-disposition", ""))
            self.assertNotIn(b"\r\n", body)

        crsi_log = self.home_dir / ".crsi" / "observer_runs.jsonl"
        self._write_observer_log(crsi_log)
        st, _, _ = self._request("GET", f"/api/proof/scorecard?log={quote(str(crsi_log))}", token=self.token)
        self.assertEqual(st, 200)

        st, _, raw = self._request(
            "GET", "/api/proof/scorecard?log=logs/obs.jsonl&evidence_tier=paired_human_trial", token=self.token,
        )
        self.assertEqual(st, 400)
        self.assertIn("laundering", json.loads(raw.decode("utf-8"))["error"].lower())

    def test_scorecard_log_allowlist_rejects_traversal_outside_home_and_non_observer_files(self) -> None:
        st, _, _ = self._request("GET", "/api/proof/scorecard?log=../outside.jsonl", token=self.token)
        self.assertEqual(st, 400)

        outside_home_log = self.home_dir / "arbitrary.jsonl"
        self._write_observer_log(outside_home_log)
        st, _, _ = self._request("GET", f"/api/proof/scorecard?log={quote(str(outside_home_log))}", token=self.token)
        self.assertEqual(st, 400)

        add_conversation_turn(
            prompt="hello", insight="test insight", pareto_80_20="80/20",
            project="sample_proj", home_dir=self.home_dir,
        )
        cpath = conversations_path(home_dir=self.home_dir)
        st, _, raw = self._request("GET", f"/api/proof/scorecard?log={quote(str(cpath))}", token=self.token)
        self.assertEqual(st, 400)
        self.assertIn("forbidden", json.loads(raw.decode("utf-8"))["error"].lower())

        bad_log = self.project_dir / "not_observer.jsonl"
        bad_log.write_text('{"foo": "bar"}\n', encoding="utf-8")
        st, _, _ = self._request("GET", "/api/proof/scorecard?log=not_observer.jsonl", token=self.token)
        self.assertEqual(st, 400)

    def test_approval_queue_zero_mutation_fail_closed_on_secret_or_provenance_failure(self) -> None:
        rule_bad_path = propose_rule(
            self.project_dir,
            when="when reading sensitive files",
            action_do="keep relative paths",
            because="verified in SIM-0001",
            source_refs=["SIM-0001"],
            path_patterns=["src/safe.py"],
            home_dir=self.home_dir,
        )
        rid_path = rule_bad_path["rule_id"]
        rpath = rules_path_for(self.project_dir)
        rpath.write_text(rpath.read_text(encoding="utf-8").replace("src/safe.py", "../escape.py"), encoding="utf-8")

        before_sha = hashlib.sha256(rpath.read_bytes()).hexdigest()
        st, _, raw = self._request(
            "POST",
            "/api/proof/approval-queue/decide",
            body={"rule_id": rid_path, "decision": "approve", "review_note": "attempting approve"},
            token=self.token,
        )
        self.assertEqual(st, 400)
        resp = json.loads(raw.decode("utf-8"))
        self.assertFalse(resp["mutated"])
        self.assertFalse(resp["gates"]["secret_scrubbed"])
        self.assertEqual(hashlib.sha256(rpath.read_bytes()).hexdigest(), before_sha)
        self.assertEqual(get_rule(self.project_dir, rid_path)["status"], "candidate")
        self.assertEqual(load_global_rules(home_dir=self.home_dir), [])

        rpath.write_text(
            rpath.read_text(encoding="utf-8").replace("../escape.py", "src/safe.py").replace("SIM-0001", "SIM-9999"),
            encoding="utf-8",
        )
        before_sha_2 = hashlib.sha256(rpath.read_bytes()).hexdigest()
        st2, _, raw2 = self._request(
            "POST",
            "/api/proof/approval-queue/decide",
            body={"rule_id": rid_path, "decision": "approve", "review_note": "attempting approve"},
            token=self.token,
        )
        self.assertEqual(st2, 400)
        resp2 = json.loads(raw2.decode("utf-8"))
        self.assertFalse(resp2["mutated"])
        self.assertFalse(resp2["gates"]["verifiable_provenance"])
        self.assertEqual(hashlib.sha256(rpath.read_bytes()).hexdigest(), before_sha_2)
        self.assertEqual(get_rule(self.project_dir, rid_path)["status"], "candidate")
        self.assertEqual(load_global_rules(home_dir=self.home_dir), [])

    def test_approval_queue_approve_and_reject_workflows(self) -> None:
        lpath = global_lessons_path(self.home_dir)
        lpath.parent.mkdir(parents=True, exist_ok=True)
        lpath.write_text(json.dumps({"problem_id": "UNV_1", "rationale": "advisory only"}) + "\n", encoding="utf-8")

        r1 = propose_rule(
            self.project_dir,
            when="when parsing JSON config",
            action_do="validate schema strictly",
            because="verified in SIM-0001",
            source_refs=["SIM-0001"],
            stack_tags=["python"],
            home_dir=self.home_dir,
        )
        r2 = propose_rule(
            self.project_dir,
            when="when retrying IO",
            action_do="use bounded backoff",
            because="verified in SIM-0002",
            source_refs=["SIM-0002"],
            stack_tags=["python"],
            home_dir=self.home_dir,
        )

        st, _, raw = self._request("GET", "/api/proof/approval-queue", token=self.token)
        self.assertEqual(st, 200)
        qdata = json.loads(raw.decode("utf-8"))
        self.assertEqual(qdata["pending_count"], 2)
        self.assertEqual(qdata["unverified_lessons_count"], 1)
        self.assertEqual(qdata["unverified_candidate_lessons"][0]["scope"], "global_candidate")

        st, _, raw = self._request(
            "POST",
            "/api/proof/approval-queue/decide",
            body={"rule_id": r1["rule_id"], "decision": "approve", "review_note": "LGTM"},
            token=self.token,
        )
        self.assertEqual(st, 200)
        resp = json.loads(raw.decode("utf-8"))
        self.assertTrue(resp["ok"])
        self.assertEqual(resp["scope"], "global_verified")
        self.assertTrue(resp["index_synced"])
        self.assertEqual(len(load_global_rules(home_dir=self.home_dir)), 1)

        st, _, raw = self._request(
            "POST",
            "/api/proof/approval-queue/decide",
            body={"rule_id": r2["rule_id"], "decision": "reject", "review_note": "Too broad"},
            token=self.token,
        )
        self.assertEqual(st, 200)
        self.assertEqual(get_rule(self.project_dir, r2["rule_id"])["status"], "archived")

    def test_data_ownership_inspect_export_supersede_delete_and_index_sync(self) -> None:
        r_old = propose_rule(
            self.project_dir,
            when="when writing files",
            action_do="use temp file",
            because="verified in SIM-0001",
            source_refs=["SIM-0001"],
            home_dir=self.home_dir,
        )
        r_new = propose_rule(
            self.project_dir,
            when="when writing files on Windows",
            action_do="use atomic_write_text with retry",
            because="verified in SIM-0002",
            source_refs=["SIM-0002"],
            home_dir=self.home_dir,
        )
        g1 = add_gist(kind="principle", summary="Keep modules under 450 lines", concept_tags=["architecture"], home_dir=self.home_dir)
        t1 = add_conversation_turn(
            prompt="How to structure UI?", insight="Split backend and frontend", pareto_80_20="Keep <=3 files",
            project="sample_proj", home_dir=self.home_dir,
        )
        t2 = add_conversation_turn(
            prompt="Second turn", insight="Keep second turn", pareto_80_20="Verify non-destructive sibling retention",
            project="sample_proj", home_dir=self.home_dir,
        )

        st, _, raw = self._request("GET", "/api/proof/ownership?store=all", token=self.token)
        self.assertEqual(st, 200)
        inv = json.loads(raw.decode("utf-8"))
        self.assertEqual(inv["counts"]["local_rules"], 2)
        self.assertEqual(inv["counts"]["gists"], 1)
        self.assertEqual(inv["counts"]["conversations"], 2)

        st, hdrs, raw = self._request("GET", f"/api/proof/ownership/export?store=gists&id={g1['gist_id']}", token=self.token)
        self.assertEqual(st, 200)
        self.assertIn("attachment;", hdrs.get("content-disposition", ""))
        exp = json.loads(raw.decode("utf-8"))
        self.assertEqual(exp["schema"], OWNERSHIP_EXPORT_SCHEMA)
        self.assertEqual(exp["redaction_caveat"], REDACTION_CAVEAT)
        self.assertEqual(exp["record_count"], 1)

        st, _, raw = self._request(
            "POST",
            "/api/proof/ownership/supersede",
            body={"store": "local_rules", "id": r_old["rule_id"], "by_rule_id": r_new["rule_id"], "review_note": "Replaced"},
            token=self.token,
        )
        self.assertEqual(st, 200)
        self.assertTrue(json.loads(raw.decode("utf-8"))["index_synced"])
        self.assertEqual(get_rule(self.project_dir, r_old["rule_id"])["status"], "superseded")
        db_path = index_path_for(self.project_dir)
        self.assertTrue(db_path.is_file())
        with contextlib.closing(sqlite3.connect(db_path)) as conn:
            row = conn.execute("SELECT status FROM rules WHERE rule_id = ?", (r_old["rule_id"],)).fetchone()
            self.assertIsNotNone(row)
            self.assertEqual(row[0], "superseded")

        st, _, raw = self._request(
            "POST",
            "/api/proof/ownership/supersede",
            body={"store": "gists", "id": g1["gist_id"], "summary": "Keep modules strictly under 450 lines"},
            token=self.token,
        )
        self.assertEqual(st, 200)
        g_rev_id = json.loads(raw.decode("utf-8"))["record"]["gist_id"]
        self.assertEqual(get_gist(g_rev_id, home_dir=self.home_dir)["revises"], g1["gist_id"])

        st, _, raw = self._request(
            "POST", "/api/proof/ownership/delete",
            body={"store": "gists", "id": g_rev_id, "note": "User delete"},
            token=self.token,
        )
        self.assertEqual(st, 200)
        self.assertEqual(get_gist(g_rev_id, home_dir=self.home_dir)["status"], "archived")

        st, _, raw = self._request(
            "POST", "/api/proof/ownership/delete",
            body={"store": "conversations", "id": t1["turn_id"]},
            token=self.token,
        )
        self.assertEqual(st, 200)
        remaining_ids = [t["turn_id"] for t in load_conversations(project="sample_proj", home_dir=self.home_dir)]
        self.assertNotIn(t1["turn_id"], remaining_ids)
        self.assertIn(t2["turn_id"], remaining_ids)

    def test_csrf_and_session_token_enforced_on_proof_routes(self) -> None:
        st, _, _ = self._request("GET", "/api/proof/scorecard", token=None)
        self.assertEqual(st, 401)

        st, _, _ = self._request("POST", "/api/proof/approval-queue/decide", body={"rule_id": "RULE-0001", "decision": "approve"}, token=None)
        self.assertEqual(st, 403)

        st, _, _ = self._request(
            "POST",
            "/api/proof/ownership/delete",
            body={"store": "conversations", "id": "TURN-0001"},
            token=self.token,
            headers={"Sec-Fetch-Site": "cross-site"},
        )
        self.assertEqual(st, 403)

        st, _, _ = self._request(
            "POST",
            "/api/proof/ownership/delete",
            body={"store": "conversations", "id": "TURN-0001"},
            token=self.token,
            headers={"Origin": "http://evil.example"},
        )
        self.assertEqual(st, 403)


if __name__ == "__main__":
    unittest.main()
