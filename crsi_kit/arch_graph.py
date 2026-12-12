"""Zero-token deterministic AST architecture & dependency graph for crsi-kit.

100% Python 3.11+ stdlib (< 300 lines, zero internal crsi_kit deps):
- Scans local Python modules while pruning frozen/vendor directories
- Extracts docstrings (plain-English role), line counts, internal imports, fan-in/out
- Detects circular coupling (direct mutual pairs + Tarjan SCC), Pareto badges & 4-box subsystems
- Emits structured JSON, standalone SVG, and self-contained offline interactive HTML
"""

from __future__ import annotations

import ast
import html as html_lib
import json
import os
from pathlib import Path
import time
from typing import Any

EXCLUDED_DIR_NAMES = frozenset({
    ".git", "__pycache__", ".venv", "venv", ".crsi_worktrees", "node_modules",
    "build", "dist", ".pytest_cache", ".mypy_cache", ".ruff_cache", "non_coder_pack", "workflows",
})
EXCLUDED_REL_PREFIXES = ("experiments/latent_bridge",)
SUBSYSTEMS: tuple[tuple[str, str, str], ...] = (
    ("cli_ui", "CLI / UI", "#2563eb"),
    ("execution_isolation", "Execution / Isolation", "#d97706"),
    ("memory_sim", "Memory / SIM", "#7c3aed"),
    ("analytics_sync", "Analytics / Sync", "#059669"),
)
_SUBSYSTEM_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("cli_ui", ("cli", "ui_", "status", "init_", "plan_", "arch_graph")),
    ("execution_isolation", ("loop_", "git_", "sandbox", "controller", "eval_", "stack_", "event", "lock")),
    ("memory_sim", ("sim_", "memory_", "rule_", "gist_", "convo_", "risk_")),
    ("analytics_sync", ("metric", "sync", "workspace_", "export", "report")),
)
_FILE_PARSE_CACHE: dict[str, tuple[int, int, int, str, list[tuple[int, str, list[str]]], str | None]] = {}

def _is_excluded_rel(rel_posix: str) -> bool:
    return any(p in EXCLUDED_DIR_NAMES for p in rel_posix.split("/")) or any(
        rel_posix == pref or rel_posix.startswith(pref + "/") for pref in EXCLUDED_REL_PREFIXES
    )

def _classify_subsystem(short_name: str) -> str:
    low = short_name.lower()
    return next((k for k, kws in _SUBSYSTEM_KEYWORDS if any(kw in low for kw in kws)), "analytics_sync")


def _iter_python_files(root: Path, scan_root: Path) -> list[Path]:
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(scan_root):
        cur = Path(dirpath)
        dirnames[:] = [d for d in sorted(dirnames) if not _is_excluded_rel((cur / d).relative_to(root).as_posix())]
        found.extend(
            cur / f for f in sorted(filenames)
            if f.endswith(".py") and not _is_excluded_rel((cur / f).relative_to(root).as_posix())
        )
    return found

def _module_name_for(root: Path, fpath: Path) -> str:
    parts = list(fpath.relative_to(root).with_suffix("").parts)
    return ".".join(parts[:-1] if parts and parts[-1] == "__init__" else parts) or fpath.stem


def _collect_raw_imports(tree: ast.AST) -> list[tuple[int, str, list[str]]]:
    """Walk only statement containers (never expression leaves) to collect Import/ImportFrom."""
    out: list[tuple[int, str, list[str]]] = []
    stack: list[ast.AST] = [tree]
    while stack:
        node = stack.pop()
        if isinstance(node, ast.Import):
            out.append((-1, "", [a.name for a in node.names]))
        elif isinstance(node, ast.ImportFrom):
            out.append((node.level, node.module or "", [a.name for a in node.names]))
        else:
            for attr in ("body", "orelse", "finalbody", "handlers", "cases"):
                children = getattr(node, attr, None)
                if isinstance(children, list):
                    stack.extend(children)
    return out


def _parse_file_cached(fpath: Path, rel_path: str) -> tuple[int, str, list[tuple[int, str, list[str]]], str | None]:
    key = str(fpath)
    try:
        st = fpath.stat()
        mtime_ns, size = int(st.st_mtime_ns), int(st.st_size)
    except OSError as exc:
        return 0, f"Read error: {exc}", [], str(exc)
    cached = _FILE_PARSE_CACHE.get(key)
    if cached and cached[0] == mtime_ns and cached[1] == size:
        return cached[2], cached[3], cached[4], cached[5]
    try:
        src = fpath.read_text(encoding="utf-8", errors="replace")
        tree = ast.parse(src, filename=rel_path)
        doc = (ast.get_docstring(tree) or "").strip()
        role = next((ln.strip() for ln in doc.splitlines() if ln.strip()), "No module docstring.")[:160]
        raw_imports = _collect_raw_imports(tree)
        res = (len(src.splitlines()), role, raw_imports, None)
    except (OSError, SyntaxError) as exc:
        res = (0, f"Parse error: {exc}", [], str(exc))
    _FILE_PARSE_CACHE[key] = (mtime_ns, size, *res)
    return res


