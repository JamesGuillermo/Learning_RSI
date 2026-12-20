# Plan 11.6 — Horizon-1 Go/No-Go Closure Bundle (AEGL Ticket `5.2`)

- **Decision:** **`GO`** (Explicit human maintainer approval: `"Approved"`, `2026-12-20T12:05:00Z`)
- **Ticket:** `AEGL-5.2` (Base anchor: commit `d0f086b`, `SIM-0226` Accepted, GitHub Actions CI `8/8` green on run `50621681216`)
- **Plan 12 Status:** **Unlocked** (`[ ] Queued` in roadmap; `ACTIVE_PLAN.json` advances to `AEGL-6.1`)
- **Git Tag Status:** **No `v1.0.0` tag created** (requires separate explicit human approval)
- **Null Telemetry Contract:** `strict_null_never_zero_or_pass` (`actual_cost_usd = null` everywhere unexposed; unassessable rubric dims remain `"not_assessable"` / `null`)
- **Machine-Readable Record:** `.crsi_aegl/closure_bundle/horizon1_closure_record.json`

---

## 1. Horizon-1 Plans `0`–`11` Summary

| Plan | Status | Closure Summary |
| :--- | :---: | :--- |
| Plans `0`–`9` & Side-Quest `2.5` | `[x]` Done | Fail-closed `crsi.eval.v1`, OS-honest execution (`ADR 0001`), CoALA 4×3 firewall (`ADR 0002`), recovery & locking, passive observer, claim-indexed metrics, `/how` + AST Architecture Map, `/no-prose` pruning, monolith decomposition. |
| Plan `10` (`10.1`–`10.3`, `10.5`, `10.4` QA) | `[x]` Done *(caveat)* | OOD transfer & isolation complete. `10.4` automated blinded QA verified under `independent_agent_qa` (`human_scoring_status = "pending"` preserved; NEVER `human_trial`). |
| Plan `11` (`11.1`–`11.3`, `11.5`, `11.5b`, `11.4`, `11.6`) | `[x]` Done *(caveat)* | Proof UI, CI (`8/8` green), license & ruff cleanup complete. `11.4` split strictly into untouched `2/8` human + `8/8` automated paired agent (`0W/4T/0L`). `11.6` **`GO`** signed at `AEGL-5.2`. |

---

## 2. Plan `10.4` Automated Blinded Rubric QA (`independent_agent_qa`)

- **Source:** `examples/cognitive_transfer_bench/plan10_results/plan10_p10_4_automated_qa_summary.json`
- **Provenance:** `scoring_actor = "automated_rubric_auditor"`, `evidence_tier = "independent_agent_qa"`, `human_verified = false`, **`human_scoring_status = "pending"`**.
- **Blinding:** `30` items (`seed = 20261213`, source `mechanism_test`); dual isolated auditors (`auto_auditor_a` `gemini-4-neon-medium` & `auto_auditor_b` `gemini-4-helium-medium`), `0` tool calls, `0` blinding leaks, key opened post-sealing.
- **Agreement:** `120/120` exact match (`1.0000`), `0` score disagreements, `0` assessability disagreements.
- **Correctness Means (`n = 20`/arm):** `arm_a_control = 1.00`, `arm_b_fts5 = 2.60`, `arm_c_full_crsi = 5.00`.
- **Honest Caveat:** `evidence_use`, `maintainability`, and `causal_explanation` remain `90/90` `"not_assessable"` (`mean = null`) because the summary-only packet carries `model_rationale = null` and no raw patch diff.

---

## 3. Plan `11.4` Split Evidence (Anti-Laundering Contract)

Genuine human rows and automated paired agent rows live in strictly separate JSONL files and scorecard bundles:

