# AEGL Frozen Preregistration & Reuse Inventory

- **Status:** Frozen Preregistration (AEGL Ticket `0.2`, `[READ-ONLY -> DOCS]`)
- **Date:** `2026-12-20`
- **Active Plan:** `docs/plans/AEGL_PHASED_EXECUTION_PLAN.md` (v2.1)
- **Authorizing ADR:** `docs/adr/0005-aegl-activation-and-automated-verification.md`
- **Source Proposal:** `docs/plans/plans_PROPOSED_AUTOMATED_EVIDENCE_GATED_LEARNING.md`
- **Terminology Authority:** `docs/GLOSSARY.md`, `docs/adr/0001-trust-boundary.md` .. `docs/adr/0005-aegl-activation-and-automated-verification.md`
- **Protocol Version:** `aegl.prereg.v1.0`
- **Evidence Tier of This Document:** `mechanism_test` / preregistration governance (`0` production or test code edits; establishes **no** agent efficacy claim)

---

## 1. Primary Falsifiable Target Claim

### 1.1 Single Narrow Target Claim

> **Primary Claim (`AEGL-C1`):** On a frozen, independently tested Stage A repository-convention holdout benchmark (`N >= 16` tasks, `K = 3` paired repeats per arm) evaluated under a pinned **Gemini Neon (`Medium`)** agent configuration with identical tools, prompts, and per-task resource limits, promoting quarantined evidence-gated Conditional Rules (`candidate` arm) increases paired task solve rate by at least **+10.0 percentage points** over `current_sim` (while remaining non-inferior to `no_sim`), achieves statistical support (`seeded_bootstrap_ci` 95% lower bound `> 0.0` and `exact_two_sided_sign_test` two-sided `p <= 0.05` with `evaluate_evidence_sufficiency` passing), causes **0 unreverted critical regressions** and **0 privacy/isolation breaches**, and keeps median wall-time and command-count overhead within **+20%**.

### 1.2 Explicit Non-Claims (Boundaries)

- This claim is strictly bounded to the specified frozen task population, pinned model and thinking effort, tool permissions, and compute budgets.
- Passing `AEGL-C1` does **not** establish recursive self-modification, model-weight training, human-cognition equivalence, universal improvement across unseen models/domains/users, or `human_trial` efficacy.
- Any underpowered, noisy, incomplete, or borderline result MUST be reported as `INCONCLUSIVE` (`descriptive / insufficient evidence`) or `REJECT` — never promoted by relaxing thresholds post hoc.

---

## 2. Two-Stage Hybrid Benchmark Definition

AEGL uses a two-stage hybrid benchmark so strong coding models neither saturate from public pretraining contamination nor rely solely on synthetic local tasks:

| Stage | Suite Location & Ownership | Purpose & Task Characteristics | Split Policy | Data Import Gate |
| :--- | :--- | :--- | :--- | :--- |
| **Stage A (Primary Local Suite)** | `examples/aegl_bench/` (authored in Phase `1.2`, 100% Python `3.11+` stdlib, zero external dependencies) | Multi-file repository-convention and invariant tasks where correct solutions depend on non-obvious local rules/contracts rather than generic pretraining knowledge. Each task has a deterministic, independent test oracle proven to fail on the unpatched starter and pass on a known-good reference patch. | Immutable grouped splits: `train` (`N >= 8`), `dev` (`N >= 12`), and untouched `holdout` (`N >= 16`), grouped by convention family and module cluster so near-duplicate conventions never straddle splits. | Authored locally inside repo; zero third-party dataset import. |
| **Stage B (External OSS Replication Subset)** | External OSS subset manifest in `examples/aegl_bench/` (audited in Phase `1.2`, evaluated in Phase `6.1`) | Clean-room external replication on real open-source Python issues with executable test suites (candidate pool: permissive-licensed Python OSS repos / reviewed subset of `princeton-nlp/SWE-bench_Verified`), explicitly accounting for OpenAI's Feb 2026 audit documenting test-rigidity flaws and training contamination in SWE-bench Verified. | Immutable `replication_holdout` (`N >= 10` audited tasks, grouped by upstream repository so no repo appears in candidate construction). | **STRICTLY BLOCKED IN PHASE 0:** Zero Stage B task payloads, repos, or patches may be downloaded or imported until Phase `1.2`'s per-repo license, contamination, provenance, and local-runner audit passes and receives explicit maintainer approval. |

### 2.1 Existing Synthetic Suites (Retained Distinctly)

- `examples/sim_ab_benchmark/run_ab_benchmark.py` remains strictly labeled `mechanism_test` (tests CRSI loop mechanics, not live model efficacy).
- `examples/cognitive_transfer_bench/` (`plan10_ood_benchmark.py`, `plan10_blind_audit.py`, `plan10_independent_replication.py`) remains strictly labeled `mechanism_test` / `retrieval_diagnostic` (or `independent_agent_qa` for Phase `5.1` blinded automated rubric scoring) — never relabeled as `held_out_agent_trial` or `human_trial`.

---

## 3. Exact 9-Module Reusable API Inventory & `rule_store.py` `/how` Trace

All signatures below were verified directly via Python AST inspection of `crsi_kit/` on `2026-12-20` (`HEAD 51b4c40`) per `RULE-0002` (`SIM-0023`). AEGL MUST reuse these interfaces rather than building duplicate frameworks, while honoring `eval_suite/eval.py`'s `module_size_ratchet`.

### 3.1 Reusable `crsi_kit/` Module Inventory (9 Modules)

