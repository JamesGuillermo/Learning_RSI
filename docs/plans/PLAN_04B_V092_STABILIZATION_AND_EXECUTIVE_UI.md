# Plan 04B — `v0.9.2` Stabilization, Honest Analytics, Executive Dashboard & Conversation-Gist Replay

> **Alignment Source:** Creator's Matt Pocock-style `/grill-me` baseline decisions (`2026-12-07`) + empirical audit of `v0.9.1` (`319d08a`) and live human-test insights.  
> **North Star:** Build a modular, Lego-like, safety-first **memory & verification brain** that saves compute/tokens for budget-constrained builders, gives humans instant visual clarity (reporting-analyst grade data & charts), avoids spaghetti code, and stays 100% zero-dependency Python 3.11+ stdlib.  
> **Plan 05 (System-1 Fast Decision Layer / Jev-style Local Model):** **FROZEN** until Phases `1`–`5` below pass and are proven in real human daily work.

---

## Agent Checkable Rules (Read Before Any Phase)

1. **Pre-Build 5W1H Alignment:** Before editing any files, run `crsi-sim advise` and confirm **What, Why, Who, Where, When, How, and "Done" criteria** with the human.
2. **Isolation & Gate:** Route every change through `crsi-run snapshot` (1–2 existing files) or `crsi-run worktree start --reuse-verified-head` (3+ or new files). Never hide `Rejected` runs.
3. **Anti-Spaghetti Ratchet:** Every new module in `crsi_kit/` MUST stay **`<= 500` lines**; legacy modules can only shrink (enforced by `eval_suite/eval.py`).
4. **Update Checkboxes With Proof:** Mark a task `[x]` ONLY after `crsi-run` accepts it (`5/5`, `score=1.000`), and record the exact `SIM-XXXX` ID and commit SHA inline.

---

## Completed Pre-Work (`v0.9.2` Foundation — Already Verified on Local `main`)

- [x] **Pre-0.1 — Honest Risk & ML Calibration (`0e22e28`, `SIM-0091`):** `calibrate_risk_advisor()` now flags inverted buckets, untested `high=0`, and `0%`-recall ML holdout instead of falsely reporting "consistent".
- [x] **Pre-0.2 — Automated Verification & Anti-Spaghetti Gate (`294926f`, `SIM-0092`):** Added module-size ratchet (`<= 500` new cap), 5-line `--card` output, fault-injection tests (`tests/test_v092_verification_gate.py`), and CI retrieval benchmarks + `ruff examples`.
- [x] **Pre-0.3 — Surgical De-Spaghetti CLI Split (`3385abc`, `SIM-0093`):** Extracted `loop_cli.py` (310L), `sim_cli.py` (264L), `sim_cli_parser.py` (288L), `sim_memory_cli.py` (358L); shrunk `loop_runner.py` (-282L) and `sim_store.py` (-865L) with tightened ratchet caps.
- [x] **Pre-0.4 — Dogfood Conditional Rules & Maintainer Row (`8b35a33`, `SIM-0094`):** Activated `RULE-0001`–`RULE-0004` in `crsi_rules.jsonl` and added Maintainer/Contributor quick-start row to `README.md`.
- [x] **Pre-0.5 — 80/20 Feynman Visual Guides (`f210d4c`, `SIM-0095`):** Added `docs/CRSI_80_20_FEYNMAN_GUIDE.md` and interactive offline `docs/CRSI_80_20_FEYNMAN_GUIDE.html`.
- [x] **Pre-0.6 — Sandbox Hygiene Isolation (this commit):** Ignore personal human-test sandbox in `.gitignore` and `tests/test_hygiene.py` so `Learning_RSI` stays clean and `--reuse-verified-head` stays ~6s.

---

## Phase 1 — Clean Analytics Dataset, Auto-Categorized Runs & Token-Efficient Conversation-Gist Log

**Goal:** Give reporting-analyst-grade, non-misleading datasets for both **project changes** (`sim_ledger.json`) and **human-readable conversation replay** (`gists.jsonl`), while keeping AI token usage minimal.

