# Real Self-Hosting & Cross-Model Transfer Results

## 1. Real Self-Hosting Evidence (`Learning_RSI` v0.7.0 → v0.8.5 Dogfooding Trace)

Starting in **v0.7.0 Phase 0** and continuing through every **v0.8.0–v0.8.5** hardening phase, every change to `crsi-kit` itself was routed through `crsi-run` (`snapshot` / `worktree`), guarded by native `eval_suite/eval.py`, and enforced by a strict Git `pre-commit` hook (`crsi-sim log-check --staged --strict`):

- **Real failures caught, auto-discarded, and logged (never hidden):**
  - `SIM-0008` (`Baseline`, `0.000`): Caught `unittest discover -s tests -t .` `ImportError` because `tests/` has no `__init__.py` — immediately switched to `PYTHONPATH=<cwd>` isolation without `-t .`.
  - `SIM-0010` (`Rejected`, `1.000 -> 0.000`): Caught worktree `PYTHONPATH` import leak + missing `shutil` import inside an isolated Git worktree; automatically discarded the worktree with **zero residue** in main (`SIM-0011`, `SIM-0012`).
  - `SIM-0025` (`Accepted`): Caught that root `.gitignore` excluded `sim_ledger.json` / `SIM_LEDGER.md`, blocking cross-device `git pull` memory transfer; fixed and enabled `test_hygiene.py` privacy scanning on the committed ledger.
  - `SIM-0034` (`Rejected`, `1.000 -> 0.667`): During v0.8.0 Phase 2, caught a wrong keyword argument (`force_python_fallback` vs `use_fts5`) in the new test; auto-discarded the worktree cleanly and passed on retry (`SIM-0035`).
  - `SIM-0036` (`Rejected`, `1.000 -> 0.667`): During v0.8.0 Phase 3, caught that putting the standalone English preposition `"on"` in `_POLARITY_AXES` caused a polarity false-negative on `"orders table"`; auto-discarded, refined to explicit `"turn on"` / `"switch on"` phrases, and passed cleanly (`SIM-0037`).
- **Real harness self-improvement:**
  - `SIM-0030` (`Accepted`, 198 ms Tier 1 `harness_eval`): Graduated 3 proven lessons (`SIM-0018`, `SIM-0023`, `SIM-0024`) into `Learning_RSI/AGENTS.md` via `crsi-sim promote` inside a guarded `crsi-run snapshot`.
- **Dogfooding coverage since Phase 0:** Verify anytime with `crsi-sim log-check --coverage` (`100.0%`).
- **Risk advisor & temporal ML holdout calibration:** Verify anytime with `crsi-sim calibrate`.

---

## 2. Live Human-Run Cross-Model Transfer Trial (Protocol in `PROTOCOL.md`)

_Status: `_Pending_` — No human-run cross-model sessions (`record_kind = human_trial`) have been logged yet. Run isolated Arms A / B / C via `prepare_trial_workspaces.py` + `record_trial.py record --record-kind human_trial` and re-render with `record_trial.py render-results`._

| Arm | Model | SIM Used? | Tasks Solved | Tokens | Attempts | Val Time (s) | Repeat Failures | Regressions | Cost / Verified Change |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Arm A** (Checkpoint) | `<model-A>` | Build ledger | _Pending_ | _Pending_ | _Pending_ | _Pending_ | _Pending_ | _Pending_ | _Pending_ |
| **Arm B** (Treatment) | `<model-B>` | Yes (`crsi-status` + SIM) | _Pending_ | _Pending_ | _Pending_ | _Pending_ | _Pending_ | _Pending_ | _Pending_ |
| **Arm C** (Control) | `<model-B>` | No (0-entry ledger) | _Pending_ | _Pending_ | _Pending_ | _Pending_ | _Pending_ | _Pending_ | _Pending_ |

---

## 3. AI-Orchestrated Pilot Observations (`record_kind = pilot_subagent`)

> **Methodological Separation Notice:** Entries below were orchestrated by an AI coordinator launching isolated subagents against the 10-case external-oracle Workspace Triage suite (`workspace_triage_10`). They verify end-to-end isolation, runbook determinism, and honest nullable telemetry (`not collected` for unexposed tokens/cost) and are **never merged** into the Human-Run Cross-Model Transfer Trial table above. **`v0.9.2` is NOT yet fully verified or finished by a human tester** — Phase 5 (`human_trial` + Go/No-Go) remains pending.

| Arm | Runs | Avg Tasks Solved | Tokens | Avg Attempts | Avg Val Time (s) | Total Repeat Failures | Total Regressions | Cost / Verified Change |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Arm A** | 2 | 5.5/10 (55%) | not collected | 5.0 | 0.88 | 0 | 0 | not collected |
| **Arm B** | 2 | 7.0/10 (70%) | not collected | 3.0 | 0.47 | 0 | 0 | not collected |
| **Arm C** | 2 | 6.5/10 (65%) | not collected | 3.0 | 0.53 | 2 | 0 | not collected |

### Pilot Run Provenance Log

