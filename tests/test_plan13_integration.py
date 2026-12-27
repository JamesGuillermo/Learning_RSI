"""Plan 13 Wave 3 (Phase 13.3) Full End-to-End Integration Tests.

Verifies live wiring across CLI, MCP (`crsi_orient`, `crsi_skills`),
`loop_runner` post-evaluate hook, `crsi-ui` (`collect_dashboard_payload`),
`handoff`, and global rules — strictly isolated under temp `CRSI_HOME`.
"""

from __future__ import annotations

from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

from crsi_kit import mcp_tools, setup_wizard, sim_cli
from crsi_kit.handoff import build_handoff_bundle, load_handoff_state, render_handoff_prompt, save_handoff_state
from crsi_kit.init_project import _render_rule_body
from crsi_kit.loop_runner import run_cycle
from crsi_kit.sim_store import append_entry, init_ledger
from crsi_kit.skill_lifecycle import load_lifecycle_store, save_lifecycle_store
from crsi_kit.ui_dashboard import collect_dashboard_payload, inject_dashboard_assets
from crsi_kit.user_taste import estimate_tokens, update_user_taste


def _make_eval_script(project_dir: Path) -> str:
    eval_path = project_dir / "eval_suite" / "eval.py"
    eval_path.parent.mkdir(parents=True, exist_ok=True)
    eval_path.write_text(
        "import json\n"
        "from pathlib import Path\n"
        "txt = (Path(__file__).resolve().parent.parent / 'app.py').read_text(encoding='utf-8')\n"
        "ok = 'VALUE = 2' in txt\n"
        "score = 1.0 if ok else 0.5\n"
        "print(json.dumps({'schema': 'crsi.eval.v1', 'score': score, 'passed': ok, "
        "'evaluator_type': 'deterministic', 'eval_role': 'dev_signal', "
        "'checks': [{'name': 'val', 'passed': ok, 'detail': 'ok', 'blocking': False}], "
        "'blocking_failures': [], 'summary': f'score={score}'}))\n",
        encoding="utf-8",
    )
    return f"{sys.executable} eval_suite/eval.py"