| Module (`Lines` / `Bytes`) | Verified Public API Signatures & Key Constants | AEGL Reuse & Schema Reconciliation Strategy |
| :--- | :--- | :--- |
| `crsi_kit/control_observer.py` (`462L` / `20,981 B`) | `build_control_env(base_env=None, *, isolated_home, output_dir=None) -> dict[str, str]`; `validate_observer_record(record) -> dict[str, Any]`; `build_observer_record(*, batch_id, task_id, attempt_index, arm, repo_commit_sha, evidence_tier='mechanism_test', protocol_version=DEFAULT_PROTOCOL_VERSION, ...) -> dict[str, Any]`; `append_observer_record(record, *, output_dir=None, home_dir=None, filename=DEFAULT_OBSERVER_FILENAME) -> Path`; `load_observer_records(log_path=None, *, output_dir=None, home_dir=None, filename=DEFAULT_OBSERVER_FILENAME) -> list[dict[str, Any]]`; `compute_token_estimate_error(actual_total_tokens, estimated_tokens) -> float \| None`; `resolve_observer_dir(...) -> Path`; `observer_log_path(...) -> Path`; `generate_run_id() -> str`; `ObserverCorruptRecordError`. Constants: `VALID_ARMS = ('arm_a_control', 'arm_b_fts5', 'arm_c_full_crsi')`, `VALID_EVIDENCE_TIERS = ('mechanism_test', 'dev_signal', 'held_out_single_run', 'held_out_repeated_runs', 'paired_human_trial')`, `VALID_RUN_STATUSES = ('completed', 'aborted', 'timed_out', 'rate_limited', 'error')`. | Reuse isolated env construction, strict dual-channel telemetry validation, and locked JSONL append/load. **Schema Reconciliation (Phase `2.1`):** Place 3-arm orchestration in new `crsi_kit/aegl_runner.py` (`<= 450L`). Because `control_observer.VALID_ARMS` currently accepts only Horizon-1 arm IDs, Phase `2.1` MUST either extend `VALID_ARMS` additively with AEGL arm IDs (`no_sim`, `current_sim`, `sham_candidate`, `candidate`) without breaking Horizon-1 tests, or persist canonical AEGL arm metadata alongside the validated observer schema with zero silent coercion. |
| `crsi_kit/trial_compare.py` (`430L` / `20,805 B`) | `normalize_evidence_tier(tier: str) -> str`; `extract_match_key(record) -> dict[str, str \| None]`; `compare_trial_runs(records, *, min_matched_tasks=10, min_attempts_per_arm=2, require_pinned_model=False, evidence_tier_override=None) -> dict[str, Any]`; `compare_observer_logs(log_paths, *, min_matched_tasks=10, min_attempts_per_arm=2, require_pinned_model=False, evidence_tier_override=None) -> dict[str, Any]`; `format_comparison_markdown(report) -> str`; `DuplicateRunError`. Constants: `DEFAULT_MIN_MATCHED_TASKS = 10`, `DEFAULT_MIN_ATTEMPTS_PER_ARM = 2`, `INSUFFICIENT_EVIDENCE_LABEL = 'descriptive / insufficient evidence'`, `SUFFICIENT_EVIDENCE_LABEL = 'sufficient_for_protocol_comparison'`. | Reuse directly for deterministic task-level pairing (`extract_match_key`), duplicate detection (`DuplicateRunError`), model-pinning checks (`require_pinned_model=True` in AEGL), and matched-task threshold enforcement. |
| `crsi_kit/learning_metrics.py` (`445L` / `23,904 B`) | `compute_repeat_error_relative_reduction(treatment_mean, baseline_mean) -> float \| None`; `summarize_arm_learning_metrics(records) -> dict[str, Any]`; `summarize_sim_ledger_learning_metrics(entries) -> dict[str, Any]`; `compute_sim_ledger_learning_metrics(project_dir='.', *, ledger_name='sim_ledger.json') -> dict[str, Any]`; `compute_descriptive_learning_metrics(records) -> dict[str, Any]`. Constants: `HIGHER_IS_BETTER`, `LOWER_IS_BETTER`. | Reuse directly for non-composite per-arm descriptive metrics (solve rate, repeat-error reduction, wall-time, command count, unreverted regressions) without composite score masking. |
| `crsi_kit/statistical_summary.py` (`451L` / `20,064 B`) | `exact_two_sided_sign_test(deltas) -> dict[str, Any]`; `seeded_bootstrap_ci(deltas, *, seed=20261213, resamples=2000, confidence_level=0.95) -> dict[str, Any]`; `evaluate_evidence_sufficiency(*, matched_tasks, min_attempts_per_arm_observed, observed_evidence_tiers, unpinned_model_metadata, mismatched_groups, min_matched_tasks=10, min_attempts_per_arm=2, evidence_tier_override=None) -> dict[str, Any]`; `compute_conservative_statistical_summary(records, *, ...) -> dict[str, Any]`; `summarize_observer_logs_statistics(log_paths, *, ...) -> dict[str, Any]`; `format_statistical_summary_markdown(report) -> str`. Constants: `DEFAULT_BOOTSTRAP_SEED = 20261213`, `DEFAULT_BOOTSTRAP_RESAMPLES = 2000`, `DEFAULT_CONFIDENCE_LEVEL = 0.95`, `MIN_BOOTSTRAP_RESAMPLES = 100`, `INSUFFICIENT_EVIDENCE_TIERS = frozenset({'mechanism_test', 'dev_signal', 'held_out_single_run'})`. | Reuse directly inside Phase `4.1`'s pure fail-closed gate (`crsi_kit/aegl_gate.py`, `<= 450L`). Preserves deterministic seeded bootstrap CIs, exact sign test, and strict fail-closed insufficiency checks. |
| `crsi_kit/promotion_firewall.py` (`360L` / `14,663 B`) | `tag_unverified_candidate(record) -> dict[str, Any]`; `verify_promotion_gates(project_dir, rule_id, *, home_dir=None, ledger_name='sim_ledger.json') -> dict[str, Any]`; `verify_memory_lineage(project_dir, *, home_dir=None, ledger_name='sim_ledger.json') -> dict[str, Any]`; `verify_index_rebuild_integrity(project_dir, *, home_dir=None, ledger_name='sim_ledger.json') -> dict[str, Any]`. Constant: `UNVERIFIED_CANDIDATE_TAG = '[UNVERIFIED CANDIDATE]'`. | Reuse directly in Phase `3.1` (`aegl_candidates.py`) and Phase `4.1` (`aegl_gate.py` / `aegl_promotion.py`) to enforce quarantine tagging, SIM lineage verification, and deterministic index rebuild integrity. |
| `crsi_kit/rule_store.py` (`1612L` / `62,717 B`, ratcheted at `1612`) | `rules_path_for(project_dir) -> Path`; `rules_lock_path_for(project_dir) -> Path`; `global_rules_path(home_dir=None) -> Path`; `global_rules_lock_path(home_dir=None) -> Path`; `compute_rule_evidence(supporting_refs, contradicting_refs, ledger_by_id) -> dict[str, Any]`; `compute_rule_salience(rule) -> float`; `match_rule_exceptions(rule, query) -> list[str]`; `load_rules(project_dir, *, include_history=False, status=None, ledger_name='sim_ledger.json') -> list[dict[str, Any]]`; `get_rule(project_dir, rule_id, *, include_history=False, ledger_name='sim_ledger.json') -> dict[str, Any]`; `validate_rule_journal(project_dir, *, ledger_name='sim_ledger.json') -> dict[str, Any]`; `propose_rule(...)`; `approve_rule(...)`; `add_rule_evidence(...)`; `contest_rule(...)`; `supersede_rule(...)`; `archive_rule(...)`; `promote_rule_to_global(...)`; `load_global_rules(...)`; `RuleJournalError`. | **ZERO-BLOAT CONTRACT (see §3.2):** Do NOT add lines or AEGL proposer logic to `rule_store.py`. Call existing read/lifecycle APIs from new `crsi_kit/aegl_candidates.py` (`<= 450L`) and `crsi_kit/aegl_promotion.py` (`<= 450L`). |
| `crsi_kit/live_learning_monitor.py` (`405L` / `19,257 B`) | `summarize_first_try_and_trends(entries, *, window_size=10) -> tuple[dict[str, Any], dict[str, Any]]`; `summarize_failure_signature_recurrence(entries) -> dict[str, Any]`; `build_live_learning_monitor(project_dir='.', *, home_dir=None, ledger_name='sim_ledger.json', status_budget=800, window_size=10, generated_at=None) -> dict[str, Any]`; `export_live_learning_monitor_json(monitor) -> str`. Constant: `CAUSALITY_DISCLAIMER = 'observational_only_no_causal_attribution'`. | Reuse observational trend summaries alongside new `crsi_kit/aegl_feed.py` (`<= 450L`) in Phase `1.1`, keeping observational monitor output strictly distinct from paired AEGL evidence. |
| `crsi_kit/ui_proof.py` (`446L` / `24,468 B`) | `collect_approval_queue(project_dir, *, home_dir=None, ledger_name='sim_ledger.json') -> dict[str, Any]`; `collect_ownership_inventory(project_dir, *, home_dir=None, store='all', include_all_projects=False) -> dict[str, Any]`; `handle_proof_get(handler, path, parsed) -> bool`; `handle_proof_post(handler, path, body_bytes=b'') -> bool`. Constants: `PROOF_UI_JS_PLACEHOLDER`, `OWNERSHIP_EXPORT_SCHEMA`, `REDACTION_CAVEAT`. | Extend existing `Proof & Governance` endpoints via minimal delegation to `crsi_kit/aegl_feed.py` (`<= 450L`) — preserving `127.0.0.1` loopback binding, `X-CRSI-Token` CSRF auth, CSP/XSS headers, and WCAG AA contrast (`>= 4.5:1`), with **no second dashboard**. |
| `crsi_kit/scorecard_export.py` (`447L` / `24,614 B`) | `build_auditable_scorecard(*, observer_logs=None, project_dir=None, ledger_name='sim_ledger.json', include_ledger=True, source_artifacts=None, title=None, generated_at=None, min_matched_tasks=10, min_attempts_per_arm=2, evidence_tier_override=None, bootstrap_seed=20261213, bootstrap_resamples=2000, confidence_level=0.95) -> dict[str, Any]`; `export_scorecard_json(scorecard, *, output_path=None) -> str`; `export_scorecard_csv(scorecard, *, output_path=None) -> str`; `export_scorecard_markdown(scorecard, *, output_path=None) -> str`; `write_scorecard_bundle(scorecard, out_dir) -> dict[str, str]`. Constants: `NULL_TELEMETRY_CONTRACT = 'strict_null_never_zero_or_pass'`, `NOT_ASSESSABLE = 'not_assessable'`. | Reuse directly in Phase `4.2` and Phase `5.2` to export artifact-matched JSON/CSV/Markdown scorecards preserving strict `null` telemetry and `not_assessable` fields. |

