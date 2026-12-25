"""Zero-loss, backup-first project upgrade engine for crsi-kit (`crsi-sim upgrade`).

Safely upgrades any existing project from older crsi-kit versions (v0.5 / v0.6 / v0.7 / v0.8 -> latest)
while strictly preserving 100% of canonical memory:
- `sim_ledger.json` & `SIM_LEDGER.md` (including legacy `.crsi_local/sim_ledger.json` rescue)
- `AGENTS.md` promoted `<!-- CRSI-LEARNED-RULES:START -->` blocks & custom user rules
- Custom `eval_suite/eval.py` checks (never overwritten)
- Future `crsi_rules.jsonl` & user-home `$CRSI_HOME/.crsi/` files (`lessons.jsonl`, `profiles.json`,
  `device.json`, `environment.md`, `gists.jsonl`, `global_rules.jsonl`)

Disposable local caches (`.crsi_index.sqlite`, `.crsi_eval_cache.json`) are rebuilt cleanly.
"""

from __future__ import annotations

from datetime import datetime
import hashlib
import json
from pathlib import Path
import secrets
import shutil
from typing import Any

from crsi_kit import __version__ as CRSI_VERSION
from crsi_kit.eval_cache import clear_eval_cache
from crsi_kit.events import emit_event
from crsi_kit.git_isolation import get_worktree_status
from crsi_kit.init_project import (
    MANAGED_END,
    MANAGED_START,
    _ensure_gitignore,
    _find_managed_span,
    _render_start_prompt,
    refresh_managed_rules,
)
from crsi_kit.loop_runner import get_snapshot_status
from crsi_kit.memory_index import sync_index
from crsi_kit.sim_store import (
    LEARNED_RULES_END,
    LEARNED_RULES_START,
    SCHEMA_VERSION,
    atomic_write_text,
    load_ledger,
    merge_ledgers,
    migrate_ledger,
    resolve_home_dir,
)

UPGRADE_BACKUP_DIR_REL = Path(".crsi_local") / "upgrade_backups"
LEGACY_LEDGER_REL = Path(".crsi_local") / "sim_ledger.json"

CANONICAL_PROJECT_FILES = (
    "sim_ledger.json",
    "SIM_LEDGER.md",
    "AGENTS.md",
    "START_PROMPT.md",
    "crsi_rules.jsonl",
    "docs/plans/ACTIVE_PLAN.json",
    ".gitignore",
    ".github/copilot-instructions.md",
    ".agents/rules/crsi-sim.md",
    ".cursor/rules/crsi-sim.mdc",
)

CANONICAL_HOME_FILES = (
    "lessons.jsonl",
    "profiles.json",
    "device.json",
    "environment.md",
    "gists.jsonl",
    "global_rules.jsonl",
)


def _sha256_file(path: Path) -> str | None:
    if not path.is_file():
        return None
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _extract_learned_rules_block(agents_path: Path) -> str | None:
    if not agents_path.is_file():
        return None
    text = agents_path.read_text(encoding="utf-8", errors="replace")
    s_idx = text.find(LEARNED_RULES_START)
    if s_idx == -1:
        return None
    e_idx = text.find(LEARNED_RULES_END, s_idx + len(LEARNED_RULES_START))
    if e_idx == -1:
        return None
    return text[s_idx : e_idx + len(LEARNED_RULES_END)]


def _count_jsonl_records(path: Path) -> int:
    if not path.is_file():
        return 0
    count = 0
    try:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.strip():
                count += 1
    except OSError:
        return 0
    return count


def _inspect_home_memory(home: Path) -> dict[str, Any]:
    crsi_dir = home / ".crsi"
    info: dict[str, Any] = {
        "home_crsi_dir": str(crsi_dir),
        "lessons_count": _count_jsonl_records(crsi_dir / "lessons.jsonl"),
        "gists_count": _count_jsonl_records(crsi_dir / "gists.jsonl"),
        "global_rules_count": _count_jsonl_records(crsi_dir / "global_rules.jsonl"),
        "profiles_exists": (crsi_dir / "profiles.json").is_file(),
        "device_exists": (crsi_dir / "device.json").is_file(),
        "environment_notes_exists": (crsi_dir / "environment.md").is_file(),
    }
    return info