def _seed_project(project_dir: Path) -> tuple[str, list[str]]:
    init_ledger(project_dir, project_name="demo_p13")
    (project_dir / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    ledger = project_dir / "sim_ledger.json"
    append_entry(
        ledger,
        {
            "problem_id": "FIX_VAL",
            "context": "Plan 13 integration test",
            "target": "app.py",
            "model": "test-model",
            "rationale": "Wrong hardcoded fallback caused failure",
            "predicted_outcome": "score=1.0",
            "observed_outcome": "score=0.5",
            "baseline_score": 0.5,
            "candidate_score": 0.5,
            "verdict": "Rejected",
        },
    )
    acc_ids: list[str] = []
    for idx in (1, 2):
        ent = append_entry(
            ledger,
            {
                "problem_id": "FIX_VAL",
                "context": "Plan 13 integration test",
                "target": "app.py",
                "model": "test-model",
                "rationale": f"Set VALUE cleanly attempt {idx}",
                "predicted_outcome": "score=1.0",
                "observed_outcome": "score=1.0",
                "baseline_score": 0.5,
                "candidate_score": 1.0,
                "verdict": "Accepted",
            },
        )
        acc_ids.append(str(ent["id"]))
    return _make_eval_script(project_dir), acc_ids


class TestPlan13Integration(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="crsi_p13_int_")
        self.root = Path(self._tmp.name)
        self.home_dir = self.root / "home"
        self.home_dir.mkdir(parents=True, exist_ok=True)
        self._prev_crsi_home = os.environ.get("CRSI_HOME")
        os.environ["CRSI_HOME"] = str(self.home_dir)

    def tearDown(self) -> None:
        if self._prev_crsi_home is None:
            os.environ.pop("CRSI_HOME", None)
        else:
            os.environ["CRSI_HOME"] = self._prev_crsi_home
        self._tmp.cleanup()

    def _run_cli(self, argv: list[str]) -> tuple[int, str]:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = sim_cli.main(argv)
        return code, buf.getvalue()

    def test_blank_workspace_zero_stray_and_taste_present(self) -> None:
        blank = self.root / "blank_ws"
        blank.mkdir()
        out = mcp_tools.crsi_orient("grill interview", workspace_dir=blank, home_dir=self.home_dir)
        self.assertEqual(out["mode"], "global")
        self.assertFalse(out["initialized_project"])
        self.assertTrue(out.get("user_taste"))
        self.assertLessEqual(estimate_tokens(out["user_taste"]), 200)
        self.assertEqual(list(blank.iterdir()), [], "Blank workspace must remain zero-stray.")
        with self.assertRaises(ValueError):
            save_handoff_state(blank, home_dir=self.home_dir)

    def test_full_e2e_wiring_orient_eval_harden_lifecycle_external_ui_handoff(self) -> None:
        proj = self.root / "proj"
        proj.mkdir()
        eval_cmd, acc_ids = _seed_project(proj)

        local_env = proj / ".crsi_local" / "environment.md"
        local_env.parent.mkdir(parents=True, exist_ok=True)
        local_env.write_text("- Python 3.11+ stdlib only\n", encoding="utf-8")

        update_user_taste({"analogy_preferences": "short structural analogies"}, scope="local", project_dir=proj, home_dir=self.home_dir)
        orient = mcp_tools.crsi_orient("grill interview", workspace_dir=proj, home_dir=self.home_dir)
        self.assertEqual(orient["mode"], "project")
        self.assertIn("short structural analogies", orient["user_taste"])
        self.assertIn("environment_notes", orient)
        self.assertTrue(orient["environment_notes"]["lines"])
        self.assertTrue(any(h["name"] == "grill-me" for h in orient.get("external_skill_hints") or []))

        decision = run_cycle(
            proj,
            ["app.py"],
            eval_cmd,
            lambda: (proj / "app.py").write_text("VALUE = 2\n", encoding="utf-8"),
            problem_id="FIX_VAL",
            model="test-model",
            rationale="Set VALUE = 2 cleanly",
            predicted_outcome="score=1.0",
            home_dir=self.home_dir,
            global_log=False,
        )
        self.assertEqual(decision["verdict"], "Accepted")
        self.assertGreaterEqual(decision["skill_hook"]["workflows_detected"], 1)
        self.assertGreaterEqual(decision["skill_hook"]["compile_queue_pending"], 1)
        self.assertTrue(any("skill_compile_needed" in str(a) for a in decision.get("next_actions") or []))
        events_text = (proj / ".crsi_events.jsonl").read_text(encoding="utf-8")
        self.assertIn("skill_compile_needed", events_text)

        code = (
            "import json, os\n"
            "def add_one(n: int) -> int:\n"
            "    return int(n) + 1\n"
            "if __name__ == '__main__':\n"
            "    a = json.loads(os.environ.get('CRSI_SKILL_ARGS_JSON', '{}'))\n"
            "    print(json.dumps({'result': add_one(a.get('n', 1))}))\n"
        )
        test_code = (
            "import unittest\n"
            "import demo_adder as mod\n"
            "class T(unittest.TestCase):\n"
            "    def test_add(self):\n"
            "        self.assertEqual(mod.add_one(4), 5)\n"
            "if __name__ == '__main__':\n"
            "    unittest.main()\n"
        )
        harden_res = mcp_tools.dispatch_tool(
            "crsi_skills",
            {
                "action": "harden",
                "skill_id": "demo_adder",
                "summary": "Adds one deterministically",
                "code": code,
                "test_code": test_code,
                "source_sim_ids": [*acc_ids, str(decision["sim_entry"]["id"])],
                "workspace_dir": str(proj),
            },
            home_dir=self.home_dir,
        )
        self.assertTrue(harden_res["ok"], f"Harden failed: {harden_res}")

        run_res = mcp_tools.dispatch_tool(
            "crsi_skills",
            {"action": "run", "skill_id": "demo_adder", "args": {"n": 41}, "workspace_dir": str(proj)},
            home_dir=self.home_dir,
        )
        self.assertTrue(run_res["ok"])
        self.assertEqual(run_res["result"]["parsed_output"]["result"], 42)

        store = load_lifecycle_store(proj, scope="project", home_dir=self.home_dir)
        old_ts = (datetime.now(timezone.utc) - timedelta(days=120)).isoformat(timespec="seconds")
        store["skills"]["demo_adder"]["access_timestamps"] = [old_ts]
        store["skills"]["demo_adder"]["last_activated_at"] = old_ts
        store["skills"]["demo_adder"]["created_at"] = old_ts
        save_lifecycle_store(store["skills"], proj, scope="project", home_dir=self.home_dir)

        dormant_ev = mcp_tools.dispatch_tool(
            "crsi_skills",
            {"action": "lifecycle", "workspace_dir": str(proj)},
            home_dir=self.home_dir,
        )
        by_id = {r["skill_id"]: r for r in dormant_ev["skills"]}
        self.assertEqual(by_id["demo_adder"]["status"], "dormant")
        self.assertTrue(by_id["demo_adder"]["dormant_stub"])

        react_ev = mcp_tools.dispatch_tool(
            "crsi_skills",
            {"action": "lifecycle", "query": "demo_adder", "workspace_dir": str(proj)},
            home_dir=self.home_dir,
        )
        by_id_react = {r["skill_id"]: r for r in react_ev["skills"]}
        self.assertEqual(by_id_react["demo_adder"]["status"], "reactivated")

        ext_res = mcp_tools.dispatch_tool(
            "crsi_skills",
            {"action": "external", "query": "browser", "workspace_dir": str(proj)},
            home_dir=self.home_dir,
        )
        self.assertTrue(ext_res["ok"])
        self.assertGreaterEqual(ext_res["count"], 1)

        ledger_arg = ["--ledger", str(proj / "sim_ledger.json")]
        code_t, out_t = self._run_cli([*ledger_arg, "taste", "show", "--json"])
        self.assertEqual(code_t, 0)
        self.assertIn("compact", json.loads(out_t))

        code_s, out_s = self._run_cli([*ledger_arg, "skill", "list", "--tier", "all", "--json"])
        self.assertEqual(code_s, 0)
        s_data = json.loads(out_s)
        self.assertGreaterEqual(s_data["counts"]["workflow"], 1)
        self.assertGreaterEqual(s_data["counts"]["hardened"], 1)

        code_h, out_h = self._run_cli([*ledger_arg, "handoff", "save", "--next-phase", "13.4", "--json"])
        self.assertEqual(code_h, 0)
        self.assertTrue(json.loads(out_h)["saved"])
        self.assertIsNotNone(load_handoff_state(proj))
        prompt_text = render_handoff_prompt(build_handoff_bundle(proj, home_dir=self.home_dir, next_phase="13.4"))
        self.assertIn("Phase 13.4", prompt_text)

        dash = collect_dashboard_payload(proj, home_dir=self.home_dir)
        sd = dash["skills_dashboard"]
        self.assertGreaterEqual(sd["summary"]["workflow_count"], 1)
        self.assertGreaterEqual(sd["summary"]["hardened_count"], 1)
        self.assertTrue(all("why_state" in row for row in sd["skills"]))
        self.assertIn("compact", sd["user_taste"])

        assets_dir = Path(__file__).resolve().parent.parent / "crsi_kit" / "ui_assets"
        html = inject_dashboard_assets((assets_dir / "index.html").read_text(encoding="utf-8"), assets_dir)
        self.assertIn("renderSkillsDashboard", html)
        self.assertIn("exec-skills-dashboard-panel", html)

        self.assertIn("user_taste", setup_wizard.RULE_CONTENT)
        self.assertIn("external_skill_hints", setup_wizard.RULE_CONTENT)
        self.assertIn("user_taste", _render_rule_body(["python"], "python eval_suite/eval.py"))


if __name__ == "__main__":
    unittest.main()
