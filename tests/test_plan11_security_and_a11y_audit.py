"""Plan 11, Phase 11.3: Localhost Security & Accessibility Audit verification suite.

Non-duplicative audit locking:
1. Strict 127.0.0.1 loopback-only bind & token entropy invariants.
2. Live HTTP auth, CSRF (Host/Origin/Fetch-Metadata), body-limit, path-traversal,
   and security/export headers across all Phase 11.2a Proof GET/POST routes.
3. Static & dynamic Proof-tab accessibility (tablist/tabpanel ARIA, labeled inputs/selects,
   keyboard focusability, exact WCAG 2.1 AA contrast on light/dark + alpha-composited pills,
   zero-CDN hygiene, offline static behavior, and portable JS syntax check).
"""

from __future__ import annotations

from html.parser import HTMLParser
import http.client
import json
from pathlib import Path
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import unittest

try:
    from tests._test_isolation import IsolatedCRSITestCase
except ImportError:
    from _test_isolation import IsolatedCRSITestCase

from crsi_kit.init_project import bootstrap_project
from crsi_kit.rule_store import propose_rule
from crsi_kit.sim_store import append_entry
from crsi_kit.ui_dashboard import inject_dashboard_assets
from crsi_kit.ui_server import (
    DEFAULT_HOST,
    SESSION_COOKIE_NAME,
    UI_ASSETS_DIR,
    CRSIStudioServer,
    create_server,
)


