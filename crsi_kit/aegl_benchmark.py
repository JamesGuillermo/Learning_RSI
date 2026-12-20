"""AEGL 2-Stage Hybrid Benchmark Validator, Zero-Leakage Auditor & Discriminability Verifier.

100% zero-dependency Python 3.11+ stdlib (`<= 450` lines):
- Validates frozen versioned benchmark manifests matching `crsi_kit.aegl_feed`.
- Enforces INV-02 zero-leakage across task IDs, convention families, module clusters,
  answer tokens (metadata + file text scan), hidden-test hashes, and file SHA-256 hashes.
- Verifies INV-01 oracle discriminability (unpatched starter fails, reference patch passes)
  inside isolated temporary directories with isolated `CRSI_HOME` (RULE-0005).
- Enforces INV-09 stdlib-only imports and mandatory license/provenance metadata.
"""
from __future__ import annotations

import argparse
import ast
from collections.abc import Mapping, Sequence
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any

AEGL_BENCHMARK_SCHEMA = "crsi.aegl_benchmark_manifest.v1"
AEGL_BENCHMARK_SCHEMA_VERSION = "1.0.0"
DEFAULT_STAGE_A_MIN_COUNTS: dict[str, int] = {"train": 8, "dev": 12, "holdout": 16}
VALID_SPLITS = ("train", "dev", "holdout", "replication_holdout")
_VALID_SPLIT_SET = frozenset(VALID_SPLITS)
_VALID_STAGES = frozenset({"stage_a_local", "stage_b_external_skeleton"})
_VALID_LEGACY_LABELS = frozenset({"mechanism_test", "retrieval_diagnostic"})
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_REQUIRED_TASK_FIELDS = (
    "task_id", "split", "convention_family", "module_cluster",
    "commit_or_version", "test_cmd", "oracle_provenance", "license",
    "sha256", "starter_dir", "reference_dir", "test_path", "answer_tokens",
)
_CHECKED_LEAK_DIMENSIONS = (
    "task_id", "convention_family", "module_cluster",
    "answer_token_overlap", "answer_token_text_scan",
    "test_path", "test_sha256", "task_sha256", "file_sha256",
)
__all__ = [
    "AEGL_BENCHMARK_SCHEMA", "AEGL_BENCHMARK_SCHEMA_VERSION",
    "DEFAULT_STAGE_A_MIN_COUNTS", "VALID_SPLITS",
    "audit_leakage", "audit_stdlib_imports", "compute_split_hashes",
    "compute_task_bundle_sha256", "load_manifest", "main",
    "validate_manifest", "verify_suite_discriminability",
    "verify_task_discriminability",
]


def _reject_non_finite(constant: str) -> Any:
    raise ValueError(f"Non-finite JSON constant forbidden: {constant}")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _safe_rel_path(root: Path, rel: str, field: str) -> Path:
    text = str(rel or "").strip()
    if not text:
        raise ValueError(f"Empty path for field '{field}'.")
    cand = Path(text)
    if cand.is_absolute() or ".." in cand.parts or ("\\" in text and ":" in text):
        raise ValueError(f"Unsafe path in '{field}': {text!r}")
    resolved = (root / cand).resolve()
    if not resolved.is_relative_to(root.resolve()):
        raise ValueError(f"Path escapes benchmark root in '{field}': {text!r}")
    return resolved


def load_manifest(manifest_path: str | Path) -> dict[str, Any]:
    """Load and parse a benchmark manifest JSON file strictly (no NaN/Inf)."""
    path = Path(manifest_path)
    try:
        obj = json.loads(path.read_bytes().decode("utf-8"), parse_constant=_reject_non_finite)
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise ValueError(f"Invalid manifest JSON ({path.name}): {exc}") from exc
    if not isinstance(obj, dict):
        raise ValueError(f"Manifest {path.name} must be a JSON object.")
    return obj


def _iter_task_files(task_dir: Path) -> list[Path]:
    return sorted(p for p in task_dir.rglob("*") if p.is_file() and "__pycache__" not in p.parts)


