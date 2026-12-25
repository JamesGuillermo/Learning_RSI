"""Tests for Plan 12 Track 12.2A: zero-dep stdlib MCP server (`crsi-mcp`).

100% `CRSI_HOME`-isolated (`RULE-0005`) and Python 3.11+ compatible (`RULE-0006`).
"""

from __future__ import annotations

import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

from crsi_kit.convo_store import load_conversations
from crsi_kit.gist_store import add_gist
from crsi_kit.mcp_server import (
    INVALID_PARAMS,
    METHOD_NOT_FOUND,
    PARSE_ERROR,
    StdioMCPServer,
    build_parser,
    read_message,
    write_message,
)
from crsi_kit.mcp_tools import (
    RETRIEVAL_TRACE_REL,
    TOOL_DEFINITIONS,
    crsi_advise,
    crsi_log_turn,
    crsi_orient,
    crsi_retrieve,
    crsi_skills,
)
from crsi_kit.rule_store import approve_rule, propose_rule
from crsi_kit.sim_store import append_entry, init_ledger

REPO_ROOT = Path(__file__).resolve().parent.parent


def _frame_content_length(payload: dict[str, object]) -> bytes:
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return f"Content-Length: {len(body)}\r\n\r\n".encode("ascii") + body


def _frame_ndjson(payload: dict[str, object]) -> bytes:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n"


def _read_all_messages(raw: bytes) -> list[tuple[dict[str, object], str]]:
    buf = io.BytesIO(raw)
    out: list[tuple[dict[str, object], str]] = []
    while True:
        msg, framing = read_message(buf)
        if msg is None:
            break
        out.append((msg, framing or "ndjson"))
    return out


