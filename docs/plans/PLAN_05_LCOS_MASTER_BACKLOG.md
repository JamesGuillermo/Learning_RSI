# Plan 05 LCOS Master Execution Backlog

> **Status:** Active Execution Plan (Human-Gated). Reading this file does NOT authorize implementation.
> **Repository Baseline:** `crsi-kit 0.9.2.1`, commit `6d9c898` (`2026-12-08`).
> **Target Agent:** Gemini Neon Medium (Antigravity).
> **Product Vision (V1 — Horizon 1):** Local-first Developer/Researcher Cognitive Hub providing centralized persistent memory, fail-closed independent verification, reversible execution, and human-auditable proof for external coding agents.
> **Product Vision (V2 — Horizon 2, Strictly Post-Plan 11 Go Gate):** Multi-project LCOS control plane, agent-agnostic CLI/MCP hub, optional offline `Ollama`/`llama.cpp` runner, and evidence-gated hybrid retrieval.

---

## 1. Non-Negotiable Agent Execution Contract (READ FIRST)

Every Antigravity / Neon Medium run MUST obey all rules below:

1. **One Phase Only:** Execute **exactly one sub-phase** (e.g., `0.1`, `1.1`, `1.2`) per session. **STOP immediately** after delivering the Phase Completion Report. Never auto-advance to the next phase.
2. **Minimal Context Loading:** Read only:
   - `AGENTS.md` and `.agents/rules/crsi-sim.md`
   - `docs/plans/ACTIVE_PLAN.json`
   - The active phase section in this file
   - The exact files listed in that phase and their direct callers
3. **Strict Edit Scope:** One cohesive behavior per phase. Touch at most **1–3 production files** plus focused tests/docs. If a phase requires >3 production files, STOP and propose a split before editing.
4. **Read-Only `/how` Trace Before Big Edits:** Before editing any legacy file over 40 KB (`loop_runner.py`, `memory_index.py`, `status.py`, `rule_store.py`, `git_isolation.py`, `sim_store.py`, `gist_store.py`), output a brief read-only trace of entry points, state ownership, and unverified paths.
5. **Plan & Approve Before Edit (Always Default):** Before modifying any file in **any** phase (including `[IMPLEMENTATION]`, `[VERIFICATION]`, `[DOCS ONLY]`, and `[HUMAN GATE]`), post a concise plan listing exact files, intended behavior, risks, and tests, and **WAIT for explicit human `"Approved"`** before editing. Carry this always-wait-for-approval default forward into every handoff prompt.
6. **New Module Discipline:** Single responsibility, generally under 450 lines. Never split files solely to hit a line count.
7. **Deterministic-First Rule:** Never add an LLM call, background daemon, or new agent role when deterministic Python + SQLite FTS5 solves the task reliably.
8. **No Weakened Gates:** Never skip, delete, or loosen an existing test assertion to make a check pass. A test failure is evidence to diagnose.
9. **Test & Privacy Isolation:** Preserve `CRSI_HOME` and `CRSI_CONTROLLER_DIR` isolation in all tests. Never read, print, or export private global conversation logs.
10. **Frozen Scope Quarantine:** Do **NOT** modify, refactor, or include in context selection:
    - `experiments/latent_bridge/`
    - `non_coder_pack/`
    - `workflows/` (Google Workspace packs)
11. **License & Dependency Gate:** No new dependency, model, cloud provider, sandbox backend, schema migration, release, or Git tag without explicit human approval. Core LCOS allows permissive open-source licenses only (MIT, Apache-2.0, BSD, PSF; LGPL permitted only for optional OS-level CLI tools like Linux `bwrap`). Closed-source apps (e.g., LM Studio desktop app) and archived legacy servers (e.g., Letta V1) are prohibited as core dependencies.
12. **Honest Telemetry & Claims:** Unknown values MUST stay `null` (never `0` or `"pass"`). Tag all benchmark evidence with its tier: `mechanism_test`, `dev_signal`, `held_out_single_run`, `held_out_repeated_runs`, or `paired_human_trial`.
13. **Self-Hosting Hygiene:** Follow `AGENTS.md` branch/worktree rules and record SIM outcomes only after tests actually run. Never claim success for an unrun or failed command.

### Required Phase Completion Report (Paste At End of Every Run)

```text
Phase / objective:
Evidence tier (N/A / mechanism_test / dev_signal / held_out_single_run / held_out_repeated_runs / paired_human_trial):
Files planned / files changed:
Behavior changed:
Tests run (exact commands) / results:
Manual verification evidence:
Metrics before -> after (or "not measured" with reason):
Known limitations / regressions:
SIM ID and commit:
Human decision needed:
```

---

## 2. Priority Order & Phase Status Tracker

| Priority | Plan | Horizon | Goal | Depends On | Status |
| --- | --- | --- | --- | --- | --- |
| P0 | **Plan 0** | H1 | Baseline capture, scope quarantine & Grill-Me ADRs | None | `[x]` Done (`0.1`–`0.4`) |
| P1 | **Plan 1** | H1 | Fail-closed evaluator JSON contract | Plan 0 | `[x]` Done (`1.1`–`1.4`) |
| P1 | **Plan 2** | H1 | OS-honest evaluator execution trust boundary | Plan 0 | `[x]` Done (`2.1`–`2.4`) |
| SQ | **Side-Quest 2.5** | H1 | Zero-token interactive AST architecture & dependency map in `crsi-ui` | Plan 2 | `[x]` Done (`2.5`) |
| P1 | **Plan 3** | H1 | Recovery, SHA-256 integrity & multi-project locking | Plans 1–2 | `[x]` Done (`3.1`–`3.4`) |
| P1 | **Plan 4** | H1 | CoALA 4x3 memory provenance, corruption & privacy firewall | Plan 0 | `[x]` Done (`4.1`–`4.4`) |
| P2 | **Plan 5** | H1 | Passive control observer & matched paired sessions | Plans 2, 4 | `[x]` Done (`5.1`–`5.5`) |
| P2 | **Plan 6** | H1 | Claim-indexed compute efficiency & learning metrics | Plan 5 | `[x]` Done (`6.1`–`6.5`) |
| P2 | **Plan 7** | H1 | Relevance-ranked repository context & `/how` map | Plan 6 | `[x]` Done (`7.1`–`7.5`) |
| P3 | **Plan 8** | H1 | Deterministic ops & P-Stack `/no-prose` instruction pruning | Plans 3, 6–7 | `[x]` Done (`8.1`–`8.5`) |
| P3 | **Plan 9** | H1 | Responsibility-driven decomposition of core monoliths | Plans 1–4, 8 | `[x]` Done (`9.1`–`9.5`) |
| P3 | **Plan 10** | H1 | OOD transfer, cross-project isolation & blind human audit | Plans 5–8 | `[~]` Active (`10.1`–`10.3`, `10.5` Complete; `10.4` blind human scoring pending -> `11.6`) |
| P3 | **Plan 11** | H1 | Proof UI, human approval queue, CI & Go/No-Go gate | Plans 1–10 | `[~]` Active (`11.1`–`11.3`, `11.5`, `11.5b` Complete — `8/8` CI green; `11.4` Partial -> `10.4` -> `11.6`) |
| Gate | **Plan 12** | H2 | LCOS control plane: registry, MCP hub, local LLM, gated vectors | Plan 11 Go | `[ ]` Locked |

