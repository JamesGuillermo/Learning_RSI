"""Plan 5 Phase 5.2 tests: non-interfering passive command wrapper."""

from __future__ import annotations

import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from crsi_kit.control_observer import (
    CONTROL_MODE_ENV_VAR,
    OBSERVER_DIR_ENV_VAR,
    build_observer_record,
    load_observer_records,
    validate_observer_record,
)
from crsi_kit.control_wrapper import (
    CommandObserverSession,
    collect_git_diff_stats,
    extract_failure_signature,
    run_observed_command,
)


class TestPlan5CommandWrapper(unittest.TestCase):
    def test_exact_stdout_stderr_and_exit_code_passthrough(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            obs_dir = root / "observer"
            iso_home = root / "iso_home"
            out_buf = io.BytesIO()
            err_buf = io.BytesIO()

            code = (
                "import sys; "
                "sys.stdout.buffer.write(b'hello\\r\\nraw\\xff\\xfebytes'); "
                "sys.stdout.buffer.flush(); "
                "sys.stderr.buffer.write(b'warn\\nValueError: bad input'); "
                "sys.stderr.buffer.flush(); "
                "sys.exit(7)"
            )
            res = run_observed_command(
                [sys.executable, "-c", code],
                batch_id="batch_p52",
                task_id="T01",
                attempt_index=1,
                arm="arm_a_control",
                repo_commit_sha="abc1234",
                output_dir=obs_dir,
                isolated_home=iso_home,
                stdout_stream=out_buf,
                stderr_stream=err_buf,
            )

            expected_out = b"hello\r\nraw\xff\xfebytes"
            expected_err = b"warn\nValueError: bad input"
            self.assertEqual(out_buf.getvalue(), expected_out)
            self.assertEqual(err_buf.getvalue(), expected_err)
            self.assertEqual(res.exit_code, 7)
            self.assertFalse(res.timed_out)
            self.assertGreaterEqual(res.duration_sec, 0.0)
            self.assertEqual(res.stdout_bytes, len(expected_out))
            self.assertEqual(res.stderr_bytes, len(expected_err))
            self.assertEqual(res.failure_signature, "exit=7: ValueError: bad input")

            records = load_observer_records(res.log_path)
            self.assertEqual(len(records), 1)
            rec = records[0]
            self.assertEqual(rec["record_type"], "command_event")
            self.assertFalse(rec["raw_stdout_stderr_persisted"])
            self.assertIsNone(rec["raw_stdout"])
            self.assertIsNone(rec["raw_stderr"])
            self.assertIsNone(rec["actual_tokens"])
            self.assertIsNone(rec["actual_cost_usd"])
            self.assertIsNone(rec["estimated_tokens"])

    def test_git_diff_stats_in_repo_and_null_outside_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            repo.mkdir()
            subprocess.run(["git", "init"], cwd=str(repo), check=True, capture_output=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=str(repo), check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Test User"], cwd=str(repo), check=True, capture_output=True)
            target = repo / "app.py"
            target.write_text("line1\nline2\n", encoding="utf-8")
            subprocess.run(["git", "add", "app.py"], cwd=str(repo), check=True, capture_output=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=str(repo), check=True, capture_output=True)
            sha = subprocess.run(
                ["git", "rev-parse", "HEAD"], cwd=str(repo), check=True, capture_output=True, text=True
            ).stdout.strip()

            obs_dir = root / "observer"
            modify_code = "from pathlib import Path; Path('app.py').write_text('line1\\nline2_mod\\nline3\\n', encoding='utf-8')"
            res = run_observed_command(
                [sys.executable, "-c", modify_code],
                batch_id="batch_p52",
                task_id="T02",
                attempt_index=1,
                arm="arm_c_full_crsi",
                repo_commit_sha=sha,
                cwd=repo,
                output_dir=obs_dir,
                forward_streams=False,
            )
            self.assertEqual(res.exit_code, 0)
            self.assertIsNone(res.failure_signature)
            self.assertEqual(res.diff_stats["diff_files_changed"], 1)
            self.assertEqual(res.diff_stats["diff_lines_added"], 2)
            self.assertEqual(res.diff_stats["diff_lines_deleted"], 1)

            non_git = root / "not_a_repo"
            non_git.mkdir()
            with patch.dict(os.environ, {"GIT_CEILING_DIRECTORIES": str(root)}):
                null_stats = collect_git_diff_stats(non_git)
            self.assertIsNone(null_stats["diff_files_changed"])
            self.assertIsNone(null_stats["diff_lines_added"])
            self.assertIsNone(null_stats["diff_lines_deleted"])

    def test_sanitized_failure_signature_scrubs_secrets_and_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            obs_dir = root / "observer"
            fake_email = "alice" + "@example.com"
            fake_home = "C:" + "\\Users\\" + "SecretPerson\\proj\\app.py"
            fake_key = "sk-" + "1234567890abcdef1234567890"
            fake_drive = "https://docs." + "google.com/document/d/abc123xyz"
            secret_msg = f"RuntimeError: failed for {fake_email} at {fake_home} with key {fake_key} and {fake_drive}"
            script = root / "emit_secret_err.py"
            script.write_text(f"import sys\nsys.stderr.write({secret_msg!r})\nsys.exit(2)\n", encoding="utf-8")
            res = run_observed_command(
                [sys.executable, str(script)],
                batch_id="batch_p52",
                task_id="T03",
                attempt_index=1,
                arm="arm_a_control",
                repo_commit_sha="abc1234",
                output_dir=obs_dir,
                isolated_home=root / "iso",
                forward_streams=False,
            )
            self.assertEqual(res.exit_code, 2)
            assert res.failure_signature is not None
            self.assertTrue(res.failure_signature.startswith("exit=2: "))
            self.assertIn("[REDACTED_EMAIL]", res.failure_signature)
            self.assertIn("[USER_HOME]", res.failure_signature)
            self.assertIn("[REDACTED_SECRET]", res.failure_signature)
            self.assertIn("[DRIVE_URL]", res.failure_signature)

            raw_disk = res.log_path.read_text(encoding="utf-8")
            for forbidden in (fake_email, "SecretPerson", fake_key, "docs." + "google.com"):
                self.assertNotIn(forbidden, raw_disk)

            self.assertIsNone(extract_failure_signature(b"some stderr", b"", 0))

    def test_opt_in_raw_output_and_fail_closed_privacy_guard(self) -> None:
        base = build_observer_record(
            batch_id="b1",
            task_id="T04",
            attempt_index=1,
            arm="arm_a_control",
            repo_commit_sha="abc1234",
        )
        base["record_type"] = "command_event"
        base["raw_stdout"] = "leaked"
        with self.assertRaises(ValueError):
            validate_observer_record(base)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            obs_dir = root / "observer"
            res = run_observed_command(
                [sys.executable, "-c", "import sys; sys.stdout.write('0123456789ABCDEF'); sys.stderr.write('ERR_TAIL')"],
                batch_id="batch_p52",
                task_id="T04",
                attempt_index=1,
                arm="arm_a_control",
                repo_commit_sha="abc1234",
                output_dir=obs_dir,
                isolated_home=root / "iso",
                persist_raw_output=True,
                max_capture_bytes=8,
                forward_streams=False,
            )
            recs = load_observer_records(res.log_path)
            self.assertEqual(len(recs), 1)
            self.assertTrue(recs[0]["raw_stdout_stderr_persisted"])
            self.assertEqual(recs[0]["raw_stdout"], "89ABCDEF")
            self.assertEqual(recs[0]["raw_stderr"], "ERR_TAIL")

    def test_timeout_kills_process_and_records_timed_out_event(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            obs_dir = root / "observer"
            res = run_observed_command(
                [sys.executable, "-c", "import time; time.sleep(10)"],
                batch_id="batch_p52",
                task_id="T05",
                attempt_index=1,
                arm="arm_a_control",
                repo_commit_sha="abc1234",
                timeout_sec=0.25,
                output_dir=obs_dir,
                isolated_home=root / "iso",
                forward_streams=False,
            )
            self.assertTrue(res.timed_out)
            self.assertIsNone(res.exit_code)
            self.assertEqual(res.failure_signature, "TIMEOUT")
            recs = load_observer_records(res.log_path)
            self.assertEqual(recs[0]["status"], "timed_out")
            self.assertEqual(recs[0]["exclusion_reason"], "command_timed_out")

    def test_arm_a_control_isolation_and_session_command_count(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            obs_dir = root / "observer"
            iso_home = root / "isolated_home"
            session = CommandObserverSession(
                batch_id="batch_p52",
                task_id="T06",
                attempt_index=1,
                arm="arm_a_control",
                repo_commit_sha="abc1234",
                output_dir=obs_dir,
                isolated_home=iso_home,
            )

            out1 = io.BytesIO()
            env_probe = (
                "import json, os; print(json.dumps({"
                "'CRSI_HOME': os.environ.get('CRSI_HOME'), "
                "'CRSI_CONTROLLER_DIR': os.environ.get('CRSI_CONTROLLER_DIR'), "
                "'CRSI_CONTROL_MODE': os.environ.get('CRSI_CONTROL_MODE'), "
                "'CRSI_OBSERVER_DIR': os.environ.get('CRSI_OBSERVER_DIR')"
                "}))"
            )
            res1 = session.run([sys.executable, "-c", env_probe], stdout_stream=out1, stderr_stream=io.BytesIO())
            seen_env = json.loads(out1.getvalue().decode("utf-8"))
            self.assertEqual(seen_env["CRSI_HOME"], str(iso_home.resolve()))
            self.assertEqual(seen_env["CRSI_CONTROLLER_DIR"], str((iso_home / ".crsi" / "controller").resolve()))
            self.assertEqual(seen_env[CONTROL_MODE_ENV_VAR], "1")
            self.assertEqual(seen_env[OBSERVER_DIR_ENV_VAR], str(obs_dir.resolve()))

            res2 = session.run([sys.executable, "-c", "print('ok')"], forward_streams=False)
            self.assertEqual(res1.record["run_id"], res2.record["run_id"])
            recs = load_observer_records(res2.log_path)
            self.assertEqual([r["command_count"] for r in recs], [1, 2])
            self.assertTrue(all(r["memory_reads_disabled"] and r["memory_reads_count"] == 0 for r in recs))

            with self.assertRaises(ValueError):
                session.run("echo shell_not_allowed")  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
