"""Executive Dashboard data, Health Card, and export route helpers for crsi-ui.

100% zero-dependency Python 3.11+ stdlib (`<= 500` lines):
- Aggregates `compute_ledger_metrics()` KPIs, chart series, and 1-Line Story rows
- Loads active Conditional Rules (`crsi_rules.jsonl` + global) and Generalized Gists (`gists.jsonl`)
- Computes an instant derived 5-line Health Card and runs `eval_suite/eval.py --fast-only --card` on demand
- Serves authenticated CSV/Markdown export downloads and injects `executive_dashboard.js` offline
"""

from __future__ import annotations

from datetime import datetime, timezone
from http import HTTPStatus
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Any
from urllib.parse import parse_qs

from crsi_kit.arch_graph import build_arch_graph, render_arch_graph_html, render_arch_graph_svg
from crsi_kit.convo_store import (
    conversations_path,
    export_conversations_csv,
    export_conversations_markdown,
    load_conversations,
)
from crsi_kit.gist_store import gists_path, load_gists
from crsi_kit.live_learning_monitor import build_live_learning_monitor, export_live_learning_monitor_json
from crsi_kit.memory_outcome import outcomes_path, retrieval_trace_path
from crsi_kit.metrics import (
    VALID_CHANGE_CATEGORIES, compute_ledger_metrics, export_gists_csv, export_gists_markdown, export_metrics_csv,
)
from crsi_kit.rule_store import load_global_rules, load_rules, rules_path_for
from crsi_kit.sim_store import load_ledger
from crsi_kit.skill_dashboard import build_skill_dashboard_payload
from crsi_kit.status import build_status
from crsi_kit.ui_proof import PROOF_UI_JS_PLACEHOLDER, handle_proof_get, handle_proof_post

EXEC_DASHBOARD_JS_PLACEHOLDER = "/* __CRSI_EXEC_DASHBOARD_JS__ */"
LIVE_MONITOR_JS_PLACEHOLDER = "/* __CRSI_LIVE_MONITOR_JS__ */"
MEMORY_SCORES_JS_PLACEHOLDER = "/* __CRSI_MEMORY_SCORES_JS__ */"
CONVO_JOURNAL_JS_PLACEHOLDER = "/* __CRSI_CONVO_JOURNAL_JS__ */"
ARCH_MAP_JS_PLACEHOLDER = "/* __CRSI_ARCH_MAP_JS__ */"
VISUAL_GUIDE_DATA_JS_PLACEHOLDER = "/* __CRSI_VISUAL_GUIDE_DATA_JS__ */"
VISUAL_GUIDE_EXTRA_JS_PLACEHOLDER = "/* __CRSI_VISUAL_GUIDE_EXTRA_JS__ */"
VISUAL_GUIDE_JS_PLACEHOLDER = "/* __CRSI_VISUAL_GUIDE_JS__ */"
SKILLS_PANEL_JS_PLACEHOLDER = "/* __CRSI_SKILLS_PANEL_JS__ */"


def _stat_sig(path: Path) -> tuple[bool, int, int]:
    try:
        st = path.stat()
        return (True, int(st.st_size), int(st.st_mtime_ns))
    except OSError:
        return (False, 0, 0)


def dashboard_fingerprint_extras(
    project_dir: str | Path,
    home_dir: str | Path | None = None,
) -> tuple[Any, ...]:
    """Stat-only fingerprint for rules, gists, conversations, and Plan 12 memory outcomes."""
    root = Path(project_dir).resolve()
    return (
        _stat_sig(rules_path_for(root)),
        _stat_sig(gists_path(home_dir)),
        _stat_sig(conversations_path(home_dir)),
        _stat_sig(outcomes_path(root)),
        _stat_sig(retrieval_trace_path(root)),
    )


