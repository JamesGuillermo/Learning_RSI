"""Stdlib hardened procedural skill registry (Plan 12 — Track 12.2C).

Promotes recurring, code-verified workflows (`>= 3` distinct verified `Accepted`
`SIM-*` entries or a valid `compile_candidate` proof) into unit-tested,
SHA-256-locked, read-only Python tools executable via subprocess with fail-closed
integrity verification.

Storage:
- Project skills: `<project_dir>/crsi_skills/`
- Global skills:  `$CRSI_HOME/.crsi/skills/` (resolved via `resolve_home_dir`)
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import time
from typing import Any, Sequence

from crsi_kit.sim_store import _now_iso, atomic_write_text, file_lock, load_ledger, resolve_home_dir, sanitize_text

SKILL_SCHEMA_VERSION = 1
PROJECT_SKILLS_DIRNAME = "crsi_skills"
GLOBAL_SKILLS_REL = Path(".crsi") / "skills"
MANIFEST_FILENAME = "skills_manifest.json"
MANIFEST_LOCK_FILENAME = ".crsi_skills.lock"
MIN_VERIFIED_REFS = 3
MIN_COMPILE_SCORE = 85.0
DEFAULT_TIMEOUT_SEC = 30
_SKILL_ID_RE = re.compile(r"^[a-z][a-z0-9_-]{1,63}$")
_SIM_ID_RE = re.compile(r"^SIM-[A-Za-z0-9_-]+$")
_SAFE_ENV_KEYS = (
    "PATH", "SYSTEMROOT", "COMSPEC", "PATHEXT", "WINDIR",
    "TEMP", "TMP", "TMPDIR", "LANG", "LC_ALL",
)


class SkillRegistryError(ValueError):
    """Base error for hardened procedural skill registry operations."""


class SkillGateError(SkillRegistryError):
    """Raised when a skill fails promotion gating (refs or unit tests)."""


class SkillIntegrityError(SkillRegistryError):
    """Raised when a hardened skill fails SHA-256 integrity verification."""


class SkillNotFoundError(SkillRegistryError):
    """Raised when a requested skill_id is not registered."""


def resolve_skills_dir(
    project_dir: str | Path | None = None, *, scope: str = "project", home_dir: str | Path | None = None
) -> Path:
    """Resolve project (`crsi_skills/`) or global (`$CRSI_HOME/.crsi/skills/`) dir."""
    if scope == "global":
        return resolve_home_dir(home_dir) / GLOBAL_SKILLS_REL
    if scope == "project":
        if project_dir is None:
            raise SkillRegistryError("project_dir is required for project scope")
        return Path(project_dir).resolve() / PROJECT_SKILLS_DIRNAME
    raise SkillRegistryError("scope must be 'project' or 'global'")


def _validate_skill_id(skill_id: str) -> str:
    cleaned = str(skill_id or "").strip()
    if not _SKILL_ID_RE.match(cleaned):
        raise SkillRegistryError("Invalid skill_id: must match ^[a-z][a-z0-9_-]{1,63}$")
    return cleaned


def _compute_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def is_read_only(path: Path) -> bool:
    """Return True if the file has no user/group/other write bits set."""
    return (stat.S_IMODE(path.stat().st_mode) & 0o222) == 0


def _build_scrubbed_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = {k: os.environ[k] for k in _SAFE_ENV_KEYS if k in os.environ}
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if extra:
        env.update(extra)
    return env


def _resolve_scopes(scope: str, project_dir: str | Path | None, *, project_first: bool) -> list[str]:
    if scope == "auto":
        if project_dir is None:
            return ["global"]
        return ["project", "global"] if project_first else ["global", "project"]
    if scope in ("project", "global"):
        return [scope]
    raise SkillRegistryError("scope must be 'auto', 'project', or 'global'")


def load_manifest(skills_dir: Path) -> dict[str, Any]:
    """Load `skills_manifest.json` from `skills_dir` or return an empty manifest."""
    manifest_path = skills_dir / MANIFEST_FILENAME
    if not manifest_path.exists():
        return {"schema_version": SKILL_SCHEMA_VERSION, "skills": {}, "superseded_episodes": {}}
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SkillIntegrityError(f"Corrupt skills manifest: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("skills"), dict):
        raise SkillIntegrityError("Invalid skills manifest structure")
    data.setdefault("schema_version", SKILL_SCHEMA_VERSION)
    data.setdefault("superseded_episodes", {})
    return data


def _save_manifest(skills_dir: Path, manifest: dict[str, Any]) -> Path:
    skills_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = skills_dir / MANIFEST_FILENAME
    atomic_write_text(manifest_path, json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    return manifest_path


def _dedup_sim_ids(source_sim_ids: Sequence[str]) -> list[str]:
    return list(dict.fromkeys(str(raw or "").strip() for raw in source_sim_ids if str(raw or "").strip()))


def _is_valid_compile_proof(proof: dict[str, Any] | None) -> bool:
    if not isinstance(proof, dict) or proof.get("compile_candidate") is not True:
        return False
    try:
        return (
            int(proof.get("verified_wins", 0)) >= MIN_VERIFIED_REFS
            and float(proof.get("verified_score", 0.0)) >= MIN_COMPILE_SCORE
            and int(proof.get("regressions", 1)) == 0
        )
    except (TypeError, ValueError):
        return False


def _verify_promotion_refs(
    source_sim_ids: Sequence[str], *, project_dir: str | Path | None, compile_candidate_proof: dict[str, Any] | None
) -> tuple[list[str], bool]:
    """Enforce >=3 distinct verified Accepted SIM-* refs or valid compile proof."""
    distinct_ids = _dedup_sim_ids(source_sim_ids)
    for sid in distinct_ids:
        if not _SIM_ID_RE.match(sid):
            raise SkillGateError(f"Invalid SIM reference format: {sid}")
    proof_ok = _is_valid_compile_proof(compile_candidate_proof)
    verified_ids: list[str] = []
    if project_dir is not None:
        ledger_path = Path(project_dir).resolve() / "sim_ledger.json"
        if ledger_path.exists():
            accepted_ids = {
                str(e.get("id", "")).strip()
                for e in load_ledger(ledger_path).get("entries", [])
                if isinstance(e, dict) and e.get("verdict") == "Accepted"
            }
            verified_ids = [sid for sid in distinct_ids if sid in accepted_ids]
            unverified = [sid for sid in distinct_ids if sid not in accepted_ids]
            if unverified and not proof_ok:
                raise SkillGateError("Unverified or non-Accepted SIM refs: " + ", ".join(unverified))
        elif not proof_ok:
            raise SkillGateError("sim_ledger.json not found and no valid compile_candidate_proof")
    elif not proof_ok:
        raise SkillGateError("project_dir with sim_ledger.json or valid compile_candidate_proof required")

    if len(verified_ids) >= MIN_VERIFIED_REFS:
        return verified_ids, proof_ok
    if proof_ok and distinct_ids:
        return distinct_ids, True
    raise SkillGateError(
        f"Promotion requires >= {MIN_VERIFIED_REFS} distinct verified Accepted SIM-* refs "
        f"(got {len(verified_ids)}) or a valid compile_candidate_proof"
    )


def _run_isolated_unittest(
    skill_id: str, code: str, test_code: str, *, timeout: int = DEFAULT_TIMEOUT_SEC
) -> dict[str, Any]:
    """Run bundled unittest suite in an isolated temp dir with scrubbed env."""
    if not str(code or "").strip() or not str(test_code or "").strip():
        raise SkillGateError("Skill code and test_code must not be empty")
    with tempfile.TemporaryDirectory(prefix="crsi_skill_gate_") as tmp:
        tmp_path = Path(tmp)
        test_name = f"test_{skill_id}.py"
        (tmp_path / f"{skill_id}.py").write_text(code, encoding="utf-8")
        (tmp_path / test_name).write_text(test_code, encoding="utf-8")
        cmd = [sys.executable, "-m", "unittest", "discover", "-s", str(tmp_path), "-p", test_name, "-v"]
        t0 = time.monotonic()
        try:
            proc = subprocess.run(
                cmd, cwd=str(tmp_path), env=_build_scrubbed_env({"PYTHONPATH": str(tmp_path)}),
                capture_output=True, text=True, timeout=timeout, check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise SkillGateError(f"Skill unittest timed out after {timeout}s") from exc
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip()[-400:]
            raise SkillGateError(f"Skill unittest gate failed (exit={proc.returncode}): {detail}")
        return {"exit_code": 0, "duration_ms": int((time.monotonic() - t0) * 1000)}


def harden_skill(
    skill_id: str,
    summary: str,
    code: str,
    test_code: str,
    source_sim_ids: Sequence[str],
    *,
    project_dir: str | Path | None = None,
    scope: str = "project",
    home_dir: str | Path | None = None,
    version: str = "1.0.0",
    entry_args: dict[str, Any] | None = None,
    compile_candidate_proof: dict[str, Any] | None = None,
    timeout: int = DEFAULT_TIMEOUT_SEC,
    consolidate_episodes: bool = True,
) -> dict[str, Any]:
    """Promote, test, SHA-256-lock, and register a hardened procedural skill."""
    sid = _validate_skill_id(skill_id)
    clean_summary = " ".join(sanitize_text(str(summary or "")).split())
    if not clean_summary:
        raise SkillGateError("Skill summary must not be empty")
    verified_refs, used_proof = _verify_promotion_refs(
        source_sim_ids, project_dir=project_dir, compile_candidate_proof=compile_candidate_proof
    )
    _run_isolated_unittest(sid, code, test_code, timeout=timeout)

    skills_dir = resolve_skills_dir(project_dir, scope=scope, home_dir=home_dir)
    skills_dir.mkdir(parents=True, exist_ok=True)
    args_schema = dict(entry_args) if isinstance(entry_args, dict) else {}
    script_name, test_name = f"{sid}.py", f"test_{sid}.py"
    script_path, test_path = skills_dir / script_name, skills_dir / test_name

    with file_lock(skills_dir / MANIFEST_LOCK_FILENAME):
        manifest = load_manifest(skills_dir)
        for p in (script_path, test_path):
            if p.exists():
                os.chmod(p, 0o644)
        atomic_write_text(script_path, code)
        atomic_write_text(test_path, test_code)
        sha256_hex = _compute_sha256(script_path)
        os.chmod(script_path, 0o444)
        os.chmod(test_path, 0o444)

        verified_at = _now_iso()
        sig = f"{sid}({', '.join(str(k) for k in args_schema)}) - {clean_summary[:160]}"
        record: dict[str, Any] = {
            "skill_id": sid, "summary": clean_summary, "version": str(version or "1.0.0"),
            "source_sim_ids": verified_refs, "sha256": sha256_hex, "verified_at": verified_at,
            "read_only": True, "entry_args": args_schema, "signature": sig,
            "script_name": script_name, "test_name": test_name,
            "scope": scope, "compile_candidate_proof": used_proof,
        }
        manifest["skills"][sid] = record
        if consolidate_episodes:
            superseded = manifest.setdefault("superseded_episodes", {})
            for ref_id in verified_refs:
                superseded[ref_id] = {"superseded_by_skill": sid, "marked_at": verified_at}
        _save_manifest(skills_dir, manifest)
    return record


def _locate_skill(
    skill_id: str, *, project_dir: str | Path | None = None, scope: str = "auto", home_dir: str | Path | None = None
) -> tuple[Path, dict[str, Any], str]:
    sid = _validate_skill_id(skill_id)
    for sc in _resolve_scopes(scope, project_dir, project_first=True):
        skills_dir = resolve_skills_dir(project_dir, scope=sc, home_dir=home_dir)
        record = load_manifest(skills_dir)["skills"].get(sid)
        if isinstance(record, dict):
            return skills_dir, record, sc
    raise SkillNotFoundError(f"Skill not found: {sid}")


def verify_skill_integrity(
    skill_id: str, *, project_dir: str | Path | None = None, scope: str = "auto", home_dir: str | Path | None = None
) -> dict[str, Any]:
    """Re-compute SHA-256 and check read-only lock for a registered skill."""
    skills_dir, record, found_scope = _locate_skill(
        skill_id, project_dir=project_dir, scope=scope, home_dir=home_dir
    )
    script_path = skills_dir / str(record.get("script_name", f"{skill_id}.py"))
    expected = str(record.get("sha256", ""))
    if not script_path.exists():
        return {
            "skill_id": record["skill_id"], "scope": found_scope, "exists": False,
            "sha256_expected": expected, "sha256_actual": None,
            "sha256_ok": False, "read_only": False, "ok": False,
        }
    actual = _compute_sha256(script_path)
    sha_ok = bool(expected) and hmac.compare_digest(actual, expected)
    ro = is_read_only(script_path)
    return {
        "skill_id": record["skill_id"], "scope": found_scope, "exists": True,
        "sha256_expected": expected, "sha256_actual": actual,
        "sha256_ok": sha_ok, "read_only": ro, "ok": sha_ok and ro,
    }


def run_hardened_skill(
    skill_id: str, args: dict[str, Any] | Sequence[str] | None = None, *,
    project_dir: str | Path | None = None, scope: str = "auto",
    home_dir: str | Path | None = None, timeout: int = DEFAULT_TIMEOUT_SEC,
) -> dict[str, Any]:
    """Verify SHA-256 fail-closed and execute a hardened skill in a subprocess."""
    skills_dir, record, found_scope = _locate_skill(
        skill_id, project_dir=project_dir, scope=scope, home_dir=home_dir
    )
    script_path = skills_dir / str(record.get("script_name", f"{skill_id}.py"))
    if not script_path.exists():
        raise SkillIntegrityError(f"Hardened skill script missing: {script_path.name}")
    expected_sha = str(record.get("sha256", ""))
    actual_sha = _compute_sha256(script_path)
    if not expected_sha or not hmac.compare_digest(actual_sha, expected_sha):
        raise SkillIntegrityError(
            f"SHA-256 integrity mismatch for skill '{record['skill_id']}': execution aborted"
        )

    cli_args: list[str] = []
    extra_env: dict[str, str] = {"CRSI_SKILL_ID": record["skill_id"]}
    if isinstance(args, dict):
        extra_env["CRSI_SKILL_ARGS_JSON"] = json.dumps(args, sort_keys=True)
    elif args is not None:
        cli_args = [str(item) for item in args]

    run_cwd = Path(project_dir).resolve() if project_dir is not None else skills_dir
    t0 = time.monotonic()
    try:
        proc = subprocess.run(
            [sys.executable, str(script_path), *cli_args],
            cwd=str(run_cwd), env=_build_scrubbed_env(extra_env),
            capture_output=True, text=True, timeout=timeout, check=False,
        )
    except subprocess.TimeoutExpired:
        return {
            "skill_id": record["skill_id"], "scope": found_scope, "sha256": actual_sha,
            "exit_code": -1, "ok": False, "timed_out": True, "stdout": "",
            "stderr": f"Skill timed out after {timeout}s", "parsed_output": None,
            "duration_ms": int((time.monotonic() - t0) * 1000),
        }

    parsed_output: Any = None
    if proc.stdout.strip():
        try:
            parsed_output = json.loads(proc.stdout.strip())
        except json.JSONDecodeError:
            parsed_output = None
    return {
        "skill_id": record["skill_id"], "scope": found_scope, "sha256": actual_sha,
        "exit_code": proc.returncode, "ok": proc.returncode == 0, "timed_out": False,
        "stdout": proc.stdout, "stderr": proc.stderr, "parsed_output": parsed_output,
        "duration_ms": int((time.monotonic() - t0) * 1000),
    }


def list_skills(
    *, project_dir: str | Path | None = None, scope: str = "auto", query: str = "", home_dir: str | Path | None = None
) -> list[dict[str, Any]]:
    """List registered skills with compact 1-line tool signatures."""
    merged: dict[str, dict[str, Any]] = {}
    for sc in _resolve_scopes(scope, project_dir, project_first=False):
        skills_dir = resolve_skills_dir(project_dir, scope=sc, home_dir=home_dir)
        for sid, rec in load_manifest(skills_dir)["skills"].items():
            if isinstance(rec, dict):
                merged[sid] = {**rec, "scope": sc}
    tokens = [tok for tok in re.findall(r"[a-z0-9_-]+", query.lower()) if tok]
    results: list[dict[str, Any]] = []
    for sid in sorted(merged):
        rec = merged[sid]
        if tokens:
            haystack = " ".join(str(rec.get(k, "")) for k in ("skill_id", "summary", "signature")).lower()
            if not any(tok in haystack for tok in tokens):
                continue
        results.append(rec)
    return results


def mark_episodes_superseded(
    skill_id: str, sim_ids: Sequence[str], *, project_dir: str | Path | None = None,
    scope: str = "project", home_dir: str | Path | None = None,
) -> dict[str, dict[str, str]]:
    """Mark episodic SIM IDs as superseded by a hardened skill (immutable ledger untouched)."""
    sid = _validate_skill_id(skill_id)
    skills_dir = resolve_skills_dir(project_dir, scope=scope, home_dir=home_dir)
    skills_dir.mkdir(parents=True, exist_ok=True)
    with file_lock(skills_dir / MANIFEST_LOCK_FILENAME):
        manifest = load_manifest(skills_dir)
        if sid not in manifest["skills"]:
            raise SkillNotFoundError(f"Skill not found in {scope} registry: {sid}")
        superseded = manifest.setdefault("superseded_episodes", {})
        now = _now_iso()
        updated = {r: {"superseded_by_skill": sid, "marked_at": now} for r in _dedup_sim_ids(sim_ids)}
        superseded.update(updated)
        _save_manifest(skills_dir, manifest)
    return updated


def get_superseded_episodes(
    *, project_dir: str | Path | None = None, scope: str = "auto", home_dir: str | Path | None = None
) -> dict[str, dict[str, str]]:
    """Return mapping of episodic SIM IDs consolidated into hardened skills."""
    combined: dict[str, dict[str, str]] = {}
    for sc in _resolve_scopes(scope, project_dir, project_first=False):
        skills_dir = resolve_skills_dir(project_dir, scope=sc, home_dir=home_dir)
        for ref_id, meta in load_manifest(skills_dir).get("superseded_episodes", {}).items():
            if isinstance(meta, dict):
                combined[str(ref_id)] = {
                    "superseded_by_skill": str(meta.get("superseded_by_skill", "")),
                    "marked_at": str(meta.get("marked_at", "")),
                }
    return combined


def filter_active_episode_ids(
    sim_ids: Sequence[str], *, project_dir: str | Path | None = None, scope: str = "auto", home_dir: str | Path | None = None
) -> tuple[list[str], dict[str, str]]:
    """Split episode IDs into active (non-superseded) and `{sim_id: skill_id}`."""
    superseded = get_superseded_episodes(project_dir=project_dir, scope=scope, home_dir=home_dir)
    active, pruned = [], {}
    for sid in _dedup_sim_ids(sim_ids):
        if sid in superseded:
            pruned[sid] = superseded[sid]["superseded_by_skill"]
        else:
            active.append(sid)
    return active, pruned
