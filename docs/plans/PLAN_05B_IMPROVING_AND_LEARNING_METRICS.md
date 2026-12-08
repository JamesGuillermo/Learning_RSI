# Plan 05B — Automated Improving & Learning Proof Engine (`v0.9.4`)

> **Goal:** Implement the exact peer-reviewed **Improving** and **Learning** formulas from the Scientific Proof & Measurement Framework (`PLAN_04B`) in 100% zero-dependency Python 3.11+ stdlib (`crsi_kit/proof_metrics.py`, `<= 450` lines), complete with small-$N$ statistical discipline and adversarial anti-cheating tests.
> **Prerequisite:** `PLAN_05A` (`v0.9.3`) complete.
> **Hard Invariants:** Zero runtime dependencies; new modules `<= 500` lines; legacy modules cannot grow; every phase routed through `crsi-run` with `5/5` gate (`score=1.000`, `0` blocking failures).

---

## Agent Checkable Rules (Read Before Any Phase)

1. **Pre-Build 5W1H Alignment:** Run `crsi-sim advise` and confirm **What, Why, Who, Where, When, How, Done Criteria** before editing.
2. **Exact Peer-Reviewed Math Only:** Implement exact formulas (no approximations without documenting them; never fabricate $p$-values when $N < 6$; never substitute `0` for `null` tokens/cost).
3. **Update Checkboxes With Proof:** Tick `[x]` ONLY after `crsi-run` accepts (`5/5`, `score=1.000`), recording `SIM-XXXX` and commit SHA inline.

---

## Phase 1 — Improving Metrics Engine (`pass@k`, `pass^k`, SWE-bench `AR_code`, CPVC)

**Goal:** Compute verifiable capability, multi-trial reliability, and resource-efficiency metrics from `sim_ledger.json` and trial run logs.

### Checklist
- [ ] **1.1 Implement Improving Formulas in `crsi_kit/proof_metrics.py` (`<= 450` lines total across Phases 1–3):**
  - Unbiased `pass@k` estimator: $\mathbb{E}[1 - \binom{n-c}{k}/\binom{n}{k}]$ (Chen et al., 2021, `arXiv:2107.03374`).
  - Multi-trial consistency `pass^k`: $(c/n)^k$ & exact consecutive-trial pass rate (Yao et al., 2024, $\tau$-bench, `arXiv:2406.12045`).
  - Code-only Resolved / Acceptance Rate `AR_code` (isolating `code` from `docs`, aligned with SWE-bench Verified, Jimenez et al., ICLR 2024, `arXiv:2310.06770`).
  - Post-Hoc Fix Rate (`PFR`), Unreverted Regression Rate (`RR`), and Cost-per-Verified-Change (`CPVC` in tokens, USD, and ms — strictly nullable when unexposed).
- [ ] **1.2 Unit Tests (`tests/test_v094_improving_metrics.py`):** Exact combinatorial edge cases (`c=0`, `c=n`, `k>n`, nullable CPVC). Pass `5/5` CRSI gate.

**Exit Criteria:** All Improving formulas match analytical hand-calculated ground truth to `1e-9` and pass `5/5` gate.

---

## Phase 2 — Continual Learning Metrics Engine (GEM `FWT`/`BWT`, Reflexion `RFAR`, Transfer $\Delta$)

**Goal:** Quantify genuine continual learning across sessions and model switches — separating memory-driven learning from base-model strength.

### Checklist
- [ ] **2.1 Implement Continual Learning Formulas in `crsi_kit/proof_metrics.py`:**
  - **Forward Transfer (`FWT`)** and **Backward Transfer (`BWT` / Anti-Forgetting)** over sequential task matrices $R_{t,i}$ (Lopez-Paz & Ranzato, NeurIPS 2017, GEM, `arXiv:1706.08840`).
  - **Repeat-Failure Avoidance Rate (`RFAR`)** $= 1 - N_{\text{repeat\_rejections}} / N_{\text{opportunities}}$ (Shinn et al., NeurIPS 2023, Reflexion, `arXiv:2303.11366`).
  - **Paired Cross-Session Transfer Gain ($\Delta_{\text{transfer}}$)** $= \text{Score}_{\text{Arm B}} - \text{Score}_{\text{Arm C}}$ from `trial_runs.jsonl` / `trial_compare.py` (strictly separated by `record_kind`: `human_trial` vs `pilot_subagent`).
- [ ] **2.2 Unit Tests (`tests/test_v094_learning_metrics.py`):** Test positive/negative FWT, zero vs catastrophic forgetting BWT, RFAR edge cases, and strict `record_kind` separation. Pass `5/5` CRSI gate.

**Exit Criteria:** Continual learning metrics cleanly flag catastrophic forgetting (`BWT < 0`) and never merge `pilot_subagent` with `human_trial`.

---

## Phase 3 — Calibration (`ECE` & Brier) + Small-$N$ Statistical Rigor

**Goal:** Add Expected Calibration Error (`ECE`), Brier Score decomposition, and exact stdlib paired statistical tests with honest small-$N$ guards.

### Checklist
- [ ] **3.1 Implement `ECE` & Statistical Tests (`crsi_kit/proof_stats.py`, `<= 350` lines):**
  - **Expected Calibration Error (`ECE`)** across $M=10$ bins + **Maximum Calibration Error (`MCE`)** (Guo et al., ICML 2017, `arXiv:1706.04599`) alongside Brier Score (Brier, 1950).
  - Exact **McNemar's test** (paired binary pass/fail), **paired Wilcoxon signed-rank test**, and **deterministic 95% bootstrap CI** (fixed seed, pure stdlib `math`/`random`).
  - **Honest Small-$N$ Guard:** When $N < 6$ paired tasks, return `status: "insufficient_n_case_evidence_only"` and `p_value: null` so the tool NEVER emits misleading significance claims on $N=1$–$5$.
- [ ] **3.2 Wire CLI (`crsi-sim metrics --scientific [--json] [--csv <path>] [--md]`):** Surface Improving, Learning, Calibration, and Statistical Rigor in one structured report.
- [ ] **3.3 Unit Tests (`tests/test_v094_proof_stats.py`):** Validate ECE, McNemar, Wilcoxon, bootstrap CI determinism, and `insufficient_n` guard. Pass `5/5` CRSI gate.

**Exit Criteria:** `crsi-sim metrics --scientific --json` computes all Improving + Learning + Calibration metrics cleanly with zero external dependencies.

---

## Phase 4 — Adversarial Anti-Cheating Audit, CI Parity & `v0.9.4` Release Gate

**Goal:** Fault-test the proof engine against synthetic metric gaming (doc-padding, silent-zero telemetry, $N=1$ $p$-hacking, inverted calibration) and advance to **Plan 05C**.

### Checklist
- [ ] **4.1 Adversarial Proof-Integrity Tests (`tests/test_v094_proof_adversarial.py`):** Verify doc-padding does not inflate `AR_code`, silent-zero tokens are rejected/flagged, `BWT < 0` flags forgetting, and `N < 6` refuses to emit fake $p$-values.
- [ ] **4.2 Full Verification & CI Parity:** Pass `eval_suite/eval.py` (`5/5`), `harness_eval` (`6/6`), `ruff check`, and `coverage >= 75%`.
- [ ] **4.3 Bump to `0.9.4`, Advance `ACTIVE_PLAN.json` to `PLAN_05C` Phase `1`, Commit & Tag `v0.9.4` (with human approval).**