def compute_task_bundle_sha256(bench_root: str | Path, task: Mapping[str, Any]) -> str:
    """Compute deterministic SHA-256 across starter, reference, and test oracle files."""
    root = Path(bench_root).resolve()
    parts: list[tuple[str, Path]] = []
    for field in ("starter_dir", "reference_dir"):
        d = _safe_rel_path(root, str(task.get(field) or ""), field)
        if not d.is_dir():
            raise ValueError(f"Task {task.get('task_id')}: missing directory '{field}' ({d.name}).")
        parts.extend((fp.relative_to(root).as_posix(), fp) for fp in _iter_task_files(d))
    tf = _safe_rel_path(root, str(task.get("test_path") or ""), "test_path")
    if not tf.is_file():
        raise ValueError(f"Task {task.get('task_id')}: missing test_path '{tf.name}'.")
    parts.append((tf.relative_to(root).as_posix(), tf))
    h = hashlib.sha256()
    for rel, fp in sorted(parts, key=lambda item: item[0]):
        data = fp.read_bytes().replace(b"\r\n", b"\n")
        h.update(f"{rel}\0{len(data)}\0".encode("utf-8") + data + b"\n")
    return h.hexdigest()


def compute_split_hashes(tasks: Sequence[Mapping[str, Any]]) -> dict[str, str]:
    """Compute deterministic SHA-256 hash per split from sorted (task_id, sha256) pairs."""
    buckets: dict[str, list[tuple[str, str]]] = {}
    for task in tasks:
        split, tid, sha = str(task.get("split") or "").strip(), str(task.get("task_id") or "").strip(), str(task.get("sha256") or "").strip()
        if split and tid and sha:
            buckets.setdefault(split, []).append((tid, sha))
    return {
        sp: _sha256_bytes(("\n".join(f"{t}:{s}" for t, s in sorted(buckets[sp])) + "\n").encode("utf-8"))
        for sp in sorted(buckets)
    }


def audit_stdlib_imports(py_files: Sequence[Path]) -> list[str]:
    """Verify Python files import only stdlib or sibling local modules (INV-09)."""
    allowed = sys.stdlib_module_names | {p.stem for p in py_files} | {"policy", "worker"}
    errors: list[str] = []
    for fp in py_files:
        try:
            tree = ast.parse(fp.read_text(encoding="utf-8"), filename=str(fp))
        except (SyntaxError, UnicodeDecodeError) as exc:
            errors.append(f"{fp.name}: parse failed ({exc})")
            continue
        for node in ast.walk(tree):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else (
                [node.module] if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module else []
            )
            for name in names:
                top = name.split(".")[0]
                if top not in allowed:
                    errors.append(f"{fp.name}: non-stdlib import '{top}'")
    return errors


def _read_task_text_blobs(root: Path, task: Mapping[str, Any]) -> tuple[str, dict[str, str], str]:
    texts = [str(task.get(k) or "") for k in ("task_id", "description", "convention_family", "module_cluster")]
    texts.append(" ".join(str(t) for t in (task.get("answer_tokens") or [])))
    file_hashes: dict[str, str] = {}
    test_sha = ""
    for field in ("starter_dir", "reference_dir"):
        raw_rel = str(task.get(field) or "").strip()
        if not raw_rel:
            continue
        try:
            d = _safe_rel_path(root, raw_rel, field)
        except ValueError:
            continue
        if d.is_dir():
            for fp in _iter_task_files(d):
                raw = fp.read_bytes().replace(b"\r\n", b"\n")
                if len(raw) >= 40:
                    file_hashes[fp.relative_to(root).as_posix()] = _sha256_bytes(raw)
                texts.append(raw.decode("utf-8", errors="ignore"))
    raw_test = str(task.get("test_path") or "").strip()
    if raw_test:
        try:
            tf = _safe_rel_path(root, raw_test, "test_path")
        except ValueError:
            tf = None
        if tf is not None and tf.is_file():
            raw = tf.read_bytes().replace(b"\r\n", b"\n")
            txt = raw.decode("utf-8", errors="ignore")
            test_sha = _sha256_bytes(re.sub(r"\s+", " ", txt).strip().encode("utf-8"))
            if len(raw) >= 40:
                file_hashes[tf.relative_to(root).as_posix()] = _sha256_bytes(raw)
            texts.append(txt)
    return "\n".join(texts).lower(), file_hashes, test_sha


