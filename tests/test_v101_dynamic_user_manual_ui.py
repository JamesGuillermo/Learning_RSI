"""v1.0.1 tests: Dynamic searchable Software User Manual in crsi-ui, legend decoder, live mirror, and deep links."""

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

from crsi_kit.ui_dashboard import (
    VISUAL_GUIDE_DATA_JS_PLACEHOLDER,
    VISUAL_GUIDE_EXTRA_JS_PLACEHOLDER,
    VISUAL_GUIDE_JS_PLACEHOLDER,
    inject_dashboard_assets,
)
from crsi_kit.ui_server import UI_ASSETS_DIR, _load_index_html

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestV101DynamicUserManualUI(IsolatedCRSITestCase):
    """Verify modular dynamic Software User Manual, line caps, XSS/a11y hygiene, search, live mirror & deep links."""

    def test_modular_line_caps_zero_cdn_and_xss_a11y_hygiene(self) -> None:
        js_files = (
            "visual_guide_manual_data.js",
            "visual_guide_manual_extra.js",
            "visual_guide_ui.js",
        )
        for fname in js_files:
            path = UI_ASSETS_DIR / fname
            self.assertTrue(path.is_file(), f"Missing asset: {fname}")
            text = path.read_text(encoding="utf-8")
            lines = len(text.splitlines())
            self.assertLessEqual(lines, 450, f"{fname} exceeded 450L cap: {lines}")
            self.assertIsNone(re.search(r"""(?:src|href|@import)\s*=?\s*["']https?://""", text, re.IGNORECASE))
            self.assertIsNone(re.search(r"""fetch\(\s*["']https?://""", text, re.IGNORECASE))
            self.assertNotIn("eval(", text)
            self.assertNotIn("new Function", text)
            for m in re.finditer(r"<button\b[^>]*>", text):
                self.assertIn('type="button"', m.group(0), f"{fname} dynamic button missing type=button: {m.group(0)}")

        ui_js = (UI_ASSETS_DIR / "visual_guide_ui.js").read_text(encoding="utf-8")
        self.assertIn("escHtml(", ui_js)

        dash_lines = len((REPO_ROOT / "crsi_kit" / "ui_dashboard.py").read_text(encoding="utf-8").splitlines())
        server_lines = len((REPO_ROOT / "crsi_kit" / "ui_server.py").read_text(encoding="utf-8").splitlines())
        self.assertLessEqual(dash_lines, 500, f"ui_dashboard.py exceeded 500L cap: {dash_lines}")
        self.assertLessEqual(server_lines, 804, f"ui_server.py exceeded 804L cap: {server_lines}")

    def test_index_html_injection_chapters_and_all_21_inline_help_keys(self) -> None:
        raw_html = (UI_ASSETS_DIR / "index.html").read_text(encoding="utf-8")
        for placeholder in (
            VISUAL_GUIDE_DATA_JS_PLACEHOLDER,
            VISUAL_GUIDE_EXTRA_JS_PLACEHOLDER,
            VISUAL_GUIDE_JS_PLACEHOLDER,
        ):
            self.assertIn(placeholder, raw_html)

        self.assertIn('id="vg-manual-search"', raw_html)
        self.assertIn('aria-label="Search the CRSI Studio User Manual"', raw_html)
        self.assertIn('id="vg-match-count"', raw_html)
        self.assertIn('id="vg-expand-all"', raw_html)
        self.assertIn('id="vg-collapse-all"', raw_html)
        self.assertIn('id="visual-guide-legend"', raw_html)

        for chap in ("ALL", "legend", "topbar", "overview", "scoreboard", "proof", "codemap", "convo", "classic"):
            self.assertIn(f'data-vg-filter="{chap}"', raw_html, f"Missing chapter filter button: {chap}")

        expected_help_keys = (
            "health_card",
            "live_monitor",
            "chart_first_try",
            "chart_recurrence",
            "chart_rework_avoid",
            "chart_attribution",
            "memory_scoreboard",
            "hardened_skills",
            "story_table",
            "active_guardrails",
            "short_takeaways",
            "proof_approvals",
            "approval_queue",
            "data_ownership",
            "code_map",
            "arch_plan_map",
            "arch_diagram",
            "session_notes",
            "classic_pipeline",
            "risk_advisor",
            "saved_lessons",
        )
        for key in expected_help_keys:
            self.assertIn(f'data-help-key="{key}"', raw_html, f"Missing inline ? explainer: {key}")

        rendered = _load_index_html("test-token-v101").decode("utf-8")
        for placeholder in (
            VISUAL_GUIDE_DATA_JS_PLACEHOLDER,
            VISUAL_GUIDE_EXTRA_JS_PLACEHOLDER,
            VISUAL_GUIDE_JS_PLACEHOLDER,
        ):
            self.assertNotIn(placeholder, rendered)
        self.assertIn("MANUAL_COLOR_LEGEND", rendered)
        self.assertIn("MANUAL_ENTRIES_CORE", rendered)
        self.assertIn("MANUAL_ENTRIES_EXTRA", rendered)
        self.assertIn("Open in User Manual →", rendered)

    def test_node_dom_manual_render_search_live_mirror_and_deep_link(self) -> None:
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
            chk = subprocess.run([node_bin, "--check", str(tmp_js)], capture_output=True, text=True, timeout=15)
            self.assertEqual(chk.returncode, 0, chk.stderr)
        finally:
            tmp_js.unlink(missing_ok=True)

        data_js = (UI_ASSETS_DIR / "visual_guide_manual_data.js").read_text(encoding="utf-8")
        extra_js = (UI_ASSETS_DIR / "visual_guide_manual_extra.js").read_text(encoding="utf-8")
        ui_js = (UI_ASSETS_DIR / "visual_guide_ui.js").read_text(encoding="utf-8")

        smoke_js = (
            "function escHtml(v){return String(v==null?'':v).replace(/&/g,'&amp;').replace(/</g,'&lt;')"
            ".replace(/>/g,'&gt;').replace(/\"/g,'&quot;').replace(/'/g,'&#39;');}\n"
            "let activeTab='executive';\n"
            "let currentState={project_name:'Demo<script>alert(1)</script>',project_root:'C:/secret/path',"
            "status:{stacks:['python'],snapshot:{active:false},cross_project_lessons:[{id:'G1'}]},"
            "entries:[{verdict:'Accepted'},{verdict:'Rejected'}],events:[{stage:'decision'}],live_diffs:[],"
            "pipeline:{decision:{status:'accepted',summary:'SIM-0241 Accepted'}}};\n"
            "let execDashboardData={health_card:{verdict:'PASS',source:'derived'},"
            "live_learning_monitor:{evidence_tier:'dev_signal',"
            "first_try_acceptance:{overall:{display:'9/10 (90.0%)'},rolling_series:[{id:'SIM-1'}],window_size:10},"
            "failure_signature_recurrence:{distinct_signatures:4,resolved_count:3,open_count:1},"
            "aligned_ledger_metrics:{post_hoc_rework_display:'1/10 (10.0%)',repeat_rejection_avoidance_display:'5/5 (100.0%)'},"
            "memory_attribution:{rules:{project_active:6},gists_active:12}},"
            "memory_scoreboard:{mcp_events_attached:true,fleet:{avg:67.0,scored_count:15,unscored_count:322,compile_candidate_count:2}},"
            "hardened_skills:{count:1},story_rows:[{id:'SIM-1'}],rules:[{rule_id:'R1'}],"
            "gists:[{id:'G1',open_question:'Check?'}]};\n"
            "let lastMemoryScoreData=null;\n"
            "let archGraphData={summary:{module_count:64,edge_count:228,circular_pair_count:7},active_plan:{current_phase:'12.4'}};\n"
            "let convoData={total_project:5,total_global:11};\n"
            "let proofScorecardData={anti_survivorship:{eligible_runs:8,timeout_count:0,excluded_count:0}};\n"
            "let proofQueueData={pending_count:1,verified_count:4};\n"
            "let proofOwnershipData={records:{local_rules:[{id:'R1'}],gists:[{id:'G1'}]}};\n"
            "function setMainTab(t){activeTab=t;}\n"
            "const els={}; let scrolledId='';\n"
            "function mkEl(id){return {id,innerHTML:'',textContent:'',value:'',style:{},dataset:{},attrs:{},"
            "classList:{set:new Set(),toggle(c,f){if(f)this.set.add(c);else this.set.delete(c);},"
            "add(c){this.set.add(c);},remove(c){this.set.delete(c);}},"
            "setAttribute(k,v){this.attrs[k]=v;},addEventListener(){},"
            "scrollIntoView(){scrolledId=this.id;},remove(){delete els[this.id];},"
            "closest(){return this;},insertAdjacentElement(_p,node){els[node.id]=node;},parentElement:null};}\n"
            "['visual-guide-sections','visual-guide-legend','vg-manual-search','vg-match-count','vg-expand-all',"
            "'vg-collapse-all','tab-pane-guide','tab-btn-guide','project-path','privacy-path-toggle'"
            "].forEach(id=>{els[id]=mkEl(id);});\n"
            "global.window={location:{search:'?demo_header=1'}};\n"
            "global.localStorage={getItem(){return null;},setItem(){}};\n"
            "global.document={getElementById:(id)=>els[id]||null,querySelectorAll:()=>[],addEventListener(){},"
            "createElement:()=>mkEl('dyn')};\n"
            + data_js + "\n" + extra_js + "\n" + ui_js + "\n"
            "const secHtml=els['visual-guide-sections'].innerHTML;\n"
            "const legHtml=els['visual-guide-legend'].innerHTML;\n"
            "['Verified Memory Scoreboard','Recent Runs at a Glance','Active Do / Avoid Guardrails',"
            "'Short Takeaways (Gists)','Pass vs. Rollback Trend','Did Past Mistakes Come Back?',"
            "'Avoided Repeat Mistakes','What the System Remembers','Verified Scorecard',"
            "'Pending Cross-Project Lessons','Your Data &amp; Privacy Controls','Plan Progress Map',"
            "'Local Architecture Diagram','Session Notes','Step-by-Step Safety Loop','Pre-Edit Risk Check',"
            "'Saved Lessons History'].forEach(t=>{if(!secHtml.includes(t)) throw new Error('Missing manual entry: '+t);});\n"
            "if(!legHtml.includes('Master Color, Line &amp; Badge Legend Decoder')) throw new Error('Missing color legend');\n"
            "if(!legHtml.includes('Unscored (null)')) throw new Error('Missing dashed null legend');\n"
            "if(!secHtml.includes('mcp_events_attached: true') || !secHtml.includes('15 scored / 322 unscored')) throw new Error('Missing live scoreboard mirror');\n"
            "if(!secHtml.includes('64 modules') || !secHtml.includes('228 edges')) throw new Error('Missing live arch mirror');\n"
            "if(secHtml.includes('<script>alert(1)</script>')) throw new Error('XSS not escaped in live mirror');\n"
            "if(!secHtml.includes('&lt;script&gt;alert(1)&lt;/script&gt;')) throw new Error('Expected escaped live project name');\n"
            "if(els['project-path'].textContent.includes('C:/secret/path')) throw new Error('Leaked local path');\n"
            "for (const q of ['Wilson','Gists','amber','Circular','post-hoc','Hide Local Path','null']) {\n"
            "  visualGuideSearch=q; renderVisualGuide();\n"
            "  if(!els['vg-match-count'].textContent.match(/Showing [1-9]/)) throw new Error('Search returned 0 for '+q);\n"
            "}\n"
            "const fakeBtn=mkEl('qbtn'); fakeBtn.dataset={helpKey:'story_table'};\n"
            "fakeBtn.parentElement=mkEl('parent'); fakeBtn.closest=()=>fakeBtn;\n"
            "toggleInlineHelp(fakeBtn);\n"
            "const pop=els['inline-help-pop-story_table'];\n"
            "if(!pop || !pop.innerHTML.includes('Open in User Manual →')) throw new Error('Inline popover missing deep-link');\n"
            "els['vg-entry-story_table']=mkEl('vg-entry-story_table');\n"
            "visualGuideSearch='zzzz_no_match'; visualGuideFilter='proof';\n"
            "openUserManualEntry('story_table');\n"
            "if(activeTab!=='guide') throw new Error('Deep link did not switch to guide tab');\n"
            "if(visualGuideSearch!=='' || visualGuideFilter!=='ALL') throw new Error('Deep link did not reset filters');\n"
            "if(!visualGuideExpanded.has('story_table')) throw new Error('Deep link did not expand entry');\n"
            "if(scrolledId!=='vg-entry-story_table') throw new Error('Deep link did not scroll to target');\n"
            "console.log('V101_MANUAL_SMOKE_OK');\n"
        )
        with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as tf_smoke:
            tf_smoke.write(smoke_js)
            tmp_smoke = Path(tf_smoke.name)
        try:
            proc = subprocess.run(
                [node_bin, str(tmp_smoke)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("V101_MANUAL_SMOKE_OK", proc.stdout)
        finally:
            tmp_smoke.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
