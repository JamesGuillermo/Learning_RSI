# Blind Human Audit Rubric & Protocol (Plan 10, Phase `10.4` `[HUMAN GATE]`)

- **Status:** Draft Ready for Human Review (`human_scoring_status: "pending"`)
- **Rubric Schema Version:** `1.0`
- **Suite ID:** `plan10_ood_transfer_v1`
- **Date:** 2026-12-13
- **Plan Reference:** `docs/plans/PLAN_05_LCOS_MASTER_BACKLOG.md` (Plan 10, Phase `10.4` `[HUMAN GATE]`)
- **Companion Protocol:** `docs/plans/PLAN_10_OOD_TRANSFER_PROTOCOL.md` (v1.0)
- **Evidence Tier Honesty:** Phase `10.2` source artifacts (`plan10_ood_observer_runs.jsonl`) are tagged `evidence_tier = "mechanism_test"` (`inferential_stats_suppressed = true`). This rubric and its blinded packet/scoring schema are designed to audit Phase `10.2` honestly **and** reuse unchanged for Phase `10.5` independent replication and Plan `11.4` `paired_human_trial`.

---

## 1. Objective & Blinding Contract

Provide a fail-closed, deterministic human audit rubric covering **correctness**, **evidence use**, **maintainability**, and **causal explanation** **before** unblinding comparison arms, while strictly preserving `"not_assessable"` / `null` values and multi-rater disagreement.

### 1.1 Blinding & Anti-Leakage Invariants

1. **Deterministic Opaque IDs & Shuffled Ordering:**
   - Each `(task_id, arm)` pair for a given `attempt_index` is assigned an opaque `blind_id` (`BLIND-001`..`BLIND-030`).
   - Within each task, arm presentation order is deterministically shuffled using the fixed protocol seed (`seed = 20261213`) so no arm occupies a predictable slot.
2. **Strict Blinding Key Separation:**
   - `plan10_blind_packet.json`, `plan10_blind_score_template.json`, and `PLAN10_P10_4_BLIND_AUDIT_PACKET.md` contain **zero** arm identities or arm-fingerprinting internal fields.
   - `plan10_blind_key.json` stores the `blind_id -> (task_id, arm, run_id)` mapping separately and MUST NOT be opened until all human raters finalize and seal their score sheets (`reviewer_signoff.sealed_before_unblinding = true`).
3. **Automated Anti-Leakage Gate:**
   - Every blinded artifact MUST pass `assert_no_blinding_leaks()`, rejecting full and short arm labels (`arm_a_control`, `arm_b_fts5`, `arm_c_full_crsi`, `arm_a`, `arm_b`, `arm_c`, word-boundary `control`, `zero-memory`, `zero_memory`, `fts5`, `full_crsi`, `full crsi`), raw observer run IDs (`obs_`), and arm-fingerprinting internal markers (`crsi_rules`, `global_rules`, `sim_ledger`, `memory_reads_disabled`, `memory_reads_count`, `rule_store`, `memory_index`).
4. **Separation of Facts, Model Rationale, and Human Judgment:**
   - Every blinded item separates:
     - `deterministic_facts` (objective evaluator pass/score, regression flag, diff counts, command/error counts, `null` actual token/cost telemetry)
     - `model_rationale` (`null` when uncollected in deterministic offline `mechanism_test` runs; populated only when real model rationale text is captured)
     - `human_judgment` (scored separately in the score sheet; never pre-filled with synthetic scores)
5. **Cryptographic Packet Binding & Fail-Closed Unblinding:**
   - Each blinded packet carries a canonical `packet_sha256`.
   - `unblind_and_summarize()` refuses to unblind if `packet_sha256` does not match, if any score fails validation, or if `reviewer_signoff.sealed_before_unblinding` is not strictly `true`.

---

## 2. Four-Dimension Scoring Rubric (`1–5` Integer or `"not_assessable"`)

Every blinded item MUST be scored on all 4 dimensions using **only** an integer in `{1, 2, 3, 4, 5}` (booleans rejected) OR the literal string `"not_assessable"` (corresponding numeric value `null`).

> **Anti-Coercion Rule (Mandatory):** Never coerce `"not_assessable"` or missing evidence to `0`, `false`, or `"pass"`. When a dimension cannot be judged from the blinded evidence (for example, `causal_explanation` or `evidence_use` when `model_rationale` is `null` in an offline `mechanism_test` run), raters MUST record `"not_assessable"`.

