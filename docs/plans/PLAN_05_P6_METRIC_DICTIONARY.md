# Plan 6 Metric Dictionary & Formula Review (Phase `6.1`)

- **Status:** Accepted (Ratified by Human — Plan 6, Phase `6.1`)
- **Contract Version:** `1.0`
- **Date:** 2026-12-13
- **Plan Reference:** `docs/plans/PLAN_05_LCOS_MASTER_BACKLOG.md` (Plan 6, §6 Determinism Rules, §7 Human-Visible KPI Dictionary) & `docs/plans/MEASUREMENT_PROTOCOL.md` (§4–§6)
- **Deterministic Test Vectors:** `tests/fixtures/plan6_metric_test_vectors.json`
- **Verification Suite:** `tests/test_plan6_metric_vectors.py`

> **Scope Note (Phase `6.1`):** Docs and hand-derived test vectors only. Zero production runtime modules are modified in Phase `6.1`. All formulas below become binding for Phases `6.2`–`6.4` only after explicit human ratification.

---

## 1. Run Eligibility, Anti-Survivorship Timeouts & Exclusions

Every observer `run_summary` record (`crsi_kit/control_observer.py`) carries a `status` in `{"completed", "timed_out", "rate_limited", "aborted", "error"}` and an exact 6-field matching key:

```text
match_key = (task_id, protocol_version, provider, model_id, model_version, repo_commit_sha)
```

| Run `status` | Eligible for KPI Denominator? | Effective `verified_passed` | Included in Cost / Wall-Time Totals? | Accounting Rule |
| :--- | :--- | :--- | :--- | :--- |
| `completed` | **Yes** | Recorded `verified_passed` (`bool \| null`) | **Yes** | Standard evaluated run. |
| `timed_out` | **Yes (Anti-Survivorship)** | **`False`** (forced fail) | **Yes** (elapsed time/tokens/cost count) | Counted in `eligible_runs` and `timeout_count` so stuck/slow runs cannot inflate solve rate or hide compute burn. |
| `rate_limited` | **No** (Excluded) | Excluded | No | Logged in `exclusions` table with `exclusion_reason`. |
| `aborted` | **No** (Excluded) | Excluded | No | Logged in `exclusions` table with `exclusion_reason`. |
| `error` | **No** (Excluded) | Excluded | No | Harness/infra crash; logged in `exclusions` table with `exclusion_reason`. |

> **Phase `6.3` Handoff Note (Plan 5.4 Alignment):** `crsi_kit/trial_compare.py` (Plan 5.4) currently routes all `status != "completed"` (including `timed_out`) to `exclusions`. In Phase `6.3`, the Plan 6 metrics/comparator layer MUST adopt the anti-survivorship rule above: include `timed_out` runs as `effective_verified_passed = False` while reporting `timeout_count` and `timeout_rate` separately.

### Strict Pairing & Determinism Invariants

1. **No Cross-Key Pairing:** Runs may ONLY be paired when all 6 fields of `match_key` match exactly. Different `repo_commit_sha`, `protocol_version`, `provider`, `model_id`, or `model_version` on the same `task_id` MUST be flagged in `mismatched_groups` and refused pairing.
2. **No Fabricated Values:** Unknown or unexposed values MUST stay `null` (`None` in Python, `null` in JSON) — never coerced to `0`, `false`, or `"pass"`. Non-finite floats (`NaN`, `Infinity`, `-Infinity`) are rejected fail-closed.
3. **Stable Rounding & Ordering:** Rates, means, ratios, and deltas are rounded to `6` decimal places (`round(val, 6)`) in JSON; display percentages show raw `k/n` alongside formatted percentages (e.g., `2/4 (50.0%)`). Groups and exclusions are sorted deterministically by `match_key` / `(task_id, arm, attempt_index, run_id)`.
4. **Always Show Denominators:** Every percentage or rate MUST be accompanied by its raw `(numerator, denominator)` or `(observed, total)` counts.

---

## 2. Core KPI Formulas, `null` Rules & Caveats

### 2.1 Verified Solve Rate (`verified_solve_rate`)

- **Scope:** Per-arm (within a matched group or across matched groups).
- **Eligible Set ($E$):** Runs with `status in {"completed", "timed_out"}` where `effective_verified_passed is not None` (`timed_out` maps to `False`).
- **Numerator:** `solved_count = count(r in E where effective_verified_passed is True)`.
- **Denominator:** `observed = len(E)` (also report `eligible_total`, `timeout_count`, and `timeout_rate = timeout_count / eligible_total` when `eligible_total > 0`).
- **Formula:**
  $$\text{verified\_solve\_rate} = \frac{\text{solved\_count}}{\text{observed}}$$
