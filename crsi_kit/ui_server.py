"""Zero-dependency localhost Web Studio server (HTTP + SSE) for crsi-kit.

Serves a ComfyUI-inspired live pipeline dashboard bound strictly to 127.0.0.1,
streaming real-time updates from .crsi_events.jsonl, .crsi_state.json,
sim_ledger.json, and active target file diffs via Server-Sent Events (SSE).
"""

from __future__ import annotations

import argparse
import hmac
import html as html_lib
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import sys
import threading
import time
from typing import Any
from urllib.parse import parse_qs, urlparse
import webbrowser

from crsi_kit import __version__
from crsi_kit.events import EVENTS_FILENAME, PIPELINE_STAGES, compute_snapshot_diffs, emit_event, read_events
from crsi_kit.loop_runner import STATE_FILENAME, abort_snapshot, run_evaluator
from crsi_kit.memory_index import search_memories
from crsi_kit.risk_advisor import assess_edit_risk
from crsi_kit.sim_store import VALID_VERDICTS, load_ledger
from crsi_kit.stack_detector import recommend_eval_command
from crsi_kit.status import build_status, probe_tools
from crsi_kit.ui_dashboard import (
    dashboard_fingerprint_extras,
    handle_dashboard_get,
    handle_dashboard_post,
    inject_dashboard_assets,
    run_fast_health_card,
)
from crsi_kit.workspace_sync import export_community_lessons

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
TOKEN_PLACEHOLDER = "__CRSI_SESSION_TOKEN__"
SESSION_COOKIE_NAME = "crsi_session"
MAX_POST_BODY_BYTES = 65536
UI_ASSETS_DIR = Path(__file__).resolve().parent / "ui_assets"
_HTML_CSP = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "connect-src 'self'; "
    "frame-ancestors 'none'; "
    "base-uri 'none'; "
    "form-action 'self'"
)

_FALLBACK_HTML = (
    f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'/><title>CRSI Studio v{__version__}</title></head>"
    f"<body><h1>CRSI Studio Local Server v{__version__}</h1><pre id='out'>Connecting...</pre>"
    f"<script>window.__CRSI_TOKEN__=\"{TOKEN_PLACEHOLDER}\";"
    "new EventSource('/api/stream').addEventListener('state',e=>{"
    "document.getElementById('out').textContent=e.data;});</script></body></html>\n"
)


def _file_stat_sig(path: Path) -> tuple[bool, int, int]:
    try:
        st = path.stat()
        return (True, int(st.st_size), int(st.st_mtime_ns))
    except OSError:
        return (False, 0, 0)


def compute_state_fingerprint(
    project_dir: str | Path,
    home_dir: str | Path | None = None,
) -> tuple[Any, ...]:
    """Fast stat-only fingerprint for SSE change detection (zero external deps)."""
    root = Path(project_dir).resolve()
    sig: list[Any] = [
        _file_stat_sig(root / "sim_ledger.json"),
        _file_stat_sig(root / STATE_FILENAME),
        _file_stat_sig(root / EVENTS_FILENAME),
        _file_stat_sig(root / "START_PROMPT.md"),
        dashboard_fingerprint_extras(root, home_dir=home_dir),
    ]
    state_file = root / STATE_FILENAME
    if state_file.exists():
        try:
            state = json.loads(state_file.read_text(encoding="utf-8"))
            for rel in sorted((state.get("backups") or {}).keys()):
                sig.append((rel, _file_stat_sig((root / rel).resolve())))
        except (OSError, json.JSONDecodeError):
            pass
    return tuple(sig)


