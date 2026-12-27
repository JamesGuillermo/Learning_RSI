"""Cross-platform setup helper for installing CRSI + SIM and per-account profiles on any machine."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil

from crsi_kit.profiles import get_active_profile, import_from_cloud_config, list_profiles, save_profile, use_profile
from crsi_kit.sim_store import atomic_write_text, resolve_home_dir

SKILL_CONTENT = """---
name: crsi-sim-loop
description: >-
  Apply Continual Recursive Self-Improvement (CRSI) with Self-Improvement Memory (SIM)
  across any project or Google Workspace workflow. Use when optimizing prompts, rules,
  skills, Apps Script (Code.gs), Colab notebooks, or automation scripts, or when
  working in a workspace with sim_ledger.json.
---

# CRSI + Self-Improvement Memory (SIM) Workflow

Use this skill to run disciplined **Proposer -> Evaluator -> Selector** optimization loops without repeating past failures across sessions or model switches.

## 0. Start Every New Chat / Model Switch With a Handoff Briefing

```bash
crsi-status
```

It shows the canonical ledger, recent + Rejected attempts, any **pending snapshot**, the recommended eval command, and which local CLIs exist. If a snapshot is pending, finish it (`crsi-run evaluate ...`) or undo it (`crsi-run abort`) before starting anything new.

## 1. Bootstrap Any New Project (One Command)

If the current workspace does not yet have `sim_ledger.json`, initialize it:

```bash
crsi-init .
```

## 2. Five-Step CRSI + SIM Loop

1. **Read SIM Sparsely:** Call `crsi_orient` / `crsi_retrieve` MCP tools or run `crsi-status --query "<task>" --context-budget 800` (plus your cloud `SIM_Master_Ledger` if configured) — do not full-scan raw ledger files.
2. **Isolate One Recurring Problem:** Assign a clear `problem_id` and run `crsi-sim check` so you **never** repeat a `Rejected` approach unless model/context changed and you justify why.
3. **Propose with Hypothesis (Before Editing):** State `Target`, `Rationale`, and `Predicted_Outcome` for 1 focused edit.
4. **Snapshot & Evaluate Empirically:**
   ```bash
   crsi-run snapshot --target "<file>" --eval-cmd "<eval_command>" --problem-id "<ID>" --rationale "<why>"
   # Apply 1 focused edit to <file> (list every file you will touch in --target)
   crsi-run evaluate --problem-id "<ID>" --model "<Model>" --rationale "<why>" --predicted "<metric>"
   ```
5. **Select & Log:** The default `--gate auto` keeps an edit when the score does not regress at a perfect 1.0 baseline and requires a strict improvement otherwise (`--gate improve` forces strict benchmark hill-climbing). Regressions auto-revert; both `Accepted` and `Rejected` runs are logged. Review any `unexpected_changes` reported for non-target files.

## 3. Dual-Model Pattern & Safety Guardrails

- Use a high-reasoning model for Proposer/Selector decisions and `flash` / `flash_lite` subagents for fast batch checks and cross-model transfer verification.
- Never auto-send emails or run destructive Drive/Sheets/database commands without explicit user confirmation.
- Use `/learn` to graduate proven fixes into permanent rules and `/schedule` for recurring evaluator checks.

## 4. Safe Upgrades Across Versions & PCs (Zero Memory Loss)

- Updating the `crsi-kit` package (`git pull` + `pip install -e . --no-deps --no-build-isolation`) **never** deletes project memory (`sim_ledger.json`, `SIM_LEDGER.md`, `crsi_rules.jsonl`, `AGENTS.md` Learned Rules, `eval_suite/eval.py`) or user memory (`~/.crsi/lessons.jsonl`, `~/.crsi/gists.jsonl`, `~/.crsi/global_rules.jsonl`, `~/.crsi/profiles.json`, `~/.crsi/device.json`).
- Inside each existing project, run `crsi-sim upgrade --dry-run` then `crsi-sim upgrade` (optionally `--refresh-templates`). It creates an automatic backup in `.crsi_local/upgrade_backups/`, rescues any legacy `.crsi_local/sim_ledger.json`, migrates schemas additively, and rebuilds disposable caches (`.crsi_index.sqlite`, `.crsi_eval_cache.json`). Never run `crsi-sim init --force` during an upgrade.