---

## 3. Proposed Plan 0.2 Human Decision Defaults (To Ratify As ADRs)

These defaults are proposed for human approval in Phase `0.2`. Do not treat them as active until committed in `docs/adr/`.

| # | Decision | Proposed Default |
| --- | --- | --- |
| 1 | **OS & Sandbox Policy** | Linux + Windows CI. Linux: fail-closed `bubblewrap` (`bwrap`) sandbox option. Windows: explicit `--trusted-exec` (optional restricted Python worker); fail closed if OS filesystem/network sandbox is requested without a verified backend. |
| 2 | **Evaluator JSON Cutover** | Strict versioned JSON is default immediately for new/updated projects; legacy exit-0/`CRSI_SCORE` parsing available only behind explicit `--legacy-eval` + warning for 1 minor release. |
| 3 | **Token Telemetry** | Store provider-reported tokens/cost when exposed; otherwise store `null` alongside a clearly separate `estimated_tokens` channel. |
| 4 | **Experiment Size** | 10–12 matched tasks x 2–3 repeated runs across 3 arms (Arm A: No-CRSI Control, Arm B: SQLite FTS5-Only, Arm C: Full CRSI) on pinned model/provider. |
| 5 | **Conversation Privacy** | Strictly local-only (`project_private` / `user_profile`); never auto-exported or committed to Git; explicit opt-in sanitized export only. |
| 6 | **Refactoring Target** | Start only with `loop_runner.py` after Plans 1–3 tests exist; consider `memory_index.py` only if Plan 4/7 coupling proves it necessary. |
| 7 | **Support Target (V1)** | Local alpha developer/researcher workbench (CPU-only viable, zero mandatory paid APIs). |
| 8 | **Supply-Chain Ownership** | Creator owns release tags and periodic CI pin updates; keep core runtime dependencies near-zero (Python stdlib + SQLite). |

---

## 4. Horizon 1 — Trust, Measurement, Efficiency & Human Audit (Plans 0–11)

### Plan 0 — Baseline, Scope Quarantine, and Grill-Me ADRs (P0)

**Goal:** Capture verifiable ground truth for commit `6d9c898`, freeze non-core directories, and lock human trust/measurement decisions before changing any runtime code.
**Files:** `pyproject.toml`, `AGENTS.md`, `README.md`, `docs/plans/ACTIVE_PLAN.json`, `.github/workflows/ci.yml`, `eval_suite/eval.py`, `crsi_kit/loop_runner.py`.

- [x] **Phase 0.1 — Reproducible Baseline Capture** `[READ-ONLY]`
  - **Tasks:** Run full unit tests (`pytest`), fast/full project evaluator (`eval_suite/eval.py`), lint, coverage, readiness sim, and note GitHub Actions status for `6d9c898`. Record OS, Python version, commit SHA, exact commands, exit codes, durations, pass/fail counts, and host isolation. Mark unrun jobs `UNVERIFIED` (never "pass").
  - **Output:** Write baseline report to `docs/plans/BASELINE_6d9c898.md` (no runtime code changes).
  - **Stop Condition:** Human compares baseline against README/CI claims.

- [x] **Phase 0.2 — Ratify Trust & Architecture ADRs** `[HUMAN GATE]`
  - **Tasks:** Draft concise ADRs from Section 3 defaults: `docs/adr/0001-trust-boundary.md`, `docs/adr/0002-memory-authority.md`, and `docs/GLOSSARY.md`.
  - **Acceptance:** Human explicitly approves OS/sandbox rules, strict evaluator cutover, privacy defaults, and V1 support target.

- [x] **Phase 0.3 — Freeze Pre-Registered Measurement Protocol** `[HUMAN GATE]`
  - **Tasks:** Write `docs/plans/MEASUREMENT_PROTOCOL.md` defining: collected vs. `null` telemetry, 3 comparison arms (Arm A: Zero-Memory Control, Arm B: SQLite FTS5-Only, Arm C: Full CRSI), 2–3 attempt repeatability, pinned model/version/snapshot capture, and pre-registered task list.
  - **Acceptance:** Human approves protocol before any Plan 5–6 benchmark runs.

- [x] **Phase 0.4 — Scope Quarantine Manifest** `[DOCS ONLY]`
  - **Tasks:** Document `experiments/latent_bridge/`, `non_coder_pack/`, and `workflows/` as frozen non-core directories in `docs/adr/0003-scope-quarantine.md` so Horizon-1 agents exclude them from refactors and context retrieval.
  - **Acceptance:** Clear boundary recorded; no files deleted yet.

---

### Plan 1 — Fail-Closed Evaluator Result Contract (P1)

**Goal:** Ensure evaluator acceptance means "declared independent checks passed," never "process exited zero."
**Files:** `crsi_kit/loop_runner.py`, `crsi_kit/stack_detector.py`, `crsi_kit/init_project.py`, `tests/test_core_safety.py`, `tests/test_evaluator_contract.py`, `README.md`, `STEP_BY_STEP_PLAYBOOK.md`.

- [x] **Phase 1.1 — Specify Strict Evaluator JSON Schema** `[HUMAN GATE]` `[DOCS + TESTS ONLY]`
  - **Tasks:** Define versioned JSON contract: `schema`, finite `score` in `[0.0, 1.0]`, `passed` (bool), `evaluator_type` (`"deterministic" | "human" | "llm_judge"`), `eval_role` (`"dev_signal" | "held_out"`), `checks`, `blocking_failures`, `summary`. Document legacy `--legacy-eval` behavior and warning.
  - **Acceptance:** Human approves schema and migration window.

