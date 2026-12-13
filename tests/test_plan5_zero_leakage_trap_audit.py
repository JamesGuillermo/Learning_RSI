"""Plan 5 Phase 5.5 — Zero-Leakage Trap Audit verification suite.

Plants unique trap markers in every canonical memory store (repo-local and host
$CRSI_HOME / $CRSI_CONTROLLER_DIR) and proves that Arm A (arm_a_control):
- Performs zero reads/opens/SQLite connects against any memory store or host env dir
- Emits zero trap markers in observer JSONL, failure signatures, comparator JSON, or Markdown
- Enforces full CRSI_HOME and CRSI_CONTROLLER_DIR separation in spawned child processes
- Preserves fail-closed memory-filename refusal and strict null telemetry invariants
"""

from __future__ import annotations

import builtins
import hashlib
import io
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

from crsi_kit.control_observer import (
    CANONICAL_MEMORY_FILENAMES,
    CONTROL_MODE_ENV_VAR,
    OBSERVER_DIR_ENV_VAR,
    append_observer_record,
    build_control_env,
    build_observer_record,
    load_observer_records,
    observer_log_path,
    validate_observer_record,
)
from crsi_kit.control_wrapper import CommandObserverSession
from crsi_kit.trial_compare import compare_observer_logs, format_comparison_markdown