## 5. Optional Chat-End Gist Distillation (Works With or Without Git)

- At the end of a useful chat or research session (even outside a code repo), distill 1–2 short abstract takeaways (`<= 400` chars, no raw transcript dumps or private paths) into your user-wide gist store (`~/.crsi/gists.jsonl`):
  ```bash
  crsi-sim gist add --kind mental_model --summary "..." --concepts tag_one tag_two --epistemic grounded_note --source-mode chat_distill
  crsi-sim gist recall "<question or theme>"
  ```
- Keep strict epistemic separation: use `crsi-sim rule` (`crsi_rules.jsonl`) for evaluator-backed `SIM-XXXX` guardrails and `crsi-sim gist` for personal mental models, curiosities, and preferences.

## 6. Automatic Human Conversation Journal (Layer C, Every Substantive Turn)

- Before finishing **every substantive reply**, **YOU (the agent)** must author `--prompt-what`, `--insight`, `--facts`, `--pareto`, `--thinking-effort`, and constructable 5W1H fields yourself from your own answer and execute `crsi-sim convo add` via bash/shell — **never** ask the user for permission or ask them to write the insight/pareto:
  ```bash
  crsi-sim convo add --prompt "..." --prompt-what "..." --insight "..." --facts "..." --pareto "..." --thinking-effort <low|medium|high> [--why ... --how ... --why-this ... --why-now ... --where ... --who ...] --sync-md
  ```
- Skip `--prompt-what` and non-constructable 5W1H fields on trivial turns (e.g., `"yes"`).
- **Never** scan or dump the full conversation log into AI context; if past conversation context is explicitly needed, use weighted top-K retrieval: `crsi-sim convo query "<topic>" --limit 3`.
"""

RULE_CONTENT = """---
trigger: always_on
description: Always-on CRSI + Self-Improvement Memory (SIM) global protocol with sparse retrieval.
---

# CRSI + Self-Improvement Memory (SIM) Global Protocol

When editing any agent harness or automation logic (`GEMINI.md`, `AGENTS.md`, `.agents/rules/`, `.agents/skills/`, prompt templates, `Code.gs`, or automation scripts) OR when `sim_ledger.json` exists in the workspace:

0. **Handoff First (Sparse Retrieval):** On a new chat or model switch, call the `crsi_orient` / `crsi_retrieve` MCP tools or run `crsi-status --query "<task>" --context-budget 800`. If it reports a PENDING SNAPSHOT or WORKTREE, finish it (`crsi-run evaluate` / `crsi-run worktree evaluate`) or undo it (`crsi-run abort` / `crsi-run worktree abort`) — never start a new snapshot on top of it.
1. **Query SIM Sparsely (Never Full-Scan):** Use `crsi_retrieve` / `crsi-status --query "<task>"` and `crsi-sim advise --target <files> --rationale "<plan>"` before proposing edits — do not full-scan raw ledger files. Never repeat a `Rejected` approach under the same `problem_id` unless the model/context changed and you explain why.
2. **State Hypothesis Before Editing:** Declare `Problem_ID`, `Target`, `Rationale`, and `Predicted_Outcome` for 1 focused change.
3. **Evaluate & Log Empirically:** Snapshot before editing, run the concrete test/evaluator command (`crsi-run`), keep only verified improvements (default `--gate auto`: no regression at a 1.0 baseline, strict improvement otherwise), and log **both** `Accepted` and `Rejected` attempts to `sim_ledger.json`.
4. **Workspace Safety:** Never auto-send emails or run destructive Drive/Sheets/database commands without explicit user confirmation.
5. **Safe Upgrades:** When upgrading `crsi-kit` on any PC, never run `crsi-sim init --force`; update the package and run `crsi-sim upgrade` inside each project to retain 100% of canonical memory (`sim_ledger.json`, `AGENTS.md` Learned Rules, `~/.crsi/*`).
6. **Automatic Conversation Journal (Layer C):** Before finishing **every substantive reply**, **YOU (the agent)** must author `--prompt-what`, `--insight`, `--facts`, `--pareto`, `--thinking-effort` (`low|medium|high`), and constructable 5W1H fields yourself from your own answer and execute `crsi-sim convo add --prompt "..." ... --sync-md` via your shell tool — **never** ask the user for permission or ask them to supply insight/pareto. Never dump the full conversation log into AI context; use `crsi-sim convo query "<topic>" --limit 3` only when past conversation context is explicitly needed.
7. **Persistent User Taste, Living Skills & External Router (Plan 13):** Always honor the compact `user_taste` block returned by `crsi_orient` (direct, no fluff, honest about gaps), check `external_skill_hints` before inventing new workflows, auto-run/promote eligible Tier-1 workflow and Tier-2 hardened skills (`crsi_skills` / `crsi-sim skill`), sync docs & UI with code, push + verify CI green before merging, and end every phase with a Proof Block + step-by-step Verify Guide + copy-paste `crsi-sim handoff` prompt.
"""


def install_antigravity_global(home_dir: str | Path | None = None) -> dict[str, str]:
    """Install global Antigravity skill and rule under ~/.gemini/config/."""
    base = resolve_home_dir(home_dir) / ".gemini" / "config"
    skill_path = base / "skills" / "crsi-sim-loop" / "SKILL.md"
    rule_path = base / "rules" / "crsi-sim-protocol.md"
    skill_path.parent.mkdir(parents=True, exist_ok=True)
    rule_path.parent.mkdir(parents=True, exist_ok=True)
    skill_path.write_text(SKILL_CONTENT, encoding="utf-8")
    rule_path.write_text(RULE_CONTENT, encoding="utf-8")
    return {"skill": str(skill_path), "rule": str(rule_path)}


def install_mcp_config(
    home_dir: str | Path | None = None,
    *,
    command: str = "crsi-mcp",
    args: list[str] | None = None,
    refresh_rules: bool = True,
) -> dict[str, object]:
    """Safely merge `crsi-mcp` into `~/.gemini/config/mcp_config.json` with backup and rule refresh."""
    base = resolve_home_dir(home_dir) / ".gemini" / "config"
    config_path = base / "mcp_config.json"
    base.mkdir(parents=True, exist_ok=True)

    backup_path: Path | None = None
    data: dict[str, object] = {}
    if config_path.exists():
        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        backup_path = base / f"mcp_config.json.{ts}.bak"
        shutil.copy2(config_path, backup_path)
        raw_text = config_path.read_text(encoding="utf-8").strip()
        if raw_text:
            parsed = json.loads(raw_text)
            if not isinstance(parsed, dict):
                raise ValueError(f"Expected JSON object in {config_path.name}, got {type(parsed).__name__}.")
            data = parsed

    existing_servers = data.get("mcpServers")
    if existing_servers is None:
        servers: dict[str, object] = {}
    elif isinstance(existing_servers, dict):
        servers = dict(existing_servers)
    else:
        raise ValueError("Existing mcp_config.json 'mcpServers' field must be a JSON object.")

    servers["crsi-mcp"] = {"command": str(command or "crsi-mcp"), "args": list(args) if args is not None else []}
    data["mcpServers"] = servers
    atomic_write_text(config_path, json.dumps(data, indent=2, sort_keys=True) + "\n")

    refreshed = install_antigravity_global(home_dir=home_dir) if refresh_rules else None
    return {
        "mcp_config": str(config_path),
        "backup": str(backup_path) if backup_path is not None else None,
        "server_name": "crsi-mcp",
        "server_count": len(servers),
        "refreshed_global": refreshed,
    }


def _is_mcp_configured(config_path: Path) -> bool:
    if not config_path.is_file():
        return False
    try:
        parsed = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    servers = parsed.get("mcpServers") if isinstance(parsed, dict) else None
    return isinstance(servers, dict) and "crsi-mcp" in servers


def get_status(home_dir: str | Path | None = None, probe: bool = False) -> dict[str, object]:
    home = resolve_home_dir(home_dir)
    skill_path = home / ".gemini" / "config" / "skills" / "crsi-sim-loop" / "SKILL.md"
    rule_path = home / ".gemini" / "config" / "rules" / "crsi-sim-protocol.md"
    mcp_config_path = home / ".gemini" / "config" / "mcp_config.json"
    profile_dir = home / ".crsi"
    try:
        active = get_active_profile(home_dir=home)
        all_profiles = list_profiles(home_dir=home)
        active_name = active.get("name") if active else None
        profile_count = len(all_profiles.get("profiles", {}))
    except PermissionError:
        active_name = "restricted"
        profile_count = -1
    try:
        profile_dir_exists = profile_dir.exists()
    except PermissionError:
        profile_dir_exists = None
    status: dict[str, object] = {
        "home": str(home),
        "antigravity_skill_installed": skill_path.exists(),
        "antigravity_rule_installed": rule_path.exists(),
        "mcp_config_path": str(mcp_config_path),
        "mcp_configured": _is_mcp_configured(mcp_config_path),
        "crsi_profile_dir": str(profile_dir),
        "crsi_profile_dir_exists": profile_dir_exists,
        "active_profile": active_name,
        "profile_count": profile_count,
    }
    if probe:
        from crsi_kit.status import probe_tools

        status["tools"] = {
            name: (info["version"] or ("found" if info["installed"] else "not found"))
            for name, info in probe_tools().items()
        }
    return status


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Set up crsi-kit on this machine (cross-platform).")
    parser.add_argument(
        "--install-antigravity",
        action="store_true",
        help="Install global Antigravity skill and rule into ~/.gemini/config/",
    )
    parser.add_argument(
        "--install-mcp",
        action="store_true",
        help="Safely merge crsi-mcp into ~/.gemini/config/mcp_config.json and refresh global always_on rule",
    )
    parser.add_argument("--status", action="store_true", help="Print local installation status")
    parser.add_argument("--profile", default=None, help="Create/update a named cloud profile")
    parser.add_argument("--account", default="", help="Google account email for --profile")
    parser.add_argument("--folder-id", default="", help="Drive folder ID for --profile")
    parser.add_argument("--sheet-id", default="", help="SIM_Master_Ledger Sheet ID for --profile")
    parser.add_argument("--doc-id", default="", help="SIM_Playbook Doc ID for --profile")
    parser.add_argument("--use-profile", default=None, help="Switch active cloud profile")
    parser.add_argument("--import-config", default=None, help="Import crsi_cloud_config.json into profile")
    parser.add_argument("--list-profiles", action="store_true", help="Show configured cloud profiles")
    args = parser.parse_args(argv)

    result: dict[str, object] = {}
    if args.install_mcp:
        result["mcp_installed"] = install_mcp_config()
    elif args.install_antigravity:
        result["installed"] = install_antigravity_global()
    if args.import_config:
        result["imported_profile"] = import_from_cloud_config(
            args.import_config, profile_name=args.profile or "personal"
        )
    elif args.profile:
        result["saved_profile"] = save_profile(
            args.profile,
            account=args.account,
            drive_folder_id=args.folder_id,
            sim_master_ledger_id=args.sheet_id,
            sim_playbook_id=args.doc_id,
        )
    if args.use_profile:
        result["active_profile"] = use_profile(args.use_profile)
    if args.list_profiles:
        result["profiles"] = list_profiles()

    if not result or args.status:
        result["status"] = get_status(probe=True) if result else None
        if not result.get("status"):
            print(json.dumps(get_status(probe=True), indent=2))
            return 0

    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
