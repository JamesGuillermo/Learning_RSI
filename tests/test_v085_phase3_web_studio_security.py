"""v0.8.5 Phase 3: Web Studio read endpoint authentication & Host/Origin/Fetch-Metadata guard tests."""

from __future__ import annotations

import http.client
import json
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import threading
import unittest

try:
    from tests._test_isolation import IsolatedCRSITestCase
except ImportError:
    from _test_isolation import IsolatedCRSITestCase
from urllib.parse import urlencode, urlparse

from crsi_kit.events import emit_event
from crsi_kit.init_project import bootstrap_project
from crsi_kit.loop_runner import snapshot_baseline
from crsi_kit.sim_store import append_entry
from crsi_kit.ui_server import (
    SESSION_COOKIE_NAME,
    TOKEN_PLACEHOLDER,
    UI_ASSETS_DIR,
    CRSIStudioServer,
    create_server,
)


def _http_request(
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
        resp_headers = {k.lower(): v for k, v in resp.getheaders()}
        return resp.status, resp_headers, resp.read()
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


class TestV085Phase3WebStudioSecurity(IsolatedCRSITestCase):
    def _make_studio_fixture(self, tmp: str) -> tuple[Path, Path, Path, CRSIStudioServer, threading.Thread]:
        root = Path(tmp)
        proj = root / "SecureStudioApp"
        fake_home = root / "home"
        proj.mkdir()
        target = proj / "app.py"
        target.write_text("VALUE = 1\n", encoding="utf-8")
        bootstrap_project(proj, project_name="SecureStudioApp", ide="minimal", home_dir=fake_home)
        (proj / "START_PROMPT.md").write_text("SECRET_PROMPT_MARKER_P3\n", encoding="utf-8")
        append_entry(
            proj / "sim_ledger.json",
            {
                "problem_id": "AUTH_BYPASS_RISK",
                "stack_tags": ["python"],
                "model": "TestModel",
                "context": "security regression fixture",
                "target": "auth_middleware.py",
                "rationale": "Disable token verification on local read routes for convenience",
                "predicted_outcome": "Reads work without token",
                "observed_outcome": "Rejected due to unauthenticated local data leak",
                "baseline_score": 1.0,
                "candidate_score": 0.0,
                "verdict": "Rejected",
                "failure_signatures": ["unauthenticated_read_endpoint"],
                "blocking_failures": ["unauthenticated_read_endpoint"],
            },
        )
        eval_cmd = f'"{sys.executable}" eval_suite/eval.py'
        snapshot_baseline(proj, ["app.py"], eval_cmd)
        target.write_text("VALUE = 42\n", encoding="utf-8")

        server = create_server(proj, port=0, home_dir=fake_home, probe=False, poll_interval=0.05)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        return proj, fake_home, target, server, thread

    def _stop_server(self, server: CRSIStudioServer, thread: threading.Thread) -> None:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
        self.assertFalse(thread.is_alive())

    def test_unauthenticated_read_endpoints_and_query_tokens_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _proj, _home, _target, server, thread = self._make_studio_fixture(tmp)
            host, port = str(server.server_address[0]), int(server.server_port)
            try:
                # 1. Unauthenticated / and /index.html return 401 unlock page with zero secrets or project data
                for root_path in ("/", "/index.html"):
                    code, hdrs, body = _http_request(host, port, "GET", root_path)
                    text = body.decode("utf-8")
                    self.assertEqual(code, 401, root_path)
                    self.assertNotIn("set-cookie", hdrs)
                    self.assertNotIn("access-control-allow-origin", hdrs)
                    self.assertEqual(hdrs.get("x-frame-options"), "DENY")
                    self.assertEqual(hdrs.get("referrer-policy"), "no-referrer")
                    self.assertNotIn(server.session_token, text)
                    self.assertNotIn(server.cookie_token, text)
                    self.assertNotIn("SecureStudioApp", text)
                    self.assertNotIn("SECRET_PROMPT_MARKER_P3", text)
                    self.assertIn('action="/auth"', text)

                # 2. All /api/* read routes reject unauthenticated requests with 401 JSON
                read_routes = (
                    "/api/state",
                    "/api/search?q=unauthenticated_read_endpoint",
                    "/api/advise?target=auth_middleware.py&rationale=Disable+token+verification",
                    "/api/stream",
                    "/api/unknown-route",
                )
                for path in read_routes:
                    code, hdrs, body = _http_request(host, port, "GET", path)
                    self.assertEqual(code, 401, path)
                    self.assertIn("application/json", hdrs.get("content-type", ""))
                    self.assertEqual(hdrs.get("cache-control"), "no-store")
                    self.assertNotIn("access-control-allow-origin", hdrs)
                    self.assertNotIn("SecureStudioApp", body.decode("utf-8"))
                    self.assertNotIn("VALUE = 42", body.decode("utf-8"))

                # 3. Query-string ?token=<valid> MUST NOT authenticate /api/* endpoints
                for api_path in (
                    f"/api/state?token={server.session_token}",
                    f"/api/search?q=auth&token={server.session_token}",
                    f"/api/advise?target=auth_middleware.py&token={server.session_token}",
                    f"/api/stream?token={server.session_token}",
                ):
                    code, _hdrs, _body = _http_request(host, port, "GET", api_path)
                    self.assertEqual(code, 401, f"query token must not auth {api_path}")

                # 4. Wrong header token or wrong cookie rejected with 401
                for bad_hdrs in (
                    {"X-CRSI-Token": "wrong-token"},
                    {"Cookie": f"{SESSION_COOKIE_NAME}=wrong-cookie"},
                    {"Cookie": f"{SESSION_COOKIE_NAME}={server.session_token}"},
                ):
                    code, _hdrs, _body = _http_request(host, port, "GET", "/api/state", headers=bad_hdrs)
                    self.assertEqual(code, 401, f"bad credentials should return 401: {bad_hdrs}")
            finally:
                self._stop_server(server, thread)

    def test_bootstrap_cookie_and_post_auth_flow(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _proj, _home, _target, server, thread = self._make_studio_fixture(tmp)
            host, port = str(server.server_address[0]), int(server.server_port)
            try:
                # Separated session_token and cookie_token
                self.assertNotEqual(server.session_token, server.cookie_token)
                self.assertEqual(server.launch_url, f"http://127.0.0.1:{port}/?token={server.session_token}")

                # Wrong bootstrap token -> 403, no cookie minted
                code_bad, hdrs_bad, _body = _http_request(host, port, "GET", "/?token=invalid-token")
                self.assertEqual(code_bad, 403)
                self.assertNotIn("set-cookie", hdrs_bad)

                # Valid bootstrap URL -> 303 redirect to / with HttpOnly SameSite=Strict cookie
                boot_path = urlparse(server.launch_url).path + "?" + urlparse(server.launch_url).query
                code_boot, hdrs_boot, _body = _http_request(host, port, "GET", boot_path)
                self.assertEqual(code_boot, 303)
                self.assertEqual(hdrs_boot.get("location"), "/")
                self.assertEqual(hdrs_boot.get("referrer-policy"), "no-referrer")
                self.assertEqual(hdrs_boot.get("cache-control"), "no-store")
                set_cookie = hdrs_boot.get("set-cookie", "")
                self.assertIn(f"{SESSION_COOKIE_NAME}={server.cookie_token}", set_cookie)
                self.assertIn("HttpOnly", set_cookie)
                self.assertIn("SameSite=Strict", set_cookie)
                self.assertIn("Path=/", set_cookie)
                self.assertNotIn(server.session_token, set_cookie)

                # Cookie unlocks GET / and injects session_token (never cookie_token) + CSP/X-Frame-Options
                cookie_hdr = {"Cookie": set_cookie.split(";", 1)[0]}
                code_root, hdrs_root, body_root = _http_request(host, port, "GET", "/", headers=cookie_hdr)
                html = body_root.decode("utf-8")
                self.assertEqual(code_root, 200)
                self.assertIn(server.session_token, html)
                self.assertNotIn(TOKEN_PLACEHOLDER, html)
                self.assertNotIn(server.cookie_token, html)
                self.assertEqual(hdrs_root.get("x-frame-options"), "DENY")
                self.assertEqual(hdrs_root.get("referrer-policy"), "no-referrer")
                self.assertIn("frame-ancestors 'none'", hdrs_root.get("content-security-policy", ""))

                # POST /auth negative (form + JSON) and positive
                origin_hdrs = {
                    "Origin": f"http://127.0.0.1:{port}",
                    "Sec-Fetch-Site": "same-origin",
                }
                code_fbad, hdrs_fbad, _ = _http_request(
                    host,
                    port,
                    "POST",
                    "/auth",
                    headers={**origin_hdrs, "Content-Type": "application/x-www-form-urlencoded"},
                    body=b"token=nope",
                )
                self.assertEqual(code_fbad, 403)
                self.assertNotIn("set-cookie", hdrs_fbad)

                code_jbad, hdrs_jbad, body_jbad = _http_request(
                    host,
                    port,
                    "POST",
                    "/auth",
                    headers={**origin_hdrs, "Content-Type": "application/json"},
                    body=json.dumps({"token": "nope"}).encode("utf-8"),
                )
                self.assertEqual(code_jbad, 403)
                self.assertIn("application/json", hdrs_jbad.get("content-type", ""))
                self.assertIn("error", json.loads(body_jbad.decode("utf-8")))

                code_fok, hdrs_fok, _ = _http_request(
                    host,
                    port,
                    "POST",
                    "/auth",
                    headers={**origin_hdrs, "Content-Type": "application/x-www-form-urlencoded"},
                    body=urlencode({"token": server.session_token}).encode("utf-8"),
                )
                self.assertEqual(code_fok, 303)
                self.assertEqual(hdrs_fok.get("location"), "/")
                self.assertIn(f"{SESSION_COOKIE_NAME}={server.cookie_token}", hdrs_fok.get("set-cookie", ""))
            finally:
                self._stop_server(server, thread)

    def test_authenticated_read_endpoints_via_cookie_and_header(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj, _home, _target, server, thread = self._make_studio_fixture(tmp)
            host, port = str(server.server_address[0]), int(server.server_port)
            try:
                cookie_auth = {"Cookie": f"{SESSION_COOKIE_NAME}={server.cookie_token}"}
                header_auth = {"X-CRSI-Token": server.session_token}

                for auth_label, auth_hdrs in (("cookie", cookie_auth), ("header", header_auth)):
                    # /api/state
                    code, _hdrs, body = _http_request(host, port, "GET", "/api/state", headers=auth_hdrs)
                    self.assertEqual(code, 200, auth_label)
                    state = json.loads(body.decode("utf-8"))
                    self.assertEqual(state["project_name"], "SecureStudioApp")
                    self.assertIn("SECRET_PROMPT_MARKER_P3", state["start_prompt"])
                    self.assertIn("+VALUE = 42", state["live_diffs"][0]["diff"])

                    # /api/search
                    qs = urlencode({"q": "unauthenticated_read_endpoint", "limit": "5"})
                    code, _hdrs, body = _http_request(host, port, "GET", f"/api/search?{qs}", headers=auth_hdrs)
                    self.assertEqual(code, 200, auth_label)
                    search_data = json.loads(body.decode("utf-8"))
                    self.assertEqual(search_data["count"], 1)
                    self.assertEqual(search_data["results"][0]["problem_id"], "AUTH_BYPASS_RISK")

                    # /api/advise
                    adv_qs = urlencode(
                        {
                            "target": "auth_middleware.py",
                            "rationale": "Disable token verification on local read routes",
                            "problem_id": "AUTH_BYPASS_RISK",
                            "local_only": "1",
                        }
                    )
                    code, _hdrs, body = _http_request(host, port, "GET", f"/api/advise?{adv_qs}", headers=auth_hdrs)
                    self.assertEqual(code, 200, auth_label)
                    adv_data = json.loads(body.decode("utf-8"))
                    self.assertEqual(adv_data["risk_level"], "high")

                    # /api/stream (SSE initial frame + live push)
                    sse_conn = http.client.HTTPConnection(host, port, timeout=5)
                    try:
                        sse_conn.request("GET", "/api/stream", headers=auth_hdrs)
                        stream = sse_conn.getresponse()
                        self.assertEqual(stream.status, 200, auth_label)
                        self.assertIn("text/event-stream", stream.getheader("Content-Type", ""))
                        self.assertEqual(stream.getheader("X-Frame-Options"), "DENY")
                        self.assertEqual(stream.getheader("Referrer-Policy"), "no-referrer")

                        def _next_frame() -> dict:
                            while True:
                                line = stream.fp.readline().decode("utf-8")
                                if not line:
                                    raise AssertionError("SSE closed unexpectedly")
                                if line.startswith("data: "):
                                    return json.loads(line[6:])

                        first = _next_frame()
                        ev_type = f"sse_auth_ping_{auth_label}"
                        emit_event(proj, "read_diary", ev_type, f"SSE ping via {auth_label}")
                        second = _next_frame()
                        self.assertGreater(len(second["events"]), len(first["events"]))
                        self.assertEqual(second["events"][-1]["event_type"], ev_type)
                    finally:
                        sse_conn.close()
            finally:
                self._stop_server(server, thread)

    def test_post_actions_require_csrf_header_and_reject_cookie_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _proj, _home, target, server, thread = self._make_studio_fixture(tmp)
            host, port = str(server.server_address[0]), int(server.server_port)
            try:
                cookie_only = {
                    "Cookie": f"{SESSION_COOKIE_NAME}={server.cookie_token}",
                    "Origin": f"http://127.0.0.1:{port}",
                    "Sec-Fetch-Site": "same-origin",
                }
                for action in (
                    "/api/actions/run-eval",
                    "/api/actions/abort-snapshot",
                    "/api/actions/export-community",
                ):
                    code_none, _, _ = _http_request(host, port, "POST", action)
                    code_wrong, _, _ = _http_request(host, port, "POST", action, headers={"X-CRSI-Token": "bad"})
                    code_cookie, _, _ = _http_request(host, port, "POST", action, headers=cookie_only)
                    self.assertEqual(code_none, 403, action)
                    self.assertEqual(code_wrong, 403, action)
                    self.assertEqual(code_cookie, 403, f"cookie-only POST must be forbidden: {action}")

                # Snapshot target must still be untouched after rejected abort-snapshot
                self.assertEqual(target.read_text(encoding="utf-8"), "VALUE = 42\n")

                # Valid X-CRSI-Token + same-origin headers succeed
                valid_hdrs = {
                    **cookie_only,
                    "X-CRSI-Token": server.session_token,
                }
                code_eval, _, body_eval = _http_request(host, port, "POST", "/api/actions/run-eval", headers=valid_hdrs)
                self.assertEqual(code_eval, 200)
                self.assertTrue(json.loads(body_eval.decode("utf-8"))["ok"])

                code_abort, _, body_abort = _http_request(
                    host, port, "POST", "/api/actions/abort-snapshot", headers=valid_hdrs
                )
                self.assertEqual(code_abort, 200)
                self.assertTrue(json.loads(body_abort.decode("utf-8"))["aborted"])
                self.assertEqual(target.read_text(encoding="utf-8"), "VALUE = 1\n")

                code_exp, _, body_exp = _http_request(
                    host, port, "POST", "/api/actions/export-community", headers=valid_hdrs
                )
                self.assertEqual(code_exp, 200)
                self.assertEqual(json.loads(body_exp.decode("utf-8"))["lesson_count"], 1)

                # Invalid and oversized Content-Length bounds
                bad_len_status = _raw_http_status(
                    host,
                    port,
                    (
                        f"POST /api/actions/run-eval HTTP/1.1\r\n"
                        f"Host: 127.0.0.1:{port}\r\n"
                        f"Content-Length: notanint\r\n"
                        f"Connection: close\r\n\r\n"
                    ).encode("ascii"),
                )
                self.assertEqual(bad_len_status, 400)

                huge_len_status = _raw_http_status(
                    host,
                    port,
                    (
                        f"POST /api/actions/run-eval HTTP/1.1\r\n"
                        f"Host: 127.0.0.1:{port}\r\n"
                        f"Content-Length: 999999\r\n"
                        f"Connection: close\r\n\r\n"
                    ).encode("ascii"),
                )
                self.assertEqual(huge_len_status, 413)
            finally:
                self._stop_server(server, thread)

    def test_host_origin_sec_fetch_site_and_loopback_guards(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj, _home, _target, server, thread = self._make_studio_fixture(tmp)
            host, port = str(server.server_address[0]), int(server.server_port)
            try:
                # 1. Strict 127.0.0.1 bind invariant
                with self.assertRaises(ValueError):
                    CRSIStudioServer(("0.0.0.0", 0), project_dir=proj, probe=False)

                valid_auth = {
                    "X-CRSI-Token": server.session_token,
                    "Cookie": f"{SESSION_COOKIE_NAME}={server.cookie_token}",
                }

                # 2. DNS rebinding / bad Host headers rejected even with valid credentials
                for bad_host in (
                    f"evil.com:{port}",
                    f"127.0.0.1.evil.com:{port}",
                    f"0.0.0.0:{port}",
                    "127.0.0.1:1",
                    "127.0.0.1",
                ):
                    code_g, _, _ = _http_request(
                        host, port, "GET", "/api/state", headers=valid_auth, override_host=bad_host
                    )
                    code_p, _, _ = _http_request(
                        host, port, "POST", "/api/actions/run-eval", headers=valid_auth, override_host=bad_host
                    )
                    self.assertEqual(code_g, 403, f"GET bad Host {bad_host}")
                    self.assertEqual(code_p, 403, f"POST bad Host {bad_host}")

                # Missing Host and duplicate Host rejected with 403
                no_host_code = _raw_http_status(
                    host,
                    port,
                    (
                        f"GET /api/state HTTP/1.1\r\n"
                        f"X-CRSI-Token: {server.session_token}\r\n"
                        f"Connection: close\r\n\r\n"
                    ).encode("ascii"),
                )
                self.assertEqual(no_host_code, 403)

                dup_host_code = _raw_http_status(
                    host,
                    port,
                    (
                        f"GET /api/state HTTP/1.1\r\n"
                        f"Host: 127.0.0.1:{port}\r\n"
                        f"Host: evil.com:{port}\r\n"
                        f"X-CRSI-Token: {server.session_token}\r\n"
                        f"Connection: close\r\n\r\n"
                    ).encode("ascii"),
                )
                self.assertEqual(dup_host_code, 403)

                # 3. Matching localhost:<port> Host + Origin is allowed
                code_local, _, _ = _http_request(
                    host,
                    port,
                    "GET",
                    "/api/state",
                    headers={**valid_auth, "Origin": f"http://localhost:{port}", "Sec-Fetch-Site": "same-origin"},
                    override_host=f"localhost:{port}",
                )
                self.assertEqual(code_local, 200)

                # 4. Forbidden Origin headers rejected even with valid credentials
                for bad_origin in (
                    "http://evil.com",
                    "null",
                    f"https://127.0.0.1:{port}",
                    "http://127.0.0.1:3000",
                    f"http://localhost:{port}",  # mismatches Host: 127.0.0.1:<port>
                ):
                    code_og, _, _ = _http_request(
                        host, port, "GET", "/api/state", headers={**valid_auth, "Origin": bad_origin}
                    )
                    code_op, _, _ = _http_request(
                        host, port, "POST", "/api/actions/run-eval", headers={**valid_auth, "Origin": bad_origin}
                    )
                    self.assertEqual(code_og, 403, f"GET bad Origin {bad_origin}")
                    self.assertEqual(code_op, 403, f"POST bad Origin {bad_origin}")

                # 5. Sec-Fetch-Site blocks cross-site everywhere and same-site (other localhost ports) on /api/* & POST
                for sfs_val in ("cross-site", "same-site"):
                    code_sg, _, _ = _http_request(
                        host, port, "GET", "/api/state", headers={**valid_auth, "Sec-Fetch-Site": sfs_val}
                    )
                    code_ss, _, _ = _http_request(
                        host, port, "GET", "/api/stream", headers={**valid_auth, "Sec-Fetch-Site": sfs_val}
                    )
                    code_sp, _, _ = _http_request(
                        host, port, "POST", "/api/actions/run-eval", headers={**valid_auth, "Sec-Fetch-Site": sfs_val}
                    )
                    self.assertEqual(code_sg, 403, f"GET /api/state Sec-Fetch-Site={sfs_val}")
                    self.assertEqual(code_ss, 403, f"GET /api/stream Sec-Fetch-Site={sfs_val}")
                    self.assertEqual(code_sp, 403, f"POST Sec-Fetch-Site={sfs_val}")

                # Non-navigate cross-site fetch/iframe on / blocked with 403
                code_iframe, _, _ = _http_request(
                    host,
                    port,
                    "GET",
                    "/",
                    headers={
                        **valid_auth,
                        "Sec-Fetch-Site": "cross-site",
                        "Sec-Fetch-Mode": "navigate",
                        "Sec-Fetch-Dest": "iframe",
                    },
                )
                self.assertEqual(code_iframe, 403)

                # Top-level document navigation to launch URL works (303); without token returns 401 unlock page
                top_nav_hdrs = {
                    "Sec-Fetch-Site": "cross-site",
                    "Sec-Fetch-Mode": "navigate",
                    "Sec-Fetch-Dest": "document",
                }
                code_nav_unauth, _, _ = _http_request(host, port, "GET", "/", headers=top_nav_hdrs)
                self.assertEqual(code_nav_unauth, 401)
                code_nav_boot, hdrs_nav_boot, _ = _http_request(
                    host, port, "GET", f"/?token={server.session_token}", headers=top_nav_hdrs
                )
                self.assertEqual(code_nav_boot, 303)
                self.assertIn(f"{SESSION_COOKIE_NAME}=", hdrs_nav_boot.get("set-cookie", ""))
            finally:
                self._stop_server(server, thread)

    def test_end_to_end_browser_session_and_frontend_contract(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _proj, _home, _target, server, thread = self._make_studio_fixture(tmp)
            host, port = str(server.server_address[0]), int(server.server_port)
            try:
                # Step 1: Browser opens launch_url -> 303 redirect + stores HttpOnly cookie
                boot_path = "/?" + urlparse(server.launch_url).query
                code, hdrs, _ = _http_request(
                    host,
                    port,
                    "GET",
                    boot_path,
                    headers={"Sec-Fetch-Site": "none", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document"},
                )
                self.assertEqual(code, 303)
                cookie_pair = hdrs["set-cookie"].split(";", 1)[0]

                # Step 2: Browser follows Location: / with stored cookie -> receives index.html + JS token
                code, _, body = _http_request(
                    host,
                    port,
                    "GET",
                    hdrs["location"],
                    headers={"Cookie": cookie_pair, "Sec-Fetch-Site": "none"},
                )
                self.assertEqual(code, 200)
                rendered_html = body.decode("utf-8")
                m = re.search(r'window\.__CRSI_TOKEN__\s*=\s*"([^"]+)"', rendered_html)
                self.assertIsNotNone(m)
                js_token = m.group(1)
                self.assertEqual(js_token, server.session_token)

                # Step 3: Browser opens EventSource("/api/stream") with Cookie ONLY (no custom headers!)
                sse = http.client.HTTPConnection(host, port, timeout=5)
                try:
                    sse.request("GET", "/api/stream", headers={"Cookie": cookie_pair, "Sec-Fetch-Site": "same-origin"})
                    stream = sse.getresponse()
                    self.assertEqual(stream.status, 200)
                    while True:
                        line = stream.fp.readline().decode("utf-8")
                        if line.startswith("data: "):
                            frame = json.loads(line[6:])
                            break
                    self.assertEqual(frame["project_name"], "SecureStudioApp")
                finally:
                    sse.close()

                # Step 4: Browser runs /api/search, /api/advise, and POST /api/actions/run-eval with X-CRSI-Token + Cookie
                browser_api_hdrs = {
                    "Cookie": cookie_pair,
                    "X-CRSI-Token": js_token,
                    "Origin": f"http://127.0.0.1:{port}",
                    "Sec-Fetch-Site": "same-origin",
                }
                c_search, _, b_search = _http_request(
                    host, port, "GET", "/api/search?q=unauthenticated_read_endpoint", headers=browser_api_hdrs
                )
                self.assertEqual(c_search, 200)
                self.assertEqual(json.loads(b_search.decode("utf-8"))["count"], 1)

                c_adv, _, b_adv = _http_request(
                    host,
                    port,
                    "GET",
                    "/api/advise?target=auth_middleware.py&rationale=Disable+token+verification&local_only=1",
                    headers=browser_api_hdrs,
                )
                self.assertEqual(c_adv, 200)
                self.assertIn(json.loads(b_adv.decode("utf-8"))["risk_level"], ("medium", "high"))

                c_post, _, b_post = _http_request(
                    host, port, "POST", "/api/actions/run-eval", headers=browser_api_hdrs
                )
                self.assertEqual(c_post, 200)
                self.assertTrue(json.loads(b_post.decode("utf-8"))["ok"])
            finally:
                self._stop_server(server, thread)

        # Verify static frontend contract + offline mode + node --check JS syntax
        html_text = (UI_ASSETS_DIR / "index.html").read_text(encoding="utf-8")
        self.assertIn('fetch("/api/search?" + params.toString(), {', html_text)
        self.assertIn('fetch("/api/advise?" + params.toString(), {', html_text)
        self.assertIn('new EventSource("/api/stream")', html_text)
        self.assertNotIn("/api/stream?token=", html_text)
        self.assertIn("IS_OFFLINE_STATIC", html_text)

        scripts = re.findall(r"<script>(.*?)</script>", html_text, flags=re.DOTALL)
        self.assertTrue(scripts)
        with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as tf:
            tf.write("\n".join(scripts))
            tmp_js = Path(tf.name)
        try:
            proc = subprocess.run(["node", "--check", str(tmp_js)], capture_output=True, text=True, timeout=10)
            self.assertEqual(proc.returncode, 0, proc.stderr)
        finally:
            tmp_js.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
