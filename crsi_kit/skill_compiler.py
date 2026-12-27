"""Two-Tier Skill Compiler: Tier-1 AWM Workflows + Tier-2 Hardened Python (Plan 13.2B).

100% Python 3.11+ stdlib (`<= 450` lines):
- Tier 1 (Workflow Skills): Markdown + JSON manifest from `Accepted`/`Rejected` `SIM-*` & gists.
- Tier 2 (Hardened Skills): `.crsi_local/skill_compile_queue.json` from scoreboard
  `compile_candidates` + `Accepted` clusters (`>= 3`), scaffolds, and `harden_skill()`.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
import hashlib
import json
from pathlib import Path
import re
from typing import Any

from crsi_kit.gist_store import gists_path, load_gists
from crsi_kit.memory_outcome import build_memory_scoreboard
from crsi_kit.sim_store import _now_iso, atomic_write_text, file_lock, load_ledger, sanitize_text
from crsi_kit.skill_registry import (
    DEFAULT_TIMEOUT_SEC, MIN_VERIFIED_REFS, SkillRegistryError, harden_skill, list_skills, resolve_skills_dir,
)

COMPILER_SCHEMA_VERSION, WORKFLOWS_SUBDIR = 1, "workflows"
WORKFLOW_MANIFEST_FILENAME, WORKFLOW_LOCK_FILENAME = "workflows_manifest.json", ".crsi_workflows.lock"
QUEUE_REL, QUEUE_LOCK_REL = Path(".crsi_local") / "skill_compile_queue.json", Path(".crsi_local") / ".skill_compile_queue.lock"
MAX_WORKFLOW_ITEMS, MAX_ITEM_CHARS = 8, 180
_SKILL_ID_RE, _TOKEN_RE = re.compile(r"^[a-z][a-z0-9_-]{1,63}$"), re.compile(r"[a-z0-9]{3,}")

__all__ = [
    "COMPILER_SCHEMA_VERSION", "QUEUE_REL", "WORKFLOWS_SUBDIR", "WORKFLOW_MANIFEST_FILENAME",
    "auto_compile_deterministic_helpers", "build_compile_queue", "compile_hardened_skill",
    "compile_workflow_skill", "detect_workflow_candidates", "list_workflow_skills",
    "load_compile_queue", "load_workflow_manifest", "render_skill_scaffold", "resolve_workflows_dir",
]


def _slugify_skill_id(raw: str, *, prefix: str = "skill") -> str:
    cleaned = re.sub(r"[^a-z0-9_-]+", "_", str(raw or "").strip().lower()).strip("_-") or "untitled"
    if not cleaned[0].isalpha() or (prefix and not cleaned.startswith(f"{prefix}_")):
        cleaned = f"{prefix}_{cleaned}"
    cleaned = cleaned[:64].rstrip("_-")
    return cleaned if len(cleaned) >= 2 else f"{prefix}_a"


def _validate_skill_id(skill_id: str) -> str:
    cleaned = str(skill_id or "").strip()
    if not _SKILL_ID_RE.match(cleaned):
        raise ValueError("Invalid skill_id: must match ^[a-z][a-z0-9_-]{1,63}$")
    return cleaned


def _clean_text(value: Any, *, max_chars: int = 240) -> str:
    return " ".join(sanitize_text(str(value or "")).split())[:max_chars]


def _clean_list(items: Sequence[Any], *, limit: int = MAX_WORKFLOW_ITEMS, max_chars: int = MAX_ITEM_CHARS) -> list[str]:
    out, seen = [], set()
    for raw in items:
        if (text := _clean_text(raw, max_chars=max_chars)) and text.lower() not in seen:
            seen.add(text.lower())
            out.append(text)
            if len(out) >= limit:
                break
    return out


def _dedup_ids(items: Sequence[Any]) -> list[str]:
    return list(dict.fromkeys(s for raw in items if (s := _clean_text(raw, max_chars=64))))


def _tokenize(text: str) -> set[str]:
    return set(_TOKEN_RE.findall(str(text or "").lower()))


def resolve_workflows_dir(
    project_dir: str | Path | None = None, *, scope: str = "project", home_dir: str | Path | None = None
) -> Path:
    """Resolve `<project>/crsi_skills/workflows/` or `$CRSI_HOME/.crsi/skills/workflows/`."""
    return resolve_skills_dir(project_dir, scope=scope, home_dir=home_dir) / WORKFLOWS_SUBDIR


def load_workflow_manifest(workflows_dir: Path) -> dict[str, Any]:
    """Load `workflows_manifest.json` or return an empty v1 manifest."""
    path = workflows_dir / WORKFLOW_MANIFEST_FILENAME
    if not path.exists():
        return {"schema_version": COMPILER_SCHEMA_VERSION, "workflows": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("workflows"), dict):
        raise ValueError("Invalid workflows manifest structure")
    data.setdefault("schema_version", COMPILER_SCHEMA_VERSION)
    return data


def _save_workflow_manifest(workflows_dir: Path, manifest: dict[str, Any]) -> Path:
    workflows_dir.mkdir(parents=True, exist_ok=True)
    path = workflows_dir / WORKFLOW_MANIFEST_FILENAME
    atomic_write_text(path, json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    return path


def _render_workflow_markdown(record: Mapping[str, Any]) -> str:
    lines = [
        f"# Workflow Skill: {record['skill_id']}", "",
        f"- **Tier:** `{record['tier']}` | **Verified Count:** `{record['verified_count']}`",
        f"- **Source SIM IDs:** {', '.join(record['source_sim_ids']) or 'none'}",
        f"- **Gist Refs:** {', '.join(record['gist_refs']) or 'none'}", "",
        "## Summary", str(record["summary"]), "", "## When To Use", str(record["when_to_use"]), "",
        "## Steps", *(f"{idx}. {step}" for idx, step in enumerate(record["steps"], start=1)),
    ]
    if record["avoid"]:
        lines.extend(["", "## Avoid (Paired Rejected Pitfalls)", *(f"- {p}" for p in record["avoid"])])
    return "\n".join(lines).rstrip() + "\n"


def compile_workflow_skill(
    skill_id: str, summary: str, when_to_use: str, steps: Sequence[str], *,
    avoid: Sequence[str] = (), source_sim_ids: Sequence[str] = (), gist_refs: Sequence[str] = (),
    verified_count: int | None = None, project_dir: str | Path | None = None,
    scope: str = "project", home_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Compile and persist a Tier-1 portable workflow skill (Markdown + JSON manifest)."""
    sid = _validate_skill_id(skill_id)
    clean_summary, clean_when, clean_steps = _clean_text(summary), _clean_text(when_to_use), _clean_list(steps)
    if not clean_summary or not clean_when or not clean_steps:
        raise ValueError("Workflow summary, when_to_use, and steps must not be empty")
    sim_ids, gists = _dedup_ids(source_sim_ids), _dedup_ids(gist_refs)
    wdir = resolve_workflows_dir(project_dir, scope=scope, home_dir=home_dir)
    wdir.mkdir(parents=True, exist_ok=True)
    md_name = f"{sid}.md"
    record: dict[str, Any] = {
        "skill_id": sid, "tier": "workflow", "summary": clean_summary, "when_to_use": clean_when,
        "steps": clean_steps, "avoid": _clean_list(avoid), "source_sim_ids": sim_ids,
        "gist_refs": gists, "verified_count": len(sim_ids) if verified_count is None else max(0, int(verified_count)),
        "markdown_name": md_name, "scope": scope, "updated_at": _now_iso(),
    }
    md_text = _render_workflow_markdown(record)
    record["sha256"] = hashlib.sha256(md_text.encode("utf-8")).hexdigest()
    with file_lock(wdir / WORKFLOW_LOCK_FILENAME):
        manifest = load_workflow_manifest(wdir)
        atomic_write_text(wdir / md_name, md_text)
        manifest["workflows"][sid] = record
        _save_workflow_manifest(wdir, manifest)
    return record