def inject_dashboard_assets(template_html: str, assets_dir: Path) -> str:
    """Inline dashboard, journal, and architecture map JS into `index.html` for offline rendering."""
    out = template_html
    for placeholder, fname in (
        (EXEC_DASHBOARD_JS_PLACEHOLDER, "executive_dashboard.js"),
        (LIVE_MONITOR_JS_PLACEHOLDER, "live_monitor_ui.js"),
        (MEMORY_SCORES_JS_PLACEHOLDER, "memory_scores_ui.js"),
        (CONVO_JOURNAL_JS_PLACEHOLDER, "convo_journal.js"),
        (ARCH_MAP_JS_PLACEHOLDER, "arch_map.js"),
        (PROOF_UI_JS_PLACEHOLDER, "proof_ui.js"),
        (VISUAL_GUIDE_DATA_JS_PLACEHOLDER, "visual_guide_manual_data.js"),
        (VISUAL_GUIDE_EXTRA_JS_PLACEHOLDER, "visual_guide_manual_extra.js"),
        (VISUAL_GUIDE_JS_PLACEHOLDER, "visual_guide_ui.js"),
        (SKILLS_PANEL_JS_PLACEHOLDER, "skills_panel.js"),
    ):
        asset_path = assets_dir / fname
        out = out.replace(placeholder, asset_path.read_text(encoding="utf-8") if asset_path.exists() else "")
    return out


def _fmt_pct(rate: float | None) -> str:
    return f"{rate * 100:.1f}%" if isinstance(rate, (int, float)) else "n/a"