| Stream | Bundle Path | Evidence Tier | Verified Solve | Mean Wall (s) | Tally / Stats | `actual_cost_usd` |
| :--- | :--- | :--- | :--- | :---: | :--- | :---: |
| **Human Trial `2/8`** *(untouched)* | `.crsi_aegl/closure_bundle/human_trial/` | `paired_human_trial` (`human_verified = true`, `SIM-0188`/`SIM-0191`) | `T02`: A `1/1 (100.0%)`, C `1/1 (100.0%)` | A `83.0` · C `121.0` | `descriptive / insufficient evidence` (`suppressed = true`); `T03/T06/T12` unexecuted by humans | `null` |
| **Automated Paired Agent Trial `8/8`** | `.crsi_aegl/closure_bundle/automated_agent_trial/` | `held_out_agent_trial` / `held_out_single_run` (`human_verified = false`) | `T02/T03/T06/T12`: A `4/4 (100.0%)`, C `4/4 (100.0%)` | A `36.18` · C `66.0375` | **`0W/4T/0L`** · `29/29` isolation · `0` leaks · `suppressed = true` (`N=4, K=1`) | `null` |

---

## 4. AEGL Phases `1`–`4` Live Evidence

- **Phase 1:** `crsi_kit/aegl_feed.py` (`440L`) wired into `crsi-ui`; frozen Stage A manifest `aegl_stage_a_v1` v`1.0.0`.
- **Phase 2:** `72`-run `dev` baseline (`gemini-neon` `medium`, archived at `.crsi_aegl/archive/dev_baseline_neon_runs.jsonl`): `no_sim` `18/24 (75.0%)`, `current_sim` `18/24 (75.0%)`, `sham_candidate` `18/24 (75.0%)` (`24/24` sham parity, `actual_cost_usd = null`).
- **Phase 3:** `3` quarantined candidates (`CAND-3af279e4e1`, `CAND-41c5b786bf`, `CAND-0cea03545f`, all `status = "quarantined"`); adversarial quarantine suite + live CLI wiring.
- **Phase 4 (Verbatim Export in `.crsi_aegl/closure_bundle/aegl_stage_a_holdout/`):**
  - `dev` replay (`72` runs, `gemini-helium-medium`, archived at `.crsi_aegl/archive/dev_replay_helium_runs.jsonl`): `16/24 (66.7%)` → `19/24 (79.2%)` → `24/24 (100.0%)` (`+0.2083`, `INCONCLUSIVE`).
  - One-shot `holdout` (`144` runs, `gemini-helium-medium`, `0` tool calls, `held_out_repeated_runs`): `no_sim` `34/48 (70.8%)`, `current_sim` `37/48 (77.1%)`, `candidate` `37/48 (77.1%)`, delta `+0.0000` (`16/16` ties, `p_value = null`).
  - **Fail-Closed Gate Verdict:** **`REJECT`** (`promotable = false`, `stale = false`) — `G1 PASS`, `G2 REJECT (mde_not_met: 0.0 < 0.1)`, `G3 INCONCLUSIVE (underpowered_or_all_tie_deltas)`, `G4 PASS`, `G5 PASS`, `G6 PASS`. `actual_cost_usd = null` (`actual_tokens = 3,848,317`). Zero re-tuning permitted on this holdout split.

---

## 5. Honest Caveats & Non-Claims

1. **No `human_trial` laundering:** Automated Plan `10.4` (`independent_agent_qa`, `human_scoring_status = "pending"`) and automated Plan `11.4` (`held_out_agent_trial` / `held_out_single_run`) are never merged into or relabeled as `human_trial`.
2. **No efficacy overclaim:** Stage A `dev`-specific convention candidates failed to transfer to unseen `holdout` tasks (`+0.0000` delta); the fail-closed gate rightly emitted `REJECT`.
3. **No release tag:** No `v1.0.0` Git tag was created as part of Ticket `5.2`.
4. **Next Step:** Advance `ACTIVE_PLAN.json` to **`AEGL-6.1`** (Clean-Room Replication & Stage B External OSS Evaluation, `Gemini Neon High`, `<= 80K` tokens).
