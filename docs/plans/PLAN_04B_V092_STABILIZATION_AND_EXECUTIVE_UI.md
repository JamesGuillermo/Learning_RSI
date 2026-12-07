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

## Phase 5 — Guided Side-by-Side Human Proof (`v0.9.2` Go/No-Go Gate Before Plan 05)

> **WIP Status (`2026-12-08`, NOT YET HUMAN-VERIFIED):** Phases `1`–`4` are complete and an automated `pilot_subagent` dry-run (`PILOT-N2-20261207`, `C_first`, Arm B `10/10` vs Arm C `9/10`, strictly separate from `human_trial`) is logged in `examples/real_transfer_trial/RESULTS.md`. **This `v0.9.2` branch is NOT yet verified or finished by the human tester** — `5.1`–`5.4` remain `[ ]` pending the creator's live human trial, and no `v0.9.2` tag has been created.

**Goal:** Run 1 simple, guided, honest side-by-side human comparison (With CRSI vs. Without CRSI) and inspect the real dataset on the new Executive Dashboard before deciding on **Plan 05 (System-1 / Jev fast decision layer)**.

### Checklist
- [ ] **5.1 Step-by-step guided human trial:** Pick 2 small, comparable real tasks — run Task A **with** `crsi-kit` and Task B **without** `crsi-kit`, recording honest time, bugs, repeat mistakes, and human stress.
- [ ] **5.2 Review Executive Dashboard & exported CSV dataset** together.
- [ ] **5.3 Record honest `human_trial` entry** in `examples/real_transfer_trial/RESULTS.md` (win, tie, or loss — zero sugar-coating).
- [ ] **5.4 Go/No-Go Decision on `v0.9.2` Tag & Plan 05 (System-1 / Jev):** Decide whether to tag `v0.9.2` and whether a System-1 decision layer is justified by the real data.