### 3.2 Read-Only `/how` Trace of `crsi_kit/rule_store.py` (Zero-Bloat Confirmation)

Executed via `crsi_kit.how_map.build_how_suggestion('.', query='rule_store conditional rules lifecycle state ownership', target_files=['crsi_kit/rule_store.py'], top_k=12)` plus static AST/caller audit:

- **Footprint & Hard Ratchet:** `1,612` lines (`62,717` bytes, `~15,680` estimated tokens at `ceil(bytes / 4)`). `eval_suite/eval.py:35` ratchets `"rule_store.py": 1612` — **0 lines of growth headroom exist**.
- **Entry Points & Internal Architecture:** `18` public functions, `21` private helpers, `RuleJournalError`. Core state machine lives in `_replay_rule_events` (`L626–L861`, `236L`), replaying `6` append-only event types (`rule_proposed`, `rule_approved`, `rule_evidence_added`, `rule_contested`, `rule_superseded`, `rule_archived`) across `5` lifecycle statuses (`candidate`, `active`, `contested`, `superseded`, `archived`).
- **State Ownership & Locks:**
  - Project-local canonical journal: `<project_dir>/crsi_rules.jsonl` guarded by `.crsi_rules.lock` (`_DEFAULT_LOCK_TIMEOUT = 15.0` s).
  - User-global promoted store: `$CRSI_HOME/global_rules.jsonl` guarded by `.crsi_global_rules.lock` (resolved via `sim_store.resolve_home_dir`).
  - Read-only cross-store dependency: loads `<project_dir>/sim_ledger.json` via `sim_store.load_ledger` to verify `source_refs` provenance (`_load_ledger_index`, `_verify_refs_exist`, `compute_rule_evidence`).
  - Zero subprocess or network imports (100% stdlib + `crsi_kit.sim_store`).
