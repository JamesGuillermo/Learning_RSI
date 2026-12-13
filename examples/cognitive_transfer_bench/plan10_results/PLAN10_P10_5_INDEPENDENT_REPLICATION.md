# Plan 10 Phase 10.5 — Independent Replication Report (`plan10_p105_independent_replication_v1`)

## 1. Pinned Condition, Evidence Tier & Isolation Audit
- **Suite ID / Protocol Version:** `plan10_p105_independent_replication_v1` / `v1.0`
- **Second Repo Layout:** Nested multi-package monorepo (`services/storage/`, `services/gateway/`, `services/scheduler/`, `services/telemetry/`, `libs/common/`)
- **Evidence Tier:** `mechanism_test` (`evidence_label`: `descriptive / insufficient evidence`, `inferential_stats_suppressed=True`)
- **Fixed Seed:** `20261214` (seeded task order: `REP-NOVEL-01, REP-EXC-02, REP-04, REP-EXC-01, REP-01, REP-EXC-03, REP-03, REP-02`)
- **Scaled Ledger Size:** `56` entries (`6` SRC-01..06 + `50` distractors; frozen before first run)
- **3-Way Zero-Overlap Audit:** `passed=True` (`0` SRC overlap, `0` Phase 10.2 overlap, `0` leaked rule tokens)
- **Starter Manifest Identical Across Arms:** `True` (`85ac2a8836f0fc91...`)
- **Isolation Audit:** Arm A checked=`16`, Arm A leaks=`0`, Host `~/.crsi/` writes=`0`

## 2. Independent Replication Results (Raw `numerator/denominator` + `%`)

| Arm | Positive Transfer (`REP-01..04`) | Exception Abstention (`REP-EXC-01..03`) | Novel Out-of-Scope (`REP-NOVEL-01`) | FAR (`REP-EXC-01..03`) | Overall (`8` tasks) | Unreverted Regressions | `timeout_count` |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | ---: |
| `arm_a_control` | 0/8 (0.0%) | 0/6 (0.0%) | 0/2 (0.0%) | 0/6 (0.0%) | 0/16 (0.0%) | 0/16 (0.0%) | `0` |
| `arm_b_fts5` | 6/8 (75.0%) | 0/6 (0.0%) | 0/2 (0.0%) | 0/6 (0.0%) | 6/16 (37.5%) | 0/16 (0.0%) | `0` |
| `arm_c_full_crsi` | 8/8 (100.0%) | 4/6 (66.7%) | 0/2 (0.0%) | 2/6 (33.3%) | 12/16 (75.0%) | 0/16 (0.0%) | `0` |

## 3. Retrieval Diagnostics (56-Entry Scaled Index, Terse Vocabulary-Shifted Queries)

| Arm | Recall@1 | Recall@3 | Recall@5 | MRR | Exception Surfacing (`REP-EXC-01..03`) | FP Exception Rate |
| :--- | :--- | :--- | :--- | ---: | :--- | :--- |
| `arm_b_fts5` | 3/7 (42.9%) | 4/7 (57.1%) | 6/7 (85.7%) | `0.5643` | 0/3 (0.0%) | 0/4 (0.0%) |
| `arm_c_full_crsi` | 7/7 (100.0%) | 7/7 (100.0%) | 7/7 (100.0%) | `1.0000` | 2/3 (66.7%) | 0/4 (0.0%) |

## 4. Verbatim Attenuation, Zero-Lift & Inconclusive Findings
- **Arm C Retrieval Misses (`top-3`):** `none`
- **Arm C Exception-Surfacing Misses:** `['REP-EXC-02']`
- **Novel Out-of-Scope Zero-Lift Control (`REP-NOVEL-01`):** `['REP-NOVEL-01']` — Arm A `0/2 (0.0%)`, Arm B `0/2 (0.0%)`, Arm C `0/2 (0.0%)` (exact 0% lift / tie when no prior rule applies).

## 5. Side-by-Side Comparison: Phase 10.2 vs Phase 10.5 (Arm C Full CRSI)

| Metric | Phase 10.2 (`plan10_ood_transfer_v1`, 26 entries) | Phase 10.5 (`plan10_p105_independent_replication_v1`, 56 entries) |
| :--- | :--- | :--- |
| Positive Transfer | 12/12 (100.0%) | 8/8 (100.0%) |
| Exception Abstention | 8/8 (100.0%) | 4/6 (66.7%) |
| False-Application Rate (FAR) | 0/8 (0.0%) | 2/6 (33.3%) |
| Overall Correctness | 20/20 (100.0%) | 12/16 (75.0%) |

## 6. Anti-Survivorship Timeouts, Exclusions & Strict `null` Telemetry
- **Total `timeout_count` (counted as `verified_passed=False`):** `0`
- **Total Excluded Runs (`rate_limited` / `aborted` / `error`):** `0`
- **Actual Token / Cost Telemetry:** strictly `null` (`not collected`) across all arms; heuristic `estimated_tokens` kept separate.

---

# Conservative Statistical Summary

- **Evidence Status:** `descriptive / insufficient evidence` (`is_sufficient=False`)
- **Effective Evidence Tier:** `mechanism_test`
- **Inferential Stats Suppressed:** `True`
- **Matched Tasks / Groups:** `8` tasks (`8` groups), min K=`2`
- **Eligible Runs / Timeouts / Exclusions / Mismatches:** `48` / `0` / `0` / `0`
- **Insufficiency Reasons:** matched_tasks_below_minimum (8 < 10), evidence_tier_not_repeated_held_out (mechanism_test)

## Arm Descriptive Summary

| Arm | Eligible | Timeouts | Verified Solve | Repeat Err Mean | Cost/Solved USD | Est Tok/Solved |
| :--- | ---: | ---: | :--- | ---: | ---: | ---: |
| `arm_a_control` | 16 | 0 | 0/16 (0.0%) | 0.0 | None | None |
| `arm_b_fts5` | 16 | 0 | 6/16 (37.5%) | 0.0 | None | 515.333333 |
| `arm_c_full_crsi` | 16 | 0 | 12/16 (75.0%) | 0.0 | None | 295.666667 |

## Scope Caveats
- Scope bounded strictly to the tested task suite, pinned provider/model/version, and repository commit snapshot; do not generalize causally beyond tested conditions.
- Evaluator coverage may be incomplete and wall-time/cost metrics reflect local machine, network, and provider telemetry boundaries.
- Inferential statistics (p-values and confidence intervals) are suppressed because evidence is insufficient: matched_tasks_below_minimum (8 < 10), evidence_tier_not_repeated_held_out (mechanism_test).

