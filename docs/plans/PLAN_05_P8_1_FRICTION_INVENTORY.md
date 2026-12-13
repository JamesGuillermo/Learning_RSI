# Plan 8, Phase 8.1 — Telemetry-Backed Friction Inventory `[READ-ONLY]`

> **Status:** Completed (`READ-ONLY` inventory; zero production code modified).
> **Baseline Commit:** `aadd742` (`SIM-0164`, Plans 0–7 Done, 5/5 full self-eval passing, `score=1.000`).
> **Purpose:** Ground Plan 8 (`8.2`–`8.5`) strictly in measured repository telemetry and observer logs, and explicitly reject unmeasured optimization ideas.

---

## 1. Evidence Sources, Tiers & `null` Honesty

All counts below come strictly from repo-local artifacts (zero private host conversation logs read or exported):

| Source Artifact | Scope / Volume | Evidence Tier | `actual_tokens` / `actual_cost_usd` |
| --- | --- | --- | --- |
| `sim_ledger.json` | 164 entries (`132` Accepted, `29` Rejected, `3` Baseline); `141` timed evals (`median=49.4s`, `mean=77.0s`, `max=257.0s`, `total=10,852.4s`) | Observed repo execution log | `null` (not collected in ledger) |
| `.crsi_events.jsonl` | 300 events (`0` malformed lines) | Observed repo lifecycle log | `null` (not collected in events) |
| `examples/cognitive_transfer_bench/plan6_results/plan6_3arm_observer_runs.jsonl` | 72 rows (`12` tasks x `K=2` x `3` arms; `0` timeouts, `0` exclusions) | `mechanism_test` (`descriptive / insufficient evidence`) | `null` in `72/72` rows (`estimated_tokens` heuristic separate) |
| `examples/real_transfer_trial/trial_runs.jsonl` | 6 rows (`PILOT-N1-20261205`, `PILOT-N2-20261207`) | `pilot_subagent` | `null` in `6/6` rows |
| Plan 8 target module inspection | `eval_cache.py` (210 L), `plan_store.py` (163 L), `metrics.py` (347 L), `sim_store.py` (1,276 L), `rule_store.py` (1,612 L), `AGENTS.md` (34 L / 3,793 B), `START_PROMPT.md` (50 L / 3,384 B), `.agents/rules/crsi-sim.md` (7 L / 522 B) | Static source inspection | N/A |

---

## 2. Observed Friction & Repeated-Operation Inventory

### F1 — Transient-Failure Eval Cache Replay & Implicit Runtime Keying (`crsi_kit/eval_cache.py`)
- **Observed Telemetry:**
  - `SIM-0122` failed due to an unrelated transient parallel test flake (`test_v085_phase1_snapshot_ordering.py`, `exit_code=1`, `46,156ms`).
  - `SIM-0123` immediately replayed that exact cached failure (`dur=0ms`, `exit_code=1`), forcing a third uncached retry (`SIM-0124`, `46,589ms`).
  - Across `.crsi_events.jsonl`, `eval_finished=22` recorded `0` cache-hit annotations.
- **Root Cause in Code:**
  - `put_cached_eval()` only skips caching `exit_code == 124` (hard timeout), allowing nonzero failures (`exit_code=1`) to poison the cache and replay on retry.
  - `compute_eval_cache_key()` reads `sys.version_info` and `sys.platform` implicitly rather than accepting explicit injectable runtime inputs for pure deterministic testing.
  - `_save_store()` writes JSON without `sort_keys=True`.
- **Target Sub-Phase:** **Phase 8.2** (pure cache key / cacheability eligibility helper) & **Phase 8.3** (canonical JSON serialization).