def list_workflow_skills(
    *, project_dir: str | Path | None = None, scope: str = "auto", query: str = "", home_dir: str | Path | None = None
) -> list[dict[str, Any]]:
    """List Tier-1 workflow skills across project and/or global scopes."""
    scopes = (["global", "project"] if project_dir is not None else ["global"]) if scope == "auto" else ([scope] if scope in ("project", "global") else None)
    if scopes is None:
        raise ValueError("scope must be 'auto', 'project', or 'global'")
    merged: dict[str, dict[str, Any]] = {}
    for sc in scopes:
        for sid, rec in load_workflow_manifest(resolve_workflows_dir(project_dir, scope=sc, home_dir=home_dir))["workflows"].items():
            if isinstance(rec, dict):
                merged[sid] = {**rec, "scope": sc}
    tokens = [tok for tok in re.findall(r"[a-z0-9_-]+", query.lower()) if tok]
    return [
        merged[sid] for sid in sorted(merged)
        if not tokens or any(t in " ".join(str(merged[sid].get(k, "")) for k in ("skill_id", "summary", "when_to_use")).lower() for t in tokens)
    ]


def _load_ledger_entries(project_dir: str | Path) -> list[dict[str, Any]]:
    path = Path(project_dir).resolve() / "sim_ledger.json"
    return [e for e in load_ledger(path).get("entries", []) if isinstance(e, dict)] if path.is_file() else []