- **`null` Rule:** Returns `null` if `observed == 0`.
- **Caveats:** Evaluator may be incomplete; compare only on identical pinned `match_key` and held-out `eval_role == "held_out"`.

---

### 2.2 Dual-Channel Cost-Per-Solved-Task (`*_per_solved_task`)

Cost channels are **strictly separated** and NEVER blended or substituted for one another.

| KPI Field | Channel Class | Numerator | Denominator |
| :--- | :--- | :--- | :--- |
| `actual_cost_usd_per_solved_task` | **Measured (USD)** | $\sum_{r \in E} \text{actual\_cost\_usd}(r)$ | `solved_count` |
| `actual_tokens_per_solved_task` | **Measured (Tokens)** | $\sum_{r \in E} \text{actual\_total\_tokens}(r)$ | `solved_count` |
| `wall_time_sec_per_solved_task` | **Measured (Clock)** | $\sum_{r \in E} \text{wall\_time\_sec}(r)$ | `solved_count` |
| `estimated_tokens_per_solved_task` | **Estimated (Heuristic)** | $\sum_{r \in E} \text{estimated\_tokens}(r)$ | `solved_count` |

- **Strict `null` Rules (Both Required):**
  1. **Zero Solved Tasks:** If `solved_count == 0`, return `null` (never `0` or `Infinity`) with `null_reason = "zero_solved_tasks"`.
  2. **Strict Channel Completeness:** If **any** eligible run $r \in E$ (including failed or `timed_out` runs) has `channel_value is None`, return `null` with `null_reason = "incomplete_channel_telemetry"` and report `missing_count`. Summing partial telemetry would artificially understate total cost per solved task.
- **Labeling Rule:** `estimated_tokens_per_solved_task` MUST always be tagged `"estimated"` (never `"measured"`).
- **Caveats:** Provider-reported cost cannot see hidden IDE/background traffic; wall time includes local machine/network variance. Compare pinned models only.

---

### 2.3 Dual-Channel Token Estimation Error (`token_estimate_error` & `token_estimate_abs_error`)

Per human review resolution (Phase `6.1`), **both** signed bias and unsigned accuracy magnitude are tracked:

- **Eligibility:** Both `actual_total_tokens` and `estimated_tokens` are non-null **and** `actual_total_tokens > 0`.
- **Per-Run Signed Relative Error (Bias — v1.0 `control_observer.py` contract):**
  $$\text{token\_estimate\_error} = \frac{\text{estimated\_tokens} - \text{actual\_total\_tokens}}{\text{actual\_total\_tokens}}$$
  - Positive (`> 0`) = overestimate; negative (`< 0`) = underestimate.
- **Per-Run Absolute Relative Error (Magnitude — `PLAN_05` §7 KPI):**
  $$\text{token\_estimate\_abs\_error} = \frac{|\text{estimated\_tokens} - \text{actual\_total\_tokens}|}{\text{actual\_total\_tokens}}$$
- **Batch / Arm Aggregates (over eligible non-null pairs $M$):**
  - **Headline Accuracy (`token_estimate_mape`):** $\frac{1}{|M|} \sum_{r \in M} \text{token\_estimate\_abs\_error}(r)$ (prevents `+` and `-` errors from cancelling to `0.0`).
  - **Directional Bias (`token_estimate_bias_mean`):** $\frac{1}{|M|} \sum_{r \in M} \text{token\_estimate\_error}(r)$.
- **`null` Rule:** Per-run values are strictly `null` if either field is `null` or `actual_total_tokens <= 0`. Aggregates are `null` if $|M| == 0$; always report `observed = |M|` alongside `total`.

---

### 2.4 Repeat-Rejection Avoidance & Observer Repeat-Error Reduction

Tracked at two complementary levels:

#### A. Paired Observer Level (Runs Across Arms A / B / C)

- **Mean Repeat Errors (`repeat_error_count_mean`):** $\frac{1}{|E|} \sum_{r \in E} \text{repeat\_error\_count}(r)$ (`null` if $|E| == 0$).
- **Zero-Repeat-Error Rate (`zero_repeat_error_rate`):** $\frac{\text{count}(r \in E : \text{repeat\_error\_count} == 0)}{|E|}$ (`null` if $|E| == 0$).
- **Paired Relative Reduction (`repeat_error_relative_reduction`):**
  For an ordered comparison pair `(treatment, baseline)` — specifically `(C, A)`, `(C, B)`, or `(B, A)`:
  $$\text{repeat\_error\_relative\_reduction} = \frac{\text{baseline\_mean} - \text{treatment\_mean}}{\text{baseline\_mean}}$$
  - **Sign Convention:** Positive (`> 0`) unambiguously means **fewer** repeat errors in the treatment arm (e.g., `+0.75` = 75% reduction); negative (`< 0`) means **more** repeat errors in treatment.
  - **`null` Rule:** Strictly `null` if `baseline_mean is None`, `treatment_mean is None`, or `baseline_mean <= 0` (never divide by zero).

