"""Cross-window handoff bundle & copy-paste prompt engine (Plan 13.3).

100% Python 3.11+ stdlib (`<= 250` lines):
- `build_handoff_bundle()` inspects active plan, git branch/HEAD, compact user taste,
  skill counts, and compile queue without writing stray files in blank workspaces.
- `save_handoff_state()` persists `.crsi_local/handoff.json` atomically under `file_lock`
  (refusing blank uninitialized workspaces unless `allow_blank=True`).
- `render_handoff_prompt()` emits a compact copy-paste next-window prompt.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import json
from pathlib import Path
import shutil
import subprocess
from typing import Any

from crsi_kit.plan_store import load_active_plan
from crsi_kit.sim_store import _now_iso, atomic_write_text, file_lock, sanitize_text
from crsi_kit.skill_compiler import list_workflow_skills, load_compile_queue
from crsi_kit.skill_registry import list_skills
from crsi_kit.user_taste import format_taste_for_orient, load_user_taste

SCHEMA_VERSION = "1"
HANDOFF_REL = Path(".crsi_local") / "handoff.json"
HANDOFF_LOCK_NAME = ".crsi_handoff.lock"

__all__ = [
    "HANDOFF_REL",
    "SCHEMA_VERSION",
    "build_handoff_bundle",
    "load_handoff_state",
    "render_handoff_prompt",
    "save_handoff_state",
]


def _is_initialized(root: Path) -> bool:
    return (
        (root / "sim_ledger.json").is_file()
        or (root / "crsi_rules.jsonl").is_file()
        or (root / ".crsi_local").is_dir()
    )


def _git_info(root: Path) -> dict[str, Any]:
    git_bin = shutil.which("git")
    if not git_bin:
        return {"available": False, "branch": None, "head_sha": None}

    def _run(args: list[str]) -> str | None:
        try:
            proc = subprocess.run(
                [git_bin, *args],
                cwd=str(root),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=10,
                check=False,
            )
            return proc.stdout.strip() if proc.returncode == 0 else None
        except (OSError, subprocess.SubprocessError):
            return None

    branch = _run(["rev-parse", "--abbrev-ref", "HEAD"])
    sha = _run(["rev-parse", "--short", "HEAD"])
    return {"available": bool(branch or sha), "branch": branch, "head_sha": sha}


def _clean(text: Any, limit: int = 240) -> str:
    return " ".join(sanitize_text(str(text or "")).split())[:limit]


def build_handoff_bundle(
    project_dir: str | Path = ".",
    *,
    home_dir: str | Path | None = None,
    next_phase: str | None = None,
    summary: str = "",
    proof: Mapping[str, Any] | None = None,
    verify_commands: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Assemble a read-only handoff bundle (writes zero files even in blank workspaces)."""
    root = Path(project_dir).resolve()
    initialized = _is_initialized(root)
    plan = load_active_plan(root) if initialized else None
    if isinstance(plan, dict) and plan.get("corrupt"):
        plan = None

    taste_obj = load_user_taste(project_dir=root if initialized else None, home_dir=home_dir)
    taste_compact = format_taste_for_orient(taste_obj)
    git = _git_info(root)

    wf_count = 0
    hardened_count = 0
    queue_pending = 0
    if initialized:
        try:
            wf_count = len(list_workflow_skills(project_dir=root, scope="auto", home_dir=home_dir))
        except (OSError, ValueError):
            wf_count = 0
        try:
            hardened_count = len(list_skills(project_dir=root, scope="auto", home_dir=home_dir))
        except (OSError, ValueError):
            hardened_count = 0
        try:
            queue_pending = int(load_compile_queue(root).get("pending_count", 0))
        except (OSError, ValueError):
            queue_pending = 0

    resolved_phase = _clean(
        next_phase or (plan.get("current_phase") if isinstance(plan, dict) else "") or "",
        64,
    )
    clean_proof: dict[str, Any] = {}
    if isinstance(proof, Mapping):
        for key, val in proof.items():
            clean_proof[_clean(key, 48)] = _clean(val, 200) if isinstance(val, str) else val

    default_verify = [
        "crsi-sim skill list --tier all",
        "crsi-sim taste show",
        "python eval_suite/eval.py --fast-only",
    ]
    cmds = [_clean(c, 160) for c in (verify_commands or default_verify) if _clean(c, 160)][:8]

    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _now_iso(),
        "project_name": _clean(root.name, 80),
        "initialized_project": initialized,
        "git": git,
        "active_plan": (
            {
                "plan_path": str(plan.get("plan_path") or ""),
                "current_phase": str(plan.get("current_phase") or ""),
                "phase_title": _clean(plan.get("phase_title") or "", 120),
                "status": str(plan.get("status") or ""),
            }
            if isinstance(plan, dict)
            else None
        ),
        "next_phase": resolved_phase or None,
        "summary": _clean(summary, 320),
        "skills": {
            "workflow_count": wf_count,
            "hardened_count": hardened_count,
            "compile_queue_pending": queue_pending,
        },
        "user_taste_compact": taste_compact,
        "proof": clean_proof,
        "verify_commands": cmds,
    }


