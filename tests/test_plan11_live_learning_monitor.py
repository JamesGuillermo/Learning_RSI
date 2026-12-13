"""Tests for Side-Quest 11.4b-1: Honest Live LCOS Learning Monitor & Scorecard Parity."""

from __future__ import annotations

import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest

from crsi_kit.events import emit_event
from crsi_kit.gist_store import add_gist
from crsi_kit.live_learning_monitor import (
    CAUSALITY_DISCLAIMER,
    LIVE_LEARNING_MONITOR_SCHEMA,
    build_live_learning_monitor,
    export_live_learning_monitor_json,
    summarize_failure_signature_recurrence,
    summarize_first_try_and_trends,
)
from crsi_kit.proof_metrics import ROUNDING_DECIMALS
from crsi_kit.rule_store import approve_rule, propose_rule
from crsi_kit.scorecard_export import NOT_ASSESSABLE, NULL_TELEMETRY_CONTRACT, build_auditable_scorecard
from crsi_kit.sim_store import append_entry, init_ledger
from crsi_kit.ui_server import SESSION_COOKIE_NAME, create_server

REPO_ROOT = Path(__file__).resolve().parent.parent


def _req(host: str, port: int, method: str, path: str, headers: dict[str, str] | None = None) -> tuple[int, dict[str, str], bytes]:
    conn = http.client.HTTPConnection(host, port, timeout=5)
    try:
        conn.request(method, path, headers=headers or {})
        resp = conn.getresponse()
        body = resp.read()
        hdrs = {k.lower(): v for k, v in resp.getheaders()}
        return resp.status, hdrs, body
    finally:
        conn.close()