### Checklist
- [x] **1.1 Auto-categorize every SIM run (`change_category`, `SIM-0097`):** Deterministically classify target files into `code | tests | eval | docs | mixed` so doc/plan updates are still tracked without inflating **Code Acceptance Rate**.
- [x] **1.2 Bug-free `post_hoc_fix_count` (`SIM-0097`):** Detect genuine post-acceptance bug-fix follow-ups on previously accepted targets without false positives on feature names containing `"FIX"` (e.g., `PHASE7_POST_HOC_FIX_METRIC`).
- [x] **1.3 Flat Analytics Dataset Export (`crsi_kit/metrics.py`, 347 lines `<= 350`, `SIM-0097`):** Export 1-row-per-run CSV/JSON (`id, timestamp, problem_id, change_category, verdict, model, baseline_score, candidate_score, score_delta, eval_duration_ms, is_post_hoc_fix, ledger_tokens_est, status_brief_tokens_est, tokens_saved_pct`) via CLI (`crsi-sim metrics [--csv <path>] [--json]`).
- [x] **1.4 Token-Efficient Conversation & Idea Replay Log (`SIM-0097`):**
  - Extended `crsi-sim gist` with a compact, human-readable Markdown table renderer + CSV export (`crsi-sim gist export --csv / --md`) capturing **5W1H context** (`who/when/where/what/why/how` via compact fields/tags, `<= 400`-char compressed summary, `open_question`, `epistemic_status`, `recurrence_count`).
  - Gives humans a clean, browsable replay of past brainstorming/decisions without maintaining a bloated manual `CONVERSATION_LOG.md`, while `crsi-status` pulls only top relevance-weighted entries under `--context-budget`.
- [x] **1.5 Gate uncalibrated ML blending off by default (`SIM-0097`):** Require explicit opt-in (`--use-ml` in CLI / `use_ml=True`) or verified holdout calibration (`is_ml_holdout_calibrated`) before `ml_advisor` blends into deterministic `assess_edit_risk()` scores.
- [x] **1.6 Unit tests + `5/5` CRSI gate (`SIM-0097`):** Added `tests/test_v092_metrics_and_gist_export.py` covering category separation, zero false-positive `post_hoc_fix`, CSV/MD escaping, and ML default gating (`5/5`, `score=1.000`).

**Exit Criteria:** `crsi-sim metrics --json` separates Code vs. Docs acceptance rates cleanly, `post_hoc_fix_count` has `0` false positives, `crsi-sim gist export` renders a token-efficient human replay table + CSV, and `5/5` gate passes.

---

## Phase 2 — `crsi-ui` Executive Dashboard (Default Tab) + Preserve Classic Pipeline

**Goal:** Make `crsi-ui` instantly absorbable for humans in 5 seconds while preserving the classic ComfyUI node pipeline untouched as a second tab.

### Checklist
- [x] **2.1 Executive Dashboard as Default Tab (`SIM-0098`):**
  - Top 5-line **Health Card** (`eval_suite/eval.py --fast-only --card` status via instant derived card + 1-click `POST /api/actions/health-card` + background warm-up).
  - **4 KPI Cards:** Current Score, **Code-Only** Acceptance Rate (with Docs/Plan count shown separately), Repeat Rejections & Honest Post-Hoc Fix Count, and Context Tokens Saved (`Full Ledger vs crsi-status Brief`).
  - **Visual Charts (zero external CDNs, pure SVG):** Score Progression, Accepted vs. Rejected, Ledger vs. Brief Token Savings, and Category Breakdown (`code` vs `tests` vs `eval` vs `docs` vs `mixed`).
  - **Filterable `1-Line Story Table`** (filter by Model, Verdict, Category, Problem ID + Metrics CSV export).
  - **Active Conditional Rules (`crsi_rules.jsonl`) & Conversation/Gist Replay Panel** (searchable, filterable by kind/epistemic status, showing `open_question` threads + Gists CSV/MD exports) in modular `crsi_kit/ui_dashboard.py` (318L) and `crsi_kit/ui_assets/executive_dashboard.js` (372L).
- [x] **2.2 Preserve Classic ComfyUI Pipeline (`SIM-0098`):** Kept the existing 6-node ComfyUI live SSE pipeline, diffs, and Pre-Edit Risk Advisor 100% intact under **`Pipeline (Classic)`** tab (defaulting `/api/advise` `use_ml=False` unless toggled on; `crsi_kit/ui_server.py` shrunk to 800L `<= 804`).
- [x] **2.3 Security & UI Tests (`SIM-0098`):** Preserved all session-token, CSRF, and DNS-rebinding guards (`tests/test_v085_phase3_web_studio_security.py`, `tests/test_ui_and_sync.py`) and added `tests/test_v092_executive_ui.py` (`5/5` gate, `score=1.000`).

