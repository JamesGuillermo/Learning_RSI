# Plan 11, Phase 11.4 — Separate Human Trial (`2/8`) vs Automated Paired Agent Trial (`8/8`)

- **Anti-Laundering Contract:** Genuine human sessions and automated paired agent sessions are stored in **strictly separate JSONL files and tables** and MUST NEVER be merged or relabeled.
- **Isolation Check:** `29/29` isolation checks passed; host `~/.crsi/` SHA-256 unchanged (`true`); `0` oracle leaks across all 8 workspaces.
- **Null Telemetry Contract:** `actual_input_tokens`, `actual_output_tokens`, `actual_total_tokens`, `actual_tokens`, and `actual_cost_usd` remain strictly `null` (never coerced to `0`).
- **Pinned Model:** `antigravity` / `gemini-4-neon-medium` across both tables (Option 1 parity).
- **Statistical Honesty:** `N = 4` matched tasks (`K = 1` per arm) -> **`descriptive / insufficient evidence`** (`inferential_stats_suppressed = true`).

---

## Table 1 — Genuine Human Trial `2/8` (`evidence_tier = "paired_human_trial"`, UNTOUCHED)

- **Source:** `examples/real_transfer_trial/plan11_p11_4_human_trial.jsonl` (`SIM-0188`, `SIM-0191`, commit `5c285f0`)
- **Provenance Badge:** `Human Trial 2/8` (`human_verified = true`)

| Task | Order | Arm | Verified Solve | Score | Wall Time (s) | Commands | Unreverted Reg. | Actual Tokens / USD |
| :--- | :---: | :--- | :---: | :---: | ---: | ---: | :---: | :---: |
| `T02` | `AB` | `arm_a_control` | `1/1` | `1.000` | `83.0` | `1` | `False` | `null` |
| `T02` | `AB` | `arm_c_full_crsi` | `1/1` | `1.000` | `121.0` | `5` | `False` | `null` |

_`T03`, `T06`, `T12` remain unexecuted by humans (deferred by explicit human decision; never backfilled with agent runs)._

---

## Table 2 — Automated Paired Agent Trial `8/8` (`evidence_tier = "held_out_agent_trial"` / observer `"held_out_single_run"`)

- **Source:** `examples/real_transfer_trial/plan11_p11_4_automated_agent_trial.jsonl` (commit `297d924`)
- **Provenance Badge:** `Automated Paired Agent Trial` (`human_verified = false`, `NEVER human_trial`)
- **Auditable Scorecard Bundle:** `examples/real_transfer_trial/scorecard_automated/{scorecard.json,scorecard.csv,SCORECARD.md}`

| Arm | Verified Solve (num/den) | Repeat Err Mean | Unreverted Reg | Timeouts | Exclusions | Actual Tokens / USD |
| :--- | :---: | ---: | :---: | ---: | ---: | :---: |
| `arm_a_control` | `4/4 (100.0%)` | `0.0` | `0/4 (0.0%)` | `0` | `0` | `null` |
| `arm_c_full_crsi` | `4/4 (100.0%)` | `0.0` | `0/4 (0.0%)` | `0` | `0` | `null` |

### Per-Task Paired Outcomes (Automated Arm C vs Arm A)

| Task | Order | Arm A (Score / Wall / Cmds) | Arm C (Score / Wall / Cmds) | Outcome (C vs A) | Memory Reads (A / C) |
| :--- | :---: | :--- | :--- | :---: | :---: |
| `T02` (parity check) | `AB` | `1.000` (`50.4s`, `3` cmd) | `1.000` (`42.4s`, `5` cmd) | **Tie** | `0 / 2` |
| `T03` (deferred remainder) | `BA` | `1.000` (`39.6s`, `3` cmd) | `1.000` (`65.2s`, `6` cmd) | **Tie** | `0 / 2` |
| `T06` (deferred remainder) | `AB` | `1.000` (`15.0s`, `2` cmd) | `1.000` (`81.7s`, `6` cmd) | **Tie** | `0 / 3` |
| `T12` (deferred remainder) | `BA` | `1.000` (`39.7s`, `3` cmd) | `1.000` (`74.8s`, `6` cmd) | **Tie** | `0 / 2` |

- **Paired Tally (Arm C vs Arm A):** `0` win(s), `4` tie(s), `0` loss(es); `0` exclusions, `0` timeouts.
- **Observation:** On both `T02` (parity check matching `2/8` human `T02`) and deferred remainder tasks `T03`, `T06`, `T12`, Gemini 4 Neon Medium achieved `100%` blind `held_out` solve rate on both arms (`4/4` ties). Arm C surfaced relevant domain-shifted prior lessons on every task (`2–3` memory reads vs `0`) with `+2` to `+4` CRSI loop commands and higher wall time on `T03`/`T06`/`T12` (slightly faster on `T02`: `42.4s` vs `50.4s`).

## UI Viewing Endpoints (`crsi-ui`)

- **Human Trial `2/8`:** `/api/proof/scorecard?log=examples/real_transfer_trial/plan11_p11_4_human_trial.jsonl`
- **Automated Paired Agent Trial `8/8`:** `/api/proof/scorecard?log=examples/real_transfer_trial/plan11_p11_4_automated_agent_trial.jsonl`
- **Automated Blinded Audit (Plan 10.4):** `examples/cognitive_transfer_bench/plan10_results/plan10_p10_4_automated_qa_summary.json`
