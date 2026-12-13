"""Plan 11 Phase 11.2b tests: Offline Proof UI Frontend Tab contract, CSP/XSS hygiene, and wheel bundling."""
from __future__ import annotations

import http.client
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading
import unittest
import zipfile

import _crsi_build
from crsi_kit.sim_store import init_ledger
from crsi_kit.ui_dashboard import inject_dashboard_assets
from crsi_kit.ui_proof import PROOF_UI_JS_PLACEHOLDER
from crsi_kit.ui_server import create_server

REPO_ROOT = Path(__file__).resolve().parent.parent
UI_ASSETS_DIR = REPO_ROOT / "crsi_kit" / "ui_assets"
PROOF_JS_PATH = UI_ASSETS_DIR / "proof_ui.js"
INDEX_HTML_PATH = UI_ASSETS_DIR / "index.html"


class TestPlan11ProofUiFrontend(unittest.TestCase):
    def test_proof_ui_js_exists_and_under_450_lines(self) -> None:
        self.assertTrue(PROOF_JS_PATH.is_file(), "crsi_kit/ui_assets/proof_ui.js must exist")
        lines = PROOF_JS_PATH.read_text(encoding="utf-8").splitlines()
        self.assertGreater(len(lines), 100)
        self.assertLess(len(lines), 450, f"proof_ui.js must stay <450 lines, got {len(lines)}")

    def test_index_html_contains_placeholder_and_accessible_tab_markup(self) -> None:
        raw_html = INDEX_HTML_PATH.read_text(encoding="utf-8")
        self.assertIn(PROOF_UI_JS_PLACEHOLDER, raw_html)
        self.assertIn('id="tab-btn-proof"', raw_html)
        self.assertIn('role="tab"', raw_html)
        self.assertIn('aria-controls="tab-pane-proof"', raw_html)
        self.assertIn('id="tab-pane-proof"', raw_html)
        self.assertIn('role="tabpanel"', raw_html)
        self.assertIn('aria-labelledby="tab-btn-proof"', raw_html)
        for panel_id in (
            "proof-scorecard-panel",
            "proof-approval-panel",
            "proof-ownership-panel",
            "proof-own-caveat",
            "proof-own-inspect-pre",
        ):
            self.assertIn(f'id="{panel_id}"', raw_html)

        injected = inject_dashboard_assets(raw_html, UI_ASSETS_DIR)
        self.assertNotIn(PROOF_UI_JS_PLACEHOLDER, injected)
        self.assertIn("wireProofUiEvents();", injected)

    def test_live_server_serves_injected_proof_ui_with_strict_csp(self) -> None:
        orig_env = {
            "CRSI_HOME": os.environ.get("CRSI_HOME"),
            "CRSI_CONTROLLER_DIR": os.environ.get("CRSI_CONTROLLER_DIR"),
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "proj"
            home = Path(tmp) / "home"
            ctrl = Path(tmp) / "ctrl"
            root.mkdir()
            home.mkdir()
            ctrl.mkdir()
            os.environ["CRSI_HOME"] = str(home)
            os.environ["CRSI_CONTROLLER_DIR"] = str(ctrl)
            try:
                init_ledger(root, project_name="proof_fe_proj", stacks=["python"])
                server = create_server(project_dir=root, port=0, home_dir=home, probe=False, poll_interval=0.2)
                t = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
                t.start()
                try:
                    host, port = server.server_address
                    conn = http.client.HTTPConnection(host, port, timeout=5)
                    conn.request("GET", f"/?token={server.session_token}")
                    boot_resp = conn.getresponse()
                    boot_resp.read()
                    self.assertEqual(boot_resp.status, 303)
                    raw_cookie = boot_resp.getheader("Set-Cookie") or ""
                    cookie_pair = raw_cookie.split(";", 1)[0]
                    self.assertTrue(cookie_pair, "Bootstrap redirect must set session cookie")

                    conn.request("GET", "/", headers={"Cookie": cookie_pair})
                    resp = conn.getresponse()
                    body = resp.read().decode("utf-8")
                    csp = resp.getheader("Content-Security-Policy") or ""
                    conn.close()
                finally:
                    server.shutdown()
                    server.server_close()
                    t.join(timeout=2.0)
            finally:
                for key, val in orig_env.items():
                    if val is None:
                        os.environ.pop(key, None)
                    else:
                        os.environ[key] = val

        self.assertEqual(resp.status, 200)
        self.assertIn("default-src 'self'", csp)
        self.assertNotIn(PROOF_UI_JS_PLACEHOLDER, body)
        self.assertIn('id="tab-btn-proof"', body)
        self.assertIn('id="tab-pane-proof"', body)
        self.assertIn("function renderProofScorecard", body)
        self.assertIn("function renderApprovalQueue", body)
        self.assertIn("function renderOwnershipInventory", body)

    def test_zero_cdn_csp_and_xss_hygiene(self) -> None:
        js_text = PROOF_JS_PATH.read_text(encoding="utf-8")
        html_text = INDEX_HTML_PATH.read_text(encoding="utf-8")

        # Zero external URLs / CDNs in proof_ui.js and index.html
        self.assertIsNone(re.search(r"https?://", js_text), "proof_ui.js must not reference external URLs")
        self.assertNotIn("//cdn", js_text.lower())
        self.assertNotIn("<script src=", html_text.lower())
        self.assertNotIn('<link rel="stylesheet"', html_text.lower())

        # Zero inline event handlers or eval in proof_ui.js / proof tab markup
        self.assertIsNone(re.search(r"\bon(?:click|error|load|change|input)\s*=", js_text, re.IGNORECASE))
        self.assertIsNone(re.search(r"\beval\s*\(|new\s+Function\s*\(", js_text))

        # Safe escaping and textContent usage for inspector & redaction caveat
        self.assertIn("escHtml(", js_text)
        self.assertIn("pre.textContent =", js_text)
        self.assertIn("caveatEl.textContent =", js_text)

    def test_csrf_token_same_origin_and_api_routes(self) -> None:
        js_text = PROOF_JS_PATH.read_text(encoding="utf-8")
        self.assertIn('"X-CRSI-Token": window.__CRSI_TOKEN__', js_text)
        self.assertIn('credentials: "same-origin"', js_text)
        for route in (
            "/api/proof/scorecard",
            "/api/proof/scorecard.json",
            "/api/proof/scorecard.csv",
            "/api/proof/scorecard.md",
            "/api/proof/approval-queue",
            "/api/proof/approval-queue/decide",
            "/api/proof/ownership",
            "/api/proof/ownership/export",
            "/api/proof/ownership/supersede",
            "/api/proof/ownership/delete",
        ):
            self.assertIn(route, js_text, f"Missing expected Proof UI API route: {route}")

    def test_strict_null_not_assessable_and_governance_contracts(self) -> None:
        js_text = PROOF_JS_PATH.read_text(encoding="utf-8")
        # Strict null / not_assessable rendering
        self.assertIn("function fmtNullable", js_text)
        self.assertIn('data-null-state="not_assessable"', js_text)
        self.assertIn("null / not_assessable", js_text)
        self.assertIn("anti_survivorship", js_text)
        self.assertIn("inferential_stats_suppressed", js_text)

        # Firewall gates & advisory candidate tags
        for token in (
            "secret_scrubbed",
            "verifiable_provenance",
            "explicit_approval",
            "[UNVERIFIED CANDIDATE]",
            "pre_approval_ready",
            "coala_type",
            "redaction_caveat",
            "IS_OFFLINE_STATIC",
        ):
            self.assertIn(token, js_text, f"Missing required governance/UI token: {token}")

    def test_wheel_packaging_includes_ui_js_assets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            whl_name = _crsi_build.build_wheel(tmp)
            whl_path = Path(tmp) / whl_name
            self.assertTrue(whl_path.is_file())
            with zipfile.ZipFile(whl_path, "r") as zf:
                names = set(zf.namelist())
        self.assertIn("crsi_kit/ui_assets/proof_ui.js", names)
        self.assertIn("crsi_kit/ui_assets/index.html", names)

    def test_optional_node_js_syntax_check(self) -> None:
        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("node not installed in environment")
        proc = subprocess.run(
            [node_bin, "--check", str(PROOF_JS_PATH)],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, f"node --check failed:\n{proc.stderr}")


if __name__ == "__main__":
    unittest.main()
