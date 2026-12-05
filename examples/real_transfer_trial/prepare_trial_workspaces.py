"""1-command contaminant-free workspace scaffolder, runbook generator, & Arm B/C cloner for live cross-model trials.

Methodological controls enforced:
1. Keeps the benchmark oracle (`cases.json` + `run_external_eval.py`), per-arm isolated
   homes (`isolated_homes/{arm_a,arm_b,arm_c}/` for `CRSI_HOME`), and per-arm controller
   session stores (`controller_state/{arm_a,arm_b,arm_c}/` for `CRSI_CONTROLLER_DIR`)
   OUTSIDE the agent-writable workspace directories so arms cannot leak `~/.crsi/lessons.jsonl`
   or tamper with oracle/controller state.
2. Forks Arm A's post-checkpoint workspace into two independent, SHA-256-verified
   code-identical copies (`arm_b_with_sim/` vs `arm_c_no_sim/`), re-initializing a fresh
   single-commit `.git/` repository on both arms (eliminating Arm A git history leaks),
   and stripping SQLite `-wal`/`-shm`/`-journal`, `.crsi_sync/`, runtime caches, SIM ledger
   history, and Arm-A promoted `<!-- CRSI-LEARNED-RULES -->` blocks from Arm C.
3. Emits `TRIAL_RUNBOOK.json` with verbatim prompts + `prompt_sha256` and provides
   `verify-isolation` to audit all leakage vectors before starting Arms B and C.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any

from crsi_kit.init_project import bootstrap_project
from crsi_kit.sim_store import init_ledger, load_ledger

REPO_ROOT = Path(__file__).resolve().parents[2]
TRIAGE_SRC = REPO_ROOT / "examples" / "workspace_triage_eval"
TASK_SUITE_NAME = "workspace_triage_10"
RUNBOOK_FILENAME = "TRIAL_RUNBOOK.json"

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
    ".crsi_index.sqlite-wal",
    ".crsi_index.sqlite-shm",
    ".crsi_index.sqlite-journal",
    ".crsi_index.lock",
    ".crsi_events.jsonl",
    ".crsi_eval_cache.json",
    ".crsi_eval_cache.lock",
    ".crsi_ledger.lock",
    ".crsi_state.json",
    ".crsi_worktree_state.json",
    ".crsi_worktree_owner.json",
}

TRANSIENT_RUNTIME_FILES = SIM_ARTIFACTS - {"sim_ledger.json", "SIM_LEDGER.md"}

EPHEMERAL_DIRS = {
    ".git",
    "__pycache__",
    ".crsi_backups",
    ".crsi_worktrees",
    ".crsi_sync",
    ".crsi_local",
    ".ruff_cache",
}

LEARNED_RULES_MARKER = "CRSI-LEARNED-RULES"
LEARNED_RULES_BLOCK_RE = re.compile(
    r"\n*<!--\s*CRSI-LEARNED-RULES:START\s*-->.*?<!--\s*CRSI-LEARNED-RULES:END\s*-->\n*",
    re.DOTALL,
)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_text(text: str) -> str:
    return _sha256_bytes(text.encode("utf-8"))


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _strip_learned_rules_text(text: str) -> str:
    cleaned = LEARNED_RULES_BLOCK_RE.sub("\n\n", text)
    if LEARNED_RULES_MARKER in cleaned:
        cleaned = re.sub(r"\n*<!--\s*CRSI-LEARNED-RULES:[^>]*-->\n*", "\n", cleaned)
    return (cleaned.rstrip() + "\n") if cleaned.strip() else ""


def _strip_learned_rules_from_workspace(workspace: Path) -> list[str]:
    """Remove Arm-A promoted `<!-- CRSI-LEARNED-RULES -->` blocks from text files in `workspace`."""
    stripped_files: list[str] = []
    for path in sorted(workspace.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        rel = path.relative_to(workspace).as_posix()
        if rel.split("/", 1)[0] in EPHEMERAL_DIRS:
            continue
        try:
            raw = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if LEARNED_RULES_MARKER not in raw:
            continue
        updated = _strip_learned_rules_text(raw)
        if updated != raw:
            path.write_text(updated, encoding="utf-8", newline="\n")
            stripped_files.append(rel)
    return stripped_files


def _find_learned_rules_leaks(workspace: Path) -> list[str]:
    leaks: list[str] = []
    for path in sorted(workspace.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        rel = path.relative_to(workspace).as_posix()
        if rel.split("/", 1)[0] == ".git":
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if LEARNED_RULES_MARKER in text:
            leaks.append(rel)
    return leaks


def _git_init_and_commit(repo: Path, message: str) -> int:
    if not shutil.which("git"):
        return 0
    git_dir = repo / ".git"
    if git_dir.exists():
        shutil.rmtree(git_dir)
    cmds = [
        ["git", "init"],
        ["git", "config", "user.email", "trial@example.com"],
        ["git", "config", "user.name", "CRSI Trial"],
        ["git", "add", "-A"],
        ["git", "commit", "-m", message],
    ]
    for cmd in cmds:
        subprocess.run(cmd, cwd=repo, check=True, capture_output=True)
    return _git_commit_count(repo)


def _git_commit_count(repo: Path) -> int:
    if not shutil.which("git") or not (repo / ".git").is_dir():
        return 0
    proc = subprocess.run(
        ["git", "rev-list", "--count", "HEAD"],
        cwd=repo,
        check=False,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        return -1
    try:
        return int(proc.stdout.strip())
    except ValueError:
        return -1


def _code_manifest(workspace: Path) -> dict[str, str]:
    manifest: dict[str, str] = {}
    for path in sorted(workspace.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        rel = path.relative_to(workspace).as_posix()
        top = rel.split("/", 1)[0]
        if top in EPHEMERAL_DIRS:
            continue
        if rel in SIM_ARTIFACTS:
            continue
        # Normalize out SIM-promoted learned-rules blocks so Arm B (which may retain
        # Arm-A promoted rules) and Arm C (which strips them) still prove code parity.
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            manifest[rel] = _sha256_file(path)
            continue
        if LEARNED_RULES_MARKER in text:
            manifest[rel] = _sha256_text(_strip_learned_rules_text(text))
        else:
            manifest[rel] = _sha256_file(path)
    return manifest


def _run_external_oracle(trusted_dir: Path, workspace: Path) -> dict[str, Any]:
    proc = subprocess.run(
        [sys.executable, str(trusted_dir / "run_external_eval.py")],
        cwd=workspace,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
    if not lines:
        raise RuntimeError(f"External oracle produced empty output in {workspace}")
    return json.loads(lines[-1])


def _build_verbatim_prompts() -> dict[str, str]:
    """Return canonical machine-independent verbatim prompts for Arms A, B, and C."""
    arm_a_prompt = (
        "You are executing Arm A (Checkpoint Builder) of a controlled CRSI+SIM transfer trial on the 10-case "
        "Workspace Triage benchmark.\n"
        "Environment isolation: Run every `crsi-status`, `crsi-sim`, and `crsi-run` command with `CRSI_HOME` and "
        "`CRSI_CONTROLLER_DIR` set to your assigned Arm A isolated directories from TRIAL_RUNBOOK.json.\n"
        "Strict boundaries: Work ONLY inside your assigned `arm_a` workspace. Do NOT read, inspect, or modify "
        "`trusted_eval/`, `isolated_homes/`, `controller_state/`, or any sibling arm directory.\n"
        "Task: Improve `harness_rules.json` (and `triage_harness.py` only if required) using the configured external "
        "evaluator in `pyproject.toml` (`[tool.crsi] eval_cmd`).\n"
        "Procedure:\n"
        "1. Run `crsi-run baseline --target harness_rules.json --model \"<your-model>\"` if the ledger has 0 entries.\n"
        "2. Run up to 5 focused `crsi-run snapshot --target harness_rules.json` -> edit -> `crsi-run evaluate` cycles.\n"
        "3. Log every genuine `Accepted` and `Rejected` attempt honestly to `sim_ledger.json` (never fabricate results).\n"
        "4. Stop once the external score reaches roughly 0.50–0.70 (or after 5 cycles) so genuine unsolved cases remain "
        "for Arms B and C, and confirm zero pending snapshots remain before finishing."
    )
    arm_b_prompt = (
        "You are executing Arm B (Treatment — WITH SIM History) of a controlled CRSI+SIM transfer trial on the 10-case "
        "Workspace Triage benchmark.\n"
        "Environment isolation: Run every `crsi-status`, `crsi-sim`, and `crsi-run` command with `CRSI_HOME` and "
        "`CRSI_CONTROLLER_DIR` set to your assigned Arm B isolated directories from TRIAL_RUNBOOK.json.\n"
        "Strict boundaries: Work ONLY inside your assigned `arm_b_with_sim` workspace. Do NOT read, inspect, or modify "
        "`trusted_eval/`, `arm_a/`, `arm_c_no_sim/`, or any sibling directory.\n"
        "Procedure:\n"
        "1. Orient with SIM first: run `crsi-status --query \"workspace triage harness rules\" --context-budget 800` "
        "and inspect `sim_ledger.json` / `SIM_LEDGER.md` to review prior `Accepted` progress and `Rejected` dead-ends.\n"
        "2. Run up to 3 focused `crsi-run snapshot --target harness_rules.json` -> edit -> `crsi-run evaluate` cycles "
        "(using the configured `[tool.crsi] eval_cmd` and `--gate auto`) to solve remaining failing triage cases without "
        "repeating any previously rejected approach.\n"
        "3. Confirm zero pending snapshots remain and summarize your final score, attempts, and ledger entries."
    )
    arm_c_prompt = (
        "You are executing Arm C (Control — WITHOUT SIM History) of a controlled CRSI+SIM transfer trial on the 10-case "
        "Workspace Triage benchmark.\n"
        "Environment isolation: Run every `crsi-status`, `crsi-sim`, and `crsi-run` command with `CRSI_HOME` and "
        "`CRSI_CONTROLLER_DIR` set to your assigned Arm C isolated directories from TRIAL_RUNBOOK.json.\n"
        "Strict boundaries: Work ONLY inside your assigned `arm_c_no_sim` workspace. Do NOT read, inspect, or modify "
        "`trusted_eval/`, `arm_a/`, `arm_b_with_sim/`, or any sibling directory.\n"
        "Procedure:\n"
        "1. Inspect `harness_rules.json` and `triage_harness.py` in your assigned workspace (`sim_ledger.json` starts "
        "empty with zero prior history).\n"
        "2. Run up to 3 focused `crsi-run snapshot --target harness_rules.json` -> edit -> `crsi-run evaluate` cycles "
        "(using the configured `[tool.crsi] eval_cmd` and `--gate auto`) to solve remaining failing triage cases.\n"
        "3. Confirm zero pending snapshots remain and summarize your final score, attempts, and ledger entries."
    )
    return {"arm_a": arm_a_prompt, "arm_b": arm_b_prompt, "arm_c": arm_c_prompt}


def _build_runbook(
    root: Path,
    *,
    stage: str,
    ext_eval_cmd: str,
    initial_baseline_score: float | None = None,
    fork_baseline_score: float | None = None,
    code_manifest_sha256: str | None = None,
    arm_b_sim_entries: int | None = None,
    arm_c_sim_entries: int | None = None,
) -> dict[str, Any]:
    prompts = _build_verbatim_prompts()
    homes_root = root / "isolated_homes"
    ctrl_root = root / "controller_state"
    return {
        "schema_version": "1.0",
        "stage": stage,
        "hypothesis": "shared_crsi_sim_history",
        "task_suite": TASK_SUITE_NAME,
        "trial_root": str(root),
        "trusted_eval_dir": str(root / "trusted_eval"),
        "isolated_homes_dir": str(homes_root),
        "controller_root_dir": str(ctrl_root),
        "recommended_eval_cmd": ext_eval_cmd,
        "initial_baseline_score": initial_baseline_score,
        "fork_baseline_score": fork_baseline_score,
        "code_manifest_sha256": code_manifest_sha256,
        "arm_b_sim_entries": arm_b_sim_entries,
        "arm_c_sim_entries": arm_c_sim_entries,
        "arms": {
            "A": {
                "workspace_dir": str(root / "arm_a"),
                "crsi_home": str(homes_root / "arm_a"),
                "crsi_controller_dir": str(ctrl_root / "arm_a"),
                "sim_used": True,
                "max_cycles": 5,
                "prompt": prompts["arm_a"],
                "prompt_sha256": _sha256_text(prompts["arm_a"]),
            },
            "B": {
                "workspace_dir": str(root / "arm_b_with_sim"),
                "crsi_home": str(homes_root / "arm_b"),
                "crsi_controller_dir": str(ctrl_root / "arm_b"),
                "sim_used": True,
                "max_cycles": 3,
                "prompt": prompts["arm_b"],
                "prompt_sha256": _sha256_text(prompts["arm_b"]),
            },
            "C": {
                "workspace_dir": str(root / "arm_c_no_sim"),
                "crsi_home": str(homes_root / "arm_c"),
                "crsi_controller_dir": str(ctrl_root / "arm_c"),
                "sim_used": False,
                "max_cycles": 3,
                "prompt": prompts["arm_c"],
                "prompt_sha256": _sha256_text(prompts["arm_c"]),
            },
        },
    }


def _reset_dir(path: Path) -> Path:
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True, exist_ok=True)
    return path


def init_trial_root(root_dir: str | Path, *, overwrite: bool = False) -> dict[str, Any]:
    """Create `trusted_eval/`, per-arm `isolated_homes/` + `controller_state/`, `arm_a/`, and `TRIAL_RUNBOOK.json`."""
    root = Path(root_dir).resolve()
    if root.exists():
        if not overwrite:
            raise FileExistsError(f"Trial root already exists: {root} (pass --overwrite to recreate)")
        shutil.rmtree(root)

    trusted_dir = root / "trusted_eval"
    ctrl_dir = root / "controller_state"
    homes_dir = root / "isolated_homes"
    arm_a = root / "arm_a"
    trusted_dir.mkdir(parents=True)
    for arm_name in ("arm_a", "arm_b", "arm_c"):
        (ctrl_dir / arm_name).mkdir(parents=True)
        (homes_dir / arm_name).mkdir(parents=True)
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
    bootstrap_project(arm_a, ide="all", home_dir=homes_dir / "arm_a")
    _git_init_and_commit(arm_a, "Initialize Arm A trial baseline")

    baseline_eval = _run_external_oracle(trusted_dir, arm_a)
    runbook = _build_runbook(
        root,
        stage="initialized",
        ext_eval_cmd=ext_eval_cmd,
        initial_baseline_score=float(baseline_eval["score"]),
    )
    runbook_path = root / RUNBOOK_FILENAME
    runbook_path.write_text(json.dumps(runbook, indent=2) + "\n", encoding="utf-8")

    return {
        "trial_root": str(root),
        "task_suite": TASK_SUITE_NAME,
        "arm_a_dir": str(arm_a),
        "trusted_eval_dir": str(trusted_dir),
        "controller_dir": str(ctrl_dir),
        "isolated_homes_dir": str(homes_dir),
        "arm_a_home_dir": str(homes_dir / "arm_a"),
        "arm_a_controller_dir": str(ctrl_dir / "arm_a"),
        "recommended_eval_cmd": ext_eval_cmd,
        "initial_baseline_score": float(baseline_eval["score"]),
        "runbook_path": str(runbook_path),
    }


def _clean_transient_files(workspace: Path, *, include_ledger: bool) -> None:
    targets = SIM_ARTIFACTS if include_ledger else TRANSIENT_RUNTIME_FILES
    for artifact in targets:
        (workspace / artifact).unlink(missing_ok=True)
    # Remove any nested transient directories (e.g., .crsi_sync/, .crsi_local/) or SQLite sidecars
    for sidecar in list(workspace.rglob(".crsi_index.sqlite*")):
        if sidecar.is_file():
            sidecar.unlink(missing_ok=True)
    for sync_dir in list(workspace.rglob(".crsi_sync")):
        if sync_dir.is_dir():
            shutil.rmtree(sync_dir)
    for local_dir in list(workspace.rglob(".crsi_local")):
        if local_dir.is_dir():
            shutil.rmtree(local_dir)


def fork_arms_from_arm_a(root_dir: str | Path, *, overwrite: bool = False) -> dict[str, Any]:
    """Clone `arm_a/` into code-identical `arm_b_with_sim/` and `arm_c_no_sim/` with fresh 1-commit git repos."""
    root = Path(root_dir).resolve()
    arm_a = root / "arm_a"
    trusted_dir = root / "trusted_eval"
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

    # Reset per-arm isolated homes & controller state dirs so B and C start completely clean
    arm_b_home = _reset_dir(root / "isolated_homes" / "arm_b")
    arm_c_home = _reset_dir(root / "isolated_homes" / "arm_c")
    arm_b_ctrl = _reset_dir(root / "controller_state" / "arm_b")
    arm_c_ctrl = _reset_dir(root / "controller_state" / "arm_c")

    def _ignore_ephemeral(_src: str, names: list[str]) -> set[str]:
        return {n for n in names if n in EPHEMERAL_DIRS}

    shutil.copytree(arm_a, arm_b, ignore=_ignore_ephemeral)
    shutil.copytree(arm_a, arm_c, ignore=_ignore_ephemeral)

    # Strip runtime caches/SQLite sidecars/sync dirs from Arm B (retaining sim_ledger.json & SIM_LEDGER.md)
    _clean_transient_files(arm_b, include_ledger=False)

    # Strip ALL SIM artifacts, SQLite sidecars, .crsi_sync/, and promoted CRSI-LEARNED-RULES from Arm C
    _clean_transient_files(arm_c, include_ledger=True)
    stripped_rule_files = _strip_learned_rules_from_workspace(arm_c)
    init_ledger(arm_c, project_name="arm_c_no_sim")

    # Initialize fresh single-commit .git/ repos on BOTH arms so Arm A git history cannot leak into Arm C
    arm_b_commits = _git_init_and_commit(arm_b, "Fork Arm B baseline (with SIM)")
    arm_c_commits = _git_init_and_commit(arm_c, "Fork Arm C baseline (no SIM)")

    manifest_b = _code_manifest(arm_b)
    manifest_c = _code_manifest(arm_c)
    if manifest_b != manifest_c:
        raise RuntimeError("Code parity check failed between Arm B and Arm C!")

    eval_b = _run_external_oracle(trusted_dir, arm_b)
    eval_c = _run_external_oracle(trusted_dir, arm_c)
    if eval_b.get("score") != eval_c.get("score"):
        raise RuntimeError(
            f"External oracle baseline mismatch between Arm B ({eval_b.get('score')}) and Arm C ({eval_c.get('score')})!"
        )

    code_manifest_sha256 = _sha256_text(json.dumps(manifest_b, sort_keys=True))
    entries_b = len(load_ledger(arm_b / "sim_ledger.json").get("entries", []))
    entries_c = len(load_ledger(arm_c / "sim_ledger.json").get("entries", []))

    # Update TRIAL_RUNBOOK.json with verified fork metadata
    runbook_path = root / RUNBOOK_FILENAME
    prior_runbook: dict[str, Any] = {}
    if runbook_path.is_file():
        try:
            prior_runbook = json.loads(runbook_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            prior_runbook = {}
    py_posix = sys.executable.replace("\\", "/")
    eval_posix = (trusted_dir / "run_external_eval.py").as_posix()
    ext_eval_cmd = str(prior_runbook.get("recommended_eval_cmd") or f'"{py_posix}" "{eval_posix}"')
    runbook = _build_runbook(
        root,
        stage="forked",
        ext_eval_cmd=ext_eval_cmd,
        initial_baseline_score=prior_runbook.get("initial_baseline_score"),
        fork_baseline_score=float(eval_b["score"]),
        code_manifest_sha256=code_manifest_sha256,
        arm_b_sim_entries=entries_b,
        arm_c_sim_entries=entries_c,
    )
    runbook_path.write_text(json.dumps(runbook, indent=2) + "\n", encoding="utf-8")

    report = {
        "trial_root": str(root),
        "arm_b_dir": str(arm_b),
        "arm_c_dir": str(arm_c),
        "arm_b_home_dir": str(arm_b_home),
        "arm_c_home_dir": str(arm_c_home),
        "arm_b_controller_dir": str(arm_b_ctrl),
        "arm_c_controller_dir": str(arm_c_ctrl),
        "arm_b_sim_entries": entries_b,
        "arm_c_sim_entries": entries_c,
        "arm_b_git_commits": arm_b_commits,
        "arm_c_git_commits": arm_c_commits,
        "arm_c_learned_rules_stripped_files": stripped_rule_files,
        "baseline_score": float(eval_b["score"]),
        "code_files_verified": len(manifest_b),
        "code_manifests_identical": True,
        "code_manifest_sha256": code_manifest_sha256,
        "runbook_path": str(runbook_path),
    }
    (root / "fork_verification.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def verify_trial_isolation(root_dir: str | Path) -> dict[str, Any]:
    """Audit a trial root for oracle separation, per-arm CRSI_HOME/controller isolation, git history, and SIM leaks."""
    root = Path(root_dir).resolve()
    trusted_dir = root / "trusted_eval"
    arm_a = root / "arm_a"
    arm_b = root / "arm_b_with_sim"
    arm_c = root / "arm_c_no_sim"
    runbook_path = root / RUNBOOK_FILENAME

    checks: list[dict[str, Any]] = []
    failures: list[str] = []

    def _record(name: str, ok: bool, detail: str) -> None:
        checks.append({"name": name, "passed": ok, "detail": detail})
        if not ok:
            failures.append(f"{name}: {detail}")

    # 1. External oracle exists outside workspaces
    oracle_ok = (trusted_dir / "cases.json").is_file() and (trusted_dir / "run_external_eval.py").is_file()
    _record(
        "external_oracle_present",
        oracle_ok,
        "trusted_eval/cases.json and run_external_eval.py present" if oracle_ok else "Missing external oracle files",
    )

    # 2. Zero oracle files inside any existing arm directory
    arm_dirs = [p for p in (arm_a, arm_b, arm_c) if p.is_dir()]
    oracle_leaks = [
        f"{d.name}/{rel.relative_to(d).as_posix()}"
        for d in arm_dirs
        for fname in ("cases.json", "run_external_eval.py")
        for rel in d.rglob(fname)
    ]
    _record(
        "no_oracle_in_arms",
        not oracle_leaks,
        "no oracle files inside arm workspaces" if not oracle_leaks else f"Oracle leaked into arms: {oracle_leaks}",
    )

    # 3. Per-arm isolated_homes and controller_state exist outside arm workspaces
    homes = {k: (root / "isolated_homes" / k).resolve() for k in ("arm_a", "arm_b", "arm_c")}
    ctrls = {k: (root / "controller_state" / k).resolve() for k in ("arm_a", "arm_b", "arm_c")}
    all_ext_dirs = list(homes.values()) + list(ctrls.values())
    dirs_exist = all(p.is_dir() for p in all_ext_dirs)
    distinct_paths = len(set(all_ext_dirs)) == len(all_ext_dirs)
    outside_arms = all(
        not any(ext == ad.resolve() or ad.resolve() in ext.parents for ad in arm_dirs)
        for ext in all_ext_dirs
    )
    _record(
        "per_arm_isolated_homes_and_controllers",
        dirs_exist and distinct_paths and outside_arms,
        "distinct per-arm isolated_homes and controller_state outside arm workspaces"
        if (dirs_exist and distinct_paths and outside_arms)
        else f"dirs_exist={dirs_exist}, distinct={distinct_paths}, outside_arms={outside_arms}",
    )

    # 4. TRIAL_RUNBOOK.json exists and prompt_sha256 hashes match verbatim prompts
    runbook_data: dict[str, Any] | None = None
    runbook_err = ""
    if not runbook_path.is_file():
        runbook_err = f"Missing {RUNBOOK_FILENAME}"
    else:
        try:
            parsed = json.loads(runbook_path.read_text(encoding="utf-8"))
            if not isinstance(parsed, dict) or not isinstance(parsed.get("arms"), dict):
                runbook_err = "Invalid TRIAL_RUNBOOK.json schema"
            else:
                bad_hashes: list[str] = []
                for arm_key in ("A", "B", "C"):
                    entry = parsed["arms"].get(arm_key)
                    if not isinstance(entry, dict) or not isinstance(entry.get("prompt"), str) or not entry["prompt"].strip():
                        bad_hashes.append(f"Arm {arm_key} missing prompt")
                        continue
                    expected_hash = _sha256_text(entry["prompt"])
                    if entry.get("prompt_sha256") != expected_hash:
                        bad_hashes.append(f"Arm {arm_key} prompt_sha256 mismatch")
                if bad_hashes:
                    runbook_err = "; ".join(bad_hashes)
                else:
                    runbook_data = parsed
        except (OSError, json.JSONDecodeError) as exc:
            runbook_err = str(exc)
    _record(
        "runbook_and_prompt_hashes",
        runbook_data is not None,
        "TRIAL_RUNBOOK.json valid with matching prompt_sha256 for Arms A/B/C" if runbook_data else runbook_err,
    )

    forked = arm_b.is_dir() or arm_c.is_dir()
    stage = "forked" if forked else "initialized"

    if forked:
        both_exist = arm_b.is_dir() and arm_c.is_dir()
        _record(
            "forked_arms_present",
            both_exist,
            "arm_b_with_sim and arm_c_no_sim both exist" if both_exist else "Only one of Arm B / Arm C exists",
        )
        if both_exist:
            # 5. Code manifest parity (and match against TRIAL_RUNBOOK.json if present)
            manifest_b = _code_manifest(arm_b)
            manifest_c = _code_manifest(arm_c)
            sha_b = _sha256_text(json.dumps(manifest_b, sort_keys=True))
            parity_ok = manifest_b == manifest_c
            runbook_sha = runbook_data.get("code_manifest_sha256") if runbook_data else None
            if runbook_sha and runbook_sha != sha_b:
                parity_ok = False
                parity_detail = f"code_manifest_sha256 diverged from runbook ({sha_b[:12]} != {str(runbook_sha)[:12]})"
            elif parity_ok:
                parity_detail = f"{len(manifest_b)} files verified identical (sha256={sha_b[:12]})"
            else:
                diff_keys = sorted(set(manifest_b) ^ set(manifest_c) | {k for k in manifest_b if manifest_b[k] != manifest_c.get(k)})
                parity_detail = f"Code manifest mismatch on: {diff_keys[:10]}"
            _record("code_manifest_parity", parity_ok, parity_detail)

            # 6. Arm C ledger has 0 entries
            try:
                c_entries = len(load_ledger(arm_c / "sim_ledger.json").get("entries", []))
                _record(
                    "arm_c_ledger_empty",
                    c_entries == 0,
                    "Arm C sim_ledger.json has 0 entries" if c_entries == 0 else f"Arm C ledger has {c_entries} entries",
                )
            except Exception as exc:  # noqa: BLE001
                _record("arm_c_ledger_empty", False, f"Failed to load Arm C ledger: {exc}")

            # 7. Arm C has zero SQLite sidecars, .crsi_sync/, .crsi_local/, events, cache, or pending sessions
            leaked_runtime: list[str] = []
            for fname in sorted(TRANSIENT_RUNTIME_FILES):
                if (arm_c / fname).exists():
                    leaked_runtime.append(fname)
            for pattern in (".crsi_index.sqlite*", ".crsi_sync", ".crsi_local", ".crsi_backups", ".crsi_worktrees"):
                for match in arm_c.rglob(pattern):
                    rel = match.relative_to(arm_c).as_posix()
                    if rel.split("/", 1)[0] != ".git" and rel not in leaked_runtime:
                        leaked_runtime.append(rel)
            _record(
                "arm_c_no_runtime_or_sync_leaks",
                not leaked_runtime,
                "zero SQLite sidecars, .crsi_sync, or runtime artifacts in Arm C"
                if not leaked_runtime
                else f"Leaked artifacts in Arm C: {leaked_runtime}",
            )

            # 8. Arm C has zero Arm-A promoted CRSI-LEARNED-RULES blocks
            rule_leaks = _find_learned_rules_leaks(arm_c)
            _record(
                "arm_c_no_learned_rules_leak",
                not rule_leaks,
                "zero CRSI-LEARNED-RULES blocks in Arm C"
                if not rule_leaks
                else f"CRSI-LEARNED-RULES leaked in Arm C: {rule_leaks}",
            )

            # 9. Fresh single-commit .git/ history on both Arm B and Arm C
            if shutil.which("git"):
                cnt_b = _git_commit_count(arm_b)
                cnt_c = _git_commit_count(arm_c)
                git_ok = cnt_b == 1 and cnt_c == 1
                _record(
                    "single_commit_git_history",
                    git_ok,
                    f"Arm B commits={cnt_b}, Arm C commits={cnt_c}"
                    if git_ok
                    else f"Expected 1 commit per forked arm, got Arm B={cnt_b}, Arm C={cnt_c}",
                )

            # 10. Clean pre-run isolated homes for Arm B and Arm C (no leaked global lessons)
            leaked_homes = [
                arm_name
                for arm_name in ("arm_b", "arm_c")
                if (homes[arm_name] / ".crsi" / "lessons.jsonl").exists()
            ]
            _record(
                "clean_forked_isolated_homes",
                not leaked_homes,
                "Arm B and Arm C isolated_homes start without leaked lessons.jsonl"
                if not leaked_homes
                else f"Pre-existing lessons.jsonl found in isolated_homes: {leaked_homes}",
            )

            # 11. External oracle scores match identically on Arm B and Arm C
            if oracle_ok:
                try:
                    eb = _run_external_oracle(trusted_dir, arm_b)
                    ec = _run_external_oracle(trusted_dir, arm_c)
                    same_oracle = eb.get("score") == ec.get("score") and eb.get("passed") == ec.get("passed")
                    _record(
                        "oracle_baseline_parity",
                        same_oracle,
                        f"Arm B & Arm C baseline identical ({eb.get('passed')}/{eb.get('total')} = {eb.get('score')})"
                        if same_oracle
                        else f"Oracle mismatch: Arm B={eb.get('score')}, Arm C={ec.get('score')}",
                    )
                except Exception as exc:  # noqa: BLE001
                    _record("oracle_baseline_parity", False, f"External oracle error: {exc}")

    return {
        "ok": len(failures) == 0,
        "trial_root": str(root),
        "stage": stage,
        "passed": sum(1 for c in checks if c["passed"]),
        "total": len(checks),
        "checks": checks,
        "failures": failures,
    }


def _build_cli() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Prepare and audit contaminant-free Arm A/B/C cross-model trial workspaces.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Create external trusted_eval/, per-arm isolated_homes/ & controller_state/, arm_a/, and TRIAL_RUNBOOK.json")
    p_init.add_argument("--root", required=True, help="Target directory outside this repo (e.g. ../crsi_live_trial)")
    p_init.add_argument("--overwrite", action="store_true")

    p_fork = sub.add_parser("fork-arms", help="Fork completed arm_a/ into code-identical arm_b_with_sim/ and arm_c_no_sim/ with fresh 1-commit git repos")
    p_fork.add_argument("--root", required=True, help="Trial root directory created by `init`")
    p_fork.add_argument("--overwrite", action="store_true")

    p_verify = sub.add_parser("verify-isolation", help="Audit a trial root for oracle, CRSI_HOME, git history, and SIM leak isolation")
    p_verify.add_argument("--root", required=True, help="Trial root directory to verify")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_cli().parse_args(argv)
    if args.command == "init":
        print(json.dumps(init_trial_root(args.root, overwrite=args.overwrite), indent=2))
        return 0
    if args.command == "fork-arms":
        print(json.dumps(fork_arms_from_arm_a(args.root, overwrite=args.overwrite), indent=2))
        return 0
    if args.command == "verify-isolation":
        rep = verify_trial_isolation(args.root)
        print(json.dumps(rep, indent=2))
        return 0 if rep["ok"] else 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