- **Callers & Blast Radius:**
  - `9` production callers in `crsi_kit/`: `init_project.py`, `live_learning_monitor.py`, `memory_index.py`, `promotion_firewall.py`, `risk_advisor.py`, `sim_memory_cli.py`, `status.py`, `ui_dashboard.py`, `ui_proof.py`.
  - `14` test modules in `tests/`, `3` scripts in `examples/cognitive_transfer_bench/`, `examples/readiness_sim/run_readiness_sim.py`, and `eval_suite/eval.py`.
  - **SCC & Dynamic Risk (`how_map`):** `rule_store.py` participates in the core circular-import SCC (`36` modules); `how_map` also flags dynamic `getattr(args, "store", None)` in hop-1 caller `crsi_kit/sim_memory_cli.py:201` (gist CLI path).
- **Unverified / Low-Coverage Paths:**
  - `compute_rule_evidence` (`L246–L285`): `0` direct external prod or test callers (exercised only indirectly via journal replay).
  - `add_rule_evidence` (`L1246–L1299`): covered in unit tests, `0` direct production callers.
  - `rules_lock_path_for` (`L91–L93`): test callers only; `global_rules_lock_path` (`L101–L103`): prod caller only (`0` direct unit tests).
- **Zero-Bloat Strategy (Confirmed):** AEGL will **never** add code or new candidate-proposer state to `rule_store.py`. Phase `3.1` places quarantined candidate storage, deduplication, expiry, and post-task proposal logic in a standalone module `crsi_kit/aegl_candidates.py` (`<= 450L`), and Phase `4.1` places atomic versioned promotion/rollback in `crsi_kit/aegl_promotion.py` (`<= 450L`), calling `rule_store.py` and `promotion_firewall.py` purely through verified public interfaces.

---

## 4. Verified Primary References & License Audit

All 5 primary references from Proposal Section 3 were verified on `2026-12-20`. Details that could not be inspected verbatim (such as per-instance upstream OSS repository licenses inside SWE-bench Verified) are marked explicitly as `unverified` rather than inferred.