### F2 — Pre-Flight Bookkeeping Rejections (`module_size_ratchet` & `test_tampered`)
- **Observed Telemetry:**
  - Out of **12 recent Plan 1–7 rejections** (`SIM-0106` through `SIM-0162`):
    - **3 / 12 (25.0%)** were `module_size_ratchet` cap breaches caught only *after* worktree setup, edits, and fast-eval execution (`SIM-0147` `control_wrapper.py` `524 > 500`, `SIM-0160` `status.py` `1441 > 1429`, `SIM-0162` `context_benchmark.py` `526 > 500`).
    - **2 / 12 (16.7%)** were `test_tampered` rejections where `--allow-eval-change` was omitted while editing a protected test (`SIM-0106` `tests/test_hygiene.py`, `SIM-0133` `tests/test_arch_graph_ui.py`).
  - Combined, **5 / 12 (41.7%)** of recent rejections were deterministic pre-flight bookkeeping mistakes rather than algorithmic or logic bugs.
- **Target Sub-Phase:** **Phase 8.2** (pure pre-flight validation / eligibility checks) & **Phase 8.5** (convert prose reminders into deterministic checks).

### F3 — Repeated-Operation & Unresolved-Rejection Friction (`crsi_kit/sim_store.py`, `crsi-status`)
- **Observed Telemetry:**
  - In `.crsi_events.jsonl`, `status_checked` is the **#1 most frequent event** (`79 / 300 = 26.3%`), followed by `accepted` (`49`), `worktree_created` (`46`), `eval_started`/`eval_finished` (`22` each), `snapshot_created` (`18`), and `rejected` (`12`).
  - Every `crsi-status` briefing re-emits **6 legacy unresolved `Rejected` problem IDs** (`SELF_HOSTING_BOOTSTRAP`, `API_SIGNATURE_MISUSE`, `NO_DOGFOODING_V03_V06`, `V080_PHASE2_CACHE_INDEX_LOCK`, `V080_PHASE3_MEMORY_CORRECTNESS`, `V082_PHASE1_OWNER_DEPS_HEAD_VERIFY`), consuming status budget on every session start.
  - Consecutive repeated `problem_id` retries occurred in `SIM-0122 -> SIM-0123 -> SIM-0124` (3x) and `SIM-0078 -> SIM-0079` (2x); `duplicate_blocked` fired `1` time (`SIM-0106`).
  - In Plan 6 observer logs (`mechanism_test`, 72 rows): Arm A (Control) ran `36` commands (`+38.5%` vs `26` in Arms B/C), hit `4` repeat errors (vs `0` in Arms B/C), and had `2/24` unreverted regressions (vs `0/24` in Arm C).
  - In `trial_runs.jsonl` (`pilot_subagent`, 6 rows): Arm C (no SIM) repeated `2/3` rejected directions in `PILOT-N1-20261205`.
- **Target Sub-Phase:** **Phase 8.2** (extract pure duplicate-rejection check and rule-promotion eligibility helpers from `sim_store.py` / `rule_store.py` with compatibility wrappers).

### F4 — Plan Pointer Validation & Canonical Serialization Drift (`crsi_kit/plan_store.py`, `sim_ledger.json`, `crsi_kit/metrics.py`)
- **Observed Telemetry:**
  - `sim_ledger.json` currently contains **5 distinct entry key-schemas** across 164 entries (`25`, `26`, two `27`-key variants, and `28` keys); `97/164` entries have `change_category=None` and `21/164` have `gate=None`/`reverted=None`.
  - In `crsi_kit/plan_store.py`:
    - `load_active_plan()` silently coerces invalid `status` values to `"pending"` (line 117) instead of surfacing a structured validation error.
    - `set_active_plan()` and `load_active_plan()` silently truncate `notes` at `240` chars (lines 79, 124), whereas the live `docs/plans/ACTIVE_PLAN.json` notes field is `693` chars (causing silent truncation on any CLI round-trip).
    - `set_active_plan()` writes JSON without `sort_keys=True`.
- **Target Sub-Phase:** **Phase 8.2** (pure plan validation helper) & **Phase 8.3** (canonical serialization, documented sort keys, consistent `null`/error contracts with golden tests).

