# Plan 05A — Passive No-CRSI Control Telemetry Observer & Paired Trial Comparator (`v0.9.3`)

> **Why This Plan Comes First:** You cannot scientifically compare "With CRSI" vs. "Without CRSI" by hand — manual stopwatches and human opinions alone cannot prove measurable improvement. This plan builds a **zero-leakage Passive Control Observer** (`crsi-sim observe`) that automatically records logs, error alerts, execution timing (`ms`), diffs, repeat mistakes, and regressions during a **No-CRSI** session *without* injecting any CRSI memory (Layers A, B, or C), rules, or advice into the control agent.
> **Baseline Entering Phase 1 (`v0.9.2.1`):** Layer A (`crsi_rules.jsonl`), Layer B (`gists.jsonl`), and Layer C (`conversations.jsonl` + `CONVERSATION_LOG.md` + `crsi-ui` Conversation Journal tab) are shipped and green (`5/5` gate). Next-week resume starts directly at **Phase 1.1** below via `crsi-status --query "control observer" --context-budget 800`.
> **Hard Invariants:** 100% zero-dependency Python 3.11+ stdlib; every new module in `crsi_kit/` `<= 500` lines; legacy modules cannot grow (`eval_suite/eval.py` ratchet); every phase routed through `crsi-run` with `5/5` gate (`score=1.000`, `0` blocking failures) and `0` cheating.

---

## Agent Checkable Rules (Read Before Any Phase)

1. **Pre-Build 5W1H Alignment:** Before editing files, run `crsi-sim advise` and confirm **What, Why, Who, Where, When, How, and Done Criteria**.
2. **Isolation & Gate:** Route every change through `crsi-run snapshot` (1–2 existing files) or `crsi-run worktree start --reuse-verified-head` (3+ or new files). Never hide `Rejected` runs or modify existing protected test files without `--allow-eval-change`.
3. **Zero-Leakage Guarantee:** Passive Control Observer (`crsi-sim observe`) MUST NEVER read `sim_ledger.json`, `crsi_rules.jsonl`, `gists.jsonl`, `conversations.jsonl`, or `CONVERSATION_LOG.md`, and MUST NEVER print hints, rules, or risk advice to stdout/stderr during a control session.
4. **Update Checkboxes With Proof:** Tick `[x]` ONLY after `crsi-run` accepts (`5/5`, `score=1.000`), recording exact `SIM-XXXX` ID and commit SHA inline. Advance `docs/plans/ACTIVE_PLAN.json` after each phase.

---

## Phase 1 — Passive Control Session Schema & Append-Only Observer Store

**Goal:** Define a clean, privacy-sanitized, append-only telemetry schema (`crsi_kit/control_observer.py`, `<= 450` lines) that records No-CRSI control sessions outside the tracked project tree (`$CRSI_HOME/.crsi/control_sessions/` or explicit `--out-dir`).

### Checklist
- [ ] **1.1 Define Observer Session & Event Schema (`crsi_kit/control_observer.py`, `<= 450` lines):**
  - Session metadata: `session_id`, `task_id`, `arm` (`control_no_crsi` | `treatment_crsi`), `model`, `started_at`, `ended_at`, `wall_clock_ms`, `git_start_sha`, `git_end_sha`, `observer_only: true`, `input_tokens` (nullable `None`, never silent `0`), `output_tokens` (nullable), `estimated_cost_usd` (nullable).
  - Event records: `event_id`, `timestamp`, `kind` (`cmd` | `test` | `alert` | `edit_checkpoint` | `manual_note`), `command`, `exit_code`, `duration_ms`, `failure_signatures` (sanitized via `sanitize_text`), `files_touched`, `lines_added`, `lines_removed`.
- [ ] **1.2 Enforce Strict Zero-Leakage & Privacy Sanitization:** Ensure all paths/emails/secrets pass through `sanitize_text()`, atomic writes use Windows-safe locking/retry (`RULE-0001`), and zero CRSI memory files (`sim_ledger.json`, `crsi_rules.jsonl`, `gists.jsonl`, `conversations.jsonl`, `CONVERSATION_LOG.md`) are opened or surfaced.
- [ ] **1.3 Unit Tests (`tests/test_v093_control_observer.py`):** Test session lifecycle, nullable token/cost preservation, privacy redaction, and zero-leakage assertions. Pass `5/5` CRSI gate.

**Exit Criteria:** `crsi_kit/control_observer.py` (`<= 450` lines) passes `5/5` CRSI gate with `0` blocking failures and verified zero memory leakage.

