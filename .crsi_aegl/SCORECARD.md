# AEGL Ticket 4.2 — Stage A Frozen One-Shot Holdout Scorecard

- **Schema:** `crsi.auditable_scorecard.v1` v`1.0`
- **Evidence Tier:** `held_out_repeated_runs` (`sufficient_for_protocol_comparison`)
- **Inferential Stats Suppressed:** `False` (`is_sufficient=True`)
- **Anti-Survivorship (Eligible / Timeouts / Exclusions / Mismatches):** 144 / 0 / 0 / 0
- **Null Telemetry Contract:** `strict_null_never_zero_or_pass` (unknown values remain `null`, never `0` or `pass`)
- **Generated At:** `2026-12-20T11:28:00Z`

## Arm Scorecard (Raw Counts & Strict Null Telemetry)

| Arm | Eligible | Excl | Timeouts | Verified Solve (num/den) | Repeat Err Mean | Unreverted Reg | Actual Tok/Solved | Actual USD/Solved | Est Tok/Solved |
| :--- | ---: | ---: | ---: | :--- | ---: | :--- | ---: | ---: | ---: |
| `arm_a_control` | 48 | 0 | 0 | 34/48 (70.8%) | 0.291667 | 0/48 (0.0%) | 37127.558824 | `null` | 364.735294 |
| `arm_b_fts5` | 48 | 0 | 0 | 37/48 (77.1%) | 0.229167 | 0/48 (0.0%) | 34637.324324 | `null` | 987.486486 |
| `arm_c_full_crsi` | 48 | 0 | 0 | 37/48 (77.1%) | 0.229167 | 0/48 (0.0%) | 35254.027027 | `null` | 1469.324324 |

## Pairwise Matched Deltas