def derive_instant_health_card(
    project_dir: str | Path,
    *,
    status: dict[str, Any] | None = None,
    metrics_summary: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a zero-subprocess 5-line Health Card for instant (<10ms) initial page load."""
    root = Path(project_dir).resolve()
    st = status or build_status(root, probe=False)
    summary = metrics_summary or {}
    snap_active = bool((st.get("snapshot") or {}).get("active"))
    wt_active = bool((st.get("worktree") or {}).get("active"))
    hv = st.get("head_verification") or {}
    head_clean = bool(hv.get("verified_clean"))
    head_label = f"clean ({hv.get('head_sha', '')[:7]})" if head_clean else "unverified"
    total = int(summary.get("total_entries") or 0)
    code_rate = _fmt_pct(summary.get("code_acceptance_rate"))
    has_eval = (root / "eval_suite" / "eval.py").exists()

    if snap_active or wt_active:
        verdict = "PENDING"
        blocking = "active snapshot/worktree pending"
    elif head_clean:
        verdict = "PASS"
        blocking = "none"
    elif total > 0:
        verdict = "READY"
        blocking = "none"
    else:
        verdict = "IDLE"
        blocking = "none"

    eval_hint = "click Run Fast Health Check for live --fast-only --card" if has_eval else "no eval_suite/eval.py"
    lines = [
        f"VERDICT: {verdict} (instant status · {total} logged run(s), code_accept={code_rate})",
        f"Mode: derived-instant ({eval_hint})",
        f"Checks: head={head_label}, eval_suite={'present' if has_eval else 'missing'}, repeat_rej={int(summary.get('repeat_rejection_count') or 0)}",
        f"Blocking: {blocking}",
        f"Failures: post_hoc_fixes={int(summary.get('post_hoc_fix_count') or 0)}",
    ]
    return {
        "source": "derived",
        "ok": verdict in ("PASS", "READY", "IDLE"),
        "verdict": verdict,
        "lines": lines,
        "text": "\n".join(lines),
        "duration_ms": 0,
        "checked_at": None,
    }


def run_fast_health_card(project_dir: str | Path, timeout: int = 30) -> dict[str, Any]:
    """Run `eval_suite/eval.py --fast-only --card` and return the 5-line Health Card payload."""
    root = Path(project_dir).resolve()
    eval_script = root / "eval_suite" / "eval.py"
    if not eval_script.exists():
        return derive_instant_health_card(root)

    env = os.environ.copy()
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = str(root) + (os.pathsep + existing if existing else "")
    env["CI"] = "true"
    t0 = time.perf_counter()
    try:
        proc = subprocess.run(
            [sys.executable, str(eval_script), "--fast-only", "--card"],
            cwd=str(root),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        duration_ms = int((time.perf_counter() - t0) * 1000)
        raw_stdout = (proc.stdout or "").strip()
        raw_lines = [ln.rstrip() for ln in raw_stdout.splitlines() if ln.strip()]
        parsed_json: dict[str, Any] | None = None
        if raw_stdout.startswith("{"):
            try:
                obj = json.loads(raw_stdout)
                if isinstance(obj, dict):
                    parsed_json = obj
            except json.JSONDecodeError:
                parsed_json = None

        if parsed_json is not None:
            blocking = list(parsed_json.get("blocking_failures") or [])
            failures = list(parsed_json.get("failures") or [])
            passed_ok = proc.returncode == 0 and not blocking and not failures
            verdict = "PASS" if passed_ok else "FAIL"
            score = float(parsed_json.get("score") or 0.0)
            p_cnt = int(parsed_json.get("passed") or 0)
            t_cnt = int(parsed_json.get("total") or 0)
            summary_txt = str(parsed_json.get("summary") or f"{p_cnt}/{t_cnt} checks passed")
            lines = [
                f"VERDICT: {verdict} ({p_cnt}/{t_cnt} checks, score={score:.3f})",
                "Mode: fast-only",
                f"Summary: {summary_txt}",
                f"Blocking: {', '.join(str(b) for b in blocking) if blocking else 'none'}",
                f"Failures: {'; '.join(str(f) for f in failures[:3]) if failures else 'none'}",
            ]
        elif not raw_lines:
            err_tail = ((proc.stderr or "").strip().splitlines() or ["no output"])[-1][:180]
            verdict = "PASS" if proc.returncode == 0 else "FAIL"
            lines = [
                f"VERDICT: {verdict} (exit={proc.returncode})",
                "Mode: fast-only",
                "Checks: eval_suite/eval.py --fast-only --card",
                "Blocking: none" if proc.returncode == 0 else "fast_eval_failed",
                f"Failures: {err_tail}",
            ]
        else:
            lines = raw_lines[:5]
            verdict = "PASS" if proc.returncode == 0 and not lines[0].upper().startswith("VERDICT: FAIL") else "FAIL"
        return {
            "source": "eval_fast_card",
            "ok": verdict == "PASS",
            "verdict": verdict,
            "exit_code": proc.returncode,
            "lines": lines,
            "text": "\n".join(lines),
            "duration_ms": duration_ms,
            "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
    except subprocess.TimeoutExpired:
        duration_ms = int((time.perf_counter() - t0) * 1000)
        lines = [
            f"VERDICT: FAIL (timed out after {timeout}s)",
            "Mode: fast-only",
            "Checks: eval_suite/eval.py --fast-only --card",
            "Blocking: timeout",
            f"Failures: exceeded {timeout}s timeout",
        ]
        return {
            "source": "eval_fast_card",
            "ok": False,
            "verdict": "FAIL",
            "exit_code": 124,
            "lines": lines,
            "text": "\n".join(lines),
            "duration_ms": duration_ms,
            "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }


def _load_safe_rules(root: Path, home_dir: str | Path | None) -> list[dict[str, Any]]:
    rules: list[dict[str, Any]] = []
    try:
        for r in load_rules(root):
            if r.get("status") != "archived":
                item = dict(r)
                item["scope_tier"] = "project"
                rules.append(item)
    except Exception:  # noqa: BLE001
        pass
    try:
        seen_ids = {r.get("rule_id") for r in rules}
        for r in load_global_rules(home_dir=home_dir, limit=25):
            if r.get("status") != "archived" and r.get("rule_id") not in seen_ids:
                item = dict(r)
                item["scope_tier"] = "global"
                rules.append(item)
    except Exception:  # noqa: BLE001
        pass
    order = {"active": 0, "approved": 0, "candidate": 1, "contested": 2}
    rules.sort(key=lambda r: (order.get(str(r.get("status")), 9), str(r.get("rule_id") or "")))
    return rules


def _load_safe_gists(home_dir: str | Path | None) -> list[dict[str, Any]]:
    try:
        gists = load_gists(home_dir=home_dir)
    except Exception:  # noqa: BLE001
        return []
    active = [g for g in gists if g.get("status", "active") == "active"]
    active.sort(key=lambda g: str(g.get("created_at") or ""), reverse=True)
    return active


def collect_dashboard_payload(
    project_dir: str | Path,
    *,
    home_dir: str | Path | None = None,
    cached_health_card: dict[str, Any] | None = None,
    status_budget: int = 800,
) -> dict[str, Any]:
    """Assemble the complete Executive Dashboard JSON payload (metrics, SVG series, rules, gists)."""
    root = Path(project_dir).resolve()
    metrics = compute_ledger_metrics(root, status_budget=status_budget)
    summary = metrics["summary"]
    rows = metrics["rows"]

    raw_by_id: dict[str, dict[str, Any]] = {}
    ledger_path = root / "sim_ledger.json"
    if ledger_path.exists():
        try:
            for e in (load_ledger(ledger_path).get("entries") or []):
                if isinstance(e, dict) and e.get("id"):
                    raw_by_id[str(e["id"])] = e
        except (OSError, ValueError):
            pass

    story_rows: list[dict[str, Any]] = []
    score_series: list[dict[str, Any]] = []
    token_series: list[dict[str, Any]] = []
    latest_score: float | None = None

    for row in rows:
        raw = raw_by_id.get(row["id"], {})
        score = row.get("candidate_score")
        if score is None:
            score = row.get("baseline_score")
        if isinstance(score, (int, float)):
            latest_score = float(score)
            score_series.append(
                {
                    "id": row["id"],
                    "score": round(float(score), 4),
                    "verdict": row["verdict"],
                    "category": row["change_category"],
                }
            )
        token_series.append(
            {
                "id": row["id"],
                "ledger_tokens": int(row.get("ledger_tokens_est") or 0),
                "brief_tokens": int(row.get("status_brief_tokens_est") or 0),
                "saved_pct": float(row.get("tokens_saved_pct") or 0.0),
            }
        )
        story_rows.append(
            {
                **row,
                "target": str(raw.get("target") or ""),
                "rationale": str(raw.get("rationale") or "")[:220],
                "observed_outcome": str(raw.get("observed_outcome") or "")[:180],
            }
        )

    by_cat = summary.get("by_category") or {}
    category_breakdown = [
        {
            "category": cat,
            "total": int((by_cat.get(cat) or {}).get("total") or 0),
            "accepted": int((by_cat.get(cat) or {}).get("accepted") or 0),
            "rejected": int((by_cat.get(cat) or {}).get("rejected") or 0),
            "acceptance_rate": (by_cat.get(cat) or {}).get("acceptance_rate"),
        }
        for cat in VALID_CHANGE_CATEGORIES
    ]

    summary_out = {**summary, "current_score": latest_score}
    health_card = cached_health_card or derive_instant_health_card(root, metrics_summary=summary_out)
    rules, gists = _load_safe_rules(root, home_dir), _load_safe_gists(home_dir)
    live_monitor = build_live_learning_monitor(root, home_dir=home_dir, status_budget=status_budget)
    return {
        "health_card": health_card,
        "summary": summary_out,
        "live_learning_monitor": live_monitor,
        "memory_scoreboard": live_monitor.get("verified_memory_scoreboard"),
        "hardened_skills": live_monitor.get("hardened_skills"),
        "skills_dashboard": build_skill_dashboard_payload(root, home_dir=home_dir),
        "charts": {
            "score_progression": score_series,
            "verdict_counts": {"accepted": int(summary.get("accepted") or 0), "rejected": int(summary.get("rejected") or 0), "baseline": int(summary.get("baseline") or 0)},
            "token_savings": token_series,
            "category_breakdown": category_breakdown,
        },
        "story_rows": story_rows,
        "rules": rules,
        "gists": gists,
    }


def handle_dashboard_get(handler: Any, path: str, parsed: Any) -> bool:
    """Handle authenticated Executive Dashboard GET routes; return True if handled."""
    root = handler.server.project_dir
    home_dir = handler.server.home_dir

    if path == "/api/dashboard":
        qs = parse_qs(parsed.query or "")
        refresh = (qs.get("refresh_health") or ["0"])[0].strip().lower() in ("1", "true", "yes")
        if refresh:
            handler.server.cached_health_card = run_fast_health_card(root)
        payload = collect_dashboard_payload(root, home_dir=home_dir, cached_health_card=getattr(handler.server, "cached_health_card", None))
        handler._send_json(HTTPStatus.OK, payload)
        return True
    if path == "/api/dashboard/learning-monitor":
        handler._send_json(HTTPStatus.OK, build_live_learning_monitor(root, home_dir=home_dir))
        return True
    if path == "/api/skills":
        handler._send_json(HTTPStatus.OK, build_skill_dashboard_payload(root, home_dir=home_dir))
        return True
    if path == "/api/export/learning-monitor.json":
        body = export_live_learning_monitor_json(build_live_learning_monitor(root, home_dir=home_dir)).encode("utf-8")
        handler._send_bytes(HTTPStatus.OK, "application/json; charset=utf-8", body, extra_headers=[("Content-Disposition", 'attachment; filename="crsi_live_learning_monitor.json"')])
        return True

    if path == "/api/export/metrics.csv":
        csv_text = export_metrics_csv(compute_ledger_metrics(root)["rows"])
        handler._send_bytes(HTTPStatus.OK, "text/csv; charset=utf-8", csv_text.encode("utf-8"), extra_headers=[("Content-Disposition", 'attachment; filename="crsi_metrics.csv"')])
        return True
    if path == "/api/export/gists.csv":
        csv_text = export_gists_csv(_load_safe_gists(home_dir))
        handler._send_bytes(HTTPStatus.OK, "text/csv; charset=utf-8", csv_text.encode("utf-8"), extra_headers=[("Content-Disposition", 'attachment; filename="crsi_gists.csv"')])
        return True
    if path == "/api/export/gists.md":
        md_text = export_gists_markdown(_load_safe_gists(home_dir))
        handler._send_bytes(HTTPStatus.OK, "text/markdown; charset=utf-8", md_text.encode("utf-8"), extra_headers=[("Content-Disposition", 'attachment; filename="CRSI_GIST_REPLAY.md"')])
        return True

    if path == "/api/conversations":
        qs = parse_qs(parsed.query or "")
        scope = (qs.get("scope") or ["project"])[0].strip().lower()
        proj = None if scope == "global" else root.name
        effort = (qs.get("effort") or [""])[0].strip().lower() or None
        if effort == "all":
            effort = None
        tag = (qs.get("tag") or [""])[0].strip() or None
        q = (qs.get("q") or [""])[0].strip().lower()
        all_items = load_conversations(home_dir=home_dir)
        items = load_conversations(project=proj, thinking_effort=effort, tag=tag, home_dir=home_dir)
        if q:
            items = [
                it for it in items
                if q in " ".join([
                    str(it.get("prompt") or ""),
                    str(it.get("prompt_what") or ""),
                    str(it.get("insight") or ""),
                    str(it.get("pareto_80_20") or ""),
                    " ".join(it.get("tags") or []),
                ]).lower()
            ]
        handler._send_json(
            HTTPStatus.OK,
            {
                "project": root.name,
                "scope": "global" if scope == "global" else "project",
                "total_global": len(all_items),
                "total_project": sum(1 for it in all_items if str(it.get("project") or "").lower() == root.name.lower()),
                "count": len(items),
                "conversations": list(reversed(items)),
            },
        )
        return True

    if path == "/api/export/conversations.md":
        qs = parse_qs(parsed.query or "")
        scope = (qs.get("scope") or ["project"])[0].strip().lower()
        proj = None if scope == "global" else root.name
        md_text = export_conversations_markdown(load_conversations(project=proj, home_dir=home_dir), project=proj)
        handler._send_bytes(
            HTTPStatus.OK,
            "text/markdown; charset=utf-8",
            md_text.encode("utf-8"),
            extra_headers=[("Content-Disposition", 'attachment; filename="CONVERSATION_LOG.md"')],
        )
        return True

    if path == "/api/export/conversations.csv":
        qs = parse_qs(parsed.query or "")
        scope = (qs.get("scope") or ["project"])[0].strip().lower()
        proj = None if scope == "global" else root.name
        csv_text = export_conversations_csv(load_conversations(project=proj, home_dir=home_dir))
        handler._send_bytes(
            HTTPStatus.OK,
            "text/csv; charset=utf-8",
            csv_text.encode("utf-8"),
            extra_headers=[("Content-Disposition", 'attachment; filename="crsi_conversations.csv"')],
        )
        return True

    if path == "/api/arch":
        handler._send_json(HTTPStatus.OK, build_arch_graph(root))
        return True
    if path == "/api/export/architecture.svg":
        handler._send_bytes(
            HTTPStatus.OK, "image/svg+xml; charset=utf-8", render_arch_graph_svg(build_arch_graph(root)).encode("utf-8"),
            extra_headers=[("Content-Disposition", 'attachment; filename="crsi_architecture.svg"')],
        )
        return True
    if path == "/api/export/architecture.html":
        handler._send_bytes(
            HTTPStatus.OK, "text/html; charset=utf-8", render_arch_graph_html(build_arch_graph(root)).encode("utf-8"),
            extra_headers=[("Content-Disposition", 'attachment; filename="crsi_architecture.html"')], is_html=True,
        )
        return True
    return handle_proof_get(handler, path, parsed)


def handle_dashboard_post(handler: Any, path: str, body_bytes: bytes = b"") -> bool:
    """Handle CSRF-protected Executive Dashboard POST actions; return True if handled."""
    if path == "/api/actions/health-card":
        card = run_fast_health_card(handler.server.project_dir)
        handler.server.cached_health_card = card
        handler._send_json(HTTPStatus.OK, card)
        return True
    return handle_proof_post(handler, path, body_bytes)