---

## Phase 2 — Timed Command Wrapper, Auto-Diff & Error-Alert Capture CLI

**Goal:** Wire `crsi-sim observe start | run | note | stop | status | export` so a human or agent can wrap any No-CRSI command/test run with 1-line automatic ms-precision logging and repeat-error detection.

### Checklist
- [ ] **2.1 Add `crsi-sim observe` Subcommands (modular parser/handler, staying under legacy module line caps):**
  - `crsi-sim observe start --task-id <ID> --model "<model>" [--arm control_no_crsi]`
  - `crsi-sim observe run -- <cmd ...>` (runs command transparently, preserves exact stdout/stderr/exit code, records `duration_ms`, `exit_code`, normalized error/alert signatures, and git diff stat delta).
  - `crsi-sim observe note --stress <1-5> --summary "<human observation>"` (records structured human stress/observations alongside hard telemetry).
  - `crsi-sim observe stop` (finalizes `wall_clock_ms`, computes `repeat_error_count`, `regression_count`, `final_exit_code`, and prints a neutral summary only *after* stop).
  - `crsi-sim observe export --csv / --json / --md` (flat analyst-grade export).
- [ ] **2.2 Repeat-Error & Regression Detector:** Deterministically detect repeated normalized `failure_signatures` across `observe run` invocations and post-pass test regressions (exit `0` -> non-`0`).
- [ ] **2.3 CLI & Integration Tests (`tests/test_v093_observe_cli.py`):** Verify transparent exit-code passthrough, ms timing accuracy, repeat-error detection, and `0` hints/memory leaked during active `observe run`. Pass `5/5` CRSI gate.

**Exit Criteria:** Running a No-CRSI task through `crsi-sim observe start/run/stop` captures 100% of timing, exit codes, diffs, alerts, and repeat errors automatically with `0` manual stopwatch work.

---

## Phase 3 — Paired Treatment vs. Control Comparator (`crsi_kit/trial_compare.py`)

**Goal:** Automatically compare a **Treatment (`sim_ledger.json` or `treatment_crsi` session)** against a **Control (`control_no_crsi` observer session)** on matched tasks and output honest side-by-side deltas.

### Checklist
- [ ] **3.1 Implement `crsi_kit/trial_compare.py` (`<= 450` lines):**
  - Load paired Treatment + Control records by `task_id` (or explicit session IDs).
  - Compute exact paired deltas: `delta_wall_clock_ms`, `delta_val_ms`, `delta_attempts`, `delta_repeat_errors`, `delta_regressions`, `delta_solved`, `delta_human_stress`, and nullable `delta_tokens` / `delta_cost_usd` (`"not collected"` when absent).
  - Export flat paired CSV + compact Markdown scorecard (`crsi-sim compare --treatment <path/id> --control <path/id> [--csv] [--md] [--json]`).
- [ ] **3.2 Unit Tests (`tests/test_v093_trial_compare.py`):** Cover wins, ties, losses, nullable telemetry, and CSV/Markdown escaping. Pass `5/5` CRSI gate.

**Exit Criteria:** `crsi-sim compare` produces a single truthful side-by-side Treatment vs. Control table & CSV ready for `RESULTS.md` and `crsi-ui`.

---

## Phase 4 — Adversarial Zero-Leakage Audit, CI Parity & `v0.9.3` Release Gate

**Goal:** Prove the Passive Control Observer cannot cheat or leak CRSI memory, verify full CI parity (`ruff`, `unittest`, `harness_eval`, `eval_suite/eval.py`), and advance to **Plan 05B**.

### Checklist
- [ ] **4.1 Adversarial Fault-Injection Tests (`tests/test_v093_observer_adversarial.py`):** Verify that even when `sim_ledger.json`, `crsi_rules.jsonl`, `gists.jsonl`, `conversations.jsonl`, and `CONVERSATION_LOG.md` contain trap markers, `crsi-sim observe run` outputs `0` trap tokens and never reads those files.
- [ ] **4.2 Full Verification & CI Parity:** Pass `eval_suite/eval.py` (`5/5`, `score=1.000`), `harness_eval` (`6/6`), `ruff check crsi_kit eval_suite tests examples`, and `coverage >= 75%`.
- [ ] **4.3 Bump to `0.9.3`, Advance `ACTIVE_PLAN.json` to `PLAN_05B` Phase `1`, Commit & Tag `v0.9.3` (only if user approves tagging).**
