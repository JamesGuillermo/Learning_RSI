"""Project bootstrap, setup wizard, stack detection, IDE rule merging, and workflow evaluator tests."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

try:
    from tests._test_isolation import IsolatedCRSITestCase
except ImportError:
    from _test_isolation import IsolatedCRSITestCase

from crsi_kit.init_project import bootstrap_project
from crsi_kit.setup_wizard import (
    get_status,
    install_antigravity_global,
)
from crsi_kit.sim_store import (
    append_entry,
    find_prior_attempts,
)
from crsi_kit.stack_detector import (
    detect_stacks,
    recommend_eval_command,
)
from crsi_kit.workspace_sync import SHEET_HEADERS


class TestInitAndWorkflows(IsolatedCRSITestCase):
    def test_bootstrap_project(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            created = bootstrap_project(tmp, project_name="AnyProject")
            self.assertTrue(Path(created["sim_ledger"]).exists())
            self.assertTrue(Path(created["rule"]).exists())
            self.assertTrue(Path(created["eval_template"]).exists())
            self.assertIn(".crsi_backups/", (Path(tmp) / ".gitignore").read_text(encoding="utf-8"))

    def test_setup_wizard_installs_in_temp_home(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp)
            installed = install_antigravity_global(home_dir=fake_home)
            self.assertTrue(Path(installed["skill"]).exists())
            self.assertTrue(Path(installed["rule"]).exists())
            status = get_status(home_dir=fake_home)
            self.assertTrue(status["antigravity_skill_installed"])
            self.assertTrue(status["antigravity_rule_installed"])

    def test_multi_stack_detection_cross_ide_and_stack_filter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # 1. Next.js + TypeScript + Supabase + Vercel repo
            web_repo = root / "ClinicWeb"
            web_repo.mkdir()
            (web_repo / "package.json").write_text(
                json.dumps(
                    {
                        "name": "clinic-web",
                        "scripts": {"build": "next build", "typecheck": "tsc --noEmit"},
                        "dependencies": {"next": "15.0.0", "@supabase/supabase-js": "2.0.0"},
                        "devDependencies": {"typescript": "5.0.0"},
                    }
                ),
                encoding="utf-8",
            )
            (web_repo / "tsconfig.json").write_text("{}", encoding="utf-8")
            (web_repo / "vercel.json").write_text("{}", encoding="utf-8")
            (web_repo / "supabase").mkdir()

            created = bootstrap_project(web_repo)
            for stack in ("typescript", "nextjs", "vercel", "supabase"):
                self.assertIn(stack, created["detected_stacks"])
            self.assertEqual(created["recommended_eval_cmd"], "npm run typecheck")
            for key in ("rule", "agents_md", "copilot_instructions", "cursor_rule", "eval_template"):
                self.assertTrue(Path(created[key]).exists())

            # Run generated eval_suite/eval.py
            proc = subprocess.run(
                [sys.executable, created["eval_template"]],
                cwd=web_repo,
                capture_output=True,
                text=True,
                check=True,
            )
            payload = json.loads(proc.stdout.strip())
            self.assertEqual(payload["score"], 1.0)

            # Stack filtering in sim_store
            append_entry(
                created["sim_ledger"],
                {
                    "problem_id": "RLS_POLICY",
                    "model": "Hydrogen",
                    "context": "supabase check",
                    "target": "supabase/policies.sql",
                    "rationale": "Require authenticated role",
                    "predicted_outcome": "Pass",
                    "observed_outcome": "Pass",
                    "verdict": "Accepted",
                },
            )
            self.assertEqual(len(find_prior_attempts(created["sim_ledger"], stack="supabase")), 1)
            self.assertEqual(len(find_prior_attempts(created["sim_ledger"], stack="firebase")), 0)

            # 2. Firebase + Convex + Apps Script + Colab repo detection
            multi_repo = root / "MultiBackend"
            multi_repo.mkdir()
            (multi_repo / "firebase.json").write_text("{}", encoding="utf-8")
            (multi_repo / "firestore.rules").write_text("rules_version = '2';\n", encoding="utf-8")
            (multi_repo / "convex").mkdir()
            (multi_repo / "appsscript.json").write_text("{\"runtimeVersion\": \"V8\"}", encoding="utf-8")
            (multi_repo / "notebook.ipynb").write_text("{}", encoding="utf-8")

            detected = detect_stacks(multi_repo)
            for expected in ("firebase", "convex", "apps_script", "colab"):
                self.assertIn(expected, detected)
            self.assertEqual(recommend_eval_command(multi_repo, detected), "python eval_suite/eval.py")

    def test_start_prompt_and_non_coder_pack_validity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            created = bootstrap_project(tmp, project_name="ClinicCompliance", stacks=["typescript", "supabase"])
            prompt_path = Path(created["start_prompt"])
            self.assertTrue(prompt_path.exists())
            prompt_text = prompt_path.read_text(encoding="utf-8")
            self.assertIn("ClinicCompliance", prompt_text)
            self.assertIn("typescript, supabase", prompt_text)
            self.assertIn("Stage 1 — Plan First", prompt_text)

        repo_root = Path(__file__).resolve().parent.parent
        csv_path = repo_root / "non_coder_pack" / "SIM_Master_Ledger_Template.csv"
        header_line = csv_path.read_text(encoding="utf-8").splitlines()[0].split(",")
        self.assertEqual(header_line, SHEET_HEADERS)

        gs_path = repo_root / "non_coder_pack" / "Apps_Script_Starter.gs"
        gs_code = gs_path.read_text(encoding="utf-8")
        with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as tf:
            tf.write(gs_code)
            tmp_js = Path(tf.name)
        try:
            proc = subprocess.run(["node", "--check", str(tmp_js)], capture_output=True, text=True, timeout=10)
            self.assertEqual(proc.returncode, 0, proc.stderr)
        finally:
            tmp_js.unlink(missing_ok=True)

    def test_fullstack_web_evaluator_positive_and_negative(self) -> None:
        from workflows.fullstack_web.eval_stack import evaluate_project

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Negative fixture: open Firestore rule, Supabase client key, unignored .env, real-looking email
            (root / "package.json").write_text(
                json.dumps({"dependencies": {"@supabase/supabase-js": "2.0.0", "firebase": "10.0.0"}}),
                encoding="utf-8",
            )
            (root / "vercel.json").write_text(
                json.dumps({"env": {"API_KEY": "plaintext-oops"}}),
                encoding="utf-8",
            )
            (root / ".env").write_text("DUMMY=1\n", encoding="utf-8")
            (root / "firebase.json").write_text("{}", encoding="utf-8")
            (root / "firestore.rules").write_text("service cloud.firestore { match /{document=**} { allow read, write: if true; } }\n", encoding="utf-8")
            (root / "src").mkdir()
            (root / "src" / "client.ts").write_text("const k = process.env.SUPABASE_SERVICE_ROLE_KEY;\n", encoding="utf-8")
            (root / "supabase" / "migrations").mkdir(parents=True)
            (root / "supabase" / "migrations" / "01.sql").write_text("ALTER TABLE patients DISABLE ROW LEVEL SECURITY;\n", encoding="utf-8")
            (root / "fixtures").mkdir()
            (root / "fixtures" / "patients.json").write_text(
                json.dumps({"email": "patient1@" + "gmail.com"}),
                encoding="utf-8",
            )

            neg = evaluate_project(root)
            self.assertLess(neg["score"], 1.0)
            failed_checks = {f["check"] for f in neg["failures"]}
            for expected_fail in (
                "pii_fixture_hygiene",
                "env_gitignored",
                "firestore_rules_version",
                "firestore_no_open_wildcard",
                "supabase_client_key_guard",
                "supabase_rls_guard",
                "vercel_no_plaintext_secrets",
            ):
                self.assertIn(expected_fail, failed_checks)

            # Fix every issue and verify score reaches 1.0
            (root / ".gitignore").write_text(".env\n", encoding="utf-8")
            (root / "vercel.json").write_text(json.dumps({"env": {"API_KEY": "@vercel_secret_ref"}}), encoding="utf-8")
            (root / "firestore.rules").write_text("rules_version = '2';\nservice cloud.firestore { match /b/{db}/o { allow read: if request.auth != null; } }\n", encoding="utf-8")
            (root / "src" / "client.ts").write_text("const k = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY;\n", encoding="utf-8")
            (root / "supabase" / "migrations" / "01.sql").write_text("ALTER TABLE patients ENABLE ROW LEVEL SECURITY;\n", encoding="utf-8")
            (root / "fixtures" / "patients.json").write_text(json.dumps({"email": "patient1@example.com"}), encoding="utf-8")

            pos = evaluate_project(root)
            self.assertEqual(pos["score"], 1.0, pos["failures"])

    def test_fresh_pc_end_to_end_cli_flow(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "FreshProject"
            proj.mkdir()
            (proj / "app.py").write_text("VALUE = 1\n", encoding="utf-8")

            # 1. crsi-init .
            init_res = subprocess.run(
                ["crsi-init", str(proj)],
                capture_output=True,
                text=True,
                check=True,
            )
            init_json = json.loads(init_res.stdout)
            self.assertIn("python", init_json["detected_stacks"])
            self.assertTrue((proj / "START_PROMPT.md").exists())
            self.assertTrue((proj / "AGENTS.md").exists())

            # 2. Custom deterministic eval script simulating improvement from 0.5 -> 1.0
            (proj / "eval_suite" / "eval.py").write_text(
                "import json\n"
                "from pathlib import Path\n"
                "txt = Path('app.py').read_text()\n"
                "score = 1.0 if 'VALUE = 2' in txt else 0.5\n"
                "print(json.dumps({'score': score, 'passed': int(score * 2), 'total': 2}))\n",
                encoding="utf-8",
            )

            # 3. crsi-run snapshot -> edit -> crsi-run evaluate (legacy eval script requires explicit --legacy-eval)
            subprocess.run(
                ["crsi-run", "--project-dir", str(proj), "snapshot", "--target", "app.py", "--eval-cmd", "python eval_suite/eval.py", "--legacy-eval"],
                capture_output=True,
                text=True,
                check=True,
            )
            (proj / "app.py").write_text("VALUE = 2\n", encoding="utf-8")
            eval_res = subprocess.run(
                [
                    "crsi-run",
                    "--project-dir",
                    str(proj),
                    "evaluate",
                    "--problem-id",
                    "FRESH_PC_SMOKE",
                    "--model",
                    "TestModel",
                    "--stack-tags",
                    "python",
                    "--rationale",
                    "Update VALUE to 2",
                    "--predicted",
                    "Score increases from 0.5 to 1.0",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            eval_json = json.loads(eval_res.stdout)
            self.assertEqual(eval_json["verdict"], "Accepted")

            # 4. crsi-sim list --stack python & crsi-sync export + export-community
            sim_res = subprocess.run(
                ["crsi-sim", "--ledger", str(proj / "sim_ledger.json"), "list", "--stack", "python"],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertEqual(len(json.loads(sim_res.stdout)), 1)

            sync_res = subprocess.run(
                ["crsi-sync", "--ledger", str(proj / "sim_ledger.json"), "export"],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertEqual(json.loads(sync_res.stdout)["entry_count"], 1)

            comm_res = subprocess.run(
                ["crsi-sync", "--ledger", str(proj / "sim_ledger.json"), "export-community"],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertEqual(json.loads(comm_res.stdout)["lesson_count"], 1)

    def test_phase3_stack_detection_pm_pytest_and_unittest(self) -> None:
        from crsi_kit.stack_detector import detect_package_manager, detect_python_test_command

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # pnpm + typecheck
            pnpm_repo = root / "PnpmWeb"
            pnpm_repo.mkdir()
            (pnpm_repo / "pnpm-lock.yaml").write_text("lockfileVersion: '9.0'\n", encoding="utf-8")
            (pnpm_repo / "package.json").write_text(
                json.dumps({"scripts": {"typecheck": "tsc --noEmit"}, "devDependencies": {"typescript": "5.0.0"}}),
                encoding="utf-8",
            )
            self.assertEqual(detect_package_manager(pnpm_repo), "pnpm")
            self.assertEqual(recommend_eval_command(pnpm_repo), "pnpm run typecheck")

            # pytest project
            pytest_repo = root / "PytestApp"
            pytest_repo.mkdir()
            (pytest_repo / "app.py").write_text("X = 1\n", encoding="utf-8")
            (pytest_repo / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
            self.assertEqual(detect_python_test_command(pytest_repo), "pytest -q")
            self.assertEqual(recommend_eval_command(pytest_repo), "pytest -q")

            # unittest project
            unit_repo = root / "UnitApp"
            (unit_repo / "tests").mkdir(parents=True)
            (unit_repo / "app.py").write_text("X = 1\n", encoding="utf-8")
            (unit_repo / "tests" / "test_app.py").write_text("import unittest\n", encoding="utf-8")
            self.assertEqual(recommend_eval_command(unit_repo), "python -m unittest discover -s tests")

    def test_phase3_firebase_key_skip_dirs_and_hybrid_behavioral_eval(self) -> None:
        from workflows.fullstack_web.eval_stack import evaluate_project

        # Construct synthetic keys dynamically so open-source hygiene scanner stays clean
        fake_google_key = "AIza" + "SyD" + ("E" * 32)
        fake_openai_key = "sk-" + ("T" * 24)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # 1. Firebase web app with public client apiKey + ignored .next artifact
            fb_repo = root / "FbWeb"
            (fb_repo / "src").mkdir(parents=True)
            (fb_repo / ".next").mkdir()
            (fb_repo / "package.json").write_text(
                json.dumps({"dependencies": {"next": "15.0.0", "firebase": "11.0.0"}}),
                encoding="utf-8",
            )
            (fb_repo / "tsconfig.json").write_text("{}", encoding="utf-8")
            (fb_repo / "src" / "firebase.ts").write_text(
                f'export const firebaseConfig = {{ apiKey: "{fake_google_key}", projectId: "demo" }};\n',
                encoding="utf-8",
            )
            # Secret inside .next build dir should be skipped
            (fb_repo / ".next" / "bundle.js").write_text(f'const k = "{fake_openai_key}";\n', encoding="utf-8")

            eval_res = evaluate_project(fb_repo, run_tsc=True)
            self.assertEqual(eval_res["score"], 1.0, eval_res["failures"])
            self.assertTrue(any(s["check"] == "typescript_tsc" for s in eval_res["skipped"]))

            created = bootstrap_project(fb_repo)
            proc = subprocess.run(
                [sys.executable, created["eval_template"]],
                cwd=fb_repo,
                capture_output=True,
                text=True,
                check=True,
            )
            payload = json.loads(proc.stdout.strip())
            self.assertEqual(payload["score"], 1.0, payload["failures"])
            self.assertTrue(any(s["check"] == "typescript_tsc" for s in payload["skipped"]))

            # Uncontextualized leaked secret in server.ts MUST still fail both evaluators
            (fb_repo / "src" / "server.ts").write_text(f'const secret = "{fake_openai_key}";\n', encoding="utf-8")
            self.assertLess(evaluate_project(fb_repo)["score"], 1.0)
            proc_fail = subprocess.run(
                [sys.executable, created["eval_template"]],
                cwd=fb_repo,
                capture_output=True,
                text=True,
                check=True,
            )
            fail_payload = json.loads(proc_fail.stdout.strip())
            self.assertLess(fail_payload["score"], 1.0)
            self.assertTrue(any(f["check"] == "secret_hygiene" for f in fail_payload["failures"]))

            # 2. Python project with real unittest suite executed by starter eval_suite/eval.py
            py_repo = root / "PyBehavior"
            (py_repo / "tests").mkdir(parents=True)
            (py_repo / "calc.py").write_text("def add(a, b): return a + b\n", encoding="utf-8")
            (py_repo / "tests" / "test_calc.py").write_text(
                "import unittest\n"
                "from calc import add\n"
                "class T(unittest.TestCase):\n"
                "    def test_add(self): self.assertEqual(add(2, 3), 5)\n",
                encoding="utf-8",
            )
            py_created = bootstrap_project(py_repo)
            ok_run = subprocess.run(
                [sys.executable, py_created["eval_template"]],
                cwd=py_repo,
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertEqual(json.loads(ok_run.stdout.strip())["score"], 1.0)

            # Break behavior in calc.py -> starter eval catches behavioral regression!
            (py_repo / "calc.py").write_text("def add(a, b): return a - b\n", encoding="utf-8")
            bad_run = subprocess.run(
                [sys.executable, py_created["eval_template"]],
                cwd=py_repo,
                capture_output=True,
                text=True,
                check=True,
            )
            bad_payload = json.loads(bad_run.stdout.strip())
            self.assertLess(bad_payload["score"], 1.0)
            self.assertTrue(any(f["check"] == "python_unittest" for f in bad_payload["failures"]))

    def test_phase4_ide_filtering_managed_merge_and_global_rule_skip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # 1. Existing AGENTS.md preserved + CRSI block merged idempotently
            merge_repo = root / "MergeRepo"
            merge_repo.mkdir()
            (merge_repo / "AGENTS.md").write_text("# My Existing Rules\nUse pnpm.\n", encoding="utf-8")
            bootstrap_project(merge_repo, ide="vscode")
            first_text = (merge_repo / "AGENTS.md").read_text(encoding="utf-8")
            self.assertIn("# My Existing Rules\nUse pnpm.", first_text)
            self.assertIn("<!-- crsi:start -->", first_text)
            self.assertIn("crsi-status", first_text)
            self.assertFalse((merge_repo / ".agents").exists())
            self.assertFalse((merge_repo / ".cursor").exists())
            self.assertTrue((merge_repo / ".github" / "copilot-instructions.md").exists())
            self.assertIn(".crsi_local/", (merge_repo / ".gitignore").read_text(encoding="utf-8"))

            # Re-running must be idempotent (single managed block, exact same content)
            bootstrap_project(merge_repo, ide="vscode")
            second_text = (merge_repo / "AGENTS.md").read_text(encoding="utf-8")
            self.assertEqual(first_text, second_text)
            self.assertEqual(second_text.count("<!-- crsi:start -->"), 1)

            # 2. --ide antigravity + --skip-local-rule-if-global
            fake_home = root / "home"
            install_antigravity_global(home_dir=fake_home)
            agy_repo = root / "AgyRepo"
            agy_res = bootstrap_project(
                agy_repo,
                ide="antigravity",
                skip_local_rule_if_global=True,
                home_dir=fake_home,
            )
            self.assertEqual(agy_res.get("skipped_local_rule"), "global_rule_installed")
            self.assertFalse((agy_repo / ".agents" / "rules" / "crsi-sim.md").exists())
            self.assertFalse((agy_repo / "AGENTS.md").exists())
            self.assertTrue((agy_repo / "START_PROMPT.md").exists())

            # 3. --ide minimal creates no IDE rule or prompt files
            min_repo = root / "MinimalRepo"
            bootstrap_project(min_repo, ide="minimal")
            self.assertTrue((min_repo / "sim_ledger.json").exists())
            self.assertTrue((min_repo / "eval_suite" / "eval.py").exists())
            self.assertFalse((min_repo / "AGENTS.md").exists())
            self.assertFalse((min_repo / "START_PROMPT.md").exists())
            self.assertFalse((min_repo / ".agents").exists())
            self.assertFalse((min_repo / ".cursor").exists())
            self.assertFalse((min_repo / ".github").exists())

    def test_generated_eval_template_passes_strict_crsi_eval_v1_without_legacy_flag(self) -> None:
        from crsi_kit.loop_runner import evaluate_and_select, run_evaluator, snapshot_baseline

        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "StrictStarterProj"
            (proj / "tests").mkdir(parents=True)
            (proj / "app.py").write_text("def greet():\n    return 'hello'\n", encoding="utf-8")
            (proj / "tests" / "test_app.py").write_text(
                "import unittest\n"
                "from app import greet\n"
                "class T(unittest.TestCase):\n"
                "    def test_greet(self): self.assertEqual(greet(), 'hello')\n",
                encoding="utf-8",
            )

            created = bootstrap_project(proj, ide="minimal")
            eval_cmd = f'"{sys.executable}" eval_suite/eval.py'

            # 1. Strict run_evaluator (legacy_eval=False default) accepts generated template
            strict_res = run_evaluator(eval_cmd, proj)
            self.assertEqual(strict_res.schema, "crsi.eval.v1")
            self.assertEqual(strict_res.score, 1.0)
            self.assertIs(strict_res.passed, True)
            self.assertEqual(strict_res.evaluator_type, "deterministic")
            self.assertEqual(strict_res.eval_role, "dev_signal")
            self.assertEqual(strict_res.blocking_failures, [])
            self.assertFalse(strict_res.legacy_eval)

            raw_payload = json.loads(strict_res.stdout.strip())
            self.assertEqual(raw_payload["schema"], "crsi.eval.v1")
            self.assertIs(raw_payload["passed"], True)
            self.assertTrue(Path(created["eval_template"]).is_file())
            self.assertTrue(len(raw_payload["checks"]) >= 2)

            # 2. Full crsi-run snapshot -> edit -> evaluate succeeds without --legacy-eval
            snap = snapshot_baseline(proj, targets=["app.py"], eval_cmd=eval_cmd)
            self.assertEqual(snap["baseline_score"], 1.0)
            self.assertFalse(snap["legacy_eval"])

            (proj / "app.py").write_text("def greet():\n    # clean edit\n    return 'hello'\n", encoding="utf-8")
            eval_out = evaluate_and_select(
                proj,
                problem_id="PHASE13_STRICT_TEMPLATE",
                model="TestModel",
                rationale="Verify newly scaffolded project passes strict crsi.eval.v1",
                predicted_outcome="Accepted at score 1.0 without legacy_eval",
            )
            self.assertEqual(eval_out["verdict"], "Accepted")
            self.assertEqual(eval_out["candidate_score"], 1.0)

            # 3. Blocking failure in scaffolded template fails closed in strict mode
            fake_secret = "sk-" + ("Q" * 24)
            (proj / "leak.py").write_text(f'TOKEN = "{fake_secret}"\n', encoding="utf-8")
            blocked_res = run_evaluator(eval_cmd, proj)
            self.assertEqual(blocked_res.score, 0.0)
            self.assertIs(blocked_res.passed, False)
            self.assertIn("secret_hygiene", blocked_res.blocking_failures)


if __name__ == "__main__":
    unittest.main()
