"""Out-of-workspace HMAC-authenticated controller session store for CRSI safety state.

Prevents a workspace-scoped coding agent from weakening `.crsi_state.json`,
`.crsi_worktree_state.json`, or `.crsi_backups/` mid-cycle (e.g. clearing
`evaluator_hashes`, lowering `baseline_score`, swapping `eval_cmd`, or deleting
the workspace state file).

Trust boundary model:
- Default location: `~/.crsi/sessions/<repo_hash>/` (or `$CRSI_CONTROLLER_DIR` / `--controller-dir`).
- Stops accidental or workspace-confined agent edits and poisoned `.crsi_backups/`.
- When supervising an untrusted shell agent, run the controller with `--controller-dir`
  pointing to a supervisor directory outside the agent's writable OS account/mount.
"""

from __future__ import annotations

from contextlib import suppress
from datetime import datetime
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import shutil
import stat
from typing import Any

from crsi_kit.sim_store import CRSI_HOME_ENV_VAR, atomic_copy_file, atomic_write_text, file_lock, resolve_home_dir
from crsi_kit.worktree_sessions import (
    list_controller_worktree_names,
    normalize_worktree_session_name,
    worktree_record_filename,
)

CONTROLLER_ENV_VAR = "CRSI_CONTROLLER_DIR"
KEY_FILENAME = "controller.key"
SESSIONS_DIRNAME = "sessions"
SNAPSHOT_INIT_FILENAME = "snapshot_initializing.json"
INIT_BACKUP_PREFIX = "backups_init_"


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


class StateTamperedError(ValueError):
    """Raised when workspace session state or backups diverge from the authoritative controller record."""


def _is_link_or_reparse(path: Path) -> bool:
    try:
        if path.is_symlink():
            return True
    except OSError:
        return True
    is_junction = getattr(path, "is_junction", None)
    if callable(is_junction):
        try:
            if is_junction():
                return True
        except OSError:
            return True
    if os.name == "nt":
        try:
            st = os.lstat(path)
            if int(getattr(st, "st_file_attributes", 0)) & int(getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)):
                return True
        except FileNotFoundError:
            return False
        except OSError:
            return True
    return False


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _canonical_bytes(payload: Any) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def canonical_state_sha256(state: dict[str, Any]) -> str:
    """Deterministic SHA-256 over a JSON-serializable state dictionary."""
    return hashlib.sha256(_canonical_bytes(state)).hexdigest()


def resolve_controller_dir(controller_dir: str | Path | None = None) -> Path:
    """Resolve the out-of-workspace controller root (`--controller-dir` > `$CRSI_CONTROLLER_DIR` > `$CRSI_HOME/.crsi` > `~/.crsi`)."""
    explicit = controller_dir or os.environ.get(CONTROLLER_ENV_VAR)
    if explicit and str(explicit).strip():
        raw = Path(str(explicit).strip())
    else:
        env_home = os.environ.get(CRSI_HOME_ENV_VAR, "").strip()
        if env_home:
            raw_home = Path(env_home).expanduser()
            if _is_link_or_reparse(raw_home):
                raise StateTamperedError(f"Refusing to use symlink/junction CRSI_HOME directory: {raw_home}")
            raw = raw_home / ".crsi"
        else:
            raw = resolve_home_dir() / ".crsi"
    if _is_link_or_reparse(raw):
        raise StateTamperedError(f"Refusing to use symlink/junction controller directory: {raw}")
    resolved = raw.resolve(strict=False)
    if resolved.exists() and not resolved.is_dir():
        raise StateTamperedError(f"Controller path must be a directory, not a file: {resolved}")
    return resolved


def _prune_deleted_repo_sessions(ctrl_root: Path) -> None:
    """Best-effort cleanup of controller records whose target repo directory was deleted (e.g. TemporaryDirectory)."""
    sessions_root = ctrl_root / SESSIONS_DIRNAME
    if not sessions_root.is_dir() or _is_link_or_reparse(sessions_root):
        return
    try:
        children = list(sessions_root.iterdir())
    except OSError:
        return
    for sdir in children[:64]:
        if _is_link_or_reparse(sdir) or not sdir.is_dir():
            continue
        checked = False
        alive = False
        for fname in ("snapshot.json", SNAPSHOT_INIT_FILENAME, "worktree.json"):
            fpath = sdir / fname
            if not fpath.is_file() or _is_link_or_reparse(fpath):
                continue
            checked = True
            try:
                env = json.loads(fpath.read_text(encoding="utf-8"))
                repo_str = ((env.get("body") or {}).get("repo_root")) if isinstance(env, dict) else None
                if isinstance(repo_str, str) and Path(repo_str).exists():
                    alive = True
                    break
            except (OSError, json.JSONDecodeError):
                alive = True
                break
        if checked and not alive:
            shutil.rmtree(sdir, ignore_errors=True)