def _load_active_gists(home_dir: str | Path | None) -> list[dict[str, Any]]:
    if not gists_path(home_dir=home_dir).is_file():
        return []
    try:
        return [g for g in load_gists(home_dir=home_dir) if isinstance(g, dict) and g.get("status", "active") == "active"]
    except (OSError, ValueError):
        return []


def _match_gist_refs(cluster_tokens: set[str], gists: Sequence[Mapping[str, Any]], *, limit: int = 5) -> list[str]:
    scored = []
    for gist in gists:
        if gid := str(gist.get("gist_id") or "").strip():
            gtokens = _tokenize(f"{' '.join(str(t) for t in (gist.get('concept_tags') or ()))} {gist.get('summary', '')}")
            if overlap := len(cluster_tokens & gtokens):
                scored.append((overlap, gid))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [gid for _, gid in scored[:limit]]


def detect_workflow_candidates(
    project_dir: str | Path, *, home_dir: str | Path | None = None,
    min_accepted: int = 2, auto_promote: bool = False, scope: str = "project",
) -> list[dict[str, Any]]:
    """Cluster Accepted/Rejected SIM entries + gists into Tier-1 workflow candidates."""
    root = Path(project_dir).resolve()
    entries = _load_ledger_entries(root)
    if not entries:
        return []
    gists = _load_active_gists(home_dir)
    existing = {r["skill_id"] for r in list_workflow_skills(project_dir=root, scope="auto", home_dir=home_dir) if r.get("skill_id")}
    clusters: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for entry in entries:
        pid, verdict = _clean_text(entry.get("problem_id") or "", max_chars=80), str(entry.get("verdict") or "").strip()
        if pid and verdict in ("Accepted", "Rejected"):
            clusters.setdefault(pid, {"Accepted": [], "Rejected": []})[verdict].append(entry)
    candidates: list[dict[str, Any]] = []
    for pid, bucket in clusters.items():
        acc, rej = bucket["Accepted"], bucket["Rejected"]
        acc_ids, rej_ids = _dedup_ids([e.get("id") for e in acc]), _dedup_ids([e.get("id") for e in rej])
        if not (len(acc_ids) >= max(1, int(min_accepted)) or (acc_ids and rej_ids)):
            continue
        sid = _slugify_skill_id(pid, prefix="wf")
        targets = _clean_list([e.get("target") for e in acc], limit=4, max_chars=80)
        steps = _clean_list([e.get("rationale") or e.get("observed_outcome") or f"Apply verified fix for {pid}" for e in acc])
        avoid = _clean_list([e.get("rationale") or e.get("observed_outcome") or "" for e in rej] + [s for e in rej for s in (e.get("failure_signatures") or ())])
        gist_refs = _match_gist_refs(_tokenize(f"{pid} {' '.join(targets)} {' '.join(steps[:2])}"), gists)
        summary = _clean_text(f"Verified workflow for {pid}: {steps[0]}")
        when_to_use = _clean_text(f"When resolving {pid}" + (f" touching {', '.join(targets[:3])}" if targets else ""))
        cand: dict[str, Any] = {
            "skill_id": sid, "problem_id": pid, "tier": "workflow", "summary": summary, "when_to_use": when_to_use,
            "steps": steps, "avoid": avoid, "source_sim_ids": acc_ids, "rejected_sim_ids": rej_ids,
            "gist_refs": gist_refs, "verified_count": len(acc_ids), "already_compiled": sid in existing,
        }
        if auto_promote:
            cand["promoted_record"] = compile_workflow_skill(
                sid, summary, when_to_use, steps, avoid=avoid, source_sim_ids=acc_ids,
                gist_refs=gist_refs, verified_count=len(acc_ids), project_dir=root, scope=scope, home_dir=home_dir,
            )
            cand["already_compiled"] = True
        candidates.append(cand)
    candidates.sort(key=lambda item: (-item["verified_count"], -len(item["avoid"]), item["skill_id"]))
    return candidates


