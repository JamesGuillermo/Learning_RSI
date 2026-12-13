"""Advisory `/how`-style repository context suggestion formatter and CLI (Plan 7.3).

100% Python 3.11+ stdlib (<450 lines, zero external dependencies):
- Consumes deterministic read-only rankings from `crsi_kit.repository_context`
- Emits top ranked files with deterministic additive reasons
- Explicitly labels byte/token budgets as estimated only (`actual_tokens` stays `null`)
- Surfaces explicit "untraced / dynamic dependency risk" warnings when AST signals fire
- Always emits one copyable expand command so there is zero silent file suppression
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

from crsi_kit.repository_context import ESTIMATION_METHOD, rank_repository_context

SCHEMA_ID = "crsi.how_suggestion.v1"
SCHEMA_VERSION = "1.0"
DEFAULT_TOP_K = 10

_SAFE_CLI_TOKEN_RE = re.compile(r"^[A-Za-z0-9_./:@=-]+$")


def _quote_cli_arg(value: str) -> str:
    """Format a CLI argument safely for both POSIX shells and Windows PowerShell/CMD."""
    if value and _SAFE_CLI_TOKEN_RE.match(value):
        return value
    return json.dumps(value, ensure_ascii=False)


def _build_expand_command(
    *,
    query: str,
    target_files: list[str],
    target_symbols: list[str],
    show_all: bool,
    max_depth: int,
) -> str:
    """Build one copyable expand command using neutral relative flags (never host absolute paths)."""
    parts: list[str] = ["crsi-status", "--how"]
    for rel in target_files:
        parts.extend(["--target", _quote_cli_arg(rel)])
    for sym in target_symbols:
        parts.extend(["--symbol", _quote_cli_arg(sym)])
    if query:
        parts.extend(["-q", _quote_cli_arg(query)])
    if show_all:
        parts.extend(["--all", "--max-depth", str(max_depth + 1)])
    else:
        parts.append("--all")
        if max_depth != 2:
            parts.extend(["--max-depth", str(max_depth)])
    return " ".join(parts)


def _format_dynamic_risk_warning(
    mechanisms: list[str],
    signals: list[dict[str, Any]],
) -> str | None:
    if not signals:
        return None
    affected_files = sorted({str(sig.get("rel_path") or "") for sig in signals if sig.get("rel_path")})
    mech_str = ", ".join(mechanisms) if mechanisms else "unknown"
    files_str = ", ".join(affected_files) if affected_files else "unknown"
    return (
        f"Untraced / dynamic dependency risk detected "
        f"(mechanisms: {mech_str}; files: {files_str}). "
        f"Static AST traversal cannot guarantee completeness for dynamic imports or reflection."
    )


def build_how_suggestion(
    project_dir: str | Path = ".",
    *,
    query: str = "",
    target_files: list[str] | tuple[str, ...] | None = None,
    target_symbols: list[str] | tuple[str, ...] | None = None,
    top_k: int | None = DEFAULT_TOP_K,
    show_all: bool = False,
    max_depth: int = 2,
    max_files: int = 2000,
    max_file_bytes: int = 512_000,
) -> dict[str, Any]:
    """Build a deterministic, read-only `/how` advisory suggestion payload."""
    depth_cap = int(max_depth)
    if depth_cap <= 0:
        raise ValueError("--max-depth must be a positive integer.")

    effective_top_k: int | None
    if show_all:
        effective_top_k = None
    elif top_k is None:
        effective_top_k = DEFAULT_TOP_K
    else:
        effective_top_k = int(top_k)
        if effective_top_k <= 0:
            raise ValueError("--top-k must be a positive integer.")

    clean_query = str(query or "").strip()
    ranked = rank_repository_context(
        project_dir,
        query=clean_query,
        target_files=target_files,
        target_symbols=target_symbols,
        top_k=effective_top_k,
        max_depth=depth_cap,
        max_files=max_files,
        max_file_bytes=max_file_bytes,
    )

    ranked_files = list(ranked.get("ranked_files") or [])
    all_ranked_count = int(ranked.get("all_ranked_count") or len(ranked_files))
    omitted_ranked_count = max(0, all_ranked_count - len(ranked_files))

    raw_budget = ranked.get("budget") or {}
    budget: dict[str, Any] = {
        "selected_file_count": int(raw_budget.get("selected_file_count") or len(ranked_files)),
        "estimated_bytes": int(raw_budget.get("estimated_bytes") or 0),
        "estimated_tokens": int(raw_budget.get("estimated_tokens") or 0),
        "actual_tokens": None,
        "estimation_method": str(raw_budget.get("estimation_method") or ESTIMATION_METHOD),
        "is_estimated_only": True,
    }

    dynamic_risk = bool(ranked.get("dynamic_risk"))
    mechanisms = list(ranked.get("dynamic_risk_mechanisms") or [])
    signals = list(ranked.get("dynamic_risk_signals") or [])
    dynamic_warning = _format_dynamic_risk_warning(mechanisms, signals) if dynamic_risk else None

    norm_targets = list(ranked.get("target_files") or [])
    norm_symbols = list(ranked.get("target_symbols") or [])
    expand_cmd = _build_expand_command(
        query=clean_query,
        target_files=norm_targets,
        target_symbols=norm_symbols,
        show_all=bool(show_all),
        max_depth=depth_cap,
    )

    return {
        "schema": SCHEMA_ID,
        "schema_version": SCHEMA_VERSION,
        "advisory_only": True,
        "source_schema": str(ranked.get("schema") or "crsi.repository_context.v1"),
        "project_name": str(ranked.get("project_name") or Path(project_dir).resolve().name),
        "query": clean_query,
        "target_files": norm_targets,
        "missing_target_files": list(ranked.get("missing_target_files") or []),
        "target_symbols": norm_symbols,
        "top_k": effective_top_k,
        "show_all": bool(show_all),
        "max_depth": depth_cap,
        "ranked_files": ranked_files,
        "all_ranked_count": all_ranked_count,
        "omitted_ranked_count": omitted_ranked_count,
        "budget": budget,
        "dynamic_risk": dynamic_risk,
        "dynamic_risk_warning": dynamic_warning,
        "dynamic_risk_mechanisms": mechanisms,
        "dynamic_risk_signals": signals,
        "circular_groups": list(ranked.get("circular_groups") or []),
        "expand_command": expand_cmd,
        "scan_summary": dict(ranked.get("scan_summary") or {}),
    }


def render_how_markdown(payload: dict[str, Any]) -> str:
    """Render a deterministic, human- and agent-scannable Markdown `/how` context map."""
    lines: list[str] = [
        "# CRSI /how Context Map (Advisory Only)",
        "",
        f"- **Project:** `{payload.get('project_name', '')}`",
    ]
    if payload.get("query"):
        lines.append(f'- **Query:** "{payload["query"]}"')
    targets = payload.get("target_files") or []
    if targets:
        lines.append("- **Target files:** " + ", ".join(f"`{t}`" for t in targets))
    symbols = payload.get("target_symbols") or []
    if symbols:
        lines.append("- **Target symbols:** " + ", ".join(f"`{s}`" for s in symbols))
    missing = payload.get("missing_target_files") or []
    if missing:
        lines.append("- **Missing targets (not found in scan):** " + ", ".join(f"`{m}`" for m in missing))

    budget = payload.get("budget") or {}
    sel_n = int(budget.get("selected_file_count") or 0)
    all_n = int(payload.get("all_ranked_count") or sel_n)
    est_bytes = int(budget.get("estimated_bytes") or 0)
    est_tokens = int(budget.get("estimated_tokens") or 0)
    method = str(budget.get("estimation_method") or ESTIMATION_METHOD)
    lines.append(
        f"- **Estimated budget (estimated only; actual_tokens=null):** "
        f"{sel_n} of {all_n} ranked file(s) · {est_bytes} bytes · ~{est_tokens} estimated tokens ({method})"
    )

    omitted = int(payload.get("omitted_ranked_count") or 0)
    if omitted > 0:
        top_k = payload.get("top_k")
        lines.append(
            f"- **Advisory note (no silent suppression):** {omitted} additional ranked file(s) "
            f"omitted from top-{top_k} preview — run the expand command below to view all."
        )

    if payload.get("dynamic_risk"):
        lines.extend(["", "## ⚠️ Untraced / Dynamic Dependency Risk", ""])
        warning_text = payload.get("dynamic_risk_warning") or "Untraced / dynamic dependency risk detected."
        lines.append(f"- {warning_text}")
        mechs = payload.get("dynamic_risk_mechanisms") or []
        if mechs:
            lines.append("- **Detected mechanisms:** " + ", ".join(f"`{m}`" for m in mechs))
        for sig in payload.get("dynamic_risk_signals") or []:
            rel = sig.get("rel_path", "")
            lineno = sig.get("line", 0)
            mech = sig.get("mechanism", "")
            detail = sig.get("detail", "")
            lines.append(f"  - `{rel}:{lineno}` — `{mech}` ({detail})")

    ranked_files = payload.get("ranked_files") or []
    lines.extend(["", "## Suggested Files (Deterministic Ranking)", ""])
    if ranked_files:
        for idx, row in enumerate(ranked_files, start=1):
            rel = row.get("rel_path", "")
            score = int(row.get("score") or 0)
            hop = row.get("hop_distance")
            hop_label = "-" if hop is None else str(hop)
            fbytes = int(row.get("bytes") or 0)
            ftokens = int(row.get("estimated_tokens") or 0)
            lines.append(
                f"{idx}. `{rel}` — score={score}, hop={hop_label}, {fbytes} B (~{ftokens} est. tokens)"
            )
            reasons = row.get("reasons") or []
            if reasons:
                reason_parts = [
                    f"`{r.get('code')}` (+{int(r.get('weight') or 0)}): {r.get('detail', '')}"
                    for r in reasons
                ]
                lines.append("   - Reasons: " + "; ".join(reason_parts))
    else:
        lines.append("_No repository files matched the supplied targets, symbols, or query._")

    circular = payload.get("circular_groups") or []
    if circular:
        lines.extend(["", "## Circular Import Groups", ""])
        for group in circular:
            lines.append("- " + " ↔ ".join(f"`{mod}`" for mod in group))

    lines.extend([
        "",
        "## Expand Context (Advisory — No Silent Suppression)",
        "",
        f"- Run: `{payload.get('expand_command', 'crsi-status --how --all')}`",
        "",
    ])
    return "\n".join(lines)


def register_how_args(parser: argparse.ArgumentParser) -> None:
    """Register `--how` advisory context map flags on `crsi-status` without altering defaults."""
    parser.add_argument("--how", action="store_true", help="Emit a read-only /how advisory repository context map")
    parser.add_argument("--target", action="append", default=None, help="Target file path(s) for --how ranking (repeatable)")
    parser.add_argument("--symbol", action="append", default=None, help="Target symbol name(s) for --how ranking (repeatable)")
    parser.add_argument("--top-k", type=int, default=None, help=f"Max ranked files to display in --how mode (default: {DEFAULT_TOP_K})")
    parser.add_argument("--all", dest="show_all", action="store_true", help="Show all ranked files in --how mode (no top-k truncation)")
    parser.add_argument("--max-depth", type=int, default=2, help="Max static import/caller BFS depth in --how mode (default: 2)")


def dispatch_how_args(args: argparse.Namespace) -> int:
    """Execute read-only `--how` suggestion output from parsed CLI arguments."""
    payload = build_how_suggestion(
        args.project_dir,
        query=args.query or "",
        target_files=args.target,
        target_symbols=args.symbol,
        top_k=args.top_k,
        show_all=bool(args.show_all),
        max_depth=args.max_depth,
    )
    if args.json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(render_how_markdown(payload))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Emit a read-only /how advisory repository context map.")
    parser.add_argument("--project-dir", default=".", help="Project root (default: current directory)")
    parser.add_argument("-q", "--query", default="", help="Optional task query or keywords")
    parser.add_argument("--json", action="store_true", help="Emit JSON instead of Markdown")
    register_how_args(parser)
    args = parser.parse_args(argv)

    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if callable(reconfigure):
        reconfigure(encoding="utf-8", errors="replace")

    return dispatch_how_args(args)


if __name__ == "__main__":
    raise SystemExit(main())
