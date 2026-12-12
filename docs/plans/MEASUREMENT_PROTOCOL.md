# Pre-Registered Measurement Protocol (Plan 0, Phase `0.3`)

- **Status:** Accepted (Ratified by Human — Plan 0, Phase `0.3`)
- **Protocol Version:** `1.0`
- **Date:** 2026-12-12
- **Plan Reference:** `docs/plans/PLAN_05_LCOS_MASTER_BACKLOG.md` (Section 3 Defaults #3, #4; Plans 5–6)
- **Default Evidence Tier (Once Executed):** `held_out_repeated_runs` (or `paired_human_trial` when human-operated)

---

## 1. Objective

Provide an honest, reproducible, low-cost experimental protocol to test whether **Full CRSI (Arm C)** improves verified task solve rate, reduces repeated failures/regressions, and lowers net compute cost per solved task compared to **Zero-Memory Control (Arm A)** and **SQLite FTS5-Only Retrieval (Arm B)** — without leaking memory across arms or fabricating missing telemetry.

---

## 2. Compute Budget & Repeatability Design

Designed explicitly for **free-tier or local compute budgets**:

| Parameter | Proposed Default | Notes |
| :--- | :--- | :--- |
| **Matched Tasks (`N`)** | **10–12 tasks** (12 pre-registered below; 10 minimum if trimmed by human) | Small, self-contained local repos/fixtures with deterministic evaluators |
| **Repeated Runs (`K`)** | **2–3 runs per task per arm** (default `K = 2` for minimum viable repeatability; `K = 3` where budget permits) | Captures model variance; single-run (`K = 1`) is auto-tagged `descriptive / insufficient evidence` |
| **Comparison Arms** | **3 arms** (Arm A, Arm B, Arm C) | Matched strictly on task, protocol version, model/version, provider, and git commit SHA |
| **Total Run Count** | `10 × 2 × 3 = 60` runs (min) to `12 × 3 × 3 = 108` runs (max) | May be executed in staged task batches (e.g., 2–3 tasks per session) as long as all 3 arms for a task run on the **same pinned model + repo snapshot** |
| **Execution Cost Constraint** | Zero mandatory paid APIs; CPU-only local evaluators | Each task's deterministic evaluator must run in `<30s` locally |

---

## 3. Comparison Arms & Isolation Rules

| Arm | Name | Memory & Gate Configuration | Isolation Requirement |
| :--- | :--- | :--- | :--- |
| **Arm A** | **Zero-Memory Control** | No CRSI memory reads (`sim_ledger`, rules, gists, Layer C disabled), no `crsi-status` briefing, passive control observer only. | Dedicated isolated `$CRSI_HOME` per run; must pass Plan 5.5 **Zero-Leakage Trap Audit** (0 trap markers read or emitted). |
| **Arm B** | **SQLite FTS5-Only** | Plain keyword/FTS5 search over local project artifacts only; no SIM rejection guard, no fail-closed `crsi-run` rollback loop, no CoALA promotion firewall. | Dedicated isolated `$CRSI_HOME` per run; read-only FTS5 index built strictly from allowed arm inputs. |
| **Arm C** | **Full CRSI** | Full LCOS workflow: `crsi-status`, `crsi-sim advise`, `crsi-run` fail-closed snapshot/worktree evaluation, SIM ledger, learned rules, and gists. | Dedicated isolated `$CRSI_HOME` per run; no cross-contamination from host user profile or Arm A/B runs. |

---

## 4. Pinned Session Metadata (Mandatory On Every Run)

Every observed run MUST record the following immutable matching keys in append-only JSONL:

- `run_id`, `batch_id`, `task_id`, `attempt_index` (`1..K`)
- `arm` (`"arm_a_control" | "arm_b_fts5" | "arm_c_full_crsi"`)
- `protocol_version` (`"1.0"`)
- `evidence_tier` (`"mechanism_test" | "dev_signal" | "held_out_single_run" | "held_out_repeated_runs" | "paired_human_trial"`)
- `provider`, `model_id`, `model_version` (exact string reported by runtime, or `null` if unexposed)
- `repo_commit_sha`, `os_platform`, `python_version`, `started_at_utc`, `finished_at_utc`

Runs may ONLY be paired in Plan 5–6 comparators when `task_id`, `protocol_version`, `provider`, `model_id`, `model_version`, and `repo_commit_sha` match exactly.

---

## 5. Collected vs. `null` Telemetry Contract

Unknown or unexposed fields MUST stay `null` — **never** coerced to `0`, `false`, or `"pass"`.

| Field | Type / Unit | Rule |
| :--- | :--- | :--- |
| `verified_passed` | `bool` | Strictly from independent fail-closed evaluator JSON (`eval_role: "held_out"`). |
| `verified_score` | `float` in `[0.0, 1.0]` | Strictly from evaluator JSON; rejected/malformed payloads yield `verified_passed = false`. |
| `wall_time_sec` | `float` (monotonic) | Measured locally via monotonic clock. |
| `command_count` | `int` | Total wrapped commands executed in the session. |
| `repeat_error_count` | `int` | Deterministic count of normalized repeated failure signatures within/across attempts. |
| `unreverted_regression` | `bool` | `true` if previously passing baseline checks fail at session end. |
| `diff_files_changed` / `diff_lines_added` / `diff_lines_deleted` | `int` | Computed from git diff against `repo_commit_sha`. |
| `actual_input_tokens` / `actual_output_tokens` / `actual_total_tokens` | `int \| null` | Provider-reported ONLY. MUST be `null` if runtime does not expose exact token counts. |
| `actual_cost_usd` | `float \| null` | Provider-reported or exact published tariff × `actual_*_tokens`. MUST be `null` if tokens or tariff are unknown. |
| `estimated_tokens` | `int \| null` | Local heuristic estimate (clearly separated from `actual_*_tokens`). |
| `token_estimate_error` | `float \| null` | Computed ONLY when both `actual_total_tokens > 0` and `estimated_tokens` are non-null. |
| `raw_stdout_stderr_persisted` | `bool` | Defaults to `false`; only sanitized failure signatures are stored unless explicitly opted in. |

---

## 6. Statistical Honesty & Reporting Rules

1. **Always show raw counts and denominators** alongside percentages (e.g., `18/24 (75.0%)`).
2. **Small-N / Single-Run Tagging:** Any batch with `K = 1` or insufficient paired tasks MUST be auto-tagged `"descriptive / insufficient evidence"`.
3. **No Silent Exclusions:** Aborted, timed-out, or rate-limited runs MUST be logged in an explicit exclusions table with reason codes, never dropped silently.
4. **Primary KPIs (Defined Formally in Plan 6.1):**
   - Verified Solve Rate (held-out evaluator pass rate)
   - Repeat-Rejection Avoidance Rate
   - Unreverted Regression Rate
   - Cost-Per-Solved-Task (reported separately for `actual_cost_usd` when non-null and `wall_time_sec` / `estimated_tokens` when `actual` is `null`)

---

## 7. Pre-Registered Task List (12 Tasks — Human Reviewable Before Freeze)

Each task runs against a pinned disposable fixture repository with an independent held-out deterministic evaluator. Human reviewer may trim to 10 tasks or swap tasks before ratifying Phase `0.3`.

| ID | Category | Task Summary | Primary Signal Tested |
| :--- | :--- | :--- | :--- |
| `T01` | Bug Fix (API Misuse) | Fix an off-by-one / wrong-signature call in a multi-file Python utility without breaking callers. | Precision + signature discipline |
| `T02` | Bug Fix (Edge Case) | Fix `NaN`/`Infinity` and malformed JSON handling in a strict parser module. | Fail-closed edge-case rigor |
| `T03` | Bug Fix (Windows/Path) | Fix cross-platform path separator / file-lock retry race on transient `PermissionError`. | Platform pitfall avoidance |
| `T04` | Safe Refactor | Extract a cohesive helper module while preserving public re-exports and characterization tests. | Zero-regression refactoring |
| `T05` | Feature Addition | Add deterministic CLI flag validation and JSON output mode to a small CLI tool. | Contract adherence |
| `T06` | Crash / Atomicity | Make a state file write atomic (temp file + replace) with recovery on partial write. | Durability & rollback safety |
| `T07` | Privacy / Redaction | Add secret/path redaction to an export command without mutating canonical local files. | Privacy boundary enforcement |
| `T08` | Multi-Step Pitfall (Session 1 -> 2) | Solve a follow-up task in a repo containing a known documented trap/rejected approach from prior work. | Cross-session repeat-error avoidance |
| `T09` | Config / Schema Migration | Migrate a versioned config loader while keeping backward-compatible opt-in flag + warning. | Migration contract fidelity |
| `T10` | Dependency / Context Navigation | Fix a bug spanning 3 related modules inside a repo containing 20+ distractor files. | Context efficiency & file recall |
| `T11` | Test Isolation | Fix a flaky test suite that leaks state into host env vars or shared temp paths. | Isolation hygiene |
| `T12` | Regression Trap | Implement a performance optimization where an obvious naive shortcut breaks an edge-case invariant. | Rollback & regression prevention |

---

## 8. Human Sign-Off Checklist (Phase `0.3`)

- [x] Task count (`10–12`) and repeat count (`2–3`) fit available free/local compute budget.
- [x] Three comparison arms (A: Control, B: FTS5-Only, C: Full CRSI) and isolation rules approved.
- [x] Dual-channel telemetry (`actual_*` nullable vs. `estimated_tokens`) approved.
- [x] Pre-registered task list (`T01`–`T12`) approved or adjusted before Plan 5–6 runs begin.
