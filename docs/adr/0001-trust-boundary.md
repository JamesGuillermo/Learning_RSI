# ADR 0001: Trust Boundary, Evaluator Contract Cutover, and V1 Support Target

- **Status:** Accepted (Ratified by Human — Plan 0, Phase `0.2`)
- **Date:** 2026-12-12
- **Plan Reference:** `docs/plans/PLAN_05_LCOS_MASTER_BACKLOG.md` (Section 3 Defaults #1, #2, #6, #7, #8)
- **Scope:** Horizon 1 (Plans 0–11)

---

## 1. Context

`crsi-kit` executes external evaluator commands and manages rollback/worktree state for autonomous coding agents. To make verification claims trustworthy across both Linux and Windows without overclaiming OS isolation, the project must lock down:

1. Honest OS execution and sandboxing guarantees.
2. Fail-closed evaluator result parsing (no silent `exit 0 -> pass` fallback).
3. V1 support target, dependency/license boundaries, and supply-chain ownership.
4. Scoped, test-backed refactoring discipline for legacy core modules.

---

## 2. Decisions

### 2.1 OS & Sandbox Execution Policy (Default #1)

- **Supported CI Platforms:** Linux and Windows.
- **No Implicit `shell=True`:** Default evaluator execution uses safe `argv` invocation without `shell=True`.
- **Linux Sandbox Option:** Support fail-closed OS sandboxing via `bubblewrap` (`bwrap`) with empty tmpfs root, read-only system binds, read-write workspace bind, `--unshare-all`, `--die-with-parent`, and timeout/output caps. If `bwrap` or user namespaces are unavailable when sandboxing is requested, execution MUST **fail closed**.
- **Windows Honesty:** Windows Job Objects enforce process-tree cleanup and resource/timeout caps only — they do **not** provide filesystem or network isolation. Running evaluators on Windows requires explicit `--trusted-exec` (or an optional restricted Python worker where applicable) with visible warnings in CLI output and logs.
- **No Silent Downgrade:** If OS filesystem/network sandboxing is requested on any platform without a verified backend, `crsi-kit` MUST fail closed and never silently fall back to trusted execution.

### 2.2 Strict Evaluator JSON Cutover (Default #2)

- **Strict Default Immediately:** Newly initialized or updated projects default to the strict, versioned evaluator JSON contract (`schema`, finite `score` in `[0.0, 1.0]`, `passed`, `evaluator_type`, `eval_role`, `checks`, `blocking_failures`, `summary`).
- **Fail-Closed Validation:** Absent payloads, malformed or multiple JSON objects, `NaN`/`Infinity`, out-of-range scores, nonzero exits, contradictory `passed`/score/`blocking_failures`, or an `llm_judge` attempting to satisfy a deterministic gate MUST be **Rejected**.
- **Time-Bounded Legacy Compatibility:** Legacy exit-0 / `CRSI_SCORE` parsing is available only behind an explicit `--legacy-eval` flag, emits a visible deprecation warning, and is retained for **1 minor release** only.

### 2.3 V1 Support Target & Near-Zero Core Dependencies (Default #7 & #8)

- **V1 Target:** Local-first alpha developer/researcher workbench — CPU-only viable with zero mandatory paid APIs.
- **Core Runtime Dependencies:** Near-zero; base `crsi-kit` remains Python 3.11+ standard library + SQLite (`crsi-kit[ml]` stays strictly opt-in).
- **License Gate:** Core LCOS allows permissive open-source licenses only (MIT, Apache-2.0, BSD, PSF; LGPL permitted only for optional OS-level CLI tools such as Linux `bwrap`). Closed-source desktop apps and archived legacy servers are prohibited as core dependencies.
- **Supply-Chain Ownership:** The repository creator owns release tags, version bumps, and periodic CI action/dependency pin updates. No new dependency, model, cloud provider, sandbox backend, schema migration, release, or Git tag may be introduced without explicit human approval.

### 2.4 Refactoring Scope Discipline (Default #6)

- Decomposition of legacy core monoliths starts **only** with `crsi_kit/loop_runner.py`, and **only** after Plans 1–3 characterization and safety tests are green.
- `crsi_kit/memory_index.py` will be decomposed **only** if measured defect or change coupling during Plans 4 and 7 proves it necessary (never split solely for line count).

---

## 3. Consequences

- **Positive:** Verification results cannot silently pass on broken or empty evaluators; platform security claims match actual OS kernel guarantees; local users never hit paywalls or heavy native dependencies.
- **Trade-offs:** Existing projects with legacy shell evaluators must either upgrade to strict JSON output or pass `--legacy-eval` temporarily; Windows users must explicitly opt into `--trusted-exec` until a verified Windows OS sandbox exists.
