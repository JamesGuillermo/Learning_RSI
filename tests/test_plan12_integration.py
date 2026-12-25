"""Plan 12 — Wave 3 (Phase 12.3) End-to-End Integration Test Suite.

Verifies all Wave 3 wiring cleanly with 100% CRSI_HOME isolation:
1. `pyproject.toml` exposes `crsi-mcp = "crsi_kit.mcp_server:main"`.
2. `setup_wizard --install-mcp` safely merges `crsi-mcp` into `mcp_config.json` with backup,
   handles empty existing files, and refreshes global `crsi-sim-protocol.md` (`trigger: always_on`).
3. Blank-workspace `crsi_orient` creates zero stray files; initialized `crsi_retrieve` logs traces.
4. `crsi-run` (`evaluate_and_select` and `evaluate_worktree_session`) automatically triggers
   code-only `memory_outcome.record_verified_outcome` from `.crsi_local/retrieval_trace.jsonl`.
5. Live `skill_registry` wiring inside `crsi_skills` MCP tool + `compile_candidates` in `crsi_orient`.
6. Honest Verified Memory Scoreboard in `live_learning_monitor`, `/api/dashboard`, and `memory_scores_ui.js`.
"""

from __future__ import annotations

import contextlib
import http.client
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading
import unittest

try:
    from tests._test_isolation import IsolatedCRSITestCase
except ImportError:
    from _test_isolation import IsolatedCRSITestCase

from crsi_kit.git_isolation import create_worktree_session, evaluate_worktree_session
from crsi_kit.live_learning_monitor import build_live_learning_monitor
from crsi_kit.loop_runner import evaluate_and_select, snapshot_baseline
from crsi_kit.mcp_tools import crsi_orient, crsi_retrieve, crsi_skills
from crsi_kit.memory_outcome import build_memory_scoreboard, get_memory_score, verify_outcome_chain
from crsi_kit.rule_store import approve_rule, propose_rule
from crsi_kit.setup_wizard import get_status as wizard_get_status, install_mcp_config, main as wizard_main
from crsi_kit.sim_store import append_entry, init_ledger
from crsi_kit.skill_registry import harden_skill
from crsi_kit.ui_dashboard import MEMORY_SCORES_JS_PLACEHOLDER, collect_dashboard_payload, inject_dashboard_assets
from crsi_kit.ui_server import SESSION_COOKIE_NAME, UI_ASSETS_DIR, _load_index_html, create_server

REPO_ROOT = Path(__file__).resolve().parent.parent


def _http_get(host: str, port: int, path: str, headers: dict[str, str]) -> tuple[int, bytes]:
    conn = http.client.HTTPConnection(host, port, timeout=5)
    try:
        conn.request("GET", path, headers=headers)
        resp = conn.getresponse()
        return resp.status, resp.read()
    finally:
        conn.close()


def _write_passing_eval(project_dir: Path, score: float = 1.0) -> str:
    eval_script = project_dir / "mini_eval.py"
    payload = json.dumps({
        "schema": "crsi.eval.v1",
        "score": score,
        "passed": True,
        "evaluator_type": "deterministic",
        "eval_role": "dev_signal",
        "checks": [{"name": "mini", "passed": True, "detail": "ok", "blocking": False}],
        "summary": "mini eval ok",
        "blocking_failures": [],
    })
    eval_script.write_text(f"print({payload!r})\n", encoding="utf-8")
    return "python mini_eval.py"


