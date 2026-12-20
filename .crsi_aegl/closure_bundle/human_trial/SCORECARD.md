# Plan 11.4 Genuine Human Trial (2/8, paired_human_trial — UNTOUCHED)

- **Schema:** `crsi.auditable_scorecard.v1` v`1.0`
- **Evidence Tier:** `paired_human_trial` (`descriptive / insufficient evidence`)
- **Inferential Stats Suppressed:** `True` (`is_sufficient=False`)
- **Anti-Survivorship (Eligible / Timeouts / Exclusions / Mismatches):** 2 / 0 / 0 / 0
- **Null Telemetry Contract:** `strict_null_never_zero_or_pass` (unknown values remain `null`, never `0` or `pass`)
- **Generated At:** `2026-12-20T12:05:00Z`
- **Insufficiency Reasons:** matched_tasks_below_minimum (1 < 10), attempts_per_arm_below_minimum (1 < 2)

## Arm Scorecard (Raw Counts & Strict Null Telemetry)

| Arm | Eligible | Excl | Timeouts | Verified Solve (num/den) | Repeat Err Mean | Unreverted Reg | Actual Tok/Solved | Actual USD/Solved | Est Tok/Solved |
| :--- | ---: | ---: | ---: | :--- | ---: | :--- | ---: | ---: | ---: |
| `arm_a_control` | 1 | 0 | 0 | 1/1 (100.0%) | 0.0 | 0/1 (0.0%) | `null` | `null` | `null` |
| `arm_c_full_crsi` | 1 | 0 | 0 | 1/1 (100.0%) | 0.0 | 0/1 (0.0%) | `null` | `null` | `null` |

## Pairwise Matched Deltas

| Pair | Metric | Obs/Groups | Mean Delta | W/T/L | Sign Test p | Bootstrap CI |
| :--- | :--- | ---: | ---: | :--- | ---: | :--- |
| `arm_c_full_crsi_vs_arm_a_control` | `actual_cost_usd_mean_delta` | 0/1 | `null` | 0/0/0 | `null` | `null` |
| `arm_c_full_crsi_vs_arm_a_control` | `actual_cost_usd_per_solved_task_delta` | 0/1 | `null` | 0/0/0 | `null` | `null` |
| `arm_c_full_crsi_vs_arm_a_control` | `actual_tokens_per_solved_task_delta` | 0/1 | `null` | 0/0/0 | `null` | `null` |
| `arm_c_full_crsi_vs_arm_a_control` | `actual_total_tokens_mean_delta` | 0/1 | `null` | 0/0/0 | `null` | `null` |
| `arm_c_full_crsi_vs_arm_a_control` | `estimated_tokens_mean_delta` | 0/1 | `null` | 0/0/0 | `null` | `null` |
| `arm_c_full_crsi_vs_arm_a_control` | `estimated_tokens_per_solved_task_delta` | 0/1 | `null` | 0/0/0 | `null` | `null` |
| `arm_c_full_crsi_vs_arm_a_control` | `repeat_error_count_mean_delta` | 1/1 | 0.0 | 0/1/0 | `null` | `null` |
| `arm_c_full_crsi_vs_arm_a_control` | `repeat_error_relative_reduction` | 0/1 | `null` | 0/0/0 | `null` | `null` |
| `arm_c_full_crsi_vs_arm_a_control` | `unreverted_regression_rate_delta` | 1/1 | 0.0 | 0/1/0 | `null` | `null` |
| `arm_c_full_crsi_vs_arm_a_control` | `verified_score_mean_delta` | 1/1 | 0.0 | 0/1/0 | `null` | `null` |
| `arm_c_full_crsi_vs_arm_a_control` | `verified_solve_rate_delta` | 1/1 | 0.0 | 0/1/0 | `null` | `null` |
| `arm_c_full_crsi_vs_arm_a_control` | `wall_time_sec_mean_delta` | 1/1 | 38.0 | 0/0/1 | `null` | `null` |
| `arm_c_full_crsi_vs_arm_a_control` | `wall_time_sec_per_solved_task_delta` | 1/1 | 38.0 | 0/0/1 | `null` | `null` |
| `arm_c_full_crsi_vs_arm_a_control` | `zero_repeat_error_rate_delta` | 1/1 | 0.0 | 0/1/0 | `null` | `null` |

## Exclusions (Anti-Survivorship Audit)

_0 non-timeout exclusions recorded._

## Source Artifacts

- `observer_log`: [examples/real_transfer_trial/plan11_p11_4_human_trial.jsonl](examples/real_transfer_trial/plan11_p11_4_human_trial.jsonl) (sha256=`644eb4a77534`, size=2248 B, exists=True)

## Scope Caveats

- Scope bounded strictly to the tested task suite, pinned provider/model/version, and repository commit snapshot; do not generalize causally beyond tested conditions.
- Evaluator coverage may be incomplete and wall-time/cost metrics reflect local machine, network, and provider telemetry boundaries.
- Inferential statistics (p-values and confidence intervals) are suppressed because evidence is insufficient: matched_tasks_below_minimum (1 < 10), attempts_per_arm_below_minimum (1 < 2).
