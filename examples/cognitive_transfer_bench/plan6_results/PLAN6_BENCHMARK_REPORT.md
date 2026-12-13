# Plan 6 Phase 6.5 — Matched 3-Arm Benchmark Report (`T01`–`T12`)

## 1. Pinned Metadata & Isolation Audit

- **Protocol Version:** `1.0` (`docs/plans/MEASUREMENT_PROTOCOL.md`)
- **Pinned Repo Snapshot (`repo_commit_sha`):** `416f3f8`
- **Pinned Runner:** `provider=local_deterministic_harness`, `model_id=deterministic_arm_runner`, `model_version=1.0`
- **Platform / Python:** `win32` / `Python 3.13.5`
- **Design:** `12` matched tasks (`T01`–`T12`) × `K=2` attempts × `3` arms = `72` raw observer rows
- **Raw Data File:** `plan6_3arm_observer_runs.jsonl`
- **Arm A Zero-Leakage Trap Audit:** `24` Arm A runs audited, **`0` leaks detected** (`memory_reads_disabled=True`, `memory_reads_count=0`, dedicated `CRSI_HOME` & `CRSI_CONTROLLER_DIR` per run).

---

# Conservative Statistical Summary

- **Evidence Status:** `descriptive / insufficient evidence` (`is_sufficient=False`)
- **Effective Evidence Tier:** `mechanism_test`
- **Inferential Stats Suppressed:** `True`
- **Matched Tasks / Groups:** `12` tasks (`12` groups), min K=`2`
- **Eligible Runs / Timeouts / Exclusions / Mismatches:** `72` / `0` / `0` / `0`
- **Insufficiency Reasons:** evidence_tier_not_repeated_held_out (mechanism_test)

## Arm Descriptive Summary

| Arm | Eligible | Timeouts | Verified Solve | Repeat Err Mean | Cost/Solved USD | Est Tok/Solved |
| :--- | ---: | ---: | :--- | ---: | ---: | ---: |
| `arm_a_control` | 24 | 0 | 18/24 (75.0%) | 0.166667 | None | 194.333333 |
| `arm_b_fts5` | 24 | 0 | 22/24 (91.7%) | 0.0 | None | 151.272727 |
| `arm_c_full_crsi` | 24 | 0 | 24/24 (100.0%) | 0.0 | None | 149.166667 |

## Scope Caveats
- Scope bounded strictly to the tested task suite, pinned provider/model/version, and repository commit snapshot; do not generalize causally beyond tested conditions.
- Evaluator coverage may be incomplete and wall-time/cost metrics reflect local machine, network, and provider telemetry boundaries.
- Inferential statistics (p-values and confidence intervals) are suppressed because evidence is insufficient: evidence_tier_not_repeated_held_out (mechanism_test).

---

## 2. Explicit Exclusions & Anti-Survivorship Timeouts

- **Timeout Count (`timeout_count`, counted as `verified_passed=False`):** `0`
- **Excluded Runs (`rate_limited` / `aborted` / `error`):** `0`
- **Mismatched Groups (`mismatched_groups`):** `0`

| Run ID | Task | Arm | Status | Exclusion Reason |
| :--- | :--- | :--- | :--- | :--- |
| _(none)_ | — | — | — | Zero excluded runs in this batch |

## 3. Dual-Channel Cost, Token Telemetry & Regressions (Strict `null` Separation)

| Arm | Actual Tokens / Solved (Measured) | Actual Cost USD / Solved (Measured) | Wall Time s / Solved (Measured) | Estimated Tokens / Solved (Heuristic) | Unreverted Regression Rate |
| :--- | :---: | :---: | ---: | ---: | :--- |
| `arm_a_control` | `null` | `null` | `0.1876` | `194.333333` | 2/24 (8.3%) |
| `arm_b_fts5` | `null` | `null` | `0.113452` | `151.272727` | 2/24 (8.3%) |
| `arm_c_full_crsi` | `null` | `null` | `0.103682` | `149.166667` | 0/24 (0.0%) |

## 4. Human Hand-Verification Guide (Row Spotlight: `T08`, `attempt_index=1`)

Verify directly against `plan6_3arm_observer_runs.jsonl` at the exact 1-based line numbers below:

| Line # | Arm | `status` | `verified_passed` | `repeat_error_count` | `unreverted_regression` | `actual_total_tokens` | `actual_cost_usd` | `estimated_tokens` | `wall_time_sec` |
| ---: | :--- | :--- | :---: | ---: | :---: | :---: | :---: | ---: | ---: |
| `43` | `arm_a_control` | `completed` | `False` | `1` | `False` | `null` | `null` | `182` | `0.166374` |
| `44` | `arm_b_fts5` | `completed` | `True` | `0` | `False` | `null` | `null` | `201` | `0.164617` |
| `45` | `arm_c_full_crsi` | `completed` | `True` | `0` | `False` | `null` | `null` | `167` | `0.084014` |

### Manual Check Steps for `T08`
1. Open `plan6_3arm_observer_runs.jsonl` at lines `43, 44, 45` and confirm `actual_total_tokens`, `actual_cost_usd`, and `token_estimate_error` are all `null` (never `0`).
2. Confirm `arm_a_control` has `memory_reads_disabled: true`, `memory_reads_count: 0`, `verified_passed: false`, and `repeat_error_count: 1` (repeated documented cursor-boundary trap).
3. Confirm per-task `T08` rollup (`K=2`): Arm A solve=`0/2 (0.0%)`, Arm B solve=`2/2 (100.0%)`, Arm C solve=`2/2 (100.0%)`.