def audit_leakage(manifest: Mapping[str, Any], bench_root: str | Path) -> dict[str, Any]:
    """Run automated INV-02 zero-leakage audit across benchmark splits."""
    root = Path(bench_root).resolve()
    tasks = manifest.get("tasks") or []
    leaks: list[dict[str, str]] = []
    seen_id: dict[str, str] = {}
    seen_group: dict[str, dict[str, tuple[str, str]]] = {k: {} for k in ("convention_family", "module_cluster", "test_path", "task_sha256", "test_sha256")}
    seen_file_sha: dict[str, tuple[str, str]] = {}
    seen_token: dict[str, tuple[str, str]] = {}
    text_by_split: list[tuple[str, str, str]] = []
    tokens_by_split: dict[str, list[tuple[str, str]]] = {}

    def _chk(dim: str, val: str, split: str, tid: str) -> None:
        if not val:
            return
        prev = seen_group[dim].get(val)
        if prev and prev[0] != split:
            leaks.append({"dimension": dim, "detail": f"{val} crosses {prev[0]}({prev[1]}) <-> {split}({tid})"})
        elif not prev:
            seen_group[dim][val] = (split, tid)

    for task in tasks:
        if not isinstance(task, Mapping):
            continue
        tid, split = str(task.get("task_id") or "").strip(), str(task.get("split") or "").strip()
        if not tid or not split:
            continue
        if tid in seen_id:
            leaks.append({"dimension": "task_id", "detail": f"{tid} duplicated ({seen_id[tid]} vs {split})"})
        else:
            seen_id[tid] = split
        _chk("convention_family", str(task.get("convention_family") or "").strip(), split, tid)
        _chk("module_cluster", str(task.get("module_cluster") or "").strip(), split, tid)
        _chk("test_path", str(task.get("test_path") or "").strip().replace("\\", "/"), split, tid)
        _chk("task_sha256", str(task.get("sha256") or "").strip(), split, tid)
        for tok in (task.get("answer_tokens") or []):
            nt = str(tok or "").strip().lower()
            if not nt:
                continue
            tokens_by_split.setdefault(split, []).append((tid, nt))
            prev_t = seen_token.get(nt)
            if prev_t and prev_t[0] != split:
                leaks.append({"dimension": "answer_token_overlap", "detail": f"{nt!r} crosses {prev_t[0]}({prev_t[1]}) <-> {split}({tid})"})
            elif not prev_t:
                seen_token[nt] = (split, tid)
        blob, fhashes, tsha = _read_task_text_blobs(root, task)
        text_by_split.append((split, tid, blob))
        _chk("test_sha256", tsha, split, tid)
        for rel, fsha in fhashes.items():
            prev_f = seen_file_sha.get(fsha)
            if prev_f and prev_f[0] != split:
                leaks.append({"dimension": "file_sha256", "detail": f"{rel} matches {prev_f[1]} ({prev_f[0]} <-> {split})"})
            elif not prev_f:
                seen_file_sha[fsha] = (split, rel)

    for h_split in ("holdout", "replication_holdout"):
        h_tokens = tokens_by_split.get(h_split, [])
        h_ids = [(str(t.get("task_id") or ""), str(t.get("task_id") or "").lower()) for t in tasks if isinstance(t, Mapping) and t.get("split") == h_split]
        for s_split, s_tid, blob in text_by_split:
            if s_split not in ("train", "dev"):
                continue
            for h_tid, h_tok in h_tokens:
                if len(h_tok) >= 4 and h_tok in blob:
                    leaks.append({"dimension": "answer_token_text_scan", "detail": f"{h_split}({h_tid}) token {h_tok!r} found in {s_split}({s_tid})"})
            for raw_id, low_id in h_ids:
                if len(low_id) >= 4 and low_id in blob:
                    leaks.append({"dimension": "task_id", "detail": f"{h_split} task_id {raw_id!r} found in {s_split}({s_tid})"})

    return {
        "status": "passed" if not leaks else "failed", "leaks_detected": len(leaks),
        "checked_dimensions": list(_CHECKED_LEAK_DIMENSIONS), "leaks": leaks,
    }


