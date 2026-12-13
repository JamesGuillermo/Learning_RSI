"""Side-Quest 11.4b-2: Executive Dashboard Frontend Realignment verification suite.

Locks:
1. Zero unprovable "Context Tokens Saved" provider claims in rendered HTML/JS.
2. Honest `evidence_tier: dev_signal`, `null_telemetry_contract`, and `null (not_assessable)`
   provider telemetry rendering in both live and offline fallback modes.
3. Strict JS line-cap headroom (`live_monitor_ui.js` < 350 lines, `executive_dashboard.js` <= 500 lines),
   `escHtml` escaping hygiene, zero-CDN, offline export degradation, and portable `node --check` syntax.
4. Full runtime JS verification (when `node` is installed) that `buildOfflineExecPayload` keeps
   unmeasured fields strictly `null` (never coerced to `0`) and `renderLiveLearningMonitor` populates
   all 4 realigned KPIs + 4 inline SVG/attribution containers cleanly.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

try:
    from tests._test_isolation import IsolatedCRSITestCase
except ImportError:
    from _test_isolation import IsolatedCRSITestCase

from crsi_kit.ui_dashboard import EXEC_DASHBOARD_JS_PLACEHOLDER, LIVE_MONITOR_JS_PLACEHOLDER, inject_dashboard_assets
from crsi_kit.ui_server import UI_ASSETS_DIR, _load_index_html


class TestPlan11ExecDashboardRealignment(IsolatedCRSITestCase):
    def test_zero_provider_tokens_saved_claims_and_honesty_contract_markers(self) -> None:
        rendered = _load_index_html("realign-test-token").decode("utf-8")
        self.assertNotIn(EXEC_DASHBOARD_JS_PLACEHOLDER, rendered)
        self.assertNotIn(LIVE_MONITOR_JS_PLACEHOLDER, rendered)

        # Retired unprovable provider-savings labels must not appear anywhere in Executive UI
        for forbidden in (
            "Context Tokens Saved",
            "Ledger vs. Brief Token Savings",
        ):
            self.assertNotIn(forbidden, rendered)

        # Required honest Side-Quest 11.4b-2 markers
        for required in (
            "exec-monitor-strip",
            "evidence_tier: dev_signal",
            "btn-export-live-monitor",
            "Export Live Monitor JSON",
            "First-Try Acceptance",
            "Failure-Signature Non-Recurrence",
            "Post-Hoc Rework &amp; Repeat-Rej. Avoidance",
            "Local Context Served (Heuristic)",
            "Provider Tokens / USD: null (not_assessable)",
            "Rolling First-Try Acceptance &amp; Rollback Trend",
            "Failure-Signature Recurrence &amp; Open vs. Resolved",
            "Memory &amp; Rule Attribution + Category Breakdown",
            "observational_only_no_causal_attribution",
            "/api/export/learning-monitor.json",
        ):
            self.assertIn(required, rendered)

    def test_line_caps_zero_cdn_and_offline_export_guard(self) -> None:
        lm_path = UI_ASSETS_DIR / "live_monitor_ui.js"
        ed_path = UI_ASSETS_DIR / "executive_dashboard.js"
        self.assertTrue(lm_path.is_file(), "live_monitor_ui.js must exist")
        self.assertTrue(ed_path.is_file(), "executive_dashboard.js must exist")

        lm_text = lm_path.read_text(encoding="utf-8")
        ed_text = ed_path.read_text(encoding="utf-8")
        self.assertLess(len(lm_text.splitlines()), 350, "live_monitor_ui.js must stay < 350 lines")
        self.assertLessEqual(len(ed_text.splitlines()), 500, "executive_dashboard.js must stay <= 500 lines")

        # Zero external CDN or remote fetch references
        external_re = re.compile(r"""(?:src|href|@import|fetch\()\s*["']https?://""", flags=re.IGNORECASE)
        self.assertIsNone(external_re.search(lm_text))
        self.assertIsNone(external_re.search(ed_text))

        # Strict escaping & offline graceful export degradation (never firing /api/... in offline mode)
        self.assertIn("escHtml(", lm_text)
        self.assertIn("if (IS_OFFLINE_STATIC)", lm_text)
        self.assertIn("crsi_live_learning_monitor_offline.json", lm_text)
        self.assertIn('handleExecDownload("/api/export/learning-monitor.json"', lm_text)

        # Inline SVG accessibility roles
        self.assertGreaterEqual(lm_text.count('role="img"'), 4)
        self.assertGreaterEqual(lm_text.count('aria-label="'), 4)

    def test_js_syntax_and_offline_null_contract_runtime(self) -> None:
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

        # Execute offline payload builder & live monitor renderer in a minimal Node DOM stub
        ed_src = (UI_ASSETS_DIR / "executive_dashboard.js").read_text(encoding="utf-8")
        lm_src = (UI_ASSETS_DIR / "live_monitor_ui.js").read_text(encoding="utf-8")
        harness = (
            "const IS_OFFLINE_STATIC = true;\n"
            "let currentState = { entries: [] };\n"
            "const els = {};\n"
            "const mkEl = () => ({ textContent: '', innerHTML: '', className: '', style: {}, value: 'ALL', classList: { toggle() {} }, addEventListener() {} });\n"
            "const document = { getElementById: (id) => (els[id] = els[id] || mkEl()) };\n"
            "function escHtml(s) { return String(s ?? '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/\"/g,'&quot;'); }\n"
            "function showToast() {}\n"
            "let downloaded = null;\n"
            "function downloadTextFile(name, text) { downloaded = { name, text }; }\n"
            "async function postAction() { return {}; }\n"
            + ed_src + "\n"
            + lm_src + "\n"
            "const sample = { entries: [\n"
            "  { id: 'SIM-1', problem_id: 'P1', verdict: 'Rejected', rationale: 'fail' },\n"
            "  { id: 'SIM-2', problem_id: 'P1', verdict: 'Accepted', rationale: 'fix' },\n"
            "  { id: 'SIM-3', problem_id: 'P2', verdict: 'Accepted', rationale: 'clean' }\n"
            "] };\n"
            "const payload = buildOfflineExecPayload(sample);\n"
            "renderExecDashboard(payload);\n"
            "handleExportLiveMonitorJson();\n"
            "console.log(JSON.stringify({\n"
            "  summary: payload.summary,\n"
            "  mon: payload.live_learning_monitor,\n"
            "  tier: els['exec-monitor-tier'].textContent,\n"
            "  provPill: els['exec-kpi-provider-null'].textContent,\n"
            "  firstTry: els['exec-kpi-first-try'].textContent,\n"
            "  nonRec: els['exec-kpi-nonrec'].textContent,\n"
            "  hasFirstTrySvg: els['exec-chart-first-try'].innerHTML.includes('<svg'),\n"
            "  hasRecSvg: els['exec-chart-recurrence'].innerHTML.includes('<svg'),\n"
            "  hasReworkSvg: els['exec-chart-rework-avoid'].innerHTML.includes('<svg'),\n"
            "  hasCatSvg: els['exec-chart-categories'].innerHTML.includes('<svg'),\n"
            "  hasObsCaveat: els['exec-chart-attribution'].innerHTML.includes('observational_only_no_causal_attribution'),\n"
            "  downloadedName: downloaded ? downloaded.name : null\n"
            "}));\n"
        )
        with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as tf2:
            tf2.write(harness)
            tmp_run = Path(tf2.name)
        try:
            res = subprocess.run([node_bin, str(tmp_run)], capture_output=True, text=True, timeout=15)
            self.assertEqual(res.returncode, 0, res.stderr)
            out = json.loads(res.stdout)
        finally:
            tmp_run.unlink(missing_ok=True)

        # Offline fallback MUST preserve strict nulls (never coerce to 0)
        self.assertIsNone(out["summary"]["repeat_rejection_count"])
        self.assertIsNone(out["summary"]["post_hoc_fix_count"])
        self.assertIsNone(out["summary"]["tokens_saved_pct"])
        prov = out["mon"]["context_and_token_boundary"]["provider_telemetry"]
        self.assertIsNone(prov["actual_total_tokens"])
        self.assertIsNone(prov["actual_cost_usd"])
        self.assertEqual(prov["status"], "not_assessable")
        self.assertEqual(out["mon"]["evidence_tier"], "dev_signal")

        # Rendered DOM assertions
        self.assertEqual(out["tier"], "evidence_tier: dev_signal")
        self.assertIn("null (not_assessable)", out["provPill"])
        self.assertIn("/", out["firstTry"])
        self.assertIn("1/1", out["nonRec"])
        self.assertTrue(out["hasFirstTrySvg"])
        self.assertTrue(out["hasRecSvg"])
        self.assertTrue(out["hasReworkSvg"])
        self.assertTrue(out["hasCatSvg"])
        self.assertTrue(out["hasObsCaveat"])
        self.assertEqual(out["downloadedName"], "crsi_live_learning_monitor_offline.json")


if __name__ == "__main__":
    unittest.main()