def _refresh_start_prompt(root: Path, template_res: dict[str, Any], *, ledger_name: str, dry_run: bool) -> None:
    """Safely upgrade a CRSI-generated or managed START_PROMPT.md while preserving custom prompts."""
    sp_path = root / "START_PROMPT.md"
    if not sp_path.is_file():
        return
    existing = sp_path.read_text(encoding="utf-8", errors="replace")
    proj_name = root.name
    lp = root / ledger_name
    if lp.is_file():
        try:
            proj_name = str(json.loads(lp.read_text(encoding="utf-8")).get("project") or root.name)
        except (OSError, json.JSONDecodeError, AttributeError):
            pass
    stacks = list(template_res.get("detected_stacks") or [])
    eval_cmd = str(template_res.get("recommended_eval_cmd") or "python eval_suite/eval.py")
    rendered = _render_start_prompt(proj_name, stacks, eval_cmd)
    span = _find_managed_span(existing)
    if span is not None:
        s_i, e_a, s_m, e_m = span
        e_a += 1 if (e_a < len(existing) and existing[e_a] == "\n") else 0
        inner = rendered.removeprefix(f"{MANAGED_START}\n").removesuffix(f"\n{MANAGED_END}\n").strip()
        candidate = existing[:s_i] + f"{s_m}\n{inner}\n{e_m}\n" + existing[e_a:]
    elif existing.lstrip().startswith("# Plan-First Start Prompts — ") and "## 0. New Chat / Model-Switch Orientation Ritual" in existing:
        candidate = rendered
    else:
        template_res["actions"]["start_prompt"] = "preserved_unmanaged"
        return
    if candidate == existing:
        template_res["actions"]["start_prompt"] = "unchanged"
        return
    if not dry_run:
        sp_path.write_text(candidate, encoding="utf-8")
    template_res["actions"]["start_prompt"] = "would_update" if dry_run else "updated"


def _create_upgrade_backup(
    root: Path,
    home: Path,
    *,
    ledger_name: str,
) -> tuple[Path, dict[str, str]]:
    ts = datetime.now().astimezone().strftime("%Y%m%d_%H%M%S")
    backup_dir = root / UPGRADE_BACKUP_DIR_REL / f"upgrade_{ts}_{secrets.token_hex(3)}"
    project_dst = backup_dir / "project"
    home_dst = backup_dir / "home_crsi"
    project_dst.mkdir(parents=True, exist_ok=True)

    manifest: dict[str, str] = {}
    project_rel_files = list(CANONICAL_PROJECT_FILES)
    if ledger_name not in project_rel_files:
        project_rel_files.append(ledger_name)
    project_rel_files.append(LEGACY_LEDGER_REL.as_posix())

    for rel in project_rel_files:
        src = root / rel
        if src.is_file() and not src.is_symlink():
            dst = project_dst / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            digest = _sha256_file(dst)
            if digest:
                manifest[f"project/{rel}"] = digest

    crsi_home = home / ".crsi"
    for fname in CANONICAL_HOME_FILES:
        src = crsi_home / fname
        try:
            if src.is_file() and not src.is_symlink():
                home_dst.mkdir(parents=True, exist_ok=True)
                dst = home_dst / fname
                shutil.copy2(src, dst)
                digest = _sha256_file(dst)
                if digest:
                    manifest[f"home_crsi/{fname}"] = digest
        except (OSError, PermissionError):
            continue

    manifest_payload = {
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "crsi_version": CRSI_VERSION,
        "files": manifest,
    }
    atomic_write_text(
        backup_dir / "backup_manifest.json",
        json.dumps(manifest_payload, indent=2, ensure_ascii=False) + "\n",
    )
    return backup_dir, manifest


