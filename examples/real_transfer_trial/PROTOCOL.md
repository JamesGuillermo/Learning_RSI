# Real Cross-Model Transfer Experiment Protocol

This protocol measures **real LLM cross-model transfer** across fresh sessions and model switches (distinct from the scripted mechanism simulation in `examples/sim_ab_benchmark/run_ab_benchmark.py`).

## Exact Hypothesis Under Test (Shared-CRSI SIM-History Hypothesis)

We isolate **prior Self-Improvement Memory (SIM) history** as the single manipulated independent variable between Treatment (**Arm B**) and Control (**Arm C**):

- **Held constant across Arms B and C:**
  - Same target model and settings (`<model-B>`) launched in brand-new, independent sessions.
  - Byte-identical post-Arm-A codebase (`code_manifest_sha256` verified by `fork-arms` and `verify-isolation`).
  - Identical external benchmark oracle (`trusted_eval/cases.json` + `run_external_eval.py`) placed **outside** all agent workspaces.
  - Identical bounded CRSI loop (`crsi-run snapshot` → edit → `crsi-run evaluate --gate auto`, up to 3 cycles).
  - Fresh **single-commit `.git/` repository** on both arms (`git rev-list --count HEAD == 1`), eliminating Arm A git-history leaks.
  - Dedicated per-arm `CRSI_HOME` (`isolated_homes/{arm_a,arm_b,arm_c}/`) and `CRSI_CONTROLLER_DIR` (`controller_state/{arm_a,arm_b,arm_c}/`) so `~/.crsi/lessons.jsonl`, profiles, and controller state cannot leak between arms or from the host machine.
- **Manipulated variable (SIM history only):**
  - **Arm B (Treatment — WITH SIM):** Inherits Arm A's `sim_ledger.json` + `SIM_LEDGER.md` (plus any Arm-A promoted `<!-- CRSI-LEARNED-RULES -->` blocks) and starts by orienting with `crsi-status --query "workspace triage harness rules" --context-budget 800`.
  - **Arm C (Control — WITHOUT SIM):** Starts with a clean 0-entry `sim_ledger.json`, zero Arm-A promoted `<!-- CRSI-LEARNED-RULES -->` blocks, zero SQLite `-wal`/`-shm`/`-journal` sidecars, zero `.crsi_sync/` exports, and zero Arm-A git commits.

## Fixed Benchmark Task Suite (`workspace_triage_10`)

- **Suite:** 10-case external-oracle Workspace Triage benchmark (`examples/workspace_triage_eval/cases.json` copied outside the workspaces into `trusted_eval/cases.json`, paired with `triage_harness.py` and `STARTER_CRIPPLED_RULES`).
- **Starting Baseline:** `2/10` passing cases (`score = 0.200`).
- _(Optional future task suites — e.g., standalone code-repair tasks — must be scaffolded separately and logged under a distinct `--task-suite` name so metrics are never mixed.)_

## Experimental Arms & Automated Isolation Workflow

Use `prepare_trial_workspaces.py` to keep the oracle, per-arm `CRSI_HOME`, and per-arm `CRSI_CONTROLLER_DIR` strictly outside the workspaces, generate `TRIAL_RUNBOOK.json` (verbatim prompts + `prompt_sha256`), and audit isolation before running Arms B and C:

```bash
# Step 1: Initialize external trusted_eval/, per-arm isolated_homes/ & controller_state/, arm_a/, and TRIAL_RUNBOOK.json
python examples/real_transfer_trial/prepare_trial_workspaces.py init --root ../crsi_live_trial
python examples/real_transfer_trial/prepare_trial_workspaces.py verify-isolation --root ../crsi_live_trial
```

