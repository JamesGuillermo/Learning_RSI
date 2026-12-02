"""1-command contaminant-free workspace scaffolder & Arm B/C cloner for live cross-model trials.

Addresses two key methodological controls:
1. Keeps the benchmark oracle (`cases.json` + `run_external_eval.py`) and controller session
   store (`controller_state/`) OUTSIDE the agent-writable workspace directories.
2. Forks Arm A's post-checkpoint workspace into two independent, SHA-256-verified byte-identical
   project copies (`arm_b_with_sim/` vs `arm_c_no_sim/`) so ONLY the SIM ledger differs.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any

from crsi_kit.init_project import bootstrap_project
from crsi_kit.sim_store import init_ledger, load_ledger

REPO_ROOT = Path(__file__).resolve().parents[2]
TRIAGE_SRC = REPO_ROOT / "examples" / "workspace_triage_eval"

STARTER_CRIPPLED_RULES = {
    "app_routes": [
        {"keywords": ["gmail", "send reply", "forward"], "target_app": "gmail", "category": "outbound_email", "priority": "high"},
        {"keywords": ["google doc", "gdocs"], "target_app": "gdocs", "category": "doc_summary", "priority": "low"},
        {"keywords": ["google sheet", "spreadsheet"], "target_app": "gsheets", "category": "sheet_update", "priority": "medium"},
    ],
    "approval_keywords": ["delete"],
    "default_result": {
        "target_app": "gdocs",
        "category": "general",
        "requires_approval": False,
        "priority": "low",
    },
}

SIM_ARTIFACTS = {
    "sim_ledger.json",
    "SIM_LEDGER.md",
    ".crsi_index.sqlite",
    ".crsi_events.jsonl",
    ".crsi_eval_cache.json",
    ".crsi_state.json",
    ".crsi_worktree_state.json",
}


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _git_init_and_commit(repo: Path, message: str) -> None:
    if not shutil.which("git"):
        return
    cmds = [
        ["git", "init"],
        ["git", "config", "user.email", "trial@example.com"],
        ["git", "config", "user.name", "CRSI Trial"],
        ["git", "add", "."],
        ["git", "commit", "-m", message],
    ]
    for cmd in cmds:
        subprocess.run(cmd, cwd=repo, check=True, capture_output=True)


def _code_manifest(workspace: Path) -> dict[str, str]:
    manifest: dict[str, str] = {}
    for path in sorted(workspace.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        rel = path.relative_to(workspace).as_posix()
        top = rel.split("/", 1)[0]
        if top in {".git", "__pycache__", ".crsi_backups", ".crsi_worktrees", ".ruff_cache"}:
            continue
        if rel in SIM_ARTIFACTS:
            continue
        manifest[rel] = _sha256_file(path)
    return manifest


def init_trial_root(root_dir: str | Path, *, overwrite: bool = False) -> dict[str, Any]:
    """Create `trusted_eval/`, `controller_state/`, and `arm_a/` inside `root_dir`."""
    root = Path(root_dir).resolve()
    if root.exists():
        if not overwrite:
            raise FileExistsError(f"Trial root already exists: {root} (pass --overwrite to recreate)")
        shutil.rmtree(root)

    trusted_dir = root / "trusted_eval"
    ctrl_dir = root / "controller_state"
    arm_a = root / "arm_a"
    trusted_dir.mkdir(parents=True)
    ctrl_dir.mkdir(parents=True)
    arm_a.mkdir(parents=True)

    # Copy immutable benchmark cases into external trusted_eval/
    shutil.copy2(TRIAGE_SRC / "cases.json", trusted_dir / "cases.json")
    (trusted_dir / "run_external_eval.py").write_text(
        '"""External read-only benchmark oracle evaluating current working directory against ../trusted_eval/cases.json."""\n'
        "from __future__ import annotations\n"
        "import importlib.util, json, pathlib, sys\n\n"
        "ORACLE_DIR = pathlib.Path(__file__).resolve().parent\n"
        "CAND_DIR = pathlib.Path.cwd().resolve()\n"
        "spec = importlib.util.spec_from_file_location('_cand_triage', CAND_DIR / 'triage_harness.py')\n"
        "if spec is None or spec.loader is None:\n"
        "    raise SystemExit('Missing triage_harness.py in candidate workspace')\n"
        "mod = importlib.util.module_from_spec(spec)\n"
        "spec.loader.exec_module(mod)\n"
        "cases = json.loads((ORACLE_DIR / 'cases.json').read_text(encoding='utf-8'))\n"
        "rules = mod.load_rules(CAND_DIR / 'harness_rules.json')\n"
        "passed = 0\n"
        "failures = []\n"
        "for case in cases:\n"
        "    pred = mod.classify_task(case['text'], rules)\n"
        "    if pred == case['expected']:\n"
        "        passed += 1\n"
        "    else:\n"
        "        failures.append({'id': case['id'], 'expected': case['expected'], 'predicted': pred})\n"
        "total = len(cases)\n"
        "score = round(passed / total, 4) if total else 0.0\n"
        "print(json.dumps({'score': score, 'passed': passed, 'total': total, "
        "'summary': f'{passed}/{total} cases passed (score={score:.3f})', 'failures': failures}))\n",
        encoding="utf-8",
    )

    # Populate Arm A starter project
    shutil.copy2(TRIAGE_SRC / "triage_harness.py", arm_a / "triage_harness.py")
    (arm_a / "harness_rules.json").write_text(
        json.dumps(STARTER_CRIPPLED_RULES, indent=2) + "\n",
        encoding="utf-8",
    )
    py_posix = sys.executable.replace("\\", "/")
    eval_posix = (trusted_dir / "run_external_eval.py").as_posix()
    ext_eval_cmd = f'"{py_posix}" "{eval_posix}"'
    escaped_toml_cmd = ext_eval_cmd.replace('"', '\\"')
    (arm_a / "pyproject.toml").write_text(
        f'[project]\nname = "crsi-live-trial"\nversion = "0.1.0"\n\n[tool.crsi]\neval_cmd = "{escaped_toml_cmd}"\n',
        encoding="utf-8",
    )
    bootstrap_project(arm_a, ide="all")
    _git_init_and_commit(arm_a, "Initialize Arm A trial baseline")

    return {
        "trial_root": str(root),
        "arm_a_dir": str(arm_a),
        "trusted_eval_dir": str(trusted_dir),
        "controller_dir": str(ctrl_dir),
        "recommended_eval_cmd": ext_eval_cmd,
    }


def fork_arms_from_arm_a(root_dir: str | Path, *, overwrite: bool = False) -> dict[str, Any]:
    """Clone `arm_a/` into byte-identical `arm_b_with_sim/` and `arm_c_no_sim/` (differing ONLY in SIM memory)."""
    root = Path(root_dir).resolve()
    arm_a = root / "arm_a"
    if not arm_a.is_dir():
        raise FileNotFoundError(f"Arm A workspace not found at {arm_a}. Run `init` first.")
    for pending in (".crsi_state.json", ".crsi_worktree_state.json"):
        if (arm_a / pending).exists():
            raise RuntimeError(f"Arm A has a pending session ({pending}). Finish or abort it before forking Arms B and C.")

    arm_b = root / "arm_b_with_sim"
    arm_c = root / "arm_c_no_sim"
    for target in (arm_b, arm_c):
        if target.exists():
            if not overwrite:
                raise FileExistsError(f"Target arm directory already exists: {target} (pass --overwrite to replace)")
            shutil.rmtree(target)

    def _ignore_ephemeral(_src: str, names: list[str]) -> set[str]:
        return {n for n in names if n in {"__pycache__", ".crsi_backups", ".crsi_worktrees", ".ruff_cache"}}

    shutil.copytree(arm_a, arm_b, ignore=_ignore_ephemeral)
    shutil.copytree(arm_a, arm_c, ignore=_ignore_ephemeral)

    # Strip all SIM history from Arm C and initialize a clean 0-entry ledger
    for artifact in SIM_ARTIFACTS:
        (arm_c / artifact).unlink(missing_ok=True)
    init_ledger(arm_c, project_name="arm_c_no_sim")
    if shutil.which("git") and (arm_c / ".git").is_dir():
        subprocess.run(["git", "add", "sim_ledger.json", "SIM_LEDGER.md"], cwd=arm_c, check=False, capture_output=True)
        subprocess.run(
            ["git", "commit", "-m", "Reset SIM ledger for no-SIM control arm"],
            cwd=arm_c,
            check=False,
            capture_output=True,
        )

    manifest_b = _code_manifest(arm_b)
    manifest_c = _code_manifest(arm_c)
    if manifest_b != manifest_c:
        raise RuntimeError("Code parity check failed between Arm B and Arm C!")

    entries_b = len(load_ledger(arm_b / "sim_ledger.json").get("entries", []))
    entries_c = len(load_ledger(arm_c / "sim_ledger.json").get("entries", []))
    report = {
        "trial_root": str(root),
        "arm_b_dir": str(arm_b),
        "arm_c_dir": str(arm_c),
        "arm_b_sim_entries": entries_b,
        "arm_c_sim_entries": entries_c,
        "code_files_verified": len(manifest_b),
        "code_manifests_identical": True,
        "code_manifest_sha256": hashlib.sha256(
            json.dumps(manifest_b, sort_keys=True).encode("utf-8")
        ).hexdigest(),
    }
    (root / "fork_verification.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def _build_cli() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Prepare contaminant-free Arm A/B/C cross-model trial workspaces.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Create external trusted_eval/, controller_state/, and arm_a/ workspace")
    p_init.add_argument("--root", required=True, help="Target directory outside this repo (e.g. ../crsi_live_trial)")
    p_init.add_argument("--overwrite", action="store_true")

    p_fork = sub.add_parser("fork-arms", help="Fork completed arm_a/ into identical arm_b_with_sim/ and arm_c_no_sim/")
    p_fork.add_argument("--root", required=True, help="Trial root directory created by `init`")
    p_fork.add_argument("--overwrite", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_cli().parse_args(argv)
    if args.command == "init":
        print(json.dumps(init_trial_root(args.root, overwrite=args.overwrite), indent=2))
        return 0
    if args.command == "fork-arms":
        print(json.dumps(fork_arms_from_arm_a(args.root, overwrite=args.overwrite), indent=2))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