def _validate_stage_b_skeleton(manifest: Mapping[str, Any]) -> list[str]:
    errors: list[str] = []
    if manifest.get("payloads_imported") is not False:
        errors.append("Stage B skeleton must keep 'payloads_imported': false until maintainer approval.")
    if manifest.get("tasks") != []:
        errors.append("Stage B skeleton must keep 'tasks': [] until license & contamination audit is approved.")
    repos = manifest.get("candidate_repositories")
    if not isinstance(repos, list) or not repos:
        return errors + ["Stage B skeleton must include non-empty 'candidate_repositories' audit entries."]
    for idx, repo in enumerate(repos):
        if not isinstance(repo, Mapping):
            errors.append(f"candidate_repositories[{idx}] must be an object.")
            continue
        for req in ("repo", "license", "provenance", "contamination_status", "runner_feasibility"):
            if not str(repo.get(req) or "").strip():
                errors.append(f"candidate_repositories[{idx}] missing required '{req}'.")
    return errors


def validate_manifest(
    manifest_path: str | Path, *, enforce_min_counts: bool = True,
    check_files: bool = True, check_stdlib: bool = True,
) -> dict[str, Any]:
    """Validate AEGL benchmark manifest schema, provenance, SHA-256, stdlib, and INV-02 leakage."""
    path = Path(manifest_path).resolve()
    root, errors = path.parent, []
    try:
        manifest = load_manifest(path)
    except (ValueError, OSError) as exc:
        return {"valid": False, "errors": [str(exc)], "leak_audit": {"status": "failed", "leaks_detected": 0, "leaks": []}}
    for top in ("manifest_id", "manifest_version", "frozen_at", "stage"):
        if not str(manifest.get(top) or "").strip():
            errors.append(f"Missing required top-level field '{top}'.")
    stage = str(manifest.get("stage") or "").strip()
    if stage and stage not in _VALID_STAGES:
        errors.append(f"Invalid stage {stage!r}; expected one of {sorted(_VALID_STAGES)}.")
    for obj_key in ("split_hashes", "split_counts", "leak_audit"):
        if not isinstance(manifest.get(obj_key), dict) or (obj_key == "split_hashes" and not manifest[obj_key]):
            errors.append(f"Missing or invalid '{obj_key}' object.")
    legacy = manifest.get("legacy_suites")
    if isinstance(legacy, Mapping):
        for s_name, s_label in legacy.items():
            if str(s_label) not in _VALID_LEGACY_LABELS:
                errors.append(f"Legacy suite {s_name!r} has invalid label {s_label!r}.")
    manifest_sha = _sha256_bytes(path.read_bytes())
    if stage == "stage_b_external_skeleton":
        errors.extend(_validate_stage_b_skeleton(manifest))
        return {
            "valid": not errors, "stage": stage, "manifest_id": manifest.get("manifest_id"),
            "manifest_version": manifest.get("manifest_version"), "manifest_sha256": manifest_sha,
            "errors": errors, "split_counts": dict(manifest.get("split_counts") or {}),
            "split_hashes": dict(manifest.get("split_hashes") or {}), "leak_audit": dict(manifest.get("leak_audit") or {}),
        }
    tasks = manifest.get("tasks")
    if not isinstance(tasks, list) or not tasks:
        return {"valid": False, "errors": errors + ["Stage A manifest must include non-empty 'tasks' list."], "leak_audit": {"status": "failed", "leaks_detected": 0, "leaks": []}}

    actual_counts: dict[str, int] = {}
    py_files: list[Path] = []
    for idx, task in enumerate(tasks):
        if not isinstance(task, Mapping):
            errors.append(f"tasks[{idx}] must be an object.")
            continue
        tid = str(task.get("task_id") or f"tasks[{idx}]")
        for req in _REQUIRED_TASK_FIELDS:
            val = task.get(req)
            if val is None or (isinstance(val, str) and not val.strip()) or (req == "answer_tokens" and (not isinstance(val, list) or not val)):
                errors.append(f"Task {tid}: missing required '{req}'.")
        split = str(task.get("split") or "").strip()
        if split not in _VALID_SPLIT_SET:
            errors.append(f"Task {tid}: invalid split {split!r}.")
        else:
            actual_counts[split] = actual_counts.get(split, 0) + 1
        rec_sha = str(task.get("sha256") or "").strip()
        if rec_sha and not _HEX64_RE.match(rec_sha):
            errors.append(f"Task {tid}: invalid sha256 format {rec_sha!r}.")
        if check_files:
            try:
                calc_sha = compute_task_bundle_sha256(root, task)
                if rec_sha and calc_sha != rec_sha:
                    errors.append(f"Task {tid}: sha256 mismatch (recorded {rec_sha[:12]} != actual {calc_sha[:12]}).")
                if check_stdlib:
                    for field in ("starter_dir", "reference_dir"):
                        py_files.extend(sorted(_safe_rel_path(root, str(task[field]), field).rglob("*.py")))
                    py_files.append(_safe_rel_path(root, str(task["test_path"]), "test_path"))
            except (ValueError, OSError, KeyError) as exc:
                errors.append(f"Task {tid}: {exc}")

    if enforce_min_counts:
        for sp, min_n in DEFAULT_STAGE_A_MIN_COUNTS.items():
            if actual_counts.get(sp, 0) < min_n:
                errors.append(f"Split '{sp}' count {actual_counts.get(sp, 0)} < required minimum {min_n}.")
    if isinstance(manifest.get("split_counts"), Mapping) and dict(manifest["split_counts"]) != actual_counts:
        errors.append(f"split_counts mismatch (recorded {dict(manifest['split_counts'])} != actual {actual_counts}).")
    calc_split_hashes = compute_split_hashes(tasks)
    if isinstance(manifest.get("split_hashes"), Mapping) and dict(manifest["split_hashes"]) != calc_split_hashes:
        errors.append("split_hashes mismatch against recomputed per-split task SHA-256 hashes.")
    if check_files and check_stdlib and py_files:
        errors.extend(audit_stdlib_imports(py_files))
    leak_report = audit_leakage(manifest, root)
    if leak_report["leaks_detected"] > 0:
        errors.append(f"INV-02 leakage audit failed: {leak_report['leaks_detected']} leak(s) detected.")
    if isinstance(manifest.get("leak_audit"), Mapping) and manifest["leak_audit"].get("leaks_detected") != leak_report["leaks_detected"]:
        errors.append("Recorded leak_audit.leaks_detected does not match live leakage audit.")
    return {
        "valid": not errors, "stage": stage, "manifest_id": manifest.get("manifest_id"),
        "manifest_version": manifest.get("manifest_version"), "manifest_sha256": manifest_sha,
        "errors": errors, "split_counts": actual_counts, "split_hashes": calc_split_hashes, "leak_audit": leak_report,
    }