def _resolve_imports(raw_imports: list[tuple[int, str, list[str]]], mod_name: str, is_pkg_init: bool, known: set[str]) -> list[str]:
    pkg_parts = mod_name.split(".") if is_pkg_init else mod_name.split(".")[:-1]
    deps: set[str] = set()

    def _match(candidate: str) -> None:
        cur = candidate
        while cur:
            if cur in known and cur != mod_name:
                deps.add(cur)
                return
            if "." not in cur:
                break
            cur = cur.rsplit(".", 1)[0]

    for level, module, names in raw_imports:
        if level < 0:
            for nm in names:
                _match(nm)
            continue
        base_parts = list(pkg_parts[: max(0, len(pkg_parts) - (level - 1))]) if level > 0 else []
        if level > 0 and module:
            base_parts.extend(module.split("."))
        base = ".".join(base_parts) if level > 0 else module
        _match(base)
        for nm in names:
            if nm != "*" and base:
                _match(f"{base}.{nm}")
    return sorted(deps)


def _find_sccs(nodes: list[str], adj: dict[str, list[str]]) -> list[list[str]]:
    index, indices, lowlink, stack, on_stack, sccs = 0, {}, {}, [], set(), []

    def strongconnect(v: str) -> None:
        nonlocal index
        indices[v] = lowlink[v] = index
        index += 1
        stack.append(v)
        on_stack.add(v)
        for w in adj.get(v, ()):
            if w not in indices:
                strongconnect(w)
                lowlink[v] = min(lowlink[v], lowlink[w])
            elif w in on_stack:
                lowlink[v] = min(lowlink[v], indices[w])
        if lowlink[v] == indices[v]:
            comp: list[str] = []
            while True:
                w = stack.pop()
                on_stack.remove(w)
                comp.append(w)
                if w == v:
                    break
            if len(comp) > 1:
                sccs.append(sorted(comp))

    for n in nodes:
        if n not in indices:
            strongconnect(n)
    return sorted(sccs)

