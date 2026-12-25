"""v1.0.0 Cycle 1 tests: Built-in crsi-ui Visual Guide, inline ? explainers, privacy header, and AGENTS rule."""

from __future__ import annotations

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

from crsi_kit.ui_dashboard import VISUAL_GUIDE_JS_PLACEHOLDER, inject_dashboard_assets
from crsi_kit.ui_server import UI_ASSETS_DIR, _load_index_html

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestV100VisualGuideUI(IsolatedCRSITestCase):
    """Verify Option A Visual Guide tab, inline ? explainers, XSS safety, and AGENTS MCP rule."""

    def test_visual_guide_module_size_zero_cdn_and_xss_safety(self) -> None:
        js_path = UI_ASSETS_DIR / "visual_guide_ui.js"
        self.assertTrue(js_path.is_file(), "Missing crsi_kit/ui_assets/visual_guide_ui.js")
        js_text = js_path.read_text(encoding="utf-8")
        line_count = len(js_text.splitlines())
        self.assertLessEqual(line_count, 450, f"visual_guide_ui.js exceeded 450L cap: {line_count}")

        # Zero external CDN or fetch URLs
        self.assertIsNone(re.search(r"""(?:src|href|@import)\s*=?\s*["']https?://""", js_text, re.IGNORECASE))
        self.assertIsNone(re.search(r"""fetch\(\s*["']https?://""", js_text, re.IGNORECASE))

        # Uses escHtml() consistently and never calls eval / new Function
        self.assertIn("escHtml(", js_text)
        self.assertNotIn("eval(", js_text)
        self.assertNotIn("new Function", js_text)

        # Every dynamic <button> specifies type="button"
        for match in re.finditer(r"<button\b[^>]*>", js_text):
            self.assertIn('type="button"', match.group(0), f"Dynamic button missing type=button: {match.group(0)}")

    def test_index_html_injection_and_all_six_visual_guide_sections(self) -> None:
        raw_html = (UI_ASSETS_DIR / "index.html").read_text(encoding="utf-8")
        self.assertIn(VISUAL_GUIDE_JS_PLACEHOLDER, raw_html)
        self.assertIn('id="tab-btn-guide"', raw_html)
        self.assertIn('id="tab-pane-guide"', raw_html)
        self.assertIn('id="privacy-path-toggle"', raw_html)

        # Inline ? explainer buttons on key panels
        for help_key in (
            "health_card",
            "live_monitor",
            "memory_scoreboard",
            "hardened_skills",
            "proof_approvals",
            "code_map",
            "session_notes",
            "classic_pipeline",
        ):
            self.assertIn(f'data-help-key="{help_key}"', raw_html, f"Missing inline ? explainer for {help_key}")

        rendered = _load_index_html("test-session-token").decode("utf-8")
        self.assertNotIn(VISUAL_GUIDE_JS_PLACEHOLDER, rendered)
        self.assertIn("VISUAL_GUIDE_SECTIONS", rendered)
        self.assertIn("mcp_events_attached: true", rendered)
        self.assertIn("Unscored (null)", rendered)
        self.assertIn("compile_ready", rendered.lower())
        self.assertIn("demo_header", rendered)

    def test_visual_guide_js_node_syntax_and_dom_render_smoke(self) -> None:
        node_bin = shutil.which("node")
        if node_bin is None:
            self.skipTest("node is not installed in this environment")

        rendered = inject_dashboard_assets((UI_ASSETS_DIR / "index.html").read_text(encoding="utf-8"), UI_ASSETS_DIR)
        scripts = re.findall(r"<script>(.*?)</script>", rendered, flags=re.DOTALL)
        self.assertTrue(scripts)

        with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as tf:
            tf.write("\n".join(scripts))
            tmp_js = Path(tf.name)
        try:
            chk = subprocess.run(
                [node_bin, "--check", str(tmp_js)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15,
            )
            self.assertEqual(chk.returncode, 0, chk.stderr)
        finally:
            tmp_js.unlink(missing_ok=True)

        # Lightweight Node smoke test verifying VISUAL_GUIDE_SECTIONS rendering and XSS escaping
        vg_js = (UI_ASSETS_DIR / "visual_guide_ui.js").read_text(encoding="utf-8")
        smoke_script = (
            "function escHtml(v){return String(v==null?'':v).replace(/&/g,'&amp;').replace(/</g,'&lt;')"
            ".replace(/>/g,'&gt;').replace(/\"/g,'&quot;').replace(/'/g,'&#39;');}\n"
            "let activeTab='executive'; let currentState={project_name:'Demo<Proj>',project_root:'C:/hidden'};\n"
            "function setMainTab(t){activeTab=t;}\n"
            "const els={};\n"
            "function mkEl(id){return {id,innerHTML:'',textContent:'',style:{},dataset:{},attrs:{},"
            "classList:{toggle(){},add(){},remove(){}},setAttribute(k,v){this.attrs[k]=v;},"
            "addEventListener(){},scrollIntoView(){}};}\n"
            "['visual-guide-sections','tab-pane-guide','tab-btn-guide','project-path','privacy-path-toggle'"
            "].forEach(id=>{els[id]=mkEl(id);});\n"
            "global.window={location:{search:'?demo_header=1'}};\n"
            "global.localStorage={getItem(){return null;},setItem(){}};\n"
            "global.document={getElementById:(id)=>els[id]||null,querySelectorAll:()=>[],addEventListener(){}};\n"
            + vg_js
            + "\nif(VISUAL_GUIDE_SECTIONS.length!==6) throw new Error('expected 6 sections');\n"
            "if(!els['visual-guide-sections'].innerHTML.includes('Verified Memory Scoreboard')) throw new Error('missing scoreboard guide');\n"
            "if(!els['project-path'].textContent.includes('privacy-safe header')) throw new Error('privacy header not active');\n"
            "if(els['project-path'].textContent.includes('C:/hidden')) throw new Error('leaked host path');\n"
            "console.log('VG_SMOKE_OK');\n"
        )
        proc = subprocess.run(
            [node_bin, "-e", smoke_script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("VG_SMOKE_OK", proc.stdout)

    def test_agents_md_permanently_enforces_mcp_self_dogfooding(self) -> None:
        agents_text = (REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("crsi_orient", agents_text)
        self.assertIn("crsi_retrieve", agents_text)
        self.assertIn("crsi-mcp", agents_text)
        self.assertIn("Verified Memory Scoreboard", agents_text)


if __name__ == "__main__":
    unittest.main()