- [x] **Phase 1.2 — Implement Fail-Closed Parser Validation** `[IMPLEMENTATION]`
  - **Tasks:** Perform `/how` trace on `parse_eval_output()` in `loop_runner.py`. Reject absent payloads, malformed JSON, multiple JSON objects, `NaN`/`Infinity`, out-of-range scores, nonzero exits, contradictory `passed`/score/blocking failures, and `llm_judge` attempting to satisfy a deterministic gate. Remove silent `exit 0 -> 1.0` fallback in strict mode. Add `tests/test_evaluator_contract.py`.
  - **Acceptance:** All malformed/contradictory cases fail closed; legacy mode works only when explicitly enabled with warning.

- [x] **Phase 1.3 — Update Generated Evaluator Templates** `[IMPLEMENTATION]`
  - **Tasks:** Update `init_project.py` (and `stack_detector.py` if coupled) so newly initialized projects emit the strict JSON schema. Add migration warning when legacy evaluators run.
  - **Acceptance:** Newly scaffolded project passes strict contract; legacy warning tested.

- [x] **Phase 1.4 — End-to-End Gate Verification** `[VERIFICATION]`
  - **Tasks:** Add an end-to-end test proving a fake evaluator exiting `0` without valid JSON is **Rejected**, and valid passing/failing payloads map deterministically.
  - **Acceptance:** Human verifies strict and legacy behavior in disposable fixtures.

---

### Plan 2 — OS-Honest Evaluator Execution Trust Boundary (P1)

**Goal:** Eliminate implicit `shell=True` execution; make trusted mode explicit and sandbox mode fail closed with honest Linux vs. Windows guarantees.
**Files:** `crsi_kit/loop_runner.py`, `crsi_kit/loop_cli.py`, `crsi_kit/stack_detector.py`, new `crsi_kit/sandbox_adapter.py`, `tests/test_core_safety.py`, `tests/test_evaluator_execution_policy.py`, `SECURITY.md` (if approved).

- [x] **Phase 2.1 — Threat Model & Platform Matrix** `[HUMAN GATE]` `[DOCS/PROTOTYPE ONLY]`
  - **Tasks:** Document attacker capabilities, trusted inputs, Linux `bwrap` guarantees (empty tmpfs root, RO system binds, RW workspace bind, `--unshare-all`, `--die-with-parent`, resource/timeout caps; fail closed if user namespaces unavailable), and Windows honesty (Job Objects enforce resource/process-tree limits only, NOT filesystem/network isolation; require explicit `--trusted-exec` or fail closed when OS sandbox is requested).
  - **Acceptance:** Human approves platform matrix and backend choice.

- [x] **Phase 2.2 — Explicit Trusted-Mode UX & Safe `argv` Default** `[IMPLEMENTATION]`
  - **Tasks:** Update `loop_cli.py` and `loop_runner.py` to avoid `shell=True` by default, require explicit `--trusted-exec` (with visible warning in status/logs) for shell-dependent or unsandboxed commands, and never silently downgrade from sandbox to trusted mode.
  - **Acceptance:** Mode and guarantees appear clearly in CLI/log output.

- [x] **Phase 2.3 — Single-Purpose Sandbox Adapter** `[IMPLEMENTATION]`
  - **Tasks:** Implement approved backend in `crsi_kit/sandbox_adapter.py` (<450 lines) enforcing configured working directory, filesystem/env/network isolation (where OS guarantees exist), timeout, output cap, and child-process cleanup.
  - **Acceptance:** Unit tests verify fail-closed behavior whenever backend is missing or blocked.

- [x] **Phase 2.4 — Adversarial Execution Fixtures** `[VERIFICATION]`
  - **Tasks:** In disposable temp fixtures only (`tests/test_evaluator_execution_policy.py`), test env-secret read, outside-workspace read/write, network egress attempt, child-process escape, stdout flood, and timeout.
  - **Acceptance:** Human reviews threat model and adversarial test outputs.

---

### Side-Quest 2.5 — Zero-Token Interactive Architecture & Dependency Map in `crsi-ui` (Routed Pre-Plan 3)

**Goal:** Provide an always-current, 0-LLM-token, Pareto-friendly visual map of `crsi_kit` architecture, plain-English module roles, upstream/downstream blast radius, circular coupling alerts, and live Plan 05 progress directly inside `crsi-ui` — working 100% locally on unpushed repositories.
**Blends With Future Plans:**
- **Plan 7 (Relevance-Ranked Repo Context & `/how` Map):** Reuses the deterministic stdlib `ast` import/blast-radius graph in `crsi_kit/arch_graph.py` as the read-only static dependency foundation.
- **Plan 9 (Core Monolith Decomposition):** Gives live before/after visual proof when splitting `loop_runner.py` and `memory_index.py` and eliminating circular imports.
- **Plan 11 (Proof UI & Human Approval Queue):** Lives natively inside `crsi-ui` alongside auditable scorecards and approval workflows with one-click standalone SVG/HTML export.
**Files:** new `crsi_kit/arch_graph.py` (<300 lines, 100% stdlib `ast`, zero internal deps), minimal wiring in `crsi_kit/ui_server.py` and `crsi_kit/ui_dashboard.py` (or `crsi_kit/ui_assets/`), new `tests/test_arch_graph_ui.py`.

- [x] **Phase 2.5 — Zero-Token AST Architecture Graph & Interactive `crsi-ui` Tab** `[IMPLEMENTATION]`
  - **Tasks:**
    - Build single-purpose `crsi_kit/arch_graph.py` (<300 lines, zero internal deps) to deterministically scan local Python modules via `ast` (excluding frozen/vendor dirs: `experiments/latent_bridge/`, `non_coder_pack/`, `workflows/`, `.venv/`, `.crsi_worktrees/`), compute line counts, fan-in/fan-out, circular pairs, Pareto role badges (`Leaf / Safe`, `Core Hub`, `Monolith`, `Circular`), 4-box subsystem grouping (CLI/UI, Execution/Isolation, Memory/SIM, Analytics/Sync), and live `docs/plans/ACTIVE_PLAN.json` progress.
    - Expose a read-only JSON + standalone SVG/HTML endpoint in `crsi_kit/ui_server.py` (strictly local loopback, honoring existing `crsi-ui` security headers) and render an interactive zero-dependency Architecture Map tab in `crsi-ui` where clicking any module shows its plain-English docstring, Pareto badge, highlighted "Depends on" vs. "Used by (blast radius)" edges, and one-click SVG/HTML export.
    - Add focused tests in `tests/test_arch_graph_ui.py` verifying deterministic AST extraction, frozen-dir exclusion, circular-edge detection, `crsi-ui` endpoint response, and zero external dependencies.
  - **Acceptance:** `crsi-ui` auto-updates the interactive graph live from local unpushed files in <200ms with 0 LLM tokens; all existing `crsi-ui` security tests, `tests/test_arch_graph_ui.py`, and `tests/test_hygiene.py` pass; then advance `ACTIVE_PLAN.json` directly to Plan 3, Phase `3.1`.