class TestPlan12MCPServer(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="crsi_plan12_mcp_")
        self.base = Path(self._tmp.name)
        self.crsi_home = self.base / "home"
        self.crsi_home.mkdir(parents=True, exist_ok=True)
        self.blank_ws = self.base / "blank_workspace"
        self.blank_ws.mkdir(parents=True, exist_ok=True)
        self.proj_ws = self.base / "sample_project"
        self.proj_ws.mkdir(parents=True, exist_ok=True)
        self._env_patch = mock.patch.dict(os.environ, {"CRSI_HOME": str(self.crsi_home)})
        self._env_patch.start()

    def tearDown(self) -> None:
        self._env_patch.stop()
        self._tmp.cleanup()

    def _seed_global_memory(self) -> None:
        add_gist(
            kind="mental_model",
            summary="Always isolate CRSI_HOME in tests so developer global memory stays clean.",
            concept_tags=["crsi_home", "isolation", "testing"],
            epistemic_status="grounded_note",
            source_mode="chat_distill",
            home_dir=self.crsi_home,
        )

    def _seed_project(self) -> None:
        ledger_path = init_ledger(self.proj_ws, project_name="sample_project")
        append_entry(
            ledger_path,
            {
                "problem_id": "AUTH_TOKEN_EXPIRY",
                "context": "auth service token validation",
                "target": "auth/session.py",
                "model": "test-model",
                "rationale": "Cache JWT expiry timestamps without clock skew leeway",
                "predicted_outcome": "Faster auth validation",
                "observed_outcome": "Failed token refresh tests under clock skew",
                "verdict": "Rejected",
                "baseline_score": 0.8,
                "candidate_score": 0.5,
                "failure_signatures": ["JWT_SKEW_FAIL"],
            },
        )
        append_entry(
            ledger_path,
            {
                "problem_id": "CSS_GRID_PADDING",
                "context": "responsive sidebar css layout",
                "target": "web/layout.css",
                "model": "test-model",
                "rationale": "Collapse sidebar padding on mobile breakpoints",
                "predicted_outcome": "Cleaner layout",
                "observed_outcome": "Broke tablet header alignment",
                "verdict": "Rejected",
                "baseline_score": 1.0,
                "candidate_score": 0.7,
                "failure_signatures": ["LAYOUT_SHIFT"],
            },
        )
        acc = append_entry(
            ledger_path,
            {
                "problem_id": "AUTH_TOKEN_REFRESH",
                "context": "auth service token refresh leeway",
                "target": "auth/session.py",
                "model": "test-model",
                "rationale": "Add 30s clock skew leeway to auth token expiry validation",
                "predicted_outcome": "All auth refresh tests pass",
                "observed_outcome": "All auth refresh tests pass",
                "verdict": "Accepted",
                "baseline_score": 0.8,
                "candidate_score": 1.0,
            },
        )
        rule = propose_rule(
            self.proj_ws,
            when="when validating auth token expiry in auth/session.py",
            action_do="include 30s clock skew leeway before rejecting tokens",
            action_avoid="strict zero-leeway timestamp comparison on auth tokens",
            because="zero leeway failed refresh tests under clock skew",
            source_refs=[acc["id"]],
            concept_tags=["auth", "token", "clock_skew"],
            path_patterns=["auth/*.py"],
        )
        approve_rule(self.proj_ws, rule["rule_id"], promote_global=True, home_dir=self.crsi_home)

    def _subprocess_env(self) -> dict[str, str]:
        env = os.environ.copy()
        env["CRSI_HOME"] = str(self.crsi_home)
        existing_py = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = str(REPO_ROOT) + (os.pathsep + existing_py if existing_py else "")
        return env

    def test_stdio_subprocess_ndjson_roundtrip_and_blank_workspace_zero_stray_files(self) -> None:
        self._seed_global_memory()
        requests = b"".join(
            [
                _frame_ndjson(
                    {
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": "initialize",
                        "params": {"protocolVersion": "2024-11-05", "clientInfo": {"name": "test"}},
                    }
                ),
                _frame_ndjson({"jsonrpc": "2.0", "method": "notifications/initialized"}),
                _frame_ndjson({"jsonrpc": "2.0", "id": 2, "method": "ping"}),
                _frame_ndjson({"jsonrpc": "2.0", "id": 3, "method": "tools/list"}),
                _frame_ndjson(
                    {
                        "jsonrpc": "2.0",
                        "id": 4,
                        "method": "tools/call",
                        "params": {
                            "name": "crsi_orient",
                            "arguments": {"query": "crsi_home isolation", "workspace_dir": str(self.blank_ws)},
                        },
                    }
                ),
                _frame_ndjson(
                    {
                        "jsonrpc": "2.0",
                        "id": 5,
                        "method": "tools/call",
                        "params": {
                            "name": "crsi_retrieve",
                            "arguments": {
                                "query": "crsi_home isolation",
                                "k": 3,
                                "scope": "auto",
                                "workspace_dir": str(self.blank_ws),
                            },
                        },
                    }
                ),
                _frame_ndjson(
                    {
                        "jsonrpc": "2.0",
                        "id": 6,
                        "method": "tools/call",
                        "params": {
                            "name": "crsi_advise",
                            "arguments": {
                                "targets": ["auth/login.py"],
                                "rationale": "Update OAuth callback validation",
                                "workspace_dir": str(self.blank_ws),
                            },
                        },
                    }
                ),
                _frame_ndjson(
                    {
                        "jsonrpc": "2.0",
                        "id": 7,
                        "method": "tools/call",
                        "params": {
                            "name": "crsi_skills",
                            "arguments": {"action": "list", "workspace_dir": str(self.blank_ws)},
                        },
                    }
                ),
                _frame_ndjson(
                    {
                        "jsonrpc": "2.0",
                        "id": 8,
                        "method": "tools/call",
                        "params": {
                            "name": "crsi_log_turn",
                            "arguments": {
                                "prompt": "Verify MCP stdio server in blank workspace",
                                "insight": "Global mode serves sparse memory with zero local files",
                                "facts": ["Uses Python stdlib only", "CRSI_HOME isolated"],
                                "pareto": "Stdio JSON-RPC + sparse tools cover 80% of agent harness needs",
                                "thinking_effort": "medium",
                                "workspace_dir": str(self.blank_ws),
                            },
                        },
                    }
                ),
            ]
        )

        proc = subprocess.run(
            [sys.executable, "-m", "crsi_kit.mcp_server", "--workspace", str(self.blank_ws)],
            input=requests,
            capture_output=True,
            env=self._subprocess_env(),
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr.decode("utf-8", errors="replace"))

        responses = _read_all_messages(proc.stdout)
        # 8 requests with ids; notification produced zero responses.
        self.assertEqual(len(responses), 8)
        self.assertTrue(all(framing == "ndjson" for _, framing in responses))

        by_id = {msg["id"]: msg for msg, _ in responses}
        self.assertEqual(by_id[1]["result"]["serverInfo"]["name"], "crsi-mcp")
        self.assertEqual(by_id[1]["result"]["protocolVersion"], "2024-11-05")
        self.assertEqual(by_id[2]["result"], {})

        tool_names = [t["name"] for t in by_id[3]["result"]["tools"]]
        self.assertEqual(
            tool_names,
            ["crsi_orient", "crsi_retrieve", "crsi_advise", "crsi_skills", "crsi_log_turn"],
        )

        orient_data = json.loads(by_id[4]["result"]["content"][0]["text"])
        self.assertFalse(by_id[4]["result"]["isError"])
        self.assertEqual(orient_data["mode"], "global")
        self.assertFalse(orient_data["initialized_project"])
        self.assertGreaterEqual(len(orient_data["gists"]), 1)

        retrieve_data = json.loads(by_id[5]["result"]["content"][0]["text"])
        self.assertEqual(retrieve_data["scope"], "global")
        self.assertFalse(retrieve_data["trace_logged"])
        self.assertGreaterEqual(len(retrieve_data["gists"]), 1)

        advise_data = json.loads(by_id[6]["result"]["content"][0]["text"])
        self.assertIn("sensitive_surface", advise_data["signals"])

        skills_data = json.loads(by_id[7]["result"]["content"][0]["text"])
        self.assertEqual(skills_data["action"], "list")
        self.assertIsInstance(skills_data["skills"], list)

        log_data = json.loads(by_id[8]["result"]["content"][0]["text"])
        self.assertTrue(log_data["logged"])
        self.assertEqual(log_data["project"], "global")

        # Crucial invariant: ZERO stray files left inside the blank workspace.
        self.assertEqual(list(self.blank_ws.rglob("*")), [])

        # Layer C turn landed strictly inside isolated CRSI_HOME.
        convos = load_conversations(home_dir=self.crsi_home)
        self.assertEqual(len(convos), 1)
        self.assertEqual(convos[0]["turn_id"], log_data["turn_id"])

    def test_stdio_subprocess_content_length_framing_with_unicode(self) -> None:
        self._seed_global_memory()
        requests = b"".join(
            [
                _frame_content_length(
                    {
                        "jsonrpc": "2.0",
                        "id": "init-1",
                        "method": "initialize",
                        "params": {"protocolVersion": "2025-03-26"},
                    }
                ),
                _frame_content_length({"jsonrpc": "2.0", "method": "notifications/initialized"}),
                _frame_content_length(
                    {
                        "jsonrpc": "2.0",
                        "id": "orient-2",
                        "method": "tools/call",
                        "params": {
                            "name": "crsi_orient",
                            "arguments": {"query": "isolation — café", "workspace_dir": str(self.blank_ws)},
                        },
                    }
                ),
            ]
        )
        proc = subprocess.run(
            [sys.executable, "-m", "crsi_kit.mcp_server"],
            input=requests,
            capture_output=True,
            env=self._subprocess_env(),
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr.decode("utf-8", errors="replace"))
        self.assertTrue(proc.stdout.startswith(b"Content-Length:"))

        responses = _read_all_messages(proc.stdout)
        self.assertEqual(len(responses), 2)
        self.assertTrue(all(framing == "content-length" for _, framing in responses))
        self.assertEqual(responses[0][0]["result"]["protocolVersion"], "2025-03-26")
        self.assertEqual(responses[1][0]["id"], "orient-2")
        self.assertFalse(responses[1][0]["result"]["isError"])
        self.assertEqual(list(self.blank_ws.rglob("*")), [])

    def test_project_orient_sparse_filtering_and_budget_cap(self) -> None:
        self._seed_global_memory()
        self._seed_project()

        orient = crsi_orient(
            query="auth token clock skew",
            workspace_dir=self.proj_ws,
            budget=600,
            home_dir=self.crsi_home,
        )
        self.assertEqual(orient["mode"], "project")
        self.assertTrue(orient["initialized_project"])
        # Strict sparse rejection filtering: CSS_GRID_PADDING must NOT leak in.
        self.assertEqual(orient["open_rejections"], ["AUTH_TOKEN_EXPIRY"])
        self.assertLessEqual(len(orient["rules"]), 3)
        self.assertLessEqual(len(orient["episodes"]), 3)
        self.assertLessEqual(len(orient["gists"]), 3)
        self.assertTrue(any(r["rule_id"] == "RULE-0001" for r in orient["rules"]))

        tight = crsi_orient(
            query="auth token clock skew",
            workspace_dir=self.proj_ws,
            budget=100,
            home_dir=self.crsi_home,
        )
        self.assertLessEqual(len(json.dumps(tight, ensure_ascii=False)), 500)

    def test_project_retrieve_logs_trace_and_respects_scopes(self) -> None:
        self._seed_global_memory()
        self._seed_project()

        res = crsi_retrieve(
            query="auth token",
            k=3,
            scope="auto",
            workspace_dir=self.proj_ws,
            session_id="sess-test-1",
            home_dir=self.crsi_home,
        )
        self.assertEqual(res["scope"], "all")
        self.assertTrue(res["trace_logged"])
        self.assertIn("RULE-0001", res["memory_ids"])
        self.assertLessEqual(len(res["episodes"]), 3)
        self.assertLessEqual(len(res["rules"]), 3)

        trace_file = self.proj_ws / RETRIEVAL_TRACE_REL
        self.assertTrue(trace_file.is_file())
        lines = [json.loads(line) for line in trace_file.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["session_id"], "sess-test-1")
        self.assertEqual(lines[0]["query"], "auth token")
        self.assertEqual(lines[0]["memory_ids"], res["memory_ids"])
        self.assertIn("timestamp", lines[0])

        # Global scope must exclude local SIM entries while finding global gist/rule.
        glob = crsi_retrieve(
            query="isolation",
            k=3,
            scope="global",
            workspace_dir=self.proj_ws,
            home_dir=self.crsi_home,
        )
        self.assertEqual(glob["scope"], "global")
        self.assertTrue(all(ep["source"] != "local" for ep in glob["episodes"]))
        self.assertGreaterEqual(len(glob["gists"]), 1)

        # Project scope on blank workspace returns empty and writes zero files.
        blank_proj = crsi_retrieve(
            query="auth token",
            k=3,
            scope="project",
            workspace_dir=self.blank_ws,
            home_dir=self.crsi_home,
        )
        self.assertEqual(blank_proj["episodes"], [])
        self.assertFalse(blank_proj["trace_logged"])
        self.assertEqual(list(self.blank_ws.rglob("*")), [])

    def test_crsi_skills_graceful_fallback_and_mocked_registry(self) -> None:
        with mock.patch("crsi_kit.mcp_tools._load_optional_skill_registry", return_value=None):
            listed = crsi_skills("list", workspace_dir=self.blank_ws, home_dir=self.crsi_home)
            self.assertEqual(listed, {"action": "list", "available": False, "skills": [], "count": 0})
            ran = crsi_skills("run", skill_id="SKL-0001", workspace_dir=self.blank_ws, home_dir=self.crsi_home)
            self.assertFalse(ran["available"])
            self.assertFalse(ran["ok"])

        fake_mod = types.SimpleNamespace(
            list_skills=lambda project_dir=None, query="", home_dir=None: [
                {"skill_id": "SKL-0001", "summary": "Verify hygiene gates", "version": 1, "entry_args": ["--strict"]}
            ],
            run_hardened_skill=lambda skill_id, args=None, project_dir=None, home_dir=None: {
                "exit_code": 0,
                "stdout": f"ran {skill_id}",
                "args": args,
            },
        )
        with mock.patch("crsi_kit.mcp_tools._load_optional_skill_registry", return_value=fake_mod):
            listed = crsi_skills("list", workspace_dir=self.blank_ws, home_dir=self.crsi_home)
            self.assertTrue(listed["available"])
            self.assertEqual(listed["count"], 1)
            self.assertEqual(listed["skills"][0]["skill_id"], "SKL-0001")
            ran = crsi_skills(
                "run",
                skill_id="SKL-0001",
                args={"strict": True},
                workspace_dir=self.blank_ws,
                home_dir=self.crsi_home,
            )
            self.assertTrue(ran["available"])
            self.assertEqual(ran["result"]["exit_code"], 0)

    def test_protocol_errors_recovery_and_stdout_isolation(self) -> None:
        in_bytes = b"".join(
            [
                b"{not valid json}\n",
                _frame_ndjson({"jsonrpc": "2.0", "id": 10, "method": "nonexistent/method"}),
                _frame_ndjson(
                    {
                        "jsonrpc": "2.0",
                        "id": 11,
                        "method": "tools/call",
                        "params": {"name": "unknown_tool", "arguments": {}},
                    }
                ),
                _frame_ndjson(
                    {
                        "jsonrpc": "2.0",
                        "id": 12,
                        "method": "tools/call",
                        "params": {"name": "crsi_retrieve", "arguments": {"query": "x", "scope": "bogus"}},
                    }
                ),
                _frame_ndjson(
                    {
                        "jsonrpc": "2.0",
                        "id": 13,
                        "method": "tools/call",
                        "params": {"name": "crsi_skills", "arguments": {"action": "list"}},
                    }
                ),
            ]
        )
        out_buf = io.BytesIO()
        err_buf = io.StringIO()

        def _noisy_dispatch(name: str, arguments: dict[str, object] | None = None, **kwargs: object) -> dict[str, object]:
            if name == "crsi_skills":
                print("NOISY_STDOUT_SHOULD_NOT_REACH_WIRE")
                return {"action": "list", "available": False, "skills": [], "count": 0}
            from crsi_kit.mcp_tools import dispatch_tool as real_dispatch

            return real_dispatch(name, arguments, **kwargs)  # type: ignore[arg-type]

        server = StdioMCPServer(
            in_stream=io.BytesIO(in_bytes),
            out_stream=out_buf,
            err_stream=err_buf,
            default_workspace=self.blank_ws,
            home_dir=self.crsi_home,
        )
        with mock.patch("crsi_kit.mcp_server.dispatch_tool", side_effect=_noisy_dispatch):
            rc = server.serve_forever()

        self.assertEqual(rc, 0)
        raw_out = out_buf.getvalue()
        self.assertNotIn(b"NOISY_STDOUT_SHOULD_NOT_REACH_WIRE", raw_out)
        self.assertIn("NOISY_STDOUT_SHOULD_NOT_REACH_WIRE", err_buf.getvalue())

        msgs = [m for m, _ in _read_all_messages(raw_out)]
        self.assertEqual(len(msgs), 5)
        self.assertEqual(msgs[0]["error"]["code"], PARSE_ERROR)
        self.assertEqual(msgs[1]["error"]["code"], METHOD_NOT_FOUND)
        self.assertEqual(msgs[2]["error"]["code"], INVALID_PARAMS)
        self.assertTrue(msgs[3]["result"]["isError"])
        self.assertFalse(msgs[4]["result"]["isError"])

    def test_write_message_and_tool_definitions_schema(self) -> None:
        self.assertEqual(len(TOOL_DEFINITIONS), 5)
        for tool in TOOL_DEFINITIONS:
            self.assertIn("name", tool)
            self.assertIn("description", tool)
            self.assertEqual(tool["inputSchema"]["type"], "object")

        buf = io.BytesIO()
        write_message(buf, {"jsonrpc": "2.0", "id": 1, "result": {"ok": True}}, framing="content-length")
        decoded, framing = read_message(io.BytesIO(buf.getvalue()))
        self.assertEqual(framing, "content-length")
        self.assertEqual(decoded, {"jsonrpc": "2.0", "id": 1, "result": {"ok": True}})

    def test_crsi_advise_and_log_turn_direct_on_initialized_project(self) -> None:
        self._seed_project()
        adv = crsi_advise(
            targets=["auth/session.py"],
            rationale="Cache JWT expiry timestamps without clock skew leeway",
            workspace_dir=self.proj_ws,
            problem_id="AUTH_TOKEN_EXPIRY",
            home_dir=self.crsi_home,
        )
        self.assertGreater(adv["risk_score"], 0.5)
        self.assertIn("duplicate_rejection", adv["signals"])

        turn = crsi_log_turn(
            prompt="Check auth token advice",
            insight="Duplicate rejection detected before editing",
            facts=["RULE-0001 active", "AUTH_TOKEN_EXPIRY rejected earlier"],
            pareto="Check crsi_advise before touching auth files",
            workspace_dir=self.proj_ws,
            home_dir=self.crsi_home,
        )
        self.assertTrue(turn["logged"])
        self.assertEqual(turn["project"], "sample_project")

    def test_in_process_lifecycle_and_cli_parser(self) -> None:
        parsed = build_parser().parse_args(["--workspace", str(self.blank_ws), "--framing", "ndjson"])
        self.assertEqual(parsed.framing, "ndjson")
        server = StdioMCPServer(default_workspace=self.blank_ws, home_dir=self.crsi_home)
        init_res = server.handle_message({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        assert init_res is not None
        self.assertEqual(init_res["result"]["serverInfo"]["name"], "crsi-mcp")
        self.assertIsNone(server.handle_message({"jsonrpc": "2.0", "method": "notifications/initialized"}))
        self.assertTrue(server.initialized)
        self.assertEqual(server.handle_message({"jsonrpc": "2.0", "id": 2, "method": "ping"}), {"jsonrpc": "2.0", "id": 2, "result": {}})
        list_res = server.handle_message({"jsonrpc": "2.0", "id": 3, "method": "tools/list"})
        assert list_res is not None
        self.assertEqual(len(list_res["result"]["tools"]), 5)
        self.assertEqual(server.handle_message({"jsonrpc": "2.0", "id": 4, "method": "shutdown"}), {"jsonrpc": "2.0", "id": 4, "result": {}})


if __name__ == "__main__":
    unittest.main()