def save_handoff_state(
    project_dir: str | Path = ".",
    bundle: Mapping[str, Any] | None = None,
    *,
    home_dir: str | Path | None = None,
    allow_blank: bool = False,
    next_phase: str | None = None,
    summary: str = "",
    proof: Mapping[str, Any] | None = None,
    verify_commands: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Persist `.crsi_local/handoff.json` atomically; refuses blank workspaces by default."""
    root = Path(project_dir).resolve()
    if not allow_blank and not _is_initialized(root):
        raise ValueError(
            "Refusing to write .crsi_local/handoff.json in an uninitialized blank workspace "
            "(pass allow_blank=True to override)."
        )
    data = (
        dict(bundle)
        if bundle is not None
        else build_handoff_bundle(
            root,
            home_dir=home_dir,
            next_phase=next_phase,
            summary=summary,
            proof=proof,
            verify_commands=verify_commands,
        )
    )
    target = root / HANDOFF_REL
    target.parent.mkdir(parents=True, exist_ok=True)
    with file_lock(target.with_name(HANDOFF_LOCK_NAME)):
        atomic_write_text(target, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    return {"saved": True, "path": str(target), "bundle": data}


def load_handoff_state(project_dir: str | Path = ".") -> dict[str, Any] | None:
    """Load persisted `.crsi_local/handoff.json` if present."""
    path = Path(project_dir).resolve() / HANDOFF_REL
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def render_handoff_prompt(bundle: Mapping[str, Any]) -> str:
    """Render a compact, copy-paste next-window handoff prompt."""
    proj = str(bundle.get("project_name") or "project")
    plan = bundle.get("active_plan") if isinstance(bundle.get("active_plan"), Mapping) else None
    next_phase = bundle.get("next_phase") or (plan.get("current_phase") if plan else "next")
    plan_path = (plan.get("plan_path") if plan else None) or "docs/plans/ACTIVE_PLAN.json"
    git = bundle.get("git") if isinstance(bundle.get("git"), Mapping) else {}
    branch = git.get("branch") or "main"
    sha = git.get("head_sha") or "unknown"
    skills = bundle.get("skills") if isinstance(bundle.get("skills"), Mapping) else {}
    taste = str(bundle.get("user_taste_compact") or "").strip()
    summary = str(bundle.get("summary") or "").strip()
    proof = bundle.get("proof") if isinstance(bundle.get("proof"), Mapping) else {}

    lines = [
        f"Continue {proj} — Phase {next_phase} (`{plan_path}`, branch `{branch}` @ `{sha}`).",
        "",
        "Start by:",
        f'1. Calling `crsi_orient` and `crsi_retrieve` for "{proj} phase {next_phase}".',
        f"2. Checking `crsi-sim taste show` and `crsi-sim skill list --tier all` "
        f"(workflows={skills.get('workflow_count', 0)}, hardened={skills.get('hardened_count', 0)}, "
        f"queue={skills.get('compile_queue_pending', 0)}).",
        f"3. Opening `{plan_path}` at Phase `{next_phase}`.",
    ]
    if summary:
        lines.extend(["", f"Context: {summary}"])
    if proof:
        proof_bits = ", ".join(f"{k}={v}" for k, v in sorted(proof.items()))
        lines.append(f"Verified prior state: {proof_bits}")
    if taste:
        lines.extend(["", f"User taste: {taste}"])
    lines.extend([
        "",
        "Operating contract: route edits via `crsi-run`, sync docs/UI, push branch, verify CI green, "
        "merge to `main`, and end with Proof Block + Verify Guide + next Handoff Prompt.",
    ])
    return "\n".join(lines).rstrip() + "\n"