---

### Plan 3 — Recovery, Manifest Integrity, and Multi-Project Locking (P1)

**Goal:** Guarantee byte-exact recovery across large files, mid-operation crashes, and concurrent sessions while keeping independent projects unblocked.
**Files:** `crsi_kit/loop_runner.py`, `crsi_kit/controller_store.py`, `crsi_kit/git_isolation.py`, `tests/test_worktree_and_cache.py`, `tests/test_v085_phase2_crash_consistency.py`, `tests/test_v086_hard_crash_recovery.py`.

- [x] **Phase 3.1 — Inventory Durable State Transitions & Critical Paths** `[READ-ONLY]`
  - **Tasks:** Trace all snapshot/restore/cache/ledger transitions and classify files requiring unconditional SHA-256 (evaluators, tests, configs, caches, controller state).
  - **Acceptance:** Classification documented in `docs/plans/PLAN_05_P3_STATE_TRANSITIONS_INVENTORY.md`; no runtime code modified.

- [x] **Phase 3.2 — Large-File Fingerprint Regression Fix** `[IMPLEMENTATION]`
  - **Tasks:** Enforce unconditional SHA-256 on all safety-critical files regardless of the 20 MiB threshold. Add regression test mutating content above 20 MiB with preserved size and `mtime_ns`; prove detection and cache invalidation trigger. Benchmark hashing overhead.
  - **Acceptance:** Regression test fails before fix, passes after; non-critical fast fingerprints never labeled integrity proof.

- [x] **Phase 3.3 — Fault-Injected Crash-Point Recovery** `[VERIFICATION]`
  - **Tasks:** Kill child processes at snapshot init, backup promotion, restore, ledger write, and cleanup; verify exact byte hashes after recovery and zero unrelated file deletion.
  - **Acceptance:** All crash points recover cleanly with hash verification.

- [x] **Phase 3.4 — Per-Project Cross-Process Locking** `[IMPLEMENTATION]`
  - **Tasks:** Implement deterministic per-project locks with stale-lock diagnostics so concurrent sessions on Project A serialize or fail cleanly, while Project B runs independently without contention. Keep shared global SQLite index updates atomic.
  - **Acceptance:** Multi-process tests pass for same-project conflict and cross-project independence.

---

### Plan 4 — CoALA 4x3 Memory Provenance, Corruption, and Privacy Firewall (P1)

**Goal:** Enforce canonical file vs. derived SQLite boundaries, fail loud on corruption, and lock cross-project privacy and promotion rules.
**Files:** `crsi_kit/sim_store.py`, `crsi_kit/rule_store.py`, `crsi_kit/gist_store.py`, `crsi_kit/convo_store.py`, `crsi_kit/memory_index.py`, `crsi_kit/workspace_sync.py`, `docs/COGNITIVE_MEMORY_ARCHITECTURE.md`, focused tests.

- [x] **Phase 4.1 — CoALA 4x3 Data Authority Table** `[DOCS ONLY]` `[HUMAN GATE]`
  - **Tasks:** Document exact canonical source, derived views, retention, privacy class, and promotion rules mapping all stores onto:
    - **Type:** `working` | `episodic` (runs, SIM episodes, private convos) | `semantic` (facts, ADRs, exploratory gists) | `procedural` (SIM-backed rules, verified workflows)
    - **Scope:** `project_private` | `user_profile` | `global_candidate` | `global_verified`
    - **Versioning:** Non-destructive `superseded_by` links; canonical human-readable files + rebuildable derived SQLite FTS5 index.
  - **Acceptance:** Human approves authority table and privacy boundaries.

- [x] **Phase 4.2 — Fail-Loud Conversation Journal Quarantine** `[IMPLEMENTATION]`
  - **Tasks:** Update `convo_store.py` so `load_conversations()` never silently skips malformed JSON lines or missing `turn_id` rows. Report exact line numbers and quarantine corrupt lines into a sidecar recovery artifact.
  - **Acceptance:** Corruption fixtures prove exact reporting and non-destructive preservation.

- [x] **Phase 4.3 — Adversarial Privacy & Redaction Export Fixtures** `[IMPLEMENTATION]`
  - **Tasks:** Test API keys, tokens, emails, home paths, Drive URLs, prompt text, and project identifiers across export/sync paths. Enforce opt-in exports and document redaction limits.
  - **Acceptance:** Adversarial fixtures pass; raw conversations remain strictly local by default.

- [x] **Phase 4.4 — Cross-Project Promotion Firewall & Rebuild Integrity** `[VERIFICATION]`
  - **Tasks:** Enforce that no `project_private` record enters `global_verified` without secret scrubbing, verifiable provenance, and explicit approval gate. Verify lineage links (conversation/decision/SIM/rule/gist) and prove SQLite FTS5 index rebuild leaves canonical files bit-identical.
  - **Acceptance:** Firewall and rebuild tests pass; human inspects sample sanitized export.

---

### Plan 5 — Passive Control Observer and Matched Paired Sessions (P2)

**Goal:** Observe No-CRSI Control (Arm A), FTS5-Only (Arm B), and Full CRSI (Arm C) runs without leakage or fabricated telemetry.
**Files:** new `crsi_kit/control_observer.py`, new `crsi_kit/trial_compare.py`, `crsi_kit/sim_cli_parser.py`, `crsi_kit/sim_cli.py`, `examples/real_transfer_trial/`, focused tests.

- [x] **Phase 5.1 — Observer Schema & Isolated Storage** `[IMPLEMENTATION]`
  - **Tasks:** Build append-only JSONL observer schema under isolated `$CRSI_HOME`/output dir with explicit nullable token/cost fields and zero memory-layer reads in control mode.
- [x] **Phase 5.2 — Non-Interfering Command Wrapper** `[IMPLEMENTATION]`
  - **Tasks:** Preserve exact stdout/stderr/exit code to caller; log monotonic timing, exit code, diff stats, and sanitized failure signatures (never persist raw stdout/stderr without explicit opt-in).
- [x] **Phase 5.3 — Deterministic Repeat-Error & Regression Signatures** `[IMPLEMENTATION]`
  - **Tasks:** Implement transparent error normalization and tests guarding against false duplicate matches.
- [x] **Phase 5.4 — Matched Paired Comparator** `[IMPLEMENTATION]`
  - **Tasks:** Match runs strictly by task, protocol, model/version, provider, and repository snapshot; label evidence tier (`human_trial`, `pilot_subagent`, `mechanism_test`, `independent_qa`).