def _derive_pipeline_nodes(
    events: list[dict[str, Any]],
    snapshot_active: bool,
    live_diffs: list[dict[str, Any]],
    ledger_total: int,
) -> dict[str, dict[str, Any]]:
    """Compute live visual state for each of the 6 ComfyUI-style pipeline nodes."""
    nodes: dict[str, dict[str, Any]] = {
        stage: {"stage": stage, "status": "idle", "summary": "Waiting", "timestamp": None, "data": {}}
        for stage in PIPELINE_STAGES
    }

    if ledger_total > 0:
        nodes["read_diary"]["status"] = "ok"
        nodes["read_diary"]["summary"] = f"Loaded {ledger_total} diary entry(ies)"

    # Replay events from the latest cycle boundary (or full list if short)
    cycle_start = 0
    for idx, ev in enumerate(events):
        if ev.get("stage") in ("read_diary", "snapshot") and ev.get("event_type") in ("snapshot_created",):
            cycle_start = max(0, idx - 1)
    for ev in events[cycle_start:]:
        stage = ev.get("stage")
        if stage in nodes:
            nodes[stage] = {
                "stage": stage,
                "status": ev.get("status", "ok"),
                "summary": ev.get("summary", ""),
                "timestamp": ev.get("timestamp"),
                "event_type": ev.get("event_type"),
                "data": ev.get("data") or {},
            }

    if snapshot_active:
        nodes["snapshot"]["status"] = "warn"
        if not nodes["snapshot"]["summary"] or nodes["snapshot"]["summary"] == "Waiting":
            nodes["snapshot"]["summary"] = "Active backup pending"
        changed_files = [d["file"] for d in live_diffs if d.get("changed")]
        if changed_files:
            nodes["edit_diff"] = {
                "stage": "edit_diff",
                "status": "running",
                "summary": f"Edited {', '.join(changed_files)} (awaiting evaluate)",
                "timestamp": nodes["edit_diff"].get("timestamp"),
                "event_type": "live_edit",
                "data": {"diffs": live_diffs},
            }
        else:
            nodes["edit_diff"]["status"] = "running"
            nodes["edit_diff"]["summary"] = "Ready for 1 focused edit"
        nodes["evaluate"]["status"] = "idle"
        nodes["evaluate"]["summary"] = "Waiting for crsi-run evaluate"
        nodes["decision"]["status"] = "idle"
        nodes["decision"]["summary"] = "Pending evaluation"

    return nodes


def collect_ui_state(
    project_dir: str | Path,
    home_dir: str | Path | None = None,
    cached_tools: dict[str, dict[str, Any]] | None = None,
    event_limit: int = 80,
) -> dict[str, Any]:
    """Gather a complete, read-only JSON payload for GET /api/state and SSE frames."""
    root = Path(project_dir).resolve()
    status = build_status(root, home_dir=home_dir, probe=False)
    if cached_tools is not None:
        status["tools"] = cached_tools

    entries: list[dict[str, Any]] = []
    ledger_path = root / "sim_ledger.json"
    if ledger_path.exists():
        try:
            entries = load_ledger(ledger_path).get("entries") or []
        except (OSError, ValueError, json.JSONDecodeError):
            entries = []

    live_diffs: list[dict[str, Any]] = []
    state_file = root / STATE_FILENAME
    snapshot_active = bool((status.get("snapshot") or {}).get("active"))
    if snapshot_active and state_file.exists():
        try:
            snap_raw = json.loads(state_file.read_text(encoding="utf-8"))
            live_diffs = compute_snapshot_diffs(root, snap_raw.get("backups") or {})
        except (OSError, ValueError, json.JSONDecodeError):
            live_diffs = []

    start_prompt = ""
    prompt_path = root / "START_PROMPT.md"
    if prompt_path.exists():
        try:
            start_prompt = prompt_path.read_text(encoding="utf-8")[:16000]
        except OSError:
            start_prompt = ""

    events = read_events(root, limit=event_limit)
    pipeline = _derive_pipeline_nodes(events, snapshot_active, live_diffs, len(entries))

    return {
        "version": __version__,
        "project_name": (status.get("ledger") or {}).get("project") or root.name,
        "project_root": str(root),
        "status": status,
        "entries": entries,
        "live_diffs": live_diffs,
        "events": events,
        "pipeline": pipeline,
        "pipeline_order": list(PIPELINE_STAGES),
        "start_prompt": start_prompt,
    }


