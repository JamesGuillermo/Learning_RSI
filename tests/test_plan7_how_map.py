"""Focused unit tests for Plan 7 Phase 7.3 `/how`-style suggestion output."""

from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from crsi_kit import how_map, status
from tests.fixtures.plan7_dependency_fixtures import (
    compute_repo_tree_sha256,
    load_dependency_manifest,
    materialize_all_fixture_repos,
)


class TestPlan7HowMap(unittest.TestCase):
    """Verify `/how` advisory output, dynamic-risk warnings, expand command, and status non-regression."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_root = Path(self._tmp.name)
        self.crsi_home = self.tmp_root / "isolated_crsi_home"
        self.controller_dir = self.tmp_root / "isolated_controller"
        self.crsi_home.mkdir(parents=True, exist_ok=True)
        self.controller_dir.mkdir(parents=True, exist_ok=True)
        self._env_patch = mock.patch.dict(
            os.environ,
            {
                "CRSI_HOME": str(self.crsi_home),
                "CRSI_CONTROLLER_DIR": str(self.controller_dir),
            },
            clear=False,
        )
        self._env_patch.start()
        self.manifest = load_dependency_manifest()
        self.repos = materialize_all_fixture_repos(self.tmp_root / "fixtures")
        self.cases_by_id = {c["case_id"]: c for c in self.manifest["cases"]}

    def tearDown(self) -> None:
        self._env_patch.stop()
        self._tmp.cleanup()

    def _run_status_cli(self, argv: list[str]) -> tuple[int, str]:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = status.main(argv)
        return code, buf.getvalue()

    def _find_case_by_dynamic_risk(self, expected_risk: bool) -> dict:
        for case in self.manifest["cases"]:
            if bool(case.get("has_dynamic_risk")) is expected_risk:
                return case
        raise AssertionError(f"No fixture case found with has_dynamic_risk={expected_risk}")

    def test_how_markdown_output_reasons_estimated_budget_and_expand_command(self) -> None:
        case = self._find_case_by_dynamic_risk(False)
        repo_dir = self.repos[case["repo_id"]]
        argv = ["--project-dir", str(repo_dir), "--how", "--top-k", "2", "-q", case["query"]]
        for target in case["target_files"]:
            argv.extend(["--target", target])
        for sym in case["target_symbols"]:
            argv.extend(["--symbol", sym])

        code, out = self._run_status_cli(argv)
        self.assertEqual(code, 0)
        self.assertIn("# CRSI /how Context Map (Advisory Only)", out)
        self.assertIn("Estimated budget (estimated only; actual_tokens=null):", out)
        self.assertIn("ceil(bytes / 4)", out)
        self.assertIn("Reasons:", out)
        self.assertIn("direct_target", out)
        self.assertIn("## Expand Context (Advisory — No Silent Suppression)", out)
        self.assertIn("crsi-status --how", out)
        self.assertIn("--all", out)
        self.assertNotIn(str(self.tmp_root), out)
        self.assertNotIn("Untraced / Dynamic Dependency Risk", out)

    def test_how_json_contract_deterministic_and_estimated_only(self) -> None:
        case = self._find_case_by_dynamic_risk(False)
        repo_dir = self.repos[case["repo_id"]]
        argv = ["--project-dir", str(repo_dir), "--how", "--json", "--top-k", "3", "-q", case["query"]]
        for target in case["target_files"]:
            argv.extend(["--target", target])

        code1, out1 = self._run_status_cli(argv)
        code2, out2 = self._run_status_cli(argv)
        self.assertEqual(code1, 0)
        self.assertEqual(code2, 0)
        self.assertEqual(out1, out2)

        payload = json.loads(out1)
        self.assertEqual(payload["schema"], how_map.SCHEMA_ID)
        self.assertEqual(payload["schema_version"], how_map.SCHEMA_VERSION)
        self.assertTrue(payload["advisory_only"])
        self.assertEqual(payload["source_schema"], "crsi.repository_context.v1")
        self.assertIsNone(payload["budget"]["actual_tokens"])
        self.assertTrue(payload["budget"]["is_estimated_only"])
        self.assertGreater(payload["budget"]["estimated_bytes"], 0)
        self.assertGreater(payload["budget"]["estimated_tokens"], 0)
        self.assertEqual(payload["budget"]["selected_file_count"], len(payload["ranked_files"]))
        self.assertFalse(payload["dynamic_risk"])
        self.assertIsNone(payload["dynamic_risk_warning"])
        self.assertIn("--all", payload["expand_command"])
        self.assertNotIn(str(self.tmp_root), payload["expand_command"])

    def test_dynamic_risk_warning_surfaces_in_json_and_markdown(self) -> None:
        case = self._find_case_by_dynamic_risk(True)
        repo_dir = self.repos[case["repo_id"]]
        argv_base = ["--project-dir", str(repo_dir), "--how", "-q", case["query"]]
        for target in case["target_files"]:
            argv_base.extend(["--target", target])
        for sym in case["target_symbols"]:
            argv_base.extend(["--symbol", sym])

        code_json, out_json = self._run_status_cli([*argv_base, "--json"])
        self.assertEqual(code_json, 0)
        payload = json.loads(out_json)
        self.assertTrue(payload["dynamic_risk"])
        self.assertIsNotNone(payload["dynamic_risk_warning"])
        self.assertIn("untraced / dynamic dependency risk", payload["dynamic_risk_warning"].lower())
        self.assertGreater(len(payload["dynamic_risk_mechanisms"]), 0)
        self.assertGreater(len(payload["dynamic_risk_signals"]), 0)
        for mech in payload["dynamic_risk_mechanisms"]:
            self.assertIn(mech, payload["dynamic_risk_warning"])

        code_md, out_md = self._run_status_cli(argv_base)
        self.assertEqual(code_md, 0)
        self.assertIn("## ⚠️ Untraced / Dynamic Dependency Risk", out_md)
        self.assertIn("untraced / dynamic dependency risk", out_md.lower())
        for mech in payload["dynamic_risk_mechanisms"]:
            self.assertIn(mech, out_md)
        for sig in payload["dynamic_risk_signals"]:
            self.assertIn(sig["rel_path"], out_md)

    def test_expand_all_eliminates_omitted_files_and_proposes_deeper_hop(self) -> None:
        case = self._find_case_by_dynamic_risk(False)
        repo_dir = self.repos[case["repo_id"]]

        limited = how_map.build_how_suggestion(
            repo_dir,
            query=case["query"],
            target_files=case["target_files"],
            target_symbols=case["target_symbols"],
            top_k=1,
        )
        self.assertEqual(len(limited["ranked_files"]), 1)
        self.assertGreater(limited["all_ranked_count"], 1)
        self.assertEqual(limited["omitted_ranked_count"], limited["all_ranked_count"] - 1)
        self.assertIn("--all", limited["expand_command"])
        md_limited = how_map.render_how_markdown(limited)
        self.assertIn("no silent suppression", md_limited.lower())

        expanded = how_map.build_how_suggestion(
            repo_dir,
            query=case["query"],
            target_files=case["target_files"],
            target_symbols=case["target_symbols"],
            show_all=True,
            max_depth=2,
        )
        self.assertEqual(len(expanded["ranked_files"]), expanded["all_ranked_count"])
        self.assertEqual(expanded["omitted_ranked_count"], 0)
        self.assertTrue(expanded["show_all"])
        self.assertIsNone(expanded["top_k"])
        self.assertIn("--all --max-depth 3", expanded["expand_command"])

    def test_default_crsi_status_unchanged_without_how_flag(self) -> None:
        case = self._find_case_by_dynamic_risk(False)
        repo_dir = self.repos[case["repo_id"]]

        code_json, out_json = self._run_status_cli(["--project-dir", str(repo_dir), "--no-probe", "--json"])
        self.assertEqual(code_json, 0)
        data = json.loads(out_json)
        self.assertIn("project_root", data)
        self.assertIn("ledger", data)
        self.assertIn("stacks", data)
        self.assertIn("next_actions", data)
        self.assertNotIn("expand_command", data)
        self.assertNotIn("dynamic_risk_warning", data)
        self.assertNotEqual(data.get("schema"), how_map.SCHEMA_ID)

        code_md, out_md = self._run_status_cli(["--project-dir", str(repo_dir), "--no-probe"])
        self.assertEqual(code_md, 0)
        self.assertIn("# CRSI Handoff Briefing", out_md)
        self.assertNotIn("# CRSI /how Context Map", out_md)

    def test_how_mode_is_strictly_read_only_and_isolated(self) -> None:
        case = self._find_case_by_dynamic_risk(True)
        repo_dir = self.repos[case["repo_id"]]
        before_hashes = compute_repo_tree_sha256(repo_dir)
        before_home = list(self.crsi_home.rglob("*"))
        before_ctrl = list(self.controller_dir.rglob("*"))

        argv = ["--project-dir", str(repo_dir), "--how", "--target", case["target_files"][0]]
        code, _ = self._run_status_cli(argv)
        self.assertEqual(code, 0)

        self.assertEqual(compute_repo_tree_sha256(repo_dir), before_hashes)
        self.assertEqual(list(self.crsi_home.rglob("*")), before_home)
        self.assertEqual(list(self.controller_dir.rglob("*")), before_ctrl)

    def test_standalone_how_map_main_and_validation(self) -> None:
        case = self._find_case_by_dynamic_risk(False)
        repo_dir = self.repos[case["repo_id"]]
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = how_map.main(
                ["--project-dir", str(repo_dir), "--target", case["target_files"][0], "--json"]
            )
        self.assertEqual(code, 0)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["schema"], how_map.SCHEMA_ID)

        with self.assertRaises(ValueError):
            how_map.build_how_suggestion(repo_dir, top_k=0)
        with self.assertRaises(ValueError):
            how_map.build_how_suggestion(repo_dir, max_depth=0)


if __name__ == "__main__":
    unittest.main()
