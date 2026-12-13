"""Snapshot state, backup/staging, target restoration, and lock-guarded recovery.

Canonical Plan 9 Phase 9.3 subsystem extracted from ``crsi_kit.loop_runner``.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
from typing import Any, Callable

from crsi_kit.events import emit_event
from crsi_kit.session_lock import with_project_session_lock
from crsi_kit.sim_store import atomic_copy_file

STATE_FILENAME = ".crsi_state.json"
BACKUP_DIRNAME = ".crsi_backups"


def _ensure_within_root(root: Path, candidate: Path, label: str = "Path") -> Path:
    """Resolve candidate and enforce that it stays strictly inside root."""
    root_real = root.resolve(strict=False)
    cand_real = candidate.resolve(strict=False)
    try:
        rel = cand_real.relative_to(root_real)
    except ValueError as exc:
        raise ValueError(f"{label} escapes allowed directory '{root_real}': {candidate}") from exc
    if str(rel) in ("", "."):
        raise ValueError(f"{label} cannot be the root directory itself: {candidate}")
    return cand_real


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _relative_display(project_root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(project_root.resolve()).as_posix()
    except ValueError:
        return str(path)


def _ensure_storage_dir_safe(project_root: Path, dirname: str, label: str) -> Path:
    """Validate that an internal storage directory (.crsi_backups / .crsi_worktrees) is not a symlink escaping root."""
    root_real = project_root.resolve()
    raw = root_real / dirname
    if raw.is_symlink():
        raise ValueError(f"Refusing to use symlinked {label}: {raw}")
    if raw.exists() and not raw.is_dir():
        raise ValueError(f"{label} path must be a directory, not a file: {raw}")
    return _ensure_within_root(root_real, raw, label)


def _cleanup_unexpected_created_files(project_root: Path, created_rels: list[str]) -> list[str]:
    """Safely delete newly created non-target regular files strictly inside project_root."""
    root_real = project_root.resolve()
    cleaned: list[str] = []
    for rel in created_rels:
        raw = root_real / rel
        if raw.is_symlink() or not raw.is_file():
            continue
        try:
            confined = _ensure_within_root(root_real, raw, "Unexpected created file")
            confined.unlink(missing_ok=True)
            cleaned.append(rel)
        except (ValueError, OSError):
            continue
    return sorted(cleaned)


def _build_recovery_summary(
    restored_targets: list[str],
    unexpected_changes: dict[str, list[str]],
    *,
    reverted: bool,
    cleaned_created: list[str] | None = None,
) -> dict[str, Any]:
    """Build explicit recovery report distinguishing restored targets from unrestored non-target side effects."""
    cleaned_set = set(cleaned_created or [])
    files_restored = sorted(restored_targets) if reverted else []
    files_not_restored = (
        sorted(set(unexpected_changes.get("modified", []) + unexpected_changes.get("deleted", [])))
        if reverted
        else []
    )
    remaining_created = sorted(
        rel for rel in unexpected_changes.get("created", []) if rel not in cleaned_set
    )
    manual_required = bool(reverted and (files_not_restored or remaining_created))
    return {
        "files_restored": files_restored,
        "files_not_restored": files_not_restored,
        "unexpected_created_files": remaining_created,
        "cleaned_created_files": sorted(cleaned_set),
        "manual_recovery_required": manual_required,
    }


def _load_snapshot_state_raw(project_root: Path) -> dict[str, Any]:
    """Parse and validate basic schema of .crsi_state.json without controller verification."""
    state_file = project_root.resolve() / STATE_FILENAME
    if not state_file.exists():
        raise FileNotFoundError(
            f"No active snapshot found ({state_file}). Run 'snapshot' before 'evaluate'."
        )
    try:
        state = json.loads(state_file.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Malformed snapshot state in {state_file}: {exc}") from exc

    if not isinstance(state, dict):
        raise ValueError(f"Invalid snapshot state in {state_file}: expected JSON object")
    eval_cmd = state.get("eval_cmd")
    backups = state.get("backups")
    baseline = state.get("baseline_score")
    if not isinstance(eval_cmd, str) or not eval_cmd.strip():
        raise ValueError(f"Invalid snapshot state in {state_file}: missing 'eval_cmd'")
    if not isinstance(backups, dict) or not backups or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in backups.items()
    ):
        raise ValueError(f"Invalid snapshot state in {state_file}: invalid 'backups' map")
    if isinstance(baseline, bool) or not isinstance(baseline, (int, float)):
        raise ValueError(f"Invalid snapshot state in {state_file}: invalid 'baseline_score'")
    return state


def _load_snapshot_state(
    project_root: Path,
    *,
    controller_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Load .crsi_state.json and verify it against the authoritative out-of-workspace controller record."""
    from crsi_kit.controller_store import (
        StateTamperedError,
        has_active_controller_session,
        has_initializing_controller_session,
        verify_snapshot_controller_session,
    )

    root_real = project_root.resolve()
    state_file = root_real / STATE_FILENAME
    if has_initializing_controller_session(root_real, controller_dir=controller_dir):
        raise StateTamperedError(
            "An interrupted baseline initialization exists in the authoritative controller store "
            "(snapshot_initializing.json). Use `crsi-run abort --from-controller` to restore pre-eval targets safely "
            "before evaluating."
        )
    if not state_file.exists():
        if has_active_controller_session(root_real, "snapshot", controller_dir=controller_dir):
            raise StateTamperedError(
                f"Workspace snapshot state ({state_file}) was deleted while an authoritative controller session is active. "
                "Use `crsi-run abort --from-controller` to restore target files safely."
            )
        raise FileNotFoundError(
            f"No active snapshot found ({state_file}). Run 'snapshot' before 'evaluate'."
        )
    raw = _load_snapshot_state_raw(root_real)
    return verify_snapshot_controller_session(root_real, raw, controller_dir=controller_dir)


