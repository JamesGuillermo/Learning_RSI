"""Zero-dependency Python 3.11+ stdlib JSON-RPC 2.0 stdio MCP server (`crsi-mcp`).

Implements the Model Context Protocol over stdio with dual Content-Length and
NDJSON framing, strict stderr-only diagnostics, and stdout isolation during tool
calls so non-protocol output can never corrupt the transport stream.

Supported JSON-RPC / MCP methods:
  - `initialize`
  - `notifications/initialized` (notification — no response)
  - `notifications/cancelled`   (notification — no response)
  - `ping`
  - `tools/list`
  - `tools/call`
  - `shutdown`
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
from pathlib import Path
import sys
from typing import Any, BinaryIO, TextIO

from crsi_kit import __version__
from crsi_kit.mcp_tools import TOOL_DEFINITIONS, dispatch_tool

SERVER_NAME = "crsi-mcp"
DEFAULT_PROTOCOL_VERSION = "2024-11-05"
SUPPORTED_PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
MAX_CONTENT_LENGTH = 10 * 1024 * 1024  # 10 MiB hard cap

# JSON-RPC 2.0 standard error codes
PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603


class FramingError(ValueError):
    """Raised when an incoming stdio frame has invalid headers or malformed JSON."""


def _read_exact(stream: BinaryIO, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = stream.read(n - len(buf))
        if not chunk:
            break
        buf.extend(chunk)
    return bytes(buf)


def read_message(stream: BinaryIO) -> tuple[dict[str, Any] | None, str | None]:
    """Read one JSON-RPC message using either NDJSON or Content-Length framing.

    Returns `(message_dict, framing)` where `framing` is `"ndjson"` or
    `"content-length"`, or `(None, None)` on clean EOF.
    Raises `FramingError` on malformed headers or invalid JSON payloads.
    """
    while True:
        first_line = stream.readline()
        if not first_line:
            return None, None
        stripped = first_line.strip()
        if stripped:
            break

    # NDJSON framing: line starts directly with JSON object/array
    if stripped.startswith((b"{", b"[")):
        try:
            payload = json.loads(stripped.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise FramingError(f"Malformed NDJSON message: {exc}") from exc
        if not isinstance(payload, dict):
            raise FramingError("JSON-RPC payload must be a JSON object.")
        return payload, "ndjson"

    # Content-Length framing (LSP / header-delimited stdio)
    headers: dict[str, str] = {}
    line = first_line
    while True:
        decoded = line.decode("ascii", errors="replace").strip()
        if not decoded:
            break
        if ":" not in decoded:
            raise FramingError(f"Invalid header line: {decoded[:80]}")
        key, val = decoded.split(":", 1)
        headers[key.strip().lower()] = val.strip()
        line = stream.readline()
        if not line:
            raise FramingError("Unexpected EOF while reading message headers.")

    if "content-length" not in headers:
        raise FramingError("Missing Content-Length header.")
    try:
        length = int(headers["content-length"])
    except ValueError as exc:
        raise FramingError(f"Invalid Content-Length: {headers['content-length']!r}") from exc
    if length < 0 or length > MAX_CONTENT_LENGTH:
        raise FramingError(f"Content-Length out of bounds: {length}")

    body = _read_exact(stream, length)
    if len(body) < length:
        raise FramingError(f"Unexpected EOF: expected {length} bytes, got {len(body)}.")
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise FramingError(f"Malformed JSON body: {exc}") from exc
    if not isinstance(payload, dict):
        raise FramingError("JSON-RPC payload must be a JSON object.")
    return payload, "content-length"


def write_message(stream: BinaryIO, payload: dict[str, Any], *, framing: str = "ndjson") -> None:
    """Write one JSON-RPC message using the selected framing and flush immediately."""
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if framing == "content-length":
        header = f"Content-Length: {len(body)}\r\n\r\n".encode("ascii")
        stream.write(header)
        stream.write(body)
    else:
        stream.write(body)
        stream.write(b"\n")
    stream.flush()


def _jsonrpc_result(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _jsonrpc_error(req_id: Any, code: int, message: str, data: Any = None) -> dict[str, Any]:
    err: dict[str, Any] = {"code": int(code), "message": str(message)}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": req_id, "error": err}


class StdioMCPServer:
    """Stateless-friendly JSON-RPC 2.0 stdio MCP server for `crsi-kit`."""

    def __init__(
        self,
        *,
        in_stream: BinaryIO | None = None,
        out_stream: BinaryIO | None = None,
        err_stream: TextIO | None = None,
        default_workspace: str | Path = ".",
        home_dir: str | Path | None = None,
        framing: str = "auto",
    ) -> None:
        self.in_stream: BinaryIO = in_stream if in_stream is not None else sys.stdin.buffer
        self.out_stream: BinaryIO = out_stream if out_stream is not None else sys.stdout.buffer
        self.err_stream: TextIO = err_stream if err_stream is not None else sys.stderr
        self.default_workspace = Path(default_workspace).resolve()
        self.home_dir = Path(home_dir).resolve() if home_dir is not None else None
        self.configured_framing = framing if framing in ("auto", "ndjson", "content-length") else "auto"
        self.last_framing = "ndjson" if self.configured_framing == "auto" else self.configured_framing
        self.initialized = False
        self.protocol_version = DEFAULT_PROTOCOL_VERSION

    def _log(self, message: str) -> None:
        try:
            self.err_stream.write(f"[{SERVER_NAME}] {message}\n")
            self.err_stream.flush()
        except OSError:
            pass

    def _negotiate_protocol(self, requested: Any) -> str:
        if isinstance(requested, str) and requested in SUPPORTED_PROTOCOL_VERSIONS:
            return requested
        return DEFAULT_PROTOCOL_VERSION

    def handle_message(self, msg: dict[str, Any]) -> dict[str, Any] | None:
        """Process one decoded JSON-RPC 2.0 message; return response dict or None for notifications."""
        has_id = "id" in msg
        req_id = msg.get("id")

        if msg.get("jsonrpc") != "2.0":
            return _jsonrpc_error(req_id, INVALID_REQUEST, "Invalid Request: jsonrpc must be '2.0'.")
        method = msg.get("method")
        if not isinstance(method, str) or not method:
            return _jsonrpc_error(req_id, INVALID_REQUEST, "Invalid Request: missing method string.")

        params = msg.get("params")
        if params is None:
            params = {}
        elif not isinstance(params, dict):
            if not has_id:
                return None
            return _jsonrpc_error(req_id, INVALID_PARAMS, "Invalid params: expected JSON object.")

        # Notifications (no id => never emit a JSON-RPC reply)
        if method == "notifications/initialized":
            self.initialized = True
            return _jsonrpc_result(req_id, {}) if has_id else None
        if method.startswith("notifications/"):
            return None

        if method == "initialize":
            self.protocol_version = self._negotiate_protocol(params.get("protocolVersion"))
            return _jsonrpc_result(
                req_id,
                {
                    "protocolVersion": self.protocol_version,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": SERVER_NAME, "version": __version__},
                },
            )

        if method == "ping":
            return _jsonrpc_result(req_id, {})

        if method == "shutdown":
            return _jsonrpc_result(req_id, {})

        if method == "tools/list":
            return _jsonrpc_result(req_id, {"tools": TOOL_DEFINITIONS})

        if method == "tools/call":
            return self._handle_tool_call(req_id, params)

        if not has_id:
            return None
        return _jsonrpc_error(req_id, METHOD_NOT_FOUND, f"Method not found: {method}")

    def _handle_tool_call(self, req_id: Any, params: dict[str, Any]) -> dict[str, Any]:
        tool_name = params.get("name")
        if not isinstance(tool_name, str) or not tool_name:
            return _jsonrpc_error(req_id, INVALID_PARAMS, "tools/call requires a non-empty 'name'.")
        raw_args = params.get("arguments")
        if raw_args is None:
            tool_args: dict[str, Any] = {}
        elif isinstance(raw_args, dict):
            tool_args = raw_args
        else:
            return _jsonrpc_error(req_id, INVALID_PARAMS, "tools/call 'arguments' must be an object.")

        # Isolate stdout so accidental prints inside helpers never corrupt JSON-RPC framing.
        captured_out = io.StringIO()
        try:
            with contextlib.redirect_stdout(captured_out):
                result = dispatch_tool(
                    tool_name,
                    tool_args,
                    default_workspace=self.default_workspace,
                    home_dir=self.home_dir,
                )
        except KeyError as exc:
            return _jsonrpc_error(req_id, INVALID_PARAMS, str(exc))
        except ValueError as exc:
            return _jsonrpc_result(
                req_id,
                {
                    "content": [{"type": "text", "text": json.dumps({"error": str(exc)}, ensure_ascii=False)}],
                    "isError": True,
                },
            )
        except Exception as exc:  # noqa: BLE001
            self._log(f"tool '{tool_name}' failed: {exc}")
            return _jsonrpc_result(
                req_id,
                {
                    "content": [{"type": "text", "text": json.dumps({"error": str(exc)}, ensure_ascii=False)}],
                    "isError": True,
                },
            )
        finally:
            stray = captured_out.getvalue().strip()
            if stray:
                self._log(f"captured stdout from '{tool_name}': {stray[:200]}")

        text_payload = json.dumps(result, ensure_ascii=False)
        return _jsonrpc_result(
            req_id,
            {
                "content": [{"type": "text", "text": text_payload}],
                "structuredContent": result,
                "isError": False,
            },
        )

    def serve_forever(self) -> int:
        """Run the stdio request loop until clean EOF on input stream."""
        while True:
            try:
                msg, detected_framing = read_message(self.in_stream)
            except FramingError as exc:
                self._log(f"framing error: {exc}")
                write_message(
                    self.out_stream,
                    _jsonrpc_error(None, PARSE_ERROR, str(exc)),
                    framing=self.last_framing,
                )
                continue

            if msg is None:
                return 0

            reply_framing = (
                detected_framing
                if self.configured_framing == "auto" and detected_framing
                else self.last_framing
            )
            self.last_framing = reply_framing

            response = self.handle_message(msg)
            if response is not None:
                write_message(self.out_stream, response, framing=reply_framing)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=SERVER_NAME,
        description="Zero-dependency Python 3.11+ stdlib MCP stdio server for crsi-kit.",
    )
    parser.add_argument(
        "--workspace",
        default=".",
        help="Default workspace directory when tool calls omit workspace_dir (default: current directory).",
    )
    parser.add_argument(
        "--home-dir",
        default=None,
        help="Optional override for CRSI_HOME global memory directory.",
    )
    parser.add_argument(
        "--framing",
        choices=("auto", "ndjson", "content-length"),
        default="auto",
        help="Stdio framing mode (default: auto-detect per incoming request).",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"{SERVER_NAME} {__version__}",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    server = StdioMCPServer(
        default_workspace=args.workspace,
        home_dir=args.home_dir,
        framing=args.framing,
    )
    return server.serve_forever()


if __name__ == "__main__":
    raise SystemExit(main())