def _read_active_plan(root: Path) -> dict[str, Any] | None:
    plan_file = root / "docs" / "plans" / "ACTIVE_PLAN.json"
    if not plan_file.is_file():
        return None
    try:
        raw = json.loads(plan_file.read_text(encoding="utf-8"))
        return {k: str(raw.get(k) or "") for k in ("current_phase", "phase_title", "status", "plan_path", "updated_at")} if isinstance(raw, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def build_arch_graph(project_dir: str | Path, package_dir: str | None = None) -> dict[str, Any]:
    """Deterministically scan local Python modules and return structured architecture graph."""
    t0 = time.perf_counter()
    root = Path(project_dir).resolve()
    scan_root = (root / package_dir).resolve() if package_dir else (root / "crsi_kit" if (root / "crsi_kit").is_dir() else root)
    py_files = _iter_python_files(root, scan_root) if scan_root.exists() else []
    file_meta = [(_module_name_for(root, fp), fp, fp.relative_to(root).as_posix()) for fp in py_files]
    known = {m for m, _, _ in file_meta}
    parsed: dict[str, dict[str, Any]] = {}
    adj: dict[str, list[str]] = {}
    used_by: dict[str, list[str]] = {m: [] for m in known}

    for mod_id, fpath, rel_path in file_meta:
        lines, role, raw_imports, parse_err = _parse_file_cached(fpath, rel_path)
        deps = _resolve_imports(raw_imports, mod_id, fpath.name == "__init__.py", known)
        adj[mod_id] = deps
        for dep in deps:
            used_by[dep].append(mod_id)
        label = mod_id.rsplit(".", 1)[-1]
        parsed[mod_id] = {
            "id": mod_id, "label": label, "rel_path": rel_path, "lines": lines,
            "role": role, "subsystem": _classify_subsystem(label), "depends_on": deps, "parse_error": parse_err,
        }

    node_ids = sorted(parsed.keys())
    sccs = _find_sccs(node_ids, adj)
    mutual_pairs: set[tuple[str, str]] = {
        (min(u, v), max(u, v)) for u in node_ids for v in adj.get(u, ()) if u in adj.get(v, ())
    }
    mutual_nodes = {m for pair in mutual_pairs for m in pair}
    nodes, edges = [], []

    for mod_id in node_ids:
        rec = parsed[mod_id]
        callers = sorted(set(used_by.get(mod_id, [])))
        fan_in, fan_out = len(callers), len(rec["depends_on"])
        badges = [b for b, cond in (
            ("Circular", mod_id in mutual_nodes),
            ("Monolith", rec["lines"] > 500),
            ("Core Hub", fan_in >= 5 or (fan_in + fan_out >= 8)),
        ) if cond] or ["Leaf / Safe"]
        nodes.append({**rec, "used_by": callers, "fan_in": fan_in, "fan_out": fan_out, "badges": badges, "primary_badge": badges[0]})
        for dep in rec["depends_on"]:
            edges.append({"source": mod_id, "target": dep, "circular": (min(mod_id, dep), max(mod_id, dep)) in mutual_pairs})

    return {
        "schema": "crsi.arch_graph.v1", "project_name": root.name,
        "scan_root": scan_root.relative_to(root).as_posix() if scan_root != root else ".",
        "scan_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "subsystems": [{"id": k, "title": t, "color": c} for k, t, c in SUBSYSTEMS],
        "nodes": nodes, "edges": edges, "circular_groups": sccs,
        "circular_pairs": [list(p) for p in sorted(mutual_pairs)],
        "summary": {
            "module_count": len(nodes), "edge_count": len(edges),
            "circular_pair_count": len(mutual_pairs),
            "monolith_count": sum(1 for n in nodes if "Monolith" in n["badges"]),
            "core_hub_count": sum(1 for n in nodes if "Core Hub" in n["badges"]),
            "total_lines": sum(int(n["lines"]) for n in nodes),
        },
        "active_plan": _read_active_plan(root),
    }


def render_arch_graph_svg(graph: dict[str, Any]) -> str:
    """Render a standalone zero-dependency 4-box Pareto SVG architecture map."""
    e = lambda s: html_lib.escape(str(s), quote=True)  # noqa: E731
    badge_fill = {"Circular": "#dc2626", "Monolith": "#d97706", "Core Hub": "#2563eb", "Leaf / Safe": "#059669"}
    by_sub: dict[str, list[dict[str, Any]]] = {k: [] for k, _, _ in SUBSYSTEMS}
    for n in graph.get("nodes") or []:
        by_sub.setdefault(str(n.get("subsystem") or "analytics_sync"), []).append(n)
    col_w, gap, pad, top = 460, 20, 20, 74
    row_h = [max(160, 56 + 30 * max(len(by_sub[SUBSYSTEMS[r * 2][0]]), len(by_sub[SUBSYSTEMS[r * 2 + 1][0]]))) for r in (0, 1)]
    width, height = pad * 2 + col_w * 2 + gap, top + row_h[0] + gap + row_h[1] + pad
    summary, plan = graph.get("summary") or {}, graph.get("active_plan") or {}
    plan_txt = f" | Plan Phase {plan.get('current_phase')} ({plan.get('status')})" if plan.get("current_phase") else ""
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" style="font-family:system-ui,sans-serif;background:#f8fafc">',
        f'<text x="{pad}" y="30" font-size="18" font-weight="700" fill="#0f172a">{e(graph.get("project_name", "Project"))} — Architecture Map</text>',
        f'<text x="{pad}" y="52" font-size="12" fill="#475569">{int(summary.get("module_count", 0))} modules · {int(summary.get("edge_count", 0))} edges · {int(summary.get("circular_pair_count", 0))} circular pairs{e(plan_txt)}</text>',
    ]
    for idx, (sub_id, title, color) in enumerate(SUBSYSTEMS):
        r, c = divmod(idx, 2)
        bx, by, bh = pad + c * (col_w + gap), top + (0 if r == 0 else row_h[0] + gap), row_h[r]
        parts.append(f'<rect x="{bx}" y="{by}" width="{col_w}" height="{bh}" rx="12" fill="#ffffff" stroke="{e(color)}" stroke-width="1.5"/>')
        parts.append(f'<text x="{bx + 14}" y="{by + 24}" font-size="13" font-weight="700" fill="{e(color)}">{e(title)} ({len(by_sub[sub_id])})</text>')
        for i, node in enumerate(by_sub[sub_id]):
            ny, pb = by + 38 + i * 30, str(node.get("primary_badge") or "Leaf / Safe")
            parts.append(f'<rect x="{bx + 12}" y="{ny}" width="{col_w - 24}" height="24" rx="6" fill="#f1f5f9" stroke="#cbd5e1"/>')
            parts.append(f'<text x="{bx + 20}" y="{ny + 16}" font-size="11.5" font-weight="600" fill="#0f172a">{e(node.get("label", ""))}</text>')
            parts.append(f'<text x="{bx + col_w - 118}" y="{ny + 16}" font-size="10.5" fill="#475569">{int(node.get("lines", 0))}L · in:{int(node.get("fan_in", 0))} out:{int(node.get("fan_out", 0))}</text>')
            parts.append(f'<rect x="{bx + col_w - 92}" y="{ny + 4}" width="74" height="16" rx="8" fill="{badge_fill.get(pb, "#475569")}"/>')
            parts.append(f'<text x="{bx + col_w - 55}" y="{ny + 15}" font-size="9.5" text-anchor="middle" fill="#ffffff">{e(pb)}</text>')
    parts.append("</svg>")
    return "\n".join(parts)


