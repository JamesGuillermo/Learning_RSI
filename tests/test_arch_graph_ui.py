"""Side-Quest 2.5: Zero-token AST architecture graph and crsi-ui Architecture Map tests."""

from __future__ import annotations

import ast
import http.client
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest

try:
    from tests._test_isolation import IsolatedCRSITestCase
except ImportError:
    from _test_isolation import IsolatedCRSITestCase

from crsi_kit.arch_graph import build_arch_graph, render_arch_graph_html, render_arch_graph_svg
from crsi_kit.init_project import bootstrap_project
from crsi_kit.ui_dashboard import ARCH_MAP_JS_PLACEHOLDER
from crsi_kit.ui_server import _load_index_html, create_server


def _req(host: str, port: int, path: str, headers: dict[str, str] | None = None) -> tuple[int, dict[str, str], bytes]:
    conn = http.client.HTTPConnection(host, port, timeout=10)
    try:
        conn.request("GET", path, headers=dict(headers or {}))
        resp = conn.getresponse()
        return resp.status, {k.lower(): v for k, v in resp.getheaders()}, resp.read()
    finally:
        conn.close()


class TestArchGraphAndUI(IsolatedCRSITestCase):
    def test_arch_graph_zero_deps_and_line_budget(self) -> None:
        mod_path = Path(__file__).resolve().parent.parent / "crsi_kit" / "arch_graph.py"
        src = mod_path.read_text(encoding="utf-8")
        self.assertLess(len(src.splitlines()), 300, "arch_graph.py must stay under 300 lines")
        tree = ast.parse(src, filename=str(mod_path))
        stdlib = sys.stdlib_module_names
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    self.assertIn(top, stdlib, f"Non-stdlib import: {alias.name}")
                    self.assertNotEqual(top, "crsi_kit")
            elif isinstance(node, ast.ImportFrom):
                top = (node.module or "").split(".")[0]
                self.assertIn(top, stdlib, f"Non-stdlib from-import: {node.module}")
                self.assertNotEqual(top, "crsi_kit")

    def test_frozen_dir_exclusion_and_circular_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Active local modules with a direct circular pair + a leaf caller
            (root / "alpha.py").write_text('"""Alpha coordinator."""\nimport beta\n', encoding="utf-8")
            (root / "beta.py").write_text('"""Beta helper."""\nimport alpha\n', encoding="utf-8")
            (root / "leaf_cli.py").write_text('"""CLI entry point."""\nimport alpha\n', encoding="utf-8")

            # Frozen / vendor directories that MUST be excluded
            for frozen_rel in (
                "experiments/latent_bridge/secret_bridge.py",
                "non_coder_pack/helper.py",
                "workflows/pack.py",
                ".venv/lib/site.py",
                ".crsi_worktrees/wt1/shadow.py",
                "__pycache__/cached.py",
            ):
                p = root / frozen_rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text('"""Frozen file."""\nimport alpha\n', encoding="utf-8")

            # Active plan metadata
            plan_path = root / "docs" / "plans" / "ACTIVE_PLAN.json"
            plan_path.parent.mkdir(parents=True, exist_ok=True)
            plan_path.write_text(
                json.dumps({"current_phase": "2.5", "phase_title": "Arch Map", "status": "in_progress"}),
                encoding="utf-8",
            )

            g1 = build_arch_graph(root)
            g2 = build_arch_graph(root)
            self.assertEqual(g1["nodes"], g2["nodes"], "AST graph must be deterministic")

            node_ids = [n["id"] for n in g1["nodes"]]
            self.assertEqual(node_ids, ["alpha", "beta", "leaf_cli"])
            self.assertEqual(g1["circular_pairs"], [["alpha", "beta"]])

            by_id = {n["id"]: n for n in g1["nodes"]}
            self.assertEqual(by_id["alpha"]["primary_badge"], "Circular")
            self.assertEqual(by_id["beta"]["primary_badge"], "Circular")
            self.assertEqual(by_id["leaf_cli"]["primary_badge"], "Leaf / Safe")
            self.assertEqual(by_id["leaf_cli"]["subsystem"], "cli_ui")
            self.assertEqual(by_id["alpha"]["used_by"], ["beta", "leaf_cli"])
            self.assertEqual(g1["active_plan"]["current_phase"], "2.5")

    def test_svg_and_html_exports_escape_xss_and_have_no_cdns(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "xss_mod.py").write_text(
                '"""Role with <script>alert("xss")</script> & quotes."""\nX = 1\n',
                encoding="utf-8",
            )
            graph = build_arch_graph(root)
            svg = render_arch_graph_svg(graph)
            html_doc = render_arch_graph_html(graph)

            self.assertIn("<svg ", svg)
            self.assertIn("xss_mod", svg)
            self.assertIn("<marker id=\"arr\"", svg)
            self.assertIn("Legend:", svg)
            self.assertNotIn("<script>", svg)
            self.assertNotIn("https://", svg)

            self.assertIn("<!DOCTYPE html>", html_doc)
            self.assertNotIn('<script>alert("xss")</script>', html_doc)
            self.assertNotIn("https://", html_doc)
            self.assertIn("<\\/script>", html_doc)

    def test_crsi_ui_arch_endpoints_auth_headers_and_live_refresh(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj = root / "ArchStudioApp"
            fake_home = root / "home"
            proj.mkdir()
            fake_home.mkdir()
            (proj / "app_cli.py").write_text('"""Main CLI."""\nimport store_sim\n', encoding="utf-8")
            (proj / "store_sim.py").write_text('"""SIM store."""\nDATA = 1\n', encoding="utf-8")
            bootstrap_project(proj, project_name="ArchStudioApp", ide="minimal", home_dir=fake_home)

            server = create_server(proj, port=0, home_dir=fake_home, probe=False, poll_interval=0.05)
            thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
            thread.start()
            host, port = str(server.server_address[0]), int(server.server_port)
            auth_hdr = {"X-CRSI-Token": server.session_token}
            try:
                # 1. Unauthenticated requests MUST be rejected with 401
                for ep in ("/api/arch", "/api/export/architecture.svg", "/api/export/architecture.html"):
                    code, _hdrs, _body = _req(host, port, ep)
                    self.assertEqual(code, 401, ep)

                # 2. Authenticated /api/arch returns live JSON + security headers
                code, hdrs, body = _req(host, port, "/api/arch", headers=auth_hdr)
                self.assertEqual(code, 200)
                self.assertEqual(hdrs.get("x-frame-options"), "DENY")
                self.assertEqual(hdrs.get("x-content-type-options"), "nosniff")
                self.assertEqual(hdrs.get("cache-control"), "no-store")
                self.assertEqual(hdrs.get("referrer-policy"), "no-referrer")
                data = json.loads(body.decode("utf-8"))
                self.assertEqual(data["schema"], "crsi.arch_graph.v1")
                self.assertIn("app_cli", [n["id"] for n in data["nodes"]])

                # 3. Live unpushed local file edit auto-refreshes immediately with 0 LLM tokens
                (proj / "new_metrics.py").write_text('"""Fresh metrics module."""\nimport store_sim\n', encoding="utf-8")
                code2, _h2, body2 = _req(host, port, "/api/arch", headers=auth_hdr)
                self.assertEqual(code2, 200)
                data2 = json.loads(body2.decode("utf-8"))
                self.assertIn("new_metrics", [n["id"] for n in data2["nodes"]])

                # 4. Authenticated SVG & HTML exports return proper content-type and security headers
                code_s, hdrs_s, body_s = _req(host, port, "/api/export/architecture.svg", headers=auth_hdr)
                self.assertEqual(code_s, 200)
                self.assertIn("image/svg+xml", hdrs_s.get("content-type", ""))
                self.assertIn("<svg ", body_s.decode("utf-8"))

                code_h, hdrs_h, body_h = _req(host, port, "/api/export/architecture.html", headers=auth_hdr)
                self.assertEqual(code_h, 200)
                self.assertIn("text/html", hdrs_h.get("content-type", ""))
                self.assertIn("content-security-policy", hdrs_h)
                self.assertIn("<!DOCTYPE html>", body_h.decode("utf-8"))

                # 5. Index HTML injects arch_map.js cleanly
                rendered_index = _load_index_html(server.session_token).decode("utf-8")
                self.assertNotIn(ARCH_MAP_JS_PLACEHOLDER, rendered_index)
                self.assertIn("tab-btn-arch", rendered_index)
                self.assertIn("tab-pane-arch", rendered_index)
                self.assertIn("arch-plan-svg", rendered_index)
                self.assertIn("arch-diagram-svg", rendered_index)
                self.assertIn("arch-hotspots-body", rendered_index)
                self.assertIn("renderGitDiagramSvg", rendered_index)
                self.assertIn("refreshArchMap", rendered_index)
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=3)

    def test_repo_self_scan_fast_and_valid(self) -> None:
        repo_root = Path(__file__).resolve().parent.parent
        _ = build_arch_graph(repo_root)  # warm stat-keyed cache
        g = build_arch_graph(repo_root)
        self.assertGreaterEqual(g["summary"]["module_count"], 25)
        self.assertLess(g["scan_ms"], 200.0)
        self.assertTrue(all("experiments/latent_bridge" not in n["rel_path"] for n in g["nodes"]))
        plan_states = {p["id"]: p["state"] for p in g["plan_progress"]}
        self.assertEqual(plan_states.get("Plan 0"), "done")
        self.assertEqual(plan_states.get("Side-Quest 2.5"), "done")
        self.assertEqual(plan_states.get("Plan 3"), "done")
        self.assertEqual(plan_states.get("Plan 4"), "done")
        active_plan = json.loads((repo_root / "docs" / "plans" / "ACTIVE_PLAN.json").read_text(encoding="utf-8"))
        active_major = str(active_plan.get("current_phase", "")).split(".", 1)[0]
        expected_state = "done" if str(active_plan.get("status", "")).strip().lower() == "completed" else "active"
        self.assertEqual(plan_states.get(f"Plan {active_major}"), expected_state)
        self.assertEqual(plan_states.get("Plan 12"), expected_state if active_major == "12" else "done")
        svg = render_arch_graph_svg(g)
        self.assertIn("<path ", svg)


if __name__ == "__main__":
    unittest.main()
