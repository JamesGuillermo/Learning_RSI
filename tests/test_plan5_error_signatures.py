"""Focused tests for Plan 5 Phase 5.3: Deterministic Repeat-Error & Regression Signatures."""

from __future__ import annotations

import io
import os
from pathlib import Path
import sys
import tempfile
import unittest

from crsi_kit.control_observer import load_observer_records
from crsi_kit.control_wrapper import CommandObserverSession, extract_failure_signature
from crsi_kit.error_signatures import (
    compare_regression_signatures,
    detect_repeat_errors,
    extract_fingerprint_from_signature,
    normalize_error_signature,
)


class TestErrorSignatureNormalization(unittest.TestCase):
    """Verify transparent normalization, true-duplicate matching, and anti-false-duplicate guards."""

    def test_passing_and_timeout_edge_cases(self) -> None:
        self.assertIsNone(normalize_error_signature("some warning", "", exit_code=0))
        timeout_sig = normalize_error_signature("ignored", "", exit_code=None, timed_out=True)
        self.assertIsNotNone(timeout_sig)
        assert timeout_sig is not None
        self.assertEqual(timeout_sig.canonical, "TIMEOUT")
        self.assertEqual(timeout_sig.compact_signature(), "TIMEOUT")
        self.assertEqual(timeout_sig.rules_applied, ("timeout",))

    def test_true_duplicates_match_across_transient_noise(self) -> None:
        tb_win = (
            "Traceback (most recent call last):\n"
            '  File "C:\\Users\\Alice\\AppData\\Local\\Temp\\tmp9a8b7c\\pkg\\parser.py", line 42, in parse_item\n'
            "    return transform(obj)\n"
            "TypeError: object <Node at 0x000001A2B3C4D5E6> failed at 2026-12-13T10:15:01.123+08:00 "
            "req=550e8400-e29b-41d4-a716-446655440000 pid=12345 in 1.24s\n"
        )
        tb_posix = (
            "Traceback (most recent call last):\n"
            '  File "/tmp/pytest-of-bob/pytest-0/test_run0/pkg/parser.py", line 99, in parse_item\n'
            "    return transform(obj)\n"
            "TypeError: object <Node at 0x7f9a1b2c3d40> failed at 2026-12-14 02:04:09Z "
            "req=123e4567-e89b-12d3-a456-426614174000 pid=99887 in 0.42s\n"
        )
        sig_a = normalize_error_signature(tb_win, "", exit_code=1)
        sig_b = normalize_error_signature(tb_posix, "", exit_code=1)
        assert sig_a is not None and sig_b is not None

        self.assertEqual(sig_a.fingerprint, sig_b.fingerprint)
        self.assertEqual(sig_a.canonical, sig_b.canonical)
        self.assertEqual(sig_a.error_type, "TypeError")
        self.assertEqual(sig_a.location, "<TMP>/pkg/parser.py:parse_item")
        for expected_rule in ("temp_path", "timestamp", "uuid", "memory_addr", "pid_tid", "duration"):
            self.assertIn(expected_rule, sig_a.rules_applied)
            self.assertIn(expected_rule, sig_b.rules_applied)

    def test_true_duplicate_matches_across_worktree_and_temp_paths(self) -> None:
        tb_wt = (
            "Traceback (most recent call last):\n"
            '  File "/repo/.crsi_worktrees/wt_20261213_101948_6f030c/pkg/core.py", line 17, in load\n'
            "ValueError: missing schema_version at pkg/core.py:17:4\n"
        )
        tb_tmp = (
            "Traceback (most recent call last):\n"
            '  File "/var/folders/ab/cdef1234/T/tmp888/pkg/core.py", line 83, in load\n'
            "ValueError: missing schema_version at pkg\\core.py:83:9\n"
        )
        sig_a = normalize_error_signature(tb_wt, "", exit_code=1)
        sig_b = normalize_error_signature(tb_tmp, "", exit_code=1)
        assert sig_a is not None and sig_b is not None
        self.assertEqual(sig_a.fingerprint, sig_b.fingerprint)
        self.assertIn("line_col_number", sig_a.rules_applied)

    def test_anti_false_duplicate_same_exception_distinct_causes(self) -> None:
        sig_a = normalize_error_signature("ValueError: invalid literal for int() with base 10: 'abc'", "", 1)
        sig_b = normalize_error_signature("ValueError: score must be within [0.0, 1.0]", "", 1)
        assert sig_a is not None and sig_b is not None
        self.assertNotEqual(sig_a.fingerprint, sig_b.fingerprint)

    def test_anti_false_duplicate_same_exception_distinct_locations(self) -> None:
        tb_file_a = (
            "Traceback (most recent call last):\n"
            '  File "/workspace/app/pkg/auth.py", line 21, in load\n'
            "KeyError: 'token'\n"
        )
        tb_file_b = (
            "Traceback (most recent call last):\n"
            '  File "/workspace/app/pkg/billing.py", line 21, in load\n'
            "KeyError: 'token'\n"
        )
        tb_func_b = (
            "Traceback (most recent call last):\n"
            '  File "/workspace/app/pkg/auth.py", line 21, in validate\n'
            "KeyError: 'token'\n"
        )
        sig_a = normalize_error_signature(tb_file_a, "", 1)
        sig_b = normalize_error_signature(tb_file_b, "", 1)
        sig_c = normalize_error_signature(tb_func_b, "", 1)
        assert sig_a is not None and sig_b is not None and sig_c is not None
        self.assertNotEqual(sig_a.fingerprint, sig_b.fingerprint)
        self.assertNotEqual(sig_a.fingerprint, sig_c.fingerprint)
        self.assertNotEqual(sig_b.fingerprint, sig_c.fingerprint)

    def test_anti_false_duplicate_preserves_semantic_numbers_ports_and_short_hex(self) -> None:
        s_404 = normalize_error_signature("AssertionError: assert 200 == 404", "", 1)
        s_500 = normalize_error_signature("AssertionError: assert 200 == 500", "", 1)
        assert s_404 is not None and s_500 is not None
        self.assertNotEqual(s_404.fingerprint, s_500.fingerprint)

        s_arg2 = normalize_error_signature("TypeError: f() takes 2 positional arguments but 3 were given", "", 1)
        s_arg4 = normalize_error_signature("TypeError: f() takes 1 positional argument but 4 were given", "", 1)
        assert s_arg2 is not None and s_arg4 is not None
        self.assertNotEqual(s_arg2.fingerprint, s_arg4.fingerprint)

        s_hex1 = normalize_error_signature("ValueError: unexpected opcode 0x10", "", 1)
        s_hex2 = normalize_error_signature("ValueError: unexpected opcode 0x20", "", 1)
        assert s_hex1 is not None and s_hex2 is not None
        self.assertNotEqual(s_hex1.fingerprint, s_hex2.fingerprint)

        s_port1 = normalize_error_signature("ConnectionError: refused at localhost:8080", "", 1)
        s_port2 = normalize_error_signature("ConnectionError: refused at localhost:9090", "", 1)
        assert s_port1 is not None and s_port2 is not None
        self.assertNotEqual(s_port1.fingerprint, s_port2.fingerprint)

    def test_anti_false_duplicate_distinct_pytest_nodes_and_exit_codes(self) -> None:
        p1 = normalize_error_signature("FAILED tests/test_a.py::test_alpha - AssertionError: mismatch", "", 1)
        p2 = normalize_error_signature("FAILED tests/test_a.py::test_beta - AssertionError: mismatch", "", 1)
        assert p1 is not None and p2 is not None
        self.assertNotEqual(p1.fingerprint, p2.fingerprint)

        e1 = normalize_error_signature("fatal: command failed", "", exit_code=1)
        e2 = normalize_error_signature("fatal: command failed", "", exit_code=2)
        assert e1 is not None and e2 is not None
        self.assertNotEqual(e1.fingerprint, e2.fingerprint)

    def test_privacy_sanitization_before_fingerprinting(self) -> None:
        # Dynamically construct synthetic secret/email so tests/test_hygiene.py stays clean.
        fake_key = "sk-" + "A" * 20
        fake_email = "dev.user" + "@example.test"
        raw_err = f"RuntimeError: auth failed for {fake_email} with token {fake_key}"
        sig = normalize_error_signature(raw_err, "", exit_code=1)
        assert sig is not None
        compact = sig.compact_signature()
        self.assertNotIn(fake_key, compact)
        self.assertNotIn(fake_email, compact)
        self.assertIn("[REDACTED_SECRET]", compact)
        self.assertIn("[REDACTED_EMAIL]", compact)
        self.assertIn("privacy_sanitize", sig.rules_applied)