#### B. SIM Ledger Level (Longitudinal Self-Hosting Memory)

- **Repeat Rejection Count (`repeat_rejection_count`):** Count of `Rejected` ledger entries whose `problem_id` already appeared in an earlier `Rejected` entry (chronological, zero future leakage; `crsi_kit/metrics.py`).
- **Reuse Opportunities (`reuse_opportunities`):** Count of subsequent attempts on any `problem_id` that already has a prior `Rejected` entry (or matching failure signature).
- **Repeat-Rejection Rate:** $\frac{\text{repeat\_rejection\_count}}{\text{reuse\_opportunities}}$ (`null` if `reuse_opportunities == 0`).
- **Repeat-Rejection Avoidance Rate:** $1 - \frac{\text{repeat\_rejection\_count}}{\text{reuse\_opportunities}}$ (`null` if `reuse_opportunities == 0`).
- **Caveats:** Depends on deterministic signature normalization (`crsi_kit/error_signatures.py`) and consistent `problem_id` discipline.

---

### 2.5 Post-Hoc Rework Rate (`post_hoc_rework_rate`)

- **Scope:** Chronological SIM ledger (`crsi_kit/metrics.py`) or linked post-acceptance human-tagged rework events.
- **Numerator:** `post_hoc_fix_count` = count of entries flagged `is_post_hoc_fix == True` (genuine bug/regression/hotfix follow-up touching a previously `Accepted` target, with false-positive exclusion for neutral identifiers such as `fixture`, `prefix`, `suffix`, `post_hoc_fix_metric`).
- **Denominator:** `accepted_total` = total count of `Accepted` entries.
- **Formula:**
  $$\text{post\_hoc\_rework\_rate} = \frac{\text{post\_hoc\_fix\_count}}{\text{accepted\_total}}$$
- **`null` Rule:** Returns `null` if `accepted_total == 0`.
- **Caveats:** Partial heuristic/manual attribution; chronological scan enforces zero future leakage.

---

### 2.6 Unreverted Regression Rate (`unreverted_regression_rate`)

- **Scope:** Eligible observer runs ($E$) with non-null `unreverted_regression`.
- **Numerator:** `unreverted_regression_count = count(r in E where unreverted_regression is True)`.
- **Denominator:** `observed = count(r in E where unreverted_regression is not None)`.
- **Formula:**
  $$\text{unreverted\_regression\_rate} = \frac{\text{unreverted\_regression\_count}}{\text{observed}}$$
- **`null` Rule:** Returns `null` if `observed == 0`.
- **Caveats:** Only detects regressions covered by baseline checks.

---

### 2.7 Paired Deltas (`pairwise_deltas`)

- **Arm Pairs:** `(arm_c_full_crsi vs arm_a_control)`, `(arm_c_full_crsi vs arm_b_fts5)`, `(arm_b_fts5 vs arm_a_control)`.
- **Per-Group Delta:** For each matched group $g$ containing both arms `(left, right)`:
  $$\Delta_g = \text{stat}(\text{left}_g) - \text{stat}(\text{right}_g)$$
  - Higher-is-better metrics (`verified_solve_rate`, `verified_score`): positive $\Delta$ favors `left`.
  - Lower-is-better metrics (`wall_time_sec`, `repeat_error_count`, `unreverted_regression_rate`, `actual_total_tokens`, `actual_cost_usd`, `estimated_tokens`, `*_per_solved_task`): negative $\Delta$ favors `left`.
  - Exception with explicit directionality: `repeat_error_relative_reduction` uses `(right - left) / right` so positive unambiguously means fewer repeat errors (§2.4).
- **Overall Paired Aggregation:** Mean (and optional median) of non-null $\Delta_g$ across all matched groups containing the pair, plus `win / tie / loss` counts and `observed / paired_group_count`.
- **`null` Rule:** $\Delta_g$ is `null` if either arm's stat is `null`. Overall delta is `null` if `observed == 0`.

---

## 3. Repeatability (`K`), Evidence Sufficiency & Conservative Statistical Summary

Default thresholds from `docs/plans/MEASUREMENT_PROTOCOL.md`:
- `min_matched_tasks = 10` (pre-registered `T01`–`T12`, 10 minimum)
- `min_attempts_per_arm = 2` (`K >= 2`; `K = 3` where budget permits)