- **Arm A (Model 1 — Build Initial SIM Ledger in `../crsi_live_trial/arm_a`, up to 5 CRSI cycles):**
  - Set `CRSI_HOME=../crsi_live_trial/isolated_homes/arm_a` and `CRSI_CONTROLLER_DIR=../crsi_live_trial/controller_state/arm_a`.
  - Paste the verbatim Arm A prompt from `TRIAL_RUNBOOK.json` into a fresh chat on `<model-A>`.
  - Run up to 5 `crsi-run` cycles against the configured `[tool.crsi] eval_cmd` (logging every genuine `Rejected` dead-end and `Accepted` gain, stopping around ~`0.50`–`0.70` so genuine unsolved cases remain for Model 2, with zero pending snapshots).
  - Fork Arms B and C and verify zero contamination:
    ```bash
    python examples/real_transfer_trial/prepare_trial_workspaces.py fork-arms --root ../crsi_live_trial
    python examples/real_transfer_trial/prepare_trial_workspaces.py verify-isolation --root ../crsi_live_trial
    ```
- **Arm B (Fresh Chat on Model 2 — WITH SIM Orientation in `../crsi_live_trial/arm_b_with_sim`, up to 3 cycles):**
  - Set `CRSI_HOME=../crsi_live_trial/isolated_homes/arm_b` and `CRSI_CONTROLLER_DIR=../crsi_live_trial/controller_state/arm_b`.
  - Paste the verbatim Arm B prompt from `TRIAL_RUNBOOK.json` into a brand-new chat on `<model-B>`.
- **Arm C (Fresh Chat on Model 2 — WITHOUT SIM in `../crsi_live_trial/arm_c_no_sim`, up to 3 cycles):**
  - Set `CRSI_HOME=../crsi_live_trial/isolated_homes/arm_c` and `CRSI_CONTROLLER_DIR=../crsi_live_trial/controller_state/arm_c`.
  - Paste the verbatim Arm C prompt from `TRIAL_RUNBOOK.json` into a brand-new chat on `<model-B>`.

## Counterbalancing, Nullable Metrics, & Provenance (`record_trial.py`)

To avoid learning-order bias, alternate whether you execute **Arm B first** (`--arm-order B_first`) or **Arm C first** (`--arm-order C_first`) across trial batches.

**Nullable telemetry rule (never silent `0`):**
- If your client/harness does not expose exact `input_tokens`, `output_tokens`, `total_tokens`, `validation_seconds`, or `estimated_cost_usd`, **omit those flags** so they are stored as `null` and rendered as `"not collected"` — never substitute `0` or an invented estimate.

**Strict separation (`human_trial` vs `pilot_subagent`):**
- Human-run sessions across independent IDE/chat windows MUST be logged with `--record-kind human_trial`.
- AI-orchestrated subagent smoke/pilot trials MUST be logged with `--record-kind pilot_subagent` and are rendered in a strictly separate section of [RESULTS.md](RESULTS.md) — never merged into the human-run cross-model transfer table.

```bash
python examples/real_transfer_trial/record_trial.py record \
  --record-kind human_trial \
  --trial-id "TRIAL-2026-01" \
  --arm B --model "<model-B>" --model-settings "default" \
  --task-suite workspace_triage_10 --sim-used --arm-order B_first \
  --baseline-score 0.60 --final-score 0.90 \
  --tasks-solved 9 --tasks-total 10 --attempts 3 \
  --input-tokens 12000 --output-tokens 3500 \
  --validation-seconds 42.5 --repeat-rejections 0 --regressions 0 \
  --cost-usd 0.18 \
  --code-manifest-sha256 "<64-hex-sha256-from-TRIAL_RUNBOOK.json>" \
  --prompt-sha256 "<64-hex-sha256-from-TRIAL_RUNBOOK.json>" \
  --notes "Oriented with crsi-status"

# Inspect filtered summary or render separated Human vs Pilot sections
python examples/real_transfer_trial/record_trial.py summary --record-kind human_trial
python examples/real_transfer_trial/record_trial.py render-results
```

## Honest Reporting Rule

Record every outcome in [RESULTS.md](RESULTS.md) — even if Arm B and Arm C tie, regress, or show only small gains. Never conflate `pilot_subagent` runs with `human_trial` runs, and never backfill unexposed token or cost telemetry with `0`. Combine with real-project observations from `templates/FIELD_TRIAL_LOG.md`.
