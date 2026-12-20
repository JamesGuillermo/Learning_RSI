"""AEGL Ticket 1.1 tests: Thin Live AEGL Evidence Feed in existing crsi-ui.

Verifies:
1. Honest empty/no-runs-yet null state (never success-shaped fallbacks).
2. Valid structured AEGL JSON/JSONL artifact rendering (manifest version, split hashes,
   arm run counts, evidence tier aligned to docs/GLOSSARY.md & ADR-0005, quarantined
   candidate count, gate status).
3. Strict null preservation for unmeasured actual_tokens / actual_cost_usd (never coerced to 0).
4. Deliberate corrupt / malformed / stale / missing artifact fail-closed error states.
5. Live crsi-ui HTTP endpoint /api/proof/aegl-feed auth (401), CSRF (403), path-traversal
   rejection (400), and strict security headers.
6. Clean CRSI_HOME isolation (RULE-0005) and proof_ui.js XSS/a11y/offline wiring.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import tempfile
import threading
import unittest
from urllib.parse import quote

try:
    from tests._test_isolation import IsolatedCRSITestCase
except ImportError:
    from _test_isolation import IsolatedCRSITestCase

from crsi_kit.aegl_feed import (
    AEGL_FEED_SCHEMA,
    FAIL_CLOSED_VERDICT,
    build_aegl_feed,
    export_aegl_feed_json,
)
from crsi_kit.scorecard_export import NULL_TELEMETRY_CONTRACT
from crsi_kit.sim_store import init_ledger
from crsi_kit.ui_server import SESSION_COOKIE_NAME, UI_ASSETS_DIR, create_server


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _write_valid_aegl_bundle(aegl_dir: Path) -> str:
    """Write a valid, self-consistent AEGL artifact bundle and return manifest SHA-256."""
    aegl_dir.mkdir(parents=True, exist_ok=True)
    manifest = {
        "manifest_id": "aegl_stage_a_v1",
        "manifest_version": "1.0.0",
        "frozen_at": "2026-12-20T05:00:00+00:00",
        "split_hashes": {
            "train": "a" * 64,
            "dev": "b" * 64,
            "holdout": "c" * 64,
        },
        "split_counts": {"train": 8, "dev": 12, "holdout": 16},
        "leak_audit": {"leaks_detected": 0, "status": "passed"},
    }
    manifest_text = json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    (aegl_dir / "manifest.json").write_bytes(manifest_text.encode("utf-8"))
    manifest_sha = _sha256_text(manifest_text)

    runs = [
        {
            "run_id": "run-001",
            "task_id": "STAGEA-01",
            "arm": "no_sim",
            "attempt_index": 1,
            "evidence_tier": "agent_dev_signal",
            "verified_passed": False,
            "critical_regression": False,
            "run_status": "completed",
            "wall_time_sec": 12.4,
            "actual_tokens": None,
            "actual_cost_usd": None,
            "estimated_tokens": 1200,
            "human_verified": False,
        },
        {
            "run_id": "run-002",
            "task_id": "STAGEA-01",
            "arm": "current_sim",
            "attempt_index": 1,
            "evidence_tier": "agent_dev_signal",
            "verified_passed": True,
            "critical_regression": False,
            "run_status": "completed",
            "wall_time_sec": 10.8,
            "actual_tokens": None,
            "actual_cost_usd": None,
            "estimated_tokens": 1350,
            "human_verified": False,
        },
        {
            "run_id": "run-003",
            "task_id": "STAGEA-01",
            "arm": "sham_candidate",
            "attempt_index": 1,
            "evidence_tier": "agent_dev_signal",
            "verified_passed": True,
            "critical_regression": False,
            "run_status": "completed",
            "wall_time_sec": 11.2,
            "actual_tokens": None,
            "actual_cost_usd": None,
            "estimated_tokens": 1380,
            "human_verified": False,
        },
    ]
    (aegl_dir / "runs.jsonl").write_text(
        "\n".join(json.dumps(r) for r in runs) + "\n",
        encoding="utf-8",
    )

    candidates = [
        {
            "candidate_id": "CAND-0001",
            "status": "quarantined",
            "when": "when editing module exports",
            "supporting_sim_ids": ["SIM-0201", "SIM-0202"],
            "contradictory_sim_ids": [],
        },
        {
            "candidate_id": "CAND-0002",
            "status": "quarantined",
            "when": "when running temp tests",
            "supporting_sim_ids": ["SIM-0205", "SIM-0210"],
            "contradictory_sim_ids": ["SIM-0207"],
        },
        {
            "candidate_id": "CAND-0003",
            "status": "rejected",
            "when": "single-success draft",
            "supporting_sim_ids": ["SIM-0201"],
            "contradictory_sim_ids": [],
        },
    ]
    (aegl_dir / "candidates.jsonl").write_text(
        "\n".join(json.dumps(c) for c in candidates) + "\n",
        encoding="utf-8",
    )

    gate = {
        "verdict": "INCONCLUSIVE",
        "evaluated_at": "2026-12-20T05:15:00+00:00",
        "manifest_version": "1.0.0",
        "manifest_sha256": manifest_sha,
        "stale": False,
        "checks": {
            "G1_evidence_sufficiency": False,
            "G4_zero_critical_regressions": True,
        },
    }
    (aegl_dir / "gate_status.json").write_text(
        json.dumps(gate, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return manifest_sha


class TestAEGLFeed(IsolatedCRSITestCase):
    def _make_project(self, root: Path) -> Path:
        proj = root / "sample_aegl_proj"
        proj.mkdir(parents=True, exist_ok=True)
        init_ledger(proj, project_name="sample_aegl_proj", stacks=["python"])
        return proj

    def _http_request(
        self,
        port: int,
        method: str,
        path: str,
        *,
        headers: dict[str, str] | None = None,
        override_host: str | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        try:
            req_hdrs = dict(headers or {})
            skip_host = override_host is not None
            if override_host is not None:
                req_hdrs["Host"] = override_host
            conn.putrequest(method, path, skip_host=skip_host)
            for k, v in req_hdrs.items():
                conn.putheader(k, v)
            conn.endheaders()
            resp = conn.getresponse()
            return resp.status, {k.lower(): v for k, v in resp.getheaders()}, resp.read()
        finally:
            conn.close()

    def test_empty_no_runs_yet_honest_null_state(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj = self._make_project(root)
            fake_home = root / "home"

            feed = build_aegl_feed(proj, home_dir=fake_home)
            self.assertEqual(feed["schema"], AEGL_FEED_SCHEMA)
            self.assertEqual(feed["null_telemetry_contract"], NULL_TELEMETRY_CONTRACT)
            self.assertEqual(feed["state"], "empty")
            self.assertFalse(feed["fail_closed"])
            self.assertFalse(feed["has_runs"])
            self.assertEqual(feed["errors"], [])

            self.assertFalse(feed["benchmark"]["present"])
            self.assertIsNone(feed["benchmark"]["manifest_version"])
            self.assertEqual(feed["benchmark"]["split_hashes"], {})

            self.assertEqual(feed["runs"]["total_runs"], 0)
            self.assertEqual(feed["runs"]["arm_run_counts"], {})
            self.assertIsNone(feed["runs"]["evidence_tier"])
            self.assertIsNone(feed["runs"]["telemetry"]["actual_tokens"])
            self.assertIsNone(feed["runs"]["telemetry"]["actual_cost_usd"])
            self.assertIsNone(feed["runs"]["telemetry"]["estimated_tokens_total"])

            self.assertEqual(feed["candidates"]["quarantined_count"], 0)
            self.assertFalse(feed["gate_status"]["present"])
            self.assertIsNone(feed["gate_status"]["verdict"])

            serialized = export_aegl_feed_json(feed)
            self.assertIn('"actual_tokens": null', serialized)
            self.assertIn('"actual_cost_usd": null', serialized)
            self.assertIn('"verdict": null', serialized)

    def test_valid_structured_artifacts_and_strict_null_preservation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj = self._make_project(root)
            fake_home = root / "home"
            manifest_sha = _write_valid_aegl_bundle(proj / ".crsi_aegl")

            feed = build_aegl_feed(proj, home_dir=fake_home)
            self.assertEqual(feed["state"], "ok")
            self.assertFalse(feed["fail_closed"])
            self.assertTrue(feed["has_runs"])
            self.assertEqual(feed["errors"], [])

            bench = feed["benchmark"]
            self.assertTrue(bench["present"])
            self.assertEqual(bench["manifest_version"], "1.0.0")
            self.assertEqual(bench["manifest_id"], "aegl_stage_a_v1")
            self.assertEqual(bench["manifest_sha256"], manifest_sha)
            self.assertEqual(bench["split_counts"], {"train": 8, "dev": 12, "holdout": 16})
            self.assertEqual(bench["leak_audit"]["leaks_detected"], 0)

            runs = feed["runs"]
            self.assertEqual(runs["total_runs"], 3)
            self.assertEqual(runs["arm_run_counts"], {"no_sim": 1, "current_sim": 1, "sham_candidate": 1})
            self.assertEqual(runs["evidence_tier"], "agent_dev_signal")
            self.assertFalse(runs["human_verified"])

            tel = runs["telemetry"]
            self.assertIsNone(tel["actual_tokens"])
            self.assertIsNone(tel["actual_cost_usd"])
            self.assertEqual(tel["estimated_tokens_total"], 3930)
            for row in runs["arm_metrics"]:
                self.assertIsNone(row["actual_tokens_mean"])
                self.assertIsNone(row["actual_cost_usd_mean"])
                self.assertIsNotNone(row["estimated_tokens_mean"])

            self.assertEqual(feed["candidates"]["quarantined_count"], 2)
            self.assertEqual(feed["candidates"]["rejected_count"], 1)
            self.assertTrue(feed["gate_status"]["present"])
            self.assertEqual(feed["gate_status"]["verdict"], "INCONCLUSIVE")
            self.assertFalse(feed["gate_status"]["stale"])

    def test_corrupt_malformed_stale_and_missing_artifacts_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_home = root / "home"

            proj1 = self._make_project(root / "p1")
            (proj1 / ".crsi_aegl").mkdir()
            (proj1 / ".crsi_aegl" / "manifest.json").write_text("{corrupt json", encoding="utf-8")
            f1 = build_aegl_feed(proj1, home_dir=fake_home)
            self.assertEqual(f1["state"], "error")
            self.assertTrue(f1["fail_closed"])
            self.assertEqual(f1["gate_status"]["verdict"], FAIL_CLOSED_VERDICT)
            self.assertTrue(any("manifest.json" in e for e in f1["errors"]))

            proj2 = self._make_project(root / "p2")
            (proj2 / ".crsi_aegl").mkdir()
            (proj2 / ".crsi_aegl" / "runs.jsonl").write_text(
                '{"task_id": "T1", "arm": "no_sim", "evidence_tier": "fabricated_tier"}\nnot-json\n',
                encoding="utf-8",
            )
            f2 = build_aegl_feed(proj2, home_dir=fake_home)
            self.assertEqual(f2["state"], "error")
            self.assertTrue(f2["fail_closed"])
            self.assertEqual(f2["gate_status"]["verdict"], FAIL_CLOSED_VERDICT)
            self.assertGreaterEqual(len(f2["errors"]), 2)

            proj3 = self._make_project(root / "p3")
            (proj3 / ".crsi_aegl").mkdir()
            (proj3 / ".crsi_aegl" / "runs.jsonl").write_text(
                '{"task_id": "T1", "arm": "no_sim", "evidence_tier": "agent_dev_signal", "actual_tokens": "0"}\n',
                encoding="utf-8",
            )
            f3 = build_aegl_feed(proj3, home_dir=fake_home)
            self.assertEqual(f3["state"], "error")
            self.assertTrue(f3["fail_closed"])

            proj4 = self._make_project(root / "p4")
            _write_valid_aegl_bundle(proj4 / ".crsi_aegl")
            stale_gate = {
                "verdict": "PROMOTE",
                "evaluated_at": "2026-12-20T05:15:00+00:00",
                "manifest_version": "1.0.0",
                "manifest_sha256": "0" * 64,
                "stale": False,
                "checks": {},
            }
            (proj4 / ".crsi_aegl" / "gate_status.json").write_text(json.dumps(stale_gate), encoding="utf-8")
            f4 = build_aegl_feed(proj4, home_dir=fake_home)
            self.assertEqual(f4["state"], "error")
            self.assertTrue(f4["fail_closed"])
            self.assertTrue(f4["gate_status"]["stale"])
            self.assertEqual(f4["gate_status"]["verdict"], FAIL_CLOSED_VERDICT)

            proj5 = self._make_project(root / "p5")
            f5 = build_aegl_feed(proj5, home_dir=fake_home, aegl_dir="does_not_exist_aegl")
            self.assertEqual(f5["state"], "error")
            self.assertTrue(f5["fail_closed"])
            self.assertEqual(f5["gate_status"]["verdict"], FAIL_CLOSED_VERDICT)

    def test_http_endpoint_auth_csrf_headers_and_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj = self._make_project(root)
            fake_home = root / "isolated_home"
            fake_home.mkdir()
            _write_valid_aegl_bundle(proj / ".crsi_aegl")

            server = create_server(proj, port=0, home_dir=fake_home, probe=False, poll_interval=0.05)
            port = int(server.server_port)
            thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
            thread.start()
            try:
                st_unauth, hdrs_unauth, _ = self._http_request(port, "GET", "/api/proof/aegl-feed")
                self.assertEqual(st_unauth, 401)
                self.assertNotIn("access-control-allow-origin", hdrs_unauth)

                st_qtok, _, _ = self._http_request(
                    port, "GET", f"/api/proof/aegl-feed?token={server.session_token}",
                )
                self.assertEqual(st_qtok, 401)

                valid_auth = {
                    "Cookie": f"{SESSION_COOKIE_NAME}={server.cookie_token}",
                    "X-CRSI-Token": server.session_token,
                    "Origin": f"http://127.0.0.1:{port}",
                    "Sec-Fetch-Site": "same-origin",
                }

                st_host, _, _ = self._http_request(
                    port, "GET", "/api/proof/aegl-feed", headers=valid_auth, override_host=f"evil.com:{port}",
                )
                self.assertEqual(st_host, 403)
                st_orig, _, _ = self._http_request(
                    port, "GET", "/api/proof/aegl-feed", headers={**valid_auth, "Origin": "http://evil.com"},
                )
                self.assertEqual(st_orig, 403)
                st_sfs, _, _ = self._http_request(
                    port, "GET", "/api/proof/aegl-feed",
                    headers={**valid_auth, "Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "cors"},
                )
                self.assertEqual(st_sfs, 403)

                st_trav, _, raw_trav = self._http_request(
                    port, "GET", f"/api/proof/aegl-feed?aegl_dir={quote('../outside')}", headers=valid_auth,
                )
                self.assertEqual(st_trav, 400)
                self.assertIn("traversal", json.loads(raw_trav.decode("utf-8"))["error"].lower())

                st_ok, hdrs_ok, raw_ok = self._http_request(port, "GET", "/api/proof/aegl-feed", headers=valid_auth)
                self.assertEqual(st_ok, 200)
                self.assertEqual(hdrs_ok.get("cache-control"), "no-store")
                self.assertEqual(hdrs_ok.get("x-content-type-options"), "nosniff")
                self.assertEqual(hdrs_ok.get("x-frame-options"), "DENY")
                self.assertEqual(hdrs_ok.get("referrer-policy"), "no-referrer")
                self.assertNotIn("access-control-allow-origin", hdrs_ok)

                payload = json.loads(raw_ok.decode("utf-8"))
                self.assertEqual(payload["schema"], AEGL_FEED_SCHEMA)
                self.assertEqual(payload["state"], "ok")
                self.assertEqual(payload["benchmark"]["manifest_version"], "1.0.0")
                self.assertEqual(payload["candidates"]["quarantined_count"], 2)
                self.assertIsNone(payload["runs"]["telemetry"]["actual_tokens"])
                self.assertIsNone(payload["runs"]["telemetry"]["actual_cost_usd"])
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=3.0)

            self.assertTrue(bool(os.environ.get("CRSI_HOME")))
            self.assertFalse((fake_home / ".crsi").exists())

    def test_proof_ui_js_wires_aegl_feed_safely_with_a11y(self) -> None:
        proof_js = (UI_ASSETS_DIR / "proof_ui.js").read_text(encoding="utf-8")
        self.assertIn("/api/proof/aegl-feed", proof_js)
        self.assertIn("proof-aegl-panel", proof_js)
        self.assertIn("refreshAeglFeed", proof_js)
        self.assertIn("renderAeglFeed", proof_js)
        self.assertIn("fail_closed", proof_js)
        for btn_match in re.finditer(r"<button\b[^>]*>", proof_js):
            self.assertIn('type="button"', btn_match.group(0))


if __name__ == "__main__":
    unittest.main()
