"""v0.9.2 Phase 2: Executive Dashboard endpoints, SVG rendering, exports, ML default, and security tests."""

from __future__ import annotations

import http.client
import json
from pathlib import Path
import re
import subprocess
import tempfile
import threading
import unittest
from urllib.parse import urlencode
import zipfile

try:
    from tests._test_isolation import IsolatedCRSITestCase
except ImportError:
    from _test_isolation import IsolatedCRSITestCase

from crsi_kit.gist_store import add_gist
from crsi_kit.init_project import bootstrap_project
from crsi_kit.rule_store import approve_rule, propose_rule
from crsi_kit.sim_store import append_entry
from crsi_kit.ui_dashboard import EXEC_DASHBOARD_JS_PLACEHOLDER, LIVE_MONITOR_JS_PLACEHOLDER
from crsi_kit.ui_server import SESSION_COOKIE_NAME, _load_index_html, create_server


def _req(
    host: str,
    port: int,
    method: str,
    path: str,
    *,
    headers: dict[str, str] | None = None,
    body: bytes = b"",
    override_host: str | None = None,
) -> tuple[int, dict[str, str], bytes]:
    conn = http.client.HTTPConnection(host, port, timeout=10)
    try:
        hdrs = dict(headers or {})
        skip_host = override_host is not None
        if override_host is not None:
            hdrs["Host"] = override_host
        conn.putrequest(method, path, skip_host=skip_host)
        if method == "POST" and "Content-Length" not in {k.title(): v for k, v in hdrs.items()}:
            hdrs["Content-Length"] = str(len(body))
        for k, v in hdrs.items():
            conn.putheader(k, v)
        conn.endheaders(body if body else None)
        resp = conn.getresponse()
        return resp.status, {k.lower(): v for k, v in resp.getheaders()}, resp.read()
    finally:
        conn.close()


