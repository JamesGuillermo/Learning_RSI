"""Local UI server, SSE events, frontend assets, cloud sync, profiles, and community export tests."""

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
from crsi_kit.loop_runner import (
    abort_snapshot,
    evaluate_and_select,
    run_cycle,
    snapshot_baseline,
)
from crsi_kit.profiles import (
    get_active_profile,
    import_from_cloud_config,
    save_profile,
    use_profile,
)
from crsi_kit.sim_store import (
    append_entry,
    init_ledger,
)
from crsi_kit.workspace_sync import (
    export_community_lessons,
    export_sync_bundle,
    mark_entries_synced,
    resolve_cloud_target,
)


class TestUiAndSync(IsolatedCRSITestCase):
    def test_workspace_sync_export_and_mark(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger_path = init_ledger(root, project_name="SyncProj")
            append_entry(
                ledger_path,
                {
                    "problem_id": "SYNC_CHECK",
                    "model": "Gemini 4 Hydrogen",
                    "context": "sync test",
                    "target": "prompt.txt",
                    "rationale": "Verify export bundle",
                    "predicted_outcome": "CSV and batch JSON generated",
                    "observed_outcome": "OK",
                    "baseline_score": 0.5,
                    "candidate_score": 0.8,
                    "verdict": "Accepted",
                },
            )
            bundle = export_sync_bundle(ledger_path)
            self.assertEqual(bundle["entry_count"], 1)
            self.assertTrue(Path(bundle["csv_path"]).exists())
            self.assertTrue(Path(bundle["batch_path"]).exists())
            self.assertTrue(Path(bundle["playbook_path"]).exists())

            marked = mark_entries_synced(ledger_path)
            self.assertEqual(marked, 1)
            unsynced = export_sync_bundle(ledger_path, only_unsynced=True)
            self.assertEqual(unsynced["entry_count"], 0)

    def test_profiles_multi_account_and_resolution(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp) / "home"
            proj_dir = Path(tmp) / "proj"
            proj_dir.mkdir(parents=True)

            legacy_cfg = Path(tmp) / "crsi_cloud_config.json"
            legacy_cfg.write_text(
                json.dumps(
                    {
                        "account": "alice@example.com",
                        "drive_folder_id": "folder_a",
                        "sim_master_ledger_id": "sheet_a",
                        "sim_playbook_id": "doc_a",
                    }
                ),
                encoding="utf-8",
            )
            import_from_cloud_config(legacy_cfg, profile_name="personal", home_dir=fake_home)
            save_profile(
                "work",
                account="work@example.com",
                drive_folder_id="folder_w",
                sim_master_ledger_id="sheet_w",
                sim_playbook_id="doc_w",
                set_active=False,
                home_dir=fake_home,
            )
            self.assertEqual(get_active_profile(home_dir=fake_home)["account"], "alice@example.com")
            use_profile("work", home_dir=fake_home)
            resolved = resolve_cloud_target(proj_dir, home_dir=fake_home)
            self.assertEqual(resolved["sim_master_ledger_id"], "sheet_w")

    def test_multi_project_csv_merge_preserves_other_projects(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj_a = root / "RepoA"
            proj_b = root / "RepoB"
            ledger_a = init_ledger(proj_a, project_name="RepoA")
            ledger_b = init_ledger(proj_b, project_name="RepoB")

            append_entry(
                ledger_a,
                {
                    "problem_id": "AUTH_FIX",
                    "model": "Hydrogen",
                    "context": "ctx a",
                    "target": "auth.ts",
                    "rationale": "Fix token refresh",
                    "predicted_outcome": "10/10",
                    "observed_outcome": "10/10",
                    "baseline_score": 0.5,
                    "candidate_score": 1.0,
                    "verdict": "Accepted",
                },
            )
            bundle_a = export_sync_bundle(ledger_a)

            append_entry(
                ledger_b,
                {
                    "problem_id": "SHEET_RULE",
                    "model": "Flash",
                    "context": "ctx b",
                    "target": "Code.gs",
                    "rationale": "Avoid broad range clear",
                    "predicted_outcome": "5/5",
                    "observed_outcome": "5/5",
                    "baseline_score": 0.8,
                    "candidate_score": 1.0,
                    "verdict": "Accepted",
                },
            )
            bundle_b = export_sync_bundle(ledger_b, merge_csv=bundle_a["csv_path"])
            self.assertEqual(bundle_b["entry_count"], 2)
            merged_text = Path(bundle_b["csv_path"]).read_text(encoding="utf-8")
            self.assertIn("RepoA", merged_text)
            self.assertIn("RepoB", merged_text)

    def test_community_export_strips_pii_and_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger = init_ledger(root, project_name="PrivateClinicApp")
            sample_drive_url = "https://" + "docs.google.com/" + "spreadsheets/d/" + ("A" * 24) + "/edit"
            sample_win_path = "C:\\" + "Users\\Secret\\app"
            sample_unix_path = "/ho" + "me/devuser/proj"
            append_entry(
                ledger,
                {
                    "problem_id": "APPSCRIPT_AUTH",
                    "model": "Hydrogen",
                    "context": "private context",
                    "target": "src/Code.gs",
                    "rationale": f"Fix script owned by doctor@example.com at {sample_win_path} and {sample_drive_url}",
                    "predicted_outcome": "Pass",
                    "observed_outcome": f"Passed for {sample_unix_path}",
                    "baseline_score": 0.5,
                    "candidate_score": 1.0,
                    "verdict": "Accepted",
                },
            )
            comm = export_community_lessons(ledger)
            self.assertEqual(comm["lesson_count"], 1)
            md_text = Path(comm["md_path"]).read_text(encoding="utf-8")
            self.assertNotIn("PrivateClinicApp", md_text)
            self.assertNotIn("doctor@example.com", md_text)
            self.assertNotIn(sample_win_path, md_text)
            self.assertNotIn(sample_unix_path, md_text)
            self.assertNotIn("A" * 24, md_text)
            self.assertIn("[REDACTED_EMAIL]", md_text)
            self.assertIn("[USER_HOME]", md_text)
            self.assertIn("[DRIVE_URL]", md_text)

    def test_phase5_cross_project_lessons_auto_export_and_sync_push(self) -> None:
        from crsi_kit.status import build_status, render_markdown
        from crsi_kit.workspace_sync import push_sync_bundle

        sample_win_path = "C:\\" + "Users\\DevPrivate\\repo"

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_home = root / "home"

            # 1. Repo A logs a supabase lesson (with PII) + auto_export=True
            repo_a = root / "RepoA"
            (repo_a / "supabase").mkdir(parents=True)
            target = repo_a / "policy.sql"
            target.write_text("-- old\n", encoding="utf-8")
            eval_cmd = f'"{sys.executable}" -c "import json; print(json.dumps({{\'score\': 1.0}}))"'

            res = run_cycle(
                project_dir=repo_a,
                targets=["policy.sql"],
                eval_cmd=eval_cmd,
                edit_fn=lambda: target.write_text("ENABLE ROW LEVEL SECURITY;\n", encoding="utf-8"),
                problem_id="RLS_GUARD",
                model="TestModel",
                rationale=f"Enable RLS for alice@example.com at {sample_win_path}",
                predicted_outcome="Score stays 1.0",
                stack_tags=["supabase"],
                auto_export=True,
                home_dir=fake_home,
                legacy_eval=True,
            )
            self.assertTrue(res["global_lesson_recorded"])
            self.assertTrue(Path(res["sync_export"]["csv_path"]).exists())

            # 2. Brand-new Repo B (also supabase) surfaces sanitized lesson in init & status
            repo_b = root / "RepoB"
            (repo_b / "supabase").mkdir(parents=True)
            init_b = bootstrap_project(repo_b, ide="minimal", home_dir=fake_home)
            lessons_b = init_b.get("matching_global_lessons") or []
            self.assertEqual(len(lessons_b), 1)
            self.assertEqual(lessons_b[0]["problem_id"], "RLS_GUARD")
            self.assertNotIn("alice@example.com", lessons_b[0]["rationale"])
            self.assertIn("[REDACTED_EMAIL]", lessons_b[0]["rationale"])
            self.assertIn("[USER_HOME]", lessons_b[0]["rationale"])

            status_b = build_status(repo_b, home_dir=fake_home, probe=False)
            self.assertEqual(len(status_b["cross_project_lessons"]), 1)
            md_b = render_markdown(status_b)
            self.assertIn("Cross-Project Lessons", md_b)
            self.assertIn("RLS_GUARD", md_b)

            # 3. Unrelated python-only Repo C gets no supabase lessons
            repo_c = root / "RepoC"
            repo_c.mkdir()
            (repo_c / "main.py").write_text("X = 1\n", encoding="utf-8")
            init_c = bootstrap_project(repo_c, ide="minimal", home_dir=fake_home)
            self.assertNotIn("matching_global_lessons", init_c)

            # 4. crsi-sync push: dry_run, missing gdrive fallback, failed upload fallback, and pushed
            save_profile(
                "personal",
                account="user@example.com",
                drive_folder_id="folder_demo_123",
                home_dir=fake_home,
            )
            ledger_a = repo_a / "sim_ledger.json"

            dry = push_sync_bundle(
                ledger_a,
                home_dir=fake_home,
                dry_run=True,
                which_fn=lambda name: "/fake/gdrive" if name == "gdrive" else None,
            )
            self.assertEqual(dry["status"], "dry_run")
            self.assertEqual(len(dry["commands"]), 2)
            self.assertTrue(dry["gdrive_available"])

            no_cli = push_sync_bundle(ledger_a, home_dir=fake_home, which_fn=lambda _n: None)
            self.assertEqual(no_cli["status"], "manual_fallback")

            fail_push = push_sync_bundle(
                ledger_a,
                home_dir=fake_home,
                which_fn=lambda _n: "/fake/gdrive",
                runner=lambda cmd: subprocess.CompletedProcess(cmd, 1, "", "SSL error"),
            )
            self.assertEqual(fail_push["status"], "failed_fallback")

            ok_push = push_sync_bundle(
                ledger_a,
                home_dir=fake_home,
                which_fn=lambda _n: "/fake/gdrive",
                runner=lambda cmd: subprocess.CompletedProcess(cmd, 0, "Uploaded", ""),
            )
            self.assertEqual(ok_push["status"], "pushed")
            self.assertEqual(len(ok_push["executed"]), 2)

    def test_ui_phase1_events_rotation_sanitization_and_diff_capture(self) -> None:
        from crsi_kit.events import EVENTS_FILENAME, emit_event, read_events

        sample_win_path = "C:\\" + "Users\\PrivateUi\\proj"

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # 1. Sanitization & rotation cap
            for idx in range(5):
                emit_event(
                    root,
                    "read_diary",
                    "ping",
                    f"Event {idx} for alice@example.com at {sample_win_path}",
                    max_events=3,
                )
            capped = read_events(root, limit=10)
            self.assertEqual(len(capped), 3)
            self.assertIn("Event 4", capped[-1]["summary"])
            self.assertNotIn("alice@example.com", capped[-1]["summary"])
            self.assertIn("[REDACTED_EMAIL]", capped[-1]["summary"])
            self.assertIn("[USER_HOME]", capped[-1]["summary"])

            # 2. Full pipeline stages + diff preview + no false unexpected_changes from .crsi_events.jsonl
            proj = root / "UiFlow"
            proj.mkdir()
            target = proj / "app.py"
            target.write_text("VALUE = 1\n", encoding="utf-8")
            bootstrap_project(proj, ide="minimal")
            self.assertIn(EVENTS_FILENAME, (proj / ".gitignore").read_text(encoding="utf-8"))

            eval_cmd = f'"{sys.executable}" -c "import json; print(json.dumps({{\'score\': 1.0}}))"'
            snapshot_baseline(
                proj,
                ["app.py"],
                eval_cmd,
                problem_id="UI_STAGE_TEST",
                rationale="Verify diff capture",
                legacy_eval=True,
            )
            target.write_text("VALUE = 2\nEXTRA = True\n", encoding="utf-8")
            out = evaluate_and_select(
                proj,
                problem_id="UI_STAGE_TEST",
                model="TestModel",
                rationale="Verify diff capture",
                predicted_outcome="Score remains 1.0",
                global_log=False,
            )
            self.assertEqual(out["verdict"], "Accepted")
            self.assertEqual(out["unexpected_changes"]["created"], [])
            self.assertEqual(out["unexpected_changes"]["modified"], [])

            events = read_events(proj, limit=20)
            stages = [e["stage"] for e in events]
            for expected_stage in ("read_diary", "pre_check", "snapshot", "edit_diff", "evaluate", "decision"):
                self.assertIn(expected_stage, stages)

            diff_event = next(e for e in events if e["stage"] == "edit_diff")
            diff_entry = diff_event["data"]["diffs"][0]
            self.assertTrue(diff_entry["changed"])
            self.assertEqual(diff_entry["added"], 2)
            self.assertEqual(diff_entry["removed"], 1)
            self.assertIn("+VALUE = 2", diff_entry["diff"])

            # 3. Abort emits decision/aborted
            snapshot_baseline(proj, ["app.py"], eval_cmd, legacy_eval=True)
            abort_snapshot(proj)
            after_abort = read_events(proj, limit=5)
            self.assertEqual(after_abort[-1]["stage"], "decision")
            self.assertEqual(after_abort[-1]["event_type"], "aborted")

    def test_ui_phase2_localhost_server_api_state_and_live_sse(self) -> None:
        import http.client
        import threading

        from crsi_kit.events import emit_event
        from crsi_kit.ui_server import TOKEN_PLACEHOLDER, create_server

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj = root / "StudioProj"
            fake_home = root / "home"
            proj.mkdir()
            target = proj / "app.py"
            target.write_text("V = 1\n", encoding="utf-8")
            bootstrap_project(proj, project_name="StudioProj", ide="minimal", home_dir=fake_home)

            eval_cmd = f'"{sys.executable}" -c "import json; print(json.dumps({{\'score\': 1.0}}))"'
            snapshot_baseline(proj, ["app.py"], eval_cmd, legacy_eval=True)
            target.write_text("V = 2\n", encoding="utf-8")

            server = create_server(proj, port=0, home_dir=fake_home, probe=False, poll_interval=0.05)
            host = str(server.server_address[0])
            port = int(server.server_port)
            self.assertEqual(host, "127.0.0.1")
            thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
            thread.start()

            def _get(path: str, headers: dict[str, str] | None = None) -> tuple[int, dict[str, str], bytes]:
                conn = http.client.HTTPConnection(host, port, timeout=3)
                try:
                    conn.request("GET", path, headers=headers or {})
                    resp = conn.getresponse()
                    hdrs = {k.lower(): v for k, v in resp.getheaders()}
                    return resp.status, hdrs, resp.read()
                finally:
                    conn.close()

            try:
                # 0. Unauthenticated requests to /, /api/state, and /api/stream are rejected with 401
                code_root_unauth, _hdrs, body_unauth = _get("/")
                self.assertEqual(code_root_unauth, 401)
                self.assertNotIn(server.session_token, body_unauth.decode("utf-8"))
                code_state_unauth, _hdrs, _body = _get("/api/state")
                self.assertEqual(code_state_unauth, 401)
                code_stream_unauth, _hdrs, _body = _get("/api/stream")
                self.assertEqual(code_stream_unauth, 401)

                # 1. Bootstrap via /?token=... sets HttpOnly SameSite=Strict session cookie and redirects to /
                code_boot, boot_hdrs, _body = _get(f"/?token={server.session_token}")
                self.assertEqual(code_boot, 303)
                self.assertEqual(boot_hdrs.get("location"), "/")
                set_cookie = boot_hdrs.get("set-cookie", "")
                self.assertIn("crsi_session=", set_cookie)
                self.assertIn("HttpOnly", set_cookie)
                self.assertIn("SameSite=Strict", set_cookie)
                cookie_header = {"Cookie": set_cookie.split(";", 1)[0]}

                # 1b. Authenticated GET / injects session token
                status_code, _hdrs, body = _get("/", headers=cookie_header)
                self.assertEqual(status_code, 200)
                html = body.decode("utf-8")
                self.assertIn(server.session_token, html)
                self.assertNotIn(TOKEN_PLACEHOLDER, html)

                # 2. Authenticated GET /api/state includes live snapshot diff and pipeline nodes
                status_code, _hdrs, body = _get("/api/state", headers=cookie_header)
                self.assertEqual(status_code, 200)
                state = json.loads(body.decode("utf-8"))
                self.assertEqual(state["project_name"], "StudioProj")
                self.assertTrue(state["status"]["snapshot"]["active"])
                self.assertEqual(len(state["live_diffs"]), 1)
                self.assertIn("+V = 2", state["live_diffs"][0]["diff"])
                self.assertEqual(state["pipeline"]["edit_diff"]["status"], "running")

                # 3. Authenticated GET /api/stream (via HttpOnly cookie) delivers initial frame + live push
                sse_conn = http.client.HTTPConnection(host, port, timeout=5)
                try:
                    sse_conn.request("GET", "/api/stream", headers=cookie_header)
                    stream = sse_conn.getresponse()
                    self.assertEqual(stream.status, 200)
                    self.assertIn("text/event-stream", stream.getheader("Content-Type", ""))

                    def _read_sse_json() -> dict:
                        while True:
                            line = stream.fp.readline().decode("utf-8")
                            if not line:
                                raise AssertionError("SSE stream closed early")
                            if line.startswith("data: "):
                                return json.loads(line[len("data: ") :])

                    first_frame = _read_sse_json()
                    first_count = len(first_frame["events"])

                    emit_event(proj, "read_diary", "live_ping", "SSE live push check")
                    second_frame = _read_sse_json()
                    self.assertGreater(len(second_frame["events"]), first_count)
                    self.assertEqual(second_frame["events"][-1]["event_type"], "live_ping")
                finally:
                    sse_conn.close()

                # 4. Authenticated unknown endpoint returns JSON 404
                status_code, _hdrs, _body = _get("/api/nope", headers=cookie_header)
                self.assertEqual(status_code, 404)
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=3)
                self.assertFalse(thread.is_alive())

    def test_ui_phase3_frontend_asset_offline_and_js_syntax(self) -> None:
        import re

        from crsi_kit.ui_server import TOKEN_PLACEHOLDER, UI_ASSETS_DIR, _load_index_html

        index_path = UI_ASSETS_DIR / "index.html"
        self.assertTrue(index_path.exists(), "crsi_kit/ui_assets/index.html must exist")

        rendered = _load_index_html("test-session-token-123").decode("utf-8")
        self.assertIn("test-session-token-123", rendered)
        self.assertNotIn(TOKEN_PLACEHOLDER, rendered)
        for marker in ("Live AI Safety Pipeline", "Simple Mode", "Under-the-Hood", "Dark ComfyUI", "Score Trajectory"):
            self.assertIn(marker, rendered)
        # Must remain 100% self-contained / offline (no external CDN scripts or stylesheets)
        self.assertNotRegex(rendered, r"<script[^>]+src=[\"']https?://")
        self.assertNotRegex(rendered, r"<link[^>]+href=[\"']https?://")

        # Validate embedded JS syntax via node --check
        scripts = re.findall(r"<script>(.*?)</script>", rendered, flags=re.DOTALL)
        self.assertTrue(scripts, "Expected inline <script> block in index.html")
        with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as tf:
            tf.write("\n".join(scripts))
            tmp_js = Path(tf.name)
        try:
            proc = subprocess.run(["node", "--check", str(tmp_js)], capture_output=True, text=True, timeout=10)
            self.assertEqual(proc.returncode, 0, proc.stderr)
        finally:
            tmp_js.unlink(missing_ok=True)

    def test_ui_phase4_token_security_safe_actions_and_csv_parser(self) -> None:
        import http.client
        import re
        import threading

        from crsi_kit.ui_server import UI_ASSETS_DIR, create_server

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj = root / "ActionsProj"
            fake_home = root / "home"
            proj.mkdir()
            target = proj / "app.py"
            target.write_text("X = 1\n", encoding="utf-8")
            bootstrap_project(proj, project_name="ActionsProj", ide="minimal", home_dir=fake_home)
            append_entry(
                proj / "sim_ledger.json",
                {
                    "problem_id": "UI_ACTION_CHECK",
                    "model": "TestModel",
                    "context": "test",
                    "target": "app.py",
                    "rationale": "Fix issue reported by user@example.com",
                    "predicted_outcome": "Pass",
                    "observed_outcome": "Pass",
                    "baseline_score": 0.5,
                    "candidate_score": 1.0,
                    "verdict": "Accepted",
                },
            )
            (proj / "eval_suite" / "eval.py").write_text(
                "import json\n"
                "print(json.dumps({"
                "'schema': 'crsi.eval.v1', 'score': 1.0, 'passed': True, "
                "'evaluator_type': 'deterministic', 'eval_role': 'dev_signal', "
                "'checks': [{'name': 'smoke', 'passed': True, 'detail': 'ok'}], "
                "'blocking_failures': [], 'summary': '1/1 passed'"
                "}))\n",
                encoding="utf-8",
            )
            eval_cmd = f'"{sys.executable}" eval_suite/eval.py'
            snapshot_baseline(proj, ["app.py"], eval_cmd)
            target.write_text("X = 999\n", encoding="utf-8")

            server = create_server(proj, port=0, home_dir=fake_home, probe=False, poll_interval=0.05)
            host = str(server.server_address[0])
            port = int(server.server_port)
            thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
            thread.start()

            def _post(path: str, token: str | None) -> tuple[int, dict]:
                conn = http.client.HTTPConnection(host, port, timeout=10)
                try:
                    headers = {"Content-Length": "0"}
                    if token is not None:
                        headers["X-CRSI-Token"] = token
                    conn.request("POST", path, body=b"", headers=headers)
                    resp = conn.getresponse()
                    return resp.status, json.loads(resp.read().decode("utf-8"))
                finally:
                    conn.close()

            try:
                # 1. Missing or wrong token rejected with 403
                code_missing, _ = _post("/api/actions/run-eval", None)
                code_wrong, _ = _post("/api/actions/run-eval", "wrong-token")
                self.assertEqual(code_missing, 403)
                self.assertEqual(code_wrong, 403)

                # 2. Valid token runs eval cleanly
                code_eval, eval_data = _post("/api/actions/run-eval", server.session_token)
                self.assertEqual(code_eval, 200)
                self.assertTrue(eval_data["ok"])
                self.assertEqual(eval_data["score"], 1.0)

                # 3. Valid token aborts pending snapshot and restores X = 1
                code_abort, abort_data = _post("/api/actions/abort-snapshot", server.session_token)
                self.assertEqual(code_abort, 200)
                self.assertTrue(abort_data["aborted"])
                self.assertEqual(target.read_text(encoding="utf-8"), "X = 1\n")

                # 4. Valid token exports anonymized community lessons
                code_comm, comm_data = _post("/api/actions/export-community", server.session_token)
                self.assertEqual(code_comm, 200)
                self.assertEqual(comm_data["lesson_count"], 1)
                self.assertNotIn("user@example.com", comm_data["markdown"])
                self.assertIn("[REDACTED_EMAIL]", comm_data["markdown"])

                # 5. Unknown action returns 404
                code_404, _ = _post("/api/actions/nope", server.session_token)
                self.assertEqual(code_404, 404)
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=3)

        # 6. Verify embedded RFC-4180 CSV parser handles quoted commas & escaped quotes
        html_text = (UI_ASSETS_DIR / "index.html").read_text(encoding="utf-8")
        match = re.search(r"(function parseCsvRows\(text\) \{[\s\S]*?\n    \})", html_text)
        self.assertIsNotNone(match, "parseCsvRows helper not found in index.html")
        csv_check_js = (
            match.group(1)
            + '\nconst rows = parseCsvRows(\'ID,Rationale\\r\\nSIM-1,"Fix, ""quoted"" value"\\r\\n\');'
            + '\nif (rows.length !== 2 || rows[1][1] !== \'Fix, "quoted" value\') { process.exit(1); }'
        )
        proc = subprocess.run(["node", "-e", csv_check_js], capture_output=True, text=True, timeout=10)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_ui_phase5_wheel_bundles_ui_assets(self) -> None:
        import zipfile

        import _crsi_build

        with tempfile.TemporaryDirectory() as tmp:
            whl_name = _crsi_build.build_wheel(tmp)
            with zipfile.ZipFile(Path(tmp) / whl_name, "r") as zf:
                names = set(zf.namelist())
                self.assertIn("crsi_kit/ui_server.py", names)
                self.assertIn("crsi_kit/events.py", names)
                self.assertIn("crsi_kit/ui_assets/index.html", names)

    def test_v040_phase4_ui_search_endpoint_and_frontend_syntax(self) -> None:
        import http.client
        import threading
        from urllib.parse import urlencode

        from crsi_kit.sim_store import record_global_lesson
        from crsi_kit.ui_server import create_server

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_home = root / "home"
            proj = root / "SearchStudio"
            proj.mkdir()
            bootstrap_project(proj, project_name="SearchStudio", ide="minimal", home_dir=fake_home)
            ledger = proj / "sim_ledger.json"
            append_entry(
                ledger,
                {
                    "problem_id": "CORS_HEADER",
                    "stack_tags": ["nextjs"],
                    "model": "TestModel",
                    "context": "api",
                    "target": "src/api.ts",
                    "rationale": "Avoid wildcard Access-Control-Allow-Origin with credentials",
                    "predicted_outcome": "CORS check passes",
                    "observed_outcome": "Rejected wildcard CORS config",
                    "verdict": "Rejected",
                    "failure_signatures": ["cors_wildcard_guard"],
                },
            )
            record_global_lesson(
                {
                    "problem_id": "GLOBAL_RLS",
                    "stack_tags": ["supabase"],
                    "verdict": "Rejected",
                    "score_delta": -0.4,
                    "target": "schema.sql",
                    "rationale": "Never disable row level security in production migrations",
                    "observed_outcome": "Blocked by supabase_rls_guard",
                    "failure_signatures": ["supabase_rls_guard"],
                },
                home_dir=fake_home,
            )

            server = create_server(proj, port=0, home_dir=fake_home, probe=False, poll_interval=0.05)
            host = str(server.server_address[0])
            port = int(server.server_port)
            thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
            thread.start()
            try:
                conn = http.client.HTTPConnection(host, port, timeout=5)
                try:
                    qs = urlencode({"q": "cors_wildcard_guard", "include_global": "1", "limit": "5"})
                    conn.request("GET", f"/api/search?{qs}")
                    unauth_resp = conn.getresponse()
                    unauth_resp.read()
                    self.assertEqual(unauth_resp.status, 401)

                    auth_hdrs = {"X-CRSI-Token": server.session_token}
                    conn.request("GET", f"/api/search?{qs}", headers=auth_hdrs)
                    resp = conn.getresponse()
                    data = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(resp.status, 200)
                    self.assertEqual(data["count"], 1)
                    self.assertEqual(data["results"][0]["problem_id"], "CORS_HEADER")
                    self.assertEqual(data["results"][0]["engine"], "sqlite_fts5")

                    qs_g = urlencode({"q": "supabase_rls_guard", "include_global": "1", "limit": "5"})
                    conn.request("GET", f"/api/search?{qs_g}", headers=auth_hdrs)
                    resp_g = conn.getresponse()
                    data_g = json.loads(resp_g.read().decode("utf-8"))
                    self.assertEqual(resp_g.status, 200)
                    self.assertEqual(data_g["count"], 1)
                    self.assertEqual(data_g["results"][0]["source"], "global")
                finally:
                    conn.close()
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=3)

    def test_v060_phase4_ui_advise_endpoint_and_frontend_widget(self) -> None:
        """v0.6.0 Phase 4: Web Studio /api/advise endpoint and offline-safe risk widget."""
        import http.client
        import threading
        from urllib.parse import urlencode

        from crsi_kit.ui_server import UI_ASSETS_DIR, create_server

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "StudioAdviseApp"
            root.mkdir()
            fake_home = Path(tmp) / "home"
            fake_home.mkdir()
            ledger = init_ledger(root, project_name="StudioAdviseApp", stacks=["firebase"])
            rej = append_entry(
                ledger,
                {
                    "problem_id": "RULES_OPEN",
                    "model": "ModelA",
                    "context": "Testing Firestore rules",
                    "target": "firestore.rules",
                    "rationale": "Set allow read write if true to bypass permission denied",
                    "predicted_outcome": "Reads succeed",
                    "observed_outcome": "Security evaluator blocked open wildcard rule",
                    "baseline_score": 0.5,
                    "candidate_score": 0.1,
                    "verdict": "Rejected",
                    "blocking_failures": ["open_firestore_rules"],
                    "failure_signatures": ["open_firestore_rules"],
                },
            )

            server = create_server(root, port=0, home_dir=fake_home, probe=False, poll_interval=0.05)
            host = str(server.server_address[0])
            port = int(server.server_port)
            thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
            thread.start()
            try:
                auth_hdrs = {"X-CRSI-Token": server.session_token}

                # 0. Unauthenticated /api/advise -> 401
                conn = http.client.HTTPConnection(host, port, timeout=5)
                try:
                    conn.request("GET", "/api/advise?target=firestore.rules")
                    resp = conn.getresponse()
                    resp.read()
                    self.assertEqual(resp.status, 401)
                finally:
                    conn.close()

                # 1. Missing params (authenticated) -> 400
                conn = http.client.HTTPConnection(host, port, timeout=5)
                try:
                    conn.request("GET", "/api/advise", headers=auth_hdrs)
                    resp = conn.getresponse()
                    err_body = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(resp.status, 400)
                    self.assertIn("error", err_body)
                finally:
                    conn.close()

                # 2. Clean non-sensitive edit -> 200 low risk
                conn = http.client.HTTPConnection(host, port, timeout=5)
                try:
                    qs = urlencode({"target": "src/formatters.py", "rationale": "Tidy helper docstring", "local_only": "1"})
                    conn.request("GET", f"/api/advise?{qs}", headers=auth_hdrs)
                    resp = conn.getresponse()
                    low = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(resp.status, 200)
                    self.assertEqual(low["risk_level"], "low")
                finally:
                    conn.close()

                # 3. Duplicate sensitive edit -> 200 high risk with SIM-xxxx reason
                conn = http.client.HTTPConnection(host, port, timeout=5)
                try:
                    qs = urlencode(
                        {
                            "target": "firestore.rules",
                            "rationale": "Set allow read write if true to bypass permission denied",
                            "problem_id": "RULES_OPEN",
                            "local_only": "1",
                        }
                    )
                    conn.request("GET", f"/api/advise?{qs}", headers=auth_hdrs)
                    resp = conn.getresponse()
                    high = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(resp.status, 200)
                    self.assertEqual(high["risk_level"], "high")
                    self.assertTrue(any(rej["id"] in r for r in high["reasons"]))
                finally:
                    conn.close()
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=3)

            # 4. Frontend HTML includes Pre-Edit Risk Advisor hooks
            html = (UI_ASSETS_DIR / "index.html").read_text(encoding="utf-8")
            self.assertIn("risk-advisor-panel", html)
            self.assertIn("/api/advise", html)
            self.assertIn("handleRiskCheck", html)


if __name__ == "__main__":
    unittest.main()
