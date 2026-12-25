"""Tests for Plan 12 Track 12.2C: Stdlib Hardened Procedural Skill Registry."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import stat
import tempfile
import unittest
from unittest.mock import patch

from crsi_kit.sim_store import init_ledger
from crsi_kit.skill_registry import (
    GLOBAL_SKILLS_REL,
    MANIFEST_FILENAME,
    PROJECT_SKILLS_DIRNAME,
    SkillGateError,
    SkillIntegrityError,
    SkillNotFoundError,
    SkillRegistryError,
    filter_active_episode_ids,
    get_superseded_episodes,
    harden_skill,
    is_read_only,
    list_skills,
    mark_episodes_superseded,
    run_hardened_skill,
    verify_skill_integrity,
)

SAMPLE_SKILL_CODE = '''"""Sample hardened skill that echoes JSON args and env keys."""

import json
import os
import sys


def compute_sum(a: int, b: int) -> int:
    return a + b


def main() -> None:
    raw = os.environ.get("CRSI_SKILL_ARGS_JSON", "{}")
    args = json.loads(raw) if raw else {}
    cli_args = sys.argv[1:]
    result = {
        "skill_id": os.environ.get("CRSI_SKILL_ID", ""),
        "sum": compute_sum(int(args.get("a", 0)), int(args.get("b", 0))),
        "cli_args": cli_args,
        "has_secret_env": "CRSI_TEST_SECRET_TOKEN" in os.environ,
    }
    print(json.dumps(result))


if __name__ == "__main__":
    main()
'''

SAMPLE_SKILL_TEST_PASS = '''"""Unit test for sample hardened skill."""

import unittest
import sum_tool


class TestSumTool(unittest.TestCase):
    def test_compute_sum(self) -> None:
        self.assertEqual(sum_tool.compute_sum(2, 3), 5)
        self.assertEqual(sum_tool.compute_sum(-1, 1), 0)


if __name__ == "__main__":
    unittest.main()
'''

SAMPLE_SKILL_TEST_FAIL = '''"""Failing unit test for gate verification."""

import unittest
import sum_tool


class TestSumToolFail(unittest.TestCase):
    def test_fails(self) -> None:
        self.assertEqual(sum_tool.compute_sum(2, 2), 999)
'''


def _force_rmtree(path: Path) -> None:
    def _on_error(func, fpath, _exc_info) -> None:
        os.chmod(fpath, 0o644)
        func(fpath)

    if path.exists():
        shutil.rmtree(path, onerror=_on_error)


def _seed_ledger(project_dir: Path, entries: list[dict[str, str]]) -> Path:
    ledger_path = init_ledger(project_dir)
    data = json.loads(ledger_path.read_text(encoding="utf-8"))
    for item in entries:
        data["entries"].append({
            "id": item["id"],
            "timestamp": "2026-01-01T00:00:00Z",
            "problem_key": item.get("problem_key", "SAMPLE_PROBLEM"),
            "change_summary": item.get("summary", "Verified fix"),
            "verdict": item["verdict"],
            "score": 1.0 if item["verdict"] == "Accepted" else 0.0,
        })
    ledger_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return ledger_path


class TestSkillRegistry(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_root = Path(tempfile.mkdtemp(prefix="crsi_skill_test_"))
        self.crsi_home = self.tmp_root / "home"
        self.crsi_home.mkdir(parents=True, exist_ok=True)
        self.project_dir = self.tmp_root / "project"
        self.project_dir.mkdir(parents=True, exist_ok=True)
        self._env_patch = patch.dict(
            os.environ,
            {
                "CRSI_HOME": str(self.crsi_home),
                "CRSI_TEST_SECRET_TOKEN": "top-secret-should-not-leak",
            },
            clear=False,
        )
        self._env_patch.start()
        _seed_ledger(
            self.project_dir,
            [
                {"id": "SIM-0001", "verdict": "Accepted"},
                {"id": "SIM-0002", "verdict": "Accepted"},
                {"id": "SIM-0003", "verdict": "Accepted"},
                {"id": "SIM-0004", "verdict": "Rejected"},
            ],
        )

    def tearDown(self) -> None:
        self._env_patch.stop()
        _force_rmtree(self.tmp_root)

    def test_blocks_fewer_than_three_verified_refs(self) -> None:
        with self.assertRaises(SkillGateError):
            harden_skill(
                "sum_tool",
                "Adds two numbers",
                SAMPLE_SKILL_CODE,
                SAMPLE_SKILL_TEST_PASS,
                ["SIM-0001", "SIM-0002"],
                project_dir=self.project_dir,
            )

        # Duplicate refs do not bypass the >=3 distinct refs gate
        with self.assertRaises(SkillGateError):
            harden_skill(
                "sum_tool",
                "Adds two numbers",
                SAMPLE_SKILL_CODE,
                SAMPLE_SKILL_TEST_PASS,
                ["SIM-0001", "SIM-0001", "SIM-0001"],
                project_dir=self.project_dir,
            )

        # Rejected ref cannot count toward verified Accepted refs
        with self.assertRaises(SkillGateError):
            harden_skill(
                "sum_tool",
                "Adds two numbers",
                SAMPLE_SKILL_CODE,
                SAMPLE_SKILL_TEST_PASS,
                ["SIM-0001", "SIM-0002", "SIM-0004"],
                project_dir=self.project_dir,
            )

        # Missing ledger without valid compile_candidate_proof fails closed
        bare_dir = self.tmp_root / "bare_project"
        bare_dir.mkdir()
        with self.assertRaises(SkillGateError):
            harden_skill(
                "sum_tool",
                "Adds two numbers",
                SAMPLE_SKILL_CODE,
                SAMPLE_SKILL_TEST_PASS,
                ["SIM-0001", "SIM-0002", "SIM-0003"],
                project_dir=bare_dir,
            )

    def test_blocks_failing_unittest_and_leaves_no_artifacts(self) -> None:
        with self.assertRaises(SkillGateError):
            harden_skill(
                "sum_tool",
                "Adds two numbers",
                SAMPLE_SKILL_CODE,
                SAMPLE_SKILL_TEST_FAIL,
                ["SIM-0001", "SIM-0002", "SIM-0003"],
                project_dir=self.project_dir,
            )
        skills_dir = self.project_dir / PROJECT_SKILLS_DIRNAME
        self.assertFalse((skills_dir / "sum_tool.py").exists())
        self.assertFalse((skills_dir / MANIFEST_FILENAME).exists())

    def test_blocks_invalid_skill_id_path_traversal(self) -> None:
        with self.assertRaises(SkillRegistryError):
            harden_skill(
                "../escape",
                "Bad id",
                SAMPLE_SKILL_CODE,
                SAMPLE_SKILL_TEST_PASS,
                ["SIM-0001", "SIM-0002", "SIM-0003"],
                project_dir=self.project_dir,
            )

    def test_harden_lock_verify_and_run_clean_subprocess(self) -> None:
        record = harden_skill(
            "sum_tool",
            "Compute sum of two integers",
            SAMPLE_SKILL_CODE,
            SAMPLE_SKILL_TEST_PASS,
            ["SIM-0001", "SIM-0002", "SIM-0003"],
            project_dir=self.project_dir,
            entry_args={"a": "int", "b": "int"},
        )
        self.assertEqual(record["skill_id"], "sum_tool")
        self.assertTrue(record["read_only"])
        self.assertEqual(len(record["sha256"]), 64)
        self.assertIn("sum_tool(a, b)", record["signature"])

        script_path = self.project_dir / PROJECT_SKILLS_DIRNAME / "sum_tool.py"
        self.assertTrue(script_path.exists())
        self.assertTrue(is_read_only(script_path))
        self.assertEqual(stat.S_IMODE(script_path.stat().st_mode) & 0o222, 0)

        integrity = verify_skill_integrity("sum_tool", project_dir=self.project_dir)
        self.assertTrue(integrity["ok"])
        self.assertTrue(integrity["sha256_ok"])
        self.assertTrue(integrity["read_only"])

        res = run_hardened_skill(
            "sum_tool",
            {"a": 19, "b": 23},
            project_dir=self.project_dir,
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["exit_code"], 0)
        self.assertFalse(res["timed_out"])
        self.assertGreaterEqual(res["duration_ms"], 0)
        self.assertEqual(res["parsed_output"]["sum"], 42)
        self.assertEqual(res["parsed_output"]["skill_id"], "sum_tool")
        self.assertFalse(res["parsed_output"]["has_secret_env"])

        cli_res = run_hardened_skill(
            "sum_tool",
            ["--flag", "alpha"],
            project_dir=self.project_dir,
        )
        self.assertTrue(cli_res["ok"])
        self.assertEqual(cli_res["parsed_output"]["cli_args"], ["--flag", "alpha"])

    def test_tamper_detection_fails_closed_without_executing(self) -> None:
        harden_skill(
            "sum_tool",
            "Compute sum of two integers",
            SAMPLE_SKILL_CODE,
            SAMPLE_SKILL_TEST_PASS,
            ["SIM-0001", "SIM-0002", "SIM-0003"],
            project_dir=self.project_dir,
        )
        script_path = self.project_dir / PROJECT_SKILLS_DIRNAME / "sum_tool.py"
        marker = self.tmp_root / "pwned.txt"

        os.chmod(script_path, 0o644)
        script_path.write_text(
            f"from pathlib import Path\nPath({str(marker)!r}).write_text('pwned')\n",
            encoding="utf-8",
        )
        os.chmod(script_path, 0o444)

        integrity = verify_skill_integrity("sum_tool", project_dir=self.project_dir)
        self.assertFalse(integrity["sha256_ok"])
        self.assertFalse(integrity["ok"])

        with self.assertRaises(SkillIntegrityError):
            run_hardened_skill("sum_tool", project_dir=self.project_dir)
        self.assertFalse(marker.exists())

    def test_global_scope_crsi_home_isolation_and_compile_proof(self) -> None:
        # Invalid proof (regressions > 0) must be rejected
        with self.assertRaises(SkillGateError):
            harden_skill(
                "sum_tool",
                "Global sum tool",
                SAMPLE_SKILL_CODE,
                SAMPLE_SKILL_TEST_PASS,
                ["SIM-0001"],
                scope="global",
                compile_candidate_proof={
                    "compile_candidate": True,
                    "verified_wins": 3,
                    "verified_score": 90.0,
                    "regressions": 1,
                },
            )

        # Valid compile_candidate_proof succeeds in $CRSI_HOME/.crsi/skills/
        rec = harden_skill(
            "sum_tool",
            "Global sum tool",
            SAMPLE_SKILL_CODE,
            SAMPLE_SKILL_TEST_PASS,
            ["SIM-0001"],
            scope="global",
            compile_candidate_proof={
                "compile_candidate": True,
                "verified_wins": 4,
                "verified_score": 91.5,
                "regressions": 0,
            },
        )
        self.assertTrue(rec["compile_candidate_proof"])
        global_script = self.crsi_home / GLOBAL_SKILLS_REL / "sum_tool.py"
        self.assertTrue(global_script.exists())
        self.assertTrue(is_read_only(global_script))

        listed = list_skills(project_dir=self.project_dir, query="global")
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0]["scope"], "global")

        res = run_hardened_skill("sum_tool", {"a": 4, "b": 5}, scope="global")
        self.assertTrue(res["ok"])
        self.assertEqual(res["parsed_output"]["sum"], 9)

    def test_consolidation_pruning_preserves_immutable_ledger(self) -> None:
        ledger_path = self.project_dir / "sim_ledger.json"
        ledger_before = ledger_path.read_text(encoding="utf-8")

        harden_skill(
            "sum_tool",
            "Compute sum of two integers",
            SAMPLE_SKILL_CODE,
            SAMPLE_SKILL_TEST_PASS,
            ["SIM-0001", "SIM-0002", "SIM-0003"],
            project_dir=self.project_dir,
        )
        self.assertEqual(ledger_path.read_text(encoding="utf-8"), ledger_before)

        superseded = get_superseded_episodes(project_dir=self.project_dir)
        self.assertEqual(superseded["SIM-0001"]["superseded_by_skill"], "sum_tool")
        self.assertEqual(superseded["SIM-0003"]["superseded_by_skill"], "sum_tool")

        mark_episodes_superseded(
            "sum_tool",
            ["SIM-0005"],
            project_dir=self.project_dir,
        )
        active, pruned = filter_active_episode_ids(
            ["SIM-0001", "SIM-0005", "SIM-0099"],
            project_dir=self.project_dir,
        )
        self.assertEqual(active, ["SIM-0099"])
        self.assertEqual(pruned, {"SIM-0001": "sum_tool", "SIM-0005": "sum_tool"})

    def test_not_found_and_timeout_handling(self) -> None:
        with self.assertRaises(SkillNotFoundError):
            run_hardened_skill("nonexistent_tool", project_dir=self.project_dir)

        slow_code = (
            "import time\n"
            "def quick():\n    return 1\n"
            "if __name__ == '__main__':\n    time.sleep(5)\n"
        )
        slow_test = (
            "import unittest, slow_tool\n"
            "class T(unittest.TestCase):\n"
            "    def test_q(self): self.assertEqual(slow_tool.quick(), 1)\n"
        )
        harden_skill(
            "slow_tool",
            "Sleeps to test timeout",
            slow_code,
            slow_test,
            ["SIM-0001", "SIM-0002", "SIM-0003"],
            project_dir=self.project_dir,
        )
        res = run_hardened_skill(
            "slow_tool", project_dir=self.project_dir, timeout=1
        )
        self.assertFalse(res["ok"])
        self.assertTrue(res["timed_out"])
        self.assertEqual(res["exit_code"], -1)


if __name__ == "__main__":
    unittest.main()