- [x] **Phase 5.5 — Zero-Leakage Trap Audit** `[VERIFICATION]`
  - **Tasks:** Plant unique trap markers in every memory store; prove zero reads or output leakage in Arm A (Control) and full `CRSI_HOME` separation.

---

### Plan 6 — Claim-Indexed Compute Efficiency and Learning Metrics (P2)

**Goal:** Measure true solve-rate gains, repeated-failure reduction, and net compute cost per solved task without statistical overclaiming.
**Files:** `crsi_kit/metrics.py`, optional bounded `crsi_kit/proof_metrics.py`, `crsi_kit/control_observer.py`, `crsi_kit/trial_compare.py`, `examples/cognitive_transfer_bench/`, tests.

- [x] **Phase 6.1 — Metric Dictionary & Formula Review** `[HUMAN GATE]` `[DOCS + TEST VECTORS]`
  - **Tasks:** Define numerator, denominator, `null` rules, eligibility, and caveats for all KPIs (including **cost-per-solved-task** and **repeatability run count**). Human approves before coding.
- [x] **Phase 6.2 — Dual-Channel Cost Contract** `[IMPLEMENTATION]`
  - **Tasks:** Keep `actual_tokens` / `actual_cost_usd` (`null` if unavailable) strictly separate from `estimated_tokens`; compute `token_estimate_error` only when both exist and `actual > 0`.
- [x] **Phase 6.3 — Descriptive Learning Metrics** `[IMPLEMENTATION]`
  - **Tasks:** Compute verified solve rate, repeat-rejection avoidance, post-hoc rework rate, unreverted regression rate, and paired deltas, always displaying raw counts and denominators.
- [x] **Phase 6.4 — Conservative Statistical Summary** `[IMPLEMENTATION]`
  - **Tasks:** Implement reviewed calculations verified against hand-derived test vectors. Auto-tag small-N or single-run batches as `"descriptive / insufficient evidence"`.
- [x] **Phase 6.5 — Matched 3-Arm Benchmark Runs** `[BENCHMARK]`
  - **Tasks:** Execute pre-registered matched tasks across Arms A, B, and C (2–3 attempts per task, pinned model/snapshot); publish raw data and exclusions. Human hand-verifies at least one row.

---

### Plan 7 — Relevance-Ranked Repository Context & `/how` Map (P2)

**Goal:** Cut irrelevant file reads using deterministic repository analysis without hiding necessary files.
**Files:** new `crsi_kit/repository_context.py`, `crsi_kit/status.py` (or dedicated CLI subcommand), `crsi_kit/stack_detector.py`, labeled fixture repos, focused tests.

- [x] **Phase 7.1 — Labeled Dependency Benchmark Fixtures** `[IMPLEMENTATION]`
  - **Tasks:** Create small fixture repos covering direct targets, static imports/symbols, direct tests, config files, distractors, and dynamic/plugin dependencies with ground-truth necessary-file labels.
- [x] **Phase 7.2 — Deterministic Read-Only Context Ranker** `[IMPLEMENTATION]`
  - **Tasks:** Build `repository_context.py` (<450 lines) with bounded traversal excluding vendor/generated/quarantined directories and explainable non-arbitrary scoring rules (no change to existing `crsi-status` output yet).
- [x] **Phase 7.3 — `/how`-Style Human & Agent Suggestion Output** `[IMPLEMENTATION]`
  - **Tasks:** Emit top ranked files with deterministic reasons, estimated byte/token budget, explicit **"untraced / dynamic dependency risk"** warning, and one expand command. Advisory only; no silent file suppression.
- [x] **Phase 7.4 — Recall & Context Efficiency Benchmark** `[BENCHMARK]`
  - **Tasks:** Measure necessary-file recall (inspect false negatives first), irrelevant-file rate, bytes read, and task success vs. manual/full-tree exploration.
- [x] **Phase 7.5 — Constraint Gate Decision** `[HUMAN GATE]`
  - **Tasks:** Keep advisory-only unless held-out necessary-file recall clears human-approved threshold. (Ratified `ADVISORY-ONLY` in `docs/adr/0004-plan7-context-constraint-gate.md`.)

---

### Plan 8 — Deterministic Operations & P-Stack `/no-prose` Pruning (P3)

**Goal:** Shift repeated bookkeeping into pure Python and prune unverified prompt prose into automated checks.
**Files:** `crsi_kit/eval_cache.py`, `sim_store.py`, `metrics.py`, `plan_store.py`, `AGENTS.md`, `START_PROMPT.md`, `.agents/rules/crsi-sim.md`, tests.

- [x] **Phase 8.1 — Telemetry-Backed Friction Inventory** `[READ-ONLY]`
  - **Tasks:** Use Plan 5–6 observer logs to list actual repeated manual/agent operations; reject unmeasured optimization ideas. (Published in `docs/plans/PLAN_05_P8_1_FRICTION_INVENTORY.md`.)
- [x] **Phase 8.2 — Extract Pure Deterministic Operations** `[IMPLEMENTATION]`
  - **Tasks:** Extract one high-value pure function per sub-run (duplicate-rejection check, cache key/invalidation, rule promotion eligibility, plan validation) with compatibility wrappers. (Completed in `SIM-0167`: `eval_cache.py`, `plan_store.py`, `sim_store.py`, `tests/test_plan8_pure_deterministic_ops.py`.)
- [x] **Phase 8.3 — Canonical Serialization & Stable Ordering** `[IMPLEMENTATION]`
  - **Tasks:** Enforce documented sort keys, canonical JSON, and consistent `null`/error contracts with golden tests on public interfaces. (Completed in `SIM-0168`: `eval_cache.py`, `plan_store.py`, `metrics.py`, `tests/test_plan8_canonical_serialization.py`.)
- [x] **Phase 8.4 — Efficiency Verification** `[VERIFICATION]`
  - **Tasks:** Compare before/after runtime, tool calls, and assertions; retain only changes that preserve quality and improve speed/reliability. (Completed in `SIM-0170`: 0 production edits, all Phase 8.2–8.3 changes retained; report in `docs/plans/PLAN_05_P8_4_EFFICIENCY_VERIFICATION.md`, tests in `tests/test_plan8_efficiency_verification.py`.)