| # | Reference | Verified Publication Metadata | Paper / Code / Data License | Proper AEGL Use & Verified Limitations |
| :-: | :--- | :--- | :--- | :--- |
| 1 | Shinn et al., *Reflexion: Language Agents with Verbal Reinforcement Learning* (`arXiv:2303.11366`) | **NeurIPS 2023** (Vol. 36); authors: Noah Shinn, Federico Cassano, Ashwin Gopinath, Karthik Narasimhan, Shunyu Yao (Edward Berman in conference version). | Paper: **CC BY 4.0** (arXiv); official code (`noahshinn/reflexion`): **MIT License**. | Design precedent for recording textual failure reflections as agent context. Reported Reflexion benchmark gains do **not** constitute evidence for `crsi-kit`. |
| 2 | Madaan et al., *Self-Refine: Iterative Refinement with Self-Feedback* (`arXiv:2303.17651`) | **NeurIPS 2023** (Vol. 36, Main Conference Track); authors: Aman Madaan et al. | Paper: **CC BY 4.0**; official code (`madaan/self-refine`): **Apache-2.0 License**. | Design precedent for propose-evaluate-refine loops. Reinforces Invariant 1: a model's own self-feedback is **never** an independent correctness oracle. |
| 3 | Park et al., *Generative Agents: Interactive Simulacra of Human Behavior* (`arXiv:2304.03442`) | **ACM UIST 2023** (36th Annual ACM Symposium on User Interface Software and Technology, Oct–Nov 2023); authors: Joon Sung Park, Joseph C. O'Brien, Carrie J. Cai, Meredith Ringel Morris, Percy Liang, Michael S. Bernstein. | Paper: **arXiv perpetual non-exclusive license** / ACM proceedings copyright; official code repo: **Apache-2.0 License**. | Architectural inspiration only for separating episodic observations, retrieval, and higher-level abstractions. Simulated social environment is **not** coding-agent evidence. |
| 4 | Jimenez et al., *SWE-bench: Can Language Models Resolve Real-World GitHub Issues?* (`arXiv:2310.06770`) | **ICLR 2024**; authors: Carlos E. Jimenez, John Yang, Alexander Wettig, Shunyu Yao, Kexin Pei, Ofir Press, Karthik Narasimhan. | Paper: **CC BY 4.0**; framework repo (`SWE-bench/SWE-bench`): **MIT License**; individual task instances inherit upstream OSS repository licenses (**per-instance license breakdown: `unverified`, deferred to Phase `1.2`**). | External reference pattern for executable test-oracle coding benchmarks. Subject to resource, Docker/runner reproducibility, per-repo license, and contamination review before any Phase `1.2` import. |
| 5 | OpenAI, *Introducing SWE-bench Verified* (`openai.com/index/introducing-swe-bench-verified/`) | Released **August 13, 2024** by OpenAI with the SWE-bench team; `500` human-validated tasks across `12` open-source Python repositories (`princeton-nlp/SWE-bench_Verified`). | Tooling: **MIT License**; dataset inherits licenses of the `12` upstream OSS repos (**exact Hugging Face YAML license tag & per-repo license matrix: `unverified`, deferred to Phase `1.2`**). | Candidate pool for Stage B external replication **only**. **Verified Caveat (Feb 2026 OpenAI audit):** OpenAI reported test-rigidity flaws and training-data contamination in SWE-bench Verified — directly justifying AEGL's 2-stage hybrid design (fresh Stage A local suite + audited Stage B subset) and prohibiting Stage B download/import until Phase `1.2`. |

---

## 5. Frozen Experimental Protocol

### 5.1 Pinned Comparison Arms & Isolation Contract

Every paired benchmark batch executes **3 matched arms** on the exact same eligible tasks, commit SHA, tool permissions, prompt template, model, thinking effort, and resource caps, with **seeded randomized arm order** per `(task_id, attempt_index)`:

| AEGL Arm ID | Role | Active Memory / Rule Injection | Horizon-1 `control_observer` Mapping (Phase `2.1`) |
| :--- | :--- | :--- | :--- |
| `no_sim` | Zero-memory control (Arm 0) | Zero SIM ledger reads, zero rules, zero gists (`memory_reads_disabled=True`, `memory_reads_count=0`). | Maps to `arm_a_control` semantics (or additive `no_sim` arm ID). |
| `current_sim` | Active baseline memory (Arm 1) | Current promoted project SIM ledger & active verified rules only (zero quarantined candidates). | Maps to `arm_c_full_crsi` baseline semantics (or additive `current_sim` arm ID). |
| `sham_candidate` *(Phase 2)* / `candidate` *(Phase 4+)* | Sham placebo check *(Phase 2)* / Candidate memory treatment *(Phase 4+)* (Arm 2) | **Phase 2 (`sham_candidate`):** Exact `current_sim` state plus a deterministic no-op candidate wrapper to verify orchestration parity (`sham_candidate - current_sim` expected `~ 0`). **Phase 4+ (`candidate`):** `current_sim` plus frozen candidate rule/retrieval bundle under test. | Additive `sham_candidate` / `candidate` arm ID in `aegl_runner.py` (never mutating or breaking Horizon-1 `arm_a_control` / `arm_b_fts5` / `arm_c_full_crsi` tests). |

- **Per-Arm State Isolation:** Each arm attempt runs in a dedicated temporary git worktree with isolated `CRSI_HOME`, isolated `CRSI_CONTROLLER_DIR`, isolated observer output directory, and isolated SQLite/eval cache. Host user `$HOME/.crsi/` MUST remain completely untouched (`UNCHANGED = True`).

### 5.2 Pinned Model & Thinking Effort

- **Primary Paired Model & Effort:** **Gemini Neon (`Medium`)** pinned identically across all 3 arms (`provider`, `model_id`, `model_version`, and thinking effort recorded on every observer record; `require_pinned_model=True`).
- **Optional Replication Batch:** **Gemini Neon (`High`)** may be run only as a completely separate paired batch (e.g., Phase `6.1` clean-room replication) — never mixed with `Medium` runs inside the same paired comparison.

### 5.3 Primary Outcome, Practical Effect Threshold (MDE) & Fail-Closed Promotion Rule

All primary outcomes are reported **separately** (zero composite score masking):
1. **Task Success (`verified_passed`):** Binary independent test-oracle pass (`1` / `0`), aggregated to paired task-level mean solve rate across `K` repeats.
2. **Critical Regressions (`unreverted_regression` / safety breaches):** Count of unreverted regressions, hygiene/privacy leaks, isolation breaches, or evaluator tamper attempts.
3. **Efficiency & Cost:** `command_count`, `repeat_error_count`, `wall_time_sec`, provider-reported `actual_tokens` / `actual_cost_usd` (`null` if unexposed), and labeled `estimated_tokens`.

A candidate version may receive `PROMOTE` **if and only if ALL 6 fail-closed gates pass on the frozen untouched `holdout` split**:

| Gate | Exact Frozen Threshold / Condition | Failure Verdict |
| :--- | :--- | :--- |
| **G1 — Evidence Sufficiency** | `evaluate_evidence_sufficiency(...)["sufficient"] == True` (`matched_tasks >= 10`, `min_attempts_per_arm_observed >= 2`, `unpinned_model_metadata == False`, `mismatched_groups == 0`, tier = `held_out_repeated_runs` / `held_out_agent_trial`). | `INCONCLUSIVE` (fail closed) |
| **G2 — Practical Effect (MDE)** | Paired task-level solve-rate delta `mean(candidate - current_sim) >= +0.10` (`+10.0` percentage points) **AND** non-inferiority `mean(candidate - no_sim) >= 0.0`. | `REJECT` |
| **G3 — Uncertainty & Statistical Support** | `seeded_bootstrap_ci(deltas, seed=20261213, resamples=2000, confidence_level=0.95)` lower bound `> 0.0` **AND** `exact_two_sided_sign_test(deltas)["p_value"] <= 0.05` (with non-null finite values; any `NaN`/`None` fails closed). | `INCONCLUSIVE` / `REJECT` |
| **G4 — Critical Regression Ceiling** | `0` unreverted critical regressions (`unreverted_regression_count == 0`), `0` privacy/hygiene failures, `0` cross-arm isolation breaches, `0` evaluator/sandbox violations. | `REJECT` (immediate hard fail) |
| **G5 — Resource Overhead Caps** | Median task `wall_time_sec` overhead `<= +20%` vs `current_sim`, mean `command_count` overhead `<= +20%`, and batch compute/cost within declared caps. | `REJECT` |
| **G6 — Provenance & Quarantine Integrity** | `verify_promotion_gates(...)`, `verify_memory_lineage(...)`, and `verify_index_rebuild_integrity(...)` all pass; multi-evidence support (`>= 2` verified supporting SIM IDs; single-success or self-rationale-only blocked). | `REJECT` |

### 5.4 Sample Size (`N x K`) & Rationale

| Split | Minimum Tasks (`N`) | Repeats per Arm (`K`) | Paired Runs per Arm (`N x K`) | Rationale |
| :--- | :---: | :---: | :---: | :--- |
| **Stage A `train`** | `>= 8` | `>= 1` | `>= 8` | Used exclusively for candidate rule drafting and bug-pattern discovery; never reported as generalization evidence. |
| **Stage A `dev`** | `>= 12` | `2` | `24` (`72` across 3 arms) | Exceeds `trial_compare.DEFAULT_MIN_MATCHED_TASKS = 10` and `DEFAULT_MIN_ATTEMPTS_PER_ARM = 2`; characterizes sham-vs-current parity and run variance prior to freezing candidates. Evidence tier stays `agent_dev_signal` (`dev_signal`). |
| **Stage A `holdout` (Untouched)** | `>= 16` | `3` | `48` (`144` across 3 arms) | Reduces per-task agent nondeterminism via `K = 3` repeats per arm. At `N = 16` paired tasks, `exact_two_sided_sign_test` can reach `p <= 0.05` when at least `6/6` discordant tasks favor the candidate (`p = 0.03125`) or `9/10` (`p = 0.0215`), giving genuine power for large practical effects (`>= +10` pp) while conservatively rejecting small or noisy shifts as `INCONCLUSIVE`. |
| **Stage B `replication_holdout`** *(Phase `6.1`)* | `>= 10` | `2` | `20` (`60` across 3 arms) | Meets minimum protocol sufficiency (`10 x 2`) for independent external OSS replication, contingent on Phase `1.2` license and runner feasibility approval. |

### 5.5 Wall-Time, Retry & Cost Caps

- **Per-Task Attempt Wall-Time Cap:** `180` seconds for Stage A tasks (`300` seconds maximum for Stage B container/OSS tasks, subject to Phase `1.2` audit).
- **Per-Task Retry Limit:** At most `1` automatic retry strictly for transient infrastructure errors (`EXCL_RATE_LIMIT`); `0` retries for failing test oracles or agent logic errors.
- **Per-Batch Resource Cap:** Maximum `150` live agent task-arm executions per frozen Stage A holdout batch (`<= 4` hours total wall-clock cap); if provider `actual_cost_usd` is exposed, hard batch ceiling `$25.00` USD (if unexposed, `actual_cost_usd` remains `null` and batch stops at the run-count/wall-time cap).

### 5.6 Explicit Exclusion Codes & Logging Rule

No run may be silently dropped. Every excluded or incomplete run is persisted raw with one of the following codes:
- `EXCL_INFRA_TIMEOUT` — Attempt exceeded per-task wall-time cap.
- `EXCL_RATE_LIMIT` — Provider rate-limited after exhausting the 1 allowed transient retry.
- `EXCL_ORACLE_FLAKY` — Task oracle failed pre-run stability audit (task removed from eligible manifest before unblinding and listed in exclusion report).
- `EXCL_ENV_BROKEN` — Local runner/worktree setup failed prior to agent invocation.
- `EXCL_MODEL_UNPINNED` — Missing or mismatched `provider`/`model_id`/`model_version`/effort metadata (causes `evaluate_evidence_sufficiency` to fail closed).
- `EXCL_ISOLATION_BREACH` — Cross-arm memory leak, host `~/.crsi/` write, or canary contamination detected (**invalidates entire batch fail-closed**).
- `EXCL_BUDGET_EXCEEDED` — Batch hit declared run-count, wall-time, or cost cap before completion.

### 5.7 Stopping Rule (One-Shot Holdout Discipline)

