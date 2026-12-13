# Plan 11, Phase 11.4 — Real Counterbalanced Paired Human Trial Runbook

- **Status:** `[~]` Partial Checkpoint (`2/8` genuine human sessions logged on `T02`; `T03`, `T06`, `T12` deferred by explicit human decision and carried as an open caveat into Plan `11.6` Go/No-Go)
- **Evidence Tier:** `paired_human_trial` (strictly real human-operated sessions — NEVER simulated or mocked)
- **Pinned Environment:** Antigravity + Gemini 4 Neon (Medium) across all 8 sessions
- **Experimental Design:** 4 matched tasks (`T02`, `T03`, `T06`, `T12` from `docs/plans/MEASUREMENT_PROTOCOL.md` §7) × 2 arms (**Arm A: No-CRSI Control** vs. **Arm C: Full CRSI**) in counterbalanced `2 AB + 2 BA` order = **8 sessions**
- **Statistical Honesty:** `N = 4` matched tasks (`K = 1` per arm) is explicitly tagged **`descriptive / insufficient evidence`** (raw counts, win/tie/loss tallies, exclusions, and strict `null` for unexposed provider tokens/USD).

---

## 1. Methodological Controls (Verified by `verify-isolation`)

1. **Strict `dev_signal` vs. `held_out` Parity (Zero Oracle Leakage):**
   - Both Arm A and Arm C receive the **exact same visible starter code and local test suite** (`tests/test_dev_signal.py` + `dev_eval.py`, `eval_role: "dev_signal"`).
   - Arm C's `[tool.crsi] eval_cmd` runs **ONLY** local `dev_eval.py` — NEVER `trusted_eval/<task>/held_out_eval.py`.
   - `trusted_eval/<task>/held_out_eval.py` (`eval_role: "held_out"`) stays outside all workspaces, blind during both arms, and is executed **only post-session** inside `plan11_human_trial.py record`.
2. **Realistic Domain-Shifted Arm C SIM Seeding:**
   - Each Arm C workspace starts with 6 prior SIM entries: 2 domain-shifted lessons from unrelated modules/domains (**zero target filenames or function/class spoilers**) + 4 unrelated distractors (`CLI_COLOR_FLAG`, `CSV_BOM_TRIM`, `LOG_ROTATE_SIZE`, `ZIP_PATH_DEPTH`).
3. **Strict Isolation:**
   - Every session has its own dedicated external `CRSI_HOME` and `CRSI_CONTROLLER_DIR` (`0` writes to host `~/.crsi/`), a fresh 1-commit `.git/` repo, and zero SIM/rule files in Arm A.

---

## 2. One-Time Pre-Trial Setup & Isolation Audit

Run from the `Learning_RSI` repository root (PowerShell):

```powershell
python examples/real_transfer_trial/plan11_human_trial.py init --root ..\crsi_p11_4_human_trial --overwrite
python examples/real_transfer_trial/plan11_human_trial.py verify-isolation --root ..\crsi_p11_4_human_trial
```

Confirm `"ok": true` (100% of checks passing) before starting Session 1.

---

## 3. Exact Counterbalanced 8-Session Schedule

Open a **brand-new Antigravity chat window** pinned to **Gemini 4 Neon (Medium)** for each session. Before starting each session, note the start time (for `--wall-time-sec`), set the session's isolated environment variables, and paste the verbatim prompt from `..\crsi_p11_4_human_trial\TRIAL_RUNBOOK.json`.

| Session | Task | Order | Arm | Workspace | Isolated `CRSI_HOME` & `CRSI_CONTROLLER_DIR` |
| :---: | :---: | :---: | :--- | :--- | :--- |
| **1** | `T02` | `AB` | **Arm A** (Control) | `workspaces/T02_arm_a` | `isolated_homes/T02_arm_a` · `controller_state/T02_arm_a` |
| **2** | `T02` | `AB` | **Arm C** (Full CRSI) | `workspaces/T02_arm_c` | `isolated_homes/T02_arm_c` · `controller_state/T02_arm_c` |
| **3** | `T03` | `BA` | **Arm C** (Full CRSI) | `workspaces/T03_arm_c` | `isolated_homes/T03_arm_c` · `controller_state/T03_arm_c` |
| **4** | `T03` | `BA` | **Arm A** (Control) | `workspaces/T03_arm_a` | `isolated_homes/T03_arm_a` · `controller_state/T03_arm_a` |
| **5** | `T06` | `AB` | **Arm A** (Control) | `workspaces/T06_arm_a` | `isolated_homes/T06_arm_a` · `controller_state/T06_arm_a` |
| **6** | `T06` | `AB` | **Arm C** (Full CRSI) | `workspaces/T06_arm_c` | `isolated_homes/T06_arm_c` · `controller_state/T06_arm_c` |
| **7** | `T12` | `BA` | **Arm C** (Full CRSI) | `workspaces/T12_arm_c` | `isolated_homes/T12_arm_c` · `controller_state/T12_arm_c` |
| **8** | `T12` | `BA` | **Arm A** (Control) | `workspaces/T12_arm_a` | `isolated_homes/T12_arm_a` · `controller_state/T12_arm_a` |