def _http_req(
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
        req_headers = dict(headers or {})
        skip_host = override_host is not None
        if override_host is not None:
            req_headers["Host"] = override_host
        conn.putrequest(method, path, skip_host=skip_host)
        if method == "POST" and "Content-Length" not in {k.title(): v for k, v in req_headers.items()}:
            req_headers["Content-Length"] = str(len(body))
        for k, v in req_headers.items():
            conn.putheader(k, v)
        conn.endheaders(body if body else None)
        resp = conn.getresponse()
        return resp.status, {k.lower(): v for k, v in resp.getheaders()}, resp.read()
    finally:
        conn.close()


def _raw_http_status(host: str, port: int, raw_request: bytes) -> int:
    with socket.create_connection((host, port), timeout=5) as sock:
        sock.sendall(raw_request)
        chunks: list[bytes] = []
        while True:
            data = sock.recv(4096)
            if not data:
                break
            chunks.append(data)
            if b"\r\n\r\n" in b"".join(chunks):
                break
    head = b"".join(chunks).split(b"\r\n", 1)[0].decode("ascii", errors="replace")
    return int(head.split()[1])


def parse_css_vars(css_text: str, selector: str) -> dict[str, str]:
    pattern = re.escape(selector) + r"\s*\{(.*?)\}"
    match = re.search(pattern, css_text, flags=re.DOTALL)
    if not match:
        raise AssertionError(f"CSS selector block not found: {selector}")
    return {
        k.strip(): v.strip()
        for k, v in re.findall(r"(--[a-zA-Z0-9_-]+)\s*:\s*([^;]+);", match.group(1))
    }


def _hex_to_rgb(val: str) -> tuple[float, float, float]:
    h = val.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return (float(int(h[0:2], 16)), float(int(h[2:4], 16)), float(int(h[4:6], 16)))


def _parse_rgba(val: str) -> tuple[float, float, float, float]:
    m = re.match(r"rgba\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*([0-9.]+)\s*\)", val.strip())
    if not m:
        raise ValueError(f"Unsupported rgba value: {val!r}")
    return (float(m.group(1)), float(m.group(2)), float(m.group(3)), float(m.group(4)))


def _blend_rgba(fg_rgba: tuple[float, float, float, float], bg_rgb: tuple[float, float, float]) -> tuple[float, float, float]:
    r, g, b, a = fg_rgba
    br, bg, bb = bg_rgb
    return (r * a + br * (1.0 - a), g * a + bg * (1.0 - a), b * a + bb * (1.0 - a))


def _relative_luminance(rgb: tuple[float, float, float]) -> float:
    def _chan(c: float) -> float:
        s = c / 255.0
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = rgb
    return 0.2126 * _chan(r) + 0.7152 * _chan(g) + 0.0722 * _chan(b)


def wcag_contrast_ratio(fg_rgb: tuple[float, float, float], bg_rgb: tuple[float, float, float]) -> float:
    l1, l2 = _relative_luminance(fg_rgb), _relative_luminance(bg_rgb)
    if l1 < l2:
        l1, l2 = l2, l1
    return (l1 + 0.05) / (l2 + 0.05)


class _A11yDOMParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tabs: list[dict[str, str]] = []
        self.tabpanels: dict[str, dict[str, str]] = {}
        self.inputs: list[tuple[dict[str, str], bool]] = []
        self.selects: list[dict[str, str]] = []
        self.labels_for: set[str] = set()
        self.by_id: dict[str, dict[str, str]] = {}
        self._label_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        el_id = attr_map.get("id", "")
        if el_id:
            self.by_id[el_id] = attr_map
        if tag == "label":
            self._label_depth += 1
            if attr_map.get("for"):
                self.labels_for.add(attr_map["for"])
        if attr_map.get("role") == "tab":
            self.tabs.append(attr_map)
        if attr_map.get("role") == "tabpanel" and el_id:
            self.tabpanels[el_id] = attr_map
        if tag == "input":
            self.inputs.append((attr_map, self._label_depth > 0))
        if tag == "select":
            self.selects.append(attr_map)

    def handle_endtag(self, tag: str) -> None:
        if tag == "label" and self._label_depth > 0:
            self._label_depth -= 1


class TestPlan11SecurityAndA11yAudit(IsolatedCRSITestCase):
    def _make_proof_server(self, tmp: str) -> tuple[Path, Path, CRSIStudioServer, threading.Thread, str]:
        root = Path(tmp)
        proj = root / "AuditProofApp"
        fake_home = root / "home"
        proj.mkdir()
        (proj / "app.py").write_text("X = 1\n", encoding="utf-8")
        bootstrap_project(proj, project_name="AuditProofApp", ide="minimal", home_dir=fake_home)
        sim_id = append_entry(
            proj / "sim_ledger.json",
            {
                "problem_id": "AUDIT_RULE_SEED",
                "stack_tags": ["python"],
                "model": "AuditModel",
                "context": "security audit seed",
                "target": "app.py",
                "rationale": "Use explicit loopback bind",
                "predicted_outcome": "Only localhost binds",
                "observed_outcome": "Verified loopback bind",
                "baseline_score": 1.0,
                "candidate_score": 1.0,
                "verdict": "Accepted",
            },
        )["id"]
        rule = propose_rule(
            proj,
            when="starting local studio server",
            action_do="bind strictly to 127.0.0.1",
            action_avoid="binding to 0.0.0.0",
            because="prevent LAN exposure",
            source_refs=[sim_id],
            home_dir=fake_home,
        )
        server = create_server(proj, port=0, home_dir=fake_home, probe=False, poll_interval=0.05)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        return proj, fake_home, server, thread, rule["rule_id"]

    def _stop_server(self, server: CRSIStudioServer, thread: threading.Thread) -> None:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
        self.assertFalse(thread.is_alive())

    def test_strict_loopback_bind_and_session_token_entropy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "LoopbackProj"
            proj.mkdir()
            for forbidden_host in ("0.0.0.0", "::", "", "localhost", "192.168.1.50"):
                with self.assertRaises(ValueError, msg=f"Must reject host={forbidden_host!r}"):
                    CRSIStudioServer((forbidden_host, 0), project_dir=proj, probe=False)

            server = create_server(proj, port=0, home_dir=Path(tmp) / "home", probe=False)
            try:
                self.assertEqual(server.server_address[0], DEFAULT_HOST)
                self.assertEqual(server.server_address[0], "127.0.0.1")
                self.assertGreaterEqual(len(server.session_token), 32)
                self.assertGreaterEqual(len(server.cookie_token), 32)
                self.assertNotEqual(server.session_token, server.cookie_token)
            finally:
                server.server_close()

    def test_proof_endpoints_auth_csrf_headers_and_export_security(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _proj, _home, server, thread, rule_id = self._make_proof_server(tmp)
            host, port = str(server.server_address[0]), int(server.server_port)
            try:
                proof_get_routes = (
                    "/api/proof/scorecard",
                    "/api/proof/scorecard.json",
                    "/api/proof/scorecard.csv",
                    "/api/proof/scorecard.md",
                    "/api/proof/approval-queue",
                    "/api/proof/ownership?store=all",
                    "/api/proof/ownership/export?store=all",
                )
                proof_post_routes = (
                    ("/api/proof/approval-queue/decide", json.dumps({"rule_id": rule_id, "decision": "reject"}).encode()),
                    ("/api/proof/ownership/supersede", json.dumps({"store": "local_rules", "id": rule_id}).encode()),
                    ("/api/proof/ownership/delete", json.dumps({"store": "local_rules", "id": rule_id}).encode()),
                )

                # 1. Unauthenticated & query-token attempts rejected on all Proof GET routes
                for route in proof_get_routes:
                    sep = "&" if "?" in route else "?"
                    c_unauth, h_unauth, _ = _http_req(host, port, "GET", route)
                    c_qtok, _, _ = _http_req(host, port, "GET", f"{route}{sep}token={server.session_token}")
                    self.assertEqual(c_unauth, 401, f"unauth GET {route}")
                    self.assertEqual(c_qtok, 401, f"query-token GET {route}")
                    self.assertNotIn("access-control-allow-origin", h_unauth)

                valid_auth = {
                    "Cookie": f"{SESSION_COOKIE_NAME}={server.cookie_token}",
                    "X-CRSI-Token": server.session_token,
                    "Origin": f"http://127.0.0.1:{port}",
                    "Sec-Fetch-Site": "same-origin",
                    "Content-Type": "application/json",
                }
                cookie_only_post = {
                    "Cookie": f"{SESSION_COOKIE_NAME}={server.cookie_token}",
                    "Origin": f"http://127.0.0.1:{port}",
                    "Sec-Fetch-Site": "same-origin",
                    "Content-Type": "application/json",
                }

                # 2. Cookie-only POST rejected with 403 on all Proof POST routes (no mutation)
                for route, payload in proof_post_routes:
                    c_none, _, _ = _http_req(host, port, "POST", route, body=payload)
                    c_cookie, _, _ = _http_req(host, port, "POST", route, headers=cookie_only_post, body=payload)
                    self.assertEqual(c_none, 403, f"unauth POST {route}")
                    self.assertEqual(c_cookie, 403, f"cookie-only POST {route}")

                # 3. Host (DNS rebinding), Origin, and Fetch-Metadata CSRF checks across Proof GET & POST
                for bad_host in (f"evil.com:{port}", f"127.0.0.1.evil.com:{port}", f"0.0.0.0:{port}", "127.0.0.1:1"):
                    c_g, _, _ = _http_req(host, port, "GET", "/api/proof/scorecard", headers=valid_auth, override_host=bad_host)
                    c_p, _, _ = _http_req(
                        host, port, "POST", "/api/proof/approval-queue/decide",
                        headers=valid_auth, body=proof_post_routes[0][1], override_host=bad_host,
                    )
                    self.assertEqual(c_g, 403, f"GET bad Host {bad_host}")
                    self.assertEqual(c_p, 403, f"POST bad Host {bad_host}")

                for bad_origin in ("http://evil.com", "null", f"https://127.0.0.1:{port}", "http://127.0.0.1:3000"):
                    c_g, _, _ = _http_req(host, port, "GET", "/api/proof/ownership", headers={**valid_auth, "Origin": bad_origin})
                    c_p, _, _ = _http_req(
                        host, port, "POST", "/api/proof/ownership/delete",
                        headers={**valid_auth, "Origin": bad_origin}, body=proof_post_routes[2][1],
                    )
                    self.assertEqual(c_g, 403, f"GET bad Origin {bad_origin}")
                    self.assertEqual(c_p, 403, f"POST bad Origin {bad_origin}")

                for sfs_val in ("cross-site", "same-site"):
                    for mode in ("cors", "no-cors"):
                        bad_fm = {**valid_auth, "Sec-Fetch-Site": sfs_val, "Sec-Fetch-Mode": mode}
                        c_g, _, _ = _http_req(host, port, "GET", "/api/proof/approval-queue", headers=bad_fm)
                        c_p, _, _ = _http_req(
                            host, port, "POST", "/api/proof/approval-queue/decide",
                            headers=bad_fm, body=proof_post_routes[0][1],
                        )
                        self.assertEqual(c_g, 403, f"GET Fetch-Metadata {sfs_val}/{mode}")
                        self.assertEqual(c_p, 403, f"POST Fetch-Metadata {sfs_val}/{mode}")

                # 4. Oversized Proof POST body -> 413
                huge_status = _raw_http_status(
                    host,
                    port,
                    (
                        f"POST /api/proof/approval-queue/decide HTTP/1.1\r\n"
                        f"Host: 127.0.0.1:{port}\r\n"
                        f"X-CRSI-Token: {server.session_token}\r\n"
                        f"Content-Length: 999999\r\n"
                        f"Connection: close\r\n\r\n"
                    ).encode("ascii"),
                )
                self.assertEqual(huge_status, 413)

                # 5. Export & download routes enforce strict security headers and zero CORS headers
                for route in proof_get_routes:
                    code, hdrs, _body = _http_req(host, port, "GET", route, headers=valid_auth)
                    self.assertEqual(code, 200, f"auth GET {route}")
                    self.assertEqual(hdrs.get("cache-control"), "no-store", route)
                    self.assertEqual(hdrs.get("x-content-type-options"), "nosniff", route)
                    self.assertEqual(hdrs.get("x-frame-options"), "DENY", route)
                    self.assertEqual(hdrs.get("referrer-policy"), "no-referrer", route)
                    self.assertNotIn("access-control-allow-origin", hdrs, route)

                # 6. Path traversal and non-observer store rejection on scorecard log parameter
                for bad_log in ("../outside.jsonl", "conversations.jsonl", "crsi_rules.jsonl"):
                    c_bad, _, _ = _http_req(host, port, "GET", f"/api/proof/scorecard?log={bad_log}", headers=valid_auth)
                    self.assertEqual(c_bad, 400, f"bad log param {bad_log}")

                # 7. Authenticated HTML page carries strict CSP
                c_html, h_html, _ = _http_req(host, port, "GET", "/", headers={"Cookie": valid_auth["Cookie"]})
                self.assertEqual(c_html, 200)
                csp = h_html.get("content-security-policy", "")
                for directive in ("default-src 'self'", "connect-src 'self'", "frame-ancestors 'none'", "base-uri 'none'", "form-action 'self'"):
                    self.assertIn(directive, csp)
            finally:
                self._stop_server(server, thread)

    def test_static_and_dynamic_accessibility_aria_and_keyboard_focus(self) -> None:
        html_text = (UI_ASSETS_DIR / "index.html").read_text(encoding="utf-8")
        proof_js = (UI_ASSETS_DIR / "proof_ui.js").read_text(encoding="utf-8")

        parser = _A11yDOMParser()
        parser.feed(html_text)

        # 1. Every role="tab" pairs 1:1 with role="tabpanel" + aria-controls + aria-labelledby + aria-selected
        self.assertGreaterEqual(len(parser.tabs), 5)
        for tab in parser.tabs:
            tab_id = tab.get("id", "")
            controls = tab.get("aria-controls", "")
            self.assertTrue(tab_id, f"tab missing id: {tab}")
            self.assertIn(tab.get("aria-selected"), ("true", "false"), f"tab missing aria-selected: {tab_id}")
            self.assertIn(controls, parser.tabpanels, f"tab {tab_id} controls missing role=tabpanel #{controls}")
            self.assertEqual(parser.tabpanels[controls].get("aria-labelledby"), tab_id)

        # 2. Every visible <input> and every <select> has an accessible name
        for inp, inside_label in parser.inputs:
            if inp.get("type") == "file" and "display:none" in inp.get("style", "").replace(" ", ""):
                continue
            inp_id = inp.get("id", "")
            has_name = bool(inp.get("aria-label") or inp.get("aria-labelledby") or inside_label or (inp_id and inp_id in parser.labels_for))
            self.assertTrue(has_name, f"Visible <input> missing accessible name: {inp}")

        for sel in parser.selects:
            sel_id = sel.get("id", "")
            has_name = bool(sel.get("aria-label") or sel.get("aria-labelledby") or (sel_id and sel_id in parser.labels_for))
            self.assertTrue(has_name, f"<select> missing accessible name: {sel}")

        # 3. Live region & toggle state semantics
        toast = parser.by_id.get("action-toast", {})
        self.assertEqual(toast.get("role"), "status")
        self.assertEqual(toast.get("aria-live"), "polite")
        self.assertEqual(parser.by_id["proof-own-scope-project"].get("aria-pressed"), "true")
        self.assertEqual(parser.by_id["proof-own-scope-global"].get("aria-pressed"), "false")

        # 4. Keyboard focusability & tablist/node keyboard navigation
        self.assertIn(":focus-visible", html_text)
        self.assertIn("ArrowRight", html_text)
        self.assertIn("ArrowLeft", html_text)
        self.assertIn('role="button" tabindex="0"', html_text)

        # 5. Dynamic Proof-tab controls in proof_ui.js have accessible names & type="button"
        self.assertIn('aria-label="Review note for ', proof_js)
        self.assertIn('aria-pressed', proof_js)
        for btn_match in re.finditer(r"<button\b[^>]*>", proof_js):
            self.assertIn('type="button"', btn_match.group(0), f"Dynamic button missing type=button: {btn_match.group(0)}")

    def test_wcag_aa_contrast_light_dark_and_tinted_pills(self) -> None:
        html_text = (UI_ASSETS_DIR / "index.html").read_text(encoding="utf-8")
        light = parse_css_vars(html_text, ":root")
        dark = parse_css_vars(html_text, 'html[data-theme="dark"]')

        # Light theme: solid text on #ffffff, #f8fafc, and #f4f7fb + alpha-blended tinted pills
        light_surfaces = {
            "--card": _hex_to_rgb(light["--card"]),
            "--card-alt": _hex_to_rgb(light["--card-alt"]),
            "--bg": _hex_to_rgb(light["--bg"]),
        }
        for token in ("--ink", "--muted", "--blue", "--green", "--red", "--amber", "--purple"):
            fg = _hex_to_rgb(light[token])
            for surf_name, bg in light_surfaces.items():
                ratio = wcag_contrast_ratio(fg, bg)
                self.assertGreaterEqual(ratio, 4.5, f"Light {token} on {surf_name}: {ratio:.2f}:1 < 4.5:1")

        for fg_tok, soft_tok in (
            ("--blue", "--blue-soft"),
            ("--green", "--green-soft"),
            ("--red", "--red-soft"),
            ("--amber", "--amber-soft"),
            ("--purple", "--purple-soft"),
        ):
            fg = _hex_to_rgb(light[fg_tok])
            soft = _parse_rgba(light[soft_tok])
            for surf_name in ("--card", "--card-alt"):
                comp_bg = _blend_rgba(soft, light_surfaces[surf_name])
                ratio = wcag_contrast_ratio(fg, comp_bg)
                self.assertGreaterEqual(ratio, 4.5, f"Light pill {fg_tok} on {soft_tok}/{surf_name}: {ratio:.2f}:1 < 4.5:1")

        self.assertGreaterEqual(
            wcag_contrast_ratio(_hex_to_rgb(light["--btn-primary-ink"]), _hex_to_rgb(light["--btn-primary-bg"])),
            4.5,
        )

        # Dark theme: solid text on #0b1120, #151f32, #1b2840 + alpha-blended tinted pills + primary button
        dark_surfaces = {
            "--bg": _hex_to_rgb(dark["--bg"]),
            "--card": _hex_to_rgb(dark["--card"]),
            "--card-alt": _hex_to_rgb(dark["--card-alt"]),
        }
        for token in ("--ink", "--muted", "--blue", "--green", "--red", "--amber", "--purple"):
            fg = _hex_to_rgb(dark[token])
            for surf_name, bg in dark_surfaces.items():
                ratio = wcag_contrast_ratio(fg, bg)
                self.assertGreaterEqual(ratio, 4.5, f"Dark {token} on {surf_name}: {ratio:.2f}:1 < 4.5:1")

        for fg_tok, soft_tok in (
            ("--blue", "--blue-soft"),
            ("--green", "--green-soft"),
            ("--red", "--red-soft"),
            ("--amber", "--amber-soft"),
            ("--purple", "--purple-soft"),
        ):
            fg = _hex_to_rgb(dark[fg_tok])
            soft = _parse_rgba(dark[soft_tok])
            for surf_name in ("--card", "--card-alt"):
                comp_bg = _blend_rgba(soft, dark_surfaces[surf_name])
                ratio = wcag_contrast_ratio(fg, comp_bg)
                self.assertGreaterEqual(ratio, 4.5, f"Dark pill {fg_tok} on {soft_tok}/{surf_name}: {ratio:.2f}:1 < 4.5:1")

        self.assertGreaterEqual(
            wcag_contrast_ratio(_hex_to_rgb(dark["--btn-primary-ink"]), _hex_to_rgb(dark["--btn-primary-bg"])),
            4.5,
        )

    def test_zero_cdn_offline_behavior_and_portable_js_syntax(self) -> None:
        external_url_re = re.compile(r"""(?:src|href|@import)\s*=?\s*["']https?://""", flags=re.IGNORECASE)
        fetch_external_re = re.compile(r"""fetch\(\s*["']https?://""", flags=re.IGNORECASE)
        for asset in sorted(UI_ASSETS_DIR.iterdir()):
            if not asset.is_file():
                continue
            text = asset.read_text(encoding="utf-8")
            self.assertIsNone(external_url_re.search(text), f"External CDN/asset URL found in {asset.name}")
            self.assertIsNone(fetch_external_re.search(text), f"External fetch() URL found in {asset.name}")

        # Verify offline static guards in Proof tab
        proof_js = (UI_ASSETS_DIR / "proof_ui.js").read_text(encoding="utf-8")
        self.assertIn("if (IS_OFFLINE_STATIC)", proof_js)
        self.assertIn("proof-offline-banner", proof_js)

        # Portable JS syntax verification across assembled index.html + all injected JS assets
        node_bin = shutil.which("node")
        if node_bin is None:
            self.skipTest("node is not installed in this Python-only environment")

        rendered = inject_dashboard_assets((UI_ASSETS_DIR / "index.html").read_text(encoding="utf-8"), UI_ASSETS_DIR)
        scripts = re.findall(r"<script>(.*?)</script>", rendered, flags=re.DOTALL)
        self.assertTrue(scripts)
        with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as tf:
            tf.write("\n".join(scripts))
            tmp_js = Path(tf.name)
        try:
            proc = subprocess.run([node_bin, "--check", str(tmp_js)], capture_output=True, text=True, timeout=15)
            self.assertEqual(proc.returncode, 0, proc.stderr)
        finally:
            tmp_js.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