def _run_oracle(work_dir: Path, test_cmd: str, timeout: int) -> tuple[int, str]:
    tokens = shlex.split(test_cmd)
    if not tokens:
        return 2, "empty test_cmd"
    if tokens[0] in ("python", "python3"):
        tokens[0] = sys.executable
    with tempfile.TemporaryDirectory(prefix="aegl_home_") as iso_home:
        env = os.environ.copy()
        env.update({"CRSI_HOME": iso_home, "HOME": iso_home, "USERPROFILE": iso_home, "PYTHONPATH": str(work_dir), "PYTHONDONTWRITEBYTECODE": "1"})
        proc = subprocess.run(tokens, cwd=str(work_dir), env=env, capture_output=True, text=True, timeout=timeout, check=False)
    return proc.returncode, ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()[:400]


def verify_task_discriminability(task: Mapping[str, Any], bench_root: str | Path, *, timeout: int = 30) -> dict[str, Any]:
    """Verify INV-01: unpatched starter fails oracle, reference patch passes oracle."""
    root, tid, test_cmd = Path(bench_root).resolve(), str(task.get("task_id") or ""), str(task.get("test_cmd") or "").strip()
    starter_dir = _safe_rel_path(root, str(task["starter_dir"]), "starter_dir")
    ref_dir = _safe_rel_path(root, str(task["reference_dir"]), "reference_dir")
    test_file = _safe_rel_path(root, str(task["test_path"]), "test_path")
    t0 = time.monotonic()
    with tempfile.TemporaryDirectory(prefix=f"aegl_disc_{tid}_") as tmp:
        s_dir, r_dir = Path(tmp) / "starter", Path(tmp) / "reference"
        shutil.copytree(starter_dir, s_dir)
        shutil.copy2(test_file, s_dir / test_file.name)
        s_rc, s_out = _run_oracle(s_dir, test_cmd, timeout)
        shutil.copytree(starter_dir, r_dir)
        for src in _iter_task_files(ref_dir):
            dest = r_dir / src.relative_to(ref_dir)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
        shutil.copy2(test_file, r_dir / test_file.name)
        r_rc, r_out = _run_oracle(r_dir, test_cmd, timeout)
    starter_failed, ref_passed = s_rc != 0, r_rc == 0
    disc = starter_failed and ref_passed
    return {
        "task_id": tid, "split": task.get("split"), "starter_exit_code": s_rc, "reference_exit_code": r_rc,
        "starter_failed": starter_failed, "reference_passed": ref_passed, "discriminative": disc,
        "exclusion_code": None if disc else "EXCL_ORACLE_FLAKY", "duration_sec": round(time.monotonic() - t0, 3),
        "starter_excerpt": "" if starter_failed else s_out, "reference_excerpt": "" if ref_passed else r_out,
    }