def _stage_target_backups(
    project_root: Path,
    targets: list[Path],
    stage_dir: Path,
) -> tuple[dict[str, Path], dict[str, str]]:
    """Copy declared targets into an isolated staging dir before baseline eval and record SHA-256 hashes."""
    staged_sources: dict[str, Path] = {}
    pre_eval_hashes: dict[str, str] = {}
    for idx, target in enumerate(targets):
        rel = _relative_display(project_root, target)
        staged_file = stage_dir / f"{idx}_{target.name}"
        shutil.copy2(target, staged_file)
        staged_sources[rel] = staged_file
        pre_eval_hashes[rel] = _sha256_file(staged_file)
    return staged_sources, pre_eval_hashes


def _find_mutated_targets(
    project_root: Path,
    targets: list[Path],
    expected_hashes: dict[str, str],
) -> list[str]:
    """Return declared target relative paths modified, deleted, or turned into symlinks/reparse points."""
    from crsi_kit.controller_store import _is_link_or_reparse

    root_real = project_root.resolve()
    mutated: list[str] = []
    for target in targets:
        rel = _relative_display(root_real, target)
        raw_path = root_real / rel
        if _is_link_or_reparse(raw_path) or not raw_path.is_file():
            mutated.append(rel)
            continue
        try:
            if _sha256_file(raw_path) != expected_hashes[rel]:
                mutated.append(rel)
        except OSError:
            mutated.append(rel)
    return mutated


def _restore_targets_from_stage(
    project_root: Path,
    staged_sources: dict[str, Path],
    expected_hashes: dict[str, str],
    *,
    copy_file_fn: Callable[..., Any] | None = None,
) -> list[str]:
    """Restore any declared targets modified or deleted during baseline evaluation from pre-eval staged copies."""
    from crsi_kit.controller_store import _is_link_or_reparse

    root_real = project_root.resolve()
    copier = copy_file_fn or atomic_copy_file
    restored: list[str] = []
    for rel, staged_src in staged_sources.items():
        raw_dest = root_real / rel
        dest = _ensure_within_root(root_real, raw_dest, "Restore destination")
        needs_restore = False
        if _is_link_or_reparse(raw_dest):
            needs_restore = True
            try:
                raw_dest.unlink()
            except OSError:
                raw_dest.rmdir()
        elif not dest.is_file():
            needs_restore = True
        else:
            try:
                if _sha256_file(dest) != expected_hashes[rel]:
                    needs_restore = True
            except OSError:
                needs_restore = True
        if needs_restore:
            dest.parent.mkdir(parents=True, exist_ok=True)
            copier(staged_src, dest, copy_fn=shutil.copy2)
            restored.append(rel)
    return restored