def render_arch_graph_html(graph: dict[str, Any]) -> str:
    """Render a self-contained offline interactive HTML snapshot (zero external deps)."""
    title = html_lib.escape(f"{graph.get('project_name', 'Project')} — Interactive Architecture Map", quote=True)
    safe_json = json.dumps(graph, ensure_ascii=False).replace("</", "<\\/")
    svg = render_arch_graph_svg(graph)
    return (
        f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"/><title>{title}</title>'
        "<style>body{font-family:system-ui,sans-serif;margin:20px;background:#f8fafc;color:#0f172a}"
        ".grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:14px;margin:14px 0}"
        ".box{background:#fff;border:1px solid #cbd5e1;border-radius:10px;padding:12px}"
        ".mod{display:flex;justify-content:space-between;padding:6px 8px;margin:4px 0;border-radius:6px;border:1px solid #e2e8f0;cursor:pointer;font-size:13px}"
        ".mod.sel{background:#dbeafe;border-color:#2563eb}.mod.dep{background:#fef3c7;border-color:#d97706}.mod.used{background:#dcfce7;border-color:#16a34a}"
        ".insp{background:#fff;border:1px solid #cbd5e1;border-radius:10px;padding:14px;margin-top:14px}</style></head>"
        f'<body><h1>{title}</h1><div id="grid" class="grid"></div>'
        '<div id="insp" class="insp">Click any module to inspect its role and blast radius.</div>'
        f'<details style="margin-top:16px"><summary>Static SVG Overview</summary>{svg}</details>'
        f'<script>const G={safe_json};const esc=s=>String(s||"").replace(/[&<>"\']/g,c=>({{"&":"&amp;","<":"&lt;",">":"&gt;",\'"\':"&quot;","\'":"&#39;"}}[c]));'
        'let sel=null;function draw(){const g=document.getElementById("grid"),cur=G.nodes.find(n=>n.id===sel);'
        'const deps=new Set(cur?cur.depends_on:[]),used=new Set(cur?cur.used_by:[]);'
        'g.innerHTML=G.subsystems.map(s=>\'<div class="box"><h3 style="margin:0 0 8px;color:\'+esc(s.color)+\'">\'+esc(s.title)+\'</h3>\'+'
        'G.nodes.filter(n=>n.subsystem===s.id).map(n=>\'<div class="mod\'+(n.id===sel?\' sel\':deps.has(n.id)?\' dep\':used.has(n.id)?\' used\':\'\')+\'" data-id="\'+esc(n.id)+\'"><span>\'+esc(n.label)+\'</span><span>\'+n.lines+\'L · \'+esc(n.primary_badge)+\'</span></div>\').join(\'\')+\'</div>\').join(\'\');'
        'g.querySelectorAll(".mod").forEach(el=>el.onclick=()=>{sel=el.dataset.id;draw();});'
        'const i=document.getElementById("insp");i.innerHTML=cur?\'<strong>\'+esc(cur.id)+\'</strong> (\'+esc(cur.primary_badge)+\', \'+cur.lines+\'L)<p>\'+esc(cur.role)+\'</p><p><b>Depends on:</b> \'+esc(cur.depends_on.join(", ")||"none")+\'</p><p><b>Used by (blast radius):</b> \'+esc(cur.used_by.join(", ")||"none")+\'</p>\':\'Click any module to inspect its role and blast radius.\';}draw();</script></body></html>'
    )