def _load_index_html(session_token: str) -> bytes:
    asset = UI_ASSETS_DIR / "index.html"
    template = asset.read_text(encoding="utf-8") if asset.exists() else _FALLBACK_HTML
    rendered = inject_dashboard_assets(template, UI_ASSETS_DIR).replace(TOKEN_PLACEHOLDER, session_token)
    return rendered.encode("utf-8")


def _render_unlock_html(error_msg: str = "") -> bytes:
    """Minimal static unlock form containing zero project metadata or session secrets."""
    err_html = (
        f'<p class="err" role="alert">{html_lib.escape(error_msg)}</p>'
        if error_msg
        else ""
    )
    page = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>CRSI Studio — Session Required</title>
  <style>
    body {{ font-family: system-ui, -apple-system, sans-serif; max-width: 460px; margin: 64px auto; padding: 0 18px; color: #0f172a; background: #f8fafc; }}
    .card {{ background: #fff; border: 1px solid #dbe3ef; border-radius: 14px; padding: 24px; box-shadow: 0 6px 20px rgba(15, 23, 42, 0.06); }}
    h1 {{ margin: 0 0 8px; font-size: 1.2rem; }}
    p {{ color: #475569; font-size: 0.9rem; line-height: 1.5; }}
    .err {{ color: #b91c1c; background: #fee2e2; border: 1px solid #fecaca; border-radius: 8px; padding: 8px 10px; font-size: 0.85rem; }}
    label {{ display: block; font-size: 0.82rem; font-weight: 600; margin: 14px 0 6px; }}
    input {{ width: 100%; box-sizing: border-box; padding: 9px 11px; border-radius: 8px; border: 1px solid #cbd5e1; font-family: ui-monospace, monospace; font-size: 0.86rem; }}
    button {{ margin-top: 12px; width: 100%; padding: 9px 14px; border: none; border-radius: 8px; background: #2563eb; color: #fff; font-weight: 600; cursor: pointer; }}
  </style>
</head>
<body>
  <div class="card">
    <h1>CRSI Studio — Authentication Required</h1>
    <p>Open the launch URL printed by <code>crsi-ui</code> in your terminal, or paste the session token below to unlock this local session.</p>
    {err_html}
    <form method="POST" action="/auth">
      <label for="token">Session Token</label>
      <input id="token" name="token" type="password" autocomplete="off" required placeholder="Paste crsi-ui session token" />
      <button type="submit">Unlock Studio</button>
    </form>
  </div>
</body>
</html>
"""
    return page.encode("utf-8")


class CRSIStudioServer(ThreadingHTTPServer):
    """Localhost-only ThreadingHTTPServer carrying project state & SSE shutdown signal."""

    allow_reuse_address = True
    daemon_threads = True

    def __init__(
        self,
        server_address: tuple[str, int],
        project_dir: str | Path,
        home_dir: str | Path | None = None,
        probe: bool = True,
        poll_interval: float = 0.5,
    ) -> None:
        bind_host = str(server_address[0]).strip()
        if bind_host != DEFAULT_HOST:
            raise ValueError(f"CRSIStudioServer must bind strictly to {DEFAULT_HOST}, got {bind_host!r}")
        self.project_dir = Path(project_dir).resolve()
        self.home_dir = Path(home_dir).resolve() if home_dir else None
        self.session_token = secrets.token_urlsafe(24)
        self.cookie_token = secrets.token_urlsafe(24)
        self.poll_interval = max(0.05, float(poll_interval))
        self.stop_event = threading.Event()
        self.cached_tools: dict[str, dict[str, Any]] = {}
        self.cached_health_card: dict[str, Any] | None = None
        super().__init__(server_address, _CRSIRequestHandler)

        if probe:
            # Probe local CLIs once in the background so server startup is instantaneous
            threading.Thread(target=self._populate_tools, daemon=True).start()

    @property
    def launch_url(self) -> str:
        """One-click localhost URL carrying the bootstrap session token."""
        return f"http://{DEFAULT_HOST}:{self.server_port}/?token={self.session_token}"

    def _populate_tools(self) -> None:
        try:
            self.cached_tools = probe_tools()
        except Exception:  # noqa: BLE001
            self.cached_tools = {}
        try:
            self.cached_health_card = run_fast_health_card(self.project_dir)
        except Exception:  # noqa: BLE001
            self.cached_health_card = None

    def handle_error(self, request: Any, client_address: Any) -> None:
        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)):
            return
        super().handle_error(request, client_address)

    def shutdown(self) -> None:
        self.stop_event.set()
        super().shutdown()


class _CRSIRequestHandler(BaseHTTPRequestHandler):
    server: CRSIStudioServer  # type: ignore[assignment]

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        # Suppress noisy per-request stderr logs
        return

    def _send_bytes(
        self,
        status: int,
        content_type: str,
        body: bytes,
        *,
        extra_headers: list[tuple[str, str]] | None = None,
        is_html: bool = False,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        if is_html:
            self.send_header("Content-Security-Policy", _HTML_CSP)
        for header_name, header_val in extra_headers or []:
            self.send_header(header_name, header_val)
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _send_json(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send_bytes(status, "application/json; charset=utf-8", body)

    def _send_session_redirect(self, location: str = "/") -> None:
        cookie_hdr = f"{SESSION_COOKIE_NAME}={self.server.cookie_token}; HttpOnly; SameSite=Strict; Path=/"
        self._send_bytes(
            HTTPStatus.SEE_OTHER,
            "text/plain; charset=utf-8",
            b"",
            extra_headers=[
                ("Set-Cookie", cookie_hdr),
                ("Location", location),
            ],
        )

    def _allowed_hosts(self) -> set[str]:
        port = int(self.server.server_port)
        allowed = {f"{DEFAULT_HOST}:{port}", f"localhost:{port}"}
        if port == 80:
            allowed.update({DEFAULT_HOST, "localhost"})
        return allowed

    def _validate_host_and_origin(self, *, is_post: bool, is_api: bool) -> bool:
        """Guard against DNS rebinding, cross-origin, and cross-port browser requests."""
        raw_hosts = self.headers.get_all("Host") or []
        if len(raw_hosts) != 1:
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "Missing or duplicate Host header"})
            return False
        host_val = raw_hosts[0].strip().lower()
        if host_val not in self._allowed_hosts():
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "Forbidden Host header"})
            return False

        raw_origins = self.headers.get_all("Origin") or []
        if len(raw_origins) > 1:
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "Duplicate Origin header"})
            return False
        if len(raw_origins) == 1:
            origin_val = raw_origins[0].strip().lower()
            if origin_val != f"http://{host_val}":
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "Forbidden Origin header"})
                return False

        raw_sfs = self.headers.get_all("Sec-Fetch-Site") or []
        if len(raw_sfs) > 1:
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "Duplicate Sec-Fetch-Site header"})
            return False
        if len(raw_sfs) == 1:
            sfs = raw_sfs[0].strip().lower()
            allowed_sfs = {"same-origin"} if is_post else {"same-origin", "none"}
            if is_api or is_post:
                if sfs not in allowed_sfs:
                    self._send_json(HTTPStatus.FORBIDDEN, {"error": "Cross-site or cross-port API request forbidden"})
                    return False
            else:
                # Allow standard top-level document navigations (e.g. clicking the launch URL from a web terminal)
                # while blocking cross-site/same-site subresource, iframe, fetch, or EventSource requests.
                mode = (self.headers.get("Sec-Fetch-Mode") or "").strip().lower()
                dest = (self.headers.get("Sec-Fetch-Dest") or "").strip().lower()
                is_top_nav = mode == "navigate" and dest == "document"
                if sfs not in allowed_sfs and not is_top_nav:
                    self._send_json(HTTPStatus.FORBIDDEN, {"error": "Cross-site request forbidden"})
                    return False
        return True

    def _extract_cookie(self, name: str) -> str:
        for header in self.headers.get_all("Cookie") or []:
            for part in header.split(";"):
                if "=" not in part:
                    continue
                key, val = part.split("=", 1)
                if key.strip() == name:
                    return val.strip().strip('"')
        return ""

    def _has_valid_header_token(self) -> bool:
        provided = (self.headers.get("X-CRSI-Token") or "").strip()
        return bool(provided) and hmac.compare_digest(provided, self.server.session_token)

    def _has_valid_session_cookie(self) -> bool:
        provided = self._extract_cookie(SESSION_COOKIE_NAME)
        return bool(provided) and hmac.compare_digest(provided, self.server.cookie_token)

    def _require_read_auth(self) -> bool:
        if self._has_valid_header_token() or self._has_valid_session_cookie():
            return True
        self._send_json(
            HTTPStatus.UNAUTHORIZED,
            {"error": "Authentication required: provide a valid session cookie or X-CRSI-Token header"},
        )
        return False

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        is_api = path.startswith("/api/")

        if not self._validate_host_and_origin(is_post=False, is_api=is_api):
            return

        if path in ("/", "/index.html"):
            qs = parse_qs(parsed.query or "")
            if "token" in qs:
                provided = (qs.get("token") or [""])[0].strip()
                if provided and hmac.compare_digest(provided, self.server.session_token):
                    self._send_session_redirect("/")
                    return
                self._send_bytes(
                    HTTPStatus.FORBIDDEN,
                    "text/html; charset=utf-8",
                    _render_unlock_html("Invalid session token. Open the launch URL printed by crsi-ui."),
                    is_html=True,
                )
                return

            if not (self._has_valid_session_cookie() or self._has_valid_header_token()):
                self._send_bytes(
                    HTTPStatus.UNAUTHORIZED,
                    "text/html; charset=utf-8",
                    _render_unlock_html(),
                    is_html=True,
                )
                return

            html_bytes = _load_index_html(self.server.session_token)
            self._send_bytes(HTTPStatus.OK, "text/html; charset=utf-8", html_bytes, is_html=True)
            return

        if is_api and not self._require_read_auth():
            return

        if path == "/api/state":
            state = collect_ui_state(
                self.server.project_dir,
                home_dir=self.server.home_dir,
                cached_tools=self.server.cached_tools,
            )
            self._send_json(HTTPStatus.OK, state)
            return

        if path == "/api/search":
            qs = parse_qs(parsed.query or "")
            q = (qs.get("q") or [""])[0]
            raw_verdict = (qs.get("verdict") or [""])[0].strip()
            verdict = raw_verdict if raw_verdict in VALID_VERDICTS else None
            stack = (qs.get("stack") or [""])[0].strip() or None
            inc_raw = (qs.get("include_global") or ["1"])[0].strip().lower()
            include_global = inc_raw not in ("0", "false", "no")
            try:
                limit = max(1, min(50, int((qs.get("limit") or ["15"])[0])))
            except ValueError:
                limit = 15
            results = search_memories(
                self.server.project_dir,
                query=q,
                verdict=verdict,
                stack=stack,
                include_global=include_global,
                limit=limit,
                home_dir=self.server.home_dir,
            )
            self._send_json(
                HTTPStatus.OK,
                {"query": q, "count": len(results), "results": results},
            )
            return

        if path == "/api/advise":
            qs = parse_qs(parsed.query or "")
            raw_targets: list[str] = []
            for t in qs.get("target") or []:
                for part in t.split(","):
                    if part.strip():
                        raw_targets.append(part.strip())
            rationale = (qs.get("rationale") or [""])[0].strip()
            problem_id = (qs.get("problem_id") or [""])[0].strip() or None
            if not raw_targets and not rationale:
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {"error": "Provide at least target or rationale."},
                )
                return
            local_only = (qs.get("local_only") or ["0"])[0].strip().lower() in ("1", "true", "yes")
            inc_raw = (qs.get("include_global") or ["1"])[0].strip().lower()
            include_global = (not local_only) and (inc_raw not in ("0", "false", "no"))
            no_ml = (qs.get("no_ml") or ["0"])[0].strip().lower() in ("1", "true", "yes")
            use_ml_raw = (qs.get("use_ml") or ["0"])[0].strip().lower()
            use_ml = (not no_ml) and (use_ml_raw in ("1", "true", "yes"))
            report = assess_edit_risk(
                self.server.project_dir,
                targets=raw_targets,
                rationale=rationale,
                problem_id=problem_id,
                include_global=include_global,
                home_dir=self.server.home_dir,
                use_ml=use_ml,
            )
            self._send_json(HTTPStatus.OK, report)
            return

        if path == "/api/stream":
            self._handle_sse()
            return

        if handle_dashboard_get(self, path, parsed):
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown endpoint: {path}"})

    def _require_valid_token(self) -> bool:
        if not self._has_valid_header_token():
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "Invalid or missing X-CRSI-Token header"})
            return False
        return True

    def _extract_auth_post_token(self, body_bytes: bytes) -> str:
        header_tok = (self.headers.get("X-CRSI-Token") or "").strip()
        if header_tok:
            return header_tok
        content_type = (self.headers.get("Content-Type") or "").lower()
        body_text = body_bytes.decode("utf-8", errors="replace")
        if "application/json" in content_type:
            try:
                parsed = json.loads(body_text)
                if isinstance(parsed, dict):
                    return str(parsed.get("token") or "").strip()
            except json.JSONDecodeError:
                return ""
            return ""
        form = parse_qs(body_text)
        return (form.get("token") or [""])[0].strip()

    def do_POST(self) -> None:  # noqa: N802
        # Drain optional request body safely with strict bounds so keep-alive connections stay clean
        raw_len = (self.headers.get("Content-Length") or "0").strip()
        try:
            content_len = int(raw_len)
        except ValueError:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid Content-Length header"})
            return
        if content_len < 0:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid Content-Length header"})
            return
        if content_len > MAX_POST_BODY_BYTES:
            self._send_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "Request body too large"})
            return
        body_bytes = self.rfile.read(content_len) if content_len > 0 else b""

        path = urlparse(self.path).path
        is_api = path.startswith("/api/")
        if not self._validate_host_and_origin(is_post=True, is_api=is_api):
            return

        if path == "/auth":
            submitted = self._extract_auth_post_token(body_bytes)
            if submitted and hmac.compare_digest(submitted, self.server.session_token):
                self._send_session_redirect("/")
                return
            accept = (self.headers.get("Accept") or "").lower()
            ctype = (self.headers.get("Content-Type") or "").lower()
            if "application/json" in accept or "application/json" in ctype:
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "Invalid session token"})
            else:
                self._send_bytes(
                    HTTPStatus.FORBIDDEN,
                    "text/html; charset=utf-8",
                    _render_unlock_html("Invalid session token. Copy the token printed by crsi-ui."),
                    is_html=True,
                )
            return

        if not self._require_valid_token():
            return

        root = self.server.project_dir

        if path == "/api/actions/run-eval":
            eval_cmd = recommend_eval_command(root)
            emit_event(
                root,
                "evaluate",
                "eval_started",
                f"Running safety check from CRSI Studio: {eval_cmd}",
                status="running",
                data={"eval_cmd": eval_cmd, "source": "crsi-ui"},
            )
            res = run_evaluator(eval_cmd, root, timeout=240)
            failed_names = [str(c.get("name")) for c in (getattr(res, "checks", None) or []) if isinstance(c, dict) and not c.get("passed") and c.get("name")]
            detail_tag = f" [failed: {', '.join(failed_names[:3])}]" if failed_names else ""
            studio_summary = f"{res.summary}{detail_tag}"
            emit_event(
                root,
                "evaluate",
                "eval_finished",
                f"Standalone Studio check: {studio_summary} (exit={res.exit_code})",
                status="ok" if res.exit_code == 0 else "error",
                data={
                    "eval_cmd": eval_cmd,
                    "candidate_score": res.score,
                    "exit_code": res.exit_code,
                    "summary": studio_summary,
                    "stdout_preview": res.stdout[-1200:],
                    "stderr_preview": res.stderr[-1200:],
                    "source": "crsi-ui",
                },
            )
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": res.exit_code == 0,
                    "eval_cmd": eval_cmd,
                    "score": res.score,
                    "exit_code": res.exit_code,
                    "summary": studio_summary,
                    "stdout_preview": res.stdout[-1200:],
                    "stderr_preview": res.stderr[-1200:],
                },
            )
            return

        if path == "/api/actions/abort-snapshot":
            result = abort_snapshot(root)
            self._send_json(HTTPStatus.OK, result)
            return

        if path == "/api/actions/export-community":
            ledger_path = root / "sim_ledger.json"
            if not ledger_path.exists():
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {"error": "No sim_ledger.json found in this project yet."},
                )
                return
            exported = export_community_lessons(ledger_path)
            md_text = Path(exported["md_path"]).read_text(encoding="utf-8")
            self._send_json(
                HTTPStatus.OK,
                {
                    "lesson_count": exported["lesson_count"],
                    "md_path": exported["md_path"],
                    "json_path": exported["json_path"],
                    "markdown": md_text,
                },
            )
            return

        if handle_dashboard_post(self, path, body_bytes):
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown action: {path}"})

    def _handle_sse(self) -> None:
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache, no-store")
        self.send_header("Connection", "keep-alive")
        self.send_header("X-Accel-Buffering", "no")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()

        last_fp: tuple[Any, ...] | None = None
        last_tools_count = -1
        last_keepalive = time.monotonic()

        try:
            while not self.server.stop_event.is_set():
                fp = compute_state_fingerprint(self.server.project_dir, home_dir=self.server.home_dir)
                tools_count = len(self.server.cached_tools)
                if fp != last_fp or tools_count != last_tools_count:
                    state = collect_ui_state(
                        self.server.project_dir,
                        home_dir=self.server.home_dir,
                        cached_tools=self.server.cached_tools,
                    )
                    frame = f"event: state\ndata: {json.dumps(state, ensure_ascii=False)}\n\n"
                    self.wfile.write(frame.encode("utf-8"))
                    self.wfile.flush()
                    last_fp = fp
                    last_tools_count = tools_count
                    last_keepalive = time.monotonic()
                elif time.monotonic() - last_keepalive >= 15.0:
                    self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()
                    last_keepalive = time.monotonic()

                self.server.stop_event.wait(self.server.poll_interval)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            return


def create_server(
    project_dir: str | Path = ".",
    port: int = DEFAULT_PORT,
    home_dir: str | Path | None = None,
    probe: bool = True,
    poll_interval: float = 0.5,
) -> CRSIStudioServer:
    """Bind CRSIStudioServer strictly to 127.0.0.1, auto-selecting a free port if busy."""
    if port == 0:
        return CRSIStudioServer(
            (DEFAULT_HOST, 0),
            project_dir=project_dir,
            home_dir=home_dir,
            probe=probe,
            poll_interval=poll_interval,
        )

    last_err: OSError | None = None
    for candidate in range(port, port + 16):
        try:
            return CRSIStudioServer(
                (DEFAULT_HOST, candidate),
                project_dir=project_dir,
                home_dir=home_dir,
                probe=probe,
                poll_interval=poll_interval,
            )
        except OSError as exc:
            last_err = exc
    raise OSError(f"Could not bind {DEFAULT_HOST} on ports {port}..{port + 15}: {last_err}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Launch the local CRSI Studio Web GUI (127.0.0.1 only).")
    parser.add_argument("--project-dir", default=".", help="Project directory to inspect (default: current folder)")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"Local port (default: {DEFAULT_PORT})")
    parser.add_argument("--no-open", action="store_true", help="Do not automatically open the browser")
    parser.add_argument("--no-probe", action="store_true", help="Skip background local CLI probe")
    args = parser.parse_args(argv)

    server = create_server(
        project_dir=args.project_dir,
        port=args.port,
        probe=not args.no_probe,
    )
    launch_url = server.launch_url
    print(f"CRSI Studio running at {launch_url} (project: {server.project_dir})")
    print("Open the URL above (includes your local session token). Press Ctrl+C to stop.")
    if not args.no_open:
        webbrowser.open(launch_url)
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