def upgrade_project(
    project_dir: str | Path = ".",
    *,
    ledger_name: str = "sim_ledger.json",
    refresh_templates: bool = False,
    dry_run: bool = False,
    home_dir: str | Path | None = None,
    controller_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Safely upgrade a project's CRSI + SIM memory and caches with zero data loss.

    Raises RuntimeError if a snapshot, interrupted baseline, or worktree session is pending.
    """
    root = Path(project_dir).resolve()
    home = resolve_home_dir(home_dir)
    ledger_path = root / ledger_name
    legacy_path = root / LEGACY_LEDGER_REL
    agents_path = root / "AGENTS.md"
    eval_path = root / "eval_suite" / "eval.py"

    # 1. Fail-closed pre-flight check for active or interrupted sessions
    snap = get_snapshot_status(root, controller_dir=controller_dir)
    if snap.get("active") or snap.get("corrupt") or snap.get("interrupted_baseline"):
        raise RuntimeError(
            "Cannot upgrade while a CRSI snapshot or interrupted baseline is pending. "
            "Finish with `crsi-run evaluate ...` or recover with `crsi-run abort --from-controller` first."
        )
    wt = get_worktree_status(root, controller_dir=controller_dir)
    if wt.get("active") or wt.get("corrupt"):
        raise RuntimeError(
            "Cannot upgrade while a CRSI worktree session is active. "
            "Finish with `crsi-run worktree evaluate ...` or discard with `crsi-run worktree abort` first."
        )

    # 2. Inventory canonical memory before any changes
    from_schema: str | None = None
    existing_ids: set[str] = set()
    entries_before = 0
    if ledger_path.exists():
        before_data = load_ledger(ledger_path)
        from_schema = str(before_data.get("schema_version") or "1.0")
        before_entries = before_data.get("entries") or []
        entries_before = len(before_entries)
        existing_ids = {str(e.get("id") or "").strip() for e in before_entries if str(e.get("id") or "").strip()}

    has_legacy = (
        ledger_name == "sim_ledger.json"
        and legacy_path.is_file()
        and legacy_path.resolve() != ledger_path.resolve()
    )
    legacy_entries_count = 0
    legacy_ids: set[str] = set()
    if has_legacy:
        legacy_data = load_ledger(legacy_path)
        legacy_entries = legacy_data.get("entries") or []
        legacy_entries_count = len(legacy_entries)
        legacy_ids = {str(e.get("id") or "").strip() for e in legacy_entries if str(e.get("id") or "").strip()}
        if from_schema is None:
            from_schema = str(legacy_data.get("schema_version") or "1.0")

    expected_ids = existing_ids | legacy_ids
    learned_rules_before = _extract_learned_rules_block(agents_path)
    eval_sha_before = _sha256_file(eval_path)
    rules_path = root / "crsi_rules.jsonl"
    rules_sha_before = _sha256_file(rules_path)
    rules_before = _count_jsonl_records(rules_path)
    home_memory_before = _inspect_home_memory(home)

    planned_actions: list[str] = []
    if has_legacy:
        planned_actions.append(
            f"Merge {legacy_entries_count} legacy entry(ies) from .crsi_local/sim_ledger.json into {ledger_name} and retire duplicate"
        )
    if ledger_path.exists() or has_legacy:
        if from_schema != SCHEMA_VERSION:
            planned_actions.append(f"Migrate {ledger_name} schema {from_schema} -> {SCHEMA_VERSION} (additive, preserving unknown fields)")
        else:
            planned_actions.append(f"Verify {ledger_name} (schema {SCHEMA_VERSION}) and refresh SIM_LEDGER.md")
    else:
        planned_actions.append(f"No {ledger_name} found yet; run `crsi-init .` to bootstrap this project")

    planned_actions.append("Ensure .gitignore includes all CRSI temporary/cache entries (additive)")
    if refresh_templates:
        planned_actions.append(
            "Refresh CRSI-managed protocol blocks in existing IDE rule files and START_PROMPT.md (preserving CRSI-LEARNED-RULES, user prose, and eval_suite/eval.py)"
        )
    else:
        planned_actions.append(
            f"IDE rule files and START_PROMPT.md left unchanged (pass --refresh-templates to update them to v{CRSI_VERSION})"
        )
    planned_actions.append("Clear disposable .crsi_eval_cache.json and rebuild disposable .crsi_index.sqlite cache")

    if dry_run:
        template_preview = refresh_managed_rules(root, dry_run=True) if refresh_templates else None
        if template_preview is not None:
            _refresh_start_prompt(root, template_preview, ledger_name=ledger_name, dry_run=True)
        return {
            "crsi_version": CRSI_VERSION,
            "project_root": str(root),
            "dry_run": True,
            "upgraded": False,
            "from_schema": from_schema,
            "to_schema": SCHEMA_VERSION if (ledger_path.exists() or has_legacy) else None,
            "entries_before": entries_before,
            "legacy_entries_detected": legacy_entries_count,
            "entries_after": entries_before,
            "legacy_merged": False,
            "learned_rules_present": learned_rules_before is not None,
            "learned_rules_preserved": True,
            "custom_eval_preserved": True,
            "rules_before": rules_before,
            "rules_after": rules_before,
            "rules_preserved": True,
            "home_gists_preserved": True,
            "home_memory": home_memory_before,
            "templates_refreshed": template_preview["actions"] if template_preview else {},
            "caches_rebuilt": False,
            "backup_dir": None,
            "planned_actions": planned_actions,
        }

    # 3. Create automatic timestamped backup before touching any canonical file
    backup_dir, backup_manifest = _create_upgrade_backup(root, home, ledger_name=ledger_name)

    legacy_merged = False
    legacy_added = 0
    migration_summary: dict[str, Any] | None = None
    template_result: dict[str, Any] | None = None

    try:
        # 4. Rescue legacy .crsi_local/sim_ledger.json if present
        if has_legacy:
            merge_res = merge_ledgers(ledger_path, legacy_path)
            legacy_merged = True
            legacy_added = int(merge_res.get("added", 0))
            # Verify all legacy IDs exist in canonical ledger before retiring duplicate
            post_merge = load_ledger(ledger_path)
            merged_ids = {
                str(e.get("id") or "").strip()
                for e in (post_merge.get("entries") or [])
                if str(e.get("id") or "").strip()
            }
            if not legacy_ids.issubset(merged_ids):
                raise RuntimeError("Legacy ledger merge verification failed; aborting and keeping legacy file intact.")
            legacy_path.unlink(missing_ok=True)

        # 5. Additive schema migration
        if ledger_path.exists():
            migration_summary = migrate_ledger(ledger_path)

        # 6. Verify zero-data-loss ledger invariant
        entries_after = 0
        to_schema: str | None = None
        if ledger_path.exists():
            after_data = load_ledger(ledger_path)
            to_schema = str(after_data.get("schema_version") or SCHEMA_VERSION)
            after_entries = after_data.get("entries") or []
            entries_after = len(after_entries)
            after_ids = {
                str(e.get("id") or "").strip()
                for e in after_entries
                if str(e.get("id") or "").strip()
            }
            if entries_after < max(entries_before, len(expected_ids)) or not expected_ids.issubset(after_ids):
                raise RuntimeError(
                    f"Upgrade integrity check failed: expected at least {len(expected_ids)} entries, found {entries_after}."
                )

        # 7. Additive .gitignore + optional safe template refresh
        if refresh_templates:
            template_result = refresh_managed_rules(root, dry_run=False)
            _refresh_start_prompt(root, template_result, ledger_name=ledger_name, dry_run=False)
        else:
            _ensure_gitignore(root)

        # 8. Verify Learned Rules, custom eval_suite/eval.py & crsi_rules.jsonl byte-for-byte preservation
        learned_rules_after = _extract_learned_rules_block(agents_path)
        if learned_rules_before is not None and learned_rules_after != learned_rules_before:
            raise RuntimeError("Upgrade integrity check failed: CRSI-LEARNED-RULES block in AGENTS.md changed unexpectedly.")
        eval_sha_after = _sha256_file(eval_path)
        if eval_sha_before is not None and eval_sha_after != eval_sha_before:
            raise RuntimeError("Upgrade integrity check failed: custom eval_suite/eval.py changed unexpectedly.")
        rules_sha_after = _sha256_file(rules_path)
        if rules_sha_before is not None and rules_sha_after != rules_sha_before:
            raise RuntimeError("Upgrade integrity check failed: crsi_rules.jsonl changed unexpectedly.")

    except Exception:
        # Automatic fail-safe restore of canonical project files from backup_dir
        project_bak = backup_dir / "project"
        for rel in (ledger_name, "SIM_LEDGER.md", "AGENTS.md", "START_PROMPT.md", "crsi_rules.jsonl", LEGACY_LEDGER_REL.as_posix()):
            bak_file = project_bak / rel
            if bak_file.is_file():
                dst = root / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(bak_file, dst)
        raise

    # 9. Cleanly rebuild disposable caches
    cache_clear_res = clear_eval_cache(root)
    index_res = sync_index(
        root,
        ledger_name=ledger_name,
        include_global=True,
        home_dir=home,
        force=True,
    )

    home_memory_after = _inspect_home_memory(home)
    rules_after = _count_jsonl_records(rules_path)
    home_gists_preserved = (
        home_memory_after["gists_count"] >= home_memory_before["gists_count"]
        and home_memory_after["global_rules_count"] >= home_memory_before["global_rules_count"]
    )

    try:
        emit_event(
            root,
            "read_diary",
            "project_upgraded",
            f"Upgraded CRSI project safely to v{CRSI_VERSION} (entries={entries_after}, backup={backup_dir.name})",
            status="ok",
            data={
                "crsi_version": CRSI_VERSION,
                "from_schema": from_schema,
                "to_schema": to_schema,
                "entries_before": entries_before,
                "entries_after": entries_after,
                "legacy_merged": legacy_merged,
                "refresh_templates": bool(refresh_templates),
            },
        )
    except OSError:
        pass

    return {
        "crsi_version": CRSI_VERSION,
        "project_root": str(root),
        "dry_run": False,
        "upgraded": True,
        "from_schema": from_schema,
        "to_schema": to_schema,
        "entries_before": entries_before,
        "entries_after": entries_after,
        "upgraded_entries": int((migration_summary or {}).get("upgraded_entries", 0)),
        "legacy_merged": legacy_merged,
        "legacy_entries_added": legacy_added,
        "learned_rules_present": learned_rules_before is not None,
        "learned_rules_preserved": True,
        "custom_eval_preserved": True,
        "rules_before": rules_before,
        "rules_after": rules_after,
        "rules_preserved": rules_after >= rules_before,
        "home_gists_preserved": home_gists_preserved,
        "home_memory": home_memory_after,
        "templates_refreshed": template_result["actions"] if template_result else {},
        "eval_cache_cleared": bool(cache_clear_res.get("cleared")),
        "index_rebuilt": bool(index_res.get("rebuilt") or index_res.get("engine") == "python_bm25"),
        "index_engine": index_res.get("engine"),
        "index_schema_version": index_res.get("schema_version"),
        "index_counts": index_res.get("counts"),
        "caches_rebuilt": True,
        "backup_dir": str(backup_dir),
        "backed_up_files": sorted(backup_manifest.keys()),
        "actions": planned_actions,
    }
