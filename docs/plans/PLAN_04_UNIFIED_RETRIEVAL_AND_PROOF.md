# Plan 04 — Unified Retrieval, Salience/Decay & Empirical Proof (`v0.9.1`)

- **Prerequisite:** Plan 03 (`v0.9.0`, tag `v0.9.0`, commit `200f354`, `SIM-0072`..`SIM-0083`) passed Gate 3 (`8/8` GitHub Actions CI green on `200f354`, `147/147` unit tests, `61/61` readiness sim, `0` ruff warnings across the entire repo, `100.0%` dogfooding coverage, `100%` hermetic host `~/.crsi/` isolation; human live trials remain pending and strictly separate).
- **Master Roadmap:** [00_MASTER_ROADMAP.md](00_MASTER_ROADMAP.md)
- **Architecture Reference:** [COGNITIVE_MEMORY_ARCHITECTURE.md](../COGNITIVE_MEMORY_ARCHITECTURE.md)
- **Hard Quantitative Baselines to Beat (Zero Sugar-Coating):**
  1. **`transfer_engineering_12` paraphrased held-out retrieval (from [RESULTS.md](../../examples/cognitive_transfer_bench/RESULTS.md)):** Flat SIM + BM25 baseline = **`Recall@3 = 0.3333` (`2/6`), `MRR = 0.2500`** (`XFER-02/03/04` and `EXC-02` completely missed; `EXC-01` lacked explicit `exceptions` warning). Must be tested with ~20–25 realistic distractor episodes so `Recent Ledger Entries` scrolls off and retrieval quality is genuinely evaluated.
  2. **`stressed_66` cross-domain gist recall (`examples/cognitive_transfer_bench/eval_gist_recall.py`):** `v0.9.0` lexical baseline = **`Recall@3 = 0.667` (`4/6`), `Recall@5 = 0.667` (`4/6`), `MRR = 0.5833`, `p95 = 5.31 ms`** (`GIST-EVAL-03` and `GIST-EVAL-04` dropped to `rank = None` under 60 realistic multi-domain distractors).
  3. **`clean_6` gist vs. raw verbatim recall:** Raw verbatim excerpts = `Recall@3 = 0.667`, `MRR = 0.3889`; `v0.9.0` compressed gists = `Recall@3 = 1.000`, `MRR = 0.8056`.
  4. **Hard Operational Invariants:** Python 3.11+ zero-dependency stdlib core; `crsi-status` live `< 2000 ms`; warm unified query `p95 < 50 ms`; strict epistemic separation (exploratory gists NEVER masquerade as evaluator-verified rules); `0` host `~/.crsi/` leakage; `tests/test_hygiene.py` hard blocking gate.

---

## Mandatory Per-Phase Execution & Brutal Self-Audit Protocol (NON-NEGOTIABLE)

> [!CAUTION]
> **NO EVIDENCE, NO CLAIM OF "OK", NO COMMIT, NO PUSH.**
> Every phase (`4.1`–`4.4`) MUST execute all 4 steps below in order. An agent is **strictly forbidden** from declaring a phase complete, committing, tagging, or pushing without running live verification, probing adversarial failure modes, and printing a brutally honest issue report first.

1. **Isolated Build (`crsi-run worktree`):**
   - Start every phase with `crsi-run worktree start --reuse-verified-head --fast-eval-cmd "python eval_suite/eval.py --fast-only" --eval-cmd "python eval_suite/eval.py" --timeout 300` (after running `crsi-sim advise` on target files and reviewing any open `Rejected` entries).
   - Never edit the main workspace directly.
2. **Evidence-First Automated & Live CLI Verification (Inside Worktree + Isolated Temp Sandbox):**
   - Run `ruff check crsi_kit eval_suite tests examples`.
   - Run targeted unit tests + full `python -m unittest discover -s tests` (verifying `0` failures, `0` errors, `0` stray stdout).
   - Run live CLI end-to-end checks inside a fresh temp directory with isolated `CRSI_HOME` and `CRSI_CONTROLLER_DIR` (clean up temp dir afterward).
   - Capture exact numerical metrics (latencies, `Recall@1/@3/@5`, `MRR`, exit codes) and verify host `~/.crsi/lessons.jsonl` `mtime` and `~/.crsi/sessions/` (`0` dirs) are **`UNCHANGED = True`**.