- [x] **Phase 8.5 — P-Stack `/no-prose` Audit of Agent Instructions** `[VERIFICATION]` `[HUMAN GATE]`
  - **Tasks:** Audit `AGENTS.md`, `START_PROMPT.md`, and `.agents/rules/crsi-sim.md`. Convert every enforceable rule into deterministic Python checks/tests; run a small blinded ablation to remove remaining prose that burns tokens without improving outcomes. (Completed in `SIM-0171`, Option A approved: `tests/test_plan8_no_prose_audit.py`, `docs/plans/PLAN_05_P8_5_NO_PROSE_AUDIT.md`, pruned `AGENTS.md` + `.agents/rules/crsi-sim.md` by `-1,277` B / `-29.6%` auto-injected bytes, `0` production code edits, `evaluate_harness` 6/6 preserved.)

---

### Plan 9 — Responsibility-Driven Core Decomposition (P3)

**Goal:** Reduce coupling in high-risk monoliths along durable LCOS subsystem boundaries with zero behavioral drift.
**Files:** `crsi_kit/loop_runner.py` (first target), later `memory_index.py` only if measured coupling demands it; compatibility re-exports preserved.

- [x] **Phase 9.1 — Public Contract Characterization** `[READ-ONLY / TESTS]`
  - **Tasks:** Lock characterization tests covering CLI commands, gates, timeouts, evaluator parsing, restore order, events, and ledger writes before moving code. (Completed in `SIM-0172`: read-only `/how` trace of `loop_runner.py` + `tests/test_plan9_loop_runner_contract.py`, `0` production edits, 5/5 full self-eval `score=1.000`.)
- [x] **Phase 9.2 — Extract `evaluator_contract.py`** `[IMPLEMENTATION]`
  - **Tasks:** Move Plan 1 parser/validator cleanly; preserve public imports. (Completed in `SIM-0173`: canonical `crsi_kit/evaluator_contract.py` at 441 lines with `is_eval_timeout` + `__all__`, 22-line compatibility shim in `crsi_kit/eval_contract.py`, updated imports in `crsi_kit/loop_runner.py` with 100% preserved re-exports, and `tests/test_plan9_evaluator_contract_extract.py`; 5/5 full self-eval `score=1.000`.)
- [x] **Phase 9.3 — Extract `recovery_manager.py`** `[IMPLEMENTATION]`
  - **Tasks:** Move snapshot/restore/lock responsibility after verifying crash tests remain green. (Completed in `SIM-0174`: canonical `crsi_kit/recovery_manager.py` at 443 lines with snapshot state, staging/backup/restore, cleanup, recovery summary, and lock-guarded `abort_snapshot` + explicit `__all__`; updated `crsi_kit/loop_runner.py` to 2,124 lines (`-367` lines) with 100% identity-preserving re-exports and `copy_file_fn` monkeypatch forwarding; locked in `tests/test_plan9_recovery_manager_extract.py`; 5/5 full self-eval `score=1.000`.)
- [x] **Phase 9.4 — Extract Gate / Persistence Boundary** `[IMPLEMENTATION]`
  - **Tasks:** Separate verdict evaluation from ledger/event persistence; confirm identical outputs on fixtures. (Completed in `SIM-0175`: canonical `crsi_kit/gate_persistence.py` at 436 lines separating pure `GateVerdict`/tamper/notes evaluation from `DecisionContext`-driven SIM ledger/event/global-lesson/sync persistence + explicit `__all__`; updated `crsi_kit/loop_runner.py` to 1,876 lines (`-248` lines) with 100% identity-preserving re-exports and callable hook forwarding; locked in `tests/test_plan9_gate_persistence_extract.py`; 5/5 full self-eval `score=1.000`.)
- [x] **Phase 9.5 — Measured Next-Module Review** `[HUMAN GATE]`
  - **Tasks:** Decide whether to extract `memory_facade.py` from `memory_index.py` based on defect/change frequency, not byte size alone. (Completed — Option A approved: close Plan 9 without extracting `memory_facade.py` based on measured stability — `0` commits and `0` SIM Accepted/Rejected entries since Plan 0 baseline `6d9c898`, `6` commits and `5A/2R` all-time, clean 3-module fan-out, `2,058` lines at cap; advance to Plan 10 Phase 10.1. Deferred cleanup note: if Plan 12 Phase 12.2 `memory_facade.py` unlocks after Plan 11.6 `GO`, promote/clean up the 4 private `memory_index.py` helper imports in `status.py`/`risk_advisor.py` — `_clean_origin_label`, `_normalize_rule_record`, `_python_bm25_search`, `_python_bm25_search_rules`.)

---

### Plan 10 — OOD Transfer, Cross-Project Isolation, and Blind Human Audit (P3)

**Goal:** Test whether memory genuinely transfers to unfamiliar repos, abstains on exceptions, blocks cross-project leaks, and improves human-judged quality.
**Files:** `examples/cognitive_transfer_bench/`, held-out cross-repo fixtures, `crsi_kit/metrics.py` / proof module, protocol docs.

