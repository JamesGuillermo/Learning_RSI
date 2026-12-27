"""Unit tests for Plan 13 Wave 2 Track 13.2B — Two-Tier Skill Compiler."""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest

from crsi_kit.gist_store import add_gist
from crsi_kit.memory_outcome import record_verified_outcome
from crsi_kit.sim_store import init_ledger, save_ledger
from crsi_kit.skill_compiler import (
    auto_compile_deterministic_helpers,
    build_compile_queue,
    compile_hardened_skill,
    compile_workflow_skill,
    detect_workflow_candidates,
    list_workflow_skills,
    load_compile_queue,
    load_workflow_manifest,
    render_skill_scaffold,
    resolve_workflows_dir,
)
from crsi_kit.skill_registry import is_read_only, list_skills, run_hardened_skill, verify_skill_integrity


def _write_ledger(project_dir: Path, entries: list[dict[str, object]]) -> Path:
    ledger_path = init_ledger(project_dir)
    save_ledger(ledger_path, {"schema_version": 1, "entries": entries})
    return ledger_path


def _sample_skill_code(skill_id: str = "demo_check", *, pass_test: bool = True) -> tuple[str, str]:
    code = (
        "import json\n"
        "import os\n\n"
        "def check(val: int) -> dict:\n"
        '    return {"ok": val > 0, "doubled": val * 2}\n\n'
        'if __name__ == "__main__":\n'
        '    args = json.loads(os.environ.get("CRSI_SKILL_ARGS_JSON", "{}"))\n'
        '    print(json.dumps(check(int(args.get("val", 1))), sort_keys=True))\n'
    )
    assertion = 'self.assertEqual(mod.check(3)["doubled"], 6)' if pass_test else 'self.assertEqual(mod.check(3)["doubled"], 999)'
    test_code = (
        "import unittest\n"
        f"import {skill_id} as mod\n\n"
        "class TestDemoSkill(unittest.TestCase):\n"
        "    def test_check(self) -> None:\n"
        f"        {assertion}\n\n"
        'if __name__ == "__main__":\n'
        "    unittest.main()\n"
    )
    return code, test_code