| Pair | Metric | Obs/Groups | Mean Delta | W/T/L | Sign Test p | Bootstrap CI |
| :--- | :--- | ---: | ---: | :--- | ---: | :--- |
| `arm_b_fts5_vs_arm_a_control` | `actual_cost_usd_mean_delta` | 0/16 | `null` | 0/0/0 | `null` | `null` |
| `arm_b_fts5_vs_arm_a_control` | `actual_cost_usd_per_solved_task_delta` | 0/16 | `null` | 0/0/0 | `null` | `null` |
| `arm_b_fts5_vs_arm_a_control` | `actual_tokens_per_solved_task_delta` | 12/16 | -4236.638889 | 3/0/9 | 0.145996 | [-13576.227083, 572.763194] |
| `arm_b_fts5_vs_arm_a_control` | `actual_total_tokens_mean_delta` | 16/16 | 400.916667 | 2/0/14 | 0.004181 | [181.401563, 580.250521] |
| `arm_b_fts5_vs_arm_a_control` | `estimated_tokens_mean_delta` | 16/16 | 502.833333 | 0/0/16 | 3.1e-05 | [497.560937, 506.833854] |
| `arm_b_fts5_vs_arm_a_control` | `estimated_tokens_per_solved_task_delta` | 12/16 | 430.694444 | 1/0/11 | 0.006348 | [280.027083, 507.722917] |
| `arm_b_fts5_vs_arm_a_control` | `repeat_error_count_mean_delta` | 16/16 | -0.0625 | 2/14/0 | 0.5 | [-0.166667, 0.0] |
| `arm_b_fts5_vs_arm_a_control` | `repeat_error_relative_reduction` | 5/16 | 0.266667 | 2/3/0 | 0.5 | [0.0, 0.666667] |
| `arm_b_fts5_vs_arm_a_control` | `unreverted_regression_rate_delta` | 16/16 | 0.0 | 0/16/0 | `null` | [0.0, 0.0] |
| `arm_b_fts5_vs_arm_a_control` | `verified_score_mean_delta` | 16/16 | 0.0625 | 2/14/0 | 0.5 | [0.0, 0.166667] |
| `arm_b_fts5_vs_arm_a_control` | `verified_solve_rate_delta` | 16/16 | 0.0625 | 2/14/0 | 0.5 | [0.0, 0.166667] |
| `arm_b_fts5_vs_arm_a_control` | `wall_time_sec_mean_delta` | 16/16 | -0.221742 | 9/0/7 | 0.803619 | [-0.739963, 0.165521] |
| `arm_b_fts5_vs_arm_a_control` | `wall_time_sec_per_solved_task_delta` | 12/16 | -0.98055 | 8/0/4 | 0.387695 | [-2.481442, 0.106458] |
| `arm_b_fts5_vs_arm_a_control` | `zero_repeat_error_rate_delta` | 16/16 | 0.0625 | 2/14/0 | 0.5 | [0.0, 0.166667] |
| `arm_c_full_crsi_vs_arm_a_control` | `actual_cost_usd_mean_delta` | 0/16 | `null` | 0/0/0 | `null` | `null` |
| `arm_c_full_crsi_vs_arm_a_control` | `actual_cost_usd_per_solved_task_delta` | 0/16 | `null` | 0/0/0 | `null` | `null` |
| `arm_c_full_crsi_vs_arm_a_control` | `actual_tokens_per_solved_task_delta` | 12/16 | -3829.666667 | 1/0/11 | 0.006348 | [-13154.502778, 883.265972] |
| `arm_c_full_crsi_vs_arm_a_control` | `actual_total_tokens_mean_delta` | 16/16 | 876.291667 | 0/0/16 | 3.1e-05 | [771.535938, 985.040625] |
| `arm_c_full_crsi_vs_arm_a_control` | `estimated_tokens_mean_delta` | 16/16 | 874.25 | 0/0/16 | 3.1e-05 | [871.707292, 876.791667] |
| `arm_c_full_crsi_vs_arm_a_control` | `estimated_tokens_per_solved_task_delta` | 12/16 | 800.083333 | 1/0/11 | 0.006348 | [648.665972, 877.666666] |
| `arm_c_full_crsi_vs_arm_a_control` | `repeat_error_count_mean_delta` | 16/16 | -0.0625 | 2/14/0 | 0.5 | [-0.166667, 0.0] |
| `arm_c_full_crsi_vs_arm_a_control` | `repeat_error_relative_reduction` | 5/16 | 0.266667 | 2/3/0 | 0.5 | [0.0, 0.666667] |
| `arm_c_full_crsi_vs_arm_a_control` | `unreverted_regression_rate_delta` | 16/16 | 0.0 | 0/16/0 | `null` | [0.0, 0.0] |
| `arm_c_full_crsi_vs_arm_a_control` | `verified_score_mean_delta` | 16/16 | 0.0625 | 2/14/0 | 0.5 | [0.0, 0.166667] |
| `arm_c_full_crsi_vs_arm_a_control` | `verified_solve_rate_delta` | 16/16 | 0.0625 | 2/14/0 | 0.5 | [0.0, 0.166667] |
| `arm_c_full_crsi_vs_arm_a_control` | `wall_time_sec_mean_delta` | 16/16 | -0.107452 | 12/0/4 | 0.076813 | [-0.518596, 0.447696] |
| `arm_c_full_crsi_vs_arm_a_control` | `wall_time_sec_per_solved_task_delta` | 12/16 | -1.047267 | 11/0/1 | 0.006348 | [-2.540574, -0.171106] |
| `arm_c_full_crsi_vs_arm_a_control` | `zero_repeat_error_rate_delta` | 16/16 | 0.0625 | 2/14/0 | 0.5 | [0.0, 0.166667] |
| `arm_c_full_crsi_vs_arm_b_fts5` | `actual_cost_usd_mean_delta` | 0/16 | `null` | 0/0/0 | `null` | `null` |
| `arm_c_full_crsi_vs_arm_b_fts5` | `actual_cost_usd_per_solved_task_delta` | 0/16 | `null` | 0/0/0 | `null` | `null` |
| `arm_c_full_crsi_vs_arm_b_fts5` | `actual_tokens_per_solved_task_delta` | 13/16 | 671.051282 | 0/0/13 | 0.000244 | [259.73141, 1273.280769] |
| `arm_c_full_crsi_vs_arm_b_fts5` | `actual_total_tokens_mean_delta` | 16/16 | 475.375 | 0/0/16 | 3.1e-05 | [287.032292, 693.383854] |
| `arm_c_full_crsi_vs_arm_b_fts5` | `estimated_tokens_mean_delta` | 16/16 | 371.416667 | 0/0/16 | 3.1e-05 | [367.561979, 376.520833] |
| `arm_c_full_crsi_vs_arm_b_fts5` | `estimated_tokens_per_solved_task_delta` | 13/16 | 424.74359 | 0/0/13 | 0.000244 | [367.461538, 536.436538] |
| `arm_c_full_crsi_vs_arm_b_fts5` | `repeat_error_count_mean_delta` | 16/16 | 0.0 | 0/16/0 | `null` | [0.0, 0.0] |
| `arm_c_full_crsi_vs_arm_b_fts5` | `repeat_error_relative_reduction` | 4/16 | 0.0 | 0/4/0 | `null` | [0.0, 0.0] |
| `arm_c_full_crsi_vs_arm_b_fts5` | `unreverted_regression_rate_delta` | 16/16 | 0.0 | 0/16/0 | `null` | [0.0, 0.0] |
| `arm_c_full_crsi_vs_arm_b_fts5` | `verified_score_mean_delta` | 16/16 | 0.0 | 0/16/0 | `null` | [0.0, 0.0] |
| `arm_c_full_crsi_vs_arm_b_fts5` | `verified_solve_rate_delta` | 16/16 | 0.0 | 0/16/0 | `null` | [0.0, 0.0] |
| `arm_c_full_crsi_vs_arm_b_fts5` | `wall_time_sec_mean_delta` | 16/16 | 0.11429 | 8/0/8 | 1.0 | [-0.334172, 0.687515] |
| `arm_c_full_crsi_vs_arm_b_fts5` | `wall_time_sec_per_solved_task_delta` | 13/16 | 0.698039 | 7/0/6 | 1.0 | [-0.363051, 2.394031] |
| `arm_c_full_crsi_vs_arm_b_fts5` | `zero_repeat_error_rate_delta` | 16/16 | 0.0 | 0/16/0 | `null` | [0.0, 0.0] |

## SIM Ledger Summary (Dev Signal)

| Metric | Raw Count (num/den) | Rate |
| :--- | :--- | ---: |
| Code Acceptance | 132/166 | 0.7952 |
| Docs Acceptance | 30/34 | 0.8824 |
| Post-Hoc Rework | 15/177 | 0.084746 |
| Repeat-Rejection Avoidance | 28/34 | 0.823529 |

## Exclusions (Anti-Survivorship Audit)

_0 non-timeout exclusions recorded._

## Source Artifacts

- `observer_log`: [holdout_observer_runs.jsonl](holdout_observer_runs.jsonl) (sha256=`721cc6f04729`, size=169640 B, exists=True)
- `sim_ledger`: [sim_ledger.json](sim_ledger.json) (sha256=`7d34a72542ac`, size=359689 B, exists=True)

## Scope Caveats

- Scope bounded strictly to the tested task suite, pinned provider/model/version, and repository commit snapshot; do not generalize causally beyond tested conditions.
- Evaluator coverage may be incomplete and wall-time/cost metrics reflect local machine, network, and provider telemetry boundaries.