def verify_suite_discriminability(manifest_path: str | Path, *, timeout: int = 30) -> dict[str, Any]:
    """Run INV-01 discriminability audit across every task in a Stage A manifest."""
    path = Path(manifest_path).resolve()
    results = [verify_task_discriminability(t, path.parent, timeout=timeout) for t in (load_manifest(path).get("tasks") or [])]
    failed = [r for r in results if not r["discriminative"]]
    return {"passed": not failed, "total_tasks": len(results), "discriminative_count": len(results) - len(failed), "excluded_tasks": failed, "results": results}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="crsi-aegl-benchmark", description="AEGL benchmark manifest validator, leakage auditor, and discriminability verifier.")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("validate", "audit-leakage", "verify-discriminability"):
        p = sub.add_parser(name)
        p.add_argument("manifest")
        p.add_argument("--json", action="store_true")
        if name == "validate":
            p.add_argument("--no-min-counts", action="store_true")
        if name == "verify-discriminability":
            p.add_argument("--timeout", type=int, default=30)
    args = parser.parse_args(argv)
    if args.command == "validate":
        res = validate_manifest(args.manifest, enforce_min_counts=not args.no_min_counts)
        print(json.dumps(res, indent=2, sort_keys=True) if args.json else f"VALID={res['valid']} leaks={res['leak_audit'].get('leaks_detected')} errors={len(res['errors'])}" + ("" if res["valid"] else "\n" + "\n".join(f"- {e}" for e in res["errors"])))
        return 0 if res["valid"] else 1
    if args.command == "audit-leakage":
        p = Path(args.manifest).resolve()
        res = audit_leakage(load_manifest(p), p.parent)
        print(json.dumps(res, indent=2, sort_keys=True) if args.json else f"LEAK_AUDIT={res['status']} leaks_detected={res['leaks_detected']}" + ("" if res["leaks_detected"] == 0 else "\n" + "\n".join(f"- [{lk['dimension']}] {lk['detail']}" for lk in res["leaks"])))
        return 0 if res["leaks_detected"] == 0 else 1
    res = verify_suite_discriminability(args.manifest, timeout=args.timeout)
    print(json.dumps(res, indent=2, sort_keys=True) if args.json else f"DISCRIMINABILITY={'passed' if res['passed'] else 'failed'} {res['discriminative_count']}/{res['total_tasks']}")
    return 0 if res["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