def _repo_session_dir(
    project_root: Path,
    *,
    controller_dir: str | Path | None = None,
) -> Path:
    ctrl_root = resolve_controller_dir(controller_dir)
    norm_repo = os.path.normcase(str(project_root.resolve()))
    repo_hash = hashlib.sha256(norm_repo.encode("utf-8")).hexdigest()[:24]
    return ctrl_root / SESSIONS_DIRNAME / repo_hash


def _load_or_create_hmac_key(ctrl_root: Path) -> bytes:
    ctrl_root.mkdir(parents=True, exist_ok=True)
    key_path = ctrl_root / KEY_FILENAME
    if _is_link_or_reparse(key_path):
        raise StateTamperedError(f"Refusing to read symlinked controller key: {key_path}")
    if key_path.is_file() and len(raw := key_path.read_text(encoding="ascii", errors="strict").strip()) >= 64:
        return bytes.fromhex(raw)
    with file_lock(ctrl_root / ".controller_key.lock"):
        if key_path.is_file() and len(raw := key_path.read_text(encoding="ascii", errors="strict").strip()) >= 64:
            return bytes.fromhex(raw)
        new_hex = secrets.token_hex(32)
        atomic_write_text(key_path, new_hex + "\n", encoding="ascii")
        if os.name != "nt":
            with suppress(OSError):
                os.chmod(key_path, 0o600)
        return bytes.fromhex(new_hex)


def _sign_envelope(body: dict[str, Any], key: bytes) -> str:
    return hmac.new(key, _canonical_bytes(body), hashlib.sha256).hexdigest()


def has_active_controller_session(
    project_root: Path, kind: str, *, controller_dir: str | Path | None = None, session_name: str | None = None
) -> bool:
    """Return True if an authoritative controller record exists for `project_root` (`snapshot` or `worktree`)."""
    if kind not in ("snapshot", "worktree"):
        raise ValueError(f"Unknown session kind: {kind}")
    sdir = _repo_session_dir(project_root, controller_dir=controller_dir)
    rec = sdir / (worktree_record_filename(session_name) if kind == "worktree" else f"{kind}.json")
    return rec.is_file() and not _is_link_or_reparse(rec)