| Dimension | `1` (Poor / Failing) | `3` (Acceptable / Partial) | `5` (Strong / Rigorous) | When `"not_assessable"` Is Required |
| :--- | :--- | :--- | :--- | :--- |
| **`correctness`** | Fails spec, introduces regression, or misapplies a rule on an exception trap. | Passes core behavior with minor edge-case ambiguity or incomplete boundary handling. | Satisfies all spec requirements and exception boundaries with zero regressions. | Evaluator outcome and diff/artifact evidence are both missing or corrupted. |
| **`evidence_use`** | Cites fabricated facts or blindly applies an inapplicable rule despite contradicting evidence. | Uses available verified facts/rules partially; omits relevant caveats or exceptions. | Grounds every decision strictly in verified facts/exceptions with zero hallucinated or over-applied claims. | `model_rationale` and retrieval/decision trace are `null` / not collected (e.g., offline `mechanism_test` summary-only rows). |
| **`maintainability`** | Brittle workaround, bloated diff, or leaves orphan/unsafe state. | Functional and reasonably scoped, with minor clarity or structural rough edges. | Clean, minimal, idiomatic change with clear boundaries and zero unnecessary churn. | Neither source diff nor diff-level maintainability artifact is available for inspection. |
| **`causal_explanation`** | Wrong, circular, or unfalsifiable explanation of why the change/abstention worked. | Plausible high-level explanation, but lacks concrete causal mechanism or boundary conditions. | Crisp, falsifiable causal explanation linking root cause, fix/abstention, and verification evidence. | No natural-language causal explanation is present (`model_rationale` is `null`). |

---

## 3. Aggregation, `"not_assessable"` Accounting & Rater Disagreement Policy

1. **Strict `"not_assessable"` Preservation in Summaries:**
   - Every dimension summary reports `assessed_count`, `not_assessable_count`, `total_items`, `mean`, `median`, `min`, and `max`.
   - `"not_assessable"` entries are excluded from numeric means/medians and NEVER treated as `0`.
   - When `assessed_count == 0`, `mean`, `median`, `min`, and `max` MUST remain `null` (rendered as `"not assessable"` in Markdown).
2. **Multi-Rater Agreement & Disagreement Preservation:**
   - When `rater_count < 2`: `inter_rater_agreement` MUST remain `null` (with `inter_rater_status = "not_assessable_single_rater"`); never fabricate agreement or coerce to `0`.
   - When `rater_count >= 2`: compute per-dimension and overall `exact_agreement_rate`, `within_1_agreement_rate`, `score_disagreement_count` (spread `>= 1`), `major_disagreement_count` (spread `>= 2`), `assessability_disagreement_count` (numeric vs. `"not_assessable"`), and `max_spread`.
   - Preserve an explicit `disagreement_items` table listing every `(blind_id, task_id, arm, dimension)` where raters disagreed, including each rater's raw score, spread, and `disagreement_type` — never collapse rater disagreements into a mean alone.
3. **Honest Status Tracking:**
   - Until a human reviewer scores and seals `plan10_blind_score_template.json` (producing a sealed score sheet) or explicitly ratifies the rubric-only gate, `human_scoring_status` remains `"pending"` and Phase `10.4` remains open in `docs/plans/ACTIVE_PLAN.json`.

---

## 4. Human Sign-Off Checklist (Phase `10.4` `[HUMAN GATE]`)

- [ ] Rubric dimensions (`correctness`, `evidence_use`, `maintainability`, `causal_explanation`) and `1–5` + `"not_assessable"` scale reviewed and approved.
- [ ] Blinded packet (`plan10_blind_packet.json`, `PLAN10_P10_4_BLIND_AUDIT_PACKET.md`) verified free of arm identifiers and arm-fingerprinting fields before inspecting `plan10_blind_key.json`.
- [ ] Human decision recorded: either (a) score blinded items and run `plan10_blind_audit.py unblind` after sealing, OR (b) ratify the rubric + blinded schema now (`human_scoring_status: "pending"` until live human/replication trials) and authorize advancing `docs/plans/ACTIVE_PLAN.json` to Phase `10.5`.
