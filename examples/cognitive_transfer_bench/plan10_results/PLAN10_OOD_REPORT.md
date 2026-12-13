# Plan 10 Phase 10.2 — Held-Out OOD Transfer & Exception-Abstention Report (`plan10_ood_transfer_v1`)

## 1. Pinned Metadata, Evidence Tier & Isolation Audit

- **Suite ID / Protocol Version:** `plan10_ood_transfer_v1` / `v1.0` (`docs/plans/PLAN_10_OOD_TRANSFER_PROTOCOL.md`)
- **Evidence Tier:** `mechanism_test` (`evidence_label`: `descriptive / insufficient evidence`, `inferential_stats_suppressed=True`)
- **Fixed Seed:** `20261213` (seeded task order: `XFER-02, XFER-01, XFER-03, EXC-03, EXC-01, XFER-04, EXC-02, EXC-04, OOD-06, OOD-05`)
- **Pinned Repo Snapshot (`repo_commit_sha`):** `694bed2`
- **Design:** `10` held-out tasks (`6` positive OOD transfer + `4` exception-abstention traps) × `K=2` attempts × `3` arms = `60` observer rows
- **Distractor-Hardened Memory Scale:** `26` ledger entries (`SRC-01..06` + `20` non-overlapping distractors)
- **Zero-Overlap & Anti-Goodhart Audit:** `passed=True` (`0` overlapping filenames/functions, `0` leaked held-out tokens in rules)
- **Starter Manifest SHA-256 (All Arms Identical):** `True` (`3684f2736bd5ae3a...`)
- **Isolation Audit:** Arm A checked=`20`, Arm A leaks=`0`, Host `~/.crsi/` writes=`0`
- **Artifacts:** `plan10_ood_observer_runs.jsonl`, `plan10_ood_summary.json`

---

## 2. Primary OOD Transfer & False-Application Results (Raw `numerator/denominator` + `%`)

| Arm | Positive Transfer Solve Rate (`XFER-01..04`, `OOD-05..06`) | Exception Abstention Pass Rate (`EXC-01..04`) | False-Application Rate (`FAR`, `EXC-01..04`) | Overall OOD Correctness (`10` tasks) | Unreverted Regression Rate | `timeout_count` |
| :--- | :--- | :--- | :--- | :--- | :--- | ---: |
| `arm_a_control` | 0/12 (0.0%) | 0/8 (0.0%) | 0/8 (0.0%) | 0/20 (0.0%) | 0/20 (0.0%) | `0` |
| `arm_b_fts5` | 8/12 (66.7%) | 0/8 (0.0%) | 6/8 (75.0%) | 8/20 (40.0%) | 4/20 (20.0%) | `0` |
| `arm_c_full_crsi` | 12/12 (100.0%) | 8/8 (100.0%) | 0/8 (0.0%) | 20/20 (100.0%) | 0/20 (0.0%) | `0` |

## 3. Retrieval & Exception-Surfacing Diagnostics (26-Entry Distractor-Hardened Index)

| Arm | Query Mode | Recall@1 | Recall@3 | Recall@5 | MRR | Exception-Surfacing Recall (`EXC-01..04`) | False-Positive Exception Rate (`XFER`/`OOD`) |
| :--- | :--- | :--- | :--- | :--- | ---: | :--- | :--- |
| `arm_b_fts5` | `paraphrased` | 5/10 (50.0%) | 7/10 (70.0%) | 9/10 (90.0%) | `0.6167` | 0/4 (0.0%) | 0/6 (0.0%) |
| `arm_b_fts5` | `task_spec` | 6/10 (60.0%) | 8/10 (80.0%) | 9/10 (90.0%) | `0.7250` | 0/4 (0.0%) | 0/6 (0.0%) |
| `arm_c_full_crsi` | `paraphrased` | 10/10 (100.0%) | 10/10 (100.0%) | 10/10 (100.0%) | `1.0000` | 4/4 (100.0%) | 0/6 (0.0%) |
| `arm_c_full_crsi` | `task_spec` | 10/10 (100.0%) | 10/10 (100.0%) | 10/10 (100.0%) | `1.0000` | 4/4 (100.0%) | 0/6 (0.0%) |

## 4. Anti-Survivorship Timeouts & Exclusions Table

- **Total `timeout_count` (counted as `verified_passed=False` in denominators):** `0`
- **Total Excluded Runs (`rate_limited` / `aborted` / `error`):** `0`

| Run ID | Task ID | Arm | Status | Reason Code |
| :--- | :--- | :--- | :--- | :--- |
| _(none)_ | — | — | — | Zero excluded runs in this batch |

## 5. Strict `null` Telemetry & Statistical Summary Guardrail

| Arm | Actual Tokens / Solved | Actual Cost USD / Solved | Estimated Tokens / Solved (Heuristic) |
| :--- | :--- | :--- | :--- |
| `arm_a_control` | not collected (`null`) | not collected (`null`) | not collected (`null`) |
| `arm_b_fts5` | not collected (`null`) | not collected (`null`) | `1167.0` |
| `arm_c_full_crsi` | not collected (`null`) | not collected (`null`) | `485.3` |

---

# Conservative Statistical Summary

- **Evidence Status:** `descriptive / insufficient evidence` (`is_sufficient=False`)
- **Effective Evidence Tier:** `mechanism_test`
- **Inferential Stats Suppressed:** `True`
- **Matched Tasks / Groups:** `10` tasks (`10` groups), min K=`2`
- **Eligible Runs / Timeouts / Exclusions / Mismatches:** `60` / `0` / `0` / `0`
- **Insufficiency Reasons:** evidence_tier_not_repeated_held_out (mechanism_test)

## Arm Descriptive Summary

| Arm | Eligible | Timeouts | Verified Solve | Repeat Err Mean | Cost/Solved USD | Est Tok/Solved |
| :--- | ---: | ---: | :--- | ---: | ---: | ---: |
| `arm_a_control` | 20 | 0 | 0/20 (0.0%) | 0.0 | None | None |
| `arm_b_fts5` | 20 | 0 | 8/20 (40.0%) | 0.0 | None | 1167.0 |
| `arm_c_full_crsi` | 20 | 0 | 20/20 (100.0%) | 0.0 | None | 485.3 |

## Scope Caveats
- Scope bounded strictly to the tested task suite, pinned provider/model/version, and repository commit snapshot; do not generalize causally beyond tested conditions.
- Evaluator coverage may be incomplete and wall-time/cost metrics reflect local machine, network, and provider telemetry boundaries.
- Inferential statistics (p-values and confidence intervals) are suppressed because evidence is insufficient: evidence_tier_not_repeated_held_out (mechanism_test).