### F5 — Instruction Prose Duplication Across Standing Rules (`AGENTS.md`, `START_PROMPT.md`, `.agents/rules/crsi-sim.md`)
- **Observed Telemetry:**
  - Standing agent instruction prose totals **91 lines / 7,699 bytes** across `AGENTS.md` (`34` lines / `3,793` B), `START_PROMPT.md` (`50` lines / `3,384` B), and `.agents/rules/crsi-sim.md` (`7` lines / `522` B).
  - Core operational rules (`crsi-status` orientation, `crsi-sim advise`, `snapshot` vs `worktree` routing, `tests/test_hygiene.py`) are repeated verbatim across all three files.
- **Target Sub-Phase:** **Phase 8.5 `[HUMAN GATE]`** (convert enforceable rules into deterministic Python checks/tests; run blinded ablation before pruning prose).

---

## 3. Mapping to Plan 8 Sub-Phases (`8.2`–`8.5`)

| Sub-Phase | Telemetry-Backed Scope | Primary Files (Bounded) |
| --- | --- | --- |
| **8.2 — Extract Pure Deterministic Operations** | Extract one cohesive pure operation per sub-run with compatibility wrappers: (a) cache key & cacheability guard (`F1`), (b) duplicate-rejection / rule-promotion eligibility (`F3`), (c) pure plan-pointer validation (`F4`). | `crsi_kit/eval_cache.py`, `crsi_kit/plan_store.py`, `crsi_kit/sim_store.py` (or `rule_store.py`), focused tests |
| **8.3 — Canonical Serialization & Stable Ordering** | Enforce `sort_keys=True` canonical JSON, documented sort keys, and explicit `null`/error contracts with golden tests (`F1`, `F4`). | `crsi_kit/eval_cache.py`, `crsi_kit/plan_store.py`, `crsi_kit/metrics.py`, golden tests |
| **8.4 — Efficiency Verification** | Measure before/after runtime, determinism, and assertion parity on identical fixtures; retain only changes that preserve quality and improve speed/reliability (`F1`–`F4`). | Verification tests & concise benchmark report |
| **8.5 — P-Stack `/no-prose` Audit `[HUMAN GATE]`** | Audit `AGENTS.md`, `START_PROMPT.md`, `.agents/rules/crsi-sim.md`; turn enforceable rules (`F2`, `F5`) into deterministic Python checks and run blinded ablation before pruning prose. | `AGENTS.md`, `START_PROMPT.md`, `.agents/rules/crsi-sim.md`, tests |

---

## 4. Explicitly Rejected / Deferred Unmeasured Optimization Ideas

Every optimization idea without supporting telemetry in Section 1 is **explicitly rejected or deferred** for Plan 8:

1. **Vector / Embedding Retrieval (`sqlite-vec`, `fastembed`, RRF):** *Rejected for Plan 8.* Zero telemetry showing paraphrased-query recall failures that FTS5 cannot resolve; strictly locked to Plan 12.4 pending Plan 6/10 evidence.
2. **Background Daemon / File-Watcher or Native Rewrite of `crsi-status`:** *Rejected.* Violates Deterministic-First and zero-dependency stdlib invariants; observed wall time is dominated by full `eval_suite/eval.py` (`median=49.4s`), not `crsi-status` CLI startup.
3. **LLM Response Caching or Speculative File Prefetching:** *Rejected.* Provider token/cost telemetry is `null` across all `72` Plan 6 rows and `6` pilot rows; speculative prefetching has zero measured ROI and risks context pollution.
4. **Line-Count-Driven Splitting of `sim_store.py` (1,276 L) or `rule_store.py` (1,612 L):** *Deferred to Plan 9.* Plan 05 Section 1 Rule 6 forbids splitting files solely to hit a line count; decomposition must follow Plan 9 characterization tests and measured coupling.
5. **Hard-Blocking File Access in `/how` Context Map:** *Rejected.* Already ratified `ADVISORY-ONLY` in `docs/adr/0004-plan7-context-constraint-gate.md` (1 AST-blind dynamic-dispatch FN in `P7-C04`, `live_task_success_rate=null`).
6. **Parallelizing or Skipping Existing Unit Tests in `eval_suite/eval.py`:** *Rejected.* Violates Section 1 Rule 8 (no weakened gates); `eval_suite/eval.py` already separates fast Tier-1 (`--fast-only`) from full Tier-2 verification.