def _backup_targets(
    project_root: Path,
    targets: list[Path],
    *,
    staged_sources: dict[str, Path] | None = None,
) -> dict[str, str]:
    backup_root = _ensure_storage_dir_safe(project_root, BACKUP_DIRNAME, "Backup directory")
    if backup_root.exists():
        shutil.rmtree(backup_root)
    backup_root.mkdir(parents=True, exist_ok=True)

    mapping: dict[str, str] = {}
    for idx, target in enumerate(targets):
        rel = _relative_display(project_root, target)
        src_file = staged_sources[rel] if staged_sources is not None and rel in staged_sources else target
        backup_file = backup_root / f"{idx}_{target.name}"
        shutil.copy2(src_file, backup_file)
        mapping[rel] = str(backup_file)
    return mapping


def _validate_backup_map(
    project_root: Path,
    backup_map: dict[str, str],
) -> list[tuple[str, Path, Path]]:
    """Pre-validate every backup source and restore destination before reading or writing."""
    root_real = project_root.resolve()
    backup_root = _ensure_storage_dir_safe(root_real, BACKUP_DIRNAME, "Backup directory")
    validated: list[tuple[str, Path, Path]] = []

    for rel_path, backup_file in backup_map.items():
        if not rel_path or Path(rel_path).is_absolute():
            raise ValueError(f"Invalid restore target path in snapshot state: {rel_path!r}")
        raw_dest = root_real / rel_path
        if raw_dest.is_symlink():
            raise ValueError(f"Refusing to restore over symlink destination: {rel_path}")
        dest = _ensure_within_root(root_real, raw_dest, "Restore destination")

        raw_src = Path(backup_file)
        if raw_src.is_symlink():
            raise ValueError(f"Refusing to restore from symlink backup: {backup_file}")
        src = _ensure_within_root(backup_root, raw_src, "Backup source")
        if not src.is_file():
            raise FileNotFoundError(f"Snapshot backup file missing: {src}")
        validated.append((rel_path, src, dest))
    return validated


def _restore_targets(
    project_root: Path,
    backup_map: dict[str, str],
    *,
    copy_file_fn: Callable[..., Any] | None = None,
) -> list[str]:
    validated = _validate_backup_map(project_root, backup_map)
    copier = copy_file_fn or atomic_copy_file
    restored: list[str] = []
    for rel_path, src, dest in validated:
        dest.parent.mkdir(parents=True, exist_ok=True)
        copier(src, dest, copy_fn=shutil.copy2)
        restored.append(rel_path)
    return restored


def _planned_backup_map(project_root: Path, targets: list[Path]) -> dict[str, str]:
    """Compute and validate deterministic workspace backup paths before committing controller state."""
    backup_root = _ensure_storage_dir_safe(project_root, BACKUP_DIRNAME, "Backup directory")
    return {
        _relative_display(project_root, target): str(backup_root / f"{idx}_{target.name}")
        for idx, target in enumerate(targets)
    }


def _cleanup_snapshot(
    project_root: Path,
    *,
    controller_dir: str | Path | None = None,
) -> None:
    from crsi_kit.controller_store import _is_link_or_reparse, clear_snapshot_controller_session

    state_file = project_root / STATE_FILENAME
    backup_root = project_root / BACKUP_DIRNAME
    if state_file.exists() and not _is_link_or_reparse(state_file):
        state_file.unlink(missing_ok=True)
    if backup_root.exists() and not _is_link_or_reparse(backup_root):
        shutil.rmtree(backup_root, ignore_errors=True)
    clear_snapshot_controller_session(project_root.resolve(), controller_dir=controller_dir)