class TestLiveLearningMonitor(unittest.TestCase):
    def test_module_size_under_450_lines(self) -> None:
        mod_path = REPO_ROOT / "crsi_kit" / "live_learning_monitor.py"
        line_count = len(mod_path.read_text(encoding="utf-8").splitlines())
        self.assertLess(line_count, 450, f"live_learning_monitor.py must stay < 450 lines (got {line_count})")

    def test_hand_derived_first_try_and_trends_vector(self) -> None:
        entries = [
            {"id": "SIM-0001", "verdict": "Baseline", "problem_id": "INIT", "target": "app.py"},
            {"id": "SIM-0002", "verdict": "Rejected", "problem_id": "PROB_A", "target": "app.py", "observed_outcome": "exit 1"},
            {"id": "SIM-0003", "verdict": "Accepted", "problem_id": "PROB_A", "target": "app.py", "rationale": "retry fix"},
            {"id": "SIM-0004", "verdict": "Accepted", "problem_id": "PROB_B", "target": "docs/guide.md", "rationale": "update docs"},
            {"id": "SIM-0005", "verdict": "Accepted", "problem_id": "PROB_C_BUGFIX", "target": "app.py", "rationale": "fix crash on startup"},
            {"id": "SIM-0006", "verdict": "Accepted", "problem_id": "PROB_D", "target": "utils.py", "rationale": "add helper"},
            {"id": "SIM-0007", "verdict": "Rejected", "problem_id": "PROB_A", "target": "app.py", "observed_outcome": "regression"},
        ]
        ft, tr = summarize_first_try_and_trends(entries, window_size=3)

        # Decided runs (6): SIM-0002(R,ft=F), SIM-0003(A,ft=F because PROB_A failed prior),
        # SIM-0004(A,ft=T), SIM-0005(A,ft=T,post_hoc_fix=T), SIM-0006(A,ft=T), SIM-0007(R,ft=F)
        self.assertEqual(ft["overall"]["numerator"], 3)
        self.assertEqual(ft["overall"]["denominator"], 6)
        self.assertEqual(ft["overall"]["rate"], 0.5)
        self.assertEqual(ft["overall"]["display"], "3/6 (50.0%)")

        # Code-only decided runs (5, excluding SIM-0004 docs): ft=2 (SIM-0005, SIM-0006)
        self.assertEqual(ft["code_only"]["numerator"], 2)
        self.assertEqual(ft["code_only"]["denominator"], 5)
        self.assertEqual(ft["code_only"]["rate"], 0.4)

        # Early (first 3: SIM-0002,0003,0004) -> 1/3 (0.3333)
        # Recent (last 3: SIM-0005,0006,0007) -> 2/3 (0.6667)
        self.assertEqual(ft["early_vs_recent"]["early"]["numerator"], 1)
        self.assertEqual(ft["early_vs_recent"]["early"]["denominator"], 3)
        self.assertEqual(ft["early_vs_recent"]["recent"]["numerator"], 2)
        self.assertEqual(ft["early_vs_recent"]["recent"]["denominator"], 3)
        self.assertEqual(ft["early_vs_recent"]["recent_minus_early_delta"], round(round(2 / 3, ROUNDING_DECIMALS) - round(1 / 3, ROUNDING_DECIMALS), ROUNDING_DECIMALS))

        # Rolling window size 3 at last point (SIM-0005, SIM-0006, SIM-0007):
        # 2 first-try / 3 decided; 1 rejected / 3 decided; 1 post-hoc fix / 2 accepted
        last_ft = ft["rolling_series"][-1]
        self.assertEqual(last_ft["id"], "SIM-0007")
        self.assertEqual(last_ft["first_try_count"], 2)
        self.assertEqual(last_ft["decided_count"], 3)
        last_tr = tr["rolling_series"][-1]
        self.assertEqual(last_tr["rejected_count"], 1)
        self.assertEqual(last_tr["accepted_count"], 2)
        self.assertEqual(last_tr["post_hoc_fix_count"], 1)
        self.assertEqual(last_tr["rollback_rate"], round(1 / 3, ROUNDING_DECIMALS))
        self.assertEqual(last_tr["post_hoc_rework_rate"], 0.5)

    def test_failure_signature_recurrence_open_resolved_and_reopened(self) -> None:
        entries = [
            {"id": "SIM-0001", "verdict": "Rejected", "problem_id": "SIG_ONE", "observed_outcome": "fail 1"},
            {"id": "SIM-0002", "verdict": "Accepted", "problem_id": "SIG_ONE"},
            {"id": "SIM-0003", "verdict": "Rejected", "problem_id": "SIG_TWO", "observed_outcome": "fail 2"},
            {"id": "SIM-0004", "verdict": "Rejected", "problem_id": "SIG_TWO", "observed_outcome": "fail 2 again"},
            {"id": "SIM-0005", "verdict": "Accepted", "problem_id": "OTHER", "resolves_ids": ["SIM-0004"]},
            {"id": "SIM-0006", "verdict": "Rejected", "problem_id": "SIG_THREE", "observed_outcome": "fail 3"},
        ]
        rec = summarize_failure_signature_recurrence(entries)
        self.assertEqual(rec["distinct_signatures"], 3)
        self.assertEqual(rec["zero_recurrence_count"], 2)  # SIG_ONE, SIG_THREE
        self.assertEqual(rec["recurred_count"], 1)  # SIG_TWO
        self.assertEqual(rec["open_count"], 1)  # SIG_THREE
        self.assertEqual(rec["resolved_count"], 2)  # SIG_ONE, SIG_TWO
        self.assertEqual(rec["zero_recurrence"]["rate"], round(2 / 3, ROUNDING_DECIMALS))
        # Open comes first in deterministic sort
        self.assertEqual(rec["signatures"][0]["signature"], "SIG_THREE")
        self.assertEqual(rec["signatures"][0]["status"], "open")
        by_sig = {item["signature"]: item for item in rec["signatures"]}
        self.assertEqual(by_sig["SIG_TWO"]["recurrences_after_first"], 1)
        self.assertEqual(by_sig["SIG_TWO"]["resolved_by_id"], "SIM-0005")

    def test_empty_workspace_enforces_strict_null_contract(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "empty_proj"
            fake_home = Path(tmp) / "home"
            proj.mkdir()
            fake_home.mkdir()

            mon = build_live_learning_monitor(proj, home_dir=fake_home, generated_at="2026-12-13T00:00:00+00:00")
            self.assertEqual(mon["schema"], LIVE_LEARNING_MONITOR_SCHEMA)
            self.assertEqual(mon["evidence_tier"], "dev_signal")
            self.assertEqual(mon["null_telemetry_contract"], NULL_TELEMETRY_CONTRACT)
            self.assertIsNone(mon["first_try_acceptance"]["overall"]["rate"])
            self.assertIsNone(mon["failure_signature_recurrence"]["zero_recurrence"]["rate"])
            self.assertIsNone(mon["context_and_token_boundary"]["local_context_served"]["local_compaction_ratio_pct"])
            prov = mon["context_and_token_boundary"]["provider_telemetry"]
            self.assertIsNone(prov["actual_input_tokens"])
            self.assertIsNone(prov["actual_output_tokens"])
            self.assertIsNone(prov["actual_total_tokens"])
            self.assertIsNone(prov["actual_cost_usd"])
            self.assertEqual(prov["status"], NOT_ASSESSABLE)
            self.assertEqual(mon["memory_attribution"]["causality_claim"], CAUSALITY_DISCLAIMER)
            self.assertEqual(mon["memory_attribution"]["retrieval_events"]["status"], "not_collected")
            self.assertIsNone(mon["memory_attribution"]["retrieval_events"]["total_events"])
            self.assertFalse(mon["ext_plan12_hooks"]["mcp_events_attached"])
            self.assertFalse(mon["ext_plan12_hooks"]["local_llm_usage_attached"])

    def test_scorecard_parity_and_http_endpoints(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "parity_repo"
            fake_home = Path(tmp) / "home"
            proj.mkdir()
            fake_home.mkdir()
            ledger = proj / "sim_ledger.json"
            init_ledger(proj, project_name="parity_repo")

            base = {"model": "TestModel", "context": "unit fixture", "predicted_outcome": "pass"}
            append_entry(ledger, {**base, "problem_id": "TASK_1", "target": "app.py", "rationale": "first try failed", "verdict": "Rejected", "baseline_score": 1.0, "candidate_score": 0.0, "observed_outcome": "SyntaxError"})
            append_entry(ledger, {**base, "problem_id": "TASK_1", "target": "app.py", "rationale": "fixed syntax", "verdict": "Accepted", "baseline_score": 1.0, "candidate_score": 1.0, "observed_outcome": "all pass"})
            append_entry(ledger, {**base, "problem_id": "TASK_1_BUGFIX", "target": "app.py", "rationale": "fix crash regression", "verdict": "Accepted", "baseline_score": 1.0, "candidate_score": 1.0, "observed_outcome": "all pass"})
            append_entry(ledger, {**base, "problem_id": "DOCS_1", "target": "README.md", "rationale": "update readme", "verdict": "Accepted", "baseline_score": 1.0, "candidate_score": 1.0, "observed_outcome": "docs ok"})

            rule = propose_rule(proj, when="editing app.py", action_do="run unit tests", action_avoid="skip syntax check", because="TASK_1 failed", source_refs=["SIM-0001"])
            approve_rule(proj, rule["rule_id"], review_note="verified", promote_global=False, home_dir=fake_home)
            add_gist(kind="mental_model", summary="Verify syntax before committing.", concept_tags=["syntax"], source_mode="chat_distill", home_dir=fake_home)
            emit_event(proj, "read_diary", "status", "status loaded")
            emit_event(proj, "pre_check", "advise", "advise ok")

            mon = build_live_learning_monitor(proj, home_dir=fake_home, generated_at="2026-12-13T00:00:00+00:00")
            sc = build_auditable_scorecard(project_dir=proj, include_ledger=True, generated_at="2026-12-13T00:00:00+00:00")
            # Exact parity on every shared ledger metric with Proof & Governance scorecard_export.py
            self.assertEqual(mon["aligned_ledger_metrics"], sc["ledger_summary"])
            self.assertEqual(mon["memory_attribution"]["rules"]["project_active"], 1)
            self.assertEqual(mon["memory_attribution"]["gists_active"], 1)
            self.assertEqual(mon["memory_attribution"]["retrieval_events"]["status_or_brief_events"], 1)
            self.assertEqual(mon["memory_attribution"]["retrieval_events"]["pre_check_or_advise_events"], 1)

            # Privacy: exported JSON never contains absolute temp directory path
            exported_text = export_live_learning_monitor_json(mon)
            self.assertNotIn(str(proj), exported_text)
            self.assertNotIn(str(fake_home), exported_text)

            server = create_server(proj, port=0, home_dir=fake_home, probe=False, poll_interval=0.05)
            thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
            thread.start()
            host, port = str(server.server_address[0]), int(server.server_address[1])
            try:
                for route in ("/api/dashboard/learning-monitor", "/api/export/learning-monitor.json"):
                    code, _, _ = _req(host, port, "GET", route)
                    self.assertEqual(code, 401, route)

                auth_hdrs = {
                    "Cookie": f"{SESSION_COOKIE_NAME}={server.cookie_token}",
                    "Origin": f"http://127.0.0.1:{port}",
                    "Sec-Fetch-Site": "same-origin",
                    "X-CRSI-Token": server.session_token,
                }
                c_dash, _, b_dash = _req(host, port, "GET", "/api/dashboard", headers=auth_hdrs)
                self.assertEqual(c_dash, 200)
                dash = json.loads(b_dash.decode("utf-8"))
                self.assertEqual(dash["live_learning_monitor"]["schema"], LIVE_LEARNING_MONITOR_SCHEMA)
                self.assertEqual(dash["live_learning_monitor"]["aligned_ledger_metrics"], sc["ledger_summary"])

                c_mon, _, b_mon = _req(host, port, "GET", "/api/dashboard/learning-monitor", headers=auth_hdrs)
                self.assertEqual(c_mon, 200)
                mon_http = json.loads(b_mon.decode("utf-8"))
                self.assertEqual(mon_http["aligned_ledger_metrics"], sc["ledger_summary"])
                self.assertIsNone(mon_http["context_and_token_boundary"]["provider_telemetry"]["actual_total_tokens"])

                c_exp, h_exp, b_exp = _req(host, port, "GET", "/api/export/learning-monitor.json", headers=auth_hdrs)
                self.assertEqual(c_exp, 200)
                self.assertIn("crsi_live_learning_monitor.json", h_exp.get("content-disposition", ""))
                self.assertEqual(json.loads(b_exp.decode("utf-8"))["schema"], LIVE_LEARNING_MONITOR_SCHEMA)
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=3)


if __name__ == "__main__":
    unittest.main()