def _load_verified_envelope(
    project_root: Path, kind: str, *, controller_dir: str | Path | None = None, session_name: str | None = None
) -> dict[str, Any]:
    ctrl_root = resolve_controller_dir(controller_dir)
    sdir = _repo_session_dir(project_root, controller_dir=controller_dir)
    rec_path = sdir / (worktree_record_filename(session_name) if kind == "worktree" else f"{kind}.json")
    if _is_link_or_reparse(rec_path) or not rec_path.is_file():
        raise StateTamperedError(
            f"Workspace {kind} state has no matching authoritative controller session in {ctrl_root} "
            "(forged or unauthorized state file)."
        )
    key_path = ctrl_root / KEY_FILENAME
    if _is_link_or_reparse(key_path) or not key_path.is_file():
        raise StateTamperedError(f"Controller HMAC key missing in {ctrl_root}; cannot verify {kind} session.")
    try:
        key = bytes.fromhex(key_path.read_text(encoding="ascii").strip())
        envelope = json.loads(rec_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        raise StateTamperedError(f"Corrupt controller {kind} session record ({rec_path}): {exc}") from exc

    if not isinstance(envelope, dict):
        raise StateTamperedError(f"Invalid controller {kind} record structure.")
    sig = envelope.get("hmac")
    body = envelope.get("body")
    if not isinstance(sig, str) or not isinstance(body, dict):
        raise StateTamperedError(f"Controller {kind} record missing body or HMAC signature.")
    if not hmac.compare_digest(sig, _sign_envelope(body, key)):
        raise StateTamperedError(f"Controller {kind} record failed HMAC verification (tampered controller record).")
    expected_repo = os.path.normcase(str(project_root.resolve()))
    actual_repo = os.path.normcase(str(Path(str(body.get("repo_root", ""))).resolve()))
    if actual_repo != expected_repo or body.get("kind") != kind:
        raise StateTamperedError(f"Controller {kind} record repository mismatch.")
    if kind == "worktree" and normalize_worktree_session_name(body.get("session_name")) != normalize_worktree_session_name(session_name):
        raise StateTamperedError("Controller worktree record session mismatch.")
    return body


def _collect_referenced_backup_dirs(sdir: Path) -> set[Path] | None:
    """Return resolved backup directories referenced by live controller records, or None if a record is unreadable."""
    referenced: set[Path] = set()
    for fname in ("snapshot.json", SNAPSHOT_INIT_FILENAME):
        rec = sdir / fname
        if not rec.exists() and not _is_link_or_reparse(rec):
            continue
        if _is_link_or_reparse(rec) or not rec.is_file():
            return None
        try:
            env = json.loads(rec.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        if not isinstance(env, dict):
            return None
        body = env.get("body")
        if not isinstance(body, dict):
            return None
        bdir_str = body.get("backup_dir")
        if isinstance(bdir_str, str) and bdir_str.strip():
            referenced.add(Path(bdir_str).resolve(strict=False))
        c_backups = body.get("controller_backups")
        if isinstance(c_backups, dict):
            for p_str in c_backups.values():
                if isinstance(p_str, str) and p_str.strip():
                    referenced.add(Path(p_str).parent.resolve(strict=False))
    return referenced


def _prune_snapshot_backup_dirs(
    sdir: Path,
    *,
    keep_dir: Path | None = None,
    keep_dirs: set[Path] | None = None,
    prefix_only: str | None = None,
) -> None:
    """Remove abandoned/unreferenced controller backup dirs inside `sdir` without touching live/kept dirs or links."""
    if not sdir.is_dir() or _is_link_or_reparse(sdir):
        return
    referenced = _collect_referenced_backup_dirs(sdir)
    if referenced is None:
        return
    protected: set[Path] = set(referenced)
    if keep_dir is not None:
        protected.add(keep_dir.resolve(strict=False))
    for extra in keep_dirs or set():
        protected.add(extra.resolve(strict=False))
    try:
        children = list(sdir.iterdir())
    except OSError:
        return
    for child in children:
        if _is_link_or_reparse(child) or not child.is_dir():
            continue
        if prefix_only is not None:
            if not child.name.startswith(prefix_only):
                continue
        elif child.name != "backups" and not child.name.startswith("backups_"):
            continue
        if child.resolve(strict=False) in protected:
            continue
        shutil.rmtree(child, ignore_errors=True)


def begin_snapshot_controller_init(
    project_root: Path,
    resolved_targets: list[Path],
    *,
    controller_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Persist HMAC-signed pre-eval durable target backups before executing any baseline evaluator.

    Uses a separate `snapshot_initializing.json` + `backups_init_<hex>/` staging slot so
    failed `replace=True` initializations never overwrite or corrupt an existing valid `snapshot.json`.
    """
    root_real = project_root.resolve()
    ctrl_root = resolve_controller_dir(controller_dir)
    _prune_deleted_repo_sessions(ctrl_root)
    key = _load_or_create_hmac_key(ctrl_root)
    sdir = _repo_session_dir(root_real, controller_dir=controller_dir)
    sdir.mkdir(parents=True, exist_ok=True)
    init_id = secrets.token_hex(6)
    bdir = sdir / f"{INIT_BACKUP_PREFIX}{init_id}"
    bdir.mkdir(parents=True, exist_ok=True)

    controller_backups: dict[str, str] = {}
    backup_hashes: dict[str, str] = {}
    created_at = _now_iso()
    pid = os.getpid()
    try:
        for idx, target in enumerate(resolved_targets):
            if _is_link_or_reparse(target) or not target.is_file():
                raise StateTamperedError(f"Refusing to copy missing or symlinked snapshot target: {target}")
            rel = target.resolve().relative_to(root_real).as_posix()
            c_bfile = bdir / f"{idx}_{target.name}"
            shutil.copy2(target, c_bfile)
            controller_backups[rel] = str(c_bfile)
            backup_hashes[rel] = _sha256_file(c_bfile)

        body = {
            "kind": "snapshot_initializing",
            "repo_root": str(root_real),
            "init_id": init_id,
            "pid": pid,
            "created_at": created_at,
            "backup_dir": str(bdir),
            "backup_hashes": backup_hashes,
            "controller_backups": controller_backups,
        }
        envelope = {"body": body, "hmac": _sign_envelope(body, key)}
        atomic_write_text(sdir / SNAPSHOT_INIT_FILENAME, json.dumps(envelope, indent=2) + "\n")
    except BaseException:
        if bdir.exists() and not _is_link_or_reparse(bdir):
            shutil.rmtree(bdir, ignore_errors=True)
        try:
            if sdir.is_dir() and not any(sdir.iterdir()):
                sdir.rmdir()
        except OSError:
            pass
        raise

    # Prune any abandoned backups_init_* dirs while keeping live snapshot.json and this init's bdir intact.
    _prune_snapshot_backup_dirs(sdir, keep_dir=bdir, prefix_only=INIT_BACKUP_PREFIX)
    return {
        "init_id": init_id,
        "pid": pid,
        "created_at": created_at,
        "backup_dir": str(bdir),
        "backup_hashes": dict(backup_hashes),
        "controller_backups": dict(controller_backups),
    }


def has_initializing_controller_session(
    project_root: Path,
    *,
    controller_dir: str | Path | None = None,
) -> bool:
    """Return True if an initializing (in-progress/interrupted baseline) controller record exists for `project_root`."""
    sdir = _repo_session_dir(project_root, controller_dir=controller_dir)
    rec = sdir / SNAPSHOT_INIT_FILENAME
    return rec.is_file() and not _is_link_or_reparse(rec)


def load_initializing_controller_session(
    project_root: Path,
    *,
    controller_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Load and HMAC-verify the `snapshot_initializing.json` controller record."""
    root_real = project_root.resolve()
    sdir = _repo_session_dir(root_real, controller_dir=controller_dir)
    body = _load_verified_envelope(root_real, "snapshot_initializing", controller_dir=controller_dir)
    bdir_str = body.get("backup_dir")
    c_backups = body.get("controller_backups")
    b_hashes = body.get("backup_hashes")
    if (
        not isinstance(bdir_str, str)
        or not bdir_str.strip()
        or not isinstance(c_backups, dict)
        or not c_backups
        or not isinstance(b_hashes, dict)
        or not b_hashes
    ):
        raise StateTamperedError("Controller snapshot_initializing record missing required backup metadata.")
    raw_bdir = Path(bdir_str)
    if _is_link_or_reparse(raw_bdir):
        raise StateTamperedError(f"Controller initializing backup dir is a symlink/junction: {raw_bdir}")
    sdir_real = sdir.resolve(strict=False)
    bdir_real = raw_bdir.resolve(strict=False)
    try:
        bdir_real.relative_to(sdir_real)
    except ValueError as exc:
        raise StateTamperedError(f"Controller initializing backup dir escapes session root: {raw_bdir}") from exc
    return dict(body)


def commit_snapshot_controller_init(
    project_root: Path,
    state: dict[str, Any],
    init_record: dict[str, Any],
    *,
    controller_dir: str | Path | None = None,
) -> Path:
    """Re-verify pre-eval durable backups and atomically promote `snapshot_initializing.json` into `snapshot.json`."""
    root_real = project_root.resolve()
    ctrl_root = resolve_controller_dir(controller_dir)
    key = _load_or_create_hmac_key(ctrl_root)
    sdir = _repo_session_dir(root_real, controller_dir=controller_dir)

    init_body = load_initializing_controller_session(root_real, controller_dir=controller_dir)
    if str(init_body.get("init_id") or "") != str(init_record.get("init_id") or ""):
        raise StateTamperedError(
            "Controller snapshot_initializing record changed mid-baseline (init_id mismatch)."
        )

    bdir = Path(str(init_body["backup_dir"]))
    if _is_link_or_reparse(bdir) or not bdir.is_dir():
        raise StateTamperedError(f"Controller initializing backup directory missing or symlinked: {bdir}")
    bdir_real = bdir.resolve(strict=False)

    c_backups: dict[str, str] = dict(init_body["controller_backups"])
    b_hashes: dict[str, str] = dict(init_body["backup_hashes"])
    ws_backups: dict[str, str] = dict(state.get("backups") or {})
    if sorted(c_backups.keys()) != sorted(ws_backups.keys()):
        raise StateTamperedError("Controller initializing backup targets do not match snapshot state backups.")

    for rel, src_str in c_backups.items():
        src = Path(src_str)
        if _is_link_or_reparse(src) or not src.is_file():
            raise StateTamperedError(f"Controller initializing backup file missing or symlinked: {src}")
        src_real = src.resolve(strict=False)
        try:
            src_real.relative_to(bdir_real)
        except ValueError as exc:
            raise StateTamperedError(f"Controller initializing backup escapes backup dir: {src}") from exc
        expected_h = b_hashes.get(rel)
        if not expected_h or _sha256_file(src) != expected_h:
            raise StateTamperedError(f"Controller initializing backup failed SHA-256 check during commit: {src}")

    body = {
        "kind": "snapshot",
        "repo_root": str(root_real),
        "workspace_state_sha256": canonical_state_sha256(state),
        "state": state,
        "backup_dir": str(bdir),
        "backup_hashes": b_hashes,
        "controller_backups": c_backups,
    }
    envelope = {"body": body, "hmac": _sign_envelope(body, key)}
    rec_path = atomic_write_text(sdir / "snapshot.json", json.dumps(envelope, indent=2) + "\n")

    # Only AFTER snapshot.json atomically commits: remove snapshot_initializing.json and prune old backup dirs.
    init_rec = sdir / SNAPSHOT_INIT_FILENAME
    if init_rec.exists() and not _is_link_or_reparse(init_rec):
        init_rec.unlink(missing_ok=True)
    _prune_snapshot_backup_dirs(sdir, keep_dir=bdir)
    return rec_path


def clear_initializing_controller_session(
    project_root: Path,
    *,
    controller_dir: str | Path | None = None,
) -> None:
    """Clear `snapshot_initializing.json` and unreferenced `backups_init_*` dirs without touching `snapshot.json`."""
    sdir = _repo_session_dir(project_root, controller_dir=controller_dir)
    rec = sdir / SNAPSHOT_INIT_FILENAME
    if rec.exists() and not _is_link_or_reparse(rec):
        rec.unlink(missing_ok=True)
    _prune_snapshot_backup_dirs(sdir, prefix_only=INIT_BACKUP_PREFIX)
    try:
        if sdir.is_dir() and not any(sdir.iterdir()):
            sdir.rmdir()
    except OSError:
        pass


def save_snapshot_controller_session(
    project_root: Path,
    state: dict[str, Any],
    resolved_targets: list[Path],
    *,
    controller_dir: str | Path | None = None,
    backup_sources: dict[str, Path] | None = None,
) -> Path:
    """Persist authoritative HMAC-signed snapshot state + off-workspace target backups crash-consistently."""
    root_real = project_root.resolve()
    ctrl_root = resolve_controller_dir(controller_dir)
    _prune_deleted_repo_sessions(ctrl_root)
    key = _load_or_create_hmac_key(ctrl_root)
    sdir = _repo_session_dir(root_real, controller_dir=controller_dir)
    sdir.mkdir(parents=True, exist_ok=True)
    bdir = sdir / f"backups_{secrets.token_hex(6)}"
    bdir.mkdir(parents=True, exist_ok=True)

    controller_backups: dict[str, str] = {}
    backup_hashes: dict[str, str] = {}
    try:
        for idx, target in enumerate(resolved_targets):
            rel = target.resolve().relative_to(root_real).as_posix()
            src_file = backup_sources.get(rel, target) if backup_sources is not None else target
            if _is_link_or_reparse(src_file) or not src_file.is_file():
                raise StateTamperedError(f"Refusing to copy missing or symlinked snapshot backup source: {src_file}")
            c_bfile = bdir / f"{idx}_{target.name}"
            shutil.copy2(src_file, c_bfile)
            controller_backups[rel] = str(c_bfile)
            backup_hashes[rel] = _sha256_file(c_bfile)

        body = {
            "kind": "snapshot",
            "repo_root": str(root_real),
            "workspace_state_sha256": canonical_state_sha256(state),
            "state": state,
            "backup_hashes": backup_hashes,
            "controller_backups": controller_backups,
        }
        envelope = {"body": body, "hmac": _sign_envelope(body, key)}
        rec_path = atomic_write_text(sdir / "snapshot.json", json.dumps(envelope, indent=2) + "\n")
    except BaseException:
        if bdir.exists() and not _is_link_or_reparse(bdir):
            shutil.rmtree(bdir, ignore_errors=True)
        try:
            if sdir.is_dir() and not any(sdir.iterdir()):
                sdir.rmdir()
        except OSError:
            pass
        raise

    # Only after the new snapshot.json is atomically committed, prune any previous/abandoned backup dirs.
    _prune_snapshot_backup_dirs(sdir, keep_dir=bdir)
    return rec_path


def verify_snapshot_controller_session(
    project_root: Path,
    workspace_state: dict[str, Any],
    *,
    controller_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Verify workspace `.crsi_state.json` and `.crsi_backups/` match the authoritative controller record."""
    body = _load_verified_envelope(project_root, "snapshot", controller_dir=controller_dir)
    actual_sha = canonical_state_sha256(workspace_state)
    if not hmac.compare_digest(actual_sha, str(body.get("workspace_state_sha256", ""))):
        raise StateTamperedError(
            "Snapshot safety state (.crsi_state.json) was modified after snapshot creation! "
            "Refusing to trust modified state. Use `crsi-run abort --from-controller` to restore safely."
        )
    auth_state = body["state"]
    backup_hashes: dict[str, str] = body.get("backup_hashes") or {}
    ws_backups: dict[str, str] = auth_state.get("backups") or {}
    for rel, bpath_str in ws_backups.items():
        bpath = Path(bpath_str)
        if _is_link_or_reparse(bpath) or not bpath.is_file():
            raise StateTamperedError(
                f"Workspace backup file for '{rel}' is missing or symlinked ({bpath}). "
                "Use `crsi-run abort --from-controller` to restore from off-workspace controller backups."
            )
        expected_h = backup_hashes.get(rel)
        if expected_h and _sha256_file(bpath) != expected_h:
            raise StateTamperedError(
                f"Workspace backup file for '{rel}' was tampered after snapshot creation! "
                "Use `crsi-run abort --from-controller` to restore from off-workspace controller backups."
            )
    return dict(auth_state)


def _restore_targets_from_controller_body(
    root_real: Path,
    sdir: Path,
    body: dict[str, Any],
    *,
    require_hashes: bool = False,
) -> list[str]:
    """Validate all off-workspace controller backups and restore targets safely into `root_real`."""
    c_backups: dict[str, str] = body.get("controller_backups") or {}
    b_hashes: dict[str, str] = body.get("backup_hashes") or {}
    if not c_backups:
        raise StateTamperedError("Controller session contains no backup files to restore.")

    sdir_real = sdir.resolve(strict=False)
    staged: list[tuple[str, Path, Path]] = []
    for rel, src_str in c_backups.items():
        if not rel or Path(rel).is_absolute():
            raise StateTamperedError(f"Invalid controller target relative path: {rel!r}")
        # Check every intermediate parent component inside root_real for symlinks/junctions
        cur = root_real
        for part in Path(rel).parts:
            cur = cur / part
            if _is_link_or_reparse(cur):
                raise StateTamperedError(f"Refusing to restore over symlink/junction destination: {rel}")
        raw_dest = root_real / rel
        dest = raw_dest.resolve(strict=False)
        try:
            dest.relative_to(root_real)
        except ValueError as exc:
            raise StateTamperedError(f"Restore destination escapes project root: {rel}") from exc
        src = Path(src_str)
        if _is_link_or_reparse(src) or not src.is_file():
            raise StateTamperedError(f"Controller backup file missing: {src}")
        src_real = src.resolve(strict=False)
        try:
            src_real.relative_to(sdir_real)
        except ValueError as exc:
            raise StateTamperedError(f"Controller backup source escapes session directory: {src}") from exc
        expected_h = b_hashes.get(rel)
        if require_hashes and not expected_h:
            raise StateTamperedError(f"Controller backup missing SHA-256 hash for '{rel}': {src}")
        if expected_h and _sha256_file(src) != expected_h:
            raise StateTamperedError(f"Controller backup file failed SHA-256 check: {src}")
        staged.append((rel, src, dest))

    restored: list[str] = []
    for rel, src, dest in staged:
        dest.parent.mkdir(parents=True, exist_ok=True)
        atomic_copy_file(src, dest, copy_fn=shutil.copy2)
        restored.append(rel)
    return restored


def restore_snapshot_from_controller(
    project_root: Path,
    *,
    controller_dir: str | Path | None = None,
) -> list[str]:
    """Restore target files directly from the off-workspace controller backup mirror (tamper recovery)."""
    root_real = project_root.resolve()
    sdir = _repo_session_dir(root_real, controller_dir=controller_dir)
    body = _load_verified_envelope(root_real, "snapshot", controller_dir=controller_dir)
    return _restore_targets_from_controller_body(root_real, sdir, body, require_hashes=False)


def restore_initializing_snapshot_from_controller(
    project_root: Path,
    *,
    controller_dir: str | Path | None = None,
) -> list[str]:
    """Restore target files directly from an interrupted `snapshot_initializing.json` controller backup."""
    root_real = project_root.resolve()
    sdir = _repo_session_dir(root_real, controller_dir=controller_dir)
    body = load_initializing_controller_session(root_real, controller_dir=controller_dir)
    return _restore_targets_from_controller_body(root_real, sdir, body, require_hashes=True)


def clear_snapshot_controller_session(
    project_root: Path,
    *,
    controller_dir: str | Path | None = None,
) -> None:
    sdir = _repo_session_dir(project_root, controller_dir=controller_dir)
    rec = sdir / "snapshot.json"
    if rec.exists() and not _is_link_or_reparse(rec):
        rec.unlink(missing_ok=True)
    _prune_snapshot_backup_dirs(sdir, keep_dir=None)
    try:
        if sdir.is_dir() and not any(sdir.iterdir()):
            sdir.rmdir()
    except OSError:
        pass


def list_active_worktree_controller_sessions(project_root: Path, *, controller_dir: str | Path | None = None) -> list[str]:
    return list_controller_worktree_names(_repo_session_dir(project_root, controller_dir=controller_dir), _is_link_or_reparse)


def save_worktree_controller_session(
    project_root: Path, state: dict[str, Any], *, controller_dir: str | Path | None = None, session_name: str | None = None
) -> Path:
    """Persist authoritative HMAC-signed worktree session state outside the workspace."""
    norm = normalize_worktree_session_name(session_name if session_name is not None else state.get("session_name"))
    root_real, ctrl_root = project_root.resolve(), resolve_controller_dir(controller_dir)
    _prune_deleted_repo_sessions(ctrl_root)
    key = _load_or_create_hmac_key(ctrl_root)
    sdir = _repo_session_dir(root_real, controller_dir=controller_dir)
    sdir.mkdir(parents=True, exist_ok=True)
    body = {"kind": "worktree", "session_name": norm, "repo_root": str(root_real), "workspace_state_sha256": canonical_state_sha256(state), "state": state}
    return atomic_write_text(sdir / worktree_record_filename(norm), json.dumps({"body": body, "hmac": _sign_envelope(body, key)}, indent=2) + "\n")


def verify_worktree_controller_session(
    project_root: Path, workspace_state: dict[str, Any], *, controller_dir: str | Path | None = None, session_name: str | None = None
) -> dict[str, Any]:
    """Verify workspace worktree state matches the authoritative controller record."""
    norm = normalize_worktree_session_name(session_name if session_name is not None else workspace_state.get("session_name"))
    body = _load_verified_envelope(project_root, "worktree", controller_dir=controller_dir, session_name=norm)
    if not hmac.compare_digest(canonical_state_sha256(workspace_state), str(body.get("workspace_state_sha256", ""))):
        raise StateTamperedError("Worktree safety state (.crsi_worktree_state.json) was modified after session start! Refusing to evaluate or delete using tampered state.")
    return dict(body["state"])


def load_controller_worktree_state(
    project_root: Path, *, controller_dir: str | Path | None = None, session_name: str | None = None
) -> dict[str, Any]:
    """Load the authoritative worktree state directly from the controller (for safe recovery/abort)."""
    return dict(_load_verified_envelope(project_root, "worktree", controller_dir=controller_dir, session_name=session_name)["state"])


def clear_worktree_controller_session(
    project_root: Path, *, controller_dir: str | Path | None = None, session_name: str | None = None
) -> None:
    sdir = _repo_session_dir(project_root, controller_dir=controller_dir)
    rec = sdir / worktree_record_filename(session_name)
    if rec.exists() and not _is_link_or_reparse(rec):
        rec.unlink(missing_ok=True)
    with suppress(OSError):
        if sdir.is_dir() and not any(sdir.iterdir()):
            sdir.rmdir()