def load_compile_queue(project_dir: str | Path) -> dict[str, Any]:
    """Load `.crsi_local/skill_compile_queue.json` or return an empty v1 queue."""
    path = Path(project_dir).resolve() / QUEUE_REL
    if not path.is_file():
        return {"schema_version": COMPILER_SCHEMA_VERSION, "updated_at": "", "pending_count": 0, "items": []}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise ValueError("Invalid skill compile queue structure")
    data.setdefault("schema_version", COMPILER_SCHEMA_VERSION)
    data.setdefault("updated_at", "")
    data["pending_count"] = sum(1 for item in data["items"] if item.get("status") == "skill_compile_needed")
    return data


def _save_compile_queue(project_dir: str | Path, items: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    root = Path(project_dir).resolve()
    path = root / QUEUE_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    ordered = sorted((dict(it) for it in items), key=lambda it: (it.get("status") != "skill_compile_needed", str(it.get("skill_id", ""))))
    payload = {
        "schema_version": COMPILER_SCHEMA_VERSION, "updated_at": _now_iso(), "items": ordered,
        "pending_count": sum(1 for it in ordered if it.get("status") == "skill_compile_needed"), "queue_path": str(path),
    }
    with file_lock(root / QUEUE_LOCK_REL):
        atomic_write_text(path, json.dumps(payload, indent=2, sort_keys=True) + "\n")
    return payload


def build_compile_queue(
    project_dir: str | Path, *, home_dir: str | Path | None = None,
    min_accepted_cluster: int = MIN_VERIFIED_REFS, persist: bool = True,
) -> dict[str, Any]:
    """Build Tier-2 compile queue from scoreboard compile_candidates and Accepted SIM clusters."""
    root = Path(project_dir).resolve()
    scoreboard = build_memory_scoreboard(root, home_dir=home_dir)
    entries = _load_ledger_entries(root)
    hardened_ids = {r["skill_id"] for r in list_skills(project_dir=root, scope="auto", home_dir=home_dir) if r.get("skill_id")}
    prior_by_id = {str(it["skill_id"]): dict(it) for it in load_compile_queue(root).get("items", []) if isinstance(it, dict) and it.get("skill_id")}
    merged, now = {}, _now_iso()

    def _upsert(sid: str, item: dict[str, Any]) -> None:
        prev = prior_by_id.get(sid, {})
        if sid in hardened_ids:
            item["status"], item["last_error"] = "promoted", None
        elif prev.get("status") == "failed" and prev.get("last_error"):
            item["status"], item["last_error"] = "failed", prev["last_error"]
        merged[sid] = item

    for mem in scoreboard.get("memories", ()):
        if isinstance(mem, dict) and mem.get("compile_candidate") and (mid := str(mem.get("memory_id") or "").strip()):
            sid = _slugify_skill_id(mid, prefix="sk")
            _upsert(sid, {
                "skill_id": sid, "source_kind": "scoreboard_candidate", "memory_id": mid, "problem_id": mid,
                "summary": _clean_text(mem.get("label") or f"Verified helper for {mid}"),
                "source_sim_ids": _dedup_ids([mid] if mid.upper().startswith("SIM-") else [mem.get("last_sim_id")]),
                "compile_candidate_proof": {
                    "compile_candidate": True, "verified_wins": int(mem.get("verified_wins", 0)),
                    "verified_score": float(mem.get("verified_score") or 0.0), "regressions": int(mem.get("regressions", 0)),
                },
                "status": "skill_compile_needed", "last_error": None, "updated_at": now,
            })

    clusters: dict[str, list[dict[str, Any]]] = {}
    for entry in entries:
        if entry.get("verdict") == "Accepted" and (pid := _clean_text(entry.get("problem_id") or "", max_chars=80)):
            clusters.setdefault(pid, []).append(entry)
    threshold = max(MIN_VERIFIED_REFS, int(min_accepted_cluster))
    for pid, acc in clusters.items():
        sim_ids, sid = _dedup_ids([e.get("id") for e in acc]), _slugify_skill_id(pid, prefix="sk")
        if len(sim_ids) >= threshold and sid not in merged:
            _upsert(sid, {
                "skill_id": sid, "source_kind": "sim_cluster", "memory_id": None, "problem_id": pid,
                "summary": _clean_text(acc[-1].get("rationale") or f"Hardened helper for {pid}"),
                "source_sim_ids": sim_ids, "compile_candidate_proof": None,
                "status": "skill_compile_needed", "last_error": None, "updated_at": now,
            })

    if persist:
        return _save_compile_queue(root, list(merged.values()))
    ordered = sorted(merged.values(), key=lambda it: (it.get("status") != "skill_compile_needed", it["skill_id"]))
    return {
        "schema_version": COMPILER_SCHEMA_VERSION, "updated_at": now, "items": ordered,
        "pending_count": sum(1 for it in ordered if it.get("status") == "skill_compile_needed"), "queue_path": str(root / QUEUE_REL),
    }


def render_skill_scaffold(queue_item: Mapping[str, Any]) -> dict[str, Any]:
    """Generate a deterministic stdlib starter template (`code` + `test_code`) from a queue item."""
    raw_id = str(queue_item.get("skill_id") or queue_item.get("problem_id") or "helper")
    sid = raw_id if _SKILL_ID_RE.match(raw_id) else _slugify_skill_id(raw_id, prefix="sk")
    code = (
        f'"""Auto-scaffolded CRSI hardened skill: {sid}."""\nfrom __future__ import annotations\nimport json, os\nfrom typing import Any\n'
        f'def run(args: dict[str, Any] | None = None) -> dict[str, Any]:\n    return {{"ok": True, "skill_id": "{sid}", "inputs": sorted(dict(args or {{}}).keys())}}\n'
        'if __name__ == "__main__":\n    raw = os.environ.get("CRSI_SKILL_ARGS_JSON", "{}")\n'
        '    print(json.dumps(run(json.loads(raw) if raw.strip() else {}), sort_keys=True))\n'
    )
    test_code = (
        f"import unittest\nimport {sid} as skill_mod\nclass TestScaffoldedSkill(unittest.TestCase):\n    def test_run_returns_ok(self) -> None:\n"
        f'        out = skill_mod.run({{"sample": 1}})\n        self.assertEqual((out["ok"], out["skill_id"], out["inputs"]), (True, "{sid}", ["sample"]))\n'
        'if __name__ == "__main__":\n    unittest.main()\n'
    )
    return {
        "skill_id": sid, "summary": _clean_text(queue_item.get("summary") or f"Deterministic helper for {sid}", max_chars=200),
        "source_sim_ids": _dedup_ids(queue_item.get("source_sim_ids") or ()),
        "entry_args": {"args": "optional JSON dict via CRSI_SKILL_ARGS_JSON"},
        "compile_candidate_proof": queue_item.get("compile_candidate_proof"), "code": code, "test_code": test_code,
    }


def _record_queue_outcome(
    project_dir: str | Path, skill_id: str, *, status: str, summary: str,
    source_sim_ids: Sequence[str], error: str | None = None, sha256: str | None = None,
) -> None:
    items = [dict(it) for it in load_compile_queue(project_dir).get("items", []) if isinstance(it, dict)]
    now = _now_iso()
    for item in items:
        if item.get("skill_id") == skill_id:
            item.update({"status": status, "last_error": error, "updated_at": now})
            if sha256:
                item["sha256"] = sha256
            _save_compile_queue(project_dir, items)
            return
    entry: dict[str, Any] = {
        "skill_id": skill_id, "source_kind": "direct_compile", "memory_id": None, "problem_id": skill_id,
        "summary": _clean_text(summary), "source_sim_ids": _dedup_ids(source_sim_ids),
        "compile_candidate_proof": None, "status": status, "last_error": error, "updated_at": now,
    }
    if sha256:
        entry["sha256"] = sha256
    items.append(entry)
    _save_compile_queue(project_dir, items)


def compile_hardened_skill(
    skill_id: str, summary: str, code: str, test_code: str, source_sim_ids: Sequence[str], *,
    project_dir: str | Path | None = None, scope: str = "project", home_dir: str | Path | None = None,
    version: str = "1.0.0", entry_args: dict[str, Any] | None = None,
    compile_candidate_proof: dict[str, Any] | None = None, timeout: int = DEFAULT_TIMEOUT_SEC,
    consolidate_episodes: bool = True, update_queue: bool = True, raise_on_error: bool = False,
) -> dict[str, Any]:
    """Promote a Tier-2 skill via `skill_registry.harden_skill()` and log queue state."""
    clean_sid = str(skill_id or "").strip()
    try:
        record = harden_skill(
            clean_sid, summary, code, test_code, source_sim_ids, project_dir=project_dir, scope=scope,
            home_dir=home_dir, version=version, entry_args=entry_args,
            compile_candidate_proof=compile_candidate_proof, timeout=timeout, consolidate_episodes=consolidate_episodes,
        )
    except SkillRegistryError as exc:
        err_text = _clean_text(str(exc), max_chars=400)
        if project_dir is not None and update_queue:
            _record_queue_outcome(project_dir, clean_sid or "unknown_skill", status="failed", summary=summary, source_sim_ids=source_sim_ids, error=err_text)
        if raise_on_error:
            raise
        return {"ok": False, "status": "failed", "skill_id": clean_sid, "record": None, "error": err_text}
    if project_dir is not None and update_queue:
        _record_queue_outcome(project_dir, record["skill_id"], status="promoted", summary=record["summary"], source_sim_ids=record["source_sim_ids"], sha256=record["sha256"])
    return {"ok": True, "status": "promoted", "skill_id": record["skill_id"], "record": record, "error": None}


def _default_deterministic_specs(entries: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    accepted_ids = _dedup_ids([e.get("id") for e in entries if e.get("verdict") == "Accepted"])
    if len(accepted_ids) < MIN_VERIFIED_REFS:
        return []
    code = (
        '"""Read-only PEP 701 f-string checker (Python 3.11)."""\nfrom __future__ import annotations\n'
        'import json, os, re\nfrom pathlib import Path\n_BAD = re.compile(r"![rsa]\\s+\\}")\n'
        'def scan_paths(paths: list[str]) -> dict[str, object]:\n'
        '    hits = [{"path": str(Path(r)), "line": i} for r in paths if Path(r).is_file()'
        ' for i, ln in enumerate(Path(r).read_text(encoding="utf-8", errors="replace").splitlines(), 1) if _BAD.search(ln)]\n'
        '    return {"ok": not hits, "hit_count": len(hits), "hits": hits}\n'
        'if __name__ == "__main__":\n    raw = os.environ.get("CRSI_SKILL_ARGS_JSON", "{}")\n'
        '    print(json.dumps(scan_paths(list((json.loads(raw) if raw.strip() else {}).get("paths", []))), sort_keys=True))\n'
    )
    test_code = (
        "from pathlib import Path\nimport tempfile, unittest\nimport py311_fstring_check as mod\n"
        "class TestPy311FstringCheck(unittest.TestCase):\n    def test_scan(self) -> None:\n"
        '        with tempfile.TemporaryDirectory() as td:\n            c, b = Path(td) / "c.py", Path(td) / "b.py"\n'
        '            c.write_text("x = f\\"{a!r}\\"\\n", encoding="utf-8"); b.write_text("x = f\\"{a!" + "r }\\"\\n", encoding="utf-8")\n'
        '            self.assertTrue(mod.scan_paths([str(c)])["ok"]); r = mod.scan_paths([str(b)]); self.assertEqual((r["ok"], r["hit_count"]), (False, 1))\n'
        'if __name__ == "__main__":\n    unittest.main()\n'
    )
    return [{"skill_id": "py311_fstring_check", "code": code, "test_code": test_code,
             "summary": "Read-only stdlib checker flagging PEP 701 f-string conversion whitespace.",
             "source_sim_ids": accepted_ids[:MIN_VERIFIED_REFS], "entry_args": {"paths": "list of Python file paths"}}]


def auto_compile_deterministic_helpers(
    project_dir: str | Path, *, specs: Sequence[Mapping[str, Any]] | None = None,
    scope: str = "project", home_dir: str | Path | None = None, timeout: int = DEFAULT_TIMEOUT_SEC,
) -> dict[str, list[dict[str, Any]]]:
    """Auto-compile verified read-only stdlib helper specs via `compile_hardened_skill()`."""
    root = Path(project_dir).resolve()
    target_specs = list(specs) if specs is not None else _default_deterministic_specs(_load_ledger_entries(root))
    existing = {r["skill_id"] for r in list_skills(project_dir=root, scope=scope, home_dir=home_dir) if r.get("skill_id")}
    compiled, failed, skipped = [], [], []
    for spec in target_specs:
        sid = str(spec.get("skill_id") or "").strip()
        if sid in existing:
            skipped.append({"skill_id": sid, "reason": "already_hardened"})
            continue
        res = compile_hardened_skill(
            sid, str(spec.get("summary") or ""), str(spec.get("code") or ""), str(spec.get("test_code") or ""),
            list(spec.get("source_sim_ids") or ()), project_dir=root, scope=scope, home_dir=home_dir,
            entry_args=spec.get("entry_args") if isinstance(spec.get("entry_args"), dict) else None,
            compile_candidate_proof=spec.get("compile_candidate_proof") if isinstance(spec.get("compile_candidate_proof"), dict) else None,
            timeout=timeout, update_queue=True,
        )
        (compiled if res["ok"] else failed).append(res)
        if res["ok"]:
            existing.add(res["skill_id"])
    return {"compiled": compiled, "failed": failed, "skipped": skipped}