### Mandatory `"descriptive / insufficient evidence"` Auto-Tagging

A comparison report MUST be tagged `evidence_label = "descriptive / insufficient evidence"` (`is_sufficient = False`) whenever **ANY** of the following hold:

1. `matched_tasks == 0` (`no_matched_pairs`) or `matched_tasks < min_matched_tasks`
2. `min_attempts_per_arm_observed < min_attempts_per_arm` (e.g., single-run `K = 1`)
3. `effective_evidence_tier in {"mechanism_test", "dev_signal", "held_out_single_run"}` (conservative rollup: minimum rank across observed tiers)
4. `unpinned_model_metadata == True` (any of `provider`, `model_id`, `model_version` is `null`)
5. `mismatched_groups > 0` (cross-commit / cross-model / cross-protocol contamination detected)

### Conservative Statistical Caveats (Plan 6.4 Contract)

- When `is_sufficient == False`:
  - Report **descriptive summaries only** (raw `k/n` counts, arm means, per-group paired deltas, win/tie/loss counts).
  - **Suppress inferential p-values and significance claims** (`inferential_stats_suppressed = True`).
- When `is_sufficient == True`:
  - Report paired nonparametric summaries (exact two-sided sign test on per-task paired deltas and/or deterministic seeded bootstrap CI with recorded seed) alongside raw counts, exclusions, and `timeout_count`.
  - Never claim causal generalization beyond the tested task suite, pinned model/version, and repository snapshot.

---

## 4. Test Vector Matrix (`tests/fixtures/plan6_metric_test_vectors.json`)

| Vector ID | Scenario Tested | Key Invariants Verified |
| :--- | :--- | :--- |
| `TV-01` | Balanced 3-arm matched batch (`K = 2`, 2 tasks, complete telemetry) | Solve rate, all 4 cost-per-solved-task channels, paired deltas, `(baseline - treatment) / baseline` repeat-error reduction, signed bias (`0.0`) vs. headline MAPE (`0.15`) non-cancellation. |
| `TV-02` | Zero-solved-task arm (`solved_count = 0`) | All 4 cost-per-solved-task channels and paired cost delta strictly `null` (never `0` or `Infinity`), with `zero_solved_tasks` reason. |
| `TV-03` | Partial `actual_cost_usd` (`null` on 1/2 runs) & `actual_total_tokens = 0` | Strict completeness rule yields `actual_cost_usd_per_solved_task = null`; `token_estimate_error` & `token_estimate_abs_error` strictly `null` when `actual <= 0`; wall-time & estimated channels stay valid. |
| `TV-04` | Single-run (`K = 1`), small-N, unpinned `model_version = null`, zero baseline repeat errors | Auto-tagged `"descriptive / insufficient evidence"`, `inferential_stats_suppressed = True`, `repeat_error_relative_reduction = null` when `baseline_mean == 0`. |
| `TV-05` | SIM ledger post-hoc rework & repeat-rejection avoidance (`+ TV-05b` empty ledger) | Exact `post_hoc_rework_rate = 1/4 = 0.25`, false-positive guard on `POST_HOC_FIX_METRIC`/`fixture`, `repeat_rejection_count = 1`, zero-opportunity `null`. |
| `TV-06` | Anti-survivorship `timed_out`, exclusions (`rate_limited`, `aborted`) & commit-SHA mismatch | `timed_out` counted as `verified_passed = False` (solve rate `1/2 = 0.5`, NOT `1/1 = 1.0`) with `timeout_count = 1` and elapsed cost included; `rate_limited`/`aborted` excluded; cross-commit pairing refused. |

---

## 5. Human Ratification Checklist (Phase `6.1` Gate)

- [x] Dual `token_estimate_error` (signed bias, v1.0 compatible) + `token_estimate_abs_error` / `token_estimate_mape` (headline accuracy) approved.
- [x] Anti-survivorship `timed_out` inclusion (`verified_passed = False` + separate `timeout_count`) vs. `rate_limited`/`aborted`/`error` exclusions approved.
- [x] Explicit `(baseline_mean - treatment_mean) / baseline_mean` sign convention for `repeat_error_relative_reduction` approved.
- [x] Strict completeness `null` rule for all 4 cost-per-solved-task channels and zero-solved-task `null` handling approved.
- [x] Small-N / `K = 1` `"descriptive / insufficient evidence"` auto-tagging and inferential suppression rules approved.
- [x] Hand-derived test vectors (`TV-01`–`TV-06`) ratified as the Phase `6.2`–`6.4` acceptance oracle.