3. **Mandatory Brutal Self-Critique & Issue-Finding Pass (Before Promotion/Commit):**
   - Test at least **3 adversarial / out-of-distribution edge cases NOT copied from the phase's happy-path unit tests** (e.g., corrupt SQLite bytes, malformed FTS5 punctuation, missing/empty stores, tampered timestamps, non-git empty directories, extreme token budgets, high distractor counts).
   - Produce a **Brutal Honesty Phase Audit** containing:
     - **Observed Evidence Table:** Exact commands run, exit codes, pass counts, and quantitative deltas vs baseline.
     - **Bugs, Failure Modes & Friction Found:** Every weakness, ranking miss, edge-case crack, or UX roughness discovered — *zero sugar-coating*.
     - **Resolution Disposition:** Fix every **P0/P1** flaw inside the worktree and **re-run verification** before calling `crsi-run worktree evaluate`. Only explicitly justified low-severity items may be logged as concrete action items for the next phase (and carried into that phase's checklist).
4. **CRSI Gate & Local Commit Discipline:**
   - Run `crsi-run worktree evaluate ...` (`4/4` `score = 1.000` gate; use `--allow-eval-change` strictly when intentionally updating `tests/` or `eval_suite/`).
   - If rejected, **never hide the `Rejected` SIM entry** — diagnose root cause and iterate honestly.
   - Commit **locally only** on `main` after each phase (with updated `sim_ledger.json`, `SIM_LEDGER.md`, and `docs/plans/ACTIVE_PLAN.json`). **Do NOT tag `v0.9.1` or push to remote until Gate 4 AND an Independent Adversarial QA pass both return `GO`.**

---

## Phase 4.1 — Rebuildable SQLite Schema v3 Unified Index (`crsi_kit/memory_index.py`)

**Goal:** Extend the disposable local search cache (`.crsi_index.sqlite`) from `INDEX_SCHEMA_VERSION = "2"` to `"3"` so Episodes, Conditional Rules, and Generalized Gists are indexed together with strict 1-byte SHA-256 invalidation and pure-Python BM25 fallback, while preserving strict epistemic bucket separation.

**Target Files:**
- `crsi_kit/memory_index.py`
- `crsi_kit/upgrader.py` (confirm disposable cache rebuild cleanly upgrades v2 → v3)
- `tests/test_v091_unified_index.py` (new)

**Exact Implementation Tasks:**
1. Inspect exact signatures in `crsi_kit/memory_index.py`, `crsi_kit/rule_store.py`, and `crsi_kit/gist_store.py` (`SIM-0023`).
2. Bump `INDEX_SCHEMA_VERSION = "3"` and extend `_source_fingerprint()` to hash all 5 canonical sources (`sim_ledger.json`, `~/.crsi/lessons.jsonl`, `crsi_rules.jsonl`, `~/.crsi/global_rules.jsonl`, `~/.crsi/gists.jsonl`) so any 1-byte edit triggers an automatic atomic rebuild.
3. Add FTS5 + metadata tables (and matching pure-Python Okapi BM25 fallback when FTS5 is unavailable) for:
   - **Episodes** (local SIM + cross-project lessons — backward-compatible with existing `search_memories()`),
   - **Conditional Rules** (`when`, `action_do`, `action_avoid`, `because`, `exceptions`, `concept_tags`, `stack_tags`, `path_patterns`, `status`, deterministic `evidence`),
   - **Generalized Gists** (`summary`, `concept_tags`, `open_question`, `kind`, `epistemic_status`, `recurrence_count`, `last_recalled_at`, `status`).
4. Expose `search_unified_memories(project_dir, query, *, include_episodes=True, include_rules=True, include_gists=True, include_global=True, limit=5, ledger_name="sim_ledger.json", home_dir=None) -> dict[str, Any]` returning strictly separated keys:
   - `"episodes": [...]`, `"rules": [...]`, `"gists": [...]`, `"engine": "sqlite_fts5" | "python_bm25"`, `"schema_version": "3"`, `"rebuilt": bool`.
   - Never mix unapproved `candidate`/`archived` rules into default active rule search, and never mix exploratory gists into `"rules"`.
5. Ensure `.crsi_index.sqlite` remains 100% disposable: corrupt/truncated SQLite files or schema v2 files auto-heal via atomic swap without losing a single canonical byte.

**Phase 4.1 Mandatory Self-Audit & Adversarial Checks (Must Pass Before Commit):**
- **Performance check:** Seed 100 episodes + 30 rules + 66 gists; verify cold rebuild succeeds cleanly and warm unified query `p95 < 50 ms`.
- **Adversarial probes (minimum 3):**
  1. Overwrite `.crsi_index.sqlite` with random corrupt bytes → verify `search_unified_memories()` auto-heals and returns accurate results without crashing.
  2. Query with hostile FTS5 syntax (`'foo:bar (baz*) OR NOT "unclosed --- [x]'`) → verify zero `sqlite3.OperationalError`.
  3. Delete `sim_ledger.json` while `gists.jsonl` exists → verify unified search still returns gists without creating `sim_ledger.json`.
  4. Force pure-Python fallback (`sqlite_supports_fts5() == False` mock) → verify parity with FTS5 results.
- **Brutal Critique Requirement:** Report exact cold/warm latencies, any FTS5 vs BM25 ranking discrepancies, and any Windows SQLite file-lock friction discovered. Fix all P0/P1 issues before committing Phase 4.1.

---

## Phase 4.2 — Observable Rule Salience, Gist Recurrence/Decay & Cross-Domain Retrieval Lift

**Goal:** Replace naive flat ranking with transparent, deterministic, empirically grounded scoring: (a) observable SIM-backed salience + explicit `exceptions` flagging for Conditional Rules, (b) deterministic recency decay + recurrence strengthening for Generalized Gists, and (c) general zero-dependency retrieval improvements evaluated honestly on `stressed_66` and distractor-hardened `transfer_engineering_12`.

**Target Files:**
- `crsi_kit/memory_index.py`
- `crsi_kit/rule_store.py` (deterministic salience helper + exception-trigger matching)
- `crsi_kit/gist_store.py` (deterministic decay/recurrence weighting + general IDF/concept-bridge retrieval improvements)
- `tests/test_v091_salience_and_decay.py` (new)

**Exact Implementation Tasks:**
1. **Observable Rule Salience (Layer A — Zero Arbitrary Floats):**
   - Implement `compute_rule_salience(rule: dict[str, Any]) -> float` strictly from `sim_ledger.json`-derived fields:
     - Positive weight from `distinct_tasks`, `blocking_severity`, and `max_negative_delta`.
     - Explicit penalty for `contradicting_refs` or `status == "contested"`.
   - Implement explicit `exceptions` matcher: when a query matches words in a rule's `exceptions` list, surface `"matched_exceptions": [...]` prominently so counterconditions (`EXC-01`, `EXC-02`) warn agents *not* to over-apply the rule!
2. **Observable Recurrence & Decay (Layer B — Deterministic & Injectable Clock):**
   - Implement `compute_gist_strength(gist: dict[str, Any], *, now: datetime | None = None) -> float`:
     - Uses `1.0 + math.log1p(max(1, recurrence_count))` multiplied by a smooth, bounded half-life decay factor over elapsed days since `last_recalled_at` (with a safe floor so high-relevance semantic matches are never erased completely, and safe fallback on malformed/future timestamps).
   - Expose optional `now=` parameter for 100% deterministic unit testing (`0d`, `30d`, `180d`).
3. **General Zero-Dep Cross-Domain Retrieval Lift (Anti-Goodhart Rule):**
   - Improve zero-dep retrieval cleanly using **general information-retrieval principles only** (e.g., corpus IDF weighting across gists/rules so ubiquitous words like `"local"`, `"memory"`, `"test"`, `"tool"` don't drown out specific concepts; phrase/bigram & morphological stem matching; abstract-concept field boosting).
   - **STRICT ANTI-GOODHART BAN:** Do **NOT** hardcode benchmark task IDs, query strings, or benchmark-specific synonym lookup pairs tailored to `GIST-EVAL-03`/`04` or `XFER-01..04`. Any improvement must generalize to unseen queries.

**Phase 4.2 Mandatory Self-Audit & Adversarial Checks (Must Pass Before Commit):**
- **Empirical Benchmark Check (No Sugar-Coating):**
  - Run `python examples/cognitive_transfer_bench/eval_gist_recall.py --json` and compare exact `clean_6` and `stressed_66` metrics against `v0.9.0` (`stressed_66`: `R@3 = 0.667`, `MRR = 0.5833`).
  - **Brutal Honesty Mandate:** Print per-case rank changes (`GIST-EVAL-01`..`06`). If `stressed_66` fails to beat `R@3 = 0.667 / MRR = 0.5833`, diagnose *exactly* which lexical/conceptual collision caused each miss, test at most ONE clean general IR refinement, and report the honest outcome even if a pure-lexical ceiling remains (explicitly documenting what Plan 05 local embeddings/reranker must solve!).
- **Adversarial probes (minimum 3):**
  1. Malformed, missing, and future-dated `last_recalled_at` timestamps → must never crash or produce `NaN`/`inf`.
  2. Contested rule with high past blocking severity vs clean active rule → verify contested penalty prevents stale contested rules from dominating.
  3. High-recurrence stale gist (`recurrence_count=10`, `180d` old) vs fresh unreinforced curiosity (`recurrence_count=1`, `0d` old) → verify predictable, monotonic decay/reinforcement tradeoff.
  4. Rule with `exceptions` triggered by a counterexample query → verify `matched_exceptions` is populated and surfaced intact.

---

## Phase 4.3 — Project-Independent `crsi-status --global` & Calm Unified Briefing

**Goal:** Make `crsi-status --global` work cleanly from **any folder on Earth** (including a completely empty non-Git chat workspace with zero `sim_ledger.json`), surfacing sanitized global Conditional Rules, cross-project SIM lessons, and query-matched Exploratory Generalized Gists with **0 stray files created in CWD** and strict `--context-budget` enforcement.

**Target Files:**
- `crsi_kit/status.py`
- `crsi_kit/sim_store.py` (ensure `crsi-sim advise` uses v3 unified rule salience + surfaces `matched_exceptions` when relevant)
- `tests/test_v091_global_status.py` (new)

**Exact Implementation Tasks:**
1. Add `--global` flag to `crsi-status` (and `global_mode: bool = False` to `build_status()`):
   - In `--global` mode:
     - **NEVER** read or create `sim_ledger.json`, `.crsi_events.jsonl`, `.crsi_index.sqlite`, `.crsi_state.json`, or any file inside `project_dir` (CWD stays 100% untouched!).
     - Query `$CRSI_HOME/.crsi/global_rules.jsonl`, `$CRSI_HOME/.crsi/lessons.jsonl`, and `$CRSI_HOME/.crsi/gists.jsonl` (using an isolated global disposable index at `$CRSI_HOME/.crsi/.crsi_global_index.sqlite` OR direct in-memory BM25 over `$CRSI_HOME/.crsi/` — verify `p95 < 25 ms`!).
     - Render a calm, scannable Markdown briefing (`# CRSI Global Memory Briefing`) with strict epistemic sections:
       1. `## Global Active Conditional Rules (Verified SIM Provenance)`
       2. `## Cross-Project SIM Lessons`
       3. `## Generalized Gists (Exploratory — Unverified)` (with `[Exploratory · kind · epistemic_status]` + recurrence badge + `open_question` when present)
     - Enforce `--context-budget`, `--max-chars`, `--query`, `--include-gists` / `--no-gists`, and `--json`.
2. Wire project-mode `crsi-status --query` to use `search_unified_memories()` from Phase 4.1/4.2 so project handoffs surface salience-ranked active rules (with `matched_exceptions` warnings!) and strength-ranked exploratory gists while staying well under the `< 2000 ms` probe budget.
3. Update `crsi-sim advise` to surface `matched_exceptions` alongside matched active rules so agents don't over-apply a rule when an exception applies.

**Phase 4.3 Mandatory Self-Audit & Adversarial Checks (Must Pass Before Commit):**
- **Live Non-Git CLI E2E:** Run `crsi-status --global --query "..." --context-budget 400` and `--json` inside a completely empty non-Git temp directory (with isolated `CRSI_HOME`) and assert `list(cwd.rglob("*")) == []` (0 stray files!).
- **Latency check:** Verify `readiness_sim` `crsi_status_live` stays `< 2000 ms` (target `< 1000 ms`).
- **Adversarial probes (minimum 3):**
  1. Brand-new empty `CRSI_HOME` (no `.crsi/` folder at all) → `crsi-status --global` exits `0` cleanly with helpful guidance and 0 crashes.
  2. Corrupt line in `$CRSI_HOME/.crsi/gists.jsonl` or `global_rules.jsonl` → `crsi-status --global` surfaces a clear `⚠️ Warning` and still renders healthy stores instead of crashing.
  3. Ultra-tight `--context-budget 120` → output strictly obeys `<= 120 * 4` chars without splitting mid-UTF-8 or leaking unverified gists into verified rule headers.
- **Brutal Critique Requirement:** Inspect the actual rendered Markdown from `crsi-status --global` and `crsi-status --query` as a human user — call out any clutter, awkward truncation, or noisy UX and fix it before committing Phase 4.3.

---

## Phase 4.4 — Distractor-Hardened Condition C vs B vs A Proof, Upgrade Compat & `v0.9.1` Release Gate

**Goal:** Run the honest empirical proof required by Gate 4 of [00_MASTER_ROADMAP.md](00_MASTER_ROADMAP.md), verify zero-loss `v0.9.0 → v0.9.1` upgrades, expand `readiness_sim` (`61 → 65` checks), bump version to `0.9.1`, and pass an **Independent Automated Agent QA Gate** BEFORE tagging or pushing `v0.9.1`.

**Target Files:**
- `examples/cognitive_transfer_bench/eval_gist_recall.py` (add **Gist vs. Raw Verbatim** comparison on both `clean_6` and `stressed_66`!)
- `examples/cognitive_transfer_bench/eval_condition_c_vs_b.py` (new deterministic offline retrieval evaluator comparing Condition B flat BM25 vs Condition C v3 unified Conditional Rules + `exceptions` with ~20 realistic distractor episodes!)
- `examples/cognitive_transfer_bench/prepare_bench.py` (support Condition `C` with pre-approved Conditional Rules + optional `--distractor-episodes 20` so `Recent Ledger Entries` scrolls off cleanly!)
- `examples/cognitive_transfer_bench/RESULTS.md` (append honest `record_kind = pilot_subagent` / offline retrieval findings — keep `record_kind = human_trial` explicitly **Pending**!)
- `tests/test_v087_upgrade_compatibility.py` (append `v0.9.0 → v0.9.1` zero-loss upgrade + v2→v3 index rebuild fixture)
- `examples/readiness_sim/run_readiness_sim.py` (`61 → 65` checks)
- `crsi_kit/__init__.py`, `pyproject.toml`, `README.md`, `STEP_BY_STEP_PLAYBOOK.md`, `docs/plans/00_MASTER_ROADMAP.md`, `docs/plans/ACTIVE_PLAN.json`

**Readiness Sim Expansion (`61 → 65` checks):**
- `(62)` SQLite schema v3 unified index builds, queries Episodes/Rules/Gists cleanly, and invalidates on 1-byte rule/gist edits.
- `(63)` Observable rule salience + `exceptions` surfacing & deterministic gist recurrence/decay ranking verified.
- `(64)` `crsi-status --global` runs outside any Git repo / ledger with `0` stray files in CWD and strict epistemic separation.
- `(65)` `v0.9.0 → v0.9.1` zero-loss upgrade preserves ledger, Learned Rules, `crsi_rules.jsonl`, `global_rules.jsonl`, `gists.jsonl`, and cleanly rebuilds `.crsi_index.sqlite` v2 → v3.

**Phase 4.4 Mandatory Empirical Go/No-Go & Independent QA Gate (BEFORE ANY TAG OR PUSH):**
1. **Distractor-Hardened Condition C vs B Offline + Pilot Proof:**
   - Measure Condition B (flat SIM BM25 + 20 distractor episodes) vs Condition C (v3 unified index + Conditional Rules + `exceptions` + 20 distractor episodes) on `XFER-01..04` and `EXC-01..02`.
   - Verify `14/14` `prepare_bench.py verify-isolation` checks and `0` host `~/.crsi/` leakage.
   - Report exact `Recall@3`, `MRR`, exception-surfacing rate (`EXC-01`, `EXC-02`), pass@1, attempts, and over-application count.
2. **Gist vs. Raw Verbatim Proof (`clean_6` AND `stressed_66`):**
   - Measure compressed gists vs raw chat excerpts on both 6-doc and 66-doc stores (`Recall@1/@3/@5`, `MRR`, avg doc length, `p95` latency).
3. **Brutal Honesty Go/No-Go Evaluation:**
   - **GO for `v0.9.1` tag** ONLY when:
     - All automated gates pass (`eval_suite/eval.py` `4/4` `1.000`, `100%` unit tests, `65/65` readiness sim, `0` ruff warnings across `crsi_kit eval_suite tests examples`, `100.0%` `crsi-sim log-check --coverage`, `UNCHANGED = True` on host `~/.crsi/lessons.jsonl` `mtime` and `0` `~/.crsi/sessions/` dirs).
     - Condition C beats Condition B on held-out retrieval & exception handling, AND compressed gists beat raw verbatim excerpts (or any remaining lexical ceiling is documented transparently in `RESULTS.md` as the empirical motivation for Plan 05).
     - A separate **Independent Automated Agent QA** run in a clean sandbox returns `GO` with zero P0 privacy/isolation/integrity bugs.
     - Push `main` first, verify **`8/8` GitHub Actions CI checks pass green**, and ONLY THEN create & push annotated tag `v0.9.1`.

---

## Gate 4 → Plan 05 (`v0.9.5`) Checklist

- [x] Phase 4.1: SQLite v3 unified index + pure-Python BM25 fallback + self-audit passed & committed locally.
- [x] Phase 4.2: Observable rule salience + `exceptions` matching + deterministic gist decay/recurrence + honest `stressed_66` audit passed & committed locally.
- [x] Phase 4.3: `crsi-status --global` (0 stray files outside Git) + calm unified briefing + budget & corruption audit passed & committed locally.
- [x] Phase 4.4: Distractor-hardened Condition C vs B vs A + Gist vs Verbatim (`clean_6` & `stressed_66`) published honestly in `RESULTS.md` (`human_trial` kept separate/pending), `v0.9.0 → v0.9.1` zero-loss upgrade verified, `65/65` readiness sim green.
- [x] Independent Automated Agent QA (`record_kind = independent_agent_qa`) returns `GO` (`cce9636` / `SIM-0089`, after remediating `61b7786` `NO-GO` P1/P2 findings; `170/170` unit tests, `65/65` readiness sim, `0` ruff warnings, `100%` coverage, `0` host leaks).
- [ ] `8/8` GitHub Actions CI green on `main` BEFORE creating and pushing annotated tag `v0.9.1`.