| Trial ID | Arm | Model | Settings | Suite | SIM Used | Order | Baseline -> Final | Solved | Attempts | Val Time (s) | Tokens | Cost (USD) | Repeat Rejects | Regressions | Code SHA | Prompt SHA |
| :--- | :---: | :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| PILOT-N1-20261205 | **Arm A** | subagent-pro | subagent:pro | workspace_triage_10 | Yes | B_first | 0.200 -> 0.400 | 4/10 | 5 | 0.65 | not collected | not collected | 0 | 0 | not collected | `9c00be40b8da` |
| PILOT-N1-20261205 | **Arm B** | subagent-flash | subagent:flash | workspace_triage_10 | Yes | B_first | 0.400 -> 0.400 | 4/10 | 3 | 0.34 | not collected | not collected | 0 | 0 | `c04fe026b970` | `410587a37ed5` |
| PILOT-N1-20261205 | **Arm C** | subagent-flash | subagent:flash | workspace_triage_10 | No | B_first | 0.400 -> 0.400 | 4/10 | 3 | 0.44 | not collected | not collected | 2 | 0 | `c04fe026b970` | `9e1314754f9e` |
| PILOT-N2-20261207 | **Arm A** | subagent-pro | subagent:pro | workspace_triage_10 | Yes | C_first | 0.200 -> 0.700 | 7/10 | 5 | 1.11 | not collected | not collected | 0 | 0 | not collected | `9c00be40b8da` |
| PILOT-N2-20261207 | **Arm B** | subagent-flash | subagent:flash | workspace_triage_10 | Yes | C_first | 0.700 -> 1.000 | 10/10 | 3 | 0.59 | not collected | not collected | 0 | 0 | `5b334599d490` | `410587a37ed5` |
| PILOT-N2-20261207 | **Arm C** | subagent-flash | subagent:flash | workspace_triage_10 | No | C_first | 0.700 -> 0.900 | 9/10 | 3 | 0.61 | not collected | not collected | 0 | 0 | `5b334599d490` | `9e1314754f9e` |

### Key Pilot Findings (`PILOT-N2-20261207` — `v0.9.2` Pre-Human Dry-Run, `C_first`)

- **Isolation verified (`12/12` `verify-isolation` checks):** Counterbalanced `C_first` order with byte-identical post-Arm-A code (`5b334599d490`), single-commit `.git/` repos, dedicated `CRSI_HOME`/`CRSI_CONTROLLER_DIR` per arm, and identical `7/10` (`0.700`) baselines (`CASE-04`, `CASE-05`, `CASE-06` remaining).
- **SIM transfer edge (`10/10` vs `9/10`, `3/3` Accepted vs `2/3` Accepted):** Arm B oriented on Arm A's 6-entry ledger (`3` Accepted, `2` Rejected `SIM-0003`/`SIM-0004`), avoided both dead-ends, and solved all 3 remaining cases (`10/10 = 1.000`, `0` Rejected, `0` regressions). Arm C started with a 0-entry ledger, solved `CASE-04` and `CASE-05`, and missed `CASE-06` (`9/10 = 0.900`, `1` Rejected auto-reverted, `0` regressions).
- **Status caveat:** This is an AI-orchestrated `pilot_subagent` dry-run only; **`v0.9.2` is not yet verified or finished by a human tester** (live `human_trial` remains pending in Section 2).

### Key Pilot Findings (`PILOT-N1-20261205`)

- **Isolation verified (`12/12` `verify-isolation` checks):** Per-arm `CRSI_HOME` directories recorded `5 / 3 / 3` lessons inside `isolated_homes/{arm_a,arm_b,arm_c}/.crsi/lessons.jsonl` with distinct device aliases while the host machine's `~/.crsi/lessons.jsonl` received **0** trial entries; Arms B and C started from byte-identical code (`c04fe026b970`), fresh 1-commit `.git/` repos, and identical `4/10` (`0.400`) external oracle scores.
- **Avoided repeat dead-ends (`0` vs `2`):** Arm B oriented on Arm A's 6-entry SIM ledger (`1` Baseline, `1` Accepted `SIM-0002`, `4` Rejected `SIM-0003`–`SIM-0006`) and avoided all 4 previously rejected directions (`0` repeat rejections). Arm C started with a clean 0-entry ledger and repeated Arm A's rejected `gdrive`/`gcalendar`/`gslides` + existing-route synonym expansion directions in `2/3` cycles (`SIM-0002`, `SIM-0003`).
- **Honest score tie (`0.400` vs `0.400`) & benchmark diagnostic:** Both Arm B and Arm C ended at `4/10` (`0` unreverted regressions; all non-improving edits cleanly auto-reverted). Under strict black-box `crsi-run` execution, only failing case IDs (`CASE-02`, `CASE-04`, `CASE-05`, `CASE-06`, `CASE-08`, `CASE-10`) are surfaced without exposing the allowed target taxonomy strings (`schedule_conflict`, `destructive_drive`, `automation_code`, `notebook_pipeline`, `deck_generation`), making the remaining 6 cases blind string-guessing within 3 cycles.
- **Honest nullable telemetry:** Subagent runs do not expose exact token counts or billing cost; all token and cost fields are recorded as `null` and rendered as `not collected` (never silent `0`), while `Val Time (s)` reflects measured `sum(eval_duration_ms)` from each arm's `sim_ledger.json` (including baseline eval for Arms A and C).