**Exit Criteria:** Opening `crsi-ui` lands on the clean Executive Dashboard by default, switching to `Pipeline (Classic)` works identically to `v0.9.1`, and all UI + security tests pass (`5/5` gate).

---

## Phase 3 — Eval Speed Optimization (`<= 60s` Target on Windows)

**Goal:** Bring full `eval_suite/eval.py` runtime down from `~180s` toward **`<= 60s`** on Windows without weakening or deleting a single test assertion.

### Checklist
- [x] **3.1 Profile top 10 slowest tests & readiness checks (`SIM-0099`):** Recorded exact Windows baseline (`247.0s` full `eval_suite/eval.py` — `unit_tests` `189.3s`, `readiness_sim` `56.2s`, `privacy_hygiene` `1.1s`; Phase 2 was `206.6s`) and ranked top 10 slowest unit tests (`test_v060_phase1_sim_vs_no_sim_benchmark` `18.48s` #1) and readiness checks (`SIM vs no-SIM A/B benchmark ROI` `20.11s` #1).
- [x] **3.2 Optimize redundant overhead without weakening assertions (`SIM-0099`):** Parallelized the 6 independent tasks per arm + both isolated arms in `examples/sim_ab_benchmark/run_ab_benchmark.py`, added bounded module-level parallel `unit_tests` (`--workers`, default `min(6, cpu_count)`) + concurrent `readiness_sim` execution in `eval_suite/eval.py`, and added `tests/test_v092_eval_speed.py` — **0 existing test files modified, 100% assertion coverage & process isolation preserved**.
- [x] **3.3 Measure before vs. after runtime (`SIM-0099`):** Full `eval_suite/eval.py` dropped from **`247.0s`** baseline (`206.6s` in Phase 2) to **`68.3s`** standalone (**`69.8s`** worktree eval; `5/5`, `score=1.000`, `0` blocking failures) — a **3.61x speedup (`-72.3%`, `-178.7s`)** on Windows.

**Exit Criteria:** Full `eval_suite/eval.py` passes `5/5` with zero weakened tests and measurably lower runtime (target `<= 60s`).

---

## Phase 4 — Embed 5W1H Pre-Build Alignment & Compact Chat-End Ritual in `START_PROMPT.md`

**Goal:** Eliminate AI misalignment before coding starts and make end-of-chat conversation logging effortless and token-efficient.

### Checklist
- [x] **4.1 Add 5W1H Pre-Build Grill Check to `START_PROMPT.md` (`SIM-0100`):** Added concise **What, Why, Who, Where, When, How, and Done Criteria** pre-build check (requiring clarifying questions before editing) to Box 1 in `START_PROMPT.md` (50 lines total) and synced `_render_start_prompt()` in `crsi_kit/init_project.py` (shrunk `811 -> 799` lines, under the `811` ratchet cap).
- [x] **4.2 Upgrade Box 2b (Chat-End Conversation-Gist Distillation, `SIM-0100`):** Documented the compact 1-line `crsi-sim gist add` + `crsi-sim gist export --md` / `--csv` visual replay workflow in both `START_PROMPT.md` and `crsi_kit/init_project.py`, verified by `tests/test_v092_start_prompt_and_harness.py`.
- [x] **4.3 Verify `harness_eval` (`6/6`, `SIM-0100`):** Verified `python -m crsi_kit.harness_eval --project-dir .` (`6/6`, `score=1.000`, `0` blocking failures) and full `5/5` CRSI worktree gate (`score=1.000`, `0` blocking failures, `63.3s`).

**Exit Criteria:** `python -m crsi_kit.harness_eval --project-dir .` passes `6/6` and `START_PROMPT.md` stays concise and scannable.

---

## Phase 5 — Guided Side-by-Side Human Proof (`v0.9.2` Go/No-Go Gate Before Plan 05) — _DEFERRED (NOT ERASED)_

> **Deferred by Creator (`2026-12-08`, NOT ERASED — Carried Forward to `PLAN_05D` Phase 3):** Phases `1`–`4` are complete, verified (`5/5` gate + `6/6` `harness_eval`), and tagged as **`v0.9.2`** for immediate use in other projects, with `PILOT-N2-20261207` (`pilot_subagent`, Arm B `10/10` vs Arm C `9/10`) logged separately in `examples/real_transfer_trial/RESULTS.md`. **Live `human_trial` (`5.1`–`5.4`) is explicitly DEFERRED (not erased and not falsely ticked)** until the automated **Passive No-CRSI Control Observer** and **Scientific Proof & Measurement Framework** (`PLAN_05A` -> `PLAN_05B` -> `PLAN_05C` -> `PLAN_05D`) are built, so both With-CRSI and Without-CRSI sessions generate objective ms-level telemetry, alerts, diffs, and statistical comparisons automatically.

**Goal:** Run 1 simple, guided, honest side-by-side human comparison (With CRSI vs. Without CRSI) and inspect the real dataset on the new Executive Dashboard before deciding on **Plan 05 (System-1 / Jev fast decision layer)**.

### Checklist
- [ ] **5.1 Step-by-step guided human trial:** Pick 2 small, comparable real tasks — run Task A **with** `crsi-kit` and Task B **without** `crsi-kit`, recording honest time, bugs, repeat mistakes, and human stress.
- [ ] **5.2 Review Executive Dashboard & exported CSV dataset** together.
- [ ] **5.3 Record honest `human_trial` entry** in `examples/real_transfer_trial/RESULTS.md` (win, tie, or loss — zero sugar-coating).
- [ ] **5.4 Go/No-Go Decision on `v0.9.2` Tag & Plan 05 (System-1 / Jev):** Decide whether to tag `v0.9.2` and whether a System-1 decision layer is justified by the real data.

---

## Scientific Proof & Measurement Framework (Concluding Standard for Phase 5 & Beyond)

> **Why this section exists:** Saying an agent is "getting smarter" is meaningless unless we separate **Improving**, **Learning**, and **Understanding** using peer-reviewed, open-source industry standards — and verify every claim against a human-audited ground truth (preventing Goodhart's Law / benchmark gaming).

### 1. Three Distinct Constructs — Formulas, Industry Standards, and What They Prove

#### A. Is the Agent **Improving**? *(Task Capability, Reliability & Cost Efficiency)*
An agent is **improving** only if it solves more real, human-verified tasks reliably without regressions and at equal or lower resource cost.

| Metric | Exact Formula | Industry / Research Standard | How `crsi-kit` Measures It & Why It Matters |
| :--- | :--- | :--- | :--- |
| **Resolved Rate / Code Acceptance Rate** | $\text{AR}_{\text{code}} = \frac{N_{\text{accepted,code}}}{N_{\text{accepted,code}} + N_{\text{rejected,code}}}$ | **SWE-bench / SWE-bench Verified** (Jimenez et al., ICLR 2024, `arXiv:2310.06770`; 500 human-audited solvable tasks) | `crsi-sim metrics --json` isolates `code_acceptance_rate` from `docs` edits so doc updates never inflate code capability. |
| **Unbiased $\text{pass@k}$** | $\text{pass@k} = \mathbb{E}\!\left[1 - \frac{\binom{n-c}{k}}{\binom{n}{k}}\right]$ | **Codex / HumanEval** (Chen et al., 2021, `arXiv:2107.03374`) | Measures peak capability across $k$ attempts on executable unit tests rather than surface string similarity. |
| **Consistency ($\text{pass}^k$)** | $\text{pass}^k = \left(\frac{c}{n}\right)^k$ (or exact fraction passing all $k$ consecutive trials) | **$\tau$-bench** (Yao et al., 2024, `arXiv:2406.12045`, Sierra) | Proves production reliability: an agent that passes once by luck ($\text{pass@1}$) but fails on retries has low $\text{pass}^k$. |
| **Post-Hoc Fix & Regression Rate** | $\text{PFR} = \frac{N_{\text{post\_hoc\_fix}}}{N_{\text{accepted,code}}}$, $\text{RR} = \frac{N_{\text{unreverted\_regressions}}}{N_{\text{accepted}}}$ | **DORA Change Failure Rate** + `crsi-run` auto-revert gate | `crsi-sim metrics` tracks `post_hoc_fix_count`; `crsi-run` enforces $\text{RR} = 0$ via hard auto-revert on score drop or `blocking_failures`. |
| **Cost per Verified Change (CPVC)** | $\text{CPVC} = \frac{\text{Total Tokens (or USD, or Wall-Clock s)}}{N_{\text{verified\_accepted\_changes}}}$ | **SWE-bench / Open-Source Agent Leaderboards** (nullable telemetry; never silent `0`) | Tracks whether improvement actually saves budget/time (`tokens_saved_pct`, `validation_seconds`, wall-clock human time). |

#### B. Is the Agent **Learning**? *(Continual Transfer, Non-Repetition & Calibration)*
An agent is **learning** (not just benefiting from a stronger base model) only if **prior experience measurably changes future behavior** across fresh sessions or model switches — verified by paired **Treatment (Arm B, With SIM)** vs **Control (Arm C, Without SIM)** on byte-identical codebases.

| Metric | Exact Formula | Industry / Research Standard | How `crsi-kit` Measures It & Why It Matters |
| :--- | :--- | :--- | :--- |
| **Cross-Session / Cross-Model Transfer Gain ($\Delta_{\text{transfer}}$)** | $\Delta_{\text{transfer}} = \text{Score}_{\text{Arm B (SIM)}} - \text{Score}_{\text{Arm C (No SIM)}}$ | **Paired Controlled A/B Trial** (`PROTOCOL.md`, counterbalanced `B_first` / `C_first`) | Isolates SIM memory as the single independent variable (`code_manifest_sha256` parity + isolated `CRSI_HOME`). |
| **Forward Transfer (FWT)** | $\text{FWT} = \frac{1}{T-1}\sum_{i=2}^{T} \left(R_{i-1,i} - \bar{b}_i\right)$ | **GEM — Continual Learning** (Lopez-Paz & Ranzato, NeurIPS 2017, `arXiv:1706.08840`) | Measures whether lessons from prior tasks ($1..i-1$) boost performance on new task $i$ over a no-memory baseline $\bar{b}_i$. |
| **Backward Transfer (BWT / Anti-Forgetting)** | $\text{BWT} = \frac{1}{T-1}\sum_{i=1}^{T-1} \left(R_{T,i} - R_{i,i}\right)$ | **GEM — Continual Learning** (Lopez-Paz & Ranzato, NeurIPS 2017, `arXiv:1706.08840`) | Proves new edits/rules do **not** break previously solved capabilities ($\text{BWT} \ge 0$ = zero catastrophic forgetting). |
| **Repeat-Failure Avoidance Rate (RFAR)** | $\text{RFAR} = 1 - \frac{N_{\text{repeat\_rejections}}}{N_{\text{opportunities\_to\_repeat}}}$ | **Reflexion** (Shinn et al., NeurIPS 2023, `arXiv:2303.11366`) | Directly proves verbal episodic memory stops agents from retrying known `Rejected` dead-ends (e.g., `PILOT-N1`: `0` vs `2` repeat rejects). |
| **Risk Calibration (Brier Score & ECE)** | $\text{BS} = \frac{1}{N}\sum_{i=1}^{N}(p_i - y_i)^2$; $\text{ECE} = \sum_{m=1}^{M}\frac{|B_m|}{N}\lvert\text{acc}(B_m) - \text{conf}(B_m)\rvert$ | **Brier (1950)** & **Guo et al. (ICML 2017, `arXiv:1706.04599`)** | `crsi-sim calibrate` proves whether predicted failure risk matches reality (currently honestly flagged `uncalibrated` so ML stays gated off). |

#### C. Does the Agent Actually **Understand**? *(Generalization, Exception Handling & Causal Model)*
High scores on a single benchmark can come from **rote memorization / pattern matching** rather than understanding. To prove **understanding**, an agent must pass four falsifiable tests:

| Test of Understanding | Exact Formula / Criterion | Industry / Research Standard | How `crsi-kit` Measures It & Why It Proves Understanding |
| :--- | :--- | :--- | :--- |
| **1. Out-of-Distribution (OOD) Transfer** | $\text{OOD\_Gain} = \text{Score}_{\text{new\_repo, SIM}} - \text{Score}_{\text{new\_repo, No SIM}}$ | **Cross-Domain Generalization** (novel filenames, unseen repo structure) | Proves a distilled Gist or Conditional Rule transfers as an abstract concept, not a memorized file path or string. |
| **2. Exception & Abstention Precision** | $\text{Abstention\_Acc} = \frac{\text{Correct Abstentions on Exception Cases}}{\text{Total Exception / Irrelevant Cases}}$ | **LongMemEval** (Wu et al., ICLR 2025, `arXiv:2410.10813` — 5 memory skills incl. **abstention** & **knowledge updates**) | Proves the agent knows **when NOT to apply a rule** (honoring `RULE-XXXX` `exceptions` and abstaining on irrelevant memory instead of blindly parroting). |
| **3. Causal Prediction-vs-Observation Alignment** | $\text{POA} = \frac{1}{N}\sum_{i=1}^{N} \mathbb{I}\!\left(\text{sign}(\widehat{\Delta}_i) = \text{sign}(\Delta_i) \land \text{mechanism\_match}_i\right)$ | **Scientific Method / Causal World Model Verification** | Every `crsi-run` logs `Predicted_Outcome` *before* running the evaluator and compares it to `Observed_Outcome`. Accurate pre-edit predictions prove a causal mental model, not blind trial-and-error. |
| **4. Blind Human Audit (5W1H + Rationale Quality)** | Human scores `0/1/2` on: *(a)* accurate 5W1H pre-build plan, *(b)* non-spaghetti root-cause fix, *(c)* accurate explanation of *why* it works | **SWE-bench Verified** human-audit principle + **Goodhart's Law** defense | Automated unit tests can be gamed; human verification confirms the agent solved the *right* problem for the *right* reason. |

---

### 2. Statistical Discipline for Small-$N$ Human Trials (Phase 5 Protocol)

1. **Counterbalancing:** Alternate `B_first` and `C_first` across paired tasks to eliminate human fatigue or learning-order bias.
2. **Exact Paired Tests (No Fake $p$-Values on $N=1$):**
   - For $N=1$–$3$ paired human trials, report **raw paired deltas** (exact Task A vs Task B outcomes, time, bugs, repeat mistakes, stress) honestly as *case evidence* — **never** claim statistical significance from $N=1$.
   - Once $N \ge 6$ paired tasks accumulate, apply exact **McNemar's test** (binary pass/fail) or **paired Wilcoxon signed-rank test** + **95% bootstrap confidence intervals** on $\Delta_{\text{transfer}}$ and $\text{CPVC}$.
3. **Strict Provenance Separation:** Never merge `scripted_sim` or `pilot_subagent` runs into the `human_trial` table (`examples/real_transfer_trial/RESULTS.md`).

### 3. Pre-Registered Phase 5 Go/No-Go Decision Rule (Before Tagging `v0.9.2` or Starting Plan 05)

- **Tag `v0.9.2` (GO) if:** Human trial confirms `crsi-kit` is usable without friction, Executive Dashboard (`crsi-ui`) accurately reflects real metrics (`0` misleading KPIs), `eval_suite/eval.py` (`5/5`) + `harness_eval` (`6/6`) stay green, and Task A (With CRSI) shows either **fewer repeat mistakes / lower human stress** or **clear time/verification safety advantage** (honestly logged even if tie/loss).
- **Unlock Plan 05 (System-1 / Jev Fast Layer) ONLY if:** Real human + ledger data demonstrates that deterministic rules + `crsi-status` retrieval are hitting a concrete bottleneck (e.g., `crsi-sim calibrate` has non-inverted buckets + positive ML holdout recall beating the rule baseline Brier score, OR human latency data proves a fast local triage model is needed). Otherwise, keep **Plan 05 FROZEN** and invest in real-world reliability first.

### 4. Human Fact-Check Verification Checklist (Verify Before Trusting Any Claim)

- [ ] **Citations verified by human:**
  - Chen et al. (2021), *Evaluating Large Language Models Trained on Code* (`arXiv:2107.03374`) — $\text{pass@k}$.
  - Jimenez et al. (2024), *SWE-bench* (`arXiv:2310.06770`, ICLR 2024) + *SWE-bench Verified* (500 human-audited tasks).
  - Yao et al. (2024), *$\tau$-bench* (`arXiv:2406.12045`) — $\text{pass}^k$ multi-trial consistency.
  - Lopez-Paz & Ranzato (2017), *Gradient Episodic Memory for Continual Learning* (`arXiv:1706.08840`, NeurIPS 2017) — FWT & BWT.
  - Shinn et al. (2023), *Reflexion* (`arXiv:2303.11366`, NeurIPS 2023) — verbal episodic reflection.
  - Wu et al. (2024 / ICLR 2025), *LongMemEval* (`arXiv:2410.10813`) — long-term memory + abstention.
  - Brier (1950) & Guo et al. (2017), *On Calibration of Modern Neural Networks* (`arXiv:1706.04599`, ICML 2017) — Brier Score & ECE.
- [ ] **Local metrics verified by human:** Inspect `crsi-ui`, `crsi-sim metrics --json`, and `crsi-sim calibrate` directly against `sim_ledger.json`.
- [ ] **Experimental integrity verified by human:** Confirm `human_trial` rows in `examples/real_transfer_trial/RESULTS.md` come strictly from live human runs, never from `pilot_subagent` or `scripted_sim`.