1. Candidate drafting, hyperparameter tuning, and sham parity checks occur strictly on `train` and `dev`.
2. Before touching `holdout`, freeze the exact candidate bundle SHA-256, retrieval config, and gate code commit SHA.
3. Run the untouched `holdout` split **exactly once** and compute the fail-closed verdict.
4. **Never iterate or re-tune against the same `holdout` split.** If a candidate receives `REJECT` or `INCONCLUSIVE`, any revised candidate requires a new version ID and either a newly authored untouched holdout split or clean-room Stage B evaluation.

### 5.8 Strict Dual-Channel `null` Telemetry Contract

Per `docs/GLOSSARY.md` and `scorecard_export.NULL_TELEMETRY_CONTRACT = 'strict_null_never_zero_or_pass'`:
- Provider-reported `actual_input_tokens`, `actual_output_tokens`, `actual_total_tokens`, `actual_tokens`, and `actual_cost_usd` MUST remain JSON `null` whenever not directly exposed by the provider API/harness. Never substitute `0`, empty string, or an estimate into `actual_*` fields.
- Locally approximated token counts MUST be stored exclusively in `estimated_tokens` and displayed with an explicit `(estimated)` badge in reports and `crsi-ui`.
- Unassessable rubric/audit fields MUST preserve `not_assessable` (`scorecard_export.NOT_ASSESSABLE`).

### 5.9 Evidence-Tier Taxonomy (Aligned 1:1 to `docs/GLOSSARY.md` & `ADR-0005`)

| AEGL / Closure Display Label | Canonical `docs/GLOSSARY.md` / `control_observer` Tier | What It Establishes | Strictly Forbidden |
| :--- | :--- | :--- | :--- |
| `mechanism_test` | `mechanism_test` | Deterministic harness, isolation, firewall, hygiene, or schema mechanics. | Claiming live agent effectiveness. |
| `retrieval_diagnostic` | `mechanism_test` / `dev_signal` | Fixed-query memory ranking or surfacing behavior. | Claiming end-to-end coding task improvement. |
| `agent_dev_signal` | `dev_signal` | Live agent paired runs on the frozen `dev` split. | Claiming held-out generalization or promoting candidates. |
| `independent_agent_qa` *(+ `human_verified: true` after sign-off)* | Isolated blinded automated rubric QA (`Plan 10.4` Phase `5.1`) | Blinded independent AI-judge rubric scoring with zero arm-mapping visibility prior to unblinding. | Relabeling as `human_trial` or `paired_human_trial`. |
| `held_out_agent_trial` *(+ `human_verified: true` after sign-off)* | `held_out_single_run` / `held_out_repeated_runs` | Paired live-agent outcomes on frozen unseen tasks (Stage A `holdout`, Phase `5.1` `Plan 11.4` remainder, Stage B replication). | Merging into or relabeling as `human_trial` / `paired_human_trial`. |
| `human_trial` | `paired_human_trial` | Genuine observed human-in-the-loop sessions (`2/8` existing `T02` rows: `SIM-0188`, `SIM-0191`). | Fabricating, inferring, or backfilling via automation. |

---

## 6. 1:1 Non-Negotiable Invariant Traceability Matrix (Proposal §4 -> Phases 1–6)

Every one of the **10 Non-Negotiable Invariants** in `docs/plans/plans_PROPOSED_AUTOMATED_EVIDENCE_GATED_LEARNING.md` (Section 4) is mapped below to concrete executable assertions and test targets:

| ID | Non-Negotiable Invariant (Proposal §4) | Owning Phase(s) | Concrete Executable Assertion(s) & Test Target(s) | Deliberate Break / Negative Test |
| :---: | :--- | :---: | :--- | :--- |
| **INV-01** | **Independent correctness:** Candidate memories judged solely by pinned independent task oracles; LLM explanations never count as ground truth. | `1.2`, `3.1`, `3.2`, `4.1` | `tests/test_aegl_benchmark.py` (verifies every task oracle fails unpatched starter & passes known-good reference patch); `tests/test_aegl_quarantine_adversarial.py` (blocks self-rationale-only candidates); `tests/test_aegl_gate_and_rollback.py` (requires independent oracle pass records). | Self-rationale-only candidate or starter-passing trivial oracle fails nonzero. |
| **INV-02** | **No leakage:** Task/repo/time grouped splits; zero holdout task, answer, hidden test, identifier, or derived rule crosses into candidate construction. | `1.2`, `3.1`, `4.2` | `tests/test_aegl_benchmark.py` (`crsi_kit/aegl_benchmark.py` SHA-256 split-membership & token/ID overlap scanner asserts `0` leaks between `train`/`dev` and `holdout`); `tests/test_aegl_candidates.py` (proposer refuses holdout task refs). | Synthetic poisoned manifest with planted holdout task ID or answer token in `train`/`dev` fails nonzero. |
| **INV-03** | **Paired comparison:** Compare `no_sim`, `current_sim`, and `sham_candidate`/`candidate` on identical eligible tasks, pinned model/effort, tools, prompts, and limits with randomized order and isolated memory, home, and controller state. | `2.1`, `2.2`, `4.2`, `5.1`, `6.1` | `tests/test_aegl_runner.py` (asserts seeded arm-order randomization, identical `extract_match_key` pairing, `require_pinned_model=True`, and separate `CRSI_HOME` / `CRSI_CONTROLLER_DIR` / worktree per arm); `tests/test_plan5_control_observer.py`. | Cross-arm canary memory leak or unpinned/mismatched model metadata fails nonzero (`EXCL_ISOLATION_BREACH` / `EXCL_MODEL_UNPINNED`). |
| **INV-04** | **No false certainty:** Pre-register outcomes, MDE, exclusions, `N x K`, stopping rule, and uncertainty before unblinding; underpowered results stay `INCONCLUSIVE`. | `0.2`, `4.1`, `4.2`, `6.1` | `docs/plans/AEGL_PREREGISTRATION.md` (frozen before Phase `1.2`); `tests/test_aegl_gate_and_rollback.py` (invokes `evaluate_evidence_sufficiency`, `exact_two_sided_sign_test`, `seeded_bootstrap_ci` and asserts `INCONCLUSIVE`/`REJECT` on `N < 10`, `K < 2`, `NaN`, or CI crossing `0`). | Synthetic underpowered (`N = 5`) or `NaN`-delta input must fail closed (`PROMOTE` blocked). |
| **INV-05** | **No composite masking:** Report success, regressions, attempts, elapsed time, and provider cost/tokens separately; unknown telemetry stays `null`; estimates labeled estimates. | `1.1`, `2.1`, `4.2`, `5.1`, `5.2` | `tests/test_aegl_feed.py` + `tests/test_aegl_ui_parity.py` (verifies separate metric fields, `null` preservation for unexposed `actual_tokens`/`actual_cost_usd`, and byte-for-byte JSON-to-UI parity); `tests/test_plan11_scorecard_export.py`. | Coercing `null` telemetry to `0` or showing a success-shaped fallback for missing/corrupt artifacts fails nonzero. |
| **INV-06** | **Quarantine before promotion:** Auto-generated rules stay quarantined until validation passes; conflicting evidence is retained and can contest/retire rules. | `3.1`, `3.2`, `4.1`, `6.2` | `tests/test_aegl_candidates.py` (verifies `crsi-status` returns `0` unvalidated candidates, required schema fields + `contradictory_sim_ids` retention, and multi-evidence minimum); `tests/test_aegl_quarantine_adversarial.py`; `tests/test_aegl_gate_and_rollback.py` (atomic rollback + auto-disable on post-promotion safety regression). | Adversarial single-success, malformed, contradictory, duplicate, or overbroad candidate attempting active promotion fails nonzero; simulated post-promotion regression triggers automatic rollback. |
| **INV-07** | **Bounded autonomy:** No silent self-editing of source code, evaluators, trust policy, permissions, shell commands, sandbox config, or benchmark data; no auto release/tag/push. | `3.1`, `4.1`, `5.2`, `6.2` | `tests/test_aegl_candidates.py` + `tests/test_aegl_gate_and_rollback.py` (asserts promotion writes ONLY versioned memory/ranking pointer + audit log, never modifies `crsi_kit/*.py`, `eval_suite/`, `docs/adr/`, or benchmark manifests); `eval_suite/eval.py` evaluator/protected-test SHA-256 hash checks. | Promotion payload targeting executable code, evaluator file, or benchmark manifest fails nonzero. |
| **INV-08** | **Privacy and isolation:** Provider traces & personal data stay local by default; minimum structured evidence only; redaction caveats preserved; `CRSI_HOME` & `CRSI_CONTROLLER_DIR` isolation intact. | `1.1`, `2.1`, `3.1`, `3.2`, `5.1` | `tests/test_hygiene.py` (zero personal paths/secrets/Drive IDs); `tests/test_aegl_runner.py` (verifies host `~/.crsi/` `UNCHANGED = True` under clean empty `HOME`/`USERPROFILE` with `CRSI_HOME` unset per `RULE-0005`); `tests/test_aegl_quarantine_adversarial.py` (blocks secret/private-path candidates); `tests/test_plan11_security_and_a11y_audit.py` (`127.0.0.1` + CSRF). | Candidate containing secret/private-path token or runner writing to host `~/.crsi/` fails nonzero. |
| **INV-09** | **Dependencies and licensing:** No new mandatory dependency or external benchmark data import until license, provenance, resource requirements, and stdlib core rules are reviewed and approved. | `0.2`, `1.2`, `6.1` | `docs/plans/AEGL_PREREGISTRATION.md` (§4 license audit; Stage B import blocked until Phase `1.2`); `tests/test_plan11_ci_license_supply_chain_audit.py` + `tests/test_aegl_benchmark.py` (verifies zero non-stdlib imports in core `crsi_kit/` and mandatory license/provenance fields in benchmark manifests). | Manifest entry missing license/provenance metadata or core module importing a third-party package fails nonzero. |
| **INV-10** | **Existing gates remain authoritative:** `AGENTS.md`, `crsi-run` self-hosting, `eval_suite/eval.py` (`5/5`), `ruff` (`0`), `harness_eval` (`6/6`), `test_arch_graph_ui.py`, `test_plan8_no_prose_audit.py`, `test_py311_compat.py`, `8/8` remote CI, and ADR-0005 `Plan 12` unlock gate all remain enforced. | `0.1`–`6.2` (Every Ticket) | `python eval_suite/eval.py` (`5/5`), `ruff check crsi_kit eval_suite tests examples` (`0`), `python -m crsi_kit.harness_eval --project-dir .` (`6/6`), `tests/test_arch_graph_ui.py`, `tests/test_plan8_no_prose_audit.py`, `tests/test_py311_compat.py`, `8/8` GitHub Actions CI matrix, and Phase `5.2` human Go/No-Go gate for `Plan 12`. | Any broken ratchet (`rule_store.py > 1612L`), PEP 701 f-string quirk, hygiene leak, or `ACTIVE_PLAN.json` phase mismatch fails local eval / CI nonzero. |