class TestRepeatErrorAndRegressionDetection(unittest.TestCase):
    """Verify deterministic repeat-error counts, regression comparison, and wrapper session integration."""

    def test_detect_repeat_errors_single_and_cross_attempt(self) -> None:
        s1 = extract_failure_signature(
            b'File "/tmp/tmp111/pkg/a.py", line 10, in run\nValueError: bad input at 2026-12-13T10:00:00Z\n',
            b"",
            1,
        )
        s2 = extract_failure_signature(
            b'File "/tmp/tmp222/pkg/a.py", line 25, in run\nValueError: bad input at 2026-12-13T10:05:00Z\n',
            b"",
            1,
        )
        s3 = extract_failure_signature(
            b'File "/tmp/tmp333/pkg/b.py", line 10, in run\nValueError: bad input at 2026-12-13T10:06:00Z\n',
            b"",
            1,
        )
        events = [
            {"exit_code": 0, "failure_signature": None},
            {"exit_code": 1, "failure_signature": s1},
            {"exit_code": 1, "failure_signature": s2},
            {"exit_code": 1, "failure_signature": s3},
            {"exit_code": 1, "failure_signature": s1},
        ]
        report = detect_repeat_errors(events)
        self.assertEqual(report.total_failures, 4)
        self.assertEqual(report.unique_signatures, 2)
        self.assertEqual(report.repeat_error_count, 2)
        self.assertEqual(len(report.repeated_groups), 1)
        self.assertEqual(report.repeated_groups[0].count, 3)
        self.assertEqual(report.repeated_groups[0].event_indices, (2, 3, 5))

    def test_compare_regression_signatures_honest_null_and_root_cause_shift(self) -> None:
        # Unknown/empty baseline or final MUST stay None (Plan 05 Rule 12).
        unknown = compare_regression_signatures({}, {"check_a": True})
        self.assertIsNone(unknown.unreverted_regression)

        clean = compare_regression_signatures({"check_a": True, "check_b": True}, {"check_a": True, "check_b": True})
        self.assertFalse(clean.unreverted_regression)
        self.assertEqual(clean.regressed_checks, ())

        base = {
            "check_pass_then_fail": {"passed": True},
            "check_pass_then_missing": {"passed": True},
            "check_fail_then_pass": {"passed": False, "error": "AssertionError: old bug"},
            "check_same_fail": {
                "passed": False,
                "error": 'File "/tmp/tmp1/m.py", line 10, in f\nKeyError: "x" at 2026-12-13T01:00:00Z',
            },
            "check_shifted_fail": {
                "passed": False,
                "error": 'File "/tmp/tmp1/m.py", line 10, in f\nKeyError: "x"',
            },
        }
        final = {
            "check_pass_then_fail": {"passed": False, "error": "RuntimeError: broke invariant"},
            "check_fail_then_pass": {"passed": True},
            "check_same_fail": {
                "passed": False,
                "error": 'File "/tmp/tmp9/m.py", line 88, in f\nKeyError: "x" at 2026-12-13T09:00:00Z',
            },
            "check_shifted_fail": {
                "passed": False,
                "error": 'File "/tmp/tmp9/m.py", line 88, in f\nValueError: wrong type',
            },
        }
        reg = compare_regression_signatures(base, final)
        self.assertTrue(reg.unreverted_regression)
        self.assertEqual(reg.regressed_checks, ("check_pass_then_fail",))
        self.assertEqual(reg.missing_baseline_checks, ("check_pass_then_missing",))
        self.assertEqual(reg.newly_passing_checks, ("check_fail_then_pass",))
        self.assertIn("check_pass_then_fail", reg.regression_signatures)
        self.assertEqual(reg.regression_signatures["check_pass_then_missing"], "MISSING_BASELINE_CHECK")

        persisting_by_name = {p.check_name: p for p in reg.persisting_failures}
        self.assertTrue(persisting_by_name["check_same_fail"].same_root_error)
        self.assertFalse(persisting_by_name["check_shifted_fail"].same_root_error)

    def test_command_observer_session_tracks_repeat_error_count_without_false_duplicates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            iso_home = tmp_path / "isolated_home"
            out_dir = tmp_path / "observer_out"
            iso_home.mkdir()
            env = dict(os.environ)
            env["CRSI_HOME"] = str(iso_home)
            env["CRSI_CONTROLLER_DIR"] = str(iso_home / ".crsi" / "controller")

            session = CommandObserverSession(
                batch_id="batch_p53",
                task_id="T01",
                attempt_index=1,
                arm="arm_a_control",
                repo_commit_sha="deadbeef",
                output_dir=out_dir,
                home_dir=iso_home,
                isolated_home=iso_home,
            )

            script_1 = (
                "import sys; "
                "sys.stderr.write('File \"/tmp/tmp111/pkg/m.py\", line 12, in f\\n"
                "ValueError: bad schema at 2026-12-13T10:00:00Z\\n'); sys.exit(1)"
            )
            script_2 = (
                "import sys; "
                "sys.stderr.write('File \"/tmp/tmp999/pkg/m.py\", line 77, in f\\n"
                "ValueError: bad schema at 2026-12-13T11:30:00Z\\n'); sys.exit(1)"
            )
            script_3_distinct = (
                "import sys; "
                "sys.stderr.write('File \"/tmp/tmp999/pkg/other.py\", line 77, in f\\n"
                "ValueError: bad schema at 2026-12-13T11:35:00Z\\n'); sys.exit(1)"
            )

            r1 = session.run([sys.executable, "-c", script_1], env=env, stdout_stream=io.BytesIO(), stderr_stream=io.BytesIO())
            r2 = session.run([sys.executable, "-c", script_2], env=env, stdout_stream=io.BytesIO(), stderr_stream=io.BytesIO())
            r3 = session.run([sys.executable, "-c", script_3_distinct], env=env, stdout_stream=io.BytesIO(), stderr_stream=io.BytesIO())

            self.assertEqual(r1.record["repeat_error_count"], 0)
            self.assertEqual(r2.record["repeat_error_count"], 1)
            self.assertEqual(r3.record["repeat_error_count"], 1)
            self.assertEqual(session.repeat_error_count, 1)

            fp1 = extract_fingerprint_from_signature(r1.failure_signature)
            fp2 = extract_fingerprint_from_signature(r2.failure_signature)
            fp3 = extract_fingerprint_from_signature(r3.failure_signature)
            self.assertEqual(fp1, fp2)
            self.assertNotEqual(fp1, fp3)

            records = load_observer_records(output_dir=out_dir)
            self.assertEqual(len(records), 3)
            self.assertEqual(detect_repeat_errors(records).repeat_error_count, 1)


if __name__ == "__main__":
    unittest.main()