class TestPlan12Integration(IsolatedCRSITestCase):
    def test_pyproject_exposes_crsi_mcp_console_script(self) -> None:
        pyproject_text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('crsi-mcp = "crsi_kit.mcp_server:main"', pyproject_text)

    def test_setup_wizard_install_mcp_safe_merge_backup_and_rule_refresh(self) -> None:
        cfg_dir = self.isolated_home / ".gemini" / "config"
        cfg_dir.mkdir(parents=True, exist_ok=True)
        cfg_path = cfg_dir / "mcp_config.json"
        cfg_path.write_text(
            json.dumps({"mcpServers": {"other-server": {"command": "other", "args": ["--flag"]}}, "extraKey": True}),
            encoding="utf-8",
        )

        res = install_mcp_config(home_dir=self.isolated_home)
        self.assertEqual(res["server_name"], "crsi-mcp")
        self.assertEqual(res["server_count"], 2)
        self.assertIsNotNone(res["backup"])
        self.assertTrue(Path(str(res["backup"])).is_file())

        merged = json.loads(cfg_path.read_text(encoding="utf-8"))
        self.assertTrue(merged["extraKey"])
        self.assertIn("other-server", merged["mcpServers"])
        self.assertEqual(merged["mcpServers"]["crsi-mcp"], {"command": "crsi-mcp", "args": []})

        rule_path = cfg_dir / "rules" / "crsi-sim-protocol.md"
        self.assertTrue(rule_path.is_file())
        rule_text = rule_path.read_text(encoding="utf-8")
        self.assertIn("trigger: always_on", rule_text)
        self.assertNotIn("Inspect sim_ledger.json", rule_text)

        st = wizard_get_status(home_dir=self.isolated_home, probe=False)
        self.assertTrue(st["mcp_configured"])

        # Empty existing mcp_config.json must also merge cleanly via CLI flag
        cfg_path.write_text("", encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            rc = wizard_main(["--install-mcp"])
        self.assertEqual(rc, 0)
        remerged = json.loads(cfg_path.read_text(encoding="utf-8"))
        self.assertIn("crsi-mcp", remerged["mcpServers"])

    def test_e2e_blank_orient_retrieve_crsi_run_hook_dashboard_and_skills(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            blank_dir = tmp_root / "blank_ws"
            blank_dir.mkdir()

            # 1. Blank workspace orient leaves zero stray files
            blank_orient = crsi_orient("bootstrap python test", workspace_dir=blank_dir, home_dir=self.isolated_home)
            self.assertEqual(blank_orient["mode"], "global")
            self.assertFalse(blank_orient["initialized_project"])
            self.assertEqual(list(blank_dir.rglob("*")), [])

            # 2. Initialized project before MCP retrieve -> mcp_events_attached is False, rules unscored
            proj = tmp_root / "proj_e2e"
            proj.mkdir()
            init_ledger(proj, project_name="proj_e2e")
            (proj / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
            eval_cmd = _write_passing_eval(proj, score=1.0)
            append_entry(
                proj / "sim_ledger.json",
                {
                    "problem_id": "INIT_BASELINE",
                    "model": "TestModel",
                    "context": "seed baseline",
                    "target": "app.py",
                    "rationale": "initial baseline",
                    "predicted_outcome": "pass",
                    "observed_outcome": "ok",
                    "baseline_score": 1.0,
                    "candidate_score": 1.0,
                    "verdict": "Baseline",
                },
            )

            rule = propose_rule(
                proj,
                when="updating app.py configuration values",
                action_do="keep VALUE positive and run mini_eval",
                action_avoid="skipping deterministic evaluation",
                because="verified invariant",
                source_refs=["SIM-0001"],
            )
            approve_rule(proj, rule["rule_id"], review_note="approved", promote_global=False, home_dir=self.isolated_home)
            rule_id = rule["rule_id"]

            pre_score = get_memory_score(proj, rule_id)
            self.assertIsNone(pre_score["verified_score"])
            self.assertEqual(pre_score["status"], "unscored")
            pre_mon = build_live_learning_monitor(proj, home_dir=self.isolated_home)
            self.assertFalse(pre_mon["ext_plan12_hooks"]["mcp_events_attached"])

            # 3. Sparse retrieve logs trace; 3 verified crsi-run cycles auto-score rule to compile_ready
            ret = crsi_retrieve("updating app.py configuration values", k=3, workspace_dir=proj, home_dir=self.isolated_home)
            self.assertTrue(ret["trace_logged"])
            self.assertIn(rule_id, ret["memory_ids"])

            for idx in range(1, 4):
                snapshot_baseline(proj, ["app.py"], eval_cmd, replace=True)
                (proj / "app.py").write_text(f"VALUE = {idx + 1}\n", encoding="utf-8")
                res = evaluate_and_select(
                    proj,
                    problem_id=f"INTEGRATION_WIN_{idx}",
                    model="TestModel",
                    rationale=f"verified pass {idx}",
                    predicted_outcome="pass",
                    gate="no-regress",
                    global_log=False,
                    home_dir=self.isolated_home,
                )
                self.assertEqual(res["verdict"], "Accepted", res.get("sim_entry"))

            chain = verify_outcome_chain(proj, raise_on_error=True)
            self.assertTrue(chain["valid"])
            self.assertEqual(chain["count"], 3)

            post_score = get_memory_score(proj, rule_id)
            self.assertIsNotNone(post_score["verified_score"])
            self.assertGreaterEqual(post_score["verified_score"], 85.0)
            self.assertEqual(post_score["verified_uses"], 3)
            self.assertTrue(post_score["compile_candidate"])

            # 4. crsi_orient auto-surfaces compile_candidates
            orient_after = crsi_orient("updating app.py configuration", workspace_dir=proj, home_dir=self.isolated_home)
            self.assertIn(rule_id, orient_after.get("compile_candidates") or [])

            # 5. Harden a procedural skill and invoke it live through crsi_skills MCP tool
            ledger_entries = json.loads((proj / "sim_ledger.json").read_text(encoding="utf-8"))["entries"]
            accepted_ids = [e["id"] for e in ledger_entries if e.get("verdict") == "Accepted"][:3]
            skill_code = (
                "import json, os\n"
                "args = json.loads(os.environ.get('CRSI_SKILL_ARGS_JSON', '{}'))\n"
                "print(json.dumps({'ok': True, 'echo': args.get('tag', 'none')}))\n"
            )
            test_code = (
                "import json, os, subprocess, sys, unittest\n"
                "class T(unittest.TestCase):\n"
                "    def test_run(self):\n"
                "        p = subprocess.run([sys.executable, 'check_echo.py'], capture_output=True, text=True, check=True)\n"
                "        self.assertTrue(json.loads(p.stdout)['ok'])\n"
            )
            harden_skill(
                "check_echo",
                "Echo verified tag as JSON",
                skill_code,
                test_code,
                accepted_ids,
                project_dir=proj,
                scope="project",
                home_dir=self.isolated_home,
                entry_args={"tag": "string"},
            )
            listed = crsi_skills("list", workspace_dir=proj, home_dir=self.isolated_home)
            self.assertTrue(listed["available"])
            self.assertEqual(listed["count"], 1)
            self.assertEqual(listed["skills"][0]["skill_id"], "check_echo")

            ran = crsi_skills("run", skill_id="check_echo", args={"tag": "wave3"}, workspace_dir=proj, home_dir=self.isolated_home)
            self.assertTrue(ran["available"])
            self.assertTrue(ran["ok"])
            self.assertEqual(ran["result"]["parsed_output"], {"ok": True, "echo": "wave3"})

            # 6. Live /api/dashboard & /api/dashboard/learning-monitor payload verification
            server = create_server(proj, port=0, home_dir=self.isolated_home, probe=False, poll_interval=0.05)
            thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
            thread.start()
            host, port = str(server.server_address[0]), int(server.server_address[1])
            try:
                headers = {
                    "Cookie": f"{SESSION_COOKIE_NAME}={server.cookie_token}",
                    "Origin": f"http://127.0.0.1:{port}",
                    "Sec-Fetch-Site": "same-origin",
                    "X-CRSI-Token": server.session_token,
                }
                code, body = _http_get(host, port, "/api/dashboard", headers)
                self.assertEqual(code, 200)
                dash = json.loads(body.decode("utf-8"))
                sb = dash["memory_scoreboard"]
                self.assertTrue(sb["chain_valid"])
                self.assertTrue(sb["mcp_events_attached"])
                self.assertIsNotNone(sb["fleet"]["avg"])
                self.assertIsNotNone(sb["fleet"]["median"])
                self.assertGreaterEqual(sb["fleet"]["scored_count"], 1)
                self.assertIn("unscored_count", sb["fleet"])
                self.assertEqual(dash["hardened_skills"]["count"], 1)
                self.assertTrue(dash["live_learning_monitor"]["ext_plan12_hooks"]["mcp_events_attached"])
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=3)

    def test_worktree_evaluate_triggers_code_only_outcome_hook(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "wt_repo"
            repo.mkdir()
            for cmd in (
                ["git", "init"],
                ["git", "config", "user.email", "test@example.com"],
                ["git", "config", "user.name", "Test User"],
            ):
                subprocess.run(cmd, cwd=str(repo), capture_output=True, check=True)
            init_ledger(repo, project_name="wt_repo")
            (repo / "mod.py").write_text("X = 1\n", encoding="utf-8")
            eval_cmd = _write_passing_eval(repo, score=1.0)
            append_entry(
                repo / "sim_ledger.json",
                {
                    "problem_id": "SEED_MEM",
                    "model": "TestModel",
                    "context": "seed",
                    "target": "mod.py",
                    "rationale": "baseline seed",
                    "predicted_outcome": "pass",
                    "observed_outcome": "ok",
                    "baseline_score": 1.0,
                    "candidate_score": 1.0,
                    "verdict": "Accepted",
                },
            )
            subprocess.run(["git", "add", "."], cwd=str(repo), capture_output=True, check=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=str(repo), capture_output=True, check=True)

            ret = crsi_retrieve("baseline seed", k=3, workspace_dir=repo, home_dir=self.isolated_home)
            self.assertTrue(ret["trace_logged"])
            self.assertIn("SIM-0001", ret["memory_ids"])

            ctrl = Path(tmp) / "ctrl"
            wt_state = create_worktree_session(repo, eval_cmd, controller_dir=ctrl)
            wt_path = Path(wt_state["worktree_path"])
            (wt_path / "mod.py").write_text("X = 2\n", encoding="utf-8")

            res = evaluate_worktree_session(
                repo,
                problem_id="WT_OUTCOME_HOOK",
                model="TestModel",
                rationale="worktree update",
                predicted_outcome="pass",
                gate="no-regress",
                global_log=False,
                home_dir=self.isolated_home,
                controller_dir=ctrl,
            )
            self.assertEqual(res["verdict"], "Accepted", res.get("sim_entry"))

            sb = build_memory_scoreboard(repo, home_dir=self.isolated_home)
            self.assertEqual(sb["outcome_event_count"], 1)
            self.assertTrue(sb["mcp_events_attached"])
            scored = get_memory_score(repo, "SIM-0001")
            self.assertEqual(scored["verified_uses"], 1)
            self.assertIsNotNone(scored["verified_score"])

    def test_memory_scores_ui_asset_caps_hygiene_and_js_runtime(self) -> None:
        js_path = UI_ASSETS_DIR / "memory_scores_ui.js"
        self.assertTrue(js_path.is_file())
        js_text = js_path.read_text(encoding="utf-8")
        self.assertLessEqual(len(js_text.splitlines()), 350)
        self.assertIn("escHtml(", js_text)
        self.assertIn('role="img"', js_text)
        self.assertIn('aria-label="', js_text)
        external_re = re.compile(r"""(?:src|href|@import|fetch\()\s*["']https?://""", flags=re.IGNORECASE)
        self.assertIsNone(external_re.search(js_text))

        rendered = _load_index_html("plan12-test-token").decode("utf-8")
        self.assertNotIn(MEMORY_SCORES_JS_PLACEHOLDER, rendered)
        for marker in (
            "exec-memory-scoreboard-panel",
            "exec-ms-kpi-avg",
            "exec-ms-kpi-median",
            "exec-ms-kpi-counts",
            "exec-ms-kpi-skills",
            "exec-ms-mcp-badge",
            "renderMemoryScoreboard",
        ):
            self.assertIn(marker, rendered)

        node_bin = shutil.which("node")
        if node_bin is None:
            return

        full_html = inject_dashboard_assets((UI_ASSETS_DIR / "index.html").read_text(encoding="utf-8"), UI_ASSETS_DIR)
        scripts = re.findall(r"<script>(.*?)</script>", full_html, flags=re.DOTALL)
        with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as tf:
            tf.write("\n".join(scripts))
            tmp_js = Path(tf.name)
        try:
            proc = subprocess.run([node_bin, "--check", str(tmp_js)], capture_output=True, text=True, encoding="utf-8", timeout=15)
            self.assertEqual(proc.returncode, 0, proc.stderr)
        finally:
            tmp_js.unlink(missing_ok=True)

        # Verify runtime DOM rendering of Honest Verified Memory Scoreboard
        harness = (
            "const els = {};\n"
            "const mkEl = () => ({ textContent: '', innerHTML: '', className: '', value: 'ALL', addEventListener() {} });\n"
            "const document = { getElementById: (id) => (els[id] = els[id] || mkEl()) };\n"
            "function escHtml(s) { return String(s ?? '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/\"/g,'&quot;'); }\n"
            + js_text + "\n"
            "renderMemoryScoreboard({\n"
            "  memory_scoreboard: {\n"
            "    chain_valid: true, outcome_event_count: 3, mcp_events_attached: true,\n"
            "    fleet: { avg: 85.8, median: 87.0, scored_count: 2, unscored_count: 1, total_count: 3, compile_candidate_count: 1 },\n"
            "    compile_candidates: ['RULE-0001'],\n"
            "    memories: [\n"
            "      { memory_id: 'RULE-0001', label: 'Rule one', verified_score: 91.2, verified_uses: 3, status: 'compile_ready', compile_candidate: true, regressions: 0 },\n"
            "      { memory_id: 'SIM-0002', label: 'New memory', verified_score: null, verified_uses: 0, status: 'unscored', compile_candidate: false, regressions: 0 }\n"
            "    ]\n"
            "  },\n"
            "  hardened_skills: { count: 1, skills: [{ skill_id: 'check_echo', version: '1.0.0', scope: 'project', read_only: true, summary: 'Echo JSON', source_count: 3 }] }\n"
            "});\n"
            "console.log(JSON.stringify({\n"
            "  avg: els['exec-ms-kpi-avg'].textContent,\n"
            "  median: els['exec-ms-kpi-median'].textContent,\n"
            "  counts: els['exec-ms-kpi-counts'].textContent,\n"
            "  skills: els['exec-ms-kpi-skills'].textContent,\n"
            "  mcp: els['exec-ms-mcp-badge'].textContent,\n"
            "  hasSvg: els['exec-memory-scores-chart'].innerHTML.includes('<svg'),\n"
            "  hasUnscoredRow: els['exec-memory-scores-tbody'].innerHTML.includes('Unscored (null)'),\n"
            "  hasSkillCard: els['exec-hardened-skills-list'].innerHTML.includes('check_echo')\n"
            "}));\n"
        )
        with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as tf2:
            tf2.write(harness)
            tmp_run = Path(tf2.name)
        try:
            res = subprocess.run([node_bin, str(tmp_run)], capture_output=True, text=True, encoding="utf-8", timeout=15)
            self.assertEqual(res.returncode, 0, res.stderr)
            out = json.loads(res.stdout)
        finally:
            tmp_run.unlink(missing_ok=True)

        self.assertEqual(out["avg"], "85.8")
        self.assertEqual(out["median"], "87.0")
        self.assertEqual(out["counts"], "2 scored · 1 unscored")
        self.assertEqual(out["skills"], "1 hardened · 1 ready")
        self.assertEqual(out["mcp"], "mcp_events_attached: true")
        self.assertTrue(out["hasSvg"])
        self.assertTrue(out["hasUnscoredRow"])
        self.assertTrue(out["hasSkillCard"])

    def test_collect_dashboard_payload_includes_scoreboard_and_skills_keys(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "empty_dash"
            proj.mkdir()
            payload = collect_dashboard_payload(proj, home_dir=self.isolated_home)
            self.assertIn("memory_scoreboard", payload)
            self.assertIn("hardened_skills", payload)
            self.assertFalse(payload["memory_scoreboard"]["mcp_events_attached"])
            self.assertIsNone(payload["memory_scoreboard"]["fleet"]["avg"])
            self.assertIsNone(payload["memory_scoreboard"]["fleet"]["median"])


if __name__ == "__main__":
    unittest.main()