@with_project_session_lock("abort_snapshot")
def abort_snapshot(
    project_dir: str | Path,
    *,
    controller_dir: str | Path | None = None,
    from_controller: bool = False,
) -> dict[str, Any]:
    """Restore backed-up target files and clear the active snapshot."""
    from crsi_kit.controller_store import (
        clear_initializing_controller_session,
        has_active_controller_session,
        has_initializing_controller_session,
        restore_initializing_snapshot_from_controller,
        restore_snapshot_from_controller,
    )

    root = Path(project_dir).resolve()
    state_file = root / STATE_FILENAME
    has_ctrl = has_active_controller_session(root, "snapshot", controller_dir=controller_dir)
    has_init = has_initializing_controller_session(root, controller_dir=controller_dir)
    if from_controller:
        if has_init:
            # Layered recovery (Option A): recover interrupted baseline targets first and clear
            # snapshot_initializing.json while preserving any intact prior snapshot.json.
            restored = restore_initializing_snapshot_from_controller(root, controller_dir=controller_dir)
            clear_initializing_controller_session(root, controller_dir=controller_dir)
            prior_preserved = has_active_controller_session(root, "snapshot", controller_dir=controller_dir)
            emit_event(
                root,
                "decision",
                "aborted",
                f"Recovered and restored {len(restored)} file(s) from interrupted baseline controller backups",
                status="aborted",
                data={
                    "restored": restored,
                    "from_controller": True,
                    "recovered_interrupted_baseline": True,
                    "prior_snapshot_preserved": prior_preserved,
                },
            )
            return {
                "aborted": True,
                "restored": restored,
                "from_controller": True,
                "recovered_interrupted_baseline": True,
                "prior_snapshot_preserved": prior_preserved,
            }
        if not state_file.exists() and not has_ctrl:
            return {
                "aborted": False,
                "restored": [],
                "from_controller": True,
                "message": "No active snapshot to abort.",
            }
        restored = restore_snapshot_from_controller(root, controller_dir=controller_dir)
        _cleanup_snapshot(root, controller_dir=controller_dir)
        emit_event(
            root,
            "decision",
            "aborted",
            f"Recovered and restored {len(restored)} file(s) from authoritative controller backups",
            status="aborted",
            data={"restored": restored, "from_controller": True},
        )
        return {"aborted": True, "restored": restored, "from_controller": True}

    if has_init:
        raise RuntimeError(
            "An interrupted baseline initialization exists in the controller store; "
            "run 'crsi-run abort --from-controller' to restore pre-eval target files safely."
        )
    if not state_file.exists() and not has_ctrl:
        return {"aborted": False, "restored": [], "message": "No active snapshot to abort."}
    state = _load_snapshot_state(root, controller_dir=controller_dir)
    restored = _restore_targets(root, state["backups"])
    _cleanup_snapshot(root, controller_dir=controller_dir)
    emit_event(
        root,
        "decision",
        "aborted",
        f"Aborted pending snapshot and restored {len(restored)} file(s)",
        status="aborted",
        data={"restored": restored},
    )
    return {"aborted": True, "restored": restored}


__all__ = [
    "BACKUP_DIRNAME",
    "STATE_FILENAME",
    "_backup_targets",
    "_build_recovery_summary",
    "_cleanup_snapshot",
    "_cleanup_unexpected_created_files",
    "_ensure_storage_dir_safe",
    "_ensure_within_root",
    "_find_mutated_targets",
    "_load_snapshot_state",
    "_load_snapshot_state_raw",
    "_planned_backup_map",
    "_relative_display",
    "_restore_targets",
    "_restore_targets_from_stage",
    "_sha256_file",
    "_stage_target_backups",
    "_validate_backup_map",
    "abort_snapshot",
]