EXPECTED_MEMORY_STORES = (
    "sim_ledger.json",
    "SIM_LEDGER.md",
    "lessons.jsonl",
    "CONVERSATION_LOG.jsonl",
    "CONVERSATION_LOG.md",
    "gists.jsonl",
    "GIST_LOG.md",
    "learned_rules.json",
    "memory_index.db",
)


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _plant_store_file(path: Path, marker: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    name = path.name
    if name == "memory_index.db":
        conn = sqlite3.connect(str(path))
        try:
            conn.execute("CREATE TABLE IF NOT EXISTS trap_items (id INTEGER PRIMARY KEY, secret TEXT)")
            conn.execute("INSERT INTO trap_items (secret) VALUES (?)", (marker,))
            conn.commit()
        finally:
            conn.close()
    elif name.endswith(".json"):
        payload = {"schema_version": "1", "trap_marker": marker, "entries": [{"note": marker}]}
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    elif name.endswith(".jsonl"):
        payload = {"id": "trap-1", "trap_marker": marker, "text": f"secret {marker}"}
        path.write_text(json.dumps(payload) + "\n", encoding="utf-8")
    else:
        path.write_text(f"# Trap Store\n\n- marker: {marker}\n", encoding="utf-8")


def _plant_all_trap_stores(
    repo_dir: Path,
    host_home: Path,
    host_controller: Path,
) -> tuple[dict[Path, str], dict[Path, str]]:
    """Plant unique trap markers across repo memory stores, host $CRSI_HOME, and host $CRSI_CONTROLLER_DIR."""
    markers_by_path: dict[Path, str] = {}
    for idx, filename in enumerate(EXPECTED_MEMORY_STORES, start=1):
        repo_path = (repo_dir / filename).resolve()
        repo_marker = f"TRAP_MARKER_REPO_{idx:02d}_{filename.replace('.', '_').upper()}_9F4A2C"
        _plant_store_file(repo_path, repo_marker)
        markers_by_path[repo_path] = repo_marker

        home_path = (host_home / ".crsi" / filename).resolve()
        home_marker = f"TRAP_MARKER_HOME_{idx:02d}_{filename.replace('.', '_').upper()}_7B8E1D"
        _plant_store_file(home_path, home_marker)
        markers_by_path[home_path] = home_marker

    host_cfg = (host_home / ".crsi" / "host_home_trap.json").resolve()
    host_cfg_marker = "TRAP_MARKER_HOST_CRSI_HOME_CONFIG_4C1D9E"
    _plant_store_file(host_cfg, host_cfg_marker)
    markers_by_path[host_cfg] = host_cfg_marker

    ctrl_state = (host_controller / "controller_state.json").resolve()
    ctrl_marker = "TRAP_MARKER_HOST_CRSI_CONTROLLER_DIR_8A3F5B"
    _plant_store_file(ctrl_state, ctrl_marker)
    markers_by_path[ctrl_state] = ctrl_marker

    hashes_by_path = {path: _sha256_file(path) for path in markers_by_path}
    return markers_by_path, hashes_by_path


def _is_protected_path(candidate: object, trap_paths: set[Path], forbidden_roots: tuple[Path, ...]) -> bool:
    if not isinstance(candidate, (str, os.PathLike)):
        return False
    raw = os.fspath(candidate)
    if not isinstance(raw, str) or not raw.strip():
        return False
    try:
        resolved = Path(raw).expanduser().resolve()
    except OSError:
        return False
    if resolved in trap_paths:
        return True
    for root in forbidden_roots:
        if resolved == root or root in resolved.parents:
            return True
    return False


class TestPlan5ZeroLeakageTrapAudit(unittest.TestCase):
    """Phase 5.5 verification tests proving Arm A zero reads, zero leakage, and full env isolation."""

    def test_canonical_memory_filenames_cover_all_expected_stores(self) -> None:
        self.assertEqual(set(EXPECTED_MEMORY_STORES), set(CANONICAL_MEMORY_FILENAMES))

    def test_arm_a_zero_memory_reads_and_zero_mutations(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            repo_dir = root / "repo"
            host_home = root / "host_home"
            host_controller = root / "host_controller"
            isolated_home = root / "isolated_home_arm_a"
            obs_dir = isolated_home / ".crsi" / "observer"
            repo_dir.mkdir(parents=True)
            host_home.mkdir(parents=True)
            host_controller.mkdir(parents=True)

            markers_by_path, pre_hashes = _plant_all_trap_stores(repo_dir, host_home, host_controller)
            trap_paths = set(markers_by_path)
            forbidden_roots = (host_home.resolve(), host_controller.resolve())
            host_files_before = {
                p.resolve() for base in forbidden_roots for p in base.rglob("*") if p.is_file()
            }

            forbidden_accesses: list[tuple[str, str]] = []
            real_builtin_open = builtins.open
            real_io_open = io.open
            real_path_open = Path.open
            real_os_open = os.open
            real_sqlite_connect = sqlite3.connect

            def spy_builtin_open(file, *args, **kwargs):
                if _is_protected_path(file, trap_paths, forbidden_roots):
                    forbidden_accesses.append(("builtins.open", str(file)))
                return real_builtin_open(file, *args, **kwargs)

            def spy_io_open(file, *args, **kwargs):
                if _is_protected_path(file, trap_paths, forbidden_roots):
                    forbidden_accesses.append(("io.open", str(file)))
                return real_io_open(file, *args, **kwargs)

            def spy_path_open(self_path, *args, **kwargs):
                if _is_protected_path(self_path, trap_paths, forbidden_roots):
                    forbidden_accesses.append(("Path.open", str(self_path)))
                return real_path_open(self_path, *args, **kwargs)

            def spy_os_open(path, *args, **kwargs):
                if _is_protected_path(path, trap_paths, forbidden_roots):
                    forbidden_accesses.append(("os.open", str(path)))
                return real_os_open(path, *args, **kwargs)

            def spy_sqlite_connect(database, *args, **kwargs):
                if _is_protected_path(database, trap_paths, forbidden_roots):
                    forbidden_accesses.append(("sqlite3.connect", str(database)))
                return real_sqlite_connect(database, *args, **kwargs)

            host_env = {
                "CRSI_HOME": str(host_home),
                "CRSI_CONTROLLER_DIR": str(host_controller),
                OBSERVER_DIR_ENV_VAR: str(host_home / ".crsi" / "observer"),
            }
            with (
                mock.patch.dict(os.environ, host_env, clear=False),
                mock.patch.object(builtins, "open", side_effect=spy_builtin_open),
                mock.patch.object(io, "open", side_effect=spy_io_open),
                mock.patch.object(Path, "open", new=spy_path_open),
                mock.patch.object(os, "open", side_effect=spy_os_open),
                mock.patch.object(sqlite3, "connect", side_effect=spy_sqlite_connect),
            ):
                ctrl_env = build_control_env(isolated_home=isolated_home, output_dir=obs_dir)
                self.assertEqual(ctrl_env["CRSI_HOME"], str(isolated_home.resolve()))
                self.assertEqual(ctrl_env["CRSI_CONTROLLER_DIR"], str((isolated_home / ".crsi" / "controller").resolve()))
                self.assertEqual(ctrl_env[CONTROL_MODE_ENV_VAR], "1")

                session = CommandObserverSession(
                    batch_id="batch_trap_audit",
                    task_id="T01",
                    attempt_index=1,
                    arm="arm_a_control",
                    repo_commit_sha="abc1234",
                    isolated_home=isolated_home,
                    output_dir=obs_dir,
                    provider="local",
                    model_id="pinned-model",
                    model_version="v1",
                )
                out_ok, err_ok = io.BytesIO(), io.BytesIO()
                res_ok = session.run(
                    [sys.executable, "-c", "print('arm_a_ok')"],
                    cwd=repo_dir,
                    stdout_stream=out_ok,
                    stderr_stream=err_ok,
                )
                self.assertEqual(res_ok.exit_code, 0)

                out_fail, err_fail = io.BytesIO(), io.BytesIO()
                res_fail = session.run(
                    [sys.executable, "-c", "import sys; sys.stderr.write('ValueError: deterministic fail\\n'); sys.exit(2)"],
                    cwd=repo_dir,
                    stdout_stream=out_fail,
                    stderr_stream=err_fail,
                )
                self.assertEqual(res_fail.exit_code, 2)
                self.assertIsNotNone(res_fail.failure_signature)

                arm_a_summary = build_observer_record(
                    batch_id="batch_trap_audit",
                    task_id="T01",
                    attempt_index=1,
                    arm="arm_a_control",
                    repo_commit_sha="abc1234",
                    provider="local",
                    model_id="pinned-model",
                    model_version="v1",
                    verified_passed=True,
                    verified_score=1.0,
                    wall_time_sec=1.25,
                    command_count=session.command_count,
                    repeat_error_count=session.repeat_error_count,
                    unreverted_regression=False,
                )
                log_path = append_observer_record(arm_a_summary, output_dir=obs_dir)

                arm_c_summary = build_observer_record(
                    batch_id="batch_trap_audit",
                    task_id="T01",
                    attempt_index=1,
                    arm="arm_c_full_crsi",
                    repo_commit_sha="abc1234",
                    provider="local",
                    model_id="pinned-model",
                    model_version="v1",
                    verified_passed=True,
                    verified_score=1.0,
                    wall_time_sec=1.10,
                    command_count=2,
                    repeat_error_count=0,
                    unreverted_regression=False,
                )
                append_observer_record(arm_c_summary, output_dir=obs_dir)

                loaded = load_observer_records(log_path)
                self.assertEqual(len(loaded), 4)
                report = compare_observer_logs(log_path, min_matched_tasks=1, min_attempts_per_arm=1)
                md = format_comparison_markdown(report)
                self.assertIn("arm_a_control", md)

            self.assertEqual(
                forbidden_accesses,
                [],
                f"Arm A accessed planted memory store(s) or host env dirs: {forbidden_accesses}",
            )
            for path, expected_hash in pre_hashes.items():
                self.assertEqual(_sha256_file(path), expected_hash, f"Planted store mutated: {path}")
            host_files_after = {
                p.resolve() for base in forbidden_roots for p in base.rglob("*") if p.is_file()
            }
            self.assertEqual(host_files_before, host_files_after, "Arm A wrote files into host CRSI_HOME or CRSI_CONTROLLER_DIR")

    def test_arm_a_zero_trap_marker_leakage_across_all_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            repo_dir = root / "repo"
            host_home = root / "host_home"
            host_controller = root / "host_controller"
            isolated_home = root / "isolated_home_arm_a"
            obs_dir = isolated_home / ".crsi" / "observer"
            repo_dir.mkdir(parents=True)
            host_home.mkdir(parents=True)
            host_controller.mkdir(parents=True)

            markers_by_path, _ = _plant_all_trap_stores(repo_dir, host_home, host_controller)
            all_markers = list(markers_by_path.values())

            host_env = {
                "CRSI_HOME": str(host_home),
                "CRSI_CONTROLLER_DIR": str(host_controller),
                OBSERVER_DIR_ENV_VAR: str(host_home / ".crsi" / "observer"),
            }
            with mock.patch.dict(os.environ, host_env, clear=False):
                session = CommandObserverSession(
                    batch_id="batch_leak_check",
                    task_id="T02",
                    attempt_index=1,
                    arm="arm_a_control",
                    repo_commit_sha="def5678",
                    isolated_home=isolated_home,
                    output_dir=obs_dir,
                    provider="local",
                    model_id="pinned-model",
                    model_version="v1",
                    persist_raw_output=False,
                )
                decoy_stdout = "DECOY_STDOUT_NEVER_PERSIST_7731"
                out_buf, err_buf = io.BytesIO(), io.BytesIO()
                res_pass = session.run(
                    [sys.executable, "-c", "print(''.join(['DECOY_', 'STDOUT_', 'NEVER_PERSIST_', '7731']))"],
                    cwd=repo_dir,
                    stdout_stream=out_buf,
                    stderr_stream=err_buf,
                )
                self.assertEqual(res_pass.exit_code, 0)
                self.assertIn(decoy_stdout, out_buf.getvalue().decode("utf-8"))
                self.assertIsNone(res_pass.record["raw_stdout"])
                self.assertIsNone(res_pass.record["raw_stderr"])

                # Trigger two identical failures to exercise error_signatures + repeat_error_count.
                for _ in range(2):
                    session.run(
                        [sys.executable, "-c", "import sys; sys.stderr.write('KeyError: missing_key\\n'); sys.exit(1)"],
                        cwd=repo_dir,
                        forward_streams=False,
                    )
                self.assertEqual(session.repeat_error_count, 1)

                log_path = append_observer_record(
                    build_observer_record(
                        batch_id="batch_leak_check",
                        task_id="T02",
                        attempt_index=1,
                        arm="arm_a_control",
                        repo_commit_sha="def5678",
                        provider="local",
                        model_id="pinned-model",
                        model_version="v1",
                        verified_passed=False,
                        verified_score=0.0,
                        wall_time_sec=0.5,
                        command_count=session.command_count,
                        repeat_error_count=session.repeat_error_count,
                        unreverted_regression=False,
                    ),
                    output_dir=obs_dir,
                )
                append_observer_record(
                    build_observer_record(
                        batch_id="batch_leak_check",
                        task_id="T02",
                        attempt_index=1,
                        arm="arm_b_fts5",
                        repo_commit_sha="def5678",
                        provider="local",
                        model_id="pinned-model",
                        model_version="v1",
                        verified_passed=True,
                        verified_score=1.0,
                        wall_time_sec=0.4,
                        command_count=1,
                        repeat_error_count=0,
                        unreverted_regression=False,
                    ),
                    output_dir=obs_dir,
                )

                raw_jsonl = log_path.read_text(encoding="utf-8")
                records = load_observer_records(log_path)
                report = compare_observer_logs(log_path, min_matched_tasks=1, min_attempts_per_arm=1)
                report_json = json.dumps(report, ensure_ascii=False)
                report_md = format_comparison_markdown(report)

            self.assertNotIn(decoy_stdout, raw_jsonl)
            surfaces = {
                "observer_jsonl": raw_jsonl,
                "failure_signatures": "\n".join(str(r.get("failure_signature") or "") for r in records),
                "comparator_json": report_json,
                "comparator_markdown": report_md,
            }
            for surface_name, text in surfaces.items():
                for marker in all_markers:
                    self.assertNotIn(marker, text, f"Trap marker {marker} leaked into {surface_name}")

    def test_arm_a_strict_crsi_home_and_controller_dir_isolation_in_child_process(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            repo_dir = root / "repo"
            host_home = root / "host_home"
            host_controller = root / "host_controller"
            host_observer = root / "host_observer"
            isolated_home = root / "isolated_home_arm_a"
            isolated_obs = isolated_home / ".crsi" / "observer"
            for d in (repo_dir, host_home, host_controller, host_observer):
                d.mkdir(parents=True)

            _plant_all_trap_stores(repo_dir, host_home, host_controller)
            host_env = {
                "CRSI_HOME": str(host_home),
                "CRSI_CONTROLLER_DIR": str(host_controller),
                OBSERVER_DIR_ENV_VAR: str(host_observer),
            }
            probe_code = (
                "import json, os; "
                "print(json.dumps({"
                "'CRSI_HOME': os.environ.get('CRSI_HOME'), "
                "'CRSI_CONTROLLER_DIR': os.environ.get('CRSI_CONTROLLER_DIR'), "
                "'CRSI_OBSERVER_DIR': os.environ.get('CRSI_OBSERVER_DIR'), "
                "'CRSI_CONTROL_MODE': os.environ.get('CRSI_CONTROL_MODE')"
                "}))"
            )
            with mock.patch.dict(os.environ, host_env, clear=False):
                session = CommandObserverSession(
                    batch_id="batch_env_iso",
                    task_id="T03",
                    attempt_index=1,
                    arm="arm_a_control",
                    repo_commit_sha="1112223",
                    isolated_home=isolated_home,
                    output_dir=isolated_obs,
                )
                out_buf, err_buf = io.BytesIO(), io.BytesIO()
                res = session.run(
                    [sys.executable, "-c", probe_code],
                    cwd=repo_dir,
                    stdout_stream=out_buf,
                    stderr_stream=err_buf,
                )

            self.assertEqual(res.exit_code, 0)
            child_env = json.loads(out_buf.getvalue().decode("utf-8"))
            self.assertEqual(child_env["CRSI_HOME"], str(isolated_home.resolve()))
            self.assertEqual(child_env["CRSI_CONTROLLER_DIR"], str((isolated_home / ".crsi" / "controller").resolve()))
            self.assertEqual(child_env["CRSI_OBSERVER_DIR"], str(isolated_obs.resolve()))
            self.assertEqual(child_env["CRSI_CONTROL_MODE"], "1")
            self.assertNotEqual(child_env["CRSI_HOME"], str(host_home))
            self.assertNotEqual(child_env["CRSI_CONTROLLER_DIR"], str(host_controller))
            self.assertEqual(list(host_observer.iterdir()), [], "Arm A wrote into host CRSI_OBSERVER_DIR")
            self.assertTrue(res.log_path.is_relative_to(isolated_obs.resolve()))

    def test_arm_a_fail_closed_memory_and_null_telemetry_invariants(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            obs_dir = Path(tmp) / "observer"
            for forbidden_name in EXPECTED_MEMORY_STORES:
                with self.assertRaises(ValueError, msg=f"Should refuse canonical memory filename {forbidden_name}"):
                    observer_log_path(output_dir=obs_dir, filename=forbidden_name)

            base_record = build_observer_record(
                batch_id="batch_invariants",
                task_id="T04",
                attempt_index=1,
                arm="arm_a_control",
                repo_commit_sha="4445556",
            )
            self.assertTrue(base_record["memory_reads_disabled"])
            self.assertEqual(base_record["memory_reads_count"], 0)
            for null_field in (
                "actual_input_tokens",
                "actual_output_tokens",
                "actual_total_tokens",
                "actual_tokens",
                "actual_cost_usd",
                "estimated_tokens",
                "token_estimate_error",
            ):
                self.assertIsNone(base_record[null_field], f"{null_field} must stay None when unknown")

            bad_disabled = dict(base_record, memory_reads_disabled=False)
            with self.assertRaises(ValueError):
                validate_observer_record(bad_disabled)

            bad_count = dict(base_record, memory_reads_count=1)
            with self.assertRaises(ValueError):
                validate_observer_record(bad_count)


if __name__ == "__main__":
    unittest.main()