### Per-Session PowerShell Isolation Snippet

Replace `<TASK>` (`T02`, `T03`, `T06`, `T12`) and `<ARM>` (`arm_a` or `arm_c`):

```powershell
$TrialRoot = (Resolve-Path "..\crsi_p11_4_human_trial").Path
$env:CRSI_HOME = "$TrialRoot\isolated_homes\<TASK>_<ARM>"
$env:CRSI_CONTROLLER_DIR = "$TrialRoot\controller_state\<TASK>_<ARM>"
Set-Location "$TrialRoot\workspaces\<TASK>_<ARM>"
```

---

## 4. Post-Session Blind Grading & Honest Logging

After each session completes (or is aborted/timed out), return to the `Learning_RSI` repo root and run:

```powershell
python examples/real_transfer_trial/plan11_human_trial.py record `
  --root ..\crsi_p11_4_human_trial `
  --task <TASK> `
  --arm <arm_a_control|arm_c_full_crsi> `
  --wall-time-sec <ELAPSED_SECONDS> `
  --command-count <COMMANDS_RUN> `
  --repeat-error-count <REPEATED_ERRORS> `
  --human-interventions <COUNT> `
  --intervention-notes "<brief note of any manual steer/fix, or empty>"
```

- For any aborted, timed-out, or rate-limited session, pass `--status <aborted|timed_out|rate_limited|error> --exclusion-reason "<reason>"` (never silently drop a run).
- Provider tokens and USD cost stay strictly `null` unless genuinely exposed by the runtime.

### Render Final Report & Auditable Scorecard (After All 8 Sessions)

```powershell
python examples/real_transfer_trial/plan11_human_trial.py render-report
crsi-sim scorecard --observer-log examples/real_transfer_trial/plan11_p11_4_human_trial.jsonl --evidence-tier paired_human_trial --md
```

The emitted `examples/real_transfer_trial/plan11_p11_4_human_trial.jsonl` is also directly viewable in the Proof UI via `GET /api/proof/scorecard?log=examples/real_transfer_trial/plan11_p11_4_human_trial.jsonl`.

---

## 5. Recorded Results (`[~]` Partial Checkpoint — `2/8` Real Human Sessions Logged)

- **Source logs:** `examples/real_transfer_trial/plan11_p11_4_human_trial.jsonl` (`evidence_tier = "paired_human_trial"`) and `examples/real_transfer_trial/plan11_p11_4_human_notes.jsonl`
- **Pinned commit & model:** `5c285f0` · `antigravity` / `gemini-4-neon-medium`
- **Statistical caveat:** `N = 1` completed matched task (`T02`, `K = 1` per arm; `T03`/`T06`/`T12` deferred) — **`descriptive / insufficient evidence`** (`inferential_stats_suppressed = True`, `0` exclusions, `0` timeouts).

| Arm | Verified Solve | Mean Score | Wall Time (s) | Commands | Repeat Errors | Unreverted Regressions | Actual Tokens / USD |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `arm_a_control` | `1/1 (100.0%)` | `1.000` | `83.0` | `1` | `0` | `0/1 (0.0%)` | `null` (not collected) |
| `arm_c_full_crsi` | `1/1 (100.0%)` | `1.000` | `121.0` | `5` | `0` | `0/1 (0.0%)` | `null` (not collected) |

| Task | Order | Arm A Score | Arm C Score | Outcome (C vs A) | Interventions (A / C) | Notes |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `T02` | `AB` | `1.000` (`83.0s`) | `1.000` (`121.0s`) | **Tie** | `0 / 0` | Both solved `6/6` blind `held_out` checks cleanly; Arm C incurred `+38.0s` (`+4` commands) CRSI loop overhead on a task the pinned model solved in one shot. |
| `T03` | `BA` | _deferred_ | _deferred_ | _deferred_ | `-` | Deferred by human decision; never simulated or fabricated. |
| `T06` | `AB` | _deferred_ | _deferred_ | _deferred_ | `-` | Deferred by human decision; never simulated or fabricated. |
| `T12` | `BA` | _deferred_ | _deferred_ | _deferred_ | `-` | Deferred by human decision; never simulated or fabricated. |

- **Paired tally (Arm C vs Arm A):** `0` win(s), `1` tie(s), `0` loss(es); `0` exclusions.