class TestPlan13SkillCompiler(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="crsi_p132b_")
        self.root = Path(self._tmp.name)
        self.project_dir = self.root / "proj"
        self.home_dir = self.root / "home"
        self.project_dir.mkdir(parents=True, exist_ok=True)
        self.home_dir.mkdir(parents=True, exist_ok=True)
        self._prev_crsi_home = os.environ.get("CRSI_HOME")
        os.environ["CRSI_HOME"] = str(self.home_dir)

    def tearDown(self) -> None:
        if self._prev_crsi_home is None:
            os.environ.pop("CRSI_HOME", None)
        else:
            os.environ["CRSI_HOME"] = self._prev_crsi_home
        self._tmp.cleanup()

    def test_module_line_cap_and_reachability_to_harden_skill(self) -> None:
        compiler_path = Path(__file__).resolve().parent.parent / "crsi_kit" / "skill_compiler.py"
        line_count = len(compiler_path.read_text(encoding="utf-8").splitlines())
        self.assertLessEqual(line_count, 450, f"skill_compiler.py exceeded 450L cap ({line_count}L)")
        from tests.test_plan13_reachability import find_production_callers

        callers = find_production_callers("crsi_kit.skill_registry", "harden_skill")
        self.assertIn("crsi_kit.skill_compiler", callers)

    def test_tier1_workflow_induction_paired_accepted_rejected_and_gists(self) -> None:
        _write_ledger(
            self.project_dir,
            [
                {
                    "id": "SIM-0001",
                    "problem_id": "WIN_LOCK_RETRY",
                    "verdict": "Rejected",
                    "target": "crsi_kit/sim_store.py",
                    "rationale": "Single unlink without retry fails on Windows DELETE_PENDING.",
                    "failure_signatures": ["PermissionError_WinError5"],
                },
                {
                    "id": "SIM-0002",
                    "problem_id": "WIN_LOCK_RETRY",
                    "verdict": "Accepted",
                    "target": "crsi_kit/sim_store.py",
                    "rationale": "Retry transient Windows PermissionError with bounded backoff.",
                    "observed_outcome": "All lock tests green",
                },
                {
                    "id": "SIM-0003",
                    "problem_id": "ONE_OFF_NOTE",
                    "verdict": "Accepted",
                    "target": "README.md",
                    "rationale": "Single accepted entry without paired rejection should not promote.",
                },
            ],
        )
        add_gist(
            kind="principle",
            summary="Retry transient Windows lock PermissionError with bounded exponential backoff.",
            concept_tags=["win_lock_retry", "windows", "lock"],
            home_dir=self.home_dir,
        )

        candidates = detect_workflow_candidates(
            self.project_dir, home_dir=self.home_dir, auto_promote=True, scope="project"
        )
        self.assertEqual(len(candidates), 1)
        cand = candidates[0]
        self.assertEqual(cand["skill_id"], "wf_win_lock_retry")
        self.assertEqual(cand["source_sim_ids"], ["SIM-0002"])
        self.assertEqual(cand["rejected_sim_ids"], ["SIM-0001"])
        self.assertTrue(cand["avoid"])
        self.assertTrue(cand["gist_refs"])
        self.assertTrue(cand["already_compiled"])

        wdir = resolve_workflows_dir(self.project_dir, scope="project", home_dir=self.home_dir)
        manifest = load_workflow_manifest(wdir)
        self.assertIn("wf_win_lock_retry", manifest["workflows"])
        md_file = wdir / "wf_win_lock_retry.md"
        self.assertTrue(md_file.is_file())
        md_text = md_file.read_text(encoding="utf-8")
        self.assertIn("Avoid (Paired Rejected Pitfalls)", md_text)
        self.assertIn("PermissionError_WinError5", md_text)

        listed = list_workflow_skills(project_dir=self.project_dir, query="win_lock", home_dir=self.home_dir)
        self.assertEqual([item["skill_id"] for item in listed], ["wf_win_lock_retry"])

    def test_compile_workflow_skill_global_crsi_home_isolation(self) -> None:
        rec = compile_workflow_skill(
            "wf_global_check",
            "Run isolated tests before push.",
            "Before pushing any branch",
            ["Run unit tests", "Run ruff check"],
            avoid=["Skipping Python 3.11 compat test"],
            source_sim_ids=["SIM-0101", "SIM-0102"],
            scope="global",
            home_dir=self.home_dir,
        )
        self.assertEqual(rec["tier"], "workflow")
        self.assertEqual(rec["scope"], "global")
        global_wdir = resolve_workflows_dir(scope="global", home_dir=self.home_dir)
        self.assertTrue((global_wdir / "wf_global_check.md").is_file())
        self.assertTrue(str(global_wdir).startswith(str(self.home_dir.resolve())))

    def test_build_compile_queue_from_scoreboard_and_sim_clusters(self) -> None:
        _write_ledger(
            self.project_dir,
            [
                {"id": "SIM-0010", "problem_id": "CLUSTER_TASK", "verdict": "Accepted", "rationale": "Step A"},
                {"id": "SIM-0011", "problem_id": "CLUSTER_TASK", "verdict": "Accepted", "rationale": "Step B"},
                {"id": "SIM-0012", "problem_id": "CLUSTER_TASK", "verdict": "Accepted", "rationale": "Step C"},
            ],
        )
        for idx in range(1, 4):
            record_verified_outcome(
                self.project_dir,
                f"SIM-001{idx - 1}",
                ["RULE-0006"],
                1.0,
                1.0,
                "Accepted",
                0,
                source="crsi_run",
            )

        queue = build_compile_queue(self.project_dir, home_dir=self.home_dir, persist=True)
        self.assertEqual(queue["pending_count"], 2)
        by_id = {it["skill_id"]: it for it in queue["items"]}
        self.assertIn("sk_rule-0006", by_id)
        self.assertEqual(by_id["sk_rule-0006"]["source_kind"], "scoreboard_candidate")
        self.assertTrue(by_id["sk_rule-0006"]["compile_candidate_proof"]["compile_candidate"])
        self.assertIn("sk_cluster_task", by_id)
        self.assertEqual(by_id["sk_cluster_task"]["source_kind"], "sim_cluster")
        self.assertEqual(by_id["sk_cluster_task"]["source_sim_ids"], ["SIM-0010", "SIM-0011", "SIM-0012"])

        reloaded = load_compile_queue(self.project_dir)
        self.assertEqual(reloaded["pending_count"], 2)

        scaffold = render_skill_scaffold(by_id["sk_cluster_task"])
        self.assertEqual(scaffold["skill_id"], "sk_cluster_task")
        self.assertIn("def run(", scaffold["code"])
        self.assertIn("class TestScaffoldedSkill", scaffold["test_code"])

    def test_compile_hardened_skill_pass_and_fail_diagnostics(self) -> None:
        _write_ledger(
            self.project_dir,
            [
                {"id": "SIM-0101", "problem_id": "DEMO_CHECK", "verdict": "Accepted", "rationale": "r1"},
                {"id": "SIM-0102", "problem_id": "DEMO_CHECK", "verdict": "Accepted", "rationale": "r2"},
                {"id": "SIM-0103", "problem_id": "DEMO_CHECK", "verdict": "Accepted", "rationale": "r3"},
            ],
        )
        # 1. Failing unittest -> cleanly rejected and logged in queue (never silent)
        bad_code, bad_test = _sample_skill_code("demo_check", pass_test=False)
        fail_res = compile_hardened_skill(
            "demo_check",
            "Demo arithmetic checker",
            bad_code,
            bad_test,
            ["SIM-0101", "SIM-0102", "SIM-0103"],
            project_dir=self.project_dir,
            home_dir=self.home_dir,
        )
        self.assertFalse(fail_res["ok"])
        self.assertEqual(fail_res["status"], "failed")
        self.assertIn("unittest gate failed", fail_res["error"])
        q_after_fail = {it["skill_id"]: it for it in load_compile_queue(self.project_dir)["items"]}
        self.assertEqual(q_after_fail["demo_check"]["status"], "failed")
        self.assertTrue(q_after_fail["demo_check"]["last_error"])

        # 2. Passing unittest -> hardened via real harden_skill(), read-only, SHA-256 verified, runnable
        good_code, good_test = _sample_skill_code("demo_check", pass_test=True)
        pass_res = compile_hardened_skill(
            "demo_check",
            "Demo arithmetic checker",
            good_code,
            good_test,
            ["SIM-0101", "SIM-0102", "SIM-0103"],
            project_dir=self.project_dir,
            home_dir=self.home_dir,
        )
        self.assertTrue(pass_res["ok"])
        self.assertEqual(pass_res["status"], "promoted")
        script_path = self.project_dir / "crsi_skills" / "demo_check.py"
        self.assertTrue(script_path.is_file())
        self.assertTrue(is_read_only(script_path))
        self.assertTrue(verify_skill_integrity("demo_check", project_dir=self.project_dir)["ok"])

        run_out = run_hardened_skill("demo_check", {"val": 4}, project_dir=self.project_dir)
        self.assertTrue(run_out["ok"])
        self.assertEqual(run_out["parsed_output"], {"doubled": 8, "ok": True})

        q_after_pass = {it["skill_id"]: it for it in load_compile_queue(self.project_dir)["items"]}
        self.assertEqual(q_after_pass["demo_check"]["status"], "promoted")
        self.assertIsNone(q_after_pass["demo_check"]["last_error"])

    def test_auto_compile_deterministic_helpers_and_idempotency(self) -> None:
        _write_ledger(
            self.project_dir,
            [
                {"id": "SIM-0201", "problem_id": "PY311_PEP701", "verdict": "Accepted", "rationale": "r1"},
                {"id": "SIM-0202", "problem_id": "PY311_PEP701", "verdict": "Accepted", "rationale": "r2"},
                {"id": "SIM-0203", "problem_id": "PY311_PEP701", "verdict": "Accepted", "rationale": "r3"},
            ],
        )
        first = auto_compile_deterministic_helpers(self.project_dir, home_dir=self.home_dir)
        self.assertEqual(len(first["compiled"]), 1)
        self.assertEqual(first["failed"], [])
        self.assertEqual(first["compiled"][0]["skill_id"], "py311_fstring_check")

        # Verify registered & executable via run_hardened_skill
        registered = [rec["skill_id"] for rec in list_skills(project_dir=self.project_dir, scope="project")]
        self.assertIn("py311_fstring_check", registered)
        sample = self.project_dir / "sample.py"
        sample.write_text('msg = f"{val!r}"\n', encoding="utf-8")
        res = run_hardened_skill("py311_fstring_check", {"paths": [str(sample)]}, project_dir=self.project_dir)
        self.assertTrue(res["ok"])
        self.assertEqual(json.loads(res["stdout"]), {"hit_count": 0, "hits": [], "ok": True})

        # Second call skips already-hardened helper cleanly
        second = auto_compile_deterministic_helpers(self.project_dir, home_dir=self.home_dir)
        self.assertEqual(second["compiled"], [])
        self.assertEqual(len(second["skipped"]), 1)


if __name__ == "__main__":
    unittest.main()
