# Plan 05D — Executive Proof Dashboard, Automated Live Human Trial & Plan 05 (System-1) Go/No-Go (`v0.9.6` / `v1.0.0-rc`)

> **Goal:** Surface all **Improving**, **Learning**, and **Understanding** proofs visually in `crsi-ui` (zero external CDNs), give the human a 1-command guided paired trial wizard powered by the `PLAN_05A` Passive Control Observer, **finally execute the deferred live `human_trial` from `PLAN_04B` Phase 5 with 100% measurable automated data**, and make the evidence-backed Go/No-Go decision on **System-1 / Jev**.
> **Prerequisite:** `PLAN_05C` (`v0.9.5`) complete.
> **Hard Invariants:** 100% zero-dependency Python 3.11+ stdlib; new modules `<= 500` lines; legacy modules cannot grow; every phase routed through `crsi-run` with `5/5` gate (`score=1.000`, `0` blocking failures).

---

## Agent Checkable Rules (Read Before Any Phase)

1. **Pre-Build 5W1H Alignment:** Run `crsi-sim advise` and confirm **What, Why, Who, Where, When, How, Done Criteria** before editing.
2. **Never Fake `human_trial`:** Phase 3 (`human_trial`) MUST be executed by the real human creator using the automated observer/wizard — AI agents may run Phase 1, Phase 2, and pre-flight dry-runs only, then pause for the human on Phase 3 & Phase 4.
3. **Update Checkboxes With Proof:** Tick `[x]` ONLY after `crsi-run` accepts (`5/5`, `score=1.000`), recording `SIM-XXXX` and commit SHA inline.

---

## Phase 1 — `crsi-ui` Scientific Proof Tab (Pure SVG, Zero CDNs)

**Goal:** Make Improving, Learning, and Understanding metrics instantly understandable in 5 seconds inside `crsi-ui`.

### Checklist
- [ ] **1.1 Add Modular Proof View (`crsi_kit/ui_proof.py`, `<= 450` lines + `crsi_kit/ui_assets/proof_dashboard.js`, `<= 450` lines):**
  - **Improving Panel:** `AR_code` vs `AR_docs`, `pass@k` vs `pass^k`, `PFR`, `RR`, `CPVC`.
  - **Learning Panel:** Treatment vs Control paired delta cards (`Δ score`, `Δ ms`, `Δ repeat errors`), `FWT` / `BWT`, `RFAR`, and pure-SVG **Reliability Diagram** (`ECE` / Brier Score).
  - **Understanding Panel:** `POA`, `OOD_Gain`, `Abstention Precision`, and Blind Human Audit `goodhart_gap`.
  - **Strict Provenance Badge:** Visually separates `human_trial` (verified) from `pilot_subagent` (AI dry-run) and shows `insufficient_n` honestly when $N < 6$.
- [ ] **1.2 Security & UI Tests (`tests/test_v096_proof_ui.py`):** Preserve all CSRF, session-token, and DNS-rebinding guards; keep `ui_server.py <= 804` lines. Pass `5/5` CRSI gate.

**Exit Criteria:** Opening `crsi-ui` -> **Scientific Proof** tab renders live Improving/Learning/Understanding charts with 1-click CSV/JSON export and zero external network calls.

---

## Phase 2 — One-Command Guided Human Trial Wizard (`crsi-sim trial-wizard`)

**Goal:** Eliminate all manual bookkeeping from the human side-by-side trial by automatically orchestrating counterbalanced `B_first` / `C_first` paired tasks using `crsi-run` (Treatment) and `crsi-sim observe` (Control).

### Checklist
- [ ] **2.1 Implement `crsi_kit/trial_wizard.py` (`<= 450` lines):**
  - Guides the human step-by-step: picks counterbalanced order (`B_first` / `C_first`), launches `crsi-sim observe start` for the Control task and `crsi-run` for the Treatment task, collects ms timing / exit codes / diffs / alerts / repeat errors automatically, prompts for a 10-second human stress & audit rating (`1–5`), runs `crsi-sim compare`, and writes a verified `--record-kind human_trial` row to `examples/real_transfer_trial/trial_runs.jsonl` + re-renders `RESULTS.md`.
- [ ] **2.2 Unit & Dry-Run Tests (`tests/test_v096_trial_wizard.py`):** Test full wizard flow on synthetic fixtures (`pilot_subagent` mode) without touching real `human_trial` records. Pass `5/5` CRSI gate.

**Exit Criteria:** A human can run a complete, publication-grade With-CRSI vs. Without-CRSI comparison with `0` manual spreadsheets or stopwatches.

---

## Phase 3 — Execute the Deferred Live `human_trial` (From `PLAN_04B` Phase 5 — Human Required)

**Goal:** Complete the real human proof that was deferred from `PLAN_04B` Phase 5 — now backed by 100% automated telemetry from `crsi-sim observe` and `crsi-sim trial-wizard`.

### Checklist
- [ ] **3.1 Run Paired Live Human Trial(s) via `crsi-sim trial-wizard`:** Execute comparable real tasks With CRSI vs. Without CRSI (automated ms timing, error alerts, diffs, repeat mistakes, and human stress).
- [ ] **3.2 Inspect `crsi-ui` Scientific Proof Tab & Complete Human Fact-Check Checklist (`PLAN_04B` Section 4):** Verify citations, formulas, and raw CSV numbers directly.
- [ ] **3.3 Record Honest `human_trial` Results in `examples/real_transfer_trial/RESULTS.md`:** Zero sugar-coating (win, tie, or loss) and tick off deferred `PLAN_04B` Phase `5.1`–`5.3`.

**Exit Criteria:** Section 2 (`human_trial`) of `examples/real_transfer_trial/RESULTS.md` is populated with real, automated, human-verified telemetry.

---

## Phase 4 — Pre-Registered Go/No-Go Decision (System-1 / Jev & `v1.0.0-rc` Gate)

**Goal:** Make the final data-backed decision on **System-1 / Jev** and tag `v1.0.0-rc` (or iterate based on honest findings).

### Checklist
- [ ] **4.1 Evaluate Pre-Registered Go/No-Go Criteria:** Review `AR_code`, `pass^k`, `Δ_transfer`, `FWT`/`BWT`, `RFAR`, `ECE`/Brier, `POA`, `OOD_Gain`, `Abstention Precision`, and `human_trial` deltas.
- [ ] **4.2 Decide System-1 / Jev Fate:** Unlock System-1 fast local model ONLY if real telemetry proves deterministic retrieval/rules hit a measurable latency or calibration bottleneck; otherwise keep System-1 frozen.
- [ ] **4.3 Final CI Parity (`5/5` gate, `6/6` `harness_eval`, `ruff`, `coverage >= 75%`), Commit, Push & Tag `v1.0.0-rc` (with human approval).**