- [x] **Phase 10.1 — Pre-Register Held-Out Transfer Suite** `[HUMAN GATE]` (Completed: ratified `docs/plans/PLAN_10_OOD_TRANSFER_PROTOCOL.md` v1.0 — 10 held-out tasks `XFER-01..04`/`OOD-05..06`/`EXC-01..04` with explicit `SRC-*` vs. baseline-spec attribution, 5-state rule lifecycle including `irrelevant` + 3 adversarial Project A -> B firewall tests for Phase 10.3, Plan 6-aligned anti-survivorship `timed_out` = `verified_passed=False` + `timeout_count`, fixed seed `20261213`, strict `null` telemetry, and honest evidence-tier tagging.)
- [x] **Phase 10.2 — OOD Transfer Evaluation** `[BENCHMARK]` (Completed: `plan10_ood_transfer_v1` 10 held-out tasks × `K=2` × 3 arms = 60 runs, fixed seed `20261213`, 26-entry distractor-hardened ledger, 0 Arm A leaks / 0 host `~/.crsi/` writes, `evidence_tier="mechanism_test"` with `inferential_stats_suppressed=True` & strict `null` telemetry; Arm A: 0/12 pos, 0/8 exc, 0/8 FAR, 0/20 overall; Arm B FTS5: 8/12 (66.7%) pos, 0/8 (0.0%) exc, 6/8 (75.0%) FAR, 8/20 (40.0%) overall, R@3=7/10 (70.0%)/MRR=0.6167; Arm C Full CRSI: 12/12 (100.0%) pos, 8/8 (100.0%) exc, 0/8 (0.0%) FAR, 20/20 (100.0%) overall, R@3=10/10 (100.0%)/MRR=1.0000, exception surfacing 4/4 (100.0%), 0 timeouts / 0 exclusions.)
- [x] **Phase 10.3 — Exceptions, Abstention & Cross-Project Firewall Test** `[VERIFICATION]` (Completed: `LC-01..LC-05` 5/5 passing across SQLite FTS5 & Python BM25 + `build_status`, `FW-01..FW-03` 3/3 passing with strictly `canary_leaks = 0` and `0` host `~/.crsi/` writes; fixed two real cross-project leaks uncovered during verification: `convo_store.query_conversations` project filter for `FW-01` and `status.build_status` `allow_unverified` filter on `relevant_memories` for `FW-02`; published `tests/test_plan10_lifecycle_and_firewall.py` and `examples/cognitive_transfer_bench/plan10_results/PLAN10_P10_3_FIREWALL_VERIFICATION.md`.)
- [ ] **Phase 10.4 — Blind Human Audit Rubric** (score correctness, evidence use, maintainability, causal explanation before unblinding arms; preserve "not assessable") `[HUMAN GATE]` _(Rubric `docs/plans/PLAN_10_BLIND_AUDIT_RUBRIC.md`, packet tooling `plan10_blind_audit.py`, and tests committed in `fbf0a3e`; blind human scoring still pending and carried into Plan `11.6` Go/No-Go.)_
- [x] **Phase 10.5 — Independent Replication** `[BENCHMARK]` (Completed: frozen 8-task nested monorepo suite `plan10_p105_independent_replication_v1` × `K=2` × 3 arms = 48 runs, fixed seed `20261214`, 56-entry scaled ledger [6 SRC + 50 distractors], 3-way zero-overlap verified, 0 Arm A leaks / 0 host `~/.crsi/` writes, `evidence_tier="mechanism_test"` with `inferential_stats_suppressed=True` & strict `null` telemetry; Arm A: 0/16 (0.0%); Arm B FTS5: 6/8 (75.0%) pos, 0/6 (0.0%) exc, 0/2 (0.0%) novel, 0/6 FAR, 6/16 (37.5%) overall, R@3=4/7 (57.1%)/MRR=0.5643; Arm C Full CRSI: 8/8 (100.0%) pos, 4/6 (66.7%) exc, 2/6 (33.3%) FAR [verbatim attenuation: `REP-EXC-02` exception-surfacing miss under terse NDJSON query, caught by fail-closed rollback -> 0/16 unreverted regressions], 0/2 (0.0%) novel out-of-scope zero-lift tie [`REP-NOVEL-01`], 12/16 (75.0%) overall, R@3=7/7 (100.0%)/MRR=1.0000, exception surfacing 2/3 (66.7%), 0 timeouts / 0 exclusions; published in `examples/cognitive_transfer_bench/plan10_results/PLAN10_P10_5_INDEPENDENT_REPLICATION.md`.)

---

### Plan 11 — Proof UI, Human Approval Queue, CI, and Go/No-Go Gate (P3)

**Goal:** Deliver an auditable local UI with human-in-the-loop approvals, user data ownership controls, verified CI/licenses, and an honest paired human trial.
**Files:** `crsi_kit/ui_dashboard.py`, `crsi_kit/ui_server.py`, `crsi_kit/ui_assets/`, `examples/real_transfer_trial/`, `.github/workflows/ci.yml`, `pyproject.toml`, `README.md`.

- [x] **Phase 11.1 — Auditable Scorecard Export First** (CSV/JSON/Markdown with raw counts, `null`s, evidence tier, and source links before UI charts) `[IMPLEMENTATION]` (Completed in `SIM-0183`: canonical `crsi_kit/scorecard_export.py` at 447 lines exposing `build_auditable_scorecard(...)` + JSON/CSV/Markdown exporters and `write_scorecard_bundle`, wired to `crsi-sim scorecard` in `sim_cli_parser.py`/`sim_cli.py`, locked in `tests/test_plan11_scorecard_export.py` with raw `numerator/denominator`, strict `null`/`not_assessable` telemetry, fail-closed anti-laundering `--evidence-tier`, anti-survivorship per-arm `timeout_count` + `exclusions`, LF byte-identical cross-platform determinism, and sanitized relative source artifact links; 5/5 full self-eval `score=1.000`.)
- [x] **Phase 11.2 — Proof UI + Human Approval Queue + Data Ownership** (render only validated report metrics; add `global_candidate -> global_verified` approve/reject queue and one-click inspect/export/supersede/delete memory controls) `[IMPLEMENTATION]` _(Completed across `11.2a` [`SIM-0185`: `crsi_kit/ui_proof.py` + `ui_server.py`/`ui_dashboard.py` wiring + `tests/test_plan11_proof_ui_api.py`] and `11.2b` [`SIM-0186`: 100% offline zero-CDN `crsi_kit/ui_assets/proof_ui.js` (<450 lines), `Proof & Governance` tab in `crsi_kit/ui_assets/index.html`, and `tests/test_plan11_proof_ui_frontend.py`]; 5/5 full self-eval `score=1.000`.)_
- [x] **Phase 11.3 — Localhost Security & Accessibility Audit** (verify strict `127.0.0.1` bind, per-session token, Host/Origin/Fetch-Metadata CSRF checks, keyboard/contrast/offline behavior) `[VERIFICATION]` _(Completed: audited all `crsi-ui` & Phase 11.2a/11.2b Proof endpoints and frontend assets; backend security passed with 0 edits; fixed 4 concrete WCAG 2.1 AA contrast & ARIA/keyboard defects in `crsi_kit/ui_assets/index.html` and `crsi_kit/ui_assets/proof_ui.js` [all solid & alpha-composited pill pairs >= 5.14:1]; locked in `tests/test_plan11_security_and_a11y_audit.py` and `docs/plans/PLAN_05_P11_3_SECURITY_A11Y_AUDIT.md`.)_
- [~] **Phase 11.4 — Real Counterbalanced Paired Human Trial** (human-run only; matched tasks, isolated homes, honest win/tie/loss reporting) `[HUMAN GATE]` _(Partial checkpoint: scaffold + `29/29` isolation audit in `SIM-0188`/`5c285f0`; `2/8` genuine human sessions logged on `T02` [`arm_a_control`: `1.000`, `83.0s`, `1` cmd, `0` reg vs. `arm_c_full_crsi`: `1.000`, `121.0s`, `5` cmds, `0` reg -> honest **Tie**, `+38.0s` CRSI overhead, `0/0` interventions, `null` tokens/USD, `descriptive / insufficient evidence`]; `T03`/`T06`/`T12` explicitly deferred by human decision and carried as an open caveat into Plan `11.6` Go/No-Go — zero runs simulated or fabricated.)_
- [x] **Phase 11.5 — CI, License & Supply-Chain Audit** (verify actual passing Windows/Linux Python 3.11–3.13 runs, least-privilege workflow permissions, and permissive third-party dependency licenses) `[VERIFICATION]` _(Completed: hardened `.github/workflows/ci.yml` with `permissions: contents: read`, dereferenced 40-char commit-SHA action pins, and job `timeout-minutes`; updated `_crsi_build.py` to bundle `LICENSE` with valid PEP 427 `RECORD` SHA-256 digests in standard + editable wheels; verified 100% stdlib AST purity and permissive licenses across all optional `[ml]` / CI deps; locked in `tests/test_plan11_ci_license_supply_chain_audit.py` and `docs/plans/PLAN_05_P11_5_CI_LICENSE_AUDIT.md`; remote CI verified `8/8` green in Phase `11.5b`.)_
- [x] **Phase 11.5b — Pre-Push Ruff Lint Cleanup & Remote CI Verification** `[VERIFICATION]` _(Completed `2026-12-20`: resolved 151 `ruff` errors [`SIM-0199`], fixed Linux `bwrap` + `plan10_independent_replication` `CRSI_HOME` [`SIM-0200`], fixed `plan10_ood_benchmark` `CRSI_HOME` [`SIM-0201`], fixed Python 3.11 PEP 701 f-string [`SIM-0202`], added static PEP 701 guard + `RULE-0005`/`RULE-0006` [`SIM-0203`], and trimmed `AGENTS.md` Learned Rules under the Plan 8 byte budget [`SIM-0204`]. Remote GitHub Actions run `50567972536` on `38e09c8`: **`8/8` green** — Ubuntu/Windows × Python `3.11`/`3.12`/`3.13`, `Lint (ruff) & Coverage`, and `Optional ML`.)_
- [ ] **Phase 11.6 — Horizon-1 Go/No-Go Release Decision** `[HUMAN GATE]` (Explicit human approval required before version bump, Git tag, or unlocking Plan 12).