class TestV092ExecutiveUI(IsolatedCRSITestCase):
    def _build_fixture(self, tmp: str):
        root = Path(tmp)
        proj = root / "ExecStudioApp"
        fake_home = root / "home"
        proj.mkdir()
        fake_home.mkdir()
        (proj / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
        bootstrap_project(proj, project_name="ExecStudioApp", ide="minimal", home_dir=fake_home)

        # Replace scaffolded eval.py with a fast deterministic --fast-only --card script
        (proj / "eval_suite" / "eval.py").write_text(
            "import sys\n"
            "if '--card' in sys.argv:\n"
            "    print('VERDICT: PASS (3/3 checks, score=1.000)')\n"
            "    print('Mode: fast-only')\n"
            "    print('Checks: py_compile=OK, module_size_ratchet=OK, hygiene=OK')\n"
            "    print('Blocking: none')\n"
            "    print('Failures: none')\n"
            "else:\n"
            "    print('{\"score\": 1.0, \"passed\": 3, \"total\": 3}')\n",
            encoding="utf-8",
        )

        ledger = proj / "sim_ledger.json"
        e1 = append_entry(
            ledger,
            {
                "problem_id": "CORE_FEATURE",
                "model": "ModelAlpha",
                "context": "core code edit",
                "target": "crsi_kit/core.py",
                "rationale": "Implement clean core feature",
                "predicted_outcome": "Pass",
                "observed_outcome": "Passed 5/5",
                "baseline_score": 0.8,
                "candidate_score": 1.0,
                "verdict": "Accepted",
            },
        )
        append_entry(
            ledger,
            {
                "problem_id": "CORE_REGRESSION",
                "model": "ModelBeta",
                "context": "code edit regression",
                "target": "crsi_kit/core.py",
                "rationale": "Refactor loop prematurely",
                "predicted_outcome": "Pass",
                "observed_outcome": "Failed unit test",
                "baseline_score": 1.0,
                "candidate_score": 0.5,
                "verdict": "Rejected",
            },
        )
        append_entry(
            ledger,
            {
                "problem_id": "CORE_REGRESSION",
                "model": "ModelBeta",
                "context": "repeat rejection",
                "target": "crsi_kit/core.py",
                "rationale": "Retry same refactor",
                "predicted_outcome": "Pass",
                "observed_outcome": "Failed again",
                "baseline_score": 1.0,
                "candidate_score": 0.5,
                "verdict": "Rejected",
            },
        )
        append_entry(
            ledger,
            {
                "problem_id": "DOCS_UPDATE",
                "model": "ModelAlpha",
                "context": "docs update",
                "target": "docs/GUIDE.md",
                "rationale": "Update guide examples",
                "predicted_outcome": "Pass",
                "observed_outcome": "Passed 5/5",
                "baseline_score": 1.0,
                "candidate_score": 1.0,
                "verdict": "Accepted",
            },
        )

        proposed = propose_rule(
            proj,
            when="editing core.py",
            action_do="run unit tests before merge",
            action_avoid="skipping regression checks",
            because="caught repeat regression",
            source_refs=[e1["id"]],
            stack_tags=["python"],
        )
        approve_rule(proj, proposed["rule_id"], review_note="verified")

        add_gist(
            kind="mental_model",
            summary="Separate code acceptance rate from docs edits so KPIs stay honest.",
            concept_tags=["metrics", "executive_ui"],
            open_question="Should Phase 3 target <= 60s eval runtime on Windows?",
            epistemic_status="grounded_note",
            home_dir=fake_home,
        )

        server = create_server(proj, port=0, home_dir=fake_home, probe=False, poll_interval=0.05)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        return proj, fake_home, server, thread

    def _stop(self, server, thread) -> None:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
        self.assertFalse(thread.is_alive())

    def test_executive_dashboard_endpoints_exports_and_security_guards(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _proj, _home, server, thread = self._build_fixture(tmp)
            host, port = str(server.server_address[0]), int(server.server_port)
            try:
                # 1. Unauthenticated access to all new GET routes -> 401
                for route in (
                    "/api/dashboard",
                    "/api/export/metrics.csv",
                    "/api/export/gists.csv",
                    "/api/export/gists.md",
                ):
                    code, _hdrs, _body = _req(host, port, "GET", route)
                    self.assertEqual(code, 401, route)

                # 2. Cookie-only / missing-token / bad-Host POST /api/actions/health-card -> 403
                cookie_only = {
                    "Cookie": f"{SESSION_COOKIE_NAME}={server.cookie_token}",
                    "Origin": f"http://127.0.0.1:{port}",
                    "Sec-Fetch-Site": "same-origin",
                }
                c_none, _, _ = _req(host, port, "POST", "/api/actions/health-card")
                c_cookie, _, _ = _req(host, port, "POST", "/api/actions/health-card", headers=cookie_only)
                c_host, _, _ = _req(
                    host,
                    port,
                    "POST",
                    "/api/actions/health-card",
                    headers={**cookie_only, "X-CRSI-Token": server.session_token},
                    override_host=f"evil.com:{port}",
                )
                self.assertEqual(c_none, 403)
                self.assertEqual(c_cookie, 403)
                self.assertEqual(c_host, 403)

                # 3. Authenticated GET /api/dashboard returns KPIs, charts, story_rows, rules, gists, derived card
                auth_hdrs = {**cookie_only, "X-CRSI-Token": server.session_token}
                code, _hdrs, body = _req(host, port, "GET", "/api/dashboard", headers=auth_hdrs)
                self.assertEqual(code, 200)
                dash = json.loads(body.decode("utf-8"))
                self.assertEqual(dash["health_card"]["source"], "derived")
                self.assertEqual(len(dash["health_card"]["lines"]), 5)

                s = dash["summary"]
                self.assertEqual(s["code_runs"], 3)
                self.assertEqual(s["code_accepted"], 1)
                self.assertEqual(s["docs_runs"], 1)
                self.assertEqual(s["docs_accepted"], 1)
                self.assertEqual(s["repeat_rejection_count"], 1)
                self.assertEqual(s["current_score"], 1.0)
                self.assertGreater(s["ledger_tokens_est"], 0)

                charts = dash["charts"]
                self.assertEqual(len(charts["score_progression"]), 4)
                self.assertEqual(charts["verdict_counts"]["accepted"], 2)
                self.assertEqual(charts["verdict_counts"]["rejected"], 2)
                self.assertEqual(len(charts["token_savings"]), 4)
                self.assertTrue(any(c["category"] == "docs" and c["total"] == 1 for c in charts["category_breakdown"]))

                self.assertEqual(len(dash["story_rows"]), 4)
                self.assertEqual(len(dash["rules"]), 1)
                self.assertEqual(dash["rules"][0]["status"], "active")
                self.assertEqual(len(dash["gists"]), 1)
                self.assertIn("Phase 3", dash["gists"][0]["open_question"])

                # 4. POST /api/actions/health-card runs --fast-only --card and caches result
                c_hc, _h_hc, b_hc = _req(host, port, "POST", "/api/actions/health-card", headers=auth_hdrs)
                self.assertEqual(c_hc, 200)
                hc = json.loads(b_hc.decode("utf-8"))
                self.assertTrue(hc["ok"])
                self.assertEqual(hc["source"], "eval_fast_card")
                self.assertEqual(hc["verdict"], "PASS")
                self.assertEqual(len(hc["lines"]), 5)

                c_dash2, _, b_dash2 = _req(host, port, "GET", "/api/dashboard", headers=auth_hdrs)
                self.assertEqual(c_dash2, 200)
                self.assertEqual(json.loads(b_dash2.decode("utf-8"))["health_card"]["source"], "eval_fast_card")

                # 5. Export endpoints return CSV and Markdown attachments
                c_mc, h_mc, b_mc = _req(host, port, "GET", "/api/export/metrics.csv", headers=auth_hdrs)
                self.assertEqual(c_mc, 200)
                self.assertIn("text/csv", h_mc.get("content-type", ""))
                self.assertIn("crsi_metrics.csv", h_mc.get("content-disposition", ""))
                self.assertIn("change_category", b_mc.decode("utf-8"))
                self.assertIn("DOCS_UPDATE", b_mc.decode("utf-8"))

                c_gc, h_gc, b_gc = _req(host, port, "GET", "/api/export/gists.csv", headers=auth_hdrs)
                self.assertEqual(c_gc, 200)
                self.assertIn("crsi_gists.csv", h_gc.get("content-disposition", ""))
                self.assertIn("open_question", b_gc.decode("utf-8"))

                c_gm, h_gm, b_gm = _req(host, port, "GET", "/api/export/gists.md", headers=auth_hdrs)
                self.assertEqual(c_gm, 200)
                self.assertIn("CRSI_GIST_REPLAY.md", h_gm.get("content-disposition", ""))
                self.assertIn("CRSI Conversation & Idea Replay Log", b_gm.decode("utf-8"))

                # 6. /api/advise defaults use_ml=False unless explicitly toggled on
                qs_default = urlencode({"target": "crsi_kit/core.py", "rationale": "Refactor loop", "local_only": "1"})
                c_adv, _, b_adv = _req(host, port, "GET", f"/api/advise?{qs_default}", headers=auth_hdrs)
                self.assertEqual(c_adv, 200)
                adv_default = json.loads(b_adv.decode("utf-8"))
                self.assertFalse((adv_default.get("ml_signal") or {}).get("used", False))
            finally:
                self._stop(server, thread)

    def test_frontend_executive_tab_offline_svg_js_syntax_and_wheel_bundle(self) -> None:
        rendered = _load_index_html("exec-test-token").decode("utf-8")
        self.assertNotIn(EXEC_DASHBOARD_JS_PLACEHOLDER, rendered)
        self.assertNotIn(LIVE_MONITOR_JS_PLACEHOLDER, rendered)
        self.assertNotIn("Context Tokens Saved", rendered)
        for marker in (
            "Executive Dashboard",
            "Pipeline (Classic)",
            "Workspace Health Card",
            "evidence_tier: dev_signal",
            "First-Try Acceptance",
            "Provider Tokens / USD: null (not_assessable)",
            "1-Line Story Table",
            "Conversation &amp; Gist Replay",
            "risk-use-ml",
            "renderLiveLearningMonitor",
            "renderSvgFirstTryTrendChart",
        ):
            self.assertIn(marker, rendered)

        # Zero external CDNs
        self.assertNotRegex(rendered, r"<script[^>]+src=[\"']https?://")
        self.assertNotRegex(rendered, r"<link[^>]+href=[\"']https?://")

        # Validate combined inline JS with node --check
        scripts = re.findall(r"<script>(.*?)</script>", rendered, flags=re.DOTALL)
        self.assertTrue(scripts)
        with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as tf:
            tf.write("\n".join(scripts))
            tmp_js = Path(tf.name)
        try:
            proc = subprocess.run(["node", "--check", str(tmp_js)], capture_output=True, text=True, timeout=10)
            self.assertEqual(proc.returncode, 0, proc.stderr)
        finally:
            tmp_js.unlink(missing_ok=True)

        # Verify wheel bundles ui_dashboard.py and executive_dashboard.js
        import _crsi_build

        with tempfile.TemporaryDirectory() as tmp:
            whl_name = _crsi_build.build_wheel(tmp)
            with zipfile.ZipFile(Path(tmp) / whl_name, "r") as zf:
                names = set(zf.namelist())
                self.assertIn("crsi_kit/ui_dashboard.py", names)
                self.assertIn("crsi_kit/ui_assets/executive_dashboard.js", names)
                self.assertIn("crsi_kit/ui_assets/live_monitor_ui.js", names)


if __name__ == "__main__":
    unittest.main()