---

## 5. Horizon 2 — LCOS Control-Plane Evolution (Plan 12 — LOCKED UNTIL PLAN 11 GO)

> **HARD LOCK:** Do NOT start any Plan 12 phase unless `docs/plans/ACTIVE_PLAN.json` explicitly records Plan 11.6 `GO` approval.

- [ ] **Phase 12.1 — Central Project Registry & Per-Project Policy Engine** (elevate `controller_store.py` + `workspace_sync.py` into clean workspace registration, tool/permission ACLs, and cross-project subscriptions).
- [ ] **Phase 12.2 — Agent-Agnostic Local MCP + CLI Hub** (expose stable `memory_facade`, `repository_context`, and `evaluator_contract` over lightweight local stdio MCP so Antigravity, Cursor, Claude Code, Codex, or local runners share one cognitive core).
- [ ] **Phase 12.3 — Optional Offline Local Model Adapter (`Ollama` / `llama.cpp`)** (thin OpenAI-compatible HTTP client supporting `OLLAMA_NO_CLOUD=1` and CPU-first GGUF for offline batch memory consolidation; external cloud APIs strictly opt-in per project).
- [ ] **Phase 12.4 — Evidence-Gated Hybrid Vector Search (`sqlite-vec` + `fastembed` + RRF)** (add ONLY if Plan 6/10 benchmarks show measurable paraphrased-query recall gaps FTS5 cannot close; keep zero-ML FTS5 default for low-RAM machines).
- [ ] **Phase 12.5 — Repository Cleanup & Scope Separation** (extract frozen `experiments/latent_bridge/`, `non_coder_pack/`, and `workflows/` into companion repos; trim multi-MB PNGs).

---

## 6. Determinism Rules (Apply to Every Phase)

1. Sort unordered candidates/rows with a documented stable key.
2. Inject clocks and RNGs in tests; record seeds whenever randomness is used.
3. Persist `null` / `"not_collected"` for missing measurements—never substitute `0` or `"pass"`.
4. Separate deterministic facts, model rationale, and human judgment in every schema.
5. Version all serialized schemas and maintain backward-read compatibility or tested migrations.
6. No network calls in core retrieval/evaluation unless explicitly opted in.
7. Every cache must declare its key inputs, invalidate on relevant mutations, and match uncached results.
8. Measure baseline before optimizing; compare identical tasks, environment, and assertions after.
9. Fail loudly with actionable diagnostics; no broad `except Exception` hiding corruption.
10. Never label estimated, inferred, or self-reported numbers as `"measured"`.

---

## 7. Human-Visible KPI Dictionary

| KPI | Definition | Source | Caveat |
| --- | --- | --- | --- |
| Verified solve rate | Tasks passing fixed independent evaluator / eligible tasks | Evaluator JSON + manifest | Evaluator may be incomplete |
| Repeat-rejection rate | Repeated rejected approaches / reuse opportunities | Paired logs + SIM IDs | Needs explicit duplicate rule |
| False-application rate | Inapplicable rule applied / inapplicable cases | Held-out exception suite | Depends on labeled scope |
| Necessary-file recall | Necessary files suggested or read / labeled necessary files | Labeled fixture + trace | Inspect false negatives first |
| Irrelevant-file rate | Irrelevant files read / total files read | Instrumented file trace | File count != token count |
| Actual token & USD cost | Provider-reported tokens & cost (else `null` + separate estimate) | Provider/harness telemetry | Cannot see hidden IDE traffic |
| Cost per solved task | Total measured cost / verified solved tasks | Paired benchmark logs | Compare pinned models only |
| Token estimate error | `abs(actual - estimate) / actual` where both exist & `actual > 0` | Matched telemetry | Never compute if `actual` is `null`/0 |
| Wall time | Start-to-finish monotonic elapsed seconds | Observer clock | Machine/network variance |
| Rework rate | Follow-up fixes caused by accepted change / accepted changes | Linked events + human tag | Partial manual attribution |
| Recovery integrity | Exact target bytes restored / injected fault cases | SHA-256 crash tests | Bounded to tested fault modes |
| Human audit agreement | Blinded reviewer score distribution & agreement | Blind rubric records | Rubric is structured judgment |

---

## 8. Human 10-Minute Review Card (Run After Every Phase)

1. Confirm changed files match the approved phase plan (<=3 production files).
2. Read the diff personally for any evaluator, memory, security, permission, or migration edit.
3. Run the phase's focused test and verify it fails nonzero when deliberately broken in a disposable fixture.
4. Check exported JSON/CSV/UI output: confirm unmeasured fields stay `null`, never `0`.
5. Verify the Agent Phase Completion Report has exact commands, real exit codes, SIM ID, and commit SHA before approving the next phase.